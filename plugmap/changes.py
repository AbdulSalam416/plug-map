"""What changed for each tool between two copies of data/ (before and after a re-map).

    python -m plugmap changes BEFORE_DIR AFTER_DIR            # Markdown summary
    python -m plugmap changes --from-git main                 # before = data/ at a git ref, after = data/
    python -m plugmap changes BEFORE_DIR data --write         # also write data/changes/<read date>.json

Compared per tool (by repository URL), in categories mapped on both sides:

    claims       (term, role) per group: `code` (the tool's own code, `where: main`), `code_other`
                 (found only in tests or examples), `dependency`, `readme`. Weak claims are left
                 out, as on the site. A claim kept with another file, line or evidence line is
                 counted as `moved`, not listed.
    read         newly read, no longer read (with the error), added to or dropped from the catalog
    commit       the commit read, when it changed
    links        direct dependency links from data/deplinks.json, by (from, to): added, removed,
                 or a new `scope`. Left out (null) when either side has no data/deplinks.json.

A category mapped on only one side is listed under `categories`, not tool by tool.
The file format is documented in docs/claims.md and schema/changes.schema.json.
"""
import json
import os
import re
import subprocess
import sys

from . import snapshots
from .paths import DATA_DIR, ROOT

GROUPS = ("code", "code_other", "dependency", "readme")
GROUP_LABELS = {"code": "Own code", "code_other": "Tests/examples only", "dependency": "Dependency",
                "readme": "README"}


# ---------------------------------------------------------------- reading a data directory

class DirSource:
    """data/ as a folder."""

    def __init__(self, path):
        if not os.path.isdir(path):
            raise SystemExit(f"Not a folder: {path}")
        self.path = path
        self.label = path

    def read(self, rel):
        p = os.path.join(self.path, *rel.split("/"))
        if not os.path.isfile(p):
            return None
        with open(p, encoding="utf-8") as f:
            return f.read()

    def names(self, rel):
        p = os.path.join(self.path, *rel.split("/"))
        return sorted(os.listdir(p)) if os.path.isdir(p) else []


class GitSource:
    """data/ as committed at a git ref of this repository, read with `git show`, so an earlier
    snapshot can be compared without checking it out."""

    def __init__(self, ref, root=ROOT, prefix="data"):
        if not ref or ref.startswith("-"):
            raise SystemExit(f"Not a git ref: {ref!r}")
        self.root, self.prefix = root, prefix
        out = self._git("rev-parse", "--verify", "--quiet", ref + "^{commit}")
        if out is None:
            raise SystemExit(f"Unknown git ref: {ref}")
        self.commit = out.strip()
        self.label = f"{ref} ({self.commit[:10]})"

    def _git(self, *args):
        r = subprocess.run(["git", "-C", self.root, *args], capture_output=True, text=True, encoding="utf-8")
        return r.stdout if r.returncode == 0 else None

    def read(self, rel):
        return self._git("show", f"{self.commit}:{self.prefix}/{rel}")

    def names(self, rel):
        out = self._git("ls-tree", "--name-only", f"{self.commit}:{self.prefix}/{rel}")
        return sorted(out.split("\n")) if out else []


def _json(source, rel):
    text = source.read(rel)
    return None if text is None else json.loads(text)


def load(source):
    """{snapshots, categories: {slug: {tools, claims}}, links (None if no deplinks.json)}."""
    slugs = {n[:-6] for n in source.names("claims") if n.endswith(".jsonl")}
    slugs |= {n[:-5] for n in source.names("tools") if n.endswith(".json")}
    cats = {}
    for slug in sorted(slugs):
        text = source.read(f"claims/{slug}.jsonl") or ""
        cats[slug] = {"tools": _json(source, f"tools/{slug}.json") or [],
                      "claims": [json.loads(line) for line in text.splitlines() if line.strip()]}
    links = _json(source, "deplinks.json")
    # Either format of snapshots.json (one date per category in older commits), as {read, read_from, extracted}.
    return {"snapshots": snapshots.parse(source.read("snapshots.json")), "categories": cats,
            "links": None if links is None else links.get("links", [])}


# ---------------------------------------------------------------- comparing

def group_of(claim):
    if claim["method"] == "code":
        return "code" if claim.get("where", "main") == "main" else "code_other"
    return claim["method"]


def _claims_by_tool(cats, slugs):
    """{repo: {(group, term, role): {evidence positions}}}, weak claims left out."""
    out = {}
    for slug in slugs:
        for c in cats[slug]["claims"]:
            if c.get("weak"):
                continue
            pos = (c.get("file"), c.get("line"), c.get("evidence"))
            out.setdefault(c["repo"], {}).setdefault((group_of(c), c["term"], c["role"]), set()).add(pos)
    return out


def _tools_by_repo(cats, slugs):
    out = {}
    for slug in slugs:
        for t in cats[slug]["tools"]:
            rec = out.setdefault(t["repo"], dict(t, categories=[]))
            rec["categories"].append(slug)
    return out


def file_stem(snaps):
    """The changes file's name: the latest `read` date after the run, so a re-map is filed under
    the day its repositories were read. When the claims were extracted later than that (a
    re-extraction from the cache, `run --reextract`), `.extracted-<date>` is added, so the record
    of a re-extraction doesn't overwrite the record of the re-map that read those commits."""
    read, extracted = snapshots.latest(snaps, "read"), snapshots.latest(snaps, "extracted")
    if not read:
        return None
    return read if not extracted or extracted <= read else f"{read}.extracted-{extracted}"


def compare(before, after):
    """The changes record (see the module docstring and schema/changes.schema.json)."""
    shared = sorted(set(before["categories"]) & set(after["categories"]))
    added_cats = sorted(set(after["categories"]) - set(before["categories"]))
    removed_cats = sorted(set(before["categories"]) - set(after["categories"]))
    tb, ta = _tools_by_repo(before["categories"], shared), _tools_by_repo(after["categories"], shared)
    cb, ca = _claims_by_tool(before["categories"], shared), _claims_by_tool(after["categories"], shared)

    # Every tool on either side, for links that touch a category mapped on one side only.
    every = _tools_by_repo(before["categories"], before["categories"])
    every.update(_tools_by_repo(after["categories"], after["categories"]))
    counts = {g: {"added": 0, "removed": 0, "moved": 0} for g in GROUPS}
    tool_counts = {"newly_read": 0, "no_longer_read": 0, "added": 0, "removed": 0, "new_commit": 0}
    entries = {}

    def entry(repo):
        if repo not in entries:
            t = ta.get(repo) or tb.get(repo) or every.get(repo) or {"name": _short(repo), "categories": []}
            entries[repo] = {"repo": repo, "name": t["name"], "categories": t["categories"]}
        return entries[repo]

    for repo in sorted(set(tb) | set(ta)):
        b, a = tb.get(repo), ta.get(repo)
        status = None
        if b is None:
            status = "added"
        elif a is None:
            status = "removed"
        elif a.get("read") and not b.get("read"):
            status = "newly_read"
        elif b.get("read") and not a.get("read"):
            status = "no_longer_read"
        kb, ka = cb.get(repo, {}), ca.get(repo, {})
        if status:
            tool_counts[status] += 1
            e = entry(repo)
            e["read"] = status
            if status == "no_longer_read" and a.get("error"):
                e["error"] = a["error"][:200]
            # Read on one side only: its claims appear or vanish with it. Counted, not listed,
            # so one failed clone doesn't read as a tool that stopped writing everything.
            n = len(ka) if status in ("added", "newly_read") else len(kb)
            if n:
                e["claims"] = n
        if not (b and a and b.get("read") and a.get("read")):
            continue
        if b.get("commit") != a.get("commit"):
            tool_counts["new_commit"] += 1
            entry(repo)["commit"] = [b.get("commit"), a.get("commit")]

        diff = {"added": sorted(set(ka) - set(kb)), "removed": sorted(set(kb) - set(ka))}
        for kind, keys in diff.items():
            for g, term, role in keys:
                counts[g][kind] += 1
                entry(repo).setdefault(kind, {}).setdefault(g, []).append([term, role])
        moved = 0
        for key in set(ka) & set(kb):
            if ka[key] != kb[key]:  # same (group, term, role), different evidence position
                counts[key[0]]["moved"] += 1
                moved += 1
        if moved:
            entry(repo)["moved"] = moved

    link_counts = None
    if before["links"] is not None and after["links"] is not None:
        link_counts = {"added": 0, "removed": 0, "rescoped": 0}
        lb = {(x["from"], x["to"]): x for x in before["links"]}
        la = {(x["from"], x["to"]): x for x in after["links"]}
        for key in sorted(set(lb) | set(la)):
            b, a = lb.get(key), la.get(key)
            if b and a and b.get("scope") == a.get("scope"):
                continue
            kind = "added" if b is None else "removed" if a is None else "rescoped"
            link_counts[kind] += 1
            scope = [b.get("scope"), a.get("scope")] if kind == "rescoped" else (a or b).get("scope")
            entry(key[0]).setdefault("links", {}).setdefault(kind, []).append({"to": key[1], "scope": scope})

    return {
        "before": {"snapshots": before["snapshots"]},
        "after": {"snapshots": after["snapshots"]},
        "categories": {"compared": shared, "added": added_cats, "removed": removed_cats},
        "summary": {"tools": tool_counts, "claims": counts, "links": link_counts},
        "tools": [entries[k] for k in sorted(entries, key=str.lower)],
    }


# ---------------------------------------------------------------- output

VERBS = {"reads": "reads", "writes": "writes", "speaks": "speaks", "pulls": "pulls from", "uses": "uses"}


def _labels():
    try:
        from .vocab import Vocabulary, pack_names
        return {k: t.get("label", k) for k, t in Vocabulary(pack_names()).terms.items()}
    except Exception:  # labels are cosmetic; ids are fine
        return {}


def _phrase(group, term, role, now, labels):
    name = labels.get(term, term)
    when = "now" if now else "no longer"
    if group == "code":
        return f"{when} {VERBS.get(role, role)} {name}"
    if group == "code_other":
        return f"{when} {VERBS.get(role, role)} {name} (tests/examples only)"
    if group == "dependency":
        return f"{when} declares a dependency for {name}"
    return f"README {'now mentions' if now else 'no longer mentions'} {name}"


def _short(repo):
    return re.sub(r"^https?://", "", repo).rstrip("/")


def markdown(rec, limit=30, max_chars=12000, file_hint=None):
    """Headline counts and the top changes, capped at `limit` items per section and `max_chars`
    overall, for the re-map pull request body."""
    labels = _labels()
    s = rec["summary"]
    lines = ["| Claims | Added | Removed | Evidence moved |", "|---|---|---|---|"]
    for g in GROUPS:
        c = s["claims"][g]
        lines.append(f"| {GROUP_LABELS[g]} | {c['added']} | {c['removed']} | {c['moved']} |")
    t = s["tools"]
    lines += ["", f"Tools: {t['newly_read']} newly read, {t['no_longer_read']} no longer read, "
                  f"{t['added']} added to and {t['removed']} dropped from the catalog, "
                  f"{t['new_commit']} read at a new commit."]
    if s["links"] is None:
        lines.append("Direct dependency links: not compared (no `data/deplinks.json` on one side).")
    else:
        lk = s["links"]
        lines.append(f"Direct dependency links: {lk['added']} new, {lk['removed']} gone, {lk['rescoped']} with a new scope.")
    cats = rec["categories"]
    if cats["added"] or cats["removed"]:
        lines.append(f"Categories newly mapped: {', '.join(cats['added']) or 'none'}; "
                     f"no longer mapped: {', '.join(cats['removed']) or 'none'} (not compared tool by tool).")
    tools = rec["tools"]

    def section(title, items):
        if not items:
            return
        lines.extend(["", f"**{title}** ({len(items)})", ""])
        lines.extend(f"- {x}" for x in items[:limit])
        if len(items) > limit:
            lines.append(f"- … and {len(items) - limit} more")

    def name(e):
        return f"{e['name']} (`{_short(e['repo'])}`)"

    def n_claims(e):
        n = e.get("claims")
        return f", {n} claim{'' if n == 1 else 's'}" if n else ""

    section("Could no longer be read", [f"{name(e)}{n_claims(e)}: {e.get('error', 'no reason recorded')}"
                                        for e in tools if e.get("read") == "no_longer_read"])
    section("Newly read", [name(e) + n_claims(e).replace(", ", ": ", 1)
                           for e in tools if e.get("read") == "newly_read"])
    section("Added to the catalog", [name(e) + n_claims(e).replace(", ", ": ", 1)
                                     for e in tools if e.get("read") == "added"])
    section("Dropped from the catalog", [name(e) for e in tools if e.get("read") == "removed"])

    def claim_items(groups):
        out = []
        for e in tools:
            parts = [_phrase(g, term, role, True, labels) for g in groups for term, role in e.get("added", {}).get(g, [])]
            parts += [_phrase(g, term, role, False, labels) for g in groups for term, role in e.get("removed", {}).get(g, [])]
            if parts:
                out.append((len(parts), f"{name(e)}: {'; '.join(parts)}"))
        return [x for _, x in sorted(out, key=lambda x: -x[0])]

    section("Read/write in own code", claim_items(["code"]))
    links = []
    for e in tools:
        for kind, rows in e.get("links", {}).items():
            for r in rows:
                if kind == "rescoped":
                    old, new = (s or "unrecorded" for s in r["scope"])
                    links.append(f"{e['name']} → `{_short(r['to'])}`: scope {old} → {new}")
                else:
                    links.append(f"{'new' if kind == 'added' else 'gone'}: {e['name']} → `{_short(r['to'])}` ({r['scope']})")
    section("Direct dependency links", links)
    section("Dependency, README and test/example claims", claim_items(["dependency", "readme", "code_other"]))
    if file_hint:
        lines += ["", f"Every change per tool: `{file_hint}`."]
    text = "\n".join(lines)
    if len(text) > max_chars:
        cut = text.rfind("\n", 0, max_chars - 80)
        text = text[:cut] + f"\n\n… cut at {max_chars} characters; see the changes file for the rest."
    return text


def dumps(rec):
    """One line per top-level key and one line per tool: compact, and a diff shows which tools."""
    def one(v):
        return json.dumps(v, ensure_ascii=False)
    head = [f" {one(k)}: {one(v)}" for k, v in rec.items() if k != "tools"]
    tools = ",\n".join("  " + one(t) for t in rec["tools"])
    return "{\n" + ",\n".join(head + [' "tools": [' + ("\n" + tools + "\n " if tools else "") + "]"]) + "\n}\n"


def write(rec, data_dir):
    """Write <data_dir>/changes/<file_stem>.json; returns the path."""
    stem = file_stem(rec["after"]["snapshots"])
    if not stem:
        raise SystemExit("The after data has no read date (data/snapshots.json).")
    path = os.path.join(data_dir, "changes", stem + ".json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(dumps(rec))
    return path


def run(before=None, after=None, from_git=None, write_file=False, as_json=False, limit=30, max_chars=12000,
        out=sys.stdout, err=sys.stderr):
    """The `changes` command. Returns the record."""
    if from_git:
        if after is None and before is not None:  # `changes --from-git REF AFTER_DIR`
            before, after = None, before
        if before is not None:
            raise SystemExit("Give either BEFORE_DIR or --from-git REF, not both.")
        src_before = GitSource(from_git)
    elif before is None:
        raise SystemExit("Give BEFORE_DIR [AFTER_DIR], or --from-git REF [AFTER_DIR].")
    else:
        src_before = DirSource(before)
    after = after or os.path.join(ROOT, "data")
    print(f"Changes from {src_before.label} to {after}", file=err)
    rec = compare(load(src_before), load(DirSource(after)))
    hint = None
    if write_file:
        path = write(rec, after)
        hint = os.path.relpath(path, os.path.dirname(os.path.abspath(after)))  # data/changes/<date>.json
        print(f"wrote {hint}", file=err)
        if os.path.abspath(after) == os.path.abspath(DATA_DIR):  # the new file is a resource too
            from . import datapackage
            datapackage.write()
    if as_json:
        out.write(dumps(rec))
    else:
        print(markdown(rec, limit=limit, max_chars=max_chars, file_hint=hint), file=out)
    return rec
