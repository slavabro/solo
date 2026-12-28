"""No test's result depends on this repository's own settings: a test of what the factory ships reads
`shipped.shipped_project()` or a fixture project; whether the real settings are valid is asked only by the self-checks CI
runs (`sfactory sdlc check`, `skillcheck`, `os check`), and by the few tests listed in SELF_CHECKS, each with its reason.

The scan reads every `test_*.py` under tests/, engine/tests/ and runtime/tests/ and finds a call of a settings reader
(`config.load`, `config.load_committed`, `sdlc.load`, `sdlc.check`) whose arguments name the repository's root. It holds
the readers by the names a module imports them under (`from sfactory import config`, `from engine.factory import config
as factory_config`), and the root by what the name is, not what it is called: a module-level or local name assigned the
module's own path walked up to the repository's root (`Path(__file__).resolve().parents[1]` in tests/, `parents[2]` in
engine/tests/, whatever the name: ROOT, REPO), and any name assigned from such a name, as it is or through `Path`, `str`
or `.resolve()`. runtime/tests/ is scanned too; its modules name no repository root (they walk from `factory_runtime`'s
own file) and import no settings reader, so they pass by having nothing to find.

What it cannot follow, and so does not claim: the root carried on an attribute (`self.root = ROOT`), through a function's
parameter or return value, or imported from another module; and a reader called by any other name (`config.trusted`,
`flow.at_ref`, a helper of the test's own that loads the root inside it). A test that reads the real settings those ways
breaks the rule all the same; the scan names the common shape, the one every such test so far has used."""

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)
from sfactory import config, sdlc

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ("tests", "engine/tests", "runtime/tests")
READS = {"config": {"load", "load_committed"}, "sdlc": {"load", "check"}}
PACKAGES = ("sfactory", "engine.factory")
SELF_CHECKS = {
    "test_oscheck.py": "asks whether this repository keeps every OS difference in hostos (the self-check `os check`)",
    "test_evals.py": "asks whether this repository's `.factory.toml` declares the evals tier its cases select",
    "test_ci_suites.py": "asks whether this repository's workflows are the ones generated from the suites it declares, and "
                         "its callers grant what they ask for (beside the self-check `ci check`)",
    "test_engine_record.py": "asks whether this repository's deploy config gives its engine the health probe engine/health.py "
                             "answers and a soak, without which no rollout waits to see the new build healthy",
}
SAME_FOLDER = {"Path", "pathlib.Path", "str", "os.fspath", "os.path.realpath", "os.path.abspath"}
# What pull request #819 added: a project patch on a shipped flow, the change any project makes from the Desk
PATCH = {"extends": "factory:feature-delivery", "patch": {"set": {"design": {"model": "opus"}}}}


def readers(tree: ast.Module) -> tuple[dict[str, set[str]], set[str]]:
    """The names this module calls the settings readers by: a module's name (or alias) with the readers it holds, and
    each reader imported bare."""
    modules: dict[str, set[str]] = {}
    bare: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in PACKAGES:
            modules.update({a.asname or a.name: READS[a.name] for a in node.names if a.name in READS})
        elif isinstance(node, ast.ImportFrom) and node.module:
            pkg, _, name = node.module.rpartition(".")
            if pkg in PACKAGES and name in READS:
                bare.update(a.asname or a.name for a in node.names if a.name in READS[name])
        elif isinstance(node, ast.Import):
            for a in node.names:
                pkg, _, name = a.name.rpartition(".")
                if pkg in PACKAGES and name in READS and a.asname:
                    modules[a.asname] = READS[name]
    return modules, bare


def levels(node: ast.AST) -> int | None:
    """How many folders up from the module's own file `node` is, when it is the file's path walked up; else None."""
    if isinstance(node, ast.Name):
        return 0 if node.id == "__file__" else None
    if isinstance(node, ast.Attribute) and node.attr == "parent":
        up = levels(node.value)
        return None if up is None else up + 1
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "parents"
            and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int)):
        up = levels(node.value.value)
        return None if up is None else up + node.slice.value + 1
    if isinstance(node, ast.Call) and node.args and ast.unparse(node.func) == "os.path.dirname":
        up = levels(node.args[0])
        return None if up is None else up + 1
    if isinstance(node, ast.Call) and node.args and ast.unparse(node.func) in SAME_FOLDER:
        return levels(node.args[0])
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("resolve", "absolute"):
        return levels(node.func.value)
    return None


def is_root(node: ast.AST, depth: int, names: set[str]) -> bool:
    """Whether `node` is the repository's root: the file's path walked up to it, or a root name, as it is or through a
    call that keeps the folder (`Path`, `str`, `.resolve()`)."""
    if levels(node) == depth:
        return True
    if isinstance(node, ast.Name):
        return node.id in names
    if isinstance(node, ast.Call) and node.args and ast.unparse(node.func) in SAME_FOLDER:
        return is_root(node.args[0], depth, names)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("resolve", "absolute"):
        return is_root(node.func.value, depth, names)
    return False


def root_names(tree: ast.Module, depth: int) -> set[str]:
    """Every name assigned the repository's root, at the module's top or in a function, followed until none is added."""
    names: set[str] = set()
    while True:
        found = {t.id for node in ast.walk(tree)
                 if isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and node.value is not None
                 and is_root(node.value, depth, names)
                 for t in (node.targets if isinstance(node, ast.Assign) else [node.target]) if isinstance(t, ast.Name)}
        if found <= names:
            return names
        names |= found


def reads_root(tree: ast.Module, depth: int) -> list[int]:
    """Lines of a call to a settings reader whose arguments name the repository's root. `depth`: how many folders the
    module's folder is below the root (tests/ 1, engine/tests/ 2)."""
    modules, bare = readers(tree)
    names = root_names(tree, depth + 1)
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        reader = ((isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
                   and func.attr in modules.get(func.value.id, ()))
                  or (isinstance(func, ast.Name) and func.id in bare))
        if reader and any(is_root(n, depth + 1, names) for a in [*node.args, *(k.value for k in node.keywords)]
                          for n in ast.walk(a)):
            lines.append(node.lineno)
    return sorted(set(lines))


def modules() -> list[tuple[Path, int]]:
    return [(path, len(Path(folder).parts)) for folder in FOLDERS for path in sorted((ROOT / folder).glob("test_*.py"))]


def scanned(code: str, folder: str = "tests") -> list[int]:
    return reads_root(ast.parse(code), len(Path(folder).parts))


class NoOwnSettings(unittest.TestCase):
    def test_no_test_reads_the_repositorys_own_project_outside_the_self_checks(self):
        for path, depth in modules():
            if path.name in SELF_CHECKS and path.parent == ROOT / "tests":
                continue
            with self.subTest(module=str(path.relative_to(ROOT))):
                self.assertEqual(reads_root(ast.parse(path.read_text()), depth), [],
                                 "reads this repository's own settings: use shipped.shipped_project() or a fixture "
                                 "project, or list the module in SELF_CHECKS with its reason")

    def test_a_listed_self_check_still_reads_the_repositorys_own_project(self):
        for name, reason in SELF_CHECKS.items():
            self.assertTrue(reason)
            self.assertTrue(scanned((ROOT / "tests" / name).read_text()), f"{name} no longer reads it: delist it")


class TheScan(unittest.TestCase):
    """The scan finds the shapes it says it finds, and leaves a fixture project alone."""

    HEAD = "from pathlib import Path\nfrom sfactory import config, sdlc\n"

    def test_a_root_by_any_name_and_through_a_local_is_found(self):
        for code in (
            "ROOT = Path(__file__).resolve().parents[1]\nsdlc.load(config.load(ROOT))\n",
            "REPO = Path(__file__).resolve().parents[1]\nconfig.load_committed(REPO)\n",
            "ROOT = Path(__file__).resolve().parents[1]\ndef f():\n    here = ROOT\n    root = Path(str(here))\n"
            "    return sdlc.check(config.load(root))\n",
            "sdlc.load(config.load(Path(__file__).parent.parent))\n",
        ):
            with self.subTest(code=code):
                self.assertTrue(scanned(self.HEAD + code))

    def test_the_engines_root_and_its_aliases_are_found(self):
        code = ("from engine.factory import config as factory_config\nROOT = Path(__file__).resolve().parents[2]\n"
                "factory_config.load(ROOT)\n")
        self.assertEqual(scanned(code, "engine/tests"), [3])
        self.assertEqual(scanned(code), [])  # parents[2] of a module in tests/ is above the repository

    def test_a_fixture_project_and_a_file_under_the_root_are_left_alone(self):
        for code in (
            "ROOT = Path(__file__).resolve().parents[1]\nconfig.load(self.repo)\n",
            "ROOT = Path(__file__).resolve().parents[1]\nTESTS = Path(__file__).resolve().parent\nconfig.load(TESTS)\n",
            "ROOT = Path(__file__).resolve().parents[1]\nshipped = json.loads((ROOT / 'flow.json').read_text())\n"
            "config.load(tmp)\n",
            "ROOT = Path(__file__).resolve().parents[1]\nother.load(ROOT)\n",
        ):
            with self.subTest(code=code):
                self.assertEqual(scanned(self.HEAD + code), [])


def shipped_readers() -> list[str]:
    """The tests that read what the factory ships through `shipped_project()`: a class whose helper or setUp reads it,
    whole; else each of its tests that does."""
    ids = []
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        for cls in (n for n in ast.parse(path.read_text()).body if isinstance(n, ast.ClassDef)):
            uses = {f.name for f in cls.body if isinstance(f, ast.FunctionDef)
                    and any(isinstance(n, ast.Name) and n.id == "shipped_project" for n in ast.walk(f))}
            if any(not name.startswith("test_") for name in uses):
                ids.append(f"{path.stem}.{cls.name}")
            else:
                ids.extend(f"{path.stem}.{cls.name}.{name}" for name in sorted(uses))
    return ids


class APatchedProject(unittest.TestCase):
    """With this repository's project carrying a patch on a shipped flow (pull request #819's change), every test of
    what the factory ships still passes: they are run on a copy of the repository whose project has the patch."""

    def test_the_tests_of_what_the_factory_ships_pass_with_a_project_patch_on_a_shipped_flow(self):
        copy = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        for entry in ROOT.iterdir():
            if entry.name in ("tests", ".factory", config.CONFIG_NAME, ".git"):
                continue
            (copy / entry.name).symlink_to(entry)
        shutil.copytree(ROOT / "tests", copy / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        if (ROOT / ".factory").is_dir():
            shutil.copytree(ROOT / ".factory", copy / ".factory")
        shutil.copy2(ROOT / config.CONFIG_NAME, copy / config.CONFIG_NAME)
        (copy / ".factory/processes").mkdir(parents=True, exist_ok=True)
        (copy / ".factory/processes/feature-delivery.json").write_text(json.dumps(PATCH, indent=2) + "\n")

        patched = sdlc.load(config.load(copy))
        self.assertEqual(patched.report.errors, [])
        self.assertNotIn("feature-delivery", patched.factory_flows)  # the patch bites: the flow is the project's now
        ids = shipped_readers()
        self.assertIn("test_backlog.SdlcParts.test_the_catalogs_actions_and_their_default_flows_are_every_projects", ids)
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        done = subprocess.run([sys.executable, "-m", "unittest", *ids], cwd=copy / "tests", env=env,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[-4000:])


if __name__ == "__main__":
    unittest.main()
