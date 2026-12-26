"""The build's proof before its PR (`factory verify --affected`, sfactory/gate.py): the gate's commands and, for each
tier that says how, the test modules that read what the change touched, decided from the code. A broken test of a
module the change edits is found by the build, not by a round of CI.
Seen live (26 Dec): a change to engine/actions.py broke two existing tests of it; CI found them, twice, 15 minutes each.
Run: python3 -m unittest discover -s tests -p 'test_verify_affected.py'"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import config, gate  # noqa: E402

TOML = '''[verify]
commands = ["make lint"]

[[verify.tier]]
name = "unit"
when = ["**"]
commands = ["python -m unittest discover -s tests"]
top = "tests"
affected = "cd tests && python -m unittest {modules}"

[[verify.tier]]
name = "files"
when = ["pkg/**"]
commands = ["pytest"]
top = "tests"
affected = "pytest {files}"

[[verify.tier]]
name = "slow"
when = ["**"]
commands = ["make slow"]
'''

FILES = {
    "pkg/__init__.py": "",
    "pkg/a.py": "X = 1\n",
    "pkg/b.py": "from . import a\n",
    "shim.py": "from pkg import a as handed\n",
    "flows/x.json": "{}\n",
    "docs/one/SKILL.md": "a\n", "docs/two/SKILL.md": "b\n",
    "tests/helper.py": "Y = 2\n",
    "tests/test_a.py": "from pkg import a\n",
    "tests/test_b.py": "import pkg.b\n",
    "tests/test_shim.py": "from shim import handed\n",
    "tests/test_text.py": "FLOW = 'flows/x.json'\n",
    "tests/test_skill.py": "SKILL = 'SKILL.md'\n",
    "tests/test_helped.py": "import helper\n",
    "tests/test_none.py": "import json\n",
    "tests/deep/__init__.py": "",
    "tests/deep/test_rel.py": "from pkg.b import a\n",
}


class Affected(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for rel, text in FILES.items():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text)
        self.cfg = config.parse(self.root, TOML, self.root / ".factory.toml", "p")
        self.unit = self.cfg.verify_tiers[0]

    def chosen(self, *changed: str) -> list[str]:
        return gate.affected(self.cfg, self.unit, list(changed))

    def test_a_module_is_named_as_python_imports_it(self):
        self.assertEqual(gate.module_of(self.root, "pkg/a.py"), "pkg.a")
        self.assertEqual(gate.module_of(self.root, "pkg/__init__.py"), "pkg")
        self.assertEqual(gate.module_of(self.root, "shim.py"), "shim")
        self.assertEqual(gate.module_of(self.root, "tests/deep/test_rel.py"), "deep.test_rel")

    def test_a_test_that_imports_a_module_the_change_edits_runs(self):
        self.assertEqual(self.chosen("pkg/a.py"), ["deep.test_rel", "test_a", "test_shim"])
        self.assertEqual(self.chosen("pkg/b.py"), ["deep.test_rel", "test_b"])

    def test_a_name_a_module_hands_on_counts_as_the_module_it_came_from(self):
        self.assertIn("test_shim", self.chosen("pkg/a.py"))

    def test_a_shared_helper_runs_the_tests_that_use_it_and_a_test_the_change_edits_runs(self):
        self.assertEqual(self.chosen("tests/helper.py"), ["test_helped"])
        self.assertEqual(self.chosen("tests/test_none.py"), ["test_none"])

    def test_a_file_that_is_no_python_runs_the_tests_that_name_it(self):
        self.assertEqual(self.chosen("flows/x.json"), ["test_text"])
        # a name two files have says nothing alone: a test that names only `SKILL.md` is not chosen
        self.assertEqual(self.chosen("docs/one/SKILL.md"), [])

    def test_a_change_nothing_reads_runs_no_test(self):
        self.assertEqual(self.chosen("README.md"), [])

    def test_the_commands_are_the_gate_and_each_tier_that_says_how_with_its_tests(self):
        self.assertEqual(gate.affected_commands(self.cfg, ["pkg/b.py"]), [
            "make lint", "cd tests && python -m unittest deep.test_rel test_b", "pytest deep/test_rel.py test_b.py"])
        self.assertEqual(gate.affected_commands(self.cfg, ["README.md"]), ["make lint"])  # nothing reads it

    def test_when_git_cannot_tell_what_changed_each_tier_that_says_how_runs_whole(self):
        self.assertEqual(gate.affected_commands(self.cfg, None),
                         ["make lint", "python -m unittest discover -s tests", "pytest"])

    def test_a_tier_says_how_to_run_some_tests_with_a_place_for_them(self):
        for bad in ('affected = "make test"', 'affected = "x {modules}"\ntop = "/abs"', 'affected = "x {files}"\ntop = "../up"'):
            with self.assertRaises(config.ConfigError):
                config.parse(self.root, f'[[verify.tier]]\nname = "t"\nwhen = ["**"]\ncommands = []\n{bad}\n',
                             self.root / ".factory.toml", "p")


class ShippedFlows(unittest.TestCase):
    """Every build step proves what it touched before its PR, and the quick flow designs first."""

    def test_the_build_blocks_and_the_quick_flows_build_run_the_affected_tests_after(self):
        root = Path(__file__).resolve().parents[1] / "plugins" / "factory" / "sdlc"
        import json
        import tomllib
        for block in ("quick-change", "implement-feature"):
            after = tomllib.loads((root / "blocks" / f"{block}.toml").read_text())["defaults"]["after"]
            self.assertIn("factory verify --affected", [a["run"] for a in after], block)
        steps = json.loads((root / "flows" / "quick-change.json").read_text())["steps"]
        build = next(s for s in steps if s["id"] == "build")
        self.assertIn("factory verify --affected", [a["run"] for a in build["after"]])
        ids = [s["id"] for s in steps]
        self.assertLess(ids.index("design"), ids.index("build"))
        self.assertEqual(next(s for s in steps if s["id"] == "design")["block"], "factory:design-task")


if __name__ == "__main__":
    unittest.main()
