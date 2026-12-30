"""Where a discussion opens (sfactory/terminals.py, engine.toml `discuss_in`): every opener passes the same contract,
through a recorded runner; no window is opened and no tool is run.
Run: python3 -m unittest discover -s tests"""

import contextlib
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import hostos, pin, terminals  # noqa: E402

LAUNCHER = Path(__file__).resolve().parents[1] / "home" / "bin" / "factory"
FOLDER = Path("/work/the run's tree")  # a space and a quote: both must reach the shell as they are
ARGV = ["factory", "engine", "flow", "discuss", "run-7"]


class Recorded:
    def __init__(self, code: int = 0):
        self.calls, self.code = [], code

    def __call__(self, argv):
        self.calls.append(argv)
        return self.code, "" if self.code == 0 else "said no"


@contextlib.contextmanager
def tools(found: bool):
    """Every tool an opener looks for is there (or none is), on an OS with a terminal."""
    where = (lambda t: f"/bin/{t}") if found else (lambda t: None)
    with mock.patch.object(hostos, "PLATFORM", "linux"), mock.patch.object(hostos.shutil, "which", where), \
            mock.patch.object(hostos, "find_tool", where):
        yield


class OpenerContractTest(unittest.TestCase):
    def test_every_opener_opens_the_command_in_its_folder(self):
        for where in terminals.OPENERS:
            with self.subTest(where), tools(True):
                run = Recorded()
                self.assertTrue(terminals.open_in(where, FOLDER, ARGV, "Discuss: run-7", run))
                self.assertEqual(len(run.calls), 1)
                line = next(a for a in run.calls[0] if a.startswith("cd "))
                self.assertEqual(shlex.split(line), ["cd", str(FOLDER), "&&", *terminals.UNPINNED, *ARGV])

    def test_the_command_runs_the_persons_own_factory_whatever_pin_its_window_was_left(self):
        """The window is the person's app's: one the engine once started keeps that build's pin after the build is
        retired. Without the line's own answer the launcher refuses it (`holds no factory code`)."""
        with tempfile.TemporaryDirectory(prefix="the run's tree ") as folder:
            stale = {**os.environ, pin.VAR: str(Path(folder) / "a-build-long-retired")}
            refused = subprocess.run([str(LAUNCHER), "--help"], env=stale, capture_output=True, text=True)
            self.assertEqual(refused.returncode, 1, "the pin no longer refuses: this test proves nothing")
            for where in terminals.OPENERS:
                with self.subTest(where):
                    run = Recorded()
                    with tools(True):
                        terminals.open_in(where, Path(folder), [str(LAUNCHER), "--help"], "Discuss: run-7", run)
                    line = next(a for a in run.calls[0] if a.startswith("cd "))
                    done = subprocess.run(["sh", "-c", f"{line} && pwd -P"], env=stale, capture_output=True, text=True)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertIn("usage: factory", done.stdout)
                    self.assertEqual(done.stdout.splitlines()[-1], os.path.realpath(folder))

    def test_an_opener_whose_tool_is_missing_opens_nothing_and_says_so(self):
        for where in terminals.OPENERS:
            with self.subTest(where), tools(False):
                run = Recorded()
                self.assertFalse(terminals.open_in(where, FOLDER, ARGV, "Discuss: run-7", run))
                self.assertEqual(run.calls, [])

    def test_an_opener_whose_command_failed_says_so(self):
        for where in terminals.OPENERS:
            with self.subTest(where), tools(True):
                self.assertFalse(terminals.open_in(where, FOLDER, ARGV, "Discuss: run-7", Recorded(code=1)))


if __name__ == "__main__":
    unittest.main()
