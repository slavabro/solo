"""The dev server the engine's tests start: the Temporal CLI the engine pins beside its production server's tag
(`x-dev-server` in engine/infra/docker-compose.yml), given to the kit as an argument, since the kit has no version of
its own. Every engine test that starts a dev server starts it through `local_env` here (tests/test_test_servers_kit.py
`test_the_engine_starts_its_dev_server_only_at_its_pin` fails on any other engine module that takes the kit's);
test_flow_wait's Pauses.test_these_tests_run_on_the_pinned_server_which_lists_a_paused_step_by_its_pause_info holds the
pin to the server tag, and test_pins holds its shape.

`python -m tests.devserver provision|check` (from engine/) is the kit's provision and probe at that pin."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

from temporalio.testing import WorkflowEnvironment

from factory_runtime import testing
from factory_runtime.testing import binaries

COMPOSE = Path(__file__).resolve().parents[1] / "infra" / "docker-compose.yml"


def pinned() -> str:
    """The CLI version the compose file pins for the tests; a compose file without exactly one is a failure, never a
    guess."""
    found = re.findall(r"^x-dev-server:\s*(\S+)\s*$", COMPOSE.read_text(), flags=re.MULTILINE)
    if len(found) != 1:
        raise RuntimeError(f"{COMPOSE} must pin the tests' dev server once (`x-dev-server: v<cli version>`), found {found}")
    return found[0]


async def local_env(**kwargs: Any) -> WorkflowEnvironment:
    """The kit's `local_env` at the engine's pin."""
    return await testing.local_env(dev_server_download_version=pinned(), **kwargs)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args not in (["provision"], ["check"]):
        print("usage: python -m tests.devserver provision | check", file=sys.stderr)
        return 2
    return binaries.main([*args, "--dev-server", pinned()])


if __name__ == "__main__":
    raise SystemExit(main())
