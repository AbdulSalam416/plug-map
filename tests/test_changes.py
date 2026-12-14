"""The per-tool changelog between two copies of data/. Fixture data in tests/fixtures/changes:
pvlib changes what it writes, PyPSA can no longer be read, feedinlib is read for the first time,
oldtool leaves the catalog and newtool joins it; Energy Storage is mapped only after."""
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from plugmap import changes

HERE = os.path.join(os.path.dirname(__file__), "fixtures", "changes")
BEFORE, AFTER = os.path.join(HERE, "before"), os.path.join(HERE, "after")
PVLIB, PYPSA = "https://github.com/pvlib/pvlib-python", "https://github.com/PyPSA/PyPSA"
FEEDIN = "https://github.com/wind-python/feedinlib"


def compare(before=BEFORE, after=AFTER):
    return changes.compare(changes.load(changes.DirSource(before)), changes.load(changes.DirSource(after)))


class CompareTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rec = compare()
        cls.tools = {t["repo"]: t for t in cls.rec["tools"]}

    def test_claims_per_term_and_role(self):
        pv = self.tools[PVLIB]
        self.assertEqual(pv["added"], {"code": [["csv", "writes"], ["parquet", "writes"]]})
        self.assertEqual(pv["removed"], {"code": [["hdf5", "writes"]], "code_other": [["csv", "writes"]]},
                         "a call that moves from tests into the tool's own code is new own code")
        self.assertEqual(pv["commit"], ["a" * 40, "d" * 40])

    def test_moved_evidence_is_counted_not_listed(self):
        self.assertEqual(self.tools[PVLIB]["moved"], 1, "netcdf reads: line 10 -> 12")
        self.assertEqual(self.rec["summary"]["claims"]["code"], {"added": 2, "removed": 1, "moved": 1})
        self.assertNotIn(["netcdf", "reads"], self.tools[PVLIB]["added"]["code"])

    def test_weak_claims_are_left_out(self):
        self.assertEqual(self.rec["summary"]["claims"]["dependency"], {"added": 0, "removed": 0, "moved": 0},
                         "pvlib's weak xarray -> NetCDF claim vanished, but weak claims don't count")

    def test_read_status(self):
        s = self.rec["summary"]["tools"]
        self.assertEqual(s, {"newly_read": 1, "no_longer_read": 1, "added": 1, "removed": 1, "new_commit": 1})
        py = self.tools[PYPSA]
        self.assertEqual((py["read"], py["error"], py["claims"]), ("no_longer_read", "fatal: unable to access: timed out", 2))
        self.assertNotIn("removed", py, "claims of a tool that couldn't be read are counted, not listed as removed")
        self.assertEqual((self.tools[FEEDIN]["read"], self.tools[FEEDIN]["claims"]), ("newly_read", 1))
        self.assertEqual(self.tools["https://github.com/example/oldtool"]["read"], "removed")
        self.assertEqual(self.tools["https://github.com/example/newtool"]["read"], "added")

    def test_links(self):
        self.assertEqual(self.rec["summary"]["links"], {"added": 1, "removed": 1, "rescoped": 1})
        self.assertEqual(self.tools[FEEDIN]["links"], {"added": [{"to": PVLIB, "scope": "optional"}]})
        self.assertEqual(self.tools[PYPSA]["links"], {"removed": [{"to": PVLIB, "scope": "runtime"}]})
        self.assertEqual(self.tools[PVLIB]["links"], {"rescoped": [{"to": PYPSA, "scope": ["dev", "runtime"]}]})

    def test_new_category_is_not_compared_tool_by_tool(self):
        self.assertEqual(self.rec["categories"], {"compared": ["renewable-energy"], "added": ["energy-storage"],
                                                  "removed": []})
        self.assertNotIn("https://github.com/example/storagetool", self.tools)

    def test_no_change(self):
        rec = compare(AFTER, AFTER)
        self.assertEqual(rec["tools"], [])
        self.assertEqual(rec["summary"]["tools"], dict.fromkeys(rec["summary"]["tools"], 0))


class MissingFilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_missing_deplinks_means_links_not_compared(self):
        before = os.path.join(self.tmp, "before")
        shutil.copytree(BEFORE, before)
        os.remove(os.path.join(before, "deplinks.json"))
        rec = compare(before)
        self.assertIsNone(rec["summary"]["links"], "not 'every link is new'")
        self.assertFalse(any("links" in t for t in rec["tools"]))
        self.assertIn("not compared", changes.markdown(rec))

    def test_empty_before(self):
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty)
        rec = compare(empty)
        self.assertEqual(rec["categories"]["added"], ["energy-storage", "renewable-energy"])
        self.assertEqual(rec["tools"], [])


class OutputTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_markdown(self):
        md = changes.markdown(compare())
        self.assertIn("| Own code | 2 | 1 | 1 |", md)
        self.assertIn("- pvlib (`github.com/pvlib/pvlib-python`): now writes CSV; now writes Parquet / Arrow; "
                      "no longer writes HDF5", md)
        self.assertIn("PyPSA (`github.com/PyPSA/PyPSA`), 2 claims: fatal: unable to access: timed out", md)
        self.assertIn("pvlib → `github.com/PyPSA/PyPSA`: scope dev → runtime", md)
        self.assertIn("new: feedinlib → `github.com/pvlib/pvlib-python` (optional)", md)

    def test_markdown_is_capped(self):
        rec = compare()
        md = changes.markdown(rec, limit=0)
        self.assertIn("- … and 1 more", md)
        self.assertNotIn("now writes Parquet", md)
        short = changes.markdown(rec, max_chars=400)
        self.assertLessEqual(len(short), 400 + 80)
        self.assertIn("cut at 400 characters", short)

    def test_write_and_command(self):
        after = os.path.join(self.tmp, "data")
        shutil.copytree(AFTER, after)
        out, err = io.StringIO(), io.StringIO()
        rec = changes.run(BEFORE, after, write_file=True, out=out, err=err)
        path = os.path.join(after, "changes", "2026-11-01.json")
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), rec, "named after the latest snapshot date after the run")
        self.assertIn("Every change per tool: `data/changes/2026-11-01.json`", out.getvalue())
        with open(path, encoding="utf-8") as f:
            self.assertEqual(len(f.read().splitlines()), 6 + len(rec["tools"]) + 2, "one line per tool")

    def test_reextraction_is_filed_apart(self):
        """Same commits, new extraction: filed under the read date plus the extraction date, so it
        doesn't overwrite the record of the re-map that read those commits."""
        after = os.path.join(self.tmp, "data")
        shutil.copytree(AFTER, after)
        with open(os.path.join(after, "snapshots.json"), "w", encoding="utf-8") as f:
            json.dump({"renewable-energy": {"read": "2026-11-01", "read_from": "2026-10-11", "extracted": "2026-12-20"},
                       "energy-storage": {"read": "2026-11-01", "read_from": "2026-11-01", "extracted": "2026-11-01"}}, f)
        changes.run(BEFORE, after, write_file=True, out=io.StringIO(), err=io.StringIO())
        self.assertEqual(os.listdir(os.path.join(after, "changes")), ["2026-11-01.extracted-2026-12-20.json"])

    def test_reads_the_older_snapshot_format(self):
        """data/ at an older git ref has one date per category: it is read as read = extracted."""
        before = os.path.join(self.tmp, "before")
        shutil.copytree(BEFORE, before)
        with open(os.path.join(before, "snapshots.json"), "w", encoding="utf-8") as f:
            json.dump({"renewable-energy": "2026-10-11"}, f)
        self.assertEqual(changes.load(changes.DirSource(before))["snapshots"],
                         {"renewable-energy": {"read": "2026-10-11", "read_from": "2026-10-11", "extracted": "2026-10-11"}})
        self.assertEqual(compare(before), compare())

    def test_needs_a_before(self):
        with self.assertRaises(SystemExit):
            changes.run(None, AFTER, out=io.StringIO(), err=io.StringIO())
        with self.assertRaises(SystemExit):
            changes.run(BEFORE, AFTER, from_git="HEAD", out=io.StringIO(), err=io.StringIO())


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class GitSourceTest(unittest.TestCase):
    """--from-git reads the before data with `git show`, so no folder has to be copied."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        shutil.copytree(BEFORE, os.path.join(self.tmp, "data"))
        self.git("init", "-q")
        self.git("add", "data")
        self.git("commit", "-q", "-m", "before")
        shutil.rmtree(os.path.join(self.tmp, "data"))
        shutil.copytree(AFTER, os.path.join(self.tmp, "data"))  # uncommitted: the "after" side

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false",
                        *args], cwd=self.tmp, check=True, capture_output=True)

    def test_same_as_a_folder(self):
        src = changes.GitSource("HEAD", root=self.tmp)
        self.assertEqual(changes.load(src), changes.load(changes.DirSource(BEFORE)))
        self.assertEqual(changes.compare(changes.load(src), changes.load(changes.DirSource(os.path.join(self.tmp, "data")))),
                         compare())

    def test_missing_files_and_bad_refs(self):
        src = changes.GitSource("HEAD", root=self.tmp)
        self.assertIsNone(src.read("deps/renewable-energy.json"))
        self.assertEqual(src.names("deps"), [])
        for ref in ("no-such-ref", "--output=x", ""):
            with self.assertRaises(SystemExit):
                changes.GitSource(ref, root=self.tmp)


if __name__ == "__main__":
    unittest.main()
