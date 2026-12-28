"""The Desk's live wiring (engine/live.py, docs/designs/modules.md, the live module): its producer over the kept
readings, the reads it declares, the change notices that reach its hub, the `/live` route, the API's stream with the
CLI's `watch`, and the hub's measures in every face. Time and timers are the module's fakes; nothing sleeps."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import dataclasses
import http.client
import io
import json
import os
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from factory_runtime.live import Beat, Push, Scope, UnknownRead
from factory_runtime.live.core.hub import Hub, Measures
from factory_runtime.live.testing.fakes import FakeClock, FakeProducer, FakeTicker

from engine import cli, live as live_mod, ops, settings as settings_mod, tokens
from engine.desk import pages
from engine.activities import feeds as feed_activities
from engine.factory import stores
from engine.readings import READERS, Reader, Reading, Readings
from engine.settings import EngineSettings
from tests import STATE
from tests.test_desk import Isolated, Served, behind_pages
from tests.test_desk_samples import desk_branches

LIMIT = 10.0  # seconds a test waits on an event before it calls the wait failed: its own bound, never a sleep
BOUND = 60.0  # the liveness bound the fake hub is given


class Wired:
    """Readings and a hub on fakes, wired as the Desk wires them."""

    def __init__(self, readers: dict[str, Reader], background: bool = False) -> None:
        self.ticker, self.clock = FakeTicker(), FakeClock()
        self.readings = Readings(background=background, readers=readers,
                                 kept=lambda kind, reading: self.producer.answer(kind, reading),
                                 on_change=lambda kind, subject: self.hub.changed(kind, subject))
        self.hub, self.producer = live_mod.build(self.readings, lambda: BOUND, self.ticker, self.clock)

    def pushes(self, sub: Any) -> list[Push]:
        return [f for f in sub.take() if isinstance(f, Push)]


class ProducerTest(unittest.TestCase):
    """Test 15."""

    def setUp(self) -> None:
        self.n, self.calls = {"v": 1}, [0]
        self.w = Wired({"t": Reader("t", "the run log", fresh=60, bound=540, local=True),
                        "g": Reader("g", "GitHub", fresh=30, bound=540, scope=Scope.NEEDED)})

        def fetch(key: str | None) -> int:
            self.calls[0] += 1
            if self.n["v"] < 0:
                raise OSError("the run log is locked")
            return self.n["v"]
        self.w.readings.declare("t", fetch)
        self.w.readings.declare("g", lambda key: f"ci of {key}")

    def test_a_change_reads_the_key_again_and_pushes_once_and_an_unchanged_read_pushes_nothing(self):
        sub = self.w.hub.subscribe(["t"], {}, lambda: None)
        [first] = self.w.pushes(sub)
        self.assertEqual(self.calls[0], 1)
        self.n["v"] = 2
        self.w.readings.changed()  # what every action does: the local kinds are read again
        [second] = self.w.pushes(sub)
        self.assertNotEqual(second.version, first.version)
        self.assertEqual(self.calls[0], 2)
        self.w.readings.changed()  # read again, and nothing new
        self.assertEqual(self.w.pushes(sub), [])
        self.assertEqual(self.calls[0], 3)

    def test_a_fresh_kept_key_is_published_to_a_new_viewer_without_a_read(self):
        self.w.readings.read("t")
        sub = self.w.hub.subscribe(["t"], {}, lambda: None)
        self.assertEqual(len(self.w.pushes(sub)), 1)
        self.assertEqual(self.calls[0], 1)  # told as kept: the fetch was not called again

    def test_a_probed_kind_ticks_at_its_tuned_fresh_and_a_local_kind_never(self):
        self.w.readings.tune({"g": {"fresh_seconds": 45}})
        self.w.hub.subscribe(["t", "g:acme/app"], {}, lambda: None)
        self.assertEqual([t.seconds for t in self.w.ticker.running], [45])

    def test_two_ticks_of_a_probe_are_two_reads(self):
        calls = [0]

        def fetch(key: str | None) -> int:
            calls[0] += 1
            return 1
        self.w.readings.declare("g", fetch)
        self.w.hub.subscribe(["g:acme/app"], {}, lambda: None)
        self.assertEqual(calls[0], 1)  # its first viewer: never read, so read
        self.w.ticker.advance(30)
        self.w.ticker.advance(30)
        self.assertEqual(calls[0], 3)  # each tick reads: the tick is the reason, not the value's age

    def test_a_failed_read_is_not_tried_again_by_a_new_viewer_before_fresh(self):
        calls = [0]

        def fetch(key: str | None) -> int:
            calls[0] += 1
            raise OSError("GitHub is down")
        self.w.readings.declare("g", fetch)
        first = self.w.hub.subscribe(["g:acme/app"], {}, lambda: None)
        first.close()
        again = self.w.hub.subscribe(["g:acme/app"], {}, lambda: None)  # a reconnect: a new channel
        self.assertEqual(calls[0], 1)
        self.assertEqual([p.error for p in self.w.pushes(again)], ["GitHub is down"])  # told as kept

    def test_an_event_about_one_subject_reads_only_its_viewed_keys_and_a_kind_with_none_is_not_told(self):
        calls: list[str | None] = []

        def fetch(key: str | None) -> str:
            calls.append(key)
            return f"ci of {key}"
        self.w.readings.declare("g", fetch)
        self.w.hub.subscribe(["g:acme/app", "g:acme/web"], {}, lambda: None)
        changes = self.w.hub.measures().changes
        self.w.readings.stale("g", "acme/app")
        self.assertEqual(calls, ["acme/app", "acme/web", "acme/app"])  # one GitHub call, not one per viewed key
        self.w.readings.stale("t")  # nothing of it kept or being read
        self.assertEqual(self.w.hub.measures().changes, changes + 1)

    def test_a_value_that_nests_readings_pushes_nothing_when_only_their_clocks_moved(self):
        @dataclasses.dataclass
        class View:  # as production's ProductView: readings inside the value
            name: str
            health: Reading[str]
        health = ["up"]
        self.w.readings.declare("g", lambda key: View(key or "", Reading(health[0], time.time(), reader=READERS["production"])))
        sub = self.w.hub.subscribe(["g:acme/app"], {}, lambda: None)
        self.assertEqual(len(self.w.pushes(sub)), 1)
        self.w.ticker.advance(30)  # read again: the nested read_at and age moved, nothing a person reads did
        self.assertEqual(self.w.pushes(sub), [])
        health[0] = "down"
        self.w.ticker.advance(30)
        self.assertEqual(len(self.w.pushes(sub)), 1)

    def test_a_failed_read_is_one_push_with_its_reason_and_keeps_the_last_value(self):
        sub = self.w.hub.subscribe(["t"], {}, lambda: None)
        self.w.pushes(sub)
        self.n["v"] = -1
        self.w.readings.changed()
        [failed] = self.w.pushes(sub)
        self.assertEqual(failed.error, "the run log is locked")
        self.assertEqual(self.w.readings.of("t").peek(None).value, 1)  # the last good value stays
        self.assertEqual(self.w.hub.measures().viewers, 1)  # the subscription is open


class PersonsChangeTest(unittest.TestCase):
    """A person's own change is read before their next page, even while a stream views the key: the hub's read of it
    keeps the key expired until it is kept, and the page waits for that read."""

    def test_a_viewed_key_changed_by_a_person_is_read_to_its_end_before_the_next_page(self):
        w = Wired({"t": Reader("t", "the run log", fresh=60, bound=540, local=True)}, background=True)
        n, go = {"v": 1}, threading.Event()
        go.set()

        def fetch(key: str | None) -> int:
            self.assertTrue(go.wait(LIMIT), "the read was never let go")
            return n["v"]
        w.readings.declare("t", fetch)
        self.assertEqual(w.readings.answering().read("t").value, 1)
        w.hub.subscribe(["t"], {}, lambda: None)  # the page the person acts from keeps its stream open
        go.clear()
        n["v"] = 2
        kept = w.readings.of("t")
        real = kept._wait

        def waiting(key: str | None, seconds: float | None) -> None:  # the next page waits: now the read may end
            go.set()
            real(key, LIMIT)
        kept._wait = waiting  # type: ignore[method-assign]
        self.addCleanup(go.set)
        w.readings.changed()  # the action: expires the key, and the hub reads it again behind the page
        self.assertEqual(w.readings.read("t").value, 2)


class DeclaredTest(unittest.TestCase, Isolated, Served):
    """Test 16."""

    def setUp(self) -> None:
        self.base = self.isolate(self)
        os.environ["FACTORY_ENGINE_STATE"] = str(self.base / "state")
        self.addCleanup(os.environ.__setitem__, "FACTORY_ENGINE_STATE", STATE)
        self.serve(self, EngineSettings(time_zone="UTC", server_port=1))
        self.sign_in()

    def test_the_hub_holds_each_key_to_its_reader_s_scope(self):
        hub = Hub(live_mod.Specs(self.desk.readings), FakeProducer(), FakeTicker(), FakeClock(), lambda: BOUND)
        hub.subscribe(["flows.figures", "flows.figures:7"], {}, lambda: None)  # optional: with and without
        for wrong in ("flow.runs", "fleet:acme/app", "nothing"):
            with self.subTest(wrong), self.assertRaises(UnknownRead):
                hub.subscribe([wrong], {}, lambda: None)

    def test_a_needed_kind_never_drawn_since_the_desk_started_is_read_through_its_fetch(self):
        with mock.patch.object(ops, "fleet", return_value=[]):
            self.desk.readings.declare("flow.runs", lambda key: f"runs of {key}")
            sub = self.desk.hub.subscribe(["flow.runs:local/demo"], {}, lambda: None)
            frames = sub.take()
        self.assertEqual([type(f) for f in frames], [Beat, Push])
        self.assertEqual(self.desk.readings.of("flow.runs").peek("local/demo").value, "runs of local/demo")
        sub.close()

    def test_every_read_a_live_part_names_has_a_declared_fetch_and_one_without_is_refused(self):
        named: set[str] = set()
        for path in sorted(desk_branches()):
            status, _, page = self.get(path)
            if status == 200:
                for reads in re.findall(r'data-live[^>]*data-reads="([^"]*)"', page):
                    named.update(r.split(":", 1)[0] for r in reads.split())
        self.assertIn("engine.state", named)  # a walk that finds nothing proves nothing
        local = {f"github.{k}" for k in ("ci", "prs")}  # the test's Desk reads GitHub in readings of its own
        self.assertEqual({k for k in named - local if not self.desk.readings.of(k).declared_fetch}, set())
        status, _, body = self.get("/live?read=deploy.record:acme/app")  # read only inside production's own read
        self.assertEqual(status, 422)
        self.assertIn("not read by this Desk", body)


class NoticesTest(unittest.TestCase):
    """Test 17."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {stores.STATE_VAR: tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.readings = Readings(background=False, readers={
            "flow.runs": Reader("flow.runs", "the run log", fresh=60, bound=540, local=True, scope=Scope.NEEDED),
            "inbox": Reader("inbox", "the run log", fresh=60, bound=540, local=True),
            "github.ci": Reader("github.ci", "GitHub", fresh=600, bound=540, scope=Scope.NEEDED)})

    def test_a_notice_reaches_the_hub_and_one_with_no_kind_is_every_local_kind(self):
        heard: list[tuple[str, str | None]] = []
        got = threading.Event()

        def changed(kind: str, subject: str | None) -> None:
            heard.append((kind, subject))
            if len(heard) in (1, 3):
                got.set()
        stop = live_mod.Notices(self.readings).listen(changed)
        self.addCleanup(stop)
        stores.announce("flow.runs", "p")
        self.assertTrue(got.wait(LIMIT))
        self.assertEqual(heard, [("flow.runs", "p")])
        got.clear()
        stores.announce()
        self.assertTrue(got.wait(LIMIT))
        self.assertEqual(sorted(heard[1:]), [("flow.runs", None), ("inbox", None)])  # GitHub is told by no notice

    def test_the_workers_interceptor_announces_once_when_an_activity_ends_raising_or_not(self):
        told: list[tuple[str, str]] = []

        class Next:
            def __init__(self, fails: bool) -> None:
                self.fails = fails

            async def execute_activity(self, input: Any) -> str:
                if self.fails:
                    raise RuntimeError("the step failed")
                return "done"

        with mock.patch.object(stores, "announce", lambda kind="", subject="": told.append((kind, subject))):
            for fails in (False, True):
                inbound = live_mod.Announcing().intercept_activity(Next(fails))  # type: ignore[arg-type]
                with contextlib.suppress(RuntimeError):
                    asyncio.run(inbound.execute_activity(mock.Mock()))
        self.assertEqual(told, [("", ""), ("", "")])

    def test_the_feed_activity_announces_each_stale_pair(self):
        from engine import feeds
        from engine.models import FeedRef, FeedResult, FeedState

        async def read(ctx: Any, ref: Any, full: bool) -> tuple[FeedResult, list[Any]]:
            return FeedResult(ok=True, message=""), []
        told: list[tuple[str, str]] = []
        settings = EngineSettings()
        acts = feed_activities.FeedActivities(None, settings, load=lambda: settings)  # type: ignore[arg-type]
        state = FeedState(ref=FeedRef(project_id="o/f", kind="fake"), reconciled_at=1.0,
                          stale=[["deploy.record", "o/f"], ["deploy.releases", "o/f"]])
        with mock.patch.dict(feeds.KINDS, {"fake": feeds.Kind("fake", "a stand-in", subjects=None, read=read)}), \
                mock.patch.object(feed_activities.stores, "announce",
                                  lambda kind="", subject="": told.append((kind, subject))):
            asyncio.run(acts.feed_read(state))
        self.assertEqual(told, [("deploy.record", "o/f"), ("deploy.releases", "o/f")])


class Stream:
    """An open SSE response read frame by frame."""

    def __init__(self, port: int, target: str, headers: dict[str, str]) -> None:
        self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=LIMIT)
        self.conn.request("GET", target, headers={"Host": f"localhost:{port}", **headers})
        self.resp = self.conn.getresponse()

    def frame(self) -> tuple[str, dict[str, Any]]:
        event, data = "", {}
        while True:
            line = self.resp.readline().decode().rstrip("\n")
            if line.startswith("event: "):
                event = line.removeprefix("event: ")
            elif line.startswith("data: "):
                data = json.loads(line.removeprefix("data: "))
            elif not line and event:
                return event, data

    def close(self) -> None:
        self.conn.close()


class RoutesTest(unittest.TestCase, Isolated, Served):
    """Tests 19, 20 and 21."""

    def setUp(self) -> None:
        self.base = self.isolate(self)
        os.environ["FACTORY_ENGINE_STATE"] = str(self.base / "state")
        self.addCleanup(os.environ.__setitem__, "FACTORY_ENGINE_STATE", STATE)
        self.serve(self)
        self.sign_in()
        self.desk.hub, self.desk.producer = live_mod.build(self.desk.readings, lambda: BOUND, FakeTicker(),
                                                           FakeClock())
        self.machines: list[Any] = []
        fleet = mock.patch.object(ops, "fleet", lambda settings: list(self.machines))
        fleet.start()
        self.addCleanup(fleet.stop)

    def token(self, scope: str = "read") -> str:
        return tokens.make(settings_mod.load(), f"watch-{scope}", scope, "person")

    def test_the_desks_live_route_takes_its_cookie_and_refuses_an_unknown_read(self):
        stream = Stream(self.port, "/live?read=fleet", {"Cookie": self.cookie})
        self.addCleanup(stream.close)
        self.assertEqual((stream.resp.status, stream.resp.getheader("Content-Type")), (200, "text/event-stream"))
        event, beat = stream.frame()
        self.assertEqual((event, beat["bound"], beat["every"]), ("beat", BOUND, BOUND / 2))
        self.assertEqual(stream.frame()[0], "read")  # the first read's answer
        self.assertEqual(self.get("/live?read=nothing")[0], 422)
        self.assertNotEqual(self.get("/live?read=fleet", cookie="")[0], 200)  # the Desk's own pages only

    def test_a_first_read_under_way_ends_as_a_push(self):
        behind_pages(self.desk)  # read behind the pages, as the running Desk reads
        go = threading.Event()
        self.addCleanup(go.set)

        def slow(settings: EngineSettings) -> list[Any]:
            go.wait(LIMIT)
            return []
        with mock.patch.object(ops, "fleet", slow):
            stream = Stream(self.port, "/live?read=fleet", {"Cookie": self.cookie})
            self.addCleanup(stream.close)
            self.assertEqual(stream.frame()[0], "beat")  # nothing read yet
            go.set()
            event, push = stream.frame()
        self.assertEqual((event, push["key"], push["error"]), ("read", "fleet", ""))

    def test_closing_the_stream_leaves_the_hub(self):
        settings = self.desk.load_settings()
        opened = self.desk.stream(settings, "desk", {"read": ["fleet"]})
        assert opened.stream is not None
        self.assertEqual(self.desk.hub.measures().viewers, 1)
        opened.stream.close()  # type: ignore[attr-defined]
        self.assertEqual(self.desk.hub.measures().viewers, 0)

    def test_the_api_stream_takes_a_read_token_and_watch_prints_a_beat_then_a_push_after_a_change(self):
        token = self.token()
        stream = Stream(self.port, "/api/v1/live?read=fleet", {"Authorization": f"Bearer {token}"})
        self.addCleanup(stream.close)
        self.assertEqual(stream.frame()[0], "beat")
        self.assertEqual(self.get("/api/v1/live?read=fleet", cookie="")[0], 401)
        self.assertEqual(self.get("/api/v1/live?read=fleet", cookie=self.cookie)[0], 401)  # never the Desk's cookie
        self.assertEqual(self.get("/api/v1/live?read=nothing", cookie="",
                                  headers={"Authorization": f"Bearer {token}"})[0], 422)
        printed: list[dict[str, Any]] = []
        two = threading.Event()

        def shown(text: str, **kw: Any) -> None:
            printed.append(json.loads(text))
            if len(printed) == 2:
                two.set()
        settings = EngineSettings(listen=f"127.0.0.1:{self.port}")
        args = argparse.Namespace(reads=["fleet"], frames=3)
        with mock.patch.dict(os.environ, {cli.TOKEN_VAR: token}), mock.patch.object(cli, "print", shown, create=True):
            watching = threading.Thread(target=cli.cmd_watch, args=(settings, args))
            watching.start()
            self.assertTrue(two.wait(LIMIT))  # the beat and the first answer
            self.machines.append({"id": "m1"})
            self.desk.readings.changed()  # the registry changed: the hub reads it again
            watching.join(LIMIT)
        self.assertEqual([p["event"] for p in printed], ["beat", "read", "read"])
        self.assertNotEqual(printed[1]["version"], printed[2]["version"])

    def test_the_hubs_measures_in_every_face(self):
        token = self.token()
        status, _, body = self.get("/api/v1/engine/live", cookie="", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(status, 200, body)
        data = json.loads(body)["data"]
        self.assertEqual((data["viewers"], data["lag_last"]), (0, None))
        out = io.StringIO()
        settings = EngineSettings(listen=f"127.0.0.1:{self.port}")
        with mock.patch.dict(os.environ, {cli.TOKEN_VAR: token}), contextlib.redirect_stdout(out):
            cli.cmd_live(settings, argparse.Namespace(json=False))
        said = out.getvalue()
        self.assertIn("Streams open: 0", said)
        self.assertIn("From change to page, last / worst: no push yet", said)
        page = self.get("/engine")[2]
        self.assertIn("Live pages", page)
        self.assertIn("no push yet", page)
        self.assertNotRegex(page, r"From change to page, last / worst</td><td[^>]*>0")
        got = io.StringIO()  # the table's generic `get` reaches the same read: the Desk holds it, so it asks the Desk
        with mock.patch.dict(os.environ, {cli.TOKEN_VAR: token}), contextlib.redirect_stdout(got):
            code = asyncio.run(cli.cmd_table(None, settings, argparse.Namespace(command="get", path="/engine/live",
                                                                                values=[])))
        self.assertEqual((code, json.loads(got.getvalue())["data"]["viewers"]), (0, 0))


class MeasuresTextTest(unittest.TestCase):
    """The hub's figures as each face says them, from one table (engine/live.py `measure_rows`)."""

    M = Measures(viewers=3, keys=5, probed=2, changes=7, pushes=11, lag_last=0.44, lag_max=2.05, reconnects=1)

    def test_the_lag_reads_to_a_tenth_of_a_second_last_then_worst_and_the_counts_whole(self):
        # 0.44 -> "0.4"; 2.05 is held as 2.04999… in binary, so Python's .1f gives "2.0"
        lines = cli.measures_lines(dataclasses.asdict(self.M))
        self.assertEqual(lines, ["Streams open: 3", "Reads watched: 5", "Reads checked on a timer: 2",
                                 "Changes heard: 7", "Pushes: 11", "From change to page, last / worst: 0.4 s / 2.0 s",
                                 "Reconnects: 1"])
        html = pages.measures_html(self.M)
        self.assertIn("3 streams watch 5 reads; the last push came 0.4 s after its change.", html)
        cells = re.findall(r"<td[^>]*>(.*?)</td>", html)
        self.assertEqual(list(zip(cells[::2], cells[1::2])), [tuple(line.split(": ", 1)) for line in lines])


if __name__ == "__main__":
    unittest.main()
