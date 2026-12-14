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


def scopes(items):
    """{written name: [(scope, extra), ...]} from a parser's .names output."""
    out = {}
    for item in items:
        name, info = (item, {}) if isinstance(item, str) else item
        out.setdefault(name, []).append((info.get("scope"), info.get("extra")))
    return out


class ScopeTest(unittest.TestCase):
    def test_pyproject_sections(self):
        text = ('[build-system]\nrequires = ["hatchling"]\n'
                '[project]\nname = "x"\n'
                '# ----------------------------------------\n'  # must not leak into the key below
                'dependencies = ["pandas>=2", "pvlib"]\n'
                '[project.optional-dependencies]\ngeo = ["geopandas"]\ntest = ["pytest", "pvlib"]\ndev-tools = ["ruff"]\n'
                '[dependency-groups]\nlint = ["flake8"]\n'
                '[tool.hatch.envs.default]\ndependencies = ["coverage"]\n'
                '[tool.poetry.dependencies]\nshapely = "*"\n[tool.poetry.group.docs.dependencies]\nsphinx = "*"\n')
        s = scopes(deps.pyproject.names(text))
        self.assertEqual(s["pandas"], [("runtime", None)])
        self.assertEqual(s["pvlib"], [("runtime", None), ("dev", "test")], "every section is kept")
        self.assertEqual(s["geopandas"], [("optional", "geo")])
        self.assertEqual(s["ruff"], [("dev", "dev-tools")])
        for name in ("hatchling", "flake8", "coverage", "sphinx"):
            self.assertEqual(s[name][0][0], "dev", name)
        self.assertEqual(s["shapely"], [("runtime", None)])

    def test_setup_py_and_setup_cfg(self):
        s = scopes(deps.setup_py.names(
            'setup(name="x", install_requires=["numpy"],\n'
            '      extras_require={"geo": ["geopandas"], "docs": ["sphinx"]}, tests_require=["pytest"])\n'))
        self.assertEqual(s, {"numpy": [("runtime", None)], "geopandas": [("optional", "geo")],
                             "sphinx": [("dev", "docs")], "pytest": [("dev", None)]})
        s = scopes(deps.setup_cfg.names('[options]\ninstall_requires =\n    pandas\n'
                                        '[options.extras_require]\nio = netcdf4\ntesting =\n    pytest\n'))
        self.assertEqual(s, {"pandas": [("runtime", None)], "netcdf4": [("optional", "io")],
                             "pytest": [("dev", "testing")]})

    def test_other_manifests(self):
        s = scopes(deps.package_json.names('{"dependencies": {"a": "1"}, "devDependencies": {"b": "1"},'
                                           ' "peerDependencies": {"c": "1"}, "optionalDependencies": {"d": "1"}}'))
        self.assertEqual({k: v[0][0] for k, v in s.items()}, {"a": "runtime", "b": "dev", "c": "optional", "d": "optional"})
        s = scopes(deps.r_description.names("Package: x\nImports: dplyr, sf\nSuggests: testthat\n"))
        self.assertEqual({k: v[0][0] for k, v in s.items()}, {"dplyr": "runtime", "sf": "runtime", "testthat": "optional"})
        s = scopes(deps.gemfile.names("gem 'rails'\ngroup :development, :test do\n  gem 'rspec'\nend\ngem 'pg'\n"))
        self.assertEqual({k: v[0][0] for k, v in s.items()}, {"rails": "runtime", "rspec": "dev", "pg": "runtime"})
        s = scopes(deps.java.names("<dependency><artifactId>core</artifactId></dependency>"
                                   "<dependency><artifactId>junit</artifactId><scope>test</scope></dependency>"))
        self.assertEqual({k: v[0][0] for k, v in s.items()}, {"core": "runtime", "junit": "dev"})

    def test_file_names_and_extras(self):
        self.assertEqual([deps._file_scope(f) for f in ("requirements.txt", "requirements_dev.txt",
                          "requirements.test.txt", "requirements-core.txt", "environment_docs.yaml",
                          "environment-windows-latest.yml")],
                         ["runtime", "dev", "dev", "runtime", "dev", "runtime"])
        self.assertEqual(deps.extra_scope("all"), {"scope": "optional", "extra": "all"})
        self.assertEqual(deps.extra_scope("build_docs")["scope"], "dev")
        self.assertEqual(deps.extra_scope("testkit")["scope"], "optional", "whole words only")


def record(repo, declares=(), deps_=(), commit=COMMIT):
    return {"name": repo, "repo": repo, "commit": commit, "purl": None,
            "declares": [dict(d) for d in declares], "deps": [dict({"scope": "runtime"}, **d) for d in deps_]}


class MatchTest(unittest.TestCase):
    def test_normalization_per_registry(self):
        self.assertEqual(deplinks.normalize("pypi", "Grid_Tool.Core"), "grid-tool-core")
        self.assertEqual(deplinks.normalize("cargo", "Grid_Tool"), "grid-tool")
        self.assertEqual(deplinks.normalize("julia", "PowerCore"), "PowerCore", "Julia names are compared as written")
        self.assertNotEqual(deplinks.normalize("julia", "powercore"), deplinks.normalize("julia", "PowerCore"))

    def test_same_registry_only(self):
        a = record("A", deps_=[{"registry": "pypi", "name": "grid-tool-core", "file": "requirements.txt"},
                               {"registry": "npm", "name": "solarlib", "file": "package.json"}])
        b = record("B", declares=[{"registry": "pypi", "name": "Grid_Tool.Core", "file": "pyproject.toml"}])
        c = record("C", declares=[{"registry": "pypi", "name": "solarlib", "file": "setup.py"}])
        found = deplinks.links([a, b, c])
        self.assertEqual([(x["from"], x["to"]) for x in found], [("A", "B")],
                         "an npm package is not matched to a PyPI name")
        x = found[0]
        self.assertEqual((x["commit"], x["declared_in"], x["scope"]), (COMMIT, "pyproject.toml", "runtime"))
        self.assertNotIn("cross_registry", x)
        self.assertEqual(x["evidence"], [{"registry": "pypi", "name": "grid-tool-core", "file": "requirements.txt",
                                          "scope": "runtime"}])

    def test_conda_matches_pypi_flagged(self):
        a = record("A", deps_=[{"registry": "conda", "name": "Solar_Lib", "file": "environment.yml"}])
        both = record("A2", deps_=[{"registry": "conda", "name": "solar-lib", "file": "environment.yml"},
                                   {"registry": "pypi", "name": "solar-lib", "file": "requirements.txt"}])
        c = record("C", declares=[{"registry": "pypi", "name": "solar.lib", "file": "setup.py"}])
        found = {x["from"]: x for x in deplinks.links([a, both, c])}
        self.assertEqual(found["A"]["cross_registry"], "conda→pypi", "equal after PEP 503 normalization")
        self.assertEqual(found["A"]["evidence"][0]["cross_registry"], "conda→pypi")
        self.assertNotIn("cross_registry", found["A2"], "a PyPI entry makes the link same-registry")

    def test_link_scope_is_the_strongest(self):
        b = record("B", declares=[{"registry": "pypi", "name": "b", "file": "pyproject.toml"}])
        a = record("A", deps_=[{"registry": "pypi", "name": "b", "file": "pyproject.toml", "scope": "dev", "extra": "test"},
                               {"registry": "pypi", "name": "b", "file": "pyproject.toml", "scope": "optional", "extra": "io"}])
        d = record("D", deps_=[{"registry": "pypi", "name": "b", "file": "requirements-docs.txt", "scope": "dev"}])
        found = {x["from"]: x for x in deplinks.links([a, b, d])}
        self.assertEqual((found["A"]["scope"], found["D"]["scope"]), ("optional", "dev"))
        self.assertEqual([e["extra"] for e in found["A"]["evidence"]], ["test", "io"], "every section is kept")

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
        rows = {d["name"]: d for d in rec["deps"]}
        self.assertEqual(rows["PowerCore"], {"registry": "julia", "name": "PowerCore", "file": "Project.toml",
                                             "scope": "runtime", "uuid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"})
        self.assertEqual((rows["PlotKit"]["scope"], rows["TestKit"]["scope"]), ("optional", "dev"),
                         "[weakdeps] is optional, [extras] is for tests")
        self.assertEqual(rows["TestKit"]["uuid"], "88888888-bbbb-cccc-dddd-eeeeeeeeeeee")
        self.assertNotIn("testkit", deps.dependencies(self.clone, top_files(self.clone)), "[extras] makes no claims")
        self.assertIn({"registry": "pypi", "name": "Wind_Lib", "file": "environment.yml", "scope": "runtime"}, rec["deps"])
        self.assertEqual(rows["sphinx"]["scope"], "dev", "requirements-docs.txt")
        self.assertTrue(all("purl" not in d for d in rec["declares"]))


if __name__ == "__main__":
    unittest.main()
