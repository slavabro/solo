"""A build's check before its PR (`factory verify --no-tiers`, sfactory/gate.py): the project's gate, `[verify] commands`,
and no tier's tests, which are the checks on the pull request.
Seen live (27 Dec): the tests of what a change touched, run after each build, took 15 to 70 minutes a build on one machine
and failed four times in seven for reasons that were not the change's.
Run: python3 -m unittest discover -s tests -p 'test_verify_gate.py'"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import config, gate, sdlc  # noqa: E402

TOML = '''[verify]
commands = ["true", "touch gate-ran"]

[[verify.tier]]
name = "unit"
when = ["**"]
commands = ["touch tier-ran"]
'''
BLOCKS = Path(__file__).resolve().parents[1] / "plugins" / "factory" / "sdlc" / "blocks"
FLOWS = BLOCKS.parent / "flows"
CHECK = "factory verify --no-tiers"


class NoTiers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)

    def cfg(self, text: str = TOML) -> config.Config:
        (self.root / ".factory.toml").write_text(text)
        return config.load(self.root)

    def run_it(self, cfg: config.Config, *argv: str) -> tuple[int, list[str]]:
        said: list[str] = []
        return gate.main(list(argv), cfg, said.append), said

    def test_it_lists_the_gates_commands_and_no_tiers_whatever_changed(self):
        code, said = self.run_it(self.cfg(), "--no-tiers", "--list")
        self.assertEqual((code, said), (0, ["true", "touch gate-ran"]))

    def test_it_runs_the_gate_and_no_tier(self):
        code, said = self.run_it(self.cfg(), "--no-tiers")
        self.assertEqual(code, 0, said)
        self.assertTrue((self.root / "gate-ran").exists())
        self.assertFalse((self.root / "tier-ran").exists())
        self.assertEqual(said[-1], "passes: 2 commands")

    def test_a_command_that_fails_fails_it_with_that_commands_code(self):
        code, said = self.run_it(self.cfg(TOML.replace('"true"', '"exit 3"')), "--no-tiers")
        self.assertEqual(code, 3)
        self.assertEqual(said[-1], "FAILS (3): exit 3")
        self.assertFalse((self.root / "gate-ran").exists())

    def test_a_project_that_states_no_gate_is_told_to(self):
        code, said = self.run_it(self.cfg('[repo]\ndefault_branch = "main"\n'), "--no-tiers")
        self.assertEqual(code, 1)
        self.assertIn("states no [verify] commands", said[0])


class Shipped(unittest.TestCase):
    def test_the_build_blocks_and_the_quick_flows_build_run_it_after(self):
        for name in ("implement-feature", "quick-change"):
            after = tomllib.loads((BLOCKS / f"{name}.toml").read_text())["defaults"]["after"]
            self.assertIn(CHECK, [a["run"] for a in after], name)
        quick = json.loads((FLOWS / "quick-change.json").read_text())
        build = next(s for s in quick["steps"] if s["id"] == "build")
        self.assertIn(CHECK, [a["run"] for a in build["after"]])  # a step's own `after` replaces its block's


class RetiredTierKeys(NoTiers):
    """A project (or a run pinned to an older commit of one) that still says how to run some of a tier's tests."""

    OLD = TOML + 'top = "tests"\naffected = "cd tests && python -m unittest {modules}"\n'

    def test_it_loads_and_the_tier_is_what_it_was_without_them(self):
        self.assertEqual(self.cfg(self.OLD).verify_tiers, self.cfg(TOML).verify_tiers)

    def test_the_check_names_each_once(self):
        warnings = sdlc.check(self.cfg(self.OLD)).warnings
        for key in ("verify.tier.affected", "verify.tier.top"):
            said = [w for w in warnings if f"{key} is no longer read" in w]
            self.assertEqual(len(said), 1, warnings)

    def test_a_key_no_tier_ever_had_is_still_refused(self):
        with self.assertRaises(config.ConfigError) as caught:
            self.cfg(TOML + 'sometimes = "x"\n')
        self.assertIn("unknown key sometimes", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
