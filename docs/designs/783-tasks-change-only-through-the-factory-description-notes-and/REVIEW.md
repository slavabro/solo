# Review: #783 — Tasks change only through the factory: description, notes and blocked-by in the CLI, and a guard on gh writes in every session

**Design:** [design.md](design.md)

## What This Does

Closes the two gaps that let a session change the tracker around the factory: the factory could not change a task's description, add a note or set blocked-by, and nothing stopped a session from using `gh` instead.

- `factory task change KEY --body-file F`, `factory task note KEY --body-file F` and `--blocked-by A,B` on `new` and `change` become catalog actions, so the Desk and the API get them too, and each runs as a flow.
- Every tracker the factory serves (GitHub Issues, Jira, the in-memory one, a project's own commands) learns to add a comment.
- In every session of a repo the factory manages, the guard refuses the `gh` commands that write to the project's own tracker (issues, comments, links, milestones, labels) and starts its message with the `factory` command that does the same, so one retry works.
- It guards only the tracker the project's task settings name: a project tracked in Jira, a project with no tracker set up, and a write to another repo (a bug report upstream) are left alone.
- Reads pass silently; a repo the factory does not manage is never touched.

## Data Changes

> None: no stored data changes.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `plugins/factory/sfactory/trackerwrites.py`
  What a write around the factory is (the row, what was found), the tracker kind's module, and the refusal's words
- `plugins/factory/sfactory/guardsettings.py`
  `[guard] tracker_writes` (block, warn or off) and the project's tracker kind, read cheaply; owns the `.factory.toml`, `.factory` and `tasks.toml` names
- `tests/test_trackerwrites.py`
  The kinds' tables against the catalog, the CLI's parser and the port's kinds; each refusal; the passes
- `plugins/factory/sfactory/tasks/around/__init__.py`
  The package of the writes each tracker kind's own client makes, one module per kind
- `plugins/factory/sfactory/tasks/around/github.py`
  The writes `gh` makes to GitHub Issues, each with its catalog action and `factory` command, and whether one lands in the project's tracker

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
  The tracker rule for every session of a managed repo, before the run-only rules; `LEAD` and `GH` public, for the kinds' modules
- `plugins/factory/sfactory/config.py`
  `[guard]` is a declared section; `cfg.guard`; `CONFIG_NAME` and `[sdlc] dir`'s default taken from `guardsettings`
- `plugins/factory/hooks/hooks.json`
  The hook starts Python for a line shaped like a tracker write (`gh issue`, `gh api`, `gh label`, `gh -R`), in any session
- `docs/factory-toml.md`
  The `[guard]` section
- `docs/factory-sdlc.md`
  The safety-model line on what the guard refuses, to which tracker and in which sessions
- `tests/tracker_standins.py`
  The stand-ins take a comment from the factory (GitHub, Jira, commands script)
- `tests/test_tracker_port.py`
  The contract's `comment` test, run on every adapter
- `tests/test_backlog.py`
  `steps.apply` for `task.note`, body and blocked-by, and their refusals; the CLI's arguments reaching the actions; the action list
- `tests/test_sfactory.py`
  The guard in a session and in a run, managed or not, its severity, what it imports on a passing command and its hook
- `plugins/factory/sfactory/tasks/__init__.py`
  The layers list names `around/`
- `plugins/factory/sfactory/tasks/settings.py`
  `FILE` taken from `guardsettings.TASKS_FILE`
- `engine/tests/test_backlog_engine.py`
  `task.note` and `blocked_by` through the API's action table and the Desk's form, and `task.note` hidden from a tracker without `comment`

Totals: 5 new, 21 modified, 0 deleted

## Key Decisions

- Why guard only the project's own tracker, not every `gh` write? The factory's record is what is at stake; refusing writes to a Jira project's GitHub issues or to another repo would block work the factory does not own and point at commands that do nothing there.
- Why is closing an issue not always "drop"? Dropping marks a task as not planned; a finished task closes when the pull request that names it merges, so a plain close is refused with that explanation rather than turned into a drop.
- Why one table per tracker kind? Which writes a tracker's own tool can make is that tracker's fact: GitHub's table comes first, and another tracker adds its own when a session is seen working around it.

## Open Questions

- Rows with no action yet (reopen, close as completed, delete, transfer, lock, pin, edit a comment, sub-issues, milestone and label objects) are refused and say so. Recommended: file an action when a session needs one.
- `gh pr comment`, GraphQL `addComment` and label changes through GraphQL are not refused: they reach pull requests. Recommended: keep.
- `warn` shows the notice to the model, not on the person's screen. Recommended: keep.
- A read-only tracker credential for sessions is a separate task.
- Writes around a Jira or other non-GitHub tracker are not refused yet. Recommended: add that tracker's table when a project on it is seen doing so.
- The ask's "a test measures under 1 s" is proved by what the fast path does, not by a clock in CI. Recommended: keep, because a clock check flakes and explains nothing.
- Inside a run, a repo with no tracker set up no longer has `gh issue` writes blocked by this rule. Recommended: keep; the run's other rules still refuse `gh api` writes.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
