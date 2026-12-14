"""Import evidence for direct dependency links (plugmap/imports.py). Each cached clone is a small
temporary folder with a fake .git/HEAD, so no network and no git process are needed."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

from plugmap import harvest, imports, schema
from plugmap.links import build_links, compact

COMMIT = "a" * 40


class Clones:
    """Temporary clones by repository URL; harvest.repo_dir is patched to find them."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.dirs = {}
        self.patch = mock.patch.object(harvest, "repo_dir", lambda url: self.dirs.get(url))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        shutil.rmtree(self.tmp)

    def clone(self, name, files, commit=COMMIT):
        root = os.path.join(self.tmp, name)
        os.makedirs(os.path.join(root, ".git"))
        with open(os.path.join(root, ".git", "HEAD"), "w") as f:
            f.write(commit + "\n")
        for rel, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
            with open(os.path.join(root, rel), "w", encoding="utf-8") as f:
                f.write(text)
        url = "https://example.org/" + name
        self.dirs[url] = root
        return url

    def link(self, dependent, dependency, registry="pypi", name="lib", scope="runtime"):
        return {"from": dependent, "commit": COMMIT, "to": dependency, "to_commit": COMMIT,
                "evidence": [{"registry": registry, "name": name, "file": "pyproject.toml", "scope": scope}],
                "scope": scope}

    def imported(self, *links):
        imports.add_imports(list(links))
        return [l["import"] for l in links]


LIB = {"pyproject.toml": '[project]\nname = "the-lib"\n',
       "src/thelib/__init__.py": "from .core import run\n", "src/thelib/core.py": "def run(): pass\n",
       "tests/__init__.py": "", "docs/conf.py": ""}


class NamesTest(Clones, unittest.TestCase):
    def test_package_folders_in_src_and_root_but_not_tests_or_docs(self):
        url = self.clone("lib", dict(LIB, **{"tools/__init__.py": "", "vendor/x/__init__.py": ""}))
        got = imports.dependency_names(self.dirs[url], "python")
        self.assertEqual(sorted(got["names"]), ["thelib", "tools"])
        self.assertEqual(got["names_from"], "source tree")
        self.assertEqual(got["names"]["thelib"], {"core", "run", "from", "import", "__init__"})

    def test_namespace_portion(self):
        url = self.clone("ns", {"src/ns/solver/__init__.py": "", "src/ns/solver/flows.py": ""})
        self.assertEqual(list(imports.dependency_names(self.dirs[url], "python")["names"]), ["ns.solver"])

    def test_declared_lists_come_first(self):
        url = self.clone("decl", {"setup.py": 'setup(name="decl",\n  # packages=["old"],\n  packages=["real", "real.sub"],\n'
                                              '  py_modules=["single"])\n',
                                  "real/__init__.py": "", "real/sub/__init__.py": "", "single.py": "", "other/__init__.py": ""})
        got = imports.dependency_names(self.dirs[url], "python")
        self.assertEqual((sorted(got["names"]), got["names_from"]), (["real", "single"], "setup.py"))
        url = self.clone("hatch", {"pyproject.toml": '[tool.hatch.build.targets.wheel]\npackages = ["src/pkg"]\n',
                                   "src/pkg/__init__.py": ""})
        self.assertEqual(list(imports.dependency_names(self.dirs[url], "python")["names"]), ["pkg"])
        url = self.clone("poetry", {"pyproject.toml": '[tool.poetry]\npackages = [{ include = "pkg2", from = "src" }]\n'})
        self.assertEqual(list(imports.dependency_names(self.dirs[url], "python")["names"]), ["pkg2"])

    def test_distribution_name_is_the_fallback(self):
        url = self.clone("bare", {"pyproject.toml": '[project]\nname = "Bare-Lib"\n'})
        got = imports.dependency_names(self.dirs[url], "python")
        self.assertEqual((list(got["names"]), got["names_from"]), (["bare_lib"], "distribution name"))

    def test_other_languages_use_the_manifest_name(self):
        url = self.clone("jl", {"Project.toml": 'name = "PowerCore"\nuuid = "11111111-2222-3333-4444-555555555555"\n'})
        self.assertEqual(imports.dependency_names(self.dirs[url], "julia"),
                         {"names": {"PowerCore": None}, "names_from": "Project.toml"})
        url = self.clone("rs", {"Cargo.toml": '[package]\nname = "grid-core"\n'})
        self.assertEqual(list(imports.dependency_names(self.dirs[url], "rust")["names"]), ["grid_core"])


class PythonImportTest(Clones, unittest.TestCase):
    def test_main_code_import_with_evidence(self):
        lib = self.clone("lib", LIB)
        app = self.clone("app", {"app/__init__.py": "", "app/run.py": '"""\nimport thelib\n"""\n# import thelib\nimport os\n'
                                                                       "from thelib.core import run as go\n"})
        imp, = self.imported(self.link(app, lib))
        self.assertEqual(imp, {"imported": "main", "names": ["thelib"], "names_from": "source tree",
                               "evidence": {"file": "app/run.py", "line": 6, "text": "from thelib.core import run as go"}},
                         "docstrings and comments don't count")

    def test_main_code_wins_over_an_earlier_example(self):
        lib = self.clone("lib", LIB)
        app = self.clone("app", {"examples/a.py": "import thelib\n", "tests/test_a.py": "import thelib\n",
                                 "zapp/b.py": "def f():\n    from thelib import (\n        run,\n    )\n"})
        imp, = self.imported(self.link(app, lib))
        self.assertEqual((imp["imported"], imp["evidence"]["file"], imp["evidence"]["line"]), ("main", "zapp/b.py", 2))

    def test_only_in_tests_or_examples(self):
        lib = self.clone("lib", LIB)
        app = self.clone("app", {"app/core.py": "import os\n", "tests/test_x.py": "import thelib.core\n"})
        imp, = self.imported(self.link(app, lib))
        self.assertEqual(imp["imported"], "examples_or_tests")
        self.assertEqual(imp["evidence"], {"file": "tests/test_x.py", "line": 1, "text": "import thelib.core", "where": "tests"})

    def test_not_imported(self):
        lib = self.clone("lib", LIB)
        app = self.clone("app", {"app/core.py": "import thelibrary\nfrom .thelib import x\nprint('import thelib')\n"})
        imp, = self.imported(self.link(app, lib))
        self.assertEqual(imp, {"imported": "no", "names": ["thelib"], "names_from": "source tree"})

    def test_namespace_portions_are_told_apart(self):
        solver = self.clone("solver", {"src/ns/solver/__init__.py": "", "src/ns/solver/flows.py": ""})
        network = self.clone("network", {"src/ns/network/__init__.py": ""})
        meta = self.clone("meta", {"src/ns/__init__.py": "__version__ = '1.0'\n", "src/ns/cli.py": "def main(): pass\n"})
        uses_network = self.clone("a", {"a/x.py": "import ns.network\nfrom ns.network import graph\n"})
        uses_solver = self.clone("b", {"b/x.py": "from ns import solver\n"})
        imps = self.imported(self.link(uses_network, solver), self.link(uses_network, network),
                             self.link(uses_solver, solver), self.link(uses_solver, meta), self.link(uses_network, meta))
        self.assertEqual([i["imported"] for i in imps], ["no", "main", "main", "no", "no"],
                         "importing ns.network isn't importing ns.solver, and neither is the meta-package's ns")
        self.assertEqual(imps[3]["names"], ["ns"])

    def test_a_package_of_the_dependents_own_is_not_the_dependency(self):
        lib = self.clone("lib", {"utils/__init__.py": ""})
        app = self.clone("app", {"utils/__init__.py": "", "app/x.py": "import utils\n"})
        imp, = self.imported(self.link(app, lib))
        self.assertEqual((imp["imported"], imp["reason"]), ("unknown", "the dependent has its own package of the same name"))


class CheckTest(Clones, unittest.TestCase):
    def test_clone_at_another_commit_is_unknown(self):
        lib = self.clone("lib", LIB, commit="b" * 40)
        app = self.clone("app", {"app/x.py": "import thelib\n"})
        imp, = self.imported(self.link(app, lib))
        self.assertEqual(imp["imported"], "unknown")
        self.assertIn("dependency: cached clone is at bbbb", imp["reason"])
        imp, = self.imported(self.link("https://example.org/missing", lib))
        self.assertEqual(imp, {"imported": "unknown", "reason": "dependent: no cached clone"})

    def test_registry_not_handled(self):
        lib = self.clone("lib", {"pom.xml": "<project/>"})
        app = self.clone("app", {"App.java": "import org.lib.X;\n"})
        imp, = self.imported(self.link(app, lib, registry="maven"))
        self.assertEqual(imp, {"imported": "unknown", "reason": "imports of maven packages aren't read"})


class OtherLanguagesTest(Clones, unittest.TestCase):
    def test_julia(self):
        lib = self.clone("jl", {"Project.toml": 'name = "PowerCore"\n'})
        app = self.clone("app", {"src/App.jl": '#= using PowerCore =#\nusing JSON, PowerCore: solve\n',
                                 "src/Other.jl": "using PowerCoreExtras\n"})
        imp, = self.imported(self.link(app, lib, registry="julia", name="PowerCore"))
        self.assertEqual((imp["imported"], imp["evidence"]["line"]), ("main", 2))

    def test_r(self):
        lib = self.clone("rlib", {"DESCRIPTION": "Package: gridRead\nVersion: 1\n"})
        app = self.clone("app", {"R/a.R": "# library(gridRead)\nx <- 1\n", "R/b.R": "#' @importFrom gridRead readGrid\nf <- 1\n"})
        imp, = self.imported(self.link(app, lib, registry="cran", name="gridRead"))
        self.assertEqual((imp["imported"], imp["evidence"]["file"]), ("main", "R/b.R"), "a roxygen import tag counts")
        app2 = self.clone("app2", {"R/c.R": "y <- gridRead::readGrid(p)\n"})
        imp, = self.imported(self.link(app2, lib, registry="cran", name="gridRead"))
        self.assertEqual(imp["imported"], "main")

    def test_javascript(self):
        lib = self.clone("js", {"package.json": '{"name": "@org/shade"}'})
        app = self.clone("app", {"src/a.ts": "// import x from '@org/shade'\nimport x from '@org/shadecast'\n",
                                 "src/b.js": "const s = require('@org/shade/sub')\n"})
        imp, = self.imported(self.link(app, lib, registry="npm", name="@org/shade"))
        self.assertEqual((imp["imported"], imp["evidence"]["file"]), ("main", "src/b.js"))


class SchemaTest(unittest.TestCase):
    def test_import_shapes(self):
        v = schema.Validator(schema.load_schema("deplinks.schema.json"))
        link = {"from": "https://github.com/a/b", "from_purl": None, "commit": COMMIT, "to": "https://github.com/c/d",
                "to_purl": "pkg:pypi/d", "to_commit": COMMIT, "declared_in": "pyproject.toml", "scope": "runtime",
                "evidence": [{"registry": "pypi", "name": "d", "file": "pyproject.toml", "scope": "runtime"}]}
        found = {"names": ["d"], "names_from": "source tree", "evidence": {"file": "b/x.py", "line": 1, "text": "import d"}}
        ok = [dict(found, imported="main"),
              dict(found, imported="examples_or_tests", evidence=dict(found["evidence"], where="tests")),
              {"imported": "no", "names": ["d"], "names_from": "source tree"},
              {"imported": "unknown", "reason": "dependent: no cached clone"}]
        for imp in ok:
            self.assertEqual(v.errors({"links": [dict(link, **{"import": imp})]}), [], imp["imported"])
        bad = [dict(found, imported="main", evidence=dict(found["evidence"], where="tests")),
               dict(found, imported="examples_or_tests"),
               dict(found, imported="no"),
               {"imported": "unknown"},
               {"imported": "maybe", "reason": "x"}]
        for imp in bad:
            self.assertTrue(v.errors({"links": [dict(link, **{"import": imp})]}), imp)
        self.assertTrue(v.errors({"links": [link]}), "every link has it")


class SiteTest(unittest.TestCase):
    def test_direct_links_carry_the_import_compactly(self):
        imp = {"imported": "main", "names": ["lib"], "names_from": "source tree",
               "evidence": {"file": "app/x.py", "line": 3, "text": "import lib"}}
        dep = {"from": "https://app", "to": "https://lib", "import": imp,
               "evidence": [{"registry": "pypi", "file": "pyproject.toml", "name": "lib", "scope": "runtime"}]}
        no = dict(dep, **{"from": "https://other", "import": {"imported": "no", "names": ["lib"], "names_from": "source tree"}})
        links = build_links([("lib", []), ("app", []), ("other", [])], {}, [dep, no])
        self.assertEqual(links[0]["import"], imp)
        self.assertEqual(compact(links)["links"]["direct"],
                         [[0, 1, [], [["pyproject.toml", "lib", "runtime"]], ["main", "app/x.py", 3]],
                          [0, 2, [], [["pyproject.toml", "lib", "runtime"]], ["no"]]],
                         "a declared dependency that isn't imported stays a direct link")


if __name__ == "__main__":
    unittest.main()
