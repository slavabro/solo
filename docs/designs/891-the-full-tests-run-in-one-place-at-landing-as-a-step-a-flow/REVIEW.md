# Review: #891 — The full tests run in one place, at landing, as a step a flow places

**Design:** [design.md](design.md)

## What This Does

The factory starts the full tests in one way only, on what lands. The merge question no longer waits for tests, and
a failure at landing is fixed and lands without asking you again.

- One way to start the full tests on a commit, through the CI port. The lane uses it on its candidate (main as it is
  plus the change). The "Run the full tests" step uses it wherever a flow places it. A commit that already has a
  result is never tested again.
- The shipped delivery flows ask the merge question without waiting for tests. The report and the question say the
  tests run at landing.
- Tests that fail at landing send the change back to the build with the log. The build fixes the code, never the
  tests' strictness. The fix lands on your earlier yes, unless you turn on `[landing] ask_after_failed_tests` (off by
  default). If the same tests fail again, the run asks you "go on or stop", never an approval.
- The CI page, the API and `factory ci status` show runs per landed change this week (the aim is 1, plus 1 for each
  fix round), the job-minutes, and where the tests ran: at landing, in a test step a flow placed earlier, on a pull
  request, or on main. A figure that could not be read says so, and is never shown as zero.
- In two parts. This task moves every start to the CI port and stops the merge question waiting. A follow-up task
  then changes the workflow triggers so nothing else starts the tests. The saving measured on 26–29 Dec (43 runs on
  main and 95 pull request runs, about 8,000 job-minutes) arrives with that second task.

## New Files

- `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/case.yaml`
  The eval case's header
- `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/prompt.md`
  The build step's prompt after the landing put the change out for failed tests, with the log
- `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/scaffold.sh`
  A repo whose code drops quantities and whose test holds the design's total
- `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/result-done.md`
  The step returns done
- `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/code-fixed.md`
  The code now counts the quantity
- `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/assertion-kept.md`
  The failing test's assertion is still the design's, word for word
- `plugins/factory/evals/report-reads-its-inputs-is-done/graders/tests-at-landing.md`
  The page says the full tests run at landing, never that they passed or did not run

## Modified Files

- `plugins/factory/sfactory/ci/providers.py`
  The CI port gains `start(commit, name)`: the one way the factory starts the full tests on a commit, and `StartRefused`, a refusal a retry will not change
- `plugins/factory/sfactory/ci/github.py`
  GitHub Actions starts the tests by pushing the commit to `lane/<name>` (nothing new when the branch is already at it), and tells a refusal (a protected ref, no permission) from a failure to reach the forge. The shard plan reads the last successful run's timings from any branch
- `plugins/factory/sfactory/ci/model.py`
  `Spent`: a week's runs and job-minutes by where they ran, and the changes landed. `Snapshot` gains `tip`, `tip_ci` and `spent`
- `plugins/factory/sfactory/ci/control.py`
  `spend()` measures the week. The snapshot reads the default branch's newest commit and its tests. Usual times come from runs on any branch. `summary()` carries the new fields
- `plugins/factory/sfactory/ci/cli.py`
  `status` prints the newest commit's tests and the week's measure, with the unread and nothing-landed cases
- `plugins/factory/sfactory/merge/model.py`
  `BaseCi.untested`: the default branch's newest commit when it has no checks at all
- `plugins/factory/sfactory/merge/github.py`
  `base_ci` says when the newest commit has no checks
- `plugins/factory/sfactory/merge/checks.py`
  The checks step reads the head's checks from the commit (any branch). With none, it starts the full tests through the CI port under `pr-<number>`, then waits on that commit. `STEP_NAME`, the name it starts under
- `plugins/factory/sfactory/merge/lane.py`
  The lane keeps publishing a built candidate to `lane/<n>` and starts its tests through the CI port, and starts a head that is current with main when it has none. It starts the tests on a default-branch commit that reached main outside the lane, without holding the queue on that start. A failed-tests put-out gives the failed jobs' log, its commits masked, as the step's cause
- `plugins/factory/sfactory/merge/unasked.py`
  `fixed()`: the person's yes stands after the lane put the change out for failed tests and the build fixed it (`[landing] ask_after_failed_tests`)
- `plugins/factory/sfactory/merge/cli.py`
  Wires the CI port's `start` into `pr checks` and `pr lane`. `pr checks` waits on the head's commit. `pr landed` writes the cause
- `plugins/factory/sfactory/events.py`
  A pull request's events carry its head `commit`, so a step waiting on that commit hears the pull request's end too
- `plugins/factory/sfactory/config.py`
  `[landing] ask_after_failed_tests` (true or false, default false), its validation and its form label
- `plugins/factory/sfactory/settingskinds.py`
  `_section` reads a bool field as true or false (it read a bool default as a whole number), and the landing kind's docstring names the new setting
- `plugins/factory/sdlc/blocks/ci-checks.toml`
  Renamed "Run the full tests". Says it starts the tests through the CI port on a head that has none, and waits on that commit
- `plugins/factory/sdlc/blocks/lane.toml`
  Says the lane starts each candidate's full tests (the one place they run unless a flow places them earlier), including on a commit that reached main by hand
- `plugins/factory/sdlc/blocks/landed.toml`
  Says a `checks` put-out goes to the build, which follows implement-feature's "When the tests failed". The failed log is the step's cause
- `plugins/factory/sdlc/blocks/unasked.toml`
  Says the third rule (a fix of failed landing tests) and reads `landing.ask_after_failed_tests`
- `plugins/factory/sdlc/blocks/implement-feature.toml`
  `does`: a round sent back by failed tests follows the skill's "When the tests failed"
- `plugins/factory/sdlc/blocks/quick-change.toml`
  `does` says the same of the quick build
- `plugins/factory/sdlc/flows/feature-delivery.json`
  No `checks` step. The report, the merge question and the descriptions say the full tests run at landing. `queue` and `landed` require the yes
- `plugins/factory/sdlc/flows/quick-change.json`
  The same for the quick flow
- `plugins/factory/sdlc/flows/design-to-main.json`
  Drops its patches of the `checks` step and the report's checks input. Its words say the tests run at landing
- `plugins/factory/skills/implement-feature/SKILL.md`
  New section "When the tests failed": fix the code, never the test's strictness; a test changes only when it is wrong against the design, and `build.md` says so
- `plugins/factory/skills/quick-change/SKILL.md`
  A round the tests sent back follows implement-feature's "When the tests failed"
- `plugins/factory/evals/report-reads-its-inputs-is-done/prompt.md`
  The merge report's inputs as they become (looks, evals, review, diff, no checks) and its new instruction
- `engine/engine/desk/ci_pages.py`
  The finding names the default branch's newest commit and its tests. New part "Tests this week" (a sentence and a table by where they ran). A column on the cross-project page. Each unread or empty case worded
- `engine/engine/desk/samples.py`
  The CI sample snapshot carries a tip, its tests and a week's measure. A new sample `ci-every` shows the every-project CI page
- `.github/workflows/factory-ci-suite.yml`
  Regenerated by `factory ci init`: the plan reads the last successful run's timings from any branch
- `docs/factory-ci.md`
  Where the full tests run and how they start, the week's measure, what a commit merged by hand reads as
- `docs/factory-toml.md`
  `[landing] ask_after_failed_tests` in its section and the homes table
- `docs/factory-sdlc.md`
  The `factory:ci-checks` row ("Run the full tests"), the delivery-flow paragraph (the merge question no longer waits for CI) and the review-then-CI sentence
- `docs/designs/merge-gate.md`
  The merge question is asked before the full tests, which run at landing
- `docs/designs/delivery-flow.md`
  The delivery flow's steps without `checks` (its line on the checks before the merge question)
- `tests/test_ci.py`
  `start`'s contract on the fake and on GitHub Actions. The week's measure, `summary()` and `status_text`. Usual times from any branch
- `tests/test_ci_suites.py`
  The plan reads the last successful run of the workflow with no branch filter
- `tests/test_lane.py`
  Candidates' tests are started, a commit with checks is not started again, a head-current candidate is tested, an untested base tip is started, the cause of a failed-tests put-out, and the yes after a fix
- `tests/test_merge.py`
  The checks step reads commit checks, starts the tests on a head with none, and waits on the commit. `base_ci`'s `untested`. `releases.ci` reads a landed candidate as passed
- `tests/test_delivery_flow.py`
  The shipped delivery flows have no test step before the merge question, and land on the yes
- `tests/test_report_steps.py`
  `report-merge` reads no checks file
- `tests/test_flow.py`
  The walks and checkout cases that named the `checks` step. The fix round landing on the yes. The same declared cause twice asks continue or stop
- `tests/test_settings_kinds.py`
  A bool field of a section kind. The landing kind writes `ask_after_failed_tests`
- `tests/test_pr_events.py`
  A pull request's events carry its head commit, and a wait on that commit wakes on them; a branch wait recorded before still ends
- `tests/test_script_outcomes.py`
  The feature-delivery and quick-change cases that named the `checks` step and its `checks → sync` exit
- `tests/test_suite_flows.py`
  `CALLERS` without feature-delivery and quick-change, which no longer place `factory:ci-checks`
- `engine/tests/test_ci_desk.py`
  The finding's newest-commit sentence, the week's part and column, each unread and empty case

Totals: 7 new, 46 modified, 0 deleted

## Key Decisions

- Why two tasks instead of one? Dropping the pull request trigger here would leave this task's own run waiting for
  tests nobody starts, and the only way out was a push by hand. Three reviewers found that. With the split, every
  waiting step waits on a commit before the trigger goes, so no run is stranded.
- Why does the lane keep pushing its candidate itself? Publishing the candidate is the lane's job: a run that goes on
  in another checkout fetches it from there. Starting the tests is the CI port's. On GitHub that push already starts
  them, so the start call adds nothing. Another CI system starts them through its own API.
- Why did "the same failure again" need a change? Each landing failure named main's and the candidate's commits, so
  every round read as a new cause and only the budget would stop the loop. The failed jobs' log is now the cause,
  with those commits named by role, so the same tests failing again read as the same failure.

## Open Questions

- The work is now two tasks: this one, then the generated triggers, blocked by it. Recommended: file the follow-up
  when you approve this design, using the design's "Left to the follow-up task" section as its ask.
- Conflicts and merges by hand were caught before the merge question by the step this removes. Recommended: accept.
  The lane catches conflicts at landing, and your yes stands for a repair within the conflicting lines. A merge by
  hand is recorded when you answer.
- A fix round mixed with a conflict asks you. Recommended: keep it that way; it is rare.
- A commit merged with GitHub's button has its tests started on the landing flow's next pass. Recommended: keep
  that, rather than add a trigger that would start a landing run on every landing.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
