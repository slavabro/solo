"""A person's pause of a step's running work (Temporal's Activity pause), the same for every step activity
(workflows/flow.py `STEP_ACTIVITIES`, retried only by `PAUSABLE`): the guard every one of them calls first
(`after_pause`), the cancel that is a pause (`paused`), and the paused exit (`stop_for_pause`). The run log's mark is a
projection of Temporal's pause (`reconcile` repairs it); the workflow is told by Signal for its own copy."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any, NoReturn

from temporalio import activity
from temporalio.exceptions import ApplicationError

from factory_runtime.temporal import liveness
from engine.factory import endings, runlog
from engine.models import PauseNote


async def _projected(fn: Callable[..., Any], *args: Any) -> None:
    """A run-log write that projects Temporal's state (the pause mark): a failure is logged, never raised, and left to
    `reconcile`, which makes the mark equal what Temporal holds."""
    try:
        await asyncio.to_thread(fn, *args)
    except Exception as e:  # noqa: BLE001 — a projection never fails the step
        activity.logger.warning("the pause mark was not written (reconcile repairs it): %s", str(e)[:200])


async def _signal(name: str, note: PauseNote) -> None:
    """Tell the step's workflow of a pause or its end, through the client the worker gives its activities. A Signal not
    sent is logged: the run log's mark still says it, and the workflow's copy is shown again at its next wait."""
    try:
        await activity.client().get_workflow_handle(activity.info().workflow_id or "").signal(name, note)
    except Exception as e:  # noqa: BLE001 — a copy for Temporal's tools never fails the step
        activity.logger.warning("the workflow was not told %s: %s", name, str(e)[:200])


async def after_pause(run_id: str, step: str) -> bool:
    """The guard, before anything starts: whether this attempt goes on after a person's pause. The only retry of a step
    activity is the one a pause makes (`PAUSABLE`), so an attempt after the first runs only when the previous attempt's
    last heartbeat details say `paused_at` it; any other is a lost try, the non-retryable `Lost` (`is_lost` counts it as
    the lost heartbeat it replaces). It reads Temporal's record alone, so it cannot fail on its own."""
    info = activity.info()
    if info.attempt <= 1:
        return False
    mark = info.heartbeat_details[0] if info.heartbeat_details else None
    if not (isinstance(mark, dict) and mark.get("paused_at") == info.attempt - 1):
        lost(step)
    await _projected(runlog.unpause, run_id, step)
    await _signal("step_unpaused", PauseNote(step=step))
    return True


def lost(step: str) -> NoReturn:
    """A try after a lost one is refused: the non-retryable `Lost`, with the engine's record of a step gone silent."""
    record = endings.plain(endings.EngineSource().ending(endings.EngineFact(step, "silent")), quote=False)
    raise ApplicationError("the session was lost: its heartbeat stopped", record, type="Lost", non_retryable=True)


def paused() -> bool:
    """Whether the cancel that reached this activity is a pause (Temporal's Activity pause, from any face or its UI)."""
    details = activity.cancellation_details()
    return details is not None and details.paused


async def stop_for_pause(run_id: str, step: str, says: str, word: dict[str, Any]) -> NoReturn:
    """The paused exit, once the step's work has stopped: the attempt is beaten once more with `paused_at` (every beat
    after it too: Temporal carries the last details to the next attempt), the mark turns `paused`, the workflow is told,
    and the retryable `Paused` ends the attempt; the server holds the retry until the unpause."""
    info = activity.info()
    mark = {**word, "paused_at": info.attempt}
    liveness.says(lambda: mark)
    activity.heartbeat(mark)
    await _projected(runlog.pause_stopped, run_id, step, info.activity_id)
    await _signal("step_paused", PauseNote(step=step, says=says))
    record = endings.plain(endings.EngineSource().ending(endings.EngineFact(step, "paused")), quote=False)
    raise ApplicationError(f"paused by a person; {says}", record, type="Paused", non_retryable=False)  # engine.paused:
    # no one's failure: a pause ends no step, and the server holds its retry until the unpause
