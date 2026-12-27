# #690: Change flows and the factory's settings live: one config branch, one checked commit per change, one place to see each

**Design:** drafting

## Description

Every change to how the factory works on a repo (a step's model, a route, a limit, the delivery gate) is a pull request
today, so one line costs hours of branch, approval, CI and lane, and a change to a shipped flow also waits for an engine
deploy. This moves *how the factory works on the repo* to a branch of its own, `factory/config`, and changes it there as
one typed change, checked by code in seconds, committed once (who, why, which run), live at the next step and undone by
one action. What describes the code stays on the default branch and changes by PR. One registry says where each key
lives, one reader answers "settings and flows at revision R", one writer commits, and every face reads and changes
through the one table.

## Files to Create/Modify

| # | File | Action | Description |
|---|---|---|---|
| 1 | `plugins/factory/sfactory/confighome.py` | Create | The registry of homes: each key's home (code or factory), the branch and file names, which paths the branch holds, and the check that a file holds only its own keys |
| 2 | `plugins/factory/sfactory/configbranch.py` | Create | The one writer and the history: a checked fast-forward commit on `factory/config`, its log, the inverse of a commit, creating the branch and its ruleset |
| 3 | `plugins/factory/sfactory/config.py` | Modify | `Revision` (the code commit and the config commit), the one reader `revision` / `load_at`, `parse_raw` reading two files, the pair pinned and read back; `declared()` gains each key's home |
| 4 | `plugins/factory/sfactory/flow.py` | Modify | `at_ref`, `_extract`, `_pinned`, `pin_run`, `unpin_run` take the pair; `publish_change` ends in a commit for a factory-home change; `commit_ops` writes a flow change to the branch; the flow PR openers for flow edits go |
| 5 | `plugins/factory/sfactory/settingskinds.py` | Modify | Each kind names its home; factory-home kinds write `<dir>/settings.toml`, are checked, and commit; code-home kinds still open a PR; the `revert` and `move` kinds |
| 6 | `plugins/factory/sfactory/sdlc.py` | Modify | `live_problems`: the check of a resolved flow set against the running build; `load` reads the overlaid folder |
| 7 | `plugins/factory/sfactory/cli.py` | Modify | The `settings-change` and `flow-change` steps commit; `factory config history`, `factory config revert`, `factory config move`; `factory config` shows each key's home |
| 8 | `plugins/factory/sfactory/guard.py` | Modify | An agent step may never push, delete or write `factory/config` |
| 9 | `plugins/factory/sfactory/engine.py` | Modify | `newer_reads` asks about the pair |
| 10 | `plugins/factory/sdlc/catalog.toml` | Modify | `settings.change` says it commits live (and takes the `revert` and `move` kinds); the new `flow.change` action |
| 11 | `plugins/factory/sdlc/blocks/settings-change.toml` | Modify | The step's words: commits or opens a PR by the kind's home |
| 12 | `plugins/factory/sdlc/blocks/flow-change.toml` | Create | The script step `factory step flow-change`: a flow's ops as one checked commit |
| 13 | `plugins/factory/sdlc/flows/settings-change.json` | Modify | The flow's description: live for the next step, no PR for a factory-home kind |
| 14 | `plugins/factory/sdlc/flows/flow-change.json` | Create | The one-step flow the `flow.change` action starts |
| 15 | `engine/engine/api.py` | Modify | The `config-history` read; `config-revert` action; `flow-change` and `draft-publish` start `flow.change`; each setting's read carries its home, who, when, why |
| 16 | `engine/engine/ops.py` | Modify | Its fifteen `at_ref(root, f"origin/{default}")` calls become `config.revision`; `publish_draft` and `flow-change` start the action; the history read |
| 17 | `engine/engine/settings_change.py` | Modify | `flow_change` beside `change`: starts `flow.change` and returns once the run is recorded |
| 18 | `engine/engine/desk/pages.py` | Modify | The history section of the project's Settings tab with its revert button; every setting form shows its home |
| 19 | `engine/engine/desk/server.py` | Modify | Posts of the revert form |
| 20 | `engine/engine/activities/flows.py` | Modify | Reads the pair through `config.revision` |
| 21 | `engine/engine/activities/repo.py` | Modify | Same |
| 22 | `engine/engine/activities/support.py` | Modify | Same |
| 23 | `engine/engine/feedkinds.py` | Modify | Same; a push to `factory/config` is a change the feed reads |
| 24 | `engine/engine/production.py` | Modify | Same |
| 25 | `engine/engine/schedules.py` | Modify | Same |
| 26 | `engine/engine/steps.py` | Modify | Same |
| 27 | `engine/engine/support/adapters.py` | Modify | Same |
| 28 | `engine/engine/support/cli.py` | Modify | Same |
| 29 | `engine/engine/support/service.py` | Modify | Same |
| 30 | `plugins/factory/sfactory/brief.py` | Modify | Same |
| 31 | `plugins/factory/sfactory/ci/control.py` | Modify | Same |
| 32 | `plugins/factory/sfactory/designscope.py` | Modify | Same |
| 33 | `plugins/factory/sfactory/dispatch_steps.py` | Modify | Same |
| 34 | `plugins/factory/sfactory/lenses.py` | Modify | Same |
| 35 | `plugins/factory/sfactory/runner.py` | Modify | Same |
| 36 | `plugins/factory/sfactory/tasks/cli.py` | Modify | Same |
| 37 | `plugins/factory/sfactory/tasks/steps.py` | Modify | Same |
| 38 | `.github/workflows/ci.yml` | Modify | Fetches `factory/config` and runs `sdlc check` on the pair, so a code PR that would break the live config fails |
| 39 | `docs/BACKLOG.md` | Modify | D-11 and D-14 amended (floors stay on the default branch; flows and factory settings live on `factory/config`); folds in #361 |
| 40 | `docs/factory-toml.md` | Modify | Every key names its home; the one-time move; a refusal names the home |
| 41 | `docs/factory-sdlc.md` | Modify | A settings change and a flow change are commits; history and revert; runs follow at the next step |
| 42 | `tests/test_confighome.py` | Create | The registry: every key has a home, the reference matches the registry, wrong-home refusals |
| 43 | `tests/test_configbranch.py` | Create | The writer's contract: check, fast-forward, conflict, run-keyed retry, history, revert |
| 44 | `tests/test_config_fence.py` | Create | An agent step cannot write the config |
| 45 | `tests/test_settings_kinds.py` | Modify | Kinds by home, the `revert` and `move` kinds |
| 46 | `tests/test_flow_pin.py` | Modify | The pair pinned, kept and let go |
| 47 | `engine/tests/test_every_face.py` | Modify | Each key's home is shown by its read and its action; a key with no home fails |
| 48 | `engine/tests/test_api.py` | Modify | The history read and the revert action |
| 49 | `engine/tests/test_flows_desk.py` | Modify | Reads through the one reader |
| 50 | `engine/tests/test_support.py` | Modify | Reads through the one reader |
| 51 | `engine/tests/test_config_live.py` | Create | End to end on the engine's test environment: a change is live for the next run, a bad one is refused, two at once conflict |

The files holding the project's rules among these: `.github/workflows/ci.yml` (it grants the CI job a fetch of one more
branch and one more check) and the catalog, blocks and flows of the factory's own SDLC (rows 10 to 14: they grant the
new action, step and flow). The build changes no `.factory.toml` and no `.factory/` of any project: the one-time move
is a run of the `move` kind, started after this lands.

## Scope

```toml
blocked_by = []
```

#695 and #697 are blocked by this task; they carry the link, this one has none.

## Technical Design

### The split, key by key

The rule: *does the code need it to be built, tested, run or shipped?* Confirmed against `config.declared()`; the
decisions beyond the ask's table are marked **new**.

| Home | Sections and keys (as `config.declared()` names them) |
|---|---|
| `code` (default branch, PR) | `repo.*`, `verify.*`, `worktree.*`, `ci.*`, `look.*`, `os.*`, `commits.*`, `specs.*`, `files.*`, `sdlc.dir`, `sdlc.skills_dirs` (the folder is found before anything is read from it), `deploy.record`, `deploy.services`, `deploy.environments.*.health` (**new**: `services` names what the code ships) |
| `factory` (branch, live) | `tasks.*`, `dispatch.*`, `limits.*`, `landing.*`, `merge.*`, `review.*`, `support.*`, `upgrade.*`, `efficiency.*`, `sdlc.*` but the two above, `agent.*` and `agent.sandbox.*`, `report.*`, `logs.*`, `branches.*`, `practices.*`, `org.*`, `cost.*`, `budgets`, `lens`, every other `deploy.*` key (gate and soak per environment, order, places), `machine.*` (**new**: roles name hosts, not what the code needs) |

Files on the branch: `<dir>/settings.toml` (the factory column, the same section names as `.factory.toml`),
`<dir>/processes/`, `<dir>/guidance/`, `<dir>/actions.toml`, `<dir>/tasks.toml`, `<dir>/practices/` (a project's
addenda and waivers). Staying with the code: `<dir>/blocks/` (blocks that run scripts), `<dir>/templates/`, the skills.

### One owner of homes

`confighome.py` owns the table (section default, refined by a path where one section splits). Everything else asks it:
the loader refuses a key outside its home, the writer chooses its seam by it, `declared()` carries it, the faces show it,
and a test holds the docs reference to it. No list of keys is kept anywhere else.

### One reader

```
Revision(code="origin/main", config="origin/factory/config" | "")
config.revision(root, branch="", run="")   the run's pinned pair, else both heads as last fetched
config.load_at(root, rev) -> Config        code keys from .factory.toml at rev.code, factory keys from
                                           <dir>/settings.toml at rev.config
flow.at_ref(root, rev) -> Project          the code tree with the config tree's files laid over its <dir>
```

`config.config == ""` is the probe "this project has not moved": every key is read from `.factory.toml` as today. Once
the branch exists the factory column comes from it; a factory key still in `.factory.toml` is ignored and named by
`sdlc check` (the way `RETIRED_KEYS` is), so every moment of the move reads one value. A key in the wrong *branch file*
is refused by the loader and names its home.

### One writer

```
face (check, preview) -> action settings.change | flow.change -> flow run -> script step (the only writer)
   1. fetch factory/config; take its head H
   2. a worktree at H, the code commit's files laid beside it (never staged)
   3. apply the kind's change (settings kinds) or flow.apply and its Ops (a flow)
   4. refuse a path outside the branch's paths (confighome.FACTORY_PATHS)
   5. check: the kind's own validation, then sdlc.live_problems on the resolved view
   6. commit (who, why, run, names changed as trailers), push as a fast-forward
   7. a rejected push is a Conflict: nothing landed, the change re-reads and says so
```

A retry under the same run key finds its commit by the `Factory-Change` trailer and returns it, so a step tried twice
commits once. Revert is the same writer: kind `revert` takes a commit and writes back what it changed, refusing, naming
the path, when a later change touched it.

**Agent steps and judgment.** No agent step is added or changed: the change is typed fields or ops from a form, the
check is code, the commit is code. The Desk's draft-to-ops path stays a person's.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where a key's home lives | `confighome.py`, a longest-path table; no list elsewhere | One owner; a section that splits (`deploy`, `sdlc`) is refined by path, not duplicated |
| Reader signature | `Revision` pair, not a string | The code commit and the config commit move on their own; a pin must hold both, and #695 repins only the second |
| Pins | `refs/factory/flows/<run>` (code, as today) and `refs/factory/config-pins/<run>` | Git refs cannot nest under a ref of the same name; two namespaces keep today's pin untouched |
| Not yet moved | `config == ""` reads one file | A probe of the system (the branch exists or not); the move is a state a project is in, and every project passes through it once |
| Stray factory key in `.factory.toml` after the move | Ignored, named by `sdlc check` | Reuses the `RETIRED_KEYS` pattern; the copy-then-remove move is safe between its two commits |
| A form mixing homes | Refused, naming both homes | One change is one commit; a PR and a commit cannot be one change |
| Revert | A kind of `settings.change` that inverts one commit | "The same action, applied to an earlier revision"; refuses on a later touch instead of guessing a merge |
| Who set it, when and why | Commit trailers `Factory-By`, `Factory-Why`, `Factory-Run`, `Factory-Change`, `Factory-Settings`, read by the history read | The log is the one record; no second table to keep true |
| The history's size | Read whole; the view chooses how much to show | `principles.no-magic-values`: no count of commits in code |
| The ruleset | `deletion` and `non_fast_forward` on `factory/config`, created with the branch | The ask's "guarded by a ruleset"; who may push waits for #444 (Open Questions) |
| Agent fence | `guard.py` rule on the branch name, plus the branch's worktree living outside every agent folder | The guard already owns "what an agent may push"; `factory/*` pushes are allowed today, so the config branch needs its own refusal |
| Mixed-in kinds | `template` stays code (the code ships it); `practice` is factory | Follows the rule above |

**Prior art.** Argo CD and Flux keep desired state in a Git repo apart from the application's source and apply it live,
history and rollback being the log (taken: the separate config branch, revert as a commit; left: the pull-based
reconciler, since the engine reads the commit at each step). GitHub's own rulesets and Terraform Cloud's run-per-change
with a plan check before apply (taken: check then apply, a conflict as a rejected push; left: a human approval, which
decision 2 removes). LaunchDarkly and feature-flag stores record who changed a flag and why on each change (taken: the
trailers).

### Code Examples

```python
# plugins/factory/sfactory/confighome.py
"""Where each setting lives, the one owner of the answer. `code`: what the code needs to be built, tested, run or
shipped; it sits in `.factory.toml` on the default branch and changes by a PR judged with the code. `factory`: how the
factory works on this repo; it sits in `<dir>/settings.toml` on the branch `factory/config` and changes live
(docs/factory-toml.md)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

CODE = "code"
FACTORY = "factory"
BRANCH = "factory/config"
SETTINGS_FILE = "settings.toml"
# What the branch holds under the SDLC folder; nothing else is ever staged on it. Blocks, templates and skills are
# code and stay with the default branch.
FACTORY_PATHS = ("processes", "guidance", "practices", "actions.toml", "tasks.toml", SETTINGS_FILE)

SECTION_HOMES = {
    **{s: CODE for s in ("repo", "verify", "worktree", "ci", "look", "os", "commits", "specs", "files")},
    **{s: FACTORY for s in ("tasks", "dispatch", "limits", "landing", "merge", "review", "support", "upgrade",
                            "efficiency", "sdlc", "agent", "report", "logs", "branches", "practices", "org", "cost",
                            "departments", "budgets", "lens", "deploy", "machine")},
}
# A section that splits: the longest matching path wins; `*` stands for any one name.
PATH_HOMES = {
    ("sdlc", "dir"): CODE,
    ("sdlc", "skills_dirs"): CODE,
    ("deploy", "record"): CODE,
    ("deploy", "services"): CODE,
    ("deploy", "environments", "*", "health"): CODE,
}


def home(path: tuple[str, ...]) -> str | None:
    """The home of the setting at `path` (`("limits", "window")`), or None when no section by that name is declared."""
    best: tuple[int, str] | None = None
    for pattern, where in PATH_HOMES.items():
        if len(pattern) <= len(path) and all(p in ("*", q) for p, q in zip(pattern, path)):
            if best is None or len(pattern) > best[0]:
                best = (len(pattern), where)
    if best is not None:
        return best[1]
    return SECTION_HOMES.get(path[0]) if path else None


def _refined(path: tuple[str, ...]) -> bool:
    """Whether some deeper path of the table at `path` has a home of its own (so the table is read key by key)."""
    return any(len(p) > len(path) and all(a in ("*", b) for a, b in zip(p, path)) for p in PATH_HOMES)


def leaves(raw: dict[str, Any], prefix: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], Any]]:
    """Each setting a parsed file sets, as its path: a table is one setting unless a path inside it has another home."""
    for key, value in raw.items():
        path = (*prefix, key)
        if isinstance(value, dict) and _refined(path):
            yield from leaves(value, path)
        elif isinstance(value, dict) and prefix and prefix[0] == "deploy" and len(path) == 3:
            yield from leaves(value, path)  # deploy.environments.<name> is read key by key
        else:
            yield path, value


def misplaced(raw: dict[str, Any], where: str) -> list[tuple[str, str]]:
    """(setting, its home) for each setting `raw` (a file held at `where`) sets that belongs to the other home."""
    return [(".".join(p), home(p) or "") for p, _ in leaves(raw) if home(p) not in (None, where)]


def refusal(name: str, at: str, belongs: str, file: str, other: str) -> str:
    return (f"{name} is set in {file}, which holds what is {at}'s; it belongs in {other} "
            f"({'a PR to the default branch' if belongs == CODE else 'a change on factory/config, live'})")


def merged(code: dict[str, Any], factory: dict[str, Any]) -> dict[str, Any]:
    """The two files as one table of settings: their homes are disjoint, so a table both sit in joins."""
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in code.items()}
    for key, value in factory.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merged(out[key], value)
        else:
            out[key] = value
    return out
```

```python
# plugins/factory/sfactory/configbranch.py
"""The one writer of the branch `factory/config`, and its history. A change is applied in a worktree at the branch's
head, checked, committed and pushed as a fast-forward; the push being rejected means another change landed first. Only a
flow's script step calls `commit` (a face starts the action, an agent step may not: guard.py)."""

from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import confighome

TRAILERS = ("Factory-By", "Factory-Why", "Factory-Run", "Factory-Change", "Factory-Settings")


class ConfigBranchError(Exception):
    """A change that did not land: the reason in words."""


class Conflict(ConfigBranchError):
    """Another change landed first: nothing of this one did."""


@dataclass(frozen=True)
class Entry:
    sha: str
    when: str  # ISO 8601
    title: str
    who: str
    why: str
    run: str
    settings: tuple[str, ...]
    paths: tuple[str, ...]


def _git(args: list[str], cwd: Path) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        lines = (done.stderr or done.stdout).strip().splitlines()
        raise ConfigBranchError(f"git {args[0]} failed: {lines[-1] if lines else f'exit {done.returncode}'}")
    return done.stdout.strip()


def head(root: Path, fetch: bool = True) -> str:
    """The branch's head commit as the remote has it; empty when the project has no config branch."""
    if fetch:
        subprocess.run(["git", "fetch", "--quiet", "origin", confighome.BRANCH], cwd=root, capture_output=True)
    found = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"origin/{confighome.BRANCH}^{{commit}}"],
                           cwd=root, capture_output=True, text=True)
    return found.stdout.strip() if found.returncode == 0 else ""


def _message(title: str, body: str, trailers: dict[str, str]) -> str:
    lines = "\n".join(f"{k}: {v}" for k, v in trailers.items() if v)
    return f"{title}\n\n{body}\n\n{lines}\n"


def commit(root: Path, folder: str, sha_of_code: str, change: Callable[[Path], tuple[list[str], str, str]],
           check: Callable[[Path], list[str]], *, key: str, who: str, why: str,
           settings: tuple[str, ...] = ()) -> dict[str, str]:
    """`change(tree) -> (paths it may touch, title, body)` applied on the branch's head, then
    `check(tree) -> problems`, then committed and pushed. {sha, branch, title}. ConfigBranchError says why it did
    not land; Conflict when the push found the branch moved on. Safe to run again under the same `key`."""
    tip = head(root)
    if not tip:
        raise ConfigBranchError(f"{root.name} has no {confighome.BRANCH} branch: `factory config move` makes it")
    done = _git(["log", "-1", "--format=%H", f"--grep=^Factory-Change: {key}$", tip], root)
    if done:
        return {"sha": done, "branch": confighome.BRANCH, "title": _git(["log", "-1", "--format=%s", done], root)}
    tree = Path(tempfile.mkdtemp(prefix="factory-config-")).resolve() / "tree"
    _git(["worktree", "add", "--quiet", "--detach", str(tree), tip], root)
    try:
        _lay_code(root, sha_of_code, tree, folder)
        allowed, title, body = change(tree)
        owned = [f"{folder}/{p}" for p in confighome.FACTORY_PATHS]
        outside = [p for p in allowed if not any(p == o or p.startswith(o + "/") for o in owned)]
        if outside:
            raise ConfigBranchError(f"the change touched {', '.join(sorted(outside))}: not on {confighome.BRANCH}")
        if problems := check(tree):
            raise ConfigBranchError("refused: " + "; ".join(problems))
        _git(["add", "--all", "--", *allowed], tree)
        if not _git(["diff", "--cached", "--name-only"], tree):
            raise ConfigBranchError("nothing to change: the branch already says that")
        trailers = {"Factory-By": who, "Factory-Why": why, "Factory-Run": key.split("/")[0], "Factory-Change": key,
                    "Factory-Settings": ",".join(settings)}
        _git(["commit", "--quiet", "-m", _message(title, body, trailers)], tree)
        pushed = subprocess.run(["git", "push", "--quiet", "origin", f"HEAD:refs/heads/{confighome.BRANCH}"],
                                cwd=tree, capture_output=True, text=True)
        if pushed.returncode:
            raise Conflict("another change landed first, so this one did not: read the branch again and repeat it")
        return {"sha": _git(["rev-parse", "HEAD"], tree), "branch": confighome.BRANCH, "title": title}
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=root, capture_output=True)


def _lay_code(root: Path, sha: str, tree: Path, folder: str) -> None:
    """The code commit's files that are not the branch's, laid beside it (never staged), so the resolved flows can be
    loaded and checked in one folder."""
    owned = {f"{folder}/{p}" for p in confighome.FACTORY_PATHS}
    listed = _git(["ls-tree", "-r", "--name-only", sha], root).splitlines()
    wanted = [p for p in listed if not any(p == o or p.startswith(o + "/") for o in owned)
              and (p == ".factory.toml" or p.startswith(f"{folder}/"))]
    if wanted:
        archive = subprocess.run(["git", "archive", "--format=tar", sha, "--", *wanted], cwd=root, capture_output=True)
        subprocess.run(["tar", "-x", "-C", str(tree)], input=archive.stdout, check=True)


def log(root: Path) -> list[Entry]:
    """Every change on the branch, newest first: who, why, which run, the settings it changed."""
    tip = head(root, fetch=False)
    if not tip:
        return []
    sep, end = "\x1f", "\x1e"
    fmt = sep.join(["%H", "%cI", "%s"] + [f"%(trailers:key={t},valueonly,separator=%x2C)" for t in TRAILERS[:4]]
                   + ["%(trailers:key=Factory-Settings,valueonly)"]) + end
    out = _git(["log", f"--format={fmt}", "--name-only", "--no-renames", tip], root)
    entries = []
    for block in out.split(end):
        head_line, _, names = block.strip("\n").partition("\n")
        parts = head_line.split(sep)
        if len(parts) < 8:
            continue
        sha, when, title, who, why, run, _change, settings = (p.strip() for p in parts[:8])
        entries.append(Entry(sha, when, title, who, why, run, tuple(s for s in settings.split(",") if s),
                             tuple(n for n in names.splitlines() if n)))
    return entries


def inverse(root: Path, folder: str, sha: str) -> Callable[[Path], tuple[list[str], str, str]]:
    """The change that writes back what commit `sha` changed. Refuses, naming the path, one a later change touched."""
    def change(tree: Path) -> tuple[list[str], str, str]:
        paths = _git(["diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha], root).splitlines()
        for path in paths:
            after = subprocess.run(["git", "show", f"{sha}:{path}"], cwd=root, capture_output=True, text=True)
            now = (tree / path).read_text() if (tree / path).is_file() else None
            if now != (after.stdout if after.returncode == 0 else None):
                raise ConfigBranchError(f"{path} changed after {sha[:12]}: revert the later change first")
            before = subprocess.run(["git", "show", f"{sha}^:{path}"], cwd=root, capture_output=True, text=True)
            if before.returncode == 0:
                (tree / path).parent.mkdir(parents=True, exist_ok=True)
                (tree / path).write_text(before.stdout)
            else:
                (tree / path).unlink()
        title = _git(["log", "-1", "--format=%s", sha], root)
        return paths, f"revert: {title}", f"Reverts {sha}."
    return change
```

```python
# plugins/factory/sfactory/config.py  (additions; `parse` becomes `parse_raw` over a table, `parse` calls it)
PIN_CONFIG = "refs/factory/config-pins"  # one ref per open flow run: the config commit its settings and flows were read at


@dataclass(frozen=True)
class Revision:
    """What a run's rules are read at: the code's commit and the config branch's. `config` is empty when the project has
    not moved to a config branch, and every setting is then read from `.factory.toml`."""
    code: str
    config: str


def pinned_revision(root: Path, run_id: str) -> Revision | None:
    """The pair a run is pinned to in the repo at `root`; None when the run has no pin there."""
    code = pinned(root, run_id)
    if not code:
        return None
    found = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{PIN_CONFIG}/{run_id}^{{commit}}"], cwd=root,
                           capture_output=True, text=True)
    return Revision(code, found.stdout.strip() if found.returncode == 0 else "")


def revision(root: Path, branch: str = "", run: str = "") -> Revision:
    """The one answer to "at what revision are this project's settings and flows read": the run's pinned pair, else the
    default branch and the config branch as last fetched."""
    if pair := pinned_revision(root, run or os.environ.get(FLOW_RUN, "")):
        return pair
    ref = f"origin/{confighome.BRANCH}"
    moved = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd=root,
                           capture_output=True).returncode == 0
    return Revision(f"origin/{branch or default_branch(root.resolve())}", ref if moved else "")


def settings_text_at(root: Path, ref: str, folder: str) -> str | None:
    """`<dir>/settings.toml` as committed at the config commit `ref`; "" when the branch has none yet, None when `ref` is empty."""
    if not ref:
        return None
    shown = subprocess.run(["git", "show", f"{ref}:{folder}/{confighome.SETTINGS_FILE}"], cwd=root,
                           capture_output=True, text=True)
    return shown.stdout if shown.returncode == 0 else ""


def load_at(root: Path, rev: Revision) -> Config:
    """The settings as committed at `rev`: code keys from `.factory.toml` at `rev.code`, factory keys from the config
    commit; a project that has not moved reads one file."""
    code = text_at(root, rev.code)
    folder = (tomllib.loads(code or "").get("sdlc", {}).get("dir") or Sdlc().dir)
    return parse(root, code, Path(f"{rev.code}:{CONFIG_NAME}"), settings=settings_text_at(root, rev.config, str(folder)))
```

```python
# plugins/factory/sfactory/config.py  (the head of `parse`, replacing the one in place; the rest reads `raw` as before)
def parse(root: Path, text: str | None, path: Path, project: str | None = None,
          settings: str | None = None) -> Config:
    """`project` is the repository's id, read from `root`'s origin when not given. `settings`: `<dir>/settings.toml`'s
    text when the project has a config branch (an empty text when the branch has no such file), else None: the
    factory's keys are then read from `text` too."""
    root = root.resolve()
    cfg = Config(root=root, project=project or identity.of(root))
    if text is None and settings is None:
        return cfg
    given = tomllib.loads(text or "")
    if settings is not None:
        theirs = tomllib.loads(settings)
        for name, belongs in confighome.misplaced(theirs, confighome.FACTORY):
            raise ConfigError(f"{path.parent}/{confighome.SETTINGS_FILE}: " + confighome.refusal(
                name, "the factory's", belongs, confighome.SETTINGS_FILE, ".factory.toml"))
        strays = {n for n, _ in confighome.misplaced(given, confighome.CODE)}
        given = confighome.merged({k: v for k, v in _without(given, strays).items()}, theirs)
        cfg.strays = tuple(sorted(strays))  # named by `factory sdlc check`: delete them from .factory.toml
    raw = {section: {k: v for k, v in body.items() if f"{section}.{k}" not in RETIRED_KEYS} if isinstance(body, dict)
           else body for section, body in given.items()}  # a retired key is ignored; `factory sdlc check` names it
    _check(raw, path)
    # ... the rest of `parse` is unchanged, from `repo = raw.get("repo", {})`
```

```python
# plugins/factory/sfactory/flow.py  (the pin pair, replacing pin_run, unpin_run and _pinned)
def pin_run(root: Path, run_id: str, rev: config_mod.Revision) -> config_mod.Revision:
    """Pin a run to the pair `rev` is now (git is the store: no schema), so every step of it reads the flow, the config
    and the skills as they were when it started, whatever build runs the step. Returns the commits pinned."""
    def resolve(ref: str) -> str:
        found = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd=root,
                               capture_output=True, text=True)
        if found.returncode:
            raise FlowError(f"{ref} is not a commit in {root}")
        return found.stdout.strip()

    code = resolve(rev.code)
    config = resolve(rev.config) if rev.config else ""
    for namespace, sha in ((config_mod.PIN, code), (config_mod.PIN_CONFIG, config)):
        if not sha:
            continue
        done = subprocess.run(["git", "update-ref", f"{namespace}/{run_id}", sha], cwd=root, capture_output=True,
                              text=True)
        if done.returncode:
            raise FlowError(f"could not pin run {run_id}: {done.stderr.strip()}")
    return config_mod.Revision(code, config)


def unpin_run(root: Path, run_id: str) -> None:
    """The run has ended: its pins go (never an error: a pin already gone is the same end)."""
    if run_id:
        for namespace in (config_mod.PIN, config_mod.PIN_CONFIG):
            subprocess.run(["git", "update-ref", "-d", f"{namespace}/{run_id}"], cwd=root, capture_output=True, text=True)


def _pinned(root: Path) -> set[tuple[str, str]]:
    """The (code, config) pairs the repo's open flow runs are pinned to: the trees still wanted besides the newest."""
    def refs(namespace: str) -> dict[str, str]:
        try:
            out = subprocess.run(["git", "for-each-ref", "--format=%(refname) %(objectname)", namespace], cwd=root,
                                 capture_output=True, text=True)
        except OSError:  # the repo is gone: none of its runs is open
            return {}
        rows = (line.split() for line in out.stdout.splitlines()) if out.returncode == 0 else iter(())
        return {r[0].removeprefix(f"{namespace}/"): r[1] for r in rows if len(r) == 2}

    code, config = refs(config_mod.PIN), refs(config_mod.PIN_CONFIG)
    return {(sha, config.get(run, "")) for run, sha in code.items()}
```

```python
# plugins/factory/sfactory/flow.py  (beside publish_change: the seam a factory-home change ends in)
def commit_change(cfg: Config, change: Any, key: str, *, who: str, why: str,
                  settings: tuple[str, ...] = ()) -> dict[str, str]:
    """`change(tree) -> (paths it may touch, title, body)` as one checked commit on the config branch, under `key`
    (the run's id: a retried step commits once). The check is `sdlc.live_problems` on the folder the change wrote into,
    which holds the code's files beside the branch's. {sha, branch, title}."""
    def check(tree: Path) -> list[str]:
        return sdlc.live_problems(sdlc.load(config_mod.load(tree, cfg.project)))

    try:
        return configbranch.commit(cfg.root, cfg.sdlc.dir, config_mod.revision(cfg.root).code, change, check,
                                   key=key, who=who, why=why, settings=settings)
    except configbranch.ConfigBranchError as e:
        raise FlowError(str(e)) from None
```

```python
# plugins/factory/sfactory/settingskinds.py  (publish, replacing the one in place; Kind gains `home`)
@dataclass(frozen=True)
class Kind:
    key: str  # "tasks", "ci", "deploy-policy", "template"
    prefix: str  # its branch prefix: "factory/tasks-settings", ...
    change: Callable[[Config, str, dict[str, str]], Change]  # (cfg, name, fields)
    home: str = ""  # confighome.CODE or FACTORY; empty: the home of the settings its fields name (`settings`)


def home_of(found: Kind, fields: dict[str, str]) -> str:
    """Where the kind's change lands. A form whose settings have two homes is refused naming both."""
    if found.home:
        return found.home
    homes = {confighome.home(tuple(n.split("."))) or "" for n in fields}
    if len(homes) > 1:
        raise KindError("these settings live in two places, so they change one place at a time: "
                        + ", ".join(f"{n} ({confighome.home(tuple(n.split('.')))})" for n in sorted(fields)))
    return homes.pop() if homes else confighome.FACTORY


def publish(cfg: Config, kind: str, name: str, fields: dict[str, str], key: str, *, gh: str = "gh",
            who: str = "", why: str = "") -> dict[str, str]:
    """The kind's change: a commit on the config branch when it describes how the factory works here (live for the
    next step), a PR off the default branch when it describes the code. {url or sha, branch, title}; KindError with
    the reason when it can't be made."""
    found = KINDS.get(kind)
    if found is None:
        raise KindError(f"no kind of settings {kind!r} (one of {', '.join(KINDS)})")
    try:
        change = found.change(cfg, name, dict(fields))
        if home_of(found, fields) == confighome.CODE:
            prefix = f"{found.prefix}-{name}" if name else found.prefix
            return flow_mod.publish_change(cfg, prefix, change, key, gh=gh)
        return flow_mod.commit_change(cfg, change, key, who=who, why=why,
                                      settings=tuple(sorted(fields)))
    except REFUSALS as e:
        raise KindError(str(e)) from None
```

```python
# plugins/factory/sfactory/guard.py  (rules(): one more entry, after the default-branch push rule)
def rules(default_branch: str) -> list[tuple[re.Pattern, str]]:
    b = re.escape(default_branch)
    c = re.escape(confighome.BRANCH)
    return [
        (re.compile(GH + r"api\b[^|;&]*(-X|--method)\s*['\"]?(POST|PUT|PATCH|DELETE)", re.I), "gh api is read-only in a factory run"),
        (re.compile(GH + r"api\b[^|;&]*/(merges?|pulls/\d+/merge)\b"), "merging is the repo's gate's job"),
        (re.compile(GH + r"api\s+graphql\b[^|;&]*(mutation|merge|automerge)", re.I), "gh api graphql is read-only in a factory run"),
        (re.compile(GH + r"(repo|secret|ruleset|variable|auth)\s"), "repo settings, secrets and auth are out of scope"),
        (re.compile(GIT + r"push\b[^|;&]*(\s--force\b|\s-f\b|\s--force-with-lease\b|\s--delete\b|\s-d\b|\s\+|\s--mirror\b|\s--all\b)"),
         "no force pushes, remote deletes or bulk pushes"),
        (re.compile(GIT + rf"push\b[^|;&]*(\s|:|/){b}(\s|$|[;&|])"), f"never push {default_branch}; open a PR"),
        (re.compile(GIT + rf"push\b[^|;&]*{c}(\s|$|[;&|])"),
         f"{confighome.BRANCH} changes by a settings or flow change run, never by an agent step"),
        (re.compile(GIT + r"push(\s+-u)?(\s+origin)?\s*($|[;&|])"), "push a named factory/* branch explicitly"),
        (re.compile(r"\bfind\b[^|;&]*\s-(exec|execdir|ok|okdir|delete)\b"), "find may only list files in a factory run"),
    ]
```

`guard.py` adds `from . import confighome, suite` to its imports. The `HEAD` push rule already refuses `git push origin
HEAD` from anything but a `factory/*` branch; `git push origin HEAD:factory/config` matches the new rule.

```toml
# plugins/factory/sdlc/blocks/flow-change.toml
kind = "script"
name = "Commit the flow change"
does = "Checks the run's flow change (a flow and its ops) against the running build and commits it on the config branch: live for the next step, one commit that says who, why and which run."
run = ["factory step flow-change"]
runs_in = ["session", "engine"]
checkout = false
```

```json
// plugins/factory/sdlc/flows/flow-change.json
{
  "name": "Change a flow",
  "description": "The factory's one way a face changes a flow (a step's model, a route, an added or removed step): one step that checks the change and commits it on the config branch. It is live for the next step of every run.",
  "department": "cos",
  "runs_in": ["engine", "session"],
  "parallel": true,
  "triggers": [{"manual": true}],
  "steps": [
    {"id": "commit", "block": "factory:flow-change", "stage": "Commit", "description": "Check the change and commit it"}
  ]
}
```

```toml
# plugins/factory/sdlc/catalog.toml  (after [actions."settings.change"], whose `does` now says it commits live)
[actions."settings.change"]
name = "Change settings"
does = "changes one kind of the project's settings: a setting of how the factory works here is one checked commit on the config branch, live for the next step; a setting the code needs is a PR (settings: any setting by <section>.<key>, a table as its TOML; practice, tasks, deploy-policy, support, dispatch, limits, landing, review, executors; verify, ci, template as a PR; revert: write back one earlier change by its commit; move: carry the project's settings and flows to the config branch)"
on = "project"
flow = "settings-change"
inputs = [
  { name = "kind", label = "Kind", type = "text", required = true, help = "settings, practice, tasks, ci, deploy-policy, support, template, dispatch, limits, landing, review, executors, verify, revert or move" },
  { name = "name", label = "Name", type = "text", help = "the template's name, for a template override; the practice's, for its addendum; the commit, for a revert" },
  { name = "values", label = "Values", type = "long", help = "the fields, as a JSON object of text" },
]

[actions."flow.change"]
name = "Change a flow"
does = "changes one of the project's flows (a step's model or route, an added or removed step) as one checked commit on the config branch, live for the next step of every run"
on = "project"
flow = "flow-change"
inputs = [
  { name = "process", label = "Flow", type = "text", required = true, help = "the flow's id" },
  { name = "ops", label = "Changes", type = "long", required = true, help = "the changes, as a JSON list of ops (flow.op_to_dict)" },
]
```

### Faces

The one table (`engine/api.py`) gains: a read `config-history` (project): every change on the branch, newest first, with
who, why, run and the settings and files it touched; and an action `config-revert` (project, commit) that starts
`settings.change` with kind `revert`. Every setting's existing read adds three columns drawn from the registry and the
log: its home, and (for a factory-home setting) who set it, when and why, found as the newest commit whose
`Factory-Settings` trailer names it. The Desk's Settings tab shows the history as a table under the settings, a revert
button on each row that names the commit, and each form says its home; the CLI shows the same through
`factory engine get config-history`, `factory engine do config-revert`, and `factory config history|revert|move`.
The faces carry no logic: they read `configbranch.log` and `confighome.home` through the table.

### The move

`settings.change` kind `move` (also `factory config move`) carries a project's keys across in two commits: (1) on
`factory/config` (created here with its ruleset): `<dir>/settings.toml` holding the factory column of `.factory.toml`, and
`processes/`, `guidance/`, `practices/`, `actions.toml`, `tasks.toml` copied from the default branch; (2) a PR to the
default branch that removes those keys and files. Between the two every reader sees the branch's value and ignores the
stray (above). The PR is an ordinary D-11 approval, once per project.

## Principles

- principles.reuse: Reuses `settingskinds` and its allowed-paths guard, the run key of `publish_change`, `flow.apply` and its Ops, `pin_run`/`at_ref`/`_extract`, `config.declared()`, the one table of reads and actions, `guard.py`, `RETIRED_KEYS`' ignore-and-name pattern and `tomledit`. New: `confighome` (no registry of homes exists), `configbranch` (nothing commits to a branch; the PR openers end in a PR), `flow.change` (flow edits start no action today: `publish_draft` runs from the face).
- principles.a-flow: Both changes are flow runs (`settings.change`, `flow.change`); only that flow's script step writes the branch, and the face only checks, previews and starts. `publish_draft` and the Desk's `flow-change` stop publishing from the face.
- principles.generic: Names no project: homes are by section, the branch name is one constant, the SDLC folder is `[sdlc] dir`; it works for any tracker and agent client, and the factory migrates as one project among them.
- principles.root-cause: The cause of "one line costs hours" is that policy and code share one judged home; the class is fixed by splitting homes by one rule and registering each key, so a new key must declare one (the registry test fails otherwise), not by a faster PR lane.
- principles.simple: Two small modules, one reader type and one writer. No reconciler, no approval stage, no schema: git is the store, the log is the history, trailers are the audit. Revert refuses instead of merging.
- principles.prior-art: Argo CD and Flux (config repo apart from source, history as rollback), Terraform Cloud (check, then apply, per change), feature-flag stores (who and why per change); the table above says what is taken and left.
- principles.scales: A new key, flow or kind is a registry entry or a file on the branch; the history is read whole and the view decides how much to show; the pin pair holds at a hundred open runs (one ref each).
- principles.a-setting: No new setting: the branch name is fixed by decision 1 and a constant with that reason; who may push is #444's setting.
- principles.one-owner: Homes: `confighome`; values: the branch; history: its log; meaning: `docs/factory-toml.md` held to the registry by a test; flows' meaning: `docs/factory-sdlc.md`. No list of keys is kept elsewhere.
- principles.one-pattern: The history is a table and a button from the design system's parts (`plugins/factory/sfactory/ui`), no page-local markup; a sample on `/design` is not needed as no new component is added.
- principles.decision-first: The history leads with what changed, who and why; the commit and paths sit in the row's detail.
- principles.no-magic-values: The conflict is the rejected push (an event), a retry is keyed to the run, the "moved" state is a probe (the branch exists), the history has no count, the pin namespaces are names; no timer, poll or sleep, and the tests drive a real local git remote, never a sleep.
- principles.code-over-agent: No agent step added or changed; the check, the commit, the history, the revert and the move are code and script steps.

## Constraints & Verification

- New files: `confighome.py` and `configbranch.py` in `plugins/factory/sfactory/`, stdlib only, no I/O in `confighome.py`. Every reader of a ref calls `config.revision` and then `load_at`/`at_ref`; no call site writes `f"origin/{default}"` again.
- Only `configbranch.commit` writes the branch; only a script step calls it; it never force-pushes. `FACTORY_PATHS` is the one list of what the branch holds.
- A key in the wrong branch file: `ConfigError` naming its home (loader) or `KindError` (writer). A stray factory key in `.factory.toml` after the move: ignored, named by `sdlc check`.
- Errors and what happens: a form mixing homes: refused naming both; a check failing: nothing committed, each problem named (an exit to a missing step names the step); push rejected: `Conflict`, nothing landed; revert of a commit a later change touched: refused naming the path; nothing to change: refused; the branch missing: refused saying `factory config move` makes it.
- Floors stay factory code: `sdlc.live_problems` refuses any change that removes a floor, and no key names one.
- Do not: add a second list of keys, write a flow file by hand in a face, add a compatibility reader for the old layout beyond the `config == ""` probe, add a timer to wait for a change, or let `ops.py` read a file itself.
- The build changes no project's `.factory.toml`, `.factory/` or branch; the move is a later run.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | Every declared key has a home | `tests/test_confighome.py` | unit | For each `config.declared()` name, `home` is code or factory; a made-up key fails |
| 2 | The reference matches the registry | `tests/test_confighome.py` | unit | Every key `docs/factory-toml.md` names has a home, and every declared key is named there |
| 3 | A key in the wrong file is refused, naming its home | `tests/test_confighome.py` | unit | `[verify]` in `settings.toml` raises `ConfigError` saying code and a PR |
| 4 | A section that splits | `tests/test_confighome.py` | unit | `deploy.record` code, `deploy.environments.prod.gate` factory, `sdlc.dir` code, `sdlc.model` factory |
| 5 | A stray factory key is ignored once moved | `tests/test_confighome.py` | unit | The branch's value wins, `cfg.strays` names the key; before the move the file's value is read |
| 6 | A change lands as one commit with its trailers | `tests/test_configbranch.py` | integration (a local bare remote) | Who, why, run and settings are read back by `log` |
| 7 | A refused check commits nothing | `tests/test_configbranch.py` | integration | A flow with an exit to a missing step is refused, the message names the step, the head is unmoved |
| 8 | Two concurrent changes | `tests/test_configbranch.py` | integration | One lands, the other gets `Conflict` |
| 9 | A retried step commits once | `tests/test_configbranch.py` | integration | The same key returns the first commit |
| 10 | Revert | `tests/test_configbranch.py` | integration | Restores the earlier value as a new commit; refuses naming the path after a later touch |
| 11 | The branch holds only its paths | `tests/test_configbranch.py` | unit | A change touching `.factory.toml` or `blocks/` is refused |
| 12 | An agent step cannot write the config | `tests/test_config_fence.py` | unit | `guard.check` refuses each way of pushing or deleting `factory/config`; the default sandbox and allow lists name no write to the writer's worktree; no agent block's tools include `factory step settings-change` or `flow-change` |
| 13 | Kinds by home | `tests/test_settings_kinds.py` | integration | `limits` and `dispatch` commit; `verify` still opens a PR; a mixed form is refused |
| 14 | The pair is pinned, kept, let go | `tests/test_flow_pin.py` | integration | A run keeps the commits it started on while the branch moves; the trees stay while pinned; `unpin_run` removes both |
| 15 | Every key has its home in the faces | `engine/tests/test_every_face.py` | unit | The `settings` read carries each key's home; a key with no home fails |
| 16 | History and revert on the table | `engine/tests/test_api.py` | integration | `config-history` lists changes; `config-revert` starts `settings.change` kind `revert` |
| 17 | Live for the next run | `engine/tests/test_config_live.py` | end to end (the engine's test environment) | A step's model and a `[limits]` value changed through the actions are read by the next run with no PR; a revert is live the same way |

Fixtures to reuse: the local bare-remote repo helpers of `tests/test_flow_pin.py`, `engine/tests/` Temporal test
environment helpers (time skipping, mocks under the real activity names), and the `faces_gaps` mechanism of
`test_every_face.py`.

## Looks

```toml
[[look]]
id = "history"
page = "/settings"
widths = [390, 1280]
schemes = ["light", "dark"]
```

## Implementation Checklist

1. Create `plugins/factory/sfactory/confighome.py` as specified.
2. Create `tests/test_confighome.py` (tests 1 to 5) and see them fail, then add the `Revision`, `revision`, `load_at`, `settings` parameter of `parse` and `home` in `declared()` in `plugins/factory/sfactory/config.py` until they pass.
3. Modify `plugins/factory/sfactory/flow.py`: `pin_run`, `unpin_run`, `_pinned`, `_extract` and `at_ref` take the pair; the extracted tree lays the config tree's `<dir>` files over the code tree's.
4. Modify `tests/test_flow_pin.py` (test 14).
5. Create `plugins/factory/sfactory/configbranch.py` as specified, with `ensure` (the branch and its ruleset) for the move.
6. Modify `plugins/factory/sfactory/sdlc.py`: `live_problems`, and `load` over the overlaid folder.
7. Create `tests/test_configbranch.py` (tests 6 to 11).
8. Modify `plugins/factory/sfactory/flow.py`: `commit_change` and `commit_ops` over `configbranch.commit`; the flow edit publishers end in a commit.
9. Modify `plugins/factory/sfactory/settingskinds.py`: `home`, `home_of`, `publish`, factory-home kinds writing the factory settings file, the `revert` and `move` kinds.
10. Modify `tests/test_settings_kinds.py` (test 13).
11. Modify `plugins/factory/sfactory/guard.py` and create `tests/test_config_fence.py` (test 12).
12. Modify `plugins/factory/sfactory/cli.py`: the `settings-change` and `flow-change` steps, `factory config history|revert|move`, the home in `factory config`.
13. Modify `plugins/factory/sfactory/engine.py`: `newer_reads` over the pair.
14. Modify `plugins/factory/sdlc/catalog.toml`, `plugins/factory/sdlc/blocks/settings-change.toml`, `plugins/factory/sdlc/flows/settings-change.json`; create `plugins/factory/sdlc/blocks/flow-change.toml` and `plugins/factory/sdlc/flows/flow-change.json`.
15. Modify `engine/engine/settings_change.py`: `flow_change`.
16. Modify `engine/engine/ops.py`: reads through `config.revision`; `publish_draft` and the flow edit start `flow.change`; the history read.
17. Modify `engine/engine/api.py`: `config-history`, `config-revert`, each setting's home, who, when and why.
18. Modify `engine/engine/desk/pages.py` and `engine/engine/desk/server.py`: the history table, the revert button, each form's home.
19. Modify the remaining callers to read through `config.revision`: `engine/engine/activities/flows.py`, `engine/engine/activities/repo.py`, `engine/engine/activities/support.py`, `engine/engine/feedkinds.py`, `engine/engine/production.py`, `engine/engine/schedules.py`, `engine/engine/steps.py`, `engine/engine/support/adapters.py`, `engine/engine/support/cli.py`, `engine/engine/support/service.py`, `plugins/factory/sfactory/brief.py`, `plugins/factory/sfactory/ci/control.py`, `plugins/factory/sfactory/designscope.py`, `plugins/factory/sfactory/dispatch_steps.py`, `plugins/factory/sfactory/lenses.py`, `plugins/factory/sfactory/runner.py`, `plugins/factory/sfactory/tasks/cli.py`, `plugins/factory/sfactory/tasks/steps.py`.
20. Modify `engine/tests/test_flows_desk.py`, `engine/tests/test_support.py`, `engine/tests/test_api.py` and `engine/tests/test_every_face.py` (tests 15, 16).
21. Create `engine/tests/test_config_live.py` (test 17).
22. Modify `.github/workflows/ci.yml`: fetch the config branch and run `sdlc check` on the pair.
23. Modify `docs/BACKLOG.md`, `docs/factory-toml.md`, `docs/factory-sdlc.md`.
24. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [ ] `confighome.home` answers for every name in `config.declared()`, and a test fails for one that has none (`tests/test_confighome.py`).
- [ ] `[verify]` written in `<dir>/settings.toml` is refused, naming the default branch as its home; `[verify]` still changes only by PR (`tests/test_confighome.py`, `tests/test_settings_kinds.py`).
- [ ] `docs/factory-toml.md` names each key's home, and a test fails when it names a key the registry lacks or omits one it has.
- [ ] A step's model change (`flow.change`) and a `[limits]` value change (`settings.change`) are each commits on `factory/config` that the next run reads, with no PR, CI run or deploy (`engine/tests/test_config_live.py`).
- [ ] A change with an exit to a missing step is refused, and the refusal names the step; nothing is committed (`tests/test_configbranch.py`).
- [ ] Two concurrent changes: one lands, the other is told it conflicts (`tests/test_configbranch.py`).
- [ ] A revert is one `settings.change` run and live the same way; it refuses, naming the path, when a later change touched it.
- [ ] Each change is one commit carrying who, why, the run and the settings it changed, shown by the `config-history` read on the Desk, the API and the CLI.
- [ ] An open run keeps the pair of commits it started on while the branch moves (`tests/test_flow_pin.py`).
- [ ] No agent step can push, delete or write `factory/config`, proved by `tests/test_config_fence.py`.
- [ ] Every setting's read shows its home, and `test_every_face` holds each key to a read and an action.
- [ ] `.github/workflows/ci.yml` fetches `factory/config` and fails a code PR whose pair `sdlc check` refuses.
- [ ] D-11 and D-14 in `docs/BACKLOG.md` say where each now lives.
- [ ] The history on the Settings tab has no sideways scroll at phone width and reads in both themes (look:history).

## Open Questions

- [ ] Split? About fifty files across three slices, each usable alone. Recommended: build whole, because the reader's pair, the writer and the faces only make sense together; if split, (A) rows 1 to 4, 6, 19 to 20 (the registry, the pair reader and pins), (B) the writer, kinds, guard and CI (rows 2, 5, 7 to 14), (C) the faces, history, revert, the move and docs.
- [ ] `[machine]` and the practices' addenda are not in the ask's table. Recommended: `machine` on the branch (roles name hosts, not code needs) and `<dir>/practices/` on the branch (a project's addenda are how the factory reviews here).
- [ ] Mixed settings tables: `deploy.record`, `deploy.services` and `deploy.environments.*.health` are code, every other `[deploy]` key factory. Recommended: as listed; `services` names what the code ships and `health` how the app proves itself.
- [ ] Who may push the branch. Recommended: the ruleset blocks deletion and non-fast-forward now and the guard fences agents; restricting pushes to the factory's identity waits for #444.
- [ ] A form of settings from both homes at once. Recommended: refused naming both homes, since one change is one commit.
- [ ] The first move per project is an ordinary D-11 approval of the PR removing keys. Recommended: keep it; it is the one change D-11 still asks about.
