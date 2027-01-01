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
