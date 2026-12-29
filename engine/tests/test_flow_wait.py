"""A run waits open in Temporal, its answer is one Update, and a person pauses its running step (#789).

Real workflows on a local Temporal server (`local_env`: the dev server at the CLI that embeds production's pinned
server, held to it by `Pauses.test_these_tests_run_on_the_pinned_server_which_lists_a_paused_step_by_its_pause_info`),
the real worker and flow activities, and a stand-in agent: what each test waits for is an event (an activity's end or beat, `worker_fixture`'s
`Ends`; a workflow's close), never a duration."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import threading
import unittest
from unittest import mock
from datetime import timedelta
from pathlib import Path
from typing import Any, get_args

from google.protobuf import json_format
from temporalio.api.common.v1 import Payloads
from temporalio.client import WorkflowHistory
from temporalio.worker import (ActivityInboundInterceptor, ActivityOutboundInterceptor, Interceptor,
                               Replayer)

from factory_runtime.temporal import build_workflow_runner, data_converter
from factory_runtime.temporal.liveness import Liveness
from engine.activities import flows as flow_acts
from engine.models import FlowInput, FlowRef
from engine.settings import EngineSettings
from engine.worker import PASSTHROUGH, make_worker
from engine.workflows.flow import FlowWorkflow

from temporalio.api.enums.v1 import EventType, PendingActivityState
from temporalio.client import WorkflowExecutionStatus, WorkflowUpdateRPCTimeoutOrCancelledError
from temporalio.service import RPCError, RPCStatusCode

from engine import attributes, ops
from engine.factory import flow as factory_flow
from engine.factory import install, runlog
from tests import worker_fixture
from tests.repo_fixture import git
from tests.test_flow_engine import AGENT, HEARS, EngineCase, light, make_flow_repo

# a step whose session holds until the test releases it (a file beside the repo): a pause lands while it works; the
# session that goes on after the unpause finds it released
HOLD = ("case \"$*\" in *hold-on*) printf '%s\\036' \"$*\" >> \"$REPO/../agent-calls.log\"; "
        "while ! test -e \"$REPO/../release\"; do sleep 0.05; done; echo '{\"status\": \"done\"}'; exit 0 ;; esac; ")
HELD = {"name": "Held", "triggers": [{"manual": True}], "steps": [{"id": "work", "block": "repo:hold"}]}


class Waits(EngineCase):
    async def test_a_run_waiting_for_a_person_is_a_running_workflow_that_shows_what_it_waits_for(self):
        async with self.worker:
            await self.current()
            wid = await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task", "T-1")
            first = await self.result(wid)
            self.assertEqual((first["state"], first["step"], first["kind"]), ("waiting", "approve", "person"))
            watched = await ops.watch_run(self.client, self.settings, first["run_id"])  # the workflow's own word
            self.assertEqual((watched["state"], watched["kind"], watched["command"]),
                             ("waits", "person", f"factory engine flow answer {first['run_id']} approve OUTCOME"))
            described = await self.client.get_workflow_handle(wid).describe()
            self.assertEqual(described.status, WorkflowExecutionStatus.RUNNING)  # open while it waits
            self.assertEqual(described.typed_search_attributes.get(attributes.WAIT), "person")
            await ops.answer_flow(self.client, self.settings, first["run_id"], "approve", "approved", ticked=True)
            done = await self.result(wid)  # the same workflow goes on: the answer started none
            self.assertEqual((done["state"], done["run_id"]), ("ok", first["run_id"]))
            ended = await self.client.get_workflow_handle(wid).describe()
            self.assertIsNone(ended.typed_search_attributes.get(attributes.WAIT))  # set only while it waits

    async def test_a_double_click_and_a_retry_after_a_timeout_are_one_update_because_its_id_is_the_waits_own(self):
        """Two sends of one answer (a double click; a client that timed out and sends again) carry the same Update id,
        drawn from the wait (run, step, attempt): the server takes one, both callers get its result, the run log has
        one answer and no workflow execution is added."""
        async with self.worker:
            await self.current()
            wid = await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task", "T-1")
            first = await self.result(wid)
            run_id = first["run_id"]
            attempt = runlog.get(run_id).open_step.attempt
            sent = await asyncio.gather(*(ops.answer_flow(self.client, self.settings, run_id, "approve", "approved",
                                                          ticked=True) for _ in range(2)))
            self.assertEqual(sent, [wid, wid])
            await self.result(wid)
            answers = [s for s in runlog.get(run_id).steps if s.step == "approve"]
            self.assertEqual([s.result for s in answers], ["approved"])  # one record
            history = await self.client.get_workflow_handle(wid).fetch_history()
            accepted = [e.workflow_execution_update_accepted_event_attributes.accepted_request for e in history.events
                        if e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_UPDATE_ACCEPTED]
            accepted = [a.meta.update_id for a in accepted if a.input.name == "answer"]
            self.assertEqual(accepted, [ops.answer_update_id(run_id, "approve", attempt)])
            executions = [w async for w in self.client.list_workflows(f"WorkflowId = '{wid}'")]
            self.assertEqual(len(executions), 1)  # the answers added no execution

    async def test_an_answer_to_a_step_the_run_is_not_at_is_refused_and_changes_nothing(self):
        async with self.worker:
            await self.current()
            first = await self.result(await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task",
                                                         "T-1"))
            before = runlog.get(first["run_id"]).steps
            with self.assertRaisesRegex(ops.OpError, "not waiting for build|waits at approve|is not waiting"):
                await ops.answer_flow(self.client, self.settings, first["run_id"], "build", "approved")
            self.assertEqual(runlog.get(first["run_id"]).steps, before)

    async def test_two_different_answers_at_once_are_one_update_the_first_wins_and_the_other_is_told_who(self):
        """781's test 3: two answers to one wait with different outcomes carry the wait's one Update id; the server
        takes the first, and the face of the other says who answered and how, recording nothing of its own."""
        async with self.worker:
            await self.current()
            wid = await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task", "T-1")
            run_id = (await self.result(wid))["run_id"]
            sent = await asyncio.gather(
                ops.answer_flow(self.client, self.settings, run_id, "approve", "approved", who="desk", ticked=True),
                ops.answer_flow(self.client, self.settings, run_id, "approve", "rejected", who="cli",
                                note="not this one"), return_exceptions=True)
            won = [s for s in sent if s == wid]
            told = [s for s in sent if isinstance(s, ops.OpError)]
            self.assertEqual((len(won), len(told)), (1, 1), sent)
            first = runlog.get(run_id).steps
            (answer,) = [s for s in first if s.step == "approve"]
            self.assertRegex(str(told[0]), f"^already answered by (desk|cli): {answer.result}$")
            self.assertIn(answer.result, ("approved", "rejected"))

    async def test_a_run_waiting_with_no_workflow_is_refused_with_reconcile_and_the_answer_starts_none(self):
        """781's test 5: the answer never opens a workflow; it says `reconcile` does, and nothing is recorded."""
        run = runlog.start("local/demo", str(self.repo), "demo", target="task", subject="T-1", who="cli",
                           workflow="flow/local/demo/demo/lost")
        runlog.begin(run.id, "plan")
        runlog.end(run.id, "ok")
        runlog.begin(run.id, "approve")
        async with self.worker:
            await self.current()
            with self.assertRaisesRegex(ops.OpError, "waits but its workflow is not open: `factory engine reconcile`"):
                await ops.answer_flow(self.client, self.settings, run.id, "approve", "approved", ticked=True)
            self.assertEqual([w async for w in self.client.list_workflows("WorkflowType = 'FlowWorkflow'")], [])
            self.assertIsNone(runlog.get(run.id).steps[-1].result)  # the wait stands, unanswered


GATE = {"name": "Gate", "coalesce": True, "triggers": [{"manual": True}],
        "steps": [{"id": "approve", "block": "factory:approve"}]}


class GoingBack(EngineCase):
    """This change reverted: `release-waits`, run on this build before an older one is made current, asks each workflow
    that waits for an answer to let its wait go itself (the `release` Update, its own state deciding), leaves the run
    log as it was, so the older build answers it its own way, and nothing is left pinned to this build; this build's
    reconcile never opens a released wait again."""

    async def waiting(self, task: str = "T-1") -> tuple[str, str]:
        """Start the demo flow and return (workflow id, run id) once its run waits for a person, listed as waiting."""
        first = await self.result(await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task", task))
        run_id = first["run_id"]
        wid = ops.run_workflow(self.settings, runlog.get(run_id))
        await self.until(lambda: self.listed(run_id), "the open wait to be listed")
        return wid, run_id

    async def listing(self, *wids: str) -> list[Any]:
        """The waits' listing as it is now, in the order of `wids`: what a later release is fed as a stale listing."""
        found = {wf.id: wf async for wf in self.client.list_workflows(WAITS) if wf.id in wids}
        self.assertEqual(set(found), set(wids))
        return [found[w] for w in wids]

    @staticmethod
    def as_listed(listing: list[Any]) -> Any:  # noqa: ANN401
        async def listed(query: str) -> Any:  # noqa: ANN401
            for wf in listing:
                yield wf
        return listed

    @contextlib.contextmanager
    def update_of(self, wid: str, sent: Any) -> Any:  # noqa: ANN401
        """`release`'s Update to workflow `wid` goes to `sent` (an async function given the Update's keywords)."""
        real = self.client.get_workflow_handle

        def handle(workflow_id: str, *a: Any, **kw: Any) -> Any:  # noqa: ANN401
            got = real(workflow_id, *a, **kw)
            if workflow_id == wid:
                got.execute_update = lambda name, *ua, **ukw: sent(name, **ukw)  # type: ignore[method-assign]
            return got
        with mock.patch.object(self.client, "get_workflow_handle", handle):
            yield

    async def listed(self, run_id: str) -> bool:
        return any(run_id in line for line in await ops.release_waits(self.client, self.settings, preview=True))

    def logged(self) -> Any:  # noqa: ANN401
        """`log_action` watched: what each release logged."""
        watch = mock.patch.object(ops, "log_action", wraps=ops.log_action)
        self.addCleanup(watch.stop)
        return watch.start()

    async def test_release_lets_each_open_wait_go_and_leaves_the_run_log_as_it_was(self):
        async with self.worker:
            await self.current()
            wid, run_id = await self.waiting()
            before = runlog.get(run_id)
            self.assertEqual(await ops.release_waits(self.client, self.settings, preview=True),
                             [f"would release {wid}: run {run_id} keeps its wait in the run log"])
            handle = self.client.get_workflow_handle(wid)
            self.assertEqual((await handle.describe()).status, WorkflowExecutionStatus.RUNNING)  # a preview ends nothing
            logged = self.logged()
            stale = await self.listing(wid)
            said = await ops.release_waits(self.client, self.settings, who="cli")
            self.assertEqual(said, [f"released {wid}: run {run_id} keeps its wait in the run log"])
            self.assertEqual((await handle.result())["state"], "released")  # it ended itself, its handlers drained
            self.assertEqual((await handle.describe()).status, WorkflowExecutionStatus.COMPLETED)
            after = runlog.get(run_id)
            self.assertEqual((after.ended, after.steps), (before.ended, before.steps))  # the run log, as it was
            self.assertEqual(factory_flow.wait_of(after).kind, "person")  # still the older build's to answer
            self.assertEqual([c.args[2:4] for c in logged.call_args_list], [("release-waits", "workflows")])

            # at once again, fed the listing taken before the release: the workflow's own state says it ended, so
            # nothing is released, nothing raised, nothing logged
            with mock.patch.object(self.client, "list_workflows", self.as_listed(stale)):
                again = await ops.release_waits(self.client, self.settings)
            self.assertEqual(again, [f"left {wid}: it has ended already, so nothing waits in it"])
            self.assertEqual(len(logged.call_args_list), 1)

            # this build's reconcile opens none again, and an answer here says where it goes
            self.assertEqual(await ops.runs_without_workflow(self.client, self.settings), [])
            self.assertEqual(await ops.keep_waits(self.client, self.settings), [])
            await ops.reconcile(self.client, self.settings)
            running = [w async for w in self.client.list_workflows(f"WorkflowId = '{wid}' AND ExecutionStatus = 'Running'")]
            self.assertEqual(running, [])
            self.assertEqual((await handle.describe()).status, WorkflowExecutionStatus.COMPLETED)
            with self.assertRaisesRegex(ops.OpError, f"run {run_id} was released for an older build: answer it there "
                                        "once that build is current, or take the release back .*take-back-release"):
                await ops.answer_flow(self.client, self.settings, run_id, "approve", "approved", ticked=True)
            self.assertIsNone(runlog.get(run_id).steps[-1].result)

            async def gone() -> bool:
                return not await self.listed(run_id)
            await self.until(gone, "the ended workflow to leave the listing")
            self.assertEqual(await ops.release_waits(self.client, self.settings),
                             ["no run waits for an answer in a workflow: nothing to release"])

    async def test_a_release_holds_until_a_build_is_made_current_after_it_which_takes_the_wait_over(self):
        """`released_since`'s two outcomes: a release made after the current build was made current holds (this build
        opens nothing for it); a build made current after the release (a newer one, going forward again) takes the
        wait over, its reconcile opening a workflow for it. Before any build was made current, every release holds."""
        later = f"{self.build}-next"  # a newer build, with a worker of its own
        nxt = make_worker(self.client, self.settings, build=later, interceptors=[self.ends])
        async with self.worker, nxt:
            await self.current()
            wid, run_id = await self.waiting()
            await ops.release_waits(self.client, self.settings)
            self.assertTrue(await ops.released_since(self.client, [wid], await ops.current_since(self.client)))
            self.assertTrue(await ops.released_since(self.client, [wid], None))  # no build ever made current
            self.assertEqual(await ops.runs_without_workflow(self.client, self.settings), [])  # it holds here

            await worker_fixture.current(self, self.client, self.settings, later)  # going forward, after the release
            self.assertFalse(await ops.released_since(self.client, [wid], await ops.current_since(self.client)))
            own = f"{wid.rsplit('/', 1)[0]}/{run_id}"  # the workflow a run taken over gets: its prefix and its id
            self.assertEqual([(r.id, w) for r, w in await ops.runs_without_workflow(self.client, self.settings)],
                             [(run_id, own)])
            self.assertEqual(await ops.keep_waits(self.client, self.settings),
                             ["opened a workflow for 1 run that had none"])
            described = await self.client.get_workflow_handle(own).describe()
            self.assertEqual(described.status, WorkflowExecutionStatus.RUNNING)
            self.assertEqual(described.raw_description.workflow_execution_info.versioning_info
                             .deployment_version.build_id, later)  # the newer build holds it now

    async def test_a_release_is_taken_back_on_the_same_build_which_answers_the_wait_again(self):
        """Going back was dropped, or the older build's deploy failed: `take-back-release` (its preview first) opens a
        workflow on this build again for each released run, so this build answers it; a second take-back finds none."""
        async with self.worker:
            await self.current()
            wid, run_id = await self.waiting()
            await ops.release_waits(self.client, self.settings)
            logged = self.logged()
            own = f"{wid.rsplit('/', 1)[0]}/{run_id}"  # the workflow a run taken over gets: its prefix and its id
            preview = await ops.take_back_release(self.client, self.settings, preview=True)
            self.assertRegex(preview[0], f"^would open {own} for run {run_id} \\(demo at approve, waiting [^)]+\\)$")
            self.assertEqual(preview[1:], ["1 run, none started yet"])
            self.assertEqual((await self.client.get_workflow_handle(wid).describe()).status,
                             WorkflowExecutionStatus.COMPLETED)  # a preview opens nothing
            self.assertEqual(await ops.take_back_release(self.client, self.settings, who="cli"),
                             ["opened a workflow for 1 run that had none"])
            self.assertEqual([c.args[2:4] for c in logged.call_args_list], [("take-back-release", "workflows")])
            self.assertEqual((await self.client.get_workflow_handle(own).describe()).status,
                             WorkflowExecutionStatus.RUNNING)
            self.assertEqual(await ops.take_back_release(self.client, self.settings),
                             ["no released wait: nothing to take back"])
            self.assertEqual(await ops.answer_flow(self.client, self.settings, run_id, "approve", "approved",
                                                   ticked=True), own)
            self.assertEqual((await self.result(own))["state"], "ok")  # answered here, on this build

    async def test_each_failure_is_said_the_rest_go_on_and_what_was_released_is_logged_even_when_one_raises(self):
        async with self.worker:
            await self.current()
            first, first_run = await self.waiting("T-1")
            second, _ = await self.waiting("T-2")
            listing = await self.listing(first, second)  # the first is asked first
            logged = self.logged()

            async def refused(name: str, **kw: Any) -> Any:  # noqa: ANN401
                raise RPCError("the history service is busy", RPCStatusCode.RESOURCE_EXHAUSTED, b"")
            with mock.patch.object(self.client, "list_workflows", self.as_listed(listing)), \
                    self.update_of(second, refused):
                said = await ops.release_waits(self.client, self.settings)
            self.assertEqual(said, [f"released {first}: run {first_run} keeps its wait in the run log",
                                    f"could not release {second}: the history service is busy"])
            self.assertEqual([c.args[2:5] for c in logged.call_args_list], [("release-waits", "workflows", None)])
            self.assertEqual(logged.call_args.args[5], [first])
            self.assertEqual((await self.client.get_workflow_handle(second).describe()).status,
                             WorkflowExecutionStatus.RUNNING)  # left waiting

            third, _ = await self.waiting("T-3")
            listing = await self.listing(second, third)
            logged.reset_mock()

            async def broken(name: str, **kw: Any) -> Any:  # noqa: ANN401
                raise RuntimeError("the client broke")
            with mock.patch.object(self.client, "list_workflows", self.as_listed(listing)), \
                    self.update_of(third, broken), self.assertRaisesRegex(RuntimeError, "the client broke"):
                await ops.release_waits(self.client, self.settings)
            self.assertEqual(logged.call_args.args[2:6], ("release-waits", "workflows", None, [second]))  # kept

    async def test_a_workflow_whose_build_no_worker_polls_is_said_and_left_and_an_unanswered_update_is_bounded(self):
        """The `release` Update needs a worker of the workflow's build: with none polling, it is never sent (it would
        wait for nobody) and the run is named with why; one sent waits at most the engine's liveness bound."""
        async with self.worker:
            await self.current()
            wid, _ = await self.waiting()
            sent: list[dict[str, Any]] = []

            async def unanswered(name: str, **kw: Any) -> Any:  # noqa: ANN401
                sent.append(kw)
                raise WorkflowUpdateRPCTimeoutOrCancelledError()
            with mock.patch.object(ops, "pollers", mock.AsyncMock(return_value={})), self.update_of(wid, unanswered):
                said = await ops.release_waits(self.client, self.settings)
            self.assertEqual(said, [f"could not release {wid}: the engine's worker for build {self.build} is not "
                                    "running"])
            self.assertEqual(sent, [])  # never sent
            with self.update_of(wid, unanswered):
                said = await ops.release_waits(self.client, self.settings)
            self.assertEqual([kw["rpc_timeout"] for kw in sent],
                             [timedelta(seconds=self.settings.heartbeat_timeout_seconds)])
            self.assertEqual(len(said), 1)
            self.assertRegex(said[0], f"^could not release {wid}: its worker did not answer within .+; if it releases "
                                      "later the release still holds; run release-waits again to see$")
            self.assertEqual((await self.client.get_workflow_handle(wid).describe()).status,
                             WorkflowExecutionStatus.RUNNING)

    async def test_a_listing_that_fails_releases_nothing_and_logs_nothing(self):
        async with self.worker:
            await self.current()
            wid, _ = await self.waiting()
            logged = self.logged()

            def broken(query: str) -> Any:  # noqa: ANN401
                raise RPCError("the frontend is down", RPCStatusCode.UNAVAILABLE, b"")
            with mock.patch.object(self.client, "list_workflows", broken):
                said = await ops.release_waits(self.client, self.settings)
            self.assertEqual(said, ["could not read Temporal, so no wait was released: the frontend is down"])
            self.assertEqual((await self.client.get_workflow_handle(wid).describe()).status,
                             WorkflowExecutionStatus.RUNNING)
            logged.assert_not_called()

    async def test_a_take_back_whose_read_fails_opens_nothing_and_logs_nothing(self):
        """`take-back-release` on a Temporal it cannot read: its preview raises with the reason, the act says it in one
        line, and neither opens a workflow or logs the action."""
        async with self.worker:
            await self.current()
            wid, _ = await self.waiting()
            await ops.release_waits(self.client, self.settings)
            logged = self.logged()

            def broken(query: str) -> Any:  # noqa: ANN401
                raise RPCError("the frontend is down", RPCStatusCode.UNAVAILABLE, b"")
            with mock.patch.object(self.client, "list_workflows", broken):
                with self.assertRaisesRegex(ops.OpError, "^could not read Temporal: the frontend is down$"):
                    await ops.take_back_release(self.client, self.settings, preview=True)
                said = await ops.take_back_release(self.client, self.settings, who="cli")
            self.assertEqual(said, ["could not read Temporal, so no waiting run was checked: the frontend is down"])
            logged.assert_not_called()
            self.assertEqual((await self.client.get_workflow_handle(wid).describe()).status,
                             WorkflowExecutionStatus.COMPLETED)  # still released: nothing was opened

    async def test_an_answer_being_recorded_wins_over_a_release(self):
        """The person's answer is in flight (its `flow_answer` has not returned) when the release comes: the release
        waits for it under the workflow's lock, then is refused, since the wait is answered; the run goes on here."""
        held = HeldAnswer()
        self.build = f"{self.build}-held"  # a worker of its own build: the case's own one is never started
        self.worker = make_worker(self.client, self.settings, build=self.build, interceptors=[self.ends, held])
        async with self.worker:
            await self.current()
            wid, run_id = await self.waiting()
            logged = self.logged()
            answer = asyncio.create_task(ops.answer_flow(self.client, self.settings, run_id, "approve", "approved",
                                                         ticked=True))
            await held.started.wait()  # the answer is being recorded
            release = asyncio.create_task(ops.release_waits(self.client, self.settings))

            async def asked() -> bool:  # the release reached the workflow and waits for the answer's lock
                history = await self.client.get_workflow_handle(wid).fetch_history()
                return any(e.workflow_execution_update_accepted_event_attributes.accepted_request.input.name == "release"
                           for e in history.events
                           if e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_UPDATE_ACCEPTED)
            await self.until(asked, "the release to be accepted")
            held.go.set()
            self.assertEqual(await answer, wid)
            self.assertEqual(await release, [f"left {wid}: run {run_id} was answered by cli: it goes on on this build"])
            self.assertEqual((await self.result(wid))["state"], "ok")  # the answer's run went on and ended here
            self.assertNotIn("release-waits", [c.args[2] for c in logged.call_args_list])


class HeldAnswer(Interceptor):
    """`flow_answer` holds until `go` is set, once it has said it `started`: an answer in flight."""

    def __init__(self) -> None:
        self.started, self.go = asyncio.Event(), asyncio.Event()

    def intercept_activity(self, next: ActivityInboundInterceptor) -> ActivityInboundInterceptor:
        held = self

        class Inbound(ActivityInboundInterceptor):
            async def execute_activity(self, input: Any) -> Any:  # noqa: A002, ANN401
                from temporalio import activity
                if activity.info().activity_type == "flow_answer":
                    held.started.set()
                    await held.go.wait()
                return await super().execute_activity(input)

        return Inbound(next)


class HandOff(EngineCase):
    """A coalesced flow's run that reaches a person waits in its own child, `<prefix>/<run>`, with ABANDON: the flow's
    `/one` pass ends and the child waits on, answered like any run (test 31; a project's run, test 27's subject)."""

    async def test_a_coalesced_flows_waiting_run_waits_in_its_own_child_which_outlives_the_pass(self):
        self.commit({".factory/processes/gate.json": json.dumps(GATE)})
        async with self.worker:
            await self.current()
            one = await ops.run_flow(self.client, self.settings, str(self.repo), "gate")
            self.assertEqual(one, "flow/local/demo/gate/one")
            passed = await self.client.get_workflow_handle(one).result()  # the pass ends: it handed the run over
            run_id = passed["run_id"]
            child = f"flow/local/demo/gate/{run_id}"
            self.assertEqual((passed["state"], passed["summary"]), ("waiting", f"the run waits in {child}"))
            watched = await ops.watch_run(self.client, self.settings, run_id)
            self.assertEqual((watched["state"], watched["step"], watched["kind"]), ("waits", "approve", "person"))
            self.assertEqual((await self.client.get_workflow_handle(one).describe()).status,
                             WorkflowExecutionStatus.COMPLETED)
            held = await self.client.get_workflow_handle(child).describe()
            self.assertEqual(held.status, WorkflowExecutionStatus.RUNNING)  # it outlived its parent
            self.assertEqual(held.typed_search_attributes.get(attributes.WAIT), "person")
            self.assertEqual(runlog.get(run_id).target, "project")
            self.assertEqual(await ops.answer_flow(self.client, self.settings, run_id, "approve", "approved",
                                                   ticked=True), child)
            self.assertEqual((await self.client.get_workflow_handle(child).result())["state"], "ok")
            self.assertEqual([w.id async for w in self.client.list_workflows(f"WorkflowId = '{child}'")], [child])

    async def test_an_agents_question_in_a_coalesced_flow_waits_in_the_child_and_its_session_runs_once(self):
        """The pass hands the question over with the run (Carried.asks): the child opens the wait with it, and the
        session that asked is not run again to ask it once more."""
        self.commit({".factory/processes/gate-ask.json": json.dumps(GATE_ASK)})
        async with self.worker:
            await self.current()
            one = await ops.run_flow(self.client, self.settings, str(self.repo), "gate-ask")
            passed = await self.client.get_workflow_handle(one).result()
            run_id = passed["run_id"]
            child = f"flow/local/demo/gate-ask/{run_id}"
            self.assertEqual((passed["state"], passed["summary"]), ("waiting", f"the run waits in {child}"))
            watched = await ops.watch_run(self.client, self.settings, run_id)
            self.assertEqual((watched["state"], watched["kind"], watched["step"], watched["asks"]),
                             ("waits", "agent-question", "ask", "Which table is the source?"))
            self.assertEqual(len(self.prompts()), 1)  # the question was carried, not asked again
            await ops.answer_flow(self.client, self.settings, run_id, "ask", "answered", note="The orders table")
            self.assertEqual((await self.client.get_workflow_handle(child).result())["state"], "ok")
            asked, answered = self.prompts()
            self.assertEqual(self.session(answered), ("resume", self.session(asked)[1]))
            self.assertIn("The orders table", answered)


# an agent that asks twice in one attempt: a first question, then, answered, a second, then it is done
ASK_TWICE = ("case \"$*\" in "
             "*'You stopped to ask: Second?'*) printf '%s\\036' \"$*\" >> \"$REPO/../agent-calls.log\"; "
             "echo '{\"status\": \"done\"}'; exit 0 ;; "
             "*'You stopped to ask: First?'*) printf '%s\\036' \"$*\" >> \"$REPO/../agent-calls.log\"; "
             "echo '{\"status\": \"blocked\", \"question\": \"Second?\"}'; exit 0 ;; "
             "*ask-twice*) printf '%s\\036' \"$*\" >> \"$REPO/../agent-calls.log\"; "
             "echo '{\"status\": \"blocked\", \"question\": \"First?\"}'; exit 0 ;; esac; ")
TWICE = {"name": "Twice", "triggers": [{"manual": True}], "steps": [{"id": "ask", "block": "repo:twice"}]}
GATE_ASK = {"name": "Gate ask", "coalesce": True, "triggers": [{"manual": True}],
            "steps": [{"id": "ask", "block": "repo:ask"}]}


ANYWHERE = {"name": "Anywhere", "triggers": [{"manual": True}, {"manual": True, "on": "task"},
                                             {"manual": True, "on": "environment"}],
            "steps": [{"id": "approve", "block": "factory:approve"}]}


class EverySubject(EngineCase):
    """Test 27: a wait for a person is one mechanism whatever the run is on (every target: the project, a task, an
    environment; a support case's runs are runs on one of them). Each is a Running workflow with FactoryWait, answered
    by the same Update, tells `run.waiting` naming its target and subject, and `wait_of` gives the same shape."""

    def make_repo(self):  # noqa: ANN201
        repo = make_flow_repo(self.base)
        toml = repo / ".factory.toml"
        toml.write_text(toml.read_text() + '\n[deploy]\norder = ["production"]\n\n[deploy.environments.production]\n')
        (repo / ".factory/blocks/note.toml").write_text(light("true"))
        for name, flow in (("anywhere", ANYWHERE), ("hears", HEARS)):
            (repo / f".factory/processes/{name}.json").write_text(json.dumps(flow, indent=2))
        git("add", "-A", cwd=repo)
        git("commit", "-q", "-m", "a flow on every target", cwd=repo)
        git("push", "-q", "origin", "main", cwd=repo)
        return repo

    def heard(self, run_id: str) -> list[tuple[str, dict[str, str]]]:
        return [(r.event, r.data) for r in runlog.runs("local/demo", "hears") if r.ended and r.data.get("run") == run_id]

    async def test_a_wait_on_every_subject_is_one_mechanism(self):
        shapes = set()
        async with self.worker:
            await self.current()
            for target, subject in (("project", ""), ("task", "T-1"), ("environment", "production")):
                with self.subTest(target=target):
                    wid = await ops.run_flow(self.client, self.settings, str(self.repo), "anywhere", target, subject)
                    first = await self.result(wid)
                    run_id = first["run_id"]
                    self.assertEqual((first["state"], first["step"], first["kind"]), ("waiting", "approve", "person"))
                    handle = self.client.get_workflow_handle(wid)

                    async def shown() -> bool:  # the workflow's copy follows the run log's wait
                        return (await handle.describe()).typed_search_attributes.get(attributes.WAIT) == "person"
                    await self.until(shown, "FactoryWait to say person")
                    self.assertEqual((await handle.describe()).status, WorkflowExecutionStatus.RUNNING)
                    wait = factory_flow.wait_of(runlog.get(run_id))
                    shapes.add((wait.kind, wait.step, wait.says, wait.asks))
                    await self.until(lambda: self.heard(run_id), "the run's news that it waits")
                    self.assertEqual([(e, d["target"], d["subject"]) for e, d in self.heard(run_id)],
                                     [("run.waiting", target, subject)])
                    attempt = runlog.get(run_id).open_step.attempt
                    self.assertEqual(await ops.answer_flow(self.client, self.settings, run_id, "approve", "approved",
                                                           ticked=True), wid)  # the same Update, on its own workflow
                    self.assertEqual((await self.result(wid))["state"], "ok")
                    history = await self.client.get_workflow_handle(wid).fetch_history()
                    self.assertEqual([e.workflow_execution_update_accepted_event_attributes.accepted_request.meta.update_id
                                      for e in history.events
                                      if e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_UPDATE_ACCEPTED
                                      and e.workflow_execution_update_accepted_event_attributes.accepted_request.input.name
                                      == "answer"], [ops.answer_update_id(run_id, "approve", attempt)])
        self.assertEqual(len(shapes), 1, shapes)  # wait_of never reads the target or the subject

class TwoQuestionsInOneAttempt(EngineCase):
    """One step attempt can wait for a person more than once: each question is its own wait, so its answer is its own
    Update (`/q<n>`), and a watch after the first answer waits for the second question, not the first's turn."""

    def make_repo(self):  # noqa: ANN201
        repo = make_flow_repo(self.base)
        toml = repo / ".factory.toml"
        toml.write_text(toml.read_text().replace(json.dumps(AGENT), json.dumps(ASK_TWICE + AGENT)))
        (repo / ".claude/skills/ask-twice").mkdir(parents=True)
        (repo / ".claude/skills/ask-twice/SKILL.md").write_text("---\nname: ask-twice\ndescription: x\n---\n")
        (repo / ".factory/blocks/twice.toml").write_text('kind = "agent"\nname = "Twice"\ndoes = "Asks twice."\n'
                                                         'skill = "ask-twice"\n')
        (repo / ".factory/processes/twice.json").write_text(json.dumps(TWICE, indent=2))
        git("add", "-A", cwd=repo)
        git("commit", "-q", "-m", "a step that asks twice", cwd=repo)
        git("push", "-q", "origin", "main", cwd=repo)
        return repo

    async def test_two_questions_in_one_attempt_are_two_update_ids_and_both_answers_are_recorded(self):
        async with self.worker:
            await self.current()
            wid = await ops.run_flow(self.client, self.settings, str(self.repo), "twice")
            first = await self.result(wid)  # it waits open: the result is the wait's
            run_id = first["run_id"]
            self.assertEqual((first["state"], first["step"]), ("waiting", "ask"))
            self.assertEqual(factory_flow.wait_of(runlog.get(run_id)).asks, "First?")
            attempt = runlog.get(run_id).open_step.attempt
            await ops.answer_flow(self.client, self.settings, run_id, "ask", "answered", note="answer one")
            # the watch after the answer waits for the next turn (the second question), not the first's result
            second = await ops.watch_run(self.client, self.settings, run_id)
            self.assertEqual((second["state"], second["kind"], second["asks"]), ("waits", "agent-question", "Second?"))
            self.assertEqual(runlog.get(run_id).open_step.attempt, attempt)  # the same attempt waits again
            await ops.answer_flow(self.client, self.settings, run_id, "ask", "answered", note="answer two")
            done = await self.client.get_workflow_handle(wid).result()
            self.assertEqual((done["state"], done["run_id"]), ("ok", run_id))
            asked, one, two = self.prompts()
            self.assertIn("answer one", one)
            self.assertIn("answer two", two)
            self.assertEqual([(s.step, s.attempt, s.result) for s in runlog.get(run_id).steps], [("ask", 1, "ok")])
            history = await self.client.get_workflow_handle(wid).fetch_history()
            accepted = [e.workflow_execution_update_accepted_event_attributes.accepted_request for e in history.events
                        if e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_UPDATE_ACCEPTED]
            self.assertEqual([a.meta.update_id for a in accepted if a.input.name == "answer"],
                             [ops.answer_update_id(run_id, "ask", attempt, 1),
                              ops.answer_update_id(run_id, "ask", attempt, 2)])


class HeldBeats(Interceptor):
    """While `held` is set, no beat of an activity reaches the server: a pause asked then reaches the step at no beat."""

    def __init__(self) -> None:
        self.held = threading.Event()

    def intercept_activity(self, next: ActivityInboundInterceptor) -> ActivityInboundInterceptor:
        beats = self

        class Outbound(ActivityOutboundInterceptor):
            def heartbeat(self, *details: Any) -> None:
                if not beats.held.is_set():
                    super().heartbeat(*details)

        class Inbound(ActivityInboundInterceptor):
            def init(self, outbound: ActivityOutboundInterceptor) -> None:
                super().init(Outbound(outbound))

        return Inbound(next)


class HeldStepCase(EngineCase):
    """A flow whose one step's stand-in session works until the test releases it. Its beat comes every 0.8 of the
    heartbeat bound (liveness.every): a short bound here, so a pause lands at the next beat soon."""

    engine_settings = {"heartbeat_timeout_seconds": 10}

    def make_repo(self):  # noqa: ANN201
        repo = make_flow_repo(self.base)
        toml = repo / ".factory.toml"
        toml.write_text(toml.read_text().replace(json.dumps(AGENT), json.dumps(HOLD + AGENT)))
        (repo / ".claude/skills/hold-on").mkdir(parents=True)
        (repo / ".claude/skills/hold-on/SKILL.md").write_text("---\nname: hold-on\ndescription: x\n---\n")
        (repo / ".factory/blocks/hold.toml").write_text('kind = "agent"\nname = "Hold"\ndoes = "Holds."\n'
                                                        'skill = "hold-on"\n')
        (repo / ".factory/processes/held.json").write_text(json.dumps(HELD, indent=2))
        git("add", "-A", cwd=repo)
        git("commit", "-q", "-m", "a step that holds", cwd=repo)
        git("push", "-q", "origin", "main", cwd=repo)
        return repo

    async def heard(self, holds: Any, says: str) -> Any:  # noqa: ANN401
        return await self.ends.until(holds, says, self.settings.heartbeat_timeout_seconds)

    async def working(self) -> tuple[str, str]:
        """Start the held flow and return (workflow id, run id) once its step's session is working."""
        wid = await ops.run_flow(self.client, self.settings, str(self.repo), "held")
        run = await self.heard(lambda: runlog.of_workflow(wid) if self.prompts() else None, "the step's session")
        return wid, run.id

    async def pending(self, wid: str) -> list[Any]:
        described = await self.client.get_workflow_handle(wid).describe()
        return list(described.raw_description.pending_activities)

    def release(self) -> None:
        (self.base / "release").touch()


class Pauses(HeldStepCase):
    """Temporal's Activity pause, from a face, on a step at work."""

    async def test_these_tests_run_on_the_pinned_server_which_lists_a_paused_step_by_its_pause_info(self):
        """The design's assumptions, proved on the server version the engine is pinned to: the dev server these tests
        start is the CLI the compose file pins beside the server's tag (`x-dev-server`, given to the kit by
        tests/devserver.py; the SDK can name a CLI version, never the server's), and this fails when the server it
        embeds is not that compose tag. On
        it, the server holds a paused step's retry (Temporal's describe says PAUSED and no attempt begins) and lists
        it by `TemporalPauseInfo`, which `keep_pauses` reads; `TemporalReportedProblems` and
        `TemporalWorkerDeploymentVersion` are read on the same server by test_run_health."""
        import re
        from temporalio.api.workflowservice.v1 import GetSystemInfoRequest

        from tests import devserver

        [pinned] = set(re.findall(r"image:\s*temporalio/server:(\S+)", devserver.COMPOSE.read_text()))
        info = await self.client.workflow_service.get_system_info(GetSystemInfoRequest())
        self.assertEqual(info.server_version, pinned, f"the dev server's CLI (x-dev-server {devserver.pinned()}) "
                         "embeds another server than production's: move the two together")
        async with self.worker:
            await self.current()
            wid, run_id = await self.working()
            await ops.pause_run(self.client, self.settings, run_id, "cli")

            async def held() -> bool:  # the session stopped at its beat, and the server holds the step
                states = [p.state for p in await self.pending(wid) if p.activity_type.name == "run_agent_session"]
                return states == [PendingActivityState.PENDING_ACTIVITY_STATE_PAUSED]
            await self.until(held, "Temporal to hold the paused step")

            async def listed() -> bool:
                return wid in await ops._paused_in_temporal(self.client)
            await self.until(listed, "the server to list the paused step by TemporalPauseInfo")
            self.assertEqual(len(self.prompts()), 1)  # held: no other attempt began
            self.release()
            await ops.unpause_run(self.client, self.settings, run_id, "cli")
            self.assertEqual((await self.result(wid))["state"], "ok")

    async def test_a_pause_stops_the_session_and_unpause_continues_it_in_the_same_session(self):
        async with self.worker:
            await self.current()
            wid, run_id = await self.working()
            said = await ops.pause_run(self.client, self.settings, run_id, "desk", note="look at the plan first")
            self.assertEqual(said["pauses"], f"step work of run {run_id}")
            self.assertEqual(runlog.paused(runlog.get(run_id)).state, "pausing")  # the face reads its own write
            mark = await self.heard(lambda: (p := runlog.paused(runlog.get(run_id))) and p.state == "paused" and p,
                                    "the session to stop for the pause")
            self.assertEqual((mark.step, mark.who, mark.why), ("work", "desk", "look at the plan first"))
            # Temporal holds the step: paused once the stopped attempt reached the server, and no other attempt began
            # (the stand-in was called once). The pause's reminder (`flow_remind`) is pending beside it: the step's
            # own activity is read by its type, and there is exactly one
            async def steps() -> list[Any]:
                return [p for p in await self.pending(wid) if p.activity_type.name == "run_agent_session"]

            async def held_by_temporal() -> bool:
                return [p.state for p in await steps()] == [PendingActivityState.PENDING_ACTIVITY_STATE_PAUSED]

            await self.until(held_by_temporal, "Temporal to hold the paused step")
            [held] = await steps()
            self.assertEqual(held.state, PendingActivityState.PENDING_ACTIVITY_STATE_PAUSED)
            self.assertEqual(len(self.prompts()), 1)
            wait = factory_flow.wait_of(runlog.get(run_id))
            self.assertEqual((wait.kind, wait.step), ("paused", "work"))
            watched = await ops.watch_run(self.client, self.settings, run_id)  # the workflow was told (step_paused)
            self.assertEqual((watched["state"], watched["kind"], watched["command"]),
                             ("waits", "paused", f"factory engine flow unpause {run_id}"))
            described = await self.client.get_workflow_handle(wid).describe()
            self.assertEqual(described.typed_search_attributes.get(attributes.WAIT), "paused")
            self.release()
            self.assertIn("unpauses", await ops.unpause_run(self.client, self.settings, run_id, "desk"))
            done = await self.result(wid)
            self.assertEqual((done["state"], done["run_id"]), ("ok", run_id))
            first, again = self.prompts()
            self.assertEqual((self.session(first)[0], self.session(again)),
                             ("new", ("resume", self.session(first)[1])))  # the same session goes on
            run = runlog.get(run_id)
            self.assertIsNone(runlog.paused(run))
            self.assertEqual([(s.step, s.result) for s in run.steps], [("work", "ok")])  # one try: a pause is no failure

    async def test_a_pause_then_an_unpause_before_the_session_stops_goes_on_with_the_attempt_unchanged(self):
        """The beats are held while a pause is asked and lifted (design test 28): the pause reaches the step at no beat,
        so the session was never stopped: one agent call, one attempt of the step activity, one run-log row."""
        beats = HeldBeats()
        self.build = f"{self.build}-beats"  # a worker of its own build: the case's own one is never started
        self.worker = make_worker(self.client, self.settings, build=self.build, interceptors=[self.ends, beats])
        async with self.worker:
            await self.current()
            wid, run_id = await self.working()
            beats.held.set()
            await ops.pause_run(self.client, self.settings, run_id, "cli")
            await ops.unpause_run(self.client, self.settings, run_id, "cli")  # both while no beat reaches the server
            beats.held.clear()
            self.assertIsNone(runlog.paused(runlog.get(run_id)))
            self.release()
            done = await self.result(wid)
            self.assertEqual(done["state"], "ok")
            self.assertEqual(len(self.prompts()), 1)  # the session was not stopped and resumed
            history = await self.client.get_workflow_handle(wid).fetch_history()
            attempts = [e.activity_task_started_event_attributes.attempt for e in history.events
                        if e.HasField("activity_task_started_event_attributes")
                        and e.event_id - 1 in {s.event_id for s in history.events
                                               if s.HasField("activity_task_scheduled_event_attributes")
                                               and s.activity_task_scheduled_event_attributes.activity_type.name
                                               == "run_agent_session"}]
            self.assertEqual(attempts, [1])  # Temporal's attempt unchanged
            self.assertEqual([(s.step, s.attempt, s.result) for s in runlog.get(run_id).steps], [("work", 1, "ok")])

    async def test_a_pause_with_no_running_step_or_of_an_ended_run_is_refused_and_changes_nothing(self):
        async with self.worker:
            await self.current()
            first = await self.result(await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task",
                                                         "T-1"))
            waiting = first["run_id"]  # at a person's decision: no step runs
            with self.assertRaisesRegex(ops.OpError, "not running a step: it waits for your decision, so there is "
                                                     "nothing to pause"):
                ops.pause_preview(self.settings, waiting)  # the confirm page is never reached for a wait
            with self.assertRaisesRegex(ops.OpError, "not running a step"):
                await ops.pause_run(self.client, self.settings, waiting, "cli")
            self.assertIsNone(runlog.paused(runlog.get(waiting)))
            # a wait that could not be read, or an unreadable pause mark, is said as such and claims nothing more
            unread = factory_flow.WaitOf(factory_flow.UNREAD, "approve", "its decision could not be read", "",
                                         unread="FlowError: no such flow")
            self.assertEqual(factory_flow.pause_refusal(waiting, unread),
                             f"run {waiting} is not running a step: what it waits for could not be read (FlowError: no "
                             "such flow), so there is nothing to pause")
            mark = factory_flow.WaitOf("paused", "work", "The pause mark could not be read: bad JSON", "",
                                       word="Pause unreadable", unread="bad JSON")
            self.assertNotIn("paused already", factory_flow.pause_refusal(waiting, mark))
            self.assertIn("could not be read (bad JSON)", factory_flow.pause_refusal(waiting, mark))
            wid, run_id = await self.working()
            self.release()
            await self.result(wid)
            with self.assertRaisesRegex(ops.OpError, "not running a step"):
                await ops.pause_run(self.client, self.settings, run_id, "cli")
            self.assertIsNone(runlog.paused(runlog.get(run_id)))

    async def test_unpause_of_a_run_not_paused_is_refused_and_a_mark_with_no_pause_behind_it_is_cleared(self):
        async with self.worker:
            await self.current()
            wid, run_id = await self.working()
            with self.assertRaisesRegex(ops.OpError, "is not paused"):
                await ops.unpause_run(self.client, self.settings, run_id, "cli")
            [step] = await self.pending(wid)
            self.assertNotEqual(step.state, PendingActivityState.PENDING_ACTIVITY_STATE_PAUSED)  # Temporal untouched
            runlog.pause(run_id, "work", step.activity_id, "cli", "")  # a mark Temporal holds no pause behind
            said = await ops.unpause_run(self.client, self.settings, run_id, "cli")
            self.assertIn("the paused label is removed", said["cleared"])
            self.assertIsNone(runlog.paused(runlog.get(run_id)))
            self.release()
            self.assertEqual((await self.result(wid))["state"], "ok")

    async def test_reconcile_clears_a_mark_with_no_pause_behind_it_and_marks_a_pause_temporal_holds(self):
        """keep_pauses makes the mark equal Temporal's pause both ways, and says each repair it made."""
        from temporalio.api.common.v1 import WorkflowExecution
        from temporalio.api.workflowservice.v1 import PauseActivityRequest

        async with self.worker:
            await self.current()
            wid, run_id = await self.working()
            [step] = await self.pending(wid)
            runlog.pause(run_id, "work", step.activity_id, "cli", "")  # a mark Temporal holds no pause behind
            self.assertEqual(await ops.keep_pauses(self.client, self.settings),
                             [f"cleared the pause mark of run {run_id}: Temporal holds no pause of its step"])
            self.assertIsNone(runlog.paused(runlog.get(run_id)))
            await self.client.workflow_service.pause_activity(PauseActivityRequest(
                namespace=self.client.namespace, execution=WorkflowExecution(workflow_id=wid), id=step.activity_id,
                identity="temporal-ui", reason="by hand"))
            await self.heard(lambda: (p := runlog.paused(runlog.get(run_id))) and p.state == "paused" and p,
                             "the step to stop for the pause")
            runlog.unpause(run_id)  # the mark is lost; Temporal still holds the pause
            self.assertEqual(await ops.keep_pauses(self.client, self.settings),
                             [f"marked run {run_id} paused: Temporal holds a pause of its step work"])
            mark = runlog.paused(runlog.get(run_id))
            self.assertEqual((mark.step, mark.who, mark.why, mark.state), ("work", "temporal-ui", "by hand", "paused"))
            self.assertEqual(await ops.keep_pauses(self.client, self.settings), [])  # equal now: nothing to say
            self.release()
            await ops.unpause_run(self.client, self.settings, run_id, "cli")
            self.assertEqual((await self.result(wid))["state"], "ok")

    async def test_a_pause_temporal_refuses_leaves_no_mark(self):
        async with self.worker:
            await self.current()
            wid, run_id = await self.working()
            with mock.patch.object(self.client.workflow_service, "pause_activity",
                                   side_effect=RuntimeError("the server refused the pause")):
                with self.assertRaisesRegex(RuntimeError, "refused the pause"):
                    await ops.pause_run(self.client, self.settings, run_id, "cli")
            self.assertIsNone(runlog.paused(runlog.get(run_id)))
            [step] = await self.pending(wid)
            self.assertNotEqual(step.state, PendingActivityState.PENDING_ACTIVITY_STATE_PAUSED)
            self.release()
            self.assertEqual((await self.result(wid))["state"], "ok")

    async def test_a_pause_of_a_run_with_no_workflow_is_refused_and_changes_nothing(self):
        run = runlog.start("local/demo", str(self.repo), "held", who="cli")
        runlog.begin(run.id, "work")
        before = runlog.get(run.id)
        async with self.worker:
            await self.current()
            with self.assertRaisesRegex(ops.OpError, "has no workflow: it cannot be paused"):
                await ops.pause_run(self.client, self.settings, run.id, "cli")
        self.assertEqual(runlog.get(run.id), before)
        self.assertIsNone(runlog.paused(runlog.get(run.id)))

    async def test_a_pause_made_in_temporals_own_tools_reaches_the_mark(self):
        """A pause from Temporal's UI or CLI is the same pause: the step stops for it, and the mark says so."""
        from temporalio.api.common.v1 import WorkflowExecution
        from temporalio.api.workflowservice.v1 import PauseActivityRequest

        async with self.worker:
            await self.current()
            wid, run_id = await self.working()
            [step] = await self.pending(wid)
            await self.client.workflow_service.pause_activity(PauseActivityRequest(
                namespace=self.client.namespace, execution=WorkflowExecution(workflow_id=wid), id=step.activity_id,
                identity="temporal-ui", reason="by hand"))
            mark = await self.heard(lambda: (p := runlog.paused(runlog.get(run_id))) and p.state == "paused" and p,
                                    "the mark of a pause made outside the factory")
            self.assertEqual(mark.step, "work")
            self.release()
            await ops.unpause_run(self.client, self.settings, run_id, "cli")
            self.assertEqual((await self.result(wid))["state"], "ok")


class Watches(HeldStepCase):
    """A session's watch (test 32): a long-poll `settled` Update whose id is the workflow's turn, so watches asked again
    or abandoned within one turn are one Update in flight; it ends when the run waits, ends or fails."""

    async def settled_ids(self, wid: str) -> list[str]:
        history = await self.client.get_workflow_handle(wid).fetch_history()
        return [e.workflow_execution_update_accepted_event_attributes.accepted_request.meta.update_id
                for e in history.events if e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_UPDATE_ACCEPTED
                and e.workflow_execution_update_accepted_event_attributes.accepted_request.input.name == "settled"]

    async def test_three_watches_abandoned_in_turn_are_one_update_in_flight_and_a_fourth_hears_the_run_end(self):
        sent: list[str] = []
        reached = asyncio.Event()
        real = self.client.workflow_service.update_workflow_execution

        async def update(req: Any, *a: Any, **kw: Any) -> Any:  # noqa: ANN401
            if req.request.input.name == "settled":
                sent.append(req.request.meta.update_id)
                reached.set()
            return await real(req, *a, **kw)

        async with self.worker:
            await self.current()
            wid, run_id = await self.working()
            with mock.patch.object(self.client.workflow_service, "update_workflow_execution", update):
                for n in range(3):  # each sent, then abandoned (a session that stopped watching)
                    reached.clear()
                    watch = asyncio.ensure_future(ops.watch_run(self.client, self.settings, run_id))
                    await reached.wait()
                    if n == 0:
                        await self.until(lambda: self.settled_ids(wid), "the first watch to be accepted")
                    watch.cancel()
                    with contextlib.suppress(asyncio.CancelledError, WorkflowUpdateRPCTimeoutOrCancelledError):
                        await watch  # the client says the abandoned call was cancelled
                self.assertEqual(len(set(sent)), 1, sent)  # one turn: one id
                self.assertEqual(await self.settled_ids(wid), sent[:1])  # one in flight: the others attached to it
                watching = asyncio.ensure_future(ops.watch_run(self.client, self.settings, run_id))
                self.release()  # the run ends while the fourth watch waits
                said = await watching
            self.assertEqual((said["state"], said["result"]), ("ended", "ok"))
            self.assertEqual((await self.result(wid))["state"], "ok")

    async def test_a_watch_of_a_run_that_fails_says_failed(self):
        async with self.worker:
            await self.current()
            wid = await ops.run_flow(self.client, self.settings, str(self.repo), "silent")
            run = await self.heard(lambda: runlog.of_workflow(wid), "the run to start")
            said = await ops.watch_run(self.client, self.settings, run.id)  # it waits through the run to its end
            self.assertEqual((said["state"], said["result"]), ("failed", "failed"))


HISTORIES = Path(__file__).parent / "histories"


class OldAnswerPathGone(unittest.IsolatedAsyncioTestCase):
    """The answer is an Update on the run's own workflow: no answer trigger, no answer fields in a start's input, and
    what a run that waited, moved and was answered recorded replays on this definition (test 34)."""

    def test_no_trigger_or_input_field_carries_an_answer(self):
        self.assertNotIn("answer", get_args(FlowInput.model_fields["trigger"].annotation))
        self.assertFalse([f for f in FlowInput.model_fields if f.startswith("answer")])

    async def test_a_run_that_waited_moved_and_was_answered_replays_on_this_definition(self):
        kept = json.loads((HISTORIES / "flow-wait-answer.json").read_text())
        history = WorkflowHistory.from_json(kept["workflow_id"], {"events": kept["events"]})
        replayer = Replayer(workflows=[FlowWorkflow], data_converter=data_converter(),
                            workflow_runner=build_workflow_runner(PASSTHROUGH),
                            interceptors=[Liveness.of(EngineSettings())])
        got = await replayer.replay_workflow(history, raise_on_replay_failure=False)
        self.assertIsNone(got.replay_failure)
        last = history.events[-1]
        self.assertTrue(last.HasField("workflow_execution_continued_as_new_event_attributes"))  # it moved while waiting

    async def test_the_input_a_move_hands_over_is_read_by_this_build(self):
        moved = json_format.ParseDict(json.loads((HISTORIES / "flow-input-moved.json").read_text()), Payloads())
        [inp] = await data_converter().decode(moved.payloads, [FlowInput])
        self.assertEqual((inp.trigger, inp.carried.trigger, bool(inp.run_id)), ("moved", "manual", True))


class EveryStepActivityIsBoundedByThePauseGuard(unittest.TestCase):
    """PAUSABLE sets no count: the bound is the guard each step activity runs first (steppause.after_pause, or `lost`
    for a bare session), so a step activity added without it would retry without end. Read from the source."""

    def test_each_activity_named_in_step_activities_runs_the_guard_before_any_other_work(self):
        import ast
        from engine.workflows.flow import STEP_ACTIVITIES

        found: dict[str, ast.stmt] = {}
        for path in sorted((Path(__file__).parents[1] / "engine/activities").glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text())):
                if not isinstance(node, ast.AsyncFunctionDef | ast.FunctionDef):
                    continue
                for deco in node.decorator_list:
                    name = next((k.value.value for k in getattr(deco, "keywords", [])
                                 if k.arg == "name" and isinstance(k.value, ast.Constant)), node.name)
                    if name in STEP_ACTIVITIES:
                        found[name] = next(b for b in node.body  # past the docstring
                                           if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant)))
        self.assertEqual(sorted(found), sorted(STEP_ACTIVITIES))
        for name, first in found.items():
            calls = {c.func.id for c in ast.walk(first) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
            self.assertIn("after_pause", calls, f"{name}: its first statement is not the pause guard")

    def test_every_activity_a_workflow_schedules_under_pausable_is_named_in_step_activities(self):
        """The other half: an activity scheduled to retry after a pause (`retry_policy=PAUSABLE`, or AGENT_OPTIONS which
        holds it) and not listed in STEP_ACTIVITIES would escape the check above, and retry without end."""
        import ast
        from engine.workflows.flow import STEP_ACTIVITIES

        scheduled: dict[str, str] = {}
        for path in sorted((Path(__file__).parents[1] / "engine/workflows").glob("*.py")):
            for call in ast.walk(ast.parse(path.read_text())):
                if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                        and call.func.attr.startswith("execute_activity")):
                    continue
                pausable = any((k.arg == "retry_policy" and isinstance(k.value, ast.Name) and k.value.id == "PAUSABLE")
                               or (k.arg is None and isinstance(k.value, ast.Name) and k.value.id == "AGENT_OPTIONS")
                               for k in call.keywords)
                if pausable:
                    first = call.args[0] if call.args else None
                    name = first.value if isinstance(first, ast.Constant) else ast.unparse(first) if first else "?"
                    scheduled[name] = f"{path.name}:{call.lineno}"
        self.assertTrue(scheduled)  # the reader finds them: an empty read proves nothing
        self.assertEqual({n: at for n, at in scheduled.items() if n not in STEP_ACTIVITIES}, {},
                         "an activity retried after a pause is a step activity: add it to STEP_ACTIVITIES, with the guard")


PROJECT = "local/demo"  # make_flow_repo's id: its origin is a local path, so its folder names it


class LatenessHasOneOwner(unittest.TestCase):
    """The engine's reminder gap (`FlowActivities._gap`) and every face's lateness (`flow.wait_of`'s gap, through the
    engine's view of the project, `ops._resolver`, and without it, as `factory inbox` reads a run the engine started)
    ask `flow.late_after` with the same `[waits]` and window: one owner, one number."""

    def setUp(self) -> None:
        from tests.test_desk import Isolated

        self.base = Isolated().isolate(self).resolve()
        self.repo = make_flow_repo(self.base)
        install.SETTINGS.write_text(f'repos = ["{self.repo}"]\ntime_zone = "UTC"\n')
        env = mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(self.base / "state"),
                                           "FACTORY_RUNS_DB": str(self.base / "runs.db")})
        env.start()
        self.addCleanup(env.stop)
        self.settings = EngineSettings(repos=(str(self.repo),), time_zone="UTC")
        self.ref = FlowRef(repo=str(self.repo), project_id=PROJECT, process="demo")
        self.acts = flow_acts.FlowActivities(None, self.settings)  # type: ignore[arg-type]
        self.window = timedelta(days=self.settings.retention_days).total_seconds()

    def waits(self, text: str) -> None:
        """The project's `[waits]` as its person set them, committed and pushed."""
        toml = self.repo / ".factory.toml"
        toml.write_text(toml.read_text() + text)
        git("commit", "-qam", "waits", cwd=self.repo)
        git("push", "-q", "origin", "main", cwd=self.repo)

    def waiting(self) -> runlog.Run:
        """A run the engine started (no checkout of its own) at a person's decision."""
        run = runlog.start(PROJECT, "", "demo", target="task", subject="T-1", executor="engine")
        runlog.begin(run.id, "approve")
        return runlog.get(run.id)

    def faces(self, run: runlog.Run) -> tuple[float, float]:
        return (factory_flow.wait_of(run, ops._resolver(self.settings)).gap, factory_flow.wait_of(run).gap)

    def test_with_no_history_the_engine_and_every_face_read_the_window(self) -> None:
        run = self.waiting()
        self.assertEqual(self.acts._gap(self.ref, run, "approve"),
                         (self.window, "no history to judge lateness by yet: reminded once per history window"))
        self.assertEqual(self.faces(run), (self.window, self.window))

    def test_a_persons_remind_after_seconds_is_the_engines_gap_and_every_faces(self) -> None:
        self.waits("\n[waits]\nremind_after_seconds = 7200\n")
        run = self.waiting()
        self.assertEqual(self.acts._gap(self.ref, run, "approve"), (7200.0, ""))
        self.assertEqual(self.faces(run), (7200.0, 7200.0))

    def test_reminders_off_time_no_reminder_and_every_face_still_judges_the_wait(self) -> None:
        self.waits("\n[waits]\nremind = false\n")
        run = self.waiting()
        self.assertEqual(self.acts._gap(self.ref, run, "approve"), (0.0, "reminders off"))
        self.assertEqual(self.faces(run), (self.window, self.window))  # late after its window, read from state

    def test_settings_that_cannot_be_read_are_judged_once_the_same_by_the_engine_and_every_face(self) -> None:
        """`flow.wait_gap` decides it for both: the history window, and why. The engine reminds by it and a face says
        late by it, so a face never calls unjudged a wait the engine reminds of."""
        run = self.waiting()
        from engine.factory import config as factory_config

        def unreadable(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            raise factory_config.ConfigError("unreadable")
        with mock.patch.object(flow_acts, "merged", unreadable), \
                mock.patch.object(factory_config, "load_committed", unreadable):
            gap, why = self.acts._gap(self.ref, run, "approve")
            face = factory_flow.wait_of(run).gap  # as `factory inbox` reads a run the engine started
        self.assertEqual((gap, face), (self.window, self.window))
        self.assertIn("could not be read (unreadable): judged over the history window", why)


GATED = {"name": "Gated", "triggers": [{"manual": True}],
         "steps": [{"id": "approve", "block": "factory:approve"}, {"id": "work", "block": "repo:hold"}]}
WAITS = f"WorkflowType = 'FlowWorkflow' AND ExecutionStatus = 'Running' AND {attributes.WAIT.name} IS NOT NULL"


class GoingBackAtWork(HeldStepCase):
    """`release-waits` beside work: a paused step is named and left (its session's work is kept), and a workflow a
    stale listing still shows waiting, whose wait was answered since and whose next step works, refuses the release
    itself and goes on on this build."""

    def make_repo(self):  # noqa: ANN201
        repo = super().make_repo()
        (repo / ".factory/processes/gated.json").write_text(json.dumps(GATED, indent=2))
        git("add", "-A", cwd=repo)
        git("commit", "-q", "-m", "a decision, then a step that holds", cwd=repo)
        git("push", "-q", "origin", "main", cwd=repo)
        return repo

    def logged(self) -> Any:  # noqa: ANN401
        watch = mock.patch.object(ops, "log_action", wraps=ops.log_action)
        self.addCleanup(watch.stop)
        return watch.start()

    async def test_a_paused_step_is_named_and_left_running(self):
        async with self.worker:
            await self.current()
            wid, run_id = await self.working()
            await ops.pause_run(self.client, self.settings, run_id, "cli")
            await self.heard(lambda: (p := runlog.paused(runlog.get(run_id))) and p.state == "paused" and p,
                             "the session to stop for the pause")
            left = f"left {wid}: run {run_id} is paused: unpause it before going back"

            async def listed() -> bool:
                return left in await ops.release_waits(self.client, self.settings, preview=True)
            await self.until(listed, "the paused step to be listed")
            logged = self.logged()
            self.assertEqual(await ops.release_waits(self.client, self.settings), [left])
            self.assertEqual((await self.client.get_workflow_handle(wid).describe()).status,
                             WorkflowExecutionStatus.RUNNING)  # its session's work stays here
            logged.assert_not_called()
            self.release()
            await ops.unpause_run(self.client, self.settings, run_id, "cli")
            self.assertEqual((await self.result(wid))["state"], "ok")

    async def test_a_stale_listing_of_a_wait_answered_since_releases_nothing(self):
        async with self.worker:
            await self.current()
            wid = await ops.run_flow(self.client, self.settings, str(self.repo), "gated")
            first = await self.result(wid)
            run_id = first["run_id"]
            self.assertEqual((first["state"], first["step"]), ("waiting", "approve"))
            stale: list[Any] = []

            async def listed() -> bool:
                stale[:] = [wf async for wf in self.client.list_workflows(WAITS) if wf.id == wid]
                return bool(stale)
            await self.until(listed, "the wait to be listed")
            await ops.answer_flow(self.client, self.settings, run_id, "approve", "approved", ticked=True)
            await self.heard(lambda: self.prompts() or None, "the next step's session")  # it works on this build

            async def as_listed(query: str) -> Any:  # noqa: ANN401 — the listing taken before the answer
                for wf in stale:
                    yield wf
            logged = self.logged()
            with mock.patch.object(self.client, "list_workflows", as_listed):
                said = await ops.release_waits(self.client, self.settings)
            self.assertEqual(said, [f"left {wid}: run {run_id} does not wait for an answer now: it goes on on this "
                                    "build"])
            self.assertEqual((await self.client.get_workflow_handle(wid).describe()).status,
                             WorkflowExecutionStatus.RUNNING)
            logged.assert_not_called()
            self.release()
            self.assertEqual((await self.result(wid))["state"], "ok")


if __name__ == "__main__":
    unittest.main()
