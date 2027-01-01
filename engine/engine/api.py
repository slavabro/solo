"""The factory's one table of reads and actions: the API (`/api/v1`), the CLI (`factory engine get|do`) and the Desk's
forms all go through it (docs/designs/platform.md §2–§4).

A **read** is a path and a function returning a value; an **action** is a name, a path, the scope a token needs, its
inputs in words, what it does, how to preview it (where a person should see the change before it is made) and the
function that makes it through engine.ops, logged with who. Every value leaves as JSON through `encode`, the one
encoder: the Desk renders the same objects the API returns. Nothing here knows HTML.
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import re
import shlex
from collections.abc import Callable, Coroutine, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import partial
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, TypeVar

from pydantic import BaseModel
from temporalio.client import Client

from factory_runtime.live.bindings import threaded
from factory_runtime.live.core.hub import Hub
from factory_runtime.live.core.model import UnknownRead

from engine import actions, backlog, discuss, feeds, ops, production, registry, tokens
from engine.factory import atonce as factory_atonce
from engine.factory import board as factory_board
from engine.factory import causes as factory_causes
from engine.factory import ci as factory_ci
from engine.factory import ci_fulltests as factory_ci_fulltests
from engine.factory import ci_model as factory_ci_model
from engine.factory import ci_write as factory_ci_write
from engine.factory import endingsources as factory_endingsources
from engine.factory import config as factory_config
from engine.factory import confighome as factory_confighome
from engine.factory import deploy_policy
from engine.factory import flow as factory_flow
from engine.factory import gh as factory_gh
from engine import readings as readings_mod
from engine.readings import Readings
from engine.factory import identity as factory_identity
from engine.factory import install
from engine.factory import targets as factory_targets
from engine.factory import terminals as factory_terminals
from engine.factory import runlog as factory_runlog
from engine.factory import sdlc as factory_sdlc
from engine.factory import ui_list
from engine.factory import settingskinds as factory_settingskinds
from engine.readings import Reading
from engine import settings as settings_mod
from engine.settings import MACHINE_ID
from engine.settings import EngineSettings
from engine.support import service as support_service

T = TypeVar("T")
Scope = Literal["read", "act", "machine"]
# source: the API's version, in every answer and path (/api/v1): docs/designs/platform.md
VERSION = 1


# ---- the one encoder -----------------------------------------------------------------------------------------------

def encode(value: Any) -> Any:
    """Any value the service returns, as JSON-ready data: a value that says what it carries (`as_dict`: the flow
    figures, never their samples) by that, dataclasses and the engine's models by their fields, paths and times as
    text, a Reading as its value with where it came from and how old it is (`reading_meta`; the live hub leaves its
    clock, `readings.READING_CLOCK`, out of its change test)."""
    if isinstance(value, Reading):
        return {"value": encode(value.value), "reading": reading_meta(value)}
    if callable(getattr(value, "as_dict", None)) and not isinstance(value, type):
        return encode(value.as_dict())
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: encode(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, BaseModel):  # the engine's own models (a rollout run): by their fields, never their repr
        return encode(value.model_dump(mode="json"))
    if isinstance(value, dict):
        return {str(k): encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [encode(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def reading_meta(r: Reading[Any]) -> dict[str, Any]:
    return {"source": r.source, "read_at": r.read_at, "age_seconds": r.age(), "stale": r.stale(), "error": r.error}


# ---- what an action or a read runs with ---------------------------------------------------------------------------

@dataclass
class Ctx:
    """What a read or an action runs with: the settings, who asks (logged), and the engine's Temporal client."""

    settings: EngineSettings
    who: str
    on_engine: Callable[[Callable[[Client], Coroutine[Any, Any, Any]]], Any]
    sent: dict[str, Any] | None = None  # the request's JSON as sent (a machine's report keeps its numbers)
    # kept reads: the Desk's own, answering (each key read to its end); none given, read inline (this call's own)
    readings: Readings = field(default_factory=lambda: Readings(background=False))
    person: bool = True  # a person asks (the Desk, the CLI, a person's token), not a script's or a machine's token
    local: bool = False  # the person is at this machine (`factory engine do`, the Desk on loopback): a window may open here
    hub: Hub | None = None  # the Desk's one live hub (engine/live.py): what its streams and the `live` read show


class Refused(Exception):
    """A request the service won't take, in the reader's words; `status` is the HTTP status it means."""

    def __init__(self, message: str, status: int = 400, code: str = "refused") -> None:
        super().__init__(message)
        self.status, self.code = status, code


@dataclass(frozen=True)
class Field:
    name: str
    says: str  # what it is, in words
    required: bool = True  # an option or a field: it must be given; an answer's key: it is always there


@dataclass(frozen=True)
class Topic:
    """An area of the system every entry of the table belongs to: `GET /api/v1/?topic=<id>` answers its entries."""

    id: str
    says: str


# each sentence says the area in general words: which entries it has is each entry's `topic`
ENGINE = Topic("engine", "the engine on this machine and how it runs: the code it runs, what it reads from outside, "
                         "and its own settings")
FLEET = Topic("fleet", "the machines that make up the fleet and each one's part in it")
PROJECTS = Topic("projects", "the projects the engine serves and how each one is set up")
FLOWS = Topic("flows", "the flows a project runs, what they are made of, and what starts them")
RUNS = Topic("runs", "flow runs: what they did, where they stand, and steering them")
DECISIONS = Topic("decisions", "what runs wait for from a person, and answering it")
TASKS = Topic("tasks", "each project's work: its tasks and what is done to them")
CI = Topic("ci", "continuous integration and landing on the default branch")
PRODUCTION = Topic("production", "what runs in production and how it gets there")
MEASURES = Topic("measures", "how the line does, in numbers, and the record of what changed")
SUPPORT = Topic("support", "support cases and what support may do")
TABLE = Topic("api", "this table itself, and following its reads live")

# The topics, declared once: every entry names one, and `GET /api/v1/` lists them in this order.
TOPICS: dict[str, Topic] = {t.id: t for t in (ENGINE, FLEET, PROJECTS, FLOWS, RUNS, DECISIONS, TASKS, CI, PRODUCTION,
                                              MEASURES, SUPPORT, TABLE)}


@dataclass(frozen=True)
class Sample:
    """The things the table's examples name, one of each, so an example reads as a real call; the table's test builds
    a world that holds exactly these (engine/tests/test_every_entry.py)."""

    project: str = "owner/repo"
    process: str = "feature-delivery"  # a flow of the project
    step: str = "design"  # a step of that flow
    library_flow: str = "feature-delivery"  # a flow of the factory's library
    run: str = "feature-delivery-20270101-090000-mbp-0000"  # a run that has ended
    seq: str = "1"  # the run's first step attempt
    kept: str = "tiers.md"  # a file that attempt kept
    open_run: str = "feature-delivery-20270101-091000-mbp-0000"  # a run at work on a step
    waiting_run: str = "feature-delivery-20270101-092000-mbp-0000"  # a run waiting for a person at `step`
    failed_run: str = "feature-delivery-20270101-093000-mbp-0000"  # a run that failed and can go on
    deploy: str = "20270101T090000Z"
    task: str = "42"
    report: str = "task-42"
    pipeline: str = "1234"
    machine: str = "mbp"  # a machine of the fleet
    # what the world can't choose, as the project's id: the test swaps each for its own
    checkout: str = "~/Dev/repo"  # the project's checkout, as engine.toml lists it
    commit: str = "0a1b2c3"  # a change of the project's config branch


SAMPLE = Sample()


@dataclass(frozen=True)
class Example:
    """One call of an entry as a person or an agent makes it: every value it gives, its path's among them."""

    values: tuple[tuple[str, str], ...]

    @classmethod
    def of(cls, values: dict[str, str] | None = None) -> "Example":
        return cls(tuple((values or {}).items()))


@dataclass(frozen=True)
class Action:
    name: str  # what the Desk posts and `factory engine do` takes
    path: str  # under /api/v1; {project} is a repository id (owner/repo)
    says: str  # what it does, in words
    run: Callable[[Ctx, dict[str, str]], Any]
    fields: tuple[Field, ...] = ()
    preview: Callable[[Ctx, dict[str, str]], Any] | None = None  # what it would change; None: it says itself
    scope: Scope = "act"
    keeps_answer: bool = True  # False: its answer is a secret shown once (a join code), never kept for a retry
    settings: tuple[str, ...] = ()  # the settings it changes, by name (above P: CLAUDE.md rule 12)
    topic: Topic = field(kw_only=True)
    example: Example = field(kw_only=True)  # one call: its fields, as `factory engine do` takes them


@dataclass(frozen=True)
class Read:
    name: str
    path: str  # under /api/v1
    says: str  # what it answers, in a sentence: its options and its answer's keys are the data below
    run: Callable[[Ctx, Mapping[str, str]], Any]
    scope: Scope = "read"
    settings: tuple[str, ...] = ()  # the settings it shows with their values, by name (above P)
    # what it answers when the face's liveness bound passes before it returns (a long poll: its caller asks again);
    # None for every other read, which answers 504 then
    still: dict[str, Any] | None = None
    desk: bool = False  # answered only by the Desk's process (its live hub): every face outside it asks the Desk's API
    topic: Topic = field(kw_only=True)
    # every value it takes: its path's first (required), then its query's
    options: tuple[Field, ...] = field(kw_only=True)
    answer: tuple[Field, ...] = field(kw_only=True)  # its answer's top-level keys (an item's, when `many`)
    example: Example = field(kw_only=True)
    many: bool = field(default=False, kw_only=True)  # the answer is a list of items with those keys


@dataclass(frozen=True)
class Stream:
    """An open stream of the one table: its path under /api/v1, the scope a token needs, and the handler that
    subscribes (raising UnknownRead before any byte is sent) and returns the stream's bytes."""

    name: str
    path: str  # the whole path: the Desk's own route (/live) calls the same `open`
    says: str
    scope: Scope
    open: Callable[[Ctx, list[str], dict[str, str], bool], Iterator[bytes]]
    topic: Topic = field(kw_only=True)


class Undeclared(Exception):
    """A read's handler asked for an option its entry does not declare: a bug in the table, never the caller's."""


class Options(Mapping[str, str]):
    """What a read's handler is handed: the values sent for the options it declares. Asking it for a name the read
    does not declare raises Undeclared, so an option exists only where the table says it does."""

    def __init__(self, read: str, declared: tuple[Field, ...], sent: Mapping[str, str]) -> None:
        self._read, self._names, self._sent = read, frozenset(f.name for f in declared), dict(sent)

    def _declared(self, name: str) -> None:
        if name not in self._names:
            raise Undeclared(f"the {self._read} read asks for {name!r}, which it does not declare: add it to its "
                             "options (engine/api.py)")

    def __getitem__(self, name: str) -> str:
        self._declared(name)
        return self._sent[name]

    def get(self, name: str, default: Any = None) -> Any:
        self._declared(name)
        return self._sent.get(name, default)

    def __contains__(self, name: object) -> bool:
        self._declared(str(name))
        return name in self._sent

    def __iter__(self) -> Iterator[str]:
        return iter(self._sent)

    def __len__(self) -> int:
        return len(self._sent)


def options(read: Read, sent: Mapping[str, str]) -> Options:
    """The values a read's handler is handed; a value that names none of its options is refused in the caller's
    words, with the options it takes."""
    names = [f.name for f in read.options]
    if unknown := sorted(set(sent) - set(names)):
        raise Refused(f"{read.name} has no option {unknown[0]}: it takes {', '.join(names) or 'none'} "
                      f"(GET / with entry={read.name} says each)", 400, "unknown-option")
    return Options(read.name, read.options, sent)


def keys_of(cls: type) -> tuple[Field, ...]:
    """An answer's keys when the answer is the dataclass `cls`, encoded: each field with the sentence its own module
    gives it (`metadata["says"]`). A field with no sentence fails here, when the table is built."""
    return tuple(Field(f.name, f.metadata["says"]) for f in dataclasses.fields(cls))


def _stream(ctx: Ctx, reads: list[str], seen: dict[str, str], resumed: bool = False) -> Iterator[bytes]:
    if ctx.hub is None:
        raise UnknownRead("no live hub here: the Desk serves the stream")
    return threaded.stream(ctx.hub, reads, seen, resumed)


def _live(ctx: Ctx, p: Mapping[str, str]) -> Any:
    """The live hub's own measures: streams open, reads watched and checked on a timer, changes heard, pushes, the lag
    from a change to a page (None before any push, never 0) and reconnects."""
    if ctx.hub is None:
        raise Refused("no live hub here: the Desk keeps it (a face outside the Desk asks its API)", 503, "no-hub")
    return ctx.hub.measures()


STREAMS = (Stream("live", "/api/v1/live", "the live stream of the reads named (read=kind or kind:scope, repeated; "
                  "seen=key@version for what is held; resume=1 on a stream opened again): a beat while nothing changes, a read's new version as it "
                  "changes (Server-Sent Events)", "read", _stream, topic=TABLE),)


def _work_report(ctx: Ctx, p: Mapping[str, str]) -> Any:
    from engine import reports

    try:
        data = reports.report(ctx.settings, p["project"], p["subject"])
    except ops.OpError as e:
        raise Refused(str(e), 404, "not-found") from None
    return {"report": data}


def _base_flow(ctx: Ctx, p: Mapping[str, str]) -> Any:
    catalogue, (fid,) = ops.flows_view(ctx.settings), _need(p, "id")
    entry = next((x for x in catalogue.entries if x.id == fid and x.home == p.get("home", "")), None)
    if entry is None:
        raise Refused("no such flow", 404, "not-found")
    try:
        return ops.base_flow_view(ctx.settings, catalogue, entry)
    except ops.OpError as e:
        raise Refused(str(e)) from None


def _need(fields: Mapping[str, str], *names: str) -> list[str]:
    missing = [n for n in names if not fields.get(n, "").strip()]
    if missing:
        raise Refused("give " + " and ".join(f"the {n}" for n in missing))
    return [fields[n].strip() for n in names]


def _project(ctx: Ctx, fields: Mapping[str, str]) -> str:
    [project] = _need(fields, "project")
    if project not in {name for _, name in ops.ci_projects(ctx.settings)}:
        raise Refused(f"{project} is not one of the engine's projects", 404, "not-found")
    return project


def _saved(save: Callable[[Ctx, dict[str, str], Client], Coroutine[Any, Any, Any]]) -> Callable[[Ctx, dict[str, str]], Any]:
    """A settings change: its checks run here, the change is the settings.change flow's run on the engine
    (engine/settings_change.py)."""
    def run(ctx: Ctx, f: dict[str, str]) -> Any:
        return ctx.on_engine(lambda c: save(ctx, f, c))
    return run


# ---- the actions ----------------------------------------------------------------------------------------------------

def _spend(on: bool) -> Callable[[Ctx, dict[str, str]], Any]:
    def run(ctx: Ctx, f: dict[str, str]) -> Any:
        change = ops.set_unattended(ctx.settings, on, who=ctx.who)
        if on:  # a run held at an agent step for the switch goes on now
            try:
                ctx.on_engine(lambda c: ops.release_held(c, ctx.settings))
            except Exception:  # noqa: BLE001 — the engine not answering: the upkeep pass tells each held run
                pass
        return change
    return run


def _schedule(pause: bool) -> Callable[[Ctx, dict[str, str]], Any]:
    def run(ctx: Ctx, f: dict[str, str]) -> Any:
        [sid] = _need(f, "schedule")
        if not any(sid.startswith(f"schedule/{p}/flow-") for _, p in ops.ci_projects(ctx.settings)):
            raise Refused("no such flow schedule in the engine's projects", 404, "not-found")
        note = f.get("note", "").strip() or None  # the person's words, whole
        act = ops.pause if pause else ops.resume
        return ctx.on_engine(lambda c: act(c, ctx.settings, sid, note, who=ctx.who))
    return run


def _flow_run(ctx: Ctx, f: dict[str, str]) -> Any:
    project, (process,) = _project(ctx, f), _need(f, "process")
    root = ops.flow_root(ctx.settings, project)
    data = {k[5:]: v for k, v in f.items() if k.startswith("data.") and v}
    subject = subject_of(f)
    target = next((t.key for t in factory_targets.TARGETS if t.data and f.get(t.data, "").strip()), "project")
    schedule = f.get("schedule", "").strip()
    if schedule and not schedule.isdigit():
        raise Refused("schedule: which of the flow's `schedule:` triggers, from 0")
    return {"workflow": ctx.on_engine(lambda c: ops.run_flow(
        c, ctx.settings, str(root), process, target, subject, data=data, who=ctx.who, person=ctx.person,
        schedule=int(schedule) if schedule else None))}


def _answer(ctx: Ctx, f: dict[str, str]) -> Any:
    run_id, step, outcome = _need(f, "run", "step", "outcome")
    ticked = {int(k[4:]) for k, v in f.items() if k.startswith("box-") and k[4:].isdigit() and v}
    return ctx.on_engine(lambda c: ops.answer_flow(c, ctx.settings, run_id, step, outcome, who=ctx.who, ticked=ticked,
                                                   person=ctx.person, note=f.get("note", "")))


def _discuss(ctx: Ctx, f: dict[str, str]) -> Any:
    """Open a discussion of a decision with the agent that wrote the work: in a window of this machine when the person
    is here (`ctx.local`), else the command to run there (engine/discuss.py records it when the session ends)."""
    [run_id] = _need(f, "run")
    if not ctx.person:
        raise Refused("a discussion is a person's: a script's token, or a flow step, can't open one", 403, "person-only")
    if said := discuss.refusal(ctx.settings, run_id):
        raise Refused(said)
    command = ["factory", "engine", "flow", "discuss", run_id]
    opened = False
    if ctx.local:
        run = factory_runlog.get(run_id)
        assert run is not None  # refusal said so otherwise
        opened = bool(factory_terminals.open_in(ctx.settings.discuss_in, Path(run.root), command,
                                                f"Discuss {run.subject or run.id}"))
        if opened:
            ops.log_action(ctx.settings, ctx.who, "discuss-open", f"{run.project}/{run.process}/{run.id}", None,
                           ctx.settings.discuss_in)
    return {"opened": opened, "command": " ".join(command), "machine": ctx.settings.machine}


def _add_repo(ctx: Ctx, f: dict[str, str]) -> Any:
    [path] = _need(f, "path")
    return ctx.on_engine(lambda c: ops.add_repo(c, ctx.settings, path, who=ctx.who))


def _remove_repo(ctx: Ctx, f: dict[str, str]) -> Any:
    [entry] = _need(f, "entry")
    if entry not in ctx.settings.repos:
        raise Refused(f"{entry} is not one of the engine's checkouts", 404, "not-found")
    return ctx.on_engine(lambda c: ops.remove_repo(c, ctx.settings, entry, who=ctx.who))


def _remove_preview(ctx: Ctx, f: dict[str, str]) -> Any:
    [entry] = _need(f, "entry")
    snap = ctx.on_engine(lambda c: ops.snapshot(c, ctx.settings))
    repo = next((r for r in snap.repos if r.entry == entry), None)
    if repo is None:
        raise Refused(f"{entry} is not one of the engine's checkouts", 404, "not-found")
    return {"schedules_deleted": [x.schedule.schedule_id for x in repo.flows],
            "runs_still_open": [r.id for r in factory_runlog.open_runs() if repo.project and r.project == repo.project]}


def _ci_use(ctx: Ctx, f: dict[str, str]) -> Any:
    project, (raw,) = _project(ctx, f), _need(f, "order")
    order = None if raw == "default" else [t.strip() for t in raw.split(",") if t.strip()]
    return ops.ci_use(ctx.settings, project, order, who=ctx.who)


def _all_but_project(f: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in f.items() if k != "project"}


def _policy() -> list[dict[str, Any]]:
    """Every delivery setting (deploy/policy.py), as a client chooses one: its key, where it may be set, its
    question, its options and what each means (or its unit, for a number)."""
    return [{"key": s.key, "label": s.label, "question": s.question, "levels": list(s.levels), "default": s.default,
             "options": [{"value": o.value, "label": o.label, "means": o.means} for o in s.options],
             **({"unit": s.unit} if s.unit else {})} for s in deploy_policy.SETTINGS]


def _rows(rows: list[tuple[str, str, str]]) -> list[dict[str, str]]:
    return [{"what": w, "now": n, "after": a} for w, n, a in rows]


def _ci_settings_preview(ctx: Ctx, f: dict[str, str]) -> Any:
    rows, note = ops.ci_settings_preview(ctx.settings, _project(ctx, f), _all_but_project(f))
    return {"changes": _rows(rows), "note": note}


def _tasks_settings_preview(ctx: Ctx, f: dict[str, str]) -> Any:
    now, after, changes = backlog.settings_preview(ctx.settings, _project(ctx, f), _settings_form(f))
    return {"changes": _rows(changes), "now": now, "after": after}


def _flow_change_preview(ctx: Ctx, f: dict[str, str]) -> Any:
    project, [process, step] = _project(ctx, f), _need(f, "process", "step")
    shown = ops.preview_change(ctx.settings, project, process, step, f)
    return {"changes": _rows(list(shown.rows)), "settings_only": shown.light}


def _draft_preview(ctx: Ctx, f: dict[str, str]) -> Any:
    project, (process,) = _project(ctx, f), _need(f, "process")
    shown = ops.draft_preview(ctx.settings, project, process)
    return {"changes": _rows(list(shown.rows)), "settings_only": shown.light}


def _deploy_preview(ctx: Ctx, f: dict[str, str]) -> Any:
    plan = ops.deploy_plan(ctx.settings)
    if plan is None:
        raise Refused("the engine has no deploy source to read (factory engine deploy-source)", 409, "nothing-to-deploy")
    return plan


def _sdlc_preview(ctx: Ctx, f: dict[str, str]) -> Any:
    project, (process, name, steps) = _project(ctx, f), _need(f, "process", "name", "steps")
    return ops.preview_flow(ctx.settings, project, process, name, steps)


def _add_flow(ctx: Ctx, f: dict[str, str]) -> Any:
    project, (process, name, steps) = _project(ctx, f), _need(f, "process", "name", "steps")
    return ctx.on_engine(lambda c: ops.add_flow(c, ctx.settings, project, process, name, steps, who=ctx.who,
                                                person=ctx.person))


def _emit(ctx: Ctx, f: dict[str, str]) -> Any:
    [event] = _need(f, "event")
    root = str(ops.flow_root(ctx.settings, _project(ctx, f))) if f.get("project") else ""
    try:
        data = json.loads(f.get("data") or "{}")
    except ValueError:
        raise Refused("data: give a JSON object of strings") from None
    if not isinstance(data, dict):
        raise Refused("data: give a JSON object of strings")
    return ctx.on_engine(lambda c: ops.emit_event(c, ctx.settings, event, root, {k: str(v) for k, v in data.items()},
                                                  who=ctx.who, person=ctx.person))


def _fleet_code(ctx: Ctx, f: dict[str, str]) -> Any:
    code = tokens.join_code(ctx.settings)
    ops.log_action(ctx.settings, ctx.who, "fleet-code", "a join code", None, f"valid {ctx.settings.join_minutes} min")
    return {"code": code, "valid_minutes": ctx.settings.join_minutes,
            "command": f"factory fleet join {ctx.settings.desk_url} --as <its id> --code {code}"}


def join(settings: EngineSettings, sent: dict[str, Any]) -> Any:
    """A machine joins with a one-time code (no token yet: the code is its proof); it gets its own token."""
    machine, code, label = (str(sent.get(k) or "").strip() for k in ("machine", "code", "label"))
    if not machine or not code:
        raise Refused("give the machine and the code")
    if not MACHINE_ID.fullmatch(machine):  # before the code is used up: a typo costs no code
        raise Refused(f"{machine!r} is not a fleet id: lowercase letters, digits and hyphens")
    if not tokens.redeem(settings, code):
        raise Refused("that join code is not valid: it is used once, ends when a newer one is made, and lasts "
                      f"{settings.join_minutes} minutes (factory engine fleet code makes a new one)", 403, "forbidden")
    try:
        joined = registry.join(settings, machine, label)
    except registry.RegistryError as e:
        raise Refused(str(e), 409, "conflict") from e
    ops.log_action(settings, f"machine:{machine}", "fleet-join", machine, None, joined.label)
    return {"machine": encode(joined), "token": tokens.machine_token(settings, machine)}


def _report(ctx: Ctx, f: dict[str, str]) -> Any:
    [machine] = _need(f, "machine")
    if ctx.who != f"token:machine-{machine}":
        raise Refused(f"only {machine} reports for itself", 403, "forbidden")
    try:
        registry.report(ctx.settings, machine, ctx.sent or {})
    except registry.RegistryError as e:
        raise Refused(str(e), 404 if "no machine" in str(e) else 400) from e
    return {"reported": machine}


def _fleet_remove(ctx: Ctx, f: dict[str, str]) -> Any:
    [machine] = _need(f, "machine")
    try:
        gone = registry.remove(ctx.settings, machine)
    except registry.RegistryError as e:
        raise Refused(str(e), 409, "conflict") from e
    tokens.revoke(ctx.settings, f"machine-{machine}")
    return ops.log_action(ctx.settings, ctx.who, "fleet-remove", machine, gone.label, None)


def _prod(fn: Callable[..., Any]) -> Callable[..., Any]:
    """A production call whose refusal (ProductionError) is said in the reader's words, and GitHub's own refusal
    or absence (the record) as GitHub said it."""
    def run(ctx: Ctx, f: dict[str, str]) -> Any:
        try:
            return fn(ctx, f)
        except production.ProductionError as e:
            raise Refused(str(e), 409, "refused") from e
        except factory_gh.GhError as e:
            raise Refused(f"the record (GitHub) didn't take it: {e}", 502, "record") from e
    return run


def _person(fn: Callable[..., Any]) -> Callable[..., Any]:
    """What only a person may do to production (deploy, approve, roll back, pause, resume): refused for a script's
    token, and for the CLI inside a flow step ($FACTORY_FLOW_RUN), so a flow changes production only through its
    production blocks and their safety rule (docs/factory-sdlc.md)."""
    def run(ctx: Ctx, f: dict[str, str]) -> Any:
        if not ctx.person:
            raise Refused("only a person changes production directly: a script's token, or a flow step, can't; a flow "
                          "does it through its production blocks", 403, "person-only")
        return fn(ctx, f)
    return run


def _approve_preview(ctx: Ctx, f: dict[str, str]) -> dict[str, Any]:
    env, wave = _need(f, "environment")[0], int(_need(f, "wave")[0])
    run = ctx.on_engine(lambda c: production.waits_for_yes(c, _project(ctx, f), env, wave))
    return {"environment": env, "release": run.version[:12], "wave": f"{wave} of {run.waves}",
            "then": "its instances are asked for the release, then must stay healthy for "
                    f"{run.soak_minutes} min"}


def _runs(ctx: Ctx) -> Callable[[str, str], Any]:
    """An environment's rollout run, read on the engine (production.rollout_run)."""
    return lambda project, env: ctx.on_engine(lambda c: production.rollout_run(c, project, env))


INSTANCE = Field("instance", "the instance, environment/instance, e.g. production/default")


def _fleet_set(ctx: Ctx, f: dict[str, str]) -> Any:
    [machine] = _need(f, "machine")
    if f.get("roles-given"):  # the Desk's boxes: each role ticked or not; the control plane keeps its own role
        held = registry.get(ctx.settings, machine)
        roles: list[str] | None = [r for r in registry.ROLES if f.get(f"role-{r}") or (
            r == registry.CONTROL_PLANE and held and held.control_plane)]
    else:
        roles = [r.strip() for r in f["roles"].split(",") if r.strip()] if f.get("roles", "").strip() else None
    return ops.fleet_set(ctx.settings, machine, f.get("label", "").strip() or None, roles, who=ctx.who)



# ---- the catalog's actions on any target (engine/actions.py): every action runs the flow bound to it -------------

def _given(f: dict[str, str]) -> dict[str, str]:
    """An action's inputs: the fields named `in.<input>` (the Desk's form, the CLI's k=v, the API's body)."""
    return {k[3:]: v for k, v in f.items() if k.startswith("in.")}


def subject_of(f: dict[str, str]) -> str:
    """The subject an action names: the field its target's data names it by (`task`, `environment`)."""
    given = [f[t.data].strip() for t in factory_targets.TARGETS if t.data and f.get(t.data, "").strip()]
    if len(given) > 1:
        raise Refused("an action is on one subject: give one of " + ", ".join(
            t.data for t in factory_targets.TARGETS if t.data))
    return given[0] if given else ""


def _act_plan(ctx: Ctx, f: dict[str, str]) -> actions.Plan:
    project, [act] = _project(ctx, f), _need(f, "act")
    return actions.plan(ctx.settings, project, act, subject_of(f), f.get("flow", ""), _given(f))


def _act(ctx: Ctx, f: dict[str, str]) -> Any:
    checked = _act_plan(ctx, f)
    if checked.refused:
        raise Refused(checked.refused, 409, "refused")
    return ctx.on_engine(lambda c: actions.act(c, ctx.settings, checked.project, checked.action, checked.subject,
                                               f.get("flow", ""), _given(f), who=ctx.who, person=ctx.person))


def _support_close(f: dict[str, str]) -> dict[str, str]:
    """Closing a case is the catalog's `support.close` action on the project, with the case and the reason as given."""
    case, reason = _need(f, "case", "reason")
    return {"project": f.get("project", ""), "act": "support.close", "in.case": case, "in.reason": reason}


def _support(ctx: Ctx, p: Mapping[str, str]) -> Any:
    root = ops.repo_root(ctx.settings, _project(ctx, p))
    return support_service.as_data(support_service.board(ctx.settings, root, ops.waiting_ids(ctx.settings)))


def _ticks(f: dict[str, str]) -> tuple[str, str, frozenset[str], frozenset[str], dict[tuple[str, str], str]]:
    [flow_id] = _need(f, "flow_id")

    def ticked(prefix: str) -> frozenset[str]:
        return frozenset(k.removeprefix(prefix) for k, v in f.items() if k.startswith(prefix) and v)

    said: dict[tuple[str, str], str] = {}
    for k, v in f.items():  # set.<project>.<setting>: both may hold dots (git.example.com/app, ci.gate)
        if not k.startswith("set."):
            continue
        rest = k.removeprefix("set.")
        for name in factory_config.WRITABLE_FACTS:
            if rest.endswith(f".{name}"):
                said[(rest.removesuffix(f".{name}"), name)] = v
                break
    return flow_id, f.get("home", ""), ticked("pick."), ticked("was."), said


def _flow_projects_preview(ctx: Ctx, f: dict[str, str]) -> dict[str, Any]:
    changes = actions.plan_flow_projects(ctx.settings, *_ticks(f))
    if not changes:
        raise Refused("nothing to change: tick, untick or set something first", 409, "nothing")
    had, hasnt = "has it", "doesn’t have it"

    def row(c: actions.ProjectChange) -> dict[str, str]:
        before = {"detach": had, "attach": hasnt}.get(c.verb, had)
        after = {"detach": hasnt, "attach": had}.get(c.verb, had)
        if c.setting:
            after += f", with {c.setting.lower()} set" if c.verb == "attach" else f"; {c.setting.lower()} changed"
        return {"where": factory_identity.label(c.project), "setting": "",  # one flow: the title names it
                "before": before, "after": "no change" if c.plan.refused else after, "means": c.means}

    # live: nothing of it opens a PR (each row's `means` names the ones that do), so the confirm asks in live words
    return {"changes": [row(c) for c in changes], "live": all(c.live for c in changes)}


def _flow_projects(ctx: Ctx, f: dict[str, str]) -> Any:
    ticks = _ticks(f)
    return ctx.on_engine(lambda c: actions.act_flow_projects(c, ctx.settings, *ticks, who=ctx.who))


def _settings_form(f: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in f.items() if k not in ("project", "back")}


def _task(ctx: Ctx, p: Mapping[str, str]) -> Any:
    project, [key] = _project(ctx, p), _need(p, "key")
    every = factory_board.Filters(days=None)  # wherever the task sits; the runs read are its own and the open work's
    runs = factory_board.runs_of(project, factory_board.Filters().days, [key])
    card = backlog.board(ctx.settings, project, every, runs).board.card(key)
    if card is None:
        raise Refused(f"no task {key} in {project}'s board", 404, "not-found")
    return factory_board.card_json(card)


DEPLOY_SOURCE_KEYS = {st.key: st.question + (f" ({' · '.join(o.value for o in st.options)})" if st.options else "")
                      for st in install.enginesource.SETTINGS}  # declared once, in enginesource.SETTINGS


def _feed_values(f: dict[str, str]) -> dict[str, int]:
    """The intervals the request gives, as whole seconds."""
    out: dict[str, int] = {}
    for key in ("pull_seconds", "reconcile_seconds"):
        if f.get(key, "").strip():
            try:
                out[key] = int(f[key])
            except ValueError:
                raise Refused(f"{key}: whole seconds, e.g. 60") from None
    if not out:
        raise Refused("give pull_seconds and/or reconcile_seconds")
    return out


def _feed_set_preview(ctx: Ctx, f: dict[str, str]) -> Any:
    feed = _need(f, "feed")[0]
    subject, kind = ops.feed_id(feed)
    pull, reconcile = feeds.intervals(ctx.settings, feeds.kinds()[kind], subject)
    after = {"pull_seconds": pull, "reconcile_seconds": reconcile} | _feed_values(f)
    return {"feed": feed, "pull seconds": {"now": pull, "after": after["pull_seconds"]},
            "reconcile seconds": {"now": reconcile, "after": after["reconcile_seconds"]}}


def _fresh_seconds(f: dict[str, str]) -> int:
    try:
        return int(_need(f, "fresh_seconds")[0])
    except ValueError:
        raise Refused("fresh_seconds: whole seconds, e.g. 60") from None


def _reading_set_preview(ctx: Ctx, f: dict[str, str]) -> Any:
    kind = _need(f, "kind")[0]
    now = next((r["fresh_seconds"] for r in ctx.readings.overview() if r["kind"] == kind), None)
    if now is None:
        raise Refused(f"no such reading: {kind}")
    return {"reading": kind, "fresh seconds": {"now": now, "after": _fresh_seconds(f)}}


def _reading_again(ctx: Ctx, f: dict[str, str]) -> Any:
    """A person asks to try the failed reads again now: each is read before it is next shown (one kind, or all)."""
    return {"tried_again": ctx.readings.again(f.get("kind", "").strip())}


def _feed_read(ctx: Ctx, f: dict[str, str]) -> Any:
    subject, kind = ops.feed_id(_need(f, "feed")[0])
    told = ctx.on_engine(lambda c: feeds.poke(c, ctx.settings, kind, subject, bool(f.get("full"))))
    if not told:
        raise Refused(f"{subject}/{kind} is not running (factory engine reconcile starts it)", 404, "not-found")
    ops.log_action(ctx.settings, ctx.who, "feed-read", f"{subject}/{kind}", None, "full" if f.get("full") else "changes")
    return {"feed": f"{subject}/{kind}", "reading": "everything" if f.get("full") else "what changed"}


AT_ONCE_KEYS = {c.key: f"{c.label}: {c.means} (default: {c.derived}; empty: back to it)"
                for c in factory_atonce.COUNTS}  # declared once, in sfactory/atonce.py COUNTS


def _at_once_keys(f: dict[str, str]) -> dict[str, str]:
    """The counts the request gives (an empty value puts a count back to its derived default)."""
    keys = {k: f[k].strip() for k in AT_ONCE_KEYS if k in f}
    if not keys:
        raise Refused("give at least one of " + ", ".join(AT_ONCE_KEYS))
    return keys


def _at_once_preview(ctx: Ctx, f: dict[str, str]) -> Any:
    keys = _at_once_keys(f)
    before = install.settings()
    try:
        after = factory_atonce.changed(before, keys)
    except ValueError as e:
        raise Refused(str(e), 409, "refused") from None
    now, then = ({s.count.key: s for s in factory_atonce.shown(t)} for t in (before, after))
    said = {now[k].count.label: {"now": _count_words(now[k]), "after": _count_words(then[k])} for k in keys}
    if all(v["now"] == v["after"] for v in said.values()):
        raise Refused("nothing to change: the counts already say that", 409, "nothing")
    return said


def _count_words(s: Any) -> str:
    value = "every one planned" if s.value is None else str(s.value)
    return value + ("" if s.chosen else f" (default: {s.count.derived})")


def _deploy_source_keys(f: dict[str, str]) -> dict[str, str]:
    """The deploy source's keys the request gives (an empty value puts a key back to its default)."""
    keys = {k: f[k].strip() for k in DEPLOY_SOURCE_KEYS if k in f}
    if not keys:
        raise Refused("give at least one of " + ", ".join(DEPLOY_SOURCE_KEYS))
    return keys


def _deploy_source() -> dict[str, Any]:
    try:
        source = install.deploy_source_config()
    except install.enginesource.SourceError as e:
        raise Refused(str(e), 409, "refused") from None
    return {**{s.key: getattr(source, s.field) for s in install.enginesource.SETTINGS}, "says": source.words()}


def _engine_set(ctx: Ctx, values: dict[str, str]) -> Any:
    """Set engine.toml keys; a key Temporal carries is applied to it at once: the namespace's retention, and the
    ticks its schedules and feeds keep (ops.reconcile). With the engine's server out of reach, the worker's start
    applies the retention and the next reconcile the ticks."""
    change = ops.set_engine_settings(ctx.settings, values, ENGINE_SET, who=ctx.who)
    fresh = settings_mod.load()
    ticks = {"poll_seconds", "feed_reconcile_seconds"} & set(values)
    try:
        if ticks:
            ctx.on_engine(lambda c: ops.reconcile(c, fresh, who=ctx.who))  # the namespace's retention with them
        elif "retention_days" in values:
            ctx.on_engine(lambda c: ops.ensure_namespace(c, fresh))
    except Exception:  # noqa: BLE001 — written; the worker's start applies it
        pass
    return change


def _engine_values(f: dict[str, str]) -> dict[str, str]:
    """The engine settings the request gives, each one of ENGINE_SET."""
    values = dict(f)
    if bad := sorted(set(values) - set(ENGINE_SET)):
        raise Refused(f"{bad[0]} can't be set here (these can: {', '.join(ENGINE_SET)})")
    if not values:
        raise Refused("give at least one of " + ", ".join(ENGINE_SET))
    return values


def _deploy_source_preview(ctx: Ctx, f: dict[str, str]) -> Any:
    keys = _deploy_source_keys(f)
    try:
        before = install.deploy_source_config()
        after = install.enginesource.with_changes(before, keys)
    except install.enginesource.SourceError as e:
        raise Refused(str(e), 409, "refused") from None
    return {"deploy source": {"now": before.words(), "after": after.words()}}


# Every setting is seen and changed in all three faces through this table (CLAUDE.md rule 12): a read names the
# settings it shows with their values, an action the ones it changes, and the Desk offers that action
# (engine/tests/test_every_face.py holds every declared setting to it). A setting is named `<file>:<section>.<key>`,
# the file by its name (.factory.toml, tasks.toml, engine.toml, deploy-source.toml, the user's factory.toml), and `*`
# stands for every key of a file or a table.
def setting(name: str) -> str:
    """A project setting as the table names it: the file its home keeps it in (confighome), then its name, e.g.
    `.factory.toml:verify.commands`, `settings.toml:limits.window`; a pattern (`limits.*`) by its table's home. The
    one place a read or an action says which file a setting is in."""
    home = factory_confighome.home(tuple(p for p in name.split(".") if p != "*"))
    return f"{factory_confighome.CODE_FILE if home == factory_confighome.CODE else factory_confighome.SETTINGS_FILE}:{name}"


# What a change of how the factory works here does, as every action that makes one says it.
LIVE = "one commit on the config branch read by every run that starts after it (a PR for a project that has not moved)"
CI_FORM = tuple(setting(f"ci.{k}") for k in factory_ci_write.FORM_KEYS)  # CI's own form's
TESTS_FORM = tuple(setting(s.name) for s in factory_ci_fulltests.SETTINGS)  # the Tests form's


ENDINGS_FORM = ("endings.toml:*",)  # the project's own sentences (the `endings` settings kind)


def _endings_fields(f: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in f.items() if k in factory_endingsources.ENTRY_FIELDS}


# A setting no face may change, shown all the same, with why it is fixed.
SHOWN_ONLY = {
    "engine.toml:machine": "the machine's fleet id: the fleet's registry and the machine's token are keyed by it, so "
                           "it is set when the machine joins (`factory fleet join --as`), never alone",
    "engine.toml:control_plane_url": "where a joined machine reaches the control plane: set with the machine's token "
                                     "when it joins (`factory fleet join`), never alone",
    **{setting(name): why for name, why in factory_settingskinds.MOVE_ONLY.items()},
}

ENGINE_SET = ops.engine_changeable({k.split(":", 1)[1] for k in SHOWN_ONLY if k.startswith("engine.toml:")})

P = Field("project", "the project's repository id, e.g. owner/repo")
FLOW = Field("process", "the flow's id, e.g. feature-delivery")
STEP = Field("step", "the step's id in the flow")
STEP_SETTING = Field("f.<setting>", "a setting of the step and its new value, e.g. f.model=haiku (GET the flow: each "
                                    "step's settings)", False)
DAYS = Field("days", f"a whole number of days back, or {ui_list.ALL}; none: every record", False)
PER = Field("per", f"how many a page holds, a whole number (none: {ui_list.Spec.per})", False)
PAGE = Field("page", "which page, from 1 (none: the first)", False)
PAGED = (PER, PAGE)
RUN_ID = Field("id", "the run's id (GET /runs lists them)")


def _filter_option(f: dataclasses.Field[Any]) -> Field:
    """A backlog filter as an option: what it means (board.Filters, its one owner) and, when its default is a value,
    that value as the field holds it: a blank default ("", False, ()) filters nothing and says no more."""
    default = "" if f.default in ("", False, ()) else f" (none: {f.default})"
    return Field(f.name, f.metadata["says"] + default, False)


BACKLOG_OPTIONS = tuple(_filter_option(f) for f in dataclasses.fields(factory_board.Filters))

ACTIONS: dict[str, Action] = {a.name: a for a in (
    Action("spend-on", "/engine/spend/on",
           "turn unattended agent runs on: flows may start agent sessions; runs held for it go on",
           _spend(True), preview=lambda ctx, f: {"unattended": {"now": ctx.settings.unattended, "after": True}},
           settings=("engine.toml:unattended",),
           topic=ENGINE, example=Example.of()),
    Action("spend-off", "/engine/spend/off",
           "turn unattended agent runs off: runs wait at their next agent step until it is on",
           _spend(False), settings=("engine.toml:unattended",),
           topic=ENGINE, example=Example.of()),
    Action("feed-set", "/engine/feeds/set", "set a feed's intervals: how often it pulls, and how often it reads everything",
           lambda ctx, f: ops.set_feed(ctx.settings, _need(f, "feed")[0], _feed_values(f), who=ctx.who),
           (Field("feed", "its name: <subject>/<kind>, e.g. machine/delivery or owner/repo/tasks"),
            Field("pull_seconds", "seconds between reads (at least 1)", False),
            Field("reconcile_seconds", "seconds between full reads (at least 1)", False)), preview=_feed_set_preview,
           settings=("engine.toml:feeds",),
           topic=ENGINE, example=Example.of({"feed": f"{SAMPLE.project}/tasks", "pull_seconds": "60"})),
    Action("reading-set", "/engine/readings/set",
           "set how fresh a reading is kept: read again behind the pages after this many seconds",
           lambda ctx, f: ops.set_reading(ctx.settings, _need(f, "kind")[0], _fresh_seconds(f), who=ctx.who),
           (Field("kind", "the reading, e.g. github.ci (the readings read lists them)"),
            Field("fresh_seconds", "seconds it is kept before it is read again")), preview=_reading_set_preview,
           settings=("engine.toml:readings",),
           topic=ENGINE, example=Example.of({"kind": "github.ci", "fresh_seconds": "60"})),
    Action("reading-again", "/engine/readings/again",
           "try the readings whose last read failed again now: each is read before it is next shown", _reading_again,
           (Field("kind", "only this reading, e.g. engine.state (all when empty)", False),),
           topic=ENGINE, example=Example.of({"kind": "github.ci"})),
    Action("feed-read", "/engine/feeds/read", "read a feed now (everything with full)", _feed_read,
           (Field("feed", "its name: <subject>/<kind>"),
            Field("full", "read everything, not only what changed", False)),
           topic=ENGINE, example=Example.of({"feed": f"{SAMPLE.project}/tasks"})),
    Action("deploy-source-set", "/engine/deploy-source",
           "set where the engine's code comes from and what ships by itself (deploy-source.toml; a key left empty goes "
           "back to its default)",
           lambda ctx, f: ops.set_deploy_source(ctx.settings, _deploy_source_keys(f), who=ctx.who),
           tuple(Field(k, DEPLOY_SOURCE_KEYS[k], False) for k in DEPLOY_SOURCE_KEYS), preview=_deploy_source_preview,
           settings=("deploy-source.toml:*",),
           topic=ENGINE, example=Example.of({"from": "origin"})),
    Action("at-once-set", "/engine/at-once",
           "set how many of a kind of work run at once on this machine (engine.toml max_parallel and [at_once]; a key "
           "left empty goes back to its derived default)",
           lambda ctx, f: ops.set_at_once(ctx.settings, _at_once_keys(f), who=ctx.who),
           tuple(Field(k, AT_ONCE_KEYS[k], False) for k in AT_ONCE_KEYS), preview=_at_once_preview,
           settings=("engine.toml:max_parallel", "engine.toml:at_once"),
           topic=ENGINE, example=Example.of({"tests": "2"})),
    Action("engine-set", "/engine/settings",
           "set this machine's engine settings in engine.toml (a key left empty goes back to its default; the "
           "Desk's address and the Temporal server's take hold once the engine restarts)",
           lambda ctx, f: _engine_set(ctx, _engine_values(f)),
           tuple(Field(k, f"engine.toml {k}", False) for k in ENGINE_SET),
           preview=lambda ctx, f: {"changes": _rows(ops.engine_settings_preview(ctx.settings, _engine_values(f),
                                                                                ENGINE_SET))},
           settings=tuple(f"engine.toml:{k}" for k in ENGINE_SET),
           topic=ENGINE, example=Example.of({"poll_seconds": "30"})),
    Action("pause", "/schedules/pause", "pause a flow's schedule", _schedule(True),
           (Field("schedule", "the schedule's id"), Field("note", "why, for whoever resumes it", False)),
           topic=FLOWS, example=Example.of({"schedule": f"schedule/{SAMPLE.project}/flow-{SAMPLE.process}-0",
                                            "note": "while the tracker is moved"})),
    Action("resume", "/schedules/resume", "resume a flow's schedule", _schedule(False),
           (Field("schedule", "the schedule's id"), Field("note", "a note", False)),
           topic=FLOWS, example=Example.of({"schedule": f"schedule/{SAMPLE.project}/flow-{SAMPLE.process}-0"})),
    Action("flow-run", "/projects/{project}/flows/run", "start a flow's run now", _flow_run,
           (P, FLOW, *(Field(t.data, f"{t.names}: run it on {t.label}", False) for t in factory_targets.TARGETS
                       if t.data),
            Field("schedule", "run it as this schedule trigger would (its index): on that schedule's subject", False),
            Field("data.<name>", "what the run is given, e.g. data.tag=v1.4.0", False)),
           preview=lambda ctx, f: {"starts": f"a run of {f.get('process', '')}",
                                   "spend_switch_on": ctx.settings.unattended},
           topic=RUNS, example=Example.of({"project": SAMPLE.project, "process": SAMPLE.process, "task": SAMPLE.task})),
    Action("flow-stop", "/runs/stop", "end an open run where it is: its session stops, it ends stopped",
           lambda ctx, f: ctx.on_engine(lambda c: ops.stop_run(c, ctx.settings, _need(f, "run")[0], who=ctx.who)),
           (Field("run", "the run's id"),), preview=lambda ctx, f: ops.stop_preview(ctx.settings, _need(f, "run")[0]),
           topic=RUNS, example=Example.of({"run": SAMPLE.open_run})),
    Action("flow-resume", "/runs/resume", "go on with a run the engine failed between steps, from where it is",
           lambda ctx, f: ctx.on_engine(lambda c: ops.resume_run(c, ctx.settings, _need(f, "run")[0], who=ctx.who)),
           (Field("run", "the run's id"),),
           preview=lambda ctx, f: ops.resume_preview(ctx.settings, _need(f, "run")[0]),
           topic=RUNS, example=Example.of({"run": SAMPLE.failed_run})),
    Action("flow-pause", "/runs/pause", "pause a run's running step: its session stops and its work is kept until you "
           "unpause it", lambda ctx, f: ctx.on_engine(lambda c: ops.pause_run(c, ctx.settings, _need(f, "run")[0],
                                                                                who=ctx.who, note=f.get("note", ""))),
           (Field("run", "the run's id"), Field("note", "why, for whoever unpauses it", False)),
           preview=lambda ctx, f: ops.pause_preview(ctx.settings, _need(f, "run")[0]),
           topic=RUNS, example=Example.of({"run": SAMPLE.open_run, "note": "the design is being rewritten"})),
    Action("flow-unpause", "/runs/unpause", "go on with a paused step, in its own session",
           lambda ctx, f: ctx.on_engine(lambda c: ops.unpause_run(c, ctx.settings, _need(f, "run")[0], who=ctx.who)),
           (Field("run", "the run's id"),),
           preview=lambda ctx, f: ops.unpause_preview(ctx.settings, _need(f, "run")[0]),
           topic=RUNS, example=Example.of({"run": SAMPLE.open_run})),
    Action("answer", "/decisions/answer", "answer a decision a run waits for", _answer,
           (Field("run", "the run's id"), STEP, Field("outcome", "the answer, as the decision lists it"),
            Field("note", "what to change, for the step that runs again", required=False)),
           topic=DECISIONS, example=Example.of({"run": SAMPLE.waiting_run, "step": SAMPLE.step,
                                                "outcome": "approved"})),
    Action("discuss", "/decisions/discuss", "open a discussion with the agent that wrote the work", _discuss,
           (Field("run", "the run's id"),),
           topic=DECISIONS, example=Example.of({"run": SAMPLE.waiting_run})),
    Action("trust-stop", "/projects/{project}/flows/trust-stop", "a trusted human step asks again, at once",
           lambda ctx, f: ops.stop_trusting(ctx.settings, _project(ctx, f), _need(f, "process")[0],
                                            _need(f, "step")[0], who=ctx.who),
           (P, FLOW, STEP),
           topic=FLOWS, example=Example.of({"project": SAMPLE.project, "process": SAMPLE.process,
                                            "step": SAMPLE.step})),
    Action("add-repo", "/projects/add", "add a checkout on this machine to the engine's projects", _add_repo,
           (Field("path", "the checkout's path on the control plane"),), settings=("engine.toml:repos",),
           topic=PROJECTS, example=Example.of({"path": SAMPLE.checkout})),
    Action("remove-repo", "/projects/remove", "remove a checkout from the engine's projects (history stays)",
           _remove_repo, (Field("entry", "the checkout as engine.toml lists it"),), preview=_remove_preview,
           settings=("engine.toml:repos",),
           topic=PROJECTS, example=Example.of({"entry": SAMPLE.checkout})),
    Action("ci-use", "/projects/{project}/ci/use", "set where CI runs, now (a live order), or back to the file's",
           _ci_use, (P, Field("order", "targets in order, comma-separated, or default")),
           preview=lambda ctx, f: {"order": {"now": list(ops.ci_snapshot(ctx.settings, _project(ctx, f)).order),
                                             "after": f.get("order", "")}},
           topic=CI, example=Example.of({"project": SAMPLE.project, "order": "default"})),
    Action("ci-tick", "/projects/{project}/ci/tick", "one pass of CI control: route, record, re-run what is stuck",
           lambda ctx, f: ops.ci_tick(ctx.settings, _project(ctx, f), who=ctx.who), (P,),
           topic=CI, example=Example.of({"project": SAMPLE.project})),
    Action("ci-settings", "/projects/{project}/ci/settings", "change [ci] in .factory.toml: opens a PR",
           _saved(lambda ctx, f, c: ops.ci_settings_save(c, ctx.settings, _project(ctx, f), _all_but_project(f),
                                                         who=ctx.who, person=ctx.person)),
           (P,), preview=_ci_settings_preview, settings=CI_FORM,
           topic=CI, example=Example.of({"project": SAMPLE.project})),
    Action("flow-change", "/projects/{project}/flows/change",
           "change one step's settings: starts flow.change, one commit on the config branch read by every run that "
           "starts after it (a PR for a project that has not moved)",
           _saved(lambda ctx, f, c: ops.change_flow(c, ctx.settings, _project(ctx, f), _need(f, "process")[0],
                                                    _need(f, "step")[0], f, who=ctx.who, person=ctx.person)),
           (P, FLOW, STEP, STEP_SETTING), preview=_flow_change_preview,
           topic=FLOWS, example=Example.of({"project": SAMPLE.project, "process": SAMPLE.process, "step": SAMPLE.step,
                                            "f.model": "haiku"})),
    Action("draft-add", "/projects/{project}/flows/draft/add", "add a change to the flow's draft",
           lambda ctx, f: ops.add_to_draft(ctx.settings, _project(ctx, f), _need(f, "process")[0],
                                           f.get("step", ""), f, who=ctx.who), (P, FLOW),
           topic=FLOWS, example=Example.of({"project": SAMPLE.project, "process": SAMPLE.process})),
    Action("draft-undo", "/projects/{project}/flows/draft/undo", "take one change out of the draft",
           lambda ctx, f: ops.undo_draft(ctx.settings, _project(ctx, f), _need(f, "process")[0],
                                         _index(f), who=ctx.who), (P, FLOW, Field("index", "the change's place")),
           topic=FLOWS, example=Example.of({"project": SAMPLE.project, "process": SAMPLE.process, "index": "0"})),
    Action("draft-discard", "/projects/{project}/flows/draft/discard", "drop the whole draft",
           lambda ctx, f: ops.discard_draft(ctx.settings, _project(ctx, f), _need(f, "process")[0], who=ctx.who),
           (P, FLOW),
           topic=FLOWS, example=Example.of({"project": SAMPLE.project, "process": SAMPLE.process})),
    Action("draft-publish", "/projects/{project}/flows/draft/publish",
           "publish the draft: starts flow.change, one commit on the config branch read by every run that starts "
           "after it (a PR for a project that has not moved)",
           _saved(lambda ctx, f, c: ops.publish_draft(c, ctx.settings, _project(ctx, f), _need(f, "process")[0],
                                                      who=ctx.who, person=ctx.person)),
           (P, FLOW), preview=_draft_preview,
           topic=FLOWS, example=Example.of({"project": SAMPLE.project, "process": SAMPLE.process})),
    Action("sdlc-init", "/projects/{project}/flows/add",
           "add a flow from the project's skills: starts flow.add, one commit on the config branch read by every run "
           "that starts after it (a PR for a project that has not moved)",
           _add_flow,
           (P, FLOW, Field("name", "the flow's name"), Field("steps", "its steps, comma-separated")),
           preview=_sdlc_preview,
           topic=FLOWS, example=Example.of({"project": SAMPLE.project, "process": "quick", "name": "Quick check",
                                            "steps": "verify,approve"})),
    Action("config-revert", "/projects/{project}/config-revert",
           "undo one change of the config branch: starts settings.change kind revert, one commit read by every run "
           "that starts after it",
           _saved(lambda ctx, f, c: ops.config_revert(c, ctx.settings, _project(ctx, f), _need(f, "commit")[0],
                                                      f.get("why", ""), who=ctx.who, person=ctx.person)),
           (P, Field("commit", "the change's commit (GET config-history lists them)"),
            Field("why", "why it is undone, kept on the commit", False)),
           preview=lambda ctx, f: ops.config_revert_preview(ctx.settings, _project(ctx, f), _need(f, "commit")[0]),
           topic=PROJECTS, example=Example.of({"project": SAMPLE.project, "commit": SAMPLE.commit,
                                               "why": "the gate was too strict"})),
    Action("template-override", "/projects/{project}/templates/override",
           "copy a factory template into the project to change it: opens a PR",
           _saved(lambda ctx, f, c: ops.override_template(c, ctx.settings, _project(ctx, f), _need(f, "name")[0],
                                                          who=ctx.who, person=ctx.person)),
           (P, Field("name", "the template's name")),
           preview=lambda ctx, f: {"copies": f.get("name", ""), "into": _project(ctx, f)},
           topic=PROJECTS, example=Example.of({"project": SAMPLE.project, "name": "release-notes"})),
    Action("deploy", "/engine/deploy", "deploy the source checkout's HEAD to the engine",
           lambda ctx, f: ops.start_deploy(ctx.settings, who=ctx.who), preview=_deploy_preview,
           topic=ENGINE, example=Example.of()),
    Action("production-deploy", "/projects/{project}/production/deploy",
           "roll a release out through an environment, wave by wave (its deployer acts on requests)",
           _person(_prod(lambda ctx, f: ctx.on_engine(lambda c: production.deploy(
               c, ctx.settings, _project(ctx, f), _need(f, "environment")[0], _need(f, "version")[0], ctx.who)))),
           (P, Field("environment", "e.g. production"), Field("version", "the commit or tag to deploy")),
           preview=_prod(lambda ctx, f: production.deploy_preview(ctx.settings, ctx.readings, _project(ctx, f),
                                                                  _need(f, "environment")[0], _need(f, "version")[0])),
           topic=PRODUCTION, example=Example.of({"project": SAMPLE.project, "environment": "production",
                                                 "version": "main"})),
    Action("production-approve", "/projects/{project}/production/approve",
           "say yes to the wave a rollout waits at (an instance whose gate asks)",
           _person(_prod(lambda ctx, f: ctx.on_engine(lambda c: production.approve(
               c, ctx.settings, _project(ctx, f), _need(f, "environment")[0], int(_need(f, "wave")[0]), ctx.who)))),
           (P, Field("environment", "e.g. production"), Field("wave", "the wave it waits at, from 1")),
           preview=_prod(lambda ctx, f: _approve_preview(ctx, f)),
           topic=PRODUCTION, example=Example.of({"project": SAMPLE.project, "environment": "production", "wave": "1"})),
    Action("production-rollback", "/projects/{project}/production/rollback",
           "ask an instance's deployer to go back to the release it ran before",
           _person(_prod(lambda ctx, f: production.rollback(ctx.settings, ctx.readings, _project(ctx, f),
                                                            _need(f, "instance")[0], ctx.who))), (P, INSTANCE),
           preview=_prod(lambda ctx, f: production.rollback_preview(ctx.settings, ctx.readings, _project(ctx, f),
                                                                    _need(f, "instance")[0])),
           topic=PRODUCTION, example=Example.of({"project": SAMPLE.project, "instance": "production/engine"})),
    Action("production-retire", "/projects/{project}/production/retire",
           "retire an instance whose machine is gone: nothing ships to it again, its history stays",
           _person(_prod(lambda ctx, f: production.retire(ctx.settings, _project(ctx, f), _need(f, "instance")[0],
                                                          ctx.who))), (P, INSTANCE),
           preview=lambda ctx, f: {"instance": f.get("instance", ""),
                                   "then": "it is paused and retired: nothing ships to it again, its history stays, "
                                           "and a machine may join under its name again"},
           topic=PRODUCTION, example=Example.of({"project": SAMPLE.project, "instance": "production/engine"})),
    Action("production-pause", "/projects/{project}/production/pause",
           "pause an instance: its deployer starts no rollout until it is resumed",
           _person(_prod(lambda ctx, f: production.pause(ctx.settings, _project(ctx, f), _need(f, "instance")[0],
                                                         _need(f, "reason")[0], ctx.who))),
           (P, INSTANCE, Field("reason", "why, for whoever resumes it")),
           preview=lambda ctx, f: {"instance": f.get("instance", ""),
                                   "then": "its deployer ships nothing there until someone resumes it"},
           topic=PRODUCTION, example=Example.of({"project": SAMPLE.project, "instance": "production/engine",
                                                 "reason": "a bad release"})),
    Action("production-resume", "/projects/{project}/production/resume",
           "resume a paused instance, or every paused instance of an environment",
           _person(_prod(lambda ctx, f: production.resume_environment(ctx.settings, _project(ctx, f),
                                                                      f["environment"], ctx.who)
                         if f.get("environment") else production.pause(ctx.settings, _project(ctx, f),
                                                                        _need(f, "instance")[0], None, ctx.who))),
           (P, Field("instance", "the instance, environment/instance, e.g. production/default; or", required=False),
            Field("environment", "an environment: every paused instance of it", required=False)),
           preview=_prod(lambda ctx, f: {"environment": f["environment"],
                                         "instances": list(production.paused_in(ctx.settings, _project(ctx, f),
                                                                                f["environment"])),
                                         "resumes": "their deployer may roll out again"} if f.get("environment")
                         else {"instance": f.get("instance", ""), "resumes": "its deployer may roll out again"}),
           topic=PRODUCTION, example=Example.of({"project": SAMPLE.project, "instance": "production/engine"})),
    Action("production-settings", "/projects/{project}/production/settings",
           "change how releases reach the product's environments (its delivery policy): "
           + LIVE,
           _prod(_saved(lambda ctx, f, c: production.policy_save(c, ctx.settings, _project(ctx, f),
                                                                 _all_but_project(f), ctx.who, person=ctx.person))),
           (P, Field("<where>.<setting>", "e.g. production.gate=ask, production/eu.gate= (follows its environment "
                                          "again), release=main; GET /production/policy lists them", False)),
           preview=_prod(lambda ctx, f: {**production.policy_preview(ctx.settings, _project(ctx, f),
                                                                     _all_but_project(f)),
                                         "live": ops.moved(ctx.settings, _project(ctx, f))}),
           settings=tuple(setting(f"deploy.{s.key}") for s in deploy_policy.at(deploy_policy.PROJECT)),
           topic=PRODUCTION, example=Example.of({"project": SAMPLE.project, "production.gate": "ask"})),
    Action("reconcile", "/engine/reconcile", "make the schedules match every project's flows, as merged, move the runs "
           "that can move onto the current build, and open a workflow for each run that waits with none",
           lambda ctx, f: {"report": ctx.on_engine(lambda c: ops.reconcile(c, ctx.settings, who=ctx.who))},
           preview=lambda ctx, f: ctx.on_engine(lambda c: ops.reconcile_preview(c, ctx.settings)),
           topic=ENGINE, example=Example.of()),
    Action("release-waits", "/engine/release-waits", "before going back to a build older than open waits: each "
           "workflow that waits for an answer lets its wait go and ends, its run log keeping the wait, so the older build "
           "answers it; this build's reconcile opens none of them again, and a released run waits with no answer until "
           "that build is made current or take-back-release opens it here again",
           lambda ctx, f: {"report": ctx.on_engine(lambda c: ops.release_waits(c, ctx.settings, who=ctx.who))},
           preview=lambda ctx, f: {"releases": ctx.on_engine(lambda c: ops.release_waits(c, ctx.settings,
                                                                                         preview=True))},
           topic=ENGINE, example=Example.of()),
    Action("take-back-release", "/engine/take-back-release", "when going back was dropped or the older build's deploy "
           "failed: open a workflow on this build again for each run whose wait release-waits let go, so this build "
           "answers it",
           lambda ctx, f: {"report": ctx.on_engine(lambda c: ops.take_back_release(c, ctx.settings, who=ctx.who))},
           preview=lambda ctx, f: {"opens": ctx.on_engine(lambda c: ops.take_back_release(c, ctx.settings,
                                                                                         preview=True))},
           topic=ENGINE, example=Example.of()),
    Action("emit", "/events/emit", "send an event: every flow listening for it starts", _emit,
           (Field("event", "the event's name, e.g. pr.merged"), Field("project", "only this project's flows", False),
            Field("data", "a JSON object of strings", False)),
           topic=FLOWS, example=Example.of({"event": "pr.merged", "project": SAMPLE.project})),
    Action("fleet-set", "/machines/set", "a machine's label or roles", _fleet_set,
           (Field("machine", "the machine's fleet id"), Field("label", "its label", False),
            Field("roles", "roles, comma-separated", False)),
           topic=FLEET, example=Example.of({"machine": SAMPLE.machine, "label": "the laptop"})),
    Action("act", "/projects/{project}/act",
           "a catalog action on the project, a task or an environment (task.create, task.start, …): starts the flow "
           "bound to it", _act,
           (P, Field("act", "the catalog's action, e.g. task.start"),
            *(Field(t.data, f"{t.names}, for an action on {t.label}", False)
              for t in factory_targets.TARGETS if t.data),
            Field("flow", "run this flow instead of the bound one (Run ▸)", False),
            Field("in.<input>", "each of the action's inputs, e.g. in.title", False)),
           preview=_act_plan,
           topic=TASKS, example=Example.of({"project": SAMPLE.project, "act": "task.start", "task": SAMPLE.task})),
    Action("support-close", "/projects/{project}/support/close",
           "close a support case by hand: starts the flow bound to it",
           lambda ctx, f: _act(ctx, _support_close(f)),
           (P, Field("case", "the case's number"), Field("reason", "why it is closed")),
           preview=lambda ctx, f: _act_plan(ctx, _support_close(f)),
           topic=SUPPORT, example=Example.of({"project": SAMPLE.project, "case": "7", "reason": "answered by mail"})),
    Action("flow-projects", "/flows/projects",
           "attach or detach a library flow across projects, and set what each needs: each change is its own "
           "flow-apply run, one commit on the config branch read by every run that starts after it (a PR for a "
           "project that has not moved, or a setting the code needs)",
           _flow_projects,
           (Field("flow_id", "the flow"), Field("home", "the one project whose own it is", False),
            Field("pick.<project>", "a project ticked now", False),
            Field("was.<project>", "a project ticked when the page was read", False),
            Field("set.<project>.<setting>", "a setting typed for a project (one of flow_settings)", False)),
           preview=_flow_projects_preview,
           topic=FLOWS, example=Example.of({"flow_id": SAMPLE.library_flow, f"was.{SAMPLE.project}": "on"})),
    Action("task-sync", "/projects/{project}/tasks/sync", "the project's feed reads its tracker now",
           lambda ctx, f: ctx.on_engine(lambda c: backlog.poke(c, ctx.settings, _project(ctx, f), bool(f.get("full")),
                                                               who=ctx.who)),
           (P, Field("full", "read everything, not only what changed", False)),
           topic=TASKS, example=Example.of({"project": SAMPLE.project})),
    Action("settings-set", "/projects/{project}/settings",
           "change the project's settings, each <section>.<key>: a live one (GET settings: its home) is "
           + LIVE + "; one the code needs, a PR to .factory.toml; a form mixing the two is refused",
           _saved(lambda ctx, f, c: ops.project_settings_save(c, ctx.settings, _project(ctx, f), _all_but_project(f),
                                                              who=ctx.who, person=ctx.person)),
           (P, Field("<section>.<key>", "a setting and its value, e.g. dispatch.max_parallel=3; a list one item per "
                                        "line; empty: back to its default. GET settings lists them", False)),
           preview=lambda ctx, f: {"changes": _rows(ops.project_settings_preview(ctx.settings, _project(ctx, f),
                                                                                  _all_but_project(f))),
                                   "live": ops.settings_live(ctx.settings, _project(ctx, f), _all_but_project(f))},
           settings=tuple(setting(n) for n in factory_config.declared() if factory_settingskinds.writable(n)),
           topic=PROJECTS, example=Example.of({"project": SAMPLE.project, "dispatch.max_parallel": "3"})),
    Action("practice-set", "/projects/{project}/practices/addendum",
           "change the project's addendum to a factory practice, its waivers among it: "
           + LIVE,
           _saved(lambda ctx, f, c: ops.practice_save(c, ctx.settings, _project(ctx, f), _need(f, "name")[0],
                                                      f.get("addendum", ""), who=ctx.who, person=ctx.person)),
           (P, Field("name", "the practice's name (GET practices lists them)"),
            Field("addendum", "the whole addendum: rules and pointers, a waiver one per line as `waive: <rule id> — "
                              "<reason>`; empty takes it out", False)),
           preview=lambda ctx, f: {"changes": _rows(ops.practice_preview(ctx.settings, _project(ctx, f),
                                                                          _need(f, "name")[0],
                                                                          f.get("addendum", ""))),
                                   "live": ops.moved(ctx.settings, _project(ctx, f))},
           topic=PROJECTS, example=Example.of({"project": SAMPLE.project, "name": "testing",
                                               "addendum": "waive: testing.one-tier — one tier here"})),
    Action("endings-set", "/projects/{project}/endings",
           "change how one kind of ending is told, or add a kind, in the project's endings.toml: opens a PR",
           _saved(lambda ctx, f, c: ops.endings_save(c, ctx.settings, _project(ctx, f), _need(f, "kind")[0],
                                                     _endings_fields(f), who=ctx.who, person=ctx.person)),
           (P, Field("kind", "the kind's id, e.g. agent.exited (GET endings lists them)"),
            *(Field(n, f"the kind's `{n}` (empty: the factory's, or none)", False)
              for n in factory_endingsources.ENTRY_FIELDS)),
           preview=lambda ctx, f: {"changes": _rows(ops.endings_preview(ctx.settings, _project(ctx, f),
                                                                         _need(f, "kind")[0], _endings_fields(f)))},
           settings=ENDINGS_FORM,
           topic=PROJECTS, example=Example.of({"project": SAMPLE.project, "kind": "agent.exited",
                                               "says": "the agent stopped before its step was done"})),
    Action("user-set", "/user/settings",
           "change your own settings in ~/.config/solo/factory.toml (spend, budgets, the org, this machine's "
           "[machine]), each <section>.<key>: written at once and logged",
           lambda ctx, f: {"changes": _rows(ops.set_user_settings(ctx.settings, dict(f), who=ctx.who))},
           (Field("<section>.<key>", "a setting and its value, e.g. cost.plan_monthly_usd=100; a table as its TOML "
                                     "with its header; empty: back to the default. GET user-settings lists them",
                  False),),
           preview=lambda ctx, f: {"changes": _rows(ops.user_settings_preview(dict(f)))},
           settings=("factory.toml:*",),
           topic=ENGINE, example=Example.of({"cost.plan_monthly_usd": "100"})),
    Action("tasks-settings", "/projects/{project}/settings/tasks",
           "change where the project's tasks live and how they map (.factory/tasks.toml): "
           + LIVE,
           _saved(lambda ctx, f, c: backlog.settings_save(c, ctx.settings, _project(ctx, f), _settings_form(f),
                                                          who=ctx.who, person=ctx.person)),
           (P,), preview=_tasks_settings_preview, settings=("tasks.toml:*",),
           topic=TASKS, example=Example.of({"project": SAMPLE.project})),
    Action("fleet-code", "/machines/code", "a one-time code a new machine joins with (engine.toml join_minutes)",
           _fleet_code, keeps_answer=False,
           topic=FLEET, example=Example.of()),
    Action("fleet-remove", "/machines/remove", "a machine leaves the fleet; its token stops working", _fleet_remove,
           (Field("machine", "the machine's fleet id"),),
           preview=lambda ctx, f: {"removes": f.get("machine", ""), "revokes": f"machine-{f.get('machine', '')}"},
           topic=FLEET, example=Example.of({"machine": SAMPLE.machine})),
    Action("machine-report", "/machines/{machine}/report", "a machine's report about itself (its own token only)",
           _report, (Field("machine", "the machine's fleet id"),), scope="machine",
           topic=FLEET, example=Example.of({"machine": SAMPLE.machine})),
)}


def _index(f: dict[str, str]) -> int:
    try:
        return int(_need(f, "index")[0])
    except ValueError:
        raise Refused("no such change in the draft") from None


# ---- the reads ------------------------------------------------------------------------------------------------------

def _flow(ctx: Ctx, p: Mapping[str, str]) -> Any:
    project, (process,) = _project(ctx, p), _need(p, "process")
    view = ops.flow_view(ctx.settings, project, process, days=_window(p))
    if not view.trigger_read:
        return view
    try:  # what its reads at the trigger found, counted by the engine; the engine down leaves it out (null)
        return ctx.on_engine(lambda c: ops.with_reads(c, view))
    except Exception:  # noqa: BLE001 — the flow is read all the same
        return view


def _ruler(ctx: Ctx, p: Mapping[str, str]) -> Any:
    project = _project(ctx, p)
    try:
        since = factory_flow.since_window(p.get("since") or "")  # none asked for: every run
        until = factory_flow.since_window(p["until"]) if p.get("until") else None
        return ops.ruler(ctx.settings, project, since, until, p.get("process", ""))
    except (ops.OpError, ValueError) as e:
        raise Refused(str(e)) from None


def _limits(ctx: Ctx, p: Mapping[str, str]) -> Any:
    project = _project(ctx, p)
    try:
        return ops.limits(ctx.settings, project).as_dict()
    except ops.OpError as e:
        raise Refused(str(e)) from None


def _config_check(ctx: Ctx, p: Mapping[str, str]) -> Any:
    [code] = _need(p, "code")
    try:
        files = json.loads(p.get("files") or "{}")
    except ValueError:
        raise Refused("files: a JSON object of text, by path") from None
    if not isinstance(files, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
        raise Refused("files: a JSON object of text, by path")
    return ops.config_check(ctx.settings, _project(ctx, p), code, files)


def _landing(ctx: Ctx, p: Mapping[str, str]) -> Any:
    project = _project(ctx, p)
    try:
        return ops.landing(ctx.settings, project, _page(p))  # every change that left, a page at a time
    except ops.OpError as e:
        raise Refused(str(e)) from None


def _flows_figures(ctx: Ctx, view: ops.FlowsView, days: int | None) -> ops.FlowsFigures:
    """The catalogue's figures, with its deciding flows' reads at the trigger counted by the engine; the engine down
    leaves the reads out, as `_flow` does."""
    figures = ops.flows_figures(ctx.settings, view, days=days)
    if not figures.deciding:
        return figures
    try:
        counted: ops.FlowsFigures = ctx.on_engine(lambda c: ops.flows_with_reads(c, figures))
    except Exception:  # noqa: BLE001 — the figures are read all the same
        return figures
    return counted


def _flows(ctx: Ctx, p: Mapping[str, str]) -> Any:
    """The catalogue, each flow with its runs and spend, every run's or over the `days` asked for, from the kept reading
    (the Desk's own, never waited for; the CLI's waits, readings.background False): None while it has never been read,
    never zeros. In the Desk it is read through the kind's one declared fetch, as the Desk's pages read it; a process
    that declares none (the CLI's, which ends with its answer) reads it here."""
    view = ops.flows_view(ctx.settings)
    days = _window(p)
    declared = ctx.readings.of("flows.figures").declared_fetch
    figures = ctx.readings.ask("flows.figures", readings_mod.scope(days),
                               None if declared else partial(_flows_figures, ctx, view, days))
    read = figures.value
    out = encode(view)
    for entry, x in zip(out["entries"], view.entries):
        entry["figures"] = encode(read.by_flow.get((x.home, x.id))) if read is not None else None
    return out | {"figures_as_of": figures.read_at, "figures_since": encode(read.since) if read is not None else None,
                  "figures_error": figures.error, "figures_unread": list(read.unread) if read is not None else []}


def _ci_read(snap: Any) -> dict[str, Any]:
    """The project's CI with the default branch's newest commit's one sentence beside its fields (control.tip_words)."""
    return {**encode(snap), "tip_words": factory_ci.tip_words(snap)[0]}


def _pipeline(ctx: Ctx, p: Mapping[str, str]) -> Any:
    settings_, view = ops.ci_pipeline(ctx.settings, _project(ctx, p), _need(p, "id")[0])
    return {"settings": settings_, "pipeline": view}


def _run(ctx: Ctx, p: Mapping[str, str]) -> Any:
    run = factory_runlog.get(_need(p, "id")[0])
    if run is None:
        raise Refused("no such run", 404, "not-found")
    try:
        heard = ctx.on_engine(lambda c: ops.run_heard(c, run))
    except Exception:  # noqa: BLE001 — the engine not answering: the run is said without it
        heard = None
    try:  # the events that woke its waits, from its workflows' history; the engine down leaves them out
        woke = ctx.on_engine(lambda c: ops.run_woke(c, run.id))
    except Exception:  # noqa: BLE001 — the run is read all the same
        woke = []
    return {"run": run, "why": ops.run_why(ctx.settings, run), "actions": ops.run_actions(run.id, woke),
            "outputs": ops.run_outputs(ctx.settings, run.id), "heard": heard, "lost": ops.run_lost(ctx.settings, run)}



def _ending_measure(ctx: Ctx, p: Mapping[str, str]) -> Any:
    project = _project(ctx, p) if p.get("project") else ""
    return ops.ending_measure(ctx.settings, project, _window(p))


def _kept(ctx: Ctx, p: Mapping[str, str]) -> Any:
    run_id, seq, (name,) = _need(p, "id")[0], p.get("seq", ""), _need(p, "name")
    paging = {k: int(p[k]) for k in ("offset", "limit") if p.get(k, "").isdigit()}
    got = ops.kept_text(run_id, int(seq), name, **paging) if seq.isdigit() else None
    if got is None:
        raise Refused("no such kept file", 404, "not-found")
    return got


def _page(p: Mapping[str, str]) -> tuple[int, int]:
    """Where the asked page starts and how many it holds (`per` items, page `page` from 1). `per` defaults to a list
    page's own size (listview.Spec.per), as the Desk's lists do."""
    try:
        per = int(p.get("per") or ui_list.Spec.per)
        page = int(p.get("page") or 1)
    except ValueError:
        raise Refused("per and page: whole numbers") from None
    if per < 1 or page < 1:
        raise Refused("per and page: whole numbers of at least 1")
    return (page - 1) * per, per


def _paged(items: Iterable[Any], p: Mapping[str, str]) -> list[Any]:
    """One page of a list: every item is reachable, none cut. `items` is read only as far as the page reaches, so a
    reader that yields newest first as it reads (runlog.each, ops.actions_newest) costs a page, not the history."""
    start, per = _page(p)
    return list(itertools.islice(items, start, start + per))


def _runs_of(p: Mapping[str, str]) -> Iterator[Any]:
    """The runs a read asks for, newest first, read as they are walked: every run, or one project's (project=) and
    one flow's (flow=)."""
    project, flow = (p.get("project") or "").strip(), (p.get("flow") or "").strip()
    runs: Iterator[Any] = factory_runlog.each(project, **({"process": flow} if flow else {}))
    return runs


def _runs_read(ctx: Ctx, p: Mapping[str, str]) -> list[Any]:
    """A page of runs (`_paged`), narrowed to one kind (kind=, a runlog.KINDS key) by the one classification,
    runlog.kind, with who waits as the inbox's reader finds it (ops.waits): read only when a kind is asked for."""
    runs = _runs_of(p)
    if asked := (p.get("kind") or "").strip():
        if asked not in factory_runlog.KIND:
            raise Refused("kind: one of " + ", ".join(factory_runlog.KIND))
        waiting = ops.waits(ctx.settings).ids
        runs = (r for r in runs if factory_runlog.kind(r, waiting) == asked)
    return _paged(runs, p)


def _run_kinds(ctx: Ctx, p: Mapping[str, str]) -> dict[str, Any]:
    """How many runs of each kind (runlog.tally), narrowed as `runs` is, each kind with its words and whether the Runs
    page offers it in one tap; `all`: every run counted."""
    counted = factory_runlog.tally(_runs_of(p), ops.waits(ctx.settings).ids)
    return {"kinds": [{"key": k.key, "word": k.word, "runs": counted[k.key], "quick": k.quick}
                      for k in factory_runlog.KINDS], "all": sum(counted.values())}


def _window(p: Mapping[str, str]) -> int | None:
    """The `days` a read is narrowed to: none or `all` is every record (a view's window is the person's, never ours)."""
    raw = (p.get("days") or "").strip()
    if raw in ("", ui_list.ALL):
        return None
    days: int | None = ui_list.window(raw)
    if days is None:
        raise Refused(f"days: a whole number of days, or {ui_list.ALL}")
    return days


def _deploy(ctx: Ctx, p: Mapping[str, str]) -> Any:
    found = ops.read_deploy(ctx.settings, _need(p, "id")[0])
    if found is None:
        raise Refused("no such deploy", 404, "not-found")
    return found


async def _stuck_runs(client: Any, settings: Any) -> dict[str, Any]:
    from engine import health

    return health.stuck_view(await health.read(client, settings))


def _projects(ctx: Ctx, p: Mapping[str, str]) -> Any:
    snap = ctx.on_engine(lambda c: ops.snapshot(c, ctx.settings))
    return [{"id": r.project, "name": r.label, "checkout": r.entry, "problem": r.problem, "flows": r.processes,
             "schedules": r.flows} for r in snap.repos]


# the answers these reads' handlers build themselves (their keys are said here, beside them)
DEPLOY_KEYS = (Field("deploy_id", "the deploy's id"), Field("log", "its log, as text"),
               Field("state", "where it stands: running, ended or failed"),
               Field("exit_code", "its exit code (null: still running)"),
               Field("meta", "what it deploys: the source, the commit and who asked"))
DECISION_KEYS = (
    *(Field(k, s) for k, s in (
        ("run", "the run's id"), ("project", "its project"), ("process", "its flow"), ("name", "the flow's name"),
        ("target", "what the run acts on"), ("subject", "which one"), ("step", "the step that waits"),
        ("step_name", "the step's name"), ("executor", "what runs the run's agent steps"),
        ("since", "since when it waits"), ("kind", "what kind of wait: a decision, an agent's question, a pause, a "
                                                "hold"),
        ("says", "what it asks, in one sentence"), ("word", "where it stands, in a word or two"),
        ("gap", "how long it has waited"), ("reminded", "when the person was last reminded"),
        ("waits_for", "who it waits for, in words"), ("command", "the command that answers it"),
        ("offers", "what answering it offers"))),
    # what a kind of wait adds (a decision's outcomes, an agent's question), and why a run's wait can't be read
    *(Field(k, s, False) for k, s in (
        ("asks", "when the step asks: always, or once it is trusted"), ("streak", "how many times in a row it was "
                                                                              "approved as it is"),
        ("trust_lost", "when and why the step lost its trust (null: it did not)"),
        ("shows", "what the decision shows the person"), ("outcomes", "the answers it takes"),
        ("exits", "where each answer goes on to"), ("approve_note", "whether an approval may carry a note"),
        ("author", "the step that wrote the work decided on"), ("goes_on", "what happens when it is approved"),
        ("goes_to", "the step a revision goes back to"), ("discuss", "whether it can be discussed with the agent"),
        ("support", "the support case that handles it"), ("question", "an agent's question"),
        ("handled", "who asks the person instead (support), \"\" none"),
        ("working", "whether the agent's session works on while it asks"),
        ("boxes", "the boxes its form asks the person to tick"), ("case", "the case for it, as its brief makes it"),
        ("title", "the title of what it acts on"), ("discussion", "the discussion of it with the agent"),
        ("finding", "what it is about, in a sentence"), ("set", "the set of views it shows"),
        ("set_name", "that set's name"), ("detail", "what kind of thing is decided on"),
        ("views", "the views it shows"), ("files", "the files it shows"), ("form", "the form it asks to be filled"),
        ("text", "the document decided on, as text"), ("answer", "the answer given so far"),
        ("unread", "why the run's wait can't be read")))
)


READS: dict[str, Read] = {r.name: r for r in (
    Read("engine", "/engine", "the engine: its settings, the projects it serves, its schedules and the builds its "
         "workers run", lambda ctx, p: ctx.on_engine(lambda c: ops.snapshot(c, ctx.settings)),
         settings=("engine.toml:*",),
         topic=ENGINE, options=(),
         answer=(Field("settings", "this machine's engine settings (engine.toml), each with its value in force"),
                 Field("repos", "each checkout the engine serves: entry, root, project, problem, flows, processes, "
                                "departments"),
                 Field("schedules", "every factory schedule, including any no configured repo claims"),
                 Field("builds", "each build the engine's workers run, and which of them poll now"),
                 Field("current_build", "the build new runs start on (null: none yet)"),
                 Field("department_names", "the org's departments in its order: id and name"),
                 Field("build_waiters", "the starts waiting for a build that reads their repo"),
                 Field("build_waiters_error", "why the starts waiting for a build could not be read (\"\": they "
                                              "were)")),
         example=Example.of()),
    Read("stuck-runs", "/engine/stuck-runs", "the open runs that cannot move: a workflow task that keeps failing, or a "
         "run pinned to a build no worker polls", lambda ctx, p: ctx.on_engine(lambda c: _stuck_runs(c, ctx.settings)),
         topic=ENGINE, options=(),
         answer=(Field("runs", "each stuck run, its flow and why"),
                 Field("error", "why they could not be read (unknown, never none; \"\": they were)"),
                 Field("says", "the engine's health, in one sentence about them")),
         example=Example.of()),
    Read("deploy-source", "/engine/deploy-source", "where the engine's code comes from (deploy-source.toml)",
         lambda ctx, p: _deploy_source(), settings=("deploy-source.toml:*",), topic=ENGINE, options=(),
         answer=(*(Field(k, DEPLOY_SOURCE_KEYS[k]) for k in DEPLOY_SOURCE_KEYS),
                 Field("says", "the whole source, in words")),
         example=Example.of()),
    Read("machines", "/machines", "the fleet: every machine and its roles", lambda ctx, p: ops.fleet(ctx.settings),
         topic=FLEET, options=(),
         answer=(Field("id", "the machine's fleet id"), Field("label", "its label"),
                 Field("roles", "its roles in the fleet"), Field("joined_at", "when it joined"),
                 Field("reported_at", "when it last reported about itself (null: never)"),
                 Field("report", "what it last reported about itself")),
         many=True, example=Example.of()),
    Read("feeds", "/engine/feeds", "every feed: what it keeps current, how it learns of change, its intervals and what "
         "it last read", lambda ctx, p: ctx.on_engine(lambda c: ops.feed_views(c, ctx.settings)),
         settings=("engine.toml:feeds",), topic=ENGINE, options=(),
         answer=(Field("kind", "the kind of feed, e.g. tasks"), Field("subject", "what it reads: a project or machine"),
                 Field("says", "what it keeps current, in words"),
                 Field("pull_seconds", "seconds between its reads"),
                 Field("reconcile_seconds", "seconds between its full reads"),
                 Field("ok", "whether its last read worked"), Field("message", "what its last read said"),
                 Field("changed", "what its last read changed"), Field("read_at", "when it last read"),
                 Field("push", "whether it learns of change by push, not by pulling only"),
                 Field("why_not_push", "why it pulls only (\"\": it is pushed to)"),
                 Field("verdict", "how it does, in one word"), Field("reason", "why, in words")),
         many=True, example=Example.of()),
    Read("readings", "/engine/readings", "every reading the Desk keeps: its source, how fresh it is kept, past what "
         "age it is stale, and its keys kept and failed", lambda ctx, p: ctx.readings.overview(),
         settings=("engine.toml:readings",), topic=ENGINE, options=(),
         answer=(Field("kind", "the reading, e.g. github.ci"), Field("source", "where it is read from"),
                 Field("fresh_seconds", "seconds it is kept before it is read again, as set"),
                 Field("declared_fresh_seconds", "the seconds its source declares"),
                 Field("stale_seconds", "past this age it is shown as stale"),
                 Field("local", "whether it is read on this machine"),
                 Field("kept", "the keys it holds"), Field("failed", "the keys whose last read failed")),
         many=True, example=Example.of()),
    Read("projects", "/projects", "every project, its flows and schedules", _projects, topic=PROJECTS, options=(),
         answer=(Field("id", "the project's id, e.g. owner/repo"), Field("name", "its name"),
                 Field("checkout", "its checkout, as engine.toml lists it"),
                 Field("problem", "why its settings can't be read (null: they can)"),
                 Field("flows", "the flows it has"), Field("schedules", "each flow's schedules")),
         many=True, example=Example.of()),
    Read("flows", "/flows", "every flow, by department, with the projects that have it and each one's figures: runs, "
         "tokens, plan and billed cost, and times", _flows, topic=FLOWS, options=(DAYS,),
         answer=(*keys_of(ops.FlowsView),
                 Field("figures_as_of", "when the figures were read (null: never yet; each entry's figures are null "
                                        "until they are)"),
                 Field("figures_since", "where the figures' window starts (null: every run)"),
                 Field("figures_error", "why the figures' last read failed (null: it did not)"),
                 Field("figures_unread", "each project whose spend could not be counted, as \"project: why\"")),
         example=Example.of({"days": "30"})),
    Read("flow-base", "/flows/{id}",
         "one flow as every project starts from it: its steps and the projects that have it", _base_flow, topic=FLOWS,
         options=(Field("id", "the library flow's id, e.g. feature-delivery (GET /flows lists them)"),
                  Field("home", "the one project whose own flow it is; none: the library's", False)),
         answer=keys_of(ops.FlowView), example=Example.of({"id": SAMPLE.library_flow})),
    Read("report", "/projects/{project}/reports/{subject}", "the engine's facts about one piece of work: its state, "
         "stage, step times against their usual and proof counts", lambda ctx, p: _work_report(ctx, p), topic=TASKS,
         options=(P, Field("subject", "the piece of work, <kind>-<key>, e.g. task-42")),
         answer=(Field("report", "the facts: state, stage, each step's time against its usual, the proof counts"),),
         example=Example.of({"project": SAMPLE.project, "subject": SAMPLE.report})),
    Read("flow", "/projects/{project}/flows/{process}", "one flow of a project: its steps, spend and runs", _flow,
         topic=FLOWS, options=(P, FLOW, DAYS), answer=keys_of(ops.FlowView),
         example=Example.of({"project": SAMPLE.project, "process": SAMPLE.process, "days": "30"})),
    Read("ruler", "/projects/{project}/ruler", "the ruler over a window: per flow, each task's time split into "
         "machine, waiting for a person and in a queue, what failed and the machine time lost; and the settings "
         "changes that landed in the window", _ruler, topic=MEASURES,
         options=(P, Field("since", "where the window starts: 30m, 24h, 7d, 2w, a date, or all; none: every run",
                           False),
                  Field("until", "where it ends, in the same forms; none: now", False),
                  Field("process", "only this flow, e.g. feature-delivery", False)),
         answer=(Field("project", "the project's id"),
                 Field("since", "where the window starts (null: every run)"),
                 Field("until", "where it ends (null: now)"),
                 Field("flows", "each flow's measures: per task, machine time, waiting and queue time, failed runs by "
                                "class, the share of machine time on repeated steps, landings and failed rollouts, "
                                "each step's time and failures, the machine time lost by class (`lost`, `lost_parts`)"),
                 Field("settings_changes", "the settings changes that landed in the window")),
         example=Example.of({"project": SAMPLE.project, "since": "7d"})),
    Read("limits", "/projects/{project}/limits", "which limit the line is over: each of the ruler's numbers over the "
         "last [limits] window tasks of the delivery flows, against its limit, with what it rests on",
         _limits, settings=(setting("limits.*"),), topic=MEASURES, options=(P,),
         answer=(Field("window", "how many tasks the window counts"), Field("tasks", "the tasks it counts"),
                 Field("until", "where the window ends"),
                 Field("figures", "each number against its limit, with what it rests on"),
                 Field("over", "the limits crossed: dispatch then starts only a fix to the line"),
                 Field("stops", "what crossing each limit stops"), Field("says", "the finding, in words"),
                 Field("machine", "the window's machine time, against no limit"),
                 Field("lost", "the machine time lost, by class"),
                 Field("lost_parts", "where the lost machine time went"),
                 Field("ended", "the runs that ended in the window")),
         example=Example.of({"project": SAMPLE.project})),
    Read("blocks", "/projects/{project}/blocks", "every block a step can be made of",
         lambda ctx, p: ops.blocks(ctx.settings, _project(ctx, p)), topic=FLOWS, options=(P,),
         answer=tuple(f for f in keys_of(factory_sdlc.Block) if f.name != "path"),  # ops.blocks leaves the path out
         many=True, example=Example.of({"project": SAMPLE.project})),
    Read("landing", "/projects/{project}/landing", "the lane onto the default branch: whether it holds and why, the "
         "changes in it in their order and every one that left it, newest first", _landing, topic=CI,
         options=(P, *PAGED),
         answer=(Field("held", "whether the lane holds, and why"), Field("since", "since when it holds"),
                 Field("queue", "the changes in it, in their order"),
                 Field("recent", "this page of the changes that left it, newest first: each with its state and why "
                                 "(landed, put out with the reason and the failed log, the rollout that carries it)"),
                 Field("refused_drops", "the names whose drop the CI system refused for good, each with `words`: "
                                        "what it is and what ends it")),
         example=Example.of({"project": SAMPLE.project, "per": "20"})),
    Read("ci", "/projects/{project}/ci", "a project's CI: where it runs, its targets, runs, what is stuck, and the "
         "default branch's newest commit with its tests",
         lambda ctx, p: _ci_read(ops.ci_snapshot(ctx.settings, _project(ctx, p))), settings=CI_FORM, topic=CI,
         options=(P,),
         answer=(*keys_of(factory_ci_model.Snapshot),
                 Field("tip_words", "the default branch's newest commit and its tests, in one sentence")),
         example=Example.of({"project": SAMPLE.project})),
    Read("tests", "/projects/{project}/tests", "a project's full tests, one unit: what they are, where they run, this "
         "week's measures and the settings that steer them",
         lambda ctx, p: factory_ci_fulltests.summary(ops.tests_read(ctx.settings, _project(ctx, p))),
         settings=TESTS_FORM, topic=CI, options=(P,),
         answer=(Field("project", "the project's id"), Field("default_branch", "its default branch"),
                 Field("lede", "what the tests are, in one sentence"),
                 Field("unit", "the tests as one unit: their command and groups"),
                 Field("places", "where they run: at landing, always, and each step a flow places"),
                 Field("places_error", "why the places could not be read (\"\": they were)"),
                 Field("week", "this week's measures, each with its source"),
                 Field("settings", "the settings that steer them, each with its home and the action that changes it"),
                 Field("refused", "what the CI system refused, and why")),
         example=Example.of({"project": SAMPLE.project})),
    Read("pipeline", "/projects/{project}/ci/pipelines/{id}", "one CI run, as its stages", _pipeline, topic=CI,
         options=(P, Field("id", "the CI run's id (GET ci lists the recent ones)")),
         answer=(Field("settings", "the project's CI settings the run is read with"),
                 Field("pipeline", "the run: its stages and each one's jobs")),
         example=Example.of({"project": SAMPLE.project, "id": SAMPLE.pipeline})),
    Read("endings", "/projects/{project}/endings", "every sentence a run of the project can end with: each kind of the "
         "factory's catalogue and the project's own endings.toml beside it",
         lambda ctx, p: ops.endings_view(ctx.settings, _project(ctx, p)), settings=ENDINGS_FORM, topic=PROJECTS,
         options=(P,),
         answer=(Field("kinds", "each kind: what it declares, whether the project's file sets it (`own`) and its "
                                "sample told as every face tells it (`told`)"),
                 Field("tones", "the tones a kind can take"), Field("sources", "the sources an ending comes from"),
                 Field("classes", "the classes of cause a kind can name"),
                 Field("file", "the project's endings.toml: where it is and what it says")),
         example=Example.of({"project": SAMPLE.project})),
    Read("ending-measure", "/ending-measure", "how completely the steps that ended badly over the window were recorded",
         _ending_measure, topic=MEASURES,
         options=(Field("project", "only this project's steps, e.g. owner/repo; none: every project's", False),
                  Field("days", f"a whole number of days back, or {ui_list.ALL}; none: the history the engine keeps",
                        False)),
         answer=(Field("ended", "the steps that ended badly"), Field("complete", "those recorded completely"),
                 Field("legacy", "those from before the record"),
                 Field("fallback", "each fallback by step and kind, with its sentence"),
                 Field("says", "the finding, in words"), Field("since", "where the window starts"),
                 Field("days", "the window, in days (null: the history the engine keeps)")),
         example=Example.of({"project": SAMPLE.project, "days": "14"})),
    Read("runs", "/runs", "every flow run, newest first, a page at a time", _runs_read, topic=RUNS,
         options=(Field("project", "only this project's runs, e.g. owner/repo", False),
                  Field("flow", "only this flow's runs, e.g. feature-delivery", False),
                  Field("kind", "only runs of this kind: " + ", ".join(factory_runlog.KIND) + " (GET /runs/kinds "
                                "counts them)", False), *PAGED),
         answer=tuple(f for f in keys_of(factory_runlog.Run) if f.name not in factory_runlog.LEFT_OUT), many=True,
         example=Example.of({"project": SAMPLE.project, "kind": "waiting", "per": "20"})),
    Read("run-kinds", "/runs/kinds", "how many runs of each kind, the one way every face tells runs apart", _run_kinds,
         topic=RUNS,
         options=(Field("project", "only this project's runs, e.g. owner/repo", False),
                  Field("flow", "only this flow's runs, e.g. feature-delivery", False)),
         answer=(Field("kinds", "each kind: its key, words, count and whether the Runs page offers it in one tap "
                                "(quick)"),
                 Field("all", "every run counted")),
         example=Example.of({"project": SAMPLE.project})),
    Read("run", "/runs/{id}", "one run: its steps and what each did, the files each step attempt kept, and where its "
         "machine time was lost", _run, topic=RUNS, options=(RUN_ID,),
         answer=(Field("run", "the run as the run log keeps it, its steps among it"),
                 Field("why", "why it ended, or where it stands, in words"),
                 Field("actions", "each command a step ran and its exit; a `woke` row is the event a waiting step's "
                                  "wait was for, ts when it happened and seconds the lag to hear it"),
                 Field("outputs", "the files each step attempt kept, by name and size"),
                 Field("heard", "what the engine heard from it (null: the engine did not answer)"),
                 Field("lost", "where its machine time was lost: each class's seconds, `lost_parts` with each round's "
                               "sender and cause, each lost attempt (null when its flow can't be read)")),
         example=Example.of({"id": SAMPLE.run})),
    Read("kept", "/runs/{id}/kept/{seq}", "a file a step attempt kept, as text, a page of lines at a time", _kept,
         topic=RUNS,
         options=(RUN_ID, Field("seq", "the step attempt's number, from 1"),
                  Field("name", "a file its outputs list, e.g. tiers.md (GET /runs/{id} lists them)"),
                  Field("offset", "the first line, from 1; none: the first", False),
                  Field("limit", "how many lines; none: to the end", False)),
         answer=(Field("name", "the file's name"), Field("bytes", "its size"), Field("lines", "how many lines it has"),
                 Field("offset", "the first line shown"), Field("text", "the lines shown"),
                 Field("next_offset", "where the next page starts (0: at the end)")),
         example=Example.of({"id": SAMPLE.run, "seq": SAMPLE.seq, "name": SAMPLE.kept})),
    Read("deploys", "/engine/deploys", "every engine deploy, newest first, a page at a time",
         lambda ctx, p: _paged(ops.deploys_newest(ctx.settings), p), topic=ENGINE, options=PAGED,
         answer=DEPLOY_KEYS, many=True, example=Example.of({"per": "10"})),
    Read("deploy", "/engine/deploys/{id}", "an engine deploy: its log and whether it has ended", _deploy, topic=ENGINE,
         options=(Field("id", "the deploy's id (GET /engine/deploys lists them)"),), answer=DEPLOY_KEYS,
         example=Example.of({"id": SAMPLE.deploy})),
    Read("templates", "/projects/{project}/templates", "every document template the project's flows can use",
         lambda ctx, p: ops.templates_view(ctx.settings, _project(ctx, p)), topic=PROJECTS, options=(P,),
         answer=(Field("name", "the template's name"), Field("path", "its file"),
                 Field("source", "whose file: the factory's, or the project's own"),
                 Field("purpose", "what it is for"), Field("sections", "its sections"),
                 Field("boxes", "the boxes it asks the reader to tick"), Field("text", "the template, as text"),
                 Field("copied", "whether the project holds a copy of the factory's"),
                 Field("factory_changed", "whether the factory's has changed since the project copied it"),
                 Field("problems", "what is wrong with it")),
         many=True, example=Example.of({"project": SAMPLE.project})),
    Read("production", "/production", "every product's production: instances, releases, health, rollouts, and each "
         "environment's next release", lambda ctx, p: production.read(ctx.settings, ctx.readings, _runs(ctx)),
         topic=PRODUCTION, options=(),
         answer=(Field("products", "each product's production, as GET /projects/{project}/production answers it"),
                 Field("undeclared", "the projects that declare no production")),
         example=Example.of()),
    Read("production-policy", "/production/policy", "every delivery setting: where it may be set, its options and what "
         "each means", lambda ctx, p: _policy(), topic=PRODUCTION, options=(),
         answer=(Field("key", "the setting's key"), Field("label", "its name"),
                 Field("question", "what it decides, as a question"),
                 Field("levels", "where it may be set: the project, an environment, an instance"),
                 Field("default", "what holds when it is not set"),
                 Field("options", "each value it takes, with its label and what it means"),
                 Field("unit", "a number's unit", False)),
         many=True, example=Example.of()),
    Read("product-production", "/projects/{project}/production", "one product's production",
         lambda ctx, p: production.product(ctx.settings, ctx.readings, _project(ctx, p), _runs(ctx)),
         topic=PRODUCTION, options=(P,),
         answer=(Field("project", "the project's id"), Field("label", "its name"),
                 Field("deploy", "its [deploy] settings"), Field("instances", "each instance and its health"),
                 Field("problem", "why production can't be read (null: it can)"),
                 Field("rollouts", "each environment's rollout"), Field("releases", "the releases"),
                 Field("ci_gate", "the CI a release must pass"),
                 Field("next", "each environment's next release"),
                 Field("flows", "the flows that change production"),
                 Field("inventory", "what runs where"), Field("silent", "the instances that have not reported"),
                 Field("live", "whether a change of its policy is live (the project has moved)")),
         example=Example.of({"project": SAMPLE.project})),
    Read("causes", "/causes", "the classes a failed step records its cause in, and what each means",
         lambda ctx, p: [{"class": c, "means": factory_causes.MEANS[c]} for c in factory_causes.CLASSES],
         topic=RUNS, options=(),
         answer=(Field("class", "the class"), Field("means", "what it means")), many=True, example=Example.of()),
    Read("places", "/places", "the run places: each project's limit, the runs that hold its places and those waiting "
         "for one in their turn, and the machine's limit", lambda ctx, p: ops.places(ctx.settings), topic=RUNS,
         options=(),
         answer=(Field("machine", "the machine's limit (engine.toml max_parallel)"),
                 Field("used", "the places held over every project"),
                 Field("projects", "each project: its limit, the runs that hold its places and those waiting for one "
                                   "(a resume before a new start), and why its limit can't be read")),
         example=Example.of()),
    Read("at-once", "/engine/at-once", "how many of each kind of work run at once on this machine",
         lambda ctx, p: ops.at_once(ctx.settings), settings=("engine.toml:max_parallel", "engine.toml:at_once"),
         topic=ENGINE, options=(),
         answer=(Field("count", "the kind of work: its key, label and what it means"),
                 Field("value", "the count in effect (null: every one planned)"),
                 Field("chosen", "whether it was set"), Field("default", "the default it is derived from")),
         many=True, example=Example.of()),
    Read("decisions", "/decisions", "every decision a run waits for", lambda ctx, p: ops.inbox(ctx.settings),
         topic=DECISIONS, options=(), answer=DECISION_KEYS, many=True, example=Example.of()),
    Read("flow-watch", "/runs/{id}/watch", "wait until a run needs a person, ends or fails, then say which, what it "
         "asks and the command that answers it",
         lambda ctx, p: ctx.on_engine(lambda c: ops.watch_run(c, ctx.settings, _need(p, "id")[0])),
         still={"state": "still"}, topic=RUNS, options=(RUN_ID,),
         answer=(Field("run", "the run's id"),
                 Field("state", "waits, ended or failed; still when the face's bound passed: ask again"),
                 Field("kind", "what kind of wait", False), Field("waits_for", "who it waits for", False),
                 Field("step", "the step it is at", False), Field("says", "where it stands, in words", False),
                 Field("asks", "what it asks", False), Field("since", "since when it waits", False),
                 Field("late", "whether it waits past its reminder", False),
                 Field("command", "the command that answers it", False),
                 Field("result", "how it ended", False)),
         example=Example.of({"id": SAMPLE.run})),
    Read("waits", "/projects/{project}/waits", "how long runs wait for a person and whether reminders help, by flow "
         "and step, over the run log's window", lambda ctx, p: ops.wait_report(ctx.settings, _project(ctx, p)),
         settings=(setting("waits.*"),), topic=MEASURES, options=(P,),
         answer=(Field("rows", "each flow and step: waits, median, longest, reminders, helped"),
                 Field("since", "where the window starts"), Field("says", "the finding, in words"),
                 Field("settings", "the project's [waits] settings")),
         example=Example.of({"project": SAMPLE.project})),
    Read("costs", "/costs", "agent spend, every day since the first or over the last days asked for",
         lambda ctx, p: ops.costs_view(ctx.settings, days=_window(p)), topic=MEASURES, options=(DAYS,),
         answer=keys_of(ops.CostsView), example=Example.of({"days": "30"})),
    Read("actions", "/actions", "every change made, by whom, newest first, a page at a time",
         lambda ctx, p: _paged(ops.actions_newest(ctx.settings), p), topic=MEASURES, options=PAGED,
         answer=(Field("time", "when it was made"), Field("who", "who made it: desk, cli, token:<name>, a machine"),
                 Field("action", "the action, e.g. settings-set"), Field("target", "what it changed"),
                 Field("before", "what it was before (null: nothing)"), Field("after", "what it is after")),
         many=True, example=Example.of({"per": "20"})),
    Read("support", "/projects/{project}/support", "a project's open support cases, what support may do there and how "
         "each is set, and why it is not working", _support, topic=SUPPORT, options=(P,),
         answer=(Field("project", "the project's id"), Field("enabled", "whether support is on"),
                 Field("problems", "why it is not working"), Field("cases", "the open cases"),
                 Field("operations", "what support may do, and how each is set")),
         example=Example.of({"project": SAMPLE.project})),
    Read("backlog", "/projects/{project}/backlog", "a project's backlog: every task where it sits",
         lambda ctx, p: factory_board.board_json(backlog.board(ctx.settings, _project(ctx, p),
                                                               factory_board.Filters.parse(p)).board),
         topic=TASKS, options=(P, *BACKLOG_OPTIONS), answer=tuple(Field(k, s) for k, s in factory_board.BOARD_KEYS),
         example=Example.of({"project": SAMPLE.project, "view": "list", "lanes": "priority"})),
    Read("task", "/projects/{project}/tasks/{key}", "one task: every field the tracker gave, its links and runs", _task,
         topic=TASKS, options=(P, Field("key", "the task's key, e.g. 42")),
         answer=tuple(Field(k, s) for k, s in factory_board.CARD_KEYS),
         example=Example.of({"project": SAMPLE.project, "key": SAMPLE.task})),
    Read("settings", "/projects/{project}/settings", "every setting of the project as its default branch and its "
         "config branch have it", lambda ctx, p: ops.project_settings(ctx.settings, _project(ctx, p)),
         settings=(f"{factory_confighome.CODE_FILE}:*", f"{factory_confighome.SETTINGS_FILE}:*"), topic=PROJECTS,
         options=(P,),
         answer=(Field("project", "the project's id"), Field("ref", "the default branch's commit it was read at"),
                 Field("config_ref", "the config branch's commit it was read at (\"\": none)"),
                 Field("moved", "whether the project has moved: a live setting is on the config branch"),
                 Field("settings", "each setting: its home (`home`, `label`: with the code, by PR; or live, on the "
                                   "config branch) and the file it is read from, its value in force, what the file "
                                   "says (null: the default holds), its default, whether it is a table, whether the "
                                   "settings form (settings-set) changes it, and for a live one who set it last, when "
                                   "and why (`set_by`; absent: the default)")),
         example=Example.of({"project": SAMPLE.project})),
    Read("config-history", "/projects/{project}/config-history", "every change on the project's config branch, newest "
         "first", lambda ctx, p: ops.config_history(ctx.settings, _project(ctx, p), _page(p)), topic=PROJECTS,
         options=(P, *PAGED),
         answer=(Field("project", "the project's id"), Field("moved", "whether the project has moved"),
                 Field("changes", "this page of the changes: when, its title, who and why, its run, kind, settings "
                                  "and files, and whether it can be undone (`undo`: why not; `blocked_by`: the change "
                                  "to undo first)"),
                 Field("total", "how many changes there are"),
                 Field("empty", "what the page says when there are none", False),
                 Field("problem", "what is wrong with the branch (null: none): its `kind` (`lost`, `absent`, "
                                  "`unmarked`), `heading`, `words` naming what restores it, `consequence` for a save, "
                                  "`said`, and `reads_refused`"),
                 Field("saves_refused", "the words every save is refused with while the problem holds", False)),
         example=Example.of({"project": SAMPLE.project, "per": "20"})),
    Read("config-check", "/projects/{project}/config-check", "whether this engine's build reads a change of the config "
         "branch, laid over a code commit and read and checked as a run reads them", _config_check, topic=PROJECTS,
         options=(P, Field("code", "the code commit the files are laid over"),
                  Field("files", "a JSON object of the config branch's files as text, by path; none: {}", False)),
         answer=(Field("problems", "what is wrong when it is read (none: it reads them)"),),
         example=Example.of({"project": SAMPLE.project, "code": "main"})),
    Read("tasks-settings", "/projects/{project}/settings/tasks", "where the project's tasks live, how they map, the "
         "check and the feed", lambda ctx, p: backlog.settings_view(ctx.settings, _project(ctx, p)),
         settings=("tasks.toml:*",), topic=TASKS, options=(P,), answer=keys_of(backlog.SettingsView),
         example=Example.of({"project": SAMPLE.project})),
    Read("practices", "/projects/{project}/practices", "every practice of the project as its default branch has it: "
         "whether it applies and why, its rules, the project's addendum and what is wrong in its files",
         lambda ctx, p: ops.practices_view(ctx.settings, _project(ctx, p)), topic=PROJECTS, options=(P,),
         answer=(Field("project", "the project's id"), Field("ref", "the default branch's commit it was read at"),
                 Field("live", "whether a change of an addendum is live (the project has moved)"),
                 Field("practices", "each practice: whether it applies and why, its rules (fixed by the factory, "
                                    "waived by the project) and the project's addendum (practice-set changes it)"),
                 Field("problems", "what is wrong in its files"),
                 Field("addendum_lines", "how many lines an addendum may hold")),
         example=Example.of({"project": SAMPLE.project})),
    Read("lenses", "/projects/{project}/lenses", "each reviewer that applies to the project",
         lambda ctx, p: ops.lenses_view(ctx.settings, _project(ctx, p)), topic=PROJECTS, options=(P,),
         answer=(Field("project", "the project's id"), Field("ref", "the default branch's commit it was read at"),
                 Field("lenses", "each reviewer: its skill, mode, triggers, whether it is on, and where it comes from "
                                 "(the factory, a practice, the project's [[lens]])")),
         example=Example.of({"project": SAMPLE.project})),
    Read("rules", "/rules", "the factory's rules every project follows, each by its number: shown only, they change "
         "by a PR to the factory", lambda ctx, p: ops.rules_view(), topic=PROJECTS, options=(),
         answer=(Field("files", "each rules file and its rules, by number"),
                 Field("changes", "how they change: a PR to the factory")),
         example=Example.of()),
    Read("user-settings", "/user/settings", "your own settings in ~/.config/solo/factory.toml: spend, budgets, the org "
         "and this machine's [machine]", lambda ctx, p: ops.user_settings(), settings=("factory.toml:*",),
         topic=ENGINE, options=(),
         answer=(Field("file", "the file"),
                 Field("settings", "each setting, with what the file says (null: the default holds) and a table's "
                                   "TOML; user-set changes them")),
         example=Example.of()),
    Read("live", "/engine/live", "the live hub's measures (factory_runtime.live Measures)", _live, desk=True,
         topic=TABLE, options=(),
         answer=(Field("viewers", "streams open"), Field("keys", "reads watched, each read again at its period"),
                 Field("changes", "changes heard"), Field("pushes", "changes pushed to a page"),
                 Field("polls", "the asks a page's timer at each viewer's quickest read would have made"),
                 Field("lag_last", "the seconds from the last change to its push (null before any)"),
                 Field("lag_max", "the worst of them (null before any)"),
                 Field("reconnects", "streams that came back"),
                 Field("since", "the time the counts start, seconds since the epoch")),
         example=Example.of()),
    Read("routes", "/", "this table: every read, action and stream, each with its topic, what it takes, what a read "
         "answers and one example", lambda ctx, p: describe(p.get("topic", ""), p.get("entry", "")), topic=TABLE,
         options=(Field("topic", "only this topic's entries: one of " + ", ".join(TOPICS), False),
                  Field("entry", "only the entries of this name (a read and an action may share one)", False)),
         answer=(Field("api", "the API's version"),
                 Field("topics", "each topic asked for: its id and what it covers"),
                 Field("reads", "each read asked for: name, topic, path, says, scope, desk, options, answer (many, "
                                "keys) and example (cli, path, values)"),
                 Field("actions", "each action asked for: name, topic, path, says, scope, preview, fields and example"),
                 Field("streams", "each stream asked for: name, topic, path, says and scope")),
         example=Example.of({"topic": RUNS.id})),
)}


def _fields(fields: tuple[Field, ...]) -> list[dict[str, Any]]:
    return [{"name": f.name, "says": f.says, "required": f.required} for f in fields]


def shown(entry: Read | Action) -> dict[str, Any]:
    """An entry's example as each face makes it: the CLI's line, and the API's path with the values it sends (a
    read's query, an action's body)."""
    values = dict(entry.example.values)
    sent = dict(values)
    path = entry.path
    for key in re.findall(r"\{(\w+)\}", entry.path):
        path = path.replace("{" + key + "}", sent.pop(key))
    if isinstance(entry, Read):
        cli = ["factory", "engine", "get", path, *(f"{k}={v}" for k, v in sent.items())]
    else:
        cli = ["factory", "engine", "do", entry.name, *(f"{k}={v}" for k, v in values.items())]
    return {"cli": shlex.join(cli), "path": "/api/v1" + path, "values": sent}


def describe(topic: str = "", entry: str = "") -> dict[str, Any]:
    """The API as data: what `factory engine get /` and GET /api/v1/ answer. `topic` narrows it to one topic's
    entries, `entry` to the entries of that name; none: every one."""
    if topic and topic not in TOPICS:
        raise Refused(f"no topic {topic}: one of {', '.join(TOPICS)}", 400, "unknown-topic")

    def asked(x: Read | Action | Stream) -> bool:
        return (not topic or x.topic.id == topic) and (not entry or x.name == entry)

    reads = [r for r in READS.values() if asked(r)]
    actions = [a for a in ACTIONS.values() if asked(a)]
    streams = [x for x in STREAMS if asked(x)]
    if entry and not (reads or actions or streams):
        raise Refused(f"no read, action or stream named {entry}" + (f" in {topic}" if topic else "")
                      + " (GET / lists them)", 404, "not-found")
    return {"api": VERSION,
            "topics": [{"id": t.id, "says": t.says} for t in TOPICS.values() if not topic or t.id == topic],
            "reads": [{"name": r.name, "topic": r.topic.id, "method": "GET", "path": "/api/v1" + r.path,
                       "says": r.says, "scope": r.scope, "desk": r.desk, "options": _fields(r.options),
                       "answer": {"many": r.many, "keys": _fields(r.answer)}, "example": shown(r)} for r in reads],
            "actions": [{"name": a.name, "topic": a.topic.id, "method": "POST", "path": "/api/v1" + a.path,
                         "says": a.says, "scope": a.scope, "preview": a.preview is not None,
                         "fields": _fields(a.fields), "example": shown(a)} for a in actions],
            "streams": [{"name": x.name, "topic": x.topic.id, "method": "GET", "path": x.path, "says": x.says,
                         "scope": x.scope} for x in streams]}


# ---- matching a path ------------------------------------------------------------------------------------------------

def _pattern(path: str) -> re.Pattern[str]:
    out = re.escape(path)
    out = out.replace(re.escape("{project}"), r"(?P<project>[A-Za-z0-9._~-]+(?:/[A-Za-z0-9._~-]+)+?)")
    out = re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>[^/]+)", out)
    return re.compile(f"^{out}/?$")


_READ_PATTERNS = [(r, _pattern(r.path)) for r in READS.values()]
_ACTION_PATTERNS = [(a, _pattern(a.path)) for a in ACTIONS.values()]
_PREVIEW_PATTERNS = [(a, _pattern(a.path + "/preview")) for a in ACTIONS.values() if a.preview is not None]


def match(method: str, path: str) -> tuple[Read | Action, dict[str, str], bool] | None:
    """(the read or action, its path's values, whether it is a preview) for a path under /api/v1."""
    table: list[tuple[Any, re.Pattern[str], bool]] = (
        [(r, p, False) for r, p in _READ_PATTERNS] if method == "GET" else
        [(a, p, True) for a, p in _PREVIEW_PATTERNS] + [(a, p, False) for a, p in _ACTION_PATTERNS])
    for entry, pattern, preview in table:
        if m := pattern.match(path):
            values = {k: v for k, v in m.groupdict().items()}
            if "project" in values and not factory_identity.is_id(values["project"]):
                continue
            return entry, values, preview
    return None


def perform(entry: Read | Action, ctx: Ctx, values: dict[str, str], preview: bool = False) -> Any:
    """Do a read, an action or an action's preview: its result as the service returns it (the Desk renders it), or
    Refused with the reader's words when it can't be done. A read is handed only the options it declares."""
    try:
        if isinstance(entry, Action) and preview:
            assert entry.preview is not None
            return entry.preview(ctx, values)
        if isinstance(entry, Read):
            return entry.run(ctx, options(entry, values))
        return entry.run(ctx, values)
    except Refused:
        raise
    except (ops.OpError, registry.RegistryError, ValueError) as e:
        raise Refused(str(e) or type(e).__name__) from e


def run(entry: Read | Action, ctx: Ctx, values: dict[str, str], preview: bool = False) -> Any:
    """`perform`, as JSON-ready data: what the API and the CLI answer."""
    return encode(perform(entry, ctx, values, preview))


def fields_of(sent: dict[str, Any]) -> dict[str, str]:
    """A JSON body as an action's fields: text and numbers as text, true as "on" and false as "" (a box ticked or
    not), null as absent. A list or an object is refused: no field takes one."""
    out: dict[str, str] = {}
    for key, value in sent.items():
        if value is None:
            continue
        if isinstance(value, bool):
            out[key] = "on" if value else ""
        elif isinstance(value, (str, int, float)):
            out[key] = str(value)
        else:
            raise Refused(f"{key}: give text, a number or true/false")
    return out


def allowed(scope: Scope, needs: Scope) -> bool:
    """A token's scope against what a read or action needs: act includes read; machine only its own reports."""
    return scope == needs or (scope == "act" and needs == "read")


def body_json(data: Any) -> str:
    return json.dumps({"api": VERSION, "data": data}, ensure_ascii=False, separators=(",", ":"))


def error_json(e: Refused) -> str:
    return json.dumps({"api": VERSION, "error": {"code": e.code, "message": str(e)}}, ensure_ascii=False)


CLI_GET = "factory engine get PATH [key=value …]"  # every read
CLI_DO = "factory engine do ACTION [key=value …] [--preview]"  # every action
