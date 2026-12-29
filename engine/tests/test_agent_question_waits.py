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

from engine import backlog, ops, tokens
from engine.activities import flows as flow_acts
from engine.cli import cmd_inbox
from engine.factory import agentsession, board as factory_board, install, runlog, supportsettings, tasks_model, tasks_store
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

    def task_board(self, columns: int | None) -> str:
        """`factory task board` in a terminal `columns` wide (COLUMNS, what shutil.get_terminal_size reads first);
        None: no COLUMNS, into a pipe (not a terminal), as an agent's shell or a script reads it."""
        out, err = io.StringIO(), io.StringIO()
        env = {k: v for k, v in os.environ.items() if k != "COLUMNS"} | ({"COLUMNS": str(columns)} if columns else {})
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = tasks_cli.main(["board"], factory_config.load(self.repo))
        self.assertEqual(code, 0, err.getvalue())
        return out.getvalue()

    @staticmethod
    def text(part: str) -> str:
        """What a person reads of a part of a page: its words, without markup, on one line."""
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", part)).split()).replace(" :", ":")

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
        # the question, on one line, then when the wait is due, the moment it turns late (`flow.late_words`, from the
        # item's facts): just asked, it is not late, and never says so
        self.assertTrue(any(re.search(f"asks: {re.escape(LINE)} \\(due [^)]+\\)$", line) for line in lines), lines)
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
        self.assertTrue(any(re.search(f"asks: {re.escape(LINE)} — continue / stop \\(due [^)]+\\)$", line)
                            for line in lines), lines)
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
        self.assertIn(f"Waits for you at plan: {LINE}", self.text(card))  # the words, then the question
        page = self.get(f"/backlog?project={PROJECT}&task={KEY}")[2]
        said = page.split('class="runnow"', 1)[-1].split("</p>", 1)[0]
        self.assertIn(f"asks: {LINE}", self.text(said))  # the drawer says it first
        table = self.runs_table(page)
        self.assertIn("Waits for you", self.text(table))
        self.assertEqual((said + table).count(asked), 1)  # once in the drawer: the run note, not its runs table again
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

    def test_the_board_joins_who_waits_itself(self):
        """Test 8: a caller that builds one board passes no `waits`: the service reads the one reader and marks it."""
        self.ask()
        card = backlog.board(self.settings, PROJECT, factory_board.Filters()).board.card(KEY)
        assert card is not None
        self.assertTrue(card.waits)
        self.assertEqual(card.run.asks if card.run else "", QUESTION)
        shown = backlog.board_if_any(self.settings, PROJECT, factory_board.Filters())
        assert shown is not None
        self.assertTrue(shown.board.counts["waits"])

    def test_the_cli_board_cuts_the_question_to_the_terminals_width_and_task_show_says_it_whole(self):
        """Test 10: the card's line is no wider than the terminal and ends the question with "…"; `task show` is
        whole."""
        self.ask()
        width = 70
        [line] = [x for x in self.task_board(width).splitlines() if f" {KEY} " in x or x.strip().startswith(KEY)]
        self.assertLessEqual(len(line), width)
        self.assertIn("waits for you at plan: ", line)
        self.assertTrue(line.endswith("…"), line)
        self.assertTrue(LINE.startswith(line.split("waits for you at plan: ", 1)[1][:-1].rstrip()), line)
        wide = [x for x in self.task_board(400).splitlines() if "waits for you" in x]
        self.assertTrue(wide and wide[0].endswith(f"waits for you at plan: {LINE}"), wide)  # room enough: whole
        piped = [x for x in self.task_board(None).splitlines() if "waits for you" in x]
        self.assertTrue(piped and piped[0].endswith(f"waits for you at plan: {LINE}"), piped)  # no terminal: whole
        self.assertIn(f"waits for you at plan: {LINE}", self.task_show())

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


class EngineInboxSaysEachKindsOffer(unittest.TestCase):
    """`factory engine inbox` branches on what a wait's kind offers (brief.OFFERS), as the Desk and `factory inbox` do:
    a pause prints its sentence and its unpause command, a hold what it waits for and that it goes on by itself; neither
    is sent to the answer command, which cannot move it."""

    BASE = {"project": PROJECT, "name": "Demo", "subject": KEY, "step": "build", "step_name": "Build", "outcomes": []}

    def inbox(self, *items: dict[str, object]) -> str:
        out = io.StringIO()
        with mock.patch.object(ops, "inbox", return_value=list(items)), contextlib.redirect_stdout(out):
            self.assertEqual(asyncio.run(cmd_inbox(None, EngineSettings(), argparse.Namespace())), 0)  # type: ignore[arg-type]
        return out.getvalue()

    def test_a_pause_prints_its_unpause_and_a_hold_nothing_to_run(self):
        paused = {**self.BASE, "run": "r-1", "kind": "paused", "offers": "unpause", "reminded": 2,
                  "says": "Paused from the Desk: “the sandbox is down”; its session stopped and its work is kept",
                  "command": "factory engine flow unpause r-1"}
        held = {**self.BASE, "run": "r-2", "kind": "spend", "offers": "", "command": "",
                "says": "Waits for the spend switch"}
        said = self.inbox(paused, held)
        self.assertIn("Build — Paused from the Desk: “the sandbox is down”", said)
        self.assertIn("(late: reminded 2 times)\n  factory engine flow unpause r-1", said)
        self.assertIn("Build — Waits for the spend switch; it goes on by itself", said)
        self.assertNotIn("factory engine flow answer", said)  # neither is answered
        self.assertNotIn("factory brief", said)


if __name__ == "__main__":
    unittest.main()
