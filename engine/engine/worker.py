"""The engine's one worker: task queue `factory`, Worker Versioning with Pinned workflows (docs/designs/engine.md,
section 6). Its Build ID is a hash of the code that can change workflow behaviour (engine/, runtime/, the lockfile),
so a docs-only merge deploys nothing (the hash: sfactory/engine.py build_id)."""

from __future__ import annotations

import asyncio
import logging
import signal
from datetime import timedelta
from pathlib import Path
from collections.abc import Sequence
from typing import Any, Callable

from temporalio import activity
from temporalio.client import Client
from temporalio.common import VersioningBehavior, WorkerDeploymentVersion
from temporalio.exceptions import ApplicationError
from temporalio.worker import (ActivityInboundInterceptor, ExecuteActivityInput, Interceptor, Worker,
                               WorkerDeploymentConfig)

from factory_runtime.temporal import build_workflow_runner, get_client
from engine import settings as settings_mod
from engine.activities import all_activities
from engine import live, sleeps
from factory_runtime.temporal.liveness import Liveness
from engine.awake import Awake, still_open
from engine.factory import cliparse, install
from engine.factory import servicelog as factory_servicelog
from engine.settings import DEPLOYMENT, TASK_QUEUE, EngineSettings
from engine.workflows import WORKFLOWS
from engine.workflows.flow import STEP_ACTIVITIES

REPO = Path(__file__).resolve().parents[2]
PASSTHROUGH = ("engine.models",)


def build_id(root: Path = REPO) -> str:
    """The Build ID of the code at `root` (one owner: sfactory/engine.py, which install and upgrade also use)."""
    result: str = install.build_id(root)
    return result


class StepErrors(Interceptor):
    """Every exception of a step activity but `Paused` ends the step once, with its own type and message: the only retry
    of a step is the one a pause makes (workflows/flow.py PAUSABLE), so a bug is never retried into a false `Lost`."""

    def intercept_activity(self, next: ActivityInboundInterceptor) -> ActivityInboundInterceptor:
        return _StepErrorsInbound(next)


class _StepErrorsInbound(ActivityInboundInterceptor):
    async def execute_activity(self, input: ExecuteActivityInput) -> Any:
        try:
            return await super().execute_activity(input)
        except ApplicationError as e:
            if e.type == "Paused" or e.non_retryable or activity.info().activity_type not in STEP_ACTIVITIES:
                raise
            raise ApplicationError(e.message, *e.details, type=e.type, non_retryable=True) from e
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — any other failure ends the step with its cause
            if activity.info().activity_type not in STEP_ACTIVITIES:
                raise
            raise ApplicationError(str(e), type=type(e).__name__, non_retryable=True) from e


def make_worker(
    client: Client,
    settings: EngineSettings,
    *,
    versioned: bool = True,
    build: str | None = None,
    activities: list[Callable[..., Any]] | None = None,
    interceptors: Sequence[Interceptor] = (),
) -> Worker:
    """The engine's worker; `activities` replaces the real ones (tests register stand-ins under the same names);
    `interceptors` come after the engine's own (a test's ear on its activities: tests/worker_fixture.py)."""
    deployment = None
    if versioned:
        deployment = WorkerDeploymentConfig(
            version=WorkerDeploymentVersion(deployment_name=DEPLOYMENT, build_id=build or build_id()),
            use_worker_versioning=True,
            default_versioning_behavior=VersioningBehavior.PINNED,
        )
    return Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=WORKFLOWS,
        activities=activities if activities is not None else all_activities(client, settings),
        workflow_runner=build_workflow_runner(PASSTHROUGH),
        max_concurrent_activities=settings.at_once.activities,  # the machine's [at_once] (sfactory/atonce.py)
        max_concurrent_workflow_tasks=settings.at_once.workflow_tasks,
        max_concurrent_local_activities=settings.at_once.local_activities,
        deployment_config=deployment,
        # every activity: the one liveness bound and no time of its own, beaten for while it runs (factory_runtime/temporal/liveness.py)
        interceptors=[Liveness.of(settings),
                      StepErrors(),  # a step activity's failure ends the step once; only a pause retries it
                      # the machine is held while a run has work in flight (engine/awake.py)
                      Awake(still_open(client), sleeps.Record(settings.state, settings.retention_days), at_once=settings.at_once.temporal),
                      # every activity's end tells a Desk on this machine that the factory's record may have changed
                      live.Announcing(),
                      *interceptors],
        # On stop: stop_grace for activities to finish, then they are cancelled and each stops what it started (up to
        # stop_grace again); the service manager allows both (sfactory/engine.py stop_allowance).
        graceful_shutdown_timeout=timedelta(seconds=settings.stop_grace),
    )


async def main() -> None:
    parser = cliparse.Parser(prog="engine.worker", description=__doc__.splitlines()[0])
    parser.add_argument("--build-id", help="override the computed Build ID")
    args = parser.parse_args()
    # Run by hand, its terminal: a person reads it there, as text, at the level a service writes (servicelog.WRITTEN,
    # its one owner). As a service engine.logsetup has set the root handler first, so this does nothing.
    logging.basicConfig(level=factory_servicelog.WRITTEN, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = settings_mod.load()
    client = await get_client(settings.temporal)
    from engine import ops  # the operator's module: the worker's own code never needs it

    for line in await ops.ensure_namespace(client, settings):  # before any start sets the engine's search attributes
        logging.info(f"factory engine worker: {line}")
    build = args.build_id or build_id()
    logging.info(f"factory engine worker: deployment {DEPLOYMENT}, build {build}, queue {TASK_QUEUE}")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):  # launchd / systemd stop: shut down gracefully, never orphan agents
        loop.add_signal_handler(sig, stop.set)
    async with make_worker(client, settings, build=build):
        await stop.wait()
    logging.info("factory engine worker: stopped")


if __name__ == "__main__":
    asyncio.run(main())
