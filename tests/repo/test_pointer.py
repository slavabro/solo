"""This repository's CLAUDE.md points every session at `factory find WORDS` for any fact about the system (#928), and
the command it names exists (cli.BY_NAME). Its subject is the repository's own file, so it lives here; it reads no
settings. Run: python3 -m unittest discover -s tests/repo"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import cli  # noqa: E402


class ThePointer(unittest.TestCase):
    def test_claude_md_points_at_a_command_that_exists(self):
        lines = [line for line in (ROOT / "CLAUDE.md").read_text().splitlines() if "`factory find " in line]
        self.assertTrue(lines, "CLAUDE.md has the line that points at `factory find WORDS`")
        for line in lines:
            with self.subTest(line=line):
                named = re.search(r"`factory (\w+)", line)
                assert named is not None
                self.assertIn(named.group(1), cli.BY_NAME, "the pointer names a command that exists")


if __name__ == "__main__":
    unittest.main()
