# Review: #781 — Flows built on Temporal's own primitives

**Design:** [design.md](design.md)

## What This Does

Decides, part by part, what the flow engine takes from Temporal and what it keeps, and splits the work into nine follow-up tasks. It builds nothing itself.

- A run keeps one Temporal workflow open from start to end, including while it waits for a person or an agent's question. Today the workflow ends at the wait and each answer starts a new one, which is why Temporal said "Completed" and the answer check was not atomic (task 754).
- An answer becomes a Temporal Update. An answer that cannot be taken is refused at once with the rule's own words, the first answer wins, and the face is told only after the run log shows the answer. If an answer's result is lost, the next click still closes the wait.
- Runs that are waiting when this ships are picked up by the engine's regular upkeep pass, so they also wait open and get reminders from day one. No run is moved by hand.
- A wait sends reminders on a durable timer. The first comes after the longest time past answers to that step took, and the next each time the wait has doubled. With no past answers at all there is no timer, and every face says so. A flow the factory ships to every project tells the person through a desktop notification. A department can add its own channel.
- New engine code reaches a waiting run when the run restarts itself onto the current build (Temporal's continue-as-new), woken by the signal the engine already sends its feeds. The code that does this ships in the first task, so no run is left on an old build.
- The engine's Temporal health (pollers, failures of replay or size, a queue that is not being served) is read from the SDK's metrics and the queue's own stats. It shows with the engine's other health on the Desk, the API and the CLI. Retry counts are read from the run log and shown on every face.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `engine/engine/metrics.py`
  [T6] reads the current build's metrics endpoint and the task queue's stats, and judges the five starter alerts from states and events
- `plugins/factory/sdlc/flows/tell-waiting.json`
  [T3] "Tell a person a run waits": the flow the factory ships to every project, on `run.waiting` and `run.late`, one script step that tells the person
- `plugins/factory/sdlc/blocks/notify.toml`
  [T3] a script block that runs `factory notify TITLE MESSAGE` (`hostos.notify`, a desktop notification on the engine's machine) with the event's run and question
- `engine/tests/test_flow_wait.py`
  [T1] [T2] [T3] the wait, answer, hand-off, reminder and `FactoryWait` behaviours on a time-skipping server with the real flow activities
- `engine/tests/histories/flow-wait-answer.json`
  [T1] a recorded history of a run that waits, is answered and continues as new, replayed on every build
- `engine/tests/test_metrics.py`
  [T6] the starter alerts from fixed scrape text and queue stats, and the worker's real scrape

## Modified Files

- `engine/engine/models.py`
  [T1] `AnswerInput` (with `run_id`; `who` required), `Answered`, `WaitFacts`, `Carried` (one object each); `FlowInput` gains `carried` and `handed_by`; `Trigger` gains `adopt` (a start that takes over a waiting run) and `moved` (the same run in a new execution); `resume` keeps its meaning; the `answer` trigger and its three fields leave in T9
- `engine/engine/workflows/flow.py`
  [T1] the wait stays inside the run's workflow: the `answer` Update with its validator, the wait loop, both continue-as-new safe points with `moving` and the carried locals, `ending` set before every drain of handlers, `placed` reset after a person's wait, a coalesced flow's hand-off of a waiting run to its own workflow; [T2] `FactoryWait` and the current details at every wait (`_wait_for_person` and `_until`), the wait in the existing `status` Query; [T3] the reminder timer and its failure path
- `engine/engine/activities/flows.py`
  [T1] `flow_answer` (the one place an answer is checked and written; it returns the recorded answer when the wait already has one), `flow_adopt` (a start takes the run over under the run log's lock), `flow_wait` returns `WaitFacts` and only reads a wait that is already open; [T3] `flow_remind` (emits `run.late` for every run, writes the reminder to the run log, returns the next gap)
- `engine/engine/ops.py`
  [T1] `answer_flow` is one Update-with-Start call and returns the `Answered` the workflow gave; `adopt_waits` in `reconcile` starts a workflow for each run the run log shows waiting with none open; [T2] `ensure_namespace` registers the new attribute, and `reconcile` reports a `FactoryWait` with no wait in the run log; [T4] `move_upkeep` also tells open flow runs on an older build
- `engine/engine/attributes.py`
  [T2] `WAIT` (Keyword `FactoryWait`: what the run waits for, set only while it waits), in `KEYS`
- `plugins/factory/sfactory/runlog.py`
  [T3] `waits` (the one reader of the `waited` rows) also counts a person's wait at a human step, by step; [T5] `reruns(project, since)`: each rerun by step and by the cause's class, from the rows the run log already keeps
- `plugins/factory/sfactory/board.py`
  [T2] `mark()` reads `flow.wait_of`, not its own test of a human step (task 780 builds this row; T2 only checks it)
- `plugins/factory/sfactory/flow.py`
  [T1] `answer_refusal` stays the one rule of what an answer may be and is asked by `flow_answer`; [T2] `wait_of(run)`, the one function that says whether a run waits and on what, and `WAIT_KINDS`, built from the person kinds, `runlog.HOLDS` and `build` (780 builds `wait_of`; T2 uses it); [T9] the `trigger="answer"` start path and its comments leave
- `runtime/factory_runtime/temporal/replay_check.py`
  [T1] a run that waits is now an open execution: the check reports, for each, that it waits and on which build, so a deploy that would strand one says so
- `engine/engine/worker.py`
  [T6] the SDK `Runtime` with a Prometheus endpoint on a loopback port the OS picks free at start, created before any other Temporal code; the worker records its address for its build
- `plugins/factory/sfactory/engine.py`
  [T6] `metrics_address(build)`: where a build's worker records its metrics address, beside `worker_log(build)`, so the Desk's health reads it
- `engine/engine/health.py`
  [T6] `Vitals.parts` gains `pollers`, `history` (non-determinism, message too large, resource exhausted) and `queue` (a task waits though a poller came after it)
- `engine/engine/api.py`
  [T2] the waiting read; [T3] the reminder settings named on the read that shows them and the action that changes them; [T5] the reruns read; [T6] health parts; [T7] the schedule's policy
- `engine/engine/schedules.py`
  [T7] the schedule's overlap policy, catch-up window and time zone are read back for every face as facts that do not change from a face, with why
- `plugins/factory/sfactory/config.py`
  [T3] `[waits] remind` and `[waits] remind_after_seconds` in `WRITABLE_FACTS` (empty: derived)
- `plugins/factory/sdlc/catalog.toml`
  [T3] declares `run.late` and its data (run, subject, step, attempt, reminded, waited)
- `docs/factory-toml.md`
  [T3] the `[waits]` section
- `docs/designs/engine.md`
  [T1] section 3 (one workflow per run, open across waits), section 6 (pinned, upgraded by continue-as-new); [T6] section 7 (metrics, health parts)
- `docs/designs/safe-deploys.md`
  [T4] section 3: patch markers are the fallback for an open run on an old build only; the lifecycle gains "a run moves by continue-as-new"
- `engine/tests/test_flow_engine.py`
  [T1] the existing "waits for a person and goes on after the answer" scenario runs the new path, the answer-restarts-a-workflow cases go; [T1] [T4] a two-build fixture and the move by continue-as-new
- `engine/tests/test_upkeep.py`
  [T1] [T2] `reconcile` adopts a waiting run with no workflow and reports a `FactoryWait` with no wait
- `engine/tests/test_rollout.py`
  [T6] a down `pollers`, `history` or `queue` part keeps a rollout unfinished
- `engine/tests/test_every_face.py`
  [T3] [T5] [T6] [T7] the reminder settings, the reruns read, the health parts and the schedule's policy are held to every face
- `tests/test_runlog.py`
  [T3] [T5] `waits` by step and `reruns` by cause class, from rows with fixed times
- `tests/test_flow.py`
  [T2] [T3] `wait_of` for each kind, and the `tell-waiting` flow on `run.late` and `run.waiting`

Totals: 6 new, 25 modified, 0 deleted

## Key Decisions

- Why keep the run open instead of one workflow per turn? The engine already waits inside the workflow for the spend switch, a run place and an event. A person's wait was the one exception, and it caused the 26 Dec failures. Temporal's own approval pattern does the same.
- Why pinned builds plus continue-as-new, not auto-upgrade with patching? The engine deploys several times a day, and Temporal's versioning guide puts long-lived, sleeping workflows on pinned plus continue-as-new. That feature is in public preview, and the engine already uses it in two places. A move never re-pins the run's flow and never cuts a running step.
- Why keep the engine's own retries, no step time limit and no Activity pause? Temporal's retry policy cannot count "the same cause twice". A step has no signal for how long it takes, and the heartbeat already catches a dead worker. The engine also has no person's hold of a running step to replace. Each is written down with its reason and what would change it.

## Open Questions

- Adopt the preview upgrade-on-continue-as-new? Recommended: yes, with the SDK and server versions pinned.
- Activity pause for holding a running step? Recommended: not until someone asks to hold one.
- The Task Failures view's server setting was not read from the docs for this design. Recommended: the monitoring task reads it first.
- A desktop notification on the engine's machine is the default way a person is told. Recommended: ship it. A phone or chat channel can be a department's own flow later.
- A coalesced flow's waiting run moves to its own workflow. Recommended: yes, otherwise a person's wait would hold up every later pass of that flow.
- A run that is not on a task is first told at its first reminder. Recommended: leave the existing "run waiting" event as it is, and decide in the reminder task whether to widen it.
- Creating the nine follow-up tasks needs a person's yes. Recommended: create them in the table's order on approval.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
