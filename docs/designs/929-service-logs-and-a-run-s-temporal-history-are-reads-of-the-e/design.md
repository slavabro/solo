# #929: Service logs and a run's Temporal history are reads of the engine's list: today agents use tail and the temporal CLI for them

**Design:** approved

## Description

Two things an agent needs while debugging have no read in the engine's list. The first is the engine services' own
log lines: a build's worker, the Desk and the fleet agent each append their output to a file, and agents `tail` it
(147 sessions in 14 days). The second is a run's Temporal history (timers, signals, activity attempts and their
failures), which agents read with `temporal workflow show`.

This task adds the two reads: `logs` (`GET /engine/logs`) and `run-history` (`GET /runs/{id}/history`). Each is
declared in `engine/engine/api.py`, so the Desk's API, the HTTP API and `factory engine get` serve both in the same
way. Both are paged by a cursor and cut nothing.

A log can be asked by run, level or time only if its lines carry those facts, and today only the worker's
`basicConfig` lines carry a time and a level. So the base comes first: every service writes one format, a JSON
record per line, which carries its Temporal workflow and execution. What a service prints becomes a record too, and
so do the Temporal core's own lines.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/pagecursor.py` | Create | The one opaque cursor of a paged read: `encode(of, position)` and `decode(cursor, of)`. A cursor another read wrote, or one typed by hand, is refused in the caller's words. |
| 2 | `plugins/factory/sfactory/servicelog.py` | Create | Owns the service log's one line format. The writer: `Formatter`, `handler`, `setup`, and prints turned into records. The reader: `read` pages records newest first across logs, by level, time window and Temporal execution. |
| 3 | `plugins/factory/sfactory/engine.py` | Modify | `desk_log()`, `agent_log()` and `service_logs()`: every service log on the machine, by its service's name. `desk_service` and `agent_service` take their log from the first two. `engine_argv()`: the worker's and the Desk's services run their module through `engine.logsetup`, which starts their logging first. |
| 4 | `plugins/factory/sfactory/agent.py` | Modify | Its two failure lines log through `logging` at their level (error when it stops, warning when it tries again). |
| 5 | `engine/engine/factory.py` | Modify | Re-exports `pagecursor` and `servicelog` to the engine, as it does every other sfactory module. |
| 6 | `engine/engine/logsetup.py` | Create | How an engine service runs (`python -m engine.logsetup MODULE ARG…`): it starts the format, with each record's Temporal work as fields and the Temporal core's lines forwarded into it, then runs MODULE as `python -m MODULE ARG…` would. The worker's and the Desk's own code starts no logging. |
| 7 | `engine/engine/history.py` | Create | A Temporal execution as a read names it (`Execution`). Also one page of an execution's history, and an event in Temporal's JSON form with its payloads decoded and its text redacted. |
| 8 | `engine/engine/ops.py` | Modify | `run_executions`, the one owner of which executions drive a run (`run_woke` now uses it), and `_why_none_held`, the one reason both reads give when Temporal lists none. Adds `run_history` and `logs`, with `RUN_HISTORY_KEYS` and `LOGS_KEYS`. |
| 9 | `engine/engine/api.py` | Modify | The `logs` and `run-history` reads, with their options, answer keys and examples. Adds the handlers `_logs` and `_run_history`, the `_per` helper (which `_page` now uses), `CURSOR`, and the window's shared parts (`since_field`, `UNTIL`, `_window`), which the `ruler` read now uses too. |
| 10 | `engine/engine/desk/__main__.py` | Modify | Its two failure lines (`not serving`, `can't listen`) log through `logging.getLogger("engine.desk")` at error, with the same words. Its `serving on` line stays a print. |
| 11 | `engine/engine/desk/server.py` | Modify | Its failure lines log through the same logger at their level, with the same words: `can't hear other processes' changes` (warning), `api … failed` and a 5xx in `log_request` (error), and `log_message` (warning). The `stopping; waiting` line stays a print. |
| 12 | `engine/tests/test_every_entry.py` | Modify | The World writes one Desk record for the `logs` example, and points `log_dir` at its own folder so the test never reads this machine's logs. |
| 13 | `engine/tests/test_run_reads.py` | Create | Both reads on a fixture engine: a fixture workflow that continues as new once, with a timer and a failed activity; a worker whose records are written in the format; `event_json` on a kept history; `temporal_context`; redaction and each log's size; every row of the Errors table. |
| 14 | `engine/tests/servicefixture.py` | Create | A module test 17 runs as a service: it prints to stdout and to stderr, logs a warning, then raises. |
| 15 | `tests/test_servicelog.py` | Create | The format and the reader: one JSON record per line, prints as records, newest first, level, window and execution, paging that reaches every record once, lines outside the format, and cursors. |
| 16 | `tests/test_engine_install.py` | Modify | `service_logs` lists the Desk's, the agent's and each build's worker log, a retired build's too, and never a service with no file. The Desk's and the worker's argv assertions (launchd, systemd) name `engine.logsetup` before their module. Every service `sfactory/engine.py` declares is held to the format (test 22). |
| 17 | `docs/designs/engine.md` | Modify | A "Service logs" paragraph: the one format, who writes it, and the `logs` and `run-history` reads. It replaces the bare path list. |

None of these files holds the project's rules (no skill, `.factory.toml`, `.factory/` or `CLAUDE.md`).

## Scope

```toml
blocked_by = ["926"]
```

## Technical Design

### What already answers part of it (checked first, as the ask says)

| Existing read | What it answers | Decision |
|---|---|---|
| `run` (`/runs/{id}`) | A run's steps, actions and kept files. Its `woke` rows come from the run's history signals (`ops.run_woke`). | Not extended. Its answer is one composed view, and a paged event list inside it would add a second paging to it. The history is a sub-resource, `/runs/{id}/history`, beside `/runs/{id}/kept/{seq}`. `run_woke`'s search for a run's executions moves into `ops.run_executions`, which both reads use. |
| `engine` (`/engine`) | Settings, projects, schedules and builds. | Not extended: it is a snapshot, and logs are paged. `logs` answers `services`, the logs each build's worker writes, under the same build names `engine` lists. |
| `stuck-runs` | An open run's last workflow-task failure (`ops.last_task_failure`, reverse history, cut to 300 characters). | Unchanged: a different question (why a run cannot move). `run-history` answers the whole failure. |
| `deploy` (`/engine/deploys/{id}`) | The deployer's log (the output of `factory engine upgrade`), whole, as `log`. | The deployer's log already has a read, which is its one owner. `logs` does not read `deploys/` (Open Questions). |

### The base: one line format for every service

```
service (worker / Desk / fleet agent)
  logging record ─┐
  print(...)   ───┼─> servicelog.Formatter ── one JSON line ──> stderr ──> the service manager appends it
  uncaught exc ───┤        (+ logsetup.temporal_context:          to hostos.Service.log (launchd
  Temporal core ──┘         workflow, execution, activity,         StandardOutPath, systemd append:)
                            attempt)

GET /engine/logs?run=R&level=warning&since=24h&cursor=C
  api._logs ─ parse ─> ctx.on_engine(ops.run_executions(R))   (only when run= is asked)
            ─> ops.logs ─> install.service_logs() ─> servicelog.read(newest first, filtered, a page)
            <─ {lines, next, services}
```

A line is one JSON object:
`{"ts": "2027-01-02T04:17:57.659+00:00", "level": "warning", "logger": "temporalio.activity", "message": "…",
"exception": "Traceback …", "workflow": "flow/o/r/feature-delivery/task-42", "execution": "7c1…", "activity":
"flow_next", "attempt": 1}`. The keys `exception`, `workflow`, `execution`, `activity` and `attempt` are written
only when the record has them.

- **Writers.** The worker's and the Desk's services run `python -m engine.logsetup engine.worker --build-id B` and
  `python -m engine.logsetup engine.desk` (`install.engine_argv`). `logsetup` calls `start()`, then runs the module
  as `python -m` would (`runpy.run_module(..., run_name="__main__", alter_sys=True)`), so logging is started before
  either makes a Temporal client. This is the wrapper pattern of `coverage run -m` and `opentelemetry-instrument`.
  Being a service is what gives a process its logging, so `python -m engine.desk` run by hand (as
  `engine/tests/test_desk.py` does) still writes plain text to its terminal. Neither module's code starts logging:
  the worker's own `logging.basicConfig` does nothing once the root logger has a handler. `servicelog.setup()` is
  called by the fleet agent, which runs without Temporal. Test 22 holds every service to one of the two.
  - Both remove any other root handler, so a record is written once, at INFO and above.
  - Both turn `sys.stdout` (logger `stdout`) and `sys.stderr` (logger `stderr`) into records at INFO, as Celery's
    worker does with its output. The logger says which stream a line took. A stream is not a level: the services
    print routine lines to stderr (the Desk's `serving on …`, the sfactory code's `print("factory: …")` inside
    activities), and a level taken from the stream would answer them to `level=warning`. So prints become records
    with no change at their call sites, and the lines that are warnings or errors say so through `logging` at their
    level: the Desk's failure lines (`engine/engine/desk/`, logger `engine.desk`, same words) and the agent's. Run by
    hand with no handler set, `logging`'s last-resort handler writes those same words to stderr, as today.
  - Both log an exception no code caught (`sys.excepthook`, `threading.excepthook`) as a CRITICAL record with its
    traceback.
- **Temporal context.** Temporal's own loggers already put their context on each record as a field:
  `activity.logger` adds `temporal_activity` and `workflow.logger` adds `temporal_workflow` (temporalio 1.38.0,
  `activity.py:563` and `workflow/_sandbox.py:208`). `logsetup.temporal_context` reads those fields. For a plain
  logger or a print inside an activity, it reads `activity.info()` instead. Temporal then stops appending the same
  context to the message text (`activity_info_on_message = False`, `workflow_info_on_message = False`).
- **Temporal core.** Lines from the Temporal core (Rust) today reach the log raw, with ANSI colour codes. They are
  now forwarded to the logger `temporalio.core` (`LogForwardingConfig`), at the SDK's own default level
  (`LoggingConfig.default.filter`), and written as records.
- **Lines outside the format.** Some lines can still bypass the format: the interpreter's own crash output before
  `setup`, a child process that inherits the file descriptor, and lines from before this change. The reader keeps
  each run of such lines between two records as one record with `level: null`. Its `ts` is the time of the record
  before it (it was written no sooner), or null when no record is before it, and its ANSI codes are removed.

### The `logs` read

- **Which logs.** `install.service_logs()` lists every log that is on disk:
  - `desk` (`desk.log` in the state folder);
  - `agent` (`agent.log`);
  - `worker-<build>` for each build's worker, live in `logs/` or retired in `logs/retired/` until
    `prune_retired_logs` removes it.

  The list comes from the files themselves, not from code: a new build's log shows up because its file exists
  (principles.scales).
- **Newest first, a page at a time.** This matches `runs` and `deploys`, and what `tail` was used for.
  - Each log is read backwards through `mmap` and `rfind`, so a page costs about a page, not the whole file.
  - The logs are merged by time (`heapq.merge`).
  - A record is kept when it meets every filter:
    - `level`: it is at or above the level asked. A line with no level is kept at every level.
    - `since` and `until`: its time is inside the window. A line with no time is kept only when no window is asked.
    - `run`: its `execution` is one of the run's executions.
  - With `since` given, reading a log stops at the first record older than it.
  - A last line that has no newline yet (still being written) is left for a later read.
- **By run.** `ops.run_executions(client, run)` (Temporal visibility, `FactoryRun = run`) gives the execution ids,
  and the window is narrowed to start at the earliest execution's start: no line of an execution can be written
  before it started. This one option needs the engine, so it goes through `ctx.on_engine`, and with the engine down
  the face answers 503 `engine-down`. Every other option reads files only and answers while the engine is off.
  When Temporal lists no execution of a run the run log knows, the read answers at once with no lines and the same
  `says` as `run-history` (`ops._why_none_held`), and reads no file.
- **Cursor.** The cursor is `pagecursor.encode("logs", {"ends": {name: byte}})`. For each log, it holds the byte
  where the next read ends: the start of the last record a page took from that log, or the log's size for a log
  the page took none from. A log that appeared after the first page holds only newer records, so it is left out.
  Lines appended after the first page do not shift later pages.
- **Redaction.** `message` and `exception` go through `endings.redact` (credentials out, the home folder written
  `~`), as every face's ending text does. The other fields are names the code writes (logger, workflow id,
  activity type), and are answered as written.

### The `run-history` read

- **Which executions.** `ops.run_executions` lists every execution Temporal's visibility holds with `FactoryRun =
  run`, oldest first, one row per (workflow, execution). That covers the first execution, each continued as new, a
  child, a resume and a take-over (`workflows/flow.py` sets the attribute in `_record`). `run_woke` now reads its
  signals from this same list.
- **A page.** One call of `GetWorkflowExecutionHistory` for one execution, asking at most `per` events (Temporal's
  own paging, `maximum_page_size` and `next_page_token`), as `ops.last_task_failure` does with the reverse call.
  - A page is from one execution.
  - `next` carries Temporal's token. At an execution's end, `next` names the next execution from its first event.
  - Past the last execution, `next` is null.
  - If Temporal answers an empty page that has a token, the read asks again with that token. That is Temporal's
    own state, not a count.
- **An event, as Temporal holds it.** `json_format.MessageToDict(event)` gives protobuf's JSON mapping: camelCase
  keys, enums by name, the shape `temporal workflow show --output json` prints.
  - Each `Payload` in it (a dict of `metadata.encoding` and `data`, found by walking that output) is decoded by the
    engine's data converter: its codec unzips it, then its JSON is read. A payload the converter cannot read is
    left as Temporal holds it.
  - A failure comes whole, because that is how Temporal holds it:
    - `message`, `source` and `stackTrace`;
    - `cause`, nested;
    - `applicationFailureInfo`: its `type`, `nonRetryable`, and `details` (decoded: the ending record a step
      raised);
    - `activityFailureInfo` and `timeoutFailureInfo`.
  - Every string goes through `endings.redact`, because stack traces name the machine's paths.
- **None held.** When Temporal holds no execution, the run log decides what the read answers:
  - The run log does not know the run either: 404 `not-found`.
  - The run log knows it: `executions` is `[]` and `says` gives the reason, from the run log's facts
    (`ops._why_none_held`, which `logs` with `run` also uses):
    - the run started no workflow (`run.workflow` is empty);
    - it ended more than `retention_days` (engine.toml) ago, so Temporal's retention has passed its history;
    - otherwise, Temporal lists no execution carrying its `FactoryRun`: a workflow that started moments ago is
      listed a little later, or its workflow never recorded the run.
- **No copy is kept.** Every page is read from Temporal when it is asked for. No store, reading or cache is added.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where the log's facts come from | One JSON record per line, written by each service (`servicelog`), with the Temporal context as fields. | Filtering by level, time and run needs those facts on the line. Today only the worker's lines carry a time and a level, and none carry a run. Parsing free text would guess; this fixes the cause. JSON lines can be read backwards line by line and hold a traceback in one line. |
| How a line is tied to a run | By the Temporal execution the record was written in, matched to the run's executions in Temporal. | Temporal already puts the execution on every activity and workflow record. Activity info has no search attributes, so the run id cannot be stamped without new plumbing through each activity's input. Temporal owns which executions drive a run. |
| Where a service's logging starts | The worker's and the Desk's argv run their module through `engine.logsetup` (`install.engine_argv`). The fleet agent, which runs from the checkout without Temporal, runs through `sfactory.servicelog` (`install.factory_argv`; changed in build, see the Open Questions). | Logging is a property of running as a service, so the service definition is where it is set, once, for the worker and the Desk alike. Neither module starts logging itself, and a module run by hand keeps its terminal output. This is the pattern of `coverage run -m` and `opentelemetry-instrument`. There are two entry points, one per runtime (the engine's venv, the checkout). Test 22 holds them together: it goes over every `hostos.Service` that `sfactory/engine.py` declares and fails for one that reaches neither. |
| Prints | Turned into records at the stream, at INFO, under the logger `stdout` or `stderr`. | One writer, with no edit at dozens of print sites. A stream is not a level: routine lines go to stderr, so the level a record has is the one its writer states. The lines that are warnings or errors log at their level. Celery's `worker_redirect_stdouts` is the same redirect. Its one level for both streams (`worker_redirect_stdouts_level`, WARNING by default) is left, for the same reason. |
| Temporal core lines | Forwarded to Python logging at the SDK's default level. | They arrive today as raw ANSI lines. The SDK's own `LogForwardingConfig` is the mechanism built for this, and no level of ours is chosen. |
| The level written | INFO, the level `basicConfig` writes today. | Unchanged behaviour. The read's `level` filters what is written. Writing DEBUG would fill the log with the SDK's and urllib's lines that nothing asks for (Open Questions). |
| Paging | An opaque cursor (`cursor=` in, `next` out) and `per` (the existing `PER` field, default `ui_list.Spec.per`). | A numbered page shifts as lines are appended (logs) and cannot carry Temporal's page token (history). Slack and Stripe page by cursor, and journalctl does the same with `--after-cursor`. `per` is reused as the two reads' page size. `kept` still pages by `offset`/`limit` and answers `next_offset`, so the table has three paging schemes until it moves onto the cursor (Open Questions). |
| Order | `logs` newest first. `run-history` in Temporal's own order, oldest first. | Logs are read like `tail` and like the table's other newest-first lists. A history is a sequence whose event ids count up, and Temporal pages it forward. |
| Lines with no level | Kept at every level, answered with `level: null`. | Missing is not zero. A line outside the format is most often a crash's own output, which is what `level=error` is asked for. |
| The Desk | Served through its API (`/api/v1/engine/logs`, `/api/v1/runs/{id}/history`). No page is added. | Rule 12: the capability is the table's, and every face has it. A Desk page for either read is its own task (Open Questions). |
| Stored data | No migration. | Logs are not rewritten. Each deploy starts a new build, and so a new worker log, in the format. An old log's lines are answered as lines outside the format, and a retired one goes at `retention_days`. |

### Code Examples

```python
# plugins/factory/sfactory/pagecursor.py
"""An opaque cursor: where a paged read goes on, as the read that answered the page wrote it. A reader hands back the
`next` it was given and never builds one; a cursor no read wrote, or one another read wrote, is refused in the
caller's words (`BadCursor`)."""

from __future__ import annotations

import base64
import binascii
import json
from typing import Any


class BadCursor(ValueError):
    """A cursor no read wrote: typed by hand, cut short, or another read's."""


def encode(of: str, position: dict[str, Any]) -> str:
    """The cursor of `position` in the read `of`."""
    raw = json.dumps({"of": of, **position}, separators=(",", ":"), sort_keys=True).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode(cursor: str, of: str) -> dict[str, Any]:
    """The position `cursor` names in the read `of`; BadCursor when it is not one that read wrote."""
    refused = BadCursor(f"cursor: not one the {of} read wrote (give the `next` its page answered)")
    try:
        position = json.loads(base64.urlsafe_b64decode((cursor + "=" * (-len(cursor) % 4)).encode()))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise refused from None
    if not isinstance(position, dict) or position.get("of") != of:
        raise refused
    return position
```

```python
# plugins/factory/sfactory/servicelog.py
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
    real = sys.stderr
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
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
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
```

```python
# engine/engine/logsetup.py
"""`python -m engine.logsetup MODULE [ARG…]`: how an engine service runs (a build's worker, the Desk: their argv,
sfactory/engine.py `engine_argv`). Its logging is started first: the service log's one format (sfactory/servicelog.py),
each record with the Temporal work it was written in as fields, and the Temporal core's own lines forwarded into it,
so the log holds one format and the `logs` read can ask it by run and by level. Then MODULE runs as `python -m MODULE
ARG…` would. Being a service is what gives a process this logging: the same module run by hand writes to its terminal
as it always has."""

from __future__ import annotations

import argparse
import logging
import runpy
import sys
from collections.abc import Mapping
from typing import Any

from temporalio import activity, workflow
from temporalio.runtime import LogForwardingConfig, LoggingConfig, Runtime, TelemetryConfig

from engine.factory import cliparse
from engine.factory import servicelog as factory_servicelog

CORE = "temporalio.core"  # the logger the Temporal core's lines come in under


def temporal_context(record: logging.LogRecord) -> Mapping[str, Any] | None:
    """The Temporal work a record was written in: what Temporal's own loggers put on it (activity.logger's
    `temporal_activity`, workflow.logger's `temporal_workflow`), else the activity running in this context (a plain
    logger, or a print, inside an activity); None outside any."""
    done = getattr(record, "temporal_activity", None)
    if isinstance(done, Mapping):
        return {"workflow": done.get("workflow_id"), "execution": done.get("workflow_run_id"),
                "activity": done.get("activity_type"), "attempt": done.get("attempt")}
    flow = getattr(record, "temporal_workflow", None)
    if isinstance(flow, Mapping):
        return {"workflow": flow.get("workflow_id"), "execution": flow.get("run_id")}
    if activity.in_activity():
        info = activity.info()
        return {"workflow": info.workflow_id, "execution": info.workflow_run_id, "activity": info.activity_type,
                "attempt": info.attempt}
    return None


def start() -> None:
    """A service's logging, at its start and before it makes any Temporal client: the Temporal core's lines forwarded
    to CORE at the level the SDK logs them by default (LoggingConfig.default), and every record a line of the service
    log's format with its Temporal work as fields, which Temporal's loggers then no longer append to the message."""
    Runtime.set_default(Runtime(telemetry=TelemetryConfig(logging=LoggingConfig(
        filter=LoggingConfig.default.filter, forwarding=LogForwardingConfig(logger=logging.getLogger(CORE))))))
    activity.logger.activity_info_on_message = False
    workflow.logger.workflow_info_on_message = False
    factory_servicelog.setup(temporal_context)


def main(argv: list[str]) -> None:
    """Run MODULE with ARG… as a service: its logging started (`start`), then the module as `python -m` runs it, its
    own argv what it would be had it been run so."""
    parser = cliparse.Parser(prog="engine.logsetup", description=__doc__.splitlines()[0])
    parser.add_argument("module", help="the module the service runs, e.g. engine.desk")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="its arguments, as it takes them")
    asked = parser.parse_args(argv)
    start()
    sys.argv = [asked.module, *asked.args]
    runpy.run_module(asked.module, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main(sys.argv[1:])
```

```python
# engine/engine/history.py
"""A run's Temporal history, read from Temporal as it holds it and never copied: an execution as the reads name it,
one page of an execution's events, and an event in Temporal's own JSON form (protobuf's JSON mapping, the shape
`temporal workflow show --output json` prints), its payloads decoded by the engine's data converter and every text
redacted. Which executions drive a run is ops.run_executions's."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from google.protobuf import json_format
from temporalio.api.common.v1 import Payload, WorkflowExecution
from temporalio.api.history.v1 import HistoryEvent
from temporalio.api.workflowservice.v1 import GetWorkflowExecutionHistoryRequest
from temporalio.client import Client
from temporalio.converter import DataConverter

from engine.factory import endings as factory_endings


@dataclass(frozen=True)
class Execution:
    """One Temporal execution that drives a run, as visibility lists it."""

    workflow: str = field(metadata={"says": "its workflow id"})
    execution: str = field(metadata={"says": "its Temporal run id"})
    type: str = field(metadata={"says": "its workflow type, e.g. FlowWorkflow"})
    status: str = field(metadata={"says": "Temporal's status: RUNNING, COMPLETED, FAILED, CONTINUED_AS_NEW, …"})
    started: str = field(metadata={"says": "when it started, ISO UTC"})
    closed: str | None = field(metadata={"says": "when it closed, ISO UTC (null: open)"})
    parent: str | None = field(metadata={"says": "the workflow that started it (null: none)"})
    events: int = field(metadata={"says": "how many events its history holds"})


async def page(client: Client, execution: Execution, token: bytes, per: int) -> tuple[list[HistoryEvent], bytes]:
    """One page of an execution's history from `token` (b"": its first event), at most `per` events, and Temporal's
    token of the page after it (b"": the end). A page Temporal answers empty with a token after it is asked on: the
    token is Temporal's own word that more is there."""
    while True:
        answer = await client.workflow_service.get_workflow_execution_history(GetWorkflowExecutionHistoryRequest(
            namespace=client.namespace, execution=WorkflowExecution(workflow_id=execution.workflow,
                                                                   run_id=execution.execution),
            maximum_page_size=per, next_page_token=token))
        if answer.history.events or not answer.next_page_token:
            return list(answer.history.events), answer.next_page_token
        token = answer.next_page_token


async def event_json(event: HistoryEvent, converter: DataConverter, home: str) -> dict[str, Any]:
    """An event as Temporal's JSON holds it (camelCase keys, enums by name; a failure whole: message, source,
    stackTrace, cause, its info), each payload decoded by the engine's data converter (its codec, then its JSON) where
    it can be and else left as Temporal holds it, and every text redacted as every face's ending text is
    (endings.redact): a stack trace names the machine's paths and a failure can carry a command's credentials."""
    said: dict[str, Any] = await _decoded(json_format.MessageToDict(event), converter, home)
    return said


def _is_payload(value: dict[str, Any]) -> bool:
    """A Payload in MessageToDict's output: its metadata (the encoding among it) and its data, nothing else."""
    metadata = value.get("metadata")
    return isinstance(metadata, dict) and "encoding" in metadata and set(value) <= {"metadata", "data",
                                                                                     "externalPayloads"}


async def _decoded(value: Any, converter: DataConverter, home: str) -> Any:
    if isinstance(value, dict):
        if _is_payload(value):
            return await _payload(value, converter, home)
        return {k: await _decoded(v, converter, home) for k, v in value.items()}
    if isinstance(value, list):
        return [await _decoded(v, converter, home) for v in value]
    return _text(value, home)


async def _payload(value: dict[str, Any], converter: DataConverter, home: str) -> Any:
    try:
        [plain] = await converter.decode([json_format.ParseDict(value, Payload())])
    except Exception:  # noqa: BLE001 — a payload the engine's converter can't read is answered as Temporal holds it
        return _text(value, home)
    return _text(plain, home)


def _text(value: Any, home: str) -> Any:
    """`value` with every string in it redacted (endings.redact), its shape kept."""
    if isinstance(value, str):
        return factory_endings.redact(value, home)
    if isinstance(value, dict):
        return {k: _text(v, home) for k, v in value.items()}
    if isinstance(value, list):
        return [_text(v, home) for v in value]
    return value
```

```python
# plugins/factory/sfactory/engine.py — replaces worker_service, desk_service and agent_service, and adds desk_log,
# agent_log and service_logs after retired_logs, and SERVICE_MAIN and engine_argv before worker_service
def desk_log() -> Path:
    """The Desk's log: in the state folder, appended by its service manager (stores.PLACES says nothing trims it)."""
    return stores.place(stores.state_dir(), "desk.log")


def agent_log() -> Path:
    """The fleet agent's log, beside the Desk's."""
    return stores.place(stores.state_dir(), "agent.log")


def service_logs() -> dict[str, Path]:
    """Every service log on this machine, by its service's name, as the files are: the Desk's (`desk`), the fleet
    agent's (`agent`) and each build's worker's (`worker-<build>`), live in log_dir() or retired in logs/retired/
    until the run-log retention (`prune_retired_logs`). A service that never ran has none."""
    found = {name: path for name, path in (("desk", desk_log()), ("agent", agent_log())) if path.is_file()}
    for folder in (retired_logs(), log_dir()):  # a build's live log, when both are there, is the one it writes
        if folder.is_dir():
            found.update((log.stem, log) for log in sorted(folder.glob("worker-*.log")))
    return found


SERVICE_MAIN = "engine.logsetup"  # how an engine service runs: its logging started first (engine/logsetup.py)


def engine_argv(python: Path, module: str, *args: str) -> list[str]:
    """An engine service's command: its module run through SERVICE_MAIN, which starts the service log's format, then
    runs the module as `python -m module args…` would."""
    return [str(python), "-m", SERVICE_MAIN, module, *args]


def worker_service(build: str, build_dir: Path, python: Path) -> hostos.Service:
    # The stop signal goes to the worker alone, which cancels its sessions and kills their groups itself; only what
    # is left after the allowance is killed.
    return hostos.Service(
        label=service_label(build), description=f"Solo engine worker {build}",
        argv=engine_argv(python, "engine.worker", "--build-id", build), cwd=build_dir, log=worker_log(build),
        env=service_env(), stop_timeout=stop_allowance(), stop_main_only=True,
    )  # fmt: skip


def desk_service(build_dir: Path, python: Path) -> hostos.Service:
    """The Solo Desk (`python -m engine.desk`) on the current build: one label whatever the build, the worker's
    environment (so `gh` is found), restarted when it stops, its log in the state dir. What it leaves behind is
    stopped with it; the upgrade it starts is not its child (hostos.spawn_detached)."""
    return hostos.Service(
        label=DESK_LABEL, description="Solo desk", argv=engine_argv(python, "engine.desk"),
        cwd=build_dir, log=desk_log(), env=service_env(), stop_main_only=True,
    )  # fmt: skip


def agent_service() -> hostos.Service:
    """The factory agent on a joined machine: `factory fleet agent` from this checkout, restarted when it fails."""
    return hostos.Service(
        label=AGENT_LABEL, description="Solo agent",
        argv=[str(FACTORY / "home" / "bin" / "factory"), "fleet", "agent"], cwd=FACTORY,
        log=agent_log(), env=service_env(), restart=hostos.Restart.ON_FAILURE, background=True,
    )  # fmt: skip
```

```python
# plugins/factory/sfactory/agent.py — the import block gains logging and servicelog, and the agent's loop starts its
# logging; LOG after the imports
import logging

from . import cliparse
from . import engine as install
from . import hostos
from . import servicelog
from . import tls

LOG = logging.getLogger("factory.fleet.agent")  # its failure lines, at their level (a print is INFO)
```

```python
# plugins/factory/sfactory/agent.py — in main, the agent's loop (the last branch): its two failure lines log at their
# level, with the same words; the format is started by its service's argv (`install.factory_argv`), not here
        while True:  # the agent: a failed report is said and tried again next beat; a removed machine stops
            try:
                report_once()
            except Rejected as e:
                LOG.error("factory fleet agent: the control plane no longer takes this machine's token (%s); "
                          "stopping. Join again with a new code, or `factory fleet leave`.", e)
                return 0  # a clean stop: its service restarts it only after a failure
            except AgentError as e:
                LOG.warning("factory fleet agent: %s", e)
            time.sleep(every())
```

```python
# engine/engine/desk/__main__.py — imports gain logging; LOG after them; the two failure prints become:
LOG = logging.getLogger("engine.desk")  # its failure lines, at their level (a print is INFO)
        LOG.error("factory desk: not serving: %s (engine.toml)", problem)
        LOG.error("factory desk: can't listen on %s: %s (listen in engine.toml)", settings.listen, e.strerror)
# engine/engine/desk/server.py — imports gain logging; LOG after them; each failure write becomes, same words:
LOG = logging.getLogger("engine.desk")
            LOG.warning("factory desk: can't hear other processes' changes (%s): a page shows them after the Desk's "
                        "own next change or read", _short(e))
            LOG.error("factory desk: api %s failed: %s", entry.name, type(e).__name__)
            LOG.error("factory desk: %s %s %s", self.command, urlsplit(self.path).path, code)  # log_request, a 5xx
        LOG.warning("factory desk: %s", SECRET.sub(r"\1…", format % args))  # log_message
```

```python
# engine/engine/factory.py — line 19, with pagecursor and servicelog among the modules the engine takes from sfactory
from sfactory import apidoc, bindings, board, callflow, cliparse, costconfig, delivery, dispatch, flowlib, flowstats, flowsteps, goals, lenses, limits, locks, org, pagecursor, practices, servicelog, settingskinds, search, starts, status, stores, supportsettings, targets, terminals, topics, usersettings, display  # noqa: E402,E501
```

```python
# engine/engine/ops.py — imports: `from engine import history` after `from engine import attributes, …`, and
# `from engine.factory import pagecursor as factory_pagecursor, servicelog as factory_servicelog` among the
# engine.factory imports. run_executions and run_woke replace run_woke where it is.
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
```

```python
# engine/engine/ops.py — after kept_text, in the runs section
RUN_HISTORY = "run-history"  # the read whose cursor run_history writes; api.py's Read takes its name from here


def _why_none_held(settings: EngineSettings, run: factory_runlog.Run) -> str:
    """Why Temporal lists no execution of a run the run log knows, from the run log's own facts (the `says` of
    run_history and of logs with `run`): it started no workflow; it ended longer ago than Temporal keeps a closed
    history; or Temporal lists none carrying its FactoryRun (a workflow moments old is listed a little later)."""
    if not run.workflow:
        return "it started no workflow"
    ended = datetime.fromisoformat(run.ended) if run.ended else None
    if ended is not None and ended.tzinfo is None:  # the run log's times are UTC
        ended = ended.replace(tzinfo=timezone.utc)
    if ended is not None and ended < datetime.now(timezone.utc) - timedelta(days=settings.retention_days):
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


async def run_history(client: Client, settings: EngineSettings, run_id: str, cursor: str,
                      per: int) -> dict[str, Any] | None:
    """A page of a run's Temporal history, read from Temporal (no copy kept): its executions (run_executions) and
    `per` events of one of them from where `cursor` says (none: the first's first event), each as event_json answers
    it; `next` names the rest of that execution, then the next execution's first event. None: no such run (Temporal
    holds none of it and the run log does not know it). OpError, BadCursor: a cursor this read did not write, or one
    naming an execution Temporal no longer holds."""
    found = await run_executions(client, run_id)
    if not found:
        run = factory_runlog.get(run_id)
        if run is None:
            return None
        return {"run": run_id, "executions": [], "execution": None, "events": [], "next": None,
                "says": _why_none_held(settings, run)}
    index, token = 0, b""
    if cursor:
        position = factory_pagecursor.decode(cursor, RUN_HISTORY)
        named = [n for n, e in enumerate(found)
                 if (e.workflow, e.execution) == (position.get("workflow"), position.get("execution"))]
        if not named:
            raise OpError("cursor: it names an execution Temporal no longer holds (its retention passed): read the "
                          "history from its start")
        index, token = named[0], base64.urlsafe_b64decode(str(position.get("token") or ""))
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
         least: str | None, since: datetime | None, until: datetime | None, cursor: str,
         per: int) -> dict[str, Any] | None:
    """A page of the engine's service logs, newest first (servicelog.read): one service's (`service`, a name
    install.service_logs gives) or every one's; with `run`, only the lines its executions (run_executions, given as
    `executions`) wrote, read back no further than the first of them started, and none with `says` when Temporal lists
    none (_why_none_held, as run_history says it). A line's `message` and `exception` redacted as every face's ending
    text is (endings.redact). None: no such run (Temporal holds no execution of it and the run log does not know
    it). OpError: no such service."""
    kept = install.service_logs()
    if service and service not in kept:
        raise OpError("service: one of " + (", ".join(sorted(kept)) or "none: no service has written a log here"))
    services = [{"name": name, "bytes": path.stat().st_size,
                 "written": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")}
                for name, path in sorted(kept.items())]
    ids: frozenset[str] | None = None
    if run:
        if not executions:
            known = factory_runlog.get(run)
            if known is None:
                return None
            return {"lines": [], "next": None, "services": services, "says": _why_none_held(settings, known)}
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
```

`ops.py` already imports `base64`? It does not: add `import base64` and `import dataclasses` to its standard
imports (the module imports `from dataclasses import asdict, dataclass, field, replace`, which `replace` above
uses), and `timedelta` to its `datetime` import if it is not there.

```python
# engine/engine/api.py — imports: `from engine.factory import servicelog as factory_servicelog` and
# `from engine.factory import pagecursor as factory_pagecursor` among the engine.factory imports, and `datetime`
# (for _window's type) if the module does not import it.
# Shared options, after RUN_ID:
CURSOR = Field("cursor", "where the page starts: the `next` the page before answered; none: the first page", False)


def since_field(none: str) -> Field:
    """The window's start, as `ruler` and `logs` take it; `none` says what no start means to that read."""
    return Field("since", f"where the window starts: 30m, 24h, 7d, 2w, a date, or all; none: {none}", False)


UNTIL = Field("until", "where it ends, in the same forms; none: now", False)


def _window(p: Mapping[str, str]) -> tuple[datetime | None, datetime | None]:
    """The asked window (`since`, `until`) as factory_flow.since_window reads it; Refused when either is unreadable."""
    try:
        since = factory_flow.since_window(p.get("since") or "")  # none asked for: no start
        until = factory_flow.since_window(p["until"]) if p.get("until") else None
    except ValueError as e:
        raise Refused(str(e)) from None
    return since, until


# _ruler takes its window from _window (its ops.ruler call keeps its own except), and the `ruler` read's options
# become (P, since_field("every run"), UNTIL, Field("process", …)), the same words as today


# _per and _page replace _page where it is
def _per(p: Mapping[str, str]) -> int:
    """How many a page holds (`per`): a list page's own size (listview.Spec.per) when none is asked for."""
    try:
        per = int(p.get("per") or ui_list.Spec.per)
    except ValueError:
        raise Refused("per: a whole number") from None
    if per < 1:
        raise Refused("per: a whole number of at least 1")
    return per


def _page(p: Mapping[str, str]) -> tuple[int, int]:
    """Where the asked page starts and how many it holds (`per` items, page `page` from 1)."""
    per = _per(p)
    try:
        page = int(p.get("page") or 1)
    except ValueError:
        raise Refused("page: a whole number") from None
    if page < 1:
        raise Refused("page: a whole number of at least 1")
    return (page - 1) * per, per


# after _run
def _run_history(ctx: Ctx, p: Mapping[str, str]) -> Any:
    run_id, cursor, per = _need(p, "id")[0], (p.get("cursor") or "").strip(), _per(p)
    try:
        got = ctx.on_engine(lambda c: ops.run_history(c, ctx.settings, run_id, cursor, per))
    except (ops.OpError, factory_pagecursor.BadCursor) as e:
        raise Refused(str(e)) from None
    if got is None:
        raise Refused("no such run", 404, "not-found")
    return got


def _logs(ctx: Ctx, p: Mapping[str, str]) -> Any:
    """The logs a read asks for; only `run` asks the engine (which executions are the run's), so every other ask is
    answered while the engine is off."""
    run_id = (p.get("run") or "").strip()
    least = (p.get("level") or "").strip().lower() or None
    if least is not None and least not in factory_servicelog.LEVELS:
        raise Refused("level: one of " + ", ".join(factory_servicelog.LEVELS))
    since, until = _window(p)
    # the engine-side part is fetched here and handed to the one ops call, as _run does with its workflow's facts
    executions = ctx.on_engine(lambda c: ops.run_executions(c, run_id)) if run_id else None
    try:
        got = ops.logs(ctx.settings, service=(p.get("service") or "").strip(), run=run_id, executions=executions,
                       least=least, since=since, until=until, cursor=(p.get("cursor") or "").strip(), per=_per(p))
    except (ops.OpError, factory_pagecursor.BadCursor) as e:
        raise Refused(str(e)) from None
    if got is None:
        raise Refused("no such run", 404, "not-found")
    return got
```

```python
# engine/engine/api.py — in READS, `logs` after `deploy`, and `run-history` after `kept`
    Read(factory_servicelog.READ, "/engine/logs", "the engine's service logs (each build's worker, the Desk, the "
         "fleet agent), newest first, a page at a time: by service, by run, by time and by level", _logs,
         settings=("engine.toml:retention_days",), topic=factory_topics.ENGINE,
         options=(Field("service", "only this service's log: a name `services` lists, e.g. desk or worker-<build>; "
                                   "none: every one", False),
                  Field("run", "only the lines the run's Temporal executions wrote (asks the engine), e.g. "
                               f"{SAMPLE.run}", False),
                  Field("level", "the least level: " + ", ".join(factory_servicelog.LEVELS) + "; none: every line "
                                 "(a line written outside the log's format has no level and is answered at every "
                                 "level)", False),
                  since_field("the log's first line"), UNTIL,
                  CURSOR, PER),
         answer=said(ops.LOGS_KEYS),
         example=Example.of({"service": "desk", "level": "warning", "per": "50"})),
```

```python
    Read(ops.RUN_HISTORY, "/runs/{id}/history", "one run's Temporal history as Temporal holds it: each execution that "
         "drives it and their events (timers, signals, activity attempts, each failure whole), a page at a time",
         _run_history, settings=("engine.toml:retention_days",), topic=factory_topics.RUNS,
         options=(RUN_ID, CURSOR, PER),
         answer=said(ops.RUN_HISTORY_KEYS),
         example=Example.of({"id": SAMPLE.run, "per": "50"})),
```

`/runs/{id}/history` is placed before `/runs/{id}/kept/{seq}` in `READS`. The order does not decide this match:
`_pattern` turns `{id}` into `[^/]+`, so `/runs/{id}` cannot match `/runs/X/history`. Nothing else in the table
starts with `/runs/{id}/history`.

```python
# engine/tests/test_every_entry.py — World.records, after the engine's releases are made (`deployed` is known there);
# imports: `import logging` and `from engine.factory import servicelog`
        # the service logs: the world's own folder, never this machine's; one Desk record at the deploy's time (the
        # world's facts, no clock), as servicelog writes it
        self.patch(mock.patch.object(install, "log_dir", lambda: base / "logs"))
        desk = install.desk_log()
        desk.parent.mkdir(parents=True, exist_ok=True)
        desk.write_text(servicelog.Formatter().format(logging.makeLogRecord(
            {"name": "engine.desk", "levelno": logging.WARNING, "levelname": "WARNING", "msg": "a page failed",
             "created": deployed})) + "\n")
```

`base` is the World's `self.base` (in `records`, write `base = self.base` first if the name is not in scope).

## Principles

- principles.reuse: Reuses the read table (`Read`, `Field`, `Example`, `said`, `keys_of`). It reuses the existing
  `PER` option and `ui_list.Spec.per`, the ruler's window: its `since` and `until` options and their parsing
  (`factory_flow.since_window`), lifted into `since_field`, `UNTIL` and `_window`, which `ruler` and `logs` both use.
  It reuses `endings.redact`, and the search `run_woke` already ran (`FactoryRun` visibility, now
  `ops.run_executions`, one owner for both). It also reuses Temporal's own paging token, its loggers' context fields
  (`temporal_activity` and `temporal_workflow`), the SDK's `LogForwardingConfig` and `hostos.Service.log` as the
  file. It weighed extending `run`, `engine`, `stuck-runs` and `deploy`; the Technical Design's table says why each
  is kept. The new parts are a cursor module, because no read had a cursor (`kept`'s `next_offset` is one file's line
  number, and moving `kept` onto the cursor is left to Open Questions), and the format module, because no format
  exists: the worker's `basicConfig` is the only one, and the Desk and the agent write bare text.
- principles.a-flow: Both are reads, and no state changes. No flow, step or block is added, and the engine names no
  flow, step or task kind.
- principles.generic: Nothing names a project. Services come from the files on disk. The OS difference stays in
  `hostos` (launchd and systemd both append to `Service.log`), and the format is stdlib Python on both systems. The
  Temporal binding stays in `engine/logsetup.py`.
- principles.root-cause: The cause is that the services write lines with no structure, so no read could ask them by
  run, level or time. The fix is one format at every writer: logging records, prints, uncaught exceptions and the
  Temporal core. A new service is covered by construction: test 22 goes over every `hostos.Service` that
  `sfactory/engine.py` declares and fails until its argv runs through `SERVICE_MAIN` (the engine's services) or `FACTORY_SERVICE_MAIN` (the fleet agent).
- principles.simple: Each part traces to an ask or a criterion:
  - the format, for filtering by level, time and run;
  - the print redirect and the core forwarding, for one format;
  - the cursor, for "paged, never cut";
  - the executions owner, for "by run" and the history;
  - the payload decoding, because history payloads are zlib-wrapped and cannot be read otherwise.

  Left out: a Desk page, a history `kind` filter, resuming an open execution's tail, and a `services` read of its
  own.
- principles.prior-art: systemd's journal (`journalctl -u UNIT --since --until -p PRIORITY --after-cursor`) gives
  the options: service, window, least level, cursor paging. Left: its binary store, because the file is kept.
  Celery's `worker_redirect_stdouts` gives the redirect of prints into records. Its one level for both streams
  (WARNING by default) is left: a stream is not a level, so prints are INFO and a warning logs at its level.
  Slack's and Stripe's cursor pagination give the opaque `cursor`/`next`. `temporal workflow show --output json` and the Temporal UI's codec server give events
  in protojson with payloads decoded. Kubernetes `kubectl logs --since` gives relative windows, which the table
  already speaks (`30m`, `24h`).
- principles.scales: A new build's log is a new file that `service_logs` finds. A run with a hundred executions or
  a history of thousands of events is paged. A hundred logs are merged lazily. No list is typed in code, except
  `LEVELS`, which are Python's own level names.
- principles.a-setting: No new setting. The page size is the existing `per`, with `ui_list.Spec.per` as its default.
  The written level stays INFO, as today. `retention_days` is shown by name (`settings=`).
- principles.one-owner: `servicelog` owns the line format (writer and reader). `install.service_logs` owns which
  logs exist. `ops.run_executions` owns which executions are a run's, and `ops._why_none_held` why there are none.
  Each read's name is typed once (`servicelog.READ`, `ops.RUN_HISTORY`), and its `Read` entry and its cursor both
  take it from there. The window's options and parsing are `api`'s `since_field`, `UNTIL` and `_window`. Temporal
  owns the history (no copy).
  `pagecursor` owns the cursor's encoding. `endings.redact` owns redaction. The `deploy` read keeps the deployer's
  log.
- principles.one-pattern: No page. The Desk serves both through its API.
- principles.decision-first: No report or page for a person. The answers are data for agents and scripts, each key
  described in the table.
- principles.no-magic-values:
  - Paging follows state: Temporal's token, byte offsets, and the end of the last record.
  - An empty history page is asked on only while Temporal gives a token.
  - The `since` of a read by run is derived from the first execution's start.
  - The page size is the caller's `per`, with the list page's existing default.
  - The block reader uses `mmap`, so no buffer size is chosen.
  - Lines are never capped or counted away.
  - A print's level is not taken from its stream: prints are INFO, and a line that is a warning or an error states
    its level where it is written.
  - `says` for a run Temporal lists none of follows the run log's facts (its `workflow`, its `ended` against
    `retention_days`), not a guess.
  - Tests never sleep on a chosen time. They wait for the workflow's end (`handle.result()`), then for the state the
    reads depend on: visibility listing the run's executions closed, polled by the bounded wait `until` of
    `test_flow_engine.py`'s `EngineCase`, which fails with a named message. The expected event counts come from
    Temporal's own history (`fetch_history`), not visibility's row. The fixture's timer is 1 ms, the shortest
    Temporal takes, so the test runs on the event of its firing.
- principles.code-over-agent: No agent step or skill. Agents call the reads in place of `tail` and `temporal`.

## Constraints & Verification

- **Names.** Use these names, in these places:
  - reads `logs` and `run-history`, at paths `/engine/logs` and `/runs/{id}/history`;
  - the option `cursor` and the answer key `next`, in both reads;
  - modules `sfactory/servicelog.py`, `sfactory/pagecursor.py`, `engine/logsetup.py` and `engine/history.py`;
  - `ops.run_executions`, `ops.run_history` and `ops.logs`;
  - `install.service_logs`, `install.desk_log` and `install.agent_log`.
- **Imports.** The engine takes sfactory modules through `engine.factory` (`from engine.factory import servicelog
  as factory_servicelog`), never `import sfactory…`. `servicelog` and `pagecursor` import no third-party module.
  `history` never imports `ops`: `ops` imports `history`.
- **Layers.** `api` handlers parse, call `ops`, and map `OpError` and `BadCursor` to 400 and `None` to 404. A
  handler may fetch the engine-side part through `ctx.on_engine` and pass it into one `ops` call, as `_run` does
  (`_logs` fetches `ops.run_executions` only when `run` is asked, so the rest answers with the engine off); every
  other composition is `ops`'s. `servicelog` reads files and never Temporal. `history` talks to Temporal through the client it is
  given.
- **Errors.** Each case answers as follows:

  | Case | Answer |
  |---|---|
  | Unknown option | 400 `unknown-option` (the table's own check). |
  | `level` not one of `LEVELS` | 400, listing the levels. |
| `level` not one of `LEVELS`, with `run` | The same 400, before the engine is asked (`servicelog.level_asked`): `run` never hides it. |
  | `service` not one the machine has | 400, listing the services there, or saying none has written a log. |
  | `since` or `until` unreadable | 400, with `since_window`'s message. |
  | `per` not a whole number of at least 1 | 400. |
  | `cursor` that is not this read's, or is malformed | 400 ("give the `next` its page answered"). |
  | A history cursor naming an execution Temporal no longer holds | 400 ("read the history from its start"). |
  | A run neither Temporal nor the run log knows (either read) | 404 `not-found`. |
  | A run the run log knows and Temporal lists none of (either read) | 200, no event or line, `says` from `_why_none_held`. |
  | `logs` on a machine where no service has written a log | 200: `lines` `[]`, `next` null, `services` `[]`. |
  | `run-history` with the engine down | 503 `engine-down` (`ctx.on_engine`). |
  | `logs` with `run` and the engine down | 503 `engine-down`. |
  | `logs` without `run` and the engine down | Answers from the files. |

- **Do not:**
  - copy history or log lines into any store, reading or cache;
  - cut a line, or cap a page by anything but `per`;
  - parse the old free-text worker format as a second format;
  - read `deploys/` from `logs`;
  - add a Desk page;
  - change `hostos`: the service managers keep appending stdout and stderr to `Service.log`.
- **Concurrency.** `_Printed` holds a lock only while it splits the buffered text. It logs outside the lock, and a
  write re-entered on the same thread goes to the real stream.
- **Service argv.** No code under `engine/engine/desk/` or in `engine/engine/worker.py` starts or configures
  logging. The Desk's and the worker's logging start only in `engine.logsetup`, reached through
  `install.engine_argv`. The Desk's changes are its failure lines' call sites alone, each logging through
  `logging.getLogger("engine.desk")` at its level with the words it prints today.
- **The test World** must patch `install.log_dir`, so that no test reads this machine's own logs.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `test_a_record_is_one_json_line_with_its_time_level_logger_and_traceback` | `tests/test_servicelog.py` | unit | A record made with `logging.makeLogRecord` at a fixed `created` and `exc_info` formats to one line. Its `ts` is that instant in UTC, its `level` is lowercase, and its `exception` holds the traceback. |
| 2 | `test_the_context_adds_its_temporal_work_and_leaves_empty_keys_out` | `tests/test_servicelog.py` | unit | A context that answers workflow, execution and attempt puts them on the line; one answering `None` adds no key. |
| 3 | `test_what_a_service_prints_becomes_a_record_per_line` | `tests/test_servicelog.py` | unit | `_Printed` over a logger with a `handler` on a `StringIO`: "a\nb" then "c\n" gives two records, `a` and `bc`, at the level given (the held `b` joins the next write). "d" then `flush()` gives the record `d`. A blank line gives none. |
| 4 | `test_newest_first_across_logs_by_time` | `tests/test_servicelog.py` | unit | Two log files with interleaved fixed times are answered in descending time order, each line with its service's name. |
| 5 | `test_every_record_is_reached_once_page_by_page` | `tests/test_servicelog.py` | unit | Seven records over two files with `per=3`: following `next` gives 3, 3 and 1 records, with no repeat and none missing, and the last `next` is `None`. Lines appended after the first page do not appear on later pages. A second walk: after its first page, a third log file is made and one of the two is deleted, and `next` is followed with a mapping that holds the new file and not the deleted one. The new file's records never appear, the deleted log's records stop, and no error is raised. |
| 6 | `test_level_window_and_execution_narrow_the_records` | `tests/test_servicelog.py` | unit | `least="warning"` leaves out info records and keeps a line outside the format. `since`/`until` keep only records in the window and leave out records with no time. `executions` keeps only those records. |
| 7 | `test_lines_outside_the_format_are_one_record_at_the_time_before_them` | `tests/test_servicelog.py` | unit | Two raw lines (one with ANSI codes) after a record are one record, with that record's `ts`, `level` None and the codes gone. Raw lines at the file's start have `ts` None. |
| 8 | `test_a_line_still_being_written_is_left_for_a_later_read` | `tests/test_servicelog.py` | unit | A file whose last line has no newline: that line is not answered. |
| 9 | `test_a_cursor_is_refused_when_no_read_wrote_it` | `tests/test_servicelog.py` | unit | `pagecursor.decode` of fixed inputs raises `BadCursor`: `"not-a-cursor"`, `"MTIz"` (valid base64 of a JSON number, not an object), a real cursor with its last four characters cut off, and another read's cursor; `encode` then `decode` gives the position back. |
| 10 | `test_every_service_log_is_listed_by_its_service` | `tests/test_engine_install.py` | unit | With `log_dir` and the state folder in a temp dir: `desk.log`, `worker-b1.log` live and `worker-b0.log` retired are listed as `desk`, `worker-b1` and `worker-b0`. `agent` is absent (it has no file). `desk_service().log == desk_log()`. |
| 11 | `test_a_runs_history_holds_its_timer_and_its_failed_attempt` | `engine/tests/test_run_reads.py` | integration | The details follow this table. |
| 12 | `test_a_runs_history_is_paged_and_reaches_every_event_once` | `engine/tests/test_run_reads.py` | integration | The same run, whose two executions `executions` lists oldest first, read with `per=3`, following `next`. Each execution's events' `eventId`s (protojson writes int64 as strings, so compare `int(...)`) are 1…N_i once each and in order, N_i being the event count of that execution's `fetch_history()` (Temporal's own, not visibility's row). The pages move to the second execution when the first ends, and the last `next` is `None`. |
| 13 | `test_a_line_written_in_the_run_is_returned_when_asked_by_its_run` | `engine/tests/test_run_reads.py` | integration | The details follow this table. |
| 14 | `test_a_run_no_one_knows_is_not_found_and_the_engine_down_is_said` | `engine/tests/test_run_reads.py` | integration | `run-history` of an unknown run answers 404 `not-found`. With a `Ctx` whose `on_engine` raises `api.engine_down(...)`, `run-history` and `logs` with `run` answer 503, and `logs` without `run` answers. |
| 15 | `test_a_failure_comes_whole_decoded_and_redacted` | `engine/tests/test_run_reads.py` | unit | The test builds a `HistoryEvent` of type `ACTIVITY_TASK_FAILED` with no server. Its `Failure` has message `"/home/pat/repo failed: token=abc123"`, a stack trace, a `cause`, and `application_failure_info` (type `FixtureFailed`, `details` = `await data_converter().encode([{"kind": "fixture"}])`). `history.event_json(event, data_converter(), "/home/pat")` answers `failure.message == "~/repo failed: token=" + endings.HIDDEN`, keeps `failure.cause.message`, and gives `applicationFailureInfo.details.payloads[0] == {"kind": "fixture"}`. A payload of an encoding no converter reads (`metadata.encoding` `binary/unknown`) is answered as Temporal holds it. |
| 16 | `test_the_engines_services_run_through_their_logging` | `tests/test_engine_install.py` | unit | `worker_service(...).argv` is `[python, "-m", "engine.logsetup", "engine.worker", "--build-id", build]` and `desk_service(...).argv` is `[python, "-m", "engine.logsetup", "engine.desk"]`. Both are rendered so by launchd and systemd (the existing argv assertions, changed). |
| 17 | `test_a_module_run_as_a_service_writes_the_format` | `engine/tests/test_run_reads.py` | integration | A subprocess `[sys.executable, "-m", "engine.logsetup", "tests.servicefixture", "said"]`, run in `engine/`, exits 1 (its uncaught exception). `start()` runs whole in it: the Runtime with core forwarding is made, and the format is written. Each line of its stderr is a JSON record, and the records are: logger `stdout`, level `info`, message `said` (the module ran, with its argv); logger `stderr`, level `info` (a stream is not a level); logger `fixture`, level `warning`; logger `uncaught`, level `critical`, with an `exception` naming `RuntimeError`. That the core's own lines reach `temporalio.core` is proven by reading `start`: the core emits no line a test can trigger on demand. |
| 18 | `test_every_read_example_answers_with_the_keys_it_describes` (existing) | `engine/tests/test_every_entry.py` | integration | Unchanged test. It now holds `logs`, answered from the World's Desk record, and `run-history`, where the World's run has no workflow: `executions` is `[]` and `says` is "it started no workflow". It also holds both to every rule of the table: topic, options, example and unknown option. |
| 19 | `test_every_read_and_action_is_listed_under_its_topic` (existing) | `engine/tests/test_help.py` | unit | Unchanged test: `logs` appears under `factory engine`, `run-history` under `factory runs`, and neither under another topic. The guess `factory engine log` offers `logs` (the existing "log" test). |
| 20 | `test_logs_redacts_its_text_and_says_each_logs_size_and_time` | `engine/tests/test_run_reads.py` | unit | A Desk log in a patched state folder holds one record whose `message` and `exception` contain `str(Path.home()) + "/repo"` and `token=abc123`; its mtime is set with `os.utime` to a fixed instant. `ops.logs` answers `~/repo` and `token=` + `endings.HIDDEN` in both fields, and `services` gives `desk` with `bytes == len(content)` and `written` that instant in ISO UTC, to the second. |
| 21 | `test_each_refused_ask_answers_as_the_errors_table_says` | `engine/tests/test_run_reads.py` | integration | One `subTest` per row of the Errors table, each through `api.run` with the bad input, asserting the status, the code and the words promised: `level` not in `LEVELS`; an unknown `service`, and any `service` with no log at all (`none: no service has written a log here`); an unreadable `since` and `until`; `per` of `0` and `x`; a malformed cursor and the other read's cursor, to each read; a `run-history` cursor naming an execution the fixture run does not have; `logs` with an unknown `run` (404); the empty machine (`lines == []`, `next is None`, `services == []`). Two runs the run log knows, with a `workflow` no execution carries, give `says` from `_why_none_held` to both reads: one ended longer than `retention_days` ago (retention passed), one ended now (Temporal lists none carrying it). The rows that ask Temporal run on test 11's dev server; the others use a `Ctx` whose `on_engine` fails the test if called. |
| 22 | `test_every_service_writes_the_format` | `tests/test_engine_install.py` | unit | Goes over every function of `sfactory/engine.py` whose return annotation is `hostos.Service`, so a new one is found with no list to edit. Each service's argv runs through `SERVICE_MAIN` (`argv[1:3] == ["-m", SERVICE_MAIN]`), or its label is in the test's map of services that set up their own logging, whose check runs: the fleet agent's loop, run with `report_once` raising `Rejected`, leaves the root logger with one handler whose formatter is a `servicelog.Formatter` (`sys.stdout`, `sys.stderr`, the hooks and the root handlers restored at cleanup). A service that reaches neither fails with its label. |
| 23 | `test_a_records_temporal_context_is_read_from_what_temporal_put_on_it` | `engine/tests/test_run_reads.py` | unit | `logsetup.temporal_context` of a record made with `logging.makeLogRecord` carrying `temporal_workflow` (`workflow_id`, `run_id`) answers its workflow and execution; one carrying `temporal_activity` answers workflow, execution, activity and attempt; a plain record outside any activity answers `None`. |

**Test 11 in detail.** It runs on a dev server (`engine/tests/devserver.local_env(search_attributes=attributes.KEYS,
namespace=NAMESPACE, data_converter=data_converter())`) with a `Worker` running a fixture workflow
`FixtureRun`. The test class is an `EngineCase` (`test_flow_engine.py`), for its bounded wait `until`. `FixtureRun`
takes one flag, `second`, and has these parts:

- the first execution (`second` false): `workflow.sleep(timedelta(milliseconds=1))`, then
  `workflow.continue_as_new(True, search_attributes=workflow.info().typed_search_attributes)`, so the second
  execution carries the same `FactoryRun`;
- the second execution: an activity `fixture_fails`. It logs a warning through `activity.logger` and an error
  through `logging.getLogger("fixture")`, then raises `ApplicationError("the fixture step gave up", {"kind":
  "fixture"}, type="FixtureFailed", non_retryable=True)`;
- it catches the `ActivityError` and returns.

The workflow is started with `search_attributes=TypedSearchAttributes([SearchAttributePair(attributes.RUN,
run_id)])`, and the test awaits `handle.result()`, which follows the continued run. It then waits on visibility's own
state, which is what the reads read: `until` polls `ops.run_executions(client, run_id)` until it lists two
executions, `CONTINUED_AS_NEW` then `COMPLETED`, and fails with a named message otherwise. It then calls
`api.run(READS["run-history"], ctx, {"id": run_id})` in a thread (`asyncio.to_thread`), with `ctx.on_engine` running
on the test's loop (`asyncio.run_coroutine_threadsafe(op(client), loop).result()`), and follows `next`. The answers
must have:

- two executions, oldest first, the first `CONTINUED_AS_NEW` and the second `COMPLETED`;
- in the first execution's events, `EVENT_TYPE_TIMER_STARTED` and `EVENT_TYPE_TIMER_FIRED`;
- in the second's, an `EVENT_TYPE_ACTIVITY_TASK_FAILED` whose `failure.message` is the message and whose
  `failure.applicationFailureInfo` has `type` `FixtureFailed`, `nonRetryable` true and
  `details.payloads[0] == {"kind": "fixture"}`;
- a `failure.stackTrace` that is not empty.

**Test 13 in detail.** It uses the same fixture run. While the worker runs, a `servicelog.handler(file,
logsetup.temporal_context)` is on the root logger and the root level is INFO, writing to `worker-fixture.log` in a
patched `install.log_dir`. `activity.logger.activity_info_on_message` is set to False, as `logsetup.start` sets it.
All three are restored at cleanup. `FACTORY_RUNS_DB` and `FACTORY_ENGINE_STATE` are patched to temp paths. After
`start_workflow` and before awaiting `result()`, the test logs an error through `logging.getLogger("fixture")`
outside any activity, so it is written after the first execution started and only the execution filter can leave it
out. After the visibility wait of test 11, `logs` with `run` answers two records:

- the activity logger's warning, with `execution` the second execution's (the one `run_executions` lists second),
  `activity == "fixture_fails"`, `attempt == 1`, and a message with no activity info appended to it;
- the plain logger's error, which has the same execution.

The record logged outside any activity is not in it, but is in `logs` without `run`. `level=error` with `run` keeps
exactly the plain logger's error.

**Fixtures reused:**

- `engine/tests/devserver.local_env`;
- `EngineCase` and its `until` (`engine/tests/test_flow_engine.py`);
- `factory_runtime.temporal.converter.data_converter`;
- the World of `test_every_entry.py`;
- `tests/test_engine_install.py`'s temp-folder patches of `install` paths.

## Looks

The Desk's code changes only at its failure lines' call sites (they log through `logging`), and no page draws
anything new. The look proves that the Desk, started through `engine.logsetup`, still serves and draws a page.

```toml
[[look]]
id = "desk-still-draws"
page = "/design"
```

## Implementation Checklist

1. [x] Create `plugins/factory/sfactory/pagecursor.py` as the Code Examples show.
2. [x] Create `plugins/factory/sfactory/servicelog.py` as shown (`Line`, `Page`, `Formatter`, `handler`, `_Printed`,
   `setup`, `read` and its helpers).
3. [x] Modify `plugins/factory/sfactory/engine.py`:
   - add `desk_log`, `agent_log` and `service_logs`;
   - change `desk_service` and `agent_service` to take their logs from the first two;
   - add `SERVICE_MAIN` and `engine_argv`, and build the argv of `worker_service` and `desk_service` with it.
4. [x] Modify `plugins/factory/sfactory/agent.py`: import `logging`, add `LOG`, and log its two failure lines through `LOG` at their
   level, with the same words.
5. [x] Modify `engine/engine/factory.py`: add `pagecursor` and `servicelog` to the `from sfactory import apidoc, …` line.
6. [x] Create `engine/engine/logsetup.py` as shown (`temporal_context`, `start`, `main`).
7. [x] Modify `engine/engine/desk/__main__.py` and `engine/engine/desk/server.py`: add `LOG =
   logging.getLogger("engine.desk")` and log each failure line the Code Examples list through it at its level, with
   the words it prints today; leave `serving on` and `stopping; waiting` as prints.
8. [x] Create `engine/engine/history.py` as shown (`Execution`, `page`, `event_json` and its helpers).
9. [x] Modify `engine/engine/ops.py`:
    - add the imports (`base64`, `dataclasses`, `timedelta`, `history`, `factory_pagecursor`, `factory_servicelog`);
    - add `run_executions` and make `run_woke` use it;
    - add `RUN_HISTORY`, `_why_none_held`, `RUN_HISTORY_KEYS`, `run_history`, `LOGS_KEYS` and `logs` after
      `kept_text`.
10. [x] Modify `engine/engine/api.py`:
    - import `factory_servicelog` and `factory_pagecursor`;
    - add `CURSOR`, `since_field`, `UNTIL` and `_window`, and make `_ruler` and the `ruler` read's options use them;
    - add `_per` and make `_page` use it;
    - add `_run_history` and `_logs`;
    - add the `logs` read (named `factory_servicelog.READ`) after `deploy` and the `run-history` read (named
      `ops.RUN_HISTORY`) after `kept`.
11. [x] Modify `engine/tests/test_every_entry.py`: in `World.records`, patch `install.log_dir` and write the Desk record.
12. [x] Create `tests/test_servicelog.py` with tests 1–9.
13. [x] Modify `tests/test_engine_install.py` with tests 10, 16 and 22, and change its Desk and worker argv assertions
    (lines 273, 281, 954, 995) to name `engine.logsetup` before the module.
14. [x] Create `engine/tests/servicefixture.py`: it prints its first argument to stdout and a line to stderr, logs a
    warning through `logging.getLogger("fixture")`, then raises `RuntimeError`.
15. [x] Create `engine/tests/test_run_reads.py` with tests 11–15, 17, 20, 21 and 23, the fixture workflow and its
    activity.
16. [x] Modify `docs/designs/engine.md`: replace its list of log paths with a "Service logs" paragraph. It says:
    - the one format, and that every service writes it (the services run through `engine.logsetup` or `sfactory.servicelog`);
    - where each log is (`install.service_logs`);
    - that `factory engine get /engine/logs` and `factory engine get /runs/ID/history` read them.
17. [x] Run the tests named in Testing Approach, and those of the code they change, and fix what they report:
    - `pants test tests/test_servicelog.py tests/test_engine_install.py tests/test_fleet.py`;
    - `(cd engine && python -m unittest tests.test_run_reads tests.test_every_entry tests.test_help tests.test_step_waits tests.test_flow_engine tests.test_desk)`;
    - `(cd engine && python -m mypy engine)`.

## Acceptance Criteria

- [x] `engine/engine/api.py` declares the read `logs` at `/engine/logs` under the topic `engine`. Its options are
  `service`, `run`, `level`, `since`, `until`, `cursor` and `per`, its answer `said(ops.LOGS_KEYS)`, and it has one
  example. `test_every_entry` passes for it.
- [x] `engine/engine/api.py` declares the read `run-history` at `/runs/{id}/history` under the topic `runs`. Its
  options are `id`, `cursor` and `per`, its answer `said(ops.RUN_HISTORY_KEYS)`, and it has one example.
  `test_every_entry` passes for it.
- [x] A line a fixture worker writes inside a run's activity is answered by `logs` with `run=` that run, with its
  execution, activity and attempt, and no activity info appended to its message. A line written outside the run is
  not (test 13). A record's Temporal context is read from what Temporal's loggers put on it (test 23).
- [x] A fixture run's `run-history` lists both its executions, oldest first, and holds its timer (`TIMER_STARTED`,
  `TIMER_FIRED`) and its failed attempt. The failure comes whole: message, stack trace, type, `nonRetryable`, and
  decoded details (test 11).
- [x] Both reads are paged by `cursor`/`next` and `per`, and reach every record or event once with none cut, the
  history across a continued-as-new execution too (tests 5, 12). No read keeps a copy of either: `ops.logs` reads
  the files and `ops.run_history` reads Temporal (reading `ops.py`).
- [x] `factory engine` lists `logs` and `factory runs` lists `run-history`, each under its own topic only
  (`test_help`).
- [x] The worker, the Desk and the fleet agent write every record, print and uncaught exception as one JSON line
  (`servicelog.Formatter`): prints at INFO under `stdout` or `stderr`, an uncaught exception CRITICAL with its
  traceback (tests 1–3, 17). The worker's and the Desk's services run through `engine.logsetup`
  (`install.engine_argv`), which also forwards the Temporal core's lines into the format (tests 16, 17; the
  forwarding by reading `start`), and every service the install declares reaches the format (test 22). No code
  under `engine/engine/desk/` starts logging (reading the diff).
- [ ] The Desk's design page still draws, with no console error, after its failure lines log through `logging`
  (look:desk-still-draws).
- [x] `logs` without `run` answers while the engine is off. `logs` with `run`, and `run-history`, answer 503
  `engine-down` then (test 14).
- [x] Every refused ask answers as the Errors table says, and a run Temporal lists none of gets `says` from the run
  log's facts, the same in both reads (test 21).
- [x] The `message` and `exception` of each `logs` line, and every string of `run-history`, have passed
  `endings.redact` (tests 15, 20). `logs`'s `services` gives each log's size and last write (test 20).
- [x] `ops.run_woke` finds a run's executions through `ops.run_executions`, the one owner (reading `ops.py`;
  `test_step_waits` and `test_flow_engine` pass).

## Open Questions

- [x] Extend an existing read, or add new ones? Decided: two new reads. `run` stays one composed view and gets a
  sub-resource (`/runs/{id}/history`). `engine`, `stuck-runs` and `deploy` each answer another question (the table
  in Technical Design).
- [x] The deployer's log: the ask lists it among those no read returns, but the `deploy` read already answers it
  whole (`log`). Recommended and taken: `deploy` stays its one owner, and `logs` does not read `deploys/`, because
  a second read of the same file would be a second owner.
- [ ] Split into two tasks (`logs` with the format; `run-history`)? Recommended: keep one. They share the cursor,
  `ops.run_executions` and `ops._why_none_held`, and together they are the Files table's rows. If it must split:
  first `run-history` with `pagecursor`, `run_executions` and `_why_none_held`, then `logs` with the format on top
  of them.
- [x] Move `kept` onto `pagecursor` and `per` in this change? Taken in the build (the review's bar asked): `kept`
  stays on `offset`/`limit`, and this is not a state it waits to leave, so the Decisions row's "until it moves onto
  the cursor" no longer holds. A cursor is for a position the reader cannot name: lines that shift as a log is
  appended, or Temporal's opaque page token. A kept file is written once, when its step ends, and never changes, so a
  line number is a stable position that a person or an agent can name ("read from line 120"), and its default is
  the whole file. No open task changes `kept`. If the owner wants one paging for every read, that is a task about
  the table's paging, filed with the owner's agreement, not a part of this one.
- [ ] `logs` with `run` while the engine is down: refuse, or fall back to the run log's `workflow` id? Recommended:
  refuse with 503 `engine-down`. Only Temporal knows every execution of a run (continued as new, children,
  take-overs), and the run log keeps only the latest workflow, so a fallback would answer some of a run's lines as
  if they were all of them. Asking by `service` and `since` still works then.
- [ ] A coalesced workflow (`…/one`) that continues as new inherits the last run's `FactoryRun` until it records its
  next run. Its idle passes' few lines are listed under that earlier run. Recommended: accept it here. The fix
  belongs to the flow (unset `RUN` when it continues as new with no run), and that is its own task if it proves to
  matter.
- [ ] Which level the services write: INFO as today, or a setting? Recommended: INFO, unchanged. No case asks for
  DEBUG records, and the read's `level` filters what is written. A setting would be added when a case does.
- [ ] A Desk page for either read (a run page's "history" tab, a logs page)? Recommended: not in this task. The Desk
  serves both through its API (rule 12), and a page is its own design with a look.
- [x] The efficiency scout (the weekly efficiency flow's task,
  [#927](https://github.com/slavabro/solo/issues/927), already landed) reports any direct read of `log_dir()` or use
  of `temporal` as "a read the CLI lacks". Once these reads exist, they are reads around an existing read. Taken in
  the build (the review's bar asked): the report's heading and the finding's fix (`sfactory/efficiency.py`, not in
  the Files table) now say a direct read is a read the CLI lacks or one the session was not sent to, and its fix is
  the skill or CLAUDE.md line that sends the agent to the read `factory find WORDS` finds, else a new read. Naming
  the exact read for each source is folded into
  [#930 (the hook refuses a direct read where a read answers for it)](https://github.com/slavabro/solo/issues/930),
  open now: its first ask is that each read of the list says which store or source it answers for, which is where
  the scout takes the read's name from, rather than a typed list here.
- [ ] Payloads decoded, or left as Temporal holds them (base64, zlib)? Recommended and taken: decoded by the
  engine's own converter, with an unreadable one left as it is. The Temporal UI does the same through a codec
  server, and an agent cannot read zlib-wrapped base64.
- [x] The window's helper is named `_window` in the Code Examples, but `api.py` already has a `_window` (the `days`
  option, used by `flow`, `costs` and the ending measure). Taken in the build: the new helper is `_since_until`, with
  the body, words and callers (`_ruler`, `_logs`) the design gives; the `days` one is left as it is.
- [x] A `run-history` page can hold more than `per` events: Temporal's `maximum_page_size` pages by whole event
  batches (asked 3, the dev server answers 5). Taken in the build: the read follows Temporal's own paging, as the
  design says, and cuts nothing; `history.page`'s docstring says so instead of "at most `per`", and test 12 asserts
  that the history came in more pages than executions rather than a page's size.
- [x] Test 13 says `logs` with `run` answers two records. The SDK writes a third in the run: its own "Completing
  activity as failed" warning (`temporalio.activity`, with the same execution). Taken in the build: test 13 asserts
  the two fixture records with their context, that every answered line is the second execution's, and that the line
  written outside the run is absent; `level=error` still answers exactly the plain logger's error.
- [x] Test 19 (`engine/tests/test_help.py`, not in the Files table) held that the guess `log` shows every entry whose
  sentence says "log", on the premise that `log` names nothing. With the `logs` read it names one, and
  `cliparse.nearest`'s rule (a guess that is a name shows those named it, and no more, as for `runs`) shows `logs`
  alone, which is what this design says it offers. Taken in the build: that check now asserts the design's line
  (`log` offers `logs`, and only items named the word); the rule it came from ("backlog never hides what says log")
  stays proven by `tests/test_clihelp.py` on fixtures.
- [x] `servicelog.setup` run twice in one process (a test running the agent's loop twice, as
  `engine/tests/test_fleet.py` does) wrapped stderr twice, so each record was written inside another. Taken in the
  build: `setup` writes to the real output under its own redirect, never through it.
- [x] The fleet agent's logging (the review's bar asked that running as a service be the one way a process gets
  the format). Taken in the build, superseding the Decisions row's "calls `servicelog.setup()` at its loop's start":
  its service's argv runs `factory fleet agent` through `sfactory.servicelog` (`install.factory_argv`:
  `plugins/factory/launch sfactory.servicelog sfactory fleet agent`, as `engine.logsetup` runs an engine service),
  so `agent.py` starts no logging and `factory fleet agent` run by hand writes to its terminal. Test 22 then checks
  every service's argv alone, with no map of exceptions.
- [x] The worker's `logging.basicConfig` (the Constraints say no code in `worker.py` starts or configures logging).
  Taken in the build: it stays as the terminal's text when the worker is run by hand, with its level taken from
  `servicelog.WRITTEN`, the one owner of the level written. As a service it does nothing (`engine.logsetup` has set
  the root handler first), so the service's logging is still started only in `engine.logsetup`.
- [x] Two messages send a person to a service's log file: a failed deploy's "its worker stopped", and the Desk's
  500. After this change the file holds JSON. Taken in the build (the review's bar asked): each names the read that
  answers it readably, worded by `servicelog.asked` (`factory engine get /engine/logs service=… level=…`, the read's
  path owned beside its name in `servicelog.READ_PATH`); the deploy's message keeps the file's path.
- [x] `since` and `until` refused in the CLI's words (`--since: …` for either). Taken in the build: `_since_until`
  refuses each in its own option's name (`until: 'x' is none of 30m, 24h, 7d, 2w, a date as 2026-11-01, or all`).
  The parser owns the words and the forms (`efficiency.SINCE_FORMS`, `flow.window_forms`) and names no option; each
  face (the API, `factory sdlc ruler`, the efficiency scan) puts its own option's name in front. A `level` is
  refused before the engine is asked (`servicelog.level_asked`), so `run=` does not hide it.
- [x] Test 17 runs `tests.servicefixture` by name in a child process, which no import names, so Pants would leave it
  out of the test's sandbox. Taken in the build: `engine/BUILD` (not in the Files table) declares it for
  `tests/test_run_reads.py`, as it does `engine/desk/__main__.py` for `tests/test_desk.py`.
