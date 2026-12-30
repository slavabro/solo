"""The week's measures of the full tests (sfactory/ci/measure.py): every figure worked out by hand from fixtures (the
CI system's runs, jobs and earlier attempts, the lane's queue, the run log and a step's kept causes), what is not read
is never 0, and the runner registry reads each sample. Standard library only, no network; every time is injected."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import tomllib
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))
from test_ci import NOW, FakeProvider, job, settings  # noqa: E402

from sfactory import flow, outputs, runlog  # noqa: E402
from sfactory.ci import github, measure  # noqa: E402
from sfactory.ci.measure import Figure, Rerun, Week  # noqa: E402
from sfactory.ci.model import Attempt, Pipeline, State  # noqa: E402
from sfactory.ci.providers import ProviderError  # noqa: E402
from sfactory.merge import lane, queue  # noqa: E402

NAME = "acme/App"
MIN = 60.0


def iso(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="microseconds")


def run(pid, branch, commit, state=State.PASSED, secs=60.0, workflow="CI", event="push", attempt=1,
        created=NOW - 3600, updated=None, jobs=None) -> Pipeline:
    """A run of `workflow` whose one job ran `secs` (its jobs as given instead, when given)."""
    jobs = jobs if jobs is not None else [job(f"{pid}-a", started=NOW - 4000, finished=NOW - 4000 + secs)]
    return Pipeline(pid, workflow, state, branch, commit, event, "t", created,
                    updated if updated is not None else (created or NOW) + 600, attempt=attempt, jobs=tuple(jobs))


class Broken(FakeProvider):
    def pipelines_where(self, *a, **kw):
        raise ProviderError("gh: no answer")


class Undated(FakeProvider):
    """The stand-in, listing a run the CI system gave no start time (its own filter by time would drop it)."""

    def pipelines_where(self, commit="", branch="", since=None, failed=False, enough=None):
        return [p for p in super().pipelines_where(commit, branch, None, failed, enough)
                if since is None or p.created is None or p.created >= since]


class Clock:
    """The time the run log and the lane's queue write, set by the test (`at`)."""

    def __init__(self):
        self.at = NOW

    def __call__(self) -> str:
        return iso(self.at)


class StateCase(unittest.TestCase):
    """Its own state folder (the CI memory, the lane's queue, the run log) and its own clock for both records."""

    def setUp(self):
        env = mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": tempfile.mkdtemp()})
        env.start()
        self.addCleanup(env.stop)
        self.clock = Clock()
        for module in (runlog, queue):
            patcher = mock.patch.object(module, "now", self.clock)
            patcher.start()
            self.addCleanup(patcher.stop)

    def week(self, runs=(), workflows=("CI",), candidates=1, attempts=None, provider=None) -> Week:
        p = provider or FakeProvider(settings(), {}, list(runs), attempts=attempts)
        return measure.week(NAME, "main", p, set(workflows), candidates, NOW)

    def landed(self, pr, commit, at, by=""):
        entry = queue.queue(NAME, pr, f"head{pr}", f"#{pr}", by)
        return queue.put(entry, state=queue.LANDED, landed=commit, landed_at=iso(at))


class WeekTest(StateCase):
    def test_tests_and_job_minutes_by_place(self):
        self.landed(12, "ch", NOW - 3600)  # a head current with main, tested once on its pull request's run
        going = run("r9", "lane/6", "c6", State.RUNNING, jobs=[job("r9-a", State.RUNNING, started=NOW - 120,
                                                                   finished=None),
                                                               job("r9-b", State.QUEUED, started=None, finished=None)])
        runs = [run("r1", "lane/3", "c3", secs=600),  # landing: 10
                run("r2", "lane/pr-4", "c4", secs=300),  # test step: 5
                run("r3", "lane/main", "cm", secs=120),  # the default branch: the lane's start of a commit by hand, 2
                run("r4", "feature-x", "cp", secs=60, event="pull_request"),  # pull request: 1
                run("r5", "main", "cmain", secs=180),  # the default branch's push: 3
                run("r6", "other", "co", secs=240, event="schedule"),  # elsewhere: 4
                run("r7", "lane/5", "c5", secs=60), run("r8", "lane/5", "c5", secs=60, workflow="Lint"),  # one test: 2
                going,  # landing, still going: 2 so far
                run("r10", "lane/7", "c7", secs=60, attempt=2),  # landing: 1, and its earlier attempt's 4
                run("r11", "lane/8", "c8", secs=600, workflow="CodeQL"),  # not the full tests
                run("r12", "feature-h", "ch", secs=120, event="pull_request")]  # landing, by the queue: 2
        w = self.week(runs, workflows=("CI", "Lint"), attempts={"r10": (Attempt(1, "failure", ("r10-a",), 4.0),)})
        got = {where: (n, round(m, 6)) for where, n, m in w.places}
        self.assertEqual(got, {"landing": (5, 21.0), "test step": (1, 5.0), "pull request": (1, 1.0),
                               "default branch": (2, 5.0), "elsewhere": (1, 4.0)})
        self.assertEqual(w.tests, 10)
        self.assertEqual(measure.place_lines(w, "main")[3], "main: 2 test runs, 5 job-minutes")

    def test_a_rerun_is_counted_once_with_each_attempts_own_minutes(self):
        two = run("r", "lane/9", "c9", secs=60, attempt=2)  # its last attempt: 1 minute
        w = self.week([two], attempts={"r": (Attempt(1, "failure", ("r-a",), 4.0),)})
        self.assertEqual([(where, n, m) for where, n, m in w.places if n], [("landing", 1, 5.0)])
        again = self.week([two], attempts={"r": (Attempt(1, "failure", ("r-a",), 4.0),)})  # held: read the same
        self.assertEqual(again.places, w.places)

    def test_clock_and_runner_wait(self):
        def j(name, created, started, finished=NOW - 100):
            return job(name, created=created, started=started, finished=finished)
        runs = [run("t1", "lane/1", "a1", created=NOW - 1000, updated=NOW - 400,
                    jobs=[j("t1a", NOW - 1000, NOW - 990), j("t1b", NOW - 1000, NOW - 970)]),  # 600 s; waited 30
                run("t2", "lane/pr-2", "a2", created=NOW - 2000, updated=NOW - 1100,
                    jobs=[j("t2a", NOW - 2000, NOW - 1940)]),  # 900 s; waited 60
                run("t3", "lane/3", "a3", State.FAILED, created=NOW - 3000, updated=NOW - 2500,
                    jobs=[j("t3a", NOW - 3000, NOW - 2995)]),
                run("t3l", "lane/3", "a3", workflow="Lint", created=NOW - 2900, updated=NOW - 2200,
                    jobs=[j("t3b", NOW - 2900, NOW - 2880)]),  # one test: 800 s; waited 20
                run("t4", "lane/4", "a4", State.RUNNING, created=NOW - 50, jobs=[j("t4a", NOW - 50, NOW - 40, None)]),
                run("t5", "lane/5", "a5", State.CANCELLED, created=NOW - 900, updated=NOW - 800,
                    jobs=[j("t5a", NOW - 900, NOW - 300)]),  # the world ended it: left out
                run("t6", "lane/6", "a6", created=NOW - 500, updated=NOW - 300,
                    jobs=[j("t6a", None, NOW - 490)]),  # 200 s; its job gave no ready time: not in `waited`
                run("t7", "lane/7", "a7", created=None, updated=NOW - 200,
                    jobs=[j("t7a", NOW - 700, NOW - 660)])]  # no start time: no span; waited 40
        w = self.week(workflows=("CI", "Lint"), provider=Undated(settings(), {}, runs))
        self.assertEqual(w.clock, Figure(4, 700.0, 900.0))  # 200, 600, 800, 900
        self.assertEqual(w.landing_clock, Figure(3, 600.0, 800.0))  # 200, 600, 800
        self.assertEqual(w.waited, Figure(4, 35.0, 60.0))  # 20, 30, 40, 60
        self.assertEqual((w.tested_at_landing, w.failed_at_landing), (4, 1))
        none = self.week([runs[4]])
        self.assertEqual((none.clock, none.waited), (Figure(0), Figure(0)))

    def test_yes_to_landed_fix_rounds_and_asked_again(self):
        def a_run(started, rows, causes=()):
            self.clock.at = started
            r = runlog.start(NAME, "/tmp/app", "feature-delivery")
            for step, result, cause, person, at in rows:
                self.clock.at = at
                runlog.begin(r.id, step)
                runlog.end(r.id, result, person=person, cause=cause, auto=result == "approved" and not person,
                           ending=flow.not_ready("the step", runlog.CHANGE, "put out", 20) if result == "failed"
                           else None)
            runlog.finish(r.id, "ok")
            path = outputs.causes_path(r.id, "landed")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("".join(json.dumps({"cause": c, "try": n + 1}) + "\n" for n, c in enumerate(causes)))
            return r.id
        one = a_run(NOW - 9000, [("approve-merge", "approved", "", True, NOW - 5000),
                                 ("landed", "failed", lane.CHECKS, False, NOW - 4500), ("build", "ok", "", False,
                                                                                        NOW - 4000),
                                 ("approve-merge", "approved", "", False, NOW - 3500)], causes=("k1",))
        two = a_run(NOW - 20000, [("approve-merge", "approved", "", True, NOW - 9000),
                                  ("landed", "failed", lane.CHECKS, False, NOW - 8000),
                                  ("landed", "failed", lane.CHECKS, False, NOW - 6000)], causes=("k2", "k2"))
        old = a_run(NOW - 9 * 86400, [("approve-merge", "approved", "", True, NOW - 9 * 86400 + 60)])
        unasked = a_run(NOW - 30000, [("approve-design", "approved", "", True, NOW - 29000),  # a person's yes, at
                                      ("approve-merge", "approved", "", False, NOW - 3200)])  # design only
        self.clock.at = NOW - 3000
        self.landed(1, "l1", NOW - 2000, by=one)  # 3000 s after its yes
        self.landed(2, "l2", NOW - 1000, by=two)  # 8000 s after its yes
        self.landed(3, "l3", NOW - 8 * 86400, by=old)  # before the week
        self.landed(4, "l4", NOW - 500)  # queued by hand: no run, no yes to measure from
        self.landed(5, "l5", NOW - 400, by=unasked)  # the merge question passed on its own: left out, never measured
        w = self.week()  # from the design's yes
        self.assertEqual(w.landed, 4)
        self.assertEqual(w.yes_to_landed, Figure(2, 5500.0, 8000.0))
        self.assertEqual(w.fix_rounds, 3)
        self.assertEqual(w.asked_again, 1)  # the same cause twice asked go on or stop
        self.assertTrue(flow.asked_again(two, "landed"))
        self.assertFalse(flow.asked_again(one, "landed"))

    def test_landings_whose_tests_failed_and_the_lane(self):
        runs = [run("p", "lane/1", "c1", created=NOW - 1000, updated=NOW - 400),  # 600 s, passed
                run("f", "lane/2", "c2", State.FAILED, created=NOW - 2000, updated=NOW - 1200),  # 800 s, failed
                run("a", "lane/3", "c3", attempt=2, created=NOW - 3000, updated=NOW - 2100)]  # 900 s, passed again
        self.clock.at = NOW - 1500
        queue.queue(NAME, 10, "h10")
        self.clock.at = NOW - 600
        queue.put(queue.queue(NAME, 11, "h11"), state=queue.TESTING)
        w = self.week(runs, candidates=2, attempts={"a": (Attempt(1, "failure", ("a-a",), 1.0),)})
        self.assertEqual((w.tested_at_landing, w.failed_at_landing), (3, 1))
        self.assertEqual((w.waiting, w.longest_wait), (2, 1500.0))
        self.assertEqual(w.per_hour(), 2 * 3600 / 800)  # 9 an hour: two at a time, 800 s the median
        lines = {x.what: x.words for x in measure.lines(w, "main")}
        self.assertEqual(lines["Landings whose tests failed"], "1 of 3 tested at landing (33%)")
        self.assertEqual(lines["The lane now"], "2 waiting, the longest 25 min")
        self.assertEqual(lines["Landings an hour it can do"],
                         "at most 9.0 (2 at a time, 13 min a test run at landing)")
        self.assertIsNone(self.week([]).per_hour())

    def test_unread_is_never_zero(self):
        with mock.patch.object(measure.lane_queue, "entries", side_effect=sqlite3.OperationalError("locked")):
            w = self.week(provider=Broken(settings(), {}))
        self.assertEqual((w.places, w.clock, w.landing_clock, w.waited, w.tested_at_landing, w.failed_at_landing,
                          w.reruns), (None,) * 7)
        self.assertEqual((w.landed, w.yes_to_landed, w.fix_rounds, w.asked_again, w.waiting), (None,) * 5)
        self.assertEqual([s for s, _ in w.errors], [measure.CI_SOURCE, measure.LANE_SOURCE])
        for line in measure.lines(w, "main"):
            with self.subTest(what=line.what):
                self.assertIsNotNone(line.unread)  # the read state is a field a face branches on, never the words
                self.assertTrue(line.words.startswith("not read: "), line.words)
                self.assertIsNone(re.search(r"\b0\b", line.words), line.words)
        self.assertTrue(all(x.unread is None for x in measure.lines(sample(), "main")))
        self.assertEqual(measure.place_lines(w, "main"), ["Where they ran: not read: gh: no answer"])
        nothing = self.week([run(f"m{i}", "main", f"cm{i}", secs=59 * MIN) for i in range(3)])
        self.assertIsNone(nothing.per_landed())
        lines = {x.what: x.words for x in measure.lines(nothing, "main")}
        self.assertEqual(lines["Test runs per landed change"], "none landed (3 test runs)")
        self.assertEqual(measure.lede(nothing), "No change landed this week: 3 test runs, 177 job-minutes.")
        summary = measure.summary(w, "main")
        self.assertIsNone(summary["tests"])
        self.assertIsNone(summary["landed"])
        self.assertIsNone(summary["places"])


SAMPLE_PLACES = (("landing", 16, 944.0), ("test step", 4, 236.0), ("pull request", 0, 0.0),
                 ("default branch", 3, 177.0), ("elsewhere", 0, 0.0))


def sample(**over) -> Week:
    """The design's sample week, as a Week."""
    flaky = (Rerun("CI / engine", "tests.test_lane.LaneStartsTests.test_x", False, 2, 2),
             Rerun("CI / tools", "", False, 1, 1), Rerun("CI / engine", "", True, 1, 1))
    week = dict(since=NOW - 7 * 86400, now=NOW, places=SAMPLE_PLACES, clock=Figure(23, 658.0, 842.0),
                landing_clock=Figure(16, 655.0, 842.0), waited=Figure(22, 12.0, 220.0), tested_at_landing=16,
                failed_at_landing=2, reruns=flaky, landed=11, yes_to_landed=Figure(11, 2460.0, 11400.0),
                fix_rounds=2, asked_again=1, waiting=2, longest_wait=1500.0, candidates=1)
    return Week(**{**week, **over})


class Asked(FakeProvider):
    """The stand-in CI system, counting each call GitHub would be asked for a run's jobs or earlier attempts (from the
    threads a read asks them in): a run's jobs are one call; each earlier attempt is the attempt, its jobs, and its
    failed jobs' log when a job failed (ci/github.py `attempts`). `stop_at`: the call that stops the read, as a stopped
    command or a closed Desk does."""

    def __init__(self, *a, stop_at=None, **kw):
        super().__init__(*a, **kw)
        self.calls: list[str] = []
        self.answered: set[str] = set()
        self.stop_at = stop_at
        self._lock = threading.Lock()

    def _ask(self, kind, p):
        with self._lock:
            self.calls.append(f"{kind}:{p.id}")
            if self.stop_at is not None and len(self.calls) == self.stop_at:
                raise Stopped()

    def jobs(self, p):
        self._ask("jobs", p)
        got = super().jobs(p)
        with self._lock:
            self.answered.add(f"jobs:{p.id}")
        return got

    def attempts(self, p):
        got = super().attempts(p)
        for a in got:
            for kind in ("attempt", "attempt-jobs", *(("log",) if a.failed else ())):
                self._ask(f"{kind}/{a.number}", p)
        with self._lock:
            self.answered.add(f"attempts:{p.id}")
        return got


class RoundTest(unittest.TestCase):
    """A round is counted in calls: the runs it asks, in their order, up to the first that does not fit; a run whose
    attempts alone cost more than a round is read by a fresh round of its own, so it is never left out for good."""

    def test_it_takes_in_order_up_to_the_first_that_does_not_fit(self):
        r = measure.control.Round(10)
        self.assertEqual(r.take([1, 3, 3]), 3)
        self.assertEqual(r.take([6, 1]), 0)  # 3 left: the next in order does not fit, and none is skipped over
        self.assertEqual(r.take([3]), 1)
        self.assertEqual(r.left, 0)

    def test_a_run_dearer_than_a_round_is_read_by_a_fresh_one(self):
        r = measure.control.Round(10)
        self.assertEqual(r.take([30, 1]), 1)
        self.assertEqual(r.take([1]), 0)
        r = measure.control.Round(10)
        r.take([1])
        self.assertEqual(r.take([30]), 0)  # not fresh: it waits for the next read


class Stopped(BaseException):
    """A read cut short half-way."""


class ColdWeekTest(StateCase):
    """The week at this project's measured size (846 runs in a week), from a cold memory: a read asks at most one
    round of calls at once (control.Round, `[at_once] remote`), says how far it got instead of a partial sum, the next
    read asks only what is left, and a read stopped half-way loses nothing it read."""

    SIZE = 846

    def runs(self):  # newest first, as the CI system lists them; every tenth a re-run with an earlier attempt
        return [run(f"r{i}", f"lane/{i}", f"c{i}", created=NOW - 60 - i * 600, attempt=2 if i % 10 == 0 else 1)
                for i in range(self.SIZE)]

    def provider(self, stop_at=None):
        runs = self.runs()
        return Asked(settings(), {}, runs, stop_at=stop_at,
                     attempts={p.id: (Attempt(1, "failure", (f"{p.id}-a",), 1.0),) for p in runs if p.attempt > 1})

    def test_a_cold_week_is_read_a_round_at_a_time(self):
        bound = measure.control.Round.one().left
        p = self.provider()
        first = self.week(provider=p)
        self.assertEqual(len(p.calls), bound)  # one round, however many runs the week holds
        assert first.pending is not None
        read, of = first.pending
        self.assertEqual(of, self.SIZE)
        self.assertTrue(0 < read <= bound)
        self.assertIn(f"{read:,} of {of:,} runs read so far", measure.lede(first))
        self.assertIsNone(first.places)  # never a partial sum shown as the week's
        self.assertIsNone(first.reruns)
        self.assertTrue(all(f"{read:,} of {of:,} runs read so far" in x.words
                            for x in measure.lines(first, "main") if x.unread is not None))
        self.assertEqual(measure.summary(first, "main")["pending"], {"read": read, "runs": of})
        self.assertEqual(measure.summary(first, "main")["errors"], [])  # a read still going is no source unread
        self.assertIn(f"{read:,} of {of:,} runs read so far", first.why(measure.CI_SOURCE))  # the Desk's "Not read"
        before = set(p.calls)
        p.calls.clear()
        second = self.week(provider=p)
        self.assertLessEqual(len(p.calls), bound)
        self.assertFalse(before & set(p.calls))  # only what is left
        assert second.pending is not None
        self.assertGreater(second.pending[0], read)
        asked = len(before) + len(p.calls)
        reads, w = 2, second
        while w.pending is not None:
            p.calls.clear()
            w = self.week(provider=p)
            self.assertLessEqual(len(p.calls), bound)
            asked, reads = asked + len(p.calls), reads + 1
        rerun = sum(1 for r in self.runs() if r.attempt > 1)
        per_rerun = github.ATTEMPT_CALLS  # its one earlier attempt failed: the attempt, its jobs, its log
        self.assertEqual(asked, self.SIZE + rerun * per_rerun)  # each run's jobs and attempts asked once in all
        # a round leaves unspent at most what one run's attempts cost less one
        self.assertLessEqual(reads, -(-(self.SIZE + rerun * per_rerun) // (bound - per_rerun + 1)))
        self.assertEqual(w.tests, self.SIZE)
        p.calls.clear()
        self.week(provider=p)
        self.assertEqual(p.calls, [])  # all held: a warm read asks nothing

    def test_a_read_stopped_half_way_loses_nothing(self):
        bound = measure.control.Round.one().left
        p = self.provider(stop_at=bound // 2)
        with self.assertRaises(Stopped):
            self.week(provider=p)
        answered = set(p.answered)
        self.assertTrue(answered)
        p = self.provider()
        self.week(provider=p)
        self.assertFalse(answered & set(p.calls))  # what the stopped read got is held: never asked again


class LedeTest(unittest.TestCase):
    def test_each_sentence_word_for_word(self):
        self.assertEqual(measure.lede(sample()), "2.1 test runs per landed change this week; the aim is 1, plus 1 for "
                                                 "each fix round. 2 landings' tests failed; 2 checks were flaky.")
        self.assertEqual(measure.lede(sample(failed_at_landing=0, reruns=())),
                         "2.1 test runs per landed change this week; the aim is 1, plus 1 for each fix round. No "
                         "landing's tests failed; no check was flaky.")
        self.assertEqual(measure.lede(sample(landed=0, places=(("default branch", 3, 177.0),))),
                         "No change landed this week: 3 test runs, 177 job-minutes.")
        self.assertEqual(measure.lede(sample(places=None, errors=((measure.CI_SOURCE, "gh: no answer"),))),
                         "This week's test runs could not be read: gh: no answer.")
        self.assertEqual(measure.lede(sample(landed=None, errors=((measure.LANE_SOURCE, "locked"),))),
                         "This week's landings could not be read: locked; 23 test runs, 1,357 job-minutes.")

    def test_the_sample_weeks_lines(self):
        got = {x.what: x.words for x in measure.lines(sample(), "main")}
        self.assertEqual(got["Test runs per landed change"],
                         "2.1 (23 test runs, 11 landed; the aim is 1, plus 1 for each fix round)")
        self.assertEqual(got["On the clock"], "median 10 min, slowest 14 min (23 test runs)")  # fmt.duration
        self.assertEqual(got["Landings whose tests failed"], "2 of 16 tested at landing (12%)")  # fmt.share: 12.5 rounds to even
        self.assertEqual(got["Fix rounds per landed change"], "0.2 (2 rounds, 11 landed)")
        self.assertEqual(got["Re-runs"], "4: 3 flaky (2 checks), 1 the world ended (listed below)")
        self.assertEqual(got["Landings an hour it can do"],
                         "at most 5.5 (1 at a time, 10 min a test run at landing)")
        self.assertEqual(measure.place_lines(sample(), "main"),
                         ["Landing: 16 test runs, 944 job-minutes", "Test step: 4 test runs, 236 job-minutes",
                          "Pull request: 0 test runs, 0 job-minutes", "main: 3 test runs, 177 job-minutes",
                          "Elsewhere: 0 test runs, 0 job-minutes"])
        self.assertEqual(measure.rerun_lines(sample())[0],
                         "CI / engine · tests.test_lane.LaneStartsTests.test_x · flaky · 2 times on 2 commits")
        self.assertEqual(measure.rerun_lines(sample())[-1], "CI / engine · no test named · the world ended it · 1 time "
                                                            "on 1 commit")


class RerunsTest(unittest.TestCase):
    def test_the_flaky_list_by_check_and_test(self):
        log = "engine\tRun tests\tFAIL: test_x (tests.test_lane.LaneStartsTests.test_x)"
        failed = Attempt(1, "failure", ("engine",), 3.0, tests=measure.failed_tests(log))

        def p(pid, state, commit):
            return run(pid, "lane/1", commit, state)
        got = measure.reruns([(p("1", State.PASSED, "x1"), (failed,)),  # failed, then passed: flaky
                              (p("2", State.FAILED, "x2"), (failed,)),  # red again on its re-run: a failure
                              (p("3", State.PASSED, "x3"), (Attempt(1, "cancelled", ("tools",), 1.0),)),  # the world's
                              (p("4", State.PASSED, "x4"), (failed,))])  # the same test flaky on another commit
        self.assertEqual(got, (Rerun("CI / engine", "tests.test_lane.LaneStartsTests.test_x", False, 2, 2),
                               Rerun("CI / tools", "", True, 1, 1)))


class FailedTestsTest(unittest.TestCase):
    def test_each_registry_entry_reads_its_sample(self):
        with measure.RUNNERS.open("rb") as f:
            entries = tomllib.load(f)["runner"]
        self.assertEqual([r["name"] for r in entries], [name for name, _ in measure.runners()])
        for r in entries:
            with self.subTest(runner=r["name"]):
                self.assertEqual(measure.failed_tests(r["sample"]), (("", r["names"]),))
                self.assertEqual(measure.failed_tests(f"shard (3)\tRun tests\t{r['sample']}"),
                                 (("shard (3)", r["names"]),))
        self.assertEqual(measure.failed_tests("engine\tRun tests\tall 412 tests passed\nok"), ())

    def test_unittest_names_a_test_by_its_whole_id_as_each_python_prints_it(self):
        whole = (("", "tests.test_lane.LaneStartsTests.test_x"),)
        self.assertEqual(measure.failed_tests("FAIL: test_x (tests.test_lane.LaneStartsTests.test_x)"), whole)  # 3.11+
        self.assertEqual(measure.failed_tests("ERROR: test_x (tests.test_lane.LaneStartsTests.test_x) (case=1)"),
                         whole)  # a subTest
        self.assertEqual(measure.failed_tests("FAIL: test_x (tests.test_lane.LaneStartsTests)"), whole)  # before 3.11

    def test_the_registry_is_read_once(self):
        measure.runners.cache_clear()
        with mock.patch.object(measure.tomllib, "load", wraps=tomllib.load) as load:
            measure.failed_tests("\n".join(["FAIL: test_x (a.B.test_x)"] * 50))
            measure.failed_tests("FAIL: test_y (a.B.test_y)")
        self.assertEqual(load.call_count, 1)


if __name__ == "__main__":
    unittest.main()
