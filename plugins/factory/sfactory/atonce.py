"""How many things run at once: the one owner of every concurrency limit (engineering rules §6).

Wherever several things run at once, how many is a setting, never a number in the code: the person may raise or lower
it, and its default is derived from what the machine is (its cores), from what is planned (all of it), or from a cited
outside limit. The machine's settings are engine.toml's (sfactory/engine.py SETTINGS):

```toml
max_parallel = 10         # run places: task runs working at once on this machine; default: its cores. Each holds a
                          # worktree, an agent session and the project's environment (a venv, its tools)

[at_once]                 # every key may be left out: its default is derived
local = 10                # work on this machine's cores at once: git and other subprocesses, transcript parsing
tests = 1                 # the projects' test tiers running at once; default one: a test tool takes every core itself
remote = 100              # calls to a forge or a package registry at once (GitHub allows no more than 100)
temporal = 50             # calls to the engine's Temporal server at once; default: every one that is planned
streams = 20              # PR-listener streams held at once; the rest are heard by the event reader's poll
activities = 100          # the engine worker's activities at once (Temporal's own default slots)
workflow_tasks = 100      # its workflow tasks at once
local_activities = 100    # its local activities at once
```

A pool of threads or processes, a slot count and a fan-out are made here (`run`, `slots`, `held` across processes) or, for async code and
workflows, by factory_runtime/fanout.py `gather`: tests/repo/test_at_once_guard.py holds every other place to that."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import AbstractContextManager, ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, field, fields
from typing import Any, TypeVar

T = TypeVar("T")
R = TypeVar("R")

# GitHub's secondary rate limits: "No more than 100 concurrent requests are allowed", shared by the REST and GraphQL APIs
# source: GitHub REST API docs, "Rate limits for the REST API", About secondary rate limits
FORGE_CONCURRENT = 100
# source: temporalio WorkerTuner.create_fixed: "Any unspecified slot numbers will default to 100"
TEMPORAL_SLOTS = 100


def cores() -> int:
    """This machine's cores, as the OS counts them (at least one)."""
    return os.cpu_count() or 1


@dataclass(frozen=True)
class AtOnce:
    """engine.toml `[at_once]`: how many of each kind of work run at once on this machine. None: every one planned."""
    local: int = field(default_factory=cores)  # subprocesses and parsing on this machine
    tests: int = 1  # the project's test tiers running at once on this machine: one, because a test tool spreads one
                    # run over every core itself (Pants' and pytest-xdist's default), so a second only shares them
    remote: int = FORGE_CONCURRENT  # calls to a forge or a package registry
    temporal: int | None = None  # calls to the engine's Temporal server
    streams: int | None = None  # PR-listener streams (engine/prlisten.py); the rest are left to the poll
    activities: int = TEMPORAL_SLOTS  # the engine worker's Temporal slots, each kind
    workflow_tasks: int = TEMPORAL_SLOTS
    local_activities: int = TEMPORAL_SLOTS


@dataclass(frozen=True)
class Count:
    """One count, as the Desk, the API and the CLI show it: its key in engine.toml, what it bounds, and what its
    default is derived from."""
    key: str  # `max_parallel`, else a key of [at_once]
    label: str
    means: str
    derived: str  # what the default is, in words


COUNTS = (
    Count("max_parallel", "Run places", "task runs working at once on this machine, over every project; each holds a "
          "worktree, an agent session and the project's environment (a venv, its tools)", "this machine's cores"),
    Count("local", "Work on this machine", "git and other subprocesses, and transcript parsing, at once",
          "this machine's cores"),
    Count("tests", "Test runs", "the projects' test tiers running at once on this machine, over every run and "
          "project; the test tool spreads each over every core itself", "one: each run takes every core"),
    Count("remote", "Calls to a forge", "calls to GitHub or a package registry at once",
          "GitHub's limit on concurrent requests"),
    Count("temporal", "Calls to Temporal", "calls to the engine's Temporal server at once", "every one that is planned"),
    Count("streams", "Pull-request streams", "pull requests heard as they change at once; the rest are read by the poll",
          "one for each pull request a run waits on"),
    Count("activities", "Worker activities", "activities the engine's worker runs at once (agent sessions among them)",
          "Temporal's own default"),
    Count("workflow_tasks", "Worker workflow tasks", "workflow tasks the engine's worker runs at once",
          "Temporal's own default"),
    Count("local_activities", "Worker local activities", "local activities the engine's worker runs at once",
          "Temporal's own default"),
)


@dataclass(frozen=True)
class Shown:
    """A count as it stands: in effect, whether the person set it, and its derived default (the `at-once` read;
    each field says itself)."""
    count: Count = field(metadata={"says": "the kind of work: its key, label and what it means"})
    value: int | None = field(metadata={"says": "the count in effect (null: every one that is planned)"})
    chosen: bool = field(metadata={"says": "whether the person set it in engine.toml"})
    default: int | None = field(metadata={"says": "the default it is derived from"})


def shown(raw: dict[str, Any]) -> list[Shown]:
    """Every count from engine.toml's whole table `raw`: what is in effect and what it would be left to itself."""
    table = raw.get("at_once") or {}
    given, derived = parse(table, "engine.toml"), AtOnce()
    out = [Shown(COUNTS[0], places(raw), "max_parallel" in raw, cores())]
    for c in COUNTS[1:]:
        out.append(Shown(c, getattr(given, c.key), c.key in table, getattr(derived, c.key)))
    return out


def changed(raw: dict[str, Any], changes: dict[str, str]) -> dict[str, Any]:
    """engine.toml's whole table with `changes` made (key → a whole number, or "" for its derived default); ValueError
    says what is wrong. What is written is what every reader reads."""
    known = {c.key for c in COUNTS}
    if not changes or set(changes) - known:
        raise ValueError(f"give one or more of {', '.join(sorted(known))}: a whole number of at least 1, or nothing "
                         "for its default")
    out = {**raw, "at_once": dict(raw.get("at_once") or {})}
    for key, text in changes.items():
        where = out if key == "max_parallel" else out["at_once"]
        if not text.strip():
            where.pop(key, None)
        elif not text.strip().isdigit() or int(text) < 1:
            raise ValueError(f"{key} is a whole number of at least 1, or nothing for its default")
        else:
            where[key] = int(text)
    if not out["at_once"]:
        out.pop("at_once")
    parse(out.get("at_once"), "engine.toml")
    return out


def parse(raw: object, where: str) -> AtOnce:
    """`[at_once]` as written; ValueError names what is wrong. Each count is a whole number of at least 1."""
    if raw is None:
        return AtOnce()
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: [at_once] is a table")
    known = {f.name for f in fields(AtOnce)}
    if unknown := sorted(set(raw) - known):
        raise ValueError(f"{where}: [at_once] has no {', '.join(unknown)} (it has {', '.join(sorted(known))})")
    for key, value in raw.items():
        if type(value) is not int or value < 1:
            raise ValueError(f"{where}: at_once.{key} is a whole number of at least 1")
    return AtOnce(**raw)


def places(raw: dict[str, Any]) -> int:
    """engine.toml `max_parallel` (its whole table given): the run places on this machine, by default its cores."""
    return int(raw.get("max_parallel") or cores())


def machine() -> AtOnce:
    """This machine's `[at_once]`, read from engine.toml (the defaults when there is none)."""
    from . import engine

    return parse(engine.settings().get("at_once"), str(engine.SETTINGS))


def run(fn: Callable[[T], R], items: Iterable[T], n: int | None, processes: bool = False) -> list[R]:
    """`fn` over each item, at most `n` at once (None: every one), in their order. `processes`: each in a process of
    its own (work that holds the interpreter, such as parsing), else a thread (work that waits)."""
    items = list(items)
    width = min(n or len(items), len(items))
    if width <= 1:
        return [fn(i) for i in items]
    with (ProcessPoolExecutor if processes else ThreadPoolExecutor)(max_workers=width) as pool:
        return list(pool.map(fn, items))


def slots(n: int | None) -> AbstractContextManager[Any]:
    """A slot count shared by the threads that hold it: `with` one waits for a free slot (None: never waits)."""
    return nullcontext() if n is None else threading.Semaphore(n)


@dataclass(frozen=True)
class Took:
    """How a slot of `held` was taken: at once, or after a wait, and behind whom."""
    waited: float = 0.0  # seconds waited for a slot: 0 when one was free
    behind: tuple[str, ...] = ()  # who held each slot when the wait began (each holder's `who`); () when none was waited for


@contextmanager
def held(name: str, n: int, who: str = "",
         waiting: Callable[[tuple[str, ...]], None] | None = None) -> Iterator[Took]:
    """One of `n` slots named `name`, shared by every process on this machine: a lock file each, in the factory's state
    folder, holding its holder's `who` (a run, else a process) so a waiter can say whom it waits behind. `with` it takes
    a free slot, else says it waits (`waiting`, given who holds each slot) and waits on every slot at once, taking the
    first that frees. The slot comes back when the block or its process ends, a crash too (an flock goes with its
    process). It yields how the slot was taken (`Took`)."""
    from . import locks, stores

    folder = stores.place(stores.state_dir(), "at-once")
    paths = [folder / f"{name}.{i}.lock" for i in range(max(n, 1))]
    with ExitStack() as stack:
        took = Took()
        for path in paths:
            try:
                fd = stack.enter_context(locks.held(path, blocking=False))
                break
            except BlockingIOError:
                continue
        else:
            behind = tuple(_holder(path) for path in paths)
            if waiting is not None:
                waiting(behind)
            began = time.monotonic()
            fd = stack.enter_context(_first_free(paths))
            took = Took(time.monotonic() - began, behind)
        os.ftruncate(fd, 0)
        os.pwrite(fd, (who or f"process {os.getpid()}").encode(), 0)
        yield took


def _holder(path: "os.PathLike[str]") -> str:
    """Who holds a slot, as its lock file says ("" when it says nothing)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


@contextmanager
def _first_free(paths: list[Any]) -> Iterator[int]:
    """Waits on every slot at once, a thread on each, and holds the first that frees: a thread that gets its slot after
    that lets it go at once, so a free slot is never kept from another waiter. The OS hands a slot over as its holder
    ends; nothing polls."""
    from . import locks

    lock = threading.Lock()
    got: list[tuple[int, threading.Thread]] = []
    won, done = threading.Event(), threading.Event()

    def wait(path: Any) -> None:
        with locks.held(path) as fd:
            with lock:
                mine = not got
                if mine:
                    got.append((fd, threading.current_thread()))
                    won.set()
            if mine:
                done.wait()

    threads = [threading.Thread(target=wait, args=(path,), daemon=True) for path in paths]
    for thread in threads:
        thread.start()
    won.wait()
    fd, winner = got[0]
    try:
        yield fd
    finally:
        done.set()
        winner.join()  # the slot is free again when the block ends
