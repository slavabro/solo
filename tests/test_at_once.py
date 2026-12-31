"""A count shared by every process on the machine (`atonce.held`, sfactory/atonce.py): no more than `n` hold a slot,
a third waits, and a slot comes back when its holder ends. Real processes and real locks; pipes order each step, so
nothing sleeps or waits on the clock.
Run: python3 -m unittest discover -s tests -p 'test_at_once.py'"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "factory"
sys.path.insert(0, str(PLUGIN))

from sfactory import atonce, locks, stores  # noqa: E402

# a holder: says it asks, takes one of 2 slots (saying so when it must wait, and behind whom), says it holds, and gives
# it back when told (a line on its stdin)
HOLDER = ("import sys; from sfactory import atonce\n"
          "print('asking', flush=True)\n"
          "with atonce.held('t', 2, sys.argv[1], lambda behind: print('waits', *sorted(behind), flush=True)):\n"
          "    print('held', flush=True)\n"
          "    sys.stdin.readline()\n")


class Held(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = {**os.environ, stores.STATE_VAR: str(self.state), "PYTHONPATH": str(PLUGIN)}

    def holder(self, who: str) -> subprocess.Popen:
        child = subprocess.Popen([sys.executable, "-c", HOLDER, who], env=self.env, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (child.kill(), child.wait(), child.stdin.close(), child.stdout.close()))
        self.assertEqual(child.stdout.readline().strip(), "asking")
        return child

    def free(self, slot: int) -> bool:
        """Whether this process could take the slot now (and gives it straight back)."""
        lock = stores.place(self.state, "at-once") / f"t.{slot}.lock"
        try:
            with locks.held(lock, blocking=False):
                return True
        except BlockingIOError:
            return False

    def both_held(self) -> tuple[subprocess.Popen, subprocess.Popen]:
        """Two holders, the first holding slot 0 before the second asks, so the second holds slot 1."""
        first = self.holder("one")
        self.assertEqual(first.stdout.readline().strip(), "held")
        second = self.holder("two")
        self.assertEqual(second.stdout.readline().strip(), "held")
        self.assertEqual((self.free(0), self.free(1)), (False, False))  # both slots held: a third has none
        return first, second

    def a_third_takes_the_slot_of(self, ending: int) -> None:
        holders = self.both_held()
        third = self.holder("three")
        self.assertEqual(third.stdout.readline().strip(), "waits one two")  # it says whom it waits behind
        holders[ending].stdin.write("\n")
        holders[ending].stdin.flush()
        self.assertEqual(holders[ending].wait(), 0)
        self.assertEqual(third.stdout.readline().strip(), "held")  # it got the slot as its holder ended
        self.assertFalse(self.free(ending))

    def test_two_hold_a_third_waits_and_takes_the_first_slot_given_back(self):
        self.a_third_takes_the_slot_of(0)

    def test_a_waiter_takes_whichever_slot_frees_never_one_slot_alone(self):
        self.a_third_takes_the_slot_of(1)

    def test_a_slot_comes_back_when_its_holder_is_killed(self):
        one = self.holder("one")
        self.assertEqual(one.stdout.readline().strip(), "held")
        self.assertFalse(self.free(0))
        one.kill()
        one.wait()
        self.assertTrue(self.free(0))  # an flock goes with its process

    def test_the_machines_count_is_one_by_default_and_shown_with_the_others(self):
        self.assertEqual(atonce.AtOnce().tests, 1)
        self.assertIn("tests", [c.key for c in atonce.COUNTS])
        self.assertEqual(atonce.parse({"tests": 3}, "engine.toml").tests, 3)


if __name__ == "__main__":
    unittest.main()
