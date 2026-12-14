"""The per-category summary in the scheduled re-map pull request."""
import json
import os
import shutil
import tempfile
import unittest

from plugmap.remap_summary import category_stats, summary


def _write(root, slug, snapshot, tools, claims):
    os.makedirs(os.path.join(root, "claims"), exist_ok=True)
    os.makedirs(os.path.join(root, "tools"), exist_ok=True)
    with open(os.path.join(root, "claims", slug + ".jsonl"), "w", encoding="utf-8") as f:
        f.writelines(json.dumps(c) + "\n" for c in claims)
    with open(os.path.join(root, "tools", slug + ".json"), "w", encoding="utf-8") as f:
        json.dump(tools, f)
    path = os.path.join(root, "snapshots.json")
    snaps = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            snaps = json.load(f)
    snaps[slug] = snapshot
    with open(path, "w", encoding="utf-8") as f:
        json.dump(snaps, f)


WRITES = {"term": "netcdf", "role": "writes", "method": "code"}
TEST_ONLY = {"term": "hdf5", "role": "writes", "method": "code", "where": "tests"}
README = {"term": "cim", "role": "uses", "method": "readme"}
WEAK = {"term": "netcdf", "role": "uses", "method": "dependency", "weak": True}


class RemapSummaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.before, self.after = os.path.join(self.tmp, "before"), os.path.join(self.tmp, "after")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_counts(self):
        _write(self.before, "renewable-energy", "2026-10-11", [{"read": True}, {"read": False}],
               [WRITES, TEST_ONLY, README, WEAK])
        stats = category_stats(self.before)["renewable-energy"]
        self.assertEqual(stats, {"snapshot": "2026-10-11", "extracted": "2026-10-11", "tools": 2, "read": 1,
                                 "claims": 3, "rw": 1},
                         "weak claims and test-only calls are left out, as on the site; one date reads as both")

    def test_changes_per_category(self):
        _write(self.before, "renewable-energy", "2026-10-11", [{"read": True}], [WRITES])
        _write(self.after, "renewable-energy", {"read": "2026-11-01", "read_from": "2026-11-01", "extracted": "2026-11-01"},
               [{"read": True}, {"read": True}], [WRITES, README])
        _write(self.after, "energy-storage", {"read": "2026-11-01", "read_from": "2026-11-01", "extracted": "2026-11-01"},
               [{"read": True}], [README])
        table = summary(self.before, self.after)
        self.assertIn("| Renewable Energy | 2026-10-11 → 2026-11-01 | 2026-10-11 → 2026-11-01 | 1 → 2 (+1) / 2 "
                      "| 1 → 2 (+1) | 1 |", table)
        self.assertIn("| Energy Storage | 2026-11-01 (new) | 2026-11-01 (new) | 1 (new) / 1 | 1 (new) | 0 (new) |", table)

    def test_reextraction_keeps_the_read_date(self):
        _write(self.before, "renewable-energy", "2026-10-11", [{"read": True}], [WRITES])
        _write(self.after, "renewable-energy", {"read": "2026-10-11", "read_from": "2026-10-11", "extracted": "2026-12-20"},
               [{"read": True}], [WRITES, README])
        self.assertIn("| Renewable Energy | 2026-10-11 | 2026-10-11 → 2026-12-20 | 1 / 1 | 1 → 2 (+1) | 1 |",
                      summary(self.before, self.after))


if __name__ == "__main__":
    unittest.main()
