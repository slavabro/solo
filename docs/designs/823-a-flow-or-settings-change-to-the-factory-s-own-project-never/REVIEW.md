# Review: #823

**Verdict:** a small, safe fix.

**Big picture:** the factory's tests stop reading the factory's own live settings, so a flow change on the Desk can land. A change that opens a pull request now waits on it and is seen if red.

**Decisions:** tests read shipped parts; real settings are checked only by existing self-checks; one test holds the rule; `flow-apply` and `settings-change` get a checks step and a lane step.

**Open:** whether a green PR queues by itself (recommended yes).

## New Files

- `tests/shipped.py`
  `shipped_project()`: the project of an empty temporary folder, so every flow, block and catalog entry is the factory's own
- `tests/test_no_own_settings.py`
  The conformance test: no test module loads the repository's own project outside `SELF_CHECKS`
- `tests/test_flow_apply_waits.py`
  The two flows wait on and queue the PR they open, and end at once when nothing was opened

## Modified Files

- `tests/test_backlog.py`
  7 calls move to `shipped_project()`; the `sdlc.check(config.load(ROOT))` assertion (twice) leaves for the self-check list
- `tests/test_report_steps.py`
  2 calls move to `shipped_project()`
- `tests/test_delivery_flow.py`
  `QuickChange` reads `shipped_project()`; its `check` assertion leaves
- `tests/test_step_waits.py`
  `CiWaits` reads `shipped_project()`
- `plugins/factory/sdlc/flows/flow-apply.json`
  `apply` routes `opened` to a new `checks` then `queue`
- `plugins/factory/sdlc/flows/settings-change.json`
  The same two steps after `publish`
- `plugins/factory/sdlc/blocks/flow-apply.toml`
  Declares `outcomes = ["opened"]`
- `plugins/factory/sdlc/blocks/settings-change.toml`
  Declares `outcomes = ["opened"]`
- `plugins/factory/sfactory/flowsteps.py`
  A step that opened a PR reports the `opened` outcome beside its summary
- `plugins/factory/sfactory/settingsstep.py`
  The same, where `factory step settings-change` opens its PR (build agent: find the module that holds that command)

Totals: 3 new, 10 modified, 0 deleted
