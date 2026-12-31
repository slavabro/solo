# #899: Tests are one step a flow places and configures like any other: which groups, where and when come from the step's inputs and its flow, for the build, the landing and a schedule alike

**Design:** approved

## Description

Today three blocks run tests three ways (`factory:verify`, `factory:tiers`, `factory:ci-checks`). A build's agent
picks its own test files and runs them one after another: in one measured fix round, 18 of 29 minutes were spent
waiting for tests. Nothing knows which tests a change needs. The tiers' `when` globs, written by hand, either cover
everything (`tools`: `**`) or go stale as modules and tests are added.

This design splits the work by who knows what. Which tests a change needs is the **project's test tool's** to say:
it reads the imports and the declared files, keeps its own content cache, runs tests in parallel and writes a JUnit
report. Where and when tests run is the **flow's**. Testing is a regular step, "Run the tests" (`factory:verify`),
that a person adds to a flow, removes, moves and times like any other. It takes two inputs:
- `tiers`: the groups it runs, picked from the project's groups on the step's panel;
- `scope`: `changed`, the tests of what the change touches, or `all`.

The delivery flows place this step right after the build, and a failure goes back to the build with each failing
test by name. The landing runs every group. Nothing on a face is made for tests alone. The step shows its time,
runs and last record where every step does. Its choices come from a generic addition: any block may declare the
values each of its inputs takes, and the step's panel offers them. The groups are `.factory.toml` settings, shown and
changed where every setting is.

This repository adopts **Pants** as its tool, with five BUILD files (one per top-level area, recursive globs), so
nothing is kept per module or per test. Its tests split into two kinds:
- the unit tests of an area, which the tool selects and runs in a sandbox;
- the tests whose subject is the whole repository (the guards, the self-checks), which move to `tests/repo/` and run
  in the gate, the group every step runs.

The whole is designed here and built in two changes:

- **Part 1 is this file's checklist.** It covers this repo running its tests through Pants, and the machine side:
  - the group declaration with its `changed` command, and the one runner and its record;
  - the one test step, placed in the delivery flows after the build;
  - inputs a block declares with their choices, and inputs a call passes into the flow it runs;
  - the `sdlc check` rules for groups.
- **Part 2 is [design-part-2.md](design-part-2.md).** It covers the CI side:
  - every CI test job runs the tool, sharded by the tool;
  - the step's `where` input folds `factory:ci-checks` into the one step;
  - the landing's `tiers` input;
  - the quality department's nightly and weekly flows.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `pants.toml` | Create | Pants for this repo: its pinned version, the Python backend, the five source roots, Python 3.15, inference with the source-root tie-break, and JUnit reports on |
| 2 | `BUILD` | Create | The repo's top-level files as named resource groups, so a test that reads one declares it (`:settings`, `:docs`, `:home`, `:github`, `:manifest`), and the stray Python under `docs/` |
| 3 | `tests/BUILD` | Create | The helpers, the unit tests (`python_tests`, each test that reads a file no import brings naming it in `overrides`), the fixtures as resources, and `tests/repo/` as tests Pants never runs (`skip_tests`) |
| 4 | `plugins/factory/BUILD` | Create | The plugin's code and its data (every non-Python file) as one resources target the code depends on |
| 5 | `runtime/BUILD` | Create | The runtime's code, its data, its test helpers and its tests |
| 6 | `engine/BUILD` | Create | The engine's requirements (`requirements.lock`), its code, its test helpers and its tests |
| 7 | `tests/repo/__init__.py` | Create | Makes `tests/repo` the package the gate's `unittest discover -t tests` imports |
| 8 | `tests/repo/test_values_guard.py` | Create | Moved from `tests/` with `git mv`, unchanged but for imports: a guard that reads every file |
| 9 | `tests/repo/test_at_once_guard.py` | Create | Moved, as row 8 |
| 10 | `tests/repo/test_flow_ids_guard.py` | Create | Moved, as row 8 |
| 11 | `tests/repo/test_name.py` | Create | Moved, as row 8 |
| 12 | `tests/repo/test_nothing_unused.py` | Create | Moved, as row 8 |
| 13 | `tests/repo/test_stores.py` | Create | Moved, as row 8 |
| 14 | `tests/repo/test_launcher.py` | Create | Moved, as row 8 |
| 15 | `tests/repo/test_no_own_settings.py` | Create | Moved, as row 8. Its scan reads `tests/repo/` too. `SELF_CHECKS` loses `test_ci_suites.py` and `test_evals.py`, whose repo-reading cases move to `tests/repo/test_own_settings.py` |
| 16 | `tests/repo/test_own_settings.py` | Create | The cases of `test_evals.py` and `test_ci_suites.py` that read this repository's own `.factory.toml` and workflows, moved out of those files |
| 17 | `tests/repo/test_no_consumer_names.py` | Create | Moved, as row 8: it reads every tracked file through git |
| 18 | `tests/repo/test_oscheck.py` | Create | Moved, as row 8: it asks whether this repository keeps every OS difference in `hostos` |
| 19 | `tests/repo/test_engine_record.py` | Create | Moved, as row 8: it reads this repository's deploy config |
| 20 | `tests/test_suite_rule.py` | Delete | Its rule (no build runs a whole suite) has no subject left: the build runs no tests, and the step after it says how much |
| 21 | `.gitignore` | Modify | `dist/` is there already (Pants' reports); adds Pants' work folder `.pants.d/` and its watcher's lock file |
| 22 | `.factory.toml` | Modify | `[verify] commands`: the self-checks, `sdlc check`, and `tests/repo` discovered. Tiers: `tests` (Pants: `changed`, `commands`, `report`), `types` (mypy, by `when`), and `evals` with `cost = "paid"` and no `$CI` guard |
| 23 | `.github/workflows/ci.yml` | Modify | The Tests job installs Pants (`pantsbuild/actions/init-pants`, pinned by SHA) and runs `pants test tests::` and the gate's `tests/repo` in place of `unittest discover -s tests` |
| 24 | `plugins/factory/sfactory/machine/tools.toml` | Modify | `[tools.pants]`: how `factory machine setup` checks and installs the Pants launcher on each platform |
| 25 | `CLAUDE.md` | Modify | Rule 2 names the test tool a project's tiers run as a development tool, not a runtime dependency. "Check before you push" runs `factory verify --list` and `pants test <files>` |
| 26 | `plugins/factory/sfactory/config.py` | Modify | `Tier` gains `changed` (the command for scope `changed`), `cost` (free or paid) and `report` (the JUnit folder). `when` defaults to every path. `at(scope)` gives the commands at a scope. `FREE` and `PAID` |
| 27 | `plugins/factory/sfactory/gate.py` | Modify | The one runner: the two words (`Ask`, `asked`, `line_asks`), the plan (`plan`), one group's run in a test slot (`run_tier`), the record (`record`), `whole` and `may_run` for the guard and the preflight, and `main` with `--tiers --scope --base --list --step` |
| 28 | `plugins/factory/sfactory/cli.py` | Modify | The `verify` parser's help line: "run the project's tests for this branch's change: the gate and the groups, at the scope asked" |
| 29 | `plugins/factory/sfactory/junit.py` | Create | The one reader of JUnit XML: tests, failed, skipped, seconds and each failure's first line, summed over a folder |
| 30 | `plugins/factory/sfactory/lenses.py` | Modify | `base(root, branch)`: the commit the branch starts from (the merge base, the remote's copy first), which `diff` now uses and the runner gives the tool |
| 31 | `plugins/factory/sfactory/atonce.py` | Modify | `[at_once] tests` (default one: each run takes every core) and `held(name, n)`, one of `n` slots shared by every process on the machine |
| 32 | `plugins/factory/sfactory/sdlc.py` | Modify | A block may declare its inputs (`[inputs.<name>]`: `says`, `choices` as a fixed table or a project fact, `many`): `InputSpec`, `INPUT_FACTS`, `input_values`, and `input_problems` refuses a value outside them. Block key `run_from` goes. `RETIRED_BLOCKS` runs `factory:tiers` as `factory:verify`. `tier_asks`, `tier_problems` (an unknown group or scope in an action's line), `unrun_tiers` |
| 33 | `plugins/factory/sfactory/flow.py` | Modify | A plan entry carries its block's declared inputs with their values now (`declares`). The gate's special path goes: `asked_tiers`, `every_tier`, `named_tiers`, the gate branch of `step_commands`, `gate.told`/`record`/`unwritten` in `_execute`, `run_from` in `_entry` and `_actions`' `whole`. `changed_since_tests` finds test steps by role |
| 34 | `plugins/factory/sfactory/runenv.py` | Modify | `flow_commands`: the group commands each step may run come from `sdlc.tier_asks` and `gate.may_run` |
| 35 | `plugins/factory/sfactory/guard.py` | Modify | `full_suite` lists `gate.whole(cfg)`: each group at scope `all`. A group's `changed` command is the agent's to run |
| 36 | `plugins/factory/sfactory/evalselect.py` | Modify | The evals command runs every case when the step's scope is `all` (`gate.SCOPE`), as it did for `gate.EVERY` |
| 37 | `plugins/factory/sfactory/callflow.py` | Modify | A call takes `inputs`, given to every step of the called flow that states that input |
| 38 | `engine/engine/ops.py` | Modify | `input_change` sets a declared input from the panel's ticks or pick, and refuses a value its block does not offer |
| 39 | `engine/engine/desk/pages.py` | Modify | `inputs_html` offers each declared input with the Desk's own parts: tick boxes (`ui_form.checks`) for one that takes several, the choice grid (`ui_form.choice_grid`) for one value, what the step gives now ticked |
| 40 | `engine/engine/desk/samples.py` | Modify | The sample flow has a "Run the tests" step after its build, so the panel's declared inputs are seen at `/sample/flow` |
| 41 | `plugins/factory/sdlc/blocks/verify.toml` | Modify | Named "Run the tests". It runs `factory verify --step` and declares its two inputs (`[inputs.tiers]` from the project's groups, several; `[inputs.scope]`). `run_from` and `needs` go |
| 42 | `plugins/factory/sdlc/blocks/tiers.toml` | Delete | Its work is `factory:verify` naming the groups |
| 43 | `plugins/factory/sdlc/blocks/implement-feature.toml` | Modify | The after action "the project's gate passes" goes: the flow's test step after the build runs the gate with the groups |
| 44 | `plugins/factory/sdlc/blocks/quick-change.toml` | Modify | The same |
| 45 | `plugins/factory/sdlc/blocks/resolve-merge.toml` | Modify | Its after action runs `factory verify --tiers gate` |
| 46 | `plugins/factory/sdlc/catalog.toml` | Modify | The role `verify`: "runs the project's tests (`factory verify`)" |
| 47 | `plugins/factory/sdlc/flows/feature-delivery.json` | Modify | A `tests` step after `build` (`tiers: all`, `scope: changed`, back to `build` on failure), a `revise-tests` side step after `revise-merge` (its exit `ok` goes to `gate`), and the `evals` step as `factory:verify` naming `evals` |
| 48 | `plugins/factory/sdlc/flows/quick-change.json` | Modify | The same `tests` step after its build, the same `evals` step; its `build` step's own `after` list loses the gate action |
| 49 | `plugins/factory/sdlc/flows/doctor.json` | Modify | The `gate` step asks `{"tiers": "gate"}` |
| 50 | `plugins/factory/sdlc/flows/test-suite.json` | Modify | Named "Tests". Its step states `tiers: all` and `scope: all`, so a flow that places it may give either |
| 51 | `plugins/factory/skills/implement-feature/SKILL.md` | Modify | The agent runs the tests it writes by name (`pants test <file>`). The flow's test step after it proves the work, and a failure comes back with its record |
| 52 | `plugins/factory/skills/quick-change/SKILL.md` | Modify | The same |
| 53 | `docs/factory-toml.md` | Modify | `[[verify.tier]]`'s keys (`changed`, `cost`, `report`), the gate group, the scopes, `$FACTORY_BASE`, `[at_once] tests`, and how to make a new group: mark its tests with the tool, filter every group's commands by the mark, and name the group in each step's `tiers` |
| 54 | `docs/factory-sdlc.md` | Modify | "Run the tests" with its two inputs, placed after the build. A block's declared inputs. `factory:tiers` is retired. A call's `inputs` |
| 55 | `tests/test_verify_gate.py` | Modify | A group's keys (`changed`, `cost`, `report`, `when` left out, `at`), the words, the plan, the scopes, the paid rule, the gate group, the told names, the record from a JUnit folder, `whole`, `--list`, `--step` |
| 56 | `tests/test_junit.py` | Create | The reader on reports written by pytest, Pants and jest-junit, a skipped and an errored case, a folder with none, a file it cannot read |
| 57 | `tests/test_at_once.py` | Create | `held` gives no more than `n` slots across processes, and a slot comes back when its holder ends |
| 58 | `tests/test_callflow.py` | Modify | A call's inputs reach the steps that state them, through a call in a call too. An input no step states is refused |
| 59 | `tests/test_sdlc.py` | Modify | A block's declared inputs parse, and a bad declaration is named. A value outside the choices is refused. An unknown group in an action is refused. A group no flow runs is warned of. `factory:tiers` runs as `factory:verify` |
| 60 | `tests/test_suite_flows.py` | Modify | The shipped flows' test steps by role and their inputs; the `tests` step follows each build; a fixture flow that places `test-suite` with inputs |
| 61 | `tests/test_flow.py` | Modify | The cases that named `factory:tiers` and `run_from` read the role. A plan entry carries `declares`. A called test flow's step runs the groups its caller gives |
| 62 | `tests/test_doctor.py` | Modify | `flow_commands` names the group commands a test step and a `factory verify` action may run, and the preflight finds a missing one |
| 63 | `tests/test_isolation.py` | Modify | `gate.TOLD` is `FACTORY_SCOPE`, `FACTORY_BASE` and `FACTORY_TIER` |
| 64 | `tests/isolation.py` | Modify | Clears the three names of `gate.TOLD` |
| 65 | `tests/test_evalselect.py` | Modify | `gate.SCOPE` set to `all` runs every case |
| 66 | `tests/test_evals.py` | Modify | Its cases that read this repository's settings go to `tests/repo/test_own_settings.py`. The evals group is `cost = "paid"` |
| 67 | `tests/test_ci_suites.py` | Modify | Its cases that read this repository's workflows go to `tests/repo/test_own_settings.py` |
| 68 | `tests/test_script_outcomes.py` | Modify | The `sync` step's after action is `factory verify --tiers gate` |
| 69 | `tests/test_machine_tools.py` | Modify | The catalog's `pants` entry parses and names a check and an install for each platform |
| 70 | `engine/tests/test_ops.py` | Modify | `input_change` sets a declared input from ticks and from a pick, and refuses an unoffered value |
| 71 | `engine/tests/test_flow_desk.py` | Modify | A step whose block declares inputs offers them as tick boxes or a choice grid, with the step's values ticked |
| 72 | `tests/test_values_guard.py`, `tests/test_at_once_guard.py`, `tests/test_flow_ids_guard.py`, `tests/test_name.py`, `tests/test_nothing_unused.py`, `tests/test_stores.py`, `tests/test_launcher.py` | Create | Each re-exports its moved test from `tests/repo/` for a run pinned to the gate from before this change; each goes when no open run is pinned to a commit before it |
| 73 | `tests/test_suite_rule.py` | Create | Empty, for the same pinned gate, which names it; it goes under the same condition |
| 74 | `tests/BUILD` | Modify | The eight modules above are a `pinned-gate` target with `skip_tests`, left out of `tests` |

The rules files the build may change: `.factory.toml` (row 22: the groups and the gate), `CLAUDE.md` (row 25),
`.github/workflows/ci.yml` (row 23), the shipped blocks and flows (rows 41 to 50) and the two skills (rows 51, 52).
`.factory/` is not changed.

## Technical Design

### The system at a glance

```
 a flow, as the person arranges it on its page          (each box is a regular step: added, removed, moved, timed)
 ... -> [Build] -> [Run the tests  tiers: gate tests types  scope: changed] -> [Scope] -> ... -> [Land]
              ^                     |  on failure: back to Build, each failing test by name
              +---------------------+

 gate.py (factory verify --step): plan(tiers, scope, what git says changed)
        | gate   ([verify] commands: self-checks, tests/repo)        always, whole
        | tests  changed: pants --changed-since=$FACTORY_BASE --changed-dependents=direct ... test
        |        all:     pants test ::                              the tool selects, caches, runs side by side,
        |                                                            writes JUnit to dist/test/reports
        | types  when engine/**, runtime/**, plugins/**              a group its tool cannot narrow: by paths
        | evals  (paid)                                              only when a step names it
        |  each group holds one machine test slot ([at_once] tests)
        v
 tiers.md, the step's record: per group, per command, each failing test   (the step's Output part shows it)
```

### What the trial measured

The person asked for selection that is generic, simple, kept by an existing tool, and permissive before landing,
because the landing runs every test. Four ways were tried on this repository; the data is kept in this step's
folder (`pants-replay.tsv`, `testmon-replay.tsv`, `direct-import-replay.tsv` and the scripts that made them).

| Way | What it reads | What it picked, over 41 commits of `main` | Verdict |
|---|---|---|---|
| `pytest-impacted` 0.47.3 | the static import graph, transitive | 140 to 146 of 143 test files for any `sfactory` change; 0 for a change to a non-Python file, silently | Too wide for code, blind to data |
| `pytest-testmon` 2.4.2 | coverage per test, kept in `.testmondata` | 0 to 447 of ~606 tests on a 20-file sample, mean 31%; 48 to 86 s against 108 s whole | A stored map per checkout; blind to data files |
| The direct imports (an `ast` script) | which test files import a changed module | 1 to 20 of 141 typically; 77 to 93 for `config`, `gh` | The right area, but a script of our own |
| **Pants 2.33.2**, `--changed-dependents=direct` | imports and declared files, by target | 1 to 13 test files for a small change, 11 to 88 typically, 78 to 188 for `config`, `gh` and merges; 0 for docs | **Chosen**: the immediate area, kept by the tool |

Pants was checked against every caveat:
- It runs on Python 3.15 and resolves `engine/requirements.lock`.
- Dependency inference handles this repo's two `tests` packages with the source-root tie-break.
- It sees uncommitted edits and new untracked test files.
- It runs 19 test files in 51 s in parallel.
- It caches each result by content in a machine-wide store, which every worktree shares.
- It writes JUnit XML for cached results too.
- `tailor --check` passes with five recursive BUILD files.

What it needs:
- A test that reads a file no import brings must declare it. Until the trial declared the plugin's data, 17 of 20
  sampled test files failed loudly in the sandbox; none failed silently.
- A test whose subject is the whole repository cannot run in a sandbox, which has no `.git` and holds only declared
  files. Pants' workspace environment does not run Python tests: it needs Pants' own pex in the workspace. So those
  tests are the gate's.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Who selects the tests a change needs | The project's test tool, through a group's `changed` command | Selection by imports and declared files is what build tools (Pants, Bazel, Nx, Gradle) do, and they keep it as the code changes. The factory stays generic: a jest project writes `jest --changedSince=$FACTORY_BASE`, a Go one `go test` of the changed packages |
| How far `changed` reaches | Direct dependents only (Pants `--changed-dependents=direct`) | The immediate area, as the person asked. Transitive picked about 200 of 232 test files for any code change, which is the whole suite. The landing runs every group, so what `changed` leaves out is still caught before it lands |
| Testing in a flow | A regular step, "Run the tests", placed after the build in the shipped delivery flows; `on_fail` goes back to the build | The person adds, removes and moves it, and sees its time, like any step. The build's after actions no longer run tests. A failure starts the build again with its re-entry files, the step's record among them, in place of resuming the same session |
| The step's inputs | `tiers` (the groups, several) and `scope` (`changed` or `all`) | Two words a person reads. What a group costs is the group's: `all` is every group but the paid ones, and a paid group runs where a step names it |
| How the panel offers the groups | A block declares each input's values (`[inputs.<name>]`: what it is, a fixed list or a project fact, one or several); the step's panel offers them with the Desk's tick boxes and choice grid | Generic: any block's inputs get choices this way. No page or part for tests alone |
| How a person runs some tests elsewhere (weekly, only at landing) | A new group whose commands select those tests by the tool's own mark (a Pants tag, a pytest marker), the other groups' commands leaving them out; each step names the groups it runs | All of it is data: a tag, a group and a step's input |
| A group its tool cannot narrow | It keeps `when`, and runs whole when the change touches it | mypy keeps its own cache and evals select their cases themselves. `when` is now the exception, not the way tests are mapped |
| Tests that read the whole repository | `tests/repo/`, run by the gate on every change, skipped by Pants | They cannot run in a sandbox and they judge every change anyway. A folder is their one owner |
| Data a test reads | Declared once, where it is owned: the plugin's data with its code, and a top-level group a test names in `overrides` | A missing declaration fails loudly in the sandbox. A declared one makes a change to that file select that test |
| What the factory keeps of a run | The step's record (`tiers.md`) in its folder, and nothing else | The tool owns its cache. The step's time and result are the run log's, as for every step |
| Per-test results | Read from the tool's JUnit XML (`report`) | JUnit XML is what pytest, Pants, jest, Go, Gradle and Maven write. One reader names each failing test, for any tool |
| Machine load | One machine-wide test slot by default (`[at_once] tests`) | The tool spreads one run over every core (Pants' default parallelism is the cores), so two at once only share them. A count on the engine settings like the others |
| The tool on a machine | A catalog entry (`tools.toml`), installed by `factory machine setup` | The factory's way to install a tool. No tool is named in code |
| The tool in CI | `pantsbuild/actions/init-pants` in the Tests job | Pants' own action caches the launcher and its store across runs |
| The engine's and the runtime's CI jobs | Unchanged in this part; Part 2 runs them through the tool, sharded | Their jobs check other things too (the installed package, the measured shards). On the machine they already run through Pants |
| The gate | `[verify] commands` is the group `gate`, in every step that asks for all groups | One way to ask for it (`--tiers gate`) in place of `--no-tiers` |
| The test-suite flow | `tiers: all, scope: all` | The quality department's flow states its inputs, so a flow that places it can give others |
| `factory:tiers` | Retired, run as `factory:verify` for a release | One block for every test step |
| `test_suite_rule.py` | Deleted | The build no longer runs tests; the step the person places says how much, and the guard keeps an agent from running a group whole |

### Prior art

- **Pants** (`--changed-since`, `--changed-dependents`), **Bazel** with `bazel-diff`, **Nx** `affected` and
  **Turborepo** `--filter=...[base]`: a change selects targets by the build graph, and the tool caches results by
  content. This design gives the graph and the cache to such a tool and keeps only the placing.
- **jest** `--findRelatedTests` and `--changedSince`, and **`go test`** on the changed packages: the same idea inside a
  test runner. A tier's `changed` command is where each is written.
- **Meta's Predictive Test Selection**, **Gradle Develocity PTS** and **Launchable**: a model learns which tests fail
  for which change. The person rejected scoring; selection here is by graph only, and the landing runs all.
- **Google TAP**: every change runs its affected tests before submit, and everything runs after. That is `changed`
  at the build and `all` at the landing.
- **JUnit XML**: the de facto report format, read by GitHub, GitLab, Jenkins and Buildkite alike.

### This repository's tool: Pants

```toml
# pants.toml  (the whole file)
[GLOBAL]
pants_version = "2.33.2"
backend_packages = ["pants.backend.python"]

[source]
# the import roots: the repo (a sketch under docs/), tests (helpers by top-level name: `import isolation`), the
# plugin (`sfactory`, `skillcheck`), the runtime (`factory_runtime`) and the engine (`engine`)
root_patterns = ["/", "/tests", "/plugins/factory", "/runtime", "/engine"]

[python]
interpreter_constraints = ["==3.15.*"]  # .python-version: the one Python
tailor_requirements_targets = false     # engine/BUILD names requirements.lock itself

[python-bootstrap]
search_path = ["<PATH>"]

[python-infer]
assets = true                            # a string that names a file in the repo is a dependency on it
unowned_dependency_behavior = "warning"  # an import of a module no target owns is said, never silent
ambiguity_resolution = "by_source_root"  # tests/ and engine/tests/ both hold a `tests` package: the nearest wins

[test]
report = true  # JUnit XML in dist/test/reports: the factory counts each test from it (sfactory/junit.py)
```

```python
# BUILD  (the whole file)
# The repo's own files that a test may read, in groups: a test names the group it reads in tests/BUILD `overrides`,
# so a change to that file runs that test. No test depends on them all.
resources(name="settings", sources=[".factory.toml", ".skillcheck.toml", ".python-version", "pyproject.toml"])
resources(name="docs", sources=["docs/**/*", "!docs/**/*.py", "CLAUDE.md", "README.md"])
resources(name="home", sources=["home/**/*", "install.sh"])
resources(name="github", sources=[".github/**/*", "action.yml"])
resources(name="manifest", sources=[".claude-plugin/**/*"])
python_sources(name="sketches", sources=["docs/**/*.py"])
```

```python
# tests/BUILD  (the whole file)
python_sources(name="helpers", sources=["*.py", "!test_*.py"])

# The unit tests of every area, each run in a sandbox with what its imports bring. A test that reads a file no import
# brings names it here, so it is in the sandbox and a change to it runs that test; one that reads the whole
# repository belongs in repo/.
python_tests(
    name="tests",
    sources=["test_*.py"],
    overrides={
        "test_skillcheck.py": {"dependencies": ["//:docs", "//:settings", "//:manifest"]},
        "test_engine_install.py": {"dependencies": ["//:home"]},
    },
)
resources(name="fixtures", sources=["fixtures/**/*"])

# The tests whose subject is the whole repository: the gate runs them on every change ([verify] commands), never here.
python_sources(name="repo-helpers", sources=["repo/*.py", "!repo/test_*.py"])
python_tests(name="repo", sources=["repo/test_*.py"], skip_tests=True)
```

The two `overrides` shown are those the trial found. The build adds one entry for each test the PR's CI shows failing
in the sandbox for a file it reads (a `FileNotFoundError` naming a repository path), and an entry for `:fixtures` on
each test that reads them.

```python
# plugins/factory/BUILD  (the whole file)
# The plugin's code reads its data at run time (flows, blocks, catalogs, skills): a sandbox holds it with the code.
python_sources(name="code", sources=["**/*.py"], dependencies=[":data"])
resources(name="data", sources=["**/*", "!**/*.py", "!**/BUILD", "!**/__pycache__/**"])
```

```python
# runtime/BUILD  (the whole file)
python_sources(name="code", sources=["factory_runtime/**/*.py"], dependencies=[":data"])
resources(name="data", sources=["factory_runtime/**/*", "!factory_runtime/**/*.py", "!**/__pycache__/**"])
python_sources(name="test-helpers", sources=["tests/**/*.py", "!tests/**/test_*.py"])
python_tests(name="tests", sources=["tests/**/test_*.py"])
```

```python
# engine/BUILD  (the whole file)
python_requirements(name="reqs", source="requirements.lock")
python_sources(name="code", sources=["engine/**/*.py"])
python_sources(name="test-helpers", sources=["tests/**/*.py", "!tests/**/test_*.py"])
python_tests(name="tests", sources=["tests/**/test_*.py"])
```

A data-only change (a flow, a block, a catalog) reaches the tests through the code that reads it, two steps away, so
`changed` does not run them. The gate holds what a data change most often breaks (`sdlc check` for flows and blocks,
`skillcheck` for skills), the evals tier runs for skills by its paths, and the landing runs all. That is the
permissiveness the person allowed before landing.

A test that needs a program or a variable from the machine gets it through `[test] extra_env_vars` with a comment
saying why, one name at a time, never `PATH` whole. `PATH` differs by worktree (its `.venv/bin`), and a value in the
cache key that differs by worktree would stop worktrees sharing results.

`tests/repo/` holds the tests moved out of `tests/` (rows 8 to 19). The build moves each with `git mv`, so its history
follows. A test that imports a helper by top-level name (`from test_flow import`) still finds it, because
`unittest discover -t tests` puts `tests/` on the path. Which other tests read the whole repository, the PR's CI shows:
a test that fails in the sandbox because there is no `.git`, or because it globs a folder and finds it partial, moves
there too. One that reads a single file declares it instead.

```toml
# .factory.toml  ([verify] and the tiers, replacing today's)
[verify]                   # the gate, the tier `gate`: every change passes it; the self-checks and the tests whose
commands = [               # subject is the whole repository (tests/repo/), which no sandbox can hold
  "PYTHONPATH=plugins/factory python3 -m skillcheck . --strict",
  "PYTHONPATH=plugins/factory python3 -m sfactory os check",
  "PYTHONPATH=plugins/factory python3 -m sfactory sdlc check",
  "python3 -m unittest discover -s tests/repo -t tests",
]

[[verify.tier]]            # every Python test, through Pants (pants.toml, the BUILD files): at `changed` the tests of what
name = "tests"             # the change touches, read from the imports and the declared files; each in a sandbox, cached
changed = "pants --changed-since=\"$FACTORY_BASE\" --changed-dependents=direct --filter-target-type=python_test test"
commands = ["pants test ::"]
report = "dist/test/reports"

[[verify.tier]]            # the engine's types: mypy keeps its own cache, so a run after a small change takes seconds
name = "types"
when = ["engine/**", "runtime/**", "plugins/factory/**"]
commands = ["cd engine && ../.venv/bin/python -m mypy engine"]

[[verify.tier]]            # a real agent with the changed skills returns its result and says blocked when it should
name = "evals"             # (plugins/factory/evals/README.md): paid model calls, so only a step that names it runs it
cost = "paid"
when = ["plugins/factory/skills/**", "plugins/factory/evals/**", "plugins/factory/sfactory/agentresult.py"]  # what its cases read (evals/README.md)
commands = ["PYTHONPATH=plugins/factory python3 -m sfactory evals run -- claude plugin eval plugins/factory --trust-plugin --scaffold --ablation none --runs 1 --model sonnet --allow-tools Write Edit --no-publish --max-cost-usd 5 ${FACTORY_OUT:+--output-dir \"$FACTORY_OUT\"}"]
result = "aggregate-result.json"   # in a flow step, written to the step's folder and kept whole: its record shows every case
```

#### A new group, and where it runs

The person controls the groups and where each runs, and nothing in code changes for it. A group is a tier, and its
tests are the ones the tool's command selects. To run some tests only weekly, the person takes three steps:

1. **Mark the tests in the tool.** With Pants, a tag on their target, in the BUILD file that owns them: a folder of
   their own (`python_tests(name="slow", sources=["slow/test_*.py"], tags=["weekly"])`) or an `overrides` entry
   (`"test_x.py": {"tags": ["weekly"]}`).
2. **Declare the group and take it out of the others.** The `weekly` tier runs those tests, and the `tests` tier
   leaves them out. Each tier's two commands filter by the tag, so the groups never overlap:

   ```toml
   [[verify.tier]]
   name = "tests"
   changed = "pants --changed-since=\"$FACTORY_BASE\" --changed-dependents=direct --filter-target-type=python_test --tag=-weekly test"
   commands = ["pants --tag=-weekly test ::"]
   report = "dist/test/reports"

   [[verify.tier]]
   name = "weekly"
   changed = "pants --changed-since=\"$FACTORY_BASE\" --changed-dependents=direct --filter-target-type=python_test --tag=weekly test"
   commands = ["pants --tag=weekly test ::"]
   report = "dist/test/reports"
   ```

3. **Say where it runs, in the flows.** Each step that runs tests names its groups in its `tiers` input. The weekly
   flow (Part 2) places the test step with `{"tiers": "weekly", "scope": "all"}`. The landing's step (Part 2) and the
   build state the groups they hold, without `weekly` (`"tiers": "gate tests types"`). Moving a group between steps
   is a change to those inputs in a flow's draft, ticked on the step's panel from the project's groups.

`sdlc check` warns of a group no flow runs (`unrun_tiers`), so a group is never left with no place. `tiers: all`
still means every free group, which a step that should not hold `weekly` replaces with the names it holds. The tool's
own words (Pants tags, a jest project, a pytest marker `-m weekly`) carve the tests, and the factory reads only the
tier's commands.

```yaml
# .github/workflows/ci.yml  (the `test` job's steps after "Fetch the config branch when it exists")
      - uses: pantsbuild/actions/init-pants@0aaef864bd133c4055feb6adad0bfdce0de1c2e4 # v11
        with:
          gha-cache-key: v0-${{ runner.os }}
          named-caches-hash: ${{ hashFiles('engine/requirements.lock', 'pants.toml') }}
      # every unit test of the repository through Pants, as on the machine; the whole-repository tests as the gate runs them
      - run: 'pants test tests::'
      - run: python3 -m unittest discover -s tests/repo -t tests -v
      - run: PYTHONPATH=plugins/factory python3 -m skillcheck . --strict --format github
      - run: PYTHONPATH=plugins/factory python3 -m sfactory ci check
      - run: PYTHONPATH=plugins/factory python3 -m sfactory os check
      - run: PYTHONPATH=plugins/factory python3 -m sfactory sdlc check
```

```toml
# plugins/factory/sfactory/machine/tools.toml  (after [tools.docker])
[tools.pants]  # the Pants launcher (scie-pants): it fetches the version a repo's pants.toml pins, once per machine
check = "pants --version"
brew = "brew install pantsbuild/tap/pants"
default = "curl --proto '=https' --tlsv1.2 -fsSL https://static.pantsbuild.org/setup/get-pants.sh | bash -s -- --bin-dir \"$HOME/.local/bin\""
hint = "the launcher is in ~/.local/bin: add it to PATH"
```

`CLAUDE.md` rule 2 gains, after "(`runtime/` and `engine/` are the exceptions: …)": "; a project's test tool (here
Pants, `pants.toml`) is a development tool its tiers run, installed by `factory machine setup`, never imported". "Check
before you push" changes its first line to `factory verify --list` (what the tiers would run for this change) and
`pants test tests/test_x.py` (the tests you name, in the sandbox CI uses).

### The declaration: `config.py`

```python
# plugins/factory/sfactory/config.py  (replaces Tier and _tiers)
FREE, PAID = "free", "paid"  # what a tier costs to run: nothing but the machine, or a model's calls
SCOPE_CHANGED, SCOPE_ALL = "changed", "all"  # how much of a tier a step asks for (gate.py owns the words)


@dataclass(frozen=True)
class Tier:
    """A group of the project's tests (`[[verify.tier]]`). At scope `all` it runs `commands`. At scope `changed` it runs
    `changed`, the project's tool given the commit the change starts from ($FACTORY_BASE), or, with none, `commands`
    when the change touches `when`."""
    name: str
    commands: list[str]  # every test of the tier; empty: the paths it declares need only the gate
    changed: str = ""  # the tests of what the change touches, as the project's tool selects them
    when: list[str] = field(default_factory=lambda: ["**"])  # the paths a change must touch for it to run at `changed`
    cost: str = FREE
    report: str = ""  # the repo-relative folder its commands write JUnit XML in (sfactory/junit.py)
    result: str = ""  # the file its commands write in the step's folder ($FACTORY_OUT): its typed result, kept whole

    def at(self, scope: str) -> list[str]:
        """The commands it runs at `scope`."""
        return [self.changed] if scope == SCOPE_CHANGED and self.changed else list(self.commands)


TIER_KEYS = ("name", "when", "commands", "changed", "cost", "report", "result")


def _tiers(raw: object, path: Path) -> list[Tier]:
    """`[[verify.tier]]` tables, checked: a name, what it runs, the paths it covers, what it costs, where it reports."""
    if not isinstance(raw, list):
        raise ConfigError(f"{path}: verify.tier must be an array of tables ([[verify.tier]])")
    out = []
    for n, body in enumerate(raw, 1):
        where = f"{path}: verify.tier #{n}"
        if not isinstance(body, dict):
            raise ConfigError(f"{where} must be a table")
        body = {k: v for k, v in body.items() if f"verify.tier.{k}" not in RETIRED_KEYS}
        if bad := sorted(set(body) - set(TIER_KEYS)):
            raise ConfigError(f"{where}: unknown key {', '.join(bad)} (known: {', '.join(TIER_KEYS)})")
        name = body.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ConfigError(f"{where}.name must be text")
        if name in ("gate", "all"):
            raise ConfigError(f"{where}: `{name}` is a word of the runner (the gate is [verify] commands; `all` asks "
                              "every tier): name the tier otherwise")
        when, commands = body.get("when", ["**"]), body.get("commands")
        if not isinstance(when, list) or not when or not all(isinstance(v, str) and v.strip() for v in when):
            raise ConfigError(f"{where} ({name}).when must be a non-empty list of text (left out: every path)")
        if not isinstance(commands, list) or not all(isinstance(v, str) and v.strip() for v in commands):
            raise ConfigError(f"{where} ({name}).commands must be a list of text (empty: its paths need only the gate)")
        changed = body.get("changed", "")
        if not isinstance(changed, str):
            raise ConfigError(f"{where} ({name}).changed must be text: the command that runs the tests of what the "
                              "change touches ($FACTORY_BASE: the commit it starts from)")
        cost = body.get("cost", FREE)
        if cost not in (FREE, PAID):
            raise ConfigError(f"{where} ({name}).cost is {FREE} or {PAID} (a model's calls)")
        report = body.get("report", "")
        if not isinstance(report, str) or (report and (Path(report).is_absolute() or ".." in Path(report).parts)):
            raise ConfigError(f"{where} ({name}).report must be a folder in the repo: where its commands write JUnit XML")
        result = body.get("result", "")
        if not isinstance(result, str) or (result and (Path(result).name != result or result in (".", ".."))):
            raise ConfigError(f"{where} ({name}).result must be a file name: the file its commands write in the step's "
                              "folder ($FACTORY_OUT)")
        out.append(Tier(name, list(commands), changed.strip(), list(when), cost, report.strip().rstrip("/"), result))
    if len({t.name for t in out}) != len(out):
        raise ConfigError(f"{path}: verify.tier names must be distinct")
    return out
```

`tiers_for` stays as it is: a path no tier's `when` covers runs every tier. A tier that leaves `when` out covers every
path, so with one such tier every path is covered, and the tool decides. `RETIRED_KEYS` keeps
`verify.tier.affected` and `verify.tier.top` as they are: the scope `changed` is a new key, and an old `affected` is
still ignored with its reason.

### JUnit reports: `junit.py`

```python
# plugins/factory/sfactory/junit.py  (the whole file)
"""Test reports in JUnit XML, as a project's test tool writes them (Pants' `[test] report`, pytest's `--junitxml`,
jest-junit, go-junit-report, Gradle, Maven Surefire): how many tests ran, failed and were skipped, and each failure
with its first line. The one reader of them. Standard library only; the files are the project's own tool's, and
expat refuses the entity expansions that would make one costly to read."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

SUITES = ("testsuites", "testsuite")  # the root element of a report, either form


@dataclass(frozen=True)
class Failed:
    test: str  # `classname.name`, as the report names the case
    says: str  # the first line of its failure or error message; "" when it gives none


@dataclass(frozen=True)
class Report:
    tests: int
    failed: int  # failures and errors alike: a test that did not pass
    skipped: int
    seconds: float  # the cases' own times, summed: not the clock of the run, which runs them side by side
    failures: tuple[Failed, ...]
    unread: tuple[str, ...]  # files under the folder that are not a report this reads: named, never counted as none


def read(folder: Path) -> Report | None:
    """Every `*.xml` under `folder`, summed; None when it holds none (the tool wrote no report, or ran no test)."""
    files = sorted(folder.rglob("*.xml")) if folder.is_dir() else []
    if not files:
        return None
    tests = failed = skipped = 0
    seconds = 0.0
    failures: list[Failed] = []
    unread: list[str] = []
    for path in files:
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError):
            unread.append(path.relative_to(folder).as_posix())
            continue
        if root.tag not in SUITES:
            unread.append(path.relative_to(folder).as_posix())
            continue
        for case in root.iter("testcase"):
            tests += 1
            seconds += _seconds(case.get("time"))
            bad = case.find("failure")
            if bad is None:
                bad = case.find("error")
            if bad is not None:
                failed += 1
                failures.append(Failed(_name(case), _first(bad.get("message") or bad.text or "")))
            elif case.find("skipped") is not None:
                skipped += 1
    return Report(tests, failed, skipped, seconds, tuple(failures), tuple(unread))


def _name(case: ET.Element) -> str:
    return ".".join(p for p in (case.get("classname", ""), case.get("name", "")) if p)


def _first(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def _seconds(raw: str | None) -> float:
    try:
        return max(float(raw or 0), 0.0)
    except ValueError:
        return 0.0
```

### One test slot per machine: `atonce.py`

```python
# plugins/factory/sfactory/atonce.py  (AtOnce gains `tests`, after `local`)
    tests: int = 1  # the project's test tiers running at once on this machine: one, because a test tool spreads one
                    # run over every core itself (Pants' and pytest-xdist's default), so a second only shares them
```

```python
# plugins/factory/sfactory/atonce.py  (COUNTS, after the `local` row)
    Count("tests", "Test runs", "the projects' test tiers running at once on this machine, over every run and "
          "project; the test tool spreads each over every core itself", "one: each run takes every core"),
```

```python
# plugins/factory/sfactory/atonce.py  (after `slots`; imports gain `os`, `contextmanager`, `ExitStack`, `Iterator`)
@contextmanager
def held(name: str, n: int) -> Iterator[None]:
    """One of `n` slots named `name`, shared by every process on this machine: a lock file each, in the factory's state
    folder. `with` it takes a free slot, else waits for one; the slot comes back when the block or its process ends,
    a crash too (an flock goes with its process)."""
    from . import locks, stores

    folder = stores.state_dir() / "at-once"
    with ExitStack() as stack:
        for i in range(n):
            try:
                stack.enter_context(locks.held(folder / f"{name}.{i}.lock", blocking=False))
                break
            except BlockingIOError:
                continue
        else:  # every slot is held: wait on one, which the OS hands over as its holder ends
            stack.enter_context(locks.held(folder / f"{name}.{os.getpid() % n}.lock"))
        yield
```

### The runner: `gate.py`

```python
# plugins/factory/sfactory/gate.py  (the whole file)
"""The project's tests: the one owner of what proves a change here, and the one runner of it. Standard library only.

    factory verify [--tiers WORDS] [--scope changed|all] [--base BRANCH] [--list] [--step]

`[verify] commands` are the gate, the tier `gate`: the quick checks and the tests whose subject is the whole
repository, run whole by every step that asks for it. `[[verify.tier]]` are the project's tests in groups. Which of a
tier's tests a change needs is the project's own test tool's to say: its `changed` command, given the commit the
change starts from as $FACTORY_BASE. A tier its tool cannot narrow runs whole when the change touches its `when`
paths. A step asks with two words:

- `tiers`: `all` (the default: the gate and every tier but the paid ones) or tier names (`gate`, `evals`): only those;
- `scope`: `changed` (the default: what the change touches) or `all` (every test).

When git cannot tell what changed, `changed` is read as `all`: no test is skipped for want of information. `--step`
reads the words from the step's inputs ($FACTORY_IN_TIERS, $FACTORY_IN_SCOPE) and keeps the record (`tiers.md`)
and each command's whole output in the step's folder ($FACTORY_OUT). Each tier runs holding one of the machine's test
slots (`[at_once] tests`).
"""

from __future__ import annotations

import argparse
import contextlib
import os
import shlex
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import atonce, causes, junit, lenses, runenv
from . import config as config_mod
from .excerpt import failure_lines
from .ui import fmt

ALL, CHANGED = config_mod.SCOPE_ALL, config_mod.SCOPE_CHANGED
SCOPES = (CHANGED, ALL)
GATE = "gate"  # the tier that is `[verify] commands`
PAID = config_mod.PAID  # a tier `all` leaves out: it runs where a step names it
KEPT = "tiers.md"  # the record a step keeps in its folder
SCOPE = "FACTORY_SCOPE"  # told to each tier's commands: the scope they run at (an evals command runs all at `all`)
BASE = "FACTORY_BASE"  # told to each tier's commands: the commit the change starts from ("" when git cannot tell)
TIER = "FACTORY_TIER"  # told to each tier's commands in a step: the tier they run for (`ran_nothing`)
TOLD = (SCOPE, BASE, TIER)  # every name a run tells its commands: a test run clears each (tests/isolation.py)
NOTHING = "ran-nothing"  # `<tier>.ran-nothing` in the step's folder: its command found nothing of its own to run
SLOT = "tests"  # the machine's test slots: `[at_once] tests`


@dataclass(frozen=True)
class Ask:
    """What a step asks the runner for."""
    names: tuple[str, ...]  # the tiers it names; (): all of them but the paid ones, the gate first
    scope: str

    def words(self) -> str:
        return f"tiers {', '.join(self.names) or ALL}, scope {self.scope}"


def asked(tiers: str = "", scope: str = "") -> Ask:
    """The two words as a step's inputs or a command line give them; a word left out is its default."""
    names = tuple(tiers.replace(",", " ").split())
    return Ask(() if names == (ALL,) else names, scope.strip() or CHANGED)


def declared(cfg: config_mod.Config) -> list[config_mod.Tier]:
    """Every tier of the project, the gate first."""
    return [config_mod.Tier(GATE, list(cfg.verify)), *cfg.verify_tiers]


def problems(cfg: config_mod.Config, ask: Ask) -> list[str]:
    """What is wrong with an ask, in words; [] when nothing is."""
    known = [t.name for t in declared(cfg)]
    found = [f"no tier `{n}`: the project's tiers are {', '.join(known)}" for n in ask.names if n not in known + [ALL]]
    if ALL in ask.names:
        found.append("`all` asks every tier: it is not named beside others")
    if ask.scope not in SCOPES:
        found.append(f"scope is one of {', '.join(SCOPES)}, not `{ask.scope}`")
    return found


@dataclass(frozen=True)
class Planned:
    """A tier asked for: what it runs, or why it does not."""
    tier: config_mod.Tier
    commands: tuple[str, ...]  # (): it does not run, for `why`
    why: str = ""


def plan(cfg: config_mod.Config, ask: Ask, changed: list[str] | None) -> list[Planned]:
    """Each tier the ask selects (by name; `all`: every one but the paid ones), with its commands at the scope; at
    `changed`, a tier the change does not touch (`config.tiers_for`) says so. `changed` None (git could not tell):
    every one at `all`."""
    scope = ALL if changed is None else ask.scope
    touched = None if scope == ALL else {t.name for t in config_mod.tiers_for(cfg, changed)}
    out = []
    for tier in declared(cfg):
        if ask.names and tier.name not in ask.names:
            continue
        if not ask.names and tier.cost == PAID:  # `all` spends nothing: a paid tier runs where a step names it
            continue
        if touched is not None and tier.name != GATE and tier.name not in touched:
            out.append(Planned(tier, (), f"the change touches none of its paths ({', '.join(tier.when)})"))
            continue
        out.append(Planned(tier, tuple(tier.at(scope)), "" if tier.at(scope) else "it runs nothing of its own"))
    return out


def whole(cfg: config_mod.Config) -> list[str]:
    """Every command that runs a tier whole (scope `all`), the gate's too: what an agent never runs (guard.py)."""
    return list(dict.fromkeys(c for t in declared(cfg) for c in t.commands))


def may_run(cfg: config_mod.Config, ask: Ask) -> list[str]:
    """Every command the ask could run, at either scope and whatever changes: what a preflight must find."""
    return list(dict.fromkeys(c for t in declared(cfg) if (t.name in ask.names if ask.names else t.cost != PAID)
                              for c in [*t.commands, *([t.changed] if t.changed else [])]))


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="factory verify", description=__doc__.split("\n\n")[0])
    ap.add_argument("--tiers", default="", help="`all` (the default: the gate and every tier) or tier names, `gate` too")
    ap.add_argument("--scope", default="", help="`changed` (the default: what the change touches) or `all`")
    ap.add_argument("--base", default="", help="the branch the change is measured against (default: the default branch)")
    ap.add_argument("--list", action="store_true", help="say what would run and run nothing")
    ap.add_argument("--step", action="store_true", help="in a flow step: its inputs ask, and its folder keeps the record")
    return ap


def line_asks(line: str, inputs: dict[str, Any]) -> Ask | None:
    """What a before or after action's shell line asks the runner for: `factory verify` and its flags (`--step`: the
    step's own `inputs`); None when the line does not run it."""
    try:
        words = shlex.split(line)
    except ValueError:
        return None
    if words[:2] != ["factory", "verify"]:
        return None
    args = _parser().parse_known_args(words[2:])[0]
    if args.step:
        said = {k: v for k, v in inputs.items() if isinstance(v, str)}
        return asked(said.get("tiers", ""), said.get("scope", ""))
    return asked(args.tiers, args.scope)


def ran_nothing(why: str, env: dict[str, str] | None = None) -> None:
    """A tier's command says it found nothing of its own to run (`why`, one line): in a step, a file beside its result,
    which then is not asked for (`unwritten`), and the record says why. Outside a step nothing is written."""
    env = os.environ if env is None else env
    if env.get(TIER) and env.get("FACTORY_OUT"):
        (Path(env["FACTORY_OUT"]) / f"{env[TIER]}.{NOTHING}").write_text(why.strip() + "\n")


def _nothing(out: Path, tier: str) -> str | None:
    try:
        return (out / f"{tier}.{NOTHING}").read_text().strip()
    except OSError:
        return None


@dataclass(frozen=True)
class Ran:
    """One command's end."""
    command: str
    code: int
    seconds: float
    log: str  # its whole output's file in the step's folder; "" by hand, where it went to the terminal


@dataclass(frozen=True)
class TierEnd:
    """One tier's run."""
    planned: Planned
    scope: str
    ran: tuple[Ran, ...]  # stops at the first command that failed
    report: junit.Report | None  # None: the tier keeps no report, or its tool wrote none
    seconds: float

    @property
    def passed(self) -> bool:
        return all(r.code == 0 for r in self.ran)


def run_tier(cfg: config_mod.Config, p: Planned, scope: str, env: dict[str, str], out: Path | None,
             say: Callable[[str], None]) -> TierEnd:
    """The tier's commands one after another, holding one of the machine's test slots, to the first that fails; its
    report folder emptied before and read after (kept whole in the step's folder). `out` None (by hand): each
    command's output goes to the terminal."""
    report = cfg.root / p.tier.report if p.tier.report else None
    if report is not None:
        shutil.rmtree(report, ignore_errors=True)
    env = {**env, TIER: p.tier.name} if out is not None else env
    ran: list[Ran] = []
    began = time.monotonic()
    with atonce.held(SLOT, atonce.machine().tests):
        for n, line in enumerate(p.commands, 1):
            say(f"$ {line}")
            start = time.monotonic()
            log = f"{p.tier.name}.{n}.log" if out is not None else ""
            with open(out / log, "wb") if out is not None else contextlib.nullcontext() as sink:
                code = subprocess.run(line, shell=True, cwd=cfg.root, env=env, stdout=sink,
                                      stderr=subprocess.STDOUT if sink is not None else None).returncode
            ran.append(Ran(line, code, time.monotonic() - start, log))
            if code:
                break
    got = junit.read(report) if report is not None else None
    if got is not None and out is not None:
        shutil.copytree(report, out / f"{p.tier.name}.report", dirs_exist_ok=True)
    return TierEnd(p, scope, tuple(ran), got, time.monotonic() - began)


def record(ask: Ask, against: str, changed: list[str] | None, planned: list[Planned], ends: list[TierEnd],
           out: Path) -> str:
    """The step's record (`tiers.md`), for a later step and the person: what was asked and against what; per tier
    whether it ran and at which scope, how each command ended with its whole output beside it, the tool's count of
    tests and each failing test by name (else the failing lines of the output); a tier's typed result whole; why a tier
    did not run, or why its command found nothing of its own to run."""
    from . import evalresult

    lines = [f"Asked: {ask.words()}."]
    lines.append(f"Git could not tell what changed against {against}: every tier ran whole." if changed is None else
                 f"The change: {len(changed):,} file{'s' if len(changed) != 1 else ''} against {against}.")
    ended = {e.planned.tier.name: e for e in ends}
    for p in planned:
        name = p.tier.name
        if name not in ended:
            lines.append(f"- {name}: not run: {p.why}")
            continue
        e = ended[name]
        counted = (f"; {e.report.tests:,} tests, {e.report.failed:,} failed, {e.report.skipped:,} skipped "
                   f"(its report kept as {name}.report)" if e.report is not None else
                   "; its tool wrote no report" if p.tier.report else "")
        lines.append(f"- {name}, at scope {e.scope}: {'passed' if e.passed else 'failed'} in "
                     f"{fmt.duration(e.seconds)}{counted}")
        for command in p.commands:
            got = next((r for r in e.ran if r.command == command), None)
            if got is None:
                lines.append(f"  - `{command}`: not reached, an earlier command failed")
                continue
            end = "passed" if got.code == 0 else f"failed ({causes.said(got.code)})"
            lines.append(f"  - `{command}`: {end} in {fmt.duration(got.seconds)}; its whole output: {got.log}")
            if got.code and e.report is not None and e.report.failures:
                lines += [f"    - {f.test}: {f.says}" if f.says else f"    - {f.test}" for f in e.report.failures]
            elif got.code:
                with contextlib.suppress(OSError):
                    lines += [f"    {line}" for line in failure_lines((out / got.log).read_text(errors="replace"))]
        if e.report is not None and e.report.unread:
            lines.append(f"  - its report folder held files that are not JUnit XML: {', '.join(e.report.unread)}")
        if (why := _nothing(out, name)) is not None:
            lines.append(f"  - it found nothing of its own to run: {why}")
        elif p.tier.result:
            lines += _result(p.tier.result, out, evalresult)
    return "\n".join(lines) + "\n"


def _result(name: str, out: Path, reader: Any) -> list[str]:
    """A tier's typed result, as the record shows it: kept whole beside it, and every case of it read."""
    path = out / name
    if not path.exists():
        return [f"  - its result: {name} was not written"]
    got = reader.read(path)
    if got is None:
        return [f"  - its result: kept whole as {name}; its shape is not one the factory reads"]
    return [f"  - its result, kept whole as {name}:", *(f"    {line}" if line else "" for line in reader.lines(got))]


def unwritten(ends: list[TierEnd], out: Path) -> list[str]:
    """The typed results (`result`) of the tiers that ran which their commands did not write in the step's folder, but
    for a tier whose command said it found nothing to run."""
    return [e.planned.tier.result for e in ends if e.planned.tier.result and not (out / e.planned.tier.result).exists()
            and _nothing(out, e.planned.tier.name) is None]


def main(argv: list[str], cfg: config_mod.Config, out: Callable[[str], None] = print) -> int:
    args = _parser().parse_args(argv)
    folder = os.environ.get("FACTORY_OUT", "")
    if args.step and not folder:
        out("factory verify --step: runs in a flow step ($FACTORY_OUT names its folder)")
        return 2
    env_in = os.environ.get
    ask = (asked(env_in("FACTORY_IN_TIERS", ""), env_in("FACTORY_IN_SCOPE", ""))
           if args.step else asked(args.tiers, args.scope))
    if wrong := problems(cfg, ask):
        out("factory verify: " + "; ".join(wrong))
        return 2
    if not cfg.explicit >= {"verify.commands"}:
        out("factory verify: .factory.toml states no [verify] commands: say how a change is proven here")
        return 1
    against = args.base or cfg.default_branch
    got = lenses.diff(cfg.root, against, work_tree=True)
    changed = got[0] if got else None
    base = (lenses.base(cfg.root, against) or "") if got else ""
    if changed is None:
        out(f"cannot tell what changed against {against}: every tier runs whole")
    planned = plan(cfg, ask, changed)
    if args.list:
        for p in planned:
            out(f"{p.tier.name}: " + ("; ".join(p.commands) if p.commands else f"not run: {p.why}"))
        return 0
    scope = ALL if changed is None else ask.scope
    step = Path(folder) if args.step else None
    env = {**runenv.with_tools(cfg, cfg.root, dict(os.environ)), SCOPE: scope, BASE: base}
    ends = [run_tier(cfg, p, scope, env, step, out) for p in planned if p.commands]
    code = next((r.code for e in ends for r in e.ran if r.code), 0)
    if step is not None:
        (step / KEPT).write_text(record(ask, against, changed, planned, ends, step))
        out((step / KEPT).read_text())  # the record last: the step's ending, in the build's re-entry files, names the failing tests
        if not code and (missing := unwritten(ends, step)):
            out(f"did not write {', '.join(missing)}")
            return 1
    out(f"passes: {len(ends)} tier{'s' if len(ends) != 1 else ''}" if not code else
        f"FAILS: {', '.join(e.planned.tier.name for e in ends if not e.passed)}")
    return code
```

```python
# plugins/factory/sfactory/lenses.py  (before `diff`; `diff`'s work-tree branch reads its start from it)
def base(root: Path, branch: str) -> str | None:
    """The commit the checkout's branch starts from against `branch` (the merge base, the remote's copy first), or None
    when git cannot tell. What a change is measured from: `diff` and a test tool's `--changed-since`."""
    for ref in (f"origin/{branch}", branch):
        got = _git(root, "merge-base", ref, "HEAD")
        if got is not None and got.strip():
            return got.strip()
    return None
```

In `diff`, the work-tree branch's `start = _git(root, "merge-base", ref, "HEAD")` and its check become
`start = base(root, base_ref)`, read once before the loop over refs, with the loop kept only for the committed
branch's `ref...HEAD` form. The function's result and its callers stay as they are.

`cli.py` keeps `factory verify` dispatching to `gate.main`. Its help line becomes "run the project's tests for this
branch's change: the gate and the tiers, at the scope asked". `--no-tiers` is gone: `--tiers gate` is the gate alone.

### The one test step and the engine

```toml
# plugins/factory/sdlc/blocks/verify.toml  (the whole file)
kind = "script"
role = "verify"
name = "Run the tests"
does = "Runs the project's tests on this machine (`factory verify --step`): the groups its input `tiers` names, as much of each as its input `scope` says. Each group runs holding one of the machine's test slots. It keeps `tiers.md`, the record: per group whether it ran, at which scope, each command's end with its whole output beside it, the tool's count of tests and each failing test by name, and a group's typed result whole. Passes when every group that ran passed."
run = ["factory verify --step"]
reads = ["verify_tiers"]

[inputs.tiers]
says = "The groups it runs (not given: every group but the paid ones)"
choices = "verify_tiers"  # the project's groups, `gate` first, and `all`
many = true

[inputs.scope]
says = "How much of each group (not given: the tests of what the change touches)"
choices = { changed = "The tests of what the change touches, as the project's tool picks them", all = "Every test of each group" }
```

```toml
# plugins/factory/sdlc/blocks/implement-feature.toml  ([defaults]: the comment above `after`, and `after`)
# it writes the design (its checklist, and the Files table when the build needs more): the design's rules after it,
# as after every step that writes it, so a slip goes back to the same session before scope or review reads the design.
# Its tests are the flow's step after it ("Run the tests"), which a person places, times and changes like any step.
# Between them, code keeps the build's answers to the review's bar (answers.json: an empty list when the bar sent the
# build nothing, else, with none kept, a failure naming the keys it owes), so the agent never writes a constant file
after = [
  { name = "the design holds: it is there, its looks and its scope are declared right, and the task's blockers are links on it", run = "factory task step scope" },
  { name = "the build's answers to the review's bar are kept", run = "factory lenses --answers \"$FACTORY_OUT\"" },
]
```

`quick-change.toml` loses the same action and says the same. `resolve-merge.toml`'s action becomes
`{ name = "the project's gate passes", run = "factory verify --tiers gate" }`, with its comment naming the gate group:
a merge's resolution is checked inside its own step, which is that block's contract.

```json
// plugins/factory/sdlc/flows/feature-delivery.json  (after the `build` step)
    {
      "id": "tests",
      "block": "factory:verify",
      "description": "Run the tests of what the build changed: the gate and every free group, each as its tool picks",
      "inputs": {
        "tiers": "all",
        "scope": "changed"
      },
      "makes": [
        "tiers.md"
      ],
      "on_fail": {
        "back_to": "build"
      }
    },
```

```json
// plugins/factory/sdlc/flows/feature-delivery.json  (after `revise-merge`, whose `exits` becomes {"ok": "revise-tests"})
    {
      "id": "revise-tests",
      "block": "factory:verify",
      "side": true,
      "description": "Run the tests of what the revision changed",
      "inputs": {
        "tiers": "all",
        "scope": "changed"
      },
      "makes": [
        "tiers.md"
      ],
      "on_fail": {
        "back_to": "revise-merge"
      },
      "exits": {
        "ok": "gate"
      }
    },
```

```json
// plugins/factory/sdlc/flows/feature-delivery.json  (the `evals` step; quick-change.json's is the same)
    {
      "id": "evals",
      "block": "factory:verify",
      "description": "Run the paid tests the change touches (a real agent's evals): on this machine, never in CI; with none touched it passes at once",
      "inputs": {
        "tiers": "evals"
      },
      "makes": [
        "tiers.md"
      ],
      "on_fail": {
        "back_to": "build"
      }
    },
```

`quick-change.json` gets the same `tests` step after its `build`. Its `build` step carries its own `after` list,
which replaces the block's, so the gate action goes from there as well.

```json
// plugins/factory/sdlc/flows/doctor.json  (the `gate` step)
    {"id": "gate", "block": "factory:verify", "description": "The project's gate: its quick checks", "inputs": {"tiers": "gate"}, "on_fail": "continue"},
```

```json
// plugins/factory/sdlc/flows/test-suite.json  (the whole file)
{
  "name": "Tests",
  "description": "Runs the project's tests: every free group, whole, on this machine. A flow that places it gives the groups and the scope it wants (its call's inputs); a change here changes what every flow that places it runs.",
  "department": "quality",
  "triggers": [{"manual": true, "on": "project"}],
  "steps": [
    {"id": "run", "block": "factory:verify", "description": "The tests", "inputs": {"tiers": "all", "scope": "all"}}
  ]
}
```

A failure of the `tests` step goes back to the build as every `back_to` does. The build runs again with its re-entry
files, which hold the failing step's ending: the runner prints `tiers.md` last, so its failing tests by name are what
the ending's lines show. The agent does not pick the tests that prove it; the step does, and the person sees the step.

In `flow.py`, `_entry`'s script branch drops `run_from`:

```python
# plugins/factory/sfactory/flow.py  (_entry, the script branch)
    elif block.kind == "script":
        entry.update(commands=list(block.run), on_fail=value.get("on_fail", "stop"), announce=value.get("announce", ""),
                     transient_exits=list(value.get("transient_exits", [])),
                     exits=dict(value.get("exits") or {}), outcomes=list(block.outcomes),
                     hands_over=list(block.hands_over), waits=list(block.waits), role=block.role)
```

`_execute`'s non-production branch runs the step's commands and nothing of the gate's: the runner keeps its own record.

```python
# plugins/factory/sfactory/flow.py  (_execute, from `else:` to the end of the function)
    else:
        actions = [{"run": c, "name": c} for c in step_commands(project, run, entry)]
        outputs.result_path(outputs.folder(run.id, step, row.attempt)).unlink(missing_ok=True)  # each read says anew
        ok, results = (False, []) if problem else _actions(run, row.seq, row.attempt, step, "run", actions, given,
                                                                   started, bool(entry.get("waits")),
                                                                   lines=project.cfg.logs.excerpt_lines)
        waits = outputs.read_waits(outputs.folder(run.id, step, row.attempt)) if ok and entry.get("waits") else None
        if waits is not None:  # not yet: the step stays open, the run held for the event and holding no place
            said = outputs.read_result(outputs.folder(run.id, step, row.attempt))[0]
            about = outputs.read_about(outputs.folder(run.id, step, row.attempt))
            gave = runlog.await_event(run_id, entry["waits"], waits, said, about)
            return {"step": step, "ok": False, "result": "waiting", "hooks": results, "outputs": {},
                    "waits": {"events": list(entry["waits"]), "match": waits, "says": said,
                              **({"about": about} if about else {})}, "gave_place": gave,
                    "announce": "", "events": outputs.read_events(outputs.folder(run.id, step, row.attempt)),
                    "starts": [], "hands_over": entry.get("hands_over", [])}
    return _close_script(project, run, row, entry, ok, problem, results, slept)
```

```python
# plugins/factory/sfactory/flow.py  (replaces asked_tiers, every_tier, named_tiers and step_commands)
def step_commands(project: sdlc.Project, run: runlog.Run, entry: dict[str, Any]) -> list[str]:
    """What a script step runs: its block's commands, as written (a test step's is `factory verify --step`, which
    reads its inputs itself)."""
    return list(entry["commands"])


def changed_since_tests(project: sdlc.Project, run: runlog.Run, step: str, own: str) -> tuple[bool, str]:
    """(whether `step` changed files since a test step (role `verify`) last passed in the run, its name). `step` is
    named as the flow of the asking step (`own`) names it. An attempt whose tree could not be read counts as a change;
    a step the flow does not have is an error, never "nothing changed"."""
    entries = {e["id"]: e for e in plan(project, run.process)}
    target = callflow.sibling(own, step)
    if target not in entries:
        raise FlowError(f"no step `{target}` in this flow: the input `step` names an earlier step")
    tests = {i for i, e in entries.items() if e.get("role") == sdlc.VERIFY}
    proved = max((s.seq for s in run.steps if s.result == "ok" and s.step in tests), default=0)
    changed = any(o["seq"] > proved and o["step"] == target and (o["files"] or not o["after"])
                  for o in runlog.outputs(run.id))
    return changed, entries[target]["name"]
```

`_actions` loses its `whole` argument with its one user. A step's environment already carries its inputs as
`FACTORY_IN_<NAME>` (`flow.step_env`), so `factory verify --step` reads `FACTORY_IN_TIERS` and `FACTORY_IN_SCOPE`
with nothing new in the engine.

```python
# plugins/factory/sfactory/runenv.py
def flow_commands(cfg: Config, process: str | None = None) -> dict[str, list[str]]:
    """The shell lines each flow runs itself: a script step's commands, the `run` of a before/after action, and the
    tier commands each step may ask the runner for (`sdlc.tier_asks`, `gate.may_run`). Every flow, or the one named."""
    from . import flow, gate, sdlc

    project = sdlc.load(cfg)
    found: dict[str, list[str]] = {}
    for pid in project.processes:
        if process and pid != process:
            continue
        try:
            entries = flow.plan(project, pid)
        except flow.FlowError:
            continue  # a flow the factory cannot plan is `sdlc check`'s to report
        for entry in entries:
            where = f"flow {pid}, step {entry['id']}"
            lines = [c for c in entry.get("commands", []) if isinstance(c, str)]
            for phase in ("before", "after"):
                lines += [a["run"] for a in entry.get(phase, []) if isinstance(a, dict) and isinstance(a.get("run"), str)]
            for ask, _ in sdlc.tier_asks(project, entry):
                lines += gate.may_run(cfg, ask)
            if lines:
                found.setdefault(where, []).extend(dict.fromkeys(lines))
    return found
```

```python
# plugins/factory/sfactory/guard.py  (full_suite: the list it holds a command against)
    listed = [*gate.whole(cfg), *cfg.upgrade.deprecation_check]
```

So `pants test ::` (a tier at `all`) is refused to an agent, as `unittest discover -s tests` was, while
`pants test tests/test_flow.py` and the tier's `changed` command are not. `factory verify` stays refused to an agent:
it is the flow's test step's.

```python
# plugins/factory/sfactory/evalselect.py  (the line that read gate.EVERY)
    if names_its_cases(command) or env.get(gate.SCOPE) == gate.ALL:  # the step asked for every test: all of it
```

### A call's inputs: `callflow.py`

```python
# plugins/factory/sfactory/callflow.py
CALL_KEYS = frozenset({"id", "block", "flow", "stage", "description", "when", "requires", "side", "on_fail", "exits",
                       "inputs"})
```

In `_call`, after the `exits` block and before `side`:

```python
# plugins/factory/sfactory/callflow.py  (_call, after `if "exits" in step:` and its body)
    if "inputs" in step:  # what the call gives the called flow: each input, on every step of it that states that input
        given = step["inputs"]
        if not isinstance(given, dict) or not all(isinstance(k, str) and sdlc.INPUT.fullmatch(k) for k in given):
            return refuse("`inputs` on a call is {NAME: value}: the inputs it gives the called flow's steps")
        for name, value in given.items():
            takers = [s for s in every if isinstance(s.get("inputs"), dict) and name in s["inputs"]]
            if not takers:
                return refuse(f"`inputs.{name}`: no step of `{target}` states the input `{name}`; a call gives only "
                              "an input its steps state, and theirs is the value when the flow runs by itself")
            roles = {getattr(project.blocks.get(str(s.get("block", ""))), "role", "") for s in takers}
            if len(roles) > 1:  # one name, steps of different kinds: the caller could not mean them all
                return refuse(f"`inputs.{name}`: steps of different kinds state it in `{target}` "
                              f"({', '.join(str(s.get('id')) for s in takers)}); a call gives an input to steps of one kind")
            value = copy.deepcopy(value)
            if isinstance(value, dict):  # a `from` or `decision` names a step of the caller
                for key in ("from", "decision"):
                    if isinstance(value.get(key), str):
                        value[key] = rename.get(value[key], value[key])
            for s in takers:
                s["inputs"][name] = copy.deepcopy(value)
```

A step states an input when its own `inputs` name it: run by itself, it gives that value; called, the caller's value
replaces it. The inputs pass down through a call inside a call, because the inner call's steps are already expanded
into `every` when the outer call reads them. `sdlc.input_problems` checks each given value on the expanded step as it
checks a step's own. A flow that places `test-suite` with `{"inputs": {"scope": "changed"}}` runs the change's tests.

### A block's declared inputs: `sdlc.py`, `flow.py`, `ops.py`, `pages.py`

Any block may say what each of its inputs takes, so a step's panel offers those values and `check` refuses others.
"Run the tests" is the first block to use it; any block whose input has a known set of values can do the same.

```python
# plugins/factory/sfactory/sdlc.py  (beside Block; Block gains `inputs: dict[str, InputSpec]`, BLOCK_KEYS gains "inputs")
@dataclass(frozen=True)
class InputSpec:
    """An input a block declares (`[inputs.<name>]`): what it is, the values it takes, and whether a step gives several
    (space-separated). A face offers exactly these values; `check` refuses any other."""
    says: str
    choices: tuple[tuple[str, str], ...] = ()  # (value, words): a fixed list
    fact: str = ""  # else the values are a project fact's (`INPUT_FACTS`)
    many: bool = False


def _tier_choices(cfg: config_mod.Config) -> list[tuple[str, str]]:
    """The project's groups as a test step offers them: `all`, the gate, then each group with what it holds."""
    from . import gate

    out = [(gate.ALL, "Every group but the paid ones")]
    for t in gate.declared(cfg):
        what = ("the quick checks every change passes" if t.name == gate.GATE else
                "the tests of what a change touches, as its tool picks them" if t.changed else
                f"runs when a change touches {', '.join(t.when)}")
        out.append((t.name, f"{t.name}: {what}" + (" (paid: a model's calls)" if t.cost == config_mod.PAID else "")))
    return out


INPUT_FACTS: dict[str, Callable[[config_mod.Config], list[tuple[str, str]]]] = {"verify_tiers": _tier_choices}
INPUT_SPEC_KEYS = ("says", "choices", "many")


def _input_specs(raw: object) -> tuple[dict[str, InputSpec], list[str]]:
    """A block's `[inputs.<name>]` tables, checked: (the specs, the problems)."""
    if raw is None:
        return {}, []
    if not isinstance(raw, dict):
        return {}, ["`inputs` is a table of [inputs.<name>] tables"]
    specs: dict[str, InputSpec] = {}
    problems: list[str] = []
    for name, body in raw.items():
        where = f"inputs.{name}"
        if not isinstance(name, str) or not INPUT.fullmatch(name) or not isinstance(body, dict):
            problems.append(f"{where}: a lowercase name and a table")
            continue
        if bad := sorted(set(body) - set(INPUT_SPEC_KEYS)):
            problems.append(f"{where}: unknown key {', '.join(bad)} (known: {', '.join(INPUT_SPEC_KEYS)})")
            continue
        choices = body.get("choices")
        if isinstance(choices, str) and choices in INPUT_FACTS:
            fixed, fact = (), choices
        elif isinstance(choices, dict) and choices and all(isinstance(v, str) for v in choices.values()):
            fixed, fact = tuple((str(k), v) for k, v in choices.items()), ""
        else:
            problems.append(f"{where}.choices: a table of value = words, or a project fact ({', '.join(INPUT_FACTS)})")
            continue
        specs[name] = InputSpec(str(body.get("says", "")), fixed, fact, body.get("many") is True)
    return specs, problems


def input_values(cfg: config_mod.Config, spec: InputSpec) -> list[tuple[str, str]]:
    """The (value, words) an input takes: its block's list, or the project fact's now."""
    return list(spec.choices) if not spec.fact else INPUT_FACTS[spec.fact](cfg)


def declared_problems(cfg: config_mod.Config, block: Block, inputs: dict[str, Any]) -> list[str]:
    """Each input a step gives that its block declares, with a value outside what the block offers."""
    found = []
    for name, spec in block.inputs.items():
        if name not in inputs:
            continue
        given = inputs[name]
        if not isinstance(given, str):
            found.append(f"input `{name}` is a word from its block's list")
            continue
        offered = [v for v, _ in input_values(cfg, spec)]
        values = given.split() if spec.many else [given.strip()]
        if wrong := [v for v in values if v not in offered]:
            found.append(f"input `{name}`: {', '.join(wrong)} is not one of {', '.join(offered)}")
        elif not spec.many and len(given.split()) > 1:
            found.append(f"input `{name}` takes one value")
    return found
```

`load_block` reads `inputs` through `_input_specs` and adds its problems to the block's. `input_problems`, which
checks each step's inputs today, adds `declared_problems(project.cfg, block, step_inputs)` for the step as it runs
(a caller's inputs given), so a draft with a group the project does not have is refused before it goes live.

```python
# plugins/factory/sfactory/flow.py  (_entry: after `entry` is built, before the kind branches)
    entry["declares"] = {name: {"says": spec.says, "many": spec.many,
                                "choices": sdlc.input_values(project.cfg, spec)}
                         for name, spec in block.inputs.items()}
```

```python
# engine/engine/ops.py  (input_change: after the `remove-input` branch)
    declared = (entry.get("declares") or {}).get(name)
    if declared is not None:  # its block offers the values: the ticks (several) or the pick (one), nothing typed
        offered = [v for v, _ in declared["choices"]]
        picked = [v for v in offered if form.get(f"pick.{v}")] if declared["many"] else [form.get("pick", "")]
        if not picked or not set(picked) <= set(offered):
            raise OpError(f"pick {'one or more' if declared['many'] else 'one'} of: {', '.join(offered)}")
        inputs[name] = " ".join(picked)
        return inputs
```

```python
# engine/engine/desk/pages.py  (before inputs_html)
def declared_html(view: ops.FlowView, entry: dict[str, Any], form: str) -> str:
    """The inputs the step's block declares, each offered with the Desk's own parts: tick boxes for one that takes
    several, the choice grid for one; what the step gives now is ticked, and `says` tells what none means."""
    where = {"project": view.project_id, "process": view.process, "step": entry["id"]}
    given = entry.get("inputs") or {}
    out = []
    for name, d in (entry.get("declares") or {}).items():
        now = str(given.get(name, "")).split()
        if d["many"]:
            control = ui_form.checks("", d["says"] or name, [(f"pick.{v}", w, v in now) for v, w in d["choices"]],
                                     named=True)
        else:
            control = ui_form.choice_grid("pick", d["says"] or name,
                                          [ui_form.Choice(v, v, w) for v, w in d["choices"]], picked=now[0] if now else "")
        out.append(draft_form({**where, "op": "set-input", "name": name}, control, "Add to the draft", form)
                   if form else control)
    return "".join(out)
```

`inputs_html` starts with `declared_html(view, entry, form)` and lists, with Remove, only the inputs the block does
not declare. Without a draft (`form` empty) the same parts show the values, read only, as every panel part does.

### The rules `sdlc check` holds

```python
# plugins/factory/sfactory/sdlc.py  (module level, beside BLOCK_ALIASES)
VERIFY = "verify"  # the role of the step that runs the project's tests (catalog [roles]): code finds it by this
# A factory block that was retired: for a release, a step that names it runs as the block that replaces it with these
# inputs under its own (what the old block did by itself), and `check` warns with what to write.
RETIRED_BLOCKS: dict[str, tuple[str, dict[str, str], str]] = {
    "factory:tiers": ("factory:verify", {}, "`factory:verify` with the input `tiers` naming the groups"),
}
```

```python
# plugins/factory/sfactory/sdlc.py  (after elsewhere_problems)
def tier_asks(project: Project, step: dict[str, Any]) -> list[tuple[Any, str]]:
    """(gate.Ask, how) for each thing a step asks the runner for: its inputs when it is a test step (role `verify`,
    how "step"), and each before or after action that runs `factory verify` (how "before" or "after"). The one reading
    of who runs which groups: sdlc check and runenv."""
    from . import gate

    block = project.blocks.get(str(step.get("block", "")))
    if block is None:
        return []
    inputs = step.get("inputs") if isinstance(step.get("inputs"), dict) else {}
    said = {k: v for k, v in inputs.items() if isinstance(v, str)}
    found = [(gate.asked(said.get("tiers", ""), said.get("scope", "")), "step")] if block.role == VERIFY else []
    for phase in ("before", "after"):
        actions = step.get(phase, block.defaults.get(phase, []))
        for action in actions if isinstance(actions, list) else []:
            run = action.get("run") if isinstance(action, dict) else None
            if isinstance(run, str) and (got := gate.line_asks(run, inputs)) is not None:
                found.append((got, phase))
    return found


def tier_problems(project: Project) -> list[tuple[str, str]]:
    """(flow, problem) for each before or after action whose `factory verify` line asks for a group or a scope the
    runner refuses. A test step's own inputs are its block's declared inputs, which `declared_problems` holds."""
    from . import gate

    found = []
    for pid in project.processes:
        for step in flow_steps(project, pid):
            for ask, how in tier_asks(project, step):
                if how != "step":
                    found += [(pid, f"step `{step.get('id')}`, its {how} action: {p}")
                              for p in gate.problems(project.cfg, ask)]
    return found


def unrun_tiers(project: Project) -> list[str]:
    """The groups no flow runs: no step asks the runner for them, by name or `all`."""
    from . import gate

    run: set[str] = set()
    for pid in project.processes:
        for step in flow_steps(project, pid):
            for ask, _ in tier_asks(project, step):
                run |= {p.tier.name for p in gate.plan(project.cfg, ask, None)}
    return [t.name for t in project.cfg.verify_tiers if t.name not in run]
```

`live_problems` adds `errors += [f"{project.paths[pid]}: {p}" for pid, p in tier_problems(project)]`. `check` warns
`` f"group `{name}` is run by no flow: no step asks for it (by name, or `all` for a free group), so it never runs" ``
for each of `unrun_tiers(project)`. In Part 1 the landing's CI runs every test as before, which no step asks for in
these words, so a group is warned of only when no step of any flow names it; Part 2 reads the lane's `tiers`. A step
whose block is in `RETIRED_BLOCKS` is resolved where `BLOCK_ALIASES` are, and `check` warns
`` f"step `{id}`: block `{old}` is retired: write {RETIRED_BLOCKS[old][2]}" ``. `BLOCK_KEYS` loses `run_from`, `Block`
loses the field, `load_block`'s script check reads `raw.get("run")` alone, and the `run_from` error in `check` and
`step_face`'s `[run_from]` line go.

### What a person sees

Nothing is made for tests alone; each fact is where that kind of fact already is.

- **The step, in its flow.** "Run the tests" is a step on the flow page like any other: added from "Add a step"
  (the choice grid lists every block, this one among them), moved, removed, and published through the flow's
  draft. Its panel shows its runs with "Took", its result and its cost, as every step's does
  (`step_runs_html`), and the flow's own figures count it as a step.
- **Its groups and scope.** The panel's Inputs part offers the declared inputs: tick boxes of the project's groups,
  each with what it holds, and the two scopes. A change goes into the draft, and its preview shows the step's inputs
  before and after, as for any input.
- **What it found.** The panel's Output part shows the last run's kept files, `tiers.md` among them: per group, its
  time, the tests the tool ran and each failing test by name.
- **The groups themselves.** `[[verify.tier]]` is a project setting (`config.TABLES`, `IN_FORCE`), shown and changed
  on the project's settings like every table, through a pull request because its home is the code.
- **The machine's test slots.** `[at_once] tests` is a count in `atonce.COUNTS`, shown and changed on the engine's
  settings with the other counts.

## Principles

- principles.reuse: The project's test tool owns selection, the content cache, parallelism and per-test reports. The
  factory reuses what it has for the rest:
  - a flow step with its runs, times, Output part and draft;
  - `on_fail` back to the build, with re-entry files;
  - step inputs (`FACTORY_IN_*`), and the Desk's tick boxes and choice grid;
  - `[[verify.tier]]` and `tiers_for`, a project table setting, and `[at_once]` counts;
  - `locks.held`, `excerpt.failure_lines`, and `machine setup`'s tool catalog.

  Four selectors were weighed on this repo's history: pytest-impacted, testmon, a direct-import script and Pants
  (data in the step's folder). The one addition, a block declaring its inputs' values, is generic: no existing key
  says what an input takes.
- principles.a-flow: Testing is a step a flow places: the build's tests are the step after it, the landing's and the
  quality department's are steps of their flows, and a person adds, removes and moves each in a draft.
- principles.generic: No tool is named in factory code. A group's `changed` and `commands` are the project's own
  lines, its report is JUnit XML that every common tool writes, the tool's install is a catalog entry, and declared
  inputs serve any block. Pants is this repository's choice, made in its own files.
- principles.root-cause: The cause was that nothing knew which tests a change needs, so builds ran whole suites or
  hand-picked files, and hand globs drifted. The fix gives that knowledge to a tool that reads the code itself.
- principles.simple: One step with two inputs, one runner, two scopes, no page or store for tests. The earlier
  draft's content record, unit splitter, gate patches, cost input and Tiers table are gone. This repo's selection is
  five BUILD files with recursive globs.
- principles.prior-art: Pants and Bazel's changed-target selection, Nx affected, jest `--changedSince`, Google TAP's
  affected-then-all, and JUnit XML as the report (Prior art above). Predictive selection was weighed and rejected by
  the person.
- principles.scales: A new test file or module needs no declaration: the recursive globs take it and inference finds
  its imports. A new area needs one BUILD file, a new group one table and a tag. The cost of `changed` follows the
  size of the change, the tool's cache is shared by every worktree, and the test slot keeps parallel runs from
  oversubscribing the cores.
- principles.a-setting: `[at_once] tests` has a derived default (one, because each run takes every core). A group's
  commands, paths, cost and report are `.factory.toml` settings. Which groups and how much each flow runs are its
  steps' inputs, offered from the project's groups.
- principles.one-owner: The tool owns which tests go with which code. `gate.py` owns the asking words and the run.
  `junit.py` owns reading reports. A block owns what its inputs take. `sdlc.tier_asks` owns who asks for what.
- principles.one-pattern: Every test step is `factory:verify` with inputs, and every runner call is `factory verify`.
  `factory:tiers`, `--no-tiers` and the build's test after action are retired into it.
- principles.decision-first: The record leads with what was asked and against what, then each failing test by name;
  the panel offers the groups by what each holds.
- principles.no-magic-values: Behaviour follows the change (git), the tool's graph and the step's inputs. The one
  chosen number, `[at_once] tests = 1`, is derived from the tool taking every core, and is a setting.
- principles.code-over-agent: Selecting, running, recording and judging tests is a script step. The agent writes code
  and tests and runs the files it writes by name; it never picks what proves its work.

## Constraints & Verification

- Names: `gate.Ask`, `gate.asked`, `gate.plan`, `gate.Planned`, `gate.run_tier`, `gate.TierEnd`, `gate.record`,
  `gate.whole`, `gate.may_run`, `gate.line_asks`; `junit.read`, `junit.Report`; `atonce.held`; `lenses.base`;
  `config.Tier.at`; `sdlc.InputSpec`, `sdlc.INPUT_FACTS`, `sdlc.input_values`, `sdlc.declared_problems`;
  `pages.declared_html`. The scopes are `changed` and `all`.
- `gate.py` and `junit.py` are standard library only. Factory code names no test tool; only this repo's `pants.toml`,
  BUILD files, `.factory.toml`, `ci.yml`, `CLAUDE.md` and the catalog entry name Pants.
- An unknown group or scope exits 2 with what is known; in a flow, the step's declared inputs and `tier_problems`
  refuse it before it goes live. A group named `gate` or `all` is refused at load.
- `all` never runs a paid group; a step that names a paid group runs it.
- Git cannot tell what changed: every asked group runs at `all`, and the record says so. A group's tool writes no
  report: the record says "its tool wrote no report" and counts nothing, never zero tests. A report file that is not
  JUnit is named as unread.
- A command that fails stops its group; the other groups still run, so one step shows every failure. The exit code
  is the first failure's, so `causes.said` reads it.
- The report folder is emptied before each group runs, so a stale report is never read.
- A report folder that git tracks files in is refused by one rule, `gate.tracked_reports(cfg, tiers)`: `sdlc check`
  asks it of every tier on the change's own tree, and the runner asks it of the tiers it runs, as a guard.
- An agent never runs a group whole (`guard.full_suite` holds `gate.whole`), and never `factory verify`.
- No test sleeps: `held` is tested with real processes and locks, holding and releasing them in order.
- Do not add a page, a page part or a store for tests. Do not keep a map of tests to files, a content identity, or
  per-test history in the factory. Do not split a group's tests in the factory.
- Do not add `PATH` to Pants' `extra_env_vars`.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | Words and defaults | `tests/test_verify_gate.py` | tests | `asked("")` is all and `changed`; `asked("all")` is all; names split on commas and spaces |
| 2 | Problems | `tests/test_verify_gate.py` | tests | An unknown group and scope each said; `all` beside a name refused |
| 3 | Plan and the paid rule | `tests/test_verify_gate.py` | tests | `all` leaves a paid group out; naming it runs it; the gate always runs with `all` |
| 4 | Plan at `changed` | `tests/test_verify_gate.py` | tests | A group with `changed` runs that command; a `when` group the change misses says why |
| 5 | Plan when git cannot tell | `tests/test_verify_gate.py` | tests | `changed` None runs every group at `all` |
| 6 | Told names | `tests/test_verify_gate.py` | tests | A fixture group's command writes its environment: `FACTORY_SCOPE`, `FACTORY_BASE` (the merge base of a fixture repo), `FACTORY_TIER` in a step |
| 7 | Report read into the record | `tests/test_verify_gate.py` | tests | A fixture group whose command writes a JUnit file with one failure: the record names the test and its message; a stale file left before is gone |
| 8 | A group with no report | `tests/test_verify_gate.py` | tests | Its record says the tool wrote no report and counts nothing |
| 9 | Failure stops a group, not the step | `tests/test_verify_gate.py` | tests | Two groups, the first fails: the second runs; the exit code is the first failure's |
| 10 | `--list`, `--step` | `tests/test_verify_gate.py` | tests | `--list` prints each group's commands or why not; `--step` without `FACTORY_OUT` exits 2; with it, reads `FACTORY_IN_*`, writes `tiers.md` and prints it last |
| 11 | `line_asks`, `whole` | `tests/test_verify_gate.py` | tests | `factory verify --tiers gate`, `--step` with inputs, a line that is not the runner; `whole` lists each group's whole commands and not its `changed` one |
| 12 | Group keys | `tests/test_verify_gate.py` | tests | `changed`, `cost`, `report` (absolute or `..` refused), `when` left out is every path, `at` by scope, `gate` refused as a name |
| 13 | JUnit forms | `tests/test_junit.py` | tests | Reports as Pants (pytest), jest-junit and go-junit-report write them: counts, failures and errors, skipped |
| 14 | JUnit edge cases | `tests/test_junit.py` | tests | No folder or no file: None. A broken file and a file of another root: named in `unread` |
| 15 | Slots across processes | `tests/test_at_once.py` | tests | With `n` 2, two child processes hold and a third waits until one ends (pipes order the steps, no sleep) |
| 16 | Declared inputs parse | `tests/test_sdlc.py` | tests | A fixed table, a project fact, `many`; an unknown key, an unknown fact and an empty table named |
| 17 | Declared values held | `tests/test_sdlc.py` | tests | A step giving a group the project lacks is refused in a draft; two values to a one-value input refused |
| 18 | `sdlc` rules | `tests/test_sdlc.py` | tests | An action's unknown group refused; a group no flow runs warned of; `factory:tiers` runs as `factory:verify` |
| 19 | Call inputs | `tests/test_callflow.py` | tests | An input reaches the steps that state it, through a call in a call; one no step states is refused; steps of two roles are refused |
| 20 | Shipped flows | `tests/test_suite_flows.py` | tests | A `tests` step follows each build with `scope: changed` and goes back to it; `revise-tests` follows `revise-merge` and exits to `gate`; evals steps name `evals`; `test-suite` states both inputs; doctor names `gate`; no build block runs `factory verify` after its agent |
| 21 | Flow | `tests/test_flow.py` | tests | `changed_since_tests` by role; a plan entry's `declares` with the project's groups; a called `test-suite` runs the groups its caller gives |
| 22 | Preflight | `tests/test_doctor.py` | tests | `flow_commands` lists a group's `changed` and whole commands; a missing program is found |
| 23 | Isolation | `tests/test_isolation.py` | tests | `gate.TOLD` is the three names `tests/isolation.py` clears |
| 24 | Evals scope | `tests/test_evalselect.py` | tests | `FACTORY_SCOPE=all` runs every case; `changed` selects by the change |
| 25 | Script outcomes | `tests/test_script_outcomes.py` | tests | The `sync` step's after action is `factory verify --tiers gate` |
| 26 | Tool catalog | `tests/test_machine_tools.py` | tests | The `pants` entry has a check, a brew install and a default |
| 27 | Input change | `engine/tests/test_ops.py` | tests | Ticks set `"gate tests"`; a pick sets `"all"`; an unoffered value is refused with the list |
| 28 | Panel | `engine/tests/test_flow_desk.py` | tests | A step with declared inputs shows tick boxes and a choice grid with its values ticked, and read only with no draft |
| 29 | Own settings | `tests/repo/test_own_settings.py` | gate | This repo's `.factory.toml` declares the evals group its cases select, and its workflows are the generated ones |

Fixtures to reuse: `make_project` in `tests/test_flow.py` for fixture projects and flows, `tests/shipped.py`
(`shipped_project()`) for the shipped flows and blocks, the fixture git repositories `test_verify_gate.py` already
builds, the flow-page fixtures of `engine/tests/test_flow_desk.py`, and `tests/isolation.py` for the environment. A
group's command in a test is a `python3 -c` line that writes what the test reads (its environment, a JUnit file),
never a real test tool.

## Looks

```toml
[[look]]
id = "flow-test-step"
page = "/sample/flow"
widths = [1280, 390]
schemes = ["light", "dark"]
```

## Implementation Checklist

1. [x] Create `pants.toml`, `BUILD`, `tests/BUILD`, `plugins/factory/BUILD`, `runtime/BUILD` and `engine/BUILD` as shown, and add Pants' work folders to `.gitignore`.
2. [x] Create `tests/repo/__init__.py`, and move with `git mv` into `tests/repo/` the tests of rows 8 to 15 and 17 to 19.
3. [x] Create `tests/repo/test_own_settings.py` from the repo-reading cases of `tests/test_evals.py` and `tests/test_ci_suites.py`, and delete those cases from both files.
4. [x] Delete `tests/test_suite_rule.py`.
5. [x] Add `[tools.pants]` to `plugins/factory/sfactory/machine/tools.toml`, with its test in `tests/test_machine_tools.py`.
6. [x] Change `Tier`, `_tiers`, `FREE`, `PAID` and the scope words in `plugins/factory/sfactory/config.py`, with their tests in `tests/test_verify_gate.py`.
7. [x] Create `plugins/factory/sfactory/junit.py` and `tests/test_junit.py`.
8. [x] Add `lenses.base` to `plugins/factory/sfactory/lenses.py` and read it in `diff`.
9. [x] Add `tests`, its `Count` and `held` to `plugins/factory/sfactory/atonce.py`, and create `tests/test_at_once.py`.
10. [x] Rewrite `plugins/factory/sfactory/gate.py` as shown, and the `verify` parser's help line in `plugins/factory/sfactory/cli.py`; then update `tests/test_verify_gate.py`.
11. [x] Change `full_suite` in `plugins/factory/sfactory/guard.py` to `gate.whole`.
12. [x] Change `plugins/factory/sfactory/evalselect.py` to read `gate.SCOPE`, and `tests/test_evalselect.py`.
13. [x] Change `tests/isolation.py` and `tests/test_isolation.py` to the three names of `gate.TOLD`.
14. [x] Add `InputSpec`, `INPUT_FACTS`, `_input_specs`, `input_values` and `declared_problems` to `plugins/factory/sfactory/sdlc.py`, read `inputs` in `load_block`, and add the declared check to `input_problems`.
15. [x] Add `inputs` to calls in `plugins/factory/sfactory/callflow.py`, with `tests/test_callflow.py`.
16. [x] Add `VERIFY`, `RETIRED_BLOCKS`, `tier_asks`, `tier_problems` and `unrun_tiers` to `plugins/factory/sfactory/sdlc.py`; drop `run_from`; wire `live_problems` and `check`; then update `tests/test_sdlc.py`.
17. [x] Add `declares` to `_entry` and remove the gate's special path from `plugins/factory/sfactory/flow.py` (`_entry`, `_execute`, `step_commands`, `changed_since_tests`, `_actions`' `whole`); update `tests/test_flow.py`.
18. [x] Change `flow_commands` in `plugins/factory/sfactory/runenv.py`, with `tests/test_doctor.py`.
19. [x] Rewrite `plugins/factory/sdlc/blocks/verify.toml`, delete `plugins/factory/sdlc/blocks/tiers.toml`, and change the after actions of `plugins/factory/sdlc/blocks/implement-feature.toml`, `plugins/factory/sdlc/blocks/quick-change.toml` and `plugins/factory/sdlc/blocks/resolve-merge.toml`.
20. [x] Change the role words in `plugins/factory/sdlc/catalog.toml`.
21. [x] Change `plugins/factory/sdlc/flows/feature-delivery.json`, `plugins/factory/sdlc/flows/quick-change.json`, `plugins/factory/sdlc/flows/doctor.json` and `plugins/factory/sdlc/flows/test-suite.json` as shown, then update `tests/test_suite_flows.py` and `tests/test_script_outcomes.py`.
22. [x] Change `plugins/factory/skills/implement-feature/SKILL.md` and `plugins/factory/skills/quick-change/SKILL.md`: the agent runs the tests it writes by name with the project's tool, and the flow's test step after it proves the work.
23. [x] Change `input_change` in `engine/engine/ops.py`, with `engine/tests/test_ops.py`.
24. [x] Add `declared_html` to `engine/engine/desk/pages.py` and start `inputs_html` with it; give the sample flow in `engine/engine/desk/samples.py` a "Run the tests" step; update `engine/tests/test_flow_desk.py`.
25. [x] Change `.factory.toml`'s `[verify]` and groups as shown.
26. [x] Change the Tests job of `.github/workflows/ci.yml` as shown.
27. [x] Change `CLAUDE.md` rule 2 and "Check before you push".
28. [x] Update `docs/factory-toml.md` (the group keys, the gate group, the scopes, `$FACTORY_BASE`, `[at_once] tests`, a new group) and `docs/factory-sdlc.md` (the one test step and its place after the build, a block's declared inputs, the retired block, a call's inputs).
29. [x] Run the tests named in Testing Approach (by file, `pants test <file>` for the unit tests and `python3 -m unittest` for `tests/repo/test_own_settings.py`) and fix what they report. Then add a `tests/BUILD` `overrides` entry, or move the test to `tests/repo/`, for each test the PR's CI shows failing only in the sandbox.

## Acceptance Criteria

- [x] `pants.toml` and the five BUILD files exist; `pants tailor --check ::` passes; no BUILD file lists a single module or test by hand except in `tests/BUILD` `overrides`.
- [x] `pants test tests::` passes in the PR's CI Tests job, and `python3 -m unittest discover -s tests/repo -t tests` passes there and in the gate.
- [x] `factory verify --list` on a branch that changes only `plugins/factory/sfactory/ci/shards.py` lists the gate, `tests` with its `changed` command and `types`, and not `evals` (paid).
- [x] `config.Tier` has `changed`, `cost` and `report`; `when` defaults to every path; a group named `gate` or `all` is refused.
- [x] `gate.main` with `--step` writes `tiers.md` naming each failing test from the group's JUnit report, prints it last, and exits with the first failure's code.
- [x] `junit.read` sums every report under a folder and names a file it cannot read, never counting it as zero.
- [x] `atonce.AtOnce.tests` defaults to 1, is in `atonce.COUNTS`, and `gate.run_tier` holds `atonce.held("tests", n)` while a group runs.
- [x] The shipped delivery flows have a `tests` step (`factory:verify`, `scope: changed`) after each build that goes back to it on failure, and no build block runs `factory verify` after its agent.
- [x] `verify.toml` declares `tiers` (the project's groups, several) and `scope`; a step giving a value outside them is refused by `sdlc check` and by a draft.
- [x] `plugins/factory/sdlc/blocks/tiers.toml` is gone; a flow that names `factory:tiers` runs as `factory:verify`, and `sdlc check` warns.
- [x] A call's `inputs` reach every step of the called flow that states that input.
- [x] `guard.full_suite` refuses `pants test ::` to an agent and allows `pants test tests/test_flow.py`.
- [x] No page, page part or store is added for tests: the step's time, runs and record show where every step's do.
- [ ] The flow page's test step offers its groups as tick boxes and its scope as a choice, with its values ticked, at desk and phone width in both themes (look:flow-test-step).

## Open Questions

- [x] How does the factory know which tests a change needs? Resolved with the person: the project's test tool, by
  imports and declared files; this repo adopts Pants. Not a stored map, and not a score.
- [x] Direct or transitive dependents for `changed`? Direct: transitive measured about 200 of 232 test files for any
  code change. The landing runs all.
- [x] Where do tests that read the whole repository go? `tests/repo/`, run by the gate on every change.
- [x] How does a person run some tests only weekly? A new group marked by the tool, named only by the weekly flow's
  step: no scope at landing (the person's choice).
- [x] Where does a person see and change testing? On the flow page, as a regular step with its time and inputs; no
  page for tests (the person's choice).
- [x] The build's tests: an after action that resumes the session, or a regular step? A regular step, so it is seen,
  timed and moved like any; a failure starts the build again with the record in its re-entry files.
- [ ] `[at_once] tests` default 1 or 2? Recommended: 1, because each run takes every core; a person who sees builds
  waiting raises it on the engine settings.
- [ ] How many of this repo's tests need an `overrides` entry or a move to `tests/repo/`? The trial suggests about
  one in ten. The PR's CI shows each, and the build fixes them in BUILD files, not in the tests.
- [ ] Add `dev` machines' `requires = ["pants"]` (a live `[machine]` setting on `factory/config`)? Recommended: yes,
  through `factory settings change` once this lands. Until a machine has it, the doctor's preflight names the
  missing `pants` before any run uses it.
- [ ] Should `sdlc check` stay in the gate? Recommended: yes, because flows and blocks are data that `changed` does
  not reach; if it proves slow, it moves to a group with `when` on the SDLC folders.

Found while building (each built with the recommended answer; nothing waits on them):

- [ ] A shipped flow, a project's patch of one, or a copy of one (`copied_from`) names the `evals` group, which most
  projects lack. Refuse it there too? Recommended: no. `sdlc.on_factory_text` says which flows are built on the
  factory's text. For those, `check`, the live check and `write_process` drop the "which the project does not declare"
  problem. The runner in a step records such a group "not run: the project declares no tier of that name" and passes.
  A project's own flow is still refused. A draft that newly names a missing group is refused everywhere
  (`flow.preview` drops only the problems the flow already had). By hand, `factory verify --tiers evals` still exits 2.
- [ ] The runner's own words for a failure: the design's record says `failed` for a group and a command, and the step
  ends on `FAILS: <groups>`. Built: `did not pass` in the record, and the last line names the first failure
  (`FAILS: unit: t.Case.test_bad: AssertionError: 1 != 2`). Recommended: keep this. With `failed` in its own lines,
  the line a question quotes (`excerpt.cause_line`, `flow._gist`) was the runner's summary, never the tool's words.
  A person asked about a step failing twice then saw "… FAILS: gate" in place of the failing test.
- [ ] `gate.main` returns `128 + signal` for a command a signal ended (the shell's convention), so `causes.stopped`
  reads it as stopped, not as a failure of the change. Recommended: keep.
- [ ] `atonce.held` uses `stores.place(stores.state_dir(), "at-once")` with a `Place("at-once", ...)` in `stores.py`.
  The design joined `state_dir() / "at-once"`, which `tests/repo/test_stores.py` refuses. Recommended: keep.
- [ ] `tests/isolation.py` puts a `factory` shim first on PATH that runs this checkout's launcher. Without it, a flow
  step's `factory verify --step` ran another clone's factory (~/.local/bin), or none in CI. Recommended: keep.
- [ ] Files beyond the Files table, each a test that read what changed, or a reference the design's change made false:
  `tests/repo/test_store_formats.py` and `store_formats.json` moved too (they import `owner_file` from `test_stores`);
  `tests/test_flow_causes.py` (TierTests, for the runner step); `tests/test_delivery_flow.py`,
  `tests/test_block_facts.py`, `tests/test_brief.py`, `tests/test_reentry.py`, `tests/test_retry_rule.py`
  (the steps, the record, the test block's `needs` gone); `engine/tests/test_flow_engine.py`,
  `engine/tests/test_actions.py`, `engine/tests/test_backlog_engine.py`; the shipped `design-to-main.json` (its
  patch skips `tests` and `revise-tests`, which `sdlc check` warned of); `config.RETIRED_KEYS`' reason for
  `verify.tier.affected`, which named `--no-tiers`. Recommended: keep. A project whose patch of `feature-delivery`
  skips `build` skips `tests` too, as `sdlc check` warns.
- [ ] Pants is not installed on this machine, so the build ran its tests with `python3 -m unittest` by name. Which
  tests need a `tests/BUILD` `overrides` entry is the PR's CI's to show. `factory verify --list` here reads the
  default branch's `.factory.toml` (a branch's file chooses nothing until it lands), so it still lists the old tiers.
- [x] **The build's gate check: the person chose the modules at the old paths (31 Dec).** The gate a run is judged by
  is the one pinned when the run started (`config.trusted`). For runs pinned before this change it runs `cd tests &&
  python3 -m unittest test_values_guard test_at_once_guard test_flow_ids_guard test_name test_nothing_unused test_stores
  test_suite_rule test_launcher`, and it runs again each time a run comes back to `build`, `revise-merge` or `sync`.
  No face marks a step ok, and a stopped run starts anew, so letting the check fail "once" was not a way through.
  Built (Files rows 72 to 74): seven modules at the old paths re-export the moved tests from `tests/repo/`, and
  `test_suite_rule.py` is empty. Each one's docstring says why it is there. `tests/BUILD` keeps them out of Pants' run.
  They go when no open run is pinned to a commit before this change.

Found while answering the review's bar (31 Dec; each built with the recommended answer, nothing waits on them):

- [ ] The retired `factory:tiers` is an entry of `BLOCK_ALIASES`, not a `RETIRED_BLOCKS` registry of its own: the two did
  the same at load. `check` now says, per step that names an old id, what to write (every rename gets it). Recommended:
  keep.
- [ ] `--no-tiers` stays for a release as a hidden alias of `--tiers gate` (`gate.RETIRED_FLAGS`), and `check` warns of
  it. An action line that names `factory verify` is the runner's whole line with flags it knows, else `check` refuses
  it (`gate.line_problems`), so `check` and the runner agree on which lines work. Recommended: keep.
- [ ] Which undeclared group a step may name is decided in one place, `sdlc.factory_inputs`: a value stands where the
  factory's own text of that step names it (the shipped flow of that id, each flow its patches extend, a copy's
  `copied_from`). It replaces `on_factory_text` and the four callers' filters; a draft that names a missing group
  elsewhere is refused. Recommended: keep.
- [ ] `all` beside a group is refused where it is given (`declared_problems`, the Desk's draft) from its owner
  (`gate.together`, through `sdlc.INPUT_FACTS`, whose entries now come from `gate.choices`). Recommended: keep.
- [ ] The build blocks say `needs_after = ["factory:verify"]`, and the shipped quick-change gains a `revise-tests` step
  after `revise-merge`, as feature-delivery has; the support-sync step "The project's gate on the merged tree" gives
  `tiers: gate`. Recommended: keep.
  Built so: `landing_problems` matches a later step through `_stands_for`, so a step that names the old id
  `factory:tiers` (a `BLOCK_ALIASES` entry) or a block the project `replace`s counts as `factory:verify`; `sdlc check`
  still warns to rename it.
- [ ] `tests/test_suite_rule.py` is the module it was (with Pants cases), not empty: the guard it tests is live.
  `suite._named` reads `pants test`: a recursive spec or a folder's target runs a whole area. Words after `--` go to the test
  tool and name no target (`pants test tests/test_x.py -- -k test_y` is a named run). Recommended: keep.
- [ ] A tier's report folder: `.` is refused, only its `*.xml` are removed and kept, and a folder git tracks files in
  is refused when the step runs and by `sdlc check` on the change's own tree. A wait for a test slot says whom it waits behind, and `tiers.md` keeps it apart from
  the run; a waiter takes whichever slot frees first. Recommended: keep. Showing the slots' holders on the counts' read
  is not built (a face change beyond this design).
- [ ] Without a draft, a step's declared inputs are read only, each value in words; the folded Inputs line names each
  declared input and its value (`tiers: not given, scope: changed`). Recommended: keep.


Found when the look step failed (31 Dec):

- [x] Resolved on main: commit 5fe00b6 ("A task command in a flow step reads the run's own settings") makes every
  `factory task` command read `config.governing`, and the engine's current build (305a80c45f13) carries it. Run with
  that build and this run's `FLOW_RUN`, `factory task design-path 899` on this worktree prints the design's path. The
  look step can run again as it is. This branch changes nothing for it. The question as first written:
- [x] The look step cannot pass in this run, and no change on this branch can fix that. The engine runs main's build
  (`FACTORY_CODE`). On main, `factory task` reads the checkout's `.factory.toml` (`config.load`) for every subcommand
  but `step` (`cli.task`). This branch's file now has the tier keys `changed`, `report` and `cost`, and a tier without
  `when`, and main's `_tiers` refuses them. So `factory task design-path` fails, the look gets no design ("give the
  design file"), and the task file has read "could not be read from the tracker" since build 2. Main's own rule says a
  step works by the run's pinned settings (`config.governing`: "reading the branch as it is now would hand old code new
  settings"), and `task` breaks it. That is the class: any change that adds a `.factory.toml` key breaks its own run.
  Recommended: land a small fix on main first, so `factory task` inside a flow step (`FLOW_RUN` set) reads
  `config.governing`, as `task step` already does. Then run the look step again. Other options: take or waive the look
  by hand for this run, or drop the new keys from this repo's `.factory.toml` until this lands. The last one leaves
  checklist item 25 undone.
- [x] Resolved in build 5: the Tests job's step is written quoted, `- run: 'pants test tests::'`, as the Technical
  Design's `ci.yml` example now writes it (quoted there in build 6). Unquoted, the colon that ends `tests::` opens a
  YAML mapping, so GitHub refused the whole file ("You have an error in your yaml syntax on line 39") and started no
  job: the landing's "checks ended with no check". Recommended answer, taken: quote it.

Found when the landing's tests failed (31 Dec, build 11; each built with the recommended answer, nothing waits on them):

- [ ] 40 test files failed in CI's Pants sandbox (`pants test tests::`), in four classes. Built in BUILD files, as
  item 29 says. Recommended: keep.
  - A flow step a test runs calls `factory`, and `tests/isolation.py`'s shim runs `python -m sfactory`, whose
    `__main__.py` no import brings (18 files). `tests/BUILD` gives `isolation.py` that one dependency, in `overrides`.
  - A test reads a fixture, a top-level file or a script by its path (`:fixtures`, `//:docs`, `//:home`,
    `//:github`, `//:settings`, `sfactory/ci/unitrunner.py`): an `overrides` entry each.
  - Departure, found at landing: `plugins/factory/sfactory/` has no BUILD file, so a bare file address
    (`.../__main__.py`, `.../unitrunner.py`) made Pants fail with "does not contain any BUILD files". Those two
    entries name the owning target in the plugin's folder (`...:../code`, `...:../../code`), and
    `tests/repo/test_scans_declared.py` reads that form as a file's address, not a target's.
  - A test reads the engine's or the runtime's code as text (`desk/pages.py`, `activities/agent.py`, the runtime's
    copies of the endings core). Naming those files as Python would bring their imports, Temporal among them, into a
    stdlib test's sandbox. So `engine/BUILD` and `runtime/BUILD` each gain one more line beyond the design's text,
    `files(name="text", sources=["**/*.py"])`: the area's code as text, with no imports. A test names it.
  - `tests/test_isolation.py`, `tests/test_every_test_runs.py` and `tests/test_python_version.py` read the
    `tests/` folders whole, or repository files no target owns (`engine/pyproject.toml`). They move to `tests/repo/`.
- [ ] The trial's "none failed silently" did not hold. Tests that passed there scan a folder of code
  (`rglob("*.py")` over `sfactory`, `engine/engine`, `runtime`), and in a sandbox they scanned only what their imports
  brought, so they passed while checking almost nothing. Examples: `test_one_reader`, `test_one_store_open`,
  `test_gh_one_way`, `test_starts`, `test_retry_rule`, `test_settings_kinds`, `test_endings_sources`. Each now names the
  areas it scans (`plugins/factory:code`, `engine:text`, `runtime:text`), so its scan is whole again and a change to a
  scanned area selects it. Recommended: keep. A new scan test declares its areas the same way. `tests/BUILD` says so.
- [ ] A declaration is held for every scan, not only the ones found (build 12, the review's bar). A new file,
  `tests/repo/test_scans_declared.py`, is beyond the Files table. It reads every module of every test target the tool
  runs (`tests/`, `engine/tests/`, `runtime/tests/`), and follows each folder a listing (`rglob`, `glob`, `iterdir`,
  `walk`, `os.walk`) is made on through the module's names. It fails when that folder holds Python that no target the
  test declares brings whole. The areas come from the BUILD files (a target with `**/*.py` under its folder), not from a
  list. A folder it cannot name counts as the whole folder it can, so it fails until the test names it. Its first run
  found nine more tests whose scans passed vacuously: `tests/test_step_waits.py`, `tests/test_suite_rule.py` and
  `tests/test_skillcheck.py`, and six engine tests (the gate's tier runs `pants test ::`). Each now declares its area.
  `engine/BUILD` gains an `overrides` for its tests. `tests/repo/test_isolation.py` also reads `tests/repo/`.
  Recommended: keep.
- [ ] The guard now fails closed on a folder it cannot read at all (build 13, the review's bar). Before, it dropped a
  listing whose folder it could not read, such as `Path(<imported module>.__file__)`, so two runtime tests passed it
  while scanning nothing in the sandbox. It now finds an imported module's file under pants.toml's source roots. It
  reads each name in its own function, and follows names imported from other repository modules and what local helpers
  return. It reads `glob.glob` by its pattern, plus `os.path.dirname`, `os.path.join` and `Path.cwd()`. A folder it
  still cannot read counts as the repository's root. Only a folder it knows lies outside is no scan: `tempfile`, the
  home folder or the environment's folders, a fixture's attribute, or what the code under test makes from one of
  these. `runtime/BUILD` gains an `overrides`: `:text` for `test_module_is_generic`, and `:code` for `test_binaries`,
  `test_module_contract` and `test_endings_module`. The last two list the package through `contract.check`. Since
  build 14 the guard follows such a call: when a function of another repository module is given a repository folder,
  the guard reads that function and its module's helpers, with the folder as the parameter. A listing there counts as
  the test's own, and a folder it cannot read there counts as the one given. Recommended: keep.
- [ ] Two tests were wrong against this design, so they now follow it (build.md, "Tests changed"). In
  `tests/test_reentry.py` (`TheGateIsForCode`), the fixture flow places a build block with no `factory:verify` after it,
  which `needs_after` now refuses. In `engine/tests/test_scenarios.py`, the shipped quick-change runs `tests` after
  `build`. The scenario's local tier becomes paid, beside a `tests` tier on every path, as this repo's own groups are.
  Otherwise its change to `work/` (a path no tier covered) ran the evals tier at the test step ("a path no tier's
  `when` covers runs every tier"). This was CI's failing engine shard. Recommended: keep.

Found when the landing put the change out (31 Dec, build 16; answered by the person on main):

- [x] The landing put the change out with "it would break the live config on factory/config: .factory.toml: verify.tier
  #1: unknown key changed, report (known: name, when, commands, result)". No change on this branch can get it past.
  The lane runs the engine's build, which is main's code. `merge/lane.py` `live_at` reads the candidate's files with
  that code (`flow.at_ref` and then `config.load` in the engine's own process). But its docstring says the pair is
  read "with the candidate's code". Main's `_tiers` does not know `changed`, `report` or `cost`, so any change that
  adds a `.factory.toml` key fails its own landing. This is the class of the look step's earlier failure (5fe00b6), now
  at landing. With its own code, this branch reads the pair cleanly (`sfactory sdlc check` passed: 21 processes). A fix
  to `lane.py` on this branch would not help either: the lane runs main's code until this change lands.
  Recommended: land a small fix on main first, so the lane's live check reads the pair with the candidate's code. It
  would run the candidate's `sfactory` on the extracted pair in a child process, as the docstring promises. Then
  start the landing again. Other options: waive the live check by hand for this pull request, or drop the new keys
  from this repo's `.factory.toml` until this lands. The last is a stopgap. It leaves item 25 undone, and the
  `evals` tier would need its `$CI` guard back, or CI would make paid calls.
  Answered: the person landed the reader first on main (a96f715, "The settings reader knows a test group's changed,
  cost and report keys"), taken as this branch has it. The order is the reader first, then the settings that use it.
  The running engine now has it. Its `live_at` reads this branch's head with `factory/config`'s head and finds no
  problem, as it does for main. Main merges into this branch without a conflict and leaves `config.py` as it is here.
  Nothing on this branch changes. "The reader first" answers this instance only; it is not the rule for a new key.
  The class goes to task 837 ("One reader says which copy of a project's definitions governs and when it changed;
  every module asks it"), whose rule is that a tree is checked by its own code in the gate and CI, and whose done-when
  is that a branch that adds a settings section passes every step of its own flow. The landing is one of those steps.
  So the lane's live check is a fourth instance there: `live_at` reads the pair with the candidate's `sfactory` in a
  child process, with a behaviour test for a candidate whose own reader knows a key the running code does not. The
  note that folds it in, through `factory task note 837`, is in this run's build-17 folder (`note-837.md`). The build's
  sandbox refused the task store, so the person posts it.
