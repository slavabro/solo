"""Every test runs on a state folder of its own, never the user's (`~/.local/state/solo`): the run log,
the tasks projection, worktrees and outputs that a running engine, Desk or `factory` CLI on this machine uses; nor
this machine's git config (GIT_CONFIG_GLOBAL, GIT_CONFIG_NOSYSTEM, below). Imported first by every test module (tests/repo/test_isolation.py checks it), before any `sfactory` module reads where
its state is. A test that wants a folder of its own still sets FACTORY_ENGINE_STATE (or FACTORY_RUNS_DB) itself."""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

# The test tool gives a test its import roots as folders relative to its sandbox (Pants: `.`, `engine`,
# `plugins/factory`, `runtime`, `tests`), which a child started in another folder (a Desk in engine/, `python -c` in a
# test's folder) would look for there. Each reaches every child as the absolute folder it is, ahead of what the child is
# given; a run with no relative root (unittest from the checkout) changes nothing (tests/test_child_roots.py).
_ROOTS = [os.path.abspath(p) for p in sys.path if p and not os.path.isabs(p)]
if _ROOTS:
    os.environ["PYTHONPATH"] = os.pathsep.join([*_ROOTS, *filter(None, [os.environ.get("PYTHONPATH")])])

# The tests may run inside a flow step (an agent proving its build runs `factory verify`), whose environment names its run: a test
# that asks "am I inside a flow step?" must get the answer it sets up, not the one it was launched under. What a run's environment
# sets is cleared before any module reads it; IN_A_RUN keeps whether the tests were launched from one, for the few that need the host
# (the processes, the memory) and cannot have it inside a box. This module runs before any sfactory module, so it names them itself:
# test_isolation holds the list to their owners (runenv.start, flow.step_env, gate.TOLD), and fails on a name one adds and this lacks.
RUN_VARS = ("FACTORY_RUN", "FACTORY_FLOW_RUN", "FACTORY_TARGET", "FACTORY_SUBJECT", "FACTORY_BRANCH", "FACTORY_REPORT",
            "FACTORY_DEFAULT_BRANCH", "FACTORY_ATTEMPT", "FACTORY_OUT", "FACTORY_RESULT", "FACTORY_ENGINE_PYTHON",
            "FACTORY_PROCESS", "FACTORY_STEP", "FACTORY_PROJECT", "FACTORY_PHASE",
            "FACTORY_SCOPE", "FACTORY_BASE", "FACTORY_TIER")  # the last three: sfactory gate.TOLD
IN_A_RUN = any(os.environ.get(name) for name in RUN_VARS)
for name in [*RUN_VARS, *(n for n in os.environ if n.startswith(("FACTORY_IN_", "FACTORY_DATA_")))]:
    os.environ.pop(name, None)

STATE = tempfile.mkdtemp(prefix="factory-test-state-")
TESTS_OWN = {"cache", "config", "share", "claude"}  # FACTORY_HOME, the engine's config and share, the agent's: below

# No test reads or writes this machine's git config: the person's global and system settings (core.hooksPath, commit
# signing, init.defaultBranch, autocrlf) would decide what a test's git does. Every test process and its children get
# a global config of their own, outside the state folder (stores.py declares that folder's names), and none of the
# system's; a repo's own config, which a test sets, still applies. Its one setting: git's auto maintenance is off. From
# git 2.47 a commit, a fetch or a push ends by starting it detached, and it writes in the repo after the command has
# returned, so a test's folder removed meanwhile fails. With it off, every git a test starts is over when it returns.
GIT_HOME = tempfile.mkdtemp(prefix="factory-test-git-")
GIT_CONFIG = os.path.join(GIT_HOME, "config")
Path(GIT_CONFIG).write_text("[maintenance]\n\tauto = false\n")
os.environ["GIT_CONFIG_GLOBAL"] = GIT_CONFIG
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"


def _end() -> None:
    """Registered first, so it runs after every other exit handler: the state folder goes, and a name the run left at
    its top that sfactory/stores.py does not declare (`stores.undeclared`) fails the run, naming it."""
    try:
        from sfactory import stores
        left = [name for name in stores.undeclared(Path(STATE)) if name not in TESTS_OWN]
    finally:
        shutil.rmtree(STATE, True)
        shutil.rmtree(GIT_HOME, True)
        shutil.rmtree(BIN, True)
    if left:
        sys.stdout.flush()
        print(f"tests: the factory's state folder was left holding {', '.join(left)}, which no entry of "
              "plugins/factory/sfactory/stores.py declares: declare each there (PLACES, or STORES for a versioned "
              "store) with what removes it, and name it through stores.place or stores.path", file=sys.stderr,
              flush=True)
        os._exit(1)  # an exit handler can't change the status any other way


atexit.register(_end)
os.environ["FACTORY_ENGINE_STATE"] = STATE
os.environ["FACTORY_HOME"] = os.path.join(STATE, "cache")  # the usage store and run logs, not ~/.cache
# a run pins it to the engine's build: the tests run the code under test. A pin to this checkout's own code is that code
# (the engine's tests import helpers from here after `engine.factory` pinned their tree to it), so it stays.
_OWN = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "plugins", "factory")
if os.path.realpath(os.environ.get("FACTORY_CODE") or os.devnull) != _OWN:
    os.environ.pop("FACTORY_CODE", None)
# A flow step a test runs calls `factory` (the test step's `factory verify --step`): it is this checkout's code, never
# the one installed on the machine (another clone, an engine build) nor none at all (CI). A shim first on PATH, in a
# folder of the tests' own outside the state folder, as the doctor's own run does (sfactory/doctor.py `_shim`).
BIN = tempfile.mkdtemp(prefix="factory-test-bin-")
Path(BIN, "factory").write_text(f'#!/bin/sh\nFACTORY_CODE="{_OWN}" FACTORY_PYTHON="{sys.executable}" '
                                f'exec sh "{os.path.join(_OWN, "launch")}" sfactory "$@"\n')
os.chmod(os.path.join(BIN, "factory"), 0o755)
os.environ["PATH"] = BIN + os.pathsep + os.environ.get("PATH", "")
for name in ("FACTORY_RUNS_DB", "FACTORY_TASKS_DB", "FACTORY_SUPPORT_DB", "FACTORY_LANE_DB"):  # an override in the user's shell names the user's files
    os.environ.pop(name, None)
# the engine's settings (engine.toml: the spend switch, the repos), its builds and the user's factory.toml: the
# tests' own, never the ones the installed engine and the user read
os.environ["FACTORY_ENGINE_CONFIG_DIR"] = os.path.join(STATE, "config")
os.environ["FACTORY_ENGINE_CONFIG"] = os.path.join(STATE, "config", "engine.toml")
os.environ["FACTORY_ENGINE_HOME"] = os.path.join(STATE, "share")
os.environ["FACTORY_USER_CONFIG"] = os.path.join(STATE, "config", "factory.toml")
# No test reads this machine's agent transcripts (~/.claude/projects, which sfactory/usage.py scans for the cost
# pages): a Desk page a test draws would read every session the machine ever ran into a store of its own, and resolve
# each one's folder with git, again in every test process, for longer the more the machine has run. The agent's config
# folder is the tests' own; a test that wants transcripts names its own (usage.PROJECTS).
os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(STATE, "claude")


# No test starts a hold on this machine: caffeinate lights a Mac's display and keeps it awake, systemd-inhibit holds a
# session. What a test asks sfactory/hostos.py to start to keep the machine awake or wake it is recorded here instead,
# and nothing starts (hostos has no state to read, so it is imported now; tests/repo/test_isolation.py checks it).
STARTED: list[list[str]] = []
if _OWN not in sys.path:
    sys.path.insert(0, _OWN)
from sfactory import hostos as _hostos  # noqa: E402

_hostos._start = lambda cmd: STARTED.append(list(cmd))  # type: ignore[assignment]  # recorded; None: nothing held

# No test reads this machine's own record of its sleep: a real nap during a test would change what it sees. The
# machine a test runs on has a record and never slept, until the test says it did (`slept`).
SLEPT: list[_hostos.LastSleep] = []
_real_last_sleep, _real_knows_sleep = _hostos.last_sleep, _hostos.knows_sleep
_hostos.last_sleep = lambda run=_hostos.run_here: SLEPT[-1] if SLEPT else None  # type: ignore[assignment]
_hostos.knows_sleep = lambda: True  # type: ignore[assignment]


def slept(began: float, ended: float) -> None:
    """The machine slept from `began` to `ended` (wall-clock seconds), as its OS would record it."""
    SLEPT.append(_hostos.LastSleep(f"test-{len(SLEPT)}-{began}-{ended}", began, ended))


def need_node() -> None:
    """Node runs the pages' own scripts. Where it is missing the test is skipped, except in CI, where it must be there."""
    if not shutil.which("node"):
        if os.environ.get("CI"):
            raise AssertionError("node is needed in CI: the pages' scripts are run by it")
        raise unittest.SkipTest("node is needed to run the pages' scripts")
