"""The runtime tests' node guard: node runs the live module's browser bindings. Where it is missing the test is
skipped, except in CI, where it must be there (the runtime job runs against the installed package and cannot import the
repo's own tests/isolation.py)."""

import os
import shutil
import unittest


def need_node() -> str:
    """The node to run, or SkipTest where it is missing; an AssertionError in CI, which sets node up."""
    found = shutil.which("node")
    if not found:
        if os.environ.get("CI"):
            raise AssertionError("node is needed in CI: the live module's browser bindings are run by it")
        raise unittest.SkipTest("node is needed to run the live module's browser bindings")
    return found
