"""Draw the accuracy sample: one verdict file per stratum in tests/accuracy/.

    python tests/accuracy/draw.py            # draw into empty files (refuses to overwrite verdicts)
    python tests/accuracy/draw.py --force    # redraw for a new data release (drops all verdicts)
    python tests/accuracy/draw.py --check    # redraw in memory, confirm the files hold the same items

Reproducible: each stratum is shuffled with random.Random(f"{SEED}/{stratum}") over its population
sorted by item id, and the first items whose clones are usable are taken, then a reserve. The seed,
the draw date and the data snapshot (mapping dates, sha256 of every input file, Plug Map commit)
are written into each file. An item is skipped, and the next one taken, when a clone is missing,
its HEAD (read from .git as text, as harvest.read_head does) isn't the recorded commit, or the
cited file isn't in the clone. Skips are listed in the file with the reason.

The clones in cache/repos are read only as text: nothing is fetched, checked out or run.
Set PLUGMAP_CACHE to use a cache outside this checkout. See docs/accuracy.md.
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import random
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from plugmap import accuracy, harvest  # noqa: E402
from plugmap.deplinks import normalize  # noqa: E402
from plugmap.links import tool_key  # noqa: E402

SEED = 20261214
HERE = os.path.dirname(os.path.abspath(__file__))

# name: (kind, sample size, reserve, label)
STRATA = {
    "claims-code": ("claim", 50, 10, "code claims in main code"),
    "claims-dependency": ("claim", 50, 10, "dependency claims (not weak)"),
    "claims-readme": ("claim", 50, 10, "README claims"),
    "claims-code-nonmain": ("claim", 20, 10, "code claims found only in tests or examples (not counted on the site)"),
    "links-names": ("link", 20, 10, "links, tier names (shared profile entry)"),
    "links-domain": ("link", 30, 10, "links, tier domain (shared domain format)"),
    "links-container": ("link", 30, 10, "links, tier container (only container formats shared)"),
    "links-deps": ("deplink", 30, 10, "direct dependency links"),
}
# Direct dependency links are drawn per scope: mostly runtime and optional, a few dev.
DEP_SCOPES = {"runtime": (16, 10), "optional": (10, 10), "dev": (4, 4)}

# Files the sample is drawn from. site/data/index.json is left out: it carries a build time, and
# the vocabulary it holds is reflected in the category files. site/data/accuracy.json is left out
# too: it is computed from the verdicts, so it changes after the draw.
INPUTS = ["data/claims/*.jsonl", "data/tools/*.json", "data/deps/*.json", "data/deplinks.json",
          "data/snapshots.json", "site/data/*.json"]


def rel(p):
    return os.path.relpath(p, ROOT)


def snapshot():
    files = sorted({rel(p) for g in INPUTS for p in glob.glob(os.path.join(ROOT, g))}
                   - {"site/data/index.json", "site/data/accuracy.json"})
    hashes = {}
    for p in files:
        with open(os.path.join(ROOT, p), "rb") as f:
            hashes[p] = hashlib.sha256(f.read()).hexdigest()
    with open(os.path.join(ROOT, "data/snapshots.json"), encoding="utf-8") as f:
        dates = json.load(f)
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = None
    return {"data": dates, "plugmap_commit": commit or None, "sha256": hashes}


def item_id(prefix, *parts):
    return prefix + hashlib.sha1(json.dumps(parts).encode()).hexdigest()[:10]


def evidence_url(repo, commit, file, line=None):
    if not file:
        return None
    sep = "/-/blob/" if "gitlab" in repo else "/blob/"
    return f"{repo.rstrip('/')}{sep}{commit}/{file}" + (f"#L{line}" if line else "")


class Cache:
    """HEAD and file checks against the cached clones, read as text only."""

    def __init__(self):
        self.heads = {}

    def head_ok(self, repo, commit):
        if repo not in self.heads:
            d = harvest.repo_dir(repo)
            self.heads[repo] = harvest.read_head(d) if d and os.path.isdir(os.path.join(d, ".git")) else None
        h = self.heads[repo]
        if h is None:
            return "no cached clone"
        if h != commit:
            return f"clone at {h[:12]}, recorded {commit[:12]}"
        return None

    def file_ok(self, repo, file):
        if not file:
            return None
        p = os.path.join(harvest.repo_dir(repo), file)
        if os.path.islink(p) or not os.path.isfile(p):
            return f"{file} not in the clone"
        return None

    def find_line(self, repo, file, name):
        """First line of a manifest that names the dependency as an entry (case, -, _ and .
        equivalent): the name stands alone, followed by a version, extra, quote, separator or the
        end of the line, so `pvlib-admin@…`, `oemof.solph` and `(wraps tsam)` don't count.
        A pointer for the person checking, not evidence in itself."""
        p = os.path.join(harvest.repo_dir(repo), file)
        if os.path.islink(p) or not os.path.isfile(p):
            return None
        pat = re.compile(r"(?<![A-Za-z0-9_.\-/@(])" + r"[-_.]".join(map(re.escape, re.split(r"[-_.]", name)))
                         + r"(?=\s*(?:[\"'\[;,=<>~!:]|$)|\s+[\"'=<>~!(@])", re.I)
        with open(p, encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f, 1):
                if line.lstrip().startswith("#"):
                    continue
                if pat.search(line):
                    return i
        return None


def pick(population, stratum, n, reserve, check, salt=""):
    """Shuffle `population` (dicts with `id`) with the stratum's seed; take n usable items, then
    `reserve` more. `check(item)` returns a skip reason or None."""
    pop = sorted(population, key=lambda x: x["id"])
    rng = random.Random(f"{SEED}/{stratum}{salt}")
    order = rng.sample(pop, len(pop))
    items, spare, skipped = [], [], []
    for it in order:
        if len(items) >= n and len(spare) >= reserve:
            break
        why = check(it)
        if why:
            skipped.append({"id": it["id"], "reason": why})
            continue
        (items if len(items) < n else spare).append(it)
    return items, spare, skipped


# ---- populations -------------------------------------------------------------------------

def load_claims():
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "data/claims/*.jsonl"))):
        with open(p, encoding="utf-8") as f:
            out += [json.loads(line) for line in f if line.strip()]
    return out


def load_deps():
    """repo -> list of dependency rows from data/deps."""
    out = {}
    for p in sorted(glob.glob(os.path.join(ROOT, "data/deps/*.json"))):
        with open(p, encoding="utf-8") as f:
            for t in json.load(f)["tools"]:
                out[t["repo"]] = t.get("deps") or []
    return out


def claim_item(c, deps, cache):
    it = {"id": item_id("c-", c["repo"], c["commit"], c["method"], c["term"], c["role"], c.get("file"),
                        c.get("line"), c["evidence"]),
          "repo": c["repo"], "commit": c["commit"], "method": c["method"],
          "term": c["term"], "role": c["role"]}
    if c["method"] == "dependency":
        name = c["evidence"].replace("declares dependency ", "", 1)
        rows = [d for d in deps.get(c["repo"], [])
                if normalize("pypi", d["name"]) == normalize("pypi", name) or d["name"] == name]
        it["dependency"] = name
        it["file"] = rows[0]["file"] if rows else None
        it["line"] = cache.find_line(c["repo"], rows[0]["file"], name) if rows else None
        it["manifests"] = sorted({f"{d['file']} ({d['scope']})" for d in rows})
    else:
        it["file"] = c.get("file")
        it["line"] = c.get("line")
    if c["method"] == "code":
        it["where"] = c["where"]
        it["count"] = c.get("count", 1)
    it["evidence"] = c["evidence"]
    it["url"] = evidence_url(c["repo"], c["commit"], it["file"], it.get("line"))
    it.update(verdict=None, reason=None, checked_by=None, confirmed_by=None)
    return it


def claim_check(cache):
    def check(it):
        return cache.head_ok(it["repo"], it["commit"]) or (
            "dependency not found in data/deps" if it["method"] == "dependency" and not it["file"] else None
        ) or cache.file_ok(it["repo"], it["file"])
    return check


def link_population(tier):
    with open(os.path.join(ROOT, "site/data/links.json"), encoding="utf-8") as f:
        links = json.load(f)
    with open(os.path.join(ROOT, "site/data/index.json"), encoding="utf-8") as f:
        vocab = json.load(f)["vocab"]
    tools = {}
    for p in sorted(glob.glob(os.path.join(ROOT, "site/data/*.json"))):
        if os.path.basename(p) in ("index.json", "links.json", "converters.json", "accuracy.json", "report.json"):
            continue
        with open(p, encoding="utf-8") as f:
            for t in json.load(f)["tools"]:
                tools.setdefault(tool_key(t["u"]), t)
    keys = links["tools"]
    out = []
    for w, r, terms in links["links"][tier]:
        tw, tr = tools[keys[w]], tools[keys[r]]
        rows = []
        for term in terms:
            tid, wi, ri = term[:3]
            shared = term[3] if len(term) > 3 else []
            cw, cr = tw["cl"][wi], tr["cl"][ri]
            basis = bool(shared) if tier == "names" else bool(vocab.get(tid, {}).get("sem")) if tier == "domain" else True
            rows.append({"term": tid, "basis": basis,
                         "writer": {"file": cw["f"], "line": cw["l"], "role": cw["r"], "evidence": cw["e"],
                                    "url": evidence_url(tw["u"], tw["k"], cw["f"], cw["l"])},
                         "reader": {"file": cr["f"], "line": cr["l"], "role": cr["r"], "evidence": cr["e"],
                                    "url": evidence_url(tr["u"], tr["k"], cr["f"], cr["l"])},
                         **({"shared": shared} if shared else {})})
        out.append({"id": item_id("l-", tier, tw["u"], tw["k"], tr["u"], tr["k"]),
                    "tier": tier,
                    "writer": {"name": tw["n"], "repo": tw["u"], "commit": tw["k"]},
                    "reader": {"name": tr["n"], "repo": tr["u"], "commit": tr["k"]},
                    "terms": rows,
                    "stated": None, "fit": None, "evidence_ok": None, "reason": None, "checked_by": None, "confirmed_by": None})
    return out


def link_check(cache):
    def check(it):
        for side in ("writer", "reader"):
            why = cache.head_ok(it[side]["repo"], it[side]["commit"])
            if why:
                return f"{side}: {why}"
        for t in it["terms"]:
            if t["basis"]:
                for side in ("writer", "reader"):
                    why = cache.file_ok(it[side]["repo"], t[side]["file"])
                    if why:
                        return f"{side}: {why}"
        return None
    return check


def _import(l):
    """The link's import evidence (data/deplinks.json `import`), with a link to the line."""
    imp = dict(l["import"])
    ev = imp.get("evidence")
    if ev:
        imp["evidence"] = dict(ev, url=evidence_url(l["from"], l["commit"], ev["file"], ev["line"]))
    return imp


def deplink_population(cache):
    with open(os.path.join(ROOT, "data/deplinks.json"), encoding="utf-8") as f:
        links = json.load(f)["links"]
    out = []
    for l in links:
        ev = []
        for e in l["evidence"]:
            row = {k: e[k] for k in ("registry", "name", "file", "scope") if k in e}
            for k in ("extra", "cross_registry", "uuid"):
                if k in e:
                    row[k] = e[k]
            row["line"] = cache.find_line(l["from"], e["file"], e["name"])
            row["url"] = evidence_url(l["from"], l["commit"], e["file"], row["line"])
            ev.append(row)
        out.append({"id": item_id("d-", l["from"], l["commit"], l["to"], l["to_commit"]),
                    "scope": l["scope"],
                    "from": {"repo": l["from"], "commit": l["commit"], "purl": l["from_purl"]},
                    "to": {"repo": l["to"], "commit": l["to_commit"], "purl": l["to_purl"], "declared_in": l["declared_in"]},
                    "evidence": ev,
                    **({"terms": l["terms"]} if l.get("terms") else {}),
                    **({"shared_name": l["shared_name"]} if l.get("shared_name") else {}),
                    **({"import": _import(l)} if l.get("import") else {}),
                    "stated": None, "fit": None, "import_ok": None, "reason": None, "checked_by": None,
                    "confirmed_by": None})
    return out


def deplink_check(cache):
    def check(it):
        for side in ("from", "to"):
            why = cache.head_ok(it[side]["repo"], it[side]["commit"])
            if why:
                return f"{side}: {why}"
        return cache.file_ok(it["from"]["repo"], it["evidence"][0]["file"])
    return check


# ---- draw ----------------------------------------------------------------------------------

def draw():
    cache = Cache()
    claims = load_claims()
    deps = load_deps()
    snap = snapshot()
    today = datetime.date.today().isoformat()
    pops = {
        "claims-code": [c for c in claims if c["method"] == "code" and c.get("where") == "main" and not c["weak"]],
        "claims-dependency": [c for c in claims if c["method"] == "dependency" and not c["weak"]],
        "claims-readme": [c for c in claims if c["method"] == "readme" and not c["weak"]],
        "claims-code-nonmain": [c for c in claims if c["method"] == "code" and c.get("where") != "main" and not c["weak"]],
    }
    out = {}
    for name, (kind, n, reserve, label) in STRATA.items():
        head = {"stratum": name, "kind": kind, "label": label, "seed": SEED, "drawn": today, "snapshot": snap}
        if kind == "claim":
            pop = [claim_item(c, deps, cache) for c in pops[name]]
            if name == "claims-code-nonmain":
                for it in pop:
                    it["about_tool"] = None
            items, spare, skipped = pick(pop, name, n, reserve, claim_check(cache))
        elif kind == "link":
            pop = link_population(name.split("-", 1)[1])
            items, spare, skipped = pick(pop, name, n, reserve, link_check(cache))
        else:
            pop = deplink_population(cache)
            items, spare, skipped = [], [], []
            for scope, (k, r) in DEP_SCOPES.items():
                a, b, c = pick([x for x in pop if x["scope"] == scope], name, k, r, deplink_check(cache), "/" + scope)
                items += a
                spare += b
                skipped += c
            head["scopes"] = {s: k for s, (k, _) in DEP_SCOPES.items()}
        out[name] = dict(head, population=len(pop), size=n, items=items, reserve=spare, skipped=skipped)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--force", action="store_true", help="overwrite verdict files (drops every verdict)")
    ap.add_argument("--check", action="store_true", help="redraw in memory and compare item ids with the files")
    a = ap.parse_args()
    drawn = draw()
    if a.check:
        bad = 0
        for name, s in drawn.items():
            path = os.path.join(HERE, name + ".yml")
            have = accuracy.load(path) if os.path.exists(path) else {}
            if have.get("seed") != SEED:
                print(f"{name}: seed {have.get('seed')} in the file, {SEED} here")
                bad += 1
            # An item skipped while checking is listed under `skipped` and replaced by the next
            # reserve item of its scope, so expect the draw minus those, refilled in reserve order.
            dropped = {x["id"] for x in have.get("skipped") or []}
            for scope in sorted({x.get("scope") for x in s["items"]}, key=str):
                n = sum(1 for x in s["items"] if x.get("scope") == scope)
                pool = [x["id"] for x in s["items"] + s["reserve"] if x.get("scope") == scope and x["id"] not in dropped]
                theirs = {x["id"] for x in have.get("items") or [] if x.get("scope") == scope}
                if set(pool[:n]) != theirs:
                    print(f"{name}{' ' + scope if scope else ''}: items differ from a fresh draw")
                    bad += 1
        print("sample reproduces" if not bad else f"{bad} differences")
        sys.exit(1 if bad else 0)
    for name, s in drawn.items():
        path = os.path.join(HERE, name + ".yml")
        if os.path.exists(path) and not a.force:
            old = accuracy.load(path)
            if any(it.get("verdict") or it.get("stated") for it in old.get("items") or []):
                sys.exit(f"{rel(path)} has verdicts; use --force to redraw and drop them.")
        accuracy.dump(s, path)
        print(f"{name}: {len(s['items'])} items, {len(s['reserve'])} in reserve, "
              f"{len(s['skipped'])} skipped, population {s['population']}")


if __name__ == "__main__":
    main()
