"""
Derive a Package-URL (https://github.com/package-url/purl-spec) for each tool from the
package name declared in its manifests. Declared names are not checked against a
registry, so each result carries a 'basis' field saying where it came from.
Falls back to the repository itself (pkg:github / pkg:gitlab).
"""
import json, os, re
from urllib.parse import quote

def _read(path):
    try:
        if os.path.islink(path) or os.path.getsize(path) > 400_000:
            return ""
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""

def pep503(name):
    return re.sub(r"[-_.]+", "-", name).lower()

def _pyproject(t):
    m = re.search(r"^\[project\]\s*(?:\n(?!\[).*)*?\nname\s*=\s*[\"']([^\"']+)[\"']", t, re.M) or \
        re.search(r"^\[tool\.poetry\]\s*(?:\n(?!\[).*)*?\nname\s*=\s*[\"']([^\"']+)[\"']", t, re.M)
    return m and m.group(1)

def _setup_cfg(t):
    m = re.search(r"^\[metadata\][^\[]*?^name\s*=\s*([A-Za-z0-9._-]+)", t, re.M | re.S)
    return m and m.group(1)

def _setup_py(t):
    m = re.search(r"\bname\s*=\s*[\"']([A-Za-z0-9._-]+)[\"']", t)
    return m and m.group(1)

def _package_json(t):
    try:
        name = json.loads(t).get("name")
    except (ValueError, AttributeError):
        return None
    return name if isinstance(name, str) and name else None

def _cargo(t):
    m = re.search(r"^\[package\][^\[]*?^name\s*=\s*\"([^\"]+)\"", t, re.M | re.S)
    return m and m.group(1)

def _description(t):
    m = re.search(r"^Package:\s*([A-Za-z0-9.]+)", t, re.M)
    return m and m.group(1)

def _go_mod(t):
    m = re.search(r"^module\s+(\S+)", t, re.M)
    return m and m.group(1)

def _julia(t):
    """`name = "..."` before the first [table] of a Julia Project.toml."""
    m = re.match(r"(?:(?!^\[).*\n)*?^name\s*=\s*\"([^\"]+)\"", t, re.M)
    return m and m.group(1)

def julia_uuid(t):
    m = re.match(r"(?:(?!^\[).*\n)*?^uuid\s*=\s*\"([0-9a-fA-F-]{36})\"", t, re.M)
    return m and m.group(1).lower()

def unpublishable(registry, text):
    """True when the manifest tells the registry to refuse the package (npm "private": true,
    the PyPI classifier "Private :: Do Not Upload"), so its name isn't a registry name."""
    if registry == "npm":
        try:
            return json.loads(text).get("private") is True
        except (ValueError, AttributeError):
            return False
    return registry == "pypi" and "Private :: Do Not Upload" in text

def _npm_purl(name):
    if name.startswith("@") and "/" in name:
        scope, pkg = name.split("/", 1)
        return f"pkg:npm/{quote(scope)}/{pkg}"
    return "pkg:npm/" + name

# (manifest, registry, name reader, Package-URL from the name or None). Order is precedence.
# Manifests with no Package-URL function are read for matching dependencies only
# (deplinks.py): adding them to the PURL would change the ids already in data/.
DECLARATIONS = [
    ("pyproject.toml", "pypi", _pyproject, lambda n: "pkg:pypi/" + pep503(n)),
    ("setup.cfg", "pypi", _setup_cfg, lambda n: "pkg:pypi/" + pep503(n)),
    ("setup.py", "pypi", _setup_py, lambda n: "pkg:pypi/" + pep503(n)),
    ("package.json", "npm", _package_json, _npm_purl),
    ("cargo.toml", "cargo", _cargo, lambda n: "pkg:cargo/" + n),
    ("description", "cran", _description, lambda n: "pkg:cran/" + n),
    ("go.mod", "golang", _go_mod, lambda n: "pkg:golang/" + n),
    ("project.toml", "julia", _julia, None),
]
BASIS = {"cargo.toml": "Cargo.toml", "description": "DESCRIPTION", "project.toml": "Project.toml"}

def declared_names(repo_dir, files):
    """Every package name the repository declares for itself, in precedence order:
    [{registry, name, file, purl (None for match-only manifests), uuid (Julia), private}]."""
    f = {x.lower(): x for x in files}
    out = []
    for manifest, registry, read, to_purl in DECLARATIONS:
        if manifest not in f:
            continue
        text = _read(os.path.join(repo_dir, f[manifest]))
        name = read(text)
        if name:
            d = {"registry": registry, "name": name, "file": f[manifest],
                 "purl": to_purl(name) if to_purl else None}
            if registry == "julia" and julia_uuid(text):
                d["uuid"] = julia_uuid(text)
            if unpublishable(registry, text):
                d["private"] = True
            out.append(d)
    return out

def declared(repo_dir, files):
    for d in declared_names(repo_dir, files):
        if d["purl"]:
            return d["purl"], BASIS.get(d["file"].lower(), d["file"].lower())
    return None, None

def from_repo_url(url):
    m = re.match(r"https?://(github\.com|gitlab\.com|bitbucket\.org)/([^/]+)/(.+?)(?:\.git)?/?$", url.strip())
    if not m:
        return None
    host, owner, name = m.groups()
    t = {"github.com": "github", "gitlab.com": "gitlab", "bitbucket.org": "bitbucket"}[host]
    return f"pkg:{t}/{owner.lower()}/{name.lower()}" if t == "github" else f"pkg:{t}/{owner}/{name}"

def purl_for(repo_dir, files, url):
    p, basis = declared(repo_dir, files)
    if p:
        return p, "declared in " + basis
    p = from_repo_url(url)
    return (p, "repository") if p else (None, None)
