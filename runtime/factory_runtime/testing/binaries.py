"""Where the Temporal test servers' executables live, and having them before a test needs them.

The SDK downloads two executables on first use (the dev server, the time-skipping test server), by default into the
system temp folder. The dev server's version is its caller's: a product whose tests must run on its production's server
names the Temporal CLI that embeds it (`dev_server`, as `servers.local_env` takes `dev_server_download_version`); a
caller that names none gets the SDK's own `default`, which temporal.download moves. The kit has no version of its own:
it reads no product's config. A temp folder is not stable: another user, another session, and above all an agent's
sandbox each have their own, so every one of them starts empty and downloads again, and a box with no route to the
download host cannot run those tests at all. So they live in one folder per user, shared by every repo and by the
engine (`directory()`), which `servers.local_env` and `servers.time_skipping_env` give the SDK as its download folder:
the SDK finds the versioned file there and downloads only what is missing.

`provision(dev_server)` is the one download, made ahead, where there is network (a project's worktree setup runs outside
the box): `python -m factory_runtime.testing.binaries provision [--dev-server VERSION]`. `check(dev_server)` is what a
box probe runs: both executables are there and can be executed from where the test runs. Standard library only, apart
from the SDK it prepares for and the runtime's one liveness bound (TemporalSettings).
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path
from typing import Iterable

from factory_runtime.temporal.settings import TemporalSettings


# The SDK's own word for the dev server it picks when its caller names none (`dev_server_download_version`'s default):
# not a version, and moved by temporal.download. A caller that needs a fixed server names a CLI release instead.
DEFAULT = "default"
# What the SDK names a download by its own version (its `default` dev server, its test server): the only names `prune`
# may remove. A dev server downloaded at a version a caller named (`temporal-v<version>`) is that caller's pin, and the
# folder is shared by every repo on the machine, so no caller ever removes one.
SDK_NAMED = re.compile(r"temporal-(?:test-server-)?sdk-python-(?P<sdk>[0-9][0-9A-Za-z.\-]*?)(?:\.exe)?")


def directory() -> Path:
    """The folder the SDK downloads into and finds its executables in: per user, not per temp folder."""
    return Path(os.environ.get("XDG_CACHE_HOME") or "~/.cache").expanduser() / "factory-runtime" / "temporal"


def expected(dev_server: str = DEFAULT) -> list[Path]:
    """The two executables a caller's tests use, named as the SDK names them: the dev server by the CLI version the
    caller names (`temporal-<version>`), or by the installed SDK's version for the SDK's `default`
    (`temporal-sdk-python-<sdk>`); the test server by the installed SDK's own version."""
    sdk = metadata.version("temporalio")
    dev = f"temporal-sdk-python-{sdk}" if dev_server == DEFAULT else f"temporal-{dev_server}"
    return [directory() / dev, directory() / f"temporal-test-server-sdk-python-{sdk}"]


def _provision_command(dev_server: str) -> str:
    named = "" if dev_server == DEFAULT else f" --dev-server {dev_server}"
    return f"python -m factory_runtime.testing.binaries provision{named}"


def check(dev_server: str = DEFAULT) -> list[str]:
    """What is wrong, in words; [] when both executables are there and run from here. Starting one is what proves the box lets
    it: a file that is present but cannot be executed is the failure a download-time check would never see."""
    problems = []
    for path in expected(dev_server):
        if not path.is_file():
            problems.append(f"{path} is missing: run `{_provision_command(dev_server)}` where there is network")
            continue
        try:
            # any exit status: it started; the liveness bound turns one that never answers into a failure
            subprocess.run([str(path), "--version"], capture_output=True, timeout=TemporalSettings.heartbeat_timeout_seconds)
        except (OSError, subprocess.SubprocessError) as e:
            problems.append(f"{path} cannot be run from here: {e}")
    return problems


def prune(keep: Iterable[Path] = ()) -> list[Path]:
    """Remove the downloads the SDK named by another version of itself than the installed one (each is 60 to 120 MB, and
    the SDK never removes one). What the caller names (`keep`) stays, and so does every dev server downloaded at a named
    version (`temporal-v<version>`): another repo on the machine may have pinned it, and its tests could not start again
    on a box with no route to the download host. Returns what was removed."""
    from factory_runtime.testing.servers import SERVER_NAME  # the one rule of what the SDK downloads

    sdk = metadata.version("temporalio")
    kept = {Path(p).name for p in keep}
    gone = [p for p in directory().glob("temporal-*")
            if p.is_file() and SERVER_NAME.fullmatch(p.name) and p.name not in kept
            and (named := SDK_NAMED.fullmatch(p.name)) and named["sdk"] != sdk]
    for path in gone:
        path.unlink(missing_ok=True)
    return gone


async def provision(dev_server: str = DEFAULT) -> list[Path]:
    """Have both executables in `directory()`, downloading only what is missing: start each missing one through the kit's own
    guarded starters (which give the SDK that folder to download into, and the dev server's version the caller names) and
    stop it. A machine that has them does nothing, not even start a server. Old SDK versions' downloads are pruned."""
    from factory_runtime.testing import servers

    directory().mkdir(parents=True, exist_ok=True)
    want = expected(dev_server)
    dev, test_server = want
    if not dev.is_file():
        await (await servers.local_env(dev_server_download_version=dev_server)).shutdown()
    if not test_server.is_file():
        await (await servers.time_skipping_env()).shutdown()
    prune(keep=want)
    return [p for p in want if p.is_file()]


USAGE = "usage: python -m factory_runtime.testing.binaries provision | check [--dev-server VERSION]"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    dev_server = DEFAULT
    if len(args) == 3 and args[1] == "--dev-server" and args[2]:
        args, dev_server = args[:1], args[2]
    if args == ["provision"]:
        for path in asyncio.run(provision(dev_server)):
            print(path)
        problems = check(dev_server)
    elif args == ["check"]:
        problems = check(dev_server)
    else:
        print(USAGE, file=sys.stderr)
        return 2
    for line in problems:
        print(f"factory-runtime: {line}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
