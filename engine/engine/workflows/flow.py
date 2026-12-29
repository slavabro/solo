"""FlowWorkflow: a project's SDLC process run by the engine (docs/designs/flow-slice.md; the session executor is
/factory:run). A thin durable loop over the same state machine as a session (sfactory/flow.py `advance`, in the
flow_next activity), so what runs next (the same step again, a person's answer, the end) has one owner:

    flow_start (budgets, one run per subject, a run in the run log) → loop:
        before a step that needs the code (in every workflow: a start, an answer, a resume, a step that needs no
                     code before it): flow_place, the run limit; with no free place the run waits its turn, held in
                     the run log, until the `place_free` signal (sent by every change that frees a place, and again
                     by the upkeep pass when one is free: ops.tell_waiters). It keeps the place until it waits on a
                     person or an event, or ends: a step that merely needs no code gives nothing back
        before the first step that needs the code: prepare_worktree (a run that never reaches one has no worktree; one
                     that can't be made ends the run failed, and a resume makes it again)
        agent step:  flow_hold (the spend switch: while it is off the run waits here, held in the run log, until the
                     `spend_on` signal, sent when it turns on and again by the upkeep pass) → flow_begin (cost cap, `before` actions) →
                     run_agent_session (its prompt and model; a revision resumes the session of the step it revises)
                     → flow_check (its `after` checks; a failing one goes back to the same session, by its ID, once
                     for each cause: one that failed the same way again asks the person, and the step's budget, which
                     covers all its attempts in the run, and the cost cap bound the rest) → flow_end (on the last check's
                     result). A step a person's discussion already did (engine/discuss.py) runs no first session.
                     Every session returns the step's result: none, and the same session is asked once more, then the
                     step fails `contract`; blocked, and flow_wait opens the wait with the step still open and the
                     workflow waits for it: the answer goes back to that session (flow_next's `resume`). Past its budget the
                     same way: the session is stopped where it was and kept, and the person says continue (the same
                     session goes on with a fresh budget) or stop (the step fails `budget`). A session the world
                     failed (a crash, a signal, a hang, a worker that died: Temporal tries it once) waits the world's
                     pause and runs again in its own session (`after_world`, once for each cause: the same cause
                     again asks the person); it never counts against the change.
        script step: flow_exec (its commands; then what it announces starts the flows listening). A step whose
                     command says it waits for an event stays open: the run holds no place, its record says what it
                     waits for, and the workflow waits for the `event` signal (no timer), then runs it again
        human step:  flow_wait opens the wait in the run log and the workflow waits for it, open, on `wait_condition`
                     (an agent's question the same way): the answer is the `answer` Update (its validator refuses on
                     the workflow's state; `flow_answer` checks the rule and writes it, once per wait), a durable timer
                     reminds after the gap past waits give (`flow_remind`, `run.late`), and FactoryWait and the
                     current details show the wait in Temporal's tools while it lasts
        a person's pause of a running step: Temporal's Activity pause; the step activity stops its work, signals
                     `step_paused` (a wait for a person, shown and reminded as one) and the server holds its retry
                     until the unpause; the retry resumes the step's own session (activities/agent.py)
    the run goes on in a new execution (continue-as-new, trigger "moved") at a step boundary or a wait when a newer
    build is current (the `build_current` signal, the deployment flag) or Temporal suggests it: same id, same run
    done → deliver_report (once, when an agent ran) → remove_worktree (unpushed work is kept) → flow_close (a run of
           failures pauses the flow's schedules)
    An agent session that times out while the machine slept ends the step `interrupted`: no verdict, it runs again.

Started by hand (`factory engine flow run`), by a Temporal Schedule (a `schedule:` trigger, engine/schedules.py) or
by an event (`emit_event`: an `event:` trigger). A `coalesce` flow has one workflow, `<prefix>/one`: a start while it
is open signals `again`, and it continues as new once its pass ends (flow_wake hands a Schedule's tick to it); a run of
it that reaches a person is handed to its own child workflow, `<prefix>/<run>` (ParentClosePolicy.ABANDON), so the
flow's next pass is never held by one run's wait. A start that finds the repo ahead of this build hands its wait to the
one `build-wait/<key>` child of its piece of work, which waits for the build and then starts the run under the id the
start first had.

Work that must live on without its starter is a child with ABANDON; work the starter waits on is a child with
REQUEST_CANCEL; short effects are activities."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from collections.abc import Callable
from typing import Any, NoReturn

from temporalio import workflow
from temporalio.common import RetryPolicy, VersioningBehavior
from temporalio.exceptions import (ActivityError, ApplicationError, CancelledError, TimeoutError, TimeoutType,
                                   WorkflowAlreadyStartedError)

with workflow.unsafe.imports_passed_through():
    from factory_runtime.process import STEP_RETRY
    from engine import attributes
    # the endings core alone (the runtime's byte-identical copy): no I/O at import or in what the workflow calls
    from factory_runtime.endings.core import EngineFact, EngineSource, plain
    from engine.models import (
        BUILD_WAIT,
        AnswerInput,
        Answered,
        Carried,
        FlowAnswerInput,
        FlowCheck,
        FlowHold,
        FlowInput,
        FlowNext,
        FlowRef,
        FlowResult,
        FlowStart,
        FlowStepInput,
        FlowStepResult,
        PauseNote,
        RunPaths,
        SettledInput,
        Settling,
        StepInput,
        StepResult,
        WaitFacts,
        build_wait_id,
    )

# Temporal tries each of the flow's activities once: a failure is the flow's to decide (a step's failure by the one rule,
# once for each cause, sfactory/flow.py `_failed_again`; one outside a step ends the run failed by the world, `_fail`)


WORLD = "world"  # the failure class the workflow sets (sfactory/causes.py; a test keeps them equal); `budget` is a person's


# the memo key a workflow released for an older build keeps the moment in (`release`): read with no worker (describe),
# so this build's reconcile never opens that wait again (ops.runs_without_workflow)
RELEASED_AT = "released_at"
STEP_ACTIVITIES = ("run_agent_session", "flow_exec")  # a step's running work: the one list (ops and worker.py import it)
# no count: the only retry is a person's pause (activities/agent.py, the guard): an attempt after the first runs only when
# the previous attempt's last heartbeat says it stopped for a pause, else it is refused `Lost` before anything starts
PAUSABLE = RetryPolicy(non_retryable_error_types=["Lost"])


def is_lost(e: ActivityError) -> bool:
    """The session was lost: its heartbeat stopped (a worker that died, or a machine that slept), or the retry of it was
    refused as `Lost` (a retry exists only for a pause)."""
    return isinstance(e.cause, TimeoutError) or isinstance(e.cause, ApplicationError) and e.cause.type == "Lost"


def carried(e: ActivityError) -> dict[str, Any]:
    """The record an activity's failure carried in its details (`endings.plain(e, quote=False)`), or {}."""
    cause = e.cause
    if isinstance(cause, ApplicationError) and cause.details and isinstance(cause.details[0], dict) \
            and "kind" in cause.details[0]:
        return dict(cause.details[0])
    return {}


def named(ending: dict[str, Any], step: str) -> dict[str, Any]:
    """The record with its step named: an activity that is not told the step (the worktree's setup) leaves it to the
    workflow, which knows it."""
    if not step or ending.get("names", {}).get("step"):
        return ending
    return {**ending, "names": {**ending.get("names", {}), "step": step}}


def ending_of(e: ActivityError, step: str) -> dict[str, Any]:
    """The record of a failed activity at a step: the one the activity carried, else the engine's own, told by the
    failure's type, never from its text. `engine.between_steps` is not this path: it is `_fail`'s, at no step."""
    if own := carried(e):
        return named(own, step)
    cause = e.cause
    how = ("silent" if isinstance(cause, TimeoutError) and cause.type == TimeoutType.HEARTBEAT else
           "out_of_time" if isinstance(cause, TimeoutError) else "unknown")  # unknown: the fallback, step named
    permanent = isinstance(cause, ApplicationError) and cause.non_retryable
    record: dict[str, Any] = plain(EngineSource().ending(EngineFact(step, how, permanent)), quote=False)
    return record


def run_ending(e: ActivityError | None = None) -> dict[str, Any]:
    """The record of a run that failed outside any step: what the failure carried (a refused flow), else the engine's
    own `engine.between_steps`, no step at fault."""
    if e is not None and (own := carried(e)):
        return own
    record: dict[str, Any] = plain(EngineSource().ending(EngineFact("", "between_steps")), quote=False)
    return record


# How an agent step is scheduled. No wall time bounds a session: the client bounds its own requests, a call past the
# timeout it declared asks the person (activities/agent.py), and a person can stop the run. Temporal's own bound is the
# heartbeat alone (a worker that died), as for every activity (factory_runtime/temporal/liveness.py). Temporal runs a
# session's next attempt only after a person's pause (PAUSABLE): whatever ends it otherwise (the agent crashed or a signal
# stopped it, its worker died) ends the step failed with the world's class, and the flow's rule runs it again once for
# each cause, in its own session (sfactory/flow.py `_failed_again`, `world_retry`).
AGENT_OPTIONS: dict[str, Any] = {
    "retry_policy": PAUSABLE,
    "cancellation_type": workflow.ActivityCancellationType.WAIT_CANCELLATION_COMPLETED,
}


def turn_ended(activity: str, result: object) -> bool:
    """After this activity the run has no work in flight (engine/awake.py): it is done, it waits on a person (an
    answer; the spend switch, flow_hold), on another run (a run place, flow_place), on an event (a script step that
    waits, flow_exec) or on the engine's build (flow_start behind), or it goes on in another workflow (flow_next
    moved: that one's activities hold it). A flow_wait that did not open a wait (the machine slept through the budget)
    goes on."""
    if activity == "flow_close":
        return True
    if activity == "flow_next":
        return isinstance(result, FlowNext) and result.state == "moved"
    if activity == "flow_wait":
        return isinstance(result, WaitFacts) and result.ok
    if activity == "flow_exec":  # a script step that waits for an event: the run holds nothing until it comes
        return isinstance(result, FlowStepResult) and bool(result.waits)
    return isinstance(result, FlowHold) and not result.go or isinstance(result, FlowStart) and result.behind


@workflow.defn(name="FlowWorkflow", versioning_behavior=VersioningBehavior.PINNED)
class FlowWorkflow:
    @workflow.init
    def __init__(self, inp: FlowInput) -> None:
        self.inp = inp
        self.recording = False  # its memo says its state (once its run is made: `_record`)
        self.state = "starting"
        self.run_id = inp.run_id  # known before the first task, so the validator of an Update sees it
        self.spend_on = False  # the `spend_on` signal came while the run was held for the switch
        self.place_free = False  # the `place_free` signal came while the run waited for a run place
        self.again = False  # the `again` signal came: a coalesced flow runs once more after this pass
        self.looks = 0  # how many times it came: a step that waits for an event reads again on each
        self.woken = False  # the `event` signal came: an event the run's script step waits for
        self.build_current = False  # the `build_current` signal came: a new build is current
        # what `recorded` answers by: the start or resume is written; the wait the run is at, and whether what woke it
        # is still being read; the workflow ends (it has written all it will)
        self.written = False
        self.waking: Callable[[], bool] | None = None
        self.reading = False
        self.done = False
        self.lock = asyncio.Lock()  # one answer at a time (Temporal's advice for concurrent handlers)
        self.wait: WaitFacts | None = None  # set while the run waits for a person (a decision, an agent's question)
        self.answered: Answered | None = None
        self.released = False  # a person released the wait for an older build (`release`): the workflow ends here
        self.moving = False  # go on as new at the next safe point: a newer build is current, or the history is long
        self.leaving = False  # this execution is handing the run to a new one: a refusal says `Moving`
        self.ending = ""  # why handlers can no longer be served; set before every drain, so a handler ends
        self.carried = inp.carried  # what the run log does not hold, carried across continue-as-new
        self.kind, self.says = "", ""  # what the run waits for now (FactoryWait), and its words: the `status` Query
        self.turns = 0  # how many times what it waits for changed in this execution: a watch's Update id (`status`)
        self.paused_step = ""  # the step a person's pause holds (`step_paused`), "" when none
        self.pause_reminder: asyncio.Task[None] | None = None

    @workflow.signal(name="spend_on")
    def spend_switch_on(self) -> None:
        """The spend switch was turned on: a run held for it reads it again now."""
        self.spend_on = True

    @workflow.signal(name="place_free")
    def a_place_is_free(self) -> None:
        """A run gave its run place back: a run waiting for one reads again now."""
        self.place_free = True

    @workflow.signal(name="build_current")
    def a_new_build_is_current(self) -> None:
        """The deploy made a new build current (ops.move_upkeep, at every reconcile): a start that waits for one, and a
        run that waits, go on as new on it."""
        self.build_current = True
        self.moving = True

    @workflow.signal(name="event")
    def an_event_came(self, came: dict[str, Any] | None = None) -> None:
        """An event the run's script step waits for came: it reads the state again now. `came` ({event, at, seq}: the
        event, its own time, the step that waited) is kept by the signal in history, where ops.run_woke reads it."""
        self.woken = True

    @property
    def state(self) -> str:
        return self._said

    @state.setter
    def state(self, said: str) -> None:
        """What it is doing, in words; once it records, its memo says it too, read with no worker (describe)."""
        self._said = said
        if self.recording:
            workflow.upsert_memo({"state": said, "run": self.run_id})

    def _record(self) -> None:
        """From the run's start on, Temporal holds what finds it and what it is doing: the run it drives (a search
        attribute, attributes.RUN) and a memo of its state and run."""
        workflow.upsert_search_attributes([attributes.RUN.value_set(self.run_id)])
        self.recording = True
        self.state = self.state  # the memo, as it stands now

    @workflow.query
    def status(self) -> dict[str, str]:
        """What it does, the run it drives and what it waits for (`wait`, one of flow.WAIT_KINDS or "build"; "" when it
        does not wait): a copy of what the run log says, for Temporal's tools. Faces read the run log."""
        return {"state": self.state, "run": self.run_id, "wait": self.kind, "waits_for": self.says,
                "turns": str(self.turns)}

    @workflow.update(name="recorded")
    async def recorded(self) -> None:
        """Answers once the run log shows what this workflow was told: its start or resume is written, and a signal
        that woke the wait it is at has been read (engine/recorded.py `confirmed`: a face reads its own write). A step
        at work is not waited for: it was told nothing. No time decides it: the workflow's own state does."""
        await workflow.wait_condition(lambda: self.done or self.written and not self.reading
                                      and not (self.waking is not None and self.waking()))

    # ---- the answer: an Update with a validator, written once per wait by `flow_answer` ----------------------------

    def _refusal(self, inp: AnswerInput) -> str:
        """Why this answer cannot be taken now, from the workflow's own state alone; "" when it can."""
        if self.ending:
            return self.ending
        if inp.run_id != self.run_id:
            return f"this workflow drives run {self.run_id}, not {inp.run_id}"
        if self.wait is None or (self.wait.step, self.wait.attempt, self.wait.ask) != (inp.step, inp.attempt, inp.ask):
            return f"run {self.run_id} is not waiting for {inp.step}" + (" (that question was answered)" if
                                                                         self.wait is not None and
                                                                         self.wait.step == inp.step else "")
        if self.answered is not None:
            return f"already answered by {self.answered.who}: {self.answered.outcome}"
        return ""

    def _refuse(self, why: str) -> ApplicationError:
        return ApplicationError(why, type="Moving" if self.leaving else "Refused", non_retryable=True)

    @workflow.update(name="answer")
    async def answer(self, inp: AnswerInput) -> Answered:
        """A person's answer to the wait the run is at. The rule is `flow_answer`'s (answer_refusal), and the run log is
        written there, once per wait: the answer already recorded for it is returned, never written twice. A failure
        that is not the rule's (a worker lost under it) is tried once more, since the write is idempotent on the wait;
        failing again, the run goes on as new, so the same Update (its id is the wait's) reaches a fresh execution."""
        update = workflow.current_update_info()
        assert update is not None
        async with self.lock:
            if why := self._refusal(inp):  # again, under the lock: an earlier handler may have answered meanwhile
                raise self._refuse(why)
            given: Answered | None = None
            failure: ActivityError | None = None
            for _ in ("now", "once more"):
                try:
                    given = await workflow.execute_activity(
                        "flow_answer", FlowAnswerInput(ref=self._ref, run_id=self.run_id,
                                                       update_id=update.id, answer=inp),
                        result_type=Answered, retry_policy=STEP_RETRY, summary="check and record the answer")
                    break
                except ActivityError as e:  # the rule's refusal comes wrapped: the face gets its words, nothing else
                    if isinstance(e.cause, ApplicationError) and e.cause.type == "Refused":
                        raise ApplicationError(e.cause.message, type="Refused", non_retryable=True) from None
                    if isinstance(e.cause, CancelledError):
                        raise
                    failure = e
            if given is None:
                self.moving = True  # a fresh execution takes the same Update anew
                raise ApplicationError(f"the answer could not be recorded: {failure and (failure.cause or failure)}"[:500],
                                       type="Failed", non_retryable=True)
            self.answered = given  # the wait closes on the recorded answer, whichever Update recorded it
            self.turns += 1
            if given.update_id != update.id:
                raise ApplicationError(f"already answered by {given.who}: {given.outcome}", type="Refused",
                                       non_retryable=True)
            return given

    @answer.validator
    def _answer_state(self, inp: AnswerInput) -> None:
        # state only: a validator cannot be async or read the run log; a refusal here never reaches history
        if why := self._refusal(inp):
            raise self._refuse(why)

    # ---- going back to an older build: the workflow lets its wait go itself (ops.release_waits) ---------------------

    def _unreleasable(self) -> str:
        """Why this workflow cannot let its wait go now, from its own state alone; "" when it can: only a run that waits
        for an answer still unanswered, in an execution that is not leaving, is released."""
        if self.released:
            return f"run {self.run_id} was released already"
        if self.ending:
            return self.ending
        if self.wait is None:
            return f"run {self.run_id} does not wait for an answer now: it goes on on this build"
        if self.answered is not None:
            return f"run {self.run_id} was answered by {self.answered.who}: it goes on on this build"
        return ""

    @workflow.update(name="release")
    async def release(self) -> str:
        """Going back to a build older than this wait (ops.release_waits): the workflow lets its wait go and ends,
        leaving the run log as it is (the one record of the wait, which the older build answers its own way). An answer
        being recorded is let finish first (the lock) and wins: the wait is then answered and the run goes on here. Once
        released, every answer is refused with why, and the moment is kept in the memo (RELEASED_AT), which
        `ops.runs_without_workflow` reads so this build's reconcile never opens the wait again, unless a person takes
        the release back (`ops.take_back_release`, which opens a new execution for it here)."""
        async with self.lock:
            if why := self._unreleasable():  # again, under the lock: an answer may have been recorded meanwhile
                raise ApplicationError(why, type="Refused", non_retryable=True)
            self.released = True
            self.ending = f"run {self.run_id} was released for an older build: answer it once that build is current"
            workflow.upsert_memo({RELEASED_AT: workflow.now().isoformat()})
        return f"run {self.run_id} keeps its wait in the run log"

    @release.validator
    def _release_state(self) -> None:
        # state only, as the answer's: a refusal here never reaches history
        if why := self._unreleasable():
            raise ApplicationError(why, type="Refused", non_retryable=True)

    # ---- a session's watch: a long-poll Update the workflow's own state answers ------------------------------------

    @workflow.update(name="settled")
    async def settled(self, asked: SettledInput) -> Settling:
        """Returns when the run needs a person (a wait is open, or a pause holds its step), goes on in a new execution,
        or has ended: what a session's `watch` waits for. No time decides it: the workflow's own state does."""
        def waits_now() -> bool:  # an answered wait is over, though the run has not yet left it
            return self.wait is not None and self.answered is None or bool(self.paused_step)

        await workflow.wait_condition(lambda: waits_now() or bool(self.ending) or self.done)
        waits = waits_now() and not self.ending
        return Settling(state="waits" if waits else "moving" if self.leaving else "ended", run_id=self.run_id)

    @settled.validator
    def _settled_for(self, asked: SettledInput) -> None:
        if asked.run_id != self.run_id:
            raise ValueError(f"this execution runs {self.run_id}, not {asked.run_id}")

    # ---- a person's pause of the running step (Temporal's Activity pause; the step activity tells) ----------------

    @workflow.signal(name="step_paused")
    async def step_paused(self, note: PauseNote) -> None:
        """The step activity stopped for a pause: the run waits for a person's unpause, shown and reminded as any wait."""
        self.paused_step = note.step
        self._show_kind("paused", note.says or f"step {note.step} is paused")
        if self.pause_reminder is None and self.run_id:
            self.pause_reminder = asyncio.create_task(self._remind_person(
                FlowStepInput(ref=self._ref, run_id=self.run_id, step=note.step)))

    @workflow.signal(name="step_unpaused")
    async def step_unpaused(self, note: PauseNote) -> None:
        """The step goes on: the wait is over (also told when the step's activity ends, paused or not)."""
        self._pause_over()

    def _pause_over(self) -> None:
        if self.paused_step:
            self.paused_step = ""
            self._show_kind("", "")
        if self.pause_reminder is not None:
            self.pause_reminder.cancel()
            self.pause_reminder = None

    async def _remind_person(self, step_in: FlowStepInput) -> None:
        """The reminder of a wait for a person beside work the workflow awaits (a standing pause): the gap past waits
        give (`flow_remind` with no reminder yet reads it), then `flow_remind` each time it passes (`run.late`). A
        reminder that fails never ends the run; only a person's `[waits] remind = false` leaves it with no timer."""
        reminded = 0
        try:
            gap = await workflow.execute_activity("flow_remind", step_in, result_type=float, retry_policy=STEP_RETRY,
                                                  summary="the gap a pause is reminded after")
        except ActivityError as e:
            if isinstance(e.cause, CancelledError):
                raise
            self._show_kind("paused", f"step {step_in.step} is paused (reminders unavailable: {e.cause})")
            return
        while gap > 0:
            await workflow.sleep(timedelta(seconds=gap))
            reminded += 1
            try:
                gap = await workflow.execute_activity(
                    "flow_remind", step_in.model_copy(update={"reminded": reminded}), result_type=float,
                    retry_policy=STEP_RETRY, summary="remind a person of the pause")
            except ActivityError as e:  # a reminder that fails keeps the pause and its gap
                if isinstance(e.cause, CancelledError):
                    raise
                self._show_kind("paused", f"step {step_in.step} is paused (a reminder could not be sent: {e.cause})")

    # ---- what Temporal's tools show while the run waits -------------------------------------------------------------

    def _show_kind(self, kind: str, says: str) -> None:
        """FactoryWait and the current details: what the run waits for, set only while it waits (copies of the run
        log's facts, for Temporal's own tools). A change of kind is a turn: a wait opened or closed (`turns`)."""
        if kind != self.kind:
            self.turns += 1
        self.kind, self.says = kind, says if kind else ""
        workflow.upsert_search_attributes([attributes.WAIT.value_set(kind) if kind else attributes.WAIT.value_unset()])
        workflow.set_current_details(f"waiting for {kind}: {says}" if kind else "")

    def _show_wait(self, facts: WaitFacts | None, trouble: str = "") -> None:
        """A person's wait, from the facts `flow_wait` read through `flow.wait_of`; None once it is over."""
        if facts is None:
            self._show_kind("", "")
            return
        first = (facts.says.splitlines() or [facts.step])[0][:200]
        note = trouble or facts.trouble
        self._show_kind(facts.kind, f"{first}, since {facts.since}" + (f" ({note})" if note else ""))

    async def _until(self, woke: Callable[[], bool], kind: str = "", says: str = "") -> None:
        """Wait until `woke`; the read that follows is unread until it returns (`recorded`). `kind` and `says`: what the
        run waits for, shown in Temporal's tools while it does."""
        self.waking = woke
        if kind:
            self._show_kind(kind, says)
        await workflow.wait_condition(woke)
        if kind:
            self._show_kind("", "")
        self.waking, self.reading = None, True

    async def _state(self, name: str, arg: object, result_type: type) -> object:
        try:
            return await workflow.execute_activity(name, arg, result_type=result_type, retry_policy=STEP_RETRY,
                                                   summary=name.replace("_", " "))
        finally:
            self.reading = False

    @workflow.signal(name="again")
    def look_again(self) -> None:
        """Something a coalesced flow reads has changed: run once more after this pass (a step of it that waits for
        an event reads again now)."""
        self.again = True
        self.looks += 1

    # ---- going on in a new execution ------------------------------------------------------------------------------

    async def _go_on_as_new(self, inp: FlowInput) -> NoReturn:
        """The one way a run goes on in a new execution: handlers are told, drained, then continue-as-new carries what
        the run log does not hold, onto the current build. Never called from a handler."""
        self.leaving = True
        self.ending = f"run {self.run_id} is moving to new code"
        self.carried = self.carried.model_copy(update={"again": self.carried.again or self.again,
                                                       "trigger": self.carried.trigger or inp.trigger})
        await workflow.wait_condition(workflow.all_handlers_finished)
        self._show_kind("", "")  # a continue-as-new copies search attributes: the next execution sets its own wait
        workflow.continue_as_new(
            inp.model_copy(update={"trigger": "moved", "run_id": self.run_id, "carried": self.carried}),
            initial_versioning_behavior=workflow.ContinueAsNewVersioningBehavior.AUTO_UPGRADE)

    def _should_move(self) -> bool:
        info = workflow.info()
        return self.moving or info.is_target_worker_deployment_version_changed() or info.is_continue_as_new_suggested()

    async def _wait_for_person(self, step_in: FlowStepInput, facts: WaitFacts, inp: FlowInput) -> FlowResult | None:
        """The run waits here for its answer, in this workflow, with a durable timer for the reminder. Returns None once
        answered: the loop goes on and flow_next reads where the run is. Goes on as new when `moving`. Released for an
        older build (`release`): its handlers drain and the workflow ends with the run log as it was."""
        self.wait, self.answered = facts, None
        reminded, gap = facts.reminded, facts.remind_after
        self._show_wait(facts)
        self.state = f"waiting for {facts.step}"
        while self.answered is None:
            try:
                await workflow.wait_condition(lambda: self.answered is not None or self.moving or self.released,
                                              timeout=timedelta(seconds=gap) if gap > 0 else None)
            except asyncio.TimeoutError:
                reminded += 1
                try:
                    reminder = await self._state("flow_remind", step_in.model_copy(update={"reminded": reminded}), float)
                    assert isinstance(reminder, float)
                    gap = reminder
                except ActivityError as e:  # a reminder that fails never ends a run that waits for a person
                    if isinstance(e.cause, CancelledError):
                        raise
                    self._show_wait(facts, trouble=f"a reminder could not be sent: {e.cause}")
                self.moving = self.moving or workflow.info().is_continue_as_new_suggested()
                continue
            if self.released:
                await workflow.wait_condition(workflow.all_handlers_finished)
                self.wait = None
                self._show_wait(None)
                self.state = "released for an older build"
                return FlowResult(state="released", run_id=self.run_id,
                                  summary="released for an older build: the run log keeps its wait")
            if self.answered is None and self.moving:
                await self._go_on_as_new(inp)
        self.wait = None
        self._show_wait(None)
        return None

    @property
    def _ref(self) -> FlowRef:
        return self.inp.ref

    async def _unprepared(self, ref: FlowRef, paths: RunPaths, step_in: FlowStepInput, why: str,
                          permanent: bool, ending: dict[str, Any] | None = None) -> FlowResult:
        """The worktree could not be made: its worktree goes (unpushed work is kept), and the run ends failed (an open
        one would hold its task and a slot), its failure counting towards pausing the flow's schedules."""
        await self._state("remove_worktree", StepInput(repo=ref.repo, paths=paths, run_id=self.run_id), StepResult)
        return await self._fail(step_in, why, permanent, ending)

    @workflow.run
    async def run(self, inp: FlowInput) -> FlowResult:
        try:
            return await self._run(inp)
        finally:  # it has written all it will: every handler asked of it answers before it ends or goes on as new
            self.done = True
            self.ending = self.ending or f"run {self.run_id} has ended"
            self._pause_over()
            await workflow.wait_condition(workflow.all_handlers_finished)

    async def _run(self, inp: FlowInput) -> FlowResult:
        if inp.coalesce and inp.trigger == "schedule" and not workflow.info().workflow_id.endswith("/one"):
            # a Schedule appends the time to the ID, so its tick hands itself to the flow's one run
            await self._state("flow_wake", inp, type(None))
            return FlowResult(state="skipped", summary="handed to the flow's one run")
        result = await self._once(inp)
        if inp.coalesce and (self.again or self.carried.again):  # a new execution: history stays small
            began = inp.carried.trigger or inp.trigger  # what started this pass, before any move onto a new build
            workflow.continue_as_new(inp.model_copy(update={
                "run_id": "", "trigger": "schedule" if began == "manual" else began, "person": False,
                "who": "factory", "data": {}, "carried": Carried()}),
                initial_versioning_behavior=workflow.ContinueAsNewVersioningBehavior.AUTO_UPGRADE)  # on the current build
        return result

    async def _held_behind(self, inp: FlowInput, started: FlowStart) -> FlowResult:
        """The repo is ahead of this build: the start hands its wait to the one waiter of its piece of work, the child
        `build-wait/<key>` (ABANDON; Temporal deduplicates its id, so two starts make one waiter and "already started"
        is a join). The waiter waits for the build with FactoryWait `build`, goes on as new on the current one, and then
        starts the run under the id the start first had. No time ends it; it holds nothing; it has no record of its own."""
        me = workflow.info().workflow_id
        waiter = build_wait_id(started.flow_key)
        if me != waiter:
            try:
                await workflow.start_child_workflow(
                    FlowWorkflow.run, inp.model_copy(update={"carried": Carried(first_id=me)}),
                    id=waiter, parent_close_policy=workflow.ParentClosePolicy.ABANDON)
            except WorkflowAlreadyStartedError:
                pass  # a waiter for this piece of work stands: this start joins it
            self.state = f"joined {waiter}"
            return FlowResult(state="skipped", summary=f"joined {waiter}: the repo is ahead of this engine build")
        return await self._wait_for_build(inp, started.wants)

    async def _wait_for_build(self, inp: FlowInput, wants: str) -> NoReturn:
        """The waiter of a piece of work waits for the build that reads the repo, then goes on as new on it."""
        self.state = "waiting: the engine is catching up with this repo"
        if not workflow.info().is_target_worker_deployment_version_changed():
            await self._until(lambda: self.build_current, "build", f"the build that reads the repo ({wants})")
        self.ending = "the start goes on as new on the current build"
        await workflow.wait_condition(workflow.all_handlers_finished)
        workflow.continue_as_new(  # its first task goes to the current build, and is pinned there
            inp, initial_versioning_behavior=workflow.ContinueAsNewVersioningBehavior.AUTO_UPGRADE)

    async def _once(self, inp: FlowInput) -> FlowResult:
        ref = inp.ref
        info = workflow.info()
        if not inp.run_id and info.workflow_id.startswith(BUILD_WAIT) and info.continued_run_id \
                and inp.carried.first_id:
            # the waiter woke on the current build: the start goes on under the id it first had, and the waiter's id
            # is free for the next piece of work
            try:
                await workflow.start_child_workflow(
                    FlowWorkflow.run, inp.model_copy(update={"carried": Carried()}), id=inp.carried.first_id,
                    parent_close_policy=workflow.ParentClosePolicy.ABANDON)
            except WorkflowAlreadyStartedError:  # another start of the same work holds its id: it runs there
                return FlowResult(state="skipped", summary=f"{inp.carried.first_id} is already running this work")
            return FlowResult(state="skipped", summary=f"started again as {inp.carried.first_id} on the current build")
        if not inp.run_id:
            asked = self.looks  # before the start reads: an `again` that comes while its trigger read runs is kept
            started = await self._state("flow_start", inp, FlowStart)
            assert isinstance(started, FlowStart)
            if started.said and workflow.patched("flow-read"):  # its read at the trigger, found by how it ended
                workflow.upsert_search_attributes([attributes.READ.value_set(
                    attributes.read_end(started.ok, started.idle))])
                workflow.upsert_memo({"read": started.said})
            self.written = True  # the run is in the run log, or why it made none is the result
            if started.behind and not inp.coalesce:  # a coalesced flow's next start looks again
                return await self._held_behind(inp, started)
            # what asked until here is read by this pass; a refused start never repeats itself. A trigger read that
            # found nothing to do read only what came before it: one that came while it read reads again
            self.again = started.idle and self.looks != asked
            if not started.ok or started.paths is None:
                return FlowResult(state="skipped", summary=started.reason)
            self.run_id = started.run_id
            if info.workflow_id.startswith(BUILD_WAIT) and inp.carried.first_id and workflow.patched("waiter-hands-over"):
                # the repo became readable before the waiter waited (a deploy came between): the run it started goes on
                # under the id the start first had, so no working run is listed as a start that waits for a build
                try:
                    await workflow.start_child_workflow(
                        FlowWorkflow.run, inp.model_copy(update={"trigger": "resume", "run_id": self.run_id,
                                                                 "carried": Carried()}),
                        id=inp.carried.first_id, parent_close_policy=workflow.ParentClosePolicy.ABANDON)
                    self.state = f"goes on in {inp.carried.first_id}"
                    return FlowResult(state="skipped", run_id=self.run_id,
                                      summary=f"the run goes on in {inp.carried.first_id}")
                except WorkflowAlreadyStartedError:
                    pass  # another start of the same work holds that id: this waiter drives the run it started
        if workflow.patched("flow-record"):  # an execution begun before keeps no memo
            self._record()
        step_in = FlowStepInput(ref=ref, run_id=self.run_id)
        try:
            return await self._drive(inp, step_in)
        except ActivityError as e:
            if isinstance(e.cause, CancelledError):
                raise  # the workflow was cancelled: that is its own end
            # An activity failed outside a step's own result (a configuration the build cannot read, a repo that is gone): the
            # run must not stay open, saying Running for ever and refusing the next run on the work. It ends failed, with why.
            permanent = isinstance(e.cause, ApplicationError) and e.cause.non_retryable
            if workflow.patched("ending-record"):
                return await self._fail(step_in, str(e.cause or e)[:500], permanent, run_ending(e))
            return await self._fail(step_in, str(e.cause or e)[:500], permanent)

    async def _place(self, step_in: FlowStepInput) -> None:
        """Take a run place (flow_place), or wait for one: woken by `place_free` when a run gives one back, or by the
        upkeep pass when one is free and that signal was missed (ops.tell_waiters). No timer: the signal alone."""
        self.place_free = False  # before each read: a signal that comes while it reads is kept, not lost
        placed = await self._state("flow_place", step_in, FlowHold)
        assert isinstance(placed, FlowHold)
        while not placed.go:
            self.state = placed.says
            await self._until(lambda: self.place_free, "place", placed.says)
            self.place_free = False
            placed = await self._state("flow_place", step_in, FlowHold)
            assert isinstance(placed, FlowHold)

    async def _exec(self, this: FlowStepInput) -> FlowStepResult:
        self.reading = False  # the step takes up what woke it: its work is not what a face waits for
        try:
            done: FlowStepResult = await workflow.execute_activity(
                "flow_exec", this, result_type=FlowStepResult, retry_policy=PAUSABLE,
                cancellation_type=workflow.ActivityCancellationType.WAIT_CANCELLATION_COMPLETED,
                summary="flow exec")
        except ActivityError as e:
            self._pause_over()
            if not (is_lost(e) and workflow.patched("script-step-lost")):
                raise  # not a lost heartbeat, or a history from before: the run's outer handler, as it was
            # a heartbeat that stopped: the machine may have slept through the step; as for an agent step, flow_end
            # ends it as a script step ends (flow.end): interrupted when the machine's record says it slept through
            # it (it runs again), else the world's; a try still running ends its own row first
            # the engine's own record, from the failure's type, beside the developer's line two tries are told by
            failure = {"ending": ending_of(e, this.step)} if workflow.patched("ending-record") else {}
            ended = await self._state("flow_end", this.model_copy(update={
                "result": "failed", "problem": str(e.cause or e)[:500], "cause": WORLD, **failure, "lost": True,
                "gave_up": workflow.now().isoformat(), "checked": True}), FlowStepResult)
            assert isinstance(ended, FlowStepResult)
            if ended.ok or ended.message == "waiting":
                # the try ended by its own word: what it owes (what it announces, its events, its handover; a wait
                # and its place) is flow_exec's, asked again for the same attempt, which reads the try's record
                return await self._exec(this)
            return ended
        self._pause_over()
        return done

    async def _exec_until_done(self, this: FlowStepInput, code: bool, placed: bool) -> bool:
        """A script step, run until it is done. One whose command says it waits for an event (its result's `waits`)
        stays open, the run held for the event and holding no place (flow_exec, runlog.await_event): a new wait is
        read once more first, now that it is recorded, so an event that came before it is not missed; then the run
        waits for the `event` signal (activities/flows.py `wake`), with no timer, and the step runs again, reading
        the state anew; so does a start of a coalesced flow meanwhile (`again`: what it reads changed). A signal twice
        only reads it once more: what the step does next is the state's. A step that needs the code takes a place
        again before it reads. Whether the run holds a place afterwards."""
        recorded: tuple[Any, Any] | None = None
        while True:
            self.woken, looked = False, self.looks  # before each read: a signal that comes while it reads is kept
            done = await self._exec(this)
            if not done.waits:
                return placed
            placed = False  # waiting, the run gave its place back
            if (done.waits.get("events"), done.waits.get("match")) != recorded:  # what it says may change, not this
                recorded = (done.waits.get("events"), done.waits.get("match"))
                continue
            self.state = f"{this.step}: {done.message}"
            await self._until(lambda: self.woken or self.looks != looked, "event", done.message)
            if code:
                await self._place(this)
                placed, recorded = True, None  # held for a place meanwhile: its wait is recorded and read again

    async def _fail(self, step_in: FlowStepInput, problem: str, permanent: bool,
                    ending: dict[str, Any] | None = None) -> FlowResult:
        """End the run failed outside any step, with why (`ending`, the record; an execution begun before the record
        sends `problem`, its words); `permanent`: trying again cannot help. `problem` stays the workflow's summary, a
        developer's line."""
        why = {"ending": ending} if ending else {}
        await self._state("flow_close", step_in.model_copy(update={"problem": problem, **why, "permanent": permanent}),
                          FlowStepResult)
        self.state = "failed"
        return FlowResult(state="failed", run_id=self.run_id, summary=problem)

    async def _ask(self, inp: FlowInput, this: FlowStepInput, question: str) -> FlowResult | None:
        """The run needs a person at `this` (a human step, an agent's question, a step that failed the same way again).
        A coalesced flow's run is handed to its own workflow first (the flow's `/one` id stays free; the child records
        the wait itself, so an answer never reaches a run whose workflow does not exist). Else the wait opens in the run
        log (`flow_wait`) and the run waits here, open, until it is answered. A FlowResult when this workflow ends."""
        if inp.coalesce:
            child = f"{inp.ref.workflow_prefix}/{self.run_id}"
            # an agent's question rides along: it lives in no record yet, and the child opens its wait with it
            handed = self.carried.model_copy(update={"again": False, "asks": question,
                                                     "asks_step": this.step if question else ""})
            try:
                await workflow.start_child_workflow(
                    FlowWorkflow.run, inp.model_copy(update={"trigger": "resume", "coalesce": False, "run_id": self.run_id,
                                                             "carried": handed}),
                    id=child, parent_close_policy=workflow.ParentClosePolicy.ABANDON)
            except WorkflowAlreadyStartedError:
                pass  # handed over once already: the run waits there
            self.state = f"goes on in {child}"
            return FlowResult(state="waiting", run_id=self.run_id, summary=f"the run waits in {child}")
        facts = await self._state("flow_wait", this.model_copy(update={"note": question}) if question else this,
                                  WaitFacts)
        assert isinstance(facts, WaitFacts)
        if not facts.ok:  # another workflow took the run over, or it was answered first: the next read says which
            return None
        return await self._wait_for_person(this, facts, inp)

    async def _drive(self, inp: FlowInput, step_in: FlowStepInput) -> FlowResult:
        ref = inp.ref
        if inp.trigger == "resume":
            await self._state("flow_resume", step_in, FlowStepResult)  # "moved" runs no take-over: the id is the run's
        self.written = True  # the resume is in the run log
        paths: RunPaths | None = None
        placed = False  # the run took its run place in this workflow (flow_place)
        while True:
            if self._should_move():  # a step boundary: the run goes on as new onto the current build
                await self._go_on_as_new(inp)
            nxt = await self._state("flow_next", step_in, FlowNext)
            assert isinstance(nxt, FlowNext)
            paths = nxt.paths or paths
            this = step_in.model_copy(update={"step": nxt.step, "attempt": nxt.attempt})
            if nxt.state == "moved":  # another workflow took the run over: the run, its worktree and its report are
                self.state = f"goes on in {nxt.workflow}"  # that one's now
                return FlowResult(state="moved", run_id=self.run_id, summary=f"the run goes on in {nxt.workflow}")
            if self.carried.asks and nxt.step == self.carried.asks_step:
                # an agent's question a coalesced pass handed over: its wait opens here, the session is not run again
                # (a person's step asks through flow_next itself)
                asks = self.carried.asks
                self.carried = self.carried.model_copy(update={"asks": "", "asks_step": ""})
                if nxt.how != "ask":
                    ended = await self._ask(inp, this, asks)
                    if ended is not None:
                        return ended
                    placed = False
                    continue
            if nxt.state == "done":
                self.state = "cleaning"
                if paths is not None and self.carried.agents:  # the run's report, once
                    try:
                        await workflow.execute_activity(
                            "deliver_report", StepInput(repo=ref.repo, paths=paths, run_id=self.run_id),
                            result_type=StepResult,
                            retry_policy=STEP_RETRY,
                            summary="collect and send the run's report")
                    except ActivityError:
                        pass  # a report that couldn't be sent never changes the run's result
                if paths is not None:
                    await workflow.execute_activity(
                        "remove_worktree", StepInput(repo=ref.repo, paths=paths, run_id=self.run_id),
                        result_type=StepResult,
                        retry_policy=STEP_RETRY,
                        summary="remove the run's worktree (keeps unpushed work)")
                await self._state("flow_close", step_in, FlowStepResult)
                self.state = nxt.result
                return FlowResult(state=nxt.result, run_id=self.run_id,
                                  summary=self.carried.failed if nxt.result == "failed" else "")
            if workflow.patched("places-follow-the-code"):  # a run takes a place at its first step that needs the code
                if nxt.how != "ask" and nxt.code and not placed:  # and keeps it until it waits (a person, an event)
                    placed = True
                    await self._place(this)
            elif nxt.how != "ask" and not placed:
                placed = True
                if workflow.patched("run-places"):  # a run begun before the run limit goes on without it
                    await self._place(this)
            if nxt.checkout:
                assert paths is not None
                self.state = "preparing"
                try:
                    prepared = await workflow.execute_activity(
                        "prepare_worktree",
                        StepInput(repo=ref.repo, paths=paths, process=ref.process, start_ref=nxt.start_ref),
                        result_type=StepResult, retry_policy=STEP_RETRY,
                        cancellation_type=workflow.ActivityCancellationType.WAIT_CANCELLATION_COMPLETED,
                        summary="fresh worktree and the repo's setup")
                    unready = "" if prepared.ok else prepared.message or "the worktree could not be prepared"
                    permanent = prepared.permanent
                    unprepared = named(prepared.ending, nxt.step) if prepared.ending else {}
                except ActivityError as e:  # the setup failed on every try
                    if isinstance(e.cause, CancelledError):
                        raise
                    unready = str(e.cause or e)[:500]
                    permanent = isinstance(e.cause, ApplicationError) and e.cause.non_retryable
                    unprepared = ending_of(e, nxt.step)
                if unready:
                    if workflow.patched("ending-record"):
                        return await self._unprepared(ref, paths, step_in, unready, permanent, unprepared)
                    return await self._unprepared(ref, paths, step_in, unready, permanent)
            self.state = f"{nxt.step} ({nxt.how})"
            if nxt.how == "ask":  # a person's step, or a step that failed the same way again (what it asks)
                ended = await self._ask(inp, this, nxt.question)
                if ended is not None:
                    return ended
                placed = False  # flow_answer put the run back to wait for a place, as an event wait does
                continue
            self.carried = self.carried.model_copy(update={"failed": ""})  # another step runs: not the failed one
            if nxt.after_world:  # the world failed its last try: a pause first, then the same step (no try of the change)
                self.state = f"{nxt.step}: tried again after a failure outside the change"
                await workflow.sleep(timedelta(seconds=nxt.world_pause))
                self.state = f"{nxt.step} ({nxt.how})"
            if nxt.how == "exec":
                if workflow.patched("step-waits-on-events"):  # a step that waits for an event holds nothing meanwhile
                    placed = await self._exec_until_done(this, nxt.code, placed)
                else:
                    await self._exec(this)
                continue
            self.spend_on = False  # before each read: a signal that comes while it reads is kept, not lost
            held = await self._state("flow_hold", this, FlowHold)
            assert isinstance(held, FlowHold)
            while not held.go:
                self.state = f"{nxt.step}: {held.says}"
                await self._until(lambda: self.spend_on, "spend", held.says)  # a missed one: the upkeep pass sends it again
                self.spend_on = False
                held = await self._state("flow_hold", this, FlowHold)
                assert isinstance(held, FlowHold)
            self.state = f"{nxt.step} ({nxt.how})"
            began = await self._state("flow_begin", this, FlowStepResult)
            assert isinstance(began, FlowStepResult)
            if not began.ok:
                continue  # a blocking action failed (the step is recorded failed) or the cost cap ended the run
            this = this.model_copy(update={"discussed": began.discussed})  # flow_check and flow_end read it too
            assert paths is not None
            self.carried = self.carried.model_copy(update={"agents": True})
            problem, cause, asks = "", "", ""
            ending: dict[str, Any] = {}  # why the step ended badly, as its record (`ending-record`)
            lost, gave_up = False, ""
            prompt, resume, fallback = nxt.prompt, nxt.resume, nxt.fallback_prompt  # a person's answer continues its session
            done = began.discussed  # a person's own session did this step's work
            turns, asked_again = 0, False
            # one rule for going again: a check that fails some new way goes back to the agent, one that fails the
            # same way again asks the person (flow.check)
            once = workflow.patched("once-per-cause")
            recorded = workflow.patched("ending-record")  # the step's record goes to flow_end, not its words
            while True:  # the agent works; its `after` checks run; a failing one goes back to it, within its bounds
                result = "ok"
                if not done:  # a discussion already did this step's first turn
                    try:
                        session = await workflow.execute_activity(
                            "run_agent_session",
                            StepInput(repo=ref.repo, paths=paths, prompt=prompt, model=nxt.model,
                                      edits_rules=nxt.edits_rules, read_only=nxt.read_only, run_id=self.run_id,
                                      step=nxt.step, resume_from="" if resume else nxt.resume_from,
                                      fallback_prompt=fallback, resume=resume),
                            result_type=StepResult, **AGENT_OPTIONS,
                            summary=f"agent: {prompt.splitlines()[0][:80]}")
                        self._pause_over()
                        if not session.ok and session.feedback and not asked_again:  # no result: once more, same session
                            asked_again = True
                            prompt, fallback, resume = session.feedback, f"{nxt.prompt}\n\n{session.feedback}", True
                            continue
                        result = "ok" if session.ok else "failed"  # not ok: the agent ran but could not do its work
                        problem, cause = ("", "") if session.ok else (session.message, session.cause)
                        if recorded and not session.ok:
                            ending = named(session.ending, nxt.step)
                        asks = session.question if session.status == "blocked" else ""
                    except ActivityError as e:  # the world's (not the change's)
                        self._pause_over()
                        result = "failed"
                        lost = is_lost(e)  # a heartbeat that stopped: the machine may have slept through it
                        gave_up = workflow.now().isoformat()
                        # the developer's line stays: two tries are told apart by it (flow.failure_cause), as before
                        problem, cause = str(e.cause or e)[:500], WORLD
                        if recorded:
                            ending = ending_of(e, nxt.step)
                            cause = ending["cls"] or WORLD
                done = False
                if result != "ok" or asks:
                    break
                checked = await self._state("flow_check", this, FlowCheck)
                assert isinstance(checked, FlowCheck)
                if checked.ok:
                    break
                if once:
                    if checked.capped:  # the run's cost cap: a person's limit, no more turns
                        result, problem = "failed", f"{checked.why}\n(the run's cost cap is reached)"
                        if recorded:
                            ending, cause = checked.ending, checked.ending.get("cls", "")
                        break
                    if checked.asks:  # it failed the same way again: the person says continue or stop
                        asks = checked.asks
                        break
                    prompt, fallback, resume = checked.feedback, f"{nxt.prompt}\n\n{checked.feedback}", True
                    continue
                turns += 1
                if turns > checked.retries or checked.capped:
                    stopped = ("the run's cost cap is reached" if checked.capped else
                               f"{checked.retries} sends back did not satisfy it")
                    result, problem = "failed", f"{checked.why}\n({stopped})"
                    if recorded:
                        ending, cause = checked.ending, checked.ending.get("cls", "")
                    break
                prompt, fallback, resume = checked.feedback, f"{nxt.prompt}\n\n{checked.feedback}", True
            if asks:  # blocked: the run waits for the person's answer with the step open, as at a human step
                ended = await self._ask(inp, this, asks)
                if ended is not None:
                    return ended
                placed = False
                continue
            ended_step = await self._state("flow_end", this.model_copy(update={
                "result": result, "problem": problem, "ending": ending, "cause": cause, "lost": lost,
                "gave_up": gave_up, "checked": result == "ok" or bool(problem) or bool(ending)}),
                FlowStepResult)
            assert isinstance(ended_step, FlowStepResult)
            if ended_step.interrupted:
                continue  # the machine slept through it: no verdict; flow_next runs the step again
            self.carried = self.carried.model_copy(update={"failed": problem if result != "ok" else ""})
