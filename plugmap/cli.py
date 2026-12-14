"""Command line: python -m plugmap <command>. Run `python -m plugmap --help` for the list."""
import argparse
import http.server
import json
import os
import socketserver
import sys
from functools import partial

from .paths import ROOT, SITE_DATA, load_config


def cmd_catalog(a):
    from . import catalog
    path = catalog.fetch(refresh=a.refresh)
    counts = catalog.category_counts()
    print(f"Catalog: {path}\n{sum(counts.values())} projects in {len(counts)} categories:")
    for name, n in sorted(counts.items(), key=lambda x: -x[1]):
        print(f"  {n:5d}  {name}")


def cmd_run(a):
    from . import aggregate, catalog, datapackage, deplinks, pipeline
    if a.all:
        names = [c["name"] for c in load_config()["categories"] if c.get("pack")]
    elif a.category:
        names = a.category
    else:
        sys.exit("Give --category NAME (repeatable) or --all.")
    if a.reextract:
        # Nothing is cloned or fetched, not even the catalog; every category is checked before
        # any is written, so a problem in the last one doesn't leave the first ones re-extracted.
        if not os.path.exists(catalog.catalog_path()):
            sys.exit("--reextract needs the cached catalog (cache/catalog); none found.")
        problems = [p for name in names for p in pipeline.cached_harvest(name)[1]]
        if problems:
            sys.exit(f"Can't re-extract from the cache: {len(problems)} problem(s). Nothing was written.\n  "
                     + "\n  ".join(problems)
                     + "\nRe-map these categories without --reextract (that reads the repositories again), "
                       "or restore the clones.")
    else:
        catalog.fetch()
    for name in names:
        pipeline.run_category(name, refresh=a.refresh, workers=a.workers, reextract=a.reextract)
    # The clones are now at the commits just recorded: record their dependencies too, so
    # data/deps and data/deplinks.json don't stay pinned to the previous snapshot.
    print("Recording dependencies…")
    _report_links(*deplinks.refresh(names))
    datapackage.write()
    print("Building site data…")
    aggregate.build_site_data()


def cmd_site(a):
    from . import aggregate
    aggregate.build_site_data()


def cmd_deps(a):
    from . import deplinks
    if a.all:
        names = [c["name"] for c in deplinks.mapped_categories()]
    elif a.category:
        names = a.category
    else:
        sys.exit("Give --category NAME (repeatable) or --all.")
    _report_links(*deplinks.refresh(names))


def _report_links(found, vocab):
    from . import deplinks
    s = deplinks.summary(found, vocab)
    print(f"{s['links']} direct links -> data/deplinks.json")
    print("  by registry: " + ", ".join(f"{k} {v}" for k, v in s["by_registry"].items())
          + f" ({s['cross_registry']} conda dependencies matched to a PyPI name)")
    print("  by scope: " + ", ".join(f"{k} {v}" for k, v in s["by_scope"].items()))
    print(f"  {s['with_terms']} also match a vocabulary term ({s['with_ecosystem_terms']} an ecosystem term); "
          f"{s['shared_name']} go to a name more than one tool declares")
    print("  imported by the dependent: " + "; ".join(
        f"{scope} " + ", ".join(f"{k} {n}" for k, n in sorted(c.items())) for scope, c in s["imported"].items() if c))


def cmd_changes(a):
    from . import changes
    changes.run(a.before, a.after, from_git=a.from_git, write_file=a.write, as_json=a.json,
                limit=a.limit, max_chars=a.max_chars)
def cmd_accuracy(a):
    from . import accuracy
    out = accuracy.build()
    print(f"{out['checked']} verdicts ({out['confirmed_by_person']} confirmed by a person) -> data/accuracy.json")
    for name, s in out["strata"].items():
        if s["n_checked"]:
            lo, hi = s["wilson95"]
            fit = f"  fits {s['fit_rate']['rate']:.0%}" if "fit_rate" in s and s["fit_rate"]["n"] else ""
            print(f"  {name:22s} {s['n_correct']:3d}/{s['n_checked']:<3d} {s['precision']:.0%} [{lo:.0%}, {hi:.0%}]{fit}")


def cmd_validate(a):
    from . import corrections, datapackage, schema
    from .vocab import validate
    failed = False
    for what, check in (("Vocabulary", validate), ("data/ (against schema/)", schema.validate_data),
                        ("datapackage.json", datapackage.check),
                        ("config/corrections.yml (against schema/ and data/)", corrections.validate)):
        problems = check()
        if problems:
            failed = True
            print(f"{what}: {len(problems)} problem(s)\n  " + "\n  ".join(problems))
        else:
            print(f"{what} is valid.")
    if failed:
        sys.exit(1)


def cmd_datapackage(a):
    from . import datapackage
    path = datapackage.write()
    print(f"{len(datapackage.build()['resources'])} resources -> {os.path.relpath(path)}")


def cmd_propose(a):
    from . import ai
    ai.propose(a.category, limit=a.limit, model=a.model, provider=a.provider)
    if not a.no_site:
        from . import aggregate
        aggregate.build_site_data()


def cmd_status(a):
    from .paths import slugify
    from .paths import TOOLS_DIR
    for c in load_config()["categories"]:
        p = os.path.join(TOOLS_DIR, slugify(c["name"]) + ".json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                tools = json.load(f)
            print(f"  mapped   {c['name']}: {sum(t['read'] for t in tools)}/{len(tools)} tools read")
        else:
            print(f"  {c.get('status', 'queued'):8s} {c['name']}")


class _NoCacheHandler(http.server.SimpleHTTPRequestHandler):
    """Without a Cache-Control header browsers cache styles.css and app.js by guesswork,
    so after an edit the page can load the new HTML with the old CSS or JS."""

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


class _SiteServer(socketserver.ThreadingTCPServer):
    """Threaded, with a longer listen queue: the site fetches its data files in parallel (eight at
    once with the report), and a single-threaded server with a queue of 5 drops some of them."""
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 64


def cmd_serve(a):
    site = os.path.join(ROOT, "site")
    if not os.path.exists(os.path.join(SITE_DATA, "index.json")):
        sys.exit("No site data yet: run `python -m plugmap site` first.")
    handler = partial(_NoCacheHandler, directory=site)
    with _SiteServer(("127.0.0.1", a.port), handler) as httpd:
        print(f"Plug Map on http://localhost:{a.port}  (Ctrl+C to stop)")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m plugmap", description="Plug Map: which open-source sustainability tools share data formats.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("catalog", help="download the OpenSustain.tech catalog and list its categories")
    s.add_argument("--refresh", action="store_true", help="pull the latest catalog")
    s.set_defaults(func=cmd_catalog)
    s = sub.add_parser("run", help="map one or more categories, then rebuild the site data")
    s.add_argument("--category", action="append", help='catalog category, e.g. "Renewable Energy" (repeatable)')
    s.add_argument("--all", action="store_true", help="every category that has a vocabulary pack in config")
    how = s.add_mutually_exclusive_group()
    how.add_argument("--refresh", action="store_true", help="re-clone repositories instead of reusing the cache")
    how.add_argument("--reextract", action="store_true",
                     help="extract claims again from the cached clones at the recorded commits, without cloning "
                          "or fetching anything; stops if a clone is missing or at another commit. "
                          "Keeps the read dates; updates the extraction date")
    s.add_argument("--workers", type=int, default=12, help="parallel clones (default 12)")
    s.set_defaults(func=cmd_run)
    s = sub.add_parser("site", help="rebuild site/data from data/claims and data/tools")
    s.set_defaults(func=cmd_site)
    s = sub.add_parser("deps", help="record every declared dependency of mapped tools from the cache, "
                                    "and link tools that depend on each other")
    s.add_argument("--category", action="append", help="mapped category (repeatable)")
    s.add_argument("--all", action="store_true", help="every mapped category")
    s.set_defaults(func=cmd_deps)
    s = sub.add_parser("changes", help="what changed per tool between two copies of data/ (Markdown, or JSON)",
                       description="Compare two data folders tool by tool: claims per (term, role), read status, "
                                   "commits and direct dependency links. Prints a Markdown summary.")
    s.add_argument("before", nargs="?", help="data folder before (or, with --from-git, the folder after)")
    s.add_argument("after", nargs="?", help="data folder after (default: data/)")
    s.add_argument("--from-git", metavar="REF", help="read the before data from data/ at this git ref (e.g. main, HEAD~3)")
    s.add_argument("--write", action="store_true", help="also write <after>/changes/<after read date>.json (see docs/claims.md)")
    s.add_argument("--json", action="store_true", help="print the JSON record instead of Markdown")
    s.add_argument("--limit", type=int, default=30, help="items per Markdown section (default 30)")
    s.add_argument("--max-chars", type=int, default=12000, help="cap on the Markdown length (default 12000)")
    s.set_defaults(func=cmd_changes)
    s = sub.add_parser("accuracy", help="compute data/accuracy.json from the verdict files in tests/accuracy/")
    s.set_defaults(func=cmd_accuracy)
    s = sub.add_parser("validate", help="check the vocabulary, data/ against schema/, datapackage.json, "
                                        "and config/corrections.yml (every entry must still match the data)")
    s.set_defaults(func=cmd_validate)
    s = sub.add_parser("datapackage", help="rewrite datapackage.json from the files in data/")
    s.set_defaults(func=cmd_datapackage)
    s = sub.add_parser("propose", help="AI step: propose new vocabulary terms from READMEs")
    s.add_argument("--category", required=True)
    s.add_argument("--limit", type=int, default=20, help="number of READMEs to send (default 20)")
    s.add_argument("--provider", choices=["openai", "anthropic"], help="default from config/categories.yml")
    s.add_argument("--model", help="model ID (default from config/categories.yml)")
    s.add_argument("--no-site", action="store_true", help="don't rebuild site data afterwards")
    s.set_defaults(func=cmd_propose)
    s = sub.add_parser("status", help="show which categories are mapped")
    s.set_defaults(func=cmd_status)
    s = sub.add_parser("serve", help="serve the site locally")
    s.add_argument("--port", type=int, default=8080)
    s.set_defaults(func=cmd_serve)
    a = p.parse_args(argv)
    a.func(a)
