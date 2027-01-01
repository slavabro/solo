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
