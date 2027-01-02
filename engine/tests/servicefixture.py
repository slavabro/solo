"""A module run as a service (engine/tests/test_run_reads.py, `python -m engine.logsetup tests.servicefixture WORD`): it
prints WORD to stdout and a line to stderr, logs a warning, then raises, so each of the format's writers is seen."""

from __future__ import annotations

import logging
import sys

if __name__ == "__main__":
    print(sys.argv[1])
    print("a routine line on stderr", file=sys.stderr)
    logging.getLogger("fixture").warning("a warning it logged")
    raise RuntimeError("the fixture service stopped")
