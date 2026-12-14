"""Links between tools (plugmap/links.py): which pairs are linked, in which direction, and with what tier.
Terms are synthetic, so the tests don't depend on the vocabulary files."""
import unittest

from plugmap.links import TIERS, build_links, compact, tool_key

TERMS = {
    "box": {"kind": "format"},                     # a container format
    "box2": {"kind": "format"},
    "dom": {"kind": "format", "semantic": True},   # a domain format
    "plain": {"kind": "generic"},                  # CSV-like: never makes a link
}


def code(term, role, where="main", profile=None, **kw):
    c = {"term": term, "role": role, "method": "code", "weak": False, "where": where}
    if profile:
        c["profile"] = profile
    c.update(kw)
    return c


def pairs(tools):
    return {(l["writer"], l["reader"]): l for l in build_links(tools, TERMS)}


class LinkRulesTest(unittest.TestCase):
    def test_writer_to_reader(self):
        links = pairs([("w", [code("box", "writes")]), ("r", [code("box", "reads")])])
        self.assertEqual(list(links), [("w", "r")], "direction runs from the writer to the reader")
        self.assertEqual(links[("w", "r")]["tier"], "container")

    def test_only_main_code_counts(self):
        for writer in ([code("box", "writes", where="tests")], [code("box", "writes", where="examples")],
                       [{"term": "box", "role": "uses", "method": "dependency", "weak": False}],
                       [{"term": "box", "role": "uses", "method": "readme", "weak": False}],
                       [{"term": "box", "role": "writes", "method": "readme", "weak": False}],
                       [code("box", "writes", weak=True)]):
            self.assertEqual(pairs([("w", writer), ("r", [code("box", "reads")])]), {}, writer)
        self.assertEqual(pairs([("w", [code("box", "writes")]), ("r", [code("box", "reads", where="tests")])]), {})

    def test_generic_and_unknown_terms_never_link(self):
        self.assertEqual(pairs([("w", [code("plain", "writes"), code("nope", "writes")]),
                                ("r", [code("plain", "reads"), code("nope", "reads")])]), {})

    def test_no_self_links(self):
        both = [code("box", "reads"), code("box", "writes")]
        self.assertEqual(pairs([("a", both)]), {})
        self.assertEqual(pairs([("a", both), ("a", both)]), {}, "a tool listed twice is still one tool")
        self.assertEqual(set(pairs([("a", both), ("b", both)])), {("a", "b"), ("b", "a")})

    def test_tiers(self):
        container = pairs([("w", [code("box", "writes"), code("box2", "writes")]),
                           ("r", [code("box", "reads"), code("box2", "reads")])])[("w", "r")]
        self.assertEqual(container["tier"], "container")
        self.assertEqual([v["term"] for v in container["terms"]], ["box", "box2"], "one link per pair, through every term")
        domain = pairs([("w", [code("box", "writes"), code("dom", "writes")]),
                        ("r", [code("box", "reads"), code("dom", "reads")])])[("w", "r")]
        self.assertEqual(domain["tier"], "domain", "one domain format is enough")
        names = pairs([("w", [code("dom", "writes"), code("box", "writes", profile=["cf:x"])]),
                       ("r", [code("dom", "reads"), code("box", "reads", profile=["cf:x"])])])[("w", "r")]
        self.assertEqual(names["tier"], "names", "a profile match beats a domain format")
        self.assertEqual(TIERS[:3], ("names", "domain", "container"), "strongest first")

    def test_profile_match(self):
        def link(w_pf, r_pf):
            return pairs([("w", [code("box", "writes", profile=w_pf)]), ("r", [code("box", "reads", profile=r_pf)])])[("w", "r")]
        both = link(["cf:a", "cf:b", "era5:t2m"], ["cf:b", "cf_conventions", "era5:t2m"])
        self.assertEqual((both["tier"], both["terms"][0]["shared"]), ("names", ["cf:b", "era5:t2m"]))
        self.assertEqual(link(["cf:a"], ["cf:b"])["tier"], "container", "different names are no match")
        self.assertEqual(link(["cf:a"], None)["tier"], "container", "names on one side only are no match")
        # The profile has to be on the same term: names in a file for another format don't count.
        other = pairs([("w", [code("box", "writes", profile=["cf:a"]), code("box2", "writes")]),
                       ("r", [code("box", "reads"), code("box2", "reads", profile=["cf:a"])])])[("w", "r")]
        self.assertEqual(other["tier"], "container")

    def test_claim_pointers(self):
        w = [{"term": "box", "role": "uses", "method": "dependency", "weak": False}, code("box", "writes")]
        r = [code("plain", "reads"), code("box", "reads", where="tests"), code("box", "reads")]
        v = pairs([("w", w), ("r", r)])[("w", "r")]["terms"][0]
        self.assertEqual((v["w"], v["r"]), (1, 2), "positions in each tool's claim list")

    def test_compact(self):
        links = build_links([("w", [code("box", "writes", profile=["cf:a"])]),
                             ("r", [code("box", "reads", profile=["cf:a"])]),
                             ("s", [code("box", "reads")])], TERMS)
        out = compact(links)
        self.assertEqual(out["tools"], ["w", "r", "s"])
        self.assertEqual(set(out["links"]), set(TIERS), "every tier has a list")
        self.assertEqual(out["links"]["names"], [[0, 1, [["box", 0, 0, ["cf:a"]]]]])
        self.assertEqual(out["links"]["container"], [[0, 2, [["box", 0, 0]]]], "an empty shared list is left out")

    def test_tool_key(self):
        self.assertEqual(tool_key("https://github.com/PyPSA/PyPSA/"), "github.com/PyPSA/PyPSA")
        self.assertEqual(tool_key("http://gitlab.example.org/a/b"), "gitlab.example.org/a/b")


if __name__ == "__main__":
    unittest.main()
