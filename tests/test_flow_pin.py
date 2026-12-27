"""sfactory/flow.py: a run is pinned to the commit its flow was read at when it started (a git ref per open run), so a step reads the
project as it began, whatever the branch does and whichever build runs the step."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import config, confighome, flow  # noqa: E402


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def identify(repo: Path) -> None:
    for key, value in (("user.email", "t@example.com"), ("user.name", "t"), ("commit.gpgsign", "false")):
        git("config", key, value, cwd=repo)


def commit_all(repo: Path, files: dict[str, str], message: str) -> str:
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    git("add", "-A", cwd=repo)
    git("commit", "-qm", message, cwd=repo)
    return git("rev-parse", "HEAD", cwd=repo)


class Remote:
    """A local bare remote with `main` and, when `settings` is given, the config branch holding it: `clone()` gives a
    checkout of it (the factory's clone, or a second machine's)."""

    def __init__(self, base: Path, code: dict[str, str], settings: str | None = None, flows: dict[str, str] | None = None):
        self.bare = base / "remote.git"
        git("init", "-q", "--bare", "-b", "main", str(self.bare), cwd=base)
        seed = base / "seed"
        git("clone", "-q", str(self.bare), str(seed), cwd=base)
        identify(seed)
        git("checkout", "-q", "-b", "main", cwd=seed)
        commit_all(seed, code, "code")
        git("push", "-q", "origin", "main", cwd=seed)
        if settings is not None:
            git("checkout", "-q", "--orphan", confighome.BRANCH, cwd=seed)
            git("rm", "-rqf", ".", cwd=seed)
            commit_all(seed, {f".factory/{confighome.SETTINGS_FILE}": settings, **(flows or {})}, "move")
            git("push", "-q", "origin", confighome.BRANCH, cwd=seed)
        self.base, self.n = base, 0

    def clone(self) -> Path:
        self.n += 1
        where = self.base / f"clone{self.n}"
        git("clone", "-q", str(self.bare), str(where), cwd=self.base)
        identify(where)
        return where

    def push_config(self, files: dict[str, str], message: str = "change") -> str:
        """A change to the config branch pushed from another machine; its commit."""
        other = self.clone()
        git("checkout", "-q", confighome.BRANCH, cwd=other)
        sha = commit_all(other, files, message)
        git("push", "-q", "origin", confighome.BRANCH, cwd=other)
        return sha


class Pin(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        git("init", "-q", "-b", "main", cwd=self.repo)
        for key, value in (("user.email", "t@example.com"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git("config", key, value, cwd=self.repo)
        (self.repo / "f").write_text("one")
        git("add", "-A", cwd=self.repo)
        git("commit", "-qm", "one", cwd=self.repo)
        self.first = git("rev-parse", "HEAD", cwd=self.repo)

    def test_a_run_is_pinned_to_the_commit_the_branch_was_at_and_the_branch_moving_does_not_move_it(self):
        self.assertEqual(flow.pin_run(self.repo, "r1", config.Revision("main", "")), config.Revision(self.first, ""))
        (self.repo / "f").write_text("two")
        git("commit", "-qam", "two", cwd=self.repo)
        self.assertEqual(flow.pinned(self.repo, "r1"), self.first)
        self.assertNotEqual(git("rev-parse", "main", cwd=self.repo), self.first)

    def test_each_run_has_its_own_pin_and_it_goes_when_the_run_ends(self):
        flow.pin_run(self.repo, "r1", config.Revision("main", ""))
        (self.repo / "f").write_text("two")
        git("commit", "-qam", "two", cwd=self.repo)
        second = flow.pin_run(self.repo, "r2", config.Revision("main", "")).code
        self.assertEqual((flow.pinned(self.repo, "r1"), flow.pinned(self.repo, "r2")), (self.first, second))
        flow.unpin_run(self.repo, "r1")
        self.assertEqual((flow.pinned(self.repo, "r1"), flow.pinned(self.repo, "r2")), ("", second))
        flow.unpin_run(self.repo, "r1")  # a pin already gone is the same end
        flow.unpin_run(self.repo, "")  # no run, nothing to do

    def test_no_run_means_no_pin_and_an_unknown_ref_cannot_be_pinned(self):
        self.assertEqual(flow.pinned(self.repo, ""), "")
        self.assertEqual(flow.pinned(self.repo, "never"), "")
        with self.assertRaises(flow.FlowError):
            flow.pin_run(self.repo, "r1", config.Revision("origin/main", ""))  # no such ref here


class PinnedPair(unittest.TestCase):
    """A project with a config branch: a run is pinned to both commits, keeps them while the branch moves, and lets
    both go when it ends; a change pushed from another machine is read after the fetch."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.remote = Remote(Path(tmp.name), {".factory.toml": '[verify]\ncommands = ["true"]\n'},
                             settings="[limits]\nwindow = 30\n")
        self.repo = self.remote.clone()

    def test_the_pair_is_pinned_kept_while_the_branch_moves_and_let_go(self):
        rev = config.revision(self.repo)
        self.assertEqual(rev, config.Revision("origin/main", f"origin/{confighome.BRANCH}"))
        pinned = flow.pin_run(self.repo, "r1", rev)
        self.assertTrue(pinned.code and pinned.config)
        self.remote.push_config({".factory/settings.toml": "[limits]\nwindow = 20\n"})
        config.fetch(self.repo)
        self.assertEqual(config.revision(self.repo, run="r1"), pinned)
        self.assertEqual(config.load_committed(self.repo, run="r1").limits.window, 30)  # the run's own
        self.assertEqual(config.load_committed(self.repo).limits.window, 20)  # the next run's
        with flow.at_ref(self.repo, config.revision(self.repo, run="r1")) as project:
            self.assertEqual(project.cfg.limits.window, 30)
            self.assertEqual(project.cfg.verify, ["true"])
        self.assertIn((pinned.code, pinned.config), flow._pinned(self.repo))
        flow.unpin_run(self.repo, "r1")
        self.assertIsNone(config.pinned_revision(self.repo, "r1"))
        self.assertEqual(flow._pinned(self.repo), set())

    def test_the_sandbox_and_the_gate_are_read_from_the_branch_never_their_defaults(self):
        self.remote.push_config({".factory/settings.toml": '[agent.sandbox]\nextra_domains = ["example.org"]\n'
                                                           '[merge]\nhold_label = "wait"\n'})
        config.fetch(self.repo)
        for cfg in (config.load_committed(self.repo), config.trusted(self.repo, "main"), config.load(self.repo)):
            self.assertEqual((cfg.agent_sandbox.extra_domains, cfg.merge.hold_label), (["example.org"], "wait"))

    def test_a_flow_on_the_default_branch_after_the_move_is_never_read(self):
        stray = self.remote.clone()
        commit_all(stray, {".factory/processes/stray.json": '{"name": "Stray", "steps": []}'}, "a stray flow")
        git("push", "-q", "origin", "main", cwd=stray)
        config.fetch(self.repo)
        with flow.at_ref(self.repo, config.revision(self.repo)) as project:
            self.assertNotIn("stray", project.processes)


if __name__ == "__main__":
    unittest.main()
