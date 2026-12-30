"""The factory's copy of each project's CI (docs/factory-ci.md, "The record of runs"): its runs, each run's jobs and a
re-run's earlier attempts, what its CI system last said of where runs go (`now`), and how current the copy is (its
feed). The only code with SQL for CI; it owns the schema.

A projection, not a record: the CI system is the record, and everything here is rebuilt by reading it again. So the
schema has no migrations: a database from another schema version is emptied and the next read fills it. SQLite in WAL
mode: the feed writes while every face reads. `$FACTORY_CI_DB` names the file; by default `ci-runs.db` in the
factory's state folder.

Who writes it: every read of the CI system itself keeps what it read (ci/control.py `keep`: the feed's read and CI
control's tick), and a finished run's jobs and attempts are held as they are first asked (`held_jobs`,
`held_attempts`). Who reads it: every face, through the port (ci/held.py). A write that changes nothing a face shows
tells no one: only a changed row is written through the connection that tells the Desk, and the stamps of a read go
through a quiet one.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import identity, stores
from .model import Attempt, Health, Job, Pipeline, Runner, State

SCHEMA_VERSION = 1  # source: the version of SCHEMA below, kept in the file (PRAGMA user_version)
TABLES = ("runs", "jobs", "attempts", "now", "feeds")
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  project TEXT NOT NULL, id TEXT NOT NULL, created REAL, finished INTEGER NOT NULL, data TEXT NOT NULL,
  PRIMARY KEY(project, id));
CREATE INDEX IF NOT EXISTS runs_by_time ON runs(project, created);
CREATE TABLE IF NOT EXISTS jobs(
  project TEXT NOT NULL, run TEXT NOT NULL, attempt INTEGER NOT NULL, at REAL, data TEXT NOT NULL,
  PRIMARY KEY(project, run, attempt));
CREATE TABLE IF NOT EXISTS attempts(
  project TEXT NOT NULL, run TEXT NOT NULL, attempt INTEGER NOT NULL, at REAL, data TEXT NOT NULL,
  PRIMARY KEY(project, run, attempt));
CREATE TABLE IF NOT EXISTS now(
  project TEXT NOT NULL, part TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(project, part));
CREATE TABLE IF NOT EXISTS feeds(
  project TEXT PRIMARY KEY, source TEXT NOT NULL DEFAULT '', read_at REAL NOT NULL DEFAULT 0,
  full_at REAL NOT NULL DEFAULT 0, pictured_at REAL NOT NULL DEFAULT 0, every REAL NOT NULL DEFAULT 0,
  error TEXT NOT NULL DEFAULT '', error_at REAL NOT NULL DEFAULT 0);
"""

# the parts of `now`: what the CI system last said, each written whole by the read that asks it
ROUTING = "routing"  # the live routing state, the runners and each target's health (control.read)
TIP = "tip"  # the default branch's newest commit and its tests (control.tip_of)
CONFIGURED = "configured"  # whether the CI system runs anything for the repo (Provider.configured)


def fed(project: str) -> bool:
    """Whether a feed keeps a copy of the project's CI: every project but a local checkout, which has no forge and so
    no CI system a feed could read. The one rule the feed's subjects and the faces' reader share."""
    return not identity.is_local(project)


def db_path() -> Path:
    if override := os.environ.get("FACTORY_CI_DB"):
        return Path(override).expanduser()
    return stores.place(stores.state_dir(), "ci-runs.db")


@dataclass(frozen=True)
class Feed:
    """How current a project's copy is."""
    project: str
    source: str = ""  # the CI system's name
    read_at: float = 0.0  # the feed's last read that succeeded
    full_at: float = 0.0  # its last full read
    pictured_at: float = 0.0  # when the CI system was last asked what goes on now, by the feed or CI control's tick
    every: float = 0.0  # the feed's own promise: it reads everything again at least this often (seconds)
    error: str = ""  # why its last read failed ("" when it didn't)
    error_at: float = 0.0

    def kept(self, now: float) -> bool:
        """Whether a feed keeps the copy current: it has read, and its last read is younger than the longest it lets
        any of the copy stand before reading everything again (`every`, its own interval). Past that no feed runs
        here (the engine is stopped, or this machine has none), and a face asks the CI system itself."""
        return bool(self.read_at) and now - self.read_at < self.every


@dataclass(frozen=True)
class Routing:
    """What the CI system last said of where runs go: the port's `live`, `runners` and each target's `health`."""
    live: dict[str, str]
    runners: tuple[Runner, ...]
    health: dict[str, Health]


def _run_data(p: Pipeline) -> str:
    return json.dumps([p.id, p.workflow, p.state.value, p.branch, p.commit, p.event, p.title, p.created, p.updated,
                       p.url, p.attempt])


def _run_of(data: str) -> Pipeline:
    id_, workflow, state, branch, commit, event, title, created, updated, url, attempt = json.loads(data)
    return Pipeline(id_, workflow, State(state), branch, commit, event, title, created, updated, url, attempt)


def _jobs_data(jobs: Iterable[Job]) -> str:
    return json.dumps([[j.id, j.name, j.state.value, j.created, j.started, j.finished, list(j.labels), j.runner, j.url,
                        j.refused] for j in jobs])


def _jobs_of(data: str) -> tuple[Job, ...]:
    return tuple(Job(i, n, State(st), c, s, f, tuple(labels), runner, url, refused)
                 for i, n, st, c, s, f, labels, runner, url, refused in json.loads(data))


def _attempts_data(attempts: Iterable[Attempt]) -> str:
    """What is held of an attempt: the tests its log names, never the log itself, so the copy stays small."""
    return json.dumps([[a.number, a.conclusion, list(a.failed), a.minutes, [list(t) for t in a.tests]]
                       for a in attempts])


def _attempts_of(data: str) -> tuple[Attempt, ...]:
    return tuple(Attempt(int(n), str(c), tuple(failed), float(m), tests=tuple((j, t) for j, t in tests))
                 for n, c, failed, m, tests in json.loads(data))


class CiStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or db_path()

    @contextmanager
    def _db(self, tells: bool = False) -> Iterator[sqlite3.Connection]:
        """A connection; with `tells`, one whose commit of changed rows tells the Desk (stores.NoticingConnection)."""
        con = stores.open_db(self.path, f"{SCHEMA}\nPRAGMA user_version={SCHEMA_VERSION};", record=tells)
        try:
            if con.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                with con:  # another schema: a projection is rebuilt, never migrated
                    for table in TABLES:
                        con.execute(f"DROP TABLE IF EXISTS {table}")
                    con.executescript(SCHEMA)
                    con.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            yield con
        finally:
            con.close()

    # ---- writes ---------------------------------------------------------------------------------------------------

    def keep_runs(self, project: str, runs: Iterable[Pipeline], whole_since: float | None = None) -> int:
        """Write the runs a read listed, each with its jobs when the read has them (`Pipeline.jobs`), in one
        transaction; how many runs are new or changed. `whole_since`: the read listed every run started at or after it
        (a full read), so a held run of that window the CI system no longer lists is dropped, and so is everything
        older than it (`prune`)."""
        changed = 0
        with self._db(tells=True) as con, con:
            before = dict(con.execute("SELECT id, data FROM runs WHERE project=?", (project,)))
            seen = set()
            for p in runs:
                seen.add(p.id)
                data = _run_data(p)
                if before.get(p.id) != data:
                    con.execute("INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?)",
                                (project, p.id, p.created, int(p.state.finished), data))
                    changed += 1
                if p.jobs is not None:
                    self._hold(con, "jobs", project, p, _jobs_data(p.jobs))
            if whole_since is not None:
                gone = [(project, id_) for id_, data in before.items()
                        if id_ not in seen and ((at := _run_of(data).created) is None or at >= whole_since)]
                con.executemany("DELETE FROM runs WHERE project=? AND id=?", gone)
                self._prune(con, project, whole_since)
        return changed

    @staticmethod
    def _hold(con: sqlite3.Connection, table: str, project: str, run: Pipeline, data: str) -> None:
        held = con.execute(f"SELECT data FROM {table} WHERE project=? AND run=? AND attempt=?",
                           (project, run.id, run.attempt)).fetchone()
        if held is None or held[0] != data:
            con.execute(f"INSERT OR REPLACE INTO {table} VALUES(?,?,?,?,?)",
                        (project, run.id, run.attempt, run.created, data))

    @staticmethod
    def _prune(con: sqlite3.Connection, project: str, since: float) -> None:
        con.execute("DELETE FROM runs WHERE project=? AND created<?", (project, since))
        for table in ("jobs", "attempts"):
            con.execute(f"DELETE FROM {table} WHERE project=? AND at<?", (project, since))

    def hold_jobs(self, project: str, run: Pipeline, jobs: Iterable[Job], since: float | None = None) -> None:
        """Hold a run's jobs, keyed by the run and its attempt (a re-run keeps its run's id, and its jobs are its last
        attempt's); with `since`, what is older than it (the record's window) is dropped in the same write."""
        with self._db(tells=True) as con, con:
            self._hold(con, "jobs", project, run, _jobs_data(jobs))
            if since is not None:
                self._prune(con, project, since)

    def hold_attempts(self, project: str, run: Pipeline, attempts: Iterable[Attempt],
                      since: float | None = None) -> None:
        """Hold a re-run's earlier attempts, as `hold_jobs` holds its jobs."""
        with self._db(tells=True) as con, con:
            self._hold(con, "attempts", project, run, _attempts_data(attempts))
            if since is not None:
                self._prune(con, project, since)

    def keep_now(self, project: str, part: str, value: Any) -> None:
        """Write one part of what the CI system said last (ROUTING, TIP, CONFIGURED), whole."""
        data = json.dumps(value, sort_keys=True)
        with self._db(tells=True) as con, con:
            held = con.execute("SELECT data FROM now WHERE project=? AND part=?", (project, part)).fetchone()
            if held is None or held[0] != data:
                con.execute("INSERT OR REPLACE INTO now VALUES(?,?,?)", (project, part, data))

    def keep_routing(self, project: str, routing: Routing) -> None:
        self.keep_now(project, ROUTING, {
            "live": routing.live, "runners": [[r.name, r.online, r.busy, list(r.labels)] for r in routing.runners],
            "health": {name: [h.ok, h.why, h.online, h.busy, h.refused] for name, h in routing.health.items()}})

    def _stamp(self, project: str, **values: Any) -> None:
        """A read's stamps, through the quiet connection: no face shows them as the CI's state."""
        with self._db() as con, con:
            con.execute("INSERT OR IGNORE INTO feeds(project) VALUES(?)", (project,))
            con.execute(f"UPDATE feeds SET {', '.join(f'{k}=?' for k in values)} WHERE project=?",
                        (*values.values(), project))

    def pictured(self, project: str, at: float) -> None:
        """The CI system was asked what goes on now, at `at`, and the answer is kept."""
        self._stamp(project, pictured_at=at)

    def read_done(self, project: str, source: str, at: float, every: float, full: bool) -> None:
        """The feed's read succeeded at `at`; `every`: how often it reads everything again."""
        self._stamp(project, source=source, read_at=at, every=every, error="", error_at=0.0,
                    **({"full_at": at} if full else {}))

    def failed(self, project: str, source: str, error: str, at: float) -> None:
        """The feed's read failed: the copy stays as it was, with why and when."""
        self._stamp(project, source=source, error=error[:500], error_at=at)

    def forget(self, project: str) -> None:
        """Drop a project's copy (its CI system changed): the next read is a full one."""
        with self._db(tells=True) as con, con:
            for table in TABLES:
                con.execute(f"DELETE FROM {table} WHERE project=?", (project,))

    # ---- reads ----------------------------------------------------------------------------------------------------

    def runs(self, project: str, since: float | None = None, unfinished: bool = False) -> list[Pipeline]:
        """The held runs, newest first: every one, those started at or after `since`, or (`unfinished`) those not
        finished, whenever they started. A run the CI system gave no start time is in every list."""
        query, args = "SELECT data FROM runs WHERE project=?", [project]
        if unfinished:
            query += " AND finished=0"
        elif since is not None:
            query += " AND (created>=? OR created IS NULL)"
            args.append(since)
        with self._db() as con:
            found = [_run_of(d) for (d,) in con.execute(query, args)]
        return sorted(found, key=lambda p: p.created or 0.0, reverse=True)

    def run(self, project: str, run_id: str) -> Pipeline | None:
        with self._db() as con:
            row = con.execute("SELECT data FROM runs WHERE project=? AND id=?", (project, run_id)).fetchone()
        return _run_of(row[0]) if row else None

    def _held(self, table: str, project: str, runs: list[Pipeline], of: Any) -> list[Any]:
        with self._db() as con:
            rows = [con.execute(f"SELECT data FROM {table} WHERE project=? AND run=? AND attempt=?",
                                (project, p.id, p.attempt)).fetchone() for p in runs]
        return [of(row[0]) if row else None for row in rows]

    def jobs(self, project: str, runs: list[Pipeline]) -> list[tuple[Job, ...] | None]:
        """Each run's jobs as held for its attempt; None for a run whose jobs are not held."""
        return self._held("jobs", project, runs, _jobs_of)

    def attempts(self, project: str, runs: list[Pipeline]) -> list[tuple[Attempt, ...] | None]:
        """Each re-run's earlier attempts as held; None for a run whose attempts are not held."""
        return self._held("attempts", project, runs, _attempts_of)

    def now(self, project: str, part: str) -> Any:
        """One part of what the CI system said last; None when it was never kept."""
        with self._db() as con:
            row = con.execute("SELECT data FROM now WHERE project=? AND part=?", (project, part)).fetchone()
        return json.loads(row[0]) if row else None

    def routing(self, project: str) -> Routing | None:
        kept = self.now(project, ROUTING)
        if kept is None:
            return None
        return Routing(dict(kept["live"]),
                       tuple(Runner(n, bool(on), bool(busy), tuple(labels)) for n, on, busy, labels in kept["runners"]),
                       {name: Health(name, bool(ok), why, online, busy, bool(refused))
                        for name, (ok, why, online, busy, refused) in kept["health"].items()})

    def feed(self, project: str) -> Feed | None:
        with self._db() as con:
            con.row_factory = sqlite3.Row
            row = con.execute("SELECT * FROM feeds WHERE project=?", (project,)).fetchone()
        return Feed(**dict(row)) if row else None
