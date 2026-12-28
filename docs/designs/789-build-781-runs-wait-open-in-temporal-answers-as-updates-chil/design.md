# #789: Build 781: runs wait open in Temporal, answers as Updates, child workflows, Activity pause, one wait mechanism for every subject, all runs in the engine

**Design:** drafting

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
(each loses its `runs_in` line; no grant is added), `plugins/factory/skills/run/SKILL.md` (the skill is rewritten for `[S]`)
and no other (`.factory.toml` and `.factory/` are not changed).

| # | File | Action | Description |
|---|---|---|---|
| 1 | `engine/engine/models.py` | Modify | [P1] `AnswerInput`, `Answered`, `WaitFacts`, `Carried`, `FlowInput.carried`, trigger `moved`; [G] `WaitFacts` for every subject; [S] `Settling`; [L5] the trigger `answer` and the fields `answer_step`, `answer`, `answer_note` leave `FlowInput` |
| 2 | `engine/engine/workflows/flow.py` | Modify | [P1] [P2] [P3] 781's wait, `answer` Update, moves by continue-as-new, `FactoryWait`; [G] every wait kind sets `FactoryWait`; [C] the hand-off child; [S] the `settled` Update; [L6] a start behind the repo waits in `_until` with `FactoryWait` `build` and no folder; [L5] the answer trigger branch goes |
| 3 | `engine/engine/activities/flows.py` | Modify | [P1] `flow_answer`, `flow_resume` (also takes a session run over), `flow_wait` (`WaitFacts`); [P3] `flow_remind`; [G] `_freed` tells every subject, not only a task; [L6] `flow_start` records no waiter |
| 4 | `engine/engine/activities/agent.py` | Modify | [A] a cancel whose `cancellation_details().paused` is true stops the session cleanly and raises the retryable `Paused` error; the retry that follows resumes the step's own session |
| 5 | `engine/engine/ops.py` | Modify | [P1] `answer_flow` is one Update; `runs_without_workflow`, `keep_waits`; [P2] reconcile checks `FactoryWait`; [P4] `move_upkeep` also moves flow runs, at every reconcile; [A] `pause_run`, `unpause_run`, `pause_preview`; [S] `start_run` for a session's start and `watch_run`; [H] `stuck_runs`; [L6] `set_current` no longer tells a folder |
| 6 | `engine/engine/behind.py` | Delete | [L6] the build-waiter folder (`state/builds/waiting`) and its lock: a run waiting for the build is found by `FactoryWait` |
| 7 | `engine/engine/attributes.py` | Modify | [P2] `WAIT` (`FactoryWait`) in `KEYS` |
| 8 | `engine/engine/health.py` | Modify | [H] part `runs`: an open run that cannot move (a failing workflow task, a pinned build with no poller) is `degraded`, naming each run and why |
| 9 | `engine/engine/api.py` | Modify | [P1] the `reconcile` preview; [P2] the waiting read; [P3] the `waits` read and the `[waits]` settings named on it; [A] actions `flow-pause` and `flow-unpause`; [S] the `flow-run` action takes a session's start and a `watch` read; [H] the health read carries `runs` |
| 10 | `engine/engine/cli.py` | Modify | [A] `factory engine flow pause|unpause RUN`; [S] `factory engine flow watch RUN`; [P1] the reconcile preview prints; the inbox no longer says "answer it in a session" |
| 11 | `engine/engine/desk/pages.py` | Modify | [A] the run page's Pause and Unpause (forms of the two actions, a word beside any colour); [G] the waiting read; [S] "Ran in" lists engine only for new runs |
| 12 | `engine/engine/desk/samples.py` | Modify | [A] [H] the `run` sample shows a paused run (Pause/Unpause, the paused word) and the `engine` sample shows the health with a stuck run, so the looks at `/sample/run` and `/engine` see them |
| 13 | `engine/engine/desk/server.py` | Modify | [A] the two actions' forms go through the table; [S] the stop check no longer asks the executor |
| 14 | `engine/engine/desk/inbox_pages.py` | Modify | [S] the three "answer it in a session" branches go: every wait is answered on the Desk |
| 15 | `engine/engine/desk/overview.py` | Modify | [S] the failed-run list no longer filters on the executor |
| 16 | `engine/engine/discuss.py` | Modify | [S] no executor check |
| 17 | `engine/engine/support/service.py` | Modify | [S] no executor filter |
| 18 | `engine/engine/support/adapters.py` | Modify | [S] no executor filter |
| 19 | `plugins/factory/sfactory/flow.py` | Modify | [G] `wait_of` (every kind, any subject), `WAIT_KINDS`; [P1] `answer_refusal` asked by `flow_answer`; [S] `session_next`, `block`, the session branches of `begin`/`end`/`answer` and `inside_step` use go; `flow.answer` stays the one writer; [A] `paused` is a kind |
| 20 | `plugins/factory/sfactory/runlog.py` | Modify | [P3] `waits` by step, `late`, `wait_report`; [A] `pause`, `unpause` and the paused fact in the run's `data`; [S] `start` takes no executor (always the engine), `drive`, `driven`, `driven_dir` go |
| 21 | `plugins/factory/sfactory/brief.py` | Modify | [G] the inbox item names the kind from `wait_of`; [S] the printed answer command is the engine's |
| 22 | `plugins/factory/sfactory/starts.py` | Modify | [S] `START_COMMANDS`, `allowed`, `refusal` and the executor argument go: one place a run begins |
| 23 | `plugins/factory/sfactory/sdlc.py` | Modify | [S] `factory sdlc run start|next|status|stop|answer|outputs|watch` call the engine's table; `begin`, `end`, `exec` of a session go; `KNOWN_EXECUTORS` and `runs_in` leave the flow and block schema and `check` |
| 24 | `plugins/factory/sfactory/config.py` | Modify | [P3] `[waits] remind`, `[waits] remind_after_seconds` in `WRITABLE_FACTS`; [S] `[sdlc] runs_in` goes |
| 25 | `plugins/factory/sfactory/settingskinds.py` | Modify | [S] the `executors` kind goes (nothing left to set) |
| 26 | `plugins/factory/sfactory/bindings.py` | Modify | [S] no `runs_in` in a binding's facts |
| 27 | `plugins/factory/sfactory/cli.py` | Modify | [G] [S] `factory inbox` prints the wait's kind and the engine's answer command; no "a session" wording |
| 28 | `plugins/factory/sfactory/doctor.py` | Modify | [S] the doctor's scratch run begins through the one start |
| 29 | `plugins/factory/sfactory/guard.py` | Modify | [S] the hook that fenced a chat driving a session run goes (`runlog.driven`); a run's agent is fenced by the engine's settings |
| 30 | `plugins/factory/sfactory/runner.py` | Modify | [S] its docstring and allow-list name the engine's answer command only |
| 31 | `plugins/factory/sfactory/delivery.py` | Modify | [S] the hint names `factory engine flow run` only |
| 32 | `plugins/factory/sfactory/outputs.py` | Modify | [S] its docstring: one executor |
| 33 | `plugins/factory/sdlc/catalog.toml` | Modify | [P3] declares `run.late` and its data (run, target, subject, flow, step, attempt, reminded, waited); [G] `run.waiting` and `run.ended` say "a run" (any subject) and carry `target` and `subject` |
| 34 | `plugins/factory/skills/run/SKILL.md` | Modify | [S] the skill starts the run in the engine, watches it, asks the principal at each wait and answers through the engine; no conversation or subagent step kind |
| 35 | `docs/factory-toml.md` | Modify | [P3] the `[waits]` section; [S] `[sdlc] runs_in` goes |
| 36 | `docs/factory-sdlc.md` | Modify | "Where a run executes" becomes "Where a run executes: the engine"; one wait mechanism; pause; `runs_in` goes |
| 37 | `docs/designs/engine.md` | Modify | [P1] section 3 (one workflow per run, open across waits), section 6 (pinned, upgraded by continue-as-new); [S] the session executor leaves |
| 38 | `docs/designs/safe-deploys.md` | Modify | [P4] section 3: patch markers are the fallback for an open run on an old build only |
| 39 | `engine/tests/test_flow_wait.py` | Create | [P1] [P2] [P3] [G] [C] [A] the wait, answer, hand-off, reminder, pause and `FactoryWait` behaviours on a time-skipping server with the real flow activities |
| 40 | `engine/tests/test_flow_limits.py` | Create | [P1] [P3] budgets and reliability cases (781's tests 15 to 21) |
| 41 | `engine/tests/test_session_in_engine.py` | Create | [S] a session's start, watch, answer and stop through the engine; the migration preview of open session runs |
| 42 | `engine/tests/test_run_health.py` | Create | [H] the `runs` health part: a failing workflow task, a build with open runs and no poller |
| 43 | `engine/tests/test_pins.py` | Create | [V] the SDK and server versions are pinned exactly (lock file, compose images) |
| 44 | `engine/tests/histories/flow-wait-answer.json` | Create | [P1] a recorded history of a run that waits, is answered and continues as new |
| 45 | `engine/tests/histories/flow-input-moved.json` | Create | [P1] the `FlowInput` a continue-as-new hands over, as this build writes it |
| 46 | `engine/tests/test_flow_engine.py` | Modify | [P1] [P4] [L5] [L6] the wait scenario on the new path; the two-build fixture; the answer-restarts-a-workflow and the build-waiter-folder cases go |
| 47 | `engine/tests/test_behind.py` | Delete | [L6] it tests the folder |
| 48 | `engine/tests/test_upkeep.py` | Modify | [P1] [P2] [H] reconcile starts a workflow for a waiting run, previews it first, reports a `FactoryWait` with no wait |
| 49 | `engine/tests/test_every_face.py` | Modify | [P3] [A] the `[waits]` settings, the `waits` read and the two pause actions are held to every face |
| 50 | `tests/test_runlog.py` | Modify | [P3] `waits` by step, `late`, `wait_report`; [A] the paused fact; [S] `start` has no executor |
| 51 | `tests/test_flow.py` | Modify | [G] `wait_of` for each kind and every subject; a hook-time read needing no Temporal; `flow.answer` with the engine off is gone with the session driver |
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
| 155 | `engine/tests/test_api.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 156 | `engine/tests/test_backlog_engine.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 157 | `engine/tests/test_config_live.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 158 | `engine/tests/test_desk.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 159 | `engine/tests/test_desk_design.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 160 | `engine/tests/test_desk_links.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 161 | `engine/tests/test_discuss.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 162 | `engine/tests/test_flow_desk.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 163 | `engine/tests/test_flows_desk.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 164 | `engine/tests/test_ops.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 165 | `engine/tests/test_production.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 166 | `engine/tests/test_production_flows.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 167 | `engine/tests/test_script_step.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 168 | `engine/tests/test_support.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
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
| 192 | `tests/test_sdlc.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 193 | `tests/test_settings_kinds.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 194 | `tests/test_sfactory.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 195 | `tests/test_starts.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 196 | `tests/test_step_waits.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 197 | `tests/test_suite_flows.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 198 | `tests/test_support.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 199 | `tests/test_targets.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |
| 200 | `tests/test_waits.py` | Modify | its session-run fixtures and flows with `runs_in` become engine runs [S] |

## Technical Design

### What changes from 781

780 landed `flow.waiting` and `brief.wait_marks` (the reader of a person's decision, human step or agent question), not
`flow.wait_of`. This task builds `wait_of` on them (section "One reader of every wait").

| 781 part | Here |
|---|---|
| D1 open wait, B2 (pinned, upgrade on continue-as-new, woken by `build_current`), the coalesced hand-off | as written; the hand-off is the first of the child workflows of section "Child workflows" |
| D2 answers (Update with validator, `flow_answer` idempotent on the wait, `ops.answer_flow` never starts a workflow) | as written, and `ops.answer_flow` no longer refuses a run "in a developer's session" |
| D3 one owner per fact, `FactoryWait`, `reconcile` and `keep_waits`, previewed | as written; `keep_waits` also takes over open runs of the old session executor (section "Runs in the engine") |
| D4 reminders on a durable timer, derived gap, `[waits]`, `wait_report`, `late` | as written. Dropped: the flow `tell-waiting` and the block `notify`. `run.late` stays an event any flow may listen to |
| D5 retries | as written |
| D6 liveness; "Activity pause: not adopted" | the pause row is reversed: section "Activity pause" |
| D7 schedules, D8 monitoring | unchanged; of L2 only the guard of open workflows is built (section "Open runs that cannot move") |
| D9 757 and 695 on one `move_to` Update (L4) | not built; task 757 stays open, blocked by this task |
| D10 migration, budgets, reliability, "a run that cannot read what it needs stops visibly" | as written, plus the open session runs, and the preview's output is kept (section "Migration") |
| L5 old answer path; L6 build-waiter folder | built here (section "One mechanism left") |
| 781's tests 1 to 22, 24 to 26 and its code examples | as written; test 23 (`tell-waiting`) is gone |

### One reader of every wait [G]

Today a wait is read in three places that disagree: `flow.waiting` (a person), `runlog.waiting` (a script step's event)
and `holds_words` (spend, place). `flow.wait_of(project, run)` is the one function that says whether a run waits, on
what, since when and what it asks, for any run whatever its subject: it never reads `run.target`. The kinds are
`WAIT_KINDS`: `person`, `agent-question`, the keys of `runlog.HOLDS`, and `paused` (a person's pause, section "Activity
pause"). The build is a kind of the workflow only: a start held behind the repo has no run yet, so its record is the
workflow itself (`FactoryWait` `build`), never a run-log row. The workflow's `FactoryWait`, its current details and
its `status` Query, the board, `task show`, the inbox, the Desk and the API all show what `wait_of` returns
(781's conformance test 14, held for every kind and for runs on a task, an environment and a project).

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
| A flow step that runs a child workflow (`runtime/factory_runtime/process/steps.py`) | unchanged: it already names `parent_close_policy` (`abandon`, `terminate`, `request_cancel`) | the runtime supports it; no engine flow uses it |
| A run started by an event or schedule of another flow (`emit`, `flow_start`) | stays a workflow of its own, started by an activity with a deduplicating id | the starter has many listeners across projects and does not decide the start; a child would tie a run's history and life to a parent it does not need. Independent by design, and the id keeps it once |
| A run's cleanup after its end (`deliver_report`, `remove_worktree`) | stays activities | short, idempotent effects |
| A run that waits for a run place, the spend switch or an event | stays a wait inside its own workflow | state of one run, no separate work |

Rule for the next flow: work that must live on without its starter is a child with `ABANDON`; work the starter waits on is
a child with `REQUEST_CANCEL`; short effects are activities. A test holds the first row (test 31).

### Activity pause [A]

A person pauses a running step and unpauses it on every face. The mechanism is Temporal's: `PauseActivity` and
`UnpauseActivity` on the step's pending activity, and in the activity `cancellation_details().paused` (SDK 1.38, server
1.32.3). The engine adds only what Temporal does not hold for the stdlib side: a run-log fact, `runlog.pause`, so the
board, `task show`, `wait_of` and the Desk show "paused by X since T" without asking Temporal (rule 9: faces read
projections).

```
person ── flow-pause ──► ops.pause_run: describe the run's workflow, find the pending step activity
                        (run_agent_session or flow_exec), PauseActivity, runlog.pause(run, who, why)
step activity ── next heartbeat ──► cancellation_details().paused: stop the agent group (as a cancel does),
                        settle its digest, record `pause.owed = <attempt>`, raise ApplicationError("Paused") (retryable)
server ── holds the retry while paused (nothing runs, no timer of ours)
person ── flow-unpause ──► ops.unpause_run: UnpauseActivity, runlog.unpause(run)
server ── next attempt ──► the activity reads `pause.owed == attempt - 1`, consumes it, resumes the step's own session
```

The retry policy of the two step activities changes from one attempt to `PAUSABLE`: no attempt count, `Lost` and every
error the activities raise except `Paused` non-retryable. The only retry is therefore the one a pause creates, and a
guard states it: an attempt after the first runs only when `pause.owed` names the previous attempt; any other retry
(Temporal retries a heartbeat timeout by its policy) raises the non-retryable `Lost` at once, before anything starts,
and `is_lost` in the workflow counts it as the lost heartbeat it replaces, so the flow's rule for a lost session
(once for each cause) is unchanged. No count is chosen: the retry exists only while a person's pause stands (state).
A pause shows within one heartbeat (the activity learns on its beat, 0.8 of the heartbeat timeout); `pause_run` writes the
fact at once, so a face reads its own write ("pausing" until the activity records it stopped, then "paused").
A step that is not running (a wait, a place) has nothing to pause: `pause_run` says "run X is not running a step".
Pausing a run does not stop its worktree's other state and holds its run place (it will go on).

### Runs in the engine [S]

Everything moves to the engine. A run a session starts is an engine run; the `session` executor, the conversation and
subagent step kinds, `runs_in`, `[sdlc] runs_in` and the `executors` setting leave, because nothing is left to choose.

**How a session drives and watches its run.** `/factory:run PROCESS` is now a driver of an engine run:

| Command | What it does | Goes through |
|---|---|---|
| `factory sdlc run start PROCESS [--task ID] [--data N=V]` | starts the run in the engine, prints the run id, the plan and `next` | the `flow-run` action (the table), as `factory task run` does |
| `factory sdlc run watch RUN` | returns when the run needs the person (a decision waits, with the question and the answer command), or ends, or fails; exit 0 for each, the JSON says which | the read `watch` and the Update `settled` |
| `factory sdlc run answer RUN STEP OUTCOME [--note ..] [--ticked]` | the answer | the `answer` action, i.e. the `answer` Update |
| `factory sdlc run status|outputs|stop RUN` | as today | the run log reads; `flow-stop` |

The skill runs `watch` in the background (the harness tells the conversation when it returns), asks the principal the
question the wait carries (`AskUserQuestion`, as the `ask` kind does today), sends the answer, and watches again until the
run ends. The agent steps run in the engine on the project's `[agent]` client (headless, as every unattended run does);
the principal's own conversation is for decisions and for `factory engine flow discuss`, the existing mechanism for a
person's own session on a step. `settled` is a long-poll Update on the run's workflow, Temporal's primitive for "tell me
when it has changed" without a poll loop (a face never polls a Query: 781 cites the APS best practice): it returns when
the workflow holds a wait for a person (`self.wait`), is ending (a move to new code: the command sends it again), or is done.
The engine off is a refusal with its reason, like every start ("the engine's worker is not running: `factory engine
start`"), never a silent fallback; `status` and `outputs` read the run log and work with it off. A wait is answered
from any shell, any face, with the one command the inbox prints.

**How far this task goes: all of it.** Migration of what exists: an open run of the old executor is taken over by
`keep_waits` (waiting or not: it has no workflow), with trigger `resume`, and `flow_resume` records the engine as its
executor under the run log's lock (`taking_over`); a closed run keeps `session` in its history (a recorded fact, shown as
"Ran in a session" for old runs only). The preview lists them first with the waiting runs (section "Migration"). Why one
task and not two: a split would leave the system with two wait mechanisms between the two tasks, which the acceptance of
789 refuses; the cost is size (about 150 mechanical file edits beside the engine's own change). If the principal prefers
to split, `[S]` is a clean second task (blocked by `[P1]`..`[P4]`): see Open Questions.

### One mechanism left [L5] [L6]

- **L5.** `Trigger` loses `answer`; `FlowInput` loses `answer_step`, `answer`, `answer_note`; `_drive` loses its
  `inp.trigger == "answer"` branch; `ops.answer_flow` has only the Update path; the check-then-start is gone. These leave in
  the same change that stops anything writing them, so no execution of this build can read them. An older build's open run
  keeps its own code (pinned). `runtime/factory_runtime/temporal/patches.py` says whether any run of an older build is open;
  the replay check that runs before every deploy proves old histories still replay on the old build, which is not changed.
  Recorded histories that carry `trigger: "answer"` stay valid because their build keeps its code.
- **L6.** `engine/engine/behind.py` is deleted. A start that finds the repo ahead of this build (`flow_start` returns
  `behind`) waits in `_until(lambda: self.build_current)` with `FactoryWait` `build`, a memo key `waits_for_build` (the start's
  `flow_key`: project, process, target, subject) and no record of its own. The deploy's `move_upkeep` (level-triggered, at every
  reconcile) signals every Running flow workflow whose build is not current, this one included, so `set_current` tells nobody.
  "One waiter per piece of work" is kept at the start: `ops.start_flow` looks for a Running workflow with `FactoryWait =
  'build'` whose memo key equals the start's, and joins it (answers its id) instead of starting a second. The engine status
  read lists the starts waiting for the build from the same visibility query (`ops.build_waiters`).

### Open runs that cannot move [H]

A run open in Temporal that cannot move is never silent. `ops.stuck_runs(client, settings)` reads each Running
`FlowWorkflow` once (concurrency from `settings.at_once.temporal`, never a number of ours) and reports a run when (1) its
pending workflow task has been tried again (`pending_workflow_task.attempt > 1`: a non-determinism error or a failing task;
the last failed event's cause is read from its history and named) or (2) the build it is pinned to has no poller (`ops.pollers`
already knows who polls). Both are facts Temporal holds. `health.Vitals.parts` gains `runs` (`healthy`, `degraded`, `unknown`
when the read failed, never healthy by absence), whose `why` names each run and the reason. The Desk's header, `GET
/api/v1/health` and `factory engine status` render `parts` as data, so the new part reaches every face; the deploy's soak
already holds a rollout while a part is down. 

### Version pins [V]

Upgrade on continue-as-new is public preview: adopted. The pins already exist and a test holds them: `temporalio==1.38.0`
in `engine/requirements.lock` and the server and admin-tools images `1.32.3` in `engine/infra/docker-compose.yml` (exact tags, no
`latest`, no range). A change of either is a reviewed change with the replay check, and `test_pins` fails on a range.

### Migration [D10]

As 781: no run in flight is moved by hand; the first `reconcile` on this build starts a workflow for each run that waits with
none. `ops.runs_without_workflow` is the one reader behind `keep_waits` and the `reconcile` action's preview: each run, its flow,
its step, how long it has waited, the workflow id it would get, and "taken over from a session" for the old executor. "n runs,
none started yet." The build's last step runs the preview against this machine's real run store and keeps its output with
the run's outputs (`factory engine reconcile --preview > <outputs>/reconcile-preview.txt`) for the person who approves the
deploy; the same function runs afterwards, and test 13 asserts the preview list equals the started set. A read of Temporal
that fails makes `reconcile` say so and start nothing.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Plan | 781's design, amended; its code examples are the specification | one owner of the mechanism; this file states the delta |
| The reader of every wait | new `flow.wait_of` on `flow.waiting` and `runlog.waiting`; never reads the subject | 780 landed the person-only reader; one function for every kind and subject |
| Notification | none shipped; `run.late` is declared and emitted for every run | principal's answer 3; Temporal's escalation pattern needs the timeout path; any department may listen |
| Announcement for every subject | `_freed` emits `run.waiting`/`run.ended` for any target | no task-only path |
| Child workflows | the hand-off child (ABANDON, fixed id per run); other sites audited and kept as they are | Temporal's practice, applied where work has a life of its own |
| Pause | Temporal's `PauseActivity` plus `cancellation_details().paused`; one run-log fact for the faces; retry only while a pause stands (guard `Lost`) | principal's answer 2; no mechanism of ours for the hold |
| Where session runs go | the engine, always; `watch` is a long-poll Update | principal's answer 6; no polling; one mechanism |
| Open session runs at ship | taken over by `keep_waits` as `resume` runs | no run is stranded; previewed |
| L5, L6 | built; the folder and the answer fields go | principal's answer 7 |
| Health of open runs | `runs` part from Temporal's own facts (task attempts, pollers) | rule 10: no threshold of ours |
| Pins | exact lock and compose tags, a test | answer 1 |

## Code Examples

781's code examples (models `Carried`, `AnswerInput`, `Answered`, `WaitFacts`, `FlowInput.carried`; `FlowWorkflow`
`answer`, `_refusal`, `_wait_for_person`, `_go_on_as_new`; `_drive`'s wait; `flow_resume`; `answer_flow`; `waits_without_workflow`,
`keep_waits`, `move_upkeep`; `attributes.WAIT`) are used as written, except: `waits_without_workflow` is named `runs_without_workflow`
and also lists open runs whose executor is the old `session`; `answer_flow` loses its `run.executor != "engine"` refusal; and no
`tell-waiting`/`notify`. What follows is everything new or changed.

```python
# engine/engine/models.py  (replaces `Trigger` and the answer fields of FlowInput; `Settling` is new, beside `Answered`)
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


class Settling(BaseModel):
    """What the `settled` Update returns: why a watch ends. The facts of the wait are read from the run log, never from here."""
    state: Literal["waits", "moving", "ended"]  # moving: the run goes on in a new execution: ask again
    run_id: str
```

```python
# plugins/factory/sfactory/flow.py  (new, beside `waiting`; `runlog` and `dataclass` are imported in this module)
@dataclass(frozen=True)
class WaitOf:
    """Whether and on what one run waits: the one answer every face and the workflow's copies are made from."""
    kind: str  # one of WAIT_KINDS
    step: str  # the open step; "" for a hold with no step
    says: str  # one line: what it asks, or what it waits for
    since: str  # ISO time
    asks: str = ""  # the question of an agent step, "" otherwise


# a person's decision, an agent's question, what holds a run besides a step (`runlog.HOLDS`) and a person's pause
WAIT_KINDS = ("person", "agent-question", *runlog.HOLDS, "paused")


def wait_of(project: sdlc.Project, run: runlog.Run) -> WaitOf | None:
    """The one answer to "does this run wait, on what": for any run, whatever its subject. A pause wins (a person
    holds the run); then a person's decision or an agent's question; then a hold. An agent step whose session works on
    past its budget (`working`) is no wait."""
    if run.ended:
        return None
    step = run.open_step.step if run.open_step else ""
    if (pause := runlog.paused(run)) is not None:
        return WaitOf("paused", step, f"paused by {pause.who}" + (f": {pause.why}" if pause.why else ""), pause.at)
    if (item := waiting(project, run)) is not None and not item.get("working"):
        question = str(item.get("question", ""))
        return WaitOf("agent-question" if question else "person", str(item["step"]),
                      question or str(item["step_name"]), str(item["since"]), question)
    if run.held == runlog.EVENT and (event := runlog.waiting(run)) is not None:
        return WaitOf(runlog.EVENT, step, event.words, event.since)
    if run.held:
        return WaitOf(run.held, step, runlog.holds_words(run.held, run.data), run.started)
    return None
```

```python
# plugins/factory/sfactory/runlog.py  (new, beside `hold`; `PAUSE` beside `SLOT`; `_set`, `_need`, `now` and `json` exist)
PAUSE = "pause"  # run data: a person's pause of the running step ({"who", "why", "at"}); absent when none stands
PAUSE_OWED = "pause.owed"  # run data: the attempt a step activity stopped for a pause; the next attempt consumes it


@dataclass(frozen=True)
class Pause:
    who: str
    why: str
    at: str


def paused(run: Run) -> Pause | None:
    """A person's pause that stands on this run, from its data; None when there is none (or it cannot be read)."""
    try:
        raw = json.loads(run.data.get(PAUSE, ""))
        return Pause(str(raw["who"]), str(raw.get("why", "")), str(raw["at"]))
    except (ValueError, KeyError, TypeError):
        return None


def pause(run_id: str, who: str, why: str = "") -> None:
    """Record a person's pause of the run's running step; asking again changes nothing."""
    run = _need(run_id)
    if run.ended:
        raise RunLogError(f"run `{run_id}` has ended ({run.result})")
    if paused(run) is None:
        _set(run_id, data=json.dumps({**run.data, PAUSE: json.dumps({"who": who, "why": why, "at": now()})}))


def unpause(run_id: str) -> None:
    """The pause is lifted; a run that is not paused is left as it is."""
    run = _need(run_id)
    if PAUSE in run.data:
        _set(run_id, data=json.dumps({k: v for k, v in run.data.items() if k != PAUSE}))


def owe_pause(run_id: str, attempt: int) -> None:
    """The step activity stopped its work for the pause at `attempt`: its next attempt may run (`pause_owed`)."""
    run = _need(run_id)
    _set(run_id, data=json.dumps({**run.data, PAUSE_OWED: str(attempt)}))


def pause_owed(run_id: str, attempt: int) -> bool:
    """Whether the previous attempt stopped for a pause (so this one resumes it); consumed by the asking."""
    run = _need(run_id)
    if run.data.get(PAUSE_OWED) != str(attempt - 1):
        return False
    _set(run_id, data=json.dumps({k: v for k, v in run.data.items() if k != PAUSE_OWED}))
    return True
```

```python
# engine/engine/activities/agent.py  (run_agent_session: the guard is its first statement after `inp` is read; the cancel branch
# inside the read loop and the paused exit after its `finally`. `activity`, `ApplicationError`, `runlog` are imported)
    if activity.info().attempt > 1:  # the only retry is the one a person's pause makes (PAUSABLE): any other is a lost try
        if not await asyncio.to_thread(runlog.pause_owed, inp.run_id, activity.info().attempt):
            raise ApplicationError("the session was lost: its heartbeat stopped", type="Lost", non_retryable=True)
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
                await asyncio.to_thread(runlog.owe_pause, inp.run_id, activity.info().attempt)
                raise ApplicationError(f"paused by a person; output {out_path}", type="Paused", non_retryable=False)
```

```python
# engine/engine/workflows/flow.py  (module level, replacing the two uses of STEP_RETRY by the two step activities; the
# rest of STEP_RETRY's uses stay: one try)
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
# engine/engine/workflows/flow.py  (FlowWorkflow: the `settled` Update beside `answer`; the existing `done`, `ending`, `wait`
# of 781 are its state; `Settling` is imported from engine.models)
    @workflow.update(name="settled")
    async def settled(self) -> Settling:
        """Returns when the run needs a person (a wait is open), goes on in a new execution, or has ended: what a session's
        `watch` waits for. No time decides it: the workflow's own state does."""
        await workflow.wait_condition(lambda: self.wait is not None or bool(self.ending) or self.done)
        state = "waits" if self.wait is not None and not self.ending else "moving" if self.leaving else "ended"
        return Settling(state=state, run_id=self.run_id)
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
# engine/engine/ops.py  (the pause; imports: `from temporalio.api.workflowservice.v1 import PauseActivityRequest,
# UnpauseActivityRequest`; `WorkflowExecution`, `NAMESPACE`, `OpError`, `log_action` are in this module)
STEP_ACTIVITIES = ("run_agent_session", "flow_exec")  # the activities that are a step's running work


def pause_preview(settings: EngineSettings, run_id: str) -> dict[str, Any]:
    """What a pause would do, from the run log alone: the step, and that its session keeps its work."""
    run = factory_runlog.get(run_id)
    if run is None or run.ended or run.executor != "engine" or run.open_step is None:
        raise OpError(f"run {run_id} is not running a step: there is nothing to pause")
    return {"pauses": f"step {run.open_step.step} of run {run_id}",
            "effect": "its session stops within one heartbeat, its work is kept, and unpause continues it in the same session"}


async def _step_activity(client: Client, run: Any) -> tuple[str, str]:
    """(workflow id, activity id) of the run's running step activity; raises OpError when none runs."""
    workflow_id = run.workflow or ""
    if not workflow_id:
        raise OpError(f"run {run.id} has no workflow: it cannot be paused")
    try:
        described = await client.get_workflow_handle(workflow_id).describe()
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            raise OpError(f"run {run.id}'s workflow is not open") from e
        raise
    for pending in described.raw_description.pending_activities:
        if pending.activity_type.name in STEP_ACTIVITIES:
            return workflow_id, pending.activity_id
    raise OpError(f"run {run.id} is not running a step: it waits, or runs between steps")


async def pause_run(client: Client, settings: EngineSettings, run_id: str, who: Who = "cli", note: str = "") -> dict[str, Any]:
    """Pause the run's running step with Temporal's Activity pause. The run log records it at once (a face reads its own
    write); the activity stops its session on its next heartbeat and a retry is held until `unpause_run`."""
    said = pause_preview(settings, run_id)
    run = factory_runlog.get(run_id)
    assert run is not None
    workflow_id, activity_id = await _step_activity(client, run)
    await client.workflow_service.pause_activity(PauseActivityRequest(
        namespace=NAMESPACE, execution=WorkflowExecution(workflow_id=workflow_id), id=activity_id,
        identity=str(who), reason=note or "paused by a person"))
    await asyncio.to_thread(factory_runlog.pause, run_id, str(who), note)
    log_action(settings, who, "flow-pause", f"{run.project}/{run.process}/{run_id}", None, note or "paused")
    return said


async def unpause_run(client: Client, settings: EngineSettings, run_id: str, who: Who = "cli") -> dict[str, Any]:
    """Lift the pause: the held retry runs and the step goes on in its own session."""
    run = factory_runlog.get(run_id)
    if run is None or run.ended or factory_runlog.paused(run) is None:
        raise OpError(f"run {run_id} is not paused")
    workflow_id, activity_id = await _step_activity(client, run)
    await client.workflow_service.unpause_activity(UnpauseActivityRequest(
        namespace=NAMESPACE, execution=WorkflowExecution(workflow_id=workflow_id), id=activity_id, identity=str(who)))
    await asyncio.to_thread(factory_runlog.unpause, run_id)
    log_action(settings, who, "flow-unpause", f"{run.project}/{run.process}/{run_id}", None, "unpaused")
    return {"unpauses": f"step {run.open_step.step if run.open_step else ''} of run {run_id}"}
```

```python
# engine/engine/api.py  (in the table of actions, after "flow-resume"; the watch is an action because it waits on the workflow)
    Action("flow-pause", "/runs/pause", "pause a run's running step: its session stops and its work is kept until you unpause it",
           lambda ctx, f: ctx.on_engine(lambda c: ops.pause_run(c, ctx.settings, _need(f, "run")[0], who=ctx.who,
                                                                 note=f.get("note", ""))),
           (Field("run", "the run's id"), Field("note", "why, for whoever unpauses it", False)),
           preview=lambda ctx, f: ops.pause_preview(ctx.settings, _need(f, "run")[0])),
    Action("flow-unpause", "/runs/unpause", "go on with a paused step, in its own session",
           lambda ctx, f: ctx.on_engine(lambda c: ops.unpause_run(c, ctx.settings, _need(f, "run")[0], who=ctx.who)),
           (Field("run", "the run's id"),)),
    Action("flow-watch", "/runs/watch", "wait until a run needs a person, goes on in a new execution, ends or fails, then say which",
           lambda ctx, f: ctx.on_engine(lambda c: ops.watch_run(c, ctx.settings, _need(f, "run")[0])),
           (Field("run", "the run's id"),)),
```

```python
# engine/engine/ops.py  (the open runs that cannot move; `fanout`, `pollers`, `DescribeWorkflowExecutionRequest` are in this module)
@dataclass(frozen=True)
class Stuck:
    run: str
    why: str


async def stuck_runs(client: Client, settings: EngineSettings) -> list[Stuck]:
    """Each Running run workflow that cannot move, from what Temporal holds: a workflow task tried again (a
    non-determinism error or a failing task) or a pinned build no poller serves. A read that fails raises: the caller says
    "unknown", never "none"."""
    polled = set(await pollers(client))
    running = [wf async for wf in client.list_workflows("WorkflowType = 'FlowWorkflow' AND ExecutionStatus = 'Running'")]

    async def one(wf: Any) -> Stuck | None:
        info = await client.workflow_service.describe_workflow_execution(DescribeWorkflowExecutionRequest(
            namespace=NAMESPACE, execution=WorkflowExecution(workflow_id=wf.id, run_id=wf.run_id)))
        build = info.workflow_execution_info.versioning_info.deployment_version.build_id
        if info.pending_workflow_task.attempt > 1:
            return Stuck(wf.id, f"its workflow task failed {info.pending_workflow_task.attempt - 1} times (Temporal's Task Failures view names why)")
        if build and build not in polled:
            return Stuck(wf.id, f"it is pinned to build {build}, which no worker polls (factory engine start)")
        return None

    found = await fanout.gather(settings.at_once.temporal, (one(wf) for wf in running))
    return [s for s in found if s is not None]
```

```python
# engine/engine/health.py  (the tail of `vitals`: a part `runs`; READING and the stopped Vitals gain `"runs": "unknown"`;
# `Live` gains `stuck: list[Stuck]` and `stuck_error: str`, filled by the same read that fills `pollers_error`)
    parts["worker"] = "healthy"
    if live.stuck_error:
        parts["runs"] = "unknown"
        return Vitals("degraded", "Engine degraded", f"whether open runs can move could not be read ({live.stuck_error})", parts)
    if live.stuck:
        parts["runs"] = "degraded"
        return Vitals("degraded", "Engine degraded",
                      "; ".join(f"run {s.run} cannot move: {s.why}" for s in live.stuck), parts)
    parts["runs"] = "healthy"
    return Vitals("running", "Engine running", "", parts)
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
# plugins/factory/sfactory/sdlc.py  (`factory sdlc run start` and `watch`: the session's commands are the engine's; the branch
# of `_flow_main` for `args.run_action == "start"` is replaced, `watch` is new; `engine.do` is what `_started` above uses)
        if args.run_action == "start":
            values = {"project": cfg.project, "process": args.process,
                      **{f"data.{k}": v for k, v in run_data(args.data).items()}}
            for target in targets.TARGETS:
                if target.data and getattr(args, target.data):
                    values[target.data] = getattr(args, target.data)
            answer = engine.do("flow-run", values)  # returns once the run is in the run log (read your writes)
            if "error" in answer:
                raise flow.FlowError(answer["error"].get("message", "the engine refused the start"))
            workflow = str((answer.get("data") or {}).get("workflow", ""))
            run = runlog.of_workflow(workflow)
            if run is None:
                raise flow.FlowError(f"the engine started {workflow} but no run is recorded yet: `factory sdlc run watch` finds it")
            out({"run": run.id, "workflow": workflow, "plan": flow.plan(project, args.process),
                 "next": f"factory sdlc run watch {run.id}"})
            return 0
        if args.run_action == "watch":
            answer = engine.do("flow-watch", {"run": args.run})
            if "error" in answer:
                raise flow.FlowError(answer["error"].get("message", "the engine could not be watched"))
            out(answer.get("data") or {})
            return 0
```

```python
# engine/engine/ops.py  (`watch_run`: the read behind `flow-watch`; `Settling`, `FlowWorkflow` are imported)
async def watch_run(client: Client, settings: EngineSettings, run_id: str) -> dict[str, Any]:
    """Return when the run needs a person, goes on as new (asked again), ends or fails: the run log says which and what it
    asks (`flow.wait_of`), never this function. No poll and no timer: the workflow's own state decides."""
    run = factory_runlog.get(run_id)
    if run is None:
        raise OpError(f"no run {run_id}")
    while not run.ended and run.workflow:
        try:
            settling = await client.get_workflow_handle(run.workflow).execute_update(FlowWorkflow.settled, result_type=Settling)
        except WorkflowUpdateFailedError as e:  # the workflow ended while it waited: the run log says how
            if not (isinstance(e.cause, ApplicationError) and e.cause.type == "AcceptedUpdateCompletedWorkflow"):
                raise
            break
        if settling.state != "moving":
            break
    fresh = factory_runlog.get(run_id)
    assert fresh is not None
    return {"run": run_id, "ended": bool(fresh.ended), "result": fresh.result or "", "next": f"factory inbox"}
```

## Principles

- principles.reuse: Reuses 781's mechanisms (`wait_condition`, the `answer` Update, `build_current`, `move_upkeep`, `resume` take-over, `keep_waits`), `flow.waiting` and `brief.wait_marks` (780), the run log's `data`, `Vitals.parts`, `ops.pollers`, `fanout`, the `flow-run`, `answer` and `flow-stop` actions, `discuss` for a person's own session, Temporal's Activity pause, child workflows and Updates; weighed and not taken: a Signal for `settled`, a new executor flag, Temporal-side counters, a pause of our own, a polling watch. New only where none fits: `wait_of` (three readers disagreed), `settled`, the `runs` health part, the pause fact (faces cannot ask Temporal).
- principles.a-flow: Every change is the one table's action and a workflow's step: pause and unpause are actions (like `flow-stop`), an answer is the `answer` Update, a session's start is the `flow-run` action; nobody is notified by engine code, and a department may listen to `run.late`, `run.waiting` or `run.ended` with a flow of its own.
- principles.generic: No subject, project or flow is named: `wait_of` never reads `run.target`; `_freed` tells every subject; the child, the pause and the health part hold for any flow; the factory's own use is one project among them.
- principles.root-cause: The cause was a wait modelled as the end of a workflow, an answer that was not atomic, and a second, session-only way of running; the class is fixed by one workflow per run, one Update, one reader of waits and one executor, and the old paths are deleted, not kept beside the new.
- principles.simple: Each part answers a stated ask of 27 Dec; dropped: `tell-waiting`, `notify`, L1 to L4, the other starter alerts; no retry count, no timeout and no poll are added; the session executor, `runs_in`, the build-waiter folder and the answer trigger are removed.
- principles.prior-art: Temporal's approval pattern, message passing, versioning, upgrade on continue-as-new, child workflows, activity pause and unpause, limits, timers, search attributes, and the FamilyOffice children (`vault_folder_sync_workflow.py:143`, `cos_session_workflow.py:244`) as the principal named them; each taken or left in the tables above and in 781.
- principles.scales: One workflow shape for any number of runs (781's tests 18, 19 hold it); a new wait kind is one entry of `runlog.HOLDS`; a new subject kind needs no code in `wait_of`, `_freed` or the health part; `stuck_runs` fans out under the engine's own concurrency setting.
- principles.a-setting: `[waits] remind` and `[waits] remind_after_seconds` (781) shown and changed on every face; the `executors` setting goes with its subject; no number is added: the pause adds no retry count (the retry exists only while a pause stands) and the health part no threshold.
- principles.one-owner: `flow.wait_of` owns whether a run waits; the run log owns the pause, the answer and the reminder count; the workflow's attributes, details and Queries are copies; the workflow itself is the only record of a start held behind the repo (the folder goes); `reconcile` keeps Temporal and the run log in step.
- principles.one-pattern: Pause and Unpause are the run page's existing action forms (`flow-stop`'s pattern); the health part is a row of `Vitals.parts`; a paused run shows by the board's waiting mark with its word; both pages are looked at through their existing samples (`/sample/run`, `/engine`).
- principles.decision-first: REVIEW.md leads with the verdict and the one decision (split `[S]` or not); the long tables stay here.
- principles.no-magic-values: no timeout, count or threshold is chosen: the retry follows a pause (state), the health part follows Temporal's task attempts and pollers (facts), `watch` waits on the workflow's state, reminders follow the run log's history (781), concurrency is the engine's setting, versions are pinned exactly, tests skip time and never sleep.
- principles.code-over-agent: No agent step is added or changed; every part here (pause, watch, health, migration, the wait reader) is code, and the `run` skill's agent only asks the principal what a wait asks and sends the answer.

## Constraints & Verification

- Names: `flow.wait_of`, `flow.WaitOf`, `flow.WAIT_KINDS`; `runlog.paused`, `runlog.pause`, `runlog.unpause`, `runlog.owe_pause`, `runlog.pause_owed`; `ops.pause_run`, `ops.unpause_run`, `ops.pause_preview`, `ops.watch_run`, `ops.stuck_runs`, `ops.runs_without_workflow`, `ops.build_waiters`; Update `settled`; actions `flow-pause`, `flow-unpause` and the read `flow-watch`; part `runs`; error types `Paused` (retryable) and `Lost` (non-retryable); search attribute `FactoryWait`; event `run.late`. Messages take one object (`workflows.one-input`).
- Every error the step activities raise, except `Paused`, is non-retryable. A test runs a failing agent and sees one try; a test lets a heartbeat time out and sees `Lost`, counted as lost by `is_lost`.
- Workflow code reads no settings and no files; `Settling`, `WaitFacts` and `AnswerInput` carry no flow definition or revision.
- `wait_of` never reads `run.target` or `run.subject`; nothing outside it decides that a run waits (781's test 14 for every kind).
- A handler never continues as new; `settled` returns when `ending` is set, so it never blocks a move, and `watch` asks again on `moving`.
- `pause_run` pauses a step activity only; with none running it says so and changes nothing. `unpause_run` on a run not paused changes nothing and says so.
- `workflows.timeouts` asks for a bounded retry policy: `PAUSABLE` has no attempt count, and its bound is stated and tested instead: a step activity is retried only while a person's pause stands (`pause.owed` names the previous attempt), so there is at most one retry per pause and none otherwise (tests 28, 29). A reviewer who wants a count in the policy too gets a chosen number with no signal behind it (rule 10).
- A read of Temporal that fails (`stuck_runs`, `runs_without_workflow`, `build_waiters`) is said, never turned into "none".
- The session executor leaves with no shim: no `session` value is accepted for a new run, `runs_in` is not read, and the removed functions have no remaining caller (a grep in the checklist). Closed runs keep their stored `session` value; nothing rewrites history.
- A run that cannot read what it needs stops visibly (781's table), and the new reads follow it: an unreadable pause fact shows "pause unreadable: reason" on the run, never "running".
- Do not: add a second record of a wait; poll a Query from a face; choose a retry count, timeout or threshold; keep a path "for old runs" in new code; start a workflow from an answer; notify from engine code; name a project or a subject kind in any of it.
- Rules files changed are exactly the ones in the Files table: each factory flow and block loses its `runs_in` line and the `run` skill is rewritten; none gains a tool, permission or setting.

## Testing Approach

781's tests 1 to 22 and 24 to 26 are built as 781's table says (file names as in the Files table above; 24 and 25 are the `waits` read and settings). The tests below are the additions; each is real-workflow on a time-skipping server or `local_env` unless it is a unit test, with the real flow activities, and none sleeps.

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 27 | A wait on any subject is one mechanism | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | runs on a task, an environment, a project and a support case wait for a person: each is Running with `FactoryWait`, answered by the same Update, tells `run.waiting` with `target` and `subject`, and reminds the same; `wait_of` returns the same shape for each |
| 28 | Pause stops the session and unpause continues it | `engine/tests/test_flow_wait.py` | integration (`local_env`, a stand-in agent that heartbeats) | pause a running step: the activity stops within a heartbeat, `runlog.paused` shows who and when, the run log says `paused`, nothing runs while paused and the history is bounded; unpause: the same session resumes and the step ends ok; a pause then an unpause before the heartbeat leaves the step running |
| 29 | A retry that is not a pause is `Lost` | `engine/tests/test_flow_wait.py` | integration (`local_env`) | a heartbeat that stops gives `Lost` on the retry before the agent starts, the flow counts it as lost (once for each cause); a failing agent is tried once |
| 30 | Pause and unpause on every face | `engine/tests/test_every_face.py` | contract | `flow-pause` and `flow-unpause` are in the one table, so the Desk, the API and the CLI show and call them; a paused run is marked waiting with the word "paused" on the board, `task show` and the inbox |
| 31 | The hand-off child outlives its parent | `engine/tests/test_flow_wait.py` | integration (time-skipping; real) | a coalesced flow's run that reaches a person runs in `<prefix>/<run>` with `ABANDON` and a fixed id; the parent pass ends and the child keeps waiting; a second hand-off of the same run starts nothing |
| 32 | A session's run runs in the engine | `engine/tests/test_session_in_engine.py` | integration (`local_env`) | `factory sdlc run start` starts an engine run and prints its id and plan; `watch` returns when a wait opens, the answer command is the engine's, `watch` again returns at the end; the engine off is refused with the reason and `status` still reads the run log |
| 33 | Open session runs are taken over, previewed first | `engine/tests/test_session_in_engine.py` | integration (`local_env`, run log fixture) | an open run with the old executor, waiting and not: the preview lists both ("taken over from a session"), nothing is started by the preview, `keep_waits` starts `resume` workflows that record the engine as executor, the second pass starts nothing |
| 34 | The old answer path is gone | `engine/tests/test_flow_engine.py` | unit | `Trigger` has no `answer`, `FlowInput` no `answer_*` field; `ops.answer_flow` calls `start_workflow` never; histories with `answer` still replay on the build that wrote them (`flow-417.json`) |
| 35 | A start behind the repo is found by `FactoryWait` | `engine/tests/test_flow_engine.py` | integration (`local_env`, two builds) | a start held behind the repo shows `FactoryWait = build` with its memo key; a second start of the same flow and subject joins it; `move_upkeep` signals it with the other flow runs, it continues as new on the current build; `engine/engine/behind.py` does not exist |
| 36 | An open run that cannot move is shown | `engine/tests/test_run_health.py` | integration (`local_env`, a worker that raises on replay; a build with no poller) | a failing workflow task and a pinned build with no poller each give `runs` `degraded` naming the run and why; a read that fails gives `unknown`; healthy otherwise; 25 runs read in parallel under the setting |
| 37 | The pins hold | `engine/tests/test_pins.py` | unit | `engine/requirements.lock` pins `temporalio` with `==`; the compose images of the server and admin tools are exact tags and equal each other |
| 38 | The reconcile preview is kept | `engine/tests/test_upkeep.py` | integration | the preview text for a store with waiting runs, an old session run and none; the same list as the started set |

Fixtures to reuse: those of 781 (`engine/tests/repo_fixture.py`, `test_flow_hold.py`'s time-skipping worker, `EngineCase` and `make_worker` in `test_flow_engine.py`, `worker_fixture.py`'s `Ends` and `current()`, `histories/flow-417.json`); the two-build fixture of 781 is shared by tests 35 and 36. Tests 32 and 33 need the old executor's rows: written directly into the run log fixture, since `start` no longer makes one.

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

1. Modify `engine/engine/models.py`: 781's types, `Trigger` and `FlowInput` without the answer fields, `Settling`.
2. Modify `plugins/factory/sfactory/runlog.py`: `waits` by step, `late`, `wait_report`, `pause`, `unpause`, `paused`, `owe_pause`, `pause_owed`; `start` takes no executor; delete `drive`, `driven`, `driven_dir`.
3. Modify `plugins/factory/sfactory/flow.py`: `WaitOf`, `WAIT_KINDS`, `wait_of`; `answer_refusal` asked by `flow_answer`; delete `session_next`, `block` and the session branches that have no caller.
4. Modify `plugins/factory/sfactory/brief.py` and `plugins/factory/sfactory/starts.py`: the kind from `wait_of`, the engine's answer command; one place a run begins.
5. Modify `plugins/factory/sfactory/sdlc.py`, `plugins/factory/sfactory/config.py`, `plugins/factory/sfactory/settingskinds.py` and `plugins/factory/sfactory/bindings.py`: the session commands call the engine, `runs_in` and the `executors` kind leave, `[waits]` settings enter.
6. Modify `plugins/factory/sfactory/cli.py`, `plugins/factory/sfactory/doctor.py`, `plugins/factory/sfactory/guard.py`, `plugins/factory/sfactory/runner.py`, `plugins/factory/sfactory/delivery.py` and `plugins/factory/sfactory/outputs.py`: the engine's commands only; the driven-run guard goes.
7. Modify `engine/engine/attributes.py`: `WAIT` in `KEYS`.
8. Modify `engine/engine/workflows/flow.py`: 781's wait, Update, moves and `FactoryWait`; `PAUSABLE`, `is_lost`; `_until` with kinds; `settled`; the child hand-off; the build wait without a folder; delete the `answer` trigger branch.
9. Modify `engine/engine/activities/agent.py` and `engine/engine/activities/flows.py`: the guard and paused exit, `flow_answer`, `flow_resume` (takes a session run over), `flow_wait`, `flow_remind`, generic `_freed`, `flow_start` with no waiter record.
10. Delete `engine/engine/behind.py` and `engine/tests/test_behind.py`.
11. Modify `engine/engine/ops.py`: `answer_flow` as one Update; `runs_without_workflow`, `keep_waits`, `move_upkeep`; `pause_run`, `unpause_run`, `pause_preview`; `watch_run`; `stuck_runs`; `build_waiters`; `set_current` tells nobody.
12. Modify `engine/engine/health.py`, `engine/engine/api.py` and `engine/engine/cli.py`: the `runs` part, the actions and reads, the commands.
13. Modify `engine/engine/desk/pages.py`, `engine/engine/desk/samples.py`, `engine/engine/desk/server.py`, `engine/engine/desk/inbox_pages.py` and `engine/engine/desk/overview.py`: Pause and Unpause, the samples, no executor branches.
14. Modify `engine/engine/discuss.py`, `engine/engine/support/service.py` and `engine/engine/support/adapters.py`: no executor check.
15. Modify `plugins/factory/sdlc/catalog.toml`: `run.late`, the generic `run.waiting` and `run.ended`.
16. Modify every flow and block file in the Files table that names `runs_in`: delete the line.
17. Modify `plugins/factory/skills/run/SKILL.md`: start, watch, ask, answer through the engine.
18. Create `engine/tests/test_flow_wait.py`, `engine/tests/test_flow_limits.py`, `engine/tests/test_session_in_engine.py`, `engine/tests/test_run_health.py`, `engine/tests/test_pins.py` and the two histories; modify `engine/tests/test_flow_engine.py`, `engine/tests/test_upkeep.py`, `engine/tests/test_every_face.py`, `tests/test_runlog.py` and `tests/test_flow.py`.
19. Modify each test file in the Files table that builds a session run or a flow with `runs_in`: engine runs and flows without the line.
20. Modify `docs/factory-toml.md`, `docs/factory-sdlc.md`, `docs/designs/engine.md` and `docs/designs/safe-deploys.md`.
21. Run the preview of `factory engine reconcile --preview` against this machine's run store and keep its output with the run's outputs.
22. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [ ] `engine/engine/workflows/flow.py`: a run that waits for a person or an agent's question is a Running workflow until it ends, with `FactoryWait` set only while it waits; every wait kind sets it (tests 1, 2, 10, 27).
- [ ] `engine/engine/ops.py` `answer_flow` sends one Update and starts no workflow; two answers give one record; a lost result never leaves the wait stuck; a run waiting with no workflow is opened by `reconcile`, previewed first (781's tests 3 to 6, 13; test 38).
- [ ] `flow.wait_of` is the one reader for every kind and subject; `run.waiting` and `run.ended` reach every subject (tests 14, 27).
- [ ] A person pauses and unpauses a running step through Temporal's Activity pause on the Desk, the API and the CLI; the session stops and its work resumes; any other retry is `Lost` (tests 28, 29, 30).
- [ ] A coalesced flow's waiting run is an abandoned child with a fixed id; the other sites are audited in the design (test 31).
- [ ] No run executes anywhere but the engine; `factory sdlc run start` and `watch` go through it; open old session runs are taken over and previewed (tests 32, 33).
- [ ] The old answer trigger and its fields, `engine/engine/behind.py` and `runs_in` are gone, and a start held behind the repo is found by `FactoryWait` (tests 34, 35).
- [ ] An open run that cannot move, and a pinned build with no worker, show in the engine's health on every face (test 36); the SDK and server versions are pinned exactly (test 37).
- [ ] 781's budgets and reliability tests hold (781's tests 15 to 22); lateness is derived from past waits and reminds on a durable timer (781's tests 9, 17, 24, 25).
- [ ] The run page and the health part have no sideways scroll at phone width and read in both themes (look:run-paused, look:health-stuck-run).
- [ ] Every rules file changed is listed in the Files table; none grants a tool, permission or setting; no AI attribution anywhere.

## Open Questions

- [x] Upgrade on continue-as-new (preview). Decided by the principal on 27 Dec: adopt, with the SDK and server pinned (test 37).
- [x] Activity pause. Decided: built here (section "Activity pause").
- [x] Notification. Decided: none by default; `tell-waiting` and `notify` are dropped; `run.late` stays an event any flow may listen to, because the reminder's timeout path needs it and it costs nothing when nobody listens.
- [x] Child workflows. Decided: used; the hand-off and the audit of every site.
- [x] Waits on every subject. Decided: one mechanism (`wait_of`, `_freed`, the same Update).
- [x] Runs in a session. Decided: everything moves to the engine; how a session drives and watches is "Runs in the engine".
- [x] Later tasks. Decided: L5 and L6 and the open-workflow guard are built; L1, the rest of L2, L3 and L4 are dropped for now.
- [ ] Split `[S]` (runs in the engine) into a second task? It touches about 150 files, mostly one-line edits to flows, blocks and test fixtures, and nothing of it depends on `[P1]` to `[P4]`'s code. Recommended: do not split, because a split leaves two wait mechanisms between the two tasks and this task's acceptance refuses that; if review finds the size unmanageable, split `[S]` out (the files tagged `[S]`), blocked by this task. An unattended run never runs `factory task new`.
- [ ] Temporal's pause when a step's retries are all non-retryable but `Paused`: the design assumes the server holds the retry of a paused activity and runs it on unpause (781 cites the page: "stops scheduling retries"). Recommended: the build proves it first with test 28 on the dev server (SDK 1.38.0, server 1.32.3); if the server behaves otherwise, the build stops and reports it, and the fallback is the `interrupted` path (`flow_end` records the step interrupted and `flow_next` runs it again) held by the run-log pause fact, which changes this section only.
- [ ] `run.waiting` and `run.ended` lose the `task` key (replaced by `target` and `subject`). Recommended: yes; no flow of the factory reads `task` (dispatch listens to the events as nets), and the build greps every project flow shipped to confirm.
