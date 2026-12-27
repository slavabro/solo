"""Where the installed engine lives, and whether one is: standard library only, so the PreToolUse hook can ask before it
routes a write to a face that needs the engine, without importing engine.py. engine.py takes its home and its
current-build pointer from here (one owner).
"""

from __future__ import annotations

import os
from pathlib import Path

HOME = Path(os.environ.get("FACTORY_ENGINE_HOME", "~/.local/share/solo/engine")).expanduser()
CURRENT = HOME / "current"  # the current build's name; absent until `factory engine install` makes one


def installed() -> bool:
    """Whether this machine has an engine build to start a run on."""
    return CURRENT.is_file()
