# Review: #891 — The full tests run in one place, at landing, as a step a flow places

**Design:** [design.md](design.md)

## What This Does

The full tests run once per change, on what lands: the change combined with main as it is. A failure there is fixed
and lands without asking you again.

- One way to start the full tests on a commit, through the CI port. The lane uses it on its candidate. The "Run the
  full tests" step uses it wherever a flow places it. A commit that already has a result is never tested again.
- `factory ci init` writes every project's test triggers: a push to `lane/…` only. Nothing runs on a push to main
  (it moves only to a commit the lane tested). Nothing runs on a push to a pull request either, unless the project
  sets `[ci] pull_requests` because it takes pull requests from outside its flows.
- The shipped delivery flows ask the merge question without waiting for tests. The report and the question say the
  tests run at landing.
- Tests that fail at landing send the change back to the build with the log. The build fixes the code, never the
  tests' strictness. The fix lands on your earlier yes (`[landing] ask_after_failed_tests`, default "never"). If the
  same tests fail again, the run asks you "go on or stop", never an approval.
- The CI page, the API and `factory ci status` show runs per landed change this week (the aim is 1, plus 1 a fix
  round), job-minutes, and where the tests ran.
- What it saves, on the 26–29 Dec runs: the 43 runs on main (2,460 job-minutes) and the 95 pull-request runs (5,564
  job-minutes) are not started. The 16 lane runs stay.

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

## Modified Files

- `plugins/factory/sfactory/ci/providers.py`
  The CI port gains `start(commit, name)`: the one way the factory starts the full tests on a commit. It also gains `trigger_files` and `trigger_problems`, the triggers `[ci]` gives a project's test workflows
- `plugins/factory/sfactory/ci/github.py`
  GitHub Actions starts the tests by pushing the commit to `lane/<name>`. Renders the test workflows' `on:` from `[ci]` and checks it. The shard plan reads the last successful run's timings from any branch
- `plugins/factory/sfactory/ci/settings.py`
  `[ci] pull_requests` (default false): every push to a pull request starts the full tests too
- `plugins/factory/sfactory/ci/write.py`
  CI's form reads and writes `pull_requests`
- `plugins/factory/sfactory/ci/model.py`
  `Spent`: a week's runs and job-minutes by where they ran, and the changes landed. `Snapshot` gains `tip`, `tip_ci` and `spent`
- `plugins/factory/sfactory/ci/control.py`
  `spend()` measures the week. The snapshot reads the default branch's newest commit and its tests. Usual times come from runs on any branch. A `[ci]` change also rewrites the test workflows' triggers. `summary()` carries the new fields
- `plugins/factory/sfactory/ci/cli.py`
  `init` writes the triggers, `check` holds them, `status` prints the week's measure and the newest commit's tests
- `plugins/factory/sfactory/merge/model.py`
  `BaseCi.untested`: the default branch's newest commit when it has no checks at all
- `plugins/factory/sfactory/merge/github.py`
  `base_ci` says when the newest commit has no checks
- `plugins/factory/sfactory/merge/checks.py`
  The checks step reads the head's checks from the commit (any branch). With none, it starts the full tests through the CI port, then waits on that commit
- `plugins/factory/sfactory/merge/lane.py`
  The lane starts its candidate's tests through the CI port, even a head that is current with main. It starts the tests on a default-branch commit that reached main outside the lane. A failed-tests put-out gives the failed jobs' log as the step's cause
- `plugins/factory/sfactory/merge/unasked.py`
  `fixed()`: the person's yes stands after the lane put the change out for failed tests and the build fixed it (`[landing] ask_after_failed_tests`)
- `plugins/factory/sfactory/merge/cli.py`
  Wires the CI port's `start` into `pr checks` and `pr lane`. `pr checks` waits on the head's commit. `pr landed` writes the cause
- `plugins/factory/sfactory/events.py`
  A pull request's events carry its head `commit`, so a step waiting on that commit hears the pull request's end too
- `plugins/factory/sfactory/config.py`
  `[landing] ask_after_failed_tests` ("never" or "always", default "never"), its validation and its form label
- `plugins/factory/sfactory/settingskinds.py`
  The landing kind's docstring names the new word setting
- `plugins/factory/sdlc/blocks/ci-checks.toml`
  Renamed "Run the full tests". Says it starts the tests through the CI port on a head that has none, and waits on that commit
- `plugins/factory/sdlc/blocks/lane.toml`
  Says the lane starts each candidate's full tests (the one place they run unless a flow places them earlier), including on a commit that reached main by hand
- `plugins/factory/sdlc/blocks/landed.toml`
  Says a `checks` put-out goes to the build, which fixes the code and never the tests' strictness. The failed log is the step's cause
- `plugins/factory/sdlc/blocks/unasked.toml`
  Says the third rule (a fix of failed landing tests) and reads `landing.ask_after_failed_tests`
- `plugins/factory/sdlc/blocks/implement-feature.toml`
  `does`: a round sent back by failed tests fixes the code, never the tests' strictness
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
- `engine/engine/desk/ci_pages.py`
  The finding names the default branch's newest commit and its tests. New part "Tests this week" (a sentence and a table by where they ran). A column on the cross-project page. The settings form's `pull_requests` field
- `engine/engine/desk/samples.py`
  The CI sample snapshot carries a tip, its tests and a week's measure
- `.github/workflows/ci.yml`
  Regenerated by `factory ci init`: the full tests start on a push to `lane/**` only
- `.github/workflows/factory-ci-suite.yml`
  Regenerated by `factory ci init`: the plan reads the last successful run's timings from any branch
- `docs/factory-ci.md`
  Where the full tests run and how they start, `[ci] pull_requests` and why a project sets it, the week's measure, what a commit merged by hand reads as
- `docs/factory-toml.md`
  `[ci] pull_requests` and `[landing] ask_after_failed_tests` in their sections and the homes table
- `tests/test_ci.py`
  Triggers rendered, written and checked. The measured runs replayed. `start` pushes once. The week's measure. `pull_requests` read and written
- `tests/test_ci_suites.py`
  The plan reads the last successful run of the workflow with no branch filter
- `tests/test_lane.py`
  Candidates' tests are started, a commit with checks is not started again, a head-current candidate is tested, an untested base tip is started, the cause of a failed-tests put-out, and the yes after a fix
- `tests/test_merge.py`
  The checks step reads commit checks, starts the tests on a head with none, and returns the head
- `tests/test_delivery_flow.py`
  The shipped delivery flows have no test step before the merge question, and land on the yes
- `tests/test_report_steps.py`
  `report-merge` reads no checks file
- `tests/test_flow.py`
  The walks and checkout cases that named the `checks` step
- `tests/test_settings_kinds.py`
  The landing kind writes `ask_after_failed_tests`
- `tests/test_pr_events.py`
  A pull request's events carry its head commit, and a wait on that commit wakes on them
- `engine/tests/test_ci_desk.py`
  The finding's newest-commit sentence, the week's part and column, the `pull_requests` field

Totals: 6 new, 43 modified, 0 deleted

## Key Decisions

- Why does the existing "Wait for the checks" step become "Run the full tests" instead of a new block? It already
  waits, re-runs once and reads the log. It now also starts the tests on a head that has none. The `upgrade` and
  `skills-review` flows keep using it, and any flow can place it earlier.
- Why does the lane stay one step, instead of being split into build, test and land? Splitting would break its train
  of candidates and copy the re-run rules into two places. The lane calls the same CI-port start the step uses.
- Why did "the same failure again" need a change? Each landing failure carried main's and the candidate's commit,
  so every round read as a new cause and only the budget would stop the loop. A failed-tests put-out now gives the
  failed jobs' log as its cause.
- What does a commit merged with GitHub's button read as? Main's newest commit has no tests yet. The lane does not
  hold on it, the deploy keeps the newest commit that passed, and the landing flow's next pass starts its tests.

## Open Questions

- This change's own pull request gets no CI run, because it removes the trigger. The engine on main still places
  the old "wait for the checks" step in this run. Recommended: one change, and you start the head's tests by hand
  this once: push the head to `lane/<pr>`, then pause and unpause the run. The alternative needs no hand but costs a
  second approval: split the triggers into a follow-up task.
- Conflicts and merges by hand were caught before the merge question by the step this removes. Recommended: accept.
  The lane catches conflicts at landing and your yes stands for a repair within the conflicting lines. A merge by
  hand is recorded when you answer.
- A fix round mixed with a conflict asks you. Recommended: keep it that way; it is rare.
- Recommended: one task (about 49 files), not split.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
