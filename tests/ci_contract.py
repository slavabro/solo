"""The contract every CI system's `Provider.start` keeps (sfactory/ci/providers.py), run against each: the stand-in
CI system (`FakeProvider`, tests/test_ci.py) and GitHub Actions over real git. A new CI system subclasses it."""

from __future__ import annotations

import inspect
import unittest

from sfactory.ci.providers import ForgetRefused, Provider, ProviderError, StartRefused, problem_sentence
from sfactory.merge import lane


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
        """Make the CI system refuse, for good, a start under `name`, and a drop of what one left there."""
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

    def test_the_landings_pass_forgets_the_names_of_pull_requests_no_longer_open(self) -> None:
        """The net under every other drop (merge/lane.py `sweep`): whatever `start` made under a pull request's names
        is forgotten once that pull request is no longer open, however it ended; a name whose pull request is open,
        and a name of no pull request (the default branch's), are kept; a name forgotten twice is no error."""
        tc: unittest.TestCase = self  # type: ignore[assignment]
        ci = self.provider()
        for name in ("pr-21", "21", "pr-22", "23", "main"):
            ci.start(self.commit(), name)
        tc.assertEqual(set(ci.names_left()), {"pr-21", "21", "pr-22", "23", "main"})
        still_open = {21}
        said: list[str] = []
        gone = lane.sweep(ci.names_left, ci.forget, lambda n: n in still_open, said.append)
        tc.assertEqual(sorted(gone), ["23", "pr-22"])
        tc.assertEqual(set(ci.names_left()), {"pr-21", "21", "main"})
        tc.assertTrue(self.left("pr-21") and self.left("21") and self.left("main"))
        tc.assertFalse(self.left("pr-22") or self.left("23"))
        ci.forget("pr-22")  # forgotten twice: no error
        tc.assertEqual(lane.sweep(ci.names_left, ci.forget, lambda n: n in still_open, said.append), [])
        still_open.clear()
        tc.assertEqual(sorted(lane.sweep(ci.names_left, ci.forget, lambda n: n in still_open, said.append)),
                       ["21", "pr-21"])
        tc.assertEqual(set(ci.names_left()), {"main"})

    def test_a_refused_drop_is_an_error_the_caller_sees_and_never_said_dropped(self) -> None:
        """`forget` returns only once the name is dropped: a CI system that refuses for good (a protected ref, a token
        that may push and not delete) is a ForgetRefused, one out of reach a ProviderError, and the landing's pass says
        it could not drop the name, keeps the refusal, and never says it dropped it."""
        tc: unittest.TestCase = self  # type: ignore[assignment]
        ci = self.provider()
        ci.start(self.commit(), "pr-31")
        ci.start(self.commit(), "32")
        self.refuse("pr-31")
        with tc.assertRaises(ForgetRefused):
            ci.forget("pr-31")
        tc.assertTrue(self.left("pr-31"))
        said: list[str] = []
        kept: dict[str, str] = {}
        gone = lane.sweep(ci.names_left, ci.forget, lambda n: False, said.append, kept.__setitem__)
        tc.assertEqual(gone, ["32"])  # the other name is still dropped
        tc.assertTrue(self.left("pr-31"))
        tc.assertTrue(kept["pr-31"])
        tc.assertEqual(kept["32"], "")
        tc.assertTrue(any("refused to drop" in s and "pr-31" in s for s in said), said)
        tc.assertFalse(any(s.startswith("LANE: dropped") and "pr-31" in s for s in said), said)
        ci.start(self.commit(), "33")
        self.unreachable()
        with tc.assertRaises(ProviderError) as e:
            ci.forget("33")
        tc.assertNotIsInstance(e.exception, ForgetRefused)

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

    def test_a_commits_tests_have_ended_once_every_run_of_them_has(self) -> None:
        """What ends a wait for a commit's verdict: with no run of the full tests yet, or one still going, they have
        not ended; once every run of them has, the port says so, naming the runs."""
        tc: unittest.TestCase = self  # type: ignore[assignment]
        ci, going, done = self.provider(), self.commit(), self.commit()
        tc.assertEqual(ci.ended(going), ())  # none shows yet
        tc.assertTrue(ci.start(going, "15"))
        tc.assertEqual(ci.ended(going), ())  # it goes
        self.finish(done)
        tc.assertEqual([p.commit for p in ci.ended(done)], [done])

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


class TriggerContract:
    """The trigger rules every CI system's port keeps (`Provider.trigger_files`, `trigger_problems`), run against each:
    only the full tests' workflows are rewritten, they stay the full tests, a second rewrite changes nothing, and no
    rewritten workflow is left without the factory's concurrency. Mixed into a unittest.TestCase."""

    def provider(self, pull_requests: bool) -> Provider:
        """The CI system, built for a project whose `[ci] pull_requests` is `pull_requests`."""
        raise NotImplementedError

    def files(self) -> dict[str, str]:
        """The CI files of a project: one workflow of the full tests that also starts them elsewhere, and one that is
        not the full tests."""
        raise NotImplementedError

    def pull_request_only(self) -> dict[str, str]:
        """The CI files of a project whose workflow of the full tests has a part that runs only on a pull request."""
        raise NotImplementedError

    def test_a_part_only_a_pull_request_runs_is_named_while_none_starts_them(self) -> None:
        """`never_run_problems`: with `pull_requests` off, each such part is named in a sentence that names its file;
        with it on, or in a workflow with none, nothing is."""
        tc: unittest.TestCase = self  # type: ignore[assignment]
        files = self.pull_request_only()
        said = self.provider(False).never_run_problems(files)
        tc.assertTrue(said)
        for p in said:
            tc.assertTrue(any(path in problem_sentence(p) for path in files), p)
        tc.assertEqual(self.provider(True).never_run_problems(files), [])
        tc.assertEqual(self.provider(False).never_run_problems(self.files()), [])

    def test_what_starts_them_reads_differently_before_and_after_each_rewrite(self) -> None:
        """The confirm page's before and after (`trigger_words`) differ for each workflow `trigger_files` rewrites,
        and between its rewrites with `pull_requests` off and on (one names the pull-request start, one does not)."""
        tc: unittest.TestCase = self  # type: ignore[assignment]
        files, words = self.files(), {}
        for on in (False, True):
            ci = self.provider(on)
            rewritten = ci.trigger_files(files, "trunk")
            tc.assertTrue(rewritten)
            for path, text in rewritten.items():
                with tc.subTest(pull_requests=on, path=path):
                    tc.assertNotEqual(ci.trigger_words(files[path]), ci.trigger_words(text))
                    words[on, path] = ci.trigger_words(text)
        for path in {p for _, p in words}:
            if (False, path) in words and (True, path) in words:
                tc.assertNotEqual(words[False, path], words[True, path], path)

    def test_only_the_full_tests_are_rewritten_they_stay_so_and_a_second_rewrite_changes_nothing(self) -> None:
        tc: unittest.TestCase = self  # type: ignore[assignment]
        for on in (False, True):
            with tc.subTest(pull_requests=on):
                ci, files = self.provider(on), self.files()
                full = {path for _, path in ci.full_tests(files)}
                rewritten = ci.trigger_files(files, "trunk")
                tc.assertTrue(rewritten)
                tc.assertLessEqual(set(rewritten), full)
                before = ci.trigger_problems(files, "trunk")
                for path in rewritten:
                    tc.assertTrue(any(path in problem_sentence(p) for p in before), (path, before))
                for p in before:  # its first line is its whole sentence: it names the file and leads into nothing
                    tc.assertTrue(any(path in problem_sentence(p) for path in files), p)
                    tc.assertFalse(problem_sentence(p).rstrip().endswith(":"), p)
                after = {**files, **rewritten}
                tc.assertEqual(ci.full_tests(after), ci.full_tests(files))
                tc.assertEqual(ci.trigger_files(after, "trunk"), {})
                problems = ci.trigger_problems(after, "trunk")
                tc.assertFalse([p for p in problems if any(path in p for path in rewritten)], problems)
                concurrency = ci.concurrency_problems(after)
                tc.assertFalse([p for p in concurrency if any(path in p for path in rewritten)], concurrency)
