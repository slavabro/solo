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
import itertools
import json
import os
import re
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, unquote
from typing import Any
from unittest import mock

from factory_runtime.live import Beat, Push, ReadSpec, Scope, Still, UnknownRead
from factory_runtime.live.core.hub import Hub, Measures
from factory_runtime.live.testing.fakes import FakeClock, FakeProducer, FakeTicker
from factory_runtime.live.testing.conformance import WAIT_LIMIT

from engine import cli, live as live_mod, ops, readings as readings_mod, registry, schedules, settings as settings_mod, tokens
from engine.desk import pages, repos
from engine.activities import feeds as feed_activities
from engine.factory import agentsession, install, runlog, stores, ui, ui_fmt, usage
from engine.readings import READERS, Reader, Reading, Readings
from engine.settings import EngineSettings
from tests import STATE
from tests.test_desk import Isolated, Served, behind_pages, reads_ended
from tests.repo_fixture import git, make_repo
from tests.test_desk_samples import desk_branches

ACME = lambda scope: scope.startswith("acme/")  # noqa: E731 — the scopes the fakes' "g" has: acme's projects
BOUND = 60.0  # the liveness bound the fake hub is given


class Wired:
    """Readings and a hub on fakes, wired as the Desk wires them."""

    def __init__(self, readers: dict[str, Reader], background: bool = False, versioned: bool = False) -> None:
        self.ticker, self.clock = FakeTicker(), FakeClock()
        self.readings = Readings(background=background, readers=readers,
                                 kept=lambda kind, reading: self.producer.answer(kind, reading),
                                 on_change=lambda kind, subject: self.hub.changed(kind, subject),
                                 version=live_mod.version if versioned else lambda reading: "")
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
        self.w.readings.declare("g", lambda key: f"ci of {key}", ACME)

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

    def test_every_kind_is_read_again_at_its_tuned_fresh_local_or_not(self):
        self.w.readings.tune({"g": {"fresh_seconds": 45}})
        self.w.hub.subscribe(["t", "g:acme/app"], {}, lambda: None)
        self.assertEqual(sorted(t.seconds for t in self.w.ticker.running), [45, 60])

    def test_a_local_change_no_notice_told_reaches_the_page_at_the_next_re_read(self):
        """A schedule's workflow, a run ending on another machine: the engine's state moved and nothing announced it."""
        sub = self.w.hub.subscribe(["t"], {}, lambda: None)
        [first] = self.w.pushes(sub)
        self.n["v"] = 2  # changed, and no notice
        self.w.ticker.advance(59)
        self.assertEqual(self.w.pushes(sub), [])
        self.w.ticker.advance(1)  # the reader's fresh: read again
        [second] = self.w.pushes(sub)
        self.assertNotEqual(second.version, first.version)

    def test_a_re_read_that_found_nothing_new_moves_the_page_s_stale_at_without_a_redraw(self):
        now = [1_795_000_000.0]  # the read's own clock, moved by the test with the ticker: never the real one
        with mock.patch.object(time, "time", lambda: now[0]):
            sub = self.w.hub.subscribe(["t"], {}, lambda: None)
            [first] = self.w.pushes(sub)
            now[0] += 60
            self.w.ticker.advance(60)  # read again: the same value, read 60 s later
            [still] = [f for f in sub.take() if isinstance(f, Still)]
        assert first.as_of is not None and first.stale_at is not None
        self.assertEqual((still.version, still.as_of, still.stale_at),
                         (first.version, first.as_of + 60, first.stale_at + 60))

    def test_a_page_drawn_while_its_read_is_stale_is_owed_the_fresh_answer(self):
        """A page that says "Stale" draws the stale answer's version, so the fresh read its stale value starts is a
        push that redraws it, never only new times under a part that goes on saying Stale."""
        now = [1_795_000_000.0]
        w = Wired({"t": Reader("t", "the run log", fresh=60, bound=540, local=True)}, versioned=True)
        w.readings.declare("t", lambda key: 1)
        with mock.patch.object(time, "time", lambda: now[0]):
            kept = w.readings.read("t")  # current: drawn with the version it was kept with
            self.assertEqual(kept.version, w.readings.of("t").peek(None).version)
            now[0] += 60 + 540 + 1  # past fresh and the bound, with no new answer (its refresh hangs)
            drawn = w.readings.of("t").drawn(w.readings.of("t").peek(None))
            self.assertTrue(drawn.stale())
            self.assertNotEqual(drawn.version, kept.version)
            sub = w.hub.subscribe(["t"], {"t": drawn.version}, lambda: None)  # the page, drawn stale
            self.assertEqual([p.version for p in w.pushes(sub)], [kept.version])  # the fresh read: a redraw

    def test_two_ticks_of_a_probe_are_two_reads(self):
        calls = [0]

        def fetch(key: str | None) -> int:
            calls[0] += 1
            return 1
        self.w.readings.declare("g", fetch, ACME)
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
        self.w.readings.declare("g", fetch, ACME)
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
        self.w.readings.declare("g", fetch, ACME)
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
        clock = itertools.count(1.0)  # each read's own read_at, sure to move between two reads
        self.w.readings.declare("g", lambda key: View(key or "", Reading(health[0], next(clock), reader=READERS["production"])),
                                ACME)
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
            self.assertTrue(go.wait(WAIT_LIMIT), "the read was never let go")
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
            real(key, WAIT_LIMIT)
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

    def test_no_declared_reader_is_without_a_period_or_a_scope_rule(self):
        """Every kind the Desk reads is read again while viewed at its reader's fresh, local or not, and one that takes
        a scope says which exist: a reader added later without them is refused where it is declared."""
        specs, declared = live_mod.Specs(self.desk.readings), []
        for kind, reader in READERS.items():
            kept = self.desk.readings.of(kind)
            if not kept.declared_fetch:
                continue
            declared.append(kind)
            spec = specs(kind)
            with self.subTest(kind):
                self.assertEqual(spec.reread_every, kept.fresh)
                self.assertGreater(spec.reread_every, 0)
                self.assertEqual(spec.accepts is None, reader.scope == Scope.NONE)
        self.assertIn("engine.state", declared)  # local ones too: never only on a notice
        self.assertIn("flow.runs", declared)
        readings = Readings(background=False, readers={"x": Reader("x", "y", fresh=1, scope=Scope.NEEDED)})
        with self.assertRaises(ValueError):
            readings.declare("x", lambda key: 1)  # a scope and no rule of which exist
        with self.assertRaises(ValueError):
            ReadSpec("x", None)  # type: ignore[arg-type]

    def test_a_needed_kind_never_drawn_since_the_desk_started_is_read_through_its_fetch(self):
        with mock.patch.object(ops, "fleet", return_value=[]):
            self.desk.readings.declare("flow.runs", lambda key: f"runs of {key}", lambda scope: scope == "local/demo")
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
                    named.update(unquote(r.rsplit("@", 1)[0]).split(":", 1)[0] for r in reads.split())  # key@version
        self.assertIn("engine.state", named)  # a walk that finds nothing proves nothing
        local = {f"github.{k}" for k in ("ci", "prs")}  # the test's Desk reads GitHub in readings of its own
        self.assertEqual({k for k in named - local if not self.desk.readings.of(k).declared_fetch}, set())
        status, _, body = self.get("/live?read=deploy.record:acme/app")  # read only inside production's own read
        self.assertEqual(status, 422)
        self.assertIn("not read by this Desk", body)


class ScopesTest(unittest.TestCase, Isolated, Served):
    """A client names a read's scope; only one that exists now (a served project, a configured checkout, a number of
    days) is subscribed, and nothing is read or kept for any other."""

    def setUp(self) -> None:
        self.base = self.isolate(self)
        os.environ["FACTORY_ENGINE_STATE"] = str(self.base / "state")
        self.addCleanup(os.environ.__setitem__, "FACTORY_ENGINE_STATE", STATE)
        self.checkout = (self.base / "app").resolve()
        self.settings = EngineSettings(time_zone="UTC", server_port=1, repos=(str(self.checkout),))
        self.serve(self, self.settings)
        self.sign_in()
        self.ran: list[Path] = []
        reads = mock.patch.dict(repos.READS, {"ci": lambda root: self.ran.append(root) or "ok"})
        reads.start()
        self.addCleanup(reads.stop)
        self.desk.github = repos.GitHub(self.desk.readings, background=False,
                                        roots=lambda: self.settings.repo_paths())  # as the running Desk makes it

    def test_a_scope_that_does_not_exist_is_refused_with_422_and_no_fetch_runs(self):
        token = tokens.make(settings_mod.load(), "watch", "read", "person")
        bearer = {"Authorization": f"Bearer {token}"}
        for wrong in ("github.ci:/tmp", "github.ci:/", "costs:x", "costs:0", "flows.figures:-7", "flow.runs:/etc",
                      "flow.usage:acme/nothing|7"):
            with self.subTest(wrong):
                status, _, body = self.get(f"/api/v1/live?read={quote(wrong)}", cookie="", headers=bearer)
                self.assertEqual(status, 422, body)
        self.assertEqual(self.ran, [])
        self.assertEqual(self.desk.readings.of("github.ci").keys(), [])  # nothing kept for a refused key
        self.assertEqual(self.desk.hub.measures().keys, 0)
        costs: list[str | None] = []  # the costs fetch, faked as GitHub's is: no real session record is read
        self.desk.readings.declare("costs", lambda key: costs.append(key) or "spend", readings_mod.is_days)
        sub = self.desk.hub.subscribe([f"github.ci:{self.checkout}", "costs:7"], {}, lambda: None)  # these exist
        self.addCleanup(sub.close)
        self.assertEqual((self.ran, costs), ([self.checkout], ["7"]))

    def test_a_subscribe_reads_no_repo_to_tell_which_projects_exist(self):
        """Which projects exist comes from the kept frame, which every page reads: a tab naming four reads per project
        runs no git at all to subscribe, however many projects there are."""
        frame = ops.FrameState(("acme/app", "acme/web", "acme/api"))
        with mock.patch.object(ops, "frame_state", lambda settings: frame):
            self.desk.readings.read("frame")  # what every page does
        kinds = ("ci.snapshot", "backlog.counts", "flow.steps", "flow.runs")
        for kind in kinds:
            kept = self.desk.readings.of(kind)
            kept.declare(lambda key: f"read {key}", kept._exists)  # the Desk's own rule of which exist, kept
        keys = [f"{kind}:{project}" for kind in kinds for project in frame.projects]
        refused = AssertionError("a repo was read during a subscribe")
        with mock.patch.object(schedules, "read_committed", side_effect=refused), \
                mock.patch.object(ops, "ci_projects", side_effect=refused):
            sub = self.desk.hub.subscribe(keys, {}, lambda: None)
            self.addCleanup(sub.close)
            with self.assertRaises(UnknownRead):
                self.desk.hub.subscribe(["flow.runs:acme/gone"], {}, lambda: None)
        self.assertEqual(self.desk.hub.measures().keys, len(keys))


class LiveMarkupTest(unittest.TestCase):
    """What makes a page live is the part `ui.live` draws, never the words in its text; a page says no state it is not
    in; a page that cannot be fetched again draws its parts plain."""

    def test_a_page_is_live_by_its_part_never_by_the_words_data_live_in_its_text(self):
        read = Reading("x", time.time(), reader=READERS["fleet"], wire="fleet", version="v1")
        self.assertTrue(ui.is_live(pages.live_region("now", [read], "<p>3 machines.</p>")))
        for text in ("<pre>&lt;div data-live&gt; a kept diff</pre>", "<p>the attribute data-live, named</p>",
                     ui.live_state(60, shown="stale", at=time.time()),  # the design page's samples: data-live-at
                     pages.live_region("now", [], "<p>drawn before its readings</p>")):  # plain: no stream
            self.assertFalse(ui.is_live(text), text)

    def test_a_parts_read_time_names_its_key_so_a_re_read_that_found_nothing_new_moves_it_in_place(self):
        read = Reading("x", 1_795_000_000.0, reader=READERS["fleet"], wire="fleet", version="v1")
        for drawn in (pages.as_of(read), pages.shown(read, "x"), pages.read_note(read, "Machines")):
            self.assertIn('data-clock data-read="fleet">', drawn)  # regions.js moves it on a `still` of `fleet`

    def test_the_page_state_is_drawn_hidden_so_a_page_without_its_script_says_none(self):
        drawn = ui.live_state(60)
        states = re.findall(r'<span data-state="(\w+)"([^>]*)>', drawn)
        self.assertEqual([s for s, _ in states], [s for s, _, _ in ui.STATES])
        self.assertEqual([s for s, attrs in states if "hidden" not in attrs], [])  # not even Connecting…

    def test_the_join_code_page_is_plain_and_the_fleet_page_names_its_read(self):
        settings = EngineSettings(time_zone="UTC")
        now = time.time()
        read = Reading([], now, reader=READERS["fleet"], wire="fleet", version="v1")
        code = {"valid_minutes": 10, "command": "factory fleet join ABCD-1234"}
        once = pages.fleet_page(settings, [], "", now, code)  # the answer to its POST, no-store: never fetched again
        self.assertNotIn("data-live", once)
        self.assertIn('class="live-plain" id="live-fleet-now"', once)
        page = pages.fleet_page(settings, [], "", now, None, read=read)
        self.assertIn('data-reads="fleet@v1"', page)


class OneOwnerTest(unittest.TestCase):
    """Rules the review found written twice or thrice, each now in one place its callers use."""

    def test_a_desk_on_every_interface_is_reached_on_loopback_by_the_probe_and_the_cli_alike(self):
        from engine.desk import server as desk
        self.assertEqual([desk.local_host(h) for h in ("0.0.0.0", "::", "10.0.0.5", "localhost")],
                         ["127.0.0.1", "127.0.0.1", "10.0.0.5", "localhost"])
        asked: list[str] = []

        class Refused(http.client.HTTPConnection):
            def __init__(self, host: str, *a: Any, **kw: Any) -> None:
                asked.append(host)
                raise OSError("nothing listens")
        settings = EngineSettings(time_zone="UTC", listen="0.0.0.0:8245")
        with mock.patch.object(http.client, "HTTPConnection", Refused), \
                mock.patch.object(tokens, "cli_token", lambda s: "t"), contextlib.suppress(OSError, SystemExit):
            cli.api_get(settings, "/api/v1/engine/live")
        with mock.patch.object(http.client, "HTTPConnection", Refused), contextlib.suppress(OSError):
            desk.probe(8245, 1.0, "0.0.0.0")
        self.assertEqual(asked, ["127.0.0.1", "127.0.0.1"])

    def test_a_compound_keys_subject_is_its_first_part(self):
        from engine import readings
        self.assertEqual([readings.key_subject(k) for k in ("acme/app|7", "acme/app", "", None)],
                         ["acme/app", "acme/app", "", ""])


class FleetSilenceTest(unittest.TestCase, Isolated, Served):
    """A machine that stops reporting writes nothing, so no notice comes: the fleet's re-read at its fresh finds it
    silent (its state is part of the read), and an open Fleet page is pushed and redrawn saying so."""

    def setUp(self) -> None:
        self.base = self.isolate(self)
        os.environ["FACTORY_ENGINE_STATE"] = str(self.base / "state")
        self.addCleanup(os.environ.__setitem__, "FACTORY_ENGINE_STATE", STATE)
        self.serve(self, EngineSettings(time_zone="UTC", server_port=1))
        self.sign_in()
        self.ticker = FakeTicker()
        self.desk.hub, self.desk.producer = live_mod.build(self.desk.readings, lambda: BOUND, self.ticker, FakeClock())
        self.now = [time.time()]
        clock = mock.patch.object(time, "time", lambda: self.now[0])
        clock.start()
        self.addCleanup(clock.stop)
        at = datetime.fromtimestamp(self.now[0], timezone.utc).isoformat()
        machines = [registry.Machine("lab", "Lab box", ("ci",), at, at, {"cores": 4, "load": 0.5})]
        fleet = mock.patch.object(ops, "fleet", lambda settings: machines)
        fleet.start()
        self.addCleanup(fleet.stop)

    def test_a_machine_falling_silent_reaches_an_open_fleet_page(self):
        sub = self.desk.hub.subscribe(["fleet"], {}, lambda: None)
        self.addCleanup(sub.close)
        [first] = [f for f in sub.take() if isinstance(f, Push)]
        self.assertIn("all reporting", self.get("/fleet")[2])
        self.now[0] += READERS["machine.report"].stale + 1  # past its limit, and nothing written
        self.ticker.advance(self.desk.readings.of("fleet").fresh)
        [silent] = [f for f in sub.take() if isinstance(f, Push)]
        self.assertNotEqual(silent.version, first.version)
        page = self.get("/fleet")[2]
        self.assertIn("Silent since", page)
        self.assertNotIn("all reporting", page)


REAL_DATETIME = datetime  # the clock's own, before a test moves it


class _AnyDatetime(type):
    """A moved datetime class that still takes every datetime as one of its own (`isinstance`), so a module that
    checks a value made by the real class reads it as before."""

    def __instancecheck__(cls, obj: object) -> bool:
        return isinstance(obj, REAL_DATETIME)

    def __subclasscheck__(cls, sub: type) -> bool:
        return issubclass(sub, REAL_DATETIME)


@contextlib.contextmanager
def moved_clock(offset: list[float]) -> Any:
    """The wall clock `offset[0]` seconds on from the real one, everywhere the factory reads it: `time.time`, and
    `datetime.now` in every engine, factory and runtime module however it imported it (the class, or the module)."""
    real_time = time.time

    class Moved(REAL_DATETIME, metaclass=_AnyDatetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return REAL_DATETIME.now(tz) + timedelta(seconds=offset[0])

        @classmethod
        def today(cls) -> datetime:
            return cls.now()

    import datetime as datetime_module
    import sys
    import types

    proxy = types.ModuleType("datetime")
    proxy.__dict__.update(vars(datetime_module))
    proxy.datetime = Moved  # type: ignore[attr-defined]
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(time, "time", lambda: real_time() + offset[0]))
        for name, module in list(sys.modules.items()):
            if module is None or not name.startswith(("engine", "sfactory", "factory_runtime")):
                continue
            for attr, value in list(vars(module).items()):
                if value is REAL_DATETIME:
                    stack.enter_context(mock.patch.object(module, attr, Moved))
                elif value is datetime_module:
                    stack.enter_context(mock.patch.object(module, attr, proxy))
        yield


class _Nothing:
    """An empty listing of Temporal's (schedules, workflows)."""

    def __aiter__(self) -> "_Nothing":
        return self

    async def __anext__(self) -> Any:
        raise StopAsyncIteration


class _Handle:
    def __init__(self, engine: "_Engine", workflow: str) -> None:
        self.engine, self.workflow = engine, workflow

    async def describe(self) -> Any:
        from temporalio.client import WorkflowExecutionStatus
        from temporalio.service import RPCError, RPCStatusCode

        if self.workflow in self.engine.rollouts:  # a rollout that runs, where it is kept in its memo
            progress = self.engine.rollouts[self.workflow]

            async def memo_value(key: str, default: Any = None, type_hint: Any = None) -> Any:
                return progress if key == "progress" else default
            return argparse.Namespace(status=WorkflowExecutionStatus.RUNNING, memo_value=memo_value)
        if self.workflow != self.engine.workflow:
            raise RPCError("not found", RPCStatusCode.NOT_FOUND, b"")
        return self.engine.described

    async def query(self, name: str) -> dict[str, Any]:
        return {}  # a feed that has said nothing yet


class _Record:
    """A product's deploy record that takes requests and pauses, with fixed facts: one production instance on the lab
    machine, joined and last checked in at `seen`, which runs the one release it deployed then; none paused."""

    can = frozenset({"request", "pause", "join"})

    def __init__(self, seen: str) -> None:
        self.seen = seen

    def entries(self, root: Path, environment: str) -> list[Any]:
        from engine.factory import deploy_inventory, deploy_settings
        place = deploy_settings.Place("machine", {"machine": "lab"})
        return [deploy_inventory.Entry(environment, "main", place, holder="lab", generation=1, since=self.seen,
                                       seen=self.seen)] if environment == "production" else []

    def rollouts(self, root: Path, record_name: str, until: Any = None) -> list[Any]:
        from engine.factory import deploy_model
        return [deploy_model.Rollout(version="3" * 40, started=self.seen, outcome="deployed", ended=self.seen,
                                     pr=43, title="change 3", id="r3")]

    def paused(self, root: Path, record_name: str) -> str | None:
        return None


PRODUCT = '''
[deploy]
record = "github-deployments"
order = ["production"]
[deploy.environments.production]
url = "https://{instance}.example"
health = { path = "/health" }
'''  # one product, its instances' health checked, its record one that takes requests (so its rollout runs are read)


class _Engine:
    """Temporal as the Desk's client reaches it, with fixed facts: no schedule, feed or poller; the open run's
    workflow with one activity whose last heartbeat was at `beat`; and `rollouts`, each running where its memo says."""

    def __init__(self, workflow: str, beat: datetime, rollouts: dict[str, Any] | None = None) -> None:
        from temporalio.api.workflow.v1 import PendingActivityInfo
        from temporalio.converter import DataConverter

        self.workflow, self.data_converter, self.rollouts = workflow, DataConverter.default, rollouts or {}
        info = PendingActivityInfo(activity_id="1")
        info.activity_type.name = "agent"
        info.last_heartbeat_time.FromDatetime(beat)
        self.described = argparse.Namespace(raw_description=argparse.Namespace(pending_activities=[info]))
        self.service_client = argparse.Namespace(check_health=self._healthy)

        async def no_pollers(request: Any) -> Any:
            return argparse.Namespace(pollers=[])
        self.workflow_service = argparse.Namespace(describe_task_queue=no_pollers)

    async def _healthy(self) -> None:
        return None

    async def list_schedules(self) -> _Nothing:
        return _Nothing()

    def list_workflows(self, query: str = "", **kw: Any) -> _Nothing:
        return _Nothing()

    def get_workflow_handle(self, workflow: str, **kw: Any) -> _Handle:
        return _Handle(self, workflow)

    async def count_workflows(self, query: str = "") -> Any:
        return argparse.Namespace(count=0, groups=[])  # no run of any flow in Temporal's record


class ClockTest(unittest.TestCase, Isolated, Served):
    """A kept reading's value holds facts, never a measure to the read's moment (an age, "now", a countdown): a re-read
    that found the same facts is the same version, a Still and never a push. Each kind this Desk's hub serves (a
    declared fetch) is read twice over the same facts, the clock moved between, and its versions must be equal; the
    fields a reader declares as the read's moment (`Reader.clock`, by their paths) are what the change test leaves out
    (`live.clock_fields`), and nothing else is. A kind the hub does not serve is refused by it here, never read on its
    own: production's parts (the deploy record, pause, releases and inventory, an instance's health, a rollout run, an
    environment's flows) are read inside production's read, over one product that has each, so their values are in a
    version this test holds; a kind a page reads as it draws, inside no served read (flow.reads, run.woke,
    machine.report), is only refused."""

    MOVE = 61.0  # chosen: past a minute, so an age kept in seconds or minutes moves; well inside every bound a fixture
    # fact sits near (the 24 h windows, a reader's stale, a step's usual, an instance's silent_after_minutes)

    def setUp(self) -> None:
        self.base = self.isolate(self)
        self.repo, state, tmp = make_repo(self, "true", PRODUCT)
        self.addCleanup(tmp.cleanup)
        (self.repo / ".factory/tasks.toml").write_text('[tracker]\nkind = "memory"\n[buckets]\norder = ["M1"]\n')
        for args in (("add", "-A"), ("commit", "-q", "-m", "a tracker"), ("push", "-q", "origin", "main")):
            git(*args, cwd=self.repo)  # its board is read from its default branch
        settings = EngineSettings(time_zone="UTC", server_port=1, repos=(str(self.repo),))
        github = mock.patch.dict(repos.READS, {"ci": lambda root: repos.CI("passing", "abc", "https://ci/1"),
                                               "prs": lambda root: ()})  # GitHub, as it answers: fixed
        github.start()
        self.addCleanup(github.stop)
        self.serve(self, settings)
        self.desk.github = repos.GitHub(self.desk.readings, background=False, roots=lambda: settings.repo_paths())
        transcripts = self.base / "transcripts"  # no session recorded: spend is read, and is none
        transcripts.mkdir()
        heard_at = REAL_DATETIME.now(timezone.utc) - timedelta(seconds=30)
        root = str(self.repo.resolve())
        done = runlog.start("local/demo", root, "qa", executor="engine")
        runlog.begin(done.id, "check")
        runlog.end(done.id, "ok")
        runlog.finish(done.id, "ok")
        self.open = runlog.start("local/demo", root, "qa", executor="engine", workflow="flow-open", parallel=True)
        runlog.begin(self.open.id, "check")  # at work since a moment ago: its time so far grows with the clock
        agentsession.ask(self.open.id, "check", "Which branch?")  # and its session waits on a person since then
        machines = [registry.Machine("lab", "Lab box", ("ci",), heard_at.isoformat(), heard_at.isoformat(),
                                     {"cores": 4, "load": 0.5})]
        from engine import production
        from engine.factory import deploy_health, deploy_model, deploy_releases
        from engine.models import RolloutProgress
        from engine.workflows.rollout import rollout_id
        going = RolloutProgress(version="4" * 40, by="desk", doing="soaking", since=heard_at.isoformat(), wave=1,
                                waves=2, soak_minutes=30)  # soaking since a moment ago: its soak left shrinks
        engine = _Engine("flow-open", heard_at, {rollout_id("local/demo", "production"): going})
        merges = [deploy_releases.Release("4" * 40, deploy_releases.PASSED, 44, "change 4"),
                  deploy_releases.Release("3" * 40, deploy_releases.PASSED, 43, "change 3")]

        async def client(settings: EngineSettings) -> Any:
            return engine
        for patch in (mock.patch.object(self.desk, "_client", client),
                      mock.patch.object(ops, "fleet", lambda settings: machines),  # the machine registry, as kept
                      mock.patch.object(usage, "PROJECTS", transcripts),
                      # and a scan store of its own: the process's holds what an earlier test's Desk scanned
                      mock.patch.object(usage, "DB", self.base / "usage.db"),
                      mock.patch.object(usage, "CACHE", self.base / "usage"),
                      mock.patch.dict(production.RECORDS, {"github-deployments": _Record(heard_at.isoformat())}),
                      mock.patch.dict(deploy_releases.SOURCES, {"merges": lambda root, branch, gate, running=(): merges}),
                      mock.patch.object(deploy_health, "probe", lambda probe: deploy_model.Health("healthy", "answered 200"))):
            patch.start()
            self.addCleanup(patch.stop)

    def scope_of(self, kind: str) -> str | None:
        """A scope that exists for `kind` by its own declared rule: none for a kind read once, else the first of the
        fixture's project, its window, its checkout, its open run and a number of days that the rule accepts."""
        kept = self.desk.readings.of(kind)
        if kept.reader.scope == Scope.NONE:
            return None
        candidates = ("local/demo", "local/demo|7", str(self.repo.resolve()), self.open.id, "7")
        accepted = [c for c in candidates if kept.accepts(c)]
        self.assertTrue(accepted, f"{kind}: no fixture scope exists by its rule")
        return accepted[0]

    def test_a_re_read_of_the_same_facts_with_the_clock_moved_is_the_same_version(self):
        self.desk.readings.read("frame")  # which projects exist, as every page reads it
        specs, offset = live_mod.Specs(self.desk.readings), [0.0]
        served = {kind: self.scope_of(kind) for kind in READERS if self.desk.readings.of(kind).declared_fetch}
        for kind in set(READERS) - set(served):
            with self.subTest(kind), self.assertRaises(UnknownRead):  # never pushed: read inside another's read
                specs(kind)
        self.assertIn("run.heard", served)  # a walk over nothing proves nothing
        self.assertIn("run.wait", served)  # the run page's wait: since when, its gap, its reminders, never late itself
        self.assertIn("overview.runs", served)

        def read_all() -> dict[str, Reading[Any]]:
            out = {}
            for kind, key in served.items():
                kept = self.desk.readings.of(kind)
                out[kind] = kept.reread(key, kept.fetch_of(key))
            return out
        with moved_clock(offset):
            first = read_all()
            offset[0] = self.MOVE
            again = read_all()
        for kind in served:
            with self.subTest(kind):
                got = first[kind]
                self.assertEqual(got.error, "")  # the facts were read: a failed read would prove nothing
                self.assertIsNotNone(got.value)
                self.assertEqual(again[kind].version, got.version,
                                 f"{kind}: the same facts read {self.MOVE:.0f} s later are a new version: a field "
                                 "measures the read's moment (carry the fact, or declare the field in Reader.clock)")
        self.assertIsNotNone(first["run.heard"].value)  # the open run's activity was heard: the instance is read
        self.assertEqual((first["run.wait"].value.kind, first["run.wait"].value.asks), ("agent-question", "Which branch?"))
        self.assertGreater(first["run.wait"].value.gap, 0)  # judged: the gap it is late after is one of its facts
        self.assertEqual([i["run"] for i in first["inbox"].value[0]], [self.open.id])  # a wait, since a moment
        self.assertEqual(first["overview.runs"].value.counted.open.keys(), again["overview.runs"].value.counted.open.keys())
        [product] = first["production"].value.products  # its parts were read, each with facts, inside its version
        [instance] = product.instances
        parts = {"deploy.inventory": product.inventory, "deploy.record": instance.rollouts,
                 "instance.health": instance.health, "deploy.paused": instance.paused,
                 "deploy.releases": product.releases, "rollout.run": product.rollouts["production"],
                 "environment.flows": product.flows["production"]}
        for kind, part in parts.items():
            with self.subTest(kind):
                self.assertEqual((part.reader.kind, part.error), (kind, ""))
                self.assertIsNotNone(part.value)
        self.assertEqual((instance.health.value.state, product.rollouts["production"].value.doing,
                          instance.running.pr), ("healthy", "soaking", 43))
        # delivery decided its next release from them, inside the same version: PR #44's rollout soaks in production
        self.assertEqual([(n.environment, n.state, n.version, n.label) for n in product.next],
                         [("production", "rolling", "4" * 40, "#44")])

    def test_a_reminder_recorded_for_an_open_runs_wait_is_a_new_version_the_run_part_is_pushed(self):
        """The run page's wait (`run.wait`, which its live part names) holds facts: read again over the same facts it
        is the same version; a reminder the engine records is a new one, and the run log's write is a notice that
        brings its read forward (a local reader), so an open run page says "late: reminded 1 time" without a reload."""
        kept = self.desk.readings.of("run.wait")
        first = kept.reread(self.open.id, kept.fetch_of(self.open.id))
        self.assertEqual(kept.reread(self.open.id, kept.fetch_of(self.open.id)).version, first.version)
        runlog.remind(self.open.id, runlog.get(self.open.id).open_step.seq, "check", 60.0)
        again = kept.reread(self.open.id, kept.fetch_of(self.open.id))
        self.assertNotEqual(again.version, first.version)
        self.assertEqual((first.value.reminded, again.value.reminded), (0, 1))
        self.assertTrue(READERS["run.wait"].local)

    def test_a_wait_that_turns_late_with_no_new_fact_is_the_same_inbox_version_and_its_panel_says_when(self):
        """786's rule for the inbox (`brief.waiting`'s items): an item keeps facts (since when, the gap it is judged
        by, how often it was reminded), never late words worked out from the clock, so the open wait read again once
        the clock has passed its gap is the same version (nothing new, nothing pushed), and the panel drawn from it
        already says the moment it is late (a `ui.clock` moment, after a word that carries it and both its words, which
        the page's script switches from "due" to "late since" when the moment comes): drawn before the moment it says
        "due", drawn after it "late since", the same moment on both."""
        from engine.desk import inbox_pages
        from engine.factory import flow as factory_flow

        self.desk.readings.read("frame")
        kept = self.desk.readings.of("inbox")
        def drawn(read: Any) -> str:
            return inbox_pages.inbox_page(EngineSettings(time_zone="UTC"), read.value[0], [],
                                          open_=inbox_pages.key_of(read.value[0][0]))

        def moment(word: str) -> str:
            return (f'<span data-turns="{ui_fmt.iso(at.timestamp())}" data-due="due" data-late="late since">{word}'
                    f'</span> <time datetime="{ui_fmt.iso(at.timestamp())}" data-clock>')

        offset = [0.0]
        with moved_clock(offset):
            first = kept.reread(None, kept.fetch_of(None))
            [item] = first.value[0]
            at = factory_flow.item_wait(item).late_at()
            self.assertIsNotNone(at)  # judged: its gap is one of the item's facts
            before = drawn(first)  # the clock before its moment
            offset[0] = (at - REAL_DATETIME.now(timezone.utc)).total_seconds() + self.MOVE  # the clock past its gap
            again = kept.reread(None, kept.fetch_of(None))
            [later] = again.value[0]
            self.assertTrue(factory_flow.item_wait(later).is_late(REAL_DATETIME.now(timezone.utc)
                                                                  + timedelta(seconds=offset[0])))
            after = drawn(again)  # the clock past its moment
        self.assertEqual(again.version, first.version)  # the same facts: a Still, never a push
        self.assertNotIn("late", item)  # no verdict is kept
        self.assertIn(moment("due"), before)
        self.assertIn(moment("late since"), after)  # the same moment, its word as of the draw

    def test_a_declared_clock_field_is_left_out_of_the_version_and_nothing_else(self):
        """The declaration is what the change test reads: the open steps' times move between two reads of the run
        log and the version holds; the same move in a field no reader declares is a new version."""
        reader = READERS["overview.runs"]
        self.assertEqual(reader.clock, frozenset({"counted.open", "counted.at"}))
        self.assertEqual(live_mod.clock_fields(reader), readings_mod.READING_CLOCK | reader.clock)
        self.assertEqual(live_mod.Specs(self.desk.readings)("overview.runs").clock_fields,
                         live_mod.clock_fields(reader))
        from engine.desk import overview

        def version(open_: dict[str, float], slow: tuple[str, ...], read: Reader) -> str:
            value = overview.Window([], {}, overview.Counted(slow=slow, open=open_))
            return live_mod.version(Reading(value, 1.0, reader=read))
        self.assertEqual(version({"r:1": 30.0}, (), reader), version({"r:1": 91.0}, (), reader))
        self.assertNotEqual(version({"r:1": 30.0}, (), reader), version({"r:1": 30.0}, ("r",), reader))  # a fact
        undeclared = dataclasses.replace(reader, clock=frozenset())
        self.assertNotEqual(version({"r:1": 30.0}, (), undeclared), version({"r:1": 91.0}, (), undeclared))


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
        self.assertTrue(got.wait(WAIT_LIMIT))
        self.assertEqual(heard, [("flow.runs", "p")])
        got.clear()
        stores.announce()
        self.assertTrue(got.wait(WAIT_LIMIT))
        self.assertEqual(sorted(heard[1:]), [("flow.runs", None), ("inbox", None)])  # GitHub is told by no notice

    def test_a_kind_that_fails_never_stops_the_listener(self):
        heard: list[tuple[str, str | None]] = []
        got = threading.Event()

        def changed(kind: str, subject: str | None) -> None:
            if kind == "flow.runs":
                raise OSError("the run log is locked")  # one kind that can't be read again
            heard.append((kind, subject))
            if kind == "github.ci":
                got.set()
        stop = live_mod.Notices(self.readings).listen(changed)
        self.addCleanup(stop)
        stores.announce()  # every local kind: flow.runs fails, inbox is still told
        stores.announce("github.ci", "/x")  # and the next notice still arrives
        self.assertTrue(got.wait(WAIT_LIMIT))
        self.assertEqual(heard, [("inbox", None), ("github.ci", "/x")])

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
        # the registry whole first (`kinds()` declares them): a kind declared inside the patch would leave with it
        with mock.patch.dict(feeds.kinds(), {"fake": feeds.Kind("fake", "a stand-in", subjects=None, read=read)}), \
                mock.patch.object(feed_activities.stores, "announce",
                                  lambda kind="", subject="": told.append((kind, subject))):
            asyncio.run(acts.feed_read(state))
        self.assertEqual(told, [("deploy.record", "o/f"), ("deploy.releases", "o/f")])


class Stream:
    """An open SSE response read frame by frame."""

    def __init__(self, port: int, target: str, headers: dict[str, str]) -> None:
        self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=WAIT_LIMIT)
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
        self.addCleanup(reads_ended)
        self.addCleanup(go.set)

        def slow(settings: EngineSettings) -> list[Any]:
            go.wait(WAIT_LIMIT)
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
        with mock.patch.object(cli, "print", shown, create=True):  # the CLI's own token: none given
            watching = threading.Thread(target=cli.cmd_watch, args=(settings, args))
            watching.start()
            self.assertTrue(two.wait(WAIT_LIMIT))  # the beat and the first answer
            self.machines.append({"id": "m1"})
            self.desk.readings.changed()  # the registry changed: the hub reads it again
            watching.join(WAIT_LIMIT)
        self.assertEqual([p["event"] for p in printed], ["beat", "read", "read"])
        self.assertNotEqual(printed[1]["version"], printed[2]["version"])

    def test_the_cli_reads_with_a_token_of_its_own_made_once_and_again_when_revoked(self):
        settings = settings_mod.load()
        self.assertFalse(install.CLI_TOKEN.exists())
        first = tokens.cli_token(settings)
        self.assertEqual((tokens.check(settings, first).scope, os.stat(install.CLI_TOKEN).st_mode & 0o777),
                         ("read", 0o600))
        self.assertEqual(tokens.cli_token(settings), first)  # kept: one token per machine, not one per call
        tokens.revoke(settings, tokens.CLI)
        again = tokens.cli_token(settings)
        self.assertNotEqual(again, first)
        self.assertIsNotNone(tokens.check(settings, again))

    def test_the_cli_tokens_name_is_reserved_and_it_never_revokes_a_persons_token(self):
        settings = settings_mod.load()
        with self.assertRaises(tokens.TokenError):
            tokens.make(settings, tokens.CLI, "act", "person")  # a person's script can't take the CLI's name
        theirs = tokens.make(settings, "my-script", "act", "script")
        install.write_cli_token(theirs)  # the CLI's file holding someone else's token: not its own
        mine = tokens.cli_token(settings)
        self.assertNotEqual(mine, theirs)
        self.assertEqual(tokens.check(settings, theirs).name, "my-script")  # never revoked
        install.CLI_TOKEN.unlink()  # gone: two CLIs start at once and share the one the first made
        got: list[str] = []
        failed: list[BaseException] = []
        before: list[object] = []  # what each CLI read before the lock
        arrived, both_read = threading.Lock(), threading.Event()
        read = install.read_cli_token
        local = threading.local()

        def overlapping() -> object:
            """Each CLI's first read, the one before the lock, waits until both have read: both reach the locked part
            with no token, the overlap the lock exists for, forced rather than hoped for."""
            token = read()
            if getattr(local, "read", False):
                return token  # the read inside the lock
            local.read = True
            with arrived:
                before.append(token)
                if len(before) == 2:
                    both_read.set()
            if not both_read.wait(WAIT_LIMIT):
                raise AssertionError("the other CLI never reached its first read")
            return token

        def cli() -> None:
            try:
                got.append(tokens.cli_token(settings))
            except BaseException as e:  # noqa: BLE001 — said by the test, never lost in the thread
                failed.append(e)
        both = [threading.Thread(target=cli) for _ in range(2)]
        with mock.patch.object(install, "read_cli_token", overlapping):
            for t in both:
                t.start()
            for t in both:
                t.join(WAIT_LIMIT)
        self.assertEqual([t for t in both if t.is_alive()], [], "a CLI still runs after its join")
        self.assertEqual(failed, [])
        self.assertEqual(before, [None, None])  # both came to the lock with no token
        self.assertEqual(len(got), 2)  # both returned
        self.assertEqual(len(set(got)), 1)  # and share the one the first made
        self.assertIsNotNone(tokens.check(settings, got[0]))  # the first CLI's token was not revoked under it
        self.assertEqual(sorted(t.name for t in tokens.listed(settings)), ["cli", "my-script"])

    def test_the_hubs_measures_in_every_face(self):
        token = self.token()
        status, _, body = self.get("/api/v1/engine/live", cookie="", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(status, 200, body)
        data = json.loads(body)["data"]
        self.assertEqual((data["viewers"], data["lag_last"]), (0, None))
        out = io.StringIO()
        settings = EngineSettings(listen=f"127.0.0.1:{self.port}")
        with contextlib.redirect_stdout(out):
            cli.cmd_live(settings, argparse.Namespace(json=False))
        said = out.getvalue()
        self.assertIn("Streams open: 0", said)
        self.assertIn("From change to page, last / worst: no push yet", said)
        page = self.get("/engine")[2]
        self.assertIn("Live pages", page)
        self.assertIn("no push yet", page)
        self.assertNotRegex(page, r"From change to page, last / worst</td><td[^>]*>0")
        got = io.StringIO()  # the table's generic `get` reaches the same read: the Desk holds it, so it asks the Desk
        with contextlib.redirect_stdout(got):
            code = asyncio.run(cli.cmd_table(None, settings, argparse.Namespace(command="get", path="/engine/live",
                                                                                values=[])))
        self.assertEqual((code, json.loads(got.getvalue())["data"]["viewers"]), (0, 0))


class MeasuresTextTest(unittest.TestCase):
    """The hub's figures as each face says them, from one table (`fmt.live_measures`), their moment in the engine's
    zone."""

    SINCE = 1_795_000_000.0  # Wed 18 Nov 2026 11:06:40 UTC: the moment the counts start
    M = Measures(viewers=3, keys=5, changes=7, pushes=12_345, lag_last=0.44, lag_max=2.05, reconnects=1,
                 since=SINCE, polls=98_765)

    def test_the_lag_reads_to_a_tenth_of_a_second_last_then_worst_and_the_counts_with_their_window(self):
        # 0.44 -> "0.4"; 2.05 is held as 2.04999… in binary, so Python's .1f gives "2.0"
        zone = settings_mod.EngineSettings(time_zone="Asia/Jerusalem").zone
        lines = cli.measures_lines(dataclasses.asdict(self.M), zone)
        self.assertEqual(lines, ["Counted since: Wed 18 Nov 13:06", "Streams open: 3", "Reads watched: 5",
                                 "Changes heard: 7", "Pushes: 12,345", "Page asks a timer would have made: 98,765",
                                 "From change to page, last / worst: 0.4 s / 2.0 s", "Streams that came back: 1"])
        token = ui.ZONE.set(zone)
        self.addCleanup(ui.ZONE.reset, token)
        html = pages.measures_html(self.M)
        self.assertIn("3 streams watch 5 reads; the last push came 0.4 s after its change; 12,345 pushes where a "
                      "timer would have asked 98,765 times. Counted since <time", html)
        self.assertIn('Counted since <time datetime="2026-11-18T11:06:40+00:00" data-clock>Wed 18 Nov 13:06</time>.',
                      html)  # the one formatter of a moment, which the page's script writes again
        cells = [re.sub(r"<[^>]+>", "", c) for c in re.findall(r"<td[^>]*>(.*?)</td>", html)]
        self.assertEqual(list(zip(cells[::2], cells[1::2])), [tuple(line.split(": ", 1)) for line in lines])
        one = pages.measures_html(dataclasses.replace(self.M, viewers=1, keys=1, lag_last=None, pushes=0, polls=1))
        self.assertIn("1 stream watches 1 read; no push yet; 0 pushes where a timer would have asked 1 time.", one)

    def test_every_measure_the_hub_keeps_has_its_label_in_every_face(self):
        """One owner of the figures: a field added to Measures and not labelled would go missing from the System
        page, the API's words and `factory engine live` (CLAUDE.md rule 12)."""
        said_otherwise = {"since", "lag_last", "lag_max"}  # the moment the counts start; the lag pair, said as `lag`
        fields = {f.name for f in dataclasses.fields(Measures)} - said_otherwise
        self.assertEqual(fields, set(ui_fmt.LIVE_MEASURES) - {"lag"})


if __name__ == "__main__":
    unittest.main()
