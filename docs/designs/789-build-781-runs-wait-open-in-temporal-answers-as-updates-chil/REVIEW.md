# Review: #789 — Build 781: runs wait open in Temporal, answers as Updates, child workflows, Activity pause, one wait mechanism for every subject, all runs in the engine

**Design:** [design.md](design.md)

## What This Does

Builds the approved design of task 781 with your answers of 27 Dec, so a run that waits for a person stays one open workflow in Temporal, is answered by one atomic Update, and every run (a session's too) runs in the engine with one way to wait, answer and be late.

- A waiting run is a Running workflow, shown in Temporal's own tools and on every face from one reader of waits; the answer is an Update that records once, even if clicked twice.
- A person can pause and unpause a running step on the Desk, the API and the CLI, through Temporal's Activity pause; the session stops and its work is kept.
- Waits, announcements and lateness work the same for a task, an environment, a project, a support case and any subject added later; nobody is pushed by default.
- A session's run (`/factory:run`) is started in the engine and watched from the conversation; the session executor, `runs_in`, the old answer trigger and the build-waiter folder are removed.
- An open run that cannot move, or a build with open runs and no worker, shows in the engine's health on every face.

## Data Changes

- `runs` store (run log)
  A pause is kept in a run's existing `data` (who, why, when), so faces can show it without asking Temporal. No schema change; old closed runs keep "session" as where they ran.
- Search attribute `FactoryWait` is registered in the Temporal namespace.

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
  [P1] `AnswerInput`, `Answered`, `WaitFacts`, `Carried`, `FlowInput.carried`, trigger `moved`; [G] `WaitFacts` for every subject; [S] `Settling`; [L5] the trigger `answer` and the fields `answer_step`, `answer`, `answer_note` leave `FlowInput`
- `engine/engine/workflows/flow.py`
  [P1] [P2] [P3] 781's wait, `answer` Update, moves by continue-as-new, `FactoryWait`; [G] every wait kind sets `FactoryWait`; [C] the hand-off child; [S] the `settled` Update; [L6] a start behind the repo waits in `_until` with `FactoryWait` `build` and no folder; [L5] the answer trigger branch goes
- `engine/engine/activities/flows.py`
  [P1] `flow_answer`, `flow_resume` (also takes a session run over), `flow_wait` (`WaitFacts`); [P3] `flow_remind`; [G] `_freed` tells every subject, not only a task; [L6] `flow_start` records no waiter
- `engine/engine/activities/agent.py`
  [A] a cancel whose `cancellation_details().paused` is true stops the session cleanly and raises the retryable `Paused` error; the retry that follows resumes the step's own session
- `engine/engine/ops.py`
  [P1] `answer_flow` is one Update; `runs_without_workflow`, `keep_waits`; [P2] reconcile checks `FactoryWait`; [P4] `move_upkeep` also moves flow runs, at every reconcile; [A] `pause_run`, `unpause_run`, `pause_preview`; [S] `start_run` for a session's start and `watch_run`; [H] `stuck_runs`; [L6] `set_current` no longer tells a folder
- `engine/engine/attributes.py`
  [P2] `WAIT` (`FactoryWait`) in `KEYS`
- `engine/engine/health.py`
  [H] part `runs`: an open run that cannot move (a failing workflow task, a pinned build with no poller) is `degraded`, naming each run and why
- `engine/engine/api.py`
  [P1] the `reconcile` preview; [P2] the waiting read; [P3] the `waits` read and the `[waits]` settings named on it; [A] actions `flow-pause` and `flow-unpause`; [S] the `flow-run` action takes a session's start and a `watch` read; [H] the health read carries `runs`
- `engine/engine/cli.py`
  [A] `factory engine flow pause
- `engine/engine/desk/pages.py`
  [A] the run page's Pause and Unpause (forms of the two actions, a word beside any colour); [G] the waiting read; [S] "Ran in" lists engine only for new runs
- `engine/engine/desk/samples.py`
  [A] [H] the `run` sample shows a paused run (Pause/Unpause, the paused word) and the `engine` sample shows the health with a stuck run, so the looks at `/sample/run` and `/engine` see them
- `engine/engine/desk/server.py`
  [A] the two actions' forms go through the table; [S] the stop check no longer asks the executor
- `engine/engine/desk/inbox_pages.py`
  [S] the three "answer it in a session" branches go: every wait is answered on the Desk
- `engine/engine/desk/overview.py`
  [S] the failed-run list no longer filters on the executor
- `engine/engine/discuss.py`
  [S] no executor check
- `engine/engine/support/service.py`
  [S] no executor filter
- `engine/engine/support/adapters.py`
  [S] no executor filter
- `plugins/factory/sfactory/flow.py`
  [G] `wait_of` (every kind, any subject), `WAIT_KINDS`; [P1] `answer_refusal` asked by `flow_answer`; [S] `session_next`, `block`, the session branches of `begin`/`end`/`answer` and `inside_step` use go; `flow.answer` stays the one writer; [A] `paused` is a kind
- `plugins/factory/sfactory/runlog.py`
  [P3] `waits` by step, `late`, `wait_report`; [A] `pause`, `unpause` and the paused fact in the run's `data`; [S] `start` takes no executor (always the engine), `drive`, `driven`, `driven_dir` go
- `plugins/factory/sfactory/brief.py`
  [G] the inbox item names the kind from `wait_of`; [S] the printed answer command is the engine's
- `plugins/factory/sfactory/starts.py`
  [S] `START_COMMANDS`, `allowed`, `refusal` and the executor argument go: one place a run begins
- `plugins/factory/sfactory/sdlc.py`
  [S] `factory sdlc run start
- `plugins/factory/sfactory/config.py`
  [P3] `[waits] remind`, `[waits] remind_after_seconds` in `WRITABLE_FACTS`; [S] `[sdlc] runs_in` goes
- `plugins/factory/sfactory/settingskinds.py`
  [S] the `executors` kind goes (nothing left to set)
- `plugins/factory/sfactory/bindings.py`
  [S] no `runs_in` in a binding's facts
- `plugins/factory/sfactory/cli.py`
  [G] [S] `factory inbox` prints the wait's kind and the engine's answer command; no "a session" wording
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
  [S] the skill starts the run in the engine, watches it, asks the principal at each wait and answers through the engine; no conversation or subagent step kind
- `docs/factory-toml.md`
  [P3] the `[waits]` section; [S] `[sdlc] runs_in` goes
- `docs/factory-sdlc.md`
  "Where a run executes" becomes "Where a run executes: the engine"; one wait mechanism; pause; `runs_in` goes
- `docs/designs/engine.md`
  [P1] section 3 (one workflow per run, open across waits), section 6 (pinned, upgraded by continue-as-new); [S] the session executor leaves
- `docs/designs/safe-deploys.md`
  [P4] section 3: patch markers are the fallback for an open run on an old build only
- `engine/tests/test_flow_engine.py`
  [P1] [P4] [L5] [L6] the wait scenario on the new path; the two-build fixture; the answer-restarts-a-workflow and the build-waiter-folder cases go
- `engine/tests/test_upkeep.py`
  [P1] [P2] [H] reconcile starts a workflow for a waiting run, previews it first, reports a `FactoryWait` with no wait
- `engine/tests/test_every_face.py`
  [P3] [A] the `[waits]` settings, the `waits` read and the two pause actions are held to every face
- `tests/test_runlog.py`
  [P3] `waits` by step, `late`, `wait_report`; [A] the paused fact; [S] `start` has no executor
- `tests/test_flow.py`
  [G] `wait_of` for each kind and every subject; a hook-time read needing no Temporal; `flow.answer` with the engine off is gone with the session driver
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
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_backlog_engine.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_config_live.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
- `engine/tests/test_desk.py`
  its session-run fixtures and flows with `runs_in` become engine runs [S]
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
  its session-run fixtures and flows with `runs_in` become engine runs [S]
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
  its session-run fixtures and flows with `runs_in` become engine runs [S]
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

## Deleted Files

- `engine/engine/behind.py`
  [L6] the build-waiter folder (`state/builds/waiting`) and its lock: a run waiting for the build is found by `FactoryWait`
- `engine/tests/test_behind.py`
  [L6] it tests the folder

Totals: 7 new, 191 modified, 2 deleted

## Key Decisions

- Why one task and not two? The session move touches about 150 files (mostly one-line edits), but splitting would leave two wait mechanisms between the two tasks, which this task's acceptance refuses. It can be split out cleanly if you prefer.
- Why does a paused step retry at all? Temporal holds a retry while an activity is paused, so the only retry allowed is the one a pause creates; any other retry stops at once as "lost". No attempt count is chosen.
- Why no notification? Your answer 3: waiting and late runs are shown, never pushed. The reminder timer still marks a run late and emits `run.late` for any flow that wants it.
- Why a long-poll Update for watching a run? It is Temporal's own way to say "tell me when it changes", with no poll loop in any face.

## Open Questions

- Split the session move into its own task? Recommended: no, keep one task; split only if the size cannot be reviewed.
- Does the server hold a paused activity's retry as the pause page says? Recommended: the build proves it first with a test on the dev server; if not, the fallback is the existing "interrupted, run the step again" path held by the run-log pause fact.
- `run.waiting` and `run.ended` lose the `task` key (they carry the subject's kind and name instead). Recommended: yes; nothing reads it.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
