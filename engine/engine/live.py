"""The engine's wiring of the live module (factory_runtime.live): its reads from the readers it has, its producer over
the kept readings, the one hub every tab shares, and the change notices that tell it what other processes on this
machine wrote (docs/designs/modules.md, the live module).

Every write to the factory's own record is a flow's (CLAUDE.md rule 9), so it happens in a worker's activity or a
step's CLI, in a process the Desk does not hear. Each announces itself (`stores.announce`): a store's commit
(`stores.open_db`), an activity's end (`Announcing`, the worker's interceptor) and a feed's stale pairs. The Desk's
listener (`Notices`) hears them on its socket in the state folder, expires what they name, and the hub reads again only
the keys a page views; the version drops a re-read that found nothing new. A notice only brings a read forward: the hub
reads every viewed key again at its reader's `fresh` too, so a change no notice told (a schedule's workflow, another
machine, a value that turns with time alone) reaches the page within that, and a re-read that found nothing new still
carries its later `stale_at` to the page (`Still`)."""

from __future__ import annotations

import socket
import threading
from collections.abc import Callable
from typing import Any

from temporalio import worker as temporal_worker

from factory_runtime.live.core.hub import Hub
from factory_runtime.live.core.model import Answer, ReadKey, ReadSpec, Scope, UnknownRead, version_of
from factory_runtime.live.ports import Clock, Ticker

from engine.factory import stores
from engine.readings import READING_CLOCK, Reader, Reading, Readings


def answer_of(reading: Reading[Any]) -> Answer:
    """A kept reading as the hub's answer: its value as a face encodes it (with the clocks of the readings it nests,
    which the spec's `clock_fields` leave out of the change test), its error and staleness, and its own clock as
    `as_of` and `stale_at`."""
    from engine import api  # the table imports most of the engine: not needed by a worker that only announces

    return Answer(api.encode(reading.value), reading.error, reading.stale(), reading.read_at, reading.stale_at())


def version(reading: Reading[Any]) -> str:
    """The version the hub gives this reading when it is kept (`version_of` over `answer_of`): what a page draws next
    to the read it shows, so its stream owes it nothing it already shows; "" for a read never answered."""
    if reading.under_way:
        return ""
    return version_of(answer_of(reading), clock_fields(reading.reader))


def clock_fields(reader: Reader | None) -> frozenset[str]:
    """What the change test leaves out of a reader's value: the clocks of the readings it nests, and the fields its
    reader declares as the read's own moment (`Reader.clock`)."""
    return READING_CLOCK | (reader.clock if reader is not None else frozenset())


class DeskProducer:
    """Produces a viewed key through its kind's declared fetch (`Kept.produce`): a fresh kept value at once, else a
    read behind the page; the read's end reaches the hub through `Readings`' kept hook, which calls `answer`."""

    def __init__(self, readings: Readings) -> None:
        self.readings = readings
        self.hub: Hub | None = None

    def produce(self, key: ReadKey, again: bool = True) -> None:
        self.readings.of(key.kind).produce(key.scope or None, again)

    def answer(self, kind: str, reading: Reading[Any]) -> None:
        """A read of `kind` was kept: the hub gets it as an answer (`answer_of`)."""
        if self.hub is None or not reading.wire:
            return
        self.hub.publish(ReadKey.parse(reading.wire), answer_of(reading))


class Specs:
    """`spec_of(kind)` for the hub, from the readers as they are declared and tuned now: every reader is read again
    while viewed at its own `fresh`, local or not (a notice only brings that read forward); its scope is the reader's
    own, and which scopes exist is the rule declared with its fetch; a nested reading's clock, and a field the reader
    declares as the read's moment, are no change."""

    def __init__(self, readings: Readings) -> None:
        self.readings = readings

    def __call__(self, kind: str) -> ReadSpec:
        try:
            kept = self.readings.of(kind)
        except KeyError:
            raise UnknownRead(f"no read named {kind}") from None
        if not kept.declared_fetch:
            raise UnknownRead(f"{kind} is not read by this Desk")
        scoped = kept.reader.scope != Scope.NONE
        return ReadSpec(kind, kept.fresh, scope=kept.reader.scope, accepts=kept.accepts if scoped else None,
                        clock_fields=clock_fields(kept.reader), send_value=False)


class Notices:
    """The Desk's ChangeSource: the datagrams `stores.announce` sends to the notice socket, one thread reading them.
    A notice with no kind is every local kind."""

    def __init__(self, readings: Readings) -> None:
        self.readings = readings

    def listen(self, changed: Callable[[str, str | None], None]) -> Callable[[], None]:
        path = stores.notice_path()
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
