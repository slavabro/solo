"""The run log's run places (sfactory/runlog.py `Slots`, `take`): how many runs may work at once, every start and
every resume taking one in one transaction, so two processes (two engine builds side by side) never take one free
place twice, and a run with none free waiting its turn, a resume before a new start; and
`reasons`, the words of a window's step attempts. `write_run` writes runs at given times for any test that needs them.
Run: python3 -m unittest discover -s tests"""

from __future__ import annotations

import datetime as dt
import multiprocessing
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from unittest import mock
from zoneinfo import ZoneInfo

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import brief, causes, endings, endingsources, flow, runlog  # noqa: E402
from sfactory.ui import fmt as ui_fmt  # noqa: E402

HOLDS = {runlog.SLOT: "yes"}
DEADLINE = 60.0


def start(project: str, key: str, data: dict[str, str] | None = None, placed: bool = True) -> runlog.Run:
    """A run on a task; `placed`: it took its run place (a roomy limit), else it is recorded waiting for one."""
    run = runlog.start(project, "", "feature", target="task", subject=key,
                       data=HOLDS if data is None else data)
    if placed:
        assert runlog.take(run.id, runlog.Slots(99, 99)).go
    return run


def compete(db: str, run_id: str, about_to_call: Any, said: Any) -> None:
    """One engine process taking the last free place."""
    os.environ["FACTORY_RUNS_DB"] = db
    about_to_call.set()
    said.put(("placed" if runlog.take(run_id, runlog.Slots(1, 9)).go else "waits", run_id))


class SlotsTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = str(Path(tmp.name) / "runs.db")
        env = mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": self.db})
        env.start()
        self.addCleanup(env.stop)

    def test_a_waiting_run_an_ended_one_and_one_with_no_slot_hold_none(self) -> None:
        waits, ended = start("p", "1"), start("p", "2")
        start("p", "3", data={})  # an approval's own run
        start("p", "4")
        start("other", "5")
        runlog.finish(ended.id, "ok")
        slots = runlog.Slots(project=3, machine=3, waiting=frozenset({waits.id}))
        runs = runlog.open_runs()
        self.assertEqual((slots.used(runs, "p"), slots.used(runs)), (1, 2))  # p: task 4; the machine: 4 and 5
        self.assertEqual(slots.free(runs, "p"), 1)  # the project has 2 left, the machine 1

    def test_the_project_and_the_machine_each_bind(self) -> None:
        start("p", "1")
        start("other", "2")
        runs = runlog.open_runs()
        for project, machine, free in ((1, 9, 0), (2, 9, 1), (9, 2, 0), (9, 3, 1), (4, 4, 2), (1, 1, 0)):
            self.assertEqual(runlog.Slots(project, machine).free(runs, "p"), free, (project, machine))
        third = start("p", "3", placed=False)
        self.assertEqual(runlog.get(third.id).held, "place")  # recorded waiting for a place
        self.assertEqual(runlog.Slots(2, 9).free(runlog.open_runs(), "p"), 0)  # the place left is its, not a new one's
        self.assertEqual(runlog.take(third.id, runlog.Slots(1, 9)).limit, "project")
        self.assertEqual(runlog.take(third.id, runlog.Slots(9, 2)).limit, "machine")
        self.assertTrue(runlog.take(third.id, runlog.Slots(2, 3)).go)
        self.assertEqual(runlog.get(third.id).held, "")

    def test_a_third_start_waits_while_two_hold_the_places_and_says_who(self) -> None:
        slots = runlog.Slots(2, 9)
        one, two, three = start("p", "1", placed=False), start("p", "2", placed=False), start("p", "3", placed=False)
        self.assertTrue(runlog.take(one.id, slots).go and runlog.take(two.id, slots).go)
        place = runlog.take(three.id, slots)
        self.assertFalse(place.go)
        self.assertEqual([r.id for r in place.holders], [one.id, two.id])
        self.assertEqual(place.says, f"waits for a run place: this project's 2 held by feature on task 1 ({one.id}); "
                                     f"feature on task 2 ({two.id})")
        runs = runlog.open_runs()
        self.assertEqual((runlog.get(three.id).held, slots.used(runs, "p"), slots.free(runs, "p")), ("place", 2, 0))
        self.assertEqual(runlog.take(three.id, slots).go, False)  # asked again: still its turn to wait
        runlog.finish(one.id, "ok")
        self.assertTrue(runlog.take(three.id, slots).go)
        self.assertEqual(runlog.get(three.id).held, "")
        self.assertTrue(runlog.take(three.id, slots).go)  # asked again: it keeps its place

    def test_a_resume_goes_before_a_waiting_new_start(self) -> None:
        working, waiting = start("p", "1", placed=False), start("p", "2")
        asking = runlog.Slots(1, 9, frozenset({waiting.id}))  # it waits for a person: it holds no place
        self.assertTrue(runlog.take(working.id, asking).go)
        late_start = start("p", "3", placed=False)
        self.assertFalse(runlog.take(late_start.id, asking).go)  # the new start waits first
        slots = runlog.Slots(1, 9)
        runlog.begin(waiting.id, "design")  # the waiting run has worked; the person answers and it goes on
        runlog.wait_for_place(waiting.id)
        self.assertFalse(runlog.take(waiting.id, slots).go)
        self.assertEqual([r.id for r in slots.queue(runlog.open_runs(), "p")], [waiting.id, late_start.id])
        runlog.finish(working.id, "ok")
        place = runlog.take(late_start.id, slots)
        self.assertEqual((place.go, place.ahead), (False, 1))  # the resume is ahead of it
        self.assertTrue(runlog.take(waiting.id, slots).go)
        self.assertIn("feature on task 2", runlog.take(late_start.id, slots).says)

    def test_a_run_waiting_for_a_person_or_with_no_slot_goes_at_once_or_holds_none(self) -> None:
        light = start("p", "1", data={}, placed=False)
        self.assertEqual(runlog.get(light.id).held, "")
        self.assertTrue(runlog.take(light.id, runlog.Slots(1, 1)).go)
        runlog.wait_for_place(light.id)
        self.assertEqual(runlog.get(light.id).held, "")
        asks = start("p", "2", placed=False)
        self.assertTrue(runlog.take(asks.id, runlog.Slots(1, 1)).go)
        third = start("p", "3", placed=False)
        self.assertTrue(runlog.take(third.id, runlog.Slots(1, 1, frozenset({asks.id}))).go)

    def test_a_run_waiting_for_an_event_holds_no_place_and_takes_one_again_to_work(self) -> None:
        slots = runlog.Slots(1, 9)
        landing, other = start("p", "1"), start("p", "2", placed=False)
        runlog.begin(landing.id, "landed")
        self.assertFalse(runlog.take(other.id, slots).go)
        self.assertTrue(runlog.await_event(landing.id, ["lane.landed"], {}))  # it waits for the lane: the place goes back
        self.assertFalse(runlog.await_event(landing.id, ["lane.landed"], {}))  # once
        runs = runlog.open_runs()
        self.assertEqual((slots.used(runs, "p"), [r.id for r in slots.queue(runs, "p")]), (0, [other.id]))
        self.assertTrue(runlog.take(other.id, slots).go)
        runlog.wait_for_place(landing.id)  # put out of the lane: its sync needs the code
        self.assertEqual((runlog.get(landing.id).held, runlog.get(landing.id).data[runlog.SLOT]), ("place", "yes"))
        self.assertFalse(runlog.take(landing.id, slots).go)  # the other holds the one place now
        runlog.finish(other.id, "ok")
        self.assertTrue(runlog.take(landing.id, slots).go)
        self.assertEqual(slots.used(runlog.open_runs(), "p"), 1)

    def test_a_run_waiting_for_a_place_or_with_none_gives_nothing_back(self) -> None:
        waiting, light = start("p", "1", placed=False), start("p", "2", data={})
        for run in (waiting, light):
            runlog.begin(run.id, "landed")
        self.assertFalse(runlog.await_event(waiting.id, ["e"], {}) or runlog.await_event(light.id, ["e"], {}))

    def test_the_latest_runs_of_one_project_among_others_newer_ones(self) -> None:
        for n, (project, key) in enumerate((("p", "1"), ("p", "2"), ("p", "3"), ("other", "4"), ("other", "5"))):
            run = start(project, key)
            with sqlite3.connect(self.db) as con:  # each a minute after the one before
                con.execute("UPDATE runs SET started = ? WHERE id = ?", (f"2026-12-01T10:0{n}:00+00:00", run.id))
            con.close()
        self.assertEqual([r.subject for r in runlog.recent(2, "p")], ["3", "2"])
        self.assertEqual([r.subject for r in runlog.recent(3)], ["5", "4", "3"])
        self.assertEqual(runlog.recent(3, "nowhere"), [])

    def test_a_column_matched_against_a_list_is_any_of_them_however_long_the_list(self) -> None:
        on = {key: start("p", key).id for key in ("1", "2", "3")}
        start("other", "1")
        self.assertEqual({r.id for r in runlog.find("p", subject=["1", "3"])}, {on["1"], on["3"]})
        self.assertEqual(runlog.find("p", subject=[]), [])
        with sqlite3.connect(self.db) as con:  # more values than one statement takes as its own
            many = con.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER) + 1
        con.close()
        self.assertEqual({r.id for r in runlog.find("p", subject=[str(n) for n in range(many)])}, {on["1"], on["2"],
                                                                                                    on["3"]})

    def test_two_processes_on_one_free_place_place_one_run(self) -> None:
        ids = [start("p", key, placed=False).id for key in ("1", "2")]
        ctx = multiprocessing.get_context("spawn")
        said, ready = ctx.Queue(), [ctx.Event(), ctx.Event()]
        both = [ctx.Process(target=compete, args=(self.db, key, event, said)) for key, event in zip(ids, ready)]
        gate = sqlite3.connect(self.db, isolation_level=None)
        self.addCleanup(gate.close)
        gate.execute("BEGIN IMMEDIATE")  # neither can count or insert until both are about to
        try:
            for proc in both:
                proc.start()
                self.addCleanup(proc.kill)
            for event in ready:
                self.assertTrue(event.wait(DEADLINE), "a process never reached its start")
        finally:
            gate.execute("ROLLBACK")
        got = dict(said.get(timeout=DEADLINE) for _ in both)
        for proc in both:
            proc.join(DEADLINE)
        self.assertEqual(sorted(got), ["placed", "waits"])
        self.assertEqual(runlog.get(got["waits"]).held, "place")
        self.assertEqual(runlog.get(got["placed"]).held, "")


def write_run(rows: Sequence[Mapping[str, Any]], now: dt.datetime) -> list[runlog.Run]:
    """Runs, their steps and the words kept with each step, written straight into the run log (`$FACTORY_RUNS_DB`) at
    given times, because `runlog.start`, `begin` and `end` stamp the real clock. A row: `id`, `project` ("p"), `process`
    ("flow"), `target` ("project") and `subject` (""), `started` and `ended` in seconds before `now` (`ended` None: still open), `result`, and `steps`, each
    `step`, `begun`, `ended`, `result`, `person`, `auto`, `cause`, `note` (the words, "" for none)."""
    def at(ago: float | None) -> str | None:
        return None if ago is None else (now - dt.timedelta(seconds=ago)).astimezone(dt.timezone.utc).isoformat(
            timespec="microseconds")

    out = []
    con = runlog.connect()
    try:
        for row in rows:
            run = runlog.Run(id=row["id"], project=row.get("project", "p"), root="", process=row.get("process", "flow"),
                             target=row.get("target", "project"), subject=row.get("subject", ""), who="desk", session="", executor="engine", billing="plan",
                             started=at(row["started"]) or "", ended=at(row.get("ended")), result=row.get("result"))
            runlog._insert(con, run)
            for seq, s in enumerate(row.get("steps", ()), 1):
                attempt = sum(x["step"] == s["step"] for x in row["steps"][:seq])
                con.execute("INSERT INTO steps(run, seq, step, attempt, begun, ended, result, model, auto, who, person, "
                            "cause) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            (run.id, seq, s["step"], attempt, at(s["begun"]), at(s.get("ended")), s.get("result"), "",
                             int(s.get("auto", False)), "desk" if s.get("person") else "", int(s.get("person", False)),
                             s.get("cause", "")))
                con.execute("INSERT INTO outputs(run, seq, step, attempt, base, note) VALUES(?,?,?,?,?,?)",
                            (run.id, seq, s["step"], attempt, "", s.get("note", "")))
            out.append(run)
        con.commit()
    finally:
        con.close()
    return out


class EachTest(unittest.TestCase):
    """runlog.each: the runs `find` matches, newest first, each read only when the walk reaches it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": str(Path(tmp.name) / "runs.db")})
        env.start()
        self.addCleanup(env.stop)
        now = dt.datetime.now(dt.timezone.utc)
        write_run([{"id": "old", "process": "d", "started": 300, "ended": 290, "steps": [{"step": "s", "begun": 300}]},
                   {"id": "other", "process": "x", "started": 200, "ended": 190},
                   {"id": "new", "process": "d", "started": 100, "ended": None},
                   {"id": "elsewhere", "project": "q", "process": "d", "started": 50, "ended": None}], now)
        self.now = now

    def test_it_walks_newest_first_through_what_matches(self):
        self.assertEqual([r.id for r in runlog.each("p", process="d")], ["new", "old"])
        self.assertEqual([r.id for r in runlog.each("p", since=self.now - dt.timedelta(seconds=250))], ["new", "other"])
        self.assertEqual([s.step for s in list(runlog.each("p", process="d"))[1].steps], ["s"])  # with its steps
        with self.assertRaises(runlog.RunLogError):
            next(runlog.each("p", nothing="d"))

    def test_a_walk_that_stops_reads_no_further(self):
        with mock.patch.object(runlog, "_load", wraps=runlog._load) as load:
            walk = runlog.each("p")
            self.assertEqual(next(walk).id, "new")
            walk.close()
        self.assertEqual(load.call_count, 1)


class ReasonsTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": str(Path(tmp.name) / "runs.db")})
        env.start()
        self.addCleanup(env.stop)

    def test_endings_of_reads_rows_before_the_record_as_legacy(self) -> None:
        """A v5 row with plain text reads as `ending.legacy`: its text, as recorded, the quote, never read for meaning."""
        now = dt.datetime(2026, 12, 22, 12, tzinfo=dt.timezone.utc)
        day = 86400
        write_run([
            {"id": "new", "started": day, "ended": day - 60, "result": "failed",
             "steps": [{"step": "build", "begun": day, "ended": day - 30, "result": "ok"},
                       {"step": "build", "begun": day - 30, "ended": day - 60, "result": "failed",
                        "note": "the tests did not pass"}]},
            {"id": "theirs", "project": "q", "started": day, "ended": day - 60, "result": "failed",
             "steps": [{"step": "build", "begun": day, "ended": day - 60, "result": "failed", "note": "not ours"}]},
        ], now)
        runs = runlog.find("p")
        found = runlog.endings_of(runs)
        self.assertEqual(list(found), [("new", 2)])
        self.assertEqual(found[("new", 2)].kind, endings.LEGACY)
        self.assertEqual(found[("new", 2)].said.text, "the tests did not pass")
        told = runlog.why(runs[0], 2, when=str)
        self.assertEqual(told.quote, "the tests did not pass")
        self.assertEqual(runlog.endings_of([]), {})


def failed_here(step: str = "Build", words: str = "2 tests failed", cls: str = causes.CHANGE) -> endings.Ending:
    """A check's record, as a step that ended badly brings it."""
    return endingsources.CheckSource().ending(endingsources.CheckFact(step, "", 1, cls, 20, line=words))


def said(iso: str) -> str:
    """How the test's face says an instant: the instant itself, marked, so a test sees which one the reader gave."""
    return f"<{iso}>"


class WriterTest(ReasonsTest):
    """The writer takes the record: one fact, set at one place, in one transaction with the row."""

    def test_a_step_that_ended_badly_brings_its_record_and_its_class(self) -> None:
        run = runlog.start("p", "", "feature")
        runlog.begin(run.id, "build")
        for result, given, said in (("failed", {"cause": causes.CHANGE}, "records why"),
                                    ("interrupted", {}, "records why"),
                                    ("failed", {"ending": failed_here()}, "records its class"),
                                    ("failed", {"cause": causes.WORLD, "ending": failed_here()}, "differ")):
            with self.subTest(result=result, said=said), self.assertRaisesRegex(runlog.RunLogError, said):
                runlog.end(run.id, result, **given)
        self.assertIsNone(runlog.get(run.id).steps[0].ended)  # nothing was half written
        row = runlog.end(run.id, "failed", cause=causes.CHANGE, ending=failed_here())
        told = runlog.why(runlog.get(run.id), row.seq, when=str)
        self.assertEqual((told.kind, told.quote), ("check.failed", "2 tests failed"))

    def test_the_outputs_take_no_note_and_words_go_to_a_step_on_record(self) -> None:
        run = runlog.start("p", "", "feature")
        row = runlog.begin(run.id, "build")
        runlog.output_begin(run.id, row.seq, "build", 1, "")
        with self.assertRaisesRegex(runlog.RunLogError, "unknown output fields"):
            runlog.output_end(run.id, row.seq, note="the tests did not pass")
        with self.assertRaisesRegex(runlog.RunLogError, "has no step 9"):
            runlog.add_ending(run.id, 9, failed_here())
        self.assertNotIn("note", runlog.outputs(run.id)[0])


class ReaderTest(ReasonsTest):
    """What happened next and what a person can do, from the run log alone, the times said in a pinned zone."""

    def setUp(self) -> None:
        super().setUp()
        tz = mock.patch.dict(os.environ, {"TZ": "Asia/Jerusalem"})
        tz.start()
        self.addCleanup(lambda: (tz.stop(), time.tzset()))
        time.tzset()

    def failed_once(self, executor: str = "engine") -> tuple[runlog.Run, runlog.StepRow]:
        run = runlog.start("p", "", "feature", parallel=True)
        runlog.begin(run.id, "build")
        if executor != runlog.ENGINE_EXECUTOR:  # a closed run of the old session executor, as history keeps it
            runlog._set(run.id, executor=executor)
        return run, runlog.end(run.id, "failed", cause=causes.CHANGE, ending=failed_here())

    def test_a_later_attempt_running_passed_or_failed_again(self) -> None:
        run, first = self.failed_once()
        again = runlog.begin(run.id, "build")
        told = runlog.why(runlog.get(run.id), first.seq, when=said)
        self.assertEqual((told.next, told.you, told.can_do),
                         (f"Started again at <{again.begun}>; it is running.", "Nothing for you to do.", ()))
        runlog.end(run.id, "ok")
        told = runlog.why(runlog.get(run.id), first.seq, when=said)
        self.assertEqual((told.next, told.can_do), (f"Tried again at <{again.begun}> and it passed.", ()))
        run, first = self.failed_once()
        again = runlog.begin(run.id, "build")
        runlog.end(run.id, "failed", cause=causes.CHANGE, ending=failed_here())
        self.assertEqual(runlog.why(runlog.get(run.id), first.seq, when=said).next,
                         f"Tried again at <{again.begun}> and it ended badly again.")

    def test_held_for_a_person_or_by_the_system(self) -> None:
        """Whether the run waits for a person is the reader's own to say (brief.waits: the open step's kept brief),
        so no face passes it and every face tells the same."""
        run, first = self.failed_once()
        runlog.begin(run.id, "approve")
        told = runlog.why(runlog.get(run.id), first.seq, when=str)
        self.assertEqual((told.next, told.can_do), ("", ()))  # no decision is kept for it: it waits for no one
        brief.save({"run": run.id, "step": "approve"})  # its decision is kept: the inbox lists it
        told = runlog.why(runlog.get(run.id), first.seq, when=str)
        self.assertEqual(told.next, "The run waits for you: an answer at approve.")
        self.assertEqual([d.key for d, _ in told.can_do], ["answer"])
        brief.path_for(run.id, "approve").unlink()  # answered: its brief goes
        runlog.hold(run.id, runlog.PLACE)
        told = runlog.why(runlog.get(run.id), first.seq, when=str)
        self.assertEqual((told.next.startswith("The run is held: "), told.you, told.can_do),
                         (True, "Nothing for you to do.", ()))

    def test_resumable_offers_the_resume_on_the_stopped_step_only(self) -> None:
        run = runlog.start("p", "", "feature", parallel=True)
        runlog.begin(run.id, "build")
        early = runlog.end(run.id, "failed", cause=causes.CHANGE, ending=failed_here())
        runlog.begin(run.id, "build")
        last = runlog.end(run.id, "failed", cause=causes.CHANGE, ending=failed_here())
        runlog.finish(run.id, "failed")
        done = runlog.get(run.id)
        told = runlog.why(done, last.seq, when=str)
        self.assertEqual((told.next, [(d.key, says) for d, says in told.can_do]),
                         ("The run stopped here.", [("flow-resume", "Resume from this step")]))
        self.assertEqual(runlog.why(done, early.seq, when=str).can_do, ())  # an earlier attempt: tried again since

    def test_an_ended_run_that_cannot_resume_offers_a_new_one(self) -> None:
        run, first = self.failed_once()
        runlog.finish(run.id, "stopped")
        told = runlog.why(runlog.get(run.id), first.seq, when=str)
        self.assertEqual((told.next, [(d.key, says) for d, says in told.can_do]),
                         ("The run was stopped.", [("flow-run", "Start a new run")]))
        run, first = self.failed_once(executor="session")  # a run the engine does not drive: no button
        runlog.finish(run.id, "stopped")
        self.assertEqual(runlog.why(runlog.get(run.id), first.seq, when=str).can_do, ())

    def test_a_run_that_failed_between_steps(self) -> None:
        run = runlog.start("p", "", "feature", parallel=True)
        runlog.begin(run.id, "build")
        runlog.end(run.id, "ok")
        runlog.finish(run.id, "failed")
        told = runlog.why(runlog.get(run.id), when=str)
        self.assertEqual((told.kind, told.sentence, [(d.key, says) for d, says in told.can_do]), (
            "engine.between_steps", "The engine stopped the run between steps; no step is at fault.",
            [("flow-resume.run", "Resume the run")]))
        ok = runlog.start("p", "", "feature", subject="2", parallel=True)
        runlog.finish(ok.id, "ok")
        self.assertIsNone(runlog.why(runlog.get(ok.id), when=str))  # a run that ended well has nothing to tell

    def test_a_note_on_a_step_that_went_well_has_no_what_next_and_no_actions(self) -> None:
        """A person's words on an approval are kept and told, but the step did not end badly: no 'what came next', no
        button, in a run that ended ok, in one still waiting, and in one that failed later at another step."""
        for later in ("ok", "waiting", "failed"):
            with self.subTest(later):
                run = runlog.start("p", "", "feature", parallel=True, subject=later)
                row = runlog.begin(run.id, "approve")
                runlog.end(run.id, "approved", who="desk", person=True)
                runlog.output_begin(run.id, row.seq, "approve", row.attempt, "")
                runlog.add_ending(run.id, row.seq, endingsources.HumanSource().ending(
                    endingsources.HumanFact("Approve", "approved", 5, "keep the old name in the docs")))
                if later == "waiting":
                    runlog.begin(run.id, "look")
                    brief.save({"run": run.id, "step": "look"})
                    self.addCleanup(brief.path_for(run.id, "look").unlink, missing_ok=True)
                elif later == "failed":
                    runlog.begin(run.id, "build")
                    runlog.end(run.id, "failed", cause=causes.CHANGE, ending=failed_here())
                    runlog.finish(run.id, "failed")
                else:
                    runlog.finish(run.id, "ok")
                told = runlog.why(runlog.get(run.id), row.seq, when=str)
                self.assertEqual((told.kind, told.next, told.you, told.can_do), ("person.noted", "", "", ()))
                self.assertEqual(told.quote, "keep the old name in the docs")

    def test_a_sleep_across_midnight_says_the_day(self) -> None:
        """The times are said by the face's own `when` (ui/fmt.py `instant`, in its zone), from fixed instants: a sleep
        from 23:50 to 00:20 in the zone names both days, whatever the clock says now."""
        since, until = "2026-12-20T21:50:00+00:00", "2026-12-20T22:20:00+00:00"  # 23:50 and 00:20 in Jerusalem
        run = runlog.start("p", "", "feature", parallel=True)
        row = runlog.begin(run.id, "build")
        runlog.end(run.id, "interrupted", ending=endingsources.EngineSource().ending(endingsources.EngineFact(
            "Build", "slept", since=since, until=until)))
        told = runlog.why(runlog.get(run.id), row.seq, when=lambda iso: ui_fmt.instant(iso, ZoneInfo("Asia/Jerusalem")))
        self.assertEqual(told.sentence, "The machine slept from Sun 20 Dec 23:50 to Mon 21 Dec 00:20 while Build ran, "
                                        "so it was cut short.")


class RunCauseTest(ReasonsTest):
    """Two runs that failed the same way have one cause, whatever paths their words hold; another kind or name is
    another cause."""

    def failed(self, ending: endings.Ending) -> runlog.Run:
        run = runlog.start("p", "", "feature", parallel=True)
        runlog.begin(run.id, "build")
        runlog.end(run.id, "failed", cause=causes.CHANGE, ending=ending)
        return runlog.finish(run.id, "failed")

    def test_one_cause_for_one_way_of_failing(self) -> None:
        a = self.failed(failed_here(words="FAIL in /tmp/run-1/test_a.py after 3.2 s"))
        b = self.failed(failed_here(words="FAIL in /tmp/run-2/test_a.py after 4.7 s"))
        self.assertEqual(flow.run_cause(a), flow.run_cause(b))
        other_step = self.failed(failed_here(step="Verify", words="FAIL in /tmp/run-3/test_a.py after 1 s"))
        other_kind = self.failed(endingsources.StepSource().ending(endingsources.StepFact(
            "Build", "missing_file", causes.CHANGE, 20, files="build.md")))
        self.assertEqual(len({flow.run_cause(r) for r in (a, other_step, other_kind)}), 3)


class StreakTest(unittest.TestCase):
    """T5c: the trust streak (D-7) counts approvals as is: one that carried a note was not, so it ends the count."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": str(Path(tmp.name) / "runs.db")})
        env.start()
        self.addCleanup(env.stop)

    def answer(self, result: str, note: str = "") -> None:
        run = runlog.start("p", "", "feature", subject=f"{result}-{note}")
        row = runlog.begin(run.id, "approve")
        runlog.end(run.id, result, who="desk", person=True)
        if note:  # kept with the answer, as flow.answer keeps a person's words: its record (runlog.add_ending)
            runlog.output_begin(run.id, row.seq, "approve", row.attempt, "")
            runlog.add_ending(run.id, row.seq, endingsources.HumanSource().ending(
                endingsources.HumanFact("Approve", result, 5, note)))
        runlog.finish(run.id, "stopped")

    def test_an_approval_with_a_note_ends_the_streak_and_one_without_counts(self) -> None:
        self.answer("approved")
        self.answer("approved", "keep the old name in the docs")
        self.assertEqual(runlog.streak("p", "feature", "approve"), 0)  # the newest was not as is
        self.answer("approved")
        self.answer("approved")
        self.assertEqual(runlog.streak("p", "feature", "approve"), 2)  # back to the one with a note

    def test_a_long_streak_is_counted_whole(self) -> None:
        for _ in range(600):  # a step trusted only after hundreds of answers as is still counts every one
            self.answer("approved")
        self.assertEqual(runlog.streak("p", "feature", "approve"), 600)
        self.answer("changes", "rename it")
        self.assertEqual(runlog.streak("p", "feature", "approve"), 0)


class PauseMarkTest(ReasonsTest):
    """The pause mark (design test 43): the run log's projection of Temporal's Activity pause, written once, keyed by
    the step it pauses, and an unreadable mark told apart from none."""

    def open_run(self, step: str = "build") -> runlog.Run:
        run = runlog.start("p", "", "feature", parallel=True)
        runlog.begin(run.id, step)
        return run

    def test_pause_writes_pausing_once_and_a_second_ask_changes_nothing(self) -> None:
        run = self.open_run()
        self.assertTrue(runlog.pause(run.id, "build", "act-1", "pat", "lunch"))
        first = runlog.paused(runlog.get(run.id))
        self.assertEqual((first.step, first.activity, first.state, first.who, first.why, first.unread),
                         ("build", "act-1", "pausing", "pat", "lunch", ""))
        self.assertFalse(runlog.pause(run.id, "build", "act-1", "sam"))  # a mark stands: not written again
        self.assertEqual(runlog.paused(runlog.get(run.id)), first)

    def test_pause_stopped_turns_it_paused_and_one_made_in_temporal_s_ui_gets_its_first_mark(self) -> None:
        run = self.open_run()
        runlog.pause(run.id, "build", "act-1", "pat", "lunch")
        runlog.pause_stopped(run.id, "build", "act-1")
        mark = runlog.paused(runlog.get(run.id))
        self.assertEqual((mark.state, mark.who, mark.why), ("paused", "pat", "lunch"))  # who asked is kept
        other = self.open_run()
        runlog.pause_stopped(other.id, "build", "act-2")  # no mark stood: paused in Temporal's UI
        mark = runlog.paused(runlog.get(other.id))
        self.assertEqual((mark.step, mark.activity, mark.state, mark.who), ("build", "act-2", "paused", "Temporal's UI"))

    def test_unpause_of_a_step_leaves_another_step_s_mark(self) -> None:
        run = self.open_run()
        runlog.pause(run.id, "build", "act-1", "pat")
        runlog.unpause(run.id, "design")
        self.assertEqual(runlog.paused(runlog.get(run.id)).step, "build")
        runlog.unpause(run.id, "build")
        self.assertIsNone(runlog.paused(runlog.get(run.id)))
        runlog.unpause(run.id)  # nothing stands: left as it is
        self.assertIsNone(runlog.paused(runlog.get(run.id)))

    def test_an_absent_mark_is_told_from_an_unreadable_one(self) -> None:
        run = self.open_run()
        self.assertIsNone(runlog.paused(runlog.get(run.id)))
        runlog._change(run.id, lambda data: {**data, runlog.PAUSE: "{not json"})
        mark = runlog.paused(runlog.get(run.id))
        self.assertIsNotNone(mark)
        self.assertIn("cannot be read", mark.unread)
        self.assertEqual(flow.wait_of(runlog.get(run.id)).kind, "paused")  # told, never hidden
        runlog.unpause(run.id, "build")  # whoever lifts the pause clears an unreadable mark
        self.assertIsNone(runlog.paused(runlog.get(run.id)))

    def test_an_ended_run_takes_no_mark(self) -> None:
        run = self.open_run()
        runlog.end(run.id, "ok")
        runlog.finish(run.id, "ok")
        self.assertFalse(runlog.pause(run.id, "build", "act-1", "pat"))
        self.assertIsNone(runlog.paused(runlog.get(run.id)))


class StartTest(ReasonsTest):
    def test_every_new_run_executes_in_the_engine_but_the_doctors_and_a_session_executor_is_refused(self) -> None:
        self.assertEqual(runlog.start("p", "", "feature").executor, runlog.ENGINE_EXECUTOR)
        with self.assertRaises(runlog.RunLogError):
            runlog.start("p", "", "feature", subject="2", executor=runlog.SESSION_EXECUTOR)
        self.assertEqual(len(runlog.find("p")), 1)  # refused: nothing inserted
        doctor = runlog.start("p", "", "doctor", executor=runlog.DOCTOR_EXECUTOR)  # driven in its own process
        self.assertEqual(doctor.executor, runlog.DOCTOR_EXECUTOR)


class WaitTimesTest(ReasonsTest):
    """How long people take to answer, from the run log's own times: what a reminder's gap is derived from (`gap`),
    and whether reminders help (`wait_report`)."""

    def setUp(self) -> None:
        super().setUp()
        self.now = dt.datetime.now(dt.timezone.utc)
        hour = 3600
        write_run([
            {"id": "a", "process": "ship", "started": 10 * hour, "ended": 9 * hour, "result": "ok",
             "steps": [{"step": "approve", "begun": 10 * hour, "ended": 10 * hour - 600, "result": "approved",
                        "person": True}]},
            {"id": "b", "process": "ship", "started": 8 * hour, "ended": 7 * hour, "result": "ok",
             "steps": [{"step": "approve", "begun": 8 * hour, "ended": 8 * hour - 1200, "result": "approved",
                        "person": True},
                       {"step": "build", "begun": 8 * hour - 1200, "ended": 7 * hour, "result": "ok"},
                       {"step": "auto", "begun": 7 * hour, "ended": 7 * hour, "result": "approved", "auto": True}]},
            {"id": "other", "process": "notes", "started": 6 * hour, "ended": 5 * hour, "result": "ok",
             "steps": [{"step": "draft", "begun": 6 * hour, "ended": 5 * hour, "result": "ok"}]},
        ], self.now)
        runlog.hook("b", 2, runlog.WAITED, "a person's answer to its question", "person", 0, 300)

    def test_waits_by_step_are_every_answered_wait_for_a_person(self) -> None:
        self.assertEqual({k: sorted(v) for k, v in runlog.waits("p", by_step=True).items()},
                         {("ship", "approve"): [600.0, 1200.0], ("ship", "build"): [300.0]})  # no auto, no agent work
        self.assertEqual(runlog.waits("p"), {("b", 2): 300.0})  # the agent question's wait, by step attempt

    def test_the_gap_is_the_step_s_longest_then_the_flow_s_then_the_project_s_and_none_without_history(self) -> None:
        self.assertEqual(runlog.gap("p", "ship", "approve"), 1200.0)
        self.assertEqual(runlog.gap("p", "ship", "verify"), 1200.0)  # the flow's other steps
        self.assertEqual(runlog.gap("p", "notes", "draft"), 1200.0)  # the project's
        self.assertIsNone(runlog.gap("q", "ship", "approve"))  # no answered wait anywhere: no number made up

    def test_reminders_count_with_the_step_and_the_report_says_whether_they_helped(self) -> None:
        self.assertEqual(runlog.wait_report("p")["says"], "no reminders yet")
        self.assertEqual(runlog.reminders("a", 1), 0)
        at = (self.now - dt.timedelta(seconds=10 * 3600 - 300)).isoformat()  # five minutes before its answer
        runlog.hook("a", 1, runlog.REMINDED, "approve", "reminder", 0, 600, at=at)
        self.assertEqual(runlog.reminders("a", 1), 1)
        report = runlog.wait_report("p")
        row = next(r for r in report["rows"] if (r["flow"], r["step"]) == ("ship", "approve"))
        self.assertEqual((row["waits"], row["median"], row["longest"], row["reminders"], row["helped"],
                          row["not_helped"], report["says"]), (2, 900.0, 1200.0, 1, 1, 0, ""))

    def test_remind_keeps_each_reminder_and_counts_them(self) -> None:
        write_run([{"id": "open", "process": "ship", "started": 60, "steps": [{"step": "approve", "begun": 60}]}],
                  self.now)
        self.assertEqual(runlog.remind("open", 1, "approve", 1200.0), 1)
        self.assertEqual(runlog.remind("open", 1, "approve", 1200.0), 2)


class KindTest(unittest.TestCase):
    """How a run is told apart (`runlog.kind`) and counted at a glance (`runlog.outcome`), from its state, its result
    and who waits: no store, runs built here."""

    @staticmethod
    def made(rid: str, result: str | None) -> runlog.Run:
        ended = None if result is None else "2026-12-01T10:00:00+00:00"
        return runlog.Run(rid, "p", "", "feature", "task", rid, "desk", "", "engine", "plan",
                          "2026-12-01T09:00:00+00:00", ended, result)

    def test_a_run_is_told_apart_by_its_state_its_result_and_who_waits(self):
        expect = {"asks": (None, "waiting", "open"), "works": (None, "running", "open"),
                  "ok": ("ok", "finished", "finished"), "approved": ("approved", "finished", "finished"),
                  "failed": ("failed", "failed", "didnt_finish"), "slept": ("interrupted", "failed", "didnt_finish"),
                  "stopped": ("stopped", "stopped", "didnt_finish"), "no": ("rejected", "stopped", "didnt_finish"),
                  "cap": ("budget", "stopped", "didnt_finish"), "late": ("timeout", "stopped", "didnt_finish"),
                  "refused": ("skipped", "didnt_start", "didnt_start"), "odd": ("nonsense", "failed", "didnt_finish")}
        runs = [self.made(rid, result) for rid, (result, _, _) in expect.items()]
        waiting = {"asks"}
        for r in runs:
            _, kind, outcome = expect[r.id]
            self.assertEqual((runlog.kind(r, waiting), runlog.outcome(r)), (kind, outcome), r.id)
            self.assertIn(runlog.kind(r, waiting), runlog.KIND)
            self.assertIn(runlog.outcome(r), runlog.OUTCOMES)
            self.assertEqual(runlog.KIND[runlog.kind(r, waiting)].outcome, runlog.outcome(r))  # derived, not a second
        self.assertEqual(runlog.kind(runs[0]), "running")  # nobody said it waits: it runs
        self.assertEqual(runlog.kind(runs[0], None), runlog.OPEN.key)  # who waits not known: open, neither of the two
        self.assertEqual(runlog.kind(runs[2], None), "finished")  # an ended run needs no one to say who waits
        self.assertEqual(runlog.OPEN.outcome, "open")
        counted = runlog.tally(runs, waiting)
        self.assertEqual(set(counted), set(runlog.KIND))
        self.assertEqual(sum(counted.values()), len(runs))
        self.assertEqual((counted["waiting"], counted["failed"], counted["stopped"], counted["finished"]), (1, 3, 4, 2))
        for k in ("waiting", "failed", "stopped", "finished"):
            self.assertTrue(runlog.KIND[k].quick, k)


if __name__ == "__main__":
    unittest.main()
