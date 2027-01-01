# Review: #935 — The engine's tests pass under Pants and CI proves them the way a machine runs them

**Design:** [design.md](design.md)

## What This Does

Today no change to the engine can land through a flow. This change lets the engine's tests pass under Pants, and makes
CI run them the way a machine does.

- The 280 failures come from five causes, and none of them is in the engine's logic:
  - Three kinds of files were never declared to Pants (the compose file, the recorded histories, one design doc).
  - Pants hides the `.claude-plugin/` folder by default.
  - A child process a test starts cannot find the sandbox's code.
  - Two Desk tests read the git origin of whatever checkout runs them.
- Each cause is fixed where it arises. No test is skipped or retried.
- A new check in the gate fails on the next file a module reads but never declares. It names the declaration to add,
  so the failure shows up in that change's own gate, not in someone else's run.
- In CI, the engine's shards now run through Pants, and the Tests job takes in the runtime's tests. A second check holds
  that every test a machine runs under Pants also runs under Pants in CI.

## New Files

- `tests/test_child_roots.py`
  A child started in another folder finds the tests' helpers and the factory's code, and every relative root of the process is on the children's path

## Modified Files

- `pants.toml`
  `[GLOBAL] pants_ignore.add` lets `.claude-plugin/` and `.github/` back in, the two dot-folders a test reads. Pants drops every other dot-folder, so `plugins/factory/.claude-plugin/plugin.json` was in no sandbox, and `//:manifest` matched nothing
- `engine/BUILD`
  New resources `infra` (the compose file and Temporal's config), `lock` (the lock file as a file) and `histories` (the recorded histories). Adds the `overrides` entries that name them, plus `//:docs` and `//:home`, on the modules that read them
- `plugins/factory/BUILD`
  `overrides` on the plugin's modules that name another file of the checkout by its path (`sfactory/engine.py`: `engine:infra` and `//:home`; `machine/plan.py`, `machine/kinds/factory.py` and `org.py`: `//:home`; `cli.py`: `//:docs`; `ci/suites.py`: `unitrunner.py`). Each entry keeps `:data`, because Pants replaces the target's `dependencies` with the entry's. Also any more entries the guard's first run names
- `tests/isolation.py`
  Each import root that the test tool gives as a relative path goes onto `PYTHONPATH` as an absolute folder. A child a test starts (a Desk, `python -c`) then imports from any folder. Under `unittest` nothing changes
- `engine/tests/test_desk.py`
  `Isolated` records a fixture checkout, with an origin of its own, as the installed source, so a Desk test never reads the origin of the checkout that runs it. Adds a red-first test that patches `install.FACTORY` to a folder with no git
- `tests/repo/test_scans_declared.py`
  The guard for named files (`unheld`). Every file of the checkout that a module the tool runs names by a repository path must be in its sandbox: declared, imported, or not under an ignored dot-folder. `held` reads an `overrides` entry as Pants does: the entry replaces the target's dependencies, it does not add to them. Adds fixture tests
- `tests/repo/test_own_settings.py`
  New self-check: every test target the tests group runs on a machine is in a `pants test` of CI, either in a job's run or in a suite's `list`
- `tests/repo/test_no_own_settings.py`
  The `SELF_CHECKS` reason for `test_own_settings.py` also says it asks whether CI runs every test target under the test tool
- `.factory.toml`
  A rules file. `[ci.suites.engine]` becomes `kind = "command"`: a unit is a test file, run by `pants test {units}`, after a `setup` that installs Pants's launcher. `[ci.checks]` says each job proves its tests through Pants, and the Engine check no longer claims a type-check it never ran
- `.github/workflows/ci.yml`
  The Tests job runs `pants test tests:: runtime::`, after `setup-node`, which the runtime's browser-binding tests need. The Engine job stays as is: its shards now run Pants

Totals: 1 new, 10 modified, 0 deleted

## Key Decisions

- Why run the engine's shards through Pants, not fold the engine into the Tests job's single Pants run?
  - In the last green run, the engine's tests took about 45 runner-minutes, spread over 6 shards and 9 minutes end to
    end.
  - One job would run them on 2 to 4 cores: about 11 to 22 minutes for the engine alone (a projection).
  - Shards through Pants keep the measured shard count and should stay at or under today's 9 minutes.
  - It needs settings only, no new code.
- Why declare each file on the module that reads it, not on each test? Pants carries a module's declarations into every
  sandbox that holds that module. One entry covers every test that runs it.
- Why fix the Desk tests in their fixture, not in the engine? The engine is right to fall back to its own checkout. The
  tests must not depend on the real checkout's git, which a sandbox lacks and CI has as the real repository.

## Open Questions

- Within a shard count, tests are split by number of files, not by time, because Pants reports only a total.
  Recommended: accept it for now. The count is still measured, and the tiers-in-CI part of task 899 moves to Pants's own sharding.
- Each shard installs Pants's launcher with Pants's documented installer, unpinned. Recommended: accept. The Pants version
  itself is pinned in `pants.toml`.
- The engine's type-check runs on machines but in no CI job, although the Engine check said it did. Recommended: this
  change removes the false claim. [The tiers-in-CI part of task 899 (#899)](https://github.com/slavabro/solo/issues/899) ([its design](../899-tests-are-one-step-a-flow-places-and-configures-like-any-oth/design-part-2.md)), which generates a CI workflow per test group, adds the check.
- The runtime's tests have never run under Pants anywhere. Recommended: CI proves them from now on, and the new check
  catches undeclared files there first.
- The first sharded run has no usable timings. Recommended: accept. It uses the ceiling of 6 shards once and learns from
  then on.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
