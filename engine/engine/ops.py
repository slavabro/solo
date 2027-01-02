"""The engine's operations: one owner for each read and action, shared by `factory engine …` (engine/cli.py) and the
Solo Desk (docs/designs/desk.md, "Foundations first"). Functions return dataclasses and print nothing; a refusal
is an `OpError` with the reason in words.

Reads (`snapshot`) never run `git fetch`: schedules come from their IDs and each repo's already-fetched
origin/<default>. Actions fetch where they need the current config (reconcile, add a repo, run a flow).
Every change is appended to `<state>/actions.jsonl`: time, who (`cli`, `desk`, or `engine` for its own upkeep),
action, target, before, after.
Git and file work inside an async action runs in a thread, so the desk's one event loop keeps serving pages.

A deploy is the CLI's own `factory engine upgrade` run from the source checkout; `start_deploy` starts it for the
desk (a build is frozen code, not a checkout, so the desk can't deploy in-process).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import dataclasses
import copy
import io
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import time
import tomllib
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal, TypeAlias
from urllib.parse import urlencode

from temporalio.api.enums.v1 import VersionDrainageStatus, WorkerDeploymentVersionStatus, WorkflowExecutionStatus
from temporalio.api.enums.v1 import TaskQueueType
from temporalio.api.common.v1 import WorkflowExecution
from temporalio.api.taskqueue.v1 import TaskQueue
from temporalio.api.workflowservice.v1 import (
    DeleteWorkerDeploymentVersionRequest,
    DescribeTaskQueueRequest,
    DescribeWorkerDeploymentRequest,
    DescribeWorkerDeploymentVersionRequest,
    DescribeWorkflowExecutionRequest,
    PauseActivityRequest,
    SetWorkerDeploymentCurrentVersionRequest,
    UnpauseActivityRequest,
)
from temporalio.client import (Client, WorkflowQueryFailedError, WorkflowUpdateFailedError,
                              WorkflowUpdateRPCTimeoutOrCancelledError)
from temporalio.common import WorkerDeploymentVersion, WorkflowIDConflictPolicy, WorkflowIDReusePolicy
from temporalio.exceptions import ApplicationError
from temporalio.service import RPCError, RPCStatusCode

from factory_runtime import fanout

from engine import attributes, discuss, feeds, recorded, registry, rescue, schedules, sleeps
from engine import history
from engine import process as machine
from engine.recorded import confirmed
from engine import settings as settings_mod
from engine.activities import flows as flow_acts
from engine.activities import upkeep as upkeep_acts
from engine.factory import agentsession as factory_agentsession
from engine.factory import outputs as factory_outputs
from engine.factory import pagecursor as factory_pagecursor, servicelog as factory_servicelog
from engine.factory import endings as factory_endings
from engine.factory import ui_fmt as factory_ui_fmt
from engine.factory import endingsources as factory_endingsources
from engine.factory import callflow as factory_callflow
from engine.factory import ci as factory_ci
from engine.factory import ci_fulltests as factory_ci_fulltests
from engine.factory import ci_model as factory_ci_model
from engine.factory import ci_providers as factory_ci_providers
from engine.factory import ci_settings as factory_ci_settings
from engine.factory import cost as factory_cost
from engine.factory import identity as factory_identity
from engine.factory import lenses as factory_lenses
from engine.factory import ui_fmt as factory_ui_fmt
from engine.factory import usage as factory_usage
from engine.factory import brief as factory_brief
from engine.factory import report_model as factory_report_model
from engine.factory import config
from engine.factory import configbranch as factory_configbranch
from engine.factory import confighome as factory_confighome
from engine.factory import deploy_releases
from engine.factory import enginedeploy, enginesource
from engine.factory import flow as factory_flow
from engine.factory import flowlib as factory_flowlib
from engine.factory import flowstats as factory_flowstats
from engine.factory import flowsteps as factory_flowsteps
from engine.factory import goals as factory_goals
from engine.factory import lane_queue, merge_lane
from engine.factory import limits as factory_limits
from engine.factory import org as factory_org
from engine.factory import practices as factory_practices
from engine.factory import usersettings as factory_usersettings
from engine.factory import runlog as factory_runlog
from engine.factory import closed as factory_closed
from engine.factory import sdlc as factory_sdlc
from engine.factory import sdlcdiff as factory_sdlcdiff
from engine.factory import settingskinds as factory_settingskinds
from engine.factory import targets as factory_targets
from engine.factory import tasks_store as factory_tasks_store
from engine.factory import sources as factory_sources
from engine.factory import starts as factory_starts
from engine.factory import templates as factory_templates
from engine.factory import atonce as factory_atonce
from engine.factory import install, stores, ui_fmt
from engine.models import (BUILD_WAIT, MACHINE, AnswerInput, Answered, EmitInput, EmitResult, FlowInput, FlowRef,
                           SettledInput, Settling, schedule_of)
from engine.settings import DEPLOYMENT, NAMESPACE, TASK_QUEUE, EngineSettings

Who = str  # a principal: "cli", "desk", "engine" (its own upkeep), "factory" (a schedule or an event it started),
# "token:<name>" (the API; whether a person holds it is the token's kind, tokens.py)


class OpError(Exception):
    """An operation refused, with the reason for the principal (not opted in, no such schedule, …)."""


# ---- what a snapshot holds ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class ScheduleView:
    schedule_id: str
    project_id: str
    name: str  # the schedule's own part of its ID, e.g. flow-upgrade-0
    paused: bool
    note: str
    next_run: datetime | None
    checkout: str = ""  # the checkout its runs start in, as the schedule holds it (schedules.checkout_in)
    coalesce: bool = False  # its flow runs one at a time (schedules.coalesced_in): turned on, it looks at once
    last_run: datetime | None = None  # when it last started a run, as Temporal recorded it (recent_actions); None before


@dataclass(frozen=True)
class FlowSchedule:
    """One `schedule:` trigger of a flow, as its Temporal Schedule has it."""
    project_id: str
    process: str
    index: int  # which of the flow's `schedule:` triggers (sfactory/flow.py schedule_triggers)
    schedule: ScheduleView


@dataclass(frozen=True)
class RepoView:
    entry: str  # as engine.toml has it
    root: str
    project: str  # its repository id; "" while its checkout is gone (nothing left to read it from)
    problem: schedules.Problem | None = None  # why it can't be read, and what puts it right
    flows: tuple[FlowSchedule, ...] = ()  # its flows' schedules, as the engine has them (kept while it is broken)
    processes: dict[str, str] = field(default_factory=dict)  # flow id → its name, as merged
    departments: dict[str, str] = field(default_factory=dict)  # flow id → its department ("" none)

    @property
    def label(self) -> str:
        """How a page names it: its repository's own name, or its folder's while its checkout is gone."""
        return str(factory_identity.label(self.project)) if self.project else Path(self.root).name

    @property
    def key(self) -> str:
        """What links and anchors carry: its id, or its engine.toml entry while its checkout is gone."""
        return self.project or self.entry


def flow_schedules(root: str, scheduled: dict[str, ScheduleView]) -> tuple[FlowSchedule, ...]:
    """The flow schedules that start their runs in the checkout at `root`, as each schedule holds it, so a repo that
    can't be read (its checkout gone) still has them (`schedule/<project>/flow-<process>-<n>`, FlowRef)."""
    out = []
    for sid, view in sorted(scheduled.items()):
        if view.checkout == root and (named := schedule_of(sid)) is not None:
            out.append(FlowSchedule(*named, view))
    return tuple(out)


@dataclass(frozen=True)
class BuildStatus:
    build_id: str
    known: bool  # the server has seen a worker of this build
    current: bool
    pinned: int = 0  # open runs pinned to it, counted now (the server's own drainage status lags by minutes)
    upkeep: int = 0  # how many of those are the engine's own upkeep (workflows.UPKEEP), which a deploy moves off it
    settled: bool = True  # the server calls it drained (its own visibility grace passed), or it was never current
    since: str = ""  # when it stopped being current (ISO), as the server has it; "" for the current one

    @property
    def may_stop(self) -> bool:
        """Its worker may stop: unknown to the server, or not current, settled, with nothing open pinned to it."""
        return not self.known or (not self.current and not self.pinned and self.settled)

    @property
    def settling(self) -> bool:
        """Nothing counted on it, but the server does not call it drained yet (its own grace): free at an upgrade
        after it does."""
        return self.known and not self.current and not self.pinned and not self.settled

    @property
    def held_by_upkeep(self) -> bool:
        """Only the engine's upkeep keeps it: it will be free within minutes (a feed moves, a pass ends)."""
        return self.known and not self.current and self.pinned > 0 and self.pinned == self.upkeep


@dataclass(frozen=True)
class BuildView:
    build_id: str
    commit: str  # the commit it was snapshotted from
    current: bool  # this machine's `current` build
    server: BuildStatus | None  # None when the server could not say


@dataclass(frozen=True)
class EngineSnapshot:
    """The engine as the `engine` read answers it: each field says itself (`metadata["says"]`, api.keys_of)."""
    settings: EngineSettings = field(metadata={"says": "this machine's engine settings (engine.toml), each with its "
                                                       "value in force"})
    repos: tuple[RepoView, ...] = field(metadata={"says": "each checkout the engine serves: entry, root, project, "
                                                          "problem, flows, processes, departments"})
    schedules: tuple[ScheduleView, ...] = field(metadata={"says": "every factory schedule, including any no "
                                                                  "configured repo claims"})
    builds: tuple[BuildView, ...] = field(metadata={"says": "each build the engine's workers run, and which of them "
                                                            "poll now"})
    current_build: str | None = field(metadata={"says": "the build new runs start on (null: none yet)"})
    # loaded once per read
    department_names: tuple[tuple[str, str], ...] = field(
        default=(), metadata={"says": "the org's departments in its order: id and name"})
    # the `build-wait/` workflows; the error is said, never "none"
    build_waiters: tuple[dict[str, str], ...] = field(
        default=(), metadata={"says": "the starts waiting for a build that reads their repo"})
    build_waiters_error: str = field(
        default="", metadata={"says": "why the starts waiting for a build could not be read (\"\": they were)"})


@dataclass(frozen=True)
class Change:
    """One line of the action log, as the `actions` read answers it (each field says itself)."""

    time: str = field(metadata={"says": "when it was made"})
    who: str = field(metadata={"says": "who made it: desk, cli, token:<name>, a machine"})
    action: str = field(metadata={"says": "the action, e.g. settings-set"})
    target: str = field(metadata={"says": "what it changed"})
    before: Any = field(metadata={"says": "what it was before (null: nothing)"})
    after: Any = field(metadata={"says": "what it is after"})


@dataclass(frozen=True)
class RepoChange:
    change: Change
    entry: str
    project: str  # its repository id
    report: list[str]  # what reconcile did
    open_runs: tuple[factory_runlog.Run, ...] = ()  # a removed repo's flow runs still open: they finish
    unchanged: bool = False  # the repo was already in (add) — nothing written


# ---- the action log -----------------------------------------------------------------------------------------------

def actions_path(settings: EngineSettings) -> Path:
    """The action log: every change, one line each, appended."""
    path: Path = stores.place(settings.state, "actions.jsonl")
    return path


def log_action(settings: EngineSettings, who: Who, action: str, target: str, before: Any, after: Any) -> Change:
    """Append the change to the log; a no-op (before equals after) is returned but not logged."""
    change = Change(datetime.now(timezone.utc).isoformat(timespec="seconds"), who, action, target, before, after)
    if before == after:
        return change
    settings.state.mkdir(parents=True, exist_ok=True)
    with open(actions_path(settings), "a") as log:  # one write per line: appends never interleave
        log.write(json.dumps(asdict(change), default=str) + "\n")
    return change


def read_actions(settings: EngineSettings) -> list[Change]:
    """The log's changes, oldest first; a line that isn't a whole change (a torn write, a hand edit) is skipped."""
    path = actions_path(settings)
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            out.append(Change(**json.loads(line)))
        except (ValueError, TypeError):
            continue
    return out


def actions_newest(settings: EngineSettings) -> Iterator[Change]:
    """The log's changes newest first, read backwards from its end a file-system block at a time: a reader that wants
    a recent window stops at its edge and reads that much, however long the log has grown. A line that isn't a whole
    change is skipped, as `read_actions` skips it."""
    path = actions_path(settings)
    try:
        f = open(path, "rb")
    except FileNotFoundError:
        return
    with f:
        block = os.fstat(f.fileno()).st_blksize or io.DEFAULT_BUFFER_SIZE  # the file system's own read size
        end = f.seek(0, os.SEEK_END)
        rest = b""  # the start of a line whose beginning is in a block not read yet
        while end > 0:
            start = max(0, end - block)
            f.seek(start)
            lines = (f.read(end - start) + rest).split(b"\n")
            end, rest = start, lines[0] if start else b""
            for line in reversed(lines[1:] if start else lines):
                if change := _change(line):
                    yield change


def _change(line: bytes) -> Change | None:
    try:
        return Change(**json.loads(line.decode(errors="replace")))
    except (ValueError, TypeError):
        return None


@dataclass(frozen=True)
class TestServerSweeps:
    """What the engine's sweeps of leftover test servers did (activities/upkeep.py logs each that did something)."""

    stopped: int = 0  # every one stopped (each sweep's record carries the total so far: SWEEP_TOTAL)
    failed: tuple[str, ...] = ()  # those the latest sweep that did something could not stop: a later one supersedes
    last: str | None = None  # when the latest sweep that did something ran (ISO time)


SWEEP_TOTAL = "stopped_total"  # a sweep's record: every server stopped so far, its own included


def test_server_sweeps(settings: EngineSettings) -> TestServerSweeps:
    """Read newest first, back to the latest sweep that did something: it says what failed, when, and the total. A
    record written before the total was kept adds its own and the walk goes on to the one before it."""
    stopped, failed, last = 0, (), None
    for c in actions_newest(settings):
        if c.action != upkeep_acts.ACTION or not isinstance(c.after, dict):
            continue
        if last is None:
            failed, last = tuple(c.after.get("failed", [])), c.time
        if isinstance(total := c.after.get(SWEEP_TOTAL), int):
            return TestServerSweeps(stopped + total, failed, last)
        stopped += len(c.after.get("stopped", []))
    return TestServerSweeps(stopped, failed, last)


async def feed_views(client: Client, settings: EngineSettings) -> list[feeds.FeedView]:
    """Every running feed with how it learns of change (push or pull only, and why) and what it last read."""
    from engine import hooks

    return await feeds.views(client, settings, hooks.mode(settings))


def feed_id(raw: str) -> tuple[str, str]:
    """(subject, kind) from `<subject>/<kind>` (a project id has a slash); OpError saying what a feed is called."""
    subject, _, kind = raw.strip().rpartition("/")
    if not subject or kind not in feeds.kinds():
        raise OpError(f"{raw!r}: a feed is called <subject>/<kind>, e.g. {MACHINE}/delivery or owner/repo/tasks; the kinds "
                      f"are {', '.join(feeds.kinds())}")
    return subject, kind


def set_feed(settings: EngineSettings, feed: str, values: dict[str, int], who: Who = "cli") -> Change:
    """Set a feed's intervals (engine.toml `[feeds."<subject>/<kind>"]`), whole seconds, at least 1; a running feed is
    told on the next reconcile (every deploy), or at once by `factory engine reconcile`."""
    feed_id(feed)
    bad = set(values) - settings_mod.FEED_KEYS
    if bad or not values or not all(isinstance(v, int) and not isinstance(v, bool) and v >= 1 for v in values.values()):
        raise OpError("give pull_seconds and/or reconcile_seconds, whole seconds of at least 1")

    def change(data: dict[str, Any]) -> None:
        data.setdefault("feeds", {}).setdefault(feed, {}).update(values)
    before, after = install.edit_settings(change)
    return log_action(settings, who, "feed-setting", feed, before.get("feeds", {}).get(feed), after["feeds"][feed])


def set_reading(settings: EngineSettings, kind: str, fresh_seconds: int, who: Who = "cli") -> Change:
    """How fresh a reading is kept (engine.toml `[readings."<kind>"] fresh_seconds`): whole seconds, at
    least 1; stale the liveness bound after it. The Desk takes it at its next page."""
    if problem := settings_mod.reading_problem(kind, {"fresh_seconds": fresh_seconds}):
        raise OpError(f"{kind}: {problem}")

    def change(data: dict[str, Any]) -> None:
        data.setdefault("readings", {}).setdefault(kind, {})["fresh_seconds"] = fresh_seconds
    before, after = install.edit_settings(change)
    return log_action(settings, who, "reading-setting", kind, before.get("readings", {}).get(kind),
                      after["readings"][kind])


def at_once(settings: EngineSettings) -> list[factory_atonce.Shown]:
    """How many of each kind of work run at once on this machine (sfactory/atonce.py): each count in effect, whether
    the person set it, and the default it is derived from."""
    shown: list[factory_atonce.Shown] = factory_atonce.shown(install.settings())
    return shown


def at_once_words(raw: dict[str, Any]) -> str:
    """The counts in one line, as the action log keeps them."""
    return ", ".join(f"{s.count.key}={'all' if s.value is None else s.value}" for s in factory_atonce.shown(raw))


def set_at_once(settings: EngineSettings, changes: dict[str, str], who: Who = "cli") -> Change:
    """Set how many of a kind run at once on this machine (engine.toml `max_parallel` and `[at_once]`): a whole number
    of at least 1, or "" for its derived default. The engine reads it when it next starts its worker and Desk."""
    try:
        factory_atonce.changed(install.settings(), changes)
    except ValueError as e:
        raise OpError(str(e)) from None

    def change(data: dict[str, Any]) -> None:
        new = factory_atonce.changed(data, changes)
        data.clear()
        data.update(new)
    before, after = install.edit_settings(change)
    return log_action(settings, who, "at-once-setting", "engine", at_once_words(before), at_once_words(after))


def engine_changeable(shown_only: frozenset[str] | set[str] = frozenset()) -> tuple[str, ...]:
    """The engine.toml keys the engine-settings change sets: every key but those with an action of their own
    (settings.OWN_ACTIONS) and those no face may change (`shown_only`)."""
    return tuple(k for k in sorted(settings_mod.KEYS) if k not in settings_mod.OWN_ACTIONS and k not in shown_only)


def _engine_typed(key: str, text: str) -> Any:
    """What a form typed for an engine setting, as its default's type; "" is None: back to its default."""
    text = text.strip()
    if not text:
        return None
    kind = type(getattr(EngineSettings(), key))
    if kind is bool:
        if text not in ("yes", "no", "true", "false"):
            raise OpError(f"{key}: yes or no")
        return text in ("yes", "true")
    if kind is int:
        if not (text.isascii() and text.isdigit()):
            raise OpError(f"{key}: a whole number")
        return int(text)
    return text


def _engine_changes(raw: dict[str, Any], values: dict[str, str], changeable: tuple[str, ...]) -> dict[str, Any]:
    """The keys the form changes, each typed (None: back to its default); a field that says what holds is left out."""
    if bad := sorted(set(values) - set(changeable)):
        raise OpError(f"{bad[0]} can't be set here (these can: {', '.join(changeable)})")
    try:
        now = settings_mod.parse(raw)
    except ValueError as e:
        raise OpError(str(e)) from None
    out = {}
    for key, text in values.items():
        typed = _engine_typed(key, text)
        if (typed is None and key not in raw) or (typed is not None and typed == getattr(now, key)):
            continue
        out[key] = typed
    return out


def _with(raw: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    after = dict(raw)
    for key, typed in changes.items():
        if typed is None:
            after.pop(key, None)
        else:
            after[key] = typed
    return after


def engine_settings_preview(settings: EngineSettings, values: dict[str, str],
                            changeable: tuple[str, ...]) -> list[tuple[str, str, str]]:
    """What the change would do to engine.toml: (key, before, after) with when it takes hold, checked by the reader
    every process uses and the Desk's own address check. Nothing is written."""
    raw = install.settings()
    changes = _engine_changes(raw, values, changeable)
    if not changes:
        raise OpError("nothing to change: engine.toml already says that")
    try:
        old, new = settings_mod.parse(raw), settings_mod.parse(_with(raw, changes))
    except ValueError as e:
        raise OpError(str(e)) from None
    if problem := new.address_problem():
        raise OpError(problem)
    return [(k, str(getattr(old, k)), str(getattr(new, k)) + (" (once the engine restarts)"
                                                              if k in settings_mod.AT_START else ""))
            for k in changes]


def set_engine_settings(settings: EngineSettings, values: dict[str, str], changeable: tuple[str, ...],
                        who: Who = "cli") -> Change:
    """Set engine.toml keys (each one value; empty: back to its default), checked as their preview was, under the
    settings writer's lock; logged with each before and after. engine.toml is this machine's own file, so the change
    is made here, as the spend switch, a feed's intervals and the projects are."""
    rows = engine_settings_preview(settings, values, changeable)

    def change(data: dict[str, Any]) -> None:  # read again under the lock: what the file says now
        after = _with(data, _engine_changes(data, values, changeable))
        data.clear()
        data.update(after)
    install.edit_settings(change)
    return log_action(settings, who, "engine-setting", "engine.toml", {k: b for k, b, _ in rows},
                      {k: a for k, _, a in rows})


def set_deploy_source(settings: EngineSettings, changes: dict[str, str], who: Who = "cli") -> Change:
    """Set keys of `deploy-source.toml` (where the engine's code comes from, and when it ships by itself)."""
    try:
        before, after = install.set_deploy_source(changes)
    except enginesource.SourceError as e:
        raise OpError(str(e)) from None
    return log_action(settings, who, "deploy-source-setting", "engine", before.words(), after.words())


# ---- repos ----------------------------------------------------------------------------------------------

def split_id(kind_id: str) -> tuple[str, str]:
    """(repo name, the rest) from `schedule/<repo>/<name>`; a repo name may hold a slash."""
    rest = kind_id.split("/", 1)[1] if "/" in kind_id else kind_id
    repo, _, name = rest.rpartition("/")
    return repo, name


def _committed(repo: str, fetch: bool) -> tuple[Path, str, Any]:
    """(root, name, config) as the repo's default branch configures it, the same view schedules and runs use (so
    workflow IDs agree); `fetch` first brings that branch up to date. A repo that can't be read says why, and the fix."""
    root = Path(repo).expanduser().resolve()
    if fetch and root.is_dir():
        try:
            schedules.fetch_default(root)
        except Exception as e:  # noqa: BLE001 — a hung fetch: say which
            raise OpError(f"{root}: {e}") from e
    found = schedules.read_committed(root)
    if found.problem is not None:
        raise OpError(f"{found.project or root.name}: {found.problem}")
    return root, found.project, found.cfg


def _repo_view(settings: EngineSettings, entry: str, scheduled: dict[str, ScheduleView],
               known: frozenset[str]) -> RepoView:
    repo = schedules.read_committed(Path(entry))  # never raises: one repo's problem must not fail the page
    merged = sorted(repo.processes.items())
    return RepoView(entry, str(repo.root), repo.project, repo.problem, flow_schedules(str(repo.root), scheduled),
                    {pid: str(proc.get("name", pid)) for pid, proc in merged},
                    {pid: factory_flowlib.department(pid, proc, known) for pid, proc in merged})


def _departments() -> tuple[tuple[str, str], ...]:
    """The org's departments, (id, name) in its order: loaded once per read, by the function that builds it."""
    return tuple((d.id, d.name) for d in factory_org.load().departments)


@dataclass(frozen=True)
class FlowsView:
    """Every flow, and the projects that have each (flowlib.catalogue), from each repo as merged."""
    entries: tuple[factory_flowlib.Entry, ...] = field(metadata={
        "says": "every flow of the catalogue: its id, name, home, department, the projects that use it and how each "
                "has it"})
    projects: tuple[str, ...] = field(metadata={"says": "the readable projects' ids"})
    roots: dict[str, str] = field(metadata={"says": "each project's checkout, by its id"})
    departments: tuple[tuple[str, str], ...] = field(metadata={"says": "the org's departments in its order: id and name"})
    unreadable: tuple[str, ...] = field(metadata={"says": "each repo whose flows are not in the list, as \"name: why\""})


def flows_view(settings: EngineSettings) -> FlowsView:
    """The catalogue, read from each repo at its merged commit (flow.at_ref), apart from reconcile: a repo that can't
    be read is named in `unreadable`, never a failed page."""
    departments = _departments()
    known = frozenset(d for d, _ in departments)
    lib = factory_flowsteps.library()  # once per read, for every repo
    found: dict[str, factory_flowlib.ProjectFlows] = {}
    roots: dict[str, str] = {}
    unreadable: list[str] = []
    for entry in settings.repos:
        repo = schedules.read_committed(Path(entry))
        if repo.problem is not None:
            unreadable.append(f"{factory_identity.label(repo.project) if repo.project else Path(entry).name}: "
                              f"{repo.problem.what}")
            continue
        try:
            with factory_flow.at_ref(repo.root, repo.rev) as project:
                found[repo.project] = factory_flowsteps.project_flows(project, lib)
        except Exception as e:  # noqa: BLE001 — the factory's own words, shown on the page
            unreadable.append(f"{factory_identity.label(repo.project)}: its flows can't be listed ({str(e)[:200]})")
            continue
        roots[repo.project] = str(repo.root)
    return FlowsView(factory_flowlib.catalogue(found, known, lib), tuple(sorted(found)), roots, departments,
                     tuple(unreadable))


@dataclass(frozen=True)
class FlowsFigures:
    """Each catalogue flow's runs and spend over the window: summed over the projects that have it, and in each."""
    since: datetime | None  # None: every run
    by_flow: dict[tuple[str, str], factory_flow.Figures]  # (home, id) → figures; `missing` names what was not counted
    unread: tuple[str, ...]  # "project: why", for a project whose spend could not be counted
    by_project: dict[tuple[str, str, str], factory_flow.Figures] = field(default_factory=dict)  # (project, home, id) → its own
    # a flow that decides at its trigger (sdlc.trigger_read), as (project, home, id); what its reads found, summed and
    # in each project, filled by `flows_with_reads` (empty: not read)
    deciding: tuple[tuple[str, str, str], ...] = ()
    reads: dict[tuple[str, str], "TriggerReads"] = field(default_factory=dict)
    reads_by_project: dict[tuple[str, str, str], "TriggerReads"] = field(default_factory=dict)
    days: int | None = None  # the window, as the person picked it; None: every run


def flows_figures(settings: EngineSettings, view: FlowsView, now: datetime | None = None,
                  days: int | None = None, kept: Any = None) -> FlowsFigures:
    """The figures behind the Flows page, every run's or over the last `days`: every readable project opened once at
    its merged commit, the usage store read once for all of them (flow.usage_of), each flow summed over `entry.uses`.
    `now`: the clock, fixed by tests; `kept`: what this reader read last (usage.Kept), so a read again costs what
    changed."""
    since = window_since(days, now)
    loaded: dict[str, Any] = {}
    skills: dict[str, set[str]] = {}
    unread: list[str] = []
    per_project: dict[str, dict[str, factory_flow.Figures]] = {}
    deciding: dict[str, set[str]] = {}  # the flows that decide at their trigger, by project

    def failed(project: str, why: Exception) -> None:  # the factory's own words, shown on the page
        unread.append(f"{factory_identity.label(project)}: {str(why)[:200]}")

    with contextlib.ExitStack() as stack:
        for project, root in sorted(view.roots.items()):
            try:
                cfg = _sdlc_repo(settings, project)[1]
                opened = stack.enter_context(factory_flow.at_ref(root, config.revision(Path(root), cfg.default_branch)))
                skills[project] = factory_flow.stage_skills(opened)  # here, so that one project fails alone
                loaded[project] = opened
            except Exception as err:  # noqa: BLE001
                failed(project, err)
        reads = factory_flow.usage_of(loaded, since, skills=skills, kept=kept)
        for project, opened in loaded.items():
            try:
                per_project[project] = factory_flow.flow_figures(opened, reads[project])
                deciding[project] = {pid for pid in opened.processes if factory_sdlc.trigger_read(opened, pid)}
            except Exception as err:  # noqa: BLE001
                failed(project, err)

    def one(project: str, pid: str) -> factory_flow.Figures:  # a project not counted is named, never a zero
        return per_project.get(project, {}).get(pid) or factory_flow.Figures(missing=(project,))

    by_project = {(u.project, x.home, x.id): one(u.project, x.id) for x in view.entries for u in x.uses}
    by_flow = {(x.home, x.id): sum((by_project[u.project, x.home, x.id] for u in x.uses), factory_flow.Figures())
               for x in view.entries}
    deciding_keys = tuple((u.project, x.home, x.id) for x in view.entries for u in x.uses
                          if x.id in deciding.get(u.project, ()))
    return FlowsFigures(since, by_flow, tuple(unread), by_project, deciding=deciding_keys, days=days)


async def flows_with_reads(client: Client, figures: FlowsFigures) -> FlowsFigures:
    """The figures with what each deciding flow's reads at its trigger found over their window (`trigger_reads_figure`),
    in each project and summed over the projects that have it, as `with_reads` does for one flow."""
    looks = {key: await trigger_reads_figure(client, key[0], key[2], figures.days) for key in figures.deciding}
    summed: dict[tuple[str, str], TriggerReads] = {}
    for (_, home, pid), found in looks.items():
        had = summed.get((home, pid))
        summed[home, pid] = found if had is None else TriggerReads(
            had.looked + found.looked, had.started + found.started, had.idle + found.idle,
            *max((had.last_at, had.last_said), (found.last_at, found.last_said)))
    return replace(figures, reads=summed, reads_by_project=looks)


@dataclass(frozen=True)
class EntryPlan:
    """A flow's steps for a run's picture (run_plan): `flow.plan` of the flow at the commit the run pinned."""
    entries: tuple[dict[str, Any], ...] = ()
    stages: tuple[tuple[str, tuple[str, ...]], ...] = ()
    calls: dict[str, str] = field(default_factory=dict)  # called flow id → its name
    problem: str = ""  # why it can't be drawn, in words

    def title_of(self, flow_id: str) -> str:
        return self.calls.get(flow_id, flow_id)


def _drawn(project: Any, pid: str) -> EntryPlan:
    """A flow of a loaded project as the picture needs it: its plan, its stages over expanded ids, the flows it calls."""
    proc = project.processes[pid]
    entries = tuple(factory_flow.plan(project, pid))
    stages = tuple((name, tuple(ids)) for name, ids in
                   factory_sdlc.stages(factory_sdlc.process_steps(project, pid, proc)["steps"]))
    return EntryPlan(entries, stages, _call_names(project, entries))


def _call_names(project: Any, entries: Any) -> dict[str, str]:
    """Each called flow's name, by id, as the project (or else the library) has it."""
    out: dict[str, str] = {}
    for e in entries:
        for _, fid in e.get("calls", ()):
            if fid not in out:
                data = project.processes.get(fid) or factory_sdlc.shipped(fid) or {}
                out[fid] = str(data.get("name", fid))
    return out


def run_plan(settings: EngineSettings, run: Any) -> EntryPlan:
    """A run's plan for its page's picture: `flow.plan` of the project at the commit the run pinned, so it never
    disagrees with the steps the run took; `problem` says why it can't be drawn."""
    try:
        root = flow_root(settings, run.project)
        with flow_acts.merged(FlowRef(repo=str(root), project_id=run.project, process=run.process), run.id) as project:
            return _drawn(project, run.process)
    except Exception as e:  # noqa: BLE001 — the factory's own words, shown on the page
        return EntryPlan(problem=f"Its steps can't be drawn: {str(e)[:200]}")


# ---- reads --------------------------------------------------------------------------------------------------------

async def schedule_views(client: Client) -> list[ScheduleView]:
    out = []
    ids = sorted([s.id async for s in await client.list_schedules() if s.id.startswith(schedules.PREFIX)])
    for sid in ids:
        try:
            desc = await client.get_schedule_handle(sid).describe()
        except RPCError as e:
            if e.status == RPCStatusCode.NOT_FOUND:  # deleted between the list and now
                continue
            raise
        state = desc.schedule.state
        repo, name = split_id(sid)
        nxt = desc.info.next_action_times[0] if desc.info.next_action_times else None
        last = max((a.started_at for a in desc.info.recent_actions), default=None)
        out.append(ScheduleView(sid, repo, name, state.paused, state.note or "", nxt,
                                schedules.checkout_in(client, desc.schedule),
                                schedules.coalesced_in(client, desc.schedule), last))
    return out


async def pollers(client: Client) -> dict[str, datetime]:
    """Each build whose worker polls the task queue now (as the server last saw it) → when it last polled."""
    resp = await client.workflow_service.describe_task_queue(DescribeTaskQueueRequest(
        namespace=NAMESPACE, task_queue=TaskQueue(name=TASK_QUEUE), task_queue_type=TaskQueueType.TASK_QUEUE_TYPE_WORKFLOW,
    ))
    out: dict[str, datetime] = {}
    for p in resp.pollers:
        build = p.deployment_options.build_id or p.worker_version_capabilities.build_id or "unversioned"
        seen = p.last_access_time.ToDatetime(tzinfo=timezone.utc)
        out[build] = max(seen, out.get(build, seen))
    return out


def _upkeep_types() -> str:
    from engine.workflows import UPKEEP  # the workflows import the sandbox's passthroughs: only when asked

    return ", ".join(f"'{w.__name__}'" for w in UPKEEP)


# A run is open in every status but these; each status the server knows that is not one of them (Running, Paused,
# and whatever a later server adds) counts as open, so it holds its build.
CLOSED = ("Completed", "Failed", "Canceled", "Terminated", "ContinuedAsNew", "TimedOut")


def pinned_query(build: str) -> str:
    """The open runs pinned to `build`, in Temporal's visibility query language."""
    still_open = " AND ".join(f"ExecutionStatus != '{s}'" for s in CLOSED)
    return (f"TemporalWorkerDeploymentVersion = '{DEPLOYMENT}:{build}' AND TemporalWorkflowVersioningBehavior = 'Pinned'"
            f" AND {still_open}")


async def build_status(client: Client, build: str) -> BuildStatus:
    """The build as the server has it: current or not, when it stopped being, whether the server calls it drained (its
    own drainage, which waits out its visibility's lag), and the open runs pinned to it counted now."""
    version = WorkerDeploymentVersion(deployment_name=DEPLOYMENT, build_id=build)
    try:
        resp = await client.workflow_service.describe_worker_deployment_version(
            DescribeWorkerDeploymentVersionRequest(namespace=NAMESPACE, deployment_version=version._to_proto())
        )
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            return BuildStatus(build, known=False, current=False)
        raise
    info = resp.worker_deployment_version_info
    current = info.status == WorkerDeploymentVersionStatus.WORKER_DEPLOYMENT_VERSION_STATUS_CURRENT
    changed = [getattr(info, f).ToDatetime(tzinfo=timezone.utc) for f in ("routing_changed_time", "last_deactivation_time")
               if info.HasField(f)]
    since = max(changed).isoformat() if changed and not current else ""
    drained = info.drainage_info.status == VersionDrainageStatus.VERSION_DRAINAGE_STATUS_DRAINED
    # the server drains a build once it stops being current: one it never began draining was never current
    never_current = info.drainage_info.status == VersionDrainageStatus.VERSION_DRAINAGE_STATUS_UNSPECIFIED
    query = pinned_query(build)
    pinned = (await client.count_workflows(query)).count
    upkeep = (await client.count_workflows(f"{query} AND WorkflowType IN ({_upkeep_types()})")).count if pinned else 0
    return BuildStatus(build, known=True, current=current, pinned=pinned, upkeep=upkeep,
                       settled=current or drained or never_current, since=since)


def kept_words(builds: Sequence[BuildView]) -> str:
    """The builds kept besides the current one, each with its worker up: "kept: N builds draining (oldest since T
    ago)", and those drained, which the next upgrade retires; "" when none is kept."""
    old = [b for b in builds if not b.current and b.server is not None and b.server.known]
    draining = [b for b in old if not b.server.may_stop]  # type: ignore[union-attr]
    drained = len(old) - len(draining)
    said = []
    if draining:
        times = [datetime.fromisoformat(b.server.since) for b in draining if b.server and b.server.since]
        oldest = f" (oldest since {ui_fmt.ago((datetime.now(timezone.utc) - min(times)).total_seconds())})" if times else ""
        said.append(f"kept: {ui_fmt.plural(len(draining), 'build')} draining{oldest}")
    if drained:
        said.append(("kept: " if not draining else "") + f"{drained} drained, retired at the next upgrade")
    return "; ".join(said)


async def current_version(client: Client) -> str | None:
    """The build new runs go to, as the server has it (None before the first is set)."""
    try:
        resp = await client.workflow_service.describe_worker_deployment(
            DescribeWorkerDeploymentRequest(namespace=NAMESPACE, deployment_name=DEPLOYMENT))
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            return None
        raise
    routing = resp.worker_deployment_info.routing_config
    return routing.current_deployment_version.build_id or None


async def current_since(client: Client) -> datetime | None:
    """When the build new runs go to was made current, as the server has it (None before the first is set)."""
    try:
        resp = await client.workflow_service.describe_worker_deployment(
            DescribeWorkerDeploymentRequest(namespace=NAMESPACE, deployment_name=DEPLOYMENT))
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            return None
        raise
    routing = resp.worker_deployment_info.routing_config
    if not routing.HasField("current_version_changed_time"):
        return None
    return routing.current_version_changed_time.ToDatetime(tzinfo=timezone.utc)


@dataclass(frozen=True)
class Forgotten:
    deleted: tuple[str, ...]  # the builds whose version the server no longer keeps
    kept: tuple[str, ...]  # old builds it still keeps: still polled (a worker stopped a moment ago), or not drained


async def forget_versions(client: Client, installed: set[str]) -> Forgotten:
    """Delete from Worker Deployment `factory-engine` the version of every old build: neither current nor installed
    here (an installed build's worker still runs), drained (the server's word, or never current) with no run pinned
    to it now. The server refuses one that still has pollers; that one is kept and goes at a later upgrade."""
    try:
        resp = await client.workflow_service.describe_worker_deployment(
            DescribeWorkerDeploymentRequest(namespace=NAMESPACE, deployment_name=DEPLOYMENT))
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:  # no worker has polled yet: nothing recorded
            return Forgotten((), ())
        raise
    info = resp.worker_deployment_info
    current = info.routing_config.current_deployment_version.build_id
    deleted, kept = [], []
    for summary in info.version_summaries:
        build = summary.deployment_version.build_id
        if not build or build == current or build in installed:
            continue
        drained = summary.drainage_status == VersionDrainageStatus.VERSION_DRAINAGE_STATUS_DRAINED
        never_current = (summary.drainage_status == VersionDrainageStatus.VERSION_DRAINAGE_STATUS_UNSPECIFIED
                         and not summary.HasField("first_activation_time"))
        if not (drained or never_current) or (await client.count_workflows(pinned_query(build))).count:
            kept.append(build)
            continue
        try:
            await client.workflow_service.delete_worker_deployment_version(DeleteWorkerDeploymentVersionRequest(
                namespace=NAMESPACE, deployment_version=summary.deployment_version, identity="factory engine upgrade"))
        except RPCError as e:
            if e.status == RPCStatusCode.NOT_FOUND:  # gone meanwhile
                continue
            if e.status != RPCStatusCode.FAILED_PRECONDITION:  # pollers, or a drainage it hasn't seen yet
                raise
            kept.append(build)
            continue
        deleted.append(build)
    return Forgotten(tuple(deleted), tuple(kept))


async def move_upkeep(client: Client) -> list[str]:
    """Each open workflow on a build other than the current one that can move is told to, at every reconcile (the move
    is a level, not an edge: a signal lost is sent again): an upkeep run that takes MOVE (workflows.MOVES), and a flow's
    run or a support signal, which take `build_current` (a run that waits goes on as new now, one that works at its next
    step boundary; a start held behind the repo wakes). A scheduled pass is left to end; the next starts on the new
    build. Says which it told."""
    from engine.workflows import BUILD_CURRENT, MOVE, MOVES

    current = await current_version(client)
    if current is None:
        return []
    signal = {**{w.__name__: MOVE for w in MOVES}, **{w.__name__: "build_current" for w in BUILD_CURRENT}}
    names = ", ".join(f"'{n}'" for n in signal)
    said = []
    async for wf in client.list_workflows(
            f"WorkflowType IN ({names}) AND ExecutionStatus = 'Running' "
            f"AND TemporalWorkerDeploymentVersion != '{DEPLOYMENT}:{current}'"):
        handle = client.get_workflow_handle(wf.id, run_id=wf.run_id)
        try:  # a listing doesn't carry the build: its description does (raw: the SDK's can't name every status)
            info = (await client.workflow_service.describe_workflow_execution(DescribeWorkflowExecutionRequest(
                namespace=NAMESPACE, execution=WorkflowExecution(workflow_id=wf.id, run_id=wf.run_id)))
                    ).workflow_execution_info
            build = info.versioning_info.deployment_version.build_id
            if not build or build == current or info.status != WorkflowExecutionStatus.WORKFLOW_EXECUTION_STATUS_RUNNING:
                continue
            await handle.signal(signal[wf.workflow_type])
        except RPCError as e:
            if e.status != RPCStatusCode.NOT_FOUND:  # ended meanwhile: nothing to move
                raise
            continue
        said.append(f"moving {wf.id} from build {build} to {current}")
    return said


def _installed() -> tuple[str | None, list[tuple[str, str]]]:
    """(the current build, each installed build with its commit), from disk."""
    return install.current_build(), [(b, install.build_commit(b)) for b in install.installed_builds()]


async def builds(client: Client) -> list[BuildView]:
    current, installed = await asyncio.to_thread(_installed)  # file reads: off the event loop
    out = []
    for build, commit in installed:
        try:
            server: BuildStatus | None = await build_status(client, build)
        except RPCError:
            server = None
        out.append(BuildView(build, commit, build == current, server))
    return out


async def _rescue_verdict(client: Client) -> feeds.FeedView:
    """The engine rescue's last verdict, as the delivery feed keeps it apart from its news (`FeedResult.verdict` and
    its `reason`): that one feed is asked, no other. Its verdict is "" when it has none (every repo read), when the feed
    runs no more or when the server cannot be asked."""
    return feeds.view_of("delivery", MACHINE, await feeds.status(client, "delivery", MACHINE), (False, ""))


async def snapshot(client: Client, settings: EngineSettings) -> EngineSnapshot:
    """Everything the engine is now: schedules, each repo and its flows' schedules, builds, settings (runs are in the
    run log: factory runlog). A repo the engine is behind says the rescue's last verdict (`rescue`).
    Only Temporal calls run on the event loop; git and file reads run in a thread."""
    scheduled = await schedule_views(client)
    by_id = {s.schedule_id: s for s in scheduled}
    names = await asyncio.to_thread(_departments)
    known = frozenset(d for d, _ in names)
    repos = await asyncio.to_thread(lambda: tuple(_repo_view(settings, entry, by_id, known)
                                                  for entry in settings.repos))
    said = await _rescue_verdict(client)
    repos = tuple(replace(r, problem=rescue.explain(r.problem, said.reason, said.verdict)) for r in repos)
    built = await builds(client)
    try:
        waiters, waiters_error = tuple(await build_waiters(client)), ""
    except RPCError as e:
        waiters, waiters_error = (), e.message
    return EngineSnapshot(
        settings=settings,
        repos=repos,
        schedules=tuple(scheduled),
        builds=tuple(built),
        current_build=next((b.build_id for b in built if b.current), None) or await asyncio.to_thread(install.current_build),
        department_names=names,
        build_waiters=waiters,
        build_waiters_error=waiters_error,
    )


# ---- actions ------------------------------------------------------------------------------------------------------

async def _schedule_state(client: Client, schedule_id: str) -> dict[str, Any]:
    if not schedule_id.startswith(schedules.PREFIX):
        raise OpError(f"{schedule_id}: not one of the engine's schedules")
    try:
        desc = await client.get_schedule_handle(schedule_id).describe()
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            raise OpError(f"{schedule_id}: no such schedule (it runs on events only, or reconcile has not run yet)") from e
        raise
    return {"paused": desc.schedule.state.paused, "note": desc.schedule.state.note or ""}


async def flow_schedule_ids(client: Client, repo: str, process: str) -> list[str]:
    """Every Temporal Schedule of a flow of the repo whose checkout is at `repo`."""
    root = str(Path(repo).expanduser().resolve())  # by the checkout: a broken repo's can still be paused or resumed
    views = {s.schedule_id: s for s in await schedule_views(client)}
    return [f.schedule.schedule_id for f in flow_schedules(root, views) if f.process == process]


async def pause(client: Client, settings: EngineSettings, schedule_id: str, note: str | None = None,
                who: Who = "cli") -> Change:
    """Pause a flow's schedule with a note."""
    before = await _schedule_state(client, schedule_id)
    note = note or "paused by hand"
    await client.get_schedule_handle(schedule_id).pause(note=note)
    return log_action(settings, who, "pause", schedule_id, before, {"paused": True, "note": note})


async def resume(client: Client, settings: EngineSettings, schedule_id: str, note: str | None = None,
                 who: Who = "cli") -> Change:
    before = await _schedule_state(client, schedule_id)
    note = note or "resumed by hand"
    await client.get_schedule_handle(schedule_id).unpause(note=note)
    handle = client.get_schedule_handle(schedule_id)
    if schedules.coalesced_in(client, (await handle.describe()).schedule):  # on again: it looks now, not at the next tick
        await handle.trigger()
    return log_action(settings, who, "resume", schedule_id, before, {"paused": False, "note": note})


async def ensure_namespace(client: Client, settings: EngineSettings) -> list[str]:
    """The namespace as the engine needs it, the one place that sets it: its retention as `retention_days` says, and
    the engine's search attributes (attributes.KEYS) registered. Idempotent: what already holds is left alone. Run when
    the worker starts (before any workflow is started with the attributes), by reconcile, and when a face changes
    the retention. What it changed, in words."""
    from google.protobuf.duration_pb2 import Duration
    from temporalio.api.enums.v1 import IndexedValueType
    from temporalio.api.namespace.v1 import NamespaceConfig
    from temporalio.api.operatorservice.v1 import AddSearchAttributesRequest, ListSearchAttributesRequest
    from temporalio.api.workflowservice.v1 import DescribeNamespaceRequest, UpdateNamespaceRequest

    from engine import attributes

    out = []
    want = timedelta(days=settings.retention_days)
    have = (await client.workflow_service.describe_namespace(DescribeNamespaceRequest(namespace=NAMESPACE))
            ).config.workflow_execution_retention_ttl.ToTimedelta()
    if have != want:
        await client.workflow_service.update_namespace(UpdateNamespaceRequest(
            namespace=NAMESPACE, config=NamespaceConfig(workflow_execution_retention_ttl=Duration(
                seconds=int(want.total_seconds())))))
        out.append(f"updated namespace {NAMESPACE}: history kept {settings.retention_days} days (was {have.days})")
    listed = await client.operator_service.list_search_attributes(ListSearchAttributesRequest(namespace=NAMESPACE))
    if missing := [k.name for k in attributes.KEYS if k.name not in listed.custom_attributes]:
        await client.operator_service.add_search_attributes(AddSearchAttributesRequest(
            namespace=NAMESPACE, search_attributes={n: IndexedValueType.INDEXED_VALUE_TYPE_KEYWORD for n in missing}))
        out.append(f"created search attributes {', '.join(missing)}")
    return out


async def reconcile(client: Client, settings: EngineSettings, who: Who = "cli") -> list[str]:
    from engine import backlog  # it builds on this module

    report = await ensure_namespace(client, settings)
    report += await schedules.reconcile(client, settings)
    report += await feeds.ensure(client, settings)  # a feed for every subject of every kind (a project's tasks, delivery)
    report += await move_upkeep(client)  # every run that can move goes onto the current build: none keeps an old one alive
    report += await keep_waits(client, settings)  # a workflow for every run that waits with none (previewed: reconcile_preview)
    report += await keep_pauses(client, settings)  # each pause mark equal to Temporal's pause
    report += await stray_waits(client)  # a FactoryWait the run log does not show: named, fixed by neither
    changed = [line for line in report if line.startswith(("created ", "updated ", "deleted ", "feed ", "moving ",
                                                           "opened ", "cleared ", "marked "))]
    if changed:
        log_action(settings, who, "reconcile", "schedules", None, changed)
    return report


async def set_current(client: Client, settings: EngineSettings, build: str, who: Who = "cli") -> Change:
    """Route new runs to `build` (Worker Deployment `factory-engine`); open runs stay on the build they started on
    until the next reconcile's `move_upkeep` moves those that can (a deploy reconciles once the build is current)."""
    resp = await client.workflow_service.set_worker_deployment_current_version(
        SetWorkerDeploymentCurrentVersionRequest(namespace=NAMESPACE, deployment_name=DEPLOYMENT, build_id=build)
    )
    before = resp.previous_deployment_version.build_id or None
    return log_action(settings, who, "set-current", DEPLOYMENT, before, build)


def set_unattended(settings: EngineSettings, on: bool, who: Who = "cli") -> Change:
    """The spend switch. Off holds every run at its next agent step (a session already running finishes); on, a
    held run goes on (`release_held` tells them at once; one the engine could not tell then, the upkeep pass tells:
    `tell_waiters`)."""
    before, after = install.set_setting("unattended", on)
    return log_action(settings, who, "spend", "unattended", before.get("unattended", EngineSettings.unattended),
                      after["unattended"])


async def _tell_held(client: Client) -> dict[str, str]:
    """Tell every run held for the spend switch that it is on: each reads it again and goes on. Which were told: their
    workflows, by run."""
    told = {}
    for run in factory_runlog.open_runs():
        if run.held != "spend" or not run.workflow:
            continue
        try:
            await client.get_workflow_handle(run.workflow).signal("spend_on")
            told[run.id] = run.workflow
        except RPCError as e:
            if e.status != RPCStatusCode.NOT_FOUND:
                raise
    return told


async def release_held(client: Client, settings: EngineSettings) -> list[str]:
    """The switch was turned on: tell every run held for it, and see each read it (its workflow's `recorded`). Says
    which."""
    told = await _tell_held(client)
    await fanout.gather(settings.at_once.temporal, (confirmed(client, workflow) for workflow in told.values()))
    return list(told)


async def tell_waiters(client: Client, settings: EngineSettings) -> list[str]:
    """The net for a signal a waiting run missed (the engine not answering when the switch turned on, a signal that
    failed, a limit raised): from the state alone, tell each run that would go on now. Runs held for the spend switch,
    while it is on; the runs waiting for a place in a project with one free, while the machine has one. With nothing
    missed, it tells nobody. The upkeep pass runs it (workflows/upkeep.py). Which were told."""
    told = list(await _tell_held(client)) if settings_mod.load().unattended else []
    now = await asyncio.to_thread(places, settings)
    if now.used < now.machine:
        free = {w.run for p in now.projects if p.waiting and (p.limit is None or len(p.holders) < p.limit)
                for w in p.waiting}
        if free:
            told += await flow_acts.place_free(client, free)
    return told


# ---- the fleet: the machines the factory runs on (engine/registry.py, docs/designs/fleet.md) ----------------------

def fleet(settings: EngineSettings) -> list[registry.Machine]:
    return registry.machines(settings)


def machine_report(m: registry.Machine, now: float) -> Any:
    """A machine's last report as a reading (engine.readings.Reading): its own time, stale past the `machine.report`
    reader's limit (silent). The one rule of a machine's silence: the Desk's fleet read and every page use it."""
    from engine.readings import READERS, Reading

    at = datetime.fromisoformat(m.reported_at).timestamp() if m.reported_at else None
    return Reading(m.report if at else None, at, "" if at else "it has never reported", now, READERS["machine.report"])


@dataclass(frozen=True)
class FleetNow:
    """The fleet as one read found it (the Desk's `fleet` read): every machine, and the ids of those silent as of the
    read (reported once, and not again within the reader's limit: `machine_report`). Silence comes with time alone and
    writes nothing, so the read carries it as a fact, with no words and no zone: the re-read at the reader's fresh
    finds a machine falling silent as a new version, and the page says it (pages.machine_state)."""

    machines: tuple[registry.Machine, ...]
    silent: tuple[str, ...]


def fleet_now(settings: EngineSettings, now: float) -> FleetNow:
    machines = tuple(fleet(settings))
    return FleetNow(machines, tuple(m.id for m in machines if machine_report(m, now).stale(now)))


def fleet_set(settings: EngineSettings, machine_id: str, label: str | None = None, roles: list[str] | None = None,
              who: Who = "cli") -> Change:
    """A machine's label or roles, the only facts about a machine that are chosen; logged like every change."""
    try:
        before, after = registry.set_machine(settings, machine_id, label, roles)
    except registry.RegistryError as e:
        raise OpError(str(e)) from e
    if before == after:  # nothing changed: nothing logged
        state = {"label": after.label, "roles": list(after.roles)}
        return Change(datetime.now(timezone.utc).isoformat(timespec="seconds"), who, "fleet-set", machine_id, state, state)
    return log_action(settings, who, "fleet-set", machine_id, {"label": before.label, "roles": list(before.roles)},
                      {"label": after.label, "roles": list(after.roles)})


def here(settings: EngineSettings) -> registry.Machine:
    """This machine, as the fleet names it."""
    return registry.here(settings)


def _git_root(path: Path) -> Path | None:
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=path, capture_output=True, text=True)
    return Path(out.stdout.strip()).resolve() if out.returncode == 0 else None


def _checked_add(path: str) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
    if not (path.startswith("~") or Path(path).is_absolute()):
        raise OpError(f"{path}: give the repo's absolute path or a ~/… path (a relative path depends on the directory "
                      "the command or the desk happens to run in)")
    root = Path(path).expanduser().resolve()
    if not root.is_dir() or _git_root(root) != root:
        raise OpError(f"{root} is not the top of a git checkout")
    _, name, _ = _committed(str(root), fetch=True)
    before, after = install.add_repos([path])
    return install.repo_entry(path), name, before, after


async def add_repo(client: Client, settings: EngineSettings, path: str, who: Who = "cli") -> RepoChange:
    """Add a repo whose default branch has a .factory.toml, then reconcile (its new schedules start paused)."""
    # git and the settings file in a thread: the desk's event loop serves other pages meanwhile
    entry, name, before, after = await asyncio.to_thread(_checked_add, path)
    report = await reconcile(client, replace(settings, repos=tuple(after.get("repos", ()))), who)
    change = log_action(settings, who, "add-repo", entry, before.get("repos", []), after.get("repos", []))
    return RepoChange(change, entry, name, report, unchanged=before == after)


async def remove_repo(client: Client, settings: EngineSettings, path: str, who: Who = "cli") -> RepoChange:
    """Remove a repo, then reconcile, which deletes its schedules. Its open runs finish; nothing new starts."""
    def checked() -> tuple[str, dict[str, Any], dict[str, Any]]:
        root = Path(path).expanduser().resolve()
        name = schedules.read_committed(root).project  # a deleted or broken checkout can still be removed
        try:
            before, after = install.remove_repo(path)
        except KeyError as e:
            raise OpError(e.args[0]) from e
        return name, before, after

    name, before, after = await asyncio.to_thread(checked)
    entry = next(r for r in before.get("repos", []) if r not in after.get("repos", []))
    report = await reconcile(client, replace(settings, repos=tuple(after.get("repos", ()))), who)
    change = log_action(settings, who, "remove-repo", entry, before.get("repos", []), after.get("repos", []))
    return RepoChange(change, entry, name, report, tuple(r for r in factory_runlog.open_runs() if r.project == name))


# ---- deploy (`factory engine upgrade` from the deploy source: sfactory/enginedeploy.py) ----------------------------

DeployPlan: TypeAlias = enginedeploy.Plan  # what the engine's own deploy is: one module, whoever starts it
DeployRun: TypeAlias = enginedeploy.Run
EXIT_MARK = enginedeploy.EXIT_MARK


def read_deploy(settings: EngineSettings, deploy_id: str) -> DeployRun | None:
    return enginedeploy.read(settings.state, deploy_id)


def recent_deploys(settings: EngineSettings) -> list[DeployRun]:
    """Every deploy, newest first: the Desk folds them (what needs you, then a glance)."""
    return list(enginedeploy.newest(settings.state))


def deploys_newest(settings: EngineSettings) -> Iterator[DeployRun]:
    """The deploys newest first, each read as it is reached: the API reads a page of them."""
    yield from enginedeploy.newest(settings.state)


def deploy_plan(settings: EngineSettings) -> DeployPlan | None:
    return enginedeploy.plan(settings.state)


def start_deploy(settings: EngineSettings, who: Who = "desk", commit: str | None = None) -> DeployRun:
    """Deploy the deploy source's `commit` (its newest when none is named), as a person's Deploy; logged as theirs."""
    try:
        run = enginedeploy.start(settings.state, commit)
    except enginedeploy.DeployError as e:
        raise OpError(str(e)) from None
    log_action(settings, who, "deploy", str(run.meta.get("source", "")), run.meta.get("commit"), run.commit)
    return run


# ---- each project's SDLC: its processes, a flow's steps and spend, settings changed by PR -------------------------

def window_since(days: int | None, now: datetime | None = None) -> datetime | None:
    """Where a view's window starts: `days` back from `now`; None (every record) when the person picked no window."""
    return None if days is None else (now or datetime.now(timezone.utc)) - timedelta(days=days)


@dataclass(frozen=True)
class TriggerReads:
    """A flow that decides at its trigger, over a window: how often it read, how many reads started a run, how many
    found nothing to do (the rest were refused at the start), and the last that found nothing."""
    looked: int = 0
    started: int = 0
    idle: int = 0
    last_at: str = ""
    last_said: str = ""


def _quoted(value: str) -> str:
    """A visibility query's string literal."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


async def trigger_reads_figure(client: Client, project_id: str, process: str, days: int | None = None) -> TriggerReads:
    """The reads a flow made at its trigger over the last `days`, counted in Temporal's visibility (attributes.READ,
    one execution each); no window: every read Temporal still holds, its retention (`retention_days`) the bound. A
    window is never half-counted while it is within retention: an execution that started at t >= now - retention
    closed at c >= t, so it is kept until c + retention >= now."""
    since = window_since(days)
    where = f"{attributes.PROJECT.name} = {_quoted(project_id)} AND {attributes.PROCESS.name} = {_quoted(process)}" + (
        f" AND StartTime >= {_quoted(since.isoformat())}" if since else "")
    counted = {end: (await client.count_workflows(f"{where} AND {attributes.READ.name} = {_quoted(end)}")).count
               for end in attributes.READ_ENDS}  # one count per way a read ends
    last_at, last_said = "", ""
    async for found in client.list_workflows(f"{where} AND {attributes.READ.name} = 'idle'", limit=1):
        last_at, last_said = found.start_time.isoformat(), str(await found.memo_value("read", ""))
    return TriggerReads(sum(counted.values()), counted["started"], counted["idle"], last_at, last_said)


@dataclass(frozen=True)
class FlowView:
    project_id: str = field(metadata={"says": "the project whose flow it is (\"\": the base flow, every project's)"})
    root: str = field(metadata={"says": "the project's checkout"})
    process: str = field(metadata={"says": "the flow's id"})
    name: str = field(metadata={"says": "the flow's name"})
    ref: str = field(metadata={"says": "where the steps were read: origin/<default>"})
    plan: list[dict[str, Any]] = field(metadata={
        "says": "each step in order: what it is, its settings, its spend and times, its latest reasons"})
    spend: dict[str, Any] = field(metadata={
        "says": "the flow's spend over the window: runs, tokens, cost, times (each figure's value and backing), lost"})
    models: tuple[str, ...] = field(metadata={"says": "the models its steps use"})
    stages: tuple[tuple[str, tuple[str, ...]], ...] = field(default=(), metadata={
        "says": "each stage in order: its name and its step ids"})
    triggers: tuple[dict[str, Any], ...] = field(default=(), metadata={
        "says": "what starts it: manual, a schedule's cron, an event's name"})
    limits: dict[str, Any] = field(default_factory=dict, metadata={"says": "the flow's own limits, e.g. budget_usd"})
    tools: tuple[tuple[str, ...], tuple[str, ...]] = field(default=((), ()), metadata={
        "says": "what its agents may use and may not use"})
    time_zone: str = field(default="UTC", metadata={"says": "what its schedules mean"})
    draft: tuple[Any, ...] = field(default=(), metadata={"says": "its unpublished changes, shown applied"})
    draft_error: str = field(default="", metadata={
        "says": "why the draft no longer applies to what is merged (\"\": it does)"})
    marks: dict[str, str] = field(default_factory=dict, metadata={
        "says": "each step the draft makes new, moves or changes, by step id"})
    templates: tuple[tuple[str, str, str], ...] = field(default=(), metadata={
        "says": "each template it can use: name, whose file (factory, overridden, project), purpose"})
    sources: tuple[tuple[str, str], ...] = field(default=(), metadata={
        "says": "each source a step can read: name and what it gives"})
    views: tuple[tuple[str, str, str, str], ...] = field(default=(), metadata={
        "says": "what a decision can show: id, name, group, what it does"})
    review_sets: tuple[tuple[str, str, tuple[str, ...], str], ...] = field(default=(), metadata={
        "says": "each set of views a decision can show: id, name, views, detail"})
    review: dict[str, Any] = field(default_factory=dict, metadata={
        "says": "what a decision shows by default (.factory.toml [review])"})
    calls: dict[str, str] = field(default_factory=dict, metadata={"says": "each flow it calls: id and name"})
    department: str = field(default="", metadata={"says": "its department, by name (\"\": none)"})
    home: str = field(default="", metadata={"says": "the project whose own flow this is (\"\": a library flow)"})
    used_by: tuple[tuple[str, str], ...] = field(default=(), metadata={
        "says": "the base flow: each readable project and how it has the flow"})
    call_homes: dict[str, str] = field(default_factory=dict, metadata={
        "says": "the base flow: each called flow's home (\"\": the library)"})
    editable: bool = field(default=True, metadata={"says": "whether it may be changed here"})
    days: int | None = field(default=None, metadata={
        "says": "the window its spend and figures count, in days (null: every run)"})
    trigger_read: str = field(default="", metadata={
        "says": "the step a flow that decides at its trigger reads first (\"\": none)"})
    trigger_reads: TriggerReads | None = field(default=None, metadata={
        "says": "what those reads found over the window: looked, started, idle, last_at, last_said (null: not read)"})
    raw: dict[str, Any] = field(default_factory=dict, metadata={
        "says": "the flow as its file writes it, its draft applied"})
    findings: dict[str, list[str]] = field(default_factory=dict, metadata={
        "says": "what `factory sdlc check` says of the flow as merged: errors, warnings"})  # sdlc.flow_findings
    live: bool = field(default=False, metadata={
        "says": "the project has moved: a change of its flows is one commit on the config branch, not a PR"})
    full_tests: str = field(default="", metadata={
        "says": "where this flow's changes have their full tests run (\"\": none)"})

    def title_of(self, flow_id: str) -> str:
        return self.calls.get(flow_id, flow_id)

    @property
    def base(self) -> bool:
        """The base flow, the one that applies to every project: read with no project, so it holds no spend, runs or
        draft, and its project-only parts are not shown."""
        return not self.project_id


def _engine_repo(settings: EngineSettings, project_id: str) -> Any:
    """A configured repo by its name, as its default branch has it (local reads only), whether or not its settings
    read (`problem`)."""
    for entry in settings.repos:
        repo = schedules.read_committed(Path(entry))  # another repo's problem is never this one's
        if repo.project == project_id:
            return repo
    raise OpError(f"{project_id} is not one of the engine's repos")


def _sdlc_repo(settings: EngineSettings, project_id: str) -> tuple[Path, Any]:
    """A configured repo by its name, with its config as its default branch has it (local reads only)."""
    repo = _engine_repo(settings, project_id)
    if repo.problem is not None:
        raise OpError(f"{project_id}: {repo.problem}")
    return repo.root, repo.cfg


# what wait_report answers, each key with its sentence (the `waits` read's answer)
WAITS_KEYS: tuple[tuple[str, str], ...] = (
    ("rows", "each flow and step: waits, median, longest, reminders, helped"),
    ("since", "where the window starts"), ("says", "the finding, in words"),
    ("settings", "the project's [waits] settings"))


def wait_report(settings: EngineSettings, project_id: str) -> dict[str, Any]:
    """The `waits` read: runlog.wait_report over the run log's window, with the project's `[waits]` settings (a gap
    of none: derived from past waits)."""
    _, cfg = _sdlc_repo(settings, project_id)
    since = datetime.now(timezone.utc) - timedelta(days=settings.retention_days)
    return {**factory_runlog.wait_report(project_id, since),
            "settings": {"remind": cfg.waits.remind, "remind_after_seconds": cfg.waits.remind_after_seconds}}


def repo_root(settings: EngineSettings, project_id: str) -> Path:
    return _sdlc_repo(settings, project_id)[0]


def settings_live(settings: EngineSettings, project_id: str, fields: dict[str, str]) -> bool:
    """Whether a settings form's change is live (one commit on the config branch): the project has moved and every
    setting it names is the factory's (confighome)."""
    homes = {factory_confighome.home(tuple(n.split("."))) for n in fields}
    return moved(settings, project_id) and homes == {factory_confighome.FACTORY}


def moved(settings: EngineSettings, project_id: str) -> bool:
    """Whether the project has a config branch (as last fetched): how the factory works on it, its flows among it,
    changes there live, and no longer by a PR."""
    root, cfg = _sdlc_repo(settings, project_id)
    return bool(config.revision(root, cfg.default_branch).config)


def flow_usage(settings: EngineSettings, project_id: str, days: int | None = None,
               kept: Any = None) -> factory_flow.Usage:
    """What a project's flows' spend is worked out from, every turn or those in the last `days`: the slow read (the
    usage store), which the Desk keeps and refreshes behind its pages, one per project and window, shared by all its
    flows; staged by the flows as merged, since that is what ran. `kept`: what this reader read last (usage.Kept)."""
    root, cfg = _sdlc_repo(settings, project_id)
    ref = f"origin/{cfg.default_branch}"
    try:
        with factory_flow.at_ref(root, config.revision(root, cfg.default_branch)) as project:
            return factory_flow.usage(project, window_since(days), kept)
    except factory_flow.FlowError as e:
        raise OpError(str(e)) from e


def ruler(settings: EngineSettings, project_id: str, since: datetime | None, until: datetime | None = None,
          process: str = "") -> dict[str, Any]:
    """The ruler (sfactory/flow.py `ruler`, the same as `factory sdlc ruler`) over the project's flows as merged."""
    root, cfg = _sdlc_repo(settings, project_id)
    ref = f"origin/{cfg.default_branch}"
    try:
        with factory_flow.at_ref(root, config.revision(root, cfg.default_branch)) as project:
            if process and process not in project.processes:
                raise OpError(f"{project_id} has no process {process} on {ref}")
            measured: dict[str, Any] = factory_flow.ruler(project, root, since, until, process)
            return measured
    except factory_flow.FlowError as e:
        raise OpError(str(e)) from e


def run_lost(settings: EngineSettings, run: Any) -> dict[str, Any] | None:
    """Where a run's machine time was lost (sfactory/flow.py `run_account`) over its project's flow as merged; None
    when its project or flow can't be read here (the run's page and read then say nothing of it)."""
    try:
        root, cfg = _sdlc_repo(settings, run.project)
        with factory_flow.at_ref(root, config.revision(Path(root), cfg.default_branch)) as project:
            if run.process not in project.processes:
                return None
            found: dict[str, Any] = factory_flow.run_account(project, run)
            return found
    except (OpError, factory_flow.FlowError):
        return None


def limits(settings: EngineSettings, project_id: str) -> Any:
    """The line's limits now (sfactory/limits.py `read`, what dispatch holds by and support reports): each of the
    ruler's numbers over the window against its limit, and which are crossed."""
    root, cfg = _sdlc_repo(settings, project_id)
    try:
        with factory_flow.at_ref(root, config.revision(Path(root), cfg.default_branch)) as project:
            return factory_limits.read(project)
    except factory_flow.FlowError as e:
        raise OpError(str(e)) from e


# what landing answers, each key with its sentence (the `landing` read's answer)
LANDING_KEYS: tuple[tuple[str, str], ...] = (
    ("held", "whether the lane holds, and why"), ("since", "since when it holds"),
    ("queue", "the changes in it, in their order"),
    ("recent", "this page of the changes that left it, newest first: each with its state and why (landed, put out with "
               "the reason and the failed log, the rollout that carries it)"),
    ("refused_drops", "the names whose drop the CI system refused for good, each with `words`: what it is and what "
                      "ends it"))


def landing(settings: EngineSettings, project_id: str, page: tuple[int, int] | None = None) -> dict[str, Any]:
    """The lane onto the default branch now (sfactory/merge/queue.py, the record the landing flow keeps): whether it
    holds and why, the changes in it in their order, and every one that left it, newest first, each with its state and
    why; `page` (where it starts, how many): only those, read through the lane's index (the API pages them); and the
    names whose drop the CI system refused for good (`refused_drops`: what the full tests' starts left, which stays,
    kept in the CI port's memory, ci/control.py, each with the sentence every face shows, merge/lane.py
    `refused_words`)."""
    _sdlc_repo(settings, project_id)  # one of the engine's projects
    held, since = lane_queue.held(project_id)

    def shown(e: Any) -> dict[str, Any]:  # a put-out change's log is kept as its excerpt (`[logs] excerpt_lines`)
        return asdict(e)

    done = tuple(s for s in lane_queue.STATES if s not in lane_queue.WAITING)
    return {"held": held, "since": since, "queue": [shown(e) for e in lane_queue.waiting(project_id)],
            "recent": [shown(e) for e in lane_queue.entries(project_id, done, newest_first=True,
                                                            **({"offset": page[0], "limit": page[1]} if page else {}))],
            "refused_drops": [{"name": n, "reason": r, "since": at, "words": merge_lane.refused_words(n, r)}
                              for n, (r, at) in factory_ci.refused_drops(project_id).items()]}


def flow_view(settings: EngineSettings, project_id: str, process: str, with_draft: bool = True,
              usage: factory_flow.Usage | None = None, with_spend: bool = True, base: bool = False,
              days: int | None = None) -> FlowView:
    """A process as its default branch defines it, with its draft applied when it has one: its steps in order, with
    their settings, and each step's tokens and cost, every run's or over the last `days` (sfactory/flow.py, the same
    as `factory sdlc show --spend`), worked out from `usage` (read here when not given, over the same window). `with_spend=False` is the
    flow's shape alone (`spend` empty), for a change that only needs to check it. `base=True` is the base flow,
    attributed to no project, with no draft and no spend: with no `project_id` the library's definition
    (`at_library`); with one, that project's own flow as committed."""
    if base:
        with_draft = with_spend = False
    source: Any
    root: Path | str
    live = False
    if base and not project_id:
        root, ref, source = "", "the library", factory_flow.at_library()
    else:
        root, cfg = _sdlc_repo(settings, project_id)
        rev = config.revision(Path(root), cfg.default_branch)
        ref, live = f"origin/{cfg.default_branch}", bool(rev.config)
        source = factory_flow.at_ref(root, rev)
    since = window_since(days)
    draft_done: tuple[Any, ...] = ()
    draft_error = ""
    names = dict(_departments())  # once per read: the page shows the department by its name
    known = frozenset(names)
    try:
        with source as project:
            if process not in project.processes:
                raise OpError(f"{project_id} has no process {process} on {ref}" if project_id
                              else f"the library has no flow {process}")
            ops = draft_ops(settings, project_id, process) if with_draft else []
            if ops:
                try:
                    changed, done = factory_flow.preview(project, process, ops)
                    project.processes[process], draft_done = changed, tuple(done)
                except factory_flow.FlowError as e:
                    draft_error = str(e)
            plan = factory_flow.plan(project, process)
            spend = factory_flow.project_spend(project, process, since, usage) if with_spend else {}
            models = tuple(project.catalog.models)
            name = str(project.processes[process].get("name", process))
            proc = project.processes[process]
            raw = copy.deepcopy(proc)
            stages = tuple((name, tuple(ids)) for name, ids in
                           factory_sdlc.stages(factory_sdlc.process_steps(project, process, proc)["steps"]))
            calls = _call_names(project, plan)
            department = names.get(factory_flowlib.department(process, proc, known), "")
            triggers = tuple(t for t in project.processes[process].get("triggers", []) if isinstance(t, dict))
            limits = dict(project.processes[process].get("limits", {}))
            tools = (tuple(project.cfg.agent_allowed_tools), tuple(project.cfg.agent_disallowed_tools))
            templates = tuple((t.name, t.source, t.purpose) for t in factory_templates.available(project.dir).values())
            views = tuple((vid, v["name"], v["group"], v["does"]) for vid, v in project.catalog.views.items())
            review_sets = tuple((sid, r["name"], tuple(r["views"]), r["detail"])
                                for sid, r in project.catalog.review_sets.items())
            review = {k: v for k, v in vars(project.cfg.review).items() if v}
            findings = factory_sdlc.flow_findings(project.cfg, process) if root else {}  # the library has no checkout
            trigger_read = str((factory_sdlc.trigger_read(project, process) or {}).get("id", ""))
            full_tests = factory_ci_fulltests.flow_sentence(project, factory_ci_fulltests.places(project), process)
    except factory_flow.FlowError as e:
        raise OpError(str(e)) from e
    marks: dict[str, str] = {}
    for d in draft_done:
        if isinstance(d.op, factory_flow.Insert):
            marks[str(d.op.step.get("id"))] = "new"
        elif isinstance(d.op, factory_flow.Move):
            marks.setdefault(d.op.step, "moved")
        elif isinstance(d.op, factory_flow.Change) and d.op.step:
            marks.setdefault(d.op.step, "changed")
    return FlowView("" if base else project_id, str(root), process, name, ref, plan, spend, models, stages, triggers,
                    limits, tools, settings.time_zone, draft_done, draft_error, marks, templates,
                    tuple((n, src.does) for n, src in factory_sources.SOURCES.items()), views, review_sets, review,
                    calls, department, editable=not base,
                    days=days, trigger_read=trigger_read, raw=raw, findings=findings, live=live,
                    full_tests=full_tests)


async def with_reads(client: Client, view: FlowView) -> FlowView:
    """A project's flow that decides at its trigger, with what its reads found over its window
    (`trigger_reads_figure`); any other as it is."""
    if not view.trigger_read or not view.project_id:
        return view
    return replace(view, trigger_reads=await trigger_reads_figure(client, view.project_id, view.process, view.days))


def base_flow_view(settings: EngineSettings, view: FlowsView, entry: factory_flowlib.Entry) -> FlowView:
    """The base flow of a Flows entry, for its page and the API: a library flow from the library, a project's own at its
    home. An unreadable home or a flow that can't be drawn raises `OpError` in the page's words: never a failed page."""
    if entry.home and entry.home not in view.roots:
        raise OpError(f"{entry.home} can't be read")
    try:
        flow = flow_view(settings, entry.home, entry.id, base=True)
    except OpError:
        raise
    except Exception as e:  # noqa: BLE001 — the factory's own words, shown on the page
        raise OpError(str(e)[:200]) from e
    known = {(x.home, x.id) for x in view.entries}
    homes = {fid: entry.home if (entry.home, fid) in known else "" for fid in flow.calls}
    return replace(flow, home=entry.home, call_homes=homes,
                   used_by=tuple((u.project, u.how) for u in entry.uses if u.project in view.roots))


# ---- the figures behind a flow's timing: the tasks that set out to move one, and the runs a figure counts -----------

@dataclass(frozen=True)
class GoalView:
    """A task that sets out to move a figure of this flow, and the figure now."""
    key: str
    title: str
    url: str
    goal: factory_goals.Goal
    step_name: str
    now: float | None


def _tracks(body: str, process: str) -> bool:
    """A task body whose `[figure]` block names this flow, read as plain text: a block that cannot be parsed is still
    reported on the flow it names."""
    return re.search(rf'^\s*flow\s*=\s*["\']{re.escape(process)}["\']', body or "", re.M) is not None


def flow_goals(settings: EngineSettings, view: FlowView,
               now: datetime | None = None) -> tuple[tuple[GoalView, ...], tuple[str, ...]]:
    """(the goals of this flow's tasks, a note for each task whose [figure] block cannot be used). Read from the
    tasks projection (`TaskStore.tasks`), tasks not dropped; the figure now is `Metric.value` of the flow's times
    (`view.spend`, read over the window counted back from `now` when the view was read)."""
    del now  # the window is the view's: its spend was read for it
    if view.base or not view.spend:
        return (), ()
    times = view.spend.get("times") or factory_flowstats.FlowTimes()
    names = {e["id"]: e["name"] for e in view.plan}
    rows: list[GoalView] = []
    unusable: list[str] = []
    store = factory_tasks_store.TaskStore()
    for task in store.tasks(view.project_id, ("open", "approved", "in_progress", "done")):
        try:
            goal = factory_goals.parse(task.body)
        except factory_goals.GoalError as err:
            if _tracks(task.body, view.process):
                unusable.append(f"#{task.key} {task.title}: {err}")
            continue
        if goal is None or goal.flow != view.process:
            continue
        metric = factory_flowstats.BY_KEY[goal.metric]
        level = times.steps.get(goal.step) if goal.step else times
        url = task.url or "/backlog?" + urlencode({"project": view.project_id, "task": task.key})
        rows.append(GoalView(task.key, task.title, url, goal, names.get(goal.step, goal.step),
                             metric.value(level) if level is not None else None))
    return tuple(rows), tuple(unusable)


def _measured(settings: EngineSettings, project_id: str, process: str, since: datetime | None
              ) -> tuple[list[Any], Any, dict[str, str]]:
    """One project's runs of a flow over the window, their figures, and the flow's step names (as merged)."""
    root, cfg = _sdlc_repo(settings, project_id)
    try:
        with factory_flow.at_ref(root, config.revision(Path(root), cfg.default_branch)) as project:
            if process not in project.processes:
                raise OpError(f"{project_id} has no process {process}")
            entries = factory_flow.plan(project, process)
    except factory_flow.FlowError as e:
        raise OpError(str(e)) from e
    runs = factory_runlog.runs(project_id, process, since)
    reasons = factory_runlog.endings_of(runs)
    times = factory_flowstats.measure(runs, {e["id"]: e["kind"] for e in entries}, reasons)
    return runs, times, {e["id"]: e["name"] for e in entries}


def runs_behind(settings: EngineSettings, process: str, figure: str, step: str = "", project: str = "",
                home: str | None = None, now: datetime | None = None, days: int | None = None
                ) -> tuple[factory_flowstats.Metric, list[factory_runlog.Run], Any, str]:
    """(the figure, the runs behind it newest first, its times, the step's name). `project`: that project's runs of the
    flow (a flow page's figure). `home`: every project the catalogue flow (home, process) is used by
    (`FlowsView.entries[].uses`; "" is the library's), each measured and summed with `FlowTimes.__add__` as
    `flows_figures` sums the list row, so the runs listed are exactly the ones the row's figure counts; each run keeps
    its own project for its link. OpError for an unknown figure, neither or both of `project` and `home`, or a step
    figure with no step (and the reverse). `days`: the window the figure was counted over (None: every run); `now`:
    the clock it is counted back from, fixed by tests as in `flows_figures`."""
    metric = factory_flowstats.BY_KEY.get(figure)
    if metric is None:
        raise OpError(f"no figure {figure!r}: one of {', '.join(factory_flowstats.BY_KEY)}")
    if bool(project) == (home is not None):
        raise OpError("a figure's runs are of one project or of a catalogue flow's: give one of project or home")
    if metric.step and not step:
        raise OpError(f"{metric.label} is a figure of a step: name the step")
    if step and not metric.step:
        raise OpError(f"{metric.label} is a figure of the whole flow: name no step")
    since = window_since(days, now)
    if project:
        projects = [project]
    else:
        view = flows_view(settings)
        entry = next((x for x in view.entries if x.home == home and x.id == process), None)
        if entry is None:
            raise OpError(f"no flow {process} in the catalogue")
        projects = [u.project for u in entry.uses if u.project in view.roots]
    runs: list[Any] = []
    times = factory_flowstats.FlowTimes()
    names: dict[str, str] = {}
    for p in projects:
        got, measured, named = _measured(settings, p, process, since)
        runs += got
        times += measured
        names = {**named, **names}
    if step and step not in times.kinds:
        raise OpError(f"{process} has no step {step}")
    level = times.steps.get(step, factory_flowstats.StepTimes()) if step else times
    return metric, factory_flowstats.runs_behind(metric, runs, step, level), level, names.get(step, step)


# What a person controls on a step and on a flow, and how each is asked: only settings an executor applies today
# (autonomy, tools and outputs wait for theirs, D-28). The Desk renders these; a form's answer becomes Changes.

@dataclass(frozen=True)
class Field:
    key: str  # a step setting, or a flow setting (flow.PROCESS_SETTINGS, schedule.<n>)
    label: str
    widget: Literal["choice", "number", "text", "longtext", "list", "value"]  # list: names, comma-separated;
    # value: any value as the flow file has it, JSON or plain text (flow.parse_value)
    help: str = ""
    unit: str = ""
    options: tuple[tuple[str, str], ...] = ()  # (form value, words); "" = the default


MAKES = Field("makes", "Must make", "list", "Files it must keep, comma-separated, e.g. notes.md: a run that ends "
              "without one fails, and later steps can be given them.")
MODEL_HELP = "Opus: deepest, costliest · Sonnet: everyday · Haiku: fastest, cheapest"


# A step's keys that change by an op of their own on the Desk and the API, not a field (form_changes, form_ops)
STEP_BY_OP = {"inputs": "set-input and remove-input", "before": "add-action and remove-action",
              "after": "add-action and remove-action", "review": "set-review",
              "stage": "split-stage, rename-stage, merge-stage and move"}
VALUE_HELP = "As the flow file has it: JSON (a list, a table, true, a number) or plain text. Empty: its default."


def more_fields(view: FlowView, entry: dict[str, Any] | None) -> list[Field]:
    """Every other key of the step (sdlc's for its kind, and flow.STEP_SETTINGS) or of the flow (flow.FLOW_SETTINGS),
    each as its value: all but those with a field of their own (step_fields, flow_fields), those an op of its own
    changes (STEP_BY_OP), those no change sets (flow.STEP_FIXED) and retired ones (sdlc.RETIRED_SETTINGS)."""
    if entry is None:
        own = {f.key for f in flow_fields(view)}
        return [Field(k, k, "value", VALUE_HELP) for k in factory_flow.FLOW_SETTINGS if k not in own]
    keys = (factory_sdlc.KIND_SETTINGS.get(entry["kind"], frozenset()) | set(factory_flow.STEP_SETTINGS)) - {
        f.key for f in step_fields(view, entry)} - STEP_BY_OP.keys() - factory_flow.STEP_FIXED.keys() - (
        factory_sdlc.RETIRED_SETTINGS.keys())
    return [Field(k, k, "value", VALUE_HELP) for k in sorted(keys)]


def step_fields(view: FlowView, entry: dict[str, Any]) -> list[Field]:
    kind, out = entry["kind"], []
    if kind == "agent":
        held = entry["settings"].get("model", {})
        # "" = the step names none: its block's model, else the catalog's, else the agent's own
        said = held.get("value") or "the agent's own"
        unset = f"Its default ({said})" if held.get("from") == "block" else f"Default ({said})"
        out.append(Field("model", "Runs on", "choice", MODEL_HELP,
                         options=(("", unset), *((m, m.capitalize()) for m in view.models))))
        out.append(Field("description", "Name", "text"))
        out.append(Field("instructions", "Extra instructions", "longtext",
                         "Added after what the skill is asked, e.g. “keep the PR under 400 lines”."))
        out.append(MAKES)
        return out
    elif kind == "script":
        earlier = [x for x in view.plan[:[x["id"] for x in view.plan].index(entry["id"])] if x["kind"] != "human"]
        out.append(Field("on_fail", "If it fails", "choice", options=(
            ("stop", "Stop the flow there"), ("continue", "Note it and go on"),
            *((f"back:{x['id']}", f"Go back to {x['name']}") for x in earlier))))
        out.append(Field("announce", "Announce when done", "text",
                         "An event, e.g. release.published: every flow that starts on it runs once this step is ok. "
                         "Only the engine delivers events."))
        out.append(MAKES)
    elif kind == "human":
        out.append(Field("asks", "Asks you", "choice", options=(
            ("always", "Every time"), ("until-trusted", "Until you trust it"), ("never", "Never: it approves itself"))))
    out.append(Field("description", "Name", "text"))
    return out


def flow_fields(view: FlowView) -> list[Field]:
    out = [Field(f"schedule.{n}", "Schedule", "text",
                 f"Five cron fields in {view.time_zone}, e.g. 0 6 * * 1 = Mondays 06:00.")
           for n, _ in enumerate(factory_flow.schedule_triggers(view.triggers))]
    out.append(Field("limits.budget_usd", "Cost cap per run", "number",
                     "A run stops before its next agent step once it has spent this much.", "$"))
    return out


def field_now(view: FlowView, entry: dict[str, Any] | None, f: Field) -> tuple[str, str]:
    """(the form's value now, where it comes from: "" when set here, else "default")."""
    if f.widget == "value":
        if entry is None:
            return (_as_written(view.raw[f.key]) if f.key in view.raw else ""), ""
        mine = _raw_step(view, entry["id"])
        if f.key in mine:
            return _as_written(mine[f.key]), ""
        held = entry["settings"].get(f.key, {})
        return ("" if held.get("value") in (None, "", [], {}) else _as_written(held["value"])), "default"
    if entry is None:
        if f.key.startswith("schedule."):
            return str(factory_flow.schedule_triggers(view.triggers)[int(f.key.split(".")[1])]["schedule"]), ""
        if f.key.startswith("limits."):
            value = view.limits.get(f.key.split(".")[1])
            return ("" if value is None else f"{value:g}" if isinstance(value, float) else str(value)), ""
        return "", ""
    if f.key == "description":
        return entry["name"], ""
    held = entry["settings"].get(f.key, {})
    value, source = held.get("value"), "" if held.get("from") == "step" else "default"
    if f.key == "on_fail":
        return (f"back:{value['back_to']}" if isinstance(value, dict) else str(value or "stop")), source
    if f.key == "model" and source:
        return "", source  # the default option says which
    if f.widget == "list":
        return ", ".join(value or []), source
    return ("" if value in (None, "", [], {}) else str(value)), source


def _as_written(value: Any) -> str:
    """A value as its field shows it: text as it is, the rest as JSON (flow.parse_value reads it back)."""
    return value if isinstance(value, str) else json.dumps(value)


def _raw_step(view: FlowView, step: str) -> dict[str, Any]:
    """The step as the flow file writes it ({} for a step a called flow brings, which its own flow sets)."""
    try:
        return factory_flow._find(view.raw, step) if view.raw else {}
    except factory_flow.FlowError:
        return {}


def _number(f: Field, raw: str) -> int | float | None:
    if not raw.strip():
        return None
    try:
        value = float(raw) if f.unit == "$" else int(raw)
    except ValueError:
        raise OpError(f"{f.label}: give a number") from None
    if value <= 0:
        raise OpError(f"{f.label}: more than 0")
    return value


def form_changes(view: FlowView, step: str, form: dict[str, str]) -> list[Any]:
    """The Changes a settings form (fields `f.<key>`) or an action form (`op`) asks for; unchanged fields drop out."""
    Change = factory_flow.Change
    entry = next((e for e in view.plan if e["id"] == step), None) if step else None
    if step and entry is None:
        raise OpError(f"{view.process} has no step {step}")
    if form.get("op") == "set-review":
        if entry is None or entry["kind"] != "human":
            raise OpError("what you see is set on a You decide step")
        return [Change(step, "review", review_change(view, entry, form) or None)]
    if form.get("op") in ("set-input", "remove-input"):
        if entry is None or entry["kind"] not in ("agent", "script"):
            raise OpError("inputs are given to an agent or a script step")
        return [Change(step, "inputs", input_change(view, entry, form) or None)]
    if form.get("op") in ("add-action", "remove-action"):
        if entry is None or entry["kind"] != "agent":
            raise OpError("actions run around an agent step")
        phase = form.get("phase", "")
        if phase not in ("before", "after"):
            raise OpError("an action runs before or after the step")
        actions = [dict(a) for a in entry.get(phase) or []]
        if form["op"] == "remove-action":
            try:
                actions.pop(int(form.get("index", "")))
            except (ValueError, IndexError):
                raise OpError("no such action") from None
        else:
            name, command = form.get("name", "").strip(), form.get("command", "").strip()
            if not name or not command:
                raise OpError("give the check a name and a command (or a script in the repo)")
            action: dict[str, Any] = ({"script": command} if form.get("how") == "script" else {"run": command})
            action = {"name": name, **action}
            if form.get("blocking") == "no":
                action["blocking"] = False
            if form.get("timeout", "").strip():
                action["timeout_seconds"] = _number(Field("timeout", "Timeout", "number"), form["timeout"])
            actions.append(action)
        return [Change(step, phase, actions or None)]
    out = []
    if "f.trusted_since" in form:  # Trust it… (D-7): only a step that asks until trusted, and isn't trusted yet
        if (entry is None or entry["kind"] != "human" or entry.get("asks") != "until-trusted"
                or (entry.get("trusted_since") and not entry.get("trust_lost"))):
            raise OpError("only a step that asks until trusted, and isn't trusted now, can be trusted")
        out.append(Change(step, "trusted_since", form["f.trusted_since"]))
    for f in [*(step_fields(view, entry) if entry is not None else flow_fields(view)), *more_fields(view, entry)]:
        raw = form.get(f"f.{f.key}")
        if raw is None or raw == field_now(view, entry, f)[0]:
            continue
        value: Any
        if f.widget == "number":
            value = _number(f, raw)
        elif f.widget == "choice":
            if raw not in {v for v, _ in f.options}:
                raise OpError(f"{f.label}: not one of the choices")
            value = {"own": True, "conversation": False, "yes": True, "no": False}.get(raw, raw or None)
        elif f.widget == "list":
            value = [x.strip() for x in raw.split(",") if x.strip()] or None
        elif f.widget == "value":
            value = factory_flow.parse_value(raw.strip()) if raw.strip() else None
        else:
            value = raw.strip() or None
        if f.key == "on_fail":
            if raw.startswith("back:"):
                out.append(Change(step, "on_fail", {"back_to": raw.split(":", 1)[1]}))
            else:
                out.append(Change(step, "on_fail", raw))
        elif f.key.startswith("schedule.") and value is None:
            raise OpError("give the schedule as five cron fields, or pause it instead")
        else:
            out.append(Change(step, f.key, value))
    if not out:
        raise OpError("nothing changes")
    return out


def earlier_steps(view: FlowView, entry: dict[str, Any]) -> list[dict[str, Any]]:
    """The plan entries before `entry` whose files it may be given (`sdlc.preceding`): a side step's only to a step of
    its own side path. The Desk's one reader of "earlier" (the inputs picker, the review-files picker and its save)."""
    ids = [x["id"] for x in view.plan]
    if entry["id"] not in ids:
        return []
    before = set(factory_sdlc.preceding(ids, {x["id"] for x in view.plan if x.get("side")}, entry["id"]))
    return [x for x in view.plan if x["id"] in before]


def input_choices(view: FlowView, entry: dict[str, Any]) -> list[tuple[str, str, str]]:
    """What a step can be given, as (form value, words, group): files earlier steps make (`earlier_steps`),
    templates, sources, a repo path, plain text. Nobody types an address the factory can list."""
    earlier = earlier_steps(view, entry)
    out = [(f"file:{x['id']}:{m}", f"📄 {m} from {x['name']}", "A file an earlier step makes")
           for x in earlier for m in x.get("makes") or []]
    words = {"factory": "factory", "overridden": "overridden here", "project": "this project's"}
    out += [(f"template:{n}", f"{n} ({words.get(src, src)})", "A template") for n, src, _ in view.templates]
    out += [(f"source:{n}", f"{n}: {does}", "A source") for n, does in view.sources]
    out += [("path", "A file in the repo (give its path)", "Other"), ("text", "Text (give it)", "Other")]
    return out


def input_change(view: FlowView, entry: dict[str, Any], form: dict[str, str]) -> dict[str, Any]:
    """The step's inputs with one set (a pick from `input_choices`, a path or text) or removed."""
    inputs = dict(entry.get("inputs") or {})
    name = form.get("name", "").strip().lower().replace("-", "_").replace(" ", "_")
    if not factory_sdlc.INPUT.fullmatch(name):
        raise OpError("give the input a name: lowercase letters, digits and _, e.g. notes")
    if form.get("op") == "remove-input":
        if inputs.pop(name, None) is None:
            raise OpError(f"the step has no input {name}")
        return inputs
    declared = (entry.get("declares") or {}).get(name)
    if declared is not None:  # its block offers the values: the ticks (several) or the pick (one), nothing typed
        offered = [v for v, _ in declared["choices"]]
        picked = [v for v in offered if form.get(f"pick.{v}")] if declared["many"] else [form.get("pick", "")]
        if not picked or not set(picked) <= set(offered):
            raise OpError(f"pick {'one or more' if declared['many'] else 'one'} of: {', '.join(offered)}")
        if clash := factory_sdlc.together_problems(declared.get("fact", ""), picked):
            raise OpError("; ".join(clash))
        inputs[name] = " ".join(picked)
        return inputs
    pick, value = form.get("pick", ""), form.get("value", "").strip()
    if pick not in {v for v, _, _ in input_choices(view, entry)}:
        raise OpError("pick what the input is from the list")
    kind, _, rest = pick.partition(":")
    if kind == "file":
        step_id, _, file = rest.partition(":")
        inputs[name] = {"from": step_id, "file": file}
    elif kind in ("template", "source"):
        inputs[name] = {kind: rest}
    elif not value:
        raise OpError("give the path in the repo" if kind == "path" else "give the text")
    else:
        inputs[name] = {"path": value} if kind == "path" else value
    return inputs


def review_change(view: FlowView, entry: dict[str, Any], form: dict[str, str]) -> dict[str, Any]:
    """The decision's `review` from the panel's form: a starting set, and only what differs from it."""
    sets = {sid: (views, detail) for sid, _, views, detail in view.review_sets}
    sid = form.get("set", "")
    if sid not in sets:
        raise OpError("pick a starting set from the list")
    out: dict[str, Any] = {"set": sid}
    views = [vid for vid, *_ in view.views if form.get(f"view-{vid}") == "on"]
    if views and views != [v for v in (vid for vid, *_ in view.views) if v in sets[sid][0]]:
        out["views"] = views
    if form.get("detail") in ("short", "everything") and form["detail"] != sets[sid][1]:
        out["detail"] = form["detail"]
    made = {f"{x['id']}:{m}": x["id"] for x in earlier_steps(view, entry) for m in x.get("makes") or []}
    files = [{"from": made[k], "file": k.split(":", 1)[1]} for k in made if form.get(f"file-{k}") == "on"]
    if files:
        out["files"] = files
    if form.get("form"):
        if form["form"] not in {n for n, _, _ in view.templates}:
            raise OpError("pick the form from the templates")
        out["form"] = form["form"]
    return out


# How each input form reads; keyed by `sdlc.INPUT_FORMS`, which `closed.covering` holds it to.
_WORDS: dict[str, Callable[[Any, dict[str, str]], str]] = factory_closed.covering("ops._WORDS", factory_sdlc.INPUT_FORMS, {
    "text": lambda item, names: f"the text “{item}”",
    "from": lambda item, names: f"📄 {item['file']} from {names.get(item['from'], item['from'])}",
    "data": lambda item, names: f"the run's {item['data']}" + (f", else “{item['default']}”" if item.get("default") else ""),
    "decision": lambda item, names: f"the person's answer at {names.get(item['decision'], item['decision'])}",
    "template": lambda item, names: f"template {item['template']}",
    "source": lambda item, names: f"source {item['source']}",
    "path": lambda item, names: f"repo file {item['path']}",
    "images": lambda item, names: "the images the person added when starting it",
})


def input_words(item: Any, names: dict[str, str]) -> str:
    """One input in words: "📄 notes.md from Write the notes", "template release-notes", "the text: users"."""
    return _WORDS[factory_sdlc.input_kind(item)](item, names)



@dataclass(frozen=True)
class ChangePreview:
    rows: tuple[tuple[str, str, str], ...]  # (what, now, after) in words
    light: bool  # settings only: the project's SDLC check is enough to land it (sdlc diff, F-62)
    changes: tuple[Any, ...]  # flow.Change


def _value_words(value: Any, key: str = "") -> str:
    if value is None:
        return ("none" if key in ("instructions", "before", "after", "stage") else
                "its default" if key == "model" else "default")
    if key == "model":
        return str(value).capitalize()
    if key == "review" and isinstance(value, dict):
        parts = [f"set {value['set']}"] if value.get("set") else []
        parts += [f"views {', '.join(value['views'])}"] if value.get("views") else []
        parts += [f"{value['detail']}"] if value.get("detail") else []
        parts += [f"files {', '.join(f['file'] for f in value.get('files', []))}"] if value.get("files") else []
        parts += [f"form {value['form']}"] if value.get("form") else []
        return "; ".join(parts) or "the project's default"
    if key == "inputs" and isinstance(value, dict):
        return "; ".join(f"{n}: {input_words(v, {})}" for n, v in value.items()) or "none"
    if key == "on_fail":
        if isinstance(value, dict):
            return f"back to {value.get('back_to')}, once for each cause"
        return {"stop": "stop the flow", "continue": "note it and go on"}.get(str(value), str(value))
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return ", ".join(value) or "none"
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return "; ".join(str(a.get("name", "")) for a in value)
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    if isinstance(value, dict):
        return ", ".join(f"{k} {v}" for k, v in value.items())
    return str(value)


def preview_change(settings: EngineSettings, project_id: str, process: str, step: str,
                   form: dict[str, str]) -> ChangePreview:
    """What the form would change, validated as the project's check would; nothing is written."""
    view = flow_view(settings, project_id, process, with_draft=False, with_spend=False)
    changes = form_changes(view, step, form)
    root, cfg = _sdlc_repo(settings, project_id)
    try:
        with factory_flow.at_ref(root, config.revision(root, cfg.default_branch)) as project:
            _, done = factory_flow.preview(project, process, changes)
    except factory_flow.FlowError as e:
        raise OpError(str(e)) from e
    labels = {f.key: f.label for f in (step_fields(view, next(e for e in view.plan if e["id"] == step))
                                       if step else flow_fields(view))}
    return change_preview(view, done, labels)


CHANGE_LABELS = {"before": "Checks before it", "after": "Checks after it", "on_fail": "On failure", "stage": "Stage",
                 "model": "Runs on", "instructions": "Extra instructions",
                 "description": "Name", "asks": "Asks you", "announce": "Announces", "makes": "Must make", "inputs": "Inputs", "review": "What you see", "trusted_since": "Trusted since",
                 "limits.budget_usd": "Cost cap per run"}


def change_preview(view: FlowView, done: list[Any], labels: dict[str, str] | None = None) -> ChangePreview:
    """What changes, in words, and whether it is settings only (the project's SDLC check lands it) or changes what
    runs (sdlc diff, F-62)."""
    names = {e["id"]: e["name"] for e in view.plan}
    labels = {**CHANGE_LABELS, **(labels or {})}
    rows = []
    for d in done:
        op = d.op
        if isinstance(op, factory_flow.Change):
            where = f" · {names.get(op.step, op.step)}" if op.step else ""
            rows.append((labels.get(op.key, op.key) + where, _value_words(d.old, op.key), _value_words(op.value, op.key)))
        else:
            rows.append((d.what, d.before, d.after))
    light = all(isinstance(d.op, factory_flow.Change) and d.op.step and d.op.key in factory_sdlcdiff.SETTINGS_STEP_KEYS
                for d in done)
    return ChangePreview(tuple(rows), light, tuple(d.op for d in done))


async def change_flow(client: Client, settings: EngineSettings, project_id: str, process: str, step: str,
                      form: dict[str, str], who: Who = "cli", person: bool = True) -> dict[str, str]:
    """The form's changes, checked here as their preview was, as one flow.change run (engine/settings_change.py): its
    step commits them on the config branch, read by every run that starts after it (a PR for a project that has not
    moved). Returns once the run is recorded; logged with each setting before and after."""
    from engine import settings_change

    shown = await asyncio.to_thread(preview_change, settings, project_id, process, step, form)
    made = await settings_change.flow_change(client, settings, project_id, process,
                                             [factory_flow.op_to_dict(op) for op in shown.changes], who, person)
    log_action(settings, who, "flow-change", f"{project_id}/{process}{'/' + step if step else ''}",
               [list(r) for r in shown.rows], {"workflow": made["workflow"]})
    return made


# ---- a flow's draft: changes gathered on the Desk, reviewed once, published as one PR -----------------------------
# Kept per flow in <state>/drafts/<repo>/<process>.json as the list of changes (sfactory/flow.py ops), replayed on
# the flow as merged each time it is shown, so a change merged meanwhile is picked up rather than overwritten. Every
# change to a draft is validated with all of it, as `check` would; a draft that stops applying says why.

def _draft_path(settings: EngineSettings, project_id: str, process: str) -> Path:
    if not factory_sdlc.ID.fullmatch(process):
        raise OpError(f"{process}: not a flow id")
    try:
        folder = str(factory_identity.slug(project_id))
    except factory_identity.IdentityError as e:
        raise OpError(str(e)) from e
    drafts: Path = stores.place(settings.state, "drafts")
    return drafts / folder / f"{process}.json"


def draft_ops(settings: EngineSettings, project_id: str, process: str) -> list[Any]:
    path = _draft_path(settings, project_id, process)
    try:
        return [factory_flow.op_from_dict(d) for d in json.loads(path.read_text())]
    except FileNotFoundError:
        return []
    except (ValueError, TypeError, factory_flow.FlowError) as e:
        raise OpError(f"the draft of {process} can't be read ({e}); discard it") from e


def _save_draft(settings: EngineSettings, project_id: str, process: str, ops: list[Any]) -> None:
    path = _draft_path(settings, project_id, process)
    if not ops:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps([factory_flow.op_to_dict(op) for op in ops], indent=1))
    tmp.replace(path)


def _checked(settings: EngineSettings, project_id: str, process: str, ops: list[Any]) -> list[Any]:
    """The draft's changes in words, validated on the flow as merged."""
    root, cfg = _sdlc_repo(settings, project_id)
    try:
        with factory_flow.at_ref(root, config.revision(Path(root), cfg.default_branch)) as project:
            _, done = factory_flow.preview(project, process, ops)
    except factory_flow.FlowError as e:
        raise OpError(str(e)) from e
    return list(done)


def add_to_draft(settings: EngineSettings, project_id: str, process: str, step: str, form: dict[str, str],
                 who: Who = "cli") -> list[Any]:
    """The form's changes added to the flow's draft (validated with all of it); nothing is published."""
    view = flow_view(settings, project_id, process, with_spend=False)
    if view.draft_error:
        raise OpError(f"the draft no longer applies ({view.draft_error}): discard it, or undo what breaks it")
    new = form_ops(view, step, form)
    ops = draft_ops(settings, project_id, process) + new
    _checked(settings, project_id, process, ops)
    _save_draft(settings, project_id, process, ops)
    log_action(settings, who, "draft-add", f"{project_id}/{process}", None,
               [factory_flow.op_to_dict(op) for op in new])
    return new


def undo_draft(settings: EngineSettings, project_id: str, process: str, index: int, who: Who = "cli") -> None:
    ops = draft_ops(settings, project_id, process)
    if not 0 <= index < len(ops):
        raise OpError("no such change in the draft")
    rest = ops[:index] + ops[index + 1:]
    if rest:
        try:
            _checked(settings, project_id, process, rest)
        except OpError as e:
            raise OpError(f"a later change in the draft needs this one ({e}): undo that first") from e
    _save_draft(settings, project_id, process, rest)
    log_action(settings, who, "draft-undo", f"{project_id}/{process}", factory_flow.op_to_dict(ops[index]), None)


def discard_draft(settings: EngineSettings, project_id: str, process: str, who: Who = "cli") -> None:
    ops = draft_ops(settings, project_id, process)
    _save_draft(settings, project_id, process, [])
    log_action(settings, who, "draft-discard", f"{project_id}/{process}", len(ops), 0)


def draft_preview(settings: EngineSettings, project_id: str, process: str) -> ChangePreview:
    ops = draft_ops(settings, project_id, process)
    if not ops:
        raise OpError("the draft is empty")
    base = flow_view(settings, project_id, process, with_draft=False, with_spend=False)
    return change_preview(base, _checked(settings, project_id, process, ops))


async def publish_draft(client: Client, settings: EngineSettings, project_id: str, process: str, who: Who = "cli",
                        person: bool = True) -> dict[str, str]:
    """The draft, checked as its preview was, as one flow.change run (a commit on the config branch, or a PR for a
    project that has not moved); the draft is then cleared."""
    from engine import settings_change

    shown = await asyncio.to_thread(draft_preview, settings, project_id, process)
    made = await settings_change.flow_change(client, settings, project_id, process,
                                             [factory_flow.op_to_dict(op) for op in shown.changes], who, person)
    _save_draft(settings, project_id, process, [])
    log_action(settings, who, "draft-publish", f"{project_id}/{process}", [list(r) for r in shown.rows],
               {"workflow": made["workflow"]})
    return made


@dataclass(frozen=True)
class Choice:
    """A step a flow can add: its block, name, kind, and what it does."""
    ref: str
    name: str
    kind: str
    does: str


def blocks(settings: EngineSettings, project_id: str) -> list[dict[str, Any]]:
    """Every block a step of the project's flows can be made of, as its default branch has them (the factory's, the
    repo's own, its skills): what each is and does, where it runs, what it needs and reads, the words it may report and
    its defaults. The add-step page lists these (step_choices)."""
    root, cfg = _sdlc_repo(settings, project_id)
    with factory_flow.at_ref(root, config.revision(Path(root), cfg.default_branch)) as project:
        return [{k: v for k, v in asdict(b).items() if k != "path"} for b in sorted(project.blocks.values(),
                                                                                     key=lambda b: b.ref)]


def step_choices(settings: EngineSettings, project_id: str, process: str) -> list[tuple[str, list[Choice]]]:
    """What can be added to a flow, grouped as a person looks for it: the repo's skills, the factory's agents,
    scripts, a person's decision."""
    root, cfg = _sdlc_repo(settings, project_id)
    with factory_flow.at_ref(root, config.revision(Path(root), cfg.default_branch)) as project:
        blocks = [b for b in project.blocks.values() if b.kind != "flow"]
        flows = _callable(project, process)
    def group(b: Any) -> str:
        if b.ref.startswith("skill:"):
            return "Skills of this repo"
        if b.kind == "agent":
            return "Factory agents" if b.ref.startswith("factory:") else "This repo's own blocks"
        return {"script": "Scripts", "human": "You decide"}[b.kind]
    out = []
    for title in ("Skills of this repo", "This repo's own blocks", "Factory agents", "Scripts", "You decide"):
        found = sorted((Choice(b.ref, b.name, b.kind, b.does) for b in blocks if group(b) == title),
                       key=lambda c: c.name.lower())
        if found:
            out.append((title, found))
    if flows:
        out.append(("Flows", flows))
    return out


def _callable(project: Any, process: str) -> list[Choice]:
    """The flows a step of `process` could call: the project's own and the library's, each one callflow.expand
    accepts as a call here."""
    proc = project.processes.get(process, {})
    out = []
    for fid in sorted(set(project.processes) | set(factory_sdlc.starters())):
        if fid == process:
            continue
        data = project.processes.get(fid) or factory_sdlc.shipped(fid) or {}
        probe = {**proc, "steps": [*proc.get("steps", []), {"id": "probe-call", "block": "factory:flow", "flow": fid}]}
        try:
            if any(p.startswith("step `probe-call") for p in factory_callflow.expand(project, process, probe).problems):
                continue
        except Exception:  # noqa: BLE001 — a flow that can't be read is not offered
            continue
        out.append(Choice(f"flow:{fid}", str(data.get("name", fid)), "flow", str(data.get("description", ""))))
    return sorted(out, key=lambda c: c.name.lower())


def _new_id(view: FlowView, ref: str) -> str:
    base = ref.split(":", 1)[1]
    taken = {e["id"].split(".", 1)[0] for e in view.plan} | {e.get("group") for e in view.plan if e.get("group")}
    if base not in taken:
        return base
    return next(f"{base}-{n}" for n in range(2, 100) if f"{base}-{n}" not in taken)


def form_ops(view: FlowView, step: str, form: dict[str, str]) -> list[Any]:
    """The changes a form asks for: settings and checks (form_changes), or the flow's structure (`op`)."""
    F = factory_flow
    op = form.get("op", "")
    # the editor works on the raw flow: a call is one step (its expanded `<call>.<id>` steps fold back into it)
    groups = [list(dict.fromkeys(i.split(".", 1)[0] for i in ids)) for _, ids in view.stages]

    def at(sid: str) -> tuple[int, int]:
        for g, ids in enumerate(groups):
            if sid in ids:
                return g, ids.index(sid)
        raise OpError(f"no top-level step {sid} in {view.process}")

    if op == "insert":
        ref = form.get("block", "")
        if not ref:
            raise OpError("choose what the new step does")
        new: dict[str, Any] = ({"id": _new_id(view, ref), "block": "factory:flow", "flow": ref.split(":", 1)[1]}
                               if ref.startswith("flow:") else {"id": _new_id(view, ref), "block": ref})
        if form.get("name", "").strip():
            new["description"] = form["name"].strip()
        if form.get("model"):
            if form["model"] not in view.models:
                raise OpError(f"{form['model']} is not a model the catalog knows")
            new["model"] = form["model"]
        if form.get("announce", "").strip():  # a script that announces; one with no commands must (the check says so)
            new["announce"] = form["announce"].strip()
        where = form.get("stage", "")
        if where == "new":
            name = form.get("new_stage", "").strip()
            if not name:
                raise OpError("name the new stage")
            last = len(groups) - 1  # at the end of the last stage, then a new stage starts at it
            return [F.Insert(new, last, len(groups[last])), F.SplitStage(new["id"], name)]
        try:
            g = int(where)
        except ValueError:
            raise OpError("choose the stage") from None
        if not 0 <= g < len(groups):
            raise OpError("no such stage")
        after = form.get("after", "")
        position = len(groups[g]) if after == "" else (groups[g].index(after) + 1 if after in groups[g] else 0)
        if after == "-":
            position = 0
        return [F.Insert(new, g, position)]
    if op == "remove":
        return [F.Remove(step)]
    if op == "move":
        g, i = at(step)
        direction = form.get("to", "")
        if direction == "earlier":
            if i > 0:
                return [F.Move(step, g, i - 1)]
            if g == 0:
                raise OpError("it is the first step already")
            return [F.Move(step, g - 1, len(groups[g - 1]))]
        if direction == "later":
            if i < len(groups[g]) - 1:
                return [F.Move(step, g, i + 1)]
            if g == len(groups) - 1:
                raise OpError("it is the last step already")
            return [F.Move(step, g + 1, 0)]
        try:
            target = int(direction)
        except ValueError:
            raise OpError("move it earlier, later, or to a stage") from None
        if not 0 <= target < len(groups) or target == g:
            raise OpError("choose another stage")
        return [F.Move(step, target, len(groups[target]))]
    if op == "split-stage":
        return [F.SplitStage(step, form.get("name", ""))]
    if op == "set-revise":  # a human step's Revise: `on` ticked, who revises (`by`), then where the run goes on (`then`)
        if not form.get("on"):
            return [F.SetRevise(step, "", "")]
        by, then = form.get("by", "").strip(), form.get("then", "").strip()
        if not by or not then:
            raise OpError("choose who revises and where the run goes on")
        return [F.SetRevise(step, by, then)]
    if op in ("rename-stage", "merge-stage"):
        try:
            index = int(form.get("index", ""))
        except ValueError:
            raise OpError("no such stage") from None
        return [F.RenameStage(index, form.get("name", "")) if op == "rename-stage" else F.MergeStage(index)]
    return form_changes(view, step, form)


def skill_text(settings: EngineSettings, project_id: str, process: str, step: str) -> tuple[str, str, str]:
    """(skill, where it comes from, its SKILL.md as the default branch has it) of an agent step; looked up by step,
    never by a path from the client."""
    view = flow_view(settings, project_id, process, with_spend=False)
    entry = next((e for e in view.plan if e["id"] == step and e["kind"] == "agent"), None)
    if entry is None or not entry.get("skill"):
        raise OpError(f"{process} has no agent step {step} with a skill")
    skill = str(entry["skill"]).removeprefix("factory:")
    if str(entry["skill"]).startswith("factory:"):  # the plan says whose skill runs: a replaced block runs the repo's
        path = factory_sdlc.FACTORY_DIR.parent / "skills" / skill / "SKILL.md"
        if not path.is_file():
            raise OpError(f"the factory has no skill {skill}")
        return skill, "the factory (every repo has it)", path.read_text()
    root, cfg = _sdlc_repo(settings, project_id)
    for d in cfg.sdlc.skills_dirs:
        shown = subprocess.run(["git", "show", f"{view.ref}:{d}/{skill}/SKILL.md"], cwd=root, capture_output=True,
                               text=True)
        if shown.returncode == 0:
            return skill, f"{project_id}, {d}/{skill}", shown.stdout
    raise OpError(f"{project_id} has no skill {skill} on {view.ref}")


def stop_trusting(settings: EngineSettings, project_id: str, process: str, step: str, who: Who = "cli") -> None:
    """D-8 by hand: a trusted step asks again from its next run, at once (run state, not a PR). Trust comes back
    through a new `trusted_since`, once a person's approvals have built the streak again."""
    entry = next((e for e in flow_view(settings, project_id, process, with_spend=False).plan if e["id"] == step),
                 None)
    if entry is None:
        raise OpError(f"{process} has no step {step}")
    if entry["kind"] != "human" or entry.get("asks") != "until-trusted" or not entry.get("trusted_since"):
        raise OpError(f"{step} isn't trusted: it asks already")
    if entry.get("trust_lost"):
        raise OpError(f"{step} already asks again ({entry['trust_lost']['reason']})")
    by = "you on the Desk" if who == "desk" else "you, by hand"
    factory_runlog.lose_trust(project_id, process, step, f"stopped by {by}")
    log_action(settings, who, "trust-stop", f"{project_id}/{process}/{step}", entry["trusted_since"], "asks again")


def flow_skills(settings: EngineSettings, project_id: str) -> dict[str, str]:
    """The repo's own skills on its default branch (name -> what it does): what a new flow can be built from."""
    root, cfg = _sdlc_repo(settings, project_id)
    found: dict[str, str] = factory_flow.skills_at(root, f"origin/{cfg.default_branch}", list(cfg.sdlc.skills_dirs))
    return found


def flow_scripts(settings: EngineSettings, project_id: str) -> dict[str, str]:
    """The script blocks a new flow can use on the repo's default branch (ref -> what it does): what code can do is a
    script step, never an agent's (engineering rules §7)."""
    root, cfg = _sdlc_repo(settings, project_id)
    with factory_flow.at_ref(root, config.revision(Path(root), cfg.default_branch)) as project:
        found: dict[str, str] = factory_flow.script_blocks(project)
    return found


def preview_flow(settings: EngineSettings, project_id: str, process: str, name: str,
                 steps: str) -> dict[str, Any]:
    """The process a step list would make, before anything is written."""
    try:
        parsed = factory_flow.parse_steps(steps)
        built: dict[str, Any] = factory_flow.build_process(process, name, parsed, flow_skills(settings, project_id),
                                                           list(factory_sdlc.load_catalog().models),
                                                           flow_scripts(settings, project_id))
    except factory_flow.FlowError as e:
        raise OpError(str(e)) from e
    if process in schedules.read_committed(_sdlc_repo(settings, project_id)[0]).processes:
        raise OpError(f"{project_id} already has a flow {process}")
    return built


async def add_flow(client: Client, settings: EngineSettings, project_id: str, process: str, name: str, steps: str,
                   who: Who = "cli", person: bool = True) -> dict[str, str]:
    """Set a flow up, checked as its preview was, as one flow.add run: its step commits the flow on the config branch,
    read by every run that starts after it (a PR, as `factory sdlc init --pr` opens, for a project that has not
    moved). Returns once the run is recorded."""
    from engine import actions

    await asyncio.to_thread(preview_flow, settings, project_id, process, name, steps)
    try:
        parsed = factory_flow.parse_steps(steps)
    except factory_flow.FlowError as e:
        raise OpError(str(e)) from e
    acted = await actions.act(client, settings, project_id, "flow.add",
                              given={"process": process, "name": name, "steps": json.dumps(parsed)},
                              who=who, person=person)
    log_action(settings, who, "sdlc-init", f"{project_id}/{process}", None,
               {"steps": steps, "workflow": acted.workflow_id})
    return {"workflow": acted.workflow_id}


# ---- document templates: the factory's, overridden by a project, or its own (sfactory/templates.py) -------------

def templates_view(settings: EngineSettings, project_id: str) -> list[Any]:
    """Every template the repo's flows can use, as its default branch has them."""
    root, cfg = _sdlc_repo(settings, project_id)
    try:
        with factory_flow.at_ref(root, config.revision(Path(root), cfg.default_branch)) as project:
            return list(factory_templates.available(project.dir).values())
    except factory_flow.FlowError as e:
        raise OpError(str(e)) from e


async def override_template(client: Client, settings: EngineSettings, project_id: str, name: str, who: Who = "cli",
                            person: bool = True) -> dict[str, str]:
    """Copy the factory's template into the repo's templates folder, as a PR opened by the settings.change flow
    (engine/settings_change.py; `factory sdlc template override --pr` starts the same)."""
    from engine import settings_change

    found = {t.name: t for t in await asyncio.to_thread(templates_view, settings, project_id)}
    if name not in found:
        raise OpError(f"no template {name}")
    if found[name].source != "factory":
        raise OpError(f"{project_id} has its own {name} already: change it in the repo")
    made = await settings_change.change(client, settings, project_id, "template", name, {}, who, person)
    log_action(settings, who, "template-override", f"{project_id}/{name}", None,
               {"workflow": made["workflow"]})
    return made


def run_actions(run_id: str, woke: Sequence[dict[str, Any]] = ()) -> list[dict[str, Any]]:
    """The commands and scripts a run ran around its steps (names, exit codes, times; never their output), with the
    events that woke its waits (`run_woke`), in time order."""
    found: list[dict[str, Any]] = factory_runlog.hooks(run_id)
    return sorted([*found, *woke], key=lambda h: (h["seq"], str(h["ts"]))) if woke else found


WOKE = "woke"  # a run's action row: the event a step waited for came (`run_woke`)


async def run_executions(client: Client, run_id: str) -> list[history.Execution]:
    """Every Temporal execution that drives the run, oldest first, one each (a listing can name one twice as it moves
    on): those whose attributes.RUN names it (workflows/flow.py `_record`: the first, each continued as new, a child, a
    resume, a take-over). The one owner of which executions a run is: run_woke, run_history and the `logs` read's
    `run` ask it."""
    found: dict[tuple[str, str], history.Execution] = {}
    async for w in client.list_workflows(f"{attributes.RUN.name} = {_quoted(run_id)}"):
        found.setdefault((w.id, w.run_id), history.Execution(
            workflow=w.id, execution=w.run_id, type=w.workflow_type,
            status=w.status.name if w.status is not None else "UNSPECIFIED",
            started=w.start_time.astimezone(timezone.utc).isoformat(timespec="seconds"),
            closed=w.close_time.astimezone(timezone.utc).isoformat(timespec="seconds") if w.close_time else None,
            parent=w.parent_id or None, events=w.history_length))
    return sorted(found.values(), key=lambda e: (e.started, e.workflow, e.execution))


async def run_woke(client: Client, run_id: str) -> list[dict[str, Any]]:
    """The events that woke a run's waits, read from its workflows' history (each `event` signal carries the event, its
    own time and the step that waited; workflows found by run_executions): one row each, as a run's actions are, its
    `ts` when the event happened and its `seconds` how long after the engine heard it, the wait's dead part. The same
    event at the same time sent again is one row."""
    from engine.activities.flows import EVENT_CAME  # ops imports the activities package: imported here

    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for found in await run_executions(client, run_id):
        async for event in client.get_workflow_handle(found.workflow, run_id=found.execution).fetch_history_events():
            signal = event.workflow_execution_signaled_event_attributes
            if not event.HasField("workflow_execution_signaled_event_attributes") or signal.signal_name != EVENT_CAME \
                    or not signal.input.payloads:
                continue
            [came] = await client.data_converter.decode(signal.input.payloads, [dict])
            heard = event.event_time.ToDatetime(tzinfo=timezone.utc)
            at = str(came.get("at") or "")
            try:
                happened = datetime.fromisoformat(at) if at else heard
            except ValueError:  # a source's time that can't be read: when it was heard, with no lag
                happened, at = heard, ""
            if happened.tzinfo is None:  # the engine's times are UTC
                happened = happened.replace(tzinfo=timezone.utc)
            key = (str(came.get("event", "")), at or heard.isoformat())
            if key not in rows:
                rows[key] = {"run": run_id, "seq": int(came.get("seq") or 0), "phase": WOKE, "name": key[0],
                             "kind": "event", "code": 0, "seconds": max((heard - happened).total_seconds(), 0.0),
                             "ts": key[1]}
    return sorted(rows.values(), key=lambda r: r["ts"])


@dataclass(frozen=True)
class Heard:
    """What an open step's running activity was last heard doing, as its own heartbeat says (the agent's session, a
    repo's setup, a step's commands), and when: no bound of ours. `at` is its last word (a session's record, a
    command's log), else Temporal's own last heartbeat. Facts only, never an age (a kept read's value holds no measure
    to the read's moment): a face that says how long ago works it out from `at` as it draws. `overdue`: the bound the
    session's state itself declared (a call's own timeout) has passed with nothing heard since, and the person is asked
    once whether to stop the run or keep waiting."""
    step: str
    what: str
    at: str  # ISO time it was last heard
    overdue: bool = False


async def run_heard(client: Client, run: Any) -> Heard | None:
    """What the open step's running activity was last heard doing: the heartbeat details Temporal keeps of the run's
    workflow's pending activity (factory_runtime/temporal/liveness.py `heard`), the one read the run page, the API's run and
    `factory engine status` show. None when the run is over, has no workflow, or nothing runs."""
    if run is None or run.ended or run.open_step is None or not run.workflow:
        return None
    try:
        described = await client.get_workflow_handle(run.workflow).describe()
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            return None
        raise
    found: tuple[datetime, Heard] | None = None
    for pending in described.raw_description.pending_activities:
        said: dict[str, Any] = {}
        if pending.heartbeat_details.payloads:
            decoded = await client.data_converter.decode(pending.heartbeat_details.payloads)
            said = decoded[0] if decoded and isinstance(decoded[0], dict) else {}
        beat = pending.last_heartbeat_time.ToDatetime(timezone.utc) if pending.HasField("last_heartbeat_time") else None
        at = factory_runlog.parse_ts(str(said.get("at") or "")) or beat
        if at is None:
            continue
        heard = Heard(run.open_step.step, str(said.get("what") or pending.activity_type.name),
                      at.isoformat(timespec="seconds"), bool(said.get("overdue")))
        if found is None or at > found[0]:  # the newest record, by when it was heard
            found = (at, heard)
    return found[1] if found is not None else None


@dataclass(frozen=True)
class Slept:
    """The machine slept while a run's steps were working (engine/sleeps.py, the machine's record): in all, and in the
    step it slept through most."""
    step: str
    slept: int  # seconds asleep while its steps worked
    awake: int  # seconds that step was awake
    power: str = ""  # why a hold may not have held it (on battery, a Mac); "" none said


LEGACY_SLEPT = ".slept"  # next to a run's log, written by builds before the machine's record: read, never written


def run_slept(settings: EngineSettings, run_id: str) -> Slept | None:
    """Whether sleep held up an engine run, and where: the machine's record against the run's steps (any kind). A run
    from before the record keeps what its agent step wrote next to its log. None when it did not sleep."""
    run = factory_runlog.get(run_id)
    if run is None or run.executor != factory_runlog.ENGINE_EXECUTOR:  # only an engine run has the machine's record
        return None
    record, now = sleeps.Record(settings.state, settings.retention_days), time.time()
    per: dict[str, tuple[float, float]] = {}  # step -> (asleep, awake)
    powers: list[str] = []
    for row in run.steps:
        began = _ts(row.begun)
        ended = _ts(row.ended) if row.ended else now
        if began is None or ended is None:
            continue
        during = record.between(began, ended)
        asleep = sum(x.within(began, ended) for x in during)
        if asleep > 0:
            was = per.get(row.step, (0.0, 0.0))
            per[row.step] = (was[0] + asleep, was[1] + ended - began - asleep)
            powers += [x.power for x in during if x.power]
    if per:
        step, (_, awake) = max(per.items(), key=lambda kv: kv[1][0])
        return Slept(step, int(sum(a for a, _ in per.values())), int(awake), powers[0] if powers else "")
    ref = FlowRef(repo=run.root, project_id=run.project, process=run.process)
    try:
        seen = json.loads(Path(flow_acts.flow_paths(settings, ref, run.id).log + LEGACY_SLEPT).read_text())
        said = Slept(str(seen.get("step") or ""), int(seen["slept"]), int(seen["awake"]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return said if said.slept > 0 else None


def _ts(iso: str | None) -> float | None:
    parsed = factory_runlog.parse_ts(iso)
    return parsed.timestamp() if parsed else None


def told(t: Any) -> dict[str, Any] | None:
    """An ending as a read carries it (endings.Told): every part a face shows, and the terminal's text."""
    return {**t.as_dict(), "text": t.text()} if t is not None else None


def said_when(settings: EngineSettings) -> Callable[[str], str]:
    """How the engine's faces say an instant beside an ending: the shared format, in the engine's zone."""
    return lambda iso: factory_ui_fmt.instant(iso, settings.zone)


def run_why(settings: EngineSettings, run: Any) -> dict[str, Any] | None:
    """Why the run ended, or is held, as every face tells it (runlog.why, the one reader); None when nothing went
    wrong."""
    return told(factory_runlog.why(run, when=said_when(settings)))


def run_told(settings: EngineSettings, run_id: str) -> dict[int | None, Any]:
    """Each step attempt's ending and the run's own (key None: what no step's row tells, runlog.why `own`), as the
    Desk draws them (runlog.why, the one reader, read once for the run): only those that have one."""
    run = factory_runlog.get(run_id)
    if run is None:
        return {}
    known, when = factory_runlog.endings_of([run]), said_when(settings)
    out: dict[int | None, Any] = {s.seq: t for s in run.steps
                                  if (t := factory_runlog.why(run, s.seq, when=when, known=known)) is not None}
    if (own := factory_runlog.why(run, None, when=when, known=known, own=True)) is not None:
        out[None] = own
    return out


def run_outputs(settings: EngineSettings, run_id: str) -> list[dict[str, Any]]:
    """What each step attempt left that a person reads: its summary and why it ended badly or what was kept with it
    (`why`, the reader's: runlog.why), with the step's name, and the files it kept by name and size (each read with
    `kept_text`); the changed files' hashes stay with `factory brief`."""
    run = factory_runlog.get(run_id)
    known = factory_runlog.endings_of([run]) if run is not None else {}
    return [{"seq": o["seq"], "step": o["step"], "attempt": o["attempt"], "summary": o["summary"],
             "why": told(factory_runlog.why(run, o["seq"], when=said_when(settings), known=known))
             if run is not None else None,
             "kept": [{"name": k["name"], "bytes": k["bytes"]} for k in o["kept"]]}
            for o in factory_runlog.outputs(run_id)]


# what ending_measure answers, each key with its sentence (the `ending-measure` read's answer)
ENDING_MEASURE_KEYS: tuple[tuple[str, str], ...] = (
    ("ended", "the steps that ended badly"), ("complete", "those recorded completely"),
    ("legacy", "those from before the record"), ("fallback", "each fallback by step and kind, with its sentence"),
    ("says", "the finding, in words"), ("since", "where the window starts"),
    ("days", "the window, in days (null: the history the engine keeps)"))


def ending_measure(settings: EngineSettings, project: str = "", days: int | None = None) -> dict[str, Any]:
    """How completely the steps that ended badly in the window were recorded (runlog.ending_measure): complete,
    fallbacks by step and kind, rows from before the record. The window is the overview's own: `days`, else the
    history the engine keeps (`retention_days`)."""
    window = days if days is not None else settings.retention_days
    since = datetime.now(timezone.utc) - timedelta(days=window)
    return {**factory_runlog.ending_measure(project, since), "days": window}


# what kept_text answers, each key with its sentence (the `kept` read's answer)
KEPT_KEYS: tuple[tuple[str, str], ...] = (
    ("name", "the file's name"), ("bytes", "its size"), ("lines", "how many lines it has"),
    ("offset", "the first line shown"), ("text", "the lines shown"),
    ("next_offset", "where the next page starts (0: at the end)"))


def kept_text(run_id: str, seq: int, name: str, offset: int = 1, limit: int = 0) -> dict[str, Any] | None:
    """A file a step attempt kept, as text: found by a name its record lists (outputs.kept_file), never a path. A page
    of it from line `offset` (1 the first), `limit` lines (0 every line to its end); `next_offset` is where the next
    page starts, 0 at the end, so a file of any size is read whole a page at a time. The Desk's /kept shows the same
    file; a file that isn't text is opened there. None: no such kept file."""
    path = factory_outputs.kept_file(run_id, seq, name)
    if path is None:
        return None
    first = max(offset, 1)
    page: list[str] = []
    total = 0
    try:
        with path.open(encoding="utf-8") as f:
            for total, line in enumerate(f, 1):
                if total >= first and (not limit or len(page) < limit):
                    page.append(line)
    except UnicodeDecodeError:
        raise OpError(f"{name} is not text: open it on the Desk") from None
    after = first + len(page)
    return {"name": name, "bytes": path.stat().st_size, "lines": total, "offset": first, "text": "".join(page),
            "next_offset": after if after <= total else 0}


RUN_HISTORY = "run-history"  # the read whose cursor run_history writes; api.py's Read takes its name from here


def _why_none_held(settings: EngineSettings, run: factory_runlog.Run, now: datetime) -> str:
    """Why Temporal lists no execution of a run the run log knows, from the run log's own facts (the `says` of
    run_history and of logs with `run`): it started no workflow; it ended longer ago, at `now`, than Temporal keeps a
    closed history; or Temporal lists none carrying its FactoryRun (a workflow moments old is listed a little later)."""
    if not run.workflow:
        return "it started no workflow"
    ended = datetime.fromisoformat(run.ended) if run.ended else None
    if ended is not None and ended.tzinfo is None:  # the run log's times are UTC
        ended = ended.replace(tzinfo=timezone.utc)
    if ended is not None and ended < now - timedelta(days=settings.retention_days):
        return (f"Temporal no longer holds it: it keeps a closed run's history {settings.retention_days} days "
                "(retention_days, engine.toml)")
    return (f"Temporal lists no execution carrying this run ({attributes.RUN.name}): a workflow that started moments "
            "ago is listed a little later, or its workflow never recorded the run")


# what run_history answers, each key with its sentence (the `run-history` read's answer)
RUN_HISTORY_KEYS: tuple[tuple[str, str], ...] = (
    ("run", "the run's id"),
    ("executions", "every Temporal execution that drives the run, oldest first: its workflow, execution (Temporal's "
                   "run id), type, status, started, closed (null: open), parent (null: none) and events (how many "
                   "its history holds)"),
    ("execution", "the execution this page's events are from: its workflow and execution (null: no event)"),
    ("events", "a page of that execution's history in its own order, each event as Temporal's JSON holds it "
               "(eventId, eventTime, eventType and its attributes; a failure whole: message, source, stackTrace, "
               "cause, its type and details), its payloads decoded"),
    ("next", "the cursor of the next page: give it as cursor= (null: every event is answered; an open run's history "
             "grows, so read it again for more)"),
    ("says", "why Temporal holds none of it (null: it does)"))


async def run_history(client: Client, settings: EngineSettings, run_id: str, cursor: str, per: int,
                      now: datetime | None = None) -> dict[str, Any] | None:
    """A page of a run's Temporal history, read from Temporal (no copy kept): its executions (run_executions) and
    `per` events of one of them from where `cursor` says (none: the first's first event), each as event_json answers
    it; `next` names the rest of that execution, then the next execution's first event. None: no such run (Temporal
    holds none of it and the run log does not know it). `now`: the time `says` is judged at (none: the clock's).
    BadCursor: a cursor this read did not write; OpError: one naming an execution the run does not have."""
    found = await run_executions(client, run_id)
    if not found:
        run = factory_runlog.get(run_id)
        if run is None:
            return None
        return {"run": run_id, "executions": [], "execution": None, "events": [], "next": None,
                "says": _why_none_held(settings, run, now or datetime.now(timezone.utc))}
    index, token = 0, b""
    if cursor:
        position = factory_pagecursor.decode(cursor, RUN_HISTORY)
        named = [n for n, e in enumerate(found)
                 if (e.workflow, e.execution) == (position.get("workflow"), position.get("execution"))]
        if not named:
            raise OpError("cursor: it names an execution this run does not have (a cursor of another run's history, "
                          "or one whose history Temporal no longer holds): read the history from its start")
        index, token = named[0], _history_token(position)
    at = found[index]
    events, after = await history.page(client, at, token, per)
    home = str(Path.home())
    if after:
        goes_on: dict[str, str] | None = {"workflow": at.workflow, "execution": at.execution,
                                          "token": base64.urlsafe_b64encode(after).decode()}
    elif index + 1 < len(found):
        goes_on = {"workflow": found[index + 1].workflow, "execution": found[index + 1].execution, "token": ""}
    else:
        goes_on = None
    return {"run": run_id, "executions": found, "execution": {"workflow": at.workflow, "execution": at.execution},
            "events": [await history.event_json(e, client.data_converter, home) for e in events],
            "next": factory_pagecursor.encode(RUN_HISTORY, goes_on) if goes_on else None, "says": None}


def _history_token(position: Mapping[str, Any]) -> bytes:
    """The Temporal page token a run-history cursor holds; BadCursor when it is not one this read wrote (the token
    base64 of Temporal's bytes, "" for an execution's first page)."""
    token = position.get("token", "")
    try:
        if not isinstance(token, str):
            raise ValueError(token)
        return base64.b64decode(token.encode("ascii"), altchars=b"-_", validate=True)  # as urlsafe_b64encode wrote it
    except (ValueError, binascii.Error):  # a token not base64, or not ASCII (UnicodeEncodeError is a ValueError)
        raise factory_pagecursor.refused(RUN_HISTORY) from None


# what logs answers, each key with its sentence (the `logs` read's answer)
LOGS_KEYS: tuple[tuple[str, str], ...] = (
    ("lines", "the page's records, newest first: each its " + ", ".join(
        f"{f.name} ({f.metadata['says']})" for f in dataclasses.fields(factory_servicelog.Line))),
    ("next", "the cursor of the next, older page: give it as cursor= (null: no older line is left)"),
    ("services", "every log the engine keeps on this machine: its service's name, its size in bytes and when it was "
                 "last written"),
    ("says", "with run=, why Temporal lists none of the run's executions, so no line is answered (null: it does, or "
             "no run was asked)"))


def logs(settings: EngineSettings, *, service: str, run: str, executions: Sequence[history.Execution] | None,
         least: str | None, since: datetime | None, until: datetime | None, cursor: str, per: int,
         now: datetime | None = None) -> dict[str, Any] | None:
    """A page of the engine's service logs, newest first (servicelog.read): one service's (`service`, a name
    install.service_logs gives) or every one's; with `run`, only the lines its executions (run_executions, given as
    `executions`) wrote, read back no further than the first of them started, and none with `says` when Temporal lists
    none (_why_none_held, as run_history says it). A line's `message` and `exception` redacted as every face's ending
    text is (endings.redact). `now`: the time `says` is judged at (none: the clock's). None: no such run (Temporal
    holds no execution of it and the run log does not know it). OpError: no such service. servicelog.BadLevel,
    BadCursor: a level or a cursor the read does not take."""
    kept = install.service_logs()
    if service and service not in kept:
        raise OpError(f"service: one of {', '.join(sorted(kept))}" if kept else
                      "service: no service has written a log here")
    services = [{"name": name, "bytes": path.stat().st_size,
                 "written": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")}
                for name, path in sorted(kept.items())]
    ids: frozenset[str] | None = None
    if run:
        if not executions:
            known = factory_runlog.get(run)
            if known is None:
                return None
            return {"lines": [], "next": None, "services": services,
                    "says": _why_none_held(settings, known, now or datetime.now(timezone.utc))}
        ids = frozenset(e.execution for e in executions)
        began = min(datetime.fromisoformat(e.started) for e in executions)  # no line of it is written sooner
        since = max(since, began) if since is not None else began
    page = factory_servicelog.read({service: kept[service]} if service else kept, per=per, least=least, since=since,
                                   until=until, executions=ids, cursor=cursor or None)
    home = str(Path.home())
    return {"lines": [replace(line, message=factory_endings.redact(line.message, home),
                              exception=factory_endings.redact(line.exception, home) if line.exception else None)
                      for line in page.lines],
            "next": page.next, "services": services, "says": None}


# ---- flows run by the engine: by hand, the inbox's answers, events ------------------------------------------------

def flow_root(settings: EngineSettings, project_id: str) -> Path:
    for root, name in flow_acts.repo_refs(settings):
        if name == project_id:
            return root
    raise OpError(f"{project_id} is not one of the engine's repos")


async def run_flow(client: Client, settings: EngineSettings, repo: str, process: str, target: str = "project",
                   subject: str = "", data: dict[str, str] | None = None, who: Who = "cli", person: bool = True,
                   schedule: int | None = None) -> str:
    """Start a run of a flow now (`factory engine flow run`, Run once now…), on a subject of a target when given, or
    as its `schedule`-th `schedule:` trigger would (that schedule's own target and subject: sfactory/targets.py
    scheduled_on).
    The flow must take the subject (targets.check, here and again when the run starts); the run checks its budgets
    itself, and waits at an agent step while the spend switch is off."""
    try:
        given = factory_sdlc.run_data([f"{k}={v}" for k, v in (data or {}).items()])
    except factory_sdlc.SdlcError as e:
        raise OpError(str(e)) from None
    root, name, _ = _committed(repo, fetch=True)
    ref = FlowRef(repo=str(root), project_id=name, process=process)
    with flow_acts.merged(ref) as project:
        if process not in project.processes:
            raise OpError(f"{name} has no flow {process} on its default branch")
        crons = factory_flow.schedule_triggers(project.processes[process].get("triggers"))
        if schedule is not None:
            if not 0 <= schedule < len(crons):
                raise OpError(f"{process} has no schedule {schedule}")
            target, subject = factory_targets.scheduled_on(crons[schedule])
        if said := factory_starts.check(project, process, target, subject):
            raise OpError(said)
    workflow_id = await flow_acts.start_flow(
        client, FlowInput(ref=ref, target=target, subject=subject, who=who, person=person, trigger="manual",
                          data=given), f"manual-{uuid.uuid4().hex[:8]}")
    log_action(settings, who, "flow-run", f"{name}/{process}", None,
               {"target": target, "subject": subject, "data": given, "workflow": workflow_id})
    if refused := await flow_acts.started(client, workflow_id):
        raise OpError(f"{process} did not start: {refused}")
    return workflow_id


def _subject_title(project: str, target: str, subject: str) -> str:
    """What the work is called, from its report (kept here by the engine); "" when it has none."""
    if not subject:
        return ""
    try:
        found = factory_report_model.read(factory_report_model.path_of(project, target, subject))
    except factory_report_model.ReportError:
        return ""
    return str((found or {}).get("subject", {}).get("title", ""))


def decision_case(run_id: str, brief: dict[str, Any]) -> dict[str, Any]:
    """What the decision leads with (sfactory/brief.py `case`); empty when the run is no longer on record."""
    run = factory_runlog.get(run_id)
    return dict(factory_brief.case(run, brief)) if run else {}


def inbox_detail(settings: EngineSettings, run_id: str, step: str) -> dict[str, Any]:
    """What the one decision being read also shows: the files under review, the views of its brief and the files its run
    left, read in the run's project as the engine merges it (a revision's file takes the place of the step's it resumes).
    Read only for the open one, so a list of dozens stays quick."""
    run = factory_runlog.get(run_id)
    if run is None:
        raise OpError(f"no run {run_id}")
    opened = _resolver(settings)(run)
    if opened is None:
        raise OpError(f"{run.project} is not a project this engine hosts")
    kept = factory_brief.load(run_id, step) or {}
    with opened as project:
        left = factory_brief.deliverables(project, run)
    return {"outputs": left, "views": kept.get("views", []), "files": kept.get("files", [])}


def _resolver(settings: EngineSettings) -> Callable[[factory_runlog.Run], Any]:
    """The engine's view of a run's project: its hosted checkout as merged; None for a repo it does not host (the
    reader then opens the run's own checkout)."""
    roots = {name: root for root, name in flow_acts.repo_refs(settings)}

    def resolve(run: factory_runlog.Run) -> Any:
        root = roots.get(run.project)
        if root is None:
            return None
        return flow_acts.merged(FlowRef(repo=str(root), project_id=run.project, process=run.process), run.id)
    return resolve


# what inbox's `extra` adds to each decision's item, beside brief.WAIT_KEYS (the `decisions` read's answer)
INBOX_KEYS: tuple[tuple[str, str], ...] = (
    ("boxes", "the boxes its form asks the person to tick"), ("case", "the case for it, as its brief makes it"),
    ("title", "the title of what it acts on"), ("discussion", "the discussion of it with the agent"))


def inbox(settings: EngineSettings, handled: bool = False) -> list[dict[str, Any]]:
    """Every person's decision a flow run waits for, oldest first: what it is, where it runs, how to answer. The same
    reader as `factory inbox` (brief.waiting); the engine only says where a project's checkout is. A run whose wait
    can't be read is listed as unknown (`unread`: why), with nothing to answer. `handled`: with the waits support's
    case asks the person about instead (what an answer may still be given to)."""
    def extra(project: Any, run: factory_runlog.Run, item: dict[str, Any]) -> None:
        item["boxes"] = factory_brief.form_boxes(project, run.process, item["step"])
        item["case"] = factory_brief.case(run, factory_brief.load(run.id, item["step"]))
        item["title"] = _subject_title(run.project, run.target, run.subject) or str(run.data.get("title", ""))
        # a discussion that needs the person shows in place of the answers: its session is open, or left changes
        item["discussion"] = discuss.state(run.id, Path(run.root))

    found: list[dict[str, Any]] = factory_brief.waiting(resolve=_resolver(settings), extra=extra, handled=handled)
    return found


@dataclass(frozen=True)
class Waits:
    """The runs that wait, read once: `asks` every one (for a person, or on support's case), by run, with the question
    its agent step waits on ("" at a human step: brief.wait_marks), whose ids (`ids`) run places and stalls go by;
    `support` those whose wait support's case asks the person about instead (brief.waiting's `handled`), with that
    case's id (0 while it is being opened). What every mark of a run says it waits on."""
    asks: Mapping[str, str] = field(default_factory=dict)
    support: Mapping[str, int] = field(default_factory=dict)

    @property
    def ids(self) -> frozenset[str]:
        return frozenset(self.asks)

    def for_you(self, run_id: str) -> bool:
        return run_id in self.asks and run_id not in self.support

    def for_you_marks(self) -> dict[str, str]:
        """The runs that wait for the person themselves, by run, with what each asks: what a board marks "Waits for
        you" (a wait support's case asks about is support's, as `mark` says)."""
        return {i: q for i, q in self.asks.items() if self.for_you(i)}

    def mark(self, run_id: str) -> str:
        """What the run waits on, in a mark's words; "" when it does not wait."""
        if run_id in self.support:
            return str(factory_brief.support_words(self.support[run_id]))
        return str(factory_brief.WAITS_FOR_YOU) if run_id in self.asks else ""

    def asks_of(self, run_id: str) -> str:
        """What the run's agent step asks the person, "" at a human step or when the run does not wait on them."""
        return self.asks.get(run_id, "") if self.for_you(run_id) else ""


def run_wait(settings: EngineSettings, run_id: str) -> Any:
    """What one run waits on (`run.wait`), as the one reader says it with the engine's view of the run's project
    (`flow.wait_of` through `_resolver`, the read the engine's reminder makes): facts only (since when, the gap it is
    judged by, how often it was reminded), so a re-read of the same facts is the same version and a face says late as
    it draws. The decision item read along is not kept. None when it does not wait or the run log has no such run."""
    run = factory_runlog.get(run_id)
    wait = factory_flow.wait_of(run, _resolver(settings)) if run is not None else None
    return replace(wait, item=None) if wait is not None else None


def waits(settings: EngineSettings) -> Waits:
    from engine.support import service as support_service  # it reads ops: imported where it is used

    found = factory_brief.waiting(resolve=_resolver(settings), handled=True)
    marks = factory_brief.wait_marks(found)  # an overdue session works on: the run does not wait
    handled = [str(i["run"]) for i in found if i.get("handled") and str(i["run"]) in marks]
    return Waits(marks, support_service.asking_cases(settings, handled) if handled else {})


def waiting_ids(settings: EngineSettings) -> frozenset[str]:
    """The runs that wait for a person, by the same reader as the inbox, without what a face shows: a kept brief
    answers without opening a checkout. What `run_line` and `open_flow_runs` mark "Waits for you" from."""
    return frozenset(factory_brief.waiting_runs(resolve=_resolver(settings)))


@dataclass(frozen=True)
class PlaceRun:
    """A run that holds a run place or waits for one."""
    run: str
    flow: str  # the process id
    target: str
    subject: str
    since: str  # when it started
    resume: bool = False  # it has worked before (a person's answer or a resume takes it on): its turn comes first


@dataclass(frozen=True)
class ProjectPlaces:
    project: str
    limit: int | None  # [dispatch] max_parallel, as merged; None: the machine's alone (or its config can't be read)
    holders: tuple[PlaceRun, ...]
    waiting: tuple[PlaceRun, ...]  # in their turn
    problem: str = ""  # why its limit could not be read


@dataclass(frozen=True)
class RunPlaces:
    """Who holds the run places and who waits for one (runlog.Slots): each project's and the machine's, as the
    `places` read answers it (each field says itself)."""
    machine: int = field(metadata={"says": "the machine's limit (engine.toml max_parallel)"})
    used: int = field(metadata={"says": "the places held over every project"})
    projects: tuple[ProjectPlaces, ...] = field(
        metadata={"says": "each project: its limit, the runs that hold its places and those waiting for one (a resume "
                          "before a new start), and why its limit can't be read"})


def places(settings: EngineSettings) -> RunPlaces:
    """The run places now, from the run log and the same limits the runs take them by (flow_place)."""
    runs = factory_runlog.open_runs()
    slots = factory_runlog.Slots(None, settings.max_parallel, waiting_ids(settings))

    def one(run: factory_runlog.Run) -> PlaceRun:
        return PlaceRun(run.id, run.process, run.target, run.subject, run.started, resume=bool(run.steps))

    out = []
    for root, project in flow_acts.repo_refs(settings):
        limit, problem = None, ""
        try:
            limit = config.load_committed(root).dispatch.max_parallel
        except config.ConfigError as e:
            problem = str(e)[:300]
        out.append(ProjectPlaces(project, limit, tuple(one(r) for r in slots.holders(runs, project)),
                                 tuple(one(r) for r in slots.queue(runs, project)), problem))
    return RunPlaces(settings.max_parallel, slots.used(runs), tuple(out))


@dataclass(frozen=True)
class FrameState:
    """What every page's frame shows: the engine's projects and how many decisions wait, by project."""
    projects: tuple[str, ...] = ()
    waiting: tuple[tuple[str, int], ...] = ()  # (project id, how many), only projects with one
    broken: tuple[str, ...] = ()  # the repos whose merged setup can't be read, as RepoView.key names them; those with an
    # id are among `projects` too
    health: tuple[str, str] = ("", "")  # (status key, word); ("", "") outside the Desk's server: not drawn
    read: bool = True  # False: the projects and the waiting count could not be read


def frame_state(settings: EngineSettings) -> FrameState:
    waits = Counter(str(i["project"]) for i in factory_brief.waiting(resolve=_resolver(settings)))
    repos = [schedules.read_committed(root) for root in settings.repo_paths()]
    return FrameState(tuple(sorted({r.project for r in repos if r.project})), tuple(sorted(waits.items())),
                      tuple(sorted(r.project or str(r.root) for r in repos if r.problem is not None)))


@dataclass(frozen=True)
class FlowRunNow:
    """A flow run open on a project, in a page's words: its flow and its step by name, and whether it waits for a
    person (the inbox's reader, brief.waiting, lists it)."""

    id: str
    process: str
    flow: str  # the process's name
    target: str  # what it acts on (sfactory/targets.py): project, task, environment
    subject: str  # which one: a task's id, an environment's name; "" for the project
    step: str  # the open step's name; "" between steps
    waits_for_you: bool  # a person is waited on; not when support's case asks them instead (`support_case`)
    since: str  # ISO time the open step began, else the run's start
    who: str = ""  # who started it: desk, cli, token:<name>, factory (a schedule, an event no person sent)
    held: str = ""  # what holds it besides a step (runlog.HOLDS): "spend" while it waits for the spend switch
    step_id: str = ""  # the open step's id, which its usual time is kept by; "" between steps
    support_case: int | None = None  # its wait is this support case's (Waits.support; 0 while it opens), else None


def open_flow_runs(settings: EngineSettings, project: str) -> list[FlowRunNow]:
    """The project's flow runs that have not ended, oldest first, each named from its process as merged. A process
    that can't be read leaves its ids as the names; the run is never hidden."""
    runs = [r for r in factory_runlog.open_runs() if r.project == project]
    root = next((root for root, name in flow_acts.repo_refs(settings) if name == project), None) if runs else None
    waited = waits(settings) if runs else Waits()  # the inbox's reader: the marks and the inbox agree
    out = []
    for run in runs:
        step = run.open_step
        flow, step_name = run.process, step.step if step else ""
        if root is not None:
            try:
                with flow_acts.merged(FlowRef(repo=str(root), project_id=project, process=run.process), run.id) as merged:
                    flow = merged.processes.get(run.process, {}).get("name", run.process)
                    entry = next((x for x in factory_flow.plan(merged, run.process) if step and x["id"] == step.step),
                                 None)
                    if entry is not None:
                        step_name = entry["name"]
            except Exception:  # noqa: BLE001 — its ids stand in for its names
                pass
        out.append(FlowRunNow(run.id, run.process, flow, run.target, run.subject, step_name, waited.for_you(run.id),
                              step.begun if step else run.started, run.who, run.held, step.step if step else "",
                              waited.support.get(run.id)))
    return out


def flow_step_names(settings: EngineSettings, project: str) -> dict[str, dict[str, str]]:
    """Every flow of the project as merged on its default branch: process id → {step id → the step's name}, a
    parallel step's steps included (factory_flow.plan, as open_flow_runs names a run's step). A process that can't be
    planned is left out; a project the engine doesn't serve is an OpError."""
    root = next((root for root, name in flow_acts.repo_refs(settings) if name == project), None)
    if root is None:
        raise OpError(f"no repo the engine serves is project {project}")
    out: dict[str, dict[str, str]] = {}
    with flow_acts.merged(FlowRef(repo=str(root), project_id=project, process="")) as merged:
        for pid in merged.processes:
            try:
                out[pid] = {str(x["id"]): str(x["name"]) for x in factory_flow.plan(merged, pid)}
            except Exception:  # noqa: BLE001 — a process that can't be planned keeps its ids, said by the page
                continue
    return out


def answered(settings: EngineSettings, days: int | None = None) -> list[dict[str, Any]]:
    """The decisions answered through ops (the Desk, the CLI, the API), every one or those in the last `days`, newest
    first, from the action log: when, who, the run and step, and the answer. A run in a developer's session is answered
    there."""
    since = None if days is None else datetime.now(timezone.utc) - timedelta(days=days)
    out = []
    for c in actions_newest(settings):
        if c.action != "flow-answer":
            continue
        try:
            at = datetime.fromisoformat(c.time)
        except ValueError:
            continue
        if since and at < since:
            break  # the log is oldest first
        where, _, step = str(c.target).rpartition(".")  # <project>/<process>/<run>.<step>, as answer_flow logs it
        parts = where.rsplit("/", 2)  # a project id holds a slash of its own
        if len(parts) != 3 or not step:
            continue
        project, process, run_id = parts
        run = factory_runlog.get(run_id)
        title = (_subject_title(project, run.target, run.subject) or str(run.data.get("title", ""))) if run else ""
        out.append({"time": c.time, "who": c.who, "project": project, "process": process, "run": run_id,
                    "step": step, "outcome": str(c.after), "title": title,
                    "subject": run.subject if run else ""})
    return out


def decision_brief(settings: EngineSettings, run_id: str, step: str) -> dict[str, Any]:
    """What a waiting decision shows (sfactory/brief.py): as kept when the run started waiting, else built now from
    the record alone (no agent pass) where the run's checkout still is."""
    run = factory_runlog.get(run_id)
    if run is None:
        raise OpError(f"no run {run_id}")
    kept: dict[str, Any] | None = factory_brief.load(run_id, step)
    if kept is not None:
        return kept
    roots = {name: root for root, name in flow_acts.repo_refs(settings)}
    if run.project not in roots or not Path(run.root).is_dir():
        raise OpError(f"no brief was kept for {step}, and the run's checkout is gone: `factory brief {run_id}`")
    try:
        with flow_acts.merged(FlowRef(repo=str(roots[run.project]), project_id=run.project,
                                      process=run.process), run.id) as project:
            made: dict[str, Any] = factory_brief.build(project, run, step, write=False, records=None)
            return made
    except factory_flow.FlowError as e:
        raise OpError(str(e)) from e


def stop_preview(settings: EngineSettings, run_id: str) -> dict[str, Any]:
    """What stopping a run would end: the run, where it is, and that its worktree's unpushed work is kept."""
    run = factory_runlog.get(run_id)
    if run is None:
        raise OpError(f"no run {run_id}")
    if run.ended:
        raise OpError(f"run {run_id} has ended ({run.result})")
    if discuss.is_open(run_id):  # stopping removes the worktree under the person's session
        raise OpError(discuss.OPEN)
    at = run.open_step.step if run.open_step else ("waits for the spend switch" if run.held else "between steps")
    return {"run": run.id, "project": run.project, "flow": run.process, "on": run.about or "the project", "at": at,
            "then": "it ends `stopped`; a session already running is stopped; unpushed work in its worktree is kept"}


def worktree_lost(settings: EngineSettings, run: Any) -> bool:
    """Whether a run can no longer go on where it was: its worktree is gone and a step that needed it has run. A run
    that never used one is made a worktree before its next step that needs it, so it resumes."""
    if Path(run.root).is_dir():
        return False
    with flow_acts.merged(FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project,
                                  process=run.process), run.id) as project:
        return bool(factory_flow.used_checkout(project, run))


def resume_preview(settings: EngineSettings, run_id: str) -> dict[str, Any]:
    """What resuming a run would do: one that failed or that the machine's sleep cut short, whose worktree is there, or
    that had not yet run a step needing one (it is made before that step)."""
    run = factory_runlog.get(run_id)
    if run is None:
        raise OpError(f"no run {run_id}")
    if not factory_runlog.resumable(run):
        raise OpError(f"run {run_id} {'is still open' if not run.ended else f'ended {run.result} on its own'}: "
                      "only a run that failed, or one the machine's sleep cut short, resumes")
    if flow_acts.coalesced(FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project,
                                   process=run.process)):
        raise OpError("this flow runs one at a time and reads the state afresh: start it again instead")
    if worktree_lost(settings, run):
        raise OpError(f"run {run_id}'s worktree is gone: start a new run")
    if holder := factory_runlog.busy(run.project, run.process, run.target, run.subject):
        raise OpError(f"{holder.process} is running on it ({holder.id}): it finishes first")
    last = run.steps[-1].step if run.steps else ""
    if again := factory_runlog.reruns(run):  # never a production one
        with flow_acts.merged(FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project,
                                      process=run.process), run.id) as project:
            if any(e["id"] == again and e["face"] == "production" for e in factory_flow.plan(project, run.process)):
                raise OpError(f"the run failed while `{again}` was changing production: look at the Production page, "
                              "then start a new run")
    return {"run": run.id, "project": run.project, "flow": run.process, "on": run.about or "the project",
            "after": last or "its start", "why": run_why(settings, run),
            "then": (f"it opens again and step `{again}` runs again" if again else
                     "it opens again and goes on with the next step") + "; the steps done before are not run again"}


async def resume_run(client: Client, settings: EngineSettings, run_id: str, who: Who = "cli") -> dict[str, Any]:
    """Go on with a failed or interrupted run (`factory engine flow resume`, the run page's Resume…): a new workflow on
    the same run, in the same worktree; logged."""
    said = resume_preview(settings, run_id)
    run = factory_runlog.get(run_id)
    assert run is not None
    ref = FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project, process=run.process)
    workflow_id = await flow_acts.start_flow(
        client, FlowInput(ref=ref, run_id=run_id, target=run.target, subject=run.subject, who=who, person=True,
                          trigger="resume"), f"{run_id}/resume-{len(run.steps)}")
    log_action(settings, who, "flow-resume", f"{run.project}/{run.process}/{run_id}", "failed", "resumed")
    await confirmed(client, workflow_id)  # the run reopened in its workflow, so the next read shows it
    return said


async def stop_run(client: Client, settings: EngineSettings, run_id: str, who: Who = "cli") -> dict[str, Any]:
    """End an open run where it is (`factory engine flow stop`, the run page's Stop…): its workflow ends, an agent
    still in its worktree is stopped, the run ends `stopped` by the one end of every run (sfactory/flow.py `close`:
    its open step too) and the engine does what it owes an end (`after_end`: its end told, its place freed), and its
    worktree goes unless a commit would be lost; logged."""
    from engine.activities import repo as repo_acts
    from engine.models import FlowStepInput, StepInput

    said = stop_preview(settings, run_id)
    run = factory_runlog.get(run_id)
    assert run is not None
    if run.workflow:
        try:
            await client.get_workflow_handle(run.workflow).terminate(reason=f"stopped by {who}")
        except RPCError as e:
            if e.status != RPCStatusCode.NOT_FOUND:  # its workflow is not open (a run reconcile has not opened yet)
                raise
    try:
        repo = str(flow_root(settings, run.project))
    except OpError:
        repo = ""  # its repo left the engine: the run ends read at its own root, and its worktree stays where it is
    ref = FlowRef(repo=repo or run.root, project_id=run.project, process=run.process)
    with flow_acts.merged(ref, run.id) as project:
        await asyncio.to_thread(factory_flow.close, project, run.id, "stopped", who=who)
    await flow_acts.FlowActivities(client, settings).after_end(FlowStepInput(ref=ref, run_id=run.id))
    if (wait := factory_runlog.waiting(run)) and wait.about:  # it waited on a pull request: its stream may go
        from engine import prlisten

        await prlisten.look(client, run.project)
    if repo and run.root:
        paths = flow_acts.flow_paths(settings, ref, run.id)
        if (Path(paths.worktree) / ".git").exists():
            await repo_acts.remove_worktree(StepInput(repo=ref.repo, paths=paths))
    log_action(settings, who, "flow-stop", f"{run.project}/{run.process}/{run.id}", said["at"], "stopped")
    return said


async def answer_flow(client: Client, settings: EngineSettings, run_id: str, step: str, outcome: str,
                      who: Who = "cli", ticked: set[int] | bool = False, person: bool = True, note: str = "",
                      discussed: bool = False) -> str:
    """Answer a run's wait for a person (a human step, an agent's question): one `answer` Update on the run's open
    workflow, which records it (`flow_answer`, with who answered and whether a person did) and goes on; it never starts
    a workflow. Approve needs every box of the decision's form ticked (`ticked`: their indexes, or True for all), and a
    person: a script's token can't give the yes a production step relies on. The answer's rules (flow.answer_refusal)
    are previewed here with the same words, so a refused one sends nothing; the authority is the workflow's activity.
    The Update's id is the wait's own (run, step, attempt): a double click and a client's retry after a timeout are the
    same Update to the server, and a second, different answer to the wait is told who answered first.
    `discussed`: the answer records a person's discussion (engine/discuss.py), whose revise step then runs no first
    session; any other answer waits while a discussion is open or left changes no answer has recorded."""
    if outcome == "approved" and not person:
        raise OpError("an approval is a person's: a script's token can't give it (make a person's token, --kind person)")
    run = factory_runlog.get(run_id)
    if run is None:
        raise OpError(f"no run {run_id}")
    item = next((i for i in inbox(settings, handled=True) if i["run"] == run_id), None)
    if item is None or item["step"] != step:
        raise OpError(f"run {run_id} is not waiting for {step}")
    if item.get("unread"):
        raise OpError(f"whether run {run_id} waits for {step} is unknown: {item['unread']}")
    if said := factory_flow.answer_refusal(item["outcomes"], item["approve_note"], outcome, person, note):
        raise OpError(said)
    if outcome == "approved" and ticked is not True:
        if left := [b for i, b in enumerate(item.get("boxes") or []) if i not in (ticked or set())]:
            raise OpError("tick every box of the form before you approve: " + "; ".join(left))
    if factory_agentsession.waiting_kind(run_id, step) == factory_agentsession.OVERDUE:  # its session works on
        if outcome == factory_flow.STOP:
            await stop_run(client, settings, run_id, who)
        else:  # keep waiting: the question goes; the next bound its session declares may ask again
            factory_agentsession.answer(run_id, step, outcome, str(who))
            log_action(settings, who, "flow-answer", f"{run.project}/{run.process}/{run_id}.{step}", None, outcome)
        return str(run.workflow or "")
    if discussed:
        discuss.answered(run_id)  # before the flow starts: its revise step takes the work as done
    elif discuss.is_open(run_id):
        raise OpError(discuss.OPEN)
    elif discuss.pending(run_id).exists():
        if discuss.changed(run_id, Path(run.root)):
            raise OpError("a discussion left changes that are not recorded: run "
                          f"`factory engine flow discuss {run_id}` again")
        discuss.pending(run_id).unlink(missing_ok=True)  # it changed nothing: nothing to credit
    attempt = run.open_step.attempt if run.open_step else 1
    workflow_id = run_workflow(settings, run)
    ask = factory_flow.ask_seq(run_id, step)
    given = AnswerInput(run_id=run_id, step=step, attempt=attempt, outcome=outcome, note=note, who=str(who),
                        person=person, ask=ask)
    update_id = answer_update_id(run_id, step, attempt, ask)
    handle = client.get_workflow_handle(workflow_id)
    described = await _described(handle)
    if described is None and workflow_id != run.workflow and run.workflow:
        # a coalesced flow's pass hands the run to its own workflow: until that pass is over the hand-off may not exist
        # yet, so the pass is let finish (its `settled` returns when it ends) and the run's workflow read again
        await _settled(client.get_workflow_handle(run.workflow), run_id, f"settled/hand-off/{update_id}")
        described = await _described(handle)
    if described is None:
        if await released_since(client, (workflow_id,), await current_since(client)):
            raise OpError(f"run {run_id} was released for an older build: answer it there once that build is current, "
                          "or take the release back to answer it on this build (`factory engine do take-back-release`)")
        raise OpError(f"run {run_id} waits but its workflow is not open: `factory engine reconcile` opens it")
    info = described.raw_description.workflow_execution_info
    # the run's build must be polled: a worker that is down would leave the Update waiting for nobody
    build = info.versioning_info.deployment_version.build_id
    if build and build not in await pollers(client):
        raise OpError(f"the engine's worker for build {build} is not running: run {run_id} cannot take the answer now")
    # the run log shows a wait one activity before the workflow waits on it (the step that asks, then `flow_wait`):
    # the answer goes once the workflow's own state does (read your writes, as recorded.confirmed), so it is never
    # refused for coming early. `settled` returns at once when the workflow waits, and when it moves or ends
    settling = await _settled(handle, run_id, f"settled/{described.run_id}/{update_id}")
    if settling is not None and settling.state == "ended":
        raise OpError(_what_the_run_log_shows(run_id, step))
    got: Answered | None = None
    # the face holds the machine until the Update returns: by then `flow_answer` recorded the answer, and the run is in
    # flight on the worker's own hold (engine/awake.py), so no moment is left unheld (as recorded.confirmed)
    held = machine.keep_awake(os.getpid())
    try:
        got = await _send_answer(handle, given, update_id, run_id, step, attempt)
    finally:
        machine.stop(held)
    if (got.outcome, got.who) != (outcome, str(who)):  # the wait was answered first, by another answer
        raise OpError(f"already answered by {got.who}: {got.outcome}")
    log_action(settings, who, "flow-answer", f"{run.project}/{run.process}/{run_id}.{step}", None, outcome)
    return workflow_id


async def _described(handle: Any) -> Any:
    """Temporal's description of the run's workflow while it is open; None when it is not (gone, or closed)."""
    try:
        described = await handle.describe()
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            return None
        raise
    open_ = described.raw_description.workflow_execution_info.status == \
        WorkflowExecutionStatus.WORKFLOW_EXECUTION_STATUS_RUNNING
    return described if open_ else None


async def _settled(handle: Any, run_id: str, update_id: str) -> Settling | None:
    """The workflow's `settled` for this run: when it waits, moves or ends. None when it cannot answer for the run (it
    has ended, or drives another run now): the caller reads again what holds the run."""
    try:
        settling: Settling = await handle.execute_update("settled", SettledInput(run_id=run_id), id=update_id,
                                                         result_type=Settling)
        return settling
    except WorkflowUpdateFailedError:  # it drives another run, or ended while it was asked
        return None
    except RPCError as e:
        if e.status in (RPCStatusCode.NOT_FOUND, RPCStatusCode.FAILED_PRECONDITION):  # closed, or gone
            return None
        raise


async def _send_answer(handle: Any, given: AnswerInput, update_id: str, run_id: str, step: str,
                       attempt: int) -> Answered:
    """The `answer` Update sent until the run takes it, and what it recorded: one more send reaches a run that moved,
    and on a refusal or a lost result the run log decides (the answer this wait already recorded, else why not)."""
    got: Answered | None = None
    for _ in ("now", "after its move"):  # a run moves once per deploy: one more send reaches the new execution
        try:
            got = await handle.execute_update("answer", given, id=update_id, result_type=Answered)
            break
        except WorkflowUpdateFailedError as e:
            cause = e.cause
            kind = cause.type if isinstance(cause, ApplicationError) else ""
            if kind == "Moving":
                continue
            if kind in ("Refused", "Failed", "AcceptedUpdateCompletedWorkflow"):
                # what the run log holds decides: an answer this wait already recorded (this Update's, after a result
                # was lost or the run moved on), else the words of the refusal or what the run shows now
                fresh = factory_runlog.get(run_id)
                kept = factory_runlog.answer_of(fresh, update_id, step, attempt) if fresh is not None else None
                if kept is not None:
                    got = Answered(run_id=run_id, step=step, outcome=kept["outcome"], who=kept["who"], at=kept["at"],
                                   update_id=kept["update_id"])
                    break
                if kind == "Refused":
                    raise OpError(cause.message if isinstance(cause, ApplicationError) else str(e)) from e
                if kind == "Failed":
                    raise OpError(f"{cause.message if isinstance(cause, ApplicationError) else e}: answer again") from e
                raise OpError(_what_the_run_log_shows(run_id, step)) from e
            raise
    else:
        raise OpError(f"run {run_id} is moving to new code: answer again")
    assert got is not None
    return got


def answer_update_id(run_id: str, step: str, attempt: int, ask: int = 0) -> str:
    """The `answer` Update's id: the wait's own (run, step, attempt, and `/q<n>` for an agent's nth question in that
    attempt: flow.ask_seq), so every send of an answer to one wait (a double click, a client's retry after a timeout)
    is one Update to the server, and the next question of the same attempt is another."""
    return f"answer/{run_id}/{step}/{attempt}" + (f"/q{ask}" if ask else "")


def run_workflow(settings: EngineSettings, run: Any) -> str:
    """The workflow that holds the run's wait: its own, or `<prefix>/<run>` when it was driven by a coalesced flow's
    `/one` (a run that waits is handed to its own workflow there)."""
    if run.workflow and not run.workflow.endswith(f"/{flow_acts.ONE}"):
        return str(run.workflow)
    ref = FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project, process=run.process)
    return f"{ref.workflow_prefix}/{run.id}"


def _what_the_run_log_shows(run_id: str, step: str) -> str:
    """What the run log says of a step's wait, in words, for a face whose Update ended with the workflow."""
    run = factory_runlog.get(run_id)
    if run is None or run.ended:
        return f"run {run_id} ended"
    return f"run {run_id} went on: step {step} is no longer waiting"


# ---- a person's pause of a running step: Temporal's Activity pause; the run log's mark is its projection ------------

def _step_activities() -> tuple[str, ...]:
    from engine.workflows.flow import STEP_ACTIVITIES  # the workflows import the sandbox's passthroughs: only when asked

    return STEP_ACTIVITIES


def pause_preview(settings: EngineSettings, run_id: str) -> dict[str, Any]:
    """What a pause would do, from the run log alone: the step, and that its session keeps its work. A run that waits
    (for a person, or held: flow.wait_of says) has no step at work: refused with what it waits for."""
    run = factory_runlog.get(run_id)
    if run is None or run.ended or run.open_step is None:
        raise OpError(factory_flow.pause_refusal(run_id, None))
    if (wait := factory_flow.wait_of(run)) is not None:
        raise OpError(factory_flow.pause_refusal(run_id, wait))
    return {"pauses": f"step {run.open_step.step} of run {run_id}",
            "effect": "its session stops at its next check, its work is kept, and unpause continues it in the same session"}


def unpause_preview(settings: EngineSettings, run_id: str) -> dict[str, Any]:
    """What an unpause would do, from the run log alone: the step it lets go on (Temporal's own pause decides at the
    unpause itself, `unpause_run`)."""
    run = factory_runlog.get(run_id)
    if run is None or run.ended:
        raise OpError(f"run {run_id} is not paused")
    mark = factory_runlog.paused(run)
    step = mark.step if mark is not None else run.open_step.step if run.open_step else ""
    return {"unpauses": f"step {step} of run {run_id}",
            "effect": "its held attempt runs and the step goes on in its own session; if the step was not really "
                      "paused, the paused label is removed and nothing else changes"}


async def _step_activity(client: Client, settings: EngineSettings, run: Any) -> tuple[str, Any | None]:
    """(workflow id, the run's pending step activity or None) as Temporal describes it."""
    if not run.workflow:
        raise OpError(f"run {run.id} has no workflow: it cannot be paused")
    workflow_id = run_workflow(settings, run)
    try:
        described = await client.get_workflow_handle(workflow_id).describe()
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            raise OpError(f"run {run.id}'s workflow is not open") from e
        raise
    if described.raw_description.workflow_execution_info.status != \
            WorkflowExecutionStatus.WORKFLOW_EXECUTION_STATUS_RUNNING:
        raise OpError(f"run {run.id}'s workflow is not open")
    steps = _step_activities()
    pending = [p for p in described.raw_description.pending_activities if p.activity_type.name in steps]
    return workflow_id, (pending[0] if pending else None)


async def pause_run(client: Client, settings: EngineSettings, run_id: str, who: Who = "cli",
                    note: str = "") -> dict[str, Any]:
    """Pause the run's running step with Temporal's Activity pause. The mark is written first (`pausing`: a face reads its
    own write) and removed if Temporal refuses; the activity stops at its next check and its retry is held until unpaused."""
    said = pause_preview(settings, run_id)
    run = factory_runlog.get(run_id)
    assert run is not None and run.open_step is not None
    workflow_id, pending = await _step_activity(client, settings, run)
    if pending is None:
        raise OpError(f"run {run_id} is not running a step: it waits, or runs between steps")
    if not await asyncio.to_thread(factory_runlog.pause, run_id, run.open_step.step, pending.activity_id, str(who), note):
        return {**said, "already": "a pause of this step stands"}
    try:
        await client.workflow_service.pause_activity(PauseActivityRequest(
            namespace=NAMESPACE, execution=WorkflowExecution(workflow_id=workflow_id), id=pending.activity_id,
            identity=str(who), reason=note or "paused by a person"))
    except Exception:
        await asyncio.to_thread(factory_runlog.unpause, run_id, run.open_step.step)
        raise
    log_action(settings, who, "flow-pause", f"{run.project}/{run.process}/{run_id}", None, note or "paused")
    return said


async def unpause_run(client: Client, settings: EngineSettings, run_id: str, who: Who = "cli") -> dict[str, Any]:
    """Lift the pause, as Temporal holds it: the held retry runs and the step goes on in its own session. A mark with no
    pause in Temporal behind it is cleared and said."""
    run = factory_runlog.get(run_id)
    if run is None or run.ended:
        raise OpError(f"run {run_id} is not paused")
    marked = factory_runlog.paused(run) is not None
    try:
        workflow_id, pending = await _step_activity(client, settings, run)
    except OpError:
        if not marked:
            raise OpError(f"run {run_id} is not paused") from None
        workflow_id, pending = "", None  # no workflow holds a pause: the mark alone is cleared
    from temporalio.api.enums.v1 import PendingActivityState

    held = pending is not None and pending.state in (  # paused, or asked to and the step has not stopped yet
        PendingActivityState.PENDING_ACTIVITY_STATE_PAUSED, PendingActivityState.PENDING_ACTIVITY_STATE_PAUSE_REQUESTED)
    if not held and not marked:
        raise OpError(f"run {run_id} is not paused")
    if held:
        assert pending is not None
        await client.workflow_service.unpause_activity(UnpauseActivityRequest(
            namespace=NAMESPACE, execution=WorkflowExecution(workflow_id=workflow_id), id=pending.activity_id,
            identity=str(who)))
    await asyncio.to_thread(factory_runlog.unpause, run_id)
    log_action(settings, who, "flow-unpause", f"{run.project}/{run.process}/{run_id}", None, "unpaused")
    step = run.open_step.step if run.open_step else ""
    return ({"unpauses": f"step {step} of run {run_id}"} if held else
            {"cleared": f"run {run_id} was not really paused: the paused label is removed and nothing else changes"})


async def _paused_in_temporal(client: Client) -> set[str]:
    """The workflows the server lists with a paused activity (`TemporalPauseInfo`); a server that cannot list them so
    gives none: `keep_pauses` then repairs the runs that carry a mark, and a pause made elsewhere reaches its mark at
    the step's next beat (activities/agent.py)."""
    try:
        return {wf.id async for wf in client.list_workflows(
            "ExecutionStatus = 'Running' AND TemporalPauseInfo IS NOT NULL")}
    except RPCError as e:
        if e.status in (RPCStatusCode.INVALID_ARGUMENT, RPCStatusCode.UNIMPLEMENTED):
            return set()
        raise


async def keep_pauses(client: Client, settings: EngineSettings) -> list[str]:
    """Make each run's pause mark equal Temporal's pause, at every reconcile: a mark with no paused step activity behind
    it goes; a paused step activity with no mark gets one, who and why from its pause info. A read that fails is said."""
    from temporalio.api.enums.v1 import PendingActivityState

    try:
        listed = await _paused_in_temporal(client)
    except RPCError as e:
        return [f"could not read Temporal, so no pause mark was checked: {e.message}"]
    out = []
    for run in await asyncio.to_thread(factory_runlog.open_runs):
        if not run.workflow or not (factory_runlog.paused(run) is not None or run_workflow(settings, run) in listed):
            continue
        try:
            _, pending = await _step_activity(client, settings, run)
        except OpError:
            pending = None
        except RPCError as e:
            out.append(f"could not read run {run.id}'s workflow, so its pause mark was not checked: {e.message}")
            continue
        mark = factory_runlog.paused(run)
        if pending is None or not pending.paused:
            if mark is not None:
                await asyncio.to_thread(factory_runlog.unpause, run.id)
                out.append(f"cleared the pause mark of run {run.id}: Temporal holds no pause of its step")
            continue
        if mark is None and run.open_step is not None:
            manual = pending.pause_info.manual
            await asyncio.to_thread(factory_runlog.pause, run.id, run.open_step.step, pending.activity_id,
                                    manual.identity or "Temporal's UI", manual.reason)
            if pending.state == PendingActivityState.PENDING_ACTIVITY_STATE_PAUSED:  # the attempt has stopped
                await asyncio.to_thread(factory_runlog.pause_stopped, run.id, run.open_step.step, pending.activity_id)
            out.append(f"marked run {run.id} paused: Temporal holds a pause of its step {run.open_step.step}")
    return out


# ---- a session's watch of its run: a long-poll Update the workflow's own state answers -----------------------------

# what watch_run answers, each key with its sentence (the `flow-watch` read's answer): always, then by its state
WATCH_KEYS: tuple[tuple[str, str], ...] = (
    ("run", "the run's id"), ("state", "waits, ended or failed; still when the face's bound passed: ask again"))
WATCH_STATE_KEYS: tuple[tuple[str, str], ...] = (
    ("kind", "what kind of wait"), ("waits_for", "who it waits for"), ("step", "the step it is at"),
    ("says", "where it stands, in words"), ("asks", "what it asks"), ("since", "since when it waits"),
    ("late", "how late it waits past its reminder, in words"), ("command", "the command that answers it"),
    ("result", "how it ended"))


async def watch_run(client: Client, settings: EngineSettings, run_id: str) -> dict[str, Any]:
    """Return when the run needs a person, ends or fails, with what it asks and the command that answers it: the run log
    says which (`flow.wait_of`). No poll and no timer: the workflow's own state decides; the face's bound answers `still`.
    The Update's id is drawn from the workflow's own count of its waits' turns, so a watch repeated or abandoned attaches
    to the one in flight."""
    run = factory_runlog.get(run_id)
    if run is None:
        raise OpError(f"no run {run_id}")
    while not run.ended and run.workflow:
        handle = client.get_workflow_handle(run_workflow(settings, run))
        try:
            described = await handle.describe()
        except RPCError as e:
            if e.status != RPCStatusCode.NOT_FOUND:
                raise
            break  # no workflow holds it (one reconcile opens): the run log says how it stands
        info = described.raw_description.workflow_execution_info
        if info.status != WorkflowExecutionStatus.WORKFLOW_EXECUTION_STATUS_RUNNING:
            break
        # the wait's turn as the workflow counts it (`status`: each wait opened, answered or closed, each pause): a
        # watch repeated or abandoned within one turn is the same Update, so at most one is in flight per turn, and
        # an earlier turn's result never answers a later watch
        try:
            turns = str((await handle.query("status")).get("turns", ""))
        except (RPCError, WorkflowQueryFailedError) as e:
            raise OpError(f"run {run_id}'s workflow cannot say where it is now ({e}): watch again") from e
        update_id = f"settled/{described.run_id}/{run_id}/{turns}"
        try:
            settling = await handle.execute_update("settled", SettledInput(run_id=run_id), id=update_id,
                                                   result_type=Settling)
        except WorkflowUpdateFailedError as e:  # the workflow ended while it waited: the run log says how
            if not (isinstance(e.cause, ApplicationError) and e.cause.type == "AcceptedUpdateCompletedWorkflow"):
                raise
            break
        except RPCError as e:
            if e.status != RPCStatusCode.NOT_FOUND:  # closed between the describe and the Update
                raise
            break
        if settling.state != "moving" and settling.run_id == run_id:
            break
        run = factory_runlog.get(run_id) or run  # follow the run to its new execution or its own workflow
    fresh = factory_runlog.get(run_id)
    assert fresh is not None
    if fresh.ended:
        return {"run": run_id, "state": "failed" if fresh.result == "failed" else "ended", "result": fresh.result or ""}
    wait = factory_flow.wait_of(fresh, _resolver(settings))  # judged late as every engine face judges it
    if wait is None or wait.kind not in factory_flow.PERSON_KINDS:  # it goes on by itself (a hold, or between steps)
        return {"run": run_id, "state": "still"}
    return {"run": run_id, "state": "waits", "kind": wait.kind, "waits_for": factory_flow.wait_words(wait),
            "step": wait.step, "says": wait.says, "asks": wait.asks, "since": wait.since,
            "late": factory_flow.late_words(wait, settings.zone), "command": factory_brief.command_for(wait, fresh)}


# ---- runs that wait with no workflow open: reconcile opens one, previewed first ------------------------------------

async def runs_without_workflow(client: Client, settings: EngineSettings,
                                released: bool = False) -> list[tuple[Any, str]]:
    """Every open run that needs a workflow and has none Running, with the workflow id each would get: a run the run log
    shows waiting for a person or an agent's question, and any open run of the old session executor (it is taken over).
    A run whose wait `release_waits` let go for an older build since this build was made current is left out; with
    `released`, only those are listed (what `take_back_release` opens again). The one reader behind `keep_waits` and
    the previews of reconcile and take-back-release. It reads and changes nothing; a read of Temporal that fails raises
    (nothing is assumed)."""
    running = {wf.id async for wf in client.list_workflows(
        "WorkflowType = 'FlowWorkflow' AND ExecutionStatus = 'Running'")}
    since: datetime | None = None
    asked_since = False
    found = []
    for run in await asyncio.to_thread(factory_runlog.open_runs):
        if run.executor == factory_runlog.DOCTOR_EXECUTOR:  # factory doctor drives its own run: no workflow is its
            continue
        old = run.executor == factory_runlog.SESSION_EXECUTOR
        if not old:
            wait = factory_flow.wait_of(run)
            if wait is None or wait.kind not in factory_flow.ANSWER_KINDS:
                continue
        try:
            ref = FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project, process=run.process)
        except OpError:
            continue  # its project left the engine: no workflow of the engine can hold it
        own = f"{ref.workflow_prefix}/{run.id}"
        named = run.workflow if run.workflow and not run.workflow.endswith(f"/{flow_acts.ONE}") else ""
        if own in running or (named and named in running):
            continue
        if not asked_since:  # once per pass, and only when some run has no workflow
            since, asked_since = await current_since(client), True
        if await released_since(client, dict.fromkeys(i for i in (own, named) if i), since) != released:
            continue  # released for an older build (`release_waits`): that build answers it, unless taken back
        found.append((run, own))
    return found


async def released_since(client: Client, workflow_ids: Iterable[str], since: datetime | None) -> bool:
    """Whether the latest execution of one of `workflow_ids` let its wait go for an older build (its memo's RELEASED_AT,
    `release`) after the current build was made current (`since`; None before any was: every release holds). Read by
    describe, which is consistent with the workflow's own state, never a listing. A build made current after the
    release (the older one, or a newer one going forward again) takes the wait over its own way."""
    from engine.workflows.flow import RELEASED_AT  # the workflows import the sandbox's passthroughs: only when asked

    for workflow_id in workflow_ids:
        try:
            described = await client.get_workflow_handle(workflow_id).describe()
        except RPCError as e:
            if e.status == RPCStatusCode.NOT_FOUND:
                continue
            raise
        if described.raw_description.workflow_execution_info.status != \
                WorkflowExecutionStatus.WORKFLOW_EXECUTION_STATUS_COMPLETED:
            continue
        at = (await described.memo()).get(RELEASED_AT)
        if at and (since is None or datetime.fromisoformat(str(at)) > since):
            return True
    return False


async def keep_waits(client: Client, settings: EngineSettings, released: bool = False) -> list[str]:
    """A workflow for each run `runs_without_workflow` lists (with `released`, the runs whose wait was released, which
    it lists then): it takes the run over (`resume`), then waits open and reminds, or goes on. USE_EXISTING makes a
    second pass start nothing. A read that fails is said, and nothing is started."""
    from engine.workflows import FlowWorkflow

    try:
        found = await runs_without_workflow(client, settings, released)
    except RPCError as e:
        return [f"could not read Temporal, so no waiting run was checked: {e.message}"]
    for run, workflow_id in found:
        ref = FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project, process=run.process)
        inp = FlowInput(ref=ref, run_id=run.id, target=run.target, subject=run.subject, who=run.who or "factory",
                        trigger="resume")
        await client.start_workflow(FlowWorkflow.run, inp, id=workflow_id, task_queue=TASK_QUEUE,
                                    search_attributes=attributes.at_start(inp),
                                    id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
                                    id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE)
        await recorded.confirmed(client, workflow_id)  # its take-over is in the run log: a face reads the run anew
    return [f"opened a workflow for {ui_fmt.plural(len(found), 'run')} that had none"] if found else []


def without_workflow_lines(found: Sequence[tuple[Any, str]]) -> list[str]:
    """The reconcile preview's words for `runs_without_workflow`'s list: each run, its flow, its step, how long it has
    waited and the workflow it would get; "n runs, none started yet"."""
    now = time.time()
    lines = []
    for run, workflow_id in found:
        wait = factory_flow.wait_of(run)
        since = _ts(wait.since if wait else run.started)
        waited = f", waiting {ui_fmt.ago(now - since)}" if since else ""
        step = f" at {wait.step}" if wait and wait.step else ""
        old = " (taken over from a session)" if run.executor == factory_runlog.SESSION_EXECUTOR else ""
        lines.append(f"would open {workflow_id} for run {run.id} ({run.process}{step}{waited}){old}")
    lines.append(f"{ui_fmt.plural(len(found), 'run')}, none started yet")
    return lines


async def reconcile_preview(client: Client, settings: EngineSettings) -> dict[str, Any]:
    """What `reconcile` would open: the same list `keep_waits` then starts (`runs_without_workflow`)."""
    try:
        found = await runs_without_workflow(client, settings)
    except RPCError as e:
        raise OpError(f"could not read Temporal: {e.message}") from e
    return {"opens": without_workflow_lines(found)}


async def release_waits(client: Client, settings: EngineSettings, preview: bool = False, who: Who = "cli") -> list[str]:
    """Going back to a build older than open waits (this change reverted): run on this build before the older one is
    made current. Each workflow that waits for a person's answer (FactoryWait one of `flow.ANSWER_KINDS`, what
    `keep_waits` and every wait since opened) is asked to let its wait go itself, the `release` Update: its own state
    decides (a listing may be stale), an answer being recorded wins, its handlers drain, and it ends with the run log as
    it was, the one record of the wait, so the older build answers it its own way and no workflow is left pinned to this
    build. The release is kept in its memo, so this build's reconcile opens none of them again (`released_since`) until
    a person takes it back (`take_back_release`). A paused step is named, never released: unpause it first (an older
    build has no unpause). A start or a support signal waiting for a build, a hold and a step at work finish on this
    build, which stays up while they do. `preview`: what it would release, releasing nothing. The Update needs a worker
    of the workflow's build: one whose build no worker polls is said and left, never sent to (it would wait for nobody),
    and each Update waits at most the engine's liveness bound (`heartbeat_timeout_seconds`, how long a worker that is up
    may go unheard), so a worker lost mid-release holds up no other. A failed listing is said and releases nothing; each
    workflow's refusal or failure is said and the rest go on; what was released is logged even when a later one
    fails."""
    try:
        found = [wf async for wf in client.list_workflows(
            f"WorkflowType = 'FlowWorkflow' AND ExecutionStatus = 'Running' AND {attributes.WAIT.name} IS NOT NULL")]
    except RPCError as e:
        return [f"could not read Temporal, so no wait was released: {e.message}"]
    bound = timedelta(seconds=settings.heartbeat_timeout_seconds)
    polled: dict[str, datetime] | None = None
    lines: list[str] = []
    ended: list[str] = []
    seen: set[str] = set()
    try:
        for wf in found:
            kind = wf.typed_search_attributes.get(attributes.WAIT) or ""
            run_id = wf.typed_search_attributes.get(attributes.RUN) or ""
            if wf.id in seen:  # a listing may still hold an execution that went on as new
                continue
            seen.add(wf.id)
            if kind == "paused":
                lines.append(f"left {wf.id}: run {run_id} is paused: unpause it before going back")
                continue
            if kind not in factory_flow.ANSWER_KINDS or not run_id:
                continue
            if preview:
                lines.append(f"would release {wf.id}: run {run_id} keeps its wait in the run log")
                continue
            handle = client.get_workflow_handle(wf.id)
            try:  # the workflow's latest execution: its own state decides, never the listing
                described = await _described(handle)
                if described is None:  # closed since it was listed: nothing waits there
                    lines.append(f"left {wf.id}: it has ended already, so nothing waits in it")
                    continue
                build = described.raw_description.workflow_execution_info.versioning_info.deployment_version.build_id
                if polled is None:  # once per pass, and only when some workflow is to be asked
                    polled = await pollers(client)
                if build and build not in polled:
                    lines.append(f"could not release {wf.id}: the engine's worker for build {build} is not running")
                    continue
                await handle.execute_update("release", result_type=str, rpc_timeout=bound)
            except WorkflowUpdateFailedError as e:
                lines.append(f"left {wf.id}: {getattr(e.cause, 'message', '') or e.cause or e}")
                continue
            except WorkflowUpdateRPCTimeoutOrCancelledError:
                lines.append(f"could not release {wf.id}: its worker did not answer within "
                             f"{ui_fmt.duration(bound.total_seconds())}; if it releases later the release still "
                             "holds; run release-waits again to see")
                continue
            except RPCError as e:
                if e.status == RPCStatusCode.NOT_FOUND:  # closed since it was described: nothing waits there
                    lines.append(f"left {wf.id}: it has ended already, so nothing waits in it")
                else:
                    lines.append(f"could not release {wf.id}: {e.message}")
                continue
            ended.append(wf.id)
            lines.append(f"released {wf.id}: run {run_id} keeps its wait in the run log")
    finally:
        if ended:
            log_action(settings, who, "release-waits", "workflows", None, ended)
    return lines or ["no run waits for an answer in a workflow: nothing to release"]


async def take_back_release(client: Client, settings: EngineSettings, preview: bool = False,
                            who: Who = "cli") -> list[str]:
    """Take a release back on this build: when going back was dropped (the revert not merged) or the older build's
    deploy failed, the runs `release_waits` let go would wait with no answer until another build is made current. This
    opens a workflow on this build for each again (`keep_waits` over the released runs, `runs_without_workflow`), which
    takes its run over and waits open, so this build answers it; its latest execution is then open, so the release no
    longer holds. `preview`: what it would open, opening nothing. A read that fails is said and opens nothing."""
    if preview:
        try:
            found = await runs_without_workflow(client, settings, released=True)
        except RPCError as e:
            raise OpError(f"could not read Temporal: {e.message}") from e
        return without_workflow_lines(found) if found else ["no released wait: nothing to take back"]
    said = await keep_waits(client, settings, released=True)
    if said and said[0].startswith("opened"):
        log_action(settings, who, "take-back-release", "workflows", None, said[0])
    return said or ["no released wait: nothing to take back"]


async def stray_waits(client: Client) -> list[str]:
    """A Running workflow whose FactoryWait says it waits while the run log shows its run not waiting: a line naming
    the run (the two disagree; neither is fixed silently). A start waiting for the build has no run and is not one."""
    out = []
    try:
        async for wf in client.list_workflows(
                f"WorkflowType = 'FlowWorkflow' AND ExecutionStatus = 'Running' AND {attributes.WAIT.name} IS NOT NULL"):
            kind = (wf.typed_search_attributes.get(attributes.WAIT) or "")
            run_id = wf.typed_search_attributes.get(attributes.RUN) or ""
            if kind == "build" or not run_id:
                continue
            run = await asyncio.to_thread(factory_runlog.get, run_id)
            if run is None or factory_flow.wait_of(run) is None:
                out.append(f"workflow {wf.id} shows it waits for {kind}, but run {run_id} does not wait in the run log")
    except RPCError as e:
        out.append(f"could not read Temporal, so no wait was compared with the run log: {e.message}")
    return out


async def build_waiters(client: Client) -> list[dict[str, str]]:
    """The starts waiting for a build that reads their repo: the Running `build-wait/` workflows (the only record of
    one). A read that fails raises: the caller says it."""
    return [{"workflow": wf.id, "since": wf.start_time.isoformat() if wf.start_time else ""}
            async for wf in client.list_workflows(
                f"WorkflowType = 'FlowWorkflow' AND ExecutionStatus = 'Running' AND WorkflowId STARTS_WITH '{BUILD_WAIT}'")]


# ---- open runs that cannot move: from Temporal's visibility, never each run ----------------------------------------

@dataclass(frozen=True)
class Stuck:
    workflow: str
    run: str  # the run's id from the run log; "" when no run is recorded for the workflow
    flow: str
    why: str


@dataclass(frozen=True)
class DeploymentVersion:
    build_id: str
    name: str  # as visibility names it: `<deployment>:<build>`


async def deployment_versions(client: Client) -> list[DeploymentVersion]:
    """Every version of the engine's worker deployment the server keeps."""
    try:
        resp = await client.workflow_service.describe_worker_deployment(
            DescribeWorkerDeploymentRequest(namespace=NAMESPACE, deployment_name=DEPLOYMENT))
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:  # no worker has polled yet
            return []
        raise
    return [DeploymentVersion(b, f"{DEPLOYMENT}:{b}") for s in resp.worker_deployment_info.version_summaries
            if (b := s.deployment_version.build_id)]


async def last_task_failure(client: Client, workflow_id: str, run_id: str) -> str:
    """The cause and message of the workflow's last `WorkflowTaskFailed` event, read from its history newest first."""
    from temporalio.api.enums.v1 import EventType, WorkflowTaskFailedCause
    from temporalio.api.workflowservice.v1 import GetWorkflowExecutionHistoryReverseRequest

    token = b""
    while True:
        resp = await client.workflow_service.get_workflow_execution_history_reverse(
            GetWorkflowExecutionHistoryReverseRequest(namespace=NAMESPACE, execution=WorkflowExecution(
                workflow_id=workflow_id, run_id=run_id), next_page_token=token))
        for event in resp.history.events:
            if event.event_type == EventType.EVENT_TYPE_WORKFLOW_TASK_FAILED:
                failed = event.workflow_task_failed_event_attributes
                cause = WorkflowTaskFailedCause.Name(failed.cause).removeprefix("WORKFLOW_TASK_FAILED_CAUSE_")
                return f"{cause.lower().replace('_', ' ')}: {failed.failure.message[:300]}"
        token = resp.next_page_token
        if not token:
            return "its last failure is not in its history"


async def stuck_runs(client: Client, settings: EngineSettings) -> list[Stuck]:
    """Each Running workflow of the engine that cannot move, from what Temporal's visibility holds: a workflow task that
    keeps failing (`TemporalReportedProblems`) or a pinned deployment version no worker polls. Only those are described,
    under the engine's own concurrency. A read that fails raises: the caller says "unknown", never "none"."""
    polled = set(await pollers(client))
    versions = [v for v in await deployment_versions(client) if v.build_id not in polled]
    failing = [wf async for wf in client.list_workflows(
        "ExecutionStatus = 'Running' AND TemporalReportedProblems IS NOT NULL")]
    orphaned = [(wf, v) for v in versions async for wf in client.list_workflows(
        f"ExecutionStatus = 'Running' AND TemporalWorkerDeploymentVersion = '{v.name}'")]

    async def named(wf: Any, why: str) -> Stuck:
        run = await asyncio.to_thread(factory_runlog.of_workflow, wf.id)
        return Stuck(wf.id, run.id if run else "", run.process if run else "", why)

    async def failing_one(wf: Any) -> Stuck:
        return await named(wf, f"its workflow task fails: {await last_task_failure(client, wf.id, wf.run_id)}")

    async def orphaned_one(wf: Any, v: DeploymentVersion) -> Stuck:
        return await named(wf, f"it is pinned to build {v.build_id}, which no worker polls: the next "
                               f"`factory engine reconcile` moves it to the current build, or start that build's worker")

    return list(await fanout.gather(settings.at_once.temporal,
                                    [failing_one(wf) for wf in failing] + [orphaned_one(wf, v) for wf, v in orphaned]))


async def emit_event(client: Client, settings: EngineSettings, event: str, repo: str = "",
                     data: dict[str, str] | None = None, who: Who = "cli", person: bool = True) -> EmitResult:
    """An event by hand (`factory engine emit`): every flow listening for it starts, each run recorded as who sent
    it."""
    root = str(Path(repo).expanduser().resolve()) if repo else ""
    result = await flow_acts.emit(client, settings, EmitInput(event=event, repo=root, data=data or {}, who=who,
                                                              person=person))
    log_action(settings, who, "emit", event, None, {"repo": root, "started": result.started})
    await fanout.gather(settings.at_once.temporal, (flow_acts.started(client, w) for w in result.started))  # each run in the record
    return result


# ---- costs: the Desk's view of spend (sfactory/cost.py: the same records, prices, org and budgets) ----------------

@dataclass(frozen=True)
class CostsView:
    days: int | None = field(metadata={
        "says": "the window counted back from today, in days (null: every day since the first spend)"})
    total: dict[str, Any] = field(metadata={"says": "the window's spend: cost, tokens and sessions"})
    today: float = field(metadata={"says": "today's cost"})
    by_day: list[tuple[str, float]] = field(metadata={
        "says": "each day of the window, oldest first: the date and its cost"})
    by_department: list[tuple[str, dict[str, Any]]] = field(metadata={"says": "each department: its name and its spend"})
    by_project: list[tuple[str, dict[str, Any]]] = field(metadata={"says": "each project: its id and its spend"})
    by_model: list[tuple[str, dict[str, Any]]] = field(metadata={"says": "each model: its name and its spend"})
    by_task: list[tuple[str, dict[str, Any]]] = field(metadata={
        "says": "each task, as \"project · task\", and its spend"})
    meters: list[dict[str, Any]] = field(metadata={
        "says": "this month's budget meters: each budget, what it counts and how much is spent"})
    project_names: dict[str, str] = field(default_factory=dict, metadata={
        "says": "each project as a page names it, by its id"})
    weeks: dict[str, tuple[float, float]] = field(default_factory=dict, metadata={
        "says": "each project's cost over the last 7×24 h and the 7×24 h before"})


def costs_view(settings: EngineSettings, days: int | None = None, kept: Any = None) -> CostsView:
    """Agent spend, every day since the first or over the last `days`, as the costs page counts it, with this month's
    budget meters. `kept`: what this reader read last (usage.Kept), so a read again costs what changed."""
    cost = factory_cost
    now = datetime.now(settings.zone)  # a day is the engine's day, as everywhere on its pages
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    cs = cost.load()
    week = timedelta(seconds=ui_fmt.WEEK)
    if days is None:
        read = [r for r in cost.session_records(cs, kept=kept) if r.source == "session"]
        since = min((r.ts.astimezone(now.tzinfo) for r in read), default=now).replace(
            hour=0, minute=0, second=0, microsecond=0)
    else:
        since = midnight - timedelta(days=days - 1)
        read = [r for r in cost.session_records(cs, since=min(since, now - 2 * week), kept=kept)
                if r.source == "session"]
    records = [r for r in read if r.ts >= since]
    _, found = cost.evaluate(cs, now)
    per_day: dict[str, float] = {(since.date() + timedelta(days=i)).isoformat(): 0.0
                                 for i in range((midnight.date() - since.date()).days + 1)}  # by date: a DST day too
    for r in records:
        day = r.ts.astimezone(now.tzinfo).strftime("%Y-%m-%d")
        if day in per_day:
            per_day[day] += r.cost_usd
    weeks: dict[str, tuple[float, float]] = {}  # two equal windows by the record's time, so a flat week reads flat
    for r in read:
        this, before = weeks.get(r.project, (0.0, 0.0))
        if now - week < r.ts <= now:
            weeks[r.project] = (this + r.cost_usd, before)
        elif now - 2 * week < r.ts <= now - week:
            weeks[r.project] = (this, before + r.cost_usd)

    names = {d.id: d.name or d.id for d in cs.org.departments}

    def grouped(by: Any) -> list[tuple[str, dict[str, Any]]]:  # every group: the Desk's list pages them
        return [(name or "—", t.as_dict()) for name, t in cost.group(records, by)]

    tasks = [r for r in records if r.task and r.task != factory_usage.NO_TASK]
    shown_as = factory_identity.labels({r.project for r in records})
    return CostsView(
        days=days, total=cost.total(records).as_dict(), today=per_day[now.strftime("%Y-%m-%d")],
        by_day=sorted(per_day.items()),
        by_department=[(names.get(n, n), t) for n, t in grouped("department")], by_project=grouped("project"),
        by_model=grouped("model"), by_task=[(name, t.as_dict()) for name, t in cost.group(
            tasks, lambda r: f"{shown_as.get(r.project, r.project)} · {r.task}")],
        project_names=shown_as, weeks=weeks,
        meters=[{"label": m.label, "window": m.window, "state": m.state, "word": m.word, "shape": m.shape,
                 "used": m.figure(m.used), "limit": m.figure(m.limit), "pct": m.pct, "hard": m.hard} for m in found])


# ---- CI (sfactory/ci): every project's CI, and where it runs --------------------------------------------------------

def ci_projects(settings: EngineSettings) -> list[tuple[Path, str]]:
    """(checkout, project id) of every project the engine serves, in engine.toml's order: each shows its CI, opted in
    or not. A checkout that is gone has no CI to show (its card on Projects says why)."""
    return [(root, project) for root in settings.repo_paths() if (project := schedules.read_committed(root).project)]


def ci_root(settings: EngineSettings, project_id: str) -> Path:
    for root, name in ci_projects(settings):
        if name == project_id:
            return root
    raise OpError(f"{project_id} is not one of the engine's repos")


def ci_snapshot(settings: EngineSettings, project_id: str) -> factory_ci_model.Snapshot:
    """The project's CI now, from the copy its feed keeps (sfactory/ci/store.py): no face asks the CI system."""
    return factory_ci.snapshot(ci_root(settings, project_id), held=True)


def tests_read(settings: EngineSettings, project_id: str) -> factory_ci_fulltests.Tests:
    """The project's full tests: what they are, where they run, this week, and their settings (one read for every
    face: the API's `tests`, the CI page's Tests part)."""
    return factory_ci_fulltests.read(ci_root(settings, project_id), held=True)


def ci_use(settings: EngineSettings, project_id: str, order: list[str] | None, who: Who = "cli") -> list[str]:
    """Set the project's live CI order (None: back to its .factory.toml) and route by it at once; logged."""
    root = ci_root(settings, project_id)
    try:
        before = factory_ci.live_order(root)
        said: list[str] = list(factory_ci.use(root, order, who=who))
    except (factory_ci_settings.CiSettingsError, factory_ci_providers.ProviderError) as e:
        raise OpError(str(e)) from None
    log_action(settings, who, "ci-use", project_id, before or "file", ",".join(order) if order else "file")
    return said


def ci_pipeline(settings: EngineSettings, project_id: str, pipeline_id: str) -> tuple[Any, Any]:
    """(the project's CI settings, one pipeline's meaning: its stages, checks and usual times), from the copy its
    feed keeps; a run the copy does not hold is asked of the CI system once. OpError when it has no such run."""
    try:
        ci_settings, found = factory_ci.pipeline(ci_root(settings, project_id), pipeline_id, held=True)
    except factory_ci_providers.ProviderError as e:
        raise OpError(str(e)) from None
    if found is None:
        raise OpError(f"{project_id}'s CI has no run {pipeline_id}")
    return ci_settings, found


def ci_tick(settings: EngineSettings, project_id: str, who: Who = "cli") -> list[str]:
    """One pass of CI control for the project now: route by its order, re-run what is stuck."""
    try:
        return list(factory_ci.tick(ci_root(settings, project_id), who=who))
    except factory_ci_providers.ProviderError as e:
        raise OpError(str(e)) from None


def _settings_texts(root: Path, cfg: Any) -> tuple[Any, str, str | None]:
    """The pair the project's settings are read at (config.revision), `.factory.toml`'s text at its code commit, and
    the config branch's `<dir>/settings.toml` at its config commit (None: the project has not moved)."""
    rev = config.revision(root, cfg.default_branch)
    return rev, config.text_at(root, rev.code) or "", config.settings_text_at(root, rev.config, cfg.sdlc.dir)


def _set_by(entry: Any) -> dict[str, str]:
    """Who set a factory-home setting last, when and why, from its change on the config branch."""
    return {"who": entry.who, "when": entry.when, "why": entry.why, "sha": entry.sha, "kind": entry.kind,
            "words": (f"carried over by the move, {factory_ui_fmt.day(entry.when)}" if entry.kind == "move"
                      else f"{entry.who}, {factory_ui_fmt.day(entry.when)}" + (f": {entry.why}" if entry.why else ""))}


# what project_settings answers, each key with its sentence (the `settings` read's answer)
SETTINGS_KEYS: tuple[tuple[str, str], ...] = (
    ("project", "the project's id"), ("ref", "the default branch's commit it was read at"),
    ("config_ref", "the config branch's commit it was read at (\"\": none)"),
    ("moved", "whether the project has moved: a live setting is on the config branch"),
    ("settings", "each setting: its home (`home`, `label`: with the code, by PR; or live, on the config branch) and "
                 "the file it is read from, its value in force, what the file says (null: the default holds), its "
                 "default, whether it is a table, whether the settings form (settings-set) changes it, and for a live "
                 "one who set it last, when and why (`set_by`; absent: the default)"))


def project_settings(settings: EngineSettings, project_id: str) -> dict[str, Any]:
    """Every setting of the project as its pair has it (config.settings_shown), each with its home's label and the
    file it is read from (confighome), who set a factory-home one last, when and why (configbranch.last_set; absent:
    the default, or set before the move), and whether the project's settings form sets it (settingskinds.writable):
    what `settings` reads."""
    root, cfg = _sdlc_repo(settings, project_id)
    rev, text, live = _settings_texts(root, cfg)
    try:
        committed = config.load_at(root, rev, project_id)
    except config.ConfigError as e:
        raise OpError(str(e)) from None
    moved = live is not None
    last = factory_configbranch.last_set(factory_configbranch.log(root)) if moved else {}
    rows = []
    for r in config.settings_shown(committed, text, live):
        home = r["home"] or factory_confighome.FACTORY
        row = r | {"writable": factory_settingskinds.writable(r["name"]),
                   "fixed": factory_settingskinds.MOVE_ONLY.get(r["name"], ""),  # why no form sets it
                   "label": factory_confighome.LABELS[home] if moved else factory_confighome.LABELS[
                       factory_confighome.CODE],
                   "file": factory_confighome.file_of(home, cfg.sdlc.dir) if moved else config.CONFIG_NAME}
        if moved and home == factory_confighome.FACTORY and (entry := last.get(r["name"])) is not None:
            row["set_by"] = _set_by(entry)
        rows.append(row)
    return {"project": project_id, "ref": rev.code, "config_ref": rev.config, "moved": moved, "settings": rows}


def project_settings_preview(settings: EngineSettings, project_id: str,
                             fields: dict[str, str]) -> list[tuple[str, str, str]]:
    """What the settings form would change, against the pair: (setting, before, after), checked by the reader every
    run uses, in the file the settings' home says (a form mixing homes is refused naming both). Nothing is
    written."""
    root, cfg = _sdlc_repo(settings, project_id)
    rev, text, live = _settings_texts(root, cfg)
    try:
        committed = config.load_at(root, rev, project_id)
        factory_home = live is not None and factory_settingskinds.home_of(
            committed, factory_settingskinds.KINDS["settings"], "", fields) == factory_confighome.FACTORY
        rows: list[tuple[str, str, str]] = factory_settingskinds.apply(
            committed, (live or "") if factory_home else text, fields)[1]
    except factory_settingskinds.REFUSALS as e:
        raise OpError(str(e)) from None
    if not rows:
        where = factory_confighome.file_of(factory_confighome.FACTORY, cfg.sdlc.dir) if factory_home \
            else config.CONFIG_NAME
        raise OpError(f"nothing to change: {where} already says that")
    return rows


async def project_settings_save(client: Client, settings: EngineSettings, project_id: str, fields: dict[str, str],
                                who: Who = "cli", person: bool = True) -> dict[str, str]:
    """The settings form's change, checked here as its preview was, then made by the settings.change flow
    (engine/settings_change.py): one commit on the config branch for a factory-home setting, one PR for a code-home
    one; logged with each setting before and after."""
    from engine import settings_change

    rows = await asyncio.to_thread(project_settings_preview, settings, project_id, fields)
    made = await settings_change.change(client, settings, project_id, "settings", "", fields, who, person)
    log_action(settings, who, "settings-set", project_id, [list(r) for r in rows], {"workflow": made["workflow"]})
    return made


# ---- the config branch: its history, an undo, and whether this build reads a change (sfactory/configbranch.py) -------

def _undo(entry: Any, blocked: Any) -> str:
    """Why a change of the config branch can't be undone here, in words; "" when it can."""
    if blocked is None:
        return ""
    if blocked is entry:
        return "the move is not undone here"
    return f"changed again on {factory_ui_fmt.day(blocked.when)} by {blocked.who}: undo that change first"


# what config_history answers, each key with its sentence (the `config-history` read's answer): always, then
# only for a moved project's page (`empty`) or a branch with a problem (`saves_refused`)
CONFIG_HISTORY_KEYS: tuple[tuple[str, str], ...] = (
    ("project", "the project's id"), ("moved", "whether the project has moved"),
    ("changes", "this page of the changes: when, its title, who and why, its run, kind, settings and files, and "
                "whether it can be undone (`undo`: why not; `blocked_by`: the change to undo first)"),
    ("total", "how many changes there are"),
    ("problem", "what is wrong with the branch (null: none): its `kind` (`lost`, `absent`, `unmarked`), `heading`, "
                "`words` naming what restores it, `consequence` for a save, `said`, and `reads_refused`"))
CONFIG_HISTORY_MAY_KEYS: tuple[tuple[str, str], ...] = (
    ("empty", "what the page says when there are none"),
    ("saves_refused", "the words every save is refused with while the problem holds"))


def config_history(settings: EngineSettings, project_id: str, page: tuple[int, int] | None = None) -> dict[str, Any]:
    """Every change on the project's config branch as last fetched, newest first: when, its title, who and why, its
    run, kind, settings and files, and whether it can be undone (`undo`: why not, `blocked_by`: the change to undo
    first); `page` (where it starts, how many): only those. A project that has not moved has none, and says so.
    `problem` (config.lost), None when there is none: its `kind` (confighome: a branch origin has lost, the readers
    reading the commit last seen; a moved project's clone with no branch, the readers refusing; or a branch the
    default branch does not say the project has moved to, the move's pull request not merged), its `heading`, its
    `words` naming what restores it, the `consequence` for a save and `said` (the words with it), the same on every
    face, and `saves_refused` and `reads_refused`, the kind's (the readers raise these words on `reads_refused`:
    config.refuse_unread); `saves_refused`, the kind's."""
    root = _engine_repo(settings, project_id).root
    state = config.lost(root)
    if state is None or not state.reads_refused:
        _sdlc_repo(settings, project_id)  # any other reason its settings don't read is this read's refusal
    problem = state.shown() if state is not None else None
    refused = state is not None and state.saves_refused
    entries = factory_configbranch.log(root)  # the branch as last fetched: none on a clone that never had it
    if not entries and problem is None:
        return {"project": project_id, "moved": False, "changes": [], "total": 0, "problem": None,
                "saves_refused": False,
                "empty": f"Settings are read from {config.CONFIG_NAME}; moving them makes changes live"}
    blocked = factory_configbranch.blocked_by(entries)
    rows = [{"sha": e.sha, "when": e.when, "day": factory_ui_fmt.day(e.when), "title": e.title, "who": e.who,
             "why": e.why, "run": e.run, "process": run.process if (run := factory_runlog.get(e.run)) else "",
             "kind": e.kind, "settings": list(e.settings), "paths": list(e.paths),
             "undo": _undo(e, blocked.get(e.sha)),
             "blocked_by": b.sha if (b := blocked.get(e.sha)) is not None and b is not e else ""} for e in entries]
    move = next((e for e in entries if e.kind == "move"), None)
    empty = (f"No change since the move on {factory_ui_fmt.day(move.when)}"
             if move is not None and len(entries) == 1 else "")
    shown = rows[page[0]:page[0] + page[1]] if page else rows
    return {"project": project_id, "moved": True, "changes": shown, "total": len(rows), "empty": empty,
            "problem": problem, "saves_refused": refused}


def config_revert_preview(settings: EngineSettings, project_id: str, commit: str) -> dict[str, Any]:
    """What undoing one change writes back: each setting or file it changed (now → after, from the change's own diff),
    whose change it undoes and why it was made, and that every run that starts after it reads the result. Refused,
    with the reason, for a change that can't be undone (the move; one a later change touched)."""
    found = [c for c in config_history(settings, project_id)["changes"] if commit and c["sha"].startswith(commit)]
    if len(found) != 1:
        raise OpError(f"{commit or 'no commit'}: not one change of {factory_confighome.BRANCH} "
                      "(GET config-history lists them)")
    change = found[0]
    if change["undo"]:
        raise OpError(change["undo"])
    rows = [row for path, now, after in factory_configbranch.undone(repo_root(settings, project_id), change["sha"])
            for row in _file_rows(path, now or "", after or "")]
    # who and when are the confirm's question (LIVE_TITLES); the commit is what the action is given, never drawn
    return {"undoes": change["title"], "made_because": change["why"] or "—", "who": change["who"], "day": change["day"],
            "commit": change["sha"], "changes": [{"where": w, "setting": s, "before": n, "after": a}
                                                 for w, s, n, a in rows], "live": True}


def _file_rows(path: str, now: str, after: str) -> list[tuple[str, str, str, str]]:
    """(where, what, now, after) for one file a change wrote: each setting of a settings file that differs, else the
    file itself (`where` names the file either way)."""
    if path.endswith(factory_confighome.SETTINGS_FILE):
        try:
            before_d, after_d = (dict(factory_confighome.leaves(tomllib.loads(t))) for t in (now, after))
        except tomllib.TOMLDecodeError:
            return [(path, "", "changed", "as before it")]
        names = sorted(set(before_d) | set(after_d))
        return [(path, ".".join(n), str(before_d.get(n, "default")), str(after_d.get(n, "default")))
                for n in names if before_d.get(n) != after_d.get(n)]
    return [(path, "", "absent" if not now else "as changed", "absent" if not after else "as before it")]


async def config_revert(client: Client, settings: EngineSettings, project_id: str, commit: str, why: str = "",
                        who: Who = "cli", person: bool = True) -> dict[str, str]:
    """Undo one change, checked as its preview was: settings.change kind `revert`, one commit on the config branch
    read by every run that starts after it. Returns once the run is recorded."""
    from engine import settings_change

    shown = await asyncio.to_thread(config_revert_preview, settings, project_id, commit)
    made = await settings_change.change(client, settings, project_id, "revert", shown["commit"], {}, who, person,
                                        why=why)
    log_action(settings, who, "config-revert", project_id,
               [[c["setting"] or c["where"], c["before"], c["after"]] for c in shown["changes"]],
               {"workflow": made["workflow"], "undoes": shown["commit"]})
    return made


# what config_check answers (the `config-check` read's answer)
CONFIG_CHECK_KEYS: tuple[tuple[str, str], ...] = (("problems", "what is wrong when it is read (none: it reads them)"),)


def config_check(settings: EngineSettings, project_id: str, code: str, files: dict[str, str]) -> dict[str, Any]:
    """Whether this build reads a config change: the branch's files (`files`, as text by their paths) laid over the
    code commit `code` as this engine's checkout has it, then read and checked as a run would (sdlc.live_problems).
    {"problems": [...]}: none when it reads them."""
    root, cfg = _sdlc_repo(settings, project_id)
    folder = cfg.sdlc.dir
    for rel in files:
        if Path(rel).is_absolute() or ".." in Path(rel).parts or \
                factory_confighome.path_home(rel, folder) != factory_confighome.FACTORY:
            raise OpError(f"{rel}: not a file of {factory_confighome.BRANCH}")
    have = subprocess.run(["git", "cat-file", "-e", f"{code}^{{commit}}"], cwd=root, capture_output=True)
    if have.returncode:
        schedules.fetch_default(root)  # a commit pushed since the engine last looked
    with tempfile.TemporaryDirectory(prefix="factory-config-check-") as tmp:
        tree = Path(tmp).resolve()
        try:
            factory_configbranch.lay_pair(root, folder, code, tree, files=files)  # the one way a pair is laid
        except factory_configbranch.ConfigBranchError as e:
            raise OpError(f"{code}: {e}") from None
        try:
            project = factory_sdlc.load(config.load(tree, project_id))
            problems = factory_sdlc.live_problems(project)
        except (config.ConfigError, factory_sdlc.SdlcError, factory_flow.FlowError) as e:
            problems = [str(e)]
    return {"problems": [p.replace(f"{tree}/", "") for p in problems]}


# what practices_view answers, each key with its sentence (the `practices` read's answer): its own, then what
# practices.shown gives (practices.SHOWN_KEYS)
PRACTICES_KEYS: tuple[tuple[str, str], ...] = (
    ("project", "the project's id"), ("ref", "the default branch's commit it was read at"),
    ("live", "whether a change of an addendum is live (the project has moved)"))


def practices_view(settings: EngineSettings, project_id: str) -> dict[str, Any]:
    """Every practice of the project as its default branch has it (practices.shown): whether each applies and why,
    its rules with the fixed and the waived marked, the project's addendum and what is wrong in its files."""
    root, cfg = _sdlc_repo(settings, project_id)
    shown: dict[str, Any] = factory_practices.shown(cfg)
    live = bool(config.revision(root, cfg.default_branch).config)  # an addendum is the factory's: live once moved
    return {"project": project_id, "ref": f"origin/{cfg.default_branch}", "live": live} | shown


# what lenses_view answers, each key with its sentence (the `lenses` read's answer)
LENSES_KEYS: tuple[tuple[str, str], ...] = (
    ("project", "the project's id"), ("ref", "the default branch's commit it was read at"),
    ("lenses", "each reviewer: its skill, mode, triggers, whether it is on, and where it comes from (the factory, a "
               "practice, the project's [[lens]])"))


def lenses_view(settings: EngineSettings, project_id: str) -> dict[str, Any]:
    """Each reviewer that applies to the project as its default branch has it, with where it comes from."""
    root, cfg = _sdlc_repo(settings, project_id)
    return {"project": project_id, "ref": f"origin/{cfg.default_branch}", "lenses": factory_lenses.shown(cfg)}


def rules_view() -> dict[str, Any]:
    """The factory's rules every project follows (practices.factory_rules): shown, changed only in the factory."""
    rules: dict[str, Any] = factory_practices.factory_rules()
    return rules


def _addendum_words(text: str) -> str:
    if not text.strip():
        return "none"
    lines = len([ln for ln in text.splitlines() if ln.strip()])
    waivers = factory_practices.waivers_of(text)
    said = f", {factory_ui_fmt.plural(len(waivers), 'waiver')} ({', '.join(w.rule for w in waivers)})" if waivers else ""
    return f"{factory_ui_fmt.plural(lines, 'line')}{said}"


def practice_preview(settings: EngineSettings, project_id: str, name: str, text: str) -> list[tuple[str, str, str]]:
    """What a change to the project's addendum to a practice would do, checked as every run's reader checks it."""
    root, cfg = _sdlc_repo(settings, project_id)
    try:
        rel, after = factory_practices.addendum_change(cfg, name, text)
    except factory_practices.PracticeError as e:
        raise OpError(str(e)) from None
    now = factory_practices.all_practices(cfg)[0][name].addendum
    if now.strip() == after.strip():
        raise OpError(f"nothing to change: {rel} already says that")
    return [(rel, _addendum_words(now), "taken out" if not after else _addendum_words(after))]


async def practice_save(client: Client, settings: EngineSettings, project_id: str, name: str, text: str,
                        who: Who = "cli", person: bool = True) -> dict[str, str]:
    """The project's addendum to a practice, its waivers among it, as one PR the settings.change flow opens."""
    from engine import settings_change

    rows = await asyncio.to_thread(practice_preview, settings, project_id, name, text)
    made = await settings_change.change(client, settings, project_id, "practice", name, {"addendum": text}, who,
                                        person)
    log_action(settings, who, "practice-set", f"{project_id}/{name}", [list(r) for r in rows],
               {"workflow": made["workflow"]})
    return made


# what endings_view answers, each key with its sentence (the `endings` read's answer)
ENDINGS_KEYS: tuple[tuple[str, str], ...] = (
    ("kinds", "each kind: what it declares, whether the project's file sets it (`own`) and its sample told as every "
              "face tells it (`told`)"),
    ("tones", "the tones a kind can take"), ("sources", "the sources an ending comes from"),
    ("classes", "the classes of cause a kind can name"),
    ("file", "the project's endings.toml: where it is and what it says"))


def endings_view(settings: EngineSettings, project_id: str) -> dict[str, Any]:
    """Every sentence the project's runs can end with (the factory's catalogue and the project's own file beside it,
    as every reader loads it: endingsources.catalogue): each kind with what it declares and its sample told as every
    face tells it; `own`: the project's file declares it (added, or a factory kind reworded); `file`: where that is."""
    root, _ = _sdlc_repo(settings, project_id)
    own_file = factory_endingsources.project_file(root)
    return {**endings_kinds(factory_endingsources.catalogue(root), factory_endingsources.own_kinds(root)),
            "file": str(own_file.relative_to(root)) if own_file else ""}


def endings_kinds(cat: Any, own: frozenset[str] = frozenset()) -> dict[str, Any]:
    """A catalogue as the `endings` read carries it: each kind (its fields as a face writes them, its sample told) and
    the values a kind may take (its tones, sources and classes, with their words)."""
    kinds = [{"id": e.id, "source": e.source, "classes": list(e.classes), "names": list(e.names),
              "optional": list(e.optional), "tone": e.tone, "quotes": e.quotes, "says": e.says,
              "says_without": e.says_without, "sample": dict(e.sample), "sample_said": e.sample_said,
              "core": e.by == "core", "own": e.id in own, "fields": factory_endingsources.entry_fields(e),
              "told": told(cat.told(factory_endingsources.sample(cat, e)))}
             for e in cat.entries.values()]
    return {"kinds": kinds, "tones": {k: w for k, (_, w) in cat.tone.items()},
            "sources": {k: label for k, (label, _) in cat.source.items()}, "classes": dict(cat.whose)}


def endings_preview(settings: EngineSettings, project_id: str, kind: str, fields: dict[str, str]
                    ) -> list[tuple[str, str, str]]:
    """What a change to one kind of the project's endings would do, checked by the loader every reader uses."""
    root, cfg = _sdlc_repo(settings, project_id)
    rel = f"{cfg.sdlc.dir}/{factory_endingsources.PROJECT_FILE}"
    before = (root / rel).read_text() if (root / rel).is_file() else ""
    try:
        after = factory_settingskinds.endings_text(before, kind, fields)
        cat = factory_endingsources.check(after)
    except (factory_settingskinds.KindError, factory_endings.CatalogueError) as e:
        raise OpError(f"{rel}: {e}") from None
    if after == before:
        raise OpError(f"nothing to change: {rel} already says that")
    was = factory_endingsources.catalogue(root).entries.get(kind)
    now = cat.entries[kind]
    return [(f"{rel}: {kind}", was.says if was else "(not a kind yet)", now.says)]


async def endings_save(client: Client, settings: EngineSettings, project_id: str, kind: str, fields: dict[str, str],
                       who: Who = "cli", person: bool = True) -> dict[str, str]:
    """One kind of the project's endings, reworded or added, as one PR the settings.change flow opens."""
    from engine import settings_change

    rows = await asyncio.to_thread(endings_preview, settings, project_id, kind, fields)
    made = await settings_change.change(client, settings, project_id, "endings", kind, fields, who, person)
    log_action(settings, who, "endings-set", f"{project_id}/{kind}", [list(r) for r in rows],
               {"workflow": made["workflow"]})
    return made


def user_settings() -> dict[str, Any]:
    """The person's own settings in ~/.config/solo/factory.toml (usersettings.shown): spend, budgets, the org and
    this machine's [machine], each with what the file says."""
    try:
        shown: dict[str, Any] = factory_usersettings.shown()
    except factory_usersettings.UserSettingsError as e:
        raise OpError(str(e)) from None
    return shown


def user_settings_preview(fields: dict[str, str]) -> list[tuple[str, str, str]]:
    """What a change to the person's own settings would do, checked by every run's readers; nothing is written."""
    try:
        rows: list[tuple[str, str, str]] = factory_usersettings.preview(fields)
    except factory_usersettings.UserSettingsError as e:
        raise OpError(str(e)) from None
    if not rows:
        raise OpError("nothing to change: the file already says that")
    return rows


def set_user_settings(settings: EngineSettings, fields: dict[str, str], who: Who = "cli") -> list[tuple[str, str, str]]:
    """The change written to the file directly (it is this machine's person's, not a repository's), whole or not at
    all, and logged with each setting before and after."""
    try:
        rows: list[tuple[str, str, str]] = factory_usersettings.edit(fields)
    except factory_usersettings.UserSettingsError as e:
        raise OpError(str(e)) from None
    if not rows:
        raise OpError("nothing to change: the file already says that")
    log_action(settings, who, "user-set", str(factory_usersettings.costconfig.USER_CONFIG), [list(r) for r in rows],
               None)
    return rows


def ci_settings_preview(settings: EngineSettings, project_id: str,
                        fields: dict[str, str]) -> tuple[list[tuple[str, str, str]], str]:
    """What a change to the project's [ci] would do, before anything is written: its (what, before, after) rows, and a
    note ("" when none): when its PR rewrites the test workflows so the full tests start on no pull request, how many
    of support's `ci` cases of theirs on a pull request's branch close once it merges (support's sweep closes them
    then, engine/support/service.py). The note is no change the PR makes, so it is not a row."""
    from engine.support import service as support_service  # here, not at the top: it imports this module

    root = ci_root(settings, project_id)
    try:
        shown = factory_ci.settings_preview(root, fields)
        proj = factory_ci.project(root) if shown.off_pull_requests else None
    except factory_ci_settings.CiSettingsError as e:
        raise OpError(str(e)) from None
    if proj is None:
        return list(shown.rows), ""
    try:
        cases = support_service.stranded(support_service.case_log(settings).cases(proj.name), proj.default_branch,
                                         shown.off_pull_requests)
    except sqlite3.Error:
        return list(shown.rows), ("Support's open CI cases on pull requests' branches could not be counted: the "
                                  "support log could not be read.")
    if not cases:
        return list(shown.rows), ""
    return list(shown.rows), (f"Once this merges, support closes {ui_fmt.plural(len(cases), 'open CI case')} on pull "
                              f"requests' branches, which no run can clear any more: {support_service.NO_PR_RUNS}.")


async def ci_settings_save(client: Client, settings: EngineSettings, project_id: str, fields: dict[str, str],
                           who: Who = "cli", person: bool = True) -> dict[str, str]:
    """The change to the project's [ci] as one PR, checked here as its preview was, then opened by the settings.change
    flow (engine/settings_change.py); logged with each setting before and after."""
    from engine import settings_change

    rows, _ = await asyncio.to_thread(ci_settings_preview, settings, project_id, fields)
    if not rows:
        raise OpError("nothing to change: the form matches the project's [ci]")
    made = await settings_change.change(client, settings, project_id, "ci", "", fields, who, person)
    log_action(settings, who, "ci-settings", project_id, [list(r) for r in rows],
               {"workflow": made["workflow"]})
    return made
