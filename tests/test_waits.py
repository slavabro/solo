"""A run that waits for a person (docs/factory-sdlc.md, "Where a run executes: the engine"): the wait is recorded
when the run reaches the decision, by the one writer (flow.wait_for_person), and read by the one reader every face
uses (brief.waiting), so `factory inbox` lists it with the engine's command that answers it.
Every repo here is local and synthetic; the brief's agent pass is never run.
Run: python3 -m unittest discover -s tests"""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(ROOT / "plugins" / "factory"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sfactory import brief, config, flow, runlog  # noqa: E402
from test_flow import make_project  # noqa: E402

SHIP = {
    "name": "Ship", "description": "Build, then a person decides.", "triggers": [{"manual": True}],
    "steps": [
        {"id": "build", "block": "repo:build", "stage": "Build"},
        {"id": "approve", "block": "factory:approve", "exits": {"changes": "build", "rejected": "end"}},
    ],
}


class WaitBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        env = mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(self.base / "state"),  # its runs and their places
                                           "PATH": f"{ROOT / 'home/bin'}:{os.environ['PATH']}"})
        env.start()
        self.addCleanup(env.stop)
        self.repo = make_project(self.base, {"ship": SHIP}, '[verify]\ncommands = ["true"]\n')
        self.cfg = config.load(self.repo)

    def tearDown(self):
        self.tmp.cleanup()

    @contextlib.contextmanager
    def merged(self):
        with flow.at_ref(self.repo, config.Revision("origin/main", "")) as project:
            yield project

    def at_the_build_end(self) -> runlog.Run:
        run = runlog.start(self.cfg.project, str(self.repo), "ship")
        runlog.begin(run.id, "build")
        runlog.end(run.id, "ok")
        return runlog.get(run.id)

    def at_the_decision(self) -> str:
        """A run's agent step done and the engine's wait recorded at the decision (`wait_for_person`)."""
        run = self.at_the_build_end()
        with self.merged() as p:
            self.assertEqual(flow.advance(p, run)["step"]["id"], "approve")
            flow.wait_for_person(run.id, "approve", p)
        return run.id


class WaitIsListed(WaitBase):
    def test_a_run_at_a_decision_is_in_the_inbox_with_the_engine_s_answer(self):
        """#365: a run waited 50 minutes at "Approve the merge" and no face listed it."""
        rid = self.at_the_decision()
        found = [i for i in brief.waiting() if i["run"] == rid]
        self.assertEqual([(i["step"], i["executor"]) for i in found], [("approve", runlog.ENGINE_EXECUTOR)])
        self.assertEqual(found[0]["answer"], f"factory engine flow answer {rid} approve OUTCOME")
        with self.merged() as p:
            flow.answer(p, rid, "approve", "changes", who="pat", person=True)
            self.assertEqual(flow.advance(p, runlog.get(rid))["step"]["id"], "build")  # where the answer sends it
        run = runlog.get(rid)
        self.assertEqual([(s.step, s.result) for s in run.steps], [("build", "ok"), ("approve", "changes")])
        self.assertEqual([i for i in brief.waiting() if i["run"] == rid], [])


def steps_table() -> list[tuple]:
    """Every row of the run log's steps, as stored: what a read must leave as it was."""
    con = runlog.connect()
    try:
        return con.execute("SELECT * FROM steps ORDER BY run, seq").fetchall()
    finally:
        con.close()


class OneWriter(WaitBase):
    """flow.wait_for_person records the wait; `advance` alone never does."""

    def test_advance_alone_writes_no_wait(self):
        run = self.at_the_build_end()
        with self.merged() as p:
            nxt = flow.advance(p, run)
        self.assertEqual((nxt["step"]["id"], nxt["how"], nxt["open"]), ("approve", "ask", False))
        self.assertIsNone(runlog.get(run.id).open_step)
        self.assertIsNone(brief.load(run.id, "approve"))

    def test_the_wait_opens_the_decision_and_keeps_its_brief_once(self):
        run = self.at_the_build_end()
        with self.merged() as p:
            flow.wait_for_person(run.id, "approve", p)
            opened = runlog.get(run.id).open_step
            self.assertEqual((opened.step, opened.attempt), ("approve", 1))
            kept = brief.load(run.id, "approve")
            self.assertEqual((kept["step"], kept["executor"]), ("approve", runlog.ENGINE_EXECUTOR))
            before = steps_table()
            flow.wait_for_person(run.id, "approve", p)  # asked again (the engine's retry): nothing more is opened
        self.assertEqual(steps_table(), before)

    def test_with_no_flow_the_step_still_opens_without_a_brief(self):
        run = self.at_the_build_end()
        said = flow.wait_for_person(run.id, "approve")
        self.assertTrue(said.startswith("no brief"), said)
        self.assertEqual(runlog.get(run.id).open_step.step, "approve")
        self.assertIsNone(brief.load(run.id, "approve"))

    def test_a_brief_that_fails_never_stops_the_wait(self):
        run = self.at_the_build_end()
        with flow.at_ref(self.repo, config.Revision("origin/main", "")) as p, \
                mock.patch.object(brief, "build", side_effect=RuntimeError("the diff can't be read")):
            said = flow.wait_for_person(run.id, "approve", p)
        self.assertEqual(said, "no brief: the diff can't be read")
        self.assertEqual(runlog.get(run.id).open_step.step, "approve")


class Reader(WaitBase):
    """brief.waiting: the one reader. It reads only, and a run it cannot read is listed as unknown, with why: never
    hidden, and never taken for one that waits."""

    def listed(self) -> list[str]:
        return [i["run"] for i in brief.waiting()]

    def test_an_unreadable_run_is_listed_unknown_with_why_and_hides_no_other_and_a_read_writes_nothing(self):
        rid = self.at_the_decision()
        brief.path_for(rid, "approve").unlink()  # no kept brief: the reader opens the run's own checkout
        broken = runlog.start("local/gone", str(self.base / "not-a-repo"), "ship")  # its checkout is not a repo
        (self.base / "not-a-repo").mkdir()
        runlog.begin(broken.id, "approve")
        lost = runlog.start("local/lost", str(self.base / "removed"), "ship")  # its checkout is gone
        runlog.begin(lost.id, "approve")
        before = steps_table()

        def unread(items: list[dict]) -> dict[str, str]:
            return {i["run"]: i["unread"] for i in items if i.get("unread")}

        items = brief.waiting()
        self.assertEqual([i["run"] for i in items], [rid, broken.id, lost.id])
        self.assertEqual(sorted(unread(items)), sorted([broken.id, lost.id]))
        self.assertIn("removed", unread(items)[lost.id])  # says why: its checkout is gone
        self.assertEqual({i["step"] for i in items}, {"approve"})  # where it stands, as far as the run log knows
        self.assertEqual(brief.waiting_runs(), {rid})  # only a read wait is a wait: an unknown one holds its place
        none = brief.waiting(resolve=lambda run: None)  # a face that hosts none of them: each falls back to its own
        self.assertEqual([i["run"] for i in none], [rid, broken.id, lost.id])

        def refuse(run: runlog.Run):
            if run.id == rid:
                raise RuntimeError("unreadable")
            return None
        said = unread(brief.waiting(resolve=refuse))
        self.assertIn("unreadable", said[rid])  # the one that raised is listed with why, the others still tried
        self.assertEqual(sorted(said), sorted([rid, broken.id, lost.id]))
        self.assertEqual(steps_table(), before)

    def test_an_unreadable_run_says_so_in_the_inbox_and_offers_no_answer(self):
        lost = runlog.start("local/lost", str(self.base / "removed"), "ship")
        runlog.begin(lost.id, "approve")
        out = io.StringIO()
        from sfactory import cli
        with contextlib.redirect_stdout(out):
            cli.show_inbox(False)
        self.assertIn(lost.id, out.getvalue())
        self.assertIn("unknown", out.getvalue())
        self.assertNotIn("answer", out.getvalue())

    def test_only_an_open_decision_is_listed_in_every_state_of_a_run(self):
        rid = runlog.start(self.cfg.project, str(self.repo), "ship").id
        self.assertEqual(self.listed(), [])  # between steps: not started on any
        runlog.begin(rid, "build")
        self.assertEqual(self.listed(), [])  # an agent step open
        before = steps_table()
        self.assertEqual(self.listed(), [])
        self.assertEqual(steps_table(), before)
        runlog.end(rid, "ok")
        self.assertEqual(self.listed(), [])  # between steps, before the run reaches the decision
        with self.merged() as p:
            flow.wait_for_person(rid, "approve", p)
            self.assertEqual(self.listed(), [rid])  # the decision is open
            flow.answer(p, rid, "approve", "rejected", who="pat", person=True)
            flow.advance(p, runlog.get(rid))
        self.assertIsNotNone(runlog.get(rid).ended)
        self.assertEqual(self.listed(), [])  # ended


if __name__ == "__main__":
    unittest.main()
