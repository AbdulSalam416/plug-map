# Accuracy

How often are Plug Map's claims and links right, and how often does a link mean the two tools really fit together? This page describes a fixed, reproducible sample, checked by reading the code at the commits the data cites. The numbers are in `data/accuracy.json`, and the results of the current sample are in [findings.md](findings.md#accuracy-sample).

**Status:** every verdict in the current sample was made by an AI agent reading the cached clones. None has been confirmed by a person yet (`confirmed_by: null`). Treat the numbers as a first measurement, pending that review.

## What is measured

Two separate questions:

1. **Is the data right as stated?** A claim says tool X reads/writes/uses term Y, citing a file and line. A link says W writes what R reads. Precision is the share of sampled items where that statement holds.
2. **Do linked tools fit?** A link can be right as stated (both tools really do write and read NetCDF) and still say little: the files may hold entirely different things. For links, a second verdict, `fit`, asks whether the writer's output would plausibly be meaningful input for the reader. This is the number behind the connectivity claim.

## Strata

The sample is drawn by `tests/accuracy/draw.py`, one file per stratum:

| stratum (file) | population | sample | what |
|---|---|---|---|
| `claims-code` | code claims, `where: main`, not weak | 50 | calls in the tool's own code |
| `claims-dependency` | dependency claims, not weak | 50 | a declared dependency standing for a term |
| `claims-readme` | README claims | 50 | a README line naming a term |
| `claims-code-nonmain` | code claims found only in tests or examples | 20 | why these don't count on the site |
| `links-names` | links in tier `names` | 20, nearly the whole tier (`population` in `data/accuracy.json`) | shared format and a shared variable name |
| `links-domain` | links in tier `domain` | 30 | a shared domain format (PyPSA, MATPOWER…) |
| `links-container` | links in tier `container` | 30 | only container formats shared |
| `links-deps` | `data/deplinks.json` | 30 | direct dependencies: 16 runtime, 10 optional, 4 dev |

Each stratum also has a **reserve**: the next items in the same random order. Strata are small, so intervals are wide; they are there to show the size of the error, not to rank tools.

## Drawing the sample

```
PLUGMAP_CACHE=/path/to/cache python tests/accuracy/draw.py           # first draw
PLUGMAP_CACHE=/path/to/cache python tests/accuracy/draw.py --check   # same seed, same data → same items?
PLUGMAP_CACHE=/path/to/cache python tests/accuracy/draw.py --force   # redraw (drops every verdict)
```

- **Seeded.** Each stratum's population is sorted by item id (a hash of the item's pointers) and shuffled with `random.Random(f"{SEED}/{stratum}")`; dependency links are shuffled per scope. The seed is `SEED` in `draw.py`, and it's written into every file.
- **Pinned to a data snapshot.** Every file records the draw date, the mapping dates (`data/snapshots.json`), the Plug Map commit, and the sha256 of every input file (`data/claims`, `data/tools`, `data/deps`, `data/deplinks.json`, `site/data/*.json` except `index.json`, which carries a build time). With the same inputs and seed, the draw is the same.
- **Pinned to the code that was read.** Items keep full pointers: repository, commit, file, line, term, role, the evidence text and a link to the line. They don't depend on claim positions in `site/data`, which change when the site data is rebuilt.
- **Skips.** An item is skipped, and the next one taken, when its clone is missing from the cache, the clone's HEAD (read from `.git` as text, as `harvest.read_head` does) isn't the recorded commit, or the cited file isn't in the clone. Skips are listed under `skipped` with the reason. In the current draw nothing was skipped.
- **Read only.** The script and the checking read the cached clones as text. Nothing is fetched, checked out or run from them.

If an item turns out to be uncheckable while checking (say, the file can't be read), move it from `items` to `skipped` with a reason and move the first reserve item of the same stratum (and, for `links-deps`, the same scope) into `items`. `--check` accepts that: it expects the draw minus the skipped items, refilled from the reserve in order.

## Verdict files

`tests/accuracy/<stratum>.yml`, one per stratum:

```yaml
stratum: links-domain
kind: link              # claim | link | deplink
label: …
seed: 20261214
drawn: '2026-12-14'
snapshot: {data: {...}, plugmap_commit: …, sha256: {...}}
population: 403
size: 30
items:
- id: l-a0b48c1e5a
  tier: domain
  writer: {name: PowerModels.jl, repo: …, commit: …}
  reader: {name: PowerIO, repo: …, commit: …}
  terms:                 # every term of the link; basis: true for the ones that give its tier
  - term: matpower
    basis: true
    writer: {file: src/io/common.jl, line: 82, role: writes, evidence: …, url: …}
    reader: {file: evals/performance/bench_julia.jl, line: 77, role: reads, evidence: …, url: …}
  stated: correct
  fit: fits
  evidence_ok: false
  reason: …              # one line: what the code at both ends shows
  checked_by: agent
  confirmed_by: null     # a person's name or handle once they have re-read it
reserve: [...]
skipped: [...]
```

Claim items have `repo`, `commit`, `method`, `term`, `role`, `file`, `line`, `evidence`, `url`, and for code claims `where` and `count`. Dependency claims carry no file in the claims data; the draw adds the manifest (`file`), the first line in it that names the dependency (`line`, a pointer for the person checking) and every manifest that lists it (`manifests`). Dependency-link items have `scope`, `from`, `to` and `evidence` (each manifest row, with a `line` pointer).

YAML note: in these files `no` and `yes` are read as text, not as booleans, so `fit: no` can be written without quotes.

### Claim verdicts (`verdict`)

| value | when |
|---|---|
| `correct` | the evidence really is a read, write or use of that term in that role. For a dependency claim: the dependency is declared as cited, it stands for the term, and the tool's code uses it (an import, or a call that needs it, such as `pd.read_excel` for openpyxl). For a README claim: the line says the tool uses that format, source or ecosystem |
| `wrong_term` | real I/O, but of a different format or ecosystem (e.g. a project's own `to_file` method matched as GIS) |
| `wrong_role` | the term is right, the direction isn't |
| `not_io` | no I/O: a string, a URL, a badge link, a conda environment file, or a dependency that is declared but never used in the scanned sources |
| `unclear` | can't be decided from the code at the commit |

Precision counts `unclear` as not correct, so it is a lower bound with respect to unclear items; the verdict counts are in `data/accuracy.json` for anyone who wants to redo the sum.

`claims-code-nonmain` items have one more field, `about_tool`: does the call show what the tool itself reads or writes (`yes`), or is it a fixture, a docs build or a user's script (`no`), or `unclear`?

### Link verdicts (`stated`, `fit`, `evidence_ok`)

**`stated`**, `correct` / `wrong` / `unclear`: do both tools really do this I/O in their main code, in this direction, for this term? It's judged per tool: if the cited line is wrong but the tool does the same I/O in another main-code line, `stated` is `correct` and `evidence_ok` is `false`. `evidence_ok` (`true`/`false`) says whether the two cited lines themselves show the I/O.

**`fit`**: reading both ends at the pinned commits, would the writer's output plausibly be meaningful input for the reader?

| value | when |
|---|---|
| `fits` | same kind of data and compatible structure, and the reader takes such files as general input (an importer, a converter, a library reader): e.g. a MATPOWER case into a MATPOWER parser, a pandapower JSON into `pandapower.from_json`, a PyPSA network into VeraGrid's PyPSA importer |
| `partly` | same kind of data, but the reader would need adapting: it reads files from its own pipeline (a Snakemake step that loads the previous step's network, with its own buses, carriers and wildcards), a different serialization of the same model, a different resolution, or only part of what the reader needs |
| `format_only` | same container, and one end is generic (a file-format library, a save helper), so nothing in the code shows what the contents would be |
| `no` | reading both ends shows the contents don't line up: different kind of data, or the reader requires variables, columns or structure the writer never produces |
| `unknown` | can't be told from the code |

Fit is judged on what each tool reads and writes for that term in its main code, starting from the cited lines. It's about plausibility, not a test run: nothing was executed.

### Direct dependency verdicts (`links-deps`)

**`stated`**: is the dependency declared as cited (manifest, section, scope), and does the matched name refer to the target tool's package? **`fit`**: does the dependent actually import or use the dependency? Searched in the dependent's sources in the clone:

| value | when |
|---|---|
| `fits` | imported in main code (also when imported lazily, inside a function, for an optional feature) |
| `partly` | only in examples, tutorials or tests |
| `no` | declared but not imported anywhere in the scanned sources |
| `unknown` | can't be told |

Jupyter notebooks aren't in the sparse clones, so a dependency used only in notebooks shows up as `no`; the reason says so where that's likely.

**`import_ok`** (`true`/`false`): each link in `data/deplinks.json` carries an `import` result computed by `plugmap/imports.py` (`main`, `examples_or_tests`, `no` or `unknown`, with the first main-code import as evidence), and the site shows it. `import_ok` says whether that result is what the dependent's code shows, and whether the evidence line really imports the dependency's package. Its rate is `import_ok` in the stratum's figures. `fit` is the person's or agent's own reading; `import_ok` checks the program's.

## Confirming a verdict (for a person)

1. Open the verdict file and pick items. The `url` fields link to the exact lines at the pinned commit.
2. Read the code at both ends (for links) or the cited line and its surroundings (for claims). For `fit`, look at what the writer puts in the file and what the reader requires from it.
3. If you agree, set `confirmed_by` to your name or handle. If you don't, change the verdict, rewrite `reason`, and set `confirmed_by`; keep `checked_by: agent` so it's visible that you overrode it.
4. Run `python -m plugmap accuracy` and commit the verdict file together with `data/accuracy.json`. CI fails if `data/accuracy.json` doesn't match the verdict files.

`data/accuracy.json` reports `confirmed_by_person` and `agent_only` per stratum and overall, so a reader can see how much of each number a person has checked.

## A new data release

When the data is re-mapped, the old sample still describes the old snapshot (its files record which one). To measure the new release:

1. Make sure the cache holds the clones at the new recorded commits.
2. Optionally change `SEED` in `tests/accuracy/draw.py` (a new seed avoids re-checking the same items by habit; the old seed keeps continuity where items still exist).
3. Run `draw.py --force`, check every item, run `python -m plugmap accuracy`, and commit the verdict files with `data/accuracy.json`. Git history keeps the earlier sample and its verdicts.

**Carried verdicts.** An item of the new draw that is identical to an item of the previous sample (same id, and every pointer and evidence field equal: repository, commit, file, line, term, role, evidence text) is the same question about the same code, so its verdict may be copied rather than judged again. A copied verdict keeps its `checked_by` and `confirmed_by` and gets `carried_from`, naming the commit of the earlier verdict files. Fields the earlier sample didn't have (such as `import_ok`) are judged fresh. Anything that differs, even only the evidence line, is judged again.

The draw of 14 December 2026, on the re-extraction of that day (same repository commits as 11 October, extraction fixes in [trials/extraction-fixes.md](trials/extraction-fixes.md)), carried 104 of 280 verdicts this way: every dependency claim and direct dependency link (those populations didn't change), and a few code, README and link items whose evidence was unchanged. After the `.to_json(` fix later that day removed 12 code claims, the code strata's seeded order changed; the redraw carried 240 of 280 verdicts and 40 items were judged anew. Removing a few items reshuffles a whole stratum because each is shuffled as one list; ordering items by a seeded hash of their id instead would keep the rest in place, at the cost of one full redraw when the method changes.

## Limits

- Samples are small: 20–50 per stratum. The intervals (95% Wilson) are wide, and they assume independent items. Links are not independent: many links share a writer or a reader (the sampled `names` links come from three writers), so the real uncertainty is larger than the interval suggests.
- `links-names` covers nearly the whole tier (compare its `n_checked` and `population` in `data/accuracy.json`), so its numbers describe this release almost exactly; the interval only matters if you generalise to future releases.
- Most `domain` links are PyPSA networks (the count per format is `domain.by_term` in `site/data/report.json`); the sample reflects that.
- Fit is a judgement from reading code, not a test that runs one tool on the other's output.
- One checker (an AI agent) so far. A person's review may move individual verdicts, especially the `partly`/`no` boundary.
