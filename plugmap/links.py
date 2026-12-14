"""Links between tools, computed once from the claims, for the site and for anyone using the data.

Tool B is upstream of tool A (a link B → A) when B writes a specific term in its own code and A
reads the same term in its own code. Only code claims count, because only they carry a direction,
and only calls in main code (`where: main`), because a test that writes a fixture file says little
about what the tool itself writes. Generic terms (`kind: generic`) and weak claims never make a link,
and a tool is never linked to itself.

A second kind of link comes from the manifests (data/deplinks.json, see deplinks.py): tool A declares
tool B's package as a dependency. It is oriented B → A, in the same writer → reader slots: the
dependency is upstream, the dependent builds on it. Only `runtime` and `optional` dependencies
count; one needed only for tests, docs or tooling (`dev`) doesn't, just as a code call found only
in tests doesn't. Whether A's own code imports B's package (imports.py) travels with the link but
doesn't change its tier: a declared dependency that isn't imported stays a direct link, shown as such.

Each link gets one tier, the strongest that the evidence supports (TIERS, strongest first):

    direct      the reader declares the writer's package as a dependency; a pair that also shares
                formats in the same direction keeps those terms
    domain      some shared term is a domain format (`semantic: true` in the vocabulary), which
                fixes what the data means, not only how it is stored
    names       a container format, and the writer's and the reader's files for it have a profile
                entry in common (vocab/profiles.yml: the same variable name or convention in code)
    container   only container formats are shared

The order follows the accuracy sample (docs/accuracy.md, data/accuracy.json): direct dependencies
are mostly imported in main code, and domain links mostly share a data model, while none of the
`names` links was found to fit (the shared ERA5 names came from code that reads weather data, not
from what the writer writes). So `names` ranks just above `container`, not above `domain`.

Tiers are string ids, so a stronger tier can be added at the front of TIERS later without
renumbering anything. The site gets the order from `tiers` in index.json.
"""
import re

TIERS = ("direct", "domain", "names", "container")
# Dependency scopes that make a link (see extract/deps.py); `dev` doesn't.
LINK_SCOPES = ("runtime", "optional")


def tool_key(url):
    """The repository URL without scheme and trailing slash, as the site's routes use it."""
    key = re.sub(r"^https?://", "", url)
    return key[:-1] if key.endswith("/") else key


def directions(claims, terms):
    """What a tool reads and writes in its own code, from its claims in order.

    Returns {"reads": {term: (claim index, profile set)}, "writes": {...}}. The index is the claim's
    position in `claims`; the first claim for a (term, role) is kept (code claims are one per
    term and role anyway)."""
    out = {"reads": {}, "writes": {}}
    for i, c in enumerate(claims):
        t = terms.get(c["term"])
        if (t is None or t["kind"] == "generic" or c.get("weak") or c["method"] != "code"
                or c.get("where", "main") != "main" or c["role"] not in out):
            continue
        out[c["role"]].setdefault(c["term"], (i, frozenset(c.get("profile") or ())))
    return out


def tier_of(shared_terms, terms):
    """The tier of a link through `shared_terms`: [(term id, shared profile entries)], the first
    in TIERS that the terms support."""
    if any(terms[k].get("semantic") for k, _ in shared_terms):
        return "domain"
    if any(shared for _, shared in shared_terms):
        return "names"
    return "container"


def dependency_evidence(deplinks):
    """{(dependency key, dependent key): ([evidence rows], import or None)} from data/deplinks.json
    links, keeping only the rows whose scope makes a link. Pairs left with no row are dropped.
    `import` is the link's import evidence (imports.py): whether the dependent imports it."""
    out = {}
    for d in deplinks:
        rows = [e for e in d["evidence"] if e.get("scope") in LINK_SCOPES]
        if rows:
            prev = out.get((tool_key(d["to"]), tool_key(d["from"])), ([], None))
            out[(tool_key(d["to"]), tool_key(d["from"]))] = (prev[0] + rows, prev[1] or d.get("import"))
    return out


def build_links(tools, terms, deplinks=()):
    """Every directed link between `tools`.

    tools: [(key, claims)] in site order, where claims is the tool's list of non-weak claims in the
    order the site lists them (so a claim index here is an index into the tool's `cl`).
    terms: vocabulary {id: {"kind": ..., "semantic": ...}}.
    deplinks: the links of data/deplinks.json (dependent "from", dependency "to", "evidence").

    Returns a list of links ordered by writer, then reader (positions in `tools`), each
    {"writer": key, "reader": key, "tier": tier id,
     "terms": [{"term": id, "w": writer claim index, "r": reader claim index,
                "shared": sorted profile entries in common}]} with terms in id order.
    A `direct` link also has "deps": the reader's manifest entries naming the writer's package
    ({file, name, scope, extra?, cross_registry?}), and "import" when data/deplinks.json has it:
    whether the reader imports the writer's package ({imported, evidence?: {file, line, text}});
    its terms may be empty.
    A key listed twice is kept at its first position only."""
    seen, sides = set(), []
    for key, claims in tools:
        if key not in seen:
            seen.add(key)
            sides.append((key, directions(claims, terms)))
    readers_of = {}
    for pos, (key, d) in enumerate(sides):
        for term in d["reads"]:
            readers_of.setdefault(term, []).append(pos)
    found = {}  # (writer position, reader position) -> link
    for w_pos, (w_key, w) in enumerate(sides):
        through = {}  # reader position -> [term entries]
        for term in sorted(w["writes"]):
            w_idx, w_pf = w["writes"][term]
            for r_pos in readers_of.get(term, ()):
                if r_pos == w_pos:
                    continue
                r_idx, r_pf = sides[r_pos][1]["reads"][term]
                through.setdefault(r_pos, []).append(
                    {"term": term, "w": w_idx, "r": r_idx, "shared": sorted(w_pf & r_pf)})
        for r_pos, via in through.items():
            found[(w_pos, r_pos)] = {"writer": w_key, "reader": sides[r_pos][0],
                                     "tier": tier_of([(v["term"], v["shared"]) for v in via], terms), "terms": via}
    # One pair, one tier: a dependency makes the pair direct, keeping any formats shared the same way.
    pos = {key: i for i, (key, _) in enumerate(sides)}
    for (w_key, r_key), (rows, imp) in dependency_evidence(deplinks).items():
        if w_key not in pos or r_key not in pos or w_key == r_key:
            continue
        link = found.setdefault((pos[w_key], pos[r_key]), {"writer": w_key, "reader": r_key, "terms": []})
        link.update(tier="direct", deps=[{k: e[k] for k in ("file", "name", "scope", "extra", "cross_registry") if e.get(k)}
                                         for e in rows])
        if imp:
            link["import"] = imp
    return [found[k] for k in sorted(found)]


def _trim(row):
    while row and row[-1] is None:
        row = row[:-1]
    return row


def compact(links):
    """The site file: tools listed once, links grouped by tier as short arrays (see docs/claims.md).

        {"tools": [key, ...],
         "links": {tier: [[writer, reader, [[term, writer claim, reader claim, [shared...]?], ...]], ...]}}

    writer and reader are positions in "tools"; the shared list is left out when empty. Every tier
    in TIERS has a list, possibly empty. A direct link has a fourth element, the dependency entries
    in the reader's manifests: [[file, name as written, scope, extra or null, cross registry]...],
    with trailing empty values left out, and, when known, a fifth: whether the reader imports the
    writer's package, [imported, file, line] with the first import line (file and line only for
    `main` and `examples_or_tests`), and a fourth item, the id of the entry in
    config/corrections.yml, when a reviewed correction set the result (corrections.py)."""
    keys, pos = [], {}

    def ref(key):
        if key not in pos:
            pos[key] = len(keys)
            keys.append(key)
        return pos[key]

    by_tier = {t: [] for t in TIERS}
    for link in links:
        via = [[v["term"], v["w"], v["r"]] + ([v["shared"]] if v["shared"] else []) for v in link["terms"]]
        row = [ref(link["writer"]), ref(link["reader"]), via]
        if link.get("deps"):
            row.append([_trim([d["file"], d["name"], d["scope"], d.get("extra"), d.get("cross_registry")])
                        for d in link["deps"]])
            imp = link.get("import")
            if imp:
                ev = imp.get("evidence") or {}
                row.append(_trim([imp["imported"], ev.get("file"), ev.get("line"), imp.get("corrected")]))
        by_tier[link["tier"]].append(row)
    return {"tools": keys, "links": by_tier}
