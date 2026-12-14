# Deploying the site

The site is the `site/` folder: `index.html`, `app.js`, `styles.css` and `data/*.json`. It needs no build step and no server code, so any static host works.

## Locally

```bash
python -m plugmap serve            # http://localhost:8080
```

Browsers won't load the data from `file://`, so serve the folder instead of double-clicking `index.html`. Any static server works, e.g. `python3 -m http.server -d site 8080`.

## Render

1. Push the repository to GitHub (see the README).
2. In Render: **New → Blueprint**, then select the repository. Render reads `render.yaml` and creates a static site that publishes `./site`.
3. Each push to the default branch redeploys.

Without the Blueprint: **New → Static Site**, leave the build command empty, and set the publish directory to `site`.

## GitHub Pages

`.github/workflows/pages.yml` publishes the `site/` folder on every push to `main` (or on demand from the Actions tab).

One-time setup: Settings → Pages → Build and deployment → Source: **GitHub Actions**.

The site uses relative paths and hash routing, so it works at the project URL (`https://<user>.github.io/plug-map/`) without changes. GitHub Pages doesn't allow custom headers; the `?v=` query on `styles.css` and `app.js` in `index.html` is what keeps browsers from pairing new HTML with an old cached script, so bump it when either file changes.

## Updating the data

### Monthly, as a pull request

`.github/workflows/remap.yml` re-maps every category with a vocabulary pack on the 1st of each month (and on demand: Actions → remap → Run workflow). It:

1. runs `python -m plugmap run --all --refresh`, then `python -m plugmap site`. `run` also records each tool's dependencies at the commit it just read (`data/deps/`) and rebuilds `data/deplinks.json`, so the dependency data moves with the claims. The runner has no `cache/`, so every repository is cloned fresh: about 530 clones and 1 GB. Locally that takes 10–20 minutes; the time on a GitHub runner hasn't been measured yet, and the job times out after 2 hours;
2. opens a pull request from a branch `remap/<date>` with the changes to `data/` and `site/data/`. It never pushes to `main`;
3. writes a per-category table into the pull request (when the repositories were read, when the claims were extracted, tools read, claims, read/write claims in the tools' own code, each before → after), made by `python -m plugmap.remap_summary <before> <after>`, and the top changes per tool (capped in length), made by `python -m plugmap changes <before> data --write`, which also commits every change per tool as `data/changes/<read date>.json` (see [claims.md](claims.md#datachangesdatejson)). The body lists what to check before merging; a sharp drop in tools read usually means clones failed, not that tools went away.

It needs no API key: the AI step isn't run. It uses only `GITHUB_TOKEN`, with `contents: write` and `pull-requests: write`.

One-time setup: Settings → Actions → General → Workflow permissions → tick **Allow GitHub Actions to create and approve pull requests**. Without it the run fails at the last step.

GitHub doesn't start other workflows for events made with `GITHUB_TOKEN`, so CI doesn't run on the pull request by itself. Close and reopen the pull request to run the checks before merging. Merging it publishes the new data through the usual push to `main`.

### By hand

The pipeline also runs on your machine; it needs `cache/` and network access to clone repositories:

```bash
python -m plugmap run --all        # or --category "…"
python -m plugmap changes --from-git HEAD   # what changed per tool against the committed data
python -m plugmap serve            # check
python -m plugmap validate         # data/ against schema/, datapackage.json in sync
git add data site/data vocab datapackage.json
git commit -m "Refresh map"
git push                           # the host redeploys
```

CI checks that `site/data` is in sync with `data/`. If it fails, run `python -m plugmap site` and commit.

`run` without `--refresh` reuses the cached clones. Tools whose clone is still at the recorded commit keep the date that commit was obtained, so `read` in `data/snapshots.json` (the date people cite) only moves for repositories actually cloned in the run; `extracted` is always the day of the run. See [claims.md](claims.md#datasnapshotsjson).

### Extracting again at the same commits

After a fix to the vocabulary or the extractors, make the claims again from exactly the commits already recorded, without reading any repository again:

```bash
cp -r data /tmp/data-before                         # to compare afterwards
python -m plugmap run --all --reextract             # or --category "…"
python -m plugmap changes /tmp/data-before data --write   # data/changes/<read date>.extracted-<today>.json
python -m plugmap validate
```

`--reextract` clones and fetches nothing, not even the catalog (it uses `cache/catalog`). Before writing anything it checks every category: each tool read before must have a cached clone whose `.git/HEAD` is the recorded commit. If one is missing or at another commit, or the catalog lists a tool that was never mapped, it stops, lists those tools and writes nothing; then either restore the clones or re-map with a plain `run` (which reads those repositories again and gives them a new `read_on`). Tools that couldn't be read before stay unread with their recorded error. The sparse checkout of an older clone isn't updated, since that would download files; such tools get a `warning`. The run keeps `read` and `read_from`, sets `extracted` to today and records `extractor`; it also rewrites `data/deps/`, `data/deplinks.json`, `datapackage.json` and `site/data/` as a normal `run` does.

## Size

The three energy categories produce about 660 KB of JSON, plus about 230 KB for `links.json` (about 40 KB gzipped). Every mapped category file is loaded at start, because upstream and downstream span categories. Links are already computed in Python (`plugmap/links.py`); once the whole catalog is mapped (roughly 5 MB), consider loading category files on demand.
