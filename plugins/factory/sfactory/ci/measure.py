"""The week's measures of a project's full tests (docs/factory-ci.md, "The full tests"), each derived from a record
the factory already holds: the CI port's runs, their jobs and their earlier attempts (held in the CI memory once
finished: control.held_jobs, control.held_attempts), the lane's queue (merge/queue.py) and the run log (runlog.py, and
the causes a step kept: flow.asked_again). A figure whose source could not be read is None, said in words on every
face; never 0."""

from __future__ import annotations

import functools
import re
import sqlite3
import statistics
import tomllib
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timezone, tzinfo
from pathlib import Path
from typing import Any

from .. import atonce, flow, runlog
from .. import engine as install
from ..merge import lane as lane_mod
from ..merge import queue as lane_queue
from ..merge.checks import STEP_NAME
from ..merge.model import WORLD_CONCLUSIONS
from ..ui import fmt
from . import control
from .model import Attempt, Pipeline, State
from .providers import Provider, ProviderError

# where a test ran: at landing (a commit the lane judged, or a run started under a pull request's number), a test step
# a flow placed (started under pr-<n>), a pull request's own trigger, the default branch (its push, or the lane's start
# of a commit merged by hand), anything else
PLACES = ("landing", "test step", "pull request", "default branch", "elsewhere")
# a GitHub log line starts "<job>\t<step>\t"
JOB = re.compile(r"^(?P<job>[^\t\n]+)\t[^\t\n]*\t", re.MULTILINE)
RUNNERS = Path(__file__).with_name("testnames.toml")  # the runners whose failed-test lines the flaky list reads
CI_SOURCE, LANE_SOURCE = "the CI system", "the lane's queue and the run log"  # the two sources a figure is read from


@functools.cache
def runners() -> tuple[tuple[str, re.Pattern[str]], ...]:
    """(runner, pattern) of each entry of the registry (testnames.toml), read once a process: data, so another runner
    is one entry with a sample line, which tests/test_ci_measure.py holds. A pattern names the test in `test`, and its
    module in `where` when the runner prints it apart (a `where` that already ends with the test is its whole name)."""
    with RUNNERS.open("rb") as f:
        return tuple((r["name"], re.compile(r["pattern"], re.MULTILINE)) for r in tomllib.load(f)["runner"])


@dataclass(frozen=True)
class Figure:
    """A duration over the week, in seconds: how many were measured, their median and the slowest (None with none)."""
    n: int
    median: float | None = None
    slowest: float | None = None


def figure(samples: list[float]) -> Figure:
    return Figure(len(samples), statistics.median(samples), max(samples)) if samples else Figure(0)


@dataclass(frozen=True)
class Rerun:
    """A check that failed on an attempt and then passed when the run ran again (flaky), or that the world ended: by
    check and by the test its log names ("" when it names none), how often this week and on how many commits."""
    check: str
    test: str
    world: bool
    times: int
    commits: int


@dataclass(frozen=True)
class Week:
    """One project's full tests over a week. None: that figure's source could not be read (`errors` says why)."""
    since: float
    now: float
    places: tuple[tuple[str, int, float], ...] | None  # (one of PLACES, tests, job-minutes)
    clock: Figure | None  # a test of a commit, from its first run's start to its last run's end
    landing_clock: Figure | None  # the same, at landing only (the lane's capacity reads it)
    waited: Figure | None  # the longest wait for a runner in each test
    tested_at_landing: int | None
    failed_at_landing: int | None
    reruns: tuple[Rerun, ...] | None
    landed: int | None
    yes_to_landed: Figure | None
    fix_rounds: int | None
    asked_again: int | None
    waiting: int | None
    longest_wait: float | None  # seconds; None when nothing waits (`waiting` 0) or the queue was not read
    candidates: int
    errors: tuple[tuple[str, str], ...] = ()  # (the source, why it could not be read)
    # (runs read, runs in the week) while reads are still going on through the week's runs (control.Round): the CI
    # system's figures are None until every run is read, never a partial sum; None when they are all read
    pending: tuple[int, int] | None = None

    @property
    def tests(self) -> int | None:
        return None if self.places is None else sum(n for _, n, _ in self.places)

    @property
    def minutes(self) -> float | None:
        return None if self.places is None else sum(m for _, _, m in self.places)

    def per_landed(self) -> float | None:
        """Test runs per landed change; None when either is unread or nothing landed (never 0)."""
        return self.tests / self.landed if self.tests is not None and self.landed else None

    def per_hour(self) -> float | None:
        """Landings an hour the lane can do at most: `candidates` tests at a time, each the median time at landing."""
        median = self.landing_clock.median if self.landing_clock else None
        return self.candidates * 3600 / median if median else None

    def why(self, source: str) -> str:
        """Why a source's figures are not shown, as they say it: why it could not be read (`errors`), or, for the CI
        system while its runs are still being read, how far the reads got (`pending`, its one owner)."""
        if source == CI_SOURCE and self.pending is not None:
            return (f"{self.pending[0]:,} of {self.pending[1]:,} runs read so far; the next read goes on from "
                    "there")
        return next((w for s, w in self.errors if s == source), "")


def place(p: Pipeline, default_branch: str, judged: frozenset[str] = frozenset(), started: str | None = None) -> str:
    """Where a run of the full tests ran. At landing when its commit is one the lane judged (`judged`, from the lane's
    queue: the queue owns which commit the landing judged), whatever branch it ran on, so a head current with main
    and tested once on its pull request's run counts at landing; else by the name the factory started it under
    (`started`, as the CI port reads it back: `Provider.started_as`), never by how a CI system starts one; a run the
    factory did not start, by its own branch and event."""
    if p.commit in judged:
        return "landing"
    if started is not None:
        if started == default_branch:
            return "default branch"
        return "test step" if started.startswith(STEP_NAME.format("")) else "landing"
    if p.branch == default_branch:
        return "default branch"
    if p.event == "pull_request":
        return "pull request"
    return "elsewhere"


def failed_tests(log: str) -> tuple[tuple[str, str], ...]:
    """(job, test) for each test a failed log names, the job from the line's own prefix ("" when it has none)."""
    found: list[tuple[str, str]] = []
    patterns = runners()
    for line in log.splitlines():
        job = m.group("job") if (m := JOB.match(line)) else ""
        for _, pattern in patterns:
            for t in pattern.finditer(line):
                test, where = t.group("test"), t.group("where") if "where" in pattern.groupindex else ""
                found.append((job, (where if where.endswith(f".{test}") else f"{where}.{test}" if where
                                    else test).strip()))
    return tuple(dict.fromkeys(found))


def reruns(runs: list[tuple[Pipeline, tuple[Attempt, ...]]]) -> tuple[Rerun, ...]:
    """Each check of an earlier attempt that failed: flaky when the run then passed (one that fails again on its re-run
    is a failure, not a flake), the world's when the attempt was cancelled or timed out; by the tests its log names."""
    times: Counter[tuple[str, str, bool]] = Counter()
    commits: dict[tuple[str, str, bool], set[str]] = {}
    for p, attempts in runs:
        for a in attempts:
            world = a.conclusion in WORLD_CONCLUSIONS
            if not world and p.state is not State.PASSED:
                continue
            named = a.tests if not world else ()
            for job in a.failed:
                tests = [t for j, t in named if j in ("", job)] or [""]
                for test in tests:
                    key = (f"{p.workflow} / {job}", test, world)
                    times[key] += 1
                    commits.setdefault(key, set()).add(p.commit)
    return tuple(sorted((Rerun(c, t, w, n, len(commits[(c, t, w)])) for (c, t, w), n in times.items()),
                        key=lambda r: (-r.times, r.world, r.check, r.test)))


def _at(stamp: str) -> float:
    return datetime.fromisoformat(stamp).timestamp()


def _minutes(p: Pipeline, now: float) -> float:
    return sum((j.finished if j.finished is not None else now) - j.started for j in p.jobs or ()
               if j.started is not None) / 60


def _ci_figures(counted: list[Pipeline], again: list[tuple[Pipeline, tuple[Attempt, ...]]], default_branch: str,
                judged: frozenset[str], provider: Provider, now: float,
                ) -> tuple[tuple[tuple[str, int, float], ...], Figure, Figure, Figure, int, int]:
    """(places, clock, landing clock, waited, tested at landing, failed at landing) of the week's runs `counted`, every
    one with its jobs, and their earlier attempts `again`."""
    earlier = {p.id: sum(a.minutes for a in attempts) for p, attempts in again}
    groups: dict[tuple[str, str], list[Pipeline]] = {}
    for p in counted:
        groups.setdefault((p.commit, p.branch), []).append(p)
    totals: dict[str, list[float]] = {k: [0, 0.0] for k in PLACES}
    spans: dict[bool, list[float]] = {True: [], False: []}
    waits: list[float] = []
    tested = failed = 0
    for group in groups.values():
        where = place(group[0], default_branch, judged, provider.started_as(group[0]))
        totals[where][0] += 1
        totals[where][1] += sum(_minutes(p, now) + earlier.get(p.id, 0.0) for p in group)
        if not all(p.state in (State.PASSED, State.FAILED) for p in group):
            continue  # going, or the world ended it: says nothing of how long the tests take
        starts = [p.created for p in group if p.created is not None]
        if starts:  # a test whose runs carry no start time has no span: left out, never 0
            spans[where == "landing"].append(max(p.updated or min(starts) for p in group) - min(starts))
        queued = [j.started - j.created for p in group for j in p.jobs or ()
                  if j.started is not None and j.created is not None]
        if queued:  # a test whose jobs carry no times was not measured: left out of `waited`, never 0
            waits.append(max(queued))
        if where == "landing":
            tested += 1
            failed += any(p.state is State.FAILED for p in group)
    return (tuple((k, int(n), m) for k, (n, m) in totals.items()), figure(spans[True] + spans[False]),
            figure(spans[True]), figure(waits), tested, failed)


def week(name: str, default_branch: str, provider: Provider, workflows: set[str], candidates: int,
         now: float) -> Week:
    """The week to `now` of the project `name`'s full tests (`workflows`: their names; empty: every run counts). The
    finished runs not held yet are asked one round at a time (control.Round): until every run is read, the CI system's
    figures are None and `pending` says how far the reads got."""
    since = now - fmt.WEEK
    stamp = datetime.fromtimestamp(since, timezone.utc).isoformat(timespec="microseconds")
    errors: list[tuple[str, str]] = []
    places = clock = landing_clock = waited = tested = failed = again = None
    try:  # the commits the lane judged this week: what it landed, and the kept candidates of its `checks` put-outs
        judged = frozenset(e.landed for e in lane_queue.entries(name, (lane_queue.LANDED,), landed_since=stamp)
                           if e.landed) | frozenset(e.candidate for e in lane_queue.entries(name, (lane_queue.OUT,))
                                                    if e.outcome == lane_mod.CHECKS and e.candidate)
    except (sqlite3.Error, OSError):
        judged = frozenset()  # the queue's own figures below say it was not read; places then go by branch alone
    pending: tuple[int, int] | None = None
    try:
        runs = [p for p in provider.pipelines_where(since=since) if not workflows or p.workflow in workflows]
        window = min(since, now - install.shared().retention_days * fmt.DAY)
        done = [p for p in runs if p.state.finished]
        round_ = control.Round.of(provider)  # one read asks at most one round of the finished runs not held
        going = [p for p in runs if not p.state.finished]  # they change: asked at every read, side by side
        counted = [*control.held_jobs(name, provider, done, window, round_),
                   *(replace(p, jobs=jobs) for p, jobs in
                     zip(going, atonce.run(provider.jobs, going, atonce.machine().remote)))]
        held = control.held_attempts(name, provider, [p for p in done if p.attempt > 1], window, failed_tests,
                                     round_)
        unread = {p.id for p in counted if p.jobs is None} | {p.id for p, attempts in held if attempts is None}
    except ProviderError as e:
        errors.append((CI_SOURCE, str(e)))
    else:
        if unread:  # a partial sum is never shown as the week's: the figures wait, saying how far the reads got
            pending = (len(runs) - len(unread), len(runs))  # said by Week.why, never kept as an error
        else:
            again = [(p, attempts or ()) for p, attempts in held]
            places, clock, landing_clock, waited, tested, failed = _ci_figures(counted, again, default_branch, judged,
                                                                               provider, now)
    landed = yes = rounds = asked = waiting = longest = None
    try:
        out = lane_queue.entries(name, (lane_queue.LANDED,), landed_since=stamp)
        landed, yes_samples, rounds = len(out), [], 0
        for entry in out:
            run = runlog.get(entry.by) if entry.by else None
            rows = run.steps if run else []
            # the approval it was queued on (the step `queue` requires: the last one decided before it was queued),
            # then the person's last yes there; none (it passed on its own) leaves the change out, never a yes elsewhere
            asked = next((s.step for s in reversed(rows) if s.result == "approved" and s.ended
                          and s.ended <= entry.queued), None)
            yes_row = next((s for s in reversed(rows) if s.step == asked and s.person and s.result == "approved"
                            and s.ended and s.ended <= entry.landed_at), None)
            if yes_row is not None and yes_row.ended:
                yes_samples.append(_at(entry.landed_at) - _at(yes_row.ended))
            rounds += sum(1 for s in rows if s.result == "failed" and s.cause == lane_mod.CHECKS)
        yes = figure(yes_samples)
        asked = sum(1 for run in runlog.find(name, since=stamp)
                    if any(flow.asked_again(run.id, s.step) for s in run.steps
                           if s.result == "failed" and s.cause == lane_mod.CHECKS))
        now_waiting = lane_queue.entries(name, lane_queue.WAITING)
        waiting = len(now_waiting)
        longest = max((now - _at(e.queued) for e in now_waiting), default=None)
    except (sqlite3.Error, OSError) as e:
        errors.append((LANE_SOURCE, str(e)))
    return Week(since, now, places, clock, landing_clock, waited, tested, failed,
                None if again is None else reruns(again), landed, yes, rounds, asked, waiting, longest, candidates,
                tuple(errors), pending)


# ---- the words every face shows -----------------------------------------------------------------------------------

def _runs(n: int) -> str:
    return fmt.plural(n, "test run")


def _job_minutes(m: float) -> str:
    return f"{round(m):,} job-minutes"


def _flaky(w: Week) -> list[Rerun]:
    return [r for r in w.reruns or () if not r.world]


def lede(w: Week) -> str:
    """The week's one headline, which the Tests part and `factory ci status` lead with: runs per landed change against
    the aim, the landings whose tests failed and the flaky checks; or the nothing-landed or not-read sentence."""
    if w.pending is not None:
        return (f"This week's test runs are still being read: {w.pending[0]:,} of {w.pending[1]:,} runs read so far; "
                "the next read goes on from there.")
    if w.tests is None or w.minutes is None:
        return f"This week's test runs could not be read: {w.why(CI_SOURCE)}."
    if w.landed is None:
        return (f"This week's landings could not be read: {w.why(LANE_SOURCE)}; {_runs(w.tests)}, "
                f"{_job_minutes(w.minutes)}.")
    if not w.landed:
        return f"No change landed this week: {_runs(w.tests)}, {_job_minutes(w.minutes)}."
    failed = w.failed_at_landing or 0
    flaky = len({r.check for r in _flaky(w)})
    said_failed = ("No landing's tests failed" if not failed else
                   f"{failed} landing's tests failed" if failed == 1 else f"{failed:,} landings' tests failed")
    said_flaky = ("no check was flaky" if not flaky else
                  "1 check was flaky" if flaky == 1 else f"{flaky:,} checks were flaky")
    return (f"{w.per_landed():.1f} test runs per landed change this week; the aim is 1, plus 1 for each fix round. "
            f"{said_failed}; {said_flaky}.")


def window_words(w: Week, zone: tzinfo | None = None) -> str:
    """Where the week starts, as every moment reads (`fmt.moment`), in `zone` (None: this machine's; the Desk gives
    the engine's): "since Tue 22 Dec 14:00"."""
    return "since " + fmt.moment(datetime.fromtimestamp(w.since, timezone.utc), zone)


def _spread(f: Figure) -> str:
    return f"median {fmt.duration(f.median)}, slowest {fmt.duration(f.slowest)}"


@dataclass(frozen=True)
class Line:
    """One figure of the week as every face shows it: what it is, its words, where it is read from, and, when its
    source could not be read, why (`unread`; None when it was read): a face marks an unread figure by this field, never
    by its words."""
    what: str
    words: str
    source: str
    unread: str | None = None


def lines(w: Week, default_branch: str) -> list[Line]:
    """Each figure of the week, in the order every face shows it; an unread figure says "not read: <why>" and never
    reads as zero, and one with nothing to measure says that in words."""
    ci, lane = w.why(CI_SOURCE), w.why(LANE_SOURCE)
    out: list[Line] = []

    def add(what: str, source: str, unread: str | None, words: str = "") -> None:
        out.append(Line(what, f"not read: {unread}" if unread is not None else words, source, unread))

    if w.tests is None:
        add("Test runs per landed change", "the CI system's runs; the lane's queue", ci)
    elif w.landed is None:
        add("Test runs per landed change", "the CI system's runs; the lane's queue", lane)
    else:
        add("Test runs per landed change", "the CI system's runs; the lane's queue", None,
            f"none landed ({_runs(w.tests)})" if not w.landed else
            f"{w.per_landed():.1f} ({_runs(w.tests)}, {w.landed:,} landed; the aim is 1, plus 1 for each fix round)")
    add("On the clock", "the CI system's runs and jobs", ci if w.clock is None else None,
        "" if w.clock is None else "no test run finished" if not w.clock.n else
        f"{_spread(w.clock)} ({_runs(w.clock.n)})")
    add("Waiting for a runner", "the CI system's jobs", ci if w.waited is None else None,
        "" if w.waited is None else "no test run finished" if not w.waited.n else
        f"{_spread(w.waited)} ({_runs(w.waited.n)} whose jobs gave their times)")
    if w.yes_to_landed is None or w.landed is None:
        add("From your yes to landed", "the lane's queue and the run log", lane)
    else:
        add("From your yes to landed", "the lane's queue and the run log", None,
            "none landed" if not w.landed else "no change landed on a person's yes" if not w.yes_to_landed.n else
            f"{_spread(w.yes_to_landed)} ({fmt.plural(w.yes_to_landed.n, 'change')})")
    if w.tested_at_landing is None or w.failed_at_landing is None:
        add("Landings whose tests failed", "the CI system's runs; the lane's queue", ci)
    else:
        add("Landings whose tests failed", "the CI system's runs; the lane's queue", None,
            "none tested at landing" if not w.tested_at_landing else
            f"{w.failed_at_landing:,} of {w.tested_at_landing:,} tested at landing "
            f"({fmt.share(w.failed_at_landing, w.tested_at_landing)})")
    if w.fix_rounds is None or w.landed is None:
        add("Fix rounds per landed change", "the run log", lane)
    else:
        add("Fix rounds per landed change", "the run log", None, "none landed" if not w.landed else
            f"{w.fix_rounds / w.landed:.1f} ({fmt.plural(w.fix_rounds, 'round')}, {w.landed:,} landed)")
    add('Runs that reached "go on or stop"', "the run log and each step's kept causes",
        lane if w.asked_again is None else None, "" if w.asked_again is None else f"{w.asked_again:,}")
    if w.reruns is None:
        add("Re-runs", "the CI system's attempts", ci)
    else:
        flaky = _flaky(w)
        world = sum(r.times for r in w.reruns if r.world)
        add("Re-runs", "the CI system's attempts", None, "none" if not w.reruns else
            f"{sum(r.times for r in w.reruns):,}: {sum(r.times for r in flaky):,} flaky "
            f"({fmt.plural(len({r.check for r in flaky}), 'check')}), {world:,} the world ended (listed below)")
    add("The lane now", "the lane's queue", lane if w.waiting is None else None,
        "" if w.waiting is None else "none waiting" if not w.waiting else
        f"{w.waiting:,} waiting, the longest {fmt.duration(w.longest_wait)}")
    if w.landing_clock is None:
        add("Landings an hour it can do", "[landing] candidates and the time on the clock at landing", ci)
    else:
        add("Landings an hour it can do", "[landing] candidates and the time on the clock at landing", None,
            "not known: no test run finished at landing" if not w.landing_clock.median else
            f"at most {w.per_hour():.1f} ({w.candidates:,} at a time, {fmt.duration(w.landing_clock.median)} a "
            "test run at landing)")
    return out


def place_name(where: str, default_branch: str) -> str:
    """A place as every face names it: the default branch by its own name."""
    return default_branch if where == "default branch" and default_branch else where[:1].upper() + where[1:]


def place_lines(w: Week, default_branch: str) -> list[str]:
    """Each place in one shape: "Landing: 16 test runs, 944 job-minutes", a place with none alike."""
    if w.places is None:
        return [f"Where they ran: not read: {w.why(CI_SOURCE)}"]
    return [f"{place_name(where, default_branch)}: {_runs(n)}, {_job_minutes(m)}" for where, n, m in w.places]


def rerun_lines(w: Week) -> list[str]:
    """The flaky checks and tests, then the world's: "<check> · <test> · flaky · 2 times on 2 commits"."""
    shown = sorted(w.reruns or (), key=lambda r: (r.world, -r.times, r.check, r.test))
    return [f"{r.check} · {r.test or 'no test named'} · {'the world ended it' if r.world else 'flaky'} · "
            f"{fmt.plural(r.times, 'time')} on {fmt.plural(r.commits, 'commit')}" for r in shown]


def _figure(f: Figure | None) -> dict[str, Any] | None:
    return None if f is None else {"n": f.n, "median": f.median, "slowest": f.slowest}


def _pending(pending: tuple[int, int] | None) -> dict[str, int] | None:
    if pending is None:
        return None
    read, runs = pending
    return {"read": read, "runs": runs}


def summary(w: Week, default_branch: str) -> dict[str, Any]:
    """The week as data (the API's `tests`, `factory ci status --json`): every figure a number or null, never 0 for one
    not read."""
    return {"since": w.since, "now": w.now,
            "places": None if w.places is None else [{"where": place_name(where, default_branch), "tests": n,
                                                       "minutes": m} for where, n, m in w.places],
            "tests": w.tests, "landed": w.landed, "per_landed": w.per_landed(), "clock": _figure(w.clock),
            "landing_clock": _figure(w.landing_clock), "waited": _figure(w.waited),
            "yes_to_landed": _figure(w.yes_to_landed), "tested_at_landing": w.tested_at_landing,
            "failed_at_landing": w.failed_at_landing, "fix_rounds": w.fix_rounds, "asked_again": w.asked_again,
            "reruns": None if w.reruns is None else [{"check": r.check, "test": r.test, "world": r.world,
                                                       "times": r.times, "commits": r.commits} for r in w.reruns],
            "waiting": w.waiting, "longest_wait": w.longest_wait, "per_hour": w.per_hour(),
            "candidates": w.candidates, "errors": [{"source": s, "why": why} for s, why in w.errors],
            "pending": _pending(w.pending)}
