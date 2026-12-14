"""Parse dependency manifests (text only, best effort).

Each parser has two forms. `parser(text)` returns the set of normalized package names, which
is what the claims use. `parser.names(text)` returns the names as written, in order, for the
dependency records (`manifest_deps`). A written name can come as a (name, info) pair, where
info may give its `scope` (runtime, optional or dev), the `extra` or group it is listed under,
and its `registry` when that isn't the manifest's (pip packages in a conda environment file).
"""
import json
import os
import re

from ..vocab import norm_dep

MAX_BYTES = 400_000
REQ_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)")

# Scope of a dependency: needed to run the tool, needed for an optional feature, or only needed
# to test, document, lint or build it. Strongest first.
SCOPES = ("runtime", "optional", "dev")
# An extra, group or requirements file whose name has one of these words is for development.
DEV_WORDS = {"test", "tests", "testing", "doc", "docs", "documentation", "dev", "develop",
             "development", "lint", "build", "ci"}


def read_text(path):
    try:
        if os.path.islink(path) or os.path.getsize(path) > MAX_BYTES:
            return ""
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def is_dev_name(name):
    """True for an extra or file name such as test, docs, dev-tools or requirements_dev."""
    return any(w in DEV_WORDS for w in re.split(r"[^a-z0-9]+", name.lower()))


def extra_scope(name):
    """(name, info) helper for a name listed under an extra or group called `name`."""
    return {"scope": "dev" if is_dev_name(name) else "optional", "extra": name}


def _written(item):
    return item if isinstance(item, str) else item[0]


def _normalized(names):
    """Make a parser from a function that lists names as written (kept as parser.names)."""
    def parse(*args, **kwargs):
        return {norm_dep(_written(n)) for n in names(*args, **kwargs)}
    parse.names = names
    parse.__name__, parse.__doc__ = names.__name__, names.__doc__
    return parse


@_normalized
def requirements(text):
    out = []
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if not line or line.startswith(("-", "git+", "http")):
            continue
        m = REQ_NAME.match(line)
        if m:
            out.append(m.group(1))
    return out


STRING = re.compile(r"\"((?:[^\"\\\n]|\\.)*)\"|'((?:[^'\\\n]|\\.)*)'")


def _quoted(block, info=None, keyed=None):
    """Package names from the string literals in a list or dict, skipping dict keys ("io": [...]).
    With `keyed`, each name gets keyed(key) as its info, from the dict key it is listed under."""
    out, key = [], None
    for m in STRING.finditer(block):
        s = m.group(1) if m.group(1) is not None else m.group(2)
        if re.match(r"\s*:", block[m.end():]):
            key = s
            continue
        m2 = REQ_NAME.match(s)
        if m2:
            i = keyed(key) if keyed and key is not None else info
            out.append((m2.group(1), i) if i else m2.group(1))
    return out


def _closing(text, i):
    """Index just past the bracket that closes the one at text[i]. Brackets inside strings
    ("xarray[io]") and # comments don't count."""
    depth, quote, j = 0, None, i
    while j < len(text):
        ch = text[j]
        if quote:
            if ch == "\\":
                j += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            j = text.find("\n", j)
            if j < 0:
                break
            continue
        elif ch in "[{(":
            depth += 1
        elif ch in "]})":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return len(text)


def _values(text, key):
    """(full key, position, bracketed value) of every `key = [...]` or `key = {...}` (key is a
    regex; the full key is the whole key on that line, e.g. test-requires for requires)."""
    out = []
    for m in re.finditer(r"\b(" + key + r")\s*=\s*(?=[\[{])", text, re.I):
        before = re.search(r"[A-Za-z0-9_.\-]*\Z", text[max(0, m.start() - 100):m.start()]).group(0)
        out.append((before + m.group(1), m.start(), text[m.end():_closing(text, m.end())]))
    return out


def _sections(text, name):
    """Bodies of every [name] table (TOML) or section (INI); name is a regex."""
    return [m.group(1) for m in re.finditer(r"^\[" + name + r"\][^\n]*\n(.*?)(?=^\[|\Z)", text, re.M | re.S)]


def _named_sections(text, name):
    """(table name, body) of every [name] table; name is a regex."""
    return [(m.group(1), m.group(2)) for m in
            re.finditer(r"^\[(" + name + r")\][^\n]*\n(.*?)(?=^\[|\Z)", text, re.M | re.S)]


def _table_keys(body, info=None):
    """Package names written as keys in a TOML table: `name = ...` or `"name" = ...`."""
    names = [m.group(1) for m in re.finditer(r"^\s*[\"']?([A-Za-z0-9][A-Za-z0-9._\-]*)[\"']?\s*=", body, re.M)]
    return [(n, info) for n in names] if info else names


def _table_at(text, pos):
    """Name of the TOML table that `pos` is in ("" before the first one)."""
    name = ""
    for m in re.finditer(r"^\[+([^\]\n]+)\]", text, re.M):
        if m.start() > pos:
            break
        name = m.group(1).strip()
    return name


def _pyproject_scope(table, key):
    if table == "project" and key.lower() == "dependencies":
        return {"scope": "runtime"}
    if table == "project.optional-dependencies":
        return extra_scope(key)
    return {"scope": "dev"}  # [build-system] requires, [dependency-groups], tool environments


@_normalized
def pyproject(text):
    out = []
    for key, pos, block in _values(text, "dependencies|requires"):  # [project], [build-system], inline extras
        out += _quoted(block, _pyproject_scope(_table_at(text, pos), key))
    for body in _sections(text, r"project\.optional-dependencies"):
        for key, _, block in _values(body, r"[A-Za-z0-9_.\-]+"):
            out += _quoted(block, extra_scope(key))
    for body in _sections(text, "dependency-groups"):
        for key, _, block in _values(body, r"[A-Za-z0-9_.\-]+"):
            out += _quoted(block, {"scope": "dev"})
    for table, body in _named_sections(text, r"tool\.poetry(?:\.group\.[^\]]+)?\.(?:dev-)?dependencies"):
        out += _table_keys(body, {"scope": "runtime" if table == "tool.poetry.dependencies" else "dev"})
    return out


@_normalized
def setup_py(text):
    out = []
    for key, _, block in _values(text, "install_requires|extras_require|tests_require|requires"):
        key = key.lower()
        if key.endswith("extras_require"):
            out += _quoted(block, {"scope": "optional"}, keyed=extra_scope)
        else:
            out += _quoted(block, {"scope": "dev" if is_dev_name(key) else "runtime"})  # tests_require: dev
    return out


@_normalized
def setup_cfg(text):
    out = []
    entry = r"=(.*(?:\n[ \t]+.*)*)"  # value on the same line and/or indented lines below
    m = re.search(r"^install_requires\s*" + entry, text, re.M)
    if m:
        out += [(n, {"scope": "runtime"}) for n in requirements.names(m.group(1))]
    for body in _sections(text, r"options\.extras_require"):
        for m in re.finditer(r"^([A-Za-z0-9_.\-]+)\s*" + entry, body, re.M):
            out += [(n, extra_scope(m.group(1))) for n in requirements.names(m.group(2))]
    return out


@_normalized
def conda_env(text):
    """Conda packages, and (name, registry pypi) for the packages listed under `- pip:`."""
    out, pip_indent = [], None
    for line in text.splitlines():
        if pip_indent is not None and line.strip() and not line.lstrip().startswith("#") \
                and len(line) - len(line.lstrip()) <= pip_indent:
            pip_indent = None
        if re.match(r"\s*-\s*pip\s*:", line):
            pip_indent = len(line) - len(line.lstrip())
        m = re.match(r"\s*-\s*(?:[A-Za-z0-9._\-]+::)?([A-Za-z0-9][A-Za-z0-9._\-]*)", line)
        if m and m.group(1).lower() not in ("pip", "python", "conda-forge", "defaults"):
            out.append((m.group(1), {"registry": "pypi"}) if pip_indent is not None else m.group(1))
    return out


JSON_SCOPE = {"dependencies": "runtime", "devDependencies": "dev", "peerDependencies": "optional",
              "optionalDependencies": "optional", "require": "runtime", "require-dev": "dev"}


@_normalized
def package_json(text, keys=("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")):
    try:
        j = json.loads(text)
    except ValueError:
        return []
    out = []
    for k in keys:
        if isinstance(j, dict) and isinstance(j.get(k), dict):
            out += [(n, {"scope": JSON_SCOPE.get(k, "runtime")}) for n in j[k]]
    return out


@_normalized
def toml_tables(text, tables, scopes=None):
    """Keys of the given tables; `scopes` maps a table to the scope of its names."""
    out = []
    for t in tables:
        for body in _sections(text, re.escape(t)):
            out += _table_keys(body, {"scope": scopes[t]} if scopes else None)
    return out


@_normalized
def gemfile(text):
    """gem names; those inside a `group :development, :test do` block are dev."""
    out, group = [], None  # indentation of the open dev group
    for line in text.splitlines():
        indent = len(line) - len(line.lstrip())
        if group is not None and re.match(r"\s*end\b", line) and indent <= group:
            group = None
        g = re.match(r"\s*group\s+(.*?)\s+do\b", line)
        if g and group is None and is_dev_name(g.group(1)):
            group = indent
        m = re.match(r"\s*gem\s+[\"']([^\"']+)[\"']", line)
        if m:
            dev = group is not None or re.search(r"group:\s*\[?\s*:(?:test|development)", line)
            out.append((m.group(1), {"scope": "dev" if dev else "runtime"}))
    return out


@_normalized
def go_mod(text):
    return [m.group(1) for m in re.finditer(r"^\s*(?:require\s+)?([a-z0-9.\-]+\.[a-z]+/[^\s]+)\s+v", text, re.M)]


@_normalized
def r_description(text):
    out = []
    for field in ("Imports", "Depends", "Suggests"):
        m = re.search(field + r":\s*(.*?)(?:\n\S|\Z)", text, re.S)
        if m:
            for part in m.group(1).split(","):
                mm = REQ_NAME.match(part.strip())
                if mm:
                    out.append((mm.group(1), {"scope": "optional" if field == "Suggests" else "runtime"}))
    return out


def _maven_scope(text, pos):
    """Scope of the artifactId at pos: from its <dependency> block's <scope>/<optional>."""
    start, end = text.rfind("<dependency>", 0, pos), text.find("</dependency>", pos)
    if start < 0 or end < 0 or text.rfind("</dependency>", 0, pos) > start:
        return "runtime"
    block = text[start:end]
    if re.search(r"<scope>\s*test\s*</scope>", block):
        return "dev"
    return "optional" if re.search(r"<optional>\s*true\s*</optional>", block) else "runtime"


def _gradle_scope(text, pos):
    line = text[text.rfind("\n", 0, pos) + 1:pos]
    return "dev" if re.match(r"\s*(?:test|androidTest)\w*", line) else "runtime"


@_normalized
def java(text):
    return [(m.group(1), {"scope": _maven_scope(text, m.start())})
            for m in re.finditer(r"<artifactId>([^<]+)</artifactId>", text)] + \
           [(m.group(1).split(":")[1], {"scope": _gradle_scope(text, m.start())})
            for m in re.finditer(r"['\"]([\w.\-]+:[\w.\-]+)(?::[^'\"]*)?['\"]", text)]


def _file_scope(f):
    """Scope from a requirements or environment file name: requirements-dev.txt is dev."""
    stem = re.sub(r"^(requirements|environment)|\.(txt|ya?ml)$", "", f, flags=re.I)
    return "dev" if is_dev_name(stem) else "runtime"


# (file name, registry of the names it lists, names as written). Registry ids follow Package-URL types.
PARSERS = [
    (re.compile(r"^requirements.*\.txt$", re.I), "pypi", requirements.names),
    (re.compile(r"^pyproject\.toml$", re.I), "pypi", pyproject.names),
    (re.compile(r"^setup\.py$", re.I), "pypi", setup_py.names),
    (re.compile(r"^setup\.cfg$", re.I), "pypi", setup_cfg.names),
    (re.compile(r"^environment.*\.ya?ml$", re.I), "conda", conda_env.names),
    (re.compile(r"^pipfile$", re.I), "pypi",
     lambda t: toml_tables.names(t, ["packages", "dev-packages"], {"packages": "runtime", "dev-packages": "dev"})),
    (re.compile(r"^package\.json$", re.I), "npm", package_json.names),
    (re.compile(r"^composer\.json$", re.I), "composer", lambda t: package_json.names(t, ("require", "require-dev"))),
    (re.compile(r"^gemfile$", re.I), "gem", gemfile.names),
    (re.compile(r"^cargo\.toml$", re.I), "cargo",
     lambda t: toml_tables.names(t, ["dependencies", "dev-dependencies"], {"dependencies": "runtime", "dev-dependencies": "dev"})),
    (re.compile(r"^project\.toml$", re.I), "julia",
     lambda t: toml_tables.names(t, ["deps", "weakdeps"], {"deps": "runtime", "weakdeps": "optional"})),
    (re.compile(r"^go\.mod$", re.I), "golang", go_mod.names),
    (re.compile(r"^description$", re.I), "cran", r_description.names),
    (re.compile(r"^(pom\.xml|build\.gradle(\.kts)?)$", re.I), "maven", java.names),
]
# Recorded in data/deps but not used for claims, so the claims stay as they were.
RECORD_ONLY = [
    (re.compile(r"^project\.toml$", re.I), "julia", lambda t: toml_tables.names(t, ["extras"], {"extras": "dev"})),
]


def manifest_deps(repo_dir, files, record_only=False):
    """Every dependency declared in the repository's top-level manifests, one record per
    (manifest, registry, name as written, scope, extra):
    {name (normalized as for claims), written, file, registry, scope, extra (when listed under one)}.
    A name listed in several sections has a record for each. With record_only, also the
    RECORD_ONLY sections (Julia [extras])."""
    out, seen = [], set()
    for f in files:
        for rx, registry, names in PARSERS + (RECORD_ONLY if record_only else []):
            if not rx.match(f):
                continue
            for item in names(read_text(os.path.join(repo_dir, f))):
                written, info = (item, {}) if isinstance(item, str) else item
                rec = {"name": norm_dep(written), "written": written, "file": f,
                       "registry": info.get("registry", registry), "scope": info.get("scope") or _file_scope(f)}
                if info.get("extra"):
                    rec["extra"] = info["extra"]
                key = tuple(sorted(rec.items()))
                if key not in seen:
                    seen.add(key)
                    out.append(rec)
    return out


def dependencies(repo_dir, files):
    """All dependency names declared in the repository's top-level manifests."""
    return {d["name"] for d in manifest_deps(repo_dir, files)}


def claims(vocab, repo_dir, files, home_of=()):
    """Claims from dependencies: one per (term, dependency)."""
    out = []
    for dep in sorted(dependencies(repo_dir, files)):
        for term, weak in vocab.dep_index.get(dep, []):
            if term in home_of:
                continue
            out.append({"term": term, "role": "uses", "method": "dependency", "weak": weak,
                        "evidence": f"declares dependency {dep}"})
    return out
