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
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import bindings, cli, config, confighome, flow, projectfacts, sdlc  # noqa: E402
from sfactory.tasks import cli as tasks_cli  # noqa: E402
from sfactory.tasks import settings as tasks_settings  # noqa: E402
from test_flow_pin import Remote, git  # noqa: E402

MOVED = f'[repo]\nconfig = "{confighome.BRANCH}"\n\n[verify]\ncommands = ["true"]\n'  # a moved project's code
TASKS = '[tracker]\nkind = "github"\nrepo = "o/{repo}"\n\n[[kinds]]\nid = "feature"\ndepartment = "engineering"\n'
DEMO = {"name": "Demo", "runs_in": ["engine"], "triggers": [{"manual": True}],
        "steps": [{"id": "efficiency", "block": "factory:efficiency", "model": "opus"}]}
GUIDANCE = "Name every table's owner."


def branch_files(repo: str = "shop", model: str = "opus") -> dict[str, str]:
    return {".factory/tasks.toml": TASKS.format(repo=repo),
            ".factory/actions.toml": '[task.start]\ndecision = "design-to-main"\n',
            ".factory/processes/demo.json": json.dumps({**DEMO, "steps": [{**DEMO["steps"][0], "model": model}]}),
            ".factory/guidance/design-task.md": GUIDANCE}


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


if __name__ == "__main__":
    unittest.main()
