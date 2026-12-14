"""End to end: map a category made of the fixture repository, then build the site data.
Cloning and the catalog are replaced by fakes, so no network is needed."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from plugmap import aggregate, cli, datapackage, deplinks, harvest, pipeline
from plugmap import catalog as cli_catalog
from plugmap.harvest import repo_dir, top_files
from plugmap.paths import load_config, project_repo

REPO = os.path.join(os.path.dirname(__file__), "fixtures", "sample_repo")
URL = "https://github.com/example/sample-solar"


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        d = {k: os.path.join(self.tmp, k) for k in ("claims", "tools", "site")}
        row = {"git_url": URL, "project_names": "sample-solar", "category": "Renewable Energy",
               "sub_category": "Photovoltaics and Solar Energy", "description": "Synthetic fixture",
               "stars": "12.0", "latest_commit_activity": "2026-10-01 10:00:00"}
        rec = {"url": URL, "dir": REPO, "ok": True, "files": top_files(REPO), "commit": "abc123", "error": None}
        self.rec = rec
        self.patches = [
            mock.patch.object(pipeline, "CLAIMS_DIR", d["claims"]),
            mock.patch.object(pipeline, "TOOLS_DIR", d["tools"]),
            mock.patch.object(pipeline, "SNAPSHOTS", os.path.join(self.tmp, "snapshots.json")),
            mock.patch.object(aggregate, "SNAPSHOTS", os.path.join(self.tmp, "snapshots.json")),
            mock.patch.object(pipeline.catalog, "projects", lambda name: [row]),
            mock.patch.object(pipeline.harvest, "harvest_many", lambda urls, **kw: {URL: rec}),
            mock.patch.object(aggregate, "CLAIMS_DIR", d["claims"]),
            mock.patch.object(aggregate, "TOOLS_DIR", d["tools"]),
            mock.patch.object(aggregate, "SITE_DATA", d["site"]),
            mock.patch.object(aggregate, "PROPOSALS", os.path.join(self.tmp, "proposals.yml")),
            mock.patch.object(aggregate, "DEPLINKS", os.path.join(self.tmp, "deplinks.json")),
            mock.patch.object(aggregate, "category_counts", lambda: {"Renewable Energy": 1}),
        ]
        for p in self.patches:
            p.start()
        self.d = d

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp)

    def test_category_to_site_data(self):
        res = pipeline.run_category("Renewable Energy", log=lambda *a: None)
        self.assertEqual((res["tools"], res["read"]), (1, 1))
        with open(os.path.join(self.d["claims"], "renewable-energy.jsonl"), encoding="utf-8") as f:
            claims = [json.loads(line) for line in f]
        self.assertTrue(all(c["repo"] == URL and c["commit"] == "abc123" for c in claims))
        self.assertTrue(all(c["tool"] == "pkg:pypi/sample-solar-tools" for c in claims))

        pipeline.record_snapshot("renewable-energy", "2026-10-11")  # as if mapped on that day
        index = aggregate.build_site_data(log=lambda *a: None)
        cat = next(c for c in index["cats"] if c["slug"] == "renewable-energy")
        self.assertEqual((cat["s"], cat["read"], cat["total"]), ("mapped", 1, 1))
        self.assertEqual(cat["mapped"], "2026-10-11")
        self.assertEqual(index["snapshot"], {"first": "2026-10-11", "last": "2026-10-11"},
                         "the snapshot is when the data was read, not when the site was built")
        self.assertEqual(index["vocab"]["pypsa"].get("sem"), 1, "domain formats are flagged for the site")
        self.assertNotIn("sem", index["vocab"]["netcdf"], "containers are not")
        with open(os.path.join(self.d["site"], "renewable-energy.json"), encoding="utf-8") as f:
            tool = json.load(f)["tools"][0]
        self.assertEqual((tool["n"], tool["st"], tool["a"], tool["k"]), ("sample-solar", 12, "2026-10-01", "abc123"))
        rows = {(c["i"], c["r"], c["m"]): c for c in tool["cl"]}
        self.assertEqual(rows[("hdf5", "writes", "code")]["x"], "tests", "test-only calls are marked for the site")
        self.assertNotIn("x", rows[("netcdf", "reads", "code")])
        self.assertFalse([c for c in tool["cl"] if c["e"] == "declares dependency xarray"], "weak claims stay out")
        self.assertEqual(index["tiers"], ["direct", "names", "domain", "container"], "link tiers, strongest first")
        with open(os.path.join(self.d["site"], "links.json"), encoding="utf-8") as f:
            links = json.load(f)
        self.assertEqual(links["links"], {"direct": [], "names": [], "domain": [], "container": []}, "one tool has no links")

    def test_run_refreshes_dependency_data(self):
        """`run` records the dependencies of what it mapped, at the new commit, and relinks
        across every mapped category, so a re-map doesn't leave data/deps on old commits."""
        commit = "d" * 40
        clone = os.path.join(self.tmp, "clone")
        shutil.copytree(REPO, clone)
        os.makedirs(os.path.join(clone, ".git"))
        with open(os.path.join(clone, ".git", "HEAD"), "w") as f:
            f.write(commit + "\n")
        self.rec.update(dir=clone, commit=commit)
        deps_dir, deplinks_path = os.path.join(self.tmp, "deps"), os.path.join(self.tmp, "deplinks.json")
        # Another mapped category, not re-mapped in this run: pvlib lives there.
        os.makedirs(deps_dir)
        pvlib = {"name": "pvlib", "repo": "https://github.com/pvlib/pvlib-python", "commit": "e" * 40,
                 "purl": "pkg:pypi/pvlib", "declares": [{"registry": "pypi", "name": "pvlib", "file": "pyproject.toml"}],
                 "deps": []}
        with open(os.path.join(deps_dir, "energy-systems.json"), "w", encoding="utf-8") as f:
            json.dump({"category": "Energy Systems", "tools": [pvlib]}, f)
        os.makedirs(self.d["tools"])
        with open(os.path.join(self.d["tools"], "energy-systems.json"), "w", encoding="utf-8") as f:
            json.dump([], f)  # mapped
        with mock.patch.object(cli_catalog, "fetch", lambda **kw: None), \
                mock.patch.object(deplinks, "TOOLS_DIR", self.d["tools"]), \
                mock.patch.object(deplinks, "DEPS_DIR", deps_dir), \
                mock.patch.object(deplinks, "DEPLINKS", deplinks_path), \
                mock.patch.object(harvest, "repo_dir", lambda url: clone), \
                mock.patch.object(datapackage, "write") as write_package, \
                contextlib.redirect_stdout(io.StringIO()):
            cli.main(["run", "--category", "Renewable Energy"])
        write_package.assert_called_once_with()  # datapackage.json follows the files in data/
        with open(os.path.join(deps_dir, "renewable-energy.json"), encoding="utf-8") as f:
            tool = json.load(f)["tools"][0]
        self.assertEqual(tool["commit"], commit, "dependencies are read at the commit just mapped")
        self.assertNotIn("skipped", tool)
        self.assertIn({"registry": "pypi", "name": "pvlib", "file": "pyproject.toml", "scope": "runtime"}, tool["deps"])
        with open(deplinks_path, encoding="utf-8") as f:
            links = json.load(f)["links"]
        self.assertEqual([(x["from"], x["to"], x["commit"]) for x in links],
                         [(URL, pvlib["repo"], commit)], "links cross into categories not re-mapped")

    def test_repo_url_comes_from_config(self):
        pipeline.run_category("Renewable Energy", log=lambda *a: None)
        index = aggregate.build_site_data(log=lambda *a: None)
        self.assertEqual(index["repo"], load_config()["repo"].rstrip("/"))
        self.assertTrue(index["repo"].startswith("https://github.com/"), "issue forms need a GitHub repository")
        with open(os.path.join(self.d["site"], "index.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["repo"], index["repo"])
        cfg = dict(load_config(), repo=None)
        with mock.patch.object(aggregate, "load_config", lambda: cfg):
            index = aggregate.build_site_data(log=lambda *a: None)
        self.assertIsNone(index["repo"], "unset: null, so the site hides the issue links")


class ProjectRepoTest(unittest.TestCase):
    def test_normalised(self):
        self.assertEqual(project_repo({"repo": " https://github.com/org/plug-map.git/ "}),
                         "https://github.com/org/plug-map")
        self.assertEqual(project_repo({"repo": "https://github.com/org/plug-map"}), "https://github.com/org/plug-map")

    def test_missing_or_empty(self):
        self.assertIsNone(project_repo({}))
        self.assertIsNone(project_repo({"repo": ""}))

    def test_rejects_non_https(self):
        with self.assertRaises(SystemExit):
            project_repo({"repo": "git@github.com:org/plug-map.git"})


class RepoDirTest(unittest.TestCase):
    def test_hosts_do_not_collide(self):
        a = repo_dir("https://gitlab.com/org/tool")
        b = repo_dir("https://gitlab.example.org/org/tool")
        self.assertNotEqual(a, b)
        self.assertEqual(os.path.basename(a), "gitlab__org__tool", "existing cache folders keep their names")
        self.assertEqual(os.path.basename(repo_dir("https://github.com/PyPSA/pypsa.git")), "github__PyPSA__pypsa")
        self.assertIsNone(repo_dir("not a url"))

    def test_long_names_stay_unique(self):
        long = "https://github.com/org/" + "x" * 200
        a, b = repo_dir(long + "a"), repo_dir(long + "b")
        self.assertNotEqual(a, b)
        self.assertLessEqual(len(os.path.basename(a)), 150)

    def test_git_never_prompts_or_fetches_lfs(self):
        with mock.patch.object(harvest.subprocess, "run") as run:
            harvest._git(["status"])
        env = run.call_args.kwargs["env"]
        self.assertEqual((env["GIT_TERMINAL_PROMPT"], env["GIT_LFS_SKIP_SMUDGE"]), ("0", "1"))


if __name__ == "__main__":
    unittest.main()
