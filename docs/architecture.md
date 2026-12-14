# Architecture

Plug Map is a small batch pipeline that produces a dataset, plus a static website that displays it. It has no server, no database, and one Python dependency (PyYAML).

```
config/categories.yml ─┐
                       ▼
 1. select     catalog.py     OpenSustain.tech projects.csv  →  rows for one category
 2. harvest    harvest.py     sparse, shallow git clone per tool  →  cache/repos/
 3. extract    extract/*.py   three readers apply vocab/*.yml  →  claims
                 code.py        I/O calls in 12 languages          role: reads | writes | speaks | pulls
                 deps.py        dependency manifests            role: uses
                 readme.py      README sentences                role: uses
               purl.py        Package-URL for each tool
 4. record     pipeline.py    data/claims/<slug>.jsonl + data/tools/<slug>.json   (committed; the raw extraction)
 5. aggregate  corrections.py config/corrections.yml: reviewed corrections, applied to the claims
                              and direct links here, before anything below is built
               aggregate.py   site/data/index.json + site/data/<slug>.json        (committed)
               links.py       site/data/links.json: every link between tools, tiered
               converters.py  site/data/converters.json: tools that read one format and write another
                              site/data/accuracy.json: a copy of data/accuracy.json, for the About page
               report.py      site/data/report.json: the report page's numbers (docs/report.md)
 6. view       site/          static HTML/JS reads site/data/

 deps          deplinks.py    cached clones at the recorded commit → data/deps/<slug>.json
                              (every declared dependency) → data/deplinks.json (tool A depends on B)
               imports.py     both clones of each link → does A's own code import B's package?
                              run after step 4 by `run`, or alone by `deps`

 optional      ai.py          README → model → verified proposals → vocab/proposals.yml → human review
```

## Design decisions

**Knowledge lives in data, not code.** No Python file names a format, library or standard. Everything the extractors recognise is defined in `vocab/core.yml` and `vocab/packs/*.yml`, so improving recall or fixing a false positive means editing YAML, by pull request. `python -m plugmap validate` and the CI keep those files well-formed.

**Category by category.** The catalog has 13 categories and about 2,800 projects. Each category is mapped with the core vocabulary plus the pack(s) listed for it in `config/categories.yml`. That keeps each vocabulary focused: energy protocols aren't searched for in glaciology tools. The order of `categories` is the rollout order shown on the site.

**Claims, not conclusions.** The unit of data is one claim: *tool X reads/writes/speaks/pulls/uses term Y, because of evidence Z*. Claims carry their method and evidence, so users can judge them and the site can rank or filter them. Conclusions such as upstream and downstream are computed later from claims, once, by `links.py` when the site data is built.

**Three readers with different strengths.**

| Reader | Finds | Direction? | Precision |
|---|---|---|---|
| Code calls | `to_netcdf(`, `pd.read_parquet(`, `EntsoePandasClient(`… | yes | high: 49/50 in the [accuracy sample](accuracy.md) |
| Dependencies | `netcdf4` in requirements, `PowerModels` in Project.toml… | no | high: 48/50; a dependency may be unused |
| README | "supports CIM", "data from ERA5"… | no | 48/50, though 3 more were right only because the code backs them; ecosystem names need a usage word on the same line |

Weak dependencies (e.g. `xarray`, which suggests but doesn't prove NetCDF) are recorded with `weak: true` and left out of the site.

**Safety.** Repositories are third-party content:
- Clones are `--depth 1 --filter=blob:none` with a sparse checkout of top-level docs and manifests plus source files in the languages listed in `LANGUAGES` (`plugmap/vocab.py`). Jupyter notebooks are left out: saved outputs make them large (1.4 GB for the energy categories), and a call in one would only count as an example. Minified bundles, `node_modules/`, `vendor/` and `third_party/` are left out of the clone, and the code reader also skips vendored folders spelled otherwise (`thirdParty/`, `3rdparty/`, `external/`…). When `SPARSE` changes, existing clones are updated at the commit already recorded, so claims stay pinned.
- Nothing is imported, built or executed. Files over 400 KB and symlinks are skipped.
- `GIT_TERMINAL_PROMPT=0` means a private or moved repository fails rather than asking for credentials. `GIT_LFS_SKIP_SMUDGE=1` keeps Git LFS from downloading large data files.
- In the AI step, README text is fenced with a random token and treated as data.
- The site inserts all repository text as text nodes, never as HTML.

**Direct dependency links.** A tool that lists another tool's package in its manifests depends on it; that is a fact of the manifest, not an inference. The dependency reader keeps only names that match a vocabulary term, so `python -m plugmap deps` records the full list separately, from the clones already in the cache, and matches it against the package names tools declare, within one registry. It reads `.git/HEAD` as text to make sure each clone is still at the commit the claims cite, and it doesn't touch `data/claims/`, `data/tools/` or `data/snapshots.json`. Declared names aren't checked against the registries; see `docs/claims.md` for the limits.

**Import evidence.** A declaration isn't use: a meta-package can list libraries it only installs, and a tool can keep a dependency it no longer calls. So each direct link also records whether the dependent imports the dependency (`import` in `data/deplinks.json`, computed by `plugmap/imports.py` inside `deplinks.refresh`, so `run` and `deps` both produce it). Both ends of a link are mapped tools with cached clones; both are checked to be at the commits the link records, as `capture_tool` checks them, and a clone that isn't gives `unknown` with the reason rather than a guess.

1. *Import names, from the dependency's clone at `to_commit`.* The language follows the link's registry (PyPI and conda: Python; Julia; CRAN: R; npm: JavaScript and TypeScript; Cargo: Rust). Python: a literal package list in `pyproject.toml` (`packages = […]`, Hatch's `"src/x"`, Poetry's `{include = "x"}`), `setup.cfg` or `setup.py` (`packages=[…]`, `py_modules=[…]`) when there is one, else the package folders (with `__init__.py`) in the root and in `src/` whose path the code reader classes as main code, plus a top-level module named after the distribution. A folder without `__init__.py` that holds packages is a namespace, so `src/oemof/solph/` gives `oemof.solph`, not `oemof`. Other languages: the `name` in `Project.toml`, `Package:` in `DESCRIPTION`, the package.json `name`, the Cargo crate name with `-` as `_`. Only when none of these gives a name is the declared distribution name used (lower case, `-` as `_`). `names_from` records which source it was.
2. *Imports, in the dependent's clone at `commit`.* The scan reuses the code reader's `source_files`, `where` and `code_lines` (`plugmap/extract/code.py`), so vendored folders, bundles, the file cap, comments, docstrings and the main/examples/tests split are exactly the code reader's. Each language's import statements are matched (see `docs/claims.md`), and the evidence is chosen as the code reader chooses it: the first in main code, else in examples, else in tests.
3. *Two guards.* Under a namespace that other mapped tools share (`oemof`), an import below a package's name must name one of its modules or a name in its `__init__.py`: the `oemof` meta-package has an `oemof/__init__.py` but no `solph`, so `from oemof import solph` is oemof-solph's. And a name the dependent has a package of its own for (`utils`) is its own code, so that name isn't counted; if no name is left the result is `unknown`.

Limits. It finds import *statements*, not calls: an imported module may go unused (in the accuracy sample, all 24 links it finds imported in main code were checked as imported and used). It misses what no import statement shows: dynamic imports (`importlib.import_module(name)`, or a string handed to a lazy-import helper, as in ANDES's `LazyImport('import pypowsybl')`, which comes out `no`), use through another package that re-exports the dependency (mosaik's tutorials run pandapower through `mosaik_components.pandapower`), calls into Python from Julia (`pyimport`), and R packages that import only through a `NAMESPACE` file, which isn't in the sparse checkout (roxygen tags are read instead). A dependency declared for another package's sake (grid2op lists `pypsa` in its `chronix2grid` extra and imports only `chronix2grid`) is `no`, which is right: grid2op itself doesn't use it. Notebooks aren't in the clones, so an import only there isn't seen. The evidence line follows the code reader's walk order, so it can be a main-code script outside the package (GHEtool's `Articles/…/IEA_HPT_magazine.py`) when the package also imports it. Import names declared through `package_dir` mappings or setuptools `find` options other than the folder layout aren't read; the tree is used instead.

**Corrections on top of the raw extraction.** A wrong claim is first fixed in the vocabulary or the rules, so every tool gets the fix. What no general rule can fix without naming a tool goes into `config/corrections.yml`, a reviewed file of corrections ([corrections.md](corrections.md#the-corrections-file)): remove a claim, change its role, or override the import check of a direct link, each with a reason, a source and who reviewed it. The corrections are applied when the site data is built, not when claims are written: `data/claims/` and `data/deplinks.json` stay the raw extraction, so the change log compares extractor with extractor and the accuracy sample measures the rules, not the hand fixes. Dropping corrected claims from `data/claims/` instead would make every correction look like a change in the tool, would hide extractor errors from the sample, and would leave nothing to check a correction against after a re-map. Each entry is pinned to the commit it was checked at; when the tool is read at a new commit the entry matches nothing, isn't applied, and `python -m plugmap validate` fails until a person checks it again.

**Committed outputs.** `data/` and `site/data/` are committed. Viewing or deploying the site needs no cloning, and git history shows how the map changed. `cache/` (cloned repositories, about 1 GB) is not committed.

## Modules

| File | Responsibility |
|---|---|
| `plugmap/paths.py` | folder layout, config loading, `.env` loading |
| `plugmap/catalog.py` | sparse-clone the catalog repository, read `projects.csv`, filter by category |
| `plugmap/harvest.py` | parallel clones into `cache/repos/<host>__<owner>__<repo>` (`github`, `gitlab`, `bitbucket` for the big hosts, the full host name otherwise), reused across runs |
| `plugmap/vocab.py` | load core + packs, compile patterns, build the dependency index, `validate()` |
| `plugmap/extract/deps.py` | parsers for requirements*.txt, pyproject.toml (including optional dependencies and dependency groups), setup.py, setup.cfg, environment*.yml, Pipfile, package.json, composer.json, Gemfile, Cargo.toml, Project.toml (Julia, including weak deps), go.mod, DESCRIPTION (R), pom.xml, build.gradle |
| `plugmap/extract/readme.py` | strip badges, images, HTML, code blocks and link targets (URLs); take the tool's own name out; match line by line |
| `plugmap/extract/code.py` | walk source files (up to 4,000 per language per repo), skip comments (in each language's syntax), docstrings, vendored folders and minified bundles, class each file as main code, examples or tests, one claim per (term, role) with a count and the best evidence line (main code first) |
| `plugmap/purl.py` | Package-URL from the declared package name, falling back to `pkg:github/...`; all declared names (including Julia's) for matching dependencies |
| `plugmap/deplinks.py` | `python -m plugmap deps`: every declared dependency with its manifest, registry and scope (runtime, optional or dev), read from the cached clones (skipped when a clone's HEAD, read from `.git` as text, isn't the recorded commit); direct links where a dependency matches a name another tool declares in the same registry (or a conda package matches a PyPI name, flagged) |
| `plugmap/imports.py` | import evidence for each direct link: the dependency's import names from its clone, import statements in the dependent's clone (with the code reader's file rules), `main`, `examples_or_tests`, `no` or `unknown` with the best line; both clones checked to be at the recorded commits |
| `plugmap/pipeline.py` | run a category; exclude "home" terms (PyPSA doesn't *use* PyPSA) |
| `plugmap/corrections.py` | load `config/corrections.yml`, apply it to claims and direct links (for `aggregate.py` and `report.py`), and check it for `validate`: schema, and that every entry still matches the data |
| `plugmap/aggregate.py` | compact JSON for the site, with the corrections applied; catalog totals cache |
| `plugmap/links.py` | the one definition of a link between tools: which pairs, which direction, which tier, and the claims behind each side; written to `site/data/links.json` |
| `plugmap/converters.py` | tools that read one term and write another in their own code, by the same rules as links; written to `site/data/converters.json` |
| `plugmap/report.py` | the report page's numbers, from `data/`, the domain verdict file and `site/data/links.json`, written to `site/data/report.json`; see [report.md](report.md) |
| `plugmap/remap_summary.py` | per-category before/after counts for the monthly re-map pull request |
| `plugmap/schema.py` | check every file in `data/` against its JSON Schema in `schema/`, with a validator for the subset of draft 2020-12 the schemas use (no third-party library) |
| `plugmap/datapackage.py` | `datapackage.json` (Frictionless Data Package v2) generated from the files in `data/` |
| `plugmap/changes.py` | `python -m plugmap changes`: what changed per tool between two copies of `data/` (a folder, or `data/` at a git ref read with `git show`); `data/changes/<date>.json` and the Markdown for the re-map pull request |
| `plugmap/accuracy.py` | `python -m plugmap accuracy`: precision and fit per stratum from the verdict files in `tests/accuracy/` (drawn by `tests/accuracy/draw.py`), written to `data/accuracy.json`; see [accuracy.md](accuracy.md) |
| `plugmap/ai.py` | providers (OpenAI Responses API, Anthropic Messages API), prompt, verification, proposals file |
| `plugmap/cli.py` | the `python -m plugmap` commands |

## The site

`site/index.html`, `site/app.js` and `site/styles.css` are a dependency-free single page with hash routing:

- `#/`: a lookup first ("What do you have?": one box over term labels and ids and tool names and repositories, results as links to the term or tool page, Enter opens the first, arrow keys move through them), then the most common terms and the category list
- `#/category/<slug>`: coverage, read/write chart, sources, ecosystems, protocols, filterable tool list
- `#/tool/<host/owner/repo>`: claims grouped by role, each linking to the exact file and line at the commit that was read and to a pre-filled "This claim is wrong" issue form, a "corrected" note on a claim or import line set by a reviewed correction, and a "Corrections" list with each one's reason and source; a "Report a missing plug" link; upstream and downstream tools
- `#/term/<term id>`: one term: its kind, layer and whether it is a domain format; the tools that read, write, speak or pull it (main code first, calls only in tests or examples apart) and the ones that only mention it in a dependency or README, each with its evidence; the categories that use it; the converters from and to it; the links between tools that run through it, by tier. Every term name on the site links here
- `#/converters`: format pairs A → B with the tools that read A and write B in their own code, most tools first, filterable by format or tool, each tool with the two evidence lines
- `#/vocabulary`: proposals and every term per layer with usage counts
- `#/report`: how far the evidence goes that tools connect, in four findings with an inline SVG chart each and the caveats, all numbers from `site/data/report.json` ([report.md](report.md)); `#/report/<finding>` scrolls to one finding
- `#/about`: method and caveats, how corrections work (`#/about/corrections`), and the accuracy sample from `site/data/accuracy.json`: precision per stratum with n and the 95% interval, the fit of links by tier and of direct dependencies by scope, and how many verdicts a person has confirmed

**Upstream and downstream** come from two kinds of evidence. A declared dependency: tool B is upstream of A if A's manifests list B's package as a `runtime` or `optional` dependency (`data/deplinks.json`, from `python -m plugmap deps`); a `dev` dependency (tests, docs, tooling) doesn't count. And code claims, which carry a direction, but only calls in the tool's own code: a call found only in tests or examples (`where` in the claims) is shown on the tool page but not counted. Tool B is upstream of A if B writes a specific term (not CSV or JSON) that A reads; a tool is never linked to itself. `plugmap/links.py` works out every link once, when the site data is built (`aggregate.py` passes it `data/deplinks.json`), and writes them to `site/data/links.json` with their tier (below), the claim behind each side and, for a dependency, the manifest entry; the site reads that file and doesn't decide links itself. Each (upstream, downstream) pair is one link with the strongest tier its evidence supports: `direct` (a declared dependency; formats shared the same way are kept on it), `domain` (a shared domain format, `semantic: true` in the vocabulary), `names` (a shared profile entry, below; shown as "Same variable names in code") or `container` (only container formats). That order follows the [accuracy sample](accuracy.md): shared variable names didn't show that two tools' files match, so `names` ranks below `domain`. A format link that runs against the dependency (the dependent writes what its dependency reads) stays a separate link in its own tier. A direct link carries its import evidence (above) into `links.json`, and the site says on each one whether the dependent imports the package, with the line, or that it is declared but not imported in main code; such a link keeps its tier and stays on the map. Tier ids are strings and their order is `tiers` in `index.json`, so a stronger tier can go in front later. Within a tier, the tool page ranks matches by inverse document frequency, `log(N / tools using term)`, so a shared MATPOWER file counts for more than shared NetCDF; that weighting is done in the browser, from the category files.

**Converters** (`plugmap/converters.py`, `site/data/converters.json`) follow the same rules as links, within one tool: T reads A and writes B, both in its own code, A and B specific and different. Both calls are in T, but nothing shows they are one code path, so the site says T *could* turn A into B and shows both evidence lines.

**Profiles** (`vocab/profiles.yml`) say what's inside a file beyond its format. For a read or write of NetCDF, Zarr or HDF5 in main code, the code reader records the CF standard names, ERA5 variable names and CF conventions marker found as string literals in the code of the same file (`profile` on the claim, `pf` on the site). In a file that reads or writes more than one of these formats, each line's names go only to the format whose call is nearest, so the ERA5 names of a NetCDF read don't end up on an HDF5 write in the same file. The claim's evidence line is then a call in the main-code file with the most profile entries, when there is one. Neighbours that share a profile entry show the shared names and rank above links through a container format only, below domain formats. It's file-scoped on purpose: names in another module aren't linked to the call, so a missing match is not evidence of a mismatch. A match is weak evidence of a fit: in the accuracy sample, 1 of the 20 links with shared names fit and 7 partly, mostly where a tool re-saves a raw ERA5 download, and short names such as `t2m` are shared by very different data (see [findings.md](findings.md#accuracy-sample)).

The only external resource is Google Fonts; the page falls back to system fonts without it.
