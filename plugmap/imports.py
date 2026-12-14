"""Import evidence for direct dependency links: does the dependent import the dependency?

A declared dependency isn't use. For each link in data/deplinks.json (tool A declares tool B's
package), this reads both cached clones as text, at the commits the link records, and says
whether A's own code imports B's package:

    names     B's import names, from B's clone: Python package folders (namespace portions such
              as oemof/solph give `oemof.solph`), or the packages a manifest lists; the name in
              Project.toml (Julia), DESCRIPTION (R), package.json (JavaScript), Cargo.toml (Rust).
              The declared distribution name, normalised, only when nothing else gives one.
    scan      import statements in A's source files, classed main, examples or tests and with
              vendored folders left out exactly as the code reader does (extract/code.py)
    result    `imported`: main, examples_or_tests (only there), no, or unknown (no import name,
              a language not handled, or a clone that isn't at the recorded commit), with the
              best evidence line: main code first, then examples, then tests.

Nothing is imported, built or run; only .git/HEAD and source files are read.
"""
import os
import re
from collections import Counter

from . import harvest
from .extract.code import (EXT_LANG, MAX_FILES, PRIORITY, SKIP_DIRS, SPAN_LINES, VENDORED, code_lines, norm_dir,
                           source_files, where)
from .extract.deps import read_text
from .purl import declared_names
from .vocab import LANGUAGES

IMPORTED = ("main", "examples_or_tests", "no", "unknown")
# The language a dependency's import names and the dependent's imports are read in, by registry.
LANG_OF = {"pypi": "python", "conda": "python", "julia": "julia", "cran": "r", "npm": "javascript",
           "cargo": "rust"}
EXTS = {"python": LANGUAGES["python"], "julia": LANGUAGES["julia"], "r": LANGUAGES["r"],
        "javascript": LANGUAGES["javascript"] + LANGUAGES["typescript"], "rust": LANGUAGES["rust"]}
# The registry whose declared name is the import name, for languages other than Python.
NAME_REGISTRY = {"julia": "julia", "r": "cran", "javascript": "npm", "rust": "cargo"}
MAX_TEXT = 180  # as the code reader's evidence lines

# Python: `import a.b as c, d` and `from a.b import (x, y)`; relative imports are the tool's own.
PY_IMPORT = re.compile(r"^\s*import\s+(.+)$")
PY_FROM = re.compile(r"^\s*from\s+([A-Za-z_][\w.]*)\s+import\b(.*)$")
DOTTED = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$")
# Julia: `using A, B: f`, `import A.B as C`, `@reexport using A`.
JL_IMPORT = re.compile(r"^\s*(?:@\w+\s+)?(?:using|import)\s+(.+)$")
# R: library(x), require("x"), requireNamespace("x"), loadNamespace("x"), x::f, x:::f.
R_CALL = re.compile(r"\b(?:library|require|requireNamespace|loadNamespace)\s*\(\s*[\"']?([A-Za-z][\w.]*)")
R_QUALIFIED = re.compile(r"(?<![\w.])([A-Za-z][\w.]*):::?(?=[A-Za-z_.`])")
# roxygen tags, which generate the package's NAMESPACE imports: #' @import x y, #' @importFrom x f
R_ROXYGEN = re.compile(r"^\s*#'\s*@import(From)?\s+(.+)$")
# JavaScript and TypeScript: import … from 'x', import 'x', export … from 'x', require('x'), import('x').
JS_IMPORT = re.compile(r"(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)([\"'`])([^\"'`\s]+)\1")
# Rust: use x::…, pub use x::…, extern crate x.
RS_IMPORT = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:use\s+(?:::)?\{?\s*|extern\s+crate\s+)([A-Za-z_]\w*)")


def clone_at(url, commit):
    """(clone folder, None) when the cached clone is at `commit`, else (None, why not); read the
    way deplinks.capture_tool checks it."""
    dest = harvest.repo_dir(url)
    if not dest or not os.path.isdir(os.path.join(dest, ".git")):
        return None, "no cached clone"
    head = harvest.read_head(dest)
    if head != commit:
        return None, f"cached clone is at {head or 'an unreadable commit'}, not the recorded commit"
    return dest, None


# ---------- import names of the dependency ----------

def _package_dir(name, path):
    return (name.isidentifier() and name not in SKIP_DIRS and norm_dir(name) not in VENDORED
            and os.path.isdir(path) and not os.path.islink(path))


def _has_init(path):
    init = os.path.join(path, "__init__.py")
    return os.path.isfile(init) and not os.path.islink(init)


def tree_packages(clone, module=None):
    """{import name: folder or file relative to the clone} for the Python packages in the root
    and in src/: folders with an __init__.py whose path the code reader classes as main code. A
    folder without one that holds packages is a namespace, so oemof/solph/ gives `oemof.solph`.
    A top-level module counts only when it is `module` (the distribution name as an import name)."""
    out = {}
    for base in ("", "src"):
        root = os.path.join(clone, base)
        if not os.path.isdir(root):
            continue
        for d in sorted(os.listdir(root)):
            p, rel = os.path.join(root, d), (base + "/" + d).lstrip("/")
            if d.endswith(".py") and d[:-3] == module and os.path.isfile(p) and not os.path.islink(p):
                out[module] = rel
            if not _package_dir(d, p) or (base == "" and d == "src") or where(rel + "/__init__.py") != "main":
                continue
            if _has_init(p):
                out[d] = rel
                continue
            for s in sorted(os.listdir(p)):
                sp = os.path.join(p, s)
                if _package_dir(s, sp) and _has_init(sp) and where(rel + "/" + s + "/__init__.py") == "main":
                    out[d + "." + s] = rel + "/" + s
    return out


LIST = re.compile(r"\[([^\]]*)\]", re.S)
STRING = re.compile(r"[\"']([^\"'\n]+)[\"']")


def _strings(block):
    return STRING.findall(block)


def declared_packages(clone, files):
    """(file, [package or module names]) from a manifest that lists them literally, else
    (None, []). Read where it's easy: setup.py packages=[...]/py_modules=[...], setup.cfg
    [options] packages/py_modules, pyproject.toml packages = [...] (setuptools, Hatch's
    "src/x" paths, Poetry's {include = "x"}) and py-modules. `find_packages()`, `find:` and
    [tool.setuptools.packages.find] are discovery, left to the source tree."""
    have = {f.lower(): f for f in files}
    if "pyproject.toml" in have:
        text = read_text(os.path.join(clone, have["pyproject.toml"]))
        names = []
        for m in re.finditer(r"^\s*(packages|py-modules)\s*=\s*\[", text, re.M):
            block = LIST.match(text, m.end() - 1)
            if not block:
                continue
            inc = re.findall(r"include\s*=\s*[\"']([^\"']+)[\"']", block.group(1))
            names += inc or [s.rstrip("/").split("/")[-1] for s in _strings(block.group(1))]
        if names:
            return have["pyproject.toml"], names
    if "setup.cfg" in have:
        text = read_text(os.path.join(clone, have["setup.cfg"]))
        sect = re.search(r"^\[options\][^\n]*\n(.*?)(?=^\[|\Z)", text, re.M | re.S)
        names = []
        for m in re.finditer(r"^(packages|py_modules)\s*=([^\n]*(?:\n[ \t]+[^\n]*)*)", sect.group(1) if sect else "", re.M):
            vals = [v for v in re.split(r"[\s,]+", m.group(2)) if v]
            if vals and not vals[0].startswith(("find", "attr:")):
                names += vals
        if names:
            return have["setup.cfg"], names
    if "setup.py" in have:
        text = "\n".join(line.split("#")[0] for line in read_text(os.path.join(clone, have["setup.py"])).splitlines())
        names = []
        for m in re.finditer(r"\b(packages|py_modules)\s*=\s*\[", text):
            block = LIST.match(text, m.end() - 1)
            if block:
                names += _strings(block.group(1))
        if names:
            return have["setup.py"], names
    return None, []


def _find(clone, name):
    """The folder or module file of a top-level package in the root or src/, relative, or None."""
    for base in ("", "src"):
        for rel in (name, name + ".py"):
            path = os.path.join(clone, base, rel)
            if os.path.exists(path) and not os.path.islink(path):
                return (base + "/" + rel).lstrip("/")
    return None


def python_names(clone, files, dist=None):
    """({import name: path relative to the clone, or None}, source) for a Python repository.
    Declared package lists first, then the source tree, then the distribution name."""
    module = dist and re.sub(r"[-.]", "_", dist.lower())
    src, declared = declared_packages(clone, files)
    if declared:
        out = {}
        for n in declared:
            parts = [p for p in n.split(".") if p]
            if not parts or not all(p.isidentifier() for p in parts):
                continue
            top = _find(clone, parts[0])
            if top and os.path.isdir(os.path.join(clone, top)) and not _has_init(os.path.join(clone, top)) and len(parts) > 1:
                out.setdefault(".".join(parts[:2]), top + "/" + parts[1])  # a namespace portion
            elif top is None or os.path.isdir(os.path.join(clone, top)) or top.endswith(".py"):
                out.setdefault(parts[0], top)
        # A namespace listed whole (packages = ["oemof"]) is narrowed to the portions inside it.
        for n in [n for n in out if "." not in n and out[n] and os.path.isdir(os.path.join(clone, out[n]))
                  and not _has_init(os.path.join(clone, out[n]))]:
            portions = {k: v for k, v in tree_packages(clone).items() if k.startswith(n + ".")}
            if portions:
                del out[n]
                out.update(portions)
        if out:
            return out, src
    found = tree_packages(clone, module)
    if found:
        return found, "source tree"
    if dist:
        return {dist.lower().replace("-", "_"): None}, "distribution name"
    return {}, None


def members(clone, rel):
    """What `from name import X` can find in a package: its submodules and the identifiers in its
    __init__.py (or module file). None when anything could be there (no folder to look in, a
    star import, or a module-level __getattr__)."""
    if not rel:
        return None
    path = os.path.join(clone, rel)
    subs = set()
    if os.path.isdir(path):
        for f in os.listdir(path):
            stem, ext = os.path.splitext(f)
            if ext == ".py" or (not ext and os.path.isdir(os.path.join(path, f))):
                subs.add(stem)
        text = read_text(os.path.join(path, "__init__.py"))
    else:
        text = read_text(path)
    if re.search(r"\bimport\s+\*|\bdef\s+__getattr__\b", text):
        return None
    return subs | set(re.findall(r"[A-Za-z_]\w*", text))


def dependency_names(clone, lang, dist=None):
    """{"names": {name: members or None}, "names_from": source} for the dependency at `clone`."""
    files = harvest.top_files(clone)
    declared = declared_names(clone, files)
    if lang == "python":
        # The distribution name the dependency declares, else the one the dependent wrote.
        dist = next((d["name"] for d in declared if d["registry"] == "pypi"), dist)
        names, source = python_names(clone, files, dist)
        return {"names": {n: members(clone, rel) for n, rel in names.items()}, "names_from": source}
    for d in declared:
        if d["registry"] == NAME_REGISTRY[lang]:
            name = d["name"].replace("-", "_") if lang == "rust" else d["name"]
            return {"names": {name: None}, "names_from": d["file"]}
    if dist:
        return {"names": {dist.replace("-", "_") if lang == "rust" else dist: None}, "names_from": "distribution name"}
    return {"names": {}, "names_from": None}


# ---------- imports in the dependent ----------

def _continued(rows, k, text):
    """`text` from rows[k] plus the following rows while a ( is open or a line ends with \\."""
    j = k
    while (text.count("(") > text.count(")") or text.rstrip().endswith("\\")) and j + 1 < min(len(rows), k + SPAN_LINES):
        j += 1
        text = text.rstrip().rstrip("\\") + " " + rows[j][2].strip()
    return text


def python_targets(rows, k):
    """Dotted module paths named by the import statement(s) on rows[k], as tuples. `from a.b
    import c, d` gives (a, b, c) and (a, b, d): c may be a submodule or a name in a.b."""
    out = []
    parts = rows[k][2].split(";")
    for p, part in enumerate(parts):
        m = PY_FROM.match(part)
        if m:
            base = tuple(m.group(1).split("."))
            # Only the last statement on a line can go on over the next lines.
            what = _continued(rows, k, m.group(2)) if p == len(parts) - 1 else m.group(2)
            names = [re.split(r"\s+as\s+", n.strip(" ()\\\t"))[0].strip() for n in what.split(",")]
            names = [n for n in names if n.isidentifier()]
            out += [base + (n,) for n in names] if names else [base]
            continue
        m = PY_IMPORT.match(part)
        if m:
            for n in m.group(1).split(","):
                n = re.split(r"\s+as\s+", n.strip(" ()\\\t"))[0].strip()
                if DOTTED.match(n):
                    out.append(tuple(n.split(".")))
    return out


def file_targets(lang, rows, raw):
    """[(line number, stripped line, [targets])] for the import statements in one file. Targets
    are tuples of name parts (Python, Julia) or one-element tuples (R, JavaScript, Rust)."""
    out = []
    for k, (i, s, code) in enumerate(rows):
        if lang == "python":
            t = python_targets(rows, k) if re.search(r"\bimport\b", code) else []
        elif lang == "julia":
            m = JL_IMPORT.match(code)
            t = []
            if m:
                mods = m.group(1).split(":")[0]
                for n in mods.split(","):
                    n = re.split(r"\s+as\s+", n.strip())[0].strip()
                    if n and not n.startswith("."):
                        t.append(tuple(n.split(".")))
        elif lang == "r":
            t = [(n,) for n in R_CALL.findall(code) + R_QUALIFIED.findall(code)]
        elif lang == "javascript":
            t = [(m.group(2),) for m in JS_IMPORT.finditer(code)]
        else:
            t = [(n,) for n in RS_IMPORT.findall(code)]
        if t:
            out.append((i, s, t))
    if lang == "r":  # roxygen tags are comments, so they are read from the raw lines
        for i, line in enumerate(raw, 1):
            m = R_ROXYGEN.match(line)
            if m:
                words = re.findall(r"[A-Za-z][\w.]*", m.group(2))
                if words:
                    out.append((i, line.strip(), [(w,) for w in (words[:1] if m.group(1) else words)]))
        out.sort(key=lambda x: x[0])
    return out


def scan(clone, lang):
    """[(file, place, line, stripped line, targets)] for every import statement in the source
    files of one language, in the code reader's walk order and with its rules: vendored folders
    and bundles skipped, at most MAX_FILES files per language, comments and docstrings skipped."""
    out, per_lang = [], Counter()
    for path in source_files(clone, set(EXTS[lang])):
        ext = os.path.splitext(path)[1]
        if per_lang[EXT_LANG.get(ext, ext)] >= MAX_FILES:
            continue
        per_lang[EXT_LANG.get(ext, ext)] += 1
        rel = os.path.relpath(path, clone).replace(os.sep, "/")
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                raw = f.readlines()
        except OSError:
            continue
        for i, s, t in file_targets(lang, list(code_lines(raw, ext)), raw):
            out.append((rel, where(rel), i, s, t))
    return out


def matches(lang, target, name, mem, strict):
    """Whether an import target names the dependency's import name `name`.

    Python: the target is the name or goes below it. Going below it, under a namespace other
    mapped tools share (`strict`), the next part must be something the dependency has (`mem`):
    `from oemof import solph` imports oemof-solph's portion, not a package whose own oemof/
    folder holds no solph. JavaScript: the specifier or a subpath of it."""
    if lang == "javascript":
        return target[0] == name or target[0].startswith(name + "/")
    if lang in ("r", "rust"):
        return target[0] == name
    parts = tuple(name.split("."))
    if lang == "julia":
        return target[0] == parts[0]
    k = len(parts)
    if target[:k] != parts:
        return False
    if len(target) == k or not strict or mem is None:
        return True
    return target[k] in mem


# ---------- the result per link ----------

def link_language(link):
    langs = [LANG_OF.get(ev["registry"]) for ev in link["evidence"]]
    return next((l for l in langs if l), None), link["evidence"][0]["registry"]


class Finder:
    """Import evidence for many links, reading each clone and each dependent's files once."""

    def __init__(self):
        self._names, self._scans, self._own = {}, {}, {}

    def names(self, url, commit, lang, dist):
        key = (url, commit, lang)
        if key not in self._names:
            clone, why = clone_at(url, commit)
            self._names[key] = (dependency_names(clone, lang, dist) if clone else None, why)
        return self._names[key]

    def scan(self, url, commit, lang):
        key = (url, commit, lang)
        if key not in self._scans:
            clone, _ = clone_at(url, commit)
            self._scans[key] = scan(clone, lang)
            # The dependent's own Python packages: an import of one of those names is its own code.
            self._own[key] = set(python_names(clone, harvest.top_files(clone))[0]) if lang == "python" else set()
        return self._scans[key], self._own[key]

    def namespaces(self):
        """First parts of the namespace portions seen so far (`oemof` for oemof.solph)."""
        return {n.split(".")[0] for got, _ in self._names.values() if got for n in got["names"] if "." in n}

    def prepare(self, links):
        for link in links:
            lang, _ = link_language(link)
            if lang:
                self.names(link["to"], link["to_commit"], lang, link["evidence"][0]["name"])

    def evidence(self, link, dist=None):
        lang, registry = link_language(link)
        if not lang:
            return {"imported": "unknown", "reason": f"imports of {registry} packages aren't read"}
        for url, commit, who in ((link["from"], link["commit"], "dependent"), (link["to"], link["to_commit"], "dependency")):
            _, why = clone_at(url, commit)
            if why:
                return {"imported": "unknown", "reason": f"{who}: {why}"}
        got, _ = self.names(link["to"], link["to_commit"], lang, dist or link["evidence"][0]["name"])
        if not got["names"]:
            return {"imported": "unknown", "reason": "no import name found in the dependency"}
        hits, own = self.scan(link["from"], link["commit"], lang)
        names = {n: m for n, m in got["names"].items() if n not in own}
        out = {"names": sorted(got["names"]), "names_from": got["names_from"]}
        if not names:
            return dict(out, imported="unknown", reason="the dependent has its own package of the same name")
        shared = self.namespaces()
        best = None
        for rel, place, i, s, targets in hits:
            if any(matches(lang, t, n, m, n.split(".")[0] in shared) for t in targets for n, m in names.items()):
                if best is None or PRIORITY[place] < PRIORITY[best[1]]:
                    best = (rel, place, i, s)
                if place == "main":
                    break
        if best is None:
            return dict({"imported": "no"}, **out)
        ev = {"file": best[0], "line": best[2], "text": best[3][:MAX_TEXT]}
        if best[1] != "main":
            ev["where"] = best[1]
        return dict({"imported": "main" if best[1] == "main" else "examples_or_tests"}, **out, evidence=ev)


def add_imports(links, log=None):
    """Set `import` on every link of data/deplinks.json (in place). Returns the links."""
    finder = Finder()
    finder.prepare(links)  # every dependency's names first, so shared namespaces are known
    for link in links:
        link["import"] = finder.evidence(link)
    if log:
        c = Counter(l["import"]["imported"] for l in links)
        log("  imports: " + ", ".join(f"{k} {c[k]}" for k in IMPORTED))
    return links
