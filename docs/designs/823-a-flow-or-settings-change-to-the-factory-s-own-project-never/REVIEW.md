# Review: #823

**Verdict:** a small, safe fix.

**Big picture:** the factory's tests stop reading the factory's own live settings, so a flow or settings change made on the Desk no longer turns CI red.

**Decisions:** tests read what the factory ships (the project of an empty folder) or a fixture project; the real settings are checked only by the existing self-checks and four tests listed with their reasons; one test holds the rule; one test runs the moved tests with #819's patch in place.

**Out of this change (your decision at the build):** `flow-apply` and `settings-change` waiting on the pull request they open. It needs a step to learn its run's pull request from the run, not from the checkout, which is its own task.

## New Files

- `tests/shipped.py`
  `shipped_project()`: the project of an empty temporary folder, so every flow, block and catalog entry is the factory's own
- `tests/test_no_own_settings.py`
  The conformance test: no test module reads the repository's own project outside `SELF_CHECKS`; and the moved tests pass on a copy whose project patches Feature delivery

## Modified Files

- `tests/test_backlog.py`
  6 calls move to `shipped_project()`; the `sdlc.check(config.load(ROOT))` assertion leaves for the self-checks
- `tests/test_report_steps.py`
  2 calls move to `shipped_project()`
- `tests/test_delivery_flow.py`
  `QuickChange` reads `shipped_project()`; its `check` assertion leaves
- `tests/test_step_waits.py`
  `CiWaits` reads `shipped_project()`
- `tests/test_bindings.py`
  Its config is the shipped project's; the test pinning this repository's own binding leaves (`sdlc check` runs it)
- `tests/test_targets.py`
  Its `sdlc.check` of the root leaves (CI's `sfactory sdlc check` runs it)
- `CLAUDE.md`
  States the rule: tests never read this repository's own settings

Totals: 2 new, 7 modified, 0 deleted
