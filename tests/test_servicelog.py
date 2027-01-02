"""The service log's one line format and its reader (sfactory/servicelog.py), and the paged read's cursor
(sfactory/pagecursor.py): one JSON record per line, prints as records, newest first across logs, by level, window and
Temporal execution, paging that reaches every record once, lines written outside the format, and cursors no read
wrote. Unit tier: files in a temp folder, no engine."""

import io
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "factory"
sys.path.insert(0, str(PLUGIN))

from sfactory import pagecursor, servicelog  # noqa: E402

T0 = datetime(2027, 1, 2, 4, 0, 0, tzinfo=timezone.utc).timestamp()  # a fixed instant: no clock is read


def record(message: str, at: float, level: int = logging.INFO, name: str = "fixture", **extra) -> str:
    """One line as servicelog writes it: a record made at `at`, `extra` as the Temporal context."""
    made = logging.makeLogRecord({"name": name, "levelno": level, "levelname": logging.getLevelName(level),
                                  "msg": message, "created": at})
    return servicelog.Formatter((lambda r: extra) if extra else None).format(made)


def iso(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="milliseconds")


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def log(self, name: str, *lines: str, tail: str = "") -> Path:
        path = self.dir / f"{name}.log"
        path.write_text("".join(line + "\n" for line in lines) + tail)
        return path

    def messages(self, page: servicelog.Page) -> list[str]:
        return [line.message for line in page.lines]


class TheFormat(Folder):
    def test_a_record_is_one_json_line_with_its_time_level_logger_and_traceback(self):
        try:
            raise RuntimeError("it broke")
        except RuntimeError:
            exc_info = sys.exc_info()
        made = logging.makeLogRecord({"name": "engine.desk", "levelno": logging.ERROR, "levelname": "ERROR",
                                      "msg": "a page %s", "args": ("failed",), "created": T0, "exc_info": exc_info})
        line = servicelog.Formatter().format(made)
        self.assertNotIn("\n", line)
        said = json.loads(line)
        self.assertEqual(said["ts"], "2027-01-02T04:00:00.000+00:00")
        self.assertEqual(said["level"], "error")
        self.assertEqual(said["logger"], "engine.desk")
        self.assertEqual(said["message"], "a page failed")
        self.assertIn("Traceback", said["exception"])
        self.assertIn("RuntimeError: it broke", said["exception"])

    def test_the_context_adds_its_temporal_work_and_leaves_empty_keys_out(self):
        work = {"workflow": "flow/o/r/p/task-1", "execution": "e-1", "activity": None, "attempt": 2}
        said = json.loads(servicelog.Formatter(lambda r: work).format(logging.makeLogRecord({"msg": "m"})))
        self.assertEqual((said["workflow"], said["execution"], said["attempt"]), ("flow/o/r/p/task-1", "e-1", 2))
        self.assertNotIn("activity", said)
        plain = json.loads(servicelog.Formatter(lambda r: None).format(logging.makeLogRecord({"msg": "m"})))
        for key in servicelog.CONTEXT_KEYS + ("exception",):
            self.assertNotIn(key, plain)

    def test_what_a_service_prints_becomes_a_record_per_line(self):
        out = io.StringIO()
        logger = logging.getLogger("test_servicelog.printed")
        logger.propagate = False
        logger.setLevel(logging.DEBUG)
        written = servicelog.handler(out)
        logger.addHandler(written)
        self.addCleanup(logger.removeHandler, written)
        printed = servicelog._Printed(logger, logging.WARNING, io.StringIO())
        printed.write("a\nb")
        printed.write("c\n")
        printed.write("\n")  # a blank line is no record
        printed.write("d")
        printed.flush()
        said = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([s["message"] for s in said], ["a", "bc", "d"])
        self.assertEqual({s["level"] for s in said}, {"warning"})
        self.assertEqual({s["logger"] for s in said}, {"test_servicelog.printed"})

    def test_each_threads_print_is_its_own_record_with_its_own_context(self):
        """print writes its text and its newline apart: two threads printing at once never make one record of both,
        and each record carries the context of the thread that wrote it."""
        out = io.StringIO()
        logger = logging.getLogger("test_servicelog.threads")
        logger.propagate = False
        written = servicelog.handler(out, lambda r: {"workflow": threading.current_thread().name})
        logger.addHandler(written)
        self.addCleanup(logger.removeHandler, written)
        printed = servicelog._Printed(logger, logging.WARNING, io.StringIO())
        a_wrote, b_wrote, a_ended = threading.Event(), threading.Event(), threading.Event()

        def a() -> None:
            printed.write("from a")
            a_wrote.set()
            b_wrote.wait()
            printed.write("\n")
            a_ended.set()

        def b() -> None:
            a_wrote.wait()
            printed.write("from b")  # between a's text and a's newline
            b_wrote.set()
            a_ended.wait()
            printed.write("\n")
        threads = [threading.Thread(target=a, name="A"), threading.Thread(target=b, name="B")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        said = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([(s["message"], s["workflow"]) for s in said], [("from a", "A"), ("from b", "B")])

    def test_a_module_run_through_the_service_entry_writes_the_format(self):
        """`python -m sfactory.servicelog MODULE ARG…` (the fleet agent's service, sfactory/engine.py factory_argv):
        the module runs as `python -m` runs it, with its own argv, and what it prints and logs are records."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / "printer.py").write_text(
            "import logging, sys\nprint('printed', sys.argv[1:])\nlogging.getLogger('printer').warning('warned')\n")
        env = {**os.environ, "PYTHONPATH": os.pathsep.join((str(PLUGIN), tmp.name))}
        done = subprocess.run([sys.executable, "-m", "sfactory.servicelog", "printer", "a", "b"], cwd=tmp.name,
                              env=env, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr)
        said = [json.loads(line) for line in done.stderr.splitlines()]
        self.assertEqual([(s["logger"], s["level"], s["message"]) for s in said],
                         [("stdout", "info", "printed ['a', 'b']"), ("printer", "warning", "warned")])


class TheReader(Folder):
    def test_newest_first_across_logs_by_time(self):
        logs = {"desk": self.log("desk", record("d1", T0 + 1), record("d3", T0 + 3)),
                "worker-b1": self.log("worker-b1", record("w2", T0 + 2), record("w4", T0 + 4))}
        page = servicelog.read(logs, per=10)
        self.assertEqual(self.messages(page), ["w4", "d3", "w2", "d1"])
        self.assertEqual([line.service for line in page.lines], ["worker-b1", "desk", "worker-b1", "desk"])
        self.assertEqual(page.lines[0].ts, iso(T0 + 4))
        self.assertIsNone(page.next)

    def walk(self, logs: dict[str, Path], per: int, between=None) -> list[list[str]]:
        pages, cursor = [], None
        while True:
            page = servicelog.read(logs, per=per, cursor=cursor)
            pages.append(self.messages(page))
            if page.next is None:
                return pages
            cursor = page.next
            if between is not None:
                logs = between(logs) or logs
                between = None

    def test_every_record_is_reached_once_page_by_page(self):
        a = self.log("a", *(record(f"a{n}", T0 + n) for n in (1, 3, 5, 7)))
        b = self.log("b", *(record(f"b{n}", T0 + n) for n in (2, 4, 6)))
        logs = {"a": a, "b": b}

        def appended(_logs):
            with a.open("a") as f:
                f.write(record("late", T0 + 99) + "\n")
        pages = self.walk(logs, 3, appended)
        self.assertEqual([len(p) for p in pages], [3, 3, 1])
        self.assertEqual([m for p in pages for m in p], ["a7", "b6", "a5", "b4", "a3", "b2", "a1"])
        # a third log appears and one goes while the pages are walked: the new one's records never show (it holds
        # only newer ones), the gone one's stop, and nothing fails
        logs = {"a": self.log("a", *(record(f"a{n}", T0 + n) for n in (1, 3, 5, 7))), "b": b}
        first = servicelog.read(logs, per=3)
        self.assertEqual(self.messages(first), ["a7", "b6", "a5"])
        c = self.log("c", record("c0", T0), record("c8", T0 + 8))
        b.unlink()
        rest, cursor = [], first.next
        while cursor:
            page = servicelog.read({"a": logs["a"], "c": c}, per=3, cursor=cursor)
            rest.extend(self.messages(page))
            cursor = page.next
        self.assertEqual(rest, ["a3", "a1"])

    def test_level_window_and_execution_narrow_the_records(self):
        logs = {"w": self.log("w", record("info", T0 + 1, execution="e1"),
                              record("warned", T0 + 2, logging.WARNING, execution="e2"), "a crash's own line",
                              record("erred", T0 + 3, logging.ERROR, execution="e1"))}
        self.assertEqual(self.messages(servicelog.read(logs, per=10, least="warning")),
                         ["erred", "a crash's own line", "warned"])
        since = datetime.fromtimestamp(T0 + 2, timezone.utc)
        until = datetime.fromtimestamp(T0 + 2.5, timezone.utc)
        self.assertEqual(self.messages(servicelog.read(logs, per=10, since=since, until=until)),
                         ["a crash's own line", "warned"])  # the loose line takes the time of the record before it
        self.assertEqual(self.messages(servicelog.read(logs, per=10, executions=frozenset({"e1"}))),
                         ["erred", "info"])
        early = {"x": self.log("x", "no record before me", record("r", T0 + 1))}
        before_all = datetime.fromtimestamp(T0, timezone.utc)
        self.assertEqual(self.messages(servicelog.read(early, per=10, since=before_all)), ["r"])  # no time: no window
        self.assertEqual(self.messages(servicelog.read(early, per=10)), ["r", "no record before me"])
        self.assertEqual(self.messages(servicelog.read(early, per=10, until=until)), ["r"])  # no time: no window
        with self.assertRaises(servicelog.BadLevel) as refused:
            servicelog.read(logs, per=10, least="loud")
        self.assertEqual(str(refused.exception), "level: one of " + ", ".join(servicelog.LEVELS))

    def test_lines_outside_the_format_are_one_record_at_the_time_before_them(self):
        logs = {"w": self.log("w", "raw at the start", record("first", T0 + 1), "\x1b[31mred\x1b[0m line",
                              "second raw", record("last", T0 + 2))}
        lines = servicelog.read(logs, per=10).lines
        self.assertEqual([line.message for line in lines],
                         ["last", "red line\nsecond raw", "first", "raw at the start"])
        loose = lines[1]
        self.assertEqual(loose.ts, iso(T0 + 1))
        self.assertIsNone(loose.level)
        self.assertIsNone(lines[3].ts)
        self.assertIsNone(lines[3].level)

    def test_a_json_line_the_format_did_not_write_is_a_loose_line(self):
        """A line is a record only when its `ts` is an ISO time with its zone: another JSON logger's line (a child
        that inherited the output) is a loose line, at any window, and a record is placed by its time, whatever zone
        it is written in."""
        foreign = ['{"ts": "yesterday", "level": "info", "message": "not iso"}',
                   '{"ts": "2027-01-02T04:00:01.500", "level": "info", "message": "no zone"}']
        logs = {"a": self.log("a", record("a1", T0 + 1), *foreign, record("a4", T0 + 4)),
                "b": self.log("b", '{"ts": "2027-01-02T06:00:03+02:00", "level": "info", "message": "zoned"}')}
        lines = servicelog.read(logs, per=10).lines
        self.assertEqual([line.message for line in lines], ["a4", "zoned", "\n".join(foreign), "a1"])
        loose = lines[2]
        self.assertEqual((loose.ts, loose.level), (iso(T0 + 1), None))  # the time of the record before it
        since, until = (datetime.fromtimestamp(T0 + at, timezone.utc) for at in (0.5, 3.5))
        self.assertEqual(self.messages(servicelog.read(logs, per=10, since=since, until=until)),
                         ["zoned", "\n".join(foreign), "a1"])

    def test_a_log_emptied_or_cut_shorter_between_pages_is_read_from_its_new_end(self):
        a = self.log("a", *(record(f"a{n}", T0 + n) for n in (1, 3, 5, 7)))
        b = self.log("b", *(record(f"b{n}", T0 + n) for n in (2, 4, 6)))
        first = servicelog.read({"a": a, "b": b}, per=3)
        self.assertEqual(self.messages(first), ["a7", "b6", "a5"])
        self.log("a", record("a1", T0 + 1))  # rotated by hand: cut to its first record
        self.log("b")  # emptied
        rest, cursor = [], first.next
        while cursor:
            page = servicelog.read({"a": a, "b": b}, per=3, cursor=cursor)
            rest.extend(self.messages(page))
            cursor = page.next
        self.assertEqual(rest, ["a1"])  # nothing answered twice, and no error

    def test_a_cursor_of_this_read_whose_ends_are_not_bytes_is_refused(self):
        logs = {"desk": self.log("desk", record("d1", T0 + 1))}
        for ends in ({"desk": "x"}, {"desk": -1}, {"desk": True}, "x", None):
            with self.subTest(ends=ends), self.assertRaises(pagecursor.BadCursor) as refused:
                servicelog.read(logs, per=10, cursor=pagecursor.encode(servicelog.READ, {"ends": ends}))
            self.assertIn("give the `next` its page answered", str(refused.exception))

    def test_a_line_still_being_written_is_left_for_a_later_read(self):
        logs = {"w": self.log("w", record("whole", T0 + 1), tail=record("half", T0 + 2)[:10])}
        self.assertEqual(self.messages(servicelog.read(logs, per=10)), ["whole"])
        empty = {"e": self.log("e")}
        self.assertEqual(servicelog.read(empty, per=10), servicelog.Page([], None))


class TheCursor(unittest.TestCase):
    def test_a_cursor_is_refused_when_no_read_wrote_it(self):
        real = pagecursor.encode("logs", {"ends": {"desk": 1234, "worker-b1": 99}})
        self.assertEqual(pagecursor.decode(real, "logs"), {"of": "logs", "ends": {"desk": 1234, "worker-b1": 99}})
        for bad in ("not-a-cursor", "MTIz", real[:-4], pagecursor.encode("run-history", {"token": ""})):
            with self.subTest(bad=bad), self.assertRaises(pagecursor.BadCursor) as refused:
                pagecursor.decode(bad, "logs")
            self.assertIn("give the `next` its page answered", str(refused.exception))


if __name__ == "__main__":
    unittest.main()
