"""No agent step can write the config branch: the guard refuses every way of pushing or deleting it, the sandbox an agent
runs in names no write to the writer's worktree, and the writer's commands are script steps only (sfactory/guard.py,
configbranch.py, agentsandbox.py)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import agentsandbox, config, confighome, guard, runner, sdlc  # noqa: E402

WRITERS = ("factory step settings-change", "factory flows step")


class GuardRefusesTheBranch(unittest.TestCase):
    def test_every_way_of_pushing_or_deleting_the_branch_is_refused(self):
        b = confighome.BRANCH
        for command in (f"git push origin {b}", f"git push origin HEAD:{b}", f"git push origin :{b}",
                        f"git push --delete origin {b}", f"git push -d origin {b}", f"git push origin +HEAD:{b}",
                        f"git push origin HEAD:refs/heads/{b}", f"git -C /some/dir push origin x:{b}",
                        f"git push -u origin {b}; echo done", f"git push --force origin {b}"):
            with self.subTest(command=command):
                self.assertIsNotNone(guard.check(command, "main"), command)

    def test_the_refusal_says_who_changes_it(self):
        why = guard.check(f"git push origin HEAD:{confighome.BRANCH}", "main")
        self.assertIn(confighome.BRANCH, why)
        self.assertIn("settings or flow change run", why)

    def test_pushing_head_with_the_branch_checked_out_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", "-b", confighome.BRANCH], cwd=tmp, check=True)
            for command in ("git push origin HEAD", "git push -u origin HEAD"):
                with self.subTest(command=command):
                    why = guard.check(command, "main", cwd=tmp)
                    self.assertEqual(why, guard.CONFIG)

    def test_starting_a_config_change_from_an_agent_step_is_refused(self):
        for command in ("factory sdlc set feature build model=haiku --pr", "factory sdlc init quick --steps a,b --pr",
                        "factory --repo . sdlc set feature build model=haiku --pr",
                        "python3 -m sfactory sdlc set feature build model=haiku --pr",
                        "factory config revert abc123 --why x", "factory config move --why x",
                        "cd x && factory sdlc set feature build model=haiku --pr"):
            with self.subTest(command=command):
                self.assertEqual(guard.check(command, "main"), guard.CONFIG)

    def test_reading_the_config_and_editing_a_flow_in_the_worktree_are_not_refused(self):
        for command in ("factory config history", "factory config", "factory sdlc set feature build model=haiku",
                        'git commit -m "factory sdlc set x --pr"'):
            with self.subTest(command=command):
                self.assertIsNone(guard.check(command, "main", cwd=tempfile.gettempdir()), command)

    def test_reading_the_branch_and_pushing_a_run_branch_are_not_refused(self):
        for command in (f"git fetch origin {confighome.BRANCH}", f"git log origin/{confighome.BRANCH}",
                        f"git show origin/{confighome.BRANCH}:.factory/settings.toml",
                        "git push origin factory/flow-feature-delivery/run-1", "git push origin factory/configure-x"):
            with self.subTest(command=command):
                self.assertIsNone(guard.check(command, "main", cwd=tempfile.gettempdir()), command)


class SandboxNamesNoWriterWorktree(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "repo"
        self.root.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / ".factory.toml").write_text("")

    def test_the_default_box_cannot_write_where_the_writer_works(self):
        cfg = config.load(self.root)
        outputs = self.root.parent / "outputs"
        doc = agentsandbox.build(cfg, self.root, [str(self.root), str(outputs)])
        self.assertIsNotNone(doc)
        writable = [Path(p).expanduser() for p in doc["sandbox"]["filesystem"]["allowWrite"]]
        # the writer applies each change in a worktree of its own under the machine's temporary folder
        scratch = Path(tempfile.gettempdir()).resolve() / "factory-config-x" / "tree"
        for p in writable:
            with self.subTest(path=str(p)):
                self.assertFalse(scratch.is_relative_to(p.resolve()), f"{p} lets an agent write the writer's worktree")
                self.assertNotIn("factory-config", str(p))
        self.assertNotIn("factory-config", json.dumps(doc["permissions"]))


class WritersAreScriptStepsOnly(unittest.TestCase):
    def test_no_agent_block_runs_the_writer(self):
        blocks = sdlc.factory_blocks()
        named = {ref for ref, block in blocks.items()
                 if any(w in " ".join(block.run) for w in WRITERS)}
        self.assertEqual(named, {"factory:settings-change", "factory:flow-apply"})
        for ref, block in blocks.items():
            if block.kind != "agent":
                continue
            with self.subTest(block=ref):
                text = json.dumps(block.defaults) + " ".join(block.run)
                for w in WRITERS:
                    self.assertNotIn(w, text)

    def test_no_agent_tool_list_names_the_writer(self):
        for tool in runner.READ_ONLY_TOOLS:
            for w in WRITERS:
                self.assertNotIn(w, tool)

    def test_the_writer_blocks_are_scripts(self):
        blocks = sdlc.factory_blocks()
        for ref in ("factory:settings-change", "factory:flow-apply"):
            self.assertEqual(blocks[ref].kind, "script", ref)


if __name__ == "__main__":
    unittest.main()
