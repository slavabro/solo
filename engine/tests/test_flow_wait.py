"""A run waits open in Temporal, its answer is one Update, and a person pauses its running step (#789).

Real workflows on a local Temporal server (`local_env`, the pinned server's own build), the real worker and flow
activities, and a stand-in agent: what each test waits for is an event (an activity's end or beat, `worker_fixture`'s
`Ends`; a workflow's close), never a duration."""

from __future__ import annotations

import asyncio
import json
import unittest
from pathlib import Path
from typing import Any, get_args

from google.protobuf import json_format
from temporalio.api.common.v1 import Payloads
from temporalio.client import WorkflowHistory
from temporalio.worker import Replayer

from factory_runtime.temporal import build_workflow_runner, data_converter
from factory_runtime.temporal.liveness import Liveness
from engine.models import FlowInput
from engine.settings import EngineSettings
from engine.worker import PASSTHROUGH
from engine.workflows.flow import FlowWorkflow

from temporalio.api.enums.v1 import EventType, PendingActivityState
from temporalio.client import WorkflowExecutionStatus

from engine import attributes, ops
from engine.factory import flow as factory_flow
from engine.factory import runlog
from tests.repo_fixture import git
from tests.test_flow_engine import AGENT, EngineCase, make_flow_repo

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


class Pauses(EngineCase):
    """Temporal's Activity pause, from a face, on a step whose stand-in session works until released. Its beat comes
    every 0.8 of the heartbeat bound (liveness.every): a short bound here, so a pause lands at the next beat soon."""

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
        async with self.worker:
            await self.current()
            wid, run_id = await self.working()
            await ops.pause_run(self.client, self.settings, run_id, "cli")
            await ops.unpause_run(self.client, self.settings, run_id, "cli")  # both before the next beat
            self.assertIsNone(runlog.paused(runlog.get(run_id)))
            self.release()
            done = await self.result(wid)
            self.assertEqual(done["state"], "ok")
            self.assertEqual([(s.step, s.attempt, s.result) for s in runlog.get(run_id).steps], [("work", 1, "ok")])

    async def test_a_pause_with_no_running_step_or_of_an_ended_run_is_refused_and_changes_nothing(self):
        async with self.worker:
            await self.current()
            first = await self.result(await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task",
                                                         "T-1"))
            waiting = first["run_id"]  # at a person's decision: no step runs
            with self.assertRaisesRegex(ops.OpError, "not running a step"):
                await ops.pause_run(self.client, self.settings, waiting, "cli")
            self.assertIsNone(runlog.paused(runlog.get(waiting)))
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
            self.assertIn("its mark is cleared", said["cleared"])
            self.assertIsNone(runlog.paused(runlog.get(run_id)))
            self.release()
            self.assertEqual((await self.result(wid))["state"], "ok")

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


if __name__ == "__main__":
    unittest.main()
