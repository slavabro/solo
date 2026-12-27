# Review: #690 — Change flows and the factory's settings live: one config branch, one checked commit per change, one place to see each

**Design:** [design.md](design.md)

## What This Does

Lets the factory's own settings and flows change in seconds instead of hours, with every change checked by code, recorded and undoable.

- How the factory works on a repo (a step's model, a route, a limit, the delivery gate, adding, attaching or detaching a flow) moves to a branch of its own, `factory/config`. A change is one checked commit there, read by every run that starts after it, with no pull request, CI run or deploy. Runs already open keep what they started with until #695 makes them follow.
- What the code needs to be built, tested, run or shipped (`[verify]`, `[ci]`, `[repo]` and the rest) stays on the default branch and still changes by pull request, from the same Settings tab. A section holding both kinds (`[sdlc]`, `[deploy]`) shows as two forms, one per home.
- Every page that today says "Open the PR" for a live setting (Settings, Tasks settings, practices, the delivery policy, the flow editor, Add a flow) says "Change it live" instead; only changes to what the code needs keep the pull-request words.
- Every change records who made it, why, which run and which settings; one action undoes it, after a preview of what it writes back. The history is shown on the Desk, in the API and in the CLI, and each setting says who set it last.
- Every place that reads settings today reads both homes, and fetches both, so no setting falls back to its default after the move and a change pushed from another machine is seen by the next run.
- A code change that would break the live config is stopped in every project, by `factory sdlc check` and by the merge lane at the moment it lands.
- A change made from a session is checked by the engine's own running build before it lands, so a change the engine cannot read is refused with "deploy the engine first".
- A push that fails is told apart: another change landed first, the forge refused it, or the network failed (retried once on its own).
- No agent step can write the config: a guard rule and a test hold it.

## Data Changes

- The branch `factory/config` (a plain branch behind a ruleset that blocks deletion and non-fast-forward pushes, asked of the forge), holding the project's settings file, flows, guidance, task mapping and practice addenda. No database change.
- A second pin per open run, so a run keeps both the code commit and the config commit it started on.
- A one-time move per project carries the keys across: one commit on the new branch, then one ordinary pull request removing them from the default branch. Running it twice changes nothing more.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `plugins/factory/sfactory/confighome.py`
  The registry of homes: each key's home (code or factory) and each home's label for people, the branch and file names, which paths the branch holds, and the check that a file holds only its own keys
- `plugins/factory/sfactory/configbranch.py`
  The one writer and the history: a checked fast-forward commit on `factory/config` with its error classes, its log, which changes can still be undone, the inverse of a commit, `files` (the branch's files in a tree, as text, for the engine's `config-check`), and creating the branch (asking the forge for its ruleset)
- `tests/test_confighome.py`
  The registry: every key has a home, the reference matches the registry, wrong-home refusals word for word, the split sections
- `tests/test_configbranch.py`
  The writer's contract: check, floors, fast-forward, a forced conflict, a push refused for another reason, run-keyed retry, history, undo state, revert
- `tests/test_config_fence.py`
  An agent step cannot write the config
- `engine/tests/test_config_live.py`
  End to end on the scenarios harness: a change pushed from a second clone is live for the next run, a revert the same way, a refused change and a conflict end failed with their words, a schedule change is reconciled

## Modified Files

- `plugins/factory/sfactory/config.py`
  `Revision` (the code commit and the config commit), the one reader `revision` / `load_at`, the one fetch of the pair `fetch`, `parse` reading two files; `governing`, `trusted`, `load_committed`, `governing_ref` and `load` read the pair, `load_ref` goes; `declared()` gains each key's home
- `plugins/factory/sfactory/flow.py`
  `at_ref`, `_extract`, `_pinned`, `pin_run`, `unpin_run` take the pair, and a moved project's flows come from the config tree alone; `commit_change`, the seam a factory-home change ends in; the flow edit publishers end in a commit (`publish_init` too, once the project has moved); its fetch fetches the pair
- `plugins/factory/sfactory/settingskinds.py`
  A kind's home is asked of `confighome` (from the settings it names or the files it writes); factory-home kinds write `<dir>/settings.toml`, are checked, and commit; code-home kinds still open a PR; each kind's commit title; the `revert` and `move` kinds
- `plugins/factory/sfactory/sdlc.py`
  `live_problems`: the check of a resolved flow set against the running build; `load` reads the overlaid folder; `factory sdlc check` reads the pair (the code with the config branch's head), names stray keys and stray branch files on the default branch, and reads `.factory.toml` alone when there is no branch
- `plugins/factory/sfactory/cli.py`
  The `settings-change` step commits and exits by the error's class; `factory config history`, `factory config revert`, `factory config move` as thin forms of the one table; `factory config` shows each key's home; its `trusted` reads go through the pair
- `plugins/factory/sfactory/guard.py`
  An agent step may never push, delete or write `factory/config`; the agent's sandbox is read through the pair
- `plugins/factory/sfactory/engine.py`
  `newer_reads` asks about the pair; `reads_change`, which asks the engine that serves the project, through the table's `config-check` read, whether its running build reads a change (None when no engine serves it)
- `plugins/factory/sdlc/catalog.toml`
  `settings.change` says a factory-home change commits live and a code-home change opens a PR (and takes the `revert` and `move` kinds); the new `flow.change` and `flow.add` actions on the `flow-apply` flow; `flow.attach`, `flow.detach`, `flow.configure` say they are live, not a PR
- `plugins/factory/sdlc/blocks/settings-change.toml`
  The step's words: commits or opens a PR by the kind's home; a refusal or a conflict is the change's failure, a git or network failure exits 75
- `plugins/factory/sdlc/blocks/flow-apply.toml`
  `factory flows step`: an attach, a detach, an added flow, a flow's setting or a flow's ops as one checked commit on the config branch (a code-home key still a PR); the same exits as row 11
- `plugins/factory/sdlc/flows/settings-change.json`
  The flow's description: live for the next run, no PR for a factory-home kind
- `plugins/factory/sdlc/flows/flow-apply.json`
  The one flow every flow edit runs (`flow.change`, `flow.add`, `flow.attach`, `flow.detach`, `flow.configure`): its description says it commits live
- `engine/engine/api.py`
  The `config-history` read; the `config-check` read, answered by the engine's own build; the `config-revert` action with its preview; `flow-change` and `draft-publish` start `flow.change`; `sdlc-init` starts `flow.add` for a moved project; each setting's read carries its home's label, its file drawn from `confighome`, and who, when and why; each action's words by home
- `engine/engine/ops.py`
  Its fifteen `at_ref(root, f"origin/{default}")` calls become `config.revision`; `publish_draft` and `flow-change` start the action; `add_flow` starts `flow.add` once the project has moved; `project_settings_preview`'s "nothing to change" names the file the setting's home says; the history read with each change's undo state; the `config-check` read; `reconcile` reads the flows through the pair
- `engine/engine/settings_change.py`
  `flow_change` beside `change`: starts `flow.change` and returns once the run is recorded
- `engine/engine/desk/pages.py`
  The words it owns, chosen by the change's home: `CONFIRM_TITLES`/`CONFIRM_LABELS`, `confirm_flow_change`, `draft_bar`, `draft_strip`, `flow_notice` (also the result notice of a settings change), `change_started`, `policy_form`'s note, the add-a-flow confirm and `setup_notice`; the undo confirm through `confirm_preview`
- `engine/engine/desk/server.py`
  Posts of the revert form and its confirm
- `engine/engine/activities/flows.py`
  `flow_start` and `flow_resume` fetch the pair (`config.fetch`) before pinning, and read through `config.revision`
- `engine/engine/activities/repo.py`
  Reads the pair through `config.revision`
- `engine/engine/activities/support.py`
  Reads the pair through `config.revision`
- `engine/engine/feedkinds.py`
  Reads the pair; a push to `factory/config` is a change the feed reads, and it starts the project's schedules reconcile
- `engine/engine/production.py`
  Reads the pair through `config.revision`
- `engine/engine/schedules.py`
  `fetch_default` fetches the pair; the schedules are made from the flows read through the pair
- `engine/engine/steps.py`
  Reads the pair through `config.revision`
- `engine/engine/support/adapters.py`
  Reads the pair through `config.revision`
- `engine/engine/support/cli.py`
  Reads the pair through `config.revision`
- `engine/engine/support/service.py`
  Reads the pair through `config.revision`
- `plugins/factory/sfactory/brief.py`
  Reads the pair through `config.revision`
- `plugins/factory/sfactory/ci/control.py`
  Reads the pair through `config.revision`
- `plugins/factory/sfactory/designscope.py`
  Reads the pair through `config.revision`
- `plugins/factory/sfactory/dispatch_steps.py`
  Reads the pair through `config.revision`
- `plugins/factory/sfactory/lenses.py`
  Reads the pair through `config.revision`
- `plugins/factory/sfactory/runner.py`
  Reads the pair (the agent's sandbox among it) through `config.revision`; its fetch fetches the pair
- `plugins/factory/sfactory/tasks/cli.py`
  Reads the pair through `config.revision`
- `plugins/factory/sfactory/tasks/steps.py`
  Reads the pair through `config.revision`
- `.github/workflows/ci.yml`
  Fetches `factory/config` when it exists, before any step reads `.factory.toml` (a moved checkout is refused without it), and runs `factory sdlc check`, which reads the pair: this repo gets the check the same way as any project. Departs from the plan: the suite workflow `ci/github.py` writes (and `.github/workflows/factory-ci-suite.yml`) fetches it too, in every job (`FETCH_CONFIG`), since each job's `ci` command loads the checkout (build 6, review 5)
- `docs/BACKLOG.md`
  D-11 and D-14 amended (floors stay on the default branch; flows and factory settings live on `factory/config`); folds in #361
- `docs/factory-toml.md`
  Every key names its home; the one-time move; a refusal names the home
- `docs/factory-sdlc.md`
  A settings change and a flow change are commits; history and revert; new runs read the change, open runs follow with #695
- `tests/test_settings_kinds.py`
  Kinds by home, the `revert` kind, the `move` kind run twice
- `tests/test_flow_pin.py`
  The pair pinned, kept and let go; a change pushed from a second clone is seen after the fetch
- `engine/tests/test_every_face.py`
  Each key's home and file are shown by its read and its action as the registry says; a key with no home fails; `factory config revert` and `move` are forms of the table
- `engine/tests/test_api.py`
  The history read, who set each setting, and the revert action
- `engine/tests/test_flows_desk.py`
  Reads through the one reader; the flow confirm, draft and notice words by home
- `engine/tests/test_support.py`
  Reads through the one reader
- `plugins/factory/sfactory/merge/lane.py`
  Before a candidate lands, its code is checked with the config branch's head at that moment: a code change that would break the live config does not land, in every project
- `plugins/factory/sfactory/gh.py`
  The ruleset of a branch: read it, and make it when it is missing (check, then act); a forge without rulesets says so
- `plugins/factory/sfactory/flowsteps.py`
  `factory flows step` ends an attach, a detach, a flow's setting and a flow's ops in `flow.commit_change` (a code-home key in `publish_change`)
- `engine/engine/actions.py`
  `act_flow_projects`: its words and result say the flow change is live, naming the commit, not a PR
- `engine/engine/discuss.py`
  Reads `merge`, `review` and `practices` through the pair
- `plugins/factory/sfactory/machine/plan.py`
  Reads `machine` through the pair. For a moved project it reads the branch's settings file on GitHub (`remote_settings`): GitHub's 404 on the branch is the lost branch (`confighome.lost(forge=...)`), a branch with no file holds no settings, any other failure is GitHub's own error (build 6, review 5)
- `plugins/factory/sfactory/cost.py`
  Reads `cost` through the pair
- `plugins/factory/sfactory/branches/tidy.py`
  Reads `branches` through the pair
- `plugins/factory/sfactory/agentprobe.py`
  Reads the pair through `config.revision`
- `plugins/factory/sfactory/sources.py`
  Reads the pair through `config.revision`
- `tests/test_sdlc.py`
  `factory sdlc check` on a pair: a code tree missing a block the branch's flow names is refused, a matching pair passes, no branch reads one file, a stray branch file is named
- `tests/test_lane.py`
  A candidate that would break the live config does not land, naming the block and the flow
- `tests/test_gh.py`
  The ruleset is made once: a second ask finds it and makes none
- `tests/test_flowlib.py`
  An attach, a detach and a flow's setting each commit on the branch; a code-home setting opens a PR
- `engine/tests/test_feeds.py`
  A push to `factory/config` is read and starts the project's schedules reconcile
- `engine/tests/test_desk.py`
  The history's pages and empty states, the undo preview, a row that cannot be undone with its reason, the result notice, the settings forms by section and home (a split section as two forms), the words by home on the Settings, Tasks settings, practice and add-a-flow pages
- `engine/engine/desk/samples.py`
  The `project-settings` sample feeds `settings_pages.settings_page` a moved project's view: the pair, the history (a few changes, one that cannot be undone, with its reason), each form's home label, `[sdlc]` drawn as two forms, a refusal's result notice; the `flow` sample's draft bar says the change is live; the `confirm-settings` sample (the Tasks settings, a factory-home file) carries the live words; new samples `confirm-revert`, `confirm-flow-live` and `project-settings-unmoved`. The look server serves samples only (`/sample/<page>`), so a look names them
- `engine/engine/desk/settings_pages.py`
  The Settings tab: the history section (paged, empty states, blocked rows), forms by section and home (a section that splits is one form per home, each headed by its label, with its home's words), `SETTINGS_INFO` and the lede worded by home, the pair in place of the one ref
- `engine/engine/desk/backlog_pages.py`
  The Tasks settings (`tasks.toml`, factory-home): `confirm_settings` and the page's notes worded by home ("Change it live?", not "Open the PR")
- `engine/engine/desk/review_pages.py`
  `PRACTICE_INFO` worded by home (practices are factory-home: live, not a PR)
- `engine/tests/test_desk_samples.py`
  `KEYS` gains `project-settings`, `confirm-revert`, `confirm-flow-live`, `project-settings-unmoved`; the samples hold what the looks need

Totals: 6 new, 66 modified, 0 deleted

## Key Decisions

- Why a branch and not a faster PR lane? The hours come from policy and code sharing one judged home; splitting the homes by one rule (does the code need it?) fixes the class, and a registry makes every new setting declare its home.
- Why one flow for every flow edit? Attaching, detaching, setting and editing a flow already had a flow (`flow-apply`); the new "change a flow" action uses it too, so there is one writer.
- Why say "the next run" and not "the next step"? This task pins every run to what it started with; making open runs follow at their next step is #695's checked plan, and the words change when it lands.

## Open Questions

- Split the work? Recommended: build it whole, since the reader, the writer and the faces only make sense together.
- `[machine]`, `[departments]` and practice addenda are not in the ask's table. Recommended: all on the branch.
- Mixed `[deploy]` keys. Recommended: the record, the services and each environment's health path stay with the code; the rest is live.
- Who may push the branch. Recommended: the ruleset and the agent guard now; restricting pushes to the factory waits for #444.
- A form mixing settings from both homes. Recommended: refused, naming both.
- The move's pull request. Recommended: keep it as the one D-11 approval per project.
- Which build checks a change made in a session. Recommended: the session's check plus the engine's own answer, through a read it serves with its running build; with no engine, the session's check alone.
- Screenshots of the undo confirm, the flow change confirm, the result notices and the not-yet-moved Settings tab. Recommended: the build adds their sample pages and a follow-up names them for screenshots once they are served.
- Undoing the move. Recommended: not by revert, since that would empty the branch every reader reads.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
