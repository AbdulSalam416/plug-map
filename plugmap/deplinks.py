"""Direct links between tools: tool A declares tool B's package as a dependency.

Two steps, both offline and both reading the cached clones as text only:

    capture   for each tool already read (data/tools/<slug>.json), list every dependency its
              manifests declare and every package name it declares for itself
              -> data/deps/<slug>.json
    match     a dependency links to the tool that declares the same name in the same registry
              -> data/deplinks.json

Capture checks that the cached clone is still at the commit recorded for the tool and skips it
otherwise, so every piece of evidence stays pinned to the commit the claims cite. It never
writes data/claims/, data/tools/ or data/snapshots.json.
"""
import json
import os
import re
from collections import Counter, defaultdict

from . import harvest
from .extract.deps import manifest_deps, read_text
from .paths import DEPLINKS, DEPS_DIR, TOOLS_DIR, category_entry, slugify
from .purl import declared_names, pep503
from .vocab import norm_dep

# How names compare within each registry; anything not listed compares exactly as written.
NORMALIZE = {
    "pypi": pep503,  # PEP 503: case, -, _ and . are equivalent
    "conda": str.lower,
    "cargo": lambda n: n.lower().replace("_", "-"),
    "composer": str.lower,
}


def normalize(registry, name):
    return NORMALIZE.get(registry, lambda n: n)(name.strip())


def _julia_uuids(text):
    """name -> uuid for the [deps] and [weakdeps] tables of a Julia Project.toml."""
    out = {}
    for m in re.finditer(r"^\[(?:deps|weakdeps)\][^\n]*\n(.*?)(?=^\[|\Z)", text, re.M | re.S):
        for k, v in re.findall(r"^\s*[\"']?([A-Za-z0-9_.\-]+)[\"']?\s*=\s*\"([0-9a-fA-F-]{36})\"", m.group(1), re.M):
            out[k] = v.lower()
    return out


def capture_tool(tool):
    """Dependency record for one tool from data/tools, or one with `skipped` saying why not."""
    rec = {"name": tool["name"], "repo": tool["repo"], "commit": tool["commit"], "purl": tool.get("purl")}
    dest = harvest.repo_dir(tool["repo"])
    if not dest or not os.path.isdir(os.path.join(dest, ".git")):
        return dict(rec, skipped="no cached clone")
    head = harvest.read_head(dest)
    if head != tool["commit"]:
        return dict(rec, skipped=f"cached clone is at {head or 'an unreadable commit'}, not the recorded commit")
    files = harvest.top_files(dest)
    uuids = {}
    deps = []
    for d in manifest_deps(dest, files):
        row = {"registry": d["registry"], "name": d["written"], "file": d["file"]}
        if d["registry"] == "julia":
            if d["file"] not in uuids:
                uuids[d["file"]] = _julia_uuids(read_text(os.path.join(dest, d["file"])))
            if uuids[d["file"]].get(d["written"]):
                row["uuid"] = uuids[d["file"]][d["written"]]
        deps.append(row)
    declares = [{k: v for k, v in d.items() if k != "purl"} for d in declared_names(dest, files)]
    return dict(rec, declares=declares, deps=deps)


def capture_category(name, log=print):
    """Write data/deps/<slug>.json for a mapped category. Returns the records."""
    name = category_entry(name)["name"]
    slug = slugify(name)
    path = os.path.join(TOOLS_DIR, slug + ".json")
    if not os.path.exists(path):
        raise SystemExit(f'"{name}" is not mapped yet (no data/tools/{slug}.json).')
    with open(path, encoding="utf-8") as f:
        tools = [t for t in json.load(f) if t.get("read") and t.get("commit")]
    records = [capture_tool(t) for t in tools]
    os.makedirs(DEPS_DIR, exist_ok=True)
    with open(os.path.join(DEPS_DIR, slug + ".json"), "w", encoding="utf-8") as f:
        f.write(dumps({"category": name, "tools": records}))
    skipped = [r for r in records if r.get("skipped")]
    log(f"{name}: {len(records)} tools, {sum(bool(r.get('deps')) for r in records)} with dependencies, "
        f"{len(skipped)} skipped -> data/deps/{slug}.json")
    for r in skipped:
        log(f"  skipped {r['repo']}: {r['skipped']}")
    return records


def load_records(slugs):
    out = []
    for slug in slugs:
        path = os.path.join(DEPS_DIR, slug + ".json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            out += [dict(r, category=data["category"]) for r in data["tools"]]
    return out


def links(records, vocab=None):
    """Direct links from dependency records (from every category, so links can cross them).

    One link per (dependent, dependency tool), with one evidence row per manifest entry.
    Same registry only; no link from a repository to itself; names a manifest marks as never to
    be published (`private`) aren't matched. A Julia dependency whose UUID differs
    from the one the matched package declares is a different package and is not linked.
    `terms` lists the (non-weak) vocabulary terms the dependency is also evidence of, so a site
    can avoid counting the same dependency twice.
    """
    tools = {}  # a repository listed in two categories is one tool
    for r in records:
        if not r.get("skipped"):
            tools.setdefault(r["repo"], r)
    by_name = defaultdict(list)  # (registry, normalized name) -> [(record, declaration)]
    for r in tools.values():
        for d in r["declares"]:
            if d.get("private"):  # never published under this name, so no dependency can mean it
                continue
            key = (d["registry"], normalize(d["registry"], d["name"]))
            if all(t["repo"] != r["repo"] for t, _ in by_name[key]):  # first declaration per tool
                by_name[key].append((r, d))
    out = {}
    for r in tools.values():
        for dep in r["deps"]:
            targets = by_name.get((dep["registry"], normalize(dep["registry"], dep["name"])), [])
            for target, decl in targets:
                if target["repo"] == r["repo"]:
                    continue
                if dep.get("uuid") and decl.get("uuid") and dep["uuid"] != decl["uuid"]:
                    continue
                link = out.setdefault((r["repo"], target["repo"]), {
                    "from": r["repo"], "from_purl": r["purl"], "commit": r["commit"],
                    "to": target["repo"], "to_purl": target["purl"], "to_commit": target["commit"],
                    "declared_in": decl["file"], "evidence": []})
                ev = {"registry": dep["registry"], "name": dep["name"], "file": dep["file"]}
                if dep.get("uuid") and decl.get("uuid"):
                    ev["uuid"] = True
                if ev not in link["evidence"]:
                    link["evidence"].append(ev)
                if len(targets) > 1:
                    link["shared_name"] = len(targets)
    for link in out.values() if vocab is not None else ():
        terms = sorted({t for ev in link["evidence"] for t, weak in vocab.dep_index.get(norm_dep(ev["name"]), [])
                        if not weak})
        if terms:
            link["terms"] = terms
    return sorted(out.values(), key=lambda x: (x["from"].lower(), x["to"].lower()))


def write_links(found, path=DEPLINKS):
    with open(path, "w", encoding="utf-8") as f:
        f.write(dumps({"links": found}))


def summary(found, vocab=None):
    """Headline numbers for a list of links."""
    to = Counter(x["to"] for x in found)
    registries = Counter(ev["registry"] for x in found for ev in {e["registry"]: e for e in x["evidence"]}.values())
    eco = [x for x in found if vocab is not None and any(vocab.kind(t) == "ecosystem" for t in x.get("terms", []))]
    return {"links": len(found), "by_registry": dict(registries.most_common()),
            "with_terms": sum(1 for x in found if x.get("terms")), "with_ecosystem_terms": len(eco),
            "shared_name": sum(1 for x in found if x.get("shared_name")),
            "most_depended_on": to.most_common(15)}


def dumps(obj):
    """Indented JSON with each innermost object or list (a dependency, a declaration, a list of
    terms) on one line, so the files stay readable and diffs stay small."""
    text = json.dumps(obj, indent=1, ensure_ascii=False)
    # JSON strings can't hold a raw newline, so only whitespace between tokens is changed.
    return re.sub(r"([\[{])\n\s+([^{}\[\]]*?)\n\s*([\]}])",
                  lambda m: m.group(1) + re.sub(r",\n\s+", ", ", m.group(2)) + m.group(3), text) + "\n"
