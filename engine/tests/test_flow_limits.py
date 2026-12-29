"""The limits of an open wait: a run on an old build is answered there, and an answer for a run whose worker is down is
refused with the reason, sending nothing (781's tests 15 and 16, as #789 builds them).

Real workflows on a local Temporal server, the engine's real worker (two builds where a test needs them) and its flow
activities; each wait is on an event, never on a duration."""

from __future__ import annotations

import unittest
import uuid
from unittest import mock

from temporalio.api.enums.v1 import EventType

from engine import ops
from engine.factory import runlog
from engine.worker import make_worker
from tests.test_flow_engine import EngineCase


class OldBuild(EngineCase):
    async def test_a_run_on_an_old_build_is_answered_there_while_a_newer_build_is_current(self):
        async with self.worker:
            await self.current()
            wid = await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task", "T-1")
            first = await self.result(wid)
            old, self.build = self.build, f"test-{uuid.uuid4().hex[:8]}"
            async with make_worker(self.client, self.settings, build=self.build, interceptors=[self.ends]):
                await self.current()  # the new build is current; no move was sent to the waiting run
                described = await self.client.get_workflow_handle(wid).describe()
                build = described.raw_description.workflow_execution_info.versioning_info.deployment_version.build_id
                self.assertEqual(build, old)  # it waits pinned to the build it began on
                # the old build is kept while a run is pinned to it (installed here: its worker still runs)
                forgotten = await ops.forget_versions(self.client, {old, self.build})
                self.assertNotIn(old, forgotten.deleted)
                await ops.answer_flow(self.client, self.settings, first["run_id"], "approve", "approved", ticked=True)
                done = await self.result(wid)
        self.assertEqual((done["state"], done["run_id"]), ("ok", first["run_id"]))  # taken by the old build's worker


class WorkerDown(EngineCase):
    async def test_an_answer_for_a_run_whose_worker_is_down_is_refused_with_the_reason_and_sends_nothing(self):
        async with self.worker:
            await self.current()
            wid = await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task", "T-1")
            first = await self.result(wid)
            before = runlog.get(first["run_id"]).steps
            with mock.patch.object(ops, "pollers", mock.AsyncMock(return_value={})):  # no worker of its build polls
                with self.assertRaisesRegex(ops.OpError, f"the engine's worker for build {self.build} is not running"):
                    await ops.answer_flow(self.client, self.settings, first["run_id"], "approve", "approved",
                                          ticked=True)
            self.assertEqual(runlog.get(first["run_id"]).steps, before)  # nothing recorded
            history = await self.client.get_workflow_handle(wid).fetch_history()
            self.assertFalse([e for e in history.events  # and nothing sent: no Update reached the run
                              if e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_UPDATE_ACCEPTED
                              and e.workflow_execution_update_accepted_event_attributes.accepted_request.input.name
                              == "answer"])
            await ops.answer_flow(self.client, self.settings, first["run_id"], "approve", "approved", ticked=True)
            self.assertEqual((await self.result(wid))["state"], "ok")  # with its worker there, the same answer goes


if __name__ == "__main__":
    unittest.main()
