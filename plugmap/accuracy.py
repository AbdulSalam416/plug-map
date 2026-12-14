"""Accuracy evidence: precision of claims and links, from a fixed sample checked by hand.

The sample is drawn once per data release by tests/accuracy/draw.py (seeded, so anyone can redraw
it) into one verdict file per stratum, tests/accuracy/<stratum>.yml. Each item carries pointers to
the evidence (repository, commit, file, line, term, role) and a verdict filled in by whoever read
the code, with `checked_by` and, once a person has re-read it, `confirmed_by`.

`python -m plugmap accuracy` reads those files and writes data/accuracy.json: per stratum the
number checked, the number correct, precision with a 95% Wilson interval, how many verdicts a
person has confirmed, and for links the distribution of `fit` (would the writer's output be
meaningful input for the reader). Nothing here reads the repositories; see docs/accuracy.md.
"""
import glob
import json
import math
import os
import re

import yaml

from .paths import DATA_DIR, ROOT

SAMPLE_DIR = os.path.join(ROOT, "tests", "accuracy")
ACCURACY = os.path.join(DATA_DIR, "accuracy.json")

# Allowed values. `None` means not checked yet.
CLAIM_VERDICTS = ("correct", "wrong_term", "wrong_role", "not_io", "unclear")
STATED = ("correct", "wrong", "unclear")
FIT = ("fits", "partly", "format_only", "no", "unknown")
DEP_FIT = ("fits", "partly", "no", "unknown")
# Only for code claims found in tests or examples: does the call show what the tool itself reads
# or writes (its data interface), rather than a fixture, a docs build or a user's script?
ABOUT_TOOL = ("yes", "no", "unclear")

# Stratum kinds: `claim` items have `verdict`; `link` and `deplink` items have `stated` and `fit`.
KINDS = ("claim", "link", "deplink")
# Display order of the strata drawn by tests/accuracy/draw.py; other strata follow by name.
ORDER = ("claims-code", "claims-dependency", "claims-readme", "claims-code-nonmain",
         "links-names", "links-domain", "links-container", "links-deps")


def wilson(k, n, z=1.96):
    """95% Wilson score interval for k successes out of n, as [low, high] rounded to 3 places.
    None when n is 0."""
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, centre - half), 3), round(min(1.0, centre + half), 3)]


def rate(k, n):
    """{k, n, rate, wilson95}: one proportion with its interval."""
    return {"k": k, "n": n, "rate": round(k / n, 3) if n else None, "wilson95": wilson(k, n)}


class _Loader(yaml.SafeLoader):
    """YAML 1.1 reads yes/no/on/off as booleans, so a hand-written `fit: no` or `about_tool: yes`
    would turn into False/True. Here only true/false are booleans."""


_Loader.yaml_implicit_resolvers = {
    first: [(tag, rx) for tag, rx in resolvers if tag != "tag:yaml.org,2002:bool"]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_implicit_resolver("tag:yaml.org,2002:bool",
                              re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), list("tTfF"))


def load(path):
    with open(path, encoding="utf-8") as f:
        return yaml.load(f, Loader=_Loader)  # noqa: S506 (a SafeLoader subclass)


def dump(obj, path):
    """Write a verdict file. Block style, keys in insertion order, long lines kept whole, so a
    person can edit one field and the diff shows only that line."""
    text = yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, width=10_000, default_flow_style=False)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def stratum_files(directory=SAMPLE_DIR):
    return sorted(glob.glob(os.path.join(directory, "*.yml")))


def validate(stratum):
    """Problems with one loaded verdict file, as a list of strings (empty when it is valid)."""
    name = stratum.get("stratum", "?")
    kind = stratum.get("kind")
    out = []
    if kind not in KINDS:
        return [f"{name}: unknown kind {kind!r}"]
    ids = set()
    for it in stratum.get("items") or []:
        iid = it.get("id")
        if iid in ids:
            out.append(f"{name}: duplicate id {iid}")
        ids.add(iid)
        if kind == "claim":
            if it.get("verdict") not in CLAIM_VERDICTS + (None,):
                out.append(f"{name} {iid}: verdict {it.get('verdict')!r} not in {CLAIM_VERDICTS}")
            if it.get("about_tool") not in ABOUT_TOOL + (None,):
                out.append(f"{name} {iid}: about_tool {it.get('about_tool')!r} not in {ABOUT_TOOL}")
        else:
            fits = DEP_FIT if kind == "deplink" else FIT
            if it.get("stated") not in STATED + (None,):
                out.append(f"{name} {iid}: stated {it.get('stated')!r} not in {STATED}")
            if it.get("fit") not in fits + (None,):
                out.append(f"{name} {iid}: fit {it.get('fit')!r} not in {fits}")
            if it.get("evidence_ok") not in (True, False, None):
                out.append(f"{name} {iid}: evidence_ok must be true, false or null")
            if it.get("import_ok") not in (True, False, None):
                out.append(f"{name} {iid}: import_ok must be true, false or null")
        checked = it.get("verdict") if kind == "claim" else it.get("stated")
        if checked is not None and not it.get("reason"):
            out.append(f"{name} {iid}: a verdict needs a reason")
        if it.get("confirmed_by") and checked is None:
            out.append(f"{name} {iid}: confirmed_by set but no verdict")
    return out


def _counts(values, allowed):
    c = {v: 0 for v in allowed}
    for v in values:
        c[v] += 1
    return c


def summarize_stratum(s):
    """Numbers for one stratum. Precision counts `unclear` as not correct, so it is a lower bound
    with respect to the unclear items; `unclear` is reported so a reader can redo the sum."""
    kind = s["kind"]
    items = s.get("items") or []
    key = "verdict" if kind == "claim" else "stated"
    allowed = CLAIM_VERDICTS if kind == "claim" else STATED
    checked = [it for it in items if it.get(key) is not None]
    n = len(checked)
    correct = sum(1 for it in checked if it[key] == "correct")
    confirmed = sum(1 for it in checked if it.get("confirmed_by"))
    out = {
        "kind": kind,
        "label": s.get("label"),
        "population": s.get("population"),
        "sample_size": s.get("size"),
        "n_checked": n,
        "n_correct": correct,
        "precision": round(correct / n, 3) if n else None,
        "wilson95": wilson(correct, n),
        "verdicts": _counts((it[key] for it in checked), allowed),
        "confirmed_by_person": confirmed,
        "agent_only": n - confirmed,
        "not_checked": len(items) - n,
        "skipped_at_draw": len(s.get("skipped") or []),
        "seed": s.get("seed"),
        "drawn": s.get("drawn"),
    }
    if kind == "claim" and any("about_tool" in it for it in items):
        answered = [it["about_tool"] for it in checked if it.get("about_tool") is not None]
        out["about_tool"] = _counts(answered, ABOUT_TOOL)
        out["about_tool_rate"] = rate(out["about_tool"]["yes"], len(answered))
    if kind != "claim":
        fits = DEP_FIT if kind == "deplink" else FIT
        with_fit = [it for it in checked if it.get("fit") is not None]
        m = len(with_fit)
        out["fit"] = _counts((it["fit"] for it in with_fit), fits)
        out["fit_rate"] = rate(out["fit"]["fits"], m)
        if kind == "link":
            out["fit_or_partly_rate"] = rate(out["fit"]["fits"] + out["fit"]["partly"], m)
            # The cited claim lines themselves, apart from whether the tools do the I/O elsewhere.
            ev = [it["evidence_ok"] for it in checked if it.get("evidence_ok") is not None]
            out["evidence_ok"] = rate(sum(ev), len(ev))
        if kind == "deplink":
            # Is the link's `import` result (imported in main code, only in examples or tests, or
            # not at all) what the code shows? Counted where the item carries one.
            imp = [it["import_ok"] for it in checked if it.get("import_ok") is not None]
            if imp:
                out["import_ok"] = rate(sum(imp), len(imp))
            by = {}
            for scope in ("runtime", "optional", "dev"):
                sub = [it for it in checked if it.get("scope") == scope]
                if not sub:
                    continue
                sc = sum(1 for it in sub if it["stated"] == "correct")
                by[scope] = {"n_checked": len(sub), "n_correct": sc, "precision": round(sc / len(sub), 3),
                             "wilson95": wilson(sc, len(sub)),
                             "fit": _counts((it["fit"] for it in sub if it.get("fit") is not None), fits)}
            out["by_scope"] = by
    return out


def summarize(strata):
    """data/accuracy.json content from loaded verdict files."""
    rank = {name: i for i, name in enumerate(ORDER)}
    strata = sorted(strata, key=lambda s: (rank.get(s["stratum"], len(ORDER)), s["stratum"]))
    names = [s["stratum"] for s in strata]
    per ={s["stratum"]: summarize_stratum(s) for s in strata}
    seeds = sorted({s.get("seed") for s in strata if s.get("seed") is not None})
    drawn = sorted({s.get("drawn") for s in strata if s.get("drawn")})
    snapshot = next((s.get("snapshot") for s in strata if s.get("snapshot")), None)
    all_checked = sum(x["n_checked"] for x in per.values())
    confirmed = sum(x["confirmed_by_person"] for x in per.values())
    return {
        "about": "Precision of claims and links on a fixed random sample, checked by reading the code at "
                 "the pinned commits. Verdicts with confirmed_by null were made by an AI agent and await "
                 "confirmation by a person. Method: docs/accuracy.md.",
        "sample": {"seed": seeds[0] if len(seeds) == 1 else seeds, "drawn": drawn[0] if len(drawn) == 1 else drawn,
                   "data_snapshot": (snapshot or {}).get("data"), "plugmap_commit": (snapshot or {}).get("plugmap_commit"),
                   "verdict_files": "tests/accuracy/<stratum>.yml"},
        "checked": all_checked,
        "confirmed_by_person": confirmed,
        "agent_only": all_checked - confirmed,
        "order": names,
        "strata": per,
    }


def build(directory=SAMPLE_DIR, path=ACCURACY):
    strata = [load(p) for p in stratum_files(directory)]
    problems = [p for s in strata for p in validate(s)]
    if problems:
        raise SystemExit("\n".join(problems))
    out = summarize(strata)
    text = json.dumps(out, indent=1, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return out
