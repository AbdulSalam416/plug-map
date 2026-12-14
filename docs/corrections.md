# Corrections

Anyone can report a wrong claim or a missing plug through a GitHub issue form in `.github/ISSUE_TEMPLATE/`. An issue is a report for a maintainer to review. It changes nothing by itself: if the report holds up, a maintainer fixes the vocabulary or the extraction rules, and the map changes on the next re-run. The issue stays as the record of why.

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

A maintainer checks the evidence at the pinned commit, then either fixes the cause (a pattern in `vocab/*.yml`, a dependency hint, an extraction rule) and links the commit or pull request in the issue, or closes it with the reason. Fixes reach the map on the next re-run (see [deploy.md](deploy.md)).
