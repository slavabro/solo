"""Runs `tests/repo/test_nothing_unused.py` for a run pinned to the gate from before the change that moved it there (#899): that gate
names this module from `tests/`. It goes when no open run is pinned to a commit before that change."""

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
from repo.test_nothing_unused import *  # noqa: F401,F403
