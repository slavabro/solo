"""The engine's service logs: one JSON record per line, written by every service the engine keeps up (a build's
worker, the Desk, the fleet agent) to the output its service manager appends to its log (hostos.Service.log), and read
back a page at a time, newest first, by the `logs` read (engine/api.py). This module owns the line's format: the
writer (`Formatter`, `handler`, `setup`) and the reader (`read`). Standard library only: what a Temporal worker adds to
a record (its workflow, execution, activity and attempt) comes through `context`, which the engine gives
(engine/logsetup.py).

Run by the launcher as `plugins/factory/launch sfactory.servicelog MODULE [ARG…]`, it is how a service of the
factory's own code runs (the fleet agent: its argv, sfactory/engine.py `factory_argv`), as engine/logsetup.py is the
engine's: `setup` first, then MODULE as `python -m MODULE ARG…` would run it. Being a service is what gives a process
the format: the same command run by hand writes to its terminal as it always has."""

from __future__ import annotations

import argparse
import heapq
import io
import json
import logging
import mmap
import os
import re
import runpy
import sys
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TextIO

from . import cliparse, pagecursor

READ = "logs"  # the read whose cursor this module writes; api.py's Read takes its name and path from here
READ_PATH = "/engine/logs"
LEVELS: tuple[str, ...] = ("debug", "info", "warning", "error", "critical")  # what `least` takes, lowest first
_RANK = {name: n for n, name in enumerate(LEVELS)}
# the least level a service writes, the one owner (setup, and the worker's terminal when it is run by hand, take it
# here): INFO, the level every service wrote before this format; the read's `level` narrows what is written, and DEBUG
# would fill the log with its libraries' lines
WRITTEN = logging.INFO
CONTEXT_KEYS: tuple[str, ...] = ("workflow", "execution", "activity", "attempt")
Context = Callable[[logging.LogRecord], Mapping[str, Any] | None]
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_NO_TIME = datetime.min.replace(tzinfo=timezone.utc)  # where a line with no time sorts in the merge: after every other


class BadLevel(ValueError):
    """A `least` level that is none of LEVELS: the read's caller refuses it in these words."""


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
    log holds one format. Each thread's text is held apart until its newline and logged from that thread, so a line is
    never two threads' text and carries the context of the thread that wrote it (the worker's activities print at
    once, each in its own thread). A write made while this thread is already writing one (logging reporting its own
    error) goes to the real stream, never round again."""

    def __init__(self, logger: logging.Logger, level: int, real: TextIO) -> None:
        super().__init__()
        self._logger, self._level, self._real = logger, level, real
        self._here = threading.local()  # this thread's: `held`, its text before a newline; `busy`, while it logs

    def writable(self) -> bool:
        return True

    def fileno(self) -> int:  # what writes to the descriptor itself (faulthandler) writes to the log as it is
        return self._real.fileno()

    def write(self, text: str) -> int:
        if getattr(self._here, "busy", False):
            return self._real.write(text)
        *whole, self._here.held = (getattr(self._here, "held", "") + text).split("\n")
        self._said(whole)
        return len(text)

    def flush(self) -> None:
        held, self._here.held = getattr(self._here, "held", ""), ""
        self._said([held])

    def _said(self, lines: list[str]) -> None:
        self._here.busy = True
        try:
            for line in lines:
                if line.strip():
                    self._logger.log(self._level, line.rstrip())
        finally:
            self._here.busy = False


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


def main(argv: list[str]) -> None:
    """Run MODULE with ARG… as a service: its logging started (`setup`), then the module as `python -m` runs it, its
    own argv what it would be had it been run so."""
    parser = cliparse.Parser(prog="sfactory.servicelog", description="run a module as a service of the factory's "
                                                                      "own code, its lines in the service log's format")
    parser.add_argument("module", help="the module the service runs, e.g. sfactory")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="its arguments, as it takes them")
    given = parser.parse_args(argv)
    setup()
    sys.argv = [given.module, *given.args]
    runpy.run_module(given.module, run_name="__main__", alter_sys=True)


def asked(service: str, least: str) -> str:
    """The command that reads a service's lines at `least` and above, newest first: how a message that sends a person
    to a service's log names it (a log holds JSON, one record a line; the read answers it readably)."""
    return f"factory engine get {READ_PATH} service={service} level={least}"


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


def _parsed(raw: bytes) -> tuple[dict[str, Any], datetime] | None:
    """A line of the format, with its time: a JSON object with a `level` and a `ts` that is an ISO time with its zone.
    None: a line written outside the format, though it be JSON (a child's own logger, a `ts` of another form), which
    the reader keeps as a loose line."""
    try:
        said = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(said, dict) or not isinstance(said.get("ts"), str) or "level" not in said:
        return None
    try:
        when = datetime.fromisoformat(said["ts"])
    except ValueError:
        return None
    return (said, when) if when.tzinfo is not None else None


def _text(value: Any) -> str | None:
    return None if value is None else str(value)


def _record(service: str, said: Mapping[str, Any]) -> Line:
    attempt = said.get("attempt")
    return Line(service, str(said["ts"]), str(said.get("level") or "") or None, _text(said.get("logger")),
                str(said.get("message", "")), _text(said.get("exception")), _text(said.get("workflow")),
                _text(said.get("execution")), _text(said.get("activity")),
                attempt if isinstance(attempt, int) and not isinstance(attempt, bool) else None)


def _loose(service: str, ts: str | None, lines: list[bytes]) -> Line:
    text = _ANSI.sub("", b"\n".join(reversed(lines)).decode("utf-8", errors="replace"))
    return Line(service, ts, None, None, text, None, None, None, None, None)


def _records(service: str, path: Path, end: int) -> Iterator[tuple[int, Line, datetime | None]]:
    """The log's records before byte `end`, newest first, each with the byte it starts at and its time (as `_parsed`
    read it, once). Lines written outside the format between two records are one record, at the time of the record
    before them (written no sooner); those before the first record have no time."""
    loose: list[bytes] = []
    loose_at = 0
    for at, raw in _backwards(path, end):
        parsed = _parsed(raw)
        if parsed is None:
            if raw.strip():
                loose.append(raw)
                loose_at = at
            continue
        said, when = parsed
        if loose:
            yield loose_at, _loose(service, str(said["ts"]), loose), when
            loose = []
        yield at, _record(service, said), when
    if loose:
        yield loose_at, _loose(service, None, loose), None


def _kept(service: str, path: Path, end: int, least: str | None, since: datetime | None, until: datetime | None,
          executions: frozenset[str] | None) -> Iterator[tuple[tuple[datetime, str, int], int, Line]]:
    """The records of one log the read keeps, newest first, each with its place in the merge (its time, then its log
    and byte) and the byte it starts at. With `since`, the log is read back only to its first record older than it (a
    log is written in time order; the Temporal core's forwarded lines may be some milliseconds late:
    LogForwardingConfig)."""
    for at, line, when in _records(service, path, end):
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
        yield (when or _NO_TIME, service, at), at, line


def level_asked(level: str) -> str | None:
    """The `least` level a read's `level` names, in any case (blank: every level), checked before anything else is
    asked, so a caller refuses it whatever the rest of the ask finds; BadLevel: none of LEVELS."""
    least = level.strip().lower() or None
    if least is not None and least not in _RANK:
        raise BadLevel("level: one of " + ", ".join(LEVELS))
    return least


def _ends(position: Mapping[str, Any]) -> dict[str, int]:
    """Where a cursor of this read says each log's page ends: a byte of each, by its service's name. BadCursor when it
    is not that shape (a cursor made by hand that decodes as this read's)."""
    ends = position.get("ends")
    if not isinstance(ends, dict) or not all(
            isinstance(n, str) and isinstance(b, int) and not isinstance(b, bool) and b >= 0 for n, b in ends.items()):
        raise pagecursor.refused(READ)
    return ends


def read(logs: Mapping[str, Path], *, per: int, least: str | None = None, since: datetime | None = None,
         until: datetime | None = None, executions: frozenset[str] | None = None,
         cursor: str | None = None) -> Page:
    """A page of the logs' records, newest first, across every log of `logs` (each by its service's name): at `least`
    or above (a line with no level is kept at every level), written in [since, until] (a line with no time only when
    no window is asked), and, with `executions`, written in one of those Temporal executions. `next` goes on where the
    page ends, so every record is reached once, page by page; lines appended after the first page wait for a read from
    the newest again, and a log emptied or cut shorter between pages is read from its new end. BadLevel: a `least`
    none of LEVELS (level_asked). BadCursor: a cursor this read did not write."""
    least = level_asked(least) if least else None
    if cursor:
        ends = {n: b for n, b in _ends(pagecursor.decode(cursor, READ)).items() if n in logs}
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


if __name__ == "__main__":
    from . import servicelog  # the one module (run as __main__ it is a second copy): its setup is the one others see

    servicelog.main(sys.argv[1:])
