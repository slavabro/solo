"""Where the Temporal test servers' executables live, and having them before a test needs them.

The SDK downloads two executables on first use (the dev server, the time-skipping test server), by default into the
system temp folder. The dev server is downloaded at a fixed version (`DEV_SERVER`), never the SDK's `default`. A temp folder is not stable: another user, another session, and above all an agent's sandbox each
have their own, so every one of them starts empty and downloads again, and a box with no route to the download host
cannot run those tests at all. So they live in one folder per user, shared by every repo and by the engine
(`directory()`), which `servers.local_env` and `servers.time_skipping_env` give the SDK as its download folder: the SDK
finds the versioned file there and downloads only what is missing.

`provision()` is the one download, made ahead, where there is network (a project's worktree setup runs outside the box):
`python -m factory_runtime.testing.binaries provision`. `check()` is what a box probe runs: both executables for this SDK
version are there and can be executed from where the test runs. Standard library only, apart from the SDK it prepares for
and the runtime's one liveness bound (TemporalSettings).
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from importlib import metadata
from pathlib import Path

from factory_runtime.temporal.settings import TemporalSettings


# The Temporal CLI the dev server is downloaded at, for every test that starts one (`servers.local_env`). Chosen, since no
# state can give it: what temporal.download calls `default` for an SDK version moves (under SDK 1.38.0 it went from CLI
# 1.10.2 to 1.11.0, so the tests ran on a newer server than the one in production). The SDK can name a CLI version, never
# the server's; CLI v1.10.2 embeds Temporal Server 1.32.3, the server the engine runs in production
# (engine/infra/docker-compose.yml), and engine/tests/test_pins.py fails when the server it starts differs from that pin.
# Written with its `v`, as the CLI's releases are named; the SDK puts it in the download's URL and file name unchanged.
DEV_SERVER = "v1.10.2"


def directory() -> Path:
    """The folder the SDK downloads into and finds its executables in: per user, not per temp folder."""
    return Path(os.environ.get("XDG_CACHE_HOME") or "~/.cache").expanduser() / "factory-runtime" / "temporal"


def expected() -> list[Path]:
    """The two executables the tests use, named as the SDK names them: the dev server by its fixed CLI version
    (`temporal-<version>`), the test server by the installed SDK's own version."""
    version = metadata.version("temporalio")
    return [directory() / f"temporal-{DEV_SERVER}", directory() / f"temporal-test-server-sdk-python-{version}"]


def check() -> list[str]:
    """What is wrong, in words; [] when both executables are there and run from here. Starting one is what proves the box lets
    it: a file that is present but cannot be executed is the failure a download-time check would never see."""
    problems = []
    for path in expected():
        if not path.is_file():
            problems.append(f"{path} is missing: run `python -m factory_runtime.testing.binaries provision` where there is network")
            continue
        try:
            # any exit status: it started; the liveness bound turns one that never answers into a failure
            subprocess.run([str(path), "--version"], capture_output=True, timeout=TemporalSettings.heartbeat_timeout_seconds)
        except (OSError, subprocess.SubprocessError) as e:
            problems.append(f"{path} cannot be run from here: {e}")
    return problems


def prune() -> list[Path]:
    """Remove every other downloaded server executable (each is 60 to 120 MB, and the SDK never removes one): what stays is
    what the tests use (`expected`). Returns what was removed."""
    from factory_runtime.testing.servers import SERVER_NAME  # the one rule of what the SDK downloads

    keep = {p.name for p in expected()}
    gone = [p for p in directory().glob("temporal-*")
            if p.is_file() and SERVER_NAME.fullmatch(p.name) and p.name not in keep]
    for path in gone:
        path.unlink(missing_ok=True)
    return gone


async def provision() -> list[Path]:
    """Have both executables in `directory()`, downloading only what is missing: start each missing one through the kit's own
    guarded starters (which give the SDK that folder to download into) and stop it. A machine that has them does nothing, not even
    start a server. Other versions are pruned."""
    from factory_runtime.testing import servers

    directory().mkdir(parents=True, exist_ok=True)
    dev, test_server = expected()
    if not dev.is_file():
        await (await servers.local_env()).shutdown()
    if not test_server.is_file():
        await (await servers.time_skipping_env()).shutdown()
    prune()
    return [p for p in expected() if p.is_file()]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["provision"]:
        for path in asyncio.run(provision()):
            print(path)
        problems = check()
    elif args == ["check"]:
        problems = check()
    else:
        print("usage: python -m factory_runtime.testing.binaries provision | check", file=sys.stderr)
        return 2
    for line in problems:
        print(f"factory-runtime: {line}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
