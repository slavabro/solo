"""Where a run starts (sfactory/starts.py, docs/factory-sdlc.md "Where a run executes: the engine"): every run in the
engine, checked in one function every starter calls, and the one place a run is inserted.
Every repo here is local and synthetic.
Run: python3 -m unittest discover -s tests"""

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(ROOT / "plugins" / "factory"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sfactory import config, runlog, sdlc, starts, targets  # noqa: E402
from sfactory.tasks.store import TaskStore  # noqa: E402
from test_backlog import TASKS_TOML, task  # noqa: E402
from test_flow import git, make_project  # noqa: E402
from test_targets import DEPLOY  # noqa: E402

FLOWS = ROOT / "plugins" / "factory" / "sdlc" / "flows"
SUBJECTS = {"project": "", "task": "7", "environment": "production"}  # one subject of each kind the fixture has
ONE_STEP = {"name": "Decide", "triggers": [{"manual": True}], "steps": [{"id": "approve", "block": "factory:approve"}]}


class StartBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        patch = mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(self.base / "state"),
                                             "FACTORY_TASKS_DB": str(self.base / "tasks.db")})
        patch.start()
        self.addCleanup(patch.stop)

    def project(self, processes: dict | None = None) -> sdlc.Project:
        """A project with a task, environments and a tracker: every shipped flow's blocks have what they need."""
        toml = '[verify]\ncommands = ["true"]\n' + DEPLOY.format(record="github-deployments")
        repo = make_project(self.base, processes or {"decide": ONE_STEP}, toml=toml)
        (repo / ".factory/tasks.toml").write_text(TASKS_TOML)
        git("add", "-A", cwd=repo)
        git("commit", "-qm", "settings", cwd=repo)
        git("push", "-q", "origin", "HEAD:main", cwd=repo)
        project = sdlc.load(config.load(repo))
        TaskStore().apply(project.cfg.project, "memory", [task("7", kind="feature")])
        return project


class EveryShippedFlow(StartBase):
    def test_each_shipped_flow_starts_in_the_engine_and_nowhere_else(self):
        project = self.project()
        shipped = sorted(p.stem for p in FLOWS.glob("*.json"))
        self.assertGreaterEqual(len(shipped), 1)
        for pid in shipped:
            self.assertNotIn("runs_in", json.loads((FLOWS / f"{pid}.json").read_text()), pid)  # no flow chooses one
            triggers = project.processes[pid]["triggers"]
            trigger = next((t for t in triggers if t.get("manual")), triggers[0])  # by hand, where the flow allows it
            kinds = targets.BY_HAND if trigger.get("manual") else ("event",)
            target = targets.trigger_target(trigger).key
            with self.subTest(flow=pid), mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": str(self.base / f"{pid}.db")}):
                self.assertEqual(starts.check(project, pid, target, SUBJECTS[target], kinds), "")
                run = starts.begin(project, pid, target=target, subject=SUBJECTS[target], root=str(project.cfg.root),
                                   who="cli", kinds=kinds)
                self.assertEqual((run.process, run.executor, run.subject),
                                 (pid, runlog.ENGINE_EXECUTOR, SUBJECTS[target]))


class Check(StartBase):
    def test_a_missing_flow_is_refused_by_name_and_nothing_is_inserted(self):
        project = self.project()
        self.assertEqual(starts.check(project, "gone", "project", ""), "no flow `gone`")
        with self.assertRaises(starts.StartRefused) as refused:
            starts.begin(project, "gone", who="cli")
        self.assertEqual(str(refused.exception), "no flow `gone`")
        self.assertEqual(runlog.open_runs(), [])

    def test_the_gone_runs_in_reason_has_one_owner(self):
        self.assertIs(starts.GONE, sdlc.RUNS_IN_GONE)


class OneOwner(unittest.TestCase):
    """Source scans: nothing reads `runs_in`, and a run is inserted only by starts.begin."""

    SOURCES = [*(ROOT / "plugins" / "factory" / "sfactory").rglob("*.py"), *(ROOT / "engine" / "engine").rglob("*.py")]

    def test_nothing_reads_runs_in(self):
        found = [f"{p.relative_to(ROOT)}:{n}" for p in self.SOURCES if p.name != "sdlc.py"  # it refuses a file's one
                 for n, line in enumerate(p.read_text().splitlines(), 1) if re.search(r"""(get\(|\[)["']runs_in""", line)]
        self.assertEqual(found, [])

    def test_a_run_is_inserted_only_by_begin(self):
        call = re.compile(r"\brunlog\.start\(")
        found = [f"{p.relative_to(ROOT)}:{n}" for p in self.SOURCES if p.name not in ("starts.py", "runlog.py")
                 for n, line in enumerate(p.read_text().splitlines(), 1) if call.search(line)]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
