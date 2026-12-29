# #789: Build 781: runs wait open in Temporal, answers as Updates, child workflows, Activity pause, one wait mechanism for every subject, all runs in the engine

**Design:** approved

## Description

On 26 Dec a run asked a question, nobody was told, Temporal said "Completed" while the run waited, and each answer started a
new workflow. Task 781 designed the fix (its [design](../781-flows-built-on-temporal-s-own-primitives-waits-answers-timer/design.md),
approved) and this task builds it, with the principal's answers of 27 Dec: a run keeps one open workflow across its waits
(P1) and shows in Temporal's tools (P2), lateness runs on a durable timer (P3), open runs follow a deploy (P4); a person
pauses and unpauses a running step with Temporal's Activity pause on every face; a run that waits hands itself to its own
child workflow where Temporal's practice says so; one wait mechanism serves every subject (task, environment, project,
support case, any later one); every run, including one a session starts, runs in the engine; and the old answer path and
the build-waiter folder are removed, so one mechanism is left and an open run that cannot move is never silent.

**How to read this design.** 781's design is the approved base for P1 to P4 and keeps its sections, its code examples
(models, `FlowWorkflow` answer, wait and move, `flow_resume`, `answer_flow`, `keep_waits`, `FactoryWait`), its budgets
and its reliability cases. It is not copied here (one owner per fact). This file says, in section "What changes from 781",
what holds as written, what is amended and what is dropped, and then specifies in full everything new. Where 781's text
says `flow.wait_of`, read the function section "One reader of every wait" builds.

## Files to Create/Modify

Every file the build changes, once. `[P1]` to `[P4]` are 781's parts; `[G]` the generic wait, `[C]` child workflows, `[A]`
Activity pause, `[S]` runs in the engine (the session executor leaves), `[L5]` and `[L6]` the folded items, `[H]` the
open-workflow health, `[V]` the version pins. The rule files (flows, blocks) and the tests that only follow `[S]` are
listed last, one row each. Rules files this change touches: the factory's flows and blocks under `plugins/factory/sdlc/`
(each loses its `runs_in` line; no grant is added), `plugins/factory/skills/run/SKILL.md` (the skill is rewritten for `[S]`),
`plugins/factory/hooks/hooks.json` (the guard's gate loses the `driven/` folder) and no other (`.factory.toml` and `.factory/` are not changed).

| # | File | Action | Description |
|---|---|---|---|
| 1 | `engine/engine/models.py` | Modify | [P1] `AnswerInput`, `Answered`, `WaitFacts`, `Carried`, `FlowInput.carried`, trigger `moved`; [G] `WaitFacts` for every subject; [L6] `Carried.first_id` (the id a start held behind the repo first had); [A] `PauseNote`; [S] `Settling`, `SettledInput`; [L5] the trigger `answer` and the fields `answer_step`, `answer`, `answer_note` leave `FlowInput` |
| 2 | `engine/engine/workflows/flow.py` | Modify | [P1] [P2] [P3] 781's wait, `answer` Update, moves by continue-as-new, `FactoryWait`; [G] every wait kind sets `FactoryWait`; [C] the hand-off child; [A] `STEP_ACTIVITIES`, `PAUSABLE`, `is_lost`, the `step_paused`/`step_unpaused` Signals (a paused step sets `FactoryWait` `paused` and opens 781's reminder); [S] the `settled` Update; [L6] a start behind the repo hands its wait to the `build-wait/<key>` workflow, which waits in `_until` with `FactoryWait` `build` and no folder; [L5] the answer trigger branch goes |
| 3 | `engine/engine/activities/flows.py` | Modify | [P1] `flow_answer`, `flow_resume` (also takes a session run over), `flow_wait` (`WaitFacts`); [P3] `flow_remind`; [G] `_freed` tells every subject, not only a task; [A] `flow_exec`'s guard and paused exit; `flow_end` clears a pause fact of the step it ends; [L6] `flow_start` records no waiter: a start behind the repo starts `build-wait/<key>` with `USE_EXISTING` |
| 4 | `engine/engine/activities/agent.py` | Modify | [A] a cancel whose `cancellation_details().paused` is true stops the session cleanly, beats once with the paused mark, records the pause fact `paused`, signals `step_paused` and raises the retryable `Paused` error; the retry that follows reads the mark from its heartbeat details and resumes the step's own session |
| 4 | `engine/engine/activities/steppause.py` | Create | [A] Departure (review of the build): the pause guard (`after_pause`), the pause test (`paused`), the paused exit (`stop_for_pause`) and `lost` are shared by both step activities, so they live here and not in `agent.py`; its pause ends the attempt with the new `engine.paused` ending (no failure class), in `endings.toml` and the runtime's byte-identical copy |
| 5 | `engine/engine/ops.py` | Modify | [P1] `answer_flow` is one Update; `runs_without_workflow`, `keep_waits`; [P2] reconcile checks `FactoryWait` and the pause fact against Temporal; [P4] [L6] `move_upkeep` also moves flow and support runs (every Running workflow whose build is not current), at every reconcile; [A] `pause_run`, `unpause_run`, `pause_preview`; [S] `watch_run`; the flow editor's Runs-in field and its change, `FlowView.engine`, `runs_in_own`, `default_runs_in` and the block palette's `runs_in` filter go; [H] `stuck_runs` by visibility queries; [L6] `build_waiters`; `set_current` no longer tells a folder |
| 6 | `engine/engine/behind.py` | Delete | [L6] the build-waiter folder (`state/builds/waiting`) and its lock: a run waiting for the build is found by `FactoryWait` |
| 7 | `engine/engine/attributes.py` | Modify | [P2] `WAIT` (`FactoryWait`) in `KEYS` |
| 8 | `engine/engine/health.py` | Modify | [H] part `runs`: an open run that cannot move (a failing workflow task, a pinned build with no poller) is `degraded`, naming each run and why |
| 9 | `engine/engine/api.py` | Modify | [P1] the `reconcile` preview; [P2] the waiting read; [P3] the `waits` read and the `[waits]` settings named on it; [A] actions `flow-pause` and `flow-unpause`; [S] the `flow-watch` read (scope read, answers `still` at the liveness bound); [H] the health read carries `runs` and the stuck list |
| 10 | `engine/engine/cli.py` | Modify | [A] `factory engine flow pause RUN` and `factory engine flow unpause RUN`; [S] `factory engine flow watch RUN` (asks again on `still`); [P1] the reconcile preview prints; the inbox no longer says "answer it in a session" |
| 11 | `engine/engine/desk/pages.py` | Modify | [A] the run page's Pause (with its optional note) and Unpause (forms of the two actions, a word beside any colour), the refusal when no step runs, the board's paused mark; [G] the waiting read; [H] the engine page's table of runs that cannot move; [S] "Ran in" lists engine only for new runs |
| 12 | `engine/engine/desk/samples.py` | Modify | [A] [H] the `run` sample shows a running run (Pause and its note), a pausing and a paused run (Unpause, the paused word) and the refusal; the `inbox` sample a paused run's item; the `engine` sample the health with two stuck runs, so the looks at `/sample/run` and `/engine` see them |
| 13 | `engine/engine/desk/server.py` | Modify | [A] the two actions' forms go through the table; [S] the stop check no longer asks the executor; a read with `still` (a long poll) answers it at the liveness bound instead of 504 |
| 14 | `engine/engine/desk/inbox_pages.py` | Modify | [S] the three "answer it in a session" branches go: every wait is answered on the Desk; [G] an item per kind: a decision offers its answer form, `paused` offers who, why, since when and Unpause, a hold says what it waits for and offers no action |
| 15 | `engine/engine/desk/overview.py` | Modify | [S] the failed-run list no longer filters on the executor |
| 16 | `engine/engine/discuss.py` | Modify | [S] no executor check |
| 17 | `engine/engine/support/service.py` | Modify | [S] no executor filter |
| 18 | `engine/engine/support/adapters.py` | Modify | [S] no executor filter |
| 19 | `plugins/factory/sfactory/flow.py` | Modify | [G] `wait_of` (every kind, any subject, `unread` when it cannot be read; takes over the body of `brief._wait_of`), `WaitOf`, `WAIT_KINDS`; [P1] `answer_refusal` asked by `flow_answer`; [S] `session_next`, `block`, the session branches of `begin`/`end`/`answer` and `inside_step` use go; `flow.answer` stays the one writer; [A] `paused` is a kind (`pausing` and `paused` in its sentence) |
| 20 | `plugins/factory/sfactory/runlog.py` | Modify | [P3] `waits` by step, `late`, `wait_report`; [A] `pause`, `paused`, `unpause` (the pause fact, a projection of Temporal's, keyed by step and activity, written as a check-and-write under `BEGIN IMMEDIATE`); [G] `wait_of(held, data)` is renamed `event_wait` (the name is `flow.wait_of`'s); `why` asks `flow.wait_of`; [S] `start` takes no executor (always the engine), `drive`, `driven`, `driven_dir` go |
| 21 | `plugins/factory/sfactory/brief.py` | Modify | [G] `_wait_of` goes into `flow.wait_of`; `waits` and `waiting_runs` call `flow.wait_of`; the inbox item names the kind and offers what the kind offers (`command_for`, one table both inboxes read); [S] the printed answer command is the engine's (`answer_command`, which `watch_run` returns too) |
| 22 | `plugins/factory/sfactory/starts.py` | Modify | [S] `START_COMMANDS`, `allowed`, `refusal` and the executor argument go: one place a run begins |
| 23 | `plugins/factory/sfactory/sdlc.py` | Modify | [S] `factory sdlc run` keeps `status` and `outputs` (run log reads that work with the engine off); `start`, `next`, `answer`, `stop` and `begin`, `end`, `exec` of a session go (the engine's commands are the one spelling: `factory engine flow run`, `watch`, `answer`, `stop`); `KNOWN_EXECUTORS` and `runs_in` leave the flow and block schema, and `check` warns of a `runs_in` line with its reason, and the loader ignores it |
| 24 | `plugins/factory/sfactory/config.py` | Modify | [P3] `[waits] remind`, `[waits] remind_after_seconds` in `WRITABLE_FACTS`; [S] `[sdlc] runs_in` goes |
| 25 | `plugins/factory/sfactory/settingskinds.py` | Modify | [S] the `executors` kind goes (nothing left to set) |
| 26 | `plugins/factory/sfactory/bindings.py` | Modify | [S] no `runs_in` in a binding's facts |
| 27 | `plugins/factory/sfactory/cli.py` | Modify | [G] [S] `factory inbox` prints the wait's kind and what the kind offers (the engine's answer command, or `factory engine flow unpause RUN`); no "a session" wording |
| 28 | `plugins/factory/sfactory/doctor.py` | Modify | [S] the doctor's scratch run begins through the one start |
| 29 | `plugins/factory/sfactory/guard.py` | Modify | [S] the hook that fenced a chat driving a session run goes (`runlog.driven`); a run's agent is fenced by the engine's settings |
| 30 | `plugins/factory/sfactory/runner.py` | Modify | [S] its docstring and allow-list name the engine's answer command only |
| 31 | `plugins/factory/sfactory/delivery.py` | Modify | [S] the hint names `factory engine flow run` only |
| 32 | `plugins/factory/sfactory/outputs.py` | Modify | [S] its docstring: one executor |
| 33 | `plugins/factory/sdlc/catalog.toml` | Modify | [P3] declares `run.late` and its data (run, target, subject, flow, step, attempt, reminded, waited); [G] `run.waiting` and `run.ended` say "a run" (any subject) and carry `target` and `subject` |
| 34 | `plugins/factory/skills/run/SKILL.md` | Modify | [S] the skill starts the run with `factory engine flow run`, watches it with `factory engine flow watch`, asks the principal at each wait and answers with the command the watch returns; no conversation or subagent step kind |
| 35 | `docs/factory-toml.md` | Modify | [P3] the `[waits]` section; [S] `[sdlc] runs_in` goes |
| 36 | `docs/factory-sdlc.md` | Modify | "Where a run executes" becomes "Where a run executes: the engine"; one wait mechanism; pause; `runs_in` goes; `factory sdlc run start` and its siblings give way to the engine's commands |
| 37 | `docs/designs/engine.md` | Modify | [P1] section 3 (one workflow per run, open across waits), section 6 (pinned, upgraded by continue-as-new); [S] the session executor leaves |
| 38 | `docs/designs/safe-deploys.md` | Modify | [P4] section 3: patch markers are the fallback for an open run on an old build only |
| 39 | `engine/tests/test_flow_wait.py` | Create | [P1] [P2] [P3] [G] [C] [A] the wait, answer, hand-off, reminder, pause and `FactoryWait` behaviours on a time-skipping server with the real flow activities |
| 40 | `engine/tests/test_flow_limits.py` | Create | [P1] [P3] budgets and reliability cases (781's tests 15 to 21) |
| 41 | `engine/tests/test_session_in_engine.py` | Create | [S] a session's start, watch, answer and stop through the engine; the migration preview of open session runs |
| 42 | `engine/tests/test_run_health.py` | Create | [H] the `runs` health part: a failing workflow task, a build with open runs and no poller |
| 43 | `engine/tests/test_pins.py` | Create | [V] the SDK and server versions are pinned exactly (lock file, compose images) |
| 44 | `engine/tests/histories/flow-wait-answer.json` | Create | [P1] a recorded history of a run that waits, is answered and continues as new |
| 45 | `engine/tests/histories/flow-input-moved.json` | Create | [P1] the `FlowInput` a continue-as-new hands over, as this build writes it |
| 46 | `engine/tests/test_flow_engine.py` | Modify | [P1] [P4] [L5] [L6] the wait scenario on the new path; the two-build fixture; the answer-restarts-a-workflow and the build-waiter-folder cases go; `test_a_history_recorded_before_images_replays_and_its_start_carries_none` stops replaying `flow-417.json` on the new definition and asserts its start input decodes into the new `FlowInput` (test 34) |
| 47 | `engine/tests/test_behind.py` | Delete | [L6] it tests the folder |
| 48 | `engine/tests/test_upkeep.py` | Modify | [P1] [P2] [H] reconcile starts a workflow for a waiting run, previews it first, reports a `FactoryWait` with no wait |
| 49 | `engine/tests/test_every_face.py` | Modify | [P3] the `[waits]` settings and the `waits` read are held to every face |
| 50 | `tests/test_runlog.py` | Modify | [P3] `waits` by step, `late`, `wait_report`; [A] the pause fact: written once, keyed by step, unreadable told apart from absent; [S] `start` has no executor |
| 51 | `tests/test_flow.py` | Modify | [G] `wait_of` for each kind and every subject, its precedence, `unread`, the paused mark on every face; a hook-time read needing no Temporal; `flow.answer` with the engine off is gone with the session driver |
| 52 | `plugins/factory/sdlc/blocks/add-to-file.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 53 | `plugins/factory/sdlc/blocks/approve.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 54 | `plugins/factory/sdlc/blocks/changed-since.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 55 | `plugins/factory/sdlc/blocks/check-commands.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 56 | `plugins/factory/sdlc/blocks/check-doc.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 57 | `plugins/factory/sdlc/blocks/check-flows.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 58 | `plugins/factory/sdlc/blocks/check-look.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 59 | `plugins/factory/sdlc/blocks/check-sandbox.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 60 | `plugins/factory/sdlc/blocks/ci-checks.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 61 | `plugins/factory/sdlc/blocks/complete-feature.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 62 | `plugins/factory/sdlc/blocks/deprecations.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 63 | `plugins/factory/sdlc/blocks/design-brief.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 64 | `plugins/factory/sdlc/blocks/design-task.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 65 | `plugins/factory/sdlc/blocks/design-unasked.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 66 | `plugins/factory/sdlc/blocks/dispatch-look.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 67 | `plugins/factory/sdlc/blocks/dispatch-start.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 68 | `plugins/factory/sdlc/blocks/draft-task.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 69 | `plugins/factory/sdlc/blocks/efficiency-patterns.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 70 | `plugins/factory/sdlc/blocks/efficiency.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 71 | `plugins/factory/sdlc/blocks/emit.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 72 | `plugins/factory/sdlc/blocks/fill-template.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 73 | `plugins/factory/sdlc/blocks/flow-apply.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 74 | `plugins/factory/sdlc/blocks/flow.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 75 | `plugins/factory/sdlc/blocks/health-report.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 76 | `plugins/factory/sdlc/blocks/implement-feature.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 77 | `plugins/factory/sdlc/blocks/landed.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 78 | `plugins/factory/sdlc/blocks/lane-look.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 79 | `plugins/factory/sdlc/blocks/lane.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 80 | `plugins/factory/sdlc/blocks/look-plan.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 81 | `plugins/factory/sdlc/blocks/look.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 82 | `plugins/factory/sdlc/blocks/machine.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 83 | `plugins/factory/sdlc/blocks/merge-brief.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 84 | `plugins/factory/sdlc/blocks/open-pr.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 85 | `plugins/factory/sdlc/blocks/probe-sandbox.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 86 | `plugins/factory/sdlc/blocks/production-facts.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 87 | `plugins/factory/sdlc/blocks/production-pause.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 88 | `plugins/factory/sdlc/blocks/production-request.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 89 | `plugins/factory/sdlc/blocks/production-resume.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 90 | `plugins/factory/sdlc/blocks/publish-release.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 91 | `plugins/factory/sdlc/blocks/queue.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 92 | `plugins/factory/sdlc/blocks/quick-change.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 93 | `plugins/factory/sdlc/blocks/report.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 94 | `plugins/factory/sdlc/blocks/review-bar.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 95 | `plugins/factory/sdlc/blocks/review-code.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 96 | `plugins/factory/sdlc/blocks/review-design.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 97 | `plugins/factory/sdlc/blocks/scope.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 98 | `plugins/factory/sdlc/blocks/settings-change.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 99 | `plugins/factory/sdlc/blocks/skillcheck.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 100 | `plugins/factory/sdlc/blocks/skills-inventory.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 101 | `plugins/factory/sdlc/blocks/skills-review.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 102 | `plugins/factory/sdlc/blocks/specs.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 103 | `plugins/factory/sdlc/blocks/support-answer.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 104 | `plugins/factory/sdlc/blocks/support-close.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 105 | `plugins/factory/sdlc/blocks/support-diagnose.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 106 | `plugins/factory/sdlc/blocks/support-escalate.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 107 | `plugins/factory/sdlc/blocks/support-file.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 108 | `plugins/factory/sdlc/blocks/support-mend.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 109 | `plugins/factory/sdlc/blocks/support-merge.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 110 | `plugins/factory/sdlc/blocks/support-open.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 111 | `plugins/factory/sdlc/blocks/support-push.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 112 | `plugins/factory/sdlc/blocks/support-resolve.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 113 | `plugins/factory/sdlc/blocks/support-route.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 114 | `plugins/factory/sdlc/blocks/support-triage.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 115 | `plugins/factory/sdlc/blocks/sync-docs.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 116 | `plugins/factory/sdlc/blocks/task-apply.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 117 | `plugins/factory/sdlc/blocks/task-check-draft.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 118 | `plugins/factory/sdlc/blocks/task-context.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 119 | `plugins/factory/sdlc/blocks/task-create-draft.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 120 | `plugins/factory/sdlc/blocks/task-file.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 121 | `plugins/factory/sdlc/blocks/task-move-check.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 122 | `plugins/factory/sdlc/blocks/task-move.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 123 | `plugins/factory/sdlc/blocks/task-start.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 124 | `plugins/factory/sdlc/blocks/tasks.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 125 | `plugins/factory/sdlc/blocks/tiers.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 126 | `plugins/factory/sdlc/blocks/triage-tasks.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 127 | `plugins/factory/sdlc/blocks/unasked.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 128 | `plugins/factory/sdlc/blocks/upgrade-plan.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 129 | `plugins/factory/sdlc/blocks/upgrade.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 130 | `plugins/factory/sdlc/blocks/verify.toml` | Modify | its `runs_in` line goes (one executor) [S] |
| 131 | `plugins/factory/sdlc/flows/deprecation-check.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 132 | `plugins/factory/sdlc/flows/dispatch.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 133 | `plugins/factory/sdlc/flows/doctor.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 134 | `plugins/factory/sdlc/flows/feature-delivery.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 135 | `plugins/factory/sdlc/flows/flow-apply.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 136 | `plugins/factory/sdlc/flows/incident.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 137 | `plugins/factory/sdlc/flows/landing.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 138 | `plugins/factory/sdlc/flows/move-tasks.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 139 | `plugins/factory/sdlc/flows/quick-change.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 140 | `plugins/factory/sdlc/flows/settings-change.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 141 | `plugins/factory/sdlc/flows/support-close.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 142 | `plugins/factory/sdlc/flows/support-diagnose.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 143 | `plugins/factory/sdlc/flows/support-sync.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 144 | `plugins/factory/sdlc/flows/support.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 145 | `plugins/factory/sdlc/flows/task-apply.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 146 | `plugins/factory/sdlc/flows/task-intake.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 147 | `plugins/factory/sdlc/flows/test-suite.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 148 | `plugins/factory/sdlc/processes/architecture-doc.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 149 | `plugins/factory/sdlc/processes/efficiency.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 150 | `plugins/factory/sdlc/processes/release-notes.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 151 | `plugins/factory/sdlc/processes/skills-review.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 152 | `plugins/factory/sdlc/processes/upgrade.json` | Modify | its `runs_in` line goes (one executor) [S] |
| 153 | `engine/tests/repo_fixture.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 154 | `engine/tests/test_actions.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 155 | `engine/tests/test_api.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S]; [A] `flow-pause` and `flow-unpause` are actions of the one table; [S] `flow-watch` is a read that answers `still` at the bound (test 30, 32) |
| 156 | `engine/tests/test_backlog_engine.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 157 | `engine/tests/test_config_live.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 158 | `engine/tests/test_desk.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S]; [A] `pages.ACTIONS` offers Pause and Unpause on the run page (test 30) |
| 159 | `engine/tests/test_desk_design.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 160 | `engine/tests/test_desk_links.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 161 | `engine/tests/test_discuss.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 162 | `engine/tests/test_flow_desk.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 163 | `engine/tests/test_flows_desk.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 164 | `engine/tests/test_ops.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 165 | `engine/tests/test_production.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 166 | `engine/tests/test_production_flows.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 167 | `engine/tests/test_script_step.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 168 | `engine/tests/test_support.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S]; [L6] a support signal held behind the repo waits with `FactoryWait` `build` and goes on after a deploy; `OpenRuns.test_a_run_begun_before_support_goes_on_under_this_code` stops replaying `flow-417.json` on the new definition (test 34) |
| 169 | `tests/test_bindings.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 170 | `tests/test_block_facts.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 171 | `tests/test_brief.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 172 | `tests/test_callflow.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 173 | `tests/test_ci_suites.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 174 | `tests/test_configbranch.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 175 | `tests/test_delivery.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 176 | `tests/test_delivery_flow.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 177 | `tests/test_designscope.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 178 | `tests/test_doctor.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 179 | `tests/test_flow_causes.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 180 | `tests/test_flowlib.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 181 | `tests/test_inputs.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 182 | `tests/test_lane.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 183 | `tests/test_machine.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 184 | `tests/test_one_end.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 185 | `tests/test_outputs.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 186 | `tests/test_production_flows.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 187 | `tests/test_reentry.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 188 | `tests/test_report_steps.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 189 | `tests/test_reports.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 190 | `tests/test_ruler.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 191 | `tests/test_script_outcomes.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 192 | `tests/test_sdlc.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S]; a flow and a block with `runs_in` load with the key ignored and `check` warns with the reason, and a `session` executor on a new run is refused |
| 193 | `tests/test_settings_kinds.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 194 | `tests/test_sfactory.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 195 | `tests/test_starts.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 196 | `tests/test_step_waits.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 197 | `tests/test_suite_flows.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 198 | `tests/test_support.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 199 | `tests/test_targets.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 200 | `.factory/practices/workflows.md` | Delete | [A] [P3] removed from the checkout (an earlier build created it): since task 867 the project's `.factory/` lives on the config branch, so a file here is never read (`sdlc check` warns); the two standing waivers ("Standing waivers" below) are set there by the person at the merge, through the practice action |
| 200 | `tests/test_waits.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 201 | `engine/engine/activities/support.py` | Modify | [L6] `support_take` no longer calls `behind.wait` or `behind.went_on`: a signal held behind the repo waits in its own workflow |
| 202 | `engine/engine/workflows/support.py` | Modify | [L6] its wait for the build after `BEHIND` sets `FactoryWait` `build`; `move_upkeep` wakes it with `build_current`, as it wakes a flow run |
| 203 | `engine/engine/schedules.py` | Modify | [S] the engine-start check (`starts.allowed`) goes |
| 204 | `plugins/factory/hooks/hooks.json` | Modify | [S] the guard hook's gate checks `FACTORY_RUN` only: the `driven/` folder it named goes |
| 205 | `engine/engine/worker.py` | Modify | [A] the step-error interceptor beside `Liveness`: every exception of the two step activities but `Paused` is raised again as a non-retryable error that keeps its type and message |
| 206 | `.factory.toml` | Modify | [V] the worktree setup also provisions the engine's tests' dev server at the engine's pin: `&& (cd engine && ../.venv/bin/python -m tests.devserver provision)` after the kit's `binaries provision` (build 17; see Open Questions) |

## Technical Design

### What changes from 781

780 landed `flow.waiting` and `brief.wait_marks` (the reader of a person's decision, human step or agent question), not
`flow.wait_of`. This task builds `wait_of` on them (section "One reader of every wait").

| 781 part | Here |
|---|---|
| D1 open wait, B2 (pinned, upgrade on continue-as-new, woken by `build_current`), the coalesced hand-off | as written; the hand-off is the first of the child workflows of section "Child workflows" |
| D2 answers (Update with validator, `flow_answer` idempotent on the wait, `ops.answer_flow` never starts a workflow) | as written, and `ops.answer_flow` no longer refuses a run "in a developer's session" |
| D3 one owner per fact, `FactoryWait`, `reconcile` and `keep_waits`, previewed | as written; `keep_waits` also takes over open runs of the old session executor (section "Runs in the engine"), and `reconcile` also repairs the pause mark (section "Activity pause") |
| D4 reminders on a durable timer, derived gap, `[waits]`, `wait_report`, `late` | as written, and a standing pause is reminded the same way. Dropped: the flow `tell-waiting` and the block `notify`. `run.late` stays an event any flow may listen to |
| D5 retries | as written |
| D6 liveness; "Activity pause: not adopted" | the pause row is reversed: section "Activity pause" |
| D7 schedules, D8 monitoring | unchanged; of L2 only the guard of open workflows is built (section "Open runs that cannot move") |
| D9 757 and 695 on one `move_to` Update (L4) | not built; task 757 stays open, blocked by this task |
| D10 migration, budgets, reliability, "a run that cannot read what it needs stops visibly" | as written, plus the open session runs, and the preview's output is kept (section "Migration") |
| L5 old answer path; L6 build-waiter folder | built here (section "One mechanism left") |
| 781's tests 1 to 9, 11 to 13, 15 to 19, 21, 22, 24, 25 and its code examples | as written |
| 781's test 10 (a wait for the build sets `FactoryWait` from `wait_of`) | amended: the build is a kind of the workflow only, so the case asserts `FactoryWait = build` and the current details set by `_until`'s kind on the `build-wait/<key>` workflow, and that `wait_of` returns None for that start (no run exists yet) |
| 781's test 14 (every face shows what `wait_of` returns) | amended: held for every kind, `paused` and `unread` included, on runs on a task, an environment and a project |
| 781's test 20 (Update latency against a bare workflow) | amended: no wall-clock comparison decides it. It asserts from the two recorded histories that the Update path adds no workflow execution and no more activities or workflow tasks than the bare path; the timings are printed as a measure only |
| 781's test 23 (`tell-waiting`) | gone with the flow |
| 781's test 26 (a session run waits and is answered with the engine off) | gone with the session executor; tests 32 and 33 take its place |

### One reader of every wait [G]

Today a wait is read in four places that disagree: `flow.waiting` (a person), `brief._wait_of` (a person, from the kept
brief, with an `unread` state), `runlog.wait_of` (a script step's event) and `holds_words` (spend, place).
`flow.wait_of(run, resolve=None)` becomes the one function that says whether a run waits, on what, since when and what it
asks, for any run whatever its subject: it never reads `run.target`. It takes over the body of `brief._wait_of` (the open
step's kept brief first, then the merged flow through `resolve`, else the run's own checkout) and keeps its contract: a run
whose wait cannot be read is listed as `unread` with the reason, never hidden. `brief.waits`, `brief.waiting_runs` and
`runlog.why` call it, and `brief._wait_of` goes; `runlog.wait_of(held, data)` is renamed `runlog.event_wait`, so one name
means one thing. Where 781's text says `flow.wait_of(project, run)`, read this signature.

The kinds are `WAIT_KINDS`: `person`, `agent-question`, the keys of `runlog.HOLDS`, and `paused` (a person's pause, section
"Activity pause"); `unread` is the reader's answer when it cannot tell, never a kind a workflow carries. The precedence is
fixed and tested (test 41): a pause of the open step wins (a person holds the run), then a person's decision or an agent's
question, then a hold; an agent step whose session works on past its budget (`working`) is no wait. The build is a kind
of the workflow only: a start held behind the repo has no run yet, so its record is the workflow itself (`FactoryWait`
`build`), never a run-log row. The workflow's `FactoryWait`, its current details and its `status` Query, the board,
`task show`, the inbox, the Desk and the API all show what `wait_of` returns (781's test 14 as amended).

What a face offers follows the kind, from one table in `brief` that the CLI's inbox and the Desk's inbox page both read:

| Kind | The inbox item shows | It offers |
|---|---|---|
| `person`, `agent-question` | the step, the question, since when | the answer form; the command `brief.answer_command` prints |
| `paused` | who paused it, why, since when; "pausing" until the step has stopped | Unpause (the Desk form of `flow-unpause`; `factory engine flow unpause RUN`) |
| a hold (`runlog.HOLDS`) | what it waits for, in `holds_words`' sentence | nothing: the run goes on by itself |
| `unread` | that the wait could not be read, and why | nothing; the reason names what to mend |

The announcement is generic the same way: `_freed` (`activities/flows.py`) emits `run.waiting` and `run.ended` for every
run, whatever its subject (today it returns early unless `run.target` is a task), with data `run`, `target`, `subject`,
`flow`, `step` and `result` (the old `task` key is replaced by `target` and `subject`; nothing reads it). Nobody is told
by default: no shipped flow listens to `run.late`, and `dispatch` keeps listening to `run.waiting` and `run.ended`.
A waiting or late run is shown, never pushed: the Desk's Inbox and Waiting for you, the API's waiting read, the CLI's
inbox and `task show` (all from `wait_of`), and "late" from `runlog.late`.

### Child workflows [C]

Temporal's practice ([child workflows](https://docs.temporal.io/develop/python/child-workflows): a parent starts a child
for work that outlives or is independent of it, `ParentClosePolicy.ABANDON`; `REQUEST_CANCEL` for work the parent
waits on; a fixed child id) is applied wherever a flow starts work that has a life of its own. Each site audited:

| Site | Decision | Why |
|---|---|---|
| A coalesced flow's run that reaches a person (`flow/<repo>/<process>/one` holds the flow's next pass) | child `<prefix>/<run>`, trigger `resume`, `ABANDON`, id fixed per run | independent work: the flow's id stays free (781 D1; the pattern of `vault_folder_sync_workflow.py:143` in FamilyOffice) |
| A start that finds the repo ahead of this build (section "One mechanism left", L6) | child `build-wait/<key>`, `ABANDON`, id fixed per piece of work; "already started" is a join | the wait outlives the start that found it, and the fixed id makes two starts one waiter |
| A flow step that runs a child workflow (`runtime/factory_runtime/process/steps.py`) | unchanged: it already names `parent_close_policy` (`abandon`, `terminate`, `request_cancel`) | the runtime supports it; no engine flow uses it |
| A run started by an event or schedule of another flow (`emit`, `flow_start`) | stays a workflow of its own, started by an activity with a deduplicating id | the starter has many listeners across projects and does not decide the start; a child would tie a run's history and life to a parent it does not need. Independent by design, and the id keeps it once |
| A run's cleanup after its end (`deliver_report`, `remove_worktree`) | stays activities | short, idempotent effects |
| A run that waits for a run place, the spend switch or an event | stays a wait inside its own workflow | state of one run, no separate work |

Rule for the next flow: work that must live on without its starter is a child with `ABANDON`; work the starter waits on is
a child with `REQUEST_CANCEL`; short effects are activities. Tests 31 and 35 hold the first two rows.

### Activity pause [A]

A person pauses a running step and unpauses it on every face. The mechanism is Temporal's: `PauseActivity` and
`UnpauseActivity` on the step's pending activity, and in the activity `cancellation_details().paused` (SDK 1.38, server
1.32.3). **Temporal owns the pause**: whether a step is paused is the pending activity's paused state, wherever the pause
was made (a face, or Temporal's own UI, which P2 puts runs in). The run log keeps a projection of it, the pause mark, so
the board, `task show`, `wait_of` and the Desk show it without asking Temporal (rule 9: faces read projections). The mark
names the step and the activity it is about and is written where Temporal's state is learned:

| Who | When | Writes |
|---|---|---|
| `ops.pause_run` | before it calls `PauseActivity` (removed again if the call fails, and the failure is said) | `pausing`, who, why, the step and activity |
| the step activity | when its beat returns `cancellation_details().paused`, from whatever source | `paused` (who "Temporal's UI" when no mark stood: a pause made there) |
| the resumed attempt | first, once its guard has passed | removes the mark |
| `ops.unpause_run` | after `UnpauseActivity`, or at once when Temporal holds no pause | removes the mark |
| `flow_end` | when the step the mark names ends (a pause that landed as the step finished) | removes the mark |
| `reconcile` | at every pass, for each run with a mark and each workflow the server lists with a paused activity (`TemporalPauseInfo`) | makes the mark equal Temporal's state: a mark with no paused activity of its step goes; a paused activity with no mark gets one, who and why from the pause info |

Each write is a check-and-write in one `BEGIN IMMEDIATE` transaction, as `take` and `start` are, so the activity and a
person acting at the same moment never lose each other's write. `wait_of` ignores a mark whose step is not the open
step, so a stale mark never shows on a later step.

```
person ── flow-pause ──► ops.pause_run: describe the workflow, find the pending step activity (STEP_ACTIVITIES),
                        runlog.pause (pausing), PauseActivity
step activity ── next beat ──► cancellation_details().paused: stop the agent group (as a cancel does), settle its digest,
                        beat once more with {"paused_at": attempt}, runlog.pause_stopped (paused), signal step_paused,
                        raise ApplicationError("Paused") (retryable)
workflow ── step_paused ──► FactoryWait paused, current details, 781's reminder of a person's wait (derived gap, run.late)
server ── holds the retry while paused (nothing runs, no timer of ours)
person ── flow-unpause ──► ops.unpause_run: describe; UnpauseActivity when Temporal holds the pause; runlog.unpause
server ── next attempt ──► the guard reads heartbeat_details' paused_at == attempt - 1, removes the mark, signals
                        step_unpaused (the reminder is cancelled, FactoryWait unset), resumes the step's own session
```

**A standing pause is a wait.** Only an unpause moves a paused run, and it holds its run place, so it is a wait for a
person with the same deadline path as any other: the activity's `step_paused` Signal (sent through the client the worker
gives its activities, as `_freed` uses) sets `FactoryWait` `paused` and the current details, and starts the reminder
781's `_wait_for_person` runs (its derived gap, `flow_remind`, `run.late`) as a task beside the awaited activity;
`step_unpaused` or the step's end cancels it. A forgotten pause is therefore reminded and late like a forgotten decision,
and the workflow's copies agree with `wait_of` for this kind too.

**The retry is bounded by state, whatever the code path.** The two step activities, `STEP_ACTIVITIES` (declared once in
`workflows/flow.py`, beside `PAUSABLE`; `ops` imports it), get `PAUSABLE`: no attempt count, `Lost` non-retryable. A
worker interceptor beside `Liveness` (`worker.py`, `StepErrors`) raises every exception of those two activities except
`Paused` again as a non-retryable `ApplicationError` that keeps its type and message, so a bug, an `OSError` or a
decoding failure ends the step once with its own cause. The only retry left is a heartbeat timeout's, which the server
makes by its policy; the guard decides it from Temporal's own record, the previous attempt's last heartbeat details: an
attempt after the first runs only when they say `paused_at` the previous attempt, and any other raises the non-retryable
`Lost` before anything starts. `is_lost` counts it as the lost heartbeat it replaces, so the flow's rule for a lost
session (once for each cause) is unchanged. The guard reads no file and no run log, so it cannot fail on its own; the
mark writes in the activity are projections, and a failed one is logged and left to `reconcile`, never the step's end.

A pause shows at once as "pausing" (a face reads its own write) and as "paused by X since T" once the step has stopped at
its next check. A step that is not running (a wait, a place) has nothing to pause: `pause_run` says "run X is not running
a step" and changes nothing. Pausing a run does not stop its worktree's other state and holds its run place (it will go on).

### Runs in the engine [S]

Everything moves to the engine. A run a session starts is an engine run; the `session` executor, the conversation and
subagent step kinds, `runs_in`, `[sdlc] runs_in` and the `executors` setting leave, because nothing is left to choose. A
flow or block that still carries `runs_in` loads with the key ignored and `factory sdlc check` warns with the reason
("`runs_in` is gone: every run executes in the engine"), as for every retired key, and a start that asks for the `session` executor is refused the same way.

**How a session drives and watches its run.** `/factory:run PROCESS` is now a driver of an engine run, through the
engine's own commands, one spelling per action (the ones the inbox prints):

| Command | What it does | Goes through |
|---|---|---|
| `factory engine flow run PROCESS` (target and data as today) | starts the run in the engine; prints the run id once the run log has it, and the plan | the `flow-run` action (the table), as `factory task run` does |
| `factory engine flow watch RUN` | returns when the run waits for the person, ends or fails, and prints which: `state`, the wait's facts (`kind`, `step`, `says`, `asks`, `since`) and `command`, the exact command that answers it (`brief.answer_command`, or the unpause for `paused`) | the read `flow-watch` and the Update `settled` |
| `factory engine flow answer …` | the answer, as `brief.answer_command` prints it | the `answer` action, i.e. the `answer` Update |
| `factory engine flow stop RUN` | stops the run | `flow-stop` |
| `factory sdlc run status RUN`, `factory sdlc run outputs RUN` | as today: run log reads that work with the engine off | the run log |

`factory sdlc run start`, `next`, `answer`, `stop`, `begin`, `end` and `exec` go: each wrapped an engine action or drove a
session step, and an engine run has neither need. The skill runs `watch` in the background (the harness tells the
conversation when it returns), asks the principal the question the watch returned (`AskUserQuestion`, as the `ask` kind
does today), runs the `command` it returned with the reply, and watches again until the run ends. The agent steps run in
the engine on the project's `[agent]` client (headless, as every unattended run does); the principal's own conversation
is for decisions and for `factory engine flow discuss`, the existing mechanism for a person's own session on a step.

`settled` is a long-poll Update on the run's workflow, Temporal's primitive for "tell me when it has changed" without a
poll loop (a face never polls a Query: 781 cites the APS best practice): it returns when the workflow holds a wait for a
person (`self.wait`), is ending (a move to new code: the watch asks again), or is done. It takes one input,
`SettledInput(run_id)`, and its validator refuses a run that is not this execution's. Each call carries a fixed Update id
drawn from the run's state as the run log has it at the call (`settled/<execution run id>/<run>/<number of steps>/<whether
its open step waits>`), so a watch that is repeated or abandoned (a closed session, a Ctrl-C, a timed-out request) attaches
to the one Update already in flight instead of adding another: an execution holds at most one `settled` and one `answer`
in flight (a budget of section "Constraints", test 32). `watch_run` reads the run again at each pass, so a run that moved
to its child (`<prefix>/<run>`) is followed there, and a `Settling.run_id` that is not the watched run reads as `moving`.

`flow-watch` is a read (scope `read`: it changes nothing, so it claims no idempotency key and marks no reading changed).
Its bound is each face's own: the CLI waits to the end (`engine.do` has no bound); the Desk server and the API hold the
call to their existing liveness bound (`heartbeat_timeout_seconds`, the bound `on_engine` already keeps) and then answer
`{"state": "still"}` instead of 504, and their caller asks again; the abandoned Update is the one the next call attaches
to. No number is added. The engine off is a refusal with its reason, like every start ("the engine's worker is not
running: `factory engine start`"), never a silent fallback; `status` and `outputs` read the run log and work with it off.
A wait is answered from any shell, any face, with the one command the inbox prints.

**How far this task goes: all of it.** Migration of what exists: an open run of the old executor is taken over by
`keep_waits` (waiting or not: it has no workflow), with trigger `resume`, and `flow_resume` records the engine as its
executor under the run log's lock (`taking_over`); a closed run keeps `session` in its history (a recorded fact, shown as
"Ran in a session" for old runs only). The preview lists them first with the waiting runs (section "Migration"). Why one
task and not two: a split would leave the system with two wait mechanisms between the two tasks, which the acceptance of
789 refuses; the cost is size (about 150 mechanical file edits beside the engine's own change). If the principal prefers
to split, `[S]` is a clean second task, blocked by `[P1]` to `[P4]` (its watch is the `settled` Update, which reads 781's
open wait): see Open Questions.

### One mechanism left [L5] [L6]

- **L5.** `Trigger` loses `answer`; `FlowInput` loses `answer_step`, `answer`, `answer_note`; `_drive` loses its
  `inp.trigger == "answer"` branch; `ops.answer_flow` has only the Update path; the check-then-start is gone. These leave in
  the same change that stops anything writing them, so no execution of this build can read them. An older build's open run
  keeps its own code (pinned). `runtime/factory_runtime/temporal/patches.py` says whether any run of an older build is open;
  the replay check that runs before every deploy (`replay_check`) proves old histories still replay on the build that wrote
  them, which is not changed. A test of this build therefore does not replay `flow-417.json` on the new definition: it
  asserts that history's start input still decodes into the new `FlowInput` (the removed fields are ignored), and the new
  definition's replay is proven on `flow-wait-answer.json` (test 34). The two tests that replay `flow-417.json` today
  change accordingly (Files table rows 46 and 168).
- **L6.** `engine/engine/behind.py` is deleted, and with it both its users: the flow start and the support signal.
  - *A flow start.* A start that finds the repo ahead of this build (`flow_start` returns `behind`) starts the child
    `build-wait/<key>` (`<key>`: a hash of the start's `flow_key`: project, process, target, subject) with
    `ParentClosePolicy.ABANDON`, takes "already started" as a join, and ends `joined build-wait/<key>`. Temporal
    deduplicates the id atomically, and every start passes `FlowWorkflow` whatever began it (an action, an event, a
    schedule), so two starts close together make one waiter, with no visibility read and no lock. The waiter waits in
    `_until(lambda: self.build_current, "build", ...)` with `FactoryWait` `build` and no record of its own; woken on the
    current build, it starts the start as its own abandoned child under the id the start first had, and ends, so its id
    is free for the next piece of work.
  - *A support signal.* `support_take` no longer calls `behind.wait` or `behind.went_on`; `SupportWorkflow`'s wait for the
    build after `BEHIND` sets `FactoryWait` `build` the same way.
  - *The wake-up.* The deploy's `move_upkeep` (level-triggered, at every reconcile) signals `build_current` to every
    Running workflow of the engine, of any type, whose build is not current (a visibility query on
    `TemporalWorkerDeploymentVersion`), so `set_current` tells nobody and a support run is never left on an old build.
  - The engine status read lists the starts waiting for the build (`ops.build_waiters`: the Running `build-wait/`
    workflows); a read that fails is said.

### Open runs that cannot move [H]

A run open in Temporal that cannot move is never silent. `ops.stuck_runs(client, settings)` asks Temporal's visibility,
not each run, so the cost of the read does not grow with the number of open runs:

1. a workflow whose task keeps failing (a non-determinism error or a failing task): `ExecutionStatus = 'Running' AND
   TemporalReportedProblems IS NOT NULL`, the server's own attribute for it;
2. a workflow pinned to a build no worker polls: for each version of the worker deployment (`describe_worker_deployment`)
   that `ops.pollers` does not list, the Running workflows with that `TemporalWorkerDeploymentVersion`.

Every workflow type is covered (flow and support runs alike). Only the workflows these queries return are described, with
concurrency from `settings.at_once.temporal` (never a number of ours): for (1) the last `WorkflowTaskFailed` event's cause
and message is read from the history and named ("its workflow task fails: non-determinism in step X"); for (2) the hint
is what moves it: the run goes on as new on the current build at the next `factory engine reconcile`, or the old build's
worker must be started for it to finish there. Each workflow is mapped to its run (`runlog.of_workflow`) and named by run
id and flow, linked to its run page; a workflow with no run recorded is named by its workflow id, and the sentence says so.

`health.Vitals.parts` gains `runs` (`healthy`, `degraded`, `unknown` when the read failed or an earlier part could not
be read, never healthy by absence; every branch of `vitals` carries it), and `Vitals` gains `runs_why`: a count and the
first run ("2 runs cannot move: feature-delivery-… (feature-delivery): its workflow task fails: …; see the engine page"),
with the full list as data (`Live.stuck`) for the engine page's table. **The `runs` part does not decide the engine's
overall `key`**, which the deploy's soak reads: one stuck run, or one run pinned to a retired build, must never hold the
rollout of the build that would fix it. It is shown and named on every face: the Desk's header and engine page, `GET
/api/v1/health` and `factory engine status` render `parts` and `runs_why` as data.

### Version pins [V]

Upgrade on continue-as-new is public preview: adopted. The pins already exist and a test holds them: `temporalio==1.38.0`
in `engine/requirements.lock` and the server and admin-tools images `1.32.3` in `engine/infra/docker-compose.yml` (exact tags, no
`latest`, no range). A change of either is a reviewed change with the replay check, and `test_pins` fails on a range.
The engine's tests run on that server too: they start the dev server through `engine/tests/devserver.py`'s `local_env`
at the Temporal CLI version `x-dev-server` pins in the compose file beside the `temporalio/server` tag (`v1.10.2`, never
the SDK's `default`, which temporal.download moves), since the SDK can name a CLI version and never the server's. The
kit (`factory_runtime.testing`) takes that version as an argument and has none of its own. CLI v1.10.2 embeds server
1.32.3, and test 28 (`test_these_tests_run_on_the_pinned_server_which_lists_a_paused_step_by_its_pause_info`) fails when
the server the tests start is not the compose tag, so the two move together; `test_pins` holds the CLI pin to an exact
release, and `tests/test_test_servers_kit.py` fails on an engine module that takes the kit's `local_env` instead.

### Migration [D10]

As 781: no run in flight is moved by hand; the first `reconcile` on this build starts a workflow for each run that waits with
none. `ops.runs_without_workflow` is the one reader behind `keep_waits` and the `reconcile` action's preview: each run, its flow,
its step, how long it has waited, the workflow id it would get, and "taken over from a session" for the old executor. "n runs,
none started yet." The build's last step runs the preview against this machine's real run store and keeps its output with
the run's outputs (`factory engine reconcile --preview > <outputs>/reconcile-preview.txt`) for the person who approves the
deploy; the same function runs afterwards, and test 13 asserts the preview list equals the started set. A read of Temporal
that fails makes `reconcile` say so and start nothing.

**Going back.** If this change is reverted, an older build that answers a wait with a workflow per answer is made Current again. Before that, on this build, `release-waits` (an action of the one table: `factory engine do release-waits`, its preview first; `ops.release_waits`) asks each workflow that waits for a person's answer (`FactoryWait` one of `flow.ANSWER_KINDS`, the one set `keep_waits` opens a workflow for) to let its wait go itself: the `release` Update, whose validator and handler decide from the workflow's own state, never from the listing (which may be stale). An answer being recorded holds the workflow's lock and wins, so the release is refused and the run goes on here; a workflow whose wait was answered since it was listed refuses it too. A released workflow refuses every later answer with why, drains its handlers and ends (result `released`), and its run log is left as it was: the run log is the one record of the wait, so the older build answers each its own way and no workflow is left pinned to this build, which then drains and is retired as any build is. The moment of the release is kept in the workflow's memo (`RELEASED_AT`), read by describe, so this build's own reconcile (the Reconcile action, add-repo, an engine-settings change of the ticks) never opens a released wait again (`ops.released_since`, read by `runs_without_workflow`), and an answer sent here says it was released for an older build; a build made Current after the release (the older one, or a newer one going forward again) takes the wait over its own way. A paused step is named and left ("unpause it before going back": an older build has no unpause); a start or support signal waiting for a build, a hold and a step at work finish on this build, which stays up while they do (retire waits for every run pinned to a build). The `release` Update needs a worker of the workflow's build: the build is read by describe and checked against the task queue's pollers (as `answer_flow` does), one no worker polls is said ("the engine's worker for build B is not running") and never sent to, and each Update waits at most the engine's liveness bound (`heartbeat_timeout_seconds`), so a worker lost mid-release holds up no other and the run is named with why ("its worker did not answer within <bound>; if it releases later the release still holds; run release-waits again to see"). A listing that fails is said and releases nothing; each workflow's refusal or failure (one closed since it was listed reads as ended already) is said and the rest go on, and what was released is logged even when a later one fails. **Taking a release back.** If going back is dropped (the revert is not merged) or the older build's deploy fails, a released run would wait with no answer until another build is made Current: `take-back-release` (an action of the one table, its preview first; `ops.take_back_release`) opens a workflow on this build again for each released run (`keep_waits` over the runs `runs_without_workflow(released=True)` lists), which takes the run over and waits open, so this build answers it; its latest execution is then open, so the release no longer holds. An answer sent to a released run says both ways on. `GoingBack` and `GoingBackAtWork` in `engine/tests/test_flow_wait.py` hold it: the preview releases nothing; the release ends the wait's workflow with its run log unchanged; a second release fed the listing taken before it says the workflow ended already and logs nothing; `runs_without_workflow`, `keep_waits` and `reconcile` open nothing for it after; a build made current after the release takes the wait over (`released_since`'s two outcomes, and every release holding before any build was made current); a release is taken back on the same build, which then answers it; with two waits, a failure of one is said and the other released and logged, and a later one that raises keeps the log of what was released; a build no worker polls is said and never sent to, and an Update is bounded by the liveness bound; a failed listing releases and logs nothing, and a take-back whose read fails raises "could not read Temporal" in its preview and returns that one line from the act, logging nothing; an answer in flight wins; a paused step is left running; a stale listing of a wait answered since releases nothing.

### Standing waivers [A] [P3]

The project's workflows addendum holds exactly these two, each narrow, each saying why the rule's purpose is still met
and held by a test. They live on the config branch (`.factory/practices/workflows.md` there, since task 867), set by the
person at the merge through the practice action; this is their full text:

> ## Standing waivers
>
> - waive: workflows.timeouts — one case only: `PAUSABLE` (`engine/engine/workflows/flow.py`), the retry policy of a step activity (`STEP_ACTIVITIES`), sets no attempt count, because Temporal's Activity pause holds a paused step's retry until a person unpauses it. The bound is the guard each step activity runs first (`steppause.after_pause`, or `lost` for a bare session): it refuses as the non-retryable `Lost` any attempt after the first that no pause made, and `EveryStepActivityIsBoundedByThePauseGuard` (`engine/tests/test_flow_wait.py`) fails if a step activity lacks it; a guard that itself fails raises its own error, which the worker's `StepErrors` makes non-retryable like every error of a step activity but `Paused` (`StepErrorsTest.test_a_pause_guard_that_fails_ends_the_step_once_and_is_never_retried`, `engine/tests/test_flow_hold.py`). So nothing retries without end, and the liveness bound (the heartbeat) is unchanged. A paused step is itself a wait: it shows who paused it and since when, and reads late like any other wait (`flow.wait_of`; `test_a_paused_step_is_a_wait_saying_who_and_since_and_reads_late_like_any_other` in `tests/test_flow.py`).
> - waive: workflows.human-deadline — one case only: a wait for a person in a project whose person set `[waits] remind = false` has no reminder timer, by that person's choice. Every other wait has one (`flow.remind_gap`, which is `flow.late_after`: the person's gap, else the longest past answer, else the history window). The rule's purpose still holds, because the wait is never silent: its lateness is derived from state when it is read (`flow.late_after`, with the same `[waits]` and window the engine's reminder reads, past its `since`) and shown on every face through the one reader (`flow.wait_of`, `flow.late_words`). `test_a_wait_reads_late_after_its_window_from_state_with_no_reminder_sent` in `tests/test_flow.py` sets `remind = false` in its project and shows the engine's gap is 0 ("reminders off"), the wait reads late after its window, and no reminder is sent; `LatenessHasOneOwner` in `engine/tests/test_flow_wait.py` shows the engine's `_gap` and every face read the same settings.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Plan | 781's design, amended; its code examples are the specification | one owner of the mechanism; this file states the delta |
| The reader of every wait | `flow.wait_of` takes over `brief._wait_of` (kept brief, `unread`) and reads `flow.waiting` and `runlog.event_wait`; `brief.waits` and `runlog.why` call it; never reads the subject | four readers disagreed; one function for every kind and subject, keeping "never hidden" |
| Notification | none shipped; `run.late` is declared and emitted for every run | principal's answer 3; Temporal's escalation pattern needs the timeout path; any department may listen |
| Announcement for every subject | `_freed` emits `run.waiting`/`run.ended` for any target | no task-only path |
| Child workflows | the hand-off child and the build-wait child (ABANDON, fixed ids); other sites audited and kept as they are | Temporal's practice, applied where work has a life of its own |
| Pause | Temporal's `PauseActivity` plus `cancellation_details().paused`; Temporal owns it, the run-log mark is its projection repaired by `reconcile`; the attempt mark rides in heartbeat details; a standing pause is a reminded wait; every other error is non-retryable by an interceptor | principal's answer 2; one owner; no mechanism of ours for the hold |
| Where session runs go | the engine, always; one CLI spelling per action, the engine's; `watch` is a deduplicated long-poll Update behind a read | principal's answer 6; no polling; one mechanism |
| Open session runs at ship | taken over by `keep_waits` as `resume` runs | no run is stranded; previewed |
| L5, L6 | built; the folder and the answer fields go; a build wait is deduplicated by a fixed workflow id, for flow and support runs | principal's answer 7; atomic, no check-then-start |
| Health of open runs | `runs` part from Temporal's visibility (reported problems, deployment versions without pollers), shown everywhere, not part of the status the soak reads | rule 10: no threshold of ours; a stuck run never blocks its own fix |
| Pins | exact lock and compose tags, a test | answer 1 |

## Code Examples

781's code examples (models `Carried`, `AnswerInput`, `Answered`, `WaitFacts`, `FlowInput.carried`; `FlowWorkflow`
`answer`, `_refusal`, `_wait_for_person`, `_go_on_as_new`; `_drive`'s wait; `flow_resume`; `answer_flow`; `waits_without_workflow`,
`keep_waits`, `move_upkeep`; `attributes.WAIT`) are used as written, except: `waits_without_workflow` is named `runs_without_workflow`
and also lists open runs whose executor is the old `session`; `answer_flow` loses its `run.executor != "engine"` refusal;
`move_upkeep` signals Running workflows of every type; and no `tell-waiting`/`notify`. What follows is everything new or changed.

```python
# engine/engine/models.py  (replaces `Trigger` and the answer fields of FlowInput; `Settling`, `SettledInput`, `PauseNote` are new, beside `Answered`)
Trigger = Literal["manual", "schedule", "event", "resume", "moved"]


class FlowInput(BaseModel):
    ref: FlowRef
    run_id: str = ""  # "" starts a new run; set when a run is taken over or goes on as new
    target: str = "project"  # what the run acts on (sfactory/targets.py): project, task, environment, ...
    subject: str = ""  # which one: a task's id, an environment's name
    who: str = ""  # who started it: the action log's principal; "factory" for a schedule or an event no person sent
    person: bool = False  # a person started it (the Desk, the CLI, a person's API token), not a script or a trigger
    trigger: Trigger = "manual"
    event: str = ""  # the event that started it, with `data`
    data: dict[str, str] = Field(default_factory=dict)
    depth: int = 0  # flows started by events from flows: stops at the catalog's chain_depth
    coalesce: bool = False  # one run of the flow at a time: a start while it is open makes it run once more
    images: list[Image] = Field(default_factory=list)  # what an action's `images` input carried; `flow_start` keeps them
    carried: Carried = Field(default_factory=Carried)  # what a continue-as-new hands the next execution (781 D1)


class SettledInput(BaseModel):
    """What a watch asks `settled` about: the run it watches (the validator refuses another execution's run)."""
    run_id: str


class Settling(BaseModel):
    """What the `settled` Update returns: why a watch ends. The facts of the wait are read from the run log, never from here."""
    state: Literal["waits", "moving", "ended"]  # moving: the run goes on in a new execution: ask again
    run_id: str


class PauseNote(BaseModel):
    """What a step activity tells its workflow of a pause: the step, and the words a face shows."""
    step: str
    says: str = ""
```

```python
# plugins/factory/sfactory/flow.py  (new, beside `waiting`; the body of brief._wait_of moves here; `runlog`, `dataclass` imported)
@dataclass(frozen=True)
class WaitOf:
    """Whether and on what one run waits: the one answer every face and the workflow's copies are made from."""
    kind: str  # one of WAIT_KINDS, or "unread" when it could not be told (with the reason in `says`)
    step: str  # the open step; "" for a hold with no step
    says: str  # one line: what it asks, or what it waits for
    since: str  # ISO time
    asks: str = ""  # the question of an agent step, "" otherwise


# a person's decision, an agent's question, what holds a run besides a step (`runlog.HOLDS`) and a person's pause
WAIT_KINDS = ("person", "agent-question", *runlog.HOLDS, "paused")


def wait_of(run: runlog.Run, resolve: Callable[[runlog.Run], Any] | None = None) -> WaitOf | None:
    """The one answer to "does this run wait, on what": for any run, whatever its subject. A pause of the open step wins
    (a person holds the run); then a person's decision or an agent's question (the kept brief first, then the merged
    flow: brief._wait_of's reading, moved here); then a hold. A wait that cannot be read is "unread", never hidden. An
    agent step whose session works on past its budget (`working`) is no wait."""
    if run.ended:
        return None
    step = run.open_step.step if run.open_step else ""
    if (pause := runlog.paused(run)) is not None and pause.step in ("", step):
        if pause.unread:
            return WaitOf("paused", step, f"pause unreadable: {pause.unread}", pause.at)
        if pause.state == "pausing":
            return WaitOf("paused", step, f"pausing: the step stops at its next check (asked by {pause.who})", pause.at)
        return WaitOf("paused", step, f"paused by {pause.who}" + (f": {pause.why}" if pause.why else ""), pause.at)
    if (item := _decision(run, resolve)) is not None and not item.get("working"):  # brief._wait_of's body
        if item.get("unread"):
            return WaitOf("unread", str(item.get("step", step)), str(item["unread"]), str(item.get("since", "")))
        question = str(item.get("question", ""))
        return WaitOf("agent-question" if question else "person", str(item["step"]),
                      question or str(item["step_name"]), str(item["since"]), question)
    if run.held == runlog.EVENT and (event := runlog.event_wait(run.held, run.data)) is not None:
        return WaitOf(runlog.EVENT, step, event.says, event.since)
    if run.held:
        return WaitOf(run.held, step, runlog.holds_words(run.held, run.data), run.started)
    return None
```

```python
# plugins/factory/sfactory/runlog.py  (new, beside `hold`; `PAUSE` beside `SLOT`; `_need`, `now` and `json` exist.
# `_change(run_id, fn)` is new: it reads the run's data and writes `fn(data)` in one BEGIN IMMEDIATE transaction, as
# `take` does; `fn` returning None writes nothing)
PAUSE = "pause"  # run data: the projection of Temporal's pause of the running step; absent when none stands


@dataclass(frozen=True)
class Pause:
    step: str
    activity: str
    state: str  # "pausing" (asked, the step still runs) | "paused" (the step has stopped)
    who: str
    why: str
    at: str
    unread: str = ""  # why the mark could not be read; "" when it could


def paused(run: Run) -> Pause | None:
    """The pause mark on this run: None when there is none; a Pause with `unread` set when one stands but cannot be read."""
    if PAUSE not in run.data:
        return None
    try:
        raw = json.loads(run.data[PAUSE])
        return Pause(str(raw["step"]), str(raw["activity"]), str(raw["state"]), str(raw["who"]),
                     str(raw.get("why", "")), str(raw["at"]))
    except (ValueError, KeyError, TypeError) as e:
        return Pause("", "", "", "", "", "", unread=f"the run's pause mark cannot be read ({e})")


def _mark(step: str, activity: str, state: str, who: str, why: str) -> str:
    return json.dumps({"step": step, "activity": activity, "state": state, "who": who, "why": why, "at": now()})


def pause(run_id: str, step: str, activity: str, who: str, why: str = "") -> bool:
    """A person asks to pause the running step: mark it `pausing`, once; False when a mark already stands for it."""
    def change(data: dict[str, str]) -> dict[str, str] | None:
        return None if PAUSE in data else {**data, PAUSE: _mark(step, activity, "pausing", who, why)}
    return _change(run_id, change, refuse_ended=True)


def pause_stopped(run_id: str, step: str, activity: str) -> None:
    """The step activity stopped for a pause: mark it `paused` (a pause made in Temporal's UI gets its first mark here)."""
    def change(data: dict[str, str]) -> dict[str, str]:
        old = json.loads(data[PAUSE]) if PAUSE in data else {"who": "Temporal's UI", "why": ""}
        return {**data, PAUSE: _mark(step, activity, "paused", str(old.get("who", "")), str(old.get("why", "")))}
    _change(run_id, change)


def unpause(run_id: str, step: str = "") -> None:
    """The pause is lifted (of `step`, or whatever stands); a run with no mark is left as it is."""
    def change(data: dict[str, str]) -> dict[str, str] | None:
        if PAUSE not in data:
            return None
        if step:
            try:
                if json.loads(data[PAUSE]).get("step") not in ("", step):
                    return None  # a mark of another step: not this caller's
            except (ValueError, TypeError, AttributeError):
                pass  # an unreadable mark is cleared by whoever lifts the pause
        return {k: v for k, v in data.items() if k != PAUSE}
    _change(run_id, change)
```

```python
# engine/engine/activities/agent.py  (run_agent_session: the guard is its first statement after `inp` is read; the cancel branch
# inside the read loop and the paused exit after its `finally`. `activity`, `ApplicationError`, `runlog` are imported;
# `_projected` runs a run-log write and logs a failure, never raising: the mark is a projection `reconcile` repairs)
    info = activity.info()
    if info.attempt > 1:  # the only retry is the one a person's pause makes (PAUSABLE): any other is a lost try
        mark = info.heartbeat_details[0] if info.heartbeat_details else None
        if not (isinstance(mark, dict) and mark.get("paused_at") == info.attempt - 1):
            raise ApplicationError("the session was lost: its heartbeat stopped", type="Lost", non_retryable=True)
        await _projected(runlog.unpause, inp.run_id, inp.step)
        await self._signal(inp, "step_unpaused", PauseNote(step=inp.step))
        inp = inp.model_copy(update={"resume": True})  # it goes on in its own session, told so

            except asyncio.CancelledError:
                details = activity.cancellation_details()
                if details is not None and details.paused:
                    stop = "paused"  # a person paused the step: stop the group, keep the work, wait to be run again
                else:
                    stop = "cancelled"  # a person or the engine cancelled
                    raise
            finally:
                ...  # settle, withdraw, keep and kill the group, exactly as today
            if stop == "paused":
                activity.heartbeat({**beat, "paused_at": info.attempt})  # Temporal carries it to the next attempt
                await _projected(runlog.pause_stopped, inp.run_id, inp.step, info.activity_id)
                await self._signal(inp, "step_paused", PauseNote(step=inp.step, says=f"output {out_path}"))
                raise ApplicationError(f"paused by a person; output {out_path}", type="Paused", non_retryable=False)
```

```python
# engine/engine/workflows/flow.py  (module level, replacing the two uses of STEP_RETRY by the two step activities; the
# rest of STEP_RETRY's uses stay: one try)
STEP_ACTIVITIES = ("run_agent_session", "flow_exec")  # a step's running work: the one list (ops and worker.py import it)
PAUSABLE = RetryPolicy(non_retryable_error_types=["Lost"])  # no count: the only retry is a person's pause (activities/agent.py)

AGENT_OPTIONS: dict[str, Any] = {
    "retry_policy": PAUSABLE,
    "cancellation_type": workflow.ActivityCancellationType.WAIT_CANCELLATION_COMPLETED,
}


def is_lost(e: ActivityError) -> bool:
    """The session was lost: its heartbeat stopped (a worker that died, or a machine that slept), or the retry of it was
    refused as `Lost` (a retry exists only for a pause)."""
    return isinstance(e.cause, TimeoutError) or isinstance(e.cause, ApplicationError) and e.cause.type == "Lost"

# and in `_exec`: `retry_policy=PAUSABLE` in place of `STEP_RETRY`; `flow_exec` has the same guard and paused exit
```

```python
# engine/engine/worker.py  (beside Liveness in `interceptors=`; STEP_ACTIVITIES from engine.workflows.flow)
class StepErrors(Interceptor):
    """Every exception of a step activity but `Paused` ends the step once, with its own type and message: the only retry
    of a step is the one a pause makes (PAUSABLE), so a bug is never retried into a false `Lost`."""
    def intercept_activity(self, next: ActivityInboundInterceptor) -> ActivityInboundInterceptor:
        return _StepErrorsInbound(next)


class _StepErrorsInbound(ActivityInboundInterceptor):
    async def execute_activity(self, input: ExecuteActivityInput) -> Any:
        try:
            return await super().execute_activity(input)
        except ApplicationError as e:
            if e.type == "Paused" or e.non_retryable or activity.info().activity_type not in STEP_ACTIVITIES:
                raise
            raise ApplicationError(e.message, *e.details, type=e.type, non_retryable=True) from e
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — any other failure ends the step with its cause
            if activity.info().activity_type not in STEP_ACTIVITIES:
                raise
            raise ApplicationError(str(e), type=type(e).__name__, non_retryable=True) from e
```

```python
# engine/engine/workflows/flow.py  (FlowWorkflow: the `settled` Update and the two pause Signals beside `answer`; the existing
# `done`, `ending`, `wait` of 781 are its state; `Settling`, `SettledInput`, `PauseNote` are imported from engine.models;
# `_remind_person(step)` is the reminder 781's `_wait_for_person` runs, factored so both use it)
    @workflow.update(name="settled")
    async def settled(self, asked: SettledInput) -> Settling:
        """Returns when the run needs a person (a wait is open), goes on in a new execution, or has ended: what a session's
        `watch` waits for. No time decides it: the workflow's own state does."""
        await workflow.wait_condition(lambda: self.wait is not None or bool(self.ending) or self.done)
        state = "waits" if self.wait is not None and not self.ending else "moving" if self.leaving else "ended"
        return Settling(state=state, run_id=self.run_id)

    @settled.validator
    def _settled_for(self, asked: SettledInput) -> None:
        if asked.run_id != self.run_id:
            raise ValueError(f"this execution runs {self.run_id}, not {asked.run_id}")

    @workflow.signal(name="step_paused")
    async def step_paused(self, note: PauseNote) -> None:
        """The step activity stopped for a pause: the run waits for a person's unpause, shown and reminded as any wait."""
        self._show_kind("paused", note.says or f"step {note.step} is paused")
        if self.pause_reminder is None:
            self.pause_reminder = asyncio.create_task(self._remind_person(note.step))

    @workflow.signal(name="step_unpaused")
    async def step_unpaused(self, note: PauseNote) -> None:
        """The step goes on: the wait is over (also called when the step's activity ends, paused or not)."""
        self._show_kind("", "")
        if self.pause_reminder is not None:
            self.pause_reminder.cancel()
            self.pause_reminder = None
```

```python
# engine/engine/workflows/flow.py  (_until: every wait that is not a person's names its kind, so Temporal's tools show it;
# `_show_wait(facts)` is 781's: it sets FactoryWait and the current details; `kind` is one of sfactory.flow.WAIT_KINDS or "build")
    async def _until(self, woke: Callable[[], bool], kind: str = "", says: str = "") -> None:
        """Wait until `woke`; the read that follows is unread until it returns (`recorded`). `kind` and `says`: what the run
        waits for, shown in Temporal's tools while it does."""
        self.waking = woke
        if kind:
            self._show_kind(kind, says)
        await workflow.wait_condition(woke)
        if kind:
            self._show_kind("", "")
        self.waking, self.reading = None, True

    def _show_kind(self, kind: str, says: str) -> None:
        workflow.upsert_search_attributes([attributes.WAIT.value_set(kind) if kind else attributes.WAIT.value_unset()])
        workflow.set_current_details(f"waiting for {kind}: {says}" if kind else "")
```

```python
# engine/engine/workflows/flow.py  (_drive, where `flow_start` answers `behind`: the start hands its wait to the one waiter
# of its piece of work; `build_wait_id(key)` is `build-wait/` + a hash of the flow key)
        if started.behind:
            waiter = build_wait_id(started.flow_key)
            if workflow.info().workflow_id != waiter:
                try:
                    await workflow.start_child_workflow(FlowWorkflow.run, inp, id=waiter,
                                                        parent_close_policy=ParentClosePolicy.ABANDON)
                except WorkflowAlreadyStartedError:
                    pass  # a waiter for this piece of work stands: this start joins it
                return f"joined {waiter}"
            await self._until(lambda: self.build_current, "build", f"build {started.wants} of the repo")
            ...  # woken on the current build: continue as new, then start the run as an abandoned child under the id the
                 # start first had (`inp.carried.first_id`) and end, so `waiter` is free for the next piece of work
```

```python
# engine/engine/ops.py  (the pause; imports: `from temporalio.api.workflowservice.v1 import PauseActivityRequest,
# UnpauseActivityRequest`; `WorkflowExecution`, `NAMESPACE`, `OpError`, `log_action` are in this module;
# STEP_ACTIVITIES from engine.workflows.flow)
def pause_preview(settings: EngineSettings, run_id: str) -> dict[str, Any]:
    """What a pause would do, from the run log alone: the step, and that its session keeps its work."""
    run = factory_runlog.get(run_id)
    if run is None or run.ended or run.open_step is None:
        raise OpError(f"run {run_id} is not running a step: there is nothing to pause")
    return {"pauses": f"step {run.open_step.step} of run {run_id}",
            "effect": "its session stops at its next check, its work is kept, and unpause continues it in the same session"}


async def _step_activity(client: Client, run: Any) -> tuple[str, Any | None]:
    """(workflow id, the run's pending step activity or None) as Temporal describes it."""
    workflow_id = run.workflow or ""
    if not workflow_id:
        raise OpError(f"run {run.id} has no workflow: it cannot be paused")
    try:
        described = await client.get_workflow_handle(workflow_id).describe()
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            raise OpError(f"run {run.id}'s workflow is not open") from e
        raise
    pending = [p for p in described.raw_description.pending_activities if p.activity_type.name in STEP_ACTIVITIES]
    return workflow_id, (pending[0] if pending else None)


async def pause_run(client: Client, settings: EngineSettings, run_id: str, who: Who = "cli", note: str = "") -> dict[str, Any]:
    """Pause the run's running step with Temporal's Activity pause. The mark is written first (`pausing`: a face reads its
    own write) and removed if Temporal refuses; the activity stops at its next check and its retry is held until unpaused."""
    said = pause_preview(settings, run_id)
    run = factory_runlog.get(run_id)
    assert run is not None and run.open_step is not None
    workflow_id, pending = await _step_activity(client, run)
    if pending is None:
        raise OpError(f"run {run_id} is not running a step: it waits, or runs between steps")
    if not await asyncio.to_thread(factory_runlog.pause, run_id, run.open_step.step, pending.activity_id, str(who), note):
        return {**said, "already": "a pause of this step stands"}
    try:
        await client.workflow_service.pause_activity(PauseActivityRequest(
            namespace=NAMESPACE, execution=WorkflowExecution(workflow_id=workflow_id), id=pending.activity_id,
            identity=str(who), reason=note or "paused by a person"))
    except Exception:
        await asyncio.to_thread(factory_runlog.unpause, run_id, run.open_step.step)
        raise
    log_action(settings, who, "flow-pause", f"{run.project}/{run.process}/{run_id}", None, note or "paused")
    return said


async def unpause_run(client: Client, settings: EngineSettings, run_id: str, who: Who = "cli") -> dict[str, Any]:
    """Lift the pause, as Temporal holds it: the held retry runs and the step goes on in its own session. A mark with no
    pause in Temporal behind it is cleared and said."""
    run = factory_runlog.get(run_id)
    if run is None or run.ended:
        raise OpError(f"run {run_id} is not paused")
    workflow_id, pending = await _step_activity(client, run)
    held = pending is not None and pending.paused
    if not held and factory_runlog.paused(run) is None:
        raise OpError(f"run {run_id} is not paused")
    if held:
        await client.workflow_service.unpause_activity(UnpauseActivityRequest(
            namespace=NAMESPACE, execution=WorkflowExecution(workflow_id=workflow_id), id=pending.activity_id,
            identity=str(who)))
    await asyncio.to_thread(factory_runlog.unpause, run_id)
    log_action(settings, who, "flow-unpause", f"{run.project}/{run.process}/{run_id}", None, "unpaused")
    step = run.open_step.step if run.open_step else ""
    return {"unpauses": f"step {step} of run {run_id}"} if held else {"cleared": f"run {run_id} was not paused in Temporal: its mark is cleared"}
```

```python
# engine/engine/api.py  (in the table of actions, after "flow-resume", and in the table of reads; `Read.still` is new: what a
# read answers when the face's liveness bound passes before it returns (a long poll); None for every other read, which
# answers 504 as today)
    Action("flow-pause", "/runs/pause", "pause a run's running step: its session stops and its work is kept until you unpause it",
           lambda ctx, f: ctx.on_engine(lambda c: ops.pause_run(c, ctx.settings, _need(f, "run")[0], who=ctx.who,
                                                                 note=f.get("note", ""))),
           (Field("run", "the run's id"), Field("note", "why, for whoever unpauses it", False)),
           preview=lambda ctx, f: ops.pause_preview(ctx.settings, _need(f, "run")[0])),
    Action("flow-unpause", "/runs/unpause", "go on with a paused step, in its own session",
           lambda ctx, f: ctx.on_engine(lambda c: ops.unpause_run(c, ctx.settings, _need(f, "run")[0], who=ctx.who)),
           (Field("run", "the run's id"),)),

    Read("flow-watch", "/runs/watch", "wait until a run needs a person, ends or fails, then say which, what it asks and the command that answers it",
         lambda ctx, p: ctx.on_engine(lambda c: ops.watch_run(c, ctx.settings, _need(p, "run")[0])),
         still={"state": "still"}),
```

```python
# engine/engine/ops.py  (the open runs that cannot move; `fanout`, `pollers`, `DescribeWorkflowExecutionRequest` are in this module)
@dataclass(frozen=True)
class Stuck:
    workflow: str
    run: str  # the run's id from the run log; "" when no run is recorded for the workflow
    flow: str
    why: str


async def stuck_runs(client: Client, settings: EngineSettings) -> list[Stuck]:
    """Each Running workflow of the engine that cannot move, from what Temporal's visibility holds: a workflow task that
    keeps failing (`TemporalReportedProblems`) or a pinned deployment version no worker polls. Only those are described.
    A read that fails raises: the caller says "unknown", never "none"."""
    polled = set(await pollers(client))
    versions = [v for v in await deployment_versions(client) if v.build_id not in polled]
    failing = [wf async for wf in client.list_workflows("ExecutionStatus = 'Running' AND TemporalReportedProblems IS NOT NULL")]
    orphaned = [(wf, v) for v in versions async for wf in client.list_workflows(
        f"ExecutionStatus = 'Running' AND TemporalWorkerDeploymentVersion = '{v.name}'")]

    async def named(wf: Any, why: str) -> Stuck:
        run = await asyncio.to_thread(factory_runlog.of_workflow, wf.id)
        return Stuck(wf.id, run.id if run else "", run.process if run else "", why)

    async def failing_one(wf: Any) -> Stuck:
        cause = await last_task_failure(client, wf.id, wf.run_id)  # the last WorkflowTaskFailed event's cause and message
        return await named(wf, f"its workflow task fails: {cause}")

    async def orphaned_one(wf: Any, v: Any) -> Stuck:
        return await named(wf, f"it is pinned to build {v.build_id}, which no worker polls: the next "
                               f"`factory engine reconcile` moves it to the current build, or start that build's worker")

    return list(await fanout.gather(settings.at_once.temporal,
                                    [failing_one(wf) for wf in failing] + [orphaned_one(wf, v) for wf, v in orphaned]))
```

```python
# engine/engine/health.py  (`parts` starts with `"runs": "unknown"` beside the others, so every branch carries it; READING and the
# stopped Vitals carry it too. `Vitals` gains `runs_why: str = ""`; `Live` gains `stuck: list[Stuck]` and `stuck_error: str`,
# filled by the same read that fills `pollers_error`. The runs part never changes `key`: the soak reads `key`)
    parts["worker"] = "healthy"
    if live.stuck_error:
        parts["runs"] = "unknown"
        runs_why = f"whether open runs can move could not be read ({live.stuck_error})"
    elif live.stuck:
        parts["runs"] = "degraded"
        first = live.stuck[0]
        name = f"{first.run} ({first.flow})" if first.run else f"workflow {first.workflow} (no run recorded)"
        runs_why = (f"{len(live.stuck)} run{'s' if len(live.stuck) > 1 else ''} cannot move: {name}: {first.why}"
                    + ("; see the engine page" if len(live.stuck) > 1 else ""))
    else:
        parts["runs"], runs_why = "healthy", ""
    return Vitals("running", "Engine running", "", parts, runs_why)
```

```python
# engine/engine/activities/flows.py  (_freed: every subject; the body of the same name is replaced)
    async def _freed(self, ref: FlowRef, run_id: str, event: str) -> None:
        """Tell the runs waiting for a run place that a run ended or began to wait, and the listening flows: for a run on any
        subject. The id makes a retry start nothing twice; a run that is resumed and ends again has more steps, so another
        id. News that can't be sent now never fails the run it is about: it is owed (`_tell`)."""
        run = runlog.get(run_id)
        if run is None:
            return
        if run.data.get(runlog.SLOT):  # it held a place, or waited for one: whatever its subject, a place may be free
            await place_free(self.client)
        step = run.open_step.step if run.open_step else ""
        await self._tell(None, run, EmitInput(
            event=event, repo=ref.repo, id=f"{run.id}/{event}/{len(run.steps)}", depth=run.depth + 1,
            data={"run": run.id, "target": run.target, "subject": run.subject, "flow": run.process, "step": step,
                  "result": run.result or ""}))
```

```python
# engine/engine/ops.py  (`watch_run`: the read behind `flow-watch`; `Settling`, `SettledInput`, `FlowWorkflow` are imported;
# `brief.command_for(wait, run)` is the one table of what each kind offers: the answer command, or the unpause)
async def watch_run(client: Client, settings: EngineSettings, run_id: str) -> dict[str, Any]:
    """Return when the run needs a person, ends or fails, with what it asks and the command that answers it: the run log
    says which (`flow.wait_of`). No poll and no timer: the workflow's own state decides; the face's bound answers `still`."""
    run = factory_runlog.get(run_id)
    if run is None:
        raise OpError(f"no run {run_id}")
    while not run.ended and run.workflow:
        handle = client.get_workflow_handle(run.workflow)
        execution = (await handle.describe()).run_id  # the current execution: a move to new code gives a new id
        update_id = f"settled/{execution}/{run_id}/{len(run.steps)}/{int(flow.wait_of(run) is not None)}"
        try:
            settling = await handle.execute_update(FlowWorkflow.settled, SettledInput(run_id=run_id), id=update_id,
                                                   result_type=Settling)
        except WorkflowUpdateFailedError as e:  # the workflow ended while it waited: the run log says how
            if not (isinstance(e.cause, ApplicationError) and e.cause.type == "AcceptedUpdateCompletedWorkflow"):
                raise
            break
        if settling.state != "moving" and settling.run_id == run_id:
            break
        run = factory_runlog.get(run_id) or run  # follow the run to its new execution or its child
    fresh = factory_runlog.get(run_id)
    assert fresh is not None
    if fresh.ended:
        return {"run": run_id, "state": "failed" if fresh.result == "failed" else "ended", "result": fresh.result or ""}
    wait = flow.wait_of(fresh)
    if wait is None:
        return {"run": run_id, "state": "still"}
    return {"run": run_id, "state": "waits", "kind": wait.kind, "step": wait.step, "says": wait.says, "asks": wait.asks,
            "since": wait.since, "command": brief.command_for(wait, fresh)}
```

## Principles

- principles.reuse: Reuses 781's mechanisms (`wait_condition`, the `answer` Update, `build_current`, `move_upkeep`, `resume` take-over, `keep_waits`, the reminder of a person's wait), `flow.waiting`, `brief.wait_marks` and `brief._wait_of`'s reading (780 and before), the run log's `data` and its `BEGIN IMMEDIATE` writes, `Vitals.parts`, `ops.pollers`, `fanout`, the `Liveness` interceptor's place, the engine's existing CLI commands (`factory engine flow run`, `answer`, `stop`), `on_engine`'s liveness bound, `discuss` for a person's own session, and Temporal's Activity pause, heartbeat details, child workflows with fixed ids, Updates with ids, and visibility (`TemporalReportedProblems`, `TemporalPauseInfo`, deployment versions); weighed and not taken: a Signal for `settled`, a new executor flag, Temporal-side counters, a pause of our own, a polling watch, a run-log attempt counter, a lock or a visibility check for the build waiter. New only where none fits: `wait_of` (four readers disagreed), `settled`, `StepErrors`, the `runs` health part, the pause mark (faces cannot ask Temporal).
- principles.a-flow: Every change is the one table's action and a workflow's step: pause and unpause are actions (like `flow-stop`), an answer is the `answer` Update, a session's start is the `flow-run` action, the watch is a read; the pause becomes a wait of the workflow through its own Signals; nobody is notified by engine code, and a department may listen to `run.late`, `run.waiting` or `run.ended` with a flow of its own.
- principles.generic: No subject, project or flow is named: `wait_of` never reads `run.target`; `_freed` tells every subject; the child, the pause, the build wait and the health part hold for any flow and any workflow type; the factory's own use is one project among them.
- principles.root-cause: The cause was a wait modelled as the end of a workflow, an answer that was not atomic, and a second, session-only way of running; the class is fixed by one workflow per run, one Update, one reader of waits and one executor, and the old paths are deleted, not kept beside the new.
- principles.simple: Each part answers a stated ask of 27 Dec; dropped: `tell-waiting`, `notify`, L1 to L4, the other starter alerts; no retry count, no timeout and no poll are added; the session executor, `runs_in`, the build-waiter folder, the answer trigger and the `factory sdlc run` commands that only wrapped an engine action are removed: one CLI spelling per action.
- principles.prior-art: Temporal's approval pattern, message passing, versioning, upgrade on continue-as-new, child workflows, activity pause and unpause, heartbeat details across attempts, Update ids, limits, timers, search attributes, and the FamilyOffice children (`vault_folder_sync_workflow.py:143`, `cos_session_workflow.py:244`) as the principal named them; each taken or left in the tables above and in 781.
- principles.scales: One workflow shape for any number of runs (781's tests 18, 19 hold it); a new wait kind is one entry of `runlog.HOLDS`; a new subject kind needs no code in `wait_of`, `_freed` or the health part; the health read asks visibility, so its cost does not grow with open runs, and describes only what it reports, under the engine's own concurrency setting.
- principles.a-setting: `[waits] remind` and `[waits] remind_after_seconds` (781) shown and changed on every face; the `executors` setting goes with its subject; no number is added: the pause adds no retry count (the retry exists only while a pause stands), the health part no threshold, the watch no timeout (each face's existing liveness bound).
- principles.one-owner: `flow.wait_of` owns whether a run waits (`brief._wait_of` folds into it; `brief.waits` and `runlog.why` ask it); Temporal owns the pause and the run-log mark is its projection, written where Temporal's state is learned and repaired by `reconcile`; the attempt a pause stopped lives in Temporal's heartbeat details; the run log owns the answer and the reminder count; the workflow's attributes, details and Queries are copies; the `build-wait/<key>` workflow is the only record of a start held behind the repo (the folder goes); `STEP_ACTIVITIES` is declared once.
- principles.one-pattern: Pause and Unpause are the run page's existing action forms (`flow-stop`'s pattern); the health part is a row of `Vitals.parts`; a paused run shows by the board's waiting mark with its word; the inbox's offer per kind is one table in `brief` both inboxes read; the pages are looked at through their existing samples (`/sample/run`, `/engine`).
- principles.decision-first: REVIEW.md opens with the verdict and the one decision (split `[S]` or not, with its recommendation) in "What This Does", before any file list; the long tables stay here.
- principles.no-magic-values: no timeout, count or threshold is chosen: the retry follows a pause (state), the health part follows Temporal's reported problems and pollers (facts), `watch` waits on the workflow's state and each face's existing bound, reminders follow the run log's history (781), concurrency is the engine's setting, versions are pinned exactly, tests skip time, derive their counts from settings and never sleep.
- principles.code-over-agent: No agent step is added or changed; every part here (pause, watch, health, migration, the wait reader) is code; `watch` returns the wait's facts and the exact command that answers it, so the `run` skill's agent only asks the principal what the wait asks and runs that command with the reply.

## Constraints & Verification

- Names: `flow.wait_of`, `flow.WaitOf`, `flow.WAIT_KINDS`; `runlog.paused`, `runlog.Pause`, `runlog.pause`, `runlog.pause_stopped`, `runlog.unpause`, `runlog.event_wait` (was `runlog.wait_of`); `brief.command_for`; `ops.pause_run`, `ops.unpause_run`, `ops.pause_preview`, `ops.watch_run`, `ops.stuck_runs`, `ops.Stuck`, `ops.deployment_versions`, `ops.last_task_failure`, `ops.runs_without_workflow`, `ops.build_waiters`; `STEP_ACTIVITIES`, `PAUSABLE`, `StepErrors`; Update `settled` (`SettledInput`), Signals `step_paused` and `step_unpaused` (`PauseNote`); workflow id `build-wait/<key>`; actions `flow-pause`, `flow-unpause` and the read `flow-watch` (`Read.still`); part `runs`, `Vitals.runs_why`; error types `Paused` (retryable) and `Lost` (non-retryable); search attribute `FactoryWait`; event `run.late`. Messages take one object (`workflows.one-input`).
- Every exception the step activities raise, except `Paused`, is non-retryable, whatever its type (`StepErrors`). A test runs a step that raises a plain exception and sees one try, ended with its own cause and not counted as lost; a test lets a heartbeat time out and sees `Lost`, counted once by `is_lost` (test 29).
- Budgets added to 781's: an execution holds at most one `settled` and one `answer` Update in flight (Update ids, test 32); a standing pause adds one timer (its reminder) and two Signals per pause; the health read is a fixed number of visibility queries plus one describe per run it reports (test 36).
- Workflow code reads no settings and no files; `Settling`, `SettledInput`, `PauseNote`, `WaitFacts` and `AnswerInput` carry no flow definition or revision.
- `wait_of` never reads `run.target` or `run.subject`; nothing outside it decides that a run waits (781's test 14 as amended, for every kind).
- A handler never continues as new; `settled` returns when `ending` is set, so it never blocks a move, and `watch` asks again on `moving`.
- `pause_run` pauses a step activity only; with none running, on an ended run or a run with no workflow it says so and changes neither the run log nor Temporal. `unpause_run` decides from Temporal's describe: on a run Temporal does not hold paused and with no mark it changes nothing and says so; a mark with no pause behind it is cleared and said.
- `workflows.timeouts` asks for a bounded retry policy: `PAUSABLE` has no attempt count, and its bound is stated and tested instead: a step activity is retried only while a person's pause stands (the previous attempt's heartbeat details say `paused_at`), so there is at most one retry per pause and none otherwise (tests 28, 29). The guard can only refuse as `Lost` or let the attempt go on; if it fails in any other way (a bug in it, a read it could not make), its error, like every error of a step activity but `Paused`, is made non-retryable by the worker's `StepErrors` before the server sees it, so a broken guard ends the step once with its own cause and no paid session starts (`StepErrorsTest.test_a_pause_guard_that_fails_ends_the_step_once_and_is_never_retried`). An attempt that never reaches the guard (a worker that dies before it) is bounded by the heartbeat, as every activity is, and starts no session; its next attempt meets the guard. A reviewer who wants a count in the policy too gets a chosen number with no signal behind it (rule 10).
- A standing pause is a wait for a person with 781's deadline path: reminded after the derived gap and `run.late` (test 40).
- A read of Temporal that fails (`stuck_runs`, `runs_without_workflow`, `build_waiters`, the pause repair of `reconcile`) is said, never turned into "none".
- The `runs` health part never changes the engine's `key`: a stuck run does not hold a deploy (test 36).
- The session executor leaves with no shim: no `session` value is accepted for a new run, `runs_in` is ignored by the loader and warned with its reason by `check` (a retired key, test 42), and the removed functions have no remaining caller (checked by the grep of checklist step 24). Closed runs keep their stored `session` value; nothing rewrites history.
- A run that cannot read what it needs stops visibly (781's table), and the new reads follow it: an unreadable pause mark shows "pause unreadable: reason" on the run, never "running"; a decision that cannot be read is `unread`, never hidden.
- Do not: add a second record of a wait; poll a Query from a face; choose a retry count, timeout or threshold; keep a path "for old runs" in new code; start a workflow from an answer; notify from engine code; name a project or a subject kind in any of it.
- Rules files changed are exactly the ones in the Files table: each factory flow and block loses its `runs_in` line, the `run` skill is rewritten and `hooks.json`'s guard gate loses the `driven/` folder; none gains a tool, permission or setting.

## Testing Approach

781's tests 1 to 22, 24 and 25 are built as 781's table says, with tests 10, 14 and 20 as amended in "What changes from 781" (file names as in the Files table above; 24 and 25 are the `waits` read and settings); 781's test 26 is dropped with the session executor, and tests 32 and 33 replace it. The tests below are the additions; each is real-workflow on a time-skipping server or `local_env` unless it is a unit test, with the real flow activities, and none sleeps: each step waits on a named event (a run-log write, a history event, a Temporal describe), never on a duration.

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 27 | A wait on any subject is one mechanism | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | runs on a task, an environment, a project and a support case wait for a person: each is Running with `FactoryWait`, answered by the same Update, tells `run.waiting` with `target` and `subject`, and reminds the same; `wait_of` returns the same shape for each |
| 28 | Pause stops the session and unpause continues it | `engine/tests/test_flow_wait.py` | integration (`local_env`, a stand-in agent that beats only when the test releases it) | pause a running step: the mark reads `pausing`; release one beat and wait on the mark reading `paused`; the held state is asserted from Temporal's describe (the pending activity is paused, its attempt unchanged), not from a window of time; unpause: the same session resumes, the mark goes and the step ends ok. Pause then unpause with the beat held until both calls return, then released: the attempt is unchanged and the step ends ok. Refusals, each leaving the run log and Temporal unchanged: pause with no running step, on an ended run, on a run with no workflow; unpause on a run not paused. Drift: `PauseActivity` refused leaves no mark; a pause that lands as the step completes leaves no mark (`flow_end`); a pause and an unpause made through the raw Temporal API reach the mark on the next beat and the resumed attempt; unpause works when the mark is missing; `reconcile` clears a mark with no paused activity |
| 29 | A retry that is not a pause is `Lost`; a failure is tried once | `engine/tests/test_flow_wait.py` | integration (time-skipping; the stand-in session's worker stopped so the server skips past the heartbeat timeout) | wait on the `Lost` activity failure in the history: it comes before the agent starts, and the flow counts it as lost once for its cause; a step activity that raises a plain exception is tried once, ends with that exception's type and message and is not counted as lost |
| 30 | Pause and unpause are offered on every face | `engine/tests/test_api.py`, `engine/tests/test_desk.py` | contract | `flow-pause` and `flow-unpause` are actions of the one table, so the API and the CLI call them; `pages.ACTIONS` offers both on the run page, with the note field on Pause |
| 31 | The hand-off child outlives its parent | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | a coalesced flow's run that reaches a person runs in `<prefix>/<run>` with `ABANDON` and a fixed id; the parent pass ends and the child keeps waiting; a second hand-off of the same run starts nothing |
| 32 | A session's run runs in the engine | `engine/tests/test_session_in_engine.py` | integration (`local_env`) | `factory engine flow run` starts an engine run and prints its id and plan; `factory engine flow watch` returns `state` `waits` with `kind`, `step`, `says`, `asks` and the exact `command`, which answers it; `watch` again returns `ended` at the end; a run that fails gives `failed`; a run that ends while a watch waits gives `ended`; an unknown run is refused; the engine off is refused with the reason and `factory sdlc run status` still reads the run log; the API face answers `still` at its bound for a run that keeps waiting; three watches abandoned in turn leave one `settled` in flight and the `answer` Update accepted |
| 33 | Open session runs are taken over, previewed first | `engine/tests/test_session_in_engine.py` | integration (`local_env`, run log fixture) | an open run with the old executor, waiting and not: the preview lists both ("taken over from a session"), nothing is started by the preview, `keep_waits` starts `resume` workflows that record the engine as executor, the second pass starts nothing |
| 34 | The old answer path is gone | `engine/tests/test_flow_engine.py`, `engine/tests/test_support.py` | unit, and integration (time-skipping) for the answers | `Trigger` has no `answer`, `FlowInput` no `answer_*` field; `flow-417.json`'s start input decodes into the new `FlowInput`; the new definition replays `flow-wait-answer.json`; two answers to a waiting run add no workflow execution, counted from Temporal's visibility (the proof that an older build's histories replay on their own build is `replay_check`'s, not a CI test's) |
| 35 | A start behind the repo is one waiter | `engine/tests/test_flow_engine.py` | integration (`local_env`, two builds) | a start held behind the repo runs as `build-wait/<key>` with `FactoryWait = build`; two starts of the same flow and subject sent together make one waiter, both answering its id; `move_upkeep` signals it with the other runs, it continues on the current build and starts the run under the start's own id, freeing `build-wait/<key>`; `engine/engine/behind.py` does not exist |
| 36 | An open run that cannot move is shown and never holds a deploy | `engine/tests/test_run_health.py` | integration (`local_env`, a worker that raises on replay; a build with no poller) | a failing workflow task and a pinned build with no poller each give `runs` `degraded`, naming the run id, its flow and why (the failing task's cause from its last `WorkflowTaskFailed`; the pinned build's hint names `factory engine reconcile`); a workflow with no run recorded is named by its id; a read that fails gives `unknown`; an earlier part that cannot be read leaves `runs` `unknown`, never absent; healthy otherwise; the engine's `key` stays `running` with a stuck run; with the setting `at_once.temporal` set low, its value plus one stuck runs are all reported while no more describes than the setting are in flight (counted by a wrapper at the client boundary); several stuck runs give one sentence with the count and the first run |
| 37 | The pins hold | `engine/tests/test_pins.py` | unit | `engine/requirements.lock` pins `temporalio` with `==`; the compose images of the server and admin tools are exact tags and equal each other |
| 38 | The reconcile preview is kept | `engine/tests/test_upkeep.py` | integration | the preview text for a store with waiting runs, an old session run and none; the same list as the started set |
| 39 | A support signal behind the repo waits for the build | `engine/tests/test_support.py` | integration (`local_env`, two builds) | a support signal taken while the repo is ahead waits with `FactoryWait = build`, and goes on after a deploy when `move_upkeep` signals `build_current` |
| 40 | A standing pause is a wait | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | `step_paused` sets `FactoryWait = paused` and the current details; after 781's derived gap the reminder runs and `run.late` is told; `step_unpaused`, or the step's end, unsets it and cancels the reminder |
| 41 | `wait_of` precedence, `unread` and the paused mark | `tests/test_flow.py` | unit (faces read `wait_of` through a stand-in, as 781's test 14) | a paused run with an open decision gives `paused`; a decision on a held run gives `person`; a `working` agent step gives None; a mark of an earlier step is ignored; `pausing` and `paused` give their two sentences; an unreadable mark gives "pause unreadable: reason"; an unreadable decision gives `unread`; the board, `task show` and the inbox mark a paused run waiting with the word "paused" and the inbox offers Unpause, not an answer |
| 42 | `runs_in` is ignored and warned | `tests/test_sdlc.py` (`RunsInGone`) | unit | a flow, a patch flow and a block that carry `runs_in` load with the key ignored, and `check` warns with its reason (`sdlc.RETIRED_KEYS`), as for every removed key; a start asking for the `session` executor is refused with its reason |
| 43 | The pause mark | `tests/test_runlog.py` | unit | `pause` writes `pausing` once and returns False when a mark stands; `pause_stopped` turns it `paused` and writes one with "Temporal's UI" when none stood; `unpause(step)` leaves another step's mark; `paused` tells an absent mark from an unreadable one |

Fixtures to reuse: those of 781 (`engine/tests/repo_fixture.py`, `test_flow_hold.py`'s time-skipping worker, `EngineCase` and `make_worker` in `test_flow_engine.py`, `worker_fixture.py`'s `Ends` and `current()`, `histories/flow-417.json`); the two-build fixture of 781 is shared by tests 35, 36 and 39. Tests 32 and 33 need the old executor's rows: written directly into the run log fixture, since `start` no longer makes one.

## Looks

```toml
[[look]]
id = "run-paused"
page = "/sample/run"

[[look]]
id = "health-stuck-run"
page = "/engine"
```

## Implementation Checklist

1. Modify `engine/engine/models.py`: 781's types, `Trigger` and `FlowInput` without the answer fields, `Carried.first_id`, `Settling`, `SettledInput`, `PauseNote`.
2. Modify `plugins/factory/sfactory/runlog.py`: `waits` by step, `late`, `wait_report`; `_change`, `Pause`, `paused`, `pause`, `pause_stopped`, `unpause`; rename `wait_of` to `event_wait`; `why` asks `flow.wait_of`; `start` takes no executor; delete `drive`, `driven`, `driven_dir`.
3. Modify `plugins/factory/sfactory/flow.py`: `WaitOf`, `WAIT_KINDS`, `wait_of` with the body of `brief._wait_of`; `answer_refusal` asked by `flow_answer`; delete `session_next`, `block` and the session branches that have no caller.
4. Modify `plugins/factory/sfactory/brief.py` and `plugins/factory/sfactory/starts.py`: `waits` and `waiting_runs` call `flow.wait_of` and `_wait_of` goes; `command_for` and the table of what each kind offers; the engine's answer command; one place a run begins.
5. Modify `plugins/factory/sfactory/sdlc.py`, `plugins/factory/sfactory/config.py`, `plugins/factory/sfactory/settingskinds.py` and `plugins/factory/sfactory/bindings.py`: `factory sdlc run` keeps `status` and `outputs` only; `runs_in` is ignored by the loader and warned by `check` (`sdlc.RETIRED_KEYS`), and the `executors` kind leaves; `[waits]` settings enter.
6. Modify `plugins/factory/sfactory/cli.py`, `plugins/factory/sfactory/doctor.py`, `plugins/factory/sfactory/guard.py`, `plugins/factory/sfactory/runner.py`, `plugins/factory/sfactory/delivery.py`, `plugins/factory/sfactory/outputs.py` and `plugins/factory/hooks/hooks.json`: the engine's commands only, the inbox's offer per kind; the driven-run guard and its `driven/` gate go.
7. Modify `engine/engine/attributes.py`: `WAIT` in `KEYS`.
8. Modify `engine/engine/workflows/flow.py`: 781's wait, Update, moves and `FactoryWait`; `STEP_ACTIVITIES`, `PAUSABLE`, `is_lost`; `_until` with kinds; `settled` and its validator; `step_paused`, `step_unpaused` and the pause's reminder; the child hand-off; the `build-wait/<key>` child; delete the `answer` trigger branch.
9. Modify `engine/engine/worker.py`: `StepErrors` beside `Liveness`.
10. Modify `engine/engine/activities/agent.py` and `engine/engine/activities/flows.py`: the heartbeat-details guard, the paused exit and the two Signals; `flow_answer`, `flow_resume` (takes a session run over), `flow_wait`, `flow_remind`, generic `_freed`, `flow_end` clearing the step's mark, `flow_start` with no waiter record.
11. Modify `engine/engine/activities/support.py` and `engine/engine/workflows/support.py`: no `behind` call; the build wait sets `FactoryWait` `build`.
12. Delete `engine/engine/behind.py` and `engine/tests/test_behind.py`.
13. Modify `engine/engine/ops.py`: `answer_flow` as one Update; `runs_without_workflow`, `keep_waits`, `move_upkeep` for every workflow type, the pause repair in `reconcile`; `pause_run`, `unpause_run`, `pause_preview`; `watch_run`; `Stuck`, `stuck_runs`, `deployment_versions`, `last_task_failure`; `build_waiters`; `set_current` tells nobody; delete the flow editor's Runs-in field and its change, `FlowView.engine`, `runs_in_own`, `default_runs_in` and the palette's `runs_in` filter.
14. Modify `engine/engine/schedules.py`: the engine-start check goes.
15. Modify `engine/engine/health.py`, `engine/engine/api.py` and `engine/engine/cli.py`: the `runs` part and `runs_why` outside `key`; the actions, `Read.still` and the `flow-watch` read; `factory engine flow pause`, `unpause`, `watch`, and `run` printing the run id and plan.
16. Modify `engine/engine/desk/pages.py`, `engine/engine/desk/samples.py`, `engine/engine/desk/server.py`, `engine/engine/desk/inbox_pages.py` and `engine/engine/desk/overview.py`: Pause with its note, Unpause, the refusal and the board's paused mark; the inbox's offer per kind; the engine page's stuck table; the samples; `still` at the bound; no executor branches.
17. Modify `engine/engine/discuss.py`, `engine/engine/support/service.py` and `engine/engine/support/adapters.py`: no executor check.
18. Modify `plugins/factory/sdlc/catalog.toml`: `run.late`, the generic `run.waiting` and `run.ended`.
19. Modify every flow and block file in the Files table that names `runs_in`: delete the line.
20. Modify `plugins/factory/skills/run/SKILL.md`: start, watch, ask, answer through the engine's commands.
21. Create `engine/tests/test_flow_wait.py`, `engine/tests/test_flow_limits.py`, `engine/tests/test_session_in_engine.py`, `engine/tests/test_run_health.py`, `engine/tests/test_pins.py` and the two histories; modify `engine/tests/test_flow_engine.py`, `engine/tests/test_support.py`, `engine/tests/test_upkeep.py`, `engine/tests/test_every_face.py`, `engine/tests/test_api.py`, `engine/tests/test_desk.py`, `tests/test_runlog.py`, `tests/test_flow.py` and `tests/test_sdlc.py`.
22. Modify each test file in the Files table that builds a session run or a flow with `runs_in`: engine runs and flows without the line.
23. Modify `docs/factory-toml.md`, `docs/factory-sdlc.md`, `docs/designs/engine.md` and `docs/designs/safe-deploys.md`.
24. Run `git grep -nE "runs_in|KNOWN_EXECUTORS|session_next|driven_dir|runlog\.driven|behind\.|_wait_of|answer_step|answer_note|START_COMMANDS|starts\.allowed|sdlc run (start|next|answer|stop)"` and remove every remaining caller outside the closed-run history and this design.
25. Run the preview of `factory engine reconcile --preview` against this machine's run store and keep its output with the run's outputs.
26. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [x] `engine/engine/workflows/flow.py`: a run that waits for a person or an agent's question is a Running workflow until it ends, with `FactoryWait` set only while it waits; every wait kind sets it, a standing pause included (tests 1, 2, 10, 27, 40).
- [x] `engine/engine/ops.py` `answer_flow` sends one Update and starts no workflow; two answers give one record; a lost result never leaves the wait stuck; a run waiting with no workflow is opened by `reconcile`, previewed first (781's tests 3 to 6, 13; tests 34, 38).
- [x] `flow.wait_of` is the one reader for every kind and subject, with a fixed precedence and an `unread` answer; `brief.waits` and `runlog.why` ask it; `run.waiting` and `run.ended` reach every subject (tests 14, 27, 41).
- [x] A person pauses and unpauses a running step through Temporal's Activity pause on the Desk, the API and the CLI; Temporal owns the pause and the run-log mark follows it from any source; the session stops and its work resumes; a standing pause is reminded; any other retry is `Lost` and any other failure is tried once (tests 28, 29, 30, 40, 43).
- [x] A coalesced flow's waiting run is an abandoned child with a fixed id; the other sites are audited in the design (test 31).
- [x] No run executes anywhere but the engine; a session starts, watches and answers its run through the engine's commands, and `watch` returns the wait and the command that answers it; open old session runs are taken over and previewed; a flow, patch flow or block that still carries `runs_in` loads, the key is ignored and `factory sdlc check` warns with its reason (tests 32, 33, 42).
- [x] The old answer trigger and its fields, `engine/engine/behind.py` and `runs_in` are gone; a start held behind the repo is one `build-wait/<key>` waiter however many starts arrive, and a support signal waits for the build the same way (tests 34, 35, 39).
- [x] An open run that cannot move, and a pinned build with no worker, show in the engine's health on every face, named by run and cause, without holding a deploy (test 36); the SDK and server versions are pinned exactly (test 37).
- [x] 781's budgets and reliability tests hold (781's tests 15 to 22, test 20 as amended); lateness is derived from past waits and reminds on a durable timer (781's tests 9, 17, 24, 25).
- [ ] The run page, the inbox item of a paused run and the health part have no sideways scroll at phone width and read in both themes (look:run-paused, look:health-stuck-run).
- [ ] The two approved waivers are in the design in full (the Standing waivers quote), and are set on `factory/config` by the person at the merge (practice-set); none is kept in the checkout. No rules file grants a tool, permission or setting; no AI attribution anywhere. Seen at the merge approval.

## Open Questions

- [x] Upgrade on continue-as-new (preview). Decided by the principal on 27 Dec: adopt, with the SDK and server pinned (test 37).
- [x] Activity pause. Decided: built here (section "Activity pause").
- [x] Notification. Decided: none by default; `tell-waiting` and `notify` are dropped; `run.late` stays an event any flow may listen to, because the reminder's timeout path needs it and it costs nothing when nobody listens.
- [x] Child workflows. Decided: used; the hand-off, the build wait and the audit of every site.
- [x] Waits on every subject. Decided: one mechanism (`wait_of`, `_freed`, the same Update).
- [x] Runs in a session. Decided: everything moves to the engine; how a session drives and watches is "Runs in the engine".
- [x] Later tasks. Decided: L5 and L6 and the open-workflow guard are built; L1, the rest of L2, L3 and L4 are dropped for now.
- [x] Split `[S]` (runs in the engine) into a second task? It touches about 150 files, mostly one-line edits to flows, blocks and test fixtures, and it depends on `[P1]`: its watch is the `settled` Update, which reads 781's open wait, so a split-out `[S]` follows `[P1]` to `[P4]`. Recommended: do not split, because a split leaves two wait mechanisms between the two tasks and this task's acceptance refuses that; if review finds the size unmanageable, split `[S]` out (the files tagged `[S]`), blocked by this task. An unattended run never runs `factory task new`. Decided (the principal's answer 6 of 27 Dec stands): no split; keep the `[S]` edits one line per flow, block and fixture.
- [x] Temporal's pause when a step's retries are all non-retryable but `Paused`: the design assumes the server holds the retry of a paused activity and runs it on unpause (781 cites the page: "stops scheduling retries"), and that the beat the activity sends after the pause's cancel is kept as the next attempt's heartbeat details. Recommended: the build proves both first with test 28 on the dev server (SDK 1.38.0, server 1.32.3); if the server behaves otherwise, the build stops and reports it, and the fallback is the `interrupted` path (`flow_end` records the step interrupted and `flow_next` runs it again) held by the run-log pause mark, which changes this section only. Decided: prove first with test 28; the `interrupted` fallback is right if the server behaves otherwise. Pause, unpause and reset need server 1.28.0 or later (Public Preview), so the pins and test 37 make it safe; unpausing an activity that is not paused has no effect.
- [x] The visibility attributes the design reads (`TemporalReportedProblems` for a failing workflow task, `TemporalPauseInfo` for a paused activity, `TemporalWorkerDeploymentVersion` for a pinned run) on the pinned server 1.32.3. Recommended: the build confirms each with tests 28 and 36 before building on it; if one is missing on the pinned server, the build stops and reports which, because the fallback (a describe of every open run) is the cost the health read was changed to avoid. Decided, with two corrections: (a) `TemporalReportedProblems` is set only after repeated workflow task failures (five by default, the server's dynamic config), so test 36 fails the task that many times or lowers the threshold; (b) if the pinned server cannot list paused activities by `TemporalPauseInfo`, the build does not stop: `reconcile` describes the open runs that carry a mark. The stop-and-report rule stays for `TemporalReportedProblems` and `TemporalWorkerDeploymentVersion`.
- [x] `run.waiting` and `run.ended` lose the `task` key (replaced by `target` and `subject`). Recommended: yes; no flow of the factory reads `task` (dispatch listens to the events as nets), and the build greps every project flow shipped to confirm. Decided: yes, with the grep of every shipped flow; `sdlc check` names `target` and `subject` as the replacement.
- [x] Files the build changed outside the Files table. Each follows from a change the table names: `engine/engine/actions.py`, `plugins/factory/sfactory/dispatch.py` and `plugins/factory/sfactory/flowsteps.py` (`starts.check` and `flow` lose the executor argument); `plugins/factory/sfactory/engine.py` (`reads_change` goes with its one caller, the session's config check); `plugins/factory/sfactory/confighome.py` (the `[waits]` section's home); `plugins/factory/sfactory/stores.py` (the `driven` and `builds` places go with `runlog.driven_dir` and `behind.py`); `engine/engine/activities/__init__.py` (`flow_remind` registered) and `engine/engine/workflows/__init__.py` (`BUILD_CURRENT`, the workflow types `move_upkeep` signals); `engine/engine/desk/design_page.py` (its sample `FlowView` without `engine`); and the tests that built session runs or named the old answer path (`engine/tests/worker_fixture.py` gains `settled`, which waits for a run to settle at a person's wait as the old answer workflow's end did; `test_flow_hold`, `test_step_waits`, `test_support_ops`, `test_activities`, `test_retried`, `test_endings_faces`, and `tests/test_backlog`, `test_board_waits`, `test_catch_up`, `test_dispatch`, `test_flow_retries`, `test_isolation`, `test_retry_rule`). Recommended: accept; none adds a rule, a tool or a setting beyond the design's. Departure: four files of the Files table were not changed because nothing in them needed it: `engine/tests/test_every_face.py`, `engine/tests/test_production.py`, `tests/test_ci_suites.py`, `tests/test_reports.py`.
- [ ] Decisions the build took that the design did not spell out. (a) `answer_flow` sends a `settled` Update before the `answer`, so an answer that comes between the run log's write and the workflow's wait is held, never refused; a coalesced run's answer first lets the `/one` pass finish its hand-off. (b) A coalesced flow's own run news (`run.waiting`, `run.ended` of its own runs) does not start it again (`flow.listeners`): it loops otherwise. (c) `Carried.trigger` keeps what began a pass across a move, so a moved run records its real trigger, never `moved`. (d) `flow-unpause` has a preview (`ops.unpause_preview`), as every confirmed action of the table. (e) The step model's unset choice reads "Default (the agent's own)" when neither the block nor the catalog names one, where it read "Your conversation". (f) `Lost`, `Paused` and the answer's `Refused` carry ending records (`engine.silent`; the fallback with the step named; `flow.move_refused`). (g) `sdlc check` refuses a flow that listens to `run.waiting`, `run.ended` or `run.late` and reads `{"data": "task"}`, naming `target` and `subject` as the replacement (no shipped flow does). Recommended: accept each.
- [ ] Machines keep `driven/` and `builds/` folders under the factory's state that nothing reads now. Recommended: a retired-places list the upgrade prunes, a small follow-up task; left alone they cost nothing.
- [x] Tests of the Testing Approach, built in this change after the person's approval (approve-2: "the five missing acceptance tests written here"), so the first, the hand-off, the runs-in-the-engine, the old-answer-path and the budgets criteria are ticked on tests in the tree. Built at the review: test 29's plain failure tried once (`test_flow_hold.StepErrorsTest`), 40's reminder and its cancel at unpause, 781's reminder once per gap and its count over a move (`test_flow_hold.FlowHoldTest`, time-skipping), 28's refusals, reconcile repairs and the held-beat case (`test_flow_wait.Pauses`), 32's abandoned watches, failed run, end while watching and the API's `still` and engine-off answers (`test_flow_wait.Watches`, `test_api`), two questions in one attempt and an agent's question handed to the child, 781's 2 (`test_flow_wait.TwoQuestionsInOneAttempt`, `HandOff`). Built after it: 10 for every kind, spend, place, event, person and build (`test_flow_hold.FlowHoldTest.test_every_kind_of_wait_sets_factorywait_and_the_status_and_unsets_both_once_it_moves_on`); 27 for a project, a task and an environment (`test_flow_wait.EverySubject`); 31's second hand-off (`test_flow_hold.FlowHoldTest.test_a_second_hand_off_of_the_same_run_starts_nothing_and_the_child_waits_on`); 35 and 39 on two builds (`test_flow_limits.StartBehindTheRepo`, `SignalBehindTheRepo`); 781's 6 (`test_flow_hold`, `..._result_is_lost_once_...`, `..._lost_twice_...`); 781's 17 to 20 (`test_flow_limits.Budgets`, time-skipping), 21 (`test_flow_limits.NoSilentFallback`) and 22's query count (`tests/test_flow.py`, `WaitOfTests`). Two of them meet what the time-skipping server can do, not more: 17's laptop sleeps past one gap, not ten, because that server stops its clock at a task no worker takes (the history is the same however long the sleep: one due timer), and 18's continue-as-new is the server's suggestion made true on day 30 where the workflow reads it (`workflow_is_continue_as_new_suggested`), as that server does not suggest one. 19's reconcile count is `test_upkeep`'s (a real run log); 21's unreadable history is the run log the wait is written to, so it fails the wait's own write (retried by Temporal), not a fallback. Not built: 781's 7 (an answer in flight while the run moves or ends), which no criterion names; held meanwhile by the answer's `Moving` refusal and `_go_on_as_new` draining every handler before it moves (`test_flow_engine`'s move tests). Recommended: accept; 7 in a follow-up task blocked by this one.
- [x] `runs_in` is retired, not refused (the review's finding): a flow, patch flow or block that still carries it loads, the key is ignored and `factory sdlc check` warns with its reason (`sdlc.RETIRED_KEYS`, `RunsInGone` in `tests/test_sdlc.py`), as every removed key is, so one stale line never stops a project. The runs-in-the-engine criterion and test 42's row now say "ignored and warned", what `RunsInGone` asserts (the right behaviour for a consumer's own flows). Decided at the merge question (build 12): accept.
- [x] Standing waivers in the project's workflows addendum (`.factory/practices/workflows.md`, row 200). Answered by the person (approve-2): write it with exactly two waivers, each naming its one case and why the rule's purpose is still met. Written: (a) `workflows.timeouts` for `PAUSABLE` only: the bound is the pause guard every step activity runs first (`steppause.after_pause`, or `lost` for a bare session), held by `EveryStepActivityIsBoundedByThePauseGuard`; a paused step is itself a wait that says who paused it and since when and reads late like any other (`tests/test_flow.py`, `test_a_paused_step_is_a_wait_saying_who_and_since_and_reads_late_like_any_other`); (b) `workflows.human-deadline` for a wait whose person set `[waits] remind = false` only: its lateness is still derived from state when read and shown in every face through the one reader (`flow.wait_of`'s `late`, `flow.late_words`; `test_a_wait_reads_late_after_its_window_from_state_with_no_reminder_sent`: late after its window, no reminder sent). Practices are read from the default branch, so the addendum applies once this change is merged.
- [x] Lateness has one owner, `flow.late_after(run, step, waits, window_days)`: its one signature takes the project's `[waits]` (read by `flow.run_waits` at the run's pinned pair: through the engine's view of the project, `ops._resolver`, the same read `merged` makes, or as committed in `flow.run_root`, the run's checkout or the engine's registered repo of its project), so no caller judges without them: a person's `remind_after_seconds`, else the longest past answer time in the history window, else the window itself. The engine's reminder gap (`_gap`, through `flow.remind_gap`: 0 and "reminders off" when a person turned them off) and every face's lateness (`wait_of` keeps the gap as a fact, `WaitOf.gap`; late is read against the clock as a face draws, `WaitOf.is_late`, said by `late_words`) read it with the same inputs, so a wait with reminders off, and a standing pause, read late from state with no timer. A since, settings or engine.toml that cannot be read leave a wait unjudged, never late. Held by `WaitOfTests` in `tests/test_flow.py` and `LatenessHasOneOwner` in `engine/tests/test_flow_wait.py`. Recommended: accept.
- [ ] The watch's API path is `/runs/{id}/watch`, not `/runs/watch` as the Code Examples show: `/runs/watch` was taken by the `run` read's `/runs/{id}` (a watch answered "no such run"), found by the API test of the `still` answer. Recommended: accept.
- [ ] Holds (a run place, an event, the spend switch) stay listed in the Inbox beside decisions and pauses, counted apart and said as going on by themselves, so a person sees why a run is not moving in the one list of waits. Recommended: keep them listed; a later change may fold them under one line if the list grows long.
- [ ] `GET /api/v1/health` says the `runs` part beside `services`, never in it (`{"runs": {"state", "says"}}`; `services` is every part `vitals` makes but `health.RUNS`, so a part added later gates a deploy without a second list): the generic probe (`sfactory/deploy/health.py`) calls the instance degraded when any service is not healthy, and the factory's `[deploy]` reads `parts = "services"`, so a stuck run, or a read of them that failed, inside `services` would have held the deploy that fixes it, against "never holds a deploy". `Vitals.parts` still carries `runs` on every face; `engine/tests/test_health.py` shows the probe stays healthy with a stuck run and with a failed read. Recommended: accept.
- [ ] Decisions the build took at the merge question's findings (build 12). (a) The run page reads its wait as a kept reading, `run.wait` (`ops.run_wait`, keyed by run id, a local reader beside `run.waits`), which its live part names; its value holds facts only (since when, the gap it is judged by, how often reminded), so it passes 786's `ClockTest`, a reminder recorded is a new version that is pushed, and the page says late from those facts as it draws. (b) `WaitOf.late` became a fact and a reading of it: `gap` (kept) and `is_late()`/`late` (read against the clock), with `unread`, the state an unreadable wait is decided by (its `word` is for display only). (c) `flow.run_root`: a run the engine started records no checkout, so its project is read from the engine's registered repo (`engine.repo_of`, split out of `checkout_of`); `decision_item` reads it the same way, where it read the process's own folder. (d) `flow.pause_refusal` words the pause refusal with its subject for the preview and the /design sample alike. (e) `release-waits` ("Going back" under Migration) is a new action of the one table, so the API and `factory engine do` reach it. Recommended: accept each.
- [ ] Decisions the build took at the review bar's findings (build 13). (a) Lateness is said from facts as a moment, never a verdict worked out from the clock: `flow.late_of` gives "late: reminded n times", or the moment a wait is or turns late (`WaitOf.late_at`) with its word, as build 15 corrected it (below); a page draws that moment through `ui.clock` (`pages.late_html`), a terminal through `flow.late_words`, so a page left open is never untrue and nothing needs pushing as a gap passes (the `remind = false` case included). The inbox item keeps the facts (`gap`, `reminded`, `since`; `flow.item_wait` rebuilds the wait from them), never the words, so the `inbox` reading's version does not move with the clock. (b) Going back is the workflow's own `release` Update, its release kept in the memo and respected by `runs_without_workflow` (the "Going back" paragraph). An answer after a release is refused as `Refused` with why ("released for an older build"), not as `Moving`: `Moving` makes a face follow the run to a new execution, and there is none on this build. (c) `flow.ANSWER_KINDS` names the kinds a person answers, once; `PERSON_KINDS` and `WAIT_KINDS` are built from it. (d) A wait's gap is judged once, by `flow.wait_gap`, for the engine's reminder (`remind_gap`) and every face (`late_after`) alike: `[waits]` that cannot be read give the history window and the reason, because a wait that long is late by any history the engine could hold, so no number is made up, the engine reminds by that window and every face says late by it, and neither leaves the wait silent; only a `since` or an engine.toml that cannot be read leaves the wait unjudged (`flow._judged`: nothing is claimed). Recommended: accept each.
- [x] The dev server the engine's tests run on is not pinned (build 14, from the checks): `local_env` started the SDK's `default` dev server, which temporal.download moves (CLI 1.10.2, server 1.32.3, then CLI 1.11.0, server 1.33.0 on CI). Decided by the person at review gate 8: pinned in this change. The SDK can name a CLI version, never the server's, so `factory_runtime.testing.binaries.DEV_SERVER` names CLI `v1.10.2` (it embeds server 1.32.3), `servers.local_env` passes it as `dev_server_download_version`, `expected`, `prune` and the sweep's `SERVER_NAME` follow the file name the SDK gives a fixed version (`temporal-v1.10.2`, read from sdk-core's `ephemeral_server`), and test 28's `get_system_info` assertion is back: it fails when that server is not the compose tag ("Version pins"). This box cannot reach temporal.download, so CI is the first to download the tag; the tests here ran on the same CLI 1.10.2 executable under that name.
- [ ] Decisions the build took at review gate 8's findings (build 15). (a) A wait not yet late never carries the word late: the one owner (`flow.late_of`, `flow.late_word`) says "due" and the moment before it, "late since" and the moment after it, and "late: reminded n times" once the engine reminded; the CLI says it as it prints, and a page draws the word with the moment and both words (`pages.late_html`: `data-turns`, `data-due`, `data-late`), which the page's one script switches when the moment comes, by one timer set for that moment (never a poll; the banned-timer rule forbids fetch timers and intervals, which this is not), so a page left open stays true and the kept readings still hold facts only. The run page's row is "Lateness" ("Late: due 15:00" would contradict itself). The /design samples are fixed at 1 Dec 2026, so they show "late since" and the reminded form; "due" is held by `WaitOfTests.test_a_wait_is_due_before_its_moment_and_late_since_after_and_never_late_before` and `LateWordTest` (tests/test_page_scripts.py). (b) A release is taken back by a new action of the one table, `take-back-release` ("Going back"). (c) Files changed outside the Files table, each following from a finding: `runtime/factory_runtime/testing/binaries.py`, `runtime/factory_runtime/testing/servers.py`, `runtime/README.md`, `runtime/tests/test_binaries.py`, `runtime/tests/test_test_servers.py` (the dev server pin); `engine/tests/test_run_health.py`, `engine/tests/test_pins.py` (their docstrings); `tests/test_page_scripts.py`, `engine/tests/test_live_desk.py`, `engine/tests/test_agent_question_waits.py`, `engine/engine/desk/samples.py`, `docs/factory-toml.md` (the late words). Recommended: accept each.
- [ ] Decisions the build took at review gate 10's findings (build 17). (a) The dev server's version is the caller's, never the kit's: `binaries.DEV_SERVER` is gone; `servers.local_env` passes `dev_server_download_version` through (none: the SDK's own `default`), and `binaries.expected`, `check`, `provision` and the CLI (`--dev-server VERSION`) take it. The engine's pin is `x-dev-server` in `engine/infra/docker-compose.yml`, beside the server tag it must equal, read by `engine/tests/devserver.py` (new: `pinned()`, `local_env`, and `python -m tests.devserver provision|check` from engine/), through which every engine test starts its dev server. `prune(keep)` removes only downloads the SDK named by another version of itself, never a named one or a `temporal-v<version>` pin. This supersedes where build 14's decision put the pin. (b) `.factory.toml` (row 206) and the box probe need the engine's pin too, and this step may not write either: until they do, a new worktree's setup provisions the SDK's `default` dev server and the test server (what the runtime's own tests use) but not the engine's pinned CLI, so engine tests that start a dev server inside the box cannot download it (outside the box, in the flow's test step and CI, they download it). Recommended: approve row 206 (the setup line it names), and the person adds `(cd engine && python -m tests.devserver check)` to `[agent.sandbox] must_run` in factory/config's `.factory/settings.toml` beside the kit's `binaries check` (a live setting, through `factory settings`). Answered by the person (build 18): row 206 approved, the one line written at the end of `[worktree] setup` and nothing else in that file; the `must_run` line is the person's, set through the settings action at the merge.
- [ ] Decisions the build took at the merge page's six findings (build 19). (a) Each is answered in build.md by its file; the code ones: the release timeout line tells the person what to do (`ops.release_waits`), `GoingBack` holds the failed take-back read (`test_a_take_back_whose_read_fails_opens_nothing_and_logs_nothing`), and the pause guard every step activity runs first is held by `EveryStepActivityIsBoundedByThePauseGuard` (both directions: each activity in `STEP_ACTIVITIES` starts with `after_pause`, and each activity scheduled under `PAUSABLE` is named there). (b) The dev server pin's comment beside `x-dev-server` names the test that holds it (`Pauses.test_these_tests_run_on_the_pinned_server_which_lists_a_paused_step_by_its_pause_info`). Recommended: accept each.
