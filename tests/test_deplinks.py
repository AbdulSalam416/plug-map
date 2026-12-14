"""Dependency records and direct tool-to-tool links. Cached clones are replaced by the fixture
repository plus a fake .git folder, so no network and no git process are needed."""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from plugmap import deplinks, harvest
from plugmap.extract import deps
from plugmap.harvest import top_files
from plugmap.purl import declared_names, purl_for
from plugmap.vocab import Vocabulary, pack_names

REPO = os.path.join(os.path.dirname(__file__), "fixtures", "deps_repo")
COMMIT = "a" * 40


class ManifestAttributionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = deps.manifest_deps(REPO, top_files(REPO))
        cls.by = {(r["file"], r["registry"], r["written"]): r for r in cls.rows}

    def test_each_name_keeps_its_manifest_and_registry(self):
        self.assertIn(("requirements.txt", "pypi", "Grid_Tool.Core"), self.by)
        self.assertIn(("environment.yml", "conda", "solar-lib"), self.by)
        self.assertIn(("environment.yml", "pypi", "Wind_Lib"), self.by, "listed under - pip:")
        self.assertIn(("environment.yml", "conda", "numpy"), self.by, "the pip list has ended")
        self.assertIn(("Project.toml", "julia", "PowerCore"), self.by)
        self.assertIn(("package.json", "npm", "@scope/viz"), self.by)
        self.assertEqual(self.by[("requirements.txt", "pypi", "Grid_Tool.Core")]["name"], "grid-tool.core",
                         "name is normalized as for claims")

    def test_claims_see_the_same_names(self):
        self.assertEqual(deps.dependencies(REPO, top_files(REPO)), {r["name"] for r in self.rows})
        self.assertEqual(deps.conda_env(deps.read_text(os.path.join(REPO, "environment.yml"))),
                         {"solar-lib", "wind-lib", "numpy"})

    def test_declared_names(self):
        d = {x["registry"]: x for x in declared_names(REPO, top_files(REPO))}
        self.assertEqual((d["julia"]["name"], d["julia"]["uuid"]), ("FlowModels", "11111111-2222-3333-4444-555555555555"))
        self.assertIsNone(d["julia"]["purl"], "Julia names are for matching only")
        self.assertTrue(d["npm"]["private"])
        self.assertEqual(purl_for(REPO, top_files(REPO), "https://github.com/x/y"),
                         ("pkg:npm/dashboard", "declared in package.json"), "the PURL is unchanged")


def record(repo, declares=(), deps_=(), commit=COMMIT):
    return {"name": repo, "repo": repo, "commit": commit, "purl": None,
            "declares": [dict(d) for d in declares], "deps": [dict(d) for d in deps_]}


class MatchTest(unittest.TestCase):
    def test_normalization_per_registry(self):
        self.assertEqual(deplinks.normalize("pypi", "Grid_Tool.Core"), "grid-tool-core")
        self.assertEqual(deplinks.normalize("cargo", "Grid_Tool"), "grid-tool")
        self.assertEqual(deplinks.normalize("julia", "PowerCore"), "PowerCore", "Julia names are compared as written")
        self.assertNotEqual(deplinks.normalize("julia", "powercore"), deplinks.normalize("julia", "PowerCore"))

    def test_same_registry_only(self):
        a = record("A", deps_=[{"registry": "pypi", "name": "grid-tool-core", "file": "requirements.txt"},
                               {"registry": "conda", "name": "solarlib", "file": "environment.yml"}])
        b = record("B", declares=[{"registry": "pypi", "name": "Grid_Tool.Core", "file": "pyproject.toml"}])
        c = record("C", declares=[{"registry": "pypi", "name": "solarlib", "file": "setup.py"}])
        found = deplinks.links([a, b, c])
        self.assertEqual([(x["from"], x["to"]) for x in found], [("A", "B")],
                         "a conda package is not matched to a PyPI name")
        x = found[0]
        self.assertEqual((x["commit"], x["declared_in"]), (COMMIT, "pyproject.toml"))
        self.assertEqual(x["evidence"], [{"registry": "pypi", "name": "grid-tool-core", "file": "requirements.txt"}])

    def test_no_self_links(self):
        a = record("A", declares=[{"registry": "pypi", "name": "a-tool", "file": "pyproject.toml"}],
                   deps_=[{"registry": "pypi", "name": "a_tool", "file": "pyproject.toml"}])
        self.assertEqual(deplinks.links([a]), [])

    def test_julia_uuid_must_agree(self):
        b = record("B", declares=[{"registry": "julia", "name": "PowerCore", "file": "Project.toml", "uuid": "u1"}])
        same = record("A1", deps_=[{"registry": "julia", "name": "PowerCore", "file": "Project.toml", "uuid": "u1"}])
        other = record("A2", deps_=[{"registry": "julia", "name": "PowerCore", "file": "Project.toml", "uuid": "u2"}])
        found = deplinks.links([b, same, other])
        self.assertEqual([(x["from"], x["to"]) for x in found], [("A1", "B")])
        self.assertTrue(found[0]["evidence"][0]["uuid"])

    def test_private_names_and_shared_names(self):
        a = record("A", deps_=[{"registry": "npm", "name": "app", "file": "package.json"},
                               {"registry": "pypi", "name": "pv-x", "file": "setup.py"}])
        p = record("P", declares=[{"registry": "npm", "name": "app", "file": "package.json", "private": True}])
        x1 = record("X1", declares=[{"registry": "pypi", "name": "PV_X", "file": "setup.py"},
                                    {"registry": "pypi", "name": "pv-x", "file": "pyproject.toml"}])
        x2 = record("X2", declares=[{"registry": "pypi", "name": "pv_x", "file": "setup.py"}])
        found = deplinks.links([a, p, x1, x2])
        self.assertEqual([(x["to"], x.get("shared_name")) for x in found], [("X1", 2), ("X2", 2)],
                         "two tools declare pv-x (one of them twice); none can publish 'app'")

    def test_vocabulary_terms_are_flagged(self):
        vocab = Vocabulary(pack_names())
        term_dep = next(d for d, ts in vocab.dep_index.items() if any(not w for _, w in ts))
        a = record("A", deps_=[{"registry": "pypi", "name": term_dep, "file": "requirements.txt"}])
        b = record("B", declares=[{"registry": "pypi", "name": term_dep, "file": "pyproject.toml"}])
        found = deplinks.links([a, b], vocab)
        self.assertTrue(found[0]["terms"])

    def test_dumps_is_json(self):
        obj = {"tools": [record("A", deps_=[{"registry": "pypi", "name": "x{y}", "file": "a b.txt"}])], "t": ["a", "b"]}
        text = deplinks.dumps(obj)
        self.assertEqual(json.loads(text), obj)
        self.assertIn('["a", "b"]', text)


class CaptureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.clone = os.path.join(self.tmp, "clone")
        shutil.copytree(REPO, self.clone)
        os.makedirs(os.path.join(self.clone, ".git", "refs", "heads"))
        self.patch = mock.patch.object(harvest, "repo_dir", lambda url: self.clone)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        shutil.rmtree(self.tmp)

    def git(self, name, text):
        with open(os.path.join(self.clone, ".git", name), "w") as f:
            f.write(text)

    def tool(self, commit=COMMIT):
        return {"name": "flow", "repo": "https://github.com/x/flow", "commit": commit, "purl": "pkg:github/x/flow"}

    def test_head_is_read_from_refs_and_packed_refs(self):
        self.git("HEAD", "ref: refs/heads/main\n")
        self.git("packed-refs", f"# pack-refs with: peeled\n{COMMIT} refs/heads/main\n")
        self.assertEqual(harvest.read_head(self.clone), COMMIT)
        self.git(os.path.join("refs", "heads", "main"), "b" * 40 + "\n")
        self.assertEqual(harvest.read_head(self.clone), "b" * 40, "a loose ref wins over packed-refs")
        self.git("HEAD", "c" * 40 + "\n")
        self.assertEqual(harvest.read_head(self.clone), "c" * 40, "detached HEAD")

    def test_commit_mismatch_is_skipped(self):
        self.git("HEAD", "b" * 40 + "\n")
        rec = deplinks.capture_tool(self.tool())
        self.assertIn("not the recorded commit", rec["skipped"])
        self.assertNotIn("deps", rec)

    def test_capture_at_the_recorded_commit(self):
        self.git("HEAD", COMMIT + "\n")
        rec = deplinks.capture_tool(self.tool())
        self.assertNotIn("skipped", rec)
        row = next(d for d in rec["deps"] if d["name"] == "PowerCore")
        self.assertEqual(row, {"registry": "julia", "name": "PowerCore", "file": "Project.toml",
                               "uuid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"})
        self.assertIn({"registry": "pypi", "name": "Wind_Lib", "file": "environment.yml"}, rec["deps"])
        self.assertTrue(all("purl" not in d for d in rec["declares"]))


if __name__ == "__main__":
    unittest.main()
