"""Runs `tests/repo/test_at_once_guard.py` for a run pinned to the gate from before the change that moved it there (#899): that gate
names this module from `tests/`. It goes when no open run is pinned to a commit before that change."""

from repo.test_at_once_guard import *  # noqa: F401,F403
