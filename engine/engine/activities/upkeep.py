"""Upkeep of the machine the engine runs on: leftover Temporal test servers (factory_runtime/testing/servers.py), and
the lock files of step attempts a crash left (a lock goes as its holder ends, flow.held_folder; locks.sweep removes
only one no one holds), retired builds' worker logs past the run-log retention (install.prune_retired_logs), and the
staged image folders of starts that never happened (`sweep_uploads`, which asks Temporal, so it runs in the pass's
`send_missed`, the activity that holds the engine's client).

A test run killed midway can't stop the test server it started, and on a machine where no test runs for a while
nothing else would: the engine sweeps once per liveness bound (`heartbeat_timeout_seconds`). Only servers whose test run is gone are stopped; what was
stopped, or could not be, goes to the action log, where `factory engine status` and the Desk read it."""

from __future__ import annotations

import asyncio
import time

from temporalio import activity
from temporalio.client import Client

from factory_runtime.testing import servers
from engine import attachments, settings as settings_mod
from engine.factory import flow as factory_flow
from engine.factory import install
from engine.factory import locks
from engine.models import SweepResult

ACTION = "test-servers"


@activity.defn(name="sweep_test_servers")
async def sweep_test_servers() -> SweepResult:
    def run() -> SweepResult:
        from engine import ops  # ops imports the activities package: imported here, not at module load

        now = time.time()  # the pass's one time: what is past the retention is judged by it
        if went := locks.sweep(factory_flow.held_folder()):
            activity.logger.info(f"locks: removed {len(went)} left by step attempts that ended")
        if gone := install.prune_retired_logs(settings_mod.load().retention_days, now):
            activity.logger.info(f"logs: removed {len(gone)} retired worker logs past the retention")
        stopped, failed = servers.sweep()
        result = SweepResult(stopped=[str(s) for s in stopped], failed=failed)
        if stopped or failed:
            settings = settings_mod.load()
            total = ops.test_server_sweeps(settings).stopped + len(stopped)  # read back to the last sweep's record
            ops.log_action(settings, "engine", ACTION, "this machine", None,
                           {**result.model_dump(), ops.SWEEP_TOTAL: total})
            for line in (*result.stopped, *result.failed):
                activity.logger.info(f"test servers: {line}")
        return result

    return await asyncio.to_thread(run)


async def sweep_uploads(client: Client) -> int:
    """Remove the staged image folders of starts that never happened (a crash between `act`'s staging and the start).
    Each folder holds a `workflow` marker `stage` wrote first: the workflow id its start uses. A folder is left while
    its lock is held (`act` is between staging and starting) or while that workflow is open (a probe: `describe`), and
    removed otherwise: the workflow never started, or has closed having promoted or never to. Returns how many."""
    gone = 0
    for upload in await asyncio.to_thread(lambda: list(attachments.staged())):
        try:
            with locks.held(attachments.lock_of(upload), blocking=False, gone=True):  # `act` holds it while starting
                if not await attachments.start_is_open(client, upload):
                    await asyncio.to_thread(attachments.discard, upload)
                    gone += 1
        except BlockingIOError:
            continue  # held: `act` is starting it
    if gone:
        activity.logger.info(f"uploads: removed {gone} staged for starts that never happened")
    return gone
