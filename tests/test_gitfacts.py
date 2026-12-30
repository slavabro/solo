"""A repository is read as it is now with no process per question (sfactory/gitfacts.py), and an answer is kept
against the state it was read from (sfactory/remembered.py)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import gitfacts, identity, remembered  # noqa: E402


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=root, check=True,
                          capture_output=True, text=True).stdout.strip()


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(gitfacts.close)  # before the folder goes: its reader ends
        self.root = Path(tmp.name).resolve() / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        self.commit("one", "first\n")

    def commit(self, message: str, text: str) -> str:
        (self.root / "file.txt").write_text(text)
        git(self.root, "add", "file.txt")
        git(self.root, "commit", "-q", "-m", message)
        return git(self.root, "rev-parse", "HEAD")


class TheReaderReadsTheRepositoryAsItIsNow(Repo):
    def test_a_ref_moved_made_packed_or_deleted_since_the_reader_started_is_read_as_it_is(self) -> None:
        first = git(self.root, "rev-parse", "HEAD")
        self.assertEqual(gitfacts.commit(self.root, "refs/heads/main"), first)  # the reader starts here
        second = self.commit("two", "second\n")
        self.assertEqual(gitfacts.commit(self.root, "refs/heads/main"), second)
        self.assertEqual(gitfacts.text(self.root, "refs/heads/main", "file.txt"), "second\n")
        self.assertEqual(gitfacts.text(self.root, first, "file.txt"), "first\n")
        git(self.root, "update-ref", "refs/factory/flows/run-1", first)
        self.assertEqual(gitfacts.at(self.root, "refs/factory/flows/run-1"), first)
        git(self.root, "pack-refs", "--all")
        git(self.root, "gc", "-q", "--prune=now")
        third = self.commit("three", "third\n")
        self.assertEqual(gitfacts.commit(self.root, "refs/heads/main"), third)
        self.assertEqual(gitfacts.at(self.root, "refs/factory/flows/run-1"), first)
        git(self.root, "update-ref", "-d", "refs/factory/flows/run-1")
        self.assertIsNone(gitfacts.at(self.root, "refs/factory/flows/run-1"))

    def test_what_is_not_there_is_none_and_a_tree_is_no_commit_or_file(self) -> None:
        tree = git(self.root, "rev-parse", "HEAD^{tree}")
        self.assertIsNone(gitfacts.commit(self.root, "refs/heads/none"))
        self.assertIsNone(gitfacts.commit(self.root, tree))
        self.assertIsNone(gitfacts.text(self.root, "refs/heads/main", "none.txt"))
        self.assertTrue(gitfacts.has(self.root, "refs/heads/main", "file.txt"))
        self.assertFalse(gitfacts.has(self.root, "refs/heads/main", "none.txt"))

    def test_no_process_is_started_for_a_question_the_reader_answers(self) -> None:
        gitfacts.commit(self.root, "refs/heads/main")
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("a process per question")), \
                mock.patch.object(subprocess, "Popen", side_effect=AssertionError("a second reader")):
            for _ in range(3):
                self.assertIsNotNone(gitfacts.commit(self.root, "refs/heads/main"))
                self.assertEqual(gitfacts.text(self.root, "refs/heads/main", "file.txt"), "first\n")

    def test_a_reader_that_ended_is_started_again(self) -> None:
        head = gitfacts.commit(self.root, "refs/heads/main")
        reader = gitfacts._reader(gitfacts.layout(self.root).common)
        reader._proc.kill()
        reader._proc.wait()
        self.assertEqual(gitfacts.commit(self.root, "refs/heads/main"), head)

    def test_a_linked_worktrees_own_head_is_its_own_and_the_shared_refs_are_the_repositorys(self) -> None:
        main_head = git(self.root, "rev-parse", "HEAD")
        linked = self.root.parent / "linked"
        git(self.root, "worktree", "add", "-q", "-b", "side", str(linked))
        (linked / "side.txt").write_text("side\n")
        git(linked, "add", "side.txt")
        git(linked, "commit", "-q", "-m", "side")
        side_head = git(linked, "rev-parse", "HEAD")
        self.assertEqual(gitfacts.commit(linked, "HEAD"), side_head)
        self.assertEqual(gitfacts.commit(self.root, "HEAD"), main_head)
        self.assertEqual(gitfacts.commit(linked, "refs/heads/main"), main_head)
        self.assertEqual(gitfacts.main_checkout(linked), self.root)
        self.assertIsNone(gitfacts.main_checkout(self.root))
        self.assertEqual(gitfacts.main_folder(linked), self.root)
        self.assertEqual(gitfacts.layout(linked).common, self.root / ".git")
        self.assertEqual(len(gitfacts._readers), 1)  # one reader for the repository, whatever its worktrees

    def test_a_folder_that_is_no_checkout_or_is_gone_is_no_repo(self) -> None:
        plain = self.root.parent / "plain"
        plain.mkdir()
        self.assertFalse(gitfacts.is_repo(plain))
        self.assertFalse(gitfacts.is_repo(self.root.parent / "gone"))
        self.assertTrue(gitfacts.is_repo(self.root))
        self.assertIsNone(gitfacts.commit(self.root.parent / "gone", "refs/heads/main"))
        head = gitfacts.commit(self.root, "refs/heads/main")
        self.assertEqual(gitfacts.commit(str(self.root), "refs/heads/main"), head)  # a folder held as text is read too
        self.assertIsNone(gitfacts.origin_url(plain))


class WhatGitReadsFromItsFilesIsAskedAgainWhenTheyChange(Repo):
    def test_origin_is_read_once_and_again_when_the_remote_is_set(self) -> None:
        self.assertIsNone(gitfacts.origin_url(self.root))
        git(self.root, "remote", "add", "origin", "https://github.com/acme/app.git")
        self.assertEqual(gitfacts.origin_url(self.root), "https://github.com/acme/app.git")
        self.assertEqual(identity.of(self.root), "acme/app")
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("asked git again")):
            self.assertEqual(identity.of(self.root), "acme/app")
        git(self.root, "remote", "set-url", "origin", "git@github.com:acme/other.git")
        self.assertEqual(identity.of(self.root), "acme/other")

    def test_origins_default_branch_follows_its_ref(self) -> None:
        self.assertEqual(gitfacts.origin_head(self.root), "")
        git(self.root, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.assertEqual(gitfacts.origin_head(self.root), "main")
        git(self.root, "update-ref", "refs/remotes/origin/trunk", "HEAD")
        git(self.root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
        self.assertEqual(gitfacts.origin_head(self.root), "trunk")


class AnAnswerIsKeptAgainstItsSource(unittest.TestCase):
    def test_the_same_stamp_reads_nothing_and_another_reads_again(self) -> None:
        kept: remembered.Remembered[str, int] = remembered.Remembered()
        source, reads = {"version": 1}, []

        def read() -> int:
            reads.append(source["version"])
            return source["version"] * 10

        for _ in range(3):
            self.assertEqual(kept.ask("a", lambda: source["version"], read), 10)
        self.assertEqual(reads, [1])
        source["version"] = 2
        self.assertEqual(kept.ask("a", lambda: source["version"], read), 20)
        self.assertEqual(reads, [1, 2])
        kept.forget("a")
        self.assertEqual(kept.ask("a", lambda: source["version"], read), 20)
        self.assertEqual(reads, [1, 2, 2])

    def test_a_source_that_changes_while_it_is_read_is_read_again(self) -> None:
        kept: remembered.Remembered[str, str] = remembered.Remembered()
        source = {"version": 1}

        def read_slowly() -> str:
            source["version"] = 2  # it changes under the read
            return "from before"

        self.assertEqual(kept.ask("a", lambda: source["version"], read_slowly), "from before")
        self.assertEqual(kept.ask("a", lambda: source["version"], lambda: "now"), "now")

    def test_a_read_that_raises_keeps_nothing(self) -> None:
        kept: remembered.Remembered[str, str] = remembered.Remembered()
        with self.assertRaises(OSError):
            kept.ask("a", lambda: 1, mock.Mock(side_effect=OSError("down")))
        self.assertEqual(kept.ask("a", lambda: 1, lambda: "up"), "up")

    def test_a_files_stamp_moves_when_it_is_written_made_or_removed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "f"
            none = remembered.files(file)
            self.assertEqual(none, (None,))
            file.write_text("a")
            made = remembered.files(file)
            self.assertNotEqual(made, none)
            self.assertEqual(remembered.files(file), made)
            file.write_text("longer")
            self.assertNotEqual(remembered.files(file), made)
            file.unlink()
            self.assertEqual(remembered.files(file), none)


if __name__ == "__main__":
    unittest.main()
