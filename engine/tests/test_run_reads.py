"""The `logs` and `run-history` reads (engine/api.py, ops.logs, ops.run_history) on a fixture engine: a fixture workflow
that continues as new once, with a timer and then a failed activity, on a dev server; a worker whose records are
written in the service log's format (sfactory/servicelog.py, engine/logsetup.py); an event as Temporal holds it,
decoded and redacted (engine/history.py); and every refusal the design's Errors table promises."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock

from google.protobuf import json_format
from temporalio import activity, workflow
from temporalio.api.common.v1 import Payload, Payloads
from temporalio.api.enums.v1 import EventType
from temporalio.api.failure.v1 import ApplicationFailureInfo, Failure
from temporalio.api.history.v1 import (ActivityTaskFailedEventAttributes, HistoryEvent,
                                       WorkflowExecutionSignaledEventAttributes)
from temporalio.common import SearchAttributePair, TypedSearchAttributes
from temporalio.exceptions import ActivityError, ApplicationError
from temporalio.worker import UnsandboxedWorkflowRunner, Worker

from factory_runtime.temporal import data_converter
from engine import api, attributes, history, logsetup, ops
from engine.factory import endings, flow, install, pagecursor, runlog, servicelog
from engine.settings import EngineSettings
from tests.test_flow_engine import EngineCase

ENGINE = Path(__file__).resolve().parents[1]
WARNED, ERRED, GAVE_UP = "the fixture step warns", "the fixture step errs", "the fixture step gave up"
OUTSIDE = "written outside any activity of the run"


@activity.defn
async def fixture_fails() -> None:
    activity.logger.warning(WARNED)
    logging.getLogger("fixture").error(ERRED)
    raise ApplicationError(GAVE_UP, {"kind": "fixture"}, type="FixtureFailed", non_retryable=True)


@workflow.defn
class FixtureRun:
    """The first execution fires a timer and goes on as new, carrying its FactoryRun; the second's activity fails."""

    @workflow.run
    async def run(self, second: bool) -> None:
        if not second:
            await workflow.sleep(timedelta(milliseconds=1))  # the shortest timer Temporal takes: its firing is the event
            workflow.continue_as_new(True, search_attributes=workflow.info().typed_search_attributes)
        try:
            # Temporal requires an activity's bound; the activity fails at once and is never retried, so none is reached
            await workflow.execute_activity(fixture_fails, start_to_close_timeout=timedelta(minutes=1))
        except ActivityError:
            return


def no_engine(op: Any) -> Any:
    raise AssertionError("this ask must not need the engine")


def engine_off(op: Any) -> Any:
    raise api.engine_down("the engine is not answering")


def refused(entry: str, ctx: api.Ctx, values: dict[str, str]) -> api.Refused:
    try:
        api.run(api.READS[entry], ctx, values)
    except api.Refused as e:
        return e
    raise AssertionError(f"{entry} {values}: answered, not refused")


class Isolated:
    """A state folder, a run log and service logs of the test's own (never this machine's)."""

    def isolate(self, case: unittest.TestCase) -> Path:
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        for patch in (mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(base / "state"),
                                                   "FACTORY_RUNS_DB": str(base / "runs.db")}),
                      mock.patch.object(install, "log_dir", lambda: base / "logs")):
            patch.start()
            case.addCleanup(patch.stop)
        (base / "state").mkdir()
        return base


class RunReads(EngineCase, Isolated):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.logs = self.isolate(self) / "logs"
        self.queue = f"fixture-{uuid.uuid4().hex[:8]}"

    def ctx(self) -> api.Ctx:
        loop = asyncio.get_running_loop()
        return api.Ctx(self.settings, "test",
                       lambda op: asyncio.run_coroutine_threadsafe(op(self.client), loop).result())

    async def ask(self, entry: str, values: dict[str, str], ctx: api.Ctx | None = None) -> Any:
        return await asyncio.to_thread(api.run, api.READS[entry], ctx or self.ctx(), values)

    async def refused(self, entry: str, values: dict[str, str]) -> api.Refused:
        return await asyncio.to_thread(refused, entry, self.ctx(), values)

    async def fixture_run(self, between: Any = None) -> str:
        """A FixtureRun carrying a new FactoryRun, to its end and until visibility lists both its executions closed;
        `between` runs after it starts and before its end is awaited."""
        run_id = f"run-{uuid.uuid4().hex[:8]}"
        async with Worker(self.client, task_queue=self.queue, workflows=[FixtureRun], activities=[fixture_fails],
                          workflow_runner=UnsandboxedWorkflowRunner()):
            handle = await self.client.start_workflow(
                FixtureRun.run, False, id=f"fixture/{run_id}", task_queue=self.queue,
                search_attributes=TypedSearchAttributes([SearchAttributePair(attributes.RUN, run_id)]))
            if between is not None:
                between()
            await handle.result()

        async def listed() -> bool:
            found = await ops.run_executions(self.client, run_id)
            return [e.status for e in found] == ["CONTINUED_AS_NEW", "COMPLETED"]
        await self.until(listed, "visibility lists the run's two executions, closed")
        return run_id

    async def history(self, run_id: str, per: str = "") -> list[dict[str, Any]]:
        pages, cursor = [], ""
        while True:
            asked = {"id": run_id, **({"per": per} if per else {}), **({"cursor": cursor} if cursor else {})}
            page = await self.ask("run-history", asked)
            pages.append(page)
            if page["next"] is None:
                return pages
            cursor = page["next"]

    async def test_a_runs_history_holds_its_timer_and_its_failed_attempt(self):
        run_id = await self.fixture_run()
        pages = await self.history(run_id)
        executions = pages[0]["executions"]
        self.assertEqual([e["status"] for e in executions], ["CONTINUED_AS_NEW", "COMPLETED"])
        self.assertLess(executions[0]["started"], executions[1]["started"])
        events: dict[str, list[dict[str, Any]]] = {}
        for page in pages:
            self.assertEqual(page["executions"], executions)
            self.assertIsNone(page["says"])
            events.setdefault(page["execution"]["execution"], []).extend(page["events"])
        first = {e["eventType"] for e in events[executions[0]["execution"]]}
        self.assertLessEqual({"EVENT_TYPE_TIMER_STARTED", "EVENT_TYPE_TIMER_FIRED"}, first)
        [failed] = [e for e in events[executions[1]["execution"]]
                    if e["eventType"] == "EVENT_TYPE_ACTIVITY_TASK_FAILED"]
        failure = failed["activityTaskFailedEventAttributes"]["failure"]
        self.assertEqual(failure["message"], GAVE_UP)
        info = failure["applicationFailureInfo"]
        self.assertEqual((info["type"], info["nonRetryable"]), ("FixtureFailed", True))
        self.assertEqual(info["details"]["payloads"][0], {"kind": "fixture"})
        self.assertTrue(failure["stackTrace"].strip())

    async def test_a_runs_history_is_paged_and_reaches_every_event_once(self):
        run_id = await self.fixture_run()
        pages = await self.history(run_id, per="3")
        executions = pages[0]["executions"]
        order = [page["execution"]["execution"] for page in pages]
        self.assertEqual(sorted(set(order), key=order.index), [e["execution"] for e in executions])  # first, then next
        self.assertGreater(len(pages), len(executions))  # paged: Temporal's pages hold whole event batches near `per`
        self.assertIsNone(pages[-1]["next"])
        for e in executions:
            held = await self.client.get_workflow_handle(e["workflow"], run_id=e["execution"]).fetch_history()
            ids = [int(ev["eventId"]) for page in pages if page["execution"]["execution"] == e["execution"]
                   for ev in page["events"]]
            self.assertEqual(ids, list(range(1, len(held.events) + 1)))  # Temporal's own count, once each, in order

    async def test_a_line_written_in_the_run_is_returned_when_asked_by_its_run(self):
        self.logs.mkdir()
        out = (self.logs / "worker-fixture.log").open("a", encoding="utf-8")
        self.addCleanup(out.close)
        written = servicelog.handler(out, logsetup.temporal_context)
        root = logging.getLogger()
        level, on_message = root.level, activity.logger.activity_info_on_message
        root.addHandler(written)
        root.setLevel(logging.INFO)
        activity.logger.activity_info_on_message = False  # as logsetup.start sets it
        self.addCleanup(root.removeHandler, written)
        self.addCleanup(root.setLevel, level)
        self.addCleanup(setattr, activity.logger, "activity_info_on_message", on_message)
        run_id = await self.fixture_run(between=lambda: logging.getLogger("fixture").error(OUTSIDE))
        out.flush()
        second = (await ops.run_executions(self.client, run_id))[1].execution
        lines = (await self.ask("logs", {"run": run_id}))["lines"]
        by_message = {line["message"]: line for line in lines}
        self.assertNotIn(OUTSIDE, by_message)
        self.assertEqual({line["execution"] for line in lines}, {second})
        warned, erred = by_message[WARNED], by_message[ERRED]  # no activity info appended to either
        for line, level_said in ((warned, "warning"), (erred, "error")):
            self.assertEqual((line["service"], line["level"], line["activity"], line["attempt"]),
                             ("worker-fixture", level_said, "fixture_fails", 1))
        self.assertEqual(warned["logger"], "temporalio.activity")
        every = [line["message"] for line in (await self.ask("logs", {}))["lines"]]
        self.assertIn(OUTSIDE, every)
        self.assertEqual([line["message"] for line in (await self.ask("logs", {"run": run_id, "level": "error"}))[
            "lines"]], [ERRED])

    async def test_a_run_no_one_knows_is_not_found_and_the_engine_down_is_said(self):
        gone = await self.refused("run-history", {"id": "no-such-run"})
        self.assertEqual((gone.status, gone.code), (404, "not-found"))
        off = api.Ctx(self.settings, "test", engine_off)
        for entry, values in (("run-history", {"id": "any"}), ("logs", {"run": "any"})):
            with self.subTest(entry):
                down = await asyncio.to_thread(refused, entry, off, values)
                self.assertEqual((down.status, down.code), (503, "engine-down"))
        answered = await self.ask("logs", {}, off)
        self.assertEqual((answered["lines"], answered["next"], answered["services"]), ([], None, []))

    async def test_each_refused_ask_answers_as_the_errors_table_says(self):
        offline = api.Ctx(self.settings, "test", no_engine)

        def off(entry: str, values: dict[str, str]) -> api.Refused:
            return refused(entry, offline, values)

        with self.subTest("the empty machine"):
            empty = api.run(api.READS["logs"], offline, {})
            self.assertEqual((empty["lines"], empty["next"], empty["services"]), ([], None, []))
        with self.subTest("a service on a machine with no log"):
            self.assertEqual(str(off("logs", {"service": "desk"})), "service: no service has written a log here")
        install.desk_log().write_text(servicelog.Formatter().format(logging.makeLogRecord({"msg": "m"})) + "\n")
        cases: list[tuple[str, str, dict[str, str], str]] = [
            ("unknown option", "logs", {"bogus": "1"}, "unknown-option"),
            ("level", "logs", {"level": "loud"}, ", ".join(servicelog.LEVELS)),
            ("level, with a run (refused before the engine is asked)", "logs", {"level": "loud", "run": "any"},
             ", ".join(servicelog.LEVELS)),
            ("service", "logs", {"service": "nobody"}, "service: one of desk"),
            ("since", "logs", {"since": "yesterday-ish"}, f"since: 'yesterday-ish' is none of {flow.window_forms()}"),
            ("until", "logs", {"until": "yesterday-ish"}, f"until: 'yesterday-ish' is none of {flow.window_forms()}"),
            ("per 0, logs", "logs", {"per": "0"}, "per: a whole number of at least 1"),
            ("per x, logs", "logs", {"per": "x"}, "per: a whole number"),
            ("per 0, history", "run-history", {"id": "r", "per": "0"}, "per: a whole number of at least 1"),
            ("per x, history", "run-history", {"id": "r", "per": "x"}, "per: a whole number"),
            ("a malformed cursor, logs", "logs", {"cursor": "not-a-cursor"}, "give the `next` its page answered"),
            ("the other read's cursor, logs", "logs", {"cursor": pagecursor.encode(ops.RUN_HISTORY, {"token": ""})},
             "give the `next` its page answered"),
            ("this read's cursor with ends not bytes, logs", "logs",
             {"cursor": pagecursor.encode(servicelog.READ, {"ends": {"desk": "x"}})},
             "give the `next` its page answered"),
            ("this read's cursor with no ends, logs", "logs",
             {"cursor": pagecursor.encode(servicelog.READ, {"ends": "x"})}, "give the `next` its page answered")]
        for what, entry, values, says in cases:
            with self.subTest(what):
                no = off(entry, values)
                self.assertEqual(no.status, 400)
                if what == "unknown option":
                    self.assertEqual(no.code, "unknown-option")
                else:
                    self.assertIn(says, str(no))
        run_id = await self.fixture_run()  # the rows that ask Temporal
        first = (await ops.run_executions(self.client, run_id))[0]
        for what, cursor, says in (
                ("this read's cursor with a token not base64, history", pagecursor.encode(ops.RUN_HISTORY, {
                    "workflow": first.workflow, "execution": first.execution, "token": "%%%%"}),
                 "give the `next` its page answered"),
                ("this read's cursor with a token not text, history", pagecursor.encode(ops.RUN_HISTORY, {
                    "workflow": first.workflow, "execution": first.execution, "token": 7}),
                 "give the `next` its page answered"),
                ("a malformed cursor, history", "not-a-cursor", "give the `next` its page answered"),
                ("the other read's cursor, history", pagecursor.encode(servicelog.READ, {"ends": {}}),
                 "give the `next` its page answered"),
                ("an execution the run does not have", pagecursor.encode(ops.RUN_HISTORY, {
                    "workflow": "fixture/elsewhere", "execution": "none", "token": ""}),
                 "it names an execution this run does not have")):
            with self.subTest(what):
                no = await self.refused("run-history", {"id": run_id, "cursor": cursor})
                self.assertEqual(no.status, 400)
                self.assertIn(says, str(no))
        with self.subTest("logs of an unknown run"):
            no = await self.refused("logs", {"run": "no-such-run"})
            self.assertEqual((no.status, no.code), (404, "not-found"))
        now = datetime(2027, 1, 2, 4, 0, 0, tzinfo=timezone.utc)  # the instant `says` is judged at: no clock is read
        kept_until = now - timedelta(days=self.settings.retention_days)  # a run that ended then is still held
        passed = f"{self.settings.retention_days} days (retention_days, engine.toml)"
        held = "Temporal lists no execution carrying this run"
        for name, ended, says in (("ended a retention ago to the second", kept_until, held),
                                  ("ended a second before that", kept_until - timedelta(seconds=1), passed),
                                  ("ended at the instant asked", now, held)):
            run = runlog.start("local/demo", str(self.repo), "demo", target="task", subject="T-1", who="cli",
                               workflow=f"flow/none-carries/{uuid.uuid4().hex[:8]}")
            with mock.patch.object(runlog, "now", lambda at=ended: at.isoformat(timespec="microseconds")):
                runlog.finish(run.id, "ok")
            with self.subTest(f"{name}: run-history"):
                got = await ops.run_history(self.client, self.settings, run.id, "", 10, now=now)
                self.assertIn(says, got["says"])
                self.assertEqual((got["events"], got["next"]), ([], None))
            with self.subTest(f"{name}: logs"):
                got = ops.logs(self.settings, service="", run=run.id, executions=[], least=None, since=None,
                               until=None, cursor="", per=10, now=now)
                self.assertIn(says, got["says"])
                self.assertEqual((got["lines"], got["next"]), ([], None))
        with self.subTest("through the read, at the clock's time"):  # a run ended by the clock the read judges at
            run = runlog.start("local/demo", str(self.repo), "demo", target="task", subject="T-1", who="cli",
                               workflow=f"flow/none-carries/{uuid.uuid4().hex[:8]}")
            runlog.finish(run.id, "ok")
            got = await self.ask("logs", {"run": run.id})
            self.assertIn(held, got["says"])


class LogsAnswer(unittest.TestCase, Isolated):
    def test_logs_redacts_its_text_and_says_each_logs_size_and_time(self):
        self.isolate(self)
        home = str(Path.home())
        made = logging.makeLogRecord({"name": "engine.desk", "levelno": logging.ERROR, "levelname": "ERROR",
                                      "msg": f"{home}/repo failed: token=abc123", "created": 1_800_000_000.0})
        made.stack_info = f"in {home}/repo with token=abc123"
        content = servicelog.Formatter().format(made) + "\n"
        install.desk_log().write_text(content)
        at = 1_800_000_060.0  # its last write: set, never read from the clock
        os.utime(install.desk_log(), (at, at))
        got = ops.logs(EngineSettings(time_zone="UTC"), service="", run="", executions=None, least=None, since=None,
                       until=None, cursor="", per=10)
        [line] = got["lines"]
        self.assertEqual(line.message, "~/repo failed: token=" + endings.HIDDEN)
        self.assertIn("~/repo with token=" + endings.HIDDEN, line.exception)
        self.assertNotIn(home, line.exception)
        self.assertEqual(got["services"], [{"name": "desk", "bytes": len(content.encode()),
                                            "written": datetime.fromtimestamp(at, timezone.utc).isoformat(
                                                timespec="seconds")}])


class EventAsTemporalHoldsIt(unittest.IsolatedAsyncioTestCase):
    async def test_a_failure_comes_whole_decoded_and_redacted(self):
        converter = data_converter()
        details = Payloads(payloads=await converter.encode([{"kind": "fixture"}]))
        failed = HistoryEvent(event_id=5, event_type=EventType.EVENT_TYPE_ACTIVITY_TASK_FAILED,
                              activity_task_failed_event_attributes=ActivityTaskFailedEventAttributes(failure=Failure(
                                  message="/home/pat/repo failed: token=abc123",
                                  stack_trace='  File "/home/pat/repo/step.py", line 3\n',
                                  cause=Failure(message="the cause"),
                                  application_failure_info=ApplicationFailureInfo(type="FixtureFailed",
                                                                                  details=details))))
        said = await history.event_json(failed, converter, "/home/pat")
        self.assertEqual((said["eventId"], said["eventType"]), ("5", "EVENT_TYPE_ACTIVITY_TASK_FAILED"))
        failure = said["activityTaskFailedEventAttributes"]["failure"]
        self.assertEqual(failure["message"], "~/repo failed: token=" + endings.HIDDEN)
        self.assertIn("~/repo/step.py", failure["stackTrace"])
        self.assertEqual(failure["cause"]["message"], "the cause")
        self.assertEqual(failure["applicationFailureInfo"]["type"], "FixtureFailed")
        self.assertEqual(failure["applicationFailureInfo"]["details"]["payloads"][0], {"kind": "fixture"})
        unknown = Payload(metadata={"encoding": b"binary/unknown"}, data=b"\x00\x01")
        signaled = HistoryEvent(event_id=6, event_type=EventType.EVENT_TYPE_WORKFLOW_EXECUTION_SIGNALED,
                                workflow_execution_signaled_event_attributes=WorkflowExecutionSignaledEventAttributes(
                                    signal_name="event", input=Payloads(payloads=[unknown])))
        kept = await history.event_json(signaled, converter, "/home/pat")
        self.assertEqual(kept["workflowExecutionSignaledEventAttributes"]["input"]["payloads"][0],
                         json_format.MessageToDict(unknown))  # as Temporal holds it


class TheFormatAsAService(unittest.TestCase):
    def test_a_module_run_as_a_service_writes_the_format(self):
        ran = subprocess.run([sys.executable, "-m", "engine.logsetup", "tests.servicefixture", "said"], cwd=ENGINE,
                             capture_output=True, text=True)
        self.assertEqual(ran.returncode, 1, ran.stderr)  # its uncaught exception
        self.assertEqual(ran.stdout, "")  # what it printed is in the log, as records
        said = [json.loads(line) for line in ran.stderr.splitlines()]  # every line a record of the format
        picked = [(s["logger"], s["level"], s["message"]) for s in said if s["logger"] != logsetup.CORE]
        self.assertEqual(picked[:3], [("stdout", "info", "said"), ("stderr", "info", "a routine line on stderr"),
                                      ("fixture", "warning", "a warning it logged")])
        uncaught = [s for s in said if s["logger"] == "uncaught"]
        self.assertEqual([s["level"] for s in uncaught], ["critical"])
        self.assertIn("RuntimeError", uncaught[0]["exception"])

    def test_a_records_temporal_context_is_read_from_what_temporal_put_on_it(self):
        flow = logging.makeLogRecord({"msg": "m", "temporal_workflow": {"workflow_id": "flow/x", "run_id": "e-1"}})
        self.assertEqual(logsetup.temporal_context(flow), {"workflow": "flow/x", "execution": "e-1"})
        act = logging.makeLogRecord({"msg": "m", "temporal_activity": {
            "workflow_id": "flow/x", "workflow_run_id": "e-2", "activity_type": "flow_next", "attempt": 3}})
        self.assertEqual(logsetup.temporal_context(act), {"workflow": "flow/x", "execution": "e-2",
                                                          "activity": "flow_next", "attempt": 3})
        self.assertIsNone(logsetup.temporal_context(logging.makeLogRecord({"msg": "m"})))


if __name__ == "__main__":
    unittest.main()
