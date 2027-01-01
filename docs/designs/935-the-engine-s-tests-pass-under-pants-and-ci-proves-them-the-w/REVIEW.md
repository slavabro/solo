# Review: #935 — The engine's tests pass under Pants and CI proves them the way a machine runs them

**Design:** [design.md](design.md)

## What This Does

This change lets the engine's tests pass under Pants on a machine, so changes to the engine can land through a flow
again. CI keeps running the engine's tests as it does today.

- The failures come from a handful of causes, and none of them is in the engine's logic:
  - Some files are not declared to Pants: the compose file, the lock file, the recorded histories, one design doc,
    `home/bin/factory`, one plain-tests helper, and the modules a test runs with `python -m`.
  - Pants hides the plugin's `.claude-plugin/` folder by default.
  - A child process a test starts cannot find the sandbox's code.
  - Two Desk tests read the git origin of the checkout that runs them.
  - Three Desk tests scan this machine's agent transcripts for the cost pages, and time out on a machine that has run
    a lot.
- Each cause is fixed where it arises. No test is skipped or retried.
- The proof is this run's own tests step. It runs every engine test under Pants, because the engine's BUILD file
  changed, and it must pass.

## New Files

- `tests/test_child_roots.py`
  A child started in another folder finds the tests' helpers and the factory's code, and a grandchild started in another folder finds the roots its parent was given relative to its folder

## Modified Files

- `pants.toml`
  `[GLOBAL] pants_ignore.add` lets `.claude-plugin/` and `.github/` back in, the two dot-folders a test reads. Pants drops every other dot-folder, so `plugins/factory/.claude-plugin/plugin.json` (the manifest) was in no sandbox
- `engine/BUILD`
  New resources: `infra` (the compose file and Temporal's config), `lock` (the lock file as a file) and `histories` (the recorded histories). Adds the `overrides` entries that name them, plus `//:docs`, `//:home` and `tests/test_runlog.py`, on each module that reads them. Departure from the plan: `tests/test_desk.py` declares the Desk's `engine/desk/__main__.py`, which `DeskRestartTest` runs with `python -m engine.desk` and no import names
- `plugins/factory/BUILD`
  `overrides` on the two plugin modules the engine's tests run that name another file of the checkout: `sfactory/engine.py` gets `engine:infra` and `//:home`; `sfactory/org.py` gets `//:home`. Each entry keeps `:data`, because Pants replaces the target's `dependencies` with the entry's
- `engine/tests/test_flow_engine.py`
  Departure from the plan: one test turns the engine's upkeep schedule off and its runs wait for `go`, so no pass over the outbox sends what the test's second send is to answer for. Its assertions are unchanged
- `runtime/BUILD`
  Departure from the plan: the same declarations for the runtime's tests (the golden runs' fixtures, and the modules a test loads by name or runs with `-m`)
- `tests/isolation.py`
  Each import root the test tool gives as a relative path goes onto `PYTHONPATH` as an absolute folder. A child process a test starts (a Desk, `python -c`) then imports from any folder. Under `unittest` nothing changes. Departure from the plan: the tests get their own `CLAUDE_CONFIG_DIR`, so no test reads this machine's agent transcripts
- `tests/repo/test_isolation.py`
  Departure from the plan: a guard (`test_no_test_reads_this_machines_agent_transcripts`) that no test reads this machine's agent transcripts
- `engine/tests/test_desk.py`
  `Isolated` records a fixture checkout, with its own origin, as the installed source, so a Desk test never reads the origin of the checkout that runs it. Adds a red-first test

Totals: 1 new, 8 modified, 0 deleted

## Key Decisions

- Why declare each file on the module that reads it, not on each test? Pants carries a module's declarations into every
  sandbox that holds that module. One entry covers every test that runs it.
- Why fix the Desk tests in their fixture, not in the engine? The engine is right to fall back to its own checkout. The
  tests must not depend on the real checkout's git, which a sandbox does not have.

## Open Questions

- Re-including `.claude-plugin/` also gives the skillcheck tests their manifest under Pants, in CI too. Recommended:
  keep it, because it is the file those tests declare.

## Left for later

- Run the engine's CI shards through Pants, and the runtime's tests in CI's Tests job.
- Add a gate check that fails on the next undeclared file, and one that holds CI to every test a machine runs under
  Pants.
- Remove the Engine CI check's claim of a type-check it never runs.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
