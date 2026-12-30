# #899: Tests are one step a flow places and configures like any other: which groups, where and when come from the step's inputs and its flow, for the build, the landing and a schedule alike

**Design:** drafting

## Description

Today three blocks run tests three ways (`factory:verify`, `factory:tiers`, `factory:ci-checks`), a build's agent
picks its own test files and runs them one after another (in one measured fix round, 18 of 29 minutes were spent
waiting for tests), the same tests are declared twice (a tier on the machine, a suite and a job in CI), and nothing
remembers that a group already passed on the same content. This design makes a project's tests one declaration
(`[[verify.tier]]`, a tier is "a group" in the ask's words) and one runner (`factory verify`). Which tiers run, where
and when then come only from the step that runs them, its inputs and the flow it sits in. Flows place the quality
department's test flows as steps and give them inputs. Each tier's result is kept against its content, so it is not
tested twice, and each tier is seen and measured on every face.

The whole is designed here and built in two changes, as task 891 was:

- **Part 1 is this file's checklist.** It covers the machine side:
  - one declaration of each tier and its units, which the machine and CI's shards both read;
  - the one runner and its record;
  - the one test step, which the build's check after its agent also runs;
  - inputs that a call passes into the flow it runs;
  - the `sdlc check` rules for tiers;
  - the per-tier read on every face.
- **Part 2 is [design-part-2.md](design-part-2.md).** It covers the CI side:
  - CI workflows generated per tier from the same declaration;
  - the CI port starting only the tiers a step asks for;
  - the step's `where` input, which folds `factory:ci-checks` into the one step;
  - the landing's `tiers` input;
  - the quality department's nightly and weekly flows.

Part 2 is built second because its generated workflows replace the workflow this task's own run waits on.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/config.py` | Modify | `Tier` gains `cost` (free or paid), `check` (the CI job that runs it), `setup` and `suite` (its tests as units, read from the tier's own `kind`, `workdir`, `start`, `top`, `list`, `run`, `budget_seconds`, `max_shards`); `GATE`, the tier `[verify] commands` make; `tiers(cfg)`; `goes_with`; `tiers_for` leaves out `[merge] docs_only` paths. `RETIRED_KEYS` loses `verify.tier.top` (a tier reads it again) and gains `ci.suites` (accepted, read by nothing, warned with where its keys went); the retired `verify.tier.affected` text names `factory verify --step`, not `--no-tiers`. `WRITABLE_FACTS["verify.tier"]`: "Test tiers", kind `settings` |
| 2 | `plugins/factory/sfactory/ci/suites.py` | Modify | `Suite` loses `check` and `setup` (the tier's now); `parse(name, body, where)`, the one reading of a tier's unit keys (moved from `ci/settings.py`); each adapter runs in the environment it is given and writes to the sink it is given, so parts run side by side on the machine |
| 3 | `plugins/factory/sfactory/ci/settings.py` | Modify | `[ci.suites]` goes: `suites`, `SUITE_KEYS`, `SUITE_KIND_KEYS`, `_suites`, `_inside` and the `suites` key are removed; a project that still has `[ci.suites]` loads (an open run's older worktree too) and is warned where its keys moved |
| 4 | `plugins/factory/sfactory/ci/cli.py` | Modify | `factory ci shard` reads the tier of that name (`config.tiers`), its `setup` and its `suite`; the words name `[[verify.tier]]` |
| 5 | `plugins/factory/sfactory/ci/view.py` | Modify | A run's sharded suites are the tiers with a suite and a `check`, found by the tier's `check` |
| 6 | `plugins/factory/sfactory/ci/github.py` | Modify | `suite_problems` reads the tiers with a suite; `suite_files` writes the suite workflow when some tier has one; the suite workflow's header and input words name `[[verify.tier]]`. `check_problems`: each tier's `check` names a job of the full-tests workflows and a `[ci.checks]` or `[[ci.stages]]` pattern takes it (`factory ci check`) |
| 7 | `plugins/factory/sfactory/ci/write.py` | Modify | The CI form no longer carries `[ci.suites]` across a rewrite of `[ci]` |
| 8 | `plugins/factory/sfactory/gate.py` | Modify | The one runner: the words a step asks with (`Asked`, `asked`, `line_asks`), the selection (`select`), the content identity (`tree_files`, `identity`, with whether `all` was asked), the record (`Proved`, `recorded`, `remember`, `tier_runs`; passes written only inside a flow run), the parallel run on the machine (`Part`, `parts`, `run_part`, `prove`, each part holding a machine-wide slot), the step's exit (`exit_code`: the change's failure or the world's), `tiers.md` (`record`), and `factory verify --tiers --cost --step` |
| 9 | `plugins/factory/sfactory/flow.py` | Modify | The gate's special path goes: `asked_tiers`, `every_tier`, `named_tiers`, the gate branch of `step_commands`, `gate.told` and `gate.record` in `_execute`, and `run_from` in `_entry`. `changed_since_tests` finds the test steps by their block's role `verify` |
| 10 | `plugins/factory/sfactory/sdlc.py` | Modify | Block key `run_from` goes. `RETIRED_BLOCKS`: `factory:tiers` runs as `factory:verify` with `cost: any` for a release, and `check` warns with what to write. `tier_asks`, the one reading of what a step asks the runner for (a test step's inputs, and each before or after action that runs `factory verify`). `tier_problems` refuses a step that names a tier that is not declared, or a cost outside free, paid and any. `unrun_tiers` warns of a tier no flow runs. `VERIFY`, the role name |
| 11 | `plugins/factory/sfactory/runenv.py` | Modify | `flow_commands`: the tier commands each step may run come from `sdlc.tier_asks` and `gate.may_run` |
| 12 | `plugins/factory/sfactory/callflow.py` | Modify | A call takes `inputs`. Each one is given to every step of the called flow that states that input. A call that gives an input no step states is refused, and so is one whose takers are steps of blocks with different roles |
| 13 | `plugins/factory/sfactory/ci/fulltests.py` | Modify | The Tests read gains `tiers` (`TierRead`: what each tier runs and the paths that take it, every step that runs it with its flow's triggers, its figures on this machine and in CI, its flaky checks). `shown` picks the action by the setting's section and says `verify.tier` as the tier names with their cost. `SETTINGS` shows `verify.tier`. `moved` gives the rows a flow change's preview shows when a step's tiers change, with the tier's figures for the place that step runs |
| 14 | `plugins/factory/sfactory/ci/measure.py` | Modify | `Week.jobs`: the finished runs' jobs it read. `of_check`: one tier's CI figures (runs, failed, median clock, job-minutes, unknown when a job has no times) and its flaky re-runs, by the tier's `check` |
| 15 | `plugins/factory/sdlc/blocks/verify.toml` | Modify | Named "Run the tests". It runs `factory verify --step`, and `does` says its inputs `tiers` and `cost` and their defaults. `run_from` goes, and so does `needs`, which only `run_from` used |
| 16 | `plugins/factory/sdlc/blocks/tiers.toml` | Delete | Its work is `factory:verify` with `tiers` naming the tiers and `cost` |
| 17 | `plugins/factory/sdlc/blocks/implement-feature.toml` | Modify | The after action "the project's gate passes" becomes "the tests the step asks for pass": `factory verify --step`, which reads the build step's input `tiers` (`affected` when it states none) |
| 18 | `plugins/factory/sdlc/blocks/quick-change.toml` | Modify | The same after action |
| 19 | `plugins/factory/sdlc/blocks/resolve-merge.toml` | Modify | Its after action runs `factory verify --tiers gate` (the gate, named as a tier) |
| 20 | `plugins/factory/sdlc/catalog.toml` | Modify | The role `verify`: "runs the project's tests (`factory verify`): a revision is proved by it again" |
| 21 | `plugins/factory/sdlc/flows/feature-delivery.json` | Modify | The `evals` step is `factory:verify` with `{"tiers": "affected", "cost": "paid"}`: the paid tiers the change touches, named by no tier name. The `build` and `revise-merge` steps state `"tiers": "affected"`, so what proves a build is seen and moved where every step's inputs are |
| 22 | `plugins/factory/sdlc/flows/quick-change.json` | Modify | The same `evals` step, and the same `tiers` input on `build` and `revise-merge`. The `build` step's own `after` list ends in `factory verify --step` (it overrides the block's list, so it carries the change itself) |
| 23 | `plugins/factory/sdlc/flows/doctor.json` | Modify | The `gate` step asks `{"tiers": "gate"}`: the quick checks on the machine, never a whole suite |
| 24 | `plugins/factory/sdlc/flows/test-suite.json` | Modify | Named "Tests". Its step states both inputs (`tiers: all`, `cost: free`), so a flow that places it may give either |
| 25 | `engine/engine/ops.py` | Modify | `FlowView.placed_by`: the flows that place this one as a step. `preview_change` and `draft_preview` add `fulltests.moved` rows when a test step's tiers change |
| 26 | `engine/engine/desk/pages.py` | Modify | `flow_body` names the flows that place this one, each a link. `cron_words` moves to `ui/fmt.py`; `trigger_words` wraps `fmt.trigger_words` |
| 27 | `engine/engine/desk/ci_pages.py` | Modify | The Tests part gains "Tiers": a lead line that says what it found, then per tier what it runs and the paths that take it, who runs it and when, its last result on this machine, its figures on this machine and in CI, and its flaky checks |
| 28 | `engine/engine/desk/samples.py` | Modify | The CI sample's Tests read holds three tiers (one with units, one paid, one run by no flow). The flow sample is placed by two flows |
| 29 | `engine/engine/api.py` | Modify | The `tests` read's words name the tiers |
| 30 | `.factory.toml` | Modify | This repo's tiers carry their units and CI jobs: `tools` (unittest in `tests`), `runtime`, `engine` (the keys of `[ci.suites.engine]`), and `evals` is `cost = "paid"` without its `$CI` guard. `[ci.suites]` goes. The `[verify]` comment names `factory verify --step`, not `--no-tiers` |
| 31 | `docs/factory-toml.md` | Modify | `[[verify.tier]]`'s keys (cost, check, setup, the unit keys) and the `gate` tier. `[ci.suites]` is read no more (a project that has it is warned) |
| 32 | `docs/factory-sdlc.md` | Modify | "Run the tests" (`factory:verify`) with its inputs. `factory:tiers` is retired. A call's `inputs`. The build's after action and its `tiers` input; the `sync` step's gate is `factory verify --tiers gate` |
| 33 | `docs/factory-ci.md` | Modify | A sharded suite is a tier with units. The Tests read's tiers |
| 34 | `docs/designs/test-sharding.md` | Modify | The suite's keys are the tier's |
| 35 | `tests/test_verify_gate.py` | Modify | The words, the selection, cost, the gate tier, docs-only, the identity and the record, the parallel run, `tiers.md`, `--step`, `--list` |
| 36 | `tests/test_ci_suites.py` | Modify | `AdapterContract` runs each adapter in the environment and sink it is given. `parse` holds the old `_suites` rules. `ci shard` reads a tier |
| 37 | `tests/test_callflow.py` | Modify | A call's inputs reach the steps that state them, through a call in a call too. An input that no step states is refused. A `from` names the caller's step |
| 38 | `tests/test_sdlc.py` | Modify | A step that names an undeclared tier is refused, and so is a cost outside free, paid and any. A tier no flow runs is warned of, and one only a build's after action runs is not. `factory:tiers` runs as `factory:verify` with `cost: any` and says what to write. `run_from` is not a block key. The build blocks' after list ends in `factory verify --step` |
| 39 | `tests/test_suite_flows.py` | Modify | The shipped flows' test steps by role. The evals steps ask for `cost: paid`, and no shipped step names a tier but `gate`. A fixture flow that places `test-suite` with inputs runs what it gives |
| 40 | `tests/test_flow.py` | Modify | The cases that named `factory:tiers` and `run_from` read the role. `changed_since_tests` by role. A called test flow's step, run through `flow`, runs the tiers its caller's `inputs` give. A run whose worktree still has `[ci.suites]` and a `factory:tiers` step goes on at its next step |
| 41 | `tests/test_ci_fulltests.py` | Modify | `TierRead` for each tier, the steps that run it with their triggers (a build's after action too), its figures on this machine worked by hand, `moved` with the figures of its place, `shown`'s action and words, `summary` and `text` |
| 42 | `tests/test_ci_measure.py` | Modify | `of_check` worked out by hand from fixture runs, a job with no times unknown; `flaky_of` takes only its job's re-runs |
| 43 | `tests/test_ci.py` | Modify | `view` finds a tier's shards by its `check`. `check_problems` names a tier's `check` that matches no job |
| 44 | `tests/test_doctor.py` | Modify | `RunEnvTest`: `flow_commands` names the tier commands a test step and a `factory verify` action may run, and the preflight finds a missing one |
| 45 | `engine/tests/test_ci_desk.py` | Modify | The Tiers sub-part in each case (read, not read, a tier no flow runs, a paid tier) |
| 46 | `engine/tests/test_flow_desk.py` | Modify | A flow placed by another names it and links it. A draft that moves a tier shows its rows |
| 47 | `engine/tests/test_every_face.py` | Modify | `verify.tier` on the Tests read names `settings-set`. The `tests` read returns the tiers |
| 48 | `.github/workflows/factory-ci-suite.yml` | Modify | Regenerated by `factory ci init`: its header and its `suite` input name `[[verify.tier]]` |
| 49 | `plugins/factory/sfactory/guard.py` | Modify | `full_suite` lists `gate.may_run(cfg, gate.ALL, gate.ANY)` (`gate.commands` goes); a tier's units run whole are found by `suite.full_run`'s own forms |
| 50 | `plugins/factory/sfactory/atonce.py` | Modify | `held(name, n)`: one of `n` slots shared by every process on the machine (a lock file each, under the engine's state folder), which a part holds while it runs |
| 51 | `plugins/factory/sfactory/ui/fmt.py` | Modify | `cron_words` (moved from the Desk's `pages.py`) and `trigger_words`: one owner of a flow's triggers in words, for the flow page and the Tests read |
| 52 | `engine/engine/desk/flows_pages.py` | Modify | `cron_words` from `ui/fmt.py` |
| 53 | `plugins/factory/skills/implement-feature/SKILL.md` | Modify | The agent runs only the tests it writes, while it writes them; what proves the attempt, and a failure's rerun, is the step's after action, whose failing lines come back to it from `tiers.md` |
| 54 | `plugins/factory/skills/quick-change/SKILL.md` | Modify | The same |
| 55 | `.factory/processes/feature-delivery.json` | Create | This repo's patch of the shipped flow: `build` and `revise-merge` ask `tiers: gate` (with `build`'s `design_decision` input kept), because its `tools` tier covers every path and `affected` would run a whole suite on the machine |
| 56 | `.factory/processes/quick-change.json` | Create | The same patch of quick change |
| 57 | `tests/test_isolation.py` | Modify | `gate.TOLD` held against the new `told(env, tier, every, folder)` |
| 58 | `tests/test_script_outcomes.py` | Modify | The `sync` step's after action is `factory verify --tiers gate` |
| 59 | `tests/test_evals.py` | Modify | The evals tier is `cost = "paid"` and its command has no `$CI` guard; `tiers_for` names `gate` among the tiers |
| 60 | `tests/test_at_once.py` | Create | `held` gives no more than `n` slots across processes, and a slot comes back when its holder ends |
| 61 | `tests/test_design_system.py` | Modify | `fmt.trigger_words` and `fmt.cron_words` |
| 62 | `tests/test_no_own_settings.py` | Modify | `SELF_CHECKS` names `test_suite_rule.py`: it asks whether this repository's flows give a build no tier that is a whole suite |
| 63 | `tests/test_suite_rule.py` | Modify | The guard's list is `gate.may_run` with the deprecation check. Every build step of this repository's flows, read with its declaration, selects no tier but `gate` for a change to `plugins/factory/sfactory/flow.py` |

## Technical Design

### The system at a glance

```
                 .factory.toml [[verify.tier]] (+ the `gate` tier [verify] commands make): the one declaration
                 name · when (paths) · commands · cost · check (its CI job) · setup · its units (kind, workdir, ...)
                        │                                   │                                  │
        gate.py  ── one runner ──────────────    ci shard (CI's parts)             the Tests read (every face)
        asked(words) → select(cfg, asked, changed, cost)   reads the same units     per tier: in it, run by,
        identity(tier, content) → recorded? skip           and splitter             last, here, CI, flaky
        parts → run side by side ([at_once] local, machine-wide slots)
        record: tiers.md · CI memory (passes by identity, every run, unit seconds; written in a flow run only)
                        │
   who asks it (the step and its inputs decide; nothing else does)
   ├─ "Run the tests" (factory:verify): FACTORY_IN_TIERS, FACTORY_IN_COST   e.g. the quality flow `test-suite`,
   │                                                                        placed by any flow with its inputs
   ├─ a build's after action: factory verify --step, the build step's input  what proves an attempt
   │  `tiers` (the shipped flows: affected; this repo's patch: gate)
   └─ a merge's after action: factory verify --tiers gate
   one reading of who asks what: sdlc.tier_asks (sdlc check, the Tests read, a draft's preview, doctor)
```

The flow decides when. A step placed in a delivery flow runs when that flow reaches it, a flow with a schedule
trigger runs on its schedule, and a quality flow placed as a step runs where its caller placed it, with the inputs
the caller gives (`callflow`). The runner decides nothing on its own: it takes the words and the cost it is given.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| The declaration | `[[verify.tier]]`, with the unit keys that were `[ci.suites.<name>]`, plus `cost`, `check` and `setup` | One owner of what a tier is, for the machine and for CI. A tier is the ask's "group": projects already declare it, so no project's settings or flows change. Only `[ci.suites]` moves (Open Questions) |
| The gate | `[verify] commands` are the tier `gate`, whose paths are every path | Then "the gate" is no special case. `affected` includes it whenever something tested changed. A named tier runs without it (as `factory:tiers` did). A docs-only change runs nothing |
| The words a step asks with | `tiers`: `all`, `affected`, names, or names with `affected`; `cost`: `free` (default), `paid`, `any` | `affected` filters and the names choose, so the shipped flows name no tier. Their evals step asks `affected` with `cost: paid` |
| A paid tier | `cost = "paid"`: run only when a step asks `paid` or `any`, never in CI (Part 2) | The evals tier spends money. Today a `$CI` guard in its command and a step naming `evals` hold that. Cost is the fact both read |
| The runner | `gate.py`, the existing "one owner of which commands prove a change", grown to select, run side by side, record and keep | Reuse: the module the build, the steps and `factory verify` already ask. No new module beside it |
| The test step | `factory:verify` ("Run the tests"), an ordinary script block running `factory verify --step`; `factory:tiers`'s file is deleted and the name runs as `factory:verify` for a release (`RETIRED_BLOCKS`) | One block takes the input `tiers:` named. The engine's special path for `run_from = "verify"` goes, and `run_from` with it (its only users) |
| Where the build's tests run | Its block's `after`, where `factory verify --no-tiers` is today: `factory verify --step`, which reads the build step's input `tiers` (after actions get the step's inputs as `$FACTORY_IN_*`, `flow._env`). The shipped flows' build steps state `tiers: affected` | A failed after action goes back to the same session with its output (`flow.check_feedback`), with no new attempt and no route to declare. The attempt is not done until it passes (rule 11). The record makes a second round on the same content run nothing. The input, not the block's text, decides which tiers prove a build, so a flow's draft moves it like any step input and the faces see it |
| A project whose tier is a whole suite | It gives its build steps `tiers: gate` in its own patch of the shipped flows. This repo does so in this change (its `tools` tier covers `**`, its `engine` tier every `plugins/factory/**` change) | CLAUDE.md: "never run a whole suite on the machine". The rule holds by the inputs a flow gives the step, as the ask holds it, never by a rule in the runner. Narrowing this repo's tiers so that `affected` takes no whole suite is the way to `affected` here (Open Questions) |
| Run side by side | Each tier's commands as one part and its units split into parts by measured time (`shards.share`), all at most `[at_once] local` at once (`atonce.run`), each part holding one of `[at_once] local` slots shared by every process on the machine (`atonce.held`) | The splitter CI already uses. `[at_once] local` is the machine's one setting for subprocesses at once, and its default is the cores. A pool bounds one call only: every run place runs its own build check, so without a machine-wide slot concurrent runs would start places × cores test processes |
| Units' times on the machine | The last run here of each tier's units (CI memory `unit_seconds`). With none, the splitter's own estimate (the median) | A fact the runner measures. CI's timings are artifacts of another machine |
| The record's identity | sha256 of the tier's declaration, where it ran, whether the step asked `all` (`EVERY`: a command may run less without it), and each file it goes with by its blob (its paths, plus every path no tier declares, never a `[merge] docs_only` path), read from the working tree as git would commit it (`outputs.snapshot`). A tier whose command said it ran nothing records no pass | The same content asked the same way is the same test. The rule matches `affected` (a path no tier declares runs every tier) and the lane's docs-only rule (891). A pass that ran nothing, or ran a part, must not stand for a full run |
| Where it is kept | The project's CI memory (`ci/control.py`, `~/.local/state/solo/ci/<project>.json`), section `tiers` (passes by identity), `tier_runs` (every run, for figures), `unit_seconds`; pruned to the run-log retention. Written only inside a flow run (`FACTORY_RUN` set); `factory verify` by hand reads it and says what it would reuse, and writes nothing | Task 891's memory of a commit's results, under its lock. No new store. A by-hand run is a person's checkout, with files not committed and no run behind it: state that decides a flow's behaviour is changed only by a flow (rule 9) |
| A failure on the same content | Run again | Only a pass is reused: a failure's cause may be the world (a port, a tool), and the engine's once-per-cause rule asks the person when the same failure comes back |
| Inputs into a called flow | A call's `inputs` replace that input on every step of the called flow that states it. An input no step states is refused, and so is one stated by steps of blocks with different roles (the override is never silent) | "Run a flow" passes no input today (`CALL_KEYS` refuses `inputs`). A step's stated input is its default when the flow runs by itself, so one definition serves both uses, for every flow taken as a step |
| Which flows place a flow | `FlowView.placed_by`, from `callflow.calls` of the project's flows | The flow page already links a call to the called flow. The callers were only on the library's list (`flowlib.catalogue`) |
| Moving a tier | The flow change preview gives, per tier added to or dropped from a step, the tier's runs, failures and minutes this week in the place that step runs it (CI for a step that runs it in CI, this machine for one that runs it here), and says when no flow runs it after the change (`fulltests.moved`) | A tier moves through a step's `tiers` input, in the draft, like every step setting. The figures come from the Tests read. The record keeps no step on a run, so the figures are the tier's in that place, labelled so, never claimed as the step's |
| A retired block | `RETIRED_BLOCKS` in `sdlc.py`: `factory:tiers` runs for a release as `factory:verify` with `cost: any` under the step's own inputs, and `check` warns with what to write | `factory:tiers` ran the tiers it named whatever they cost, so a plain alias (`BLOCK_ALIASES`, block to block) would leave a named paid tier out under `cost: free`. A refusal would fail an open run at its next step after the deploy. The retired block's input default is the one thing `BLOCK_ALIASES` cannot carry |
| Open runs at deploy | `[ci.suites]` becomes a retired key (accepted, read by nothing, warned), and `factory:tiers` runs as above | A run moves to a new build at its next step boundary and reads its own worktree's `.factory.toml` and flows, which may predate the merge (this repo's open runs carry `[ci.suites.engine]`). Neither may fail it |

### Prior art

- **Bazel**: a test target is declared once and runs locally or remotely from the same declaration. Its action cache
  keys a result by the digest of its inputs. Taken: one declaration, and a result keyed by its declaration and the
  content of its files. Left: per-file dependency graphs and a remote cache (a tier's paths are a project's coarse
  declaration).
- **Nx and Turborepo**: `affected` selects the projects whose files a change touches, and a computation cache keyed
  by the hash of inputs skips a task that ran on the same inputs. Taken: `affected` as a filter on what is asked,
  and the cache rule. Left: their project graph (tiers declare their paths).
- **CircleCI `tests split --split-by=timings` and Buildkite test splitting**: split a suite by measured time across
  parallel workers. Taken (already in `ci/shards.py`): the same split on the machine, over its cores.
- **GitHub Actions reusable workflows (`workflow_call` inputs) and Argo WorkflowTemplate parameters**: a called
  workflow declares inputs with defaults, and a caller passes values. Taken: a caller gives inputs, and the callee's
  own values are the defaults. Left: a separate schema of inputs (the called step's stated input is its declaration).

### The declaration: `config.py` and `ci/suites.py`

A tier's unit keys are parsed by `suites.parse`, the rules `ci/settings.py` `_suites` held, moved.

```python
# plugins/factory/sfactory/ci/suites.py  (replaces the Suite dataclass; Outcome, the adapters and the rest follow)
@dataclass(frozen=True)
class Suite:
    """A tier's tests as units (`[[verify.tier]]` with a `kind`): found, split and run in parts, on the machine
    (gate.py) and in CI's shards (`factory ci shard`)."""

    name: str  # the tier's
    kind: str = "unittest"  # an ADAPTERS key
    workdir: str = "."  # where it runs, from the project's root
    start: str = "tests"  # unittest: the folder discovery starts in ...
    top: str = "."  # ... and the folder imports are relative to
    list: str = ""  # command: prints one unit per line
    run: str = ""  # command: runs the units it is given where `{units}` stands
    # what one CI shard may take: the count follows from it (shards.count_for); the CI system reports no shard's setup
    # time it could be derived from
    # chosen: a shard's time trades this suite's wall-clock against the runners every other run shares
    budget_seconds: int = 90
    # the most of its CI shards at once: the runners are shared with every other run, and each shard pays its own setup
    # chosen: how many of a suite's shards run side by side is a concurrency only a person sets
    max_shards: int = 6


KEYS = {"kind", "workdir", "start", "top", "list", "run", "budget_seconds", "max_shards"}  # a tier's unit keys
KIND_KEYS = {"unittest": {"start", "top"}, "command": {"list", "run"}}  # what only one kind takes


def _inside(value: object, where: str) -> str:
    """A folder inside the project: relative, never `..` (a suite runs where its project is)."""
    if not isinstance(value, str) or not value.strip() or value.startswith("/") or ".." in Path(value).parts:
        raise SuiteError(f"{where} must be a folder inside the project (relative, without ..)")
    return value.strip()


def parse(name: str, body: Mapping[str, Any], where: str) -> Suite | None:
    """A tier's units from its table (`body`): None when it declares no `kind` and none of the unit keys."""
    if not KEYS & set(body):
        return None
    kind = body.get("kind", "unittest")
    if kind not in ADAPTERS:
        raise SuiteError(f"{where}.kind must be one of {', '.join(sorted(ADAPTERS))}")
    foreign = (set().union(*KIND_KEYS.values()) - KIND_KEYS[kind]) & set(body)
    if foreign:
        raise SuiteError(f"{where}: {', '.join(sorted(foreign))} is not a key of a {kind} tier")
    if kind == "command":
        for key in ("list", "run"):
            if not isinstance(body.get(key), str) or not body[key].strip():
                raise SuiteError(f"{where}.{key} is required for a command tier")
        if "{units}" not in body["run"]:
            raise SuiteError(f"{where}.run must say where a part's units go: {{units}}")
    numbers = {}
    for key, low, high in (("budget_seconds", 10, 3600), ("max_shards", 1, 32)):
        value = body.get(key, Suite.__dataclass_fields__[key].default)  # its one owner: the declaration
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise SuiteError(f"{where}.{key} must be a whole number from {low} to {high}")
        numbers[key] = value
    return Suite(name, kind, _inside(body.get("workdir", "."), f"{where}.workdir"),
                 _inside(body.get("start", "tests"), f"{where}.start"), _inside(body.get("top", "."), f"{where}.top"),
                 str(body.get("list", "")).strip(), str(body.get("run", "")).strip(), **numbers)
```

The adapters run in the environment and write to the sink they are given. On the machine that is the run's
environment, with the repo's tools first on PATH (`runenv.with_tools`), so `python3` is the project's own interpreter.
In CI it is the job's environment, as before.

```python
# plugins/factory/sfactory/ci/suites.py  (the protocol and both adapters; `import os, shutil` and `from typing import IO`
# join the imports)
class Adapter(Protocol):
    kind: str

    def units(self, suite: Suite, root: Path, env: Mapping[str, str] | None = None) -> list[str]:
        """Every unit the suite has, sorted and without repeats: the same in every call on the same tree."""

    def run(self, suite: Suite, root: Path, units: list[str], env: Mapping[str, str] | None = None,
            sink: IO[str] | None = None) -> Outcome:
        """Run exactly `units` (none: nothing, code 0) in `env` (None: this process's), its output to `sink` (None:
        this process's), and say how long each took."""


def _python(env: Mapping[str, str] | None) -> str:
    """The interpreter the suite's tests run on: `python3` on the environment's PATH (the project's own, with
    `[worktree] path` first), else this one."""
    path = (env if env is not None else os.environ).get("PATH")
    return shutil.which("python3", path=path) or sys.executable


class Unittest:
    """The suite never runs in the factory's process: a project's tests may set up their world when imported (the engine's
    point their state folders at a temp dir), which only works in a clean interpreter. So each step is a child process,
    `python -P unitrunner.py`, started in the suite's folder, which imports nothing of the factory."""

    kind = "unittest"

    def _child(self, what: str, suite: Suite, root: Path, units: list[str], env: Mapping[str, str] | None,
               sink: IO[str] | None) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as tmp:
            spec, out = Path(tmp) / "spec.json", Path(tmp) / "out.json"
            spec.write_text(json.dumps({"workdir": str((root / suite.workdir).resolve()), "start": suite.start,
                                        "top": suite.top, "out": str(out), "units": units}))
            code = subprocess.run([_python(env), "-P", str(RUNNER), what, str(spec)], env=None if env is None else dict(env),
                                  stdout=sink, stderr=subprocess.STDOUT if sink is not None else None).returncode
            try:
                answer: dict[str, Any] = json.loads(out.read_text())
            except (OSError, ValueError):
                raise SuiteError(f"{suite.name}: the suite could not be {'listed' if what == 'list' else 'run'} "
                                 f"(its process ended {code} without an answer: a test module that does not import?)") from None
            answer.setdefault("code", code)
            return answer

    def units(self, suite: Suite, root: Path, env: Mapping[str, str] | None = None) -> list[str]:
        return list(self._child("list", suite, root, [], env, None)["units"])

    def run(self, suite: Suite, root: Path, units: list[str], env: Mapping[str, str] | None = None,
            sink: IO[str] | None = None) -> Outcome:
        if not units:
            return Outcome(0)
        got = self._child("run", suite, root, units, env, sink)
        return Outcome(int(got["code"]), {str(k): float(v) for k, v in got.get("seconds", {}).items()})


class Command:
    kind = "command"

    def units(self, suite: Suite, root: Path, env: Mapping[str, str] | None = None) -> list[str]:
        done = subprocess.run(shlex.split(suite.list), cwd=(root / suite.workdir), capture_output=True, text=True,
                              env=None if env is None else dict(env))
        if done.returncode:
            raise SuiteError(f"`{suite.list}` failed ({done.returncode}): {done.stderr.strip()[-300:]}")
        return sorted({line.strip() for line in done.stdout.splitlines() if line.strip()})

    def run(self, suite: Suite, root: Path, units: list[str], env: Mapping[str, str] | None = None,
            sink: IO[str] | None = None) -> Outcome:
        if not units:
            return Outcome(0)
        argv = [a for token in shlex.split(suite.run) for a in (units if token == "{units}" else [token])]
        began = time.monotonic()
        code = subprocess.run(argv, cwd=(root / suite.workdir), env=None if env is None else dict(env),
                              stdout=sink, stderr=subprocess.STDOUT if sink is not None else None).returncode
        each = (time.monotonic() - began) / len(units)  # a command says only how long all of them took: shared evenly
        return Outcome(code, {u: each for u in units})
```

`plan_for` passes `env` through (`adapter.units(suite, root, env)`), and `factory ci shard run` calls
`adapter.run(suite, cfg.root, mine)` as before, in the job's own environment.

```python
# plugins/factory/sfactory/config.py  (replaces Tier and _tiers; `from .ci import suites as ci_suites` joins the imports)
GATE = "gate"  # the tier `[verify] commands` make: its paths are every path, so every change that tests anything has it
FREE, PAID = "free", "paid"  # a tier's cost: paid, its commands spend money (a model's calls)
TIER_KEYS = ("name", "when", "commands", "result", "cost", "check", "setup", *sorted(ci_suites.KEYS))


@dataclass(frozen=True)
class Tier:
    """A group of the project's tests (`[[verify.tier]]`): the paths it goes with, its commands, and its tests as units
    when it declares a `kind`. It runs where a step asks for it (gate.py); a change that touches a path no tier declares
    goes with every tier."""
    name: str
    when: list[str]  # path globs (`common/**`, `*.sql`) a change must touch for `affected` to take it
    commands: list[str]  # run whole, one after another, beside its units' parts
    result: str = ""  # the file its commands write in the step's folder ($FACTORY_OUT): its typed result, kept whole
    cost: str = FREE  # paid: run only by a step that asks for paid tiers, and never in CI
    check: str = ""  # the CI job that runs it, as its checks are named: its CI figures (""; none named)
    setup: list[str] = field(default_factory=list)  # what a fresh CI machine installs before it (the machine has its env)
    suite: ci_suites.Suite | None = None  # its tests as units, split by measured time here and in CI's shards


def _tiers(raw: object, path: Path) -> list[Tier]:
    """`[[verify.tier]]` tables, checked: a name, the paths it covers, what it runs, what it costs."""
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
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", name):
            raise ConfigError(f"{where}.name must be an id (lower case, digits, dashes)")
        if name == GATE:
            raise ConfigError(f"{where}: `{GATE}` is the tier [verify] commands make: name this one otherwise")
        when, commands = body.get("when"), body.get("commands", [])
        if not isinstance(when, list) or not when or not all(isinstance(v, str) and v.strip() for v in when):
            raise ConfigError(f"{where} ({name}).when must be a non-empty list of text")
        if not isinstance(commands, list) or not all(isinstance(v, str) and v.strip() for v in commands):
            raise ConfigError(f"{where} ({name}).commands must be a list of text")
        result = body.get("result", "")
        if not isinstance(result, str) or (result and (Path(result).name != result or result in (".", ".."))):
            raise ConfigError(f"{where} ({name}).result must be a file name: the file its commands write in the step's "
                              "folder ($FACTORY_OUT)")
        cost, check, setup = body.get("cost", FREE), body.get("check", ""), body.get("setup", [])
        if cost not in (FREE, PAID):
            raise ConfigError(f"{where} ({name}).cost is {FREE} or {PAID} (paid: its commands spend money)")
        if not isinstance(check, str):
            raise ConfigError(f"{where} ({name}).check must be text: the CI job that runs it")
        if not isinstance(setup, list) or not all(isinstance(c, str) and c.strip() for c in setup):
            raise ConfigError(f"{where} ({name}).setup must be a list of commands")
        try:
            suite = ci_suites.parse(name, body, f"{where} ({name})")
        except ci_suites.SuiteError as e:
            raise ConfigError(str(e)) from None
        if not commands and suite is None:
            raise ConfigError(f"{where} ({name}) runs nothing: give it commands, or its tests as units (kind)")
        out.append(Tier(name, list(when), list(commands), result, cost, check.strip(),
                        [c.strip() for c in setup], suite))
    if len({t.name for t in out}) != len(out):
        raise ConfigError(f"{path}: verify.tier names must be distinct")
    if (checks := [t.check for t in out if t.check]) and len(set(checks)) != len(checks):
        raise ConfigError(f"{path}: verify.tier checks must be distinct: one CI job is one tier's")
    return out


def tiers(cfg: "Config") -> list[Tier]:
    """Every tier of the project: the gate (`[verify] commands`, every path) first, then `[[verify.tier]]` in order."""
    return [Tier(GATE, ["**"], list(cfg.verify)), *cfg.verify_tiers]


def docs_only(cfg: "Config", path: str) -> bool:
    """Whether a path needs no test (`[merge] docs_only`): it selects no tier and is in no tier's content."""
    return any(glob_match(path, g) for g in cfg.merge.docs_only)


def covers(tier: Tier, path: str) -> bool:
    return any(glob_match(path, g) for g in tier.when)


def goes_with(cfg: "Config", tier: Tier, path: str) -> bool:
    """Whether a file is part of what a tier tests: a path it declares, or one no tier declares (which every tier goes
    with), never a docs-only one."""
    return not docs_only(cfg, path) and (covers(tier, path) or not any(covers(t, path) for t in cfg.verify_tiers))


def tiers_for(cfg: "Config", changed: list[str]) -> list[Tier]:
    """The tiers a change to `changed` (repo-relative paths) touches: those some tested path goes with. Every tier when
    a path no tier declares changed (it is never left untested); none when only docs-only paths changed."""
    return [t for t in tiers(cfg) if any(goes_with(cfg, t, c) for c in changed)]
```

`verify.tier` stays in `TABLES` (a form gives it as TOML). `RETIRED_KEYS` loses `verify.tier.top`: `_tiers` drops a
retired key before `suites.parse` sees the body, so while it stays there a tier's `top` would quietly take its default.
`ci/settings.py` loses `suites`, and `ci.suites` joins `RETIRED_KEYS`: a project that still has the table loads (an
open run's worktree that predates the merge too), nothing reads it, and `check` warns "`[ci.suites.<name>]` moved into
`[[verify.tier]]` (the tier of that name takes its keys; its `check` is the tier's): delete it". The retired
`verify.tier.affected` text says a build's tiers are its step's input `tiers` (`factory verify --step`).
`factory ci shard` takes the tier of that name with a suite:

```python
# plugins/factory/sfactory/ci/cli.py
def shard_command(args: argparse.Namespace, cfg: config_mod.Config) -> int:
    """`factory ci shard setup | count | run | verify` for a tier with units (`[[verify.tier]]` with a `kind`)."""
    tier = next((t for t in config_mod.tiers(cfg) if t.name == args.suite and t.suite is not None), None)
    if tier is None or tier.suite is None:
        known = ", ".join(t.name for t in config_mod.tiers(cfg) if t.suite is not None) or "none declared"
        print(f"factory ci: no tier {args.suite} with units in [[verify.tier]] ({known})", file=sys.stderr)
        return 1
    suite = tier.suite
    if args.what == "setup":
        print("\n".join(tier.setup))
        return 0
    if args.what == "count":
        timings = suites_mod.read_timings(args.timings)
        n = shards_mod.shard_count(timings, suite.budget_seconds, suite.max_shards)
        if not timings:
            print(f"{suite.name}: no timings yet: a cold start takes the ceiling ({n})", file=sys.stderr)
        print(json.dumps({"shard": list(range(1, n + 1))}) if args.matrix else n)
        return 0
    if args.what == "run":
        n, k = args.of, args.shard
        if not 1 <= k <= n:
            print(f"factory ci: shard {k} of {n}: a shard is 1..{n}", file=sys.stderr)
            return 2
        adapter = suites_mod.ADAPTERS[suite.kind]
        every, mine = suites_mod.plan_for(suite, adapter, cfg.root, suites_mod.read_timings(args.timings), k, n)
        print(f"{suite.name} shard {k} of {n}: {len(mine)} of {len(every)} units", flush=True)
        outcome = adapter.run(suite, cfg.root, mine)
        suites_mod.write_shard(args.out / suites_mod.shard_file(suite.name, k), suite.name, k, n, every, mine, outcome.seconds)
        return outcome.code
    problems, merged = suites_mod.verify(sorted(args.dir.glob("timings-*.json")), suite.name)
    for problem in problems:
        print(f"{suite.name}: {problem}", file=sys.stderr)
    if problems:
        print(f"factory ci: {suite.name}'s shards together are not the suite ({len(problems)} problem(s))", file=sys.stderr)
        return 1
    if args.merge:
        suites_mod.merged_file(args.merge, suite.name, merged)
    print(f"{suite.name}: every unit ran exactly once ({len(merged)} units, {sum(merged.values()):.0f} s of tests; "
          f"budget {suite.budget_seconds} s a shard)")
    return 0
```

`ci/view.py` `suite_runs(view, settings)` becomes `suite_runs(view, tiers)` over `config.tiers(cfg)` with a suite
and a `check`, finding `f"{tier.check} / shard"` and `f"{tier.check} / verify"` as it found `suite.check`'s.
`ci/github.py` `suite_problems(tiers, files)` holds the same rule for each tier with a suite and a `check` (a job
calls the suite workflow with `suite: <tier>`), and `suite_files` writes `factory-ci-suite.yml` when a tier has a
suite. `render_suite`'s header and its `suite` input say "a tier's units (`[[verify.tier]]` with a `kind`)".

This repo's declaration becomes:

```toml
# .factory.toml  (the [verify] block stays; the tiers and [ci.suites] are replaced by these)
[[verify.tier]]            # the tools, skills, hooks and docs: their tests read the whole repo
name = "tools"
when = ["**"]
check = "Tests + self-check"
kind = "unittest"          # its test classes, split by measured time here and in CI
start = "tests"

[[verify.tier]]            # the shared runtime ships apart and depends on nothing else here
name = "runtime"
when = ["runtime/**"]
check = "Runtime (Temporal core)"
workdir = "runtime"
kind = "unittest"
start = "tests"
top = "."

[[verify.tier]]            # the engine runs on the runtime and the factory plugin, and its tests run home/bin/factory
name = "engine"
when = ["engine/**", "runtime/**", "plugins/factory/**", "home/bin/**"]
check = "Engine (Temporal workflows)"   # docs/designs/test-sharding.md: its CI shards follow the budget
commands = ["cd engine && python3 -m mypy engine"]
setup = ["python3 -m pip install -r engine/requirements.lock -e runtime -e engine mypy==2.4.1",
         "git config --global user.email ci@example.com", "git config --global user.name ci"]
kind = "unittest"
workdir = "engine"
start = "tests"
top = "."
budget_seconds = 90            # what one CI shard may take
max_shards = 6                 # the CI ceiling: each shard also pays its setup (~35 s)

[[verify.tier]]            # a real agent with the changed skills returns its result and says blocked when it should
name = "evals"             # (plugins/factory/evals/README.md): paid model calls, so on the engine's machine or by hand only
cost = "paid"
when = ["plugins/factory/skills/**", "plugins/factory/evals/**", "plugins/factory/sfactory/agentresult.py"]  # what its cases read (evals/README.md)
commands = ["PYTHONPATH=plugins/factory python3 -m sfactory evals run -- claude plugin eval plugins/factory --trust-plugin --scaffold --ablation none --runs 1 --model sonnet --allow-tools Write Edit --no-publish --max-cost-usd 5 ${FACTORY_OUT:+--output-dir \"$FACTORY_OUT\"}"]
result = "aggregate-result.json"   # in a flow step, written to the step's folder and kept whole: its record shows every case
```

The `[ci.suites.engine]` table goes. `[ci.checks]` and `[[ci.stages]]` stay as they are, since they name the same
jobs; `factory ci check` holds them to the tiers (`github.check_problems`: each tier's `check` names a job of the
full-tests workflows, and a `[ci.checks]` or `[[ci.stages]]` pattern takes it), so a renamed job is named, never read
as zero runs. The `[verify]` comment's "(factory verify --no-tiers)" becomes "(a build's `factory verify --step`)". `python3` resolves to the repo's `.venv` through `[worktree] path`, which `runenv.with_tools` puts first, so
`../.venv/bin/python` is no longer spelled out.

### The runner: `gate.py`

```python
# plugins/factory/sfactory/gate.py  (the whole module)
"""The project's tests: which run, on this machine, and what they proved. One owner for a flow's test step, a build's
check after its agent, and `factory verify` by hand; CI's shards read the same tiers (`factory ci shard`). Standard
library only.

A tier (`[[verify.tier]]`, and `gate`, the tier `[verify] commands` make) is a group of tests: the paths it goes with,
its commands, and, with a `kind`, its tests as units split by measured time (ci/suites.py). What runs is asked in words
(`asked`): `all`; `affected`, the tiers the change touches; tier names; or names with `affected`, those of them the
change touches. And by cost: `free` (the default), `paid` (a model's calls), or `any`. The step decides; this module
decides nothing of its own:

    factory verify [--tiers WORDS] [--cost free|paid|any] [--base BRANCH] [--list] [--step]

The tiers asked for run side by side, at most `[at_once] local` parts at once: each tier's commands as one part, its
units in parts split by their last measured time here. Each tier that runs is recorded against what it tested
(`identity`: its declaration, whether `all` was asked, and the content of its files, as git would commit them); asked
again the same way on the same content, a tier that passed runs nothing. Passes are recorded only inside a flow run
($FACTORY_RUN): by hand, the record is read and nothing is written. When the change cannot be known (git cannot tell),
`affected` takes every tier.

`--step`: as a flow's test step, or an action of a step (a build's after action): the words and the cost are the
step's inputs ($FACTORY_IN_TIERS, $FACTORY_IN_COST), and the record (`tiers.md`) and each part's whole output are kept
in the step's folder ($FACTORY_OUT).
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import shlex
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import atonce, causes, excerpt, lenses, outputs, runenv
from . import config as config_mod
from . import engine as install
from .ci import control, shards
from .ci import suites as suites_mod
from .ui import fmt as ui_fmt

ALL, AFFECTED = "all", "affected"
DEFAULT_TIERS = AFFECTED  # a step that names nothing: the tiers its change touches
FREE, PAID, ANY = config_mod.FREE, config_mod.PAID, "any"
COSTS = (FREE, PAID, ANY)
DEFAULT_COST = FREE  # a step that says no cost: nothing that spends money
HERE = "here"  # where these tiers ran: this machine (Part 2 adds CI)
KEPT = "tiers.md"  # what a test step keeps: which tiers ran and how they ended, or why one did not
TIER = "FACTORY_TIER"  # set for each part: the tier it is one of
EVERY = "FACTORY_EVERY_TIER"  # set for each part when the step asked `all` whatever changed: a command runs all it has
TOLD = (TIER, EVERY)  # every name a part is told: a test run clears each (tests/isolation.py)
NOTHING = "ran-nothing"  # `<tier>.ran-nothing` in the step's folder: the tier's command found nothing of its own to run
PASSES, RUNS, TIMINGS = "tiers", "tier_runs", "unit_seconds"  # the CI memory's sections this module keeps
SLOTS = "test-parts"  # the machine-wide slots every part holds while it runs (atonce.held), `[at_once] local` of them


# ---- what is asked ---------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Asked:
    """What a step asks for, read from its words: every tier or the ones named, and whether only those the change
    touches."""
    every: bool
    names: tuple[str, ...]
    affected: bool

    def words(self) -> str:
        """The words again, as every face says them."""
        return " ".join((*self.names, *([AFFECTED] if self.affected else [])) or [ALL])


def asked(words: str) -> Asked:
    """The words a step gives (`tiers`): `all`, `affected`, names, or names with `affected`; none: `affected`."""
    said = words.replace(",", " ").split() or [DEFAULT_TIERS]
    names = tuple(dict.fromkeys(w for w in said if w not in (ALL, AFFECTED)))
    return Asked(not names, names, AFFECTED in said)


def unknown(cfg: config_mod.Config, ask: Asked) -> list[str]:
    """The tiers `ask` names that the project does not declare."""
    known = {t.name for t in config_mod.tiers(cfg)}
    return [n for n in ask.names if n not in known]


def select(cfg: config_mod.Config, ask: Asked, changed: list[str] | None, cost: str) -> list[config_mod.Tier]:
    """The tiers that run: those asked for, of the cost asked for, and, with `affected`, those the change touches
    (`changed` None: git could not tell, so every one asked for)."""
    pool = [t for t in config_mod.tiers(cfg) if (ask.every or t.name in ask.names) and cost in (ANY, t.cost)]
    if ask.affected and changed is not None:
        touched = {t.name for t in config_mod.tiers_for(cfg, changed)}
        pool = [t for t in pool if t.name in touched]
    return pool


def why_not(cfg: config_mod.Config, tier: config_mod.Tier, ask: Asked, changed: list[str] | None, cost: str) -> str:
    """Why a tier the project has does not run for this ask, in words; "" when it runs."""
    if not (ask.every or tier.name in ask.names):
        return "not asked for"
    if cost not in (ANY, tier.cost):
        return f"it is {tier.cost} and this asks for {cost} tiers"
    if ask.affected and changed is not None and tier not in config_mod.tiers_for(cfg, changed):
        return f"the change touches none of its paths ({', '.join(tier.when)})"
    return ""


def may_run(cfg: config_mod.Config, words: str, cost: str) -> list[str]:
    """Every command a step asking `words` and `cost` may run, whatever changed: for a check that each can be found."""
    ask = asked(words)
    return [c for t in select(cfg, ask, None, cost or DEFAULT_COST) for c in t.commands]


def line_asks(line: str, inputs: Mapping[str, Any]) -> tuple[str, str] | None:
    """(words, cost) a shell line asks `factory verify` for, or None when it does not run it. With `--step` the
    words and cost not given as flags are the step's `inputs` (`tiers`, `cost`), as the runner reads them."""
    try:
        words = shlex.split(line)
    except ValueError:
        return None
    if words[:2] != ["factory", "verify"]:
        return None
    got = {"--tiers": None, "--cost": None}
    for flag, value in zip(words[2:], words[3:]):
        if flag in got:
            got[flag] = value
    step = "--step" in words[2:]
    said = {k: v for k, v in inputs.items() if isinstance(v, str)} if step else {}
    return (got["--tiers"] if got["--tiers"] is not None else said.get("tiers", ""),
            got["--cost"] if got["--cost"] is not None else said.get("cost", ""))


# ---- what was tested -------------------------------------------------------------------------------------------------

def tree_files(root: Path) -> dict[str, str] | None:
    """Every file of the checkout as git would commit it (`outputs.snapshot`: the working tree, through a scratch
    index), by path, with its blob; None when git cannot tell."""
    tree = outputs.snapshot(root)
    if not tree:
        return None
    done = subprocess.run(["git", "ls-tree", "-r", "-z", tree], cwd=root, capture_output=True, text=True)
    if done.returncode:
        return None
    found = {}
    for item in done.stdout.split("\0"):
        meta, tab, path = item.partition("\t")
        if tab:
            found[path] = meta.split()[2]
    return found


def identity(cfg: config_mod.Config, tier: config_mod.Tier, files: Mapping[str, str], where: str, every: bool) -> str:
    """What a tier tests, as one key: its declaration, where it runs, whether it was told to run all it has (`EVERY`:
    a command may run less without it), and every file it goes with (`goes_with`) by content. The same key is the
    same test of the same content."""
    mine = sorted((p, b) for p, b in files.items() if config_mod.goes_with(cfg, tier, p))
    body = json.dumps({"tier": config_mod.plain(tier), "where": where, "every": every, "files": mine}, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()


@dataclass(frozen=True)
class Proved:
    """A tier that passed on some content: what the record holds for its identity."""
    tier: str
    where: str
    at: float  # when it passed (seconds since the epoch)
    seconds: float  # how long it took, its parts side by side
    run: str  # the flow run it passed in ("" by hand)
    commit: str  # the checkout's commit it passed on (its content may hold work not committed yet)


def recorded(project: str, key: str) -> Proved | None:
    """The pass recorded for `key`, or None."""
    got = control.read_memory(project).get(PASSES, {}).get(key)
    try:
        return Proved(**got) if isinstance(got, dict) else None
    except TypeError:
        return None  # an entry of another shape: as if none


@dataclass(frozen=True)
class TierRun:
    """One run of a tier, passed or failed, for the figures (`tier_runs`)."""
    tier: str
    where: str
    at: float
    seconds: float
    passed: bool
    run: str


def tier_runs(project: str) -> tuple[TierRun, ...]:
    """Every run of a tier the record still holds (the run-log retention), oldest first."""
    found = []
    for got in control.read_memory(project).get(RUNS, []):
        with contextlib.suppress(TypeError):
            found.append(TierRun(**got))
    return tuple(sorted(found, key=lambda r: r.at))


def remember(project: str, passes: Mapping[str, Proved], runs: Iterable[TierRun],
             seconds: Mapping[str, Mapping[str, float]], now: float) -> None:
    """Records `passes` by identity, `runs` for the figures and each tier's units' `seconds`, under the memory's lock;
    what is older than the run-log retention goes."""
    since = now - install.shared().retention_days * 86400

    def change(memory: dict) -> dict:
        kept = {k: v for k, v in memory.get(PASSES, {}).items() if isinstance(v, dict) and v.get("at", 0) >= since}
        memory[PASSES] = {**kept, **{k: asdict(p) for k, p in passes.items()}}
        memory[RUNS] = [r for r in memory.get(RUNS, []) if isinstance(r, dict) and r.get("at", 0) >= since] + \
            [asdict(r) for r in runs]
        memory[TIMINGS] = {**memory.get(TIMINGS, {}), **{t: dict(s) for t, s in seconds.items() if s}}
        return memory

    control.update_memory(project, change)


# ---- running them side by side ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Part:
    """What one worker runs: a tier's commands, one after another, or some of its units."""
    tier: config_mod.Tier
    label: str  # "commands", "units 2 of 8"
    commands: tuple[str, ...] = ()
    units: tuple[str, ...] = ()

    def file(self) -> str:
        """Its whole output's file name in the folder the run keeps."""
        return f"{self.tier.name}.{re.sub(r'[^a-z0-9]+', '-', self.label)}.log"


@dataclass(frozen=True)
class Ran:
    part: Part
    code: int
    seconds: float
    log: Path
    unit_seconds: dict[str, float] = field(default_factory=dict)


def parts(cfg: config_mod.Config, tier: config_mod.Tier, width: int, timings: Mapping[str, float],
          env: Mapping[str, str]) -> list[Part]:
    """A tier's parts: its commands as one, and its units split into at most `width` parts by their last measured time
    (`shards.share`; none measured: the splitter's own estimate)."""
    found = [Part(tier, "commands", commands=tuple(tier.commands))] if tier.commands else []
    if tier.suite is not None:
        every = suites_mod.ADAPTERS[tier.suite.kind].units(tier.suite, cfg.root, env)
        count = max(1, min(width, len(every)))
        found += [Part(tier, f"units {k} of {count}", units=shards.share(every, timings, k, count))
                  for k in range(1, count + 1)]
    return found


def run_part(cfg: config_mod.Config, part: Part, env: Mapping[str, str], folder: Path, slots: int) -> Ran:
    """One part, its whole output kept in `folder`: its commands until one fails, or its units; it waits for one of
    the machine's `slots` (shared by every run's parts) before it starts."""
    log = folder / part.file()
    with atonce.held(SLOTS, slots), log.open("w") as sink:
        began = time.monotonic()
        if part.units and part.tier.suite is not None:
            got = suites_mod.ADAPTERS[part.tier.suite.kind].run(part.tier.suite, cfg.root, list(part.units), env, sink)
            return Ran(part, got.code, time.monotonic() - began, log, got.seconds)
        for command in part.commands:
            sink.write(f"$ {command}\n")
            sink.flush()
            code = subprocess.run(command, shell=True, cwd=cfg.root, env=dict(env), stdout=sink,
                                  stderr=subprocess.STDOUT).returncode
            if code:
                return Ran(part, code, time.monotonic() - began, log)
        return Ran(part, 0, time.monotonic() - began, log)


def told(env: Mapping[str, str], tier: config_mod.Tier, every: bool, folder: Path) -> dict[str, str]:
    """A part's environment: the run's, with its tier (`TIER`), the folder it may write its result in
    ($FACTORY_OUT) and, when the step asked `all` whatever changed, that it runs all it has (`EVERY`)."""
    out = {k: v for k, v in env.items() if k not in TOLD}
    return {**out, TIER: tier.name, "FACTORY_OUT": str(folder), **({EVERY: "1"} if every else {})}


def ran_nothing(why: str, env: dict[str, str] | None = None) -> None:
    """A tier's command says it found nothing of its own to run (`why`, one line): a file beside its result, which
    then is not asked for (`unwritten`), and the record shows why. Outside a run of this module nothing is written."""
    env = os.environ if env is None else env
    if env.get(TIER) and env.get("FACTORY_OUT"):
        (Path(env["FACTORY_OUT"]) / f"{env[TIER]}.{NOTHING}").write_text(why.strip() + "\n")


def _nothing(folder: Path, tier: str) -> str | None:
    try:
        return (folder / f"{tier}.{NOTHING}").read_text().strip()
    except OSError:
        return None


def unwritten(ran: Iterable[config_mod.Tier], folder: Path) -> list[str]:
    """The typed results (`result`) of the tiers that ran which their commands did not write, but for a tier whose
    command said it found nothing to run (`ran_nothing`)."""
    return [t.result for t in ran if t.result and not (folder / t.result).exists() and _nothing(folder, t.name) is None]


def exit_code(ran: Iterable[Ran], broken: Mapping[str, str]) -> int:
    """The step's exit, as `flow.cause` classes it: the shell form of a signal (128+n, `causes.stopped`) only when
    every part that failed was stopped from outside, else 1 when any part or tier failed (the change's), else 0. A
    part's own code is never passed through: a negative code a signal gave would read as the change's, and a test's
    own 128+n as the world's."""
    shell = [128 - c if c < 0 else c for r in ran if (c := r.code)]  # a signal's negative code as the shell says it
    if shell and not broken and all(causes.stopped(c) for c in shell):
        return shell[0]
    return 1 if shell or broken else 0


@dataclass(frozen=True)
class Proof:
    """What a run of the tiers came to."""
    code: int  # 0: every tier asked for passed, here or by its record
    text: str  # the record (`record`), as `tiers.md` keeps it
    missing: tuple[str, ...] = ()  # typed results a tier that ran did not write


def prove(cfg: config_mod.Config, ask: Asked, cost: str, changed: list[str] | None, folder: Path,
          now: Callable[[], float] = time.time, width: int | None = None) -> Proof:
    """Run what `ask` and `cost` select for `changed`, side by side (at most `width` parts at once; None: the
    machine's `[at_once] local`), but each tier that passed on the same content before; record every tier that ran;
    say it all."""
    todo = select(cfg, ask, changed, cost)
    env = runenv.with_tools(cfg, cfg.root, dict(os.environ))
    every = ask.every and not ask.affected
    files = tree_files(cfg.root)
    keys = {t.name: identity(cfg, t, files, HERE, every) for t in todo} if files is not None else {}
    reused = {t.name: p for t in todo if (k := keys.get(t.name)) and (p := recorded(cfg.project, k))}
    fresh = [t for t in todo if t.name not in reused]
    timings = control.read_memory(cfg.project).get(TIMINGS, {})
    local = atonce.machine().local
    width = width or local
    work: list[Part] = []
    broken: dict[str, str] = {}
    for tier in fresh:
        try:
            work += parts(cfg, tier, width, timings.get(tier.name, {}), env)
        except suites_mod.SuiteError as e:
            broken[tier.name] = str(e)
    ran = atonce.run(lambda p: run_part(cfg, p, told(env, p.tier, every, folder), folder, local), work, width)
    at, run_id = now(), os.environ.get("FACTORY_RUN", "")  # by hand (no run): the record is read, never written
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=cfg.root, capture_output=True, text=True).stdout.strip()
    passes, runs, seconds = {}, [], {}
    for tier in fresh:
        mine = [r for r in ran if r.part.tier.name == tier.name]
        ok = tier.name not in broken and all(r.code == 0 for r in mine)
        took = max((r.seconds for r in mine), default=0.0)
        runs.append(TierRun(tier.name, HERE, at, took, ok, run_id))
        seconds[tier.name] = {u: s for r in mine for u, s in r.unit_seconds.items()}
        if ok and tier.name in keys and _nothing(folder, tier.name) is None:  # a tier that ran nothing proved nothing
            passes[keys[tier.name]] = Proved(tier.name, HERE, at, took, run_id, commit)
    if runs and run_id:
        remember(cfg.project, passes, runs, seconds, at)
    code = exit_code(ran, broken)
    missing = tuple(unwritten([t for t in fresh if t.name not in broken], folder)) if code == 0 else ()
    text = record(cfg, ask, cost, changed, reused, ran, broken, folder)
    return Proof(code or (1 if missing else 0), text, missing)


# ---- the record --------------------------------------------------------------------------------------------------------

def record(cfg: config_mod.Config, ask: Asked, cost: str, changed: list[str] | None, reused: Mapping[str, Proved],
           ran: list[Ran], broken: Mapping[str, str], folder: Path) -> str:
    """What a run of the tiers did, for a later step and the person: per tier of the project whether it ran, passed
    before on the same content, or why not; each part's end with its whole output's file; for one that failed, the
    lines that name the failure (excerpt.failure_lines); a tier's typed result, every case of it."""
    from . import evalresult

    lines = [f"Tiers asked for: {ask.words()} ({cost})."
             + (" Git could not tell what changed: every tier asked for ran." if changed is None else "")]
    for tier in config_mod.tiers(cfg):
        mine = [r for r in ran if r.part.tier.name == tier.name]
        if tier.name in reused:
            p = reused[tier.name]
            lines.append(f"- {tier.name}: passed before on the same content"
                         + (f" (run {p.run})" if p.run else "") + f", {ui_fmt.instant(dt.datetime.fromtimestamp(p.at, dt.UTC).isoformat())}: not run again")
        elif tier.name in broken:
            lines.append(f"- {tier.name}: failed: {broken[tier.name]}")
        elif not mine:
            why = why_not(cfg, tier, ask, changed, cost)
            lines.append(f"- {tier.name}: not run, {why or 'nothing of it to run'}")
        else:
            ok = all(r.code == 0 for r in mine)
            took = max(r.seconds for r in mine)
            lines.append(f"- {tier.name}: {'passed' if ok else 'failed'} in {ui_fmt.duration(took)} ({len(mine)} part"
                         f"{'s' if len(mine) != 1 else ''} side by side)")
            for r in mine:
                end = "passed" if r.code == 0 else f"failed ({causes.said(r.code)})"
                lines.append(f"  - {r.part.label}: {end} in {ui_fmt.duration(r.seconds)}; its whole output: {r.log.name}")
                if r.code and not tier.result:
                    with contextlib.suppress(OSError):
                        lines += [f"    {line}" for line in excerpt.failure_lines(r.log.read_text())]
            if (why := _nothing(folder, tier.name)) is not None:
                lines.append(f"  - it found nothing of its own to run: {why}")
            elif tier.result:
                lines += _result(tier.result, folder, evalresult)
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


def changed(cfg: config_mod.Config, branch: str) -> list[str] | None:
    """What the checkout's branch changed against `branch`, or None when git cannot tell."""
    got = lenses.diff(cfg.root, branch)
    return got[0] if got else None


def main(argv: list[str], cfg: config_mod.Config, out: Callable[[str], None] = print) -> int:
    ap = argparse.ArgumentParser(prog="factory verify", description=__doc__.split("\n\n")[0])
    ap.add_argument("--tiers", help="the tiers to run: all, affected (default), names, or names with affected")
    ap.add_argument("--cost", help="free (default), paid or any: the tiers of that cost")
    ap.add_argument("--base", default=cfg.default_branch, help="the branch the change is measured against "
                                                                "(default: the default branch)")
    ap.add_argument("--list", action="store_true", help="say which tiers would run and run nothing")
    ap.add_argument("--step", action="store_true", help="as a flow's test step: its inputs ($FACTORY_IN_TIERS, "
                                                        "$FACTORY_IN_COST), and the record kept in $FACTORY_OUT")
    args = ap.parse_args(argv)
    words = args.tiers if args.tiers is not None else (os.environ.get("FACTORY_IN_TIERS", "") if args.step else "")
    cost = args.cost or (os.environ.get("FACTORY_IN_COST", "") if args.step else "") or DEFAULT_COST
    if cost not in COSTS:
        out(f"factory verify: cost is one of {', '.join(COSTS)}, not {cost}")
        return 2
    if not cfg.explicit >= {"verify.commands"}:
        out("factory verify: .factory.toml states no [verify] commands: say how a change is proven here")
        return 1
    ask = asked(words)
    if missing := unknown(cfg, ask):
        out(f"factory verify: no tier {', '.join(missing)} here (tiers: "
            f"{', '.join(t.name for t in config_mod.tiers(cfg))})")
        return 2
    paths = changed(cfg, args.base) if ask.affected else []
    if args.list:
        for tier in config_mod.tiers(cfg):
            why = why_not(cfg, tier, ask, paths, cost)
            out(f"{tier.name}: {'runs' if not why else 'not run, ' + why}")
        return 0
    kept = os.environ.get("FACTORY_OUT") if args.step else None
    folder = Path(kept) if kept else Path(tempfile.mkdtemp(prefix="factory-tiers-"))
    proof = prove(cfg, ask, cost, paths, folder)
    if kept:
        (folder / KEPT).write_text(proof.text)
    out(proof.text.rstrip())
    if proof.missing:
        out(f"factory verify: did not write {', '.join(proof.missing)}")
    return proof.code
```

The two names `gate.py` exported that go: `commands` and `named`. Their callers read `select` and `may_run` now:
`flow.step_commands`, `runenv.flow_commands`, and `guard.full_suite`, the agent's full-suite guard, which lists
`gate.may_run(cfg, gate.ALL, gate.ANY)` with `[upgrade] deprecation_check` (a tier's units run whole, `unittest
discover` or `pytest` with no target, are found by `suite.full_run`'s own forms). `told` keeps its name with its new
signature `told(env, tier, every, folder)`; `tests/isolation.py` still clears `TOLD`, and `tests/test_isolation.py`
holds it against the new signature. `--no-tiers` goes; every line that named it (the shipped blocks, quick change's
own `after` list, the retired-key text, `tests/test_sdlc.py`, `tests/test_script_outcomes.py`, `docs/factory-sdlc.md`)
names `--step` or `--tiers gate`.

`atonce.held(name, n)` is the machine-wide slot: a context that takes one of `n` lock files
(`<engine state>/slots/<name>.<k>.lock`, `fcntl.flock`, the same on macOS and Linux) and waits on the lock until one is
free, so every run's parts together start at most `[at_once] local` processes. A holder that dies lets its lock go with
its process. `atonce.slots`, the threads' count inside one process, is unchanged.

### The one test step and the engine

```toml
# plugins/factory/sdlc/blocks/verify.toml  (the whole file)
kind = "script"
role = "verify"
name = "Run the tests"
does = "Runs the project's tests on this machine (`factory verify --step`): the tiers its input `tiers` asks for (`all`; `affected`, the tiers the change touches, the default; tier names; or names with `affected`, those of them the change touches) and of the cost its input `cost` says (`free`, the default; `paid`, a model's calls; `any`). The gate (`[verify] commands`) is the tier `gate`. The tiers run side by side, at most `[at_once] local` parts at once, each tier's units split by their last measured time here; a tier that passed before on the same content (its declaration and its files, as git would commit them) is not run again. It keeps `tiers.md`, the record: per tier whether it ran, passed before or why not, each part's end with its whole output beside it, and a tier's typed result whole. Passes when every tier asked for passed."
run = ["factory verify --step"]
reads = ["verify_tiers", "merge.docs_only"]
```

```toml
# plugins/factory/sdlc/blocks/implement-feature.toml  ([defaults] after: the last action)
after = [
  { name = "the design holds: it is there, its looks and its scope are declared right, and the task's blockers are links on it", run = "factory task step scope" },
  { name = "the build's answers to the review's bar are kept", run = "factory lenses --answers \"$FACTORY_OUT\"" },
  { name = "the tests the step asks for pass", run = "factory verify --step" },
]
```

The comment above it changes to: "then the tiers the step's input `tiers` asks for (`factory verify --step`; a step
that states none: `affected`, the tiers the change touches), side by side, a tier that passed on the same content not
run again: what they catch goes back to this session, not to a round of the full tests at landing".
`quick-change.toml` gets the same last action and comment. `resolve-merge.toml`'s action becomes
`{ name = "the project's gate passes", run = "factory verify --tiers gate" }`: a merge's check is the gate, whatever
its step states.

The shipped flows' build steps state the input, so what proves a build is shown and moved where every step's inputs
are (the flow page, a draft, `sdlc check`):

```json
// plugins/factory/sdlc/flows/feature-delivery.json  (the `build` step's inputs; `revise-merge` states the same `tiers`)
      "inputs": {
        "design_decision": {"decision": "approve"},
        "tiers": "affected"
      },
```

`quick-change.json`'s `build` and `revise-merge` state `"tiers": "affected"` too. Its `build` step carries its own
`after` list, which replaces the block's, so its last action changes there as well:
`{"name": "the tests the step asks for pass", "run": "factory verify --step"}`.

This repo's tiers `tools` (every path) and `engine` (every `plugins/factory/**` change) are whole suites, so
`affected` would run a whole suite on the machine after every build, which CLAUDE.md forbids. It patches the two
shipped flows in its own SDLC folder, as any project changes a shipped step (`docs/factory-sdlc.md`, a patch flow):

```json
// .factory/processes/feature-delivery.json  (quick-change.json: the same, with `build` and `revise-merge`, no design_decision)
{
  "extends": "factory:feature-delivery",
  "patch": {"set": {
    "build": {"inputs": {"design_decision": {"decision": "approve"}, "tiers": "gate"}},
    "revise-merge": {"inputs": {"tiers": "gate"}}
  }}
}
```

`tests/test_suite_rule.py`, a self-check listed in `SELF_CHECKS`, holds it: every build step of this repository's
flows, read with its own declaration, selects no tier but `gate` for a change to `plugins/factory/sfactory/flow.py`.

```json
// plugins/factory/sdlc/flows/feature-delivery.json  (the `evals` step; quick-change.json's is the same)
    {
      "id": "evals",
      "block": "factory:verify",
      "description": "Run the paid tests the change touches (a real agent's evals): on this machine, never in CI; with none touched it passes at once",
      "inputs": {
        "tiers": "affected",
        "cost": "paid"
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
// plugins/factory/sdlc/flows/doctor.json  (the `gate` step)
    {"id": "gate", "block": "factory:verify", "description": "The project's gate: its quick checks", "inputs": {"tiers": "gate"}, "on_fail": "continue"},
```

```json
// plugins/factory/sdlc/flows/test-suite.json  (the whole file)
{
  "name": "Tests",
  "description": "Runs the project's tests: every free tier, on this machine. A flow that places it gives the tiers and the cost it wants (its call's inputs); a change here changes what every flow that places it runs.",
  "department": "quality",
  "triggers": [{"manual": true, "on": "project"}],
  "steps": [
    {"id": "run", "block": "factory:verify", "description": "The tests", "inputs": {"tiers": "all", "cost": "free"}}
  ]
}
```

In `flow.py`, `_entry`'s script branch drops `run_from`:

```python
# plugins/factory/sfactory/flow.py  (_entry, the script branch)
    elif block.kind == "script":
        entry.update(commands=list(block.run), on_fail=value.get("on_fail", "stop"), announce=value.get("announce", ""),
                     transient_exits=list(value.get("transient_exits", [])),
                     exits=dict(value.get("exits") or {}), outcomes=list(block.outcomes),
                     hands_over=list(block.hands_over), waits=list(block.waits), role=block.role)
```

`_execute`'s non-production branch runs the step's commands and nothing of the gate's:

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

`_actions`' `whole` argument goes with its one user: the runner keeps each part's whole output itself.

`runenv.flow_commands` finds the tier commands through `sdlc.tier_asks`, the one reading of what a step asks the
runner for:

```python
# plugins/factory/sfactory/runenv.py
def flow_commands(cfg: Config, process: str | None = None) -> dict[str, list[str]]:
    """The shell lines each flow runs itself: a script step's commands, the `run` of a before/after action, and the
    tier commands each step may ask the runner for (`sdlc.tier_asks`). Every flow, or the one named."""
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
            for words, cost, _ in sdlc.tier_asks(project, entry):
                lines += gate.may_run(cfg, words, cost)
            if lines:
                found.setdefault(where, []).extend(dict.fromkeys(lines))
    return found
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

A step states an input when its own `inputs` name it, which is the rule for both uses: run by itself, it gives that
value; called, the caller's value replaces it. The inputs pass down through a call inside a call, because the inner
call's steps are already expanded into `every` when the outer call reads them. `sdlc.input_problems` checks each
given value on the expanded step as it checks a step's own (a `from` names an earlier step that makes the file).

`plugins/factory/sdlc/processes/upgrade.json` then can place `test-suite` with `{"inputs": {"tiers": "affected"}}`
(Part 2 does). Placing a test flow in the
shipped delivery flows is not in this part: the build's check is its after action, and the landing's tests are the
lane's (Part 2 gives it its `tiers` input).

### The rules `sdlc check` holds

```python
# plugins/factory/sfactory/sdlc.py  (module level, beside BLOCK_ALIASES)
VERIFY = "verify"  # the role of the step that runs the project's tests (catalog [roles]): code finds it by this
# A factory block that was retired: for a release, a step that names it runs as the block that replaces it with these
# inputs under its own (what the old block did by itself), and `check` warns with what to write. BLOCK_ALIASES maps a
# block to a block and cannot carry an input: `factory:tiers` ran the tiers it named whatever they cost.
RETIRED_BLOCKS: dict[str, tuple[str, dict[str, str], str]] = {
    "factory:tiers": ("factory:verify", {"cost": "any"},
                      "`factory:verify` with the input `tiers` naming the tiers (and `cost: paid` for a paid tier)"),
}
```

```python
# plugins/factory/sfactory/sdlc.py  (after elsewhere_problems)
def tier_asks(project: Project, step: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(words, cost, how) for each thing a step asks the runner for: its inputs when it is a test step (role `verify`,
    how "step"), and each before or after action that runs `factory verify` (how "before" or "after"; `--step`: the
    step's inputs). The one reading of who runs which tiers: sdlc check, runenv, the Tests read and a draft's preview."""
    from . import gate

    block = project.blocks.get(str(step.get("block", "")))
    if block is None:
        return []
    inputs = step.get("inputs") if isinstance(step.get("inputs"), dict) else {}
    said = {k: v for k, v in inputs.items() if isinstance(v, str)}
    found = [(said.get("tiers", ""), said.get("cost", ""), "step")] if block.role == VERIFY else []
    for phase in ("before", "after"):
        actions = step.get(phase, block.defaults.get(phase, []))
        for action in actions if isinstance(actions, list) else []:
            run = action.get("run") if isinstance(action, dict) else None
            if isinstance(run, str) and (got := gate.line_asks(run, inputs)) is not None:
                found.append((*got, phase))
    return found


def tier_problems(project: Project) -> list[tuple[str, str]]:
    """(flow, problem) for each step that asks the runner for a tier the project does not declare, or a cost outside
    free, paid and any, in the flows as they run (calls expanded, a caller's inputs given, actions read)."""
    from . import gate

    declared = config_mod.tiers(project.cfg)
    found = []
    for pid in project.processes:
        for step in flow_steps(project, pid):
            for words, said, _ in tier_asks(project, step):
                ask, cost = gate.asked(words), said or gate.DEFAULT_COST
                if missing := gate.unknown(project.cfg, ask):
                    found.append((pid, f"step `{step.get('id')}` asks for the tier {', '.join(missing)}, which "
                                       f".factory.toml does not declare (tiers: {', '.join(t.name for t in declared)})"))
                if cost not in gate.COSTS:
                    found.append((pid, f"step `{step.get('id')}`: cost is one of {', '.join(gate.COSTS)}"))
    return found


def landed_in_ci(project: Project, step: dict[str, Any]) -> list[config_mod.Tier]:
    """The tiers a step of role `lands` or `ci` runs in CI: each free tier whose `check` names its CI job (Part 1:
    CI's workflows are written by hand, and a tier's `check` is the one fact that says a job runs it; Part 2 reads the
    lane's `tiers` input)."""
    from . import gate

    block = project.blocks.get(str(step.get("block", "")))
    if block is None or block.role not in ("lands", CI):
        return []
    return [t for t in config_mod.tiers(project.cfg) if t.cost == gate.FREE and t.check]


def unrun_tiers(project: Project) -> list[str]:
    """The tiers no flow runs: no step asks the runner for them (`tier_asks`: by name, `all` or `affected`, of their
    cost), and no landing runs them in CI (`landed_in_ci`)."""
    from . import gate

    run: set[str] = set()
    for pid in project.processes:
        for step in flow_steps(project, pid):
            run |= {t.name for t in landed_in_ci(project, step)}
            for words, cost, _ in tier_asks(project, step):
                run |= {t.name for t in gate.select(project.cfg, gate.asked(words), None, cost or gate.DEFAULT_COST)}
    return [t.name for t in config_mod.tiers(project.cfg) if t.name not in run]
```

`live_problems` adds `errors += [f"{project.paths[pid]}: {p}" for pid, p in tier_problems(project)]`, so a draft
that names a missing tier is refused before it goes live. `check` adds the warnings
`f"tier `{name}` is run by no flow: no step asks for it (by name, `all` or `affected`), so it never runs"` for each
of `unrun_tiers(project)`. A step whose block is in `RETIRED_BLOCKS` is resolved where `BLOCK_ALIASES` are (it runs
as the new block, its own inputs over the retired block's), and `check` warns
`f"step `{id}`: block `{old}` is retired: write {RETIRED_BLOCKS[old][2]}"`, as it warns of an alias: an open run whose
flow still names it goes on after the deploy. `BLOCK_KEYS` loses `run_from`; `Block` loses the field; `load_block`'s script check reads
`raw.get("run")` alone; the `run_from` error in `check` and `step_face`'s `[run_from]` line go.

### The faces

#### Which flows place a flow

```python
# engine/engine/ops.py  (FlowView, after `call_homes`)
    placed_by: tuple[tuple[str, str], ...] = ()  # the project's flows that place this one as a step: (id, name)
```

```python
# engine/engine/ops.py  (flow_view, beside `calls = _call_names(project, plan)`)
            placed_by = tuple((pid, str(p.get("name") or pid)) for pid, p in sorted(project.processes.items())
                              if process in factory_callflow.calls(p))
```

and `FlowView(..., placed_by=placed_by)`. In `flow_body`:

```python
# engine/engine/desk/pages.py  (flow_body, replacing the `opening` line)
    opening = lede(e(view.full_tests)) if view.full_tests else ""  # where this flow's full tests run
    if view.placed_by:  # the flows that run this one as a step: a change here changes what each of them runs
        opening += ('<p class="note">Placed as a step by '
                    + ", ".join(link(scope_flow_url(view, pid), name) for pid, name in view.placed_by)
                    + ": a change here changes what each of them runs.</p>")
```

#### The Tests read, per tier

```python
# plugins/factory/sfactory/ci/fulltests.py  (after Place)
@dataclass(frozen=True)
class RunsIt:
    """A step that runs a tier, in a flow in force, and when."""
    flow: str
    flow_name: str
    step: str
    step_name: str
    asks: str  # the words it asks with (`gate.Asked.words`)
    when: str  # "when the change touches its paths", "every time the step runs"
    triggers: str  # what starts its flow, in words (`fmt.trigger_words`: "by hand", "Daily 03:00", "when CI fails")
    where: str = gate.HERE  # gate.HERE: on this machine; "ci": in CI


@dataclass(frozen=True)
class Here:
    """A tier's figures on the machine, from the record (`gate.tier_runs`) in the week."""
    runs: int
    failed: int
    median_seconds: float | None  # None: it ran no time this week
    last: str  # "passed", "failed", or "" for none


@dataclass(frozen=True)
class TierRead:
    """One tier as every face shows it."""
    name: str
    when: tuple[str, ...]
    commands: tuple[str, ...]
    units: str  # "unittest in engine/tests", "" for none
    cost: str
    check: str
    runs_it: tuple[RunsIt, ...] | None  # (): no flow runs it; None: the flows were not read
    here: Here
    ci: measure.TierCi | None  # None: no `check` names its CI job, or CI was not read
    flaky: tuple[measure.Rerun, ...]


def runs_it(project: sdlc.Project, tier: config_mod.Tier) -> tuple[RunsIt, ...]:
    """Every step of the flows in force that runs `tier`: each ask of a step (`sdlc.tier_asks`: a test step's inputs,
    a build's after action) that selects it, and a landing whose CI runs it (`sdlc.landed_in_ci`)."""
    found = []
    for pid, proc in sorted(project.processes.items()):
        triggers = ui_fmt.trigger_words(proc.get("triggers"))
        for step in sdlc.flow_steps(project, pid):
            block = project.blocks.get(str(step.get("block", "")))
            name = (pid, str(proc.get("name") or pid), str(step.get("id")), shown_name(step, block))
            for words, cost, _ in sdlc.tier_asks(project, step):
                ask = gate.asked(words)
                if tier in gate.select(project.cfg, ask, None, cost or gate.DEFAULT_COST):
                    when = "when the change touches its paths" if ask.affected else "every time the step runs"
                    found.append(RunsIt(*name, ask.words(), when, triggers))
            if tier in sdlc.landed_in_ci(project, step):
                found.append(RunsIt(*name, gate.ALL, "every time the step runs", triggers, "ci"))
    return tuple(dict.fromkeys(found))


def here_of(project_name: str, tier: str, since: float) -> Here:
    mine = [r for r in gate.tier_runs(project_name) if r.tier == tier and r.at >= since]
    took = sorted(r.seconds for r in mine)
    return Here(len(mine), sum(not r.passed for r in mine), statistics.median(took) if took else None,
                ("passed" if mine[-1].passed else "failed") if mine else "")


def tier_reads(project: sdlc.Project | None, cfg: config_mod.Config, week: measure.Week) -> tuple[TierRead, ...]:
    """Every tier of the project, with where it runs (none when the flows could not be read) and its figures."""
    out = []
    for tier in config_mod.tiers(cfg):
        units = f"{tier.suite.kind} in {tier.suite.workdir}/{tier.suite.start}" if tier.suite else ""
        ci = measure.of_check(week, tier.check) if tier.check else None
        out.append(TierRead(tier.name, tuple(tier.when), tuple(tier.commands), units, tier.cost, tier.check,
                            runs_it(project, tier) if project is not None else None, here_of(cfg.project, tier.name, week.since),
                            ci, measure.flaky_of(week, tier.check) if tier.check else ()))
    return tuple(out)
```

`Tests` gains `tiers: tuple[TierRead, ...] = ()`. `read()` keeps the loaded project (`project = sdlc.load(cfg)`, inside
the `try` that reads `places`) and sets `tiers=tier_reads(project_or_None, cfg, week)`. `summary` adds
`"tiers": [...]`, each tier's fields with `ci` and `here` as their dicts (an unread figure null, never 0; `runs_it`
null when the flows were not read). `text` prints "Tiers:" with a line per tier (`name (cost): last on this machine;
median on this machine; CI job-minutes; runs it: flow · step, when, trigger`, or "runs it: not read"). `ci/fulltests.py`
imports `gate`, `statistics`, `Mapping` and `ui.fmt`.

A flow's triggers in words have one owner, `ui/fmt.py` (the design system's formatters), moved there from the Desk's
`pages.py`: `cron_words(cron)` as it is, and `trigger_words(triggers)`, the plain words of a flow's triggers, each once
("by hand", a schedule through `cron_words`, an event in plain words through the catalog's event description, "by
another flow" when it has none). `pages.trigger_words(view)` wraps it ("Starts … · runs in the engine"), and
`flows_pages.py` imports `cron_words` from `ui/fmt.py`, so the same flow reads the same on the flow page and the Tests
read.

`SETTINGS` gains `Setting("verify.tier", "The project's tests, in groups: the paths each goes with, what it runs,
what it costs, and its CI job. Which of them a flow runs is that flow's test step's inputs.")`. `label` reads
`config.WRITABLE_FACTS` for it as it does for `[landing]`: it gets a `WRITABLE_FACTS["verify.tier"]` entry with the
label "Test tiers" and the kind `settings`, which writes a table as TOML (`config.py`, file 1). Its value in force is
read through `config.IN_FORCE["verify.tier"]` (the fact `verify_tiers`; `config.fact(cfg, "verify.tier")` walks
`cfg.verify`, the list of commands, and finds nothing) and shown as the tier names with their cost ("gate, tools,
runtime, engine, evals (paid)"), the Tiers table beside it holding the rest. The settings form gives it as TOML text
(it is in `TABLES`); its home is the code, so saving it opens a pull request, which the row says. `shown` picks the
action by the setting's section, not its home:

```python
# plugins/factory/sfactory/ci/fulltests.py
CHANGED_BY = {"ci": "ci-settings", "": "settings-set"}  # `[ci]` keys through CI's own form (it rewrites the
# workflows), every other key through the settings form, which writes it where it lives: held against each action's
# `settings=` in engine/api.py by engine/tests/test_every_face.py
HOME_WORDS = {confighome.CODE: "in the code (.factory.toml): a pull request",
              confighome.FACTORY: "live (factory/config): read by the next run and the lane's next pass"}


def shown(cfg: config_mod.Config) -> tuple[Shown, ...]:
    out = []
    for s in SETTINGS:
        section, key = s.name.split(".", 1)
        if s.name == "verify.tier":  # a list of tables: its names and costs, the Tiers table holds the rest
            words = ", ".join(t.name + (f" ({t.cost})" if t.cost != config_mod.FREE else "") for t in config_mod.tiers(cfg))
        else:
            words = _words((config_mod.fact(cfg, s.name) or ("", ""))[0])
        action = CHANGED_BY["ci" if section == "ci" else ""]
        out.append(Shown(s, words, HOME_WORDS[confighome.home((section, key)) or confighome.CODE], action))
    out.append(Shown(RERUNS, "once", "fixed", ""))  # as today: its value, and why it cannot change
    return tuple(out)
```

`moved` gives a flow change's preview its rows:

```python
# plugins/factory/sfactory/ci/fulltests.py
def moved(before: sdlc.Project, after: sdlc.Project, read: Tests | None) -> tuple[tuple[str, str, str], ...]:
    """(what, now, after) for each tier a flow change adds to or drops from a step: the tier, the flow and the step by
    the names people read, and the tier's figures this week in the place that step runs it (on this machine or in
    CI): what moving it saves and what it risks. A tier no flow runs after the change says so. () when no step's
    tiers change. Each cell names the tier, so a phone, which hides the first column, still reads it."""
    rows = []
    by_tier = {t.name: t for t in (read.tiers if read else ())}
    for tier in config_mod.tiers(before.cfg):
        was = {(r.flow, r.step): r for r in runs_it(before, tier)}
        now = {(r.flow, r.step): r for r in runs_it(after, tier)}
        stops = not now
        for key in sorted(was.keys() - now.keys()):
            r = was[key]
            figures = _figures(by_tier.get(tier.name), r.where)
            rows.append((f"{tier.name} · {r.flow_name} · {r.step_name}", f"{tier.name} runs at this step: {figures}",
                         f"{tier.name}: no flow runs it after this: its tests stop" if stops
                         else f"{tier.name} is not run at this step"))
        for key in sorted(now.keys() - was.keys()):
            r = now[key]
            rows.append((f"{tier.name} · {r.flow_name} · {r.step_name}", f"{tier.name} is not run at this step",
                         f"{tier.name} runs at this step: {_figures(by_tier.get(tier.name), r.where)}"))
    return tuple(rows)


def _figures(t: TierRead | None, where: str) -> str:
    """The tier's figures this week in one place (`where`): never the step's, which the record does not keep."""
    if t is None:
        return "its figures not read"
    if where == "ci":
        if t.ci is None:
            return "its CI figures not read" if t.check else "no CI job named for it"
        minutes = f", {round(t.ci.minutes):,} job-minutes" if t.ci.minutes is not None else ", job-minutes not read"
        return f"{t.name} in CI this week: {t.ci.runs:,} runs, {t.ci.failed:,} failed{minutes}"
    if not t.here.runs:
        return f"{t.name} did not run on this machine this week"
    median = f", {ui_fmt.duration(t.here.median_seconds)} median" if t.here.median_seconds is not None else ""
    return f"{t.name} on this machine this week: {t.here.runs:,} runs, {t.here.failed:,} failed{median}"
```

In `ops.preview_change` and `ops.draft_preview`, the project after the change is `before` with the changed process
(`dataclasses.replace(project, processes={**project.processes, process: changed})`), and the preview's rows end with
`factory_ci_fulltests.moved(before, after, tests)`. Here `tests` is the cached `ci.tests` reading the server passes when it
has one (`None`: the rows say "its figures not read"). `ChangePreview` is unchanged: these are more rows, and a tier the
change leaves run by no flow says so in its row, the same fact `sdlc check`'s `unrun_tiers` warns of.

#### CI figures per tier: `ci/measure.py`

```python
# plugins/factory/sfactory/ci/measure.py
@dataclass(frozen=True)
class TierCi:
    """One tier's CI figures in the week, from its job's runs (`check`)."""
    runs: int  # runs that had its job
    failed: int  # of them, its job failed
    median_clock: float | None  # seconds from its job's first start to its last end, the median run's
    minutes: float | None  # job-minutes its job ran (None: not read)


def mine(job: str, check: str) -> bool:
    """Whether a job (as the CI system names it, a called workflow's jobs `<caller> / <job>`) is the tier's job."""
    return job == check or job.startswith(f"{check} / ")


def of_check(week: Week, check: str) -> TierCi | None:
    """The tier's figures from the week's finished runs' jobs (`Week.jobs`); None when CI was not read."""
    if week.jobs is None:
        return None
    clocks, runs, failed = [], 0, 0
    minutes: float | None = 0.0
    for _, jobs in week.jobs:
        its = [j for j in jobs if mine(j.name, check)]
        if not its:
            continue
        runs += 1
        failed += any(j.state == State.FAILED for j in its)
        spans = [(j.started, j.finished) for j in its if j.started and j.finished]
        if spans:
            clocks.append(max(f for _, f in spans) - min(s for s, _ in spans))
        if minutes is not None and len(spans) == len(its):
            minutes += sum((f - s) / 60 for s, f in spans)
        else:
            minutes = None  # a job with no times: the week's job-minutes are unknown, never counted as 0
    clocks.sort()
    return TierCi(runs, failed, statistics.median(clocks) if clocks else None, minutes)


def flaky_of(week: Week, check: str) -> tuple[Rerun, ...]:
    """The week's re-runs of the tier's job (a re-run names `<workflow> / <job>`)."""
    return tuple(r for r in (week.reruns or ()) if mine(r.check.split(" / ", 1)[-1], check))
```

`Week` gains `jobs: tuple[tuple[Pipeline, tuple[Job, ...]], ...] | None = None`: `week()` keeps the finished runs'
jobs it already reads through `control.held_jobs` (None while anything is pending, as every CI figure is).
`measure.py` imports `statistics` and `State` from `.model` if it does not already.

#### The Desk's Tests part

In `tests_part`, after "Where they run":

```python
# engine/engine/desk/ci_pages.py  (tests_part, after `body += f"<h3>Where they run ..."`)
    body += f"<h3>Tiers {info(TIERS_INFO)}</h3>{tiers_lead(t)}{tiers_table(name, t, zone)}"
```

```python
# engine/engine/desk/ci_pages.py
TIERS_INFO = ("The project's tests in groups ([[verify.tier]]): what is in each, which flows' steps run it and when, "
              "and how it went this week on this machine and in CI. A tier moves from one step to another through "
              "that step's input `tiers`, in the flow's draft.")


def tiers_lead(t: Tests) -> str:
    """The finding first, from the reads: how many tiers failed their last run on this machine and how many no flow
    runs; "" when there is no tier to speak of."""
    if not t.tiers:
        return ""
    failed = sum(x.here.last == "failed" for x in t.tiers)
    unrun = sum(x.runs_it == () for x in t.tiers)
    said = ([f"{failed} of {len(t.tiers)} tiers failed their last run on this machine"] if failed else []) + (
        [f"{unrun} {'is' if unrun == 1 else 'are'} run by no flow"] if unrun else [])
    return lede(e("; ".join(said) + ".") if said else "Every tier that ran on this machine passed its last run.")


def tiers_table(name: str, t: Tests, zone: Any = None) -> str:
    """One row per tier: its name and cost, what it runs and the paths that take it, who runs it, its last result and
    its figures; a tier no flow runs is marked."""
    if not t.tiers or all(not x.commands and not x.units for x in t.tiers):
        return empty("No tests declared: add [verify] commands or a [[verify.tier]] in .factory.toml")
    rows = []
    for x in t.tiers:
        what = "<br>".join([*(f"<code>{e(c)}</code>" for c in x.commands), *([e(x.units)] if x.units else [])])
        taken = ", ".join(f"<code>{e(w)}</code>" for w in x.when)
        runs = (_not_read("the flows could not be read") if x.runs_it is None else
                "<br>".join(f"{link(flow_url(name, r.flow), r.flow_name)} · {e(r.step_name)} "
                            f'<span class="note">{e(r.when)}, {e(r.triggers)}, '
                            f"{'in CI' if r.where == 'ci' else 'on this machine'}</span>" for r in x.runs_it)
                if x.runs_it else mark("paused", "No flow runs it"))
        last = mark("passed", "Passed") if x.here.last == "passed" else mark("failed", "Failed") \
            if x.here.last == "failed" else '<span class="note">not run on this machine this week</span>'
        here = (f"{x.here.runs:,} runs, {x.here.failed:,} failed"
                + (f", {duration(x.here.median_seconds)} median" if x.here.median_seconds is not None else "")
                if x.here.runs else '<span class="note">none</span>')
        ci = (_not_read(t.week.why(ci_measure.CI_SOURCE)) if x.check and x.ci is None else
              '<span class="note">no CI job named</span>' if not x.check else
              f"{x.ci.runs:,} runs, {x.ci.failed:,} failed"
              + (f", {round(x.ci.minutes):,} job-minutes" if x.ci.minutes is not None else ", job-minutes not read"))
        flaky = ", ".join(e(r.test or r.check) for r in x.flaky) or '<span class="note">none</span>'
        cost = ' <span class="note">paid: a model\'s calls</span>' if x.cost == "paid" else ""
        rows.append([f"<strong>{e(x.name)}</strong>{cost}", what, taken, runs, last, here, ci, flaky])
    return table([Col("Tier"), Col("Runs"), Col("Taken by changes to", phone=False), Col("Run by"),
                  Col("Last on this machine"), Col("This machine", phone=False), Col("CI", phone=False),
                  Col("Flaky", phone=False)], rows)
```

Each state reads in words and a mark, never by colour alone. "Passed" and "Failed" are marks with their word, and
"No flow runs it" is a mark with its words. A tier's cost is a plain note ("paid: a model's calls"), not a status mark:
`status.mark` would draw a pause sign on it. The lead line states the finding before the table. On a phone the table
keeps the tier, what it runs, who runs it and its last result. `duration` is `ci_pages.py`'s own, which wraps the design
system's one formatter of a span (`ui/fmt.py` `duration`). `api.py`'s `tests` read says "…, the project's tiers (what is in each, which steps run it and when, its
figures here and in CI) …", and `TESTS_FORM` picks up `verify.tier` from `SETTINGS`.

## Principles

- principles.reuse: The design reuses existing mechanisms throughout. Every part was weighed against what exists:
  - **The declaration** reuses `[[verify.tier]]`, and `[ci.suites]` folds into it.
  - **The runner** is `gate.py` (`factory verify`), the module the build and the steps already ask.
  - **The step** is the existing `factory:verify` block. `factory:tiers` folds into it, and no block is added.
  - **Running side by side** uses the splitter (`ci/shards.py`), the adapters (`ci/suites.py`) and `[at_once] local` with `atonce.run`.
  - **The record** lives in 891's CI memory (`control.update_memory`), under its lock.
  - **The content** is read with `outputs.snapshot`.
  - **A call's inputs** extend `callflow`'s push-down, the way `on_fail` and `when` already reach the called steps.
  - **The build's check** is its existing after action, reading the step's input as any action does (`$FACTORY_IN_*`).
  - **This repo's own build inputs** are a patch flow, the way any project changes a shipped step.
  - **Open runs at deploy** keep working through `RETIRED_KEYS` (accepted, ignored, warned).
  - **The faces** extend the Tests read, the flow page and the change preview's rows.
  - **New things, and why each is needed:**
    - `Tier.cost`: no fact said a tier spends money. A `$CI` guard and a step naming `evals` stood in for it.
    - `FlowView.placed_by`: the callers were only on the library's list, not on a project's flow page.
    - `sdlc.tier_asks`: "which steps run a tier" was read two ways (test-step inputs in one place, actions in another);
      it is now read once, by `sdlc check`, runenv, the Tests read and a draft's preview.
    - `atonce.held`: `atonce.run` and `atonce.slots` bound one process; every run place runs its own build check, so
      the machine's `[at_once] local` needs a slot shared across processes.
    - `RETIRED_BLOCKS`: `BLOCK_ALIASES` maps a block to a block; the retired `factory:tiers` also needs the input
      default (`cost: any`) that reproduces what it did, so an open run's step behaves as before.
    - `github.check_problems`: a tier's `check` and the CI job names in `[ci.checks]` and `[[ci.stages]]` are held to
      the workflows by `factory ci check`, as `suite_problems` holds a suite's.
  - **Moved, not added:** `cron_words` and the triggers' words go to `ui/fmt.py`, the one owner the flow page and the
    Tests read both use.
- principles.a-flow: Which tiers run, where and when comes only from steps and their inputs, the flow they sit in
  and its triggers. The build's check reads its step's input `tiers` (the shipped flows state `affected`), so what
  proves a build is a step input like any other, not text fixed in a block. The engine's special path for
  `run_from = "verify"` goes. `flow.py` then names no block and reads no tier: the step runs its command like any
  script step. Changing what a step runs goes through the flow's draft and "change it live".
- principles.generic: No tier name, path or schedule is in code or in a shipped flow:
  - The shipped evals step asks `affected` with `cost: paid` instead of naming `evals`.
  - `gate` is a name the factory declares for `[verify] commands`.
  - The adapters are the existing `ADAPTERS` registry, so another test runner is one more adapter.
  - A project with no `[[verify.tier]]` has the one tier `gate`, and `affected` runs it with no setting.
- principles.root-cause: The cause of the test waiting is that the agent chose which tests to run and the runner
  ran them one after another, with no memory of what had passed. Code now chooses (`select`), runs side by side
  (`parts`) and remembers (`identity`, `recorded`), for every caller, and the build skills stop telling the agent to
  prove its attempt by running tests by name. The duplicate declaration goes for the whole class: `[ci.suites]` is
  no longer read, not kept in step with the tiers by a check. In this repo the build's check stays the gate until its
  tiers are narrow enough that `affected` is no whole suite (CLAUDE.md), which an Open Question puts to the owner.
- principles.simple: Each part maps to an item of the ask or a criterion:
  - The words and cost are ask item 1, and the units in the tier are item 2.
  - The after action is item 3, and the record is item 5.
  - Call inputs, `placed_by` and the per-tier read are the ask's "Changed", "faces" and item 7.
  - Retiring `factory:tiers` and `run_from` removes code rather than adding it.
  - What was cut: no new store, no new block, no input schema on blocks, no reuse of a failed result.
- principles.prior-art: Bazel's action cache and Nx and Turborepo's `affected` and computation cache gave the result
  keyed by the content of its inputs, and `affected` as a filter. CircleCI and Buildkite timing splits are already
  in `shards.py`. GitHub reusable workflows and Argo templates gave a call's inputs with the callee's defaults.
  What was left from each is named in "Prior art".
- principles.scales: Tiers, steps, flows and callers are lists read from data. The Tiers table has one row per tier,
  and the "Run by" cell lists whatever steps there are. A hundred tiers are a hundred rows, and a new runner kind is
  an `ADAPTERS` entry. Many runs on one machine share `[at_once] local` slots, so test processes never grow with the
  run places.
- principles.a-setting: Each number has an owner and a reason:
  - **How many parts at once** is `[at_once] local`, the machine's existing setting, which defaults to its cores,
    held machine-wide by `atonce.held`.
  - **The CI shard budget and ceiling** move with their written reasons into the tier.
  - **Cost** is a tier's declared fact.
  - **The defaults `affected` and `free`** are the runner's (`DEFAULT_TIERS`, `DEFAULT_COST`), each declared once.
  - **No new number** is added.
- principles.one-owner: Each fact has one owner, and the duplicate copy is removed rather than checked against:
  - **A tier and its units:** `config._tiers` and `suites.parse`. `[ci.suites]` is removed.
  - **What runs:** `gate.select`; **who asks for it:** `sdlc.tier_asks`; **which tiers a landing runs in CI:** the
    tier's `check` (`sdlc.landed_in_ci`), held to the workflows by `factory ci check`.
  - **A flow's triggers in words:** `ui/fmt.py` `trigger_words`.
  - **What was tested:** `gate.identity`, and the record is the CI memory.
  - **Which flows place a flow:** the flows' own steps (`callflow.calls`).
  - **A tier's CI figures:** the CI port's runs (`Week.jobs`).
  - **The machine figures:** the record.
- principles.one-pattern: The Tiers table uses the Tests part's own parts: `table`, `Col`, `mark`, `empty`, `info`
  and `_not_read`. The placed-by line uses the page's `link` and its `note`. Nothing is drawn page-local.
- principles.decision-first: The Tests part keeps its lede first. Each tier's row leads with its name, then who runs
  it and its last result, with the figures after. The preview's rows say what a tier's move saves and risks, in
  figures, first.
- principles.no-magic-values: The design adds no number of its own:
  - **When a part ends** comes from its process ending.
  - **The count of parts** is derived: `min([at_once] local, units)`.
  - **The split** comes from measured unit times, or the splitter's median.
  - **The record's age** is the run log's retention setting.
  - **Reuse** follows the content's identity, never a time.
  - **Tests** drive time with the injected `now` and never sleep.
- principles.code-over-agent: The build's agent no longer chooses, runs or repeats the tests that prove its attempt.
  Code selects, splits, runs and records them, and the agent gets the failure's lines to judge and fix. The
  implement-feature and quick-change skills say so: the agent runs only the tests it writes, while it writes them,
  and a failure's rerun is the after action's. No agent step is added. The evals step is a script step.

## Constraints & Verification

- **Names:** `gate.asked`, `gate.line_asks`, `gate.select`, `gate.identity`, `gate.prove`, `gate.exit_code`,
  `gate.record`, `config.tiers`, `config.goes_with`, `suites.parse`, `sdlc.tier_asks`, `sdlc.landed_in_ci`,
  `sdlc.tier_problems`, `sdlc.unrun_tiers`, `sdlc.VERIFY`, `sdlc.RETIRED_BLOCKS`, `atonce.held`, `fmt.trigger_words`,
  `fmt.cron_words`, `github.check_problems`, `fulltests.TierRead`, `fulltests.runs_it`, `fulltests.moved`,
  `measure.of_check`. The step
  input names are `tiers` and `cost`. The record's file stays `tiers.md`.
- **Imports:** `gate.py` imports `ci.control`, `ci.shards`, `ci.suites` and `ui.fmt` (no `ci.github`, no `merge`); `sdlc.tier_asks` imports `gate` locally, as `tier_problems` does. `config.py`
  imports `ci.suites` (it already imports `ci.settings`, which imports `ci.suites`). `callflow.py` reads
  `sdlc.INPUT` through its local import.
- **Errors:**
  - A tier named that does not exist: `factory verify` exits 2 naming the tiers, and `sdlc check` and a draft refuse it.
  - A cost outside `free`, `paid` and `any`: exit 2, and `sdlc check` refuses it.
  - A suite whose units cannot be listed fails that tier with the adapter's message, and the others run on.
  - A part a signal from outside stopped: the step exits the signal's shell code (the world's) only when every failed
    part was stopped so; any other failure exits 1 (the change's).
  - Git cannot tell the content: nothing is reused and nothing is recorded as a pass. Git cannot tell the change:
    `affected` takes every tier asked for, and the record says so.
  - A `[ci.suites]` table left in a project: it loads, nothing reads it, and `check` warns where its keys go.
  - A flow naming `factory:tiers`: it runs as `factory:verify` with `cost: any` under its own inputs, and `check`
    warns with what to write.
  - A call giving an input no step states: refused, naming the input and the flow.
- **Never:**
  - The runner reads no step id, flow id or tier name of a project.
  - No reuse of a failed result.
  - Never sleep in a test.
  - Never run a whole suite on the machine by what a flow gives the step: the shipped inputs are `affected` (the
    build), `affected`+`paid` (evals), `gate` (doctor and a merge's check), and `test-suite` runs only by hand. A
    project whose tier is a whole suite gives its builds `gate` in its own patch, as this repo does (held by
    `tests/test_suite_rule.py`).
  - Never record a pass outside a flow run.
  - Never read `[ci.suites]` beside the tiers.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `Words.test_each_form_reads_as_it_says` | `tests/test_verify_gate.py` | unit | `asked("")`, `all`, `affected`, `a b`, `a affected`, `a,b`: every, names, affected as declared |
| 2 | `Select.test_affected_takes_the_touched_tiers_and_the_gate` | `tests/test_verify_gate.py` | unit | A fixture project with three tiers (a, b, c) and a gate: a change to a's path selects gate and a |
| 3 | `Select.test_an_undeclared_path_takes_every_tier_and_docs_only_takes_none` | `tests/test_verify_gate.py` | unit | `[merge] docs_only = ["docs/**"]`: a docs change selects nothing; a path no tier declares selects all |
| 4 | `Select.test_a_paid_tier_runs_only_when_paid_is_asked` | `tests/test_verify_gate.py` | unit | `free` leaves it out, `paid` takes only it, `any` takes all |
| 5 | `Select.test_names_with_affected_take_those_the_change_touches` | `tests/test_verify_gate.py` | unit | `b affected` with a change to a's path: nothing |
| 6 | `Identity.test_the_same_content_is_the_same_key_and_a_docs_change_is_too` | `tests/test_verify_gate.py` | integration | A git repo in a temp dir: the key stays across a docs-only edit, changes with a tier path's edit, with the declaration, and with an undeclared path's edit |
| 7 | `Run.test_the_parts_run_side_by_side_and_each_output_is_kept` | `tests/test_verify_gate.py` | unit | `prove` with `width=3` over a tier of five units hands `atonce.run` three parts and width 3 (`atonce.run`'s concurrency is its own tested contract), and each part's whole output is a file in the folder |
| 8 | `Run.test_a_second_run_on_the_same_content_runs_nothing_for_that_tier` | `tests/test_verify_gate.py` | integration | In a flow run (`FACTORY_RUN` set), run twice: the second's record says "passed before on the same content", and the command's marker file was written once. A pass under `affected` is not reused by an `all` ask; a tier that said it ran nothing records no pass |
| 8a | `Run.test_by_hand_the_record_is_read_and_never_written` | `tests/test_verify_gate.py` | integration | `FACTORY_RUN` unset: a recorded pass is reused and said; a fresh pass leaves the CI memory as it was |
| 9 | `Run.test_a_failure_is_run_again_and_its_lines_lead` | `tests/test_verify_gate.py` | integration | A failing tier: exit 1; `tiers.md` names the part, its log and its failure lines; run again it runs again |
| 9a | `Exit.test_the_steps_exit_says_whose_failure_it_was` | `tests/test_verify_gate.py` | unit | `exit_code`: a part's exit 3 → 1; every failed part a signal stopped (code -9) → 137; one stopped and one failed 3 → 1; a test's own exit 130 beside a 3 → 1; a broken tier → 1 |
| 9b | `Run.test_a_suite_that_cannot_be_listed_fails_its_tier_and_the_others_run_on` | `tests/test_verify_gate.py` | integration | A unit tier whose listing fails beside a commands tier: the first fails with the adapter's words, the second runs and its pass is recorded, the first's is not |
| 9c | `Run.test_when_git_cannot_tell_nothing_is_reused_or_recorded_and_affected_takes_every_tier` | `tests/test_verify_gate.py` | integration | `outputs.snapshot` and `lenses.diff` faked at their boundary to say nothing: no pass read or written, `affected` runs every tier asked for, and `tiers.md` says git could not tell |
| 10 | `Run.test_the_step_keeps_its_record_and_reads_its_inputs` | `tests/test_verify_gate.py` | integration | `--step` with `FACTORY_IN_TIERS=b`, `FACTORY_IN_COST=free`, `FACTORY_OUT`: `tiers.md` and each log in it; `line_asks` reads `--step` from a step's inputs and flags over them |
| 11 | `Run.test_a_typed_result_not_written_fails_and_ran_nothing_excuses_it` | `tests/test_verify_gate.py` | integration | Kept from today's tier tests, moved to the runner |
| 12 | `Run.test_an_unknown_tier_or_cost_is_refused` | `tests/test_verify_gate.py` | unit | Exit 2 with the tiers named |
| 12a | `Run.test_parts_hold_the_machines_slots` | `tests/test_verify_gate.py` | unit | `run_part` takes a slot of `atonce.held(SLOTS, local)` for its whole run (a fake `held` records enter and exit around the command) |
| 13 | `Run.test_the_record_keeps_runs_and_unit_times_and_forgets_past_the_retention` | `tests/test_verify_gate.py` | unit | `remember` with an injected `now`: older entries gone |
| 14 | `Shipped.test_the_build_steps_run_their_input_after_and_merge_runs_the_gate` | `tests/test_verify_gate.py` | unit | implement-feature, quick-change, and quick change's own `build` after list: `factory verify --step`; the shipped build and revise-merge steps state `tiers: affected`; resolve-merge: `--tiers gate` |
| 15 | `AdapterContract` (each adapter) | `tests/test_ci_suites.py` | integration | Runs in the given env (a marker variable seen by the test), writes to the given sink, lists the same units twice |
| 16 | `Parse.test_a_tiers_unit_keys_hold_the_suite_rules` | `tests/test_ci_suites.py` | unit | The old `_suites` cases, on `suites.parse` and `config.load`; a tier's `top = "src"` reaches `Suite.top`; a `[ci.suites]` table loads, is read by nothing, and its warning names `[[verify.tier]]` |
| 17 | `Shard.test_ci_shard_reads_the_tier_and_its_setup` | `tests/test_ci_suites.py` | integration | `factory ci shard setup|count|run` on a tier with units |
| 18 | `Calls.test_a_calls_inputs_reach_the_steps_that_state_them` | `tests/test_callflow.py` | unit | `test-suite`-like child with `tiers: all`; a call with `tiers: affected` gives it; the child run alone keeps `all` |
| 19 | `Calls.test_an_input_no_step_states_is_refused_and_a_from_names_the_callers_step` | `tests/test_callflow.py` | unit | The refusal's words; an input stated by a test step and an agent step is refused naming both; `{"from": "plan", ...}` becomes the caller's prefixed id |
| 20 | `Calls.test_inputs_pass_through_a_call_in_a_call` | `tests/test_callflow.py` | unit | Outer → middle → inner, the input reaches inner's step |
| 21 | `Tiers.test_a_step_naming_a_tier_not_declared_is_refused_and_a_draft_too` | `tests/test_sdlc.py` | unit | `check` and `live_problems`, for a test step's input and for a build step's `tiers` read by its after action; a cost `cheap` is refused |
| 22 | `Tiers.test_a_tier_no_flow_runs_is_warned` | `tests/test_sdlc.py` | unit | A fixture with tier c asked by nobody is warned; a tier only a build's after action asks for is not; a free tier with no `check` is not counted as run by the landing |
| 23 | `Tiers.test_a_retired_block_runs_as_its_replacement_and_says_what_to_write` | `tests/test_sdlc.py` | unit | A flow with `factory:tiers` naming a paid tier: it plans as `factory:verify` with `cost: any`, and `check` warns with what to write |
| 24 | `Tiers.test_run_from_is_not_a_block_key` | `tests/test_sdlc.py` | unit | A block with `run_from` is refused as an unknown key |
| 25 | `SuiteFlows` cases | `tests/test_suite_flows.py` | unit | Test steps found by role (`tests/shipped.py`); the shipped evals steps ask `affected` `paid`; every shipped step's `tiers` words, after `gate.asked`, name no tier but `gate`; a fixture flow placing `test-suite` with `tiers: affected` runs that |
| 26 | `flow` cases that named `factory:tiers` / `run_from` | `tests/test_flow.py` | unit | `changed_since_tests` by role `verify` |
| 26a | `CalledTests.test_a_callers_inputs_reach_the_called_test_step_through_the_engine` | `tests/test_flow.py` | integration | A `make_project` fixture with tiers a and b and a flow that places a `test-suite`-like flow with `inputs: {"tiers": "b"}`: its step, run through `flow` (not `gate.main`), keeps a `tiers.md` where b ran and a is "not asked for" |
| 26b | `OpenRuns.test_a_run_whose_worktree_predates_the_change_goes_on` | `tests/test_flow.py` | integration | A run whose worktree has `[ci.suites]` and a project flow with a `factory:tiers` step goes on at its next step: the config loads, the step runs as `factory:verify` |
| 27 | `TierReads.test_each_tier_with_who_runs_it_and_its_triggers` | `tests/test_ci_fulltests.py` | unit | Fixture flows: a delivery flow's build (its after action, by its step's `tiers`), a scheduled flow with a test step, a flow placing `test-suite` with inputs, a landing with a free tier that has a `check` and one that has none; each `RunsIt` with its words and trigger in words; the flows not read give `runs_it` None |
| 27a | `TierReads.test_the_figures_on_this_machine_worked_by_hand` | `tests/test_ci_fulltests.py` | unit | Fixture `TierRun`s: one before `week.since`, one failure, an even count: runs, failed, median and last computed in the test; `units` reads "unittest in engine/tests" |
| 28 | `TierReads.test_moving_a_tier_gives_its_rows` | `tests/test_ci_fulltests.py` | unit | Two projects differing by one step's `tiers`: one row dropped, one added, each named by flow and step names, each cell naming the tier, with the figures of its place worked from fixture counts (a CI step's CI figures, a machine step's machine figures); dropping a tier from its last step says no flow runs it; no reading says "its figures not read" |
| 29 | `TierReads.test_shown_picks_the_action_and_says_the_value` | `tests/test_ci_fulltests.py` | unit | `ci.*` → ci-settings; `landing.*`, `verify.tier` → settings-set; `verify.tier` reads "gate, a, b (paid)"; re-runs reads "once", "fixed" |
| 30 | `OfCheck.test_a_tiers_ci_figures_worked_by_hand` | `tests/test_ci_measure.py` | unit | Three fixture runs, jobs `Engine / shard (1..2)` and one other job: runs 3, failed 1, clock median and minutes as computed in the test; a fourth run with a job that has no times makes the minutes None, never 0 |
| 30a | `OfCheck.test_flaky_of_takes_only_its_jobs_reruns` | `tests/test_ci_measure.py` | unit | A re-run of another job is left out; one named `<workflow> / <job>` of its job is taken |
| 30b | `Checks.test_a_tiers_check_that_names_no_job_is_named` | `tests/test_ci.py` | unit | `check_problems`: a tier's `check` that matches no job of the full-tests workflows, and one no `[ci.checks]` or `[[ci.stages]]` pattern takes |
| 31 | `View.test_a_tiers_shards_are_found_by_its_check` | `tests/test_ci.py` | unit | `suite_runs` over a tier with a suite |
| 32 | `RunEnvTest.test_a_test_step_and_a_verify_action_name_their_tier_commands` | `tests/test_doctor.py` | unit | The fixture project's flows; a tier command not on PATH is a preflight problem |
| 33 | `TestsPart.test_the_tiers_sub_part_in_each_case` | `engine/tests/test_ci_desk.py` | unit | Read (its lead line), CI not read, the flows not read ("not read" in Run by, never "No flow runs it"), a tier no flow runs (its mark), a paid tier (its note), no tests declared (a gate with no commands and no tier) |
| 34 | `FlowPage.test_a_placed_flow_names_and_links_its_callers` and `Draft.test_moving_a_tier_shows_its_rows` | `engine/tests/test_flow_desk.py` | unit | `placed_by` drawn; the preview's rows |
| 35 | `TheFullTestsHaveEveryFace` | `engine/tests/test_every_face.py` | unit | `verify.tier` on the Tests read names `settings-set`; `api.perform(READS["tests"])` returns the sample's tiers |
| 36 | `Held.test_no_more_than_n_slots_across_processes` | `tests/test_at_once.py` | integration | Three child processes each take `held("t", 2)` and write a marker, and wait on a file the test writes: two markers appear, the third only after one holder ends (events, a stated bound that fails red) |
| 37 | `Fmt.test_triggers_and_crons_in_words` | `tests/test_design_system.py` | unit | `trigger_words` of manual, a daily schedule, an event, none; `cron_words` as before |
| 38 | `RunEnvTest` guard case | `tests/test_suite_rule.py` | unit | `guard.full_suite`'s list is `gate.may_run(cfg, ALL, ANY)` with the deprecation check; this repository's build steps select no tier but `gate` for a change to `plugins/factory/sfactory/flow.py` (a self-check, in `SELF_CHECKS`) |
| 39 | `Isolation` case | `tests/test_isolation.py` | unit | `gate.TOLD` equals the names `told(env, tier, every, folder)` sets for a named tier and for `all` |
| 40 | `Evals` cases | `tests/test_evals.py` | unit | The evals tier is `cost = "paid"`, its command has no `$CI` guard, and its paths select it |
| 41 | `ConflictCatchesUp` sync case | `tests/test_script_outcomes.py` | unit | The `sync` step's after action is `factory verify --tiers gate` |

Fixtures to reuse: `make_project` in `tests/test_flow.py` for the fixture projects with three tiers; `tests/shipped.py`
for what the factory ships. The git-repo
helpers `tests/test_verify_gate.py` already uses. `tests/isolation.py`, which clears `TOLD`, with
`FACTORY_ENGINE_STATE` pointed at a temp dir so the CI memory is the test's own. `samples.ci_tests()` for the
faces. The run fixtures in `tests/fixtures/ci/` for `of_check`.

## Looks

```toml
[[look]]
id = "ci-tiers"
page = "/sample/ci"
widths = [1280, 390]
schemes = ["light", "dark"]

[[look]]
id = "flow-placed-by"
page = "/sample/flow"
widths = [1280, 390]
schemes = ["light", "dark"]
```

The CI sample's Tests read holds three tiers: one with units run here and in CI, one paid, and one no flow runs. The
flow sample is placed by two flows.

## Implementation Checklist

1. Modify `plugins/factory/sfactory/ci/suites.py`: `Suite` without `check` and `setup`; `KEYS`, `KIND_KEYS`, `_inside`, `parse`; the adapters' `env` and `sink`; `plan_for` passes `env`.
2. Modify `plugins/factory/sfactory/config.py`: `GATE`, `FREE`, `PAID`, `TIER_KEYS`, the new `Tier` and `_tiers`, `tiers`, `docs_only`, `covers`, `goes_with`, `tiers_for`; `RETIRED_KEYS` without `verify.tier.top`, with `ci.suites`, and the `verify.tier.affected` text reworded; `WRITABLE_FACTS["verify.tier"]` labelled "Test tiers", kind `settings`.
3. Modify `plugins/factory/sfactory/ci/settings.py`: remove `suites` and its parser.
4. Modify `plugins/factory/sfactory/ci/write.py`: stop carrying `[ci.suites]` across a rewrite.
5. Modify `plugins/factory/sfactory/ci/cli.py`: `shard_command` reads the tier.
6. Modify `plugins/factory/sfactory/ci/view.py`: `suite_runs` over the tiers with a suite and a `check`.
7. Modify `plugins/factory/sfactory/ci/github.py`: `suite_problems` and `suite_files` over the tiers; `check_problems` in `factory ci check`; `render_suite`'s words; then regenerate `.github/workflows/factory-ci-suite.yml` with `factory ci init`.
8. Modify `.factory.toml`: the four tiers as shown, the `[verify]` comment; remove `[ci.suites.engine]`.
9. Modify `plugins/factory/sfactory/atonce.py`: `held(name, n)`, the machine-wide slot.
10. Modify `plugins/factory/sfactory/ui/fmt.py`: `cron_words` (moved) and `trigger_words`.
11. Modify `plugins/factory/sfactory/gate.py`: the whole module as shown.
12. Modify `plugins/factory/sfactory/guard.py`: `full_suite` lists `gate.may_run(cfg, gate.ALL, gate.ANY)`.
13. Modify `plugins/factory/sfactory/sdlc.py`: `VERIFY`, `RETIRED_BLOCKS` resolved where `BLOCK_ALIASES` are and warned, `tier_asks`, `landed_in_ci`, `tier_problems`, `unrun_tiers`; their place in `live_problems` and `check`; remove `run_from` from `BLOCK_KEYS`, `Block`, `load_block`, `check` and `step_face`.
14. Modify `plugins/factory/sfactory/flow.py`: `_entry`'s script branch with `role`; `_execute` without the gate's path; `step_commands` and `changed_since_tests` as shown; remove `asked_tiers`, `every_tier`, `named_tiers` and `_actions`' `whole`.
15. Modify `plugins/factory/sfactory/runenv.py`: `flow_commands` as shown.
16. Modify `plugins/factory/sfactory/callflow.py`: `CALL_KEYS` with `inputs`; the inputs block in `_call`, with the refusal of takers of different roles.
17. Modify `plugins/factory/sdlc/blocks/verify.toml` as shown, and delete `plugins/factory/sdlc/blocks/tiers.toml`.
18. Modify `plugins/factory/sdlc/blocks/implement-feature.toml`, `plugins/factory/sdlc/blocks/quick-change.toml` and `plugins/factory/sdlc/blocks/resolve-merge.toml`: their after actions and comments.
19. Modify `plugins/factory/sdlc/catalog.toml`: the `verify` role's words.
20. Modify `plugins/factory/sdlc/flows/feature-delivery.json`, `plugins/factory/sdlc/flows/quick-change.json` (its `build` step's own `after` list too), `plugins/factory/sdlc/flows/doctor.json` and `plugins/factory/sdlc/flows/test-suite.json` as shown.
21. Create `.factory/processes/feature-delivery.json` and `.factory/processes/quick-change.json`: this repo's builds ask `tiers: gate`.
22. Modify `plugins/factory/skills/implement-feature/SKILL.md` and `plugins/factory/skills/quick-change/SKILL.md`: the agent runs only the tests it writes; the after action proves the attempt and reruns a failure.
23. Modify `plugins/factory/sfactory/ci/measure.py`: `Week.jobs`, `TierCi`, `mine`, `of_check`, `flaky_of`.
24. Modify `plugins/factory/sfactory/ci/fulltests.py`: `RunsIt`, `Here`, `TierRead`, `runs_it`, `here_of`, `tier_reads`, `Tests.tiers`, `read`, `summary`, `text`, the `verify.tier` setting, `CHANGED_BY`, `HOME_WORDS`, `shown`, `moved`, `_figures`.
25. Modify `engine/engine/ops.py`: `FlowView.placed_by` and its reading; `preview_change` and `draft_preview` add `moved`'s rows.
26. Modify `engine/engine/api.py`: the `tests` read's words.
27. Modify `engine/engine/desk/pages.py`: `flow_body`'s placed-by line; `trigger_words` over `fmt.trigger_words`; `cron_words` from `plugins/factory/sfactory/ui/fmt.py`.
28. Modify `engine/engine/desk/flows_pages.py`: `cron_words` from `plugins/factory/sfactory/ui/fmt.py`.
29. Modify `engine/engine/desk/ci_pages.py`: `TIERS_INFO`, `tiers_lead`, `tiers_table`, and their place in `tests_part`.
30. Modify `engine/engine/desk/samples.py`: three tiers in the CI sample's Tests read; two callers on the flow sample.
31. Modify `docs/factory-toml.md`, `docs/factory-sdlc.md`, `docs/factory-ci.md` and `docs/designs/test-sharding.md` as the Files table says.
32. Create `tests/test_at_once.py`, and modify `tests/test_verify_gate.py`, `tests/test_ci_suites.py`, `tests/test_callflow.py`, `tests/test_sdlc.py`, `tests/test_suite_flows.py`, `tests/test_flow.py`, `tests/test_ci_fulltests.py`, `tests/test_ci_measure.py`, `tests/test_ci.py`, `tests/test_doctor.py`, `tests/test_isolation.py`, `tests/test_script_outcomes.py`, `tests/test_evals.py`, `tests/test_design_system.py`, `tests/test_suite_rule.py` and `tests/test_no_own_settings.py` as the Testing Approach says.
33. Modify `engine/tests/test_ci_desk.py`, `engine/tests/test_flow_desk.py` and `engine/tests/test_every_face.py` as the Testing Approach says.
34. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [ ] `config.Tier` holds `cost`, `check`, `setup` and `suite`, a tier's `top` is read, and `[ci.suites]` loads, is read by nothing and is warned of with where its keys went; `factory ci shard` reads a tier (tests 16, 17).
- [ ] `gate.select` takes `all`, `affected`, names and names with `affected`, and a cost; a docs-only change selects nothing; a path no tier declares selects every tier (tests 1–5).
- [ ] `factory verify` runs a tier's units in parts side by side, at most `[at_once] local` at once and within the machine's shared slots, and keeps each part's whole output (tests 7, 12a, 36).
- [ ] A tier that passed is not run again on the same content asked the same way: `gate.identity` is the declaration, where, whether `all` was asked, and the blobs of the files it goes with, kept in the CI memory's `tiers` section inside a flow run only; a failure runs again, and a tier that ran nothing records no pass (tests 6, 8, 8a, 9, 13).
- [ ] The step's exit is 1 for the change's failure and a signal's shell code only when every failed part was stopped from outside; a tier that cannot be listed fails alone; when git cannot tell, nothing is reused or recorded (tests 9a, 9b, 9c).
- [ ] `factory:verify` ("Run the tests") runs `factory verify --step` with the inputs `tiers` and `cost` and keeps `tiers.md`, also when a caller's inputs reach it through the engine; `factory:tiers` runs as `factory:verify` with `cost: any` and is warned of with what to write; `run_from` is not a block key (tests 10, 23, 24, 26a).
- [ ] `flow.py` holds no path of its own for the gate: `asked_tiers`, `every_tier`, `named_tiers` are gone, and `changed_since_tests` finds test steps by role `verify` (test 26).
- [ ] The build blocks' after action is `factory verify --step`, reading the build step's input `tiers`, which the shipped build steps state as `affected`; a merge's is `--tiers gate`; this repository's builds ask `gate` (tests 14, 38).
- [ ] The shipped evals steps ask `{"tiers": "affected", "cost": "paid"}` and no shipped step names a tier but `gate` (test 25).
- [ ] A `factory:flow` step's `inputs` reach every step of the called flow that states them, through nested calls; an input no step states, or one stated by steps of different kinds, is refused (tests 18–20).
- [ ] `factory sdlc check` refuses a step, or an action, asking for an undeclared tier or an unknown cost (and a draft that does), and warns of a tier no flow runs, counting a build's after action and a landing only for a tier whose `check` names its CI job (tests 21, 22).
- [ ] `factory ci check` names a tier's `check` that matches no job (test 30b).
- [ ] An open run whose worktree predates the change goes on at its next step (test 26b).
- [ ] The Tests read (`fulltests.read`, API `tests`, `factory ci status`, the CI page) carries each tier: what it runs and the paths that take it, every step that runs it with its flow's triggers in words, its last result and figures on this machine, its CI runs, failures and job-minutes by its `check` (unknown, never 0, when not read), and its flaky re-runs (tests 27, 27a, 29, 30, 30a, 35, 37).
- [ ] The CI page's Tests part shows the Tiers lead line and table at desk and phone width and reads in both themes, with a tier no flow runs marked in words and a paid tier noted in words (look:ci-tiers).
- [ ] A flow's page names the flows that place it, each a link, at desk and phone width and in both themes (look:flow-placed-by).
- [ ] A flow change that moves a tier between steps previews, per tier, the step by its names and the tier's runs, failures and minutes this week in the place that step runs it, and says when no flow runs the tier after it (tests 28, 34).

## Open Questions

- [ ] Split into sub-tasks? Recommended: no new task for Part 1. Build this file's checklist as this run, and file
  Part 2 ([design-part-2.md](design-part-2.md)) as a sub-task blocked by this one when the design is approved, as
  task 900 followed 891. Each part works on its own: Part 1 changes no CI trigger, and Part 2 needs Part 1's
  declaration and runner.
- [ ] Keep the name "tier" (`[[verify.tier]]`, the input `tiers`) where the ask says "group"? Recommended: keep it.
  Every project already declares `[[verify.tier]]` and the evals steps already pass `tiers`, so a rename would change
  every project's settings and flows for no behaviour. The faces say "tier", with "The project's tests in groups" in
  the Tiers part's info.
- [ ] Build's tests as its after action or as a step after it (ask item 3)? Recommended: the after action, reading the
  build step's input `tiers`. A failure goes back to the same session with its output, the attempt is not done until
  it passes, no route has to be declared, and the input is moved in a draft like any step's. A flow that wants a
  separate test step places `test-suite` with its inputs.
- [ ] Reuse a failed result on the same content? Recommended: no. Only a pass is reused, because a failure's cause
  may be the world (a port, a missing tool). When the same failure comes back, the engine's once-per-cause rule asks
  the person.
- [ ] This repo's `tools` tier covers `**` and its `engine` tier every `plugins/factory/**` change, so `affected`
  would run a whole suite on the machine after every build, which CLAUDE.md forbids ("never run a whole suite on the
  machine"). Recommended: in this change, this repo's own patches of feature-delivery and quick change give its build
  steps `tiers: gate` (today's `--no-tiers`), held by a self-check, while the shipped flows give `affected`. Then
  either narrow this repo's tiers so that `affected` takes no whole suite (split `tests/` into tiers by the paths each
  part tests), or change the CLAUDE.md rule to let a flow's build run `affected` on the machine, side by side and once
  per content; either one then drops the patch. The owner chooses which, because the rule is theirs.
- [ ] This repo's `[merge] docs_only` is empty, because its tests read the docs. So here, a round that changed only
  documents still runs the gate. Recommended: leave it empty. The docs-only rule is the project's setting, and the
  fixture project proves the behaviour.
- [ ] Doctor's gate step ran every tier on the machine. Recommended: `tiers: gate`, the quick checks. The whole suite
  belongs to CI and the quality department's nightly (Part 2).
- [ ] How long does `factory:tiers` keep running as `factory:verify`? Recommended: one release, as `BLOCK_ALIASES`
  keep a renamed block, then a flow that names it is refused with the same words. Open runs have moved to the new
  build by then.
