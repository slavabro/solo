"""The conformance cases every runner of the live hub passes (docs/designs/modules.md §4).

`HubContract`: one producer and one ticker per key whatever the viewers, stopped with the last; every read is read
again at its period, a change only brings a read forward; no push without a change, and a same-version answer's new
times reach the viewer without a redraw (`Still`); the latest wins; the heartbeat from the bound, read at each use; resume by versions; scopes; measures; nobody
viewing; a hub that closes ends every view, and one asked for after. `TickerContract`: a ticker calls again and again and never after its cancel. Each is a mixin: a TestCase
supplies the factories and runs the cases on its own binding."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from ..core.hub import Hub, Subscription
from ..core.model import Answer, Beat, Push, ReadKey, ReadSpec, Scope, Still, UnknownRead
from .fakes import FakeClock, FakeProducer, FakeTicker

# The one bound, in seconds, a test of the live module puts on a wait (an event, a join, a socket, node's run of the
# client conformance). It never decides an outcome: the fakes drive every outcome by hand, so a healthy wait ends at
# once and only a hung one meets this bound, which then fails the test instead of hanging the suite. A chosen value,
# because no state or probe can say when a hung wait has hung: it sits far above the slowest healthy wait on a loaded
# CI runner (node's whole run is under a second), so meeting it means a hang, never a slow machine.
WAIT_LIMIT = 10.0

SPECS = {
    "plain": ReadSpec("plain", 60.0, clock_fields=frozenset({"read_at", "at"})),
    "probed": ReadSpec("probed", 30.0),
    "per": ReadSpec("per", 60.0, Scope.NEEDED, accepts=lambda scope: scope != "gone"),  # every scope but "gone"
    "both": ReadSpec("both", 60.0, Scope.OPTIONAL, accepts=str.isdigit),  # a number of days
    # a value that nests a reading: its own clock sits at `reading.read_at`; a `read_at` of the value's own is data
    "nested": ReadSpec("nested", 60.0, clock_fields=frozenset({"reading.read_at"})),
}


def spec_of(kind: str) -> ReadSpec:
    try:
        return SPECS[kind]
    except KeyError:
        raise UnknownRead(f"no read named {kind}") from None


class HubContract:
    """The hub's rules. A TestCase mixes this in and gives `make_hub(producer, ticker, clock, bound)`."""

    BOUND = 60.0

    assertEqual: Callable[..., Any]
    assertIsNone: Callable[..., Any]
    assertIsInstance: Callable[..., Any]
    assertRaises: Callable[..., Any]
    assertTrue: Callable[..., Any]
    assertFalse: Callable[..., Any]

    def make_hub(self, producer: FakeProducer, ticker: FakeTicker, clock: FakeClock,
                 bound: Callable[[], float]) -> Hub:
        return Hub(spec_of, producer, ticker, clock, bound)

    def setUp(self) -> None:
        self.producer, self.ticker, self.clock = FakeProducer(), FakeTicker(), FakeClock()
        self.bound = [self.BOUND]
        self.hub = self.make_hub(self.producer, self.ticker, self.clock, lambda: self.bound[0])
        self.producer.hub = self.hub

    def sub(self, *keys: str, seen: dict[str, str] | None = None, resumed: bool = False) -> Subscription:
        return self.hub.subscribe(list(keys), seen or {}, lambda: None, resumed)

    def pushes(self, sub: Subscription) -> list[Push]:
        return [f for f in sub.take() if isinstance(f, Push)]

    # row 1
    def test_one_producer_and_one_ticker_per_key_for_any_viewers_stopped_with_the_last(self) -> None:
        a, b = self.sub("probed"), self.sub("probed")
        self.assertEqual((self.producer.asked, len(self.ticker.running)), ([ReadKey("probed")], 1))
        self.assertEqual(self.ticker.running[0].seconds, 30.0)
        a.close()
        self.assertEqual((len(self.ticker.running), self.hub.measures().keys), (1, 1))
        b.close()
        self.assertEqual((len(self.ticker.running), self.hub.measures().keys), (0, 0))

    def test_every_read_is_read_again_at_its_period_whatever_tells_it(self) -> None:
        self.sub("plain")
        self.assertEqual([t.seconds for t in self.ticker.running], [60.0])
        self.hub.changed("plain")  # a change brings a read forward; the period goes on
        self.ticker.advance(60.0)
        self.assertEqual(self.producer.again, [False, True, True])

    def test_a_period_tuned_while_viewed_takes_effect_at_the_next_tick(self) -> None:
        """The period is a live setting: a channel follows it as tuned now, not as it was when its first viewer came."""
        self.sub("probed")
        was = SPECS["probed"]
        SPECS["probed"] = replace(was, reread_every=10.0)
        try:
            self.ticker.advance(30.0)  # the tick armed at 30 s comes, reads, and re-arms at 10 s
            self.assertEqual([t.seconds for t in self.ticker.running], [10.0])
            self.ticker.advance(10.0)
            self.assertEqual(self.producer.again, [False, True, True])
        finally:
            SPECS["probed"] = was

    def test_a_read_without_a_period_or_a_scope_rule_is_refused_where_it_is_declared(self) -> None:
        cases: list[Callable[[], ReadSpec]] = [
            lambda: ReadSpec("x", None), lambda: ReadSpec("x", 0.0),  # type: ignore[arg-type]
            lambda: ReadSpec("x", 1.0, Scope.NEEDED), lambda: ReadSpec("x", 1.0, Scope.OPTIONAL)]
        for bad in cases:
            with self.assertRaises(ValueError):
                bad()

    def test_a_probe_produces_the_key_at_its_interval(self) -> None:
        self.sub("probed")
        self.ticker.advance(60.0)
        self.assertEqual(self.producer.asked, [ReadKey("probed")] * 3)
        # the first viewer may be answered what is held; each of the two ticks reads again, so two ticks are two reads
        self.assertEqual(self.producer.again, [False, True, True])

    def test_a_change_reads_every_viewed_key_of_it_again(self) -> None:
        self.sub("per:a", "per:b", "plain")
        self.hub.changed("per", "a")
        self.hub.changed("plain")
        self.assertEqual(list(zip(self.producer.asked, self.producer.again))[3:],
                         [(ReadKey("per", "a"), True), (ReadKey("plain"), True)])

    # row 2
    def test_no_push_without_a_change(self) -> None:
        sub = self.sub("plain")
        sub.take()
        key = ReadKey("plain")
        self.hub.publish(key, Answer({"n": 1, "read_at": 1, "rows": [{"v": 1, "at": 1}]}, as_of=1, stale_at=5))
        [first] = self.pushes(sub)
        self.assertEqual(len(first.version), 64)
        self.hub.publish(key, Answer({"n": 1, "read_at": 2, "rows": [{"v": 1, "at": 2}]}, as_of=2, stale_at=9))
        self.assertEqual(self.pushes(sub), [])
        late = self.sub("plain")
        self.assertEqual([p.as_of for p in self.pushes(late)], [2])  # kept for a new viewer
        for changed in (Answer({"n": 2}), Answer({"n": 2}, error="down"), Answer({"n": 2}, error="down", stale=True)):
            self.hub.publish(key, changed)
            self.assertEqual(len(self.pushes(sub)), 1)

    def test_a_clock_field_is_matched_where_it_sits_never_by_its_name_alone(self) -> None:
        sub = self.sub("nested")
        sub.take()
        key = ReadKey("nested")
        self.hub.publish(key, Answer({"feed": {"read_at": 1}, "rows": [{"reading": {"read_at": 1}}]}))
        self.assertEqual(len(self.pushes(sub)), 1)
        self.hub.publish(key, Answer({"feed": {"read_at": 1}, "rows": [{"reading": {"read_at": 2}}]}))
        self.assertEqual(self.pushes(sub), [])  # a nested reading's own clock moved: nothing a person reads
        self.hub.publish(key, Answer({"feed": {"read_at": 2}, "rows": [{"reading": {"read_at": 2}}]}))
        self.assertEqual(len(self.pushes(sub)), 1)  # the feed's last read moved: the page says it, so it is a change

    def test_a_same_version_answer_with_later_times_keeps_the_page_live(self) -> None:
        sub = self.sub("plain")
        sub.take()
        key = ReadKey("plain")
        self.hub.publish(key, Answer({"n": 1}, as_of=1, stale_at=5))
        [push] = self.pushes(sub)
        self.hub.publish(key, Answer({"n": 1}, as_of=4, stale_at=9))  # read again, nothing new: only its times moved
        frames = sub.take()
        self.assertEqual(frames, [Still("plain", push.version, 4, 9)])  # no push: nothing to redraw
        self.hub.publish(key, Answer({"n": 1}, as_of=4, stale_at=9))  # the same times: owed nothing
        self.assertEqual(sub.take(), [])
        self.clock.advance(self.BOUND / 2)
        self.assertEqual([type(f) for f in sub.take()], [Beat])
        late = self.sub("plain", seen={"plain": push.version})  # a page drawn from this version: only its times
        self.assertEqual([f for f in late.take() if not isinstance(f, Beat)], [Still("plain", push.version, 4, 9)])

    def test_a_value_that_came_back_to_what_a_viewer_holds_is_not_pushed(self) -> None:
        sub = self.sub("plain")
        sub.take()
        key = ReadKey("plain")
        self.hub.publish(key, Answer(1))
        [one] = self.pushes(sub)
        self.hub.publish(key, Answer(2))
        self.hub.publish(key, Answer(1))  # back before the viewer took the push of 2
        self.assertEqual(self.pushes(sub), [])
        self.hub.publish(key, Answer(1))
        self.assertEqual((self.pushes(sub), one.value), ([], 1))

    # row 3
    def test_latest_wins(self) -> None:
        sub = self.sub("plain", "per:a")
        sub.take()
        for n in (1, 2, 3):
            self.hub.publish(ReadKey("plain"), Answer(n))
        self.hub.publish(ReadKey("per", "a"), Answer("x"))
        self.assertEqual(sorted((p.key, p.value) for p in self.pushes(sub)), [("per:a", "x"), ("plain", 3)])

    # row 4
    def test_the_heartbeat_follows_the_bound_read_at_each_use(self) -> None:
        sub = self.sub("plain")
        [beat] = sub.take()
        assert isinstance(beat, Beat)
        self.assertEqual((beat.bound, beat.every, beat.at), (60.0, 30.0, self.clock.wall()))
        self.clock.advance(29.0)
        self.assertEqual((sub.take(), sub.next_beat_in()), ([], 1.0))
        self.clock.advance(1.0)
        [again] = sub.take()
        self.assertIsInstance(again, Beat)
        self.bound[0] = 20.0
        self.clock.advance(9.0)
        self.assertEqual(sub.take(), [])
        self.clock.advance(1.0)
        [retuned] = sub.take()
        assert isinstance(retuned, Beat)
        self.assertEqual((retuned.bound, retuned.every), (20.0, 10.0))

    # row 5
    def test_resume_by_versions(self) -> None:
        first = self.sub("plain")
        self.hub.publish(ReadKey("plain"), Answer(1))
        [push] = self.pushes(first)
        self.assertEqual(self.pushes(self.sub("plain", seen={"plain": push.version})), [])
        self.assertEqual(len(self.pushes(self.sub("plain", seen={"plain": "old"}))), 1)
        restarted = self.make_hub(FakeProducer(), FakeTicker(), FakeClock(), lambda: self.BOUND)
        same = restarted.subscribe(["plain"], {"plain": push.version}, lambda: None)
        other = restarted.subscribe(["plain"], {"plain": "before"}, lambda: None)
        restarted.publish(ReadKey("plain"), Answer(1))
        self.assertEqual(([f for f in same.take() if isinstance(f, Push)],
                          len([f for f in other.take() if isinstance(f, Push)])), ([], 1))

    def test_an_equal_version_after_a_restart_is_not_pushed_again(self) -> None:
        first = self.sub("plain")
        self.hub.publish(ReadKey("plain"), Answer(1))
        [push] = self.pushes(first)
        restarted = self.make_hub(FakeProducer(), FakeTicker(), FakeClock(), lambda: self.BOUND)
        restarted.publish(ReadKey("plain"), Answer(1))  # nobody views it yet: dropped
        sub = restarted.subscribe(["plain"], {"plain": push.version}, lambda: None)
        restarted.publish(ReadKey("plain"), Answer(1))
        self.assertEqual([f for f in sub.take() if isinstance(f, Push)], [])

    # row 6
    def test_scopes_and_unknown_reads_are_refused_before_anything_starts(self) -> None:
        for keys in (["nothing"], ["plain:x"], ["per"], ["plain", "nothing"], ["per:gone"], ["both:x"]):
            with self.assertRaises(UnknownRead):
                self.sub(*keys)
        self.assertEqual((self.producer.asked, self.hub.measures().keys), ([], 0))
        self.sub("both", "both:7")
        self.assertEqual(self.hub.measures().keys, 2)

    # row 7
    def test_measures_and_lag(self) -> None:
        m = self.hub.measures()
        self.assertEqual((m.viewers, m.pushes, m.lag_last, m.lag_max), (0, 0, None, None))
        a = self.sub("probed", "plain")
        self.sub("plain", seen={"plain": "v"})  # a page drawn from a version, on its first stream: no reconnect
        self.sub("plain", seen={"plain": "v"}, resumed=True).close()  # a stream that came back: one
        a.take()
        self.hub.changed("plain")
        self.clock.advance(0.5)
        self.hub.publish(ReadKey("plain"), Answer(1))
        self.clock.advance(1.5)
        a.take()  # taken 0.5 + 1.5 = 2.0 s after its change
        self.clock.advance(1.0)
        self.hub.changed("plain")
        self.clock.advance(0.5)
        self.hub.publish(ReadKey("plain"), Answer(2))
        self.clock.advance(0.25)
        a.take()  # taken 0.5 + 0.25 = 0.75 s after its change: the last, smaller than the worst
        m = self.hub.measures()
        self.assertEqual((m.viewers, m.keys, m.changes, m.pushes, m.reconnects), (2, 2, 2, 2, 1))
        self.assertEqual((m.lag_last, m.lag_max), (0.75, 2.0))

    def test_the_asks_a_timer_would_have_made_are_counted_beside_the_pushes(self) -> None:
        """The benefit, measured: a page that asked again at its quickest read's period (a timer per open page) would
        have asked once per period it was open; the stream pushed only what changed. A viewer that left keeps its count."""
        a = self.sub("probed", "plain")  # its quickest read: `probed`, every 30 s
        b = self.sub("plain")  # every 60 s
        a.take(), b.take()
        self.clock.advance(125.0)  # 4 of a's periods, 2 of b's
        b.close()
        self.hub.changed("plain")
        self.hub.publish(ReadKey("plain"), Answer(1))
        a.take()
        self.clock.advance(55.0)  # a: 180 s, 6 periods
        m = self.hub.measures()
        self.assertEqual((m.polls, m.pushes), (6 + 2, 1))  # one push: the one change, to the viewer still there

    def test_a_change_that_found_nothing_new_is_not_the_start_of_a_later_push(self) -> None:
        a = self.sub("plain")
        a.take()
        self.hub.changed("plain")
        self.hub.publish(ReadKey("plain"), Answer(1))
        self.clock.advance(1.0)
        a.take()  # 1.0 s after its change
        self.hub.changed("plain")
        self.hub.publish(ReadKey("plain"), Answer(1))  # the same version: no push, and the change is answered
        self.clock.advance(100.0)
        self.hub.publish(ReadKey("plain"), Answer(2))  # a probe found something, with no change announced
        a.take()
        self.assertEqual((self.hub.measures().lag_last, self.hub.measures().lag_max), (1.0, 1.0))

    # row 8
    def test_nobody_viewing(self) -> None:
        before = self.hub.measures()
        self.hub.publish(ReadKey("plain"), Answer(1))
        self.hub.changed("plain")
        after = self.hub.measures()
        self.assertEqual(after, type(before)(**{**before.__dict__, "changes": before.changes + 1}))
        self.assertEqual(self.producer.asked, [])

    def test_closing_the_hub_leaves_every_viewer_and_wakes_each(self) -> None:
        """A server that closes ends its open streams: each viewer has left (its binding stops) and is woken to see
        it, every ticker is stopped, and nothing is owed to anyone after."""
        woken: list[str] = []
        a = self.hub.subscribe(["plain", "probed"], {}, lambda: woken.append("a"))
        b = self.hub.subscribe(["probed"], {}, lambda: woken.append("b"))
        woken.clear()
        self.hub.close()
        self.assertEqual(sorted(woken), ["a", "b"])
        self.assertTrue(a.left and b.left)
        self.assertEqual((len(self.ticker.running), self.hub.measures().viewers, self.hub.measures().keys), (0, 0, 0))

    def test_closing_the_hub_ends_a_view_of_no_key_too(self) -> None:
        """A stream opened with no read is in no channel: the hub's close ends it all the same."""
        woken: list[str] = []
        sub = self.hub.subscribe([], {}, lambda: woken.append("none"))
        self.assertEqual(self.hub.measures().viewers, 1)
        woken.clear()
        self.hub.close()
        self.assertEqual((sub.left, woken, self.hub.measures().viewers), (True, ["none"], 0))

    def test_a_view_asked_for_after_the_close_has_left_at_once(self) -> None:
        """A request that reaches the hub after it closed (accepted before its server stopped) gets a view that has
        left already, so its stream ends at once; nothing is read, nothing ticks and nobody is counted."""
        self.hub.close()
        sub = self.hub.subscribe(["plain", "probed"], {}, lambda: None)
        self.assertTrue(sub.left)
        self.assertEqual((self.producer.asked, len(self.ticker.running), self.hub.measures().viewers), ([], 0, 0))


class TickerContract:
    """A ticker calls `fn` at each interval and never after its cancel. A TestCase mixes this in and gives
    `make_ticker()`, `interval` and `run_until(ticker, calls)` (drives or waits until `fn` was called `calls` times),
    and `after_cancel(ticker)` (proves no call comes after the cancel)."""

    assertEqual: Callable[..., Any]
    assertTrue: Callable[..., Any]

    def make_ticker(self) -> Any:
        raise NotImplementedError

    def run_until(self, ticker: Any, calls: list[int], want: int) -> None:
        raise NotImplementedError

    def after_cancel(self, ticker: Any, calls: list[int]) -> None:
        raise NotImplementedError

    interval = 30.0

    def test_a_ticker_calls_again_and_again_and_stops_at_its_cancel(self) -> None:
        ticker, calls = self.make_ticker(), [0]

        def fn() -> None:
            calls[0] += 1
            self.called()
        self.cancel = ticker.every(self.interval, fn)
        self.run_until(ticker, calls, 2)
        self.assertTrue(calls[0] >= 2)
        self.cancel()
        self.after_cancel(ticker, calls)

    def called(self) -> None:
        """Each call of `fn` (a threaded runner sets an event here)."""
