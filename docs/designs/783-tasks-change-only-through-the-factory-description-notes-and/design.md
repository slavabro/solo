# #783: Tasks change only through the factory: description, notes and blocked-by in the CLI, and a guard on gh writes in every session

**Design:** approved

## Description

A session in a managed repo changed the tracker around the factory with `gh issue` and `gh api` (nine tasks created, edited, closed, linked and commented on), so no change was a flow run and none left a record (rule 9). Two gaps allowed it: the factory has no action to change a task's description, add a note or set blocked-by from its CLI, so `gh` was the only way; and `sfactory.guard` acts only inside a factory run. This task adds the three actions to the one catalog (the Desk, the API and the CLI get them), adds `factory gh ARGS…`, a catalog action that runs a GitHub-tracker `gh` write as a recorded flow run, and makes the hook in every session of a managed repo **route** a `gh` write to the project's tracker through it: the command is prefixed `factory gh`, never refused, so a session's habit becomes a flow run with a record. Which writes a tracker's own client can make is that tracker kind's fact, kept in one module per kind beside the adapters; GitHub's is the first.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/tasks/port.py` | Modify | The `comment` and `client` capabilities, the port's `comment(key, body)` method, and the `Client` protocol a tracker with `client` implements |
| 2 | `plugins/factory/sfactory/tasks/providers/memory.py` | Modify | `comment` on the in-memory tracker |
| 3 | `plugins/factory/sfactory/tasks/providers/github.py` | Modify | `comment` through the issue's comments endpoint; `client` in `can`, and `client(argv, cwd, stdin)`: `gh` with the arguments as given, through `sfactory/gh.py` |
| 4 | `plugins/factory/sfactory/tasks/providers/jira.py` | Modify | `comment` through the issue's comment endpoint |
| 5 | `plugins/factory/sfactory/tasks/providers/commands.py` | Modify | A `comment` operation a project's commands may declare |
| 6 | `plugins/factory/sfactory/tasks/steps.py` | Modify | `apply` runs `task.note`; the new `client` step runs `gh.run` through the tracker's `client` and records it |
| 7 | `plugins/factory/sfactory/tasks/cli.py` | Modify | `factory task note`, `--body-file` and `--blocked-by` on `change`, `--blocked-by` on `new` |
| 8 | `plugins/factory/sdlc/catalog.toml` | Modify | `task.note`, `gh.run`; the `blocked_by` input on `task.create` and `task.update` |
| 9 | `plugins/factory/sdlc/blocks/task-apply.toml` | Modify | The block's `does` names the note |
| 10 | `plugins/factory/sdlc/blocks/gh-run.toml` | Create | The script step that runs the tracker's own client |
| 11 | `plugins/factory/sdlc/flows/gh-run.json` | Create | The flow bound to `gh.run`: one script step |
| 12 | `plugins/factory/sfactory/tasks/around/__init__.py` | Create | The generic part: the row, what was found, a call, the kind's module, `route` and the hook's answer; one module per tracker kind beside it |
| 13 | `plugins/factory/sfactory/tasks/around/github.py` | Create | `gh`: its shape, the route word and action, the writes it makes to GitHub Issues (the table), where a call starts, whether it lands in the project's tracker, and the step's check |
| 14 | `plugins/factory/sfactory/tasks/__init__.py` | Modify | The layers list names `around/` |
| 15 | `plugins/factory/sfactory/tasks/gh.py` | Create | `factory gh ARGS…`: the face that starts `gh.run` through `engine.act`, waits for its run and prints what it left |
| 16 | `plugins/factory/sfactory/cli.py` | Modify | `factory gh` reaches `tasks/gh.py` (its own parser: the arguments are `gh`'s) |
| 17 | `plugins/factory/sfactory/engine.py` | Modify | `act(project, action, inputs, wait)`: a face's one call to the engine's `task act … --json`, its answer captured from the child process and parsed (beside `do`) |
| 18 | `plugins/factory/sfactory/gh.py` | Modify | `env()`: the environment every factory `gh` call runs in, and so whom it acts as; `call` takes it from there |
| 19 | `engine/engine/cli.py` | Modify | `--wait` on `factory engine act` and `task act`: the run's end, and what it left |
| 20 | `plugins/factory/sfactory/projectfacts.py` | Create | The project's tracker kind and options, read cheaply for the hook; owns the `.factory.toml`, `.factory` and `tasks.toml` names (named `trackerfacts` in the first draft; renamed in build, see Open Questions) |
| 20a | `plugins/factory/sfactory/enginehome.py` | Create | (built, not in the first draft) The engine's home and `current` pointer, light, so the hook asks whether an engine is installed; `engine.py` takes both from it |
| 21 | `plugins/factory/sfactory/agentresult.py` | Modify | `LEAD` (where a shell command starts, moved from `guard`), `blank_heredocs` and `command_spans` (offsets); `simple_commands` is their texts |
| 22 | `plugins/factory/sfactory/guard.py` | Modify | `LEAD` from `agentresult`; `tracker_shape()` (every kind's `SHAPE`, built); the tracker route in a session (never in a run) and its answer |
| 23 | `plugins/factory/sfactory/runenv.py` | Modify | `Config` imported for type checking only (annotations are its one use), so the hook's import path (`guard` → `suite` → `runenv`) does not load `config` |
| 24 | `plugins/factory/sfactory/config.py` | Modify | `CONFIG_NAME` and `[sdlc] dir`'s default taken from `projectfacts` |
| 25 | `plugins/factory/sfactory/tasks/settings.py` | Modify | `FILE` taken from `projectfacts.TASKS_FILE` |
| 26 | `plugins/factory/hooks/hooks.json` | Modify | The hook starts Python for a line shaped like a tracker write (`gh issue`, `gh api`, `gh label`, `gh -R`), in any session |
| 27 | `docs/factory-sdlc.md` | Modify | The safety-model line: a session's `gh` tracker write runs as `factory gh`, a flow run; the run-only rules stay |
| 28 | `tests/tracker_standins.py` | Modify | The stand-ins take a comment from the factory (GitHub, Jira, commands script) |
| 29 | `tests/test_tracker_port.py` | Modify | The contract's `comment` test, run on every adapter; `client` in `can` exactly when the adapter is a `Client` |
| 30 | `tests/test_backlog.py` | Modify | `steps.apply` for `task.note`, body and blocked-by, and their refusals; the CLI's arguments reaching the actions; the action list |
| 31 | `tests/test_trackerwrites.py` | Create | The table against the catalog, the CLI's parser and the port's kinds; the rewrite byte for byte; what is routed and what passes |
| 32 | `tests/test_ghrun.py` | Create | `gh.run`'s step, its record and its refusals; the face against a stand-in engine CLI process: its streams, its exit, its stdin and its errors; the one credential seam |
| 33 | `tests/test_sfactory.py` | Modify | The hook in a session and in a run, managed or not, its answer, what it imports on a passing command, its time |
| 34 | `engine/tests/test_backlog_engine.py` | Modify | `task.note`, `blocked_by` and `gh.run` through the API's action table and the Desk's form; a prefixed `gh issue close` as one `gh-run` run with its record; `task.note` hidden from a tracker without `comment`, `gh.run` from one without `client`; the wait |
| 35 | `tests/isolation.py` | Modify | `RUN_VARS` also clears the rest of a step's environment (`FACTORY_PROCESS`, `FACTORY_STEP`, `FACTORY_PROJECT`, `FACTORY_RESULT`), so tests run inside a flow step get the answer they set up (added in the build; Open Questions) |

`plugins/factory/sfactory/trackerwrites.py`, a row of the earlier draft, is not created: the generic part lives in `tasks/around/__init__.py`, beside the kinds' modules that use it, so the tasks layer imports nothing of the hook (review finding). `tests/test_tasks.py` is not touched: it tests `sfactory.taskfiles`, not the tracker CLI. `docs/factory-toml.md` is not touched: the guard has no setting (decision "No setting"). Rows 36 to 38 of an earlier build (`identity.py`, `tests/test_identity.py`, `docs/factory-toml.md`, an ssh alias rule) are gone: those files are as main has them, after the person's merge review (Open Questions, the last entry).

## Technical Design

> Departures from the sketches below, built after the review's bar (the last Open Question lists each with its reason): `trackerfacts` is `projectfacts`; `guard.tracker_shape()` replaces the literal `TRACKER_SHAPE`; `enginehome.py` is new; the answer is `allow` only for a line that is the one routed call, else `ask`; calls after a `cd`, with gh's own variables set, or on a machine with no engine are left as typed; GraphQL counts by its mutation fields; the step holds a call to the adapter's own repo (`place`) and resolves a GraphQL write's nodes through the adapter (`places`), not through a read `around/github.py` builds; a flag with its value in the same word is refused, not parsed; `XDG_CONFIG_HOME` joins `GH_CONFIG_DIR` in the variables that leave a call as typed.

### The three actions

`task.update` already takes `body` and `blocked_by` in the model (`CHANGEABLE`), `steps.change_from` and `draft_from` read both, and the GitHub, Jira, memory and commands trackers keep blocked-by. What is missing is on the faces: the CLI never sends `body` on `change`, neither action declares `blocked_by` as an input, and no action adds a comment. So:

- **`task.create` and `task.update`** gain one input, `blocked_by` (text: keys separated by commas or spaces; on update `-` clears, as every field does). No step code changes for them.
- **`task.note`** is new: on a task, flow `task-apply`, `needs = "comment"`, input `body` (required). The port gains the capability `comment` and `comment(key, body) -> Task`; every adapter implements it and the contract test holds them to it. A tracker that cannot comment refuses with its reason and the faces hide the action (the port's existing rule). `steps.apply` runs it: it skips the write when the task's newest comment already has this body (a step run again finds the note made, as `apply` does for moves), else calls `tracker.comment` and records the task, which the projection and the feed see as `task.changed`.
- **The CLI**: `factory task note KEY --body-file F`; `factory task change KEY … [--body-file F] [--blocked-by A,B]`; `factory task new … [--blocked-by A,B]`. They go through `_act`, so through the service that checks, previews and starts the flow, like every other task command.


### `factory gh`: a `gh` write as a flow run

`gh.run` is a catalog action (`on = "project"`, `needs = "client"`, flow `gh-run`) with one script step. `needs = "client"` is a new capability of the tracker port, "run the tracker's own command-line client as a recorded run", that only the GitHub adapter has: the faces hide the action, and the service refuses it, for a project whose tracker is Jira, memory or a project's commands, with the port's words. The adapter runs the client (`client(argv, cwd, stdin)`, the port's `Client` protocol), since the adapters are the only code that talks to a tracker; the GitHub adapter runs it through `sfactory/gh.py` `call`, the one way factory code runs `gh` (its environment, its liveness bound, the `[tracker] gh` binary). Its inputs are the `argv` (a JSON list of text: the arguments of `gh`, as the shell gave them), the `cwd` the caller was in and the `stdin` it passed.

- **Exactly as given.** The step runs `gh` with `argv` as it is, in `cwd` (so a repo taken from the checkout means what it meant), with the `stdin` the caller passed. The step reads no file on its machine: a call that does (`--body-file F`, `-F k=@path`, `--input path`) is refused, and `factory gh`, on the caller's machine, replaces the one file with gh's word for standard input and sends its text (departure from the first draft, which let `-F file` mean what it meant; see the last Open Question, finding 2 of the second review). No code builds or parses a `gh` command to run it. Quoting and heredocs are the shell's work before `factory gh` starts: it receives the words, not the text.
- **What it will run.** The step refuses what is not a write to the project's tracker, with the reason in words and no process started: a read (`gh issue list`), a command of another subject (`gh pr create`) or a write to another repo. Which `gh` commands write to the tracker is the table (below), the same one the hook finds writes by, so the hook and the step cannot disagree: the hook only routes what the step runs. It is the recorded escape hatch for any tracker write the typed actions do not cover (the table's rows with no action: reopen, lock, a milestone); the typed actions (`task new|change|drop|note`, `--body-file`, `--blocked-by`) stay the main path, and work on any tracker.
- **The record.** The run is the record: who started it and when (the run's `who` and `started`), and the step's result holds the command as run, the folder, its output and its exit. A `gh` that exits non-zero fails the step with that output, so the run is stopped in the Desk with the cause and the caller sees a non-zero exit.
- **The face.** `factory gh ARGS…` is the CLI's face of the action, through the same service as every action (`factory engine act`, which checks, previews and starts the flow). It sends `argv`, the current folder, and the standard input only when an argument is one of `gh`'s own words for reading it: a word that is `-` or ends in `=-` or `@-` (`--body-file -`, `--input -`, `--body-file=-`, `-F body=@-`); a word test, not a flag parse. It calls the engine through `engine.act` (`task act … --wait --json`, its answer captured from the engine's child process, as `engine.do` captures), so it waits for the run to end (`--wait`: Temporal's own result, no polling, no timer) and prints what the step left: `gh`'s stdout on stdout, its stderr on stderr, and `gh`'s exit as its own. A refused action, an unreachable engine or a step that refused before `gh` ran says why on stderr and exits 1. `factory gh` with no arguments prints its usage on stderr and exits 2; `factory gh --help` prints it on stdout and exits 0.
- **The credential has one owner.** `sfactory/gh.py` `env()` is the environment every factory `gh` call runs in, so it alone says whom `gh` acts as: the typed actions' writes (the GitHub adapter's transport) and `factory gh` (the adapter's `client`) both go through `gh.call`, which takes it. Today it is the person's own `gh auth` (the environment as it is, with `ENV`). The separate task that gives the factory its own GitHub identity changes `env()` (it sets that identity's token) and nothing else: the action, the flow, the step, the adapter, the hook and the table stay; a plain `gh` write then fails at GitHub while `factory gh` and the typed actions succeed.

### The hook routes a `gh` write in every session

```
hook (PreToolUse, Bash|Monitor)
  sh: read stdin; the line has a tracker-write shape (`gh issue `, `gh api `, `gh label `, `gh -R`, `gh --repo`),
      or a run / driven step exists                                       → else exit 0, no Python
  python: sfactory.guard
     run rules as now when FACTORY_RUN is set (a run never routes: see below)
     TRACKER_SHAPE on the command?                                        → else the run rules only
     managed? the checkout root at or above the cwd (the nearest `.git`) has `.factory.toml`   → else pass
     its tracker? `<[sdlc] dir>/tasks.toml` `[tracker] kind`              → none: pass
     the kind's module (tasks/around/<kind>.py)?                          → none: pass
     route: for each simple command, each `gh` that starts one, found(words) in the table and ours()?
            → the command with that `gh` word replaced by `factory gh`; every other byte as it was
     answer: hookSpecificOutput {permissionDecision: "allow", updatedInput: the tool input with the new command,
             additionalContext: what ran as `factory gh …`, and the typed command when the table has one}
```

- **A prefix, nothing else.** The new command is the old one with the `gh` word of each routed call replaced by `factory gh` (a path to `gh` is replaced whole). No argument is read to be changed: not a flag, a quote, a heredoc body, a `-F` file name. The rest of `tool_input` (`description`, `timeout`) is kept as it was. A test holds that the command with each `factory gh` put back to `gh` is the original, byte for byte.
- **Only a call that starts a command, outside quotes.** `gh` counts where a command starts, by `agentresult.LEAD`: after `VAR=x`, `$(`, `(`, a backtick, the quote after `sh -c`, and after `;`, `&&`, `||`, `|` and a newline (each simple command, from `agentresult.command_spans`, whose offsets are the command's own, with heredoc bodies blanked and so never read). So `sh -c 'gh issue close 1'`, `x=$(gh issue close 1)` and `VAR=x gh …` are routed, and `git commit -m "… gh issue close 1"` and `echo "gh issue close 1"` pass. A call that is literal text in a quote other than the `sh -c` one (a multi-line `--body "…\ngh issue close 2"`, `echo '$(gh issue close 1)'`) never runs: it is left as `gh`, and the context says to run it as `factory gh …`. A call in a command substitution (`$( … )`, a backtick) runs even inside double quotes, so it is judged as any other: `echo "$(gh -R o/r issue close 1)"` is routed and asked, and `echo "$(gh issue close 1)"` is denied for naming no repo. A test holds each.
- **Reads pass untouched.** The table has writes only; `gh issue list|view|status`, `gh pr …` (its writes keep their rules in a run) and a `gh api` GET match no row and no output is made.
- **The project's tracker, not every `gh` write.** The hook routes the tracker the project's `tasks.toml` names, and only that. A managed repo with no `tasks.toml`, or a Jira, memory or commands tracker, has its `gh` writes pass: they touch no tracker the factory keeps. For GitHub, a write lands in the project's tracker when the repo it targets is the tracker's repo: the target is the `-R/--repo` value, the `repos/<owner>/<name>/` of a `gh api` path, or an issue URL's repo; `gh.run` runs gh with `GH_REPO` set to the tracker's repo (the adapter's place), so the folder is only where gh runs. Where gh as typed would take a call that names no repo is gh's own rule (its default repo, its remotes, an ssh alias), which the hook never copies: such a write is denied with one line, `name the repo: add -R <the tracker's repo>`, never rewritten or allowed, so the route never changes which repo a call acts on (built so after the person's merge review), whatever else the call holds: with a flag whose value is in the same word (`-bhello`, `-Rother/repo`, which is not read) the line also says to give each flag's value as its own word, and a `gh api` REST path, which takes no `-R`, is told `name the repo: write repos/<the tracker's repo>/… in the path`. Only literal text in a quote is no call. A project whose tracker is on no GitHub repo (no `[tracker] repo` and an origin that is none, or on another forge) has no tracker here, and such a call passes. The tracker's repo is `[tracker] repo`, else the project's id (`identity.of`, its one owner, as the adapter takes it). The hook starts no process and reads no git config, but that one git call of `identity.of` when `[tracker] repo` is unset; a conformance test holds it. A GraphQL mutation names nodes, not a repo, so it is routed whatever the folder: only its nodes say where it lands, and the step holds each to the tracker's repo. `gh -R upstream/lib issue create` to report a bug upstream passes.
- **One table per tracker kind** (`tasks/around/<kind>.py`, named as the port registers the kind): the words that can start a write (`SHAPE`), the client's name (`CLIENT`), the face that runs a routed call and its action (`ROUTE = "factory gh"`, `ACTION = "gh.run"`), its rows (`WRITES`), the calls in a simple command (`calls`), what one call writes (`found`), whether it lands in the project's tracker (`ours`) and the step's check (`refuses`). Running the client is the adapter's (`client`), not the table's. A row is a write the client makes, the catalog action that is the same change when there is one, and the `factory` command that runs it, which the context offers as the typed way. `tasks/around/__init__.py` is the generic part, which names no tracker: the row, the find, a call, loading the kind's module, `route` and the answer, each reading the kind's words from its module. A kind with no module has no writes the hook knows; Jira, memory and commands have none today (Open Questions). The hook imports no adapter: `providers/__init__` loads every adapter, and the hook must stay light.
- **Flags are read only to classify a call**, never to build or change one: the repo flag (`-R/--repo`, for `ours`), `gh api`'s method (`-X/--method`, and the body flags `gh` sends as POST, so a GET passes) and `gh issue close`'s `--reason` (so the context names `task.drop` only for a close as not planned; naming it for a finished task would mark done work dropped). The person's "no parser of `gh`'s flags" is kept where it matters: what runs is the arguments as given, and nothing reads a flag to change them (Decisions).
- **GitHub's rows**: `gh issue create|edit|close|reopen|comment|delete|transfer|lock|unlock|pin|unpin`; `gh label create|edit|delete|clone`; `gh api` with a write method (`-X/--method` POST, PUT, PATCH, DELETE, or fields given with no method, which `gh` sends as POST) to issues, their comments, dependencies, sub-issues and labels, milestones and labels; the GraphQL issue, milestone and label mutations. `addComment` and the Labelable mutations are left out: they reach pull requests too, which are not the tracker's. `gh issue close` splits on its reason: `--reason "not planned"` is `task.drop`; a close as completed has no action (a task is done when the pull request that says `Closes #N` merges) and its context says so. The table reads a command to decide whether it is a tracker write; it never builds one.
- **The answer** is the PreToolUse contract: `hookSpecificOutput` with `hookEventName: "PreToolUse"`, `permissionDecision: "allow"`, `updatedInput` (the whole tool input, command replaced) and `additionalContext`. Notes from the hooks reference: a deny or ask rule of the user's still applies over an allow; `updatedInput` on the Monitor tool needs the `Bash|Monitor` matcher, which the hook already has. The context reads: "factory: this write (close an issue as not planned) ran as `factory gh …`, a flow run with its record (gh.run). The same change, typed, on any tracker: `factory task drop 1 --reason "…"` (task.drop)."
- **Inside a run** nothing is routed or refused by this: the run-only rules stay as they are (the guard's `rules()`, which already refuse every `gh api` write, the lane's rules and the suite rule). A run's agent changes a task through `factory task …` and the flows' steps, as today.
- **A step that cannot be routed or a failure never stops a session** (rule 5): any exception in the route is exit 0 and no output, the command runs as typed. In a run the guard stays fail-closed as it is.
- **Speed**: the shell prefilter matches the shapes a tracker write has, not the bare letters `gh` (the event JSON's cwd, transcript path and description would match `github`, `through`, `length`). Python's first test is `TRACKER_SHAPE` on the command; only a match reads a file or imports `trackerfacts` and `tasks.around`. `config` and `sdlc` are never imported on that path: `runenv`, which `guard` reaches through `suite`, takes `Config` for its annotations only and imports it under `TYPE_CHECKING`. `TRACKER_SHAPE` and the shell prefilter are literal (the hook may not import the kinds' modules to build them); a test holds both to every kind module's `SHAPE`. A test measures the whole hook command on a command it passes against the 1 s of rule 5, and holds, by the modules imported, why it is fast.

### Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| What the hook does with a tracker write | Routes it: the `gh` word becomes `factory gh`, through `updatedInput` with `allow` | The person's rework: a refusal costs a retry and teaches nothing; a routed write is a flow run with a record, and the session's command still does what it meant |
| The text it changes | The `gh` word only, each routed call | Quoting, heredocs and `-F` files are the shell's; no code reads an argument to change it (byte-for-byte test) |
| `factory gh` | A catalog action `gh.run`, flow `gh-run` of one script step, needs the `client` capability that only GitHub has | Rule 9 and 12: every face gets it from the table; "GitHub only" is the port's capability, as `comment` is; no tracker-specific branch in the action |
| How the step knows what it may run | The kind's table: `refuses(argv, …)` on the same rows the hook routes by | One owner (rule 4): the hook and the step cannot disagree; the escape hatch runs only tracker writes |
| The wait | `--wait` on the engine's `act`: the workflow's own result | The run is in the engine; a session needs its output and exit; Temporal gives the end as an event, so no poll and no timer (rule 10) |
| Stdin | Passed only when a word is `-` or ends in `=-` or `@-` | These are `gh`'s own words for reading standard input (`--input -`, `--body-file=-`, `-F body=@-`), a fact of the command typed; a heredoc or pipe into them must reach `gh`, and reading stdin when the command asks for none could block on a stream nobody closes. A word test, not a flag parse |
| The credential | One owner, `sfactory/gh.py` `env()`, which `gh.call` takes; the GitHub adapter runs both its typed writes and `client` through `call` | The later identity task changes only `env()`, and the typed actions and `factory gh` both follow; a second place (an `env` in the table's module) would leave the typed path on the person's login |
| Who runs the client | The GitHub adapter (`client`, the port's `Client` protocol), not the table's module | The adapters are the only code that talks to a tracker (tasks/__init__.py's layers); the binary is the adapter's `[tracker] gh`, the liveness bound is `gh.call`'s |
| Reading `gh`'s flags | Only to classify a call: its repo (`-R/--repo`, for `ours`), `gh api`'s method (and the body flags `gh` sends as POST) and a close's `--reason`; never to build or change one | The person's "no parser of `gh`'s flags" is about what runs, which stays the arguments as given. Classifying needs these three: a read or another repo must pass, and the context may name `task.drop` only for a close as not planned |
| No setting | The `[guard] tracker_writes` block, warn, off of the earlier draft is dropped | Rule 10: it chose between refusing and allowing around the factory. The one refusal left only asks for the repo to be named and never trades a recorded write for an unrecorded one, so a `warn` or `off` would still only bring back the unrecorded write this task ends. No real case needs a second behaviour: a project that does not want the routing has no tracker in `tasks.toml`. With no setting there is none to show in the faces (rule 12) |
| Where a session's writes are routed | The existing PreToolUse hook and `sfactory.guard`, widened from runs to every session of a managed repo | The mechanism exists, is tested and is the one a session meets; no second hook |
| Which writes count | Only those that land in the tracker the project's `tasks.toml` names | The route serves the factory's system of record, not every repo `gh` can reach |
| A write that names no repo | Denied with one line, `name the repo: add -R <the tracker's repo>` (`[tracker] repo`, else the project's id; for a `gh api` REST path, which takes no `-R`, `write repos/<the tracker's repo>/… in the path`); never rewritten, allowed or guessed, whatever else the call holds (a flag's value in the same word adds "give each flag's value as its own word"; only literal text in a quote is no call) | Where gh would take it is gh's rule (default repo, remotes, ssh aliases); each copy of it differed from gh in a new way (fork, other forge, alias, `gh-resolved`) and spread into the project's id. Naming the repo is one retry, and every later decision reads only the call's words and the tracker (the person's merge review) |
| What the hook may start or read | No process and no git config, but `identity.of`'s one git call when `[tracker] repo` is unset; never ssh or gh | `identity.of` is the one owner of the project's id (rule 4), the answer the adapter and the step use; a conformance test holds each case's answer with every other process and every read under `.git` made to fail |
| Who knows a tracker's writes | One module per tracker kind in `tasks/around/`, named as the port registers it | The client and its writes are the kind's fact, beside its adapter; a new kind adds its module |
| The typed command in the context | A row's `command`, parsed by a test with the real `cli.parser()` | One owner: a flag renamed or a verb rerouted fails a test, no second list |
| `gh issue close` | `--reason "not planned"` is `task.drop`; completed has no action | `task.drop` closes as not planned; naming it for a finished task would mark done work dropped |
| A PATH shim for `gh` instead of the rewrite | Not taken | It would catch every call, quoted or not, but it changes what `gh` is for every process in the session and runs Python on every read; the ask is a prefix, which touches only the writes |
| A note twice | The step skips when the newest comment has the same body | A step run again must not post twice; the tracker's own state decides |
| Adapters without comments | The commands adapter declares `comment` by having a `comment` command | Same rule as `create` and `update` |
| Labels on a pull request | The REST `issues/N/labels` endpoint is routed even for a pull request; `gh pr edit --add-label` is the way, and GraphQL Labelable mutations are not routed | Same rule as comments; lane labels are the lane's business |
| A read-only tracker credential, an MCP server, a CLAUDE.md line | Left out | The ask; the identity is a separate task, the hook is the enforcement |

Agent steps: none added. `task-apply` and `gh-run` are each one script step; the actions, the route and the tables are code.

### Code Examples

```toml
# plugins/factory/sdlc/catalog.toml — in [actions."task.create"], after the `parent` input
  { name = "blocked_by", label = "Blocked by", type = "text", help = "the keys of the tasks that must be done first, separated by commas" },
```

```toml
# plugins/factory/sdlc/catalog.toml — in [actions."task.update"], after the `body` input
  { name = "blocked_by", label = "Blocked by", type = "text", help = "the keys of the tasks that must be done first, separated by commas; - clears them" },
```

```toml
# plugins/factory/sdlc/catalog.toml — new, after [actions."task.update"]
[actions."task.note"]
name = "Add a note"
does = "adds a comment to a task, which is part of its ask"
on = "task"
flow = "task-apply"
needs = "comment"
inputs = [{ name = "body", label = "Note", type = "long", required = true }]
```

```toml
# plugins/factory/sdlc/blocks/task-apply.toml
kind = "script"
name = "Apply"
does = "Applies the run's action to the tracker: creates the task, changes it, adds a note to it or drops it, from what the action was given."
run = ["factory task step apply"]
runs_in = ["session", "engine"]
checkout = false
```

```python
# plugins/factory/sfactory/tasks/port.py — CAPABILITIES gains one entry; the Tracker protocol one method
CAPABILITIES = {
    "create": "create a task",
    "update": "change a task's fields and status",
    "comment": "add a comment to a task",
    "rank": "keep an order inside a bucket",
    "parent": "make a task part of another",
    "blocked_by": "say which tasks must be done first",
    "changes": "list what changed since a cursor (else every read is a full one)",
    "closes_on_merge": "close a task when a PR naming it merges",
    "setup": "make what the mapping needs (labels, milestones)",
}

    # in class Tracker(Protocol), after update():
    def comment(self, key: str, body: str) -> Task:
        """Add a comment as the tracker's own credential; the task as it reads back, the comment last."""
        ...
```

```python
# plugins/factory/sfactory/tasks/providers/memory.py — `can` gains "comment"; a method after update()
    can = frozenset({"create", "update", "comment", "rank", "parent", "blocked_by", "changes", "closes_on_merge", "setup"})

    def comment(self, key: str, body: str) -> Task:
        if not body.strip():
            raise Refused("a note needs words")
        with self.board.lock:
            if key not in self.board.tasks:
                raise NotFound(f"no task {key}")
        return self.outside_comment(key, "factory", body.strip())
```

```python
# plugins/factory/sfactory/tasks/providers/github.py — `can` gains "comment"; a method after update()
    can = frozenset({"create", "update", "comment", "parent", "blocked_by", "changes", "closes_on_merge", "setup"})

    def comment(self, key: str, body: str) -> Task:
        self._refuse([] if body.strip() else ["a note needs words"])
        self.get(key)  # NotFound before a write GitHub would answer in its own words
        self.rest("POST", f"repos/{self.repo}/issues/{key}/comments", {"body": body.strip()})
        return self.get(key)
```

```python
# plugins/factory/sfactory/tasks/providers/jira.py — `can` gains "comment"; a method after update()
    can = frozenset({"create", "update", "comment", "parent", "blocked_by", "changes", "setup"})

    def comment(self, key: str, body: str) -> Task:
        if not body.strip():
            raise Refused("a note needs words")
        self.get(key)
        self._call("POST", f"/rest/api/3/issue/{key}/comment", {"body": doc_of(body.strip())})
        return self.get(key)
```

```python
# plugins/factory/sfactory/tasks/providers/commands.py — the operations, the capability, a method after update()
OPERATIONS = ("tasks", "get", "create", "update", "comment", "changes", "buckets", "setup")

        # in __init__: the capabilities the project's commands give
        self.can = frozenset({op for op in ("create", "update", "comment", "changes", "setup") if op in self.commands} | links)

    def comment(self, key: str, body: str) -> Task:
        if not body.strip():
            raise Refused("a note needs words")
        return self._task(self._run("comment", {"key": key, "body": body.strip()}))
```

The module docstring's operation list gains `comment   {"key": "12", "body": "…"}  → task`.

```python
# plugins/factory/sfactory/tasks/steps.py — apply(): a branch before the final else, and the error's words
    elif action == "task.note":
        key = run.on("task") or given.get("task", "")
        if not key:
            raise StepError("task.note needs the run's task")
        note = given.get("body", "").strip()
        if not note:
            raise StepError("task.note needs a note (FACTORY_DATA_BODY)")
        require(tracker, "comment")
        task = tracker.get(key)
        if not task.comments or task.comments[-1]["body"].strip() != note:  # a step run again finds the note made
            task = tracker.comment(key, note)
    else:
        raise StepError("apply runs task.create, task.update, task.drop, task.note, task.approve or task.unapprove, not "
                        f"`{action or 'nothing'}` (FACTORY_DATA_ACTION)")
```

`steps.py` imports `require` beside `NotFound, Tracker, TrackerError, open_tracker` from `.port`; the module docstring's `apply` line lists `task.note`.

```python
# plugins/factory/sfactory/tasks/cli.py — parser(): the new and changed commands
    nw.add_argument("--blocked-by", default="", help="the keys of the tasks that must be done first, A,B")
    ...
    ch = sub.add_parser("change", help="change a task's fields (runs task.update's flow)")
    ch.add_argument("key")
    for name in ("title", "kind", "bucket", "priority", "size"):
        ch.add_argument(f"--{name}", default="")
    ch.add_argument("--body-file", type=Path, help="the task's new ask, from a file")
    ch.add_argument("--blocked-by", default="", help="the keys of the tasks that must be done first, A,B; - clears them")
    nt = sub.add_parser("note", help="add a note to a task (runs task.note's flow)")
    nt.add_argument("key")
    nt.add_argument("--body-file", type=Path, required=True, help="the note, from a file")
    ...
    for q in (nw, rn, ch, nt, dr, ap, un):
        q.add_argument("--preview", action="store_true", help="say what would run; start nothing")
        q.add_argument("--json", action="store_true")
```

```python
# plugins/factory/sfactory/tasks/cli.py — main(): the branches for new, change and note
    if a.cmd == "new":
        body = a.body_file.read_text() if a.body_file else ""
        return _act(cfg, "task.create", "", {"title": a.title, "kind": a.kind, "bucket": a.bucket,
                                             "priority": a.priority, "size": a.size, "body": body,
                                             "parent": a.parent.lstrip("#"), "blocked_by": a.blocked_by},
                    preview=a.preview, as_json=a.json)
    ...
    if a.cmd == "change":
        given = {k: getattr(a, k) for k in ("title", "kind", "bucket", "priority", "size", "blocked_by")}
        given["body"] = a.body_file.read_text() if a.body_file else ""
        return _act(cfg, "task.update", a.key.lstrip("#"), given, preview=a.preview, as_json=a.json)
    if a.cmd == "note":
        return _act(cfg, "task.note", a.key.lstrip("#"), {"body": a.body_file.read_text()},
                    preview=a.preview, as_json=a.json)
```

A `--body-file` that does not exist exits non-zero naming the file, before `_act`: no run starts.

```toml
# plugins/factory/sdlc/catalog.toml — new, after [actions."task.note"]
[actions."gh.run"]
name = "Run a gh write"
does = "runs one `gh` write to the project's GitHub tracker as a recorded run: who, when, the command, its output and its exit. The escape hatch for what the typed task actions do not cover (`factory gh ARGS…`)"
on = "project"
flow = "gh-run"
needs = "client"
inputs = [
  { name = "argv", label = "Arguments", type = "long", required = true, help = "the arguments of gh, as a JSON list of text" },
  { name = "cwd", label = "Folder", type = "text", help = "the folder gh runs in, and only that: a call that names no repo lands in the tracker's repo, which gh is given as GH_REPO; the CLI sends its own" },
  { name = "stdin", label = "Standard input", type = "long", help = "what gh reads when an argument is -" },
]
```

```toml
# plugins/factory/sdlc/blocks/gh-run.toml
kind = "script"
name = "Run the tracker's client"
does = "Runs the run's arguments with the tracker's own command-line client (gh), exactly as given, in the folder the caller was in; refuses what is not a write to the project's tracker. The step's result is the record: the command, the folder, its output and its exit."
run = ["factory task step client"]
runs_in = ["session", "engine"]
checkout = false
```

```json
// plugins/factory/sdlc/flows/gh-run.json
{
  "name": "Run a gh write",
  "description": "The factory's one way a `gh` write to the project's GitHub tracker is made around the typed task actions: one step that runs it and records it. The hook in every session routes such a write here.",
  "department": "cos",
  "runs_in": ["engine", "session"],
  "parallel": true,
  "triggers": [{"manual": true}],
  "steps": [
    {"id": "run", "block": "factory:gh-run", "stage": "Run", "description": "Run gh and record what it did"}
  ]
}
```

```python
# plugins/factory/sfactory/tasks/port.py — CAPABILITIES gains `client` after `comment` (the full dict is above); the
# Client protocol beside Tracker (a tracker with `client` in `can` is one; the contract test holds the two together)
    "client": "run the tracker's own command-line client as a recorded run",


@runtime_checkable
class Client(Protocol):
    """A tracker that runs its own command-line client for the factory, as `gh.run` asks."""

    def client(self, argv: Sequence[str], cwd: Path, stdin: str) -> subprocess.CompletedProcess[str]:
        """The client with `argv` exactly as given, in `cwd`, with `stdin` ("" for none), captured. Raises
        TrackerError when it cannot start or goes unanswered."""
        ...
```

```python
# plugins/factory/sfactory/tasks/providers/github.py — `can` gains "client" as well as "comment"; a method after comment()
    can = frozenset({"create", "update", "comment", "client", "parent", "blocked_by", "changes", "closes_on_merge", "setup"})

    def client(self, argv: Sequence[str], cwd: Path, stdin: str) -> subprocess.CompletedProcess[str]:
        """`gh` with the arguments as given, through gh.call: the one environment (whom it acts as), the liveness bound
        and the `[tracker] gh` binary every factory gh call has."""
        try:
            return gh_mod.call(cwd, *argv, gh=str(self.settings.tracker.get("gh", "gh")), stdin=stdin or None)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise TrackerError(f"gh could not run: {e}") from None
```

```python
# plugins/factory/sfactory/gh.py — env(), the one owner of whom gh acts as; call() takes it
def env() -> dict[str, str]:
    """The environment every factory `gh` call runs in, and so whom it acts as: today the person's own `gh auth` (the
    environment as it is, with ENV). The factory's own GitHub identity is a separate task: it changes this function
    and nothing else, and the typed actions and `factory gh` follow it, as both run gh through `call`."""
    return dict(os.environ, **ENV)

# in call(): `env=env()` in place of `env=dict(os.environ, **ENV)`
```

```python
# plugins/factory/sfactory/tasks/steps.py — imports, the new step and its entry in STEPS (`"client": client`);
# the module docstring's step list names `client`
import shlex

from .around import kind_module
from .port import Client


def client(env: Mapping[str, str], cwd: Path) -> str:
    """`gh.run`: the run's arguments (FACTORY_DATA_ARGV, a JSON list) run with the tracker's own client, as given, in
    the caller's folder (FACTORY_DATA_CWD) with what it passed to stdin (FACTORY_DATA_STDIN). The result file is the
    record: a JSON object {command, cwd, exit, stdout, stderr}. A non-zero exit fails the step with the same words."""
    _, _, settings, tracker = context(env, cwd)
    given = data(env)
    require(tracker, "client")
    module = kind_module(settings.tracker_kind)
    if module is None or not isinstance(tracker, Client):
        raise StepError(f"{settings.tracker_kind} has no client the factory runs")
    try:
        argv = json.loads(given.get("argv", ""))
    except ValueError:
        argv = None
    if not (isinstance(argv, list) and argv and all(isinstance(w, str) for w in argv)):
        raise StepError(f"{module.ACTION} needs its arguments: a JSON list of text (FACTORY_DATA_ARGV)")
    where = given.get("cwd") or str(cwd)
    if not Path(where).is_dir():
        raise StepError(f"the folder {where} is not on this machine")
    if why := module.refuses(argv, settings.tracker, where):
        raise StepError(why)
    try:
        done = tracker.client(argv, Path(where), given.get("stdin", ""))
    except TrackerError as e:
        raise StepError(str(e)) from None
    record = {"command": f"{module.CLIENT} {shlex.join(argv)}", "cwd": where, "exit": done.returncode,
              "stdout": done.stdout, "stderr": done.stderr}
    said = json.dumps(record, indent=2)
    _result(env, {"summary": said})
    if done.returncode:
        raise StepError(f"{record['command']} exited {done.returncode}: {(done.stderr or done.stdout).strip()}")
    return said
```

The tracker's projection follows through the engine's feed, as for a change made on GitHub.

```python
# plugins/factory/sfactory/tasks/gh.py
"""`factory gh ARGS…`: a `gh` write to the project's GitHub tracker as a flow run (the catalog's gh.run).

The hook in every session routes such a write here; typed by hand it is the same. The arguments are `gh`'s own and
reach it as given: this parses none. It sends them, the folder it is in and, when a word is one of gh's own words for
reading standard input (`-`, or a word ending in `=-` or `@-`), what it was given on stdin; it waits for the run to end
through engine.act and prints what `gh` printed, on the streams it printed them, and exits with its exit. A refusal (a
read, another subject, another repo, a tracker that is not GitHub) or an engine that cannot be reached says why and
exits 1. Reference: docs/factory-sdlc.md.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from ..config import Config

USAGE = "usage: factory gh ARGS…  (a gh write to the project's GitHub tracker, run as a recorded flow run)"
READS_STDIN = re.compile(r"(?:^|[=@])-$")  # gh's words for stdin: `--input -`, `--body-file=-`, `-F body=@-`


def main(argv: list[str], cfg: Config) -> int:
    from .. import engine

    if not argv:
        print(USAGE, file=sys.stderr)
        return 2
    if argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    given = {"argv": json.dumps(argv), "cwd": str(Path.cwd())}
    if any(READS_STDIN.search(w) for w in argv):
        given["stdin"] = sys.stdin.read()
    try:
        got = engine.act(cfg.project, "gh.run", given, wait=True)
    except SystemExit as e:  # no engine installed, or no answer from it: engine.act says which
        print(f"factory gh: {e}", file=sys.stderr)
        return 1
    step = next((o for o in reversed(got.get("outputs") or []) if o["step"] == "run"), None)
    if step is None:
        print(f"factory gh: {got.get('error') or 'the run left nothing'}", file=sys.stderr)
        return 1
    try:
        record = json.loads(step["summary"])
    except ValueError:  # refused before gh ran: the step's note says why
        print(f"factory gh: {step['note'] or step['summary']}", file=sys.stderr)
        return 1
    sys.stdout.write(record["stdout"])
    sys.stderr.write(record["stderr"])
    return int(record["exit"])
```

```python
# plugins/factory/sfactory/engine.py — beside do(): a face's one call that starts an action's flow
def act(project: str, action: str, inputs: dict[str, str], wait: bool = False) -> dict:
    """A catalog action's flow started on the project through the engine's `task act … --json` (the service checks,
    previews and starts it); with `wait`, the run's end and what its steps left: {"ok", "run", "outputs"}, or the
    refusal. The answer is captured from the engine's child process, as `do` captures it."""
    build = current_build()
    if build is None:
        raise SystemExit("factory engine: not installed; run `factory engine install --repo PATH`")
    proc = engine_cli(BUILDS / build / ".venv" / "bin" / "python", "task", "act", "--project", project,
                      "--action", action, "--json", *(["--wait"] if wait else []),
                      *(w for k, v in inputs.items() if v for w in ("--input", f"{k}={v}")), capture=True)
    try:
        answer = json.loads(proc.stdout)
    except json.JSONDecodeError:
        answer = None
    if not isinstance(answer, dict):
        said = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise SystemExit(f"factory engine: {action}: {said[-1] if said else 'no answer'}")
    return answer
```

```python
# plugins/factory/sfactory/cli.py — main(): beside the `task` and `dispatch` branches
    if argv[lead:lead + 1] == ["gh"]:  # its own arguments: they are gh's
        from .tasks import gh as tasks_gh

        return tasks_gh.main(argv[lead + 1:], config_mod.load(_root(Path(argv[1]) if lead else None)))
```

```python
# engine/engine/cli.py — the parser: `--wait` beside `--json` on the three (the `task act`, `task plan` and `act` parsers)
        t.add_argument("--wait", action="store_true", help="wait for the run to end and print what its steps left")

# cmd_task(): after `done = await asyncio.to_thread(api.perform, entry, ctx, fields)`
    if a.wait:
        return await _wait(client, done, a.json)


async def _wait(client: Client, done: Any, as_json: bool) -> int:
    """The run's end, as its workflow says it (no timer, no poll), then what its steps left. 0: the run succeeded."""
    ok = True
    try:
        await client.get_workflow_handle(done.workflow_id).result()
    except Exception:  # temporalio's WorkflowFailureError: the run failed; its steps' notes say why
        ok = False
    left = ops.run_outputs(done.run) if done.run else []
    if as_json:
        print(json.dumps({"ok": ok, "run": done.run, "outputs": left}))
    else:
        print("\n".join(str(o["summary"] or o["note"]) for o in left))
    return 0 if ok else 1
```

The build checks `handle.result()` and `done.run` against the engine's `flow_acts` and `api.perform`'s result as they are, and keeps the shape: the wait is the workflow's own result, never a loop.

```python
# plugins/factory/sfactory/agentresult.py — `LEAD` moves here from guard (its `_LEAD`), which imports it for LANDING;
# beside `simple_commands`, which becomes the texts of `command_spans`
# Where a shell command starts: the line's start, `$(`, `(`, a backtick or the quote after `sh -c`, then any `VAR=x`
# assignments and a path. Owned here, beside the simple commands, so the hook and the kinds' tables share it.
LEAD = r"(?:^|\$\(|[(`]|\s-c\s+['\"])\s*(?:\w+=\S*\s+)*(?:\S*/)?"
_RUN = re.compile(r"(?:(?!&&|\|\|)[^;|\r\n])+")


def blank_heredocs(command: str) -> str:
    """The command with each heredoc's body and its end word blanked (spaces; line ends kept), so an offset in the
    result is an offset in `command`."""
    out, end = [], ""
    for line in command.splitlines(keepends=True):
        text = line.rstrip("\r\n")
        if end:
            out.append(" " * len(text) + line[len(text):])
            if text.strip() == end:
                end = ""
            continue
        out.append(line)
        if match := _HEREDOC.search(text):
            end = match.group(1)
    return "".join(out)


def command_spans(command: str) -> list[tuple[int, str]]:
    """(offset in `command`, text) of each simple command a shell line runs: heredoc bodies dropped, split at newlines,
    `;`, `&&`, `||` and `|`. The client refuses a line when any part is not allowed, so it is the parts that need a
    rule, not the line."""
    return [(m.start() + len(m.group()) - len(m.group().lstrip()), m.group().strip())
            for m in _RUN.finditer(blank_heredocs(command)) if m.group().strip()]


def simple_commands(command: str) -> list[str]:
    """The simple commands a shell line runs (`command_spans`' texts)."""
    return [text for _, text in command_spans(command)]
```

```python
# plugins/factory/sfactory/projectfacts.py
"""What the PreToolUse hook reads of a project, with the standard library only, so it stays fast on a command it
passes: whether the repo is managed (`.factory.toml` at its checkout root) and the tracker kind and options of
`<sdlc dir>/tasks.toml`. It owns the names `config` and `tasks/settings` take: `.factory.toml`, the `.factory` default
and `tasks.toml`. `config.load` and `tasks/settings` read the whole project and are too heavy for every `gh` line.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CONFIG_NAME = ".factory.toml"  # config.CONFIG_NAME
SDLC_DIR = ".factory"  # [sdlc] dir's default, config.Sdlc.dir
TASKS_FILE = "tasks.toml"  # tasks/settings.FILE


@dataclass(frozen=True)
class Managed:
    """A repo the factory manages, as the hook sees it."""

    root: Path
    tracker_kind: str = ""  # "" when the project keeps no tracker through the factory (no tasks.toml)
    tracker: Mapping[str, Any] = field(default_factory=dict)  # [tracker] less kind and map, as the adapter takes it


def root_of(cwd: str | None) -> Path | None:
    """The checkout root of `cwd` (the nearest folder at or above it holding `.git`) when it has `.factory.toml`, as
    `config` takes it; None when the repo is not managed by the factory."""
    here = Path(cwd or ".").resolve()
    root = next((d for d in (here, *here.parents) if (d / ".git").exists()), None)
    return root if root is not None and (root / CONFIG_NAME).is_file() else None


def load(cwd: str | None) -> Managed | None:
    """The hook's view of the repo of `cwd`; None when it is not managed. A `.factory.toml` or `tasks.toml` that does
    not read gives no tracker (`factory task check` names it)."""
    root = root_of(cwd)
    if root is None:
        return None
    try:
        raw = tomllib.loads((root / CONFIG_NAME).read_text())
        sdlc = raw.get("sdlc") if isinstance(raw.get("sdlc"), dict) else {}
        tracker = tomllib.loads((root / str(sdlc.get("dir", SDLC_DIR)) / TASKS_FILE).read_text()).get("tracker")
    except (OSError, tomllib.TOMLDecodeError):
        return Managed(root)
    if not isinstance(tracker, dict) or not isinstance(tracker.get("kind"), str):
        return Managed(root)
    return Managed(root, tracker["kind"], {k: v for k, v in tracker.items() if k not in ("kind", "map")})
```

```python
# plugins/factory/sfactory/config.py — the import, the name and Sdlc.dir's default, each in its place
from . import trackerfacts

CONFIG_NAME = trackerfacts.CONFIG_NAME

    dir: str = trackerfacts.SDLC_DIR  # in class Sdlc: repo-relative folder: processes/*.json, gates.json, blocks/*.toml
```

`tasks/settings.py`: `FILE = trackerfacts.TASKS_FILE` (imported from `..trackerfacts`).

```python
# plugins/factory/sfactory/runenv.py — Config is used in annotations alone (the module has `from __future__ import
# annotations`), so the hook's path guard → suite → runenv no longer loads config and all it imports
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .config import Config
```

```python
# plugins/factory/sfactory/tasks/around/__init__.py
"""The writes a session can make to the project's tracker with the tracker's own client, and how the hook routes them:
a write a kind's table knows has its client's word replaced by the kind's route (GitHub: `factory gh`, the catalog's
gh.run), so it is a flow run with a record. Nothing else of the command changes. This part names no tracker.

Which writes a client makes is the tracker kind's fact: one module per kind beside this one, named as the port
registers the kind (`github` → around/github.py), with the words a write starts with (`SHAPE`), its client's name
(`CLIENT`), the face and action that run a routed call (`ROUTE`, `ACTION`), its rows (`WRITES`), the calls in a simple
command (`calls`), what one call writes (`found`), whether that lands in the project's tracker (`ours`) and the step's
check (`refuses`). Running the client is the adapter's (port.Client). A kind with no module has none the hook knows.
Imported by the hook (after its cheap match) and by the `gh.run` step: no adapter, no config, standard library only.
tests/test_trackerwrites.py holds each module to a registered kind, each row's action to the catalog and each row's
command to the CLI's parser.
"""

from __future__ import annotations

import importlib
import importlib.util
import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from types import ModuleType
from typing import Any

from ...agentresult import blank_heredocs, command_spans

_QUOTED_LEAD = re.compile(r"\s-c\s+['\"]\s*$")  # the quote after `sh -c`: what the quote holds is a command


@dataclass(frozen=True)
class Write:
    what: str  # the write, in words ("close an issue as not planned")
    action: str  # the catalog action that is the same change; "" when the factory has none yet
    command: str  # the factory command, `{key}` the task the write named (KEY when it named none); parses as typed
    note: str = ""  # words after the command, `{key}` as above


@dataclass(frozen=True)
class Found:
    write: Write
    key: str  # the task the command names, or "KEY"
    target: str  # the tracker the command names (GitHub: owner/name); "" when it names none: the route runs it in the
    # tracker's own (the adapter's place, which the client is given; GitHub: as GH_REPO), so the hook routes it only
    # where the client as typed would take it there too (`ours`); the folder is only where the client runs


@dataclass(frozen=True)
class Call:
    at: int  # where the client's word starts in the simple command
    size: int  # its length (`gh`, or a path to it)
    words: tuple[str, ...]  # the arguments after it, less the repo flag
    repo: str  # the repo the call's own flag names, "" for none


@dataclass(frozen=True)
class Routed:
    command: str  # the command to run: the original with each routed client word replaced
    found: tuple[Found, ...]  # each write routed
    left: tuple[Found, ...] = ()  # writes seen where a word may not be changed (inside a quoted string)
    client: str = ""  # the kind's CLIENT
    route: str = ""  # the kind's ROUTE
    action: str = ""  # the kind's ACTION

    @property
    def changed(self) -> bool:
        return bool(self.found)

    def context(self) -> str:
        said = []
        for hit in dict.fromkeys(self.found):
            row = hit.write
            typed = (f" The same change, typed, on any tracker: `{row.command.replace('{key}', hit.key)}` ({row.action})."
                     if row.action else " No typed action does this yet.")
            note = f" ({row.note.replace('{key}', hit.key)})" if row.note else ""
            said.append(f"factory: this write ({row.what}) ran as `{self.route} …`, a flow run with its record "
                        f"({self.action}).{typed}{note}")
        for hit in dict.fromkeys(self.left):
            said.append(f"factory: a write ({hit.write.what}) sits inside a quoted string and was left as typed: run it "
                        f"as `{self.route} …` to have it recorded.")
        return " ".join(said)


def kind_module(kind: str) -> ModuleType | None:
    """The module of the tracker kind's writes; None when the kind has none the hook knows."""
    name = f"{__name__}.{kind}"
    return importlib.import_module(name) if kind.isidentifier() and importlib.util.find_spec(name) else None


def _outside_quotes(before: str) -> bool:
    """Whether the text before a word leaves no quote open, or ends in the quote of `sh -c`."""
    if _QUOTED_LEAD.search(before):
        return True
    try:
        shlex.split(before)
    except ValueError:
        return False
    return True


def route(command: str, kind: str, tracker: Mapping[str, Any], cwd: str) -> Routed | None:
    """The command with each tracker write of the kind's client routed through the kind's route; None when it has none."""
    module = kind_module(kind)
    if module is None:
        return None
    blanked = blank_heredocs(command)
    sites, found, left = [], [], []
    for offset, part in command_spans(command):
        for call in module.calls(part):
            hit = module.found(call.words, call.repo)
            if hit is None or not module.ours(hit, tracker, cwd):
                continue
            at = offset + call.at
            if _outside_quotes(blanked[:at]):
                sites.append((at, call.size))
                found.append(hit)
            else:
                left.append(hit)
    if not found and not left:
        return None
    out = command
    for at, size in reversed(sites):
        out = out[:at] + module.ROUTE + out[at + size:]
    return Routed(out, tuple(found), tuple(left), module.CLIENT, module.ROUTE, module.ACTION)


def answer(routed: Routed, tool_input: Mapping[str, Any]) -> dict[str, Any]:
    """The PreToolUse answer: the whole tool input with the new command, allowed, and what ran as what, in context."""
    out: dict[str, Any] = {"hookEventName": "PreToolUse", "additionalContext": routed.context()}
    if routed.changed:
        out |= {"permissionDecision": "allow",
                "permissionDecisionReason": f"the factory runs a {routed.client} write to the project's tracker as a "
                                            f"flow run ({routed.action})",
                "updatedInput": {**tool_input, "command": routed.command}}
    return {"hookSpecificOutput": out}
```

```python
# plugins/factory/sfactory/tasks/around/github.py
"""`gh` and the writes it makes to GitHub Issues, the tracker tasks/providers/github.py keeps (tasks/around/__init__.py
says what a kind's module holds).

Each row: the write, the catalog action that is the same change, the factory command that runs it, and the `gh`
subcommands, `gh api` paths and GraphQL mutations that make it. Reads (`gh issue list|view|status`, `gh pr …`, a GET)
are in no row; nor are `gh pr comment`, GraphQL `addComment` and the Labelable mutations, which reach pull requests.
The table decides whether a call is a tracker write (to route it, or to let `gh.run` run it); it reads a flag only to
classify a call (its repo, its method, a close's reason) and never builds or changes one. Running `gh` is the adapter's
(providers/github.py `client`, through sfactory/gh.py, which alone says whom gh acts as).
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ...agentresult import LEAD
from . import Call, Found, Write

CLIENT = "gh"
SHAPE = re.compile(r"\bgh\s+(?:issue|api|label|-R|--repo)\b")  # what a write starts with; guard.TRACKER_SHAPE and
# hooks.json's prefilter are literal copies, which tests/test_trackerwrites.py holds to it
ROUTE = "factory gh"  # the face that runs a routed call (tasks/gh.py)
ACTION = "gh.run"  # the catalog action it starts
BODY_FLAGS = {"-f", "-F", "--field", "--raw-field", "--input"}  # given with no method, `gh api` sends POST
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
REPO = r"repos/[^/]+/[^/]+/"


@dataclass(frozen=True)
class GhWrite(Write):
    gh: tuple[str, ...] = ()  # `gh <a> <b>` subcommands that make it
    api: str = ""  # a regex on the `gh api` path (no leading slash) that makes it
    methods: frozenset[str] = WRITE_METHODS
    graphql: tuple[str, ...] = ()  # the mutations that make it
    reason: str = ""  # only when closed with this reason (`--reason`, GraphQL `stateReason`); "" for any


WRITES: tuple[GhWrite, ...] = (
    GhWrite("create an issue", "task.create", 'factory task new --title "…" --body-file F --blocked-by A,B',
            gh=("issue create",), api=REPO + "issues", methods=frozenset({"POST"}), graphql=("createIssue",)),
    GhWrite("change an issue", "task.update", 'factory task change {key} --title "…" --body-file F --blocked-by A,B',
            gh=("issue edit",), api=REPO + r"issues/\d+(/labels(/.*)?)?", graphql=("updateIssue",)),
    GhWrite("link issues as blocked-by", "task.update", "factory task change {key} --blocked-by A,B",
            api=REPO + r"issues/\d+/dependencies/blocked_by(/.*)?", graphql=("addBlockedBy", "removeBlockedBy")),
    GhWrite("close an issue as not planned", "task.drop", 'factory task drop {key} --reason "…"',
            gh=("issue close",), graphql=("closeIssue",), reason="not planned"),
    GhWrite("close an issue as completed", "", "factory task show {key}",
            note="a task is done when the pull request that says `Closes #{key}` merges",
            gh=("issue close",), graphql=("closeIssue",)),
    GhWrite("comment on an issue", "task.note", "factory task note {key} --body-file F",
            gh=("issue comment",), api=REPO + r"issues/\d+/comments", methods=frozenset({"POST"})),
    GhWrite("reopen an issue", "", "factory task change {key}", gh=("issue reopen",), graphql=("reopenIssue",)),
    GhWrite("delete, transfer, lock or pin an issue", "", 'factory task drop {key} --reason "…"', note="to end it",
            gh=("issue delete", "issue transfer", "issue lock", "issue unlock", "issue pin", "issue unpin"),
            graphql=("deleteIssue", "transferIssue", "lockLockable", "unlockLockable", "pinIssue", "unpinIssue")),
    GhWrite("edit or delete a comment", "", "factory task note {key} --body-file F", note="a new note",
            api=REPO + r"issues/comments/\d+", methods=frozenset({"PATCH", "DELETE"}),
            graphql=("updateIssueComment", "deleteIssueComment")),
    GhWrite("make an issue part of another", "", 'factory task new --title "…" --parent {key}', note="for a new task",
            api=REPO + r"issues/\d+/sub_issues?", graphql=("addSubIssue", "removeSubIssue")),
    GhWrite("change milestones or labels", "", "factory task setup", note="makes the labels and milestones the mapping needs",
            gh=("label create", "label edit", "label delete", "label clone"), api=REPO + r"(milestones|labels)(/.*)?",
            graphql=("createMilestone", "updateMilestone", "deleteMilestone", "createLabel", "updateLabel", "deleteLabel")),
)

_CALL = re.compile(LEAD + r"gh\s")  # gh where a command starts (agentresult.LEAD), so a commit message naming one passes
_WORD = re.compile(r"[^\s'\"`(]*gh$")  # the client's word as the shell reads it: `gh`, or a path to it
_ISSUE = re.compile(r"^(?:#?(\d+)|https://github\.com/([^/\s]+/[^/\s]+)/issues/(\d+))/?$")
_TARGET = re.compile(r"^repos/([^/]+/[^/]+)/")


def _flag(words: Sequence[str], *names: str) -> str:
    """The value of the first of the flags `names` (`-R x`, `--repo x`, `--repo=x`), or ""."""
    for i, w in enumerate(words):
        if w in names and i + 1 < len(words):
            return words[i + 1]
        if "=" in w and w.split("=", 1)[0] in names:
            return w.split("=", 1)[1]
    return ""


def _repo(value: str) -> str:
    """owner/name of a `-R` value or a path's repo (`owner/name`, `HOST/owner/name`, a URL); "" for none or for gh's
    `{owner}/{repo}` placeholders (the checkout's)."""
    parts = [p for p in value.removesuffix(".git").split("/") if p]
    return "" if len(parts) < 2 or "{" in value else "/".join(parts[-2:])


def _strip_repo(words: Sequence[str]) -> tuple[list[str], str]:
    """The words without `-R/--repo` (anywhere among them), and the repo that flag names."""
    kept, skip = [], False
    for w in words:
        if skip or w.startswith("--repo="):
            skip = False
            continue
        skip = w in ("-R", "--repo")
        if not skip:
            kept.append(w)
    return kept, _repo(_flag(words, "-R", "--repo"))


def calls(part: str) -> list[Call]:
    """Each gh call that starts a command in this simple command. An unparseable quote falls back to whitespace words."""
    found = []
    for match in _CALL.finditer(part):
        word = _WORD.search(part[:match.end() - 1])
        if word is None:
            continue
        rest = part[match.end():]
        try:
            words = shlex.split(rest)
        except ValueError:
            words = rest.replace("'", " ").replace('"', " ").split()
        words = [w.rstrip(")`") for w in words]  # a `$( … )` or backtick call ends at its close
        kept, repo = _strip_repo(words)
        found.append(Call(word.start(), len(word.group()), tuple(kept), repo))
    return found


def _key(words: Sequence[str]) -> tuple[str, str]:
    """The task a gh command names and the repo its URL names: the first argument that is wholly a number, `#N` or an
    issue's URL, so a flag's value such as `--title "fix 3"` is no key; ("KEY", "") when none."""
    for w in words:
        if m := _ISSUE.match(w):
            return m[1] or m[3], m[2] or ""
    return "KEY", ""


def _method(words: Sequence[str]) -> str:
    for i, w in enumerate(words):
        if w in ("-X", "--method") and i + 1 < len(words):
            return words[i + 1].upper()
        if w.startswith("--method="):
            return w.split("=", 1)[1].upper()
    return "POST" if BODY_FLAGS & set(words) else "GET"


def _api(words: Sequence[str], repo: str) -> Found | None:
    """The write a `gh api …` makes (`words` start at `api`). The path is the word that is `graphql` or starts with
    `repos/`, so a flag's value (`-X POST`, `-f body=…`) is never taken for it."""
    path = next((w.lstrip("/").split("?")[0] for w in words[1:] if w == "graphql" or w.lstrip("/").startswith("repos/")), "")
    if path == "graphql":
        query = " ".join(words)
        if "mutation" not in query:
            return None
        reason = "not planned" if re.search(r"stateReason\s*:\s*NOT_PLANNED", query) else ""
        row = next((w for w in WRITES if w.reason in ("", reason)
                    and any(re.search(rf"\b{name}\b", query) for name in w.graphql)), None)
        return Found(row, "KEY", repo) if row else None  # a mutation names nodes, not a repo: the checkout's
    method = _method(words)
    row = next((w for w in WRITES if w.api and method in w.methods and re.fullmatch(w.api, path)), None)
    if row is None:
        return None
    number, target = re.search(r"issues/(\d+)", path), _TARGET.match(path)
    return Found(row, number[1] if number else "KEY", repo or (_repo(target[1]) if target else ""))


def found(words: Sequence[str], repo: str) -> Found | None:
    """The tracker write one call makes (its words less the repo flag, the repo that flag names), the task it names and
    the repo it targets; None when it makes none."""
    if len(words) >= 2:
        sub, reason = f"{words[0]} {words[1]}", _flag(words, "-r", "--reason").lower()
        row = next((w for w in WRITES if sub in w.gh and w.reason in ("", reason)), None)
        if row:
            key, at = _key(words[2:])
            return Found(row, key, repo or at)
    return _api(words, repo) if words and words[0] == "api" else None


def ours(hit: Found, tracker: Mapping[str, Any], cwd: str) -> bool | str:
    """Whether the write lands in the project's tracker (`[tracker] repo`, else the project's id, as the adapter takes
    it): a call that names a repo lands there; a GraphQL write is held by its nodes, at the step; one that names none
    is never guessed (gh's rule, not copied): the answer is the one line that denies it."""
    if hit.host and hit.host.lower() not in identity.GITHUB_HOSTS:
        return False
    mine = str(tracker.get("repo", "") or "") or (identity.of(Path(cwd)) if Path(cwd).is_dir() else "")
    if not mine or not identity.on_github(mine):  # a local id, another forge's: no tracker on GitHub
        return False
    if hit.target or hit.opaque:
        return lands(hit, mine)
    if isinstance(hit, ApiFound):  # gh api takes no -R: its path names the repo
        return f"name the repo: write repos/{mine}/… in the path"
    return f"name the repo: add -R {mine}"


def refuses(argv: Sequence[str], tracker: Mapping[str, Any], cwd: str) -> str:
    """Why `gh.run` may not run these arguments, or "": what is no write to the project's tracker is for `gh` itself."""
    words, repo = _strip_repo(argv)
    hit = found(words, repo)
    line = f"{CLIENT} {shlex.join(argv)}"
    if hit is None:
        return (f"`{line}` is no write to the tracker's issues, comments, links, milestones or labels (a read, or another "
                f"subject): run it with `{CLIENT}` itself")
    if not ours(hit, tracker, cwd):
        return f"`{line}` writes to {hit.target}, not the project's tracker: run it with `{CLIENT}` itself"
    return ""
```

```python
# plugins/factory/sfactory/guard.py — `_LEAD` moves to agentresult as `LEAD` (LANDING imports it); the shape, the route
# and main(). The module docstring says: in every session of a managed repo a `gh` write to the project's tracker is
# routed through `factory gh` (a flow run); the rules for an agent in a run stay as they are.
from .agentresult import LEAD

# The kinds' SHAPEs, literal: the hook may not import the kinds' modules before its cheap match. A test holds it to them.
TRACKER_SHAPE = re.compile(r"\bgh\s+(?:issue|api|label|-R|--repo)\b")


def tracker_route(command: str, cwd: str | None):  # -> tasks.around.Routed | None
    """The command with a write to the project's tracker routed through its kind's route, or None. A repo with no
    `.factory.toml`, or a project with no tracker kept through the factory, is not the hook's."""
    if not TRACKER_SHAPE.search(command):
        return None  # the cheap match first: no file read, no parsing
    from . import trackerfacts
    from .tasks import around

    managed = trackerfacts.load(cwd)
    if managed is None or not managed.tracker_kind:
        return None
    return around.route(command, managed.tracker_kind, managed.tracker, str(cwd or managed.root))


def main() -> int:
    unattended = bool(os.environ.get("FACTORY_RUN"))
    routed = None
    try:
        event = json.load(sys.stdin)
        if event.get("tool_name") not in ("Bash", "Monitor"):
            return 0
        tool_input = event.get("tool_input") or {}
        command = tool_input.get("command", "")
        why = check(command, os.environ.get("FACTORY_DEFAULT_BRANCH", "main"), event.get("cwd")) if unattended else None
        why = why or full_suite(event, command)
        if not why and not unattended:
            try:
                routed = tracker_route(command, event.get("cwd"))
            except Exception:
                routed = None  # the route's own failure: the command runs as typed
    except Exception as exc:
        if not unattended:
            return 0  # an ordinary session is never stopped by the guard's own failure
        print(f"factory guard: could not check the command ({exc}); blocked", file=sys.stderr)
        return 2
    if why:
        print(f"factory guard: blocked `{command[:120]}` — {why}", file=sys.stderr)
        return 2
    if routed is not None:
        from .tasks import around

        print(json.dumps(around.answer(routed, tool_input)))
    return 0
```

```json
// plugins/factory/hooks/hooks.json — the PreToolUse command (the matcher stays "Bash|Monitor": Monitor needs it for updatedInput)
"command": "set -- \"${FACTORY_ENGINE_STATE:-$HOME/.local/state/solo}\"/driven/*; in=$(cat); case \"$in\" in *'gh issue '*|*'gh api '*|*'gh label '*|*'gh -R'*|*'gh --repo'*) ;; *) [ -n \"$FACTORY_RUN\" ] || [ -e \"$1\" ] || exit 0;; esac; printf '%s' \"$in\" | sh \"${CLAUDE_PLUGIN_ROOT}/launch\" sfactory.guard"
```

## Principles

- principles.reuse: The catalog's actions and flows (`gh.run` is one more, bound to a one-step flow like `task-apply`), `steps.py`'s `context`, `data` and `_result`, the tracker port and its capabilities (`client` beside `comment`), `sfactory/gh.py` `call` for running `gh` (its environment, its liveness bound, hints dropped), the engine's `act` and its workflow result for the wait, `engine.engine_cli`'s capture as `engine.do` uses it, the PreToolUse hook and `sfactory.guard` with its `LEAD`, `agentresult`'s simple commands (now with offsets), `identity.of` for the checkout's origin; the earlier refusal, the `[guard]` setting and its settings module are dropped, not rebuilt. New are `task.note`, `comment`, `client`, `gh.run`, the kinds' tables and `route`, because none of those had a place.
- principles.a-flow: Each of the three typed actions and `gh.run` is a catalog action run by a flow; the hook exists so a session's tracker write becomes one of those runs, with who, when, command, output and exit as the record.
- principles.generic: The actions are written against the port, so GitHub, Jira, memory and commands trackers take `comment`, and only a tracker with a `client` offers `gh.run`. The route is too: its generic part (`tasks/around/__init__.py`) names no tracker and reads the client, route and action from the kind's module; it serves the tracker the project's `tasks.toml` names, by that kind's own module; a repo without `.factory.toml`, a project without `tasks.toml`, a Jira tracker and a write to another repo are untouched; no project is named.
- principles.root-cause: The class is "a session changes the factory's tracker around the factory". The missing actions remove the reason; the route removes the means for every write the tracker's client can make to it, not the nine seen, and turns it into a run instead of a refusal; the credential task then closes the door at GitHub.
- principles.simple: One capability each for comment and client, one action each, one table per tracker kind, one prefix; no setting, no MCP server, no `gh` rewriter beyond the one word, no CLAUDE.md line.
- principles.prior-art: Claude Code's PreToolUse contract (`updatedInput` with `permissionDecision: "allow"`, `additionalContext`) is the mechanism. Kubernetes admission's mutating webhooks, which change a request rather than reject it, are the pattern for the route: taken, the change of the request in flight and the note of what was changed; left, a webhook's power to edit any field (here one word only). sudo's command log is the pattern for the escape hatch: taken, the command run exactly as given and recorded with who, when, the command and its exit; left, its policy file (the kind's table decides what may run). A PATH shim and a read-only token were weighed and left out (decisions table).
- principles.scales: A new `gh` write is one row; a new tracker kind is one module in `tasks/around/` (its `SHAPE`, `ROUTE`, `ACTION`, table and `refuses`), its adapter's `client`, and its shape added to `guard.TRACKER_SHAPE` and the `hooks.json` prefilter, which a test holds to every module's `SHAPE`; a new adapter is held by the contract test.
- principles.a-setting: None, and why: the earlier `[guard] tracker_writes` chose between refusing and allowing around the factory; the one refusal left only asks for the repo to be named and never trades a recorded write for an unrecorded one, so a second behaviour would still only restore the unrecorded write this task ends (decisions table, "No setting"). How many `factory gh` run at once follows the flow's own `parallel` and the engine's settings; no new number.
- principles.one-owner: Each kind's module owns its writes, its shape and its commands; `sfactory/gh.py` `env()` owns whom `gh` acts as, for the typed actions and `factory gh` alike; the adapter owns running the client; the CLI's parser owns the flags, which a test parses each row's command with; the catalog owns the actions; `trackerfacts` owns `.factory.toml`, `.factory` and `tasks.toml`, which `config` and `tasks/settings` import; `agentresult.LEAD` owns where a command starts; `agentresult.command_spans` owns the simple commands and their offsets; the table is the one list the hook and the step both read.
- principles.one-pattern: No page of its own: `gh.run` and the typed actions use the Desk's existing generic action forms and the run page.
- principles.decision-first: The context leads with what ran as what (`factory gh …`, a flow run) and then the typed way, in two sentences.
- principles.no-magic-values: The route decides from the command, `.factory.toml`, `tasks.toml` and the table; the wait is the workflow's result, not a timer; the stdin is read when a word of the command is one of `gh`'s own words for it (`-`, `=-`, `@-`), a fact of the command, not a guess; the one-second bound is rule 5's, the project's own contract, not a chosen number.
- principles.code-over-agent: No agent step; the actions, the route, the tables and the steps are code.

## Constraints & Verification

- New files: `trackerfacts.py`, `tasks/around/` and `tasks/gh.py` in `plugins/factory/sfactory/`; standard library only; the hook's path (`guard.py` and, through `suite`, `runenv.py`; `trackerfacts.py`, `agentresult.py`, `tasks/around/__init__.py`, `tasks/around/<kind>.py`) imports none of `config`, `sdlc` or a tracker adapter (it must start fast); `trackerfacts` and `tasks.around` are imported only after `TRACKER_SHAPE` matches; `tasks/around/<kind>.py` only for the project's tracker kind; `tasks/around/` imports nothing of `guard`.
- The kinds' modules are the only lists of tracker writes: `guard.py` has no pattern for one but `TRACKER_SHAPE`, a literal copy of the modules' `SHAPE`s which a test holds to them, as it holds the hook's prefilter. The generic part names no tracker: the client, route and action are the kind's.
- The rewrite changes the routed call's word and nothing else: the command with each `factory gh` put back to the original word is the original, byte for byte (heredocs, quotes, `-F`, `--body-file`, a path to `gh`); the rest of `tool_input` is kept; a call inside a quoted string (other than `sh -c`'s) is never changed, and the context says so.
- A row's `command` always parses with `cli.parser()`; a row with no action says so and still names the nearest command.
- `factory gh` runs `gh` with the arguments as given and parses none; it refuses, with the reason and no process started: no arguments (exit 2, usage), a read, a command of another subject, a write to another repo, a project whose tracker is not GitHub (the port's `client` words), a project with no tracker.
- Errors: no `.factory.toml` → pass; no `tasks.toml`, or a tracker kind with no module → pass; a write to another repo → pass; an unreadable `tasks.toml` → no tracker, and `factory task check` names it; an unparseable quote → whitespace words; an exception in the route (a git call that fails in `ours`, say) → exit 0 and no output, the command runs as typed; in a run the guard stays as it is: fail-closed, no route, every existing rule.
- A `gh` that exits non-zero fails the run with its words, and `factory gh` prints its output on its own streams and exits with its code; an unreachable engine, a refused action or a step that refused before `gh` ran says why on stderr and exits 1; no arguments prints the usage on stderr and exits 2, `--help` on stdout and exits 0. `factory gh` reads the engine's answer through `engine.act`, captured from the child process, never from its own stdout.
- Whom `gh` acts as is `sfactory/gh.py` `env()` alone: no other code sets `gh`'s environment, and the GitHub adapter's transport and `client` both run `gh` through `gh.call`.
- `task.note` with an empty body is refused (`StepError`, and the catalog's `required`). A tracker without `comment` is refused with `port.require`'s words.
- Do not parse `gh`'s flags to build or change a command (they are read only to classify a call: its repo, its method, a close's reason); do not route `gh pr …`, `gh pr comment`, a GraphQL `addComment` or the Labelable mutations; do not add a setting; do not touch the run-only rules or the lane's `LANDING`.
- A `gh api` POST to `issues/N/comments` or a write to `issues/N/labels` is routed even when N is a pull request of the tracker's repo (to those endpoints a pull request is an issue); `gh pr comment` and `gh pr edit --add-label` are the way for one.
- No sleeps in tests, and no test runs the real `gh`: every test that reaches a `gh` call uses a stub `gh` (the `[tracker] gh` setting, or a stub first on PATH). The speed test runs the real hook command (`hooks.json`'s) on commands it passes and asserts rule 5's bound; the modules it imports are checked beside it.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `comment` on every adapter | `tests/test_tracker_port.py` | tools (contract) | A note reads back last with its text, author and time; an empty note and a missing task are refused; an adapter without `comment` in `can` skips; an adapter has `client` in `can` exactly when it is a `port.Client` |
| 2 | Stand-ins take a comment | `tests/tracker_standins.py` | fixture | GitHub's comments endpoint, Jira's comment endpoint, the commands script's `comment` operation |
| 3 | Apply a note, a body, blocked-by | `tests/test_backlog.py` | tools | `steps.apply` adds the note once when run twice; changes the body; sets and clears `blocked_by` on create and update; the action list holds `task.note` and `gh.run`. Refused, each with its words and the tracker unchanged: a note with no run task, an empty body, a tracker without `comment` |
| 4 | CLI to actions | `tests/test_backlog.py` | tools | `note`, `change --body-file --blocked-by` and `new --blocked-by` call `_act` with those inputs; a `--body-file` that does not exist exits non-zero naming the file and starts no run |
| 5 | The faces | `engine/tests/test_backlog_engine.py` | tools | Through the API's action table, `task.note` and `task.update` with `blocked_by` run `task-apply` on the memory stand-in and read back with the note last and the blocked-by keys; `gh.run` runs `gh-run` on a GitHub-kind stand-in project (`[tracker] kind = "github"`, its `gh` setting a stub `gh` in the test's `bin` folder that records its argv, cwd and stdin), and the stub's record is what was sent; the Desk's confirm form shows `Blocked by`; `task.note` is not offered, with its reason, for a tracker without `comment`, nor `gh.run` (the `client` refusal) on the commands or memory project, where it is not run |
| 6 | The table against the catalog, the CLI and the port | `tests/test_trackerwrites.py` | tools | Every module in `tasks/around/` names a kind `port.kinds()` registers, has `SHAPE`, `CLIENT`, `ROUTE`, `ACTION`, `WRITES`, `calls`, `found`, `ours` and `refuses`, and its `ACTION` is a catalog action that needs `client`; each row's command, `{key}` filled, parses with the real `cli.parser()` and its verb runs the row's action; each row with an action names a catalog action; `guard.TRACKER_SHAPE` and the hook's prefilter match each module's `SHAPE` on its rows' subcommands; `tasks/around/__init__.py` holds no kind's word (`gh`, `factory gh`, `gh.run`); `trackerfacts.load`'s tracker agrees with `tasks/settings.parse` on the same file; `config.CONFIG_NAME`, `config.Sdlc.dir` and `tasks/settings.FILE` are `trackerfacts`'s; `agentresult.simple_commands` gives what it gave and `guard.LANDING` still matches what it matched |
| 7 | The rewrite, byte for byte | `tests/test_trackerwrites.py` | tools | For each of: `gh issue close 1 --reason "not planned"`, a quoted `--title 'it'"'"'s "x"'`, a `--body-file F`, a `-F body=@F`, `gh issue comment 1 --body-file - <<'EOF' … EOF` whose body names `gh issue close 2`, `gh api repos/o/r/issues/1/comments -F body=@- <<'EOF' … EOF`, `a && gh … \| tee x`, `VAR=x gh …`, `sh -c 'gh …'`, `x=$(gh …)`, `/usr/bin/gh …`: the routed command with each `factory gh` put back to the word it replaced equals the original, byte for byte; the heredoc body is untouched. For the calls spelled `gh` that start a word outside quotes (`gh issue close …`, `a && gh …`, `VAR=x gh …`, the two heredoc cases), also `shlex.split` of the routed command equals the original's words with `factory` inserted |
| 8 | What is routed, what passes | `tests/test_trackerwrites.py` | tools | Routed: close not planned (context names `factory task drop 1 --reason`), close completed (context names no action, `factory task show 1` and the merge), a close with no number (context names `KEY`), `gh api -X POST repos/o/r/issues/1/comments`, `api` with `-f` and no method, `gh issue edit --title "fix 3" 7` (context names `factory task change 7`), `issues/1/labels`, blocked-by and sub-issue paths, mutations (`closeIssue` with and without `stateReason: NOT_PLANNED`), `-R` naming the tracker's repo. Untouched, no output: `gh issue list\|view`, `gh pr view 1`, `gh api` GET, `gh pr comment`, `addComment`, `addLabelsToLabelable`, `git commit -m "… gh issue close 1"`, `echo "gh issue close 1"`, `gh -R other/repo issue close 1`, a close in a Jira-tracked project and one with no `tasks.toml`. Left as typed with the context: a call inside a multi-line `--body "…"` and in `echo "$(gh issue close 1)"`; an unbalanced quote |
| 9 | The answer | `tests/test_trackerwrites.py` | tools | `answer` carries `hookEventName`, `permissionDecision: "allow"`, `updatedInput` with the new command and every other `tool_input` key as it was, and a context naming the kind's route and action and the typed command; with nothing changed, context only |
| 10 | The hook in a session | `tests/test_sfactory.py` | tools | A managed GitHub-tracked repo answers a write with the rewrite, exit 0; reads and other commands print nothing; an unmanaged repo, a folder below a stray parent `.factory.toml` and a Jira-tracked repo print nothing; a broken event exits 0 with no output; a `tracker_route` that raises exits 0 with no output; the Monitor tool is routed as Bash |
| 11 | The hook in a run | `tests/test_sfactory.py` | tools | With `FACTORY_RUN` set: `gh issue close 1` is not rewritten; `gh api -X POST …` is still refused (exit 2); a push to the default branch is still refused; a `check` that raises exits 2 |
| 12 | Speed | `tests/test_sfactory.py` | tools | The whole hook command from `hooks.json`, run by `sh` on `gh issue list` and on a line with no tracker-write shape, takes under 1 s (rule 5: the hook's own contract); `python3 -X importtime -m sfactory.guard` on `gh issue list` in a managed repo imports neither `sfactory.config`, `sfactory.sdlc` nor `sfactory.tasks.providers`, and on a line with no shape neither `trackerfacts` nor `sfactory.tasks.around` |
| 13 | The prefilter | `tests/test_sfactory.py` | tools | The extended `test_the_hook_starts_no_python_until_a_chat_drives_a_step`: no shape, no run → no Python, including an event whose cwd holds `github` and whose description says `through`; `gh issue close 1` in the line → Python, stdin passed on |
| 14 | `gh.run`'s step | `tests/test_ghrun.py` | tools | On a GitHub stand-in tracker whose `[tracker] gh` is a stub `gh`: `steps.client` with `argv`, `cwd` and `stdin` runs the stub through the adapter's `client` with exactly those arguments in that folder and stdin, and its result file holds command, cwd, exit, stdout and stderr; one run is one record; a non-zero exit fails the step with the words; a `-F` file and a heredoc body reach the stub as given; a stub that cannot start fails the step with the adapter's words |
| 15 | `gh.run` refuses | `tests/test_ghrun.py` | tools | `steps.client` refuses with the reason and starts no process: `gh issue list`, `gh pr create`, `gh -R other/repo issue close 1`, a project whose tracker is memory or Jira (`client` missing, `port.require`'s words), a project with no tracker, no arguments, a non-list `argv`, a folder that is not there |
| 16 | The face | `tests/test_ghrun.py` | tools | `factory gh` against a stand-in engine CLI that is a real child process (a stub build `python` under a temporary `FACTORY_ENGINE_STATE`, printing a `--wait --json` answer and recording its arguments): it prints the record's stdout on stdout and its stderr on stderr and exits with its `exit`; the hook's rewrite of `gh issue close 1 --reason "not planned"`, run by `sh`, reaches it with that argv; `--body-file - <<'EOF'`, `-F body=@- <<'EOF'` and `--input -` each send the heredoc's bytes as `stdin`, and a command with none of those words reads no stdin; no arguments → usage on stderr, exit 2; `--help` → usage on stdout, exit 0; an answer with `error` and no outputs → the words, exit 1; a step that refused before `gh` ran → its note, exit 1; no engine installed → exit 1 with why |
| 17 | The credential has one owner | `tests/test_ghrun.py` | tools | A patched `sfactory.gh.env` that adds a token is what the stub `gh` sees, both from the adapter's `client` (`gh.run`) and from a typed write (`task.note` through the adapter's transport); nothing else sets `gh`'s environment (the later identity task's seam) |
| 18 | A prefixed `gh issue close` is one run | `engine/tests/test_backlog_engine.py` | tools | On the GitHub-kind stand-in project of row 5, `gh.run` started with the argv the hook's rewrite of `gh issue close 1 --reason "not planned"` gives runs as exactly one `gh-run` run, with its `who` and its record (command, cwd, exit, stdout, stderr), and the stub `gh` saw those arguments |
| 19 | The engine's wait | `engine/tests/test_backlog_engine.py` | tools | `act --wait --json` returns after the run ends with `ok` and the steps' outputs; a failed run gives `ok` false and the step's note; no timer is read |
| 20 | The ports | `engine/tests/test_backlog_engine.py` | tools | `gh.run` is listed by the action table with its inputs and its `client` need, and `engine/tests/test_every_face.py` passes |

Existing fixtures: `Repo` (a temp repo with `.factory.toml`; the hook tests add `.factory/tasks.toml` with `[tracker] kind`), `FakeGitHub`, `FakeJira`, `COMMANDS_SCRIPT`, the contract's `Contract` classes, `isolation`, the engine tests' in-process service (engine tests only: `tests/` runs with the standard library alone, so `tests/test_ghrun.py` stands the engine in at its process boundary).

## Implementation Checklist

1. [x] Add the `comment` and `client` capabilities, `comment` and the `Client` protocol to `plugins/factory/sfactory/tasks/port.py`.
2. [x] Add `env()` to `plugins/factory/sfactory/gh.py` and make `call` take it.
3. [x] Implement `comment` in `plugins/factory/sfactory/tasks/providers/memory.py`.
4. [x] Implement `comment`, the `client` capability and `client` (through `gh.call`) in `plugins/factory/sfactory/tasks/providers/github.py`.
5. [x] Implement `comment` in `plugins/factory/sfactory/tasks/providers/jira.py`.
6. [x] Add the `comment` operation to `plugins/factory/sfactory/tasks/providers/commands.py`.
7. [x] Add the comment endpoints to `tests/tracker_standins.py`, and the `comment` and `client` tests to the contract in `tests/test_tracker_port.py`.
8. [x] Make `runenv`'s `Config` import a type-checking one in `plugins/factory/sfactory/runenv.py`.
9. [x] Create `plugins/factory/sfactory/projectfacts.py` (first drafted under another name); take `CONFIG_NAME` and `[sdlc] dir`'s default from it in `plugins/factory/sfactory/config.py` and `FILE` in `plugins/factory/sfactory/tasks/settings.py`.
10. [x] Move `LEAD` to `plugins/factory/sfactory/agentresult.py` and add `blank_heredocs` and `command_spans` there, `simple_commands` their texts.
11. [x] Create `plugins/factory/sfactory/tasks/around/__init__.py` and `plugins/factory/sfactory/tasks/around/github.py`, and name `around/` in `plugins/factory/sfactory/tasks/__init__.py`.
12. [x] Add the `task.note` branch and the `client` step to `plugins/factory/sfactory/tasks/steps.py`.
13. [x] Add `task.note`, `gh.run` and the `blocked_by` inputs to `plugins/factory/sdlc/catalog.toml`, update `plugins/factory/sdlc/blocks/task-apply.toml`, and create `plugins/factory/sdlc/blocks/gh-run.toml` and `plugins/factory/sdlc/flows/gh-run.json`.
14. [x] Add `note`, `--body-file` and `--blocked-by` to `plugins/factory/sfactory/tasks/cli.py`.
15. [x] Import `LEAD` from `agentresult` and add `TRACKER_SHAPE`, `tracker_route` and the new `main` to `plugins/factory/sfactory/guard.py`.
16. [x] Add `--wait` to `engine/engine/cli.py`.
17. [x] Add `act` to `plugins/factory/sfactory/engine.py`.
18. [x] Create `plugins/factory/sfactory/tasks/gh.py` and route `factory gh` to it in `plugins/factory/sfactory/cli.py`.
19. [x] Change the hook command in `plugins/factory/hooks/hooks.json`.
20. [x] Document the route and `factory gh` in `docs/factory-sdlc.md`.
21. [x] Write `tests/test_trackerwrites.py` and `tests/test_ghrun.py`; the hook, run, speed and prefilter tests in `tests/test_sfactory.py`; the apply and CLI tests in `tests/test_backlog.py`; the faces, one-run and wait tests in `engine/tests/test_backlog_engine.py`.
22. [x] Run `python3 -m unittest tests.test_trackerwrites tests.test_ghrun tests.test_tracker_port tests.test_backlog tests.test_sfactory`, `PYTHONPATH=plugins/factory python3 -m sfactory sdlc check` and `(cd engine && python -m unittest tests.test_backlog_engine tests.test_every_face)`, and fix what they report.

## Acceptance Criteria

- [x] `factory task change KEY --body-file F`, `factory task note KEY --body-file F` and `factory task new|change --blocked-by A,B` each reach their action with those inputs (`tests/test_backlog.py`), and through the API's action table `task.note` and `task.update` with `blocked_by` run `task-apply` and change the tracker (`engine/tests/test_backlog_engine.py`).
- [x] `catalog.toml` has `task.note` (needs `comment`), `gh.run` (needs `client`) and `blocked_by` inputs on `task.create` and `task.update`; the Desk's form shows `Blocked by`; a tracker without `comment` is not offered `task.note`, one without `client` not `gh.run`, each told why; `engine/tests/test_every_face.py` passes.
- [x] The GitHub, Jira, memory and commands trackers pass the contract's `comment` test (`tests/test_tracker_port.py`).
- [x] In an ordinary session of a GitHub-tracked repo with `.factory.toml`, the hook answers `gh issue close 1 --reason "not planned"` with the same command whose `gh` is `factory gh`, `permissionDecision: "allow"` (the line is that one call; any other line is asked) and a context naming `factory task drop 1 --reason`; the routed command reaches `factory gh` with the same arguments (`tests/test_trackerwrites.py`, `tests/test_ghrun.py`, `tests/test_sfactory.py`) and runs as exactly one `gh-run` run with its who and its record (`engine/tests/test_backlog_engine.py`).
- [x] The rewrite keeps every argument byte for byte: quoting, heredoc bodies, `-F` and `--body-file` arguments, a path to `gh`, `sh -c` and `$(…)`; a call inside another quoted string is left as typed (`tests/test_trackerwrites.py`).
- [x] `gh issue list`, `gh pr view 1`, `gh api` GETs, `gh -R other/repo issue close 1`, a commit message that names `gh issue close 1`, and any `gh` write in a project tracked in Jira or with no `tasks.toml` pass with no output from the hook; in a repo with no `.factory.toml` every `gh` command passes.
- [x] `factory gh` runs the arguments as given, in the caller's folder, with its stdin when a word is `-` or ends in `=-` or `@-` (a heredoc into `--body-file -` or `-F body=@-` reaches `gh`); reads the engine's answer captured from its process; prints `gh`'s stdout and stderr on those streams and exits with its code; no arguments exits 2, `--help` 0; refuses a read, a command of another subject, a write to another repo and a non-GitHub tracker, with the reason and no process (`tests/test_ghrun.py`).
- [x] Whom `gh` acts as is `sfactory/gh.py` `env()` and nowhere else: a change there is what both `factory gh` and a typed write see (`tests/test_ghrun.py`).
- [x] The hook's whole command takes under 1 s on a command it passes, starts no Python for a line with no tracker-write shape, and imports none of `config`, `sdlc` or a tracker adapter (`tests/test_sfactory.py`).
- [x] The hook's own failure never stops a session (exit 0, no output); in a run the guard routes nothing and every run-only rule stays (`tests/test_sfactory.py`).
- [x] No `[guard]` setting exists: `config.declared()` lists none and `docs/factory-toml.md` is unchanged.

## Open Questions

- [ ] (superseded in build, item 1 of the last open question) `permissionDecision: "allow"` skipped the permission prompt the session would show for the whole routed line, not only the `factory gh` part (a line `gh issue close 1 && rm -rf x` would not ask about `rm`); a user's deny or ask rule still applies over it. Recommended: keep `allow`, as asked, because the line was already going to run under the session's mode and the rewrite adds no capability beyond the flow run; if a prompt must stay, the alternative is `ask` with the same `updatedInput`, which shows the person the routed command.
- [ ] Should the table's rows with no action (reopen, close as completed, delete, transfer, lock, pin, comment edits, sub-issues, milestone and label objects) each become a typed action? Recommended: no, because `factory gh` is exactly the recorded way for them; file an action when one is used often.
- [ ] A call that is literal text in a quote other than `sh -c`'s (`--body "a\ngh issue close 2"`) is left as typed, and the context says to run it as `factory gh …`; a call in a command substitution (`echo "$(gh issue close 1)"`) runs, so it is judged as any other call. Recommended: keep, because changing text inside a quote would change an argument; the factory's own GitHub identity (the later task) makes such a plain write fail at GitHub.
- [ ] Should `gh pr comment`, a GraphQL `addComment` and the Labelable mutations be routed? Recommended: no, they reach pull requests, which are not tracker tasks.
- [ ] Writes around a Jira, memory or commands tracker (a Jira CLI, `curl` to its API) are not routed: those kinds have no module yet. Recommended: add a kind's module when a project on it is seen writing around the factory.
- [ ] (changed in build, item 6 of the last open question) The 1 s bound is held by the modules the hook imports, not by a wall clock, so a slow runner cannot fail it.
- [ ] `--wait` is added to the engine's `act` (the engine CLI), not to the API's table: a client of the API reads the run. Recommended: keep, because the wait is how a terminal presents a result, not a capability of its own (rule 12), and the run page and `get` show the same record.
- [ ] The step's result is a JSON text in `summary`, which the run page shows as text. Recommended: keep, because the face needs stdout, stderr and the exit exactly, and the record is the same object a person reads.
- [ ] Inside a run, a `gh issue` write is neither routed nor refused by this task (the run's `gh api` rule still refuses API writes). Recommended: keep, as the ask says the run-only rules stay.
- [ ] `factory gh` sends stdin when a word is one of `gh`'s own words for it (`-`, `=-`, `@-`), not on a probe of whether fd 0 is a pipe or a file. Recommended: keep the word test, because a probe cannot tell a pipe the caller filled from one the Bash tool leaves open, which would block the read; the words are a fact of the command typed, and the face test covers each form.
- [ ] (changed in build, item 5 of the last open question: `guard.tracker_shape()` builds the pattern from the kinds' modules; only the prefilter is literal) `TRACKER_SHAPE` and the `hooks.json` prefilter were literal copies of the kinds' `SHAPE`s, held to them by a test, so a new tracker kind also edits those two lines. Recommended: keep, because the hook may not import the kinds' modules before its cheap match (rule 5); the test fails until both lines cover a new kind.
- [ ] (build) The design's `_RUN` regex for `agentresult.command_spans` splits `a && b` into `a` and `& b` (its lookahead does not consume the separator), which would change `simple_commands` and the lane rule. Built instead: split at the same separators (`&&`, `||`, `;`, `|`, a line end) with their offsets kept, so `simple_commands` gives what it gave (a test holds it). Recommended: keep; the interface and its contract are the design's.
- [ ] (build) The design's `Routed.context` says only "No typed action does this yet" for a row with no action, while its constraint and test 8 ask that such a row still names the nearest command (`factory task show 1` for a close as completed). Built: "No typed action does this yet; the nearest: `<command>`", then the row's note. Recommended: keep.
- [ ] (build) A flow run's workflow does not fail when a step fails: it returns a `FlowResult` whose `state` says how it ended (`flow_acts.started` reads it the same way). `_wait` therefore reads `FlowResult.state` (`ok` or not) through the typed handle instead of catching a failure, and its JSON carries `state` and, when not ok, `error` (the run's summary, or the run named with how it ended). Recommended: keep; it is still the workflow's own result, no timer and no poll.
- [ ] (build) The engine tests run the steps as child processes, which an in-memory board cannot share, so test 5's typed actions run on the fixture's commands stand-in (its operations now include `comment`), and the "not offered" cases rewrite that stand-in without `comment`. A `--body-file` that does not read stops `factory task` naming the file before any run starts (`SystemExit`). Recommended: keep both.
- [ ] (build) The flow's check of the touched tests runs the suite inside the step's environment, where the runner sets `FACTORY_RESULT`; `tests/isolation.py` cleared a run's other variables but not it (nor `FACTORY_PROCESS`, `FACTORY_STEP`, `FACTORY_PROJECT`), so `test_lane` and `test_merge`, which ask whether they run in a step by `FACTORY_RESULT`, failed there. The class is fixed where it lives: `RUN_VARS` names every variable `flow._env` and the step's result give (Files row 35). Recommended: keep.
- [ ] (peer request; item 1 built after review, see the last open question) After the design was approved, another session asked by message for three changes "from reviewing the approved design's own risks". They change the approved design, and a message is not the person's approval, so they were not built. Each is here for the person to decide:
  1. Allow only a line that is one simple command (a single `gh` write); for a compound line (`&&`, `||`, `;`, a pipe, a subshell), rewrite but do not allow, so the normal permission checks judge the whole line. This is the first open question's alternative. Recommended: take it, now: it keeps the record and closes the `gh issue close 1 && rm -rf x` gap at no cost to the common case (one `gh` write per line).
  2. Have `factory gh` read stdin whenever it is not a terminal (`isatty`), dropping the word test. Recommended: no. This decision was weighed and rejected above ("Stdin"): the Bash tool can leave a non-terminal stdin open, so the read would block. The word test covers every form `gh` reads stdin by, and a test sends a heredoc through each form. An empty note is already refused by `task.note`, and a `gh` write with an empty body is `gh`'s own error.
  3. Bound `--wait` by the step's own timeout from its block, and give a non-zero exit naming the run when it ends without a result. Recommended: take the second part, which is built (a run that does not end `ok` exits 1 with the run named in `error`). For the first part, the step already has its block's timeout and the run ends at it, which ends the wait. A second bound on the wait would be the extra number rule 10 forbids.
- [ ] (build, after review) The review's bar sent the build back with 13 findings; each is fixed in this change, where the design's own text said otherwise:
  1. The first open question and peer item 1: a routed line is allowed only when it is the one call and nothing else (one simple command, the call first in it, no expansion, redirection, subshell, pipe or background outside single quotes; a heredoc with a quoted end word is data). Any other line gets the same `updatedInput` with `permissionDecision: "ask"`. Recommended: keep; it closes the `gh issue close 1 && rm -rf x` gap and costs the one-write line nothing.
  2. A GraphQL call counts as a tracker write only when every top-level field of its mutations is one of the rows' (`around/github.py` `mutation_fields`, which drops comments and strings); a query given by file (`-F query=@…`) or by `--input` is none. A call with `--hostname` other than GitHub's is not the tracker's, and `gh.run` refuses a file read on the engine's machine (`-F k=@path`, `--input path`, `--body-file`/`-F path`, `--recover path`) for a caller that sent no folder of its own (`refuses(…, local=)`). Recommended: keep.
  3. gh's own repo, host and token variables (`around/github.py` `ENVIRONMENT`) leave a call as typed when they are assigned on the line before it or set in the hook's environment, and `factory gh` refuses when one is set in its own. A call after a `cd`, `pushd` or `popd` on the same line is left as typed too, since the route runs from the session's folder. Recommended: keep.
  4. With no engine installed on the machine, every write is left as typed with a line saying it is not recorded. The hook reads that through the new light module `sfactory/enginehome.py` (the engine's home and its `current` pointer, which `engine.py` now takes from it), not by importing `engine`. Recommended: keep; this adds a file the Files table does not list, as the review asked.
  5. `trackerfacts.py` is renamed `projectfacts.py` (Files rows 20, 24 and 25 name the old file), because it owns the project's file names, not only the tracker. `guard.TRACKER_SHAPE` is gone: `guard.tracker_shape()` builds it from every kind's `SHAPE`, and only the `hooks.json` prefilter stays literal (the eleventh open question above). `engine.act_args` is the one builder of the `task act|plan` arguments, which `tasks/cli._act` and `engine.act` both use, and `engine._answer` is the one captured call behind `do` and `act`. Recommended: keep.
  6. Tests: the speed test holds rule 5 by what the hook imports, not by a wall clock (the sixth open question above), the source-text test of `gh.env` is removed, and a `.factory.toml` or `tasks.toml` that does not read is covered. Recommended: keep.
- [ ] (build, after the second review) The bar sent the build back with four findings; each is fixed in this change, with its test failing first:
  1. A GraphQL write names nodes, not a repo. `refuses` takes `ask`, one read through the tracker's client (the step passes `tracker.client`), and runs the write only when every node ID its arguments and variables name (an argument `id`, `…Id` or `…Ids`, a variable declared `ID`, a `-f`/`-F` field so named, `input[issueId]` too; `clientMutationId` is the caller's echo) resolves to the tracker's repo. The read is `nodes(ids: […])` with `... on Issue`, `IssueComment`, `Label`, `Milestone` (each `repository { nameWithOwner }`) and `Repository` (`createIssue` and `transferIssue` name a repository by `repositoryId`): one query for all the IDs, the same check as `node(id:)` for each. Refused too: an ID GitHub does not know or that has no repository (a user's, in `assigneeIds`), a variable read from a file or standard input, one that names nodes and has no value, an argument naming an issue by its address (`subIssueUrl`), a write that names no node, and a read that fails. In the hook such a call is `Found.opaque` and asked, never allowed. Recommended: keep; the refusal says to use `gh` itself for what it cannot check.
  2. The step refuses every file read (`--body-file`/`-F path`, `-F k=@path`, `--input path`, `--recover path`) whatever the run's inputs, and `factory gh` replaces the one file a call reads with gh's own word for standard input and sends the file's text (`around/github.py` `through_stdin`); a call that reads two files, a file and stdin, or `--recover` is sent as typed and refused. `refuses(…, local=)` is gone. Recommended: keep.
  3. `GH_CONFIG_DIR` is in `ENVIRONMENT`. 4. Tests hold `--field=body=x` and `--raw-field=body=x` with no `-X` as a POST to the comment row.
- [ ] (build, after the third review) The bar sent the build back with six findings; each is fixed in this change, with its test failing first:
  1. A flag with its value in the same word (`-Rother/repo`, `-F/path`, `-Fbody=@/path`, `-F=x`, `-iFx`, `'-fin[issueId]=X'`), which gh's flag parser takes, is not read: `around/github.py` `attached` finds it, the hook leaves such a call as typed with its reason (`Call.attached`, `around.ATTACHED`), and the step refuses it before anything else. Built as the refusal, not as a rewrite into `-X value`: which shorthand takes a value is each gh command's own fact, and a rewrite would need a hand-kept copy of gh's flag table. Recommended: keep (narrowed after the sixth review gate, below, so a value given as its own word is never taken for such a flag).
  2. The step holds every write to the adapter's own repo (`port.Client.place`: GitHub's `[tracker] repo`, else the project root's origin), never the origin of the folder the run names; a tracker with no GitHub repo refuses every call. The hook, which has no adapter, keeps `[tracker] repo`, else the session checkout's origin. A GraphQL write is held only by its nodes, whatever the folder. Recommended: keep.
  3. The node read is the adapter's: `port.Client.places(ids)` (GitHub: `nodes(ids: $ids)` through the adapter's one GraphQL path, the IDs a variable), and the step passes it with `place` to `refuses`; `node_read` and the response parsing in `around/github.py` are gone. A read that fails is the adapter's `TrackerError`, which the step turns into its refusal. Recommended: keep.
  4. `XDG_CONFIG_HOME` is in `ENVIRONMENT` (gh finds its config folder by `GH_CONFIG_DIR`, then `$XDG_CONFIG_HOME/gh`, then the home folder's). A session that exports it, as many Linux profiles do (often as `~/.config`, gh's own default), has its gh tracker writes left as typed and `factory gh` refused. Recommended: keep for now; if it bites, compare the config folder each names with the engine's instead of the variable's presence.
  5. Tests: the transfer case names a Repository node of another repo (`R_theirs`), and the adapter's `places` reads a Repository's top-level `nameWithOwner` (`tests/test_tracker_port.py`); the engine test reads a refused gh-run step's own `why.text`.
- [ ] (build, after the sixth review gate) The person sent the build back with three findings; each is fixed in this change, with its test failing first:
  1. Item 1 of the entry above cost more than it said: a markdown body given as its own word (`--body "- shipped"`) was refused too, so the hook left it as typed and it wrote around the factory. `attached` now matches only what gh's flag parser reads as shorthands (`^-[^\s-]\S`): `- shipped` and `-1 from me` are values, and `-Rother/repo`, `-F/path`, `-Fbody=@/p`, `-iFx` are still refused. The refusal says "give each flag's value as its own word". Recommended: keep.
  2. Where gh lands is never read from a folder's origin: gh takes its default (`remote.<name>.gh-resolved`) or an `upstream` remote first. The adapter's client runs gh with `GH_REPO` set to its repo (`gh.call(…, repo=)`), and `lands(hit, mine)` compares the call's own target, or lands in `mine` when it names none; `refuses` takes no folder. The hook's `ours` routes a call that names no repo, since `gh.run` lands it in the tracker: in a fork's checkout whose gh default is upstream, a session's `gh issue close 5` closes the tracker's issue 5, not upstream's. Recommended: keep; a write meant for another repo names it (`-R`, a URL, a `repos/…` path) and passes as typed.
  3. A failed read of what a mutation names is tested again at the step: the stub gh answers the nodes read with HTTP 401, the step refuses with "the read of what it names failed" and gh's words, and the mutation never runs.
- [ ] (build, after the seventh review gate) The bar sent the build back with four findings; each is fixed in this change, with its test failing first:
  1. (superseded after the person's merge review, the last entry: no `gh_default`; a write that names no repo is denied) Item 2 of the entry above went too far in the hook: the hook rewrites and allows, and `gh.run` forces `GH_REPO`, so routing every call that names no repo turned a session's `gh issue close 5`, meant for the code's repo when the tracker lives in another (`[tracker] repo = org/backlog`, code in org/app) or for upstream in a fork, into a write to the tracker. The hook's `ours` now routes such a call only when the repo gh as typed would pick in the session's folder is the tracker's (`around/github.py` `gh_default`: `remote.<name>.gh-resolved`, `base` or the repo it names, else upstream, github, origin, then the others, from one `git config` read with no network); otherwise the call is left as typed with a line saying to name the repo (`-R`) to route it. A GraphQL write is still routed whatever the folder, since only its nodes say where it lands. The step is unchanged: it runs gh with `GH_REPO` set to the adapter's repo. Recommended: keep.
  2. `attached` reads each word by its place, as gh's flag parser does: the word after a flag this module reads as taking a value (`around/github.py` `VALUED`: long flags anywhere, `-b -t -F -r` in `gh issue`, `-f -F -X` in `gh api`, `-R` anywhere) is that flag's value, never a flag. So `--body "-Werror now passes"` and `-b "-1.5% slower"` are routed and run, while `-Rother/repo`, `-F/path`, `-Fbody=@/p`, `-iFx` and `gh label create x -f -Rother/repo` (there `-f` is `--force`, which takes none) are still refused. Recommended: keep.
  3. Tests cover the hook in a checkout whose repo is not the tracker's, a fork with `gh-resolved` on upstream and with none, and a named repo held to the origin when the tracker names none. 4. The catalog's `cwd` help, `Found.target` and this design say the folder is only where gh runs.
- [ ] (build, after the eighth review gate) The person sent the build back with three minors; each is fixed in this change, its test failing first where it found a fault:
  1+2. (moot after the person's merge review, the last entry: `gh_default` and the ssh probe are deleted) `gh_default` ranked every remote, so a GitLab `upstream` beside a GitHub `origin` that is the tracker left the call as typed, and a remote on an ssh alias (`git@gh-work:o/r.git`) was never GitHub. As gh does, it now ranks only the remotes on GitHub (`identity.GITHUB_HOSTS`): a host of an scp-style or `ssh://` URL that is not GitHub's is first asked of ssh (`ssh -G -- <alias>`, read locally with no connection, once per alias, only for a write that names no repo), then gh's order and `gh-resolved` apply to those alone; no remote on GitHub is "no GitHub repo". Recommended: keep.
  3. `gh-resolved` naming a repo is tested both ways: origin o/r with `gh-resolved = other/repo` is left as typed and the line names other/repo; origin other/repo with `gh-resolved = o/r` is routed. That test passed before any change: the code was already right and only the test was missing.
- [ ] (build, after the ninth review gate; moot) Its two minors (the ssh alias read only by the hook, so `identity.of` and `gh_default` named one remote two ways; no test of an scp-style remote on another forge or of ssh that can't say) asked to copy one more part of gh's rule. The fix moved `ssh -G` into `identity`, which the tenth gate showed made the project's id depend on what a process can read. Both are moot with the entry below: there is no `gh_default`, no ssh probe, and `identity` is as main has it.
- [ ] (build, after the tenth review gate and the person's merge review) The person sent the build back: fix the class, not the next case. Every round since the sixth gate had found another way `gh_default` differed from gh's own rule for which repo a call that names none acts on (a fork, another forge, an ssh alias, `gh-resolved`), and the last round spread `ssh -G` into `identity`. The tenth gate's three findings (the id differs in the sandbox, which hides `~/.ssh`; branch hosting still says not-GitHub for an alias; tests read the user's ssh config) are moot for the same reason: the rule they judge is gone. Built:
  1. `gh_default` and every ssh alias resolution are deleted, in the hook and in `identity` (`identity.from_remote` and `identity.of` as main has them; `branches/hosts` untouched); the Files table no longer lists `identity.py`, its test or `docs/factory-toml.md`.
  2. A tracker write that names no repo (no `-R/--repo`, no `repos/<owner>/<repo>` path, no issue URL, no GraphQL node) is denied by the hook with one line, `name the repo: add -R <the tracker's repo>` (`[tracker] repo`, else the project's id), never rewritten or allowed (`around/github.py` `ours`, `Routed.refused`, `answer`'s `deny`). Named calls are decided as before; the step's `GH_REPO` pin and node checks stay. It is denied whatever else the call holds (as the eleventh gate asked, the last entry): with a flag whose value is in the same word (`gh issue comment 5 -bhello`, `-Rother/repo`), which is not read, the line also says to give each flag's value as its own word; a call in a command substitution (`echo "$(gh issue close 1)"`) runs even inside double quotes and is denied like any other. Only literal text in a quote (`--body "a\ngh issue close 2"`) is no call and is left as typed. A `gh api` REST path takes no `-R`, so its line is `name the repo: write repos/<the tracker's repo>/… in the path`.
  3. Asked of the person (the run waited for the answer): with no `[tracker] repo`, this repo's own case, the project's id is `identity.of`'s one git call, the only source of it. The person chose: the hook never copies gh's repo rule; it starts no process but that one git call through `identity.of`, never ssh or gh, and reads no other git config. `tests/test_trackerwrites.py` `test_the_hook_starts_no_process_and_reads_no_git_config` holds exactly that: every hook case answers the same with `subprocess.Popen` failing for anything else and every read under `.git` failing; with `[tracker] repo` set no process starts, with it unset only `git remote get-url origin`. A process added to `ours`, or a read of `.git/config`, fails it (both checked).
  4. Tests: `gh issue close 5` with no repo is denied naming `-R o/r` (and `-R org/backlog` when that is `[tracker] repo`, whatever the folder's remotes; the project's id when none), also after a `cd`, with `GH_REPO` set, in a longer line and with no engine; `gh issue close 5 -R o/r` is routed and allowed; `-R other/repo` is left as typed with no output; the hook's own answer through `guard.main` says the same. The tests of gh's rule (forks, `gh-resolved`, ssh aliases) and of `identity`'s alias are removed.
- [ ] (build, after the eleventh review gate) The bar sent the build back with four findings; each is fixed in this change:
  1. A write that names no repo is denied whatever else the call holds. Before, two cases were left as typed and ran unrecorded on gh's own pick: a call with a flag's value in the same word (`gh issue comment 5 -bhello`), and a call inside a quote, even one in a command substitution that runs (`echo "$(gh issue close 1)"`). Now the first is denied with `name the repo: add -R o/r, and give each flag's value as its own word (…)` (`around.ATTACHED_REFUSED`). For the second, `around._literal` tells literal text in a quote, which never runs and is left as typed, from a call in `$( … )` or a backtick, which runs even inside double quotes and is judged as any other: routed when it names the tracker, denied when it names no repo.
  2. `gh api` takes no `-R/--repo`, so its REST write is told `name the repo: write repos/<tracker>/… in the path` (`around/github.py` `ApiFound`, `ours`), and `-R` is never read as naming its repo. With that path and `-R o/r` the call is denied, not routed. The step refuses a repo flag on `gh api` with a line that says to name the repo in the path.
  3. The "No setting" decision, principles.a-setting and REVIEW.md now give the reason that still holds: the one refusal left only asks for the repo to be named.
  4. With no `[tracker] repo` and no tracker on GitHub (a checkout with no origin, so a local id; an origin on another forge; a cwd that is no folder), a call that names no repo passes untouched. `ours` asks `identity.on_github`, the one owner of whether an id is a GitHub repo (`identity.web` only reads it for its guard), so another forge's id (`gitlab.com/o/r`) is no tracker here. Before, it would have been denied with `-R gitlab.com/o/r`. `test_with_no_tracker_on_github_known_a_call_that_names_no_repo_passes_untouched` holds each case. Recommended: keep.
- [ ] (build, after the person's merge answer at approve-merge 5, 'changes') The three minors the twelfth review left at the bar are fixed, each test failing first, and nothing else:
  1. The hook routed a `gh api` call whose path names the tracker's repo and that also carries `-R/--repo` (`gh api repos/o/r/issues/5/comments -X POST -f body=x -R o/r`, `gh api graphql -R o/r …`). The step refuses each one, so each cost a recorded run that ends in a refusal. Now `found` marks such a call `ApiFound.flagged`, and `ours` denies it with the step's own sentence, `around/github.py` `API_REPO_FLAG`, which `refuses` gives too. It applies whatever the flag says (`--repo=x`) and wherever it sits (`gh -R o/r api …`). A call whose path names another repo still passes untouched. `_strip_repo` now returns the flag's value as given, and `found` reads the repo from it with `_repo`. A GraphQL write is an `ApiFound` too (opaque), so the flag is seen on it.
  2. Whether the project's id is a GitHub repo now has its own owner, `identity.on_github(project)`. `web` uses it for its guard, and `ours` asks it instead of building a URL to throw away. This adds `identity.py` and `tests/test_identity.py` back to the change (the Files table dropped them after the tenth gate). Recommended: keep, because the reviewer asked for exactly this owner.
  3. The quote parser's backslash cases are tested, as raw strings: `echo "a\\" && gh issue close 5` is denied (an escaped backslash closes the quote); `echo "a \"; gh issue close 1"` and ``echo "\`gh issue close 1\`"`` are literal text left as typed. With `_literal`'s escape branch deleted, the last two fail; with a backslash after an escape read as escaping again, the first fails.
- [ ] (build, after the thirteenth review gate) The bar sent the build back with five findings; each is fixed in this change, its test failing first where it found a fault:
  1. Whether a `gh api` call carries a repo flag had two tests: the hook's (the flag's value is not empty) and the step's (a word was stripped). A flag with no value (`--repo=`, `-R ""`, a last `-R`) was routed by the hook and refused by the step. Now `_strip_repo` is its one owner: it returns the flag's value as given, or None when the call carries no repo flag (`around.Call.repo` says so). `found` marks `ApiFound.flagged` from that alone, and `refuses` reads the same `hit.flagged` that `ours` reads, in place of its own length comparison. One change from before: a `gh api` read that carries a repo flag is still refused at the step, now as no write to the tracker, the reason that comes first. The three empty forms are denied by the hook with `it {API_REPO_FLAG}` and refused by the step with the same sentence; before the fix, the hook test failed on each.
  2. A `gh api` write to another repo that carries a repo flag (`-R o/r`, `--repo=o/r`) is tested to pass untouched. With the flag check moved above `lands` in `ours`, that test fails (checked).
  3. The design's `ours` sketch and the eleventh gate's item 4 name `identity.on_github` as the owner of whether an id is a GitHub repo.
