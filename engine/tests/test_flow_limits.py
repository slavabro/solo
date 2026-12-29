"""The limits of an open wait: a run on an old build is answered there, and an answer for a run whose worker is down is
refused with the reason, sending nothing (781's tests 15 and 16, as #789 builds them); a start behind the repo is one
waiter that starts the run on the new build (test 35); a held support signal is woken on the new build (test 39);
781's budgets (tests 17 to 21): a laptop that sleeps, history and timers bounded over days, a wait that costs nothing,
the answer's Update path against a bare workflow, and no silent fallback.

Real workflows on a local Temporal server, the engine's real worker (two builds where a test needs them) and its flow
activities; the budgets of time on a time-skipping server with a `World`'s stand-ins (test_flow_hold), as 781 says.
Each wait is on an event, never on a duration."""

from __future__ import annotations

import asyncio
import collections
import threading
import time
import unittest
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest import mock

from temporalio import activity, workflow
from temporalio.api.enums.v1 import EventType
from temporalio.client import WorkflowExecutionStatus
from temporalio.worker import Worker
from temporalio.worker._workflow_instance import _WorkflowInstanceImpl

from engine import attributes, ops
from engine.activities import flows as flow_acts
from engine.activities import support as support_acts
from engine.factory import runlog
from engine.models import (BEHIND, AnswerInput, Answered, FlowAnswerInput, FlowInput, FlowNext, FlowRef, FlowStepInput,
                           SignalInput, build_wait_id, flow_key)
from engine.settings import TASK_QUEUE
from engine.worker import make_worker
from engine.workflows.flow import FlowWorkflow
from engine.workflows.support import SupportSignal
from factory_runtime.temporal.liveness import Liveness
from engine.settings import EngineSettings
from tests.test_flow_engine import EngineCase
from tests.test_flow_hold import FlowCase, World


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


class StartBehindTheRepo(EngineCase):
    """Test 35 on two builds: build A cannot read the repo (a key it predates: the stand-in for a repo ahead of it, as
    `install.newer_reads` tells), so two starts of the same work sent together become the one `build-wait/<key>`
    waiter (a fixed id Temporal deduplicates: no visibility read, no lock, no record of its own), shown as FactoryWait
    `build`. Build B reads it: `move_upkeep` tells the waiter, which goes on as new on B and starts the run under the
    start's own id, freeing `build-wait/<key>`."""

    async def test_two_starts_behind_the_repo_make_one_waiter_that_starts_the_run_on_the_new_build(self):
        ahead = threading.Event()
        ahead.set()
        real = flow_acts.merged

        def merged(*a: Any, **kw: Any) -> Any:  # noqa: ANN401
            if ahead.is_set():
                raise RuntimeError("a key this build predates")
            return real(*a, **kw)

        ref = FlowRef(repo=str(self.repo), project_id="local/demo", process="demo")
        inp = FlowInput(ref=ref, target="task", subject="T-1", who="cli", person=True, trigger="manual")
        starts = [f"{ref.workflow_prefix}/manual-{n}" for n in (1, 2)]  # two starts of one piece of work, at once
        waiter = build_wait_id(flow_key("local/demo", "demo", "task", "T-1"))
        with mock.patch.object(flow_acts, "merged", merged), \
                mock.patch.object(flow_acts.install, "newer_reads", side_effect=lambda *a: ahead.is_set()):
            async with self.worker:
                await self.current()
                handles = await asyncio.gather(*(self.client.start_workflow(
                    FlowWorkflow.run, inp, id=i, task_queue=TASK_QUEUE, search_attributes=attributes.at_start(inp))
                    for i in starts))
                for handle in handles:  # each hands its wait to the one waiter, or joins it
                    got = await handle.result()
                    self.assertEqual(got.state, "skipped")
                    self.assertIn(waiter, got.summary)
                held = self.client.get_workflow_handle(waiter)

                async def shown() -> bool:
                    return (await held.describe()).typed_search_attributes.get(attributes.WAIT) == "build"
                await self.until(shown, "the waiter to wait for the build")
                self.assertEqual(len([w async for w in self.client.list_workflows(f"WorkflowId = '{waiter}'")]), 1)
                self.assertEqual(runlog.open_runs(), [])  # no run is made while the repo cannot be read
                old, self.build = self.build, f"test-{uuid.uuid4().hex[:8]}"
                ahead.clear()  # build B reads the repo
                async with make_worker(self.client, self.settings, build=self.build, interceptors=[self.ends]):
                    await self.current()
                    told = await ops.move_upkeep(self.client)
                    self.assertTrue(any(waiter in line for line in told), told)
                    run = await self.ends.until(lambda: next((r for r in runlog.open_runs() if r.workflow in starts),
                                                             None), "the run to start under a start's own id",
                                                self.settings.heartbeat_timeout_seconds)
                    first = await self.result(run.workflow)
                    self.assertEqual((first["state"], first["step"]), ("waiting", "approve"))
                    described = await self.client.get_workflow_handle(run.workflow).describe()
                    self.assertEqual(
                        described.raw_description.workflow_execution_info.versioning_info.deployment_version.build_id,
                        self.build)  # it runs on the new build
                    self.assertEqual((await held.describe()).status, WorkflowExecutionStatus.COMPLETED)  # freed
                    await ops.answer_flow(self.client, self.settings, run.id, "approve", "approved", ticked=True)
                    self.assertEqual((await self.result(run.workflow))["state"], "ok")
        self.assertNotEqual(old, self.build)
        self.assertFalse((Path(__file__).parents[1] / "engine" / "behind.py").exists())


class SignalBehindTheRepo(EngineCase):
    """Test 39 on two builds: a support signal that build A cannot read (`support_take` says `behind`) is held in its
    own workflow, shown as FactoryWait `build`, with no record and no `behind.py`; `move_upkeep` tells it once build B
    is current, and it goes on as new on B, where the signal is taken and the cases are looked at."""

    async def test_a_held_support_signal_is_woken_on_the_new_build_without_a_record_of_its_own(self):
        ahead = threading.Event()
        ahead.set()
        real = support_acts.config.load_committed

        def load_committed(*a: Any, **kw: Any) -> Any:  # noqa: ANN401
            if ahead.is_set():
                raise RuntimeError("a key this build predates")
            return real(*a, **kw)

        sid = f"support-signal/local-demo/{uuid.uuid4().hex[:8]}"
        inp = SignalInput(repo=str(self.repo), project="local/demo", event="ci.failed", data={}, id=sid,
                          at="2026-12-29T10:00:00+00:00")
        state = Path(self.settings.state)

        def kept() -> list[str]:  # every file the engine's state holds: a record of the wait would be one
            return sorted(str(p.relative_to(state)) for p in state.rglob("*")) if state.exists() else []
        with mock.patch.object(support_acts.config, "load_committed", load_committed), \
                mock.patch.object(support_acts.install, "newer_reads", side_effect=lambda *a: ahead.is_set()):
            async with self.worker:
                await self.current()
                before = kept()
                held = await self.client.start_workflow(SupportSignal.run, inp, id=sid, task_queue=TASK_QUEUE)

                async def shown() -> bool:
                    return (await held.describe()).typed_search_attributes.get(attributes.WAIT) == "build"
                await self.until(shown, "the signal to wait for the build")
                self.assertEqual(kept(), before)  # held with no record of its own: its open workflow is the record
                self.assertEqual(runlog.recent(project="local/demo"), [])  # and no run of the run log
                old, self.build = self.build, f"test-{uuid.uuid4().hex[:8]}"
                ahead.clear()  # build B reads the repo
                async with make_worker(self.client, self.settings, build=self.build, interceptors=[self.ends]):
                    await self.current()
                    told = await ops.move_upkeep(self.client)
                    self.assertTrue(any(sid in line for line in told), told)
                    woken = self.client.get_workflow_handle(sid)
                    said = await woken.result()
                    self.assertEqual(said, "not a signal here")  # taken on B: support_take read the repo (no
                    # `[support]` in it, so nothing to record), never `behind` again
                    history = await woken.fetch_history()  # the run on B: it took the signal, then looked at the cases
                    ran = [e.activity_task_scheduled_event_attributes.activity_type.name for e in history.events
                           if e.HasField("activity_task_scheduled_event_attributes")]
                    self.assertEqual(ran, ["support_take", "support_sweep"])
                    described = await self.client.get_workflow_handle(sid).describe()
                    self.assertEqual(
                        described.raw_description.workflow_execution_info.versioning_info.deployment_version.build_id,
                        self.build)  # it ended on the new build
                    self.assertIsNone(described.typed_search_attributes.get(attributes.WAIT))
        self.assertNotEqual(old, self.build)
        self.assertFalse((Path(__file__).parents[1] / "engine" / "behind.py").exists())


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


@workflow.defn(name="BareAnswer", sandboxed=False)
class BareAnswer:
    """781's test 20's yardstick: a workflow that only takes an `answer` Update through the same `flow_answer`."""

    def __init__(self) -> None:
        self.done = False

    @workflow.run
    async def run(self) -> None:
        await workflow.wait_condition(lambda: self.done)

    @workflow.update(name="answer")
    async def answer(self, inp: AnswerInput) -> Answered:
        update = workflow.current_update_info()
        assert update is not None
        got: Answered = await workflow.execute_activity(
            "flow_answer", FlowAnswerInput(ref=FlowRef(repo="/repo", project_id="acme/app", process="demo"),
                                           run_id=inp.run_id, update_id=update.id, answer=inp),
            result_type=Answered, start_to_close_timeout=timedelta(minutes=1))
        self.done = True
        return got


def kinds(events: Any) -> list[int]:  # noqa: ANN401
    return [e.event_type for e in events]


TASK = {EventType.EVENT_TYPE_WORKFLOW_TASK_SCHEDULED, EventType.EVENT_TYPE_WORKFLOW_TASK_STARTED,
        EventType.EVENT_TYPE_WORKFLOW_TASK_COMPLETED}


def work(events: list[int]) -> list[int]:
    """A history's kinds less its workflow tasks: what the run did, whichever tasks it was done in."""
    return [k for k in events if k not in TASK]


def timers_open_at_once(events: Any) -> int:  # noqa: ANN401
    """The most timers open together over a history (started, less fired or cancelled)."""
    most = now = 0
    for kind in kinds(events):
        if kind == EventType.EVENT_TYPE_TIMER_STARTED:
            now += 1
        elif kind in (EventType.EVENT_TYPE_TIMER_FIRED, EventType.EVENT_TYPE_TIMER_CANCELED):
            now -= 1
        most = max(most, now)
    return most


class Budgets(FlowCase):
    """781's tests 17 to 20 on a time-skipping server: durable timers over days of the server's time, in seconds."""

    more = (BareAnswer,)

    async def quiet(self, handle) -> list:  # noqa: ANN001
        """The run's current history once its workflow task has ended on a new timer (the next reminder's)."""
        for _ in range(100):
            events = list((await handle.fetch_history()).events)
            if events and events[-1].event_type == EventType.EVENT_TYPE_TIMER_STARTED:
                return events
            await self.env.sleep(1)
        self.fail("the run never went back to its timer")

    async def test_a_laptop_that_sleeps_past_its_gap_gets_one_reminder_then_the_next_gap_counts_from_it(self):
        """781's test 17: the worker is down (the laptop asleep) when the reminder is due. The server fires the one
        timer and holds the run's task for a worker, so however long the sleep, the history has one due timer: on
        waking, one reminder, not one per gap slept, and the next timer is a whole gap from it. (The time-skipping
        server stops its clock at a task no worker takes, as a sleeping laptop's would: the sleep ends at the timer.)"""
        world = World(on=True)
        world.plan = self.steps(("approve", "ask", False))
        world.waits = [self.person(remind_after=world.gap)]
        queue = f"flow-{uuid.uuid4().hex[:6]}"
        asleep = Worker(self.env.client, task_queue=queue, interceptors=[Liveness.of(EngineSettings())],
                        workflows=[FlowWorkflow], activities=world.activities(),
                        max_cached_workflows=0)  # no sticky queue: the task it leaves goes to whichever worker wakes
        async with asleep:
            handle = await self.begin(queue)
            await self.waits_at(handle, "approve")
        await self.env.sleep(world.gap)  # asleep: the timer comes due with no worker to run it
        self.assertEqual(world.reminded, [])
        fired = [e for e in (await handle.fetch_history()).events if e.event_type == EventType.EVENT_TYPE_TIMER_FIRED]
        self.assertEqual(len(fired), 1)  # one due timer, held for the worker
        async with self.worker(world, queue):  # awake
            await self.until(lambda: world.reminded == [1], "the one reminder on waking")
            events = await self.quiet(handle)
            started = [e.timer_started_event_attributes.start_to_fire_timeout.ToTimedelta().total_seconds()
                       for e in events if e.event_type == EventType.EVENT_TYPE_TIMER_STARTED]
            self.assertEqual(started[-1], world.gap)  # the next counts from the reminder
            await self.env.sleep(world.gap / 2)
            self.assertEqual(world.reminded, [1])
            await self.env.sleep(world.gap / 2)
            await self.until(lambda: world.reminded == [1, 2], "the next reminder, a gap after the first")
            await self.answer(handle, "approve")
            self.assertEqual((await handle.result()).state, "ok")
        self.assertEqual(world.reminded, [1, 2])

    async def test_sixty_days_of_daily_reminders_keep_history_and_timers_bounded_and_move_when_suggested(self):
        """781's test 18: one reminder a day for 60 days: each costs the same events, the history stays far under
        Temporal's 10,240-event warning, one timer is open at a time, and the run goes on as new when the server
        suggests it (made to on day 30: the flag is the server's, read where the workflow reads it), counting on."""
        world = World(on=True)
        world.gap = 86400.0
        world.plan = [*self.steps(("approve", "ask", False))[:1], *self.steps(("approve", "ask", False))]
        world.waits = [self.person(remind_after=world.gap), self.person(reminded=30, remind_after=world.gap)]
        suggest = threading.Event()
        real = _WorkflowInstanceImpl.workflow_is_continue_as_new_suggested

        def suggested(instance: _WorkflowInstanceImpl) -> bool:
            if suggest.is_set():
                suggest.clear()  # once: the new execution starts with a short history
                return True
            return real(instance)

        handle = await self.start(world)
        await self.waits_at(handle, "approve")
        lengths: dict[str, list[int]] = collections.defaultdict(list)
        most = 0
        with mock.patch.object(_WorkflowInstanceImpl, "workflow_is_continue_as_new_suggested", suggested):
            for day in range(1, 61):
                if day == 30:
                    suggest.set()
                await self.env.sleep(world.gap)
                await self.until(lambda: len(world.reminded) == day, f"day {day}'s reminder")
                events = await self.quiet(handle)
                execution = (await handle.describe()).run_id or ""
                lengths[execution].append(len(events))
                most = max(most, len(events))
                self.assertLessEqual(timers_open_at_once(events), 1)
        self.assertEqual(len(lengths), 2, "moved once, when suggested")
        self.assertEqual(world.reminded, list(range(1, 61)))  # counted on in the new execution, none twice
        for execution, seen in lengths.items():
            self.assertEqual(len({b - a for a, b in zip(seen, seen[1:])}), 1, (execution, seen))  # the same per reminder
        self.assertLess(most, 10240 // 10)
        await self.answer(handle, "approve")
        self.assertEqual((await handle.result()).state, "ok")

    async def test_a_wait_with_reminders_off_costs_nothing_over_days_or_with_many_runs(self):
        """781's test 19: with no reminder the history of a waiting run is the same after a day and after 30 (no
        workflow task between), and 1 or 25 waiting runs cost the same events each. (The reconcile report's count
        against the run log is `test_upkeep`'s, on a real run log.)"""
        plans: dict[str, int] = collections.defaultdict(int)
        world = World(on=True)
        plan = self.steps(("approve", "ask", False))

        @activity.defn(name="flow_next")
        async def per_run(inp: FlowStepInput) -> FlowNext:  # each run its own plan (the World's is one run's)
            plans[activity.info().workflow_id] += 1
            return plan[plans[activity.info().workflow_id] - 1]

        acts = [a for a in world.activities() if getattr(a, "__temporal_activity_definition").name != "flow_next"]
        queue = f"flow-{uuid.uuid4().hex[:6]}"
        async with Worker(self.env.client, task_queue=queue, interceptors=[Liveness.of(EngineSettings())],
                          workflows=[FlowWorkflow], activities=[*acts, per_run]):
            one = await self.begin(queue)
            await self.waits_at(one, "approve")
            await self.env.sleep(86400)
            day1 = kinds((await one.fetch_history()).events)
            await self.env.sleep(86400 * 29)
            self.assertEqual(kinds((await one.fetch_history()).events), day1)  # nothing happened in 29 days
            many = await asyncio.gather(*(self.begin(queue) for _ in range(25)))
            for handle in many:
                await self.waits_at(handle, "approve")
            for handle in many:  # the same work each; how many workflow tasks carried it is the poller's timing
                self.assertEqual(work(kinds((await handle.fetch_history()).events)), work(day1))
            with self.env.auto_time_skipping_disabled():  # the answers, not a skip of the clock, end the runs
                for handle in [one, *many]:
                    await self.answer(handle, "approve")
                for handle in [one, *many]:
                    self.assertEqual((await handle.result()).state, "ok")

    async def test_the_answers_update_path_adds_nothing_to_a_bare_workflow_running_the_same_activity(self):
        """781's test 20 as amended: from the two histories, the answer through the run's workflow schedules no more
        activities and takes no more workflow tasks than a bare workflow doing only `flow_answer`, and adds no
        execution; the time each took is printed, a measure only."""
        world = World(on=True)
        world.plan = self.steps(("approve", "ask", False))
        handle = await self.start(world)
        await self.waits_at(handle, "approve")
        took = time.perf_counter()
        await self.answer(handle, "approve")
        flow_took = time.perf_counter() - took
        await handle.result()
        bare = await self.env.client.start_workflow(BareAnswer.run, id=f"bare-{uuid.uuid4().hex[:6]}",
                                                    task_queue=(await handle.describe()).task_queue)
        took = time.perf_counter()
        await bare.execute_update(BareAnswer.answer, AnswerInput(run_id="run-1", step="approve", attempt=0,
                                                                 outcome="approved", who="desk"))
        bare_took = time.perf_counter() - took
        await bare.result()

        async def cost(h) -> tuple[int, int]:  # noqa: ANN001
            events = list((await h.fetch_history()).events)
            first = next(i for i, e in enumerate(events)
                         if e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_UPDATE_ACCEPTED)
            last = next(i for i, e in enumerate(events)
                        if e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_UPDATE_COMPLETED)
            between = events[first:last + 1]
            return (sum(e.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED for e in between),
                    sum(e.event_type == EventType.EVENT_TYPE_WORKFLOW_TASK_STARTED for e in between))

        flow_cost, bare_cost = await cost(handle), await cost(bare)
        print(f"\nanswer Update: run's workflow {flow_took * 1000:.0f} ms, bare {bare_took * 1000:.0f} ms "
              f"(activities, workflow tasks: {flow_cost} against {bare_cost})")
        self.assertLessEqual(flow_cost, bare_cost)
        self.assertFalse([e for e in (await handle.fetch_history()).events
                          if e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_CONTINUED_AS_NEW])


class NoSilentFallback(EngineCase):
    """781's test 21, with the human-deadline rule (#789): a flow and settings that cannot be read when the run waits
    still open the wait, and `trouble` says each reason; the reminder is not made up and not dropped: one per history
    window, the engine's own setting, with no `run.late` at the opening. (The history is the run log the wait itself is
    written to: one that cannot be read fails the wait's own write, retried by Temporal and shown in its history.)"""

    async def test_an_unreadable_flow_and_settings_open_the_wait_saying_why_with_a_reminder_per_history_window(self):
        real = flow_acts.merged

        def merged(*a: Any, **kw: Any) -> Any:  # noqa: ANN401
            if activity.in_activity() and activity.info().activity_type in ("flow_wait", "flow_remind"):
                raise RuntimeError("flow.json: no such file")
            return real(*a, **kw)

        with mock.patch.object(flow_acts, "merged", merged):
            async with self.worker:
                await self.current()
                wid = await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task", "T-1")
                first = await self.result(wid)
                handle = self.client.get_workflow_handle(wid)
                said: list[str] = []

                async def told() -> bool:  # the run log settles first; the workflow's copy follows its activity's end
                    said[:] = [(await handle.query("status"))["waits_for"]]
                    return bool(said[0])
                await self.until(told, "the workflow to say what it waits for")
                says = said[0]
                self.assertIn("the flow could not be read: flow.json: no such file", says)
                self.assertIn("the project's [waits] could not be read (flow.json: no such file): judged over the "
                              "history window", says)  # flow.wait_gap: the one decision, the faces' too
                events = list((await handle.fetch_history()).events)
                (timer,) = [e.timer_started_event_attributes for e in events
                            if e.event_type == EventType.EVENT_TYPE_TIMER_STARTED]
                window = timedelta(days=self.settings.retention_days).total_seconds()
                self.assertAlmostEqual(timer.start_to_fire_timeout.ToTimedelta().total_seconds(), window, delta=60)
                self.assertEqual(runlog.reminders(first["run_id"], runlog.get(first["run_id"]).open_step.seq), 0)
                await ops.answer_flow(self.client, self.settings, first["run_id"], "approve", "approved", ticked=True)
                self.assertEqual((await self.result(wid))["state"], "ok")


if __name__ == "__main__":
    unittest.main()
