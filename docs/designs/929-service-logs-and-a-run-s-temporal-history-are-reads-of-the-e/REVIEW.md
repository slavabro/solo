# Review: #929 — Service logs and a run's Temporal history are reads of the engine's list

**Design:** [design.md](design.md)

## What This Does

Agents debugging the engine can ask it for its service logs and for a run's Temporal history. Today they run `tail`
on log files or the `temporal` CLI.

- A new `logs` read returns the log lines of the worker, the Desk and the fleet agent, newest first. An agent can
  ask by service, by run, by time window (`30m`, `24h`, a date) and by least level.
- A new `run-history` read returns one run's Temporal events as Temporal holds them: timers, signals, and activity
  attempts with each failure in full (message, stack trace, type, cause, the recorded ending). It is read from
  Temporal each time, and no copy is kept.
- Both are paged by a cursor: each page's `next` leads to the one after it, so no line or event is ever cut. Both
  work the same from the CLI (`factory engine get /engine/logs run=…`), the HTTP API and the Desk's API.
- The groundwork is one log line format for every service: one JSON record per line, carrying its time, its level
  and the Temporal work it was written in. Prints, crashes and the Temporal core's own messages are written in that
  format too. Without it, no one could ask the logs "which lines belong to this run" or "only warnings and worse".

## Data Changes

- The service log files (`desk.log`, `agent.log`, `worker-<build>.log`)
  New lines are JSON records in place of free text. Nothing is rewritten and there is no migration. Each deploy
  starts a new worker log in the new format. Older lines are still answered, marked as written outside the format,
  with no level and the time of the record before them. Retired logs age out as they do today.

## New Files, Modified Files, Deleted Files and Totals

## New Files

- `plugins/factory/sfactory/pagecursor.py`
  The one opaque cursor of a paged read: `encode(of, position)` and `decode(cursor, of)`. A cursor another read wrote, or one typed by hand, is refused in the caller's words.
- `plugins/factory/sfactory/servicelog.py`
  Owns the service log's one line format. The writer: `Formatter`, `handler`, `setup`, and prints turned into records. The reader: `read` pages records newest first across logs, by level, time window and Temporal execution.
- `engine/engine/logsetup.py`
  How an engine service runs (`python -m engine.logsetup MODULE ARG…`): it starts the format, with each record's Temporal work as fields and the Temporal core's lines forwarded into it, then runs MODULE as `python -m MODULE ARG…` would. The worker's and the Desk's own code is unchanged.
- `engine/engine/history.py`
  A Temporal execution as a read names it (`Execution`). Also one page of an execution's history, and an event in Temporal's JSON form with its payloads decoded and its text redacted.
- `engine/tests/test_run_reads.py`
  Both reads on a fixture engine: a fixture workflow with a timer and a failed activity, a worker whose records are written in the format, and `event_json` on a kept history.
- `tests/test_servicelog.py`
  The format and the reader: one JSON record per line, prints as records, newest first, level, window and execution, paging that reaches every record once, lines outside the format, and cursors.

## Modified Files

- `plugins/factory/sfactory/engine.py`
  `desk_log()`, `agent_log()` and `service_logs()`: every service log on the machine, by its service's name. `desk_service` and `agent_service` take their log from the first two. `engine_argv()`: the worker's and the Desk's services run their module through `engine.logsetup`, which starts their logging first.
- `plugins/factory/sfactory/agent.py`
  The fleet agent's loop starts with `servicelog.setup()`, so its lines are records in the format.
- `engine/engine/factory.py`
  Re-exports `pagecursor` and `servicelog` to the engine, as it does every other sfactory module.
- `engine/engine/ops.py`
  `run_executions`, the one owner of which executions drive a run (`run_woke` now uses it). Adds `run_history` and `logs`, with `RUN_HISTORY_KEYS` and `LOGS_KEYS`.
- `engine/engine/api.py`
  The `logs` and `run-history` reads, with their options, answer keys and examples. Adds the handlers `_logs` and `_run_history`, the `_per` helper (which `_page` now uses), and `CURSOR`.
- `engine/tests/test_every_entry.py`
  The World writes one Desk record for the `logs` example, and points `log_dir` at its own folder so the test never reads this machine's logs.
- `tests/test_engine_install.py`
  `service_logs` lists the Desk's, the agent's and each build's worker log, a retired build's too, and never a service with no file. The Desk's and the worker's argv assertions (launchd, systemd) name `engine.logsetup` before their module.
- `docs/designs/engine.md`
  A "Service logs" paragraph: the one format, who writes it, and the `logs` and `run-history` reads. It replaces the bare path list.

Totals: 6 new, 8 modified, 0 deleted

## Key Decisions

- Why tie a line to a run through Temporal's execution ids, not by writing the run id into each line? Temporal
  already puts the execution on every record an activity or workflow writes. The run id is not available inside an
  activity without new plumbing through each one. Temporal also already knows every execution of a run, including
  the ones continued as new, children and take-overs.
- Why not fold the history into the existing `run` read, or the deployer's log into `logs`? `run` is one composed
  view, and a paged event list inside it would give it a second paging, so the history becomes its sub-page
  (`/runs/ID/history`). The deployer's log already has a read (`deploy`) that returns it whole, and a second read
  of the same file would be a second owner.
- Why a cursor and not page numbers? Logs grow while you read them, so a numbered page 2 would shift. Temporal's
  history pages by its own token, which page numbers cannot carry.

## Open Questions

- Split into two tasks? Recommended: keep it as one. The two reads share the cursor and the one place that knows a
  run's executions, and together they are 16 files.
- `logs` by run with the engine down? Recommended: answer "engine down". Only Temporal knows all of a run's
  executions, so a fallback would pass off part of a run's lines as all of them. Asking by service and time still
  works with the engine down.
- Idle passes of a coalesced workflow can carry the previous run's id, so their few lines show under that run.
  Recommended: accept it here. It is fixed in the flow, as its own task, if it proves to matter.
- Which level the services write: INFO, as today, or a new setting? Recommended: INFO. No case needs more yet.
- A Desk page for either read? Recommended: later, as its own design. The Desk already serves both through its API.
- The efficiency scout still calls direct log reads "a read the CLI lacks". Recommended: its owner, the task that
  makes the weekly efficiency flow find where agents read the system
  ([#927](https://github.com/slavabro/solo/issues/927)), updates that sentence.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
