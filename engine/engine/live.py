"""The engine's wiring of the live module (factory_runtime.live): its reads from the readers it has, its producer over
the kept readings, the one hub every tab shares, and the change notices that tell it what other processes on this
machine wrote (docs/designs/modules.md, the live module).

Every write to the factory's own record is a flow's (CLAUDE.md rule 9), so it happens in a worker's activity or a
step's CLI, in a process the Desk does not hear. Each announces itself (`stores.announce`): a store's commit
(`stores.open_db`), an activity's end (`Announcing`, the worker's interceptor) and a feed's stale pairs. The Desk's
listener (`Notices`) hears them on its socket in the state folder, expires what they name, and the hub reads again only
the keys a page views; the version drops a re-read that found nothing new."""

from __future__ import annotations

import socket
import threading
from collections.abc import Callable, Mapping
from typing import Any

from temporalio import worker as temporal_worker

from factory_runtime.live.core.hub import Hub
from factory_runtime.live.core.model import Answer, ReadKey, ReadSpec, UnknownRead
from factory_runtime.live.ports import Clock, Ticker

from engine.factory import stores
from engine.readings import Reading, Readings


# The hub's measures as every face says them (the System page, `factory engine live`): each field and its label, in
# the order shown; `lag` is the pair lag_last / lag_max, said by `lag_text`.
MEASURES = (("viewers", "Streams open"), ("keys", "Reads watched"), ("probed", "Reads checked on a timer"),
            ("changes", "Changes heard"), ("pushes", "Pushes"), ("lag", "From change to page, last / worst"),
            ("reconnects", "Reconnects"))
NO_PUSH = "no push yet"  # the lag before any push: never 0


def seconds_text(seconds: float) -> str:
    """A lag as a person reads it: seconds to 0.1 s (Python's rounding of the float: 0.44 is "0.4 s")."""
    return f"{seconds:.1f} s"


def lag_text(m: Mapping[str, Any]) -> str:
    """The lag pair, last / worst, or NO_PUSH before any push."""
    last, worst = m.get("lag_last"), m.get("lag_max")
    return NO_PUSH if last is None or worst is None else f"{seconds_text(last)} / {seconds_text(worst)}"


def measure_rows(m: Mapping[str, Any]) -> list[tuple[str, str]]:
    """(label, value) for each measure, from the `live` read's answer (a Measures' fields): whole counts as they are,
    the lag by `lag_text`."""
    return [(label, lag_text(m) if key == "lag" else f"{m[key]}") for key, label in MEASURES]


class DeskProducer:
    """Produces a viewed key through its kind's declared fetch (`Kept.produce`): a fresh kept value at once, else a
    read behind the page; the read's end reaches the hub through `Readings`' kept hook, which calls `answer`."""

    def __init__(self, readings: Readings) -> None:
        self.readings = readings
        self.hub: Hub | None = None

    def produce(self, key: ReadKey, again: bool = True) -> None:
        self.readings.of(key.kind).produce(key.scope or None, again)

    def answer(self, kind: str, reading: Reading[Any]) -> None:
        """A read of `kind` was kept: the hub gets it as an answer. Its own clock is the answer's `as_of` and
        `stale_at`, and the value is encoded without the clocks of the readings it nests (`api.encode`, `clocks`
        off), so the version changes only when something a person reads does."""
        if self.hub is None or not reading.wire:
            return
        from engine import api  # the table imports most of the engine: not needed by a worker that only announces

        self.hub.publish(ReadKey.parse(reading.wire),
                         Answer(api.encode(reading.value, clocks=False), reading.error, reading.stale(), reading.read_at,
                                reading.stale_at()))


class Specs:
    """`spec_of(kind)` for the hub, from the readers as they are declared and tuned now: the scope is the reader's
    own; a reader that is not local is probed at its own freshness; a local one is told by notices and never probed."""

    def __init__(self, readings: Readings) -> None:
        self.readings = readings

    def __call__(self, kind: str) -> ReadSpec:
        try:
            kept = self.readings.of(kind)
        except KeyError:
            raise UnknownRead(f"no read named {kind}") from None
        if not kept.declared_fetch:
            raise UnknownRead(f"{kind} is not read by this Desk")
        # no clock fields: `answer` encodes the value without its readings' clocks
        return ReadSpec(kind, scope=kept.reader.scope,
                        probe_every=None if kept.reader.local else kept.fresh, send_value=False)


class Notices:
    """The Desk's ChangeSource: the datagrams `stores.announce` sends to the notice socket, one thread reading them.
    A notice with no kind is every local kind."""

    def __init__(self, readings: Readings) -> None:
        self.readings = readings

    def listen(self, changed: Callable[[str, str | None], None]) -> Callable[[], None]:
        path = stores.place(stores.state_dir(), "live.sock")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)  # one a stopped Desk left: this Desk's own replaces it
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        sock.bind(str(path))
        most = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)  # the largest datagram it can take: asked
        stopping = threading.Event()

        def run() -> None:
            while True:
                try:
                    data = sock.recv(most)
                except OSError:
                    return
                if stopping.is_set():
                    return
                kind, subject = stores.parse_notice(data)
                kinds = [kind] if kind else [k for k in self.local_kinds()]
                for name in kinds:
                    try:
                        changed(name, subject or None)
                    except Exception:  # noqa: BLE001 — one kind that can't be read again never stops the listener
                        pass

        thread = threading.Thread(target=run, name="live-notices", daemon=True)
        thread.start()

        def stop() -> None:
            stopping.set()
            stores.announce()  # wakes the listener's recv, which sees it is stopping
            thread.join()
            sock.close()
            path.unlink(missing_ok=True)
        return stop

    def local_kinds(self) -> list[str]:
        return [row["kind"] for row in self.readings.overview() if row["local"]]


class Announcing(temporal_worker.Interceptor):
    """The worker's: every activity's end announces a change (rule 9 puts every write of the factory's record in an
    activity or a step, so this tells the Desk of each by construction)."""

    def intercept_activity(self, next: temporal_worker.ActivityInboundInterceptor
                           ) -> temporal_worker.ActivityInboundInterceptor:
        return _AnnouncingInbound(next)


class _AnnouncingInbound(temporal_worker.ActivityInboundInterceptor):
    async def execute_activity(self, input: temporal_worker.ExecuteActivityInput) -> Any:
        try:
            return await super().execute_activity(input)
        finally:
            stores.announce()  # no kind: every local kind; never waits, never fails


def build(readings: Readings, bound: Callable[[], float], ticker: Ticker, clock: Clock) -> tuple[Hub, DeskProducer]:
    """The Desk passes `ThreadTicker()` and `SystemClock()`; a test passes the fakes."""
    producer = DeskProducer(readings)
    hub = Hub(Specs(readings), producer, ticker, clock, bound)
    producer.hub = hub
    return hub, producer
