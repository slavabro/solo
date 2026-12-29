"""An open run that cannot move is shown, named by run and cause, and never holds a deploy (#789, test 36).

What Temporal's visibility holds decides: `TemporalReportedProblems` (set by the server once a workflow task has failed
past its own threshold, five by default) and `TemporalWorkerDeploymentVersion` (the build a pinned run waits for).
Both are read on the dev server `local_env` starts, never assumed: the CLI that embeds production's pinned server,
held to it by test_flow_wait's `test_these_tests_run_on_the_pinned_server_which_lists_a_paused_step_by_its_pause_info`."""

from __future__ import annotations

import asyncio
import os
import tempfile
import types
import unittest
import uuid
from datetime import datetime, timezone
from typing import Any
from unittest import mock

from temporalio import workflow
from temporalio.worker import UnsandboxedWorkflowRunner, Worker

from factory_runtime.temporal import data_converter
from factory_runtime.testing import local_env
from engine import attributes, health, ops
from engine.desk.pages import Live
from engine.factory import atonce, runlog
from engine.settings import NAMESPACE, EngineSettings
from tests.test_flow_engine import EngineCase

REPORTED = "ExecutionStatus = 'Running' AND TemporalReportedProblems IS NOT NULL"


@workflow.defn(name="FailsEveryTask")
class FailsEveryTask:
    """A workflow whose every task fails, as one whose code no longer replays its history does."""

    @workflow.run
    async def run(self) -> None:
        raise RuntimeError("its history no longer replays on this code")


class FailingTask(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.env = await local_env(search_attributes=attributes.KEYS, namespace=NAMESPACE,
                                   data_converter=data_converter())
        self.addAsyncCleanup(self.env.shutdown)
        self.client = self.env.client
        base = self.enterContext(tempfile.TemporaryDirectory())  # the test's own run log, as EngineCase's
        self.enterContext(mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": f"{base}/runs.db",
                                                       "FACTORY_ENGINE_STATE": f"{base}/state"}))
        self.settings = EngineSettings(at_once=atonce.AtOnce(temporal=1))  # one call to Temporal at a time

    async def reported(self, ids: set[str]) -> None:
        """Until the server reports a problem on each of `ids` (its own threshold of failed tasks: none of ours)."""
        for _ in range(600):
            if ids <= {w.id async for w in self.client.list_workflows(REPORTED)}:
                return
            await asyncio.sleep(0.1)
        self.fail(f"the server never reported {sorted(ids)}")

    async def test_a_failing_task_names_its_run_and_cause_and_the_read_keeps_to_the_concurrency_setting(self):
        queue = f"stuck-{uuid.uuid4().hex[:6]}"
        async with Worker(self.client, task_queue=queue, workflows=[FailsEveryTask],
                          workflow_runner=UnsandboxedWorkflowRunner()):
            ids = [f"stuck/{n}-{uuid.uuid4().hex[:6]}" for n in range(self.settings.at_once.temporal + 1)]
            for wid in ids:
                await self.client.start_workflow("FailsEveryTask", id=wid, task_queue=queue)
            run = runlog.start("local/demo", "", "demo", target="task", subject="T-1", workflow=ids[0])
            await self.reported(set(ids))
            service = self.client.workflow_service
            reads, flying, most = service.get_workflow_execution_history_reverse, [0], [0]

            async def counted(*args: Any, **kwargs: Any) -> Any:  # the client boundary: how many are in flight
                flying[0] += 1
                most[0] = max(most[0], flying[0])
                try:
                    return await reads(*args, **kwargs)
                finally:
                    flying[0] -= 1

            with mock.patch.object(service, "get_workflow_execution_history_reverse", counted):
                stuck = await ops.stuck_runs(self.client, self.settings)
        mine = {s.workflow: s for s in stuck if s.workflow in ids}
        self.assertEqual(sorted(mine), sorted(ids))  # every one, though only one is read at a time
        self.assertLessEqual(most[0], self.settings.at_once.temporal)
        named = mine[ids[0]]
        self.assertEqual((named.run, named.flow), (run.id, "demo"))
        self.assertIn("its workflow task fails:", named.why)
        self.assertIn("its history no longer replays on this code", named.why)
        self.assertEqual((mine[ids[1]].run, mine[ids[1]].flow), ("", ""))  # no run recorded: named by its workflow
        # on the health read: runs degraded, the engine still running (a stuck run never holds a deploy)
        vitals = health.vitals(live(stuck=[mine[ids[1]], named]))
        self.assertEqual((vitals.key, vitals.parts["runs"]), ("running", "degraded"))
        self.assertTrue(vitals.runs_why.startswith(f"2 runs cannot move: workflow {ids[1]} (no run recorded): "))
        self.assertTrue(vitals.runs_why.endswith("; see the engine page"))
        doc = health.document(vitals)
        self.assertEqual(doc["runs"], {"state": "degraded", "says": vitals.runs_why})
        self.assertNotIn("runs", doc["services"])  # the deploy's probe counts every service: a stuck run is not one


class PinnedWithNoWorker(EngineCase):
    async def test_a_run_pinned_to_a_build_no_worker_polls_is_named_with_the_way_out(self):
        async with self.worker:
            await self.current()
            wid = await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task", "T-1")
            first = await self.result(wid)
            self.assertEqual(first["state"], "waiting")
            with mock.patch.object(ops, "pollers", mock.AsyncMock(return_value={})):  # its build's worker is gone
                stuck = await ops.stuck_runs(self.client, self.settings)
        [pinned] = [s for s in stuck if s.workflow == wid]
        self.assertEqual((pinned.run, pinned.flow), (first["run_id"], "demo"))
        self.assertIn(f"pinned to build {self.build}, which no worker polls", pinned.why)
        self.assertIn("factory engine reconcile", pinned.why)


def live(**kw: Any) -> Live:
    """A live read whose build is current and polled: what the `runs` part adds to it is all that is left to say."""
    snap: Any = types.SimpleNamespace(current_build="b1", settings=None,
                                      builds=[types.SimpleNamespace(build_id="b1",
                                                                    server=types.SimpleNamespace(current=True))])
    return Live(snap=snap, pollers=kw.pop("pollers", {"b1": datetime.now(timezone.utc)}), **kw)


class RunsPart(unittest.TestCase):
    def test_healthy_with_none_stuck(self):
        v = health.vitals(live())
        self.assertEqual((v.key, v.parts["runs"], v.runs_why), ("running", "healthy", ""))

    def test_one_stuck_run_is_named_alone(self):
        v = health.vitals(live(stuck=[ops.Stuck("flow/w", "r-1", "demo", "its workflow task fails: boom")]))
        self.assertEqual((v.key, v.parts["runs"]), ("running", "degraded"))
        self.assertEqual(v.runs_why, "1 run cannot move: r-1 (demo): its workflow task fails: boom")

    def test_a_read_that_failed_is_unknown_never_none(self):
        v = health.vitals(live(stuck_error="visibility did not answer"))
        self.assertEqual((v.key, v.parts["runs"]), ("running", "unknown"))
        self.assertIn("visibility did not answer", v.runs_why)

    def test_an_earlier_part_that_cannot_be_read_leaves_runs_unknown_never_absent(self):
        for given in (live(pollers=None, pollers_error="no answer"), Live(snap=None, error="no state"),
                      Live(snap=None, reachable=False, error="refused"), Live(snap=None, reading=True)):
            with self.subTest(given=given):
                self.assertEqual(health.vitals(given).parts["runs"], "unknown")


if __name__ == "__main__":
    unittest.main()
