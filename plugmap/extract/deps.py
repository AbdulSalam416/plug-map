"""Parse dependency manifests (text only, best effort).

Each parser has two forms. `parser(text)` returns the set of normalized package names, which
is what the claims use. `parser.names(text)` returns the names as written, in order, for the
dependency records (`manifest_deps`). A written name can also be a (name, registry) pair when
it belongs to another registry than the manifest's (pip packages in a conda environment file).
"""
import json
import os
import re

from ..vocab import norm_dep

MAX_BYTES = 400_000
REQ_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)")


def read_text(path):
    try:
        if os.path.islink(path) or os.path.getsize(path) > MAX_BYTES:
            return ""
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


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


def _quoted(block):
    """Package names from the string literals in a list or dict, skipping dict keys ("io": [...])."""
    out = []
    for m in STRING.finditer(block):
        if re.match(r"\s*:", block[m.end():]):
            continue
        m2 = REQ_NAME.match(m.group(1) if m.group(1) is not None else m.group(2))
        if m2:
            out.append(m2.group(1))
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
    """The bracketed value of every `key = [...]` or `key = {...}` (key is a regex)."""
    out = []
    for m in re.finditer(r"\b(?:" + key + r")\s*=\s*(?=[\[{])", text, re.I):
        out.append(text[m.end():_closing(text, m.end())])
    return out


def _sections(text, name):
    """Bodies of every [name] table (TOML) or section (INI); name is a regex."""
    return [m.group(1) for m in re.finditer(r"^\[" + name + r"\][^\n]*\n(.*?)(?=^\[|\Z)", text, re.M | re.S)]


def _table_keys(body):
    """Package names written as keys in a TOML table: `name = ...` or `"name" = ...`."""
    return [m.group(1) for m in re.finditer(r"^\s*[\"']?([A-Za-z0-9][A-Za-z0-9._\-]*)[\"']?\s*=", body, re.M)]


@_normalized
def pyproject(text):
    out = []
    for block in _values(text, "dependencies|requires"):  # [project], [build-system], inline extras
        out += _quoted(block)
    for body in _sections(text, r"project\.optional-dependencies") + _sections(text, "dependency-groups"):
        for block in _values(body, r"[A-Za-z0-9_.\-]+"):
            out += _quoted(block)
    for body in _sections(text, r"tool\.poetry(?:\.group\.[^\]]+)?\.(?:dev-)?dependencies"):
        out += _table_keys(body)
    return out


@_normalized
def setup_py(text):
    out = []
    for block in _values(text, "install_requires|extras_require|tests_require|requires"):
        out += _quoted(block)
    return out


@_normalized
def setup_cfg(text):
    out = []
    entry = r"=(.*(?:\n[ \t]+.*)*)"  # value on the same line and/or indented lines below
    m = re.search(r"^install_requires\s*" + entry, text, re.M)
    if m:
        out += requirements.names(m.group(1))
    for body in _sections(text, r"options\.extras_require"):
        for m in re.finditer(r"^[A-Za-z0-9_.\-]+\s*" + entry, body, re.M):
            out += requirements.names(m.group(1))
    return out


@_normalized
def conda_env(text):
    """Conda packages, and (name, "pypi") for the packages listed under `- pip:`."""
    out, pip_indent = [], None
    for line in text.splitlines():
        if pip_indent is not None and line.strip() and not line.lstrip().startswith("#") \
                and len(line) - len(line.lstrip()) <= pip_indent:
            pip_indent = None
        if re.match(r"\s*-\s*pip\s*:", line):
            pip_indent = len(line) - len(line.lstrip())
        m = re.match(r"\s*-\s*(?:[A-Za-z0-9._\-]+::)?([A-Za-z0-9][A-Za-z0-9._\-]*)", line)
        if m and m.group(1).lower() not in ("pip", "python", "conda-forge", "defaults"):
            out.append((m.group(1), "pypi") if pip_indent is not None else m.group(1))
    return out


@_normalized
def package_json(text, keys=("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")):
    try:
        j = json.loads(text)
    except ValueError:
        return []
    out = []
    for k in keys:
        if isinstance(j, dict) and isinstance(j.get(k), dict):
            out += list(j[k])
    return out


@_normalized
def toml_tables(text, tables):
    out = []
    for t in tables:
        for body in _sections(text, re.escape(t)):
            out += _table_keys(body)
    return out


@_normalized
def gemfile(text):
    return re.findall(r"^\s*gem\s+[\"']([^\"']+)[\"']", text, re.M)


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
                    out.append(mm.group(1))
    return out


@_normalized
def java(text):
    return re.findall(r"<artifactId>([^<]+)</artifactId>", text) + \
           [m.split(":")[1] for m in re.findall(r"['\"]([\w.\-]+:[\w.\-]+)(?::[^'\"]*)?['\"]", text)]


# (file name, registry of the names it lists, names as written). Registry ids follow Package-URL types.
PARSERS = [
    (re.compile(r"^requirements.*\.txt$", re.I), "pypi", requirements.names),
    (re.compile(r"^pyproject\.toml$", re.I), "pypi", pyproject.names),
    (re.compile(r"^setup\.py$", re.I), "pypi", setup_py.names),
    (re.compile(r"^setup\.cfg$", re.I), "pypi", setup_cfg.names),
    (re.compile(r"^environment.*\.ya?ml$", re.I), "conda", conda_env.names),
    (re.compile(r"^pipfile$", re.I), "pypi", lambda t: toml_tables.names(t, ["packages", "dev-packages"])),
    (re.compile(r"^package\.json$", re.I), "npm", package_json.names),
    (re.compile(r"^composer\.json$", re.I), "composer", lambda t: package_json.names(t, ("require", "require-dev"))),
    (re.compile(r"^gemfile$", re.I), "gem", gemfile.names),
    (re.compile(r"^cargo\.toml$", re.I), "cargo", lambda t: toml_tables.names(t, ["dependencies", "dev-dependencies"])),
    (re.compile(r"^project\.toml$", re.I), "julia", lambda t: toml_tables.names(t, ["deps", "weakdeps"])),
    (re.compile(r"^go\.mod$", re.I), "golang", go_mod.names),
    (re.compile(r"^description$", re.I), "cran", r_description.names),
    (re.compile(r"^(pom\.xml|build\.gradle(\.kts)?)$", re.I), "maven", java.names),
]


def manifest_deps(repo_dir, files):
    """Every dependency declared in the repository's top-level manifests, one record per
    (manifest, registry, name as written): {name (normalized as for claims), written, file, registry}."""
    out, seen = [], set()
    for f in files:
        for rx, registry, names in PARSERS:
            if not rx.match(f):
                continue
            for item in names(read_text(os.path.join(repo_dir, f))):
                written, reg = (item, registry) if isinstance(item, str) else item
                if (f, reg, written) not in seen:
                    seen.add((f, reg, written))
                    out.append({"name": norm_dep(written), "written": written, "file": f, "registry": reg})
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
