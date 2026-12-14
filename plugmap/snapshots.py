"""data/snapshots.json: per category, when its repositories were read and when its claims were made.

    {"renewable-energy": {"read": "2026-10-11", "read_from": "2026-10-11",
                          "extracted": "2026-12-20", "extractor": "3f2a9c41d07e"}}

    read        the latest date on which a commit recorded for the category was obtained (cloned
                from its repository): the latest `read_on` among the tools read, in data/tools.
                Cite this date.
    read_from   the earliest such date; equal to `read` unless some tools were last fetched in an
                earlier run (a run without --refresh keeps the cached clones).
    extracted   when the claims were last produced from those commits (every `run`).
    extractor   short hash of the vocabulary and the extraction code that produced them
                (extractor_state()); two runs with the same hash applied the same rules. Absent for
                data extracted before it was recorded.

Older files map each slug to one date string; load() reads that as read = read_from = extracted.
"""
import datetime
import hashlib
import json
import os

from .paths import ROOT, SNAPSHOTS

# What decides which claims are made from a checked-out repository: the vocabulary, its loader,
# the extractors, and the code that runs them per tool and names the tool (pipeline.py, purl.py).
# vocab/proposals.yml only lists candidate terms, which the extractors don't read.
EXTRACTOR_FILES = ("vocab", "plugmap/extract", "plugmap/vocab.py", "plugmap/pipeline.py", "plugmap/purl.py")
EXTRACTOR_SKIP = {"vocab/proposals.yml"}


def today():
    return datetime.date.today().isoformat()


def normalise(value):
    """One category's entry as {read, read_from, extracted[, extractor]}, from either format."""
    if isinstance(value, str):
        return {"read": value, "read_from": value, "extracted": value}
    out = dict(value)
    out.setdefault("read_from", out["read"])
    out.setdefault("extracted", out["read"])
    return out


def parse(text):
    """{slug: entry} from the text of a snapshots file (either format); {} for None."""
    return {k: normalise(v) for k, v in (json.loads(text) if text else {}).items()}


def load(path=SNAPSHOTS):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return parse(f.read())


def dumps(snaps):
    """One line per category, keys sorted, so a diff shows which categories changed."""
    rows = [f" {json.dumps(k)}: {json.dumps(snaps[k], sort_keys=True)}" for k in sorted(snaps)]
    return "{\n" + ",\n".join(rows) + "\n}\n"


def save(snaps, path=SNAPSHOTS):
    with open(path, "w", encoding="utf-8") as f:
        f.write(dumps(snaps))


def latest(snaps, key="read"):
    """The latest `key` date over all categories, or None."""
    dates = sorted(e[key] for e in snaps.values() if e.get(key))
    return dates[-1] if dates else None


def _files(root=ROOT):
    for rel in EXTRACTOR_FILES:
        path = os.path.join(root, rel)
        if os.path.isfile(path):
            yield path
            continue
        for dirpath, dirnames, filenames in os.walk(path):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith((".", "__")))
            for f in sorted(filenames):
                if not f.startswith(".") and not f.endswith((".pyc", ".pyo")):
                    yield os.path.join(dirpath, f)


def extractor_state(root=ROOT):
    """12 hex digits of a SHA-256 over the paths and contents of EXTRACTOR_FILES, with line
    endings normalised, so a checkout on any OS gives the same value. Equal values mean the same
    rules; a change in any of these files changes the value, even one that changes no claim."""
    h = hashlib.sha256()
    for path in _files(root):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        if rel in EXTRACTOR_SKIP:
            continue
        with open(path, "rb") as f:
            data = f.read().replace(b"\r\n", b"\n")
        h.update(rel.encode() + b"\0" + str(len(data)).encode() + b"\0" + data)
    return h.hexdigest()[:12]
