# Review: #783 — Tasks change only through the factory: description, notes and blocked-by in the CLI, and a guard on gh writes in every session

**Design:** [design.md](design.md)

## What This Does

Closes the two gaps that let a session change the tracker around the factory: the factory could not change a task's description, add a note or set blocked-by, and nothing stopped a session from using `gh` instead.

- `factory task change KEY --body-file F`, `factory task note KEY --body-file F` and `--blocked-by A,B` on `new` and `change` become catalog actions, so the Desk and the API get them too, and each runs as a flow.
- Every tracker the factory serves (GitHub Issues, Jira, the in-memory one, a project's own commands) learns to add a comment.
- In every session of a repo with a `.factory.toml`, the guard refuses the `gh` commands that write issues, comments, links, milestones and labels, and names the `factory` command that does the same, so one retry works.
- Reads pass silently; a repo with no `.factory.toml` is never touched.

## Data Changes

> None: no stored data changes.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `plugins/factory/sfactory/trackerwrites.py`
  The one table: each tracker write `gh` can make, the catalog action and the `factory` command that does it
- `plugins/factory/sfactory/guardsettings.py`
  `[guard] tracker_writes`: block, warn or off, read cheaply
- `tests/test_trackerwrites.py`
  The table against the catalog and the CLI; each refusal; the passes

## Modified Files

- `plugins/factory/sfactory/tasks/port.py`
  The `comment` capability and the port's `comment(key, body)` method
- `plugins/factory/sfactory/tasks/providers/memory.py`
  `comment` on the in-memory tracker
- `plugins/factory/sfactory/tasks/providers/github.py`
  `comment` through the issue's comments endpoint
- `plugins/factory/sfactory/tasks/providers/jira.py`
  `comment` through the issue's comment endpoint
- `plugins/factory/sfactory/tasks/providers/commands.py`
  A `comment` operation a project's commands may declare
- `plugins/factory/sfactory/tasks/steps.py`
  `apply` runs `task.note`; its docstring and error name it
- `plugins/factory/sfactory/tasks/cli.py`
  `factory task note`, `--body-file` and `--blocked-by` on `change`, `--blocked-by` on `new`
- `plugins/factory/sdlc/catalog.toml`
  `task.note`; the `blocked_by` input on `task.create` and `task.update`
- `plugins/factory/sdlc/blocks/task-apply.toml`
  The block's `does` names the note
- `plugins/factory/sfactory/guard.py`
  The tracker rule for every session of a managed repo, before the run-only rules
- `plugins/factory/sfactory/config.py`
  `[guard]` is a declared section; `cfg.guard`
- `plugins/factory/hooks/hooks.json`
  The hook starts Python for a command that mentions `gh`, in any session
- `docs/factory-toml.md`
  The `[guard]` section
- `docs/factory-sdlc.md`
  The safety-model line on what the guard refuses, and in which sessions
- `tests/tracker_standins.py`
  The stand-ins take a comment from the factory (GitHub, Jira, commands script)
- `tests/test_tracker_port.py`
  The contract's `comment` test, run on every adapter
- `tests/test_backlog.py`
  `steps.apply` for `task.note`, body and blocked-by; the action list
- `tests/test_tasks.py`
  The CLI's arguments reach the actions
- `tests/test_sfactory.py`
  The guard in an ordinary session, managed or not, its severity, its speed and its hook

Totals: 3 new, 19 modified, 0 deleted

## Key Decisions

- Why widen the existing guard instead of a new hook? The hook and its tests exist, and sessions already meet it; a second one would be a second place to keep right.
- Why one table for the refusals? The command named in a refusal must exist; one table, held to the catalog and the CLI by a test, cannot drift.
- Why a setting for the severity? The ask wants it configurable per project: `[guard] tracker_writes` is block (default), warn or off, and shows up in every face like the other settings.

## Open Questions

- Rows with no action yet (reopen, delete, transfer, lock, pin, edit a comment, sub-issues, milestone and label objects) are refused and say so. Recommended: file an action when a session needs one.
- `gh pr comment` and GraphQL `addComment` are not refused: they comment on pull requests. Recommended: keep.
- `warn` shows the notice to the model, not on the person's screen. Recommended: keep.
- A read-only tracker credential for sessions is a separate task.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
