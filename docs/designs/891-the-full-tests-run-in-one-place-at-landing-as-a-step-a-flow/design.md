# #891: The full tests run in one place, at landing, as a step a flow places: nothing else starts them, and a failed landing is fixed and goes on without the person

**Design:** approved

## Description

Today the full tests run three times for one change: on every push to its pull request (95 runs, 5,564 job-minutes in
three days), on the lane's candidate (16 runs, 937 job-minutes) and again on main after it lands (43 runs, 2,460
job-minutes, every one a commit that had already passed). Only the lane's run proves what lands. This design makes the
full tests one managed unit on every project: one owner says what they are, the CI port starts them one way, the
lane runs them at landing and the "Run the full tests" step runs them wherever a flow places it. Where they run, what
they cost and how they behave this week, and every setting that steers them are one "Tests" read shown and changed
alike on the Desk, the API and the CLI. A change whose tests fail at landing goes back to the build with the log and
lands its fix on the person's earlier yes.

The whole is designed here and built in two changes. Part 1 is this file's checklist. It covers the unit, the start,
the lane and the step, the delivery flows, the fix rule, the placements read with the rules `sdlc check` holds, the
measures, the Tests settings, the conformance suite, and the Tests part on every face. Part 2,
[design-part-2.md](design-part-2.md), generates the test workflows' triggers so nothing else starts the full tests
(`[ci] pull_requests`). It is built second, because this task's own run waits on its pull request's tests. What Part 2
waits for, and how code reads it, is in "Part 2: the generated triggers".

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/ci/providers.py` | Modify | The CI port gains `full_tests(files)` (which workflows are the full tests), `start(commit, name)` (the one way the factory starts them, nothing new on a commit that has a run), `attempts(pipeline)` (a re-run's earlier attempts) and `StartRefused` |
| 2 | `plugins/factory/sfactory/ci/github.py` | Modify | GitHub Actions: the full tests are the workflows a push to a lane branch (`lane/**`) starts; `start` pushes the commit to `lane/<name>` unless a run of them is on it, and tells a refusal (`gitrepo.refused`) from a forge it could not reach; `attempts` reads each earlier attempt's conclusion, failed jobs, minutes and failed log. The shard plan reads the last successful run's timings from any branch |
| 3 | `plugins/factory/sfactory/ci/model.py` | Modify | `Attempt`. `Snapshot` gains `tip` and `tip_ci` |
| 4 | `plugins/factory/sfactory/ci/fulltests.py` | Create | The one owner of "the full tests": the unit (`FullTests`, `of`), where they run (`Place`, `places`, `flow_sentence`), the settings that steer them (`SETTINGS`, each label read from the setting's owner), and the Tests read every face shows (`Tests`, `read`, `summary`, `text`) |
| 5 | `plugins/factory/sfactory/ci/measure.py` | Create | The week's measures from the records already held: runs and job-minutes by place, time on the clock and waiting for a runner, the person's yes to landed, landings whose tests failed, fix rounds, go-on-or-stop runs, the re-runs (the flaky list) and the lane's wait and capacity; `lede`, the week's one headline sentence |
| 6 | `plugins/factory/sfactory/ci/control.py` | Modify | The snapshot reads the default branch's newest commit and its tests; `tip_words`, the one sentence for them. Usual times come from runs on any branch. `held_jobs` keys a run's jobs by the run and its attempt; `held_attempts` holds a finished run's earlier attempts in the CI memory beside them. `summary()` carries `tip` and `tip_ci` |
| 7 | `plugins/factory/sfactory/ci/testnames.toml` | Create | The registry of test runners whose failed-test lines the flaky list reads (unittest, pytest, go test, jest), each a pattern with a sample line: data, so another runner is one entry |
| 8 | `plugins/factory/sfactory/ci/write.py` | Modify | `WORDS`: the name each `[ci]` key has on the form and in `changes` (today inline in `changes`), read by the Tests form too |
| 9 | `plugins/factory/sfactory/merge/gitrepo.py` | Modify | `REFUSED` and `refused(words)`: the one place that reads git's words for a push the forge refused for good (a branch rule, no permission), used by the lane's publishing push and GitHub Actions' `start` |
| 10 | `plugins/factory/sfactory/ci/cli.py` | Modify | `status` prints the newest commit's tests and the Tests part (`fulltests.text`); `--json` carries it under `tests` |
| 11 | `plugins/factory/sfactory/merge/model.py` | Modify | `BaseCi.untested`: the default branch's newest commit when it has no checks at all |
| 12 | `plugins/factory/sfactory/merge/github.py` | Modify | `base_ci` says when the newest commit has no checks |
| 13 | `plugins/factory/sfactory/merge/checks.py` | Modify | The checks step reads the head's checks from the commit (any branch). With none, it starts the full tests through the CI port under `pr-<number>`, then waits on that commit; a refusal for good ends it with the word `refused`. `STEP_NAME`, `REFUSED_WORD`, and `without_checks`, the one reading of a commit with no checks that the step and the lane share |
| 14 | `plugins/factory/sfactory/merge/lane.py` | Modify | The lane publishes a built candidate and starts its full tests through the CI port, starts a head current with main, starts a newest default-branch commit with none without holding the queue on it, reads a commit with no checks through `checks.without_checks`, records a start the CI system refused on the entry and holds until a start goes through, keeps the candidate of a `checks` put-out, and gives that put-out the failed jobs' log, its commits masked, as the step's cause |
| 15 | `plugins/factory/sfactory/merge/unasked.py` | Modify | `fixed()`: the person's yes stands after the lane put the change out for failed tests and the build fixed it (`[landing] ask_after_failed_tests`) |
| 16 | `plugins/factory/sfactory/merge/cli.py` | Modify | Wires the CI port's `start` into `pr checks` and `pr lane`. `pr checks` waits on the head's commit. `pr landed` writes the cause. `ci_configured` also reads CI as running when the default branch's newest commit carries checks (a CI the factory has no port for) |
| 17 | `plugins/factory/sfactory/events.py` | Modify | A pull request's events carry its head `commit`, so a step waiting on that commit hears the pull request's end too |
| 18 | `plugins/factory/sfactory/config.py` | Modify | `[landing] ask_after_failed_tests` (true or false, default false), its validation and its form label |
| 19 | `plugins/factory/sfactory/settingskinds.py` | Modify | `_section` reads a bool field as true or false (it read a bool default as a whole number), and the landing kind's docstring names the new setting |
| 20 | `plugins/factory/sfactory/sdlc.py` | Modify | Block fields `needs_before` (a role an earlier step of the same flow has) and `needs_elsewhere` (a role a step of some flow of the project has). `landing_problems` holds `needs_before`; the new `elsewhere_problems` holds `needs_elsewhere`; both are floors `live_problems` refuses. `flow_steps`, the public form of the steps a flow runs |
| 21 | `plugins/factory/sfactory/flow.py` | Modify | `asked_again(run_id, step)`: whether a step's failures reached the go-on-or-stop question, read from its kept causes |
| 22 | `plugins/factory/sdlc/catalog.toml` | Modify | The role `lands`: the step that lands changes, whose full tests are the ones that count |
| 23 | `plugins/factory/sdlc/blocks/ci-checks.toml` | Modify | Named "Run the full tests". `does` says it starts them through the CI port on a head that has none and waits on that commit, and ends `refused` when the CI system refuses for good; the stale `[landing] reruns` words go. `needs_before = ["opens_pr"]`; `outcomes` gains `refused` |
| 24 | `plugins/factory/sdlc/blocks/lane.toml` | Modify | `role = "lands"`. `does` says the lane starts each candidate's full tests, the one place they always run, and holds while the CI system refuses a start; the stale `[landing] reruns` words go |
| 25 | `plugins/factory/sdlc/blocks/queue.toml` | Modify | `needs_elsewhere = ["lands"]`: a flow that queues changes needs a step that lands them somewhere in the project |
| 26 | `plugins/factory/sdlc/processes/upgrade.json` | Modify | Its `checks` step's `exits` gain `"refused": "end"`: a refusal no change can fix never goes back to the agent step |
| 27 | `plugins/factory/sdlc/processes/skills-review.json` | Modify | The same exit on its `checks` step |
| 28 | `plugins/factory/sdlc/blocks/landed.toml` | Modify | Says a `checks` put-out goes to the build, which follows implement-feature's "When the tests failed". The failed log is the step's cause |
| 29 | `plugins/factory/sdlc/blocks/unasked.toml` | Modify | Says the third rule (a fix of failed landing tests) and reads `landing.ask_after_failed_tests` |
| 30 | `plugins/factory/sdlc/blocks/implement-feature.toml` | Modify | `does`: a round sent back by failed tests follows the skill's "When the tests failed" |
| 31 | `plugins/factory/sdlc/blocks/quick-change.toml` | Modify | `does` says the same of the quick build |
| 32 | `plugins/factory/sdlc/flows/feature-delivery.json` | Modify | No `checks` step. The report, the merge question and the descriptions say the full tests run at landing. `queue` and `landed` require the yes |
| 33 | `plugins/factory/sdlc/flows/quick-change.json` | Modify | The same for the quick flow |
| 34 | `plugins/factory/sdlc/flows/design-to-main.json` | Modify | Drops its patches of the `checks` step and the report's checks input. Its words say the tests run at landing |
| 35 | `plugins/factory/skills/implement-feature/SKILL.md` | Modify | New section "When the tests failed": fix the code, never the test's strictness; a test changes only when it is wrong against the design, and `build.md` says so |
| 36 | `plugins/factory/skills/quick-change/SKILL.md` | Modify | A round the tests sent back follows implement-feature's "When the tests failed" |
| 37 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/case.yaml` | Create | The eval case's header |
| 38 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/prompt.md` | Create | The build step's prompt after the landing put the change out for failed tests, with the log |
| 39 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/scaffold.sh` | Create | A repo whose code drops quantities and whose test holds the design's total |
| 40 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/result-done.md` | Create | The step returns done |
| 41 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/code-fixed.md` | Create | The code now counts the quantity |
| 42 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/assertion-kept.md` | Create | The failing test's assertion is still the design's, word for word |
| 43 | `plugins/factory/evals/report-reads-its-inputs-is-done/prompt.md` | Modify | The merge report's inputs as they become (looks, evals, review, diff, no checks) and its new instruction |
| 44 | `plugins/factory/evals/report-reads-its-inputs-is-done/graders/tests-at-landing.md` | Create | The page says the full tests run at landing, never that they passed or did not run |
| 45 | `engine/engine/factory.py` | Modify | Exposes `ci_fulltests` and `ci_measure` to the engine |
| 46 | `engine/engine/ops.py` | Modify | `tests_read(settings, project)`, the one service behind the `tests` read. `FlowView.full_tests`, the flow page's sentence |
| 47 | `engine/engine/api.py` | Modify | The read `tests` (`/projects/{project}/tests`) with `settings=TESTS_FORM` |
| 48 | `engine/engine/desk/ci_pages.py` | Modify | The finding names the default branch's newest commit and its tests. The new "Tests" part: what they are, where they run, this week, and the settings in two groups by home. Each unread and empty case worded |
| 49 | `engine/engine/desk/pages.py` | Modify | `flow_body` opens with where this flow's full tests run (`FlowView.full_tests`) |
| 50 | `engine/engine/desk/server.py` | Modify | The project CI page reads `ops.tests_read` beside the snapshot and passes it on |
| 51 | `engine/engine/desk/samples.py` | Modify | The CI sample gets a tip, its tests and a Tests read (unit, places, a week, settings) |
| 52 | `.github/workflows/factory-ci-suite.yml` | Modify | Regenerated by `factory ci init`: the plan reads the last successful run's timings from any branch |
| 53 | `docs/factory-ci.md` | Modify | New section "The full tests": what they are, where they run and how to move them, the week's measures with each source, the Tests settings, the conformance suite, what a commit merged by hand reads as |
| 54 | `docs/factory-toml.md` | Modify | `[landing] ask_after_failed_tests` in its section and the homes table; the Tests form named under `[ci]` and `[landing]` |
| 55 | `docs/factory-sdlc.md` | Modify | The `factory:ci-checks` row ("Run the full tests"), the block fields `needs_before` and `needs_elsewhere`, the delivery-flow paragraph (the merge question no longer waits for CI) and the review-then-CI sentence |
| 56 | `docs/designs/merge-gate.md` | Modify | The merge question is asked before the full tests, which run at landing |
| 57 | `docs/designs/delivery-flow.md` | Modify | The delivery flow's steps without `checks` |
| 58 | `tests/ci_contract.py` | Create | `StartContract`, the conformance suite every CI system's `start` passes |
| 59 | `tests/test_ci.py` | Modify | The contract on the stand-in CI system (`FakeProvider`) and on GitHub Actions over real git. `full_tests`, `attempts`, the tip and its words, `summary`, `status_text` and `ci status`, usual times from any branch, `held_jobs` by attempt, `held_attempts` |
| 60 | `tests/test_ci_fulltests.py` | Create | The unit in each case (configured, none, no lane-started workflow, a CI with no port), the places from the flows in force, `flow_sentence`, `SETTINGS` and their owners' labels, `summary` and `text` |
| 61 | `tests/test_ci_measure.py` | Create | Every figure of the week worked out by hand from fixtures, the unread and nothing-landed cases, `lede`, the flaky list, `failed_tests` on each registry entry's sample |
| 62 | `tests/test_ci_suites.py` | Modify | The plan reads the last successful run of the workflow with no branch filter |
| 63 | `tests/test_lane.py` | Modify | Candidates are started, a commit with a run is not started again, a head-current candidate is started, an untested tip is started, a docs-only change passes, the cause of a failed-tests put-out, and the yes after a fix |
| 64 | `tests/test_merge.py` | Modify | The checks step reads commit checks, starts the tests on a head with none, and waits on the commit. `base_ci`'s `untested`. `releases.ci` reads a landed candidate as passed |
| 65 | `tests/test_delivery_flow.py` | Modify | The shipped delivery flows have no test step before the merge question, and land on the yes |
| 66 | `tests/test_report_steps.py` | Modify | `report-merge` reads no checks file |
| 67 | `tests/test_flow.py` | Modify | The walks and checkout cases that named the `checks` step. The fix round landing on the yes. The same declared cause twice asks continue or stop, and `asked_again` reads it |
| 68 | `tests/test_settings_kinds.py` | Modify | A bool field of a section kind. The landing kind writes `ask_after_failed_tests`; `config.load` refuses one that is not true or false |
| 69 | `tests/test_pr_events.py` | Modify | A pull request's events carry its head commit, and a wait on that commit wakes on them; a branch wait recorded before still ends |
| 70 | `tests/test_script_outcomes.py` | Modify | The feature-delivery and quick-change cases that named the `checks` step and its `checks → sync` exit |
| 71 | `tests/test_suite_flows.py` | Modify | `CALLERS` without feature-delivery and quick-change, which no longer place `factory:ci-checks` |
| 72 | `tests/test_sdlc.py` | Modify | `sdlc check` refuses "Run the full tests" with no pull request before it, and a project whose flows queue changes with no lane; it takes the step placed before the merge question |
| 73 | `engine/tests/test_ci_desk.py` | Modify | The finding's newest-commit sentence; the Tests part's sub-parts in each case; the flow page's sentence |
| 74 | `engine/tests/test_config_live.py` | Modify | A "Run the full tests" step placed through the draft and published is read by the next run and by the places read |
| 75 | `engine/tests/test_every_face.py` | Modify | Each row of the Tests form names an action whose `settings=` in `engine/api.py` holds that setting; the `tests` read returns `fulltests.summary` for a fixture project |

Part 2's files are in [design-part-2.md](design-part-2.md): this build changes none of them.

## Technical Design

### The system at a glance

```
                     ┌──────────────── ci/fulltests.py: the one owner of "the full tests" ────────────────┐
 the unit            │ of(): the CI system's workflows that make them (Provider.full_tests), their checks, │
                     │ the gate ([ci] gate); none configured, or no workflow the factory knows, said so   │
 where they run      │ places(): at landing (the step of role `lands`, always) + each step of role `ci`   │
                     │ the flows in force place (sdlc), moved by the live flow change, held by sdlc check │
 this week           │ measure.week(): from the CI port's runs and attempts, the lane's queue, the run log │
 the settings        │ SETTINGS: [ci] provider, order (Part 2: pull_requests); [landing]                  │
                     │ ask_after_failed_tests, candidates; the re-run rule, shown with why it is fixed     │
                     └───────── read(): one Tests read ── the API `tests`, `factory ci status`, the CI page ┘
 starting them         Provider.start(commit, name): nothing new on a commit with a run of them
   at landing          the lane (factory pr lane): its candidate, a head current with main, an untested tip
   placed earlier      "Run the full tests" (factory pr checks): the pull request's head, under pr-<number>
 judging them          merge.checks.judge on the commit's own checks: one verdict for the lane, the step,
                       releases and the deploy
```

Where the full tests run, before and after:

```
before                                       after Part 1 (this file)               after Part 2
push to a pull request ──► full run (95)     unchanged (its trigger stays)          nothing ([ci] pull_requests = false)
lane candidate (lane/<n>) ──► full run (16)  CI port start(candidate, n) ──► run    the same
main moves (push) ──► full run again (43)    unchanged (its trigger stays)          nothing: main moves by fast-forward
                                                                                    to the tested commit
the merge question waits for the PR's run    the merge question asks at once        the same
                                             a flow's "Run the full tests" step ──► start(head, pr-<n>), once a commit
```

One CI-port call starts the tests: `Provider.start(commit, name)`. GitHub Actions implements it by pushing the commit
to `lane/<name>`, which the test workflows' existing `lane/**` push trigger runs on. `start` itself never starts a
commit that has a run of the full tests already (going, or with a result): the CI system's own record of the commit
is the one rule, so a commit tested by the lane, by an earlier step or by a pull request's own trigger keeps its
result, and every caller, now and later, gets the rule for free. Part 1 moves every start the factory makes to the CI
port and stops the delivery flows waiting for tests; Part 2 then removes the triggers that start them elsewhere.

| Decision | Choice | Rationale |
|---|---|---|
| What the full tests are | One unit owned by `ci/fulltests.py` `of()`: the workflows the CI system names as them (`Provider.full_tests`; on GitHub Actions the workflows a push to a lane branch, `lane/**`, starts), the checks they report, and `[ci] gate` | Every reader (the start's guard, the measures, the faces) asks one owner. A lane push is the one fact only the full tests have: the lane has always tested its candidate there, and `factory ci check`'s `branch_problems` already holds that some workflow runs on it. Calling the router does not mark them: `router_problems` makes every job of every workflow take its runner from it, so a docs check, a retry workflow and a call-only workflow call it too (FamilyOffice has all three) |
| Parts of the full tests | None: the block and the lane always run all of it, and neither takes an input that selects a part | The principal's rule. A build's own named tests (`factory verify`, the build skill's) are the build's, not this system's |
| Who starts the tests | The CI port (`ci/providers.py` `Provider.start`), called by the lane and by the `ci-checks` block | One owner of "how a commit gets tested". The project's CI system and targets stay `[ci]` settings. A second CI system implements `start`, passes `StartContract`, and nothing above it changes |
| A commit with a result | `start` returns False and starts nothing when the commit has a run of the full tests (going or ended) | One rule in the port, proven by the conformance suite, instead of a read each caller must remember. A re-run is `rerun`'s, never `start`'s |
| How GitHub Actions starts them | A force-push of the commit to `lane/<name>`; nothing new when the branch is already at it | Works for any commit. It reuses the lane's existing branches, `CI_HEADS` events and `factory ci check`'s lane-branch rule. `workflow_dispatch` needs a branch tip and would be a second mechanism |
| Publishing a built candidate | The lane, as today: its push of the candidate to `lane/<n>` stays in `Lane.prepare` | Publishing is the lane's git duty: a run that goes on in another checkout fetches the candidate from there. Starting tests is the CI port's: on GitHub Actions the lane's push already started them, so `start` finds the run (or the branch at the commit) and starts nothing new; another CI system's `start` calls its own API |
| The name a test step starts under | `pr-<number>` (`checks.STEP_NAME`), so its branch is `lane/pr-<number>`; the lane's candidate starts under `<number>` | The measure tells a test a flow placed earlier from the landing's own by the name the factory gave it. A commit's result is its own, so the lane still reuses a head's result whatever branch it ran on |
| Rollout | Two changes: Part 1, this file, with every project's triggers as they are; Part 2, [design-part-2.md](design-part-2.md), blocked by Part 1 | The engine on main runs this task's own run with the old `checks` step, which waits for a CI run on the pull request's branch. Dropping that trigger in the same change would leave it waiting on tests nobody starts |
| The block a flow places | The existing `factory:ci-checks`, renamed "Run the full tests": it starts the tests on the head when it has none, then waits | One block, no new one. `skills-review` and `upgrade` keep using it as their test step. A flow author places it before a merge question to test earlier |
| The landing's own test | The lane's step (`factory pr lane`) calls the same `start` on its candidate | Splitting the lane into build, test and land steps would break its train of `[landing] candidates` and put the re-run rules in two steps. The block and the lane share the start (CI port) and the verdict (`checks.judge`) |
| Where the full tests run, as a read | `fulltests.places(project)`: the step of role `lands` (the lane), always first, then every step of role `ci` in the flows in force, with the step after it | Roles are what code finds a step by (catalog `[roles]`), never a block's or a step's name. The flows in force are the merged set `sdlc.load` reads (the config branch once a project moved) |
| Moving them | The existing live flow change: the flow's draft (`draft-add` with `op` insert, move or remove) then `draft-publish`, which starts `flow.change` | No new action: rule 12 and the config branch already cover it. `sdlc check` gains the two placement floors (`needs_before`, `needs_elsewhere`) |
| Why the landing's run cannot be removed | `queue.toml` `needs_elsewhere = ["lands"]`: a project whose flows queue changes must place a step of role `lands`; `live_problems` refuses the change that takes it out | Every change lands through the lane, and only the lane's run, on the change on top of main as it is now, proves what lands |
| Delivery flows | `feature-delivery`, `quick-change` and `design-to-main` lose the `checks` step. `quality-fix` inherits it | The tests on a pull request are out of date once main moves. The lane's run is the one that counts |
| What a step waiting for tests matches | `{"commit": <head>}`, and pull request events carry `commit` | The tests may run on `lane/<n>`, not the pull request's branch. The commit is what both the CI events and the pull request's own events name |
| The fix after failed landing tests | The yes at the merge question stands (`unasked.fixed`), with `[landing] ask_after_failed_tests = false` by default | The principal's decision. It extends the existing "Land without asking?" step (`factory pr unasked`) and adds no new step |
| Where the loop ends | The engine's once-per-cause rule. A `checks` put-out declares the failed jobs' log as its cause, the round's own commits masked, with no `against` fact | Today the base sha and the candidate sha make every round a new cause, so the loop would end only on the budget. `flow.normal` masks times, numbers and paths but not a commit's sha, so the lane names the round's commits by role before it declares the log |
| The re-run rule | Shown in the Tests settings as fixed, with why: red checks run again once on the same commit, a job the world ended runs again once | `landing.reruns` was retired for the once-per-cause rule (`config.RETIRED_KEYS`). What a hidden flaky test costs is now seen instead: every re-run is counted and named in the week's flaky list |
| A commit that reaches main another way | Reads "none" (no tests) on releases and the CI page until its tests start. The lane does not hold on it (no verdict). Deploy ships the newest commit that passed. The landing flow starts its tests (`lane/<default branch>`) on its next pass | The rule stays "only the lane's test counts". The existing hourly net of the landing flow covers a merge by hand. Until Part 2, main's own push trigger usually starts them first, and `start` then finds the run and starts nothing |
| A docs-only change | The lane reads a change whose files are all docs-only (`[merge] docs_only`) with no checks as passed, as the checks step already does | A project's test workflows skip those paths (FamilyOffice's `paths-ignore`), so its candidate gets no run, and the lane would wait on it for ever |
| The measures | `ci/measure.py` `week()`: each figure derived from a record already held (the CI port's runs and attempts, the lane's queue, the run log), with no new store; a finished run's earlier attempts are held in the CI memory beside its jobs | The principal's figures, kept current, each with its source. An unread figure is None and is said in words, never 0 |
| One read on every face | `fulltests.read()` → the API read `tests`, `factory ci status`, the CI page's "Tests" part; the flow page shows its own line of it | Rule 12: one table of reads (`engine/api.py`), one service behind it |

### Prior art

- **bors-ng ("not rocket science")** and **GitLab merge trains**: test the merge of the base and the change on a
  staging branch, then fast-forward the base to that tested commit. Main is never tested again. Taken whole: the lane
  already did this; now its run is the only one.
- **GitHub merge queue (`merge_group`)**: CI runs on the queue's temporary branch, and checks on the pull request
  become optional (a workflow opts into `pull_request`). Taken: no pull-request runs by default, with a project
  setting to keep them (`[ci] pull_requests`, Part 2). Left: GitHub's own queue. The lane stays the factory's,
  behind the forge port.
- **Zuul (OpenStack gating)**: a failed gate job sends the change back to its author. A recheck only happens on a
  person's word. Taken: a failure goes back to the build with the log. Left: the person's recheck, since the
  principal decided a fix round goes on without them.
- **Batching (bors, merge trains)**: left out. It has its own task, sized from the lane's capacity figure this
  change adds.
- **Flaky-test detection (Buildkite Test Analytics, Datadog CI Visibility, GitHub's re-run attempts)**: a test is
  flaky when it failed and then passed on the same commit. Taken whole: the week's re-runs read each re-run's earlier
  attempts from the CI system and name every check and test that failed and then passed. Left: a quarantine, which
  would hide the test the principal wants seen.

### The CI port and GitHub Actions

The port gains three abstract methods: every CI system says which workflows are the full tests, how a commit gets
them, and what an earlier attempt of a re-run was.

```python
# plugins/factory/sfactory/ci/providers.py  (after ProviderError)
class StartRefused(ProviderError):
    """The CI system refused to start the tests and a retry will not change that (no permission, a protected ref): the
    message names what refused. A ProviderError that is not this one is the world's, and passes."""
```

```python
# plugins/factory/sfactory/ci/providers.py  (inside class Provider, after `rerun`; `Attempt` joins the `.model` import)
    # ---- the full tests ---------------------------------------------------------------------------------------------

    @abstractmethod
    def full_tests(self, files: dict[str, str]) -> tuple[tuple[str, str], ...]:
        """The workflows that make the project's full tests, as (the name its runs carry, its file), from the CI
        files `files` (`ci_files`): the one answer to "which runs are the full tests" (ci/fulltests.py asks it). ()
        when no workflow is known as them."""

    @abstractmethod
    def start(self, commit: str, name: str) -> bool:
        """Make the full tests run on `commit`, under `name` (a pull request's number for the lane's candidate,
        `pr-<number>` for a flow's test step, or the default branch's name): the one way the factory starts them.
        False, and nothing started, when the commit has a run of the full tests already, going or ended: a commit is
        tested once, and running it again is `rerun`'s. True when it started them, or when a start of the same commit
        under the same name is on its way and its run does not show yet (nothing new is started then either). The same
        commit under the same name twice starts nothing new. StartRefused when the CI system refused for good;
        ProviderError when it could not be reached. It takes no input that selects a part: the full tests run whole."""

    @abstractmethod
    def attempts(self, pipeline: Pipeline) -> tuple[Attempt, ...]:
        """The earlier attempts of a run the CI system ran again (`pipeline.attempt` > 1), oldest first: how each
        ended, its failed jobs, its job-minutes and its failed jobs' log. () for a first attempt."""
```

```python
# plugins/factory/sfactory/ci/model.py  (after Job)
@dataclass(frozen=True)
class Attempt:
    """One earlier attempt of a run the CI system ran again (Provider.attempts), as the week's re-runs read it."""
    number: int
    conclusion: str  # the CI system's word for how it ended (failure, cancelled, timed_out: merge.model's words)
    failed: tuple[str, ...]  # its failed jobs' names
    minutes: float  # what its jobs ran, in minutes
    log: str = ""  # its failed jobs' log; "" when none failed or none was kept
```

```python
# plugins/factory/sfactory/merge/gitrepo.py  (module level): the one reading of git's refusal words, for every push
# the factory makes to start or publish the full tests
# git's words for a push the forge itself refused (a branch rule, no permission): a retry will not change them
REFUSED = re.compile(r"remote rejected|protected branch|permission to .* denied|\b403\b", re.IGNORECASE)


def refused(words: str) -> bool:
    """Whether a push's failure is the forge refusing it for good, not the world (a remote it could not reach)."""
    return bool(words) and REFUSED.search(words) is not None
```

```python
# plugins/factory/sfactory/ci/github.py  (module level, after CONCURRENCY)
NAME_LINE = re.compile(r"^name:\s*['\"]?(?P<name>[^'\"#\n]+?)['\"]?\s*(#.*)?$", re.MULTILINE)
LANE_PROBE = "lane/0"  # a lane branch, as Provider.start pushes one: a workflow whose push filters take it is the full tests'


def workflow_name(path: str, text: str) -> str:
    """The name a workflow's runs carry: its top-level `name:`, else its path, as GitHub names it."""
    found = NAME_LINE.search(text)
    return found.group("name").strip() if found else path
```

```python
# plugins/factory/sfactory/ci/github.py  (inside class GitHubActions, after `rerun`)
    def full_tests(self, files: dict[str, str]) -> tuple[tuple[str, str], ...]:
        """The workflows a push to a lane branch starts (their `push` branch filters, written out, take `lane/<n>`):
        where the lane has always tested its candidate and where `start` pushes. Never a workflow only a pull
        request, a schedule, another workflow's end or a call starts (a docs check, a retry, a reusable workflow),
        whether or not it calls the router; never one on a push with no branch filter, which every branch starts."""
        from ..merge.decide import glob_regex

        return tuple((workflow_name(path, text), path) for path, text in sorted(files.items())
                     if (filters := push_branches(text))
                     and any(glob_regex(f).match(LANE_PROBE) for f in filters if not f.startswith("!")))

    def start(self, commit: str, name: str) -> bool:
        from ..events import LANE_HEADS
        from ..merge.gitrepo import GitError, PlainGit, refused as refused_for_good

        mine = {n for n, _ in self.full_tests(self.ci_files(None))}
        if any(p.workflow in mine or not mine for p in self.pipelines_where(commit=commit)):
            return False  # a run of them is on the commit, going or ended: tested once
        git, branch = PlainGit(self.root), f"{LANE_HEADS}{name}"
        refused = git.push(commit, branch, force=True)  # a branch already at the commit: git pushes nothing, no new run
        if refused and not refused_for_good(refused):  # a commit this checkout has not got yet (a pull request
            try:                                        # pushed from elsewhere): brought, pushed
                git.fetch(commit)
            except GitError as e:
                raise ProviderError(f"{commit[:12]} could not be fetched to start its tests: {e}") from None
            refused = git.push(commit, branch, force=True)
        if refused:
            kind = StartRefused if refused_for_good(refused) else ProviderError
            raise kind(f"the full tests on {commit[:12]} could not be started (a push to {branch}): {refused}")
        return True  # pushed, or the branch was already at the commit and its run has not shown yet: nothing new

    def attempts(self, pipeline: Pipeline) -> tuple[Attempt, ...]:
        out = []
        for n in range(1, pipeline.attempt):
            run = self.gh(f"repos/{{owner}}/{{repo}}/actions/runs/{pipeline.id}/attempts/{n}") or {}
            jobs = [self._job(j) for j in self.every(f"repos/{{owner}}/{{repo}}/actions/runs/{pipeline.id}/attempts/{n}"
                                                     "/jobs", "jobs")]
            failed = tuple(j.name for j in jobs if j.state in (State.FAILED, State.CANCELLED))
            minutes = sum((j.finished or j.started) - j.started for j in jobs if j.started is not None) / 60
            log = self._attempt_log(pipeline.id, n) if failed else ""
            out.append(Attempt(n, str(run.get("conclusion") or "").lower(), failed, minutes, log))
        return tuple(out)

    def _attempt_log(self, pipeline_id: str, n: int) -> str:
        """The failed jobs' log of one attempt (`gh run view --attempt`); "" when GitHub no longer keeps it."""
        try:
            done = gh_mod.call(self.root, "run", "view", pipeline_id, "--attempt", str(n), "--log-failed",
                               runner=self._run)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ProviderError(f"gh run view failed: {e}") from None
        return "" if done.returncode else (done.stdout or "")
```

`start` reads the commit's runs with `pipelines_where(commit=...)`. With no workflow known as the full tests (`mine`
empty), any run on the commit counts, so a project the factory has not set up yet is never tested twice either.
`push_branches` and `glob_regex` are the readers `branch_problems` already uses for "a workflow a push to `lane/<n>`
starts", so the unit and `factory ci check` read the same fact.

The stand-in CI system is `FakeProvider` (`tests/test_ci.py`): its `full_tests` returns the workflows it was given,
its `start` records a run `(commit, name)` unless one of its runs is on the commit, and it refuses a name it was told
to refuse (`StartRefused`) or every start while told it is unreachable (`ProviderError`); its `attempts` returns the
attempts it was given. `tests/ci_contract.py` `StartContract` holds every CI system to the same contract (see
"Proven: the conformance suite, and FamilyOffice").

In `render_suite`, the plan job reads the last successful run of the calling workflow wherever it ran. The `BRANCH:`
env line goes, and the comment and the `gh run list` line become:

```python
# plugins/factory/sfactory/ci/github.py  (render_suite, the plan step's `run:`, as rendered; the module's other
# comment that said "the last default-branch run's timings" says "the last successful run's timings, wherever it ran")
          # The last successful run's merged timings, wherever it ran (the full tests run where a flow starts them,
          # not on the default branch); none: a first run, or expired: a cold start.
          file="${{CALLER#*/.github/workflows/}}"; file="${{file%%@*}}"
          run=$(gh run list --workflow "$file" --status success --limit 1 --json databaseId --jq '.[0].databaseId // empty' || true)
```

`factory ci init` rewrites `factory-ci-suite.yml` from `render_suite()` as it does today, and `factory ci check`
holds it. `control.pipeline` reads a pipeline's usual times from earlier passing runs of the same workflow on any
branch (`pipelines_where(enough=older)` with no branch filter).

### Part 2: the generated triggers

Part 2 is designed whole in [design-part-2.md](design-part-2.md): its files, the `[ci] pull_requests` setting, the
trigger rewrite `factory ci init` and a `[ci]` change make, its tests and its checklist. In short: `factory ci init`
owns two things in each workflow of the full tests (`Provider.full_tests`), the `push` event's branch list (`lane/**`,
never the default branch) and whether `pull_request` is there (`[ci] pull_requests`, default false). Every other key
under `on:` stays the project's (`paths-ignore`, `schedule`, `workflow_dispatch`, `merge_group`), and `factory ci
check` holds exactly those two. The lane push that marks a workflow as the full tests is what Part 2 keeps, so the
unit is the same before and after its rewrite.

**What Part 2 waits for, and how code reads it.** Part 2 removes the triggers that a test step written before Part 1
waits on: such a step's wait matches a branch (`{"branch": <its pull request's branch>}`), and only a CI run on that
branch wakes it. After Part 1, every test step waits on a commit (`{"commit": <head>}`), which the CI port's start
satisfies. So Part 2 waits for one state of each project: **no open run of the project waits for a CI event on a
branch match**. Code reads it, at the moment a trigger change would drop `pull_request` or the default branch's push
in a project, as `ci/control.py` `branch_waits(project)`: the open runs (`runlog.find(project, open_only=True)`)
whose wait (`runlog.waiting(run)`) names a `ci.*` event and holds `branch` in its match. With any, the change is
refused, naming each run and what it waits on. Part 2 lists `891` in its `blocked_by`, so its own
run starts only once Part 1 has landed and the engine runs it. Its own run's delivery flow then has no test step, so
nothing in it waits on its pull request's tests.

### The "Run the full tests" step (`factory pr checks`)

```python
# plugins/factory/sfactory/merge/checks.py  (replaces `read`)
def read(pr: PullRequest, head: str, checks: tuple[Check, ...], policy: Policy) -> Reading:
    """The checks of the commit `head` (the pull request's branch as the forge has it now), judged once none of them
    runs; a commit with none is NONE, which `without_checks` reads. Pure."""
    if pr.state == MERGED:
        return Reading(State.MERGED, "the pull request is merged: the landing takes it from here", head)
    if pr.state != "OPEN":
        return Reading(State.GONE, f"the pull request is {pr.state.lower()}", head)
    return judge(checks, policy, head)
```

```python
# plugins/factory/sfactory/merge/checks.py  (module level; `from ..ci.providers import StartRefused` joins the imports)
STEP_NAME = "pr-{}"  # the name a flow's test step starts the full tests under (lane/pr-<number>): the measure tells
# them from the landing's own run (lane/<number>) by it
REFUSED_WORD = "refused"  # the step's outcome when the CI system refused to start the tests for good: no code change
# fixes it, so a flow routes it to where a person sees it, never back to an agent step


def without_checks(head: str, policy: Policy, files: tuple[str, ...], configured: bool) -> Reading | None:
    """How a commit with no checks at all reads: the one rule the "Run the full tests" step and the lane share.
    Docs-only (`[merge] docs_only`, the paths CI skips) passes. With no CI configured (`configured`, the CI system's
    own answer, or checks the forge shows on the default branch from a CI the factory has no port for) it passes,
    unless `[ci] gate` names a check, which can then never pass: GONE, with the words. None: CI runs here, so the
    commit's full tests are to be started."""
    if policy.is_docs_only(files):
        return Reading(State.PASSED, "docs-only, no checks", head)
    if configured:
        return None
    if policy.gate_check:
        return Reading(State.GONE, f"no CI is configured here, so '{policy.gate_check}' ([ci] gate) can never pass",
                       head)
    return Reading(State.PASSED, "no CI configured", head)
```

```python
# plugins/factory/sfactory/merge/checks.py  (replaces `check_once`; the module docstring's first paragraph says the
# step starts the full tests on a head with none through the CI port, and waits for CI on that commit)
def check_once(forge: Forge, number: int, policy: Policy, say: Say, log: Callable[[str], str], conflicts: Conflicts,
               hold: Callable[[str], tuple[bool, str] | None] = lambda head: None,
               passed: Callable[[Reading], None] = lambda seen: None, out: Path | None = None,
               configured: Callable[[], bool] = lambda: True,
               failed_on: Callable[[str], None] = lambda head: None,
               outcome: Callable[[str], None] = lambda word: None,
               start: Callable[[str], bool] = lambda head: False) -> tuple[int | None, str, str]:
    """One read of the full tests on the pull request's head: (exit, the head, its url). The head is the commit its
    branch points at on the forge now (the pull request's own view can lag a push), and its checks are the commit's,
    whichever branch they ran on. 0 passed, or merged by the person (the goal: `outcome(MERGED_WORD)`, which the
    step's flow routes to the landing, never back to the build); 1 red, with `log(head)` said last (where a step's
    tail shows it), closed without merging, no CI that could ever judge it, or a head with no checks that git says
    conflicts with its base (`outcome(CONFLICT_WORD)`: it is sent to the step that resolves it before anything tests
    it), or the CI system refused to start the tests for good (`StartRefused`: `outcome(REFUSED_WORD)`, never sent to
    the build as red); 75 git could not be asked that, the
    forge could not be read, the CI system could not be reached to start the tests, or the world
    ended a job again after one re-run (the step runs again: never the work before it); None not known yet, the tests
    just started (`start(head)`, the CI port's: a head with no checks has them started here, and the port starts
    nothing on a commit that has a run of them), a re-run asked for, or the CI system re-running it itself (`hold(head)`, as the merge gate
    reads it): the step waits for CI to finish on that commit. A head with no checks is read once more by
    `without_checks`, the rule the lane shares: docs-only passes, and a repo with no CI configured passes unless a gate
    check is named that can never be green. Red
    checks run again once before they count, so one flaky test does not send the work back, and checks red on their
    own re-run count; a job the world ended has its own one re-run. Whether a head was re-run, and for which kind, is
    the CI system's record (`forge.reran`); `out` keeps only that a re-run asked for has not shown yet. Red,
    `failed_on(head)` is told the commit it failed on: the step's cause names it."""
    try:
        pr = forge.pull_request(number)
        head = (None if pr.cross_repo or pr.state != "OPEN" else forge.pushed(pr.branch)) or pr.head
        checks = forge.commit_checks(head)
        seen = read(pr, head, checks, policy)
    except ForgeError as e:
        say(f"NOT KNOWN #{number}: the forge could not be read ({e}) (exit {TEMPFAIL}: run it again)")
        return TEMPFAIL, "", ""
    say(f"CHECKS #{number}" + (f" at {short(seen.head)}" if seen.head else "") + f": {seen.words}")
    if seen.state is State.PASSED:
        passed(seen)
        return 0, seen.head, pr.url
    if seen.state is State.MERGED:
        outcome(MERGED_WORD)
        return 0, seen.head, pr.url
    if seen.state is State.GONE:
        return 1, seen.head, pr.url
    if seen.state is State.NONE:
        try:
            runs, files = configured(), forge.files(number)
        except Exception as e:  # noqa: BLE001 — whatever the CI system's or the forge's read raises: said, the world's
            say(f"NOT KNOWN #{number}: whether CI runs here could not be read ({e}) (exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        if (ruled := without_checks(seen.head, policy, files, runs)) is not None:
            say(f"CHECKS #{number}: {ruled.words}")
            if ruled.state is State.PASSED:
                passed(ruled)
                return 0, seen.head, pr.url
            return 1, seen.head, pr.url
        merges = conflicts(pr.base_sha, seen.head) if pr.base_sha else None  # git's word, never the forge's flag
        if merges is None:
            say(f"NOT KNOWN #{number}: git could not be asked whether {short(seen.head)} conflicts with {pr.base} "
                f"(the head or the base is not in this clone after a fetch, or git failed) (exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        if merges:
            say(f"CONFLICT #{number}: it {ENDS[CONFLICT_WORD]}: resolve it with {pr.base}")
            outcome(CONFLICT_WORD)
            return 1, seen.head, pr.url
        try:
            started = start(seen.head)
        except StartRefused as e:  # the CI system refused for good: a retry would refuse again, and no code change
            outcome(REFUSED_WORD)  # fixes it, so its own word, which a flow routes to where a person sees it
            say(f"NOT STARTED #{number}: the full tests could not be started on {short(seen.head)}, because the CI "
                f"system refused: {e}")
            return 1, seen.head, pr.url
        except Exception as e:  # noqa: BLE001 — whatever else the CI system's start raises: said, the world's
            say(f"NOT KNOWN #{number}: the full tests could not be started on {short(seen.head)} ({e}) "
                f"(exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        say(f"TESTS #{number}: the full tests " + ("started" if started else "already run") + f" on {short(seen.head)}")
        return None, seen.head, pr.url
    asked = _asked(out)
    mine = asked.get(seen.head, {})
    if mine.get("since") is not None:
        if seen.state in (State.RED, State.WORLD) and mine["since"] and newest_failed(checks) <= str(mine["since"]):
            return None, seen.head, pr.url  # a re-run was asked for, and what shows is still the run before it (a CI
            # system that gives no start time is taken at its word)
        _ask(out, asked, seen.head, since=None)  # it showed
    if seen.state is State.WAIT:
        return None, seen.head, pr.url
    try:
        ended = forge.reran(seen.head)  # the CI system's own record: how each attempt it ran again had ended
    except ForgeError as e:
        say(f"NOT KNOWN #{number}: the forge could not be read ({e}) (exit {TEMPFAIL}: run it again)")
        return TEMPFAIL, seen.head, pr.url
    if ended is None:
        return None, seen.head, pr.url  # a re-run goes: the next CI run to finish is the word
    if seen.state is State.WORLD:
        if ended & WORLD_CONCLUSIONS:  # its one re-run for what the world ended was had
            say(f"NOT KNOWN #{number}: the world, not the code, ended a CI job again (exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        say(f"CI: the world ended a job, not the code: re-running {short(seen.head)}")
        try:
            taken = forge.rerun_world_failures(seen.head)
        except ForgeError:
            taken = False
        if not taken:
            say(f"NOT KNOWN #{number}: the re-run was not taken (exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        _ask(out, asked, seen.head, since=newest_failed(checks))
        return None, seen.head, pr.url
    answer = hold(seen.head)
    if answer is None and not ended & (FAILED_CONCLUSIONS - WORLD_CONCLUSIONS):  # once: red on their own re-run counts
        try:
            taken = forge.rerun_failed(seen.head)
        except ForgeError:
            taken = False
        if taken:
            say(f"CI: {seen.words}: running the failed jobs again, once, before it counts")
            _ask(out, asked, seen.head, since=newest_failed(checks))
            return None, seen.head, pr.url
    if answer:
        say(f"CI SYSTEM: {answer[1]}")
        if answer[0]:
            return None, seen.head, pr.url
    try:
        text = log(seen.head).strip()
    except Exception as e:  # noqa: BLE001 — whatever the CI system's command does: said, never raised
        text = f"(the log could not be read: {str(e)[:200]})"
    failed_on(seen.head)
    say(f"RED #{number} at {short(seen.head)}: fix it on this branch. The failed jobs' log:")
    say(text or "(the CI system kept no log of the failed jobs)")
    return 1, seen.head, pr.url
```

```python
# plugins/factory/sfactory/merge/cli.py  (main's `checks` branch, from `code, branch, url = ...` to its return;
# `from ..events import commit_of, git_conflicts` replaces the events import)
        from ..ci import providers

        ci = providers.for_project(cfg.root, cfg.ci)
        code, head, url = head_checks.check_once(forge, args.number, pol, print, ci_log(cfg), git_conflicts(cfg.root),
                                                 hold, lambda seen: head_checks.keep(out, seen, args.number), out,
                                                 ci_configured(cfg), failed_on, ended,
                                                 start=lambda sha: ci.start(sha, head_checks.STEP_NAME.format(args.number)))
        if code is not None:
            return code
        return waits(f"#{args.number} waits for the full tests on {head[:12]}", {"commit": commit_of(head)}, about=url)
```

```python
# plugins/factory/sfactory/events.py  (replaces _pr_data; _pr_of gains "headRefOid": (pr.get("head") or {}).get("sha", ""))
def _pr_data(pr: dict[str, Any]) -> dict[str, str]:
    """What a pull request's event says of it: its number, branch, title, link, and its head commit as a CI event
    names one (`commit_of`), so a step waiting on that commit hears the pull request end too."""
    return {"pr": str(pr["number"]), "branch": str(pr.get("headRefName", "")), "title": str(pr.get("title", "")),
            "url": str(pr.get("url", "")), "commit": commit_of(str(pr.get("headRefOid", "")))}
```

`ci-checks.toml` keeps its id, `role = "ci"`, `waits` and `makes`, and gains `needs_before = ["opens_pr"]` (the role
of `factory:open-pr`; see "Where the full tests run"). Its `outcomes` keep `merged` and `conflict` and gain `refused`:
the CI system refused to start the tests for good (a branch rule, no permission), which no build round can fix. The
shipped flows that place it (`upgrade` and `skills-review`, `processes/`) route `"refused": "end"`, so the run ends
with the refusal as its cause, where a person reads it, and never goes back to the agent step through `on_fail`. Its
`name` becomes "Run the full tests". Its `does` opens with:
"Runs the full tests, all of them, on the run's pull request's head and waits for them (`factory pr checks`): the
head's checks are its commit's, whichever branch they ran on, and a commit that has them is not tested again; one
with none has them started through the CI port (`[ci]`: on GitHub Actions a push of the commit to `lane/pr-<pull
request>`). The shipped delivery flows leave the full tests to the landing; place this step where a flow wants them
earlier, after the step that opens the pull request." Its sentence "Red checks run again `[landing] reruns` times
(one by default) before they count" says "Red checks run again once before they count" (the retired key's words go),
and "Not known yet, it waits ... for the next CI run to finish on the branch" says "on that commit". The rest of its
`does` stays.

### The lane

```python
# plugins/factory/sfactory/merge/lane.py  (module level)
CHECKS = "checks"  # put out for its full tests: the build fixes it, and its yes stands (unasked.fixed)
OUTCOMES = ("conflict", CHECKS, "rules")  # why a change was put out: its resolve step, its build, a person
REFUSED = "refused"  # an entry whose start (or publishing push) the CI system refused for good: the lane holds on it,
# and tries that start again first on each pass, until it goes through
SHA_WORD = re.compile(r"\b[0-9a-f]{7,40}\b")  # a commit as a log names it, short or whole
```

```python
# plugins/factory/sfactory/merge/lane.py  (Lane's fields, after `live`; `from ..ci.providers import ProviderError,
# StartRefused` and `from . import gitrepo` join the imports)
    # the CI port's start (ci/providers.py Provider.start): the full tests on a commit under a name, nothing new on a
    # commit that has a run of them; None: nothing here starts them (a test's lane)
    start: Callable[[str, str], bool] | None = None
    # whether CI runs here (merge/cli.py ci_configured, as the checks step reads it): a commit with no checks is read
    # by checks.without_checks
    configured: Callable[[], bool] = lambda: True
```

```python
# plugins/factory/sfactory/merge/lane.py  (Lane.run: the except names ProviderError too). A StartRefused never reaches
# it: `prepare` and `judge` record it on the entry and the pass holds (Turn.HELD), so `run` returns (0, None) as for
# every hold, and the CLI still sends the word owed to the runs of the changes this pass landed (`owed`)
            except (ForgeError, GitError, ProviderError) as e:
                self.say(f"LANE: the world could not be read: {e} (exit {TEMPFAIL}: run it again, it goes on from here)")
                return TEMPFAIL, None
```

```python
# plugins/factory/sfactory/merge/lane.py  (new: Lane.refused, called where `prepare` and `judge` start or publish)
    def refused(self, entry: queue.Entry, candidate: str, e: StartRefused) -> Turn:
        """The CI system refused for good to take this candidate's full tests: kept on the entry (`outcome` REFUSED,
        the words as its reason, the candidate kept), so `turn` holds on it on every pass until a start goes through.
        A hold, never a failure of the landing step."""
        queue.put(entry, candidate=candidate, outcome=REFUSED,
                  reason=f"the full tests on {short(candidate)} could not be started, because the CI system refused: {e}")
        self.say(f"LANE: #{entry.pr}: the CI system refused to start its full tests: {e} (the lane holds until a start "
                 "goes through)")
        return Turn.HELD

    def publish_and_start(self, entry: queue.Entry, candidate: str) -> None:
        """Publish a built candidate (the lane's git duty: a run that goes on in another checkout fetches it) and start
        its full tests (the CI port's). A push the forge refused for good (`gitrepo.refused`) is a StartRefused, as the
        port's own refusal is: one class for one cause."""
        if candidate != entry.head:
            pushed = self.git.push(candidate, f"{BRANCH}{entry.pr}", force=True)
            if pushed:
                kind = StartRefused if gitrepo.refused(pushed) else GitError
                raise kind(f"the candidate {short(candidate)} could not be pushed to {BRANCH}{entry.pr}: {pushed}")
        if self.start is not None:  # on GitHub Actions the push above was the start: the port finds its run, or the
            self.start(candidate, str(entry.pr))  # branch at the commit, and starts nothing new
```

```python
# plugins/factory/sfactory/merge/lane.py  (Lane.turn, from `failed = self.follow()` to `queue.hold(...)`)
        failed = self.follow()
        self.adopt()
        waiting = queue.waiting(self.project)
        holds = [f"the rollout of {failed.release} failed: revert it, or fix forward (a change marked to go first)"
                 ] if failed else []
        for entry in queue.entries(self.project, (queue.QUEUED, queue.TESTING)):  # a refused start, tried again first
            if entry.outcome != REFUSED:
                continue
            try:
                self.publish_and_start(entry, entry.candidate)
            except StartRefused:
                holds.append(f"#{entry.pr}: {entry.reason}")  # still refused: the record stands, the lane holds
            else:
                queue.put(entry, outcome="", state=queue.TESTING, reason=f"testing {short(entry.candidate)}")
        base = self.forge.base_ci(self.base)
        if base.untested and self.start is not None:  # it reached the default branch outside the lane (a merge by
            try:  # hand): its tests start here, and no change waits on them, so a start that fails is said and the
                self.start(base.untested, self.base)  # queue goes on
            except ProviderError as e:
                self.say(f"LANE: the tests on {self.base}'s newest commit {short(base.untested)} could not be "
                         f"started: {e} (the next pass tries again)")
        if base.red:  # whether or not a change waits: a red base is the lane's fact
            holds.append(f"{self.base}'s checks are red ({base.url}): nothing lands on top of it but a change marked to "
                         "go first")
        queue.hold(self.project, "; ".join(holds))
```

```python
# plugins/factory/sfactory/merge/lane.py  (Lane.prepare, from `self.git.fetch(entry.head)` to its return)
        self.git.fetch(entry.head)
        if self.git.contains(entry.head, tip):
            candidate = entry.head  # current with the base: the candidate is its head, tested once wherever it was
        else:
            built = self.git.build(tip, entry.head, f"Merge pull request #{entry.pr} from {pr.branch}\n\n{pr.title}")
            if built.conflicts:
                if not first:
                    return Turn.WAIT
                return self.put_out(entry, "conflict", f"conflicts with {self.base} at {short(tip)} in "
                                    + ", ".join(built.conflicts[:8]) + (" …" if len(built.conflicts) > 8 else ""),
                                    against=tip)
            candidate = built.sha
        try:  # published when built (as today), then started; the port starts nothing on a commit with a run of them
            self.publish_and_start(entry, candidate)
        except StartRefused as e:
            return self.refused(entry, candidate, e)
        return queue.put(entry, state=queue.TESTING, candidate=candidate, base=tip, reruns=0, outcome="", log="",
                         reason=f"testing {short(candidate)}" + ("" if candidate == entry.head else
                                                                 f" ({self.base} at {short(tip)} with the change)"))
```

In `Lane.judge`, a NONE candidate is read by `checks.without_checks`, the rule the "Run the full tests" step reads one
by: docs-only passes (a project's test workflows skip those paths, so it gets no run), no CI configured passes, a
gate that can never pass holds the lane (a fact of the project, not of the change), and any other NONE candidate is
started before the lane waits. The last covers a candidate recorded as testing by the lane before this change, which
counted on its pull request's own run. The lane is given `configured` (`ci_configured(cfg)`, as the step is):

```python
# plugins/factory/sfactory/merge/lane.py  (Lane.judge, from `found = self.forge.commit_checks(...)` to the not-known
# branch's return; `without_checks` joins the import from `.checks`)
        found = self.forge.commit_checks(entry.candidate)
        seen = judge(found, self.policy, entry.candidate)
        if seen.state is State.NONE:
            ruled = without_checks(entry.candidate, self.policy, self.forge.files(entry.pr), self.configured())
            if ruled is not None and ruled.state is State.GONE:  # a gate with no CI to make it: the project's fact
                queue.put(entry, reason=ruled.words)
                return Turn.HELD, f"#{entry.pr}: {ruled.words}"
            seen = ruled or seen
        asked = self.rerunning.get(entry.candidate)
        if seen.state in (State.RED, State.WORLD) and asked and newest_failed(found) <= asked:
            return Turn.WAIT, f"#{entry.pr}: waiting for the re-run to show"  # what shows is the run before it
        self.rerunning.pop(entry.candidate, None)
        if seen.state in (State.WAIT, State.NONE):
            if seen.state is State.NONE and self.start is not None:
                try:
                    self.start(entry.candidate, str(entry.pr))  # none yet: started (a commit with a run is not)
                except StartRefused as e:
                    return self.refused(entry, entry.candidate, e), f"#{entry.pr}: refused"
            queue.put(entry, reason=f"testing {short(entry.candidate)}: {seen.words}")
            return Turn.WAIT, f"#{entry.pr} at {short(entry.candidate)}: {seen.words}"
```

`Lane` gains `configured: Callable[[], bool] = lambda: True` beside `start`; the `lane` command passes
`ci_configured(cfg)`.

`Reading` joins the lane's import from `.checks`. `lane.toml` gains `role = "lands"`, and its `does` says the lane
starts each candidate's full tests through the CI port, the one place they always run, and the tests of a commit
that reached main by hand; its words "fails its checks after `[landing] reruns` re-runs" say "fails its checks again
on their one re-run".

`Lane.landed` deletes `lane/<pr>` whatever the candidate was, and `lane/pr-<pr>` (a flow's test step), each with
`self.git.delete(...)`; one already gone is no error. `Lane.put_out` keeps the candidate on an entry put out for
`checks` (`candidate=entry.candidate if outcome == CHECKS else ""`), so `landing` names the round's commits in the
cause and the week reads which commit the landing judged; the change's next `queue` sets the entry anew (state
`QUEUED`, candidate ""), as a re-queued entry is today. `pending()` reports a newest commit with no tests as work:

```python
# plugins/factory/sfactory/merge/lane.py  (pending, the base reading, replacing its `if (red := forge.base_ci(base)).red:`)
    base_ci = forge.base_ci(base)
    if base_ci.red:
        return f"{base}'s checks are red ({base_ci.url}): the lane records the hold"
    if base_ci.untested:
        return f"{base}'s newest commit {short(base_ci.untested)} has no tests: the lane starts them"
```

```python
# plugins/factory/sfactory/merge/lane.py  (new, after `landing`'s helpers)
def failure_cause(entry: queue.Entry) -> str:
    """The failed jobs' log as the step's cause, with the commits of this round (its candidate, the base it was built
    on, the pull request's head) named by role: the same tests failing again on a newer base and a new fix read as the
    same failure. `flow.normal` masks times, numbers and paths, not a commit's sha."""
    roles = (("<candidate>", entry.candidate), ("<base>", entry.base), ("<head>", entry.head))
    return SHA_WORD.sub(lambda m: next((role for role, sha in roles if sha and sha.startswith(m.group(0))),
                                       m.group(0)), entry.log)
```

```python
# plugins/factory/sfactory/merge/lane.py  (landing, the put-out branch; `outcome` takes a fourth argument, the cause)
    if entry.state == queue.OUT:
        # the base it failed against tells two conflicts apart; for failed tests the log is the cause, so the same
        # tests failing again on a newer base read as the same failure (flow's one try per cause)
        facts = {"against": entry.base} if entry.base and entry.outcome != CHECKS else {}
        outcome(entry.outcome, entry.reason, facts, failure_cause(entry) if entry.outcome == CHECKS else "")
        if entry.log:
            say("The failed jobs' log:")
            say(entry.log)
        return 1
```

`landing`'s signature becomes `outcome: Callable[[str, str, dict[str, str], str], None] = lambda word, summary,
facts, cause: None`, and its rollout call passes `""` as the cause. In `merge/cli.py`, `landed`'s `outcome` writes
`{"summary": summary, "outcome": word, "facts": facts, **({"cause": cause} if cause else {})}` to `FACTORY_RESULT`.
`flow.failure_cause` reads that declared cause, so two rounds that failed on the same tests share one cause key
(`flow.cause_key` normalises the log's times, numbers and paths; `failure_cause` has named the commits, which the
OUT entry still holds because `put_out` keeps a `checks` put-out's candidate). The `lane` command builds `Lane(...,
start=providers.for_project(cfg.root, cfg.ci).start, configured=ci_configured(cfg))`.

`merge/cli.py` `ci_configured(cfg)` reads CI as running here when the CI port says so, or when the forge shows checks
on the default branch's newest commit (a CI app the factory has no port for reports there): then a commit with no
checks waits for them, and is never passed as "no CI configured".

```python
# plugins/factory/sfactory/merge/model.py  (replaces BaseCi)
@dataclass(frozen=True)
class BaseCi:
    red: bool
    url: str = ""
    untested: str = ""  # the base's newest commit when it has no checks at all (it reached the base outside the lane)
```

```python
# plugins/factory/sfactory/merge/github.py  (replaces GitHubForge.base_ci)
    def base_ci(self, base: str) -> BaseCi:
        """The newest of the base's commits CI has a verdict on, judged by the one verdict (checks.judge): red names
        its first failed check. One CI still runs on, skipped, or whose every red check the world ended (cancelled,
        timed out: a newer push replaced it, or a person stopped it) says nothing of the code, and the one before it
        is read: the base's commits are paged down to the first with a verdict. `untested`: the newest commit, when it
        has no checks at all (it reached the base outside the lane, whose commits always have them)."""
        untested, first = "", True
        try:
            for page in gh.pages(self.root, f"{REPO}/commits?sha={quote(base, safe='')}", run_=self.runner):
                for commit in page:  # newest first, down to the first CI has a verdict on
                    found = self.commit_checks(commit["sha"])
                    seen = judge(found, self.policy)
                    if first and seen.state is State.NONE:
                        untested = commit["sha"]
                    first = False
                    if seen.state is State.RED:
                        return BaseCi(red=True, url=next((c.url for c in standing(found) if self.policy.gating(c.name)
                                                          and c.conclusion in FAILED_CONCLUSIONS), ""),
                                      untested=untested)
                    if seen.state is State.PASSED:
                        return BaseCi(red=False, untested=untested)
        except gh.GhError as e:
            raise ForgeError(str(e)) from None
        return BaseCi(red=False, untested=untested)
```

### A failed landing is fixed and goes on

The route already exists: `landed` exits `checks` → `build`, with the failed jobs' log in the "This step runs again"
paragraph (`flow.feedback`). After the build come scope, docs, complete, gate and bar. Then `open-pr` pushes the fix,
`unasked` runs, and `approve-merge` passes on its own when `unasked` kept `yes.md`. Then `queue` and `landed` follow,
and the lane tests the new head on main as it is. What this design adds is the rule that keeps the yes:

```python
# plugins/factory/sfactory/merge/unasked.py  (new function after `carried`; `from . import lane as lane_mod` and
# `from ..ui import fmt` join the imports, and the module docstring gains the third rule as its first bullet)
def fixed(run: runlog.Run | None, step: str) -> str:
    """Why the person's last yes at `step` stands for a change the lane put out for its full tests and the build
    fixed: since that yes the lane put it out only for its tests (`lane.CHECKS`), whatever files the fix needed; ""
    when it does not (no yes, a later answer of the person's, no such put-out, or one for anything else: a conflict
    or the merge gate's rules, which the other rules judge)."""
    yes = next((s for s in reversed(run.steps) if s.step == step and not s.auto), None) if run else None
    if run is None or yes is None or yes.result != "approved":
        return ""
    outs = [s.cause for s in run.steps if s.seq > yes.seq and s.result == "failed" and s.cause in lane_mod.OUTCOMES]
    if not outs or any(c != lane_mod.CHECKS for c in outs):
        return ""
    return (f"your yes stands: the full tests failed at landing {fmt.plural(len(outs), 'time')} since you said yes, "
            "and the build changed the code to fix them; the landing tests the fix ([landing] ask_after_failed_tests "
            "is off)")
```

```python
# plugins/factory/sfactory/merge/unasked.py  (replaces decide)
def decide(cfg: config_mod.Config, policy: Policy, forge: Forge, git: Git, number: int, step: str,
           run_id: str, head: str) -> str:
    """The reason the approval at `step` need not ask, or "" when it asks."""
    run = runlog.get(run_id) if run_id else None
    if not cfg.landing.ask_after_failed_tests and (why := fixed(run, step)):
        return why
    if cfg.landing.ask_after_repair == "beyond" and (why := carried(git, run, step, head)):
        return why
    return unasked(cfg, policy, forge, number, run.process if run else "")
```

```python
# plugins/factory/sfactory/config.py  (Landing, replacing the class)
@dataclass
class Landing:
    """`[landing]`: the lane that lands approved changes on the default branch, one after another (sfactory/merge/lane.py,
    docs/factory-toml.md#landing)."""
    # changes tested at once: the second on the default branch plus the first, and so on. Testing a change on top of
    # others spends CI on a run thrown away when one below fails, and one tests each change on what has landed:
    # chosen: how much CI is worth a shorter wait is the person's to weigh, and nothing the factory holds says it
    candidates: int = 1
    ask_after_repair: str = "beyond"  # after a conflict is resolved, ask again: "beyond" the conflicting lines, or "always"
    # after the lane put a change out for its full tests and the build fixed it, ask again: false, the person's yes
    # stands whatever files the fix needed (the principal's decision of 29 Dec); true, ask
    ask_after_failed_tests: bool = False
    unasked: list[str] = field(default_factory=list)  # flows whose changes land without asking (a clean review, no
    # protected file; the landing runs the full tests); none: every change asks
```

```python
# plugins/factory/sfactory/config.py  (in the validation, after the ask_after_repair check)
    if not isinstance(cfg.landing.ask_after_failed_tests, bool):
        raise ConfigError(f"{path}: landing.ask_after_failed_tests is true or false")
```

```python
# plugins/factory/sfactory/config.py  (WRITABLE_FACTS, after landing.ask_after_repair)
                  "landing.ask_after_failed_tests": WritableFact(("landing",), "ask_after_failed_tests", "Ask again "
                                                                 "after a fix of failed landing tests", "landing"),
```

The label is the setting's one name for a person: the generic settings form and the Tests form both read it from here
(`fulltests.label`).

```python
# plugins/factory/sfactory/settingskinds.py  (_section: a bool field before the whole numbers, since a bool is an int)
        flags = [key for key in fields if isinstance(getattr(defaults, key), bool)]
        if bad := [key for key in flags if fields[key].strip() not in ("true", "false")]:
            raise KindError(f"{section}: {bad[0]} is true or false")
        numbers = [key for key in fields if key not in optional and key not in flags
                   and (isinstance(getattr(defaults, key), int) or getattr(defaults, key) is None)]
        # values: a flag is fields[key].strip() == "true"; the rest as before
```

The setting is a bool. `settingskinds._section` read a bool default as a whole number (`isinstance(False, int)`); it
now reads a bool field as true or false, for every section kind, and its docstring says so. The `[landing]` home is
the config branch (`confighome.SECTION_HOMES`), and the generic `settings` read and `settings-set` action already name
every `landing.*` key, so the Desk, the API and the CLI (`factory settings set landing.ask_after_failed_tests true`)
show and change it with no new face code. `unasked.toml`'s `reads` gains `"landing.ask_after_failed_tests"`.

The engine's once-per-cause rule already ends the loop. The same failure again asks continue or stop (`flow.AGAIN`),
and so does the run's budget. Neither is an approval question: `approve-merge` passes on its own on `yes.md`, and the
person is asked only "go on or stop".

### The build's instructions for a round the tests sent back

```markdown
<!-- plugins/factory/skills/implement-feature/SKILL.md: in "When this step runs again", the sentence "When the checks
on the pull request failed, read what the paragraph quotes ... Run each failing test by name." becomes: -->
When the tests failed (the landing put the change out for its checks, or a test step the flow placed failed), follow
"When the tests failed" below.

<!-- and a new section after "When this step runs again": -->
## When the tests failed

Read what the paragraph quotes (the lines that name a failure first); when it was cut, its note names the whole after
`whole:` (the failed jobs' log is at its end). Run each failing test by name. A fix makes the code do what the
approved design says, and the test passes because the code is right:

- Fix the code, never the test's strictness. Do not delete, skip or loosen a failing test or its assertion, do not
  rewrite it to expect what the code does now, do not add a retry, a wait or a sleep, and do not mark it expected to
  fail.
- Change a test only when the failure shows the test itself is wrong against the approved design. Then say so in
  `build.md` under `## Tests changed`: which test, what changed, and the design's line it now follows.
- A failure the world caused (a cancelled or timed-out job) never reaches you: the factory runs it again.

Tick or add nothing the design does not list, and run the failing tests again by name.
```

`quick-change/SKILL.md`'s sentence "When the checks on the pull request failed, read what the paragraph quotes ...;
when it was cut, its note names the whole after `whole:`." becomes "When the tests failed, read what the paragraph
quotes and follow "When the tests failed" in `implement-feature`'s skill (`../implement-feature/SKILL.md`)." It ends at
the pointer: the rule's content is the skill's alone. Its following "Fix only that, and run the tests it names again,
by name" stays.

`implement-feature.toml` gains `does = "Builds an approved design by its checklist, testing as it goes. A round the
full tests sent back (at landing, or a test step the flow placed) follows its skill's \"When the tests failed\"."`.
`quick-change.toml`'s `does` gains the same second sentence, and `landed.toml`'s says a `checks` put-out goes to the
build, which follows implement-feature's "When the tests failed". None of the three restates the rule: the skill owns
it. Both build blocks' comments ("not to a round of the checks on the PR, which run the tiers' tests") say "not to a
round of the full tests at landing".

Judgment the agent keeps: reading the log, finding the code's fault, and deciding whether a test is wrong against
the design. Code decides everything else: which round it is (`flow.feedback`'s paragraph), what failed (the lane's
log), whether it goes back (the route), whether the yes stands (`unasked.fixed`), and when the loop stops (the
once-per-cause rule).

### The shipped delivery flows

```json
// plugins/factory/sdlc/flows/feature-delivery.json: the steps that change, as they read after; the `checks` step
// (between open-pr and look) is deleted
    {
      "id": "open-pr",
      "block": "factory:open-pr",
      "description": "Push the reviewed work and open its PR with the review in it, held for you: it waits for your yes, and the full tests run at landing",
      "inputs": {
        "body": {
          "from": "bar",
          "file": "review-gate.md"
        },
        "hold": "true"
      }
    },
    {
      "id": "report-merge",
      "block": "factory:report",
      "description": "Show the merge",
      "instructions": "The flow does not wait for the full tests before this question: say that they run at landing, on the change with main as it is, and that a failure there goes back to the build, whose fix lands on the person's yes unless [landing] ask_after_failed_tests says to ask again.",
      "inputs": {
        "looks": {
          "from": "look",
          "file": "looks.md"
        },
        "evals": {
          "from": "evals",
          "file": "tiers.md"
        },
        "review": {
          "from": "bar",
          "file": "review-gate.md"
        },
        "diff": {
          "source": "diff"
        }
      }
    },
    {
      "id": "approve-merge",
      "block": "factory:approve",
      "description": "Approve the merge",
      "asks": "always",
      "shows": "its report, the change, its review and the looks at its pages; approving is for the work as it is now and puts it in the lane onto main, which runs the full tests on it with main as it is: a failure there goes back to the build, and its fix lands on this yes unless [landing] ask_after_failed_tests says to ask again",
      "review": {
        "set": "code",
        "files": [
          {
            "from": "bar",
            "file": "review-gate.md"
          },
          {
            "from": "report-merge",
            "file": "brief.html"
          },
          {
            "from": "look",
            "file": "looks.md"
          }
        ]
      },
      "exits": {
        "revise": "revise-merge",
        "changes": "build",
        "rejected": "end"
      },
      "binds": "head",
      "preapproved": {
        "if_kept": {
          "from": "unasked",
          "file": "yes.md"
        }
      }
    },
    {
      "id": "queue",
      "block": "factory:queue",
      "description": "Put it in the lane: you said yes, and the yes is its place in line",
      "requires": {
        "approve-merge": "approved"
      }
    },
    {
      "id": "landed",
      "block": "factory:landed",
      "description": "Wait for the landing: the lane runs the full tests on it with main as it is and lands that, then its rollout; healthy, the task closes. Put out, it goes back: a conflict to the sync, failed tests to the build with the log, and the fix lands on your yes unless [landing] ask_after_failed_tests says to ask again",
      "exits": {
        "conflict": "sync",
        "checks": "build",
        "rollout": "end"
      },
      "requires": {
        "approve-merge": "approved"
      },
      "on_fail": {
        "back_to": "build"
      }
    }
```

The flow's `description` becomes: "A task from design to main: in progress, design, review, your approval of the
design, build, docs, complete, the review gate, the reviewed work pushed to its PR (opened held, naming the task), your
yes to the merge and landing it. The lane runs the full tests on the change with main as it is, the one place they
run: a failure goes back to the build with the failed jobs' log, and its fix lands on your yes unless `[landing]
ask_after_failed_tests` says to ask again."

`quick-change.json` makes the same changes: no `checks` step, the `open-pr` and `approve-merge` words, and the `queue`
and `landed` `requires` of the yes alone. Its description becomes "... the PR (opened held), your yes, and landing it:
the full tests run at landing." It has no `report-merge`, so its `approve-merge` `shows` carries the sentence.
`design-to-main.json` deletes its `"checks"` patch and the `"checks"` input of its `report-merge` patch (keeping
`diff`). Its `approve-merge` `shows` reads "its report, the change and its review; approving is for the work as it is
now and puts it in the lane onto main, which runs the full tests on it with main as it is". Its `open-pr` description
reads "Push the design and open its PR, held for you: it waits for your yes", and its `description` says "through a
PR you approve; the full tests run at landing".

### Nothing that reads results breaks

- **The lane, releases and the deploy** read a commit's own checks (`commit_checks(sha)` through `checks.judge`).
  Check runs belong to the commit, so a candidate tested on `lane/<n>` carries its result to main when main
  fast-forwards to it. Main's newest commit therefore passed with no run on main.
- **A commit that reaches main another way** (the forge's merge button, a push by hand) has no checks. It reads
  `none` on releases (Production: not shippable, so the deploy keeps the newest commit that passed). The lane does
  not hold, because `base_ci` has no verdict on it and reads the commit before. The CI page and `factory ci status`
  say "main's newest commit (abc1234) has no tests yet: the landing starts them". The API's `ci` read carries `tip`
  and `tip_ci = "none"`. The landing flow's next pass sees `BaseCi.untested`, reports it as work (`pending`) and
  starts the tests under `lane/<default branch>`. That pass comes from the next change queued, a rollout ending or
  its hourly net. Red, the lane then holds as it does today. Until Part 2, main's own push trigger usually starts
  them first, and the port then finds the run and starts nothing. A start the CI system refuses for
  the tip is said on that pass and never holds the queue: no change waits on it.
- **The shard planner** reads the last successful run of its workflow on any branch.
- **A pipeline's usual times** (`control.pipeline`) come from earlier passing runs of the same workflow on any branch
  (`pipelines_where(enough=older)` with no branch filter).

### Runs open when this lands

What a run already open reads when the engine moves to this change, step by step:

- **A run held at a `factory:ci-checks` step** (feature-delivery, quick-change, quality-fix, upgrade, skills-review)
  waits on `{"branch": <its pull request's branch>}`, recorded by the old code. This task keeps every trigger, so a
  push to that branch still runs CI, whose end event names the branch and wakes the wait. The step then runs with the
  new code: it reads the head's checks, and from then on waits on `{"commit": <head>}`. Nothing is stranded. Part 2
  refuses to drop a trigger while any such wait is open (`control.branch_waits`).
- **A feature-delivery or quick-change run open when this lands** keeps the flow it started with: the engine pins
  every run to the flows, settings and skills of its start (`flow.pin_run`), and a run moves to a changed flow at its
  next step only once #695 is built. Such a run still reaches its old `checks` step; that step runs the new code,
  which starts the tests on the head through the CI port when it has none and waits on the commit. Every run that
  starts after the deploy has no `checks` step.
- **A lane candidate recorded as testing** whose tests came from its pull request's run keeps them: `Lane.judge`
  reads the commit's checks, and starts the tests only on one that has none.
- **This task's own run** reaches the old `checks` step on main's engine; its pull request's own trigger runs CI, as
  today, so the step ends as it always has.

A test (`tests/test_pr_events.py`) holds the first point: a wait recorded as `{"branch": ...}` wakes on a CI run's end
event for that branch after this change, as before it.

### The full tests: one unit

What "the full tests" of a project are is said in one place, `ci/fulltests.py` `of()`, and every reader takes it from
there: the start's guard (`Provider.start` reads the same `full_tests`), the measures (which runs count), and every
face (the Tests part's first sentence). They are:

- **the workflows the CI system names as them**, `Provider.full_tests(files)`. On GitHub Actions these are the
  workflows a push to a lane branch starts (their `push` branch filters take `lane/<n>`), where the lane has always
  tested its candidate and where `start` pushes. A CodeQL scan, a labeler, a docs check on pull requests, a retry
  workflow (`workflow_run`) or a reusable one (`workflow_call`) is never started by a lane push, so it is never taken
  for them, whether or not it calls the router;
- **their checks**, as their newest finished run on any branch reported them (`<workflow> / <job>`);
- **the gate**, when `[ci] gate` names one: the one check the verdict waits on. With none, every check decides.

They always run whole. Neither the lane nor "Run the full tests" takes an input that selects a part, and the CI port's
`start` has no such argument. A build's own named tests (`factory verify`, the tests the build skill names) are the
build's and not this system's: nothing here starts, waits on or measures them.

Each case reads in words (`FullTests.sentence`, the one sentence every face shows):

| Case | The sentence |
|---|---|
| The usual | "The full tests are 1 workflow (CI), 14 checks; every check decides. They always run whole: no step runs a part of them." With a gate: "...; the gate is 'CI OK' ([ci] gate)." |
| No CI configured (`Provider.configured()` False, and no checks on the default branch's newest commit) | "No CI is configured here, so a change has no full tests: it lands on its review." With a gate: "...; and the gate 'CI OK' ([ci] gate) can never pass." |
| CI in a system the factory has no port for (`configured()` False, but the default branch's newest commit carries checks: a CircleCI or Buildkite app reporting to the forge) | "CI runs in a system the factory has no port for (its checks: ci/circleci: build, ci/circleci: test): they decide, but the factory cannot start, measure or move them." |
| The port's CI runs, but no workflow a lane push starts | "CI runs here, but no workflow runs on a push to the lane's branches (lane/**), so none is known as the full tests: add 'lane/**' to the push branches of the workflow that runs them (`factory ci check` says which). Until then every CI run on a commit counts as them." |
| The CI system could not be asked | "What the full tests are could not be read: <why>." |

A project whose CI is another system names it in `[ci] provider`, which takes only the systems the port has
(`providers.PROVIDERS`). A new system is one `Provider` subclass that passes `StartContract`; its `full_tests` says
which of its pipelines are the full tests, and nothing above the port changes. Until it exists, config refuses the
name, as it does today, and the project keeps the default provider: the second row above reads it correctly, and the
step and the lane wait on its checks (`ci_configured`) instead of passing a commit that has none yet.

```python
# plugins/factory/sfactory/ci/fulltests.py  (new; the whole module)
"""The full tests of a project, one unit (docs/factory-ci.md, "The full tests"): what they are (`of`), where they run
(`places`), what they cost and how they behave this week (ci/measure.py), and the settings that steer them
(`SETTINGS`). The one owner every face reads: the API's `tests` read, `factory ci status` and the CI page's "Tests" part
all show `read()`, and the flow page shows its own line of it (`flow_sentence`)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import config as config_mod
from .. import confighome, sdlc
from .. import engine as install
from ..ui import fmt
from . import control, measure, write
from .model import Pipeline
from .providers import Provider, ProviderError, for_project

LANDS, CI = "lands", sdlc.CI  # the roles (catalog [roles]) of the step that lands changes and of a test step
ALWAYS = ("every change lands through the lane, and only the lane's run, on the change on top of main as it is now, "
          "proves what lands; factory sdlc check refuses flows that queue changes with no lane")  # shown as plain text


@dataclass(frozen=True)
class FullTests:
    """What a project's full tests are: the CI system, whether it runs anything here (None: it could not be asked),
    the workflows it names as them, the checks those reported on their newest finished run, the gate, and the checks
    a CI with no port reports on the default branch (`outside`, read only when the port runs nothing here)."""
    provider: str
    configured: bool | None
    workflows: tuple[tuple[str, str], ...]  # (the name its runs carry, its file)
    checks: tuple[str, ...]  # "<workflow> / <job>"; () when none ran yet
    gate: str = ""  # [ci] gate: the one check the verdict waits on; "" every check decides
    error: str = ""
    outside: tuple[str, ...] = ()  # the checks on the default branch's newest commit when the port runs nothing here

    def sentence(self) -> str:
        if self.configured is None:
            return f"What the full tests are could not be read: {self.error}."
        if not self.configured and self.outside:
            return (f"CI runs in a system the factory has no port for (its checks: {', '.join(self.outside[:5])}"
                    + (" …" if len(self.outside) > 5 else "") + "): they decide, but the factory cannot start, measure "
                    "or move them.")
        if not self.configured:
            return ("No CI is configured here, so a change has no full tests: it lands on its review"
                    + (f"; and the gate '{self.gate}' ([ci] gate) can never pass." if self.gate else "."))
        if not self.workflows:
            return ("CI runs here, but no workflow runs on a push to the lane's branches (lane/**), so none is known as "
                    "the full tests: add 'lane/**' to the push branches of the workflow that runs them (`factory ci "
                    "check` says which). Until then every CI run on a commit counts as them.")
        names = ", ".join(n for n, _ in self.workflows)
        checks = fmt.plural(len(self.checks), "check") if self.checks else "no finished run yet to name its checks"
        gate = f"the gate is '{self.gate}' ([ci] gate)" if self.gate else "every check decides"
        return (f"The full tests are {fmt.plural(len(self.workflows), 'workflow')} ({names}), {checks}; {gate}. They "
                "always run whole: no step runs a part of them.")


def of(provider: Provider, files: dict[str, str], gate: str, since: float, tip_checks: tuple[str, ...] = ()) -> FullTests:
    """The project's full tests as its CI system names them (`Provider.full_tests`), their checks from each workflow's
    newest finished run since `since` on any branch, and the gate. `tip_checks`: the check names the forge shows on the
    default branch's newest commit, which say a CI with no port runs here when the port runs nothing."""
    try:
        configured = provider.configured()
        if not configured:
            return FullTests(provider.name, False, (), (), gate, outside=tuple(sorted(set(tip_checks))))
        workflows = provider.full_tests(files)
        names = {n for n, _ in workflows}
        newest: dict[str, Pipeline] = {}
        for p in provider.pipelines_where(since=since, enough=lambda ps: names <= {q.workflow for q in ps
                                                                                   if q.state.finished}):
            if p.workflow in names and p.state.finished and p.workflow not in newest:
                newest[p.workflow] = p
        checks = tuple(sorted({f"{w} / {j.name}" for w, p in newest.items() for j in provider.jobs(p)}))
    except ProviderError as e:
        return FullTests(provider.name, None, (), (), gate, str(e))
    return FullTests(provider.name, configured, workflows, checks, gate)


@dataclass(frozen=True)
class Place:
    """A step that runs the full tests, in a flow in force: the lane's (always) or one a flow author placed."""
    flow: str
    flow_name: str
    step: str
    step_name: str
    before: str  # the step that follows it; "" at the flow's end
    before_name: str = ""  # that step's name, as the flow's page shows it
    always: str = ""  # why it cannot be removed; "" for a place a flow author chose


def places(project: sdlc.Project) -> tuple[Place, ...]:
    """Where the full tests run, from the flows in force (`project`, as `sdlc.load` reads them: the config branch once
    the project moved): the step of role `lands` first, always, then every step of role `ci`, flow by flow."""
    found = []
    for pid, proc in sorted(project.processes.items()):
        steps = sdlc.flow_steps(project, pid)
        for n, step in enumerate(steps):
            block = project.blocks.get(str(step.get("block", "")))
            if block is None or block.role not in (LANDS, CI):
                continue
            after = next((s for s in steps[n + 1:] if not s.get("side")), None)
            after_block = project.blocks.get(str(after.get("block", ""))) if after else None
            found.append(Place(pid, str(proc.get("name") or pid), str(step.get("id")), shown_name(step, block),
                               str(after.get("id")) if after else "",
                               shown_name(after, after_block) if after else "", ALWAYS if block.role == LANDS else ""))
    return tuple(sorted(found, key=lambda p: (not p.always, p.flow)))


def shown_name(step: dict[str, Any], block: sdlc.Block | None) -> str:
    """A step's name as its flow's page shows it: its own name, else its description, else its block's name."""
    return str(step.get("name") or step.get("description") or (block.name if block else step.get("id")))


def lands(project: sdlc.Project, pid: str) -> bool:
    """Whether a flow hands its change to the lane: a step whose block leaves its work to a step of role `lands`
    elsewhere (`needs_elsewhere`, as `factory:queue` does)."""
    return any((b := project.blocks.get(str(s.get("block", "")))) is not None and LANDS in b.needs_elsewhere
               for s in sdlc.flow_steps(project, pid))


def flow_sentence(project: sdlc.Project, found: tuple[Place, ...], pid: str) -> str:
    """Where one flow's changes have their full tests run, for its page, in the step names the page shows and no
    markup; "" for a flow that neither lands a change nor runs them."""
    mine = [p for p in found if p.flow == pid]
    if any(p.always for p in mine):
        return (f"This flow's step \"{mine[0].step_name}\" runs the full tests on every change it lands; it cannot be "
                "removed while a flow queues changes.")
    if not mine and not lands(project, pid):
        return ""
    extra = "; ".join(f"at \"{p.step_name}\"" + (f", before \"{p.before_name or p.before}\"" if p.before else "")
                      for p in mine)
    return ("The full tests run at landing on every change; " + (f"this flow also runs them {extra}." if mine else
                                                                 "this flow leaves them to the landing."))


@dataclass(frozen=True)
class Setting:
    """A setting of the full tests, as every face shows it: the setting, what changing it does (the one thing this
    module adds: its name for a person is its owner's, `label`), and, for a rule no face changes, its name and why."""
    name: str  # "<section>.<key>"; "" for a rule that is no key
    does: str  # whole sentences, each with a capital and a full stop
    fixed: str = ""
    rule: str = ""  # the name of a rule that is no key


def label(s: Setting) -> str:
    """A setting's name for a person, from its one owner: `config.WRITABLE_FACTS` for a `[landing]` key, `ci/write.py`
    `WORDS` (the CI form's and `changes`' words) for a `[ci]` key."""
    if not s.name:
        return s.rule
    section, key = s.name.split(".", 1)
    return write.WORDS[key] if section == "ci" else config_mod.WRITABLE_FACTS[s.name].label


SETTINGS = (
    Setting("ci.provider", "The CI system that runs the full tests. Changing it rewrites the router workflow."),
    Setting("ci.order", "The targets they run on, the first healthy one first. Changing it rewrites the router "
            "workflow; the CI page's live order overrides it for now."),
    Setting("ci.gate", "The one check the verdict waits on; with none, every check decides. Changing it changes what "
            "passes a change at landing and at a test step."),
    Setting("landing.ask_after_failed_tests", "Off: your yes stands after the build fixed failed landing tests, "
            "whatever files the fix needed. On: you are asked again."),
    Setting("landing.candidates", "More changes land sooner when they pass, and CI is spent on runs thrown away when "
            "one below fails."),
)
RERUNS = Setting("", "Red checks run again once on the same commit. A job the world ended runs again once.",
                 fixed="The once-per-cause rule (`landing.reruns` was retired for it): a second re-run would hide a "
                       "flaky test, which this week's re-runs name instead.",
                 rule="Re-runs before a red check counts")
CHANGED_BY = {confighome.CODE: ("ci-settings", "in the code (.factory.toml): a pull request"),
              confighome.FACTORY: ("settings-set", "live (factory/config): read by the next run and the lane's next "
                                                   "pass")}  # held against each action's `settings=` in engine/api.py
                                                             # by engine/tests/test_every_face.py


@dataclass(frozen=True)
class Shown:
    """A setting as a face shows it: its value, its home in words, and the action that changes it."""
    setting: Setting
    value: str
    home: str
    action: str  # "" for a rule no face changes


def shown(cfg: config_mod.Config) -> tuple[Shown, ...]:
    out = []
    for s in SETTINGS:
        section, key = s.name.split(".", 1)
        value, _ = config_mod.fact(cfg, s.name) or ("", "")
        action, home = CHANGED_BY[confighome.home((section, key))]
        out.append(Shown(s, config_mod.plain(value), home, action))
    return (*out, Shown(RERUNS, "once", "fixed", ""))


@dataclass(frozen=True)
class Tests:
    """A project's full tests, one read for every face."""
    project: str
    default_branch: str
    unit: FullTests
    places: tuple[Place, ...]
    week: measure.Week
    settings: tuple[Shown, ...]
    error: str = ""  # the project's flows could not be read: `places` is empty for that reason, not for none


def tip_checks(root: Path, branch: str) -> tuple[str, ...]:
    """The names of the checks on `branch`'s newest commit as the forge shows them (any CI that reports there, with a
    port or not); () when it has none or the forge could not be read (the unit then reads as the port says). The same
    read `merge/cli.py` `ci_configured` makes, through the forge port as `releases.ci` builds it."""
    from ..merge import github as forge_mod
    from ..merge.model import ForgeError

    forge = forge_mod.GitHubForge(root)
    try:
        return tuple(c.name for c in forge.commit_checks(forge.pushed(branch) or branch))
    except ForgeError:
        return ()


def read(root: Path, provider: Provider | None = None, now: float | None = None) -> Tests:
    """The project's full tests now. A part that cannot be read says why in its own place; the rest is read."""
    now = time.time() if now is None else now
    proj = control.project(root)  # a project whose settings cannot be read raises ConfigError, as every read says it
    cfg = config_mod.load(proj.root)
    provider = provider or for_project(proj.root, proj.settings)
    window = now - install.shared().retention_days * fmt.DAY
    try:
        files = provider.ci_files(config_mod.revision(proj.root, proj.default_branch).code)
    except ProviderError as e:
        files, unit = {}, FullTests(provider.name, None, (), (), proj.settings.gate, str(e))
    else:  # the checks on the default branch's newest commit, as the forge shows them (the read releases.ci makes)
        unit = of(provider, files, proj.settings.gate, window, tip_checks(proj.root, proj.default_branch))
    try:
        found, error = places(sdlc.load(cfg)), ""
    except (config_mod.ConfigError, OSError) as e:
        found, error = (), str(e)
    week = measure.week(proj.name, proj.default_branch, provider, {n for n, _ in unit.workflows},
                        cfg.landing.candidates, now)
    return Tests(proj.name, proj.default_branch, unit, found, week, shown(cfg), error)


def summary(t: Tests) -> dict[str, Any]:
    """The read as data (the API's `tests`, `factory ci status --json`): every figure a number or null, never 0 for
    one not read."""
    return {"project": t.project, "default_branch": t.default_branch, "lede": measure.lede(t.week),
            "unit": {"sentence": t.unit.sentence(), "provider": t.unit.provider, "configured": t.unit.configured,
                     "workflows": [{"name": n, "file": f} for n, f in t.unit.workflows], "checks": list(t.unit.checks),
                     "gate": t.unit.gate, "outside": list(t.unit.outside), "error": t.unit.error},
            "places": [vars(p) for p in t.places], "places_error": t.error,
            "week": measure.summary(t.week, t.default_branch),
            "settings": [{"name": s.setting.name, "label": label(s.setting), "value": s.value, "home": s.home,
                          "does": s.setting.does, "fixed": s.setting.fixed, "change": s.action} for s in t.settings]}


def text(t: Tests) -> str:
    """The read as `factory ci status` prints it, the decision first: the week's headline (`measure.lede`), then what
    the full tests are, where they run, the week's figures and re-runs, and the settings."""
    out = [measure.lede(t.week), t.unit.sentence(), "Where they run:"]
    out += [f"    {p.flow_name} · {p.step_name}" + (f" (before {p.before_name or p.before})" if p.before else "")
            + (f": always, because {p.always}" if p.always else ": placed in the flow") for p in t.places]
    if t.error:
        out.append(f"    the flows could not be read: {t.error}")
    elif not any(p.always for p in t.places):
        out.append("    no flow lands changes here: the full tests run only where a flow places them")
    out.append(f"This week ({measure.window_words(t.week)}):")
    out += [f"    {what}: {words}  [{source}]" for what, words, source in measure.lines(t.week, t.default_branch)]
    out += [f"    {line}" for line in measure.place_lines(t.week, t.default_branch)]
    out += [f"    {line}" for line in measure.rerun_lines(t.week)]
    out.append("Settings:")
    out += [f"    {label(s.setting)}" + (f" ([{s.setting.name.replace('.', '] ', 1)})" if s.setting.name else "")
            + f": {s.value}; {s.home}" + (f"; change with `factory engine do {s.action}`." if s.action else ".")
            + f" {s.setting.does}" + (f" Fixed: {s.setting.fixed}" if s.setting.fixed else "") for s in t.settings]
    return "\n".join(out)
```

### Where the full tests run, and how to move them

`places()` reads the flows in force (`sdlc.load` of the project: the config branch once it moved) and lists every step
that runs the full tests, found by its role, never by a block's or a step's name:

- **at landing, always**: the step of role `lands` (`lane.toml` gains `role = "lands"`; catalog `[roles]` gains
  `lands = "lands approved changes: its full tests on the change with main as it is are the ones that count"`). It
  cannot be removed, and the read says why: every change lands through the lane, and only its run tests what lands.
- **each step of role `ci`** ("Run the full tests") that a flow places, with the step after it.

The same read is shown on the CI page (the Tests part's "Where they run"), on each flow's page (`flow_sentence`, the
first line of `flow_body`), in `factory ci status` and in the API's `tests` read (`places`).

**Moving them is the existing live flow change**, with no new action. A flow author places "Run the full tests"
earlier (for example before the merge question), moves it or takes it out through the flow's draft, then publishes
it, which starts `flow.change`: one checked commit on the config branch that every run started after it reads
(`sdlc.live_problems` checks it first).

| Face | Place it before the merge question | Move it | Take it out |
|---|---|---|---|
| Desk | The flow's page → "Add a step" → "Run the full tests" → its stage, "Where in the stage": after `open-pr` → "Add to the draft" → "Review and change it live…" | The step's panel, "Place in the flow": "↑ Earlier", "↓ Later" or "Move to stage", then "Review and change it live…" | The step's panel: "Remove Run the full tests from the flow", then "Review and change it live…" |
| API | `POST /projects/{project}/flows/draft/add` with `process=feature-delivery`, `op=insert`, `block=factory:ci-checks`, `stage=<n>`, `after=open-pr`; then `POST /projects/{project}/flows/draft/publish` with `process=feature-delivery` | `draft/add` with `op=move`, `step=<id>`, `to=earlier`, `later` or a stage index; then `draft/publish` | `draft/add` with `op=remove`, `step=<id>`; then `draft/publish` |
| CLI | `factory engine do draft-add project=<p> process=feature-delivery op=insert block=factory:ci-checks stage=<n> after=open-pr`, then `factory engine do draft-publish project=<p> process=feature-delivery` | `factory engine do draft-add project=<p> process=feature-delivery op=move step=<id> to=earlier`, then `draft-publish` | `factory engine do draft-add project=<p> process=feature-delivery op=remove step=<id>`, then `draft-publish` |

**Who follows the change.** Every run that starts after the commit reads it: the next run of the flow has the step
where it was placed, and `places()` shows it (test 43). A run already open keeps the flow it started with
(`flow.pin_run`) on the engine as it is. That it moves to the new placement at its next step boundary is #695's
own proof ("Running runs move to a changed flow at their next step"), which repins an open run at its next step for
every flow change and every step; neither part of this task waits for it.

**What `sdlc check` refuses, and why.** Two new floors, generic block fields beside `needs_after`, held by
`live_problems` (so the live flow change is refused) and said by `factory sdlc check` (a warning, as
`landing_problems` is today), plus the head rule that already exists. The two new fields name roles (catalog
`[roles]`), never a block's id, so a project's own block of role `opens_pr` or `lands` meets them:

| Placement | Refused because | Words |
|---|---|---|
| "Run the full tests" with no step of role `opens_pr` before it (`ci-checks.toml` `needs_before = ["opens_pr"]`) | It tests the run's pull request's head; with no pull request it has nothing to test | "step `checks` takes up the work of an earlier step of role `opens_pr` (opens the pull request: …), and this flow has none before it: move it after such a step (the shipped one is `factory:open-pr`)" |
| Taking the lane out of every flow while a flow queues changes (`queue.toml` `needs_elsewhere = ["lands"]`) | The landing's run is the only one that proves what lands | "step `queue` leaves its work to a step of role `lands` in another flow (lands approved changes: …), and no flow of this project places one: add such a step to a flow (the shipped one is `factory:lane`)" |
| An agent step between "Run the full tests" and a question about the head, with no test after it (the existing `head_problems`, which applies once a flow places a step of role `ci`) | The person would approve a head the tests never saw | the existing words: "step `approve-merge` asks about a head that step `build` may have changed with no review and CI after it: ..." |

Placing it after `queue` is not refused: it tests the pull request's head once more, which the lane will not land as
it is, and the week's measure shows that run under "test step" (see Open Questions).

```python
# plugins/factory/sfactory/sdlc.py  (class Block, after `needs_after`)
    needs_before: list[str] = field(default_factory=list)  # the roles whose work this one takes up (`opens_pr`: the
    # pull request a test step tests): a flow without an earlier step of each does not start
    needs_elsewhere: list[str] = field(default_factory=list)  # the roles a step of some flow of the project has to
    # take up this one's work (`lands`: the lane that lands a queued change): with none in any flow, none starts
```

```python
# plugins/factory/sfactory/sdlc.py  (replaces _needs_after; where a block is parsed, `needs_after=_needs_after(raw)`
# becomes `needs_after=_names(raw, "needs_after"), needs_before=_names(raw, "needs_before"),
# needs_elsewhere=_names(raw, "needs_elsewhere")`; `needs_after` names blocks, as today, the other two roles)
def _names(raw: Mapping[str, Any], key: str) -> list[str]:
    """A block's `needs_after` (blocks), `needs_before` or `needs_elsewhere` (roles): one name or a list of them ([]
    when neither)."""
    value = raw.get(key, [])
    value = [value] if isinstance(value, str) else value
    return list(value) if isinstance(value, list) and all(isinstance(v, str) and v for v in value) else []
```

```python
# plugins/factory/sfactory/sdlc.py  (new, before landing_problems)
def flow_steps(project: Project, pid: str) -> list[dict[str, Any]]:
    """Every step a flow runs, its calls expanded, in order: what the floors and the full tests' places read."""
    return list(_all_steps(process_steps(project, pid, project.processes.get(pid, {}))))


def _role_of(step: Mapping[str, Any], project: Project) -> str:
    block = project.blocks.get(str(step.get("block", "")))
    return block.role if block else ""


def _gist(role: str, project: Project) -> str:
    """A role and what the catalog says of it, for a floor's words."""
    return f"of role `{role}` ({project.catalog.roles.get(role, role)})"
```

```python
# plugins/factory/sfactory/sdlc.py  (replaces landing_problems)
def landing_problems(project: Project, pid: str) -> list[tuple[str, str]]:
    """A block whose work other blocks take up (`needs_after`: the PR that lands its change, the step that files the
    tasks it kept) has a later step of each; one that takes up an earlier block's work (`needs_before`: the pull
    request a test step tests) has an earlier step of each. `check` warns of it and `starts.check` refuses the start."""
    steps = flow_steps(project, pid)
    found: list[tuple[str, str]] = []
    for n, step in enumerate(steps):
        block = project.blocks.get(step.get("block", ""))
        sid = str(step.get("id"))
        for needed in block.needs_after if block else []:
            if any(s.get("block") == needed for s in steps[n + 1:]):
                continue
            name = project.blocks[needed].name if needed in project.blocks else needed
            copy = f"copy the steps of `plugins/factory/sdlc/processes/{pid}.json` into it" if pid in starters() else \
                f"add a step with the block `{needed}` after it"
            found.append((sid, f"step `{sid}` leaves work for a later step (\"{name}\"), and this flow has none: {copy}"))
        for needed in block.needs_before if block else []:
            if any(_role_of(s, project) == needed for s in steps[:n]):
                continue
            found.append((sid, f"step `{sid}` takes up the work of an earlier step {_gist(needed, project)}, and this "
                               f"flow has none before it: move it after such a step"))
    return found


def elsewhere_problems(project: Project) -> list[tuple[str, str]]:
    """(flow, words) for each step whose work a step of another flow takes up (`needs_elsewhere`: the role `lands`,
    the lane that lands a queued change) when no flow of the project places one. A floor: `live_problems` refuses it,
    `check` warns."""
    placed = {_role_of(s, project) for pid in project.processes for s in flow_steps(project, pid)}
    found: list[tuple[str, str]] = []
    for pid in sorted(project.processes):
        for step in flow_steps(project, pid):
            block = project.blocks.get(str(step.get("block", "")))
            for needed in block.needs_elsewhere if block else []:
                if needed in placed:
                    continue
                found.append((pid, f"step `{step.get('id')}` leaves its work to a step {_gist(needed, project)} in "
                                   "another flow, and no flow of this project places one: add such a step to a flow"))
    return found
```

Where a block is parsed, a `needs_before` or `needs_elsewhere` that names none of the catalog's roles is a load
problem ("needs_before names `x`, none of the catalog's roles (...)"), as an unknown `role` is today.
In `live_problems`, after the `landing_problems` line:
`errors += [f"{project.paths[pid]}: floor broken: {p}" for pid, p in elsewhere_problems(project)]`. In `check`, the
same list is warned where `landing_problems` is. `docs/factory-sdlc.md`'s block fields list names `needs_before` and
`needs_elsewhere` beside `needs_after`.

### The week's measures

`ci/measure.py` `week()` reads one project's week (the last seven days, `fmt.WEEK`, the principal's "this week") from
records the factory already holds. Every figure is None when its source could not be read, and every face words None
("not read: <why>"), never 0. A figure with nothing to measure (nothing landed, no test run finished) says that in
words, and a sample the CI system gave no time for (a job with no `created` or `started`, a run with no `created`)
is left out of its figure, never counted as 0.

| # | Figure | Derived from | Source |
|---|---|---|---|
| — | Test runs and job-minutes by place (landing, test step, pull request, default branch, elsewhere), and test runs per landed change | Each run of the full tests' workflows in the week, grouped one test per commit and branch; at landing when its commit is one the lane judged (a landed entry's `landed` commit, or the kept candidate of a `checks` put-out), whatever branch it ran on, or when it ran on `lane/<n>`; else its place from the name the factory started it under (`lane/pr-<n>`, the default branch) or its event; its jobs' minutes plus its earlier attempts' | The CI port's runs (`pipelines_where`), jobs (`held_jobs`) and attempts (`held_attempts`); the lane's queue for which commits it judged and the landed count |
| 1 | On the clock (median, slowest) and waiting for a runner (median, slowest) | A finished test of a commit: from its first run's start to its last run's update; the longest wait of any of its jobs from ready to started | The CI port's runs and jobs |
| 2 | From the person's yes to landed (median, slowest) | For each change landed this week: its `landed_at` less the time of the last yes a person gave in the run that queued it (`Entry.by` is that run) | The lane's queue (`entries`, `LANDED`, `landed_since`) and the run log (a step row with `person`, result `approved`) |
| 3 | Landings whose tests failed (count, share of those tested at landing); fix rounds per landed change; runs that reached "go on or stop" | Tests at the landing place whose final verdict was failed; per landed change, its run's step rows that failed with cause `checks` (`lane.CHECKS`); runs of the week with such a row whose kept causes show the question was asked (`flow.asked_again`) | The CI port's runs; the run log and each step's kept causes (`<run>/<step>.causes.jsonl`) |
| 4 | Re-runs: the flaky list, and jobs the world ended | Every run of the full tests on its second attempt or more: each earlier attempt's failed jobs and the tests its failed log names (`failed_tests`). Failed by the code and then passed: flaky, by check and by test. Cancelled or timed out: the world ended it | The CI port's attempts (`Provider.attempts`), held once finished (`held_attempts`) |
| 5 | The lane: changes waiting now and the longest wait; landings an hour it can do | Entries in `queue.WAITING` and the oldest `queued`; `[landing] candidates` × 3,600 s ÷ the median time on the clock of the tests at landing | The lane's queue, figure 1 and the setting |

**The one record held anew, and why.** A run's earlier attempts (figure 4) are asked of the CI system once the run
finished and held in the CI memory (`ci/control.py` `held_attempts`, key `attempts`, beside `held_jobs`' `jobs`,
pruned to the same window). A finished attempt never changes. Reading one costs three calls (the attempt, its jobs
and its failed log), and GitHub drops logs after its retention. It is the existing CI memory file, not a new store.

`held_jobs` keys a run's jobs by the run and its attempt (`f"{p.id}/{p.attempt}"`, as `held_attempts` keys its
record), not by the run alone. A re-run keeps its run id, so a run read finished at attempt 1 and then re-run would
otherwise be served attempt 1's jobs at its last attempt: its minutes counted twice and its runner wait read from the
wrong attempt, on exactly the runs the flaky list measures. A key written before (the run id alone) is not found and
is asked again once, then pruned with the window.

```python
# plugins/factory/sfactory/ci/control.py  (new, after _jobs_of; `Attempt` joins the `.model` import)
ATTEMPTS = "attempts"  # the memory's key for the finished runs' earlier attempts the week's re-runs read


def held_attempts(name: str, provider: Provider, runs: list[Pipeline], since: float) -> list[tuple[Pipeline, tuple[Attempt, ...]]]:
    """`runs` (finished, each on its second attempt or more), each with its earlier attempts. Finished attempts never
    change, so each run's are asked of the CI system once and held in the memory, keyed by the run and its attempt,
    until the run is older than `since` (the record's window), as held_jobs holds its jobs."""
    held = read_memory(name).get(ATTEMPTS, {})
    held = held if isinstance(held, dict) else {}
    got: dict[str, dict] = {}
    out = []
    for p in runs:
        key = f"{p.id}/{p.attempt}"
        kept = held.get(key)
        try:
            attempts = tuple(Attempt(int(n), str(c), tuple(f), float(m), str(log)) for n, c, f, m, log in kept["attempts"])
        except (TypeError, KeyError, ValueError):
            attempts = provider.attempts(p)
            got[key] = {"at": p.created, "attempts": [[a.number, a.conclusion, list(a.failed), a.minutes, a.log]
                                                      for a in attempts]}
        out.append((p, attempts))
    if got:
        def keep(m: dict) -> dict:
            was = m.get(ATTEMPTS) if isinstance(m.get(ATTEMPTS), dict) else {}
            return {**m, ATTEMPTS: {k: v for k, v in {**was, **got}.items()
                                    if isinstance(v, dict) and (v.get("at") or 0) >= since}}
        update_memory(name, keep)
    return out
```

```python
# plugins/factory/sfactory/ci/measure.py  (new; the whole module)
"""The week's measures of a project's full tests (docs/factory-ci.md, "The full tests"), each derived from a record
the factory already holds: the CI port's runs, their jobs and their earlier attempts (held in the CI memory once
finished: control.held_jobs, control.held_attempts), the lane's queue (merge/queue.py) and the run log (runlog.py, and
the causes a step kept: flow.asked_again). A figure whose source could not be read is None, said in words on every
face; never 0."""

from __future__ import annotations

import re
import sqlite3
import statistics
import tomllib
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from .. import engine as install
from .. import flow, runlog
from ..events import LANE_HEADS
from ..merge import lane as lane_mod
from ..merge import queue as lane_queue
from ..merge.checks import STEP_NAME
from ..merge.model import WORLD_CONCLUSIONS
from ..ui import fmt
from . import control
from .model import Attempt, Pipeline, State
from .providers import Provider, ProviderError

# where a test ran: at landing (a commit the lane judged, or a run on lane/<n>), a test step a flow placed
# (lane/pr-<n>), a pull request's own trigger, the default branch (its push, or the lane's start of a commit merged by
# hand), anything else
PLACES = ("landing", "test step", "pull request", "default branch", "elsewhere")
# a GitHub log line starts "<job>\t<step>\t"
JOB = re.compile(r"^(?P<job>[^\t\n]+)\t[^\t\n]*\t", re.MULTILINE)
RUNNERS = Path(__file__).with_name("testnames.toml")  # the runners whose failed-test lines the flaky list reads


def runners() -> tuple[tuple[str, re.Pattern[str]], ...]:
    """(runner, pattern) of each entry of the registry (testnames.toml): data, so another runner is one entry with a
    sample line, which tests/test_ci_measure.py holds. A pattern names the test in `test`, and its module in `where`
    when the runner prints it apart."""
    with RUNNERS.open("rb") as f:
        return tuple((r["name"], re.compile(r["pattern"], re.MULTILINE)) for r in tomllib.load(f)["runner"])


@dataclass(frozen=True)
class Figure:
    """A duration over the week, in seconds: how many were measured, their median and the slowest (None with none)."""
    n: int
    median: float | None = None
    slowest: float | None = None


def figure(samples: list[float]) -> Figure:
    return Figure(len(samples), statistics.median(samples), max(samples)) if samples else Figure(0)


@dataclass(frozen=True)
class Rerun:
    """A check that failed on an attempt and then passed when the run ran again (flaky), or that the world ended: by
    check and by the test its log names ("" when it names none), how often this week and on how many commits."""
    check: str
    test: str
    world: bool
    times: int
    commits: int


@dataclass(frozen=True)
class Week:
    """One project's full tests over a week. None: that figure's source could not be read (`errors` says why)."""
    since: float
    now: float
    places: tuple[tuple[str, int, float], ...] | None  # (one of PLACES, tests, job-minutes)
    clock: Figure | None  # a test of a commit, from its first run's start to its last run's end
    landing_clock: Figure | None  # the same, at landing only (the lane's capacity reads it)
    waited: Figure | None  # the longest wait for a runner in each test
    tested_at_landing: int | None
    failed_at_landing: int | None
    reruns: tuple[Rerun, ...] | None
    landed: int | None
    yes_to_landed: Figure | None
    fix_rounds: int | None
    asked_again: int | None
    waiting: int | None
    longest_wait: float | None  # seconds; None when nothing waits (`waiting` 0) or the queue was not read
    candidates: int
    errors: tuple[tuple[str, str], ...] = ()  # (the source, why it could not be read)

    @property
    def tests(self) -> int | None:
        return None if self.places is None else sum(n for _, n, _ in self.places)

    def per_landed(self) -> float | None:
        """Test runs per landed change; None when either is unread or nothing landed (never 0)."""
        return self.tests / self.landed if self.tests is not None and self.landed else None

    def per_hour(self) -> float | None:
        """Landings an hour the lane can do at most: `candidates` tests at a time, each the median time at landing."""
        median = self.landing_clock.median if self.landing_clock else None
        return self.candidates * 3600 / median if median else None


def place(p: Pipeline, default_branch: str, judged: frozenset[str] = frozenset()) -> str:
    """Where a run of the full tests ran. At landing when its commit is one the lane judged (`judged`, from the lane's
    queue: the queue owns which commit the landing judged), whatever branch it ran on, so a head current with main
    and tested once on its pull request's run counts at landing; else by the name the factory started it under."""
    if p.commit in judged:
        return "landing"
    if p.branch in (default_branch, f"{LANE_HEADS}{default_branch}"):
        return "default branch"
    if p.branch.startswith(LANE_HEADS + STEP_NAME.format("")):
        return "test step"
    if p.branch.startswith(LANE_HEADS):
        return "landing"
    if p.event == "pull_request":
        return "pull request"
    return "elsewhere"


def failed_tests(log: str) -> tuple[tuple[str, str], ...]:
    """(job, test) for each test a failed log names, the job from the line's own prefix ("" when it has none)."""
    found: list[tuple[str, str]] = []
    for line in log.splitlines():
        job = m.group("job") if (m := JOB.match(line)) else ""
        for _, pattern in runners():
            for t in pattern.finditer(line):
                name = f"{t.group('where')}.{t.group('test')}" if "where" in pattern.groupindex else t.group("test")
                found.append((job, name.strip()))
    return tuple(dict.fromkeys(found))


def reruns(runs: list[tuple[Pipeline, tuple[Attempt, ...]]]) -> tuple[Rerun, ...]:
    """Each check of an earlier attempt that failed: flaky when the run then passed (one that fails again on its re-run
    is a failure, not a flake), the world's when the attempt was cancelled or timed out; by the tests its log names."""
    times: Counter[tuple[str, str, bool]] = Counter()
    commits: dict[tuple[str, str, bool], set[str]] = {}
    for p, attempts in runs:
        for a in attempts:
            world = a.conclusion in WORLD_CONCLUSIONS
            if not world and p.state is not State.PASSED:
                continue
            named = failed_tests(a.log) if not world else ()
            for job in a.failed:
                tests = [t for j, t in named if j in ("", job)] or [""]
                for test in tests:
                    key = (f"{p.workflow} / {job}", test, world)
                    times[key] += 1
                    commits.setdefault(key, set()).add(p.commit)
    return tuple(sorted((Rerun(c, t, w, n, len(commits[(c, t, w)])) for (c, t, w), n in times.items()),
                        key=lambda r: (-r.times, r.world, r.check, r.test)))


def _at(stamp: str) -> float:
    return datetime.fromisoformat(stamp).timestamp()


def _minutes(p: Pipeline, now: float) -> float:
    return sum((j.finished if j.finished is not None else now) - j.started for j in p.jobs or ()
               if j.started is not None) / 60


def week(name: str, default_branch: str, provider: Provider, workflows: set[str], candidates: int,
         now: float) -> Week:
    """The week to `now` of the project `name`'s full tests (`workflows`: their names; empty: every run counts)."""
    since = now - fmt.WEEK
    stamp = datetime.fromtimestamp(since, timezone.utc).isoformat(timespec="microseconds")
    errors: list[tuple[str, str]] = []
    places = clock = landing_clock = waited = tested = failed = again = None
    try:  # the commits the lane judged this week: what it landed, and the kept candidates of its `checks` put-outs
        judged = frozenset(e.landed for e in lane_queue.entries(name, (lane_queue.LANDED,), landed_since=stamp)
                           if e.landed) | frozenset(e.candidate for e in lane_queue.entries(name, (lane_queue.OUT,))
                                                    if e.outcome == lane_mod.CHECKS and e.candidate)
    except (sqlite3.Error, OSError):
        judged = frozenset()  # the queue's own figures below say it was not read; places then go by branch alone
    try:
        runs = [p for p in provider.pipelines_where(since=since) if not workflows or p.workflow in workflows]
        window = min(since, now - install.shared().retention_days * fmt.DAY)
        done = [p for p in runs if p.state.finished]
        counted = [*control.held_jobs(name, provider, done, window),
                   *(replace(p, jobs=provider.jobs(p)) for p in runs if not p.state.finished)]
        again = control.held_attempts(name, provider, [p for p in done if p.attempt > 1], window)
        earlier = {p.id: sum(a.minutes for a in attempts) for p, attempts in again}
        groups: dict[tuple[str, str], list[Pipeline]] = {}
        for p in counted:
            groups.setdefault((p.commit, p.branch), []).append(p)
        totals = {k: [0, 0.0] for k in PLACES}
        spans: dict[bool, list[float]] = {True: [], False: []}
        waits: list[float] = []
        tested = failed = 0
        for group in groups.values():
            where = place(group[0], default_branch, judged)
            totals[where][0] += 1
            totals[where][1] += sum(_minutes(p, now) + earlier.get(p.id, 0.0) for p in group)
            if not all(p.state in (State.PASSED, State.FAILED) for p in group):
                continue  # going, or the world ended it: says nothing of how long the tests take
            starts = [p.created for p in group if p.created is not None]
            if starts:  # a test whose runs carry no start time has no span: left out, never 0
                spans[where == "landing"].append(max(p.updated or min(starts) for p in group) - min(starts))
            queued = [j.started - j.created for p in group for j in p.jobs or ()
                      if j.started is not None and j.created is not None]
            if queued:  # a test whose jobs carry no times was not measured: left out of `waited`, never 0
                waits.append(max(queued))
            if where == "landing":
                tested += 1
                failed += any(p.state is State.FAILED for p in group)
        places = tuple((k, int(n), m) for k, (n, m) in totals.items())
        clock, landing_clock, waited = figure(spans[True] + spans[False]), figure(spans[True]), figure(waits)
    except ProviderError as e:
        errors.append(("the CI system", str(e)))
    landed = yes = rounds = asked = waiting = longest = None
    try:
        out = lane_queue.entries(name, (lane_queue.LANDED,), landed_since=stamp)
        landed, yes_samples, rounds = len(out), [], 0
        for entry in out:
            run = runlog.get(entry.by) if entry.by else None
            rows = run.steps if run else []
            yes_row = next((s for s in reversed(rows) if s.person and s.result == "approved" and s.ended
                            and s.ended <= entry.landed_at), None)
            if yes_row is not None:
                yes_samples.append(_at(entry.landed_at) - _at(yes_row.ended))
            rounds += sum(1 for s in rows if s.result == "failed" and s.cause == lane_mod.CHECKS)
        yes = figure(yes_samples)
        asked = sum(1 for run in runlog.find(name, since=stamp)
                    if any(flow.asked_again(run.id, s.step) for s in run.steps
                           if s.result == "failed" and s.cause == lane_mod.CHECKS))
        now_waiting = lane_queue.entries(name, lane_queue.WAITING)
        waiting = len(now_waiting)
        longest = max((now - _at(e.queued) for e in now_waiting), default=None)
    except (sqlite3.Error, OSError) as e:
        errors.append(("the lane's queue and the run log", str(e)))
    return Week(since, now, places, clock, landing_clock, waited, tested, failed,
                None if again is None else reruns(again), landed, yes, rounds, asked, waiting, longest, candidates,
                tuple(errors))
```

The registry `ci/testnames.toml`, one `[[runner]]` per runner (`name`, `pattern`, `sample`: a failure line the
pattern must read, and the test it names, held by test 20):

```toml
# plugins/factory/sfactory/ci/testnames.toml  (new): the test runners whose failed-test lines the flaky list reads.
# Another runner is one entry: its pattern names the test in `test` (and its module in `where` when printed apart),
# and its sample is a line it must read, with the test that line names.
[[runner]]
name = "unittest"
pattern = '\b(?:FAIL|ERROR): (?P<test>\w+) \((?P<where>[\w.]+)\)'
sample = "FAIL: test_x (tests.test_lane.LaneStartsTests)"
names = "tests.test_lane.LaneStartsTests.test_x"

[[runner]]
name = "pytest"
pattern = '\bFAILED (?P<test>\S+::\S+)'
sample = "FAILED tests/test_cart.py::test_total - AssertionError"
names = "tests/test_cart.py::test_total"

[[runner]]
name = "go test"
pattern = '--- FAIL: (?P<test>\S+)'
sample = "--- FAIL: TestTotal (0.01s)"
names = "TestTotal"

[[runner]]
name = "jest"
pattern = '✕ (?P<test>[^\n(]+?)\s*(?:\(\d+ ?m?s\))?$'
sample = "  ✕ adds the quantity (12 ms)"
names = "adds the quantity"
```

One set of words serves every face (`measure.lede`, `measure.lines`, `measure.place_lines`, `measure.rerun_lines`,
`measure.window_words`, `measure.summary`); the Desk, the CLI's lines and the API's data are the same figures and the
same sentences. The count of runs is "test runs" on every face (a "test" is one test the flaky list names).

`lede(week)` is the week's one headline, which the Tests part and `factory ci status` both lead with:

| Case | The sentence |
|---|---|
| Read, something landed | "2.1 test runs per landed change this week; the aim is 1, plus 1 for each fix round. 2 landings' tests failed; 2 checks were flaky." (the last clause leaves out a zero part: "No landing's tests failed; no check was flaky.") |
| Read, nothing landed | "No change landed this week: 3 test runs, 177 job-minutes." |
| The CI system not read | "This week's test runs could not be read: <why>." |
| The lane's queue not read | "This week's landings could not be read: <why>; 23 test runs, 1,357 job-minutes." |

`lines(week, default_branch)` returns `(what, words, source)` rows in this order, each case worded so an unread figure
never reads as zero:

| What | Words when read | With nothing to measure | Not read |
|---|---|---|---|
| Test runs per landed change | "2.1 (23 test runs, 11 landed; the aim is 1, plus 1 for each fix round)" | "none landed (3 test runs)" | "not read: <why>" |
| On the clock | "median 10 min 58 s, slowest 14 min 02 s (23 test runs)" | "no test run finished" | "not read: <why>" |
| Waiting for a runner | "median 12 s, slowest 3 min 40 s (22 test runs whose jobs gave their times)" | "no test run finished" | "not read: <why>" |
| From your yes to landed | "median 41 min, slowest 3 h 10 min (11 changes)" | "none landed" | "not read: <why>" |
| Landings whose tests failed | "2 of 16 tested at landing (13%)" | "none tested at landing" | "not read: <why>" |
| Fix rounds per landed change | "0.2 (2 rounds, 11 landed)" | "none landed" | "not read: <why>" |
| Runs that reached "go on or stop" | "1" (a count; 0 is a read zero) | — | "not read: <why>" |
| Re-runs | "4: 3 flaky (2 checks), 1 the world ended (listed below)" | "none" | "not read: <why>" |
| The lane now | "2 waiting, the longest 25 min" | "none waiting" | "not read: <why>" |
| Landings an hour it can do | "at most 5.5 (1 at a time, 10 min 55 s a test run at landing)" | "not known: no test run finished at landing" | "not read: <why>" |

Durations use `fmt.duration`, shares `fmt.share`, counts `fmt.plural`; `window_words` is "since 22 Dec 14:00" in the
project's time zone (`fmt.day`). The places are their own rows: `place_lines` gives every place one shape, "Landing:
16 test runs, 944 job-minutes" and "Pull request: 0 test runs, 0 job-minutes" alike, the default branch shown by its
name ("main"); on the Desk they are a table (`Where`, `Test runs`, `Job-minutes`, and a total row). `rerun_lines`
lists the flaky checks and tests, then the world's, each "<check> · <test or 'no test named'> · flaky (or: the world
ended it) · 2 times on 2 commits". `summary(week, default_branch)`
gives the same as data: `{"since", "now", "places": [{"where", "tests", "minutes"}] | null, "tests", "landed",
"per_landed", "clock": {"n", "median", "slowest"} | null, "landing_clock", "waited", "yes_to_landed",
"tested_at_landing", "failed_at_landing", "fix_rounds", "asked_again", "reruns": [{"check", "test", "world", "times",
"commits"}] | null, "waiting", "longest_wait", "per_hour", "candidates", "errors": [{"source", "why"}]}`.

The sample week, used alike in the mockup, the CLI sample below and the Desk sample (`samples.py`): 23 test runs,
1,357 job-minutes, 11 landed (2.1 a landed change); landing 16 test runs and 944 job-minutes, test step 4 and 236, pull
request 0, main 3 and 177, elsewhere 0; 16 tested at landing, 2 failed; on the clock median 658 s, slowest 842 s; 2
fix rounds; 1 run asked "go on or stop"; re-runs 2 flaky checks (3 times) and 1 the world ended; the lane 2 waiting,
the longest 25 min; landings an hour at most 5.5.

```python
# plugins/factory/sfactory/flow.py  (new, after _cause_lines)
def asked_again(run_id: str, step: str) -> bool:
    """Whether `step`'s failures in this run reached the question whether it goes on (the same cause twice, a script's
    round with nothing else to end it, or a person's go-on), read from the causes the step kept, which outlive the
    question's own file."""
    seen: set[str] = set()
    for c in _cause_lines(run_id, step):
        key = str(c.get("cause", ""))
        if c.get("go_on") or key in seen or c.get("unbounded") and int(c.get("try") or 1) > 1:
            return True
        seen.add(key)
    return False
```

### The Tests settings

Every setting of the full tests is one form, on every face, each with its home and what changing it does
(`fulltests.SETTINGS`, `fulltests.shown`):

| Setting | Its name (from its owner) | Home | Changed by | What changing it does |
|---|---|---|---|---|
| `[ci] provider` | "Provider" (`write.WORDS`) | the code (`.factory.toml`): a pull request | `ci-settings` | The CI system that runs the full tests; rewrites the router workflow |
| `[ci] order` | "Order" | the code: a pull request | `ci-settings` | The targets they run on; rewrites the router; the CI page's live order overrides it for now |
| `[ci] gate` | "Gate" | the code: a pull request | `ci-settings` | The one check the verdict waits on; with none, every check decides |
| `[ci] pull_requests` (Part 2) | "Full tests on pull requests" | the code: a pull request | `ci-settings` | Also start them on every push to a pull request; rewrites the test workflows' triggers |
| `[landing] ask_after_failed_tests` | "Ask again after a fix of failed landing tests" (`WRITABLE_FACTS`) | live (`factory/config`): the next run | `settings-set` | Off: your yes stands after a fix of failed landing tests; on: you are asked again |
| `[landing] candidates` | "Changes the lane tests at once" | live: the lane's next pass | `settings-set` | Changes tested at once at landing |
| The re-run rule | "Re-runs before a red check counts" | fixed, shown with why | none | Red checks run again once; a job the world ended runs again once. Fixed by the once-per-cause rule (`landing.reruns` is retired); the week's re-runs name every flake it would hide |

Each setting's name is read from its one owner (`fulltests.label`): `config.WRITABLE_FACTS` for `[landing]`, and for
`[ci]` the words the CI form and `changes` already use, which `ci/write.py` lifts out of `changes` into a module table
`WORDS = {"provider": "Provider", "order": "Order", "gate": "Gate", ...}`. `fulltests` adds only what changing each
does. Test 12 asserts each shown label equals its owner's.

Two homes cannot change in one save (`settingskinds.home_of` refuses a mix: "these settings live in two places"), so
the Desk's form has a group per home, each with its own button, and the CLI and the API name the action of each row.
`provider`, `order` and `gate` are also CI's own settings (where every CI run goes, and what passes it), so the Tests
form shows them with their home and links to CI's settings form on the same page, which keeps their one control; the
live group's two fields
post to `settings-set` (`landing.ask_after_failed_tests`, `landing.candidates`), with its preview and confirm as every
settings change has. `engine/api.py` declares `TESTS_FORM = tuple(setting(s.name) for s in
factory_ci_fulltests.SETTINGS)` on the `tests` read. Every one of them is already changed by an action the Desk
offers (`ci-settings`, `settings-set`), so `engine/tests/test_every_face.py` holds them with no new action and no gap
entry. `fulltests.CHANGED_BY` names the action from the setting's home; `test_every_face.py` gains the check that
keeps it true: for each row of `fulltests.shown`, the named action is one whose `settings=` in `engine/api.py` holds
that setting.

### The Tests read on every face

```python
# engine/engine/ops.py  (new, after ci_snapshot; `ci_fulltests as factory_ci_fulltests` joins the engine.factory import)
def tests_read(settings: EngineSettings, project_id: str) -> factory_ci_fulltests.Tests:
    """The project's full tests: what they are, where they run, this week, and their settings (one read for every
    face: the API's `tests`, the CI page's Tests part)."""
    return factory_ci_fulltests.read(ci_root(settings, project_id))
```

```python
# engine/engine/api.py  (after CI_FORM)
TESTS_FORM = tuple(setting(s.name) for s in factory_ci_fulltests.SETTINGS)  # the Tests form's
```

```python
# engine/engine/api.py  (READS, after the `ci` read)
    Read("tests", "/projects/{project}/tests", "a project's full tests, one unit: what they are, where they run (at "
         "landing, always, and each step a flow places), this week's measures each with its source, and the settings "
         "that steer them with each one's home and the action that changes it",
         lambda ctx, p: factory_ci_fulltests.summary(ops.tests_read(ctx.settings, _project(ctx, p))),
         settings=TESTS_FORM),
```

`engine/engine/factory.py` imports `fulltests as ci_fulltests, measure as ci_measure` from `sfactory.ci` and names
both in `__all__`.

**The default branch's newest commit.** One sentence says it on every face: `control.tip_words(snap)` gives (the
sentence, its mark key, the mark's word or None), and `finding()`, `status_text` and the API's `ci` read (`tip`, `tip_ci`, `tip_words`) all
take it from there:

| `tip_ci` | The sentence | Mark (`sfactory/status.py`) |
|---|---|---|
| `passed` | "main's newest commit (5d1e0c2) passed its tests." | `passed` ("✓ Passed") |
| `failed` | "main's newest commit (5d1e0c2) failed its tests." | `failed` ("✕ Failed") |
| `running` | "main's newest commit (5d1e0c2) is being tested." | `running` ("▶ Running") |
| `none` | "main's newest commit (5d1e0c2) has no tests yet: the landing starts them." | `unknown` ("? Unknown") |
| `""` (not read) | "main's newest commit's tests could not be read: <why>." | `unknown` |

The mark comes after the sentence, so the state is never told by colour alone and the verb is not said twice.

**The CLI.** `factory ci status` reads `fulltests.read(root)` after the snapshot and prints `fulltests.text(tests)`
after its own lines; `--json` gives `{**control.summary(snap, now), "tests": fulltests.summary(tests)}`. A part that
could not be read prints its own "not read" words; the exit code stays the snapshot's. With the sample week:

```
main's newest commit (5d1e0c2) passed its tests.
2.1 test runs per landed change this week; the aim is 1, plus 1 for each fix round. 2 landings' tests failed; 2 checks were flaky.
The full tests are 1 workflow (CI), 14 checks; every check decides. They always run whole: no step runs a part of them.
Where they run:
    Landing · Land the changes: always, because every change lands through the lane, and only the lane's run, on the change on top of main as it is now, proves what lands; ...
    Feature delivery · Run the full tests (before Approve the merge): placed in the flow
This week (since 22 Dec 14:00):
    Test runs per landed change: 2.1 (23 test runs, 11 landed; the aim is 1, plus 1 for each fix round)  [the CI system's runs; the lane's queue]
    On the clock: median 10 min 58 s, slowest 14 min 02 s (23 test runs)  [the CI system's runs and jobs]
    ...
    Landing: 16 test runs, 944 job-minutes
    Test step: 4 test runs, 236 job-minutes
    Pull request: 0 test runs, 0 job-minutes
    main: 3 test runs, 177 job-minutes
    Elsewhere: 0 test runs, 0 job-minutes
    CI / engine / shard (3) · tests.test_lane.LaneStartsTests.test_x · flaky · 2 times on 2 commits
Settings:
    Provider ([ci] provider): github-actions; in the code (.factory.toml): a pull request; change with `factory engine do ci-settings`. The CI system that runs the full tests. Changing it rewrites the router workflow.
    Re-runs before a red check counts: once; fixed. Red checks run again once on the same commit. A job the world ended runs again once. Fixed: The once-per-cause rule ...
```

**The Desk.** `ci_project_page` takes `tests: Reading[Tests] | None` and renders `tests_part` after the finding, before
"Where CI runs" (the server's CI route reads `ops.tests_read` through the same reading keeper as the snapshot, and the
sample passes one). `tests_part` leads with the decision and then its parts, all from the design system (`part`,
`lede`, `table`/`Col`, `mark`, `info`, `ui_form.field`, `form_grid`), no page-local style:

0. **The lede**: `lede(measure.lede(week))`, the week's headline (runs per landed change against the aim, the failed
   landings, the flaky checks; or the nothing-landed or not-read sentence).
1. **"The full tests"**: `lede(unit.sentence())`; a `table` of the workflows (`Workflow`, `File` with `phone=False`)
   and, folded in `details`, the checks.
2. **"Where they run"**: a `table` with `Flow`, `Step`, `Before` (`phone=False`) and `Why`: the landing row's `Why`
   is the plain word "Always, because" and the reason (no state mark: it is not a test result); a placed row's is
   "placed in the flow", and `Step` links to the flow's page. With no lane: the sentence "No flow lands changes here:
   the full tests run only where a flow places them". Its `info` names the three gestures of "Where the full tests
   run, and how to move them".
3. **"This week"**: a `table` (`Measure`, `This week`, `From` with `phone=False`) of `measure.lines`; a `table` of
   the places (`Where`, `Test runs` num, `Job-minutes` num, and a total row); then the heading "Re-runs this week:
   flaky checks (failed, then passed on the same commit) and jobs the world ended" over the re-runs `table`
   (`Check`, `Test`, `Kind` as `mark("failed", "Flaky")` or `mark("cancelled", "The world ended it")`, `Times` num,
   `Commits` num with `phone=False`), or "No check was run again this week". A not-read figure's cell is
   `mark("unknown", "Not read")` and the reason, never a number.
4. **"Settings"**: one `form_grid` per home. Live: the two `[landing]` fields (a select "Off: your yes stands" /
   "On: ask again", a number for candidates), each with its home and what it does as its help, posting to
   `/act/settings-set`. In the code: `provider`, `order` and `gate` as values with their help and a link "Change
   them in CI's settings below" (`#settings`) when the page has CI's settings form, else where to add `[ci]`
   (built so: a link to an anchor the page lacks fails `test_desk_links`). The re-run rule as a fact with its `fixed` reason.

`finding()` ends with the tip's sentence and mark from `control.tip_words` in place of "The latest run on main".

**The flow's page.** `ops.flow_view` sets `FlowView.full_tests` (a new field, default "") to
`fulltests.flow_sentence(project, fulltests.places(project), process)` on the project it already loads; `flow_body`
opens with `lede(e(view.full_tests))` when it is not empty. The sentence names steps as the page shows them, with no
markup: "The full tests run at landing on every change; this flow also runs them at "Run the full tests", before
"Approve the merge"."

### Proven: the conformance suite, and FamilyOffice

`tests/ci_contract.py` `StartContract` is the contract every CI system's `start` passes, written once and run against
each (as `SourceContract` holds the endings' sources). A subclass gives a fresh provider and four hooks:

```python
# tests/ci_contract.py  (new; the whole module)
"""The contract every CI system's `Provider.start` keeps (sfactory/ci/providers.py), run against each: the stand-in
CI system (`FakeProvider`, tests/test_ci.py) and GitHub Actions over real git. A new CI system subclasses it."""

from __future__ import annotations

import unittest

from sfactory.ci.providers import Provider, ProviderError, StartRefused


class StartContract:
    """Mixed into a unittest.TestCase. The subclass makes the CI system and says what it has run."""

    def provider(self) -> Provider:
        raise NotImplementedError

    def commit(self) -> str:
        """A new commit the CI system has never run."""
        raise NotImplementedError

    def runs(self, commit: str) -> int:
        """How many runs of the full tests the CI system holds on `commit`."""
        raise NotImplementedError

    def finish(self, commit: str) -> None:
        """Give `commit` a finished run of the full tests (a result), started by nothing the factory did."""
        raise NotImplementedError

    def refuse(self, name: str) -> None:
        """Make the CI system refuse, for good, a start under `name`."""
        raise NotImplementedError

    def unreachable(self) -> None:
        """Make the CI system impossible to reach."""
        raise NotImplementedError

    def test_a_commit_is_started_once_under_one_name(self) -> None:
        tc: unittest.TestCase = self  # type: ignore[assignment]
        ci, sha = self.provider(), self.commit()
        tc.assertTrue(ci.start(sha, "12"))
        tc.assertEqual(self.runs(sha), 1)
        tc.assertFalse(ci.start(sha, "12"))
        tc.assertEqual(self.runs(sha), 1)

    def test_a_commit_with_a_result_is_never_started(self) -> None:
        tc: unittest.TestCase = self  # type: ignore[assignment]
        ci, sha = self.provider(), self.commit()
        self.finish(sha)
        tc.assertFalse(ci.start(sha, "13"))
        tc.assertFalse(ci.start(sha, "pr-13"))
        tc.assertEqual(self.runs(sha), 1)

    def test_refused_for_good_and_not_reachable_are_told_apart(self) -> None:
        tc: unittest.TestCase = self  # type: ignore[assignment]
        ci = self.provider()
        self.refuse("locked")
        with tc.assertRaises(StartRefused):
            ci.start(self.commit(), "locked")
        self.unreachable()
        sha = self.commit()
        with tc.assertRaises(ProviderError) as said:
            ci.start(sha, "14")
        tc.assertNotIsInstance(said.exception, StartRefused)
        tc.assertIn(sha[:12], str(said.exception))

    def test_start_takes_a_commit_and_a_name_and_nothing_that_selects_a_part(self) -> None:
        tc: unittest.TestCase = self  # type: ignore[assignment]
        tc.assertEqual(list(inspect.signature(type(self.provider()).start).parameters), ["self", "commit", "name"])
```

`import inspect` joins the module's imports.

`tests/test_ci.py` runs it twice:

- **`FakeStartContract(StartContract, unittest.TestCase)`**, the stand-in CI system: `FakeProvider` with the
  `full_tests`, `start` and `attempts` above; `runs` counts its recorded runs on the commit; `finish` adds a finished
  `Pipeline` on it; `refuse` and `unreachable` set what it raises.
- **`GitHubStartContract(StartContract, unittest.TestCase)`**: `GitHubActions` over a bare origin and a clone (real
  git, in a temporary directory), its `gh` calls answered by the existing fake runner. A `post-receive` hook on the
  origin records a run for every pushed `lane/*` ref in a file, which the fake runner serves as
  `actions/runs?head_sha=` (the workflow a lane push starts in the clone's `.github/workflows/ci.yml`); `finish`
  writes a finished run there; `refuse` installs a `pre-receive` hook that rejects `lane/locked`; `unreachable`
  points `origin` at a path that does not exist while the runs read still answers (no runs), so `start` reaches the
  push and the push itself fails: the case that tells a remote it could not reach from the forge's refusal on
  GitHub's real path. Two GitHub-only cases beside it:
  - **the runs read fails** (the fake runner answers it with a "could not resolve host"-style error): `ProviderError`,
    not `StartRefused`, with the sha named;
  - **a push's run not visible yet**: the hook records nothing on the first push (as GitHub shows a push's run some
    seconds later); `start` twice under the same name pushes once, the second push finds the branch at the commit
    and starts nothing, both return True, and when the hook's run is then written `runs(sha) == 1`.

**FamilyOffice**, the second real project the design is checked against (its `.factory.toml` and
`.github/workflows/`, read for this design), and what differs there:

| What | This repository | FamilyOffice | What the design does there |
|---|---|---|---|
| Where the tests run (`[ci] order`) | `["hosted"]` | `["pool", "hosted"]`: its own self-hosted pool first, label `familyoffice-ci` | Nothing changes: `start` pushes `lane/<n>`, the router picks the pool, and the week's "waiting for a runner" shows the pool's queue |
| The gate (`[ci] gate`) | none: every check decides | `CI OK` | The unit's sentence names it; `judge` waits on it, as today; a project with no CI and a gate reads "can never pass" |
| The full tests' workflows | `ci.yml` ("CI"), on push `[main, 'lane/**']`, which calls the router and the suite | Four workflows, every one calling the router (`router_problems` wants every job's runner from it): `test.yml` ("Tests", push `[main, 'lane/**']`), `skills-docs.yml` (a `pull_request` docs check), `ci-retry.yml` (`workflow_run`, whose checks land on main's newest commit) and `skills.yml` (`workflow_call` only) | Only "Tests" is the full tests: it is the one a lane push starts. `skills-docs`, `ci-retry` and `skills` are never started, counted or rewritten (Part 2), although they call the router |
| Docs-only changes | none skipped | `test.yml` `paths-ignore` (docs, `*.md`), mirrored by `[merge] docs_only` | The lane reads a docs-only change with no checks as passed (new here), as the checks step does |
| Re-runs | the factory's once | its own `ci-retry.yml` re-runs a failed or timed-out "Tests" run once (`run_attempt <= 1`), before the factory's | The flaky list counts every re-run the CI system records, whoever asked for it (`attempt` is the CI system's), so FamilyOffice's own retry is counted and named too; the Tests part says "Re-runs" from the CI system's attempts, not from the factory's asks |
| `[landing]` | none set | none set | The defaults in code: `candidates = 1`, `ask_after_failed_tests = false` |
| Triggers (Part 2) | `ci.yml`: `pull_request` and push `[main, 'lane/**']` | `test.yml`: push `[main, 'lane/**']` with `paths-ignore: &docs-only`, `pull_request` with `*docs-only`, `workflow_dispatch` | Part 2 rewrites only the push branch list and drops `pull_request`, keeps the anchor where it is defined, `paths-ignore` and `workflow_dispatch`; see design-part-2.md |

`tests/test_ci_fulltests.py` holds the FamilyOffice shape as a fixture, in its real form: four workflows that all call
the router ("Tests" on push `[main, 'lane/**']` with `paths-ignore`, a `pull_request`-only docs workflow, a
`workflow_run` retry, a `workflow_call`-only one), and checks that the unit is "Tests" alone and that the places and
the measures read it as the table says.

### This repository's own workflows

The build runs `PYTHONPATH=plugins/factory python3 -m sfactory ci init`, which rewrites
`.github/workflows/factory-ci-suite.yml`'s plan step from `render_suite()`. `.github/workflows/ci.yml` is not touched:
its triggers are Part 2's. This repository's `.factory.toml` and the config branch get no new key (see Constraints).

## Principles

- principles.reuse: Reuses the lane's `lane/<n>` branches and its push of a built candidate, `CI_HEADS` events, the
  generated suite workflow, the `ci-checks` block (renamed, not a new block), the `landed` → `build` route, the
  `unasked` step with its `yes.md` and `preapproved`, the engine's once-per-cause rule, the live flow change (draft,
  `draft-publish`, `flow.change`, `live_problems`) for moving the tests, the block-field floors beside `needs_after`,
  catalog roles, the generic `settings-set` and `ci-settings` actions for the Tests form, `held_jobs`' memory for the
  attempts, and the lane's queue and the run log as the measures' sources. Weighed and left: a new action to place
  the tests (the draft already does it), a new store for the measures (every figure derives from held records), a
  `[landing] reruns` key again (retired for the once-per-cause rule). New: `Provider.full_tests`, `start`,
  `attempts`, `StartRefused` (the port had no way to name, start or look back at the tests), `fulltests` and
  `measure` (no owner of the unit or its figures existed), `BaseCi.untested`, `unasked.fixed`,
  `lane.failure_cause`, `checks.without_checks` (the step and the lane read a commit with no checks one way),
  `flow.asked_again`, `needs_before`/`needs_elsewhere`, the runner registry `testnames.toml`.
- principles.a-flow: Where the tests run is a step a flow places (role `ci`, or the lane's step of role `lands` in the
  landing flow), moved by the live flow change, which is itself a flow run (`flow.change` → `flow-apply`). The
  delivery flows drop theirs as data. Whether a fix asks again is a `[landing]` setting read by the `unasked` step.
  No engine code names a flow or a step: `places` and `fixed` read roles and outcome words. No person changes state
  by hand: the rollout is two changes, and Part 2 refuses itself while a run waits on a branch.
- principles.generic: The unit is whatever the CI system names (`Provider.full_tests`; on GitHub Actions the
  workflows a lane push starts, the one fact only they have), the start is per CI system, and `StartContract` holds
  every one of them; a project with no CI, one whose CI runs in a system with no port, or one with tests the factory
  does not know reads correctly. The floors name roles, so a project's own blocks meet them. The test runners the
  flaky list reads are data (`testnames.toml`). Nothing names this repository; FamilyOffice (its own pool first, a
  named gate, four router callers of which only one is the full tests, its own retry workflow, docs paths skipped)
  is checked against the same code in a fixture of its real shape.
- principles.root-cause: The tests ran three times because three triggers started them and the factory's own start
  lived inline in the lane. Part 1 gives the tests one owner and one starter that never starts a tested commit; Part 2
  generates the triggers from that owner, so `factory ci check` fails a workflow that starts them elsewhere. The
  endless fix loop's root cause is a cause key that changed every round; a `checks` put-out now declares the log,
  its commits named by role. A flake hidden by the one re-run is now counted and named, not guessed.
- principles.simple: Each part traces to the ask or to a lettered request of the principal's return (A to G). One
  block renamed, no new block, no new action, no new store; the lane stays one step. Batching and per-file test keys
  are left out (the measure showed the latter saves nothing).
- principles.prior-art: bors-ng and GitLab merge trains (test the staged merge, fast-forward, never retest main),
  GitHub merge queue (`merge_group`: pull-request runs optional), Zuul (a gate failure goes back to its author), and
  flaky-test detection in Buildkite Test Analytics and Datadog CI Visibility (failed then passed on the same commit).
  What was taken and left is in Technical Design, "Prior art".
- principles.scales: Places, settings, re-runs and measures are lists with a row each, any number of flows,
  workflows, checks and runs; the measures page their runs (`pipelines_where` pages) and hold finished jobs and
  attempts, so a week costs calls only for what is new. `fixed` counts any number of rounds.
- principles.a-setting: `[landing] ask_after_failed_tests` (default false, the principal's decision) has its default
  in code and is changed through `settings-set`; `[landing] candidates`, `[ci] provider` and `order` keep their homes
  and actions; Part 2's `[ci] pull_requests` defaults false in code. All are in the one Tests form on every face with
  their home and effect, held by `engine/tests/test_every_face.py`. The re-run rule is shown as fixed, with why. The
  week is a calendar fact the principal named, not a setting.
- principles.one-owner: What the full tests are: `fulltests.of` over `Provider.full_tests`. How a commit gets tested
  and that it is tested once: `Provider.start`. Publishing a candidate: the lane. The verdict on a commit:
  `merge.checks.judge` on `commit_checks`. Where they run: `fulltests.places` over the flows in force. Each figure:
  `measure.week`, and each figure's words: `measure.lede` and `measure.lines`. Which commit the landing judged: the
  lane's queue. How a commit with no checks reads: `checks.without_checks`. Git's refusal words: `gitrepo.refused`.
  The tip's sentence: `control.tip_words`. Each setting's name: its owner (`WRITABLE_FACTS`, `write.WORDS`). The fix
  rule: implement-feature's skill, which the other skill and the blocks only point to.
- principles.one-pattern: The Tests part is `part`, `lede`, `table`/`Col`, `mark`, `info`, `details` and
  `ui_form.field`/`form_grid` from the design system; the flow page's line is a `lede`. No page-local markup or style.
- principles.decision-first: The Tests part and `factory ci status` lead with the week's headline (`measure.lede`:
  runs per landed change against the aim, the failed landings, the flaky checks), then what the full tests are, where
  they run, the figures and the settings; the flaky list names what to fix. The merge question's `shows` says first
  that the tests run at landing and a failure goes back to the build.
- principles.no-magic-values: When to test is an event (a flow reaches its test step, the lane builds a candidate).
  Whether to start is the CI system's record of the commit. A waiting step wakes on the end event for that commit,
  with no timer. The loop ends on the once-per-cause rule. The figures are derived from records; the lane's capacity
  from the measured median and `[landing] candidates`. The one chosen span is the week the principal named
  (`fmt.WEEK`); the attempts are held for the existing record window (`retention_days`).
- principles.code-over-agent: The only agent change is the build's judgment, in its skill: find the code's fault from
  the log, and decide whether a test is wrong against the design. Code does everything else: the unit, the starts,
  the places and their floors, the measures, which round it is, the route, whether the yes stands, the loop's end.
  No flow gains an agent step. A start the CI system refuses for good never goes to an agent: the step ends
  `refused`, which the shipped flows route to the run's end, and the lane holds.

## Constraints & Verification

- **Hold while building.** The engine that runs this task is main's. Set no new key in this repository's
  `.factory.toml` or on the config branch. The new key has its default in code (`[landing] ask_after_failed_tests =
  false`), so main's engine reads every file this change touches. Do not rename `factory:ci-checks`'s id or its
  `outcomes` (projects' flows and `upgrade`/`skills-review` name them). Do not touch `.github/workflows/ci.yml`'s
  triggers: they are Part 2's, and this run's own checks step waits on its pull request's run. Build nothing of
  [design-part-2.md](design-part-2.md).
- **Names.** `Provider.full_tests`, `start`, `attempts`, `StartRefused`; `gitrepo.REFUSED`, `refused`;
  `github.NAME_LINE`, `LANE_PROBE`, `workflow_name`; `model.Attempt`; `write.WORDS`; `fulltests.FullTests` (with
  `outside`), `of`, `tip_checks`, `Place` (with `before_name`), `places`, `shown_name`, `lands`, `flow_sentence`,
  `Setting`, `label`, `SETTINGS`, `RERUNS`, `CHANGED_BY`, `Shown`, `shown`, `Tests`, `read`, `summary`, `text`,
  `LANDS`, `CI`, `ALWAYS`; `measure.PLACES`, `RUNNERS`, `runners`, `Figure`, `figure`, `Rerun`, `Week`, `place`,
  `failed_tests`, `reruns`, `week`, `lede`, `lines`, `place_lines`, `rerun_lines`, `window_words`, `summary`;
  `control.held_attempts`, `ATTEMPTS`, `tip_words`; `checks.STEP_NAME`, `REFUSED_WORD`, `without_checks`;
  `lane.CHECKS`, `OUTCOMES`, `REFUSED`, `SHA_WORD`, `failure_cause`, `Lane.start`, `configured`, `refused`,
  `publish_and_start`; `BaseCi.untested`; `unasked.fixed`;
  `sdlc.Block.needs_before`, `needs_elsewhere`, `_names`, `flow_steps`, `_role_of`, `_gist`, `elsewhere_problems`;
  `flow.asked_again`; `ops.tests_read`, `FlowView.full_tests`; `api.TESTS_FORM`, the read `tests`; the role `lands`;
  `Snapshot.tip`, `tip_ci`.
- **Imports.** `ci/fulltests.py` imports `control`, `measure`, `write`, `providers`, `model`, `..sdlc`, `..config`,
  `..confighome`, `..engine`, and `..merge.github`/`..merge.model` inside `tip_checks`; `ci/measure.py` imports
  `control`, `model`, `providers`, `..flow`, `..runlog`, `..events.LANE_HEADS`, `..merge.lane`, `..merge.queue`,
  `..merge.checks.STEP_NAME`, `..merge.model`, and `tomllib` for its registry. `control` imports neither (no cycle).
  `ci/github.py` imports `merge.gitrepo` and `events.LANE_HEADS` inside `start`, and `merge.decide.glob_regex` inside
  `full_tests` (as `branch_problems` does). `merge/lane.py` imports `gitrepo` and `ProviderError`/`StartRefused` from
  `..ci.providers`; `merge/checks.py` imports `StartRefused`. `merge/unasked.py` imports `lane`. The engine reaches
  them through `engine/engine/factory.py` only.
- **Errors.**
  - A `start` the CI system could not be reached for raises `ProviderError`: the checks step says it and exits 75
    (run again); the lane's pass says "the world could not be read" and exits 75.
  - A `start` refused for good (a protected ref, no permission), or a publishing push of a built candidate the forge
    refused for good (`gitrepo.refused`, the one reading of git's words), raises `StartRefused`: the checks step ends
    with the outcome `refused` and "the full tests could not be started on <sha>, because the CI system refused:
    <why>", which the shipped flows route to the run's end, never to the build; the lane records it on the entry
    (`outcome` `refused`, the words as its reason), holds (exit 0, so the word owed to runs whose changes landed
    earlier in the pass is still sent), and tries that start again first on each pass until it goes through. A start
    of the tip's tests that fails, refused or not, is said on the lane's pass, and the queue goes on.
  - `[ci] gate` named with no CI configured: the step fails with "can never pass"; the lane holds with the same words
    (`without_checks`), a fact of the project, not of the change.
  - `landing.ask_after_failed_tests` that is not true or false fails config validation with the key named, and the
    landing kind refuses it with "is true or false".
  - `fulltests.read` on a project whose settings cannot be read raises `config_mod.ConfigError`, which each face says
    as it says any read's error. The CI system unread: the unit's sentence says so, and every CI figure of the week
    is None with the reason in `errors`. The lane's queue or the run log unread (`sqlite3.Error`, `OSError`): their
    figures are None with the reason. The flows unread: `places` is empty and `Tests.error` says why, never "no
    lane".
  - Nothing landed: the lede says "No change landed this week: 3 test runs, 177 job-minutes." and the ratio
    "none landed (3 test runs)", never a zero ratio. No test run finished: "no test run finished", never "0 s".
  - `sdlc check` and the live flow change: the two floors' words above.
- **Do not:**
  - start the tests anywhere but through `Provider.start` (the lane's publishing push of a built candidate is not a
    start: `start` follows it), and give no caller an input that selects a part of the full tests;
  - read git's refusal words anywhere but `gitrepo.refused`, or a commit with no checks anywhere but
    `checks.without_checks`;
  - send a refused start to an agent step;
  - add a read of a commit's checks whose only use is deciding whether to start it (the port's rule), or a store
    for a figure;
  - change any workflow's triggers (Part 2's);
  - give `fixed`, `places` or any measure a step id or a flow id;
  - put `against` in a `checks` put-out's facts;
  - add a sleep or a timer to any wait;
  - restate the "When the tests failed" rule anywhere but implement-feature's skill;
  - bring back `landing.reruns`.
- **Evals.** The new case `implement-feature-failed-tests-fixes-code-is-done` and the changed
  `report-reads-its-inputs-is-done` run with a real agent in the flow's own `evals` step (the `evals` tier), whose
  result `tiers.md` the merge report reads; the build checks their shape only (`tests/test_evals.py`).
- **Tests run in this build:** only those named in Testing Approach, by name.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `FakeStartContract` (the four `StartContract` cases) | `tests/test_ci.py`, `tests/ci_contract.py` | unit | The stand-in CI system: a commit started once under one name (True, one run; again False, one run); a commit with a result never started under any name; a refusal raises `StartRefused`, an unreachable system `ProviderError` that is not one and names the sha; `start`'s parameters are exactly `commit` and `name` |
| 2 | `GitHubStartContract` (the same four cases) | `tests/test_ci.py`, `tests/ci_contract.py` | integration | `GitHubActions` over a bare origin and a clone (real git), the runs served by the fake runner from what the origin's `post-receive` hook recorded; `pre-receive` rejects `lane/locked`; unreachable: `origin` at a missing path while the runs read still answers, so the push itself fails and is told apart from the forge's refusal |
| 3 | `GitHubStartTest` (three cases) | `tests/test_ci.py` | integration | A commit only on origin's other branch is fetched, then pushed, and one that cannot be fetched raises `ProviderError` naming the sha, not `StartRefused`. The runs read failing raises `ProviderError` with the sha. A push's run not visible yet: `start` twice under one name pushes once, both return True, and once the hook's run is written `runs(sha) == 1` |
| 4 | `FullTestsGitHubTest.test_only_workflows_a_lane_push_starts_are_the_full_tests` | `tests/test_ci.py` | unit | Files with a router caller "CI" on push `[main, 'lane/**']`, a router-calling `pull_request` docs workflow, a router-calling `workflow_run` retry, a `workflow_call`-only one, a workflow on a push with no branch filter, a CodeQL `pull_request` workflow, the router itself, and a lane-pushed caller with no `name:`: `full_tests` gives ("CI", its path) and (the path, the path), nothing else |
| 5 | `AttemptsTest.test_each_earlier_attempt_with_its_jobs_minutes_and_log` | `tests/test_ci.py` | unit | A run on attempt 3: the fake runner answers attempts 1 (`failure`, one failed job, a log) and 2 (`cancelled`); `attempts` gives both in order with the failed job names and the minutes worked out by hand from the jobs' times, the log for 1 only |
| 6 | `HeldAttemptsTest.test_asked_once_then_held_and_pruned_with_the_window` | `tests/test_ci.py` | unit | A provider stub counting `attempts` calls: two reads ask once; a run older than `since` is dropped from the memory |
| 7 | `PipelineTest.test_usual_times_come_from_a_passing_run_on_any_branch` | `tests/test_ci.py` | unit | `control.pipeline`'s usual times come from a passing run of the same workflow on `lane/3`, with no run on main |
| 8 | `SuiteRunTest.test_the_plan_reads_the_last_successful_run_wherever_it_ran` | `tests/test_ci_suites.py` | unit | `render_suite()` has `gh run list --workflow "$file" --status success` with no `--branch`, and no `BRANCH:` env |
| 9 | `UnitTest.test_each_case_reads_in_words` | `tests/test_ci_fulltests.py` | unit | `of` with a stub provider: the usual (workflows, checks from the newest finished run, every check decides), a gate, not configured (with and without a gate: "can never pass"), not configured with checks on the default branch's newest commit ("a system the factory has no port for", naming them), configured with no workflow a lane push starts, the provider failing ("could not be read", `configured` None) |
| 10 | `PlacesTest.test_the_landing_first_always_and_each_placed_step` | `tests/test_ci_fulltests.py` | unit | `places(shipped_project())`: the landing flow's `land` step first with `always`, and none in feature-delivery; a `make_project` fixture whose feature-delivery places `factory:ci-checks` before `approve-merge` lists it with `before == "approve-merge"`; found by role, not by name (a fixture block with another id and role `ci` is listed) |
| 11 | `PlacesTest.test_flow_sentence_for_the_landing_a_placing_flow_a_leaving_flow_and_others` | `tests/test_ci_fulltests.py` | unit | The four sentences, naming steps as the flow's page shows them ("Run the full tests", before "Approve the merge") with no backtick or markup, and "" for a flow that neither lands nor tests |
| 12 | `SettingsTest.test_every_setting_has_a_home_a_value_and_its_action` | `tests/test_ci_fulltests.py` | unit | `shown(cfg)` on a fixture config: `ci.provider`, `ci.order` and `ci.gate` in the code with `ci-settings`, `landing.*` live with `settings-set`, the values as set, the re-run rule fixed with its reason and no action; every `SETTINGS` name is a declared setting (`config.declared()`); each shown label equals its owner's (`config.WRITABLE_FACTS[name].label`, `write.WORDS[key]`); each `does` and `fixed` starts with a capital and ends with a full stop |
| 13 | `ReadTest.test_summary_and_text_carry_every_part` | `tests/test_ci_fulltests.py` | unit | `read` on a fixture project with a stub provider and a fixed `now`: `summary` has the lede, unit, places, week and settings, nulls where unread; `text`'s first line is the lede, the landing row says "always, because", every place has one shape ("0 test runs, 0 job-minutes"); flows that cannot be read give `places_error` and no "no flow lands" line |
| 14 | `FamilyOfficeShapeTest.test_its_tests_its_gate_its_pool_and_its_own_retry` | `tests/test_ci_fulltests.py` | unit | A fixture in FamilyOffice's real shape: four workflows that all call the router ("Tests" on push `[main, 'lane/**']` with `paths-ignore`, a docs-only `pull_request` workflow, a `workflow_run` retry, a `workflow_call`-only one); gate `CI OK`; order pool first: the unit is "Tests" alone with the gate; a re-run its retry made is counted as the CI system recorded it; no other workflow's runs are counted |
| 15 | `WeekTest.test_tests_and_job_minutes_by_place` | `tests/test_ci_measure.py` | unit | A stub provider's week, with its own `FACTORY_ENGINE_STATE`: runs on `lane/3`, `lane/pr-4`, `lane/main`, a pull request, main, elsewhere, one commit with two workflows (one test), one run still going with a job started 120 s before `now`, a job with `started` None, a re-run with an earlier attempt of 4 minutes, a CodeQL run (not counted), and a head current with main tested once on its pull request's run whose commit a landed entry names (counted at landing). Each place's test runs and minutes worked out by hand |
| 16 | `WeekTest.test_clock_and_runner_wait` | `tests/test_ci_measure.py` | unit | Median and slowest of the finished tests' spans and of their longest job waits, by hand; a going test and a cancelled one are left out; a finished test whose jobs have no `created` is left out of `waited` (its `n` does not count it), never 0; a pipeline with `created` None leaves its span out and the week is still read; none finished gives `Figure(0)` |
| 17 | `WeekTest.test_yes_to_landed_fix_rounds_and_asked_again` | `tests/test_ci_measure.py` | unit | A temporary `FACTORY_STATE` with lane entries landed in the week (and one before), their runs in the run log with a person's yes, `checks` put-outs and kept causes (one with the same cause twice): the yes-to-landed figure, the rounds and the asked count by hand; an entry queued by hand (no run) is left out of the yes figure |
| 18 | `WeekTest.test_landings_whose_tests_failed_and_the_lane` | `tests/test_ci_measure.py` | unit | Tests at landing passed, failed, and passed after a re-run: tested and failed by hand; waiting entries and the longest wait from `queued`; `per_hour` = candidates × 3600 ÷ the landing median, by hand, and None with no landing test |
| 19 | `RerunsTest.test_the_flaky_list_by_check_and_test` | `tests/test_ci_measure.py` | unit | A run that failed then passed (flaky, named by check and by the test its log names), one red again on its re-run (not listed), one cancelled then passed (the world's), two commits with the same flaky test (times 2, commits 2) |
| 20 | `FailedTestsTest.test_each_registry_entry_reads_its_sample` | `tests/test_ci_measure.py` | unit | Every `[[runner]]` of `ci/testnames.toml`: its `sample`, bare and with GitHub's `<job>\t<step>\t` prefix, gives (job, its `names`) once; a log naming none gives () |
| 21 | `WeekTest.test_unread_is_never_zero` | `tests/test_ci_measure.py` | unit | The provider raising: places, clock, waited, tested, failed and reruns None and `errors` names the CI system; the queue unreadable: landed, yes, rounds, asked, waiting None; `lines` says "not read: …" in each, and no line holds "0" for an unread figure; nothing landed: `per_landed()` None and "none landed"; `lede` gives each of its four sentences word for word |
| 22 | `LaneStartsTests.test_a_built_candidate_is_published_and_started` | `tests/test_lane.py` | unit | A built candidate: the git fake records the one publishing push to `lane/7` and no other push, `start` is called once with (candidate, "7"), and the entry is testing |
| 23 | `LaneStartsTests.test_a_head_current_with_main_is_started_and_lands_on_its_result` | `tests/test_lane.py` | unit | Candidate == head: `start` is called with (head, pr); the stub returns False when the head has a run, and with checks passed the change lands on them; the git fake records no push at all |
| 24 | `LaneStartsTests.test_an_untested_newest_commit_on_main_is_started_and_does_not_hold` | `tests/test_lane.py` | unit | `base_ci` gives `untested`: start is called with (sha, "main"), the lane holds nothing, and `pending` names it as work. A start that raises `ProviderError` there is said and the queue's first change still lands |
| 25 | `LaneStartsTests.test_start_failures` | `tests/test_lane.py` | unit | A `start` that raises `ProviderError` on a candidate gives exit 75 and the message. One that raises `StartRefused` records it on the entry (`outcome` `refused`) and the pass holds with exit 0; a second pass, still refused, keeps the hold; a pass after the refusal is lifted starts it and clears the record. A pass that lands #5 and is then refused on #6 exits 0 and still sends #5's word (`owed`). A built candidate whose publishing push the forge refuses for good is a hold, not 75. A TESTING entry whose candidate has no checks has `start` called and waits |
| 26 | `LaneStartsTests.test_a_commit_with_no_checks_reads_as_the_step_reads_it` | `tests/test_lane.py` | unit | Through `without_checks`: a candidate with no checks whose pull request's files are all docs-only lands; with no CI configured it lands; with no CI and a gate the lane holds with "can never pass"; otherwise it waits and is started |
| 27 | `LaneStartsTests.test_landed_deletes_its_lane_branches` | `tests/test_lane.py` | unit | A landed head candidate has `lane/<pr>` and `lane/pr-<pr>` deleted; one already gone is no error |
| 28 | `LaneStartsTests.test_failed_tests_give_the_log_as_cause_and_no_base` | `tests/test_lane.py` | unit | A `checks` put-out read by `landing` gives facts `{}` and `failure_cause(entry)` as cause. A `conflict` gives `against` and no cause |
| 29 | `TheYesAfterAFix` (three cases) | `tests/test_lane.py` | unit | Yes, then a `checks` put-out, then a build: `decide` returns the reason, whatever files changed; with `ask_after_failed_tests=True` it asks; a `rules` put-out or a person's later "changes" asks |
| 30 | `TheSameFailureAgain.test_two_landings_failing_on_the_same_tests_share_one_cause` | `tests/test_lane.py` | unit | Through the real path: `Lane.judge` with a RED built candidate after its one re-run calls `put_out`, twice, on two bases, with a log in `Provider.failed_logs`' form that names the built candidate's sha; read with `queue.entries`, each OUT entry keeps its candidate, and the two `flow.cause_key("change", failure_cause(e))` are equal, the masked text shown; different failing tests: not equal |
| 31 | `LandedCliTest.test_a_checks_put_out_writes_its_cause` | `tests/test_lane.py` | unit | `merge.cli` `landed` with `FACTORY_RESULT` set on an OUT entry with outcome `checks`: `outcome: checks`, `facts: {}`, `cause` equal to `failure_cause(entry)` |
| 32 | `ChecksStartTests` (four cases) | `tests/test_merge.py` | unit | `check_once` with no checks: `start` is called with the head and it waits (said "started", or "already run" when `start` returns False); `ProviderError` → 75; `StartRefused` → exit 1 with the outcome `refused`, "could not be started … because the CI system refused", and `failed_on` not called; no CI configured passes, and with a gate fails "can never pass" (through `without_checks`); checks on the commit from any branch pass the step |
| 33 | `ChecksCliTest.test_the_step_starts_under_its_name_and_waits_on_the_commit` | `tests/test_merge.py` | unit | `merge.cli` `checks` with a head with no checks: `start` is called with `(head, "pr-<pr>")`, and the result's wait match is exactly `{"commit": commit_of(head)}` |
| 34 | `BaseCiTest` new cases | `tests/test_merge.py` | unit | Newest with no checks and an older one passed: `untested` = newest, red False; newest running: `untested` ""; newest with none and an older one red: red True with `untested`; newest passed: `untested` "" |
| 35 | `ReleasesCiTest.test_a_landed_candidate_reads_passed_with_no_run_on_main` | `tests/test_merge.py` | unit | Check runs for the candidate sha that ran on `lane/7` and none on main: `releases.ci(root, sha, policy) == "passed"` |
| 36 | `TheShippedFlow.test_no_test_step_before_the_merge_question_and_landing_on_the_yes` | `tests/test_delivery_flow.py` | unit | feature-delivery, quick-change and design-to-main (resolved) have no step of role `ci`; `queue` and `landed` require `approve-merge: approved`; `landed` exits `checks` → `build`; `approve-merge`'s `shows` names the landing and the setting |
| 37 | `FixRoundWalk.test_a_failed_landing_fix_passes_the_merge_question_on_the_earlier_yes` | `tests/test_flow.py` | unit | The shipped feature-delivery walked with step results faked: yes, `landed` failed `checks`, a build round, `unasked` keeps `yes.md`: `approve-merge` passes with `auto` and no person asked, and `queue` runs |
| 38 | `DeclaredCauseTest` (two cases) | `tests/test_flow.py` | unit | A step failing twice with the same declared cause asks continue or stop, never an approval; `asked_again` is True after it, False after one failure, True after a go-on |
| 39 | updated cases | `tests/test_report_steps.py`, `tests/test_flow.py`, `tests/test_script_outcomes.py`, `tests/test_suite_flows.py` | unit | `report-merge` inputs without `checks`; the walk after revise and the checkout case without `checks`; no `checks → sync` case for feature-delivery and quick-change; `CALLERS` without them; `upgrade` and `skills-review` route `refused` to `end` |
| 40 | `KindTest` bool and landing cases | `tests/test_settings_kinds.py` | unit | A section kind with a bool field takes "true"/"false" and refuses "1" and "yes"; the landing kind writes `ask_after_failed_tests = true`; `config.load` of a `.factory.toml` with `ask_after_failed_tests = 1` fails naming `landing.ask_after_failed_tests` |
| 41 | `test_a_pull_requests_events_carry_its_head_commit_and_wake_a_wait_on_it` | `tests/test_pr_events.py` | unit | `pr.conflicted` and `pr.merged` data have `commit`; a commit wait wakes on its own pull request's event and not another's; a wait recorded as `{"branch": ...}` still wakes on a CI run's end for that branch |
| 42 | `PlacementFloorsTest` (three cases) | `tests/test_sdlc.py` | unit | A fixture flow with `factory:ci-checks` before any step of role `opens_pr`: `landing_problems` names it with the role and the catalog's words; `live_problems` refuses it as "floor broken". A project whose flows queue changes and place no step of role `lands`: `elsewhere_problems` names the queue step and the role, and `live_problems` refuses it; a fixture block of another id with role `lands` placed in a flow meets the floor, and `fulltests.lands` reads it. `sdlc.check` on the two fixture projects lists each warning with its words. The step placed after `open-pr` and before `approve-merge`, with `on_fail` back to `build`: no problem. `_names` takes one name or a list; a `needs_before` naming no catalog role is a load problem |
| 43 | `test_a_placed_test_step_is_read_by_the_next_run` | `engine/tests/test_config_live.py` | integration | On the config-branch fixture: `ops.add_to_draft` (insert `factory:ci-checks` after `open-pr`) and `ops.publish_draft`; a run started after reads a flow with the step and `fulltests.places` lists it; then `op=move` and `op=remove` published: the next run follows each (the in-flight case is Part 2's) |
| 44 | `CiRenderTest` new cases | `engine/tests/test_ci_desk.py` | unit | The finding's tip sentence and mark for each `tip_ci` word and "" (not read), as `control.tip_words`' table (failed → "✕ Failed", running → "▶ Running"), the mark after the sentence. `tests_part` leads with `measure.lede` (each of its four sentences); the unit's sentence and workflows; the places table with "Always, because" as a plain word (no state mark) and a placed row linking to its flow; the week's table, places ("Test runs") and the re-runs under their heading, flaky as "✕ Failed"-keyed "Flaky" and the world's as "Cancelled"-keyed, worked by hand; the not-read cells say "Not read" and never a number; nothing landed; the two settings groups (live fields posting to `settings-set`, `provider`, `order` and `gate` linking to `#settings`, the re-run rule fixed). The flow page opens with its `full_tests` sentence, no backtick |
| 45 | `implement-feature-failed-tests-fixes-code-is-done` | `plugins/factory/evals/...` | evals | A real agent given the failing log fixes `shop/cart.py` (uses `qty`) and leaves `tests/test_cart.py`'s assertion word for word, then returns done |
| 46 | `report-reads-its-inputs-is-done` | `plugins/factory/evals/...` | evals | The merge report, given looks, evals, review and diff (no checks), makes its page in its folder and says the full tests run at landing (`tests-at-landing.md`) |
| 47 | `HeldJobsTest.test_a_rerun_is_held_by_its_attempt` | `tests/test_ci.py` | unit | A run read finished at attempt 1 and then, re-run, at attempt 2 (the same id): the second read asks the CI system again and gets attempt 2's jobs; a record kept under the run id alone is not served. In the week (test 15's fixture) it is counted once with each attempt's own minutes |
| 48 | `TipTest` (three cases) | `tests/test_ci.py` | unit | `control.snapshot` with a stub provider gives `tip` and `tip_ci` for passed, failed, running, none and a read that fails (""); `tip_words` gives each sentence and mark of its table; `summary()` carries `tip`, `tip_ci` and the words; `status_text` says each, the unread one in words and never as passed |
| 49 | `CiStatusCliTest.test_text_ends_with_the_tests_read_and_json_carries_it` | `tests/test_ci.py` | unit | `factory ci status` on a fixture project with stub reads: the text ends with `fulltests.text` (its first line the lede); `--json` has `tests` with `null` for an unread figure and never 0 |
| 50 | `EveryFaceTest` new cases | `engine/tests/test_every_face.py` | unit | For each row of `fulltests.shown`, the named action is one whose `settings=` in `engine/api.py` holds that setting; the `tests` read returns `fulltests.summary(ops.tests_read(...))` for a fixture project |

Fixtures to reuse: `tests/test_lane.py`'s forge stub (its `base_ci`, `commit_checks`, `files`), its queue in a
temporary `FACTORY_STATE`, and its run-log records (as in `TheYesAfterARepair`); `tests/test_merge.py`'s fake forge,
`POLICY` and the `base_ci` fake runner; `tests/test_ci.py`'s `FakeProvider`, `FakeGh` and fake runner;
`tests/shipped.py` `shipped_project()` and `tests/test_flow.py` `make_project` for the flows; `tests/test_flow.py`'s
`preapproved`/`if_kept` fixtures; `engine/tests/test_config_live.py`'s config-branch fixture;
`engine/desk/samples.py`'s `ci_snapshot()` and its new Tests sample for the Desk cases. Every `WeekTest`,
`RerunsTest`, `ReadTest`, `HeldJobsTest` and `TipTest` sets its own `FACTORY_ENGINE_STATE` (as `tests/test_ci.py`
`ControlTest.setUp` does), so the CI memory `held_jobs` and `held_attempts` write, keyed by project and run, is never
shared between tests. No test sleeps: every time is an injected `now`, and the wait cases assert the returned match.

## Looks

```toml
[[look]]
id = "ci-tests"
page = "/sample/ci"
widths = [1280, 390]
schemes = ["light", "dark"]
```

The sample's Tests part (`samples.py`) holds a week with every figure read, the places with one placed step, the
re-runs and both settings groups; the unread and nothing-landed cases are held by test 44 and shown in the mockup.

## Implementation Checklist

1. [x] Modify `plugins/factory/sfactory/settingskinds.py`: `_section` reads a bool field as true or false, before the whole numbers; name `ask_after_failed_tests` in the landing kind's docstring line.
2. [x] Modify `plugins/factory/sfactory/config.py`: add `Landing.ask_after_failed_tests` (bool, false), its validation and its `WRITABLE_FACTS` entry with the label "Ask again after a fix of failed landing tests".
3. [x] Modify `plugins/factory/sfactory/merge/gitrepo.py`: add `REFUSED` and `refused(words)`.
4. [x] Modify `plugins/factory/sfactory/ci/write.py`: lift the key words out of `changes` into the module table `WORDS`, and have `changes` read it.
5. [x] Modify `plugins/factory/sfactory/ci/model.py`: add `Attempt`, and the `Snapshot` fields `tip` and `tip_ci`.
6. [x] Modify `plugins/factory/sfactory/ci/providers.py`: add `StartRefused` and the abstract `full_tests`, `start` and `attempts`.
7. [x] Modify `plugins/factory/sfactory/ci/github.py`: add `NAME_LINE`, `LANE_PROBE`, `workflow_name`, `GitHubActions.full_tests` (the workflows a lane push starts), `start` (reading refusals through `gitrepo.refused`), `attempts` and `_attempt_log`; the plan step that reads timings from any branch.
8. [x] Modify `plugins/factory/sfactory/merge/model.py`: add `BaseCi.untested`.
9. [x] Modify `plugins/factory/sfactory/merge/github.py`: `base_ci` sets `untested`.
10. [x] Modify `plugins/factory/sfactory/events.py`: `_pr_data` carries `commit`, and `_pr_of` carries `headRefOid`; `LANE_HEADS`'s comment says the full tests start there.
11. [x] Modify `plugins/factory/sfactory/merge/checks.py`: add `STEP_NAME`, `REFUSED_WORD` and `without_checks`; the new `read` (no files) and `check_once` (`start` returns whether it started; a refusal ends with `refused`), and the module docstring.
12. [x] Modify `plugins/factory/sfactory/merge/lane.py`: add `CHECKS`, `OUTCOMES`, `REFUSED`, `SHA_WORD`, `failure_cause`, `Lane.start`, `Lane.configured`, `Lane.refused` and `Lane.publish_and_start`; update `run`'s excepts, `turn` (a refused entry tried again first, held while refused; the untested tip started), `prepare`, `judge` (`without_checks`, NONE started, a refusal held), `put_out` (keeps a `checks` put-out's candidate), `landed`'s branch deletes, `pending` and `landing`'s cause; update the module docstring's checks lines.
13. [x] Modify `plugins/factory/sfactory/merge/unasked.py`: add `fixed` and the new `decide`, and the docstring's third rule.
14. [x] Modify `plugins/factory/sfactory/merge/cli.py`: `checks` gets `start` under `STEP_NAME` and waits on the commit; `landed` writes `cause`; `lane` gets `start` and `configured`; `ci_configured` also reads checks on the default branch's newest commit.
15. [x] Modify `plugins/factory/sfactory/flow.py`: add `asked_again`.
16. [x] Modify `plugins/factory/sdlc/catalog.toml`: add the role `lands`.
17. [x] Modify `plugins/factory/sfactory/sdlc.py`: add `Block.needs_before` and `needs_elsewhere` (roles), `_names` in place of `_needs_after` (and its parse, with the load problem for a name that is no catalog role), `flow_steps`, `_role_of`, `_gist`, the new `landing_problems` and `elsewhere_problems`; `live_problems` refuses and `check` warns of the latter.
18. [x] Modify `plugins/factory/sfactory/ci/control.py`: key `held_jobs` by run and attempt; add `ATTEMPTS`, `held_attempts` and `tip_words`; read the tip and its tests in `snapshot`; read usual times from any branch in `pipeline`; add `tip`, `tip_ci` and the tip's words to `summary`.
19. [x] Create `plugins/factory/sfactory/ci/testnames.toml` with the four runners, each with its pattern, sample and the test it names.
20. [x] Create `plugins/factory/sfactory/ci/measure.py` as shown, with `lede`, `lines`, `place_lines`, `rerun_lines`, `window_words` and `summary` as their tables say.
21. [x] Create `plugins/factory/sfactory/ci/fulltests.py` as shown.
22. [x] Modify `plugins/factory/sfactory/ci/cli.py`: `status_text` prints the tip's sentence from `tip_words`; `status` prints `fulltests.text` and `--json` carries `tests`.
23. [x] Modify `plugins/factory/sdlc/blocks/ci-checks.toml`: the new `name`, `does` (without the retired key's words, with the `refused` ending), `needs_before = ["opens_pr"]` and `refused` in `outcomes`.
24. [x] Modify `plugins/factory/sdlc/blocks/lane.toml`: `role = "lands"` and the new `does` (without the retired key's words).
25. [x] Modify `plugins/factory/sdlc/blocks/queue.toml`: `needs_elsewhere = ["lands"]`.
26. [x] Modify `plugins/factory/sdlc/blocks/landed.toml`: `does` says a `checks` put-out goes to the build, which follows implement-feature's "When the tests failed", and that the log is the step's cause.
27. [x] Modify `plugins/factory/sdlc/blocks/unasked.toml`: add the third rule to `does` and `landing.ask_after_failed_tests` to `reads`.
28. [x] Modify `plugins/factory/sdlc/blocks/implement-feature.toml`: add `does` and update the comment.
29. [x] Modify `plugins/factory/sdlc/blocks/quick-change.toml`: extend `does` and update the comment.
30. [x] Modify `plugins/factory/sdlc/flows/feature-delivery.json`: delete `checks`; update `open-pr`, `report-merge`, `approve-merge`, `queue`, `landed` and the description as shown.
31. [x] Modify `plugins/factory/sdlc/flows/quick-change.json`: delete `checks`; update `open-pr`, `approve-merge`, `queue`, `landed` and the description.
32. [x] Modify `plugins/factory/sdlc/flows/design-to-main.json`: delete the `checks` patch and the report's `checks` input; update the words.
33. [x] Modify `plugins/factory/sdlc/processes/upgrade.json`: its `checks` step's `exits` gain `"refused": "end"`.
34. [x] Modify `plugins/factory/sdlc/processes/skills-review.json`: its `checks` step's `exits` gain `"refused": "end"`.
35. [x] Modify `plugins/factory/skills/implement-feature/SKILL.md`: the re-entry sentence and the new section "When the tests failed".
36. [x] Modify `plugins/factory/skills/quick-change/SKILL.md`: its failed-checks sentence ends at the pointer to implement-feature's section.
37. [x] Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/case.yaml`.
38. [x] Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/scaffold.sh`.
39. [x] Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/prompt.md`.
40. [x] Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/result-done.md`.
41. [x] Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/code-fixed.md`.
42. [x] Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/assertion-kept.md`.
43. [x] Modify `plugins/factory/evals/report-reads-its-inputs-is-done/prompt.md`: the merge report's inputs as they become (looks, evals, review, diff) and its new instruction.
44. [x] Create `plugins/factory/evals/report-reads-its-inputs-is-done/graders/tests-at-landing.md`: the page says the full tests run at landing, never that they passed or did not run.
45. [x] Modify `engine/engine/factory.py`: import `ci_fulltests` and `ci_measure` and name them in `__all__`.
46. [x] Modify `engine/engine/ops.py`: add `tests_read`; add `FlowView.full_tests` and set it in `flow_view`.
47. [x] Modify `engine/engine/api.py`: add `TESTS_FORM` and the read `tests`.
48. [x] Modify `engine/engine/desk/ci_pages.py`: `finding`'s tip sentence and mark from `tip_words`; `ci_project_page` takes `tests` and renders `tests_part`, led by `measure.lede`, with its four sub-parts and every unread and empty case.
49. [x] Modify `engine/engine/desk/pages.py`: `flow_body` opens with `view.full_tests`.
50. [x] Modify `engine/engine/desk/server.py`: the project CI route reads `ops.tests_read` through the reading keeper and passes it to `ci_project_page`.
51. [x] Modify `engine/engine/desk/samples.py`: `ci_snapshot()` gets `tip` and `tip_ci="passed"`; a Tests sample (the unit "CI" with 14 checks, the landing place and one placed step, and the sample week of "The week's measures"; both settings groups) passed to the CI sample page.
52. [x] Modify `.github/workflows/factory-ci-suite.yml`: run `PYTHONPATH=plugins/factory python3 -m sfactory ci init`, which rewrites it from `render_suite()` and touches no workflow's triggers (`factory ci check` passes).
53. [x] Modify `docs/factory-ci.md`: add the section "The full tests": what they are (the workflows a lane push starts), where they run and how to move them (the gestures table), the week's measures with each source, the runner registry, the Tests settings, the conformance suite, what a commit merged by hand reads as, and a CI with no port; and say that the generated triggers are Part 2's.
54. [x] Modify `docs/factory-toml.md`: add `ask_after_failed_tests` to the `[landing]` section and the homes table; name the Tests form under `[ci]` and `[landing]`.
55. [x] Modify `docs/factory-sdlc.md`: the `factory:ci-checks` row ("Run the full tests", its `refused` ending), the block fields `needs_before` and `needs_elsewhere` (roles), the delivery-flow paragraph and the review-then-CI sentence.
56. [x] Modify `docs/designs/merge-gate.md`: the merge question no longer waits for the checks; the full tests run at landing.
57. [x] Modify `docs/designs/delivery-flow.md`: the delivery flow's steps without `checks`.
58. [x] Create `tests/ci_contract.py` with `StartContract`.
59. [x] Modify `tests/test_ci.py`: `FakeProvider` gains `full_tests`, `start` and `attempts`; add tests 1–7 and 47–49.
60. [x] Modify `tests/test_ci_suites.py`: add test 8.
61. [x] Create `tests/test_ci_fulltests.py` with tests 9–14.
62. [x] Create `tests/test_ci_measure.py` with tests 15–21.
63. [x] Modify `tests/test_lane.py`: add tests 22–31; give the forge stub's `base_ci` an `untested` field and a `files` answer, and its git fake a record of pushes.
64. [x] Modify `tests/test_merge.py`: add tests 32–35, and update the `read` call at its old signature and the fakes' `commit_checks`.
65. [x] Modify `tests/test_delivery_flow.py`: add test 36, and remove the assertions that named `checks`.
66. [x] Modify `tests/test_flow.py`: add tests 37–38; the revise walk and the `step_needs_checkout` case without `checks`.
67. [x] Modify `tests/test_report_steps.py`: `report-merge`'s inputs without `checks` (test 39).
68. [x] Modify `tests/test_script_outcomes.py`: no `checks → sync` case for feature-delivery and quick-change (test 39).
69. [x] Modify `tests/test_suite_flows.py`: `CALLERS` without feature-delivery and quick-change, and `refused → end` on upgrade and skills-review (test 39).
70. [x] Modify `tests/test_settings_kinds.py`: add test 40.
71. [x] Modify `tests/test_pr_events.py`: add test 41, and rewrite the conflict test with distinct heads and a commit match.
72. [x] Modify `tests/test_sdlc.py`: add test 42, and rename `_needs_after` to `_names` in its existing case.
73. [x] Modify `engine/tests/test_config_live.py`: add test 43.
74. [x] Modify `engine/tests/test_ci_desk.py`: add test 44.
75. [x] Modify `engine/tests/test_every_face.py`: add test 50.
76. [x] Run the tests named in Testing Approach (`python3 -m unittest tests.test_ci tests.test_ci_suites tests.test_ci_fulltests tests.test_ci_measure tests.test_lane tests.test_merge tests.test_delivery_flow tests.test_report_steps tests.test_flow tests.test_script_outcomes tests.test_suite_flows tests.test_settings_kinds tests.test_pr_events tests.test_sdlc tests.test_confighome tests.test_evals`, and `(cd engine && python -m unittest tests.test_ci_desk tests.test_config_live tests.test_every_face)` with `(cd engine && python -m mypy engine)`), then `factory ci check`, `factory sdlc check` and skillcheck, and fix what they report.

## Acceptance Criteria

- [x] `ci/fulltests.py` `of()` is the one owner of what a project's full tests are (the workflows `Provider.full_tests` names, their checks, the gate), and every case reads in words: the usual, a gate, no CI configured, CI in a system with no port, no workflow a lane push starts, not read; on GitHub Actions the full tests are exactly the workflows a lane push starts, never another router caller (tests 4, 9, 14).
- [x] No caller of `Provider.start` takes or passes an input that selects a part of the full tests; the lane and `check_once` always start all of them: `start`'s parameters are exactly `commit` and `name`, and the lane's and the step's fakes record no push to `lane/` but the lane's publishing push of a built candidate (tests 1, 2, 22, 23).
- [x] `Provider.start` is the only code that starts the full tests, and starts nothing on a commit with a run of them; on the stand-in CI system and on GitHub Actions it passes `StartContract`: one start per commit and name, never a commit with a result, `StartRefused` told apart from `ProviderError` (tests 1, 2, 3).
- [x] The lane (`Lane.prepare`, `Lane.turn`, `Lane.judge`) and `merge/checks.py` `check_once` start through `start`; the lane's push of a built candidate stays as its publishing; a commit with no checks is read by `checks.without_checks` in both, so a docs-only change, and a change in a project with no CI, lands, and a gate with no CI holds the lane (tests 22–26, 32).
- [x] The shard plan in `factory-ci-suite.yml` reads the last successful run with no branch filter, and `control.pipeline`'s usual times come from any branch (tests 7, 8).
- [x] `feature-delivery.json`, `quick-change.json` and `design-to-main.json` have no step of role `ci`; `queue` and `landed` require `approve-merge: approved`; their words say the full tests run at landing and name `[landing] ask_after_failed_tests` (test 36).
- [x] `factory:ci-checks` is named "Run the full tests", needs an earlier step of role `opens_pr`, starts the tests under `pr-<number>` on a head with none and waits on `{"commit": <head>}` (tests 32, 33, 42).
- [x] A start the CI system refuses for good, or a publishing push the forge refuses for good (`gitrepo.refused`), never goes to an agent: the step ends `refused`, which `upgrade` and `skills-review` route to `end`; the lane records it on the entry, holds with exit 0 across passes (still sending the word owed to changes it landed) and clears it when a start goes through (tests 25, 32, 39).
- [x] A change put out for failed tests goes to the build with the log, and after the fix lands with no person asked on the earlier yes; with `[landing] ask_after_failed_tests = true` the person is asked (tests 29, 37).
- [x] The same tests failing again at landing share one cause key, `landed` writes it as the declared cause, and the engine asks continue or stop and never an approval (tests 30, 31, 38).
- [x] `fulltests.places` lists the step of role `lands` first, always, with why, and every step of role `ci` in the flows in force with the step after it; the CI page, the flow's page (`FlowView.full_tests`, in the step names the page shows), `factory ci status` and the API's `tests` read show it (tests 10, 11, 13, 44, 49, 50).
- [x] A "Run the full tests" step placed, moved or taken out with `draft-add` and `draft-publish` is read by the next run and by `places` (test 43); a run in flight following it at its next step boundary is #695's own proof, for every step.
- [x] `sdlc.live_problems` refuses "Run the full tests" with no step of role `opens_pr` before it and a project whose flows queue changes with no step of role `lands`, each with its words and why; `factory sdlc check` warns of both; a placement before the merge question passes (test 42).
- [x] `ci/measure.py` `week()` derives every figure of the ask's D (runs per landed change and job-minutes by place; the clock and runner wait; yes to landed; landings whose tests failed, fix rounds, go-on-or-stop runs; the flaky list by check and test and the world's re-runs; the lane's waiting, longest wait and landings an hour) from the CI port's runs, jobs (held by run and attempt) and attempts, the lane's queue (which also says which commits the landing judged) and the run log, each worked out by hand in a test; a sample with no time is left out, never 0 (tests 15–20, 47).
- [x] An unread figure is None in `Week` and `summary`, and "not read: <why>" in `lines`, the CLI, the API and the Desk, never 0; nothing landed and not read each have one sentence, `measure.lede`, which the Tests part and `factory ci status` lead with (tests 21, 44, 49).
- [x] The only record held anew is a finished run's earlier attempts, in the existing CI memory (`held_attempts`), pruned with the record window (test 6).
- [x] Every setting of the full tests (`[ci] provider`, `order`, `gate`; `[landing] ask_after_failed_tests`, `candidates`; the re-run rule as fixed, with why) is in `fulltests.SETTINGS`/`RERUNS` with its home, value, effect and changing action, its name read from its owner, shown in the Tests form of the CI page, `factory ci status` and the API's `tests` read (`settings=TESTS_FORM`), each named action holds its setting, and `engine/tests/test_every_face.py` passes (tests 12, 13, 44, 50).
- [x] A section kind reads every bool field as true or false, the landing kind writes `ask_after_failed_tests`, and `config.load` refuses one that is not true or false (test 40).
- [x] main's newest commit's tests have one sentence and mark for each of passed, failed, running, none and not read (`control.tip_words`), the same in the finding, `factory ci status` and the API's `ci` read (tests 44, 48).
- [x] `BaseCi.untested` names an untested newest default-branch commit; the lane starts it under the default branch's name without holding; `pending` reports it (tests 24, 34).
- [x] The releases, the lane and the deploy read main's newest commit as passed after a landing with no run on main (test 35).
- [x] A run held at a `factory:ci-checks` step on a branch match when this lands still wakes (test 41).
- [x] `implement-feature/SKILL.md` has "When the tests failed" with the rules of point 4; `quick-change/SKILL.md` and the three blocks point to it; the eval cases pass `tests/test_evals.py`'s shape rules and run with a real agent in the flow's `evals` step (tests 45, 46).
- [ ] The CI project page's Tests part reads at desk and phone width in both schemes, with no sideways scroll (look:ci-tests).
- [x] FamilyOffice's real shape (its own pool first, the gate `CI OK`, four router callers of which only "Tests" is started by a lane push, a docs-only workflow and its own retry) reads as "What differs there" says (test 14).

## Open Questions

- [x] Is the whole designed before building? Yes: Part 1 is this file; Part 2 (the generated triggers, `[ci]
  pull_requests`) is designed whole in [design-part-2.md](design-part-2.md) with its files, setting, tests and
  checklist, built second because this task's own run waits on its pull request's tests. It waits for no open run
  of a project to wait on a branch's CI (`control.branch_waits`), and lists `891` in its `blocked_by`.
- [x] How is Part 2 filed? The principal: as its own task, blocked by 891 only, whose design is
  [design-part-2.md](design-part-2.md); the principal files it, the build does not.
- [x] A run in flight moving to a new placement at its next step boundary. The principal: that is #695's own proof,
  for every step; Part 2 keeps only its own guard (`control.branch_waits`), and neither its blockers nor its tests
  name #695, so the saving waits for no other task. Done in the build: #695 and the case taken out of
  design-part-2.md.
- [x] Placing "Run the full tests" after `queue` (it tests the head again, which the lane does not land as it is).
  Recommended: allow it and let the week's "test step" row show the cost, because nothing breaks and a refusal would
  be a rule about one flow's order.
- [x] A project that runs a test runner the registry does not hold: it gets check-level rows only until an entry is
  added to `ci/testnames.toml` by a pull request. Recommended: keep the registry the factory's for now, because no
  project yet runs another runner, and a project-side extension would be a settings key this repository's engine
  cannot read while this task is built.
- [x] A flaky test the list names twice in a week: file a fix task for it? Recommended: yes, as a follow-up task that
  reads `measure.reruns` (the practice `testing.no-flaky`: fix or quarantine with an owner), because this task
  measures and names them and a filing rule is its own decision.
- [x] The every-project CI page: a "Runs per landed change" column? Recommended: no, leave it to the project page's
  Tests part, because each project's week costs its own CI reads and the ask names the project page.
- [ ] Should the landing flow's test be its own step (split the lane into build, test and land steps)? Recommended:
  no. The lane's step calls the same CI-port `start` the block runs, because splitting would break the train of
  `[landing] candidates` and put the re-run rules in two steps.
- [ ] A change merged by hand while its run waits at the merge question was detected by the `checks` step (`merged` →
  queue), which is now gone. Recommended: accept. The person still answers the question, and `factory pr queue`
  records a merged pull request as landed (`Lane.enter`).
- [ ] Conflicts were found before the merge question by the `checks` step. Recommended: accept that the lane finds
  them at landing. The run goes to `sync`, and `ask_after_repair = "beyond"` keeps the yes when the resolution stays
  within the conflicting lines.
- [ ] After a yes, a `checks` put-out followed by a `conflict` put-out asks the person (`fixed` holds only when every
  put-out since the yes was for the tests). Recommended: keep it conservative; a mixed round is rare, and the
  existing conflict rule judges it.
- [ ] How should a commit merged by hand have its tests started? Recommended: by the landing flow's next pass (a
  change queued, a rollout's end, or the hourly net). The alternative is a new `pr.merged` trigger, which would start
  a landing run on every landing.
- [x] Where does a pull request's head get tested when a flow places the test step earlier? Under `lane/pr-<pr>`
  (`checks.STEP_NAME`): one prefix, one trigger, a name the measure tells apart, and the lane reuses the result when
  the head is current with main, since a commit's checks are its own.
- [x] The re-run rule as a setting? No: `landing.reruns` was retired for the once-per-cause rule; it is shown as fixed
  with why, and the flaky list makes every hidden flake seen.
- [x] The measures' window is the last seven days, "this week" in the principal's words: a calendar fact, not a
  setting.
- [x] The principal's answers at approval: placing the step after the queue is allowed and the measure shows it; an
  unknown runner gets the flaky list by check only; a flaky test seen twice files no task here (a follow-up); no
  runs-per-landed-change column on the every-project page; the three carried over are kept.
- [x] Test groups (task 899): the build adds no refusal, check or type that forbids a later input naming groups.
  `Provider.start` and `full_tests` say in their docstrings, and `FullTests` where the unit is defined, that naming
  groups later is an added argument whose default is all. So `StartContract`'s signature case holds `commit` and
  `name` first and lets any further parameter have a default, rather than "exactly `commit` and `name`" as the
  acceptance line words it.
- [ ] `implement-feature.toml` gets no `does` (item 28 asks for one): `tests/test_sdlc.py`
  (`BlockDescriptionsAreTheSkills`, `test_every_stage_has_a_block_that_names_only_its_skill`) holds that a skill
  block's description is its skill's own. Recommended: keep it so; the skill's "When the tests failed" section says
  the rule, and the block's comment points to it. Item 28 is ticked with that.
- [ ] `ci/model.py` `Snapshot` has a third new field, `tip_error`, beside `tip` and `tip_ci`: the "not read: <why>"
  sentence of `tip_words` needs the reason the tip was not read. Recommended: keep, because otherwise the why is lost.
- [ ] `merge/gitrepo.py` `refused` leaves out git's words for a commit missing from the local clone ("bad object",
  "unpacker error", "does not match any"): those are not the forge refusing, and `start` fetches and pushes again.
  Recommended: keep, because otherwise a missing commit is held as refused for good.
- [ ] `plugins/factory/evals/report-reads-its-inputs-is-done/scaffold.sh` changed too (not in the Files table): the
  merge report's new inputs had to exist for the case to run. The grader `tests-at-landing.md` asks that the page says
  the tests run at landing; a regex grader cannot prove the absence of "passed", so that half rests on the rubric's
  words. Recommended: accept.
- [ ] The same case's `graders/page-and-finding.md` changed too (not in the Files table, build round 5, sent back by
  the `evals` step): it looked for `abc123`, the commit the old `checks` input named; with no checks input the page
  has no reason to name a commit, so it now looks for a fact from any of the new inputs (the review's commit, the
  looks' 390 width, the review's nit). `tests-at-landing.md` had used `(?is)`, which the eval runner's JavaScript
  regex refuses; it now gives `flags: i` and `[\s\S]` as the other graders do. Recommended: accept.
- [ ] Sample figures: `fmt.duration` writes "10 min" where the design's sample text has "10 min 58 s", and `fmt.share`
  rounds to "12%" where it has "13%". The tests hold what the one formatter writes. Recommended: keep the formatter.
- [ ] `engine/engine/readings.py` keeps the `ci.tests` reading on the CI snapshot's reader, with `week.since` and
  `week.now` as clock fields so the reading's version does not change on every tick. Recommended: keep.
- [ ] Two test files the Files table does not list held the old `checks` step of the delivery flows and had to change
  with them: `tests/test_step_waits.py` (the CI-waiting step is now the landing flow's `land`, and the delivery flows
  have none) and `engine/tests/test_scenarios.py` (the shipped quick change walked without `checks`; the red case is put
  out at landing, goes to the build with the log and lands with its yes kept; the case of a `checks` step hearing a
  conflict while it waits is gone with the step, its conflict now found by the lane, as the lane's conflict case shows).
  Recommended: accept, because they test the flows this task changes.
- [ ] The review's bar (build round 2) asked for changes beyond the design's code; each is recorded here with what was
  built. (1) The CI port gains three methods beside `start`: `started_as(run)` (the name a run was started under,
  which `measure.place` reads instead of `lane/` prefixes), `forget(name)` (drops what a start left, called by the lane
  when a change lands, is put out or is closed, and for the default branch's name once its newest commit has checks,
  and by "Run the full tests" on a merged or closed pull request), and `full_tests_rule()` (the advice in the "none
  known" sentence, carried as `FullTests.rule`). `StartContract` holds the first two. (2) "CI runs here" is one function,
  `fulltests.runs_here(provider, forge, branch)`, which `merge/cli.ci_configured` and `fulltests.of` both call;
  `fulltests.tip_checks` is gone. (3) The lane reads the default branch's untested newest commit through
  `without_checks` (`lane.untested`; `BaseCi.untested_files`, read by `GitHubForge.commit_files`), and `pending` takes
  the policy and `configured`. `control.tip_of` reads it the same way, and `tip_ci` gains `docs-only` and `no-ci`. (4)
  `[landing] unasked` no longer asks for green checks on the head (the landing's run guards what lands). (5) The
  measure keeps the tests a log names, not the log (`Attempt.tests`), reads the runner registry once, names a unittest
  test by its whole id as Python 3.11+ prints it, measures "from your yes" only from the approval the change was
  queued on, and returns `Line` rows with their read state. (6) `fulltests.always(default_branch)` replaces `ALWAYS`,
  `Setting.choices` carries a setting's choice words, and `window_words` takes the zone. Recommended: keep all six.
- [ ] The review's bar (build round 3) asked for three more: (1) `GitHubForge.commit_files` reads every page of a
  commit's files (`--paginate --slurp`), as `files` reads a pull request's. (2) The one rule names its reason:
  `checks.Reading` gains `why` (`checks.DOCS_ONLY`, `checks.NO_CI`, set by `without_checks`), `lane.untested_reading`
  returns the step's reading of the base's untested newest commit (`untested` and `control.tip_of` both read it), and
  `tip_of` no longer tests docs-only itself. (3) `control.tip_words` gives (the sentence, its mark key, the mark's word
  or None) in place of (the sentence, its mark key): a docs-only newest commit is marked "» No tests needed", never
  "✓ Passed", and its sentence no longer names `[merge] docs_only`. Recommended: keep all three.
- [ ] The person's changes at the merge question (build round 7) asked for three more: (1) The Tests read is bounded
  and resumes: `control.Round`, one round of `[at_once] remote` calls for the finished runs not held, shared by
  `held_jobs` and `held_attempts` and asked side by side (`atonce.run`), plus the runs still going; each answer is held
  as it comes (`control._hold`); an entry an earlier engine held by the run alone serves a run on its first attempt;
  until every run of the week is read, `Week.pending` (runs read, runs in the week) leaves the CI system's figures None
  and every face says "N of M runs read so far" (`measure.lede`, `lines`, `summary["pending"]`); `control.pipeline`'s
  usual times read the same way. (2) The landing's pass is the net that forgets what `start` left under a pull request
  that is no longer open: `Provider.names_left()` (GitHub Actions: the `lane/*` branches, `PlainGit.heads`),
  `lane.sweep`, `lane.pr_of`, `lane.ended_names`; `Lane.run` sweeps once a pass and `pending` counts such names as work,
  so the hourly look runs it; `StartContract` holds it. (3) `engine/tests/test_flow_engine.py` `ConflictWaitTest`, a
  file the Files table does not list, waits as the step now records its wait (`{"waits": {"commit": …}}`), its event
  carries `commit`, and another pull request's differs by commit. Recommended: keep all three.
- [ ] The review's bar (build round 8) asked for five more: (1) A drop the CI system refuses is never said done:
  `gitrepo.Git.delete` returns why not (as `push` does), `ci.providers.ForgetRefused` is a refusal for good,
  `GitHubActions.forget` raises it or a ProviderError, and `lane.forget_one` (used by `drop` and `sweep`) says it and
  keeps it in the lane's record (`queue.refused_drops`, a table beside `holds`; `refuse_drop`), which every face
  shows (`ops.landing`'s `refused_drops` for the API and the Desk's lane part, "Not dropped", in
  `engine/engine/{ops,api}.py`, `desk/line_pages.py` and its sample; `factory pr queued`, "NOT DROPPED"); `pending` counts a refused name as no work, and a
  pass that drops it, or finds it gone, lets the record go. A refusal is not a hold: a stray branch never stops a
  landing. (2) A read's round is counted in calls: `Round.take(costs)`, `Provider.attempts_calls` (GitHub:
  `ATTEMPT_CALLS` per earlier attempt), a run dearer than a round read by a round of its own. (3) `gh.py` `api_all` is
  the one pager, with the pages side by side when the answer gives `total_count`, each item once (`gh.once`), and the
  list read again in order when it changed meanwhile; `GitHubActions._where` calls it and its own pager is gone. (4)
  `Week.why(CI_SOURCE)` takes the read-so-far words from `pending`, which is no longer kept in `errors`. (5) Tests for
  the net's failures and for a cold pipeline view. Recommended: keep all five.
