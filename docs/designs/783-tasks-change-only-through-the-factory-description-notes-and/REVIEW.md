# Review: #783 — Tasks change only through the factory: description, notes and blocked-by in the CLI, and a guard on gh writes in every session

**Design:** [design.md](design.md)

## What This Does

Closes the two gaps that let a session change the tracker around the factory: the factory could not change a task's description, add a note or set blocked-by, and nothing made a session's `gh` write a flow run.

- `factory task change KEY --body-file F`, `factory task note KEY --body-file F` and `--blocked-by A,B` on `new` and `change` become catalog actions, so the Desk and the API get them too, and each runs as a flow. Every tracker the factory serves (GitHub Issues, Jira, the in-memory one, a project's own commands) learns to add a comment.
- New: `factory gh ARGS…` is a catalog action for GitHub trackers only. It runs `gh` with the arguments exactly as given, in the folder you were in, as one flow run, and records who, when, the command, its output and its exit. It is the recorded way for any `gh` write the typed actions do not cover; the typed actions stay the main way and work on any tracker.
- The hook no longer refuses a tracker write it can route. In every session of a repo the factory manages, a `gh` write to the project's own tracker (issues, comments, links, milestones, labels) is rewritten to `factory gh …` before it runs, and the session is told so, with the typed command that does the same. Only the word `gh` changes: every argument, quote, heredoc and file stays as typed. A write that names no repo (no `-R`, no `repos/<owner>/<repo>` path, no issue URL, no GraphQL node) is the one exception: it is refused with one line, `name the repo: add -R <the tracker's repo>` (for a `gh api` path, which takes no `-R`: write `repos/<the tracker's repo>/…` in the path), because which repo it would act on is gh's own rule, which the hook never copies. It is refused whatever else the call holds; only literal text in a quote is no call. Reads, other repos and projects not tracked in GitHub are untouched; a repo the factory does not manage is never touched.
- The `block / warn / off` setting is gone: the one refusal left only asks for the repo to be named, so a second behaviour would only bring back the unrecorded write this task ends.
- A later task gives the factory its own GitHub identity: only one function changes then, the one that says whom every factory `gh` call acts as, so `factory gh` and the typed actions move to the new identity together.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `plugins/factory/sdlc/blocks/gh-run.toml`
  The script step that runs the tracker's own client
- `plugins/factory/sdlc/flows/gh-run.json`
  The flow bound to `gh.run`: one script step
- `plugins/factory/sfactory/tasks/around/__init__.py`
  The generic part: the row, what was found, a call, the kind's module, `route` and the hook's answer; one module per tracker kind beside it
- `plugins/factory/sfactory/tasks/around/github.py`
  `gh`: its shape, the route word and action, the writes it makes to GitHub Issues (the table), where a call starts, whether it lands in the project's tracker, a flag whose value is in the same word (left as typed, refused by the step), and the step's check
- `plugins/factory/sfactory/tasks/gh.py`
  `factory gh ARGS…`: the face that starts `gh.run` through `engine.act`, waits for its run and prints what it left
- `plugins/factory/sfactory/trackerfacts.py`
  The project's tracker kind and options, read cheaply for the hook; owns the `.factory.toml`, `.factory` and `tasks.toml` names
- `tests/test_trackerwrites.py`
  The table against the catalog, the CLI's parser and the port's kinds; the rewrite byte for byte; what is routed and what passes
- `tests/test_ghrun.py`
  `gh.run`'s step, its record and its refusals; the face against a stand-in engine CLI process: its streams, its exit, its stdin and its errors; the one credential seam

## Modified Files

- `plugins/factory/sfactory/tasks/port.py`
  The `comment` and `client` capabilities, the port's `comment(key, body)` method, and the `Client` protocol a tracker with `client` implements (`client`, `place`: the repo the adapter keeps, `places(ids)`: the repo each node ID lives in)
- `plugins/factory/sfactory/tasks/providers/memory.py`
  `comment` on the in-memory tracker
- `plugins/factory/sfactory/tasks/providers/github.py`
  `comment` through the issue's comments endpoint; `client` in `can`, and `client(argv, cwd, stdin)`: `gh` with the arguments as given, through `sfactory/gh.py`; `place` and `places(ids)`, one read of the nodes a GraphQL write names, through the adapter's GraphQL path
- `plugins/factory/sfactory/tasks/providers/jira.py`
  `comment` through the issue's comment endpoint
- `plugins/factory/sfactory/tasks/providers/commands.py`
  A `comment` operation a project's commands may declare
- `plugins/factory/sfactory/tasks/steps.py`
  `apply` runs `task.note`; the new `client` step runs `gh.run` through the tracker's `client` and records it
- `plugins/factory/sfactory/tasks/cli.py`
  `factory task note`, `--body-file` and `--blocked-by` on `change`, `--blocked-by` on `new`
- `plugins/factory/sdlc/catalog.toml`
  `task.note`, `gh.run`; the `blocked_by` input on `task.create` and `task.update`
- `plugins/factory/sdlc/blocks/task-apply.toml`
  The block's `does` names the note
- `plugins/factory/sfactory/tasks/__init__.py`
  The layers list names `around/`
- `plugins/factory/sfactory/cli.py`
  `factory gh` reaches `tasks/gh.py` (its own parser: the arguments are `gh`'s)
- `plugins/factory/sfactory/engine.py`
  `act(project, action, inputs, wait)`: a face's one call to the engine's `task act … --json`, its answer captured from the child process and parsed (beside `do`)
- `plugins/factory/sfactory/gh.py`
  `env()`: the environment every factory `gh` call runs in, and so whom it acts as; `call` takes it from there
- `engine/engine/cli.py`
  `--wait` on `factory engine act` and `task act`: the run's end, and what it left
- `plugins/factory/sfactory/agentresult.py`
  `LEAD` (where a shell command starts, moved from `guard`), `blank_heredocs` and `command_spans` (offsets); `simple_commands` is their texts
- `plugins/factory/sfactory/guard.py`
  `LEAD` from `agentresult`; `TRACKER_SHAPE`; the tracker route in a session (never in a run) and its answer
- `plugins/factory/sfactory/runenv.py`
  `Config` imported for type checking only (annotations are its one use), so the hook's import path (`guard` → `suite` → `runenv`) does not load `config`
- `plugins/factory/sfactory/config.py`
  `CONFIG_NAME` and `[sdlc] dir`'s default taken from `trackerfacts`
- `plugins/factory/sfactory/tasks/settings.py`
  `FILE` taken from `trackerfacts.TASKS_FILE`
- `plugins/factory/hooks/hooks.json`
  The hook starts Python for a line shaped like a tracker write (`gh issue`, `gh api`, `gh label`, `gh -R`), in any session
- `docs/factory-sdlc.md`
  The safety-model line: a session's `gh` tracker write runs as `factory gh`, a flow run; the run-only rules stay
- `tests/tracker_standins.py`
  The stand-ins take a comment from the factory (GitHub, Jira, commands script)
- `tests/test_tracker_port.py`
  The contract's `comment` test, run on every adapter; `client` in `can` exactly when the adapter is a `Client`
- `tests/test_backlog.py`
  `steps.apply` for `task.note`, body and blocked-by, and their refusals; the CLI's arguments reaching the actions; the action list
- `tests/test_sfactory.py`
  The hook in a session and in a run, managed or not, its answer, what it imports on a passing command, its time
- `engine/tests/test_backlog_engine.py`
  `task.note`, `blocked_by` and `gh.run` through the API's action table and the Desk's form; a prefixed `gh issue close` as one `gh-run` run with its record; `task.note` hidden from a tracker without `comment`, `gh.run` from one without `client`; the wait

Totals: 8 new, 26 modified, 0 deleted

## Key Decisions

- Why rewrite instead of refuse? A refusal costs a retry and leaves the habit; a rewritten write is a flow run with a record and does what the session meant.
- Why only the `gh` word? Nothing reads an argument to change it, so quoting, heredocs and `-F` files cannot be broken; a call inside another quoted string is left as typed, with a note to run it as `factory gh`. Flags are read only to sort a call (which repo, a read or a write, why an issue is closed), never to change it.
- Why does `gh` run through the GitHub adapter and the factory's existing `gh` helper? So whom `gh` acts as has one owner. A second place would let the later identity task move `factory gh` and leave the typed actions on your own login.
- Why is closing an issue not always "drop"? Dropping marks a task as not planned; a finished task closes when its pull request merges, so a plain close is routed with a note that says so and names no drop.

## Open Questions

- The routed line is allowed without a prompt for its other commands too (a user's deny or ask rule still applies). Recommended: keep, as asked; `ask` is the alternative.
- Rows with no typed action (reopen, delete, lock, milestones…) run through `factory gh`. Recommended: file an action when one is used often.
- A call that is literal text in a quote (`--body "a\ngh issue close 2"`) is left as typed; a call in `$( … )` or a backtick runs even inside double quotes, so it is judged as any other. Recommended: keep.
- `gh pr comment` and label changes through GraphQL are not routed: they reach pull requests. Recommended: keep.
- Writes around a Jira or other non-GitHub tracker are not routed yet. Recommended: add that tracker's table when seen.
- The one-second bound is measured on the whole hook command in a test, with the imports that explain it. Recommended: keep both.
- `--wait` is added to the engine's CLI so a session gets the output and exit code of its `factory gh`. Recommended: keep.
- The step's record is JSON text in the run's summary. Recommended: keep; the face needs the output and exit exactly.
- Inside a run nothing is routed and the run-only rules stay. Recommended: keep.
- `factory gh` passes standard input on to `gh` only when the command uses one of `gh`'s own words for it (`-`, `…=-`, `…@-`), not by checking whether input is waiting. Recommended: keep; such a check could hang on an input nobody closes.
- The hook's quick shell check lists GitHub's command words itself, so a new tracker kind also edits that line and one in the guard. Recommended: keep; a test fails until both cover a new kind, and the hook stays fast.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
