"""Process runs: which run of which process ran which step, when, on which model, with what result, and the
deterministic commands around its steps. The one record the engine writes (every run executes there; a closed run of
the old session executor keeps `session` in its history); spend per step joins it with the usage records
(docs/designs/flow-slice.md).

    start(project, root, process, *, target, subject, who, session, billing, event, data, depth) -> Run
    set_root(run_id, root)                      a run's checkout, once known (the engine names its worktree after the run)
    set_subject(run_id, target, subject)        what a run acts on, once it has it (a run that made its task)
    set_workflow(run_id, workflow) / hold(run_id, why)   the engine's workflow running it; what it waits for besides a
                                                step ("spend": its next agent step waits for the spend switch)
    of_workflow(workflow) -> Run | None         the run a workflow runs, by its id (a face reads back what it started)
    await_event(run_id, events, match) / waiting(run)   its open script step waits for an event (held "event")
    begin(run_id, step, model) -> StepRow       a step starts (its attempt counted); one step is open at a time
    end(run_id, result, cause=, ending=) -> StepRow   the open step ends: ok, failed (with its class and its record,
                                                endings.py), or a human step's outcome
    add_ending(run_id, seq, ending)             words kept with a step after it ended (a person's note), as a record
    hook(run_id, seq, phase, name, kind, code, seconds)   a command or script around a step, or a script step's command
    waits(project, by_step=) / gap / late / remind / wait_report   past waits for a person, the gap a wait is late
                                                after, the reminders sent, and whether they helped
    pause / pause_stopped / unpause / paused(run)   the projection of Temporal's pause of the running step
    output_begin / output_end / outputs(run_id)   what each step attempt left (D-31; sfactory/outputs.py finds it)
    finish(run_id, result, says=) -> Run        the run ends: ok, failed, stopped, or a human outcome that ended it;
                                                `says` its own record when no step says why
    lose_trust(project, process, step, reason, run) / trust_lost(...)   D-8: a trusted step asks again, and why
    get(run_id) -> Run | None;  runs(project, process, since) -> list[Run];  recent(limit) -> list[Run]
    kind(run, waiting) / outcome(run) / tally(runs, waiting)   how a run is told apart (KINDS) and counted at a glance
    step_times(project, process, since, before) -> {step: [seconds]}   what each step of a flow took, when it passed
    why(run, seq, when=) -> endings.Told | None why a step or the run ended, as every face tells it: the one reader of
                                                the record; endings_of(run_ids), words_of(run), ending_measure(...) read
                                                it in bulk, a person's words alone, and how complete the records are

Store: SQLite `runs.v<N>.db` (sfactory/stores.py owns its name and version) in the factory's state folder
(`stores.state_dir`; `$FACTORY_RUNS_DB` overrides the file). Not the usage cache, which is rebuilt from transcripts:
runs exist only here.
Only names, times, models, results and exit codes are kept, never a command's output; a step's outputs are kept as
what changed (paths, kinds, line counts), its commit, its kept files' names and hashes, and its result's summary and
links. The kept files themselves live in the output folders beside this file.

A run acts on a subject of a target (sfactory/targets.py): `target` "task" and `subject` "F-12", `target`
"environment" and `subject` "production", or `target` "project" and no subject. `who` started it: the action log's
principal (desk, cli, token:<name>), or `factory` for a schedule or an event no person sent. No migrations: a change to
SCHEMA is a new version of the store in sfactory/stores.py, so its file has a new name (stores.py says why).
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import re
import sqlite3
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import causes, endings, endingsources, engine, stores
from .causes import (BUDGET as BUDGET, CHANGE as CHANGE, CONTRACT as CONTRACT, ENGINE as ENGINE,  # the run log's causes,
                     RESUMED as RESUMED, WORLD as WORLD, resume, resumed)  # read as runlog.WORLD

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, project TEXT, root TEXT, process TEXT, target TEXT,
    subject TEXT, who TEXT, session TEXT, executor TEXT, billing TEXT, started TEXT, ended TEXT, result TEXT,
    event TEXT NOT NULL, data TEXT NOT NULL, depth INTEGER NOT NULL, workflow TEXT NOT NULL, held TEXT NOT NULL,
    trigger TEXT NOT NULL, person INTEGER NOT NULL, says TEXT NOT NULL, execution TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS steps(run TEXT, seq INTEGER, step TEXT, attempt INTEGER, begun TEXT, ended TEXT,
    result TEXT, model TEXT, auto INTEGER NOT NULL, who TEXT NOT NULL, person INTEGER NOT NULL,
    cause TEXT NOT NULL DEFAULT '', basis TEXT NOT NULL DEFAULT '', PRIMARY KEY(run, seq));
CREATE TABLE IF NOT EXISTS hooks(run TEXT, seq INTEGER, phase TEXT, name TEXT, kind TEXT, code INTEGER,
    seconds REAL, ts TEXT);
CREATE TABLE IF NOT EXISTS trust_lost(project TEXT, process TEXT, step TEXT, at TEXT, reason TEXT, run TEXT);
CREATE TABLE IF NOT EXISTS outputs(run TEXT, seq INTEGER, step TEXT, attempt INTEGER, base TEXT, after TEXT DEFAULT '',
    head TEXT DEFAULT '', commit_sha TEXT DEFAULT '', files TEXT DEFAULT '[]', kept TEXT DEFAULT '[]',
    summary TEXT DEFAULT '', links TEXT DEFAULT '[]', note TEXT DEFAULT '', PRIMARY KEY(run, seq));
"""
# `outputs.note` and `runs.says` hold a step's and a run's record of how it ended (endings.py: a JSON object whose first
# key is `ending`, its format's version), written by `end`, `add_ending`, `finish` and `refused` only and read by `why`
# only; a value that is not that object is a row written before the record, read as `ending.legacy`. The columns keep
# their names: a new name is a new store version (stores.py), which would drop every run before it.
# access aids (stores.open_db), made in place with no new version; each for a hot read:
INDEXES = """
CREATE INDEX IF NOT EXISTS runs_project ON runs(project, process, started);  -- a flow's runs (runs, ruler)
CREATE INDEX IF NOT EXISTS runs_subject ON runs(project, target, subject);  -- a subject's open run (busy)
CREATE INDEX IF NOT EXISTS runs_recent ON runs(project, started);  -- a project's latest runs (recent, reasons, waits)
CREATE INDEX IF NOT EXISTS runs_started ON runs(started);  -- the latest runs, runs since (recent, started_since)
CREATE INDEX IF NOT EXISTS runs_open ON runs(started) WHERE ended IS NULL;  -- the open runs (open_runs: wake, places)
CREATE INDEX IF NOT EXISTS runs_execution ON runs(execution);  -- a workflow's run (started_by, a start's retry)
CREATE INDEX IF NOT EXISTS runs_workflow ON runs(workflow);  -- the run a face started (of_workflow)
CREATE INDEX IF NOT EXISTS hooks_run ON hooks(run, seq);  -- a run's hooks (hooks, waits)
CREATE INDEX IF NOT EXISTS runs_handover ON runs(json_extract(data, '$.handover'));  -- a handover's run (find data=)
"""
BILLING = ("plan", "billed")  # plan: the principal's subscription (an equivalent cost); billed: pay per call


class RunLogError(ValueError):
    """A record that doesn't fit the run's state (no such run, a step already open, nothing open to end)."""


def db_path() -> Path:
    return stores.path(stores.state_dir(), "runs")  # FACTORY_RUNS_DB names another file


NUMBERS = "CREATE TABLE last(prefix TEXT PRIMARY KEY, n INTEGER NOT NULL);"  # the run-ids store's one table

def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")


def parse_ts(value: str | None) -> dt.datetime | None:
    return dt.datetime.fromisoformat(value) if value else None


@dataclass
class StepRow:
    seq: int
    step: str
    attempt: int
    begun: str
    ended: str | None = None
    result: str | None = None
    model: str = ""
    auto: bool = False  # a human step that passed on its own (asks never, or trusted)
    who: str = ""  # who answered a human step (desk, cli, token:<name>)
    person: bool = False  # a person answered it: a person's face or token, never a script's or a flow step's
    cause: str = ""  # why a failed step failed: its class (causes.py: world, budget, contract, change), the engine's
    # `engine`, or a word the step's block reports (its `outcomes`, routed by the step's `exits`); every failed row has one
    basis: str = ""  # the version of the work a decision was given for (flow.version); "" when it binds to nothing


PLACE = "place"  # held for a run place (`Slots`, `take`)
EVENT = "event"  # held while its open script step waits for an event (`await_event`): it holds no place meanwhile
HOLDS = {"spend": "waits for the spend switch", PLACE: "waits for a run place",
         EVENT: "waits for an event"}  # what holds a run besides a step, and how a page says it
WAITS = "waits"  # the run data of a run held EVENT: what it waits for (`Wait`, as JSON)


LEFT_OUT = ("root", "says")  # what a run as plain data (Run.as_dict) leaves out: its root and its stored record


@dataclass
class Run:
    """A flow run as the run log keeps it; each field's `says` is what the runs read answers it as (engine/api.py)."""

    id: str = field(metadata={"says": "the run's id"})
    project: str = field(metadata={"says": "the project it runs in, e.g. owner/repo"})
    root: str = field(metadata={"says": "the checkout it runs from"})
    process: str = field(metadata={"says": "the flow it runs"})
    target: str = field(metadata={"says": "what it acts on (sfactory/targets.py): project, task or environment"})
    subject: str = field(metadata={"says": "which one: a task's key, an environment's name (\"\": the project)"})
    who: str = field(metadata={"says": "who started it: desk, cli, token:<name> (the API), factory (a schedule, an "
                                       "event no person sent)"})
    session: str = field(metadata={"says": "the agent session it runs in (\"\": none)"})
    executor: str = field(metadata={"says": "what runs its agent steps"})
    billing: str = field(metadata={"says": "how its spend is billed: plan or billed"})
    started: str = field(metadata={"says": "when it started, ISO 8601"})
    ended: str | None = field(default=None, metadata={"says": "when it ended (null: it is open)"})
    result: str | None = field(default=None, metadata={"says": "how it ended (null: it is open)"})
    event: str = field(default="", metadata={"says": "the event that started it (\"\": none)"})
    data: dict[str, str] = field(default_factory=dict, metadata={"says": "what it was given, by name"})
    depth: int = field(default=0, metadata={"says": "how deep it sits among the runs that started it (0: none did)"})
    workflow: str = field(default="", metadata={"says": "the engine's workflow running it (\"\" for a session's run)"})
    held: str = field(default="", metadata={"says": "what it waits for besides a step (a HOLDS key); \"\" when "
                                                   "nothing"})
    trigger: str = field(default="manual", metadata={"says": "what started it: manual, schedule, event"})
    person: bool = field(default=False, metadata={"says": "a person started it (the Desk, the CLI, a person's API "
                                                         "token), not a script or a trigger"})
    # endings.encode; read by `why` alone
    says: str = field(default="", metadata={"says": "its own record of why it ended when no step says (the run "
                                                   "read's `why` tells it)"})
    execution: str = field(default="", metadata={"says": "the engine's workflow execution that started it (Temporal's "
                                                        "run id): a retry finds it"})
    steps: list[StepRow] = field(default_factory=list, metadata={
        "says": "each step attempt: seq, step, attempt, begun, ended, result, model, auto, who, person, cause, basis"})

    @property
    def about(self) -> str:
        """What it acts on, in words: "task F-12", "environment production"; "" for the project."""
        return f"{self.target} {self.subject}" if self.subject else ""

    def on(self, target: str) -> str:
        """Its subject when it acts on `target` ("" otherwise): `run.on("task")` is the task it works on."""
        return self.subject if self.target == target else ""

    @property
    def open_step(self) -> StepRow | None:
        return self.steps[-1] if self.steps and self.steps[-1].ended is None else None

    def attempts(self, step: str) -> int:
        return sum(s.step == step for s in self.steps)

    def failures(self, step: str) -> int:
        """How many times the step's own work failed (the class `change`; "" in a row written before every failure had a
        class): the world's, the engine's, or a word its block reports is not one."""
        return sum(s.step == step and s.result == "failed" and s.cause in (CHANGE, "") for s in self.steps)

    def interruptions(self, step: str) -> int:
        """How many times the machine's sleep cut the step short since a person last let it go on: no verdict on the
        work, so not a failure."""
        count = 0
        for s in reversed(self.steps):  # back to the last time a person let the step go on
            if s.step == step and resumed(s.cause):
                break
            count += s.step == step and s.result == "interrupted"
        return count

    def caused(self, step: str, cause: str) -> int:
        """How many times the step failed with this cause (the world's, or a word its block reports)."""
        return sum(s.step == step and s.result == "failed" and s.cause == cause for s in self.steps)

    def routed(self, step: str, word: str) -> int:
        """How many times the step passed reporting this word."""
        return sum(s.step == step and s.result == "ok" and s.cause == word for s in self.steps)

    def as_dict(self) -> dict:
        """The run as plain data, without its root and its stored record (`why` tells that): LEFT_OUT."""
        return {k: getattr(self, k) for k in RUN_FIELDS if k not in LEFT_OUT} | {
            "steps": [s.__dict__ for s in self.steps]}


@dataclass(frozen=True)
class Kind:
    """A kind of run, the one way every face tells runs apart: its key (an address's and the API's), its words, the
    outcome it counts in at a glance (OUTCOMES), and whether a person comes to see it first (`quick`: the Runs list
    offers it in one tap)."""
    key: str
    word: str
    outcome: str
    quick: bool = False


OUTCOMES = ("finished", "didnt_finish", "didnt_start", "open")  # how a page counts runs at a glance (`outcome`)
KINDS = (Kind("waiting", "Waiting for a person", "open", True), Kind("failed", "Failed", "didnt_finish", True),
         Kind("stopped", "Stopped", "didnt_finish", True), Kind("running", "Running", "open"),
         Kind("didnt_start", "Didn’t start", "didnt_start"),
         Kind("finished", "Finished", "finished", True))  # in the order a reader looks
KIND = {k.key: k for k in KINDS}
OPEN = Kind("open", "Open", "open")  # an open run while who waits is not known (`kind`'s waiting None): it may be
# either of KINDS' open ones, so it is neither; a page that could not read who waits says this, never "running"
ENDED_KINDS = {"ok": "finished", "approved": "finished", "skipped": "didnt_start",  # skipped: refused at its start
               "failed": "failed", "interrupted": "failed",  # its work or its machine broke
               "stopped": "stopped", "rejected": "stopped", "budget": "stopped", "timeout": "stopped",
               "changes": "stopped", "revise": "stopped"}  # a person, a limit or no answer ended it
# an ended run's result → its kind (a KINDS key); a result not named here failed


def kind(run: Run, waiting: Collection[str] | None = frozenset()) -> str:
    """How a run is told apart (a KINDS key): open, it waits for a person (its id in `waiting`, the runs the inbox's
    reader finds waiting, ops.waits) or it runs, and OPEN's key when who waits is not known (`waiting` None); ended,
    by its result (ENDED_KINDS)."""
    if not run.ended:
        return OPEN.key if waiting is None else "waiting" if run.id in waiting else "running"
    return ENDED_KINDS.get(run.result or "", "failed")


def outcome(run: Run) -> str:
    """How a run counts at a glance (an OUTCOMES key), its kind's: whether it waits does not change that it is open."""
    return KIND[kind(run)].outcome


def tally(runs: Iterable[Run], waiting: Collection[str] = frozenset()) -> dict[str, int]:
    """How many runs of each kind, every KINDS key present."""
    out = dict.fromkeys(KIND, 0)
    for r in runs:
        out[kind(r, waiting)] += 1
    return out


SLOT = "slot"  # the run data of a run that takes a slot, recorded at its start: counting needs no flow of any project
TAKES = "yes"  # SLOT's value: the run takes a place before a step that needs the code
AWAY = "away"  # SLOT's value while the run waits for an event (`await_event`): it holds no place


@dataclass(frozen=True)
class Slots:
    """How many runs may work at once: the run places. A run recorded with `SLOT` holds one while it works, until it
    ends, except while it waits for a person (`waiting`: those runs' ids), for a place itself (held `PLACE`), or for an
    event (`await_event`): the same state rule as the machine's hold (engine/awake.py). A step that merely needs no
    code keeps it. It is recorded waiting for one (`start`), and again when it goes on after a person's answer or an
    event to a step that needs the code (`wait_for_place`) or is resumed (`reopen`): before its first step that works
    it takes one (`take`), or waits its turn."""
    project: int | None  # the project's own ([dispatch] max_parallel); None: only the machine's bounds it
    machine: int
    waiting: frozenset[str] = frozenset()

    @property
    def limit(self) -> int:
        """How many of the project's runs may work at once: its own count, never more than the machine's."""
        return self.machine if self.project is None else min(self.project, self.machine)

    def holds(self, run: Run) -> bool:
        return (bool(run.data.get(SLOT)) and run.data.get(SLOT) != AWAY and not run.ended
                and run.id not in self.waiting and run.held != PLACE)

    def holders(self, runs: Iterable[Run], project: str = "") -> list[Run]:
        return [r for r in runs if self.holds(r) and (not project or r.project == project)]

    def used(self, runs: Iterable[Run], project: str = "") -> int:
        return len(self.holders(runs, project))

    def queue(self, runs: Iterable[Run], project: str = "") -> list[Run]:
        """The runs waiting for a place, in their turn: a resume (a run that has worked) before a new start, then
        the oldest first."""
        return sorted((r for r in runs if r.data.get(SLOT) and not r.ended and r.held == PLACE
                       and r.id not in self.waiting and (not project or r.project == project)), key=turn)

    def free(self, runs: list[Run], project: str) -> int:
        """The places no run holds and none waits for: what a new start would get at once."""
        return max(0, min(self.limit - self.used(runs, project) - len(self.queue(runs, project)),
                          self.machine - self.used(runs) - len(self.queue(runs))))


def turn(run: Run) -> tuple[bool, str, str]:
    """A run's place in the queue for run places: a resume goes before a new start, then by when it started."""
    return (not run.steps, run.started, run.id)


def wait_for_place(run_id: str) -> None:
    """A run that takes a place goes on after a person's answer, or from a step that needs no code to one that does:
    it waits for one again until it takes it (`take`)."""
    run = _need(run_id)
    if run.data.get(SLOT) and not run.ended and (run.held != PLACE or run.data[SLOT] == AWAY):
        _set(run_id, held=PLACE, data=json.dumps({**run.data, SLOT: TAKES}))


@dataclass(frozen=True)
class Wait:
    """What a run's open script step waits for: one of `events` whose data holds `match` (the step's command says
    which, its block which events it may wait on). No time ends it: the event does, or a person stops the run."""
    events: tuple[str, ...]
    match: dict[str, str]
    says: str = ""  # the step's own words on what it waits for
    since: str = ""  # when the wait began (ISO, UTC)
    about: str = ""  # what it is about, when its forge can stream that one's events (a pull request's url): the
    # engine listens to it while a run waits on it (engine/prlisten.py); never part of the match

    def wakes(self, event: str, data: dict[str, str]) -> bool:
        """Whether the event is one this wait is for: its name is one of `events` and its data holds `match`."""
        return event in self.events and all(data.get(k) == v for k, v in self.match.items())

    @property
    def words(self) -> str:
        """How a page and the status line say it: "waits for lane.landed or lane.out on pr 12, since 2026-12-24T21:00"."""
        on = ", ".join(f"{k} {v}" for k, v in sorted(self.match.items()))
        return f"waits for {' or '.join(self.events)}" + (f" on {on}" if on else "") + f", since {self.since[:16]}"


def waiting(run: Run) -> Wait | None:
    """The event the run waits for, while it is open and held EVENT; None otherwise."""
    return None if run.ended else event_wait(run.held, run.data)


def event_wait(held: str, data: dict[str, str]) -> Wait | None:
    """The event wait a run's hold and data record (a page that has the run as a dict reads it too); None when not held
    EVENT. Whether a run waits at all, on anything, is `flow.wait_of`'s to say."""
    if held != EVENT:
        return None
    try:
        raw = json.loads(data.get(WAITS, ""))
        return Wait(tuple(raw["events"]), dict(raw["match"]), str(raw.get("says", "")), str(raw.get("since", "")),
                    str(raw.get("about", "")))
    except (ValueError, KeyError, TypeError):
        return None


def holds_words(held: str, data: dict[str, str] | None = None) -> str:
    """What holds an open run, in words: a wait for an event names it and since when ("waits for lane.landed or
    lane.out on pr 12, since …"); another hold says HOLDS' words."""
    wait = event_wait(held, data or {})
    return wait.words if wait else HOLDS.get(held, held)


def listened(project: str) -> set[str]:
    """What the project's open runs wait on that can be listened to (each wait's `about`): the engine holds one
    stream for each while any run waits on it, and none once none does."""
    return {w.about for r in open_runs() if r.project == project and (w := waiting(r)) and w.about}


def await_event(run_id: str, events: Iterable[str], match: dict[str, str], says: str = "", about: str = "") -> bool:
    """The run's open step waits for one of `events` whose data holds `match`: the run is held EVENT and gives its run
    place back until a step that needs the code takes one again. The same wait again keeps when
    it began. Whether it gave a place back. Safe to run twice: the second finds the same wait and changes nothing."""
    run = _need(run_id)
    if run.ended or run.open_step is None:
        raise RunLogError(f"run `{run_id}` has no open step to wait")
    was = waiting(run)
    events = tuple(events)
    since = was.since if was and (was.events, was.match) == (events, match) else now()
    data = {**run.data, WAITS: json.dumps({"events": list(events), "match": match, "says": says, "since": since,
                                           **({"about": about} if about else {})})}
    gave = bool(run.data.get(SLOT)) and run.data[SLOT] != AWAY and run.held != PLACE
    if gave:
        data[SLOT] = AWAY
    _set(run_id, held=EVENT, data=json.dumps(data))
    return gave


@dataclass(frozen=True)
class Place:
    """What `take` found: whether the run may work now, else who holds the places and how many wait before it."""
    go: bool
    holders: tuple[Run, ...] = ()
    ahead: int = 0
    limit: str = ""  # the limit that holds it back: "project" or "machine"

    @property
    def says(self) -> str:
        if self.go:
            return ""
        whose = "this project's" if self.limit == "project" else "this machine's"
        held = "; ".join(f"{r.process} on {r.target} {r.subject}".strip() + f" ({r.id})" for r in self.holders)
        before = f"; {self.ahead} waiting before it" if self.ahead else ""
        return f"{HOLDS[PLACE]}: {whose} {len(self.holders)} held by {held}{before}"


def take(run_id: str, slots: Slots) -> Place:
    """The one check every start and every resume passes before it works: the run takes a run place, or waits its
    turn for one, held `PLACE` (a resume before a new start, `turn`). Counted and written in one transaction, so two
    engine processes never take one free place twice. A run that waits for no place (no `SLOT`, or it holds one)
    goes at once, so it is safe to run twice."""
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")  # the count and the mark hold the write lock together
        runs = _open(con)
        run = next((r for r in runs if r.id == run_id), None)
        if run is None or run.held != PLACE:  # it holds its place, or takes none
            con.execute("ROLLBACK")
            return Place(go=True)
        others = [r for r in runs if r.id != run_id]
        ahead = [r for r in slots.queue(others) if turn(r) < turn(run)]
        mine = slots.holders(others, run.project)
        if slots.project is not None and len(mine) + sum(r.project == run.project for r in ahead) >= slots.project:
            place = Place(False, tuple(mine), sum(r.project == run.project for r in ahead), "project")
        elif slots.used(others) + len(ahead) >= slots.machine:
            place = Place(False, tuple(slots.holders(others)), len(ahead), "machine")
        else:
            place = Place(go=True)
        want = "" if place.go else PLACE
        if run.held != want:
            con.execute("UPDATE runs SET held=? WHERE id=?", (want, run_id))
        con.execute("COMMIT")
        return place
    finally:
        con.close()


def connect() -> sqlite3.Connection:
    return store(db_path(), SCHEMA, INDEXES)


def beside(name: str) -> Path:
    """The file of the store `name` in the run log's state folder (sfactory/stores.py)."""
    return stores.path(stores.state_dir(), name)


def store(path: Path, schema: str, indexes: str = "") -> sqlite3.Connection:
    """The run log, or a store beside it (the run-ids, the trigger-reads, the line's ended stops): a write waits this
    long for the one before it."""
    return stores.open_db(path, schema, indexes=indexes)


RUN_FIELDS = ("id", "project", "root", "process", "target", "subject", "who", "session", "executor", "billing",
              "started", "ended", "result", "event", "data", "depth", "workflow", "held", "trigger", "person", "says", "execution")
TRIGGERS = ("manual", "schedule", "event")
RUN_COLUMNS = ", ".join(RUN_FIELDS)


STEP_COLUMNS = "run, seq, step, attempt, begun, ended, result, model, auto, who, person, cause, basis"


def _step(r: tuple) -> StepRow:
    return StepRow(*r[1:8], auto=bool(r[8]), who=r[9], person=bool(r[10]), cause=r[11], basis=r[12])


def _loads(con: sqlite3.Connection, rows: Iterable[tuple]) -> list[Run]:
    """Runs from their rows, each with its steps: the steps of all of them read together (by the steps' key), as
    many runs at a time as SQLite takes values in one statement, so a list costs a query per batch, not per run."""
    runs = []
    for row in rows:
        got = dict(zip(RUN_FIELDS, row))
        runs.append(Run(**{**got, "data": json.loads(got["data"]), "person": bool(got["person"])}))
    batch = max(con.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER), 1)
    by = {r.id: r for r in runs}
    ids = list(by)
    for start in range(0, len(ids), batch):
        part = ids[start:start + batch]
        for r in con.execute(f"SELECT {STEP_COLUMNS} FROM steps WHERE run IN ({', '.join('?' * len(part))}) "
                             "ORDER BY run, seq", part):
            by[r[0]].steps.append(_step(r))
    return runs


def _load(con: sqlite3.Connection, row: tuple) -> Run:
    return _loads(con, [row])[0]


FIND_BY = ("process", "target", "subject", "executor", "execution")  # columns `find` matches, each indexed
# (a workflow's run is Temporal's to say: the flow workflow's `status` query names it)
FIND_DATA = ("handover",)  # keys of a run's data `find` matches (runs_handover)


def _where(project: str, since: dt.datetime | str | None, open_only: bool, data: dict[str, str] | None,
           match: Mapping[str, str | Sequence[str]]) -> tuple[str, list[Any]]:
    """The WHERE clause of `find` and `each`, and its values: a column matched against a list is any of them, sent as
    one value (json_each), so a list of any length is one statement."""
    if bad := set(match) - set(FIND_BY) | set(data or {}) - set(FIND_DATA):
        raise RunLogError(f"find matches {FIND_BY} and data {FIND_DATA}, not {sorted(bad)}")
    where, args = [], []
    if project:
        where.append("project=?")
        args.append(project)
    for column, value in match.items():
        if isinstance(value, str):
            where.append(f"{column}=?")
            args.append(value)
        else:
            where.append(f"{column} IN (SELECT value FROM json_each(?))")
            args.append(json.dumps(list(value)))
    for key, value in (data or {}).items():
        where.append(f"json_extract(data, '$.{key}')=?")
        args.append(value)
    if since:
        where.append("started >= ?")
        when = dt.datetime.fromisoformat(since) if isinstance(since, str) else since  # compared as stored: UTC, µs
        args.append(when.astimezone(dt.timezone.utc).isoformat(timespec="microseconds"))
    if open_only:
        where.append("ended IS NULL")
    return (" WHERE " + " AND ".join(where) if where else ""), args


def find(project: str = "", *, since: dt.datetime | str | None = None, open_only: bool = False,
         newest_first: bool = False, limit: int = 0, data: dict[str, str] | None = None,
         **match: str | Sequence[str]) -> list[Run]:
    """The runs that match, through the run log's indexes, each with its steps (one read per batch): of `project`
    ("" every project), started at `since` or later, only those not ended, the columns in `match` (FIND_BY) equal
    (or any of a list) and the data keys in `data` (FIND_DATA) equal; oldest first, or newest first; at most `limit` (0 all). The one way a
    caller looks for runs, so what it reads grows with what it asks for, never with the log's history."""
    where, args = _where(project, since, open_only, data, match)
    sql = (f"SELECT {RUN_COLUMNS} FROM runs{where} ORDER BY started{' DESC' if newest_first else ''}"
           + (" LIMIT ?" if limit else ""))
    con = connect()
    try:
        return _loads(con, con.execute(sql, [*args, *([limit] if limit else [])]).fetchall())
    finally:
        con.close()


def each(project: str = "", *, since: dt.datetime | str | None = None, data: dict[str, str] | None = None,
         **match: str) -> Iterator[Run]:
    """The runs `find` matches, newest first, read as the caller walks them: a run (and its steps) is read only when
    it is reached, so a caller that stops at the first that differs reads what it looked at, however long the log."""
    where, args = _where(project, since, False, data, match)
    con = connect()
    try:
        rows = con.execute(f"SELECT {RUN_COLUMNS} FROM runs{where} ORDER BY started DESC", args)
        for row in rows:
            yield _load(con, row)
    finally:
        con.close()


def latest_subjects(project: str, processes: Sequence[str], target: str, before: dt.datetime | str,
                    count: int) -> list[tuple[str, str]]:
    """The last `count` subjects on `target` that runs of these processes started on before `before`, by when the
    first of them started: (subject, that start), oldest first, the later name last on the same start. A refused
    start (skipped) and a run on no subject are not counted. Read newest first through the indexes (runs_recent for
    the order, runs_subject to tell a subject's first run), stopping at the `count`-th: the work grows with the
    runs since the window began, never with the log's history."""
    if not processes or count <= 0:
        return []
    when = dt.datetime.fromisoformat(before) if isinstance(before, str) else before
    marks = ", ".join("?" * len(processes))
    sql = (f"SELECT DISTINCT subject, started FROM runs r WHERE project=? AND target=? AND subject != '' "
           f"AND process IN ({marks}) AND result IS NOT 'skipped' AND started < ? AND NOT EXISTS ("
           f"SELECT 1 FROM runs e WHERE e.project=r.project AND e.target=r.target AND e.subject=r.subject "
           f"AND e.process IN ({marks}) AND e.result IS NOT 'skipped' AND e.started < r.started) "
           "ORDER BY started DESC, subject DESC LIMIT ?")
    con = connect()
    try:
        rows = con.execute(sql, [project, target, *processes,
                                 when.astimezone(dt.timezone.utc).isoformat(timespec="microseconds"),
                                 *processes, count]).fetchall()
    finally:
        con.close()
    return [(subject, started) for subject, started in reversed(rows)]


def get(run_id: str) -> Run | None:
    con = connect()
    try:
        row = con.execute(f"SELECT {RUN_COLUMNS} FROM runs WHERE id=?", (run_id,)).fetchone()
        return _load(con, row) if row else None
    finally:
        con.close()


def _need(run_id: str) -> Run:
    run = get(run_id)
    if run is None:
        raise RunLogError(f"no run `{run_id}`")
    return run


class Busy(RunLogError):
    """A run on the same subject is still open: the one-at-a-time rule (`busy`) refused this one."""

    def __init__(self, open_run: Run) -> None:
        on = f" on {open_run.target} {open_run.subject}" if open_run.subject else ""
        super().__init__(f"{open_run.process} is still running{on} ({open_run.id}): it finishes first")
        self.run = open_run

    @property
    def stop_command(self) -> str:
        """How to end the run that keeps this one back: every run is stopped in the engine."""
        return f"factory engine flow stop {self.run.id}"


def _exclusive(target: str) -> bool:
    from . import targets

    return targets.BY_KEY[target].exclusive if target in targets.BY_KEY else False


def _busy(con: sqlite3.Connection, project: str, process: str, target: str, subject: str) -> Run | None:
    exclusive = _exclusive(target)
    rows = con.execute(f"SELECT {RUN_COLUMNS} FROM runs WHERE ended IS NULL AND project=? AND target=? AND subject=? "
                       "AND trigger != 'event' ORDER BY started", (project, target, subject)).fetchall()
    return next((r for r in (_load(con, row) for row in rows) if exclusive or r.process == process), None)


def busy(project: str, process: str, target: str, subject: str, trigger: str = "manual",
         parallel: bool = False) -> Run | None:
    """The open run that keeps this one from starting, or None: the one owner of the one-at-a-time rule. A run
    started by an event is never kept back and never keeps one back (two merged PRs are two runs); any other waits
    for an open one on its subject: any flow's on an exclusive target (a task), else its own flow's (an environment,
    the project: an open incident flow never blocks another flow). Nor is a `parallel` flow's run kept back by
    another run of it (several drafts may wait for a person at once); an exclusive target still takes one at a time."""
    if trigger == "event" or (parallel and not _exclusive(target)):
        return None
    con = connect()
    try:
        return _busy(con, project, process, target or "project", subject)
    finally:
        con.close()


ENGINE_EXECUTOR = "engine"  # where every run executes; a closed run of the old session executor keeps "session"
SESSION_EXECUTOR = "session"  # the old session executor: a run of it open at the change is taken over by the engine
DOCTOR_EXECUTOR = "doctor"  # `factory doctor`'s scratch run, driven in its own process: no workflow holds it, and the
# engine's readers leave it alone
EXECUTORS = (ENGINE_EXECUTOR, DOCTOR_EXECUTOR)  # what a new run may record


def start(project: str, root: str, process: str, *, target: str = "project", subject: str = "", who: str = "",
          session: str = "", billing: str = "plan", event: str = "",
          data: dict[str, str] | None = None, depth: int = 0, workflow: str = "", trigger: str = "manual",
          person: bool = False, execution: str = "", parallel: bool = False, executor: str = ENGINE_EXECUTOR) -> Run:
    """A new run, in one transaction with the one-at-a-time rule (`busy`): Busy when an open run keeps it back. Every
    run executes in the engine, but `factory doctor`'s, which says so (DOCTOR_EXECUTOR). A start names its workflow `execution`: started again by a retry of the same execution
    (an attempt that died after it recorded the run), it gets that run back, never Busy on itself. A run that takes a
    run place takes it later, before its first step that works (`take`)."""
    if billing not in BILLING:
        raise RunLogError(f"billing is one of {', '.join(BILLING)}")
    if trigger not in TRIGGERS:
        raise RunLogError(f"trigger is one of {', '.join(TRIGGERS)}")
    if executor not in EXECUTORS:
        raise RunLogError(f"executor is one of {', '.join(EXECUTORS)}")
    run = _new(project, root, process, target=target, subject=subject, who=who, session=session,
               executor=executor, billing=billing, event=event, data=data, depth=depth, workflow=workflow,
               trigger=trigger, person=person, execution=execution)
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")  # the check and the insert hold the write lock together
        if execution and (row := con.execute(f"SELECT {RUN_COLUMNS} FROM runs WHERE execution=? AND ended IS NULL",
                                             (execution,)).fetchone()):
            con.execute("ROLLBACK")
            return _load(con, row)  # this execution's own run, recorded by an attempt that didn't return
        kept_back = trigger != "event" and not (parallel and not _exclusive(run.target))
        if kept_back and (holder := _busy(con, project, process, run.target, subject)):
            con.execute("ROLLBACK")
            raise Busy(holder)
        _insert(con, _named(con, run))
        con.execute("COMMIT")
    finally:
        con.close()
    return run


def _new(project: str, root: str, process: str, **fields: Any) -> Run:
    fields["target"] = fields.get("target") or "project"
    fields["data"] = dict(fields.get("data") or {})
    held = PLACE if fields["data"].get(SLOT) else ""  # it waits for a run place until it takes one (`take`)
    return Run(id="", project=project, root=root, process=process, started=now(), held=held, **fields)


def _named(con: sqlite3.Connection, run: Run) -> Run:
    """The run with its id, `<flow>-<UTC second>-<machine>-<n>`. The machine is this machine's fleet id, unique in the
    fleet, so no two machines' runs share an id, though their branches meet in one origin (runner.run_place). n, in
    hex, is the next of that flow in that second on this machine: one more than the last the machine's run-ids store
    took, which every run log of the machine numbers from (a version change's old and new file, a second log), and
    than the highest this run log holds (a build from before the run-ids store writes only here). The caller holds
    this run log's write lock (BEGIN IMMEDIATE) from here to the insert, and the run-ids store's is held while it
    numbers, so no two runs of one machine share an id however many start at once, in however many run logs. n holds
    no hyphen, so an id's last part is its n and the rest its flow, second and machine: one id, one machine."""
    prefix = f"{run.process}-{dt.datetime.now(dt.timezone.utc):%Y%m%d-%H%M%S}-{engine.machine_id()}-"
    taken = [row[0][len(prefix):] for row in
             con.execute("SELECT id FROM runs WHERE id >= ? AND id < ?", (prefix, prefix + "\x7f"))]
    here = max((int(s, 16) for s in taken if re.fullmatch(r"[0-9a-f]+", s)), default=-1) + 1
    with contextlib.closing(store(beside("run-ids"), NUMBERS)) as numbers:
        numbers.execute("BEGIN IMMEDIATE")
        last = numbers.execute("SELECT n FROM last WHERE prefix=?", (prefix,)).fetchone()
        n = max(here, last[0] + 1 if last else 0)
        numbers.execute("INSERT OR REPLACE INTO last VALUES(?, ?)", (prefix, n))
        numbers.execute("COMMIT")
    run.id = f"{prefix}{n:04x}"
    return run


def _insert(con: sqlite3.Connection, run: Run) -> None:
    values = {k: getattr(run, k) for k in RUN_FIELDS} | {"data": json.dumps(run.data), "person": int(run.person)}
    con.execute(f"INSERT INTO runs({RUN_COLUMNS}) VALUES({', '.join('?' * len(RUN_FIELDS))})",
                tuple(values[k] for k in RUN_FIELDS))


def refused(project: str, process: str, *, target: str, subject: str, who: str, trigger: str, event: str = "",
            data: dict[str, str] | None = None, says: endings.Ending, executor: str = "engine", depth: int = 0,
            execution: str = "") -> Run:
    """A run a trigger asked for that didn't start, recorded ended `skipped` with its record of why (`says`)."""
    run = _new(project, "", process, target=target, subject=subject, who=who, session="", executor=executor,
               billing="plan", event=event, data=data, depth=depth, trigger=trigger, person=False,
               says=endings.encode(says), execution=execution)
    run.ended, run.result = run.started, "skipped"
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")  # named and inserted under the write lock
        _insert(con, _named(con, run))
        con.execute("COMMIT")
    finally:
        con.close()
    return run


def set_root(run_id: str, root: str) -> None:
    _set(run_id, root=root)


def _set(run_id: str, **values: str) -> None:
    con = connect()
    try:
        con.execute(f"UPDATE runs SET {', '.join(f'{k}=?' for k in values)} WHERE id=?", (*values.values(), run_id))
        con.commit()
    finally:
        con.close()


def to_engine(run_id: str) -> None:
    """A run of the old session executor, open when the engine took every run, is the engine's from now on (flow_resume,
    under the run's lock); a closed one keeps `session` in its history."""
    _set(run_id, executor=ENGINE_EXECUTOR)


def set_subject(run_id: str, target: str, subject: str) -> None:
    """What a run acts on, once it has it (a run that created its task names it then)."""
    _set(run_id, target=target, subject=subject)


def started_by(execution: str) -> Run | None:
    """The run the engine's workflow execution `execution` started (Temporal's run id); None while it has not."""
    con = connect()
    try:
        row = con.execute(f"SELECT {RUN_COLUMNS} FROM runs WHERE execution=?", (execution,)).fetchone()
        return _load(con, row) if row else None
    finally:
        con.close()


def of_workflow(workflow: str) -> Run | None:
    """The run the engine's workflow `workflow` (its id) runs; None while it has not recorded it. By key: it reads
    one run, however long the log."""
    con = connect()
    try:
        row = con.execute(f"SELECT {RUN_COLUMNS} FROM runs WHERE workflow=? ORDER BY started DESC LIMIT 1",
                          (workflow,)).fetchone()
        return _load(con, row) if row else None
    finally:
        con.close()


def set_workflow(run_id: str, workflow: str) -> None:
    """The engine's workflow that runs it (a signal reaches the run through it)."""
    _set(run_id, workflow=workflow)


def hold(run_id: str, why: str) -> None:
    """What the run waits for besides a step (a HOLDS key), or "" once nothing holds it."""
    if why and why not in HOLDS:
        raise RunLogError(f"a run is held by one of {', '.join(HOLDS)}")
    _set(run_id, held=why)


def _change(run_id: str, fn: Callable[[dict[str, str]], dict[str, str] | None], refuse_ended: bool = False) -> bool:
    """Read the run's data and write `fn(data)` in one BEGIN IMMEDIATE transaction, as `take` does, so two writers acting
    at the same moment never lose each other's write. `fn` returning None writes nothing. Whether it wrote; an ended
    run with `refuse_ended` is left as it is."""
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT data, ended FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            con.execute("ROLLBACK")
            raise RunLogError(f"no run `{run_id}`")
        if refuse_ended and row[1] is not None:
            con.execute("ROLLBACK")
            return False
        new = fn(json.loads(row[0] or "{}"))
        if new is None:
            con.execute("ROLLBACK")
            return False
        con.execute("UPDATE runs SET data=? WHERE id=?", (json.dumps(new), run_id))
        con.execute("COMMIT")
        return True
    finally:
        con.close()


# ---- a person's pause of the running step: the projection of Temporal's Activity pause (Temporal owns the pause) ---

PAUSE = "pause"  # run data: the projection of Temporal's pause of the running step; absent when none stands


@dataclass(frozen=True)
class Pause:
    step: str
    activity: str
    state: str  # "pausing" (asked, the step still runs) | "paused" (the step has stopped)
    who: str
    why: str
    at: str
    unread: str = ""  # why the mark could not be read; "" when it could


def paused(run: Run) -> Pause | None:
    """The pause mark on this run: None when there is none; a Pause with `unread` set when one stands but cannot be read."""
    if PAUSE not in run.data:
        return None
    try:
        raw = json.loads(run.data[PAUSE])
        return Pause(str(raw["step"]), str(raw["activity"]), str(raw["state"]), str(raw["who"]),
                     str(raw.get("why", "")), str(raw["at"]))
    except (ValueError, KeyError, TypeError) as e:
        return Pause("", "", "", "", "", "", unread=f"the run's pause mark cannot be read ({e})")


def _mark(step: str, activity: str, state: str, who: str, why: str) -> str:
    return json.dumps({"step": step, "activity": activity, "state": state, "who": who, "why": why, "at": now()})


def pause(run_id: str, step: str, activity: str, who: str, why: str = "") -> bool:
    """A person asks to pause the running step: mark it `pausing`, once; False when a mark already stands for it."""
    def change(data: dict[str, str]) -> dict[str, str] | None:
        return None if PAUSE in data else {**data, PAUSE: _mark(step, activity, "pausing", who, why)}
    return _change(run_id, change, refuse_ended=True)


def pause_stopped(run_id: str, step: str, activity: str) -> None:
    """The step activity stopped for a pause: mark it `paused` (a pause made in Temporal's UI gets its first mark here)."""
    def change(data: dict[str, str]) -> dict[str, str]:
        try:
            old = json.loads(data[PAUSE]) if PAUSE in data else {"who": "Temporal's UI", "why": ""}
        except (ValueError, TypeError):
            old = {"who": "Temporal's UI", "why": ""}  # an unreadable mark: what Temporal holds is written anew
        return {**data, PAUSE: _mark(step, activity, "paused", str(old.get("who", "")), str(old.get("why", "")))}
    _change(run_id, change)


def unpause(run_id: str, step: str = "") -> None:
    """The pause is lifted (of `step`, or whatever stands); a run with no mark is left as it is."""
    def change(data: dict[str, str]) -> dict[str, str] | None:
        if PAUSE not in data:
            return None
        if step:
            try:
                if json.loads(data[PAUSE]).get("step") not in ("", step):
                    return None  # a mark of another step: not this caller's
            except (ValueError, TypeError, AttributeError):
                pass  # an unreadable mark is cleared by whoever lifts the pause
        return {k: v for k, v in data.items() if k != PAUSE}
    _change(run_id, change)


ANSWER = "answer"  # run data: the last answer the engine's `answer` Update recorded ({step, attempt, update_id, ...})


def keep_answer(run_id: str, step: str, attempt: int, update_id: str, outcome: str, who: str) -> dict[str, str]:
    """The answer of the wait `update_id` names is recorded: kept with the run, so a second try of the same Update (a
    worker lost after the write) finds it (`answer_of`) and writes nothing. Called under the run's lock with the answer."""
    kept = {"step": step, "attempt": str(attempt), "update_id": update_id, "outcome": outcome, "who": who, "at": now()}
    _change(run_id, lambda data: {**data, ANSWER: json.dumps(kept)})
    return kept


def answer_of(run: Run, update_id: str, step: str, attempt: int) -> dict[str, str] | None:
    """The answer already recorded for this wait: the one the same Update recorded, else the step attempt's own row
    once a person's answer ended it (a human step answered another way). None while the wait has no answer."""
    with contextlib.suppress(ValueError, TypeError, KeyError):
        kept = json.loads(run.data.get(ANSWER, ""))
        if kept["update_id"] == update_id:
            return {k: str(v) for k, v in kept.items()}
    row = next((s for s in run.steps if s.step == step and s.attempt == attempt and s.ended), None)
    if row is not None and row.result not in (None, "skipped") and (row.who or row.auto):
        return {"step": step, "attempt": str(attempt), "update_id": "", "outcome": row.result or "",
                "who": row.who or "the flow", "at": row.ended or ""}
    return None


def begin(run_id: str, step: str, model: str = "") -> StepRow:
    run = _need(run_id)
    if run.ended:
        raise RunLogError(f"run `{run_id}` has ended ({run.result})")
    if run.open_step:
        raise RunLogError(f"step `{run.open_step.step}` is still open in run `{run_id}`")
    row = StepRow(seq=len(run.steps) + 1, step=step, attempt=run.attempts(step) + 1, begun=now(), model=model)
    con = connect()
    try:
        con.execute("INSERT INTO steps(run, seq, step, attempt, begun, ended, result, model, auto, who, person) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (run_id, row.seq, row.step, row.attempt, row.begun, None, None, row.model, int(row.auto),
                     row.who, int(row.person)))
        con.commit()
    finally:
        con.close()
    return row


def end(run_id: str, result: str, auto: bool = False, who: str = "", person: bool = False, cause: str = "",
        basis: str = "", ending: endings.Ending | None = None) -> StepRow:
    """End the run's open step. A failed one says its class (`cause`) and brings its record (`ending`): a step that
    ended badly always has its record, written in one transaction with the row."""
    if result == "failed" and not cause:
        raise RunLogError("a failed step records its class: world, budget, contract or change (causes.py)")
    if result in ("failed", "interrupted") and ending is None:
        raise RunLogError(f"a step that ended {result} records why: an Ending (endings.py)")
    if ending is not None and ending.cls and cause and causes.class_of(cause) != ending.cls:
        raise RunLogError(f"the step's class `{causes.class_of(cause)}` and its record's `{ending.cls}` differ: "
                          "one fact, set at one place")
    run = _need(run_id)
    row = run.open_step
    if row is None:
        raise RunLogError(f"no step is open in run `{run_id}`")
    row.ended, row.result, row.auto, row.who, row.person = now(), result, auto, who, person
    row.cause, row.basis = cause, basis
    con = connect()
    try:
        con.execute("UPDATE steps SET ended=?, result=?, auto=?, who=?, person=?, cause=?, basis=? WHERE run=? AND seq=?",
                    (row.ended, result, int(auto), who, int(person), cause, basis, run_id, row.seq))
        if ending is not None:
            _write_ending(con, run_id, row, ending)
        con.commit()
    finally:
        con.close()
    if run.held == EVENT:  # the step that waited has ended: nothing holds the run now
        _set(run_id, held="", data=json.dumps({k: v for k, v in run.data.items() if k != WAITS}))
    return row


def _write_ending(con: sqlite3.Connection, run_id: str, row: StepRow, ending: endings.Ending) -> None:
    con.execute("INSERT OR IGNORE INTO outputs(run, seq, step, attempt, base) VALUES(?,?,?,?,?)",
                (run_id, row.seq, row.step, row.attempt, ""))
    con.execute("UPDATE outputs SET note=? WHERE run=? AND seq=?", (endings.encode(ending), run_id, row.seq))


def add_ending(run_id: str, seq: int, ending: endings.Ending) -> None:
    """Words kept with a step after it ended (a person's note at an answer, a handover's line): the record, never a
    string. The step must be on record."""
    row = next((s for s in _need(run_id).steps if s.seq == seq), None)
    if row is None:
        raise RunLogError(f"run `{run_id}` has no step {seq}")
    con = connect()
    try:
        _write_ending(con, run_id, row, ending)
        con.commit()
    finally:
        con.close()


def hook(run_id: str, seq: int, phase: str, name: str, kind: str, code: int, seconds: float, at: str = "") -> None:
    """A row of what a step did around its work; `at`: when it happened, when that is not now (an event's own time)."""
    con = connect()
    try:
        con.execute("INSERT INTO hooks VALUES(?,?,?,?,?,?,?,?)",
                    (run_id, seq, phase, name, kind, code, seconds, at or now()))
        con.commit()
    finally:
        con.close()


WAITED = "waited"  # a hook phase: inside an agent step, a person's answer to its question was waited for (`seconds`)
REMINDED = "reminded"  # a hook phase: the engine reminded a person of the open wait (`seconds`: the gap it waited)
NOT_CHECKS = (WAITED, REMINDED)  # hook phases that record a step's time, not a command it ran


def checks(hooks: list[dict]) -> list[dict]:
    """The hooks that are commands a step ran (its checks), without those that record its time (NOT_CHECKS)."""
    return [h for h in hooks if h["phase"] not in NOT_CHECKS]


def waits(project: str, since: dt.datetime | None = None, *, by_step: bool = False) -> Any:
    """How long each step attempt of a project's runs waited for a person inside it (an agent step blocked on a
    question, or past its budget): (run id, step seq) → seconds, only where it did. One query, as `reasons`.
    `by_step`: every answered wait for a person, a human step's included, by (flow, step) → [seconds] (`_answer_times`):
    what a reminder's gap is derived from (`gap`)."""
    if by_step:
        return _answer_times(project, since)
    con = connect()
    try:
        sql, args = ("SELECT h.run, h.seq, SUM(h.seconds) FROM hooks h JOIN runs r ON r.id = h.run "
                     "WHERE r.project=? AND h.phase=?"), [project, WAITED]
        if since:
            sql += " AND r.started >= ?"
            args.append(since.astimezone(dt.timezone.utc).isoformat(timespec="microseconds"))
        return {(run, seq): float(total or 0) for run, seq, total in con.execute(sql + " GROUP BY h.run, h.seq", args)}
    finally:
        con.close()


def _iso(when: dt.datetime) -> str:
    return when.astimezone(dt.timezone.utc).isoformat(timespec="microseconds")


def _answer_times(project: str, since: dt.datetime | None = None) -> dict[tuple[str, str], list[float]]:
    """How long each answered wait for a person took, by (flow, step): a human step a person answered (from its opening
    to the answer) and an agent step's question (`waits`' rows). The facts a reminder's gap is derived from (`gap`); the
    rows' own times, never the clock. Two queries, whatever the log's length within the window."""
    since_iso = _iso(since) if since else ""
    con = connect()
    try:
        found: dict[tuple[str, str], list[float]] = {}
        for process, step, begun, ended in con.execute(
                "SELECT r.process, s.step, s.begun, s.ended FROM steps s JOIN runs r ON r.id = s.run "
                "WHERE r.project=? AND r.started >= ? AND s.ended IS NOT NULL AND s.person = 1 AND s.auto = 0",
                (project, since_iso)):
            b, x = parse_ts(begun), parse_ts(ended)
            if b is not None and x is not None:
                found.setdefault((process, step), []).append(max(0.0, (x - b).total_seconds()))
        for process, step, total in con.execute(
                "SELECT r.process, s.step, SUM(h.seconds) FROM hooks h JOIN runs r ON r.id = h.run "
                "JOIN steps s ON s.run = h.run AND s.seq = h.seq WHERE r.project=? AND r.started >= ? AND h.phase=? "
                "GROUP BY h.run, h.seq", (project, since_iso, WAITED)):
            found.setdefault((process, step), []).append(float(total or 0))
        return found
    finally:
        con.close()


def gap(project: str, process: str, step: str, since: dt.datetime | None = None,
        times: Mapping[tuple[str, str], list[float]] | None = None) -> float | None:
    """Seconds after which a wait at `step` is late: the longest past answer time of the step itself; with none, of the
    flow's other steps; with none, of the project's. None with no answered wait anywhere in the project: there is no
    history to judge lateness by, and no number is made up."""
    found = times if times is not None else _answer_times(project, since)
    for chosen in ([v for (p, s), v in found.items() if (p, s) == (process, step)],
                   [v for (p, _), v in found.items() if p == process],
                   list(found.values())):
        flat = [x for v in chosen for x in v]
        if flat:
            return max(flat)
    return None


def reminders(run_id: str, seq: int) -> int:
    """How many times the engine reminded a person of the wait at step row `seq`: a new execution goes on counting."""
    return sum(1 for h in hooks(run_id) if h["seq"] == seq and h["phase"] == REMINDED)


def remind(run_id: str, seq: int, step: str, gap_seconds: float) -> int:
    """One reminder of the open wait at row `seq`, kept with the step (every face shows "late: reminded n times").
    Returns how many there are now."""
    hook(run_id, seq, REMINDED, step, "reminder", 0, gap_seconds)
    return reminders(run_id, seq)


def wait_report(project: str, since: dt.datetime | None = None) -> dict[str, Any]:
    """How long runs wait for a person and whether reminders help, by flow and step, from the run log alone: the number
    of answered waits, the median and the longest, the reminders sent, and of the reminded waits whether the answer came
    within one gap after the last reminder (`helped`) or not. "no reminders yet" until a reminded wait has ended."""
    times = _answer_times(project, since)
    since_iso = _iso(since) if since else ""
    con = connect()
    try:
        reminded = con.execute(
            "SELECT r.process, s.step, h.run, h.seq, COUNT(*), MAX(h.ts), MAX(h.seconds), s.ended "
            "FROM hooks h JOIN runs r ON r.id = h.run JOIN steps s ON s.run = h.run AND s.seq = h.seq "
            "WHERE r.project=? AND r.started >= ? AND h.phase=? GROUP BY h.run, h.seq",
            (project, since_iso, REMINDED)).fetchall()
    finally:
        con.close()
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for key, values in times.items():
        ordered = sorted(values)
        mid = len(ordered) // 2
        median = ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2
        rows[key] = {"flow": key[0], "step": key[1], "waits": len(values), "median": median, "longest": ordered[-1],
                     "reminders": 0, "helped": 0, "not_helped": 0}
    ended_reminded = 0
    for process, step, _run, _seq, count, last, gap_seconds, ended in reminded:
        row = rows.setdefault((process, step), {"flow": process, "step": step, "waits": 0, "median": 0.0,
                                                "longest": 0.0, "reminders": 0, "helped": 0, "not_helped": 0})
        row["reminders"] += int(count)
        if ended is None:
            continue
        ended_reminded += 1
        b, x = parse_ts(last), parse_ts(ended)
        within = b is not None and x is not None and (x - b).total_seconds() <= float(gap_seconds or 0)
        row["helped" if within else "not_helped"] += 1
    return {"rows": [rows[k] for k in sorted(rows)], "since": since.isoformat() if since else "",
            "says": "" if ended_reminded else "no reminders yet"}


def hooks(run_id: str) -> list[dict]:
    con = connect()
    try:
        return [dict(zip(("seq", "phase", "name", "kind", "code", "seconds", "ts"), r)) for r in con.execute(
            "SELECT seq, phase, name, kind, code, seconds, ts FROM hooks WHERE run=? ORDER BY ts", (run_id,))]
    finally:
        con.close()


OUTPUT_COLUMNS = ("seq", "step", "attempt", "base", "after", "head", "commit_sha", "files", "kept", "summary", "links")
# (the row's `note` is its record of how the step ended: written by `end` and `add_ending`, read by `why` alone)
_JSON_COLUMNS = {"files", "kept", "links"}


def output_begin(run_id: str, seq: int, step: str, attempt: int, base: str, head: str = "") -> None:
    """A step attempt starts: the working tree it starts from (a snapshot's tree id) and the commit it starts on
    (`head`, until `output_end` records the one it left)."""
    con = connect()
    try:
        con.execute("INSERT OR IGNORE INTO outputs(run, seq, step, attempt, base, head) VALUES(?,?,?,?,?,?)",
                    (run_id, seq, step, attempt, base, head))
        con.commit()
    finally:
        con.close()


def output_end(run_id: str, seq: int, **found: Any) -> None:
    """What the attempt left: after (tree id), head, commit_sha, files, kept, summary, links. How it ended is its record,
    which `end` writes."""
    unknown = set(found) - set(OUTPUT_COLUMNS[4:])
    if unknown:
        raise RunLogError(f"unknown output fields {sorted(unknown)}")
    if not found:
        return
    cols = ", ".join(f"{k}=?" for k in found)
    values = [json.dumps(v) if k in _JSON_COLUMNS else v for k, v in found.items()]
    con = connect()
    try:
        con.execute(f"UPDATE outputs SET {cols} WHERE run=? AND seq=?", (*values, run_id, seq))
        con.commit()
    finally:
        con.close()


def outputs_of(run_ids: Iterable[str]) -> dict[tuple[str, int], dict[str, Any]]:
    """Every step attempt's outputs in these runs: (run id, step seq) → its row, as `outputs` gives it. One query
    for the lot, whatever their number (the ids go in as one JSON value)."""
    con = connect()
    try:
        rows = con.execute(f"SELECT run, {', '.join(OUTPUT_COLUMNS)} FROM outputs WHERE run IN "
                           "(SELECT value FROM json_each(?))", (json.dumps(list(run_ids)),)).fetchall()
    finally:
        con.close()
    return {(row[0], row[1]): {k: json.loads(v or "[]") if k in _JSON_COLUMNS else v
                               for k, v in zip(OUTPUT_COLUMNS, row[1:])} for row in rows}


def outputs(run_id: str) -> list[dict[str, Any]]:
    """Every step attempt's outputs in the run, in order."""
    con = connect()
    try:
        rows = con.execute(f"SELECT {', '.join(OUTPUT_COLUMNS)} FROM outputs WHERE run=? ORDER BY seq",
                           (run_id,)).fetchall()
    finally:
        con.close()
    return [{k: json.loads(v or "[]") if k in _JSON_COLUMNS else v for k, v in zip(OUTPUT_COLUMNS, row)}
            for row in rows]


def finish(run_id: str, result: str, says: endings.Ending | None = None) -> Run:
    """End the run. `says`: its own record of why, when no step of it says (a person stopped it, its cost cap, what it
    kept could not be filed)."""
    run = _need(run_id)
    if run.ended:
        return run
    run.ended, run.result, run.says = now(), result, endings.encode(says) if says is not None else run.says
    con = connect()
    try:
        con.execute("UPDATE runs SET ended=?, result=?, says=? WHERE id=?", (run.ended, result, run.says, run_id))
        con.commit()
    finally:
        con.close()
    return run


# ---- the one reader of how a step or a run ended (endings.py; tests/test_one_reader.py holds it the only one) --------

ENDED_BADLY = ("failed", "interrupted")  # a step's results that keep a record of why


def _read_ending(run: Run, row: StepRow | None, stored: str) -> endings.Ending | None:
    """The one place a stored value becomes an Ending: the record, else a row written before it (its text, as
    recorded, redacted and bounded like any quote, never read for meaning). A step that ended badly with nothing kept
    reads as one too."""
    if not stored and not (row is not None and row.result in ENDED_BADLY):
        return None
    shorten, home = endingsources.quoting(endingsources.home(run.project, run.root))
    names = {"step": row.step, "result": row.result or ""} if row is not None else {"step": run.process,
                                                                                    "result": run.result or ""}
    return endings.decode(stored) or endings.legacy(stored, causes.class_of(row.cause) if row else "", names, shorten,
                                                    home)


def _notes(run_ids: Iterable[str]) -> dict[tuple[str, int], str]:
    ids = list(run_ids)
    if not ids:
        return {}
    con = connect()
    try:
        return {(run, seq): note for run, seq, note in con.execute(
            "SELECT run, seq, note FROM outputs WHERE note != '' AND run IN (SELECT value FROM json_each(?))",
            (json.dumps(ids),)).fetchall()}
    finally:
        con.close()


def endings_of(runs: Iterable[Run]) -> dict[tuple[str, int], endings.Ending]:
    """The ending kept with each step attempt of these runs: (run id, step seq) → its record (a row written before it
    as `ending.legacy`), where one is kept or the step ended badly. One query for the lot."""
    runs = list(runs)
    notes = _notes(r.id for r in runs)
    found: dict[tuple[str, int], endings.Ending] = {}
    for run in runs:
        for row in run.steps:
            if (e := _read_ending(run, row, notes.get((run.id, row.seq), ""))) is not None:
                found[(run.id, row.seq)] = e
    return found


def words_of(run: Run) -> dict[int, str]:
    """A person's own words kept with the run's steps (a note with an answer): step seq → the words, only where a
    person said some. What an agent is told verbatim, and what ends an approval streak."""
    found = endings_of([run])
    bad = {s.seq for s in run.steps if s.result in ENDED_BADLY}
    return {seq: e.said.text for (_, seq), e in found.items() if e.said is not None and (
        e.said.by == "person" or e.kind == endings.LEGACY and seq not in bad)}  # before the record: a person's note


def _failed_step(run: Run) -> StepRow | None:
    """The step the run stopped on: its last, when that ended badly."""
    last = run.steps[-1] if run.steps else None
    return last if last is not None and last.result in ENDED_BADLY else None


def _read_says(run: Run) -> endings.Ending | None:
    return _read_ending(run, None, run.says) if run.says else None


def why(run: Run, seq: int | None = None, *, when: Callable[[str], str],
        known: Mapping[tuple[str, int], endings.Ending] | None = None, own: bool = False) -> endings.Told | None:
    """Why a step (`seq`) or the run ended, told as every face tells it (endings.Told): the sentence, what happened
    next, what a person can do, and the source's own words. None when nothing ended badly and nothing was said. The one
    reader of the stored record: every face, the API and the CLI read through it. Whether the run waits for a person
    is its own to work out (`_waits`), so every face gets the same Told. `when`: how the face says an instant (its
    zone and format, ui/fmt.py `instant`); the store formats none. `known`: the records `endings_of` read already for
    a window of runs, so a page of them reads the store once. `own`: the run's own record only (what no step's row
    tells: a person's stop, its cost cap, what it could not file, the engine's between steps), None when it has none."""
    kept = known if known is not None else endings_of([run])
    row: StepRow | None
    if seq is not None:
        row = next((s for s in run.steps if s.seq == seq), None)
        if row is None:
            return None
        ending = kept.get((run.id, row.seq))
    else:
        row = None if own else _failed_step(run)
        ending = _own_ending(run, kept) if own else _run_ending(run, kept)
    if ending is None:
        return None
    # what came next, and what to do, belong to an ending that went badly (a step's, or the run's own): words kept
    # with a step that went well (a person's note at an approval, a handover's line) are only themselves
    bad = row.result in ENDED_BADLY if row is not None else bool(run.ended and run.result not in ("ok", "approved"))
    nxt = _next(run, row) if bad else None
    cat = endingsources.catalogue(endingsources.home(run.project, run.root))
    return cat.told(ending, nxt, _can_do(run, row, nxt) if nxt is not None else (), when=when)


def _own_ending(run: Run, kept: Mapping[tuple[str, int], endings.Ending]) -> endings.Ending | None:
    """The run's own record, apart from any step's: what it stored (`runs.says`), else the engine's between steps when
    it failed and no step row tells why."""
    if not run.ended:
        return None
    if (own := _read_says(run)) is not None:
        return own
    row = _failed_step(run)
    told_at_step = row is not None and kept.get((run.id, row.seq)) is not None
    if run.result == "failed" and not told_at_step:
        return endingsources.EngineSource().ending(endingsources.EngineFact("", "between_steps"))
    return None


def _run_ending(run: Run, kept: Mapping[tuple[str, int], endings.Ending]) -> endings.Ending | None:
    """Why the run ended: the step it stopped on, with the run's own record beside it (what it could not file); the
    run's own record when no step says (a person stopped it, its cost cap); the engine's between steps when it failed
    with no step at fault, worked out from state, never stored. None for an open run, or one that ended well."""
    if not run.ended:
        return None
    row = _failed_step(run)
    step_end = kept.get((run.id, row.seq)) if row is not None else None
    own = _own_ending(run, kept)
    if step_end is not None and own is not None:  # the run's own words ride beside the step's (what it could not file)
        return endingsources.compose([step_end, own, *own.also])
    return step_end or own


def run_ending(run: Run) -> endings.Ending | None:
    """The record `why` tells for the run as a whole, for code that compares two runs' endings for equality (a failed
    run's cause, flow.run_cause); a face reads `why`."""
    return _run_ending(run, endings_of([run]))


def _waits(run: Run) -> Any:
    """What the open run waits for when it is a person (a decision, an agent's question, a pause), else None: the one
    reader of waits every face uses (flow.wait_of), asked here so no face tells it on its own."""
    from . import flow

    wait = flow.wait_of(run)
    return wait if wait is not None and wait.kind in flow.PERSON_KINDS else None


def _next(run: Run, row: StepRow | None) -> endings.Next:
    """What came after the ending, from the run log alone: a later attempt of the step, the run held or waiting, or
    the run's end."""
    later = next((s for s in run.steps if row is not None and s.seq > row.seq and s.step == row.step), None)
    if later is not None:
        state = ("again_running" if not later.ended else "again_passed" if later.result in ("ok", "approved")
                 else "again_failed")
        return endings.Next(state, at=later.begun)
    if not run.ended:
        if (wait := _waits(run)) is not None:
            if wait.kind == "paused":  # only an unpause moves it: its words are the one reader's (flow.pause_wait)
                return endings.Next("held_paused", what=f"step {wait.step}, {wait.says[:1].lower()}{wait.says[1:]}")
            step = run.open_step
            return endings.Next("held_person", what=f"an answer at {step.step}" if step else "an answer")
        return endings.Next("held_by_system", what=holds_words(run.held, run.data)) if run.held else endings.Next("")
    if row is not None and row is not _failed_step(run) and _failed_step(run) is not None:
        return endings.Next("ended", result=run.result or "")  # an earlier step: the run ended on another
    return endings.Next("resumable") if resumable(run) else endings.Next("ended", result=run.result or "")


def _can_do(run: Run, row: StepRow | None, nxt: endings.Next) -> tuple[endings.Do, ...]:
    """What a person can do about this ending, from the step and what came next (the words are the catalogue's)."""
    if nxt.state == "held_person":
        step = run.open_step
        return (endings.Do("answer", "answer", {"run": run.id, **({"step": step.step} if step else {})}),)
    if nxt.state == "held_paused":
        return (endings.Do("flow-unpause", "flow-unpause", {"run": run.id}),)
    if run.executor != ENGINE_EXECUTOR:  # a closed run of the old session executor: its history only
        return ()
    stopped = _failed_step(run)
    here = row is None or (stopped is not None and row.seq == stopped.seq)
    if nxt.state == "resumable" and here:
        return (endings.Do("flow-resume" if row is not None else "flow-resume.run", "flow-resume", {"run": run.id}),)
    if nxt.state == "ended" and here and run.result not in ("ok", "approved"):
        return (endings.Do("flow-run", "flow-run", {"project": run.project, "process": run.process}),)
    return ()


def ending_measure(project: str, since: dt.datetime | None = None) -> dict[str, Any]:
    """How complete the records of the steps that ended badly are, in a window: how many ended badly, how many had a
    complete record, which fell back (by step and kind), and how many were written before the record. The `ending-
    measure` read and the overview's figure."""
    return {**measure_of(find(project, since=since)), "since": since.isoformat() if since else ""}


def measure_of(runs_in: Iterable[Run], known: Mapping[tuple[str, int], endings.Ending] | None = None) -> dict[str, Any]:
    """`ending_measure` over runs already read (a page's window); `known`: their records, when read already."""
    runs_in = list(runs_in)
    found = known if known is not None else endings_of(runs_in)
    ended = complete = legacy = 0
    fell: dict[tuple[str, str], tuple[int, str]] = {}  # (step, kind): how many, and the first one's sentence
    for run in runs_in:
        cat = endingsources.catalogue(endingsources.home(run.project, run.root))
        for row in run.steps:
            if row.result not in ENDED_BADLY or (e := found.get((run.id, row.seq))) is None:
                continue
            ended += 1
            if e.kind == endings.LEGACY:
                legacy += 1
                continue
            sentence, fell_back, whole = cat.sentence(e)
            if fell_back or e.kind == endings.FALLBACK:
                n, said = fell.get((row.step, e.kind), (0, sentence))
                fell[(row.step, e.kind)] = (n + 1, said)
            elif whole:
                complete += 1
    fallback = [{"step": step, "kind": kind, "count": n, "sentence": said}
                for (step, kind), (n, said) in sorted(fell.items())]
    return {"ended": ended, "complete": complete, "legacy": legacy, "fallback": fallback,
            "says": measure_line(ended, complete, legacy, fallback)}


def measure_line(ended: int, complete: int, legacy: int, fallback: list[dict[str, Any]]) -> str:
    """The measure as the finding a person reads, in plain words: never a kind id, never a percentage of nothing."""
    if not ended:
        return "No step ended badly."
    fell = sum(int(f["count"]) for f in fallback)
    parts = [f"{complete} of {ended} {'step' if ended == 1 else 'steps'} that ended badly said why in full"]
    if fell:
        parts.append(f"{fell} did not ({'; '.join(str(f['sentence']).rstrip('.') for f in fallback)})")
    if legacy:
        parts.append(f"{legacy} {'is' if legacy == 1 else 'are'} from before endings were recorded")
    return "; ".join(parts) + "."


def resumable(run: Run) -> bool:
    """A run that can go on from where it is: one that failed (its last step runs again, or the next one if the engine
    failed it between steps), or one the machine's sleep cut short. A run a person ended starts anew."""
    last = run.steps[-1] if run.steps else None
    if not run.ended:
        return False
    if run.result == "interrupted":
        return last is not None and last.result == "interrupted"
    return run.result == "failed"


def engine_resumable(run: Run) -> bool:
    """Whether a face may offer Resume on `run`: the engine ran it (a developer's session resumes in the session) and
    it can go on (`resumable`). The one owner of that pair; every face asks it."""
    return run.executor == "engine" and resumable(run)


def reruns(run: Run) -> str:
    """The step that runs again when `run` is resumed; "" when it goes on with the next one."""
    last = run.steps[-1] if run.steps else None
    return last.step if last and (last.result in ("failed", "interrupted") or last.cause == ENGINE) else ""


def reopen(run_id: str) -> Run:
    """Open a resumable run again, unless another run now holds its work (`Busy`); one that takes a run place waits
    for one again (`take`). Already open: left as it is."""
    run = _need(run_id)
    if not run.ended:
        return run
    if not resumable(run):
        raise RunLogError(f"run `{run_id}` ended {run.result} on its own: start a new run")
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")  # the check and the write as one, as in `start`
        if other := _busy(con, run.project, run.process, run.target, run.subject):
            raise Busy(other)
        con.execute("UPDATE runs SET ended=NULL, result=NULL, says='', held=?, data=? WHERE id=?",  # it takes a place again
                    (PLACE if run.data.get(SLOT) else run.held,
                     json.dumps({**run.data, SLOT: TAKES} if run.data.get(SLOT) else run.data), run_id))
        if reruns(run):  # it runs again, however often it failed or was cut short: a person says its cause is fixed. The
            # class it failed with stays beside the mark, so the ruler still counts the failure by its class
            last = run.steps[-1]
            con.execute("UPDATE steps SET cause=? WHERE run=? AND seq=?", (resume(last.cause), run_id, last.seq))
        con.commit()
    finally:
        con.close()
    return _need(run_id)


def streak(project: str, process: str, step: str) -> int:
    """How many of a person's answers to this human step in a row, newest first, were approvals as is (D-7's
    record): one that carried a person's words ends the count, as a change does. Self-approvals don't count, and the count starts again after the step last lost its trust (D-8)."""
    lost = trust_lost(project, process, step)
    con = connect()
    count = 0
    try:
        rows = con.execute(  # read newest first, a row at a time, up to the first answer that ends the count
            "SELECT s.run, s.seq, s.result, COALESCE(o.note, '') FROM steps s JOIN runs r ON r.id = s.run "
            "LEFT JOIN outputs o ON o.run = s.run AND o.seq = s.seq WHERE r.project=? AND r.process=? AND s.step=? "
            "AND s.ended IS NOT NULL AND s.auto = 0 AND s.ended > ? ORDER BY s.ended DESC",
            (project, process, step, lost["at"] if lost else ""))
        for run_id, seq, result, note in rows:
            said = endings.decode(note) if note else None
            words = (said.said.text if said is not None and said.said is not None else "") if said or not note \
                else note  # a row written before the record: its text was the person's note
            if result != "approved" or words.strip():
                break
            count += 1
    finally:
        con.close()
    return count


def failed_row(project: str, process: str, executor: str = "engine") -> list[Run]:
    """The failed runs of a process in a row, newest first: an ok run ends the row; an interrupted, stopped, skipped or
    person-ended run is not in it and does not end it (the engine pauses a flow's schedules by it:
    flow.failed_before)."""
    con = connect()
    try:
        rows = con.execute(f"SELECT {RUN_COLUMNS} FROM runs WHERE project=? AND process=? AND executor=? "
                           "AND ended IS NOT NULL ORDER BY ended DESC", (project, process, executor))  # up to an ok
        found = []
        for row in rows:
            run = _load(con, row)
            if run.result == "ok":
                break
            if run.result == "failed":
                found.append(run)
        return found
    finally:
        con.close()


def lose_trust(project: str, process: str, step: str, reason: str, run: str = "") -> None:
    """D-8: a trusted human step asks again from now on, with the reason; trust comes back only through a new
    `trusted_since` after it, once a person's approvals have built the streak again."""
    con = connect()
    try:
        con.execute("INSERT INTO trust_lost VALUES(?,?,?,?,?,?)", (project, process, step, now(), reason, run))
        con.commit()
    finally:
        con.close()


def trust_lost(project: str, process: str, step: str) -> dict | None:
    """The latest time this step lost its trust ({at, reason, run}), or None."""
    con = connect()
    try:
        row = con.execute("SELECT at, reason, run FROM trust_lost WHERE project=? AND process=? AND step=? "
                          "ORDER BY at DESC LIMIT 1", (project, process, step)).fetchone()
    finally:
        con.close()
    return dict(zip(("at", "reason", "run"), row)) if row else None


def _open(con: sqlite3.Connection) -> list[Run]:
    return _loads(con, con.execute(f"SELECT {RUN_COLUMNS} FROM runs WHERE ended IS NULL ORDER BY started").fetchall())


def open_runs() -> list[Run]:
    """Every run that has not ended, oldest first: the inbox reads the ones waiting for a person."""
    con = connect()
    try:
        return _open(con)
    finally:
        con.close()


def recent(limit: int | None = None, project: str = "") -> list[Run]:
    """The runs of every process on this machine, newest first (the latest `limit` when given); of one project when
    named."""
    return find(project, newest_first=True, limit=limit or 0)


def started_since(when: dt.datetime) -> list[Run]:
    """Every run of every project and process on this machine that started at `when` or later, newest first."""
    return find(since=when, newest_first=True)


def runs(project: str, process: str | None = None, since: dt.datetime | None = None) -> list[Run]:
    return find(project, since=since, **({"process": process} if process else {}))


def step_times(project: str, process: str, since: dt.datetime, before: dt.datetime) -> dict[str, list[float]]:
    """Each step's seconds in the runs of a process that started from `since` up to `before`: its attempts that passed,
    a person's wait not counted (what a step usually takes, ui/fmt.py spread). One read through runs_project, so it
    grows with the window asked for, never with the log's history."""
    con = connect()
    try:
        rows = con.execute(
            "SELECT s.step, s.begun, s.ended FROM runs r JOIN steps s ON s.run = r.id WHERE r.project=? AND r.process=?"
            " AND r.started >= ? AND r.started < ? AND s.ended IS NOT NULL AND s.result IN ('ok', 'approved')"
            " AND s.person = 0", (project, process, *(t.astimezone(dt.timezone.utc).isoformat(timespec="microseconds")
                                                   for t in (since, before)))).fetchall()
    finally:
        con.close()
    out: dict[str, list[float]] = {}
    for step, begun, ended in rows:
        b, x = parse_ts(begun), parse_ts(ended)
        if b is not None and x is not None:
            out.setdefault(step, []).append(max(0.0, (x - b).total_seconds()))
    return out


def runs_on(project: str, target: str, subject: str) -> list[Run]:
    """Every run of a project on one subject (a task), oldest first: one indexed read (runs_subject)."""
    con = connect()
    try:
        return [_load(con, row) for row in con.execute(
            f"SELECT {RUN_COLUMNS} FROM runs WHERE project=? AND target=? AND subject=? ORDER BY started",
            (project, target, subject)).fetchall()]
    finally:
        con.close()
