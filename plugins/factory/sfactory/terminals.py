"""Where a discussion opens (engine.toml `discuss_in`): one function per place, `(folder, argv, title) -> opened`.
Each returns False when it cannot, and the face then shows the command. Standard library only.

The command runs in a window of the person's own app, whose environment is that app's, not the factory's: whatever
started the app may have left it a pin to factory code (pin.py) that is gone by now. So the line names its own: no
pin, the person's installed `factory`, as in any session of theirs."""

from __future__ import annotations

import shlex
from collections.abc import Callable
from pathlib import Path

from . import hostos, pin

UNPINNED = ["env", f"{pin.VAR}="]  # before a command: it runs with no pin, in any shell (`launch` reads empty as none)


def _line(folder: Path, argv: list[str]) -> str:
    return f"cd {shlex.quote(str(folder))} && {shlex.join(UNPINNED + argv)}"


def _terminal(folder: Path, argv: list[str], title: str, run: hostos.Runner | None) -> bool:
    return hostos.open_terminal(_line(folder, argv), run)


def _orca(folder: Path, argv: list[str], title: str, run: hostos.Runner | None) -> bool:
    orca = hostos.find_tool("orca")
    return bool(orca) and (run or hostos.run_here)([orca, "terminal", "create", "--worktree", "active", "--title", title,
                               "--command", _line(folder, argv), "--json"])[0] == 0


OPENERS: dict[str, Callable[[Path, list[str], str, hostos.Runner | None], bool]] = {"terminal": _terminal, "orca": _orca}


def open_in(where: str, folder: Path, argv: list[str], title: str, run: hostos.Runner | None = None) -> bool:
    return OPENERS[where](folder, argv, title, run)
