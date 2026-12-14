"""Check data/ against the JSON Schemas in schema/, without a third-party library.

    python -m plugmap validate      # vocabulary, then every file in data/, then datapackage.json

The validator implements only the part of JSON Schema (draft 2020-12) that the schemas in
schema/ use, and refuses a schema that uses any other keyword, so a keyword can't be silently
ignored. Supported:

    type, enum, const, required, properties, additionalProperties, propertyNames, items,
    minItems, maxItems, pattern, minLength, maxLength, minimum, allOf, if/then/else,
    $ref (to "#/$defs/<name>" in the same file), $defs, boolean schemas;
    annotations ($schema, $id, $comment, title, description, examples) are ignored.

`pattern` uses Python's re.search; the schemas keep to the syntax ECMA-262 and Python share.
CI also checks the schemas and the data with the `jsonschema` package (requirements-dev.txt),
in tests/test_schema.py, which is skipped where that package isn't installed.
"""
import json
import os
import re

from .paths import DATA_DIR, ROOT

SCHEMA_DIR = os.path.join(ROOT, "schema")

# File in data/ (relative, glob-like) -> schema file. Every file in data/ must match one.
DATA_FILES = [
    ("claims/*.jsonl", "claim.schema.json"),  # the schema applies to each line
    ("tools/*.json", "tools.schema.json"),
    ("deps/*.json", "deps.schema.json"),
    ("deplinks.json", "deplinks.schema.json"),
    ("snapshots.json", "snapshots.schema.json"),
    ("catalog_counts.json", "catalog_counts.schema.json"),
    ("changes/*.json", "changes.schema.json"),
    ("accuracy.json", "accuracy.schema.json"),
]

ANNOTATIONS = {"$schema", "$id", "$comment", "title", "description", "examples", "$defs"}
KEYWORDS = ANNOTATIONS | {
    "type", "enum", "const", "required", "properties", "additionalProperties", "propertyNames", "items",
    "minItems", "maxItems", "pattern", "minLength", "maxLength", "minimum", "allOf", "if", "then", "else", "$ref"}
TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


class SchemaError(Exception):
    """The schema itself uses something this validator doesn't implement."""


def _equal(a, b):
    """JSON equality: true is not 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    return a == b


class Validator:
    def __init__(self, schema):
        self.root = schema
        self._check(schema, "#")

    def _check(self, s, where):
        if isinstance(s, bool):
            return
        if not isinstance(s, dict):
            raise SchemaError(f"{where}: a schema must be an object or a boolean")
        unknown = set(s) - KEYWORDS
        if unknown:
            raise SchemaError(f"{where}: unsupported keyword(s) {sorted(unknown)}")
        for t in [s["type"]] if isinstance(s.get("type"), str) else s.get("type", []):
            if t not in TYPES:
                raise SchemaError(f"{where}: unknown type {t!r}")
        if "pattern" in s:
            re.compile(s["pattern"])
        if "$ref" in s and not re.fullmatch(r"#/\$defs/[A-Za-z0-9_]+", s["$ref"]):
            raise SchemaError(f"{where}: only local refs (#/$defs/<name>) are supported, got {s['$ref']}")
        for k in ("additionalProperties", "propertyNames", "items", "if", "then", "else"):
            if k in s:
                self._check(s[k], f"{where}/{k}")
        for group in ("properties", "$defs"):
            for name, sub in s.get(group, {}).items():
                self._check(sub, f"{where}/{group}/{name}")
        for i, sub in enumerate(s.get("allOf", [])):
            self._check(sub, f"{where}/allOf/{i}")

    def errors(self, value, schema=None, path="$"):
        """Every problem, as 'path: message' strings (empty if valid)."""
        return list(self._errors(value, self.root if schema is None else schema, path))

    def _errors(self, v, s, path):
        if s is True:
            return
        if s is False:
            yield f"{path}: not allowed here"
            return
        if "$ref" in s:
            yield from self._errors(v, self.root["$defs"][s["$ref"].rsplit("/", 1)[1]], path)
        if "type" in s:
            types = [s["type"]] if isinstance(s["type"], str) else s["type"]
            if not any(TYPES[t](v) for t in types):
                yield f"{path}: expected {' or '.join(types)}, got {json.dumps(v)[:60]}"
                return
        if "enum" in s and not any(_equal(v, e) for e in s["enum"]):
            yield f"{path}: {json.dumps(v)[:60]} is not one of {s['enum']}"
        if "const" in s and not _equal(v, s["const"]):
            yield f"{path}: must be {json.dumps(s['const'])}"
        if isinstance(v, str):
            if "pattern" in s and not re.search(s["pattern"], v):
                yield f"{path}: {json.dumps(v)[:60]} doesn't match {s['pattern']}"
            if len(v) < s.get("minLength", 0):
                yield f"{path}: shorter than {s['minLength']} characters"
            if "maxLength" in s and len(v) > s["maxLength"]:
                yield f"{path}: longer than {s['maxLength']} characters"
        if TYPES["number"](v) and "minimum" in s and v < s["minimum"]:
            yield f"{path}: less than {s['minimum']}"
        if isinstance(v, list):
            if len(v) < s.get("minItems", 0):
                yield f"{path}: fewer than {s['minItems']} items"
            if "maxItems" in s and len(v) > s["maxItems"]:
                yield f"{path}: more than {s['maxItems']} items"
            if "items" in s:
                for i, item in enumerate(v):
                    yield from self._errors(item, s["items"], f"{path}[{i}]")
        if isinstance(v, dict):
            for k in s.get("required", []):
                if k not in v:
                    yield f"{path}: missing {k}"
            props = s.get("properties", {})
            for k, item in v.items():
                if k in props:
                    yield from self._errors(item, props[k], f"{path}.{k}")
                elif "additionalProperties" in s:
                    if s["additionalProperties"] is False:
                        yield f"{path}: unexpected field {k}"
                    else:
                        yield from self._errors(item, s["additionalProperties"], f"{path}.{k}")
                if "propertyNames" in s:
                    for e in self._errors(k, s["propertyNames"], f"{path} key {json.dumps(k)}"):
                        yield e
        for sub in s.get("allOf", []):
            yield from self._errors(v, sub, path)
        if "if" in s:
            if not list(self._errors(v, s["if"], path)):
                yield from self._errors(v, s.get("then", True), path)
            else:
                yield from self._errors(v, s.get("else", True), path)


def load_schema(name):
    with open(os.path.join(SCHEMA_DIR, name), encoding="utf-8") as f:
        return json.load(f)


def schema_for(rel):
    """The schema file for a path relative to data/, or None."""
    for pattern, name in DATA_FILES:
        regex = "^" + re.escape(pattern).replace(r"\*", "[^/]+") + "$"
        if re.match(regex, rel):
            return name
    return None


def data_files(data_dir):
    """Every file under data_dir, relative, with / separators, sorted."""
    out = []
    for dirpath, dirnames, filenames in os.walk(data_dir):
        dirnames.sort()
        for f in sorted(filenames):
            if f.startswith("."):
                continue
            out.append(os.path.relpath(os.path.join(dirpath, f), data_dir).replace(os.sep, "/"))
    return sorted(out)


def validate_data(data_dir=DATA_DIR, max_per_file=20):
    """Problems in data_dir (empty = valid): each file against its schema, plus a few checks
    across files that a per-file schema can't express."""
    problems, validators = [], {}
    files = data_files(data_dir)
    for rel in files:
        name = schema_for(rel)
        if name is None:
            problems.append(f"data/{rel}: no schema describes this file (add it to DATA_FILES in plugmap/schema.py)")
            continue
        if name not in validators:
            validators[name] = Validator(load_schema(name))
        v = validators[name]
        found = []
        with open(os.path.join(data_dir, rel), encoding="utf-8") as f:
            try:
                if rel.endswith(".jsonl"):
                    for n, line in enumerate(f, 1):
                        if line.strip():
                            found += v.errors(json.loads(line), path=f"line {n}")
                        else:
                            found.append(f"line {n}: empty line")
                else:
                    found += v.errors(json.load(f))
            except json.JSONDecodeError as e:
                found.append(f"not valid JSON ({e})")
        problems += [f"data/{rel}: {p}" for p in found[:max_per_file]]
        if len(found) > max_per_file:
            problems.append(f"data/{rel}: … and {len(found) - max_per_file} more")
    # Across files: every mapped category has its tools, claims and snapshot date.
    snaps = {}
    if "snapshots.json" in files:
        with open(os.path.join(data_dir, "snapshots.json"), encoding="utf-8") as f:
            snaps = json.load(f)
    claims = {r[len("claims/"):-len(".jsonl")] for r in files if schema_for(r) == "claim.schema.json"}
    tools = {r[len("tools/"):-len(".json")] for r in files if schema_for(r) == "tools.schema.json"}
    for slug in sorted(claims ^ tools):
        problems.append(f"data/: {slug} has {'claims but no tools' if slug in claims else 'tools but no claims'} file")
    for slug in sorted((claims | tools) - set(snaps)):
        problems.append(f"data/snapshots.json: no date for {slug}")
    problems += _check_dates(data_dir, snaps, tools)
    return problems


def _check_dates(data_dir, snaps, slugs):
    """Read dates agree: read_from <= read <= extracted, and where the tools record `read_on`,
    `read` and `read_from` are its latest and earliest value."""
    problems = []
    for slug, s in sorted(snaps.items()):
        if not isinstance(s, dict) or not all(isinstance(s.get(k), str) for k in ("read", "read_from", "extracted")):
            continue  # the schema reports it
        if not s["read_from"] <= s["read"] <= s["extracted"]:
            problems.append(f"data/snapshots.json: {slug}: expected read_from <= read <= extracted")
        if slug not in slugs:
            continue
        with open(os.path.join(data_dir, "tools", slug + ".json"), encoding="utf-8") as f:
            try:
                tools = [t for t in json.load(f) if isinstance(t, dict) and t.get("read")]
            except json.JSONDecodeError:
                continue
        days = sorted(t["read_on"] for t in tools if isinstance(t.get("read_on"), str))
        if days and len(days) == len(tools) and (days[0], days[-1]) != (s["read_from"], s["read"]):
            problems.append(f"data/snapshots.json: {slug}: read_from/read should be {days[0]}/{days[-1]}, "
                            f"the earliest and latest read_on in data/tools/{slug}.json")
    return problems
