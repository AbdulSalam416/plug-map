"""The report: how far the evidence for "these tools connect" goes, as numbers for site/data/report.json.

Every number on the site's #/report page comes from here; the page only lays them out. Inputs, all
committed:

    data/deplinks.json        direct dependencies, with whether the dependent imports the package
    data/claims/*.jsonl       read/write calls in each tool's own code, and every other claim
    config/corrections.yml    reviewed corrections, applied to both of the above as on the site
    data/tools/*.json         tool names
    data/accuracy.json        the checked sample: fit per link tier, how many verdicts a person confirmed
    data/snapshots.json       when the repositories were read and the claims extracted
    tests/accuracy/links-domain.yml   the sampled domain links, for the ones judged to fit
    site/data/links.json      every link between tools by tier (written just before, by aggregate.py)
    vocab/                    which terms have code patterns for reading, writing or speaking

The four findings:

    direct    declared runtime/optional dependencies (the `direct` tier): how many the dependent
              imports in its own code, and which tools most others depend on
    domain    links through a domain format: how many per format, and the sampled ones that fit
    tiers     links per tier next to the sampled share that fits; for format links also the plain
              pooled count and a stratified estimate weighted by tier size
    gaps      formats read by more tools than write them (only terms the vocabulary can find both
              ways), terms it can only find one way, and the protocols and standards of the
              vocabulary by what could be detected and where they were found

Rates are {k, n, rate, wilson95}, as in data/accuracy.json. See docs/report.md.
"""
import glob
import json
import os
from collections import Counter, defaultdict

from . import corrections, snapshots
from .accuracy import ACCURACY, SAMPLE_DIR, load as load_verdicts, rate
from .links import LINK_SCOPES, TIERS, tool_key
from .paths import CLAIMS_DIR, DEPLINKS, SITE_DATA, SNAPSHOTS, TOOLS_DIR, load_config, slugify

REPORT = os.path.join(SITE_DATA, "report.json")
LINKS = os.path.join(SITE_DATA, "links.json")
DOMAIN_VERDICTS = os.path.join(SAMPLE_DIR, "links-domain.yml")
# A tool is listed among the ones others build on when at least this many tools depend on it.
TOP_MIN_DEPENDENTS = 3
# Import results of a direct link (imports.py), strongest first. Anything else counts as unknown.
IMPORTED = ("main", "examples_or_tests", "no", "unknown")
# Vocabulary kinds counted as protocols and standards in the gaps finding.
PROTOCOL_KINDS = ("protocol", "standard")
# A term whose read patterns outnumber its write patterns this many times, or the reverse, is flagged:
# its read/write counts partly reflect the vocabulary.
LOPSIDED = 2


def _main_code(c):
    """A non-weak code claim found in the tool's own code. A claim without `where` isn't counted."""
    return c["method"] == "code" and c.get("where") == "main" and not c.get("weak")


def _imported(d):
    v = (d.get("import") or {}).get("imported", "unknown")
    return v if v in IMPORTED else "unknown"


def direct_summary(deplinks, names, top_min=TOP_MIN_DEPENDENTS):
    """Direct dependency links (runtime and optional scope, as in links.py) and their import evidence.

    deplinks: the links of data/deplinks.json. names: {tool key: name}.
    Returns counts by scope and by import result, the tools at least `top_min` tools depend on
    (with how many of those import them), every link not imported in main code, and how many
    import results come from a reviewed correction (config/corrections.yml) rather than the check."""
    links = [d for d in deplinks if d["scope"] in LINK_SCOPES]
    count = lambda ls: {k: sum(1 for d in ls if _imported(d) == k) for k in IMPORTED}  # noqa: E731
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
          "scope": d["scope"], "imported": _imported(d)} for d in links if _imported(d) != "main"),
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
        "corrected": sum(1 for d in links if (d.get("import") or {}).get("corrected")),
        "top_min": top_min,
        "top": top,
        "not_imported": not_imported,
    }


def direct_sample(stratum):
    """From data/accuracy.json's `links-deps`: of the sampled dependencies that make a link
    (runtime and optional), how many the dependent imports in main code, as a plain {k, n}: the
    sample is stratified by scope, so a pooled interval would misstate it. And how often the
    program's import result was right (`import_ok`, every sampled link)."""
    by = (stratum or {}).get("by_scope") or {}
    k = sum(by[s]["fit"]["fits"] for s in LINK_SCOPES if s in by)
    n = sum(by[s]["n_checked"] for s in LINK_SCOPES if s in by)
    return {"imported": {"k": k, "n": n}, "import_ok": (stratum or {}).get("import_ok")}


def _basis_line(item, terms):
    """The writer's and the reader's evidence URL for the term that gives a sampled link its tier."""
    for t in item.get("terms") or []:
        if t["term"] in terms:
            return (t.get("writer") or {}).get("url"), (t.get("reader") or {}).get("url")
    return None, None


def domain_summary(domain_links, terms, items, stratum):
    """Links through a domain format, per format, with the sample's fit verdicts per format.

    domain_links: the `domain` rows of links.json ([writer, reader, [[term, ...], ...]]; only the
    terms are used). terms: vocabulary. items: the items of tests/accuracy/links-domain.yml.
    stratum: its entry in data/accuracy.json. A link with two domain formats counts under each."""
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
            w_url, r_url = _basis_line(it, set(basis))
            fits.append({"writer": {"key": tool_key(it["writer"]["repo"]), "name": it["writer"]["name"], "url": w_url},
                         "reader": {"key": tool_key(it["reader"]["repo"]), "name": it["reader"]["name"], "url": r_url},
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


def stratified_fit(rows):
    """Estimated share of all format links that fit: each tier's sampled fit rate weighted by its
    number of links (a stratified estimate; the strata were sampled at very different rates, so the
    plain pooled count would overweight the small tiers). Tiers without a checked sample are left
    out, and `weights` says which tiers count and how much. No interval: see the page."""
    used = [r for r in rows if r.get("sample") and r["sample"].get("n")]
    total = sum(r["links"] for r in used)
    if not total:
        return None
    est = sum(r["links"] * r["sample"]["k"] / r["sample"]["n"] for r in used) / total
    return {"rate": round(est, 4), "links": total,
            "weights": [{"tier": r["tier"], "links": r["links"], "weight": round(r["links"] / total, 4),
                         "k": r["sample"]["k"], "n": r["sample"]["n"]} for r in used]}


def tier_summary(link_counts, strata, direct, by_tier=None, terms=None):
    """Links per tier next to the sampled share that fits. `direct` is the direct_sample() result:
    for a dependency the sample asked whether the dependent imports it, a different question from
    whether two tools' data fit, so its row has measure "imported" and isn't pooled with the others.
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
            # `whole`: the sample is (nearly) the whole tier, so it describes this release itself and
            # its interval only matters for generalising to later releases.
            pop, checked = s.get("population"), s.get("n_checked") or 0
            row.update(measure="fits", sample=s.get("fit_rate"), fit=s.get("fit"), population=pop,
                       whole=bool(pop) and checked >= 0.9 * pop)
        rows.append(row)
    fmt = [r for r in rows if r["measure"] == "fits"]
    k = sum((r.get("fit") or {}).get("fits", 0) for r in fmt)
    n = sum((r.get("sample") or {}).get("n") or 0 for r in fmt)
    return {"total": total, "tiers": rows, "format_links_fit": {"k": k, "n": n},
            "format_links_estimate": stratified_fit(fmt)}


def _patterns(term):
    """Code patterns of a vocabulary term, by role: {"reads": n, "writes": n, ...}."""
    return dict(Counter(p.get("role") for p in term.get("code") or []))


def gaps(claims, terms, layers):
    """Formats by how many tools read and write them in main code, and protocols and standards by
    what could be found.

    read_write: specific (not generic) terms read or written in main code that the vocabulary has
    both read and write code patterns for, ordered by the share of tools that write them, lowest
    first. A term with patterns for one direction only would show a gap the vocabulary makes, so
    those are listed apart (`one_way`). `patterns` gives the counts per role; `lopsided` flags terms
    with LOPSIDED times more patterns one way than the other.

    protocols: the protocol and standard terms of the given layers, each with whether the
    vocabulary has a code pattern for it and the number of tools with a claim of each kind: `code`
    (main code), `code_other` (only tests or examples), `dependency`, `readme`."""
    rw = defaultdict(lambda: {"reads": set(), "writes": set()})
    found = defaultdict(lambda: defaultdict(set))
    for c in claims:
        if c.get("weak") or c["term"] not in terms:
            continue
        where = "code" if _main_code(c) else "code_other" if c["method"] == "code" else c["method"]
        found[c["term"]][where].add(c["repo"])
        if where == "code" and c["role"] in ("reads", "writes") and terms[c["term"]]["kind"] != "generic":
            rw[c["term"]][c["role"]].add(c["repo"])
    rows, one_way = [], []
    for k, v in rw.items():
        pat = _patterns(terms[k])
        row = {"term": k, "reads": len(v["reads"]), "writes": len(v["writes"]),
               "patterns": {"reads": pat.get("reads", 0), "writes": pat.get("writes", 0)}}
        if row["patterns"]["reads"] and row["patterns"]["writes"]:
            a, b = row["patterns"]["reads"], row["patterns"]["writes"]
            row["lopsided"] = max(a, b) >= LOPSIDED * min(a, b)
            rows.append(row)
        else:
            row["missing"] = "writes" if row["patterns"]["reads"] else "reads"
            one_way.append(row)
    rows.sort(key=lambda r: (r["writes"] / (r["reads"] + r["writes"]), -r["reads"], r["term"]))
    one_way.sort(key=lambda r: (-(r["reads"] + r["writes"]), r["term"]))
    proto = []
    for k in sorted(t for t, d in terms.items() if d["kind"] in PROTOCOL_KINDS and d.get("layer") in layers):
        f = found.get(k, {})
        proto.append({"term": k, "code_pattern": bool(terms[k].get("code")),
                      "found": {w: len(f.get(w, ())) for w in ("code", "code_other", "dependency", "readme")}})
    return {"read_write": rows, "one_way": one_way, "protocols": protocol_groups(proto)}


def protocol_groups(proto):
    """The protocol and standard terms grouped by what could be detected and where they were found.

    detectable (a code pattern exists): in_code, only_elsewhere (dependency, README, or code only in
    tests or examples), nowhere. not_detectable (no code pattern; only dependency and README rules
    can find it): in_dependency, readme_only, nowhere."""
    det = [p for p in proto if p["code_pattern"]]
    nod = [p for p in proto if not p["code_pattern"]]
    tools = lambda p, *ws: max(p["found"][w] for w in ws)  # noqa: E731  (tools with the most telling kind)
    seen = lambda p: any(p["found"].values())  # noqa: E731
    by_count = lambda rows, *ws: sorted(  # noqa: E731
        ({"term": p["term"], "tools": tools(p, *ws), "found": p["found"]} for p in rows), key=lambda r: (-r["tools"], r["term"]))
    return {
        "total": len(proto),
        "with_code_pattern": len(det),
        "detectable": {
            "in_code": by_count([p for p in det if p["found"]["code"]], "code"),
            "only_elsewhere": by_count([p for p in det if seen(p) and not p["found"]["code"]], "code_other", "dependency", "readme"),
            "nowhere": [p["term"] for p in det if not seen(p)],
        },
        "not_detectable": {
            "in_dependency": by_count([p for p in nod if p["found"]["dependency"]], "dependency"),
            "readme_only": by_count([p for p in nod if seen(p) and not p["found"]["dependency"]], "readme", "code_other"),
            "nowhere": [p["term"] for p in nod if not seen(p)],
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


def applied_layers(cfg=None):
    """The vocabulary layers applied to the mapped categories: core, and the packs of every
    category that has a claims file."""
    cfg = cfg or load_config()
    return {"core"} | {p for c in cfg["categories"]
                       if os.path.exists(os.path.join(CLAIMS_DIR, slugify(c["name"]) + ".jsonl"))
                       for p in c.get("pack", [])}


def compute(terms=None, layers=None, accuracy_path=ACCURACY, links_path=LINKS, domain_path=DOMAIN_VERDICTS,
            fixes=None):
    """The report from the committed files, or None when data/accuracy.json or site/data/links.json
    is missing. terms: the vocabulary ({id: {kind, layer, semantic, code, ...}}); layers: the
    vocabulary layers applied to the mapped categories. Both default to what the repository has.
    fixes: the corrections entries (default: config/corrections.yml), applied to the claims and
    direct links as aggregate.py applies them to the site."""
    if not (os.path.exists(accuracy_path) and os.path.exists(links_path)):
        return None
    if terms is None:
        from .vocab import Vocabulary, pack_names
        terms = Vocabulary(pack_names()).terms
    if layers is None:
        layers = applied_layers()
    claims, names = [], {}
    for p in sorted(glob.glob(os.path.join(CLAIMS_DIR, "*.jsonl"))):
        with open(p, encoding="utf-8") as f:
            claims += [json.loads(line) for line in f if line.strip()]
    for p in sorted(glob.glob(os.path.join(TOOLS_DIR, "*.json"))):
        for t in _read_json(p):
            names.setdefault(tool_key(t["repo"]), t["name"])
    fixes = corrections.load() if fixes is None else fixes
    claims = corrections.apply_claims(claims, fixes)[0]
    deplinks = corrections.apply_deplinks(_read_json(DEPLINKS)["links"] if os.path.exists(DEPLINKS) else [], fixes)[0]
    return summarize(
        deplinks=deplinks,
        claims=claims, names=names, terms=terms, layers=set(layers),
        links=_read_json(links_path), accuracy=_read_json(accuracy_path),
        domain_items=(load_verdicts(domain_path).get("items") or []) if os.path.exists(domain_path) else [],
        snaps=snapshots.load(SNAPSHOTS))


def dumps(report):
    return json.dumps(report, indent=1, ensure_ascii=False) + "\n"


def build_report(terms=None, layers=None, log=print, path=REPORT, **inputs):
    """Write site/data/report.json (see compute()). Without its inputs no report is written, and an
    old one is removed. Returns the report, or None."""
    out = compute(terms, layers, **inputs)
    if out is None:
        if os.path.exists(path):
            os.remove(path)
        return None
    with open(path, "w", encoding="utf-8") as f:
        f.write(dumps(out))
    log(f"  site/data/report.json: {out['tiers']['total']} links, {out['direct']['links']} direct")
    return out
