# Review: #690 — Change flows and the factory's settings live: one config branch, one checked commit per change, one place to see each

**Design:** [design.md](design.md)

## What This Does

Lets the factory's own settings and flows change in seconds instead of hours, with every change checked by code, recorded and undoable.

- How the factory works on a repo (a step's model, a route, a limit, the delivery gate) moves to a branch of its own, `factory/config`. A change is one checked commit there, live at the next step, with no pull request, CI run or deploy.
- What the code needs to be built, tested, run or shipped (`[verify]`, `[ci]`, `[repo]` and the rest of the left column) stays on the default branch and still changes by pull request.
- Every change records who made it, why and which run; one action undoes it. The history is shown on the Desk, in the API and in the CLI.
- No agent step can write the config: a guard rule and a test hold it.

## Data Changes

- The branch `factory/config` (a plain branch behind a ruleset that blocks deletion and non-fast-forward pushes), holding the project's settings file, flows, guidance, task mapping and practice addenda. No database change.
- A one-time move per project carries the keys across: one commit on the new branch, then one ordinary pull request removing them from the default branch.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `plugins/factory/sfactory/confighome.py`
  The registry of homes: each key's home (code or factory), the branch and file names, which paths the branch holds, and the check that a file holds only its own keys
- `plugins/factory/sfactory/configbranch.py`
  The one writer and the history: a checked fast-forward commit on `factory/config`, its log, the inverse of a commit, creating the branch and its ruleset
- `plugins/factory/sdlc/blocks/flow-change.toml`
  The script step `factory step flow-change`: a flow's ops as one checked commit
- `plugins/factory/sdlc/flows/flow-change.json`
  The one-step flow the `flow.change` action starts
- `tests/test_confighome.py`
  The registry: every key has a home, the reference matches the registry, wrong-home refusals
- `tests/test_configbranch.py`
  The writer's contract: check, fast-forward, conflict, run-keyed retry, history, revert
- `tests/test_config_fence.py`
  An agent step cannot write the config
- `engine/tests/test_config_live.py`
  End to end on the engine's test environment: a change is live for the next run, a bad one is refused, two at once conflict

## Modified Files

- `plugins/factory/sfactory/config.py`
  `Revision` (the code commit and the config commit), the one reader `revision` / `load_at`, `parse_raw` reading two files, the pair pinned and read back; `declared()` gains each key's home
- `plugins/factory/sfactory/flow.py`
  `at_ref`, `_extract`, `_pinned`, `pin_run`, `unpin_run` take the pair; `publish_change` ends in a commit for a factory-home change; `commit_ops` writes a flow change to the branch; the flow PR openers for flow edits go
- `plugins/factory/sfactory/settingskinds.py`
  Each kind names its home; factory-home kinds write `<dir>/settings.toml`, are checked, and commit; code-home kinds still open a PR; the `revert` and `move` kinds
- `plugins/factory/sfactory/sdlc.py`
  `live_problems`: the check of a resolved flow set against the running build; `load` reads the overlaid folder
- `plugins/factory/sfactory/cli.py`
  The `settings-change` and `flow-change` steps commit; `factory config history`, `factory config revert`, `factory config move`; `factory config` shows each key's home
- `plugins/factory/sfactory/guard.py`
  An agent step may never push, delete or write `factory/config`
- `plugins/factory/sfactory/engine.py`
  `newer_reads` asks about the pair
- `plugins/factory/sdlc/catalog.toml`
  `settings.change` says it commits live (and takes the `revert` and `move` kinds); the new `flow.change` action
- `plugins/factory/sdlc/blocks/settings-change.toml`
  The step's words: commits or opens a PR by the kind's home
- `plugins/factory/sdlc/flows/settings-change.json`
  The flow's description: live for the next step, no PR for a factory-home kind
- `engine/engine/api.py`
  The `config-history` read; `config-revert` action; `flow-change` and `draft-publish` start `flow.change`; each setting's read carries its home, who, when, why
- `engine/engine/ops.py`
  Its fifteen `at_ref(root, f"origin/{default}")` calls become `config.revision`; `publish_draft` and `flow-change` start the action; the history read
- `engine/engine/settings_change.py`
  `flow_change` beside `change`: starts `flow.change` and returns once the run is recorded
- `engine/engine/desk/pages.py`
  The history section of the project's Settings tab with its revert button; every setting form shows its home
- `engine/engine/desk/server.py`
  Posts of the revert form
- `engine/engine/activities/flows.py`
  Reads the pair through `config.revision`
- `engine/engine/activities/repo.py`
  Same
- `engine/engine/activities/support.py`
  Same
- `engine/engine/feedkinds.py`
  Same; a push to `factory/config` is a change the feed reads
- `engine/engine/production.py`
  Same
- `engine/engine/schedules.py`
  Same
- `engine/engine/steps.py`
  Same
- `engine/engine/support/adapters.py`
  Same
- `engine/engine/support/cli.py`
  Same
- `engine/engine/support/service.py`
  Same
- `plugins/factory/sfactory/brief.py`
  Same
- `plugins/factory/sfactory/ci/control.py`
  Same
- `plugins/factory/sfactory/designscope.py`
  Same
- `plugins/factory/sfactory/dispatch_steps.py`
  Same
- `plugins/factory/sfactory/lenses.py`
  Same
- `plugins/factory/sfactory/runner.py`
  Same
- `plugins/factory/sfactory/tasks/cli.py`
  Same
- `plugins/factory/sfactory/tasks/steps.py`
  Same
- `.github/workflows/ci.yml`
  Fetches `factory/config` and runs `sdlc check` on the pair, so a code PR that would break the live config fails
- `docs/BACKLOG.md`
  D-11 and D-14 amended (floors stay on the default branch; flows and factory settings live on `factory/config`); folds in #361
- `docs/factory-toml.md`
  Every key names its home; the one-time move; a refusal names the home
- `docs/factory-sdlc.md`
  A settings change and a flow change are commits; history and revert; runs follow at the next step
- `tests/test_settings_kinds.py`
  Kinds by home, the `revert` and `move` kinds
- `tests/test_flow_pin.py`
  The pair pinned, kept and let go
- `engine/tests/test_every_face.py`
  Each key's home is shown by its read and its action; a key with no home fails
- `engine/tests/test_api.py`
  The history read and the revert action
- `engine/tests/test_flows_desk.py`
  Reads through the one reader
- `engine/tests/test_support.py`
  Reads through the one reader

Totals: 8 new, 43 modified, 0 deleted

## Key Decisions

- Why a pair of commits, not one? The code and the config move on their own; a run is pinned to both, and #695 will repin only the config.
- Why is revert a kind of the same action? "Undo" is "apply an earlier revision"; it refuses, naming the path, when a later change touched it, instead of guessing a merge.
- Why are stray keys ignored during the move? So the copy-then-remove move reads one value at every moment, the way retired keys already are.

## Open Questions

- Build whole or in three slices? Recommended: whole; the reader, writer and faces only work together.
- Where do `[machine]` and practice addenda live? Recommended: on the config branch.
- Which `[deploy]` keys stay with the code? Recommended: the record, the service list and each environment's health path.
- Who may push the branch? Recommended: block deletion and force now, restrict to the factory's identity with #444.
- A form mixing both homes? Recommended: refused, naming both.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
