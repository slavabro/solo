"""The engine's service logs: one JSON record per line, written by every service the engine keeps up (a build's
worker, the Desk, the fleet agent) to the output its service manager appends to its log (hostos.Service.log), and read
back a page at a time, newest first, by the `logs` read (engine/api.py). This module owns the line's format: the
writer (`Formatter`, `handler`, `setup`) and the reader (`read`). Standard library only: what a Temporal worker adds to
a record (its workflow, execution, activity and attempt) comes through `context`, which the engine gives
(engine/logsetup.py)."""

from __future__ import annotations

import heapq
import io
import json
import logging
import mmap
import os
import re
import sys
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TextIO

from . import pagecursor

READ = "logs"  # the read whose cursor this module writes; api.py's Read takes its name from here
LEVELS: tuple[str, ...] = ("debug", "info", "warning", "error", "critical")  # what `least` takes, lowest first
_RANK = {name: n for n, name in enumerate(LEVELS)}
# the least level a service writes: the level every service wrote before this format (the worker's basicConfig);
# the read's `level` narrows what is written, and DEBUG would fill the log with its libraries' lines
WRITTEN = logging.INFO
CONTEXT_KEYS: tuple[str, ...] = ("workflow", "execution", "activity", "attempt")
Context = Callable[[logging.LogRecord], Mapping[str, Any] | None]
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


@dataclass(frozen=True)
class Line:
    """One record of a service log, as the `logs` read answers it."""

    service: str = field(metadata={"says": "the log it is in (the read's `services` lists them)"})
    ts: str | None = field(metadata={"says": "when it was written, ISO UTC; a line written outside the format takes "
                                             "the time of the record before it (null: none is before it)"})
    level: str | None = field(metadata={"says": "debug, info, warning, error or critical (null: written outside the "
                                                "format)"})
    logger: str | None = field(metadata={"says": "the logger that wrote it (stdout, stderr: what the service printed)"})
    message: str = field(metadata={"says": "what it says"})
    exception: str | None = field(metadata={"says": "the traceback it carries (null: none)"})
    workflow: str | None = field(metadata={"says": "the Temporal workflow it was written in (null: none)"})
    execution: str | None = field(metadata={"says": "the Temporal execution (run id) it was written in (null: none)"})
    activity: str | None = field(metadata={"says": "the activity it was written in (null: none)"})
    attempt: int | None = field(metadata={"says": "that activity's attempt, from 1 (null: none)"})


@dataclass(frozen=True)
class Page:
    lines: list[Line]
    next: str | None  # the cursor of the next, older page; None: no older record is left


# ---- the writer ----------------------------------------------------------------------------------------------------

class Formatter(logging.Formatter):
    """A record as one line of JSON: its time (UTC), level, logger, message, the traceback it carries, and what
    `context` says of the Temporal work it was written in."""

    def __init__(self, context: Context | None = None) -> None:
        super().__init__()
        self._context = context

    def format(self, record: logging.LogRecord) -> str:
        said: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(), "logger": record.name, "message": record.getMessage()}
        trace = [self.formatException(record.exc_info)] if record.exc_info else []
        if record.stack_info:
            trace.append(self.formatStack(record.stack_info))
        if trace:
            said["exception"] = "\n".join(trace)
        if self._context is not None and (work := self._context(record)):
            said.update({k: work[k] for k in CONTEXT_KEYS if work.get(k) not in (None, "")})
        return json.dumps(said, ensure_ascii=False, default=str)


def handler(stream: TextIO, context: Context | None = None) -> logging.Handler:
    """A handler writing the format to `stream`: a service's output, or a test's file."""
    written = logging.StreamHandler(stream)
    written.setFormatter(Formatter(context))
    return written


class _Printed(io.TextIOBase):
    """What a service prints, a record per line (the way Celery's worker redirects its output to its logger), so the
    log holds one format. A write made while this thread is already writing one (logging reporting its own error)
    goes to the real stream, never round again."""

    def __init__(self, logger: logging.Logger, level: int, real: TextIO) -> None:
        super().__init__()
        self._logger, self._level, self._real = logger, level, real
        self._held, self._lock, self._busy = "", threading.Lock(), threading.local()

    def writable(self) -> bool:
        return True

    def fileno(self) -> int:  # what writes to the descriptor itself (faulthandler) writes to the log as it is
        return self._real.fileno()

    def write(self, text: str) -> int:
        if getattr(self._busy, "on", False):
            return self._real.write(text)
        with self._lock:
            self._held += text
            *whole, self._held = self._held.split("\n")
        self._said(whole)
        return len(text)

    def flush(self) -> None:
        with self._lock:
            held, self._held = self._held, ""
        self._said([held])

    def _said(self, lines: list[str]) -> None:
        self._busy.on = True
        try:
            for line in lines:
                if line.strip():
                    self._logger.log(self._level, line.rstrip())
        finally:
            self._busy.on = False


def setup(context: Context | None = None) -> None:
    """A service's logging, once at its start: every record a line of the format on the output its service manager
    appends to its log, at WRITTEN and above; what it prints a record too, at INFO under the logger `stdout` or
    `stderr` (a stream is not a level: a line that is a warning logs at its level); an exception no code caught a
    CRITICAL record with its traceback."""
    real = sys.stderr._real if isinstance(sys.stderr, _Printed) else sys.stderr  # set up again: the same output
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
    root.addHandler(handler(real, context))
    root.setLevel(WRITTEN)
    sys.stdout = _Printed(logging.getLogger("stdout"), logging.INFO, real)
    sys.stderr = _Printed(logging.getLogger("stderr"), logging.INFO, real)
    uncaught = logging.getLogger("uncaught")
    sys.excepthook = lambda kind, value, tb: uncaught.critical("%s", value, exc_info=(kind, value, tb))
    threading.excepthook = lambda e: uncaught.critical(
        "in thread %s: %s", e.thread.name if e.thread is not None else "?", e.exc_value,
        exc_info=(e.exc_type, e.exc_value, e.exc_traceback))  # type: ignore[arg-type]


# ---- the reader ----------------------------------------------------------------------------------------------------

def _backwards(path: Path, end: int) -> Iterator[tuple[int, bytes]]:
    """Each whole line of `path` before byte `end`, last first, with the byte it starts at. A last line with no
    newline yet (still being written) is left out: a later read has it whole."""
    if end <= 0:
        return
    with path.open("rb") as f:
        if os.fstat(f.fileno()).st_size == 0:  # emptied since the page before: mmap maps no empty file
            return
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    with mm:
        stop = mm.rfind(b"\n", 0, min(end, len(mm)))
        while stop >= 0:
            start = mm.rfind(b"\n", 0, stop) + 1
            yield start, mm[start:stop]
            stop = start - 1


def _parsed(raw: bytes) -> dict[str, Any] | None:
    try:
        said = json.loads(raw)
    except ValueError:
        return None
    return said if isinstance(said, dict) and isinstance(said.get("ts"), str) and "level" in said else None


def _record(service: str, said: Mapping[str, Any]) -> Line:
    attempt = said.get("attempt")
    return Line(service, str(said["ts"]), str(said.get("level") or "") or None, said.get("logger"),
                str(said.get("message", "")), said.get("exception"), said.get("workflow"), said.get("execution"),
                said.get("activity"), attempt if isinstance(attempt, int) else None)


def _loose(service: str, ts: str | None, lines: list[bytes]) -> Line:
    text = _ANSI.sub("", b"\n".join(reversed(lines)).decode("utf-8", errors="replace"))
    return Line(service, ts, None, None, text, None, None, None, None, None)


def _records(service: str, path: Path, end: int) -> Iterator[tuple[int, Line]]:
    """The log's records before byte `end`, newest first, each with the byte it starts at. Lines written outside the
    format between two records are one record, at the time of the record before them (written no sooner); those
    before the first record have no time."""
    loose: list[bytes] = []
    loose_at = 0
    for at, raw in _backwards(path, end):
        said = _parsed(raw)
        if said is None:
            if raw.strip():
                loose.append(raw)
                loose_at = at
            continue
        if loose:
            yield loose_at, _loose(service, str(said["ts"]), loose)
            loose = []
        yield at, _record(service, said)
    if loose:
        yield loose_at, _loose(service, None, loose)


def _when(line: Line) -> datetime | None:
    return datetime.fromisoformat(line.ts) if line.ts else None


def _kept(service: str, path: Path, end: int, least: str | None, since: datetime | None, until: datetime | None,
          executions: frozenset[str] | None) -> Iterator[tuple[tuple[str, str, int], int, Line]]:
    """The records of one log the read keeps, newest first, each with its place in the merge and the byte it starts
    at. With `since`, the log is read back only to its first record older than it (a log is written in time order;
    the Temporal core's forwarded lines may be some milliseconds late: LogForwardingConfig)."""
    for at, line in _records(service, path, end):
        when = _when(line)
        if since is not None and when is not None and when < since:
            return
        if (since is not None or until is not None) and when is None:
            continue
        if until is not None and when is not None and when > until:
            continue
        if least is not None and line.level is not None and _RANK.get(line.level, len(LEVELS)) < _RANK[least]:
            continue
        if executions is not None and line.execution not in executions:
            continue
        yield (line.ts or "", service, at), at, line


def read(logs: Mapping[str, Path], *, per: int, least: str | None = None, since: datetime | None = None,
         until: datetime | None = None, executions: frozenset[str] | None = None,
         cursor: str | None = None) -> Page:
    """A page of the logs' records, newest first, across every log of `logs` (each by its service's name): at `least`
    or above (a line with no level is kept at every level), written in [since, until] (a line with no time only when
    no window is asked), and, with `executions`, written in one of those Temporal executions. `next` goes on where the
    page ends, so every record is reached once, page by page; lines appended after the first page wait for a read from
    the newest again. BadCursor: a cursor this read did not write."""
    if least is not None and least not in _RANK:
        raise ValueError("level: one of " + ", ".join(LEVELS))
    if cursor:
        ends = {n: int(b) for n, b in dict(pagecursor.decode(cursor, READ).get("ends") or {}).items() if n in logs}
    else:
        ends = {n: p.stat().st_size for n, p in logs.items()}
    merged = heapq.merge(*(_kept(n, logs[n], ends[n], least, since, until, executions) for n in sorted(ends)),
                         key=lambda kept: kept[0], reverse=True)
    lines: list[Line] = []
    for _, at, line in merged:
        if len(lines) == per:  # one more is there: the page ends before it
            return Page(lines, pagecursor.encode(READ, {"ends": ends}))
        lines.append(line)
        ends[line.service] = at
    return Page(lines, None)
