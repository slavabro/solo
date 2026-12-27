# Review: #781 — Flows built on Temporal's own primitives

**Design:** [design.md](design.md)

## What This Does

Decides, part by part, what the flow engine takes from Temporal and what it keeps, then builds the parts critical to the 26 Dec failures in one task. Revised after review: follow Temporal's own primitives, add no mechanism of ours where Temporal has one, fold in what is critical, leave the rest for later, and make every face read through one central place.

- A table, "the ledger", names for each need the Temporal primitive used as the page says, and what the engine adds only where a rule of ours requires it.
- A run keeps one Temporal workflow open from start to end, including while it waits. An answer is a Temporal Update: refused at once with the rule's words, first answer wins, result returned after the run log shows it.
- A wait sends reminders on a durable timer, each after the same derived gap (the longest time past answers to that step took); no chosen growth rule. A flow the factory ships tells the person.
- A waiting run is found in Temporal's tools (a search attribute and current details) and every face reads whether it waits through one function, `flow.wait_of` (task 780), checked by a test. This task waits for 780.
- New engine code reaches an open run by Temporal's continue-as-new, woken by the signal the engine already sends.
- Left for later, with the reason each is not critical: showing reruns by cause, SDK metrics and starter alerts, showing the schedule's policy, building 757 on the Update, removing the old answer path once older builds are gone.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `plugins/factory/sdlc/flows/tell-waiting.json`
  [P3] "Tell a person a run waits": the flow the factory ships to every project, on `run.waiting` and `run.late`, one script step that tells the person
- `plugins/factory/sdlc/blocks/notify.toml`
  [P3] a script block that runs `factory notify TITLE MESSAGE` (`hostos.notify`, a desktop notification on the engine's machine) with the event's run and question
- `engine/tests/test_flow_wait.py`
  [P1] [P2] [P3] the wait, answer, hand-off, reminder and `FactoryWait` behaviours on a time-skipping server with the real flow activities
- `engine/tests/histories/flow-wait-answer.json`
  [P1] a recorded history of a run that waits, is answered and continues as new, replayed on every build

## Modified Files

- `engine/engine/models.py`
  [P1] `AnswerInput` (with `run_id`; `who` required), `Answered`, `WaitFacts`, `Carried` (one object each); `FlowInput` gains `carried` and `handed_by`; `Trigger` gains `adopt` (a start that takes over a waiting run) and `moved` (the same run in a new execution); `resume` keeps its meaning
- `engine/engine/workflows/flow.py`
  [P1] the wait stays inside the run's workflow: the `answer` Update with its validator, the wait loop, both continue-as-new safe points with `moving` and the carried locals, `ending` set before every drain of handlers, `placed` reset after a person's wait, a coalesced flow's hand-off of a waiting run to its own workflow; [P2] `FactoryWait` and the current details at every wait (`_wait_for_person` and `_until`), the wait in the existing `status` Query; [P3] the reminder timer and its failure path
- `engine/engine/activities/flows.py`
  [P1] `flow_answer` (the one place an answer is checked and written; it returns the recorded answer when the wait already has one), `flow_adopt` (a start takes the run over under the run log's lock), `flow_wait` returns `WaitFacts` and only reads a wait that is already open; [P3] `flow_remind` (emits `run.late` for every run, writes the reminder to the run log, returns the next gap)
- `engine/engine/ops.py`
  [P1] `answer_flow` is one Update-with-Start call and returns the `Answered` the workflow gave; `adopt_waits` in `reconcile` starts a workflow for each run the run log shows waiting with none open; [P2] `ensure_namespace` registers the new attribute, and `reconcile` reports a `FactoryWait` with no wait in the run log; [P4] `move_upkeep` also tells open flow runs on an older build
- `engine/engine/attributes.py`
  [P2] `WAIT` (Keyword `FactoryWait`: what the run waits for, set only while it waits), in `KEYS`
- `plugins/factory/sfactory/runlog.py`
  [P3] `waits` (the one reader of the `waited` rows) also counts a person's wait at a human step, by step
- `plugins/factory/sfactory/board.py`
  [P2] `mark()` reads `flow.wait_of`, not its own test of a human step (task 780 builds this row; P2 only checks it)
- `plugins/factory/sfactory/flow.py`
  [P1] `answer_refusal` stays the one rule of what an answer may be and is asked by `flow_answer`; [P2] `wait_of(run)`, the one function that says whether a run waits and on what, and `WAIT_KINDS`, built from the person kinds, `runlog.HOLDS` and `build` (780 builds `wait_of`; P2 uses it)
- `runtime/factory_runtime/temporal/replay_check.py`
  [P1] a run that waits is now an open execution: the check reports, for each, that it waits and on which build, so a deploy that would strand one says so
- `engine/engine/api.py`
  [P2] the waiting read; [P3] the reminder settings named on the read that shows them and the action that changes them
- `plugins/factory/sfactory/config.py`
  [P3] `[waits] remind` and `[waits] remind_after_seconds` in `WRITABLE_FACTS` (empty: derived)
- `plugins/factory/sdlc/catalog.toml`
  [P3] declares `run.late` and its data (run, subject, step, attempt, reminded, waited)
- `docs/factory-toml.md`
  [P3] the `[waits]` section
- `docs/designs/engine.md`
  [P1] section 3 (one workflow per run, open across waits), section 6 (pinned, upgraded by continue-as-new)
- `docs/designs/safe-deploys.md`
  [P4] section 3: patch markers are the fallback for an open run on an old build only; the lifecycle gains "a run moves by continue-as-new"
- `engine/tests/test_flow_engine.py`
  [P1] the existing "waits for a person and goes on after the answer" scenario runs the new path, the answer-restarts-a-workflow cases go; [P1] [P4] a two-build fixture and the move by continue-as-new
- `engine/tests/test_upkeep.py`
  [P1] [P2] `reconcile` adopts a waiting run with no workflow and reports a `FactoryWait` with no wait
- `engine/tests/test_every_face.py`
  [P3] the reminder settings are held to every face
- `tests/test_runlog.py`
  [P3] `waits` by step, from rows with fixed times
- `tests/test_flow.py`
  [P2] [P3] `wait_of` for each kind, and the `tell-waiting` flow on `run.late` and `run.waiting`

Totals: 4 new, 20 modified, 0 deleted

## Key Decisions

- Why an open workflow? The engine already waits inside the workflow for the spend switch, a place and an event; a person's wait was the one exception and caused the 26 Dec failures. Temporal's approval pattern keeps the workflow open.
- Why pinned builds plus continue-as-new? The engine deploys several times a day; Temporal's versioning guide puts long sleeping workflows on pinned plus continue-as-new. It is in public preview; patching stays the fallback.
- Why keep the engine's retries, no step time limit and no Activity pause? Temporal's retry policy cannot count "the same cause twice", a step has no signal for its duration, and no person's hold of a running step exists.
- Why one central reader? Faces were each deciding whether a run waits, which is how `task show` said "running" while the inbox said nothing waited.

## Open Questions

- Adopt the preview upgrade-on-continue-as-new? Recommended: yes, with versions pinned.
- Activity pause for holding a running step? Recommended: not until someone asks.
- A desktop notification is the default way a person is told. Recommended: ship it; other channels are a department's own flow.
- A coalesced flow's waiting run moves to its own workflow (child with ABANDON). Recommended: yes.
- Creating the later tasks (reruns shown, metrics and alerts, schedule policy shown, 757 on the Update, removing the old answer path) needs a person's yes. Recommended: create them on approval, each blocked by this task.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
