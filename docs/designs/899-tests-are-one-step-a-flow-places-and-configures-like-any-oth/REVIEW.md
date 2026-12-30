# Review: #899 — Tests are one step a flow places and configures like any other

**Design:** [design.md](design.md) (Part 1, built by this run) · [design-part-2.md](design-part-2.md) (Part 2, the CI side) · [mockup.html](mockup.html)

## What This Does

Tests are declared once and run by one runner. Which tests run, where and when come only from the step that runs
them, its inputs and the flow it sits in.

- One declaration per test group (`[[verify.tier]]`, a "tier"). It holds the paths the tier goes with, what it runs,
  its tests as units, its CI job, and whether it costs money. The old second list in CI (`[ci.suites]`) is no longer
  read.
- One runner, `factory verify`. A step asks it for `all`, `affected` (the tiers the change touches), tier names,
  or names with `affected`, and for a cost (`free` by default, `paid`, or `any`).
  - It runs the tiers side by side, splitting each tier's tests by their measured time. Every run on the machine
    shares one limit on test processes at once, so many runs never start more than the machine's setting.
  - It keeps a record per tier against the content it tested and how it was asked, so a tier that passed on the same
    content is not run again. Only a flow run writes that record; a run by hand only reads it.
  - When a test fails, the step says it was the change's failure; only when the system stopped a test from outside
    does it say it was the world's, so the retry rules treat it right.
- The build's tests are a step input, not the agent's choice. When the build's agent says it is done, its after
  action runs the tiers the build step's input `tiers` asks for, and a failure goes back to the same session with its
  output. The shipped flows ask `affected`. The build skills stop telling the agent to prove its work by running
  tests by name. In the 30 Dec fix round, test waiting took 18 of 29 minutes. That waiting is what this removes.
- This repository's own builds ask only the quick gate, through its own patch of the two delivery flows. Its broad
  tiers would otherwise run a whole suite on the machine after every build, which its rules forbid.
- One test step block, "Run the tests" (`factory:verify`), with the inputs `tiers` and `cost`. `factory:tiers` is
  retired: for one release a flow that still names it runs as before, and is told what to write instead.
- "Run a flow" now passes inputs. A flow can place the quality department's `test-suite` flow as one step and give
  it `tiers` and `cost`. The flow's own values stay its defaults when it runs by itself. A call is refused when the
  input would land on steps of different kinds.
- Every face shows the tiers. The Tests read (Desk, API, CLI) gains a row per tier:
  - a lead line that says how many tiers failed and how many no flow runs;
  - what the tier runs and which paths take it;
  - every step that runs it, a build's check included, with its flow's trigger in plain words;
  - its last result on this machine, and its runs, failures and times on this machine and in CI;
  - its flaky checks.

  Beyond the Tests read:
  - A flow's page names the flows that place it.
  - A draft that moves a tier between steps shows the tier's figures for the place that step runs it, and says when
    no flow would run the tier any more.
  - The settings list shows the test tiers by name and cost, changed through a pull request.
- `factory sdlc check` refuses a step that asks for an undeclared tier, and warns of a tier no flow runs.
  `factory ci check` names a tier whose CI job name matches no job.
- Runs already open when this ships keep going: an old `[ci.suites]` table still loads, and an old block name still
  runs.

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

  All three are pruned to the run-log retention and written only by flow runs. Nothing older needs migrating: an
  empty record means everything runs once.
- `.factory.toml`: `[ci.suites.<name>]` keys move into the tier of that name. A project that still has `[ci.suites]`
  loads and is warned where the keys go. This repo's own file moves in this change.
- Machine-wide slots: a small set of lock files under the engine's state folder, one per test process allowed at once.

## New Files, Modified Files, Deleted Files and Totals

## New Files

- `.factory/processes/feature-delivery.json`
  This repo's patch of the shipped flow: `build` and `revise-merge` ask `tiers: gate` (with `build`'s `design_decision` input kept), because its `tools` tier covers every path and `affected` would run a whole suite on the machine
- `.factory/processes/quick-change.json`
  The same patch of quick change
- `tests/test_at_once.py`
  `held` gives no more than `n` slots across processes, and a slot comes back when its holder ends

## Modified Files

- `plugins/factory/sfactory/config.py`
  `Tier` gains `cost` (free or paid), `check` (the CI job that runs it), `setup` and `suite` (its tests as units, read from the tier's own `kind`, `workdir`, `start`, `top`, `list`, `run`, `budget_seconds`, `max_shards`); `GATE`, the tier `[verify] commands` make; `tiers(cfg)`; `goes_with`; `tiers_for` leaves out `[merge] docs_only` paths. `RETIRED_KEYS` loses `verify.tier.top` (a tier reads it again) and gains `ci.suites` (accepted, read by nothing, warned with where its keys went); the retired `verify.tier.affected` text names `factory verify --step`, not `--no-tiers`. `WRITABLE_FACTS["verify.tier"]`: "Test tiers", kind `settings`
- `plugins/factory/sfactory/ci/suites.py`
  `Suite` loses `check` and `setup` (the tier's now); `parse(name, body, where)`, the one reading of a tier's unit keys (moved from `ci/settings.py`); each adapter runs in the environment it is given and writes to the sink it is given, so parts run side by side on the machine
- `plugins/factory/sfactory/ci/settings.py`
  `[ci.suites]` goes: `suites`, `SUITE_KEYS`, `SUITE_KIND_KEYS`, `_suites`, `_inside` and the `suites` key are removed; a project that still has `[ci.suites]` loads (an open run's older worktree too) and is warned where its keys moved
- `plugins/factory/sfactory/ci/cli.py`
  `factory ci shard` reads the tier of that name (`config.tiers`), its `setup` and its `suite`; the words name `[[verify.tier]]`
- `plugins/factory/sfactory/ci/view.py`
  A run's sharded suites are the tiers with a suite and a `check`, found by the tier's `check`
- `plugins/factory/sfactory/ci/github.py`
  `suite_problems` reads the tiers with a suite; `suite_files` writes the suite workflow when some tier has one; the suite workflow's header and input words name `[[verify.tier]]`. `check_problems`: each tier's `check` names a job of the full-tests workflows and a `[ci.checks]` or `[[ci.stages]]` pattern takes it (`factory ci check`)
- `plugins/factory/sfactory/ci/write.py`
  The CI form no longer carries `[ci.suites]` across a rewrite of `[ci]`
- `plugins/factory/sfactory/gate.py`
  The one runner: the words a step asks with (`Asked`, `asked`, `line_asks`), the selection (`select`), the content identity (`tree_files`, `identity`, with whether `all` was asked), the record (`Proved`, `recorded`, `remember`, `tier_runs`; passes written only inside a flow run), the parallel run on the machine (`Part`, `parts`, `run_part`, `prove`, each part holding a machine-wide slot), the step's exit (`exit_code`: the change's failure or the world's), `tiers.md` (`record`), and `factory verify --tiers --cost --step`
- `plugins/factory/sfactory/flow.py`
  The gate's special path goes: `asked_tiers`, `every_tier`, `named_tiers`, the gate branch of `step_commands`, `gate.told` and `gate.record` in `_execute`, and `run_from` in `_entry`. `changed_since_tests` finds the test steps by their block's role `verify`
- `plugins/factory/sfactory/sdlc.py`
  Block key `run_from` goes. `RETIRED_BLOCKS`: `factory:tiers` runs as `factory:verify` with `cost: any` for a release, and `check` warns with what to write. `tier_asks`, the one reading of what a step asks the runner for (a test step's inputs, and each before or after action that runs `factory verify`). `tier_problems` refuses a step that names a tier that is not declared, or a cost outside free, paid and any. `unrun_tiers` warns of a tier no flow runs. `VERIFY`, the role name
- `plugins/factory/sfactory/runenv.py`
  `flow_commands`: the tier commands each step may run come from `sdlc.tier_asks` and `gate.may_run`
- `plugins/factory/sfactory/callflow.py`
  A call takes `inputs`. Each one is given to every step of the called flow that states that input. A call that gives an input no step states is refused, and so is one whose takers are steps of blocks with different roles
- `plugins/factory/sfactory/ci/fulltests.py`
  The Tests read gains `tiers` (`TierRead`: what each tier runs and the paths that take it, every step that runs it with its flow's triggers, its figures on this machine and in CI, its flaky checks). `shown` picks the action by the setting's section and says `verify.tier` as the tier names with their cost. `SETTINGS` shows `verify.tier`. `moved` gives the rows a flow change's preview shows when a step's tiers change, with the tier's figures for the place that step runs
- `plugins/factory/sfactory/ci/measure.py`
  `Week.jobs`: the finished runs' jobs it read. `of_check`: one tier's CI figures (runs, failed, median clock, job-minutes, unknown when a job has no times) and its flaky re-runs, by the tier's `check`
- `plugins/factory/sdlc/blocks/verify.toml`
  Named "Run the tests". It runs `factory verify --step`, and `does` says its inputs `tiers` and `cost` and their defaults. `run_from` goes, and so does `needs`, which only `run_from` used
- `plugins/factory/sdlc/blocks/implement-feature.toml`
  The after action "the project's gate passes" becomes "the tests the step asks for pass": `factory verify --step`, which reads the build step's input `tiers` (`affected` when it states none)
- `plugins/factory/sdlc/blocks/quick-change.toml`
  The same after action
- `plugins/factory/sdlc/blocks/resolve-merge.toml`
  Its after action runs `factory verify --tiers gate` (the gate, named as a tier)
- `plugins/factory/sdlc/catalog.toml`
  The role `verify`: "runs the project's tests (`factory verify`): a revision is proved by it again"
- `plugins/factory/sdlc/flows/feature-delivery.json`
  The `evals` step is `factory:verify` with `{"tiers": "affected", "cost": "paid"}`: the paid tiers the change touches, named by no tier name. The `build` and `revise-merge` steps state `"tiers": "affected"`, so what proves a build is seen and moved where every step's inputs are
- `plugins/factory/sdlc/flows/quick-change.json`
  The same `evals` step, and the same `tiers` input on `build` and `revise-merge`. The `build` step's own `after` list ends in `factory verify --step` (it overrides the block's list, so it carries the change itself)
- `plugins/factory/sdlc/flows/doctor.json`
  The `gate` step asks `{"tiers": "gate"}`: the quick checks on the machine, never a whole suite
- `plugins/factory/sdlc/flows/test-suite.json`
  Named "Tests". Its step states both inputs (`tiers: all`, `cost: free`), so a flow that places it may give either
- `engine/engine/ops.py`
  `FlowView.placed_by`: the flows that place this one as a step. `preview_change` and `draft_preview` add `fulltests.moved` rows when a test step's tiers change
- `engine/engine/desk/pages.py`
  `flow_body` names the flows that place this one, each a link. `cron_words` moves to `ui/fmt.py`; `trigger_words` wraps `fmt.trigger_words`
- `engine/engine/desk/ci_pages.py`
  The Tests part gains "Tiers": a lead line that says what it found, then per tier what it runs and the paths that take it, who runs it and when, its last result on this machine, its figures on this machine and in CI, and its flaky checks
- `engine/engine/desk/samples.py`
  The CI sample's Tests read holds three tiers (one with units, one paid, one run by no flow). The flow sample is placed by two flows
- `engine/engine/api.py`
  The `tests` read's words name the tiers
- `.factory.toml`
  This repo's tiers carry their units and CI jobs: `tools` (unittest in `tests`), `runtime`, `engine` (the keys of `[ci.suites.engine]`), and `evals` is `cost = "paid"` without its `$CI` guard. `[ci.suites]` goes. The `[verify]` comment names `factory verify --step`, not `--no-tiers`
- `docs/factory-toml.md`
  `[[verify.tier]]`'s keys (cost, check, setup, the unit keys) and the `gate` tier. `[ci.suites]` is read no more (a project that has it is warned)
- `docs/factory-sdlc.md`
  "Run the tests" (`factory:verify`) with its inputs. `factory:tiers` is retired. A call's `inputs`. The build's after action and its `tiers` input; the `sync` step's gate is `factory verify --tiers gate`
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
  A step that names an undeclared tier is refused, and so is a cost outside free, paid and any. A tier no flow runs is warned of, and one only a build's after action runs is not. `factory:tiers` runs as `factory:verify` with `cost: any` and says what to write. `run_from` is not a block key. The build blocks' after list ends in `factory verify --step`
- `tests/test_suite_flows.py`
  The shipped flows' test steps by role. The evals steps ask for `cost: paid`, and no shipped step names a tier but `gate`. A fixture flow that places `test-suite` with inputs runs what it gives
- `tests/test_flow.py`
  The cases that named `factory:tiers` and `run_from` read the role. `changed_since_tests` by role. A called test flow's step, run through `flow`, runs the tiers its caller's `inputs` give. A run whose worktree still has `[ci.suites]` and a `factory:tiers` step goes on at its next step
- `tests/test_ci_fulltests.py`
  `TierRead` for each tier, the steps that run it with their triggers (a build's after action too), its figures on this machine worked by hand, `moved` with the figures of its place, `shown`'s action and words, `summary` and `text`
- `tests/test_ci_measure.py`
  `of_check` worked out by hand from fixture runs, a job with no times unknown; `flaky_of` takes only its job's re-runs
- `tests/test_ci.py`
  `view` finds a tier's shards by its `check`. `check_problems` names a tier's `check` that matches no job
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
- `plugins/factory/sfactory/guard.py`
  `full_suite` lists `gate.may_run(cfg, gate.ALL, gate.ANY)` (`gate.commands` goes); a tier's units run whole are found by `suite.full_run`'s own forms
- `plugins/factory/sfactory/atonce.py`
  `held(name, n)`: one of `n` slots shared by every process on the machine (a lock file each, under the engine's state folder), which a part holds while it runs
- `plugins/factory/sfactory/ui/fmt.py`
  `cron_words` (moved from the Desk's `pages.py`) and `trigger_words`: one owner of a flow's triggers in words, for the flow page and the Tests read
- `engine/engine/desk/flows_pages.py`
  `cron_words` from `ui/fmt.py`
- `plugins/factory/skills/implement-feature/SKILL.md`
  The agent runs only the tests it writes, while it writes them; what proves the attempt, and a failure's rerun, is the step's after action, whose failing lines come back to it from `tiers.md`
- `plugins/factory/skills/quick-change/SKILL.md`
  The same
- `tests/test_isolation.py`
  `gate.TOLD` held against the new `told(env, tier, every, folder)`
- `tests/test_script_outcomes.py`
  The `sync` step's after action is `factory verify --tiers gate`
- `tests/test_evals.py`
  The evals tier is `cost = "paid"` and its command has no `$CI` guard; `tiers_for` names `gate` among the tiers
- `tests/test_design_system.py`
  `fmt.trigger_words` and `fmt.cron_words`
- `tests/test_no_own_settings.py`
  `SELF_CHECKS` names `test_suite_rule.py`: it asks whether this repository's flows give a build no tier that is a whole suite
- `tests/test_suite_rule.py`
  The guard's list is `gate.may_run` with the deprecation check. Every build step of this repository's flows, read with its declaration, selects no tier but `gate` for a change to `plugins/factory/sfactory/flow.py`

## Deleted Files

- `plugins/factory/sdlc/blocks/tiers.toml`
  Its work is `factory:verify` with `tiers` naming the tiers and `cost`

Totals: 3 new, 59 modified, 1 deleted

## Key Decisions

- Why does this repository's build check stay the quick gate? Because its `tools` tier covers every path and its
  `engine` tier every plugin change, so "the tiers the change touches" means whole suites, and the repo's rules say
  never to run a whole suite on the machine. The shipped flows still ask for the touched tiers, which is right for a
  project whose tiers follow its paths.
- Why read the build's tests from a step input and not write them into the block? So a flow's draft moves them like
  any other setting, and every face shows them; the block only says how to run what the step asks.
- Why keep the retired `factory:tiers` running for a release instead of refusing it? A run open at the deploy moves
  to the new build at its next step; refusing the old name would fail it there.

## Open Questions

- This repository's builds: narrow its tiers so the touched tiers are never a whole suite, or change its rule to let a
  build run the touched tiers on the machine (side by side, once per content)? Recommended for this change: the quick
  gate through its own patch, and the owner picks one of the two for later.
- Split into sub-tasks? Recommended: build Part 1 now; file Part 2 as a sub-task blocked by this one on approval.
- Keep the word "tier" where the ask says "group"? Recommended: keep it; every project already uses it.
- Build's tests as its after action or a separate step? Recommended: the after action, reading the step's input.
- Reuse a failed result on the same content? Recommended: no; only a pass is reused.
- Leave this repo's docs-only paths empty? Recommended: yes; its tests read the docs.
- Doctor's gate step: recommended `tiers: gate`, the quick checks only.
- How long does the old block name keep running? Recommended: one release, then refused with the same words.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
