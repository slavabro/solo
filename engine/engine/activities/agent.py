"""The agent session: a supervised process, not model calls inside workflow code (docs/designs/engine.md, section 3).

- One session per worktree: an exclusive lock, held for the whole session. A stale agent a dead worker left behind
  (the pidfile names it, with its start time) is stopped before the new one starts; a session still unwinding is
  waited for until it ends (its end releases the lock), beating meanwhile, with no time of its own.
- Its own process group, killed as a group on cancel; the activity ends only once the group is gone (the workflow
  waits: WAIT_CANCELLATION_COMPLETED).
- Temporal's timeouts are server wall-clock timers; the worker keeps the machine awake meanwhile (engine/awake.py).
- A heartbeat every 30 s with progress, which is also how a cancel arrives. A sleep is the machine's, not the
  step's: the worker keeps its record (engine/sleeps.py) and the step's end reads it (activities/flows.py).
- No wall time bounds the session: the client bounds its own requests, and what it is doing is read from its own record
  in that same loop (agentresult.Heard): kept for the faces, and a call past the timeout it declared asks the person,
  stop or keep waiting. An agent that exits failed (`AgentFailed`) or is stopped by a signal (`AgentInterrupted`) is
  the world's failure, not the change's: Temporal tries a session once (workflows/flow.py `AGENT_OPTIONS`), and the
  flow runs the step again in its own session, once for each cause. Whatever the way out (done, cancel, signal, stuck)
  what the agent printed is settled into the run's digest first, so a stopped step keeps what it was doing.
- A failing call the session makes again, failing the same way, with nothing changed between (agentresult.Repeats,
  read from its own record as the heartbeat loop runs) is a cause under the one rule: the first time it is stopped and
  resumed in its own session, told so; the same again in the step asks the person (flow.stuck). No time decides it.
- A flow step's session is kept by its ID (sfactory/agentsession.py) before the process starts when the factory names
  it, else as soon as the client's output reports it, so a worker that dies loses nothing. A check sent back resumes
  the step's own session by that ID; a revision the newest of its own and the step it revises. A resume that exits
  failed having changed nothing runs once more, fresh: no client's error text is read.
- A flow step's agent returns its result through the client's structured output (agentresult.SCHEMA): done, or blocked
  with a question, which the workflow takes to the person. None is the contract's failure (runlog.CONTRACT), with the
  prompt that asks the same session once more (agentresult.ASK_AGAIN): the workflow asks it, once.
- A person's pause is Temporal's Activity pause (ops.pause_run): the beat that returns it cancels the session with
  `cancellation_details().paused`; the session stops as a cancel stops it, its digest settled, the attempt is beaten
  once more with `paused_at` (Temporal carries heartbeat details to the next attempt), the pause mark turns `paused`,
  the workflow is told (`step_paused`) and the retryable `Paused` ends the attempt; the server holds the retry until the
  unpause. The only retry of a step is that one (workflows/flow.py `PAUSABLE`): an attempt after the first whose
  previous one does not say `paused_at` is a lost try (`Lost`, before anything starts); one that does says
  `step_unpaused` and goes on in the step's own session.
"""

from __future__ import annotations

import asyncio
import codecs
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, NoReturn

from temporalio import activity
from temporalio.exceptions import ApplicationError

from engine import process
from engine.activities.repo import _repo_config, run_env
from factory_runtime.temporal import liveness
from factory_runtime.temporal.liveness import heard as said_now
from engine.factory import (agentresult, agentsession, config, designscope, endings, endingsources, outputs, rulesguard,
                            runlog, runner)
from engine.factory import flow as factory_flow
from engine.models import PauseNote, StepInput, StepResult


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
    raise ApplicationError(f"paused by a person; {says}", record, type="Paused", non_retryable=False)  # the fallback,
    # step named: a pause ends no step, and the server holds its retry until the unpause


def _raise(message: str, type_: str, ending: endings.Ending, non_retryable: bool = False) -> NoReturn:
    """Every ApplicationError this activity raises carries its record, without the quote (no words in history)."""
    raise ApplicationError(message, endings.plain(ending, quote=False), type=type_, non_retryable=non_retryable)


def _ended(step: str, how: str, lines: int, evidence: Path | None = None, result: agentresult.AgentResult | None = None,
           fmt: str = "", **more: str) -> endings.Ending:
    """The agent's own record of how its session ended (endingsources.AgentSource), its words read per client."""
    return endingsources.AgentSource().ending(endingsources.AgentFact(
        step, how, lines, last_words=result.last_words if result else "", stated=result.stated if result else "",
        fmt=fmt, evidence=str(evidence or ""), **more))


@activity.defn(name="run_agent_session")
async def run_agent_session(inp: StepInput) -> StepResult:
    if inp.run_id and inp.step and await after_pause(inp.run_id, inp.step):
        inp = inp.model_copy(update={"resume": True})  # it goes on in its own session, told so
    elif not (inp.run_id and inp.step) and activity.info().attempt > 1:  # a bare session has no pause: a lost try
        lost(inp.step)
    worktree = Path(inp.paths.worktree)
    if not worktree.is_dir():
        _raise(f"no worktree at {worktree}", "WorktreeMissing", endingsources.StepSource().ending(endingsources.StepFact(
            inp.step, "no_worktree", runlog.WORLD, endingsources.excerpt_lines(Path(inp.repo)))))

    main = _repo_config(inp.repo, worktree.name)
    # the fence, the lenses and the replacements are what the default branch says, and which branch that is the project's word
    # (its main checkout), never the branch the agent works on
    wcfg = await asyncio.to_thread(config.trusted, worktree, main.default_branch, worktree.name)
    kept = bool(inp.run_id and inp.step)  # a flow step: its session is kept by ID (a bare session has none to keep)
    # the rules files the run's approved design declares are its to write (decision 3), and no other rule
    allowed = await asyncio.to_thread(designscope.allowed, inp.run_id, worktree, main.default_branch)
    attempt = activity.info().attempt  # Temporal's, one try (STEP_RETRY): named in the log
    own = inp.resume  # sent back, answered, or run again after the world failed it: it goes on in its own session
    wanted = own or bool(inp.resume_from)

    def choose(fresh: bool) -> agentsession.Choice:
        if not kept:
            return agentsession.Choice("", False, "")
        return agentsession.choose(inp.run_id, inp.step, inp.resume_from, own, wcfg.agent_client,
                                   bool(wcfg.agent_resume_args), bool(wcfg.agent_session_args), fresh)

    def resolve(chosen: agentsession.Choice, told: str = "") -> tuple[list[str], dict[str, str]] | None:
        # resumed: the prompt continues it; wanted and not resumed: the fresh one carries what it needs; `told`: what
        # its own session is told as it goes on
        prompt = told or (inp.prompt if chosen.resume or not wanted else inp.fallback_prompt or inp.prompt)
        result: tuple[list[str], dict[str, str]] | None = runner.agent_invocation(
            wcfg, prompt, worktree, run_env(main, inp.paths, worktree.name), inp.model,
            dirs=(str(outputs.root() / Path(inp.paths.log).stem),),  # where the step is told to save its files (the report's brief is one)
            read_only=inp.read_only,
            edits_rules=inp.edits_rules,  # the project's rules are not writable; a block that keeps skills true may write those
            session=chosen.session, resume=chosen.resume,  # by the client's own `[agent] session_args` / `resume_args`
            result=kept,  # a flow step returns its result (`[agent] result_args`)
            allowed=allowed,
        )
        return result

    chosen = await asyncio.to_thread(choose, False)
    lines = wcfg.logs.excerpt_lines  # the bound of every quote this step's record holds

    def missing() -> NoReturn:
        _raise("the agent command is not on PATH", "AgentMissing",
               _ended(inp.step, "missing", lines, client=wcfg.agent_client), non_retryable=True)

    invocation = await asyncio.to_thread(resolve, chosen)
    if invocation is None:
        missing()

    lock = process.WorktreeLock(worktree)
    stale = await asyncio.to_thread(process.kill_stale, worktree)  # an agent a dead worker or attempt left running
    if not await asyncio.to_thread(lock.acquire):  # a previous attempt still unwinding: its end lets this one in
        with open(inp.paths.log, "a") as log:
            log.write(f"\nfactory engine: waiting for the session that holds {worktree} to end\n")
        liveness.says(lambda: said_now("waiting for the worktree's earlier session to end", Path(inp.paths.log)))
        await lock.held()  # its end is the event; the worker beats for it meanwhile (factory_runtime/temporal/liveness.py)
    out_path = runner.agent_raw_path(Path(inp.paths.log))  # what the client printed; settled into the digest below
    log_path = Path(inp.paths.log)
    folder = outputs.root() / log_path.stem
    started = time.time()
    before = await asyncio.to_thread(outputs.snapshot, worktree)  # what "the step produced something" is judged against
    # the rules as they stand as the step begins: what it changes is measured from here, never from how far the branch lags main
    rules_before = await asyncio.to_thread(rulesguard.snapshot, worktree, wcfg, inp.edits_rules)
    stop: str | None = None  # why the engine stopped the agent: cancelled, signal or stuck; None when it ended on its own
    # a failing call made again with nothing changed (agentresult.Repeats) is a cause: read from the session's own
    # record, for a flow step whose session can be told and go on
    watch = kept and bool(wcfg.agent_resume_args)
    fact = ""
    code: int | None = None
    result = agentresult.AgentResult(message="")

    def keep(session: str) -> None:
        if kept:
            agentsession.keep(inp.run_id, inp.step, wcfg.agent_client, session)

    def tell(said: str) -> None:
        """A revision's step says which session it ran in (its note, as it ends)."""
        if kept and inp.resume_from and said:
            path = agentsession.how(inp.run_id, inp.step)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(said)

    try:
        while True:  # once; a resume that failed having changed nothing once more, fresh
            argv, env = invocation
            began_at = out_path.stat().st_size if out_path.exists() else 0  # one file holds every step's output: this one's starts here
            await asyncio.to_thread(keep, chosen.session)  # named before it starts: a dead worker loses nothing
            await asyncio.to_thread(tell, chosen.said)
            reported = bool(chosen.session)
            repeats = agentresult.Repeats(wcfg.agent_result)
            heard, heard_at, heard_ts = agentresult.Heard(wcfg.agent_result, env), time.monotonic(), runlog.now()
            overdue = False  # the bound the state it was last heard in declared has passed with nothing since
            asked_for: set[str] = set()  # the overdue states asked about, once each in this session
            decode = codecs.getincrementaldecoder("utf-8")(errors="replace").decode  # a character cut between reads

            def settle() -> agentresult.AgentResult:
                """A small file write, called straight (never awaited): a second cancel cannot skip it."""
                return runner.settle_agent_output(wcfg, log_path, stop, began_at, attempt)

            with open(inp.paths.log, "a") as log:
                log.write(f"\nfactory engine: attempt {attempt}"
                          + (f", stopped a stale agent (pid {stale})" if stale else "")
                          + f"\n$ {' '.join(argv)}  (output → {out_path})\n")
            proc = await asyncio.create_subprocess_exec(
                *argv, cwd=worktree, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True
            )
            assert proc.stdout is not None
            await asyncio.to_thread(process.write_pidfile, worktree, proc.pid)

            def word(proc: asyncio.subprocess.Process = proc) -> dict[str, Any]:
                """What its session was last heard doing, and when: each beat carries it, the faces read it there
                (factory_runtime/temporal/liveness.py, ops.run_heard)."""
                said = said_now(heard.doing.what if heard.reads else "its session at work", out_path,
                                pid=proc.pid, seconds=int(time.time() - started))
                return said | {"at": heard_ts, "overdue": overdue} if heard.reads else said
            liveness.says(word)
            try:
                with open(out_path, "ab") as out:
                    while True:  # what the session prints, read as it prints it: its own events, never a clock
                        doing = heard.doing  # the bound its state declared, if any and not yet asked about
                        due = None if not heard.reads or doing.bound_ms is None or doing.key in asked_for else \
                            max(0.0, heard_at + doing.bound_ms / 1000 - time.monotonic())
                        try:
                            chunk = await asyncio.wait_for(proc.stdout.read(65536), timeout=due)
                        except asyncio.TimeoutError:  # that bound passed with nothing heard: asked once, it works on
                            asked_for.add(doing.key)
                            overdue = True
                            await asyncio.to_thread(_heard, inp.run_id, inp.step, doing, heard_ts, True)
                            continue
                        if not chunk:  # it ended
                            code = await proc.wait()
                            stop = "signal" if code < 0 else None  # killed from outside: a shutdown, a reboot, a stop
                            break
                        out.write(chunk)
                        out.flush()
                        if kept and not reported:  # the client names its own session: kept once its output says it
                            reported = await asyncio.to_thread(_keep_reported, wcfg.agent_result, out_path, began_at, keep)
                        if heard.reads:
                            text = decode(chunk)
                            if heard.feed(text):
                                heard_at, heard_ts, overdue = time.monotonic(), runlog.now(), False
                                await asyncio.to_thread(_heard, inp.run_id, inp.step, heard.doing, heard_ts, False)
                            if watch and (fact := repeats.feed(text)):
                                stop = "stuck"
                                break
            except asyncio.CancelledError:
                if not (kept and paused()):
                    stop = "cancelled"  # a person or the engine cancelled
                    raise
                stop = "paused"  # a person paused the step: stop the group, keep the work, wait to be run again
            finally:
                result = settle()  # first: nothing awaited before it can be cancelled away
                agentsession.withdraw(inp.run_id, inp.step, agentsession.OVERDUE)  # the session is over: none stands
                keep(result.session or chosen.session)
                # Background processes the agent left behind (a dev server, a watcher) go with the session.
                await asyncio.to_thread(process.kill_group, proc.pid, None if stop is None else 0.0)
                await asyncio.to_thread(process.clear_pidfile, worktree, proc.pid)
            if stop == "paused":
                await stop_for_pause(inp.run_id, inp.step, f"output {out_path}",
                                     said_now("paused by a person", out_path))
            if stop == "stuck":
                with open(inp.paths.log, "a") as log:
                    log.write(f"\nfactory engine: {fact}\n")
                asks = await asyncio.to_thread(factory_flow.stuck, inp.run_id, inp.step, fact)
                if asks:  # the same again in this step: the person says go on or stop
                    return StepResult(ok=True, message=fact, status="blocked", question=asks)
                chosen = agentsession.Choice(result.session or chosen.session, True, "")  # its own session, told
                again = await asyncio.to_thread(resolve, chosen, factory_flow.stuck_feedback(fact))
                if again is None:
                    missing()
                invocation, stop = again, None
                continue
            if not (chosen.resume and stop is None and code != 0) or \
                    await asyncio.to_thread(runner.did_work, worktree, before, [folder], started):
                break
            with open(inp.paths.log, "a") as log:
                log.write(f"\nfactory engine: resuming session {chosen.session} exited {code} having changed nothing: "
                          "once more, in a fresh session\n")
            chosen = await asyncio.to_thread(choose, True)
            again = await asyncio.to_thread(resolve, chosen)
            if again is None:
                missing()
            invocation = again
    finally:
        lock.release()
    assert code is not None  # a cancel was raised above; every other way out has an exit code
    # what the client printed is the evidence: flow_end reads its words back from it, in the client's own format
    # this attempt's part of it, kept under its own name: one raw file holds the whole run's
    def evidence() -> Path:
        kept: Path = runner.attempt_evidence(log_path, f"{inp.step}.agent", since=began_at)
        return kept

    if stop == "signal":  # not the agent's own failure, worth a retry
        _raise(f"the agent was stopped by signal {-code}; output {out_path}", "AgentInterrupted",
               _ended(inp.step, "signalled", lines, await asyncio.to_thread(evidence), result, wcfg.agent_result))
    if code != 0:  # the agent crashed (an API error, a limit): the world's, tried again after a pause
        _raise(f"the agent exited with {code}; output {runner.agent_output_path(log_path)}", "AgentFailed",
               _ended(inp.step, "exited", lines, await asyncio.to_thread(evidence), result, wcfg.agent_result))
    changed = await asyncio.to_thread(
        lambda: rulesguard.violations(worktree, wcfg, rules_before, inp.edits_rules, rulesguard.remote_tip(worktree, main.default_branch),
                                      allowed))
    if changed:  # by any route: a tool, git plumbing, a ref moved: what judges the work is not the step's to change
        said = "the step changed the project's rules, which no step may: " + ", ".join(changed)
        with open(inp.paths.log, "a") as log:
            log.write(f"\n{endingsources.LOGGED}{said}\n")
        return StepResult(ok=False, message=said, cause=runlog.CHANGE, ending=endings.plain(_ended(
            inp.step, "changed_rules", lines, log_path, listed=", ".join(changed)), quote=False))
    if result.denials:
        worked = await asyncio.to_thread(runner.did_work, worktree, before, [folder], started)
        said = agentresult.blocked(result.denials, *runner.session_rules(wcfg, inp.read_only), runner.FLOW_DENIED, worked)
        with open(inp.paths.log, "a") as log:
            log.write(f"\n{endingsources.LOGGED}{said}\n")
        if wcfg.agent_on_denied == "fail" and not worked:
            # nothing produced: failed naming what was refused. The step's setup refused it (its allowed tools), not
            # the world: a retry changes nothing, so it is the contract's and goes to a person at once
            return StepResult(ok=False, message=said, cause=runlog.CONTRACT, ending=endings.plain(_ended(
                inp.step, "refused", lines, log_path, listed=said), quote=False))
    took = f"agent finished in {int(time.time() - started) // 60} min"
    if not kept:
        return StepResult(ok=True, message=took)
    if result.answer is None:
        said = "the agent ended without returning the step's result (done, or blocked with its question)"
        with open(inp.paths.log, "a") as log:
            log.write(f"\nfactory engine: {said}\n")
        return StepResult(ok=False, message=said, cause=runlog.CONTRACT, feedback=agentresult.ASK_AGAIN,
                          ending=endings.plain(_ended(inp.step, "no_result", lines, await asyncio.to_thread(evidence),
                                                      result, wcfg.agent_result), quote=False))
    if result.answer.status == "blocked":
        with open(inp.paths.log, "a") as log:
            log.write(f"\nfactory engine: the agent is blocked and asks: {result.answer.question}\n")
    return StepResult(ok=True, message=took, status=result.answer.status, question=result.answer.question)


def _heard(run_id: str, step: str, doing: agentresult.Doing, at: str, overdue: bool) -> None:
    """The session was heard (its heartbeat carries what, for the faces). Heard again, an overdue question goes (the
    state it asked about has moved on); overdue, the bound its own call declared has passed with nothing since: the
    person is asked to stop the run or keep waiting (its session works on meanwhile)."""
    if not overdue:
        agentsession.withdraw(run_id, step, agentsession.OVERDUE)
        return
    if not agentsession.asked(run_id, step):  # a question already waiting is the one the person answers
        agentsession.ask(run_id, step, overdue_question(doing, at), agentsession.OVERDUE)


def overdue_question(doing: agentresult.Doing, at: str) -> str:
    bound = f"{(doing.bound_ms or 0) / 1000:g} s"
    return (f"Nothing heard from its session since {at}: {doing.what}, which declared it would end within {bound}. "
            "Stop the run, or keep waiting?")


def _keep_reported(fmt: str, out_path: Path, since: int, keep: Callable[[str], None]) -> bool:
    """The session ID the client's output reports so far (from `since`), kept; whether there was one."""
    try:
        with open(out_path, "rb") as f:
            f.seek(since)
            text = f.read().decode(errors="replace")
    except OSError:
        return False
    session = agentresult.read(fmt, text).session
    keep(session)
    return bool(session)
