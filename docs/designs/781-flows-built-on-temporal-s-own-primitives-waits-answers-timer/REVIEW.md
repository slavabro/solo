# Review: #781 — Flows built on Temporal's own primitives

**Design:** [design.md](design.md)

## What This Does

Decides, part by part, what the flow engine takes from Temporal and what it keeps, and splits the work into nine follow-up tasks. It builds nothing itself.

- A run keeps one Temporal workflow open from start to end, including while it waits for a person or an agent's question. Today the workflow ends at the wait and each answer starts a new one, which is why Temporal said "Completed" and the answer check was not atomic (task 754).
- An answer becomes a Temporal Update with a validator: the first answer wins, a refusal says why at once, and the face is told only after the run log shows the answer.
- A wait reminds on a durable timer. How long comes from the step's own past answer times; with no history there is no timer and every face says so. Who is told is a flow a department writes.
- New engine code reaches a waiting run by continue-as-new onto the current build, woken by the signal the engine already sends its feeds; no patching per deploy.
- The engine's Temporal health (pollers, non-determinism, message size, schedule delay) is read from the SDK's metrics and shown with the engine's other health on the Desk, the API and the CLI.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `engine/engine/metrics.py`
  [T6] reads the worker's own metrics endpoint and judges the five starter alerts from it
- `engine/tests/test_flow_wait.py`
  [T1] [T3] the wait, answer, reminder and move behaviours on a time-skipping server
- `engine/tests/histories/flow-wait-answer.json`
  [T1] a recorded history of a run that waits, is answered and continues as new, replayed on every build
- `engine/tests/test_metrics.py`
  [T6] the starter alerts judged from fixed scrape text

## Modified Files

- `engine/engine/models.py`
  [T1] `AnswerInput`, `Answered`, `WaitFacts` (typed, one object each); `FlowInput.trigger` gains `resume` (the answer trigger and its three fields leave in T9)
- `engine/engine/workflows/flow.py`
  [T1] the wait stays inside the run's workflow: `answer` Update with validator, the wait loop, `wait` Query; [T3] the reminder timer; [T4] continue-as-new at step boundaries and waits on a new build; [T2] the memo, current details and `FactoryWait` set at each wait; [T5] the retry counter
- `engine/engine/activities/flows.py`
  [T1] `flow_answer` (the one place an answer is checked and written), `flow_adopt` (a resumed workflow takes the run over under the run log's lock), `flow_wait` returns `WaitFacts`; [T3] `flow_remind_after`, `flow_remind`
- `engine/engine/ops.py`
  [T1] `answer_flow` is one Update-with-Start call and returns the `Answered` the workflow gave; [T4] `move_upkeep` also tells open flow runs on an older build; [T2] `ensure_namespace` registers the new attribute
- `engine/engine/attributes.py`
  [T2] `WAIT` (Keyword `FactoryWait`: what the run waits for, set only while it waits), in `KEYS`
- `plugins/factory/sfactory/runlog.py`
  [T2] `waiting(run)` is the one function that says whether a run waits on a person (a human step or an agent's question), on the spend switch, a place, an event or the build, and what it asks; [T3] `answer_seconds` reads how long past waits of a step took
- `plugins/factory/sfactory/board.py`
  [T2] `mark()` reads `runlog.waiting`, not its own test of a human step (task 780 builds this row; T2 only checks it)
- `plugins/factory/sfactory/flow.py`
  [T1] `answer_refusal` stays the one rule of what an answer may be and is asked by `flow_answer`; [T9] the `trigger="answer"` start path and its comments leave
- `runtime/factory_runtime/process/once.py`
  [T5] the once-per-cause rerun counts each rerun on the workflow's replay-safe metric meter, tagged by the cause's class
- `runtime/factory_runtime/temporal/replay_check.py`
  [T1] a run that waits is now an open execution: the check reports, for each, that it waits and on which build, so a deploy that would strand one says so
- `engine/engine/worker.py`
  [T6] the SDK `Runtime` with a Prometheus endpoint, created before any other Temporal code
- `engine/engine/health.py`
  [T6] `Vitals.parts` gains `pollers`, `history` (non-determinism, message too large, resource exhausted) and `queue` (schedule-to-start against the engine's own healthy baseline)
- `engine/engine/settings.py`
  [T6] `metrics_port` (the engine's port setting, derived as the other ports are)
- `engine/engine/api.py`
  [T3] the reminder setting named on the read that shows it and the action that changes it; [T6] health parts; [T2] the waiting read; [T7] the schedule's policy
- `engine/engine/schedules.py`
  [T7] the schedule's overlap policy, catch-up window and time zone are read back for every face as facts that do not change from a face, with why
- `plugins/factory/sfactory/config.py`
  [T3] `[waits] remind` and `[waits] remind_after_seconds` in `WRITABLE_FACTS` (empty: derived)
- `docs/factory-toml.md`
  [T3] the `[waits]` section
- `docs/designs/engine.md`
  [T1] section 3 (one workflow per run, open across waits), section 6 (pinned, upgraded by continue-as-new), section 7 (metrics, health parts)
- `docs/designs/safe-deploys.md`
  [T4] section 3: patch markers are the fallback for an open run on an old build only; the lifecycle gains "a run moves by continue-as-new"
- `engine/tests/test_flow_engine.py`
  [T1] the existing "waits for a person and goes on after the answer" scenario runs the new path; the answer-restarts-a-workflow cases go
- `engine/tests/test_every_face.py`
  [T3] [T6] the reminder setting and the health parts are held to every face
- `runtime/tests/test_once.py`
  [T5] a rerun is counted, once per cause

Totals: 4 new, 22 modified, 0 deleted

## Key Decisions

- Why keep the run open instead of one workflow per turn? The engine already waits inside the workflow for the spend switch, a run place and an event; a person's wait was the one exception, and it caused the 26 Dec failures. Temporal's own approval pattern does the same.
- Why pinned plus continue-as-new, not auto-upgrade with patching? The engine deploys several times a day; Temporal's versioning guide puts long-lived, sleeping workflows on pinned plus upgrade on continue-as-new. It is a public-preview feature, and the engine already uses it in two places.
- Why keep the engine's own retries, no start-to-close and no Activity pause? Temporal's retry policy cannot count "the same cause twice", a step has no signal for how long it takes (the heartbeat already catches a dead worker), and the engine has no person's hold of a running step to replace. Each is written with its reason and what would change it.

## Open Questions

- Who is told when a wait is late? The engine sends an event; recommended: ship a default listener flow with the reminder task so a person is told from day one.
- Adopt the preview upgrade-on-continue-as-new? Recommended: yes, with the SDK and server versions pinned.
- The Task Failures view's server setting was not read from the docs for this design; recommended: the monitoring task reads it first.
- Creating the nine follow-up tasks needs a person's yes; recommended: create them in the table's order on approval.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
