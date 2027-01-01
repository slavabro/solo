"""The factory's state folder and every entry in it: the one owner of where the folder is, of each entry's name, and
of what removes it.

The folder is `state_dir()`: $FACTORY_ENGINE_STATE, else ~/.local/state/solo, read at each call; no other code reads
the variable or spells the default. Each entry at its top level is declared here once: a versioned store in STORES,
anything else in PLACES, with the code that owns it and what removes it (`ends`). Code names an entry only through
`path` (a store) or `place` (any other entry), which refuse a name not declared here, so a new file or folder in the
state folder is declared, with what removes it, in this one file a reviewer reads (tests/repo/test_stores.py refuses a
join onto the state folder anywhere else, and the tests' own state folder is checked for undeclared names as they
end: `undeclared`).

The versioned stores: the one owner of their names and versions.

A store's format (its tables) is never migrated. A change to it is a new version, and the version is in the file's name
(`<name>.v<N><suffix>`), so code of another version (an older build still finishing the runs pinned to it) keeps its
own file and nothing reads across versions. Every store whose format has a version is listed in STORES, and its code
takes its path from `path` (a test refuses a `.v<N>` name built anywhere else), so a new store is cleaned up like the
others without anyone remembering to. What holds a change to that rule: each SQLite store names the constant of its
owner that holds its tables (`schema`), and tests/repo/test_store_formats.py compares the format `open_db` makes from it with
what its version recorded (tests/repo/store_formats.json), so a table, a column or a rule added without a new version fails
CI; and each pins its record's fingerprint (`recorded`), so the record of a version is never edited to fit.

`factory engine upgrade` deletes a store's older files (sfactory/engine.py, `prune_stores`; `prune` here): every
version older than the current build's that no installed build uses, and `<name><suffix>`, the name a store had before
its name carried a version, a database with its SQLite companions (-wal, -shm, -journal). A newer version is never
deleted (a rollback to older code leaves a newer schema's file alone), nor a file an environment variable names for a
store (`env`). A store with `children` (the run log's `outputs/<run>` folders) loses, with an older file, each child
no remaining file of the store still names. Nothing is backed up and nothing is moved across: in development, a
session's CLI that isn't upgraded loses its old file at the next upgrade and starts a new one.

Standard library only and imports nothing of the factory: every module can import it, and an upgrade loads an
installed build's own copy of this file by its path to learn which files that build uses.
An index that only speeds a read is not format: a store declares its indexes apart from its tables, and `open_db`
makes them in place (`CREATE INDEX IF NOT EXISTS`), so a store gains one with no new version, an older file keeps its
rows, and an older build neither sees nor needs it. An index that is a rule (UNIQUE) is format.
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import sqlite3
import tempfile
from collections.abc import Iterable, Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SIDECARS = ("-wal", "-shm", "-journal")  # SQLite's files beside a database
STATE_VAR = "FACTORY_ENGINE_STATE"  # names another state folder (tests, a second engine); services get it by name


def state_dir() -> Path:
    """The factory's state folder: $FACTORY_ENGINE_STATE, else ~/.local/state/solo. Read at each call, so a test or
    a command that points it elsewhere is followed."""
    return Path(os.environ.get(STATE_VAR, "~/.local/state/solo")).expanduser()


@dataclass(frozen=True)
class Store:
    name: str
    version: int
    suffix: str = ""  # ".db": a SQLite database; "": a folder
    owner: str = ""  # the code that reads and writes it
    env: str = ""  # an environment variable that names another file for it (tests, a second log)
    children: str = ""  # a place (PLACES) with one entry per row of `ids` (the run log's outputs/<run>)
    ids: str = ""  # the SQL that lists the ids its children are named by
    # a SQLite store's: the string constants in `owner` that hold its tables, its format (`open_db`'s `schema`), and its
    # access aids (`open_db`'s `indexes`); tests/repo/test_store_formats.py holds the format to the version's record
    schema: str = ""
    indexes: str = ""
    # the fingerprint of the format this version recorded (tests/repo/store_formats.json): a version's record never changes,
    # as no installed file of it does, so a record edited to fit a changed format fails the guard unless this changes
    # too, here, beside the version it would have to change instead
    recorded: str = ""

    @property
    def file(self) -> str:
        return f"{self.name}.v{self.version}{self.suffix}"


STORES = (
    # a change to runlog.SCHEMA is a new version
    Store("runs", 5, ".db", "sfactory/runlog.py", "FACTORY_RUNS_DB", "outputs", "SELECT id FROM runs",
          schema="SCHEMA", indexes="INDEXES", recorded="7cb00a92d80b530d"),
    # the last run number each flow took in each second on this machine, which every run log's version numbers on
    # from: its form never changes (a new version would number from 0 again)
    Store("run-ids", 1, ".db", "sfactory/runlog.py", schema="NUMBERS", recorded="4af09ab6e1859159"),
    # retired: a flow's reads at its trigger are Temporal's (engine/attributes.py READ). No code makes version 2, so an
    # upgrade deletes version 1 as any older version
    Store("trigger-reads", 2, ".db"),
    Store("api", 1, ".db", "engine/tokens.py", schema="SCHEMA", recorded="b5af380d4241557f"),
    # what was seen, by project: one JSON file each; 2: the newest succeeded rollout too
    Store("production-events", 2, "", "engine/watch.py"),
    Store("agent-proof", 1, ".json", "sfactory/agentprobe.py"),  # what the agent probe last proved, by project
    # the landing lane's order and outcomes
    Store("lane", 1, ".db", "sfactory/merge/queue.py", "FACTORY_LANE_DB", schema="SCHEMA", indexes="INDEXES",
          recorded="b42b4670fc7c80a8"),
    # the crossings a person ended the stop for
    Store("line", 1, ".db", "sfactory/limits.py", schema="SCHEMA", recorded="f36b93026f8fbee9"),
    Store("support", 1, ".db", "runtime/factory_runtime/support/bindings/sqlite/store.py", "FACTORY_SUPPORT_DB",
          schema="SCHEMA", indexes="INDEXES", recorded="1b8b2c6558dd4417"),
)
BY_NAME = {s.name: s for s in STORES}


@dataclass(frozen=True)
class Place:
    """An entry of the state folder that is no versioned store: a folder, a log or a file whose form has no version."""
    name: str
    owner: str  # the code that makes it: it names it with `place`
    ends: str  # what removes it, or that nothing does


PLACES = (
    # a run's
    Place("outputs", "sfactory/outputs.py", "with its run: an upgrade deletes a run's folder once no run log file left "
          "names the run (STORES, the run log's `children`); kept while one does"),
    Place("sessions", "sfactory/agentsession.py", "the engine's close of a run removes its folder "
          "(agentsession.forget); a failed run's is kept so it can be resumed, and nothing removes it later"),
    Place("locks", "sfactory/flow.py", "each lock goes as its holder ends (locks.held); one a crash left, the engine's "
          "upkeep pass sweeps (locks.sweep)"),
    Place("worktrees", "sfactory/runner.py", "the end of a run removes its worktree (runner.cleanup, from the engine's "
          "remove_worktree) unless it holds work on no remote; nothing removes one kept so"),
    Place("logs", "sfactory/runner.py", "grows: each run's log and report are kept after it; nothing removes them"),
    # the engine's and the machine's
    Place("deploys", "sfactory/enginedeploy.py", "grows: one log and one record per engine deploy; nothing removes "
          "them"),
    Place("ci", "sfactory/ci/control.py", "each project's memory is rewritten by every tick; its moves log grows: "
          "nothing trims it"),
    Place("ci-runs.db", "sfactory/ci/store.py", "kept: the copy of each project's CI, refilled from its CI system; a "
          "run older than the record's window goes at its feed's next full read (FACTORY_CI_DB names another file)"),
    Place("tasks.db", "sfactory/tasks/store.py", "kept: the projection of each project's tasks, refilled from its "
          "tracker (FACTORY_TASKS_DB names another file)"),
    Place("desk.log", "sfactory/engine.py", "grows: the service manager appends the Desk's output; nothing trims it"),
    Place("agent.log", "sfactory/engine.py", "grows: the service manager appends the agent's output; nothing trims it"),
    Place("actions.jsonl", "engine/ops.py", "grows: every change is appended; nothing trims it"),
    Place("drafts", "engine/ops.py", "a flow's draft goes once it is published, discarded or its last change undone"),
    Place("sleeps.jsonl", "engine/sleeps.py", "kept: a sleep that ended before the run-log retention is dropped as the "
          "next one is written"),
    Place("registry.db", "engine/registry.py", "kept: the fleet's machines, one row each, which goes as its machine "
          "is removed"),
    Place("events", "engine/activities/flows.py", "kept: what was seen, one file per project, rewritten by each read; "
          "news owed (events/owed) goes once sent, or dropped once its repo is no longer served or it can't be read"),
    Place("live.sock", "sfactory/stores.py", "the Desk's change-notice socket (`notice_path`): made when the Desk "
          "starts, removed as it stops; one a crash left, the next Desk's start replaces"),
    Place("at-once", "sfactory/atonce.py", "one lock file per slot of a count shared by every process on the machine "
          "(`atonce.held`): each is held while its holder runs and freed as it ends; the files stay, one per slot, and "
          "nothing removes them"),
    Place("uploads", "sfactory/outputs.py", "a start's staged images go as `flow_start` moves them into its run's folder "
          "(attachments.promote), or as the start is refused (attachments.discard); the engine's upkeep pass removes "
          "the folder of a start Temporal does not know (upkeep.sweep_uploads)"),
)
PLACE = {p.name: p for p in PLACES}


def place(state: Path, name: str) -> Path:
    """The entry `name` of the state folder `state`, as PLACES declares it; a name not declared there is refused."""
    if name not in PLACE:
        raise KeyError(f"{name}: no such entry of the state folder; declare it in sfactory/stores.py (PLACES), with "
                       "what removes it")
    return state / name


def path(state: Path, name: str) -> Path:
    """The file (or folder) of the store `name`: the one its environment variable names, else its current version's
    in the state folder `state`."""
    store = BY_NAME[name]
    named = os.environ.get(store.env) if store.env else None
    return Path(named).expanduser() if named else state / store.file


_INDEXED: set[tuple[str, int, str]] = set()  # (file, its inode, its indexes) this process made sure of


def busy() -> float:
    """How long a store waits on another's write lock: the one liveness bound (runner.liveness_bound), as no writer
    holds it longer while alive. Read at each open."""
    from . import runner

    return runner.liveness_bound()


NOTICE_SEPARATOR = "\t"


def notice_path() -> Path:
    """The Desk's change-notice socket in the state folder: a writer on this machine tells the Desk through it."""
    return place(state_dir(), "live.sock")


def announce(kind: str = "", subject: str = "") -> None:
    """Tell a Desk on this machine that `kind` (every local kind when empty) changed for `subject`, so the pages that
    show it are pushed its new version (docs/designs/modules.md, the live module). Never waits and never fails: no Desk
    listening, a full queue or a refused path are all nothing (a later notice heals a lost one). A notice carries a
    kind and a subject, never data a person reads."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.setblocking(False)
            s.sendto(f"{kind}{NOTICE_SEPARATOR}{subject}".encode(), str(notice_path()))
    except OSError:
        pass


def parse_notice(data: bytes) -> tuple[str, str]:
    """A notice as `announce` sent it: (kind, subject), each "" when it names none."""
    kind, _, subject = data.decode(errors="replace").partition(NOTICE_SEPARATOR)
    return kind.strip(), subject.strip()


class NoticingConnection(sqlite3.Connection):
    """A store's connection that tells the Desk when rows it changed are committed (`announce`, every local kind),
    however the commit came: `commit()`, a `with` block, a statement outside a transaction, an explicit `COMMIT` after
    `BEGIN IMMEDIATE`, or the close that follows. A commit that changed nothing says nothing. A notice only brings a
    page's next read forward (the hub reads every viewed key again at its period), so one lost costs only time."""

    _told = 0

    def _changed(self) -> None:
        if not self.in_transaction and self.total_changes != self._told:
            self._told = self.total_changes
            announce()

    def commit(self) -> None:
        super().commit()
        self._changed()

    def execute(self, *args: Any, **kwargs: Any) -> sqlite3.Cursor:
        out = super().execute(*args, **kwargs)
        self._changed()  # an explicit COMMIT, or a write outside a transaction, ends with rows committed
        return out

    def close(self) -> None:
        self._changed()
        super().close()

    def __exit__(self, *exc: object) -> bool:  # type: ignore[override]
        out = super().__exit__(*exc)  # type: ignore[arg-type]
        if exc[0] is None:
            self._changed()
        return bool(out)


def open_db(path: Path, schema: str, indexes: str = "", record: bool = True) -> sqlite3.Connection:
    """A connection to the SQLite store at `path`. A new file is made whole before anyone can open it: built under a
    name of its own (WAL journal, then `schema`), then linked into place, which fails when another process got there
    first, and theirs is kept. So no connection ever switches a file's journal mode while another holds it, the one
    change SQLite refuses at once (database is locked) whatever the wait, and a file in place never changes form. A
    busy lock is waited on for the liveness bound (`busy`): a writer that holds it longer is taken as gone.
    `schema` is the store's format, its tables (and any index that is a rule, a UNIQUE one): a change to it is a new
    version. `indexes` are access aids (`CREATE INDEX IF NOT EXISTS`): made in place the first time this process opens
    the file, with no new version, so an older file gains them and keeps every row, and an older build neither sees nor
    needs them. `record`: the store is part of the factory's record, so a commit that changed rows tells the Desk
    (`NoticingConnection`); a cache derived from elsewhere (the usage scans of the transcripts) passes False and stays
    quiet, since no page reads it as the record and its refresh changes nothing a page shows."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, made = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".new")
        os.close(fd)
        try:
            with closing(sqlite3.connect(made)) as con:
                con.execute("PRAGMA journal_mode=WAL")
                con.executescript(schema + indexes)
            try:
                os.link(made, path)
            except FileExistsError:
                pass  # another process made it first: one file, whole either way
        finally:
            for name in (made, *(made + s for s in SIDECARS)):
                Path(name).unlink(missing_ok=True)
    con = sqlite3.connect(path, timeout=busy(), factory=NoticingConnection if record else sqlite3.Connection)
    if indexes and (key := (str(path), os.stat(path).st_ino, indexes)) not in _INDEXED:
        con.executescript(indexes)
        _INDEXED.add(key)
    return con


def named(envs: Iterable[Mapping[str, str]]) -> dict[str, set[Path]]:
    """Each store's files that its environment variable names in any of `envs` (resolved): never deleted."""
    out: dict[str, set[Path]] = {}
    for env in envs:
        for s in STORES:
            if s.env and env.get(s.env):
                out.setdefault(s.name, set()).add(Path(env[s.env]).expanduser().resolve())
    return out


def _family(store: Store) -> re.Pattern[str]:
    """Every file of one store, whatever its version: `<name>[.v<N>]<suffix>[<sidecar>]`; `file` is the store's file,
    `v` its version (none: the name before names carried one)."""
    tail = "(?:" + "|".join(map(re.escape, SIDECARS)) + ")?" if store.suffix == ".db" else ""
    return re.compile(rf"(?P<file>{re.escape(store.name)}(?:\.v(?P<v>\d+))?{re.escape(store.suffix)}){tail}")


def entry_name(name: str) -> str:
    """The declared name of `name`, an entry at the top of the state folder: the place's (a database's SQLite
    companions folded in), the store's for any file of it whatever its version (`_family`), or "" when nothing here
    declares it."""
    bare = next((name.removesuffix(c) for c in SIDECARS if name.endswith(c)), name)
    if bare in PLACE:
        return bare
    return next((s.name for s in STORES if _family(s).fullmatch(name)), "")


def undeclared(state: Path) -> list[str]:
    """The names at the top of the state folder `state` that nothing here declares, sorted (`entry_name`)."""
    if not state.is_dir():
        return []
    return [entry.name for entry in sorted(state.iterdir()) if not entry_name(entry.name)]


def _ids(db: Path, sql: str) -> set[str] | None:
    try:
        with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=busy())) as con:
            return {str(row[0]) for row in con.execute(sql)}
    except sqlite3.Error:
        return None


def prune(state: Path, keep: set[str], protect: Mapping[str, set[Path]]) -> list[Path]:
    """What an upgrade deletes in `state`, sorted: each store's files older than its version here, except the files
    in `keep` (`Store.file` of what an installed build uses) and the paths in `protect` (`named`); and, for a store
    with children, the children no remaining file of it names, its protected files included (all kept when one can't
    be read). Deletes nothing."""
    if not state.is_dir():
        return []
    entries = sorted(state.iterdir())
    guarded = set().union(*protect.values()) if protect else set()
    gone: list[Path] = []
    for store in STORES:
        family = _family(store)
        older, remaining, dropped = [], set(), False
        for entry in entries:
            m = family.fullmatch(entry.name)
            if not m:
                continue
            base = m.group("file")
            if (int(m.group("v") or 0) < store.version and base not in keep
                    and (state / base).resolve() not in guarded):
                older.append(entry)
                dropped |= entry.name == base  # the store's file itself, not only a companion left behind
            elif entry.name == base:
                remaining.add(state / base)
        gone += older
        children = state / store.children if store.children else None
        if not dropped or children is None or not children.is_dir():
            continue
        remaining |= {p for p in protect.get(store.name, set()) if p.parent == state.resolve() and p.is_file()}
        listed = sorted(children.iterdir())  # before the ids: a run's row is written before its folder
        known: set[str] = set()
        for db in remaining:
            ids = _ids(db, store.ids)
            if ids is None:
                known = {c.name for c in listed}  # can't tell: every child stays
                break
            known |= ids
        gone += [c for c in listed if c.name not in known]
    return sorted(gone)


def delete(paths: list[Path]) -> None:
    for p in paths:
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)
        else:
            p.unlink(missing_ok=True)
