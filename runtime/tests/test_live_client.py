"""The live module's browser bindings pass the client conformance (factory_runtime/live/testing/client_conformance.js),
run by node on regions.js and on react.js. The files are found through the installed package, so this also proves
they ship as package data."""

import subprocess
import sys
import unittest
from pathlib import Path
from importlib import resources

from tests.node import need_node

LIMIT = 60  # the test's own bound on node's run: a hung script fails the test, it never decides an outcome


class ClientConformanceTest(unittest.TestCase):
    def run_binding(self, binding: str) -> None:
        node = need_node()
        testing = resources.files("factory_runtime.live.testing")
        for name in ("client.js", "regions.js", "react.js"):
            self.assertTrue(resources.files("factory_runtime.live.bindings.web").joinpath(name).is_file(), name)
        with resources.as_file(testing.joinpath("client_conformance.js")) as script:
            done = subprocess.run([node, str(script), binding], capture_output=True, text=True, timeout=LIMIT)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("FAIL", done.stdout)

    def test_the_regions_binding(self):
        self.run_binding("regions")

    def test_the_react_binding(self):
        self.run_binding("react")


class FolderTest(unittest.TestCase):
    """A product's bundler aliases the folder the runtime installed the bindings in: the files there are the ones it
    ships (no copy of a product's own), printed by `python -m factory_runtime.live.bindings.web`."""

    def test_the_printed_folder_holds_the_shipped_bindings(self):
        from factory_runtime.live.bindings import web
        done = subprocess.run([sys.executable, "-m", "factory_runtime.live.bindings.web"], capture_output=True,
                              text=True, timeout=LIMIT)
        self.assertEqual(done.returncode, 0, done.stderr)
        printed = Path(done.stdout.strip())
        self.assertEqual(printed, web.folder())
        for name in ("client.js", "react.js"):
            self.assertEqual((printed / name).read_text(), web.source(name))


if __name__ == "__main__":
    unittest.main()
