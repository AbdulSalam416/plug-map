"""datapackage.json: a Frictionless Data Package (v2) that describes every file in data/.

    python -m plugmap datapackage      # rewrite it from the files in data/

`run` and `changes --write` rewrite it too, and `python -m plugmap validate` fails when it
doesn't list exactly the files in data/. It is generated, so don't edit it by hand: change
PACKAGE or KINDS below.

Each JSON file is described as a JSON Data Resource (the Data Package "JSON Data Resources"
recipe): `schema` points to a JSON Schema in schema/, not a Table Schema, since the files aren't
tables. For the .jsonl claim files the schema describes each line.
"""
import json
import os

from .paths import DATA_DIR, ROOT, load_config, slugify
from .schema import DATA_FILES, data_files, schema_for

PATH = os.path.join(ROOT, "datapackage.json")

PACKAGE = {
    "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
    "name": "plug-map",
    "title": "Plug Map: which open-source sustainability tools share data formats",
    "description": (
        "Which data formats, protocols, standards, data sources and code ecosystems the tools in the "
        "OpenSustain.tech catalog read, write, speak, pull or use, one claim per line with its evidence "
        "(file and line of code, declared dependency, or README sentence) pinned to a commit; plus every "
        "declared dependency and the direct dependency links between tools. Plug Map shows shared formats, "
        "not verified compatibility.\n\n"
        "Cite the date each category's repositories were read: `read` in data/snapshots.json (`extracted` "
        "is when the claims were made from them). Field documentation: docs/claims.md. "
        "The data is CC BY 4.0, except fields that keep their source's licence: `stars` and `last_commit` "
        "in data/tools come from ecosyste.ms (CC BY-SA 4.0) through the catalog, and evidence quotes come "
        "from each tool's repository under its own licence. See LICENSE-DATA.md."),
    "homepage": "https://plug-map.onrender.com",
    "keywords": ["open source", "sustainability", "climate", "energy systems", "interoperability", "data formats",
                 "research software"],
    "licenses": [{"name": "CC-BY-4.0", "path": "https://creativecommons.org/licenses/by/4.0/",
                  "title": "Creative Commons Attribution 4.0 International"}],
    "sources": [{"title": "OpenSustain.tech catalog", "path": "https://opensustain.tech"}],
    "contributors": [{"title": "AbdulSalam416", "path": "https://github.com/AbdulSalam416", "roles": ["creator"]}],
}

# Per kind of file: resource name prefix, title and description ({name} is the category or date).
KINDS = {
    "claim.schema.json": ("claims", "Claims: {name}",
                          "One claim per line: tool, term, role (reads, writes, speaks, pulls, uses), method (code, "
                          "dependency, readme) and the evidence, pinned to a commit. The schema applies to each line."),
    "tools.schema.json": ("tools", "Tools: {name}",
                          "One record per catalog project in the category, including projects that couldn't be read. "
                          "`stars` and `last_commit` are CC BY-SA 4.0 (ecosyste.ms)."),
    "deps.schema.json": ("deps", "Dependencies: {name}",
                         "Every dependency and package name each tool that was read declares, with manifest, "
                         "registry and scope."),
    "deplinks.schema.json": ("deplinks", "Direct dependency links",
                             "Tool A declares tool B's package as a dependency, across every mapped category."),
    "snapshots.schema.json": ("snapshots", "Snapshot dates",
                              "Per category: when its repositories were read (`read`; cite this date) and when "
                              "its claims were extracted from them (`extracted`)."),
    "catalog_counts.schema.json": ("catalog-counts", "Catalog counts",
                                   "Number of catalog projects per category at the last catalog fetch."),
    "changes.schema.json": ("changes", "Changes in the re-map of {name}",
                            "What changed per tool between the previous snapshot and this one (named after the "
                            "read date; a re-extraction from the same commits adds `.extracted-<date>`)."),
    "accuracy.schema.json": ("accuracy", "Accuracy figures",
                             "Precision of claims and links per stratum on a fixed random sample, and how many "
                             "verdicts a person has confirmed. Method: docs/accuracy.md."),
}


def _category_names():
    try:
        return {slugify(c["name"]): c["name"] for c in load_config()["categories"]}
    except (OSError, KeyError):
        return {}


def build(data_dir=DATA_DIR):
    names = _category_names()
    resources = []
    for rel in data_files(data_dir):
        schema = schema_for(rel)
        if schema is None:
            continue  # validate reports it
        prefix, title, description = KINDS[schema]
        stem = os.path.splitext(os.path.basename(rel))[0]
        per_file = "*" in next(p for p, s in DATA_FILES if s == schema)  # one resource per category or date
        name = names.get(stem, stem)
        jsonl = rel.endswith(".jsonl")
        resources.append({
            "name": f"{prefix}-{stem}" if per_file else prefix,
            "title": title.format(name=name),
            "description": description,
            "path": f"data/{rel}",
            "format": "jsonl" if jsonl else "json",
            "mediatype": "application/jsonl" if jsonl else "application/json",
            "encoding": "utf-8",
            "schema": f"schema/{schema}",
        })
    return dict(PACKAGE, resources=resources)


def dumps(pkg):
    return json.dumps(pkg, indent=2, ensure_ascii=False) + "\n"


def write(data_dir=DATA_DIR, path=PATH):
    with open(path, "w", encoding="utf-8") as f:
        f.write(dumps(build(data_dir)))
    return path


def check(data_dir=DATA_DIR, path=PATH):
    """Problems (empty = in sync with data/)."""
    if not os.path.exists(path):
        return ["datapackage.json is missing: run `python -m plugmap datapackage`"]
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if text != dumps(build(data_dir)):
        return ["datapackage.json doesn't match the files in data/: run `python -m plugmap datapackage`"]
    return []
