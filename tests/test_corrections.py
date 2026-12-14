"""Reviewed corrections (plugmap/corrections.py, config/corrections.yml), on small fixtures: how they
apply to claims and direct links, that links follow them, and that validate fails on a stale entry."""
import json
import os
import shutil
import tempfile
import unittest

import yaml

from plugmap import corrections, links
from plugmap.paths import ROOT

A, B = "https://github.com/x/writer", "https://github.com/x/reader"
KA, KB = "1" * 40, "2" * 40


def claim(repo, commit, term, role, method="code", **kw):
    c = {"term": term, "role": role, "method": method, "weak": False, "evidence": "x", "tool": None,
         "repo": repo, "layer": "core", "commit": commit}
    if method == "code":
        c.update(count=1, file="src/io.py", line=10, where="main")
    elif method == "readme":
        c.update(file="README.md")
    c.update(kw)
    return c


CLAIMS = [
    claim(A, KA, "matpower", "writes"),
    claim(B, KB, "matpower", "reads"),
    claim(B, KB, "netcdf", "uses", method="readme"),
]
DEPLINK = {"from": B, "from_purl": None, "commit": KB, "to": A, "to_purl": None, "to_commit": KA,
           "declared_in": "pyproject.toml",
           "evidence": [{"registry": "pypi", "name": "writer", "file": "pyproject.toml", "scope": "runtime"}],
           "scope": "runtime", "import": {"imported": "no", "names": ["writer"], "names_from": "source tree"}}


def entry(**kw):
    e = {"id": "e1", "kind": "claim", "repo": B, "commit": KB, "term": "netcdf", "role": "uses",
         "method": "readme", "file": "README.md", "action": "remove", "reason": "describes another project",
         "source": 12, "reviewed_by": None}
    e.update(kw)
    return {k: v for k, v in e.items() if v is not ...}


IMPORT = {"id": "imp", "kind": "import", "from": B, "dependency": A, "commit": KB, "imported": "main",
          "evidence": {"file": "b/shared.py", "line": 3, "text": "w = LazyImport('import writer')"},
          "reason": "imported through a lazy-import string", "source": 7, "reviewed_by": None}


class ApplyTest(unittest.TestCase):
    def test_remove(self):
        out, hits = corrections.apply_claims(CLAIMS, [entry()])
        self.assertEqual(hits, {"e1": 1})
        self.assertEqual([(c["repo"], c["term"]) for c in out], [(A, "matpower"), (B, "matpower")])
        self.assertEqual(len(CLAIMS), 3, "the input isn't changed")

    def test_role(self):
        e = entry(term="matpower", role="reads", method="code", file=..., action="role", to="writes")
        out, hits = corrections.apply_claims(CLAIMS, [e])
        self.assertEqual(hits, {"e1": 1})
        self.assertEqual((out[1]["role"], out[1]["corrected"]), ("writes", "e1"))
        self.assertEqual(CLAIMS[1]["role"], "reads")

    def test_narrowed_by_file_and_line(self):
        self.assertEqual(corrections.apply_claims(CLAIMS, [entry(term="matpower", role="reads", method="code",
                                                                 file="src/io.py", line=11)])[1], {"e1": 0})

    def test_commit_must_match(self):
        self.assertEqual(corrections.apply_claims(CLAIMS, [entry(commit="3" * 40)])[1], {"e1": 0})

    def test_import(self):
        out, hits = corrections.apply_deplinks([DEPLINK], [IMPORT])
        self.assertEqual(hits, {"imp": 1})
        self.assertEqual(out[0]["import"], {"imported": "main", "names": ["writer"], "names_from": "source tree",
                                            "corrected": "imp", "evidence": IMPORT["evidence"]})
        self.assertEqual(DEPLINK["import"]["imported"], "no")


class LinksFollowTest(unittest.TestCase):
    TERMS = {"matpower": {"kind": "format", "semantic": True}, "netcdf": {"kind": "format"}}

    def build(self, claims, deplinks=()):
        tools = [(links.tool_key(r), [c for c in claims if c["repo"] == r]) for r in (A, B)]
        return links.build_links(tools, self.TERMS, list(deplinks))

    def test_removed_claim_makes_no_link(self):
        self.assertEqual([l["tier"] for l in self.build(CLAIMS)], ["domain"])
        e = entry(term="matpower", role="reads", method="code", file=...)
        self.assertEqual(self.build(corrections.apply_claims(CLAIMS, [e])[0]), [])

    def test_corrected_import_reaches_links_json(self):
        fixed = corrections.apply_deplinks([DEPLINK], [IMPORT])[0]
        row = links.compact(self.build(CLAIMS, fixed))["links"]["direct"][0]
        self.assertEqual(row[4], ["main", "b/shared.py", 3, "imp"])
        row = links.compact(self.build(CLAIMS, [DEPLINK]))["links"]["direct"][0]
        self.assertEqual(row[4], ["no"])


class CheckTest(unittest.TestCase):
    def problems(self, entries, claims=CLAIMS, deplinks=(DEPLINK,)):
        return corrections.check(entries, list(claims), list(deplinks), ROOT)

    def test_valid(self):
        self.assertEqual(self.problems([entry(), IMPORT]), [])

    def test_stale_claim_entry(self):
        """A re-map read the tool at a new commit: the entry matches nothing and is reported."""
        p = self.problems([entry(commit="3" * 40)])
        self.assertEqual(len(p), 1)
        self.assertIn("e1: stale: matches no claim", p[0])

    def test_stale_import_entry(self):
        self.assertIn("stale: no direct link", self.problems([dict(IMPORT, commit="3" * 40)])[0])

    def test_import_already_found(self):
        found = dict(DEPLINK, **{"import": {"imported": "main", "names": ["writer"], "names_from": "source tree"}})
        self.assertIn("already finds `main`", self.problems([IMPORT], deplinks=[found])[0])

    def test_schema(self):
        self.assertTrue(self.problems([entry(action="role")]), "a role change needs `to`")
        self.assertTrue(self.problems([entry(to="reads")]), "`to` only with action role")
        self.assertTrue(self.problems([entry(source="#12")]), "an issue is a number")
        self.assertTrue(self.problems([{k: v for k, v in IMPORT.items() if k != "evidence"}]), "main needs evidence")
        self.assertTrue(self.problems([dict(IMPORT, term="netcdf")]), "an import entry names no claim")
        self.assertTrue(self.problems([entry(commit="abc1234")]), "a full commit hash")

    def test_other_checks(self):
        self.assertIn("duplicate id", "\n".join(self.problems([entry(), entry()])))
        self.assertIn("more than one entry", "\n".join(self.problems([entry(), entry(id="e2")])))
        role = entry(term="matpower", role="reads", method="code", file=..., action="role", to="uses")
        self.assertIn("can't become uses", "\n".join(self.problems([role])))
        same = entry(term="matpower", role="reads", method="code", file=..., action="role", to="reads")
        self.assertIn("already has", "\n".join(self.problems([same])))
        self.assertIn("no file", "\n".join(self.problems([entry(source="tests/accuracy/none.yml#c-1")])))
        self.assertIn("isn't in", "\n".join(self.problems([entry(source="tests/accuracy/claims-readme.yml#c-0000000000")])))
        self.assertEqual(self.problems([entry(source="tests/accuracy/claims-readme.yml#c-5a1d05e871")]), [])


class ValidateTest(unittest.TestCase):
    """corrections.validate on files, as `python -m plugmap validate` runs it."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "claims"))
        with open(os.path.join(self.tmp, "claims", "demo.jsonl"), "w", encoding="utf-8") as f:
            f.writelines(json.dumps(c) + "\n" for c in CLAIMS)
        with open(os.path.join(self.tmp, "deplinks.json"), "w", encoding="utf-8") as f:
            json.dump({"links": [DEPLINK]}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def validate(self, entries):
        path = os.path.join(self.tmp, "corrections.yml")
        with open(path, "w", encoding="utf-8") as f:
            yaml.safe_dump({"corrections": entries}, f)
        return corrections.validate(path, os.path.join(self.tmp, "claims"), os.path.join(self.tmp, "deplinks.json"), ROOT)

    def test_stale_entry_fails(self):
        self.assertEqual(self.validate([entry(), IMPORT]), [])
        # The tool was read again at a new commit: both entries go stale and validate reports them.
        with open(os.path.join(self.tmp, "claims", "demo.jsonl"), "w", encoding="utf-8") as f:
            f.writelines(json.dumps(dict(c, commit="3" * 40)) + "\n" for c in CLAIMS)
        with open(os.path.join(self.tmp, "deplinks.json"), "w", encoding="utf-8") as f:
            json.dump({"links": [dict(DEPLINK, commit="3" * 40)]}, f)
        p = self.validate([entry(), IMPORT])
        self.assertEqual(len(p), 2)
        self.assertTrue(all(": stale: " in x for x in p))

    def test_cli_exits_on_a_stale_entry(self):
        from unittest import mock

        from plugmap import cli
        stale = lambda: corrections.check([entry(commit="3" * 40)], CLAIMS, [DEPLINK], ROOT)  # noqa: E731
        with mock.patch.object(corrections, "validate", stale), mock.patch("builtins.print"), \
                self.assertRaises(SystemExit) as cm:
            cli.main(["validate"])
        self.assertEqual(cm.exception.code, 1)

    def test_no_file_no_problems(self):
        self.assertEqual(corrections.validate(os.path.join(self.tmp, "none.yml")), [])


class CommittedTest(unittest.TestCase):
    def test_committed_file_applies(self):
        self.assertEqual(corrections.validate(), [], "run `python -m plugmap validate`")

    def test_first_entries_are_unreviewed(self):
        """The entries found by the AI agent's accuracy check carry reviewed_by: null until a person
        confirms them, and the site says so."""
        for e in corrections.load():
            if isinstance(e["source"], str) and e["source"].startswith("tests/accuracy/"):
                self.assertIsNone(e["reviewed_by"], e["id"])


if __name__ == "__main__":
    unittest.main()
