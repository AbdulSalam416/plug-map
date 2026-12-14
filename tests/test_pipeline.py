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

from plugmap import aggregate, cli, datapackage, deplinks, harvest, pipeline, schema, snapshots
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

    # ------------------------------------------------ read and extraction dates, --reextract

    def clone(self, commit, sparse=True):
        """A cached clone of the fixture at `commit` (HEAD written as git would), used as the
        cache folder of every repository URL."""
        clone = os.path.join(self.tmp, "clone")
        if os.path.isdir(clone):
            shutil.rmtree(clone)
        shutil.copytree(REPO, clone)
        os.makedirs(os.path.join(clone, ".git", "info"))
        with open(os.path.join(clone, ".git", "HEAD"), "w") as f:
            f.write(commit + "\n")
        if sparse:
            with open(os.path.join(clone, ".git", "info", "sparse-checkout"), "w") as f:
                f.write("\n".join(harvest.SPARSE) + "\n")
        self.rec.update(dir=clone, commit=commit)
        return clone

    def map_on(self, day, **kw):
        with mock.patch.object(snapshots, "today", lambda: day):
            pipeline.run_category("Renewable Energy", log=lambda *a: None, **kw)
        with open(os.path.join(self.tmp, "snapshots.json"), encoding="utf-8") as f:
            snap = json.load(f)["renewable-energy"]
        with open(os.path.join(self.d["tools"], "renewable-energy.json"), encoding="utf-8") as f:
            tool = json.load(f)[0]
        with open(os.path.join(self.d["claims"], "renewable-energy.jsonl"), encoding="utf-8") as f:
            claims = f.read()
        return snap, tool, claims

    def first_map(self, commit="a" * 40):
        """Mapped on 11 Oct 2026, cloning the repository that day."""
        clone = self.clone(commit)
        self.rec["fetched"] = True
        snap, tool, claims = self.map_on("2026-10-11")
        del self.rec["fetched"]
        self.assertEqual((snap["read"], snap["read_from"], snap["extracted"], tool["read_on"]),
                         ("2026-10-11",) * 4)
        return clone, claims

    def test_reextraction_keeps_the_read_date(self):
        clone, claims = self.first_map()
        with mock.patch.object(harvest, "repo_dir", lambda url: clone):
            snap, tool, again = self.map_on("2026-12-20", reextract=True)
        self.assertEqual((snap["read"], snap["read_from"]), ("2026-10-11", "2026-10-11"),
                         "the repositories weren't read again")
        self.assertEqual(snap["extracted"], "2026-12-20")
        self.assertEqual(snap["extractor"], snapshots.extractor_state())
        self.assertRegex(snap["extractor"], r"^[0-9a-f]{12}$")
        self.assertEqual((tool["read_on"], tool["commit"]), ("2026-10-11", "a" * 40))
        self.assertNotIn("warning", tool)
        self.assertEqual(again, claims, "same commit, same rules, same claims")
        self.assertEqual(schema.Validator(schema.load_schema("snapshots.schema.json")).errors(
            {"renewable-energy": snap}), [])

    def test_cached_clone_at_the_recorded_commit_keeps_the_read_date(self):
        """A run without --refresh or --reextract that reuses the cache is a re-extraction too."""
        self.first_map()
        snap, tool, _ = self.map_on("2026-12-20")
        self.assertEqual((snap["read"], snap["extracted"], tool["read_on"]), ("2026-10-11", "2026-12-20", "2026-10-11"))

    def test_older_data_without_read_on(self):
        """Tools mapped before read_on was recorded take the category's date."""
        self.first_map()
        path = os.path.join(self.d["tools"], "renewable-energy.json")
        with open(path, encoding="utf-8") as f:
            tools = json.load(f)
        for t in tools:
            del t["read_on"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(tools, f)
        with open(os.path.join(self.tmp, "snapshots.json"), "w", encoding="utf-8") as f:
            json.dump({"renewable-energy": "2026-10-11"}, f)  # the older format
        snap, tool, _ = self.map_on("2026-12-20")
        self.assertEqual((snap["read"], snap["extracted"], tool["read_on"]), ("2026-10-11", "2026-12-20", "2026-10-11"))

    def test_new_commit_updates_the_read_date(self):
        self.first_map()
        self.rec["fetched"] = True  # cloned again (--refresh, or no cached clone)
        self.clone("b" * 40)
        snap, tool, _ = self.map_on("2026-12-20")
        self.assertEqual((snap["read"], snap["read_from"], snap["extracted"]), ("2026-12-20",) * 3)
        self.assertEqual((tool["read_on"], tool["commit"]), ("2026-12-20", "b" * 40))

    def test_refetched_at_the_same_commit(self):
        """--refresh clones again: the commit was obtained (again) that day."""
        self.first_map()
        self.rec["fetched"] = True
        snap, tool, _ = self.map_on("2026-12-20", refresh=True)
        self.assertEqual((snap["read"], tool["read_on"]), ("2026-12-20", "2026-12-20"))

    def test_cache_moved_by_another_category(self):
        """The cache is at a new commit because another category's run cloned it: that run's date,
        not today. Unknown elsewhere: today."""
        self.first_map()
        self.clone("c" * 40)  # cached, not fetched in this run
        with open(os.path.join(self.d["tools"], "energy-systems.json"), "w", encoding="utf-8") as f:
            json.dump([{"repo": URL, "read": True, "commit": "c" * 40, "read_on": "2026-11-01"}], f)
        snap, tool, _ = self.map_on("2026-12-20")
        self.assertEqual((snap["read"], tool["read_on"]), ("2026-11-01", "2026-11-01"))
        self.clone("e" * 40)
        snap, tool, _ = self.map_on("2026-12-21")
        self.assertEqual((snap["read"], tool["read_on"]), ("2026-12-21", "2026-12-21"))

    def test_reextract_refuses_without_the_recorded_clone(self):
        clone, claims = self.first_map()
        tools_path = os.path.join(self.d["tools"], "renewable-energy.json")
        with open(tools_path, encoding="utf-8") as f:
            tools_before = f.read()
        missing = os.path.join(self.tmp, "no-such-clone")
        for repo_dir_, why in ((missing, "no cached clone"), (clone, "cached clone is at " + "b" * 40)):
            if repo_dir_ == clone:
                self.clone("b" * 40)
            with mock.patch.object(harvest, "repo_dir", lambda url: repo_dir_), \
                    mock.patch.object(harvest, "harvest_many", side_effect=AssertionError("cloned")), \
                    self.assertRaises(SystemExit) as stop:
                self.map_on("2026-12-20", reextract=True)
            self.assertIn(URL, str(stop.exception))
            self.assertIn(why, str(stop.exception))
            self.assertIn("a" * 40, str(stop.exception), "names the recorded commit")
        with open(os.path.join(self.d["claims"], "renewable-energy.jsonl"), encoding="utf-8") as f:
            self.assertEqual(f.read(), claims, "nothing written")
        with open(tools_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), tools_before)
        with open(os.path.join(self.tmp, "snapshots.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["renewable-energy"]["extracted"], "2026-10-11")

    def test_reextract_refuses_unmapped_tools(self):
        with self.assertRaises(SystemExit) as stop:
            self.map_on("2026-12-20", reextract=True)
        self.assertIn("not mapped yet", str(stop.exception))
        self.first_map()
        with open(os.path.join(self.d["tools"], "renewable-energy.json"), "w", encoding="utf-8") as f:
            json.dump([], f)  # the catalog now lists a tool that was never mapped
        got, problems = pipeline.cached_harvest("Renewable Energy")
        self.assertEqual(problems, [f"Renewable Energy: {URL}: new in the catalog, no recorded commit"])

    def test_reextract_keeps_unread_tools_unread(self):
        self.first_map()
        path = os.path.join(self.d["tools"], "renewable-energy.json")
        with open(path, encoding="utf-8") as f:
            tools = json.load(f)
        tools[0].update(read=False, error="fatal: repository not found", commit=None)
        del tools[0]["read_on"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(tools, f)
        with mock.patch.object(harvest, "from_cache", side_effect=AssertionError("read")):
            snap, tool, claims = self.map_on("2026-12-20", reextract=True)
        self.assertEqual((tool["read"], tool["error"], claims), (False, "fatal: repository not found", ""))
        self.assertEqual((snap["read"], snap["extracted"]), ("2026-10-11", "2026-12-20"), "no tool read: kept")

    def test_reextract_with_an_older_sparse_list(self):
        """Updating the sparse checkout would download files, so it isn't done: a warning instead."""
        self.first_map()
        clone = self.clone("a" * 40, sparse=False)
        with mock.patch.object(harvest, "repo_dir", lambda url: clone):
            snap, tool, _ = self.map_on("2026-12-20", reextract=True)
        self.assertIn("not run", tool["warning"])

    def test_run_reextract_command(self):
        """`run --reextract` checks every category first, clones nothing, and still refreshes
        data/deps from the cache."""
        clone, _ = self.first_map()
        deps_dir, deplinks_path = os.path.join(self.tmp, "deps"), os.path.join(self.tmp, "deplinks.json")

        def run(*args):
            with mock.patch.object(cli_catalog, "fetch", side_effect=AssertionError("fetched the catalog")), \
                    mock.patch.object(cli_catalog, "catalog_path", lambda: REPO), \
                    mock.patch.object(harvest, "harvest_many", side_effect=AssertionError("cloned")), \
                    mock.patch.object(deplinks, "TOOLS_DIR", self.d["tools"]), \
                    mock.patch.object(deplinks, "DEPS_DIR", deps_dir), \
                    mock.patch.object(deplinks, "DEPLINKS", deplinks_path), \
                    mock.patch.object(harvest, "repo_dir", lambda url: clone), \
                    mock.patch.object(snapshots, "today", lambda: "2026-12-20"), \
                    mock.patch.object(datapackage, "write"), \
                    contextlib.redirect_stdout(io.StringIO()):
                cli.main(["run", "--category", "Renewable Energy", *args])

        run("--reextract")
        with open(os.path.join(deps_dir, "renewable-energy.json"), encoding="utf-8") as f:
            tool = json.load(f)["tools"][0]
        self.assertEqual(tool["commit"], "a" * 40)
        self.assertNotIn("skipped", tool, "dependencies recorded from the cache")
        with open(os.path.join(self.d["site"], "index.json"), encoding="utf-8") as f:
            index = json.load(f)
        self.assertEqual(index["snapshot"], {"first": "2026-10-11", "last": "2026-10-11"}, "the read date, as before")
        self.assertEqual(index["extracted"], {"first": "2026-12-20", "last": "2026-12-20"})
        cat = next(c for c in index["cats"] if c["slug"] == "renewable-energy")
        self.assertEqual((cat["mapped"], cat["extracted"]), ("2026-10-11", "2026-12-20"))

        self.clone("b" * 40)
        with self.assertRaises(SystemExit) as stop:
            run("--reextract")
        self.assertIn("Nothing was written", str(stop.exception))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            run("--reextract", "--refresh")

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
