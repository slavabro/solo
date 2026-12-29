"""Where a project's factory files are read (projectfacts.side, config.factory_folder): once a project has moved, its
checkout's folder no longer holds them, so every reader outside the engine (the task CLI and its settings, the gh hook's
view, the bindings, `factory sdlc`, a stage's guidance, the settings) reads the config commit, laid once and read-only;
a run reads its own pinned commit; a tree laid with the branch's side reads itself. Over a real local bare remote."""

from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import bindings, cli, config, confighome, flow, projectfacts, sdlc  # noqa: E402
from sfactory.tasks import cli as tasks_cli  # noqa: E402
from sfactory.tasks import settings as tasks_settings  # noqa: E402
from test_flow_pin import Remote, commit_all, git  # noqa: E402

MOVED = f'[repo]\nconfig = "{confighome.BRANCH}"\n\n[verify]\ncommands = ["true"]\n'  # a moved project's code
TASKS = '[tracker]\nkind = "github"\nrepo = "o/{repo}"\n\n[[kinds]]\nid = "feature"\ndepartment = "engineering"\n'
DEMO = {"name": "Demo", "triggers": [{"manual": True}],
        "steps": [{"id": "efficiency", "block": "factory:efficiency", "model": "opus"}]}
GUIDANCE = "Name every table's owner."


def branch_files(repo: str = "shop", model: str = "opus") -> dict[str, str]:
    return {".factory/tasks.toml": TASKS.format(repo=repo),
            ".factory/actions.toml": '[task.start]\ndecision = "design-to-main"\n',
            ".factory/processes/demo.json": json.dumps({**DEMO, "steps": [{**DEMO["steps"][0], "model": model}]}),
            ".factory/guidance/design-task.md": GUIDANCE}


UNMOVED = '[verify]\ncommands = ["true"]\n\n[limits]\nwindow = {window}\n'  # a project's code before its move


def move(remote: Remote, settings: str, flows: dict[str, str]) -> None:
    """The project moves, as its move run leaves origin: the config branch's first commit holding `settings` and
    `flows`, then main saying it has moved, with none of the branch's files."""
    mover = remote.clone()
    git("checkout", "-q", "--orphan", confighome.BRANCH, cwd=mover)
    git("rm", "-rqf", ".", cwd=mover)
    commit_all(mover, {f".factory/{confighome.SETTINGS_FILE}": settings, **flows}, "move")
    git("push", "-q", "origin", confighome.BRANCH, cwd=mover)
    git("checkout", "-q", "-f", "main", cwd=mover)
    git("rm", "-rq", ".factory", cwd=mover)
    commit_all(mover, {".factory.toml": MOVED}, "moved")
    git("push", "-q", "origin", "main", cwd=mover)


class Moved(unittest.TestCase):
    """A checkout of a moved project: `.factory.toml` says so, and its folder holds none of the branch's files."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.remote = Remote(Path(tmp.name), {".factory.toml": MOVED}, settings="[limits]\nwindow = 30\n",
                             flows=branch_files())
        self.repo = self.remote.clone()
        git("fetch", "-q", "origin", f"{confighome.BRANCH}:refs/remotes/origin/{confighome.BRANCH}", cwd=self.repo)
        self.assertFalse((self.repo / ".factory").exists())

    def cfg(self) -> config.Config:
        return config.load(self.repo, "o/shop")

    def test_every_reader_reads_the_config_branch_and_none_the_checkout(self):
        cfg = self.cfg()
        self.assertEqual(cfg.limits.window, 30)
        self.assertEqual(tasks_settings.load(cfg).tracker_kind, "github")
        self.assertTrue(tasks_cli.uses_tracker(cfg))  # `factory task` is the tracker's, never the task files'
        self.assertEqual(bindings.load(cfg).by_action["task.start"]["decision"], "design-to-main")
        project = sdlc.load(cfg)
        self.assertEqual(project.processes["demo"]["steps"][0]["model"], "opus")
        self.assertEqual(project.paths["demo"].read_text(), branch_files()[".factory/processes/demo.json"])
        managed = projectfacts.load(str(self.repo))
        self.assertEqual((managed.tracker_kind, managed.tracker.get("repo")), ("github", "o/shop"))

    def test_a_stages_guidance_is_a_real_read_only_file_of_the_config_commit(self):
        project = sdlc.load(self.cfg())
        block = project.blocks["factory:design-task"]
        path = Path(sdlc.guidance_path(project, block))
        found = path if path.is_absolute() else self.repo / path
        self.assertEqual(found.read_text(), GUIDANCE)
        self.assertFalse(found.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
        self.assertTrue(sdlc.with_guidance(project, block, "Design it.").endswith(GUIDANCE))

    def test_the_next_fetch_is_read_at_once_and_a_commit_no_ref_reads_is_taken_away(self):
        first = sdlc.load(self.cfg()).factory_dir
        self.remote.push_config(branch_files(model="sonnet"))
        git("fetch", "-q", "origin", f"+{confighome.BRANCH}:refs/remotes/origin/{confighome.BRANCH}", cwd=self.repo)
        then = sdlc.load(self.cfg())
        self.assertEqual(then.processes["demo"]["steps"][0]["model"], "sonnet")
        self.assertNotEqual(then.factory_dir, first)
        self.assertFalse(first.exists())  # nothing pins it: one folder per commit a ref still reads

    def test_a_run_reads_its_pinned_commit_while_the_branch_moves_on(self):
        flow.pin_run(self.repo, "r1", config.revision(self.repo, "main"))
        pinned = sdlc.load(self.cfg()).factory_dir
        self.remote.push_config(branch_files(repo="other"))
        git("fetch", "-q", "origin", f"+{confighome.BRANCH}:refs/remotes/origin/{confighome.BRANCH}", cwd=self.repo)
        with mock.patch.dict(os.environ, {config.FLOW_RUN: "r1"}):
            self.assertEqual(tasks_settings.load(self.cfg()).tracker["repo"], "o/shop")
            self.assertEqual(projectfacts.load(str(self.repo)).tracker["repo"], "o/shop")
        self.assertEqual(tasks_settings.load(self.cfg()).tracker["repo"], "o/other")  # outside the run: the fetched branch
        self.assertTrue(pinned.exists())  # the run's pin keeps its commit laid

    def test_the_cli_reads_the_branch_and_refuses_a_change_that_would_write_a_copy_nothing_reads(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["--repo", str(self.repo), "sdlc", "show", "demo"]), 0)
        self.assertIn("model opus (step)", out.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            self.assertNotEqual(cli.main(["--repo", str(self.repo), "sdlc", "set", "demo", "efficiency",
                                          "model=haiku"]), 0)
        self.assertIn(f"flows are on {confighome.BRANCH}: change one live with --pr", err.getvalue())
        self.assertFalse((self.repo / ".factory").exists())


class ItsOwnFolder(unittest.TestCase):
    """A folder read as it is: a project that has not moved, and a tree laid with the branch's side."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_a_project_that_has_not_moved_reads_its_checkout_and_lays_nothing(self):
        remote = Remote(self.base, {".factory.toml": '[verify]\ncommands = ["true"]\n', **branch_files()})
        repo = remote.clone()
        cfg = config.load(repo, "o/shop")
        self.assertEqual(config.factory_folder(repo, cfg.sdlc.dir), repo / ".factory")
        self.assertEqual(tasks_settings.load(cfg).tracker["repo"], "o/shop")
        self.assertIn("demo", sdlc.load(cfg).processes)
        self.assertFalse((repo / ".git" / config.LAID).exists())

    def test_a_tree_laid_with_the_branchs_side_reads_itself_not_the_fetched_branch(self):
        remote = Remote(self.base, {".factory.toml": MOVED}, settings="", flows=branch_files())
        repo = remote.clone()
        git("fetch", "-q", "origin", f"{confighome.BRANCH}:refs/remotes/origin/{confighome.BRANCH}", cwd=repo)
        (repo / ".factory" / "processes").mkdir(parents=True)  # the writer's tree: a change not yet committed
        (repo / ".factory" / confighome.SETTINGS_FILE).write_text("[limits]\nwindow = 5\n")
        (repo / ".factory" / "tasks.toml").write_text(TASKS.format(repo="written"))
        cfg = config.load(repo, "o/shop")
        self.assertEqual((cfg.limits.window, tasks_settings.load(cfg).tracker["repo"]), (5, "o/written"))
        self.assertNotIn("demo", sdlc.load(cfg).processes)


class OpenAtTheMove(unittest.TestCase):
    """Runs pinned before their project moved (a code pin, no config pin), on two machines' clones, each at its own
    commit of main; then the project moves, its branch holding other settings and flows than either run started on."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.remote = Remote(Path(tmp.name), {".factory.toml": UNMOVED.format(window=7), **branch_files()})
        self.one = self.remote.clone()
        self.start(self.one, "r1")
        other = self.remote.clone()  # main moves on before the second machine's run starts
        commit_all(other, {".factory.toml": UNMOVED.format(window=8), **branch_files(repo="two")}, "main moves on")
        git("push", "-q", "origin", "main", cwd=other)
        self.two = self.remote.clone()
        self.start(self.two, "r2")
        move(self.remote, "[limits]\nwindow = 30\n", branch_files(repo="moved", model="sonnet"))

    def start(self, repo: Path, run: str) -> None:
        """A run starts in `repo`, pinned to main as it is (before the move: its code commit alone), on its branch."""
        self.assertEqual(flow.pin_run(repo, run, config.revision(repo, "main")).config, "")
        git("checkout", "-q", "-b", f"work/{run}", cwd=repo)
        commit_all(repo, {"work.txt": run}, "work")

    def take_in_the_move(self, repo: Path) -> None:
        """The run's branch merges main, which has moved: its checkout holds no `.factory/` any more."""
        git("fetch", "-q", "origin", cwd=repo)
        git("merge", "-q", "--no-edit", "origin/main", cwd=repo)
        self.assertFalse((repo / ".factory").exists())

    def answers(self, repo: Path, run: str) -> list[object]:
        """What every reader of the checkout says inside `run`: the window, the tracker's repo (task settings, then
        the gh hook's view), whether `factory task` is the tracker's, the bindings' decision, the flow's model, and
        `factory sdlc show demo`'s exit and words."""
        with mock.patch.dict(os.environ, {config.FLOW_RUN: run}):
            cfg = config.load(repo, "o/shop")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                shown = cli.main(["--repo", str(repo), "sdlc", "show", "demo"])
            return [cfg.limits.window, tasks_settings.load(cfg).tracker["repo"],
                    projectfacts.load(str(repo)).tracker.get("repo"), tasks_cli.uses_tracker(cfg),
                    bindings.load(cfg).by_action["task.start"]["decision"],
                    sdlc.load(cfg).processes["demo"]["steps"][0]["model"], shown, out.getvalue()]

    def test_a_run_pinned_before_the_move_whose_branch_merged_main_answers_every_command_from_its_code_commit(self):
        self.take_in_the_move(self.one)
        *said, shown, words = self.answers(self.one, "r1")
        self.assertEqual(said, [7, "o/shop", "o/shop", True, "design-to-main", "opus"])
        self.assertEqual(shown, 0)
        self.assertIn("model opus (step)", words)
        self.assertEqual(config.load(self.one, "o/shop").limits.window, 30)  # outside the run: the branch as fetched
        laid = self.one / ".git" / config.LAID / flow.pinned(self.one, "r1")
        self.assertTrue(laid.is_dir())  # laying the fetched branch took nothing the run's pin reads

    def test_the_same_on_a_second_clone_reads_that_runs_own_code_commit(self):
        self.take_in_the_move(self.two)
        *said, shown, words = self.answers(self.two, "r2")
        self.assertEqual(said, [8, "o/two", "o/two", True, "design-to-main", "opus"])
        self.assertEqual(shown, 0)
        self.assertIn("model opus (step)", words)

    def test_a_run_started_after_the_move_reads_its_config_pin_while_the_branch_moves_on(self):
        self.take_in_the_move(self.one)
        self.assertNotEqual(flow.pin_run(self.one, "r3", config.revision(self.one, "main")).config, "")
        self.remote.push_config({f".factory/{confighome.SETTINGS_FILE}": "[limits]\nwindow = 40\n"})
        git("fetch", "-q", "origin", cwd=self.one)
        with mock.patch.dict(os.environ, {config.FLOW_RUN: "r3"}):
            self.assertEqual((config.load(self.one, "o/shop").limits.window,
                              projectfacts.load(str(self.one)).tracker["repo"]), (30, "o/moved"))
        with mock.patch.dict(os.environ, {config.FLOW_RUN: "r1"}):
            self.assertEqual(config.load(self.one, "o/shop").limits.window, 7)
        self.assertEqual(config.load(self.one, "o/shop").limits.window, 40)

    def test_a_run_pinned_before_the_move_that_never_merges_main_reads_its_checkout_as_before(self):
        git("fetch", "-q", "origin", cwd=self.one)
        with mock.patch.dict(os.environ, {config.FLOW_RUN: "r1"}):
            cfg = config.load(self.one, "o/shop")
            self.assertEqual(config.factory_folder(self.one, cfg.sdlc.dir), self.one / ".factory")
            self.assertEqual((cfg.limits.window, tasks_settings.load(cfg).tracker["repo"]), (7, "o/shop"))
        self.assertFalse((self.one / ".git" / config.LAID).exists())

    def test_a_run_with_no_pin_that_finds_nothing_is_refused_naming_it(self):
        self.take_in_the_move(self.one)
        git("update-ref", "-d", projectfacts.FETCHED, cwd=self.one)
        with mock.patch.dict(os.environ, {config.FLOW_RUN: "r9"}), self.assertRaises(config.ConfigError) as caught:
            config.load(self.one, "o/shop")
        self.assertEqual(str(caught.exception), f"run r9 has no pin in {self.one}, neither its code commit nor its "
                                                f"config commit: {confighome.read_state(False, True).words}")

    def refused(self, repo: Path, run: str) -> str:
        """The words `config.load` refuses `repo` with inside `run`."""
        with mock.patch.dict(os.environ, {config.FLOW_RUN: run}), self.assertRaises(config.ConfigError) as caught:
            config.load(repo, "o/shop")
        return str(caught.exception)

    def test_a_run_with_no_pin_that_reads_the_fetched_branch_is_refused_in_the_settings_own_words(self):
        self.take_in_the_move(self.one)
        self.remote.push_config({f".factory/{confighome.SETTINGS_FILE}": '[limits]\nwindow = "soon"\n'})
        git("fetch", "-q", "origin", cwd=self.one)
        words = self.refused(self.one, "r9")
        self.assertIn("window", words)
        self.assertNotIn("has no pin", words)

    def test_a_tree_that_is_no_checkout_is_refused_in_the_settings_own_words(self):
        tree = Path(tempfile.mkdtemp(dir=self.one.parent))  # an extracted or overlaid tree: no git, so no pin
        (tree / ".factory").mkdir()
        (tree / config.CONFIG_NAME).write_text(MOVED)
        (tree / ".factory" / confighome.SETTINGS_FILE).write_text('[limits]\nwindow = "soon"\n')
        words = self.refused(tree, "r1")
        self.assertIn("window", words)
        self.assertNotIn("has no pin", words)

    def test_a_pinned_run_whose_factory_toml_breaks_after_the_move_is_refused_in_the_parsers_words(self):
        self.take_in_the_move(self.one)
        (self.one / config.CONFIG_NAME).write_text("[repo\n")
        with mock.patch.dict(os.environ, {config.FLOW_RUN: "r1"}), self.assertRaises(tomllib.TOMLDecodeError) as caught:
            config.load(self.one, "o/shop")  # the parser's own error, as config.load gives every broken .factory.toml
        self.assertIn("Expected ']'", str(caught.exception))
        self.assertFalse((self.one / ".git" / config.LAID / flow.pinned(self.one, "r1")).exists())


if __name__ == "__main__":
    unittest.main()
