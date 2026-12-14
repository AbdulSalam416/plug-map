# Corrections

Anyone can report a wrong claim or a missing plug through a GitHub issue form in `.github/ISSUE_TEMPLATE/`. An issue is a report for a maintainer to review. It changes nothing by itself: if the report holds up, a maintainer fixes the vocabulary or the extraction rules, and the map changes on the next re-run; when no general rule can fix it, the maintainer adds a reviewed entry to `config/corrections.yml` ([below](#the-corrections-file)). The issue stays as the record of why.

| Form | File | Label | Use it when |
|---|---|---|---|
| This claim is wrong | `wrong-claim.yml` | `correction` | a claim on the map doesn't hold up |
| A plug is missing | `missing-plug.yml` | `missing-plug` | a tool reads, writes, speaks or pulls something the map doesn't show |

Ordinary issues stay possible (`config.yml`: `blank_issues_enabled: true`).

GitHub applies a form's labels only if they exist in the repository, so create `correction` and `missing-plug` once under Issues → Labels.

## Pre-filled links

The site builds links from `repo` in `site/data/index.json` (set as `repo:` in `config/categories.yml`; see [claims.md](claims.md)). When `repo` is `null`, the site shows no correction links.

Every claim on a tool page, and every claim row on a term page, has a "Report a problem" link to the wrong-claim form; each tool page has a "Report a missing plug" link to the missing-plug form with the tool filled in. They open in a new tab, and the wording says that they open an issue for a maintainer to review, not a change to the map.

```
{repo}/issues/new?template=wrong-claim.yml&title=…&tool=…&term=…&role=…&evidence=…&commit=…
{repo}/issues/new?template=missing-plug.yml&title=…&tool=…&term=…&location=…
```

Each value must be URL-encoded (`encodeURIComponent`). Every parameter except `template` is optional; a field that isn't passed is left for the reporter to fill in.

`wrong-claim.yml`:

| Parameter | Field | Required | Fill with (site keys, see [claims.md](claims.md)) |
|---|---|---|---|
| `template` | | | `wrong-claim.yml` |
| `title` | issue title | | e.g. `[claim] {tool name} {role} {term}`; the form's default is `[claim] ` |
| `tool` | Tool | yes | the tool's repository URL (`u`) |
| `term` | Term | yes | the vocabulary id (`i`) |
| `role` | Role | yes | `reads`, `writes`, `speaks`, `pulls` or `uses` (`r`) |
| `evidence` | Evidence link | no | `{u}/blob/{k}/{f}#L{l}` (no `#L…` for README claims; none for dependency claims) |
| `commit` | Commit | no | the commit read (`k`) |

*What is wrong* (a dropdown) and *Details* are left to the reporter: GitHub pre-fills text fields only, and the reason is theirs to give.

`missing-plug.yml`:

| Parameter | Field | Required | Fill with |
|---|---|---|---|
| `template` | | | `missing-plug.yml` |
| `title` | issue title | | e.g. `[missing] {tool name}`; the form's default is `[missing] ` |
| `tool` | Tool | yes | the tool's repository URL (`u`) |
| `term` | Format, protocol or data source | yes | usually left empty; a vocabulary id when known |
| `location` | Where in the code | yes | usually left empty |

*Direction* (a dropdown) and *Details* are left to the reporter.

The parameter names are the field `id`s in the YAML files. Renaming an `id` breaks the site's links, so change both together.

Example:

```
https://github.com/AbdulSalam416/plug-map/issues/new?template=wrong-claim.yml&title=%5Bclaim%5D%20PyPSA%20writes%20netcdf&tool=https%3A%2F%2Fgithub.com%2FPyPSA%2FPyPSA&term=netcdf&role=writes&commit=6c45594596
```

## Reviewing

A maintainer checks the evidence at the pinned commit, then does one of three things:

1. **Fix the cause**, the first choice: a pattern in `vocab/*.yml`, a dependency hint, an extraction rule. It fixes every tool alike. Link the commit or pull request in the issue. Fixes reach the map on the next re-run (see [deploy.md](deploy.md)). A general rule has to be measured over all the data before it goes in (as in [trials/extraction-fixes.md](trials/extraction-fixes.md)).
2. **Add an entry to `config/corrections.yml`** (below), when no general rule can fix the claim without naming the tool: a README line that describes another project, a project's own method that shares a library call's name in a way the arguments don't show, an import the import check can't see. Put the issue number in `source` and your name in `reviewed_by`.
3. **Close the issue** with the reason, when the claim holds up.

## The corrections file

`config/corrections.yml` holds reviewed corrections, one entry per claim or link. Its schema is `schema/corrections.schema.json`.

```yaml
corrections:
- id: quartz-frontend-readme-netcdf      # unique; the site refers to it
  kind: claim
  repo: https://github.com/openclimatefix/quartz-frontend
  commit: aa2fa62550eef5cef95324930e7561d191d835c3
  term: netcdf
  role: uses
  method: readme                          # optional: method, file, line narrow the match
  file: README.md
  action: remove                          # or: action: role, to: writes
  reason: The README line describes another repository (nowcasting_dataset) …
  source: tests/accuracy/claims-readme.yml#c-5a1d05e871   # or an issue number: 123
  reviewed_by: null                       # the person who confirmed it; null while nobody has

- id: andes-imports-pypowsybl
  kind: import                            # the import check of a direct link
  from: https://github.com/CURENT/andes   # the dependent (`from` in data/deplinks.json)
  dependency: https://github.com/powsybl/pypowsybl   # its `to`
  commit: eda5163c9ee8d19945a1dd5d1771fec5da608c27   # the dependent's commit
  imported: main                          # main, examples_or_tests or no
  evidence: {file: andes/shared.py, line: 103, text: "pypowsybl = LazyImport('import pypowsybl')"}
  reason: …
  source: docs/findings.md#accuracy-sample
  reviewed_by: null
```

| field | kinds | meaning |
|---|---|---|
| `id` | all | unique name, lower case with `-` |
| `kind` | all | `claim` or `import` |
| `commit` | all | the full commit the correction was checked at: the claim's, or the dependent's for an import |
| `repo`, `term`, `role` | claim | the claim as the extractor made it (`data/claims`) |
| `method`, `file`, `line` | claim, optional | narrow the match; `line` is the claim's evidence line |
| `action` | claim | `remove`, or `role` with `to`: the right role (a code claim stays `reads`, `writes`, `speaks` or `pulls`) |
| `from`, `dependency` | import | the direct link (`from` and `to` in `data/deplinks.json`) |
| `imported` | import | the right result: `main`, `examples_or_tests` or `no` |
| `evidence` | import, unless `imported: no` | the import line: `file`, `line`, `text` (≤180 chars), and `where` (`examples` or `tests`) outside main code |
| `reason` | all | why, checkable at the commit |
| `source` | all | an issue number in Plug Map's repository, or a pointer to a file in it, `path#item` (e.g. a verdict in `tests/accuracy/`) |
| `reviewed_by` | all | who confirmed it; `null` when no person has. An entry added from an issue is added by a maintainer, who fills this in; `null` is left for entries found by an AI agent's check |

**Where it applies.** `data/claims/` and `data/deplinks.json` keep the raw extraction, so the change log (`plugmap changes`) and the accuracy sample keep describing what the extractor produced, and a correction never hides an extractor error from the precision figures. The corrections are applied when the site data is built (`plugmap/aggregate.py` and `plugmap/report.py`), which `run`, `run --reextract` and `site` all do. A removed claim is left out of the tool and term pages, the links, the converters and the report; a claim whose role was corrected is shown with the right role and makes links by it. An import correction changes the link's import result in `links.json` and the report's import counts, not its tier.

**On the site.** A corrected claim or import line carries a small "corrected" note that links to the source; each tool page lists its corrections under "Corrections", with what changed, the reason, the source and who reviewed it. An entry with `reviewed_by: null` is shown as "found by an AI agent's check, not yet reviewed". The About page (`#/about/corrections`) explains the process.

**Stale entries.** An entry is pinned to its commit, so when a re-map reads the tool at another commit, or the extractor moves the claim's evidence to another line, it matches nothing. It is then not applied, the site build says so, and `python -m plugmap validate` fails until a person checks the claim at the new commit and updates `commit` (and `line`) or removes the entry. An import entry also fails validate when the import check comes to the same result by itself: remove it then.

**The first entries** come from the accuracy sample's known errors ([findings.md](findings.md#accuracy-sample)): an AI agent found them, and no person has confirmed them (`reviewed_by: null`).

| entry | why no general rule |
|---|---|
| quartz-frontend uses NetCDF, uses OSM (README) | the README lists related Open Climate Fix repositories, each with a description of its own I/O. A rule that skipped list items starting with a link would also skip the many READMEs that list what they use that way; it hasn't been measured. The same list also gives quartz-frontend a Zarr claim (from metoffice_ec2's description), outside the sample and not corrected |
| GasModels.jl reads MATPOWER (in tests) | `parse_file` on a `.m` file is GasModels' MATGAS format, which shares the function name, the extension and the syntax with MATPOWER. Only the `matgas` folder in its test paths tells them apart, so a rule would be about one project's layout |
| ANDES imports PyPowSyBl | the import is a string passed to a lazy-import helper, `LazyImport('import pypowsybl')`, which no import statement shows |

Errors in the sample left out of the file, and why:

| sample item | why no entry |
|---|---|
| PyBaMM writes JSON (`claims-code.yml#c-59dd6d9c13`) | fixed by a general rule instead: `.to_json(` counts as a write only when given a target (`vocab/core.yml`; measured in [trials/extraction-fixes.md](trials/extraction-fixes.md#after-the-second-sample)). PyBaMM does write JSON, so its claim stays, now citing the `json.dump` in `serialise.py` |
| biosteam uses YAML, NEMS uses vector GIS (`claims-dependency.yml`) | the dependency is declared but never imported. The general fix is an import check for dependency claims, as direct links already have, not an entry per tool |
| CCBlade.jl writes CSV in a docs script (`claims-code-nonmain.yml#c-0757db08e6`) | the verdict is `correct`; only whether it shows the tool's own interface is unclear |
| cited lines that aren't the I/O (`evidence_ok: false`: cellpy, HydroChrono, CIMpy, pandapower) | the claims are right; only the evidence line is weak, and the file corrects claims, not evidence lines |

