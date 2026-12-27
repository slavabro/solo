# #781: Flows built on Temporal's own primitives: waits, answers, timers, retries, versioning and monitoring taken from Temporal wherever they fit

**Design:** drafting

## Description

Flows are the heart of Solo and they run on Temporal, but the engine rebuilds several things Temporal already has, and
the gaps showed on 26 Dec: task 754 ("Images on a new task") asked its question at 15:45 and nobody was told; Temporal
said the run's workflow was "Completed" while the run waited; each answer started a new workflow after a check made
outside Temporal, and the run looped. This design decides, part by part (ten questions, D1 to D10), what the flow
engine takes from Temporal and what it keeps, each with its options, the Temporal page it rests on (re-read on 27 Dec
and cited by address), the choice and why, and the migration from today. The rule it follows: take Temporal's primitive
as it is, add no mechanism of ours where Temporal has one, and where the engine keeps something, say which rule of ours
requires it. The result is a simplification: one workflow per run, one Update for every decision, one reconcile that
keeps Temporal and the run log in step, no new trigger, no second store. Every kind of run the system has is covered,
the session executor's included (section "Every kind of run this serves"), with budgets and reliability cases that
tests hold (sections "Budgets" and "Reliability"). After the person's review it is also the build of the parts that are
critical to the 26 Dec failures (P1 to P4: an open wait, the answer as an Update, a wait seen in Temporal's tools and
told to a person, new code reaching an open run); what is not critical is decided here and left for later tasks (L1 to
L6, with why).

## Files to Create/Modify

What this task builds, file by file. `[P1]` to `[P4]` name the part (section "Built here, and left for later"); one
task builds all four, in that order. What does not change is listed in "What does not change".

| # | File | Action | Description |
|---|---|---|--- |
| 1 | `engine/engine/models.py` | Modify | [P1] `AnswerInput` (with `run_id`; `who` required), `Answered`, `WaitFacts` (with `trouble`), `Carried` (one object each); `FlowInput` gains `carried`; `Trigger` gains `moved` (the same run in a new execution); `resume` keeps its meaning and is the one take-over |
| 2 | `engine/engine/workflows/flow.py` | Modify | [P1] the wait stays inside the run's workflow: the `answer` Update with its validator, the wait loop, both continue-as-new safe points with `moving` and the carried locals, `ending` set before every drain of handlers, `placed` reset after a person's wait, a coalesced flow's hand-off to the run's own workflow before the wait; [P2] `FactoryWait` and the current details at every wait (`_wait_for_person` and `_until`), the wait in the existing `status` Query; [P3] the reminder timer and its failure path |
| 3 | `engine/engine/activities/flows.py` | Modify | [P1] `flow_answer` (the one place an answer is checked and written; it returns the recorded answer when the wait already has one), `flow_resume` takes over any run and re-pins only a run that had ended, `flow_wait` returns `WaitFacts` and only reads a wait that is already open; [P3] `flow_remind` (emits `run.late` for every run, writes the reminder to the run log, returns the next gap) |
| 4 | `engine/engine/ops.py` | Modify | [P1] `answer_flow` is one Update on the run's open workflow and returns the `Answered` the workflow gave; `waits_without_workflow` (the one reader, behind both `keep_waits` in `reconcile` and the reconcile preview) and `keep_waits` start a `resume` workflow for each run the run log shows waiting with none open; [P2] `ensure_namespace` registers the new attribute, and `reconcile` reports a `FactoryWait` with no wait in the run log; [P4] `move_upkeep` also tells open flow runs on an older build, at every reconcile |
| 5 | `engine/engine/attributes.py` | Modify | [P2] `WAIT` (Keyword `FactoryWait`: what the run waits for, set only while it waits), in `KEYS` |
| 6 | `plugins/factory/sfactory/runlog.py` | Modify | [P3] `waits` (the one reader of the `waited` rows) also counts a person's wait at a human step, by step; `late` (is this wait longer than the gap its past waits give) and `wait_report` (how long runs wait, how many reminders, whether an answer followed one), read by every face for both executors |
| 7 | `plugins/factory/sfactory/board.py` | Modify | [P2] `mark()` reads `flow.wait_of`, not its own test of a human step (task 780 builds this row; P2 only checks it) |
| 8 | `plugins/factory/sfactory/flow.py` | Modify | [P1] `answer_refusal` stays the one rule of what an answer may be and is asked by `flow_answer` and by the session's `flow.answer`; [P2] `wait_of(run)`, the one function that says whether a run waits and on what, and `WAIT_KINDS`, built from the person kinds, `runlog.HOLDS` and `build` (780 builds `wait_of`; P2 uses it) |
| 9 | `engine/engine/api.py` | Modify | [P1] the `reconcile` action carries a preview of what it would start; [P2] the waiting read; [P3] the reminder settings named on the read that shows them and the action that changes them, and the `waits` read of `runlog.wait_report` |
| 10 | `plugins/factory/sfactory/config.py` | Modify | [P3] `[waits] remind` and `[waits] remind_after_seconds` in `WRITABLE_FACTS` (empty: derived) |
| 11 | `plugins/factory/sdlc/catalog.toml` | Modify | [P3] declares `run.late` and its data (run, subject, step, attempt, reminded, waited) |
| 12 | `plugins/factory/sdlc/flows/tell-waiting.json` | Create | [P3] "Tell a person a run waits": the flow the factory ships to every project, on `run.waiting` and `run.late`, one script step that tells the person |
| 13 | `plugins/factory/sdlc/blocks/notify.toml` | Create | [P3] a script block that runs `factory notify TITLE MESSAGE` (`hostos.notify`, a desktop notification on the engine's machine) with the event's run and question |
| 14 | `docs/factory-toml.md` | Modify | [P3] the `[waits]` section |
| 15 | `docs/factory-sdlc.md` | Modify | [P3] "Where a run executes": a wait is still one record in both executors, and "a wait has no deadline" becomes "an engine run reminds, a session run only shows how late it is" |
| 16 | `docs/designs/engine.md` | Modify | [P1] section 3 (one workflow per run, open across waits), section 6 (pinned, upgraded by continue-as-new) |
| 17 | `docs/designs/safe-deploys.md` | Modify | [P4] section 3: patch markers are the fallback for an open run on an old build only; the lifecycle gains "a run moves by continue-as-new" |
| 18 | `engine/tests/test_flow_wait.py` | Create | [P1] [P2] [P3] the wait, answer, hand-off, reminder and `FactoryWait` behaviours on a time-skipping server with the real flow activities |
| 19 | `engine/tests/test_flow_limits.py` | Create | [P1] [P3] the budgets and reliability cases: history size, timers, open workflows, Update latency, sleep, duplicate answers, a lagging build, no silent fallback |
| 20 | `engine/tests/histories/flow-wait-answer.json` | Create | [P1] a recorded history of a run that waits, is answered and continues as new, replayed on every build |
| 21 | `engine/tests/histories/flow-input-moved.json` | Create | [P1] the `FlowInput` a continue-as-new hands over, as this build writes it: every later build must still read it |
| 22 | `engine/tests/test_flow_engine.py` | Modify | [P1] the existing "waits for a person and goes on after the answer" scenario runs the new path, the answer-restarts-a-workflow cases go; [P1] [P4] a two-build fixture and the move by continue-as-new |
| 23 | `engine/tests/test_upkeep.py` | Modify | [P1] [P2] `reconcile` starts a workflow for a waiting run with none, previews it first, and reports a `FactoryWait` with no wait |
| 24 | `engine/tests/test_every_face.py` | Modify | [P3] the reminder settings and the `waits` read are held to every face |
| 25 | `tests/test_runlog.py` | Modify | [P3] `waits` by step, `late` and `wait_report`, from rows with fixed times |
| 26 | `tests/test_flow.py` | Modify | [P2] [P3] `wait_of` for each kind, the `tell-waiting` flow on `run.late` and `run.waiting`, and a hook-time read that needs no Temporal |

## Scope

```toml
blocked_by = ["780"]
```

780 builds `flow.wait_of`, the one place that says whether a run waits and on what; this task's workflow and every face
read it (section "Where the system reads").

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


### Every kind of run this serves

The design is held to this list: each kind names what it needs from the wait, the answer and the move, and which part
serves it. A kind missing here is a gap in the design.

| # | Kind of run | Where it executes | What it needs | Served by |
|---|---|---|---|---|
| U1 | A run of script and agent steps that never waits for a person | the engine, `FlowWorkflow` | steps, retries, liveness, end | unchanged: D5, D6 |
| U2 | A run that waits for a person at a human step, for days | the engine | an open wait, an answer that is atomic, reminders, a place in Temporal's tools, new code | D1 to D4 (P1 to P4) |
| U3 | A run whose agent step asks a question (the session is blocked, `sessions/<run>/<step>.asks.json`) | the engine | the same wait and answer; the question stays a message to a process that is still running (D3) | D1 to D4 |
| U4 | A run that waits for the spend switch, a run place, an event or the build | the engine | already workflow waits: they gain `FactoryWait` and current details | D3 |
| U5 | A coalesced flow (one workflow per flow, `/one`) whose run reaches a person | the engine | the flow's next pass is not held by one run's wait | D1 (hand-off before the wait) |
| U6 | A run a schedule or an event starts | the engine | Temporal's schedule and the engine's event start | D7, unchanged |
| U7 | A resumed run (failed between steps, a person says go on) | the engine, trigger `resume` | one take-over of the run log's driver | D1 (`resume` is the one take-over) |
| U8 | A run that waits when this ships (no open workflow) | the engine | a workflow for it, found before any person is told it waits | D10 (`keep_waits`, previewed) |
| U9 | A feed (an entity workflow with continue-as-new and `move`) | the engine | unchanged | none |
| U10 | A run executed in a session (`factory sdlc run`, driven by `/factory:run`; executor `session`, no Temporal workflow) | the developer's session | the one run log, `wait_of`, the answer rule; no server may be required | D3 (the run log is the one record), D4 (late is read, not sent) |
| U11 | A run that is stopped, failed or ended while waiting | the engine | an ended workflow with no stale wait | D3 (`reconcile` reads Running only) |
| U12 | A run redirected by a person or by a step's recommendation (757) and a run that follows a changed flow or setting (695) | the engine | one "move to step Y" on the open workflow | D9 |

A session run (U10) has no workflow, so none of Temporal's primitives applies to it, by design: a session works with the
engine off. What both executors share is below Temporal: the run log is the one record of a wait ("A wait is one record",
`docs/factory-sdlc.md`), `flow.wait_of` the one reader, `flow.answer_refusal` the one rule, and `flow.answer` the one
writer of an answer. The engine adds to that, through Temporal, only what needs a process that stays alive: the wait
holds a place in Temporal's tools, the answer is atomic, a reminder is told. A session run shows how late it is on every
face (a read) and is told to nobody (D4): telling would need a timer beside Temporal's, a second mechanism.

### What Temporal gives, and what the engine keeps (the one ledger)

The test for every row: is there a Temporal primitive that does it? Then use it as the page says. Only where none fits,
or a rule of ours requires more, the engine keeps a part of its own, and the row says which rule. Pages were re-read on
27 Dec; each decision below cites its page by address.

| Need | Temporal primitive, used as it is | What the engine keeps, and why | New mechanism? |
|---|---|---|---|
| Wait for a person or an agent's question | `wait_condition` with a timeout inside the workflow ([approval pattern](https://docs.temporal.io/design-patterns/approval)) | nothing: the workflow already waits this way for the spend switch, a place and an event | no (removes an exception) |
| Take the answer | Update with a validator ([message passing](https://docs.temporal.io/develop/python/workflows/message-passing)) | the activity `flow_answer` writes the run log (rule 9) and asks `answer_refusal`, the project's one rule of what an answer may be | no (the Update replaces the start-then-confirm path) |
| First answer wins, a click sent twice | an update id ([message passing](https://docs.temporal.io/develop/python/workflows/message-passing): "useful for deduplication when using Continue-As-New") | `flow_answer` returns the answer already recorded for the wait: idempotent on the wait, whatever Temporal deduplicates | no |
| A workflow for every waiting run | start with a workflow id; Update-with-Start exists | `reconcile` starts it (`keep_waits`), the one writer of such starts; Update-with-Start is not used, because an answer must never start a run | no (reconcile exists; one more thing it keeps true) |
| New code reaches an open run | pinned, upgrade on continue-as-new, a Signal to wake a sleeper ([page](https://docs.temporal.io/production-deployment/worker-deployments/worker-versioning/upgrade-on-continue-as-new)) | the signal `build_current`, sent by `move_upkeep` at every reconcile (level-triggered: a lost one is sent again) | no: both exist for feeds and waiters |
| What a continue-as-new carries | the workflow's input ([continue-as-new](https://docs.temporal.io/workflow-execution/continue-as-new): "passed in as arguments") | `Carried`: three facts the run log does not hold | no (Temporal's own way) |
| History bounded | `is_continue_as_new_suggested`, limits ([limits](https://docs.temporal.io/workflow-execution/limits)) | nothing | no |
| Remind | a timer in the wait, an activity, wait again ([approval](https://docs.temporal.io/design-patterns/approval) escalation; [timers](https://docs.temporal.io/workflow-execution/timers-delays)) | the gap, derived from the run log's past waits (rule 10) | no |
| Tell a person | an activity that notifies (the approval page) | a flow on `run.late` (rule 9), which the factory ships; not engine code | a flow, not a mechanism |
| Find a waiting run in Temporal's tools | a search attribute, current details ([search attributes](https://docs.temporal.io/search-attribute), [web UI](https://docs.temporal.io/web-ui)) | one attribute, `FactoryWait`, copied from the facts faces read | no |
| What faces read | Temporal says state is not for search attributes and to expose it with a Query or an external store ([search attributes](https://docs.temporal.io/search-attribute)); and "avoid UIs that poll Queries" ([APS](https://docs.temporal.io/best-practices/managing-aps-limits)) | the run log, which every executor writes and the stdlib side reads (rule 9) | no (it exists) |
| Retries | retry policy, non-retryable errors ([error handling](https://docs.temporal.io/best-practices/error-handling)) | once per cause (D5): Temporal "doesn't cover" counting by cause | no (it exists) |
| Liveness, cancellation | heartbeats ([detecting failures](https://docs.temporal.io/encyclopedia/detecting-activity-failures)) | the interceptor and the awake hold | no (they exist) |
| Schedules | schedules ([page](https://docs.temporal.io/schedule)) | none | no |
| Metrics and alerts | SDK metrics and starter alerts ([observability](https://docs.temporal.io/develop/python/platform/observability), [alerting](https://docs.temporal.io/best-practices/worker-alerting)) | judged into the engine's health parts (L2) | decided, built later |
| Code changes of open runs | worker versioning, replay ([testing](https://docs.temporal.io/develop/python/testing-suite)) | `replay_check` (runtime), unchanged | no |
| A decision of a run in a session | none: no workflow | the run log and `flow.answer` | no (they exist) |

Mechanisms of ours this design adds: none that Temporal could supply. The ones it removes: the trigger `answer` and its
fields, the `recorded` Update for an answer, a workflow per answer, the check-then-start in `ops.answer_flow`. The ones
it keeps, each with its rule: the run log's wait row (9), once-per-cause (the project's rule on a paid retry), the
derived reminder gap (10), the `tell-waiting` flow (9). The one it marks for a later removal: the waiter folder of
`engine/engine/behind.py` (L6).

### Where the system reads: central places that serve every face

One owner per fact, and one reader per owner. The workflow is where the wait lives (it is in `wait_condition`); the
run log row is the projection that flow keeps current, written only by the activities `flow_wait` (opens it) and
`flow_answer` (closes it); the `sfactory` side is standard library and reads files, so it cannot ask Temporal (a hook, a session and the CLI must work with the engine off), and
rule 9 says faces read projections anyway. What this task adds is that nobody else decides:

| Question | The one place | Who reads it |
|---|---|---|
| Does this run wait, on what, since when, with what question | `flow.wait_of(project, run)` (task 780) | `task show`, `board.mark`, the inbox, the Desk and the API through `engine/api.py`; the workflow's `FactoryWait`, current details and `status` Query are made from the same `WaitFacts` the activity `flow_wait` computes with it |
| Is the run's workflow executing | the engine's existing read of the workflow's status | the API's run read; a waiting run is Running now, so "running" and "waiting" are two facts that do not contradict |
| Do the two agree, and does every waiting run have a workflow | `reconcile`, the one code that queries Temporal's visibility (`ExecutionStatus = 'Running'`) and the one that opens a workflow for a waiting run (`keep_waits`) | the report it already prints, and the preview of its action |
| Take an answer | `ops.answer_flow`, behind the `answer` action in `engine/api.py` | every face; none starts a workflow or writes an answer itself |
| How long to wait before a reminder | `runlog.waits`, the one reader of past waits | `flow_wait` and `flow_remind`; the settings view reads the same result |

A conformance test (test 14) holds this: with `wait_of` replaced by a stand-in that returns a marker, each of the
board, `task show`, the inbox and the API shows the marker; none works it out by its own test of a human step.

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
as Temporal's page says to. Both safe points and the `moving` flag ship in P1, the same build that first keeps a run
open: a pinned execution never runs a later build's code, so the code that moves a run must already be in the build
the run waits on (P4 only adds the sender for flow runs). Before it continues, the workflow sets `ending`, waits for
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

A continue-as-new carries the trigger `moved`, its own value, and runs neither `flow_resume` nor anything that
takes the run over: the workflow id is the run's driver already (continue-as-new keeps it, and `run.workflow` does not
change), and the run's flow pin is not touched. The one take-over is the trigger `resume`, which exists today: a start
that makes this workflow the run's driver under the run log's lock (`taking_over`). It serves a run the engine failed
between steps, `reconcile`'s start of a workflow for a run that waits with none (D3, D10) and a coalesced flow's
hand-off below. `flow_resume` re-pins the run to the flow as merged now only when it had to reopen an ended run (a
pin went with its end); a run that is open keeps the pin it has, and `pin_run` runs before `reopen` inside the lock, so
an activity that fails between the two is tried again whole. No second trigger exists for a waiting run. A run therefore
follows new engine code at step boundaries and waits, and a step that works is never moved mid-way. The engine's
`patched` markers stay as the fallback Temporal names ([patching](https://docs.temporal.io/patching)) for executions that
began before this change, and `runtime/factory_runtime/temporal/patches.py` says when each may go (D10). History stays
bounded: a wait adds a timer and a reminder activity per reminder, reminders grow apart (D4), and the workflow continues
as new when `is_continue_as_new_suggested()` both at the step loop's top and after each reminder, as `FeedWorkflow` does;
Temporal's warning is 10,240 events or 10 MB ([limits](https://docs.temporal.io/workflow-execution/limits)).

A coalesced flow (one workflow id per flow, `flow/<repo>/<process>/one`, `activities/flows.py` `ONE`) keeps that id free
for its next pass: when `flow_next` says its run needs a person (before `flow_wait`), the workflow starts the run's own
workflow (`<prefix>/<run>`) as a [child workflow](https://docs.temporal.io/develop/python/child-workflows) with
`ParentClosePolicy.ABANDON` (the [child workflows page](https://docs.temporal.io/develop/python/child-workflows) says the
default terminates the child, so the policy is named), trigger `resume` and the `carried` facts, and ends its pass as today (it continues as new
when `again` came). The child takes the run over, finds the open step still unrecorded, and opens the wait itself
(`flow_wait`), so a wait is always recorded by the workflow that holds it and an answer can never reach a run whose
workflow does not exist yet. Later ticks and events go to the `/one` id as before.

What the engine keeps of its own and why: the run log row stays (rule 9: faces read projections flows keep current), and
`taking_over`/`Moved` in `plugins/factory/sfactory/flow.py` stay as the compare-and-set of "which workflow drives this run"
(D2, D3: a `resume` start takes the run over under the run log's lock). The awake hold (`engine/engine/awake.py`) is unchanged:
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
| B. A Signal to the open workflow | [Signals](https://docs.temporal.io/encyclopedia/workflow-message-passing): "does not wait for the Signal to be delivered", may duplicate | the caller learns nothing; the [approval page](https://docs.temporal.io/design-patterns/approval) says: for "immediate confirmation, consider using an Update with a validator instead of a Signal" |
| C. An Update with a validator, sent to the run's open workflow | [message passing](https://docs.temporal.io/develop/python/workflows/message-passing): validators run before the Update is written to History and cannot be async; sample [`message_passing/update_with_start/lazy_initialization`](https://github.com/temporalio/samples-python/blob/main/message_passing/update_with_start/lazy_initialization/workflows.py) (read on 27 Dec: the validator rejects on state, the async handler calls an activity) | chosen |
| D. C as Update-with-Start | the same page: `execute_update_with_start_workflow` needs a conflict policy | not chosen: an answer that starts a workflow can start a run that ended; one writer of workflows for waiting runs, `reconcile`, is simpler and keeps the take-over guarded (D3) |

**Choice: C.** `FlowWorkflow` gets `@workflow.update(name="answer")`. `AnswerInput` names the run, and the workflow's
`@workflow.init` sets `run_id` from its input, so the validator can see it. The validator is synchronous and looks only at
the workflow's own state (`_refusal`): it refuses at once a run that is ending or moving, an answer for another run, an
answer when the run is not at a wait or waits for another step or attempt, and a wait already answered. A refusal there
never reaches history and the face is told at once.

The handler holds an `asyncio.Lock` (the page's advice for concurrent handlers), asks `_refusal` again, then runs the
activity `flow_answer`, which asks `answer_refusal` and writes the answer and the run log under the run's lock, as
`flow.answer` does today (the session executor calls the same function: one rule, one writer). A rule refusal from
`flow_answer` is a non-retryable `ApplicationError` of type `Refused`; it reaches the handler wrapped in an
`ActivityError`, so the handler raises a fresh `ApplicationError` of type `Refused` with the same message, and the face
receives exactly those words. The Update returns `Answered` (who, outcome, what the run does next, when, the update id
it was recorded under) only after the run log is written, so a face reads its own write and `recorded`/`confirmed` are
no longer needed for an answer.

`flow_answer` is idempotent on the wait: when the run log already holds an answer for this step and attempt, it writes
nothing and returns that `Answered`. The handler closes the wait with it either way; if its update id is not this
Update's, the Update is refused "already answered by X: outcome". So an answer whose result was lost (the worker died
after the write) never leaves the run stuck at an answered wait: the next click closes the wait. The guarantee is the
activity's, not Temporal's: the page says an update id "can be useful for deduplication when using Continue-As-New" and
does not say that it deduplicates across executions, so test 3 proves a repeat after a move and nothing rests on the
guess. `flow_answer` keeps `STEP_RETRY` (one attempt): a failure that is not a refusal fails the Update and shows as a
failure, and the idempotent check is what makes the next click safe.

The service keeps its preview (rule 9: "the service checks and previews, then starts the flow"): `ops.answer_flow` still
reads the inbox item and refuses early with the same words, but the authority is the activity inside the workflow.

Idempotency of the click: the update id is `answer/<run>/<step>/<attempt>/<digest of outcome and note>`. The same click
sent twice is one Update; a different answer to the same wait is refused as "already answered by X: <outcome>": the first
decision wins, as task 757 asks.

What `ops.answer_flow` sends the Update to: the run's own workflow id, `run.workflow`, or `<prefix>/<run>` when
`run.workflow` is a coalesced flow's `/one` id (D1 moves a waiting run out of it). It never starts a workflow. Its three
visible answers instead of a start or a default: no open workflow for that run (the face says "the run waits but its
workflow is not open: `factory engine reconcile` opens it", the line `keep_waits` reports, and nothing is guessed);
`Moving` (the run is going on in a new execution: sent once more, because the new execution has the same id and a run
moves once per deploy; a second `Moving` is shown as "the run is moving to new code: answer again"); and
`AcceptedUpdateCompletedWorkflow`, the type the page says a caller gets when the workflow ends while an accepted Update
is running: the face then reads the run log and says what it shows ("answered by X: outcome" or "the run ended").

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

`reconcile` keeps the two honest (rule 4), in both directions, and is the one writer of a workflow for a waiting run.
A run the run log shows waiting for a person with no Running workflow gets one (P1, `ops.keep_waits`): `reconcile`
starts it with trigger `resume` and `USE_EXISTING`, so a second pass starts nothing; `flow_resume` takes the run over
under the run log's lock and keeps its pin, then the workflow opens the wait if the open step is not yet recorded, and
waits open and reminds. The same function, `ops.waits_without_workflow`, answers the reconcile action's preview, so the
list a person sees before is the list that runs. Which runs: those `wait_of` says wait for a person or an agent's
question, whose `run.workflow` is not a Running workflow (one visibility read, `ExecutionStatus = 'Running'`). A session
run (executor `session`) is never listed: it has no workflow and needs none (U10). The report says how many were
started, never a health part that holds a rollout. A Running workflow with `FactoryWait` set whose run the run log does
not show waiting is a line of the report naming the run (P2). The query filters on `ExecutionStatus = 'Running'`:
`stop_run` terminates a workflow, no cleanup runs, and a terminated wait keeps its attribute on the closed execution,
which is history, not a wait. A read of Temporal that fails (visibility unreachable) makes `reconcile` say so and start
nothing; it never assumes "none open" (the table "A run that cannot read what it needs stops visibly", below).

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
Each next reminder comes after the same gap again: Temporal's escalation example waits with a timeout and loops, and a person
who has not answered in the time every past answer took is late each time that time passes again. No second form is
chosen (no doubling, no growth): the gap is derived, and the history stays bounded because the workflow continues as new
when Temporal suggests it. With no
answered wait anywhere in the project, `flow_wait` returns no gap, the workflow waits with no timer, and every face says
"no history to judge lateness by yet"; `run.waiting` still tells the `tell-waiting` flow when a wait on a task opens, and the
project's first answer creates the history. A person overrides the first gap with `[waits] remind_after_seconds` (empty
means derived; the next ones use the same gap) or turns reminders off with `[waits] remind = false`, a person's explicit
choice shown on every face as "reminders off". Both are `WRITABLE_FACTS` of the `settings` kind, so they change through
`settings.change` and show on every face (rule 12). The gap reaches the workflow as an activity's result (`flow_wait` at the
wait, `flow_remind` after each reminder), never a live read of settings (practice `workflows.config-at-start`).

**Effectiveness, measured where it is a number (rule 12).** What the person asked to know is how long runs wait for a
person and whether reminders help. Both come from the run log, the one record of waits in either executor, and no
counter is added to Temporal: `runlog.wait_report(project, since)` returns, by flow and step, the number of waits, the
median and the longest wait (each from the rows' own times), the reminders sent, and for each reminded wait whether
the answer came within one gap after the reminder ("helped") or not ("did not help"). The read is named `waits` in
`engine/api.py`, so the Desk, the API and the CLI show the same table; its window is `retention_days`. Whether
reminders help is the one question that needs history from before the reminders began: the report says "no reminders yet"
until a reminded wait has ended, never a rate from none. `runlog.late(run)` is the one reader of "this wait is longer
than the gap its past waits give"; every face shows it for both executors, so a session run's wait is shown late
(inbox, Desk, `task show`) without any timer, and the engine's `flow_wait` and `flow_remind` call the same function for
the gap (one derivation, two readers).

**Events and logging.** The events are the catalog's: `run.waiting` (a run on a task begins to wait, unchanged) and
`run.late` (new), each with an id that makes a retry tell once. Each decision a person makes is already in the action
log (`log_action`, `flow-answer`); each reminder and each move by continue-as-new is a line of the run's own message in
the run log (so `task show` and the Desk's run page read it); the workflow logs through `workflow.logger`, which the
Python SDK documents for workflow code ([observability](https://docs.temporal.io/develop/python/platform/observability)).
Temporal's own history is the audit of delivery, and the run log is the audit that outlives its retention.

### D5. Retries

| Option | Reference | Verdict |
|---|---|---|
| A. Keep: attempts 1, once per cause in the workflow | [error handling](https://docs.temporal.io/best-practices/error-handling): classify errors, mark permanent non-retryable; "set maximum attempts or schedule-to-close", the default policy has none | chosen for step activities |
| B. A retry policy on every activity | [detecting activity failures](https://docs.temporal.io/encyclopedia/detecting-activity-failures): "The default Retry Policy has no attempt limit"; `next_retry_delay` ([timeouts](https://docs.temporal.io/develop/python/activities/timeouts)) | wrong for steps: a retry is a paid agent session resumed with feedback; Temporal's policy counts attempts and has no notion of "the same cause twice", which is the engine's rule (`once_per_cause`) and a person's cost rule |
| C. Policy for housekeeping reads | the same pages | no case needs it: reads (`flow_next`, `flow_check`) already fail the run visibly, and a number of attempts would be a chosen value with no signal (rule 10) |

**Choice: A, with Temporal's classes; the measure is left for later (L1).** What is taken: the classification (a
permanent failure is a non-retryable `ApplicationError`, kept unwrapped, which `once.final` already honours). Why the
engine's own rule stays: Temporal has nothing that retries once per distinct cause, and the rule is the project's
(engineering rules §6/§7). `next_retry_delay` is not used: the pause before a rerun after a world failure
(`world_pause`, `flow.py` `nxt.after_world`) is a workflow sleep already, derived from `Retry-After` where one exists
(`activities/flows.py:129`). Showing the reruns as a measure on every face (the run log already keeps each rerun's cause
and which retry it was; a count by step and cause class read from there, with no counter on Temporal's meter) is not
critical to any failure of 26 Dec: nothing is lost without it, so it is L1.

### D6. Activities for agent sessions

| Part | Temporal | Choice |
|---|---|---|
| Heartbeat | [heartbeats](https://docs.temporal.io/design-patterns/long-running-activity): "Activities that don't Heartbeat can't receive a Cancellation"; no timeout under one second; do not beat in tight loops | kept: one interceptor beats at 0.8 of the timeout (`liveness.py`), the SDK's own throttle |
| Start-to-close | "We strongly recommend setting a Start-To-Close Timeout" | not set, with the reason: the page's reason for it is a worker that dies silently, which the heartbeat timeout detects; a step's duration has no signal and any number would be a guess (rule 10). `UNTIL_IT_ENDS` names that, and an activity needs one of the two, so the heartbeat bound is the engine's liveness bound |
| Cancellation | delivered on a heartbeat ("Activities that don't Heartbeat can't receive a Cancellation", [detecting failures](https://docs.temporal.io/encyclopedia/detecting-activity-failures)) | kept (`WAIT_CANCELLATION_COMPLETED`). It is also how a step in progress is cancelled for 695 and 757 (D9): the workflow cancels the activity's task and the heartbeat delivers it; no second way to stop a step |
| Activity pause and unpause | [activity pause](https://docs.temporal.io/activity-operations/pause): stops scheduling retries; a running attempt learns on its next heartbeat; paused time counts toward schedule-to-close | not adopted now. The engine has no person's hold of a running step to replace: its holds (the spend switch, a place) are workflow waits. With attempts fixed at one, pause would only cancel the running step and the rerun rule would read it as a world failure. It becomes right when a person's hold of a running step is asked for: pause plus `cancellation_details().paused` would be its mechanism; recorded here so the next design does not invent one |
| Async completion | [activity execution](https://docs.temporal.io/activity-execution): a week-long start-to-close means a failed notification is not retried for a week | not used: a person's answer is an Update (D2), the notification a short activity (D4), which is the page's own advice |

### D7. Schedules

[Schedules](https://docs.temporal.io/schedule): overlap defaults to Skip, the catch-up window to a year, calendar specs are
UTC unless a zone is named, and a paused schedule does not affect runs it started. The engine already uses all four
(`engine/engine/schedules.py`: SKIP, the engine's `time_zone`, the server's catch-up window, pause with a note). Choice:
no change of behaviour, and showing the policy on every face (rule 12) is L3: no failure rests on it.


### D8. Monitoring

| Option | Reference | Verdict |
|---|---|---|
| A. Nothing but the engine's three vitals (today) | | a worker with no poller shows only as "worker" down |
| B. Prometheus and Grafana beside the engine | [self-hosted monitoring](https://docs.temporal.io/self-hosted-guide/monitoring); [dashboards](https://github.com/temporalio/dashboards), "not to be used in production" as they are | a service to run, a screen apart from the Desk, and a threshold in a file nobody sees |
| C. The SDK's metrics endpoint, read by the engine and judged into its own health | [observability](https://docs.temporal.io/develop/python/platform/observability): `Runtime(telemetry=TelemetryConfig(metrics=PrometheusConfig(...)))`, "configured globally", created first; [starter alerts](https://docs.temporal.io/best-practices/worker-alerting) | chosen |

**Choice: C, decided here and built later (L2):** it is a monitoring addition that no failure of 26 Dec rests on, and the engine's own three vitals keep working meanwhile. Before L2 writes `metrics.py`, it checks whether Temporal's published alert rules can be used as they are rather than re-judged in engine code. The worker creates the `Runtime` with a Prometheus endpoint before any other Temporal code (`global_tags`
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
config on a self-hosted server ([web UI](https://docs.temporal.io/web-ui)); L2 reads the config key from that page and
the server's compose file, enables it and names the view in the health's finding. The measures the Desk's flows pages show
(waits, reminders, reruns) are read from the run log (D4, D5); the endpoint is for the engine's health only.

What Temporal's page asks that the engine does not do, and why: "run at least two Worker Processes, each on a separate
host" ([worker practice](https://docs.temporal.io/best-practices/worker); the page does not mention a laptop). The
engine is one machine, so one worker per build is the case, and the `pollers` part says so when it is the only one gone:
the alert that matters on one machine is the one the engine already raises, no poller at all.

### D9. What builds on it: 757, 780 and 695

- **780, "A run waiting for a person shows as waiting"** builds `flow.wait_of(run)` in `plugins/factory/sfactory/flow.py`,
  the one function that says whether a run waits and on what (a human step, an agent's question, a hold of
  `runlog.HOLDS`, the build), read by `task show`, the board's `mark()`, the inbox and the Desk (today `flow.waiting`
  includes an agent's question and `board.mark` does not). This task is blocked by 780 and uses its function as the
  central reader (section "Where the system reads"): `flow_wait` returns its result to the workflow as `WaitFacts`, so
  Temporal's view and the faces never disagree by construction.
- **757 and 695 are one mechanism, "move to step Y".** A redirect by a person, a step's recommendation (757) and a run
  that follows a changed flow or setting (695) are one Update on the run's open workflow, `move_to` (name, input
  `MoveInput`: run, step, why), built by the later task L4 on the pieces this task ships: the same validator-and-lock
  shape as `answer` (`_refusal`, the lock, `ending`), an activity that writes the run log under `taking_over`, and the
  same refusal types. Its validator runs the move plan on the workflow's own state and refuses with the reason before
  history ([message passing](https://docs.temporal.io/develop/python/workflows/message-passing): a rejected Update is
  never written). A dispatch run answers through the `answer` Update from a script step; a recommendation is a typed
  exit word the workflow turns into the decision's outcomes, as `exits` and `hands_over` do
  (`engine/engine/handover.py`). Both tasks are blocked by this one; neither is built here.
- **695's three points, decided here so it need not guess.** (1) *The flow definition is data read only in
  activities.* No workflow code reads a flow file or setting and no workflow input, Update argument or recorded result
  holds a flow's definition or revision, so a flow change never touches what Temporal replays and a run follows it at
  its next step boundary, which reads the flow as the run log's pin says. Test 12 holds it: the recorded history
  replays on a build whose flow files differ, and `FlowInput`, `AnswerInput` and `WaitFacts` carry no flow field.
  (2) *The record faces read keeps each step's flow revision:* the run log, the one record both executors write
  (D3); the run's pin is its flow's commit today, and a per-step revision is a field of the run log's step row, 695's to
  add with its store version (the run log's rule: a change of schema is a new version of the store). Temporal's history
  is not that record: it is deleted by namespace retention and cannot be read by the stdlib side. (3) *Cancelling a
  step in progress is Temporal's activity cancellation, delivered on a heartbeat* (D6): the move's handler cancels the
  step activity's task, waits for it (`WAIT_CANCELLATION_COMPLETED`), and then moves; no second way to stop a step.
- A run in a session cannot be moved by an Update (U10); its redirect is the run log's own `flow` command, which 757
  decides.

### D10. Migration and order

- **Runs in flight.** No run needs moving by hand. A run that works when P1 ships is on a pinned old build: it ends or
  waits in the old way, because the old code does ("Pinned Workflows don't need to be patched, as they run on the same
  worker and build until they complete", [versioning](https://docs.temporal.io/production-deployment/worker-deployments/worker-versioning)).
  A run that waits has no open workflow; the first `reconcile` on P1's build starts one for it with `keep_waits` (D3).
  A person's answer in the seconds before it is told "the run waits but its workflow is not open: reconcile opens it",
  and the Desk's reconcile action is one click. So the old and the new code share no answer path: the old one is simply
  never called again, and no `if` in the new code asks which a run is. A run that waits on P1's build moves to a later
  build by continue-as-new at its next step boundary, and while it waits once P4's `move_upkeep` sends it
  `build_current`: P1's build already has the code that moves it. `keep_waits` stays after the migration as the repair
  of a lost workflow (a terminated one, a restored state): it is not temporary code, so there is nothing to remove later.
- **A preview on the real run store, before it runs.** `ops.waits_without_workflow` reads the real run log and Temporal's
  visibility and changes nothing; the `reconcile` action's preview (`engine/api.py`, `preview=`, the field rule 9 asks
  for) shows exactly its list: each run, its flow, its step, how long it has waited, and the workflow id it would get;
  and "n runs, none started yet". The P1 build's last step runs the preview against this machine's store and keeps its
  output with the run's outputs for the person who approves the deploy; the same function is what runs afterwards, so
  the preview cannot differ from the migration (test 13 asserts the list and the started set are equal).
- **Replay.** `runtime/factory_runtime/temporal/replay_check.py` runs before every deploy over every open run (it already
  streams each history through the new definition, and checks that every signal and update the history received still
  has a handler); it needs no change, since it is generic and knows nothing of runs. P1 adds `engine/tests/histories/flow-wait-answer.json`: a recorded run
  through start, wait, answer, step, continue-as-new, replayed on the new definition by Temporal's `Replayer`
  ([testing](https://docs.temporal.io/develop/python/testing-suite): `replay_workflow` from a JSON history); and
  `flow-input-moved.json`, the input one execution hands the next, read by the later build (the versioning page warns
  that an incompatible input "may fail on its first Workflow Task"). Each later change to `flow.py` keeps both passing
  or versions itself with a patch, per `docs/designs/safe-deploys.md` §3 and `runtime/factory_runtime/temporal/patches.py`
  (which answers "may this patch go" from the open runs). The existing `flow-417.json` keeps replaying on its own build.
- **Order.** One task builds P1, P2, P3, P4 in that order after 780 lands: P1 first because the code that moves a run
  must be in the build the run waits on; P2 and P3 read what P1 keeps; P4 sends the move to flow runs.

### Budgets, and how a test holds each

Rule 10 applies to a budget as to a setting: no chosen number where a fact gives one. Each budget below is a number
Temporal publishes, a comparison with what exists today in the same test, or a property that holds for any count.

| Budget | Where its number comes from | Test |
|---|---|---|
| History of a run that waits days stays bounded | Temporal's own limits: "warn you after 10,240 Events or 10 MB", hard "51,200 Events or 50 MB" ([limits](https://docs.temporal.io/workflow-execution/limits)); the workflow continues as new when `is_continue_as_new_suggested()` says so ([continue-as-new](https://docs.temporal.io/workflow-execution/continue-as-new)) | test 18: 60 days of simulated waiting with the shortest gap a project's history can give; the largest history length seen stays under the warning count, the run continued as new at least once, and the events per reminder are read from the history and asserted constant |
| A wait costs nothing while it waits | "Workers consume no additional resources while waiting for a Timer to fire" ([timers](https://docs.temporal.io/workflow-execution/timers-delays)) | test 19: with reminders off, the history length is the same after 1 and after 30 simulated days, and no workflow task ran in between |
| Open workflows: one per live run, any count | a property, not a number | test 19: 1 and 25 waiting runs give the same events per run and the same Update path; `reconcile` reports a count of Running `FlowWorkflow` that equals the run log's open engine runs (the pending-operation caps of 2,000 are per execution and one run holds at most one Update and one activity) |
| Timers per run | at most one open, by construction (one `wait_condition` with one timeout) | test 18: walking the history, timers started minus timers fired or cancelled never exceeds one |
| How fast an answer is taken (Update latency) | the path it replaces, measured in the same test on the same server | test 20: the Update from the call to `Answered` is not slower than the old start-then-`recorded` path run beside it, both printed; a regression shows as a failing comparison, not a tuned millisecond |
| Hooks stay under 1 s (rule 5) | the rule's own second; and the design adds no Temporal call to any hook: `wait_of`, `late` and `waits` read the run log only | test 22: they run with `temporalio` made unimportable, and the number of run-log queries one `wait_of` makes is the same for 10 and for 1,000 rows |
| Reminder traffic | one event per gap, so a wait of n gaps tells n times | test 9 |

### Reliability, and how a test holds each

| Case | What must happen | Temporal's behaviour it rests on | Test |
|---|---|---|---|
| The laptop sleeps | a reminder due while the machine slept fires once on waking, late and never twice, and the next gap counts from then; nothing is lost and no step is cut, because a wait holds no activity (the awake hold follows activities only) | timers are persisted; if worker or service "is down when the time period completes" the workflow resumes when available ([timers](https://docs.temporal.io/workflow-execution/timers-delays); the page says nothing of a sleeping machine, so the case is tested, not assumed) | test 17: a time skip of ten gaps in one jump gives exactly one `run.late` |
| A deploy while runs wait | each waiting run goes on as new onto the current build, same workflow id, nothing cut; an answer during the move is refused `Moving` once and then taken by the new execution; a run still on the old build is answered there, because a build is kept while any workflow is pinned to it (`ops.forget`, `pinned_query`) | upgrade on continue-as-new; pinned workflows "complete on a single Worker Deployment Version" ([versioning](https://docs.temporal.io/production-deployment/worker-deployments/worker-versioning)) | tests 7, 11, 15 |
| A build that lags (issue 726: the engine 18 hours behind, the move signal may never arrive) | a signal is an edge and may be lost, so the move is a level: `move_upkeep` runs at every reconcile and signals every Running flow run whose build is not the current one, so a missed signal is sent again at the next pass; while the engine lags, the run stays open and answerable on its own build; a sleeping workflow gets no flag by itself ("Sleeping Workflows won't proactively get it", [upgrade on continue-as-new](https://docs.temporal.io/production-deployment/worker-deployments/worker-versioning/upgrade-on-continue-as-new)), which is why the signal exists | the same page | test 11 (a dropped signal, then one more `move_upkeep`) and test 15 (a run answered on the old build while a newer one is current) |
| Duplicate answers | one result, never two writes: the same click twice, two different answers, a click after a move | Updates are tracked requests with an id; the activity is idempotent on the wait | tests 3, 6 |
| The worker is down when a person answers | the face is told so, with no wait: the answer checks the pollers of the run's build (the probe `ops.pollers` already makes) before it sends, and says "the engine's worker is not running" | none needed: derived from a fact, so no timeout is chosen | test 16 |
| A change to the workflow breaks open runs | the deploy's replay check rejects it before the build is current; recorded histories replay in CI | Temporal's `Replayer`, `replay_workflow` ([testing](https://docs.temporal.io/develop/python/testing-suite)); `replay_check` | test 12 |
| A run is stopped while it waits | `stop_run` terminates the workflow; the run log says stopped; `reconcile` does not count the closed execution as a wait | closed executions keep their attributes | test 13 |

### A run that cannot read what it needs stops visibly, with the reason

The rule: nothing in this design goes on with a default where a read failed. Each place a read can fail, and what
happens instead:

| Place | What it cannot read | What happens | Never |
|---|---|---|---|
| `flow_wait` | the merged flow (its brief) | the run still waits, because a person is needed either way; `WaitFacts.trouble` and the run's message say "no brief: <reason>", shown on every face and in the current details | wait as if there were a brief |
| `flow_wait`, `flow_remind` | the `[waits]` settings or the run log's history | the wait opens and no timer is set; `trouble` says "reminders unavailable: <reason>" on every face; the `reconcile` report names the run | a built-in gap |
| `reconcile`, `keep_waits` | Temporal's visibility | the report says "could not read Temporal: <reason>" and nothing is started | "no workflow is open" |
| `ops.answer_flow` | whether the run's workflow is open, whether the build's worker polls | the face is told which and why | send and wait for ever |
| A continue-as-new input the new build cannot read | `FlowInput` from the previous build | the first workflow task of the new execution fails, the Task Failures view flags it after five failures ([web UI](https://docs.temporal.io/web-ui)), and `flow-input-moved.json` makes CI fail first | restart the run from defaults |
| `FactoryWait` set with the run log showing no wait | the two disagree | a line in the `reconcile` report naming the run | fix one silently |
| The metrics endpoint (L2) | an answer from the worker | the part is `unknown`, never healthy | healthy by absence |

### Built here, and left for later

Each follow-up was checked against the failures of 26 Dec and against what breaks if it waits.

| Part | What | Verdict | Why |
|---|---|---|---|
| P1 | an open wait and the answer as an Update (D1, D2), `keep_waits` with its preview, the replay histories | built here | the root cause: the workflow ended at the wait, the answer was not atomic |
| P2 | a wait found in Temporal's tools (`FactoryWait`, current details) and read through `wait_of` | built here | "Completed" while the run waited, and a face saying "running" |
| P3 | reminders and the `tell-waiting` flow (D4) | built here | nobody was told at 15:45 |
| P4 | open flow runs follow a deploy by continue-as-new | built here | without it an open wait would stay on its first build for days |
| L1 | reruns measured by cause on every face (D5) | later | nothing is lost without it; the run log has each rerun |
| L2 | the engine's Temporal health: SDK metrics, starter alerts, Task Failures view (D8) | later | a monitoring addition; the three vitals work meanwhile; check Temporal's own rules first |
| L3 | a schedule's policy shown on every face (D7) | later | no behaviour changes |
| L4 | 757 built on the answer Update (D9) | later, its own task | a separate feature, blocked by this task |
| L5 | the old answer path's leftovers (the `answer` trigger and its `answer_*` input fields) leave the models | later, after this task | `patches.py` says when no run on an older build is open; removing them earlier would fail the replay check |
| L6 | the waiter folder of `engine/engine/behind.py` goes: a run waiting for the build is found by `FactoryWait = build` and told by the level-triggered `move_upkeep`, with no second record | later | it works today and is not on a 26 Dec failure; it needs its own tests of the start path |

Creating L1 to L6 as tasks needs a person's yes (see Open Questions).

### What does not change

The run log; `flow_next` and the state machine (`sfactory/flow.py` `advance`); the pin of a run to its
flow's commit (a continue-as-new never re-pins: it runs no `flow_resume`; and a `resume` of an open run keeps its pin, as an open run always did);
the run log's schema (a reminder and its time go in the run's existing `data`); run places and the spend switch (already workflow waits); `taking_over`; `runlog.waiting`'s contract;
the liveness interceptor and the awake hold; the feeds' continue-as-new and `move`; schedules' behaviour; `STEP_RETRY`,
`once_per_cause` and `runtime/factory_runtime/process/once.py`; the split of `runtime/` (generic, Temporal) from `engine/`
(the factory's flows).

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where a person's wait lives | inside the run's workflow | the engine already waits there for every other cause; Temporal's approval pattern |
| How an answer enters | Update with a validator, sent to the run's open workflow; never a start | synchronous result, rejection before history; one writer of workflows (`reconcile`) |
| Where answer rules are checked | the validator refuses on state at once; `flow_answer` checks the rule and writes, idempotent on the wait | validators cannot be async or do I/O; one owner of the rule (`answer_refusal`) |
| How new code reaches an open run | pinned, continue-as-new (trigger `moved`) at step boundaries and on the `build_current` signal at waits, both in P1's build | Temporal's versioning table; patching stays the fallback |
| Runs waiting at ship time | a workflow started by `reconcile` (`keep_waits`, `resume`), previewed on the real run store first | they wait open and remind from the first day; the same code repairs a lost workflow later |
| The take-over of a run | the existing trigger `resume` | no `adopt` trigger, no `flow_adopt`, no second compare-and-set |
| A coalesced flow's waiting run | handed to its own workflow before the wait, as an abandoned child | the flow's `/one` id stays free; no answer can reach a run without a workflow |
| Reminder interval | the longest past answer time of the step, else the flow, else the project; then the same gap again; none without history | rule 10: facts only, no chosen form |
| Who is told | the `tell-waiting` flow the factory ships, on `run.waiting` and `run.late` | rule 9: a flow, not engine code; the factory's existing notification |
| Retries | engine's once-per-cause, with Temporal's error classes; measured from the run log | Temporal cannot count distinct causes; one record of each rerun |
| Start-to-close | none, the heartbeat bound is the liveness | rule 10; heartbeat timeout detects what the page's recommendation guards |
| Activity pause | not now | no person's hold of a running step exists |
| Monitoring | decided (the SDK endpoint, health parts), built later | no failure rests on it; L2 first checks Temporal's own alert rules |
| Reading | every face reads `flow.wait_of`; the workflow's activities are the only writers; `reconcile` compares with Temporal | central places serve all faces; a conformance test holds it |
| The session executor | the run log and `flow.answer`; no Temporal | a session works with the engine off; one record, one rule, one writer for both executors |
| Late is read, telling is a flow | `runlog.late` on every face; `run.late` only from the engine's timer | no second timer beside Temporal's for runs with no workflow |
| Budgets and reliability | numbers from Temporal's limits, a comparison with today's path, or a property; each has a test | rule 10 |
| A failed read | the run waits or the report says why; no default | the section "A run that cannot read what it needs stops visibly" |
| 757 and 695 | one Update, `move_to`, built later on this task's pieces | one mechanism |

## Code Examples

```python
# engine/engine/models.py  (beside FlowInput; `BaseModel` and `Field` are imported already)
# Trigger gains "moved" (the same run going on in a new execution after continue-as-new). The one take-over of a run is
# the trigger "resume", which exists: reconcile's start for a waiting run and a coalesced flow's hand-off use it.

class Carried(BaseModel):
    """What the run's workflow knew that the run log does not hold, carried across continue-as-new (D1)."""
    agents: bool = False  # a step of this run ran an agent session: the run delivers its report when it ends
    failed: str = ""  # the failure the run ends with, once one is decided
    again: bool = False  # a coalesced flow was asked to look once more


# FlowInput gains (a field with a default: an input written by the previous build still reads, flow-input-moved.json):
#     carried: Carried = Field(default_factory=Carried)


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
    ok: bool = True  # False: another workflow took the run over before this one waited (it records nothing and ends)
    kind: str = ""  # one of sfactory.flow.WAIT_KINDS
    step: str = ""
    attempt: int = 0
    says: str = ""  # one line: what it asks
    since: str = ""
    trouble: str = ""  # why the wait has no brief or no reminder timer; "" when nothing is wrong (shown on every face)
    reminded: int = 0  # reminders already sent for this wait (the run log's count: a new execution goes on counting)
    remind_after: float = 0.0  # seconds from now to the next reminder; 0: none (no history anywhere, or reminders off)
```

```python
# engine/engine/workflows/flow.py  (FlowWorkflow: new state, the Update and its validator, the wait loop and the one way a
# run goes on as new; `asyncio`, `ActivityError`, `ApplicationError`, `CancelledError` and `ParentClosePolicy` are imported or added)
    @workflow.init
    def __init__(self, inp: FlowInput) -> None:
        ...  # as today, then:
        self.run_id = inp.run_id  # known before the first task, so the validator of an Update sees it
        self.lock = asyncio.Lock()  # one answer at a time (the page's advice for concurrent handlers)
        self.wait: WaitFacts | None = None  # set while the run waits for a person
        self.answered: Answered | None = None
        self.moving = False  # go on as new at the next safe point: a newer build is current, or the history is long
        self.leaving = False  # this execution is handing the run to a new one: a refusal says `Moving`
        self.ending = ""  # why handlers can no longer be served; set before every drain, so a handler ends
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
            if why := self._refusal(inp):  # again, under the lock: an earlier handler may have answered meanwhile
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
            inp.model_copy(update={"trigger": "moved", "run_id": self.run_id, "carried": self.carried}),
            initial_versioning_behavior=workflow.ContinueAsNewVersioningBehavior.AUTO_UPGRADE)

    async def _wait_for_person(self, step_in: FlowStepInput, facts: WaitFacts, inp: FlowInput) -> None:
        """The run waits here for its answer, in this workflow, with a durable timer for the reminder (D4). Returns once
        answered: the loop goes on and flow_next reads where the run is. Goes on as new when `moving` (D1)."""
        self.wait, self.answered = facts, None
        reminded, gap = facts.reminded, facts.remind_after
        self._show_wait(facts)  # P2: FactoryWait and the current details, copied from the run log's facts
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
# engine/engine/workflows/flow.py  (_drive: the top of the step loop, and a person's wait. The place that ends with
# state="waiting" today now waits here and `continue`s the loop instead of returning; `resume` is as it is today)
        if inp.trigger == "resume":
            await self._state("flow_resume", step_in, FlowStepResult)  # "moved" runs no take-over: the id is the run's driver

            # top of the step loop, before `flow_next` is read:
            if self.moving or workflow.info().is_target_worker_deployment_version_changed() \
                    or workflow.info().is_continue_as_new_suggested():
                await self._go_on_as_new(inp)

            # at a step that needs a person (nxt.how == "ask"), before anything is recorded:
            if inp.coalesce:  # the flow's `/one` id stays free: the run waits in its own workflow (D1)
                await workflow.start_child_workflow(
                    FlowWorkflow.run, inp.model_copy(update={"trigger": "resume", "coalesce": False, "carried": self.carried}),
                    id=f"{inp.ref.workflow_prefix}/{self.run_id}", parent_close_policy=ParentClosePolicy.ABANDON)
                return FlowResult(state="waiting", ...)  # the pass ends as today; `again` continues the flow as new
            facts = await self._state("flow_wait", ..., WaitFacts)  # opens the wait (the run log row) and reads it back
            if not facts.ok:  # another workflow took the run over: this one records nothing
                return FlowResult(state="moved", ...)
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
# engine/engine/activities/flows.py  (flow_resume: the one take-over; it re-pins only a run it had to reopen. `go` replaces
# the body of the same name; the pin is made before the reopen, inside the lock, so an activity that fails between the two
# is tried again whole)
        def go() -> None:
            try:  # it takes the run over: a workflow still cleaning up after the run's end leaves it be (gone_on)
                with factory_flow.taking_over(inp.run_id, workflow_id):
                    run = runlog.get(inp.run_id)
                    if run is not None and run.ended and runlog.resumable(run):  # an open run keeps the pin it has
                        factory_flow.pin_run(Path(inp.ref.repo), inp.run_id, f"origin/{config.default_branch(Path(inp.ref.repo))}")
                    runlog.reopen(inp.run_id)
            except runlog.RunLogError as e:
                raise _flow_error(e) from None
            report_current(inp.ref, inp.run_id)
```

```python
# engine/engine/ops.py  (the end of answer_flow, replacing from `ref = FlowRef(...)` to its `return workflow_id`; the checks above
# it are the preview and stay; imports: `from temporalio.client import WorkflowUpdateFailedError, RPCError`, `from temporalio.exceptions
# import ApplicationError`, `import hashlib`; AnswerInput, Answered from engine.models; ONE from engine.activities.flows)
    ref = FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project, process=run.process)
    attempt = run.open_step.attempt if run.open_step else 1
    own = f"{ref.workflow_prefix}/{run_id}"
    workflow_id = own if not run.workflow or run.workflow.endswith(f"/{ONE}") else run.workflow
    digest = hashlib.sha256(f"{outcome}\n{note}".encode()).hexdigest()[:12]
    given = AnswerInput(run_id=run_id, step=step, attempt=attempt, outcome=outcome, note=note, who=str(who), person=person,
                        ticked_all=ticked is True, ticked=sorted(ticked) if isinstance(ticked, set) else [], discussed=discussed)
    handle = client.get_workflow_handle(workflow_id)
    try:  # the run's build must be polled: a worker that is down would leave the Update waiting for nobody
        build = (await handle.describe()).raw_description.workflow_execution_info.versioning_info.deployment_version.build_id
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            raise OpError(f"run {run_id} waits but its workflow is not open: `factory engine reconcile` opens it") from e
        raise
    if build and build not in await pollers(client):
        raise OpError(f"the engine's worker for build {build} is not running: run {run_id} cannot take the answer now")
    for _ in ("now", "after its move"):  # a run moves once per deploy: one more send reaches the new execution
        try:
            await handle.execute_update(FlowWorkflow.answer, given, id=f"answer/{run_id}/{step}/{attempt}/{digest}", result_type=Answered)
            break
        except WorkflowUpdateFailedError as e:
            cause = e.cause
            if isinstance(cause, ApplicationError) and cause.type == "Moving":
                continue
            if isinstance(cause, ApplicationError) and cause.type == "Refused":
                raise OpError(cause.message) from e
            if isinstance(cause, ApplicationError) and cause.type == "AcceptedUpdateCompletedWorkflow":
                raise OpError(_what_the_run_log_shows(run_id, step)) from e  # the run went on while the answer was taken
            raise
    else:
        raise OpError(f"run {run_id} is moving to new code: answer again")
    log_action(settings, who, "flow-answer", f"{run.project}/{run.process}/{run_id}.{step}", None, outcome)
    return workflow_id


def _what_the_run_log_shows(run_id: str, step: str) -> str:
    """What the run log says of a step's wait, in words, for a face whose Update ended with the workflow."""
    run = factory_runlog.get(run_id)
    if run is None or run.ended:
        return f"run {run_id} ended"
    return f"run {run_id} went on: step {step} is no longer waiting"
```

```python
# engine/engine/ops.py  (the one reader of "a run waits and its workflow is not open", behind `keep_waits` in reconcile and behind
# the reconcile action's preview in engine/api.py; imports: `from temporalio.common import WorkflowIDConflictPolicy,
# WorkflowIDReusePolicy`, `from sfactory import brief as factory_brief`; a session run is never listed: it has no workflow, U10)
async def waits_without_workflow(client: Client, settings: EngineSettings) -> list[tuple[Any, str]]:
    """Every engine run the run log shows waiting for a person or an agent's question whose workflow is not Running, with the
    workflow id each would get. It reads and changes nothing; a read of Temporal that fails raises (nothing is assumed)."""
    running = {wf.id async for wf in client.list_workflows("WorkflowType = 'FlowWorkflow' AND ExecutionStatus = 'Running'")}
    waiting = await asyncio.to_thread(factory_brief.waiting_runs)  # until 780 lands: its `flow.wait_of` is this reader
    found = []
    for run in await asyncio.to_thread(factory_runlog.open_runs):
        if run.executor != "engine" or run.id not in waiting or (run.workflow and run.workflow in running):
            continue
        ref = FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project, process=run.process)
        found.append((run, f"{ref.workflow_prefix}/{run.id}"))
    return found


async def keep_waits(client: Client, settings: EngineSettings) -> list[str]:
    """A workflow for each such run (D3, D10): it takes the run over (`resume`), then waits open and reminds. USE_EXISTING makes
    a second pass start nothing. A read that fails is said, and nothing is started."""
    try:
        found = await waits_without_workflow(client, settings)
    except RPCError as e:
        return [f"could not read Temporal, so no waiting run was checked: {e.message}"]
    for run, workflow_id in found:
        ref = FlowRef(repo=str(flow_root(settings, run.project)), project_id=run.project, process=run.process)
        inp = FlowInput(ref=ref, run_id=run.id, target=run.target, subject=run.subject, who=run.who, trigger="resume")
        await client.start_workflow(FlowWorkflow.run, inp, id=workflow_id, task_queue=TASK_QUEUE,
                                    search_attributes=attributes.at_start(inp),
                                    id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
                                    id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE)
    return [f"opened a workflow for {len(found)} waiting run{'s' if len(found) != 1 else ''}"] if found else []
```

```python
# engine/engine/ops.py  (reconcile gains `report += await keep_waits(client, settings)` after move_upkeep; the reconcile action in
# engine/api.py gains preview=_reconcile_preview, which returns waits_without_workflow's list as "would open a workflow for run X
# (flow, step, waiting since ...)" lines, and "none" when the list is empty)
# move_upkeep: the query lists flow runs too, at every reconcile (the move is a level, not an edge: a signal lost is sent
# again); a flow run takes `build_current`, a feed `MOVE`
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

- principles.reuse: Every part uses what exists: `wait_condition` and `_until` (the spend switch's wait), the trigger `resume` and `taking_over` (the one take-over), `build_current` and `move_upkeep`, `answer_refusal`, the run log and its `waits` reader, the existing `status` Query, `_tell`, the `settings` kind, `Vitals`, `ops.pollers`, `factory notify` (`hostos.notify`), `replay_check`, Temporal's child workflows and Replayer; weighed and not taken: Update-with-Start, a new `adopt` trigger, Temporal-side counters, activity pause, a retry policy. New only where none fits (the `answer` Update, `FactoryWait`, `keep_waits`, the `tell-waiting` flow, `metrics.py` later), and the reason is in the ledger row.
- principles.a-flow: Who is told of a waiting or late run is the `tell-waiting` flow the factory ships to every project on `run.waiting` and `run.late`, not engine code; a department may write its own; the answer is a state change through the one service and a flow's workflow, and a session's answer is the same flow's step in its executor.
- principles.generic: Names no project or domain; holds for every flow, repo and tracker; `run.late` is emitted for every run and the listener ships to every project; nothing of this system's name goes into `runtime/`; the 754 case is the evidence only.
- principles.root-cause: The root cause is a wait modelled as the end of a workflow, and a wait nobody hears of; the class (any wait, any answer, any project, any executor) is fixed by one workflow per run, one Update, reminders from history and a shipped listener, not a retry or a patch for 754.
- principles.simple: Each part is needed by a stated kind of run (U1 to U12) and a ledger row; the revision removed the `adopt` trigger, `flow_adopt`, `handed_by`, Update-with-Start and the `adopt_waits` that would have needed removing later; no second reminder-gap activity, no new Query, no Temporal-side counters, no chosen reminder form; activity pause, async completion and Temporal retry policies are not adopted, with the reason.
- principles.prior-art: Temporal's approval pattern, message passing, versioning, upgrade on continue-as-new, continue-as-new, limits, timers, child workflows, error handling, activity failure detection, activity pause, search attributes, web UI, schedules, observability, worker alerting, worker practice, testing and patching pages, and samples `message_passing/update_with_start/lazy_initialization` and `updatable_timer`, all re-read on 27 Dec and cited by address in each decision; what is taken and left is in each table.
- principles.scales: One workflow shape for any number of runs and flows (test 19: the cost of a wait does not depend on how many wait); the wait kinds have one owner (`flow.WAIT_KINDS`, from `runlog.HOLDS`) and `Vitals.parts` are data; a new hold kind needs no other change.
- principles.a-setting: `[waits] remind` and `[waits] remind_after_seconds` (empty: derived) are settings of the `settings` kind, shown on every face; budgets are Temporal's published limits or comparisons with a baseline, not new numbers; the metrics port is the OS's pick, recorded, not a setting; nothing else is tuned.
- principles.one-owner: D3 is the table: the workflow owns execution; the run log owns whether and on what a run waits (`flow.wait_of`), the answer record (written only by `flow.answer`) and the reminder count; `FactoryWait`, the details and the Query are copies; waits, reminders and their effect are read from the run log only (`wait_report`); `reconcile` keeps Temporal's copy and the run log in step and is the one writer of a workflow for a waiting run.
- principles.one-pattern: No page is drawn here; the Desk shows the new parts as the health parts, the reads and the settings it already has, and `waits` as one more read of the table every face renders.
- principles.decision-first: REVIEW.md leads with the verdict and the choices; the long tables stay here.
- principles.no-magic-values: reminders from the run log's history, one gap derived from the history, none without history; `who` has no default; no start-to-close (the heartbeat bound is the liveness, written in D6); an answer to a run whose worker is down is refused by a probe, not by a timeout; alerts from states and events; budgets from Temporal's limits or a baseline; no port setting; tests drive time with a time-skipping server and never sleep.
- principles.code-over-agent: No agent step is added; the one new flow step is a script step; every part here (the wait, the answer check, the reminder gap, the migration, the alerts) is code.

## Constraints & Verification

- Names: `FlowWorkflow.answer` (Update `answer`), the wait in the existing `status` Query (no new Query), activities `flow_answer` and `flow_remind`; trigger `moved`; search attribute `FactoryWait`; event `run.late`; flow `tell-waiting`; block `notify`; functions `flow.wait_of`, `runlog.waits`, `runlog.late`, `runlog.wait_report`, `ops.waits_without_workflow`, `ops.keep_waits`, `engine.metrics_address`; file `engine/engine/metrics.py` (L2). Messages take one object (`workflows.one-input`). There is no trigger `adopt`, no `flow_adopt` and no Update-with-Start.
- Workflow code reads no settings and no files: the reminder gap, the wait's kind and the refusal words reach it as activity results (`workflows.config-at-start`, `workflows.deterministic`); no input, Update argument or result holds a flow's definition or revision.
- A handler never continues as new; the main method does, in `_go_on_as_new`, after setting `ending` and waiting for `all_handlers_finished` (`workflows.drain-handlers`). Every drain sets `ending` first, including `run()`'s `finally`, so a handler always ends.
- The validator refuses at once whatever the workflow's state already rules out.
- A refusal is a non-retryable `ApplicationError` of type `Refused` (or `Moving`, which `ops.answer_flow` sends once more); the handler unwraps it from the `ActivityError`. A face prints its message and nothing else; any other failure is shown as a failure. A caller whose Update ended with the workflow (`AcceptedUpdateCompletedWorkflow`) is told what the run log shows.
- `flow_answer` writes once per wait: when the run log has the wait's answer, it returns it and writes nothing.
- `ops.answer_flow` never starts a workflow. `keep_waits` is the only code that starts one for a waiting run, with `resume`, `USE_EXISTING`; it lists nothing it cannot read and starts nothing then.
- `flow_resume` re-pins only a run it reopened; a `moved` execution runs no take-over and never re-pins the run.
- `flow_wait` on a wait the run log already shows open only reads it: a move emits no second `run.waiting`.
- A failed reminder never ends a run; reminder ids carry the step and attempt. A failed read never becomes a default: each place is in the table "A run that cannot read what it needs stops visibly".
- Adding an upsert or a handler changes open executions: each change to `flow.py` runs `replay_check` against `engine/tests/histories/*.json` and open runs, and is pinned or patched (`workflows.versioning`).
- A session run has no workflow: nothing here starts one, signals one or requires the engine to be up for a session's wait, answer or lateness read.
- Do not: add a second record of a wait or a measure outside the run log and Temporal's attribute; poll a Query from a face; set a start-to-close or an attempt count without a signal; keep a path "for old runs" in the new code; add a timer to a step (only to a wait); end a workflow at a wait; start a workflow from an answer; choose a timeout or a number where a fact gives it.
- What does not change is listed above; the `runtime/` and `engine/` split holds: `once.py` and `replay_check.py` are unchanged, the `FactoryWait` and the answer are the factory's, in `engine/`.

## Testing Approach

The workflow practice's rule: real workflows on the test environment with time skipping ("timers, which include sleeps and
conditional timeouts, are fast-forwarded except when Activities are running", [testing](https://docs.temporal.io/develop/python/testing-suite)),
the real flow activities against the run log of `engine/tests/repo_fixture.py` wherever a test claims what they do, stand-ins
only for agent sessions, conditions not sleeps, a recorded history replayed (`workflows.tests`, `testing.deterministic`).
The time-skipping tests build their worker as `engine/tests/test_flow_hold.py` does, but with the real `flow_wait`,
`flow_answer`, `flow_remind`, `flow_resume` and `flow_next`; the versioned tests run on `local_env` with `make_worker`, as
`EngineCase` in `test_flow_engine.py` does.

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | A run waits open and goes on after an Update | `engine/tests/test_flow_wait.py` | integration (time-skipping; real flow activities) | the workflow is Running while the run waits; `FactoryWait` is `person`; the answer returns `Answered` after the run log shows it; the run goes to the exit's next step in the same workflow id; a run that held a place takes one again after the answer |
| 2 | An agent's question waits open too | `engine/tests/test_flow_wait.py` | integration (time-skipping; real flow activities, a stand-in session that asks) | the run is Running with `FactoryWait` `agent-question` and goes on after the `answer` Update; a question to a session that still works (overdue) is answered as today through the asks file |
| 3 | First answer wins | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | two concurrent answers with different outcomes: one `Answered`, one refused "already answered by X"; the same click twice returns the same result, also after the run moved by continue-as-new (whatever Temporal deduplicates, the activity decides) |
| 4 | A refused answer says why and changes nothing | `engine/tests/test_flow_wait.py` | integration (time-skipping; real, through `ops.answer_flow`) | an outcome the step does not take, a note-less `revise`: the face gets exactly the `answer_refusal` words; the run still waits; a click while the run works, for another step, or for another run is refused at once |
| 5 | A waiting run with no workflow is opened by reconcile, not by the answer | `engine/tests/test_flow_wait.py` | integration (time-skipping; real, through `ops.answer_flow` and `ops.keep_waits`) | a run log row waiting with no workflow: the answer is refused with "its workflow is not open: reconcile opens it" and starts nothing; `keep_waits` starts a `resume` workflow that takes the run over, keeps its pin and waits open; the answer then goes on; a run that does not wait, or has another live driver, is not started |
| 6 | A lost answer result closes the wait on the next click | `engine/tests/test_flow_wait.py` | integration (time-skipping; `flow_answer` fails once after its write) | the first Update fails as a failure; the next click closes the wait on the recorded answer and is told "already answered by" |
| 7 | An answer in flight while the run moves or ends | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | an Update accepted while the run ends gives `AcceptedUpdateCompletedWorkflow`, and the face says what the run log shows; one sent as `build_current` comes is refused `Moving` once and taken by the new execution; the workflow closes or moves and never hangs; "run is ending" is refused at once |
| 8 | A coalesced flow's waiting run waits in its own workflow | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | the `/one` workflow hands the run to `<prefix>/<run>` before the wait and takes the next tick; the child records the wait itself; the answer reaches the run by its own id; an answer naming another run is refused |
| 9 | A late wait reminds, from the history, then goes on when answered | `engine/tests/test_flow_wait.py` | integration (time-skipping; real `flow_wait` and `flow_remind`, events to the fixture's sink) | past answer times of the step 100 s, 300 s and 200 s: the first reminder at 300 s (the longest), the next after 300 s again, then again, one `run.late` each, ids by step and attempt; a step with none uses the flow's other steps; no answered wait in the project: no timer, the face says so; `remind_after_seconds` sets the first gap; `remind = false`: no reminder with the clock well past 300 s; the run log counts the reminders, and the count goes on after a move; a reminder that fails keeps the run waiting; the answer after a reminder is taken |
| 10 | Every kind of wait is found in Temporal's tools | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | a wait for the spend switch, a place, an event, the build and a person each sets `FactoryWait` and the current details from `flow.wait_of`'s result and shows in the `status` Query; both unset once the run moves on |
| 11 | A run on an old build moves by continue-as-new, and a lost signal is sent again | `engine/tests/test_flow_engine.py` | integration (`local_env`, a new two-build fixture: two versioned `make_worker` builds, the second made Current with `worker_fixture.current`) | the `build_current` signal at a wait, and the flag at a step boundary, each continue as new onto the new build with the same workflow id and `FactoryRun`; no step is cut; the run's pin is unchanged; a run whose agent step ran before the move still delivers its report; a run whose signal was never sent moves at the next `move_upkeep`; waits on `Ends.until`, never a sleep |
| 12 | The recorded history replays, its input reads, no flow data is in it | `engine/tests/test_flow_wait.py` | replay | `flow-wait-answer.json` replays on the new definition with Temporal's `Replayer`, also with the flow's files changed; `flow-input-moved.json` parses as `FlowInput`; `FlowInput`, `AnswerInput` and `WaitFacts` have no field that holds a flow's definition or revision |
| 13 | `reconcile` previews, opens and checks | `engine/tests/test_upkeep.py` | integration | the preview lists exactly the runs `keep_waits` then starts, and the pass after it starts nothing; a matched pair gives nothing; a Running workflow with `FactoryWait` whose run is not waiting gives a report line naming the run; a terminated one is not listed; visibility unreachable: the report says so and nothing is started |
| 14 | `wait_of` for each kind, and every face reads it | `tests/test_flow.py` | unit | with `wait_of` replaced by a stand-in returning a marker, the board, `task show` and the inbox show the marker (none has its own test of a human step); one case per kind of `WAIT_KINDS` and a run that is not waiting; an absent question is reported absent; `WAIT_KINDS` holds every key of `runlog.HOLDS` |
| 15 | A run on an old build is answered there while a newer build is current | `engine/tests/test_flow_limits.py` | integration (`local_env`, the two-build fixture) | run waits on build A, B is Current and no move has been sent: the answer is taken by A's worker; `ops.forget` keeps A while the run is pinned to it |
| 16 | An answer for a run whose worker is down is refused with the reason | `engine/tests/test_flow_limits.py` | integration (`local_env`) | the run's build has no poller: `ops.answer_flow` says so and sends nothing; no timeout is involved |
| 17 | A laptop that sleeps | `engine/tests/test_flow_limits.py` | integration (time-skipping) | a time skip of ten gaps in one jump gives exactly one `run.late`, then the next gap counts from it; no step is cut |
| 18 | History and timers stay bounded for a wait of days | `engine/tests/test_flow_limits.py` | integration (time-skipping) | 60 simulated days with reminders: the largest history length stays under Temporal's 10,240-event warning, the run continued as new when suggested, events per reminder are constant, and timers open at once never exceed one |
| 19 | A wait costs nothing, whatever the count | `engine/tests/test_flow_limits.py` | integration (time-skipping) | reminders off: the history length is the same after 1 and after 30 days, with no workflow task between; 1 and 25 waiting runs have the same events per run; the open-workflow count in the reconcile report equals the run log's open engine runs |
| 20 | Update latency | `engine/tests/test_flow_limits.py` | integration (`local_env`) | the Update from the call to `Answered` is not slower than a bare workflow that runs the same `flow_answer` activity, both measured in the test and printed; a regression is a failing comparison |
| 21 | No silent fallback | `engine/tests/test_flow_limits.py` | integration | an unreadable flow: the run waits and `trouble` says "no brief: <reason>"; unreadable `[waits]` or history: the wait opens, no timer, `trouble` says why, no `run.late`; none of them sets a gap |
| 22 | Hooks need no Temporal | `tests/test_flow.py` | unit | `wait_of`, `runlog.late` and `runlog.waits` run with `temporalio` made unimportable; the number of run-log queries for one `wait_of` is the same for 10 and 1,000 rows |
| 23 | The `tell-waiting` flow tells a person | `tests/test_flow.py` | unit | the shipped flow loads, triggers on `run.late` and `run.waiting`, and its `notify` step runs `factory notify` with the run and its question (a stand-in runner) |
| 24 | Past waits, lateness and the report from the run log | `tests/test_runlog.py` | unit | `waits` by step: rows of 100 s, 300 s and 200 s give longest 300, a person's wait at a human step counts, a row older than `retention_days` is left out (rows with fixed times, not the clock); `late` is true past the derived gap and false without history; `wait_report` gives count, median, longest, reminders and "helped" for a reminded wait answered within a gap, and "no reminders yet" when none ended |
| 25 | Every face | `engine/tests/test_every_face.py` | contract | the Desk, API and CLI show and change `[waits]` and show the `waits` read |
| 26 | A run in a session waits and is answered with the engine off | `tests/test_flow.py` | unit (run log fixture, no engine) | `wait_of` lists a session run's open human step; `flow.answer` records the answer through `answer_refusal`; `late` shows it late; no workflow or signal is needed; `ops.waits_without_workflow` never lists it |

Fixtures to reuse: `engine/tests/repo_fixture.py` (the run log), `engine/tests/test_flow_hold.py` (a time-skipping worker
to copy), `EngineCase` and `make_worker` in `engine/tests/test_flow_engine.py`, `engine/tests/worker_fixture.py` (`Ends`
and `current()`), `engine/tests/histories/flow-417.json` (the recording format). Tests 11 and 15 need a new two-build
fixture: no existing one runs two worker builds.

## Implementation Checklist

1. Modify `engine/engine/models.py` (P1): `Carried`, `AnswerInput`, `Answered`, `WaitFacts`, `FlowInput.carried`, and the trigger `moved`.
2. Modify `plugins/factory/sfactory/flow.py` (P1, P2): `answer_refusal` called by `flow_answer`; `WAIT_KINDS`, using 780's `wait_of`.
3. Modify `engine/engine/activities/flows.py` (P1, P3): `flow_answer` (idempotent on the wait), `flow_resume` (re-pins only a reopened run), `flow_wait` returning `WaitFacts` with `trouble`, and `flow_remind`.
4. Modify `engine/engine/attributes.py` (P2): `WAIT` in `KEYS`.
5. Modify `engine/engine/workflows/flow.py` (P1, P2, P3): `_refusal`, the Update and its validator, `_wait_for_person`, `_go_on_as_new` at both safe points, the carried locals, `placed` reset, the coalesced hand-off before the wait, `ending` in `run()`'s `finally`, `FactoryWait` and the current details at every wait, and the reminder timer.
6. Modify `engine/engine/ops.py` (P1, P2, P4): `answer_flow` as one Update with its probes, `waits_without_workflow` and `keep_waits` in `reconcile`, the `FactoryWait` check and namespace registration, and `move_upkeep` for flow runs at every reconcile.
7. Modify `plugins/factory/sfactory/runlog.py` (P3): `waits` by step, `late` and `wait_report`.
8. Modify `plugins/factory/sfactory/board.py` (P2): `mark()` reads `flow.wait_of`.
9. Modify `engine/engine/api.py` (P1, P2, P3): the `reconcile` preview, the waiting read, the `waits` read and the settings named on them.
10. Modify `plugins/factory/sfactory/config.py` and `plugins/factory/sdlc/catalog.toml` (P3): the `[waits]` settings and `run.late`.
11. Create `plugins/factory/sdlc/flows/tell-waiting.json` and `plugins/factory/sdlc/blocks/notify.toml` (P3).
12. Create `engine/tests/test_flow_wait.py`, `engine/tests/test_flow_limits.py`, `engine/tests/histories/flow-wait-answer.json` and `engine/tests/histories/flow-input-moved.json`; modify `engine/tests/test_flow_engine.py` (the two-build fixture), `engine/tests/test_upkeep.py`, `engine/tests/test_every_face.py`, `tests/test_runlog.py` and `tests/test_flow.py`.
13. Modify `docs/factory-toml.md`, `docs/factory-sdlc.md`, `docs/designs/engine.md` and `docs/designs/safe-deploys.md` (P1, P3, P4).
14. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [ ] `engine/engine/workflows/flow.py`: a run that waits for a person or an agent's question is a Running workflow in Temporal until it ends, with `FactoryWait` set only while it waits (tests 1, 2, 10).
- [ ] `engine/engine/ops.py` `answer_flow` sends one Update to the run's open workflow and starts no workflow; a refused answer changes nothing and the face gets exactly the rule's words; an answer the state rules out, or for a run whose workflow is not open or whose worker is not running, is refused at once with the reason (tests 4, 5, 16).
- [ ] Two different answers to one wait: the first is recorded, the second is refused with "already answered by"; the same answer twice is one result, also across a move; a lost result never leaves the wait stuck (tests 3, 6).
- [ ] An Update in flight never keeps a workflow from ending or moving (test 7).
- [ ] A coalesced flow's waiting run waits in its own workflow and the flow's next pass is not held (test 8).
- [ ] A run on a build that is no longer Current continues as new onto the current one at a wait and at a step boundary, never mid-step, keeping its pin and what the run log does not hold; a lost signal is sent again at the next reconcile; until it moves the run is answerable on its own build (tests 11, 15).
- [ ] `reconcile` previews exactly the runs it then opens a workflow for; a run that waits when P1 ships is opened by it, a second pass opens nothing, and a `FactoryWait` with no wait in the run log is reported (tests 5, 13).
- [ ] A wait with history reminds at the longest past answer time of its step (else its flow, else its project), then after the same gap again, and the `tell-waiting` flow tells a person; with no history it sets no timer and says so; a laptop's sleep gives one late reminder; `[waits]` is shown and changed on the Desk, the API and the CLI (tests 9, 17, 23, 24, 25).
- [ ] The budgets hold: history under Temporal's warning with a continue-as-new, at most one timer open, a wait costs nothing while it waits whatever the count, the Update is not slower than the activity's own round trip, hooks read the run log only (tests 18, 19, 20, 22).
- [ ] No read fails into a default: each place in the table "A run that cannot read what it needs stops visibly" shows its reason (tests 13, 21).
- [ ] `engine/tests/histories/flow-wait-answer.json` replays on the new definition, `flow-input-moved.json` reads, and no input or result holds a flow's definition (test 12).
- [ ] `flow.wait_of` is the one reader: the board, `task show`, the inbox and the API show what it returns and no other code tests a human step for "waits"; a run in a session is read and answered through the same functions with the engine off, and shows how late it is (tests 14, 26).
- [ ] `runlog.wait_report` shows, on every face, how long runs wait and whether an answer followed a reminder, and says "no reminders yet" until one ended (tests 24, 25).

## Open Questions

- [ ] Upgrade on continue-as-new is public preview. Recommended: adopt it (the engine already uses `AUTO_UPGRADE` on continue-as-new in two places) and pin the SDK and server versions the engine runs; revisit when it is generally available.
- [ ] Activity pause for a person's hold of a running step. Recommended: do not build until a person asks to hold a running step; D6 names the mechanism.
- [ ] A person is told through `factory notify`, a desktop notification on the engine's machine. Recommended: ship it as the default channel in P3, because it is the one channel the factory has; a phone or chat channel is a department's own flow on the same events, or a task of its own.
- [ ] A coalesced flow's waiting run moves to its own workflow (a child with `ABANDON`) before it waits. Recommended: yes, as written in D1, because otherwise a person's wait would hold every later pass of the flow.
- [ ] `run.waiting` tells only runs on a task (`_freed`); a run on another subject is first told at its first reminder, and not at all when its project has no answered wait yet. Recommended: leave `run.waiting` as it is (dispatch listens to it) and decide in P3 whether `tell-waiting` should also hear a wait open on other subjects.
- [ ] A session run's wait is shown late but nobody is told (no process stays alive for it). Recommended: leave it so; telling would need a timer beside Temporal's. A person who wants it writes a scheduled flow that lists late waits.
- [ ] Later tasks: L1 (reruns shown), L2 (SDK metrics and starter alerts, Task Failures view, using Temporal's own rules where they fit), L3 (schedule policy shown), L4 (757 and 695 on one `move_to` Update), L5 (remove the old `answer` trigger fields) and L6 (drop the waiter folder of `behind.py`) are decided here, not built. An unattended run never runs `factory task new`. Recommended: create them, each blocked by this task (L5 also by the drain of older builds), when this design is approved.
