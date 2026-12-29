"""#780: whether a run on a task waits for a person, and on what, is the one reader's (brief.waiting, as
brief.wait_marks), handed to the board by its caller: the board marks a run waiting by that answer alone, at a human
step or at an agent's question, and works out no wait of its own from a step's kind. Every face reads the mark: the
board's data (`board_json`), `factory task show` and `factory task board`.
Run: python3 -m unittest tests.test_board_waits"""

from __future__ import annotations

import contextlib
import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import bindings as bindings_mod, board, brief, runlog  # noqa: E402
from sfactory.tasks import cli as tasks_cli, settings as ts  # noqa: E402
from sfactory.tasks.model import Task  # noqa: E402

SETTINGS = ts.parse('[tracker]\nkind = "memory"\nboard = "waits"\n[[kinds]]\nid = "feature"\ndepartment = "engineering"\n',
                    "tasks.toml")
FLOW = board.FlowInfo("deliver", "Deliver", "engineering", (("Design", ("design", "approve")), ("Build", ("build",))),
                      {"design": "agent", "approve": "human", "build": "agent"})
QUESTION = "Which table is the source:\norders or orders_v2?"


@contextlib.contextmanager
def runs_db():
    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": f"{tmp}/state"}):
        yield


class TheBoardMarksWaitsByTheReader(unittest.TestCase):
    NOW = dt.datetime(2026, 12, 5, tzinfo=dt.timezone.utc)

    def make(self, runs: list, waits: dict[str, str]) -> board.Board:
        tasks = [Task(key=k, title=f"Task {k}", kind="feature", status="in_progress", updated="2026-12-01T00:00:00Z")
                 for k in ("1", "2", "3")]
        return board.build("o/r", SETTINGS, tasks, [], None, runs, {FLOW.id: FLOW}, bindings_mod.Bindings(), FLOW.id,
                           board.Filters(), {}, waits=waits, now=self.NOW)

    def at(self, key: str, step: str) -> runlog.Run:
        r = runlog.start("o/r", "/x", FLOW.id, target="task", subject=key, executor="engine")
        runlog.begin(r.id, step)
        got = runlog.get(r.id)
        assert got is not None
        return got

    def test_a_run_waits_only_when_the_reader_says_so_with_what_it_asks(self):
        with runs_db():
            asking, working, human = self.at("1", "build"), self.at("2", "build"), self.at("3", "approve")
            items = [{"run": asking.id, "question": QUESTION}, {"run": working.id, "question": "Stop it?", "working": True},
                     {"run": human.id, "unread": "its checkout is removed"}]
            b = self.make([asking, working, human], brief.wait_marks(items))
        self.assertEqual({c.task.key: (c.waits, c.run.asks if c.run else None) for c in b.cards},
                         {"1": (True, QUESTION),  # an agent step blocked on a question
                          "2": (False, ""),  # its session works on (overdue): it holds its place, as running
                          "3": (False, "")})  # a human step the reader could not read: not taken for a wait
        self.assertEqual((b.counts["waits"], b.counts["in_flow"]), (1, 3))
        data = {t["key"]: t for t in board.board_json(b)["tasks"]}
        self.assertEqual((data["1"]["waits_for_you"], data["1"]["run"]["asks"], data["1"]["runs"][0]["asks"]),
                         (True, QUESTION, QUESTION))
        self.assertEqual((data["2"]["waits_for_you"], data["2"]["run"]["asks"]), (False, ""))

    def test_a_human_step_waits_by_the_reader_not_by_its_kind(self):
        with runs_db():
            human = self.at("3", "approve")
            self.assertFalse(self.make([human], {}).card("3").waits)  # no answer from the reader: no wait
            card = self.make([human], brief.wait_marks([{"run": human.id, "question": ""}])).card("3")
        self.assertEqual((card.waits, card.run.asks if card.run else None), (True, ""))

    def test_the_terminal_says_it_waits_at_the_step_with_the_question_on_one_line(self):
        with runs_db():
            asking, human = self.at("1", "build"), self.at("3", "approve")
            b = self.make([asking, human], {asking.id: QUESTION, human.id: ""})
        one_line = "Which table is the source: orders or orders_v2?"
        shown = tasks_cli.render_task(b.card("1"), b, [])
        self.assertIn(f"Deliver · Build · waits for you at build: {one_line} · ", shown)
        self.assertIn("◆ waits for you at approve", tasks_cli.card_line(b.card("3"), b))
        with mock.patch.dict(os.environ, {"COLUMNS": "200"}):  # room enough: the question whole (#820 cuts it to fit)
            self.assertIn(f"◆ waits for you at build: {one_line}", tasks_cli.card_line(b.card("1"), b))
        self.assertNotIn("\n", tasks_cli.card_line(b.card("1"), b))


if __name__ == "__main__":
    unittest.main()
