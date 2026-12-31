"""This repository's own settings and workflows, asked of the repository itself (a self-check, listed in SELF_CHECKS of
tests/repo/test_no_own_settings.py): its `.factory.toml` declares the evals group its cases select, its suites are
declared and valid, and its workflows are the ones `factory ci init` generates, their callers granting what they ask
for. Moved here from tests/test_evals.py and tests/test_ci_suites.py, whose other cases read only fixtures.
Run: python3 -m unittest discover -s tests/repo -t tests -p 'test_own_settings.py'"""

import re
import sys
import unittest
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import config  # noqa: E402
from sfactory.ci import github  # noqa: E402


class TheEvalsGroup(unittest.TestCase):
    def setUp(self):
        self.cfg = config.load(ROOT)
        self.tier = next((t for t in self.cfg.verify_tiers if t.name == "evals"), None)
        self.assertIsNotNone(self.tier, "this repo declares an `evals` group")

    def names(self, *paths: str) -> list[str]:
        return [t.name for t in config.tiers_for(self.cfg, list(paths))]

    def test_a_change_to_what_its_cases_read_runs_the_evals(self):  # as the selection reads them (sfactory/evalselect.py)
        for path in ("plugins/factory/skills/quick-change/SKILL.md", "plugins/factory/evals/x/prompt.md",
                     "plugins/factory/evals/README.md", "plugins/factory/sfactory/agentresult.py"):
            with self.subTest(path):
                self.assertIn("evals", self.names(path))

    def test_a_change_elsewhere_does_not(self):  # a flow or a block is read by no case
        for path in ("engine/engine/ops.py", "plugins/factory/sfactory/flow.py", "docs/factory-toml.md",
                     "plugins/factory/sdlc/flows/quick-change.json", "plugins/factory/sdlc/blocks/quick-change.toml"):
            with self.subTest(path):
                self.assertNotIn("evals", self.names(path))

    def test_it_runs_the_plugins_suite_and_is_paid_so_only_a_step_that_names_it_runs_it(self):
        [command] = self.tier.commands
        self.assertRegex(command, r"^PYTHONPATH=plugins/factory python3 -m sfactory evals run -- "
                                  r"claude plugin eval plugins/factory ")
        for flag in ("--max-cost-usd", "--no-publish", "--trust-plugin", "--scaffold"):
            self.assertIn(flag, command)
        self.assertEqual(self.tier.cost, config.PAID)


class TheSuitesAndWorkflows(unittest.TestCase):
    def test_this_repos_own_suites_are_declared_and_valid(self):
        got = config.load(ROOT).ci.suites
        self.assertTrue({"engine"} <= set(got), list(got))  # the engine's tests are the suite that is split

    def test_every_job_fetches_the_config_branch_before_it_reads_the_projects_settings(self):
        """A moved checkout refuses to be read without the config branch, and a CI checkout holds only its own ref: so
        each job of the suite workflow, and this repo's own checks, fetch it before the first command that reads
        `.factory.toml`."""
        jobs = re.split(r"^  (?=\w+:\n)", github.render_suite().split("\njobs:\n", 1)[1], flags=re.M)[1:]
        self.assertEqual(len(jobs), 3)
        for job in jobs:
            self.assertIn(github.FETCH_CONFIG_STEP, job)
            self.assertLess(job.index(github.FETCH_CONFIG_STEP), job.index("python3 -m sfactory"), job[:40])
        ci = (ROOT / ".github/workflows/ci.yml").read_text()
        test_job = ci.split("\n  test:\n", 1)[1].split("\n  runtime:\n", 1)[0]
        for reader in ("sfactory ci check", "sfactory os check", "sfactory sdlc check"):
            self.assertLess(test_job.index(github.FETCH_CONFIG_STEP), test_job.index(reader), reader)

    def test_this_repos_workflow_is_the_generated_one_and_its_callers_grant_what_it_asks_for(self):
        cfg = config.load(ROOT)
        files = {f".github/workflows/{p.name}": p.read_text() for p in sorted((ROOT / ".github/workflows").glob("*.yml"))}
        self.assertEqual(github.suite_problems(cfg.ci, files), [])  # generated, and every declared suite is called
        for path, text in files.items():
            if "uses: ./" + github.SUITE_PATH in text:
                # a called workflow cannot hold more than its caller: without this the run does not even start
                perms = re.search(r"^permissions:\n((?:  .*\n)+)", text, re.M)
                self.assertTrue(perms and "actions: read" in perms.group(1), f"{path} must grant actions: read")


if __name__ == "__main__":
    unittest.main()
