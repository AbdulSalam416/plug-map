"""Reviewed corrections: claims the extractor gets wrong in a way no general rule can fix.

    config/corrections.yml      one entry per correction (schema/corrections.schema.json)

The first choice for a wrong claim stays a fix to the vocabulary or the extraction rules, since that
fixes every tool alike. This file is for what a general rule can't fix without naming a tool: a
README line that describes another project, a project's own method named like a library call, an
import the import check can't see.

The raw extraction stays as it is in data/claims and data/deplinks.json, so the change log and the
accuracy sample keep describing what the extractor produced. The corrections are applied when the
site data is built (aggregate.py, report.py), which `run`, `run --reextract` and `site` all do.

Each entry pins the claim or link it corrects to the commit that was read. When the tool changes
or the commit moves, the entry matches nothing and `python -m plugmap validate` fails until a
person checks the claim again at the new commit and updates or removes the entry.

Entry kinds:

    claim   a claim, by repo, commit, term and role (optionally method, file, line), and either
            action: remove        the claim is wrong; it is left out of the site, links and report
            action: role, to: R   the claim's direction is wrong; it is shown with role R
    import  a direct dependency link (data/deplinks.json), by from, dependency (its `to`) and
            commit, whose import check result is wrong: `imported` and `evidence` (file, line,
            text) replace it
"""
import json
import os
import re

import yaml

from .paths import CLAIMS_DIR, DEPLINKS, ROOT

CORRECTIONS = os.path.join(ROOT, "config", "corrections.yml")
SCHEMA = "corrections.schema.json"
CODE_ROLES = ("reads", "writes", "speaks", "pulls")


def load(path=CORRECTIONS):
    """The entries of a corrections file ([] when there is none)."""
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        doc = yaml.safe_load(f) or {}
    return doc.get("corrections") or []


def _commit_ok(entry_commit, commit):
    return bool(commit) and commit.startswith(entry_commit)


def claim_matches(e, c):
    """Whether claim entry e names claim c."""
    return (e.get("kind") == "claim" and c.get("repo") == e["repo"] and _commit_ok(e["commit"], c.get("commit"))
            and c.get("term") == e["term"] and c.get("role") == e["role"]
            and all(c.get(k) == e[k] for k in ("method", "file", "line") if k in e))


def import_matches(e, d):
    """Whether import entry e names direct link d (data/deplinks.json)."""
    return (e.get("kind") == "import" and d.get("from") == e["from"] and d.get("to") == e["dependency"]
            and _commit_ok(e["commit"], d.get("commit")))


def apply_claims(claims, entries):
    """The claims with the claim corrections applied: removed ones left out, a corrected role
    replaced, with `corrected` set to the entry's id. The input isn't changed.
    Returns (claims, {entry id: number of claims it matched})."""
    rules = [e for e in entries if e.get("kind") == "claim"]
    hits = {e["id"]: 0 for e in rules}
    out = []
    for c in claims:
        e = next((e for e in rules if claim_matches(e, c)), None)
        if e is None:
            out.append(c)
            continue
        hits[e["id"]] += 1
        if e["action"] == "role":
            out.append(dict(c, role=e["to"], corrected=e["id"]))
    return out, hits


def apply_deplinks(deplinks, entries):
    """The direct links with the import corrections applied: `import` replaced by the entry's
    result and evidence, keeping the names looked for, with `corrected` set to the entry's id.
    Returns (links, {entry id: number of links it matched})."""
    rules = [e for e in entries if e.get("kind") == "import"]
    hits = {e["id"]: 0 for e in rules}
    out = []
    for d in deplinks:
        e = next((e for e in rules if import_matches(e, d)), None)
        if e is None:
            out.append(d)
            continue
        hits[e["id"]] += 1
        imp = {k: v for k, v in (d.get("import") or {}).items() if k in ("names", "names_from")}
        imp.update(imported=e["imported"], corrected=e["id"])
        if e.get("evidence"):
            imp["evidence"] = dict(e["evidence"])
        out.append(dict(d, **{"import": imp}))
    return out, hits


def applied(entries, hits):
    """The entries that matched something, in file order (the ones the site shows)."""
    return [e for e in entries if hits.get(e.get("id"))]


# ---------- checks (python -m plugmap validate) ----------

def load_data_claims(claims_dir=CLAIMS_DIR):
    out = []
    if os.path.isdir(claims_dir):
        for name in sorted(os.listdir(claims_dir)):
            if name.endswith(".jsonl"):
                with open(os.path.join(claims_dir, name), encoding="utf-8") as f:
                    out += [json.loads(line) for line in f if line.strip()]
    return out


def load_data_deplinks(path=DEPLINKS):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f).get("links", [])


def _source_problems(e, root):
    """A pointer source (path#fragment) names a file in the repository, and the fragment is in it."""
    src = e.get("source")
    if not isinstance(src, str):
        return []
    path, _, frag = src.partition("#")
    full = os.path.join(root, path)
    if not os.path.isfile(full):
        return [f"source {src}: no file {path} in the repository"]
    if frag:
        with open(full, encoding="utf-8") as f:
            if not re.search(r"(?<![\w-])" + re.escape(frag) + r"(?![\w-])", f.read()):
                return [f"source {src}: {frag} isn't in {path}"]
    return []


def check(entries, claims, deplinks, root=ROOT):
    """Problems with the entries (empty = every entry is valid and applies to the data).

    Beyond the schema: ids are unique, a role change goes to a role the claim's method can have,
    a pointer source exists, every entry matches something (a stale entry is an error, not a no-op),
    no claim is matched by two entries, and an import override says something the import check
    doesn't already say."""
    from .schema import Validator, load_schema
    found = Validator(load_schema(SCHEMA)).errors({"corrections": entries})
    if found:
        return found
    problems, seen = [], set()
    for e in entries:
        where = f"{e['id']}"
        if e["id"] in seen:
            problems.append(f"{where}: duplicate id")
        seen.add(e["id"])
        problems += [f"{where}: {p}" for p in _source_problems(e, root)]
        if e["kind"] == "claim" and e["action"] == "role":
            if e["to"] == e["role"]:
                problems.append(f"{where}: `to` is the role the claim already has")
            code = e["role"] in CODE_ROLES
            if code != (e["to"] in CODE_ROLES):
                problems.append(f"{where}: a claim with role {e['role']} can't become {e['to']} "
                                "(code claims read, write, speak or pull; the others use)")
    _, claim_hits = apply_claims(claims, entries)
    _, import_hits = apply_deplinks(deplinks, entries)
    for e in entries:
        if e["kind"] == "claim" and not claim_hits.get(e["id"]):
            what = f"{e['repo']} {e['role']} {e['term']}" + "".join(
                f" {k}={e[k]}" for k in ("method", "file", "line") if k in e)
            problems.append(f"{e['id']}: stale: matches no claim in data/claims ({what} at {e['commit'][:12]}). "
                            "The tool or the commit changed: check the claim again at the current commit, "
                            "then update or remove the entry")
        if e["kind"] == "import":
            links = [d for d in deplinks if import_matches(e, d)]
            if not links:
                problems.append(f"{e['id']}: stale: no direct link {e['from']} -> {e['dependency']} at {e['commit'][:12]} "
                                "in data/deplinks.json. Check it again at the current commit, then update or "
                                "remove the entry")
            elif all((d.get("import") or {}).get("imported") == e["imported"] for d in links):
                problems.append(f"{e['id']}: the import check already finds `{e['imported']}`; remove the entry")
    claim_rules = [e for e in entries if e["kind"] == "claim"]
    for c in claims:
        ids = [e["id"] for e in claim_rules if claim_matches(e, c)]
        if len(ids) > 1:
            problems.append(f"{', '.join(ids)}: more than one entry matches {c['repo']} {c['role']} {c['term']}")
    return sorted(set(problems), key=problems.index)


def validate(path=CORRECTIONS, claims_dir=CLAIMS_DIR, deplinks=DEPLINKS, root=ROOT):
    """For `python -m plugmap validate`: problems with config/corrections.yml against the data."""
    if not os.path.exists(path):
        return []
    try:
        entries = load(path)
    except yaml.YAMLError as e:
        return [f"not valid YAML ({e})"]
    if not isinstance(entries, list):
        return ["`corrections` must be a list"]
    return check(entries, load_data_claims(claims_dir), load_data_deplinks(deplinks), root)
