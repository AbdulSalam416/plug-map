"""Links between tools, computed once from the claims, for the site and for anyone using the data.

Tool B is upstream of tool A (a link B → A) when B writes a specific term in its own code and A
reads the same term in its own code. Only code claims count, because only they carry a direction,
and only calls in main code (`where: main`), because a test that writes a fixture file says little
about what the tool itself writes. Generic terms (CSV, JSON, ...) and weak claims never make a link,
and a tool is never linked to itself.

Each link gets one tier, the strongest that the evidence supports (TIERS, strongest first):

    names       the writer's and the reader's files for some shared term have a profile entry in
                common (same CF standard name, ERA5 variable or CF conventions marker)
    domain      some shared term is a domain format (`semantic: true` in the vocabulary), which
                fixes what the data means, not only how it is stored
    container   only container formats are shared

Tiers are string ids, so a stronger tier can be added at the front of TIERS later without
renumbering anything. The site gets the order from `tiers` in index.json.
"""
import re

TIERS = ("names", "domain", "container")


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
    """The tier of a link through `shared_terms`: [(term id, shared profile entries)]."""
    if any(shared for _, shared in shared_terms):
        return "names"
    if any(terms[k].get("semantic") for k, _ in shared_terms):
        return "domain"
    return "container"


def build_links(tools, terms):
    """Every directed link between `tools`.

    tools: [(key, claims)] in site order, where claims is the tool's list of non-weak claims in the
    order the site lists them (so a claim index here is an index into the tool's `cl`).
    terms: vocabulary {id: {"kind": ..., "semantic": ...}}.

    Returns a list of links ordered by writer, then reader (positions in `tools`), each
    {"writer": key, "reader": key, "tier": tier id,
     "terms": [{"term": id, "w": writer claim index, "r": reader claim index,
                "shared": sorted profile entries in common}]} with terms in id order.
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
    links = []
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
        for r_pos in sorted(through):
            via = through[r_pos]
            links.append({"writer": w_key, "reader": sides[r_pos][0],
                          "tier": tier_of([(v["term"], v["shared"]) for v in via], terms), "terms": via})
    return links


def compact(links):
    """The site file: tools listed once, links grouped by tier as short arrays (see docs/claims.md).

        {"tools": [key, ...],
         "links": {tier: [[writer, reader, [[term, writer claim, reader claim, [shared...]?], ...]], ...]}}

    writer and reader are positions in "tools"; the shared list is left out when empty. Every tier
    in TIERS has a list, possibly empty."""
    keys, pos = [], {}

    def ref(key):
        if key not in pos:
            pos[key] = len(keys)
            keys.append(key)
        return pos[key]

    by_tier = {t: [] for t in TIERS}
    for link in links:
        via = [[v["term"], v["w"], v["r"]] + ([v["shared"]] if v["shared"] else []) for v in link["terms"]]
        by_tier[link["tier"]].append([ref(link["writer"]), ref(link["reader"]), via])
    return {"tools": keys, "links": by_tier}
