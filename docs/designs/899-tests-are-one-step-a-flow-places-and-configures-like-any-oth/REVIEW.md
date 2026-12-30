# Review: #899 — Tests are one step a flow places and configures like any other

**Design:** [design.md](design.md) (Part 1, built by this run) · [design-part-2.md](design-part-2.md) (Part 2, the CI side) · [mockup.html](mockup.html)

## What This Does

Tests are declared once and run by one runner. Which tests run, where and when come only from the step that runs
them, its inputs and the flow it sits in.

- One declaration per test group (`[[verify.tier]]`, a "tier"). It holds the paths the tier goes with, what it runs,
  its tests as units, its CI job, and whether it costs money. The old second list in CI (`[ci.suites]`) goes.
- One runner, `factory verify`. A step asks it for `all`, `affected` (the tiers the change touches), tier names,
  or names with `affected`, and for a cost (`free` by default, `paid`, or `any`).
  - It runs the tiers side by side on the machine's cores, splitting each tier's tests by their measured time.
  - It keeps a record per tier against the content it tested, so a tier that passed on the same content is not
    run again.
- The build's tests are no longer the agent's choice. When the build's agent says it is done, its after action runs
  `factory verify --tiers affected`, and a failure goes back to the same session with its output. In the 30 Dec
  fix round, test waiting took 18 of 29 minutes. That waiting is what this removes.
- One test step block, "Run the tests" (`factory:verify`), with the inputs `tiers` and `cost`. `factory:tiers` is
  retired, and a flow that names it is told what to write instead.
- "Run a flow" now passes inputs. A delivery or upgrade flow can place the quality department's `test-suite` flow as
  one step and give it `tiers` and `cost`. The flow's own values stay its defaults when it runs by itself.
- Every face shows the tiers. The Tests read (Desk, API, CLI) gains a row per tier:
  - what is in the tier;
  - every step that runs it, with its flow's trigger;
  - its last result, and its runs, failures and times on this machine and in CI;
  - its flaky checks.

  Beyond the Tests read:
  - A flow's page names the flows that place it.
  - A draft that moves a tier between steps shows what the move saves and risks.
- `factory sdlc check` refuses a step that names an undeclared tier, and warns of a tier no flow runs.

## Sub-Tasks

- Part 1 (this run): the declaration, the runner and its record, the one step, the build's check, inputs passed
  into called flows, and the faces. It depends on 891, which has landed.
- Part 2 (proposed sub-task, blocked by Part 1):
  - CI workflows generated per tier, and CI starting only the tiers a step asks for, on content not yet proven.
  - The step's `where` input (`here` or `ci`), which retires `factory:ci-checks`.
  - The landing's `tiers` input, `all` by default.
  - The quality department's nightly (every free tier in CI) and weekly (the paid tiers on the machine) flows,
    which file a task naming the commits since the last pass when they fail.

## Data Changes

- The project's CI memory (`~/.local/state/solo/ci/<project>.json`, task 891's) gains three sections:
  - `tiers`: each pass, by the identity of what it tested.
  - `tier_runs`: every run, for the figures.
  - `unit_seconds`: the last measured time of each tier's units, for the split.

  All three are pruned to the run-log retention. Nothing older needs migrating: an empty record means everything
  runs once.
- `.factory.toml`: `[ci.suites.<name>]` keys move into the tier of that name. A project that still has `[ci.suites]`
  is refused with where the keys go. This repo's own file moves in this change.

## New Files, Modified Files, Deleted Files and Totals

## Modified Files

- `plugins/factory/sfactory/config.py`
  `Tier` gains `cost` (free or paid), `check` (the CI job that runs it), `setup` and `suite` (its tests as units, read from the tier's own `kind`, `workdir`, `start`, `top`, `list`, `run`, `budget_seconds`, `max_shards`); `GATE`, the tier `[verify] commands` make; `tiers(cfg)`; `goes_with`; `tiers_for` leaves out `[merge] docs_only` paths
- `plugins/factory/sfactory/ci/suites.py`
  `Suite` loses `check` and `setup` (the tier's now); `parse(name, body, where)`, the one reading of a tier's unit keys (moved from `ci/settings.py`); each adapter runs in the environment it is given and writes to the sink it is given, so parts run side by side on the machine
- `plugins/factory/sfactory/ci/settings.py`
  `[ci.suites]` goes: `suites`, `SUITE_KEYS`, `SUITE_KIND_KEYS`, `_suites`, `_inside` and the `suites` key are removed; a project that still has `[ci.suites]` is told where its keys moved
- `plugins/factory/sfactory/ci/cli.py`
  `factory ci shard` reads the tier of that name (`config.tiers`), its `setup` and its `suite`; the words name `[[verify.tier]]`
- `plugins/factory/sfactory/ci/view.py`
  A run's sharded suites are the tiers with a suite and a `check`, found by the tier's `check`
- `plugins/factory/sfactory/ci/github.py`
  `suite_problems` reads the tiers with a suite; `suite_files` writes the suite workflow when some tier has one; the suite workflow's header and input words name `[[verify.tier]]`
- `plugins/factory/sfactory/ci/write.py`
  The CI form no longer carries `[ci.suites]` across a rewrite of `[ci]`
- `plugins/factory/sfactory/gate.py`
  The one runner: the words a step asks with (`Asked`, `asked`), the selection (`select`), the content identity (`tree_files`, `identity`), the record (`Proved`, `recorded`, `remember`, `tier_runs`), the parallel run on the machine (`Part`, `parts`, `run_part`, `prove`), `tiers.md` (`record`), and `factory verify --tiers --cost --step`
- `plugins/factory/sfactory/flow.py`
  The gate's special path goes: `asked_tiers`, `every_tier`, `named_tiers`, the gate branch of `step_commands`, `gate.told` and `gate.record` in `_execute`, and `run_from` in `_entry`. `changed_since_tests` finds the test steps by their block's role `verify`
- `plugins/factory/sfactory/sdlc.py`
  Block key `run_from` goes. `RETIRED_BLOCKS` names `factory:tiers` and what replaces it. `tier_problems` refuses a step that names a tier that is not declared, or asks a cost with no tier. `unrun_tiers` warns of a tier no flow runs. `VERIFY`, the role name
- `plugins/factory/sfactory/runenv.py`
  `flow_commands`: a test step's and a `factory verify` action's tier commands come from `gate.may_run`
- `plugins/factory/sfactory/callflow.py`
  A call takes `inputs`. Each one is given to every step of the called flow that states that input. A call that gives an input no step states is refused
- `plugins/factory/sfactory/ci/fulltests.py`
  The Tests read gains `tiers` (`TierRead`: what is in each tier, every step that runs it with its flow's triggers, its figures here and in CI, its flaky checks). `shown` picks the action by the setting's section. `SETTINGS` shows `verify.tier`. `moved` gives the rows a flow change's preview shows when a step's tiers change
- `plugins/factory/sfactory/ci/measure.py`
  `Week.jobs`: the finished runs' jobs it read. `of_check`: one tier's CI figures (runs, failed, median clock, job-minutes) and its flaky re-runs, by the tier's `check`
- `plugins/factory/sdlc/blocks/verify.toml`
  Named "Run the tests". It runs `factory verify --step`, and `does` says its inputs `tiers` and `cost` and their defaults. `run_from` goes, and so does `needs`, which only `run_from` used
- `plugins/factory/sdlc/blocks/implement-feature.toml`
  The after action "the project's gate passes" becomes "the tests of what the change touches pass": `factory verify --tiers affected`
- `plugins/factory/sdlc/blocks/quick-change.toml`
  The same after action
- `plugins/factory/sdlc/blocks/resolve-merge.toml`
  Its after action runs `factory verify --tiers gate` (the gate, named as a tier)
- `plugins/factory/sdlc/catalog.toml`
  The role `verify`: "runs the project's tests (`factory verify`): a revision is proved by it again"
- `plugins/factory/sdlc/flows/feature-delivery.json`
  The `evals` step is `factory:verify` with `{"tiers": "affected", "cost": "paid"}`: the paid tiers the change touches, named by no tier name
- `plugins/factory/sdlc/flows/quick-change.json`
  The same `evals` step
- `plugins/factory/sdlc/flows/doctor.json`
  The `gate` step asks `{"tiers": "gate"}`: the quick checks on the machine, never a whole suite
- `plugins/factory/sdlc/flows/test-suite.json`
  Named "Tests". Its step states both inputs (`tiers: all`, `cost: free`), so a flow that places it may give either
- `engine/engine/ops.py`
  `FlowView.placed_by`: the flows that place this one as a step. `preview_change` and `draft_preview` add `fulltests.moved` rows when a test step's tiers change
- `engine/engine/desk/pages.py`
  `flow_body` names the flows that place this one, each a link
- `engine/engine/desk/ci_pages.py`
  The Tests part gains "Tiers": per tier what is in it, where it runs and when, its last result, its figures here and in CI, and its flaky checks
- `engine/engine/desk/samples.py`
  The CI sample's Tests read holds three tiers (one with units, one paid, one run by no flow). The flow sample is placed by two flows
- `engine/engine/api.py`
  The `tests` read's words name the tiers
- `.factory.toml`
  This repo's tiers carry their units and CI jobs: `tools` (unittest in `tests`), `runtime`, `engine` (the keys of `[ci.suites.engine]`), and `evals` is `cost = "paid"` without its `$CI` guard. `[ci.suites]` goes
- `docs/factory-toml.md`
  `[[verify.tier]]`'s keys (cost, check, setup, the unit keys) and the `gate` tier. `[ci.suites]` is gone
- `docs/factory-sdlc.md`
  "Run the tests" (`factory:verify`) with its inputs. `factory:tiers` is gone. A call's `inputs`. The build's after action
- `docs/factory-ci.md`
  A sharded suite is a tier with units. The Tests read's tiers
- `docs/designs/test-sharding.md`
  The suite's keys are the tier's
- `tests/test_verify_gate.py`
  The words, the selection, cost, the gate tier, docs-only, the identity and the record, the parallel run, `tiers.md`, `--step`, `--list`
- `tests/test_ci_suites.py`
  `AdapterContract` runs each adapter in the environment and sink it is given. `parse` holds the old `_suites` rules. `ci shard` reads a tier
- `tests/test_callflow.py`
  A call's inputs reach the steps that state them, through a call in a call too. An input that no step states is refused. A `from` names the caller's step
- `tests/test_sdlc.py`
  A step that names an undeclared tier is refused, and so is a cost with no tier. A tier no flow runs is warned of. `factory:tiers` says what replaces it. `run_from` is not a block key
- `tests/test_suite_flows.py`
  The shipped flows' test steps by role. The evals steps ask for `cost: paid`. A flow that places `test-suite` with inputs runs what it gives
- `tests/test_flow.py`
  The cases that named `factory:tiers` and `run_from` read the role. `changed_since_tests` by role
- `tests/test_ci_fulltests.py`
  `TierRead` for each tier, the steps that run it with their triggers, `moved`, `shown`'s action by section, `summary` and `text`
- `tests/test_ci_measure.py`
  `of_check` worked out by hand from fixture runs
- `tests/test_ci.py`
  `view` finds a tier's shards by its `check`
- `tests/test_doctor.py`
  `RunEnvTest`: `flow_commands` names the tier commands a test step and a `factory verify` action may run, and the preflight finds a missing one
- `engine/tests/test_ci_desk.py`
  The Tiers sub-part in each case (read, not read, a tier no flow runs, a paid tier)
- `engine/tests/test_flow_desk.py`
  A flow placed by another names it and links it. A draft that moves a tier shows its rows
- `engine/tests/test_every_face.py`
  `verify.tier` on the Tests read names `settings-set`. The `tests` read returns the tiers
- `.github/workflows/factory-ci-suite.yml`
  Regenerated by `factory ci init`: its header and its `suite` input name `[[verify.tier]]`

## Deleted Files

- `plugins/factory/sdlc/blocks/tiers.toml`
  Its work is `factory:verify` with `tiers` naming the tiers and `cost`

Totals: 0 new, 47 modified, 1 deleted

## Key Decisions

- Why keep the name "tier" when the ask says "group"? Every project already declares `[[verify.tier]]`, and the
  evals steps pass `tiers`. Renaming would change every project's settings and flows for no new behaviour.
- Why are the build's tests an after action and not a step? A failed after action goes back to the same session
  with its output, and the attempt is not done until it passes. A step would need a route back and a new attempt.
  A flow that wants a separate test step places `test-suite` with its inputs.
- Why a `cost` on a tier? The evals tier spends money. Today a `$CI` guard in its command and a shipped step
  that names `evals` stand in for that fact. With `cost`, the shipped flows ask for "paid tiers the change touches"
  and name no tier, so they work for every project.
- How does CI know which tiers to run (Part 2)? Each tier has its own generated workflow, started by its own branch
  (`tests/<tier>/<name>`). The selection is the set of branches pushed, with nothing to parse.

## Open Questions

- Split? Recommended: build Part 1 now. File Part 2 as a sub-task blocked by it when this is approved, as 900
  followed 891.
- This repo's `tools` tier covers every path, so the build runs the whole tools suite on the machine for every
  change, side by side and once per content. Recommended: leave it. Narrowing it is this project's own setting.
- This repo's `[merge] docs_only` is empty because its tests read the docs, so a docs-only round still runs `tools`
  here. Recommended: leave it. The fixture project proves the behaviour.
- Doctor's gate step ran every tier on the machine. Recommended: the `gate` tier only. The whole suite belongs to CI
  and the nightly.
- Part 2: this repo's runtime CI job tests the installed package and needs node. Recommended: handle it in the
  runtime tier's `setup` and a CI-only command for now. Add a `runs_in` key to tiers when a second project needs one.
