"""Tools that read one format and write another, for the site and for anyone using the data.

A conversion A → B by tool T means T reads A and writes B in its own code, by the same rules as a
link (links.py): code claims only, calls in main code only (`where: main`), never generic terms
(`kind: generic`) or weak claims, and A is not B. Both calls are in the tool, but that doesn't show
they are one code path: the tool may read A for one feature and write B for another. So a
conversion says "this tool could turn A into B", and points at the two claims so anyone can check.
"""
from .links import directions


def build_converters(tools, terms):
    """Every (read term, written term) pair and the tools that have both.

    tools: [(key, claims)] in site order, as for links.build_links; a key listed twice is kept at
    its first position only. terms: vocabulary {id: {"kind": ...}}.

    Returns a list of pairs, most tools first, then by term ids:
    [{"from": term, "to": term, "tools": [{"tool": key, "r": read claim index, "w": write claim index}]}],
    with tools in site order. The claim indices are positions in the tool's claim list."""
    seen, by_pair = set(), {}
    for key, claims in tools:
        if key in seen:
            continue
        seen.add(key)
        d = directions(claims, terms)
        for a in sorted(d["reads"]):
            for b in sorted(d["writes"]):
                if a != b:
                    by_pair.setdefault((a, b), []).append(
                        {"tool": key, "r": d["reads"][a][0], "w": d["writes"][b][0]})
    pairs = [{"from": a, "to": b, "tools": ts} for (a, b), ts in by_pair.items()]
    pairs.sort(key=lambda p: (-len(p["tools"]), p["from"], p["to"]))
    return pairs


def compact(pairs):
    """The site file: tools listed once, pairs as short arrays (see docs/claims.md).

        {"tools": [key, ...], "pairs": [[from, to, [[tool, read claim, write claim], ...]], ...]}

    tool is a position in "tools"."""
    keys, pos = [], {}

    def ref(key):
        if key not in pos:
            pos[key] = len(keys)
            keys.append(key)
        return pos[key]

    rows = [[p["from"], p["to"], [[ref(t["tool"]), t["r"], t["w"]] for t in p["tools"]]] for p in pairs]
    return {"tools": keys, "pairs": rows}
