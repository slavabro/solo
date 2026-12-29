"""A test's worker made the engine's current build, and serving: what every face's wait on a run's record
(recorded.confirmed) asks first, so a test that acts right after its worker starts reads what it acted on."""

from __future__ import annotations

import asyncio
import unittest
from typing import Any, Callable

from temporalio.client import Client
from temporalio.worker import (ActivityInboundInterceptor, ActivityOutboundInterceptor, ExecuteActivityInput,
                               Interceptor)

from engine.settings import EngineSettings


async def current(case: unittest.TestCase, client: Client, settings: EngineSettings, build: str) -> None:
    """Route new runs to `build` (the version exists once its worker has polled), then wait until the server lists a
    worker polling the queue."""
    from engine import recorded
    from engine.cli import COMMANDS, parser

    args = parser().parse_args(["set-current", "--build-id", build])
    for _ in range(50):
        try:
            await COMMANDS["set-current"](client, settings, args)
            break
        except Exception:  # noqa: BLE001
            await asyncio.sleep(0.2)
    else:
        case.fail("the worker's build never became current")
    for _ in range(50):
        if await recorded.serving(client):
            return
        await asyncio.sleep(0.2)
    case.fail("no worker polls the engine's queue")


class Ends(Interceptor):
    """Each activity that ends in a test's worker (and each beat of one still running), as an event a test waits on.
    Everything a run changes in the engine's state (the run log, the case log, a step's files) it changes in an
    activity, so what a test waits for is looked at again after each end and at no other time (`until`)."""

    def __init__(self) -> None:
        self._waiting: set[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = set()

    def heard(self) -> None:
        """An activity ended (or beat): every wait looks again. From the worker's loop or an activity's thread."""
        for loop, event in list(self._waiting):
            loop.call_soon_threadsafe(event.set)

    def intercept_activity(self, next: ActivityInboundInterceptor) -> ActivityInboundInterceptor:
        ends = self

        class Outbound(ActivityOutboundInterceptor):
            def heartbeat(self, *details: Any) -> None:
                ends.heard()  # a long step is heard too: only a silence as long as the bound fails a wait
                super().heartbeat(*details)

        class Inbound(ActivityInboundInterceptor):
            def init(self, outbound: ActivityOutboundInterceptor) -> None:
                super().init(Outbound(outbound))

            async def execute_activity(self, input: ExecuteActivityInput) -> Any:
                try:
                    return await self.next.execute_activity(input)
                finally:
                    ends.heard()

        return Inbound(next)

    async def until(self, holds: Callable[[], Any], says: str, bound: float) -> Any:
        """What `holds()` (read on a thread) gives once it is true: looked at now, then again after each activity end
        or beat. `bound`: the one liveness bound (engine.toml's heartbeat_timeout_seconds); a wait that hears nothing
        for that long fails, saying `says`: it turns a hang into a failure and decides nothing else."""
        event = asyncio.Event()
        me = (asyncio.get_running_loop(), event)
        self._waiting.add(me)
        try:
            while True:
                event.clear()  # before the look: an end during it is not missed
                if got := await asyncio.to_thread(holds):
                    return got
                try:
                    await asyncio.wait_for(event.wait(), bound)
                except TimeoutError:
                    raise AssertionError(f"never came: {says} (nothing was heard for {bound:g} s)") from None
        finally:
            self._waiting.discard(me)


PERSON = ("person", "agent-question", "paused")
SETTLE = 120.0  # seconds: the bound a test's wait for a workflow's result has always had  # flow.PERSON_KINDS: the waits only a person moves


async def settled(client: Client, ends: Ends, workflow_id: str, bound: float) -> dict[str, Any]:
    """How a workflow's run stands once it settles: the workflow's result once it ends, or, while its run waits for a
    person, `{"state": "waiting", "run_id", "step", "kind"}` as `flow.wait_of` reads it: a waiting run's workflow stays
    open until the run ends, so its result is not what tells a wait. Each is an event (the workflow's close, an activity's
    end); `bound` is the one liveness bound `Ends.until` takes."""
    from engine.factory import flow, runlog

    def waits() -> dict[str, Any] | None:
        run = runlog.of_workflow(workflow_id)
        if run is None or run.ended:
            return None
        wait = flow.wait_of(run)
        if wait is None or wait.kind not in PERSON:
            return None
        return {"state": "waiting", "run_id": run.id, "step": wait.step, "kind": wait.kind, "summary": wait.says}

    async def waited() -> dict[str, Any]:
        while True:
            try:
                got: dict[str, Any] = await ends.until(waits, f"{workflow_id} to wait for a person", bound)
                return got
            except AssertionError:  # a silence as long as the bound: a step whose heartbeat was lost is one, until
                continue            # Temporal's own timeout ends it and the workflow goes on (its close ends this)

    ended = asyncio.ensure_future(client.get_workflow_handle(workflow_id).result())
    waiting = asyncio.ensure_future(waited())
    try:  # the bound `result` always had: a workflow that neither ends nor waits fails the test, never hangs it
        done, _ = await asyncio.wait((ended, waiting), timeout=SETTLE, return_when=asyncio.FIRST_COMPLETED)
        if not done:
            raise AssertionError(f"{workflow_id} neither ended nor waited for a person in {SETTLE:g} s")
        got = (ended if ended in done else waiting).result()
    finally:
        for task in (ended, waiting):
            task.cancel()
    return got.model_dump() if hasattr(got, "model_dump") else dict(got)
