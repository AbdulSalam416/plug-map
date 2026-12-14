# Trial: profile matching beyond one file (PLAN 1.4)

A measurement, not a change. Nothing in extraction, `data/` or `site/` was changed. Whether any of this ships is Salam's decision (PLAN, "Decisions that are Salam's", item 5).

**Short answer.** Looking for names across the whole repository adds many pairs, but almost all of them are wrong: 1 in 20 held up in the precision check. Config files add nothing, because the sparse checkout holds only package manifests. One narrow version works: the wider scope for **reads only**, with writes kept to the file. It adds 15 pairs, 12 of them correct, all through ERA5 names. That is too little to be worth a new tier now. Recommendation: ship nothing, and correct the explanation in `docs/findings.md` (see the end of this page).

## Question

Profiles (`vocab/profiles.yml`) record CF standard names, ERA5 variable names and the CF conventions marker found as string literals in the files that make a NetCDF, Zarr or HDF5 read or write. When the writer's and reader's profiles share an entry, two tools get the "Same variable names" link. Baseline: of 2,469 NetCDF writer/reader pairs, 20 share an entry, all ERA5 names. The hypothesis in `docs/findings.md`: variable names live in config files and other modules, so file scope misses them.

## Method

`scripts/profile_scope.py` reads the committed claims and tools. For every tool with a main-code read or write of a profiled format, it rescans the cached clone (`PLUGMAP_CACHE`). The clones are only read as text. HEAD is read from the `.git` files, and a clone whose HEAD differs from the commit in `data/tools/` would be skipped. All 104 tools matched, so none were skipped.

- **file** (baseline): the `profile` field of the committed claims. As a check, the script rescans the files that contain the calls and gets the same profile for all 187 claims (no differences). So the rescan uses the same rules as `extract/code.py`.
- **repo**: string literals in every main-code file of the repository. It uses the code reader's own file walk, comment and docstring stripping, main/tests/examples classes, per-language file cap and literal pattern. The entries are attached to every main-code read and write of the format.
- **repo+config**: repo, plus whole words in `.yml`, `.yaml`, `.toml`, `.json`, `.ini` and `.cfg` files in main places. Config keys and values aren't quoted, so whole words stand in for literals.
- **Exclusions** (`--exclude`): names removed from every profile, to measure how much over-generic names contribute.
- **Reads only** (`--wide-roles reads`): the wider scope for reads, the file scope for writes. This variant was added after the first two precision samples (see below). Its precision check is therefore not blind to the reason it was built.

Pairs are counted the way `linkStrength()` in `site/app.js` counts them. They are directed (writer → reader). Both calls must be in the tool's own code (`where` = main), and the writer can't be the reader. Counts are per format. Across formats, the 265 gained format pairs in the repo scope are 257 distinct tool pairs.

Reproduce (about 2 minutes per run):

```bash
PLUGMAP_CACHE=/path/to/cache python scripts/profile_scope.py
PLUGMAP_CACHE=... python scripts/profile_scope.py --sample 20 --seed 1 --scope repo
PLUGMAP_CACHE=... python scripts/profile_scope.py --exclude wind_speed,air_temperature,relative_humidity --sample 20 --seed 2 --scope repo
PLUGMAP_CACHE=... python scripts/profile_scope.py --wide-roles reads --sample 20 --seed 3 --scope repo
```

## Numbers

Writer/reader pairs that share at least one profile entry:

| Variant | NetCDF (2,469 pairs) | HDF5 (1,383) | Zarr (21) | Gained in total |
|---|---|---|---|---|
| file (baseline) | 20 | 0 | 0 | |
| 1. repo | 248 | 34 | 3 | +265 |
| 1. repo, coordinate names excluded | 248 | 34 | 3 | +265 (no change) |
| 1. repo, `wind_speed`, `air_temperature`, `relative_humidity` excluded | 80 | 10 | 0 | +70 |
| 1. repo, reads only | 32 | 3 | 0 | +15 |
| 2. repo+config | 248 | 34 | 3 | +265 (same as repo) |
| 3. new profile lists | not run | | | |

**What drives the gains (variant 1, all 265).** `cf:wind_speed` appears in 160 gained pairs, `cf:air_temperature` in 66, `era5:t2m` in 58, `era5:u100` and `era5:v100` in 32 each, `era5:u10` and `era5:v10` in 19 each, `cf:relative_humidity` and `era5:d2m` in 13 each. 195 of the 265 rest only on `wind_speed`, `air_temperature` or `relative_humidity`. A few tools account for most gains: sup3r (43 pairs), PyWake (35), Solar Forecast Arbiter (34), foxes (31), kynema-sgf (29). No CF conventions marker and no CF standard name other than these three drives more than 2 pairs.

**Coordinate names.** These have no effect. The CF list in `vocab/names/cf-standard-names.txt` already leaves out names without an underscore (`time`, `latitude`, `longitude`, `height`, `depth`, `region`). No underscore name for a coordinate drove a gained pair. Leaving out `grid_latitude`, `grid_longitude`, `projection_x_coordinate`, `projection_y_coordinate`, `forecast_reference_time`, `forecast_period`, `model_level_number`, `height_above_mean_sea_level`, `height_above_reference_ellipsoid`, `surface_altitude` and `time_of_observation` changed nothing. The over-generic names in this data are weather column names, not coordinates. `wind_speed`, `air_temperature` and `relative_humidity` are standard names, but in energy code they are mostly pandas column names (pvlib, windpowerlib, power curves) or labels.

**Config files (variant 2).** The sparse checkout (`SPARSE` in `plugmap/harvest.py`) holds top-level manifests and source files only. The clones are blobless, so other files aren't in the local object store either. In the 104 tools, the script found 79 config files in 62 tools: `pyproject.toml` 46, `Project.toml` 10, `setup.cfg` 9 and `environment*.yml`/`.yaml` 14. None contains a profile name. So variant 2 can't be measured on the current cache. A real test would need config paths in `SPARSE`, which means fetching blobs at the pinned commits and re-harvesting.

**New profile lists (variant 3): skipped.** Neither suggested list can be sourced offline or would add a countable link:
- *IAMC variable names.* No tool in the three categories writes IAMC data in main code (0 writers, 1 reader), so there's no pair to gain. The names (`Final Energy|Electricity`) contain spaces and `|`, so they would also need a different literal pattern in `extract/code.py`. The authoritative list is the IAMC common-definitions repository, which has thousands of variables with tag placeholders that have to be expanded.
- *PyPSA component attributes.* The list is in `pypsa/data/component_attrs/*.csv`. These CSV files aren't in the sparse, blobless PyPSA clone, so the list would have to be fetched from GitHub at the pinned commit (6c45594). It would apply to Parquet (1,299 writer/reader pairs; CSV is generic and doesn't count for links). Most attribute names are generic (`bus`, `carrier`, `efficiency`, `marginal_cost`, `capital_cost`, `length`). The distinctive ones (`p_nom`, `s_nom`, `p_max_pu`, `bus0`) mark PyPSA-family code, which the `pypsa` domain term already links (362 pairs). Given what variant 1 shows, matching these names anywhere in a repository would mostly find "works with PyPSA", not "this Parquet file has these columns". At file scope it might work. Testing it would need the fetched list in `vocab/names/` with its source cited, a profile entry for `parquet`, and a precision check like the one below.

## Precision check

For each sampled pair, both ends were read at the pinned commits. **The check was done by an AI agent (Claude), not a person.** The rule was strict. A pair is correct only if at least one shared name is a variable in files that the writer's own code writes in that format **and** in files that the reader's own code reads in that format. It doesn't count if the name is in a module that doesn't handle that file. It doesn't count if the name is a rename applied after reading or before writing. It doesn't count if the name is a column label, a parameter value or a file key. The profile is attached per claim (tool, format, role), not per call site. So a read or write elsewhere in the tool's main code counts, even if the vocabulary pattern didn't match that call. A verdict needs only one end to fail. Where one end clearly failed, the other end wasn't always checked.

### Variant 1, repo scope (seed 1, 20 of 265): 1 correct

| # | Writer → reader (format) | Shared | Verdict | Why |
|---|---|---|---|---|
| 1 | Solar Forecast Arbiter → pypsa-spain (NetCDF) | air_temperature | no | SFA writes NWP files with `t2m` and only renames to `air_temperature` after reading. In pypsa-spain it is a Snakemake input key |
| 2 | PyWake → VeraGrid (HDF5) | wind_speed | no | PyWake's HDF5 write is a Danish turbine register. VeraGrid's name is in GUI wizards |
| 3 | foxes → kynema-sgf (NetCDF) | wind_speed | no | foxes: a power-curve column parameter. foxes writes `WS`, not `wind_speed` |
| 4 | sup3r → demandcast (NetCDF) | t2m | no | sup3r renames `t2m` to `temperature_2m` before writing |
| 5 | WindGym → lidarwind (NetCDF) | wind_speed | no | WindGym: a measurement enum. Its NetCDF uses `ws` |
| 6 | HAMLET → PyWake (NetCDF) | wind_speed | no | HAMLET's NetCDF write is a linopy model file. PyWake's end holds (IEA37 files use `wind_speed`) |
| 7 | PyWake → OpenOA (NetCDF) | wind_speed | no | PyWake's end holds. OpenOA: a DataFrame column, and its NetCDF reads are renamed reanalysis |
| 8 | atlite → OMF (NetCDF) | t2m, u10, u100, v10, v100 | no | atlite drops or renames these (`temperature`, `wnd100m`) before writing cutouts |
| 9 | ERF → pvcompare (NetCDF) | wind_speed | no | ERF's end holds (optional `wind_speed` in 2D NetCDF plotfiles). pvcompare derives `wind_speed` from `u10`/`v10` after reading |
| 10 | sup3r → windfarmGA (NetCDF) | u10, u100, v10, v100 | no | sup3r renames before writing |
| 11 | WindGym → Solar Forecast Arbiter (NetCDF) | wind_speed | no | as 5 |
| 12 | sup3r → Shyft (HDF5) | 6 names | no | sup3r's HDF5 writes are bias-correction factors |
| 13 | PyPSA-DE → PyPSA-AT (NetCDF) | air_temperature | no | a Snakemake input key in both |
| 14 | HAMLET → pvcompare (NetCDF) | wind_speed | no | as 6 and 9 |
| 15 | reV → sup3r (HDF5) | wind_speed | no | reV's HDF5 write is a tech map |
| 16 | HAMLET → feedinlib (NetCDF) | wind_speed | no | as 6 |
| 17 | foxes → demandcast (NetCDF) | t2m | no | foxes drops `t2m` (uses it for air density) before writing |
| 18 | ERF → WindGym (NetCDF) | wind_speed | no | WindGym's NetCDF uses `ws` |
| 19 | sup3r → pvcompare (NetCDF) | wind_speed, u10, v10 | no | sup3r renames before writing |
| 20 | demandcast → foxes (NetCDF) | t2m | **yes** | demandcast writes ERA5 2 m temperature subsets (`t2m`) and reads them back. foxes reads ERA5 files with `t2m` (`era52foxes.py`) |

### Variant 1 without the three weather column names (seed 2, 20 of 70): 5 correct, 1 partly

| # | Writer → reader (format) | Shared | Verdict | Why |
|---|---|---|---|---|
| 1 | GlobalEnergyGIS → pvlib (HDF5) | 5 ERA5 names | no | pvlib's HDF5 read is the Linke turbidity table |
| 2 | RESKit → foxes (NetCDF) | d2m, t2m, u100, v100 | **yes** | RESKit writes ERA5 tiles with names unchanged (`era5_prepare.py`). foxes reads ERA5 |
| 3 | RESKit → sup3r (NetCDF) | 6 ERA5 names | **yes** | sup3r reads raw ERA5 downloads through its own loader before renaming. This isn't one of the matched call sites |
| 4 | foxes → atlite (NetCDF) | d2m, t2m, u100, v100 | no | foxes writer, as above |
| 5 | sup3r → OMF (NetCDF) | t2m, u10, u100, v10, v100 | no | sup3r renames before writing |
| 6 | foxes → ERF (NetCDF) | msl | no | foxes writer |
| 7 | EPM → foxes (NetCDF) | t2m | **yes** | EPM writes ERA5 extracts keeping `t2m` (in °C). foxes reads ERA5 |
| 8 | foxes → windfarmGA (NetCDF) | u100, v100 | no | foxes writer |
| 9 | RESKit → KfW renewables (NetCDF) | 7 ERA5 names | **yes** | KfW reads ERA5 files and uses `u100`, `t2m`, `ssrd` |
| 10 | atlite → EPM (NetCDF) | t2m | no | atlite writer |
| 11 | reV → pvlib (HDF5) | surface_albedo | no | reV writer, as above |
| 12 | foxes → Solar Forecast Arbiter (NetCDF) | t2m | no | foxes writer |
| 13 | foxes → feedinlib (NetCDF) | t2m, u100, v100 | no | foxes writer |
| 14 | atlite → feedinlib (NetCDF) | 7 ERA5 names | no | atlite writer |
| 15 | Solar Forecast Arbiter → foxes (NetCDF) | t2m | **yes** | SFA writes NWP files with `t2m`. foxes reads ERA5 with `t2m` |
| 16 | foxes → EPM (NetCDF) | t2m | no | foxes writer |
| 17 | sup3r → atlite (NetCDF) | d2m, t2m, u10, u100, v10, v100 | partly | sup3r keeps `d2m` (in °C, not K) and renames the other five |
| 18 | demandcast → EPM (NetCDF) | t2m | no | EPM's "NetCDF reads" open GRIB files with `engine="cfgrib"` (a pattern issue, see below) |
| 19 | atlite → OMF (NetCDF) | 5 ERA5 names | no | atlite writer |
| 20 | atlite → foxes (NetCDF) | d2m, t2m, u100, v100 | no | atlite writer |

### Repo scope for reads only (all 15 gained pairs): 12 correct

| # | Writer → reader (format) | Shared | Verdict | Why |
|---|---|---|---|---|
| 1 | RESKit → sup3r (NetCDF) | 6 ERA5 names | **yes** | as above |
| 2 | Solar Forecast Arbiter → OMF (NetCDF) | t2m | **yes** | OMF reads CDS ERA5 NetCDF and uses `t2m`, `u10`, `v10`, `ssrd` |
| 3 | Solar Forecast Arbiter → foxes (NetCDF) | t2m | **yes** | as above |
| 4 | GlobalEnergyGIS → Shyft (HDF5) | ssrd, t2m | no | GlobalEnergyGIS's HDF5 files hold derived `GTI`, `DNI`, `monthlyssrd`. The ERA5 names belong to a NetCDF read in the same file |
| 5 | RESKit → OMF (NetCDF) | 5 ERA5 names | **yes** | |
| 6 | EPM → OMF (NetCDF) | t2m | **yes** | |
| 7 | Solar Forecast Arbiter → sup3r (NetCDF) | t2m | **yes** | |
| 8 | GlobalEnergyGIS → pvlib (HDF5) | 5 ERA5 names | no | as 4. pvlib's HDF5 read is the Linke turbidity table |
| 9 | RESKit → foxes (NetCDF) | d2m, t2m, u100, v100 | **yes** | |
| 10 | GlobalEnergyGIS → sup3r (HDF5) | t2m, u100, v100 | no | as 4 |
| 11 | EPM → KfW renewables (NetCDF) | t2m | **yes** | |
| 12 | EPM → sup3r (NetCDF) | t2m | **yes** | |
| 13 | RESKit → KfW renewables (NetCDF) | 7 ERA5 names | **yes** | |
| 14 | Solar Forecast Arbiter → KfW renewables (NetCDF) | t2m | **yes** | |
| 15 | EPM → foxes (NetCDF) | t2m | **yes** | |

### Summary

| Variant | Gained | Precision (strict, AI-judged) |
|---|---|---|
| repo | 265 | 1 / 20 (5%) |
| repo without weather column names | 70 | 5 / 20 (25%), 6 / 20 counting "partly" |
| repo, reads only | 15 | 12 / 15 (80%): NetCDF 12 / 12, HDF5 0 / 3 |
| repo+config | same as repo | same as repo |

The samples are small. 20 pairs give a rough figure, and pairs share tools, so the judgments aren't independent: one wrong writer (atlite, foxes, sup3r) sinks many pairs.

## Why the wider scope fails

The hypothesis was that names live elsewhere in the repository. It is half right. Names do live in other modules: 76 distinct entries appear across the 104 tools at repository scope. But in most of these tools they describe a different data flow from the one being linked:

1. **Tools rename on the way in.** atlite, sup3r, foxes, pvcompare, Solar Forecast Arbiter and OpenOA read ERA5 or NWP files under their source names, then rename (`t2m` → `temperature`, `u100` → `u_100m`) or derive (`wind_speed` from `u10`/`v10`). A source name in the repository is evidence of what the tool **reads**. It isn't evidence of what it writes. Repository scope erases that difference. The reads-only variant works because it keeps it.
2. **Standard names double as column names.** `wind_speed` and `air_temperature` are CF standard names, but in energy code they are mostly pandas columns, function parameters, enum values or Snakemake keys.
3. **One format's names leak to another.** A file that reads NetCDF and writes HDF5 gives the NetCDF names to the HDF5 write (GlobalEnergyGIS). This happens at file scope too, and it explains all three wrong pairs in the reads-only variant.

## Recommendation

**Ship nothing now.** Repository scope for both roles is wrong 19 times in 20. Even without the three weather column names, it's wrong 3 times in 4. Config scope can't be tested on the current cache.

The only version that holds up is **repository scope for reads, limited to NetCDF**. It's 12 of 12 in this check, but it adds only 12 pairs (20 → 32 of 2,469), all through ERA5 names and among 7 tools (writers RESKit, EPM and Solar Forecast Arbiter; readers foxes, sup3r, OMF and KfW renewables). If Salam wants it anyway, ship it only as a separate, clearly labelled tier, for example "Reads data with these names somewhere in its code". It must never be merged into "Same variable names", because the reader's names aren't tied to the call. It should also wait until a person has confirmed the 12 pairs.

## What shipping would require

For the reads-only NetCDF variant, should it be wanted:

- In `plugmap/extract/code.py`, behind a setting rather than as a default: collect literals from all main-code files and record them on read claims in a **separate field** (e.g. `profile_repo`), not in `profile`. This keeps the file-scope tier unchanged. A setting in `vocab/profiles.yml` (e.g. `repo_scope: [reads]`, `repo_formats: [netcdf]`) keeps format names out of Python.
- Tests in `tests/test_extract.py` for the new field: a fixture with a name in a module without a call. Plus a `validate()` check for the new keys.
- `plugmap/aggregate.py` passes the field to the site under a new short key. `site/app.js` gets a fourth tier below "Same variable names", with its own label and note, and isn't counted in the green tier. `docs/claims.md` documents the field.
- **A re-extraction of claims.** The profile is computed during extraction, so `data/claims/*.jsonl` and `site/data/` must be regenerated from the cache, in the main checkout, one run at a time (PLAN). `python -m plugmap run` also **re-stamps the snapshot dates** in `data/snapshots.json` to the day of the run, although the commits read are unchanged. Either restore the dates by hand afterwards or add a way to keep them. Otherwise the site's "data snapshot" will claim a new mapping date.
- An update to `docs/findings.md` with the new numbers, and to the "Profiles" paragraph in `docs/architecture.md`.

## Side findings

- **The findings text should change, whatever is decided.** `docs/findings.md` says most tools set variable names "in configuration or other modules, which file-scoped matching can't see". The measurement doesn't support "configuration": none of the config files available hold profile names, and the real config files aren't in the cache. For "other modules", the names are there, but mostly for the tool's inputs, not for the data at the linked call. A more accurate sentence: *Most tools rename variables between reading and writing, so names found anywhere in a tool's code describe what it reads, not what it writes.*
- **A pattern issue in the NetCDF read pattern.** `xr.open_dataset(..., engine="cfgrib")` counts as a NetCDF read. EPM's three "NetCDF reads" all open GRIB files. That's a false positive in the baseline claims, unrelated to scope. Patterns are matched line by line, and EPM's calls put `engine="cfgrib"` on a later line. So a negative lookahead in `vocab/core.yml` would catch only the one-line cases. It needs its own small fix and test.
- **A file-scope false positive.** File scope also gives names to the wrong format when one file reads one format and writes another (GlobalEnergyGIS: ERA5 NetCDF names on an HDF5 write). It doesn't affect the current 20 NetCDF pairs. If profiles grow, a call-proximity rule (names within the same function as the call) might be worth measuring next.
