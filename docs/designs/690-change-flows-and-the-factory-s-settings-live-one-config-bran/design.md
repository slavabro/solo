# #690: Change flows and the factory's settings live: one config branch, one checked commit per change, one place to see each

**Design:** approved

## Description

Every change to how the factory works on a repo (a step's model, a route, a limit, the delivery gate) is a pull request
today, so one line costs hours of branch, approval, CI and lane, and a change to a shipped flow also waits for an engine
deploy. This moves *how the factory works on the repo* to a branch of its own, `factory/config`, and changes it there as
one typed change, checked by code in seconds, committed once (who, why, which run), live for every run that starts after
it and undone by one action. Runs already open keep the settings they started with until #695 makes them follow at their
next step. What describes the code stays on the default branch and changes by PR. One registry says where each key
lives, one reader answers "settings and flows at revision R", one writer commits, and every face reads and changes
through the one table.

## Files to Create/Modify

| # | File | Action | Description |
|---|---|---|---|
| 1 | `plugins/factory/sfactory/confighome.py` | Create | The registry of homes: each key's home (code or factory) and each home's label for people, the branch and file names, which paths the branch holds, and the check that a file holds only its own keys |
| 2 | `plugins/factory/sfactory/configbranch.py` | Create | The one writer and the history: a checked fast-forward commit on `factory/config` with its error classes, its log, which changes can still be undone, the inverse of a commit, `files` (the branch's files in a tree, as text, for the engine's `config-check`), and creating the branch (asking the forge for its ruleset) |
| 3 | `plugins/factory/sfactory/config.py` | Modify | `Revision` (the code commit and the config commit), the one reader `revision` / `load_at`, the one fetch of the pair `fetch`, `parse` reading two files; `governing`, `trusted`, `load_committed`, `governing_ref` and `load` read the pair, `load_ref` goes; `declared()` gains each key's home |
| 4 | `plugins/factory/sfactory/flow.py` | Modify | `at_ref`, `_extract`, `_pinned`, `pin_run`, `unpin_run` take the pair, and a moved project's flows come from the config tree alone; `commit_change`, the seam a factory-home change ends in; the flow edit publishers end in a commit (`publish_init` too, once the project has moved); its fetch fetches the pair |
| 5 | `plugins/factory/sfactory/settingskinds.py` | Modify | A kind's home is asked of `confighome` (from the settings it names or the files it writes); factory-home kinds write `<dir>/settings.toml`, are checked, and commit; code-home kinds still open a PR; each kind's commit title; the `revert` and `move` kinds |
| 6 | `plugins/factory/sfactory/sdlc.py` | Modify | `live_problems`: the check of a resolved flow set against the running build; `load` reads the overlaid folder; `factory sdlc check` reads the pair (the code with the config branch's head), names stray keys and stray branch files on the default branch, and reads `.factory.toml` alone when there is no branch |
| 7 | `plugins/factory/sfactory/cli.py` | Modify | The `settings-change` step commits and exits by the error's class; `factory config history`, `factory config revert`, `factory config move` as thin forms of the one table; `factory config` shows each key's home; its `trusted` reads go through the pair |
| 8 | `plugins/factory/sfactory/guard.py` | Modify | An agent step may never push, delete or write `factory/config`; the agent's sandbox is read through the pair |
| 9 | `plugins/factory/sfactory/engine.py` | Modify | `newer_reads` asks about the pair; `reads_change`, which asks the engine that serves the project, through the table's `config-check` read, whether its running build reads a change (None when no engine serves it) |
| 10 | `plugins/factory/sdlc/catalog.toml` | Modify | `settings.change` says a factory-home change commits live and a code-home change opens a PR (and takes the `revert` and `move` kinds); the new `flow.change` and `flow.add` actions on the `flow-apply` flow; `flow.attach`, `flow.detach`, `flow.configure` say they are live, not a PR |
| 11 | `plugins/factory/sdlc/blocks/settings-change.toml` | Modify | The step's words: commits or opens a PR by the kind's home; a refusal or a conflict is the change's failure, a git or network failure exits 75 |
| 12 | `plugins/factory/sdlc/blocks/flow-apply.toml` | Modify | `factory flows step`: an attach, a detach, an added flow, a flow's setting or a flow's ops as one checked commit on the config branch (a code-home key still a PR); the same exits as row 11 |
| 13 | `plugins/factory/sdlc/flows/settings-change.json` | Modify | The flow's description: live for the next run, no PR for a factory-home kind |
| 14 | `plugins/factory/sdlc/flows/flow-apply.json` | Modify | The one flow every flow edit runs (`flow.change`, `flow.add`, `flow.attach`, `flow.detach`, `flow.configure`): its description says it commits live |
| 15 | `engine/engine/api.py` | Modify | The `config-history` read; the `config-check` read, answered by the engine's own build; the `config-revert` action with its preview; `flow-change` and `draft-publish` start `flow.change`; `sdlc-init` starts `flow.add` for a moved project; each setting's read carries its home's label, its file drawn from `confighome`, and who, when and why; each action's words by home |
| 16 | `engine/engine/ops.py` | Modify | Its fifteen `at_ref(root, f"origin/{default}")` calls become `config.revision`; `publish_draft` and `flow-change` start the action; `add_flow` starts `flow.add` once the project has moved; `project_settings_preview`'s "nothing to change" names the file the setting's home says; the history read with each change's undo state; the `config-check` read; `reconcile` reads the flows through the pair |
| 17 | `engine/engine/settings_change.py` | Modify | `flow_change` beside `change`: starts `flow.change` and returns once the run is recorded |
| 18 | `engine/engine/desk/pages.py` | Modify | The words it owns, chosen by the change's home: `CONFIRM_TITLES`/`CONFIRM_LABELS`, `confirm_flow_change`, `draft_bar`, `draft_strip`, `flow_notice` (also the result notice of a settings change), `change_started`, `policy_form`'s note, the add-a-flow confirm and `setup_notice`; the undo confirm through `confirm_preview` |
| 19 | `engine/engine/desk/server.py` | Modify | Posts of the revert form and its confirm |
| 20 | `engine/engine/activities/flows.py` | Modify | `flow_start` and `flow_resume` fetch the pair (`config.fetch`) before pinning, and read through `config.revision` |
| 21 | `engine/engine/activities/repo.py` | Modify | Reads the pair through `config.revision` |
| 22 | `engine/engine/activities/support.py` | Modify | Reads the pair through `config.revision` |
| 23 | `engine/engine/feedkinds.py` | Modify | Reads the pair; a push to `factory/config` is a change the feed reads, and it starts the project's schedules reconcile |
| 24 | `engine/engine/production.py` | Modify | Reads the pair through `config.revision` |
| 25 | `engine/engine/schedules.py` | Modify | `fetch_default` fetches the pair; the schedules are made from the flows read through the pair |
| 26 | `engine/engine/steps.py` | Modify | Reads the pair through `config.revision` |
| 27 | `engine/engine/support/adapters.py` | Modify | Reads the pair through `config.revision` |
| 28 | `engine/engine/support/cli.py` | Modify | Reads the pair through `config.revision` |
| 29 | `engine/engine/support/service.py` | Modify | Reads the pair through `config.revision` |
| 30 | `plugins/factory/sfactory/brief.py` | Modify | Reads the pair through `config.revision` |
| 31 | `plugins/factory/sfactory/ci/control.py` | Modify | Reads the pair through `config.revision` |
| 32 | `plugins/factory/sfactory/designscope.py` | Modify | Reads the pair through `config.revision` |
| 33 | `plugins/factory/sfactory/dispatch_steps.py` | Modify | Reads the pair through `config.revision` |
| 34 | `plugins/factory/sfactory/lenses.py` | Modify | Reads the pair through `config.revision` |
| 35 | `plugins/factory/sfactory/runner.py` | Modify | Reads the pair (the agent's sandbox among it) through `config.revision`; its fetch fetches the pair |
| 36 | `plugins/factory/sfactory/tasks/cli.py` | Modify | Reads the pair through `config.revision` |
| 37 | `plugins/factory/sfactory/tasks/steps.py` | Modify | Reads the pair through `config.revision` |
| 38 | `.github/workflows/ci.yml` | Modify | Fetches `factory/config` when it exists, before any step reads `.factory.toml` (a moved checkout is refused without it), and runs `factory sdlc check`, which reads the pair: this repo gets the check the same way as any project. Departs from the plan: the suite workflow `ci/github.py` writes (and `.github/workflows/factory-ci-suite.yml`) fetches it too, in every job (`FETCH_CONFIG`), since each job's `ci` command loads the checkout (build 6, review 5) |
| 39 | `docs/BACKLOG.md` | Modify | D-11 and D-14 amended (floors stay on the default branch; flows and factory settings live on `factory/config`); folds in #361 |
| 40 | `docs/factory-toml.md` | Modify | Every key names its home; the one-time move; a refusal names the home |
| 41 | `docs/factory-sdlc.md` | Modify | A settings change and a flow change are commits; history and revert; new runs read the change, open runs follow with #695 |
| 42 | `tests/test_confighome.py` | Create | The registry: every key has a home, the reference matches the registry, wrong-home refusals word for word, the split sections |
| 43 | `tests/test_configbranch.py` | Create | The writer's contract: check, floors, fast-forward, a forced conflict, a push refused for another reason, run-keyed retry, history, undo state, revert |
| 44 | `tests/test_config_fence.py` | Create | An agent step cannot write the config |
| 45 | `tests/test_settings_kinds.py` | Modify | Kinds by home, the `revert` kind, the `move` kind run twice |
| 46 | `tests/test_flow_pin.py` | Modify | The pair pinned, kept and let go; a change pushed from a second clone is seen after the fetch |
| 47 | `engine/tests/test_every_face.py` | Modify | Each key's home and file are shown by its read and its action as the registry says; a key with no home fails; `factory config revert` and `move` are forms of the table |
| 48 | `engine/tests/test_api.py` | Modify | The history read, who set each setting, and the revert action |
| 49 | `engine/tests/test_flows_desk.py` | Modify | Reads through the one reader; the flow confirm, draft and notice words by home |
| 50 | `engine/tests/test_support.py` | Modify | Reads through the one reader |
| 51 | `engine/tests/test_config_live.py` | Create | End to end on the scenarios harness: a change pushed from a second clone is live for the next run, a revert the same way, a refused change and a conflict end failed with their words, a schedule change is reconciled |
| 52 | `plugins/factory/sfactory/merge/lane.py` | Modify | Before a candidate lands, its code is checked with the config branch's head at that moment: a code change that would break the live config does not land, in every project |
| 53 | `plugins/factory/sfactory/gh.py` | Modify | The ruleset of a branch: read it, and make it when it is missing (check, then act); a forge without rulesets says so |
| 54 | `plugins/factory/sfactory/flowsteps.py` | Modify | `factory flows step` ends an attach, a detach, a flow's setting and a flow's ops in `flow.commit_change` (a code-home key in `publish_change`) |
| 55 | `engine/engine/actions.py` | Modify | `act_flow_projects`: its words and result say the flow change is live, naming the commit, not a PR |
| 56 | `engine/engine/discuss.py` | Modify | Reads `merge`, `review` and `practices` through the pair |
| 57 | `plugins/factory/sfactory/machine/plan.py` | Modify | Reads `machine` through the pair. For a moved project it reads the branch's settings file on GitHub (`remote_settings`): GitHub's 404 on the branch is the lost branch (`confighome.lost(forge=...)`), a branch with no file holds no settings, any other failure is GitHub's own error (build 6, review 5) |
| 58 | `plugins/factory/sfactory/cost.py` | Modify | Reads `cost` through the pair |
| 59 | `plugins/factory/sfactory/branches/tidy.py` | Modify | Reads `branches` through the pair |
| 60 | `plugins/factory/sfactory/agentprobe.py` | Modify | Reads the pair through `config.revision` |
| 61 | `plugins/factory/sfactory/sources.py` | Modify | Reads the pair through `config.revision` |
| 62 | `tests/test_sdlc.py` | Modify | `factory sdlc check` on a pair: a code tree missing a block the branch's flow names is refused, a matching pair passes, no branch reads one file, a stray branch file is named |
| 63 | `tests/test_lane.py` | Modify | A candidate that would break the live config does not land, naming the block and the flow |
| 64 | `tests/test_gh.py` | Modify | The ruleset is made once: a second ask finds it and makes none |
| 65 | `tests/test_flowlib.py` | Modify | An attach, a detach and a flow's setting each commit on the branch; a code-home setting opens a PR |
| 66 | `engine/tests/test_feeds.py` | Modify | A push to `factory/config` is read and starts the project's schedules reconcile |
| 67 | `engine/tests/test_desk.py` | Modify | The history's pages and empty states, the undo preview, a row that cannot be undone with its reason, the result notice, the settings forms by section and home (a split section as two forms), the words by home on the Settings, Tasks settings, practice and add-a-flow pages |
| 68 | `engine/engine/desk/samples.py` | Modify | The `project-settings` sample feeds `settings_pages.settings_page` a moved project's view: the pair, the history (a few changes, one that cannot be undone, with its reason), each form's home label, `[sdlc]` drawn as two forms, a refusal's result notice; the `flow` sample's draft bar says the change is live; the `confirm-settings` sample (the Tasks settings, a factory-home file) carries the live words; new samples `confirm-revert`, `confirm-flow-live` and `project-settings-unmoved`. The look server serves samples only (`/sample/<page>`), so a look names them |
| 69 | `engine/engine/desk/settings_pages.py` | Modify | The Settings tab: the history section (paged, empty states, blocked rows), forms by section and home (a section that splits is one form per home, each headed by its label, with its home's words), `SETTINGS_INFO` and the lede worded by home, the pair in place of the one ref |
| 70 | `engine/engine/desk/backlog_pages.py` | Modify | The Tasks settings (`tasks.toml`, factory-home): `confirm_settings` and the page's notes worded by home ("Change it live?", not "Open the PR") |
| 71 | `engine/engine/desk/review_pages.py` | Modify | `PRACTICE_INFO` worded by home (practices are factory-home: live, not a PR) |
| 72 | `engine/tests/test_desk_samples.py` | Modify | `KEYS` gains `project-settings`, `confirm-revert`, `confirm-flow-live`, `project-settings-unmoved`; the samples hold what the looks need |

Rows 12 and 14 were the new `flow-change` block and flow; the architect lens found that `flow-apply` already edits
flows (`flow.attach`, `flow.detach`, `flow.configure`), so one flow with one block now serves every flow edit, and the
new files are not made.

The files holding the project's rules among these: `.github/workflows/ci.yml` (it grants the CI job a fetch of one more
branch) and the catalog, blocks and flows of the factory's own SDLC (rows 10 to 14: they grant the new action and change
what the two flows' steps do). The build changes no `.factory.toml` and no `.factory/` of any project: the one-time move
is a run of the `move` kind, started after this lands.

## Scope

```toml
blocked_by = []
```

#695 and #697 are blocked by this task; they carry the link, this one has none.

## Technical Design

### The split, key by key

The rule: *does the code need it to be built, tested, run or shipped?* Confirmed against `config.declared()`; the
decisions beyond the ask's table are marked **new**.

| Home | Sections and keys (as `config.declared()` names them) |
|---|---|
| `code` (default branch, PR) | `repo.*`, `verify.*`, `worktree.*`, `ci.*`, `look.*`, `os.*`, `commits.*`, `specs.*`, `files.*`, `sdlc.dir`, `sdlc.skills_dirs` (the folder is found before anything is read from it), `deploy.record`, `deploy.services`, `deploy.environments.*.health` (**new**: `services` names what the code ships) |
| `factory` (branch, live) | `tasks.*`, `dispatch.*`, `limits.*`, `landing.*`, `merge.*`, `review.*`, `support.*`, `upgrade.*`, `efficiency.*`, `sdlc.*` but the two above, `agent.*` and `agent.sandbox.*`, `report.*`, `logs.*`, `branches.*`, `practices.*`, `org.*`, `cost.*`, `departments.*` (**new**: who owns which flows is how the factory works here), `budgets`, `lens`, every other `deploy.*` key (gate and soak per environment, order, places), `machine.*` (**new**: roles name hosts, not what the code needs) |

Files on the branch: `<dir>/settings.toml` (the factory column, the same section names as `.factory.toml`),
`<dir>/processes/`, `<dir>/guidance/`, `<dir>/actions.toml`, `<dir>/tasks.toml`, `<dir>/practices/` (a project's
addenda and waivers). Staying with the code: `<dir>/blocks/` (blocks that run scripts), `<dir>/templates/`, the skills.

People read the two homes by one label each, owned by `confighome.LABELS`: "with the code: by PR" and "live: config
branch". Every face, the loader's and the writer's refusals and `factory config` use these labels, never `code` or
`factory`.

### One owner of homes

`confighome.py` owns the table (section default, refined by a path where one section splits) and the branch's paths.
Everything else asks it: the loader refuses a key outside its home, the writer chooses its seam by it, a settings kind's
home is the home of the settings or files it writes, `declared()` carries it, the faces show it and draw each setting's
file from it, and a test holds the docs reference to it. No list of keys or homes is kept anywhere else.

### One reader

```
Revision(code="origin/main", config="origin/factory/config" | "")
config.fetch(root, branch="")             the one fetch: the default branch and the config branch together
config.revision(root, branch="", run="")  the run's pinned pair, else both heads as last fetched
config.load_at(root, rev) -> Config       code keys from .factory.toml at rev.code, factory keys from
                                          <dir>/settings.toml at rev.config
flow.at_ref(root, rev) -> Project         the code tree, with the branch's paths taken from the config tree alone
```

`config.config == ""` is the probe "this project has not moved": every key is read from `.factory.toml` and every flow
from the code tree, as today. (Built differently from the first design: a code commit that says `[repo] config =
"factory/config"`, which the move's PR writes, has moved; with no config commit found, `revision` and `load_at` refuse,
naming the restoring push, rather than read `.factory.toml` alone.) Once the branch exists the factory column and every `FACTORY_PATHS` entry come from it
alone: a factory key still in `.factory.toml`, or a flow, guidance or task file still on the default branch, is ignored
and named by `factory sdlc check` (the way `RETIRED_KEYS` is), so every moment of the move reads one value. A key in the
wrong *branch file* is refused by the loader and names its home.

**The readers that exist read the pair.** `config.py` already has readers besides `load_ref`; each now reads both
files, so no factory key falls back to its default after the move:

- `governing`, `governing_ref`, `trusted` and `load_committed` derive a `Revision` (the run's pin, else both heads) and
  read through `load_at`. `governing_ref` returns the `Revision`. Their callers (the agent's sandbox in `guard.py` and
  `runner.py`; the gate, lenses and practices in `cli.py` and `engine/engine/discuss.py`; `machine/plan.py`, `cost.py`,
  `branches/tidy.py`, `flowsteps.py`, `agentprobe.py`, `sources.py`) change only where they pass a ref string.
- `load_ref` goes: `load_at` replaces it, and its callers move.
- `load(folder)` on a checkout reads `<dir>/settings.toml` in the folder when it is there (an overlaid tree, the
  writer's tree), else the factory column at `origin/factory/config` as last fetched (a person's session, `factory
  config`), else `.factory.toml` alone (not moved).

**The fetch.** `config.fetch` fetches the default branch and, when the remote has it, `factory/config`, in the fetch
every reader already makes: `flow_start` and `flow_resume` before pinning, `schedules.fetch_default`, `runner.py`'s and
`flow.py`'s fetches. A change pushed from any machine is seen by the next run that starts, because that run's start
fetches; the feed's read of the push (row 23) is what tells the engine's schedules.

### One writer

```
face (check, preview) -> action settings.change | flow.change -> flow run -> script step (the only writer)
   1. ask the remote for factory/config and fetch it; take its head H (the remote unreachable: Transient)
   2. H already holds this run's Factory-Change key: return that commit
   3. prune a leftover worktree; a worktree at H, the code commit's files laid beside it (never staged)
   4. apply the kind's change (settings kinds) or flow.apply and its Ops (a flow)
   5. refuse a path outside the branch's paths (confighome.FACTORY_PATHS)
   6. check: the kind's own validation, sdlc.live_problems on the resolved view, and (in a session) the engine's build
   7. commit (who, why, run, kind, names changed as trailers), push as a fast-forward
   8. a failed push: fetch again; the key is there -> return it; the head moved -> Conflict; a ref the remote
      rejected (`--porcelain` status `!`) -> Refused, git's words; else Transient
```

| Outcome | Class | The step's exit | What the person reads |
|---|---|---|---|
| Committed (or found already committed under the run's key) | none | 0 | the commit's title and sha |
| The check refused it, a path outside the branch, nothing to change, the branch missing | `ConfigBranchError` | 1, the change's failure | each problem named (an exit to a missing step names the step) |
| Another change landed first | `Conflict` | 1, the change's failure | "another change landed first, so this one did not: read the branch again and repeat it" |
| The remote refused the push for another reason (a ruleset, a permission) | `Refused` | 1, the change's failure | git's reason |
| The remote could not be asked or fetched, or the push failed on the transport with the head unmoved | `Transient` | 75, the world's (`causes.TEMPFAIL`) | the step's one rerun repeats it, which the run key makes safe |

A retry under the same run key finds its commit by the `Factory-Change` trailer, before it starts and again after a
failed push, so a step tried twice (one after the other or both at once) commits once and never reads its own landing
as a conflict. A cancel kills the step's process group: the push is its one effect, so a cancel leaves the whole commit
pushed or nothing, and the next try prunes the worktree it left. Revert is the same writer: kind `revert` takes a
commit and writes back what it changed, refusing, naming the path, when a later change touched it.

**Which build checks.** The step runs where the flow runs (`runs_in` engine or session). On the engine, the running
build is the engine's own. In a session (the run's executor is not the engine) the step's process is the session's
plugin, so the check also asks the engine itself: `engine.reads_change` calls the table's `config-check` read (project,
the code commit, the changed branch files as text), which the engine answers with its own build by laying those files
over its checkout of the code commit and running `load_at`, `at_ref` and `live_problems` there. The step refuses, with
the engine's words and "deploy the engine first", when that build cannot read the change. When no engine serves the
project, the session's build is the only one that runs, and its own check is the check. `newer_reads` is not asked: it
runs the deploy source's code, not the running build.

**Agent steps and judgment.** No agent step is added or changed: the change is typed fields or ops from a form, the
check is code, the commit is code. The Desk's draft-to-ops path stays a person's.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where a key's home lives | `confighome.py`, a longest-path table; no list elsewhere | One owner; a section that splits (`deploy`, `sdlc`) is refined by path, not duplicated |
| A kind's home | Asked of `confighome`: the homes of the settings its fields name, or of the files the kind writes (the paths its allowed-paths guard already names) | No kind records a home of its own beside the registry |
| Reader signature | `Revision` pair, not a string | The code commit and the config commit move on their own; a pin must hold both, and #695 repins only the second |
| Pins | `refs/factory/flows/<run>` (code, as today) and `refs/factory/config-pins/<run>` | Git refs cannot nest under a ref of the same name; two namespaces keep today's pin untouched |
| Not yet moved | `config == ""` reads one file and one tree | The code commit's `[repo] config` marker says whether the project has moved (a fact of the commit, not of this clone); the branch existing is the probe only while the marker is absent; every project passes through the move once |
| Stray factory key or branch file on the default branch after the move | Ignored, named by `sdlc check` | Reuses the `RETIRED_KEYS` pattern; the copy-then-remove move is safe between its two commits, and a later PR cannot give a flow a second home |
| A form mixing homes | The Settings tab draws a section that splits (`sdlc`, `deploy`) as one form per home, so a form never mixes; a form posted with both is refused, naming both homes by their labels | One change is one commit; a PR and a commit cannot be one change |
| One flow for flow edits | `flow.change`, `flow.add`, `flow.attach`, `flow.detach`, `flow.configure` all run `flow-apply`, whose one step commits | Two flows editing flows would be two writers; an added flow merged on the default branch after the move would be a stray nobody reads |
| Revert | A kind of `settings.change` that inverts one commit; the move itself is not reverted | "The same action, applied to an earlier revision"; refuses on a later touch instead of guessing a merge; undoing the move would empty the branch every reader reads |
| Who set it, when and why | Commit trailers `Factory-By`, `Factory-Why`, `Factory-Run`, `Factory-Change`, `Factory-Kind`, `Factory-Settings`, read by the history read; a revert carries the settings of the change it undoes, the move names every key it carried | The log is the one record; no second table to keep true |
| The history's size | Read whole; the Desk pages it with the existing list paging | `principles.no-magic-values`: no count of commits in code |
| The ruleset | `deletion` and `non_fast_forward` on `factory/config`, asked of the forge (`gh.py`) when the branch is made, check then act | The ask's "guarded by a ruleset"; the forge provider is the one code that talks to GitHub (engineering rules §3); who may push waits for #444 (Open Questions) |
| Agent fence | `guard.py` rules: a push naming the branch or a `HEAD` push from it, and the commands that start a config change (`factory sdlc set\|init --pr`, `factory config revert\|move`); plus the branch's worktree living outside every agent folder | The guard already owns "what an agent may push"; `factory/*` pushes are allowed today, so the config branch needs its own refusal |
| A code change that would break the live config | Checked in the merge lane against the config head at landing, and by `factory sdlc check` in every project's checks | The lane lands what it tested, for every project; CI alone would miss a branch that moves after the run, and would hold only this repo |
| Mixed-in kinds | `template` stays code (the code ships it); `practice` is factory | Follows the rule above |

**Prior art.** Argo CD and Flux keep desired state in a Git repo apart from the application's source and apply it live,
history and rollback being the log (taken: the separate config branch, revert as a commit; left: the pull-based
reconciler, since the engine reads the commit at each run's start). GitHub's own rulesets and Terraform Cloud's
run-per-change with a plan check before apply (taken: check then apply, a conflict as a rejected push; left: a human
approval, which decision 2 removes). LaunchDarkly and feature-flag stores record who changed a flag and why on each
change (taken: the trailers).

### Code Examples

```python
# plugins/factory/sfactory/confighome.py
"""Where each setting lives, the one owner of the answer. `code`: what the code needs to be built, tested, run or
shipped; it sits in `.factory.toml` on the default branch and changes by a PR judged with the code. `factory`: how the
factory works on this repo; it sits in `<dir>/settings.toml` on the branch `factory/config` and changes live
(docs/factory-toml.md)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

CODE = "code"
FACTORY = "factory"
LABELS = {CODE: "with the code: by PR", FACTORY: "live: config branch"}  # what every face shows for a home
HOLDS = {CODE: "what the code needs", FACTORY: "how the factory works here"}
BRANCH = "factory/config"
SETTINGS_FILE = "settings.toml"
CODE_FILE = ".factory.toml"
# What the branch holds under the SDLC folder; nothing else is ever staged on it. Blocks, templates and skills are
# code and stay with the default branch.
FACTORY_PATHS = ("processes", "guidance", "practices", "actions.toml", "tasks.toml", SETTINGS_FILE)

SECTION_HOMES = {
    **{s: CODE for s in ("repo", "verify", "worktree", "ci", "look", "os", "commits", "specs", "files")},
    **{s: FACTORY for s in ("tasks", "dispatch", "limits", "landing", "merge", "review", "support", "upgrade",
                            "efficiency", "sdlc", "agent", "report", "logs", "branches", "practices", "org", "cost",
                            "departments", "budgets", "lens", "deploy", "machine")},
}
# A section that splits: the longest matching path wins; `*` stands for any one name.
PATH_HOMES = {
    ("sdlc", "dir"): CODE,
    ("sdlc", "skills_dirs"): CODE,
    ("deploy", "record"): CODE,
    ("deploy", "services"): CODE,
    ("deploy", "environments", "*", "health"): CODE,
}


def home(path: tuple[str, ...]) -> str | None:
    """The home of the setting at `path` (`("limits", "window")`), or None when no section by that name is declared."""
    best: tuple[int, str] | None = None
    for pattern, where in PATH_HOMES.items():
        if len(pattern) <= len(path) and all(p in ("*", q) for p, q in zip(pattern, path)):
            if best is None or len(pattern) > best[0]:
                best = (len(pattern), where)
    if best is not None:
        return best[1]
    return SECTION_HOMES.get(path[0]) if path else None


def path_home(rel: str, folder: str) -> str:
    """The home of a file by its path from the repo's root: the branch's paths under `folder` are the factory's."""
    owned = [f"{folder}/{p}" for p in FACTORY_PATHS]
    return FACTORY if any(rel == o or rel.startswith(o + "/") for o in owned) else CODE


def _refined(path: tuple[str, ...]) -> bool:
    """Whether some deeper path of the table at `path` has a home of its own (so the table is read key by key)."""
    return any(len(p) > len(path) and all(a in ("*", b) for a, b in zip(p, path)) for p in PATH_HOMES)


def leaves(raw: dict[str, Any], prefix: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], Any]]:
    """Each setting a parsed file sets, as its path: a table is one setting unless a path inside it has another home."""
    for key, value in raw.items():
        path = (*prefix, key)
        if isinstance(value, dict) and _refined(path):
            yield from leaves(value, path)
        else:
            yield path, value


def misplaced(raw: dict[str, Any], where: str) -> list[tuple[str, str]]:
    """(setting, its home) for each setting `raw` (a file held at `where`) sets that belongs to the other home."""
    return [(".".join(p), home(p) or "") for p, _ in leaves(raw) if home(p) not in (None, where)]


def file_of(where: str, folder: str) -> str:
    """The file a home's settings sit in, as a person finds it."""
    return CODE_FILE if where == CODE else f"{folder}/{SETTINGS_FILE} on {BRANCH}"


def refusal(name: str, belongs: str, folder: str) -> str:
    """The words for a setting found in the other home's file: where it is, what that file holds, where it belongs."""
    found = FACTORY if belongs == CODE else CODE
    how = "changes by a PR to the default branch" if belongs == CODE else "changes live"
    return (f"{name} is in {file_of(found, folder)}, which holds {HOLDS[found]}; it is {HOLDS[belongs]}, "
            f"so it belongs in {file_of(belongs, folder)} and {how}")


def merged(code: dict[str, Any], factory: dict[str, Any]) -> dict[str, Any]:
    """The two files as one table of settings: their homes are disjoint, so a table both sit in joins."""
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in code.items()}
    for key, value in factory.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merged(out[key], value)
        else:
            out[key] = value
    return out
```

For `verify.commands` in `.factory/settings.toml` the loader says: "verify.commands is in .factory/settings.toml on
factory/config, which holds how the factory works here; it is what the code needs, so it belongs in .factory.toml and
changes by a PR to the default branch".

```python
# plugins/factory/sfactory/configbranch.py
"""The one writer of the branch `factory/config`, and its history. A change is applied in a worktree at the branch's
head, checked, committed and pushed as a fast-forward; a push the remote rejects because the branch moved means another
change landed first. Only a flow's script step calls `commit` (a face starts the action, an agent step may not:
guard.py)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import confighome

TRAILERS = ("Factory-By", "Factory-Why", "Factory-Run", "Factory-Change", "Factory-Kind", "Factory-Settings")
REMOTE_REF = f"refs/remotes/origin/{confighome.BRANCH}"


class ConfigBranchError(Exception):
    """A change that did not land and will not by trying again: the reason in words (the step exits 1)."""


class Conflict(ConfigBranchError):
    """Another change landed first: nothing of this one did."""


class Refused(ConfigBranchError):
    """The remote refused the push for a reason of its own (a ruleset, a permission): git's words."""


class Transient(Exception):
    """The remote could not be asked or fetched: the step exits 75 (causes.TEMPFAIL) and its one rerun is safe."""


@dataclass(frozen=True)
class Entry:
    sha: str
    when: str  # ISO 8601
    title: str
    who: str
    why: str
    run: str
    change: str
    kind: str
    settings: tuple[str, ...]
    paths: tuple[str, ...]


def _git(args: list[str], cwd: Path, error: type[Exception] = ConfigBranchError) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        lines = (done.stderr or done.stdout).strip().splitlines()
        raise error(f"git {args[0]} failed: {lines[-1] if lines else f'exit {done.returncode}'}")
    return done.stdout.strip()


def _local_head(root: Path) -> str:
    found = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{REMOTE_REF}^{{commit}}"], cwd=root,
                           capture_output=True, text=True)
    return found.stdout.strip() if found.returncode == 0 else ""


def head(root: Path) -> str:
    """The branch's head as the remote has it now; "" when the remote has no such branch. Transient when the remote
    cannot be asked: a writer never falls back to the last fetch."""
    asked = subprocess.run(["git", "ls-remote", "--exit-code", "origin", f"refs/heads/{confighome.BRANCH}"], cwd=root,
                           capture_output=True, text=True)
    if asked.returncode == 2:  # source: git-ls-remote(1), --exit-code: "exit with status 2 when no matching refs"
        return ""
    if asked.returncode:
        raise Transient(f"could not ask origin for {confighome.BRANCH}: {asked.stderr.strip()}")
    _git(["fetch", "--quiet", "origin", f"+refs/heads/{confighome.BRANCH}:{REMOTE_REF}"], root, Transient)
    return _local_head(root)


def _landed(root: Path, tip: str, key: str) -> dict[str, str] | None:
    """The commit this run's change already made, found by its key on the branch at `tip`."""
    found = _git(["log", "-1", "--format=%H", f"--grep=^Factory-Change: {key}$", tip], root)
    return {"sha": found, "branch": confighome.BRANCH, "title": _git(["log", "-1", "--format=%s", found], root)} \
        if found else None


def _message(title: str, body: str, trailers: dict[str, str]) -> str:
    lines = "\n".join(f"{k}: {v}" for k, v in trailers.items() if v)
    return f"{title}\n\n{body}\n\n{lines}\n"


def commit(root: Path, folder: str, sha_of_code: str, change: Callable[[Path], tuple[list[str], str, str]],
           check: Callable[[Path], list[str]], *, key: str, kind: str, who: str, why: str,
           settings: tuple[str, ...] = ()) -> dict[str, str]:
    """`change(tree) -> (paths it may touch, title, body)` applied on the branch's head, then
    `check(tree) -> problems`, then committed and pushed. {sha, branch, title}. ConfigBranchError (Conflict, Refused)
    says why it did not land; Transient when the remote could not be reached or the push failed on the transport. Safe to run again under the same `key`,
    one try after another or two at once."""
    tip = head(root)
    if not tip:
        raise ConfigBranchError(f"{root.name} has no {confighome.BRANCH} branch: the settings change of kind `move` "
                                f"makes it")
    if landed := _landed(root, tip, key):
        return landed
    subprocess.run(["git", "worktree", "prune"], cwd=root, capture_output=True)  # a cancelled try's leftover
    scratch = Path(tempfile.mkdtemp(prefix="factory-config-")).resolve()
    tree = scratch / "tree"
    _git(["worktree", "add", "--quiet", "--detach", str(tree), tip], root)
    try:
        _lay_code(root, sha_of_code, tree, folder)
        allowed, title, body = change(tree)
        outside = [p for p in allowed if confighome.path_home(p, folder) != confighome.FACTORY]
        if outside:
            raise ConfigBranchError(f"the change touched {', '.join(sorted(outside))}: not on {confighome.BRANCH}")
        if problems := check(tree):
            raise ConfigBranchError("refused: " + "; ".join(problems))
        _git(["add", "--all", "--", *allowed], tree)
        if not _git(["diff", "--cached", "--name-only"], tree):
            raise ConfigBranchError("nothing to change: the branch already says that")
        trailers = {"Factory-By": who, "Factory-Why": why, "Factory-Run": key.split("/")[0], "Factory-Change": key,
                    "Factory-Kind": kind, "Factory-Settings": ",".join(settings)}
        _git(["commit", "--quiet", "-m", _message(title, body, trailers)], tree)
        pushed = subprocess.run(["git", "push", "--porcelain", "origin", f"HEAD:refs/heads/{confighome.BRANCH}"],
                                cwd=tree, capture_output=True, text=True)
        if pushed.returncode == 0:
            return {"sha": _git(["rev-parse", "HEAD"], tree), "branch": confighome.BRANCH, "title": title}
        now = head(root)  # Transient when the remote cannot be asked: the rerun finds the key or tries again
        if landed := _landed(root, now, key):
            return landed  # another try of this step landed it
        if now != tip:
            raise Conflict("another change landed first, so this one did not: read the branch again and repeat it")
        rejected = [ln for ln in pushed.stdout.splitlines() if ln.startswith("!")]  # source: git-push(1), --porcelain
        lines = pushed.stderr.strip().splitlines()
        said = lines[-1] if lines else f"exit {pushed.returncode}"
        if rejected:
            raise Refused(f"the remote refused the push: {rejected[0].split(chr(9))[-1]} ({said})")
        raise Transient(f"the push did not reach origin: {said}")  # the transport, not the remote's say
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=root, capture_output=True)
        shutil.rmtree(scratch, ignore_errors=True)


def _lay_code(root: Path, sha: str, tree: Path, folder: str) -> None:
    """The code commit's files that are not the branch's, laid beside it (never staged), so the resolved flows can be
    loaded and checked in one folder."""
    listed = _git(["ls-tree", "-r", "--name-only", sha], root).splitlines()
    wanted = [p for p in listed if confighome.path_home(p, folder) == confighome.CODE
              and (p == confighome.CODE_FILE or p.startswith(f"{folder}/"))]
    if wanted:
        archive = subprocess.run(["git", "archive", "--format=tar", sha, "--", *wanted], cwd=root, capture_output=True)
        subprocess.run(["tar", "-x", "-C", str(tree)], input=archive.stdout, check=True)


def log(root: Path) -> list[Entry]:
    """Every change on the branch as last fetched, newest first: who, why, which run, its kind, the settings it
    changed and the files it touched. A read: it never fetches and never fails for a missing branch."""
    tip = _local_head(root)
    if not tip:
        return []
    sep, end = "\x1f", "\x1e"
    fmt = sep.join(["%H", "%cI", "%s"] + [f"%(trailers:key={t},valueonly,separator=%x2C)" for t in TRAILERS]) + end
    out = _git(["log", f"--format={fmt}", "--name-only", "--no-renames", tip], root)
    entries = []
    for block in out.split(end):
        head_line, _, names = block.strip("\n").partition("\n")
        parts = head_line.split(sep)
        if len(parts) < 3 + len(TRAILERS):
            continue
        sha, when, title, who, why, run, change, kind, settings = (p.strip() for p in parts[:9])
        entries.append(Entry(sha, when, title, who, why, run, change, kind,
                             tuple(s for s in settings.split(",") if s), tuple(n for n in names.splitlines() if n)))
    return entries


def blocked_by(entries: list[Entry]) -> dict[str, Entry]:
    """For each change whose revert the writer would refuse, the nearest later change that touched one of its files
    (the one to undo first); the move maps to itself. A face shows the reason instead of a button."""
    out: dict[str, Entry] = {}
    seen: dict[str, Entry] = {}  # path -> the nearest later change that wrote it
    for e in entries:  # newest first
        if e.kind == "move":
            out[e.sha] = e
        elif later := next((seen[p] for p in e.paths if p in seen), None):
            out[e.sha] = later
        for p in e.paths:
            seen[p] = e
    return out


def last_set(entries: list[Entry]) -> dict[str, Entry]:
    """Each setting's newest change: who set it, when and why. A setting no change names is absent, never ""."""
    out: dict[str, Entry] = {}
    for e in entries:  # newest first
        for s in e.settings:
            out.setdefault(s, e)
    return out


def inverse(root: Path, folder: str, sha: str) -> Callable[[Path], tuple[list[str], str, str]]:
    """The change that writes back what commit `sha` changed. Refuses, naming the path, one a later change touched.
    The revert kind commits it with the reverted entry's settings, so who set each one reads the revert."""
    def change(tree: Path) -> tuple[list[str], str, str]:
        paths = _git(["diff-tree", "--no-commit-id", "--name-only", "-r", sha], root).splitlines()
        for path in paths:
            after = subprocess.run(["git", "show", f"{sha}:{path}"], cwd=root, capture_output=True, text=True)
            now = (tree / path).read_text() if (tree / path).is_file() else None
            if now != (after.stdout if after.returncode == 0 else None):
                raise ConfigBranchError(f"{path} changed after {sha[:12]}: revert the later change first")
            before = subprocess.run(["git", "show", f"{sha}^:{path}"], cwd=root, capture_output=True, text=True)
            if before.returncode == 0:
                (tree / path).parent.mkdir(parents=True, exist_ok=True)
                (tree / path).write_text(before.stdout)
            else:
                (tree / path).unlink()
        title = _git(["log", "-1", "--format=%s", sha], root)
        return paths, f"undo: {title}", f"Reverts {sha}."
    return change
```

`configbranch.ensure(root, forge, files)` makes the branch for the move, check then act: when the remote has the branch
(`head` is not empty) it pushes nothing, and when the forge's `ruleset(BRANCH)` (in `gh.py`) already finds one with the
fixed name it makes none, so a move tried again after a partial run ends with one branch and one ruleset. A forge
without rulesets says so; the branch is then guarded by the writer (never a force push) and the guard (no agent push),
and `factory config` shows it as unguarded.

```python
# plugins/factory/sfactory/config.py  (additions; `load_ref` goes, `load_at` replaces it)
PIN_CONFIG = "refs/factory/config-pins"  # one ref per open flow run: the config commit its settings and flows were read at


@dataclass(frozen=True)
class Revision:
    """What a run's rules are read at: the code's commit and the config branch's. `config` is empty when the project has
    not moved to a config branch, and every setting is then read from `.factory.toml`."""
    code: str
    config: str


def pinned_revision(root: Path, run_id: str) -> Revision | None:
    """The pair a run is pinned to in the repo at `root`; None when the run has no pin there."""
    code = pinned(root, run_id)
    if not code:
        return None
    found = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{PIN_CONFIG}/{run_id}^{{commit}}"], cwd=root,
                           capture_output=True, text=True)
    return Revision(code, found.stdout.strip() if found.returncode == 0 else "")


def revision(root: Path, branch: str = "", run: str = "") -> Revision:
    """The one answer to "at what revision are this project's settings and flows read": the run's pinned pair, else the
    default branch and the config branch as last fetched (`fetch`)."""
    if pair := pinned_revision(root, run or os.environ.get(FLOW_RUN, "")):
        return pair
    ref = f"origin/{confighome.BRANCH}"
    moved = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd=root,
                           capture_output=True).returncode == 0
    return Revision(f"origin/{branch or default_branch(root.resolve())}", ref if moved else "")


def settings_text_at(root: Path, ref: str, folder: str) -> str | None:
    """`<dir>/settings.toml` as committed at the config commit `ref`; "" when the branch has none yet, None when `ref` is empty."""
    if not ref:
        return None
    shown = subprocess.run(["git", "show", f"{ref}:{folder}/{confighome.SETTINGS_FILE}"], cwd=root,
                           capture_output=True, text=True)
    return shown.stdout if shown.returncode == 0 else ""


def load_at(root: Path, rev: Revision) -> Config:
    """The settings as committed at `rev`: code keys from `.factory.toml` at `rev.code`, factory keys from the config
    commit; a project that has not moved reads one file."""
    code = text_at(root, rev.code)
    folder = str(tomllib.loads(code or "").get("sdlc", {}).get("dir") or Sdlc().dir)
    return parse(root, code, Path(f"{rev.code}:{CONFIG_NAME}"), settings=settings_text_at(root, rev.config, folder))
```

```python
# plugins/factory/sfactory/config.py  (the head of `parse`, replacing the one in place; the rest reads `raw` as before)
def parse(root: Path, text: str | None, path: Path, project: str | None = None,
          settings: str | None = None) -> Config:
    """`project` is the repository's id, read from `root`'s origin when not given. `settings`: `<dir>/settings.toml`'s
    text when the project has a config branch (an empty text when the branch has no such file), else None: the
    factory's keys are then read from `text` too."""
    root = root.resolve()
    cfg = Config(root=root, project=project or identity.of(root))
    if text is None and settings is None:
        return cfg
    given = tomllib.loads(text or "")
    if settings is not None:
        theirs = tomllib.loads(settings)
        folder = str(given.get("sdlc", {}).get("dir") or Sdlc().dir)
        for name, belongs in confighome.misplaced(theirs, confighome.FACTORY):
            raise ConfigError(confighome.refusal(name, belongs, folder))
        strays = {n for n, _ in confighome.misplaced(given, confighome.CODE)}
        given = confighome.merged(_without(given, strays), theirs)
        cfg.strays = tuple(sorted(strays))  # named by `factory sdlc check`: delete them from .factory.toml
    raw = {section: {k: v for k, v in body.items() if f"{section}.{k}" not in RETIRED_KEYS} if isinstance(body, dict)
           else body for section, body in given.items()}  # a retired key is ignored; `factory sdlc check` names it
    _check(raw, path)
    # ... the rest of `parse` is unchanged, from `repo = raw.get("repo", {})`
```

```python
# plugins/factory/sfactory/flow.py  (the pin pair, replacing pin_run, unpin_run and _pinned)
def pin_run(root: Path, run_id: str, rev: config_mod.Revision) -> config_mod.Revision:
    """Pin a run to the pair `rev` is now (git is the store: no schema), so every step of it reads the flow, the config
    and the skills as they were when it started, whatever build runs the step. Returns the commits pinned."""
    def resolve(ref: str) -> str:
        found = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd=root,
                               capture_output=True, text=True)
        if found.returncode:
            raise FlowError(f"{ref} is not a commit in {root}")
        return found.stdout.strip()

    code = resolve(rev.code)
    config = resolve(rev.config) if rev.config else ""
    for namespace, sha in ((config_mod.PIN, code), (config_mod.PIN_CONFIG, config)):
        if not sha:
            continue
        done = subprocess.run(["git", "update-ref", f"{namespace}/{run_id}", sha], cwd=root, capture_output=True,
                              text=True)
        if done.returncode:
            raise FlowError(f"could not pin run {run_id}: {done.stderr.strip()}")
    return config_mod.Revision(code, config)


def unpin_run(root: Path, run_id: str) -> None:
    """The run has ended: its pins go (never an error: a pin already gone is the same end)."""
    if run_id:
        for namespace in (config_mod.PIN, config_mod.PIN_CONFIG):
            subprocess.run(["git", "update-ref", "-d", f"{namespace}/{run_id}"], cwd=root, capture_output=True, text=True)


def _pinned(root: Path) -> set[tuple[str, str]]:
    """The (code, config) pairs the repo's open flow runs are pinned to: the trees still wanted besides the newest."""
    def refs(namespace: str) -> dict[str, str]:
        try:
            out = subprocess.run(["git", "for-each-ref", "--format=%(refname) %(objectname)", namespace], cwd=root,
                                 capture_output=True, text=True)
        except OSError:  # the repo is gone: none of its runs is open
            return {}
        rows = (line.split() for line in out.stdout.splitlines()) if out.returncode == 0 else iter(())
        return {r[0].removeprefix(f"{namespace}/"): r[1] for r in rows if len(r) == 2}

    code, config = refs(config_mod.PIN), refs(config_mod.PIN_CONFIG)
    return {(sha, config.get(run, "")) for run, sha in code.items()}
```

`_extract` lays the trees for a pair: the code tree whole, then, when `config` is set, every `FACTORY_PATHS` entry of
the code tree removed and the config tree's laid in its place, so a flow left on (or added to) the default branch after
the move is never read.

```python
# plugins/factory/sfactory/flow.py  (beside publish_change: the seam a factory-home change ends in)
def commit_change(cfg: Config, change: Any, key: str, *, kind: str, who: str, why: str, executor: str,
                  settings: tuple[str, ...] = ()) -> dict[str, str]:
    """`change(tree) -> (paths it may touch, title, body)` as one checked commit on the config branch, under `key`
    (the run's id: a retried step commits once). The check is `sdlc.live_problems` on the folder the change wrote into,
    which holds the code's files beside the branch's (`config.load` reads its `<dir>/settings.toml`), and, when the
    run's executor is not the engine, the engine's own answer to `config-check` (none when no engine serves the
    project). {sha, branch, title}. Transient passes up: the step exits 75."""
    code = config_mod.revision(cfg.root).code

    def check(tree: Path) -> list[str]:
        problems = sdlc.live_problems(sdlc.load(config_mod.load(tree, cfg.project)))
        if not problems and executor != "engine":
            said = engine_mod.reads_change(cfg.project, code, configbranch.files(tree, cfg.sdlc.dir))
            if said:  # None: no engine serves the project; []: its build reads the change
                problems += [f"{p}: deploy the engine first" for p in said]
        return problems

    try:
        return configbranch.commit(cfg.root, cfg.sdlc.dir, code, change, check,
                                   key=key, kind=kind, who=who, why=why, settings=settings)
    except configbranch.ConfigBranchError as e:
        raise FlowError(str(e)) from None
```

```python
# plugins/factory/sfactory/settingskinds.py  (publish, replacing the one in place; Kind gains `writes`)
@dataclass(frozen=True)
class Kind:
    key: str  # "tasks", "ci", "deploy-policy", "template"
    prefix: str  # its branch prefix: "factory/tasks-settings", ...
    change: Callable[[Config, str, dict[str, str]], Change]  # (cfg, name, fields)
    title: Callable[[Config, str, dict[str, str]], str]  # its commit title: "limits.window 30 → 20"
    writes: Callable[[Config, str], tuple[str, ...]] = lambda cfg, name: ()  # a file kind's files, as its guard names
    # them; empty for a kind that sets settings by name (its fields)


def home_of(cfg: Config, found: Kind, name: str, fields: dict[str, str]) -> str:
    """Where the kind's change lands, asked of confighome alone: the homes of the settings its fields name, or of the
    files it writes. A form whose settings have two homes is refused naming both by their labels."""
    files = found.writes(cfg, name)
    homes = ({confighome.path_home(p, cfg.sdlc.dir) for p in files} if files
             else {confighome.home(tuple(n.split("."))) or confighome.FACTORY for n in fields})
    if len(homes) > 1:
        raise KindError("these settings live in two places, so they change one place at a time: " + ", ".join(
            f"{n} ({confighome.LABELS[confighome.home(tuple(n.split('.'))) or confighome.FACTORY]})"
            for n in sorted(fields)))
    return homes.pop() if homes else confighome.FACTORY


def publish(cfg: Config, kind: str, name: str, fields: dict[str, str], key: str, *, gh: str = "gh",
            who: str = "", why: str = "", executor: str = "") -> dict[str, str]:
    """The kind's change: a commit on the config branch when it describes how the factory works here (live for the
    next run), a PR off the default branch when it describes the code. {url or sha, branch, title}; KindError with
    the reason when it can't be made; configbranch.Transient passes up (the step exits 75)."""
    found = KINDS.get(kind)
    if found is None:
        raise KindError(f"no kind of settings {kind!r} (one of {', '.join(KINDS)})")
    try:
        change = found.change(cfg, name, dict(fields))
        if home_of(cfg, found, name, fields) == confighome.CODE:
            prefix = f"{found.prefix}-{name}" if name else found.prefix
            return flow_mod.publish_change(cfg, prefix, change, key, gh=gh)
        return flow_mod.commit_change(cfg, change, key, kind=kind, who=who, why=why, executor=executor,
                                      settings=tuple(sorted(fields)))
    except REFUSALS as e:
        raise KindError(str(e)) from None
```

Each kind's commit title is the history's "Change" column, drawn from `flow.change_words`: a setting reads
`limits.window: 30 → 20`, a flow change `feature-delivery · build: model opus → sonnet`, a revert `undo: <the title it
undoes>`, the move `move: 23 settings and the flows to factory/config`. The `revert` kind commits with kind `revert` and
the reverted entry's settings; the `move` kind with kind `move` and every key it carried.

```python
# plugins/factory/sfactory/guard.py  (rules(): one more entry, after the default-branch push rule)
def rules(default_branch: str) -> list[tuple[re.Pattern, str]]:
    b = re.escape(default_branch)
    c = re.escape(confighome.BRANCH)
    return [
        (re.compile(GH + r"api\b[^|;&]*(-X|--method)\s*['\"]?(POST|PUT|PATCH|DELETE)", re.I), "gh api is read-only in a factory run"),
        (re.compile(GH + r"api\b[^|;&]*/(merges?|pulls/\d+/merge)\b"), "merging is the repo's gate's job"),
        (re.compile(GH + r"api\s+graphql\b[^|;&]*(mutation|merge|automerge)", re.I), "gh api graphql is read-only in a factory run"),
        (re.compile(GH + r"(repo|secret|ruleset|variable|auth)\s"), "repo settings, secrets and auth are out of scope"),
        (re.compile(GIT + r"push\b[^|;&]*(\s--force\b|\s-f\b|\s--force-with-lease\b|\s--delete\b|\s-d\b|\s\+|\s--mirror\b|\s--all\b)"),
         "no force pushes, remote deletes or bulk pushes"),
        (re.compile(GIT + rf"push\b[^|;&]*(\s|:|/){b}(\s|$|[;&|])"), f"never push {default_branch}; open a PR"),
        (re.compile(GIT + rf"push\b[^|;&]*{c}(\s|$|[;&|])"),
         f"{confighome.BRANCH} changes by a settings or flow change run, never by an agent step"),
        (re.compile(GIT + r"push(\s+-u)?(\s+origin)?\s*($|[;&|])"), "push a named factory/* branch explicitly"),
        (re.compile(r"\bfind\b[^|;&]*\s-(exec|execdir|ok|okdir|delete)\b"), "find may only list files in a factory run"),
    ]
```

`guard.py` adds `from . import confighome, suite` to its imports. The `HEAD` push rule already refuses `git push origin
HEAD` from anything but a `factory/*` branch; `git push origin HEAD:factory/config` matches the new rule.

```toml
# plugins/factory/sdlc/blocks/flow-apply.toml  (replacing the one in place)
kind = "script"
name = "Commit the flow change"
does = "Checks the run's flow change (an attach, a detach, a flow's setting, or a flow and its ops) against the running build and commits it on the config branch: live for every run that starts after it, one commit that says who, why and which run. A setting the code needs opens a PR instead. A refusal or a conflict ends the step failed with its words; a git or network failure exits 75."
run = ["factory flows step"]
runs_in = ["session", "engine"]
checkout = false
```

```json
// plugins/factory/sdlc/flows/flow-apply.json  (replacing the one in place)
{
  "name": "Change a project's flows",
  "description": "The factory's one way a face changes a flow (attach, detach, a flow's setting, a step's model, a route, an added or removed step): one step that checks the change and commits it on the config branch. Every run that starts after it reads it; runs already open keep the flows they started with.",
  "department": "cos",
  "runs_in": ["engine", "session"],
  "parallel": true,
  "triggers": [{"manual": true}],
  "steps": [
    {"id": "apply", "block": "factory:flow-apply", "stage": "Apply", "description": "Check the change and commit it"}
  ]
}
```

```toml
# plugins/factory/sdlc/catalog.toml  (settings.change replacing the one in place; flow.change after it; the flow.attach,
# flow.detach and flow.configure `does` say "live on the config branch" in place of "as a PR you merge")
[actions."settings.change"]
name = "Change settings"
does = "changes one kind of the project's settings: a setting of how the factory works here is one checked commit on the config branch, read by every run that starts after it; a setting the code needs is a PR (`factory config` shows each setting's home)"
on = "project"
flow = "settings-change"
inputs = [
  { name = "kind", label = "Kind", type = "text", required = true, help = "the kind of settings (a kind it does not know is refused with the list); revert writes back one earlier change, move carries the project's settings and flows to the config branch" },
  { name = "name", label = "Name", type = "text", help = "the template's name, for a template override; the practice's, for its addendum; the commit, for a revert" },
  { name = "values", label = "Values", type = "long", help = "the fields, as a JSON object of text" },
]

[actions."flow.change"]
name = "Change a flow"
does = "changes one of the project's flows (a step's model or route, an added or removed step) as one checked commit on the config branch, read by every run that starts after it"
on = "project"
flow = "flow-apply"
inputs = [
  { name = "process", label = "Flow", type = "text", required = true, help = "the flow's id" },
  { name = "ops", label = "Changes", type = "long", required = true, help = "the changes, as a JSON list of ops (flow.op_to_dict)" },
]

[actions."flow.add"]
name = "Add a flow"
does = "adds a flow from the project's skills as one checked commit on the config branch, read by every run that starts after it"
on = "project"
flow = "flow-apply"
inputs = [
  { name = "process", label = "Flow", type = "text", required = true, help = "the new flow's id" },
  { name = "name", label = "Name", type = "text", required = true, help = "the flow's name" },
  { name = "steps", label = "Steps", type = "long", required = true, help = "its steps in order, as a JSON list of [skill, model]" },
]
```

`sdlc-init` (the Desk's "Add a flow", `ops.add_flow`) starts `flow.add` once the project has moved; the `flow-apply`
step lays `flow.init_flow` into the config tree and commits it. A project that has not moved keeps today's PR.

### Faces

The one table (`engine/api.py`) gains a read `config-history` (project) and an action `config-revert` (project,
commit), and every setting's read carries its home. The faces carry no logic: they read `configbranch.log`,
`configbranch.blocked_by`, `configbranch.last_set` and `confighome` through the table.

- **Each setting's read.** Adds its home's label (`confighome.LABELS`), its file drawn from `confighome.file_of` (the
  `settings=` names in `engine/api.py`, such as `.factory.toml:limits.*`, become the file the registry says, so no
  read names a file a second time), and, for a factory-home setting, who set it, when and why from `last_set`. A
  setting no change names reads "default"; one the move carried reads "carried over by the move, 27 Dec". A code-home
  setting carries no who, when or why: its history is the default branch's. Every action's description is worded by
  the home it writes.
- **The forms.** The Settings tab (`settings_pages.py`) keeps one form per section with its "Review changes…" button,
  and a section that splits (`[sdlc]`: `dir` and `skills_dirs` with the code, the rest live; `[deploy]`) is drawn as
  one form per home, each headed by its label, so no save mixes homes. A factory-home form's confirm asks "Change it
  live?", its button says "Change it live", and its note says the change is read by every run that starts after it; a
  code-home form keeps today's PR words ("Open a PR for this change?", "Open the PR") and stays changeable from the
  same form. Every word that promises a PR is chosen by the home it writes:
  - `pages.py`: `CONFIRM_TITLES` and `CONFIRM_LABELS` for `settings-set`, `production-settings` and `practice-set`;
    `confirm_flow_change` ("This opens one PR … once you merge it", "Open the PR", and the "Settings only" / "Changes
    what runs: reviewed as code" line, which goes); `draft_bar` and `draft_strip` ("Review and open the PR…",
    "reviewed as code"); `flow_notice` ("PR opened … once merged"); the draft note "you review them, one PR opens";
    `change_started` (live: "the change runs now; read by every run that starts after it", a PR only for a code-home
    change); `policy_form`'s note ("then opens a PR. It applies once the PR merges."); the add-a-flow confirm ("Add
    this flow live?", "Add it live") and `setup_notice` (names the commit).
  - `settings_pages.py`: `SETTINGS_INFO` ("Saved as one PR to the project's .factory.toml …") and the lede, which names
    the pair ("on origin/main and factory/config") in place of the one ref.
  - `ops.project_settings_preview`: "nothing to change" names the file the setting's home says.
  - `backlog_pages.py`: `confirm_settings` ("Open a PR for this change?", "Open the PR", "This opens one PR …") and the
    page's notes "opens as a PR" and "applies once merged" (`tasks.toml` is factory-home).
  - `review_pages.py`: `PRACTICE_INFO` ("Saved as one PR, which applies once you merge it").
  - `actions.py`: `act_flow_projects`' words.
- **The result.** After a person presses the button, the page shows the run while it runs, then a notice drawn from
  the run's recorded step result (the `flow_notice` part, reused for settings): on success the commit's title and sha
  with "read by every run that starts now"; on a refusal each problem in words; on a conflict "another change landed
  first: the form keeps your values, look at the change and send it again"; on "nothing to change" that the branch
  already says it. The form stays filled on any failure, and the notice links to the run. The CLI prints the same text
  and exits 0 when committed, 1 when refused or in conflict.
- **The history.** A table under the settings, newest first, paged by the existing list paging (`ui/listview.py` with
  `table_footer`): When, Change (the commit's title), Who and why, and an undo button that names the change ("Undo
  limits.window: 30 → 20"). The commit, its files and the run's link sit in a fold on each row. At phone width Run and
  the fold's columns are dropped (`Col(phone=False)`), so When, Change and the button fit with no sideways scroll; the
  button is the Desk's own, at the 44 px tap target. A row `blocked_by` names shows, in place of the button, "changed
  again on 27 Dec by slavab: undo that change first", linking to that row; the move's row says "the move is not
  undone here". Empty states: a project that has not moved says "Settings are read from .factory.toml; moving them
  makes changes live" with the move action; a moved project with no change since says "No change since the move on 27
  Dec".
- **The undo.** The button goes through `confirm_preview` like every other change: it shows each setting or flow step
  written back (now → after, from the reverted commit's own diff), whose change it undoes and why it was made, and that
  the result is read by every run that starts after it. Its title: "Undo slavab's change of 27 Dec?".
- **The CLI.** `factory config history` is `factory engine get config-history`; `factory config revert SHA` is
  `factory engine do config-revert` and `factory config move` is `factory engine do settings-change` with kind `move`:
  thin forms that check, preview and start the action through the table and the service, as every face does.
  `test_every_face` holds them to it.

### The move

`settings.change` kind `move` (also `factory config move`) carries a project's keys across in two commits: (1) on
`factory/config`, made by `configbranch.ensure` with its ruleset: `<dir>/settings.toml` holding the factory column of
`.factory.toml`, and `processes/`, `guidance/`, `practices/`, `actions.toml`, `tasks.toml` copied from the default
branch, one commit of kind `move` whose `Factory-Settings` names every key it carried; (2) a PR to the default branch
that removes those keys and files. Between the two every reader sees the branch's value and ignores the stray (above).
The PR is an ordinary D-11 approval, once per project. Each part is safe to run again: the branch and the ruleset are
check then act, the commit is keyed by the run (`Factory-Change`), and the PR by the run's branch (`publish_change`). A
move of a project whose branch already holds a commit of kind `move` from another run is refused: "already moved on
27 Dec".

### Schedules follow the branch

The engine's schedules are made from the flows' triggers by `ops.reconcile`, which reads the flows through the pair. A
push to `factory/config` is a change the feed reads (`feedkinds.py`), and reading it starts the project's schedules
reconcile, so a `flow.change` that adds, removes or retimes a trigger, or turns a flow off, is reflected in the
engine's schedules with no deploy and no reconcile by hand, whichever machine pushed it.

### A code change that would break the live config

A code PR can remove a block, a template or a skill that a flow on the branch uses. Two places hold every project to
it, with no project-specific CI: `factory sdlc check` reads the pair (the change's code with the config branch's head,
or `.factory.toml` alone when there is no branch), and runs in each project's checks through the shipped `check-flows`
block; and the merge lane (`merge/lane.py`), which lands exactly the candidate it tested, runs `sdlc.live_problems` on
the candidate with the config head at the moment it lands, so a branch that moved after CI ran is still checked. This
repo's `ci.yml` fetches the branch when it exists and runs the same `factory sdlc check`.

## Principles

- principles.reuse: Reuses `settingskinds` and its allowed-paths guard, the run key of `publish_change`, `flow.apply` and its Ops, `change_words`, `pin_run`/`at_ref`/`_extract`, `config.declared()`, the one table of reads and actions, `confirm_preview`, `flow_notice`, `ui/listview.py` paging, `guard.py`, the merge lane, the `flow-apply` flow and block, `causes.TEMPFAIL`, the one table's reads (the engine answers `config-check` with its own build), `RETIRED_KEYS`' ignore-and-name pattern and `tomledit`. New: `confighome` (no registry of homes exists), `configbranch` (nothing commits to a branch; the PR openers end in a PR), the `flow.change` action (flow edits start no action today: `publish_draft` runs from the face).
- principles.a-flow: Every change is a flow run (`settings.change`, and `flow.change` and `flow.add` with `flow.attach`, `flow.detach`, `flow.configure` on `flow-apply`); only those flows' script steps write the branch, and the faces (the Desk, the API, `factory config revert|move`) only check, preview and start. `publish_draft`, the Desk's `flow-change` and its add-a-flow (`ops.add_flow`, once moved) stop publishing from the face.
- principles.generic: Names no project: homes are by section, the branch name is one constant, the SDLC folder is `[sdlc] dir`; the pair check sits in the merge lane and `factory sdlc check` that every project runs, the ruleset is the forge provider's; it works for any tracker and agent client, and the factory migrates as one project among them.
- principles.root-cause: The cause of "one line costs hours" is that policy and code share one judged home; the class is fixed by splitting homes by one rule and registering each key, so a new key must declare one (the registry test fails otherwise), not by a faster PR lane. Every reader that exists reads the pair, so no key silently falls back to its default.
- principles.simple: Two small modules, one reader type and one writer. No reconciler, no approval stage, no schema: git is the store, the log is the history, trailers are the audit. Revert refuses instead of merging.
- principles.prior-art: Argo CD and Flux (config repo apart from source, history as rollback), Terraform Cloud (check, then apply, per change), feature-flag stores (who and why per change); the table above says what is taken and left.
- principles.scales: A new key, flow or kind is a registry entry or a file on the branch; the history is read whole and paged by the view; the pin pair holds at a hundred open runs (one ref each).
- principles.a-setting: No new setting: the branch name is fixed by decision 1 and a constant with that reason; the history's page size is the list paging's existing setting; who may push is #444's setting.
- principles.one-owner: Homes and their labels: `confighome`; values: the branch; history: its log; meaning: `docs/factory-toml.md` held to the registry by a test; flows' meaning: `docs/factory-sdlc.md`; a kind's home is asked of `confighome`, and each read's file name is drawn from it. No list of keys is kept elsewhere.
- principles.one-pattern: The history is a table, a fold, a button and the list paging from the design system's parts (`plugins/factory/sfactory/ui`), the undo goes through `confirm_preview` and the result through `flow_notice`; no page-local markup; a sample on `/design` is not needed as no new component is added.
- principles.decision-first: The history leads with what changed, who and why; the commit and files sit in the row's fold; a row that cannot be undone says why and which change to undo first.
- principles.no-magic-values: The conflict is the rejected push with the head moved (an event), a world failure is the factory's one class (`causes.TEMPFAIL`), a retry is keyed to the run, the "moved" state is a probe (the branch exists), the history has no count, the pin namespaces are names; no timer, poll or sleep, and the tests drive a real local git remote and force the race by a second clone, never a sleep or a thread.
- principles.code-over-agent: No agent step added or changed; the check, the commit, the history, the revert and the move are code and script steps.

## Constraints & Verification

- New files: `confighome.py` and `configbranch.py` in `plugins/factory/sfactory/`, stdlib only, no I/O in `confighome.py`. Every reader of a ref calls `config.revision` and then `load_at`/`at_ref`, and every existing reader in `config.py` reads the pair; no call site writes `f"origin/{default}"` again. Every fetch before a read is `config.fetch`.
- Only `configbranch.commit` writes the branch; only a script step calls it; it never force-pushes. `FACTORY_PATHS` is the one list of what the branch holds; `gh.py` is the one code that makes the ruleset.
- A key in the wrong branch file: `ConfigError` naming its home in `confighome.refusal`'s words (loader) or `KindError` (writer). A stray factory key in `.factory.toml` or a stray branch file on the default branch after the move: ignored, named by `sdlc check`.
- Errors and what happens: as the One writer's outcome table says. A form mixing homes: refused naming both; a check failing: nothing committed, each problem named (an exit to a missing step names the step); a push rejected with the head moved: `Conflict`, nothing landed; refused otherwise: `Refused` with git's words; the remote unreachable: exit 75; a revert of a commit a later change touched: refused naming the path; nothing to change: refused; the branch missing: refused saying the `move` kind makes it.
- Floors stay factory code: `sdlc.live_problems` refuses any change that removes a floor, and no key names one.
- Do not: add a second list of keys or homes, write a flow file by hand in a face, add a compatibility reader for the old layout beyond the `config == ""` probe, add a timer to wait for a change, let `ops.py` read a file itself, or keep a second flow that edits flows.
- The build changes no project's `.factory.toml`, `.factory/` or branch; the move is a later run.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | Every declared key has a home | `tests/test_confighome.py` | unit | For each `config.declared()` name, `home` is code or factory; a made-up key fails |
| 2 | The reference matches the registry | `tests/test_confighome.py` | unit | Every key `docs/factory-toml.md` names has a home, and every declared key is named there |
| 3 | A key in the wrong file is refused, naming its home | `tests/test_confighome.py` | unit | `[verify]` in `settings.toml` raises `ConfigError` whose text is the whole sentence above, naming `.factory.toml` and a PR to the default branch |
| 4 | A section that splits | `tests/test_confighome.py` | unit | `deploy.record` code, `deploy.environments.prod.gate` factory, `deploy.environments.prod.health` code, `sdlc.dir` code, `sdlc.model` factory; `[deploy.environments.prod]` in `settings.toml` with `gate` and `health` is refused for `health` alone, naming the default branch |
| 5 | A stray factory key is ignored once moved | `tests/test_confighome.py` | unit | The branch's value wins, `cfg.strays` names the key; before the move the file's value is read |
| 6 | A change lands as one commit with its trailers | `tests/test_configbranch.py` | integration (a local bare remote) | Who, why, run, kind and settings are read back by `log` |
| 7 | A refused check commits nothing | `tests/test_configbranch.py` | integration | A flow with an exit to a missing step is refused, the message names the step, the head is unmoved |
| 8 | A floor cannot be removed | `tests/test_configbranch.py` | integration | A flow change whose ops remove a floor step is refused, the message names the floor, the head is unmoved |
| 9 | Two concurrent changes | `tests/test_configbranch.py` | integration | The first change's `change(tree)` callback pushes a commit to the bare remote from a second clone; `Conflict` is raised, the remote head is the other commit, and no commit with this change's `Factory-Change` key is on the branch; no thread, no sleep |
| 10 | A push refused for another reason is not a conflict | `tests/test_configbranch.py` | integration | A remote whose hook rejects every push raises `Refused` with git's words, not `Conflict`; a push failing on the transport (an unreachable push URL with a reachable fetch URL) raises `Transient`, not `Refused` |
| 11 | A retried step commits once | `tests/test_configbranch.py` | integration | The same key returns the first commit; a second try whose push is rejected because the first landed returns that commit; a retry whose fetch fails raises `Transient`, reports no conflict and makes no second commit |
| 12 | Revert | `tests/test_configbranch.py` | integration | Restores the earlier value as a new commit carrying the reverted settings; refuses naming the path after a later touch |
| 13 | The branch holds only its paths; nothing to change; no branch | `tests/test_configbranch.py` | integration | A change touching `.factory.toml` or `blocks/` is refused; a change that leaves the tree as it is says "nothing to change" and the head is unmoved; a remote with no `factory/config` raises the error naming the `move` kind |
| 14 | Who set it, and what can be undone | `tests/test_configbranch.py` | unit | `last_set` gives the newest change per setting and leaves an unnamed one absent; `blocked_by` names the nearest later change that touched a file, and marks the move |
| 15 | An agent step cannot write the config | `tests/test_config_fence.py` | unit | `guard.check` refuses each way of pushing or deleting `factory/config`; the default sandbox and allow lists name no write to the writer's worktree; no agent block's tools include `factory step settings-change` or `factory flows step` |
| 16 | Kinds by home | `tests/test_settings_kinds.py` | integration | `limits` and `dispatch` commit; `verify` still opens a PR; a mixed form is refused by the homes' labels; a file kind's home is its files' |
| 17 | The move | `tests/test_settings_kinds.py` | integration (a local bare remote, a `gh` fake) | On a project with factory and code keys: the branch exists and its `settings.toml` holds exactly the factory keys; the copied paths match the default branch; the removing PR is requested; the ruleset is asked for with `deletion` and `non_fast_forward`; `load_at` gives the same `Config` before and after; run twice under one key: one branch, one ruleset, one commit, one PR; a move from another run is refused |
| 18 | The pair is pinned, kept, let go; the fetch sees another machine | `tests/test_flow_pin.py` | integration | A run keeps the commits it started on while the branch moves; the trees stay while pinned; `unpin_run` removes both; a change pushed from a second clone is in `revision` after `config.fetch` |
| 19 | `sdlc check` on a pair | `tests/test_sdlc.py` | integration | A code tree without a block the branch's flow names is refused, naming the block and the flow; a matching pair passes; a repo with no `factory/config` reads `.factory.toml` alone and passes; a flow file left on the default branch after the move is named a stray |
| 20 | The lane holds the live config | `tests/test_lane.py` | integration | A candidate that removes a block the config head's flow uses does not land, naming the block and the flow |
| 21 | The ruleset is made once | `tests/test_gh.py` | unit | A ruleset found by name makes none; a missing one is made |
| 22 | Flow edits commit | `tests/test_flowlib.py` | integration | An attach, a detach, an added flow and a flow's setting each commit on the branch; a code-home setting opens a PR; in a session the check asks a fake engine's `config-check` and refuses with its words, and with no engine uses its own check alone |
| 23 | Every key has its home in the faces | `engine/tests/test_every_face.py` | unit | The `settings` read carries each key's home; each read's file name equals `confighome.file_of`; a key with no home fails; `factory config revert` and `move` start their actions through the table |
| 24 | History, who set it, revert on the table | `engine/tests/test_api.py` | integration (a local bare remote) | `config-history` lists changes with their undo state; commit A sets `limits.x` and B sets it again, and the read shows B's who, why and time; a factory key no commit names shows them absent; a code-home key carries none; `config-revert` starts `settings.change` kind `revert`; `config-check` refuses branch files whose flow names a block the engine's build lacks and passes a matching one; `sdlc-init` on a moved project starts `flow.add` |
| 25 | A push to the branch reconciles schedules | `engine/tests/test_feeds.py` | unit | The feed reads a `factory/config` push and starts the project's schedules reconcile |
| 26 | The Desk's words and states | `engine/tests/test_desk.py`, `engine/tests/test_flows_desk.py` | unit | A factory-home confirm says "Change it live?"; a code-home one keeps the PR words; one live-worded page of each kind (Settings info and lede, `change_started`, the Tasks settings confirm, `PRACTICE_INFO`, the policy form, the add-a-flow confirm and notice) has no "Open the PR"; `[sdlc]` is drawn as two forms, one per home; the undo preview shows now → after; a blocked row shows its reason and no button; both empty states; the result notice for a commit, a refusal and a conflict |
| 28 | The samples hold what the looks show | `engine/tests/test_desk_samples.py` | unit | `KEYS` names the new samples; `project-settings` shows the history with an undo button and a blocked row's "undo that change first", both home labels and `[sdlc]` as two forms; the `flow` sample's draft bar says the change is live and holds neither "Open the PR" nor "reviewed as code"; `confirm-settings` asks "Change it live?" |
| 27 | Live for the next run | `engine/tests/test_config_live.py` | end to end (the scenarios harness of `engine/tests/test_scenarios.py`: real activities over a local bare remote, only the agent stood in) | A step's model (`flow.change`) and a `[limits]` value (`settings.change`), each pushed from a second clone: the stand-in agent's recorded call carries the new model, the next run's recorded limit is the committed value, the `gh` fake records no PR, the head moved by one commit each; a run open before the change still reads the old values; a revert is live the same way; a refused change ends the run failed with the check's words and the head unmoved; a conflicting change ends failed with no rerun landing it; a schedule changed through `flow.change` is in the engine's schedules with no deploy |

Fixtures to reuse: the local bare-remote repo helpers of `tests/test_flow_pin.py`, the scenarios harness of
`engine/tests/test_scenarios.py`, the `gh` fakes of `tests/test_gh.py`, and the `faces_gaps` mechanism of
`test_every_face.py`.

## Looks

```toml
[[look]]
id = "history"
page = "/sample/project-settings"
widths = [390, 1280]
schemes = ["light", "dark"]

[[look]]
id = "settings-forms"
page = "/sample/project-settings"
widths = [390, 1280]
schemes = ["light", "dark"]

[[look]]
id = "flow-draft"
page = "/sample/flow"
widths = [390, 1280]
schemes = ["light", "dark"]

[[look]]
id = "live-confirm"
page = "/sample/confirm-settings"
widths = [390, 1280]
schemes = ["light", "dark"]
```

A look names a page the look server serves when the looks are planned, before the build: the three new samples
(`confirm-revert`, `confirm-flow-live`, `project-settings-unmoved`) are held by test 28 and get looks once they are
served (Open Questions).

## Implementation Checklist

1. [x] Create `plugins/factory/sfactory/confighome.py` as specified.
2. [x] Create `tests/test_confighome.py` (tests 1 to 5) and see them fail, then add `Revision`, `fetch`, `revision`, `load_at`, the `settings` parameter of `parse`, the pair in `governing`, `governing_ref`, `trusted`, `load_committed` and `load`, the removal of `load_ref`, and `home` in `declared()` in `plugins/factory/sfactory/config.py` until they pass.
3. [x] Modify `plugins/factory/sfactory/flow.py`: `pin_run`, `unpin_run`, `_pinned`, `_extract` and `at_ref` take the pair; a moved project's branch paths come from the config tree alone; its fetch calls `config.fetch`.
4. [x] Modify `tests/test_flow_pin.py` (test 18).
5. [x] Modify `plugins/factory/sfactory/gh.py`: the ruleset read and made, check then act; modify `tests/test_gh.py` (test 21).
6. [x] Create `plugins/factory/sfactory/configbranch.py` as specified, with `ensure` asking the forge provider for the ruleset.
7. [x] Modify `plugins/factory/sfactory/sdlc.py`: `live_problems`, `load` over the overlaid folder, `factory sdlc check` on the pair naming stray keys and files.
8. [x] Modify `plugins/factory/sfactory/engine.py`: `newer_reads` over the pair; `reads_change` over the `config-check` read.
9. [x] Create `tests/test_configbranch.py` (tests 6 to 14) and modify `tests/test_sdlc.py` (test 19).
10. [x] Modify `plugins/factory/sfactory/flow.py`: `commit_change` over `configbranch.commit`; the flow edit publishers end in a commit.
11. [x] Modify `plugins/factory/sfactory/settingskinds.py`: `writes`, `title`, `home_of`, `publish`, factory-home kinds writing the factory settings file, the `revert` and `move` kinds.
12. [x] Modify `tests/test_settings_kinds.py` (tests 16, 17).
13. [x] Modify `plugins/factory/sfactory/flowsteps.py`: `factory flows step` ends every flow edit (an added flow too) in `commit_change`, a code-home key in `publish_change`; modify `tests/test_flowlib.py` (test 22).
14. [x] Modify `plugins/factory/sfactory/guard.py` and create `tests/test_config_fence.py` (test 15).
15. [x] Modify `plugins/factory/sfactory/cli.py`: the `settings-change` step and its exits, `factory config history|revert|move` as forms of the table, the home in `factory config`, its `trusted` reads.
16. [x] Modify `plugins/factory/sfactory/merge/lane.py`: the pair check before a candidate lands; modify `tests/test_lane.py` (test 20).
17. [x] Modify `plugins/factory/sdlc/catalog.toml`, `plugins/factory/sdlc/blocks/settings-change.toml`, `plugins/factory/sdlc/flows/settings-change.json`, `plugins/factory/sdlc/blocks/flow-apply.toml` and `plugins/factory/sdlc/flows/flow-apply.json`.
18. [x] Modify `engine/engine/settings_change.py`: `flow_change`.
19. [x] Modify `engine/engine/ops.py`: reads through `config.revision`; `publish_draft` and the flow edit start `flow.change`; `add_flow` starts `flow.add` once moved; `project_settings_preview`'s words by home; the history read with each change's undo state; the `config-check` read; `reconcile` through the pair.
20. [x] Modify `engine/engine/api.py`: `config-history`, `config-check`, `config-revert` with its preview, `sdlc-init` starting `flow.add` once moved, each setting's home, file, who, when and why, each action's words by home.
21. [x] Modify `engine/engine/actions.py`: `act_flow_projects`' words.
22. [x] Modify `engine/engine/desk/settings_pages.py`, `engine/engine/desk/pages.py`, `engine/engine/desk/backlog_pages.py`, `engine/engine/desk/review_pages.py` and `engine/engine/desk/server.py`: the history (paging, empty states, blocked rows), forms by section and home, the undo through `confirm_preview`, the result notice, `SETTINGS_INFO` and the lede, and every confirm, draft, notice and info word the Faces section lists, by home.
23. [x] Modify `engine/engine/feedkinds.py`: a push to the config branch read and the schedules reconcile started; modify `engine/tests/test_feeds.py` (test 25).
24. [x] Modify `engine/engine/activities/flows.py` and `engine/engine/schedules.py`: fetch the pair through `config.fetch` before pinning or reading.
25. [x] Modify the remaining callers to read through `config.revision`: `engine/engine/activities/repo.py`, `engine/engine/activities/support.py`, `engine/engine/production.py`, `engine/engine/steps.py`, `engine/engine/support/adapters.py`, `engine/engine/support/cli.py`, `engine/engine/support/service.py`, `engine/engine/discuss.py`, `plugins/factory/sfactory/brief.py`, `plugins/factory/sfactory/ci/control.py`, `plugins/factory/sfactory/designscope.py`, `plugins/factory/sfactory/dispatch_steps.py`, `plugins/factory/sfactory/lenses.py`, `plugins/factory/sfactory/runner.py`, `plugins/factory/sfactory/tasks/cli.py`, `plugins/factory/sfactory/tasks/steps.py`, `plugins/factory/sfactory/machine/plan.py`, `plugins/factory/sfactory/cost.py`, `plugins/factory/sfactory/branches/tidy.py`, `plugins/factory/sfactory/agentprobe.py`, `plugins/factory/sfactory/sources.py`.
26. [x] Modify `engine/tests/test_flows_desk.py`, `engine/tests/test_support.py`, `engine/tests/test_api.py`, `engine/tests/test_every_face.py` and `engine/tests/test_desk.py` (tests 23, 24, 26).
27. [x] Create `engine/tests/test_config_live.py` (test 27).
28. [x] Modify `engine/engine/desk/samples.py` and `engine/tests/test_desk_samples.py` (test 28): the `project-settings`, `flow` and `confirm-settings` samples show what the looks name, and the three new samples are added.
29. [x] Modify `.github/workflows/ci.yml`: fetch the config branch when it exists and run `factory sdlc check`.
30. [x] Modify `docs/BACKLOG.md`, `docs/factory-toml.md`, `docs/factory-sdlc.md`.
31. [x] Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [x] `confighome.home` answers for every name in `config.declared()`, and a test fails for one that has none (`tests/test_confighome.py`).
- [x] `[verify]` written in `<dir>/settings.toml` is refused, naming `.factory.toml` and a PR to the default branch as its home; `[verify]` still changes only by PR (`tests/test_confighome.py`, `tests/test_settings_kinds.py`).
- [x] `docs/factory-toml.md` names each key's home, and a test fails when it names a key the registry lacks or omits one it has (`tests/test_confighome.py`).
- [x] Every reader in `config.py` reads the pair: after the move no factory key (the agent's sandbox, the gate, the lenses) falls back to its default (`tests/test_confighome.py`, `tests/test_flow_pin.py`).
- [x] A step's model change (`flow.change`) and a `[limits]` value change (`settings.change`), pushed from another clone, are each commits on `factory/config` that the next run reads, with no PR, CI run or deploy (`engine/tests/test_config_live.py`).
- [x] A change with an exit to a missing step, or one that removes a floor, is refused, and the refusal names the step or the floor; nothing is committed (`tests/test_configbranch.py`).
- [x] Two concurrent changes: one lands, the other is told it conflicts; a push refused for another reason is not called a conflict; a retried step commits once (`tests/test_configbranch.py`).
- [x] A revert is one `settings.change` run and live the same way; it refuses, naming the path, when a later change touched it, and the Desk shows that row's reason in place of its button (`tests/test_configbranch.py`, `engine/tests/test_config_live.py`, `engine/tests/test_desk.py`).
- [x] Each change is one commit carrying who, why, the run, its kind and the settings it changed, shown by the `config-history` read on the Desk, the API and the CLI, and each factory-home setting's read shows who set it last (`engine/tests/test_api.py`).
- [x] An open run keeps the pair of commits it started on while the branch moves (`tests/test_flow_pin.py`).
- [x] The move carries every factory key and branch file in one commit and one PR, reads the same settings before and after, and run twice makes one branch, one ruleset, one commit and one PR (`tests/test_settings_kinds.py`).
- [x] Every flow edit (`flow.change`, `flow.add`, `flow.attach`, `flow.detach`, `flow.configure`) commits on the branch through the one `flow-apply` flow, and the Desk's "Add a flow" on a moved project starts `flow.add` (`tests/test_flowlib.py`, `engine/tests/test_api.py`).
- [x] A change made in a session is checked by the engine's own build through `config-check`, and refused with its words when that build cannot read it (`tests/test_flowlib.py`, `engine/tests/test_api.py`).
- [x] A schedule changed on the branch is in the engine's schedules with no deploy (`engine/tests/test_feeds.py`, `engine/tests/test_config_live.py`).
- [x] No agent step can push, delete or write `factory/config`, proved by `tests/test_config_fence.py`.
- [x] Every setting's read shows its home and its file as the registry says, and `test_every_face` holds each key to a read and an action (`engine/tests/test_every_face.py`).
- [x] A code change that would break the live config is refused by `factory sdlc check` and does not land through the lane, in any project (`tests/test_sdlc.py`, `tests/test_lane.py`).
- [x] D-11 and D-14 in `docs/BACKLOG.md` say where each now lives.
- [ ] The history on the Settings tab has no sideways scroll at phone width and reads in both themes (look:history).
- [ ] Each Settings form shows its home's label and the words its home calls for, at phone width and in both themes (look:settings-forms).
- [ ] The flow editor's draft bar says the change is live, not a PR, at phone width and in both themes (look:flow-draft).
- [ ] The Tasks settings' confirm asks to change it live, not to open a PR, at phone width and in both themes (look:live-confirm).

## Open Questions

- [ ] Split? About seventy files across three slices, each usable alone. Recommended: build whole, because the reader's pair, the writer and the faces only make sense together; if split, (A) the registry, the pair reader, the fetch and pins (rows 1, 3, 4, 20 to 37, 56 to 61), (B) the writer, kinds, flow edits, guard, lane and ruleset (rows 2, 5 to 14, 52 to 54), (C) the faces, history, revert, the move and docs.
- [ ] `[machine]`, `[departments]` and the practices' addenda are not in the ask's table. Recommended: all three on the branch (roles name hosts, departments say who owns which flows, a project's addenda are how the factory reviews here).
- [ ] Mixed settings tables: `deploy.record`, `deploy.services` and `deploy.environments.*.health` are code, every other `[deploy]` key factory. Recommended: as listed; `services` names what the code ships and `health` how the app proves itself.
- [ ] Who may push the branch. Recommended: the ruleset blocks deletion and non-fast-forward now and the guard fences agents; restricting pushes to the factory's identity waits for #444.
- [ ] A form of settings from both homes at once. Recommended: refused naming both homes, since one change is one commit.
- [ ] The first move per project is an ordinary D-11 approval of the PR removing keys. Recommended: keep it; it is the one change D-11 still asks about.
- [ ] One flow for every flow edit. Recommended: `flow.change` runs the existing `flow-apply` flow beside `flow.attach`, `flow.detach` and `flow.configure`, because two flows editing flows would be two writers.
- [ ] Which build checks a change made in a session. Recommended: the step's own check plus the engine's own answer to the `config-check` read, refusing when the engine's running build cannot read it, because the engine is what runs the next run; with no engine the session's check alone; restricting the flows to `runs_in = ["engine"]` would take the change away from a session without an engine.
- [ ] Looks of the undo confirm, the live flow confirm, the result notices and the not-moved Settings tab. Recommended: the build adds their samples (`confirm-revert`, `confirm-flow-live`, `project-settings-unmoved`, test 28) and a follow-up declares their looks once served, because a look may only name a page the look server serves when the looks are planned.
- [ ] "Live at the next step" in the ask. Recommended: this task makes a change live for every run that starts after it and says so on every face; runs already open follow at their next step when #695 lands, which rewords the faces then.
- [ ] Undoing the move. Recommended: not by revert (it would empty the branch every reader reads); moving a project back, if ever wanted, is its own task.
- [ ] (build) A project that has not moved: the Desk's flow change, draft publish and "Add a flow" also start `flow.change` / `flow.add`, whose `flow-apply` step opens the PR there, where the design kept today's PR from the face for "Add a flow". Recommended: as built, so no face opens a PR itself (rule 9; `NoFaceOpensAPrItself` no longer needs the ops exceptions).
- [ ] (build) How a push to `factory/config` reaches the schedules. Recommended: as built, a feed kind `config` in `feedkinds.py` (one per moved project, fed by GitHub's push to the branch and by the feed's own pull), whose read is the schedules reconcile.
- [ ] (build) Files changed beyond the Files table, each only to carry the pair through: `engine/engine/factory.py` (exports `configbranch`, `confighome`), `plugins/factory/sfactory/ui/fmt.py` (`day`, the history's "27 Dec"), `plugins/factory/sfactory/practices.py` (a project's addenda read from the branch once moved), `plugins/factory/sfactory/merge/cli.py` (hands the lane its live check), `engine/tests/test_flow_desk.py` and `engine/tests/test_production.py` (the flow edits now run as a flow; the started notice's words), `tests/test_engine_install.py` (`newer_reads` and `source_reads` take the pair). Recommended: keep them in this change; a review may ask for Files-table rows.
- [ ] (build) The started notice before its run is recorded cannot know the change's home, so it says both ("a live one is read by every run that starts after it, one the code needs opens a PR"). Recommended: as built; once the run is recorded the notice is the run's own words.
- [ ] (build) A lens's guidance file once moved lives on the branch, not in the checkout. Recommended: as built, the path handed to the reviewer is the file in the pair's extracted tree (kept while the run that pinned it is open).
- [ ] (build) `engine/tests/test_config_live.py` proves the refused change and the live reads end to end; the forced conflict stays in `tests/test_configbranch.py` (forcing the race inside the engine needs a remote hook). Recommended: as built.
- [ ] (build) The `project-settings` sample shows no result notice: a sample does not write the run log the notice reads. Recommended: as built; `engine/tests/test_desk.py` holds the notice for a commit, a refusal and a conflict.
- [x] (build, review 3; settled in build 5 at the principal's word) Whether a project has moved is still the probe "origin/factory/config exists on this clone". A clone that has seen the branch now keeps it when the remote loses it (readers go on reading that commit; the writer refuses, naming the push that restores it), but a fresh clone of a moved project whose branch the remote lost reads `.factory.toml` alone. Recommended: a follow-up records the move as a code-home fact the move's PR writes (a `[sdlc]` key, with its kind, faces and docs as rule 12 asks), so every reader fails closed on any clone; this change does not add a setting the design does not define. Done in this change, as the principal asked: the move's PR writes `[repo] config = "factory/config"` (shown on every face, set by no form: `settingskinds.MOVE_ONLY`); `revision`, `load`, `load_at`, `trusted` and the machine plan's read refuse a marked code commit with no config commit, naming the restoring push (`confighome.lost`); `config.fetch` records a branch origin lost (`refs/factory/config-lost`) and the `config-history` read shows it as the typed state `lost` or `absent` (heading "Branch lost", live saves refused until the push restores it); every behaviour follows the kind, never the words, and the kind is one rule (`confighome.kind`): the writer and the `config-history` read ask it through `branch_state`, every reader through `read_state` (`config.refuse_unread`, called by `parse_pair` and `merged_revision`), which raises the words exactly when `reads_refused` is set; the heading and the consequence follow whether a save is refused (build 8, review 7).
- [ ] (build, review 3) `factory sdlc set|init --pr` on a moved project starts `flow.change` / `flow.add` through the engine's table (a session with no engine is told so), and the guard refuses those commands and `factory config revert|move` inside a run. Recommended: as built; the terminal never writes the branch.
- [ ] (build 6, review 5) A config branch with a default branch that does not say `[repo] config` (the move's PR still open, or closed without merging). Recommended: as built, every reader still reads the branch (the copy-then-remove move reads one value at every moment, and a live change made meanwhile lands where every reader reads it, not in a `.factory.toml` the move's PR then empties); the `config-history` read shows it as the typed state `unmarked` (`confighome.branch_state`: the kind, its heading "Move not merged", its words and the consequence "live saves still land", so the Desk, the API and `factory config history` say the same), with live saves not refused, until the default branch says it. Telling the open PR from the closed one would ask GitHub, and the read stays local, so both are shown in the same words, which name what makes it right.
