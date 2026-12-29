"""The spend switch holds a flow run's agent steps, not the run (engine/workflows/flow.py, `flow_hold`): with it off a
run waits at its agent step, says so in its state, and goes on when the `spend_on` signal comes or, missing it, when
its recheck reads the switch on. The run limit (`flow_place`) holds a run before its first step that works, in every
workflow that goes on with it, the same durable way: it waits saying who holds the places, and goes on when the
`place_free` signal comes or its recheck finds one. The worktree is made before the first step that needs it, once, and a run whose
worktree can't be made ends failed. A time-skipping server and stand-in activities: only the workflow's own logic."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import unittest
import uuid
from unittest import mock

from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.client import WorkflowUpdateFailedError
from temporalio.exceptions import ActivityError, ApplicationError
from temporalio.worker import Worker

from factory_runtime.testing import time_skipping_env
from engine import attributes
from engine.models import (AnswerInput, Answered, FlowAnswerInput, FlowCheck, FlowHold, FlowInput, FlowNext, FlowRef,
                           FlowStart, FlowStepInput, FlowStepResult, PauseNote, RunPaths, StepInput, StepResult,
                           WaitFacts, build_wait_id)
from engine.worker import StepErrors
from engine.workflows.flow import PAUSABLE, STEP_ACTIVITIES, FlowWorkflow, is_lost
from factory_runtime.temporal.liveness import Liveness
from engine.settings import EngineSettings

PATHS = RunPaths(worktree="/w", branch="factory/b", log="/l", report="/r")
KEY = "acme/app/demo/task/T-1"  # the start's piece of work (models.flow_key)


class World:
    """One agent step, then done (or the steps of `plan`, in order); the spend switch as `on`."""

    def __init__(self, on: bool, client: object = None) -> None:
        self.on = on
        self.client = client  # set: the switch turns on, and the signal comes, while the first read is under way
        self.holds = 0
        self.agents: list[str] = []
        self.nexts = 0
        self.session = StepResult(ok=True)  # what the agent session answers
        self.behind = 0  # starts the engine's age refuses before it can read the repo
        self.starts = 0
        self.ends: list[FlowStepInput] = []  # how each agent step ended, as flow_end was told
        self.plan: list[FlowNext] = []  # what flow_next answers, in order; asks for the worktree as each one says
        self.prepare: StepResult | None = StepResult(ok=True)  # what making the worktree answers; None: it fails
        self.calls: list[str] = []  # the worktree's and the run's end's activities, in order
        self.problem = ""  # why the run failed, as flow_close was told
        self.free = True  # a run place is free
        self.places: list[str] = []  # the step before which each read of the run places came
        self.waits: list[WaitFacts] = []  # what flow_wait answers, in order (then the wait opens)
        self.waited: list[str] = []  # the step of each flow_wait
        self.cleaned: list[tuple[str, str]] = []  # each clean-up of the worktree and report, and the run it names
        self.gate: asyncio.Event | None = None  # set: flow_start, or the agent session, waits for it
        self.gated = "flow_start"  # which of the two waits for the gate
        self.reminded: list[int] = []  # the count each flow_remind was told (0: the read of the gap, no reminder yet)
        self.gap = 3600.0  # what flow_remind answers: the gap to the next reminder
        self.exec_waits = 0  # how many flow_exec calls say the script step waits for an event (then it is done)
        self.answer_lost = 0  # how many flow_answer calls write the answer, then lose their result (the worker gone)
        self.recorded: Answered | None = None  # the answer those wrote: the one every later call returns

    def activities(self) -> list:
        @activity.defn(name="flow_start")
        async def start(inp: FlowInput) -> FlowStart:
            if self.gate is not None and self.gated == "flow_start":
                await self.gate.wait()
            self.starts += 1
            if self.starts <= self.behind:
                return FlowStart(ok=False, behind=True, reason="the repo is ahead of this engine build",
                                 flow_key=KEY, wants="a build that reads the repo")
            return FlowStart(ok=True, run_id="run-1", paths=PATHS)

        @activity.defn(name="flow_next")
        async def nxt(inp: FlowStepInput) -> FlowNext:
            self.nexts += 1
            if self.plan:
                return self.plan[self.nexts - 1]
            if self.agents:
                return FlowNext(state="done", result="ok", paths=PATHS)
            return FlowNext(state="step", step="plan", kind="agent", how="subagent", prompt="/write-plan T-1",
                            paths=PATHS, code=True)

        @activity.defn(name="flow_hold")
        async def hold(inp: FlowStepInput) -> FlowHold:
            self.holds += 1
            if self.client is not None and self.holds == 1:  # read off; turned on and told before the read returns
                self.on = True
                await self.client.get_workflow_handle(activity.info().workflow_id).signal(  # type: ignore[attr-defined]
                    "spend_on")
                return FlowHold(go=False, held="spend", says="waits for the spend switch")
            return FlowHold(go=self.on, held="" if self.on else "spend",
                            says="" if self.on else "waits for the spend switch")

        @activity.defn(name="flow_place")
        async def place(inp: FlowStepInput) -> FlowHold:
            self.places.append(inp.step)
            return FlowHold(go=self.free, held="" if self.free else "place",
                            says="" if self.free else "waits for a run place: this project's 2 held by a, b")

        @activity.defn(name="run_agent_session")
        async def agent(inp: StepInput) -> StepResult:
            if self.gate is not None and self.gated == "agent":
                await self.gate.wait()
            self.agents.append(inp.prompt)
            return self.session

        @activity.defn(name="flow_check")
        async def check(inp: FlowStepInput) -> FlowCheck:  # no `after` check: passes at once
            return FlowCheck(ok=True)

        @activity.defn(name="flow_end")
        async def end(inp: FlowStepInput) -> FlowStepResult:
            self.ends.append(inp)
            return FlowStepResult(ok=inp.result == "ok")

        def ok(name: str):  # noqa: ANN202
            @activity.defn(name=name)
            async def done(inp: FlowStepInput) -> FlowStepResult:
                return FlowStepResult(ok=True)
            return done

        def step_ok(name: str):  # noqa: ANN202
            @activity.defn(name=name)
            async def done(inp: StepInput) -> StepResult:
                self.calls.append(name)
                self.cleaned.append((name, inp.run_id))
                return StepResult(ok=True)
            return done

        @activity.defn(name="prepare_worktree")
        async def prepare(inp: StepInput) -> StepResult:
            self.calls.append("prepare_worktree")
            if self.prepare is None:
                raise ApplicationError("the setup exited 1")
            return self.prepare

        @activity.defn(name="flow_close")
        async def close(inp: FlowStepInput) -> FlowStepResult:
            self.calls.append("flow_close")
            self.problem = inp.problem or self.problem
            return FlowStepResult(ok=True)

        @activity.defn(name="flow_wait")
        async def wait(inp: FlowStepInput) -> WaitFacts:
            self.waited.append(inp.step)
            return self.waits.pop(0) if self.waits else WaitFacts(kind="person", step=inp.step, attempt=inp.attempt,
                                                                  says=f"Approve {inp.step}", since="2026-12-01")

        @activity.defn(name="flow_answer")
        async def answer(inp: FlowAnswerInput) -> Answered:
            given = Answered(run_id=inp.run_id, step=inp.answer.step, outcome=inp.answer.outcome, who=inp.answer.who,
                             at="2026-12-01", update_id=inp.update_id)
            if self.answer_lost:  # written once (as flow.answer: the recorded answer is returned, never written twice)
                self.recorded = self.recorded or given
                self.answer_lost -= 1
                raise ApplicationError("the worker was lost after the write", non_retryable=True)
            return self.recorded or given

        @activity.defn(name="flow_exec")
        async def execute(inp: FlowStepInput) -> FlowStepResult:
            self.calls.append(inp.step)
            if self.exec_waits:
                self.exec_waits -= 1
                return FlowStepResult(ok=True, message="waits for lane.landed on pr 12",
                                      waits={"events": ["lane.landed"], "match": {"pr": "12"}})
            return FlowStepResult(ok=True)

        @activity.defn(name="flow_resume")
        async def resume(inp: FlowStepInput) -> FlowStepResult:
            self.calls.append("flow_resume")
            return FlowStepResult(ok=True)

        @activity.defn(name="flow_remind")
        async def remind(inp: FlowStepInput) -> float:
            self.reminded.append(inp.reminded)
            return self.gap

        return [start, nxt, hold, place, agent, ok("flow_begin"), check, end, close, prepare,
                wait, answer, step_ok("deliver_report"), step_ok("remove_worktree"), execute, remind, resume]


class FlowCase(unittest.IsolatedAsyncioTestCase):
    """A flow workflow on a time-skipping server with a `World`'s stand-ins (also test_flow_limits' budgets)."""

    more: tuple = ()  # workflows a case adds to the worker beside FlowWorkflow

    async def asyncSetUp(self):
        self.env = await time_skipping_env(search_attributes=attributes.KEYS)
        self.addAsyncCleanup(self.env.shutdown)

    def worker(self, world: World, queue: str) -> Worker:
        return Worker(self.env.client, task_queue=queue,
                      interceptors=[Liveness.of(EngineSettings())],  # as engine/worker.py
                      workflows=[FlowWorkflow, *self.more], activities=world.activities())

    async def start(self, world: World, **given: str):  # noqa: ANN201
        queue = f"flow-{uuid.uuid4().hex[:6]}"
        worker = self.worker(world, queue)
        await worker.__aenter__()
        self.addAsyncCleanup(worker.__aexit__, None, None, None)
        return await self.begin(queue, **given)

    async def begin(self, queue: str, **given: str):  # noqa: ANN201
        ref = FlowRef(repo="/repo", project_id="acme/app", process="demo")
        return await self.env.client.start_workflow(
            FlowWorkflow.run, FlowInput(ref=ref, target="task", subject="T-1", who="desk", **given),
            id=f"flow/acme/app/demo/task-T-1-{uuid.uuid4().hex[:4]}", task_queue=queue)

    async def waits_at(self, handle, step: str) -> None:  # noqa: ANN001
        """Until the run waits for a person at `step`, its workflow open (the status is the workflow's own state)."""
        for _ in range(100):
            if (await handle.query(FlowWorkflow.status))["state"] == f"waiting for {step}":
                return
            await self.env.sleep(1)
        self.fail(f"the run never waited at {step}")

    async def answer(self, handle, step: str) -> None:  # noqa: ANN001
        """A person's answer: the `answer` Update, under the wait's own id (ops.answer_update_id)."""
        await handle.execute_update("answer", AnswerInput(run_id="run-1", step=step, attempt=0, outcome="approved",
                                                          who="desk"),
                                    id=f"answer/run-1/{step}/0", result_type=Answered)

    def steps(self, *steps: tuple[str, str, bool]) -> list[FlowNext]:
        """Each (step, how, needs the worktree now), then the run's end."""
        return [*(FlowNext(state="step", step=s, kind="human" if how == "ask" else "agent", how=how, prompt=f"/{s}",
                           paths=PATHS, checkout=checkout, code=how != "ask") for s, how, checkout in steps),
                FlowNext(state="done", result="ok", paths=PATHS)]

    async def until(self, true, what: str) -> None:  # noqa: ANN001
        """Until `true()` holds, a second of the server's time at a time (the worker's activities run between)."""
        for _ in range(100):
            if true():
                return
            await self.env.sleep(1)
        self.fail(f"never: {what}")

    def person(self, **facts: object) -> WaitFacts:
        return WaitFacts(kind="person", step="approve", attempt=0, says="Approve the plan", since="2026-12-01",
                         **facts)  # type: ignore[arg-type]


class FlowHoldTest(FlowCase):
    async def held(self, handle, world: World) -> None:  # noqa: ANN001
        for _ in range(100):
            if world.holds and (await handle.query(FlowWorkflow.status))["state"].endswith("spend switch"):
                return
            await self.env.sleep(1)
        self.fail("the run never waited for the spend switch")

    async def test_a_run_waits_at_its_agent_step_and_the_signal_lets_it_go_on(self):
        world = World(on=False)
        handle = await self.start(world)
        await self.held(handle, world)
        self.assertEqual((await handle.query(FlowWorkflow.status))["state"], "plan: waits for the spend switch")
        self.assertEqual(world.agents, [])  # held: no session started
        world.on = True
        await handle.signal(FlowWorkflow.spend_switch_on)
        got = await handle.result()
        self.assertEqual((got.state, world.agents), ("ok", ["/write-plan T-1"]))
        self.assertEqual(world.holds, 2)  # read when the step came, and again when told

    async def test_an_agent_that_could_not_do_its_work_ends_its_step_failed_saying_why(self):
        world = World(on=True)
        world.session = StepResult(ok=False, message="the agent was refused 1 command it needed")
        handle = await self.start(world)
        await handle.result()
        self.assertEqual([(e.result, e.problem) for e in world.ends],
                         [("failed", "the agent was refused 1 command it needed")])

    async def test_a_held_run_reads_the_switch_again_only_when_told_never_by_a_timer(self):
        world = World(on=False)
        handle = await self.start(world)
        await self.held(handle, world)
        world.on = True  # turned on with no signal (the Desk was down): the upkeep pass tells it (ops.tell_waiters)
        await self.env.sleep(timedelta(days=30).total_seconds())
        self.assertEqual((world.holds, world.agents), (1, []))  # no time made it read the switch again
        await handle.signal(FlowWorkflow.spend_switch_on)
        got = await handle.result()
        self.assertEqual((got.state, world.holds, world.agents), ("ok", 2, ["/write-plan T-1"]))

    async def test_a_go_on_that_comes_while_the_switch_is_read_is_not_lost(self):
        world = World(on=False, client=self.env.client)
        with self.env.auto_time_skipping_disabled():  # no 30 minutes pass: only the signal can let it go on
            handle = await self.start(world)
            got = await asyncio.wait_for(handle.result(), timeout=60)
        self.assertEqual((got.state, world.holds, world.agents), ("ok", 2, ["/write-plan T-1"]))

    async def test_with_the_switch_on_a_run_goes_straight_through(self):
        world = World(on=True)
        got = await (await self.start(world)).result()
        self.assertEqual((got.state, world.holds, world.agents), ("ok", 1, ["/write-plan T-1"]))

    async def placing(self, handle, world: World) -> None:  # noqa: ANN001
        for _ in range(100):
            if world.places and "run place" in (await handle.query(FlowWorkflow.status))["state"]:
                return
            await self.env.sleep(1)
        self.fail("the run never waited for a run place")

    async def test_a_run_another_workflow_took_over_ends_here_and_moves_nothing(self):
        """A resume takes the run over in a workflow of its own (flow_resume): the next read of the one that drove it
        says so, and that one ends there, leaving the worktree and the run to the other."""
        world = World(on=True)
        world.plan = [FlowNext(state="step", step="verify", kind="script", how="ask", question="go on?", paths=PATHS),
                      FlowNext(state="moved", workflow="flow/acme/app/demo/run-1/verify-2")]
        world.waits = [WaitFacts(ok=False)]  # another workflow took the run over before this one waited
        got = await (await self.start(world)).result()
        self.assertEqual((got.state, world.nexts, world.waited, world.calls), ("moved", 2, ["verify"], []))
        self.assertIn("flow/acme/app/demo/run-1/verify-2", got.summary)

    async def test_its_clean_up_names_the_run_so_it_acts_only_while_the_run_is_this_workflow_s(self):
        world = World(on=True)
        got = await (await self.start(world)).result()
        self.assertEqual((got.state, world.cleaned), ("ok", [("deliver_report", "run-1"), ("remove_worktree", "run-1")]))

    async def test_an_agent_s_question_answered_before_its_wait_ends_this_workflow_there_too(self):
        world = World(on=True)
        world.plan = [FlowNext(state="step", step="plan", kind="agent", how="subagent", prompt="/write-plan T-1",
                               paths=PATHS, code=True), FlowNext(state="moved", workflow="flow/acme/app/demo/other")]
        world.session = StepResult(ok=True, status="blocked", question="which table?")
        world.waits = [WaitFacts(ok=False)]  # another workflow took the run over before this one waited
        got = await (await self.start(world)).result()
        self.assertEqual((got.state, world.nexts, world.waited, world.ends), ("moved", 2, ["plan"], []))

    async def test_a_start_with_no_free_place_waits_saying_who_holds_them_and_the_signal_lets_it_go_on(self):
        world = World(on=True)
        world.free = False
        handle = await self.start(world)
        await self.placing(handle, world)
        self.assertEqual((await handle.query(FlowWorkflow.status))["state"],
                         "waits for a run place: this project's 2 held by a, b")
        self.assertEqual((world.agents, world.holds), ([], 0))  # nothing works while it waits
        world.free = True
        await handle.signal(FlowWorkflow.a_place_is_free)
        got = await handle.result()
        self.assertEqual((got.state, world.agents, world.places), ("ok", ["/write-plan T-1"], ["plan", "plan"]))

    async def test_a_run_waiting_for_a_place_reads_again_only_when_told_never_by_a_timer(self):
        world = World(on=True)
        world.free = False
        handle = await self.start(world)
        await self.placing(handle, world)
        world.free = True  # a place came free and no signal said so: the upkeep pass tells it (ops.tell_waiters)
        await self.env.sleep(timedelta(days=30).total_seconds())
        self.assertEqual((len(world.places), world.agents), (1, []))  # no time made it read again
        await handle.signal(FlowWorkflow.a_place_is_free)
        got = await handle.result()
        self.assertEqual((got.state, world.agents), ("ok", ["/write-plan T-1"]))

    async def test_a_run_takes_its_place_before_the_worktree_and_again_when_an_answer_takes_it_on(self):
        world = World(on=True)
        world.plan = self.steps(("approve", "ask", False), ("plan", "subagent", True), ("ok", "ask", False),
                                ("build", "subagent", False))
        handle = await self.start(world)
        await self.waits_at(handle, "approve")
        self.assertEqual(world.places, [])  # it asked before it worked: no place taken
        await self.answer(handle, "approve")
        await self.waits_at(handle, "ok")
        self.assertEqual((world.places, world.calls), (["plan"], ["prepare_worktree"]))
        await self.answer(handle, "ok")
        got = await handle.result()
        self.assertEqual((got.state, world.places), ("ok", ["plan", "build"]))  # the answer takes one again

    async def test_a_run_whose_steps_never_wait_keeps_its_place_until_it_ends(self):
        """A place follows the run's state, as the machine's hold does (engine/awake.py): held from its first step with
        code until it waits on a person or an event, or ends. A step that merely needs no code gives nothing back, so
        no other run takes the place halfway and this one never waits for a place it just had."""
        world = World(on=True)
        world.plan = [*self.steps(("build", "subagent", True))[:-1],
                      FlowNext(state="step", step="name-in-pr", kind="script", how="exec", paths=PATHS),  # no code
                      *self.steps(("sync", "subagent", False))]
        got = await (await self.start(world)).result()
        self.assertEqual((got.state, world.places), ("ok", ["build"]))  # taken once, kept through the no-code step
        self.assertEqual(world.calls[:2], ["prepare_worktree", "name-in-pr"])

    async def test_the_worktree_is_made_once_before_the_step_that_needs_it_also_over_an_answer(self):
        world = World(on=True)
        world.plan = self.steps(("plan", "subagent", True), ("approve", "ask", False), ("build", "subagent", False))
        handle = await self.start(world)
        await self.waits_at(handle, "approve")
        self.assertEqual(world.calls, ["prepare_worktree"])
        await self.answer(handle, "approve")
        again = await handle.result()
        self.assertEqual((again.state, world.agents), ("ok", ["/plan", "/build"]))
        self.assertEqual(world.calls, ["prepare_worktree", "deliver_report", "remove_worktree", "flow_close"])

    async def test_a_run_whose_steps_never_need_the_worktree_has_none_made(self):
        world = World(on=True)
        world.plan = self.steps()
        self.assertEqual((await (await self.start(world)).result()).state, "ok")
        self.assertNotIn("prepare_worktree", world.calls)

    async def test_a_worktree_that_cannot_be_made_ends_the_run_failed_and_goes(self):
        for prepared, why in ((StepResult(ok=False, message="origin/main is gone"), "origin/main is gone"),
                              (None, "the setup exited 1")):  # refused, or raised: tried once either way
            with self.subTest(why=why):
                world = World(on=True)
                world.prepare = prepared
                world.plan = self.steps(("plan", "subagent", True))
                got = await (await self.start(world)).result()
                self.assertEqual((got.state, got.run_id, world.agents), ("failed", "run-1", []))
                self.assertIn(why, got.summary)
                self.assertIn(why, world.problem)
                self.assertEqual(world.calls, ["prepare_worktree", "remove_worktree", "flow_close"])  # one end

    async def test_a_start_the_engines_age_refuses_waits_for_the_new_build_with_no_timer_and_goes_on_when_told(self):
        world = World(on=True)
        world.behind = 2  # the start's read, and the waiter's own: both behind
        handle = await self.start(world)
        joined = await handle.result()  # the start hands its wait to the one waiter of its piece of work
        self.assertEqual(joined.state, "skipped")
        waiter = self.env.client.get_workflow_handle(build_wait_id(KEY))
        for _ in range(100):
            if (await waiter.query(FlowWorkflow.status))["state"] == "waiting: the engine is catching up with this repo":
                break
            await self.env.sleep(1)
        else:
            self.fail("the waiter never waited for a build that reads the repo")
        history = await waiter.fetch_history()  # no time ends the wait, nor reads again: the waiter set no timer
        self.assertEqual([e for e in history.events if e.HasField("timer_started_event_attributes")], [])
        self.assertEqual(world.starts, 2)
        await waiter.signal("build_current")  # the deploy made a new build current (ops.move_upkeep)
        for _ in range(100):  # the waiter goes on as new, then starts the run under the start's own id
            if world.starts == 3:
                break
            await self.env.sleep(1)
        else:
            self.fail(f"the woken waiter never started the run under the start's id ({world.starts} starts)")
        got = await self.env.client.get_workflow_handle_for(FlowWorkflow.run, handle.id).result()  # its id, run again
        self.assertEqual((got.state, world.starts, world.agents), ("ok", 3, ["/write-plan T-1"]))


    async def test_recorded_answers_once_the_start_is_in_the_run_log(self):
        """A face reads its own write: `recorded` returns once the workflow has written what it was told, and the
        workflow's own state decides when, not a face's timer (engine/recorded.py `confirmed`)."""
        world = World(on=True)
        world.gate = asyncio.Event()
        handle = await self.start(world)
        asked = asyncio.ensure_future(handle.execute_update(FlowWorkflow.recorded))
        await asyncio.sleep(1)
        self.assertEqual((asked.done(), world.starts), (False, 0))  # the start is not written yet: no answer
        world.gate.set()
        await asked
        self.assertEqual(world.starts, 1)
        await handle.result()

    async def test_recorded_answers_once_a_signal_the_run_waits_on_is_read(self):
        world = World(on=False)
        handle = await self.start(world)
        await self.held(handle, world)
        await handle.execute_update(FlowWorkflow.recorded)  # held, nothing told: written already
        self.assertEqual(world.holds, 1)
        world.on = True
        await handle.signal(FlowWorkflow.spend_switch_on)
        await handle.execute_update(FlowWorkflow.recorded)
        self.assertEqual(world.holds, 2)  # the switch was read again before the answer
        self.assertEqual((await handle.result()).state, "ok")

    async def test_recorded_does_not_wait_for_a_step_at_work(self):
        world = World(on=True)
        world.gate, world.gated = asyncio.Event(), "agent"
        handle = await self.start(world)
        await handle.execute_update(FlowWorkflow.recorded)  # the run is written; its agent works on: no wait for it
        self.assertEqual(world.agents, [])
        world.gate.set()
        self.assertEqual((await handle.result()).state, "ok")

    # ---- a coalesced flow's hand-off (test 31) ----------------------------------------------------------------------

    async def test_a_second_hand_off_of_the_same_run_starts_nothing_and_the_child_waits_on(self):
        """A coalesced flow's pass hands a run that waits to `<prefix>/<run>` (ABANDON); a second pass that reaches the
        same run's wait finds the child holding its fixed id and starts nothing: the one child waits on, answered once.
        No time passes but what the test sends (a waiting child has no timer to skip to)."""
        world = World(on=True)
        approve = self.steps(("approve", "ask", False))[0]
        world.plan = [approve, approve, approve, FlowNext(state="done", result="ok", paths=PATHS)]
        child_id = "flow/acme/app/demo/run-1"
        with self.env.auto_time_skipping_disabled():
            first = await self.start(world, coalesce=True)  # type: ignore[arg-type]
            handed = await first.result()  # the pass
            self.assertEqual((handed.state, handed.summary), ("waiting", f"the run waits in {child_id}"))
            child = self.env.client.get_workflow_handle_for(FlowWorkflow.run, child_id)
            await self.waits_at(child, "approve")  # its child
            held = (await child.describe()).run_id
            ref = FlowRef(repo="/repo", project_id="acme/app", process="demo")
            again = await self.env.client.start_workflow(  # the flow's pass, run again on the same run
                FlowWorkflow.run, FlowInput(ref=ref, target="task", subject="T-1", who="desk", coalesce=True,
                                            trigger="resume", run_id="run-1"),
                id=f"flow/acme/app/demo/one-{uuid.uuid4().hex[:4]}", task_queue=(await first.describe()).task_queue)
            second = await again.result()
            self.assertEqual((second.state, second.summary), ("waiting", f"the run waits in {child_id}"))
            self.assertEqual((await child.describe()).run_id, held)  # the second hand-off started nothing
            self.assertEqual((await child.query(FlowWorkflow.status))["state"], "waiting for approve")  # it waits on
            await self.answer(child, "approve")
            self.assertEqual((await child.result()).state, "ok")
            self.assertEqual(world.nexts, 4)  # the pass, the child, the pass again, the child once answered

    # ---- every kind of wait is found in Temporal's tools (test 10) ------------------------------------------------

    async def wait_shown(self, handle, kind: str) -> None:  # noqa: ANN001
        """Until FactoryWait and the `status` Query both say `kind` (the run log's copy, for Temporal's own tools)."""
        for _ in range(100):
            shown = (await handle.describe()).typed_search_attributes.get(attributes.WAIT)
            if shown == kind and (await handle.query(FlowWorkflow.status))["wait"] == kind:
                return
            await self.env.sleep(1)
        self.fail(f"FactoryWait never said {kind}")

    async def gone_on(self, handle) -> None:  # noqa: ANN001
        self.assertEqual((await handle.result()).state, "ok")
        self.assertIsNone((await handle.describe()).typed_search_attributes.get(attributes.WAIT))  # unset once it moved on

    async def test_every_kind_of_wait_sets_factorywait_and_the_status_and_unsets_both_once_it_moves_on(self):
        with self.subTest("spend"):
            world = World(on=False)
            handle = await self.start(world)
            await self.wait_shown(handle, "spend")
            world.on = True
            await handle.signal(FlowWorkflow.spend_switch_on)
            await self.gone_on(handle)
        with self.subTest("place"):
            world = World(on=True)
            world.free = False
            handle = await self.start(world)
            await self.wait_shown(handle, "place")
            world.free = True
            await handle.signal(FlowWorkflow.a_place_is_free)
            await self.gone_on(handle)
        with self.subTest("event"):
            world = World(on=True)
            world.plan = [FlowNext(state="step", step="watch", kind="script", how="exec", prompt="", paths=PATHS),
                          FlowNext(state="done", result="ok", paths=PATHS)]
            world.exec_waits = 2  # read, read once more now that it is recorded, then the event wakes it
            handle = await self.start(world)
            await self.wait_shown(handle, "event")
            self.assertEqual((await handle.query(FlowWorkflow.status))["waits_for"], "waits for lane.landed on pr 12")
            await handle.signal(FlowWorkflow.an_event_came, {"name": "lane.landed"})
            await self.gone_on(handle)
        with self.subTest("person"):
            world = World(on=True)
            world.plan = self.steps(("approve", "ask", False))
            handle = await self.start(world)
            await self.wait_shown(handle, "person")
            await self.answer(handle, "approve")
            await self.gone_on(handle)
        with self.subTest("build"):
            world = World(on=True)
            world.behind = 2
            handle = await self.start(world)
            self.assertEqual((await handle.result()).state, "skipped")  # handed to the one waiter of its work
            waiter = self.env.client.get_workflow_handle(build_wait_id(KEY))
            await self.wait_shown(waiter, "build")
            await waiter.signal("build_current")
            for _ in range(100):  # the waiter goes on as new and starts the run under the start's own id
                if world.starts == 3:
                    break
                await self.env.sleep(1)
            else:
                self.fail("the woken waiter never started the run")
            got = await self.env.client.get_workflow_handle_for(FlowWorkflow.run, handle.id).result()
            self.assertEqual(got.state, "ok")
            self.assertIsNone((await waiter.describe()).typed_search_attributes.get(attributes.WAIT))

    # ---- reminders of a wait for a person: durable timers, run on a time-skipping server ---------------------------

    async def test_a_wait_for_a_person_is_reminded_once_each_time_its_gap_passes(self):
        world = World(on=True)
        world.plan = self.steps(("approve", "ask", False))
        world.waits = [self.person(remind_after=world.gap)]
        handle = await self.start(world)
        await self.waits_at(handle, "approve")
        self.assertEqual(world.reminded, [])  # no reminder before the gap
        await self.env.sleep(world.gap)
        await self.until(lambda: world.reminded == [1], "the first reminder")
        await self.env.sleep(world.gap / 2)
        self.assertEqual(world.reminded, [1])  # counted once: the next comes a whole gap later
        await self.answer(handle, "approve")
        self.assertEqual((await handle.result()).state, "ok")
        self.assertEqual(world.reminded, [1])

    async def test_a_reminder_count_goes_on_in_the_new_execution_a_move_makes(self):
        """The count is the run log's (WaitFacts.reminded): the execution a move starts reads it and goes on counting,
        with the gap the facts give, so no reminder is sent twice and none is lost to the move."""
        world = World(on=True)
        world.plan = [*self.steps(("approve", "ask", False))[:1], *self.steps(("approve", "ask", False))]
        world.waits = [self.person(remind_after=world.gap), self.person(reminded=1, remind_after=world.gap / 2)]
        handle = await self.start(world)
        await self.waits_at(handle, "approve")
        await self.env.sleep(world.gap)
        await self.until(lambda: world.reminded == [1], "the first reminder")
        await handle.signal(FlowWorkflow.a_new_build_is_current)  # a deploy: the waiting run goes on as new
        await self.until(lambda: world.waited == ["approve", "approve"], "the new execution to open the wait again")
        await self.env.sleep(world.gap / 2)
        await self.until(lambda: world.reminded == [1, 2], "the second reminder, in the new execution")
        await self.answer(handle, "approve")
        self.assertEqual((await handle.result()).state, "ok")  # the result follows the run into its new execution
        self.assertEqual(world.reminded, [1, 2])

    async def test_an_answer_whose_result_is_lost_once_is_taken_by_the_try_once_more(self):
        """781's test 6: the answer is written and its result lost (the worker gone): the Update's one more try reads
        the recorded answer, so the first click is taken and the run goes on; nothing is written twice."""
        world = World(on=True)
        world.plan = self.steps(("approve", "ask", False))
        world.answer_lost = 1
        handle = await self.start(world)
        await self.waits_at(handle, "approve")
        await self.answer(handle, "approve")
        self.assertEqual((await handle.result()).state, "ok")
        self.assertEqual(world.recorded.update_id, "answer/run-1/approve/0")  # type: ignore[union-attr]

    async def test_an_answer_whose_result_is_lost_twice_fails_moves_the_run_and_the_next_click_closes_the_wait(self):
        """781's test 6: lost on both tries, the Update fails as a failure (never a silent success) and the run goes
        on as new; the next click, the same Update id, reaches the new execution and closes the wait on the recorded
        answer: the wait is never left stuck."""
        world = World(on=True)
        world.plan = [*self.steps(("approve", "ask", False))[:1], *self.steps(("approve", "ask", False))]
        world.answer_lost = 2
        handle = await self.start(world)
        await self.waits_at(handle, "approve")
        with self.assertRaisesRegex(WorkflowUpdateFailedError, "Workflow update failed"):
            await self.answer(handle, "approve")
        await self.until(lambda: world.waited == ["approve", "approve"], "the new execution to open the wait again")
        with self.env.auto_time_skipping_disabled():
            await self.answer(handle, "approve")  # the next click
            self.assertEqual((await handle.result()).state, "ok")
        self.assertEqual(world.recorded.outcome, "approved")  # type: ignore[union-attr]

    async def test_a_pauses_reminder_runs_while_it_stands_and_stops_at_the_unpause(self):
        world = World(on=False)  # held at the spend switch: no step at work, only the pause's timer runs
        handle = await self.start(world)
        await self.held(handle, world)
        await handle.signal(FlowWorkflow.step_paused, PauseNote(step="plan", says="Paused from the Desk"))
        await self.until(lambda: world.reminded == [0], "the read of the pause's gap")
        await self.env.sleep(world.gap)
        await self.until(lambda: world.reminded == [0, 1], "the pause's first reminder")
        await handle.signal(FlowWorkflow.step_unpaused, PauseNote(step="plan"))
        await self.env.sleep(world.gap * 3)
        self.assertEqual(world.reminded, [0, 1])  # cancelled at the unpause: no reminder after it
        history = await handle.fetch_history()
        self.assertTrue([e for e in history.events if e.HasField("timer_canceled_event_attributes")])
        world.on = True
        await handle.signal(FlowWorkflow.spend_switch_on)
        self.assertEqual((await handle.result()).state, "ok")


@workflow.defn(name="StepErrorsProbe", sandboxed=False)
class StepErrorsProbe:
    """One activity by name, under the retry policy the flow gives it: a step's PAUSABLE, else a retry of its own."""

    @workflow.run
    async def run(self, name: str) -> dict:
        policy = PAUSABLE if name in STEP_ACTIVITIES else RetryPolicy(maximum_attempts=3,
                                                                      initial_interval=timedelta(seconds=1))
        try:
            await workflow.execute_activity(name, name, start_to_close_timeout=timedelta(minutes=1),
                                            retry_policy=policy)
        except ActivityError as e:
            cause = e.cause
            assert isinstance(cause, ApplicationError)
            return {"type": cause.type, "message": cause.message, "lost": is_lost(e)}
        return {"type": "", "message": "", "lost": False}


class StepErrorsTest(unittest.IsolatedAsyncioTestCase):
    """The worker's StepErrors: a step activity's failure ends the step once, with its own type and message, never
    retried into a false `Lost`; an activity that is not a step keeps the retry its caller gave it."""

    async def test_a_step_that_raises_is_tried_once_with_its_cause_and_another_activity_keeps_its_retry(self):
        env = await time_skipping_env(search_attributes=attributes.KEYS)
        self.addAsyncCleanup(env.shutdown)
        calls: list[str] = []

        @activity.defn(name="run_agent_session")
        async def session(name: str) -> None:
            calls.append(name)
            raise RuntimeError("the agent's client broke")

        @activity.defn(name="flow_exec")
        async def execute(name: str) -> None:
            calls.append(name)
            raise ApplicationError("the commands could not start", type="Spawn")  # retryable as raised

        @activity.defn(name="flow_check")
        async def check(name: str) -> None:
            calls.append(name)
            if calls.count(name) < 3:
                raise RuntimeError("not yet")

        queue = f"steps-{uuid.uuid4().hex[:6]}"
        async with Worker(env.client, task_queue=queue, workflows=[StepErrorsProbe],
                          activities=[session, execute, check],
                          interceptors=[Liveness.of(EngineSettings()), StepErrors()]):  # as engine/worker.py
            got = {}
            for name in ("run_agent_session", "flow_exec", "flow_check"):
                handle = await env.client.start_workflow(StepErrorsProbe.run, name, id=f"probe-{name}-{queue}",
                                                         task_queue=queue)
                got[name] = await handle.result()
                history = await handle.fetch_history()
                started = [e.activity_task_started_event_attributes.attempt for e in history.events
                           if e.HasField("activity_task_started_event_attributes")]
                self.assertEqual(started, [calls.count(name)], name)  # the attempt the server ended it on
        self.assertEqual(got["run_agent_session"],
                         {"type": "RuntimeError", "message": "the agent's client broke", "lost": False})
        self.assertEqual(got["flow_exec"],
                         {"type": "Spawn", "message": "the commands could not start", "lost": False})
        self.assertEqual(got["flow_check"], {"type": "", "message": "", "lost": False})
        self.assertEqual([calls.count(n) for n in ("run_agent_session", "flow_exec", "flow_check")], [1, 1, 3])

    async def test_a_pause_guard_that_fails_ends_the_step_once_and_is_never_retried(self):
        """What bounds PAUSABLE when the guard itself fails: PAUSABLE retries every error but `Lost`, and the guard
        (steppause.after_pause) raises nothing else by design, but a guard that broke would raise its own error. The
        worker's StepErrors makes every error of a step activity but `Paused` non-retryable before the server sees
        it, so the broken guard ends the step on its first attempt with its own cause, and no paid session starts."""
        from engine.activities import steppause

        env = await time_skipping_env(search_attributes=attributes.KEYS)
        self.addAsyncCleanup(env.shutdown)
        started: list[int] = []

        async def broken(run_id: str, step: str) -> bool:
            raise RuntimeError("the pause guard could not read its attempt")

        @activity.defn(name="run_agent_session")
        async def session(name: str) -> None:
            await steppause.after_pause("r-1", "work")  # the guard, first, as every step activity
            started.append(activity.info().attempt)  # the paid session would start here

        queue = f"guard-{uuid.uuid4().hex[:6]}"
        with mock.patch.object(steppause, "after_pause", broken):
            async with Worker(env.client, task_queue=queue, workflows=[StepErrorsProbe], activities=[session],
                              interceptors=[Liveness.of(EngineSettings()), StepErrors()]):  # as engine/worker.py
                handle = await env.client.start_workflow(StepErrorsProbe.run, "run_agent_session",
                                                         id=f"probe-guard-{queue}", task_queue=queue)
                got = await handle.result()
                history = await handle.fetch_history()
        attempts = [e.activity_task_started_event_attributes.attempt for e in history.events
                    if e.HasField("activity_task_started_event_attributes")]
        self.assertEqual(attempts, [1])  # the server ended it on its first attempt: no retry
        self.assertEqual(got, {"type": "RuntimeError", "message": "the pause guard could not read its attempt",
                               "lost": False})
        self.assertEqual(started, [])  # no session started


if __name__ == "__main__":
    unittest.main()
