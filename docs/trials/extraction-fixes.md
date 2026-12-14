# Extraction fixes and re-extraction (December 2026)

Fixes for the extraction errors found by the agent-checked accuracy sample ([findings.md](../findings.md#accuracy-sample), `tests/accuracy/*.yml`) and earlier review, then a re-extraction of the three energy categories from the same commits (`python -m plugmap run --all --reextract`, repositories still read on 11 October 2026, claims extracted on 14 December 2026).

**The checks on this page were made by an AI agent (Claude) reading the cached clones as text, not by a person.**

**Short answer.** The map has 52 fewer claims (3,379 → 3,327): 11 code claims are gone, 11 moved from main code to examples, 5 code claims are new, and 45 README claims are gone. Links between tools fell from 7,603 to 7,099, almost all `container` links that rested on a wrong claim. Every removed code claim was checked and every one was wrong; the new ones are right. The README fix also drops 11 README claims where the tool really does use the term but the README says so only through a link; two tools (openTEPES, optihood) lose their only specific plug that way. And moving `evals/` out of main code removes PowerIO's MATPOWER and PyPSA reads, although PowerIO does read both in its Rust code, which the vocabulary doesn't recognise: 16 `domain` links into PowerIO go (5 more drop to `container`), including PowerModels.jl → PowerIO, one of the five sampled links that fit.

## Method

- Baseline: commit `368301b` (data extracted on 11 October). Re-extracting at `368301b` with the code unchanged gave exactly the committed claims, so every difference below comes from the fixes.
- Each fix was committed on its own, and after each one the claims were extracted again from the cached clones into a scratch file (same code path as `run`, nothing written to `data/`). The counts per fix are the differences between consecutive extractions, so they add up to the total.
- For each fix, every removed and added claim was checked by reading the code (or README line) at the pinned commit, including all 45 README claims, and so was every claim whose `where` or profile changed. Claims whose evidence only moved were checked for fixes 6 and 7 (all) and spot-checked for fixes 4 and 5.
- The final `run --all --reextract` produced the same claims as the last scratch extraction. Catalog counts are the committed ones (`data/catalog_counts.json`); `run --reextract` fetches nothing.

## The fixes

| # | fix | where | claims removed | added | changed |
|---|---|---|---|---|---|
| 4 | vendored folders skipped in any spelling; experiments, evals, benches, archives classed as examples | `plugmap/extract/code.py` | 2 | 0 | 11 moved from main code to examples; 14 evidence lines moved to another main file |
| 1 | conditions on code patterns (`if_args`, `unless_args`, `if_file`); xarray opens of GRIB, GeoTIFF and Zarr aren't NetCDF | `code.py`, `vocab.py`, `vocab/core.yml` | 3 | 3 | 4 |
| 2 | `.to_file(` counts as a GIS write only in files that deal with GIS data | `vocab/core.yml` | 5 | 0 | 0 |
| 3 | `to_mpc(` counts as a MATPOWER write only when given a file | `vocab/packs/energy.yml` | 1 | 0 | 0 |
| 5 | README: link targets, the tool's own name and install/environment lines don't count | `plugmap/extract/readme.py`, `pipeline.py`, `vocab/` | 45 | 0 | 161 evidence lines (URL text removed) |
| 6 | profiles: names go to the format of the nearest call; evidence is a call in the file with the most names; Julia `Dataset(` | `code.py`, `vocab/core.yml` | 0 | 1 | 16 |
| 7 | evidence: a call rather than a definition or import line | `code.py` | 0 | 0 | 17 |

No Python file names a format or library: the new knowledge (which xarray engines and extensions aren't NetCDF, which files deal with GIS data, when `to_mpc` writes a file, which README lines are about installing) is in the vocabulary. Each fix has a unit test with a small fixture (`tests/test_extract.py`).

### 4. Vendored code, experiments, evals and archives

`thirdParty/`, `Third-Party/`, `3rdparty/`, `vendored/`, `vendors/` are now skipped like `third_party/` (names compared in lower case without `-` and `_`). One exception, found in the check: in Java a folder is a package name, and OpenEMS's own ENTSO-E client lives in a package called `thirdparty`, so a folder with Java sources is kept. Folders named `experiment(s)`, `eval(s)`, `bench(es)`, `archive(s)` or `archived` are classed as examples. `experimental`, `evaluation`, `legacy` and `deprecated` were left as main code: they are often modules of the package itself (experimental features, evaluation metrics), and they weren't among the errors found.

| claim | file | verdict |
|---|---|---|
| removed: HYBRID writes CSV, writes HDF5 | `developer_tools/…/thirdParty/dymat/DyMat/Export/` | right to remove: a vendored copy of DyMat |
| to examples: openmodelica-microgrid-gym writes HDF5, CSV | `experiments/model_validation/` | right: validation scripts (the HDF5 write was the cause of a wrong `container` link) |
| to examples: PowerIO reads MATPOWER, PyPSA, JSON; writes JSON, CSV | `evals/performance/bench_julia.jl`, `evals/validation/` | right as stated (benchmarks of other libraries), but see below |
| to examples: PyPSA-GB writes Excel | `scripts/archive/export_network_to_excel.py` | right |
| to examples: Quartz Solar Forecast reads NetCDF, reads and writes Zarr | `quartz_solar_forecast/eval/` | debatable: an evaluation module inside the package, not the forecasting path |

**Genuine loss.** PowerIO converts MATPOWER, PyPSA and many other grid formats in its own Rust code (`powerio-tx/src/format/matpower/mod.rs`, `pypsa.rs`), but no vocabulary pattern matches those Rust functions, so its only matched reads were in `evals/`. With them out of main code, 16 `domain` links into PowerIO are gone (14 PyPSA writers, PowerModels.jl and SmartGridToolbox for MATPOWER), 5 more drop to `container` because they also share Parquet (ToOp and four PyPSA models), and the pandapower → PowerIO `direct` link loses its MATPOWER term. The accuracy sample judged PowerModels.jl → PowerIO correct and a fit. A Rust pattern for PowerIO's own function names would be a tool-specific rule, so it wasn't added.

PyPSA-GB's PyPSA write now cites `scripts/demand/add_demand_flexibility.py:729` instead of `scripts/archive/aggregate_generators.py:312`.

### 1. Conditions on code patterns; xarray opens that aren't NetCDF

A code pattern can now carry `if_args`, `unless_args` (regexes over the call's argument list, followed over up to 30 lines, with a bare-name first argument resolved to its last assignment above) and `if_file` (a regex over the file's code). See [vocabulary.md](../vocabulary.md#writing-good-patterns). The xarray NetCDF read skips `engine="cfgrib"`, `"rasterio"`, `"zarr"`, `"pynio"` and `.tif`/`.grib`/`.zarr` paths; the same calls count as GeoTIFF or Zarr reads when the engine or path says so.

| claim | evidence | verdict |
|---|---|---|
| removed: EPM reads NetCDF | `climate_pipeline.py:113`, `engine="cfgrib"` two lines below | right: GRIB |
| removed: PVNet reads NetCDF | `scripts/scorecard/generate_scorecard.py:141`, `engine="zarr"` | right: Zarr (already a Zarr read) |
| removed: Open Data Access Tools reads NetCDF | `azure/pipeline/hpc_gen_refs.py:30`, `engine="zarr"` on the next line | right: Zarr |
| added: DemandCast reads GeoTIFF | `gridded_gdp_ppp.py:100`, path assigned at `:93` as `…GDP{…}.tif` | correct |
| added: atlite reads Zarr | `atlite/datasets/era5_edh.py:189`, `engine="zarr"` | correct |
| added: Open Data Access Tools reads Zarr | `hpc_gen_refs.py:30` | correct |
| changed: RESKit reads Zarr now in main code | `reskit/weather/era5_source/era5_zarr_source.py:333`, `engine="zarr"` | correct (was only a test before) |
| changed: DemandCast's NetCDF read cites another file; atlite's NetCDF profile loses two CF names from its Zarr file | | correct |

### 2. A project's own `to_file`

`.to_file(` now needs the file to mention a GIS library, a GeoDataFrame/GeoSeries, `.geometry`, a CRS, or a GIS file type. A condition that only asked for an import of geopandas/fiona/pyogrio was measured first: it would also have dropped real GeoDataFrame writes in HIM and ReEDS-2.0, whose files get GeoDataFrames from elsewhere. With the wider condition, 212 files with `.to_file(` calls still count and 14 don't; all 14 call a project's own method (5 tools; 7 of the files are tests).

| removed claim | evidence | verdict |
|---|---|---|
| flixopt writes vector GIS | `flixopt/results.py:2402`, `segment.to_file(…)` | right: flixopt's own `Results.to_file` (NetCDF and JSON) |
| bifacial_radiance | `spectral_utils.py:380`, `spectral_alb.to_file(alb_file)` | right: its own `spectral_property.to_file` |
| MicroGridsPy | `multi_year_model/model.py:149`, `self.model.to_file(problem_fn)` | right: a linopy model written as an LP file |
| dsgrid | `dataset_mapping_manager.py:94`, `checkpoint.to_file(…)` | right: dsgrid's own data model (`data_models.py:87`) |
| beep | `protocol/generate_protocol.py:210`, `protocol.to_file(filename)` | right: battery cycler protocol files (`maccor.py:116`) |

283 `container` links from these five writers went with them.

### 3. `to_mpc` without a file

pandapower's `to_mpc(net, filename=None, **kwargs)` writes a `.mat` file only when given a file name. The pattern now needs a second positional argument or `filename=`.

| claim | verdict |
|---|---|
| removed: OMF writes MATPOWER (`omf/transmission.py:158`, `to_mpc(pp_net, init='flat', …)`) | right: in-memory conversion; this removes the 10 OMF → … `domain` links |
| kept: ToOp (`to_mpc(net, tmp_grid_path_str)`), pandapower (its definition) | correct |

### 5. README

Link targets are removed before matching (bare URLs, Markdown `(url)` targets and `[ref]: url` lines, rst `:target:` options; link text stays), the tool's own name and repository name are taken out of each line, the YAML README pattern skips lines about installing (conda, pip, environment, requirements, pre-commit), and oemof's pattern also matches "Open Energy Modelling Framework". All 45 removed claims were checked:

- **34 were wrong** and are rightly gone: CI badge links to workflow or pre-commit files (GEOPHIRES-X, oeplatform, atlite YAML; feedinlib, demandlib oemof; TZ-OSeMOSYS, batmon-ha JSON), conda environment and pre-commit files (MHKiT-Python, GMSEUS, ThermalNetwork, COPPER, MESSpy, prospect-server, PyPSA-SPICE, PyPSA-Wal, OnStove, PyPSA-ASEAN, LAVA, REVUB, equiv-circ-model), names inside URLs (PowerSystems.jl "Sienna"; earth-osm, LAVA and flixOpt "PyPSA" from the PyPSA and pypsa-meets-earth organisations; etmodel `package.json`, alphaESS Postman collection, gridstatus `openapi.json`; an awesome list's CSV links; Battery Pass and Photovoltaic_Fault_Detector Excel links), a tool naming itself (RTS-GMLC, PyBaMM), and references whose only usage word was "readthedocs" in a URL (HAMS OpenFAST, EnTiSe oemof-thermal).
- **11 were true at the tool level, but the README line states it only through a link**: HydroPowerSimulations.jl (Sienna), osemosys_global (OSeMOSYS), MTRESS and optihood (oemof), Home Assistant Glow (YAML; the line also mentions installing), pypsa-usa (PyPSA), Battery-Emulator (CAN bus, only in links to other repositories), openTEPES (IAMC, "their nomenclature and data formats" with the name in the link), conventional power plants (CSV, Excel download links), BLAST-Lite (Excel). openTEPES and optihood lose their only specific plug; the others keep the term through a dependency or code claim, or it is generic.

The 161 changed README claims keep the same line, without the URLs in it.

### 6. Profiles

| change | verdict |
|---|---|
| GlobalEnergyGIS: its HDF5 write and read lose the ERA5 names (`makesolarera5.jl`, `GISwind.jl`); a new NetCDF read (`makesolarera5.jl:47`, `Dataset(erafile)`, NCDatasets' alias of `NCDataset`) gets them | correct: the names are the ERA5 NetCDF variables, the HDF5 files hold derived `GTI`/`DNI` (as the profile-scope trial found) |
| pvdegradationtools: NetCDF read loses `air_temperature`, `surface_albedo` | correct: they are in the NSRDB name mapping next to the HDF5 reads in `pvdeg/weather.py` |
| PyWake: NetCDF read loses `wind_speed` | plausible: it sits next to the Zarr read in `py_wake/utils/newa.py` |
| DemandCast NetCDF read now cites `retrievals/temperature.py:182` (the `t2m` file), not the GeoTIFF open | correct |
| RESKit NetCDF read and write now cite `era5_source/era5_prepare.py` (ERA5 names unchanged) | correct |
| MHKiT-Python, atlite, PyPSA-Eur family: evidence moves to the file with the names | correct |

### 7. Definitions and imports as evidence

17 evidence lines moved from a definition or import to a call: e.g. `def read_csv(`/`def read_json(` → the `pd.read_csv`/`json.load` call below it (awebox, dpsim, osembe_ecemf, deflex, muiogo), pandapower's `def from_mpc` → `CaseFrames(…)` at `from_mpc.py:103`, PowerIO's `use parquet::…` → `ParquetRecordBatchReaderBuilder::try_new(…)` at `gridfm.rs:787`. All 17 were checked: 16 new lines are calls of the same I/O; in lcfs the evidence moved from `import {` to the closing `} from "@modelcontextprotocol/sdk/types.js";` of the same multi-line import, still an import: the rule only recognises an import by its first line.

### 8. Not fixed

- **Declared but unused dependencies** (biosteam `pyyaml`, NEMS `pyogrio`, the `oemof` meta-package): would need an import check against the sources; not a small general fix.
- **Recall gaps the checks showed**: PowerIO's Rust readers (above); `NCDataset(…, "a")` (append) still counts as a read.

## The accuracy items

| item | now |
|---|---|
| flixopt writes vector GIS (`results.py:2402`) | gone |
| bifacial_radiance → onsset (`container`, `spectral_utils.py:380`) | gone |
| openmodelica-microgrid-gym → urbs (`container`, `experiments/…`) | gone |
| HYBRID writes CSV (`thirdParty/dymat`) | gone |
| OMF → PowerModels.jl (`domain`, `to_mpc`) | gone |
| Solar Forecast Arbiter → EPM, RESKit → EPM (`names`, cfgrib) | gone |
| SFA, EPM, RESKit → DemandCast (`names`) | kept; reader evidence now `retrievals/temperature.py:182`, a NetCDF read with `t2m` |
| GridFM → PowerIO (`container`) | kept; reader evidence now the call at `gridfm.rs:787`, not the `use` line |
| PyPSA-GB → … (`scripts/archive/`) | writer evidence now in main code |
| PowerModels.jl → PowerIO (`domain`, `evals/`) | gone (genuine link lost, see fix 4) |
| README: oeplatform, GEOPHIRES-X YAML; LAVA, REVUB YAML; PowerSystems.jl Sienna; pypsa-usa PyPSA | all gone |
| pandapower reads MATPOWER cites `def from_mpc` | now cites a call |

## Effect on the map

| | 11 October | 14 December |
|---|---|---|
| claims | 3,379 | 3,327 |
| tools with a specific plug | 338 | 333 (lost: HAMS, MicroGridsPy, openTEPES, optihood, PyBaMM) |
| tools with a read/write direction | 178 | 174 (lost: HYBRID, MicroGridsPy, Quartz Solar Forecast, openmodelica-microgrid-gym) |
| links | 7,603 | 7,099 |
| `direct` | 152 | 152 |
| `names` | 20 | 21 |
| `domain` | 434 | 403 |
| `container` | 6,997 | 6,523 |
| converter format pairs | 61 | 59 |

Links removed: 550 (522 `container`, 26 `domain`, 2 `names`); added: 46 (43 `container`, 3 `names`), nearly all from GlobalEnergyGIS's newly recognised NetCDF read; 88 kept with other terms (5 `domain` links to PowerIO became `container`).

The three new `names` links are Solar Forecast Arbiter, RESKit and EPM → GlobalEnergyGIS through ERA5 names; the two removed are SFA → EPM and RESKit → EPM, both judged wrong in the sample.

## `python -m plugmap changes --from-git 368301b`

The Markdown the command prints for this re-extraction, in full. "Evidence moved" counts claims kept with another file, line or evidence line, including README lines that only lost their URLs.


| Claims | Added | Removed | Evidence moved |
|---|---|---|---|
| Own code | 5 | 22 | 41 |
| Tests/examples only | 11 | 1 | 2 |
| Dependency | 0 | 0 | 0 |
| README | 0 | 45 | 161 |

Tools: 0 newly read, 0 no longer read, 0 added to and 0 dropped from the catalog, 0 read at a new commit.
Direct dependency links: 0 new, 0 gone, 0 with a new scope.

**Read/write in own code** (18)

- PowerIO (`github.com/eigenergy/powerio`): no longer writes CSV; no longer reads JSON; no longer writes JSON; no longer reads MATPOWER case format; no longer reads PyPSA network format
- Quartz Solar Forecast (`github.com/openclimatefix/open-source-quartz-solar-forecast`): no longer reads NetCDF; no longer reads Zarr; no longer writes Zarr
- HYBRID (`github.com/idaholab/HYBRID`): no longer writes CSV; no longer writes HDF5
- Open Data Access Tools (`github.com/openedi/open-data-access-tools`): now reads Zarr; no longer reads NetCDF
- openmodelica-microgrid-gym (`github.com/upb-lea/openmodelica-microgrid-gym`): no longer writes CSV; no longer writes HDF5
- PyPSA-GB (`github.com/andrewlyden/pypsa-gb`): no longer writes Excel
- dsgrid (`github.com/dsgrid/dsgrid`): no longer writes Vector GIS (Shapefile / GeoPackage)
- Electricity Planning Model (`github.com/esmap-world-bank-group/epm`): no longer reads NetCDF
- flixOpt (`github.com/flixopt/flixopt`): no longer writes Vector GIS (Shapefile / GeoPackage)
- RESKit (`github.com/FZJ-IEK3-VSA/RESKit`): now reads Zarr
- MicroGridsPy (`github.com/microgridspy/microgridspy`): no longer writes Vector GIS (Shapefile / GeoPackage)
- bifacial_radiance (`github.com/natlabrockies/bifacial_radiance`): no longer writes Vector GIS (Shapefile / GeoPackage)
- GlobalEnergyGIS (`github.com/niclasmattsson/GlobalEnergyGIS`): now reads NetCDF
- Open Modeling Framework (`github.com/nreca-bts/omf`): no longer writes MATPOWER case format
- Electricity Demand Data (`github.com/open-energy-transition/demandcast`): now reads Raster GIS (GeoTIFF)
- PVNet (`github.com/openclimatefix/pvnet`): no longer reads NetCDF
- atlite (`github.com/pypsa/atlite`): now reads Zarr
- beep (`github.com/tri-amdd/beep`): no longer writes Vector GIS (Shapefile / GeoPackage)

**Dependency, README and test/example claims** (48)

- PowerIO (`github.com/eigenergy/powerio`): now writes CSV (tests/examples only); now reads JSON (tests/examples only); now writes JSON (tests/examples only); now reads MATPOWER case format (tests/examples only); now reads PyPSA network format (tests/examples only)
- Quartz Solar Forecast (`github.com/openclimatefix/open-source-quartz-solar-forecast`): now reads NetCDF (tests/examples only); now reads Zarr (tests/examples only); now writes Zarr (tests/examples only)
- LAVA (`github.com/dea-ge/lava`): README no longer mentions PyPSA network format; README no longer mentions YAML config
- conventional power plants (`github.com/Open-Power-System-Data/conventional_power_plants`): README no longer mentions CSV; README no longer mentions Excel
- openmodelica-microgrid-gym (`github.com/upb-lea/openmodelica-microgrid-gym`): now writes CSV (tests/examples only); now writes HDF5 (tests/examples only)
- PyPSA-SPICE (`github.com/agoenergy/pypsa-spice`): README no longer mentions YAML config
- PyPSA-GB (`github.com/andrewlyden/pypsa-gb`): now writes Excel (tests/examples only)
- Battery Pass Data Model (`github.com/batterypass/batterypassdatamodel`): README no longer mentions Excel
- equiv-circ-model (`github.com/batterysim/equiv-circ-model`): README no longer mentions YAML config
- homeassistant-alphaESS (`github.com/CharlesGillanders/homeassistant-alphaESS`): README no longer mentions JSON
- Battery-Emulator (`github.com/dalathegreat/battery-emulator`): README no longer mentions CAN bus
- Homeassistant E3DC Integration (`github.com/fl4p/batmon-ha`): README no longer mentions JSON
- flixOpt (`github.com/flixopt/flixopt`): README no longer mentions PyPSA network format
- RESKit (`github.com/FZJ-IEK3-VSA/RESKit`): no longer reads Zarr (tests/examples only)
- RTS-GMLC (`github.com/gridmod/rts-gmlc`): README no longer mentions RTS-GMLC test system
- gridstatus (`github.com/gridstatus/gridstatus`): README no longer mentions JSON
- openTEPES (`github.com/IIT-EnergySystemModels/openTEPES`): README no longer mentions IAMC data format
- Home Assistant Glow (`github.com/klaasnicolaas/home-assistant-glow`): README no longer mentions YAML config
- MHKiT-Python (`github.com/MHKiT-Software/MHKiT-Python`): README no longer mentions YAML config
- MTRESS (`github.com/mtress/mtress`): README no longer mentions oemof
- BLAST-Lite (`github.com/NatLabRockies/BLAST-Lite`): README no longer mentions Excel
- GEOPHIRES-X (`github.com/NatLabRockies/GEOPHIRES-X`): README no longer mentions YAML config
- ThermalNetwork (`github.com/NatLabRockies/ThermalNetwork`): README no longer mentions YAML config
- feedinlib (`github.com/oemof/feedinlib`): README no longer mentions oemof
- demandlib (`github.com/oemof/oemof-demand`): README no longer mentions oemof
- Awesome Grid Model Data (`github.com/open-energy-transition/awesome-electricity-demand`): README no longer mentions CSV
- PyPSA-Wal (`github.com/open-energy-transition/pypsa-wal`): README no longer mentions YAML config
- OnStove (`github.com/open-source-spatial-clean-cooking-tool/onstove`): README no longer mentions YAML config
- Open Energy Platform (`github.com/OpenEnergyPlatform/oeplatform`): README no longer mentions YAML config
- osemosys_global (`github.com/OSeMOSYS/osemosys_global`): README no longer mentions OSeMOSYS (incl. otoole)
- MESSpy (`github.com/pielube/messpy`): README no longer mentions YAML config
- PyBaMM (`github.com/pybamm-team/pybamm`): README no longer mentions PyBaMM battery models
- earth-osm (`github.com/pypsa-meets-earth/earth-osm`): README no longer mentions PyPSA network format
- PyPSA-ASEAN (`github.com/pypsa-meets-earth/pypsa-asean`): README no longer mentions YAML config
- atlite (`github.com/pypsa/atlite`): README no longer mentions YAML config
- pypsa-usa (`github.com/PyPSA/pypsa-usa`): README no longer mentions PyPSA network format
- ETM Pro (`github.com/quintel/etmodel`): README no longer mentions JSON
- Photovoltaic_Fault_Detector (`github.com/RentadroneCL/Photovoltaic_Fault_Detector`): README no longer mentions Excel
- HydroPowerSimulations.jl (`github.com/sienna-platform/hydropowersimulations.jl`): README no longer mentions Sienna (PowerSystems.jl)
- PowerSystems.jl (`github.com/sienna-platform/powersystems.jl`): README no longer mentions Sienna (PowerSystems.jl)
- optihood (`github.com/spf-ost/optihood`): README no longer mentions oemof
- GMSEUS (`github.com/stidjaco/gmseus`): README no longer mentions YAML config
- TZ-OSeMOSYS (`github.com/transition-zero/tz-osemosys`): README no longer mentions JSON
- EnTiSe (`github.com/tum-ens/entise`): README no longer mentions oemof
- REVUB (`github.com/VUB-HYDR/REVUB`): README no longer mentions YAML config
- HAMS (`github.com/YingyiLiu/HAMS`): README no longer mentions OpenFAST
- Prospect Energy (`gitlab.com/prospect-energy/prospect-server`): README no longer mentions YAML config
- COPPER (`gitlab.com/sesit/copper`): README no longer mentions YAML config

## After the second sample

The second accuracy sample (drawn on the 14 December extraction) found two kinds of error the fixes above didn't cover. **These checks, too, were made by an AI agent (Claude), not by a person.**

### 8. `.to_json(` without a target

PyBaMM's JSON write cited `return pybamm.Symbol.to_json(self)` (`expression_tree/averages.py:41`), which returns a dict (`claims-code.yml#c-59dd6d9c13`, `not_io`). The cause is general: `x.to_json()` and `x.to_json(orient=…)` return a string (pandas, pydantic, many projects' own methods), and `Cls.to_json(self)` calls a parent's method. In `vocab/core.yml` the `.to_json(` pattern now needs a target, as `to_mpc` does: a first positional argument other than `self`/`cls`, or a path keyword (`path_or_buf`, `path`, `filename`, `fname`, `file`, `fp`, `buf`). A second pattern keeps `f.write(x.to_json())`.

Measured before committing, by re-running the code reader on the cached clones of all 165 tools with a code JSON-write claim, then confirmed by `run --all --reextract` (extractor `b954f800a727` → `ccd9cd1d3359`). Only JSON writes changed:

| change | claims | what they are (evidence lines read by the agent) |
|---|---|---|
| removed | 12 | 11 are string conversions, right to remove: RAMP, Solar Forecast Arbiter, weave (`pyproj.CRS…to_json()`), dsgrid, EPM, galv (`json.loads(df.to_json())`), honeybee (55 calls of its own `to_json()` methods, none with a target), feedinlib, pypowsybl, openenergytracker, shyft. 1 is a real write lost: earthpv's `.write_text(` with `pd.Series(meta).to_json(indent=2)` on the next line, which the one-line pattern can't see |
| evidence moved | 9 | PyBaMM, pandapower, FlexMeasures, Grid2op (was a `warnings.warn` f-string), muiogo, dgen and PUDL now cite a real write (`json.dump`, or `to_json` with a path). opendsm (main → tests) and VeraGrid (examples → tests) keep only test matches: none of their main-code `to_json` calls has a target |
| count only | 20 | evidence unchanged |

otsun's `f.write(self.to_json())` would also have gone; the second pattern keeps it (3 lines in all the clones match it, one of them commented out). JSON is a generic term, so no link, converter or report number changed. `data/accuracy.json` is unchanged, since the verdict files describe the extraction they were drawn from; `tests/accuracy/draw.py --check` now says `claims-code` and `claims-code-nonmain` differ from a fresh draw, as expected after a re-extraction, and the sample was not redrawn.

PyBaMM does write JSON (`json.dump` in `expression_tree/operations/serialise.py:247`), so its claim stays with that line as evidence and needs no entry in `config/corrections.yml`.

### pandapower's MATPOWER write cites `def to_mpc(…)`: not fixed

The domain sample marks pandapower → pypownet `evidence_ok: false`: pandapower's MATPOWER write cites `def to_mpc(net, filename=None, **kwargs):` (`pandapower/converter/matpower/to_mpc.py:19`), while the write is the `savemat(filename, mpc)` at line 45. Fix 7 didn't move it because there is nothing to move it to:

- Fix 7 prefers a call over a definition *among the matches*, and ranks main code before tests. In pandapower the definition is the only match for the MATPOWER-write pattern (`count: 1`). The one other `to_mpc(` call, `to_mpc(net)` in `pandapower/test/converter/test_to_ppc_and_mpc.py:36`, has no file and is rightly excluded by fix 3's `if_args`; the example in the docstring (line 37) isn't scanned.
- The `if_args` condition does interact, but not as a cause of the wrong choice: it accepts the definition line because the signature's `filename=None` matches `\bfilename\s*=`. Excluding definitions from conditional patterns would remove pandapower's only match, and with it a correct claim (pandapower does write MATPOWER cases) and its `domain` links, including pandapower → pypownet, which the sample judged to fit.
- The real write is `savemat`, scipy's general `.mat` writer, which isn't a MATPOWER pattern. A rule that counted `savemat(` as MATPOWER in a function that builds an `mpc` would be about pandapower's code.

So no general fix exists; the claim is right and only its evidence line is weak. It stays as it is.
