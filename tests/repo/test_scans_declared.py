"""A test that lists a folder of Python by its path (`rglob("*.py")` over plugins/factory/sfactory, engine/engine, the
runtime) sees, in the sandbox the project's test tool runs it in (Pants), only the files its BUILD dependencies bring:
its imports, or nothing of an area it cannot import. Its scan then finds part of the folder or nothing, and its
"nothing does X" passes having checked nothing. So each such test names, in its BUILD target's `dependencies` or its
`overrides` entry, a target that brings every Python file the folder holds (`plugins/factory:code`, `engine:text`,
`runtime:text`). This reads every module of every test target the tool runs and fails on one that does not, naming the
targets that would. Its subject is the whole repository, so it runs outside the sandbox.

What a scan is: a call of `rglob`, `glob`, `iterdir` or `walk` on a path, or `os.walk`, `os.listdir`, `os.scandir` of
one, whose pattern can match a `.py` file (`*.md` cannot; `*`, `*.py` or a pattern it cannot read can). What its folder
is: the path the call is made on, followed through the module's own names, whatever scope binds them (an assignment, a
`for` over a tuple, a function's parameter at each call of it, a constant of its class through `self`), from the module's own file (`Path(__file__)`,
`.resolve()`, `.parent`, `.parents[N]`) and the strings joined to it (`/`, `Path(...)`, `.joinpath`). A path joined to
something it cannot read is taken as the whole folder it can (`ROOT / part` is ROOT), so a scan it cannot place fails
until it names its folder or declares what that holds. A folder carried on another object's attribute or imported from
another module is not followed: that is a folder of the code under test, not of the repository.

The areas are what the BUILD files say, never a list here: a target whose sources include `**/*.py` under its folder
brings that folder's Python whole. Run: python3 -m unittest discover -s tests/repo -t tests"""

from __future__ import annotations

import ast
import subprocess
import unittest
import warnings
from pathlib import Path, PurePosixPath

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)

ROOT = Path(__file__).resolve().parents[2]
LISTS = {"rglob", "glob", "iterdir", "walk"}  # a Path's own listings
OS_LISTS = {"walk", "listdir", "scandir"}  # os's, of the path given first
UNKNOWN = ("?",)


def files() -> list[str]:
    """Every file of the checkout the test tool sees: tracked, or new and not ignored."""
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True,
                         check=True)
    return [f for f in out.stdout.splitlines() if (ROOT / f).is_file()]


# --- what the BUILD files declare ------------------------------------------------------------------------------------

class Target:
    def __init__(self, folder: str, kind: str, fields: dict) -> None:
        self.folder, self.kind, self.fields = folder, kind, fields
        self.name = fields.get("name") or PurePosixPath(folder).name
        sources = fields.get("sources") or []
        self.take = [s for s in sources if not s.startswith("!")]
        self.leave = [s[1:] for s in sources if s.startswith("!")]

    def owns(self, path: str) -> bool:
        if self.folder and not PurePosixPath(path).is_relative_to(self.folder):
            return False
        rel = PurePosixPath(path).relative_to(self.folder) if self.folder else PurePosixPath(path)
        return any(rel.full_match(p) for p in self.take) and not any(rel.full_match(p) for p in self.leave)

    def whole(self) -> bool:
        """It brings a folder's Python whole: one of its sources is `**/*.py` under its folder."""
        return any(p == "**/*.py" or p.endswith("/**/*.py") for p in self.take)


def read_build(folder: str, text: str) -> list[Target]:
    """The targets a BUILD file declares: it is Python, so it runs with each target kind it calls recording its fields."""
    made: list[Target] = []
    kinds = {n.func.id for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}

    def kind(name: str):  # noqa: ANN202
        return lambda **fields: made.append(Target(folder, name, fields))
    exec(compile(text, f"{folder or '.'}/BUILD", "exec"), {**{k: kind(k) for k in kinds}, "__builtins__": __builtins__})
    return made


def targets(every: list[str]) -> dict[tuple[str, str], Target]:
    found = {}
    for path in every:
        if PurePosixPath(path).name == "BUILD":
            folder = str(PurePosixPath(path).parent).removeprefix(".")
            for t in read_build(folder, (ROOT / path).read_text()):
                found[(folder, t.name)] = t
    return found


def address(text: str, here: str) -> tuple[str, str] | None:
    """(folder, name) of a target address; None for a file's (`a/b.py`), which brings that file alone."""
    if ":" not in text:
        return None
    folder, name = text.split(":", 1)
    return (here if folder == "" else folder.removeprefix("//"), name)


def declared(test: Target, module: str, every: dict[tuple[str, str], Target]) -> list[Target]:
    """The targets a test module's sandbox holds whole by declaration: its target's `dependencies` and its `overrides`
    entry's, and theirs in turn."""
    names = list(test.fields.get("dependencies") or [])
    rel = str(PurePosixPath(module).relative_to(test.folder)) if test.folder else module
    for key, fields in (test.fields.get("overrides") or {}).items():
        if rel in ((key,) if isinstance(key, str) else key):
            names += fields.get("dependencies") or []
    seen: dict[tuple[str, str], Target] = {}
    todo = [(n, test.folder) for n in names]
    while todo:
        name, here = todo.pop()
        key = address(name, here)
        if key in every and key not in seen:
            seen[key] = every[key]
            todo += [(n, key[0]) for n in every[key].fields.get("dependencies") or []]
    return list(seen.values())


# --- what a test module scans ----------------------------------------------------------------------------------------

def joined(base: tuple, more: tuple) -> tuple:
    """`base / more`; UNKNOWN when it climbs out of the repository."""
    parts = list(base)
    for p in more:
        if p == "..":
            if not parts:
                return UNKNOWN
            parts.pop()
        elif p not in ("", "."):
            parts.append(p)
    return tuple(parts)


class Paths:
    """Follows a module's names to the repository paths they hold. A value is ("path", parts, open): parts from the
    repository's root, `open` when something it could not read was joined to it; ("str", s); or UNKNOWN."""

    def __init__(self, tree: ast.Module, module: str) -> None:
        self.file = tuple(PurePosixPath(module).parts)
        self.bound: dict[str, list[ast.AST]] = {}
        defs = {}
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and node.value is not None:
                for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                    self.bind(target, node.value)
            elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
                self.bind(node.target, node.iter)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs.setdefault(node.name, []).append(node)
                args = [*node.args.posonlyargs, *node.args.args]
                for arg, default in zip(args[len(args) - len(node.args.defaults):], node.args.defaults):
                    self.bound.setdefault(arg.arg, []).append(default)
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
            name = call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, "attr", None)
            for fn in defs.get(name, []):
                params = [a.arg for a in [*fn.args.posonlyargs, *fn.args.args]]
                if isinstance(call.func, ast.Attribute) and params[:1] in (["self"], ["cls"]):
                    params = params[1:]
                for i, arg in enumerate(call.args):
                    to = params[i] if i < len(params) else (fn.args.vararg.arg if fn.args.vararg else None)
                    if to:
                        self.bound.setdefault(to, []).append(arg.value if isinstance(arg, ast.Starred) else arg)
                for kw in call.keywords:
                    if kw.arg:
                        self.bound.setdefault(kw.arg, []).append(kw.value)

    def bind(self, target: ast.AST, value: ast.AST) -> None:
        if isinstance(target, ast.Name):
            self.bound.setdefault(target.id, []).append(value)
        elif isinstance(target, (ast.Tuple, ast.List)):
            pairs = (zip(target.elts, value.elts) if isinstance(value, (ast.Tuple, ast.List))
                     and len(value.elts) == len(target.elts) else ((t, None) for t in target.elts))
            for t, v in pairs:
                self.bind(t, v) if v is not None else self.bind(t, ast.Name("__unknown__"))

    def of(self, node: ast.AST, seen: frozenset = frozenset()) -> set:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return {("str", node.value)}
        if isinstance(node, ast.Name):
            if node.id == "__file__":
                return {("path", self.file, False)}
            if node.id in seen or node.id not in self.bound:
                return {UNKNOWN}
            return set().union(*(self.of(v, seen | {node.id}) for v in self.bound[node.id]))
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in ("self", "cls"):
            return self.of(ast.Name(node.attr), seen)  # a constant of the test's class
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return set().union(set(), *(self.of(e, seen) for e in node.elts))
        if isinstance(node, ast.Starred):
            return self.of(node.value, seen)
        if isinstance(node, ast.IfExp):
            return self.of(node.body, seen) | self.of(node.orelse, seen)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            return {self.join(a, b) for a in self.of(node.left, seen) for b in self.of(node.right, seen)}
        if isinstance(node, ast.Attribute) and node.attr == "parent":
            return {self.up(v, 1) for v in self.of(node.value, seen)}
        if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "parents"
                and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int)):
            return {self.up(v, node.slice.value + 1) for v in self.of(node.value.value, seen)}
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in ("Path", "PurePath", "PurePosixPath") and node.args:
                return self.chain([self.of(a, seen) for a in node.args])
            if isinstance(func, ast.Attribute) and func.attr in ("resolve", "absolute"):
                return self.of(func.value, seen)
            if isinstance(func, ast.Attribute) and func.attr == "joinpath":
                return self.chain([self.of(func.value, seen), *(self.of(a, seen) for a in node.args)])
            if isinstance(func, ast.Name) and func.id == "sorted" and node.args:
                return self.of(node.args[0], seen)
        return {UNKNOWN}

    def chain(self, values: list[set]) -> set:
        out = values[0]
        for more in values[1:]:
            out = {self.join(a, b) for a in out for b in more}
        return out

    @staticmethod
    def join(a: tuple, b: tuple) -> tuple:
        if a[0] == "path" and b[0] == "str":
            parts = joined(a[1], tuple(PurePosixPath(b[1]).parts))
            return UNKNOWN if parts == UNKNOWN else ("path", parts, a[2])
        if a[0] == "str" and b[0] == "str":
            return ("str", f"{a[1]}/{b[1]}")
        if a[0] == "path":  # joined to what it cannot read: somewhere under it
            return ("path", a[1], True)
        return UNKNOWN

    @staticmethod
    def up(v: tuple, n: int) -> tuple:
        if v[0] != "path" or v[2]:
            return UNKNOWN
        return ("path", v[1][:-n], False) if len(v[1]) >= n else UNKNOWN

    def folders(self, node: ast.AST) -> set[tuple[tuple[str, ...], bool]]:
        """The repository folders a listing's subject is, each with whether it is only as near as could be read."""
        out = set()
        for v in self.of(node):
            if v[0] == "path":
                out.add((v[1], v[2]))
            elif v[0] == "str" and not PurePosixPath(v[1]).is_absolute():  # relative to where the test runs: the root
                parts = joined((), tuple(PurePosixPath(v[1]).parts))
                if parts != UNKNOWN:
                    out.add((parts, False))
        return out


def can_match_python(pattern: ast.AST | None, paths: Paths) -> bool:
    """Whether a listing's pattern can match a `.py` file: one it cannot read can."""
    if pattern is None:
        return True
    values = paths.of(pattern)
    return any(v[0] != "str" or not PurePosixPath(v[1]).suffix or any(c in PurePosixPath(v[1]).suffix for c in "*?[")
               or PurePosixPath(v[1]).suffix == ".py" for v in values)


def scans(tree: ast.Module, module: str) -> list[tuple[int, tuple[str, ...], bool]]:
    """(line, folder, open) of each listing in a module that can find Python in a repository folder."""
    paths = Paths(tree, module)
    found = []
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)):
        func = call.func
        if isinstance(func.value, ast.Name) and func.value.id == "os":
            subject, pattern = (call.args[0] if call.args else None), None
            if func.attr not in OS_LISTS or subject is None:
                continue
        elif isinstance(func.value, ast.Name) and func.value.id == "ast":
            continue  # ast.walk: a tree, not a folder
        elif func.attr in LISTS:
            subject, pattern = func.value, (call.args[0] if func.attr in ("glob", "rglob") and call.args else None)
        else:
            continue
        if can_match_python(pattern, paths):
            found += [(call.lineno, folder, near) for folder, near in sorted(paths.folders(subject))]
    return found


def undeclared(every: list[str], builds: dict[tuple[str, str], Target]) -> list[str]:
    """Each scan of a test the tool runs whose folder holds Python no declared target brings whole."""
    wholes = [t for t in builds.values() if t.whole()]
    python = [f for f in every if f.endswith(".py") and any(t.owns(f) for t in wholes)]
    problems = []
    for test in (t for t in builds.values() if t.kind == "python_tests" and not t.fields.get("skip_tests")):
        for module in (f for f in every if f.endswith(".py") and test.owns(f)):
            held = declared(test, module, builds)
            with warnings.catch_warnings():  # a test's own text may warn (an escape in a string): not this check's
                warnings.simplefilter("ignore", SyntaxWarning)
                tree = ast.parse((ROOT / module).read_text())
            for line, folder, near in scans(tree, module):
                under = [f for f in python if not folder or PurePosixPath(f).is_relative_to(PurePosixPath(*folder))]
                missing = [f for f in under if not any(t.owns(f) for t in held)]
                if missing:
                    would = sorted({f"{t.folder}:{t.name}" for t in wholes for f in missing if t.owns(f)})
                    where = "/".join(folder) or "the repository's root"
                    problems.append(f"{module}:{line} lists {where}{' (or a folder under it it cannot name)' if near else ''}"
                                    f", whose Python ({len(missing)} files, e.g. {missing[0]}) its sandbox holds only in "
                                    f"part: declare one of {', '.join(would)} for it in {test.folder}/BUILD")
    return problems


class EveryScanSeesItsFolder(unittest.TestCase):
    def test_each_scan_of_the_repositorys_python_declares_the_area_it_scans(self):
        every = files()
        self.assertEqual(undeclared(every, targets(every)), [])

    def scan(self, code: str, module: str = "tests/test_x.py") -> list[tuple[int, tuple[str, ...], bool]]:
        return scans(ast.parse(code), module)

    def test_it_follows_the_root_through_names_loops_and_parameters(self):
        code = ("from pathlib import Path\nROOT = Path(__file__).resolve().parents[1]\nENGINE = ROOT / 'engine' / 'engine'\n"
                "a = list(ENGINE.rglob('*.py'))\n"
                "for top in ('plugins/factory/sfactory', 'runtime'):\n    b = (ROOT / top).rglob('*.py')\n"
                "def sources(*parts):\n    return [p for part in parts for p in (ROOT / part).rglob('*.py')]\n"
                "c = sources('engine')\n")
        self.assertEqual(sorted(self.scan(code)), [
            (4, ("engine", "engine"), False), (6, ("plugins", "factory", "sfactory"), False), (6, ("runtime",), False),
            (8, ("engine",), False)])

    def test_a_folder_it_cannot_name_is_taken_as_the_one_it_can(self):
        code = "import os\nfrom pathlib import Path\nROOT = Path(__file__).parent.parent\nos.walk(ROOT / os.environ['X'])\n"
        self.assertEqual(self.scan(code), [(4, (), True)])

    def test_a_listing_that_cannot_find_python_or_lies_outside_the_repository_is_no_scan(self):
        code = ("import ast, tempfile\nfrom pathlib import Path\nROOT = Path(__file__).parents[1]\n"
                "a = (ROOT / 'plugins' / 'factory' / 'skills').rglob('*.md')\n"
                "b = Path(tempfile.mkdtemp()).rglob('*.py')\nc = ast.walk(ast.parse(''))\nd = self.dir.iterdir()\n")
        self.assertEqual(self.scan(code), [])

    def test_a_scan_with_no_declaration_is_named_and_one_with_it_passes(self):
        build = ('python_tests(name="tests", sources=["test_*.py"], '
                 'overrides={"test_ok.py": {"dependencies": ["code:text"]}})\n')
        every = {"tests/BUILD": build, "code/BUILD": 'files(name="text", sources=["**/*.py"])\n',
                 "code/a/m.py": "", "code/b.md": "",
                 "tests/test_ok.py": "from pathlib import Path\nROOT = Path(__file__).parents[1]\n"
                                     "x = (ROOT / 'code' / 'a').rglob('*.py')\n",
                 "tests/test_bare.py": "from pathlib import Path\nx = Path('code').rglob('*')\n"}
        global ROOT
        kept, ROOT = ROOT, Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        try:
            for name, text in every.items():
                (ROOT / name).parent.mkdir(parents=True, exist_ok=True)
                (ROOT / name).write_text(text)
            self.assertEqual(undeclared(list(every), targets(list(every))), [
                "tests/test_bare.py:2 lists code, whose Python (1 files, e.g. code/a/m.py) its sandbox holds only in "
                "part: declare one of code:text for it in tests/BUILD"])
        finally:
            ROOT = kept


if __name__ == "__main__":
    unittest.main()
