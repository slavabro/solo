# Review: #781 — Flows built on Temporal's own primitives

**Design:** [design.md](design.md)

## What This Does

Decides, part by part, what the flow engine takes from Temporal and what it keeps, then builds the parts critical to the 26 Dec failures in one task. Revised after the person's review: the design now shows what Temporal gives against what we have, adds no mechanism of ours where Temporal has one, and removes three it had (a second take-over trigger, Update-with-Start, a migration-only start path).

- A run keeps one Temporal workflow open from start to end, including while it waits. An answer is a Temporal Update: refused at once with the rule's words, first answer wins, result returned after the run log shows it. An answer never starts a workflow.
- One list of every kind of run (twelve), the session executor's included: a session run has no Temporal workflow by design, so it keeps using the run log and the same answer rule; it shows how late it is but nobody is told.
- A wait reminds on a durable timer, each time after the same gap derived from past waits; a flow the factory ships tells the person. How long runs wait and whether an answer followed a reminder is read from the run log on every face.
- Runs that wait when this ships get a workflow from the engine's reconcile, which first shows exactly which runs on the real run store; the same code then repairs a lost workflow, so nothing needs removing later.
- Budgets (history size, timers, open workflows, answer speed, hooks) and reliability cases (a sleeping laptop, a deploy, a lagging build, duplicate answers, replay) each have a named test; no number is invented where Temporal or a baseline gives one.
- No read fails into a default: a run that cannot read what it needs waits or reports with the reason.
- The flow definition stays data read in activities, so a changed flow never touches what Temporal replays; "move to step Y" for tasks 695 and 757 is one later Update built on these pieces.
- Left for later, each with its reason: reruns shown, metrics and starter alerts, schedule policy shown, the move Update, removing old answer fields, dropping the build waiter folder.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `plugins/factory/sdlc/flows/tell-waiting.json`
  [P3] "Tell a person a run waits": the flow the factory ships to every project, on `run.waiting` and `run.late`, one script step that tells the person
- `plugins/factory/sdlc/blocks/notify.toml`
  [P3] a script block that runs `factory notify TITLE MESSAGE` (`hostos.notify`, a desktop notification on the engine's machine) with the event's run and question
- `engine/tests/test_flow_wait.py`
  [P1] [P2] [P3] the wait, answer, hand-off, reminder and `FactoryWait` behaviours on a time-skipping server with the real flow activities
- `engine/tests/test_flow_limits.py`
  [P1] [P3] the budgets and reliability cases: history size, timers, open workflows, Update latency, sleep, duplicate answers, a lagging build, no silent fallback
- `engine/tests/histories/flow-wait-answer.json`
  [P1] a recorded history of a run that waits, is answered and continues as new, replayed on every build
- `engine/tests/histories/flow-input-moved.json`
  [P1] the `FlowInput` a continue-as-new hands over, as this build writes it: every later build must still read it

## Modified Files

- `engine/engine/models.py`
  [P1] `AnswerInput` (with `run_id`; `who` required), `Answered`, `WaitFacts` (with `trouble`), `Carried` (one object each); `FlowInput` gains `carried`; `Trigger` gains `moved` (the same run in a new execution); `resume` keeps its meaning and is the one take-over
- `engine/engine/workflows/flow.py`
  [P1] the wait stays inside the run's workflow: the `answer` Update with its validator, the wait loop, both continue-as-new safe points with `moving` and the carried locals, `ending` set before every drain of handlers, `placed` reset after a person's wait, a coalesced flow's hand-off to the run's own workflow before the wait; [P2] `FactoryWait` and the current details at every wait (`_wait_for_person` and `_until`), the wait in the existing `status` Query; [P3] the reminder timer and its failure path
- `engine/engine/activities/flows.py`
  [P1] `flow_answer` (the one place an answer is checked and written; it returns the recorded answer when the wait already has one), `flow_resume` takes over any run and re-pins only a run that had ended, `flow_wait` returns `WaitFacts` and only reads a wait that is already open; [P3] `flow_remind` (emits `run.late` for every run, writes the reminder to the run log, returns the next gap)
- `engine/engine/ops.py`
  [P1] `answer_flow` is one Update on the run's open workflow and returns the `Answered` the workflow gave; `waits_without_workflow` (the one reader, behind both `keep_waits` in `reconcile` and the reconcile preview) and `keep_waits` start a `resume` workflow for each run the run log shows waiting with none open; [P2] `ensure_namespace` registers the new attribute, and `reconcile` reports a `FactoryWait` with no wait in the run log; [P4] `move_upkeep` also tells open flow runs on an older build, at every reconcile
- `engine/engine/attributes.py`
  [P2] `WAIT` (Keyword `FactoryWait`: what the run waits for, set only while it waits), in `KEYS`
- `plugins/factory/sfactory/runlog.py`
  [P3] `waits` (the one reader of the `waited` rows) also counts a person's wait at a human step, by step; `late` (is this wait longer than the gap its past waits give) and `wait_report` (how long runs wait, how many reminders, whether an answer followed one), read by every face for both executors
- `plugins/factory/sfactory/board.py`
  [P2] `mark()` reads `flow.wait_of`, not its own test of a human step (task 780 builds this row; P2 only checks it)
- `plugins/factory/sfactory/flow.py`
  [P1] `answer_refusal` stays the one rule of what an answer may be and is asked by `flow_answer` and by the session's `flow.answer`; [P2] `wait_of(run)`, the one function that says whether a run waits and on what, and `WAIT_KINDS`, built from the person kinds, `runlog.HOLDS` and `build` (780 builds `wait_of`; P2 uses it)
- `engine/engine/api.py`
  [P1] the `reconcile` action carries a preview of what it would start; [P2] the waiting read; [P3] the reminder settings named on the read that shows them and the action that changes them, and the `waits` read of `runlog.wait_report`
- `plugins/factory/sfactory/config.py`
  [P3] `[waits] remind` and `[waits] remind_after_seconds` in `WRITABLE_FACTS` (empty: derived)
- `plugins/factory/sdlc/catalog.toml`
  [P3] declares `run.late` and its data (run, subject, step, attempt, reminded, waited)
- `docs/factory-toml.md`
  [P3] the `[waits]` section
- `docs/factory-sdlc.md`
  [P3] "Where a run executes": a wait is still one record in both executors, and "a wait has no deadline" becomes "an engine run reminds, a session run only shows how late it is"
- `docs/designs/engine.md`
  [P1] section 3 (one workflow per run, open across waits), section 6 (pinned, upgraded by continue-as-new)
- `docs/designs/safe-deploys.md`
  [P4] section 3: patch markers are the fallback for an open run on an old build only; the lifecycle gains "a run moves by continue-as-new"
- `engine/tests/test_flow_engine.py`
  [P1] the existing "waits for a person and goes on after the answer" scenario runs the new path, the answer-restarts-a-workflow cases go; [P1] [P4] a two-build fixture and the move by continue-as-new
- `engine/tests/test_upkeep.py`
  [P1] [P2] `reconcile` starts a workflow for a waiting run with none, previews it first, and reports a `FactoryWait` with no wait
- `engine/tests/test_every_face.py`
  [P3] the reminder settings and the `waits` read are held to every face
- `tests/test_runlog.py`
  [P3] `waits` by step, `late` and `wait_report`, from rows with fixed times
- `tests/test_flow.py`
  [P2] [P3] `wait_of` for each kind, the `tell-waiting` flow on `run.late` and `run.waiting`, and a hook-time read that needs no Temporal

Totals: 6 new, 20 modified, 0 deleted

## Key Decisions

- Why an open workflow? The engine already waits inside the workflow for the spend switch, a place and an event; a person's wait was the one exception and caused the 26 Dec failures. Temporal's approval pattern keeps the workflow open.
- Why a plain Update and not Update-with-Start? An answer that can start a workflow can start a run that already ended; one writer of workflows for waiting runs is simpler.
- Why a lost signal does not strand a run: the move to new code is repeated at every reconcile, and a run stays answerable on its own build until it moves.
- Why keep the engine's retries, no step time limit and no Activity pause? Temporal's retry policy cannot count "the same cause twice", a step has no signal for its duration, and no person's hold of a running step exists.
- Why one central reader? Faces were each deciding whether a run waits, which is how  said "running" while the inbox said nothing waited.

## Open Questions

- Adopt the preview upgrade-on-continue-as-new? Recommended: yes, with versions pinned.
- Activity pause for holding a running step? Recommended: not until someone asks.
- A desktop notification is the default way a person is told. Recommended: ship it; other channels are a department's own flow.
- A coalesced flow's waiting run moves to its own workflow before it waits. Recommended: yes.
- A session run's wait is shown late but nobody is told. Recommended: leave it so.
- Creating the later tasks (L1 to L6) needs a person's yes. Recommended: create them on approval, each blocked by this task.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
