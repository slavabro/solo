# #783: Tasks change only through the factory: description, notes and blocked-by in the CLI, and a guard on gh writes in every session

**Design:** drafting

## Description

A session in a managed repo changed the tracker around the factory with `gh issue` and `gh api` (nine tasks created, edited, closed, linked and commented on), so no change was a flow run and none left a record (rule 9). Two gaps allowed it: the factory has no action to change a task's description, add a note or set blocked-by from its CLI, so `gh` was the only way; and `sfactory.guard` refuses tracker writes only inside a factory run. This task adds the three actions to the one catalog (so the Desk, the API and the CLI get them) and makes the guard refuse the tracker writes the factory owns in every session of a managed repo, naming the `factory` command that does the same, drawn from one table.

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
| 10 | `plugins/factory/sfactory/trackerwrites.py` | Create | The one table: each tracker write `gh` can make, the catalog action and the `factory` command that does it |
| 11 | `plugins/factory/sfactory/guardsettings.py` | Create | `[guard] tracker_writes`: block, warn or off, read cheaply |
| 12 | `plugins/factory/sfactory/guard.py` | Modify | The tracker rule for every session of a managed repo, before the run-only rules |
| 13 | `plugins/factory/sfactory/config.py` | Modify | `[guard]` is a declared section; `cfg.guard` |
| 14 | `plugins/factory/hooks/hooks.json` | Modify | The hook starts Python for a command that mentions `gh`, in any session |
| 15 | `docs/factory-toml.md` | Modify | The `[guard]` section |
| 16 | `docs/factory-sdlc.md` | Modify | The safety-model line on what the guard refuses, and in which sessions |
| 17 | `tests/tracker_standins.py` | Modify | The stand-ins take a comment from the factory (GitHub, Jira, commands script) |
| 18 | `tests/test_tracker_port.py` | Modify | The contract's `comment` test, run on every adapter |
| 19 | `tests/test_backlog.py` | Modify | `steps.apply` for `task.note`, body and blocked-by; the action list |
| 20 | `tests/test_tasks.py` | Modify | The CLI's arguments reach the actions |
| 21 | `tests/test_trackerwrites.py` | Create | The table against the catalog and the CLI; each refusal; the passes |
| 22 | `tests/test_sfactory.py` | Modify | The guard in an ordinary session, managed or not, its severity, its speed and its hook |

## Technical Design

### The three actions

`task.update` already takes `body` and `blocked_by` in the model (`CHANGEABLE`), `steps.change_from` and `draft_from` read both, and the GitHub, Jira, memory and commands trackers keep blocked-by. What is missing is on the faces: the CLI never sends `body` on `change`, neither action declares `blocked_by` as an input, and no action adds a comment. So:

- **`task.create` and `task.update`** gain one input, `blocked_by` (text: keys separated by commas or spaces; on update `-` clears, as every field does). No step code changes for them.
- **`task.note`** is new: on a task, flow `task-apply`, `needs = "comment"`, input `body` (required). The port gains the capability `comment` and `comment(key, body) -> Task`; every adapter implements it and the contract test holds them to it. A tracker that cannot comment refuses with its reason and the faces hide the action (the port's existing rule). `steps.apply` runs it: it skips the write when the task's newest comment already has this body (a step run again finds the note made, as `apply` does for moves), else calls `tracker.comment` and records the task, which the projection and the feed see as `task.changed`.
- **The CLI**: `factory task note KEY --body-file F`; `factory task change KEY … [--body-file F] [--blocked-by A,B]`; `factory task new … [--blocked-by A,B]`. They go through `_act`, so through the service that checks, previews and starts the flow, like every other task command.

### The guard in every session

```
hook (PreToolUse, Bash|Monitor)
  sh: read stdin; the line mentions `gh`, or a run / driven step exists   → else exit 0, no Python
  python: sfactory.guard
     cheap: "gh" in command?                                              → else the run rules only
     managed repo? (a `.factory.toml` at or above the event's cwd)        → else (outside a run) pass
     trackerwrites.refusal(command)                                       → None: pass
     severity [guard] tracker_writes: block (exit 2 + the refusal) | warn (exit 0 + context) | off
```

- **One table** (`trackerwrites.WRITES`): each row is a write `gh` makes to the tracker: the `gh` subcommands, the `gh api` method and path, or the GraphQL mutations that make it, the catalog action it is, and the `factory` command that does it. The refusal is drawn from the row and names the command with the key found in the `gh` command (`gh issue close 1` → `factory task drop 1 --reason "…"`). A write the factory has no action for yet (reopen, delete, transfer, lock, pin, sub-issues, comment edits, milestone and label objects) is a row with no action: its refusal says so and names the nearest command; the test lists these rows, so a new action closes one by filling its `action`.
- **Writes refused**: `gh issue create|edit|close|reopen|comment|delete|transfer|lock|unlock|pin|unpin`; `gh label create|edit|delete|clone`; `gh api` with a write method (`-X/--method` POST, PUT, PATCH, DELETE, or fields given with no method, which `gh` sends as POST) to issues, their comments, dependencies, sub-issues and labels, milestones and labels; and `gh api graphql` mutations that are issue, milestone or label mutations (`addComment` is left out: it also comments on pull requests, which are not the tracker's).
- **Reads pass**: `gh issue list|view|status`, `gh pr …` (its writes keep their existing rules), `gh api` GET.
- **Shapes seen**: each simple command of the line (`agentresult.simple_commands`, which the run rules already use) is tokenised from where `gh` starts, after `-R/--repo`, so `sh -c '…'`, `$( … )`, `VAR=x gh …` and a global `-R` are seen; an unparseable quote falls back to whitespace.
- **Speed**: the hook's shell prefilter and `"gh" in command` come before any parsing; a command that does not mention `gh` starts no Python in an ordinary session, as today. A command that does (`gh issue list`) starts Python once and finds nothing; a test measures it under one second.
- **Managed**: `guardsettings.load(cwd)` walks up from the event's `cwd` for `.factory.toml`, with no subprocess. No file: the guard does nothing for the tracker.
- **Never stops a session by its own failure** (rule 5): outside a run an exception is exit 0, as now. Inside a run it stays fail-closed.
- **Inside a run** the table applies too and always blocks (a run has no one to read a warning; the severity is for people's sessions, and a run's existing rules stay).

### Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Where a session's tracker writes are refused | The existing PreToolUse hook and `sfactory.guard`, widened from runs to every session of a managed repo | The mechanism exists, is tested and is the one a session meets; no second hook |
| The refusal's command | A row of one table with the catalog action it is; a test holds each action in the catalog and each command's verb in the CLI | One owner (rule 4): a new action or command that drifts fails a test, no second list |
| Rewriting `gh` into `factory` | Not done | A parser of `gh`'s flags breaks with each release; a refusal naming the command is one retry (the ask) |
| Severity | `[guard] tracker_writes` = `block` (default), `warn`, `off`, a `.factory.toml` setting shown and changed in every face | Rule 3 and the ask; a declared setting has its faces through `config.declared()` and `settings-set`, which `test_every_face.py` holds |
| Reading the setting | `guardsettings.load` reads only the `[guard]` table of `.factory.toml` with `tomllib`, validating as the other sections do | `config.load` reads the whole project and cannot be trusted to stay under a second on a command that passes |
| Warn | Exit 0 with the refusal as the hook's `additionalContext` | The session goes on and the model still reads the command to use |
| A note twice | The step skips when the newest comment has the same body | A step run again must not post twice; the tracker's own state decides, no stored flag |
| Adapters without comments | The commands adapter declares `comment` by having a `comment` command | Same rule as `create` and `update`: an operation without a command is refused with the reason |
| A read-only tracker credential, an MCP server, a CLAUDE.md line | Left out | The ask; enforcement is the guard |

Agent steps: none added. `task-apply` stays one script step; the actions, the guard and the table are code.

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

```python
# plugins/factory/sfactory/guardsettings.py
"""`.factory.toml` `[guard]`: how the guard treats a tracker write made around the factory, in a person's session.

    [guard]
    tracker_writes = "block"    # "block": refuse it and name the factory command; "warn": let it run and say so;
                                # "off": say nothing. A flow run's agent steps always block.

Read on its own, with the standard library, so the guard stays under a second on a command it passes; reference:
docs/factory-toml.md#guard.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

SEVERITIES = ("block", "warn", "off")
KEYS = ("tracker_writes",)


class GuardSettingsError(ValueError):
    pass


@dataclass(frozen=True)
class GuardSettings:
    tracker_writes: str = "block"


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


def managed_file(cwd: str | None) -> Path | None:
    """The `.factory.toml` of the repo the session works in: the nearest one at or above `cwd`; None when the repo is
    not managed by the factory."""
    here = Path(cwd or ".").resolve()
    return next((d / ".factory.toml" for d in (here, *here.parents) if (d / ".factory.toml").is_file()), None)


def load(cwd: str | None) -> GuardSettings | None:
    """The guard's settings for the repo of `cwd`; None when the repo is not managed. A file that does not read or
    hold gives the default: the guard's own trouble never loosens what it refuses (`config` names the error)."""
    path = managed_file(cwd)
    if path is None:
        return None
    try:
        return parse(tomllib.loads(path.read_text()).get("guard"), path)
    except (OSError, tomllib.TOMLDecodeError, GuardSettingsError):
        return GuardSettings()
```

```python
# plugins/factory/sfactory/config.py — the import, the Config field and APART, each beside [branches]'s
from . import guardsettings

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

```python
# plugins/factory/sfactory/trackerwrites.py
"""The tracker writes the factory owns, and what does each one: the one table the guard draws its refusals from.

A session that changes the tracker with `gh` changes it around the factory: no flow run, no record (CLAUDE.md rule 9).
Each row is one write `gh` can make, the catalog action that is the same change (sdlc/catalog.toml) and the `factory`
command that runs it. A row with no action is a write the factory has no action for yet: its refusal says so. Reads
(`gh issue list|view`, `gh pr …`, a GET) are in no row. tests/test_trackerwrites.py holds every action to the catalog
and every command's verb to the CLI.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass

# What `gh api` takes as a request body: given with no method, `gh` sends POST.
BODY_FLAGS = {"-f", "-F", "--field", "--raw-field", "--input"}
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
NO_ACTION = "the factory has no action for this yet: ask the principal, or file it with `factory task new`"
REPO = r"repos/[^/]+/[^/]+/"


@dataclass(frozen=True)
class Write:
    what: str  # the write, in words
    action: str  # the catalog action; "" when the factory has none yet
    command: str  # the factory command, `{key}` the task the gh command named (KEY when it named none)
    gh: tuple[str, ...] = ()  # `gh <a> <b>` subcommands that make it
    api: str = ""  # a regex on the `gh api` path (no leading slash) that makes it
    methods: frozenset[str] = WRITE_METHODS
    graphql: tuple[str, ...] = ()  # mutation names that make it


WRITES: tuple[Write, ...] = (
    Write("create an issue", "task.create", 'factory task new --title "…" [--body-file F] [--blocked-by A,B]',
          gh=("issue create",), api=REPO + "issues", methods=frozenset({"POST"}), graphql=("createIssue",)),
    Write("change an issue", "task.update", "factory task change {key} [--title …] [--body-file F] [--blocked-by A,B]",
          gh=("issue edit",), api=REPO + r"issues/\d+|" + REPO + r"issues/\d+/labels(/.*)?",
          graphql=("updateIssue", "addLabelsToLabelable", "removeLabelsFromLabelable")),
    Write("link issues as blocked-by", "task.update", "factory task change {key} --blocked-by A,B",
          api=REPO + r"issues/\d+/dependencies/blocked_by(/.*)?", graphql=("addBlockedBy", "removeBlockedBy")),
    Write("close an issue", "task.drop", 'factory task drop {key} --reason "…"',
          gh=("issue close",), graphql=("closeIssue",)),
    Write("comment on an issue", "task.note", "factory task note {key} --body-file F",
          gh=("issue comment",), api=REPO + r"issues/\d+/comments", methods=frozenset({"POST"})),
    Write("reopen an issue", "", "factory task change {key}", gh=("issue reopen",), graphql=("reopenIssue",)),
    Write("delete, transfer, lock or pin an issue", "", 'factory task drop {key} --reason "…" (to end it)',
          gh=("issue delete", "issue transfer", "issue lock", "issue unlock", "issue pin", "issue unpin"),
          graphql=("deleteIssue", "transferIssue", "lockLockable", "unlockLockable", "pinIssue", "unpinIssue")),
    Write("edit or delete a comment", "", "factory task note {key} --body-file F (a new note)",
          api=REPO + r"issues/comments/\d+", methods=frozenset({"PATCH", "DELETE"}),
          graphql=("updateIssueComment", "deleteIssueComment")),
    Write("make an issue part of another", "", "factory task new --parent {key} (for a new task)",
          api=REPO + r"issues/\d+/sub_issues?", graphql=("addSubIssue", "removeSubIssue")),
    Write("change milestones or labels", "", "factory task setup (makes the labels and milestones the mapping needs)",
          gh=("label create", "label edit", "label delete", "label clone"), api=REPO + r"(milestones|labels)(/.*)?",
          graphql=("createMilestone", "updateMilestone", "deleteMilestone", "createLabel", "updateLabel", "deleteLabel")),
)

_GH = re.compile(r"(?:^|[\s'\"`(])gh\s")
_NUMBER = re.compile(r"(?:^|/issues/|#)(\d+)/?$")


def _words(part: str) -> list[list[str]]:
    """The words after each `gh` of a simple command, past its global `-R/--repo`."""
    found = []
    for match in _GH.finditer(part):
        rest = part[match.end():]
        try:
            words = shlex.split(rest)
        except ValueError:
            words = rest.replace("'", " ").replace('"', " ").split()
        while words and (words[0] in ("-R", "--repo") or words[0].startswith("--repo=")):
            words = words[2:] if words[0] in ("-R", "--repo") else words[1:]
        found.append(words)
    return found


def _key(words: list[str]) -> str:
    """The task a gh command names: the first argument that is a number, `#N` or an issue's URL; else KEY."""
    return next((m[1] for w in words if (m := _NUMBER.search(w))), "KEY")


def _method(words: list[str]) -> str:
    for i, w in enumerate(words):
        if w in ("-X", "--method") and i + 1 < len(words):
            return words[i + 1].upper()
        if w.startswith("--method="):
            return w.split("=", 1)[1].upper()
    return "POST" if BODY_FLAGS & set(words) else "GET"


def _api(words: list[str]) -> tuple[Write, str] | None:
    """The write a `gh api …` makes (`words` start at `api`), and the task its path names."""
    args = [w for w in words[1:] if not w.startswith("-")]
    if not args:
        return None
    if args[0] == "graphql":
        query = " ".join(words)
        row = next((w for w in WRITES if any(re.search(rf"\b{name}\b", query) for name in w.graphql)), None) \
            if "mutation" in query else None
        return (row, "KEY") if row else None
    path = args[0].split("?")[0].strip("/")
    method = _method(words)
    row = next((w for w in WRITES if w.api and method in w.methods and re.fullmatch(w.api, path)), None)
    return (row, _key(re.findall(r"issues/(\d+)", path)[:1])) if row else None


def write_of(part: str) -> tuple[Write, str] | None:
    """The tracker write one simple command makes, and the task it names; None when it makes none."""
    for words in _words(part):
        if len(words) >= 2 and (row := next((w for w in WRITES if f"{words[0]} {words[1]}" in w.gh), None)):
            return row, _key(words[2:])
        if words and words[0] == "api" and (found := _api(words)):
            return found
    return None


def refusal(command: str, split: Callable[[str], list[str]]) -> str | None:
    """Why the command may not run, naming the factory command that does it; None when it writes no tracker. `split`
    is the line's simple commands (agentresult.simple_commands)."""
    if "gh" not in command:
        return None
    for part in split(command):
        if found := write_of(part):
            row, key = found
            did = row.command.replace("{key}", key)
            if row.action:
                return f"`gh` would {row.what} around the factory: no flow run, no record (rule 9). Use `{did}` ({row.action})"
            return f"`gh` would {row.what} around the factory, and {NO_ACTION}; nearest: `{did}`"
    return None
```

`_key` reads a number only when it is the whole argument (`1`, `#1`, an issue's URL), so a flag's value such as `--title "fix 3"` is not a key.

```python
# plugins/factory/sfactory/guard.py — the new function and main(); the run rules stay as they are
def tracker_writes(command: str, cwd: str | None, unattended: bool) -> tuple[str, str] | None:
    """(the refusal, its severity) for a tracker write made around the factory, or None. In a person's session the
    severity is the repo's `[guard] tracker_writes`, and a repo with no `.factory.toml` is not the factory's: nothing is
    refused. In a run it is always block."""
    if "gh" not in command:
        return None  # the cheap match first: no parsing, no file read
    from . import guardsettings, trackerwrites
    from .agentresult import simple_commands

    settings = guardsettings.load(cwd)
    if settings is None and not unattended:
        return None
    severity = "block" if unattended or settings is None else settings.tracker_writes
    why = trackerwrites.refusal(command, simple_commands) if severity != "off" else None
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

The module docstring of `guard.py` says the tracker rule holds in every session of a managed repo, and that its severity is `[guard] tracker_writes`.

```json
// plugins/factory/hooks/hooks.json — the PreToolUse command
"command": "set -- \"${FACTORY_ENGINE_STATE:-$HOME/.local/state/solo}\"/driven/*; in=$(cat); case \"$in\" in *gh*) ;; *) [ -n \"$FACTORY_RUN\" ] || [ -e \"$1\" ] || exit 0;; esac; printf '%s' \"$in\" | sh \"${CLAUDE_PLUGIN_ROOT}/launch\" sfactory.guard"
```

## Principles

- principles.reuse: The catalog's `task.update` and `steps.apply`, `change_from`/`draft_from`, the tracker port and its contract suite, the PreToolUse hook and `sfactory.guard`, `agentresult.simple_commands`, the `[branches]`-style settings module, `config.declared()` with the `settings-set` action; new are `task.note`, `comment`, the table and `[guard]`, because none of those had a place.
- principles.a-flow: Each of the three is a catalog action run by `task-apply`; the guard exists so a session changes the tracker only through them.
- principles.generic: Written against the port, so GitHub, Jira, memory and commands trackers all take `comment`; a repo without `.factory.toml` is untouched; no project is named.
- principles.root-cause: The class is "a session changes the tracker around the factory": the missing actions remove the reason, the table-driven guard removes the means in every session for every write `gh` has to the tracker, not the nine seen.
- principles.simple: One capability, one action, one input twice, one table, one three-value setting; no MCP server, no `gh` rewriter, no CLAUDE.md line.
- principles.prior-art: Claude Code's PreToolUse hook contract (exit 2 refuses, `additionalContext` informs) and the `gh` CLI's rule that `api` with fields means POST; severity levels as lint tools and git hooks use them. Not taken: `gh` aliases, a read-only token (a separate decision).
- principles.scales: A new `gh` write or a new action is one row; a new tracker adapter is held by the same contract test.
- principles.a-setting: `[guard] tracker_writes` (block, warn, off), default block, shipped in `guardsettings.py`, changed through `settings-set`.
- principles.one-owner: `trackerwrites.WRITES` owns what each write is and its command; the catalog owns the actions; `tests/test_trackerwrites.py` ties them; `guardsettings.KEYS` is the section's one list.
- principles.one-pattern: No page of its own: the actions and the setting use the Desk's existing generic forms.
- principles.decision-first: The refusal says what it refused and the command to run, in one sentence.
- principles.no-magic-values: The guard decides from the command, the repo's `.factory.toml` and the setting; no timeout or threshold. The one-second bound is the ask's, tested as behaviour of the prefilter, not a value the code reads.
- principles.code-over-agent: No agent step; the actions, the guard and the table are code.

## Constraints & Verification

- New files: `trackerwrites.py` and `guardsettings.py` in `plugins/factory/sfactory/`; standard library only; neither imports `config` (the guard must start fast).
- `guard.py` imports `guardsettings` and `trackerwrites` only after `"gh" in command`.
- The table is the only list of tracker writes: `guard.py` has no pattern for `gh issue`.
- A refusal always names a `factory` command; a row with no action says so and still names the nearest command.
- Errors: no `.factory.toml` → pass; an unreadable or invalid `[guard]` → the default (block), and `config` names the error on the next `factory` command; an unparseable quote → whitespace words; an exception → exit 0 in a session, block in a run.
- `task.note` with an empty body is refused (`StepError`, and the catalog's `required`). A tracker without `comment` is refused with `port.require`'s words.
- Do not rewrite `gh` into `factory`. Do not change `gh pr` rules, the lane or `LANDING`. Do not refuse `gh pr comment` or a GraphQL `addComment`.
- A `gh api` POST to `issues/N/comments` is refused even when N is a pull request (to that endpoint a pull request is an issue); `gh pr comment` is the way to comment on one.
- No sleeps in tests; the speed test runs the real hook command with a stand-in launcher and the real `python3 -m sfactory.guard` on a passing `gh issue list`.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `comment` on every adapter | `tests/test_tracker_port.py` | tools (contract) | A note reads back last with its text, author and time; an empty note and a missing task are refused; an adapter without `comment` in `can` skips |
| 2 | Stand-ins take a comment | `tests/tracker_standins.py` | fixture | GitHub's comments endpoint, Jira's comment endpoint, the commands script's `comment` operation |
| 3 | Apply a note, a body, blocked-by | `tests/test_backlog.py` | tools | `steps.apply` adds the note once when run twice; changes the body; sets and clears `blocked_by` on create and update; the action list holds `task.note` |
| 4 | CLI to actions | `tests/test_tasks.py` | tools | `note`, `change --body-file --blocked-by` and `new --blocked-by` call `_act` with those inputs |
| 5 | Table against catalog and CLI | `tests/test_trackerwrites.py` | tools | Each row's action is in the catalog; each command's `factory task <verb>` is a parser command; the rows with no action are exactly the listed ones |
| 6 | Refusals | `tests/test_trackerwrites.py` | tools | `gh issue close 1` names `factory task drop 1 --reason`; an `api -X POST` to `issues/1/comments` names `factory task note`; `api` with `-f` and no method; `sh -c`, `-R`, `$( )`; blocked-by and sub-issue paths; mutations |
| 7 | Passes | `tests/test_trackerwrites.py` | tools | `gh issue list`, `gh issue view`, `gh pr view 1`, `gh api` GET, `gh pr comment`, and a commit message that names `gh issue close 1` |
| 8 | The guard in a session | `tests/test_sfactory.py` | tools | A managed repo blocks with exit 2; an unmanaged one passes every `gh` command; `warn` exits 0 with the context; `off` passes; a bad `[guard]` blocks by default; a broken event exits 0 |
| 9 | Speed | `tests/test_sfactory.py` | tools | `gh issue list` through the real `python3 -m sfactory.guard`, and a command with no `gh` through the hook's shell, each under 1 s (monotonic clock; the bound is the ask's) |
| 10 | The hook | `tests/test_sfactory.py` | tools | The extended `test_the_hook_starts_no_python_until_a_chat_drives_a_step`: no `gh`, no run → no Python; `gh` in the line → Python, stdin passed on |
| 11 | The setting | `tests/test_sfactory.py` | tools | `guardsettings.parse` takes the three values and refuses another and an unknown key; `config.declared()` lists `guard.tracker_writes` |

Existing fixtures: `Repo` (a temp repo with `.factory.toml`), `FakeGitHub`, `FakeJira`, `COMMANDS_SCRIPT`, the contract's `Contract` classes, `isolation`. `engine/tests/test_every_face.py` holds the new setting by itself through `config.declared()` and `settings-set`.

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
10. Create `plugins/factory/sfactory/guardsettings.py` and declare `[guard]` in `plugins/factory/sfactory/config.py`.
11. Create `plugins/factory/sfactory/trackerwrites.py`.
12. Add `tracker_writes` and the new `main` to `plugins/factory/sfactory/guard.py`.
13. Change the hook command in `plugins/factory/hooks/hooks.json`.
14. Document `[guard]` in `docs/factory-toml.md` and the guard's reach in `docs/factory-sdlc.md`.
15. Write `tests/test_trackerwrites.py`, the guard, hook, speed and setting tests in `tests/test_sfactory.py`, the CLI tests in `tests/test_tasks.py` and the apply tests in `tests/test_backlog.py`.
16. Run `python3 -m unittest tests.test_trackerwrites tests.test_tracker_port tests.test_backlog tests.test_tasks tests.test_sfactory`, `PYTHONPATH=plugins/factory python3 -m sfactory sdlc check` and `(cd engine && python -m unittest tests.test_every_face)`, and fix what they report.

## Acceptance Criteria

- [ ] `factory task change KEY --body-file F`, `factory task note KEY --body-file F` and `factory task new|change --blocked-by A,B` each run `task-apply` and change the tracker (`tests/test_tasks.py`, `tests/test_backlog.py`).
- [ ] `catalog.toml` has `task.note` (needs `comment`) and `blocked_by` inputs on `task.create` and `task.update`; the Desk and API list them through the one table, and `engine/tests/test_every_face.py` passes.
- [ ] The GitHub, Jira, memory and commands trackers pass the contract's `comment` test (`tests/test_tracker_port.py`).
- [ ] In an ordinary session of a repo with `.factory.toml`, `gh issue close 1` is refused and the message names `factory task drop 1 --reason`; an `api -X POST` to `issues/1/comments` is refused naming `factory task note`.
- [ ] `gh issue list`, `gh pr view 1` and `gh api` GETs pass with no output from the guard.
- [ ] A test measures the guard on a command it passes at under 1 s (`tests/test_sfactory.py`).
- [ ] In a repo with no `.factory.toml` every `gh` command passes.
- [ ] `[guard] tracker_writes` takes block, warn and off, is listed by `config.declared()` and documented in `docs/factory-toml.md`.
- [ ] Every row of `trackerwrites.WRITES` names a catalog action that exists, or none and says so (`tests/test_trackerwrites.py`).
- [ ] The guard's own failure never stops a session (exit 0), and inside a run it stays fail-closed.

## Open Questions

- [ ] Should the table's rows with no action (reopen, delete, transfer, lock, pin, comment edits, sub-issues, milestone and label objects) each become an action? Recommended: no, file them as tasks when a session needs one, because the ask names three actions and the rest are rare; the refusal says so meanwhile.
- [ ] Should `gh pr comment` and a GraphQL `addComment` be refused? Recommended: no, because they comment on pull requests, which are not tracker tasks, and blocking them would stop review work.
- [ ] `warn` reaches the model as hook context, not the person's screen. Recommended: keep it, because a person who set `warn` wants the session to go on; a visible notice can follow with the hook's `systemMessage` if wanted.
- [ ] A read-only tracker credential for sessions, enforced by GitHub. Recommended: a separate task, as the ask says.
