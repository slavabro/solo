"""Every ending told the same on every face (#792): the run read, the Desk's run page and overview, the terminal and the
report give the one reader's sentence once; `/design` has a sample of every kind the `endings` read lists; the measure
counts complete records, fallbacks and old rows; support's sentences come from the catalogue; a record crosses the
workflow without its words and an execution recorded before it replays."""

from __future__ import annotations

import ast
import asyncio
import datetime as dt
import html
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

from temporalio.client import WorkflowHistory
from temporalio.exceptions import ActivityError, ApplicationError, RetryState, TimeoutError, TimeoutType
from temporalio.worker import Replayer
from factory_runtime.temporal import build_workflow_runner, data_converter
from factory_runtime.temporal.liveness import Liveness

from engine import api, ops
from engine.desk import design_page, overview
from engine.factory import causes, endings, endingsources, flow, report_fill, runlog
from engine.settings import EngineSettings
from engine.support import catalog
from engine.worker import PASSTHROUGH
from engine.workflows import flow as flow_wf
from engine.workflows.flow import FlowWorkflow
from tests import test_actions
from tests.test_desk import Served

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_runlog import write_run  # noqa: E402 — runs written at given times (tests/test_runlog.py)

ACTIVITIES = Path(__file__).resolve().parents[1] / "engine" / "activities"
HISTORY = Path(__file__).parent / "histories" / "flow-step-failed.json"
WORDS = "FAIL: test_total (t.T)\n2 tests failed\nmore of what it printed"


def checked(step: str = "Look") -> endings.Ending:
    return endingsources.CheckSource().ending(endingsources.CheckFact(step, "", 1, causes.CHANGE, 20, line=WORDS))


class EveryFace(test_actions.Base, Served):
    """A failed run read by every face: the same sentence, once, beside the first line of the source's words."""

    def failed(self, settings: EngineSettings) -> runlog.Run:
        run = runlog.start(test_actions.PROJECT, settings.repos[0], "watch", target="environment",
                           subject="production", executor="engine")
        runlog.begin(run.id, "look")
        runlog.end(run.id, "failed", cause=causes.CHANGE, ending=checked())
        return runlog.finish(run.id, "failed")

    def test_one_sentence_on_every_face(self):
        settings = self.settings()
        run = self.failed(settings)
        sentence = "At Look, its check was not met."
        read = ops.run_why(settings, run)
        assert read is not None
        self.assertEqual((read["sentence"], read["quote_head"]), (sentence, "FAIL: test_total (t.T)"))
        outputs = ops.run_outputs(settings, run.id)
        self.assertEqual([o["why"]["sentence"] for o in outputs if o.get("why")], [sentence])
        self.assertNotIn("note", outputs[0])
        self.serve(self, settings)
        self.sign_in()
        status, _, page = self.get(f"/run?project={test_actions.PROJECT}&process=watch&id={run.id}")
        self.assertEqual(status, 200)
        text = html.unescape(page)
        # one ending part: the step's; the run's own says the same, so it is not drawn again (the lost-time figure's
        # lede names where the time went with the same sentence: a figure, not a second telling)
        self.assertEqual(page.count('class="callout ending'), 1)
        self.assertEqual(re.findall(r'<p class="ending-head">.*?</span></span> (.*?)</p>', text), [sentence])
        self.assertIn("“FAIL: test_total (t.T)”", text)
        for twice in ("Lost, failed", "Why:"):
            self.assertNotIn(twice, text)
        # the resume confirmation tells the same ending: its sentence and the first line of its words, never the dict
        status, _, page = self.get(f"/confirm?action=flow-resume&run={run.id}")
        self.assertEqual(status, 200, page)
        text = html.unescape(page)
        self.assertIn(f"{sentence} What the command said: “FAIL: test_total (t.T)”", text)
        self.assertNotIn("{'kind'", text)
        reads = overview.Reads(live=None, runs=runlog.recent())  # type: ignore[arg-type]
        listed = overview.failed_runs(reads, settings, "f")
        self.assertEqual([html.unescape(str(p)).count(sentence) for p in listed], [1])
        self.assertIn(sentence, flow.outputs_text(run))
        blocks = report_fill.engine_blocks(run, lambda step: None, None, {"look": "Look"}, [], None,
                                            dt.datetime.now(dt.UTC), None)
        self.assertEqual(blocks["states"][0]["text"], sentence)


class Samples(unittest.TestCase):
    def test_design_holds_a_sample_of_every_kind_the_endings_read_lists(self):
        page = design_page.body({})
        ids = set(re.findall(r'<div id="ending-([\w.-]+)"', page))
        cat = endingsources.catalogue(Path(""))
        self.assertEqual(ids, set(cat.entries))
        self.assertIn('id="endings"', page)

    def test_the_endings_read_lists_every_kind_with_its_sample_told(self):
        settings = EngineSettings()
        with mock.patch.object(ops, "_sdlc_repo", lambda s, p: (Path(""), None)):
            view = ops.endings_view(settings, "local/demo")
        kinds = {k["id"]: k for k in view["kinds"]}
        self.assertEqual(set(kinds), set(endingsources.catalogue(Path("")).entries))
        self.assertTrue(all(k["told"]["sentence"] for k in kinds.values()))


class Measure(unittest.TestCase):
    def setUp(self):
        import os
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": str(Path(tmp.name) / "runs.db")})
        env.start()
        self.addCleanup(env.stop)

    def test_complete_fallback_and_old_rows_are_counted_and_said_by_step(self):
        self.assertEqual(runlog.measure_of([])["says"], "No step ended badly.")
        for ending in (checked("Verify"), endings.Ending("no.such", causes.CHANGE, {"step": "Verify"})):
            run = runlog.start("p", "", "feature", parallel=True)
            runlog.begin(run.id, "verify")
            runlog.end(run.id, "failed", cause=causes.CHANGE, ending=ending)
            runlog.finish(run.id, "failed")
        # a row written before the record: its words kept as plain text (test_runlog.write_run)
        write_run([{"id": "old", "project": "p", "process": "feature", "started": 60, "ended": 30, "result": "failed",
                    "steps": [{"step": "verify", "begun": 60, "ended": 30, "result": "failed",
                               "note": "AgentFailed: the agent exited with 1"}]}], dt.datetime.now(dt.UTC))
        settings = EngineSettings()
        ctx = api.Ctx(settings, "desk", lambda op: None, None, None)  # type: ignore[arg-type]
        for got in (api.perform(api.READS["ending-measure"], ctx, {"days": "30"}),  # the read every face uses
                    ops.ending_measure(settings, "p")):
            with self.subTest(days=got["days"]):
                self.assertEqual((got["ended"], got["complete"], got["legacy"]), (3, 1, 1))
                self.assertEqual(got["fallback"], [{"step": "verify", "kind": "no.such", "count": 1,
                                                    "sentence": "Verify ended badly, and how was not recorded."}])
                self.assertEqual(got["says"], "1 of 3 steps that ended badly said why in full; 1 did not (Verify ended "
                                              "badly, and how was not recorded); 1 is from before endings were "
                                              "recorded.")  # steps by name, never a kind id


class Support(unittest.TestCase):
    def test_signal_sentences_come_from_the_catalogue_and_say_what_they_said(self):
        said = {"flow": "feature-delivery", "subject": "784"}  # a run signal's data, as support reads it
        self.assertEqual(catalog.READS["run"]["says"]("run.again", said),
                         "Feature delivery failed the same way again on #784")
        cat = endingsources.catalogue(Path(""))
        for kind in catalog.KINDS:
            for event in kind.raises if kind.name in catalog.NAMES else ():  # a reported kind keeps its own title
                with self.subTest(event):
                    self.assertEqual(cat.entries[event].source, "signal")
        source = Path(catalog.__file__).read_text()
        self.assertNotRegex(source, r"says\s*=\s*lambda")


class Transport(unittest.TestCase):
    """What crosses the workflow: a record without its words, told by the failure's type, never its text."""

    @staticmethod
    def activity_error(cause: BaseException) -> ActivityError:
        e = ActivityError("activity failed", scheduled_event_id=1, started_event_id=2, identity="w",
                          activity_type="run_agent_session", activity_id="1", retry_state=RetryState.NON_RETRYABLE_FAILURE)
        e.__cause__ = cause
        return e

    def test_a_timeout_or_an_untyped_failure_is_the_engines_record_with_the_step_named(self):
        silent = TimeoutError("heartbeat", type=TimeoutType.HEARTBEAT, last_heartbeat_details=[])
        late = TimeoutError("close", type=TimeoutType.SCHEDULE_TO_CLOSE, last_heartbeat_details=[])
        for cause, kind, cls in ((silent, "engine.silent", causes.WORLD), (late, "engine.out_of_time", causes.WORLD),
                                 (ApplicationError("boom", type="Odd"), endings.FALLBACK, causes.WORLD),
                                 (ApplicationError("boom", type="Odd", non_retryable=True), endings.FALLBACK,
                                  causes.CONTRACT)):
            with self.subTest(kind=kind, cls=cls):
                got = flow_wf.ending_of(self.activity_error(cause), "Build")
                self.assertEqual((got["kind"], got["cls"], got["names"]["step"], got["said"]), (kind, cls, "Build", None))

    def test_a_carried_record_crosses_without_its_words(self):
        missing = endingsources.AgentSource().ending(endingsources.AgentFact("", "missing", 20, client="claude"))
        crossed = ApplicationError("no client", endings.plain(missing, quote=False), type="AgentMissing",
                                   non_retryable=True)
        got = flow_wf.ending_of(self.activity_error(crossed), "Build")
        self.assertEqual((got["kind"], got["cls"], got["names"]["step"]), ("agent.missing", causes.CONTRACT, "Build"))
        said = endingsources.AgentSource().ending(endingsources.AgentFact("Build", "exited", 20,
                                                                          last_words="x" * 100_000))
        self.assertLess(len(json.dumps(endings.plain(said, quote=False))), 500)  # no words in a workflow payload

    def test_the_workflow_imports_the_pure_core_only(self):
        """The workflow tells the engine's own record with the runtime's pure core, never `engine.factory` (whose
        import loads every plugin module, files and processes) or `endingsources` (the catalogue's file readers)."""
        tree = ast.parse((Path(flow_wf.__file__)).read_text())
        imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} | {
            a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertIn("factory_runtime.endings.core", imported)
        self.assertEqual([m for m in imported if m.startswith("engine.factory") or "endingsources" in m], [])

    NOT_A_STEP = {"poll_events"}  # reads the trackers' events on a schedule: no step or run ends there

    def test_every_application_error_an_activity_raises_carries_a_record(self):
        """A step's activity that fails says how in its details (the record); none raises without one."""
        missing = []
        for path in (ACTIVITIES / "agent.py", ACTIVITIES / "repo.py", ACTIVITIES / "flows.py"):
            tree = ast.parse(path.read_text())
            skipped = {id(n) for f in ast.walk(tree) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
                       and f.name in self.NOT_A_STEP for n in ast.walk(f)}
            for node in ast.walk(tree):
                if id(node) in skipped:
                    continue
                if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == \
                        "ApplicationError" and len(node.args) < 2 and not any(k.arg == "details" for k in node.keywords) \
                        and not any(isinstance(a, ast.Starred) for a in node.args):
                    missing.append(f"{path.name}:{node.lineno}")
        self.assertEqual(missing, [])


class Replay(unittest.IsolatedAsyncioTestCase):
    async def test_an_execution_recorded_before_the_record_replays(self):
        kept = json.loads(HISTORY.read_text())
        history = WorkflowHistory.from_json(kept["workflow_id"], {"events": kept["events"]})
        replayer = Replayer(workflows=[FlowWorkflow], data_converter=data_converter(),
                            workflow_runner=build_workflow_runner(PASSTHROUGH),
                            interceptors=[Liveness.of(EngineSettings())])
        got = await replayer.replay_workflow(history, raise_on_replay_failure=False)
        self.assertIsNone(got.replay_failure)

    def test_its_step_reads_as_legacy(self):
        """What such an execution sends (`problem`, no `ending`) is kept as recorded: flow_end's `_given`."""
        problem = "AgentFailed: the agent exited with 1"
        e = endings.legacy(problem, causes.WORLD, {"step": "Crash", "result": "failed"},
                           *endingsources.quoting(Path("")))
        told = endingsources.catalogue(Path("")).told(e)
        self.assertEqual((told.kind, told.quote), (endings.LEGACY, problem))


if __name__ == "__main__":
    unittest.main()
