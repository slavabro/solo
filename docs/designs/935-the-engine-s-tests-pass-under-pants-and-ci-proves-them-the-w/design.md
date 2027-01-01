# #935: The engine's tests pass under Pants and CI proves them the way a machine runs them

**Design:** approved

## Description

Since task 899, a machine's `tests` group runs every Python test through Pants. Under Pants the engine's tests fail:

- 280 failed in run `feature-delivery-20270101-072252-macbook-pro-m4-0000` (tests-1).
- On main on 1 Jan, 25 of the engine's 60 test files failed.

So every change that touches `engine/` stops at its tests step. The failures come from five causes, none of them in the
engine's logic:

- Undeclared files, among them modules a test runs with `-m`.
- A dot-folder that Pants hides.
- Relative import roots in child processes.
- Desk tests that read the git origin of the checkout that runs them.
- Desk tests that scan this machine's agent transcripts (found in the tests step's fourth run).

This change fixes each cause where it arises, so that `pants test engine/tests::` passes on a machine. CI keeps running
the engine's tests as it does today.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `pants.toml` | Modify | `[GLOBAL] pants_ignore.add` lets `.claude-plugin/` and `.github/` back in, the two dot-folders a test reads. Pants drops every other dot-folder, so `plugins/factory/.claude-plugin/plugin.json` (the manifest) was in no sandbox |
| 2 | `engine/BUILD` | Modify | New resources: `infra` (the compose file and Temporal's config), `lock` (the lock file as a file) and `histories` (the recorded histories). Adds the `overrides` entries that name them, plus `//:docs`, `//:home` and `tests/test_runlog.py`, on each module that reads them. Departure from the plan, found in the tests step's second run: `tests/test_desk.py` declares `engine/engine/desk/__main__.py`, the module `DeskRestartTest` runs with `python -m engine.desk` and no import names (cause 10) |
| 3 | `plugins/factory/BUILD` | Modify | `overrides` on the two plugin modules the engine's tests run that name another file of the checkout: `sfactory/engine.py` gets `engine:infra` and `//:home`; `sfactory/org.py` gets `//:home`. Each entry keeps `:data`, because Pants replaces the target's `dependencies` with the entry's |
| 4 | `tests/isolation.py` | Modify | Each import root the test tool gives as a relative path goes onto `PYTHONPATH` as an absolute folder. A child process a test starts (a Desk, `python -c`) then imports from any folder. Under `unittest` nothing changes. Departure from the plan, found in the tests step's fourth run: `CLAUDE_CONFIG_DIR` is set to the tests' own state folder (and `claude` added to `TESTS_OWN`), so no test reads this machine's agent transcripts (cause 11) |
| 5 | `tests/test_child_roots.py` | Create | A child started in another folder finds the tests' helpers and the factory's code, and a grandchild started in another folder finds the roots its parent was given relative to its folder |
| 6 | `engine/tests/test_desk.py` | Modify | `Isolated` records a fixture checkout, with its own origin, as the installed source, so a Desk test never reads the origin of the checkout that runs it. Adds a red-first test |
| 7 | `engine/tests/test_flow_engine.py` | Modify | Departure from the plan, found in the tests step's second run: `OneRunAtATime.test_the_same_event_owed_and_sent_twice_starts_one_run` turns the upkeep schedule off and its runs' step waits for `go` (see Open Questions); its assertions are unchanged |
| 8 | `runtime/BUILD` | Modify | Departure from the plan, the same classes in the runtime's tests: `fixtures` (the golden runs' files) on `tests/process_golden.py`, and the modules a test loads by name or runs with `-m` (`bad_sandbox_workflows.py`, the bindings' `__main__.py`) on their tests, the class of cause 10 |
| 9 | `tests/repo/test_isolation.py` | Modify | Departure from the plan, found in the tests step's fourth run: the guard `test_no_test_reads_this_machines_agent_transcripts`. A process that imports `isolation` from a shell with no `CLAUDE_CONFIG_DIR` finds `usage.PROJECTS` inside the tests' own state folder (cause 11) |

## Technical Design

### The causes and their fixes

| # | Failures | Root cause | Fix at the cause |
|---|---|---|---|
| 1 | 270 `FileNotFoundError: <sandbox>/engine/infra/docker-compose.yml`, and `test_pins` | `engine/tests/devserver.py` (`COMPOSE`), `sfactory/engine.py` (`FACTORY / COMPOSE`) and `test_pins` read a file no target owns | `engine:infra`, named by `tests/devserver.py` in `:test-helpers`, by `sfactory/engine.py` in `plugins/factory:code`, and by `test_pins` |
| 2 | `engine/requirements.lock` not found (`test_pins`) | `:reqs` brings the lock's packages, not the file | `engine:lock`, named by `test_pins` |
| 3 | 4 `<sandbox>/engine/tests/histories/*.json` | the replay tests read files no target owns | `engine:histories`, named by `test_flow_wait`, `test_flow_engine`, `test_support` and `test_endings_faces` |
| 4 | 1 `<sandbox>/docs/designs/design-system.md` | `test_desk_design` reads `ROOT / "docs/designs/design-system.md"` | `//:docs` on `test_desk_design` |
| 5 | `home/bin/factory` not found (`test_pin` and the tests whose flows run it) | eight engine tests run or symlink `ROOT / "home" / "bin" / "factory"` (`test_actions`, `test_backlog_engine`, `test_config_live`, `test_flow_engine`, `test_flows_desk`, `test_pin`, `test_scenarios`, `test_support`). `sfactory/engine.py` and `sfactory/org.py` name `home/` too | `//:home` on each of them |
| 6 | `GitHubReadTest…manifests_names` (`'' != 'solo'`) | Pants's default `pants_ignore` drops every `.*/` folder before a glob runs, so `plugins/factory:data` never holds `.claude-plugin/plugin.json` | `pants.toml`: `pants_ignore.add = ["!.claude-plugin/", "!.github/"]` |
| 7 | `No module named 'factory_runtime'` (2: `test_figures_imports_no_page`, and `DeskRestartTest`, "the desk never answered", which had cause 10 too), and `engine/tests/test_isolation.py` | Pants gives pytest its source roots as relative paths (`.:engine:plugins/factory:runtime:tests`), and the pex passes them on to children as they are. A child started in `engine/` looks for `engine/runtime` | `tests/isolation.py`, which every test process imports first, puts each relative root on `PYTHONPATH` as an absolute folder |
| 8 | `No module named 'test_runlog'` (1) | `test_isolation`'s child imports `tests/test_runlog.py` by a path it builds, which Pants cannot infer | `tests/test_runlog.py` declared on `test_isolation` |
| 9 | `ClockTest` (`unexpectedly None`) and `test_live_reads` ("no page tries overview.plan on /") | `Isolated` leaves no installed source recorded, so `install.deploy_source()` falls back to `install.FACTORY`, the checkout the code runs from, and asks for its git origin. The sandbox has no `.git`, so `enginedeploy.plan` is `None` | `Isolated` records a fixture checkout with its own origin |
| 10 | `DeskRestartTest` still "the desk never answered" (found in the tests step's second run), and the runtime's `test_live_client.FolderTest` (`No module named factory_runtime.live.bindings.web.__main__`) | a test runs a module with `python -m` (`engine.desk`, a binding's `__main__.py`) that no import names, so Pants leaves it out of the sandbox | the module declared on the test that runs it: `engine/engine/desk/__main__.py` on `tests/test_desk.py` in `engine/BUILD`; the runtime's in `runtime/BUILD` (Files row 8) |
| 11 | 3 Desk tests time out on `GET /` (`test_backlog_engine…dispatch…`, `test_live_desk.DeclaredTest…`, `test_live_reads.ARefreshReadsOnlyWhatIsKept…`; found in the tests step's fourth run) | the overview reads the costs, and `sfactory/usage.py` `PROJECTS` (`$CLAUDE_CONFIG_DIR` or `~/.claude`, then `projects`) scans every transcript this machine holds, for longer the more it has run | `tests/isolation.py` sets `CLAUDE_CONFIG_DIR` to the tests' own state folder (Files row 4), held by the guard in `tests/repo/test_isolation.py` (Files row 9) |

### Where a declaration goes

A declaration goes on the module that names the file:

- A test that opens a history declares `:histories`.
- The plugin module that runs `home/bin/factory` declares `//:home` in its own entry.

Pants applies a module's `dependencies` to every sandbox that holds the module, so every test that runs it has the file.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Scope | the engine's tests pass under Pants on a machine; CI is unchanged | The person's ask: the smallest change that lets engine changes land. The rest is under "Left for later" |
| Where a declaration goes | on the module that names the file | It travels with the module into every sandbox that holds it. One entry, not one per test |
| Children's import roots | absolute `PYTHONPATH` in `tests/isolation.py` | One place every test process imports first. No Pants option substitutes the sandbox's path, because `[test] extra_env_vars` values are literal |
| Desk tests and the host's git | a fixture source in `Isolated` | The test owns which checkout is "installed". No `deploy-source.toml` is written, because `SafetyTest` asserts none exists |

### Code Examples

```toml
# pants.toml  (the [GLOBAL] table, whole)
[GLOBAL]
pants_version = "2.33.2"
backend_packages = ["pants.backend.python"]
# Pants leaves every folder whose name starts with a dot out of every sandbox (its default pants_ignore, `.*/`): the
# dot-folders a module reads are let back in here (the plugin's manifest, the workflows)
pants_ignore.add = ["!.claude-plugin/", "!.github/"]
```

```python
# engine/BUILD  (whole)
python_requirements(name="reqs", source="requirements.lock")
python_sources(name="code", sources=["engine/**/*.py"])
# The dev server's pin is in the compose file, which tests/devserver.py reads
python_sources(name="test-helpers", sources=["tests/**/*.py", "!tests/**/test_*.py"],
               overrides={"tests/devserver.py": {"dependencies": [":infra"]}})
# What the engine's code and tests read by its path: the compose file and Temporal's config, the lock as a file (`:reqs`
# brings its packages, not the file), the histories the replay tests read. A module that names one declares it in its
# own entry, so every sandbox that holds the module holds the file
resources(name="infra", sources=["infra/**/*"])
resources(name="lock", sources=["requirements.lock"])
resources(name="histories", sources=["tests/histories/*.json"])
# A test that lists a folder of Python names the area whole (tests/repo/test_scans_declared.py holds every test to it)
python_tests(
    name="tests",
    sources=["tests/**/test_*.py"],
    overrides={
        ("tests/test_flow_next_attempt.py", "tests/test_liveness.py", "tests/test_recorded.py", "tests/test_sleeps.py"):
            {"dependencies": [":code"]},
        "tests/test_flow_wait.py": {"dependencies": [":code", ":histories"]},
        ("tests/test_flow_engine.py", "tests/test_support.py"): {"dependencies": [":histories", "//:home"]},
        "tests/test_endings_faces.py": {"dependencies": [":histories"]},
        ("tests/test_actions.py", "tests/test_backlog_engine.py", "tests/test_config_live.py", "tests/test_flows_desk.py",
         "tests/test_pin.py", "tests/test_scenarios.py"): {"dependencies": ["//:home"]},
        "tests/test_every_face_waits.py": {"dependencies": [":code", "plugins/factory:code"]},
        "tests/test_desk_design.py": {"dependencies": ["//:docs"]},
        "tests/test_pins.py": {"dependencies": [":lock", ":infra"]},
        # its child imports the plain tests' helper by a path it builds (sys.path.insert), which no import names
        "tests/test_isolation.py": {"dependencies": ["tests/test_runlog.py"]},
        # DeskRestartTest runs the desk as its service does (`python -m engine.desk`), a module no import names
        "tests/test_desk.py": {"dependencies": ["engine/engine/desk/__main__.py:../../code"]},
    },
)
# The engine's Python as text, for a test of another area that scans it: it brings none of its imports (no Temporal)
files(name="text", sources=["**/*.py"])
```

```python
# plugins/factory/BUILD  (whole)
# The plugin's code reads its data at run time (flows, blocks, catalogs, skills): a sandbox holds it with the code.
# A module that names another file of the checkout by its path declares it in its own entry, which replaces the
# target's `dependencies` (so each keeps `:data`): every test that runs the module then has it.
python_sources(
    name="code",
    sources=["**/*.py"],
    dependencies=[":data"],
    overrides={
        "sfactory/engine.py": {"dependencies": [":data", "engine:infra", "//:home"]},  # the compose file, home/bin/factory
        "sfactory/org.py": {"dependencies": [":data", "//:home"]},  # home/skills
    },
)
resources(name="data", sources=["**/*", "!**/*.py", "!**/BUILD", "!**/__pycache__/**"])
```

```python
# tests/isolation.py  (after the imports, before STATE is made)
# The test tool gives a test its import roots as folders relative to its sandbox (Pants: `.`, `engine`,
# `plugins/factory`, `runtime`, `tests`), which a child started in another folder (a Desk in engine/, `python -c` in a
# test's folder) would look for there. Each reaches every child as the absolute folder it is, ahead of what the child is
# given; a run with no relative root (unittest from the checkout) changes nothing (tests/test_child_roots.py).
_ROOTS = [os.path.abspath(p) for p in sys.path if p and not os.path.isabs(p)]
if _ROOTS:
    os.environ["PYTHONPATH"] = os.pathsep.join([*_ROOTS, *filter(None, [os.environ.get("PYTHONPATH")])])
```

```python
# tests/test_child_roots.py  (new)
"""A child a test starts with this interpreter (a Desk, `python -c "import …"`) imports what the test imports, from any
folder: the import roots the test tool gives a test as paths relative to its sandbox reach the child as absolute ones
(tests/isolation.py)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

import isolation  # noqa: F401 — the user's state is never touched, and the children get the roots


# a child that exits 0 when it finds the tests' helpers and the factory's code
FIND = ("import importlib.util, sys; "
        "sys.exit(0 if all(importlib.util.find_spec(m) for m in ('isolation', 'sfactory')) else 1)")


class AChildFindsTheRoots(unittest.TestCase):
    def test_a_child_started_in_another_folder_finds_the_tests_helpers_and_the_factorys_code(self):
        with tempfile.TemporaryDirectory() as elsewhere:
            done = subprocess.run([sys.executable, "-c", FIND], cwd=elsewhere, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_grandchild_finds_the_roots_its_parent_was_given_relative_to_its_folder(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(isolation.__file__)))
        given = ["tests", os.path.join("plugins", "factory")]
        # the child is given its roots as the test tool gives them (relative, on sys.path: Python makes a relative
        # PYTHONPATH absolute itself), imports isolation first as every test does, and starts a grandchild elsewhere
        child = ("import json, os, subprocess, sys; "
                 f"sys.path[:0] = {given!r}; "
                 "import isolation; "
                 "print(json.dumps([p for p in sys.path if p and not os.path.isabs(p)]), flush=True); "
                 f"sys.exit(subprocess.run([sys.executable, '-c', {FIND!r}], cwd=sys.argv[1]).returncode)")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        with tempfile.TemporaryDirectory() as elsewhere:
            done = subprocess.run([sys.executable, "-c", child, elsewhere], cwd=root, env=env, capture_output=True,
                                  text=True)
        seen = json.loads(done.stdout.splitlines()[0] if done.stdout else "[]")
        # its given roots lead what it has; an interpreter the test tool made adds relative roots of its own after them
        self.assertEqual(seen[:len(given)], given, done.stderr)
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
```

```python
# engine/tests/test_desk.py  (the class Isolated, whole, and a new test class after it)
class Isolated:
    """The desk's token, engine.toml and builds in a temp dir, never this machine's own install; and its Desk never
    reaches this machine's own engine: a test that needs Temporal names its test server's address. The installed
    source is a fixture checkout with an origin of its own: with none recorded, the deploy source falls back to the
    checkout this code runs from (sfactory/engine.py `deploy_source`) and reads its git origin, which a test's sandbox
    does not have and a CI checkout has as the real repository."""

    ORIGIN = "https://forge.invalid/o/factory.git"

    def isolate(self, case: unittest.TestCase) -> Path:
        tmp = leftovers.Folder()
        case.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        connect = desk_server.get_client

        async def never_the_machines(temporal):
            if temporal.server_url.endswith(f":{EngineSettings.server_port}"):
                raise AssertionError(f"a test's Desk must not reach this machine's engine ({temporal.server_url})")
            return await connect(temporal)

        guard = mock.patch.object(desk_server, "get_client", never_the_machines)
        guard.start()
        case.addCleanup(guard.stop)
        for name, value in (("DESK_TOKEN", base / "desk.token"), ("CLI_TOKEN", base / "cli.token"),
                            ("SETTINGS", base / "engine.toml"),
                            ("BUILDS", base / "builds"), ("CURRENT", base / "current"), ("SOURCE", base / "source"),
                            ("DEPLOY_SOURCE", base / "deploy-source.toml"), ("DEPLOY_LOCK", base / "deploy.lock")):
            patch = mock.patch.object(install, name, value)
            patch.start()
            case.addCleanup(patch.stop)
        checkout = base / "checkout"
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        subprocess.run(["git", "-C", str(checkout), "remote", "add", "origin", self.ORIGIN], check=True)
        install.SOURCE.write_text(f"{checkout}\n")
        return base


class AnIsolatedDeskReadsNoCheckoutOfItsOwn(unittest.TestCase, Isolated):
    def test_its_deploy_plan_comes_from_the_fixtures_source_whatever_checkout_runs_the_tests(self):
        base = self.isolate(self)
        elsewhere = leftovers.Folder()
        self.addCleanup(elsewhere.cleanup)
        made, real = [], install.deploy_source

        def seen(*args, **kwargs):  # the source the plan is built from, as it returns it
            made.append(real(*args, **kwargs))
            return made[-1]

        with (mock.patch.object(install, "FACTORY", Path(elsewhere.name)),  # no git, as a test's sandbox is
              mock.patch.object(install, "deploy_source", seen)):
            got = enginedeploy.plan(base)
        self.assertEqual([source.url for source in made], [self.ORIGIN])
        self.assertIsNotNone(got)
        self.assertEqual(got.source, install.home_form(made[0].root))
```

## Principles

- principles.reuse: Reuses what is already there:
  - Pants' `resources` and `overrides`;
  - the root BUILD groups `//:docs` and `//:home`;
  - `tests/isolation.py`, the one module every test process imports first;
  - the `Isolated` fixture.

  Weighed and rejected:
  - per-test copies of each plugin module's files;
  - a Pants option for the children's roots (none substitutes the sandbox's path).
- principles.a-flow: No flow, step or block changes. The tests step keeps running `factory verify`.
- principles.generic: Nothing names a project. The isolation fix holds for any tool that gives relative roots, and the
  fixture origin is `forge.invalid`.
- principles.root-cause: Each class of failure is fixed where it arises:
  - the undeclared file, on the module that names it;
  - the ignored dot-folder, in `pants_ignore`;
  - the relative roots, at the module every test imports first;
  - the host's git, in the fixture that owns "installed".

  There are no skips, retries or exception lists. The guard that makes the next undeclared file fail in the gate is
  under "Left for later".
- principles.simple: Each part traces to a failure in the logs or in the person's list from main. The CI and guard parts
  are left out, as the person asked.
- principles.prior-art: Read:
  - Pants' guidance: declare `resources` for the data a test reads; `overrides` replace fields; the default
    `pants_ignore` drops `.*/`.
  - Bazel's `data = [...]` on the target that reads the data, and absolute runfiles paths for children.

  Taken: declaration at the reader, and absolute roots for children.
- principles.scales: A new reader is one BUILD entry, which is data.
- principles.a-setting: No tunable is added.
- principles.one-owner:
  - Which files a sandbox holds is owned by the BUILD files.
  - Which dot-folders are let back in is owned by pants.toml.
  - Which checkout a Desk test treats as installed is owned by `Isolated`.
- principles.one-pattern: No page.
- principles.decision-first: No page or report. `REVIEW.md` leads with the scope.
- principles.no-magic-values: No chosen value. The one outside fact, that Pants drops dot-folders, is cited to Pants'
  `pants_ignore` default. No test sleeps.
- principles.code-over-agent: No agent step or skill changes.

## Constraints & Verification

- **Names:** the new targets are `engine:infra`, `engine:lock` and `engine:histories`; the new module is
  `tests/test_child_roots.py`; the new class is `AnIsolatedDeskReadsNoCheckoutOfItsOwn`.
- **Override entries:**
  - An entry replaces its target's `dependencies`, so a `python_sources` entry repeats `:data`.
  - A file goes in one override key only, because Pants refuses a file in two keys. That is why `test_flow_wait.py`
    leaves the `:code` tuple.
- **A further failure under Pants in the tests step:** fix it at its cause the same way. Declare the file on the module
  that names it, in that module's BUILD entry. If the BUILD is not in the Files table, say so in the build's record.
  Never skip, remove or retry a test.
- **Do not:**
  - Touch CI (`.github/workflows/ci.yml`, `.factory.toml`).
  - Add `[test] extra_env_vars` for roots.
  - Write `deploy-source.toml` in `Isolated`.
  - Run a whole suite on the machine.
- **The proof:** this run's tests step. It runs the engine's tests under Pants because `engine/BUILD` changed, and it
  must pass. The build agent cannot run Pants in its sandbox (task 932), so it runs only the unittest-run tests named
  below.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `test_a_child_started_in_another_folder_finds_the_tests_helpers_and_the_factorys_code` | `tests/test_child_roots.py` | tests (Pants) | A child with `cwd` in a temporary folder finds `isolation` and `sfactory`. It fails under Pants before the `isolation.py` change |
| 2 | `test_a_grandchild_finds_the_roots_its_parent_was_given_relative_to_its_folder` | `tests/test_child_roots.py` | tests (Pants), and it runs under unittest | A child given `tests` and `plugins/factory` as relative `sys.path` entries (as the test tool gives them) imports `isolation`, and a grandchild it starts in a temporary folder finds `isolation` and `sfactory`. It asserts the child saw both relative roots, and fails before the `isolation.py` change, under unittest too |
| 3 | `test_its_deploy_plan_comes_from_the_fixtures_source_whatever_checkout_runs_the_tests` | `engine/tests/test_desk.py` | tests (Pants), and it runs under unittest | With `install.FACTORY` at a folder with no git, the one source `enginedeploy.plan` is built from has the fixture's origin, and the plan's `source` is that source's folder. It fails before the `Isolated` change, under unittest too |
| 4 | the engine's failing tests, unchanged (the 280 in the 926 run; the 25 files on main, among them `test_isolation`, `test_pin` and `test_pins`) | `engine/tests/` | tests (Pants), this run's tests step | `pants test engine/tests::` passes |

Fixtures reused: `leftovers.Folder` and `Isolated` in `engine/tests/test_desk.py`, and `tests/isolation.py`'s state.

## Implementation Checklist

1. [x] Add `pants_ignore.add = ["!.claude-plugin/", "!.github/"]` to `[GLOBAL]` in `pants.toml`, with its comment.
2. [x] Rewrite `engine/BUILD` as shown.
3. [x] Rewrite `plugins/factory/BUILD` as shown.
4. [x] Add the absolute-roots block to `tests/isolation.py`.
5. [x] Create `tests/test_child_roots.py`.
6. [x] Change `Isolated` and add `AnIsolatedDeskReadsNoCheckoutOfItsOwn` in `engine/tests/test_desk.py`.
7. [x] Run the tests named in Testing Approach and fix what they report:
   - `(cd engine && python -m unittest tests.test_desk.AnIsolatedDeskReadsNoCheckoutOfItsOwn tests.test_desk.GitHubReadTest tests.test_isolation tests.test_pin tests.test_pins)`
     under unittest;
   - `(cd tests && python3 -m unittest test_child_roots.AChildFindsTheRoots.test_a_grandchild_finds_the_roots_its_parent_was_given_relative_to_its_folder)` under unittest;
   - tests 1, 2 and 4 under Pants, in this run's tests step.

## Acceptance Criteria

- [x] `pants test engine/tests::` passes on a machine: this run's tests step, which selects every engine test because
  `engine/BUILD` changed.
- [x] `engine/BUILD` declares `infra`, `lock` and `histories`, and each engine module that names one of them, or
  `docs/`, `home/` or `tests/test_runlog.py`, declares it in its own entry.
- [x] `plugins/factory/BUILD` declares `engine:infra` and `//:home` on `sfactory/engine.py`, and `//:home` on
  `sfactory/org.py`, each keeping `:data`.
- [x] `pants.toml` re-includes `.claude-plugin/` and `.github/`, and `GitHubReadTest` passes under Pants.
- [x] A child process a test starts imports the sandbox's roots from any folder (`tests/test_child_roots.py`). So
  `test_figures_imports_no_page`, `DeskRestartTest` and `engine/tests/test_isolation.py` pass under Pants.
- [x] `Isolated` records a fixture source with its own origin, and no Desk test reads the running checkout's git
  (test 3). `ClockTest` and `test_live_reads` pass under Pants.
- [x] No engine test is skipped, removed or retried. CI's workflow and `.factory.toml` are unchanged.

## Open Questions

- [x] Scope. Decided by the person: only the engine's tests passing under Pants on a machine. The CI and guard parts
  are under "Left for later".
- [ ] `ClockTest`'s `None` reading is inferred to be `overview.plan`: it is the only declared fetch that gives `None`
  without an error, and the log does not name the subTest. Recommended: test 3 proves the cause under unittest. If
  `ClockTest` still fails in the tests step, its subTest names the kind, and that is fixed at its cause.
- [ ] `test_pin` also runs `python3` from PATH (the hook's shape). Recommended: nothing beyond `//:home`, because the
  log names `home/bin/factory` as the failure. If the tests step shows an interpreter other than the test's own, fix it
  at its cause.
- [ ] Re-including `.claude-plugin/` gives `//:manifest` its file for the first time, so `tests/test_skillcheck.py` now
  reads it under Pants, in CI's `pants test tests::` too. Recommended: keep it. It is the file that test declares, and
  this is the reading it had under unittest.
- [x] Split into sub-tasks? No. Six files, one cohesive change.
- [ ] The tests step's second run found `OneRunAtATime.test_the_same_event_owed_and_sent_twice_starts_one_run`
  failing with no sandbox cause. The engine's own passes over the outbox (the upkeep pass every 180 s, and the news of
  a run's end) sent the owed event before the test's second send could answer for it. Recommended: the test turns
  the upkeep schedule off, and its runs' step waits for the class's `go` file until both sends have answered. Its
  assertions are unchanged, and nothing sleeps or retries (build record, "Tests changed").
- [x] The tests step's fourth run found three Desk tests timing out on `GET /`
  (`test_backlog_engine…dispatch…`, `test_live_desk.DeclaredTest…`, `test_live_reads.ARefreshReadsOnlyWhatIsKept…`),
  with no sandbox cause. The overview reads the costs, and `sfactory/usage.py` `PROJECTS` scans this machine's
  `~/.claude/projects` (4.5 GB here). Its time grows with what the machine has run. Recommended: `tests/isolation.py`
  (Files row 4) gives the tests their own `CLAUDE_CONFIG_DIR`, the way it gives them their own config and share folders.
  A guard in `tests/repo/test_isolation.py` (Files row 9) holds that in place. Written in as cause 11. The three tests
  pass under unittest in 6 s.
- [x] The same run found `test_a_grandchild_finds_the_roots_its_parent_was_given_relative_to_its_folder` failing under
  Pants: the pex's interpreter adds relative roots of its own after the ones the child was given. Recommended: the test
  asserts that the given roots lead the child's relative roots. That is what Testing Approach row 2 asks ("the child saw
  both relative roots"). It still fails before the `isolation.py` change.

## Left for later

- Run the engine's CI shards through Pants (`.factory.toml` `[ci.suites.engine]` as `kind = "command"`, `pants test {units}`), and have CI's Tests job take in the runtime's tests under Pants, with node (`.github/workflows/ci.yml`). Today CI runs the engine's tests by unittest.
- Add a guard in `tests/repo/test_scans_declared.py` that fails when a module the test tool runs names a repository file its sandbox does not hold, reading `overrides` as replacing the target's dependencies. Add a self-check in `tests/repo/test_own_settings.py` that every test target a machine runs under Pants is also in a CI `pants test`.
- Remove the Engine check's type-check claim from `[ci.checks]`: the `types` group runs in no CI job.
