"""The report's numbers (plugmap/report.py), on small synthetic inputs, so the tests don't depend on
the vocabulary files; and one check that site/data/report.json matches the committed data."""
import json
import os
import tempfile
import unittest

from plugmap import report

R, W, S = {"role": "reads"}, {"role": "writes"}, {"role": "speaks"}
TERMS = {
    "box": {"kind": "format", "layer": "core", "code": [R, W]},                       # a container format
    "dom": {"kind": "format", "layer": "core", "semantic": True, "code": [R, R, W]},
    "dom2": {"kind": "ecosystem", "layer": "energy", "semantic": True, "code": [R, W]},
    "readonly": {"kind": "format", "layer": "core", "code": [R]},                     # no write pattern
    "plain": {"kind": "generic", "layer": "core", "code": [R, W]},                    # CSV-like
    "p_code": {"kind": "protocol", "layer": "energy", "code": [S]},
    "p_tests": {"kind": "standard", "layer": "core", "code": [S]},
    "p_codenone": {"kind": "protocol", "layer": "core", "code": [S]},
    "p_dep": {"kind": "standard", "layer": "core"},                                   # no code pattern
    "p_readme": {"kind": "protocol", "layer": "energy"},
    "p_none": {"kind": "protocol", "layer": "core"},
    "p_other_pack": {"kind": "protocol", "layer": "water"},
}


def dep(frm, to, scope="runtime", imported="main"):
    d = {"from": "https://github.com/o/" + frm, "to": "https://github.com/o/" + to, "scope": scope}
    if imported is not None:
        d["import"] = {"imported": imported}
    return d


def claim(repo, term, role, method="code", where="main", weak=False):
    c = {"repo": "https://github.com/o/" + repo, "term": term, "role": role, "method": method, "weak": weak}
    if method == "code":
        c["where"] = where
    return c


def rate_of(r):
    return (r["k"], r["n"])


class DirectTest(unittest.TestCase):
    def setUp(self):
        self.deplinks = [
            dep("a", "lib"), dep("b", "lib"), dep("c", "lib", imported="no"),
            dep("d", "lib", scope="optional", imported="examples_or_tests"),
            dep("a", "other"), dep("b", "other", scope="optional"),
            dep("e", "lib", scope="dev", imported="no"),   # dev: makes no link, not counted
            dep("f", "other", imported=None),             # no import result recorded
        ]
        self.names = {"github.com/o/lib": "Lib", "github.com/o/c": "C"}

    def test_counts_only_link_scopes(self):
        s = report.direct_summary(self.deplinks, self.names, top_min=3)
        self.assertEqual(s["links"], 7)
        self.assertEqual(s["dev_not_counted"], 1)
        self.assertEqual(s["by_scope"]["runtime"]["links"], 5)
        self.assertEqual(s["by_scope"]["optional"]["links"], 2)
        self.assertEqual(s["imported"], {"main": 4, "examples_or_tests": 1, "no": 1, "unknown": 1})
        self.assertEqual(rate_of(s["imported_rate"]), (4, 7))
        self.assertEqual(s["dependents"], 5)   # a, b, c, d, f
        self.assertEqual(s["depended_on"], 2)  # lib, other

    def test_top_tools_and_threshold(self):
        s = report.direct_summary(self.deplinks, self.names, top_min=3)
        self.assertEqual([(t["key"], t["dependents"]) for t in s["top"]],
                         [("github.com/o/lib", 4), ("github.com/o/other", 3)])
        lib = s["top"][0]
        self.assertEqual(lib["name"], "Lib")
        self.assertEqual((lib["main"], lib["examples_or_tests"], lib["no"], lib["unknown"]), (2, 1, 1, 0))
        self.assertEqual(s["top"][1]["name"], "github.com/o/other", "falls back to the key without a name")
        self.assertEqual(len(report.direct_summary(self.deplinks, self.names, top_min=4)["top"]), 1)

    def test_not_imported_lists_every_link_without_a_main_import(self):
        rows = report.direct_summary(self.deplinks, self.names)["not_imported"]
        self.assertEqual([(r["from"], r["to"], r["imported"]) for r in rows], [
            ("github.com/o/d", "github.com/o/lib", "examples_or_tests"),
            ("github.com/o/c", "github.com/o/lib", "no"),
            ("github.com/o/f", "github.com/o/other", "unknown"),
        ])
        self.assertEqual(rows[1]["from_name"], "C")

    def test_sample_counts_runtime_and_optional_only(self):
        stratum = {"by_scope": {"runtime": {"n_checked": 16, "fit": {"fits": 15}},
                                "optional": {"n_checked": 10, "fit": {"fits": 9}},
                                "dev": {"n_checked": 4, "fit": {"fits": 0}}},
                   "import_ok": {"k": 30, "n": 30}}
        s = report.direct_sample(stratum)
        self.assertEqual(rate_of(s["imported"]), (24, 26))
        self.assertEqual(s["import_ok"], {"k": 30, "n": 30})
        self.assertEqual(rate_of(report.direct_sample(None)["imported"]), (0, 0))


class DomainTest(unittest.TestCase):
    def test_links_per_format_and_sampled_fits(self):
        rows = [[0, 1, [["dom", 0, 0], ["box", 1, 1]]],
                [1, 2, [["dom", 0, 0]]],
                [2, 3, [["dom", 0, 0], ["dom2", 1, 1]]],   # counts under both formats
                [3, 4, [["dom2", 0, 0]]],
                [4, 5, [["dom2", 0, 0]]]]
        items = [
            {"id": "x1", "fit": "fits", "reason": "general importer",
             "writer": {"name": "W", "repo": "https://github.com/o/w/"}, "reader": {"name": "R", "repo": "https://github.com/o/r"},
             "terms": [{"term": "box", "writer": {"url": "u-box-w"}},
                       {"term": "dom2", "basis": True, "writer": {"url": "u-w"}, "reader": {"url": "u-r"}}]},
            {"id": "x2", "fit": "partly", "writer": {"name": "W", "repo": "x"}, "reader": {"name": "R", "repo": "y"},
             "terms": [{"term": "dom", "basis": True}]},
            {"id": "x3", "fit": "no", "writer": {"name": "W", "repo": "x"}, "reader": {"name": "R", "repo": "y"},
             "terms": [{"term": "dom", "basis": True}]},
        ]
        stratum = {"n_checked": 3, "population": 5, "fit": {"fits": 1, "partly": 1, "no": 1},
                   "fit_rate": {"k": 1, "n": 3}}
        s = report.domain_summary(rows, TERMS, items, stratum)
        self.assertEqual(s["links"], 5)
        self.assertEqual([(t["term"], t["links"], t["sampled"]) for t in s["by_term"]], [("dom", 3, 2), ("dom2", 3, 1)])
        self.assertEqual(s["by_term"][0]["fit"]["partly"], 1)
        self.assertEqual(s["by_term"][1]["fit"]["fits"], 1)
        self.assertEqual(len(s["fits"]), 1)
        f = s["fits"][0]
        self.assertEqual((f["writer"]["key"], f["reader"]["key"], f["terms"]), ("github.com/o/w", "github.com/o/r", ["dom2"]))
        self.assertEqual((f["writer"]["url"], f["reader"]["url"]), ("u-w", "u-r"), "the lines of the term behind the tier")
        self.assertEqual(s["sample"]["fit_rate"], {"k": 1, "n": 3})


class TierTest(unittest.TestCase):
    def test_links_and_fit_per_tier(self):
        strata = {"links-domain": {"n_checked": 30, "population": 400, "fit": {"fits": 5}, "fit_rate": {"k": 5, "n": 30}},
                  "links-names": {"n_checked": 20, "population": 21, "fit": {"fits": 1}, "fit_rate": {"k": 1, "n": 20}},
                  "links-container": {"n_checked": 30, "population": 6000, "fit": {"fits": 0}, "fit_rate": {"k": 0, "n": 30}}}
        direct = {"imported": {"k": 24, "n": 26}}
        s = report.tier_summary({"direct": 150, "domain": 400, "names": 21, "container": 6000}, strata, direct)
        self.assertEqual(s["total"], 6571)
        self.assertEqual([r["tier"] for r in s["tiers"]], ["direct", "domain", "names", "container"])
        self.assertEqual(s["tiers"][0]["measure"], "imported")
        self.assertEqual(s["tiers"][0]["sample"], {"k": 24, "n": 26})
        self.assertEqual(s["tiers"][3]["sample"], {"k": 0, "n": 30})
        self.assertEqual(rate_of(s["format_links_fit"]), (6, 80), "format tiers only, not direct")

    def test_terms_behind_each_tier(self):
        by_tier = {"direct": [[0, 1, [["box", 0, 0]]]],
                   "domain": [[0, 1, [["dom", 0, 0], ["box", 1, 1]]], [1, 2, [["dom2", 0, 0]]], [2, 3, [["dom", 0, 0]]]],
                   "names": [[0, 1, [["box", 0, 0, ["era5:t2m"]], ["box2", 1, 1]]]],
                   "container": [[0, 1, [["box", 0, 0], ["box2", 1, 1]]], [1, 2, [["box", 0, 0]]]]}
        terms = dict(TERMS, box2={"kind": "format"})
        self.assertEqual(report.tier_terms(by_tier["direct"], "direct", terms), [])
        self.assertEqual(report.tier_terms(by_tier["domain"], "domain", terms),
                         [{"term": "dom", "links": 2}, {"term": "dom2", "links": 1}])
        self.assertEqual(report.tier_terms(by_tier["names"], "names", terms), [{"term": "box", "links": 1}])
        self.assertEqual(report.tier_terms(by_tier["container"], "container", terms, top=1), [{"term": "box", "links": 2}])

    def test_missing_stratum(self):
        s = report.tier_summary({"direct": 1}, {}, {"imported": None})
        self.assertIsNone(s["tiers"][1]["sample"])
        self.assertEqual(rate_of(s["format_links_fit"]), (0, 0))
        self.assertIsNone(s["format_links_estimate"], "no checked format tier, no estimate")

    def test_stratified_estimate_weights_by_tier_size(self):
        strata = {"links-domain": {"n_checked": 30, "population": 400, "fit": {"fits": 6}, "fit_rate": {"k": 6, "n": 30}},
                  "links-names": {"n_checked": 20, "population": 21, "fit": {"fits": 1}, "fit_rate": {"k": 1, "n": 20}},
                  "links-container": {"n_checked": 30, "population": 3579, "fit": {"fits": 0}, "fit_rate": {"k": 0, "n": 30}}}
        s = report.tier_summary({"direct": 9, "domain": 400, "names": 21, "container": 3579}, strata, {"imported": {"k": 0, "n": 0}})
        est = s["format_links_estimate"]
        # (400 * 6/30 + 21 * 1/20 + 3579 * 0) / 4000
        self.assertAlmostEqual(est["rate"], round(81.05 / 4000, 4))
        self.assertEqual(est["links"], 4000)
        self.assertEqual([(w["tier"], w["weight"]) for w in est["weights"]],
                         [("domain", 0.1), ("names", round(21 / 4000, 4)), ("container", 0.8948)])
        self.assertEqual(rate_of(s["format_links_fit"]), (7, 80), "the plain pooled count is kept")
        self.assertNotIn("wilson95", s["format_links_fit"], "no interval on the pooled count")
        self.assertTrue(s["tiers"][2]["whole"], "20 of 21 checked: nearly the whole tier")
        self.assertFalse(s["tiers"][1]["whole"])


class GapsTest(unittest.TestCase):
    def setUp(self):
        self.claims = [
            claim("a", "box", "reads"), claim("b", "box", "reads"), claim("c", "box", "writes"),
            claim("a", "box", "reads", where="tests"),          # same tool again: counted once
            claim("d", "box", "writes", where="tests"),          # only in tests: not counted
            claim("e", "box", "writes", weak=True),              # weak: not counted
            dict(claim("f", "box", "writes"), where=None),       # no `where`: not counted as main code
            claim("a", "dom", "writes"), claim("b", "dom", "writes"), claim("c", "dom", "reads"),
            claim("a", "readonly", "reads"), claim("b", "readonly", "reads"),
            claim("a", "plain", "reads"), claim("a", "plain", "writes"),   # generic: left out
            claim("a", "unknown_term", "reads"),                 # not in the vocabulary
            claim("a", "p_code", "speaks"), claim("b", "p_code", "uses", method="readme"),
            claim("c", "p_tests", "speaks", where="tests"),
            claim("a", "p_dep", "uses", method="dependency"), claim("b", "p_dep", "uses", method="readme"),
            claim("b", "p_readme", "uses", method="readme"),
        ]

    def test_read_write_only_for_terms_found_both_ways(self):
        s = report.gaps(self.claims, TERMS, {"core", "energy"})
        self.assertEqual([(r["term"], r["reads"], r["writes"]) for r in s["read_write"]], [("box", 2, 1), ("dom", 1, 2)])
        self.assertEqual(s["read_write"][0]["patterns"], {"reads": 1, "writes": 1})
        self.assertFalse(s["read_write"][0]["lopsided"])
        self.assertTrue(s["read_write"][1]["lopsided"], "2 read patterns, 1 write pattern")
        self.assertEqual([(r["term"], r["reads"], r["writes"], r["missing"]) for r in s["one_way"]],
                         [("readonly", 2, 0, "writes")], "no write pattern: listed apart, not as a gap")

    def test_protocols_by_what_could_be_detected(self):
        p = report.gaps(self.claims, TERMS, {"core", "energy"})["protocols"]
        self.assertEqual(p["total"], 6, "only layers applied to mapped categories")
        self.assertEqual(p["with_code_pattern"], 3)
        det, nod = p["detectable"], p["not_detectable"]
        self.assertEqual([(r["term"], r["tools"]) for r in det["in_code"]], [("p_code", 1)])
        self.assertEqual([(r["term"], r["tools"]) for r in det["only_elsewhere"]], [("p_tests", 1)])
        self.assertEqual(det["nowhere"], ["p_codenone"])
        self.assertEqual([(r["term"], r["tools"]) for r in nod["in_dependency"]], [("p_dep", 1)])
        self.assertEqual([(r["term"], r["tools"]) for r in nod["readme_only"]], [("p_readme", 1)])
        self.assertEqual(nod["nowhere"], ["p_none"])
        self.assertEqual(det["in_code"][0]["found"], {"code": 1, "code_other": 0, "dependency": 0, "readme": 1})


class RobustnessTest(unittest.TestCase):
    def test_unknown_import_value_counts_as_unknown(self):
        s = report.direct_summary([dep("a", "lib", imported="something_new")], {})
        self.assertEqual(s["imported"]["unknown"], 1)
        self.assertEqual(s["not_imported"][0]["imported"], "unknown")


class SnapshotTest(unittest.TestCase):
    def test_first_and_last(self):
        snaps = {"a": {"read": "2026-10-11", "read_from": "2026-10-01", "extracted": "2026-12-14"},
                 "b": {"read": "2026-11-02", "read_from": "2026-11-02", "extracted": "2026-11-02"}}
        self.assertEqual(report.snapshot_dates(snaps), {"read": {"first": "2026-10-01", "last": "2026-11-02"},
                                                        "extracted": {"first": "2026-11-02", "last": "2026-12-14"}})
        self.assertIsNone(report.snapshot_dates({}))


class SummarizeTest(unittest.TestCase):
    def test_end_to_end(self):
        out = report.summarize(
            deplinks=[dep("a", "lib"), dep("b", "lib", imported="no")],
            claims=[claim("a", "box", "reads"), claim("b", "box", "writes")],
            names={}, terms=TERMS, layers={"core"},
            links={"links": {"direct": [[0, 1, []], [0, 2, []]], "domain": [[0, 1, [["dom", 0, 0]]]], "names": [],
                             "container": [[1, 2, [["box", 0, 0]]]]}},
            accuracy={"checked": 280, "confirmed_by_person": 3, "agent_only": 277,
                      "sample": {"drawn": "2026-12-14", "seed": 1},
                      "strata": {"links-deps": {"by_scope": {"runtime": {"n_checked": 2, "fit": {"fits": 1}}}}}},
            domain_items=[], snaps={"x": {"read": "2026-10-11", "read_from": "2026-10-11", "extracted": "2026-12-14"}})
        self.assertEqual(out["sample"]["confirmed_by_person"], 3)
        self.assertEqual(out["tiers"]["total"], 4)
        self.assertEqual([r["links"] for r in out["tiers"]["tiers"]], [2, 1, 0, 1])
        self.assertEqual(out["direct"]["sample"]["imported"], {"k": 1, "n": 2})
        self.assertEqual(out["direct"]["imported"]["no"], 1)
        self.assertEqual(out["domain"]["by_term"][0]["term"], "dom")
        self.assertEqual(out["snapshot"]["extracted"]["last"], "2026-12-14")


class BuildTest(unittest.TestCase):
    def test_committed_report_matches_the_data(self):
        """site/data/report.json is what report.py makes from the committed files, as CI checks
        data/accuracy.json against the verdict files. If this fails, rebuild the site data."""
        if not os.path.exists(report.REPORT):
            self.skipTest("no site/data/report.json")
        with open(report.REPORT, encoding="utf-8") as f:
            committed = f.read()
        self.assertEqual(report.dumps(report.compute()), committed)

    def test_missing_inputs_write_nothing_and_remove_an_old_report(self):
        with tempfile.TemporaryDirectory() as d:
            path, missing = os.path.join(d, "report.json"), os.path.join(d, "missing.json")
            for kw in ({"accuracy_path": missing}, {"links_path": missing}):
                with open(path, "w") as f:
                    f.write("{}")
                self.assertIsNone(report.build_report(TERMS, {"core"}, log=lambda *a: None, path=path, **kw))
                self.assertFalse(os.path.exists(path), kw)


if __name__ == "__main__":
    unittest.main()
