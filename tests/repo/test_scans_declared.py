"""A test that lists a folder of Python by its path (`rglob("*.py")` over plugins/factory/sfactory, engine/engine, the
runtime) sees, in the sandbox the project's test tool runs it in (Pants), only the files its BUILD dependencies bring:
its imports, or nothing of an area it cannot import. Its scan then finds part of the folder or nothing, and its
"nothing does X" passes having checked nothing. So each such test names, in its BUILD target's `dependencies` or its
`overrides` entry, a target that brings every Python file the folder holds (`plugins/factory:code`, `engine:text`,
`runtime:text`). This reads every module of every test target the tool runs and fails on one that does not, naming the
targets that would. Its subject is the whole repository, so it runs outside the sandbox.

What a scan is: a call the test module makes of `rglob`, `glob`, `iterdir` or `walk` on a path (not on the test
itself: `self.walk(...)` is its own method), of `os.walk`, `os.listdir`, `os.scandir` of one, or of `glob.glob`,
`glob.iglob` by their pattern, whose pattern can match a `.py` file (`*.md` cannot; `*`, `*.py` or a pattern it cannot
read can); and a call of a function of another module of the repository that is given a folder of it, when that
function, or one of its module's it calls, lists (`contract.check(root)`): it is read there with its parameters holding
what it was given, and a folder it lists that cannot be read there is the folder it was given. What its folder is: the path the call is made on, followed through the names that build it, each read in
the function it is used in, then the ones around it, then the module (an assignment, a tuple taken apart, a `for`, a
`with`, a function's parameters at each call of it here and what it returns, a constant of the test's class or an
attribute it sets on `self`, a name imported from another module of the repository), from a file: the module's own
(`__file__`) or an imported module's (`<module>.__file__`, found under the source roots pants.toml names, as the tool
finds it), with `.resolve()`, `.parent`, `.parents[N]`, `os.path.dirname` and the strings joined to it (`/`,
`Path(...)`, `.joinpath`, `os.path.join`); `Path.cwd()` and a relative string are the root, where the tool runs a test.

It fails closed: a path joined to something it cannot read is taken as the whole folder it can (`ROOT / part` is ROOT),
and a folder it cannot read at all as the repository's root, so such a scan fails until the test builds its folder in a
form above. No scan is only what it knows lies outside the repository: a temporary folder (`tempfile`), the user's home
or a folder the environment names (the isolation makes both temporary), an absolute path, a module of no source root
(the standard library, a dependency), an attribute or a helper of the test that this module never sets or defines
(`self.home`, from a fixture class elsewhere), an item of one of these, and what a call this check cannot read makes
when it is given one of them and no folder of the repository (the code under test, `outputs.folder(...)` of a run made
in a temporary folder, makes its own there).

The areas are what the BUILD files say, never a list here: a target whose sources include `**/*.py` under its folder
brings that folder's Python whole. Run: python3 -m unittest discover -s tests/repo -t tests"""

from __future__ import annotations

import ast
import builtins
import subprocess
import tomllib
import unittest
import warnings
from pathlib import Path, PurePosixPath

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)

ROOT = Path(__file__).resolve().parents[2]
LISTS = {"rglob", "glob", "iterdir", "walk"}  # a Path's own listings
BY_SUBJECT = {"os.walk", "os.listdir", "os.scandir"}  # listings of the path given first
BY_PATTERN = {"glob.glob", "glob.iglob"}  # listings of a pattern, relative to `root_dir` or where the test runs
PATHS = {"pathlib.Path", "pathlib.PurePath", "pathlib.PurePosixPath", "os.path.join", "posixpath.join"}
SAME = {"os.path.abspath", "os.path.realpath", "os.path.normpath", "os.fspath", "str", "sorted", "list", "tuple", "set"}
CWD = {"pathlib.Path.cwd", "os.getcwd"}
MACHINE = {"pathlib.Path.home", "os.getenv", "os.environ.get", "os.path.expanduser"}  # the machine's folders
UNKNOWN = ("?",)
OUTSIDE = ("out",)  # a folder known to lie outside the repository
WILD = "*?["


def files() -> list[str]:
    """Every file of the checkout the test tool sees: tracked, or new and not ignored."""
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True,
                         check=True)
    return [f for f in out.stdout.splitlines() if (ROOT / f).is_file()]


def parse(text: str) -> ast.Module:
    with warnings.catch_warnings():  # a module's own text may warn (an escape in a string): not this check's
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(text)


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
    """(folder, name) of a target address; None for a file's (`a/b.py`, or `a/b.py:../t` naming its owning target),
    which brings that file alone."""
    folder, _, name = text.partition(":")
    if not name or PurePosixPath(folder).suffix:
        return None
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


# --- where the modules are -------------------------------------------------------------------------------------------

class Repo:
    """The checkout's files and the source roots the test tool imports from (pants.toml's `[source] root_patterns`: a
    pattern with a leading `/` is that folder, one without is every folder whose path ends so)."""

    def __init__(self, every: list[str]) -> None:
        self.every = set(every)
        config = ROOT / "pants.toml"
        patterns = tomllib.loads(config.read_text()).get("source", {}).get("root_patterns", ["/"]) if config.is_file() \
            else ["/"]
        folders = {str(p) for f in every for p in PurePosixPath(f).parents if str(p) != "."}
        self.roots = sorted({p.strip("/") for p in patterns if p.startswith("/")}
                            | {f for p in patterns if not p.startswith("/") for f in folders
                               if f == p.strip("/") or f.endswith("/" + p.strip("/"))}, key=len, reverse=True)
        self.read: dict = {}  # a module's Paths by its file, and what a function lists by its call's values

    def root_of(self, module: str) -> str:
        return next((r for r in self.roots if not r or PurePosixPath(module).is_relative_to(r)), "")

    def find(self, dotted: str, near: str) -> str | None:
        """The repository file of a module by its dotted name, from the source root of `near` first."""
        own = self.root_of(near)
        for root in [own, *(r for r in self.roots if r != own)]:
            base = PurePosixPath(root, *dotted.split("."))
            for path in (f"{base}.py", f"{base}/__init__.py"):
                if path in self.every:
                    return path
        return None

    def ours(self, dotted: str) -> bool:
        """Whether a package of this name lies under a source root: one it cannot find there is not a dependency's."""
        top = dotted.split(".")[0]
        return any(f"{PurePosixPath(r, top)}/__init__.py" in self.every or f"{PurePosixPath(r, top)}.py" in self.every
                   for r in self.roots)

    def paths(self, module: str) -> Paths:
        if module not in self.read:
            self.read[module] = Paths(parse((ROOT / module).read_text()), module, self)
        return self.read[module]

    def lists(self, module: str, name: str, args: list[set], keywords: dict[str, set], seen: frozenset) -> set:
        """The folders a function of a module lists when a caller elsewhere gives it these values, as values: its own
        listings and those of the functions of its module it calls, read with its parameters holding what it was given.
        A folder of one it cannot read is taken as the repository folders it was given (it lists what it is handed)."""
        kept = tuple(sorted((k, frozenset(v)) for k, v in keywords.items()))
        tag = (module, name, tuple(frozenset(a) for a in args), kept)
        if tag in seen:
            return set()
        if tag not in self.read:
            there = Paths(parse((ROOT / module).read_text()), module, self)
            there.enter(name, args, keywords)
            given = {v for a in [*args, *keywords.values()] for v in a if v[0] == "path"}
            out = set()
            for _, subject in there.listings(there.reachable(name), seen | {tag}):
                out |= (subject - {UNKNOWN}) | given if UNKNOWN in subject else subject
            self.read[tag] = out
        return self.read[tag]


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


def from_text(s: str) -> tuple:
    """A string as a path: from the root when relative (a test runs there), outside the repository when absolute."""
    if PurePosixPath(s).is_absolute() or s.startswith("~"):
        return OUTSIDE
    parts = joined((), PurePosixPath(s).parts)
    return UNKNOWN if parts == UNKNOWN else ("path", parts, False)


FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def own(fn: ast.AST):
    """The nodes of a function's body, not those of a function or class inside it."""
    todo = list(ast.iter_child_nodes(fn))
    while todo:
        node = todo.pop()
        yield node
        todo += [c for c in ast.iter_child_nodes(node) if not isinstance(c, (*FUNCTIONS, ast.ClassDef))]


class Given(ast.expr):
    """A value a caller in another module passes a parameter: what it is there."""
    _fields = ()

    def __init__(self, values: set) -> None:
        super().__init__()
        self.values = values


class Paths:
    """Follows a module's names to the repository paths they hold. A value is ("path", parts, open): parts from the
    repository's root, `open` when something it could not read was joined to it; ("str", s); ("mod", dotted, file) for
    a module of the repository; ("fn", file, name) for a function of one; ("ext", dotted) for a name of a module outside
    it; OUTSIDE; or UNKNOWN. A scope is the functions around a node, outermost first: a name is read in the function it
    is used in, then in each one around it, then in the module (a class's body is the module's, as `self.X` reads it)."""

    def __init__(self, tree: ast.Module, module: str, repo: Repo) -> None:
        self.module, self.repo = module, repo
        self.file = tuple(PurePosixPath(module).parts)
        self.bound: dict[tuple[tuple, str], list[tuple[ast.AST | None, tuple]]] = {}
        self.imported: dict[str, str] = {}
        self.defs: dict[str, list[tuple[ast.AST, tuple]]] = {}
        self.memo: dict[tuple, set] = {}
        self.scopes: dict[int, tuple] = {}  # each call's scope
        self.package = PurePosixPath(module).relative_to(repo.root_of(module) or ".").parent.parts
        calls: list[tuple[ast.Call, tuple]] = []
        self.visit(tree, (), calls)
        for call, scope in calls:  # a function's parameters hold what each call of it here passes
            name = call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, "attr", None)
            for fn, inner in self.defs.get(name, []):
                params = [a.arg for a in [*fn.args.posonlyargs, *fn.args.args]]
                if isinstance(call.func, ast.Attribute) and params[:1] in (["self"], ["cls"]):
                    params = params[1:]
                for i, arg in enumerate(call.args):
                    to = params[i] if i < len(params) else (fn.args.vararg.arg if fn.args.vararg else None)
                    if to:
                        self.add(inner, to, arg.value if isinstance(arg, ast.Starred) else arg, scope)
                for kw in call.keywords:
                    if kw.arg:
                        self.add(inner, kw.arg, kw.value, scope)

    def add(self, scope: tuple, name: str, value: ast.AST | None, where: tuple) -> None:
        self.bound.setdefault((scope, name), []).append((value, where))

    def enter(self, name: str, args: list[set], keywords: dict[str, set]) -> None:
        """A function of this module called from another, with what that caller gives each parameter."""
        for fn, inner in self.defs.get(name, []):
            params = [a.arg for a in [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]]
            for param, values in [*zip(params, args), *((k, v) for k, v in keywords.items() if k in params)]:
                self.add(inner, param, Given(values), ())

    def reachable(self, name: str) -> list[ast.Call]:
        """The calls a function of this module makes, and those of each function of the module it calls in turn."""
        todo, done, calls = [name], set(), []
        while todo:
            fn_name = todo.pop()
            if fn_name in done or fn_name not in self.defs:
                continue
            done.add(fn_name)
            for fn, _ in self.defs[fn_name]:
                for node in (n for n in own(fn) if isinstance(n, ast.Call)):
                    calls.append(node)
                    if isinstance(node.func, ast.Name):
                        todo.append(node.func.id)
        return calls

    def listings(self, calls: list[ast.Call], seen: frozenset = frozenset()) -> list[tuple[int, set]]:
        """(line, what it lists) of each of these calls that can list Python: a listing made here, or a call of a
        function of another module of the repository, given a folder of it, that lists one (`contract.check(root)`)."""
        found = []
        for call in calls:
            func, scope = call.func, self.scopes.get(id(call), ())
            if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in ("self", "cls"):
                continue  # the test's own method (`self.walk(...)`)
            if isinstance(func, ast.Attribute):
                subject = self.listing(call, scope)
                if subject is not None:
                    found.append((call.lineno, subject))
                    continue
            elsewhere = {v for v in self.of(func, scope) if v[0] == "fn" and v[1] != self.module}
            if not elsewhere:
                continue
            args = [self.of(a.value if isinstance(a, ast.Starred) else a, scope) for a in call.args]
            keywords = {k.arg: self.of(k.value, scope) for k in call.keywords if k.arg}
            if any(v[0] == "path" for values in [*args, *keywords.values()] for v in values):
                subject = set().union(set(), *(self.repo.lists(fn[1], fn[2], args, keywords, seen) for fn in elsewhere))
                if subject:
                    found.append((call.lineno, subject))
        return found

    def listing(self, call: ast.Call, scope: tuple) -> set | None:
        """What a call of `<x>.rglob/glob/iterdir/walk`, `os.walk/listdir/scandir` or `glob.glob/iglob` lists, when its
        pattern can match a `.py` file; None for any other call."""
        func = call.func
        receiver = self.of(func.value, scope)
        names = {f"{v[1]}.{func.attr}" for v in receiver if v[0] in ("ext", "mod")}
        if names & BY_SUBJECT:
            if not call.args:
                return None
            subject, pattern = self.of(call.args[0], scope), None
        elif names & BY_PATTERN:
            given = call.args[0] if call.args else next((k.value for k in call.keywords if k.arg == "pathname"), None)
            if given is None:
                return None
            root = next((k.value for k in call.keywords if k.arg == "root_dir"), None)
            pattern = self.of(given, scope)
            subject = self.pattern(pattern, self.of(root, scope) if root is not None else {("path", (), False)})
        elif names or func.attr not in LISTS:
            return None  # a module's own function (`ast.walk`), or no listing
        else:
            given = call.args[0] if func.attr in ("glob", "rglob") and call.args else None
            subject, pattern = receiver, (self.of(given, scope) if given is not None else None)
        return subject if can_match_python(pattern) else None

    def visit(self, node: ast.AST, scope: tuple, calls: list) -> None:
        for child in ast.iter_child_nodes(node):
            inner = scope
            if isinstance(child, FUNCTIONS):
                inner = (*scope, id(child))
                if not isinstance(child, ast.Lambda):
                    self.defs.setdefault(child.name, []).append((child, inner))
                args = [*child.args.posonlyargs, *child.args.args]
                for arg, default in zip(args[len(args) - len(child.args.defaults):], child.args.defaults):
                    self.add(inner, arg.arg, default, scope)
            else:
                self.record(child, scope, calls)
            self.visit(child, inner, calls)

    def record(self, node: ast.AST, scope: tuple, calls: list) -> None:
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and node.value is not None:
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                self.bind(target, node.value, scope)
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            self.bind(node.target, node.iter, scope, rows=True)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    self.bind(item.optional_vars, item.context_expr, scope)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                self.imported[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname \
                    else alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            package = self.package[:len(self.package) - node.level + 1] if node.level else ()
            base = ".".join([*package, *([node.module] if node.module else [])])
            for alias in node.names:
                self.imported[alias.asname or alias.name] = f"{base}.{alias.name}".lstrip(".")
        elif isinstance(node, ast.Call):
            calls.append((node, scope))
            self.scopes[id(node)] = scope

    def bind(self, target: ast.AST, value: ast.AST | None, scope: tuple, rows: bool = False) -> None:
        """`rows`: the value is what a loop runs over, so a tuple target takes each of its rows apart."""
        if isinstance(target, ast.Name):
            self.add(scope, target.id, value, scope)
        elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id in ("self", "cls"):
            self.add((), f"self.{target.attr}", value, scope)  # an attribute the test sets on itself, in any method
        elif isinstance(target, (ast.Tuple, ast.List)):
            n = len(target.elts)
            literal = (ast.Tuple, ast.List)
            if rows and isinstance(value, literal) and all(isinstance(r, literal) and len(r.elts) == n for r in value.elts):
                pairs = [(t, r.elts[i]) for r in value.elts for i, t in enumerate(target.elts)]
            elif not rows and isinstance(value, literal) and len(value.elts) == n:
                pairs = list(zip(target.elts, value.elts))
            else:  # an item of what it cannot take apart here
                pairs = [(t, ast.Subscript(value=value, slice=ast.Constant(i)) if value is not None else None)
                         for i, t in enumerate(target.elts)]
            for t, v in pairs:
                self.bind(t, v, scope)

    def values(self, key: tuple, seen: frozenset) -> set:
        tag = (self.module, key)
        if tag in seen:
            return {UNKNOWN}
        if key not in self.memo:
            self.memo[key] = set().union(set(), *(self.of(v, where, seen | {tag}) for v, where in self.bound[key]))
        return self.memo[key]

    def named(self, dotted: str, seen: frozenset) -> set:
        """What an imported name is: a module of the repository, a name a module of it binds, or outside it."""
        found = self.repo.find(dotted, self.module)
        if found:
            return {("mod", dotted, found)}
        owner, _, name = dotted.rpartition(".")
        home = self.repo.find(owner, self.module) if owner else None
        if home:
            there = self.repo.paths(home)
            if name in there.defs:
                return {("fn", home, name)}
            if ((), name) in there.bound or name in there.imported:
                return there.of(ast.Name(name), (), seen)
            return {UNKNOWN}
        return {UNKNOWN} if self.repo.ours(dotted) else {("ext", dotted)}

    def of(self, node: ast.AST | None, scope: tuple = (), seen: frozenset = frozenset()) -> set:
        if node is None:
            return {UNKNOWN}
        if isinstance(node, Given):
            return node.values
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return {("str", node.value)}
        if isinstance(node, ast.Name):
            if node.id == "__file__":
                return {("path", self.file, False)}
            key = next(((scope[:k], node.id) for k in range(len(scope), -1, -1) if (scope[:k], node.id) in self.bound),
                       None)
            if key:
                return self.values(key, seen)
            if node.id in self.imported:
                tag = (self.module, "import", node.id)
                if tag in seen:
                    return {UNKNOWN}
                if tag not in self.memo:
                    self.memo[tag] = self.named(self.imported[node.id], seen | {tag})
                return self.memo[tag]
            if node.id in self.defs:
                return {("fn", self.module, node.id)}
            return {("ext", node.id)} if node.id in vars(builtins) else {UNKNOWN}
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in ("self", "cls"):
            for name in (f"self.{node.attr}", node.attr):  # one it sets, or a constant of its class
                if ((), name) in self.bound:
                    return self.values(((), name), seen)
            return {OUTSIDE}  # set by a fixture this module does not hold: the test's own state, not the repository
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return set().union(set(), *(self.of(e, scope, seen) for e in node.elts))
        if isinstance(node, ast.Starred):
            return self.of(node.value, scope, seen)
        if isinstance(node, ast.IfExp):
            return self.of(node.body, scope, seen) | self.of(node.orelse, scope, seen)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            return {self.join(a, b) for a in self.of(node.left, scope, seen) for b in self.of(node.right, scope, seen)}
        if isinstance(node, ast.Subscript) and ("ext", "os.environ") in self.of(node.value, scope, seen):
            return {OUTSIDE}  # a folder the environment names: the machine's, which the isolation makes a temporary one
        if isinstance(node, ast.Attribute):
            return {self.attribute(v, node.attr, seen) for v in self.of(node.value, scope, seen)}
        if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "parents"
                and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int)):
            return {self.up(v, node.slice.value + 1) for v in self.of(node.value.value, scope, seen)}
        if isinstance(node, ast.Subscript):
            index = node.slice.value if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int) \
                else None
            if isinstance(node.value, ast.Call) and index is not None:
                return self.call(node.value, scope, seen, index)
            return item(self.of(node.value, scope, seen))
        if isinstance(node, ast.Call):
            return self.call(node, scope, seen)
        return {UNKNOWN}

    def attribute(self, v: tuple, attr: str, seen: frozenset) -> tuple:
        if v[0] == "mod":
            if attr == "__file__":
                return ("path", tuple(PurePosixPath(v[2]).parts), False)
            values = self.named(f"{v[1]}.{attr}", seen)
            return next(iter(values)) if len(values) == 1 else UNKNOWN
        if v[0] == "ext":
            return OUTSIDE if attr == "__file__" else ("ext", f"{v[1]}.{attr}")
        if v == OUTSIDE:
            return OUTSIDE
        if attr == "parent":
            return self.up(v, 1)
        return UNKNOWN

    def call(self, node: ast.Call, scope: tuple, seen: frozenset, index: int | None = None) -> set:
        """What a call makes; with `index`, the item at it of what it makes (`a, b = helper()`)."""
        func = node.func
        if index is not None and not self.method(node) and "fn" not in {v[0] for v in self.of(func, scope, seen)}:
            return item(self.call(node, scope, seen))  # no function here to take its return apart
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in ("self", "cls"):
            if func.attr == "enterContext" and node.args:
                return self.of(node.args[0], scope, seen)
            if func.attr in self.defs:
                return self.returns(func.attr, seen, index)
            return {OUTSIDE}  # a fixture's helper: what it makes is the test's own
        if isinstance(func, ast.Attribute) and func.attr in ("resolve", "absolute", "expanduser"):
            return self.of(func.value, scope, seen)
        if isinstance(func, ast.Attribute) and func.attr == "joinpath":
            return self.chain([self.of(func.value, scope, seen), *(self.of(a, scope, seen) for a in node.args)])
        out = set()
        given = [self.of(a, scope, seen) for a in [*node.args, *(k.value for k in node.keywords)]]
        # the code under test, given a folder outside the repository and none in it, makes its own there
        made_outside = any(v == {OUTSIDE} for v in given) and not any(x[0] == "path" for v in given for x in v)
        for callee in self.of(func, scope, seen):
            name = callee[1] if callee[0] == "ext" else None
            if callee[0] == "fn":
                made = self.repo.paths(callee[1]).returns(callee[2], seen, index)
                out |= (made - {UNKNOWN}) | {OUTSIDE} if made_outside and UNKNOWN in made else made
            elif callee == OUTSIDE or (name and name.split(".")[0] == "tempfile") or name in MACHINE:
                out.add(OUTSIDE)
            elif name in CWD:
                out.add(("path", (), False))
            elif name in PATHS and node.args:
                out |= self.chain([self.of(a, scope, seen) for a in node.args])
            elif name in SAME and node.args:
                out |= self.of(node.args[0], scope, seen)
            elif name == "os.path.dirname" and node.args:
                out |= {self.up(v, 1) for v in self.of(node.args[0], scope, seen)}
            elif made_outside:
                out.add(OUTSIDE)
            else:
                out.add(UNKNOWN)
        return out or {UNKNOWN}

    def method(self, node: ast.Call) -> bool:
        """A call of the test's own method, one this module defines."""
        func = node.func
        return (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in ("self", "cls")
                and func.attr in self.defs)

    def returns(self, name: str, seen: frozenset, index: int | None = None) -> set:
        """What a function of this module returns, whatever its arguments; with `index`, the item at it."""
        tag = (self.module, "return", name, index)
        if tag in seen:
            return {UNKNOWN}
        if tag not in self.memo:
            made = set()
            for v, inner in ((r.value, inner) for fn, inner in self.defs[name] for r in own(fn)
                             if isinstance(r, ast.Return) and r.value):
                if index is None:
                    made |= self.of(v, inner, seen | {tag})
                elif isinstance(v, (ast.Tuple, ast.List)) and len(v.elts) > index:
                    made |= self.of(v.elts[index], inner, seen | {tag})
                else:
                    made |= item(self.of(v, inner, seen | {tag}))
            self.memo[tag] = made or {UNKNOWN}
        return self.memo[tag]

    def chain(self, values: list[set]) -> set:
        out = values[0]
        for more in values[1:]:
            out = {self.join(a, b) for a in out for b in more}
        return out

    @staticmethod
    def join(a: tuple, b: tuple) -> tuple:
        if a[0] == "str":
            a = from_text(a[1])
        if a == OUTSIDE:
            return OUTSIDE
        if a[0] == "path" and b[0] == "str":
            if PurePosixPath(b[1]).is_absolute():
                return OUTSIDE
            parts = joined(a[1], tuple(PurePosixPath(b[1]).parts))
            return UNKNOWN if parts == UNKNOWN else ("path", parts, a[2])
        if a[0] == "path":  # joined to what it cannot read: somewhere under it
            return ("path", a[1], True)
        return UNKNOWN

    @staticmethod
    def up(v: tuple, n: int) -> tuple:
        if v[0] == "str":
            v = from_text(v[1])
        if v == OUTSIDE:
            return OUTSIDE
        if v[0] != "path" or v[2]:
            return UNKNOWN
        return ("path", v[1][:-n], False) if len(v[1]) >= n else UNKNOWN

    @staticmethod
    def folders(values: set) -> set[tuple[tuple[str, ...], bool]]:
        """The repository folders a listing's subject is, each with whether it is only as near as could be read. What
        it cannot read at all is the repository's root, as near as it can say; what it knows lies outside is none."""
        out = set()
        for v in values:
            if v[0] == "str":
                v = from_text(v[1])
            if v[0] == "path":
                out.add((v[1], v[2]))
            elif v[0] not in ("out", "ext", "mod", "fn"):
                out.add(((), True))
        return out

    def pattern(self, values: set, base: set) -> set:
        """The folders a `glob.glob` pattern lists: its parts before the first with a wildcard, from `base`."""
        out = set()
        for v in values:
            if v[0] == "str":
                v = from_text(v[1])
            if v[0] != "path":
                out.add(v)
                continue
            fixed = []
            for part in v[1]:
                if any(c in part for c in WILD):
                    break
                fixed.append(part)
            out |= {self.join(b, ("str", "/".join(fixed) or ".")) for b in base}
        return out


def item(values: set) -> set:
    """An item of a value: outside the repository when the value is made there (strings aside), else unread."""
    return {OUTSIDE} if OUTSIDE in values and all(v == OUTSIDE or v[0] == "str" for v in values) else {UNKNOWN}


def can_match_python(values: set | None) -> bool:
    """Whether a listing's pattern can match a `.py` file: one it cannot read can."""
    if values is None:
        return True
    return any(v[0] != "str" or not PurePosixPath(v[1]).suffix or any(c in PurePosixPath(v[1]).suffix for c in WILD)
               or PurePosixPath(v[1]).suffix == ".py" for v in values)


def scans(tree: ast.Module, module: str, repo: Repo) -> list[tuple[int, tuple[str, ...], bool]]:
    """(line, folder, open) of each listing in a module that can find Python in a repository folder."""
    paths = Paths(tree, module, repo)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    return [(line, folder, near) for line, subject in paths.listings(calls)
            for folder, near in sorted(paths.folders(subject))]


def undeclared(every: list[str], builds: dict[tuple[str, str], Target]) -> list[str]:
    """Each scan of a test the tool runs whose folder holds Python no declared target brings whole."""
    wholes = [t for t in builds.values() if t.whole()]
    python = [f for f in every if f.endswith(".py") and any(t.owns(f) for t in wholes)]
    repo = Repo(every)
    problems = []
    for test in (t for t in builds.values() if t.kind == "python_tests" and not t.fields.get("skip_tests")):
        for module in (f for f in every if f.endswith(".py") and test.owns(f)):
            held = declared(test, module, builds)
            for line, folder, near in scans(parse((ROOT / module).read_text()), module, repo):
                under = [f for f in python if not folder or PurePosixPath(f).is_relative_to(PurePosixPath(*folder))]
                missing = [f for f in under if not any(t.owns(f) for t in held)]
                if missing:
                    would = sorted({f"{t.folder}:{t.name}" for t in wholes for f in missing if t.owns(f)})
                    if not folder and near:
                        where = ("a folder this check cannot read, so the repository's root (build it from `__file__` "
                                 "or a module's `__file__`, or mark what lies outside with `tempfile`)")
                    else:
                        where = ("/".join(folder) or "the repository's root") + \
                            (" (or a folder under it it cannot name)" if near else "")
                    problems.append(f"{module}:{line} lists {where}, whose Python ({len(missing)} files, e.g. "
                                    f"{missing[0]}) its sandbox holds only in part: declare one of {', '.join(would)} "
                                    f"for it in {test.folder}/BUILD")
    return problems


class EveryScanSeesItsFolder(unittest.TestCase):
    REPO = {"runtime/pkg/__init__.py": "", "runtime/pkg/sub/__init__.py": "", "runtime/pkg/sub/m.py": "",
            "engine/engine/__init__.py": "", "engine/engine/factory.py": "from pathlib import Path\n"
            "PLUGIN = Path(__file__).resolve().parents[2] / 'plugins' / 'factory'\n"}

    def test_each_scan_of_the_repositorys_python_declares_the_area_it_scans(self):
        every = files()
        self.assertEqual(undeclared(every, targets(every)), [])

    def scan(self, code: str, module: str = "tests/test_x.py") -> list[tuple[int, tuple[str, ...], bool]]:
        return self.scan_in({module: code}, module)

    def scan_in(self, texts: dict[str, str], module: str, roots: tuple[str, ...] = ("/", "/runtime", "/engine")
                ) -> list[tuple[int, tuple[str, ...], bool]]:
        """Scans of `module` in a repository of these files, whose pants.toml names these source roots."""
        global ROOT
        kept, ROOT = ROOT, Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        config = "[source]\nroot_patterns = [" + ", ".join(f'"{r}"' for r in roots) + "]\n"
        try:
            for name, text in {**self.REPO, **texts, "pants.toml": config}.items():
                (ROOT / name).parent.mkdir(parents=True, exist_ok=True)
                (ROOT / name).write_text(text)
            return sorted(scans(ast.parse(texts[module]), module, Repo([*self.REPO, *texts])))
        finally:
            ROOT = kept

    def test_a_root_pattern_with_no_leading_slash_is_every_folder_that_ends_so(self):
        code = "from pathlib import Path\nimport lib\na = Path(lib.__file__).parent.rglob('*.py')\n"
        texts = {"a/src/lib/__init__.py": "", "a/tests/test_x.py": code}
        self.assertEqual(self.scan_in(texts, "a/tests/test_x.py", roots=("/", "src")), [(3, ("a", "src", "lib"), False)])
        self.assertEqual(self.scan_in(texts, "a/tests/test_x.py", roots=("/",)), [])  # no root holds it: a dependency

    def test_a_function_of_another_module_given_a_folder_lists_it_when_it_or_its_helpers_do(self):
        lister = ("from pathlib import Path\n"
                  "def check(root):\n    return [m for m in modules(root) for p in _files(m)]\n"
                  "def modules(root):\n    return sorted(p for p in root.iterdir() if p.is_dir())\n"
                  "def _files(module):\n    return sorted(module.rglob('*.py'))\n"
                  "def names(root):\n    return [p.name for p in root.rglob('*.md')]\n"
                  "def made(base):\n    return list((Path(__file__).parent / 'data').rglob('*.py'))\n")
        code = ("import tempfile\nfrom pathlib import Path\nfrom pkg import contract\nfrom pkg.contract import names\n"
                "ROOT = Path(__file__).resolve().parents[2]\n"
                "a = contract.check(ROOT / 'runtime' / 'pkg')\nb = names(ROOT / 'runtime')\n"
                "c = contract.check(Path(tempfile.mkdtemp()))\nd = contract.made(ROOT)\n")
        texts = {"runtime/pkg/contract.py": lister, "runtime/tests/test_x.py": code}
        self.assertEqual(self.scan_in(texts, "runtime/tests/test_x.py"), [
            (6, ("runtime", "pkg"), False), (9, ("runtime", "pkg", "data"), False)])

    def test_it_follows_the_root_through_names_loops_and_parameters(self):
        code = ("from pathlib import Path\nROOT = Path(__file__).resolve().parents[1]\nENGINE = ROOT / 'engine' / 'engine'\n"
                "a = list(ENGINE.rglob('*.py'))\n"
                "for top in ('plugins/factory/sfactory', 'runtime'):\n    b = (ROOT / top).rglob('*.py')\n"
                "def sources(*parts):\n    return [p for part in parts for p in (ROOT / part).rglob('*.py')]\n"
                "c = sources('engine')\n")
        self.assertEqual(self.scan(code), [
            (4, ("engine", "engine"), False), (6, ("plugins", "factory", "sfactory"), False), (6, ("runtime",), False),
            (8, ("engine",), False)])

    def test_a_folder_it_cannot_name_is_taken_as_the_one_it_can(self):
        code = "import os\nfrom pathlib import Path\nROOT = Path(__file__).parent.parent\nos.walk(ROOT / os.environ['X'])\n"
        self.assertEqual(self.scan(code), [(4, (), True)])

    def test_an_imported_modules_file_is_its_file_in_the_repository(self):
        code = ("from pathlib import Path\nimport pkg\nfrom pkg.sub import m\nimport pkg.sub as s\n"
                "a = (Path(pkg.__file__).parent / 'sub').rglob('*.py')\nb = Path(m.__file__).parents[1].rglob('*.py')\n"
                "c = Path(s.__file__).resolve().parent.iterdir()\n")
        self.assertEqual(self.scan_in({"runtime/tests/test_x.py": code}, "runtime/tests/test_x.py"), [
            (5, ("runtime", "pkg", "sub"), False), (6, ("runtime", "pkg"), False), (7, ("runtime", "pkg", "sub"), False)])

    def test_a_folder_imported_from_another_module_or_made_by_a_helper_is_followed(self):
        code = ("from engine.factory import PLUGIN\nfrom pathlib import Path\n"
                "def root():\n    return Path(__file__).parents[1]\n"
                "a = PLUGIN.rglob('*.py')\nb = root().rglob('*.py')\n")
        self.assertEqual(self.scan_in({"engine/tests/test_x.py": code}, "engine/tests/test_x.py"), [
            (5, ("plugins", "factory"), False), (6, ("engine",), False)])

    def test_the_forms_of_the_os_and_glob_modules_are_read(self):
        code = ("import glob, os\nfrom pathlib import Path\n"
                "a = glob.glob('engine/**/*.py', recursive=True)\n"
                "b = glob.iglob('**/*.py', root_dir=Path(__file__).parent, recursive=True)\n"
                "c = Path(os.path.dirname(__file__)).parent.rglob('*.py')\n"
                "d = os.walk(os.path.join(os.path.dirname(__file__), '..', 'engine'))\n"
                "e = Path.cwd().rglob('*.py')\nf = glob.glob('docs/*.md')\n")
        self.assertEqual(self.scan(code), [
            (3, ("engine",), False), (4, ("tests",), False), (5, (), False), (6, ("engine",), False), (7, (), False)])

    def test_a_folder_it_cannot_read_at_all_is_the_root(self):
        code = ("import some_lib\nfrom pathlib import Path\nfrom pkg import missing\n"
                "def where(x):\n    return x\n"
                "a = Path(some_lib.find()).rglob('*.py')\nb = missing.glob('*.py')\nc = where(some_lib.x()).iterdir()\n"
                "for p in some_lib.paths():\n    p.rglob('*.py')\n")
        self.assertEqual(self.scan_in({"runtime/tests/test_x.py": code}, "runtime/tests/test_x.py"), [
            (6, (), True), (7, (), True), (8, (), True), (10, (), True)])

    def test_a_listing_that_cannot_find_python_or_lies_outside_the_repository_is_no_scan(self):
        code = ("import ast, os, tempfile\nfrom pathlib import Path\nimport json\nROOT = Path(__file__).parents[1]\n"
                "a = (ROOT / 'plugins' / 'factory' / 'skills').rglob('*.md')\n"
                "b = Path(tempfile.mkdtemp()).rglob('*.py')\nc = ast.walk(ast.parse(''))\nd = self.dir.iterdir()\n"
                "with tempfile.TemporaryDirectory() as tmp:\n    e = Path(tmp).rglob('*.py')\n"
                "self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))\nf = self.home.rglob('*')\n"
                "g = Path(json.__file__).parent.rglob('*.py')\nh = Path.home().rglob('*.py')\n"
                "i = os.walk('/etc')\nj = self.make_project().rglob('*.py')\n")
        self.assertEqual(self.scan(code), [])

    def test_a_name_is_read_in_its_own_function_and_a_folder_the_code_under_test_makes_outside_is_none(self):
        code = ("import os, tempfile\nfrom pathlib import Path\nfrom pkg import load\n"
                "def a():\n    root = Path(__file__).parents[1]\n    return list(root.rglob('*.py'))\n"
                "def b():\n    root = Path(tempfile.mkdtemp())\n    return list(root.rglob('*.py'))\n"
                "def made(base):\n    return base / 'out', 'note'\n"
                "out, note = made(Path(tempfile.mkdtemp()))\nc = out.iterdir()\n"
                "d = Path(os.environ['STATE']).rglob('*')\ne = load(Path(tempfile.mkdtemp()))['folder'].iterdir()\n"
                "self.walk('run', ['a', 'b'])\n")
        self.assertEqual(self.scan_in({"runtime/tests/test_x.py": code}, "runtime/tests/test_x.py"), [
            (6, ("runtime",), False)])

    def test_a_files_address_with_or_without_its_owning_target_is_no_target(self):
        self.assertIsNone(address("a/b.py", "tests"))
        self.assertIsNone(address("a/sub/b.py:../code", "tests"))
        self.assertEqual(address("a:code", "tests"), ("a", "code"))
        self.assertEqual(address(":fixtures", "tests"), ("tests", "fixtures"))
        self.assertEqual(address("//:docs", "tests"), ("", "docs"))

    def test_a_scan_with_no_declaration_is_named_and_one_with_it_passes(self):
        build = ('python_tests(name="tests", sources=["test_*.py"], '
                 'overrides={"test_ok.py": {"dependencies": ["code:text"]}})\n')
        every = {"tests/BUILD": build, "code/BUILD": 'files(name="text", sources=["**/*.py"])\n',
                 "code/a/m.py": "", "code/b.md": "",
                 "tests/test_ok.py": "from pathlib import Path\nROOT = Path(__file__).parents[1]\n"
                                     "x = (ROOT / 'code' / 'a').rglob('*.py')\n",
                 "tests/test_bare.py": "from pathlib import Path\nx = Path('code').rglob('*')\n",
                 "tests/test_lost.py": "import lib\nx = lib.where().rglob('*.py')\n"}
        global ROOT
        kept, ROOT = ROOT, Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        try:
            for name, text in every.items():
                (ROOT / name).parent.mkdir(parents=True, exist_ok=True)
                (ROOT / name).write_text(text)
            self.assertEqual(undeclared(list(every), targets(list(every))), [
                "tests/test_bare.py:2 lists code, whose Python (1 files, e.g. code/a/m.py) its sandbox holds only in "
                "part: declare one of code:text for it in tests/BUILD",
                "tests/test_lost.py:2 lists a folder this check cannot read, so the repository's root (build it from "
                "`__file__` or a module's `__file__`, or mark what lies outside with `tempfile`), whose Python (1 "
                "files, e.g. code/a/m.py) its sandbox holds only in part: declare one of code:text for it in "
                "tests/BUILD"])
        finally:
            ROOT = kept


if __name__ == "__main__":
    unittest.main()
