"""The contract every CI system's `Provider.start` keeps (sfactory/ci/providers.py), run against each: the stand-in
CI system (`FakeProvider`, tests/test_ci.py) and GitHub Actions over real git. A new CI system subclasses it."""

from __future__ import annotations

import inspect
import unittest

from sfactory.ci.providers import Provider, ProviderError, StartRefused


class StartContract:
    """Mixed into a unittest.TestCase. The subclass makes the CI system and says what it has run."""

    def provider(self) -> Provider:
        raise NotImplementedError

    def commit(self) -> str:
        """A new commit the CI system has never run."""
        raise NotImplementedError

    def runs(self, commit: str) -> int:
        """How many runs of the full tests the CI system holds on `commit`."""
        raise NotImplementedError

    def finish(self, commit: str) -> None:
        """Give `commit` a finished run of the full tests (a result), started by nothing the factory did."""
        raise NotImplementedError

    def refuse(self, name: str) -> None:
        """Make the CI system refuse, for good, a start under `name`."""
        raise NotImplementedError

    def unreachable(self) -> None:
        """Make the CI system impossible to reach."""
        raise NotImplementedError

    def left(self, name: str) -> bool:
        """Whether anything a start under `name` left is still in the CI system (on GitHub Actions, its branch)."""
        raise NotImplementedError

    def test_a_run_reads_back_as_the_name_it_was_started_under(self) -> None:
        tc: unittest.TestCase = self  # type: ignore[assignment]
        ci, sha, other = self.provider(), self.commit(), self.commit()
        ci.start(sha, "pr-16")
        tc.assertEqual({ci.started_as(p) for p in ci.pipelines_where(commit=sha)}, {"pr-16"})
        self.finish(other)  # started by nothing the factory did
        tc.assertEqual({ci.started_as(p) for p in ci.pipelines_where(commit=other)}, {None})

    def test_forget_drops_what_a_start_left_and_forgetting_nothing_is_no_error(self) -> None:
        tc: unittest.TestCase = self  # type: ignore[assignment]
        ci, sha = self.provider(), self.commit()
        ci.start(sha, "17")
        tc.assertTrue(self.left("17"))
        ci.forget("17")
        tc.assertFalse(self.left("17"))
        ci.forget("17")  # nothing left under it
        ci.forget("never-started")

    def test_a_commit_is_started_once_under_one_name(self) -> None:
        tc: unittest.TestCase = self  # type: ignore[assignment]
        ci, sha = self.provider(), self.commit()
        tc.assertTrue(ci.start(sha, "12"))
        tc.assertEqual(self.runs(sha), 1)
        tc.assertFalse(ci.start(sha, "12"))
        tc.assertEqual(self.runs(sha), 1)

    def test_a_commit_with_a_result_is_never_started(self) -> None:
        tc: unittest.TestCase = self  # type: ignore[assignment]
        ci, sha = self.provider(), self.commit()
        self.finish(sha)
        tc.assertFalse(ci.start(sha, "13"))
        tc.assertFalse(ci.start(sha, "pr-13"))
        tc.assertEqual(self.runs(sha), 1)

    def test_refused_for_good_and_not_reachable_are_told_apart(self) -> None:
        tc: unittest.TestCase = self  # type: ignore[assignment]
        ci = self.provider()
        self.refuse("locked")
        with tc.assertRaises(StartRefused):
            ci.start(self.commit(), "locked")
        self.unreachable()
        sha = self.commit()
        with tc.assertRaises(ProviderError) as said:
            ci.start(sha, "14")
        tc.assertNotIsInstance(said.exception, StartRefused)
        tc.assertIn(sha[:12], str(said.exception))

    def test_a_start_with_a_commit_and_a_name_alone_runs_all_of_the_full_tests(self) -> None:
        """`start` takes the commit and the name first, and nothing a caller must give besides: every further
        parameter (none today; test groups later) has a default, which is all of the full tests."""
        tc: unittest.TestCase = self  # type: ignore[assignment]
        params = list(inspect.signature(type(self.provider()).start).parameters.values())
        tc.assertEqual([p.name for p in params[:3]], ["self", "commit", "name"])
        tc.assertEqual([p.name for p in params[3:] if p.default is inspect.Parameter.empty
                        and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)], [])
