# #899 Part 2: the tiers in CI: generated per tier, started per tier, asked for by the step's `where`, the landing's `tiers`, and the quality department's scheduled flows

**Design:** drafting

## Description

[Part 1](design.md) leaves the project's tests as one declaration, run through the project's own test tool, and
one runner on the machine. CI still runs a hand-written workflow, always all of it, and only its Tests job runs the
tool. The engine's tests are split by the factory's own unit splitter (`[ci.suites]`), and the landing cannot be told
which tiers hold it.

This part generates one CI workflow per tier from the same declaration. Each runs the tier whole, as the machine's
`all` does. A tier whose tool can shard (Pants `--test-shard`, pytest-split, jest `--shard`) states its `shard`
command. The generated workflow runs it in as many jobs as the tier's measured time and its budget call for.
`[ci.suites]` and the factory's unit splitter are retired into that. The tool's cache, restored in CI, makes an
unchanged test a cached result.

The CI port starts only the tiers a step asks for that have no run on the commit. The one test step gets `where`
(`here` or `ci`), which folds `factory:ci-checks` into it. The landing's step takes `tiers` (`all` by default). The
quality department ships a nightly and a weekly flow that are this step on a schedule, filing a task when they fail.
It is built after Part 1 and blocked by it.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/ci/providers.py` | Modify | `start(commit, name, tiers)`: only the tiers named (none: every tier the CI system has); `tier_files(tiers, settings)` and `tier_problems`, the generated workflow per tier and its drift; `tier_of(pipeline)` |
| 2 | `plugins/factory/sfactory/ci/github.py` | Modify | `render_tier`, one workflow per tier (`.github/workflows/factory-tier-<name>.yml`), started by a push to `tests/<tier>/<name>`. `start` pushes one ref per tier that has no run on the commit. `full_tests` adds the generated tier workflows. `trigger_files` leaves them alone, because their triggers are generated whole |
| 2a | `plugins/factory/sfactory/merge/gitrepo.py` | Modify | `PlainGit.push_many(commit, refs, force)`: one `git push` of a commit to several branches, read for refusal as `push` is |
| 3 | `plugins/factory/sfactory/ci/cli.py` | Modify | `factory ci init` writes the tier workflows and removes one whose tier is gone. `factory ci check` reports their drift |
| 4 | `plugins/factory/sfactory/events.py` | Modify | `TIER_HEADS = "tests/"` joins `CI_HEADS`: the events of a tier's run reach the step waiting on its commit |
| 5 | `plugins/factory/sfactory/gate.py` | Modify | `where` (`here`, `ci`). `ci_reading`, one verdict per tier from the commit's checks, by the tier's job name. `prove_ci` starts what has no run on the commit, judges, records and writes the waits. `tasks.json` on a failure, with the failed log and the commits since the tier's workflow last passed on the default branch. `--where` on `factory verify` |
| 5a | `plugins/factory/sfactory/config.py` | Modify | `Tier` gains `setup` (what a clean CI runner runs first: install the tool), `shard` (its tool's command for one shard, `$FACTORY_SHARD` = `k/n`), `budget_seconds` and `max_shards` (the keys `[ci.suites]` had) |
| 5b | `plugins/factory/sfactory/ci/settings.py` | Modify | `[ci.suites]` is retired: a project that still has it loads, and `factory ci check` says to move each suite onto its tier as `shard` |
| 5c | `plugins/factory/sfactory/ci/suites.py` | Delete | Its adapters listed and ran units; the tool's `shard` command does that now |
| 5d | `plugins/factory/sfactory/ci/unitrunner.py` | Delete | The same |
| 5e | `plugins/factory/sfactory/ci/shards.py` | Modify | `count_for` stays: the shard count from the tier's measured whole time in CI, its budget and its ceiling. `estimate`, `assign`, `known_total` and `share` go with the units |
| 5f | `.github/workflows/factory-ci-suite.yml` | Modify | Regenerated: its `plan` job counts the tier's shards, each `shard` job runs the tier's `setup` and `shard` command with `FACTORY_SHARD`, and its `verify` job reads their JUnit reports |
| 5g | `docs/designs/test-sharding.md` | Modify | Sharding is the tool's, the count is the factory's: what stays and what went |
| 6 | `plugins/factory/sfactory/merge/checks.py` | Modify | `check_once` takes `tiers` and judges through `gate.ci_reading`. `STEP_NAME` stays the start's name |
| 7 | `plugins/factory/sfactory/merge/lane.py` | Modify | The lane starts and judges its candidate's tiers (`Lane.tiers`, from the step's input), with `all` by default |
| 8 | `plugins/factory/sfactory/merge/cli.py` | Modify | `pr lane --step` reads `FACTORY_IN_TIERS`. `pr checks --tiers` |
| 9 | `plugins/factory/sfactory/sdlc.py` | Modify | The role `ci` merges into `verify`: `unchecked_heads` counts a test step with `where: ci` as the head's CI. `RETIRED_BLOCKS` names `factory:ci-checks` (it runs as `factory:verify` with `where: ci` for a release, in Part 1's shape: block, inputs, words). `declared_problems` refuses a step with `where: ci` that names a paid group. `tier_asks` reads each ask's `where` and `landed_in_ci` reads the lane's `tiers`, so `tier_problems` and `unrun_tiers` follow |
| 10 | `plugins/factory/sfactory/ci/fulltests.py` | Modify | `places` are the test steps with `where: ci` and the step of role `lands` (the role `ci` is gone) |
| 11 | `plugins/factory/sfactory/ci/measure.py` | Modify | `place` reads which tier a run is of through the CI port, `provider.tier_of(pipeline)`, and parses no branch name |
| 11b | `tests/test_ci_measure.py` | Modify | `place` reads a run's tier from `provider.tier_of` on fixture runs, and a run of no tier is left out |
| 11c | `tests/test_ci_suites.py` | Delete | Its adapters are gone; what stays of sharding is in `tests/test_ci_shards.py` |
| 11d | `tests/test_ci_shards.py` | Modify | `count_for` alone |
| 12 | `plugins/factory/sdlc/blocks/verify.toml` | Modify | The input `where`. Outcomes `merged`, `conflict` and `refused`, and the waits `ci.branch_passed`, `ci.branch_failed`, `pr.merged`, `pr.closed` and `pr.conflicted` (only `where: ci` meets them). `does` says both places. `makes` `tasks.json` |
| 13 | `plugins/factory/sdlc/blocks/ci-checks.toml` | Delete | Its work is `factory:verify` with `where: ci` |
| 14 | `plugins/factory/sdlc/blocks/lane.toml` | Modify | `run = ["factory pr lane --step"]`. `does` says the input `tiers`, `all` by default: what holds a landing |
| 15 | `plugins/factory/sdlc/catalog.toml` | Modify | The role `ci` goes. `verify` says a test step with `where: ci` is the change's CI |
| 16 | `plugins/factory/sdlc/processes/upgrade.json` | Modify | The `checks` step is `factory:verify` with `{"where": "ci", "tiers": "all"}` |
| 17 | `plugins/factory/sdlc/processes/skills-review.json` | Modify | The same |
| 18 | `plugins/factory/sdlc/flows/test-suite.json` | Modify | Its step states `where: ci`, so the whole suite never runs on the machine from a shipped input |
| 19 | `plugins/factory/sdlc/flows/tests-nightly.json` | Create | The quality department's nightly: a schedule, `test-suite` placed with `{"tiers": "all", "where": "ci"}`, and on a failure the task it kept, filed |
| 20 | `plugins/factory/sdlc/flows/tests-weekly.json` | Create | The weekly: a schedule, `test-suite` placed with `{"tiers": "evals", "scope": "all", "where": "here"}` (the paid tiers, all their cases, on the engine's machine), and the same filing |
| 21 | `.factory.toml` | Modify | The gate's `[verify] commands` add `ci check`. The `tests` tier gains `setup` (Pants' launcher) and `shard = "pants test --test-shard=\"$FACTORY_SHARD\" ::"`, with `budget_seconds` and `max_shards` from `[ci.suites.engine]`, which goes. `[ci.checks]` and `[[ci.stages]]` name the tiers' jobs |
| 22 | `.github/workflows/ci.yml` | Delete | Replaced by the generated tier workflows |
| 23 | `.github/workflows/factory-tier-gate.yml` | Create | Generated by `factory ci init` |
| 24 | `.github/workflows/factory-tier-tests.yml` | Create | Generated: every Python test through Pants, sharded |
| 25 | `.github/workflows/factory-tier-types.yml` | Create | Generated: mypy |
| 27 | `CLAUDE.md` | Modify | Rule 8 and "Check before you push" name the tier workflows, not `ci.yml` |
| 28 | `docs/factory-ci.md` | Modify | A workflow per tier, a start per tier, the content record in CI, `where` |
| 29 | `docs/factory-sdlc.md` | Modify | `factory:ci-checks` is gone. The step's `where`. The lane's `tiers`. The quality department's scheduled flows |
| 30 | `tests/ci_contract.py` | Modify | `StartContract`: tiers named start only those; a tier with a run on the commit is not started again; none named starts every tier |
| 31 | `tests/test_ci.py` | Modify | GitHub Actions' `start` per tier over real git; `full_tests` with tier workflows; `tier_of` |
| 32 | `tests/test_ci_triggers.py` | Modify | Generated tier workflows' triggers follow `[ci] pull_requests`; `trigger_files` leaves them |
| 33 | `tests/test_verify_gate.py` | Modify | `where: ci`: starts what has no pass, waits, judges per tier, records, writes `tasks.json` with the commits since the last pass; a paid tier refused |
| 34 | `tests/test_lane.py` | Modify | A lane with `tiers: tools` starts and waits on only that tier; `all` by default |
| 35 | `tests/test_merge.py` | Modify | `check_once` with tiers |
| 36 | `tests/test_sdlc.py` | Modify | `factory:ci-checks` retired; `paid` with `ci` refused; `unchecked_heads` with a `where: ci` step |
| 37 | `tests/test_suite_flows.py` | Modify | The nightly and weekly flows; upgrade and skills-review place the one step with `where: ci` |
| 38 | `tests/test_python_version.py` | Modify | Reads the Python version file from the generated tier workflows |
| 39 | `tests/test_specs.py` | Modify | The workflow it reads is a tier workflow |
| 40 | `tests/test_outputs.py` | Modify | The same |
| 41 | `tests/test_launcher.py` | Modify | The same |
| 42 | `tests/test_no_own_settings.py` | Modify | `SELF_CHECKS` names the tier workflows where it named `ci.yml` |
| 43 | `engine/tests/test_ci_desk.py` | Modify | A tier run in CI by the nightly shows its trigger. The lane's tiers |
| 44 | `engine/tests/test_support.py` | Modify | Its `ci.yml` fixture is a tier workflow |
| 45 | `engine/tests/test_production.py` | Modify | The same |

## Technical Design

### What changes

```
before (Part 1)                                     after (this part)
CI: ci.yml, hand-written, all of it                 .github/workflows/factory-tier-<name>.yml, one per tier, generated
the lane pushes lane/<n>: everything runs           CI port start(commit, name, tiers): one push per tier with no run on
                                                    the commit: tests/<tier>/<name>; each tier sharded by its tool
"Run the full tests" (factory:ci-checks)            "Run the tests" (factory:verify) with where: ci
the landing: all of the tests                       the lane's input tiers (all by default): what holds a landing
no scheduled tests                                  tests-nightly (where ci) and tests-weekly (paid, here): quality's,
                                                    each test-suite placed with inputs, shipped paused
```

| Decision | Choice | Rationale |
|---|---|---|
| How CI runs a tier | One generated workflow per tier: a job named `<tier>` that runs its `setup` and `commands` (scope `all`), or, for a tier with `shard`, a job named `<tier>` that calls the suite workflow (its checks `<tier> / plan`, `<tier> / shard (k)`, `<tier> / verify`). Each calls the router | One declaration, one workflow per group: the monorepo pattern (one workflow per package). A tier's checks are named by the tier, so its verdict and figures need no mapping |
| Who splits a tier into shards | The tool (`shard`, given `FACTORY_SHARD=k/n`); the factory only counts `n` from the measured time (`shards.count_for`) | Pants, pytest-split, jest and Go each shard their own tests. The factory's unit lists and splitter duplicated that for one runner. A tool that cannot shard runs in one job |
| How a start names its tiers | One branch per tier, `tests/<tier>/<name>`, which only that tier's workflow runs on. The step that pushed them deletes its refs once its verdict is in (passed, failed or gave up), in one push, as the lane deletes `lane/<n>` | A push can carry no input, and `workflow_dispatch` needs a branch tip and returns no run. One ref per tier is the selection itself, needs no parsing, and leaves the lane's own publishing push (`lane/<n>`) starting nothing generated. Refs left behind would pile up on the forge with every run and tier |
| A start that finds a result | A tier with a run of its workflow on the commit is not started. Inside a run, the tool's cache, restored by its CI action, makes each unchanged test a cached result | Task 891's "a commit is tested once", per tier. Content-level reuse is the tool's, as on the machine: no record of our own |
| The verdict | `gate.ci_reading`: per tier, `checks.judge` over its own checks. The `[ci] gate` check counts only when an asked tier owns it | One reading for the step, the lane and a release. A tier not asked for never holds a verdict |
| Where | The step's input `where`: `here` (Part 1's run) or `ci` (start, then wait on the commit's events, holding nothing) | The ask: the step's input says where. With a PR, the commit is its head and the PR's outcomes come along (`merged`, `conflict`, `refused`). Without one, it is the default branch's newest commit |
| The role `ci` | Merged into `verify`. A test step with `where: ci` is the head's CI for `unchecked_heads` | One block runs the tests. The rule reads the step's stated input, which is data |
| The landing's tiers | The lane step's input `tiers`, `all` by default. `factory pr lane --step` reads it | "What holds a landing" is seen and changed where every step's inputs are |
| Scheduled flows | `tests-nightly` and `tests-weekly`, the quality department's. Each places `test-suite` with inputs, `on_fail: continue`, then `factory:task-file` files the `tasks.json` the runner kept | The ask's "a flow with a schedule trigger and this step". The filing reuses the block every flow files with. A schedule ships paused (`engine/schedules.py`) until the project runs it once |
| The task's content | The runner writes it: the tiers that failed, their failing tests by name (the JUnit reports), their failed log, and the commits since each tier's workflow last passed on the default branch (`git log --oneline <that commit>..<commit>`) | Code over agent: all of it is state |
| Paid tiers in CI | Refused: `all` never holds a paid group, and `sdlc check` refuses a step with `where: ci` that names one | CI never spends money (`testing.no-live-calls`) |

Prior art: GitHub Actions monorepos keep one workflow per package with its own path filters. Taken: one workflow per
tier. Left: path filters, since the factory chooses what runs. Bors and GitLab merge trains test the candidate
before it lands. That is kept, now per tier. Buildkite's dynamic pipelines upload only the steps a change needs.
Taken: start only the tiers asked for. Left: a pipeline that writes itself. Nightly suites in Chromium and LLVM's
buildbots file a bug with the blamelist since the last green run. Taken: the commits since the tier's last pass.

### The CI port

```python
# plugins/factory/sfactory/ci/providers.py  (inside class Provider: `start` replaced, three methods added)
    @abstractmethod
    def start(self, commit: str, name: str, tiers: tuple[str, ...] = ()) -> bool:
        """Make the tiers `tiers` run on `commit` under `name` (none named: every tier this CI system runs, and any
        workflow of the full tests it does not generate): the one way the factory starts tests. A tier with a run on
        the commit already, going or ended, is not started again. True when it started some, or a start of the same
        commit under the same name is on its way; False when every one asked for had a run. StartRefused when the CI
        system refused for good; ProviderError when it could not be reached."""

    @abstractmethod
    def tier_files(self, tiers: list[Tier], default_branch: str) -> dict[str, str]:
        """The workflow file this CI system runs each tier with, by path, generated from the tier (`factory ci
        init` writes them)."""

    @abstractmethod
    def tier_problems(self, tiers: list[Tier], files: dict[str, str], default_branch: str) -> list[str]:
        """Each generated tier file that differs from what `tier_files` makes, or one left for a tier that is gone."""

    @abstractmethod
    def tier_of(self, pipeline: Pipeline) -> str:
        """The tier a run is of ("" for a run of no generated tier workflow)."""
```

```python
# plugins/factory/sfactory/ci/github.py  (module level, after SUITE_PATH)
TIER_PATH = ".github/workflows/factory-tier-{}.yml"
TIER_HEADS = "tests/"  # + <tier>/<name>: the branch a tier's start pushes, which only its workflow runs on


def render_tier(tier: Tier, settings: CiSettings, default_branch: str) -> str:
    """One tier's workflow: its setup and commands as one job, or, with a `shard` command, the suite workflow, each
    job named by the tier so its checks are the tier's; started by a push to tests/<tier>/** (Provider.start), and on
    a pull request too when `[ci] pull_requests` says so."""
    a = ACTIONS
    pr = "\n  pull_request:" if settings.pull_requests else ""
    jobs = ""
    if tier.commands and not tier.shard:
        steps = "".join(f"      - run: {json.dumps(c)}\n" for c in (*tier.setup, *tier.commands))
        jobs += f"""\
  commands:
    name: {tier.name}
    needs: runner
    runs-on: ${{{{ fromJSON(needs.runner.outputs.heavy) }}}}
    steps:
      - uses: {a['checkout']}
      - uses: {a['python']}
        with:
          python-version-file: .python-version
{FETCH_CONFIG_STEP}{steps}"""
    if tier.shard:
        jobs += f"""\
  shards:
    name: {tier.name}
    needs: runner
    uses: ./{SUITE_PATH}
    with:
      tier: {tier.name}
      runner: ${{{{ needs.runner.outputs.heavy }}}}
      light: ${{{{ needs.runner.outputs.light }}}}
"""
    return f"""\
# Generated by `factory ci init` from .factory.toml [[verify.tier]] {tier.name}; `factory ci check` fails when it
# differs. Do not edit: change the tier.
name: {tier.name}

on:
  push:
    branches: ['{TIER_HEADS}{tier.name}/**']{pr}

{CONCURRENCY}
permissions:
  contents: read
  actions: read

jobs:
  runner:
    uses: ./{ROUTER_PATH}
{jobs}"""
```

`render_tier` reuses the module's `CONCURRENCY`, `FETCH_CONFIG_STEP` and `ACTIONS`. A tier of cost `paid` gets no
file. `tier_files` maps `TIER_PATH.format(t.name)` to `render_tier(t, ...)` for every free tier.
`tier_problems` compares those with the files, and names a `factory-tier-*.yml` with no tier.

```python
# plugins/factory/sfactory/ci/github.py  (GitHubActions.start, replacing it)
    def start(self, commit: str, name: str, tiers: tuple[str, ...] = ()) -> bool:
        from ..events import LANE_HEADS
        from ..merge.gitrepo import GitError, PlainGit, refused as refused_for_good

        files = self.ci_files(None)
        generated = {path: text for path, text in files.items() if path.startswith(TIER_PATH.split("{}")[0])}
        names = {workflow_name(p, t) for p, t in generated.items()}
        asked = set(tiers) or names
        other = {n for n, _ in self.full_tests(files)} - names  # workflows of the full tests the factory does not generate
        try:
            found = self.pipelines_where(commit=commit)
        except ProviderError as e:
            raise ProviderError(f"the runs on {commit[:12]} could not be read to start its tests: {e}") from None
        ran = {p.workflow for p in found}
        refs = [f"{TIER_HEADS}{t}/{name}" for t in sorted(asked & names - ran)]
        if not tiers and other and not ran & other:
            refs.append(f"{LANE_HEADS}{name}")  # every tier asked: the hand-written full tests run where they always did
        if not refs:
            return False  # every tier asked for has a run on the commit, going or ended: tested once
        git = PlainGit(self.root)
        refused = git.push_many(commit, refs, force=True)  # one push; a branch already at the commit: no new run
        if refused and not refused_for_good(refused):  # a commit this checkout has not got yet: brought, pushed
            try:
                git.fetch(commit)
            except GitError as e:
                raise ProviderError(f"{commit[:12]} could not be fetched to start its tests: {e}") from None
            refused = git.push_many(commit, refs, force=True)
        if refused:
            kind = StartRefused if refused_for_good(refused) else ProviderError
            raise kind(f"the tests on {commit[:12]} could not be started (a push to {', '.join(refs)}): {refused}")
        return True
```

`PlainGit.push_many(commit, refs, force)` is the existing `push` with several refspecs in one `git push`
(`merge/gitrepo.py`, file below). `full_tests` adds every generated tier workflow to the workflows a push to a lane
branch starts, and `trigger_files` skips the generated files. `tier_of(p)` is `p.workflow` when it names a generated
tier workflow, else "".

### The runner in CI: `gate.py`

```python
# plugins/factory/sfactory/gate.py  (added; HERE stays, CI joins it)
CI = "ci"
WHERES = (HERE, CI)
DEFAULT_WHERE = HERE
TASKS = "tasks.json"  # what a failed run of tiers keeps for `factory:task-file`: the failure, filed as one task


def ci_reading(checks: tuple[Check, ...], tiers: list[config_mod.Tier], policy: Policy, commit: str) -> Reading:
    """CI's one verdict on `commit` for `tiers`: each tier judged on its own checks, those its generated job is named
    by (`checks.judge`), the gate check only when one of them owns it. Red when any is red, waiting while any goes,
    passed when all passed."""
    from .merge.checks import judge
    from .merge.model import State
    from .ci.measure import mine

    readings = []
    for tier in tiers:
        its = tuple(c for c in checks if mine(c.name, tier.name))
        gate_mine = bool(policy.gate_check) and mine(policy.gate_check, tier.name)
        readings.append(judge(its, policy if gate_mine else dataclasses.replace(policy, gate_check=""), commit))
    for state in (State.RED, State.WORLD, State.WAIT, State.NONE):
        if hit := next((r for r in readings if r.state == state), None):
            return hit
    return Reading(State.PASSED, f"{len(tiers)} tier{'s' if len(tiers) != 1 else ''} passed", commit)
```

`prove_ci(cfg, ask, folder, provider, forge, commit, name)` is the `where: ci` path. It:

1. Selects the groups asked for. A paid group named is refused, exit 2.
2. Calls `provider.start(commit, name, tuple of the tiers asked for)`, which starts those with no run on the commit.
3. Is told no more: the tool's cache, restored in CI, reuses each unchanged test's result inside the run.
4. Reads `forge.commit_checks(commit)` and takes `ci_reading`.
5. While the reading waits, writes the step's waits (`{"commit": commit}` on `ci.branch_passed` and
   `ci.branch_failed`) and exits 0, as `factory pr checks` does.
6. Once judged, adds nothing of its own: the step's time and result are the run log's, as for every step.
7. Red: writes `tiers.md`, prints the failed jobs' log last (`provider.failed_log`), and writes `tasks.json`. That
   holds one task titled `Tests failed: <tiers> on <default branch>`, with each failing test by name (the tier's
   JUnit reports, which its job uploads), the failed log and, per tier, the commits since its workflow last passed on
   the default branch (the CI port's runs of it). It exits 1.

With a pull request on the run's branch, `factory verify --step --where ci` hands the work to
`merge.checks.check_once(..., tiers=...)`, so the PR's outcomes, its events and the re-run rules stay where task
891 put them. `check_once` judges through `ci_reading` in place of `judge`.

### Steps and flows

```toml
# plugins/factory/sdlc/blocks/verify.toml  (the keys that change)
does = "Runs the project's tests (`factory verify --step`): the tiers its input `tiers` asks for (`all`, the default, or tier names), as much as its input `scope` says (`changed`, the default, or `all`), where its input `where` says. `here` (the default): on this machine, through the project's test tool, keeping `tiers.md`. `ci`: in the project's CI, every tier whole, on the run's pull request's head, or the default branch's newest commit when the run has none; each tier asked for that has no run on the commit is started through the CI port (one workflow per tier), and the step waits, holding nothing, for the commit's checks (`waits`); a pull request merged ends it `merged`, a head that conflicts `conflict`, a start the CI system refuses for good `refused`. A paid tier never runs in CI. A failure keeps `tasks.json`, the failure as one task with the commits since each tier's last pass, for a flow that files it."
run = ["factory verify --step"]
outcomes = ["merged", "conflict", "refused"]
waits = ["ci.branch_passed", "ci.branch_failed", "pr.merged", "pr.closed", "pr.conflicted"]
reads = ["verify_tiers", "ci.gate", "ci.plumbing"]

[inputs.where]
says = "Where it runs (not given: on this machine)"
choices = { here = "On this machine, through the project's test tool", ci = "In the project's CI, every group whole, on the pull request's head" }

[defaults]
makes = ["tiers.md", "tasks.json"]
```

`[inputs.tiers]` and `[inputs.scope]` stay as Part 1 declares them, so the step's panel offers `where` beside them.

```json
// plugins/factory/sdlc/flows/tests-nightly.json  (the whole file)
{
  "name": "Nightly tests",
  "description": "Every free tier in CI on the default branch's newest commit, each night; a failure becomes a task with its log and the commits since the tier last passed. Ships paused: run it once by hand to start its schedule.",
  "department": "quality",
  "triggers": [
    {"schedule": "0 3 * * *",
     "chosen": "a cadence: when a project wants its whole suite proved outside landings is a person's call; at night it takes no runner a landing waits for"},
    {"manual": true}
  ],
  "steps": [
    {"id": "tests", "block": "factory:flow", "flow": "test-suite", "description": "Every free tier, in CI",
     "inputs": {"tiers": "all", "scope": "all", "where": "ci"}, "on_fail": "continue"},
    {"id": "file", "block": "factory:task-file", "description": "File the failure, with the commits since the last pass"}
  ]
}
```

```json
// plugins/factory/sdlc/flows/tests-weekly.json  (the whole file)
{
  "name": "Weekly paid tests",
  "description": "Every paid tier (a real agent's evals), all its cases, on the engine's machine, each week; a failure becomes a task. Ships paused: run it once by hand to start its schedule.",
  "department": "quality",
  "triggers": [
    {"schedule": "0 4 * * 1",
     "chosen": "a cadence: how often to spend on every case of the paid tiers is a person's call"},
    {"manual": true}
  ],
  "steps": [
    {"id": "tests", "block": "factory:flow", "flow": "test-suite", "description": "Every paid tier, on this machine",
     "inputs": {"tiers": "evals", "scope": "all", "where": "here"}, "on_fail": "continue"},
    {"id": "file", "block": "factory:task-file", "description": "File the failure"}
  ]
}
```

`test-suite.json`'s step states `{"tiers": "all", "scope": "all", "where": "ci"}`. `upgrade.json` and
`skills-review.json` change their `checks` step's block to `factory:verify` with `"inputs": {"where": "ci", "tiers": "all"}`,
and keep their routes. `lane.toml` runs `factory pr lane --step`, which reads `FACTORY_IN_TIERS`
(`lane.DEFAULT_TIERS = "all"`), and passes the tiers to `start` and to `ci_reading`.

## Principles

- principles.reuse: This part reuses existing mechanisms:
  - **The CI port's one start** (891) takes the tiers.
  - **The verdict** is `checks.judge` per tier; content-level reuse is the tool's cache, restored by its CI action.
  - **Sharding** is the tool's; the factory's shard count (`shards.count_for`) and suite workflow stay.
  - **The generated files** follow 900's generation (`factory ci init`, `ci check`, drift).
  - **The router and the suite workflow** are called as they are.
  - **The step** is the one test step, with an input added.
  - **The scheduled flows** are a `factory:flow` call with inputs plus `factory:task-file`.
  - **Schedules ship paused** through `engine/schedules.py`.
  - **New: the per-tier branch.** No existing channel carries a selection with a push.
- principles.a-flow: When and where the tests run is the flows' and their inputs' alone. The nightly and weekly are
  flows a project edits, pauses or replaces like any other.
- principles.generic: Generated from any project's tiers, with no tier, path or schedule of this repo in code. The
  shipped schedules carry their `chosen` reasons. Another CI system implements `start`, `tier_files` and `tier_of`
  and passes `StartContract`.
- principles.root-cause: CI ran everything because nothing carried a selection to it, and ran it again because
  the factory split units it could not see into. One ref per tier and the tool's own sharding and cache fix both.
- principles.simple: Each part is an item of the ask: workflows per tier (2), selection and record (1, 5), `where`
  (1), the lane's input (4), the scheduled flows (6), and the faces' places (7). No new block or store.
- principles.prior-art: GitHub monorepo workflows, merge trains, Buildkite dynamic pipelines, and Chromium's and
  LLVM's blamelists. What each gave and left is in "Decisions".
- principles.scales: A workflow per tier is generated, so a hundred tiers are a hundred files from data. A start
  pushes the asked tiers' refs in one push.
- principles.a-setting: Each value has its owner:
  - **The schedules** are each flow's trigger, with its reason, and a project changes them through the flow.
  - **The shard budget and ceiling** are the tier's.
  - **No new number** is added.
- principles.one-owner: Each fact has one owner:
  - **A tier's CI workflow** is generated from the tier, and drift is checked.
  - **Which tiers a landing waits for** is the lane step's input.
  - **A start's selection** is its refs.
- principles.one-pattern: No new page part. A step's `where` is a declared input on its panel, as `tiers` and `scope` are, and the CI page's full tests part lists the steps that run in CI.
- principles.decision-first: The filed task leads with which tiers failed and the commits since their last pass,
  then the log.
- principles.no-magic-values: The design adds no timer of its own:
  - **The wait** is on the commit's events, with no timer.
  - **A start** is skipped by state: a run on the commit.
  - **The shard count** follows the tier's measured time, its budget and its ceiling, as today.
  - **The schedules** are cadences, each with its written reason.
- principles.code-over-agent: No agent step is added. Starting, judging, recording, writing the task and filing it
  are code.

## Constraints & Verification

- **Names:** `render_tier`, `TIER_PATH`, `TIER_HEADS`, `ci_reading`, `prove_ci`, `TASKS`, `WHERES`,
  the flows `tests-nightly` and `tests-weekly`. The inputs are `tiers`, `scope` and `where`.
- **Errors:**
  - A paid tier with `where: ci`: exit 2, and `sdlc check` refuses it.
  - A start the CI system refuses for good: the step ends `refused`.
  - A CI system that cannot be reached: exit 75, and the step runs again.
  - A tier workflow edited by hand: `factory ci check` fails and names it.
- **Never:**
  - A tier not asked for never holds a verdict.
  - Never parse a branch name for a selection.
  - Never start a tier on a commit that has its run.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `StartContract` | `tests/ci_contract.py` | integration | On the stand-in CI system and on GitHub Actions over real git: named tiers only; one with a run is not started; none named starts all |
| 2 | `TierFiles.test_each_free_tier_has_its_workflow_and_drift_is_named` | `tests/test_ci.py` | unit | A fixture with three tiers, one paid |
| 3 | `Triggers.test_tier_workflows_follow_pull_requests` | `tests/test_ci_triggers.py` | unit | `[ci] pull_requests` on and off |
| 4 | `Ci.test_where_ci_starts_what_has_no_run_waits_and_judges_per_tier` | `tests/test_verify_gate.py` | integration | The stand-in CI and forge: a tier with a run on the commit is not started; the reading waits, then passes; the step's `tests/<tier>/<name>` refs are gone once its verdict is in |
| 5 | `Ci.test_a_failure_keeps_a_task_with_the_commits_since_the_last_pass` | `tests/test_verify_gate.py` | integration | A fixture repo with three commits since the tier's workflow last passed: all three in the task's body, with the failing test from its JUnit report |
| 10 | `TierFiles.test_a_tier_with_shard_runs_through_the_suite_workflow` | `tests/test_ci.py` | unit | A tier with `shard`: the suite workflow's shard job runs it with `FACTORY_SHARD`; without: one job runs `commands` |
| 11 | `Shards.test_count_for` | `tests/test_ci_shards.py` | unit | The count from a measured whole time, a budget and a ceiling |
| 6 | `Lane.test_the_lanes_tiers_are_what_holds_a_landing` | `tests/test_lane.py` | integration | `tiers: tools`: only that tier is started and waited on |
| 7 | `SuiteFlows.test_the_scheduled_flows` | `tests/test_suite_flows.py` | unit | Department quality, schedule and manual triggers, the call's inputs reach the step, then task-file |
| 8 | `Tiers.test_ci_checks_retired_and_paid_with_ci_refused` | `tests/test_sdlc.py` | unit | Both refusals with their words |
| 9 | `Moving.test_a_tier_moved_between_two_flows_steps_changes_what_each_next_starts` | `tests/test_verify_gate.py` | integration | Two fixture flows: moving `types` from the lane's `tiers` to the nightly's changes which refs the next start of each pushes |

## Implementation Checklist

1. Modify `plugins/factory/sfactory/ci/providers.py`: `start` with `tiers`, `tier_files`, `tier_problems`, `tier_of`.
2. Modify `plugins/factory/sfactory/ci/github.py`: `TIER_PATH`, `TIER_HEADS`, `render_tier`, `start`, `full_tests`, `tier_files`, `tier_problems`, `tier_of`, `trigger_files`; and `PlainGit.push_many` in the git module it imports.
3. Modify `plugins/factory/sfactory/events.py`: `TIER_HEADS` in `CI_HEADS`.
4. Modify `plugins/factory/sfactory/ci/cli.py`: `ci init` and `ci check` for tier files.
5. Modify `plugins/factory/sfactory/config.py` (`setup`, `shard`, `budget_seconds`, `max_shards`) and `plugins/factory/sfactory/gate.py` (`CI`, `WHERES`, `TASKS`, `ci_reading`, `prove_ci`, `--where`).
5a. Retire `[ci.suites]` in `plugins/factory/sfactory/ci/settings.py`; delete `plugins/factory/sfactory/ci/suites.py`, `plugins/factory/sfactory/ci/unitrunner.py` and `tests/test_ci_suites.py`; keep `count_for` in `plugins/factory/sfactory/ci/shards.py` with `tests/test_ci_shards.py`; regenerate `.github/workflows/factory-ci-suite.yml`; update `docs/designs/test-sharding.md`.
6. Modify `plugins/factory/sfactory/merge/checks.py`, `plugins/factory/sfactory/merge/lane.py` and `plugins/factory/sfactory/merge/cli.py`: tiers through start and the reading.
7. Modify `plugins/factory/sfactory/sdlc.py`: the role merge, `RETIRED_BLOCKS`, `tier_problems` and `unrun_tiers`.
8. Modify `plugins/factory/sfactory/ci/fulltests.py` (`places`) and `plugins/factory/sfactory/ci/measure.py` (`place`); update `tests/test_ci_measure.py`.
9. Modify `plugins/factory/sdlc/blocks/verify.toml`, `plugins/factory/sdlc/blocks/lane.toml` and `plugins/factory/sdlc/catalog.toml`; delete `plugins/factory/sdlc/blocks/ci-checks.toml`.
10. Modify `plugins/factory/sdlc/processes/upgrade.json`, `plugins/factory/sdlc/processes/skills-review.json` and `plugins/factory/sdlc/flows/test-suite.json`; create `plugins/factory/sdlc/flows/tests-nightly.json` and `plugins/factory/sdlc/flows/tests-weekly.json`.
11. Modify `.factory.toml`; run `factory ci init` to write `.github/workflows/factory-tier-gate.yml`, `.github/workflows/factory-tier-tests.yml` and `.github/workflows/factory-tier-types.yml`; delete `.github/workflows/ci.yml`.
12. Modify `CLAUDE.md`, `docs/factory-ci.md` and `docs/factory-sdlc.md`.
13. Modify the tests in the Files table as the Testing Approach says.
14. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [ ] `factory ci init` writes one workflow per free tier, and `factory ci check` fails on a hand-edited one (test 2).
- [ ] `Provider.start(commit, name, tiers)` starts only the tiers named that have no run on the commit; GitHub Actions does it with one push of `tests/<tier>/<name>` refs (test 1).
- [ ] `factory verify --where ci` starts no tier that has a run on the commit, waits on the commit's events, and judges per tier (test 4).
- [ ] A tier with `shard` runs in `shards.count_for` jobs, each its tool's shard; `[ci.suites]` is retired with what to write (tests 10, 11).
- [ ] A failed run keeps `tasks.json` naming the commits since each tier's last pass, and the nightly files it (tests 5, 7).
- [ ] The lane's step takes `tiers`, `all` by default, and waits on only those (test 6).
- [ ] `factory:ci-checks` is retired with what to write; a paid tier is never started in CI (test 8).
- [ ] Moving a tier between two flows' steps changes what the next run of each starts (test 9).

## Open Questions

- [ ] Projects that use `[ci.suites]` today (the factory's unit splitter) move each suite onto its tier as `shard`.
  Recommended: their tool's own sharding (pytest-split, jest `--shard`, Pants); a project whose tool cannot shard
  runs its tier in one job until it needs more, which is then filed for that project.
- [ ] This repo's runtime job tests the installed package (it copies its tests out) and sets up node with an
  action. A tier's `setup` is shell commands. Recommended: the runtime tier's `setup` installs `./runtime` and node
  through the runner image's own `npm`. The installed-package check becomes a command of the tier that runs only
  where `CI` is set, until a tier can say it runs only in CI. That would be a `runs_in` key, filed when a second
  project needs it.
- [ ] Projects whose CI is hand-written (no tier workflows yet) keep "every tier" only. Recommended: their
  hand-written full tests start as before when every tier is asked for, and `factory ci check` suggests
  `factory ci init`. Each project moves by its own task.
- [ ] The nightly's and weekly's cadences (`0 3 * * *`, `0 4 * * 1`). Recommended: as shown, with their reasons.
  They ship paused, so a project starts them when it wants them.
