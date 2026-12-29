# #891: The full tests run in one place, at landing, as a step a flow places: nothing else starts them, and a failed landing is fixed and goes on without the person

**Design:** drafting

## Description

Today the full tests run three times for one change: on every push to its pull request (95 runs, 5,564 job-minutes in
three days), on the lane's candidate (16 runs, 937 job-minutes) and again on main after it lands (43 runs, 2,460
job-minutes, every one a commit that had already passed). Only the lane's run proves what lands. After this change, the
CI port has one way to start the full tests on a commit, used by the lane on its candidate and by the "Run the full
tests" block wherever a flow places it. The triggers `factory ci init` writes start the tests only on that, and on
pull requests only when the project says so. The shipped delivery flows ask the merge question without waiting for
tests. A change whose tests fail at landing goes back to the build with the log and lands its fix on the person's
earlier yes. The CI page, the API and `factory ci status` show how many runs each landed change cost this week.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/ci/providers.py` | Modify | The CI port gains `start(commit, name)`: the one way the factory starts the full tests on a commit. It also gains `trigger_files` and `trigger_problems`, the triggers `[ci]` gives a project's test workflows |
| 2 | `plugins/factory/sfactory/ci/github.py` | Modify | GitHub Actions starts the tests by pushing the commit to `lane/<name>`. Renders the test workflows' `on:` from `[ci]` and checks it. The shard plan reads the last successful run's timings from any branch |
| 3 | `plugins/factory/sfactory/ci/settings.py` | Modify | `[ci] pull_requests` (default false): every push to a pull request starts the full tests too |
| 4 | `plugins/factory/sfactory/ci/write.py` | Modify | CI's form reads and writes `pull_requests` |
| 5 | `plugins/factory/sfactory/ci/model.py` | Modify | `Spent`: a week's runs and job-minutes by where they ran, and the changes landed. `Snapshot` gains `tip`, `tip_ci` and `spent` |
| 6 | `plugins/factory/sfactory/ci/control.py` | Modify | `spend()` measures the week. The snapshot reads the default branch's newest commit and its tests. Usual times come from runs on any branch. A `[ci]` change also rewrites the test workflows' triggers. `summary()` carries the new fields |
| 7 | `plugins/factory/sfactory/ci/cli.py` | Modify | `init` writes the triggers, `check` holds them, `status` prints the week's measure and the newest commit's tests |
| 8 | `plugins/factory/sfactory/merge/model.py` | Modify | `BaseCi.untested`: the default branch's newest commit when it has no checks at all |
| 9 | `plugins/factory/sfactory/merge/github.py` | Modify | `base_ci` says when the newest commit has no checks |
| 10 | `plugins/factory/sfactory/merge/checks.py` | Modify | The checks step reads the head's checks from the commit (any branch). With none, it starts the full tests through the CI port, then waits on that commit |
| 11 | `plugins/factory/sfactory/merge/lane.py` | Modify | The lane starts its candidate's tests through the CI port, even a head that is current with main. It starts the tests on a default-branch commit that reached main outside the lane. A failed-tests put-out gives the failed jobs' log as the step's cause |
| 12 | `plugins/factory/sfactory/merge/unasked.py` | Modify | `fixed()`: the person's yes stands after the lane put the change out for failed tests and the build fixed it (`[landing] ask_after_failed_tests`) |
| 13 | `plugins/factory/sfactory/merge/cli.py` | Modify | Wires the CI port's `start` into `pr checks` and `pr lane`. `pr checks` waits on the head's commit. `pr landed` writes the cause |
| 14 | `plugins/factory/sfactory/events.py` | Modify | A pull request's events carry its head `commit`, so a step waiting on that commit hears the pull request's end too |
| 15 | `plugins/factory/sfactory/config.py` | Modify | `[landing] ask_after_failed_tests` ("never" or "always", default "never"), its validation and its form label |
| 16 | `plugins/factory/sfactory/settingskinds.py` | Modify | The landing kind's docstring names the new word setting |
| 17 | `plugins/factory/sdlc/blocks/ci-checks.toml` | Modify | Renamed "Run the full tests". Says it starts the tests through the CI port on a head that has none, and waits on that commit |
| 18 | `plugins/factory/sdlc/blocks/lane.toml` | Modify | Says the lane starts each candidate's full tests (the one place they run unless a flow places them earlier), including on a commit that reached main by hand |
| 19 | `plugins/factory/sdlc/blocks/landed.toml` | Modify | Says a `checks` put-out goes to the build, which fixes the code and never the tests' strictness. The failed log is the step's cause |
| 20 | `plugins/factory/sdlc/blocks/unasked.toml` | Modify | Says the third rule (a fix of failed landing tests) and reads `landing.ask_after_failed_tests` |
| 21 | `plugins/factory/sdlc/blocks/implement-feature.toml` | Modify | `does`: a round sent back by failed tests fixes the code, never the tests' strictness |
| 22 | `plugins/factory/sdlc/blocks/quick-change.toml` | Modify | `does` says the same of the quick build |
| 23 | `plugins/factory/sdlc/flows/feature-delivery.json` | Modify | No `checks` step. The report, the merge question and the descriptions say the full tests run at landing. `queue` and `landed` require the yes |
| 24 | `plugins/factory/sdlc/flows/quick-change.json` | Modify | The same for the quick flow |
| 25 | `plugins/factory/sdlc/flows/design-to-main.json` | Modify | Drops its patches of the `checks` step and the report's checks input. Its words say the tests run at landing |
| 26 | `plugins/factory/skills/implement-feature/SKILL.md` | Modify | New section "When the tests failed": fix the code, never the test's strictness; a test changes only when it is wrong against the design, and `build.md` says so |
| 27 | `plugins/factory/skills/quick-change/SKILL.md` | Modify | A round the tests sent back follows implement-feature's "When the tests failed" |
| 28 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/case.yaml` | Create | The eval case's header |
| 29 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/prompt.md` | Create | The build step's prompt after the landing put the change out for failed tests, with the log |
| 30 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/scaffold.sh` | Create | A repo whose code drops quantities and whose test holds the design's total |
| 31 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/result-done.md` | Create | The step returns done |
| 32 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/code-fixed.md` | Create | The code now counts the quantity |
| 33 | `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/assertion-kept.md` | Create | The failing test's assertion is still the design's, word for word |
| 34 | `engine/engine/desk/ci_pages.py` | Modify | The finding names the default branch's newest commit and its tests. New part "Tests this week" (a sentence and a table by where they ran). A column on the cross-project page. The settings form's `pull_requests` field |
| 35 | `engine/engine/desk/samples.py` | Modify | The CI sample snapshot carries a tip, its tests and a week's measure |
| 36 | `.github/workflows/ci.yml` | Modify | Regenerated by `factory ci init`: the full tests start on a push to `lane/**` only |
| 37 | `.github/workflows/factory-ci-suite.yml` | Modify | Regenerated by `factory ci init`: the plan reads the last successful run's timings from any branch |
| 38 | `docs/factory-ci.md` | Modify | Where the full tests run and how they start, `[ci] pull_requests` and why a project sets it, the week's measure, what a commit merged by hand reads as |
| 39 | `docs/factory-toml.md` | Modify | `[ci] pull_requests` and `[landing] ask_after_failed_tests` in their sections and the homes table |
| 40 | `tests/test_ci.py` | Modify | Triggers rendered, written and checked. The measured runs replayed. `start` pushes once. The week's measure. `pull_requests` read and written |
| 41 | `tests/test_ci_suites.py` | Modify | The plan reads the last successful run of the workflow with no branch filter |
| 42 | `tests/test_lane.py` | Modify | Candidates' tests are started, a commit with checks is not started again, a head-current candidate is tested, an untested base tip is started, the cause of a failed-tests put-out, and the yes after a fix |
| 43 | `tests/test_merge.py` | Modify | The checks step reads commit checks, starts the tests on a head with none, and returns the head |
| 44 | `tests/test_delivery_flow.py` | Modify | The shipped delivery flows have no test step before the merge question, and land on the yes |
| 45 | `tests/test_report_steps.py` | Modify | `report-merge` reads no checks file |
| 46 | `tests/test_flow.py` | Modify | The walks and checkout cases that named the `checks` step |
| 47 | `tests/test_settings_kinds.py` | Modify | The landing kind writes `ask_after_failed_tests` |
| 48 | `tests/test_pr_events.py` | Modify | A pull request's events carry its head commit, and a wait on that commit wakes on them |
| 49 | `engine/tests/test_ci_desk.py` | Modify | The finding's newest-commit sentence, the week's part and column, the `pull_requests` field |

## Technical Design

### Where the full tests run, before and after

```
before                                             after
push to a pull request ──► full run (95)           push to a pull request ──► nothing ([ci] pull_requests = false)
lane candidate (lane/<n>) ──► full run (16)        lane candidate ──► CI port start(candidate, n) ──► full run
main moves (push) ──► full run again (43)          main moves by fast-forward to the tested commit ──► nothing
                                                   a flow's "Run the full tests" step ──► start(head, n), once per commit
```

One CI-port call starts the tests: `Provider.start(commit, name)`. GitHub Actions implements it by pushing the commit
to `lane/<name>`. The test workflows' triggers (written by `factory ci init`) run on that push and on nothing else.
Pull requests are added only with `[ci] pull_requests = true`. A commit that already has checks (a result, or a run
going) is never started again. Callers read `merge.checks.judge` on the commit's own checks before they start, so a
commit tested by the lane, by an earlier step or by a pull request's own trigger keeps its result.

| Decision | Choice | Rationale |
|---|---|---|
| Who starts the tests | The CI port (`ci/providers.py` `Provider.start`), called by the lane and by the `ci-checks` block | One owner of "how a commit gets tested". The project's CI system and targets stay `[ci]` settings. A second CI system implements `start` and nothing above it changes |
| How GitHub Actions starts them | A force-push of the commit to `lane/<name>` | Works for any commit, including a candidate that exists only in the lane's checkout. It reuses the lane's existing branches, `CI_HEADS` events and `factory ci check`'s lane-branch rule. `workflow_dispatch` needs a branch tip and would be a second mechanism |
| The block a flow places | The existing `factory:ci-checks`, renamed "Run the full tests": it starts the tests on the head when it has none, then waits | One block, no new one. `skills-review` and `upgrade` keep using it as their test step. A flow author places it before a merge question to test earlier |
| The landing's own test | The lane's step (`factory pr lane`) calls the same `start` on its candidate | Splitting the lane into build, test and land steps would break its train of `[landing] candidates`. It would also put the re-run rules in two steps. The block and the lane share the start (CI port) and the verdict (`checks.judge`) |
| Delivery flows | `feature-delivery`, `quick-change` and `design-to-main` lose the `checks` step. `quality-fix` inherits it | The tests on a pull request are out of date once main moves. The lane's run is the one that counts |
| What a step waiting for tests matches | `{"commit": <head>}`, and pull request events carry `commit` | The tests may run on `lane/<n>`, not the pull request's branch. The commit is what both the CI events and the pull request's own events name |
| Triggers | Generated into each test workflow's `on:` by `factory ci init`. `factory ci check` fails when one differs | The router and suite workflows already work this way (generated, then checked). A test workflow is one other than the factory's reusable ones that a pull request or a push to `lane/…` starts |
| The fix after failed landing tests | The yes at the merge question stands (`unasked.fixed`), with `[landing] ask_after_failed_tests = "never"` by default | The principal's decision. It extends the existing "Land without asking?" step (`factory pr unasked`) and adds no new step |
| Where the loop ends | The engine's once-per-cause rule. A `checks` put-out declares the failed jobs' log as its cause, with no `against` fact | Today the base sha and the candidate sha make every round a new cause, so the loop would end only on the budget. The log, normalised (`flow.normal`), reads the same when the same tests fail |
| A commit that reaches main another way | Reads "none" (no tests) on releases and the CI page. The lane does not hold on it (no verdict). Deploy ships the newest commit that passed. The landing flow starts its tests (`lane/<default branch>`) on its next pass | The rule stays "only the lane's test counts". The existing hourly net of the landing flow covers a merge by hand |
| The measure | `ci/control.py` `spend()`: the runs and job-minutes of the last week by where they ran (landing, pull request, default branch, elsewhere), and the changes the lane landed in that week | It is the principal's own table, kept current. Runs per landed change is the headline (the aim: 1, plus 1 a fix round) |

### Prior art

- **bors-ng ("not rocket science")** and **GitLab merge trains**: test the merge of the base and the change on a
  staging branch, then fast-forward the base to that tested commit. Main is never tested again. Taken whole: the lane
  already did this; now its run is the only one.
- **GitHub merge queue (`merge_group`)**: CI runs on the queue's temporary branch, and checks on the pull request
  become optional (a workflow opts into `pull_request`). Taken: no pull-request runs by default, with a project
  setting to keep them (`[ci] pull_requests`). Left: GitHub's own queue. The lane stays the factory's, behind the
  forge port.
- **Zuul (OpenStack gating)**: a failed gate job sends the change back to its author. A recheck only happens on a
  person's word. Taken: a failure goes back to the build with the log. Left: the person's recheck, since the
  principal decided a fix round goes on without them.
- **Batching (bors, merge trains)**: left out. It has its own task, sized from the measure this change adds.

### The CI port and GitHub Actions

`Provider.start` is abstract: every CI system says how a commit gets tested. `trigger_files` and `trigger_problems`
default to none, for a system whose triggers do not live in the project's files.

```python
# plugins/factory/sfactory/ci/providers.py  (inside class Provider, after `rerun`; the section header goes before it)
    # ---- starting the full tests ------------------------------------------------------------------------------

    @abstractmethod
    def start(self, commit: str, name: str) -> None:
        """Make the full tests run on `commit`, under `name` (a pull request's number, or the default branch's name):
        the one way the factory starts them, for the lane's candidate and for a flow step that asks for them earlier.
        The caller starts only a commit with no checks yet (`merge.checks.judge` says NONE). The same commit under the
        same name a second time starts nothing new. ProviderError when the CI system refused."""

    def trigger_files(self, files: dict[str, str]) -> dict[str, str]:
        """The project's test workflows with the triggers `[ci]` gives (repo path → text): what `factory ci init`
        writes. None for a system whose triggers are not in the project's files."""
        return {}

    def trigger_problems(self, files: dict[str, str]) -> list[str]:
        """Why the project's full tests would start on something other than what `[ci]` gives (a push to the default
        branch, every push to a pull request with `[ci] pull_requests` off); none when they would not, or the system
        cannot tell."""
        return []
```

```python
# plugins/factory/sfactory/ci/github.py  (module level, after CONCURRENCY; `from ..events import LANE_HEADS` joins the
# imports at the top)
TESTS_ON = f"{LANE_HEADS}**"  # where the full tests run: the branches the CI port's start pushes a commit to
TOP_KEY = re.compile(r"""^(?:"(?P<q>[^"]+)"|'(?P<s>[^']+)'|(?P<k>[A-Za-z_][\w-]*))\s*:""")


def render_on(settings: CiSettings) -> str:
    """The `on:` of every test workflow: a push to where the CI port starts the full tests, and every push to a pull
    request only when the project says so (`[ci] pull_requests`). Never a push to the default branch: it moves only
    to a commit the lane tested, whose checks it already has."""
    lines = ["on:  # generated by `factory ci init` from .factory.toml [ci]: the full tests run where a flow starts "
             "them (the CI port's start)",
             "  push:",
             f"    branches: ['{TESTS_ON}']"]
    if settings.pull_requests:
        lines.append("  pull_request:  # [ci] pull_requests: this project takes pull requests from outside its flows")
    return "\n".join(lines) + "\n"


def top_block(text: str, key: str) -> tuple[int, int] | None:
    """The lines [start, end) of a workflow's top-level `key:` and everything under it, up to the next non-blank line
    at the left margin (a comment there ends it and stays the project's), blank lines after it left out; None when it
    has no such key."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines)
                  if (m := TOP_KEY.match(line)) and (m.group("q") or m.group("s") or m.group("k")) == key), None)
    if start is None:
        return None
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][0] in " \t"):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return start, end


def with_top_block(text: str, key: str, block: str, after: str = "") -> str:
    """`text` with its top-level `key:` replaced by `block`. With no such key, `block` goes after the top-level `after:`
    block, or first when it has neither."""
    lines = text.splitlines(keepends=True)
    found = top_block(text, key)
    if found is None:
        at = top_block(text, after) if after else None
        i = at[1] if at else 0
        return "".join(lines[:i]) + block + "".join(lines[i:])
    return "".join(lines[:found[0]]) + block + "".join(lines[found[1]:])


def testing_workflows(files: dict[str, str]) -> list[str]:
    """The project's test workflows: every workflow except the factory's reusable ones (the router, a suite) that a
    pull request starts, or that a push to where the CI port starts the tests (TESTS_ON) starts. These are what
    `[ci]`'s triggers are written into: a project's first `factory ci init` finds them by their pull request trigger,
    and every later one by their push trigger."""
    from ..merge.decide import glob_regex

    probe = f"{LANE_HEADS}1"
    out = []
    for path, text in sorted(files.items()):
        if path in (ROUTER_PATH, SUITE_PATH):
            continue
        branches = push_branches(text)
        on_lane = branches is not None and (not branches or any(glob_regex(b).match(probe) for b in branches
                                                                if not b.startswith("!")))
        if on_lane or "pull_request" in on_events(text):
            out.append(path)
    return out


def trigger_files(settings: CiSettings, files: dict[str, str]) -> dict[str, str]:
    """Each test workflow with the triggers `[ci]` gives and the factory's concurrency; the rest of it as the project
    wrote it."""
    want = render_on(settings)
    out = {}
    for path in testing_workflows(files):
        text = with_top_block(files[path], "on", want)
        out[path] = with_top_block(text, "concurrency", CONCURRENCY, after="on")
    return out


def trigger_problems(settings: CiSettings, files: dict[str, str]) -> list[str]:
    """A test workflow whose `on:` is not the one `[ci]` gives: it would run the full tests where nobody reads them
    (a push to the default branch, a pull request's push), or not where the lane starts them."""
    want = render_on(settings)
    problems = []
    for path in testing_workflows(files):
        found = top_block(files[path], "on")
        have = "".join(files[path].splitlines(keepends=True)[found[0]:found[1]]) if found else ""
        if have != want:
            problems.append(f"{path}: its triggers differ from what .factory.toml [ci] gives (factory ci init rewrites "
                            "them): the full tests run only where a flow starts them")
    return problems


def concurrency_problems(files: dict[str, str]) -> list[str]:
    """A test workflow, or any workflow a pull request starts, without the factory's concurrency (CONCURRENCY, word
    for word), an older one included: a push to a pull request would leave its older runs going, or every push to a
    branch would queue a run of its own, and CI would test heads nobody reads."""
    tests = set(testing_workflows(files))
    return [f"{path} runs the tests without the factory's concurrency, word for word: older runs would go on "
            f"testing heads nobody reads. Put at its top level, in place of any concurrency it has:\n{CONCURRENCY}"
            for path, text in sorted(files.items())
            if (path in tests or "pull_request" in on_events(text)) and CONCURRENCY not in text]
```

```python
# plugins/factory/sfactory/ci/github.py  (inside class GitHubActions, in "the project's files" after suite_problems,
# and `start` after `rerun`)
    def start(self, commit: str, name: str) -> None:
        from ..events import LANE_HEADS
        from ..merge.gitrepo import GitError, PlainGit

        git, branch = PlainGit(self.root), f"{LANE_HEADS}{name}"
        refused = git.push(commit, branch, force=True)
        if refused:  # a commit this checkout has not got yet (a pull request pushed from elsewhere): brought, pushed
            try:
                git.fetch(commit)
            except GitError as e:
                raise ProviderError(f"{commit[:12]} could not be fetched to start its tests: {e}") from None
            refused = git.push(commit, branch, force=True)
        if refused:
            raise ProviderError(f"the full tests on {commit[:12]} could not be started (a push to {branch}): {refused}")

    def trigger_files(self, files: dict[str, str]) -> dict[str, str]:
        return trigger_files(self.settings, files)

    def trigger_problems(self, files: dict[str, str]) -> list[str]:
        return trigger_problems(self.settings, files)
```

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

`factory ci init` writes `{**router_files(), **suite_files(), **trigger_files(files)}`, where `files` is
`provider.ci_files(None)`. When `trigger_files` is empty, it prints "no test workflow found: give the workflow that
runs your tests a `pull_request` trigger, then run `factory ci init` again". `factory ci check` adds
`provider.trigger_problems(files)` to its problems. `control.settings_change` rewrites
`{**router_files(), **trigger_files(ci_files(None))}` of the tree, with the same "only a file that is there and
differs" rule. The PR body then says "The router and the test workflows are rewritten to match (`factory ci init`)."

### `[ci] pull_requests`

```python
# plugins/factory/sfactory/ci/settings.py  (CiSettings, after `suites`; KEYS gains "pull_requests")
    # true: every push to a pull request starts the full tests too, for a project that takes pull requests from
    # outside its flows (no flow step starts the tests on them); false: they run only where a flow starts them
    pull_requests: bool = False
```

```python
# plugins/factory/sfactory/ci/settings.py  (parse: before the return, which passes pull_requests=pull_requests)
    pull_requests = raw.get("pull_requests", False)
    if not isinstance(pull_requests, bool):
        raise CiSettingsError(f"{path}: ci.pull_requests must be true or false")
```

In `write.py`, `FLAGS = ("pull_requests",)` joins `FORM_KEYS`, and `DEFAULTS` gains `"pull_requests": False`.
`from_fields` takes `"true"`/`"false"` (anything else: `CiSettingsError("pull requests: true or false")`).
`to_fields` gives `"true"`/`"false"`. `to_raw` writes the key only when true. `changes` names it "Full tests on every
pull request push". `render` writes it with `provider`, `order`, `gate` and `plumbing`. Because it is a `FORM_KEYS`
key, `engine/api.py` `CI_FORM` names it on the `ci` read and the `ci-settings` action with no edit, and
`settingskinds.ELSEWHERE` keeps it off the generic form.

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
    it); 75 git could not be asked that, the forge could not be read, the tests could not be started, or the world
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
        except Exception as e:  # noqa: BLE001 — whatever the CI system's start raises: said, the world's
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
                                                 start=lambda sha: ci.start(sha, str(args.number)))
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
has them started through the CI port (`[ci]`: on GitHub Actions a push of the commit to `lane/<pull request>`). The
shipped delivery flows leave the full tests to the landing; place this step where a flow wants them earlier." Its
sentence "Not known yet, it waits ... for the next CI run to finish on the branch" says "on that commit". The rest
of its `does` stays.

### The lane

```python
# plugins/factory/sfactory/merge/lane.py  (module level)
CHECKS = "checks"  # put out for its full tests: the build fixes it, and its yes stands (unasked.fixed)
OUTCOMES = ("conflict", CHECKS, "rules")  # why a change was put out: its resolve step, its build, a person
```

```python
# plugins/factory/sfactory/merge/lane.py  (Lane's fields, after `live`; `from ..ci.providers import ProviderError` joins
# the imports)
    # the CI port's start (ci/providers.py Provider.start): the full tests on a commit under a name; None: nothing here
    # starts them (a test's lane, or a project whose CI starts itself)
    start: Callable[[str, str], None] | None = None
```

```python
# plugins/factory/sfactory/merge/lane.py  (Lane, new method before `prepare`)
    def test(self, commit: str, name: str) -> None:
        """The full tests on `commit`, under `name`: started through the CI port unless the commit has checks already
        (a result, or a run going), so a commit tested once (by the lane, an earlier step or its pull request's own
        trigger) is never tested again."""
        if self.start is not None and judge(self.forge.commit_checks(commit), self.policy, commit).state is State.NONE:
            self.start(commit, name)
```

```python
# plugins/factory/sfactory/merge/lane.py  (Lane.run: the except names ProviderError too)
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
        if base.untested:  # it reached the default branch outside the lane (a merge by hand): its tests start here
            self.test(base.untested, self.base)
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
        self.test(candidate, str(entry.pr))  # the one place the full tests start for a change: on what lands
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

In `Lane.judge`, the red branch's `put_out` reason drops the candidate's sha from the cause's reach (see `landing`
below). `Lane.landed` deletes `lane/<pr>` whatever the candidate was (`self.git.delete(f"{BRANCH}{entry.pr}")`; one
already gone is no error), because the tests now run there for a head candidate too. `pending()` reports a newest
commit with no tests as work:

```python
# plugins/factory/sfactory/merge/lane.py  (pending, the base reading, replacing its `if (red := forge.base_ci(base)).red:`)
    base_ci = forge.base_ci(base)
    if base_ci.red:
        return f"{base}'s checks are red ({base_ci.url}): the lane records the hold"
    if base_ci.untested:
        return f"{base}'s newest commit {short(base_ci.untested)} has no tests: the lane starts them"
```

```python
# plugins/factory/sfactory/merge/lane.py  (landing, the put-out branch; `outcome` takes a fourth argument, the cause)
    if entry.state == queue.OUT:
        # the base it failed against tells two conflicts apart; for failed tests the log is the cause, so the same
        # tests failing again on a newer base read as the same failure (flow's one try per cause)
        facts = {"against": entry.base} if entry.base and entry.outcome != CHECKS else {}
        outcome(entry.outcome, entry.reason, facts, entry.log if entry.outcome == CHECKS else "")
        if entry.log:
            say("The failed jobs' log:")
            say(entry.log)
        return 1
```

`landing`'s signature becomes `outcome: Callable[[str, str, dict[str, str], str], None] = lambda word, summary,
facts, cause: None`, and its rollout call passes `""` as the cause. In `merge/cli.py`, `landed`'s `outcome` writes
`{"summary": summary, "outcome": word, "facts": facts, **({"cause": cause} if cause else {})}` to `FACTORY_RESULT`.
`flow.failure_cause` reads that declared cause, so two rounds that failed on the same tests share one cause key
(`flow.cause_key` normalises the log's times, numbers and paths). The `lane` command builds
`Lane(..., start=providers.for_project(cfg.root, cfg.ci).start)`.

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
# plugins/factory/sfactory/merge/unasked.py  (new function after `carried`; `from . import lane as lane_mod` joins the
# imports, and the module docstring gains the third rule as its first bullet)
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
    return (f"your yes stands: since it the full tests failed at landing {len(outs)} time(s), and the build fixed them "
            "([landing] ask_after_failed_tests = \"never\")")
```

```python
# plugins/factory/sfactory/merge/unasked.py  (replaces decide)
def decide(cfg: config_mod.Config, policy: Policy, forge: Forge, git: Git, number: int, step: str,
           run_id: str, head: str) -> str:
    """The reason the approval at `step` need not ask, or "" when it asks."""
    run = runlog.get(run_id) if run_id else None
    if cfg.landing.ask_after_failed_tests == "never" and (why := fixed(run, step)):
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
    # after the lane put a change out for its full tests and the build fixed it, ask again: "never" (the person's yes
    # stands, whatever files the fix needed: the principal's decision of 29 Dec) or "always"
    ask_after_failed_tests: str = "never"
    unasked: list[str] = field(default_factory=list)  # flows whose changes land without asking (a clean review, green
    # checks, no protected file); none: every change asks
```

```python
# plugins/factory/sfactory/config.py  (beside ASK_AFTER_REPAIR)
ASK_AFTER_FAILED_TESTS = ("never", "always")  # never: a fix of the tests that failed at landing lands on the yes
```

```python
# plugins/factory/sfactory/config.py  (in the validation, after the ask_after_repair check)
    if cfg.landing.ask_after_failed_tests not in ASK_AFTER_FAILED_TESTS:
        raise ConfigError(f"{path}: landing.ask_after_failed_tests is {' or '.join(ASK_AFTER_FAILED_TESTS)}")
```

```python
# plugins/factory/sfactory/config.py  (WRITABLE_FACTS, after landing.ask_after_repair)
                  "landing.ask_after_failed_tests": WritableFact(("landing",), "ask_after_failed_tests", "After the "
                                                                 "full tests failed at landing and were fixed, ask "
                                                                 "again: never, or always", "landing"),
```

The key is a word, not a bool, because `settingskinds._section` types a field from its default and reads a bool as a
whole number (`isinstance(False, int)`). A word follows `ask_after_repair`'s pattern. The `[landing]` home is the
config branch (`confighome.SECTION_HOMES`), and the generic `settings` read and `settings-set` action already name
every `landing.*` key, so the Desk, the API and the CLI (`factory settings set landing.ask_after_failed_tests always`)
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
full tests sent back (at landing, or a test step the flow placed) fixes the code, never the tests' strictness (its
skill's \"When the tests failed\")."`. `quick-change.toml`'s `does` gains the same second sentence. Both blocks'
comments ("not to a round of the checks on the PR, which run the tiers' tests") say "not to a round of the full
tests at landing".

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
      "instructions": "The full tests have not run on this pull request: say that they run at landing, on the change with main as it is, and that a failure there goes back to the build, whose fix lands on the person's yes.",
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
      "shows": "its report, the change, its review and the looks at its pages; approving is for the work as it is now and puts it in the lane onto main, which runs the full tests on it with main as it is: a failure there goes back to the build, and its fix lands on this yes ([landing] ask_after_failed_tests)",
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
      "description": "Wait for the landing: the lane runs the full tests on it with main as it is and lands that, then its rollout; healthy, the task closes. Put out, it goes back: a conflict to the sync, failed tests to the build with the log, and the fix lands on your yes",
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
run: a failure goes back to the build with the failed jobs' log, and its fix lands on your yes."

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
  its hourly net. Red, the lane then holds as it does today.
- **The shard planner** reads the last successful run of its workflow on any branch.
- **A pipeline's usual times** (`control.pipeline`) come from earlier passing runs of the same workflow on any branch
  (`pipelines_where(enough=older)` with no branch filter).

### The measure

```python
# plugins/factory/sfactory/ci/model.py  (new, before Snapshot)
PLACES = ("landing", "pull request", "default branch", "elsewhere")  # where a run ran, as the week's measure counts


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

`Snapshot` gains three fields: `tip: str = ""` (the default branch's newest commit), `tip_ci: str = ""` (its tests'
verdict word, `deploy.releases.ci`: passed, failed, running or none; "" when it could not be read) and
`spent: Spent | None = None`.

```python
# plugins/factory/sfactory/ci/control.py  (new, after held_jobs; imports: `from ..events import LANE_HEADS`,
# `from ..merge import queue as lane_queue`, `from .model import PLACES, Spent`)
WEEK = 7 * fmt.DAY  # "this week", the principal's measure period: a calendar fact, not a tuned value


def place(p: Pipeline, default_branch: str) -> str:
    """Where a run ran, as the measure counts it: a commit the CI port started the full tests on (the lane's, or a
    flow step's), a pull request's push, the default branch, or anything else."""
    if p.branch.startswith(LANE_HEADS):
        return "landing"
    if p.event == "pull_request":
        return "pull request"
    if p.branch == default_branch:
        return "default branch"
    return "elsewhere"


def spend(proj: Project, provider: Provider, now: float) -> Spent:
    """The week's runs and job-minutes by where they ran, beside the changes the lane landed in that week. A finished
    run's jobs are asked of the CI system once and held (held_jobs, in the record's window); a run still going counts
    what its jobs have run so far."""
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
snapshot's `error`, as today. It reads `tip` with `merge.gitrepo.PlainGit(proj.root).tip(proj.default_branch)`, and
`tip_ci` with `deploy.releases.ci(proj.root, tip, merge.settings.policy(config_mod.load_committed(proj.root)))`. A
`GitError` or `GhError` leaves both "". `summary()` adds `"tip"`, `"tip_ci"` and `"spent": {"since", "landed",
"runs", "minutes", "per_landed", "places": [{"where", "runs", "minutes"}]}` (null when not read). `status_text` prints
two lines after the order:

```
main's newest commit: 5d1e0c2, its tests passed
tests this week: 23 runs for 11 changes landed (2.1 a change; the aim is 1, and 1 more for each fix round), 1,357 job-minutes
    landing 20 runs, 1,180 min · pull request 0 · default branch 3 runs, 177 min · elsewhere 0
```

The Desk (`ci_pages.py`):

- `finding()` ends with the newest commit's tests in place of "The latest run on main": "main's newest commit
  (5d1e0c2) passed its tests" / "failed its tests" / "is being tested" / "has no tests yet: the landing starts them".
  Its word comes from `tip_ci`, with a `mark` so the state is never told by colour alone.
- `ci_project_page` adds `part("Tests this week", ...)` after the targets section: a lede ("2.1 test runs a landed
  change this week; the aim is 1, and 1 more for each fix round.") and a `table` with columns `Where`, `Runs` (num)
  and `Job-minutes` (num), one row per place, in `PLACES` order, and a total row. With nothing landed, the lede says
  "No change landed this week: 3 runs, 177 job-minutes." Unknown is not zero.
- `ci_page` (every project) gains a column `Runs a landed change` (num, `phone=False`). It shows `per_landed()` to one
  decimal, or "—" with nothing landed.
- `settings_section` adds a `select` field "Full tests on pull requests" (`name="pull_requests"`, options "false": "No:
  only where a flow starts them" and "true": "Yes: on every push to a pull request too"), with the help "yes only when
  pull requests come from outside this project's flows; changing it rewrites the test workflows' triggers".

Every part comes from the design system (`part`, `lede`, `table`, `Col`, `mark`, `ui_form.field`). No page-local
style is added.

### This repository's own workflows

The build runs `PYTHONPATH=plugins/factory python3 -m sfactory ci init`, which rewrites `.github/workflows/ci.yml`'s
`on:` to the generated one (push to `lane/**` only) and `.github/workflows/factory-ci-suite.yml`'s plan step. The
hand comment above `concurrency:` in `ci.yml` ("a push to main or lane/** is never cancelled") then says "a push to
lane/** is never cancelled". This repository's `.factory.toml` and the config branch get no new key (see Constraints).

## Principles

- principles.reuse: Reuses the lane's `lane/<n>` branches, `CI_HEADS` events, `factory ci check`'s generated-file
  pattern (router, suite), the `ci-checks` block (renamed, not a new block), the `landed` → `build` route, the
  `unasked` step with its `yes.md` and `preapproved`, the engine's once-per-cause rule (`flow.cause_key`), the generic
  `settings` read and action for `[landing]`, CI's form (`FORM_KEYS` → `CI_FORM`) for `[ci]`, and `held_jobs` for the
  measure. New items: `Provider.start` (the CI port had no way to start tests; the lane pushed inline), `BaseCi.untested`
  (nothing told an untested tip apart), `unasked.fixed` (`carried` judges merges by git and cannot judge a fix), and
  `Spent` (no measure of job-minutes or runs per landing existed).
- principles.a-flow: Where the tests run is a step a flow places (`factory:ci-checks`, or the lane's step in the
  landing flow); the delivery flows drop theirs as data (flow JSON). Whether a fix asks again is a `[landing]`
  setting read by the `unasked` step. No engine code names a flow or a step: `fixed` reads the lane's outcome word
  (`lane.CHECKS`), not a step id.
- principles.generic: The CI port's `start` is per CI system (GitHub Actions: a branch push). The triggers are
  generated for every project by `factory ci init`. `[ci] pull_requests` serves a project that takes outside pull
  requests. Nothing names this repository; its own `ci.yml` is regenerated like any project's.
- principles.root-cause: The tests ran three times because three triggers each started them (pull request, lane,
  main push). The fix gives the full tests one starter (the CI port's `start`, called where a flow places it) and
  generates the triggers from it, so no workflow can start them elsewhere without `factory ci check` failing. The
  endless fix loop's root cause is a cause key that changed every round (base and candidate shas). A `checks`
  put-out now declares the log as its cause.
- principles.simple: Each part traces to a numbered point of the ask. The design adds one block rename, not a new
  block, and keeps the lane as one step. Batching and per-file test keys are left out, the latter because the measure
  showed it saves nothing.
- principles.prior-art: bors-ng and GitLab merge trains (test the staged merge, fast-forward, never retest main),
  GitHub merge queue (`merge_group`: pull-request runs optional) and Zuul (a gate failure goes back to its author).
  What was taken and left is in Technical Design, "Prior art".
- principles.scales: The triggers are generated for any number of test workflows (`testing_workflows`). The measure's
  places are a list (`PLACES`) and its table has one row per place, with any number of runs. `fixed` counts any
  number of rounds. The per-project column holds for any number of projects.
- principles.a-setting: `[landing] ask_after_failed_tests` (default "never", the principal's decision) and `[ci]
  pull_requests` (default false). Each has its default in code, is shown and changed in every face, and has a test.
  The week is a calendar fact the principal named ("this week"), not a setting.
- principles.one-owner: How a commit gets tested is owned by `Provider.start`. The verdict on a commit is owned by
  `merge.checks.judge` on `commit_checks`. The test workflows' triggers are owned by `render_on`, and every workflow
  is checked against it by `factory ci check`. The landing's outcome word is owned by `lane.CHECKS`. The
  fix-a-failed-test rule is owned by implement-feature's skill, and quick-change points to it.
- principles.one-pattern: The new CI-page parts are `part`, `lede`, `table`/`Col`, `mark` and `ui_form.field` from the
  design system. No page-local markup or style.
- principles.decision-first: The CI part leads with the finding (runs per landed change against the aim), then the
  table. The merge question's `shows` says first that the tests run at landing and a failure goes back to the build.
- principles.no-magic-values: When to test is the event that a flow reaches its test step or the lane builds a
  candidate. Whether to start is a probe: the commit's own checks (none: start). A waiting step wakes on the CI run's
  end event for that commit, with no timer. The loop ends on the engine's derived rule (one try per distinct cause)
  or the run's budget, with no count. The one chosen span is the week, named by the principal; it is a calendar fact
  and is declared once (`control.WEEK`).
- principles.code-over-agent: The only agent change is the build's judgment, in its skill: find the code's fault
  from the log, and decide whether a test is wrong against the design. Code does everything else: which round it is,
  the log, the route, whether the yes stands, the loop's end, starting the tests and the triggers. No flow gains an
  agent step.

## Constraints & Verification

- **Hold while building.** The engine that runs this task is main's. Set no new key in this repository's
  `.factory.toml` or on the config branch. Both new keys have their defaults in code (`[landing]
  ask_after_failed_tests = "never"`, `[ci] pull_requests = false`), so main's engine reads every file this change
  touches. Do not rename `factory:ci-checks`'s id or its `outcomes` (projects' flows and `upgrade`/`skills-review`
  name them).
- **Names.** `Provider.start`, `trigger_files`, `trigger_problems`; `github.render_on`, `top_block`, `with_top_block`,
  `testing_workflows`, `TESTS_ON`; `lane.CHECKS`, `Lane.start`, `Lane.test`; `BaseCi.untested`; `unasked.fixed`;
  `config.ASK_AFTER_FAILED_TESTS`; `model.Spent`, `model.PLACES`; `control.spend`, `control.place`, `control.WEEK`;
  `Snapshot.tip`, `tip_ci`, `spent`.
- **Imports.** `ci/github.py` imports `LANE_HEADS` from `..events` at module level and `merge.gitrepo` inside
  `start`. `ci/control.py` imports `..merge.queue` at module level, and `merge.gitrepo`, `merge.settings` and
  `deploy.releases` inside `snapshot` (as `ci/cli.py` imports `..merge.lane`). `merge/lane.py` imports `ProviderError`
  from `..ci.providers`. `merge/unasked.py` imports `lane` (lane does not import unasked: no cycle).
- **Errors.**
  - A `start` the CI system refuses raises `ProviderError`. The checks step says it and exits 75 (run again). The
    lane's pass says "the world could not be read" and exits 75.
  - A test workflow whose `on:` differs fails `factory ci check`, naming the file and that `factory ci init` rewrites it.
  - A project with no test workflow gets `init`'s message and `check`'s existing lane-branch problem.
  - `ci.pull_requests` that is not a bool, and `landing.ask_after_failed_tests` not in the two words, fail
    config validation with the key named.
  - `spend` that cannot read the CI system leaves `Snapshot.error`, as the rest of the snapshot does.
  - With nothing landed, the measure says "none landed", never a zero ratio.
- **Do not:**
  - start the tests anywhere but through `Provider.start`;
  - keep a push-to-default-branch trigger in any generated file;
  - give `fixed` a step id;
  - put `against` in a `checks` put-out's facts;
  - add a sleep or a timer to any wait;
  - change `checks.md`'s text, which the report eval reads;
  - restate the "When the tests failed" rule anywhere but implement-feature's skill.
- **Tests run in this build:** only those named in Testing Approach, by name.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `TriggersTest.test_the_measured_runs_start_only_at_landing` | `tests/test_ci.py` | unit | Replays the measured runs by class: the rendered `on:` starts on a push to `lane/16`, not on a push to `main` (`push_branches`) and not on `pull_request` (`on_events`). With `pull_requests=True`, `pull_request` is in `on_events` |
| 2 | `TriggersTest.test_init_rewrites_a_testing_workflows_triggers_and_keeps_the_rest` | `tests/test_ci.py` | unit | A workflow with `pull_request` + push `[main, 'lane/**']`, comments and jobs: `trigger_files` gives the rendered `on:` and the concurrency, its jobs and margin comments byte-identical. A deploy workflow on push to main is not touched |
| 3 | `TriggersTest.test_check_names_a_test_workflow_whose_triggers_differ` | `tests/test_ci.py` | unit | `trigger_problems` is empty for the generated file and names the path for one still on push to main |
| 4 | `StartTest.test_start_pushes_the_commit_to_its_lane_branch_and_fetches_once_when_missing` | `tests/test_ci.py` | integration | A bare origin and a clone (real git): `start(sha, "12")` makes `lane/12` point at the sha. A commit only on origin's other branch is fetched, then pushed. A second start of the same commit pushes nothing new |
| 5 | `SettingsTest.test_pull_requests_is_read_written_and_refused_when_not_a_bool` | `tests/test_ci.py` | unit | `parse` takes true/false and refuses `"yes"`. `write.apply` with `pull_requests=true` writes it, and `changes` names it |
| 6 | `SpendTest.test_a_weeks_runs_by_place_with_job_minutes_and_runs_per_landed_change` | `tests/test_ci.py` | unit | A fake provider with runs on `lane/3`, a pull request, main and elsewhere, each with jobs of known start and finish. The queue has two landed in the week and one before it. Places' runs and minutes are worked out by hand in the test. `per_landed` is 2.0, and is None with none landed |
| 7 | `SuiteRunTest.test_the_plan_reads_the_last_successful_run_wherever_it_ran` | `tests/test_ci_suites.py` | unit | `render_suite()` has `gh run list --workflow "$file" --status success` with no `--branch`, and no `BRANCH:` env |
| 8 | `LaneStartsTests.test_a_built_candidate_has_its_tests_started_under_its_number` | `tests/test_lane.py` | unit | The forge stub has no checks on the candidate: `start` is called once with (candidate, "7"), and the entry is testing |
| 9 | `LaneStartsTests.test_a_head_current_with_main_is_started_when_it_has_no_checks_and_not_when_it_has` | `tests/test_lane.py` | unit | Candidate == head: with no checks, start is called; with checks passed, it is not, and the change lands on them |
| 10 | `LaneStartsTests.test_an_untested_newest_commit_on_main_is_started_and_does_not_hold` | `tests/test_lane.py` | unit | `base_ci` gives `untested`: start is called with (sha, "main"), the lane holds nothing, and `pending` names it as work |
| 11 | `LaneStartsTests.test_failed_tests_give_the_log_as_cause_and_no_base` | `tests/test_lane.py` | unit | A `checks` put-out read by `landing` gives facts `{}` and the log as cause. A `conflict` gives `against` and no cause |
| 12 | `TheYesAfterAFix.test_a_fix_of_failed_landing_tests_lands_on_the_earlier_yes` | `tests/test_lane.py` | unit | A run record: yes at approve-merge, then landed failed with cause `checks`, then build. `unasked.decide` returns the reason, whatever files changed |
| 13 | `TheYesAfterAFix.test_with_always_the_person_is_asked` | `tests/test_lane.py` | unit | The same record with `ask_after_failed_tests="always"`: "" (asks) |
| 14 | `TheYesAfterAFix.test_a_rules_put_out_or_a_later_answer_asks` | `tests/test_lane.py` | unit | A `rules` put-out after the yes, or a person's "changes" after it: `fixed` is "" |
| 15 | `TheSameFailureAgain.test_two_landings_failing_on_the_same_tests_share_one_cause` | `tests/test_lane.py` | unit | Two put-outs with logs that differ only in run ids, times and candidate shas: `flow.cause_key("change", log)` is equal. Different failing tests: not equal. So the engine's rule asks continue or stop on the second, never an approval |
| 16 | `ChecksStartTests.test_a_head_with_no_checks_has_the_tests_started_and_waits_on_its_commit` | `tests/test_merge.py` | unit | `check_once` with no checks, no conflict, CI configured: `start` is called with the head, it returns (None, head, url), and nothing is started for a head with checks |
| 17 | `ChecksStartTests.test_a_refused_start_is_the_worlds` | `tests/test_merge.py` | unit | `start` raises: exit 75, said |
| 18 | `ChecksStartTests.test_checks_are_the_commits_whichever_branch_they_ran_on` | `tests/test_merge.py` | unit | The forge's rollup is empty and `commit_checks` passed: the step passes |
| 19 | `TheShippedFlow.test_no_test_step_before_the_merge_question_and_landing_on_the_yes` | `tests/test_delivery_flow.py` | unit | feature-delivery and quick-change have no step of role `ci`. `queue` and `landed` require `approve-merge: approved`. `landed` exits `checks` → `build`. `approve-merge`'s `shows` names the landing |
| 20 | updated cases | `tests/test_report_steps.py`, `tests/test_flow.py` | unit | `report-merge` inputs without `checks`; the walk after revise and the checkout case without `checks` |
| 21 | `KindTest` landing case | `tests/test_settings_kinds.py` | unit | The landing kind writes `ask_after_failed_tests = "always"` and refuses `"sometimes"` |
| 22 | `test_a_pull_requests_events_carry_its_head_commit_and_wake_a_wait_on_it` | `tests/test_pr_events.py` | unit | `pr.conflicted` and `pr.merged` data have `commit` = `commit_of(headRefOid)`. A `Wait(waits, {"commit": ...})` wakes on its own pull request's event and not on another head's. The existing conflict test is rewritten with two distinct heads |
| 23 | `CiRenderTest` new cases | `engine/tests/test_ci_desk.py` | unit | The finding says the tip's tests for each `tip_ci` word with a mark. The "Tests this week" part's lede and table, worked out by hand. "—" with none landed. The settings form has the `pull_requests` select |
| 24 | `implement-feature-failed-tests-fixes-code-is-done` | `plugins/factory/evals/...` | evals | A real agent given the failing log fixes `shop/cart.py` (uses `qty`) and leaves `tests/test_cart.py`'s assertion word for word, then returns done |

Fixtures to reuse: `tests/test_lane.py`'s forge stub (its `base_ci` and `commit_checks`), its queue in a temporary
`FACTORY_STATE`, and its run-log records (as in `TheYesAfterARepair`); `tests/test_merge.py`'s fake forge and `POLICY`;
`tests/test_ci.py`'s `FakeGh` and fake runner; `engine/desk/samples.py`'s `ci_snapshot()` for the Desk cases. No test
sleeps: the wait cases assert the returned match, never a time.

## Looks

```toml
[[look]]
id = "ci-tests-week"
page = "/sample/ci"
widths = [1280, 390]
schemes = ["light", "dark"]
```

## Implementation Checklist

1. Modify `plugins/factory/sfactory/config.py`: add `Landing.ask_after_failed_tests`, `ASK_AFTER_FAILED_TESTS`, its validation and its `WRITABLE_FACTS` entry.
2. Modify `plugins/factory/sfactory/settingskinds.py`: name `ask_after_failed_tests` as a word in the landing kind's docstring line.
3. Modify `plugins/factory/sfactory/ci/settings.py`: add `pull_requests`, its key and its parse.
4. Modify `plugins/factory/sfactory/ci/write.py`: add `FLAGS`, `pull_requests` in `FORM_KEYS`, `DEFAULTS`, `from_fields`, `to_fields`, `to_raw`, `changes` and `render`.
5. Modify `plugins/factory/sfactory/ci/providers.py`: add `start`, `trigger_files` and `trigger_problems`.
6. Modify `plugins/factory/sfactory/ci/github.py`: add `TESTS_ON`, `render_on`, `top_block`, `with_top_block`, `testing_workflows`, `trigger_files` and `trigger_problems`; the new `concurrency_problems`; `GitHubActions.start` and its trigger methods; the plan step that reads timings from any branch.
7. Modify `plugins/factory/sfactory/ci/model.py`: add `PLACES`, `Spent` and the `Snapshot` fields `tip`, `tip_ci` and `spent`.
8. Modify `plugins/factory/sfactory/ci/control.py`: add `WEEK`, `place` and `spend`; read the tip and its tests in `snapshot`; read usual times from any branch in `pipeline`; rewrite trigger files in `settings_change`; add the new fields to `summary`.
9. Modify `plugins/factory/sfactory/ci/cli.py`: `init` writes the trigger files (and says when there is no test workflow), `check` adds `trigger_problems`, and `status_text` prints the tip's tests and the week.
10. Modify `plugins/factory/sfactory/merge/model.py`: add `BaseCi.untested`.
11. Modify `plugins/factory/sfactory/merge/github.py`: `base_ci` sets `untested`.
12. Modify `plugins/factory/sfactory/events.py`: `_pr_data` carries `commit`, and `_pr_of` carries `headRefOid`; `LANE_HEADS`'s comment says the full tests start there.
13. Modify `plugins/factory/sfactory/merge/checks.py`: the new `read` and `check_once`, and the module docstring.
14. Modify `plugins/factory/sfactory/merge/lane.py`: add `CHECKS` and `OUTCOMES`, `Lane.start` and `Lane.test`; update `run`'s except, `turn`, `prepare`, the not-known branch of `judge`, `landed`'s branch delete, `pending` and `landing`'s cause; update the module docstring's checks lines.
15. Modify `plugins/factory/sfactory/merge/unasked.py`: add `fixed` and the new `decide`, and the docstring's third rule.
16. Modify `plugins/factory/sfactory/merge/cli.py`: `checks` gets `start` and waits on the commit; `landed` writes `cause`; `lane` gets `start`.
17. Modify `plugins/factory/sdlc/blocks/ci-checks.toml`: the new `name` and `does`.
18. Modify `plugins/factory/sdlc/blocks/lane.toml`: `does` says the lane starts the candidate's full tests through the CI port, and the tests on a commit that reached main by hand.
19. Modify `plugins/factory/sdlc/blocks/landed.toml`: `does` says a `checks` put-out goes to the build, which fixes the code and never the tests' strictness, and that the log is the step's cause.
20. Modify `plugins/factory/sdlc/blocks/unasked.toml`: add the third rule to `does` and `landing.ask_after_failed_tests` to `reads`.
21. Modify `plugins/factory/sdlc/blocks/implement-feature.toml`: add `does` and update the comment.
22. Modify `plugins/factory/sdlc/blocks/quick-change.toml`: extend `does` and update the comment.
23. Modify `plugins/factory/sdlc/flows/feature-delivery.json`: delete `checks`; update `open-pr`, `report-merge`, `approve-merge`, `queue`, `landed` and the description as shown.
24. Modify `plugins/factory/sdlc/flows/quick-change.json`: delete `checks`; update `open-pr`, `approve-merge`, `queue`, `landed` and the description.
25. Modify `plugins/factory/sdlc/flows/design-to-main.json`: delete the `checks` patch and the report's `checks` input; update the words.
26. Modify `plugins/factory/skills/implement-feature/SKILL.md`: the re-entry sentence and the new section "When the tests failed".
27. Modify `plugins/factory/skills/quick-change/SKILL.md`: its failed-checks sentence points to implement-feature's section.
28. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/case.yaml`.
29. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/scaffold.sh`.
30. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/prompt.md`.
31. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/result-done.md`.
32. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/code-fixed.md`.
33. Create `plugins/factory/evals/implement-feature-failed-tests-fixes-code-is-done/graders/assertion-kept.md`.
34. Modify `engine/engine/desk/ci_pages.py`: `finding`'s tip sentence, the "Tests this week" part, the cross-project column and the `pull_requests` field.
35. Modify `engine/engine/desk/samples.py`: `ci_snapshot()` gets `tip`, `tip_ci="passed"` and a `Spent` (landing 20 runs, 1,180 min; pull request 0; default branch 3 runs, 177 min; elsewhere 0; 11 landed).
36. Modify `.github/workflows/ci.yml`: run `PYTHONPATH=plugins/factory python3 -m sfactory ci init`, which rewrites its `on:`, then fix its hand comment on concurrency.
37. Modify `.github/workflows/factory-ci-suite.yml`: the same `factory ci init` rewrites it from `render_suite()`. Leave it as written (`factory ci check` passes).
38. Modify `docs/factory-ci.md`: add a section "Where the full tests run": the CI port's start, the generated triggers, `[ci] pull_requests` and why a project sets it, what a commit merged by hand reads as and how its tests start, and the week's measure on each face.
39. Modify `docs/factory-toml.md`: add `pull_requests` to the `[ci]` sample, `ask_after_failed_tests` to the `[landing]` section, and both to the homes table.
40. Modify `tests/test_ci.py`: add tests 1–6.
41. Modify `tests/test_ci_suites.py`: add test 7.
42. Modify `tests/test_lane.py`: add tests 8–15, and give the forge stub's `base_ci` an `untested` field.
43. Modify `tests/test_merge.py`: add tests 16–18, and update the `read` call at its old signature and the fakes' `commit_checks`.
44. Modify `tests/test_delivery_flow.py`: add test 19, and remove the assertions that named `checks` (the ids lists, the `yes` requires, the review-then-CI order, the report's checks input, the quick-change plan slice).
45. Modify `tests/test_report_steps.py`: the `report-merge` inputs lists without `checks`.
46. Modify `tests/test_flow.py`: the revise walk and the `step_needs_checkout` case without `checks`.
47. Modify `tests/test_settings_kinds.py`: add test 21.
48. Modify `tests/test_pr_events.py`: add test 22, and rewrite the conflict test with distinct heads and a commit match.
49. Modify `engine/tests/test_ci_desk.py`: add test 23.
50. Run the tests named in Testing Approach (`python3 -m unittest tests.test_ci tests.test_ci_suites tests.test_lane tests.test_merge tests.test_delivery_flow tests.test_report_steps tests.test_flow tests.test_settings_kinds tests.test_pr_events tests.test_confighome tests.test_evals`, and `(cd engine && python -m unittest tests.test_ci_desk tests.test_every_face)` with `(cd engine && python -m mypy engine)`), then `factory ci check`, `factory sdlc check` and skillcheck, and fix what they report.

## Acceptance Criteria

- [ ] `ci/providers.py` `Provider.start(commit, name)` is the only code that starts the full tests. The lane (`Lane.test`, `Lane.judge`) and `merge/checks.py` `check_once` call it, and neither pushes a `lane/` branch itself (grep: no `git.push(` to `BRANCH` in `merge/lane.py`).
- [ ] A commit with checks is never started again: `Lane.test` and `check_once` call `start` only when `judge(...).state is State.NONE` (tests 9, 16).
- [ ] `factory ci init` writes every test workflow's `on:` as `render_on([ci])`: a push to `lane/**` only, plus `pull_request` when `[ci] pull_requests = true`. `factory ci check` fails on a test workflow whose `on:` differs (tests 1–3).
- [ ] This repository's `.github/workflows/ci.yml` has no push-to-`main` and no `pull_request` trigger, and `factory ci check` passes on it.
- [ ] The shard plan in `factory-ci-suite.yml` reads the last successful run of the workflow with no branch filter (test 7).
- [ ] `feature-delivery.json`, `quick-change.json` and `design-to-main.json` have no step of block `factory:ci-checks`. `queue` and `landed` require `approve-merge: approved`. `approve-merge`'s `shows` and the flow descriptions say the full tests run at landing (test 19).
- [ ] `factory:ci-checks` is named "Run the full tests". On a head with no checks it starts them through the CI port and waits on `{"commit": <head>}` (tests 16–18).
- [ ] A change put out for failed tests goes to the build with the log, and after the fix `factory pr unasked` keeps `yes.md`, so `approve-merge` passes on its own with no person asked. With `[landing] ask_after_failed_tests = "always"` the person is asked (tests 12–14).
- [ ] The same tests failing again at landing share one cause key, so the engine asks continue or stop and never an approval (test 15).
- [ ] `[landing] ask_after_failed_tests` is shown and changed by the Desk's settings form, `settings-set` (API) and `factory settings` (CLI), and `engine/tests/test_every_face.py` passes. `[ci] pull_requests` is on CI's form, the `ci-settings` action and `CI_FORM`.
- [ ] `BaseCi.untested` names an untested newest default-branch commit. The lane starts its tests under the default branch's name and does not hold for it, and `pending` reports it as work (test 10).
- [ ] The releases, the lane and the deploy read main's newest commit as passed after a landing with no run on main: `commit_checks(candidate)` is what `releases.ci` reads (test 9's landed commit, read through `releases.ci` with the stub's checks).
- [ ] `implement-feature/SKILL.md` has "When the tests failed" with the rules of point 4, and `quick-change/SKILL.md` points to it. The eval case `implement-feature-failed-tests-fixes-code-is-done` passes `tests/test_evals.py`'s shape rules (test 24).
- [ ] The CI page, `factory ci status` (text and `--json`) and the API's `ci` read show the week's runs per landed change, the runs and job-minutes by where they ran, and the default branch's newest commit's tests (tests 6, 23). The page reads at desk and phone width in both schemes (look:ci-tests-week).

## Open Questions

- [ ] This change removes the `pull_request` trigger from this repository's `ci.yml`, so its own pull request gets
  no CI run. The engine on main still places the old `checks` step in this run, and that step will wait with no CI
  coming. Recommended: land it as one change, and have the person start the head's tests once by hand for this run.
  The commands are `git push origin <head>:refs/heads/lane/<pr>`, then `flow-pause` and `flow-unpause` on the run
  (Desk or `factory engine`), so the step reads them. The reason: `factory ci check`, run in this change's own CI,
  needs the generated triggers, and a new key in this repository's settings is ruled out ("Hold while building"). The
  alternative needs no hand but costs a second approval: split the triggers (`ci/github.py` trigger functions,
  `ci/cli.py` `init`/`check`, this repository's `ci.yml`) into a follow-up task, landed once this change runs in the
  engine.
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
  `lane/<pr>`, the lane's own branch. That gives one prefix, one trigger and one event family, and the lane reuses
  the result when the head is current with main.
- [ ] The design touches about 49 files. Proposed split: (a) the CI port's start, the lane, the block, the flows, the
  fix rule and the skill; (b) the generated triggers and this repository's workflows; (c) the measure.
  Recommended: one task. The principal asked for "one place", (a) alone saves nothing, and (c) is small. The split
  is the alternative of the first question.
- [x] The measure's window is the last seven days, "this week" in the principal's words. It is a calendar fact, not
  a setting.
