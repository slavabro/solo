# #781: Flows built on Temporal's own primitives: waits, answers, timers, retries, versioning and monitoring taken from Temporal wherever they fit

**Design:** drafting

## Description

Flows are the heart of Solo and they run on Temporal, but the engine rebuilds several things Temporal already has, and
the gaps showed on 26 Dec: task 754 ("Images on a new task") asked its question at 15:45 and nobody was told; Temporal
said the run's workflow was "Completed" while the run waited; each answer started a new workflow after a check made
outside Temporal, and the run looped. This design decides, part by part (ten questions, D1 to D10), what the flow
engine takes from Temporal and what it keeps, each with its options, the Temporal reference it rests on, the choice
and why, the migration from today, and ends in the follow-up tasks that build it. It builds nothing itself: its
Files table and checklist are what those follow-up tasks change, one letter each (T1 to T9).

## Files to Create/Modify

What the follow-up tasks change, file by file. `[T1]` to `[T9]` name the task (section "The follow-up tasks"); this
design's own build changes none of them. What does not change is listed in "What does not change".

| # | File | Action | Description |
|---|---|---|---|
| 1 | `engine/engine/models.py` | Modify | [T1] `AnswerInput` (with `run_id`; `who` required), `Answered`, `WaitFacts`, `Carried` (one object each); `FlowInput` gains `carried` and `handed_by`; `Trigger` gains `adopt` (a start that takes over a waiting run) and `moved` (the same run in a new execution); `resume` keeps its meaning; the `answer` trigger and its three fields leave in T9 |
| 2 | `engine/engine/workflows/flow.py` | Modify | [T1] the wait stays inside the run's workflow: the `answer` Update with its validator, the wait loop, both continue-as-new safe points with `moving` and the carried locals, `ending` set before every drain of handlers, `placed` reset after a person's wait, a coalesced flow's hand-off of a waiting run to its own workflow; [T2] `FactoryWait` and the current details at every wait (`_wait_for_person` and `_until`), the wait in the existing `status` Query; [T3] the reminder timer and its failure path |
| 3 | `engine/engine/activities/flows.py` | Modify | [T1] `flow_answer` (the one place an answer is checked and written; it returns the recorded answer when the wait already has one), `flow_adopt` (a start takes the run over under the run log's lock), `flow_wait` returns `WaitFacts` and only reads a wait that is already open; [T3] `flow_remind` (emits `run.late` for every run, writes the reminder to the run log, returns the next gap) |
| 4 | `engine/engine/ops.py` | Modify | [T1] `answer_flow` is one Update-with-Start call and returns the `Answered` the workflow gave; `adopt_waits` in `reconcile` starts a workflow for each run the run log shows waiting with none open; [T2] `ensure_namespace` registers the new attribute, and `reconcile` reports a `FactoryWait` with no wait in the run log; [T4] `move_upkeep` also tells open flow runs on an older build |
| 5 | `engine/engine/attributes.py` | Modify | [T2] `WAIT` (Keyword `FactoryWait`: what the run waits for, set only while it waits), in `KEYS` |
| 6 | `plugins/factory/sfactory/runlog.py` | Modify | [T3] `waits` (the one reader of the `waited` rows) also counts a person's wait at a human step, by step; [T5] `reruns(project, since)`: each rerun by step and by the cause's class, from the rows the run log already keeps |
| 7 | `plugins/factory/sfactory/board.py` | Modify | [T2] `mark()` reads `flow.wait_of`, not its own test of a human step (task 780 builds this row; T2 only checks it) |
| 8 | `plugins/factory/sfactory/flow.py` | Modify | [T1] `answer_refusal` stays the one rule of what an answer may be and is asked by `flow_answer`; [T2] `wait_of(run)`, the one function that says whether a run waits and on what, and `WAIT_KINDS`, built from the person kinds, `runlog.HOLDS` and `build` (780 builds `wait_of`; T2 uses it); [T9] the `trigger="answer"` start path and its comments leave |
| 9 | `runtime/factory_runtime/temporal/replay_check.py` | Modify | [T1] a run that waits is now an open execution: the check reports, for each, that it waits and on which build, so a deploy that would strand one says so |
| 10 | `engine/engine/worker.py` | Modify | [T6] the SDK `Runtime` with a Prometheus endpoint on a loopback port the OS picks free at start, created before any other Temporal code; the worker records its address for its build |
| 11 | `plugins/factory/sfactory/engine.py` | Modify | [T6] `metrics_address(build)`: where a build's worker records its metrics address, beside `worker_log(build)`, so the Desk's health reads it |
| 12 | `engine/engine/metrics.py` | Create | [T6] reads the current build's metrics endpoint and the task queue's stats, and judges the five starter alerts from states and events |
| 13 | `engine/engine/health.py` | Modify | [T6] `Vitals.parts` gains `pollers`, `history` (non-determinism, message too large, resource exhausted) and `queue` (a task waits though a poller came after it) |
| 14 | `engine/engine/api.py` | Modify | [T2] the waiting read; [T3] the reminder settings named on the read that shows them and the action that changes them; [T5] the reruns read; [T6] health parts; [T7] the schedule's policy |
| 15 | `engine/engine/schedules.py` | Modify | [T7] the schedule's overlap policy, catch-up window and time zone are read back for every face as facts that do not change from a face, with why |
| 16 | `plugins/factory/sfactory/config.py` | Modify | [T3] `[waits] remind` and `[waits] remind_after_seconds` in `WRITABLE_FACTS` (empty: derived) |
| 17 | `plugins/factory/sdlc/catalog.toml` | Modify | [T3] declares `run.late` and its data (run, subject, step, attempt, reminded, waited) |
| 18 | `plugins/factory/sdlc/flows/tell-waiting.json` | Create | [T3] "Tell a person a run waits": the flow the factory ships to every project, on `run.waiting` and `run.late`, one script step that tells the person |
| 19 | `plugins/factory/sdlc/blocks/notify.toml` | Create | [T3] a script block that runs `factory notify TITLE MESSAGE` (`hostos.notify`, a desktop notification on the engine's machine) with the event's run and question |
| 20 | `docs/factory-toml.md` | Modify | [T3] the `[waits]` section |
| 21 | `docs/designs/engine.md` | Modify | [T1] section 3 (one workflow per run, open across waits), section 6 (pinned, upgraded by continue-as-new); [T6] section 7 (metrics, health parts) |
| 22 | `docs/designs/safe-deploys.md` | Modify | [T4] section 3: patch markers are the fallback for an open run on an old build only; the lifecycle gains "a run moves by continue-as-new" |
| 23 | `engine/tests/test_flow_wait.py` | Create | [T1] [T2] [T3] the wait, answer, hand-off, reminder and `FactoryWait` behaviours on a time-skipping server with the real flow activities |
| 24 | `engine/tests/histories/flow-wait-answer.json` | Create | [T1] a recorded history of a run that waits, is answered and continues as new, replayed on every build |
| 25 | `engine/tests/test_flow_engine.py` | Modify | [T1] the existing "waits for a person and goes on after the answer" scenario runs the new path, the answer-restarts-a-workflow cases go; [T1] [T4] a two-build fixture and the move by continue-as-new |
| 26 | `engine/tests/test_upkeep.py` | Modify | [T1] [T2] `reconcile` adopts a waiting run with no workflow and reports a `FactoryWait` with no wait |
| 27 | `engine/tests/test_metrics.py` | Create | [T6] the starter alerts from fixed scrape text and queue stats, and the worker's real scrape |
| 28 | `engine/tests/test_rollout.py` | Modify | [T6] a down `pollers`, `history` or `queue` part keeps a rollout unfinished |
| 29 | `engine/tests/test_every_face.py` | Modify | [T3] [T5] [T6] [T7] the reminder settings, the reruns read, the health parts and the schedule's policy are held to every face |
| 30 | `tests/test_runlog.py` | Modify | [T3] [T5] `waits` by step and `reruns` by cause class, from rows with fixed times |
| 31 | `tests/test_flow.py` | Modify | [T2] [T3] `wait_of` for each kind, and the `tell-waiting` flow on `run.late` and `run.waiting` |

Rows the review removed: `runtime/factory_runtime/process/once.py` and `runtime/tests/test_once.py` (the rerun counter
on Temporal's meter is dropped: the run log already holds each rerun, so the measure is read from there, D5; and
`test_once.py` does not exist), and `engine/engine/settings.py` (`metrics_port` is dropped: the endpoint is read only by
the engine, so the OS picks its port, D8).

## Technical Design

### What Temporal gave, what the engine built beside it (verified in the worktree on 27 Dec)

| Part | Today (code) | What Temporal has | Gap that hurt |
|---|---|---|---|
| A wait for a person | the step opens in the run log and the workflow ends (`docs/designs/engine.md:96`, `engine/engine/workflows/flow.py` `return FlowResult(state="waiting"...)`) | keep the workflow open and wait with `wait_condition` and a timeout | Temporal says "Completed" while the run waits |
| An answer | `ops.answer_flow` (`engine/engine/ops.py:2927`) checks in engine code, `start_flow` with `trigger="answer"` under `<run>/<step>-<attempt>`, then waits on `recorded` | an Update with a validator; Update-with-Start | check-then-start is not atomic; a run is many executions of many ids |
| The spend switch, a place, an event | already inside the workflow: `_until` on `wait_condition` and a signal (`flow.py` `_until`, `_place`, the hold loop) | the same | none: the engine already waits this way for everything but a person |
| New code reaching a waiting run | none: a run that waited had ended, so the answer starts on the current build; feeds take a `move` signal and continue as new (`ops.move_upkeep`) | pinned plus upgrade on continue-as-new, a Signal to wake sleepers | a run that stays open would stay on its first build |
| Reminders | none | a timer in the wait, an activity that notifies, then wait again | nobody was told |
| Retries | `STEP_RETRY = RetryPolicy(maximum_attempts=1)` (`runtime/factory_runtime/process/steps.py:37`) and `once_per_cause` (`process/once.py`) in the workflow | retry policy with non-retryable types and `next_retry_delay` | none seen; the record of retries is not shown as a measure |
| Liveness | one interceptor, heartbeat timeout `heartbeat_timeout_seconds = 180` (`engine/engine/settings.py:19`), no start-to-close (`UNTIL_IT_ENDS`) | heartbeats, start-to-close | kept: see D6 |
| Visibility | search attributes `FactoryProject`, `FactoryProcess`, `FactoryRun`, `FactoryTrigger`, `FactoryRead` (`engine/engine/attributes.py`); memo `state`; query `status` | search attributes for finding sets, current details, Task Failures view | a waiting run cannot be found in Temporal's own tools |
| Metrics, alerts | none (`grep` finds no `Runtime`, no `PrometheusConfig`) | SDK metrics, five starter alerts | a worker with no poller is seen by nothing but the engine's own three vitals |
| Schedules | one per `schedule:` trigger, overlap SKIP, engine time zone, no jitter (`engine/engine/schedules.py`) | the same primitive | none; the policy is not shown |

The engine already holds a run open across every kind of wait except a person's. D1 removes that one exception, which is
the root of the 26 Dec failures: one workflow per run, from its start to its end.

### D1. Waiting for a person or an agent's question, and reaching new code

Options:

| Option | What it is | Reference | Against |
|---|---|---|---|
| A. A turn per wait (today) | the workflow ends at the wait; an answer starts a new one | none: no Temporal page recommends ending the workflow at a wait | the rows above; Temporal's UI says Completed; the answer is not atomic |
| B1. Open workflow, auto-upgrade, patching, replay tests | `wait_condition`; every deploy moves open runs to the new build at once | [Worker Versioning](https://docs.temporal.io/production-deployment/worker-deployments/worker-versioning): auto-upgrade "must be kept replay-safe manually, that is with patching"; the guide's table puts long workflows with continue-as-new on pinned | the engine deploys several times a day: every change to the flow workflow needs a patch for every run open at the time |
| B2. Open workflow, pinned, upgrade on continue-as-new, woken by a signal | each execution lives on one build; at a safe point it continues as new onto the current build | [Upgrade on continue-as-new](https://docs.temporal.io/production-deployment/worker-deployments/worker-versioning/upgrade-on-continue-as-new) ("Sleeping Workflows won't proactively get it": wake idle ones with a Signal); the versioning guide's "AI agent / Chatbot" row: weeks, pinned plus upgrade on continue-as-new, "Long sleeps, uses CaN" | the feature is in public preview |
| B3. B2 with the engine's own `move` signal | the same, with the signal the engine already sends to its feeds | `ops.move_upkeep` (`engine/engine/ops.py:821-851`), `FeedWorkflow` (`engine/engine/workflows/feed.py:97-130`) | none: it is B2's wake signal |

**Choice: B2, woken the way B3 does.** One `FlowWorkflow` per run. A person's wait is `workflow.wait_condition` on the
answer, like the spend switch's today. The workflow continues as new onto the current build at two safe points: the
top of the step loop (the flag `workflow.info().is_target_worker_deployment_version_changed()` is refreshed after
every workflow task, so a run that works sees it) and inside a wait, where a sleeping workflow runs no task, so the
deploy's `move_upkeep` sends the `build_current` signal the workflow already has (`flow.py` `a_new_build_is_current`),
as Temporal's page says to. Both safe points and the `moving` flag ship in T1, the same build that first keeps a run
open: a pinned execution never runs a later build's code, so the code that moves a run must already be in the build
the run waits on (T4 only adds the sender for flow runs). Before it continues, the workflow sets `ending`, waits for
`workflow.all_handlers_finished` and never continues from a handler
([message passing](https://docs.temporal.io/develop/python/workflows/message-passing)).

Why, and what a continue-as-new carries: the flow's place in the run is in the run log and in the run's pinned flow
(`pin_run`, `docs/designs/engine.md` §6), and the next execution reads where the run is from `flow_next`. But some of
what the workflow knows is not in the run log: whether a step of this run ran an agent session (`agents`, which decides
that the run delivers its report, `flow.py:350-358`), the failure the run ends with once one is decided (`failed`), and a
coalesced flow's `again`. These travel in the new input as `Carried`. `placed` does not travel: a new execution has no
place and takes one again (`flow_place`), and a person's wait resets it too, because `flow_answer` puts the run back to
wait for a place (`runlog.wait_for_place`), as `_exec_until_done` does at an event wait. The reminder count does not
travel either: `flow_remind` writes it to the run log and `flow_wait` reads it back (D4).

A continue-as-new carries the trigger `moved`, its own value: `resume` keeps today's meaning (a run the engine failed
between steps goes on: `flow_resume`, which re-pins and takes over), and `adopt` is a start that takes a waiting run over
(D2). On `moved` the workflow runs neither `flow_resume` nor `flow_adopt`: the workflow id is the run's driver already
(continue-as-new keeps it, and `run.workflow` does not change), and the run's flow pin is not touched. A run therefore
follows new engine code at step boundaries and waits, and a step that works is never moved mid-way. The engine's
`patched` markers stay as the fallback Temporal names ([patching](https://docs.temporal.io/patching)) for executions that
began before this change, and `runtime/factory_runtime/temporal/patches.py` says when each may go (D10). History stays
bounded: a wait adds a timer and a reminder activity per reminder, reminders grow apart (D4), and the workflow continues
as new when `is_continue_as_new_suggested()` both at the step loop's top and after each reminder, as `FeedWorkflow` does;
Temporal's warning is 10,240 events or 10 MB ([limits](https://docs.temporal.io/workflow-execution/limits)).

A coalesced flow (one workflow id per flow, `flow/<repo>/<process>/one`, `activities/flows.py` `ONE`) keeps that id free
for its next pass: when its run reaches a person's wait, the workflow starts the run's own workflow
(`<prefix>/<run>`) as a [child workflow](https://docs.temporal.io/develop/python/child-workflows) with
[`ParentClosePolicy.ABANDON`](https://docs.temporal.io/parent-close-policy), trigger `adopt` and `handed_by` its own id,
and ends its pass as today (it continues as new when `again` came). The child adopts the run from the parent and waits
open; later ticks and events go to the `/one` id as before.

What the engine keeps of its own and why: the run log row stays (rule 9: faces read projections flows keep current), and
`taking_over`/`Moved` in `plugins/factory/sfactory/flow.py` stay as the compare-and-set of "which workflow drives this run"
(D2: an adopting start takes the run over under the run log's lock). The awake hold (`engine/engine/awake.py`) is unchanged:
it follows activities in flight, and a workflow waiting on a person has none. Temporal's timers are server wall-clock, so a
laptop that sleeps makes a reminder late, never early: harmless for a wait, which is why a wait may hold a timer and a step
may not.

Preview risk and fallback: upgrade on continue-as-new is preview. If it changed, the fallback needs no new mechanism:
the workflow continues as new with the default versioning behavior and the new execution's first task goes to the
current build because the engine sets it Current (`flow_start` behind-case already continues as new with `AUTO_UPGRADE`,
`flow.py` in `_once`), so the code that exists today already uses the same option.

### D2. Answers

| Option | Reference | Verdict |
|---|---|---|
| A. Check in engine code, then start (today) | none | not atomic; a double click starts two |
| B. A Signal to the open workflow | [Signals](https://docs.temporal.io/encyclopedia/workflow-message-passing): "does not wait for the Signal to be delivered", may duplicate | the caller learns nothing; the approval page itself says an Update fits where "immediate confirmation" is needed |
| C. An Update with a validator, plus Update-with-Start | [Update validators](https://docs.temporal.io/develop/python/workflows/message-passing), Update-with-Start (server 1.28+; the engine runs 1.32.3); sample [`message_passing/update_with_start/lazy_initialization`](https://github.com/temporalio/samples-python/blob/main/message_passing/update_with_start/lazy_initialization/workflows.py) (validator rejects on state; the async handler calls an activity) | chosen |

**Choice: C.** `FlowWorkflow` gets `@workflow.update(name="answer")`. `AnswerInput` names the run, and the workflow's
`@workflow.init` sets `run_id` from its input, so the validator can see it. The validator is synchronous and looks only at
the workflow's own state (`_refusal`): it refuses at once a run that is ending or moving, an answer for another run, and,
once the workflow drives the run, an answer when the run is not at a wait or waits for another step or attempt, and a
wait already answered. A refusal there never reaches history and the face is told at once. Only a start that has not
yet adopted the run (an Update-with-Start) holds an answer, until its first wait or its end.

The handler holds an `asyncio.Lock` (Temporal's own advice for concurrent handlers), waits until the workflow is at the
wait or ending, asks `_refusal` again, then runs the activity `flow_answer`, which asks `answer_refusal` and writes the
answer and the run log under the run's lock, as `flow.answer` does today; the one rule has one owner and runs in the one
place that writes. A rule refusal from `flow_answer` is a non-retryable `ApplicationError` of type `Refused`; it reaches
the handler wrapped in an `ActivityError`, so the handler raises a fresh `ApplicationError` of type `Refused` with the
same message, and the face receives exactly those words. The Update returns `Answered` (who, outcome, what the run does
next, when, the update id it was recorded under) only after the run log is written, so a face reads its own write and
`recorded`/`confirmed` are no longer needed for an answer.

`flow_answer` is idempotent on the wait: when the run log already holds an answer for this step and attempt, it writes
nothing and returns that `Answered`. The handler closes the wait with it either way; if its update id is not this
Update's, the Update is refused "already answered by X: outcome". So an answer whose result was lost (the worker died
after the write) never leaves the run stuck at an answered wait: the next click closes the wait, and a repeat of the
same click after a continue-as-new (Temporal deduplicates update ids within one execution only) gets the first result.
`flow_answer` keeps `STEP_RETRY` (one attempt): a failure that is not a refusal fails the Update and shows as a failure,
and the idempotent check is what makes the next click safe.

The service keeps its preview (rule 9: "the service checks and previews, then starts the flow"): `ops.answer_flow` still
reads the inbox item and refuses early with the same words, but the authority is the activity inside the workflow.

Idempotency of the click: the update id is `answer/<run>/<step>/<attempt>/<digest of outcome and note>`. The same click
sent twice is one Update (Temporal returns the first result for a repeated id in one execution); a different answer to
the same wait is refused as "already answered by X: <outcome>": the first decision wins, as task 757 asks.

Update-with-Start covers a run with no open workflow, which is every run that waits when this ships (D10) and any run whose
workflow was lost: `ops.answer_flow` always calls `execute_update_with_start_workflow` with
`WorkflowIDConflictPolicy.USE_EXISTING` and `ALLOW_DUPLICATE`, on the run's own workflow id: `run.workflow`, or
`<prefix>/<run>` when `run.workflow` is a coalesced flow's `/one` id, which may drive another run by now. If the workflow
is open it joins it; if not, it starts one with trigger `adopt`, whose first act is `flow_adopt`: under the run log's lock
it proves that the run waits for a person and has no live driver (other than `handed_by`, a coalesced parent handing it
over), and takes it over; else the workflow sets `ending` to "run X is not waiting" and ends as `skipped`, and the held
Update is refused with those words. A click for another step reaches an adopted run and is refused by `_refusal`; the run
goes on waiting, now open. When an Update is refused because the run is moving to a new execution (type `Moving`),
`ops.answer_flow` sends it once more under the same id: the new execution has the same workflow id, and a run moves once
per deploy; a second `Moving` is shown as "the run is moving to new code: answer again".

### D3. One owner per fact: Temporal's and the run log's

| Fact | Owner | Readers and how they stay true |
|---|---|---|
| The run is executing or done | the workflow (Temporal) | Temporal's UI and CLI: status Running or closed |
| Whether a run waits, on what, its question, its brief, since when | the run log, read through one function, `flow.wait_of(run)` (780) | the Desk, API and CLI read it (rule 9); `board.mark`, `flow.waiting` and the inbox stop having their own tests (task 780); `FactoryWait`, the current details and the `status` Query are copies made from its result, which `flow_wait` returns to the workflow as `WaitFacts` |
| That an answer happened, who gave it, when | the run log, written only by `flow.answer` (through `flow_answer` for a step's wait; through today's path for a running session's question) | the Update is the channel that carries a step's answer; the workflow's history is the audit of its delivery, not the owner (namespace retention deletes it; the run log keeps answers for `retention_days`) |
| An agent's question to a running session | `sessions/<run>/<step>.asks.json` (`agentsession.py`) | kept: it is a message to a process that is still running; Temporal has no channel from a workflow to a local process except the activity's own heartbeat, and the activity owns that process |
| Which workflow drives a run | the run log (`run.workflow`, `taking_over`) | kept as the compare-and-set of D2; a run's workflow id no longer changes at an answer |
| The kinds of wait | `flow.WAIT_KINDS`: `person`, `agent-question`, the keys of `runlog.HOLDS` (`spend`, `place`, `event`) and `build` | `WaitFacts.kind` and `FactoryWait` take one of them; a new hold kind in `runlog.HOLDS` is a new kind with no other change |

A waiting run is visible in Temporal's own tools without a second record: at every wait (a person's in
`_wait_for_person`; the spend switch, a place, an event and the build in `_until`, from the kind its caller gives) the
workflow sets the search attribute `FactoryWait` to the kind and its current details (`workflow.set_current_details`,
markdown, "waiting for approval of design: <first line>, since …"), adds the wait to its existing `status` Query, and
unsets them when the run moves on. Reasons: search attributes are for finding collections
("[not for state](https://docs.temporal.io/search-attribute)"), and "which runs wait on a person" is a collection; the
finer facts (the question, the brief) are state and stay in the run log, which the attribute and the details only point
at. The self-hosted limit is 10 custom Keyword attributes per namespace and the engine uses five, so one more fits.
Adding the attribute is a non-deterministic change for open executions
([observability](https://docs.temporal.io/develop/python/platform/observability)): pinned builds cover it, since an
execution only ever runs the code of the build it started on. The Desk does not poll Queries
([APS best practice](https://docs.temporal.io/best-practices/managing-aps-limits)): it reads the run log.

`reconcile` keeps the two honest (rule 4), in both directions. A run the run log shows waiting for a person with no
Running workflow is adopted (T1, `ops.adopt_waits`): `reconcile` starts its workflow with trigger `adopt` and
`USE_EXISTING`, so a second pass starts nothing, `flow_adopt` guards it, and the run then waits open and reminds; the
report says how many it adopted, never a health part that holds a rollout. A Running workflow with `FactoryWait` set whose
run the run log does not show waiting is a line of the reconcile report naming the run (T2). The query filters on
`ExecutionStatus = 'Running'`: `stop_run` terminates a workflow, no cleanup runs, and a terminated wait keeps its
attribute on the closed execution, which is history, not a wait.

### D4. Reminders and escalation on a durable timer

| Option | Reference | Verdict |
|---|---|---|
| A. Nothing (today) | the [approval page](https://docs.temporal.io/design-patterns/approval) names "No timeout" its first pitfall | nobody was told on 26 Dec |
| B. A timeout that rejects or cancels | the same page (fallback path) | wrong: a person's wait is not the engine's to decide |
| C. Wait with a timeout, run a notification activity, wait again | the page's escalation example; [durable timers](https://docs.temporal.io/workflow-execution/timers-delays): workers consume nothing while a timer waits; sample [`updatable_timer`](https://github.com/temporalio/samples-python/tree/main/updatable_timer) (a sleep that a signal moves, built on `wait_condition`) | chosen |

**Choice: C.** The timeout path is stated: remind, again and again, never decide. The wait loop is
`wait_condition(answered or moving, timeout=gap)`; on timeout the activity `flow_remind` runs. It emits the event
`run.late` for every run, whatever its subject, through `_tell` (not `_freed`, which tells only runs on a task), with the
id `<run>/run.late/<step>-<attempt>/<n>` so a retry or a second wait of the same run never collides with an earlier
reminder; it writes the reminder and its time to the run log, so every face shows "late: reminded 2 times" and a new
execution goes on counting; and it returns the next gap, reading the settings and the history again, so a `[waits]`
change reaches a waiting run at its next reminder, and a wait with no timer reads it at its next move (every deploy's
`build_current`), the step boundary at which runs in flight follow a change. A reminder that fails (its activity raises,
other than a cancellation) does not end the run: the loop shows "a reminder could not be sent: <cause>" in the current
details and goes on waiting with the same gap. After each reminder the workflow continues as new when Temporal suggests it.
Late answers are not a hazard: an answer is an Update, so one that comes after a reminder is just the answer
([approval pitfalls](https://docs.temporal.io/design-patterns/approval)).

Who is told is a flow (rule 9), never code in the engine: `run.late` is declared in `plugins/factory/sdlc/catalog.toml`,
and the factory ships to every project the flow `tell-waiting` ("Tell a person a run waits"), on `run.waiting` and
`run.late`, beside `dispatch.json`, which already listens to `run.waiting`. Its one script step, the block `notify`, runs
`factory notify TITLE MESSAGE`, the factory's existing desktop notification (`hostos.notify`, printed where a machine can
show none), with the run, its step and its question. A department that wants another channel writes its own flow on the
same events.

How long (rule 10, tried in order): a status or event? There is none that says "late". A probe or a derived value? Yes:
the run log has every past wait. `runlog.waits`, today's one reader of the `waited` rows, is extended to a person's wait at
a human step and grouped by step (kept for `retention_days`). The facts, in order: the step's own past answer times; with
none, the flow's other steps'; with none, the project's. The first reminder is at the longest past answer time of that set.
Each next reminder comes when the run has waited as long again as it has so far (the gap equals the time already waited):
a chosen form, with its reason: a person who has not answered in the time every past answer took is late, and asking again
only each time the wait has doubled keeps the count of reminders to the log of the wait and the history bounded. With no
answered wait anywhere in the project, `flow_wait` returns no gap, the workflow waits with no timer, and every face says
"no history to judge lateness by yet"; `run.waiting` still tells the `tell-waiting` flow when a wait on a task opens, and the
project's first answer creates the history. A person overrides the first gap with `[waits] remind_after_seconds` (empty
means derived; the next ones still double) or turns reminders off with `[waits] remind = false`, a person's explicit
choice shown on every face as "reminders off". Both are `WRITABLE_FACTS` of the `settings` kind, so they change through
`settings.change` and show on every face (rule 12). The gap reaches the workflow as an activity's result (`flow_wait` at the
wait, `flow_remind` after each reminder), never a live read of settings (practice `workflows.config-at-start`).

### D5. Retries

| Option | Reference | Verdict |
|---|---|---|
| A. Keep: attempts 1, once per cause in the workflow | [error handling](https://docs.temporal.io/best-practices/error-handling): classify errors, mark permanent non-retryable; "set maximum attempts or schedule-to-close", the default policy has none | chosen for step activities |
| B. A retry policy on every activity | [detecting activity failures](https://docs.temporal.io/encyclopedia/detecting-activity-failures): "The default Retry Policy has no attempt limit"; `next_retry_delay` ([timeouts](https://docs.temporal.io/develop/python/activities/timeouts)) | wrong for steps: a retry is a paid agent session resumed with feedback; Temporal's policy counts attempts and has no notion of "the same cause twice", which is the engine's rule (`once_per_cause`) and a person's cost rule |
| C. Policy for housekeeping reads | the same pages | no case needs it: reads (`flow_next`, `flow_check`) already fail the run visibly, and a number of attempts would be a chosen value with no signal (rule 10) |

**Choice: A, with Temporal's classes, and the measure read from the run log.** What is taken: the classification (a
permanent failure is a non-retryable `ApplicationError`, kept unwrapped, which `once.final` already honours). The record of
retries is measured from where it already is: the run log keeps each rerun's cause line and which retry it was, so
`runlog.reruns(project, since)` counts reruns by step and by the cause's class (the part of the cause line before ": ",
as `once.cause_of` writes it: `ApplicationError.type` when set, never the masked first line), and `engine/api.py` names
that read on the flows' measures, so the Desk, the API and the CLI show it (rule 12). No counter on Temporal's meter: it
would be a second record of the same fact with no check between them, and it would put a name of this system into the
generic `runtime/`. Why the engine's own rule stays: Temporal has nothing that retries once per distinct cause, and the
rule is the project's (engineering rules §6/§7). `next_retry_delay` is not used: the pause before a rerun after a world
failure (`world_pause`, `flow.py` `nxt.after_world`) is a workflow sleep already, derived from `Retry-After` where one
exists (`activities/flows.py:129`).

### D6. Activities for agent sessions

| Part | Temporal | Choice |
|---|---|---|
| Heartbeat | [heartbeats](https://docs.temporal.io/design-patterns/long-running-activity): "Activities that don't Heartbeat can't receive a Cancellation"; no timeout under one second; do not beat in tight loops | kept: one interceptor beats at 0.8 of the timeout (`liveness.py`), the SDK's own throttle |
| Start-to-close | "We strongly recommend setting a Start-To-Close Timeout" | not set, with the reason: the page's reason for it is a worker that dies silently, which the heartbeat timeout detects; a step's duration has no signal and any number would be a guess (rule 10). `UNTIL_IT_ENDS` names that, and an activity needs one of the two, so the heartbeat bound is the engine's liveness bound |
| Cancellation | delivered on a heartbeat | kept (`WAIT_CANCELLATION_COMPLETED`) |
| Activity pause and unpause | [activity pause](https://docs.temporal.io/activity-operations/pause): stops scheduling retries; a running attempt learns on its next heartbeat; paused time counts toward schedule-to-close | not adopted now. The engine has no person's hold of a running step to replace: its holds (the spend switch, a place) are workflow waits. With attempts fixed at one, pause would only cancel the running step and the rerun rule would read it as a world failure. It becomes right when a person's hold of a running step is asked for: pause plus `cancellation_details().paused` would be its mechanism; recorded here so the next design does not invent one |
| Async completion | [activity execution](https://docs.temporal.io/activity-execution): a week-long start-to-close means a failed notification is not retried for a week | not used: a person's answer is an Update (D2), the notification a short activity (D4), which is the page's own advice |

### D7. Schedules

[Schedules](https://docs.temporal.io/schedule): overlap defaults to Skip, the catch-up window to a year, calendar specs are
UTC unless a zone is named, and a paused schedule does not affect runs it started. The engine already uses all four
(`engine/engine/schedules.py`: SKIP, the engine's `time_zone`, the server's catch-up window, pause with a note). Choice:
no change of behaviour. One gap, rule 12: the policy is not shown. T7 reads overlap, catch-up window and time zone back and shows
them on every face as facts that do not change from a face, with why (one run of a flow at a time; a laptop that slept runs the missed
ticks as one run).

### D8. Monitoring

| Option | Reference | Verdict |
|---|---|---|
| A. Nothing but the engine's three vitals (today) | | a worker with no poller shows only as "worker" down |
| B. Prometheus and Grafana beside the engine | [self-hosted monitoring](https://docs.temporal.io/self-hosted-guide/monitoring); [dashboards](https://github.com/temporalio/dashboards), "not to be used in production" as they are | a service to run, a screen apart from the Desk, and a threshold in a file nobody sees |
| C. The SDK's metrics endpoint, read by the engine and judged into its own health | [observability](https://docs.temporal.io/develop/python/platform/observability): `Runtime(telemetry=TelemetryConfig(metrics=PrometheusConfig(...)))`, "configured globally", created first; [starter alerts](https://docs.temporal.io/best-practices/worker-alerting) | chosen |

**Choice: C.** The worker creates the `Runtime` with a Prometheus endpoint before any other Temporal code (`global_tags`
only the deployment name: a build id as a tag grows a series per deploy). Its address is on 127.0.0.1 with a port the OS
picks free when the worker starts, and the worker records it for its build at `metrics_address(build)`
(`plugins/factory/sfactory/engine.py`, beside `worker_log(build)`), where the Desk's health, in another process, reads it:
no port setting, because only the engine reads the endpoint and nobody bookmarks it, unlike the server's and the UI's
ports. A build whose worker has recorded no address, or whose endpoint does not answer, is `unknown`, never healthy.

`engine/engine/metrics.py` judges the five starter alerts, each from a state or an event, never a threshold of ours
(rule 10): pollers: `num_pollers` is 0 for a poller type (a state); non-determinism, message too large and
RESOURCE_EXHAUSTED: any count, since the current build's worker started, of `workflow_task_execution_failed` with the
failure reason the starter alerts page names, or of `request_failure` with that status (events); schedule-to-start: the
task queue's own stats, from the `describe_task_queue` call `ops.pollers` already makes, asked with its stats: `queue` is
down when the oldest backlogged task is older than the latest poll of a poller of the current build, that is a poller came
after the task and left it waiting (a state; the page's 5 s is a starting point it tells you to replace "from your own data",
and this needs none). They become `Vitals.parts` (`pollers`, `history`, `queue`), which the Desk's header,
`GET /api/v1/health` and the CLI already show and the deploy's soak already reads (`engine/engine/health.py`), so a rollout
of the engine stays unfinished while one is down. A deploy makes pollers and non-determinism blip: the judgment waits for
the soak, which is the "for" duration the page says to set longer than a rollout. The Task Failures view needs a dynamic
config on a self-hosted server ([web UI](https://docs.temporal.io/web-ui)); T6 reads the config key from that page and
the server's compose file, enables it and names the view in the health's finding. The measures the Desk's flows pages show
(waits, reminders, reruns) are read from the run log (D4, D5); the endpoint is for the engine's health only.

### D9. What builds on it: 757 and 780

- **780, "A run waiting for a person shows as waiting"** needs no wait of its own: it builds `flow.wait_of(run)` in
  `plugins/factory/sfactory/flow.py`, beside today's `flow.waiting`, where the flow's plan is known, as the one function
  that says whether a run waits and on what (a human step, an agent's question, a hold of `runlog.HOLDS`, the build), read by
  `task show`, the board's `mark()`, the inbox and the Desk (today `flow.waiting` includes an agent's question and
  `board.mark` does not: `plugins/factory/sfactory/flow.py:3521`, `plugins/factory/sfactory/board.py:316`).
  `runlog.waiting` keeps its contract (an event hold's `Wait`, read by its callers), and `runlog` stays below `flow`. 780
  can land first, and T2 is blocked by it: T2 sets `FactoryWait` and the current details from the same function's result,
  which the `flow_wait` activity returns to the workflow, so Temporal's view and the faces never disagree by construction.
- **757, "A task's run can always be redirected, and a step can recommend where"** is the same wait with four fixed answers. Each of its
  decisions ("Do it", "Something else", "Go on here", "Stop") is an outcome of the `answer` Update (D2), so: the first decision wins by the Update's
  validator and lock (its criterion "a second answer is refused with already answered"), a dispatch run decides through the same Update from a script step, and a
  recommendation is a typed exit word the workflow turns into the decision's outcomes, as `exits` and `hands_over` do (`engine/engine/handover.py`). Redirecting a run
  that is open but not waiting ("replaces run X at step Y") is `stop_run` plus a new start, one flow run; it needs no new Temporal mechanism and
  becomes simpler because the run has one workflow to cancel, not one per turn. 757 is blocked by T1; its design can be written before.

### D10. Migration and order

- **Runs in flight.** No run needs moving by hand. A run that works when T1 ships is on a pinned old build: it ends or waits
  in the old way, because the old code does. A run that waits has no open workflow; the first `reconcile` on T1's build
  adopts it (`ops.adopt_waits`, D3): a new-code workflow with trigger `adopt` under the run's workflow id, which then waits
  open, reminds (T3) and takes its answer as an Update. An answer that comes first reaches it through Update-with-Start, the
  same `adopt` start (D2). So the old and the new code share no answer path: the old one is simply never called again, and
  no `if` in the new code asks which a run is. A run that waits on T1's build moves to a later build by continue-as-new at
  its next step boundary, and while it waits once T4's `move_upkeep` sends it `build_current`: T1's build already has the
  code that moves it.
- **Replay.** `runtime/factory_runtime/temporal/replay_check.py` runs before every deploy over every open run (it already streams each history through the new
  definition, and lists signals and updates the history received that no handler takes). T1 adds `engine/tests/histories/flow-wait-answer.json`: a recorded run through
  start, wait, answer, step, continue-as-new, replayed on the new definition; each later change to `flow.py` keeps it passing or versions itself with a patch, per `docs/designs/safe-deploys.md` §3 and
  `runtime/factory_runtime/temporal/patches.py` (which answers "may this patch go" from the open runs). The existing `flow-417.json` keeps replaying on its own build.
- **Order** (blocked-by links): T1 first; T2 after T1 and 780; T3 and T4 each after T1; T5, T6, T7 independent of T1 and
  of each other; T8 (757's rebuild on the Update) after T1 and 757's own design; T9 after T1 and T4 and after no run on a
  pre-T1 build is open (`patches.py` says when).

### The follow-up tasks

| Key | Task | Delivers | Blocked by |
|---|---|---|---|
| T1 | A run's workflow stays open at a wait and takes the answer as an Update | D1 (open wait, both continue-as-new safe points, carried locals, a coalesced flow's hand-off), D2, `adopt_waits`, the replay history, engine.md §3 and §6 | none |
| T2 | A waiting run is found and read in Temporal's own tools | `FactoryWait` at every wait, current details, the wait in the `status` Query, the reconcile report of a `FactoryWait` with no wait (780's `flow.wait_of` stays the owner) | T1, 780 |
| T3 | A wait reminds, on a durable timer, from the run log's history, and a person is told | D4, `[waits]` settings, `run.late`, the `tell-waiting` flow and the `notify` block | T1 |
| T4 | Open flow runs follow a deploy by continue-as-new | `move_upkeep` sends `build_current` to flow runs, the move tests, safe-deploys.md §3 | T1 |
| T5 | Reruns are measured by cause on every face | D5: `runlog.reruns` and its read | none |
| T6 | The engine's Temporal health: SDK metrics, starter alerts, Task Failures view | D8, engine.md §7 | none |
| T7 | A schedule's policy is shown on every face | D7 | none |
| T8 | 757 is built on the answer Update | D9 | T1 and 757's design |
| T9 | The answer-starts-a-workflow path leaves | removes `trigger="answer"` and its fields and the old tests | T1, T4 |

### What does not change

The run log and its schema; `flow_next` and the state machine (`sfactory/flow.py` `advance`); the pin of a run to its
flow's commit (a continue-as-new never re-pins: it runs neither `flow_resume` nor `flow_adopt`); the meaning of the
`resume` trigger; run places and the spend switch (already workflow waits); `taking_over`; `runlog.waiting`'s contract;
the liveness interceptor and the awake hold; the feeds' continue-as-new and `move`; schedules' behaviour; `STEP_RETRY`,
`once_per_cause` and `runtime/factory_runtime/process/once.py`; the split of `runtime/` (generic, Temporal) from `engine/`
(the factory's flows).

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where a person's wait lives | inside the run's workflow | the engine already waits there for every other cause; Temporal's approval pattern |
| How an answer enters | Update with a validator, via Update-with-Start | synchronous result, rejection before history, atomic start-or-join |
| Where answer rules are checked | the validator refuses on state at once; `flow_answer` checks the rule and writes, idempotent on the wait | validators cannot be async or do I/O; one owner of the rule (`answer_refusal`) |
| How new code reaches an open run | pinned, continue-as-new (trigger `moved`) at step boundaries and on the `build_current` signal at waits, both in T1's build | Temporal's versioning table; patching stays the fallback |
| A coalesced flow's waiting run | handed to its own workflow as an abandoned child | the flow's `/one` id stays free for its next pass |
| Runs waiting at ship time | adopted by `reconcile` | they wait open and remind from the first day |
| Reminder interval | the longest past answer time of the step, else the flow, else the project; then each time the wait doubles; none without history | rule 10: facts, and a written reason for the one chosen form |
| Who is told | the `tell-waiting` flow the factory ships, on `run.waiting` and `run.late` | rule 9: a flow, not engine code; the factory's existing notification |
| Retries | engine's once-per-cause, with Temporal's error classes; measured from the run log | Temporal cannot count distinct causes; one record of each rerun |
| Start-to-close | none, the heartbeat bound is the liveness | rule 10; heartbeat timeout detects what the page's recommendation guards |
| Activity pause | not now | no person's hold of a running step exists |
| Monitoring | the SDK endpoint and the queue's stats judged into the engine's health | one place in every face, no second service, no port setting |

## Code Examples

```python
# engine/engine/models.py  (beside FlowInput; `BaseModel` and `Field` are imported already)
# Trigger gains "adopt" (a start that takes over a waiting run: Update-with-Start, reconcile, a coalesced flow's hand-off)
# and "moved" (the same run going on in a new execution after continue-as-new); "resume" keeps its meaning.

class Carried(BaseModel):
    """What the run's workflow knew that the run log does not hold, carried across continue-as-new (D1)."""
    agents: bool = False  # a step of this run ran an agent session: the run delivers its report when it ends
    failed: str = ""  # the failure the run ends with, once one is decided
    again: bool = False  # a coalesced flow was asked to look once more


# FlowInput gains:
#     carried: Carried = Field(default_factory=Carried)
#     handed_by: str = ""  # with trigger "adopt": the coalesced flow's workflow that hands this run over


class AnswerInput(BaseModel):
    """What the `answer` Update takes: one object, so a field can be added without breaking an open run."""
    run_id: str
    step: str
    attempt: int
    outcome: str
    who: str
    note: str = ""
    person: bool = True
    ticked_all: bool = False
    ticked: list[int] = []
    discussed: bool = False


class Answered(BaseModel):
    """What the Update returns once the run log shows the answer."""
    run_id: str
    step: str
    outcome: str
    who: str
    at: str  # the run log's time
    update_id: str  # the Update the answer was recorded under: another one means this wait was already answered
    next: str = ""  # what the run does next, in words


class WaitFacts(BaseModel):
    """What `flow_wait` reads of the wait from `flow.wait_of`, for the workflow's Temporal-side copy (D3) and its reminders (D4)."""
    kind: str  # one of sfactory.flow.WAIT_KINDS
    step: str
    attempt: int
    says: str  # one line: what it asks
    since: str
    reminded: int = 0  # reminders already sent for this wait (the run log's count: a new execution goes on counting)
    remind_after: float = 0.0  # seconds from now to the next reminder; 0: none (no history anywhere, or reminders off)
```

```python
# engine/engine/workflows/flow.py  (FlowWorkflow: new state, the Update and its validator, the wait loop and the one way a
# run goes on as new; `asyncio`, `ActivityError`, `ApplicationError`, `CancelledError` and `ParentClosePolicy` are imported or added)
    @workflow.init
    def __init__(self, inp: FlowInput) -> None:
        ...  # as today, then:
        self.run_id = inp.run_id  # known before the first task, so the validator of an Update-with-Start sees it
        self.lock = asyncio.Lock()  # one answer at a time (Temporal's advice for concurrent handlers)
        self.wait: WaitFacts | None = None  # set while the run waits for a person
        self.answered: Answered | None = None
        self.moving = False  # go on as new at the next safe point: a newer build is current, or the history is long
        self.leaving = False  # this execution is handing the run to a new one: a refusal says `Moving`
        self.adopted = inp.trigger != "adopt"  # this execution drives the run; an adopting start does after flow_adopt
        self.ending = ""  # why handlers can no longer be served; set before every drain, so a waiting handler ends
        self.carried = inp.carried

    @workflow.signal(name="build_current")
    def a_new_build_is_current(self) -> None:
        """The deploy made a new build current (engine/behind.py, ops.move_upkeep): a start that waits for one, and a run that waits
        for a person, go on as new on it."""
        self.build_current = True
        self.moving = True

    def _refusal(self, inp: AnswerInput) -> str:
        """Why this answer cannot be taken now, from the workflow's own state alone; "" when it can (D2)."""
        if self.ending:
            return self.ending
        if inp.run_id != self.run_id:
            return f"this workflow drives run {self.run_id}, not {inp.run_id}"
        if not self.adopted:
            return ""  # a start that has not taken the run over yet: the handler waits for its wait or its end
        if self.wait is None or (self.wait.step, self.wait.attempt) != (inp.step, inp.attempt):
            return f"run {self.run_id} is not waiting for {inp.step}"
        if self.answered is not None:
            return f"already answered by {self.answered.who}: {self.answered.outcome}"
        return ""

    def _refuse(self, why: str) -> ApplicationError:
        return ApplicationError(why, type="Moving" if self.leaving else "Refused", non_retryable=True)

    @workflow.update(name="answer")
    async def answer(self, inp: AnswerInput) -> Answered:
        async with self.lock:
            await workflow.wait_condition(lambda: self.wait is not None or bool(self.ending))
            if why := self._refusal(inp):
                raise self._refuse(why)
            try:
                given = await workflow.execute_activity(
                    "flow_answer", FlowAnswerInput(ref=self.ref, run_id=self.run_id,
                                                   update_id=workflow.current_update_info().id, answer=inp),
                    result_type=Answered, retry_policy=STEP_RETRY, summary="check and record the answer")
            except ActivityError as e:  # the rule's refusal comes wrapped: the face gets its words, nothing else
                if isinstance(e.cause, ApplicationError) and e.cause.type == "Refused":
                    raise ApplicationError(e.cause.message, type="Refused", non_retryable=True) from None
                raise
            self.answered = given  # the wait closes on the recorded answer, whichever Update recorded it
            if given.update_id != workflow.current_update_info().id:
                raise ApplicationError(f"already answered by {given.who}: {given.outcome}", type="Refused",
                                       non_retryable=True)
            return given

    @answer.validator
    def _answer_state(self, inp: AnswerInput) -> None:
        # state only: a validator cannot be async or read the run log; a refusal here never reaches history
        if why := self._refusal(inp):
            raise self._refuse(why)

    async def _go_on_as_new(self, inp: FlowInput) -> NoReturn:
        """The one way a run goes on in a new execution (D1): handlers are told, drained, then continue-as-new carries what
        the run log does not hold. Never called from a handler."""
        self.leaving = True
        self.ending = f"run {self.run_id} is moving to new code"
        await workflow.wait_condition(workflow.all_handlers_finished)
        workflow.continue_as_new(
            inp.model_copy(update={"trigger": "moved", "run_id": self.run_id, "carried": self.carried, "handed_by": ""}),
            initial_versioning_behavior=workflow.ContinueAsNewVersioningBehavior.AUTO_UPGRADE)

    async def _wait_for_person(self, step_in: FlowStepInput, facts: WaitFacts, inp: FlowInput) -> None:
        """The run waits here for its answer, in this workflow, with a durable timer for the reminder (D4). Returns once
        answered: the loop goes on and flow_next reads where the run is. Goes on as new when `moving` (D1)."""
        self.wait, self.answered = facts, None
        reminded, gap = facts.reminded, facts.remind_after
        self._show_wait(facts)  # T2: FactoryWait and the current details, copied from the run log's facts
        while self.answered is None:
            try:
                await workflow.wait_condition(lambda: self.answered is not None or self.moving,
                                              timeout=timedelta(seconds=gap) if gap > 0 else None)
            except asyncio.TimeoutError:
                reminded += 1
                try:
                    gap = await self._state("flow_remind", step_in.model_copy(update={"reminded": reminded}), float)
                except ActivityError as e:  # a reminder that fails never ends a run that waits for a person
                    if isinstance(e.cause, CancelledError):
                        raise
                    self._show_wait(facts, trouble=f"a reminder could not be sent: {e.cause}")
                self.moving = self.moving or workflow.info().is_continue_as_new_suggested()
                continue
            if self.answered is None and self.moving:
                await self._go_on_as_new(inp)
        self.wait = None
        self._show_wait(None)
```

```python
# engine/engine/workflows/flow.py  (_drive: the start, the top of the step loop, and a person's wait. The two places that
# end with state="waiting" today now wait here and `continue` the loop instead of returning)
        if inp.trigger == "adopt":
            took = await self._state("flow_adopt", ..., Adopted)  # under the run log's lock: waits for a person, no live driver
            if not took.ok:
                self.ending = took.why  # "run X is not waiting": a held Update is refused with these words
                return FlowResult(state="skipped", ...)
            self.adopted = True
        elif inp.trigger == "resume":
            ...  # flow_resume, as today; "moved" runs neither

            # top of the step loop, before `flow_next` is read:
            if self.moving or workflow.info().is_target_worker_deployment_version_changed() \
                    or workflow.info().is_continue_as_new_suggested():
                await self._go_on_as_new(inp)

            # at a person's wait (facts: the WaitFacts flow_wait returned):
            if inp.coalesce:  # the flow's `/one` id stays free: the run waits in its own workflow (D1)
                await workflow.start_child_workflow(
                    FlowWorkflow.run, inp.model_copy(update={"trigger": "adopt", "coalesce": False, "carried": self.carried,
                                                             "handed_by": workflow.info().workflow_id}),
                    id=f"{inp.ref.workflow_prefix}/{self.run_id}", parent_close_policy=ParentClosePolicy.ABANDON)
                return FlowResult(state="waiting", ...)  # the pass ends as today; `again` continues the flow as new
            await self._wait_for_person(step_in, facts, inp)
            placed = False  # flow_answer put the run back to wait for a place, as an event wait does
            continue

# run(): the finally that sets self.done now sets the reason first, so a handler that waits ends:
        finally:
            self.done = True
            self.ending = self.ending or f"run {self.run_id} has ended"
            await workflow.wait_condition(workflow.all_handlers_finished)
```

```python
# engine/engine/ops.py  (the end of answer_flow, replacing from `ref = FlowRef(...)` to its `return workflow_id`; the checks above
# it are the preview and stay; imports: `from temporalio.client import WithStartWorkflowOperation, WorkflowUpdateFailedError`,
# `from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy`, `from temporalio.exceptions import ApplicationError`,
# `import hashlib`; AnswerInput, Answered from engine.models; ONE from engine.activities.flows)
    ref = FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project, process=run.process)
    attempt = run.open_step.attempt if run.open_step else 1
    own = f"{ref.workflow_prefix}/{run_id}"
    workflow_id = own if not run.workflow or run.workflow.endswith(f"/{ONE}") else run.workflow
    digest = hashlib.sha256(f"{outcome}\n{note}".encode()).hexdigest()[:12]
    starting = FlowInput(ref=ref, run_id=run_id, target=run.target, subject=run.subject, who=who, person=person, trigger="adopt")
    given = AnswerInput(run_id=run_id, step=step, attempt=attempt, outcome=outcome, note=note, who=str(who), person=person,
                        ticked_all=ticked is True, ticked=sorted(ticked) if isinstance(ticked, set) else [], discussed=discussed)
    for _ in ("now", "after its move"):  # a run moves once per deploy: one more send reaches the new execution
        start = WithStartWorkflowOperation(
            FlowWorkflow.run, starting,
            id=workflow_id, task_queue=TASK_QUEUE, search_attributes=attributes.at_start(starting),
            id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING, id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE)
        try:
            await client.execute_update_with_start_workflow(
                FlowWorkflow.answer, given, start_workflow_operation=start,
                id=f"answer/{run_id}/{step}/{attempt}/{digest}", result_type=Answered)
            break
        except WorkflowUpdateFailedError as e:
            cause = e.cause
            if isinstance(cause, ApplicationError) and cause.type == "Moving":
                continue
            if isinstance(cause, ApplicationError) and cause.type == "Refused":
                raise OpError(cause.message) from e
            raise
    else:
        raise OpError(f"run {run_id} is moving to new code: answer again")
    log_action(settings, who, "flow-answer", f"{run.project}/{run.process}/{run_id}.{step}", None, outcome)
    return workflow_id
```

```python
# engine/engine/ops.py  (reconcile gains `report += await adopt_waits(client, settings)` after move_upkeep)
async def adopt_waits(client: Client, settings: EngineSettings) -> list[str]:
    """Every engine run the run log shows waiting for a person with no Running workflow gets one that adopts it (D3, D10):
    it then waits open and reminds. USE_EXISTING makes a second pass start nothing; flow_adopt guards the take-over."""
    running = {wf.id async for wf in client.list_workflows("WorkflowType = 'FlowWorkflow' AND ExecutionStatus = 'Running'")}
    ...  # for each waiting run (flow.wait_of gives a person kind) whose own workflow id is not in `running`:
    #        await client.start_workflow(FlowWorkflow.run, FlowInput(..., trigger="adopt"), id=..., task_queue=TASK_QUEUE,
    #                                    id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
    #                                    id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE)
    return [f"adopted {n} waiting runs"] if n else []
```

```python
# engine/engine/ops.py  (move_upkeep: the query lists flow runs too; a flow run takes `build_current`, a feed `MOVE`)
    async for wf in client.list_workflows(f"WorkflowType IN ({names}, 'FlowWorkflow') AND ExecutionStatus = 'Running'"):
        ...  # as it is; then, in place of `await handle.signal(MOVE)`:
        await handle.signal("build_current" if wf.workflow_type == "FlowWorkflow" else MOVE)
```

```python
# engine/engine/attributes.py  (beside READ; `KEYS` gains WAIT)
WAIT = SearchAttributeKey.for_keyword("FactoryWait")  # what the run waits for, one of sfactory.flow.WAIT_KINDS, set only while it waits
KEYS = (PROJECT, PROCESS, RUN, TRIGGER, READ, WAIT)
```

## Principles

- principles.reuse: Every part uses what exists: `wait_condition` and `_until` (the spend switch's wait), `build_current` and `move_upkeep`, `answer_refusal`, the run log and its `waits` reader, the existing `status` Query, `_tell`, the `settings` kind, `Vitals`, the `describe_task_queue` call of `ops.pollers`, `factory notify` (`hostos.notify`), Temporal's child workflows; new only where none fits (the `answer` Update, `FactoryWait`, `metrics.py`, the `tell-waiting` flow), and the reason is written in each decision.
- principles.a-flow: Who is told of a waiting or late run is the `tell-waiting` flow the factory ships to every project on `run.waiting` and `run.late`, not engine code; a department may write its own; the answer is a state change through the one service and a flow's workflow.
- principles.generic: Names no project or domain; holds for every flow, repo and tracker; `run.late` is emitted for every run and the listener ships to every project; nothing of this system's name goes into `runtime/`; the 754 case is the evidence only.
- principles.root-cause: The root cause is a wait modelled as the end of a workflow, and a wait nobody hears of; the class (any wait, any answer, any project) is fixed by one workflow per run, one Update, reminders from history and a shipped listener, not a retry or a patch for 754.
- principles.simple: Each part is needed by a stated case (D1 to D10); no second reminder-gap activity, no new Query, no Temporal-side counters; activity pause, async completion and Temporal retry policies are not adopted, with the reason.
- principles.prior-art: Temporal's approval pattern, message passing, versioning, upgrade on continue-as-new, child workflows and parent close policy, schedules, error-handling, worker alerting pages and samples `message_passing/update_with_start/lazy_initialization` and `updatable_timer`, read on 27 Dec, cited per decision; what is taken and left is in each table.
- principles.scales: One workflow shape for any number of runs and flows; the wait kinds have one owner (`flow.WAIT_KINDS`, from `runlog.HOLDS`) and `Vitals.parts` are data; a new hold kind needs no other change.
- principles.a-setting: `[waits] remind` and `[waits] remind_after_seconds` (empty: derived) are settings of the `settings` kind; the metrics port is the OS's pick, recorded, not a setting; nothing else is tuned.
- principles.one-owner: D3 is the table: the workflow owns execution; the run log owns whether and on what a run waits (`flow.wait_of`) and the answer record (written only by `flow.answer`); `FactoryWait`, the details and the Query are copies; the measures of waits, reminders and reruns are read from the run log only; `reconcile` keeps Temporal's copy and the run log in step.
- principles.one-pattern: No page is drawn here; the Desk shows the new parts as the health parts, the reads and the settings it already has.
- principles.decision-first: REVIEW.md leads with the verdict and the choices; the long tables stay here.
- principles.no-magic-values: reminders from the run log's history, the doubling form with its written reason, none without history; `who` has no default; no start-to-close (the heartbeat bound is the liveness, written in D6); alerts from states and events, the queue from its own stats; no port setting; tests drive time with a time-skipping server.
- principles.code-over-agent: No agent step is added; the one new flow step is a script step; every part here (the wait, the answer check, the reminder gap, the alerts) is code.

## Constraints & Verification

- Names: `FlowWorkflow.answer` (Update `answer`), the wait in the existing `status` Query (no new Query), activities `flow_answer`, `flow_adopt`, `flow_remind`; triggers `adopt` and `moved`; search attribute `FactoryWait`; event `run.late`; flow `tell-waiting`; block `notify`; functions `flow.wait_of`, `runlog.waits`, `runlog.reruns`, `ops.adopt_waits`, `engine.metrics_address`; file `engine/engine/metrics.py`. Messages take one object (`workflows.one-input`).
- Workflow code reads no settings and no files: the reminder gap, the wait's kind and the refusal words reach it as activity results (`workflows.config-at-start`, `workflows.deterministic`).
- A handler never continues as new; the main method does, in `_go_on_as_new`, after setting `ending` and waiting for `all_handlers_finished` (`workflows.drain-handlers`). Every drain sets `ending` first, including `run()`'s `finally`, so a handler that waits always ends.
- The validator refuses at once whatever the workflow's state already rules out; only an adopting start that has not adopted yet holds an Update.
- A refusal is a non-retryable `ApplicationError` of type `Refused` (or `Moving`, which `ops.answer_flow` sends once more); the handler unwraps it from the `ActivityError`. A face prints its message and nothing else; any other failure is shown as a failure.
- `flow_answer` writes once per wait: when the run log has the wait's answer, it returns it and writes nothing.
- An adopting start takes the run over before it does anything (`flow_adopt`); a run that does not wait for a person, or has another live driver, ends that workflow as `skipped` and the Update says "not waiting". A `moved` execution runs neither `flow_adopt` nor `flow_resume` and never re-pins the run.
- `flow_wait` on a wait the run log already shows open only reads it: a move emits no second `run.waiting`.
- A failed reminder never ends a run; reminder ids carry the step and attempt.
- Adding an upsert or a handler changes open executions: each change to `flow.py` runs `replay_check` against `engine/tests/histories/*.json` and open runs, and is pinned or patched (`workflows.versioning`).
- Do not: add a second record of a wait or a measure outside the run log and Temporal's attribute; poll a Query from a face; set a start-to-close or an attempt count without a signal; keep a path "for old runs" in the new code; add a timer to a step (only to a wait); end a workflow at a wait.
- What does not change is listed above; the `runtime/` and `engine/` split holds: `once.py` is unchanged, the `FactoryWait` and the answer are the factory's, in `engine/`.

## Testing Approach

The workflow practice's rule: real workflows on the test environment with time skipping, the real flow activities against
the run log of `engine/tests/repo_fixture.py` wherever a test claims what they do, stand-ins only for agent sessions,
conditions not sleeps, a recorded history replayed (`workflows.tests`, `testing.deterministic`). The time-skipping tests
build their worker as `engine/tests/test_flow_hold.py` does, but with the real `flow_wait`, `flow_answer`, `flow_adopt`,
`flow_remind` and `flow_next`; the versioned tests run on `local_env` with `make_worker`, as `EngineCase` in
`test_flow_engine.py` does.

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | A run waits open and goes on after an Update | `engine/tests/test_flow_wait.py` | integration (time-skipping; real flow activities) | the workflow is Running while the run waits; `FactoryWait` is `person`; the answer returns `Answered` after the run log shows it; the run goes to the exit's next step in the same workflow id; a run that held a place takes one again after the answer |
| 2 | An agent's question waits open too | `engine/tests/test_flow_wait.py` | integration (time-skipping; real flow activities, a stand-in session that asks) | the run is Running with `FactoryWait` `agent-question` and goes on after the `answer` Update |
| 3 | First answer wins | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | two concurrent answers with different outcomes: one `Answered`, one refused "already answered by X"; the same click twice returns the same result, also after the run moved by continue-as-new |
| 4 | A refused answer says why and changes nothing | `engine/tests/test_flow_wait.py` | integration (time-skipping; real, through `ops.answer_flow`) | an outcome the step does not take, a note-less `revise`: the face gets exactly the `answer_refusal` words; the run still waits; a click while the run works, for another step, or for another run is refused at once and never held |
| 5 | An answer with no open workflow adopts the run (legacy wait) | `engine/tests/test_flow_wait.py` | integration (time-skipping; real, through `ops.answer_flow`) | a run log row waiting with no workflow: Update-with-Start starts an `adopt` workflow that takes the run and goes on; a click for another step is refused and the run waits, now open; a run with a live driver, or not waiting, is not taken and the Update says "not waiting" |
| 6 | A lost answer result closes the wait on the next click | `engine/tests/test_flow_wait.py` | integration (time-skipping; `flow_answer` fails once after its write) | the first Update fails as a failure; the next click closes the wait on the recorded answer and is told "already answered by" |
| 7 | An answer in flight while the run moves or ends | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | an Update held by an adopting start whose run ends, and one sent as `build_current` comes: each is refused with its words or taken by the new execution; the workflow closes or moves and never hangs; "run is ending" is refused at once |
| 8 | A coalesced flow's waiting run waits in its own workflow | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | the `/one` workflow hands the run to `<prefix>/<run>` and takes the next tick; the answer reaches the run by its own id; an answer naming another run is refused |
| 9 | A late wait reminds, from the history, then goes on when answered | `engine/tests/test_flow_wait.py` | integration (time-skipping; real `flow_wait` and `flow_remind`, events to the fixture's sink) | past answer times of the step 100 s, 300 s and 200 s: the first reminder at 300 s (the longest), the next when the run has waited 600 s, then 1200 s (each when the wait doubles), one `run.late` each, ids by step and attempt; a step with none uses the flow's other steps; no answered wait in the project: no timer, the face says so; `remind_after_seconds` sets the first gap; `remind = false`: no reminder with the clock well past 300 s; the run log counts the reminders, and the count goes on after a move; a reminder that fails keeps the run waiting; the answer after a reminder is taken |
| 10 | Every kind of wait is found in Temporal's tools | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | a wait for the spend switch, a place, an event, the build and a person each sets `FactoryWait` and the current details from `flow.wait_of`'s result and shows in the `status` Query; both unset once the run moves on |
| 11 | A run on an old build moves by continue-as-new | `engine/tests/test_flow_engine.py` | integration (`local_env`, a new two-build fixture: two versioned `make_worker` builds, the second made Current with `worker_fixture.current`) | the `build_current` signal at a wait, and the flag at a step boundary, each continue as new onto the new build with the same workflow id and `FactoryRun`; no step is cut; the run's pin is unchanged; a run whose agent step ran before the move still delivers its report; waits on `Ends.until`, never a sleep |
| 12 | The recorded history replays | `engine/tests/test_flow_wait.py` | replay | `flow-wait-answer.json` replays on the new definition; `replay_check` reports a waiting run and its build |
| 13 | `reconcile` adopts and checks | `engine/tests/test_upkeep.py` | integration | a run-log wait with no workflow is adopted, and a second pass starts nothing; a matched pair gives nothing; a Running workflow with `FactoryWait` whose run is not waiting gives a report line naming the run; a terminated one is not listed |
| 14 | `wait_of` for each kind | `tests/test_flow.py` | unit | one case per kind of `WAIT_KINDS` and a run that is not waiting; an absent question is reported absent; `WAIT_KINDS` holds every key of `runlog.HOLDS` |
| 15 | The `tell-waiting` flow tells a person | `tests/test_flow.py` | unit | the shipped flow loads, triggers on `run.late` and `run.waiting`, and its `notify` step runs `factory notify` with the run and its question (a stand-in runner) |
| 16 | Past waits and reruns from the run log | `tests/test_runlog.py` | unit | `waits` by step: rows of 100 s, 300 s and 200 s give longest 300 (worked: the largest of the three), a person's wait at a human step counts, a row older than `retention_days` is left out (rows with fixed times, not the clock); `reruns`: two causes give one each by class, a cause with `ApplicationError.type` is counted by its type |
| 17 | The starter alerts from fixed scrape text and queue stats | `engine/tests/test_metrics.py` | unit | each of the five: pollers 0 for a type, a non-determinism count, a message-too-large count, a RESOURCE_EXHAUSTED count, a backlog older than the latest poll; healthy text and stats give none; a missing endpoint or address is "unknown", not healthy |
| 18 | The worker's endpoint is real | `engine/tests/test_metrics.py` | integration | the worker's `Runtime` started on an OS-picked port, its address recorded; `metrics.py` reads and parses the real scrape |
| 19 | A down part holds a rollout | `engine/tests/test_rollout.py` | integration | a down `pollers`, `history` or `queue` part keeps the rollout unfinished |
| 20 | Every face | `engine/tests/test_every_face.py` | contract | the Desk, API and CLI show and change `[waits]`; show the reruns read, the new health parts, and the schedule's overlap, catch-up window and time zone marked not changeable from a face with why |

Fixtures to reuse: `engine/tests/repo_fixture.py` (the run log), `engine/tests/test_flow_hold.py` (a time-skipping worker
to copy), `EngineCase` and `make_worker` in `engine/tests/test_flow_engine.py`, `engine/tests/worker_fixture.py` (`Ends`
and `current()`), `engine/tests/histories/flow-417.json` (the recording format). Test 11 needs a new two-build fixture: no
existing one runs two worker builds.

## Implementation Checklist

1. Create the follow-up tasks T1 to T9 of the table "The follow-up tasks", each with the files its letter names in the Files table and the blocked-by links, and sized from the rows (T1 L; T2, T3, T4 M; T5, T6, T7 S; T8 M; T9 S).
2. Modify `engine/engine/models.py` (T1): `Carried`, `AnswerInput`, `Answered`, `WaitFacts`, `FlowInput.carried` and `handed_by`, and the triggers `adopt` and `moved`.
3. Modify `engine/engine/activities/flows.py` (T1): `flow_answer` (idempotent on the wait), `flow_adopt`, and `flow_wait` returning `WaitFacts`.
4. Modify `engine/engine/workflows/flow.py` (T1): `_refusal`, the Update and its validator, `_wait_for_person`, `_go_on_as_new` at both safe points, the carried locals, `placed` reset, the coalesced hand-off, and `ending` in `run()`'s `finally`.
5. Modify `plugins/factory/sfactory/flow.py` (T1): `answer_refusal` called by `flow_answer`.
6. Modify `engine/engine/ops.py` (T1): `answer_flow` through Update-with-Start, and `adopt_waits` in `reconcile`.
7. Modify `runtime/factory_runtime/temporal/replay_check.py` (T1) to report waiting runs and their build.
8. Create `engine/tests/test_flow_wait.py` and `engine/tests/histories/flow-wait-answer.json`; modify `engine/tests/test_flow_engine.py` (the two-build fixture) and `engine/tests/test_upkeep.py` (T1).
9. Modify `plugins/factory/sfactory/flow.py` (`WAIT_KINDS`, using 780's `wait_of`), `engine/engine/attributes.py`, `engine/engine/workflows/flow.py`, `plugins/factory/sfactory/board.py`, `engine/engine/api.py` and `engine/engine/ops.py` (T2): `FactoryWait` at every wait, the current details, the `status` Query, the reconcile report; and their cases in `engine/tests/test_flow_wait.py`, `engine/tests/test_upkeep.py` and `tests/test_flow.py`.
10. Modify `plugins/factory/sfactory/runlog.py` (`waits`), `engine/engine/activities/flows.py` (`flow_remind`), `engine/engine/workflows/flow.py`, `plugins/factory/sfactory/config.py`, `plugins/factory/sdlc/catalog.toml`, `docs/factory-toml.md` and `engine/engine/api.py`; create `plugins/factory/sdlc/flows/tell-waiting.json` and `plugins/factory/sdlc/blocks/notify.toml` (T3); with their cases in `engine/tests/test_flow_wait.py`, `tests/test_runlog.py`, `tests/test_flow.py` and `engine/tests/test_every_face.py`.
11. Modify `engine/engine/ops.py` (`move_upkeep`), `docs/designs/safe-deploys.md` and `engine/tests/test_flow_engine.py` (T4): flow runs take `build_current`, and test 11.
12. Modify `plugins/factory/sfactory/runlog.py` (`reruns`), `engine/engine/api.py`, `tests/test_runlog.py` and `engine/tests/test_every_face.py` (T5): the reruns read on every face.
13. Create `engine/engine/metrics.py` and `engine/tests/test_metrics.py`; modify `engine/engine/worker.py`, `plugins/factory/sfactory/engine.py`, `engine/engine/health.py`, `engine/engine/api.py`, `engine/tests/test_rollout.py` and `engine/tests/test_every_face.py` (T6).
14. Modify `engine/engine/schedules.py`, `engine/engine/api.py` and `engine/tests/test_every_face.py` (T7): the schedule's policy shown.
15. Modify `docs/designs/engine.md` (T1, T6): sections 3, 6 and 7.
16. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [ ] `engine/engine/workflows/flow.py`: a run that waits for a person or an agent's question is a Running workflow in Temporal until it ends, with `FactoryWait` set only while it waits (tests 1, 2, 10).
- [ ] `engine/engine/ops.py` `answer_flow` makes one Update-with-Start call and starts no workflow of its own; a refused answer changes nothing and the face gets exactly the rule's words; an answer the state rules out is refused at once (tests 4, 5).
- [ ] Two different answers to one wait: the first is recorded, the second is refused with "already answered by"; the same answer twice is one result, also across a move; a lost result never leaves the wait stuck (tests 3, 6).
- [ ] An Update in flight never keeps a workflow from ending or moving (test 7).
- [ ] A coalesced flow's waiting run waits in its own workflow and the flow's next pass is not held (test 8).
- [ ] A run on a build that is no longer Current continues as new onto the current one at a wait and at a step boundary, never mid-step, keeping its pin and what the run log does not hold (test 11).
- [ ] A run that waits when T1 ships is adopted by `reconcile`; a `FactoryWait` with no wait in the run log is reported (test 13).
- [ ] A wait with history reminds at the longest past answer time of its step (else its flow, else its project), then each time the wait doubles, and the `tell-waiting` flow tells a person; with no history it sets no timer and says so; `[waits]` is shown and changed on the Desk, the API and the CLI (tests 9, 15, 16, 20).
- [ ] Reruns are counted by step and cause class from the run log and shown on every face (tests 16, 20).
- [ ] The worker serves metrics at a recorded address; the five starter alerts show as health parts on every face and hold a rollout of the engine open while one is down (tests 17, 18, 19, 20).
- [ ] A schedule's overlap policy, catch-up window and time zone are shown on every face with why they do not change from one (test 20).
- [ ] `engine/tests/histories/flow-wait-answer.json` replays on the new definition and `replay_check` names each waiting run and its build (test 12).
- [ ] The follow-up tasks T1 to T9 exist, linked blocked-by as the table says, and 757 and 780 name which of them they use.

## Open Questions

- [ ] Upgrade on continue-as-new is public preview. Recommended: adopt it (the engine already uses `AUTO_UPGRADE` on continue-as-new in two places) and pin the SDK and server versions the engine runs; revisit when it is generally available.
- [ ] Activity pause for a person's hold of a running step. Recommended: do not build until a person asks to hold a running step; D6 names the mechanism.
- [ ] The Task Failures view's dynamic-config key was not read from the docs page for this design. Recommended: T6 reads it from [the Web UI page](https://docs.temporal.io/web-ui) and the server's compose file before it changes the server's config.
- [ ] A person is told through `factory notify`, a desktop notification on the engine's machine. Recommended: ship it as the default channel in T3, because it is the one channel the factory has; a phone or chat channel is a department's own flow on the same events, or a task of its own.
- [ ] A coalesced flow's waiting run moves to its own workflow (a child with `ABANDON`). Recommended: yes, as written in D1, because otherwise a person's wait would hold every later pass of the flow.
- [ ] `run.waiting` tells only runs on a task (`_freed`); a run on another subject is first told at its first reminder, and not at all when its project has no answered wait yet. Recommended: leave `run.waiting` as it is (dispatch listens to it) and decide in T3 whether `tell-waiting` should also hear a wait open on other subjects.
- [ ] Task split: this task is a decision and builds nothing; creating T1 to T9 needs a person's yes (an unattended run never runs `factory task new`). Recommended: create them in the order of the table when this design is approved.
