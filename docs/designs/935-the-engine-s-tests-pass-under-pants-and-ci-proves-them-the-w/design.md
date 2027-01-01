# #935: The engine's tests pass under Pants and CI proves them the way a machine runs them

**Design:** drafting

## Description

Since task 899, a machine's `tests` group runs every Python test through Pants. CI still runs the engine's tests by
`unittest`, so under Pants they were never run anywhere, and 280 of them fail there (run
`feature-delivery-20270101-072252-macbook-pro-m4-0000`, tests-1). As a result no change to `engine/` can land through
a flow. The 280 failures have five causes, none of them in the engine's logic:

- Three are undeclared files (`engine/infra/`, `engine/tests/histories/`, `docs/`).
- Pants's default ignore hides the `.claude-plugin/` folder.
- A child process gets the sandbox's import roots as relative paths.
- Two Desk tests read the git origin of the checkout that runs them.

This change fixes each cause where it arises. It runs the engine suite's shards through Pants, which keeps the measured
sharding. It also adds two checks. A guard fails on the next undeclared file in the gate. A self-check holds that every
test target the tool runs on a machine also runs under it in CI.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `pants.toml` | Modify | `[GLOBAL] pants_ignore.add` lets `.claude-plugin/` and `.github/` back in, the two dot-folders a test reads. Pants drops every other dot-folder, so `plugins/factory/.claude-plugin/plugin.json` was in no sandbox, and `//:manifest` matched nothing |
| 2 | `engine/BUILD` | Modify | New resources `infra` (the compose file and Temporal's config), `lock` (the lock file as a file) and `histories` (the recorded histories). Adds the `overrides` entries that name them, plus `//:docs` and `//:home`, on the modules that read them |
| 3 | `plugins/factory/BUILD` | Modify | `overrides` on the plugin's modules that name another file of the checkout by its path (`sfactory/engine.py`: `engine:infra` and `//:home`; `machine/plan.py`, `machine/kinds/factory.py` and `org.py`: `//:home`; `cli.py`: `//:docs`; `ci/suites.py`: `unitrunner.py`). Each entry keeps `:data`, because Pants replaces the target's `dependencies` with the entry's. Also any more entries the guard's first run names |
| 4 | `tests/isolation.py` | Modify | Each import root that the test tool gives as a relative path goes onto `PYTHONPATH` as an absolute folder. A child a test starts (a Desk, `python -c`) then imports from any folder. Under `unittest` nothing changes |
| 5 | `tests/test_child_roots.py` | Create | A child started in another folder finds the tests' helpers and the factory's code, and every relative root of the process is on the children's path |
| 6 | `engine/tests/test_desk.py` | Modify | `Isolated` records a fixture checkout, with an origin of its own, as the installed source, so a Desk test never reads the origin of the checkout that runs it. Adds a red-first test that patches `install.FACTORY` to a folder with no git |
| 7 | `tests/repo/test_scans_declared.py` | Modify | The guard for named files (`unheld`). Every file of the checkout that a module the tool runs names by a repository path must be in its sandbox: declared, imported, or not under an ignored dot-folder. `held` reads an `overrides` entry as Pants does: the entry replaces the target's dependencies, it does not add to them. Adds fixture tests |
| 8 | `tests/repo/test_own_settings.py` | Modify | New self-check: every test target the tests group runs on a machine is in a `pants test` of CI, either in a job's run or in a suite's `list` |
| 9 | `tests/repo/test_no_own_settings.py` | Modify | The `SELF_CHECKS` reason for `test_own_settings.py` also says it asks whether CI runs every test target under the test tool |
| 10 | `.factory.toml` | Modify | A rules file. `[ci.suites.engine]` becomes `kind = "command"`: a unit is a test file, run by `pants test {units}`, after a `setup` that installs Pants's launcher. `[ci.checks]` says each job proves its tests through Pants, and the Engine check no longer claims a type-check it never ran |
| 11 | `.github/workflows/ci.yml` | Modify | The Tests job runs `pants test tests:: runtime::`, after `setup-node`, which the runtime's browser-binding tests need. The Engine job stays as is: its shards now run Pants |

## Technical Design

### The five causes and their fixes

| # | Failures (log) | Root cause | Fix at the cause |
|---|---|---|---|
| 1 | 270 `FileNotFoundError: <sandbox>/engine/infra/docker-compose.yml` | `engine/tests/devserver.py` (`COMPOSE`) and `sfactory/engine.py` (`FACTORY / COMPOSE`) read a file that no target owns | `engine:infra`, named by `tests/devserver.py` in `:test-helpers` and by `sfactory/engine.py` in `plugins/factory:code` |
| 2 | 4 `<sandbox>/engine/tests/histories/*.json` | the replay tests read files that no target owns | `engine:histories`, named by `test_flow_wait`, `test_flow_engine`, `test_support` and `test_endings_faces` |
| 3 | 1 `<sandbox>/docs/designs/design-system.md` | `test_desk_design` reads `ROOT / "docs/designs/design-system.md"`; the string never brought it | `//:docs` on `test_desk_design` |
| 4 | `GitHubReadTest…manifests_names` (`'' != 'solo'`) | Pants's default `pants_ignore` drops every `.*/` folder before a glob runs, so `plugins/factory:data` (`**/*`) never holds `.claude-plugin/plugin.json`. The log's line 6 shows the same for `//:manifest` ("Unmatched glob") | `pants.toml`: `pants_ignore.add = ["!.claude-plugin/", "!.github/"]` |
| 5 | `test_figures_imports_no_page` (`No module named 'factory_runtime'`) and `DeskRestartTest` ("the desk never answered": the same import, with its stderr hidden) | Pants gives pytest its source roots as relative paths (`.:engine:plugins/factory:runtime:tests`), and the pex re-exports them to children as they are. A child started in `engine/` looks for `engine/runtime` | `tests/isolation.py`, which every test process imports first, puts each relative root on `PYTHONPATH` as an absolute folder |
| 6 | `ClockTest` (`unexpectedly None`) and `test_live_reads` ("no page tries overview.plan on /") | `Isolated` leaves no installed source recorded, so `install.deploy_source()` falls back to `install.FACTORY`, the checkout the code runs from, and asks for its git origin. The sandbox has no `.git`, so `enginedeploy.plan` is `None`. A CI checkout has one, and there the tests read the real repository | `Isolated` records a fixture checkout with an origin of its own |

With classes 1 to 3 gone, the guard names the reads those failures hid. For example, eight engine tests symlink
`ROOT / "home" / "bin" / "factory"`, so they need `//:home`.

### Where a declaration goes

A declaration goes on the module that names the file:

- A test that opens a history declares `:histories`.
- The plugin module that runs `home/bin/factory` declares `//:home` in its own `overrides` entry.

Every test that runs that module then has the file, and nobody re-declares it test by test. Pants applies the
generator's `dependencies` (or an entry's, which replace them) to each file's target. So a module's declarations travel
with it into every sandbox that holds it.

### The guard (`tests/repo/test_scans_declared.py`)

`test_scans_declared.py` already has a resolver. It reads BUILD files by running them, follows names to repository paths
through `__file__`, `.parents[N]`, `/`, helpers, parameters and imported names, and knows what lies outside the
repository. The guard reuses it and adds a sibling property: every file a module names by a repository path is in its
sandbox. It runs in the gate, beside the scan guard. The areas and owners come from the BUILD files and pants.toml,
never from a list.

- **The modules checked:** every module of a `python_sources` or `python_tests` target that the tool runs (not
  `skip_tests`). These are the code under test and the tests alike.
- **A repository path:**
  - A value built from a `__file__`, the module's own or an imported module's.
  - In a test module, also a relative path (`Path("docs/x.md")`, `open("docs/x.md")`, `Path.cwd()`), because the tool
    runs a test from the repository's root.
  - In a code module, a relative path names a file of the project the code is given, not this checkout, so it is not
    one. `Repo(every, tests)` holds which modules are tests, and `Paths` reads `repo.here(module)`.
- **Named:** the path is a file of the checkout (`files()`). Or it is something under a folder of it other than the
  root: a name the resolver cannot read joined to that folder, or a listing of that folder. Then every non-Python file
  under it is wanted, except BUILD files, which no sandbox holds. Python comes by imports, and the scan guard holds
  listings of Python.
- **Held:**
  - The module's own file, or a module it imports.
  - A file its declarations bring:
    - the sources of a target reached, or a file's own address;
    - the module's `overrides` entry's `dependencies` if it has one (they replace the target's), else the target's;
    - then each reached target's own dependencies in turn.
  - And it is not under a dot-folder that pants.toml does not re-include.
- **Its message names the fix:**
  - `<module>:<line> names <file>, which its sandbox does not hold: declare one of <owners> for it in <BUILD>`.
  - For a dot-folder: `… under .x/, which Pants ignores: re-include it in pants.toml ([GLOBAL] pants_ignore.add = ["!.x/"])`.
- **What it does not read:**
  - A path under the root with a name it cannot read (`ROOT / param`) names no folder to declare. The scan guard treats
    such a path as the root, but here that would demand the whole repository.
  - A string that Pants' asset inference could bring. The log shows `docs/designs/design-system.md` was not brought,
    so the guard credits only explicit declarations.

### CI (`ci.yml`, `[ci.suites.engine]`)

The last green CI run (`53114485477`, 1 Jan 2027) shows the cost of each option:

- The Tests job took 4 min 43 s, of which `pants test tests::` was 3 min 33 s.
- The engine suite ran 6 shards, the `max_shards` ceiling. Each ran `unittest` in one process for about 7.5 min.
  That is about 45 runner-minutes of engine tests, 9 min end to end.

| Approach | CI time | Trade-off |
|---|---|---|
| A. The Tests job's Pants run takes the engine in (`pants test ::`) | about 45 runner-minutes move into one job. On the runner's 2 to 4 cores that is about 11 to 22 min for the engine alone (projected) | one command, but CI's wall time doubles or more, and the measured sharding goes with no replacement until 899 Part 2 ([task 899, its tiers in CI](https://github.com/slavabro/solo/issues/899), [design](../899-tests-are-one-step-a-flow-places-and-configures-like-any-oth/design-part-2.md)) |
| **B. The engine suite's shards run through Pants** (`kind = "command"`) | each shard runs its files in parallel on its cores, plus Pants' cold bootstrap (about 1 min, estimated). Wall time projected at or below today's 9 min | the factory's measured count keeps working. Within a count, units are balanced by number, not by time, because a command reports only its total (`suites.Command`) |
| C. Pants' own `--test-shard=k/N` in a matrix | as B | N would be a chosen number; 899 Part 2 derives it from measured time and retires `[ci.suites]` |

Recommended: **B**. It reuses the existing `command` adapter and keeps the count derived from measured time, so
"not both" holds: the tool runs the units and the factory's count splits them. It needs settings only. The runtime's
tests run under Pants on a machine too, so the Tests job takes them in (`pants test tests:: runtime::`, with node).
A self-check holds the union: every test target the tool runs on a machine is under a CI `pants test` spec.

```
machine: pants test ::  ──────────────────────────────────────────────────────────┐
CI:      Tests job:     pants test tests:: runtime::                               ├─ test_own_settings: every
         Engine shards: ci shard run engine k N → pants test <its files>           │  test target is in one of them
                        (list: pants … list engine/tests::; count from timings)  ──┘
```

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| How CI holds the engine to Pants | B: the suite's shards run `pants test {units}` | Keeps CI time and the measured count. Settings only. The runtime joins the Tests job's run |
| Where a declaration goes | on the module that names the file | It travels with the module into every sandbox that holds it. One entry, not one per test |
| How the guard reads `overrides` | the entry replaces the target's `dependencies` | That is what Pants does. A union would credit `:data` to a module whose entry drops it |
| A code module's relative path | not a repository path | The code is given a project's root. A test runs from the repository's root |
| Children's import roots | absolute `PYTHONPATH` in `tests/isolation.py` | One place that every test process imports first. No Pants option substitutes the sandbox's path, because `[test] extra_env_vars` values are literal |
| Desk tests and the host's git | a fixture source in `Isolated` | The test owns which checkout is "installed". No `deploy-source.toml` is written, because `SafetyTest` asserts none exists |

### Code Examples

```toml
# pants.toml  (the [GLOBAL] table, whole)
[GLOBAL]
pants_version = "2.33.2"
backend_packages = ["pants.backend.python"]
# Pants leaves every folder whose name starts with a dot out of every sandbox (its default pants_ignore, `.*/`): the
# dot-folders a module reads are let back in here (tests/repo/test_scans_declared.py holds every read to it)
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
# own entry (tests/repo/test_scans_declared.py holds every module to it)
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
    },
)
# The engine's Python as text, for a test of another area that scans it: it brings none of its imports (no Temporal)
files(name="text", sources=["**/*.py"])
```

```python
# plugins/factory/BUILD  (whole; the guard's first run may name more modules, each added as one more entry of this form)
# The plugin's code reads its data at run time (flows, blocks, catalogs, skills): a sandbox holds it with the code.
# A module that names another file of the checkout by its path declares it in its own entry, which replaces the
# target's `dependencies` (so each keeps `:data`): every test that runs the module then has it
# (tests/repo/test_scans_declared.py holds every module to it).
python_sources(
    name="code",
    sources=["**/*.py"],
    dependencies=[":data"],
    overrides={
        "sfactory/engine.py": {"dependencies": [":data", "engine:infra", "//:home"]},
        ("sfactory/machine/plan.py", "sfactory/machine/kinds/factory.py", "sfactory/org.py"):
            {"dependencies": [":data", "//:home"]},
        "sfactory/cli.py": {"dependencies": [":data", "//:docs"]},
        "sfactory/ci/suites.py": {"dependencies": [":data", "plugins/factory/sfactory/ci/unitrunner.py"]},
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

import os
import subprocess
import sys
import tempfile
import unittest

import isolation  # noqa: F401 — the user's state is never touched, and the children get the roots


class AChildFindsTheRoots(unittest.TestCase):
    def test_a_child_started_in_another_folder_finds_the_tests_helpers_and_the_factorys_code(self):
        code = ("import importlib.util, sys; "
                "sys.exit(0 if all(importlib.util.find_spec(m) for m in ('isolation', 'sfactory')) else 1)")
        with tempfile.TemporaryDirectory() as elsewhere:
            done = subprocess.run([sys.executable, "-c", code], cwd=elsewhere, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_every_relative_root_of_this_process_is_on_the_childrens_path_as_an_absolute_folder(self):
        given = os.environ.get("PYTHONPATH", "").split(os.pathsep)
        for root in (p for p in sys.path if p and not os.path.isabs(p)):
            with self.subTest(root):
                self.assertIn(os.path.abspath(root), given)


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
        from sfactory import enginedeploy, gitfacts

        base = self.isolate(self)
        elsewhere = leftovers.Folder()
        self.addCleanup(elsewhere.cleanup)
        with mock.patch.object(install, "FACTORY", Path(elsewhere.name)):  # no git, as a test's sandbox is
            got = enginedeploy.plan(base)
            origin = gitfacts.origin_url(Path(install.recorded_source() or ""))
        self.assertIsNotNone(got)
        self.assertEqual(origin, self.ORIGIN)
```

```python
# tests/repo/test_scans_declared.py  (changed and new functions; the module docstring gains a paragraph saying the
# second property, in the words of the Technical Design's guard section)

def held(target: Target, module: str, every: dict[tuple[str, str], Target]) -> tuple[list[Target], set[str]]:
    """What a module's sandbox holds by declaration: the targets it holds whole, and the files it holds by their own
    address (`a/b.py`, `a/b.py:../t`). A module's `overrides` entry replaces its target's `dependencies`, as the test
    tool reads it, and each target reached brings its own in turn."""
    rel = str(PurePosixPath(module).relative_to(target.folder)) if target.folder else module
    names = list(target.fields.get("dependencies") or [])
    for key, fields in (target.fields.get("overrides") or {}).items():
        if rel in ((key,) if isinstance(key, str) else key) and "dependencies" in fields:
            names = list(fields["dependencies"])
    seen: dict[tuple[str, str], Target] = {}
    by_address: set[str] = set()
    todo = [(n, target.folder) for n in names]
    while todo:
        name, here = todo.pop()
        key = address(name, here)
        if key is None:
            by_address.add(name.partition(":")[0].removeprefix("//"))
        elif key in every and key not in seen:
            seen[key] = every[key]
            todo += [(n, key[0]) for n in every[key].fields.get("dependencies") or []]
    return list(seen.values()), by_address


def declared(test: Target, module: str, every: dict[tuple[str, str], Target]) -> list[Target]:
    """The targets a test module's sandbox holds whole by declaration."""
    return held(test, module, every)[0]


def from_text(s: str, here: bool = True) -> tuple:
    """A string as a path: from the root when relative and the module runs there (a test: the tool runs it at the
    repository's root); outside the repository when absolute, or relative in the code, where it is a path in the
    project the code is given."""
    if PurePosixPath(s).is_absolute() or s.startswith("~") or not here:
        return OUTSIDE
    parts = joined((), PurePosixPath(s).parts)
    return UNKNOWN if parts == UNKNOWN else ("path", parts, False)


def ignored(every: list[str]) -> dict[str, str]:
    """Each file the test tool leaves out of every sandbox, with the dot-folder of its path it drops: Pants' default
    `pants_ignore` holds `.*/`, and pants.toml's `[GLOBAL] pants_ignore.add` lets a folder back in as `!name/`."""
    config = ROOT / "pants.toml"
    found = tomllib.loads(config.read_text()).get("GLOBAL", {}).get("pants_ignore", {}) if config.is_file() else {}
    kept = {a.strip("!/") for a in (found.get("add", []) if isinstance(found, dict) else []) if a.startswith("!")}
    out = {}
    for f in every:
        part = next((p for p in PurePosixPath(f).parts[:-1] if p.startswith(".") and p not in kept), "")
        if part:
            out[f] = part
    return out


def imported(tree: ast.Module, module: str, repo: Repo) -> set[str]:
    """The repository modules a module imports by name: the tool brings each into its sandbox."""
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [m for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and not n.level
              for m in (n.module, *(f"{n.module}.{a.name}" for a in n.names))]
    return {f for name in names if (f := repo.find(name, module))}


def builders(tree: ast.Module):
    """(node, scope, how) of each expression of a module that can name a path, with the functions around it, outermost
    first, as Paths reads a scope: a `/` or a call ("value"), what a listing lists ("listing"), and what `open()` is
    given ("opened", where a string is a path)."""
    todo: list[tuple[ast.AST, tuple]] = [(tree, ())]
    while todo:
        node, scope = todo.pop()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.BinOp) and isinstance(child.op, ast.Div):
                yield child, scope, "value"
            elif isinstance(child, ast.Call):
                yield child, scope, "value"
                if isinstance(child.func, ast.Attribute) and child.func.attr in LISTS:
                    yield child.func.value, scope, "listing"
                elif isinstance(child.func, ast.Name) and child.func.id == "open" and child.args:
                    yield child.args[0], scope, "opened"
            todo.append((child, (*scope, id(child)) if isinstance(child, FUNCTIONS) else scope))


def named_files(tree: ast.Module, module: str, repo: Repo) -> list[tuple[int, str, bool]]:
    """(line, path, under) of each file of the checkout a module names by a repository path: `under` when it names
    something under a folder of it (a name it cannot read joined to the folder, or a listing of it); the root never."""
    paths = Paths(tree, module, repo)
    found = set()
    for node, scope, how in builders(tree):
        for v in paths.of(node, scope):
            if how == "opened" and v[0] == "str":
                v = from_text(v[1], repo.here(module))
            if v[0] != "path" or not v[1]:
                continue
            name = "/".join(v[1])
            if how == "listing" or v[2]:
                if any(f.startswith(name + "/") for f in repo.every):
                    found.add((node.lineno, name, True))
            elif name in repo.every:
                found.add((node.lineno, name, False))
    return sorted(found)


SANDBOXED = ("python_sources", "python_tests")  # the targets whose modules the test tool puts in a sandbox


def unheld(every: list[str], builds: dict[tuple[str, str], Target]) -> list[str]:
    """Each file of the checkout a module the test tool runs names by a repository path that its sandbox does not
    hold: not the module itself, not a module it imports, not brought by its declarations, or under a folder the tool
    ignores."""
    tests = {f for t in builds.values() if t.kind == "python_tests" for f in every if f.endswith(".py") and t.owns(f)}
    repo, dropped, problems = Repo(every, tests), ignored(every), set()
    for target in (t for t in builds.values() if t.kind in SANDBOXED and not t.fields.get("skip_tests")):
        build = f"{target.folder}/BUILD" if target.folder else "BUILD"
        for module in (f for f in every if f.endswith(".py") and target.owns(f)):
            wholes, by_address = held(target, module, builds)
            tree = parse((ROOT / module).read_text())
            brought = imported(tree, module, repo) | by_address | {module}
            for line, path, under in named_files(tree, module, repo):
                wanted = ([f for f in every if PurePosixPath(f).is_relative_to(path) and not f.endswith(".py")
                           and PurePosixPath(f).name != "BUILD"] if under else [path])
                for f in (f for f in wanted if f in dropped):
                    problems.add(f"{module}:{line} names {f}, under {dropped[f]}/, which Pants ignores: re-include it "
                                 f'in pants.toml ([GLOBAL] pants_ignore.add = ["!{dropped[f]}/"])')
                missing = sorted(f for f in wanted if f not in dropped and f not in brought
                                 and not any(t.owns(f) for t in wholes))
                if missing:
                    owners = sorted({f"{t.folder}:{t.name}" for t in builds.values() for f in missing if t.owns(f)})
                    what = f"{path}/ ({len(missing)} files, e.g. {missing[0]})" if under else path
                    fix = f"one of {', '.join(owners)}" if owners else "a target that owns it (none does)"
                    problems.add(f"{module}:{line} names {what}, which its sandbox does not hold: declare {fix} "
                                 f"for it in {build}")
    return sorted(problems)
```

`Repo.__init__` gains `tests: set[str] | None = None`, kept as `self.tests`, with
`def here(self, module: str) -> bool: return self.tests is None or module in self.tests`. So the scan guard's
`Repo(every)` reads every module as before. In `Paths`, every call of `from_text(x)` becomes
`from_text(x, self.repo.here(self.module))`. `Path.cwd()` and `os.getcwd()` (`CWD`) are the root only when
`self.repo.here(self.module)`, else `OUTSIDE`. `Paths.folders` and `Paths.pattern` serve the scan guard only and keep
the default.

```python
# tests/repo/test_scans_declared.py  (new test class, after EveryScanSeesItsFolder)
class EveryNamedFileIsHeld(unittest.TestCase):
    CODE = ('python_sources(name="code", sources=["**/*.py"], dependencies=[":data"], overrides={OVERRIDES})\n'
            'resources(name="data", sources=["data/**/*"])\nresources(name="more", sources=["more/**/*"])\n'
            'resources(name="hidden", sources=[".hidden/**/*"])\n')
    REPO = {
        "code/data/a.json": "{}", "code/more/b.json": "{}", "code/.hidden/c.json": "{}",
        "code/reader.py": "from pathlib import Path\nA = Path(__file__).parent / 'data' / 'a.json'\n",
        "code/held.py": "from pathlib import Path\nA = Path(__file__).parent / 'data' / 'a.json'\n"
                        "B = Path(__file__).parent / 'more' / 'b.json'\n",
        "code/lost.py": "from pathlib import Path\nB = Path(__file__).parent / 'more' / 'b.json'\n",
        "code/dropped.py": "from pathlib import Path\nC = Path(__file__).parent / '.hidden' / 'c.json'\n",
        "code/project.py": "from pathlib import Path\nD = Path('code/more/b.json')\n",
        "tests/test_bare.py": "from pathlib import Path\nx = Path('code/more/b.json').read_text()\n",
        "tests/test_listed.py": "from pathlib import Path\n"
                                "for p in (Path(__file__).parents[1] / 'code' / 'more').glob('*.json'):\n    p.read_text()\n",
    }
    HELD = '"held.py": {"dependencies": [":data", ":more"]}'

    def test_every_file_a_module_names_is_held_in_its_sandbox(self):
        every = files()
        self.assertEqual(unheld(every, targets(every)), [])

    def unheld_in(self, overrides: str, tests_overrides: str = "", ignore: str = "") -> list[str]:
        """unheld in a repository of REPO with these BUILD entries and pants.toml's pants_ignore.add."""
        texts = {**self.REPO, "code/BUILD": self.CODE.replace("OVERRIDES", overrides),
                 "tests/BUILD": f'python_tests(name="tests", sources=["test_*.py"], overrides={{{tests_overrides}}})\n',
                 "pants.toml": '[source]\nroot_patterns = ["/"]\n'
                               + (f'[GLOBAL]\npants_ignore.add = ["{ignore}"]\n' if ignore else "")}
        global ROOT
        kept, ROOT = ROOT, Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        try:
            for name, text in texts.items():
                (ROOT / name).parent.mkdir(parents=True, exist_ok=True)
                (ROOT / name).write_text(text)
            return unheld(list(texts), targets(list(texts)))
        finally:
            ROOT = kept

    def test_a_named_file_with_no_declaration_is_named_and_passes_once_declared(self):
        self.assertEqual(self.unheld_in(self.HELD), [
            "code/dropped.py:2 names code/.hidden/c.json, under .hidden/, which Pants ignores: re-include it in "
            'pants.toml ([GLOBAL] pants_ignore.add = ["!.hidden/"])',
            "code/lost.py:2 names code/more/b.json, which its sandbox does not hold: declare one of code:more for it "
            "in code/BUILD",
            "tests/test_bare.py:2 names code/more/b.json, which its sandbox does not hold: declare one of code:more "
            "for it in tests/BUILD",
            "tests/test_listed.py:2 names code/more/ (1 files, e.g. code/more/b.json), which its sandbox does not "
            "hold: declare one of code:more for it in tests/BUILD"])
        declared_all = (self.HELD + ', "lost.py": {"dependencies": [":data", ":more"]}, '
                        '"dropped.py": {"dependencies": [":data", ":hidden"]}')
        self.assertEqual(self.unheld_in(declared_all, '("test_bare.py", "test_listed.py"): '
                                                      '{"dependencies": ["code:more"]}', "!.hidden/"), [])

    def test_an_entry_replaces_its_targets_dependencies_as_the_tool_reads_it(self):
        got = self.unheld_in('"reader.py": {"dependencies": [":more"]}, ' + self.HELD)
        self.assertIn("code/reader.py:2 names code/data/a.json, which its sandbox does not hold: declare one of "
                      "code:data for it in code/BUILD", got)

    def test_a_relative_path_is_the_repositorys_in_a_test_and_the_given_projects_in_the_code(self):
        got = self.unheld_in(self.HELD)
        self.assertFalse([p for p in got if p.startswith("code/project.py")], got)
        self.assertTrue([p for p in got if p.startswith("tests/test_bare.py")], got)
```

```python
# tests/repo/test_own_settings.py  (imports gain `import shlex` and, after the sfactory imports,
# `from repo import test_scans_declared as scans  # noqa: E402`; a new class after TheSuitesAndWorkflows)
class EveryTestRunsInCiUnderTheTool(unittest.TestCase):
    """A machine's tests group runs every test target through the test tool (`pants test ::`); CI runs each of them the
    same way, in a `pants test` of one of its jobs or of a suite it shards, so no group runs on a machine under a tool CI
    never runs it under."""

    def test_every_test_target_is_in_a_pants_run_of_ci(self):
        every = scans.files()
        builds = scans.targets(every)
        ci = (ROOT / ".github/workflows/ci.yml").read_text()
        specs = [s for run in re.findall(r"^\s*- run: '?pants test ([^'\n]+?)'?\s*$", ci, re.M) for s in run.split()]
        specs += [s for suite in config.load(ROOT).ci.suites.values()
                  if suite.kind == "command" and shlex.split(suite.run)[:2] == ["pants", "test"]
                  for s in shlex.split(suite.list)]
        folders = [s.removesuffix("::").rstrip("/") for s in specs if s.endswith("::")]
        self.assertTrue(folders, "CI runs no test through the test tool")
        for test in (t for t in builds.values() if t.kind == "python_tests" and not t.fields.get("skip_tests")):
            for module in (f for f in every if f.endswith(".py") and test.owns(f)):
                with self.subTest(module):
                    self.assertTrue(any(not f or module.startswith(f + "/") for f in folders),
                                    f"{module} runs in the tests group on a machine and in no `pants test` of CI")
```

```python
# tests/repo/test_no_own_settings.py  (the SELF_CHECKS entry for test_own_settings.py)
    "test_own_settings.py": "asks whether this repository's `.factory.toml` declares the evals tier its cases select, "
                            "and whether its workflows are the ones generated from the suites it declares, and its "
                            "callers grant what they ask for (beside the self-check `ci check`), and whether CI runs "
                            "every test target under the test tool, as a machine's tests group does",
```

```toml
# .factory.toml  ([ci.suites.engine] whole, and [ci.checks] whole)
[ci.suites.engine]             # a check that is a test suite, split into parallel shards by measured time
check = "Engine (Temporal workflows)"   # docs/designs/test-sharding.md: the count follows the budget
kind = "command"               # a unit is a test file, run through Pants as a machine's tests group runs it
list = "pants --filter-target-type=python_test list engine/tests::"
run = "pants test {units}"
# Pants' launcher, into ~/.local/bin (on the runner's PATH); the Pants it runs is the version pants.toml pins
setup = ["curl --proto '=https' --tlsv1.2 -fsSL https://static.pantsbuild.org/setup/get-pants.sh | bash"]
budget_seconds = 90            # what one shard may take
max_shards = 6                 # the ceiling: each shard also pays its setup (Pants' bootstrap)

[ci.checks]
"Tests + self-check*" = "the tools, skills, hooks and the runtime pass their tests through Pants, and skillcheck and the CI router check pass"
"Runtime*" = "the shared runtime type-checks and passes its tests as an installed package"
"Engine*" = "the engine's workflows and the Desk pass their tests through Pants, in shards"
```

```yaml
# .github/workflows/ci.yml  (the test job's steps from init-pants to the Pants run)
      - uses: pantsbuild/actions/init-pants@0aaef864bd133c4055feb6adad0bfdce0de1c2e4 # v11
        with:
          gha-cache-key: v0-${{ runner.os }}
          named-caches-hash: ${{ hashFiles('engine/requirements.lock', 'pants.toml') }}
      # node runs the runtime's live module's browser bindings (runtime/tests/test_live_client.py), as in the Runtime job
      - uses: actions/setup-node@8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce # v7.2.0
        with:
          node-version: lts/*  # the current long-term release: the scripts need ES modules without a package.json (node 22.12+)
      # every unit test through Pants, as a machine's tests group runs them: the tools' and the runtime's here, the
      # engine's in its shards ([ci.suites.engine]); tests/repo/test_own_settings.py holds that together they are every
      # test target. The whole-repository tests as the gate runs them
      - run: 'pants test tests:: runtime::'
```

## Principles

- principles.reuse: Reuses four existing mechanisms:
  - the suite's `command` adapter (`suites.Command`) and its measured count (`shards.count_for`), with settings only;
  - the scan guard's resolver (`Repo`, `Paths`, `read_build`, `targets`, `address`);
  - the BUILD groups already there (`//:docs`, `//:home`);
  - `tests/isolation.py`, the one module every test process imports first.

  Weighed and rejected:
  - a new runner kind (the `command` adapter already runs any tool);
  - a separate guard module (it would copy the resolver);
  - a Pants option for children's roots (none substitutes the sandbox's path).
- principles.a-flow: No flow, step or block changes. The tests step keeps running `factory verify`. The change is to what
  the tool is given and to what CI runs.
- principles.generic: Nothing names a project:
  - The guard reads any project's BUILD files and pants.toml.
  - The isolation fix holds for any tool that gives relative roots.
  - The fixture origin is `forge.invalid`.
  - The CI self-check reads this repository's own settings, and is listed in `SELF_CHECKS` as such.
- principles.root-cause: Each failure class is fixed where it arises:
  - the undeclared file, on the module that names it;
  - the ignored dot-folder, in `pants_ignore`;
  - the relative roots, at the one module every test imports;
  - the host's git, in the fixture that owns "installed".

  The guard makes the next undeclared file fail in the gate, and the CI self-check makes the next test area that CI
  does not prove fail there too. There are no skips, retries or exception lists.
- principles.simple: Each part traces to a failure class in the log or to a bullet of the ask. The CI change is
  settings plus one command, because B needs no code. The guard adds one property to an existing file.
- principles.prior-art: Read:
  - Pants' own guidance: declare `resources`/`files` for data a test reads; `overrides` replace fields; the default
    `pants_ignore` drops `.*/`; `--test-shard`.
  - Bazel's `data = [...]` on `py_test`: a test's data files are declared on the target that reads them, and
    `runfiles` give absolute paths to children.

  Taken: declaration at the reader, and absolute roots for children. Left: Bazel's runfiles library, a second way to
  find files, where `__file__` paths already work once declared.
- principles.scales: The guard and the CI self-check read every target and module from the BUILD files. A new module,
  area or reader is data (a BUILD entry), never a list in code.
- principles.a-setting: No new tunable. `budget_seconds` and `max_shards` stay the suite's settings, with their written
  reasons (`suites.Suite`).
- principles.one-owner:
  - Which files a module's sandbox holds is owned by the BUILD files, and the guard reads them.
  - Which dot-folders are let back in is owned by pants.toml.
  - What the tests group runs is owned by `.factory.toml`. CI's split of it across a job and a suite is a copy, held by
    `test_own_settings`.
  - The Pants version is owned by pants.toml, and the suite's launcher reads it.
- principles.one-pattern: No page.
- principles.decision-first: No page or report. `REVIEW.md` leads with the CI choice and its numbers.
- principles.no-magic-values: No new chosen value. The shard count stays derived from measured time. The guard's one
  outside fact, that Pants drops dot-folders, is cited to Pants' `pants_ignore` default and is overridable in
  pants.toml. No test sleeps. The fixture git repository is made and read synchronously.
- principles.code-over-agent: No agent step or skill changes. The build agent writes code and declarations, and the
  guard's messages name each declaration for it.

## Constraints & Verification

- **Names:**
  - New targets `engine:infra`, `engine:lock` and `engine:histories`.
  - New functions `held`, `ignored`, `imported`, `builders`, `named_files` and `unheld` in
    `tests/repo/test_scans_declared.py`; `declared` stays as the scan guard's name and calls `held`.
  - New class `EveryNamedFileIsHeld`; new test module `tests/test_child_roots.py`.
- **One property per place:** the guard stays in `test_scans_declared.py`, which owns the resolver. Do not make a second
  module that copies or imports its internals. `test_own_settings` imports the module (`from repo import
  test_scans_declared as scans`), never its classes. Importing a TestCase class would run its tests twice under
  discovery.
- **Declarations:**
  - Each goes on the module that names the file, in that module's BUILD `overrides` entry. An entry replaces the
    target's `dependencies`, so a `python_sources` entry repeats `:data`.
  - A file that more than one override key would name gets one entry: Pants refuses a file in two keys. That is why
    `test_flow_wait.py` leaves the `:code` tuple.
  - When the guard names a file in another area (`runtime/`, the root), declare it in that area's BUILD the same way.
- **The guard is wrong, not the module:** if the guard names a path the module does not read as a repository path, fix
  the resolver with a fixture case in `EveryNamedFileIsHeld`. Never add an exception list.
- **Errors:**
  - A Pants glob that matches nothing is a warning in the log. The guard is what makes it fail.
  - If `pants` is not on the shard's PATH, the suite's `list` fails ("`pants … list` failed"). The fix is the launcher's
    `--bin-dir`, not a retry.
  - A Temporal dev-server download that two parallel test processes race is fixed in `factory_runtime.testing.binaries`
    at its cause, if it ever shows.
- **Do not:**
  - Skip or remove any of the 280 tests.
  - Add `[test] extra_env_vars` for roots.
  - Write `deploy-source.toml` in `Isolated`.
  - Run a whole suite on the machine.
  - Change `factory-ci-suite.yml`: it is generated, and the suite's settings are what change.
- **The proof:** the build agent cannot run Pants in its sandbox (task 932). It runs the unittest-run tests named below.
  The run's tests step and CI prove the Pants side (`pants test engine/tests::`).

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `test_every_file_a_module_names_is_held_in_its_sandbox` | `tests/repo/test_scans_declared.py` | gate (whole repository, unittest) | `unheld(files(), targets(files()))` is `[]` on the real checkout. It fails before this change's BUILD and pants.toml edits, naming each |
| 2 | `test_a_named_file_with_no_declaration_is_named_and_passes_once_declared` | `tests/repo/test_scans_declared.py` | gate, fixture | A fixture repository: a code module and tests that name undeclared files, including one under a dot-folder and one through a listing. Each gets its exact message, and once declared and re-included, none does |
| 3 | `test_an_entry_replaces_its_targets_dependencies_as_the_tool_reads_it` | `tests/repo/test_scans_declared.py` | gate, fixture | An override that drops `:data` loses `data/a.json` |
| 4 | `test_a_relative_path_is_the_repositorys_in_a_test_and_the_given_projects_in_the_code` | `tests/repo/test_scans_declared.py` | gate, fixture | A code module's `Path('code/more/b.json')` is not named; a test's is |
| 5 | `test_a_child_started_in_another_folder_finds_the_tests_helpers_and_the_factorys_code` | `tests/test_child_roots.py` | tests (Pants) | A child with `cwd` in a temporary folder finds `isolation` and `sfactory`. It fails under Pants before the `isolation.py` change |
| 6 | `test_every_relative_root_of_this_process_is_on_the_childrens_path_as_an_absolute_folder` | `tests/test_child_roots.py` | tests (Pants) | Each relative `sys.path` entry is on `PYTHONPATH`, absolute |
| 7 | `test_its_deploy_plan_comes_from_the_fixtures_source_whatever_checkout_runs_the_tests` | `engine/tests/test_desk.py` | tests (Pants), and it runs under unittest | With `install.FACTORY` at a folder with no git, `enginedeploy.plan` is not `None` and the origin is the fixture's. It fails before the `Isolated` change, under unittest too |
| 8 | `test_every_test_target_is_in_a_pants_run_of_ci` | `tests/repo/test_own_settings.py` | gate self-check | Every running test module is under a `pants test` spec of `ci.yml` or of a command suite's `list` |
| 9 | the engine's 280 failing tests, unchanged | `engine/tests/` | tests (Pants), the run's tests step and CI's Engine shards | `pants test engine/tests::` passes |

Fixtures reused:
- the guard's temporary-repository pattern (`EveryScanSeesItsFolder.scan_in`: swap `ROOT`, write files and a pants.toml);
- `leftovers.Folder` and `Isolated` in `engine/tests/test_desk.py`;
- `tests/isolation.py`'s state.

## Implementation Checklist

1. Add `pants_ignore.add = ["!.claude-plugin/", "!.github/"]` to `[GLOBAL]` in `pants.toml`, with its comment.
2. Change `held`, `declared` and `from_text`, add `Repo.here` with the `tests` parameter and its uses in `Paths`, and add
   `ignored`, `imported`, `builders`, `named_files` and `unheld` in `tests/repo/test_scans_declared.py`. Its docstring
   says the second property.
3. Add the class `EveryNamedFileIsHeld` to `tests/repo/test_scans_declared.py`, and see tests 2 to 4 pass and test 1
   fail, naming the undeclared files.
4. Rewrite `engine/BUILD` as shown.
5. Rewrite `plugins/factory/BUILD` as shown. For each further module the guard names, add its entry (with `:data`), and
   in any other area's BUILD the same way, until test 1 passes.
6. Add the absolute-roots block to `tests/isolation.py`.
7. Create `tests/test_child_roots.py`.
8. Change `Isolated` and add `AnIsolatedDeskReadsNoCheckoutOfItsOwn` in `engine/tests/test_desk.py`.
9. Change `[ci.suites.engine]` and `[ci.checks]` in `.factory.toml` as shown.
10. Add `setup-node` to the Tests job in `.github/workflows/ci.yml`, and change its Pants run to
    `pants test tests:: runtime::`, with its comment.
11. Add `EveryTestRunsInCiUnderTheTool` to `tests/repo/test_own_settings.py`, with its imports.
12. Update the `SELF_CHECKS` reason of the own-settings entry in `tests/repo/test_no_own_settings.py`.
13. Run the tests named in Testing Approach and fix what they report:
    - `python3 -m unittest discover -s tests/repo -t tests -p 'test_*declared.py'` (the guard), then the same with the
      pattern `'test_*own_settings.py'` (`tests/repo/test_own_settings.py` and `tests/repo/test_no_own_settings.py`);
    - `(cd engine && python -m unittest tests.test_desk.AnIsolatedDeskReadsNoCheckoutOfItsOwn tests.test_desk.GitHubReadTest)`;
    - `PYTHONPATH=plugins/factory python3 -m sfactory ci check`.

    Tests 5, 6 and 9 run under Pants in the run's tests step.

## Acceptance Criteria

- [ ] `pants test engine/tests::` passes on the machine (the run's tests step) and in CI's Engine shards.
- [ ] `tests/repo/test_scans_declared.py` `unheld` returns `[]` on the checkout. On the fixture it names a module that
  opens an undeclared repository file, and returns `[]` once that file is declared (tests 1 and 2).
- [ ] The guard reads an `overrides` entry as replacing its target's `dependencies` (test 3), and names a file under a
  dot-folder until pants.toml re-includes the folder (test 2).
- [ ] `pants.toml` re-includes `.claude-plugin/` and `.github/`, and `GitHubReadTest` passes under Pants.
- [ ] A child process a test starts imports the sandbox's roots from any folder (`tests/test_child_roots.py`), and
  `test_figures_imports_no_page` and `DeskRestartTest` pass under Pants.
- [ ] `Isolated` records a fixture source with its own origin, and no Desk test reads the running checkout's git
  (test 7). `ClockTest` and `test_live_reads` pass under Pants.
- [ ] `[ci.suites.engine]` is `kind = "command"` and runs `pants test {units}`. `sfactory ci check` passes, and
  `factory-ci-suite.yml` is unchanged.
- [ ] CI's Tests job runs `pants test tests:: runtime::` with node. `test_every_test_target_is_in_a_pants_run_of_ci`
  passes, and fails when a test area is in no CI `pants test`.
- [ ] None of the 280 tests is skipped, removed or retried.

## Open Questions

- [x] How CI holds the engine's tests to Pants. Decided: **B**, the engine suite's shards run `pants test {units}`
  (see Technical Design, CI).
  - A, one Pants run in the Tests job, was projected at 11 to 22 min for the engine alone, against 9 min today.
  - C, Pants' `--test-shard` in a matrix, needs a chosen count, which 899 Part 2 derives.
- [ ] Within a count, units are balanced by number, not time, because a command reports only its total (`suites.Command`
  splits it evenly). Recommended: keep it. The count is still measured, and the first runs show the spread. Reading
  each unit's time from the tool's JUnit report is a change to the splitter that 899 Part 2 retires in favour of the
  tool's `--test-shard`.
- [ ] The shard's setup runs Pants' documented installer (`get-pants.sh`) unpinned. Recommended: keep it. The Pants it
  runs is pinned in pants.toml, and the launcher only fetches that version. Pinning the launcher would add a second
  pinned value beside `init-pants`'s.
- [ ] The `types` group (mypy on the engine) runs on a machine and in no CI job, and the Engine check's description
  claimed it. Recommended: this change drops the false claim, and 899 Part 2's per-tier CI workflows, each with its
  tier's `setup`, take the group. This is the same class ("a group CI never runs"), but it needs a virtualenv CI does
  not build today. Folding it in here would copy `[worktree] setup` into `ci.yml`.
- [ ] The runtime's tests have never run under Pants anywhere (the 926 run selected none). Recommended: CI's Tests job
  proves them now. The guard covers their modules in the gate first, and a failure there is fixed at its cause in
  `runtime/BUILD` or the runtime's tests.
- [ ] The previous run's timings name unittest classes, so the first sharded run through Pants matches none of them.
  Recommended: accept it. The first run takes the ceiling (6), and its merged timings are read from the next run on.
- [ ] `ClockTest`'s `None` reading is inferred to be `overview.plan`: it is the only declared fetch that gives `None`
  without an error, and the log does not name the subTest. Recommended: test 7 proves the cause under unittest. If
  `ClockTest` still fails in the tests step, its subTest names the kind, and that is fixed at its cause.
- [x] Split into sub-tasks? No. About twelve files in one cohesive change, and no slice lands on its own: the engine
  stays blocked until all of it is in.
