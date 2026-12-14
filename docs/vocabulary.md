# The vocabulary

Everything Plug Map recognises is defined in YAML:

| File | Applies to |
|---|---|
| `vocab/core.yml` | every category: general and cross-domain formats, sources, ecosystems |
| `vocab/packs/<name>.yml` | categories that list `<name>` under `pack:` in `config/categories.yml` |
| `vocab/proposals.yml` | nothing yet: candidate terms waiting for review (see [ai.md](ai.md)) |

After any edit, run:

```bash
python -m plugmap validate                      # structure, kinds, roles, regexes compile
python -m unittest tests.test_vocab -v          # pattern regression tests
python -m plugmap run --category "…"            # re-extract (reuses cached clones)
```

## A term

```yaml
- id: entsoe                      # unique across all files; lowercase, used in data/claims
  label: ENTSO-E Transparency     # shown on the site
  kind: source                    # format | protocol | standard | source | ecosystem | generic
  semantic: true                  # only for formats that fix what the data means (see below)
  dependencies:                   # package names that imply this term (any language, case-insensitive,
  - entsoe-py                     #   _ and - treated the same)
  weak_dependencies: []           # hints only: recorded with weak: true, not shown or counted
  readme: entso-?e                # regex, case-insensitive, matched per README line
  home_repos: []                  # catalog project names that ARE this term (never "use" themselves)
  code:                           # regexes for calls in source code (case-sensitive)
  - role: pulls                   # reads | writes | speaks | pulls
    languages: [python]           # python julia r c cpp java matlab modelica rust javascript typescript fortran
    pattern: '\bEntsoe(Pandas|Raw)Client\s*\('
```

All fields except `id`, `label` and `kind` are optional. A term with only `readme` works; it just never gets a direction.

### Kinds

| kind | meaning | counted as a "plug"? |
|---|---|---|
| `format` | a file or data format (NetCDF, MATPOWER case) | yes |
| `protocol` | a wire or API protocol (OCPP, Modbus, MQTT) | yes |
| `standard` | a data model or schema standard (CIM, IAMC) | yes |
| `source` | a data provider or API (ERA5, ENTSO-E, EIA) | yes |
| `ecosystem` | another tool whose data model you build on (PyPSA, pvlib) | yes |
| `generic` | ubiquitous formats (CSV, JSON, YAML, Excel) | no: shown on tool pages, excluded from plug counts and upstream/downstream |

### Domain formats: `semantic: true`

Set `semantic: true` on a term whose format fixes what the data *means*, not only how it is stored: a PyPSA network, a MATPOWER case, a CIM grid model. Two tools linked through such a format show on the site as **Domain format**, a stronger link than **Container format only** (NetCDF, HDF5, Parquet, GeoTIFF, GeoPackage), where the files can hold anything.

The flag works the same in every pack and in core; the site has no list of its own. Decide it per term when writing a pack. A good test: could two tools both use the format correctly and still disagree on what a field is called or what unit it is in? If yes, it's a container; leave the flag out. Containers can still get a stronger link through a profile (`vocab/profiles.yml`), which matches variable names inside the file. Generic terms can't be semantic.

### Roles (code patterns only)

- `reads`, `writes`: file or data I/O. Used for upstream and downstream.
- `speaks`: implements or talks a protocol.
- `pulls`: fetches from a data source or API.

Dependency and README claims get the role `uses` (direction unknown).

## Writing good patterns

**Code patterns** should match a *call*, not a word. Anchor with `\b` and require the `(`:

```yaml
pattern: '\.to_netcdf\s*\(|netCDF4\.Dataset\s*\([^)]*[''"](w|a)[''"]'
```

**Separate reads from writes when one function does both.** Look at the mode argument. The reads pattern excludes write modes with a negative lookahead:

```yaml
- role: reads
  pattern: '\bHDFStore\s*\((?![^)]*mode\s*=\s*[''"][wa][''"])'
- role: writes
  pattern: '\bHDFStore\s*\([^)]*mode\s*=\s*[''"][wa][''"]'
```

Add a case to `tests/test_vocab.py` for each fix like this, so it stays fixed.

**Conditions, when one line isn't enough.** A pattern is matched line by line, but a call's arguments often run over several lines, and a method name can belong to another library or to the project itself. Three optional fields on a code pattern, each a regex (case-sensitive, `^`/`$` per line), narrow it down:

| field | the match counts only if |
|---|---|
| `if_args` | the call's arguments match |
| `unless_args` | the call's arguments don't match |
| `if_file` | the code of the file with the call (comments and docstrings left out) matches somewhere, e.g. it imports the library |

The arguments are the text from the call's `(` to its matching `)`, over up to 30 lines, comments left out. When the first argument is a bare name, the right-hand side of its last assignment in the 30 lines above is added on a line of its own, so a path built just before the call counts:

```yaml
- role: reads                     # xarray opens GRIB, GeoTIFF and Zarr too
  languages: [python]
  pattern: '\b(xr|xarray)\.(open_dataset|open_mfdataset|load_dataset|open_dataarray)\s*\('
  unless_args: 'engine\s*=\s*[''"](cfgrib|rasterio|zarr|pynio)[''"]|[''"][^''"\n]*\.(tiff?|grib2?|grb2?|zarr)/?[''"]'
```

`python -m plugmap validate` checks that the conditions compile and that a code pattern has no other fields.

**README patterns** run per line on cleaned text (badges, images, HTML and code blocks removed, and link targets: URLs, rst `:target:` lines and Markdown `[ref]: url` definitions, keeping the link text; a name in a URL, such as a GitHub organisation, a docs host or a CI workflow file, says nothing about the tool). The tool's own name and repository name are taken out of each line too, so "PyPSA-USA is a model" doesn't count as using PyPSA. Keep them specific: `\beia\b` rather than `eia`. For `kind: ecosystem`, a match also needs a usage word on the same line ("based on", "uses", "export", "compatible", …; see `settings.ecosystem_usage_words` in `core.yml`). That keeps "thanks to the PyPSA community" from counting.

**Other languages.** Fortran is case-insensitive, so start Fortran patterns with `(?i)`. C and C++ share most I/O libraries (netCDF-C, HDF5, GDAL), so list both: `languages: [c, cpp]`. Data-source patterns that match an API host or dataset name, such as `api\.eia\.gov`, work in every language. General formats (CSV, JSON, Excel, YAML) are only scanned in Python, Julia and R.

**YAML quoting:** use single quotes around regexes. Inside them, write a literal single quote as `''`. Backslashes need no escaping in single quotes.

## Adding a pack

1. Create `vocab/packs/<name>.yml` with `layer: <name>` (the same as the file name) and a `terms:` list.
2. Add `<name>` to `pack:` for the categories it applies to in `config/categories.yml`.
3. Run `python -m plugmap validate`. Term `id`s must be unique across all files.

The site picks up the new layer automatically.

## Checking precision

After a run, sample claims for a term and read the evidence:

```bash
grep '"term": "cim"' data/claims/energy-systems.jsonl | head
```

If a pattern is too loose, tighten it, add a test, and re-run. The site shows the evidence of every claim, so users can spot mistakes as well.
