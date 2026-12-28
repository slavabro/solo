"""One reader and one builder of the record of how a step or run ended: by the code's syntax tree, no module but
`runlog.py` decodes a stored record, reads an outputs row's `note` or a run's `says`, and no module but `endings.py` and
`endingsources.py` builds an `Ending`. A second reader or builder fails here, by file and line.
Run: python3 -m unittest discover -s tests"""

from __future__ import annotations

import ast
import unittest
from collections.abc import Iterator
from pathlib import Path

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)

ROOT = Path(__file__).resolve().parents[1]
TREES = (ROOT / "plugins" / "factory" / "sfactory", ROOT / "engine" / "engine", ROOT / "runtime" / "factory_runtime")
READER = {"plugins/factory/sfactory/runlog.py"}
CORE = {"plugins/factory/sfactory/endings.py", "runtime/factory_runtime/endings/core/model.py"}
BUILDERS = CORE | {"plugins/factory/sfactory/endingsources.py"}
ENDINGS = {"endings", "factory_endings"}  # how a module names the core it imports
RUNLOG = {"runlog", "factory_runlog"}
OUTPUTS = {"outputs", "outputs_of"}  # runlog's reads of the outputs rows
RUN_READS = {"get", "start", "refused", "finish", "reopen", "runs", "recent", "find", "each"}  # runlog's that give runs


def modules() -> Iterator[tuple[str, ast.Module]]:
    for top in TREES:
        for path in sorted(top.rglob("*.py")):
            if "tests" not in path.parts:
                yield str(path.relative_to(ROOT)), ast.parse(path.read_text(), str(path))


def runlog_call(node: ast.AST, names: set[str]) -> bool:
    """`runlog.<one of names>(…)`, however the module names runlog."""
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in names
            and isinstance(node.func.value, ast.Name) and node.func.value.id in RUNLOG)


def is_run(annotation: ast.AST | None) -> bool:
    text = ast.unparse(annotation).replace("'", "").replace('"', "") if annotation is not None else ""
    return any(part.strip().split(".")[-1] == "Run" for part in text.split("|"))


def bound(tree: ast.Module) -> tuple[set[str], set[str]]:
    """The names that hold runs (annotated `Run`, or taken from runlog's reads of runs) and outputs rows (taken from
    runlog's reads of the outputs), in a module."""
    runs: set[str] = set()
    rows: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and is_run(node.annotation):
            runs.add(node.arg)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and is_run(node.annotation):
            runs.add(node.target.id)
        elif isinstance(node, ast.Assign) and runlog_call(node.value, RUN_READS):
            runs.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, (ast.For, ast.comprehension)):
            source = node.iter
            names = {t.id for t in ast.walk(node.target) if isinstance(t, ast.Name)}
            if runlog_call(source, RUN_READS):
                runs.update(names)
            elif runlog_call(source, OUTPUTS) or (isinstance(source, ast.Call) and isinstance(source.func, ast.Attribute)
                                                  and source.func.attr in ("values", "items")
                                                  and runlog_call(source.func.value, OUTPUTS)):
                rows.update(names)
    return runs, rows


def note_of(node: ast.AST, rows: set[str]) -> bool:
    """`row["note"]` or `row.get("note")` of an outputs row, or `runlog.outputs(…)[i]["note"]`."""
    def a_row(value: ast.AST) -> bool:
        return (isinstance(value, ast.Name) and value.id in rows) or (
            isinstance(value, ast.Subscript) and runlog_call(value.value, OUTPUTS))

    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and node.slice.value == "note":
        return a_row(node.value)
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get"
            and node.args != [] and isinstance(node.args[0], ast.Constant) and node.args[0].value == "note"
            and a_row(node.func.value))


def found() -> dict[str, list[str]]:
    """Each rule's breaches, as `file:line`."""
    out: dict[str, list[str]] = {"decode": [], "note": [], "says": [], "builds": [], "reasons": []}
    for name, tree in modules():
        runs, rows = bound(tree)
        for node in ast.walk(tree):
            at = f"{name}:{getattr(node, 'lineno', 0)}"
            if name not in READER | CORE and isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and node.func.attr == "decode" and isinstance(node.func.value, ast.Name) \
                    and node.func.value.id in ENDINGS:
                out["decode"].append(at)
            if name not in READER and note_of(node, rows):
                out["note"].append(at)
            if name not in READER and isinstance(node, ast.Attribute) and node.attr == "says" \
                    and isinstance(node.value, ast.Name) and node.value.id in runs:
                out["says"].append(at)
            if name not in BUILDERS and isinstance(node, ast.Call) and (
                    isinstance(node.func, ast.Attribute) and node.func.attr == "Ending"
                    or isinstance(node.func, ast.Name) and node.func.id == "Ending"):
                out["builds"].append(at)
            if isinstance(node, ast.FunctionDef) and node.name in ("reasons", "reasons_of"):
                out["reasons"].append(at)
    return out


class OneReader(unittest.TestCase):
    def test_only_runlog_reads_the_stored_record_and_only_the_core_builds_one(self):
        breaches = found()
        for rule, says in (("decode", "decodes a stored record: read it through runlog.why"),
                           ("note", "reads an outputs row's note: read it through runlog.why"),
                           ("says", "reads a run's says: read it through runlog.why"),
                           ("builds", "builds an Ending: build it through an adapter (endingsources)"),
                           ("reasons", "defines a second reader (reasons, reasons_of): runlog.endings_of is the one")):
            with self.subTest(rule):
                self.assertEqual(breaches[rule], [], says)

    def test_the_guard_sees_each_breach(self):
        """The guard itself, on code that breaks each rule: it is not silent because it sees nothing."""
        tree = ast.parse("def f(run: runlog.Run):\n"
                         "    for o in runlog.outputs(run.id):\n"
                         "        o['note']\n"
                         "    x = runlog.get('r')\n"
                         "    x.says, run.says, endings.decode('t'), endings.Ending('k')\n"
                         "    runlog.outputs('r')[0].get('note')\n")
        runs, rows = bound(tree)
        self.assertEqual((runs, rows), ({"run", "x"}, {"o"}))
        nodes = list(ast.walk(tree))
        self.assertEqual(sum(note_of(n, rows) for n in nodes), 2)  # o['note'], and the first row's get
        self.assertEqual(sum(isinstance(n, ast.Attribute) and n.attr == "says" and isinstance(n.value, ast.Name)
                             and n.value.id in runs for n in nodes), 2)


if __name__ == "__main__":
    unittest.main()
