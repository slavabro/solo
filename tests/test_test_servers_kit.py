"""Every Temporal test server in this repo's tests starts through `factory_runtime.testing` (`local_env`,
`time_skipping_env`), which stops it however its test run ends; a direct SDK start would outlive a killed run. The
engine's dev server starts through `engine/tests/devserver.py`'s `local_env`, the kit's at the engine's pinned CLI: the
kit has no version of its own, so an engine module that takes the kit's `local_env` would run on whatever server
temporal.download calls `default` that day."""

from __future__ import annotations

import ast
import re
import unittest
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECT = re.compile(r"WorkflowEnvironment\s*\.\s*start_(local|time_skipping)\s*\(")
KIT = ROOT / "runtime" / "factory_runtime" / "testing" / "servers.py"  # the one place that may
ENGINE_DEVSERVER = ROOT / "engine" / "tests" / "devserver.py"  # the one engine module that may take the kit's local_env
KIT_MODULES = {"factory_runtime.testing", "factory_runtime.testing.servers"}


def sources(*parts: str) -> list[Path]:
    return [path for part in parts for path in sorted((ROOT / part).rglob("*.py")) if ".venv" not in path.parts]


def kit_local_env(text: str) -> list[int]:
    """The lines where `text` takes the kit's `local_env`: imported from the kit, or called through a name bound to
    the kit's module."""
    tree = ast.parse(text)
    bound = set()  # names this module binds to the kit's modules
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                if node.module in KIT_MODULES and alias.name == "local_env":
                    lines.append(node.lineno)
                elif f"{node.module}.{alias.name}" in KIT_MODULES:
                    bound.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            bound.update(alias.asname for alias in node.names if alias.name in KIT_MODULES and alias.asname)
    lines += [node.lineno for node in ast.walk(tree)
              if isinstance(node, ast.Attribute) and node.attr == "local_env"
              and (isinstance(node.value, ast.Name) and node.value.id in bound
                   or ast.unparse(node.value) in KIT_MODULES)]
    return sorted(lines)


class TestServersKitTest(unittest.TestCase):
    def test_no_test_starts_a_temporal_server_around_the_kit(self):
        found = [f"{path.relative_to(ROOT)}:{text[:m.start()].count(chr(10)) + 1}"
                 for path in sources("runtime", "engine") if path != KIT
                 for text in [path.read_text(errors="replace")] for m in DIRECT.finditer(text)]
        self.assertEqual(found, [], "start it with factory_runtime.testing's local_env / time_skipping_env; "
                                    "in engine/, the dev server with tests.devserver.local_env")

    def test_the_engine_starts_its_dev_server_only_at_its_pin(self):
        found = [f"{path.relative_to(ROOT)}:{line}" for path in sources("engine") if path != ENGINE_DEVSERVER
                 for line in kit_local_env(path.read_text(errors="replace"))]
        self.assertEqual(found, [], "in engine/, start the dev server with tests.devserver.local_env (the engine's "
                                    "pinned CLI), never factory_runtime.testing's local_env (the SDK's moving default)")

    def test_each_way_to_take_the_kits_local_env_is_found_and_the_engines_own_is_not(self):
        cases = {
            "from factory_runtime.testing import local_env": [1],
            "from factory_runtime.testing.servers import local_env as start": [1],
            "from factory_runtime import testing\ntesting.local_env()": [2],
            "from factory_runtime.testing import servers as s\ns.local_env()": [2],
            "import factory_runtime.testing.servers\nfactory_runtime.testing.servers.local_env()": [2],
            "import factory_runtime.testing as t\nt.local_env()": [2],
            "from tests.devserver import local_env\nlocal_env()": [],
            "from tests import devserver\ndevserver.local_env()": [],
            "from factory_runtime.testing import servers\nservers.Stopped": [],
        }
        for text, lines in cases.items():
            with self.subTest(text=text):
                self.assertEqual(kit_local_env(text), lines)


if __name__ == "__main__":
    unittest.main()
