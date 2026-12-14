"""Run one category end to end: select -> harvest -> extract -> write claims and tool records.

Outputs (all committed, so the site works without re-running):
    data/claims/<slug>.jsonl   one claim per line (the core dataset)
    data/tools/<slug>.json     one record per tool in the category, with the commit read and the
                               day that commit was obtained (`read_on`)
    data/snapshots.json        per category: when the repositories were read and when the claims
                               were extracted (see plugmap/snapshots.py)

`read_on` is the day the recorded commit was obtained, not the day of the run. A tool cloned in
this run (always, with refresh=True) gets today. A cached clone at the commit already recorded
for the tool keeps the date recorded for it. A cached clone at another commit (cloned by a run
of another category that lists the same repository) takes the date recorded there for that
commit, or today if none is.
With reextract=True nothing is cloned or fetched: every tool read before must have a cached
clone at its recorded commit, so only the extraction changes and every `read_on` stays.
"""
import json
import os
import re
import time

from . import catalog, harvest, snapshots
from .extract import code as code_reader
from .extract import deps as deps_reader
from .extract import readme as readme_reader
from .paths import CLAIMS_DIR, SNAPSHOTS, TOOLS_DIR, category_entry, slugify
from .purl import from_repo_url, purl_for
from .vocab import Vocabulary


def home_terms(vocab, tool_name):
    """Terms whose home repository is this tool (pvlib-python is pvlib; it doesn't 'use' pvlib)."""
    n = tool_name.strip().lower()
    return {k for k, t in vocab.terms.items() if n in [h.lower() for h in t.get("home_repos", [])]}


def own_names(tool_name, repo_url=None):
    """The names a README uses for its own tool: the catalog name and the repository name."""
    names = {tool_name.strip()}
    if repo_url:
        names.add(re.sub(r"\.git$", "", repo_url.rstrip("/").split("/")[-1]))
    return names


def extract_tool(vocab, repo_dir, files, tool_name, repo_url=None):
    home = home_terms(vocab, tool_name)
    found = deps_reader.claims(vocab, repo_dir, files, home)
    found += readme_reader.claims(vocab, repo_dir, files, home, own_names(tool_name, repo_url))
    code_claims, nfiles = code_reader.claims(vocab, repo_dir)
    found += [c for c in code_claims if c["term"] not in home]
    return found, nfiles


def record_snapshot(slug, read=None, extracted=None, read_from=None, extractor=None):
    """Record a category's dates in data/snapshots.json (see plugmap/snapshots.py) and return its
    entry. `record_snapshot(slug, day)` records it as read and extracted on `day`; dates default
    to today."""
    snaps = snapshots.load(SNAPSHOTS)
    read = read or snapshots.today()
    entry = {"read": read, "read_from": read_from or read, "extracted": extracted or read}
    if extractor:
        entry["extractor"] = extractor
    snaps[slug] = entry
    snapshots.save(snaps, SNAPSHOTS)
    return entry


def _load_tools(slug):
    path = os.path.join(TOOLS_DIR, slug + ".json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _read_on_elsewhere(slug, snaps):
    """{(repo, commit): read_on} from the other mapped categories, for a repository that more
    than one category lists."""
    out = {}
    if not os.path.isdir(TOOLS_DIR):
        return out
    for name in sorted(os.listdir(TOOLS_DIR)):
        other = name[:-5]
        if not name.endswith(".json") or other == slug:
            continue
        fallback = snaps.get(other, {}).get("read")  # data recorded before read_on existed
        for t in _load_tools(other) or []:
            day = t.get("read_on") or fallback
            if t.get("read") and t.get("commit") and day:
                key = (t["repo"], t["commit"])
                out[key] = max(day, out.get(key, day))  # the clone in the cache is the latest one
    return out


def cached_harvest(name):
    """For `run --reextract`: every repository of the category from its cached clone, without
    cloning or fetching anything. Returns (harvest records by URL, problems).
    A problem is a tool read before whose clone is missing or at another commit than the one
    recorded, or a tool the catalog now lists that was never mapped; any problem means the
    category can't be re-extracted. Tools that couldn't be read before stay unread, with their
    recorded error."""
    entry = category_entry(name)
    slug = slugify(entry["name"])
    prev = _load_tools(slug)
    if prev is None:
        return {}, [f"{entry['name']}: not mapped yet (no data/tools/{slug}.json); map it without --reextract first"]
    prev = {t["repo"]: t for t in prev}
    got, problems = {}, []
    for url in sorted({r["git_url"].strip() for r in catalog.projects(entry["name"]) if r["git_url"].strip()}):
        p = prev.get(url)
        if p is None:
            problems.append(f"{url}: new in the catalog, no recorded commit")
        elif not p.get("read"):
            got[url] = {"url": url, "ok": False, "files": [], "commit": None, "error": p.get("error") or "not read"}
        else:
            h = harvest.from_cache(url)
            if not h["ok"]:
                problems.append(f"{url}: {h['error']} (recorded commit {p['commit']})")
            elif h["commit"] != p["commit"]:
                problems.append(f"{url}: cached clone is at {h['commit']}, the recorded commit is {p['commit']}")
            else:
                if p.get("warning") and not h.get("warning"):  # same clone, same missing files
                    h["warning"] = p["warning"]
                got[url] = h
    return got, [f"{entry['name']}: {x}" for x in problems]


def run_category(name, refresh=False, workers=12, log=print, reextract=False):
    """Map one category. With reextract=True, only from the cached clones at the recorded commits
    (cached_harvest); stops before writing anything if that isn't possible."""
    if refresh and reextract:
        raise ValueError("refresh and reextract exclude each other")
    entry = category_entry(name)
    vocab = Vocabulary(entry.get("pack", []))
    rows = catalog.projects(entry["name"])
    if not rows:
        raise SystemExit(f'No projects found for category "{entry["name"]}" in the catalog.')
    slug = slugify(entry["name"])
    log(f'{entry["name"]}: {len(rows)} projects in the catalog; vocabulary: core + {entry.get("pack") or "no pack"}')

    day = snapshots.today()
    snaps = snapshots.load(SNAPSHOTS)
    prev_snap = snaps.get(slug, {})
    prev = {t["repo"]: t for t in _load_tools(slug) or []}
    t0 = time.time()
    if reextract:
        got, problems = cached_harvest(entry["name"])
        if problems:
            raise SystemExit("Can't re-extract from the cache:\n  " + "\n  ".join(problems))
        log(f"  re-extracting from {sum(1 for h in got.values() if h['ok'])} cached clones at the recorded commits")
    else:
        urls = sorted({r["git_url"].strip() for r in rows if r["git_url"].strip()})
        step = max(1, len(urls) // 5)
        got = harvest.harvest_many(urls, workers=workers, refresh=refresh,
                                   progress=lambda i, n: log(f"  harvested {i}/{n}") if i % step == 0 or i == n else None)
        log(f"  harvest done in {time.time() - t0:.0f}s")
    elsewhere = None

    def read_on(url, h):
        nonlocal elsewhere
        if h.get("fetched"):
            return day
        p = prev.get(url)
        if p and p.get("read") and p.get("commit") == h["commit"]:
            return p.get("read_on") or prev_snap.get("read") or day
        if elsewhere is None:
            elsewhere = _read_on_elsewhere(slug, snaps)
        return elsewhere.get((url, h["commit"]), day)

    os.makedirs(CLAIMS_DIR, exist_ok=True)
    os.makedirs(TOOLS_DIR, exist_ok=True)
    tools, nclaims = [], 0
    with open(os.path.join(CLAIMS_DIR, slug + ".jsonl"), "w", encoding="utf-8") as out:
        for r in rows:
            url = r["git_url"].strip()
            h = got.get(url) or {"ok": False, "error": "no repository URL", "files": [], "commit": None}
            rec = {"name": r["project_names"].strip(), "repo": url, "category": r["category"],
                   "sub_category": r["sub_category"], "description": (r["description"] or "")[:300],
                   "stars": int(float(r["stars"] or 0)), "last_commit": (r["latest_commit_activity"] or "")[:10],
                   "read": h["ok"], "error": h.get("error"), "commit": h.get("commit"), "source_files": 0}
            if h["ok"]:
                rec["read_on"] = read_on(url, h)
            if h.get("warning"):  # read, but possibly with fewer source files than the current SPARSE list
                rec["warning"] = h["warning"]
            if h["ok"]:
                purl, basis = purl_for(h["dir"], h["files"], url)
                found, nfiles = extract_tool(vocab, h["dir"], h["files"], rec["name"], url)
                rec.update(purl=purl, purl_basis=basis, source_files=nfiles)
                for c in found:
                    c.update(tool=purl, repo=url, layer=vocab.terms[c["term"]]["layer"], commit=h["commit"])
                    out.write(json.dumps(c, ensure_ascii=False) + "\n")
                    nclaims += 1
            else:
                rec.update(purl=from_repo_url(url) if url else None, purl_basis="repository" if url else None)
            tools.append(rec)
    with open(os.path.join(TOOLS_DIR, slug + ".json"), "w", encoding="utf-8") as f:
        json.dump(tools, f, indent=1, ensure_ascii=False)
    days = sorted(t["read_on"] for t in tools if t["read"])
    snap = record_snapshot(slug, read=days[-1] if days else prev_snap.get("read", day),
                           read_from=days[0] if days else prev_snap.get("read_from", day),
                           extracted=day, extractor=snapshots.extractor_state())
    read = sum(t["read"] for t in tools)
    log(f"  {read}/{len(tools)} tools read, {nclaims} claims -> data/claims/{slug}.jsonl")
    span = snap["read"] if snap["read_from"] == snap["read"] else f'{snap["read_from"]} to {snap["read"]}'
    log(f"  repositories read {span}; claims extracted {day} (extractor {snap['extractor']})")
    warned = sum(1 for t in tools if t.get("warning"))
    if warned:
        log(f"  {warned} tools read with a warning (see \"warning\" in data/tools/{slug}.json); run again to retry")
    return {"category": entry["name"], "tools": len(tools), "read": read, "claims": nclaims, "snapshot": snap}
