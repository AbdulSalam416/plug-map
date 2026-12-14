"""Trial (PLAN 1.4): profile matching beyond one file. A measurement, not part of the pipeline.

The code reader records a profile (vocab/profiles.yml) from string literals in the files that make
a read or write call. This script asks what wider scopes would add, without changing extraction,
data/ or site/:

    file        the committed claims (baseline)
    repo        string literals in any main-code file of the repository (not tests or examples,
                classed as in extract/code.py), attached to every main-code read and write
    repo+config the same, plus whole-word names in config files (YAML, TOML, JSON, INI, CFG) in
                main places, as far as the sparse checkout holds them

For each scope it counts directed writer -> reader pairs per format (as the site's linkStrength()
does: both calls in the tool's own code, writer != reader) and how many share a profile entry.
With --wide-roles reads, only reads get the wider scope and writes keep the file scope. With
--sample it prints newly linked pairs with the files and lines where each shared name appears,
for a precision check by reading both ends. Results and method: docs/trials/profile-scope.md.

Clones are read as text, never executed. A clone whose HEAD isn't the commit recorded in
data/tools/ is skipped (and counted). HEAD is read from .git files, without running git.

    PLUGMAP_CACHE=/path/to/cache python scripts/profile_scope.py
    PLUGMAP_CACHE=... python scripts/profile_scope.py --exclude wind_speed,air_temperature
    PLUGMAP_CACHE=... python scripts/profile_scope.py --sample 20 --seed 1 --scope repo
    PLUGMAP_CACHE=... python scripts/profile_scope.py --wide-roles reads
"""
import argparse
import glob
import json
import os
import random
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plugmap.extract import code  # noqa: E402
from plugmap.harvest import repo_dir  # noqa: E402
from plugmap.paths import CLAIMS_DIR, TOOLS_DIR, load_config  # noqa: E402
from plugmap.vocab import Vocabulary  # noqa: E402

CONFIG_EXTS = {".yml", ".yaml", ".toml", ".json", ".ini", ".cfg"}
# A whole word in a config file: keys and values are not quoted there, so literals can't be used.
CONFIG_WORD = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9_]{1,100}(?![A-Za-z0-9_])")
SCOPES = ("file", "repo", "repo+config")


def tool_key(url):
    return re.sub(r"^https?://", "", url).rstrip("/")


def clone_head(d):
    """Commit checked out in a clone, read from .git files (no git process). None if unknown."""
    g = os.path.join(d, ".git")
    try:
        with open(os.path.join(g, "HEAD"), encoding="utf-8") as f:
            head = f.read().strip()
        if not head.startswith("ref:"):
            return head
        ref = head[4:].strip()
        if os.path.isfile(os.path.join(g, ref)):
            with open(os.path.join(g, ref), encoding="utf-8") as f:
                return f.read().strip()
        with open(os.path.join(g, "packed-refs"), encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref:
                    return parts[0]
    except OSError:
        pass
    return None


def read_names(path):
    with open(path, encoding="utf-8") as f:
        return {ln.strip() for ln in f if ln.strip() and not ln.startswith("#")}


def load_data():
    claims, tools = [], {}
    for path in sorted(glob.glob(os.path.join(CLAIMS_DIR, "*.jsonl"))):
        with open(path, encoding="utf-8") as f:
            claims += [json.loads(line) for line in f if line.strip()]
    for path in sorted(glob.glob(os.path.join(TOOLS_DIR, "*.json"))):
        with open(path, encoding="utf-8") as f:
            for t in json.load(f):
                if t.get("read"):
                    tools[tool_key(t["repo"])] = t
    return claims, tools


def entries(profiles, words, text=None):
    """Profile entries ("cf:air_temperature", "cf_conventions") for a set of names and a text."""
    out = set()
    for pid, names, rx in profiles:
        out.update(pid + ":" + n for n in words & names)
        if rx and text is not None and rx.search(text):
            out.add(pid)
    return out


def scan(vocab, d, terms):
    """Profile entries per term in main code and in config files, with where each was found.

    Returns {"repo": {term: {entry: [(file, line)]}}, "config": {...}, "calls": {(term, role): [(file, line)]}}.
    Uses the code reader's file walk, comment stripping, file classes and literal pattern.
    """
    exts = {e for _, _, es, _ in vocab.code for e in es}
    out = {"repo": defaultdict(lambda: defaultdict(list)), "config": defaultdict(lambda: defaultdict(list)),
           "calls": defaultdict(list), "config_files": []}
    per_lang = Counter()
    for path in code.source_files(d, exts):
        ext = os.path.splitext(path)[1]
        lang = code.EXT_LANG.get(ext, ext)
        if per_lang[lang] >= code.MAX_FILES:
            continue
        per_lang[lang] += 1
        rel = os.path.relpath(path, d)
        if code.where(rel) != "main":
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except OSError:
            continue
        parts = []
        for i, s, c in code.code_lines(lines, ext):
            parts.append(c)
            for term, role, term_exts, rx in vocab.code:
                if term in terms and role in ("reads", "writes") and ext in term_exts and rx.search(c):
                    out["calls"][(term, role)].append((rel, i))
            lits = set(code.NAME_LITERAL.findall(c))
            if lits:
                for term in terms:
                    for e in entries(vocab.profiles[term], lits):
                        out["repo"][term][e].append((rel, i))
        joined = "".join(parts)
        for term in terms:
            for pid, _, rx in vocab.profiles[term]:
                if rx and rx.search(joined):
                    out["repo"][term][pid].append((rel, 0))
    for root, dirs, files in os.walk(d):
        dirs[:] = sorted(x for x in dirs if x not in code.SKIP_DIRS and not x.startswith("."))
        for fn in sorted(files):
            if os.path.splitext(fn)[1].lower() not in CONFIG_EXTS:
                continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, d)
            if os.path.islink(path) or os.path.getsize(path) > code.MAX_BYTES or code.where(rel) != "main":
                continue
            out["config_files"].append(rel)
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
            for i, line in enumerate(text.splitlines(), 1):
                if line.lstrip().startswith(("#", ";")):
                    continue
                words = set(CONFIG_WORD.findall(line))
                for term in terms:
                    for e in entries(vocab.profiles[term], words, line):
                        out["config"][term][e].append((rel, i))
    return out


def pairs(writers, readers):
    """Directed (writer, reader) pairs with the profile entries they share."""
    out = {}
    for w, a in writers.items():
        for r, b in readers.items():
            if w != r:
                out[(w, r)] = a & b
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--exclude", action="append", default=[],
                    help="names left out of every profile: a file (one per line) or a comma-separated list")
    ap.add_argument("--wide-roles", default="reads,writes",
                    help="roles that get the wider scopes; the others keep the file scope (default: reads,writes)")
    ap.add_argument("--sample", type=int, default=0, help="print this many newly linked pairs per scope")
    ap.add_argument("--scope", action="append", help="scope(s) to sample from (default: all wider scopes)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--json", help="write the results (pairs and where names were found) to this file")
    a = ap.parse_args(argv)

    packs = sorted({p for c in load_config()["categories"] for p in c.get("pack", [])})
    vocab = Vocabulary(packs)
    exclude = set()
    for x in a.exclude:
        exclude |= read_names(x) if os.path.isfile(x) else {n.strip() for n in x.split(",") if n.strip()}
    if exclude:
        vocab.profiles = {t: [(pid, names - exclude, rx) for pid, names, rx in ps] for t, ps in vocab.profiles.items()}
    dropped = lambda es: {e for e in es if e.split(":", 1)[-1] not in exclude}  # noqa: E731

    claims, tools = load_data()
    terms = sorted(vocab.profiles)
    # (term, role) -> {tool: baseline profile}, main-code calls only, as on the site.
    calls = defaultdict(dict)
    for c in claims:
        if c["method"] == "code" and c.get("where", "main") == "main" and c["role"] in ("reads", "writes") \
                and c["term"] in vocab.profiles:
            calls[(c["term"], c["role"])][tool_key(c["repo"])] = dropped(set(c.get("profile", [])))
    involved = sorted({k for v in calls.values() for k in v})
    scans, skipped = {}, []
    for i, k in enumerate(involved, 1):
        t = tools.get(k)
        d = repo_dir(t["repo"]) if t else None
        if not d or not os.path.isdir(d):
            skipped.append((k, "no clone"))
            continue
        if clone_head(d) != t.get("commit"):
            skipped.append((k, "HEAD differs from the recorded commit"))
            continue
        scans[k] = scan(vocab, d, terms)
        if i % 25 == 0:
            print(f"  scanned {i}/{len(involved)}", file=sys.stderr)

    wide_roles = set(a.wide_roles.split(","))

    def profile(scope, term, role, tool, base):
        if scope == "file" or role not in wide_roles or tool not in scans:
            return base
        s = scans[tool]
        out = base | set(s["repo"][term])
        if scope == "repo+config":
            out |= set(s["config"][term])
        return out

    print(f"Tools with a main-code read or write of a profiled format: {len(involved)}; "
          f"scanned {len(scans)}, skipped {len(skipped)}")
    # Check: the files with the calls, as rescanned here, give the committed (file-scope) profiles.
    same = differ = 0
    for (term, role), by_tool in calls.items():
        for k, base in by_tool.items():
            if k not in scans:
                continue
            files = {f for f, _ in scans[k]["calls"].get((term, role), [])}
            again = {e for e, locs in scans[k]["repo"][term].items() if any(f in files for f, _ in locs)}
            same, differ = (same + 1, differ) if again == base else (same, differ + 1)
    print(f"Rescan of the files with the calls matches the committed profile for {same} claims, differs for {differ}")
    for k, why in skipped:
        print(f"  skipped {k}: {why}")
    print(f"Wider scopes apply to: {', '.join(sorted(wide_roles))}")
    if exclude:
        print(f"Excluded names: {len(exclude)} ({', '.join(sorted(exclude)[:12])}{'…' if len(exclude) > 12 else ''})")
    config_files = Counter()
    for s in scans.values():
        for term in s["config"]:
            for e, locs in s["config"][term].items():
                config_files.update({f for f, _ in locs})
    result = {"terms": {}, "skipped": skipped}
    new_pairs = defaultdict(list)
    for term in terms:
        W, R = calls.get((term, "writes"), {}), calls.get((term, "reads"), {})
        if not W or not R:
            continue
        by_scope = {}
        for scope in SCOPES:
            by_scope[scope] = pairs({w: profile(scope, term, "writes", w, p) for w, p in W.items()},
                                    {r: profile(scope, term, "reads", r, p) for r, p in R.items()})
        base = by_scope["file"]
        n = len(base)
        print(f"\n{term}: {len(W)} writers, {len(R)} readers, {n} pairs")
        result["terms"][term] = {"writers": len(W), "readers": len(R), "pairs": n}
        for scope in SCOPES:
            ps = by_scope[scope]
            linked = {p for p, s in ps.items() if s}
            gained = sorted(p for p in linked if not base[p])
            drivers, ids = Counter(), Counter()
            for p in gained:
                drivers.update(ps[p])
                ids.update({e.split(":")[0] for e in ps[p]})
            print(f"  {scope:12s} linked {len(linked):5d} ({100 * len(linked) / n:.1f}%)  gained {len(gained):5d}"
                  f"  by profile {dict(ids)}")
            if gained:
                print("               top entries in gained pairs: "
                      + ", ".join(f"{e} {c}" for e, c in drivers.most_common(15)))
            result["terms"][term][scope] = {"linked": len(linked), "gained": len(gained),
                                            "drivers": drivers.most_common(40)}
            if scope != "file":
                new_pairs[scope] += [(term, w, r, sorted(ps[(w, r)])) for w, r in gained]
    seen = Counter(os.path.basename(f) for s in scans.values() for f in s["config_files"])
    print(f"\nConfig files read: {sum(seen.values())} in {sum(1 for s in scans.values() if s['config_files'])} tools "
          f"({', '.join(f'{n} {c}' for n, c in seen.most_common(8))})")
    print("Config files that contributed a name:", dict(config_files.most_common(20)) or "none")

    if a.sample:
        rng = random.Random(a.seed)
        for scope in a.scope or SCOPES[1:]:
            pool = new_pairs[scope]
            if scope == "repo+config":  # what config adds on top of repo scope
                repo_set = {(t, w, r) for t, w, r, _ in new_pairs["repo"]}
                pool = [p for p in pool if p[:3] not in repo_set]
            pick = rng.sample(pool, min(a.sample, len(pool)))
            print(f"\n=== sample of {len(pick)} of {len(pool)} pairs newly linked at scope {scope} (seed {a.seed}) ===")
            for n_, (term, w, r, shared) in enumerate(pick, 1):
                print(f"\n[{n_}] {term}: {w}  ->  {r}   shared: {', '.join(shared)}")
                for tool, role in ((w, "writes"), (r, "reads")):
                    s = scans[tool]
                    sites = s["calls"].get((term, role), [])
                    print(f"   {role:6s} {tool} @ {tools[tool]['commit'][:10]}  calls: "
                          + ", ".join(f"{f}:{ln}" for f, ln in sites[:6]))
                    for e in shared:
                        locs = s["repo"][term].get(e, []) + [(f + " [config]", ln) for f, ln in s["config"][term].get(e, [])]
                        print(f"      {e}: " + ", ".join(f"{f}:{ln}" for f, ln in locs[:6])
                              + (f" (+{len(locs) - 6})" if len(locs) > 6 else ""))
    if a.json:
        result["new_pairs"] = {k: v for k, v in new_pairs.items()}
        result["scans"] = {k: {"repo": {t: dict(v) for t, v in s["repo"].items()},
                               "config": {t: dict(v) for t, v in s["config"].items()},
                               "calls": {f"{t}|{r}": v for (t, r), v in s["calls"].items()},
                               "config_files": s["config_files"]}
                           for k, s in scans.items()}
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1)


if __name__ == "__main__":
    main()
