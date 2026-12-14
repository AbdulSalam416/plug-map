"""Accuracy numbers from verdict files (plugmap/accuracy.py). Fixture verdicts only: no network,
no cached clones."""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

from plugmap import accuracy, aggregate

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "accuracy")


def fixture(name):
    return accuracy.load(os.path.join(FIXTURES, name + ".yml"))


class WilsonTest(unittest.TestCase):
    def test_known_values(self):
        # Reference values from the Wilson score formula with z = 1.96.
        self.assertEqual(accuracy.wilson(0, 10), [0.0, 0.278])
        self.assertEqual(accuracy.wilson(10, 10), [0.722, 1.0])
        self.assertEqual(accuracy.wilson(5, 10), [0.237, 0.763])
        self.assertEqual(accuracy.wilson(48, 50), [0.865, 0.989])

    def test_no_items(self):
        self.assertIsNone(accuracy.wilson(0, 0))

    def test_interval_contains_the_estimate(self):
        for k in range(0, 31):
            lo, hi = accuracy.wilson(k, 30)
            self.assertLessEqual(lo, k / 30)
            self.assertGreaterEqual(hi, k / 30)


class ClaimStratumTest(unittest.TestCase):
    def setUp(self):
        self.s = accuracy.summarize_stratum(fixture("claims-x"))

    def test_counts_only_items_with_a_verdict(self):
        self.assertEqual(self.s["n_checked"], 4)
        self.assertEqual(self.s["not_checked"], 1)
        self.assertEqual(self.s["n_correct"], 2)

    def test_unclear_counts_against_precision(self):
        self.assertEqual(self.s["precision"], 0.5)
        self.assertEqual(self.s["wilson95"], accuracy.wilson(2, 4))
        self.assertEqual(self.s["verdicts"], {"correct": 2, "wrong_term": 0, "wrong_role": 0,
                                              "not_io": 1, "unclear": 1})

    def test_person_confirmed_vs_agent_only(self):
        self.assertEqual(self.s["confirmed_by_person"], 1)
        self.assertEqual(self.s["agent_only"], 3)

    def test_sample_metadata(self):
        self.assertEqual((self.s["seed"], self.s["drawn"], self.s["population"]), (7, "2026-01-02", 40))
        self.assertEqual(self.s["skipped_at_draw"], 1)


class LinkStratumTest(unittest.TestCase):
    def setUp(self):
        self.s = accuracy.summarize_stratum(fixture("links-x"))

    def test_stated_precision(self):
        self.assertEqual((self.s["n_correct"], self.s["n_checked"]), (3, 4))
        self.assertEqual(self.s["verdicts"], {"correct": 3, "wrong": 1, "unclear": 0})

    def test_fit_distribution_and_rates(self):
        self.assertEqual(self.s["fit"], {"fits": 1, "partly": 1, "format_only": 1, "no": 1, "unknown": 0})
        self.assertEqual(self.s["fit_rate"], {"k": 1, "n": 4, "rate": 0.25, "wilson95": accuracy.wilson(1, 4)})
        self.assertEqual(self.s["fit_or_partly_rate"]["k"], 2)

    def test_evidence_lines(self):
        self.assertEqual(self.s["evidence_ok"]["k"], 2)
        self.assertEqual(self.s["evidence_ok"]["n"], 4)


class DepLinkStratumTest(unittest.TestCase):
    def test_by_scope(self):
        s = accuracy.summarize_stratum(fixture("links-deps-x"))
        self.assertEqual(s["fit"], {"fits": 1, "partly": 1, "no": 1, "unknown": 0})
        self.assertEqual(s["by_scope"]["runtime"]["fit"], {"fits": 1, "partly": 0, "no": 1, "unknown": 0})
        self.assertEqual(s["by_scope"]["dev"]["n_checked"], 1)
        self.assertNotIn("optional", s["by_scope"])
        self.assertNotIn("fit_or_partly_rate", s)


class ValidateTest(unittest.TestCase):
    def test_fixtures_are_valid(self):
        for name in ("claims-x", "links-x", "links-deps-x"):
            self.assertEqual(accuracy.validate(fixture(name)), [], name)

    def test_rejects_unknown_values(self):
        s = copy.deepcopy(fixture("claims-x"))
        s["items"][0]["verdict"] = "mostly"
        self.assertTrue(any("verdict 'mostly'" in p for p in accuracy.validate(s)))
        s = copy.deepcopy(fixture("links-x"))
        s["items"][0]["fit"] = "format_only_ish"
        self.assertTrue(any("fit" in p for p in accuracy.validate(s)))
        s = copy.deepcopy(fixture("links-deps-x"))
        s["items"][0]["fit"] = "format_only"  # not a dependency-link value
        self.assertTrue(accuracy.validate(s))

    def test_verdict_needs_reason_and_confirmation_needs_verdict(self):
        s = copy.deepcopy(fixture("claims-x"))
        s["items"][1]["reason"] = ""
        s["items"][4]["confirmed_by"] = "Jane Doe"
        problems = accuracy.validate(s)
        self.assertTrue(any("needs a reason" in p for p in problems))
        self.assertTrue(any("confirmed_by set but no verdict" in p for p in problems))

    def test_duplicate_ids(self):
        s = copy.deepcopy(fixture("links-x"))
        s["items"][1]["id"] = s["items"][0]["id"]
        self.assertTrue(any("duplicate" in p for p in accuracy.validate(s)))


class BuildTest(unittest.TestCase):
    def test_writes_summary_for_every_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "accuracy.json")
            accuracy.build(FIXTURES, out)
            with open(out, encoding="utf-8") as f:
                data = json.load(f)
        self.assertEqual(set(data["strata"]), {"claims-x", "links-x", "links-deps-x"})
        self.assertEqual(data["checked"], 4 + 4 + 3)
        self.assertEqual(data["confirmed_by_person"], 2)
        self.assertEqual(data["agent_only"], 9)
        self.assertEqual(data["sample"]["seed"], 7)
        self.assertEqual(data["sample"]["data_snapshot"], {"demo": "2026-01-01"})

    def test_build_refuses_invalid_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = fixture("claims-x")
            s["items"][0]["verdict"] = "yes"
            accuracy.dump(s, os.path.join(tmp, "claims-x.yml"))
            with self.assertRaises(SystemExit):
                accuracy.build(tmp, os.path.join(tmp, "accuracy.json"))

    def test_same_input_same_output(self):
        a = json.dumps(accuracy.summarize([fixture(n) for n in ("links-x", "claims-x")]))
        b = json.dumps(accuracy.summarize([fixture(n) for n in ("claims-x", "links-x")]))
        self.assertEqual(a, b)


class SiteCopyTest(unittest.TestCase):
    """The site reads the numbers from site/data/accuracy.json, a copy that `plugmap site` makes of
    data/accuracy.json, so there is one source and nothing to edit by hand."""

    def build(self, tmp, source):
        site = os.path.join(tmp, "site")
        patches = [mock.patch.object(aggregate, name, os.path.join(tmp, path)) for name, path in
                   (("CLAIMS_DIR", "claims"), ("TOOLS_DIR", "tools"), ("SITE_DATA", "site"),
                    ("SNAPSHOTS", "snapshots.json"), ("PROPOSALS", "proposals.yml"), ("DEPLINKS", "deplinks.json"))]
        patches += [mock.patch.object(aggregate, "ACCURACY", source),
                    mock.patch.object(aggregate, "load_config", lambda: {"categories": []}),
                    mock.patch.object(aggregate, "category_counts", lambda: {})]
        for p in patches:
            p.start()
        try:
            return aggregate.build_site_data(log=lambda *a: None), os.path.join(site, "accuracy.json")
        finally:
            for p in patches:
                p.stop()

    def test_copied_as_is(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, "accuracy.json")
            accuracy.build(FIXTURES, source)
            index, copy_path = self.build(tmp, source)
            with open(source, "rb") as a, open(copy_path, "rb") as b:
                self.assertEqual(a.read(), b.read())
            self.assertIs(index["accuracy"], True)
            os.remove(source)
            index, copy_path = self.build(tmp, source)
            self.assertFalse(os.path.exists(copy_path), "no source, no stale copy")
            self.assertIs(index["accuracy"], False)

    def test_site_copy_is_in_sync(self):
        site_copy = os.path.join(aggregate.SITE_DATA, "accuracy.json")
        with open(accuracy.ACCURACY, "rb") as a, open(site_copy, "rb") as b:
            self.assertEqual(a.read(), b.read(), "run python -m plugmap site")


if __name__ == "__main__":
    unittest.main()
