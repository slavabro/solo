"""Which eval cases a change runs (sfactory/evalselect.py, plugins/factory/evals/README.md): the cases that read a skill
whose folder the change touched, every case for an input they all read, none for anything else.
Seen live (proof round 3): a change to one skill re-ran every case, and a case of a skill it did not touch failed it and
sent the run back to a build that could change nothing (21 minutes lost).
Run: python3 -m unittest discover -s tests -p 'test_evalselect.py'"""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import cli, config, evalselect, frontmatter, gate  # noqa: E402

NONE_RUN = "evals: no skill a case reads changed against main: no case runs"


class Project:
    """A project in a temp folder with a plugin `plug` of its own: skills and eval cases written as a test says."""

    def __init__(self, tmp: str):
        self.root = Path(tmp).resolve()
        self.plugin = self.root / "plug"
        (self.root / ".factory.toml").write_text('[verify]\ncommands = ["true"]\n')

    def skill(self, name: str) -> Project:
        (self.plugin / "skills" / name).mkdir(parents=True, exist_ok=True)
        (self.plugin / "skills" / name / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
        return self

    def case(self, name: str, *tags: str) -> Project:
        (self.plugin / "evals" / name).mkdir(parents=True, exist_ok=True)
        (self.plugin / "evals" / name / "prompt.md").write_text(f"---\ntags: [{', '.join(tags)}]\n---\n/plug:x 1\n")
        return self

    def case_raw(self, name: str, text: str) -> Project:
        (self.plugin / "evals" / name).mkdir(parents=True, exist_ok=True)
        (self.plugin / "evals" / name / "prompt.md").write_text(text)
        return self

    def select(self, *paths: str) -> list[str] | None:
        return evalselect.select(list(paths), self.plugin, self.root)

    def chosen(self, tags: list[str]) -> set[str]:
        """The cases `claude plugin eval --tag` runs for `tags`: those with any of them."""
        return {case for case, read in evalselect.case_tags(self.plugin).items() if set(read) & set(tags)}


class Select(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = (Project(tmp.name).skill("alpha").skill("beta").skill("lens").skill("rules").skill("unread")
                  .case("alpha-case", "done", "skill:alpha").case("beta-case", "skill:beta")
                  .case("lens-case", "blocked", "skill:lens", "skill:rules"))

    def test_a_skill_change_runs_only_its_cases(self):
        tags = self.p.select("plug/skills/alpha/SKILL.md")
        self.assertEqual(tags, ["skill:alpha"])
        self.assertEqual(self.p.chosen(tags), {"alpha-case"})

    def test_a_file_directly_in_evals_runs_all(self):
        self.assertIsNone(self.p.select("docs/x.md", "plug/evals/README.md"))

    def test_a_change_no_case_reads_runs_none(self):
        for path in ("docs/x.md", "plug/flows/a.json", "plug/skills/unread/SKILL.md", "plug/skills/x.md"):
            with self.subTest(path):
                self.assertEqual(self.p.select(path), [])

    def test_a_case_reading_two_skills_runs_when_either_changes(self):
        for path in ("plug/skills/lens/SKILL.md", "plug/skills/rules/references/fixture.md"):
            with self.subTest(path):
                self.assertEqual(self.p.chosen(self.p.select(path)), {"lens-case"})

    def test_an_unknown_diff_runs_all(self):
        self.assertIsNone(evalselect.select(None, self.p.plugin, self.p.root))

    def test_a_changed_case_folder_runs_its_skills(self):
        self.assertEqual(self.p.select("plug/evals/lens-case/scaffold.sh"), ["skill:lens", "skill:rules"])

    def test_the_schema_is_a_shared_input_only_where_it_is_the_projects_own(self):
        here = Path(evalselect.agentresult.__file__).resolve().relative_to(ROOT).as_posix()
        self.assertEqual(self.p.select(here), [])  # another project's path of the same name is not the factory's schema
        self.assertIsNone(evalselect.select([here], ROOT / "plugins" / "factory", ROOT))

    def test_a_case_whose_tags_cannot_be_read_stops_the_selection(self):  # never selects nothing for it
        for text in ("/plug:x 1\n", "---\ntags: [skill:alpha\n---\n/plug:x 1\n", "---\ntags skill:alpha\n---\n/plug:x\n",
                     "---\ntags: skill:alpha\n---\n/plug:x 1\n", "---\ntags: [skill:alpha]\n"):
            with self.subTest(text):
                self.p.case_raw("broken", text)
                with self.assertRaises(frontmatter.FrontMatterError):
                    self.p.select("plug/skills/alpha/SKILL.md")


class TheFactorysCases(unittest.TestCase):
    def test_a_design_task_change_runs_no_magic_value_case(self):  # #309's case
        plugin = ROOT / "plugins" / "factory"
        tags = evalselect.select(["plugins/factory/skills/design-task/SKILL.md"], plugin, ROOT)
        chosen = {c for c, read in evalselect.case_tags(plugin).items() if set(read) & set(tags or [])}
        self.assertTrue(chosen)
        self.assertFalse({c for c in chosen if c.startswith("magic-value-design-")})


class Run(unittest.TestCase):
    COMMAND = ["claude", "plugin", "eval", "plug", "--runs", "1"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Project(tmp.name).skill("alpha").skill("beta").case("a", "skill:alpha").case("b", "skill:beta")
        self.cfg = config.load(self.p.root)
        self.out = self.p.root / "out"
        self.out.mkdir()
        self.ran: list[list[str]] = []
        self.measured: list[str] = []

    def run_it(self, changed: list[str] | None, command: list[str] | None = None,
               env: dict[str, str] | None = None) -> tuple[int, list[str]]:
        said: list[str] = []
        env = {"FACTORY_OUT": str(self.out), gate.TIER: "evals"} if env is None else env

        def recorder(args, **_):
            self.ran.append(list(args))
            return subprocess.CompletedProcess(args, 3)

        def measure(root, base, work_tree=False):
            self.measured.append("work" if work_tree else "commits")
            return None if changed is None else (changed, [])

        with mock.patch.object(evalselect.lenses, "diff", measure), \
                mock.patch.object(evalselect.subprocess, "run", recorder):
            return evalselect.run(command or self.COMMAND, self.cfg, said.append, env), said

    def test_it_appends_one_tag_per_skill_and_passes_the_exit_on(self):
        code, said = self.run_it(["plug/skills/alpha/SKILL.md", "plug/skills/beta/SKILL.md"])
        self.assertEqual((code, said), (3, []))
        self.assertEqual(self.ran, [[*self.COMMAND, "--tag", "skill:alpha", "--tag", "skill:beta"]])

    def test_a_shared_input_runs_the_command_as_is(self):
        code, _ = self.run_it(["plug/evals/README.md"])
        self.assertEqual((code, self.ran), (3, [self.COMMAND]))

    def test_no_case_concerned_runs_nothing_and_tells_the_step_why(self):
        code, said = self.run_it(["docs/x.md"])
        self.assertEqual((code, self.ran), (0, []))
        self.assertTrue(said[0].startswith(NONE_RUN), said)
        self.assertEqual((self.out / f"evals.{gate.NOTHING}").read_text().strip(), NONE_RUN.removeprefix("evals: "))
        self.assertEqual(list(self.out.glob("*.json")), [])  # no stand-in for the eval tool's own result

    def test_a_command_that_names_its_cases_runs_as_it_says(self):
        for own in (["--case", "b"], ["--tag=skill:beta"]):
            with self.subTest(own):
                self.ran.clear()
                code, _ = self.run_it(["plug/skills/alpha/SKILL.md"], [*self.COMMAND, *own])
                self.assertEqual((code, self.ran), (3, [[*self.COMMAND, *own]]))

    def test_it_measures_the_work_in_hand_wherever_it_runs(self):  # a flow's agent step has not committed its edits yet
        for env in ({}, {config.FLOW_RUN: "r1"}, {config.FLOW_RUN: "r1", "FACTORY_OUT": str(self.out), gate.TIER: "evals"}):
            with self.subTest(env):
                self.ran.clear()
                self.measured.clear()
                code, _ = self.run_it(["plug/skills/alpha/SKILL.md"], env=env)
                self.assertEqual((code, self.measured), (3, ["work"]))
                self.assertEqual(self.ran, [[*self.COMMAND, "--tag", "skill:alpha"]])

    def test_a_step_that_asks_for_scope_all_runs_every_case(self):  # the runner tells the scope; the command follows it
        code, said = self.run_it(["docs/x.md"], env={"FACTORY_OUT": str(self.out), gate.SCOPE: gate.ALL})
        self.assertEqual((code, said, self.ran, self.measured), (3, [], [self.COMMAND], []))

    def test_scope_changed_selects_by_the_change(self):
        code, said = self.run_it(["docs/x.md"], env={"FACTORY_OUT": str(self.out), gate.SCOPE: gate.CHANGED})
        self.assertEqual((code, self.ran), (0, []))
        self.assertTrue(said[0].startswith(NONE_RUN), said)

    def test_outside_a_step_that_names_its_tier_no_case_run_writes_nothing(self):  # by hand, in CI, an agent step
        for env in ({}, {"FACTORY_OUT": str(self.out)}, {gate.TIER: "evals"}):
            with self.subTest(env):
                code, said = self.run_it(["docs/x.md"], env=env)
                self.assertEqual((code, self.ran), (0, []))
                self.assertTrue(said[0].startswith(NONE_RUN), said)
                self.assertEqual(list(self.out.iterdir()), [])

    def test_a_command_naming_no_plugin_of_the_project_is_refused_plainly(self):
        for command in (["claude", "plugin", "eval", "--runs", "1"], ["claude", "plugin", "eval", "../elsewhere"]):
            with self.subTest(command):
                code, said = self.run_it(["plug/skills/alpha/SKILL.md"], command)
                self.assertEqual((code, self.ran), (2, []))
                self.assertIn("must name a plugin folder of this project", said[0])

    def test_its_command_line_needs_run_and_the_command(self):
        for argv in ([], ["run"], ["run", "--"], ["list", "--", "true"]):  # its parser refuses: argparse's status 2
            with self.subTest(argv), mock.patch("sys.stderr"), self.assertRaises(SystemExit) as refused:
                evalselect.main(argv, self.cfg)
            self.assertEqual(refused.exception.code, 2)


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                   cwd=root, check=True, capture_output=True)


class ThroughTheCommandLine(unittest.TestCase):
    """`factory evals run -- ...` through cli.main, config and a real git diff: only the eval tool's run is faked."""

    COMMAND = ["claude", "plugin", "eval", "plug", "--runs", "1"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Project(tmp.name).skill("alpha").skill("beta").case("a", "skill:alpha").case("b", "skill:beta")
        git(self.p.root, "init", "-q", "-b", "main")
        git(self.p.root, "add", "-A")
        git(self.p.root, "commit", "-q", "-m", "base")
        git(self.p.root, "checkout", "-q", "-b", "work")
        self.ran: list[list[str]] = []

    def run_it(self, **env: str) -> tuple[int, str]:
        real = subprocess.run

        def recorder(args, *rest, **kw):  # the one module: git's calls go through, the eval tool's are recorded
            if list(args)[:1] != ["claude"]:
                return real(args, *rest, **kw)
            self.ran.append(list(args))
            return subprocess.CompletedProcess(args, 0)

        printed = io.StringIO()
        with mock.patch.object(evalselect.subprocess, "run", recorder), mock.patch.dict(os.environ, env), \
                contextlib.redirect_stdout(printed):
            code = cli.main(["--repo", str(self.p.root), "evals", "run", "--", *self.COMMAND])
        return code, printed.getvalue()

    def edit(self, rel: str) -> None:
        path = self.p.root / rel
        path.write_text(path.read_text() + "more\n")

    def test_a_committed_skill_change_runs_its_cases(self):
        self.edit("plug/skills/alpha/SKILL.md")
        git(self.p.root, "commit", "-q", "-am", "alpha")
        self.assertEqual(self.run_it(), (0, ""))
        self.assertEqual(self.ran, [[*self.COMMAND, "--tag", "skill:alpha"]])

    def test_a_flow_agent_steps_edit_not_yet_committed_runs_its_cases(self):  # the false pass the review found
        self.edit("plug/skills/beta/SKILL.md")
        (self.p.root / "plug" / "skills" / "alpha" / "new.md").write_text("new\n")  # a new file, not yet tracked
        self.assertEqual(self.run_it(FACTORY_FLOW_RUN="r1", FACTORY_RUN="r1")[0], 0)
        self.assertEqual(self.ran, [[*self.COMMAND, "--tag", "skill:alpha", "--tag", "skill:beta"]])

    def test_no_case_read_changed_runs_nothing_and_says_so(self):
        (self.p.root / "notes.md").write_text("x\n")
        code, said = self.run_it()
        self.assertEqual((code, self.ran), (0, []))
        self.assertIn(NONE_RUN, said)


if __name__ == "__main__":
    unittest.main()
