# #783: Tasks change only through the factory: description, notes and blocked-by in the CLI, and a guard on gh writes in every session

**Design:** drafting

## Description

A session in a managed repo changed the tracker around the factory with `gh issue` and `gh api` (nine tasks created, edited, closed, linked and commented on), so no change was a flow run and none left a record (rule 9). Two gaps allowed it: the factory has no action to change a task's description, add a note or set blocked-by from its CLI, so `gh` was the only way; and `sfactory.guard` refuses tracker writes only inside a factory run. This task adds the three actions to the one catalog (so the Desk, the API and the CLI get them) and makes the guard refuse, in every session of a managed repo, the writes made around the factory to the tracker the project's `tasks.toml` names, leading with the `factory` command that does the same. Which writes a tracker's own client can make is that tracker kind's fact, kept in one module per kind beside the adapters; GitHub's is the first.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/tasks/port.py` | Modify | The `comment` capability and the port's `comment(key, body)` method |
| 2 | `plugins/factory/sfactory/tasks/providers/memory.py` | Modify | `comment` on the in-memory tracker |
| 3 | `plugins/factory/sfactory/tasks/providers/github.py` | Modify | `comment` through the issue's comments endpoint |
| 4 | `plugins/factory/sfactory/tasks/providers/jira.py` | Modify | `comment` through the issue's comment endpoint |
| 5 | `plugins/factory/sfactory/tasks/providers/commands.py` | Modify | A `comment` operation a project's commands may declare |
| 6 | `plugins/factory/sfactory/tasks/steps.py` | Modify | `apply` runs `task.note`; its docstring and error name it |
| 7 | `plugins/factory/sfactory/tasks/cli.py` | Modify | `factory task note`, `--body-file` and `--blocked-by` on `change`, `--blocked-by` on `new` |
| 8 | `plugins/factory/sdlc/catalog.toml` | Modify | `task.note`; the `blocked_by` input on `task.create` and `task.update` |
| 9 | `plugins/factory/sdlc/blocks/task-apply.toml` | Modify | The block's `does` names the note |
| 10 | `plugins/factory/sfactory/trackerwrites.py` | Create | What a write around the factory is (the row, what was found), the tracker kind's module, and the refusal's words |
| 11 | `plugins/factory/sfactory/guardsettings.py` | Create | `[guard] tracker_writes` (block, warn or off) and the project's tracker kind, read cheaply; owns the `.factory.toml`, `.factory` and `tasks.toml` names |
| 12 | `plugins/factory/sfactory/guard.py` | Modify | The tracker rule for every session of a managed repo, before the run-only rules; `LEAD` and `GH` public, for the kinds' modules |
| 13 | `plugins/factory/sfactory/config.py` | Modify | `[guard]` is a declared section; `cfg.guard`; `CONFIG_NAME` and `[sdlc] dir`'s default taken from `guardsettings` |
| 14 | `plugins/factory/hooks/hooks.json` | Modify | The hook starts Python for a line shaped like a tracker write (`gh issue`, `gh api`, `gh label`, `gh -R`), in any session |
| 15 | `docs/factory-toml.md` | Modify | The `[guard]` section |
| 16 | `docs/factory-sdlc.md` | Modify | The safety-model line on what the guard refuses, to which tracker and in which sessions |
| 17 | `tests/tracker_standins.py` | Modify | The stand-ins take a comment from the factory (GitHub, Jira, commands script) |
| 18 | `tests/test_tracker_port.py` | Modify | The contract's `comment` test, run on every adapter |
| 19 | `tests/test_backlog.py` | Modify | `steps.apply` for `task.note`, body and blocked-by, and their refusals; the CLI's arguments reaching the actions; the action list |
| 20 | `tests/test_trackerwrites.py` | Create | The kinds' tables against the catalog, the CLI's parser and the port's kinds; each refusal; the passes |
| 21 | `tests/test_sfactory.py` | Modify | The guard in a session and in a run, managed or not, its severity, what it imports on a passing command and its hook |
| 22 | `plugins/factory/sfactory/tasks/around/__init__.py` | Create | The package of the writes each tracker kind's own client makes, one module per kind |
| 23 | `plugins/factory/sfactory/tasks/around/github.py` | Create | The writes `gh` makes to GitHub Issues, each with its catalog action and `factory` command, and whether one lands in the project's tracker |
| 24 | `plugins/factory/sfactory/tasks/__init__.py` | Modify | The layers list names `around/` |
| 25 | `plugins/factory/sfactory/tasks/settings.py` | Modify | `FILE` taken from `guardsettings.TASKS_FILE` |
| 26 | `engine/tests/test_backlog_engine.py` | Modify | `task.note` and `blocked_by` through the API's action table and the Desk's form, and `task.note` hidden from a tracker without `comment` |

`tests/test_tasks.py` (a row before review) is no longer touched: it tests `sfactory.taskfiles`, not the tracker CLI, whose tests live in `tests/test_backlog.py`.

## Technical Design

### The three actions

`task.update` already takes `body` and `blocked_by` in the model (`CHANGEABLE`), `steps.change_from` and `draft_from` read both, and the GitHub, Jira, memory and commands trackers keep blocked-by. What is missing is on the faces: the CLI never sends `body` on `change`, neither action declares `blocked_by` as an input, and no action adds a comment. So:

- **`task.create` and `task.update`** gain one input, `blocked_by` (text: keys separated by commas or spaces; on update `-` clears, as every field does). No step code changes for them.
- **`task.note`** is new: on a task, flow `task-apply`, `needs = "comment"`, input `body` (required). The port gains the capability `comment` and `comment(key, body) -> Task`; every adapter implements it and the contract test holds them to it. A tracker that cannot comment refuses with its reason and the faces hide the action (the port's existing rule). `steps.apply` runs it: it skips the write when the task's newest comment already has this body (a step run again finds the note made, as `apply` does for moves), else calls `tracker.comment` and records the task, which the projection and the feed see as `task.changed`.
- **The CLI**: `factory task note KEY --body-file F`; `factory task change KEY … [--body-file F] [--blocked-by A,B]`; `factory task new … [--blocked-by A,B]`. They go through `_act`, so through the service that checks, previews and starts the flow, like every other task command.

### The guard in every session

```
hook (PreToolUse, Bash|Monitor)
  sh: read stdin; the line has a tracker-write shape (`gh issue `, `gh api `, `gh label `, `gh -R`, `gh --repo`),
      or a run / driven step exists                                       → else exit 0, no Python
  python: sfactory.guard
     cheap: guard.TRACKER_SHAPE on the command?                           → else the run rules only
     managed? the checkout root at or above the cwd (the nearest `.git`) has `.factory.toml`   → else pass
     its tracker? `<[sdlc] dir>/tasks.toml` `[tracker] kind`              → none: pass
     the kind's module (tasks/around/<kind>.py)?                          → none: pass
     found = module.found(part) for each simple command; module.ours(found, tracker, cwd)?   → else pass
     severity: a run → block; a session → [guard] tracker_writes: block (exit 2 + the refusal) | warn (exit 0 + context) | off
```

- **The project's tracker, not every `gh` write.** The guard protects the tracker the project's `tasks.toml` names, and only that. A managed repo with no `tasks.toml` (no tracker kept through the factory), or whose tracker is Jira, memory or a project's commands, has its `gh issue` writes pass: they touch no tracker the factory keeps. For GitHub, a write lands in the project's tracker when the repo it targets is the tracker's repo: the target is the `-R/--repo` value, the `repos/<owner>/<name>/` of a `gh api` path, or an issue URL's repo, else the checkout's origin (the repo `gh` takes); the tracker's repo is `[tracker] repo`, else the checkout's origin (as the adapter takes it, through `identity.of`). When neither is named both are the origin and no git call is made. A GraphQL mutation names nodes, not a repo, so it counts as the checkout's. `gh -R upstream/lib issue create` to report a bug upstream passes.
- **One table per tracker kind** (`tasks/around/<kind>.py`, named as the port registers the kind): its rows (`WRITES`), the client it is about (`CLIENT`), what one simple command writes (`found`) and whether that lands in the project's tracker (`ours`). Each row is a write the client makes, the catalog action that is the same change, and the `factory` command that runs it. `trackerwrites.py` is the generic part: the row and the find, loading the kind's module, and the refusal's words. A kind with no module has no writes the guard knows; Jira, memory and commands have none today (see Open Questions). The guard imports no adapter: `providers/__init__` loads every adapter, and the guard must stay light.
- **GitHub's rows**: `gh issue create|edit|close|reopen|comment|delete|transfer|lock|unlock|pin|unpin`; `gh label create|edit|delete|clone`; `gh api` with a write method (`-X/--method` POST, PUT, PATCH, DELETE, or fields given with no method, which `gh` sends as POST) to issues, their comments, dependencies, sub-issues and labels, milestones and labels; and the GraphQL issue, milestone and label mutations. `addComment` and the Labelable mutations (`addLabelsToLabelable`, `removeLabelsFromLabelable`) are left out: they reach pull requests too, which are not the tracker's.
- **Close splits on its reason.** `gh issue close --reason "not planned"` (or GraphQL `stateReason: NOT_PLANNED`) is `task.drop`. A close as completed (the default) is not a drop: it is a row with no action, whose refusal names `factory task show {key}` and says a task is done when the pull request that says `Closes #{key}` merges.
- **A row with no action** (reopen, close as completed, delete, transfer, lock, pin, sub-issues, comment edits, milestone and label objects) says so and names the nearest command; a new action closes one by filling its `action`.
- **The refusal leads with the command**: "use `factory task drop 1 --reason "…"` (task.drop): `gh` would close an issue as not planned around the factory, with no flow run and no record". No project's rule number is in it: it shows in every managed repo.
- **Reads pass**: `gh issue list|view|status`, `gh pr …` (its writes keep their existing rules), `gh api` GET.
- **Where a command starts.** `gh` counts only where a command starts, by the guard's own `LEAD` (the line's start after `VAR=x`, `$(`, `(`, a backtick, or the quote after `sh -c`), the rule the landing rules already use. So `sh -c 'gh issue close 1'`, `x=$(gh issue close 1)` and `VAR=x gh …` are seen, and `git commit -m "… gh issue close 1"` and `echo "gh issue close 1"` pass. Each simple command of the line (`agentresult.simple_commands`) is read; `-R/--repo` anywhere among the words is the target; an unparseable quote falls back to whitespace words.
- **Speed**: the hook's shell prefilter matches the shapes a tracker write has (`gh issue `, `gh api `, `gh label `, `gh -R`, `gh --repo`), not the bare letters `gh` anywhere in the event JSON (its cwd, transcript path and description would match `github`, `through`, `length`). Python's first test is `TRACKER_SHAPE` (`\bgh\s+(issue|api|label|-R|--repo)\b`) on the command; only a match reads a file or imports `guardsettings` and `trackerwrites`. `config` and `sdlc` are never imported on that path. A test holds the prefilter and `TRACKER_SHAPE` to the subcommands the kinds' modules use.
- **Managed**: `guardsettings.load(cwd)` walks up from the event's `cwd` to the checkout root (the nearest folder holding `.git`) and finds `.factory.toml` there, as `config` takes it, with no subprocess; a folder below a stray `.factory.toml` in a parent is not managed. No file: the guard does nothing for the tracker.
- **Never stops a session by its own failure** (rule 5): outside a run an exception is exit 0, as now. Inside a run it stays fail-closed.
- **Inside a run** the kind's table applies too and always blocks (a run has no one to read a warning; the severity is for people's sessions), then the run's existing rules (which already refuse every `gh api` write) still apply.

### Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Where a session's tracker writes are refused | The existing PreToolUse hook and `sfactory.guard`, widened from runs to every session of a managed repo | The mechanism exists, is tested and is the one a session meets; no second hook |
| Which writes count | Only those that land in the tracker the project's `tasks.toml` names | The guard protects the factory's system of record, not every repo `gh` can reach: a Jira project's GitHub issues and an upstream bug report are not the factory's |
| Who knows a tracker's writes | One module per tracker kind in `tasks/around/`, named as the port registers it; `trackerwrites.py` is the generic part | The client and its writes are the kind's fact, beside its adapter; a new kind adds its module and the contract holds it to a registered kind |
| The refusal's command | A row of the kind's table with the catalog action it is; a test parses each row's command with the real `cli.parser()` and checks that its verb runs that action | One owner (rule 4): a flag renamed or a verb rerouted fails a test, no second list |
| `gh issue close` | `--reason "not planned"` is `task.drop`; completed (the default) has no action | `task.drop` closes as not planned; telling a person to drop a finished task would mark done work dropped |
| Rewriting `gh` into `factory` | Not done | A parser of `gh`'s flags breaks with each release; a refusal naming the command is one retry (the ask) |
| Severity | `[guard] tracker_writes` = `block` (default), `warn`, `off`, a `.factory.toml` setting shown and changed in every face | Rule 3 and the ask; a declared setting has its faces through `config.declared()` and `settings-set`, which `test_every_face.py` holds |
| Reading the settings | `guardsettings.load` reads `[guard]` and `[sdlc] dir` of `.factory.toml` and `[tracker]` of `tasks.toml` with `tomllib`; it owns the three file and folder names, which `config` and `tasks/settings` import | `config.load` and `tasks/settings` (which imports `config`) read the whole project and are too heavy for every `gh` line; owning the names keeps one copy of each |
| Warn | Exit 0 with the refusal as the hook's `additionalContext` | The session goes on and the model still reads the command to use |
| A note twice | The step skips when the newest comment has the same body | A step run again must not post twice; the tracker's own state decides, no stored flag |
| Adapters without comments | The commands adapter declares `comment` by having a `comment` command | Same rule as `create` and `update`: an operation without a command is refused with the reason |
| Labels on a pull request | The REST `issues/N/labels` endpoint is refused even for a pull request (to it a pull request is an issue); `gh pr edit --add-label` is the way, and GraphQL Labelable mutations are not refused | Same rule as comments; lane labels are the lane's business, not a task change |
| A read-only tracker credential, an MCP server, a CLAUDE.md line | Left out | The ask; enforcement is the guard |

Agent steps: none added. `task-apply` stays one script step; the actions, the guard and the tables are code.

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

```python
# plugins/factory/sfactory/guardsettings.py
"""What the guard reads of a project, with the standard library only, so it stays under a second on a command it
passes: `.factory.toml` `[guard]` and `[sdlc] dir`, and the tracker kind of `<sdlc dir>/tasks.toml`.

    [guard]
    tracker_writes = "block"    # "block": refuse a write around the factory and name the factory command;
                                # "warn": let it run and say so; "off": say nothing. A flow run always blocks.

It owns the names `config` and `tasks/settings` take: `.factory.toml`, the `.factory` default and `tasks.toml`.
Reference: docs/factory-toml.md#guard.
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
SEVERITIES = ("block", "warn", "off")
KEYS = ("tracker_writes",)


class GuardSettingsError(ValueError):
    pass


@dataclass(frozen=True)
class GuardSettings:
    tracker_writes: str = "block"


@dataclass(frozen=True)
class Managed:
    """A repo the factory manages, as the guard sees it."""

    root: Path
    guard: GuardSettings
    tracker_kind: str = ""  # "" when the project keeps no tracker through the factory (no tasks.toml)
    tracker: Mapping[str, Any] = field(default_factory=dict)  # [tracker] less kind and map, as the adapter takes it


def parse(raw: object, where: Path | str) -> GuardSettings:
    if raw is None:
        return GuardSettings()
    if not isinstance(raw, dict):
        raise GuardSettingsError(f"{where}: [guard] must be a table")
    unknown = sorted(set(raw) - set(KEYS))
    if unknown:
        raise GuardSettingsError(f"{where}: unknown key guard.{unknown[0]} (known: {', '.join(KEYS)})")
    value = raw.get("tracker_writes", GuardSettings.tracker_writes)
    if value not in SEVERITIES:
        raise GuardSettingsError(f"{where}: guard.tracker_writes {value!r} is not one of {', '.join(SEVERITIES)}")
    return GuardSettings(value)


def root_of(cwd: str | None) -> Path | None:
    """The checkout root of `cwd` (the nearest folder at or above it holding `.git`) when it has `.factory.toml`, as
    `config` takes it; None when the repo is not managed by the factory."""
    here = Path(cwd or ".").resolve()
    root = next((d for d in (here, *here.parents) if (d / ".git").exists()), None)
    return root if root is not None and (root / CONFIG_NAME).is_file() else None


def load(cwd: str | None) -> Managed | None:
    """The guard's view of the repo of `cwd`; None when it is not managed. A `.factory.toml` that does not read or
    hold gives the default severity: the guard's own trouble never loosens what it refuses (`config` names the error).
    A tasks.toml that does not read gives no tracker (`factory task check` names it)."""
    root = root_of(cwd)
    if root is None:
        return None
    try:
        raw = tomllib.loads((root / CONFIG_NAME).read_text())
        guard = parse(raw.get("guard"), root / CONFIG_NAME)
    except (OSError, tomllib.TOMLDecodeError, GuardSettingsError):
        raw, guard = {}, GuardSettings()
    sdlc = raw.get("sdlc") if isinstance(raw.get("sdlc"), dict) else {}
    try:
        tracker = tomllib.loads((root / str(sdlc.get("dir", SDLC_DIR)) / TASKS_FILE).read_text()).get("tracker")
    except (OSError, tomllib.TOMLDecodeError):
        tracker = None
    if not isinstance(tracker, dict) or not isinstance(tracker.get("kind"), str):
        return Managed(root, guard)
    return Managed(root, guard, tracker["kind"], {k: v for k, v in tracker.items() if k not in ("kind", "map")})
```

```python
# plugins/factory/sfactory/config.py — the import, the names, the Config field and APART, each beside [branches]'s
from . import guardsettings

CONFIG_NAME = guardsettings.CONFIG_NAME

    dir: str = guardsettings.SDLC_DIR  # in class Sdlc: repo-relative folder: processes/*.json, gates.json, blocks/*.toml

    guard: guardsettings.GuardSettings = field(default_factory=guardsettings.GuardSettings)  # [guard]

APART = {"ci": ci_settings.KEYS, "deploy": deploy_settings.KEYS, "machine": (*MACHINE_ROLES, *machine_settings.SHARED),
         "os": oscheck.KEYS, "branches": branches_settings.KEYS, "look": look_settings.KEYS,
         "support": supportsettings.KEYS, "guard": guardsettings.KEYS}

    # in load(), after the [branches] block
    try:
        cfg.guard = guardsettings.parse(raw.get("guard"), path)
    except guardsettings.GuardSettingsError as exc:
        raise ConfigError(str(exc)) from None
```

`tasks/settings.py`: `FILE = guardsettings.TASKS_FILE` (imported from `..guardsettings`).

```python
# plugins/factory/sfactory/trackerwrites.py
"""The writes a session can make to the project's tracker around the factory, and the factory command that makes each
one: what the guard refuses (guard.tracker_writes).

A write made with the tracker's own client changes it with no flow run and no record. Which writes a client can make
is the tracker kind's fact: one module per kind in tasks/around/, named as the port registers the kind (`github` →
tasks/around/github.py), with its client's name (`CLIENT`), its rows (`WRITES`), what one simple command writes
(`found(part) -> Found | None`) and whether that lands in the project's tracker (`ours(found, tracker, cwd)`). A kind
with no module has none the guard knows. tests/test_trackerwrites.py holds each module to a registered kind, each row's
action to the catalog and each row's command to the CLI's parser.
"""

from __future__ import annotations

import importlib
import importlib.util
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import ModuleType
from typing import Any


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


def kind_module(kind: str) -> ModuleType | None:
    """The module of the tracker kind's writes; None when the kind has none the guard knows."""
    name = f"{__package__}.tasks.around.{kind}"
    return importlib.import_module(name) if kind.isidentifier() and importlib.util.find_spec(name) else None


def refusal(command: str, cwd: str, kind: str, tracker: Mapping[str, Any],
            split: Callable[[str], list[str]]) -> str | None:
    """Why the command may not run, leading with the factory command that does the same; None when it writes nothing
    to the project's tracker. `split` gives the line's simple commands (agentresult.simple_commands)."""
    module = kind_module(kind)
    if module is None:
        return None
    for part in split(command):
        hit = module.found(part)
        if hit is None or not module.ours(hit, tracker, cwd):
            continue
        row = hit.write
        did = f"`{row.command.replace('{key}', hit.key)}`" + (f" ({row.note.replace('{key}', hit.key)})" if row.note else "")
        around = f"`{module.CLIENT}` would {row.what} around the factory, with no flow run and no record"
        if row.action:
            return f"use {did} ({row.action}): {around}"
        return f"no factory action does this yet; nearest: {did}. {around}: ask the principal, or file it with `factory task new`"
    return None
```

```python
# plugins/factory/sfactory/tasks/around/__init__.py
"""The writes each tracker kind's own client makes around the factory, one module per kind, named as the port
registers the kind (sfactory/trackerwrites.py says what a module holds). Imported by the guard alone: no adapter here."""
```

```python
# plugins/factory/sfactory/tasks/around/github.py
"""The writes `gh` makes to GitHub Issues, the tracker tasks/providers/github.py keeps (sfactory/trackerwrites.py).

Each row: the write, the catalog action that is the same change, the factory command that runs it, and the `gh`
subcommands, `gh api` paths and GraphQL mutations that make it. Reads (`gh issue list|view|status`, `gh pr …`, a GET)
are in no row; nor are `gh pr comment`, GraphQL `addComment` and the Labelable mutations, which reach pull requests.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ... import identity
from ...guard import LEAD
from ...trackerwrites import Found, Write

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
_ISSUE = re.compile(r"^(?:#?(\d+)|https://github\.com/([^/\s]+/[^/\s]+)/issues/(\d+))/?$")
_TARGET = re.compile(r"^repos/([^/]+/[^/]+)/")


def _flag(words: list[str], *names: str) -> str:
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


def _calls(part: str) -> list[tuple[list[str], str]]:
    """Each gh call that starts a command in this simple command: its words without `-R/--repo` (anywhere), and the
    repo that flag names. An unparseable quote falls back to whitespace words."""
    calls = []
    for match in _CALL.finditer(part):
        rest = part[match.end():]
        try:
            words = shlex.split(rest)
        except ValueError:
            words = rest.replace("'", " ").replace('"', " ").split()
        words = [w.rstrip(")`") for w in words]  # a `$( … )` or backtick call ends at its close
        repo = _repo(_flag(words, "-R", "--repo"))
        kept, skip = [], False
        for w in words:
            if skip or w.startswith("--repo="):
                skip = False
                continue
            skip = w in ("-R", "--repo")
            if not skip:
                kept.append(w)
        calls.append((kept, repo))
    return calls


def _key(words: list[str]) -> tuple[str, str]:
    """The task a gh command names and the repo its URL names: the first argument that is wholly a number, `#N` or an
    issue's URL, so a flag's value such as `--title "fix 3"` is no key; ("KEY", "") when none."""
    for w in words:
        if m := _ISSUE.match(w):
            return m[1] or m[3], m[2] or ""
    return "KEY", ""


def _method(words: list[str]) -> str:
    for i, w in enumerate(words):
        if w in ("-X", "--method") and i + 1 < len(words):
            return words[i + 1].upper()
        if w.startswith("--method="):
            return w.split("=", 1)[1].upper()
    return "POST" if BODY_FLAGS & set(words) else "GET"


def _api(words: list[str], repo: str) -> Found | None:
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


def found(part: str) -> Found | None:
    """The tracker write one simple command makes, the task it names and the repo it targets; None when it makes none."""
    for words, repo in _calls(part):
        if len(words) >= 2:
            sub, reason = f"{words[0]} {words[1]}", _flag(words, "-r", "--reason").lower()
            row = next((w for w in WRITES if sub in w.gh and w.reason in ("", reason)), None)
            if row:
                key, at = _key(words[2:])
                return Found(row, key, repo or at)
        if words and words[0] == "api" and (hit := _api(words, repo)):
            return hit
    return None


def ours(hit: Found, tracker: Mapping[str, Any], cwd: str) -> bool:
    """Whether the write lands in the project's tracker: the repo it targets (else the checkout's origin, the one `gh`
    takes) is the tracker's (`[tracker] repo`, else the checkout's origin, as the adapter takes it)."""
    mine = str(tracker.get("repo", "") or "").lower()
    if not hit.target and not mine:
        return True  # both are the checkout's origin: no git call
    here = "" if hit.target and mine else identity.of(Path(cwd)).lower()
    return (hit.target.lower() or here) == (mine or here)
```

```python
# plugins/factory/sfactory/guard.py — `_LEAD` becomes `LEAD` (the kinds' modules read where a command starts by it);
# the shape, the new function and main(); the run rules stay as they are
TRACKER_SHAPE = re.compile(r"\bgh\s+(?:issue|api|label|-R|--repo)\b")  # held to the kinds' modules by a test


def tracker_writes(command: str, cwd: str | None, unattended: bool) -> tuple[str, str] | None:
    """(the refusal, its severity) for a write made around the factory to the tracker the project's tasks.toml names,
    or None. A repo with no `.factory.toml`, or a project with no tracker kept through the factory, is not the
    guard's. The severity is the repo's `[guard] tracker_writes` in a person's session and always block in a run."""
    if not TRACKER_SHAPE.search(command):
        return None  # the cheap match first: no file read, no parsing
    from . import guardsettings, trackerwrites
    from .agentresult import simple_commands

    managed = guardsettings.load(cwd)
    if managed is None or not managed.tracker_kind:
        return None
    severity = "block" if unattended else managed.guard.tracker_writes
    if severity == "off":
        return None
    why = trackerwrites.refusal(command, str(cwd or managed.root), managed.tracker_kind, managed.tracker, simple_commands)
    return (why, severity) if why else None


def main() -> int:
    unattended = bool(os.environ.get("FACTORY_RUN"))
    warn = ""
    try:
        event = json.load(sys.stdin)
        if event.get("tool_name") not in ("Bash", "Monitor"):
            return 0
        command = (event.get("tool_input") or {}).get("command", "")
        found = tracker_writes(command, event.get("cwd"), unattended)
        why = found[0] if found and found[1] == "block" else None
        warn = found[0] if found and found[1] == "warn" else ""
        if not why and unattended:
            why = check(command, os.environ.get("FACTORY_DEFAULT_BRANCH", "main"), event.get("cwd"))
        why = why or full_suite(event, command)
    except Exception as exc:
        if not unattended:
            return 0  # an ordinary session is never stopped by the guard's own failure
        print(f"factory guard: could not check the command ({exc}); blocked", file=sys.stderr)
        return 2
    if why:
        print(f"factory guard: blocked `{command[:120]}` — {why}", file=sys.stderr)
        return 2
    if warn:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "additionalContext": f"factory guard: {warn}"}}))
    return 0
```

The module docstring of `guard.py` says the tracker rule holds in every session of a managed repo, for the tracker its `tasks.toml` names, and that its severity is `[guard] tracker_writes`.

```json
// plugins/factory/hooks/hooks.json — the PreToolUse command
"command": "set -- \"${FACTORY_ENGINE_STATE:-$HOME/.local/state/solo}\"/driven/*; in=$(cat); case \"$in\" in *'gh issue '*|*'gh api '*|*'gh label '*|*'gh -R'*|*'gh --repo'*) ;; *) [ -n \"$FACTORY_RUN\" ] || [ -e \"$1\" ] || exit 0;; esac; printf '%s' \"$in\" | sh \"${CLAUDE_PLUGIN_ROOT}/launch\" sfactory.guard"
```

## Principles

- principles.reuse: The catalog's `task.update` and `steps.apply`, `change_from`/`draft_from`, the tracker port and its contract suite, the port's kinds as module names, the PreToolUse hook and `sfactory.guard` with its `LEAD` (where a command starts) and `GH`, `agentresult.simple_commands`, `identity.of` for the checkout's origin, the `[branches]`-style settings module, `config.declared()` with the `settings-set` action; new are `task.note`, `comment`, the kinds' tables and `[guard]`, because none of those had a place.
- principles.a-flow: Each of the three is a catalog action run by `task-apply`; the guard exists so a session changes the tracker only through them.
- principles.generic: The actions are written against the port, so GitHub, Jira, memory and commands trackers all take `comment`. The guard is too: it protects the tracker the project's `tasks.toml` names, by that kind's own module, and a kind's writes are that kind's fact; a repo without `.factory.toml`, a project without `tasks.toml`, and a write to another repo are untouched; no project is named, and the refusal cites no project's rule numbers.
- principles.root-cause: The class is "a session changes the factory's tracker around the factory": the missing actions remove the reason, and the guard removes the means in every session for every write the tracker's client can make to it, not the nine seen. GitHub's module is the first; a kind whose client a session can reach adds its module and is held to a registered kind by the same test.
- principles.simple: One capability, one action, one input twice, one table per tracker kind, one three-value setting; no MCP server, no `gh` rewriter, no CLAUDE.md line.
- principles.prior-art: Kubernetes Pod Security Admission's enforce, warn and audit modes give the block, warn and off levels, a policy applied per namespace as this one is per project. Argo CD's out-of-band drift detection (comparing the system of record with what its owner wrote, after the fact) is the alternative left out: the tracker feed could flag changes not made by the factory, but by then the change has no flow run, and a refusal before it costs one retry. Claude Code's PreToolUse hook contract (exit 2 refuses, `additionalContext` informs) is the mechanism, and the `gh` CLI's rule that `api` with fields means POST is taken as is. Not taken: `gh` aliases, a read-only token (a separate decision).
- principles.scales: A new `gh` write or a new action is one row; a new tracker kind is one module, held by the same tests; a new adapter is held by the same contract test.
- principles.a-setting: `[guard] tracker_writes` (block, warn, off), default block, shipped in `guardsettings.py`, changed through `settings-set`.
- principles.one-owner: Each kind's module owns its writes and their commands; the CLI's parser owns the flags, which a test parses each row's command with; the catalog owns the actions; `guardsettings` owns `.factory.toml`, `.factory` and `tasks.toml`, which `config` and `tasks/settings` import; `guard.LEAD` owns where a command starts; `guardsettings.KEYS` is the section's one list.
- principles.one-pattern: No page of its own: the actions and the setting use the Desk's existing generic forms.
- principles.decision-first: The refusal leads with the command to run and its action, then says what was refused and why, in one sentence.
- principles.no-magic-values: The guard decides from the command, the repo's `.factory.toml`, its `tasks.toml` and the setting; no timeout or threshold. The one-second bound is the ask's, proved by what the passing path does (no file read before the shape match, no `config` or `sdlc` import), not a value the code or a test reads.
- principles.code-over-agent: No agent step; the actions, the guard and the tables are code.

## Constraints & Verification

- New files: `trackerwrites.py`, `guardsettings.py` and `tasks/around/` in `plugins/factory/sfactory/`; standard library only; none imports `config`, `sdlc` or a tracker adapter (the guard must start fast).
- `guard.py` imports `guardsettings` and `trackerwrites` only after `TRACKER_SHAPE` matches; `tasks/around/<kind>.py` is imported only for the project's tracker kind.
- The kinds' modules are the only lists of tracker writes: `guard.py` has no pattern for a tracker write but `TRACKER_SHAPE`, which a test holds to the modules' subcommands, as it holds the hook's prefilter.
- A refusal always names a `factory` command that parses with `cli.parser()`; a row with no action says so and still names the nearest command.
- Errors: no `.factory.toml` → pass; no `tasks.toml`, or a tracker kind with no module → pass; a write to another repo → pass; an unreadable or invalid `[guard]` → the default (block), and `config` names the error on the next `factory` command; an unreadable `tasks.toml` → no tracker, and `factory task check` names it; an unparseable quote → whitespace words; an exception (a git call that fails in `ours`, say) → exit 0 in a session, block in a run.
- `task.note` with an empty body is refused (`StepError`, and the catalog's `required`). A tracker without `comment` is refused with `port.require`'s words.
- Do not rewrite `gh` into `factory`. Do not change `gh pr` rules, the lane or `LANDING`. Do not refuse `gh pr comment`, a GraphQL `addComment` or the Labelable mutations.
- A `gh api` POST to `issues/N/comments` or a write to `issues/N/labels` is refused even when N is a pull request of the tracker's repo (to those endpoints a pull request is an issue); `gh pr comment` and `gh pr edit --add-label` are the way for one.
- No sleeps and no wall-clock assertion in tests; the speed test runs the real `python3 -m sfactory.guard` and checks what it imports.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `comment` on every adapter | `tests/test_tracker_port.py` | tools (contract) | A note reads back last with its text, author and time; an empty note and a missing task are refused; an adapter without `comment` in `can` skips |
| 2 | Stand-ins take a comment | `tests/tracker_standins.py` | fixture | GitHub's comments endpoint, Jira's comment endpoint, the commands script's `comment` operation |
| 3 | Apply a note, a body, blocked-by | `tests/test_backlog.py` | tools | `steps.apply` adds the note once when run twice; changes the body; sets and clears `blocked_by` on create and update; the action list holds `task.note`. Refused, each with its words and the tracker unchanged: a note with no run task, an empty or blank body, and a tracker without `comment` (the commands adapter with no `comment` command) |
| 4 | CLI to actions | `tests/test_backlog.py` | tools | Beside `test_the_cli_shows_the_board_a_task_and_checks_the_settings`: `note`, `change --body-file --blocked-by` and `new --blocked-by` call `_act` with those inputs; a `--body-file` that does not exist exits non-zero naming the file and starts no run |
| 5 | The faces | `engine/tests/test_backlog_engine.py` | tools | Beside `test_start_runs_the_bound_flow_on_every_face_and_offers_no_other`: through the API's action table, `task.note` with a body and `task.update` with `blocked_by` run `task-apply` on the memory tracker, and the task reads back with the note last and the blocked-by keys; the Desk's confirm form for `task.update` shows the `Blocked by` field; with a tracker whose `can` lacks `comment`, `task.note` is not offered and says why |
| 6 | The tables against the catalog, the CLI and the port | `tests/test_trackerwrites.py` | tools | Every module in `tasks/around/` names a kind `port.kinds()` registers and has `CLIENT`, `WRITES`, `found` and `ours`; each row's command, `{key}` filled, parses with the real `cli.parser()`, and its verb runs the row's action (`main` run with `_act` replaced); each row with an action names a catalog action whose flow is `task-apply`; each row with none gives a refusal that says so; `guard.TRACKER_SHAPE` and the hook's prefilter match each module's subcommands; `guardsettings.load`'s tracker agrees with `tasks/settings.parse` on the same file; `config.CONFIG_NAME`, `config.Sdlc.dir` and `tasks/settings.FILE` are `guardsettings`'s |
| 7 | Refusals | `tests/test_trackerwrites.py` | tools | In a GitHub-tracked project: `gh issue close 1 --reason "not planned"` leads with `factory task drop 1 --reason`; `gh issue close 1` names `factory task show 1` and no action; `gh api -X POST repos/o/r/issues/1/comments` names `factory task note 1`; `api` with `-f` and no method; `gh issue edit --title "fix 3" 7` names `factory task change 7`; a write to `issues/1/labels`; `sh -c 'gh issue close 1'`, `x=$(gh issue close 1)`, `VAR=x gh …`, `-R` naming the tracker's repo; an unbalanced quote; blocked-by and sub-issue paths; mutations, `closeIssue` with and without `stateReason: NOT_PLANNED` |
| 8 | Passes | `tests/test_trackerwrites.py` | tools | `gh issue list`, `gh issue view`, `gh pr view 1`, `gh api` GET, `gh pr comment`, GraphQL `addComment` and `addLabelsToLabelable`, `git commit -m "… gh issue close 1"`, `echo "gh issue close 1"`; `gh -R other/repo issue close 1`; `gh issue close 1` in a Jira-tracked project and in a project with no `tasks.toml` |
| 9 | The guard in a session | `tests/test_sfactory.py` | tools | A managed GitHub-tracked repo blocks with exit 2; an unmanaged one passes every `gh` command; a folder below a stray parent `.factory.toml` passes; `warn` exits 0 with the context; `off` passes; a bad `[guard]` blocks by default; a broken event exits 0; a `tracker_writes` that raises (a patched `trackerwrites.refusal`) exits 0 |
| 10 | The guard in a run | `tests/test_sfactory.py` | tools | With `FACTORY_RUN` set: `gh issue close 1` exits 2 under `off` and under `warn`; a `tracker_writes` that raises exits 2; a command that is no tracker write but breaks a run rule (a push to the default branch) is still refused |
| 11 | Speed by its causes | `tests/test_sfactory.py` | tools | `python3 -X importtime -m sfactory.guard` on `gh issue list` in a managed repo imports neither `sfactory.config` nor `sfactory.sdlc`; on a line with no tracker-write shape it imports neither `guardsettings` nor `trackerwrites` |
| 12 | The hook | `tests/test_sfactory.py` | tools | The extended `test_the_hook_starts_no_python_until_a_chat_drives_a_step`: no tracker-write shape, no run → no Python, including an event whose cwd holds `github` and whose description says `through`; `gh issue close 1` in the line → Python, stdin passed on |
| 13 | The setting | `tests/test_sfactory.py` | tools | `guardsettings.parse` takes the three values and refuses another and an unknown key; `config.declared()` lists `guard.tracker_writes` |

Existing fixtures: `Repo` (a temp repo with `.factory.toml`; the guard tests add `.factory/tasks.toml` with `[tracker] kind`), `FakeGitHub`, `FakeJira`, `COMMANDS_SCRIPT`, the contract's `Contract` classes, `isolation`. `engine/tests/test_every_face.py` holds the new setting by itself through `config.declared()` and `settings-set`.

## Implementation Checklist

1. Add the `comment` capability and method to `plugins/factory/sfactory/tasks/port.py`.
2. Implement `comment` in `plugins/factory/sfactory/tasks/providers/memory.py`.
3. Implement `comment` in `plugins/factory/sfactory/tasks/providers/github.py`.
4. Implement `comment` in `plugins/factory/sfactory/tasks/providers/jira.py`.
5. Add the `comment` operation to `plugins/factory/sfactory/tasks/providers/commands.py`.
6. Add the comment endpoints to `tests/tracker_standins.py` and the `comment` test to the contract in `tests/test_tracker_port.py`.
7. Add the `task.note` branch to `plugins/factory/sfactory/tasks/steps.py`.
8. Add `task.note` and the `blocked_by` inputs to `plugins/factory/sdlc/catalog.toml`, and update `plugins/factory/sdlc/blocks/task-apply.toml`.
9. Add `note`, `--body-file` and `--blocked-by` to `plugins/factory/sfactory/tasks/cli.py`.
10. Create `plugins/factory/sfactory/guardsettings.py`; declare `[guard]` and take `CONFIG_NAME` and `[sdlc] dir`'s default from it in `plugins/factory/sfactory/config.py`; take `FILE` from it in `plugins/factory/sfactory/tasks/settings.py`.
11. Make `LEAD` public in `plugins/factory/sfactory/guard.py`.
12. Create `plugins/factory/sfactory/trackerwrites.py`, `plugins/factory/sfactory/tasks/around/__init__.py` and `plugins/factory/sfactory/tasks/around/github.py`, and name `around/` in `plugins/factory/sfactory/tasks/__init__.py`.
13. Add `TRACKER_SHAPE`, `tracker_writes` and the new `main` to `plugins/factory/sfactory/guard.py`.
14. Change the hook command in `plugins/factory/hooks/hooks.json`.
15. Document `[guard]` in `docs/factory-toml.md` and the guard's reach in `docs/factory-sdlc.md`.
16. Write `tests/test_trackerwrites.py`; the guard, run, speed, hook and setting tests in `tests/test_sfactory.py`; the apply and CLI tests in `tests/test_backlog.py`; the faces test in `engine/tests/test_backlog_engine.py`.
17. Run `python3 -m unittest tests.test_trackerwrites tests.test_tracker_port tests.test_backlog tests.test_sfactory`, `PYTHONPATH=plugins/factory python3 -m sfactory sdlc check` and `(cd engine && python -m unittest tests.test_backlog_engine tests.test_every_face)`, and fix what they report.

## Acceptance Criteria

- [ ] `factory task change KEY --body-file F`, `factory task note KEY --body-file F` and `factory task new|change --blocked-by A,B` each reach their action with those inputs (`tests/test_backlog.py`), and through the API's action table `task.note` and `task.update` with `blocked_by` run `task-apply` and change the tracker (`engine/tests/test_backlog_engine.py`).
- [ ] `catalog.toml` has `task.note` (needs `comment`) and `blocked_by` inputs on `task.create` and `task.update`; the Desk's form shows `Blocked by`, a tracker without `comment` is not offered `task.note` and is told why (`engine/tests/test_backlog_engine.py`), and `engine/tests/test_every_face.py` passes.
- [ ] The GitHub, Jira, memory and commands trackers pass the contract's `comment` test (`tests/test_tracker_port.py`).
- [ ] In an ordinary session of a GitHub-tracked repo with `.factory.toml`, `gh issue close 1 --reason "not planned"` is refused and the message leads with `factory task drop 1 --reason`; `gh issue close 1` is refused naming `factory task show 1`; `gh api -X POST repos/o/r/issues/1/comments` is refused naming `factory task note` (`tests/test_trackerwrites.py`, `tests/test_sfactory.py`).
- [ ] `gh issue list`, `gh pr view 1` and `gh api` GETs pass with no output from the guard; so do `gh -R other/repo issue close 1`, a commit message that names `gh issue close 1`, and any `gh` write in a project tracked in Jira or with no `tasks.toml`.
- [ ] A test proves the guard's passing path stays under 1 s by what it does: no Python for a line with no tracker-write shape, and no `config` or `sdlc` import for `gh issue list` (`tests/test_sfactory.py`).
- [ ] In a repo with no `.factory.toml` every `gh` command passes.
- [ ] `[guard] tracker_writes` takes block, warn and off, is listed by `config.declared()` and documented in `docs/factory-toml.md`.
- [ ] Every row of every kind's table names a catalog action that exists, or none and says so, and its command parses with the CLI's parser and runs that action (`tests/test_trackerwrites.py`).
- [ ] The guard's own failure never stops a session (exit 0); inside a run it stays fail-closed, and a tracker write is blocked whatever the severity (`tests/test_sfactory.py`).

## Open Questions

- [ ] Should the table's rows with no action (reopen, close as completed, delete, transfer, lock, pin, comment edits, sub-issues, milestone and label objects) each become an action? Recommended: no, file them as tasks when a session needs one, because the ask names three actions and the rest are rare; the refusal says so meanwhile.
- [ ] Should `gh pr comment`, a GraphQL `addComment` and the Labelable mutations be refused? Recommended: no, because they reach pull requests, which are not tracker tasks, and blocking them would stop review work.
- [ ] `warn` reaches the model as hook context, not the person's screen. Recommended: keep it, because a person who set `warn` wants the session to go on; a visible notice can follow with the hook's `systemMessage` if wanted.
- [ ] A read-only tracker credential for sessions, enforced by GitHub. Recommended: a separate task, as the ask says.
- [ ] Writes around a Jira, memory or commands tracker (a Jira CLI, `curl` to its API) are not refused: those kinds have no module yet. Recommended: add a kind's module when a project on it is seen writing around the factory, because none is today and the extension point is in place; the class stays closed for GitHub, where it happened.
- [ ] The ask's "a test measures the guard on a command it passes at under 1 s" is proved by its causes (no Python without the shape, no `config` or `sdlc` import), not by a clock assertion. Recommended: keep, because a wall-clock bound in CI is a timing guess that flakes on a loaded runner and proves nothing about why the path is fast (engineering rules §6).
- [ ] Inside a run, a repo with no `.factory.toml` or no `tasks.toml` no longer has `gh issue` writes blocked by the tracker rule (the earlier draft blocked them). Recommended: keep, because then no tracker of the factory's is at stake, and the run's existing rules still refuse every `gh api` write.
