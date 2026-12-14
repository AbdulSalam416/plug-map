"""Build the site's data files from the committed claims and tool records.

    site/data/index.json        categories, vocabulary, proposals, headline numbers, snapshot dates
                                (read and extracted)
    site/data/<slug>.json       one per mapped category: tools with their claims (compact keys)
    site/data/links.json        every link between tools, across categories, including declared
                                dependencies from data/deplinks.json (see links.py)
    site/data/converters.json   tools that read one format and write another (see converters.py)
    site/data/accuracy.json     a copy of data/accuracy.json (written by `plugmap accuracy` from the
                                verdict files), for the About page; never edited by hand
    site/data/report.json       the report page's numbers (see report.py)
"""
import json
import os
import shutil
from collections import Counter, defaultdict

import yaml

from . import converters, corrections, report, snapshots
from .accuracy import ACCURACY
from .catalog import category_counts
from .links import TIERS, build_links, compact, tool_key
from .paths import CLAIMS_DIR, DEPLINKS, PROPOSALS, SITE_DATA, SNAPSHOTS, TOOLS_DIR, load_config, slugify
from .paths import project_repo
from .vocab import Vocabulary, load_profiles, pack_names


def _claims(slug):
    path = os.path.join(CLAIMS_DIR, slug + ".jsonl")
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def site_correction(e):
    """A corrections entry as the site shows it: the tool it belongs to as `u` (the dependent, for
    an import), with the claim or link it corrects, why, its source and who reviewed it."""
    keep = ("id", "kind", "term", "role", "method", "file", "line", "action", "to", "dependency",
            "imported", "evidence", "reason", "source", "reviewed_by", "commit")
    out = {k: e[k] for k in keep if k in e}
    out["u"] = e["repo"] if e["kind"] == "claim" else e["from"]
    return out


def build_site_data(log=print):
    cfg = load_config()
    vocab = Vocabulary(pack_names())
    # Catalog totals per category. Saved to data/catalog_counts.json so the site can be rebuilt
    # offline (or in CI) without fetching the catalog again.
    counts_path = os.path.join(os.path.dirname(CLAIMS_DIR), "catalog_counts.json")
    try:
        totals = category_counts()
        with open(counts_path, "w", encoding="utf-8") as f:
            json.dump(totals, f, indent=1, sort_keys=True)
    except SystemExit:
        totals = {}
        if os.path.exists(counts_path):
            with open(counts_path, encoding="utf-8") as f:
                totals = json.load(f)
    snaps = snapshots.load(SNAPSHOTS)
    os.makedirs(SITE_DATA, exist_ok=True)
    # Reviewed corrections (config/corrections.yml), applied to the raw extraction here, so every
    # file below, links and the report included, shows the corrected claims.
    fixes = corrections.load()
    hits = {}
    cats, methods = [], Counter()
    linkable = []  # (tool key, its non-weak claims in site order) for every tool read, in site order
    for c in cfg["categories"]:
        slug = slugify(c["name"])
        has_data = os.path.exists(os.path.join(CLAIMS_DIR, slug + ".jsonl"))
        entry = {"n": c["name"], "slug": slug, "s": "mapped" if has_data else c.get("status", "queued"),
                 "pack": ", ".join(p.title() for p in c.get("pack", [])) or c.get("planned_pack", "Core only"),
                 "total": totals.get(c["name"], 0)}
        if has_data:
            snap = snaps.get(slug)
            if snap:
                # `mapped` keeps its meaning: when the repositories were read (the latest date).
                entry["mapped"] = snap["read"]
                if snap["read_from"] != snap["read"]:
                    entry["mapped_from"] = snap["read_from"]
                entry["extracted"] = snap["extracted"]
            with open(os.path.join(TOOLS_DIR, slug + ".json"), encoding="utf-8") as f:
                tools = json.load(f)
            entry["total"] = entry["total"] or len(tools)
            by_repo, raw = defaultdict(list), defaultdict(list)
            fixed, n = corrections.apply_claims(_claims(slug), fixes)
            hits.update({k: hits.get(k, 0) + v for k, v in n.items()})
            for cl in fixed:
                if cl.get("weak"):
                    continue
                methods[cl["method"]] += 1
                row = {"i": cl["term"], "r": cl["role"], "m": cl["method"], "e": cl["evidence"][:300]}
                if cl.get("file"):
                    row["f"] = cl["file"]
                if cl.get("line"):
                    row["l"] = cl["line"]
                if cl.get("count", 1) > 1:
                    row["n"] = cl["count"]
                if cl.get("where", "main") != "main":  # code call found only in tests or examples
                    row["x"] = cl["where"]
                if cl.get("profile"):  # variable names and conventions in the same file (vocab/profiles.yml)
                    row["pf"] = cl["profile"]
                if cl.get("corrected"):  # its role was corrected (config/corrections.yml)
                    row["cr"] = cl["corrected"]
                by_repo[cl["repo"]].append(row)
                raw[cl["repo"]].append(cl)
            out = [{"n": t["name"], "u": t["repo"], "c": t["category"], "sc": t["sub_category"],
                    "st": t["stars"], "a": t["last_commit"], "d": t["description"][:220],
                    "k": t.get("commit"), "p": t.get("purl"), "pb": t.get("purl_basis"),
                    "cl": by_repo.get(t["repo"], [])}
                   for t in tools if t["read"]]
            linkable += [(tool_key(t["repo"]), raw.get(t["repo"], [])) for t in tools if t["read"]]
            with open(os.path.join(SITE_DATA, slug + ".json"), "w", encoding="utf-8") as f:
                json.dump({"category": c["name"], "tools": out}, f, separators=(",", ":"), ensure_ascii=False)
            entry.update(read=len(out))
            log(f"  site/data/{slug}.json: {len(out)} tools")
        cats.append(entry)
    deplinks = []  # tool A declares tool B's package as a dependency (plugmap deps)
    if os.path.exists(DEPLINKS):
        with open(DEPLINKS, encoding="utf-8") as f:
            deplinks = json.load(f)["links"]
    deplinks, n = corrections.apply_deplinks(deplinks, fixes)
    hits.update(n)
    stale = [e["id"] for e in fixes if not hits.get(e["id"])]
    if stale:
        log(f"  config/corrections.yml: {len(stale)} entries match nothing and were not applied "
            f"(run `python -m plugmap validate`): {', '.join(stale)}")
    links = build_links(linkable, vocab.terms, deplinks)
    with open(os.path.join(SITE_DATA, "links.json"), "w", encoding="utf-8") as f:
        json.dump(compact(links), f, separators=(",", ":"), ensure_ascii=False)
    log(f"  site/data/links.json: {len(links)} links")
    pairs = converters.build_converters(linkable, vocab.terms)
    with open(os.path.join(SITE_DATA, "converters.json"), "w", encoding="utf-8") as f:
        json.dump(converters.compact(pairs), f, separators=(",", ":"), ensure_ascii=False)
    log(f"  site/data/converters.json: {len(pairs)} format pairs")
    # The accuracy sample, copied as is: data/accuracy.json stays the one source of the numbers.
    site_accuracy = os.path.join(SITE_DATA, "accuracy.json")
    if os.path.exists(ACCURACY):
        shutil.copyfile(ACCURACY, site_accuracy)
        log("  site/data/accuracy.json: copied from data/accuracy.json")
    elif os.path.exists(site_accuracy):
        os.remove(site_accuracy)
    # The report page's numbers, from the files written above and data/ (report.py).
    has_report = report.build_report(vocab.terms, report.applied_layers(cfg), log=log, fixes=fixes) is not None
    proposals = []
    if os.path.exists(PROPOSALS):
        with open(PROPOSALS, encoding="utf-8") as f:
            proposals = (yaml.safe_load(f) or {}).get("proposals", [])
    shown = [snaps[c["slug"]] for c in cats if c.get("mapped")]
    read_on = sorted([s["read_from"] for s in shown] + [s["read"] for s in shown])
    extracted = sorted(s["extracted"] for s in shown)
    index = {
        # "snapshot" is when the repositories were read, from data/snapshots.json; "extracted" is
        # when the claims were made from them (later than "snapshot" after a re-extraction);
        # "built" is only when this file was generated, which changes on every rebuild even if
        # the data didn't.
        "snapshot": {"first": read_on[0], "last": read_on[-1]} if read_on else None,
        "extracted": {"first": extracted[0], "last": extracted[-1]} if extracted else None,
        "built": __import__("datetime").date.today().isoformat(),
        "repo": project_repo(cfg),  # Plug Map's own repository, for issue links; null hides them
        "catalog_total": sum(totals.values()) or None,
        "cats": cats,
        "vocab": {k: dict({"l": t["label"], "k": t["kind"], "layer": t["layer"]}, **({"sem": 1} if t.get("semantic") else {}))
                  for k, t in vocab.terms.items()},
        "profiles": {p["id"]: p["label"] for p in load_profiles()},
        "tiers": list(TIERS),  # link tiers in links.json, strongest first
        "accuracy": os.path.exists(ACCURACY),  # site/data/accuracy.json is there for the About page
        "report": has_report,  # site/data/report.json is there for the report page
        "layers": [{"id": "core", "title": "Core · every category", "file": "vocab/core.yml"}]
                  + [{"id": p, "title": p.replace("_", " ").title() + " pack", "file": f"vocab/packs/{p}.yml",
                      "used_by": [c["name"] for c in cfg["categories"] if p in c.get("pack", [])]}
                     for p in pack_names()],
        "methods": dict(methods),
        # Corrections that applied, for the tool pages (docs/corrections.md); stale ones are left out.
        "corrections": [site_correction(e) for e in corrections.applied(fixes, hits)],
        "proposed": [{"n": p["name"], "k": p.get("kind", ""), "from": p.get("found_in", ""),
                      "also": p.get("also_found_in", []), "cat": p.get("category", ""), "r": p.get("role", ""),
                      "q": p.get("quote", ""), "status": p.get("status", "open"), "by": p.get("proposed_by", "")}
                     for p in proposals],
    }
    with open(os.path.join(SITE_DATA, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, separators=(",", ":"), ensure_ascii=False)
    log(f"  site/data/index.json: {sum(1 for c in cats if c['s'] == 'mapped')} mapped categories")
    return index
