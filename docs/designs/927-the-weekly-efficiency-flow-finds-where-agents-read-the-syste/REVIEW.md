# Review: #927 — The weekly efficiency flow finds where agents read the system's own data directly instead of through the CLI

**Design:** [design.md](design.md)

## What This Does

The weekly efficiency scan learns to spot an agent going around the CLI to read the factory's own data. It names what
the agent read, so the flow files a task for the missing command instead of us guessing.

- One new pattern in the existing scan, `direct-read`. It fires when a session's shell command or file read touches:
  - a store or folder the factory declares in its state folder (the runs database, the logs, another run's outputs);
  - the engine's log folder;
  - the engine's Temporal server;
  - the engine's containers.
- The finding names what was reached and how often, per project, never the command's words. So it keeps the scan's
  privacy rule.
- The pattern's typical fix is "add this read to the engine's table". The flow's existing agent step judges which read
  is missing, and its existing filing step files it. A week with no such read ends without waking the agent.
- `factory efficiency scan` gets a "Direct reads" table by project, and `factory efficiency show` marks each call that
  reached the system's data.

## Modified Files

- `plugins/factory/sfactory/stores.py`
  Adds `entry_name`: the declared name (store or place) of an entry at the top of the state folder. `undeclared` now uses it, so one function says what is declared.
- `plugins/factory/sfactory/engine.py`
  Adds `log_dir()`, the one owner of the engine's log folder. `worker_log` and `retired_logs` build on it.
- `plugins/factory/sfactory/efficiency.py`
  Adds the `direct-read` detector. `SystemData` (derived at each scan) says what a path or a command word reaches. `Call.reaches` keeps that name. The detector comes with its typical fix, a section in the scan's markdown and the projects behind each pattern.
- `tests/test_efficiency.py`
  Adds unit tests. A store read names the store. The same command on a file that is not the system's finds nothing. No argument text survives. The session's own run and checkouts are left out. Temporal's port and the engine's containers are named. The CLI scan shows the section.
- `tests/test_efficiency_patterns.py`
  Adds unit tests. A direct read found makes the flow's first step end `found`, with the engine-table fix and its projects. A week with none ends `nothing`.
- `tests/repo/test_stores.py`
  Adds a unit test of `entry_name` over stores (any version, SQLite companions), places and an undeclared name.
- `docs/tasks/F-32-efficiency-scout.md`
  Adds the `direct-read` row to the detector table and one paragraph on what counts as the system's data.

Totals: 0 new, 7 modified, 0 deleted

## Key Decisions

- Why work out "the system's data" from where the factory declares it, not from command names? The ask forbids a
  hand-kept list. Also `sqlite3`, `tail` and `cat` on the runs database are one gap, and a new store declared later is
  covered with no change here.
- Why are a run's own inputs and its checkout left out? An agent reading the files its step was handed, or the code in
  its worktree, is doing its work, not missing a command.
- Why is this pattern counted, with no cost cut-off? Even a cheap direct read shows a read the CLI lacks, so no
  threshold is needed.

## Open Questions

- Turning the flow on for Solo is a live configuration action, not part of this pull request. Recommended: after it
  lands, attach the flow through the factory (the Flows page, or `factory engine act --project solo --action
  flow.attach --input flow_id=efficiency`). Then run it once by hand and resume its schedule, as every new schedule
  requires. Its on, last-run and next-run state then shows in the Desk, the API and the CLI like any flow's.
- Process listings (`ps`, `pgrep`, `lsof`) are not caught: a process has no declared name to work from. Recommended:
  leave them out unless the weekly findings show the gap.
- A Temporal command whose address comes from its environment, a relative path after `cd`, and a symlinked path are
  not caught. Recommended: accept this.
- The ask's "or, for a project, its own list" has nothing to act on: no project list exists, and everything found is
  the factory's own. Recommended: the fix names only the engine's table.
- Shell writes to the system's data are counted too, since a command name cannot tell reading from writing.
  Recommended: accept; the fix is still a command of the engine's.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
