"""The JSON Schemas in schema/, the built-in validator, and datapackage.json.

The last class checks the schemas and the validator against the `jsonschema` package
(requirements-dev.txt); CI installs it, and the class is skipped where it isn't installed."""
import copy
import json
import os
import re
import shutil
import tempfile
import unittest

from plugmap import changes, datapackage, schema
from plugmap.paths import DATA_DIR, ROOT

try:
    import jsonschema
except ImportError:  # dev-only dependency
    jsonschema = None

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "changes")
SCHEMAS = sorted(f for f in os.listdir(schema.SCHEMA_DIR) if f.endswith(".schema.json"))

CODE = {"term": "netcdf", "role": "writes", "method": "code", "weak": False, "count": 2,
        "evidence": "self.ds.to_netcdf(_path)", "file": "pypsa/network/io.py", "line": 1299, "where": "main",
        "tool": "pkg:pypi/pypsa", "repo": "https://github.com/PyPSA/PyPSA", "layer": "core", "commit": "6" * 40}
DEP = {"term": "netcdf", "role": "uses", "method": "dependency", "weak": True, "evidence": "declares dependency xarray",
       "tool": None, "repo": "https://gitee.com/x/y", "layer": "core", "commit": "6" * 40}
README = {"term": "cim", "role": "uses", "method": "readme", "weak": False, "evidence": "Supports CIM.",
          "file": "README.md", "tool": "pkg:github/x/y", "repo": "https://github.com/x/y", "layer": "energy",
          "commit": "6" * 40}

# Claims the schema must reject, and why.
BAD_CLAIMS = [
    (dict(CODE, role="uses"), "code claims have a direction"),
    ({k: v for k, v in CODE.items() if k != "line"}, "code claims have a line"),
    (dict(CODE, where="docs"), "where is main, examples or tests"),
    (dict(CODE, line=0), "lines are 1-based"),
    (dict(CODE, count=True), "true is not an integer"),
    (dict(CODE, commit="abc123"), "a full commit hash"),
    (dict(CODE, evidence="x" * 181), "code evidence is at most 180 characters"),
    (dict(CODE, profile=["cf:air_temperature"], term="csv"), "profiles only for NetCDF, Zarr and HDF5"),
    (dict(CODE, extra=1), "no undocumented fields"),
    (dict(README, role="reads"), "README claims are 'uses'"),
    ({k: v for k, v in README.items() if k != "file"}, "README claims have a file"),
    (dict(README, weak=True), "only dependencies are weak"),
    (dict(DEP, line=3), "dependency claims have no line"),
    (dict(DEP, file="requirements.txt"), "dependency claims have no file"),
    (dict(DEP, method="ai"), "method is code, dependency or readme"),
    ({k: v for k, v in DEP.items() if k != "tool"}, "tool is always there (null when unknown)"),
]


def validator(name):
    return schema.Validator(schema.load_schema(name))


class ClaimSchemaTest(unittest.TestCase):
    def test_documented_examples_are_valid(self):
        v = validator("claim.schema.json")
        for claim in (CODE, DEP, README, dict(CODE, profile=["cf:air_temperature", "era5:t2m"])):
            self.assertEqual(v.errors(claim), [], claim)

    def test_rejects(self):
        v = validator("claim.schema.json")
        for claim, why in BAD_CLAIMS:
            self.assertTrue(v.errors(claim), why)


class OtherSchemasTest(unittest.TestCase):
    def test_tool_record_read_or_not(self):
        v = validator("tools.schema.json")
        with open(os.path.join(FIXTURES, "after", "tools", "renewable-energy.json"), encoding="utf-8") as f:
            tools = json.load(f)
        self.assertEqual(v.errors(tools), [])
        read = next(t for t in tools if t["read"])
        self.assertTrue(v.errors([dict(read, commit=None)]), "a tool that was read has a commit")
        self.assertTrue(v.errors([dict(read, read=False)]), "a tool that wasn't read has an error and no commit")
        self.assertEqual(v.errors([dict(read, warning="partial checkout")]), [], "warning is optional")
        self.assertTrue(v.errors([{k: x for k, x in read.items() if k != "purl_basis"}]))

    def test_deps_record(self):
        v = validator("deps.schema.json")
        tool = {"name": "x", "repo": "https://github.com/x/y", "commit": "a" * 40, "purl": "pkg:pypi/x",
                "declares": [{"registry": "julia", "name": "X", "file": "Project.toml",
                              "uuid": "11111111-2222-3333-4444-555555555555"}],
                "deps": [{"registry": "pypi", "name": "pytest", "file": "pyproject.toml", "scope": "dev", "extra": "test"}]}
        self.assertEqual(v.errors({"category": "Energy Storage", "tools": [tool]}), [])
        skipped = {k: tool[k] for k in ("name", "repo", "commit", "purl")}
        self.assertEqual(v.errors({"category": "c", "tools": [dict(skipped, skipped="no cached clone")]}), [])
        self.assertTrue(v.errors({"category": "c", "tools": [skipped]}), "recorded tools have declares and deps")
        self.assertTrue(v.errors({"category": "c", "tools": [dict(tool, skipped="no cached clone")]}),
                        "a skipped tool has no deps")
        bad = copy.deepcopy(tool)
        bad["deps"][0]["registry"] = "pip"
        self.assertTrue(v.errors({"category": "c", "tools": [bad]}))
        bad["deps"][0].update(registry="pypi", scope="test")
        self.assertTrue(v.errors({"category": "c", "tools": [bad]}))

    def test_snapshots(self):
        v = validator("snapshots.schema.json")
        day = {"read": "2026-10-11", "read_from": "2026-10-11", "extracted": "2026-10-11"}
        self.assertEqual(v.errors({"energy-storage": day}), [])
        self.assertEqual(v.errors({"energy-storage": dict(day, extracted="2026-12-20", extractor="0123456789ab")}), [])
        self.assertTrue(v.errors({"Energy Storage": day}))
        self.assertTrue(v.errors({"energy-storage": dict(day, read="11.10.2026")}))
        self.assertTrue(v.errors({"energy-storage": {"read": "2026-10-11"}}), "all three dates")
        self.assertTrue(v.errors({"energy-storage": dict(day, extractor="v1")}))
        self.assertTrue(v.errors({"energy-storage": "2026-10-11"}), "the older format is read, not written")

    def test_snapshot_dates_agree(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        os.makedirs(os.path.join(tmp, "tools"))
        os.makedirs(os.path.join(tmp, "claims"))
        tool = {"name": "x", "repo": "https://github.com/x/y", "category": "c", "sub_category": "s", "description": "",
                "stars": 0, "last_commit": "", "read": True, "error": None, "commit": "a" * 40, "source_files": 0,
                "purl": None, "purl_basis": None}
        with open(os.path.join(tmp, "tools", "c.json"), "w", encoding="utf-8") as f:
            json.dump([dict(tool, read_on="2026-10-11"), dict(tool, read_on="2026-12-01")], f)
        open(os.path.join(tmp, "claims", "c.jsonl"), "w").close()

        def problems(entry):
            with open(os.path.join(tmp, "snapshots.json"), "w", encoding="utf-8") as f:
                json.dump({"c": entry}, f)
            return [p for p in schema.validate_data(tmp) if "snapshots.json" in p]

        good = {"read": "2026-12-01", "read_from": "2026-10-11", "extracted": "2026-12-20"}
        self.assertEqual(problems(good), [])
        self.assertTrue(problems(dict(good, read_from="2026-12-01")), "read_from is the earliest read_on")
        self.assertTrue(problems(dict(good, extracted="2026-11-01")), "claims can't be extracted before the read")

    def test_changes_output_matches_its_schema(self):
        rec = changes.compare(changes.load(changes.DirSource(os.path.join(FIXTURES, "before"))),
                              changes.load(changes.DirSource(os.path.join(FIXTURES, "after"))))
        v = validator("changes.schema.json")
        self.assertEqual(v.errors(rec), [])
        rec["summary"]["links"] = None
        self.assertEqual(v.errors(rec), [], "links not compared")
        rec["tools"][0]["read"] = "gone"
        self.assertTrue(v.errors(rec))


class ValidatorTest(unittest.TestCase):
    def test_refuses_keywords_it_does_not_implement(self):
        for s in ({"type": "object", "oneOf": [{}]}, {"format": "date"}, {"$ref": "other.json#/x"},
                  {"properties": {"a": {"anyOf": []}}}):
            with self.assertRaises(schema.SchemaError, msg=s):
                schema.Validator(s)

    def test_keywords(self):
        v = schema.Validator({"type": "object", "required": ["a"], "additionalProperties": {"type": "integer"},
                              "propertyNames": {"pattern": "^[a-z]+$"},
                              "properties": {"a": {"type": "array", "items": {"enum": [1, "x"]}, "minItems": 1}}})
        self.assertEqual(v.errors({"a": [1, "x"], "b": 2}), [])
        self.assertEqual(len(v.errors({"a": [True], "B": 1.5})), 3, "true is not 1; bad key; not an integer")
        self.assertEqual(v.errors({"a": []}), ["$.a: fewer than 1 items"])

    def test_every_file_needs_a_schema(self):
        tmp = tempfile.mkdtemp()
        try:
            shutil.copytree(os.path.join(FIXTURES, "after"), os.path.join(tmp, "data"))
            data = os.path.join(tmp, "data")
            self.assertEqual(schema.validate_data(data), [])
            with open(os.path.join(data, "notes.txt"), "w") as f:
                f.write("x")
            os.remove(os.path.join(data, "tools", "energy-storage.json"))
            with open(os.path.join(data, "claims", "energy-storage.jsonl"), "a") as f:
                f.write("\n")
            problems = "\n".join(schema.validate_data(data))
            self.assertIn("data/notes.txt: no schema describes this file", problems)
            self.assertIn("energy-storage has claims but no tools file", problems)
            self.assertIn("data/claims/energy-storage.jsonl: line 2: empty line", problems)
        finally:
            shutil.rmtree(tmp)


class CommittedDataTest(unittest.TestCase):
    def test_data_is_valid(self):
        self.assertEqual(schema.validate_data(DATA_DIR), [])

    def test_fixtures_are_valid(self):
        """The changes fixtures look like real data, so the changelog is tested on the real format."""
        for side in ("before", "after"):
            self.assertEqual(schema.validate_data(os.path.join(FIXTURES, side)), [], side)

    def test_datapackage_lists_every_file(self):
        self.assertEqual(datapackage.check(), [], "run `python -m plugmap datapackage`")
        with open(datapackage.PATH, encoding="utf-8") as f:
            pkg = json.load(f)
        self.assertEqual(pkg["$schema"], "https://datapackage.org/profiles/2.0/datapackage.json")
        self.assertEqual([x["name"] for x in pkg["licenses"]], ["CC-BY-4.0"])
        names = [r["name"] for r in pkg["resources"]]
        self.assertEqual(len(names), len(set(names)), "resource names are unique")
        self.assertTrue(all(re.fullmatch(r"[a-z0-9._-]+", n) for n in names))
        self.assertEqual(sorted(r["path"] for r in pkg["resources"]),
                         ["data/" + f for f in schema.data_files(DATA_DIR)])
        for r in pkg["resources"]:
            self.assertTrue(os.path.isfile(os.path.join(ROOT, r["schema"])), r["schema"])
        claims = next(r for r in pkg["resources"] if r["name"] == "claims-renewable-energy")
        self.assertEqual((claims["format"], claims["title"]), ("jsonl", "Claims: Renewable Energy"))


@unittest.skipIf(jsonschema is None, "jsonschema is not installed (pip install -r requirements-dev.txt)")
class JsonschemaCrossCheckTest(unittest.TestCase):
    """The schemas are valid draft 2020-12, and the reference implementation agrees with ours."""

    def reference(self, name):
        return jsonschema.Draft202012Validator(schema.load_schema(name))

    def test_schemas_are_valid_2020_12(self):
        for name in SCHEMAS:
            s = schema.load_schema(name)
            self.assertEqual(s["$schema"], "https://json-schema.org/draft/2020-12/schema", name)
            jsonschema.Draft202012Validator.check_schema(s)

    def test_same_verdicts_on_claims(self):
        ref = self.reference("claim.schema.json")
        for claim in (CODE, DEP, README):
            self.assertEqual(list(ref.iter_errors(claim)), [])
        for claim, why in BAD_CLAIMS:
            self.assertTrue(list(ref.iter_errors(claim)), why)

    def test_committed_data(self):
        for rel in schema.data_files(DATA_DIR):
            ref = self.reference(schema.schema_for(rel))
            with open(os.path.join(DATA_DIR, rel), encoding="utf-8") as f:
                docs = [json.loads(line) for line in f] if rel.endswith(".jsonl") else [json.load(f)]
            for doc in docs:
                errors = list(ref.iter_errors(doc))
                self.assertEqual(errors, [], f"data/{rel}: {errors[:1]}")

    def test_changes_output(self):
        rec = changes.compare(changes.load(changes.DirSource(os.path.join(FIXTURES, "before"))),
                              changes.load(changes.DirSource(os.path.join(FIXTURES, "after"))))
        self.assertEqual(list(self.reference("changes.schema.json").iter_errors(rec)), [])


if __name__ == "__main__":
    unittest.main()
