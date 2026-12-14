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
        both = pairs([("w", [code("dom", "writes"), code("box", "writes", profile=["cf:x"])]),
                      ("r", [code("dom", "reads"), code("box", "reads", profile=["cf:x"])])])[("w", "r")]
        self.assertEqual(both["tier"], "domain", "a domain format beats a profile match")
        self.assertEqual([v["shared"] for v in both["terms"]], [["cf:x"], []], "the shared names are kept on the link")
        names = pairs([("w", [code("box2", "writes"), code("box", "writes", profile=["cf:x"])]),
                       ("r", [code("box2", "reads"), code("box", "reads", profile=["cf:x"])])])[("w", "r")]
        self.assertEqual(names["tier"], "names", "a profile match beats a container format")

    def test_tier_order(self):
        # Strongest first, as measured in the accuracy sample (docs/accuracy.md): shared variable
        # names didn't show that files fit, so `names` ranks below `domain`, above `container`.
        self.assertEqual(TIERS, ("direct", "domain", "names", "container"))
        self.assertEqual(list(compact([])["links"]), list(TIERS), "links.json lists tiers in that order")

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


def dep(dependent, dependency, *rows):
    """A data/deplinks.json link: `dependent` declares `dependency`'s package."""
    return {"from": "https://" + dependent, "to": "https://" + dependency,
            "evidence": [dict({"registry": "pypi", "file": "pyproject.toml"}, **r) for r in rows]}


class DirectTierTest(unittest.TestCase):
    TOOLS = [("lib", [code("box", "writes"), code("dom", "writes")]),
             ("app", [code("box", "reads"), code("dom", "reads")]),
             ("other", [])]

    def links(self, *deplinks, tools=None):
        return {(l["writer"], l["reader"]): l for l in build_links(tools or self.TOOLS, TERMS, deplinks)}

    def test_dependency_is_upstream(self):
        found = self.links(dep("other", "lib", {"name": "lib", "scope": "runtime"}))
        link = found[("lib", "other")]
        self.assertEqual((link["tier"], link["terms"]), ("direct", []), "no shared format: no terms")
        self.assertEqual(link["deps"], [{"file": "pyproject.toml", "name": "lib", "scope": "runtime"}])
        self.assertNotIn(("other", "lib"), found)

    def test_dev_only_dependencies_make_no_link(self):
        found = self.links(dep("other", "lib", {"name": "lib", "scope": "dev", "extra": "test"}))
        self.assertNotIn(("lib", "other"), found)
        mixed = self.links(dep("other", "lib", {"name": "lib", "scope": "dev", "extra": "docs"},
                               {"name": "lib", "scope": "optional", "extra": "io"}))[("lib", "other")]
        self.assertEqual(mixed["deps"], [{"file": "pyproject.toml", "name": "lib", "scope": "optional", "extra": "io"}],
                         "only the entries that count are kept")

    def test_one_pair_one_tier(self):
        found = self.links(dep("app", "lib", {"name": "lib", "scope": "runtime"}))
        self.assertEqual(len(found), 1)
        link = found[("lib", "app")]
        self.assertEqual(link["tier"], "direct", "the dependency outranks the domain format")
        self.assertEqual([v["term"] for v in link["terms"]], ["box", "dom"], "shared formats are kept")

    def test_format_link_the_other_way_stays(self):
        # app depends on lib, but lib reads what app writes: two directed links, each with its own tier.
        tools = [("lib", [code("box", "reads")]), ("app", [code("box", "writes")])]
        found = self.links(dep("app", "lib", {"name": "lib", "scope": "runtime"}), tools=tools)
        self.assertEqual({k: v["tier"] for k, v in found.items()}, {("lib", "app"): "direct", ("app", "lib"): "container"})

    def test_unknown_tools_and_compact(self):
        found = self.links(dep("other", "gone", {"name": "gone", "scope": "runtime"}))
        self.assertNotIn(("gone", "other"), found, "only tools on the site")
        links = build_links(self.TOOLS, TERMS, [dep("other", "lib", {"name": "Lib", "scope": "optional", "extra": "io"},
                                                    {"name": "lib", "scope": "runtime", "registry": "conda",
                                                     "file": "environment.yml", "cross_registry": "conda→pypi"})])
        out = compact(links)
        self.assertEqual(out["links"]["direct"], [[0, 2, [], [["pyproject.toml", "Lib", "optional", "io"],
                                                              ["environment.yml", "lib", "runtime", None, "conda→pypi"]]]])
        self.assertEqual(out["links"]["domain"], [[0, 1, [["box", 0, 0], ["dom", 1, 1]]]], "format links keep three parts")


if __name__ == "__main__":
    unittest.main()
