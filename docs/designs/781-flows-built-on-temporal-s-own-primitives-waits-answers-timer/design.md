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
| 1 | `engine/engine/models.py` | Modify | [T1] `AnswerInput`, `Answered`, `WaitFacts` (typed, one object each); `FlowInput.trigger` gains `resume` (the answer trigger and its three fields leave in T9) |
| 2 | `engine/engine/workflows/flow.py` | Modify | [T1] the wait stays inside the run's workflow: `answer` Update with validator, the wait loop, `wait` Query; [T3] the reminder timer; [T4] continue-as-new at step boundaries and waits on a new build; [T2] the memo, current details and `FactoryWait` set at each wait; [T5] the retry counter |
| 3 | `engine/engine/activities/flows.py` | Modify | [T1] `flow_answer` (the one place an answer is checked and written), `flow_adopt` (a resumed workflow takes the run over under the run log's lock), `flow_wait` returns `WaitFacts`; [T3] `flow_remind_after`, `flow_remind` |
| 4 | `engine/engine/ops.py` | Modify | [T1] `answer_flow` is one Update-with-Start call and returns the `Answered` the workflow gave; [T4] `move_upkeep` also tells open flow runs on an older build; [T2] `ensure_namespace` registers the new attribute |
| 5 | `engine/engine/attributes.py` | Modify | [T2] `WAIT` (Keyword `FactoryWait`: what the run waits for, set only while it waits), in `KEYS` |
| 6 | `plugins/factory/sfactory/runlog.py` | Modify | [T2] `waiting(run)` is the one function that says whether a run waits on a person (a human step or an agent's question), on the spend switch, a place, an event or the build, and what it asks; [T3] `answer_seconds` reads how long past waits of a step took |
| 7 | `plugins/factory/sfactory/board.py` | Modify | [T2] `mark()` reads `runlog.waiting`, not its own test of a human step (task 780 builds this row; T2 only checks it) |
| 8 | `plugins/factory/sfactory/flow.py` | Modify | [T1] `answer_refusal` stays the one rule of what an answer may be and is asked by `flow_answer`; [T9] the `trigger="answer"` start path and its comments leave |
| 9 | `runtime/factory_runtime/process/once.py` | Modify | [T5] the once-per-cause rerun counts each rerun on the workflow's replay-safe metric meter, tagged by the cause's class |
| 10 | `runtime/factory_runtime/temporal/replay_check.py` | Modify | [T1] a run that waits is now an open execution: the check reports, for each, that it waits and on which build, so a deploy that would strand one says so |
| 11 | `engine/engine/worker.py` | Modify | [T6] the SDK `Runtime` with a Prometheus endpoint, created before any other Temporal code |
| 12 | `engine/engine/metrics.py` | Create | [T6] reads the worker's own metrics endpoint and judges the five starter alerts from it |
| 13 | `engine/engine/health.py` | Modify | [T6] `Vitals.parts` gains `pollers`, `history` (non-determinism, message too large, resource exhausted) and `queue` (schedule-to-start against the engine's own healthy baseline) |
| 14 | `engine/engine/settings.py` | Modify | [T6] `metrics_port` (the engine's port setting, derived as the other ports are) |
| 15 | `engine/engine/api.py` | Modify | [T3] the reminder setting named on the read that shows it and the action that changes it; [T6] health parts; [T2] the waiting read; [T7] the schedule's policy |
| 16 | `engine/engine/schedules.py` | Modify | [T7] the schedule's overlap policy, catch-up window and time zone are read back for every face as facts that do not change from a face, with why |
| 17 | `plugins/factory/sfactory/config.py` | Modify | [T3] `[waits] remind` and `[waits] remind_after_seconds` in `WRITABLE_FACTS` (empty: derived) |
| 18 | `docs/factory-toml.md` | Modify | [T3] the `[waits]` section |
| 19 | `docs/designs/engine.md` | Modify | [T1] section 3 (one workflow per run, open across waits), section 6 (pinned, upgraded by continue-as-new), section 7 (metrics, health parts) |
| 20 | `docs/designs/safe-deploys.md` | Modify | [T4] section 3: patch markers are the fallback for an open run on an old build only; the lifecycle gains "a run moves by continue-as-new" |
| 21 | `engine/tests/test_flow_wait.py` | Create | [T1] [T3] the wait, answer, reminder and move behaviours on a time-skipping server |
| 22 | `engine/tests/histories/flow-wait-answer.json` | Create | [T1] a recorded history of a run that waits, is answered and continues as new, replayed on every build |
| 23 | `engine/tests/test_flow_engine.py` | Modify | [T1] the existing "waits for a person and goes on after the answer" scenario runs the new path; the answer-restarts-a-workflow cases go |
| 24 | `engine/tests/test_metrics.py` | Create | [T6] the starter alerts judged from fixed scrape text |
| 25 | `engine/tests/test_every_face.py` | Modify | [T3] [T6] the reminder setting and the health parts are held to every face |
| 26 | `runtime/tests/test_once.py` | Modify | [T5] a rerun is counted, once per cause |

## Technical Design

### What Temporal gave, what the engine built beside it (verified in the worktree on 27 Dec)

| Part | Today (code) | What Temporal has | Gap that hurt |
|---|---|---|---|
| A wait for a person | the step opens in the run log and the workflow ends (`docs/designs/engine.md:96`, `engine/engine/workflows/flow.py` `return FlowResult(state="waiting"...)`) | keep the workflow open and wait with `wait_condition` and a timeout | Temporal says "Completed" while the run waits |
| An answer | `ops.answer_flow` (`engine/engine/ops.py:2927`) checks in engine code, `start_flow` with `trigger="answer"` under `<run>/<step>-<attempt>`, then waits on `recorded` | an Update with a validator; Update-with-Start | check-then-start is not atomic; a run is many executions of many ids |
| The spend switch, a place, an event | already inside the workflow: `_until` on `wait_condition` and a signal (`flow.py` `_until`, `_place`, the hold loop) | the same | none: the engine already waits this way for everything but a person |
| New code reaching a waiting run | none: a run that waited had ended, so the answer starts on the current build; feeds take a `move` signal and continue as new (`ops.move_upkeep`) | pinned plus upgrade on continue-as-new, a Signal to wake sleepers | a run that stays open would stay on its first build |
| Reminders | none | a timer in the wait, an activity that notifies, then wait again | nobody was told |
| Retries | `STEP_RETRY = RetryPolicy(maximum_attempts=1)` (`runtime/factory_runtime/process/steps.py:37`) and `once_per_cause` (`process/once.py`) in the workflow | retry policy with non-retryable types and `next_retry_delay` | none seen; the record of retries is not measured |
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
as Temporal's page says to. Before it continues, the workflow waits for `workflow.all_handlers_finished` and never
continues from a handler ([message passing](https://docs.temporal.io/develop/python/workflows/message-passing)).

Why: the flow's state is already in the run log and in the run's pinned flow (`pin_run`, `docs/designs/engine.md` §6),
so a continue-as-new carries only `FlowInput(run_id=…, trigger="resume")` and the next execution reads where the run is
from `flow_next`, as an answer's workflow does today. A run therefore follows new code at step boundaries and waits, which
is what "flow and config changes go live, runs in flight follow at step boundaries" needs, and a step that works is never
moved mid-way. The engine's `patched` markers stay as the fallback Temporal names ([patching](https://docs.temporal.io/patching))
for executions that began before this change, and `runtime/factory_runtime/temporal/patches.py` says when each may go
(D10). History growth is not a reason against: a wait adds a timer and a reminder activity per reminder; Temporal's
warning is 10,240 events or 10 MB ([limits](https://docs.temporal.io/workflow-execution/limits)), and the workflow
continues as new when `is_continue_as_new_suggested()` too, as `FeedWorkflow` does.

What the engine keeps of its own and why: the run log row stays (rule 9: faces read projections flows keep current), and
`taking_over`/`Moved` in `plugins/factory/sfactory/flow.py` stay as the compare-and-set of "which workflow drives this run"
(D2: a resumed workflow adopts the run under the run log's lock). The awake hold (`engine/engine/awake.py`) is unchanged:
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

**Choice: C.** `FlowWorkflow` gets `@workflow.update(name="answer")`. Its validator is synchronous and looks only at
the workflow's own state (the run is not ending; this wait has not been answered by the same update id); a refusal
there never reaches history. The handler holds an `asyncio.Lock` (Temporal's own advice for concurrent handlers), waits
until the workflow is at the wait, then runs the activity `flow_answer`, which asks `answer_refusal` and writes the answer
and the run log under the run's lock, as `flow.answer` does today; the one rule has one owner and runs in the one place
that writes. A refusal is a non-retryable `ApplicationError` of type `Refused` whose message is the words the face shows. The
Update returns `Answered` (who, outcome, what the run does next, when) only after the run log is written, so a face reads its own
write and `recorded`/`confirmed` are no longer needed for an answer.

The service keeps its preview (rule 9: "the service checks and previews, then starts the flow"): `ops.answer_flow` still
reads the inbox item and refuses early with the same words, but the authority is the activity inside the workflow.

Idempotency: the update id is `answer/<run>/<step>/<attempt>/<digest of outcome and note>`. The same click sent twice is one
Update (Temporal returns the first result for a repeated id); a different answer to the same wait reaches the handler and
is refused as "already answered by X: <outcome>": the first decision wins, as task 757 asks.

Update-with-Start covers a run with no open workflow, which is every run that waits when this ships (D10) and any run whose
workflow was lost: `ops.answer_flow` always calls `execute_update_with_start_workflow` on the run's workflow id with
`WorkflowIDConflictPolicy.USE_EXISTING` and `ALLOW_DUPLICATE`. If the workflow is open it joins it; if not, it starts one
with `FlowInput(trigger="resume")`, whose first act is `flow_adopt`: under the run log's lock it proves that the run waits at
this step with no live driver, else the workflow ends and the Update says "not waiting". That keeps a stale click from
starting a second driver of a run.

### D3. One owner per fact: Temporal's and the run log's

| Fact | Owner | Readers and how they stay true |
|---|---|---|
| The run is executing, waiting, done | the workflow (Temporal) | Temporal's UI and CLI: status Running, `FactoryWait` attribute, current details, the `wait` Query |
| That an answer happened, who gave it, when | the workflow's history (the accepted Update) | the run log row is its projection, written in the same step by `flow_answer`, keyed by the update id |
| What a run waits for, its question, its brief, since when | the run log (`runlog.waiting`, one function) | the Desk, API and CLI read it (rule 9); `board.mark`, `flow.waiting` and the inbox stop having their own tests (task 780) |
| An agent's question to a running session | `sessions/<run>/<step>.asks.json` (`agentsession.py`) | kept: it is a message to a process that is still running; Temporal has no channel from a workflow to a local process except the activity's own heartbeat, and the activity owns that process |
| Which workflow drives a run | the run log (`run.workflow`, `taking_over`) | kept as the compare-and-set of D2; a run's workflow id no longer changes at an answer |

A waiting run is visible in Temporal's own tools without a second record: the workflow sets, at each wait, the search
attribute `FactoryWait` (Keyword: `person`, `agent-question`, `spend`, `place`, `event`, `build`; unset when it works), its
current details (`workflow.set_current_details`, markdown, "waiting for approval of design: <first line>, since …") and
answers the Query `wait`. Reasons: search attributes are for finding collections ("[not for state](https://docs.temporal.io/search-attribute)"),
and "which runs wait on a person" is a collection; the finer facts (the question, the brief) are state and stay in the
run log, which the attribute and the details only point at. The self-hosted limit is 10 custom Keyword attributes per
namespace and the engine uses five, so one more fits. Adding the attribute is a non-deterministic change for open
executions ([observability](https://docs.temporal.io/develop/python/platform/observability)): pinned builds cover it, and it is guarded by a patch
for the executions that continue on the same build. The Desk does not poll Queries ([APS best practice](https://docs.temporal.io/best-practices/managing-aps-limits)):
it reads the run log.

A check keeps the two honest (rule 4): the upkeep pass lists runs with `FactoryWait IS NOT NULL` against the run log's open
waits; a wait the run log shows with no open workflow is not rescued silently, it appears in the engine's health as a
finding, and the next answer's Update-with-Start restarts it (D2).

### D4. Reminders and escalation on a durable timer

| Option | Reference | Verdict |
|---|---|---|
| A. Nothing (today) | the [approval page](https://docs.temporal.io/design-patterns/approval) names "No timeout" its first pitfall | nobody was told on 26 Dec |
| B. A timeout that rejects or cancels | the same page (fallback path) | wrong: a person's wait is not the engine's to decide |
| C. Wait with a timeout, run a notification activity, wait again | the page's escalation example; [durable timers](https://docs.temporal.io/workflow-execution/timers-delays): workers consume nothing while a timer waits; sample [`updatable_timer`](https://github.com/temporalio/samples-python/tree/main/updatable_timer) (a sleep that a signal moves, built on `wait_condition`) | chosen |

**Choice: C.** The timeout path is stated: remind, again and again, never decide. The wait loop is
`wait_condition(answered or moving, timeout=gap)`; on timeout the activity `flow_remind` runs, which emits an event `run.late`
through the same `_tell` that `flow_wait` uses for `run.waiting` (`_freed`, `engine/engine/activities/flows.py:573`), with the id `<run>/run.late/<n>` so a retry sends it once, so who is told, and how, is
a flow departments write (rule 9), never code in the engine; it also writes the reminder to the run log so every face shows
"late: reminded 2 times". Late signals are not a hazard: an answer is an Update, so one that comes after a reminder is just
the answer ([approval pitfalls](https://docs.temporal.io/design-patterns/approval)).

How long (rule 10, tried in order): a status or event? There is none that says "late". A probe or a derived value? Yes: the
run log has every past wait of the step (`runlog.answer_seconds(project, process, step)`, from the `waited` and step rows, kept
for `retention_days`). The first reminder is at the longest past answer time of that step; the next at the same gap again
(each gap a fact of the step's own history, never a guess or the same constant). With no history the activity returns no gap, the
workflow waits with no timer, and every face says "no history to judge lateness by yet"; the first answer creates it. A
person overrides with `[waits] remind_after_seconds` (empty means derived) or turns reminders off with `[waits] remind = false`,
both `WRITABLE_FACTS` of the `settings` kind, so they change through `settings.change` and show on every face (rule 12). The
gap is read through an activity at each wait, so it reaches the workflow as a recorded result, not a live read of settings (practice `workflows.config-at-start`).

### D5. Retries

| Option | Reference | Verdict |
|---|---|---|
| A. Keep: attempts 1, once per cause in the workflow | [error handling](https://docs.temporal.io/best-practices/error-handling): classify errors, mark permanent non-retryable; "set maximum attempts or schedule-to-close", the default policy has none | chosen for step activities |
| B. A retry policy on every activity | [detecting activity failures](https://docs.temporal.io/encyclopedia/detecting-activity-failures): "The default Retry Policy has no attempt limit"; `next_retry_delay` ([timeouts](https://docs.temporal.io/develop/python/activities/timeouts)) | wrong for steps: a retry is a paid agent session resumed with feedback; Temporal's policy counts attempts and has no notion of "the same cause twice", which is the engine's rule (`once_per_cause`) and a person's cost rule |
| C. Policy for housekeeping reads | the same pages | no case needs it: reads (`flow_next`, `flow_check`) already fail the run visibly, and a number of attempts would be a chosen value with no signal (rule 10) |

**Choice: A, with Temporal's classes and measure.** What is taken: the classification (a permanent failure is a
non-retryable `ApplicationError`, kept unwrapped, which `once.final` already honours) and Temporal's metric meter, so the
record of retries is measured: `once_per_cause` counts each rerun on `workflow.metric_meter()` (replay-safe) as
`solo_step_rerun` tagged by the cause's class (low cardinality: the class, never the first line). The run log keeps the
cause line and which retry it was; faces already show it. Why the engine's own stays: Temporal has nothing that retries
once per distinct cause, and the rule is the project's (engineering rules §6/§7). `next_retry_delay` is not used: the
pause before a rerun after a world failure (`world_pause`, `flow.py` `nxt.after_world`) is a workflow sleep already, derived
from `Retry-After` where one exists (`activities/flows.py:129`).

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

**Choice: C.** The worker creates the `Runtime` with a Prometheus endpoint on `127.0.0.1:<metrics_port>` before any other Temporal
code (`global_tags` only the deployment name: a build id as a tag grows a series per deploy). `engine/engine/metrics.py` reads the
endpoint's text (the format is plain) and judges the five starter alerts, each from a signal, not a threshold of ours (rule 10):
pollers: `num_pollers` reaches 0 for a poller type (a state); non-determinism, message too large and RESOURCE_EXHAUSTED: any occurrence of
`workflow_task_execution_failed` with that `failure_reason`, or `request_failure` with that status (events); schedule-to-start: the
engine's own p99 of `workflow_task_schedule_to_start_latency` against its own p99 from the last healthy day, as the page says ("from your own
data"; the page's 5 s is a starting point, not ours). They become `Vitals.parts` (`pollers`, `history`, `queue`), which the Desk's header, `GET /api/v1/health` and the CLI
already show and the deploy's soak already reads (`engine/engine/health.py`), so a rollout of the engine stays unfinished while one is down. A deploy makes
pollers and non-determinism blip: the judgment waits for the soak, which is the "for" duration the page says to set longer than a rollout.
The Task Failures view needs a dynamic config on a self-hosted server ([web UI](https://docs.temporal.io/web-ui)); T6 reads the config key
from that page and the server's compose file, enables it and names the view in the health's finding. Metrics are measured: the figures the Desk's flows pages show are
from the run log; the new counters (reruns, reminders, waits) are Temporal's and read from the same endpoint.

### D9. What builds on it: 757 and 780

- **780, "A run waiting for a person shows as waiting"** needs no wait of its own: it makes `runlog.waiting` the one function that says whether a run
  waits and on what, read by `task show`, the board's `mark()`, the inbox and the Desk (today `flow.waiting` includes an agent's question and
  `board.mark` does not: `plugins/factory/sfactory/flow.py:3521`, `plugins/factory/sfactory/board.py:316`). It can land first. T2 then sets
  `FactoryWait` and the current details from the same function's result, which the `flow_wait` activity returns to the workflow, so Temporal's view
  and the faces never disagree by construction.
- **757, "A task's run can always be redirected, and a step can recommend where"** is the same wait with four fixed answers. Each of its
  decisions ("Do it", "Something else", "Go on here", "Stop") is an outcome of the `answer` Update (D2), so: the first decision wins by the Update's
  validator and lock (its criterion "a second answer is refused with already answered"), a dispatch run decides through the same Update from a script step, and a
  recommendation is a typed exit word the workflow turns into the decision's outcomes, as `exits` and `hands_over` do (`engine/engine/handover.py`). Redirecting a run
  that is open but not waiting ("replaces run X at step Y") is `stop_run` plus a new start, one flow run; it needs no new Temporal mechanism and
  becomes simpler because the run has one workflow to cancel, not one per turn. 757 is blocked by T1; its design can be written before.

### D10. Migration and order

- **Runs in flight.** No run needs moving by hand. A run that works when T1 ships is on a pinned old build: it ends or waits in the old way, because the old code does. A run that
  waits has no open workflow; its answer reaches it through Update-with-Start (D2), which starts a new-code workflow under the run's workflow id with `resume`. So the old
  and the new code share no answer path: the old one is simply never called again, and no `if` in the new code asks which a run is. A run that waits when T4 ships continues as
  new on the signal.
- **Replay.** `runtime/factory_runtime/temporal/replay_check.py` runs before every deploy over every open run (it already streams each history through the new
  definition, and lists signals and updates the history received that no handler takes). T1 adds `engine/tests/histories/flow-wait-answer.json`: a recorded run through
  start, wait, answer, step, continue-as-new, replayed on the new definition; each later change to `flow.py` keeps it passing or versions itself with a patch, per `docs/designs/safe-deploys.md` §3 and
  `runtime/factory_runtime/temporal/patches.py` (which answers "may this patch go" from the open runs). The existing `flow-417.json` keeps replaying on its own build.
- **Order** (blocked-by links): T1 first; T2, T3, T4 each after T1; T5, T6, T7 independent of T1 and of each other; T8 (757's rebuild on the Update) after T1 and 757's own
  design; T9 after T1 and T4 and after no run on a pre-T1 build is open (`patches.py` says when).

### The follow-up tasks

| Key | Task | Delivers | Blocked by |
|---|---|---|---|
| T1 | A run's workflow stays open at a wait and takes the answer as an Update | D1 (open wait), D2, the replay history, engine.md §3 | none |
| T2 | A waiting run is found and read in Temporal's own tools | `FactoryWait`, current details, `wait` Query, `runlog.waiting` checked against it (780's function stays the owner) | T1 |
| T3 | A wait reminds, on a durable timer, from the step's own history | D4, `[waits]` settings, the reminder event | T1 |
| T4 | Open flow runs follow a deploy by continue-as-new | D1 (upgrade), `move_upkeep` for flows, safe-deploys.md §3 | T1 |
| T5 | Reruns are counted by cause | D5 | none |
| T6 | The engine's Temporal health: SDK metrics, starter alerts, Task Failures view | D8 | none |
| T7 | A schedule's policy is shown on every face | D7 | none |
| T8 | 757 is built on the answer Update | D9 | T1 and 757's design |
| T9 | The answer-starts-a-workflow path leaves | removes `trigger="answer"` and its fields and the old tests | T1, T4 |

### What does not change

The run log and its schema; `flow_next` and the state machine (`sfactory/flow.py` `advance`); the pin of a run to its flow's commit; run places and the spend
switch (already workflow waits); `taking_over`; the liveness interceptor and the awake hold; the feeds' continue-as-new and `move`; schedules'
behaviour; `STEP_RETRY` and `once_per_cause`'s rule; the split of `runtime/` (generic, Temporal) from `engine/` (the factory's flows).

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where a person's wait lives | inside the run's workflow | the engine already waits there for every other cause; Temporal's approval pattern |
| How an answer enters | Update with a validator, via Update-with-Start | synchronous result, rejection before history, atomic start-or-join |
| Where answer rules are checked | the `flow_answer` activity, the validator checks state only | validators cannot be async or do I/O; one owner of the rule (`answer_refusal`) |
| How new code reaches an open run | pinned, continue-as-new at step boundaries and on the `build_current` signal at waits | Temporal's versioning table; patching stays the fallback |
| Reminder interval | the step's own longest past answer time; none without history | rule 10: a fact, never a guess |
| Retries | engine's once-per-cause, with Temporal's error classes and meter | Temporal cannot count distinct causes |
| Start-to-close | none, the heartbeat bound is the liveness | rule 10; heartbeat timeout detects what the page's recommendation guards |
| Activity pause | not now | no person's hold of a running step exists |
| Monitoring | the SDK endpoint judged into the engine's health | one place in every face, no second service |

## Code Examples

```python
# engine/engine/models.py  (beside FlowInput; `BaseModel` is imported already)
class AnswerInput(BaseModel):
    """What the `answer` Update takes: one object, so a field can be added without breaking an open run."""
    step: str
    attempt: int
    outcome: str
    note: str = ""
    who: str = "cli"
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
    next: str = ""  # what the run does next, in words


class WaitFacts(BaseModel):
    """What `flow_wait` knows of the wait it opened, for the workflow's Temporal-side record (D3) and its reminders (D4)."""
    kind: str  # person | agent-question | spend | place | event | build
    step: str
    attempt: int
    says: str  # one line: what it asks
    since: str
    remind_after: float = 0.0  # seconds; 0 means none (no history, or reminders off)
```

```python
# engine/engine/workflows/flow.py  (FlowWorkflow: new state in __init__, the Update and its validator, and the wait loop;
# `asyncio` and `ApplicationError` are imported already or added to the existing imports)
        # in __init__, after self.done = False:
        self.lock = asyncio.Lock()  # one answer at a time (Temporal's advice for concurrent handlers)
        self.wait: WaitFacts | None = None  # set while the run waits for a person
        self.answered: Answered | None = None
        self.moving = False  # a newer build is current: continue as new at the next safe point
        self.adopted = False  # a resumed workflow took the run over, or found it was not ours to take
        self.ending = False

    @workflow.signal(name="build_current")
    def a_new_build_is_current(self) -> None:
        """The deploy made a new build current (engine/behind.py, ops.move_upkeep): a start that waits for one, and a run that waits
        for a person, go on as new on it."""
        self.build_current = True
        self.moving = True

    @workflow.query
    def waiting(self) -> dict[str, str]:
        return {} if self.wait is None else self.wait.model_dump()

    @workflow.update(name="answer")
    async def answer(self, inp: AnswerInput) -> Answered:
        async with self.lock:
            await workflow.wait_condition(lambda: self.wait is not None or self.ending)
            if self.wait is None or (self.wait.step, self.wait.attempt) != (inp.step, inp.attempt):
                raise ApplicationError(f"run {self.run_id} is not waiting for {inp.step}", type="Refused", non_retryable=True)
            if self.answered is not None:
                raise ApplicationError(f"already answered by {self.answered.who}: {self.answered.outcome}", type="Refused",
                                       non_retryable=True)
            # a refusal raises a non-retryable ApplicationError of type Refused: its message is the words a face shows
            given = await workflow.execute_activity(
                "flow_answer", FlowAnswerInput(ref=self.ref, run_id=self.run_id, update_id=workflow.current_update_info().id,
                                               answer=inp),
                result_type=Answered, retry_policy=STEP_RETRY, summary="check and record the answer")
            self.answered = given
            return given

    @answer.validator
    def _answer_state(self, inp: AnswerInput) -> None:
        # state only: a validator cannot be async or read the run log; a refusal here never reaches history
        if self.ending:
            raise ApplicationError(f"run {self.run_id} is ending", type="Refused", non_retryable=True)
        if self.answered is not None:
            raise ApplicationError(f"already answered by {self.answered.who}: {self.answered.outcome}", type="Refused",
                                   non_retryable=True)

    async def _wait_for_person(self, step_in: FlowStepInput, facts: WaitFacts, inp: FlowInput) -> FlowResult | None:
        """The run waits here for its answer, in this workflow, with a durable timer for the reminder. None: answered, the loop
        goes on (flow_next reads where the run is). A FlowResult: the run ended while it waited. Continues as new when a newer
        build is current (D1)."""
        self.wait, self.answered, reminded = facts, None, 0
        workflow.upsert_search_attributes([attributes.WAIT.value_set(facts.kind)])
        workflow.set_current_details(f"waiting for {facts.step}: {facts.says}\nsince {facts.since}")
        while self.answered is None:
            timeout = timedelta(seconds=facts.remind_after) if facts.remind_after > 0 else None
            try:
                await workflow.wait_condition(lambda: self.answered is not None or self.moving, timeout=timeout)
            except asyncio.TimeoutError:
                reminded += 1
                await self._state("flow_remind", step_in.model_copy(update={"reminded": reminded}), StepResult)
                continue
            if self.answered is None and self.moving:
                await workflow.wait_condition(workflow.all_handlers_finished)  # never continue from inside a handler
                self.ending = True
                workflow.continue_as_new(
                    inp.model_copy(update={"trigger": "resume", "run_id": self.run_id}),
                    initial_versioning_behavior=workflow.ContinueAsNewVersioningBehavior.AUTO_UPGRADE)
        self.wait = None
        workflow.upsert_search_attributes([attributes.WAIT.value_unset()])
        return None
```

```python
# engine/engine/workflows/flow.py  (_drive: at the top of the step loop, before `flow_next` is read; and the two places that
# end with state="waiting" today now call _wait_for_person and `continue` the loop instead of returning)
            if self.moving or workflow.info().is_target_worker_deployment_version_changed() \
                    or workflow.info().is_continue_as_new_suggested():
                await workflow.wait_condition(workflow.all_handlers_finished)
                self.ending = True
                workflow.continue_as_new(
                    inp.model_copy(update={"trigger": "resume", "run_id": self.run_id}),
                    initial_versioning_behavior=workflow.ContinueAsNewVersioningBehavior.AUTO_UPGRADE)
```

```python
# engine/engine/ops.py  (the end of answer_flow, replacing from `ref = FlowRef(...)` to its `return workflow_id`; the checks above
# it are the preview and stay; imports: `from temporalio.client import WithStartWorkflowOperation`,
# `from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy`, `from temporalio.exceptions import ApplicationError`,
# `from temporalio.client import WorkflowUpdateFailedError`, `import hashlib`; AnswerInput, Answered from engine.models)
    ref = FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project, process=run.process)
    attempt = run.open_step.attempt if run.open_step else 1
    workflow_id = run.workflow or f"{ref.workflow_prefix}/{run_id}"
    digest = hashlib.sha256(f"{outcome}\n{note}".encode()).hexdigest()[:12]
    starting = FlowInput(ref=ref, run_id=run_id, target=run.target, subject=run.subject, who=who, person=person, trigger="resume")
    start = WithStartWorkflowOperation(
        FlowWorkflow.run, starting,
        id=workflow_id, task_queue=TASK_QUEUE, search_attributes=attributes.at_start(starting),
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING, id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE)
    try:
        answered = await client.execute_update_with_start_workflow(
            FlowWorkflow.answer,
            AnswerInput(step=step, attempt=attempt, outcome=outcome, note=note, who=str(who), person=person,
                        ticked_all=ticked is True, ticked=sorted(ticked) if isinstance(ticked, set) else [], discussed=discussed),
            start_workflow_operation=start, id=f"answer/{run_id}/{step}/{attempt}/{digest}", result_type=Answered)
    except WorkflowUpdateFailedError as e:
        if isinstance(e.cause, ApplicationError) and e.cause.type == "Refused":
            raise OpError(e.cause.message) from e
        raise
    log_action(settings, who, "flow-answer", f"{run.project}/{run.process}/{run_id}.{step}", None, outcome)
    return workflow_id
```

```python
# engine/engine/ops.py  (move_upkeep: the query lists flow runs too; a flow run takes `build_current`, a feed `MOVE`)
    async for wf in client.list_workflows(f"WorkflowType IN ({names}, 'FlowWorkflow') AND ExecutionStatus = 'Running'"):
        ...  # as it is; then, in place of `await handle.signal(MOVE)`:
        await handle.signal("build_current" if wf.workflow_type == "FlowWorkflow" else MOVE)
```

```python
# engine/engine/attributes.py  (beside READ; `KEYS` gains WAIT)
WAIT = SearchAttributeKey.for_keyword("FactoryWait")  # what the run waits for, set only while it waits: person, agent-question, spend, place, event, build
KEYS = (PROJECT, PROCESS, RUN, TRIGGER, READ, WAIT)
```

```python
# runtime/factory_runtime/process/once.py  (in once_per_cause, in the except branch after the cause is new and before it starts again;
# `workflow` is imported already)
            workflow.metric_meter().with_additional_attributes({"cause": type(error.cause).__name__}).create_counter(
                "solo_step_rerun", "reruns of a step's activity after a new cause").add(1)
```

## Principles

- principles.reuse: Every part uses what exists: `wait_condition` and `_until` (the spend switch's wait), `build_current` and `move_upkeep`, `answer_refusal`, the run log, the `run.waiting` event's `_tell`, the `settings` kind, `Vitals`; new only where none fits (the `answer` Update, `FactoryWait`, `metrics.py`), and the reason is written in each decision.
- principles.a-flow: Who is told of a late wait is a flow a department writes on the `run.late` event, not code; the answer is a state change through the one service and a flow's workflow.
- principles.generic: Names no project or domain; holds for every flow, repo and tracker; the 754 case is the evidence only.
- principles.root-cause: The root cause is a wait modelled as the end of a workflow; the class (any wait, any answer) is fixed by one workflow per run and one Update, not a retry or a patch for 754.
- principles.simple: Each part is needed by a stated case (D1 to D10); activity pause, async completion and Temporal retry policies are not adopted, with the reason.
- principles.prior-art: Temporal's approval pattern, message passing, versioning, upgrade on continue-as-new, schedules, error-handling, worker alerting pages and samples `message_passing/update_with_start/lazy_initialization` and `updatable_timer`, read on 27 Dec, cited per decision; what is taken and left is in each table.
- principles.scales: One workflow shape for any number of runs and flows; `FactoryWait` kinds and `Vitals.parts` are data; a new wait cause is a kind string, not new code.
- principles.a-setting: `[waits] remind` and `[waits] remind_after_seconds` (empty: derived) are settings of the `settings` kind; `metrics_port` is a port setting like the others; nothing else is tuned.
- principles.one-owner: D3 is the table: Temporal owns execution, waits, timers and the answer; the run log is the projection; `runlog.waiting` is the one reader; a check compares `FactoryWait` with the run log.
- principles.one-pattern: No page is drawn here; the Desk shows the new parts as the health parts and the settings it already has.
- principles.decision-first: REVIEW.md leads with the verdict and the choices; the long tables stay here.
- principles.no-magic-values: reminders from the step's own history, none without; no start-to-close (the heartbeat bound is the liveness, written in D6); alerts from states, events and the engine's own healthy baseline; tests drive time with a time-skipping server.
- principles.code-over-agent: No agent step is added or changed; every part here (the wait, the answer check, the reminder gap, the alerts) is code.

## Constraints & Verification

- Names: `FlowWorkflow.answer` (Update `answer`), `FlowWorkflow.waiting` (Query `waiting`), activities `flow_answer`, `flow_adopt`, `flow_remind_after`, `flow_remind`; search attribute `FactoryWait`; metric `solo_step_rerun`; file `engine/engine/metrics.py`. Messages take one object (`workflows.one-input`).
- Workflow code reads no settings and no files: the reminder gap, the wait's kind and the refusal words reach it as activity results (`workflows.config-at-start`, `workflows.deterministic`).
- A handler never continues as new; the main method does, after `all_handlers_finished` (`workflows.drain-handlers`). A handler awaits no condition forever: it ends when the workflow ends (`self.ending`).
- A refusal is a non-retryable `ApplicationError` of type `Refused`; it is never wrapped (error-handling page). A face prints its message and nothing else; any other failure is shown as a failure.
- A resumed workflow adopts the run before it does anything (`flow_adopt`); a run that does not wait there ends that workflow as `skipped` and the Update says "not waiting".
- Adding an upsert or a handler changes open executions: each change to `flow.py` runs `replay_check` against `engine/tests/histories/*.json` and open runs, and is pinned or patched (`workflows.versioning`).
- Do not: add a second record of a wait outside the run log and Temporal's attribute; poll a Query from a face; set a start-to-close or an attempt count without a signal; keep a path "for old runs" in the new code; add a timer to a step (only to a wait); end a workflow at a wait.
- What does not change is listed above; the `runtime/` and `engine/` split holds: `once.py` stays generic, the `FactoryWait` and the answer are the factory's, in `engine/`.

## Testing Approach

The workflow practice's rule: real workflows on the test environment with time skipping, mocks under the real activity names, conditions not sleeps, a recorded history replayed (`workflows.tests`, `testing.deterministic`).

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | A run waits open and goes on after an Update | `engine/tests/test_flow_wait.py` | integration (time-skipping server) | the workflow is Running while the run waits; `FactoryWait` is `person`; the answer returns `Answered` after the run log shows it; the run goes to the exit's next step in the same workflow id |
| 2 | First answer wins | `engine/tests/test_flow_wait.py` | integration | two concurrent answers with different outcomes: one `Answered`, one `Refused` "already answered by X"; the same click twice returns the same result |
| 3 | A refused answer starts nothing and says why | `engine/tests/test_flow_wait.py` | integration | an outcome the step does not take, a note-less `revise`: the Update fails with the `answer_refusal` words; the run still waits |
| 4 | An answer with no open workflow starts one (legacy wait) | `engine/tests/test_flow_wait.py` | integration | a run log row waiting with no workflow: Update-with-Start starts a `resume` workflow that adopts it and goes on; a stale click for another step ends as "not waiting" and starts no driver |
| 5 | A late wait reminds, then goes on when answered | `engine/tests/test_flow_wait.py` | integration | with a past answer time of N: a reminder runs at N then at 2N on the skipped clock, one event each; with no history: no timer, the face says so; the answer after a reminder is taken |
| 6 | A run on an old build moves by continue-as-new | `engine/tests/test_flow_engine.py` | integration (pinned worker, new Current, as `test_pin.py` does) | the `build_current` signal at a wait, and the flag at a step boundary, each continue as new onto the new build with the same workflow id and `FactoryRun`; no step is cut |
| 7 | The recorded history replays | `engine/tests/test_flow_wait.py` | replay | `flow-wait-answer.json` replays on the new definition; `replay_check` reports a waiting run and its build |
| 8 | A rerun is counted once per cause | `runtime/tests/test_once.py` | unit | two causes: two counts tagged by class; the same cause twice: one count and the failed path |
| 9 | The starter alerts from fixed scrape text | `engine/tests/test_metrics.py` | unit | pollers 0, a non-determinism count, schedule-to-start above the baseline each give their health part; healthy text gives none; a missing endpoint is "unknown", not healthy |
| 10 | The reminder setting and health parts are on every face | `engine/tests/test_every_face.py` | contract | the Desk, API and CLI show and change `[waits]`; the new parts show on all three |

Fixtures to reuse: `engine/tests/worker_fixture.py` (stand-in activities under the real names), `engine/tests/test_pin.py` and `test_behind.py` (a new Current build), `engine/tests/histories/flow-417.json` (the recording format), the run log's test fixtures in `engine/tests/repo_fixture.py`.

## Implementation Checklist

1. Create the follow-up tasks T1 to T9 of the table "The follow-up tasks", each with the files its letter names in the Files table and the blocked-by links, and sized from the rows (T1 L; T2, T3, T4 M; T5, T6, T7 S; T8 M; T9 S).
2. Modify `engine/engine/models.py` (T1): `AnswerInput`, `Answered`, `WaitFacts` and `resume`.
3. Modify `engine/engine/activities/flows.py` (T1): `flow_answer`, `flow_adopt`, and `flow_wait` returning `WaitFacts`.
4. Modify `engine/engine/workflows/flow.py` (T1): the Update, validator, `_wait_for_person`, and the two `waiting` returns.
5. Modify `engine/engine/ops.py` (T1): `answer_flow` through Update-with-Start.
6. Modify `plugins/factory/sfactory/flow.py` (T1): `answer_refusal` called by `flow_answer`.
7. Create `engine/tests/test_flow_wait.py` and `engine/tests/histories/flow-wait-answer.json`, and modify `engine/tests/test_flow_engine.py` (T1).
8. Modify `runtime/factory_runtime/temporal/replay_check.py` (T1) to report waiting runs and their build.
9. Modify `engine/engine/attributes.py`, `engine/engine/workflows/flow.py`, `plugins/factory/sfactory/runlog.py`, `plugins/factory/sfactory/board.py`, `engine/engine/api.py` and `engine/engine/ops.py` (T2): `FactoryWait`, the current details, `runlog.waiting`.
10. Modify `engine/engine/activities/flows.py`, `plugins/factory/sfactory/config.py`, `docs/factory-toml.md` and `engine/tests/test_every_face.py` (T3): the reminder, its gap and settings.
11. Modify `engine/engine/ops.py`, `engine/engine/workflows/flow.py` and `docs/designs/safe-deploys.md` (T4): `move_upkeep` for flows and the safe points.
12. Modify `runtime/factory_runtime/process/once.py` and `runtime/tests/test_once.py` (T5): the rerun counter.
13. Create `engine/engine/metrics.py` and `engine/tests/test_metrics.py`; modify `engine/engine/worker.py`, `engine/engine/health.py`, `engine/engine/settings.py`, `engine/engine/api.py` (T6).
14. Modify `engine/engine/schedules.py` and `engine/engine/api.py` (T7): the schedule's policy shown.
15. Modify `docs/designs/engine.md` (T1, T4, T6): sections 3, 6 and 7.
16. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [ ] `engine/engine/workflows/flow.py`: a run that waits for a person or an agent's question is a Running workflow in Temporal until it ends, with `FactoryWait` set only while it waits (test 1).
- [ ] `engine/engine/ops.py` `answer_flow` makes one Update-with-Start call and starts no workflow of its own; a refused answer starts nothing and returns the rule's words (tests 3, 4).
- [ ] Two different answers to one wait: the first is recorded, the second is refused with "already answered by"; the same answer twice is one result (test 2).
- [ ] A run on a build that is no longer Current continues as new onto the current one at a wait and at a step boundary, never mid-step (test 6).
- [ ] A wait with history reminds at the step's longest past answer time and again at the same gap; with none it sets no timer and says so; `[waits]` is shown and changed on the Desk, the API and the CLI (tests 5, 10).
- [ ] Each rerun of an activity is counted by cause class on the workflow's metric meter (test 8).
- [ ] The worker serves metrics on `metrics_port`; the five starter alerts show as health parts on every face and hold a rollout of the engine open while one is down (tests 9, 10).
- [ ] A schedule's overlap policy, catch-up window and time zone are shown on every face with why they do not change from one (T7).
- [ ] `engine/tests/histories/flow-wait-answer.json` replays on the new definition and `replay_check` names each waiting run and its build (test 7).
- [ ] The follow-up tasks T1 to T9 exist, linked blocked-by as the table says, and 757 and 780 name which of them they use.

## Open Questions

- [ ] Reminder delivery: the event `run.late` is emitted (for a run on a task, as `run.waiting` is), and a department flow decides who is told. Recommended: ship a default listener flow in the factory's own project in T3 so a person is told from the first day, because 26 Dec showed that an event with no listener tells nobody.
- [ ] Upgrade on continue-as-new is public preview. Recommended: adopt it (the engine already uses `AUTO_UPGRADE` on continue-as-new in two places) and pin the SDK and server versions the engine runs; revisit when it is generally available.
- [ ] Activity pause for a person's hold of a running step. Recommended: do not build until a person asks to hold a running step; D6 names the mechanism.
- [ ] Whether `FactoryWait` should also hold the wait's kind for a step the engine's own flow waits on (a run place, an event). Recommended: yes, as written (kinds `place`, `event`, `spend`, `build`), because a person looking at Temporal's UI should see why any run is not moving.
- [ ] The Task Failures view's dynamic-config key was not read from the docs page for this design. Recommended: T6 reads it from [the Web UI page](https://docs.temporal.io/web-ui) and the server's compose file before it changes the server's config.
- [ ] Task split: this task is a decision and builds nothing; creating T1 to T9 needs a person's yes (an unattended run never runs `factory task new`). Recommended: create them in the order of the table when this design is approved.
