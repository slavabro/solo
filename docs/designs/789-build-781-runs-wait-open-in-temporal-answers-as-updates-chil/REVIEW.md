# Review: #789 — Build 781: runs wait open in Temporal, answers as Updates, child workflows, Activity pause, one wait mechanism for every subject, all runs in the engine

**Design:** [design.md](design.md)

## What This Does

Builds the approved design of task 781 with your answers of 27 Dec. A run that waits for a person stays one open workflow in Temporal and is answered by one atomic Update. Every run, a session's included, runs in the engine with one way to wait, answer and be late.

- **Your one decision:** keep "runs in the engine" (about 150 small edits to flows, blocks and test fixtures) in this task, or split it into a second task. Recommended: keep it here. A split would leave two ways of waiting between the two tasks, and this task's acceptance refuses that. A split-out part would have to follow the open-wait work anyway, because its watch reads the open wait.
- A waiting run is a Running workflow, shown in Temporal's own tools and on every face from one reader of waits. That reader keeps today's rule: a wait that cannot be read is listed as unreadable, never hidden. The answer is an Update that records once, even if someone clicks twice.
- A person can pause and unpause a running step on the Desk, the API and the CLI, through Temporal's Activity pause. Temporal owns the pause. The run log keeps a copy for the faces, and that copy follows Temporal even when the pause is made in Temporal's own UI. The page reads "pausing" until the step has stopped. A pause left standing is reminded like any other wait for a person.
- A step that fails for any other reason ends once with its real cause. It is never retried into a false "session lost".
- Waits, announcements and lateness work the same for a task, an environment, a project, a support case and any subject added later. Nobody is pushed by default.
- A session's run (`/factory:run`) runs in the engine through the engine's own commands: start, watch, answer, stop. The watch returns the question and the exact command that answers it, and the skill only asks you and sends your reply. The session executor, `runs_in`, the old answer trigger, the build-waiter folder and the duplicate `factory sdlc run` commands are removed.
- A start that finds the repo ahead of the engine waits as one waiter per piece of work, kept unique by Temporal's workflow id. Support signals wait the same way.
- An open run that cannot move shows in the engine's health on every face, named by run, flow and cause. It never holds a deploy, so it cannot block the build that would fix it.

## Data Changes

- `runs` store (run log)
  A pause mark is kept in a run's existing `data`: the step, whether it is still pausing or has stopped, who, why and when. Faces show it without asking Temporal. There is no schema change, and old closed runs keep "session" as where they ran.
- Search attribute `FactoryWait` is registered in the Temporal namespace. A start held behind the repo is a workflow named `build-wait/<key>`.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `engine/tests/test_flow_wait.py`
  [P1] [P2] [P3] [G] [C] [A] the wait, answer, hand-off, reminder, pause and `FactoryWait` behaviours on a time-skipping server with the real flow activities
- `engine/tests/test_flow_limits.py`
  [P1] [P3] budgets and reliability cases (781's tests 15 to 21)
- `engine/tests/test_session_in_engine.py`
  [S] a session's start, watch, answer and stop through the engine; the migration preview of open session runs
- `engine/tests/test_run_health.py`
  [H] the `runs` health part: a failing workflow task, a build with open runs and no poller
- `engine/tests/test_pins.py`
  [V] the SDK and server versions are pinned exactly (lock file, compose images)
- `engine/tests/histories/flow-wait-answer.json`
  [P1] a recorded history of a run that waits, is answered and continues as new
- `engine/tests/histories/flow-input-moved.json`
  [P1] the `FlowInput` a continue-as-new hands over, as this build writes it

## Modified Files

- `engine/engine/models.py`
  [P1] `AnswerInput`, `Answered`, `WaitFacts`, `Carried`, `FlowInput.carried`, trigger `moved`; [G] `WaitFacts` for every subject; [L6] `Carried.first_id` (the id a start held behind the repo first had); [A] `PauseNote`; [S] `Settling`, `SettledInput`; [L5] the trigger `answer` and the fields `answer_step`, `answer`, `answer_note` leave `FlowInput`
- `engine/engine/workflows/flow.py`
  [P1] [P2] [P3] 781's wait, `answer` Update, moves by continue-as-new, `FactoryWait`; [G] every wait kind sets `FactoryWait`; [C] the hand-off child; [A] `STEP_ACTIVITIES`, `PAUSABLE`, `is_lost`, the `step_paused`/`step_unpaused` Signals (a paused step sets `FactoryWait` `paused` and opens 781's reminder); [S] the `settled` Update; [L6] a start behind the repo hands its wait to the `build-wait/<key>` workflow, which waits in `_until` with `FactoryWait` `build` and no folder; [L5] the answer trigger branch goes
- `engine/engine/activities/flows.py`
  [P1] `flow_answer`, `flow_resume` (also takes a session run over), `flow_wait` (`WaitFacts`); [P3] `flow_remind`; [G] `_freed` tells every subject, not only a task; [A] `flow_exec`'s guard and paused exit; `flow_end` clears a pause fact of the step it ends; [L6] `flow_start` records no waiter: a start behind the repo starts `build-wait/<key>` with `USE_EXISTING`
- `engine/engine/activities/agent.py`
  [A] a cancel whose `cancellation_details().paused` is true stops the session cleanly, beats once with the paused mark, records the pause fact `paused`, signals `step_paused` and raises the retryable `Paused` error; the retry that follows reads the mark from its heartbeat details and resumes the step's own session
- `engine/engine/ops.py`
  [P1] `answer_flow` is one Update; `runs_without_workflow`, `keep_waits`; [P2] reconcile checks `FactoryWait` and the pause fact against Temporal; [P4] [L6] `move_upkeep` also moves flow and support runs (every Running workflow whose build is not current), at every reconcile; [A] `pause_run`, `unpause_run`, `pause_preview`; [S] `watch_run`; the flow editor's Runs-in field and its change, `FlowView.engine`, `runs_in_own`, `default_runs_in` and the block palette's `runs_in` filter go; [H] `stuck_runs` by visibility queries; [L6] `build_waiters`; `set_current` no longer tells a folder
- `engine/engine/attributes.py`
  [P2] `WAIT` (`FactoryWait`) in `KEYS`
- `engine/engine/health.py`
  [H] part `runs`: an open run that cannot move (a failing workflow task, a pinned build with no poller) is `degraded`, naming each run and why
- `engine/engine/api.py`
  [P1] the `reconcile` preview; [P2] the waiting read; [P3] the `waits` read and the `[waits]` settings named on it; [A] actions `flow-pause` and `flow-unpause`; [S] the `flow-watch` read (scope read, answers `still` at the liveness bound); [H] the health read carries `runs` and the stuck list
- `engine/engine/cli.py`
  [A] `factory engine flow pause RUN` and `factory engine flow unpause RUN`; [S] `factory engine flow watch RUN` (asks again on `still`); [P1] the reconcile preview prints; the inbox no longer says "answer it in a session"
- `engine/engine/desk/pages.py`
  [A] the run page's Pause (with its optional note) and Unpause (forms of the two actions, a word beside any colour), the refusal when no step runs, the board's paused mark; [G] the waiting read; [H] the engine page's table of runs that cannot move; [S] "Ran in" lists engine only for new runs
- `engine/engine/desk/samples.py`
  [A] [H] the `run` sample shows a running run (Pause and its note), a pausing and a paused run (Unpause, the paused word) and the refusal; the `inbox` sample a paused run's item; the `engine` sample the health with two stuck runs, so the looks at `/sample/run` and `/engine` see them
- `engine/engine/desk/server.py`
  [A] the two actions' forms go through the table; [S] the stop check no longer asks the executor; a read with `still` (a long poll) answers it at the liveness bound instead of 504
- `engine/engine/desk/inbox_pages.py`
  [S] the three "answer it in a session" branches go: every wait is answered on the Desk; [G] an item per kind: a decision offers its answer form, `paused` offers who, why, since when and Unpause, a hold says what it waits for and offers no action
- `engine/engine/desk/overview.py`
  [S] the failed-run list no longer filters on the executor
- `engine/engine/discuss.py`
  [S] no executor check
- `engine/engine/support/service.py`
  [S] no executor filter
- `engine/engine/support/adapters.py`
  [S] no executor filter
- `plugins/factory/sfactory/flow.py`
  [G] `wait_of` (every kind, any subject, `unread` when it cannot be read; takes over the body of `brief._wait_of`), `WaitOf`, `WAIT_KINDS`; [P1] `answer_refusal` asked by `flow_answer`; [S] `session_next`, `block`, the session branches of `begin`/`end`/`answer` and `inside_step` use go; `flow.answer` stays the one writer; [A] `paused` is a kind (`pausing` and `paused` in its sentence)
- `plugins/factory/sfactory/runlog.py`
  [P3] `waits` by step, `late`, `wait_report`; [A] `pause`, `paused`, `unpause` (the pause fact, a projection of Temporal's, keyed by step and activity, written as a check-and-write under `BEGIN IMMEDIATE`); [G] `wait_of(held, data)` is renamed `event_wait` (the name is `flow.wait_of`'s); `why` asks `flow.wait_of`; [S] `start` takes no executor (always the engine), `drive`, `driven`, `driven_dir` go
- `plugins/factory/sfactory/brief.py`
  [G] `_wait_of` goes into `flow.wait_of`; `waits` and `waiting_runs` call `flow.wait_of`; the inbox item names the kind and offers what the kind offers (`command_for`, one table both inboxes read); [S] the printed answer command is the engine's (`answer_command`, which `watch_run` returns too)
- `plugins/factory/sfactory/starts.py`
  [S] `START_COMMANDS`, `allowed`, `refusal` and the executor argument go: one place a run begins
- `plugins/factory/sfactory/sdlc.py`
  [S] `factory sdlc run` keeps `status` and `outputs` (run log reads that work with the engine off); `start`, `next`, `answer`, `stop` and `begin`, `end`, `exec` of a session go (the engine's commands are the one spelling: `factory engine flow run`, `watch`, `answer`, `stop`); `KNOWN_EXECUTORS` and `runs_in` leave the flow and block schema, and `check` warns of a `runs_in` line with its reason (the loader ignores it)
- `plugins/factory/sfactory/config.py`
  [P3] `[waits] remind`, `[waits] remind_after_seconds` in `WRITABLE_FACTS`; [S] `[sdlc] runs_in` goes
- `plugins/factory/sfactory/settingskinds.py`
  [S] the `executors` kind goes (nothing left to set)
- `plugins/factory/sfactory/bindings.py`
  [S] no `runs_in` in a binding's facts
- `plugins/factory/sfactory/cli.py`
  [G] [S] `factory inbox` prints the wait's kind and what the kind offers (the engine's answer command, or `factory engine flow unpause RUN`); no "a session" wording
- `plugins/factory/sfactory/doctor.py`
  [S] the doctor's scratch run begins through the one start
- `plugins/factory/sfactory/guard.py`
  [S] the hook that fenced a chat driving a session run goes (`runlog.driven`); a run's agent is fenced by the engine's settings
- `plugins/factory/sfactory/runner.py`
  [S] its docstring and allow-list name the engine's answer command only
- `plugins/factory/sfactory/delivery.py`
  [S] the hint names `factory engine flow run` only
- `plugins/factory/sfactory/outputs.py`
  [S] its docstring: one executor
- `plugins/factory/sdlc/catalog.toml`
  [P3] declares `run.late` and its data (run, target, subject, flow, step, attempt, reminded, waited); [G] `run.waiting` and `run.ended` say "a run" (any subject) and carry `target` and `subject`
- `plugins/factory/skills/run/SKILL.md`
  [S] the skill starts the run with `factory engine flow run`, watches it with `factory engine flow watch`, asks the principal at each wait and answers with the command the watch returns; no conversation or subagent step kind
- `docs/factory-toml.md`
  [P3] the `[waits]` section; [S] `[sdlc] runs_in` goes
- `docs/factory-sdlc.md`
  "Where a run executes" becomes "Where a run executes: the engine"; one wait mechanism; pause; `runs_in` goes; `factory sdlc run start` and its siblings give way to the engine's commands
- `docs/designs/engine.md`
  [P1] section 3 (one workflow per run, open across waits), section 6 (pinned, upgraded by continue-as-new); [S] the session executor leaves
- `docs/designs/safe-deploys.md`
  [P4] section 3: patch markers are the fallback for an open run on an old build only
- `engine/tests/test_flow_engine.py`
  [P1] [P4] [L5] [L6] the wait scenario on the new path; the two-build fixture; the answer-restarts-a-workflow and the build-waiter-folder cases go; `test_a_history_recorded_before_images_replays_and_its_start_carries_none` stops replaying `flow-417.json` on the new definition and asserts its start input decodes into the new `FlowInput` (test 34)
- `engine/tests/test_upkeep.py`
  [P1] [P2] [H] reconcile starts a workflow for a waiting run, previews it first, reports a `FactoryWait` with no wait
- `engine/tests/test_every_face.py`
  [P3] the `[waits]` settings and the `waits` read are held to every face
- `tests/test_runlog.py`
  [P3] `waits` by step, `late`, `wait_report`; [A] the pause fact: written once, keyed by step, unreadable told apart from absent; [S] `start` has no executor
- `tests/test_flow.py`
  [G] `wait_of` for each kind and every subject, its precedence, `unread`, the paused mark on every face; a hook-time read needing no Temporal; `flow.answer` with the engine off is gone with the session driver
- `plugins/factory/sdlc/blocks/add-to-file.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/approve.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/changed-since.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/check-commands.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/check-doc.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/check-flows.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/check-look.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/check-sandbox.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/ci-checks.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/complete-feature.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/deprecations.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/design-brief.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/design-task.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/design-unasked.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/dispatch-look.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/dispatch-start.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/draft-task.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/efficiency-patterns.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/efficiency.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/emit.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/fill-template.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/flow-apply.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/flow.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/health-report.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/implement-feature.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/landed.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/lane-look.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/lane.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/look-plan.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/look.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/machine.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/merge-brief.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/open-pr.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/probe-sandbox.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/production-facts.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/production-pause.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/production-request.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/production-resume.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/publish-release.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/queue.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/quick-change.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/report.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/review-bar.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/review-code.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/review-design.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/scope.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/settings-change.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/skillcheck.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/skills-inventory.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/skills-review.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/specs.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-answer.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-close.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-diagnose.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-escalate.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-file.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-mend.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-merge.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-open.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-push.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-resolve.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-route.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/support-triage.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/sync-docs.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/task-apply.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/task-check-draft.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/task-context.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/task-create-draft.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/task-file.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/task-move-check.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/task-move.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/task-start.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/tasks.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/tiers.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/triage-tasks.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/unasked.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/upgrade-plan.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/upgrade.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/blocks/verify.toml`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/deprecation-check.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/dispatch.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/doctor.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/feature-delivery.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/flow-apply.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/incident.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/landing.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/move-tasks.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/quick-change.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/settings-change.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/support-close.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/support-diagnose.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/support-sync.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/support.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/task-apply.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/task-intake.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/flows/test-suite.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/processes/architecture-doc.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/processes/efficiency.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/processes/release-notes.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/processes/skills-review.json`
  its `runs_in` line goes (one executor) [S]
- `plugins/factory/sdlc/processes/upgrade.json`
  its `runs_in` line goes (one executor) [S]
- `engine/tests/repo_fixture.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_actions.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_api.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]; [A] `flow-pause` and `flow-unpause` are actions of the one table; [S] `flow-watch` is a read that answers `still` at the bound (test 30, 32)
- `engine/tests/test_backlog_engine.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_config_live.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_desk.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]; [A] `pages.ACTIONS` offers Pause and Unpause on the run page (test 30)
- `engine/tests/test_desk_design.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_desk_links.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_discuss.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_flow_desk.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_flows_desk.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_ops.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_production.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_production_flows.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_script_step.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_support.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]; [L6] a support signal held behind the repo waits with `FactoryWait` `build` and goes on after a deploy; `OpenRuns.test_a_run_begun_before_support_goes_on_under_this_code` stops replaying `flow-417.json` on the new definition (test 34)
- `tests/test_bindings.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_block_facts.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_brief.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_callflow.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_ci_suites.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_configbranch.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_delivery.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_delivery_flow.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_designscope.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_doctor.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_flow_causes.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_flowlib.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_inputs.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_lane.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_machine.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_one_end.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_outputs.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_production_flows.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_reentry.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_report_steps.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_reports.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_ruler.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_script_outcomes.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_sdlc.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]; a flow and a block with `runs_in` load with the key ignored and `check` warns with the reason, and a `session` executor on a new run is refused
- `tests/test_settings_kinds.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_sfactory.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_starts.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_step_waits.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_suite_flows.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_support.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_targets.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `tests/test_waits.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/engine/activities/support.py`
  [L6] `support_take` no longer calls `behind.wait` or `behind.went_on`: a signal held behind the repo waits in its own workflow
- `engine/engine/workflows/support.py`
  [L6] its wait for the build after `BEHIND` sets `FactoryWait` `build`; `move_upkeep` wakes it with `build_current`, as it wakes a flow run
- `engine/engine/schedules.py`
  [S] the engine-start check (`starts.allowed`) goes
- `plugins/factory/hooks/hooks.json`
  [S] the guard hook's gate checks `FACTORY_RUN` only: the `driven/` folder it named goes
- `engine/engine/worker.py`
  [A] the step-error interceptor beside `Liveness`: every exception of the two step activities but `Paused` is raised again as a non-retryable error that keeps its type and message

## Deleted Files

- `engine/engine/behind.py`
  [L6] the build-waiter folder (`state/builds/waiting`) and its lock: a run waiting for the build is found by `FactoryWait`
- `engine/tests/test_behind.py`
  [L6] it tests the folder

Totals: 7 new, 196 modified, 2 deleted

## Key Decisions

- Why does Temporal own the pause, with only a copy in the run log? Temporal's UI can pause and unpause too. If the run log owned it, the two could disagree with nothing to bring them back together. Now the step itself, unpause and reconcile all bring the copy back in line with Temporal.
- Why is "watch" a long wait on the workflow and not a poll? An Update returns the moment the run needs you. Each watch carries a fixed id, so an abandoned watch never piles up on the run and never blocks your answer.
- Why is the stuck-run health kept out of the engine's overall status? The deploy's soak reads that status. One stuck run would otherwise stop every rollout, the fix included.

## Open Questions

- Split "runs in the engine" into its own task? Recommended: no (see the decision above).
- Does Temporal hold a paused step's retry, and keep the step's last progress note for the next try, on the pinned server? Recommended: the build proves it first. If it does not, the build stops and reports, and the fallback changes only the pause section.
- Does the pinned Temporal server offer the search fields the health and pause repair read (failing tasks, paused activities, deployment versions)? Recommended: the build confirms each first. If one is missing, it stops and reports which.
- Do `run.waiting` and `run.ended` drop their old `task` key, replaced by target and subject? Recommended: yes, after a check that no shipped flow reads it.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
