# #783: Tasks change only through the factory: description, notes and blocked-by in the CLI, and a guard on gh writes in every session

**Design:** drafting

## Description

A session in a managed repo changed the tracker around the factory with `gh issue` and `gh api` (nine tasks created, edited, closed, linked and commented on), so no change was a flow run and none left a record (rule 9). Two gaps allowed it: the factory has no action to change a task's description, add a note or set blocked-by from its CLI, so `gh` was the only way; and `sfactory.guard` acts only inside a factory run. This task adds the three actions to the one catalog (the Desk, the API and the CLI get them), adds `factory gh ARGS…`, a catalog action that runs a GitHub-tracker `gh` write as a recorded flow run, and makes the hook in every session of a managed repo **route** a `gh` write to the project's tracker through it: the command is prefixed `factory gh`, never refused, so a session's habit becomes a flow run with a record. Which writes a tracker's own client can make is that tracker kind's fact, kept in one module per kind beside the adapters; GitHub's is the first.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/tasks/port.py` | Modify | The `comment` and `client` capabilities and the port's `comment(key, body)` method |
| 2 | `plugins/factory/sfactory/tasks/providers/memory.py` | Modify | `comment` on the in-memory tracker |
| 3 | `plugins/factory/sfactory/tasks/providers/github.py` | Modify | `comment` through the issue's comments endpoint; `client` in `can` |
| 4 | `plugins/factory/sfactory/tasks/providers/jira.py` | Modify | `comment` through the issue's comment endpoint |
| 5 | `plugins/factory/sfactory/tasks/providers/commands.py` | Modify | A `comment` operation a project's commands may declare |
| 6 | `plugins/factory/sfactory/tasks/steps.py` | Modify | `apply` runs `task.note`; the new `client` step runs `gh.run` and records it |
| 7 | `plugins/factory/sfactory/tasks/cli.py` | Modify | `factory task note`, `--body-file` and `--blocked-by` on `change`, `--blocked-by` on `new` |
| 8 | `plugins/factory/sdlc/catalog.toml` | Modify | `task.note`, `gh.run`; the `blocked_by` input on `task.create` and `task.update` |
| 9 | `plugins/factory/sdlc/blocks/task-apply.toml` | Modify | The block's `does` names the note |
| 10 | `plugins/factory/sdlc/blocks/gh-run.toml` | Create | The script step that runs the tracker's own client |
| 11 | `plugins/factory/sdlc/flows/gh-run.json` | Create | The flow bound to `gh.run`: one script step |
| 12 | `plugins/factory/sfactory/tasks/around/__init__.py` | Create | The package of what each tracker kind's own client does, one module per kind |
| 13 | `plugins/factory/sfactory/tasks/around/github.py` | Create | `gh`: the writes it makes to GitHub Issues (the table), where a call starts, whether it lands in the project's tracker, and `run` with the credential it acts as |
| 14 | `plugins/factory/sfactory/tasks/__init__.py` | Modify | The layers list names `around/` |
| 15 | `plugins/factory/sfactory/tasks/gh.py` | Create | `factory gh ARGS…`: the face that starts `gh.run`, waits for its run and prints what it left |
| 16 | `plugins/factory/sfactory/cli.py` | Modify | `factory gh` reaches `tasks/gh.py` (its own parser: the arguments are `gh`'s) |
| 17 | `engine/engine/cli.py` | Modify | `--wait` on `factory engine act` and `task act`: the run's end, and what it left |
| 18 | `plugins/factory/sfactory/trackerwrites.py` | Create | The generic part: the row, what was found, the kind's module and `route`, the prefix of a command |
| 19 | `plugins/factory/sfactory/trackerfacts.py` | Create | The project's tracker kind and options, read cheaply for the hook; owns the `.factory.toml`, `.factory` and `tasks.toml` names |
| 20 | `plugins/factory/sfactory/agentresult.py` | Modify | `blank_heredocs` and `command_spans` (offsets); `simple_commands` is their texts |
| 21 | `plugins/factory/sfactory/guard.py` | Modify | `LEAD` public; the tracker route in a session (never in a run); the PreToolUse answer that rewrites |
| 22 | `plugins/factory/sfactory/config.py` | Modify | `CONFIG_NAME` and `[sdlc] dir`'s default taken from `trackerfacts` |
| 23 | `plugins/factory/sfactory/tasks/settings.py` | Modify | `FILE` taken from `trackerfacts.TASKS_FILE` |
| 24 | `plugins/factory/hooks/hooks.json` | Modify | The hook starts Python for a line shaped like a tracker write (`gh issue`, `gh api`, `gh label`, `gh -R`), in any session |
| 25 | `docs/factory-sdlc.md` | Modify | The safety-model line: a session's `gh` tracker write runs as `factory gh`, a flow run; the run-only rules stay |
| 26 | `tests/tracker_standins.py` | Modify | The stand-ins take a comment from the factory (GitHub, Jira, commands script) |
| 27 | `tests/test_tracker_port.py` | Modify | The contract's `comment` test, run on every adapter |
| 28 | `tests/test_backlog.py` | Modify | `steps.apply` for `task.note`, body and blocked-by, and their refusals; the CLI's arguments reaching the actions; the action list |
| 29 | `tests/test_trackerwrites.py` | Create | The table against the catalog, the CLI's parser and the port's kinds; the rewrite byte for byte; what is routed and what passes |
| 30 | `tests/test_ghrun.py` | Create | `gh.run` as a flow run: the step, its record, its refusals, the face and its wait |
| 31 | `tests/test_sfactory.py` | Modify | The hook in a session and in a run, managed or not, its answer, what it imports on a passing command, its time |
| 32 | `engine/tests/test_backlog_engine.py` | Modify | `task.note`, `blocked_by` and `gh.run` through the API's action table and the Desk's form; `task.note` hidden from a tracker without `comment`, `gh.run` from one without `client` |

`tests/test_tasks.py` is not touched: it tests `sfactory.taskfiles`, not the tracker CLI. `docs/factory-toml.md` is not touched: the guard has no setting (decision "No setting").

## Technical Design

### The three actions

`task.update` already takes `body` and `blocked_by` in the model (`CHANGEABLE`), `steps.change_from` and `draft_from` read both, and the GitHub, Jira, memory and commands trackers keep blocked-by. What is missing is on the faces: the CLI never sends `body` on `change`, neither action declares `blocked_by` as an input, and no action adds a comment. So:

- **`task.create` and `task.update`** gain one input, `blocked_by` (text: keys separated by commas or spaces; on update `-` clears, as every field does). No step code changes for them.
- **`task.note`** is new: on a task, flow `task-apply`, `needs = "comment"`, input `body` (required). The port gains the capability `comment` and `comment(key, body) -> Task`; every adapter implements it and the contract test holds them to it. A tracker that cannot comment refuses with its reason and the faces hide the action (the port's existing rule). `steps.apply` runs it: it skips the write when the task's newest comment already has this body (a step run again finds the note made, as `apply` does for moves), else calls `tracker.comment` and records the task, which the projection and the feed see as `task.changed`.
- **The CLI**: `factory task note KEY --body-file F`; `factory task change KEY … [--body-file F] [--blocked-by A,B]`; `factory task new … [--blocked-by A,B]`. They go through `_act`, so through the service that checks, previews and starts the flow, like every other task command.


### `factory gh`: a `gh` write as a flow run

`gh.run` is a catalog action (`on = "project"`, `needs = "client"`, flow `gh-run`) with one script step. `needs = "client"` is a new capability of the tracker port, "run the tracker's own command-line client as a recorded run", that only the GitHub adapter has: the faces hide the action, and the service refuses it, for a project whose tracker is Jira, memory or a project's commands, with the port's words. Its inputs are the `argv` (a JSON list of text: the arguments of `gh`, as the shell gave them), the `cwd` the caller was in and the `stdin` it passed.

- **Exactly as given.** The step runs `gh` with `argv` as it is, in `cwd` (so `-F file`, `--body-file F` and a repo taken from the checkout mean what they meant), with the `stdin` the caller passed. No code builds, edits or parses a `gh` command to run it. Quoting and heredocs are the shell's work before `factory gh` starts: it receives the words, not the text.
- **What it will run.** The step refuses what is not a write to the project's tracker, with the reason in words and no process started: a read (`gh issue list`), a command of another subject (`gh pr create`) or a write to another repo. Which `gh` commands write to the tracker is the table (below), the same one the hook finds writes by, so the hook and the step cannot disagree: the hook only routes what the step runs. It is the recorded escape hatch for any tracker write the typed actions do not cover (the table's rows with no action: reopen, lock, a milestone); the typed actions (`task new|change|drop|note`, `--body-file`, `--blocked-by`) stay the main path, and work on any tracker.
- **The record.** The run is the record: who started it and when (the run's `who` and `started`), and the step's result holds the command as run, the folder, its output and its exit. A `gh` that exits non-zero fails the step with that output, so the run is stopped in the Desk with the cause and the caller sees a non-zero exit.
- **The face.** `factory gh ARGS…` is the CLI's face of the action, through the same service as every action (`factory engine act`, which checks, previews and starts the flow). It sends `argv`, the current folder, and the standard input only when an argument is a bare `-` (`gh` reads its body from it then: `-F body=@-`, `--body-file -`, `--input -`); it waits for the run to end (`--wait`: Temporal's own result, no polling, no timer) and prints what the step left; its exit is 0 when the run succeeded and 1 when it did not. `factory gh --help` and `factory gh` with no arguments say what it is and exit 2.
- **The credential is one function.** `around/github.py` `client_env(base)` is the environment `gh` runs in, and the only place that says whom it acts as. Today it is the machine's own login (the environment as it is). The separate task that gives the factory its own GitHub identity changes this function (it sets that identity's token) and nothing else: the action, the flow, the step, the hook and the table stay, and a plain `gh` write then fails at GitHub while `factory gh` succeeds.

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
- **Only a call that starts a command, outside quotes.** `gh` counts where a command starts, by the guard's `LEAD`: after `VAR=x`, `$(`, `(`, a backtick, the quote after `sh -c`, and after `;`, `&&`, `||`, `|` and a newline (each simple command, from `agentresult.command_spans`, whose offsets are the command's own, with heredoc bodies blanked and so never read). So `sh -c 'gh issue close 1'`, `x=$(gh issue close 1)` and `VAR=x gh …` are routed, and `git commit -m "… gh issue close 1"` and `echo "gh issue close 1"` pass. A call inside a quoted string that is not the `sh -c` quote (a multi-line `--body "…\ngh issue close 2"`, `echo "$(gh issue close 1)"`) is not routed: changing it would change an argument. It is left as `gh`, and the context says to run it as `factory gh …`. A test holds each.
- **Reads pass untouched.** The table has writes only; `gh issue list|view|status`, `gh pr …` (its writes keep their rules in a run) and a `gh api` GET match no row and no output is made.
- **The project's tracker, not every `gh` write.** The hook routes the tracker the project's `tasks.toml` names, and only that. A managed repo with no `tasks.toml`, or a Jira, memory or commands tracker, has its `gh` writes pass: they touch no tracker the factory keeps. For GitHub, a write lands in the project's tracker when the repo it targets is the tracker's repo: the target is the `-R/--repo` value, the `repos/<owner>/<name>/` of a `gh api` path, or an issue URL's repo, else the checkout's origin; the tracker's repo is `[tracker] repo`, else the checkout's origin (as the adapter takes it, through `identity.of`). When neither is named, both are the origin and no git call is made. A GraphQL mutation names nodes, not a repo, so it counts as the checkout's. `gh -R upstream/lib issue create` to report a bug upstream passes.
- **One table per tracker kind** (`tasks/around/<kind>.py`, named as the port registers the kind): its rows (`WRITES`), the client (`CLIENT`), the calls in a simple command (`calls`), what one call writes (`found`), whether it lands in the project's tracker (`ours`), the step's check (`refuses`) and the run (`run`). A row is a write the client makes, the catalog action that is the same change when there is one, and the `factory` command that runs it, which the context offers as the typed way. `trackerwrites.py` is the generic part: the row, the find, loading the kind's module and `route`. A kind with no module has no writes the hook knows; Jira, memory and commands have none today (Open Questions). The hook imports no adapter: `providers/__init__` loads every adapter, and the hook must stay light.
- **GitHub's rows**: `gh issue create|edit|close|reopen|comment|delete|transfer|lock|unlock|pin|unpin`; `gh label create|edit|delete|clone`; `gh api` with a write method (`-X/--method` POST, PUT, PATCH, DELETE, or fields given with no method, which `gh` sends as POST) to issues, their comments, dependencies, sub-issues and labels, milestones and labels; the GraphQL issue, milestone and label mutations. `addComment` and the Labelable mutations are left out: they reach pull requests too, which are not the tracker's. `gh issue close` splits on its reason: `--reason "not planned"` is `task.drop`; a close as completed has no action (a task is done when the pull request that says `Closes #N` merges) and its context says so. The table reads a command to decide whether it is a tracker write; it never builds one.
- **The answer** is the PreToolUse contract: `hookSpecificOutput` with `hookEventName: "PreToolUse"`, `permissionDecision: "allow"`, `updatedInput` (the whole tool input, command replaced) and `additionalContext`. Notes from the hooks reference: a deny or ask rule of the user's still applies over an allow; `updatedInput` on the Monitor tool needs the `Bash|Monitor` matcher, which the hook already has. The context reads: "factory: this ran as `factory gh issue close 1`, a flow run with its record (gh.run). The same change, typed: `factory task drop 1 --reason "…"` (task.drop)."
- **Inside a run** nothing is routed or refused by this: the run-only rules stay as they are (the guard's `rules()`, which already refuse every `gh api` write, the lane's rules and the suite rule). A run's agent changes a task through `factory task …` and the flows' steps, as today.
- **A step that cannot be routed or a failure never stops a session** (rule 5): any exception in the route is exit 0 and no output, the command runs as typed. In a run the guard stays fail-closed as it is.
- **Speed**: the shell prefilter matches the shapes a tracker write has, not the bare letters `gh` (the event JSON's cwd, transcript path and description would match `github`, `through`, `length`). Python's first test is `TRACKER_SHAPE` on the command; only a match reads a file or imports `trackerfacts` and `trackerwrites`. `config` and `sdlc` are never imported on that path. A test measures the whole hook command on a command it passes against the 1 s of rule 5, and holds, by the modules imported, why it is fast.

### Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| What the hook does with a tracker write | Routes it: the `gh` word becomes `factory gh`, through `updatedInput` with `allow` | The person's rework: a refusal costs a retry and teaches nothing; a routed write is a flow run with a record, and the session's command still does what it meant |
| The text it changes | The `gh` word only, each routed call | Quoting, heredocs and `-F` files are the shell's; no code reads an argument to change it (byte-for-byte test) |
| `factory gh` | A catalog action `gh.run`, flow `gh-run` of one script step, needs the `client` capability that only GitHub has | Rule 9 and 12: every face gets it from the table; "GitHub only" is the port's capability, as `comment` is; no tracker-specific branch in the action |
| How the step knows what it may run | The kind's table: `refuses(argv, …)` on the same rows the hook routes by | One owner (rule 4): the hook and the step cannot disagree; the escape hatch runs only tracker writes |
| The wait | `--wait` on the engine's `act`: the workflow's own result | The run is in the engine; a session needs its output and exit; Temporal gives the end as an event, so no poll and no timer (rule 10) |
| Stdin | Passed only when an argument is a bare `-` | A heredoc or pipe into `gh … -F -` must reach it; reading stdin when none is given would block; a bare `-` is `gh`'s own word for it, not a flag parse |
| The credential | One function, `around/github.py` `client_env` | The later identity task changes only it |
| No setting | The `[guard] tracker_writes` block, warn, off of the earlier draft is dropped | Rule 10: it chose between refusing and allowing around the factory; the rework has no refusal, and a `warn` or `off` would only bring back the unrecorded write this task ends. No real case needs a second behaviour: a project that does not want the routing has no tracker in `tasks.toml`. With no setting there is none to show in the faces (rule 12) |
| Where a session's writes are routed | The existing PreToolUse hook and `sfactory.guard`, widened from runs to every session of a managed repo | The mechanism exists, is tested and is the one a session meets; no second hook |
| Which writes count | Only those that land in the tracker the project's `tasks.toml` names | The route serves the factory's system of record, not every repo `gh` can reach |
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
  { name = "cwd", label = "Folder", type = "text", help = "the folder gh runs in (its checkout names the repo); the CLI sends its own" },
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
# plugins/factory/sfactory/tasks/port.py — CAPABILITIES gains `client` after `comment` (the full dict is above)
    "client": "run the tracker's own command-line client as a recorded run",
```

```python
# plugins/factory/sfactory/tasks/providers/github.py — `can` gains "client" as well as "comment"
    can = frozenset({"create", "update", "comment", "client", "parent", "blocked_by", "changes", "closes_on_merge", "setup"})
```

```python
# plugins/factory/sfactory/tasks/steps.py — imports, the new step and its entry in STEPS (`"client": client`);
# the module docstring's step list names `client`
import shlex

from .. import trackerwrites


def client(env: Mapping[str, str], cwd: Path) -> str:
    """`gh.run`: the run's arguments (FACTORY_DATA_ARGV, a JSON list) run with the tracker kind's own client, as given,
    in the caller's folder (FACTORY_DATA_CWD) with what it passed to stdin (FACTORY_DATA_STDIN). The result file is the
    record: a JSON object {command, cwd, exit, stdout, stderr}. A non-zero exit fails the step with the same words."""
    _, _, settings, _ = context(env, cwd)
    given = data(env)
    module = trackerwrites.kind_module(settings.tracker_kind)
    if module is None:
        raise StepError(f"{settings.tracker_kind} has no client the factory runs")
    try:
        argv = json.loads(given.get("argv", ""))
    except ValueError:
        argv = None
    if not (isinstance(argv, list) and argv and all(isinstance(w, str) for w in argv)):
        raise StepError("gh.run needs its arguments: a JSON list of text (FACTORY_DATA_ARGV)")
    where = given.get("cwd") or str(cwd)
    if not Path(where).is_dir():
        raise StepError(f"the folder {where} is not on this machine")
    if why := module.refuses(argv, settings.tracker, where):
        raise StepError(why)
    done = module.run(argv, where, given.get("stdin", ""), env)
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
reach it as given: this parses none. It sends them, the folder it is in and, when an argument is a bare `-` (gh reads
its body from stdin then), what it was given on stdin, waits for the run to end and prints what `gh` printed, on the
streams it printed them, and exits with its exit. A refusal (a read, another subject, another repo, a tracker that is
not GitHub) says why and exits 1. Reference: docs/factory-sdlc.md.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

from ..config import Config

USAGE = "usage: factory gh ARGS…  (a gh write to the project's GitHub tracker, run as a recorded flow run)"


def main(argv: list[str], cfg: Config) -> int:
    from .. import engine

    if not argv or argv[0] in ("-h", "--help"):
        print(USAGE, file=sys.stderr if not argv else sys.stdout)
        return 2 if not argv else 0
    given = {"argv": json.dumps(argv), "cwd": str(Path.cwd())}
    if "-" in argv:
        given["stdin"] = sys.stdin.read()
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        code = engine.main(["task", "act", "--project", cfg.project, "--action", "gh.run", "--wait", "--json",
                            *[w for k, v in given.items() if v for w in ("--input", f"{k}={v}")]])
    try:
        got = json.loads(said.getvalue())
    except ValueError:
        print(said.getvalue(), end="")
        return code or 1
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
# plugins/factory/sfactory/agentresult.py — beside `simple_commands`, which becomes the texts of `command_spans`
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
# plugins/factory/sfactory/trackerfacts.py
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
# plugins/factory/sfactory/trackerwrites.py
"""The writes a session can make to the project's tracker with the tracker's own client, and how the hook routes them:
a write the table knows has its client's word replaced by `factory gh` (the catalog's gh.run), so it is a flow run with
a record. Nothing else of the command changes.

Which writes a client makes is the tracker kind's fact: one module per kind in tasks/around/, named as the port registers
the kind (`github` → tasks/around/github.py), with its client's name (`CLIENT`), its rows (`WRITES`), the calls in a
simple command (`calls`), what one call writes (`found`), whether that lands in the project's tracker (`ours`), the
step's check (`refuses`) and the run (`run`). A kind with no module has none the hook knows. tests/test_trackerwrites.py
holds each module to a registered kind, each row's action to the catalog and each row's command to the CLI's parser.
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

ROUTE = "factory gh"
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
    target: str  # the tracker the command names (GitHub: owner/name); "" when it names none: the checkout's own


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

    @property
    def changed(self) -> bool:
        return bool(self.found)

    def context(self) -> str:
        said = []
        for hit in dict.fromkeys(self.found):
            row = hit.write
            typed = (f" The same change, typed, on any tracker: `{row.command.replace('{key}', hit.key)}` ({row.action})."
                     if row.action else " No typed action does this yet.")
            said.append(f"factory: this write ({row.what}) ran as `{ROUTE} …`, a flow run with its record (gh.run).{typed}")
        for hit in dict.fromkeys(self.left):
            said.append(f"factory: a write ({hit.write.what}) sits inside a quoted string and was left as typed: run it "
                        f"as `{ROUTE} …` to have it recorded.")
        return " ".join(said)


def kind_module(kind: str) -> ModuleType | None:
    """The module of the tracker kind's writes; None when the kind has none the hook knows."""
    name = f"{__package__}.tasks.around.{kind}"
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
    """The command with each tracker write of the kind's client routed through `factory gh`; None when it has none."""
    from .agentresult import blank_heredocs, command_spans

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
        out = out[:at] + ROUTE + out[at + size:]
    return Routed(out, tuple(found), tuple(left))


def answer(routed: Routed, tool_input: Mapping[str, Any]) -> dict[str, Any]:
    """The PreToolUse answer: the whole tool input with the new command, allowed, and what ran as what, in context."""
    out: dict[str, Any] = {"hookEventName": "PreToolUse", "additionalContext": routed.context()}
    if routed.changed:
        out |= {"permissionDecision": "allow",
                "permissionDecisionReason": "the factory runs a gh write to the project's tracker as a flow run",
                "updatedInput": {**tool_input, "command": routed.command}}
    return {"hookSpecificOutput": out}
```

```python
# plugins/factory/sfactory/tasks/around/__init__.py
"""What each tracker kind's own client does around the factory, one module per kind, named as the port registers the
kind (sfactory/trackerwrites.py says what a module holds). Imported by the hook and by the `gh.run` step alone: no
adapter here."""
```

```python
# plugins/factory/sfactory/tasks/around/github.py
"""`gh` and the writes it makes to GitHub Issues, the tracker tasks/providers/github.py keeps (sfactory/trackerwrites.py).

Each row: the write, the catalog action that is the same change, the factory command that runs it, and the `gh`
subcommands, `gh api` paths and GraphQL mutations that make it. Reads (`gh issue list|view|status`, `gh pr …`, a GET)
are in no row; nor are `gh pr comment`, GraphQL `addComment` and the Labelable mutations, which reach pull requests.
The table decides whether a call is a tracker write (to route it, or to let `gh.run` run it); it never builds a command.
`client_env` is the one place that says whom `gh` acts as.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ...guard import LEAD
from ...trackerwrites import Call, Found, Write

CLIENT = "gh"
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
    GhWrite("make an issue part of another", "", "factory task new --parent {key}", note="for a new task",
            api=REPO + r"issues/\d+/sub_issues?", graphql=("addSubIssue", "removeSubIssue")),
    GhWrite("change milestones or labels", "", "factory task setup", note="makes the labels and milestones the mapping needs",
            gh=("label create", "label edit", "label delete", "label clone"), api=REPO + r"(milestones|labels)(/.*)?",
            graphql=("createMilestone", "updateMilestone", "deleteMilestone", "createLabel", "updateLabel", "deleteLabel")),
)

_CALL = re.compile(LEAD + r"gh\s")  # gh where a command starts (guard.LEAD), so a commit message naming one passes
_WORD = re.compile(r"[^\s'\"`(]*gh$")  # the client's word as the shell reads it: `gh`, or a path to it
_ISSUE = re.compile(r"^(?:#?(\d+)|https://github\.com/([^/\s]+/[^/\s]+)/issues/(\d+))/?$")
_TARGET = re.compile(r"^repos/([^/]+/[^/]+)/")


def client_env(base: Mapping[str, str]) -> dict[str, str]:
    """The environment `gh` runs in, and so whom it acts as. Today the machine's own login: the environment as it is.
    The factory's own GitHub identity is a separate task and changes this function and nothing else."""
    return dict(base)


def run(argv: Sequence[str], cwd: str, stdin: str, base: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    """`gh` with the arguments as given, in the folder the caller was in, with what it passed on standard input."""
    return subprocess.run([CLIENT, *argv], cwd=cwd, env=client_env(base), capture_output=True, text=True,
                          **({"input": stdin} if stdin else {"stdin": subprocess.DEVNULL}))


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


def ours(hit: Found, tracker: Mapping[str, Any], cwd: str) -> bool:
    """Whether the write lands in the project's tracker: the repo it targets (else the checkout's origin, the one `gh`
    takes) is the tracker's (`[tracker] repo`, else the checkout's origin, as the adapter takes it)."""
    mine = str(tracker.get("repo", "") or "").lower()
    if not hit.target and not mine:
        return True  # both are the checkout's origin: no git call
    from ... import identity

    here = "" if hit.target and mine else identity.of(Path(cwd)).lower()
    return (hit.target.lower() or here) == (mine or here)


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
# plugins/factory/sfactory/guard.py — `_LEAD` becomes `LEAD`, and its uses (LANDING) follow; the shape, the route and main().
# The module docstring says: in every session of a managed repo a `gh` write to the project's tracker is routed through
# `factory gh` (a flow run); the rules for an agent in a run stay as they are.
TRACKER_SHAPE = re.compile(r"\bgh\s+(?:issue|api|label|-R|--repo)\b")  # held to the kinds' modules by a test


def tracker_route(command: str, cwd: str | None):  # -> trackerwrites.Routed | None
    """The command with a write to the project's tracker routed through `factory gh`, or None. A repo with no
    `.factory.toml`, or a project with no tracker kept through the factory, is not the hook's."""
    if not TRACKER_SHAPE.search(command):
        return None  # the cheap match first: no file read, no parsing
    from . import trackerfacts, trackerwrites

    managed = trackerfacts.load(cwd)
    if managed is None or not managed.tracker_kind:
        return None
    return trackerwrites.route(command, managed.tracker_kind, managed.tracker, str(cwd or managed.root))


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
        from . import trackerwrites

        print(json.dumps(trackerwrites.answer(routed, tool_input)))
    return 0
```

```json
// plugins/factory/hooks/hooks.json — the PreToolUse command (the matcher stays "Bash|Monitor": Monitor needs it for updatedInput)
"command": "set -- \"${FACTORY_ENGINE_STATE:-$HOME/.local/state/solo}\"/driven/*; in=$(cat); case \"$in\" in *'gh issue '*|*'gh api '*|*'gh label '*|*'gh -R'*|*'gh --repo'*) ;; *) [ -n \"$FACTORY_RUN\" ] || [ -e \"$1\" ] || exit 0;; esac; printf '%s' \"$in\" | sh \"${CLAUDE_PLUGIN_ROOT}/launch\" sfactory.guard"
```

## Principles

- principles.reuse: The catalog's actions and flows (`gh.run` is one more, bound to a one-step flow like `task-apply`), `steps.py`'s `context`, `data` and `_result`, the tracker port and its capabilities (`client` beside `comment`), the engine's `act` and its workflow result for the wait, the PreToolUse hook and `sfactory.guard` with its `LEAD`, `agentresult`'s simple commands (now with offsets), `identity.of` for the checkout's origin; the earlier refusal, the `[guard]` setting and its settings module are dropped, not rebuilt. New are `task.note`, `comment`, `client`, `gh.run`, the kinds' tables and `route`, because none of those had a place.
- principles.a-flow: Each of the three typed actions and `gh.run` is a catalog action run by a flow; the hook exists so a session's tracker write becomes one of those runs, with who, when, command, output and exit as the record.
- principles.generic: The actions are written against the port, so GitHub, Jira, memory and commands trackers take `comment`, and only a tracker with a `client` offers `gh.run`. The route is too: it serves the tracker the project's `tasks.toml` names, by that kind's own module; a repo without `.factory.toml`, a project without `tasks.toml`, a Jira tracker and a write to another repo are untouched; no project is named.
- principles.root-cause: The class is "a session changes the factory's tracker around the factory". The missing actions remove the reason; the route removes the means for every write the tracker's client can make to it, not the nine seen, and turns it into a run instead of a refusal; the credential task then closes the door at GitHub.
- principles.simple: One capability each for comment and client, one action each, one table per tracker kind, one prefix; no setting, no MCP server, no `gh` rewriter beyond the one word, no CLAUDE.md line.
- principles.prior-art: Claude Code's PreToolUse contract (`updatedInput` with `permissionDecision: "allow"`, `additionalContext`) is the mechanism; Kubernetes admission's mutating webhooks, which change a request rather than reject it, are the pattern, with the typed command as the validating step a session can move to. A PATH shim and a read-only token were weighed and left out (decisions table).
- principles.scales: A new `gh` write is one row; a new tracker kind is one module (its table, `refuses`, `run`) held by the same tests and one capability; a new adapter is held by the contract test.
- principles.a-setting: None, and why: the earlier `[guard] tracker_writes` chose between refusing and allowing around the factory; with no refusal, a second behaviour would only restore the unrecorded write this task ends (decisions table, "No setting"). How many `factory gh` run at once follows the flow's own `parallel` and the engine's settings; no new number.
- principles.one-owner: Each kind's module owns its writes, its commands and its credential (`client_env`); the CLI's parser owns the flags, which a test parses each row's command with; the catalog owns the actions; `trackerfacts` owns `.factory.toml`, `.factory` and `tasks.toml`, which `config` and `tasks/settings` import; `guard.LEAD` owns where a command starts; `agentresult.command_spans` owns the simple commands and their offsets; the table is the one list the hook and the step both read.
- principles.one-pattern: No page of its own: `gh.run` and the typed actions use the Desk's existing generic action forms and the run page.
- principles.decision-first: The context leads with what ran as what (`factory gh …`, a flow run) and then the typed way, in two sentences.
- principles.no-magic-values: The route decides from the command, `.factory.toml`, `tasks.toml` and the table; the wait is the workflow's result, not a timer; the stdin is read when a bare `-` is an argument, not on a guess; the one-second bound is rule 5's, the project's own contract, not a chosen number.
- principles.code-over-agent: No agent step; the actions, the route, the tables and the steps are code.

## Constraints & Verification

- New files: `trackerwrites.py`, `trackerfacts.py`, `tasks/around/` and `tasks/gh.py` in `plugins/factory/sfactory/`; standard library only; the hook's path (`guard.py`, `trackerfacts.py`, `trackerwrites.py`, `agentresult.py`, `tasks/around/<kind>.py`) imports none of `config`, `sdlc` or a tracker adapter (it must start fast); `trackerfacts` and `trackerwrites` are imported only after `TRACKER_SHAPE` matches; `tasks/around/<kind>.py` only for the project's tracker kind.
- The kinds' modules are the only lists of tracker writes: `guard.py` has no pattern for one but `TRACKER_SHAPE`, which a test holds to the modules' subcommands, as it holds the hook's prefilter.
- The rewrite changes the routed call's word and nothing else: the command with each `factory gh` put back to the original word is the original, byte for byte (heredocs, quotes, `-F`, `--body-file`, a path to `gh`); the rest of `tool_input` is kept; a call inside a quoted string (other than `sh -c`'s) is never changed, and the context says so.
- A row's `command` always parses with `cli.parser()`; a row with no action says so and still names the nearest command.
- `factory gh` runs `gh` with the arguments as given and parses none; it refuses, with the reason and no process started: no arguments (exit 2, usage), a read, a command of another subject, a write to another repo, a project whose tracker is not GitHub (the port's `client` words), a project with no tracker.
- Errors: no `.factory.toml` → pass; no `tasks.toml`, or a tracker kind with no module → pass; a write to another repo → pass; an unreadable `tasks.toml` → no tracker, and `factory task check` names it; an unparseable quote → whitespace words; an exception in the route (a git call that fails in `ours`, say) → exit 0 and no output, the command runs as typed; in a run the guard stays as it is: fail-closed, no route, every existing rule.
- A `gh` that exits non-zero fails the run with its words, and `factory gh` prints its output on its own streams and exits with its code; an unreachable engine or a refused action says why and exits 1.
- `task.note` with an empty body is refused (`StepError`, and the catalog's `required`). A tracker without `comment` is refused with `port.require`'s words.
- Do not parse `gh`'s flags to build or change a command; do not route `gh pr …`, `gh pr comment`, a GraphQL `addComment` or the Labelable mutations; do not add a setting; do not touch the run-only rules or the lane's `LANDING`.
- A `gh api` POST to `issues/N/comments` or a write to `issues/N/labels` is routed even when N is a pull request of the tracker's repo (to those endpoints a pull request is an issue); `gh pr comment` and `gh pr edit --add-label` are the way for one.
- No sleeps in tests. The speed test runs the real hook command (`hooks.json`'s) on commands it passes and asserts rule 5's bound; the modules it imports are checked beside it.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `comment` on every adapter | `tests/test_tracker_port.py` | tools (contract) | A note reads back last with its text, author and time; an empty note and a missing task are refused; an adapter without `comment` in `can` skips |
| 2 | Stand-ins take a comment | `tests/tracker_standins.py` | fixture | GitHub's comments endpoint, Jira's comment endpoint, the commands script's `comment` operation |
| 3 | Apply a note, a body, blocked-by | `tests/test_backlog.py` | tools | `steps.apply` adds the note once when run twice; changes the body; sets and clears `blocked_by` on create and update; the action list holds `task.note` and `gh.run`. Refused, each with its words and the tracker unchanged: a note with no run task, an empty body, a tracker without `comment` |
| 4 | CLI to actions | `tests/test_backlog.py` | tools | `note`, `change --body-file --blocked-by` and `new --blocked-by` call `_act` with those inputs; a `--body-file` that does not exist exits non-zero naming the file and starts no run |
| 5 | The faces | `engine/tests/test_backlog_engine.py` | tools | Through the API's action table, `task.note`, `task.update` with `blocked_by` and `gh.run` run their flows on the memory and GitHub stand-ins; the Desk's confirm form shows `Blocked by`; `task.note` is not offered, with its reason, for a tracker without `comment`, nor `gh.run` for one without `client` |
| 6 | The table against the catalog, the CLI and the port | `tests/test_trackerwrites.py` | tools | Every module in `tasks/around/` names a kind `port.kinds()` registers and has `CLIENT`, `WRITES`, `calls`, `found`, `ours`, `refuses` and `run`; each row's command, `{key}` filled, parses with the real `cli.parser()` and its verb runs the row's action; each row with an action names a catalog action; `TRACKER_SHAPE` and the hook's prefilter match each module's subcommands; `trackerfacts.load`'s tracker agrees with `tasks/settings.parse` on the same file; `config.CONFIG_NAME`, `config.Sdlc.dir` and `tasks/settings.FILE` are `trackerfacts`'s; `agentresult.simple_commands` gives what it gave |
| 7 | The rewrite, byte for byte | `tests/test_trackerwrites.py` | tools | For each of: `gh issue close 1 --reason "not planned"`, a quoted `--title 'it'"'"'s "x"'`, a `--body-file F`, a `-F body=@F`, `gh issue comment 1 --body-file - <<'EOF' … EOF` whose body names `gh issue close 2`, `a && gh … | tee x`, `VAR=x gh …`, `sh -c 'gh …'`, `x=$(gh …)`, `/usr/bin/gh …`: the routed command with each `factory gh` put back to the word it replaced equals the original; the heredoc body is untouched; and `shlex.split` of the routed command equals the original's words with `factory` inserted |
| 8 | What is routed, what passes | `tests/test_trackerwrites.py` | tools | Routed: close not planned, close completed (context names no action and `factory task show 1`), `gh api -X POST repos/o/r/issues/1/comments`, `api` with `-f` and no method, `gh issue edit --title "fix 3" 7`, `issues/1/labels`, blocked-by and sub-issue paths, mutations (`closeIssue` with and without `stateReason: NOT_PLANNED`), `-R` naming the tracker's repo. Untouched, no output: `gh issue list|view`, `gh pr view 1`, `gh api` GET, `gh pr comment`, `addComment`, `addLabelsToLabelable`, `git commit -m "… gh issue close 1"`, `echo "gh issue close 1"`, `gh -R other/repo issue close 1`, a close in a Jira-tracked project and one with no `tasks.toml`. Left as typed with the context: a call inside a multi-line `--body "…"` and in `echo "$(gh issue close 1)"`; an unbalanced quote |
| 9 | The answer | `tests/test_trackerwrites.py` | tools | `answer` carries `hookEventName`, `permissionDecision: "allow"`, `updatedInput` with the new command and every other `tool_input` key as it was, and a context naming `factory gh` and the typed command; with nothing changed, context only |
| 10 | The hook in a session | `tests/test_sfactory.py` | tools | A managed GitHub-tracked repo answers a write with the rewrite, exit 0; reads and other commands print nothing; an unmanaged repo, a folder below a stray parent `.factory.toml` and a Jira-tracked repo print nothing; a broken event exits 0 with no output; a `tracker_route` that raises exits 0 with no output; the Monitor tool is routed as Bash |
| 11 | The hook in a run | `tests/test_sfactory.py` | tools | With `FACTORY_RUN` set: `gh issue close 1` is not rewritten; `gh api -X POST …` is still refused (exit 2); a push to the default branch is still refused; a `check` that raises exits 2 |
| 12 | Speed | `tests/test_sfactory.py` | tools | The whole hook command from `hooks.json`, run by `sh` on `gh issue list` and on a line with no tracker-write shape, takes under 1 s (rule 5: the hook's own contract); `python3 -X importtime -m sfactory.guard` on `gh issue list` in a managed repo imports neither `sfactory.config` nor `sdlc`, and on a line with no shape neither `trackerfacts` nor `trackerwrites` |
| 13 | The prefilter | `tests/test_sfactory.py` | tools | The extended `test_the_hook_starts_no_python_until_a_chat_drives_a_step`: no shape, no run → no Python, including an event whose cwd holds `github` and whose description says `through`; `gh issue close 1` in the line → Python, stdin passed on |
| 14 | `gh.run` as a run | `tests/test_ghrun.py` | tools | On a GitHub stand-in tracker with a stub `gh` first on PATH: `steps.client` with `argv`, `cwd` and `stdin` runs the stub with exactly those arguments in that folder and stdin, and its result file holds command, cwd, exit, stdout and stderr; one run is one record; a non-zero exit fails the step with the words; a `-F` file and a heredoc body reach the stub as given |
| 15 | `factory gh` refuses | `tests/test_ghrun.py` | tools | `steps.client` refuses with the reason and starts no process: `gh issue list`, `gh pr create`, `gh -R other/repo issue close 1`, a project whose tracker is memory or Jira (`client` missing), no arguments, a non-list `argv`, a folder that is not there |
| 16 | A prefixed `gh issue close` is one run | `tests/test_ghrun.py` | tools | Through the real hook then the real `factory gh` face with the engine's `act` and `--wait` stood in by the in-process service (the engine tests' fixture): the hook's rewritten `gh issue close 1 --reason "not planned"` starts exactly one `gh-run` run of `gh.run`, with its who and its record (command, exit, output); the face prints the stub's stdout on stdout, its stderr on stderr and exits with its code |
| 17 | The credential is one function | `tests/test_ghrun.py` | tools | A patched `client_env` that adds a token is what the stub `gh` sees; nothing else changes (the later identity task's seam) |
| 18 | The engine's wait | `engine/tests/test_backlog_engine.py` | tools | `act --wait --json` returns after the run ends with `ok` and the steps' outputs; a failed run gives `ok` false and the step's note; no timer is read |
| 19 | The ports | `engine/tests/test_backlog_engine.py` | tools | `gh.run` is listed by the action table with its inputs and its `client` need, and `engine/tests/test_every_face.py` passes |

Existing fixtures: `Repo` (a temp repo with `.factory.toml`; the hook tests add `.factory/tasks.toml` with `[tracker] kind`), `FakeGitHub`, `FakeJira`, `COMMANDS_SCRIPT`, the contract's `Contract` classes, `isolation`, the engine tests' in-process service.

## Implementation Checklist

1. Add the `comment` and `client` capabilities and `comment` to `plugins/factory/sfactory/tasks/port.py`.
2. Implement `comment` in `plugins/factory/sfactory/tasks/providers/memory.py`.
3. Implement `comment` and the `client` capability in `plugins/factory/sfactory/tasks/providers/github.py`.
4. Implement `comment` in `plugins/factory/sfactory/tasks/providers/jira.py`.
5. Add the `comment` operation to `plugins/factory/sfactory/tasks/providers/commands.py`.
6. Add the comment endpoints to `tests/tracker_standins.py` and the `comment` test to the contract in `tests/test_tracker_port.py`.
7. Add the `task.note` branch and the `client` step to `plugins/factory/sfactory/tasks/steps.py`.
8. Add `task.note`, `gh.run` and the `blocked_by` inputs to `plugins/factory/sdlc/catalog.toml`, update `plugins/factory/sdlc/blocks/task-apply.toml`, and create `plugins/factory/sdlc/blocks/gh-run.toml` and `plugins/factory/sdlc/flows/gh-run.json`.
9. Add `note`, `--body-file` and `--blocked-by` to `plugins/factory/sfactory/tasks/cli.py`.
10. Create `plugins/factory/sfactory/trackerfacts.py`; take `CONFIG_NAME` and `[sdlc] dir`'s default from it in `plugins/factory/sfactory/config.py` and `FILE` in `plugins/factory/sfactory/tasks/settings.py`.
11. Add `blank_heredocs` and `command_spans` to `plugins/factory/sfactory/agentresult.py`, `simple_commands` their texts.
12. Create `plugins/factory/sfactory/trackerwrites.py`, `plugins/factory/sfactory/tasks/around/__init__.py` and `plugins/factory/sfactory/tasks/around/github.py`, and name `around/` in `plugins/factory/sfactory/tasks/__init__.py`.
13. Make `LEAD` public and add `TRACKER_SHAPE`, `tracker_route` and the new `main` to `plugins/factory/sfactory/guard.py`.
14. Create `plugins/factory/sfactory/tasks/gh.py` and route `factory gh` to it in `plugins/factory/sfactory/cli.py`.
15. Add `--wait` to `engine/engine/cli.py`.
16. Change the hook command in `plugins/factory/hooks/hooks.json`.
17. Document the route and `factory gh` in `docs/factory-sdlc.md`.
18. Write `tests/test_trackerwrites.py` and `tests/test_ghrun.py`; the hook, run, speed and prefilter tests in `tests/test_sfactory.py`; the apply and CLI tests in `tests/test_backlog.py`; the faces and wait tests in `engine/tests/test_backlog_engine.py`.
19. Run `python3 -m unittest tests.test_trackerwrites tests.test_ghrun tests.test_tracker_port tests.test_backlog tests.test_sfactory`, `PYTHONPATH=plugins/factory python3 -m sfactory sdlc check` and `(cd engine && python -m unittest tests.test_backlog_engine tests.test_every_face)`, and fix what they report.

## Acceptance Criteria

- [ ] `factory task change KEY --body-file F`, `factory task note KEY --body-file F` and `factory task new|change --blocked-by A,B` each reach their action with those inputs (`tests/test_backlog.py`), and through the API's action table `task.note` and `task.update` with `blocked_by` run `task-apply` and change the tracker (`engine/tests/test_backlog_engine.py`).
- [ ] `catalog.toml` has `task.note` (needs `comment`), `gh.run` (needs `client`) and `blocked_by` inputs on `task.create` and `task.update`; the Desk's form shows `Blocked by`; a tracker without `comment` is not offered `task.note`, one without `client` not `gh.run`, each told why; `engine/tests/test_every_face.py` passes.
- [ ] The GitHub, Jira, memory and commands trackers pass the contract's `comment` test (`tests/test_tracker_port.py`).
- [ ] In an ordinary session of a GitHub-tracked repo with `.factory.toml`, the hook answers `gh issue close 1 --reason "not planned"` with the same command whose `gh` is `factory gh`, `permissionDecision: "allow"` and a context naming `factory task drop 1 --reason`; the routed command runs as exactly one `gh-run` run with its record (`tests/test_trackerwrites.py`, `tests/test_ghrun.py`, `tests/test_sfactory.py`).
- [ ] The rewrite keeps every argument byte for byte: quoting, heredoc bodies, `-F` and `--body-file` arguments, a path to `gh`, `sh -c` and `$(…)`; a call inside another quoted string is left as typed (`tests/test_trackerwrites.py`).
- [ ] `gh issue list`, `gh pr view 1`, `gh api` GETs, `gh -R other/repo issue close 1`, a commit message that names `gh issue close 1`, and any `gh` write in a project tracked in Jira or with no `tasks.toml` pass with no output from the hook; in a repo with no `.factory.toml` every `gh` command passes.
- [ ] `factory gh` runs the arguments as given, in the caller's folder, with its stdin when an argument is `-`; prints `gh`'s stdout and stderr on those streams and exits with its code; refuses a read, a command of another subject, a write to another repo and a non-GitHub tracker, with the reason and no process (`tests/test_ghrun.py`).
- [ ] The credential `gh` acts as is `around/github.py` `client_env` and nowhere else (`tests/test_ghrun.py`).
- [ ] The hook's whole command takes under 1 s on a command it passes, starts no Python for a line with no tracker-write shape, and imports neither `config` nor `sdlc` (`tests/test_sfactory.py`).
- [ ] The hook's own failure never stops a session (exit 0, no output); in a run the guard routes nothing and every run-only rule stays (`tests/test_sfactory.py`).
- [ ] No `[guard]` setting exists: `config.declared()` lists none and `docs/factory-toml.md` is unchanged.

## Open Questions

- [ ] `permissionDecision: "allow"` skips the permission prompt the session would show for the whole routed line, not only the `factory gh` part (a line `gh issue close 1 && rm -rf x` would not ask about `rm`); a user's deny or ask rule still applies over it. Recommended: keep `allow`, as asked, because the line was already going to run under the session's mode and the rewrite adds no capability beyond the flow run; if a prompt must stay, the alternative is `ask` with the same `updatedInput`, which shows the person the routed command.
- [ ] Should the table's rows with no action (reopen, close as completed, delete, transfer, lock, pin, comment edits, sub-issues, milestone and label objects) each become a typed action? Recommended: no, because `factory gh` is exactly the recorded way for them; file an action when one is used often.
- [ ] A call inside a quoted string other than `sh -c`'s (`echo "$(gh issue close 1)"`) is left as typed, and the context says to run it as `factory gh …`. Recommended: keep, because changing text inside a quote would change an argument; the factory's own GitHub identity (the later task) makes such a plain write fail at GitHub.
- [ ] Should `gh pr comment`, a GraphQL `addComment` and the Labelable mutations be routed? Recommended: no, they reach pull requests, which are not tracker tasks.
- [ ] Writes around a Jira, memory or commands tracker (a Jira CLI, `curl` to its API) are not routed: those kinds have no module yet. Recommended: add a kind's module when a project on it is seen writing around the factory.
- [ ] The ask's "under 1 s measured in a test" is measured on the whole hook command, plus the imports that explain it. Recommended: keep both; the bound is rule 5's and the imports say why it holds, so a slow runner shows as a cause, not a flake.
- [ ] `--wait` is added to the engine's `act` (the engine CLI), not to the API's table: a client of the API reads the run. Recommended: keep, because the wait is how a terminal presents a result, not a capability of its own (rule 12), and the run page and `get` show the same record.
- [ ] The step's result is a JSON text in `summary`, which the run page shows as text. Recommended: keep, because the face needs stdout, stderr and the exit exactly, and the record is the same object a person reads.
- [ ] Inside a run, a `gh issue` write is neither routed nor refused by this task (the run's `gh api` rule still refuses API writes). Recommended: keep, as the ask says the run-only rules stay.
