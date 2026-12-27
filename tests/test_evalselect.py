"""Which eval cases a change runs (sfactory/evalselect.py, plugins/factory/evals/README.md): the cases that read a skill
whose folder the change touched, every case for an input they all read, none for anything else.
Seen live (proof round 3): a change to one skill re-ran every case, and a case of a skill it did not touch failed it and
sent the run back to a build that could change nothing (21 minutes lost).
Run: python3 -m unittest discover -s tests -p 'test_evalselect.py'"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import config, evalresult, evalselect  # noqa: E402

PLUGIN = ROOT / "plugins" / "factory"
NONE_RUN = "evals: no skill a case reads changed: no case runs"


def select(*paths: str) -> list[str] | None:
    return evalselect.select(list(paths), PLUGIN, ROOT)


def chosen(tags: list[str]) -> set[str]:
    """The cases `claude plugin eval --tag` runs for `tags`: those with any of them."""
    return {case for case, read in evalselect.case_tags(PLUGIN).items() if set(read) & set(tags)}


class Select(unittest.TestCase):
    def test_a_skill_change_runs_only_its_cases(self):
        tags = select("plugins/factory/skills/design-task/SKILL.md")
        self.assertEqual(tags, ["skill:design-task"])
        self.assertIn("design-task-keeps-nothing-outside-the-design", chosen(tags))
        self.assertFalse({c for c in chosen(tags) if c.startswith("magic-value-design-")})  # #309's case

    def test_a_change_to_what_every_case_reads_runs_all(self):
        for path in ("plugins/factory/sfactory/agentresult.py", "plugins/factory/evals/README.md"):
            with self.subTest(path):
                self.assertIsNone(select("docs/x.md", path))

    def test_a_change_no_case_reads_runs_none(self):
        for path in ("docs/x.md", "plugins/factory/sdlc/flows/quick-change.json", "plugins/factory/sfactory/flow.py",
                     "plugins/factory/skills/sync-docs/SKILL.md", "plugins/factory/evals/results/x/report.html"):
            with self.subTest(path):
                self.assertEqual(select(path), [])

    def test_a_case_reading_two_skills_runs_when_either_changes(self):
        both = {"magic-value-design-waiting-on-an-event-is-clean", "magic-value-design-with-a-poll-is-blocking"}
        for case in both:
            self.assertLessEqual({"skill:lens-practice", "skill:practice-principles"},
                                 set(evalselect.case_tags(PLUGIN)[case]))
        for path in ("plugins/factory/skills/lens-practice/SKILL.md",
                     "plugins/factory/skills/practice-principles/references/fixture.md"):
            with self.subTest(path):
                self.assertLessEqual(both, chosen(select(path)))

    def test_an_unknown_diff_runs_all(self):
        self.assertIsNone(evalselect.select(None, PLUGIN, ROOT))

    def test_a_changed_case_folder_runs_its_skills(self):
        self.assertEqual(select("plugins/factory/evals/quick-change-clear-is-done/scaffold.sh"), ["skill:quick-change"])


class Run(unittest.TestCase):
    COMMAND = ["claude", "plugin", "eval", "plugins/factory"]

    def setUp(self):
        self.cfg = config.load(ROOT)
        self.ran: list[list[str]] = []

    def run_it(self, changed: list[str] | None, command: list[str] | None = None) -> tuple[int, list[str]]:
        said: list[str] = []

        def recorder(args, **_):
            self.ran.append(list(args))
            return subprocess.CompletedProcess(args, 3)

        with mock.patch.object(evalselect.gate, "changed", return_value=changed), \
                mock.patch.object(evalselect.subprocess, "run", recorder):
            return evalselect.run(command or self.COMMAND, self.cfg, said.append), said

    def test_it_appends_one_tag_per_skill_and_passes_the_exit_on(self):
        code, said = self.run_it(["plugins/factory/skills/lens-practice/SKILL.md",
                                  "plugins/factory/skills/quick-change/SKILL.md"])
        self.assertEqual((code, said), (3, []))
        self.assertEqual(self.ran, [[*self.COMMAND, "--tag", "skill:lens-practice", "--tag", "skill:quick-change"]])

    def test_a_shared_input_runs_the_command_as_is(self):
        code, _ = self.run_it(["plugins/factory/sfactory/agentresult.py"])
        self.assertEqual((code, self.ran), (3, [self.COMMAND]))

    def test_no_case_concerned_runs_nothing_says_so_and_passes(self):
        code, said = self.run_it(["docs/x.md"])
        self.assertEqual((code, said, self.ran), (0, [NONE_RUN], []))

    def test_no_case_run_still_writes_the_tiers_result_with_no_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _ = self.run_it(["docs/x.md"], [*self.COMMAND, "--output-dir", tmp])
            self.assertEqual(code, 0)
            got = evalresult.read(Path(tmp) / evalselect.RESULT)
        self.assertIsNotNone(got, "a shape the record reads")
        self.assertEqual((got.cases, got.passed, got.cost), ((), 0, 0.0))

    def test_its_command_line_needs_run_and_the_command(self):
        for argv in ([], ["run"], ["run", "--"], ["list", "--", "true"]):
            with self.subTest(argv), mock.patch("sys.stderr"):
                self.assertEqual(evalselect.main(argv, self.cfg), 2)


if __name__ == "__main__":
    unittest.main()
