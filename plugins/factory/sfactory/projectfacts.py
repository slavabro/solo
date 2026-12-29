"""A project's facts that need no project loaded, with the standard library only: the names of its files
(`.factory.toml`, the `[sdlc] dir` default `.factory`, `tasks.toml`), which `config` and `tasks/settings` take from here;
where its factory files are read (`config_commit`, `side`: the one owner of both, which `config` builds on); and whether
a repo is managed (`.factory.toml` at its checkout root) with the tracker kind and options of `<sdlc dir>/tasks.toml`,
as the PreToolUse hook reads them. `config.load` and `tasks/settings` read the whole project and are too heavy for every
`gh` line.
"""

from __future__ import annotations

import os
import subprocess
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import confighome

CONFIG_NAME = ".factory.toml"  # config.CONFIG_NAME
SDLC_DIR = ".factory"  # [sdlc] dir's default, config.Sdlc.dir
TASKS_FILE = "tasks.toml"  # tasks/settings.FILE
PIN = "refs/factory/flows"  # config.PIN: one ref per open flow run, the code commit it was read at
PIN_CONFIG = "refs/factory/config-pins"  # config.PIN_CONFIG: one ref per open flow run, the config commit it was read at
FLOW_RUN = "FACTORY_FLOW_RUN"  # config.FLOW_RUN: set in every flow step's environment, the run's id
FETCHED = f"refs/remotes/origin/{confighome.BRANCH}"  # the config branch as last fetched


def _refs(root: Path, run: str) -> dict[str, str]:
    """The run's two pins (none when `run` is "") and the config branch as last fetched, by ref name -> commit: one
    `git for-each-ref`; {} where `root` is no repo."""
    names = [*((f"{PIN}/{run}", f"{PIN_CONFIG}/{run}") if run else ()), FETCHED]
    try:
        found = subprocess.run(["git", "for-each-ref", "--format=%(refname) %(objectname)", *names], cwd=root,
                               capture_output=True, text=True)
    except OSError:  # no such folder: nothing is committed there
        return {}
    return dict(line.split(" ", 1) for line in found.stdout.splitlines()) if found.returncode == 0 else {}


def _config_of(have: Mapping[str, str], run: str) -> str:
    """`config_commit`'s answer from the refs `_refs` read."""
    if run and f"{PIN}/{run}" in have:
        return have.get(f"{PIN_CONFIG}/{run}", "")
    return f"origin/{confighome.BRANCH}" if FETCHED in have else ""


def config_commit(root: Path, run: str | None = None) -> str:
    """The config commit a project's factory files are read at in the clone at `root`, the one answer: the run's own
    pin (`run`; None: FLOW_RUN's, "": none; "" for a run pinned before its project moved, whose pair is its code commit
    alone), else the config branch as last fetched (`origin/factory/config`); "" when there is neither. One
    `git for-each-ref`."""
    run = os.environ.get(FLOW_RUN, "") if run is None else run
    return _config_of(_refs(root, run), run)


def side(root: Path, folder: str) -> str:
    """Where a project's factory files (confighome.FACTORY_PATHS) are read in `root`, the one rule, a run reads the pair
    it started on: "" for its folder `<root>/<folder>` itself, when that holds them (a tree laid with the branch's side
    always has `settings.toml`) or there is nothing else to read; else the config commit (`config_commit`); else, for a
    run pinned before its project moved (a code pin, no config pin) whose checkout has since taken the move in (its
    `.factory.toml` says so), the run's code commit, where its files are: `config.laid` lays it as any config commit
    (configbranch.lay_branch). A copy left in a checkout's folder after the move is never read (`factory sdlc check`
    names it). One `git for-each-ref`."""
    if (root / folder / confighome.SETTINGS_FILE).is_file():
        return ""
    run = os.environ.get(FLOW_RUN, "")
    have = _refs(root, run)
    if commit := _config_of(have, run):
        return commit
    return have.get(f"{PIN}/{run}", "") if run and _says_moved(root) else ""


def _says_moved(root: Path) -> bool:
    """Whether the checkout's `.factory.toml` says the project has moved (confighome.MARK); a missing or broken one
    says nothing (its reader refuses it with the parser's words)."""
    try:
        return confighome.marked(tomllib.loads((root / CONFIG_NAME).read_text()))
    except (OSError, tomllib.TOMLDecodeError):
        return False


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
        folder = str(sdlc.get("dir", SDLC_DIR))
        commit = side(root, folder)
        if commit:  # the config commit's own file, read in place: no checkout holds it
            shown = subprocess.run(["git", "show", f"{commit}:{folder}/{TASKS_FILE}"], cwd=root, capture_output=True,
                                   text=True)
            text = shown.stdout if shown.returncode == 0 else ""
        else:
            text = (root / folder / TASKS_FILE).read_text()
        tracker = tomllib.loads(text).get("tracker")
    except (OSError, tomllib.TOMLDecodeError):
        return Managed(root)
    if not isinstance(tracker, dict) or not isinstance(tracker.get("kind"), str):
        return Managed(root)
    return Managed(root, tracker["kind"], {k: v for k, v in tracker.items() if k not in ("kind", "map")})
