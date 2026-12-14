# Data formats

Each kind of file in `data/` has a JSON Schema (draft 2020-12) in `schema/`, and `datapackage.json` at the repository root describes every file as a [Frictionless Data Package](https://datapackage.org) (v2), with licence, source and schema. `python -m plugmap validate` checks all of `data/` against the schemas and CI runs it on every push. The tables below are the reference; the schemas say the same in machine-readable form.

| file | schema |
|---|---|
| `data/claims/<slug>.jsonl` | `schema/claim.schema.json` (each line) |
| `data/tools/<slug>.json` | `schema/tools.schema.json` |
| `data/deps/<slug>.json` | `schema/deps.schema.json` |
| `data/deplinks.json` | `schema/deplinks.schema.json` |
| `data/changes/<date>.json` | `schema/changes.schema.json` |
| `data/snapshots.json` | `schema/snapshots.schema.json` |
| `data/catalog_counts.json` | `schema/catalog_counts.schema.json` |

The schemas don't allow fields that aren't documented here, so a new field means updating this page and the schema together.

`config/corrections.yml` (schema `schema/corrections.schema.json`) isn't in `data/` and isn't a resource of the data package: it is reviewed, hand-edited input, like `config/categories.yml`. `validate` checks it separately, against its schema and against the data. See [corrections.md](corrections.md#the-corrections-file).

**Raw extraction and corrections.** `data/claims/` and `data/deplinks.json` hold what the extractor and the import check produced, unchanged. The site files in `site/data/` apply the reviewed corrections in `config/corrections.yml` on top: removed claims are left out, a corrected role or import result replaces the raw one. To use the data as the site shows it, apply the same file, e.g. with `plugmap.corrections.apply_claims` and `apply_deplinks`.

## `data/claims/<slug>.jsonl`: the dataset

One JSON object per line, one claim each. Example:

```json
{"term": "netcdf", "role": "writes", "method": "code", "weak": false, "count": 2,
 "evidence": "self.ds.to_netcdf(_path)", "file": "pypsa/network/io.py", "line": 1299, "where": "main",
 "tool": "pkg:pypi/pypsa", "repo": "https://github.com/PyPSA/PyPSA", "layer": "core",
 "commit": "6c45594596…"}
```

| field | always | meaning |
|---|---|---|
| `term` | yes | vocabulary id (see `vocab/*.yml`) |
| `role` | yes | `reads`, `writes`, `speaks`, `pulls` (from code) or `uses` (dependency, README) |
| `method` | yes | `code`, `dependency` or `readme` |
| `weak` | yes | `true` for hint-only dependencies (e.g. xarray → NetCDF); the site ignores these |
| `evidence` | yes | the code line (≤180 chars), `declares dependency <name>`, or the README line (≤220 chars) |
| `file` | code, readme | path within the repository |
| `line` | code | 1-based line number of the evidence |
| `count` | code | number of matching lines in the repository for this term and role, wherever they are |
| `where` | code | where the evidence was found: `main` (the tool's own code), `examples` (examples, docs, notebooks, tutorials, demos, benchmarks, gallery, experiments, evals, archived scripts: folders named `bench`, `benches`, `experiment(s)`, `eval(s)`, `archive(s)`, `archived` count too) or `tests`. Vendored copies of other projects (`vendor/`, `third_party/`, `thirdParty/`, `3rdparty/`, `external/`, in any case and with or without `-`/`_`) aren't read at all, except a Java package of that name, which is the project's own code. It is `main` whenever any match is in main code. |
| `profile` | code reads/writes of NetCDF, Zarr or HDF5 in main code, when found | sorted list of what's inside the file, from `vocab/profiles.yml`: `cf:<CF standard name>`, `era5:<ERA5 short name>`, or `cf_conventions`. Taken from string literals in the code of the files with the call; in a file with calls for more than one of these formats, each line's entries go to the format whose call is nearest. When a claim has a profile, its evidence is a call in the main-code file with the most profile entries. At most 100 entries |
| `tool` | yes | Package-URL of the tool; `null` when none could be made (a repository on a host without a Package-URL type, such as gitee.com or a self-hosted GitLab, that declares no package name) |
| `repo` | yes | repository URL from the catalog |
| `layer` | yes | `core` or the pack the term came from |
| `commit` | yes | commit hash that was read; with `file` and `line` this pins the evidence |

To link to the evidence on GitHub: `{repo}/blob/{commit}/{file}#L{line}`. On GitLab: `{repo}/-/blob/{commit}/{file}#L{line}`.

Code claims are deduplicated per (term, role): one row with a `count` and the best evidence: the first match in main code, else in examples, else in tests, taking a call over a line that defines or imports the function (`def read_csv(`, `use parquet::…`), which still counts. A claim with `where` other than `main` was found only in tests or examples. The site shows it but doesn't count it as a read/write direction, because a test that writes a fixture file says little about what the tool itself writes. Comments and docstrings are not scanned. Dependency claims are one per (term, dependency). README claims are one per term.

## `data/tools/<slug>.json`

All catalog projects in the category, including ones that couldn't be read. A JSON list of records; every field is always present except `read_on` and `warning`.

| field | meaning |
|---|---|
| `name`, `repo`, `category`, `sub_category`, `description`, `stars`, `last_commit` | from the catalog (`last_commit` is `""` when unknown) |
| `read` | whether the repository was cloned |
| `error` | why not, if `read` is false; `null` otherwise |
| `commit` | commit hash read; `null` if `read` is false |
| `read_on` | when `read` is true: the day `commit` was obtained from the repository (`YYYY-MM-DD`). It stays while the commit does: a run that reuses the cached clone at the recorded commit (including `run --reextract`) keeps it; a run that clones (`--refresh`, or no cached clone) sets that day. Absent in data mapped before December 2026, where the category's `read` in `data/snapshots.json` applies |
| `source_files` | number of source files scanned |
| `purl` | Package-URL; `null` when none could be made (see `tool` above) |
| `purl_basis` | `declared in pyproject.toml` (or setup.py, package.json, …), or `repository` for the fallback; may be `null` when `purl` is |
| `warning` | only when the repository was read but its clone may have fewer source files than the current sparse checkout list (an update of an older clone failed, or `run --reextract` didn't update it because that would download files); running again without `--reextract` retries |

Declared package names aren't checked against the registry, so `pkg:pypi/x` means "the manifest says x", not necessarily "x is on PyPI".

## `data/deps/<slug>.json`

Every dependency each tool declares, not only the ones that match a vocabulary term. Written by `python -m plugmap run` for the categories it maps, right after reading them, and by `python -m plugmap deps` on its own. Both work from the cached clones, without re-reading the repositories: a tool is recorded only if its clone is still at the commit in `data/tools/<slug>.json`, so the evidence is pinned to the same commit as its claims.

```json
{"category": "Energy Storage",
 "tools": [
  {"name": "PyBOP", "repo": "https://github.com/pybop-team/pybop", "commit": "87f1bd56…", "purl": "pkg:pypi/pybop",
   "declares": [{"registry": "pypi", "name": "pybop", "file": "pyproject.toml"}],
   "deps": [{"registry": "pypi", "name": "pybamm", "file": "pyproject.toml", "scope": "runtime"},
            {"registry": "pypi", "name": "pytest", "file": "pyproject.toml", "scope": "dev", "extra": "dev"}, …]}]}
```

One entry per tool that was read. Tool fields:

| field | always | meaning |
|---|---|---|
| `name`, `repo`, `commit`, `purl` | yes | as in `data/tools/<slug>.json` |
| `skipped` | when not recorded | why: no cached clone, or the clone is at another commit than the one recorded. Such a tool has no `declares` or `deps` |
| `declares` | when recorded | the package names the tool declares for itself, in every manifest that has one |
| `deps` | when recorded | every dependency in its top-level manifests, one row per (manifest, registry, name, section) |

`declares` rows: `registry`, `name` (as written), `file` (the manifest), and when present `uuid` (Julia `Project.toml`) and `private: true` (the manifest asks the registry never to publish it: npm `"private": true`, or the PyPI classifier `Private :: Do Not Upload`). This list is wider than the PURL: it also reads the `name` of a Julia `Project.toml`, and all manifests rather than the first. The `purl` stays as it was, because it identifies the tool in the claims.

`deps` rows: `registry`, `name` (as written in the manifest), `file`, `scope`, `extra` when the name is listed under a named extra, and `uuid` for Julia dependencies.

`scope` says which part of the manifest lists the name. It separates a dependency needed only to test or document a tool, just as the code reader separates a call found only in tests:

| scope | where |
|---|---|
| `runtime` | `[project] dependencies`, `install_requires`, Poetry `[tool.poetry.dependencies]`, Pipfile `[packages]`, package.json `dependencies`, composer `require`, Cargo `[dependencies]`, Julia `[deps]`, DESCRIPTION `Imports`/`Depends`, go.mod, a Gemfile `gem` outside a test/development group, Maven/Gradle dependencies not scoped to tests, `requirements.txt` and conda environment files |
| `optional` | an extra (`[project.optional-dependencies]`, `extras_require`, `[options.extras_require]`), Julia `[weakdeps]`, package.json `peerDependencies`/`optionalDependencies`, DESCRIPTION `Suggests`, Maven `<optional>true` |
| `dev` | an extra whose name contains one of the words test, tests, testing, doc, docs, documentation, dev, develop, development, lint, build, ci (split on `-`, `_`, `.`: `build_docs` is dev, `testkit` is not); `[build-system] requires`; `[dependency-groups]`; `dependencies` in any other pyproject table (tool environments such as `[tool.hatch.envs.*]`); Poetry dev and group tables; `tests_require`; Pipfile `[dev-packages]`; `devDependencies`, `require-dev`, Cargo `[dev-dependencies]`; Julia `[extras]`; Gemfile test/development groups; Maven `<scope>test</scope>`, Gradle `test*` configurations; requirements and environment files whose name contains one of those words (`requirements_dev.txt`, `environment_docs.yaml`) |

`extra` is the extra's name as written, also for a dev extra such as `test`. A name listed in several sections gets one row per section, so nothing is lost; `data/deplinks.json` takes the strongest. Julia `[extras]` rows are recorded here but, as before, aren't used for claims.

Registries, named as Package-URL types: `pypi` (requirements*.txt, pyproject.toml, setup.py, setup.cfg, Pipfile, and the `- pip:` list of a conda environment file), `conda` (the rest of environment*.yml), `npm` (package.json), `composer`, `gem` (Gemfile), `cargo`, `julia` (Project.toml), `golang` (go.mod), `cran` (DESCRIPTION), `maven` (pom.xml, build.gradle; the artifact id only).

## `data/deplinks.json`

Direct links: tool A declares tool B's package as a dependency. Computed by `python -m plugmap run` and `python -m plugmap deps` from all `data/deps/*.json`, so a link can cross categories, including into categories the run didn't re-map.

```json
{"links": [
  {"from": "https://github.com/assume-framework/assume", "from_purl": "pkg:pypi/assume-framework", "commit": "12aff48c…",
   "to": "https://github.com/PyPSA/PyPSA", "to_purl": "pkg:pypi/pypsa", "to_commit": "6c455945…",
   "declared_in": "pyproject.toml",
   "evidence": [{"registry": "conda", "name": "pypsa", "file": "environment_docs.yaml", "scope": "dev", "cross_registry": "conda→pypi"},
                {"registry": "pypi", "name": "pypsa", "file": "pyproject.toml", "scope": "optional", "extra": "network"}],
   "scope": "optional",
   "terms": ["pypsa"],
   "import": {"imported": "main", "names": ["pypsa"], "names_from": "source tree",
              "evidence": {"file": "assume/common/grid_utils.py", "line": 10, "text": "import pypsa"}}}]}
```

| field | always | meaning |
|---|---|---|
| `from`, `from_purl`, `commit` | yes | the dependent tool and the commit whose manifests were read |
| `to`, `to_purl`, `to_commit` | yes | the tool whose package it depends on |
| `declared_in` | yes | the manifest of `to` that declares the matched name |
| `evidence` | yes | one row per manifest entry: `registry`, `name` as written, `file` (in `from`, at `commit`), `scope`, `extra`. `uuid: true` when a Julia dependency's UUID equals the one `to` declares; `cross_registry: "conda→pypi"` when a conda package was matched to a PyPI name |
| `scope` | yes | the strongest scope among the evidence rows: `runtime`, then `optional`, then `dev`. A `dev` link is a dependency for tests, docs or tooling only, like a code call found only in tests |
| `cross_registry` | when every evidence row is | `conda→pypi`: the link rests only on conda packages matched to a PyPI name |
| `terms` | when any | vocabulary terms (not weak ones) the same dependency is evidence of. Such a dependency is already a `uses` claim, so don't count it twice |
| `shared_name` | when more than one | number of tools that declare the matched name; the link is made to each |
| `import` | yes | whether `from`'s own code imports `to`'s package, read from both clones at `commit` and `to_commit` (below) |

`import` fields:

| field | when | meaning |
|---|---|---|
| `imported` | always | `main`: an import statement in `from`'s main code; `examples_or_tests`: only in examples, docs, benchmarks or tests (the code reader's `where`); `no`: none found; `unknown`: not checked, see `reason` |
| `names` | unless `unknown` for want of a name | the import names of `to` that were looked for, e.g. `["pvlib"]`, `["oemof.solph"]`, `["PowerModels"]` |
| `names_from` | with `names` | what gave them: `source tree` (Python package folders, or a top-level module named after the distribution, in `to`'s root or `src/`), the manifest that lists them (`setup.py`, `setup.cfg`, `pyproject.toml` for a literal package list; `Project.toml`, `DESCRIPTION`, `package.json`, `Cargo.toml` for the package name), or `distribution name` (the declared name in lower case with `-` as `_`, used only when nothing else gives one) |
| `evidence` | `main`, `examples_or_tests` | the best import line, as the code reader picks evidence (main code first, then examples, then tests; the first in walk order): `file` (in `from`, at `commit`), `line`, `text` (≤180 chars) and, outside main code, `where` (`examples` or `tests`) |
| `reason` | `unknown` | why: a clone not cached or not at the recorded commit (`dependent: …` or `dependency: …`), a registry whose imports aren't read (Maven, Go, Composer, Gem), no import name found, or the dependent has its own package of the same name |

An import counts for a name when it names the package or something below it: Python `import x`, `import x.y`, `from x import …`, `from x.y import …` (relative imports are the tool's own); Julia `using`/`import`; R `library()`, `require()`, `requireNamespace()`, `pkg::f` and roxygen `@import`/`@importFrom` tags; JavaScript and TypeScript `import … from`, `import()`, `require()`, `export … from`, with the package name or a subpath; Rust `use` and `extern crate`. For a namespace portion the name is the portion: a dependent that imports only `oemof.network` doesn't import `oemof.solph`. Under a namespace that other mapped tools share, an import below a package's name must name one of its modules or a name in its `__init__.py`, so `from oemof import solph` doesn't count for the `oemof` meta-package. To link to the evidence on GitHub: `{from}/blob/{commit}/{file}#L{line}`.

Rules: a dependency matches a name declared in the same registry. The one exception: a conda package also matches a PyPI name when the two are equal after PEP 503 normalization (conda-forge mostly repackages PyPI releases under the same name). Such matches are flagged `cross_registry`. No tool declares a conda name, so otherwise conda dependencies would match nothing. Names are compared after normalizing per registry: PEP 503 for PyPI (case, `-`, `_` and `.` are equivalent), lower case for conda and composer, lower case with `_` as `-` for cargo, as written for the rest. A Julia dependency whose UUID differs from the declared one isn't linked. A tool never links to itself, and names marked `private` aren't matched.

To link to the evidence on GitHub: `{from}/blob/{commit}/{file}`.

Limits: a declared dependency isn't proof of use, which is what `import` is for; it records an import statement, not that the imported code runs (see [architecture.md](architecture.md) for what it misses). A tool that declares no publishable package name (218 of the 520 energy tools: `declares` is empty or all `private`) can't be depended on in this sense. Declared names aren't checked against the registry: if a tool declares a name that it never published and someone else owns, a dependency on that name links to the wrong tool. `shared_name` flags the case where two tools in the catalog declare the same name. Only top-level manifests are read: an environment file in a subfolder (such as `envs/environment.yaml`) isn't in the sparse checkout. A conda→pypi match assumes the conda-forge package of that name is the PyPI project's; that isn't checked either. Scopes come from section and extra names, so an extra called `all` or `full` counts as optional even when it bundles test tools.

## `data/changes/<date>.json`

What changed per tool in one re-map, named after the latest `read` date after it (`data/snapshots.json`). When the claims were extracted later than that, i.e. extracted again from the same commits with `run --reextract`, the name is `<read date>.extracted-<extraction date>.json`, so it doesn't replace the record of the re-map that read those commits. Written by `python -m plugmap changes BEFORE AFTER --write` (the monthly re-map workflow does this), from two copies of `data/`. `python -m plugmap changes --from-git REF` compares the current `data/` with `data/` at any git ref without writing anything, e.g. `--from-git main` or `--from-git HEAD~5`.

```json
{
 "before": {"snapshots": {"renewable-energy": {"extracted": "2026-10-11", "read": "2026-10-11", "read_from": "2026-10-11"}}},
 "after": {"snapshots": {"energy-storage": {"extracted": "2026-11-01", "extractor": "3f2a9c41d07e", "read": "2026-11-01", "read_from": "2026-11-01"},
                         "renewable-energy": {"extracted": "2026-11-01", "extractor": "3f2a9c41d07e", "read": "2026-11-01", "read_from": "2026-11-01"}}},
 "categories": {"compared": ["renewable-energy"], "added": ["energy-storage"], "removed": []},
 "summary": {"tools": {"newly_read": 1, "no_longer_read": 1, "added": 1, "removed": 1, "new_commit": 1},
             "claims": {"code": {"added": 2, "removed": 1, "moved": 1}, "code_other": {…}, "dependency": {…}, "readme": {…}},
             "links": {"added": 1, "removed": 1, "rescoped": 1}},
 "tools": [
  {"repo": "https://github.com/pvlib/pvlib-python", "name": "pvlib", "categories": ["renewable-energy"],
   "commit": ["aaaa…", "dddd…"], "added": {"code": [["parquet", "writes"]]}, "removed": {"code": [["hdf5", "writes"]]},
   "moved": 1, "links": {"rescoped": [{"to": "https://github.com/PyPSA/PyPSA", "scope": ["dev", "runtime"]}]}},
  {"repo": "https://github.com/PyPSA/PyPSA", "name": "PyPSA", "categories": ["renewable-energy"],
   "read": "no_longer_read", "error": "fatal: unable to access: timed out", "claims": 2}]}
```

Only categories mapped on both sides (`categories.compared`) are compared tool by tool; the others are listed under `categories.added` or `categories.removed`. Tools are matched by repository URL. A tool is listed only if something about it changed.

| field | always | meaning |
|---|---|---|
| `before`, `after` | yes | `snapshots`: `data/snapshots.json` on each side. Data from before December 2026 had one date per category; it is given as `read`, `read_from` and `extracted` alike |
| `categories` | yes | `compared`, `added` (mapped only after), `removed` (mapped only before): category slugs |
| `summary.tools` | yes | number of tools `newly_read`, `no_longer_read`, `added` to and `removed` from the catalog, and read at a `new_commit` |
| `summary.claims` | yes | per claim group, the number of (tool, term, role) keys `added`, `removed`, and `moved` (kept, but with another file, line or evidence line) |
| `summary.links` | yes | direct dependency links `added`, `removed`, `rescoped`; `null` when either side has no `data/deplinks.json` (not compared, rather than "all new") |
| `tools[].repo`, `name`, `categories` | yes | the tool, as in `data/tools/` |
| `tools[].read` | when it changed | `newly_read`, `no_longer_read`, `added` (new in the catalog), `removed` (gone from the catalog) |
| `tools[].error` | when `no_longer_read` | why, from `data/tools/`, cut to 200 characters |
| `tools[].claims` | when `read` is set | number of (group, term, role) keys on the side where the tool was read. Its claims aren't listed as added or removed: a failed clone isn't a tool that stopped writing everything |
| `tools[].commit` | when it changed | `[before, after]` |
| `tools[].added`, `removed` | when any | claim group → list of `[term, role]` |
| `tools[].moved` | when > 0 | number of claim keys whose evidence moved |
| `tools[].links` | when any | `added`, `removed`: `{to, scope}`; `rescoped`: `{to, scope: [before, after]}`. Links are listed under the dependent tool (`from`) |

Claim groups: `code` (`method: code`, `where: main`: the tool's own code), `code_other` (code calls found only in tests or examples), `dependency`, `readme`. Weak claims are left out, as on the site. Changes in `count` or `profile` alone aren't recorded. The file has one line per tool, so a diff shows which tools changed.

## `data/snapshots.json`

Per category: when its repositories were read, and when the claims were extracted from them. Written by `python -m plugmap run`, one line per category:

```json
{
 "energy-storage": {"extracted": "2026-12-20", "extractor": "3f2a9c41d07e", "read": "2026-10-11", "read_from": "2026-10-11"},
 "renewable-energy": {"extracted": "2026-10-11", "read": "2026-10-11", "read_from": "2026-10-11"}
}
```

| field | always | meaning |
|---|---|---|
| `read` | yes | the latest day on which one of the category's recorded commits was obtained from its repository: the latest `read_on` in `data/tools/<slug>.json`. The site shows it as the data snapshot. **Cite this date**, not the extraction date or the date the site files were generated |
| `read_from` | yes | the earliest such day. Equal to `read` after a run with `--refresh` (every repository cloned that day); earlier when a run without `--refresh` cloned only some repositories and reused the cache for the rest, so the data mixes commits obtained on different days |
| `extracted` | yes | when the claims were last made from those commits: the day of the last `run`. Never earlier than `read` |
| `extractor` | no | the first 12 hex digits of a SHA-256 over `vocab/` (without `proposals.yml`), `plugmap/extract/`, `plugmap/vocab.py`, `plugmap/pipeline.py` and `plugmap/purl.py` (`plugmap/snapshots.py`). Two extractions with the same value used the same vocabulary and rules; a different value means something in those files changed, not necessarily the claims. Absent for data extracted before it was recorded |

How `read` is set, per tool (`read_on`) and so per category: a repository cloned in a run (always with `--refresh`; otherwise only when it has no cached clone) was read that day. A cached clone at the commit already recorded for the tool keeps the date recorded for it, so extracting claims again at unchanged commits, with `run --reextract` or a plain `run`, keeps `read` and moves only `extracted`. A cached clone at a commit the category hasn't recorded (another category's run cloned the same repository) takes the date recorded there for that commit, or the day of the run if there is none.

Until December 2026 the file held one date per category (`{"<slug>": "YYYY-MM-DD"}`), stamped on every run. That date became all three dates of the energy categories; their cached clones were all made on that day, so it is also when the repositories were read. `python -m plugmap changes` and `plugmap.remap_summary` still read the older format, e.g. from an older git ref.

## `data/catalog_counts.json`

Number of catalog projects per category at the last catalog fetch. Used when the site is rebuilt offline.

## `datapackage.json` and `schema/`

`datapackage.json` is a [Data Package](https://datapackage.org/standard/data-package/) (v2, `$schema: https://datapackage.org/profiles/2.0/datapackage.json`) with one resource per file in `data/`: `name`, `path`, `format` (`json` or `jsonl`), `mediatype`, `encoding` and `schema`, plus the package licence (CC-BY-4.0, see `LICENSE-DATA.md`) and source (the OpenSustain.tech catalog). It is generated by `python -m plugmap datapackage` (and by `run` and `changes --write`); `validate` fails when it doesn't list exactly the files in `data/`.

These files aren't tables, so each resource's `schema` is a JSON Schema, as in the Data Package recipe for [JSON Data Resources](https://datapackage.org/recipes/json-data-resources/), not a Table Schema. Tools that expect every `schema` to be a Table Schema won't read them. For the `.jsonl` claim files the schema describes one line.

`python -m plugmap validate` checks the data with a small validator in `plugmap/schema.py` that implements only the JSON Schema keywords the schemas use and refuses any other, so Plug Map still needs nothing beyond PyYAML. The schemas are plain draft 2020-12 and work with any validator: in CI the tests check them against the draft 2020-12 meta-schema and check that the `jsonschema` package (`requirements-dev.txt`) agrees with `plugmap/schema.py` on the committed data and on a set of invalid examples.

## `data/accuracy.json`

Precision of claims and links on a fixed random sample, written by `python -m plugmap accuracy` from the verdict files in `tests/accuracy/`; CI checks the two are in sync. Top level: `sample` (`seed`, `drawn`, `data_snapshot`: the mapping dates the sample was drawn from, `plugmap_commit`), `checked`, `confirmed_by_person`, `agent_only`, `order` and `strata`. Per stratum: `kind` (`claim`, `link`, `deplink`), `population`, `sample_size`, `n_checked`, `n_correct`, `precision`, `wilson95` (95% Wilson interval), `verdicts` (count per verdict), `confirmed_by_person`, `agent_only`. Links add `fit` (count per fit value), `fit_rate` (share that `fits`, with its interval) and, for tool links, `fit_or_partly_rate` and `evidence_ok` (share whose cited lines themselves show the I/O); dependency links add `by_scope`. Rates are `{k, n, rate, wilson95}`. Verdicts with `confirmed_by: null` were made by an AI agent and await a person's review. See [accuracy.md](accuracy.md).

## `site/data/` (generated; don't edit)

Compact versions for the browser, made by `python -m plugmap site`, with the reviewed corrections in `config/corrections.yml` applied (above).

- `index.json`: `corrections` (the entries of `config/corrections.yml` that applied, as in that file, plus `u`: the repository of the tool they belong to, the dependent for an import; stale entries are left out), `snapshot` (`first`, `last`: the earliest `read_from` and the latest `read` in `data/snapshots.json`, i.e. when the repositories were read), `extracted` (`first`, `last`: the earliest and latest extraction dates), `built` (when this file was generated; not the data date), `repo` (Plug Map's own repository URL, from `repo:` in `config/categories.yml`, without a trailing slash; `null` when unset, and then the site hides everything that links to it, such as the correction issue forms in [corrections.md](corrections.md)), `catalog_total`, `cats` (`n` name, `slug`, `s` status, `pack`, `total`, `read` (number of tools read), `mapped` (the category's `read` date), `mapped_from` (its `read_from`, only when different), `extracted`), `vocab` (`id → {l label, k kind, layer, sem}`; `sem: 1` marks a domain format), `profiles`, `tiers` (link tier ids, strongest first; see `links.json`), `accuracy` (`true` when `accuracy.json` is there), `report` (`true` when `report.json` is there), `layers`, `methods` (claim counts), `proposed`.
- `<slug>.json`: `{category, tools: [...]}`, one entry per tool that was read. Keys are shortened versions of the fields above.
- `links.json`: every link between tools across the mapped categories, made by `plugmap/links.py` (below).
- `converters.json`: tools that read one format and write another, made by `plugmap/converters.py` (below).
- `accuracy.json`: a byte-for-byte copy of `data/accuracy.json` (above), for the About page. `data/accuracy.json` is the one source; the copy is removed when it is missing.
- `report.json`: the numbers of the report page, made by `plugmap/report.py` from `data/` with the corrections applied, and `links.json` ([report.md](report.md)): `snapshot` (read and extraction dates), `sample` (drawn, seed, verdicts checked and confirmed by a person), `direct` (runtime and optional dependency links by scope and import result, the tools at least `top_min` others depend on, every link not imported in main code, `corrected`: how many of the import results come from a reviewed correction, and the sample's import rate), `domain` (links per domain format with the sample's fit per format, and the sampled links that fit), `tiers` (links per tier, the terms behind each, the sampled fit rate and `whole` when the sample is nearly the whole tier; for `direct` the plain count imported in main code; `format_links_fit`, the plain pooled count of sampled format links that fit, and `format_links_estimate`, the share of all format links estimated by weighting each tier's sampled rate by its number of links, with the weights), `gaps` (`read_write`: specific terms the vocabulary has both read and write code patterns for, by tools that read and write them in main code, with pattern counts and `lopsided`; `one_way`: terms read or written in main code with patterns for one direction only; `protocols`: protocols and standards by whether a code pattern exists and where they were found). Rates are `{k, n, rate, wilson95}`; plain counts are `{k, n}`. Removed when `data/accuracy.json` is missing.

Tool keys:

| key | field | always | meaning |
|---|---|---|---|
| `n` | `name` | yes | project name |
| `u` | `repo` | yes | repository URL |
| `c` | `category` | yes | category |
| `sc` | `sub_category` | yes | sub-category |
| `st` | `stars` | yes | stars |
| `a` | `last_commit` | yes | last activity date |
| `d` | `description` | yes | description, cut to 220 chars |
| `k` | `commit` | yes | commit hash read |
| `p` | `purl` | yes | Package-URL |
| `pb` | `purl_basis` | yes | how the PURL was found; may be `null` |
| `cl` | | yes | claims for this tool (below); may be empty |

Claim keys (weak claims are left out):

| key | field | always | meaning |
|---|---|---|---|
| `i` | `term` | yes | vocabulary id |
| `r` | `role` | yes | `reads`, `writes`, `speaks`, `pulls` or `uses` |
| `m` | `method` | yes | `code`, `dependency` or `readme` |
| `e` | `evidence` | yes | evidence line, cut to 300 chars |
| `f` | `file` | code, readme | path within the repository |
| `l` | `line` | code | 1-based line number |
| `n` | `count` | when > 1 | number of matching lines; read as 1 when absent |
| `x` | `where` | when not `main` | `tests` or `examples`: a code call found only there |
| `pf` | `profile` | when present | profile entries, see above. `index.json` has `profiles`: id → label |
| `cr` | | when corrected | id of the entry in `config/corrections.yml` that changed this claim's role (`corrections` in `index.json`). Removed claims aren't in the file at all |

`n` is the name in a tool but the count in a claim. Evidence link: `{u}/blob/{k}/{f}#L{l}`.

### `links.json`

A link W → R means W is upstream of R, for one of two reasons:

- **R depends on W**: R's manifests list W's package as a dependency (`data/deplinks.json`) with scope `runtime` or `optional`. A `dev` dependency (tests, docs, tooling) doesn't count, as a code call found only in tests doesn't. The dependency is upstream: R builds on W.
- **W writes what R reads**: tool W writes a term in its own code and tool R reads the same term in its own code. Only claims with `method: code`, `where: main`, role `reads` or `writes`, a non-generic term and not `weak` count.

A tool is never linked to itself. There is one link per (writer, reader) pair, through every term they share that way. A pair with a dependency is `direct` and keeps those terms; a format link the other way round (R writes what W reads) is a separate pair and keeps its own tier.

```json
{"tools": ["github.com/WEC-Sim/WEC-Sim", "gitlab.windenergy.dtu.dk/pyconturb/pyconturb", …],
 "links": {"direct":    [[3, 169, [], [["pyproject.toml", "pvlib", "optional", "optional"]]], …,
                         [145, 147, [["netcdf", 12, 13]], [["environment.yaml", "pypsa", "runtime", null, "conda→pypi"]]], …],
           "domain":    […, [16, 90, [["netcdf", 14, 5], ["pypsa", 7, 6], ["vector_gis", 13, 8]]], …],
           "names":     [[131, 135, [["netcdf", 8, 9, ["era5:t2m"]]]], …],
           "container": [[0, 1, [["hdf5", 2, 3]]], …]}}
```

Here tool 131 (solarforecastarbiter-core) writes NetCDF, with the claim at position 8 in its `cl`, and tool 135 (feedinlib) reads it, claim 9; both files use the ERA5 variable `t2m`. Tool 169 (pvcaptest) declares tool 3's package (pvlib) under its extra called `optional`; tool 147 (whobs-server) lists `pypsa` in its conda environment, matched to PyPSA's PyPI name (tool 145), and also reads the NetCDF PyPSA writes. In the current file each direct link also ends with its import evidence, e.g. `["main", "src/captest/calcparams.py", 17]` or `["no"]` (left out of the example above). Positions change whenever the file is rebuilt.

| part | meaning |
|---|---|
| `tools` | tool keys: the repository URL without scheme and trailing slash (`u` in the category files, and the `#/tool/` route) |
| `links` | links grouped by tier id; every tier in `index.json` → `tiers` has a list, possibly empty |
| link | `[writer, reader, terms]`, and for `direct` `[writer, reader, terms, deps, import]`; writer and reader are positions in `tools`. For a direct link the writer is the dependency and the reader the dependent; `terms` is empty when they share no format that way |
| deps | the reader's manifest entries naming the writer's package, `runtime` and `optional` only: `[file, name as written, scope, extra, cross registry]`, trailing empty values left out (`extra` is `null` when only the last is set). `cross registry` is `"conda→pypi"` when a conda package was matched to a PyPI name. Evidence link: the reader's `{u}/blob/{k}/{file}` |
| import | whether the reader imports the writer's package (`import` in `data/deplinks.json`, after the corrections in `config/corrections.yml`): `[imported, file, line]` with the evidence line for `main` and `examples_or_tests`, `["no"]` or `["unknown"]` otherwise, and a fourth item, the correction's id, when a reviewed correction set the result. Evidence link: the reader's `{u}/blob/{k}/{file}#L{line}`. Left out in files built before it was recorded. It doesn't change the tier: a dependency that isn't imported is still a `direct` link, and the site says it isn't imported |
| term | `[term id, writer claim, reader claim, shared]`; the claims are positions in each tool's `cl` list, so the evidence of each side is `cl[i]` (file `f`, line `l`) |
| `shared` | profile entries found on both sides for this term, sorted; left out when there are none |

A link's tier is the strongest its terms support, strongest first:

| tier | when |
|---|---|
| `direct` | the reader declares the writer's package as a `runtime` or `optional` dependency |
| `domain` | some term is a domain format (`semantic: true` in the vocabulary, `sem` in `index.json`) |
| `names` | no domain format, but for some term the writer's and the reader's files share a profile entry (same CF standard name, ERA5 variable or CF conventions marker in their code). Shown as "Same variable names in code" |
| `container` | otherwise: only container formats are shared |

The order is the one the [accuracy sample](accuracy.md) supports. Dependencies are mostly imported in the dependent's main code (24 of 30 sampled). `domain` links fit at least partly in 19 of 30 (5 fully), `names` links in 8 of 20 (1 fully: shared ERA5 names mostly come from code that reads weather data, not from what the writer writes), and `container` links in 3 of 30 (none fully). So `names` ranks below `domain`, just above `container`. The first sample, before the extraction fixes, gave the same order. Until December 2026 it ranked second, after `direct`; the id stayed the same, so files from before still read correctly, only in the old order.

Tier ids are strings and their order lives in `index.json`, so a new, stronger tier can be added at the front without renumbering. The file holds which links exist and their tier; ranking within a tier (by rarer formats) is left to the reader of the file.

```python
import json
links = json.load(open("site/data/links.json"))
tools = links["tools"]
for w, r, terms in links["links"]["domain"]:
    print(tools[w], "→", tools[r], "via", ", ".join(t[0] for t in terms))
```

### `converters.json`

A conversion A → B by tool T means T reads A and writes B in its own code. The rules are the same as for a link: only claims with `method: code`, `where: main`, role `reads` or `writes`, a non-generic term and not `weak` count, and A is not B. Both calls are in the tool, but nothing shows they are one code path: the tool may read A for one feature and write B for another. So a conversion says the tool *could* turn A into B, and points at the two claims so anyone can check.

```json
{"tools": ["gitlab.opengeosys.org/ogs/ogs", "github.com/natlabrockies/inspire", …],
 "pairs": [["netcdf", "vector_gis", [[0, 0, 2], [1, 10, 4], …]], …,
           ["matpower", "pandapower", [[52, 18, 9], [63, 4, 6]]], …]}
```

Here tool 52 (ToOp) reads MATPOWER cases, with the claim at position 18 in its `cl`, and writes pandapower networks, claim 9.

| part | meaning |
|---|---|
| `tools` | tool keys, as in `links.json` (its own list: positions differ between the two files) |
| `pairs` | `[from term, to term, tools]`, most tools first, then by term ids |
| tool | `[tool, read claim, write claim]`; `tool` is a position in `tools`, the claims are positions in that tool's `cl` list, so the evidence is `cl[read claim]` and `cl[write claim]`. Tools are in site order |

## Using the data

```python
import json
claims = [json.loads(l) for l in open("data/claims/energy-systems.jsonl")]
writers = {c["repo"] for c in claims if c["term"] == "matpower" and c["role"] == "writes"}
readers = {c["repo"] for c in claims if c["term"] == "matpower" and c["role"] == "reads"}
print(len(writers), "tools write MATPOWER cases;", len(readers), "read them")
```
