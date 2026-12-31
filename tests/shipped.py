"""The project every project starts from: the factory's own flows, blocks and catalog, no settings of any repo.

A test of what the factory ships reads `shipped_project()`, never this repository's own project, whose flows and
settings change the way any project's do (tests/repo/test_no_own_settings.py holds that)."""

from __future__ import annotations

import atexit
import shutil
import tempfile
from functools import lru_cache
from pathlib import Path

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)
from sfactory import config, sdlc


@lru_cache(maxsize=1)
def _empty_folder() -> Path:
    """One empty project folder per process, removed when the process exits."""
    folder = Path(tempfile.mkdtemp(prefix="shipped-"))
    atexit.register(shutil.rmtree, folder, True)
    (folder / config.CONFIG_NAME).write_text("")
    return folder


def shipped_project() -> sdlc.Project:
    """The project of an empty folder: every flow, block and catalog entry is the factory's own. Loaded fresh on each
    call, so a test that changes what it gets changes no other test's project."""
    return sdlc.load(config.load(_empty_folder()))
