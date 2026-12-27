"""A project's facts that need no project loaded, with the standard library only: the names of its files
(`.factory.toml`, the `[sdlc] dir` default `.factory`, `tasks.toml`), which `config` and `tasks/settings` take from here,
and whether a repo is managed (`.factory.toml` at its checkout root) with the tracker kind and options of
`<sdlc dir>/tasks.toml`, as the PreToolUse hook reads them. `config.load` and `tasks/settings` read the whole project
and are too heavy for every `gh` line.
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
