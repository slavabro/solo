"""#780: a run whose agent step stopped to ask a person a question waits for them, and every face says so from the one
reader (brief.waiting, over flow.waiting): the inbox on the engine's read, `factory engine inbox`, the Desk and the
API; the task in `factory task show`, the Desk's task page and board, and the API's board and task reads. Answered,
the question leaves the inbox and every face shows the run running. The wait is opened by the engine's own activity
(flow_wait, as a blocked agent step opens it); no Temporal server is needed for what is read here."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import html
import io
import json
import os
import re
import unittest
from unittest import mock

from engine import ops, tokens
from engine.activities import flows as flow_acts
from engine.cli import cmd_inbox
from engine.factory import agentsession, install, runlog, supportsettings, tasks_model, tasks_store
from engine.factory import config as factory_config
from engine.factory import flow as factory_flow
from engine.factory import starts as factory_starts
from engine.models import FlowRef, FlowStepInput
from engine.settings import EngineSettings
from sfactory.tasks import cli as tasks_cli
from tests.repo_fixture import git
from tests.test_desk import Isolated, Served
from tests.test_flow_engine import as_workflow, make_flow_repo

PROJECT = "local/demo"
KEY = "T-1"
QUESTION = "Orders & refunds:\nwhich table is the source?"  # an agent's question may run over lines
LINE = "Orders & refunds: which table is the source?"  # what a terminal prints of it: one line
TASKS = ('[tracker]\nkind = "memory"\nboard = "waits"\n[buckets]\norder = ["Now"]\n'
         '[[kinds]]\nid = "feature"\ndepartment = "engineering"\n')


class AnAgentsQuestionWaitsOnEveryFace(unittest.TestCase, Isolated, Served):
    def setUp(self):
        self.base = self.isolate(self).resolve()
        self.repo = make_flow_repo(self.base)
        (self.repo / ".factory/tasks.toml").write_text(TASKS)
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "tasks", cwd=self.repo)
        git("push", "-q", "origin", "main", cwd=self.repo)
        install.SETTINGS.write_text(f'repos = ["{self.repo}"]\ntime_zone = "UTC"\nunattended = false\n')
        for patch in (mock.patch.object(flow_acts, "report_current"),  # a report is not what is proven here
                      mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(self.base / "state"),
                                                   "FACTORY_RUNS_DB": str(self.base / "runs.db"),
                                                   "FACTORY_TASKS_DB": str(self.base / "tasks.db")})):
            patch.start()
            self.addCleanup(patch.stop)
        self.settings = EngineSettings(repos=(str(self.repo),), time_zone="UTC")
        tasks_store.TaskStore().apply(PROJECT, "memory", [tasks_model.Task(
            key=KEY, title="Task 1", kind="feature", status="in_progress", updated="2026-12-01T00:00:00Z")])
        self.ref = FlowRef(repo=str(self.repo), project_id=PROJECT, process="demo")
        with flow_acts.merged(self.ref) as project:
            self.run_id = factory_starts.begin(project, "demo", target="task", subject=KEY,
                                               root=str(self.repo), who="cli").id
        runlog.begin(self.run_id, "plan")  # its agent step: it works, then stops to ask
        self.serve(self, self.settings)
        self.sign_in()
        self.token = tokens.make(self.settings, "laptop", "read", "person")

    def ask(self) -> None:
        """The agent step returned blocked with its question: the engine opens the wait as it does (flow_wait)."""
        acts = flow_acts.FlowActivities(None, self.settings)  # type: ignore[arg-type]
        done = asyncio.run(as_workflow("").run(acts.flow_wait, FlowStepInput(
            ref=self.ref, run_id=self.run_id, step="plan", note=QUESTION)))
        self.assertTrue(done.ok, done)  # the wait opened (WaitFacts)
        self.assertEqual(agentsession.asked(self.run_id, "plan"), QUESTION)

    def answer(self) -> None:
        with flow_acts.merged(self.ref, self.run_id) as project:
            factory_flow.answer(project, self.run_id, "plan", factory_flow.ANSWERED, who="cli", person=True,
                                note="the orders table")
        self.desk.readings.changed()  # answering a decision, as the Desk's own answer does: it leaves the page at once

    def api(self, path: str) -> object:
        status, _, text = self.get(path, cookie="", headers={"Authorization": f"Bearer {self.token}"})
        self.assertEqual(status, 200, text)
        return json.loads(text)["data"]

    def engine_inbox(self) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(asyncio.run(cmd_inbox(None, self.settings, argparse.Namespace())), 0)  # type: ignore[arg-type]
        return out.getvalue()

    def task_show(self, *more: str) -> str:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tasks_cli.main(["show", KEY, *more], factory_config.load(self.repo))
        self.assertEqual(code, 0, err.getvalue())
        return out.getvalue()

    def runs_table(self, page: str) -> str:
        """The task page's table of runs: after its run note."""
        found = re.search(r"<table.*?</table>", page.split('class="runnow"', 1)[-1], re.S)
        self.assertIsNotNone(found, page[-2000:])
        return found.group() if found else ""

    def card(self, page: str) -> str:
        found = re.search(rf'<article class="tcard[^"]*"[^>]*>(?:(?!</article>).)*?{re.escape(KEY)}.*?</article>', page,
                          re.S)
        self.assertIsNotNone(found, page[-2000:])
        return found.group() if found else ""

    def test_the_inbox_lists_the_question_on_every_face_until_it_is_answered(self):
        self.ask()
        asked = html.escape(QUESTION)
        [item] = [i for i in ops.inbox(self.settings) if i["run"] == self.run_id]
        self.assertEqual((item["step"], item["question"], item["case"]["headline"]), ("plan", QUESTION, QUESTION))
        lines = self.engine_inbox().splitlines()
        self.assertTrue(any(line.endswith(f"asks: {LINE}") for line in lines), lines)  # the question, on one line
        self.assertIn(f"  factory brief {self.run_id}", lines)  # where to read it first
        self.assertIn(f"  factory engine flow answer {self.run_id} plan answered --note 'your answer'", lines)
        self.assertIn(asked, self.get("/inbox")[2])
        [listed] = [i for i in self.api("/api/v1/decisions") if i["run"] == self.run_id]  # type: ignore[union-attr]
        self.assertEqual(listed["question"], QUESTION)

        self.answer()
        self.assertEqual([i for i in ops.inbox(self.settings) if i["run"] == self.run_id], [])
        self.assertEqual(self.engine_inbox().strip(), "nothing waits for you")
        self.assertNotIn(asked, self.get("/inbox")[2])
        self.assertEqual([i for i in self.api("/api/v1/decisions") if i["run"] == self.run_id], [])  # type: ignore[union-attr]

    def test_a_question_answered_continue_or_stop_lists_its_choices_and_a_command_to_copy(self):
        """Past a bound it was given (failed again, over budget, overdue) the asked step takes continue or stop: the
        choices are listed beside the question, and the command takes one of them, as a human step's does."""
        self.ask()
        [item] = [i for i in ops.inbox(self.settings) if i["run"] == self.run_id]
        bounded = {**item, "outcomes": [factory_flow.CONTINUE, factory_flow.STOP]}
        with mock.patch.object(ops, "inbox", return_value=[bounded]):
            lines = self.engine_inbox().splitlines()
        self.assertTrue(any(line.endswith(f"asks: {LINE} — continue / stop") for line in lines), lines)
        self.assertIn(f"  factory brief {self.run_id}", lines)
        self.assertIn(f"  factory engine flow answer {self.run_id} plan OUTCOME", lines)

    def test_the_task_shows_its_run_waiting_on_the_question_on_every_face_and_running_once_answered(self):
        self.ask()
        asked = html.escape(QUESTION)
        self.assertIn(f"waits for you at plan: {LINE}", self.task_show())
        shown = json.loads(self.task_show("--json"))
        self.assertEqual((shown["waits_for_you"], shown["run"]["waits_for_you"], shown["run"]["asks"]),
                         (True, True, QUESTION))
        card = self.card(self.get(f"/backlog?project={PROJECT}")[2])
        self.assertIn("Waits for you at plan", card)
        self.assertIn(f'<span class="pclamp" title="{asked}">{asked}</span>', card)  # two lines at most, whole on hover
        page = self.get(f"/backlog?project={PROJECT}&task={KEY}")[2]
        self.assertIn(f"<q>{asked}</q>. ", page.split('class="runnow"', 1)[-1].split("</p>", 1)[0])  # it says it first
        table = self.runs_table(page)
        self.assertIn(">State<", table)
        self.assertIn(f"<span>Waits for you</span></span>: {asked}</td>", table)  # the words, then the question
        board = self.api(f"/api/v1/projects/{PROJECT}/backlog")
        [task] = [t for t in board["tasks"] if t["key"] == KEY]  # type: ignore[index]
        self.assertEqual((task["waits_for_you"], task["run"]["asks"]), (True, QUESTION))
        self.assertEqual(board["counts"]["waits"], 1)  # type: ignore[index]
        one = self.api(f"/api/v1/projects/{PROJECT}/tasks/{KEY}")
        self.assertEqual((one["waits_for_you"], one["run"]["asks"]), (True, QUESTION))  # type: ignore[index]

        self.answer()
        self.assertIn("· running ·", self.task_show())
        self.assertNotIn(LINE, self.task_show())
        shown = json.loads(self.task_show("--json"))
        self.assertEqual((shown["waits_for_you"], shown["run"]["asks"]), (False, ""))
        card = self.card(self.get(f"/backlog?project={PROJECT}")[2])
        self.assertNotIn("Waits for you", card)
        self.assertNotIn(asked, card)
        page = self.get(f"/backlog?project={PROJECT}&task={KEY}")[2]
        self.assertNotIn(asked, self.runs_table(page))
        self.assertNotIn("Answer it in the inbox", page)
        board = self.api(f"/api/v1/projects/{PROJECT}/backlog")
        [task] = [t for t in board["tasks"] if t["key"] == KEY]  # type: ignore[index]
        self.assertEqual((task["waits_for_you"], task["run"]["asks"]), (False, ""))

    def test_a_question_supports_case_asks_about_is_not_shown_waiting_for_you_on_any_face(self):
        """It failed the same way again and support takes the run (flow.waiting `handled`): support's case asks the
        person, so the inbox leaves it out, the run's mark names support (Waits.mark), and the board, the task page and
        `task show` do not say the person is waited on either."""
        with mock.patch.object(factory_flow, "asks_again", lambda run: "plan" if run.id == self.run_id else ""), \
                mock.patch.object(supportsettings.SupportSettings, "takes", return_value=True):
            self.ask()
            asked = html.escape(QUESTION)
            self.assertEqual([i for i in ops.inbox(self.settings) if i["run"] == self.run_id], [])
            waits = ops.waits(self.settings)
            self.assertEqual((waits.mark(self.run_id), waits.for_you(self.run_id), waits.for_you_marks()),
                             ("With support", False, {}))
            self.assertNotIn("waits for you", self.task_show())
            shown = json.loads(self.task_show("--json"))
            self.assertEqual((shown["waits_for_you"], shown["run"]["asks"]), (False, ""))
            card = self.card(self.get(f"/backlog?project={PROJECT}")[2])
            self.assertNotIn("Waits for you", card)
            page = self.get(f"/backlog?project={PROJECT}&task={KEY}")[2]
            self.assertNotIn("Answer it in the inbox", page)
            self.assertNotIn(asked, page)
            board = self.api(f"/api/v1/projects/{PROJECT}/backlog")
            [task] = [t for t in board["tasks"] if t["key"] == KEY]  # type: ignore[index]
            self.assertEqual((task["waits_for_you"], board["counts"]["waits"]), (False, 0))  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
