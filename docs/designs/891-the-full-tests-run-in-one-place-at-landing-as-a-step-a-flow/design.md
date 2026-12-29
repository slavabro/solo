# #891: The full tests run in one place, at landing, as a step a flow places: nothing else starts them, and a failed landing is fixed and goes on without the person

**Design:** drafting

## Description

Today the full tests run three times for one change: on every push to its pull request (95 runs, 5,564 job-minutes in
three days), on the lane's candidate (16 runs, 937 job-minutes) and again on main after it lands (43 runs, 2,460
job-minutes, every one a commit that had already passed). Only the lane's run proves what lands. After this change, the
CI port has one way to start the full tests on a commit, used by the lane on its candidate and by the "Run the full
tests" block wherever a flow places it. The shipped delivery flows ask the merge question without waiting for
tests. A change whose tests fail at landing goes back to the build with the log and lands its fix on the person's
earlier yes. The CI page, the API and `factory ci status` show how many runs each landed change cost this week, and
where they ran.

This change lands in two parts, so the engine that runs it never waits on tests nobody starts (see "Rollout"). This
task (a) builds the CI port's start, the lane and the step that use it, the flows, the fix rule and the measure, and
leaves every project's workflow triggers as they are. The follow-up task (b), blocked by this one, generates the
triggers so the full tests start only where a flow starts them (`factory ci init`, `[ci] pull_requests`, this
repository's `ci.yml`). Its decided shape is in "Left to the follow-up task: the generated triggers".

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/ci/providers.py` | Modify | The CI port gains `start(commit, name)`: the one way the factory starts the full tests on a commit, and `StartRefused`, a refusal a retry will not change |
| 2 | `plugins/factory/sfactory/ci/github.py` | Modify | GitHub Actions starts the tests by pushing the commit to `lane/<name>` (nothing new when the branch is already at it), and tells a refusal (a protected ref, no permission) from a failure to reach the forge. The shard plan reads the last successful run's timings from any branch |
| 3 | `plugins/factory/sfactory/ci/model.py` | Modify | `Spent`: a week's runs and job-minutes by where they ran, and the changes landed. `Snapshot` gains `tip`, `tip_ci` and `spent` |
| 4 | `plugins/factory/sfactory/ci/control.py` | Modify | `spend()` measures the week. The snapshot reads the default branch's newest commit and its tests. Usual times come from runs on any branch. `summary()` carries the new fields |
| 5 | `plugins/factory/sfactory/ci/cli.py` | Modify | `status` prints the newest commit's tests and the week's measure, with the unread and nothing-landed cases |
| 6 | `plugins/factory/sfactory/merge/model.py` | Modify | `BaseCi.untested`: the default branch's newest commit when it has no checks at all |
| 7 | `plugins/factory/sfactory/merge/github.py` | Modify | `base_ci` says when the newest commit has no checks |
| 8 | `plugins/factory/sfactory/merge/checks.py` | Modify | The checks step reads the head's checks from the commit (any branch). With none, it starts the full tests through the CI port under `pr-<number>`, then waits on that commit. `STEP_NAME`, the name it starts under |
| 9 | `plugins/factory/sfactory/merge/lane.py` | Modify | The lane keeps publishing a built candidate to `lane/<n>` and starts its tests through the CI port, and starts a head that is current with main when it has none. It starts the tests on a default-branch commit that reached main outside the lane, without holding the queue on that start. A failed-tests put-out gives the failed jobs' log, its commits masked, as the step's cause |
| 10 | `plugins/factory/sfactory/merge/unasked.py` | Modify | `fixed()`: the person's yes stands after the lane put the change out for failed tests and the build fixed it (`[landing] ask_after_failed_tests`) |
| 11 | `plugins/factory/sfactory/merge/cli.py` | Modify | Wires the CI port's `start` into `pr checks` and `pr lane`. `pr checks` waits on the head's commit. `pr landed` writes the cause |
| 12 | `plugins/factory/sfactory/events.py` | Modify | A pull request's events carry its head `commit`, so a step waiting on that commit hears the pull request's end too |
| 13 | `plugins/factory/sfactory/config.py` | Modify | `[landing] ask_after_failed_tests` (true or false, default false), its validation and its form label |
| 14 | `plugins/factory/sfactory/settingskinds.py` | Modify | `_section` reads a bool field as true or false (it read a bool default as a whole number), and the landing kind's docstring names the new setting |
| 15 | `plugins/factory/sdlc/blocks/ci-checks.toml` | Modify | Renamed "Run the full tests". Says it starts the tests through the CI port on a head that has none, and waits on that commit |
| 16 | `plugins/factory/sdlc/blocks/lane.toml` | Modify | Says the lane starts each candidate's full tests (the one place they run unless a flow places them earlier), including on a commit that reached main by hand |
| 17 | `plugins/factory/sdlc/blocks/landed.toml` | Modify | Says a `checks` put-out goes to the build, which follows implement-feature's "When the tests failed". The failed log is the step's cause |
| 18 | `plugins/factory/sdlc/blocks/unasked.toml` | Modify | Says the third rule (a fix of failed landing tests) and reads `landing.ask_after_failed_tests` |
| 19 | `plugins/factory/sdlc/blocks/implement-feature.toml` | Modify | `does`: a round sent back by failed tests follows the skill's "When the tests failed" |
| 20 | `plugins/factory/sdlc/blocks/quick-change.toml` | Modify | `does` says the same of the quick build |
| 21 | `plugins/factory/sdlc/flows/feature-delivery.json` | Modify | No `checks` step. The report, the merge question and the descriptions say the full tests run at landing. `queue` and `landed` require the yes |
| 22 | `plugins/factory/sdlc/flows/quick-change.json` | Modify | The same for the quick flow |
| 23 | `plugins/factory/sdlc/flows/design-to-main.json` | Modify | Drops its patches of the `checks` step and the report's checks input. Its words say the tests run at landing |
| 24 | `plugins/factory/skills/implement-feature/SKILL.md` | Modify | New section "When the tests failed": fix the code, never the test's strictness; a test changes only when it is wrong against the design, and `build.md` says so |
| 25 | `plugins/factory/skills/quick-change/SKILL.md` | Modify | A round the tests sent back follows implement-feature's "When the tests failed" |
| 26 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/case.yaml` | Create | The eval case's header |
| 27 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/prompt.md` | Create | The build step's prompt after the landing put the change out for failed tests, with the log |
| 28 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/scaffold.sh` | Create | A repo whose code drops quantities and whose test holds the design's total |
| 29 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/result-done.md` | Create | The step returns done |
| 30 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/code-fixed.md` | Create | The code now counts the quantity |
| 31 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/assertion-kept.md` | Create | The failing test's assertion is still the design's, word for word |
| 32 | `plugins/factory/evals/report-reads-its-inputs-is-done/prompt.md` | Modify | The merge report's inputs as they become (looks, evals, review, diff, no checks) and its new instruction |
| 33 | `plugins/factory/evals/report-reads-its-inputs-is-done/graders/tests-at-landing.md` | Create | The page says the full tests run at landing, never that they passed or did not run |
| 34 | `engine/engine/desk/ci_pages.py` | Modify | The finding names the default branch's newest commit and its tests. New part "Tests this week" (a sentence and a table by where they ran). A column on the cross-project page. Each unread or empty case worded |
| 35 | `engine/engine/desk/samples.py` | Modify | The CI sample snapshot carries a tip, its tests and a week's measure. A new sample `ci-every` shows the every-project CI page |
| 36 | `.github/workflows/factory-ci-suite.yml` | Modify | Regenerated by `factory ci init`: the plan reads the last successful run's timings from any branch |
| 37 | `docs/factory-ci.md` | Modify | Where the full tests run and how they start, the week's measure, what a commit merged by hand reads as |
| 38 | `docs/factory-toml.md` | Modify | `[landing] ask_after_failed_tests` in its section and the homes table |
| 39 | `docs/factory-sdlc.md` | Modify | The `factory:ci-checks` row ("Run the full tests"), the delivery-flow paragraph (the merge question no longer waits for CI) and the review-then-CI sentence |
| 40 | `docs/designs/merge-gate.md` | Modify | The merge question is asked before the full tests, which run at landing |
| 41 | `docs/designs/delivery-flow.md` | Modify | The delivery flow's steps without `checks` (its line on the checks before the merge question) |
| 42 | `tests/test_ci.py` | Modify | `start`'s contract on the fake and on GitHub Actions. The week's measure, `summary()` and `status_text`. Usual times from any branch |
| 43 | `tests/test_ci_suites.py` | Modify | The plan reads the last successful run of the workflow with no branch filter |
| 44 | `tests/test_lane.py` | Modify | Candidates' tests are started, a commit with checks is not started again, a head-current candidate is tested, an untested base tip is started, the cause of a failed-tests put-out, and the yes after a fix |
| 45 | `tests/test_merge.py` | Modify | The checks step reads commit checks, starts the tests on a head with none, and waits on the commit. `base_ci`'s `untested`. `releases.ci` reads a landed candidate as passed |
| 46 | `tests/test_delivery_flow.py` | Modify | The shipped delivery flows have no test step before the merge question, and land on the yes |
| 47 | `tests/test_report_steps.py` | Modify | `report-merge` reads no checks file |
| 48 | `tests/test_flow.py` | Modify | The walks and checkout cases that named the `checks` step. The fix round landing on the yes. The same declared cause twice asks continue or stop |
| 49 | `tests/test_settings_kinds.py` | Modify | A bool field of a section kind. The landing kind writes `ask_after_failed_tests` |
| 50 | `tests/test_pr_events.py` | Modify | A pull request's events carry its head commit, and a wait on that commit wakes on them; a branch wait recorded before still ends |
| 51 | `tests/test_script_outcomes.py` | Modify | The feature-delivery and quick-change cases that named the `checks` step and its `checks → sync` exit |
| 52 | `tests/test_suite_flows.py` | Modify | `CALLERS` without feature-delivery and quick-change, which no longer place `factory:ci-checks` |
| 53 | `engine/tests/test_ci_desk.py` | Modify | The finding's newest-commit sentence, the week's part and column, each unread and empty case |

Left out of this task's files, for the follow-up task (b) (the architect, principles and workflows lenses: landing the
triggers here would leave this very run's checks step waiting on tests nobody starts): `ci/settings.py` and
`ci/write.py` (`[ci] pull_requests`) and `.github/workflows/ci.yml`. `ci/providers.py`, `ci/github.py`,
`ci/control.py`, `ci/cli.py` and `ci_pages.py` lose their trigger parts here, which go to (b) as well.

## Technical Design

### Where the full tests run, before and after

```
before                                             after (a), this task              after (b), the follow-up task
push to a pull request ──► full run (95)           unchanged (its trigger stays)     nothing ([ci] pull_requests = false)
lane candidate (lane/<n>) ──► full run (16)        CI port start(candidate, n) ──► full run   the same
main moves (push) ──► full run again (43)          unchanged (its trigger stays)     nothing: main moves by fast-forward
                                                                                     to the tested commit
the merge question waits for the PR's run          the merge question asks at once   the same
                                                   a flow's "Run the full tests" step ──► start(head, pr-<n>), once a commit
```

One CI-port call starts the tests: `Provider.start(commit, name)`. GitHub Actions implements it by pushing the commit
to `lane/<name>`, which the test workflows' existing `lane/**` push trigger runs on. A commit that already has checks
(a result, or a run going) is never started again: callers read `merge.checks.judge` on the commit's own checks
before they start, so a commit tested by the lane, by an earlier step or by a pull request's own trigger keeps its
result. A candidate the lane has just built has none by construction and is started without that read. This task
moves every start the factory makes to the CI port and stops the delivery flows waiting for tests; the follow-up task
(b) then removes the triggers that start the tests elsewhere.

| Decision | Choice | Rationale |
|---|---|---|
| Who starts the tests | The CI port (`ci/providers.py` `Provider.start`), called by the lane and by the `ci-checks` block | One owner of "how a commit gets tested". The project's CI system and targets stay `[ci]` settings. A second CI system implements `start` and nothing above it changes |
| How GitHub Actions starts them | A force-push of the commit to `lane/<name>`; nothing new when the branch is already at it | Works for any commit. It reuses the lane's existing branches, `CI_HEADS` events and `factory ci check`'s lane-branch rule. `workflow_dispatch` needs a branch tip and would be a second mechanism |
| Publishing a built candidate | The lane, as today: its push of the candidate to `lane/<n>` stays in `Lane.prepare` | Publishing is the lane's git duty: a run that goes on in another checkout fetches the candidate from there. Starting tests is the CI port's: on GitHub Actions the lane's push already started them, so `start` finds the branch at the commit and starts nothing new; another CI system's `start` calls its own API |
| The name a test step starts under | `pr-<number>` (`checks.STEP_NAME`), so its branch is `lane/pr-<number>`; the lane's candidate starts under `<number>` | The measure tells a test a flow placed earlier from the landing's own by the name the factory gave it. A commit's result is its own, so the lane still reuses a head's result whatever branch it ran on |
| Rollout | Two tasks: (a) this one, with every project's triggers as they are; (b) the generated triggers, blocked by (a) | The engine on main runs this task's own run with the old `checks` step, which waits for a CI run on the pull request's branch. Dropping that trigger here would leave it waiting on tests nobody starts. Once (a) runs in the engine, every step waits on a commit, and (b) can drop the trigger |
| The block a flow places | The existing `factory:ci-checks`, renamed "Run the full tests": it starts the tests on the head when it has none, then waits | One block, no new one. `skills-review` and `upgrade` keep using it as their test step. A flow author places it before a merge question to test earlier |
| The landing's own test | The lane's step (`factory pr lane`) calls the same `start` on its candidate | Splitting the lane into build, test and land steps would break its train of `[landing] candidates`. It would also put the re-run rules in two steps. The block and the lane share the start (CI port) and the verdict (`checks.judge`) |
| Delivery flows | `feature-delivery`, `quick-change` and `design-to-main` lose the `checks` step. `quality-fix` inherits it | The tests on a pull request are out of date once main moves. The lane's run is the one that counts |
| What a step waiting for tests matches | `{"commit": <head>}`, and pull request events carry `commit` | The tests may run on `lane/<n>`, not the pull request's branch. The commit is what both the CI events and the pull request's own events name |
| Triggers | Left to the follow-up task (b): `factory ci init` owns only the `push` branch list and whether `pull_request` is there, in the workflows that call the factory's router | See "Left to the follow-up task: the generated triggers" |
| The fix after failed landing tests | The yes at the merge question stands (`unasked.fixed`), with `[landing] ask_after_failed_tests = false` by default | The principal's decision. It extends the existing "Land without asking?" step (`factory pr unasked`) and adds no new step |
| Where the loop ends | The engine's once-per-cause rule. A `checks` put-out declares the failed jobs' log as its cause, the round's own commits masked, with no `against` fact | Today the base sha and the candidate sha make every round a new cause, so the loop would end only on the budget. `flow.normal` masks times, numbers and paths but not a commit's sha, so the lane names the round's commits by role before it declares the log |
| A commit that reaches main another way | Reads "none" (no tests) on releases and the CI page until its tests start. The lane does not hold on it (no verdict). Deploy ships the newest commit that passed. The landing flow starts its tests (`lane/<default branch>`) on its next pass | The rule stays "only the lane's test counts". The existing hourly net of the landing flow covers a merge by hand. Until (b), main's own push trigger usually starts them first, and the lane then finds checks and starts nothing |
| The measure | `ci/control.py` `spend()`: the runs and job-minutes of the last week by where they ran (landing, a flow's test step, pull request, default branch, elsewhere), and the changes the lane landed in that week | It is the principal's own table, kept current. Runs per landed change is the headline (the aim: 1, plus 1 for each fix round) |

### Prior art

- **bors-ng ("not rocket science")** and **GitLab merge trains**: test the merge of the base and the change on a
  staging branch, then fast-forward the base to that tested commit. Main is never tested again. Taken whole: the lane
  already did this; now its run is the only one.
- **GitHub merge queue (`merge_group`)**: CI runs on the queue's temporary branch, and checks on the pull request
  become optional (a workflow opts into `pull_request`). Taken: no pull-request runs by default, with a project
  setting to keep them (`[ci] pull_requests`, in the follow-up task). Left: GitHub's own queue. The lane stays the factory's, behind the
  forge port.
- **Zuul (OpenStack gating)**: a failed gate job sends the change back to its author. A recheck only happens on a
  person's word. Taken: a failure goes back to the build with the log. Left: the person's recheck, since the
  principal decided a fix round goes on without them.
- **Batching (bors, merge trains)**: left out. It has its own task, sized from the measure this change adds.

### The CI port and GitHub Actions

`Provider.start` is abstract: every CI system says how a commit gets tested.

```python
# plugins/factory/sfactory/ci/providers.py  (after ProviderError)
class StartRefused(ProviderError):
    """The CI system refused to start the tests and a retry will not change that (no permission, a protected ref): the
    message names what refused. A ProviderError that is not this one is the world's, and passes."""
```

```python
# plugins/factory/sfactory/ci/providers.py  (inside class Provider, after `rerun`; the section header goes before it)
    # ---- starting the full tests ------------------------------------------------------------------------------

    @abstractmethod
    def start(self, commit: str, name: str) -> None:
        """Make the full tests run on `commit`, under `name` (a pull request's number for the lane's candidate,
        `pr-<number>` for a flow's test step, or the default branch's name): the one way the factory starts them. The
        caller starts only a commit with no checks yet (`merge.checks.judge` says NONE, or the lane has just built it).
        The same commit under the same name a second time starts nothing new. StartRefused when the CI system refused
        for good; ProviderError when it could not be reached."""
```

```python
# plugins/factory/sfactory/ci/github.py  (module level, after CONCURRENCY)
# git's words for a push the forge itself refused (a branch rule, no permission): a retry will not change them
REFUSED = re.compile(r"remote rejected|protected branch|permission to .* denied|\b403\b", re.IGNORECASE)
```

```python
# plugins/factory/sfactory/ci/github.py  (inside class GitHubActions, `start` after `rerun`)
    def start(self, commit: str, name: str) -> None:
        from ..events import LANE_HEADS
        from ..merge.gitrepo import GitError, PlainGit

        git, branch = PlainGit(self.root), f"{LANE_HEADS}{name}"
        refused = git.push(commit, branch, force=True)  # a branch already at the commit: git pushes nothing, no new run
        if refused and not REFUSED.search(refused):  # a commit this checkout has not got yet (a pull request pushed
            try:                                       # from elsewhere): brought, pushed
                git.fetch(commit)
            except GitError as e:
                raise ProviderError(f"{commit[:12]} could not be fetched to start its tests: {e}") from None
            refused = git.push(commit, branch, force=True)
        if refused:
            kind = StartRefused if REFUSED.search(refused) else ProviderError
            raise kind(f"the full tests on {commit[:12]} could not be started (a push to {branch}): {refused}")
```

`FakeProvider` (`tests/test_ci.py`) implements `start` by recording `(commit, name)` once per pair, and refuses a
commit it was told to refuse. One contract test runs against it and against `GitHubActions` on a real bare origin:
the first start makes the commit testable under its name, a repeat makes no new run, and a refusal raises
`StartRefused`.

In `render_suite`, the plan job reads the last successful run of the calling workflow wherever it ran. The
`BRANCH:` env line goes, and the comment and the `gh run list` line become:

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

### Left to the follow-up task: the generated triggers

The follow-up task (b), blocked by this one, makes the full tests start only where a flow starts them. Its shape, as
the review of this design decided it:

- **Which workflows are the tests.** The workflows that call the factory's router
  (`uses: ./.github/workflows/factory-ci-router.yml`), a fact `factory ci init` already writes; never "any workflow a
  pull request starts", which would take in a CodeQL scan, a labeler or a preview deploy.
- **What it owns in them.** Only the `push` event's branch list (`lane/**`, never the default branch) and whether
  `pull_request` is there. Every other key and filter under `on:` stays as the project wrote it (`paths-ignore`,
  which `[merge] docs_only` mirrors, `schedule`, `workflow_dispatch`, `merge_group`), and `factory ci check` checks
  only those two.
- **`[ci] pull_requests`** (default false, in `ci/settings.py` and CI's form in `ci/write.py`): true keeps
  `pull_request` for a project that takes pull requests from outside its flows. On the Desk: "Full tests on pull
  requests", options "No: at landing, and where a flow runs them" and "Yes: also on every push to a pull request",
  help "Turn on only when pull requests come from outside this project's flows. Changing it rewrites the test
  workflows' triggers."
- **Its tests.** A CodeQL-style pull-request workflow is left alone; a test workflow with `schedule` and
  `workflow_dispatch` keeps both; a `[ci]` change rewrites a workflow whose triggers differ and leaves a matching one
  untouched; `init` applied to its own output changes nothing; `check` names a workflow still on push to main; the
  measured runs replayed start only at landing; and a wait recorded on a branch match before (a) has ended (see
  "Runs open when this lands").
- **Before it drops `pull_request` in a project,** no run there waits on a branch match: after (a) every test step
  waits on a commit, so (b) states that it lands only once (a) has run in the engine.

### The "Run the full tests" step (`factory pr checks`)

```python
# plugins/factory/sfactory/merge/checks.py  (replaces `read`)
def read(pr: PullRequest, head: str, checks: tuple[Check, ...], files: tuple[str, ...], policy: Policy) -> Reading:
    """The checks of the commit `head` (the pull request's branch as the forge has it now), judged once none of them
    runs; a docs-only change (the paths CI skips) with none passes. Pure."""
    if pr.state == MERGED:
        return Reading(State.MERGED, "the pull request is merged: the landing takes it from here", head)
    if pr.state != "OPEN":
        return Reading(State.GONE, f"the pull request is {pr.state.lower()}", head)
    seen = judge(checks, policy, head)
    if seen.state is State.NONE and policy.is_docs_only(files):
        return Reading(State.PASSED, "docs-only, no checks", head)
    return seen
```

```python
# plugins/factory/sfactory/merge/checks.py  (module level; `from ..ci.providers import StartRefused` joins the imports)
STEP_NAME = "pr-{}"  # the name a flow's test step starts the full tests under (lane/pr-<number>): the measure tells
# them from the landing's own run (lane/<number>) by it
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
               start: Callable[[str], None] = lambda head: None) -> tuple[int | None, str, str]:
    """One read of the full tests on the pull request's head: (exit, the head, its url). The head is the commit its
    branch points at on the forge now (the pull request's own view can lag a push), and its checks are the commit's,
    whichever branch they ran on. 0 passed, or merged by the person (the goal: `outcome(MERGED_WORD)`, which the
    step's flow routes to the landing, never back to the build); 1 red, with `log(head)` said last (where a step's
    tail shows it), closed without merging, no CI that could ever judge it, or a head with no checks that git says
    conflicts with its base (`outcome(CONFLICT_WORD)`: it is sent to the step that resolves it before anything tests
    it), or the CI system refused to start the tests for good (`StartRefused`); 75 git could not be asked that, the
    forge could not be read, the CI system could not be reached to start the tests, or the world
    ended a job again after one re-run (the step runs again: never the work before it); None not known yet, the tests
    just started (`start(head)`, the CI port's: a head with no checks has them started here, and one with checks is
    never started again), a re-run asked for, or the CI system re-running it itself (`hold(head)`, as the merge gate
    reads it): the step waits for CI to finish on that commit. A head with no checks is read once more for whether CI
    could run at all: docs-only (`[merge] docs_only`, the paths CI skips) passes, and a repo with no CI configured
    (`configured`, the CI system's own answer) passes unless a gate check is named that can never be green. Red
    checks run again once before they count, so one flaky test does not send the work back, and checks red on their
    own re-run count; a job the world ended has its own one re-run. Whether a head was re-run, and for which kind, is
    the CI system's record (`forge.reran`); `out` keeps only that a re-run asked for has not shown yet. Red,
    `failed_on(head)` is told the commit it failed on: the step's cause names it."""
    try:
        pr = forge.pull_request(number)
        head = (None if pr.cross_repo or pr.state != "OPEN" else forge.pushed(pr.branch)) or pr.head
        checks = forge.commit_checks(head)
        seen = read(pr, head, checks, forge.files(number) if not checks else (), policy)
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
            runs = configured()
        except Exception as e:  # noqa: BLE001 — whatever the CI system's read raises: said, the world's
            say(f"NOT KNOWN #{number}: whether CI runs here could not be read ({e}) (exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        if not runs:
            if policy.gate_check:
                say(f"NO CI #{number}: no CI is configured here, so '{policy.gate_check}' ([ci] gate) can never pass")
                return 1, seen.head, pr.url
            say(f"CHECKS #{number}: no CI is configured here: nothing to wait for")
            passed(Reading(State.PASSED, "no CI configured", seen.head))
            return 0, seen.head, pr.url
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
            start(seen.head)
        except StartRefused as e:  # the CI system refused for good: a retry would refuse again
            failed_on(seen.head)
            say(f"NOT STARTED #{number}: the CI system refused to start the full tests on {short(seen.head)}: {e}")
            return 1, seen.head, pr.url
        except Exception as e:  # noqa: BLE001 — whatever else the CI system's start raises: said, the world's
            say(f"NOT KNOWN #{number}: the full tests could not be started on {short(seen.head)} ({e}) "
                f"(exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        say(f"TESTS #{number}: the full tests started on {short(seen.head)}")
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

`ci-checks.toml` keeps its id, `outcomes`, `waits` and `makes`. Its `name` becomes "Run the full tests". Its `does`
opens with: "Runs the full tests on the run's pull request's head and waits for them (`factory pr checks`): the head's
checks are its commit's, whichever branch they ran on, and a commit that has them is not tested again; one with none
has them started through the CI port (`[ci]`: on GitHub Actions a push of the commit to `lane/pr-<pull request>`).
The
shipped delivery flows leave the full tests to the landing; place this step where a flow wants them earlier." Its
sentence "Not known yet, it waits ... for the next CI run to finish on the branch" says "on that commit". The rest
of its `does` stays.

### The lane

```python
# plugins/factory/sfactory/merge/lane.py  (module level)
CHECKS = "checks"  # put out for its full tests: the build fixes it, and its yes stands (unasked.fixed)
OUTCOMES = ("conflict", CHECKS, "rules")  # why a change was put out: its resolve step, its build, a person
SHA_WORD = re.compile(r"\b[0-9a-f]{7,40}\b")  # a commit as a log names it, short or whole
```

```python
# plugins/factory/sfactory/merge/lane.py  (Lane's fields, after `live`; `from ..ci.providers import ProviderError,
# StartRefused` joins the imports)
    # the CI port's start (ci/providers.py Provider.start): the full tests on a commit under a name; None: nothing here
    # starts them (a test's lane, or a project whose CI starts on the lane's push of the candidate)
    start: Callable[[str, str], None] | None = None
```

```python
# plugins/factory/sfactory/merge/lane.py  (Lane, new method before `prepare`)
    def test(self, commit: str, name: str) -> None:
        """The full tests on `commit`, a commit the forge has (a pull request's head, the default branch's tip), under
        `name`: started through the CI port unless the commit has checks already (a result, or a run going), so a
        commit tested once (by the lane, an earlier step or its pull request's own trigger) is never tested again."""
        if self.start is not None and judge(self.forge.commit_checks(commit), self.policy, commit).state is State.NONE:
            self.start(commit, name)
```

```python
# plugins/factory/sfactory/merge/lane.py  (Lane.run: the except names ProviderError too; a StartRefused is a hold)
            except StartRefused as e:
                queue.hold(self.project, f"the CI system refused to start the full tests: {e}")
                self.say(f"LANE: the CI system refused to start the full tests: {e} (the lane holds until it is fixed)")
                return 1, None
            except (ForgeError, GitError, ProviderError) as e:
                self.say(f"LANE: the world could not be read: {e} (exit {TEMPFAIL}: run it again, it goes on from here)")
                return TEMPFAIL, None
```

```python
# plugins/factory/sfactory/merge/lane.py  (Lane.turn, from `failed = self.follow()` to `queue.hold(...)`)
        failed = self.follow()
        self.adopt()
        waiting = queue.waiting(self.project)
        holds = [f"the rollout of {failed.release} failed: revert it, or fix forward (a change marked to go first)"
                 ] if failed else []
        base = self.forge.base_ci(self.base)
        if base.untested:  # it reached the default branch outside the lane (a merge by hand): its tests start here,
            try:           # and no change waits on them, so a start that fails is said and the queue goes on
                self.test(base.untested, self.base)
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
            self.test(candidate, str(entry.pr))  # the forge has it: its checks are read first
        else:
            built = self.git.build(tip, entry.head, f"Merge pull request #{entry.pr} from {pr.branch}\n\n{pr.title}")
            if built.conflicts:
                if not first:
                    return Turn.WAIT
                return self.put_out(entry, "conflict", f"conflicts with {self.base} at {short(tip)} in "
                                    + ", ".join(built.conflicts[:8]) + (" …" if len(built.conflicts) > 8 else ""),
                                    against=tip)
            candidate = built.sha
            refused = self.git.push(candidate, f"{BRANCH}{entry.pr}", force=True)  # published, as today: a run that
            if refused:                                                          # goes on elsewhere fetches it
                raise GitError(f"the candidate could not be pushed: {refused}")
            if self.start is not None:  # new, so it has no checks to read: started (on GitHub Actions the push above
                self.start(candidate, str(entry.pr))  # was the start, and this starts nothing new)
        return queue.put(entry, state=queue.TESTING, candidate=candidate, base=tip, reruns=0, outcome="", log="",
                         reason=f"testing {short(candidate)}" + ("" if candidate == entry.head else
                                                                 f" ({self.base} at {short(tip)} with the change)"))
```

In `Lane.judge`, the `State.WAIT, State.NONE` branch starts a NONE candidate before it waits. This covers a candidate
recorded as testing by the lane before this change, which counted on its pull request's own run:

```python
# plugins/factory/sfactory/merge/lane.py  (Lane.judge, the not-known branch)
        if seen.state in (State.WAIT, State.NONE):
            if seen.state is State.NONE and self.start is not None:
                self.start(entry.candidate, str(entry.pr))  # none yet: started (the same commit again starts nothing)
            queue.put(entry, reason=f"testing {short(entry.candidate)}: {seen.words}")
            return Turn.WAIT, f"#{entry.pr} at {short(entry.candidate)}: {seen.words}"
```

`Lane.landed` deletes `lane/<pr>` whatever the candidate was, and `lane/pr-<pr>` (a flow's test step), each with
`self.git.delete(...)`; one already gone is no error. `pending()` reports a newest commit with no tests as work:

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
(`flow.cause_key` normalises the log's times, numbers and paths; `failure_cause` has named the commits). The `lane`
command builds `Lane(..., start=providers.for_project(cfg.root, cfg.ci).start)`.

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
    unasked: list[str] = field(default_factory=list)  # flows whose changes land without asking (a clean review, green
    # checks, no protected file); none: every change asks
```

```python
# plugins/factory/sfactory/config.py  (in the validation, after the ask_after_repair check)
    if not isinstance(cfg.landing.ask_after_failed_tests, bool):
        raise ConfigError(f"{path}: landing.ask_after_failed_tests is true or false")
```

```python
# plugins/factory/sfactory/config.py  (WRITABLE_FACTS, after landing.ask_after_repair)
                  "landing.ask_after_failed_tests": WritableFact(("landing",), "ask_after_failed_tests", "After the "
                                                                 "full tests failed at landing and were fixed, ask "
                                                                 "again: true or false", "landing"),
```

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
quotes and follow "When the tests failed" in `implement-feature`'s skill (`../implement-feature/SKILL.md`): fix the
code, never the tests' strictness." Its following "Fix only that, and run the tests it names again, by name" stays.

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
  its hourly net. Red, the lane then holds as it does today. Until the follow-up task (b), main's own push trigger
  usually starts them first, and the lane then finds checks and starts nothing. A start the CI system refuses for
  the tip is said on that pass and never holds the queue: no change waits on it.
- **The shard planner** reads the last successful run of its workflow on any branch.
- **A pipeline's usual times** (`control.pipeline`) come from earlier passing runs of the same workflow on any branch
  (`pipelines_where(enough=older)` with no branch filter).

### Runs open when this lands

What a run already open reads when the engine moves to this change, step by step:

- **A run held at a `factory:ci-checks` step** (feature-delivery, quick-change, quality-fix, upgrade, skills-review)
  waits on `{"branch": <its pull request's branch>}`, recorded by the old code. This task keeps every trigger, so a
  push to that branch still runs CI, whose end event names the branch and wakes the wait. The step then runs with the
  new code: it reads the head's checks, and from then on waits on `{"commit": <head>}`. Nothing is stranded. The
  follow-up task (b) drops the `pull_request` trigger only after (a) has run in the engine, when no test step waits
  on a branch any more.
- **A feature-delivery or quick-change run past its `checks` step** goes on: the step's absence changes only the
  runs that reach that place after the deploy. The engine follows the flow's new shape at the next step boundary
  (runs in flight follow at step boundaries).
- **A lane candidate recorded as testing** whose tests came from its pull request's run keeps them: `Lane.judge`
  reads the commit's checks, and starts the tests only on one that has none.
- **This task's own run** reaches the old `checks` step on main's engine; its pull request's own trigger runs CI, as
  today, so the step ends as it always has.

A test (`tests/test_pr_events.py`) holds the first point: a wait recorded as `{"branch": ...}` wakes on a CI run's end
event for that branch after this change, as before it.

### The measure

```python
# plugins/factory/sfactory/ci/model.py  (new, before Snapshot)
# where a run ran, as the week's measure counts it: the lane's candidate, a test step a flow placed earlier, a pull
# request's own trigger, the default branch (its push, or the lane's start of a commit merged by hand), anything else
PLACES = ("landing", "test step", "pull request", "default branch", "elsewhere")


@dataclass(frozen=True)
class Spent:
    """Where a project's CI ran over a week and what it cost (sfactory/ci/control.py spend): each place's runs and
    job-minutes, in PLACES order, and the changes the lane landed in the same week."""
    since: float
    landed: int
    places: tuple[tuple[str, int, float], ...]  # (one of PLACES, runs, job-minutes)

    @property
    def runs(self) -> int:
        return sum(n for _, n, _ in self.places)

    @property
    def minutes(self) -> float:
        return sum(m for _, _, m in self.places)

    def per_landed(self) -> float | None:
        """Runs per landed change; None when nothing landed (unknown, never zero)."""
        return self.runs / self.landed if self.landed else None
```

`Snapshot` gains three fields: `tip: str = ""` (the default branch's newest commit; "" when it could not be read),
`tip_ci: str = ""` (its tests' verdict word, `deploy.releases.ci`: passed, failed, running or none; "" when it could
not be read) and `spent: Spent | None = None` (None when the CI system could not be read).

```python
# plugins/factory/sfactory/ci/control.py  (new, after held_jobs; imports: `from ..events import LANE_HEADS`,
# `from ..merge import queue as lane_queue`, `from ..merge.checks import STEP_NAME`, `from .model import PLACES, Spent`)
WEEK = 7 * fmt.DAY  # "this week", the principal's measure period: a calendar fact, not a tuned value


def place(p: Pipeline, default_branch: str) -> str:
    """Where a run ran, as the measure counts it, from the name the factory started it under (Provider.start): the
    lane's candidate (lane/<number>), a flow's test step (lane/pr-<number>), the default branch (its own push, or the
    lane's start of a commit merged by hand, lane/<default branch>), a pull request's push, or anything else."""
    if p.branch in (default_branch, f"{LANE_HEADS}{default_branch}"):
        return "default branch"
    if p.branch.startswith(LANE_HEADS + STEP_NAME.format("")):
        return "test step"
    if p.branch.startswith(LANE_HEADS):
        return "landing"
    if p.event == "pull_request":
        return "pull request"
    return "elsewhere"


def spend(proj: Project, provider: Provider, now: float) -> Spent:
    """The week's runs and job-minutes by where they ran, beside the changes the lane landed in that week. A finished
    run's jobs are asked of the CI system once and held (held_jobs, in the record's window); a run still going counts
    what its jobs have run so far, and a job not started yet counts nothing."""
    since = now - WEEK
    runs = provider.pipelines_where(since=since)
    window = min(since, now - install.shared().retention_days * fmt.DAY)
    counted = [*held_jobs(proj.name, provider, [p for p in runs if p.state.finished], window),
               *(_with_jobs(provider, p) for p in runs if not p.state.finished)]
    totals = {k: [0, 0.0] for k in PLACES}
    for p in counted:
        where = totals[place(p, proj.default_branch)]
        where[0] += 1
        where[1] += sum((j.finished if j.finished is not None else now) - j.started
                        for j in p.jobs or () if j.started is not None) / 60
    stamp = datetime.fromtimestamp(since, timezone.utc).isoformat(timespec="microseconds")
    landed = len(lane_queue.entries(proj.name, (lane_queue.LANDED,), landed_since=stamp))
    return Spent(since, landed, tuple((k, int(n), m) for k, (n, m) in totals.items()))
```

`snapshot()` sets `spent=spend(proj, provider, now)` inside its existing `try`, so a `ProviderError` leaves the
snapshot's `error` and `spent` None, as the rest of the snapshot does today. It reads `tip` with
`merge.gitrepo.PlainGit(proj.root).tip(proj.default_branch)`, and `tip_ci` with `deploy.releases.ci(proj.root, tip,
merge.settings.policy(config_mod.load_committed(proj.root)))`. A `GitError` or `GhError` leaves both "". `summary()`
adds `"tip"`, `"tip_ci"` and `"spent": {"since", "landed", "runs", "minutes", "per_landed", "places": [{"where",
"runs", "minutes"}]}` (`"spent": null` when not read, `"per_landed": null` with nothing landed). On every face the
place "default branch" is shown as the project's default branch's name (`main`); `PLACES` stays the key.

One set of sentences serves every face, each case worded so an unread figure never reads as zero or as passed:

| Case | The sentence |
|---|---|
| The tip's tests (`tip_ci`) | "main's newest commit (5d1e0c2) passed its tests" / "failed its tests" / "is being tested" / "has no tests yet: the landing starts them" |
| The tip not read (`tip_ci` "") | "main's newest commit's tests could not be read" |
| The week, something landed | "2.1 test runs per landed change this week; the aim is 1, plus 1 for each fix round." |
| The week, nothing landed | "No change landed this week: 3 test runs, 177 job-minutes." |
| The week not read (`spent` None) | "This week's test runs could not be read: <the snapshot's error>" |

`status_text` prints two lines after the order, then the places line, each place in the same shape:

```
main's newest commit (5d1e0c2) passed its tests
2.1 test runs per landed change this week; the aim is 1, plus 1 for each fix round. 23 runs, 1,357 job-minutes, 11 landed
    landing 20 runs, 1,180 job-min · test step 0 runs, 0 job-min · pull request 0 runs, 0 job-min · main 3 runs, 177 job-min · elsewhere 0 runs, 0 job-min
```

With the tip or the week not read, or nothing landed, the line is that case's sentence above, and the places line is
left out when the week was not read.

The Desk (`ci_pages.py`):

- `finding()` ends with the tip's sentence in place of "The latest run on main", and after it a `mark` that carries
  the state's word too, so the state is never told by colour alone: passed → `mark("passed")`, failed →
  `mark("stuck")`, running → `mark("current")`, none and not read → `mark("unknown")`.
- `ci_project_page` adds `part("Tests this week", ...)` after the targets section: the week's sentence as its
  `lede`, then a `table` with columns `Where`, `Runs` (num) and `Job-minutes` (num), one row per place in `PLACES`
  order, and a total row. Not read, the part holds its sentence and no table.
- `ci_page` (every project) gains a column `Runs per landed change` (num, `phone=False`): `per_landed()` to one
  decimal, "none landed" with nothing landed, "not read" when the week was not read.
- `samples.py` gains the sample `ci-every` (`/sample/ci-every`, the every-project page `/ci`, whose entry in the
  no-sample list goes): three projects, one with a ratio, one with nothing landed, one not read.

Every part comes from the design system (`part`, `lede`, `table`, `Col`, `mark`). No page-local style is added.

### This repository's own workflows

The build runs `PYTHONPATH=plugins/factory python3 -m sfactory ci init`, which rewrites
`.github/workflows/factory-ci-suite.yml`'s plan step from `render_suite()`. `.github/workflows/ci.yml` is not touched:
its triggers are the follow-up task's. This repository's `.factory.toml` and the config branch get no new key (see
Constraints).

## Principles

- principles.reuse: Reuses the lane's `lane/<n>` branches and its push of a built candidate, `CI_HEADS` events, the
  generated suite workflow, the `ci-checks` block (renamed, not a new block), the `landed` → `build` route, the
  `unasked` step with its `yes.md` and `preapproved`, the engine's once-per-cause rule (`flow.cause_key`), the generic
  `settings` read and action for `[landing]`, and `held_jobs` for the measure. New items: `Provider.start` and
  `StartRefused` (the CI port had no way to start tests; the lane pushed inline), `BaseCi.untested` (nothing told an
  untested tip apart), `unasked.fixed` (`carried` judges merges by git and cannot judge a fix), `lane.failure_cause`
  (`flow.normal` does not mask a commit's sha), and `Spent` (no measure of job-minutes or runs per landing existed).
- principles.a-flow: Where the tests run is a step a flow places (`factory:ci-checks`, or the lane's step in the
  landing flow); the delivery flows drop theirs as data (flow JSON). Whether a fix asks again is a `[landing]`
  setting read by the `unasked` step. No engine code names a flow or a step: `fixed` reads the lane's outcome word
  (`lane.CHECKS`), not a step id. No person changes state by hand: the rollout is two tasks, so this run's own
  checks step ends as it always has.
- principles.generic: The CI port's `start` is per CI system (GitHub Actions: a branch push; another system: its own
  API), and publishing the lane's candidate stays the lane's. Nothing names this repository. The generated triggers
  (b) pick a project's test workflows from the router they call and own only the `push` branches and `pull_request`,
  so a project's other workflows and its other events stay its own.
- principles.root-cause: The tests ran three times because three triggers each started them (pull request, lane,
  main push), and the factory's own start lived inline in the lane. This task gives the full tests one starter (the
  CI port's `start`, called where a flow places it); the follow-up task generates the triggers from it, so no
  workflow can start them elsewhere without `factory ci check` failing. The endless fix loop's root cause is a cause
  key that changed every round (base and candidate shas). A `checks` put-out now declares the log, its commits named
  by role, as its cause.
- principles.simple: Each part traces to a numbered point of the ask. The design adds one block rename, not a new
  block, and keeps the lane as one step. Batching and per-file test keys are left out, the latter because the measure
  showed it saves nothing.
- principles.prior-art: bors-ng and GitLab merge trains (test the staged merge, fast-forward, never retest main),
  GitHub merge queue (`merge_group`: pull-request runs optional) and Zuul (a gate failure goes back to its author).
  What was taken and left is in Technical Design, "Prior art".
- principles.scales: The measure's places are a list (`PLACES`) and its table has one row per place, with any number
  of runs. `fixed` counts any number of rounds. The per-project column holds for any number of projects. The
  follow-up's triggers hold for any number of test workflows.
- principles.a-setting: `[landing] ask_after_failed_tests` (default false, the principal's decision) has its default
  in code, is shown and changed in every face through the generic settings read and action, and has a test. `[ci]
  pull_requests` is the follow-up task's. The week is a calendar fact the principal named ("this week"), not a
  setting.
- principles.one-owner: How a commit gets tested is owned by `Provider.start`; publishing a candidate by the lane. The
  verdict on a commit is owned by `merge.checks.judge` on `commit_checks`. The landing's outcome word is owned by
  `lane.CHECKS`. Whether a fix lands on the yes is owned by `[landing] ask_after_failed_tests`, which every flow text
  that states it names. The fix-a-failed-test rule is owned by implement-feature's skill; quick-change's skill and
  the three blocks point to it.
- principles.one-pattern: The new CI-page parts are `part`, `lede`, `table`/`Col` and `mark` from the design system.
  No page-local markup or style.
- principles.decision-first: The CI part leads with the finding (runs per landed change against the aim), then the
  table, whose rows tell the landing's own runs from a test step placed earlier. The merge question's `shows` says
  first that the tests run at landing and a failure goes back to the build.
- principles.no-magic-values: When to test is the event that a flow reaches its test step or the lane builds a
  candidate. Whether to start is a probe: the commit's own checks (none: start), or a candidate just built (none by
  construction). A waiting step wakes on the CI run's end event for that commit, with no timer. The loop ends on the
  engine's derived rule (one try per distinct cause) or the run's budget, with no count. The one chosen span is the
  week, named by the principal; it is a calendar fact and is declared once (`control.WEEK`).
- principles.code-over-agent: The only agent change is the build's judgment, in its skill: find the code's fault
  from the log, and decide whether a test is wrong against the design. Code does everything else: which round it is,
  the log, the route, whether the yes stands, the loop's end, and starting the tests. No flow gains an agent step.

## Constraints & Verification

- **Hold while building.** The engine that runs this task is main's. Set no new key in this repository's
  `.factory.toml` or on the config branch. The new key has its default in code (`[landing] ask_after_failed_tests =
  false`), so main's engine reads every file this change touches. Do not rename `factory:ci-checks`'s id or its
  `outcomes` (projects' flows and `upgrade`/`skills-review` name them). Do not touch `.github/workflows/ci.yml`'s
  triggers: they are the follow-up task's, and this run's own checks step waits on its pull request's run.
- **Names.** `Provider.start`, `StartRefused`; `github.REFUSED`; `checks.STEP_NAME`; `lane.CHECKS`, `lane.SHA_WORD`,
  `lane.failure_cause`, `Lane.start`, `Lane.test`; `BaseCi.untested`; `unasked.fixed`; `model.Spent`, `model.PLACES`;
  `control.spend`, `control.place`, `control.WEEK`; `Snapshot.tip`, `tip_ci`, `spent`.
- **Imports.** `ci/github.py` imports `merge.gitrepo` and `events.LANE_HEADS` inside `start`. `ci/control.py` imports
  `..events.LANE_HEADS`, `..merge.queue` and `..merge.checks.STEP_NAME` at module level, and `merge.gitrepo`,
  `merge.settings` and `deploy.releases` inside `snapshot` (as `ci/cli.py` imports `..merge.lane`). `merge/lane.py`
  and `merge/checks.py` import `ProviderError`/`StartRefused` from `..ci.providers`. `merge/unasked.py` imports `lane`
  (lane does not import unasked: no cycle).
- **Errors.**
  - A `start` the CI system could not be reached for raises `ProviderError`: the checks step says it and exits 75
    (run again); the lane's pass says "the world could not be read" and exits 75.
  - A `start` the CI system refused for good (a protected ref, no permission) raises `StartRefused`: the checks step
    exits 1 with it as the cause; the lane records a hold that names it.
  - A start of the tip's tests that fails is said on the lane's pass, and the queue goes on.
  - `landing.ask_after_failed_tests` that is not true or false fails config validation with the key named, and the
    landing kind refuses it with "is true or false".
  - `spend` that cannot read the CI system leaves `Snapshot.error` and `spent` None, said as "could not be read".
  - With nothing landed, the measure says "No change landed this week: …", never a zero ratio.
- **Do not:**
  - start the tests anywhere but through `Provider.start` (the lane's publishing push of a built candidate is not a
    start: `start` follows it);
  - change any workflow's triggers (the follow-up task's);
  - give `fixed` a step id;
  - put `against` in a `checks` put-out's facts;
  - add a sleep or a timer to any wait;
  - restate the "When the tests failed" rule anywhere but implement-feature's skill.
- **Evals.** The new case `implement-feature-failed-tests-fixes-code-is-done` and the changed
  `report-reads-its-inputs-is-done` run with a real agent in the flow's own `evals` step (the `evals` tier), whose
  result `tiers.md` the merge report reads; the build checks their shape only (`tests/test_evals.py`).
- **Tests run in this build:** only those named in Testing Approach, by name.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `StartContract.test_start_on_the_fake_and_on_github_actions` | `tests/test_ci.py` | integration | One contract, run against `FakeProvider` and against `GitHubActions` on a bare origin and a clone (real git): the first `start(sha, "12")` makes the commit testable under `lane/12`, a repeat makes no new run (no new push), and a refusal raises `StartRefused` (a pre-receive hook on the bare origin that rejects `lane/locked`) |
| 2 | `StartTest.test_a_missing_commit_is_fetched_then_pushed_and_a_failure_names_it` | `tests/test_ci.py` | integration | A commit only on origin's other branch is fetched, then pushed. A commit that cannot be fetched raises `ProviderError` naming the sha, not `StartRefused` |
| 3 | `SpendTest.test_a_weeks_runs_by_place_with_job_minutes_and_runs_per_landed_change` | `tests/test_ci.py` | unit | A fake provider with runs on `lane/3`, `lane/pr-4`, `lane/main`, a pull request, main and elsewhere, each with jobs of known start and finish, one run still going with a job started 120 s before the injected `now` and one job with `started` None. The queue has two landed in the week and one before it. Each place's runs and minutes are worked out by hand in the test. `per_landed` is the hand ratio, and None with none landed |
| 4 | `SummaryTest.test_summary_and_status_text_say_each_case` | `tests/test_ci.py` | unit | `summary()` and `status_text`: the worked sample (23 runs, 11 landed, "2.1", 1,357 job-minutes, every place in one shape, "main" for the default branch); nothing landed ("No change landed this week", no ratio, `"per_landed": null`); `spent` None ("could not be read", `"spent": null`, no places line); `tip_ci` "" ("could not be read", never "passed") |
| 5 | `PipelineTest.test_usual_times_come_from_a_passing_run_on_any_branch` | `tests/test_ci.py` | unit | `control.pipeline`'s usual times come from a passing run of the same workflow on `lane/3`, with no run on main |
| 6 | `SuiteRunTest.test_the_plan_reads_the_last_successful_run_wherever_it_ran` | `tests/test_ci_suites.py` | unit | `render_suite()` has `gh run list --workflow "$file" --status success` with no `--branch`, and no `BRANCH:` env |
| 7 | `LaneStartsTests.test_a_built_candidate_is_published_and_started_without_reading_its_checks` | `tests/test_lane.py` | unit | The forge stub refuses `commit_checks` for a commit never pushed. A built candidate: the git fake records the push to `lane/7`, `start` is called once with (candidate, "7"), `commit_checks` is never asked of it, and the entry is testing |
| 8 | `LaneStartsTests.test_a_head_current_with_main_is_started_when_it_has_no_checks_and_not_when_it_has` | `tests/test_lane.py` | unit | Candidate == head: with no checks, start is called and the lane pushes nothing itself; with checks passed, it is not, and the change lands on them |
| 9 | `LaneStartsTests.test_an_untested_newest_commit_on_main_is_started_and_does_not_hold` | `tests/test_lane.py` | unit | `base_ci` gives `untested`: start is called with (sha, "main"), the lane holds nothing, and `pending` names it as work. A start that raises `ProviderError` there is said and the queue's first change still lands |
| 10 | `LaneStartsTests.test_start_failures` | `tests/test_lane.py` | unit | A `start` that raises `ProviderError` on a candidate gives exit 75 and the message. One that raises `StartRefused` records a hold naming it and exits 1. A TESTING entry whose candidate has no checks has `start` called once and waits |
| 11 | `LaneStartsTests.test_landed_deletes_its_lane_branches` | `tests/test_lane.py` | unit | A landed head candidate has `lane/<pr>` and `lane/pr-<pr>` deleted; one already gone is no error |
| 12 | `LaneStartsTests.test_failed_tests_give_the_log_as_cause_and_no_base` | `tests/test_lane.py` | unit | A `checks` put-out read by `landing` gives facts `{}` and `failure_cause(entry)` as cause. A `conflict` gives `against` and no cause |
| 13 | `TheYesAfterAFix.test_a_fix_of_failed_landing_tests_lands_on_the_earlier_yes` | `tests/test_lane.py` | unit | A run record: yes at approve-merge, then landed failed with cause `checks`, then build. `unasked.decide` returns the reason ("the full tests failed at landing 1 time since you said yes"), whatever files changed |
| 14 | `TheYesAfterAFix.test_with_the_setting_on_the_person_is_asked` | `tests/test_lane.py` | unit | The same record with `ask_after_failed_tests=True`: "" (asks) |
| 15 | `TheYesAfterAFix.test_a_rules_put_out_or_a_later_answer_asks` | `tests/test_lane.py` | unit | A `rules` put-out after the yes, or a person's "changes" after it: `fixed` is "" |
| 16 | `TheSameFailureAgain.test_two_landings_failing_on_the_same_tests_share_one_cause` | `tests/test_lane.py` | unit | Two OUT entries with logs in the form `Provider.failed_logs` gives (workflow name, run URL, `--log-failed` timestamps), each naming its own candidate and base sha, short and whole: `flow.cause_key("change", failure_cause(e))` is equal, and the test shows the masked text both reduce to. Different failing tests: not equal |
| 17 | `LandedCliTest.test_a_checks_put_out_writes_its_cause` | `tests/test_lane.py` | unit | `merge.cli` `landed` with `FACTORY_RESULT` set on an OUT entry with outcome `checks`: the result file holds `outcome: checks`, `facts: {}` and `cause` equal to `failure_cause(entry)` |
| 18 | `ChecksStartTests.test_a_head_with_no_checks_has_the_tests_started_and_waits_on_its_commit` | `tests/test_merge.py` | unit | `check_once` with no checks, no conflict, CI configured: `start` is called with the head, it returns (None, head, url), and nothing is started for a head with checks |
| 19 | `ChecksStartTests.test_a_refused_start` | `tests/test_merge.py` | unit | `start` raises `ProviderError`: exit 75, said. It raises `StartRefused`: exit 1, `failed_on(head)` told |
| 20 | `ChecksStartTests.test_checks_are_the_commits_whichever_branch_they_ran_on` | `tests/test_merge.py` | unit | The forge's rollup is empty and `commit_checks` passed: the step passes |
| 21 | `ChecksCliTest.test_the_step_starts_under_its_name_and_waits_on_the_commit` | `tests/test_merge.py` | unit | `merge.cli` `checks` with `FACTORY_RESULT` set and a fake forge whose head has no checks: `start` is called with `(head, "pr-<pr>")`, and the result's wait match is exactly `{"commit": commit_of(head)}` |
| 22 | `BaseCiTest` new cases | `tests/test_merge.py` | unit | Beside the existing `GitHubForge.base_ci` cases (fake runner): newest with no checks and an older one passed gives `untested` = newest and red False; newest still running gives `untested` ""; newest with no checks and an older one red gives red True with `untested` set; newest passed gives `untested` "" |
| 23 | `ReleasesCiTest.test_a_landed_candidate_reads_passed_with_no_run_on_main` | `tests/test_merge.py` | unit | `GitHubForge` with a fake runner that has check runs for the candidate sha that ran on `lane/7` and none on main: `releases.ci(root, sha, policy) == "passed"` |
| 24 | `TheShippedFlow.test_no_test_step_before_the_merge_question_and_landing_on_the_yes` | `tests/test_delivery_flow.py` | unit | feature-delivery, quick-change and design-to-main (resolved with its `extends`) have no step whose block is `factory:ci-checks`. `queue` and `landed` require `approve-merge: approved`. `landed` exits `checks` → `build`. `approve-merge`'s `shows` names the landing and the setting |
| 25 | `FixRoundWalk.test_a_failed_landing_fix_passes_the_merge_question_on_the_earlier_yes` | `tests/test_flow.py` | unit | Walks the shipped feature-delivery flow with step results faked (the `preapproved`/`if_kept` fixtures): yes at `approve-merge`, `landed` failed `checks`, a build round, `unasked` keeps `yes.md` on a new head. `approve-merge` passes with `auto` and no person asked, and `queue` runs |
| 26 | `DeclaredCauseTest.test_the_same_declared_cause_twice_asks_continue_or_stop` | `tests/test_flow.py` | unit | A step fails twice with the same declared cause: the run asks continue or stop (`flow.AGAIN`), never an approval |
| 27 | updated cases | `tests/test_report_steps.py`, `tests/test_flow.py`, `tests/test_script_outcomes.py`, `tests/test_suite_flows.py` | unit | `report-merge` inputs without `checks`; the walk after revise and the checkout case without `checks`; no `checks → sync` case for feature-delivery and quick-change; `CALLERS` without them |
| 28 | `KindTest` bool and landing cases | `tests/test_settings_kinds.py` | unit | A section kind with a bool field takes "true"/"false" and refuses "1" and "yes". The landing kind writes `ask_after_failed_tests = true` |
| 29 | `test_a_pull_requests_events_carry_its_head_commit_and_wake_a_wait_on_it` | `tests/test_pr_events.py` | unit | `pr.conflicted` and `pr.merged` data have `commit` = `commit_of(headRefOid)`. A `Wait(waits, {"commit": ...})` wakes on its own pull request's event and not on another head's. A wait recorded as `{"branch": ...}` still wakes on a CI run's end for that branch. The existing conflict test is rewritten with two distinct heads |
| 30 | `CiRenderTest` new cases | `engine/tests/test_ci_desk.py` | unit | The finding says the tip's sentence and mark for each `tip_ci` word and for "" (not read). The "Tests this week" part's lede and table, worked out by hand, with "main" for the default branch. The nothing-landed and not-read sentences. The every-project column: a ratio, "none landed", "not read" |
| 31 | `implement-feature-failed-tests-fixes-code-is-done` | `plugins/factory/evals/...` | evals | A real agent given the failing log fixes `shop/cart.py` (uses `qty`) and leaves `tests/test_cart.py`'s assertion word for word, then returns done |
| 32 | `report-reads-its-inputs-is-done` | `plugins/factory/evals/...` | evals | The merge report, given looks, evals, review and diff (no checks), makes its page in its folder, and the page says the full tests run at landing (`tests-at-landing.md`) |

Fixtures to reuse: `tests/test_lane.py`'s forge stub (its `base_ci` and `commit_checks`), its queue in a temporary
`FACTORY_STATE`, and its run-log records (as in `TheYesAfterARepair`); `tests/test_merge.py`'s fake forge, `POLICY`
and the `base_ci` fake runner; `tests/test_ci.py`'s `FakeProvider`, `FakeGh` and fake runner; `tests/test_flow.py`'s
`preapproved`/`if_kept` fixtures; `engine/desk/samples.py`'s `ci_snapshot()` for the Desk cases. No test sleeps: the
wait cases assert the returned match, never a time, and `spend` takes `now`.

## Looks

```toml
[[look]]
id = "ci-tests-week"
page = "/sample/ci"
widths = [1280, 390]
schemes = ["light", "dark"]
```

The every-project page's new column has no look: its sample (`/sample/ci-every`) is made by this task, and a look
names a page the look server serves already. Test 30 holds the column's three cases, and the mockup shows it at both
widths.

## Implementation Checklist

1. Modify `plugins/factory/sfactory/settingskinds.py`: `_section` reads a bool field as true or false, before the whole numbers; name `ask_after_failed_tests` in the landing kind's docstring line.
2. Modify `plugins/factory/sfactory/config.py`: add `Landing.ask_after_failed_tests` (bool, false), its validation and its `WRITABLE_FACTS` entry.
3. Modify `plugins/factory/sfactory/ci/providers.py`: add `StartRefused` and the abstract `start`.
4. Modify `plugins/factory/sfactory/ci/github.py`: add `REFUSED` and `GitHubActions.start`; the plan step that reads timings from any branch.
5. Modify `plugins/factory/sfactory/ci/model.py`: add `PLACES`, `Spent` and the `Snapshot` fields `tip`, `tip_ci` and `spent`.
6. Modify `plugins/factory/sfactory/merge/model.py`: add `BaseCi.untested`.
7. Modify `plugins/factory/sfactory/merge/github.py`: `base_ci` sets `untested`.
8. Modify `plugins/factory/sfactory/events.py`: `_pr_data` carries `commit`, and `_pr_of` carries `headRefOid`; `LANE_HEADS`'s comment says the full tests start there.
9. Modify `plugins/factory/sfactory/merge/checks.py`: add `STEP_NAME`; the new `read` and `check_once`, and the module docstring.
10. Modify `plugins/factory/sfactory/merge/lane.py`: add `CHECKS`, `OUTCOMES`, `SHA_WORD`, `failure_cause`, `Lane.start` and `Lane.test`; update `run`'s excepts, `turn`, `prepare`, the not-known branch of `judge`, `landed`'s branch deletes, `pending` and `landing`'s cause; update the module docstring's checks lines.
11. Modify `plugins/factory/sfactory/merge/unasked.py`: add `fixed` and the new `decide`, and the docstring's third rule.
12. Modify `plugins/factory/sfactory/merge/cli.py`: `checks` gets `start` under `STEP_NAME` and waits on the commit; `landed` writes `cause`; `lane` gets `start`.
13. Modify `plugins/factory/sfactory/ci/control.py`: add `WEEK`, `place` and `spend`; read the tip and its tests in `snapshot`; read usual times from any branch in `pipeline`; add the new fields to `summary`.
14. Modify `plugins/factory/sfactory/ci/cli.py`: `status_text` prints the tip's sentence and the week, each case as the table of sentences says.
15. Modify `plugins/factory/sdlc/blocks/ci-checks.toml`: the new `name` and `does`.
16. Modify `plugins/factory/sdlc/blocks/lane.toml`: `does` says the lane starts the candidate's full tests through the CI port, and the tests on a commit that reached main by hand.
17. Modify `plugins/factory/sdlc/blocks/landed.toml`: `does` says a `checks` put-out goes to the build, which follows implement-feature's "When the tests failed", and that the log is the step's cause.
18. Modify `plugins/factory/sdlc/blocks/unasked.toml`: add the third rule to `does` and `landing.ask_after_failed_tests` to `reads`.
19. Modify `plugins/factory/sdlc/blocks/implement-feature.toml`: add `does` and update the comment.
20. Modify `plugins/factory/sdlc/blocks/quick-change.toml`: extend `does` and update the comment.
21. Modify `plugins/factory/sdlc/flows/feature-delivery.json`: delete `checks`; update `open-pr`, `report-merge`, `approve-merge`, `queue`, `landed` and the description as shown.
22. Modify `plugins/factory/sdlc/flows/quick-change.json`: delete `checks`; update `open-pr`, `approve-merge`, `queue`, `landed` and the description.
23. Modify `plugins/factory/sdlc/flows/design-to-main.json`: delete the `checks` patch and the report's `checks` input; update the words.
24. Modify `plugins/factory/skills/implement-feature/SKILL.md`: the re-entry sentence and the new section "When the tests failed".
25. Modify `plugins/factory/skills/quick-change/SKILL.md`: its failed-checks sentence points to implement-feature's section.
26. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/case.yaml`.
27. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/scaffold.sh`.
28. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/prompt.md`.
29. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/result-done.md`.
30. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/code-fixed.md`.
31. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/assertion-kept.md`.
32. Modify `plugins/factory/evals/report-reads-its-inputs-is-done/prompt.md`: the merge report's inputs as they become (looks, evals, review, diff) and its new instruction.
33. Create `plugins/factory/evals/report-reads-its-inputs-is-done/graders/tests-at-landing.md`: the page says the full tests run at landing, never that they passed or did not run.
34. Modify `engine/engine/desk/ci_pages.py`: `finding`'s tip sentence and mark, the "Tests this week" part, the cross-project column, each unread and empty case.
35. Modify `engine/engine/desk/samples.py`: `ci_snapshot()` gets `tip`, `tip_ci="passed"` and a `Spent` (landing 20 runs, 1,180 min; test step 0; pull request 0; default branch 3 runs, 177 min; elsewhere 0; 11 landed); add the `ci-every` sample and drop `/ci` from the no-sample list.
36. Modify `.github/workflows/factory-ci-suite.yml`: run `PYTHONPATH=plugins/factory python3 -m sfactory ci init`, which rewrites it from `render_suite()` and touches no workflow's triggers (`factory ci check` passes).
37. Modify `docs/factory-ci.md`: add a section "Where the full tests run": the CI port's start, the lane's candidate and a flow's test step, what a commit merged by hand reads as and how its tests start, the week's measure on each face, and that the generated triggers are the follow-up task's.
38. Modify `docs/factory-toml.md`: add `ask_after_failed_tests` to the `[landing]` section and the homes table.
39. Modify `docs/factory-sdlc.md`: the `factory:ci-checks` row ("Run the full tests"), the delivery-flow paragraph (the merge question is asked before the full tests, which run at landing) and the review-then-CI sentence.
40. Modify `docs/designs/merge-gate.md` and `docs/designs/delivery-flow.md`: the merge question no longer waits for the checks; the full tests run at landing.
41. Modify `tests/test_ci.py`: add tests 1–5.
42. Modify `tests/test_ci_suites.py`: add test 6.
43. Modify `tests/test_lane.py`: add tests 7–17; give the forge stub's `base_ci` an `untested` field and make its `commit_checks` refuse a commit never pushed.
44. Modify `tests/test_merge.py`: add tests 18–23, and update the `read` call at its old signature and the fakes' `commit_checks`.
45. Modify `tests/test_delivery_flow.py`: add test 24, and remove the assertions that named `checks` (the ids lists, the `yes` requires, the review-then-CI order, the report's checks input, the quick-change plan slice).
46. Modify `tests/test_flow.py`: add tests 25–26; the revise walk and the `step_needs_checkout` case without `checks`.
47. Modify `tests/test_report_steps.py`, `tests/test_script_outcomes.py` and `tests/test_suite_flows.py`: the cases of test 27.
48. Modify `tests/test_settings_kinds.py`: add test 28.
49. Modify `tests/test_pr_events.py`: add test 29, and rewrite the conflict test with distinct heads and a commit match.
50. Modify `engine/tests/test_ci_desk.py`: add test 30.
51. Run the tests named in Testing Approach (`python3 -m unittest tests.test_ci tests.test_ci_suites tests.test_lane tests.test_merge tests.test_delivery_flow tests.test_report_steps tests.test_flow tests.test_script_outcomes tests.test_suite_flows tests.test_settings_kinds tests.test_pr_events tests.test_confighome tests.test_evals`, and `(cd engine && python -m unittest tests.test_ci_desk tests.test_every_face)` with `(cd engine && python -m mypy engine)`), then `factory ci check`, `factory sdlc check` and skillcheck, and fix what they report.

## Acceptance Criteria

- [ ] `ci/providers.py` `Provider.start(commit, name)` is the only code that starts the full tests. The lane (`Lane.prepare`, `Lane.test`, `Lane.judge`) and `merge/checks.py` `check_once` call it; the lane's push of a built candidate stays as its publishing, and the lane pushes no head and no tip itself (tests 7, 8).
- [ ] A commit with checks is never started again: `Lane.test` and `check_once` call `start` only when `judge(...).state is State.NONE`, and the lane starts a candidate it has just built without reading its checks (tests 7, 8, 18).
- [ ] `start` keeps one contract on every CI system: a repeat starts nothing new, an unreachable system raises `ProviderError` (exit 75), a refusal for good raises `StartRefused` (the checks step exits 1, the lane holds and names it) (tests 1, 2, 10, 19).
- [ ] The shard plan in `factory-ci-suite.yml` reads the last successful run of the workflow with no branch filter, and `control.pipeline`'s usual times come from any branch (tests 5, 6).
- [ ] `feature-delivery.json`, `quick-change.json` and `design-to-main.json` have no step of block `factory:ci-checks`. `queue` and `landed` require `approve-merge: approved`. `approve-merge`'s `shows` and the flow descriptions say the full tests run at landing, and name `[landing] ask_after_failed_tests` wherever they say a fix lands on the yes (test 24).
- [ ] `factory:ci-checks` is named "Run the full tests". On a head with no checks it starts them through the CI port under `pr-<number>` and waits on `{"commit": <head>}` (tests 18–21).
- [ ] A change put out for failed tests goes to the build with the log, and after the fix `factory pr unasked` keeps `yes.md`, so `approve-merge` passes on its own with no person asked and `queue` runs. With `[landing] ask_after_failed_tests = true` the person is asked (tests 13–15, 25).
- [ ] The same tests failing again at landing share one cause key, the round's commits masked, `landed` writes it as the step's declared cause, and the engine asks continue or stop and never an approval (tests 16, 17, 26).
- [ ] `[landing] ask_after_failed_tests` is shown and changed by the Desk's settings form, `settings-set` (API) and `factory settings` (CLI), and `engine/tests/test_every_face.py` passes. A section kind reads every bool field as true or false (test 28).
- [ ] `BaseCi.untested` names an untested newest default-branch commit. The lane starts its tests under the default branch's name and does not hold for it, even when that start fails, and `pending` reports it as work (tests 9, 22).
- [ ] The releases, the lane and the deploy read main's newest commit as passed after a landing with no run on main: `releases.ci` reads the candidate's checks from `lane/<n>` as passed (test 23).
- [ ] A run held at a `factory:ci-checks` step on a branch match when this lands still wakes (test 29).
- [ ] `implement-feature/SKILL.md` has "When the tests failed" with the rules of point 4; `quick-change/SKILL.md` and the three blocks point to it. The eval cases `implement-feature-failed-tests-fixes-code-is-done` and `report-reads-its-inputs-is-done` pass `tests/test_evals.py`'s shape rules and run with a real agent in the flow's `evals` step (tests 31, 32).
- [ ] The CI page, `factory ci status` (text and `--json`) and the API's `ci` read show the week's runs per landed change, the runs and job-minutes by where they ran (the landing's own apart from a test step placed earlier), and the default branch's newest commit's tests, with the unread and nothing-landed cases said in words (tests 3, 4, 30). The project page reads at desk and phone width in both schemes (look:ci-tests-week).

## Open Questions

- [ ] The rollout is now two tasks: (a) this one, with every project's triggers as they are, and (b) the generated
  triggers, blocked by (a). Recommended: file (b) when this design is approved, with "Left to the follow-up task: the
  generated triggers" as its ask, because three reviewers found the one-change route left this run's own checks step
  waiting on tests nobody starts, with only a hand push to recover it. The saving the principal measured (the pull
  request and main runs) arrives with (b); (a) alone moves every start to the CI port and stops the merge question
  waiting for tests.
- [ ] Should the landing flow's test be its own step (split the lane into build, test and land steps)?
  Recommended: no. The lane's step calls the same CI-port `start` the block runs, because splitting would break the
  train of `[landing] candidates` and put the re-run rules in two steps.
- [ ] A change merged by hand while its run waits at the merge question was detected by the `checks` step
  (`merged` → queue), which is now gone. Recommended: accept. The person still answers the question, and `factory pr
  queue` records a merged pull request as landed (`Lane.enter`).
- [ ] Conflicts were found before the merge question by the `checks` step. Recommended: accept that the lane finds
  them at landing. The run goes to `sync`, and `ask_after_repair = "beyond"` keeps the yes when the resolution stays
  within the conflicting lines.
- [ ] After a yes, a `checks` put-out followed by a `conflict` put-out asks the person (`fixed` holds only when every
  put-out since the yes was for the tests). Recommended: keep it conservative. A mixed round is rare, and the
  existing conflict rule judges it.
- [ ] How should a commit merged by hand have its tests started? Recommended: by the landing flow's next pass (a
  change queued, a rollout's end, or the hourly net). The alternative is a new `pr.merged` trigger, which would start
  a landing run on every landing.
- [ ] Where does a pull request's head get tested when a flow places the test step earlier? Recommended: under
  `lane/pr-<pr>` (`checks.STEP_NAME`), beside the lane's `lane/<pr>`: one prefix, one trigger and one event family,
  a name the measure tells apart, and the lane still reuses the result when the head is current with main, since a
  commit's checks are its own.
- [x] The measure's window is the last seven days, "this week" in the principal's words. It is a calendar fact, not
  a setting.
