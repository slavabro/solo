"""#820: whether a run waits for a person, and on what, has one reader (flow.waiting, kept by brief and joined with
support by ops.waits), and every face says what it says. Held two ways:

1. Behaviour: over a real run whose open step is an agent step that asked nothing (a face deciding from the step's
   kind would say "Running"), the reader is replaced by a stand-in. Whatever it answers, every face shows: the run
   report, the flow page's run state, the run page's state and step picture, the board card, the task page,
   `factory task show` and `factory task board`, and the API's board and task reads.
2. Class: no function of the engine or the factory's code compares a value with "human" and also says a waiting
   state; the next face that decides waiting from a step's kind fails here, by name, wherever it is written."""

from __future__ import annotations

import ast
import json
import re
import unittest
from pathlib import Path
from typing import Any
from unittest import mock
from urllib.parse import urlencode

from engine import ops
from engine.activities import flows as flow_acts
from engine.factory import brief as factory_brief, flow as factory_flow, report_model, runlog
from sfactory.reports import fill as report_fill
from tests import test_agent_question_waits as question
from tests.test_desk import Isolated, Served

KEY, PROJECT = question.KEY, question.PROJECT
MARKER = "MARKER-820: which ledger holds the totals?"
ROOT = Path(__file__).resolve().parents[2]
# Where faces are written: both trees whole, so a face added anywhere in them is scanned with no list to keep. The
# scan passes a function that compares a kind for another reason (it says no waiting state), so it needs no allowance.
TREES = ("engine/engine", "plugins/factory/sfactory")
KNOWN_FACES = ("plugins/factory/sfactory/reports/fill.py", "engine/engine/desk/pages.py", "engine/engine/cli.py",
               "engine/engine/api.py", "plugins/factory/sfactory/tasks/cli.py", "plugins/factory/sfactory/board.py")
WAITING_WORDS = ("Waits for you", "Needs you", "Waiting for you")


def stand_in(handled: str = "", none: bool = False, working: bool = False) -> Any:
    """In place of flow.waiting: the open step waits on MARKER (support's case takes it when `handled`; its session
    still works on, overdue, when `working`), or, `none`, the run does not wait, whatever its open step's kind."""
    def waiting(project: Any, run: runlog.Run) -> dict[str, Any] | None:
        open_step = run.open_step
        if none or run.ended or open_step is None:
            return None
        return {"run": run.id, "project": run.project, "process": run.process, "asks": "always", "streak": 0,
                "trust_lost": None, "name": run.process, "target": run.target, "subject": run.subject,
                "step": open_step.step, "step_name": open_step.step, "shows": "", "outcomes": [], "exits": {},
                "since": open_step.begun, "executor": run.executor, "approve_note": False, "author": "",
                "goes_on": "", "goes_to": "", "discuss": False, "question": MARKER, "handled": handled,
                "working": working}
    return waiting


class EveryFaceReadsTheOneReader(unittest.TestCase, Isolated, Served):
    """The fixture of test_agent_question_waits: a task whose run is at its agent step `plan`, which asked nothing."""

    # its setUp and readers, reached through its module: no TestCase of it is bound here, so none runs twice
    setUp = question.AnAgentsQuestionWaitsOnEveryFace.setUp
    api = question.AnAgentsQuestionWaitsOnEveryFace.api
    task_show = question.AnAgentsQuestionWaitsOnEveryFace.task_show
    task_board = question.AnAgentsQuestionWaitsOnEveryFace.task_board
    card = question.AnAgentsQuestionWaitsOnEveryFace.card
    text = staticmethod(question.AnAgentsQuestionWaitsOnEveryFace.text)

    def reading(self, waiting: Any) -> None:
        patch = mock.patch.object(factory_flow, "waiting", waiting)
        patch.start()
        self.addCleanup(patch.stop)

    def faces(self) -> dict[str, str]:
        """What each face says of the run, in plain words."""
        with flow_acts.merged(self.ref) as project:
            path = report_fill.refresh(project, runlog.get(self.run_id))
        assert path is not None
        report = report_model.read(path) or {}
        query = {"project": PROJECT, "process": "demo"}
        flow_page = self.get("/flow?" + urlencode(query))[2]
        run_page = self.get("/run?" + urlencode({**query, "id": self.run_id}))[2]
        task_page = self.get(f"/backlog?project={PROJECT}&task={KEY}")[2]
        board = self.api(f"/api/v1/projects/{PROJECT}/backlog")
        [task] = [t for t in board["tasks"] if t["key"] == KEY]  # type: ignore[index]
        one = self.api(f"/api/v1/projects/{PROJECT}/tasks/{KEY}")
        return {
            "report": " ".join(s["text"] for s in report.get("states", [])),
            "flow page": self.text(next(r for r in re.findall(r"<tr.*?</tr>", flow_page, re.S) if self.run_id in r)),
            "run page": self.text(run_page.split('class="page-head"', 1)[1].split("<h1>", 1)[0]),
            "step picture": self.text(run_page.split('class="flowchart"', 1)[1].split("</ol>", 1)[0]),
            "board card": self.text(self.card(self.get(f"/backlog?project={PROJECT}")[2])),
            "task page": self.text(task_page.split('class="runnow"', 1)[-1].split("</p>", 1)[0]),
            "task show": " ".join(self.task_show().split()),
            "task board": " ".join(self.task_board(400).split()),
            "api board": json.dumps({"waits": task["waits_for_you"], "asks": task["run"]["asks"]}),
            "api task": json.dumps({"waits": one["waits_for_you"], "asks": one["run"]["asks"]}),  # type: ignore[index]
        }

    def test_every_face_shows_what_the_reader_says_waits(self):
        """Test 1: the stand-in says the agent step waits on MARKER: every face shows the marker."""
        self.reading(stand_in())
        said = self.faces()
        for face in ("report", "flow page", "board card", "task page", "task show", "task board", "api board",
                     "api task"):
            with self.subTest(face):
                self.assertIn(MARKER if face.startswith(("report", "flow", "board", "task")) else
                              json.dumps(MARKER), said[face])
        self.assertTrue(said["report"].startswith("Waits for you at "), said["report"])
        for face in ("run page", "step picture"):  # the run's state and its open step, in the mark's words
            with self.subTest(face):
                self.assertIn("Waits for you", said[face])
                self.assertNotIn("Running", said[face])

    def test_a_wait_support_handles_reads_as_support_on_every_face(self):
        """Test 2: support's case asks the person instead: no face says the person is waited on; the report, the
        run's state and its open step say support, in the words the one mark (ops.Waits.mark) has."""
        self.reading(stand_in(handled="support"))
        said = self.faces()
        mark = ops.waits(self.settings).mark(self.run_id)
        self.assertEqual(mark, "With support")  # no case opened for it: support takes it
        for face, words in said.items():
            with self.subTest(face):
                self.assertNotIn("Waits for you", words)
                self.assertNotIn("waits for you", words)
        self.assertTrue(said["report"].startswith("With support at "), said["report"])
        for face in ("flow page", "run page", "step picture"):
            with self.subTest(face):
                self.assertIn(mark, said[face])
        for face in ("api board", "api task"):
            self.assertEqual(json.loads(said[face]), {"waits": False, "asks": ""})
        for face, words in said.items():  # the question is the case's: no face asks the person it
            with self.subTest(face):
                self.assertNotIn(MARKER, words)

    def test_a_run_the_reader_does_not_hold_waiting_is_running_on_every_face(self):
        """Test 3: the stand-in says nothing waits: the open agent step is running on every face."""
        self.reading(stand_in(none=True))
        said = self.faces()
        for face, words in said.items():
            with self.subTest(face):
                self.assertNotIn(MARKER, words)
                self.assertNotIn("Waits for you", words)
                self.assertNotIn("waits for you", words)
        self.assertTrue(said["report"].startswith("Running"), said["report"])
        for face in ("run page", "step picture"):
            self.assertIn("Running", said[face])

    def test_a_wait_whose_session_works_on_is_running_on_every_face(self):
        """The reader's item says the session still works on (`working`, overdue): no wait, on every face, the report
        too (brief.person_wait), as the board says it (brief.wait_marks)."""
        self.reading(stand_in(working=True))
        said = self.faces()
        for face, words in said.items():
            with self.subTest(face):
                self.assertNotIn(MARKER, words)
                self.assertNotIn("Waits for you", words)
                self.assertNotIn("waits for you", words)
        self.assertTrue(said["report"].startswith("Running"), said["report"])

    def test_the_reports_wait_is_none_when_its_session_works_on_or_it_cannot_be_read(self):
        """brief.person_wait, the report's one gate: an item whose session works on, one that cannot be read, and a
        reader that fails are each no wait (the run is running), never a lost report."""
        run = runlog.get(self.run_id)
        assert run is not None
        unread = {**stand_in()(None, run), "unread": "its checkout is removed"}

        def fails(project: Any, run: runlog.Run) -> dict[str, Any] | None:
            raise OSError("the flow file is gone")
        for case, reader in (("working", stand_in(working=True)), ("unread", lambda project, run: unread),
                             ("fails", fails)):
            with self.subTest(case), mock.patch.object(factory_flow, "waiting", reader), \
                    flow_acts.merged(self.ref) as project:
                self.assertIsNone(factory_brief.person_wait(project, run))
        with mock.patch.object(factory_flow, "waiting", stand_in()), flow_acts.merged(self.ref) as project:
            self.assertEqual((factory_brief.person_wait(project, run) or {}).get("question"), MARKER)

    def test_who_waits_not_read_is_said_on_each_page_and_no_page_is_lost(self):
        """ops.waits fails with no answer kept: the run, flow and Backlog pages still draw, each run as its own state
        says, and say once that they couldn't read who waits, with the cause; Tasks settings never reads it. None says
        the run is not found, none says nothing waits, and no card repeats the cause."""
        cause = "the case log is locked"
        patch = mock.patch.object(ops, "waits", side_effect=OSError(cause))
        patch.start()
        self.addCleanup(patch.stop)
        query = {"project": PROJECT, "process": "demo"}
        for page, path in (("run", "/run?" + urlencode({**query, "id": self.run_id})),
                           ("flow", "/flow?" + urlencode(query))):
            with self.subTest(page):
                status, _, body = self.get(path)
                self.assertEqual(status, 200)
                self.assertIn("Couldn’t read", body)
                self.assertIn(cause, body)
                self.assertNotIn("Waits for you", body)
        for page, path in (("board", f"/backlog?project={PROJECT}"), ("every backlog", "/backlog")):
            with self.subTest(page):
                status, _, body = self.get(path)
                self.assertEqual(status, 200)
                said = self.text(body)
                self.assertEqual(said.count("Who waits on what could not be read"), 1)  # named: not the board's age
                self.assertEqual(body.count(cause), 1)  # once, above the board or the cards
                self.assertNotIn("Waits for you", body)
                self.assertIn("who waits for you is not known", said)  # the finding: unknown, not left out
        cards = self.text(self.get("/backlog")[2])
        self.assertIn("— need you", cards)  # a count that could not be read is a dash, never a zero
        self.assertNotIn("0 need you", cards)
        status, _, body = self.get(f"/backlog/settings?project={PROJECT}")
        self.assertEqual(status, 200)
        self.assertNotIn(cause, body)  # it draws no run: who waits is not its read


class AFailedRefreshOfWhoWaitsKeepsTheHeldAnswer(unittest.TestCase, Isolated, Served):
    """#820's regression, the page drawn: the run waits on its agent's question and who waits on what was read; its
    refresh then fails. Both board pages draw the answer they hold (the card waits on the question, the project's card
    counts it as needing you) and say once, by name, that who waits on what is not current, with the cause."""

    setUp = question.AnAgentsQuestionWaitsOnEveryFace.setUp
    ask = question.AnAgentsQuestionWaitsOnEveryFace.ask
    card = question.AnAgentsQuestionWaitsOnEveryFace.card
    text = staticmethod(question.AnAgentsQuestionWaitsOnEveryFace.text)

    def test_both_board_pages_draw_the_held_answer_and_say_once_it_is_not_current(self):
        self.ask()
        board, every = f"/backlog?project={PROJECT}", "/backlog"
        self.assertIn(f"Waits for you at plan: {question.LINE}", self.text(self.card(self.get(board)[2])))  # read once
        cause = "the case log is locked"
        with mock.patch.object(ops, "waits", side_effect=OSError(cause)):
            self.desk.readings.of("run.waits").expire(True)  # its refresh is due now, and fails
            status, _, body = self.get(board)
            self.assertEqual(status, 200)
            self.assertIn(f"Waits for you at plan: {question.LINE}", self.text(self.card(body)))  # what it holds
            self.assertIn("1 waits for you", self.text(body))
            self.assertNotIn("who waits for you is not known", self.text(body))  # a held answer is known, if old
            self.assertEqual(self.text(body).count("Who waits on what is not current"), 1)
            self.assertEqual(body.count(cause), 1)
            status, _, body = self.get(every)
            self.assertEqual(status, 200)
            project = re.search(r'<article class="pcard[^"]*">.*?</article>', body, re.S)
            assert project is not None, body[-2000:]
            self.assertIn("1 need you", self.text(project.group()))  # the held count, still linked to the inbox
            self.assertNotIn("who waits for you is not known", self.text(body))
            self.assertEqual(self.text(body).count("Who waits on what is not current"), 1)
            self.assertEqual(body.count(cause), 1)


def decides_from_kind(source: str) -> list[str]:
    """The functions of `source` that compare a value with "human" and also say a waiting state: a face deciding
    whether a run waits from its step's kind."""
    found = []
    for fn in ast.walk(ast.parse(source)):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        inside = list(ast.walk(fn))
        human = any(isinstance(n, ast.Compare) and any(isinstance(c, ast.Constant) and c.value == "human"
                                                       for c in ast.walk(n)) for n in inside)
        says = any(isinstance(n, ast.Constant) and isinstance(n.value, str)
                   and (n.value == "waiting" or any(w in n.value for w in WAITING_WORDS)) for n in inside)
        if human and says:
            found.append(fn.name)
    return found


class NoFaceDecidesWaitingFromAStepKind(unittest.TestCase):
    """Test 4: the class held, not only today's three places."""

    def test_no_face_function_decides_waiting_from_a_step_kind(self):
        modules = [p for tree in TREES for p in sorted((ROOT / tree).rglob("*.py"))]
        found = {str(p.relative_to(ROOT)) for p in modules}
        self.assertLessEqual(set(KNOWN_FACES), found)  # the scan reaches today's faces, the ones #820 fixed among them
        offending = {str(p.relative_to(ROOT)): names for p in modules
                     if (names := decides_from_kind(p.read_text()))}
        self.assertEqual(offending, {}, "a face decides whether a run waits from its step's kind: read the one "
                                        "reader instead (ops.Waits.mark / asks_of, brief.wait_says, brief.person_wait)")

    def test_the_scan_names_a_function_that_decides_from_a_kind_and_passes_one_that_compares_it_for_another_reason(self):
        seeded = '''
def state(run, kinds):
    if kinds.get(run.step) == "human":
        return "Needs you"
    return "Running"


def picture(node, kinds):
    return ("waiting", "x") if kinds.get(node.id) in ("human",) else ("running", "Running")


def form(entry):
    return "a gate" if entry["kind"] == "human" else "a step"
'''
        self.assertEqual(decides_from_kind(seeded), ["state", "picture"])


if __name__ == "__main__":
    unittest.main()
