# Review: #891 — The full tests run in one place, at landing, as a step a flow places

**Design:** [design.md](design.md) (Part 1, built by this task) and [design-part-2.md](design-part-2.md) (Part 2, the
generated triggers, built second)

## What This Does

The full tests of a project become one managed unit. They have one owner and one way to start them, they run at
landing, and you can see, measure, move and steer them on the Desk, in the API and in the CLI alike.

- What you approved last time stays. There is one start, through the CI port. The lane and the "Run the full tests"
  step share it and share one verdict. Your yes stands after a fix of failed landing tests, and the failed jobs' log
  is the cause the fix reads.
- What the full tests are is said in one place. They are the workflows a push to the lane starts (on FamilyOffice,
  only "Tests" of its four router workflows), their checks, and the gate when one is named. They always run whole:
  no step runs a part of them. A build's own named tests are not part of this. A project with no CI, with CI the
  factory has no port for, or with no workflow the lane starts says so in words.
- A commit is tested once. The CI port itself refuses to start a commit that already has a run, and a shared test
  suite holds every CI system to that rule. It runs on a stand-in CI system and on GitHub Actions over real git. A
  start the CI system refuses for good holds the lane, says why, and is tried again on the lane's next pass. It never
  goes to the build as if the code had failed.
- Where they run is one read: at landing (always, with the reason it can't be removed), plus every flow step that
  runs them. It shows on the CI page, on each flow's page, in `factory ci status` and in the API. You place, move or
  remove the step with the flow change that already exists: the flow's draft, then "change it live". `sdlc check`
  refuses two placements and says why: the step with no pull request before it, and a project left with no lane.
- This week's measures, per project, each from records the factory already keeps:
  - runs per landed change, and job-minutes by place;
  - time on the clock and time waiting for a runner;
  - time from your yes to landed;
  - landings whose tests failed, fix rounds, and runs that reached "go on or stop";
  - the flaky list: every check, and every test the log names, that failed and then passed on the same commit,
    plus jobs the world ended;
  - the lane's queue and how many landings an hour it can do.

  The Tests part and `factory ci status` open with one headline sentence. A figure that could not be read says
  "not read", never 0.
- One "Tests" settings form, on every face. It shows each setting by the name its owner gives it, with its home and
  what changing it does. The settings are `[ci] provider`, `order`, `gate` and (Part 2) `pull_requests`, plus
  `[landing] ask_after_failed_tests` and `candidates`. The re-run rule is shown as fixed, with the reason. A check
  makes sure every face shows the same form.
- In two parts. Part 1 is everything above. Part 2 stops the test workflows starting the tests on pull requests and
  on main. That is where the measured saving comes from: 138 of 154 runs, about 8,000 job-minutes in three days.
  Part 2 is designed to the same depth here and is built second. It refuses to change a project's triggers while
  any run there still waits on a branch's CI. It also proves that a run already open follows a moved test step at
  its next step, which needs #695 ("Running runs move to a changed flow at their next step").

## Data Changes

- The CI memory file (`ci/<project>.json`)
  A new key, `attempts`, holds each finished run's earlier attempts: how each ended, its failed jobs, its minutes
  and its failed log. These are read once and kept for the same window as the jobs already held there. A finished
  attempt never changes, and GitHub drops old logs. The jobs already held are now keyed by the run and its attempt,
  so a re-run's minutes are not counted twice. No new store, and no migration: an older key is asked again once.
- The lane's queue
  An entry the CI system refused to start is recorded as refused, with the reason, so the lane holds and retries it.
  A change put out for failed tests keeps the commit that was tested, so the week can say which commits were tested
  at landing.

## New Files, Modified Files, Deleted Files and Totals

## New Files

- `plugins/factory/sfactory/ci/fulltests.py`
  The one owner of "the full tests": the unit (`FullTests`, `of`), where they run (`Place`, `places`, `flow_sentence`), the settings that steer them (`SETTINGS`, each label read from the setting's owner), and the Tests read every face shows (`Tests`, `read`, `summary`, `text`)
- `plugins/factory/sfactory/ci/measure.py`
  The week's measures from the records already held: runs and job-minutes by place, time on the clock and waiting for a runner, the person's yes to landed, landings whose tests failed, fix rounds, go-on-or-stop runs, the re-runs (the flaky list) and the lane's wait and capacity; `lede`, the week's one headline sentence
- `plugins/factory/sfactory/ci/testnames.toml`
  The registry of test runners whose failed-test lines the flaky list reads (unittest, pytest, go test, jest), each a pattern with a sample line: data, so another runner is one entry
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
- `tests/ci_contract.py`
  `StartContract`, the conformance suite every CI system's `start` passes
- `tests/test_ci_fulltests.py`
  The unit in each case (configured, none, no lane-started workflow, a CI with no port), the places from the flows in force, `flow_sentence`, `SETTINGS` and their owners' labels, `summary` and `text`
- `tests/test_ci_measure.py`
  Every figure of the week worked out by hand from fixtures, the unread and nothing-landed cases, `lede`, the flaky list, `failed_tests` on each registry entry's sample

## Modified Files

- `plugins/factory/sfactory/ci/providers.py`
  The CI port gains `full_tests(files)` (which workflows are the full tests), `start(commit, name)` (the one way the factory starts them, nothing new on a commit that has a run), `attempts(pipeline)` (a re-run's earlier attempts), `names_left()` (the names a start left something under) and `StartRefused`
- `plugins/factory/sfactory/ci/github.py`
  GitHub Actions: the full tests are the workflows a push to a lane branch (`lane/**`) starts; `start` pushes the commit to `lane/<name>` unless a run of them is on it, and tells a refusal (`gitrepo.refused`) from a forge it could not reach; `attempts` reads each earlier attempt's conclusion, failed jobs, minutes and failed log. The shard plan reads the last successful run's timings from any branch
- `plugins/factory/sfactory/ci/model.py`
  `Attempt`. `Snapshot` gains `tip` and `tip_ci`
- `plugins/factory/sfactory/ci/control.py`
  The snapshot reads the default branch's newest commit and its tests; `tip_words`, the one sentence for them. Usual times come from runs on any branch. `held_jobs` keys a run's jobs by the run and its attempt; `held_attempts` holds a finished run's earlier attempts in the CI memory beside them. Reads are bounded and resume: `Round` asks at most `[at_once] remote` calls about finished runs not held, side by side (a run's earlier attempts cost `Provider.attempts_calls`; the list is read by `gh.py` `api_all`), and each answer is held as it comes (an entry held by the run alone serves a run on its first attempt); until every run of the week is read the figures say "N of M runs read so far" (`Week.pending`). `summary()` carries `tip` and `tip_ci`
- `plugins/factory/sfactory/ci/write.py`
  `WORDS`: the name each `[ci]` key has on the form and in `changes` (today inline in `changes`), read by the Tests form too
- `plugins/factory/sfactory/merge/gitrepo.py`
  `REFUSED` and `refused(words)`: the one place that reads git's words for a push the forge refused for good (a branch rule, no permission), used by the lane's publishing push and GitHub Actions' `start`
- `plugins/factory/sfactory/ci/cli.py`
  `status` prints the newest commit's tests and the Tests part (`fulltests.text`); `--json` carries it under `tests`
- `plugins/factory/sfactory/merge/model.py`
  `BaseCi.untested`: the default branch's newest commit when it has no checks at all
- `plugins/factory/sfactory/merge/github.py`
  `base_ci` says when the newest commit has no checks
- `plugins/factory/sfactory/merge/checks.py`
  The checks step reads the head's checks from the commit (any branch). With none, it starts the full tests through the CI port under `pr-<number>`, then waits on that commit; a refusal for good ends it with the word `refused`. `STEP_NAME`, `REFUSED_WORD`, and `without_checks`, the one reading of a commit with no checks that the step and the lane share
- `plugins/factory/sfactory/merge/lane.py`
  The lane publishes a built candidate and starts its full tests through the CI port, starts a head current with main, starts a newest default-branch commit with none without holding the queue on it, reads a commit with no checks through `checks.without_checks`, records a start the CI system refused on the entry and holds until a start goes through, keeps the candidate of a `checks` put-out, and gives that put-out the failed jobs' log, its commits masked, as the step's cause. Each pass sweeps: it forgets what `start` left under the names of pull requests no longer open (`sweep`), and `pending` counts such names as work, except one the CI system refused to drop for good (`ForgetRefused`), which is said, shown as "Not dropped" in every face and kept in the lane's record (`refused_drops`) until a pass drops it
- `plugins/factory/sfactory/merge/unasked.py`
  `fixed()`: the person's yes stands after the lane put the change out for failed tests and the build fixed it (`[landing] ask_after_failed_tests`)
- `plugins/factory/sfactory/merge/cli.py`
  Wires the CI port's `start` into `pr checks` and `pr lane`. `pr checks` waits on the head's commit. `pr landed` writes the cause. `ci_configured` also reads CI as running when the default branch's newest commit carries checks (a CI the factory has no port for)
- `plugins/factory/sfactory/events.py`
  A pull request's events carry its head `commit`, so a step waiting on that commit hears the pull request's end too
- `plugins/factory/sfactory/config.py`
  `[landing] ask_after_failed_tests` (true or false, default false), its validation and its form label
- `plugins/factory/sfactory/settingskinds.py`
  `_section` reads a bool field as true or false (it read a bool default as a whole number), and the landing kind's docstring names the new setting
- `plugins/factory/sfactory/sdlc.py`
  Block fields `needs_before` (a role an earlier step of the same flow has) and `needs_elsewhere` (a role a step of some flow of the project has). `landing_problems` holds `needs_before`; the new `elsewhere_problems` holds `needs_elsewhere`; both are floors `live_problems` refuses. `flow_steps`, the public form of the steps a flow runs
- `plugins/factory/sfactory/flow.py`
  `asked_again(run_id, step)`: whether a step's failures reached the go-on-or-stop question, read from its kept causes
- `plugins/factory/sdlc/catalog.toml`
  The role `lands`: the step that lands changes, whose full tests are the ones that count
- `plugins/factory/sdlc/blocks/ci-checks.toml`
  Named "Run the full tests". `does` says it starts them through the CI port on a head that has none and waits on that commit, and ends `refused` when the CI system refuses for good; the stale `[landing] reruns` words go. `needs_before = ["opens_pr"]`; `outcomes` gains `refused`
- `plugins/factory/sdlc/blocks/lane.toml`
  `role = "lands"`. `does` says the lane starts each candidate's full tests, the one place they always run, and holds while the CI system refuses a start; the stale `[landing] reruns` words go
- `plugins/factory/sdlc/blocks/queue.toml`
  `needs_elsewhere = ["lands"]`: a flow that queues changes needs a step that lands them somewhere in the project
- `plugins/factory/sdlc/processes/upgrade.json`
  Its `checks` step's `exits` gain `"refused": "end"`: a refusal no change can fix never goes back to the agent step
- `plugins/factory/sdlc/processes/skills-review.json`
  The same exit on its `checks` step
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
- `engine/engine/factory.py`
  Exposes `ci_fulltests` and `ci_measure` to the engine
- `engine/engine/ops.py`
  `tests_read(settings, project)`, the one service behind the `tests` read. `FlowView.full_tests`, the flow page's sentence
- `engine/engine/api.py`
  The read `tests` (`/projects/{project}/tests`) with `settings=TESTS_FORM`
- `engine/engine/desk/ci_pages.py`
  The finding names the default branch's newest commit and its tests. The new "Tests" part: what they are, where they run, this week, and the settings in two groups by home. Each unread and empty case worded
- `engine/engine/desk/pages.py`
  `flow_body` opens with where this flow's full tests run (`FlowView.full_tests`)
- `engine/engine/desk/server.py`
  The project CI page reads `ops.tests_read` beside the snapshot and passes it on
- `engine/engine/desk/samples.py`
  The CI sample gets a tip, its tests and a Tests read (unit, places, a week, settings)
- `.github/workflows/factory-ci-suite.yml`
  Regenerated by `factory ci init`: the plan reads the last successful run's timings from any branch
- `docs/factory-ci.md`
  New section "The full tests": what they are, where they run and how to move them, the week's measures with each source, the Tests settings, the conformance suite, what a commit merged by hand reads as
- `docs/factory-toml.md`
  `[landing] ask_after_failed_tests` in its section and the homes table; the Tests form named under `[ci]` and `[landing]`
- `docs/factory-sdlc.md`
  The `factory:ci-checks` row ("Run the full tests"), the block fields `needs_before` and `needs_elsewhere`, the delivery-flow paragraph (the merge question no longer waits for CI) and the review-then-CI sentence
- `docs/designs/merge-gate.md`
  The merge question is asked before the full tests, which run at landing
- `docs/designs/delivery-flow.md`
  The delivery flow's steps without `checks`
- `tests/test_ci.py`
  The contract on the stand-in CI system (`FakeProvider`) and on GitHub Actions over real git. `full_tests`, `attempts`, the tip and its words, `summary`, `status_text` and `ci status`, usual times from any branch, `held_jobs` by attempt, `held_attempts`
- `tests/test_ci_suites.py`
  The plan reads the last successful run of the workflow with no branch filter
- `tests/test_lane.py`
  Candidates are started, a commit with a run is not started again, a head-current candidate is started, an untested tip is started, a docs-only change passes, the cause of a failed-tests put-out, and the yes after a fix
- `tests/test_merge.py`
  The checks step reads commit checks, starts the tests on a head with none, and waits on the commit. `base_ci`'s `untested`. `releases.ci` reads a landed candidate as passed
- `tests/test_delivery_flow.py`
  The shipped delivery flows have no test step before the merge question, and land on the yes
- `tests/test_report_steps.py`
  `report-merge` reads no checks file
- `tests/test_flow.py`
  The walks and checkout cases that named the `checks` step. The fix round landing on the yes. The same declared cause twice asks continue or stop, and `asked_again` reads it
- `tests/test_settings_kinds.py`
  A bool field of a section kind. The landing kind writes `ask_after_failed_tests`; `config.load` refuses one that is not true or false
- `tests/test_pr_events.py`
  A pull request's events carry its head commit, and a wait on that commit wakes on them; a branch wait recorded before still ends
- `tests/test_script_outcomes.py`
  The feature-delivery and quick-change cases that named the `checks` step and its `checks → sync` exit
- `tests/test_suite_flows.py`
  `CALLERS` without feature-delivery and quick-change, which no longer place `factory:ci-checks`
- `tests/test_sdlc.py`
  `sdlc check` refuses "Run the full tests" with no pull request before it, and a project whose flows queue changes with no lane; it takes the step placed before the merge question
- `engine/tests/test_ci_desk.py`
  The finding's newest-commit sentence; the Tests part's sub-parts in each case; the flow page's sentence
- `engine/tests/test_config_live.py`
  A "Run the full tests" step placed through the draft and published is read by the next run and by the places read
- `engine/tests/test_every_face.py`
  Each row of the Tests form names an action whose `settings=` in `engine/api.py` holds that setting; the `tests` read returns `fulltests.summary` for a fixture project

Totals: 13 new, 62 modified, 0 deleted

## Key Decisions

- Why are the full tests "the workflows a lane push starts", not every workflow that calls the router? On
  FamilyOffice all four workflows call the router, but only "Tests" is the suite. A push to the lane is what the
  factory itself does to start them, so that is the one fact that marks them on any project.
- Why does the CI port itself refuse a commit that has a run, instead of each caller checking? One rule in one
  place means every caller gets it, now and later. The conformance suite can then prove it for any CI system.
- Why is the re-run rule shown as fixed, not made a setting? A re-run count setting existed and was retired for the
  once-per-cause rule. Bringing it back would let a flaky test hide behind more re-runs. The flaky list now names
  every flake the one re-run hides.

## Open Questions

- Part 2 is its own task, blocked by this task only, with design-part-2.md as its design. It does not wait for #695:
  a run in flight following a changed flow at its next step is #695's own proof, and Part 2 keeps only its own guard
  (it refuses to change a project's triggers while a run there waits on a branch's CI). The person files it.
- A test runner the factory does not know yet (the list ships with unittest, pytest, go test and jest): such a
  project gets the flaky list by check only, until the runner is added to the factory's list. Recommended: keep the
  list the factory's for now. A project-side setting would be a key the engine on main cannot read while this task
  is built.
- A flaky test seen twice in a week: file a fix task for it automatically. Recommended, as a follow-up task, since
  filing is its own decision.
- Placing "Run the full tests" after the change is queued: allow it, and let the week's "test step" row show what it
  costs. Recommended, because nothing breaks.
- Turning `[ci] pull_requests` back on adds the trigger with the default branch only, without copying path
  filters. Recommended, because copying filters the project wrote for another event would be a guess.
- No "runs per landed change" column on the every-project CI page. Recommended: each project's own Tests part holds
  it.
- Carried over from the last review: conflicts and merges by hand are caught at landing; a fix round mixed with a
  conflict asks you; a commit merged with GitHub's button is tested on the landing flow's next pass. Recommended:
  keep all three.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
