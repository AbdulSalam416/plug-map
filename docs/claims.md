# Data formats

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
| `where` | code | where the evidence was found: `main` (the tool's own code), `examples` (examples, docs, notebooks, tutorials, demos, benchmarks, gallery) or `tests`. It is `main` whenever any match is in main code. |
| `profile` | code reads/writes of NetCDF, Zarr or HDF5 in main code, when found | sorted list of what's inside the file, from `vocab/profiles.yml`: `cf:<CF standard name>`, `era5:<ERA5 short name>`, or `cf_conventions`. Taken from string literals in the code of the files with the call. At most 100 entries |
| `tool` | yes | Package-URL of the tool |
| `repo` | yes | repository URL from the catalog |
| `layer` | yes | `core` or the pack the term came from |
| `commit` | yes | commit hash that was read; with `file` and `line` this pins the evidence |

To link to the evidence on GitHub: `{repo}/blob/{commit}/{file}#L{line}`. On GitLab: `{repo}/-/blob/{commit}/{file}#L{line}`.

Code claims are deduplicated per (term, role): one row with a `count` and the best evidence: the first match in main code, else in examples, else in tests. A claim with `where` other than `main` was found only in tests or examples. The site shows it but doesn't count it as a read/write direction, because a test that writes a fixture file says little about what the tool itself writes. Comments and docstrings are not scanned. Dependency claims are one per (term, dependency). README claims are one per term.

## `data/tools/<slug>.json`

All catalog projects in the category, including ones that couldn't be read.

| field | meaning |
|---|---|
| `name`, `repo`, `category`, `sub_category`, `description`, `stars`, `last_commit` | from the catalog |
| `read` | whether the repository was cloned |
| `error` | why not, if `read` is false |
| `commit` | commit hash read |
| `source_files` | number of .py/.jl/.R files scanned |
| `purl` | Package-URL |
| `purl_basis` | `declared in pyproject.toml` (or setup.py, package.json, …), or `repository` for the fallback |

Declared package names aren't checked against the registry, so `pkg:pypi/x` means "the manifest says x", not necessarily "x is on PyPI".

## `data/snapshots.json`

The date each category was last mapped, i.e. when its repositories were read: `{"<slug>": "YYYY-MM-DD"}`. Written by `python -m plugmap run`. The site shows it as the data snapshot. Cite this date, not the date the site files were generated.

## `data/catalog_counts.json`

Number of catalog projects per category at the last catalog fetch. Used when the site is rebuilt offline.

## `site/data/` (generated; don't edit)

Compact versions for the browser, made by `python -m plugmap site`.

- `index.json`: `snapshot` (`first`, `last`: the earliest and latest mapping dates), `built` (when this file was generated; not the data date), `repo` (Plug Map's own repository URL, from `repo:` in `config/categories.yml`, without a trailing slash; `null` when unset, and then the site hides everything that links to it, such as the correction issue forms in [corrections.md](corrections.md)), `catalog_total`, `cats` (`n` name, `slug`, `s` status, `pack`, `total`, `read`, `mapped`), `vocab` (`id → {l label, k kind, layer, sem}`; `sem: 1` marks a domain format), `profiles`, `tiers` (link tier ids, strongest first; see `links.json`), `layers`, `methods` (claim counts), `proposed`.
- `<slug>.json`: `{category, tools: [...]}`, one entry per tool that was read. Keys are shortened versions of the fields above.
- `links.json`: every link between tools across the mapped categories, made by `plugmap/links.py` (below).
- `converters.json`: tools that read one format and write another, made by `plugmap/converters.py` (below).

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

`n` is the name in a tool but the count in a claim. Evidence link: `{u}/blob/{k}/{f}#L{l}`.

### `links.json`

A link W → R means tool W writes a term in its own code and tool R reads the same term in its own code. Only claims with `method: code`, `where: main`, role `reads` or `writes`, a non-generic term and not `weak` count; a tool is never linked to itself. There is one link per (writer, reader) pair, through every term they share that way.

```json
{"tools": ["github.com/WEC-Sim/WEC-Sim", "gitlab.windenergy.dtu.dk/pyconturb/pyconturb", …],
 "links": {"names":     [[125, 129, [["netcdf", 8, 9, ["era5:t2m"]]]], …],
           "domain":    […, [16, 90, [["netcdf", 14, 5], ["pypsa", 7, 6], ["vector_gis", 13, 8]]], …],
           "container": [[0, 1, [["hdf5", 2, 3]]], …]}}
```

Here tool 125 (solarforecastarbiter-core) writes NetCDF, with the claim at position 8 in its `cl`, and tool 129 (feedinlib) reads it, claim 9; both files use the ERA5 variable `t2m`.

| part | meaning |
|---|---|
| `tools` | tool keys: the repository URL without scheme and trailing slash (`u` in the category files, and the `#/tool/` route) |
| `links` | links grouped by tier id; every tier in `index.json` → `tiers` has a list, possibly empty |
| link | `[writer, reader, terms]`; writer and reader are positions in `tools` |
| term | `[term id, writer claim, reader claim, shared]`; the claims are positions in each tool's `cl` list, so the evidence of each side is `cl[i]` (file `f`, line `l`) |
| `shared` | profile entries found on both sides for this term, sorted; left out when there are none |

A link's tier is the strongest its terms support, strongest first:

| tier | when |
|---|---|
| `names` | for some term, the writer's and the reader's files share a profile entry (same CF standard name, ERA5 variable or CF conventions marker) |
| `domain` | some term is a domain format (`semantic: true` in the vocabulary, `sem` in `index.json`) |
| `container` | otherwise: only container formats are shared |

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
