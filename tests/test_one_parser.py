"""One parser class (#928): by the code's syntax tree, no module of `sfactory` or `engine/engine` but `cliparse.py`
builds an `ArgumentParser`, by any name it is imported under, or defines a class on it, so every command's refusal of
a word it does not know is the nearest answer (cliparse.Parser). There is no exception: a second parser fails here,
by file and line.
Run: python3 -m unittest discover -s tests"""

from __future__ import annotations

import ast
import unittest
from collections.abc import Iterator
from pathlib import Path

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)

ROOT = Path(__file__).resolve().parents[1]
TREES = (ROOT / "plugins" / "factory" / "sfactory", ROOT / "engine" / "engine")
THE_ONE = "plugins/factory/sfactory/cliparse.py"


def modules() -> Iterator[tuple[str, ast.Module]]:
    for top in TREES:
        for path in sorted(top.rglob("*.py")):
            if "tests" not in path.parts:
                yield str(path.relative_to(ROOT)), ast.parse(path.read_text(), str(path))


def parsers(tree: ast.Module) -> list[int]:
    """The lines that build an ArgumentParser or define a class on it: through `argparse` under any name it is
    imported as (`argparse.ArgumentParser`, `ap.ArgumentParser`), or the class imported by itself, under any name."""
    modules_as = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.Import)
                  for a in n.names if a.name == "argparse"}
    class_as = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "argparse"
                for a in n.names if a.name == "ArgumentParser"}

    def is_it(node: ast.AST) -> bool:
        return (isinstance(node, ast.Name) and node.id in class_as) or (
            isinstance(node, ast.Attribute) and node.attr == "ArgumentParser" and isinstance(node.value, ast.Name)
            and node.value.id in modules_as)

    found = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and is_it(n.func)]
    found += [n.lineno for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and any(is_it(b) for b in n.bases)]
    return sorted(found)


class OneParser(unittest.TestCase):
    def test_no_module_builds_another_parser(self):
        found = [f"{rel}:{line}" for rel, tree in modules() if rel != THE_ONE for line in parsers(tree)]
        self.assertEqual(found, [], "build cliparse.Parser (plugins/factory/sfactory/cliparse.py), the one parser")
        scanned = {rel for rel, _ in modules()}
        self.assertIn(THE_ONE, scanned, "the scan reads the plugin")
        self.assertIn("engine/engine/cli.py", scanned, "and the engine")
        self.assertTrue(parsers(ast.parse((ROOT / THE_ONE).read_text())), "the one parser is found where it is")

    def test_each_shape_is_found(self):
        samples = {
            "import argparse\np = argparse.ArgumentParser()\n": [2],
            "import argparse as ap\np = ap.ArgumentParser(prog='x')\n": [2],
            "from argparse import ArgumentParser\np = ArgumentParser()\n": [2],
            "from argparse import ArgumentParser as AP\n\np = AP()\n": [3],
            "import argparse\nclass Mine(argparse.ArgumentParser):\n    pass\n": [2],
            "from argparse import ArgumentParser as AP\nclass Mine(AP):\n    pass\n": [2],
            "import argparse\ndef f() -> argparse.ArgumentParser:\n    ...\n": [],  # naming the type builds none
            "from . import cliparse\np = cliparse.Parser()\n": [],
        }
        for source, lines in samples.items():
            with self.subTest(source=source):
                self.assertEqual(parsers(ast.parse(source)), lines)


if __name__ == "__main__":
    unittest.main()
