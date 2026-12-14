"""The report: how far the evidence for "these tools connect" goes, as numbers for site/data/report.json.

Every number on the site's #/report page comes from here; the page only lays them out. Inputs, all
committed:

    data/deplinks.json        direct dependencies, with whether the dependent imports the package
    data/claims/*.jsonl       read/write calls in each tool's own code, and every other claim
    data/tools/*.json         tool names
    data/accuracy.json        the checked sample: fit per link tier, how many verdicts a person confirmed
    data/snapshots.json       when the repositories were read and the claims extracted
    tests/accuracy/links-domain.yml   the sampled domain links, for the ones judged to fit
    site/data/links.json      every link between tools by tier (written just before, by aggregate.py)

The four findings:

    direct    declared runtime/optional dependencies (the `direct` tier): how many the dependent
              imports in its own code, and which tools most others depend on
    domain    links through a domain format: how many per format, and the sampled ones that fit
    tiers     links per tier next to the sampled share that fits (for `direct`: the share imported
              in main code, which is what the sample checked for a dependency)
    gaps      specific formats read by more tools than write them, and the reverse, from calls in
              main code; protocols and standards of the vocabulary that no tool's code uses

Rates are {k, n, rate, wilson95}, as in data/accuracy.json. See docs/report.md.
"""
import glob
import json
import os
from collections import Counter, defaultdict

from . import snapshots
from .accuracy import ACCURACY, SAMPLE_DIR, load as load_verdicts, rate
from .links import LINK_SCOPES, TIERS, tool_key
from .paths import CLAIMS_DIR, DEPLINKS, SITE_DATA, SNAPSHOTS, TOOLS_DIR

REPORT = os.path.join(SITE_DATA, "report.json")
# A tool is listed among the ones others build on when at least this many tools depend on it.
TOP_MIN_DEPENDENTS = 3
# Import results of a direct link (imports.py), strongest first.
IMPORTED = ("main", "examples_or_tests", "no", "unknown")
# Vocabulary kinds counted as protocols and standards in the gaps finding.
PROTOCOL_KINDS = ("protocol", "standard")


def _main_code(c):
    return c["method"] == "code" and c.get("where", "main") == "main" and not c.get("weak")


def direct_summary(deplinks, names, top_min=TOP_MIN_DEPENDENTS):
    """Direct dependency links (runtime and optional scope, as in links.py) and their import evidence.

    deplinks: the links of data/deplinks.json. names: {tool key: name}.
    Returns counts by scope and by import result, the tools at least `top_min` tools depend on
    (with how many of those import them), and every link not imported in main code."""
    links = [d for d in deplinks if d["scope"] in LINK_SCOPES]
    imported = lambda d: (d.get("import") or {}).get("imported", "unknown")  # noqa: E731
    count = lambda ls: {k: sum(1 for d in ls if imported(d) == k) for k in IMPORTED}  # noqa: E731
    on = defaultdict(list)
    for d in links:
        on[tool_key(d["to"])].append(d)
    top = []
    for key, ls in on.items():
        if len(ls) >= top_min:
            top.append(dict({"key": key, "name": names.get(key, key), "dependents": len(ls)}, **count(ls)))
    top.sort(key=lambda t: (-t["dependents"], -t["main"], t["name"].lower()))
    not_imported = sorted(
        ({"from": tool_key(d["from"]), "from_name": names.get(tool_key(d["from"]), tool_key(d["from"])),
          "to": tool_key(d["to"]), "to_name": names.get(tool_key(d["to"]), tool_key(d["to"])),
          "scope": d["scope"], "imported": imported(d)} for d in links if imported(d) != "main"),
        key=lambda r: (IMPORTED.index(r["imported"]), r["to_name"].lower(), r["from_name"].lower()))
    return {
        "links": len(links),
        "by_scope": {s: dict({"links": sum(1 for d in links if d["scope"] == s)},
                             **count([d for d in links if d["scope"] == s])) for s in LINK_SCOPES},
        "dev_not_counted": sum(1 for d in deplinks if d["scope"] not in LINK_SCOPES),
        "dependents": len({tool_key(d["from"]) for d in links}),
        "depended_on": len(on),
        "imported": count(links),
        "imported_rate": rate(count(links)["main"], len(links)),
        "top_min": top_min,
        "top": top,
        "not_imported": not_imported,
    }


def direct_sample(stratum):
    """From data/accuracy.json's `links-deps`: of the sampled dependencies that make a link
    (runtime and optional), how many the dependent imports in main code; and how often the
    program's import result was right."""
    by = (stratum or {}).get("by_scope") or {}
    k = sum(by[s]["fit"]["fits"] for s in LINK_SCOPES if s in by)
    n = sum(by[s]["n_checked"] for s in LINK_SCOPES if s in by)
    return {"imported": rate(k, n), "import_ok": (stratum or {}).get("import_ok")}


def domain_summary(domain_links, terms, items, stratum):
    """Links through a domain format, per format, with the sample's fit verdicts per format.

    domain_links: the `domain` rows of links.json ([writer, reader, [[term, ...], ...]]; only the
    terms are used). terms: vocabulary.
    items: the items of tests/accuracy/links-domain.yml. stratum: its entry in data/accuracy.json.
    A link with two domain formats counts under each."""
    per = Counter()
    for row in domain_links:
        for k in {t[0] for t in row[2] if terms.get(t[0], {}).get("semantic")}:
            per[k] += 1
    sampled = defaultdict(Counter)
    fits = []
    for it in items:
        basis = sorted({t["term"] for t in it["terms"] if t.get("basis")})
        for k in basis:
            sampled[k][it.get("fit")] += 1
        if it.get("fit") == "fits":
            fits.append({"writer": {"key": tool_key(it["writer"]["repo"]), "name": it["writer"]["name"]},
                         "reader": {"key": tool_key(it["reader"]["repo"]), "name": it["reader"]["name"]},
                         "terms": basis, "reason": it.get("reason"), "id": it.get("id")})
    by_term = [{"term": k, "links": per[k], "sampled": sum(sampled[k].values()),
                "fit": {v: sampled[k][v] for v in ("fits", "partly", "format_only", "no", "unknown")}}
               for k in sorted(set(per) | set(sampled), key=lambda k: (-per[k], k))]
    return {
        "links": len(domain_links),
        "by_term": by_term,
        "sample": {"n": (stratum or {}).get("n_checked", 0), "population": (stratum or {}).get("population"),
                   "fit": (stratum or {}).get("fit"), "fit_rate": (stratum or {}).get("fit_rate"),
                   "fit_or_partly_rate": (stratum or {}).get("fit_or_partly_rate")},
        "fits": sorted(fits, key=lambda f: (f["terms"], f["writer"]["name"].lower(), f["reader"]["name"].lower())),
    }


def tier_terms(rows, tier, terms, top=3):
    """The terms that most often give links their tier, as [{term, links}]: domain formats for
    `domain`, terms with shared names for `names`, every term for `container`; none for `direct`,
    whose tier comes from a manifest."""
    if tier == "direct":
        return []
    c = Counter()
    for row in rows:
        for k in {t[0] for t in row[2] if (tier == "container" or (tier == "domain" and terms.get(t[0], {}).get("semantic"))
                                          or (tier == "names" and len(t) > 3 and t[3]))}:
            c[k] += 1
    return [{"term": k, "links": n} for k, n in sorted(c.items(), key=lambda x: (-x[1], x[0]))[:top]]


def tier_summary(link_counts, strata, direct, by_tier=None, terms=None):
    """Links per tier next to the sampled share that fits. `direct` is the direct_sample() result:
    for a dependency the sample asked whether the dependent imports it in main code.
    by_tier: the link rows of links.json per tier, for the terms behind each tier (optional)."""
    total = sum(link_counts.get(t, 0) for t in TIERS)
    rows = []
    for t in TIERS:
        row = {"tier": t, "links": link_counts.get(t, 0),
               "terms": tier_terms((by_tier or {}).get(t, []), t, terms or {})}
        if t == "direct":
            row.update(measure="imported", sample=direct["imported"])
        else:
            s = strata.get("links-" + t) or {}
            row.update(measure="fits", sample=s.get("fit_rate"), fit=s.get("fit"), population=s.get("population"))
        rows.append(row)
    fmt = [strata.get("links-" + t) or {} for t in TIERS if t != "direct"]
    k = sum((s.get("fit") or {}).get("fits", 0) for s in fmt)
    n = sum(s.get("n_checked", 0) for s in fmt)
    return {"total": total, "tiers": rows, "format_links_fit": rate(k, n)}


def gaps(claims, terms, layers):
    """Specific (not generic) terms read or written in main code: number of tools that read and
    that write each, ordered by the share that writes it, lowest first. And the protocols and
    standards of the given vocabulary layers by what the claims show: used in some tool's main
    code, only mentioned (dependency, README, or code only in tests or examples), or never seen."""
    rw = defaultdict(lambda: {"reads": set(), "writes": set()})
    in_code, seen = defaultdict(set), defaultdict(set)
    for c in claims:
        if c.get("weak") or c["term"] not in terms:
            continue
        seen[c["term"]].add(c["repo"])
        if _main_code(c):
            in_code[c["term"]].add(c["repo"])
            if c["role"] in ("reads", "writes") and terms[c["term"]]["kind"] != "generic":
                rw[c["term"]][c["role"]].add(c["repo"])
    rows = [{"term": k, "reads": len(v["reads"]), "writes": len(v["writes"])} for k, v in rw.items()]
    rows.sort(key=lambda r: (r["writes"] / (r["reads"] + r["writes"]), -r["reads"], r["term"]))
    proto = sorted(k for k, t in terms.items() if t["kind"] in PROTOCOL_KINDS and t.get("layer") in layers)
    code_ = [{"term": k, "tools": len(in_code[k])} for k in proto if in_code[k]]
    mentioned = [{"term": k, "tools": len(seen[k])} for k in proto if seen[k] and not in_code[k]]
    return {
        "read_write": rows,
        "protocols": {
            "total": len(proto),
            "in_code": sorted(code_, key=lambda r: (-r["tools"], r["term"])),
            "mentioned": sorted(mentioned, key=lambda r: (-r["tools"], r["term"])),
            "none": [k for k in proto if not seen[k]],
        },
    }


def snapshot_dates(snaps):
    """When the repositories were read and when the claims were extracted, first and last."""
    if not snaps:
        return None
    read = sorted([s["read_from"] for s in snaps.values()] + [s["read"] for s in snaps.values()])
    ex = sorted(s["extracted"] for s in snaps.values())
    return {"read": {"first": read[0], "last": read[-1]}, "extracted": {"first": ex[0], "last": ex[-1]}}


def summarize(*, deplinks, claims, names, terms, layers, links, accuracy, domain_items, snaps):
    """report.json content from loaded inputs (see build_report for where each comes from)."""
    strata = accuracy.get("strata") or {}
    smp = accuracy.get("sample") or {}
    direct = direct_summary(deplinks, names)
    direct["sample"] = direct_sample(strata.get("links-deps"))
    counts = {t: len(links["links"].get(t, [])) for t in TIERS}
    return {
        "about": "Numbers for the report page (#/report), computed by plugmap/report.py from data/ and "
                 "site/data/. Rates are {k, n, rate, wilson95}. See docs/report.md.",
        "snapshot": snapshot_dates(snaps),
        "sample": {"drawn": smp.get("drawn"), "seed": smp.get("seed"), "checked": accuracy.get("checked"),
                   "confirmed_by_person": accuracy.get("confirmed_by_person"), "agent_only": accuracy.get("agent_only")},
        "direct": direct,
        "domain": domain_summary(links["links"].get("domain", []), terms, domain_items, strata.get("links-domain")),
        "tiers": tier_summary(counts, strata, direct["sample"], links["links"], terms),
        "gaps": gaps(claims, terms, layers),
    }


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build_report(terms, layers, log=print, path=REPORT):
    """Write site/data/report.json. terms: the vocabulary ({id: {kind, layer, semantic, ...}});
    layers: the vocabulary layers applied to the mapped categories ("core" and their packs).
    Needs data/accuracy.json and site/data/links.json; without them no report is written (and an
    old one is removed). Returns the report, or None."""
    links_path = os.path.join(SITE_DATA, "links.json")
    if not (os.path.exists(ACCURACY) and os.path.exists(links_path)):
        if os.path.exists(path):
            os.remove(path)
        return None
    claims, names = [], {}
    for p in sorted(glob.glob(os.path.join(CLAIMS_DIR, "*.jsonl"))):
        with open(p, encoding="utf-8") as f:
            claims += [json.loads(line) for line in f if line.strip()]
    for p in sorted(glob.glob(os.path.join(TOOLS_DIR, "*.json"))):
        for t in _read_json(p):
            names.setdefault(tool_key(t["repo"]), t["name"])
    domain_file = os.path.join(SAMPLE_DIR, "links-domain.yml")
    out = summarize(
        deplinks=_read_json(DEPLINKS)["links"] if os.path.exists(DEPLINKS) else [],
        claims=claims, names=names, terms=terms, layers=set(layers),
        links=_read_json(links_path), accuracy=_read_json(ACCURACY),
        domain_items=(load_verdicts(domain_file).get("items") or []) if os.path.exists(domain_file) else [],
        snaps=snapshots.load(SNAPSHOTS))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
        f.write("\n")
    log(f"  site/data/report.json: {out['tiers']['total']} links, {out['direct']['links']} direct")
    return out
