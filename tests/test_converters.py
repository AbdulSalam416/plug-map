"""Converters (plugmap/converters.py): tools that read one term and write another in their own code.
Terms are synthetic, so the tests don't depend on the vocabulary files."""
import unittest

from plugmap.converters import build_converters, compact

TERMS = {
    "a": {"kind": "format"},
    "b": {"kind": "format", "semantic": True},
    "c": {"kind": "ecosystem"},
    "plain": {"kind": "generic"},  # CSV-like: never part of a conversion
}


def code(term, role, where="main", **kw):
    c = {"term": term, "role": role, "method": "code", "weak": False, "where": where}
    c.update(kw)
    return c


def pairs(tools):
    return {(p["from"], p["to"]): p["tools"] for p in build_converters(tools, TERMS)}


class ConverterRulesTest(unittest.TestCase):
    def test_reads_one_writes_another(self):
        out = pairs([("t", [code("a", "reads"), code("b", "writes")])])
        self.assertEqual(out, {("a", "b"): [{"tool": "t", "r": 0, "w": 1}]})

    def test_every_pair_both_ways(self):
        out = pairs([("t", [code("a", "reads"), code("b", "reads"), code("a", "writes"), code("b", "writes")])])
        self.assertEqual(set(out), {("a", "b"), ("b", "a")}, "a term is never converted into itself")
        self.assertEqual(out[("a", "b")][0], {"tool": "t", "r": 0, "w": 3})

    def test_same_rules_as_links(self):
        for claims in ([code("a", "reads", where="tests"), code("b", "writes")],
                       [code("a", "reads"), code("b", "writes", where="examples")],
                       [code("a", "reads"), {"term": "b", "role": "uses", "method": "dependency", "weak": False}],
                       [code("a", "reads"), {"term": "b", "role": "writes", "method": "readme", "weak": False}],
                       [code("a", "reads"), code("b", "writes", weak=True)],
                       [code("plain", "reads"), code("b", "writes")],
                       [code("a", "reads"), code("plain", "writes")],
                       [code("a", "reads"), code("unknown", "writes")],
                       [code("a", "speaks"), code("b", "writes")]):
            self.assertEqual(pairs([("t", claims)]), {}, claims)

    def test_one_tool_only(self):
        self.assertEqual(pairs([("r", [code("a", "reads")]), ("w", [code("b", "writes")])]), {},
                         "the read and the write must be in the same tool")
        both = [code("a", "reads"), code("b", "writes")]
        self.assertEqual(len(pairs([("t", both), ("t", both)])[("a", "b")]), 1, "a tool listed twice counts once")

    def test_order_most_tools_first(self):
        out = build_converters([("t1", [code("c", "reads"), code("a", "writes")]),
                                ("t2", [code("a", "reads"), code("b", "writes"), code("c", "writes")]),
                                ("t3", [code("a", "reads"), code("b", "writes")])], TERMS)
        self.assertEqual([(p["from"], p["to"], len(p["tools"])) for p in out],
                         [("a", "b", 2), ("a", "c", 1), ("c", "a", 1)])
        self.assertEqual([t["tool"] for t in out[0]["tools"]], ["t2", "t3"], "tools in site order")

    def test_compact(self):
        out = compact(build_converters([("t1", [code("a", "reads"), code("b", "writes")]),
                                        ("t2", [code("plain", "reads"), code("a", "reads"), code("b", "writes")])], TERMS))
        self.assertEqual(out, {"tools": ["t1", "t2"], "pairs": [["a", "b", [[0, 0, 1], [1, 1, 2]]]]})


if __name__ == "__main__":
    unittest.main()
