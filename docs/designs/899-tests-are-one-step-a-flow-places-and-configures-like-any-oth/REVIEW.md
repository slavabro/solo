# Review: #899 — Tests are one step a flow places and configures like any other

**Design:** [design.md](design.md) (Part 1, built by this run) · [design-part-2.md](design-part-2.md) (Part 2, the CI side) · [mockup.html](mockup.html)

## What This Does

Testing becomes a regular step in a flow, "Run the tests". You add it, remove it, move it and see how long it took,
the same as any other step. On the step you tick which test groups it runs and say how much of each. Which tests a
change needs is the project's test tool's to know, not a list the factory keeps.

- **A regular step.** The delivery flows get "Run the tests" right after the build. When it fails, the build runs
  again, with each failing test named in what it is handed. The build's own after action no longer runs tests: what
  proves the work is the step you can see. The paid evals are the same step, ticking only `evals`.
- **Two inputs, picked, not typed.** On the step's panel:
  - **Groups:** tick boxes of the project's groups (the gate, `tests`, `types`, `evals`, or `all`), each with a line
    saying what it holds.
  - **How much:** `changed`, the tests of what the change touches, or `all`.

  A change goes into the flow's draft and is previewed like any other. `all` never includes a paid group: a paid
  group runs only where a step ticks it.
- **Nothing made for tests alone.** The step shows its runs with "Took", its result and its cost in the runs table
  every step has. Its findings (`tiers.md`: each group's time, the tests run, each failing test by name) show in the
  Output part every step has. The groups are a project setting, shown and changed where every setting is. The
  earlier draft's Tiers table on the CI page, its stored figures and the "placed by" line are gone.
- **One generic addition.** Any block may now say what values each of its inputs takes (`[inputs.<name>]`: a fixed
  list, or a project fact such as its test groups). The step's panel then offers them with the Desk's existing tick
  boxes and choice grid, and `sdlc check` refuses a value outside them. "Run the tests" is the first block to use it;
  any block can.
- **The tool selects.** Each group states two commands: one for "the tests of what this change touches" and one for
  "all of it". This repository adopts Pants, the open-source build tool. It reads every import and every declared
  file, so a new module or test needs no entry anywhere.
  - On this repo's last 41 changes, a small change ran 1 to 13 test files and a typical one 11 to 88, of 232.
  - A change to a central module (`config`, `gh`) ran 78 to 188.
  - It keeps each result by content in one store every worktree shares, runs the tests side by side, and writes a
    standard JUnit report.
- **Two kinds of tests.** Unit tests of an area run in Pants' sandbox, picked by the change. Tests whose subject is
  the whole repository (the guards and self-checks that read every file or ask git) move to `tests/repo/` and run on
  every change, in the gate. The folder is their only list.
- **One test run per machine at a time, by default.** Pants already spreads one run over every core. A new count,
  `[at_once] tests`, is changed on the engine settings with the others.
- **You decide which group runs where.** To run some tests only weekly, mark them in the tool (a Pants tag in their
  BUILD file) and declare a group for them that the other groups' commands leave out. Then tick that group only on
  the weekly flow's step. `sdlc check` warns if a group has no step to run it.
- **Calls pass inputs.** A flow can place the quality department's `test-suite` flow as a step and give it either
  input.

## What the trial showed

Four ways to pick tests were run over this repo's last 41 changes. The numbers and scripts are kept in this step's
outputs folder.

| Way | What it picked | Why not, or why |
|---|---|---|
| pytest-impacted (import graph, everything reachable) | nearly every test for any code change; none for a data file, without saying so | too wide, and blind to data |
| pytest-testmon (coverage map, stored per checkout) | about a third of the tests on average | a stored map per checkout, and blind to data files |
| A script of our own (direct imports) | the right area | a script of our own to keep |
| **Pants, direct dependents** | the right area, kept by the tool | **chosen** |

What Pants asks of this repo:
- Five BUILD files, one per top-level area, with recursive globs: a new file or module needs no entry.
- Data a test reads declared once. A missing declaration fails loudly in the sandbox. In the trial, 17 of 20 sampled
  test files failed until the plugin's data was declared, and none failed silently.
- The tests that read the whole repository moved out of the sandbox, because a sandbox has no `.git`. Pants'
  "workspace" mode was tried for them and does not run Python tests.

## Sub-Tasks

- **Part 1 (this run):**
  - Pants in this repo, and its Tests job in CI;
  - the group's `changed` command and the one runner with its record;
  - the one step with two inputs, placed after the build;
  - inputs a block declares, offered on the step's panel;
  - inputs passed into called flows;
  - the `sdlc check` rules.
- **Part 2** (proposed sub-task, blocked by Part 1):
  - CI workflows generated per group, each run through the tool and sharded by it (`[ci.suites]` and the factory's
    unit splitter retire);
  - CI starting only the groups a step asks for;
  - a third declared input, `where` (here or CI), which retires `factory:ci-checks`;
  - the landing's `tiers` input;
  - the quality department's nightly and weekly flows.

## Data Changes

- No store is added. The step's record (`tiers.md`) is kept in its run folder, like every step's output.
- Pants keeps its own store on each machine (`~/.cache/pants`), shared by every worktree, and its reports in each
  worktree's `dist/` (ignored by git).
- Machine-wide test slots: one lock file per slot under the engine's state folder.
- `.factory.toml`: a group gains `changed`, `cost` and `report`, and `when` becomes optional. Old files still load
  unchanged.

## New Files, Modified Files, Deleted Files and Totals

## New Files

- `pants.toml`
  Pants for this repo: its pinned version, the Python backend, the five source roots, Python 3.15, inference with the source-root tie-break, and JUnit reports on
- `BUILD`
  The repo's top-level files as named resource groups, so a test that reads one declares it (`:settings`, `:docs`, `:home`, `:github`, `:manifest`), and the stray Python under `docs/`
- `tests/BUILD`
  The helpers, the unit tests (`python_tests`, each test that reads a file no import brings naming it in `overrides`), the fixtures as resources, and `tests/repo/` as tests Pants never runs (`skip_tests`)
- `plugins/factory/BUILD`
  The plugin's code and its data (every non-Python file) as one resources target the code depends on
- `runtime/BUILD`
  The runtime's code, its data, its test helpers and its tests
- `engine/BUILD`
  The engine's requirements (`requirements.lock`), its code, its test helpers and its tests
- `tests/repo/__init__.py`
  Makes `tests/repo` the package the gate's `unittest discover -t tests` imports
- `tests/repo/test_values_guard.py`
  Moved from `tests/` with `git mv`, unchanged but for imports: a guard that reads every file
- `tests/repo/test_at_once_guard.py`
  Moved, as row 8
- `tests/repo/test_flow_ids_guard.py`
  Moved, as row 8
- `tests/repo/test_name.py`
  Moved, as row 8
- `tests/repo/test_nothing_unused.py`
  Moved, as row 8
- `tests/repo/test_stores.py`
  Moved, as row 8
- `tests/repo/test_launcher.py`
  Moved, as row 8
- `tests/repo/test_no_own_settings.py`
  Moved, as row 8. Its scan reads `tests/repo/` too. `SELF_CHECKS` loses `test_ci_suites.py` and `test_evals.py`, whose repo-reading cases move to `tests/repo/test_own_settings.py`
- `tests/repo/test_own_settings.py`
  The cases of `test_evals.py` and `test_ci_suites.py` that read this repository's own `.factory.toml` and workflows, moved out of those files
- `tests/repo/test_no_consumer_names.py`
  Moved, as row 8: it reads every tracked file through git
- `tests/repo/test_oscheck.py`
  Moved, as row 8: it asks whether this repository keeps every OS difference in `hostos`
- `tests/repo/test_engine_record.py`
  Moved, as row 8: it reads this repository's deploy config
- `plugins/factory/sfactory/junit.py`
  The one reader of JUnit XML: tests, failed, skipped, seconds and each failure's first line, summed over a folder
- `tests/test_junit.py`
  The reader on reports written by pytest, Pants and jest-junit, a skipped and an errored case, a folder with none, a file it cannot read
- `tests/test_at_once.py`
  `held` gives no more than `n` slots across processes, and a slot comes back when its holder ends

## Modified Files

- `.gitignore`
  `dist/` is there already (Pants' reports); adds Pants' work folder `.pants.d/` and its watcher's lock file
- `.factory.toml`
  `[verify] commands`: the self-checks, `sdlc check`, and `tests/repo` discovered. Tiers: `tests` (Pants: `changed`, `commands`, `report`), `types` (mypy, by `when`), and `evals` with `cost = "paid"` and no `$CI` guard
- `.github/workflows/ci.yml`
  The Tests job installs Pants (`pantsbuild/actions/init-pants`, pinned by SHA) and runs `pants test tests::` and the gate's `tests/repo` in place of `unittest discover -s tests`
- `plugins/factory/sfactory/machine/tools.toml`
  `[tools.pants]`: how `factory machine setup` checks and installs the Pants launcher on each platform
- `CLAUDE.md`
  Rule 2 names the test tool a project's tiers run as a development tool, not a runtime dependency. "Check before you push" runs `factory verify --list` and `pants test <files>`
- `plugins/factory/sfactory/config.py`
  `Tier` gains `changed` (the command for scope `changed`), `cost` (free or paid) and `report` (the JUnit folder). `when` defaults to every path. `at(scope)` gives the commands at a scope. `FREE` and `PAID`
- `plugins/factory/sfactory/gate.py`
  The one runner: the two words (`Ask`, `asked`, `line_asks`), the plan (`plan`), one group's run in a test slot (`run_tier`), the record (`record`), `whole` and `may_run` for the guard and the preflight, and `main` with `--tiers --scope --base --list --step`
- `plugins/factory/sfactory/cli.py`
  The `verify` parser's help line: "run the project's tests for this branch's change: the gate and the groups, at the scope asked"
- `plugins/factory/sfactory/lenses.py`
  `base(root, branch)`: the commit the branch starts from (the merge base, the remote's copy first), which `diff` now uses and the runner gives the tool
- `plugins/factory/sfactory/atonce.py`
  `[at_once] tests` (default one: each run takes every core) and `held(name, n)`, one of `n` slots shared by every process on the machine
- `plugins/factory/sfactory/sdlc.py`
  A block may declare its inputs (`[inputs.<name>]`: `says`, `choices` as a fixed table or a project fact, `many`): `InputSpec`, `INPUT_FACTS`, `input_values`, and `input_problems` refuses a value outside them. Block key `run_from` goes. `RETIRED_BLOCKS` runs `factory:tiers` as `factory:verify`. `tier_asks`, `tier_problems` (an unknown group or scope in an action's line), `unrun_tiers`
- `plugins/factory/sfactory/flow.py`
  A plan entry carries its block's declared inputs with their values now (`declares`). The gate's special path goes: `asked_tiers`, `every_tier`, `named_tiers`, the gate branch of `step_commands`, `gate.told`/`record`/`unwritten` in `_execute`, `run_from` in `_entry` and `_actions`' `whole`. `changed_since_tests` finds test steps by role
- `plugins/factory/sfactory/runenv.py`
  `flow_commands`: the group commands each step may run come from `sdlc.tier_asks` and `gate.may_run`
- `plugins/factory/sfactory/guard.py`
  `full_suite` lists `gate.whole(cfg)`: each group at scope `all`. A group's `changed` command is the agent's to run
- `plugins/factory/sfactory/evalselect.py`
  The evals command runs every case when the step's scope is `all` (`gate.SCOPE`), as it did for `gate.EVERY`
- `plugins/factory/sfactory/callflow.py`
  A call takes `inputs`, given to every step of the called flow that states that input
- `engine/engine/ops.py`
  `input_change` sets a declared input from the panel's ticks or pick, and refuses a value its block does not offer
- `engine/engine/desk/pages.py`
  `inputs_html` offers each declared input with the Desk's own parts: tick boxes (`ui_form.checks`) for one that takes several, the choice grid (`ui_form.choice_grid`) for one value, what the step gives now ticked
- `engine/engine/desk/samples.py`
  The sample flow has a "Run the tests" step after its build, so the panel's declared inputs are seen at `/sample/flow`
- `plugins/factory/sdlc/blocks/verify.toml`
  Named "Run the tests". It runs `factory verify --step` and declares its two inputs (`[inputs.tiers]` from the project's groups, several; `[inputs.scope]`). `run_from` and `needs` go
- `plugins/factory/sdlc/blocks/implement-feature.toml`
  The after action "the project's gate passes" goes: the flow's test step after the build runs the gate with the groups
- `plugins/factory/sdlc/blocks/quick-change.toml`
  The same
- `plugins/factory/sdlc/blocks/resolve-merge.toml`
  Its after action runs `factory verify --tiers gate`
- `plugins/factory/sdlc/catalog.toml`
  The role `verify`: "runs the project's tests (`factory verify`)"
- `plugins/factory/sdlc/flows/feature-delivery.json`
  A `tests` step after `build` (`tiers: all`, `scope: changed`, back to `build` on failure), a `revise-tests` side step after `revise-merge` (its exit `ok` goes to `gate`), and the `evals` step as `factory:verify` naming `evals`
- `plugins/factory/sdlc/flows/quick-change.json`
  The same `tests` step after its build, the same `evals` step; its `build` step's own `after` list loses the gate action
- `plugins/factory/sdlc/flows/doctor.json`
  The `gate` step asks `{"tiers": "gate"}`
- `plugins/factory/sdlc/flows/test-suite.json`
  Named "Tests". Its step states `tiers: all` and `scope: all`, so a flow that places it may give either
- `plugins/factory/skills/implement-feature/SKILL.md`
  The agent runs the tests it writes by name (`pants test <file>`). The flow's test step after it proves the work, and a failure comes back with its record
- `plugins/factory/skills/quick-change/SKILL.md`
  The same
- `docs/factory-toml.md`
  `[[verify.tier]]`'s keys (`changed`, `cost`, `report`), the gate group, the scopes, `$FACTORY_BASE`, `[at_once] tests`, and how to make a new group: mark its tests with the tool, filter every group's commands by the mark, and name the group in each step's `tiers`
- `docs/factory-sdlc.md`
  "Run the tests" with its two inputs, placed after the build. A block's declared inputs. `factory:tiers` is retired. A call's `inputs`
- `tests/test_verify_gate.py`
  A group's keys (`changed`, `cost`, `report`, `when` left out, `at`), the words, the plan, the scopes, the paid rule, the gate group, the told names, the record from a JUnit folder, `whole`, `--list`, `--step`
- `tests/test_callflow.py`
  A call's inputs reach the steps that state them, through a call in a call too. An input no step states is refused
- `tests/test_sdlc.py`
  A block's declared inputs parse, and a bad declaration is named. A value outside the choices is refused. An unknown group in an action is refused. A group no flow runs is warned of. `factory:tiers` runs as `factory:verify`
- `tests/test_suite_flows.py`
  The shipped flows' test steps by role and their inputs; the `tests` step follows each build; a fixture flow that places `test-suite` with inputs
- `tests/test_flow.py`
  The cases that named `factory:tiers` and `run_from` read the role. A plan entry carries `declares`. A called test flow's step runs the groups its caller gives
- `tests/test_doctor.py`
  `flow_commands` names the group commands a test step and a `factory verify` action may run, and the preflight finds a missing one
- `tests/test_isolation.py`
  `gate.TOLD` is `FACTORY_SCOPE`, `FACTORY_BASE` and `FACTORY_TIER`
- `tests/isolation.py`
  Clears the three names of `gate.TOLD`
- `tests/test_evalselect.py`
  `gate.SCOPE` set to `all` runs every case
- `tests/test_evals.py`
  Its cases that read this repository's settings go to `tests/repo/test_own_settings.py`. The evals group is `cost = "paid"`
- `tests/test_ci_suites.py`
  Its cases that read this repository's workflows go to `tests/repo/test_own_settings.py`
- `tests/test_script_outcomes.py`
  The `sync` step's after action is `factory verify --tiers gate`
- `tests/test_machine_tools.py`
  The catalog's `pants` entry parses and names a check and an install for each platform
- `engine/tests/test_ops.py`
  `input_change` sets a declared input from ticks and from a pick, and refuses an unoffered value
- `engine/tests/test_flow_desk.py`
  A step whose block declares inputs offers them as tick boxes or a choice grid, with the step's values ticked

## Deleted Files

- `tests/test_suite_rule.py`
  Its rule (no build runs a whole suite) has no subject left: the build runs no tests, and the step after it says how much
- `plugins/factory/sdlc/blocks/tiers.toml`
  Its work is `factory:verify` naming the groups

Totals: 22 new, 47 modified, 2 deleted

## Key Decisions

- **Why a regular step and not the build's after action?** So you can see it, time it, move it and change it like
  any other step. The cost: a failure starts the build again (with the failing tests in what it is handed) instead of
  resuming the same agent session.
- **Why declared inputs and not a tests page?** A step's panel already edits inputs; it just could not offer choices.
  Letting any block say what its inputs take fixes that once, for every block.
- **Why does the tool pick the tests, not the factory?** Picking tests by the code's imports is what build tools are
  for, and they keep it right as code grows. A list the factory kept (the `when` paths, or a stored map) drifts with
  every new module and test. Another project writes its own tool's command (jest, Go, Gradle) in the same place.
- **Why only the direct area after the build?** Following imports all the way picked about 200 of 232 test files for
  any code change, which is the whole suite. The direct area is what you asked for, and the landing runs everything.
- **What `changed` will not catch, and who does.** A change to a data file only (a flow, a block, a catalog) reaches
  the tests through the code that reads it, one step further. At `changed` such tests do not run; the gate's
  `sdlc check` and `skillcheck` do, and the landing runs all.
- **Why no `cost` input?** Two inputs are easier to read. Whether a group is paid is the group's fact: `all` leaves
  paid groups out, and ticking one runs it.
- **Why a folder for whole-repository tests?** They cannot run in a sandbox and they judge every change anyway. The
  folder is their one list.
- **Why read JUnit reports?** It is the format every common test tool writes, so the step names each failing test for
  any project, without parsing a tool's output.
- **Why one test run at a time per machine?** The tool already uses every core for one run; two at once only share
  them. It is a count you can raise.

## Open Questions

- Test slots per machine: one, or two? Recommended: one, because each run takes every core.
- How many tests need a declared file or a move to `tests/repo/`? The trial suggests about one in ten. The PR's CI
  shows each one, and the build fixes it in a BUILD file, not in the test.
- Add `pants` to this repo's dev machines' required tools (a live `[machine]` setting)? Recommended: yes, once this
  lands, so `factory machine setup` installs it. Until then the doctor names it as missing before a run needs it.
- Keep `sdlc check` in the gate? Recommended: yes, because flows and blocks are data that `changed` does not reach.
- Projects that use `[ci.suites]` today (Part 2): move to their tool's sharding. Recommended: yes; a tool that cannot
  shard runs in one job until that project needs more.
- Split into sub-tasks? Recommended: build Part 1 now; file Part 2 as a sub-task blocked by this one on approval.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
