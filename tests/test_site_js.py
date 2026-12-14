"""Checks on site/app.js that need no browser."""
import collections
import os
import re
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site", "app.js")


class AppJs(unittest.TestCase):
    def test_top_level_function_names_are_unique(self):
        # app.js is one IIFE whose top-level functions are indented two spaces. A second
        # declaration with the same name silently replaces the first everywhere (hoisting),
        # as when the report page's reportMissing replaced the tool page's missing-plug link.
        with open(APP, encoding="utf-8") as f:
            names = re.findall(r"^  function ([A-Za-z_$][\w$]*)\s*\(", f.read(), re.M)
        self.assertGreater(len(names), 20)
        dup = sorted(n for n, k in collections.Counter(names).items() if k > 1)
        self.assertEqual(dup, [], f"declared more than once in site/app.js: {dup}")


if __name__ == "__main__":
    unittest.main()
