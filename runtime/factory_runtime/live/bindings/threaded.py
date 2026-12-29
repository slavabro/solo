"""The threaded binding: what a threaded HTTP server (the Desk's `ThreadingHTTPServer`) runs the hub with."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Generator, Iterator, Mapping

from ..core.hub import Hub, Subscription
from . import sse


class SystemClock:
    def now(self) -> float:
        return time.monotonic()

    def wall(self) -> float:
        return time.time()


class ThreadTicker:
    """One daemon thread per ticker, ended by its cancel."""

    NAME = "live-ticker"

    def every(self, seconds: float, fn: Callable[[], None]) -> Callable[[], None]:
        stop = threading.Event()

        def run() -> None:
            while not stop.wait(seconds):
                fn()

        threading.Thread(target=run, name=self.NAME, daemon=True).start()
        return stop.set


def stream(hub: Hub, keys: list[str], seen: Mapping[str, str], resumed: bool = False) -> "Frames":
    """Subscribe now, so an unknown read raises UnknownRead here, before a route has sent any header; then the SSE
    bytes of one connection until the caller closes the iterator (the client went away: a write failed). `resumed`:
    the client says it comes back after a stream it had (`Hub.subscribe`)."""
    cond = threading.Condition()
    woke = [False]

    def wake() -> None:
        with cond:
            woke[0] = True
            cond.notify_all()

    sub = hub.subscribe(keys, seen, wake, resumed)  # not inside the generator: a generator's body runs at its first next()
    return Frames(sub, _frames(sub, cond, woke))


class Frames(Iterator[bytes]):
    """One connection's bytes. Closing it leaves the hub even when no frame was ever asked for (a generator closed
    before its first `next()` never runs its `finally`)."""

    def __init__(self, sub: Subscription, frames: Generator[bytes, None, None]) -> None:
        self._sub, self._frames = sub, frames

    def __next__(self) -> bytes:
        return next(self._frames)

    def close(self) -> None:
        self._frames.close()
        self._sub.close()


def _frames(sub: Subscription, cond: threading.Condition, woke: list[bool]) -> Generator[bytes, None, None]:
    """It waits at most until the next beat is due, which the hub derives from the liveness bound, and ends once its
    view has left the hub (`Hub.close`)."""
    try:
        while not sub.left:
            for item in sub.take():
                yield sse.frame(item)
            with cond:
                if not woke[0]:
                    cond.wait(sub.next_beat_in())
                woke[0] = False
    finally:
        sub.close()
