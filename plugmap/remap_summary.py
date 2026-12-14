"""Per-category summary of what a re-run changed, as Markdown for the re-map pull request.

    cp -r data "$RUNNER_TEMP/before"
    python -m plugmap run --all --refresh
    python -m plugmap.remap_summary "$RUNNER_TEMP/before" data > body.md

Compares two copies of data/ (before and after) category by category: when the repositories were
read and when the claims were extracted (data/snapshots.json), tools read, claims, and read/write
claims in the tools' own code. Counts only; what changed per tool is plugmap/changes.py (`python -m plugmap changes`).
"""
import json
import os
import sys

from . import snapshots
from .paths import load_config, slugify


def category_stats(data_dir):
    """{slug: {snapshot, extracted, tools, read, claims, rw}} for every category with claims in
    data_dir. `snapshot` is the `read` date; either format of snapshots.json is read."""
    snaps = snapshots.load(os.path.join(data_dir, "snapshots.json"))
    stats = {}
    claims_dir = os.path.join(data_dir, "claims")
    if not os.path.isdir(claims_dir):
        return stats
    for name in sorted(os.listdir(claims_dir)):
        if not name.endswith(".jsonl"):
            continue
        slug = name[:-6]
        with open(os.path.join(claims_dir, name), encoding="utf-8") as f:
            claims = [json.loads(line) for line in f if line.strip()]
        claims = [c for c in claims if not c.get("weak")]  # the site leaves weak claims out too
        tools = []
        tools_path = os.path.join(data_dir, "tools", slug + ".json")
        if os.path.exists(tools_path):
            with open(tools_path, encoding="utf-8") as f:
                tools = json.load(f)
        stats[slug] = {
            "snapshot": snaps.get(slug, {}).get("read"),
            "extracted": snaps.get(slug, {}).get("extracted"),
            "tools": len(tools),
            "read": sum(1 for t in tools if t.get("read")),
            "claims": len(claims),
            # What upstream/downstream is computed from: code reads/writes in the tool's own code.
            "rw": sum(1 for c in claims if c["method"] == "code" and c["role"] in ("reads", "writes")
                      and c.get("where", "main") == "main"),
        }
    return stats


def _cell(old, new):
    if old is None and new is None:
        return "–"
    if old is None:
        return f"{new} (new)"
    if new is None:
        return f"{old} (gone)"
    if old == new:
        return str(new)
    if isinstance(old, int) and isinstance(new, int):
        return f"{old} → {new} ({new - old:+d})"
    return f"{old} → {new}"


def summary(before_dir, after_dir):
    before, after = category_stats(before_dir), category_stats(after_dir)
    try:
        names = {slugify(c["name"]): c["name"] for c in load_config()["categories"]}
    except (OSError, KeyError):
        names = {}
    rows = ["| Category | Repositories read | Claims extracted | Tools read / in catalog | Claims | Read/write in own code |",
            "|---|---|---|---|---|---|"]
    for slug in sorted(set(before) | set(after)):
        b, a = before.get(slug, {}), after.get(slug, {})
        rows.append("| {} | {} | {} | {} / {} | {} | {} |".format(
            names.get(slug, slug), *(_cell(b.get(k), a.get(k)) for k in ("snapshot", "extracted", "read")),
            a.get("tools", b.get("tools")), *(_cell(b.get(k), a.get(k)) for k in ("claims", "rw"))))
    return "\n".join(rows)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        sys.exit("usage: python -m plugmap.remap_summary BEFORE_DATA_DIR AFTER_DATA_DIR")
    print(summary(*argv))


if __name__ == "__main__":
    main()
