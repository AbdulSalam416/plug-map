# Findings: first three categories

Run of 11 October 2026: Renewable Energy, Energy Systems, Energy Storage. Core vocabulary (44 terms) plus the energy pack (57 terms). Code scanning covers Python, Julia, R, C, C++, Fortran, Java, MATLAB, Modelica, Rust, JavaScript and TypeScript.

The repositories were read on 11 October 2026 (the second run of that day, which added new languages, 26 terms accepted from the AI proposals, and file profiles). On 14 December 2026 the claims were extracted again from the same commits, with fixes for the errors the accuracy sample found ([trials/extraction-fixes.md](trials/extraction-fixes.md)): xarray opens of GRIB, GeoTIFF and Zarr no longer count as NetCDF, a project's own `to_file` method no longer counts as a GIS write, nor `to_mpc` without a file as a MATPOWER write, vendored code is skipped and experiments, evals and archives count as examples, names inside README links and a tool's own name no longer count, and profiles stay with the format whose call is nearest. The numbers in brackets are from the 11 October extraction.

The [accuracy sample](#accuracy-sample) below was re-drawn on the 14 December extraction; the first sample, on the 11 October extraction, is compared there.

The site's report page (`#/report`) draws these findings together with a chart each, from numbers computed by a script: see [report.md](report.md).

## Coverage

| Category | Catalog | Read | Any claim | Shows a specific plug | Read/write direction known |
|---|---|---|---|---|---|
| Renewable Energy | 169 | 169 | 90% (91%) | 62% (63%) | 30% (30%) |
| Energy Systems | 311 | 302 | 92% (92%) | 68% (69%) | 37% (38%) |
| Energy Storage | 51 | 49 | 80% (80%) | 49% (51%) | 27% (27%) |
| **Total** | **531** | **520** | | 333 tools (338) | 174 tools (178) |

- 11 projects couldn't be read: moved, private, or not on a git host.
- About 3,300 claims in total (3,400): 61% from code, 22% from dependency files, 17% from READMEs.
- "Read/write direction known" counts only calls in a tool's own code. 214 of 2,020 code claims (11%) were found only in tests (125) or in examples, docs, experiments, evals and archived scripts (89). (2,032, 123 and 91 before the `.to_json(` fix of the same day, [trials/extraction-fixes.md](trials/extraction-fixes.md#after-the-second-sample), which removed 12 JSON writes and changed no coverage or link figure on this page.) They are shown on tool pages but not counted as a direction.
- Links between tools (`site/data/links.json`): 7,099 (7,603): 152 `direct` (152), 21 `names` (20), 403 `domain` (434), 6,523 `container` (6,997).
- "Any claim" includes generic formats (CSV, JSON). "Specific plug" excludes them and is the more meaningful number.

## What stands out

**Code is where direction comes from.** In the Renewable Energy pilot, catalog descriptions alone mentioned a specific format or source for about 13% of tools; reading READMEs, dependencies and code raises that to about half. Only code calls say *which way* data flows, and a spot check found 30 of 30 sampled code claims were real I/O calls.

**The shared formats are general scientific ones.** The formats that bridge all three categories are Shapefile/GeoPackage, NetCDF, HDF5, Parquet/Arrow and GeoTIFF, plus ERA5 as a data source. Domain formats (PyPSA networks, MATPOWER cases, pandapower) connect tools *within* Energy Systems.

**Energy protocols are almost absent.** Only 29 of 520 tools (6%) touch any energy protocol or standard in the pack (30 in the 11 October extraction, 25 in the first run that day; the new ones include the Hoymiles and Bladed controller protocols). Scanning Java and C++ found OCPP (OpenEMS) and BACnet (SolarNetwork) for the first time, one tool each. Nine still never appear: OCPI, IEEE 2030.5, IEC 60870-5-104, DNP3, KNX, DLMS/COSEM, OpenPAYGO, STS and Haystack. That device protocols stay this rare even when the languages device software is written in are scanned supports the first explanation: the catalog's open-source energy tools mostly work at the modelling layer, not the device layer. Device tools may also be missing from the catalog.

**More languages added little in energy, as expected.** The new languages produced 44 code claims (C++ 18, Java 8, MATLAB 8, JavaScript and TypeScript 6, Rust 2), almost all in tools whose main language they are: OGS, ERF, OpenFAST, OpenEMS, PowSyBl, WEC-Sim, VILLASnode. A spot check of all 44 found real I/O calls, except one link to the ENTSO-E website in an "awesome" list. The energy categories are mostly Python. Fortran matters for the Earth-science categories next (70 of 774 tools).

**Profiles are thin so far.** Of 2,339 NetCDF writer/reader pairs (2,469), 21 share a variable name or convention in the files with the calls (20), all of them ERA5 names (e.g. RESKit and atlite share `t2m`, `d2m`, `fdir` and `ssrd`). None share a CF standard name, and no HDF5 or Zarr pairs share anything. Most tools set variable names away from the file that does the I/O, in configuration or other modules, which file-scoped matching can't see. So "same format" is still the main link between tools, and a missing profile match says nothing about whether two tools fit.

**Package identity is uneven.** 279 of 520 tools declare a package name (pyproject.toml 162, setup.py 78, package.json 16, DESCRIPTION 11, setup.cfg 10, go.mod 2). The other 241 can only be identified by their repository URL.

**Direct dependencies.** 152 links are direct dependencies: one tool's manifest lists another catalog tool's package as a dependency it needs to run (134) or for an optional feature (18). Another 8 are dependencies only for tests, docs or tooling, and aren't counted. They connect 99 dependent tools to 51 others, most often pvlib (34 tools build on it), PyPSA and pandapower (11 each), oemof-solph (8) and windpowerlib (7). Most of these pairs share no format in the code: only 11 also have a format link the same way (10 container, 1 domain; 12 in the 11 October extraction), and those moved into the new tier. Five rest on a conda package matched to the PyPI name. A declared dependency is the strongest sign two tools fit, but it says nothing about which data passes between them, and it only shows for tools that publish a package name.

## Known limits

- Jupyter notebooks are not read. General formats (CSV, JSON, Excel, YAML) are only scanned in Python, Julia and R. Languages other than these 12 (Go, C#, Ruby…) only get dependency and README claims.
- Profiles only see variable names in the code of the file with the read or write call.
- A claim says a code path exists, not that it's the main use.
- README claims are the weakest kind of evidence: 48 of 50 were right in the [accuracy sample](#accuracy-sample) (agent-checked), up from 44 of 50 before the README fixes, and 3 more were right only because the code backs them. Ecosystem names need a usage word on the same line.
- One function used for both reading and writing must be split by its mode argument. HDFStore was fixed this way after it showed up on PyPSA's page. More cases like it probably exist; the evidence on each tool page makes them easy to spot.

## AI pilot

On 12 tools where the rules found nothing specific, an AI reading the README found plausible plugs in 9. 68% of its items were outside the vocabulary. READMEs stated a direction for only about a third of the items. Conclusion: use AI to discover vocabulary and rules to apply it. See [ai.md](ai.md).

## Accuracy sample

**These are AI-agent checks, pending confirmation by a person.** AI agents read the code behind a fixed random sample of 280 items at the commits the data cites (cached clones, read as text) and wrote a verdict and a one-line reason for each. No person has confirmed any verdict yet. Method, verdict definitions and how to confirm: [accuracy.md](accuracy.md). Verdicts: `tests/accuracy/*.yml`. Numbers: `data/accuracy.json`.

Seed 20261214, drawn 14 December 2026 from the 14 December extraction (repositories read 11 October), and drawn again the same day after the `.to_json(` fix changed the code-claim population. Verdicts carry over wherever an item is identical (same commit, file, line and evidence): 104 came from the first sample, 136 from the first draw of 14 December, and the other 40 (36 code claims, 4 test or example claims) were judged after the second draw. Five agents judged in all, one per group of strata.

### Is the data right as stated?

| stratum | correct / checked | precision | 95% interval | first sample |
|---|---|---|---|---|
| Code claims, main code | 49 / 50 | 98% | 90–100% | 49 / 50 |
| Dependency claims | 48 / 50 | 96% | 86–99% | 48 / 50 (same items) |
| README claims | 48 / 50 | 96% | 86–99% | 44 / 50 |
| Code claims only in tests or examples | 19 / 20 real I/O | 95% | 76–99% | 20 / 20 |
| Links, tier `names` (20 of 21) | 20 / 20 | 100% | 84–100% | 18 / 20 |
| Links, tier `domain` | 30 / 30 | 100% | 89–100% | 29 / 30 |
| Links, tier `container` | 30 / 30 | 100% | 89–100% | 28 / 30 |
| Direct dependency links | 30 / 30 | 100% | 89–100% | 30 / 30 (same items) |

For a link, "correct" means both tools really do that I/O in their main code. The cited lines themselves were right in 20 of 20 `names` links, 28 of 30 `domain` and 28 of 30 `container` links (first sample: 15, 28, 28); in the others a tool does the I/O, but elsewhere than the cited line.

Every link in the sample was right as stated, and none of the error patterns the extraction fixes targeted came up again. That is what the fixes were for; with 20 to 50 items per stratum it shows the size of the remaining error, not that it is zero.

The calls found only in tests or examples are real I/O (19 of 20), but almost none shows what the tool itself reads or writes (1 of 20; 18 are fixtures, docs builds, tutorials or tests reading back the tool's own output, 1 unclear). That supports leaving them out of directions and links.

### Do linked tools fit?

| tier | fits | partly | format only | no | first sample |
|---|---|---|---|---|---|
| `direct` (30) | 24 imported in main code | 2 only in examples | | 4 never imported | same items |
| `domain` (30) | 5 | 14 | 0 | 11 | 5 / 24 / 0 / 1 |
| `names` (20) | 1 | 7 | 0 | 12 | 0 / 2 / 0 / 18 |
| `container` (30) | 0 | 3 | 4 | 23 | 0 / 1 / 2 / 27 |

| direct dependencies | imported in main code | only in tutorials/examples | never imported |
|---|---|---|---|
| runtime (16) | 15 | 0 | 1 |
| optional (10) | 9 | 0 | 1 |
| dev (4) | 0 | 2 | 2 |
| all (30) | 24 (80%, 63–90%) | 2 | 4 |

**Every direct link now says whether it's imported.** The import check (`import` in `data/deplinks.json`, see [architecture.md](architecture.md)) reads both clones at the recorded commits. In the sample its result was right for 30 of 30 links (`import_ok`): the same 24 imported in main code, 1 only in examples (oemof-solph's tsam), 5 not imported. One of those 5, mosaik → pandapower, counts above as tutorial use, because the tutorials run pandapower through `mosaik_components.pandapower`; no file imports pandapower itself. Over all 152 runtime and optional links, 138 (91%) are imported in the dependent's main code: 126 of 134 runtime and 12 of 18 optional. 3 are imported only in benchmark scripts (PowerIO's `evals/` for pandapower, Egret and PyPSA, all in its `bench` extra), and 11 not at all; none is unknown. The 11 are mostly installs rather than uses: the `oemof` meta-package's three libraries, deflex's `dummy` extra, grid2op's `pypsa` for chronix2grid, and environment or requirements files that list a package the code never imports (MESMO → pvlib, PowerGenome → PUDL, technology-data → PyPSA, REISE.jl → PowerSimData, H2Integrate → ORBIT). One is a miss: ANDES imports pypowsybl through a lazy-import string, which no import statement shows. These are the import check's own results; the site and the report apply a correction for ANDES (`config/corrections.yml`, [corrections.md](corrections.md#the-corrections-file)), so they count 139 imported in main code and 10 not at all. Of the 8 dev links, 1 is imported in main code, 3 only in examples or tests and 4 not at all. The site shows the difference on every direct link; the declared-but-unimported ones stay on the map, labelled as such.

**Two judges, two readings of "partly".** The `domain` fit figures moved (24 → 14 `partly`, 1 → 11 `no`) without the data under them changing much: the second sample's judge counted a reader that needs solved results, or looks up its own bus and line names, as `no` where the first had `partly`. Both readings are written out item by item. Which one holds is a question for the person who confirms the verdicts; the order of the tiers is the same under either.

What this says about the connectivity claim, as it stands:

- **Direct dependencies are real connections.** 24 of 30 dependent tools import the tool they depend on in their own code; runtime and optional dependencies almost always do (24 of 26), dev dependencies don't (0 of 4 in main code). The import check now shows this on every link, and it was right on all 30 sampled.
- **Domain formats connect where the reader is a general importer.** All 5 `fits` in the tier lead into an importer or converter that takes such files from anyone: MATPOWER into pandapower and pypownet, pandapower JSON into ToOp (twice), CGMES into PowSyBl. Most of the rest lead into one step of the reader's own pipeline, which loads a network its own earlier steps produced. Two PyPSA models share a format and conventions, but one's output isn't an input the other is built to take.
- **Shared variable names rarely mean shared files.** 1 of 20 `names` links fits, 7 partly. The fit, and most of the partial ones, come from RESKit saving a raw ERA5 download that the readers can also fetch themselves: a shared data source more than one tool feeding another. Elsewhere `t2m` names hourly ERA5, monthly means in °C and US weather forecasts alike.
- **Container links say nothing about fit.** 0 of 30 fit in this sample, 0 of 30 in the first. 23 pair files with unrelated contents, and most readers only open files of their own name and layout.

So the evidence supports: "these tools share formats; many depend on each other directly, and almost all of those use what they depend on; and domain formats connect tools where the reader is a general importer." It doesn't support "tools that share a format connect": among sampled format links (`names`, `domain`, `container`), 6 of 80 fit (first sample: 5 of 80).

### Failure patterns

**Fixed since the first sample** ([trials/extraction-fixes.md](trials/extraction-fixes.md)), none seen again: xarray opens of GRIB or GeoTIFF counted as NetCDF; a project's own `to_file` counted as a GIS write; an in-memory `to_mpc` counted as a MATPOWER write; `experiments/`, `evals/`, archives and vendored code counted as main code; README matches on badge links, URLs, the tool's own name and conda environment files; profile names attached to the wrong format; a `def` or import line cited instead of the call.

**Still found:**

- **A README line about another project** (new, 2 of 50 README claims). quartz-frontend's README lists related repositories with a description of each, and the description's formats (NetCDF, OSM) were credited to quartz-frontend. Both are now removed on the site by a correction (`config/corrections.yml`), as is GasModels.jl's MATGAS read counted as MATPOWER (below). Three more README claims were right only because the code backs them: a credits list of protocol repositories, a third-party library's own dependency, a brand the tool models without talking to it.
- **A project's own method named like a library call.** Found in the first draw of 14 December: PyBaMM's `Symbol.to_json` returns a dict and writes no file (`pybamm/expression_tree/symbol.py:1596`). Fixed since: `.to_json(` counts as a write only when given a target, and PyBaMM's claim now cites the `json.dump` ([trials/extraction-fixes.md](trials/extraction-fixes.md#after-the-second-sample)).
- **Any `np.savetxt` counts as CSV** (1 of 50 code claims in the current draw). hydropowerlib writes a fixed-width station file with the default space delimiter (`utils/hdmodel_plants.py:119`). An earlier verdict accepted CCBlade's space-delimited `np.savetxt` as CSV, so whether whitespace-delimited text counts as CSV is for the person confirming the verdicts to settle; the pattern could then check the delimiter.
- **Scripts outside the package counted as main code.** None changed a verdict, but the judges noted several: SAM `samples/…/SixParSolve.py`, prospect-server `ad-hoc/`, STEPS `python/stepspy_test_ieee39.py`, windfarmGA `experimental/download_ERA5_historic.R`, BlueSky `sample/electricity_data_pipeline`, GHEtool `Articles/` (as import evidence; the package imports the same dependency too).
- **The cited line isn't the I/O, though the tool does it elsewhere** (4 links): a `def` line in CIMpy and pandapower's `to_mpc`, a field in PowSyBl's CGMES exporter cited for its importer, cellpy's `dev/regenerate_goldens.py`, HydroChrono's verification script.
- **A domain term on another project's model.** eDisGo reads ding0 distribution grids, which use PyPSA's CSV layout, so it counts as a PyPSA reader; none of its three PyPSA links fits.
- **Readers that only read their own output.** The main reason a correct link doesn't fit, in every tier: own caches and HDF5 stores, files at fixed paths, downloads from fixed URLs, pipeline steps expecting their own earlier steps.
- **Tests that read back the tool's own output** (4 of 20 test or example claims). The call is real I/O, but it shows the opposite of what the tool does (a test reading the NetCDF MUSE just wrote). These don't count on the site; if test evidence were ever counted, the direction would come out reversed. In one test, GasModels.jl's MATGAS (a gas-network format in MATPOWER syntax) was matched as MATPOWER.
- **Dependencies declared but unused.** Now shown per link by the import check (above). Not yet checked for dependency *claims* (a dependency standing for a term): biosteam declares `pyyaml` but never imports yaml; NEMS pins `pyogrio` with no use in its code.
