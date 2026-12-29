"""The forge port's conformance suite (sfactory/merge/forge.py): one contract, run against every adapter the factory
ships. An adapter that passes it plugs in; a new one adds a class here, against a stand-in of its forge (for GitHub,
tests/forge_standin.py, which records a pull request's base at each push as GitHub does). Run:
python3 -m unittest tests.test_forge_port"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(ROOT / "plugins" / "factory"))
sys.path.insert(0, str(ROOT / "tests"))

from forge_standin import StandinForge  # noqa: E402
from sfactory.merge.forge import Forge  # noqa: E402
from sfactory.merge.github import GitHubForge  # noqa: E402


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Contract:
    """What every adapter must do. A subclass gives `make()` and `open_pr(branch)` over its stand-in; `setUp` makes
    the origin (main, and a branch `topic` pushed on top of it) and a clone of it at `self.work`."""

    def make(self) -> Forge:
        raise NotImplementedError

    def open_pr(self, branch: str) -> int:
        """A pull request of the pushed `branch` onto main, as the forge opens it; its number."""
        raise NotImplementedError

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.origin, self.work = self.tmp / "origin.git", self.tmp / "work"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        git(self.tmp, "clone", "-q", str(self.origin), str(self.work))
        self.commit("a.txt", "start")
        git(self.work, "push", "-q", "origin", "HEAD:main")
        git(self.work, "checkout", "-q", "-b", "topic")
        self.commit("b.txt", "topic")
        git(self.work, "push", "-q", "origin", "topic:topic")

    def commit(self, path: str, text: str) -> str:
        (self.work / path).write_text(text + "\n")
        git(self.work, "add", path)
        git(self.work, "commit", "-q", "-m", text)
        return git(self.work, "rev-parse", "HEAD")

    def tip(self, branch: str) -> str:
        return git(self.tmp, "--git-dir", str(self.origin), "rev-parse", f"refs/heads/{branch}")

    def move_main(self) -> str:
        """Main moves on the forge with no push to the pull request's branch; its new tip."""
        git(self.work, "checkout", "-q", "main")
        moved = self.commit("c.txt", "main moves")
        git(self.work, "push", "-q", "origin", "main:main")
        git(self.work, "checkout", "-q", "topic")
        return moved

    def test_a_branch_reads_at_its_tip_and_one_the_forge_does_not_have_reads_none(self):
        # None is only "no such branch": a forge that cannot be read raises ForgeError (each adapter's own tests)
        forge = self.make()
        self.assertEqual(forge.pushed("topic"), self.tip("topic"))
        self.assertIsNone(forge.pushed("never-pushed"))

    def test_an_open_pull_requests_base_sha_is_where_its_base_branch_is(self):
        forge, number = self.make(), self.open_pr("topic")
        self.assertEqual(forge.pull_request(number).base_sha, self.tip("main"))

    def test_a_base_that_moved_after_the_last_push_is_read_at_its_new_tip(self):
        forge, number = self.make(), self.open_pr("topic")
        before = forge.pull_request(number).base_sha
        moved = self.move_main()
        self.assertNotEqual(before, moved)
        self.assertEqual(forge.pull_request(number).base_sha, moved)


class GitHub(Contract, unittest.TestCase):
    """GitHubForge over `gh`, against the stand-in forge: its `gh` first on PATH, its state beside the origin."""

    def setUp(self) -> None:
        super().setUp()
        self.standin = StandinForge(self.tmp, self.origin)
        self.enterContext(mock.patch.dict(os.environ, self.standin.env()))

    def make(self) -> Forge:
        return GitHubForge(self.work)

    def open_pr(self, branch: str) -> int:
        body = self.tmp / "body.md"
        body.write_text("the change\n")
        url = subprocess.run(["gh", "pr", "create", "--head", branch, "--base", "main", "--title", branch,
                              "--body-file", str(body)], cwd=self.work, check=True, capture_output=True,
                             text=True).stdout.strip()
        return int(url.rsplit("/", 1)[1])


if __name__ == "__main__":
    unittest.main()
