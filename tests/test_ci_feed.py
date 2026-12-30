"""The factory's copy of a project's CI (sfactory/ci/store.py), the feed's read that keeps it (ci/feed.py) and the
port that answers a face from it (ci/held.py): a face that reads the copy asks the CI system nothing, and the feed
asks only what the state it holds says is behind."""

from __future__ import annotations

import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

from test_ci import NOW, FakeProvider, job, pipe, settings  # noqa: E402

from sfactory import engine as install  # noqa: E402
from sfactory.ci import control, feed, held  # noqa: E402
from sfactory.ci.model import State  # noqa: E402
from sfactory.ci.providers import ProviderError  # noqa: E402
from sfactory.ci.store import CiStore  # noqa: E402

NAME = "acme/App"
HOUR = 3600.0
READS = ("pipelines", "pipeline", "pipelines_where", "jobs", "attempts", "runners", "live", "health", "configured")


class Asked(FakeProvider):
    """The stand-in CI system, recording each read of what goes on it is asked (READS), by name."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.asked: list[str] = []
        self.down = False  # every read of its runs is refused

    def jobs(self, p):  # by the run and its attempt: a re-run keeps its run's id
        self.asked.append("jobs")
        return next(x.jobs for x in self._pipelines if x.id == p.id and x.attempt == p.attempt)

    def pipelines(self, since):
        self.asked.append("pipelines")
        if self.down:
            raise ProviderError("gh: no answer")
        return super().pipelines(since)


for _name in set(READS) - {"jobs", "pipelines"}:
    def _counted(self, *a, _name=_name, **kw):
        self.asked.append(_name)
        return getattr(FakeProvider, _name)(self, *a, **kw)
    setattr(Asked, _name, _counted)


def ran(pid: str, ago: float, state: State = State.PASSED, **kw):
    done = state.finished
    return pipe(pid, state, [job("Tests", state, created=NOW - ago, started=NOW - ago + 2,
                                 finished=NOW - ago + 42 if done else None)], created=NOW - ago, **kw)


class CopyCase(unittest.TestCase):
    """Its own state folder, a fixed project, and no forge (the tip is what the test says)."""

    def setUp(self):
        os.environ["FACTORY_ENGINE_STATE"] = tempfile.mkdtemp()
        self.addCleanup(os.environ.__setitem__, "FACTORY_ENGINE_STATE", isolation.STATE)
        self.proj = control.Project(Path("."), NAME, settings(), "main")
        self.tips: list[str] = []
        self.tip = ("5d1e0c2" + "0" * 33, "passed", "")

        def tip_of(root, branch, provider):
            self.tips.append(branch)
            return self.tip
        for target, name, value in ((control, "project", lambda root: self.proj), (control, "tip_of", tip_of),
                                    (feed.gitfacts, "commit", lambda root, rev: self.tip[0])):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.store = CiStore()

    def system(self, *runs) -> Asked:
        return Asked(settings(), {"pool": True, "hosted": True}, list(runs))

    def read(self, system: Asked, at: float = NOW, **kw) -> feed.Said:
        system.asked.clear()
        return feed.read(Path("."), kw.pop("full", False), HOUR, now=at, provider=system, **kw)


class StoreTest(CopyCase):
    def test_a_write_that_changes_nothing_writes_nothing(self):
        runs = [ran("a", 500), ran("b", 900, State.RUNNING)]
        self.assertEqual(self.store.keep_runs(NAME, runs), 2)
        self.assertEqual(self.store.keep_runs(NAME, runs), 0)  # as held: no row written, so no one is told
        self.assertEqual(self.store.keep_runs(NAME, [replace(runs[1], state=State.PASSED)]), 1)
        self.assertEqual([p.id for p in self.store.runs(NAME)], ["a", "b"])  # newest first
        self.assertEqual(self.store.runs(NAME, unfinished=True), [])
        self.assertEqual(self.store.jobs(NAME, runs)[0], runs[0].jobs)  # its jobs came with it, whole

    def test_a_full_read_drops_what_the_ci_system_no_longer_lists_and_what_left_the_window(self):
        old, deleted, kept = ran("old", 900), ran("deleted", 300), ran("kept", 200)
        self.store.keep_runs(NAME, [old, deleted, kept])
        self.store.keep_runs(NAME, [replace(kept, jobs=None)], whole_since=NOW - 600)
        self.assertEqual([p.id for p in self.store.runs(NAME)], ["kept"])
        self.assertEqual([jobs is not None for jobs in self.store.jobs(NAME, [old, deleted, kept])],
                         [False, True, True])  # the window's are held by their run; what left it went with it


class FeedReadTest(CopyCase):
    def test_the_first_read_is_a_full_one_and_a_face_then_asks_the_ci_system_nothing(self):
        window = install.shared().retention_days * 86400
        system = self.system(ran("past", window + 900), ran("week", 3 * 86400), ran("today", 600),
                             ran("going", 60, State.RUNNING))
        said = self.read(system)
        self.assertTrue(said.ok, said.message)
        self.assertEqual([p.id for p in self.store.runs(NAME)], ["going", "today", "week"])  # the window, whole
        self.assertTrue(self.store.feed(NAME).kept(NOW + HOUR - 1))
        system.asked.clear()
        self.tips.clear()
        with mock.patch.object(control, "for_project", lambda root, s: system):
            snap = control.snapshot(Path("."), now=NOW, held=True)
            _, view = control.pipeline(Path("."), "today", now=NOW, held=True)
        self.assertEqual([p.id for p in snap.pipelines], ["going", "today"])
        self.assertEqual((snap.tip, snap.tip_ci), (self.tip[0], "passed"))
        self.assertEqual(snap.views["going"].pipeline.jobs[0].state, State.RUNNING)
        assert view is not None
        self.assertEqual(view.pipeline.jobs[0].name, "Tests")
        self.assertEqual((system.asked, self.tips), ([], []))  # every read was the copy's

    def test_at_rest_a_read_asks_one_call_and_a_run_that_starts_brings_the_whole_picture(self):
        system = self.system(ran("a", 600))
        self.read(system)
        self.assertEqual(self.read(system, NOW + 60).changed, 0)
        self.assertEqual(system.asked, ["pipelines_where"])  # nothing goes on: one call says so
        self.assertEqual(self.tips, ["main"])  # the tip is as held: not asked again
        system._pipelines.append(ran("b", -90, State.RUNNING))
        self.assertEqual(self.read(system, NOW + 120).changed, 1)
        self.assertIn("pipelines", system.asked)
        self.assertEqual([p.id for p in self.store.runs(NAME, unfinished=True)], ["b"])
        self.read(system, NOW + 180)
        self.assertIn("pipelines", system.asked)  # a run is going: its picture is asked at every read

    def test_a_project_the_tick_reads_is_not_listed_twice_unless_an_event_says_so(self):
        system = self.system(ran("a", 600), ran("b", 60, State.RUNNING))
        self.read(system)
        control.tick(Path("."), system, NOW + 30)  # the tick asks the CI system and keeps what it read
        self.read(system, NOW + 60)
        self.assertNotIn("pipelines", system.asked)
        self.read(system, NOW + 61, pushed=True)
        self.assertIn("pipelines", system.asked)
        self.read(system, NOW + 120)  # no tick since: the feed asks
        self.assertIn("pipelines", system.asked)

    def test_the_tip_is_asked_again_when_its_runs_change_or_the_branch_moves(self):
        system = self.system(replace(ran("a", 60, State.RUNNING), commit=self.tip[0]))
        self.read(system)
        self.read(system, NOW + 60)
        self.assertEqual(self.tips, ["main"])
        system._pipelines[0] = replace(ran("a", 60), commit=self.tip[0])  # its run ended
        self.read(system, NOW + 120)
        self.assertEqual(self.tips, ["main", "main"])
        self.tip = ("9a9a9a9" + "0" * 33, "none", "")  # the branch moved
        self.read(system, NOW + 180)
        self.assertEqual(self.tips, ["main"] * 3)
        self.assertEqual(held.Held(system, NAME).tip(), self.tip)

    def test_a_cold_copy_fills_a_round_a_read_and_a_view_never_asks_for_it(self):
        runs = [replace(ran(f"h{i}", (i + 2) * 86400), jobs=()) for i in range(7)]
        system = self.system(*runs)
        with mock.patch.object(control.atonce, "machine", return_value=control.atonce.AtOnce(remote=3)):
            said = self.read(system)
            self.assertEqual(system.asked.count("jobs"), 3)  # one round, the newest first
            self.assertIn("4 finished runs still to read", said.message)
            system.asked.clear()
            got = control.held_jobs(NAME, held.Held(system, NAME), runs, NOW - 30 * 86400)
            self.assertEqual([g.jobs is not None for g in got], [True] * 3 + [False] * 4)
            self.assertEqual(system.asked, [])  # a face waits for the feed: it asks nothing of the runs not read
            self.assertIn("1 finished run still to read", self.read(system, NOW + 60).message)
            self.assertEqual(system.asked.count("jobs"), 3)
            self.assertNotIn("still to read", self.read(system, NOW + 120).message)

    def test_a_read_the_ci_system_refuses_leaves_the_copy_and_says_why(self):
        system = self.system(ran("a", 600), ran("b", 60, State.RUNNING))
        self.read(system)
        system.down = True
        said = self.read(system, NOW + 60)
        self.assertEqual((said.ok, said.message), (False, "gh: no answer"))
        self.assertEqual([p.id for p in self.store.runs(NAME)], ["b", "a"])
        self.assertIn("gh: no answer", held.Held(system, NAME).behind())
        system.down = False
        self.read(system, NOW + 120)
        self.assertEqual(held.Held(system, NAME).behind(), "")


class ReaderTest(CopyCase):
    def test_a_face_reads_the_copy_only_while_a_feed_keeps_it(self):
        system = self.system(ran("a", 600))
        with mock.patch.object(control, "for_project", lambda root, s: system):
            self.assertIs(control.reader(self.proj, NOW), system)  # no feed has read: the CI system itself
            self.read(system)
            self.assertIsInstance(control.reader(self.proj, NOW + HOUR - 1), held.Held)
            self.assertIs(control.reader(self.proj, NOW + HOUR), system)  # no read for a whole interval: not kept
            self.assertIsInstance(control.reader(self.proj, NOW + HOUR, held=True), held.Held)  # the engine's faces
            local = replace(self.proj, name="local/app")  # a local checkout: no forge, no feed, never the copy
            self.assertIs(control.reader(local, NOW, held=True), system)

    def test_a_run_the_copy_does_not_hold_is_asked_once(self):
        system = self.system(ran("a", 600))
        self.read(system)
        system._pipelines.append(ran("new", 5))
        system.asked.clear()
        face = held.Held(system, NAME)
        found = face.pipeline("new")
        assert found is not None
        self.assertEqual(face.jobs(found)[0].name, "Tests")
        self.assertEqual(face.jobs(found)[0].name, "Tests")
        self.assertEqual(system.asked, ["pipeline", "jobs"])  # its jobs are held from the first ask


if __name__ == "__main__":
    unittest.main()
