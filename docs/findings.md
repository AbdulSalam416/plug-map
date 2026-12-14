# Findings: first three categories

Run of 11 October 2026: Renewable Energy, Energy Systems, Energy Storage. Core vocabulary (44 terms) plus the energy pack (57 terms). Code scanning covers Python, Julia, R, C, C++, Fortran, Java, MATLAB, Modelica, Rust, JavaScript and TypeScript.

The repositories were read on 11 October 2026 (the second run of that day, which added new languages, 26 terms accepted from the AI proposals, and file profiles). On 14 December 2026 the claims were extracted again from the same commits, with fixes for the errors the accuracy sample found ([trials/extraction-fixes.md](trials/extraction-fixes.md)): xarray opens of GRIB, GeoTIFF and Zarr no longer count as NetCDF, a project's own `to_file` method no longer counts as a GIS write, nor `to_mpc` without a file as a MATPOWER write, vendored code is skipped and experiments, evals and archives count as examples, names inside README links and a tool's own name no longer count, and profiles stay with the format whose call is nearest. The numbers in brackets are from the 11 October extraction.

**The [accuracy sample](#accuracy-sample) below describes the 11 October extraction.** It has not been re-drawn for the December one yet; several of the errors it found are gone (see the trial page).

## Coverage

| Category | Catalog | Read | Any claim | Shows a specific plug | Read/write direction known |
|---|---|---|---|---|---|
| Renewable Energy | 169 | 169 | 90% (91%) | 62% (63%) | 30% (30%) |
| Energy Systems | 311 | 302 | 92% (92%) | 68% (69%) | 37% (38%) |
| Energy Storage | 51 | 49 | 80% (80%) | 49% (51%) | 27% (27%) |
| **Total** | **531** | **520** | | 333 tools (338) | 174 tools (178) |

- 11 projects couldn't be read: moved, private, or not on a git host.
- About 3,300 claims in total (3,400): 61% from code, 22% from dependency files, 17% from READMEs.
- "Read/write direction known" counts only calls in a tool's own code. 214 of 2,032 code claims (11%) were found only in tests (123) or in examples, docs, experiments, evals and archived scripts (91). They are shown on tool pages but not counted as a direction.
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
- README claims have lower precision (44 of 50 in the [accuracy sample](#accuracy-sample), agent-checked). Ecosystem names need a usage word on the same line.
- One function used for both reading and writing must be split by its mode argument. HDFStore was fixed this way after it showed up on PyPSA's page. More cases like it probably exist; the evidence on each tool page makes them easy to spot.

## AI pilot

On 12 tools where the rules found nothing specific, an AI reading the README found plausible plugs in 9. 68% of its items were outside the vocabulary. READMEs stated a direction for only about a third of the items. Conclusion: use AI to discover vocabulary and rules to apply it. See [ai.md](ai.md).

## Accuracy sample

**These are AI-agent checks, pending confirmation by a person.** An AI agent read the code behind a fixed random sample of 280 items at the commits the data cites (cached clones, read as text) and wrote a verdict and a one-line reason for each. No person has confirmed any verdict yet. Method, verdict definitions and how to confirm: [accuracy.md](accuracy.md). Verdicts: `tests/accuracy/*.yml`. Numbers: `data/accuracy.json`. Seed 20261214, drawn 14 December 2026 from the 11 October 2026 data.

### Is the data right as stated?

| stratum | correct / checked | precision | 95% interval |
|---|---|---|---|
| Code claims, main code | 49 / 50 | 98% | 90–100% |
| Dependency claims | 48 / 50 | 96% | 86–99% |
| README claims | 44 / 50 | 88% | 76–94% |
| Code claims only in tests or examples | 20 / 20 real I/O | 100% | 84–100% |
| Links, tier `names` (all 20) | 18 / 20 | 90% | 70–97% |
| Links, tier `domain` | 29 / 30 | 97% | 83–99% |
| Links, tier `container` | 28 / 30 | 93% | 79–98% |
| Direct dependency links | 30 / 30 | 100% | 89–100% |

For a link, "correct" means both tools really do that I/O in their main code. The cited lines themselves were right less often: 15 of 20 `names` links, 28 of 30 `domain` and 28 of 30 `container` links; in the others a tool does the I/O, but elsewhere than the cited line.

The calls found only in tests or examples are real I/O (20 of 20), but none of them shows what the tool itself reads or writes (0 of 20; 19 are fixtures, docs builds or tutorial scripts, 1 unclear). That supports leaving them out of directions and links.

### Do linked tools fit?

| tier | fits | partly | format only | no |
|---|---|---|---|---|
| `names` (20) | 0 | 2 | 0 | 18 |
| `domain` (30) | 5 | 24 | 0 | 1 |
| `container` (30) | 0 | 1 | 2 | 27 |

| direct dependencies | imported in main code | only in tutorials/examples | never imported |
|---|---|---|---|
| runtime (16) | 15 | 0 | 1 |
| optional (10) | 9 | 0 | 1 |
| dev (4) | 0 | 2 | 2 |
| all (30) | 24 (80%, 63–90%) | 2 | 4 |

**Every direct link now says whether it's imported.** The import check (`import` in `data/deplinks.json`, see [architecture.md](architecture.md)) reads both clones at the recorded commits. It agrees with what all 30 sampled verdicts say about imports: the same 24 imported in main code, 1 only in examples (oemof-solph's tsam), 5 not imported. One of those 5, mosaik → pandapower, counts above as tutorial use, because the tutorials run pandapower through `mosaik_components.pandapower`; no file imports pandapower itself. Over all 152 runtime and optional links, 138 (91%) are imported in the dependent's main code: 126 of 134 runtime and 12 of 18 optional. 3 are imported only in benchmark scripts (PowerIO's `evals/` for pandapower, Egret and PyPSA, all in its `bench` extra), and 11 not at all; none is unknown. The 11 are mostly installs rather than uses: the `oemof` meta-package's three libraries, deflex's `dummy` extra, grid2op's `pypsa` for chronix2grid, and environment or requirements files that list a package the code never imports (MESMO → pvlib, PowerGenome → PUDL, technology-data → PyPSA, REISE.jl → PowerSimData, H2Integrate → ORBIT). One is a miss: ANDES imports pypowsybl through a lazy-import string, which no import statement shows. Of the 8 dev links, 1 is imported in main code, 3 only in examples or tests and 4 not at all. The site shows the difference on every direct link; the declared-but-unimported ones stay on the map, labelled as such.

What this says about the connectivity claim, as it stands:

- **Direct dependencies are real connections.** 24 of 30 dependent tools import the tool they depend on in their own code. Runtime and optional dependencies almost always are (24 of 26); dev dependencies weren't (0 of 4 in main code).
- **Domain links are mostly the right kind of data in the wrong place.** Nearly all `domain` links share a data model (29 of 30 fit at least partly), but only 5 of 30 lead into a general entry point: an importer or parser that takes such files from anyone (VeraGrid's PyPSA importer, `pandapower.from_json` in ToOp, PowerIO's and OMF's MATPOWER parsers). The other 24 lead into one step of the reader's own pipeline, which loads a network produced by its own earlier steps. Two PyPSA models share a format and conventions, but one's output isn't an input the other is built to take.
- **Container links say nothing about fit.** 27 of 30 `container` links pair files with unrelated contents; none fits.
- **The `names` tier doesn't do what it was meant to.** None of its 20 links fits. Shared ERA5 short names come from the files where a tool reads weather data, not from what it writes. See the first pattern below.

So the evidence supports "these tools share formats, and many depend on each other directly". It doesn't yet support "tools that share a format connect": among sampled format links (`names`, `domain`, `container`), 5 of 80 fit.

### Failure patterns

**Shared variable names don't mean shared files** (`names` tier). The three writers are Solar Forecast Arbiter, RESKit and EPM:
- Solar Forecast Arbiter writes NOAA GFS/NAM/HRRR forecasts converted by wgrib2, which calls 2 m temperature `t2m`, the same short name as ERA5 (`solarforecastarbiter/io/fetch/nwp.py:208`, written at `:562`).
- RESKit's NetCDF output is simulation results on (time, location) (`reskit/workflow_manager.py:1180`); its ERA5 names come from the code that reads weather inputs.
- EPM writes ERA5-Land monthly means with `t2m` converted to °C (`pre-analysis/pipelines/climate_pipeline.py:160`, `:724`).
- The readers mostly read their own downloads or files: OpenOA its own CDS cache, needing `si10`, `t2m` and `sp` (`openoa/utils/downloader.py:311`); atlite only its own cutouts (`atlite/cutout.py:174`); RESKit's geothermal reader only NASA POWER `TS` (`reskit/geothermal/preprocessing.py:97`).

**Profiles are pooled across files, so the cited line may not be where the name is.** DemandCast's NetCDF read claim cites `demandcast/retrievals/gridded_gdp_ppp.py:100`, which opens a GDP GeoTIFF; its `era5:t2m` profile comes from `retrievals/temperature.py:185`. The code reader takes the union of profile entries over every file with a read, but shows only the first evidence line.

**An xarray open isn't always NetCDF.**
- EPM's only `xr.open_dataset` calls use `engine="cfgrib"` on GRIB files (`climate_pipeline.py:113`, `:127`). EPM never reads NetCDF, so its two links as a NetCDF reader are wrong.
- DemandCast opens a `.tif` with `xarray.open_dataarray` (`gridded_gdp_ppp.py:100`).

**A project's own method named like a library call.**
- `segment.to_file` in flixopt is its own Results method, which saves NetCDF and JSON (`flixopt/results.py:2402`, defined at `:1196`). It was matched as GIS.
- `spectral_alb.to_file` in bifacial_radiance writes spectral data (`bifacial_radiance/spectral_utils.py:380`, defined at `:127`). It was also matched as GIS, which makes a `container` link wrong.

**An in-memory conversion counted as writing a file.** OMF's `to_mpc` call converts a pandapower net into OMF's own JSON (`omf/transmission.py:158`). OMF never writes MATPOWER: `transmission.write` relies on `_dictToString`, which returns an empty string (`:245`). That makes the OMF → PowerModels link wrong.

**Code outside the tool's package counted as main code.**
- An `experiments/` script (openmodelica-microgrid-gym `experiments/model_validation/…_4D.py:314`): the only HDF5 write, so its `container` link is wrong.
- Vendored third-party code (HYBRID `developer_tools/…/thirdParty/dymat/DyMat/Export/CSV.py:59`).
- A benchmark of another library in `evals/` (PowerIO `evals/performance/bench_julia.jl:77` calls ExaPowerIO).
- `scripts/archive/` (PyPSA-GB `scripts/archive/aggregate_generators.py:312`).

**README matches on links and setup files** (6 of 50 README claims are wrong):
- CI badge links (oeplatform `automated-testing.yaml`, GEOPHIRES-X `.pre-commit-config.yaml`).
- Conda environment files described as YAML (LAVA, REVUB).
- An organisation or project name inside a URL: "Sienna" from `Sienna-Platform` links in PowerSystems.jl's README, which is itself part of Sienna; "pypsa" from pypsa-usa's docs URL.

**Dependencies that are declared but unused.**
- biosteam declares `pyyaml` but never imports yaml.
- EIA's NEMS pins `pyogrio` in a full-environment `requirements.txt` with no use in its code.
- The `oemof` meta-package lists `windpowerlib` but has no code that uses it, and deflex lists `oemof` only in an extra called `dummy`.
