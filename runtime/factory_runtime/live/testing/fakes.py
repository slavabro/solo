"""Fakes that drive the live hub by hand: time (`FakeClock`), timers (`FakeTicker`) and answers (`FakeProducer`).
Nothing here sleeps."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from ..core.model import Answer, ReadKey


class FakeClock:
    """A monotonic clock and a wall clock the test moves together."""

    def __init__(self, now: float = 0.0, wall: float = 1_000_000.0) -> None:
        self._now, self._wall = now, wall

    def now(self) -> float:
        return self._now

    def wall(self) -> float:
        return self._wall

    def advance(self, seconds: float) -> None:
        self._now += seconds
        self._wall += seconds


@dataclass(eq=False)
class FakeTimer:
    seconds: float
    fn: Callable[[], None]
    due: float
    cancelled: bool = False


class FakeTicker:
    """Tickers the test fires by moving time on (`advance`); a cancelled one never fires again."""

    def __init__(self) -> None:
        self.now = 0.0
        self.timers: list[FakeTimer] = []

    def every(self, seconds: float, fn: Callable[[], None]) -> Callable[[], None]:
        timer = FakeTimer(seconds, fn, self.now + seconds)
        self.timers.append(timer)

        def cancel() -> None:
            timer.cancelled = True
        return cancel

    @property
    def running(self) -> list[FakeTimer]:
        return [t for t in self.timers if not t.cancelled]

    def advance(self, seconds: float) -> None:
        """Move time on, calling each running ticker once for every interval that passes."""
        end = self.now + seconds
        while True:
            due = [t for t in self.running if t.due <= end]
            if not due:
                break
            first = min(due, key=lambda t: t.due)
            self.now = first.due
            first.due += first.seconds
            first.fn()
        self.now = end


@dataclass
class FakeProducer:
    """Records each `produce` (`asked`, and whether it was asked to read again in `again`); `answer(key)`, when set,
    gives what it publishes to `hub` at once."""

    answer: Callable[[ReadKey], Answer | None] | None = None
    hub: object = None
    asked: list[ReadKey] = field(default_factory=list)
    again: list[bool] = field(default_factory=list)
    called: threading.Event = field(default_factory=threading.Event)

    def produce(self, key: ReadKey, again: bool = True) -> None:
        self.asked.append(key)
        self.again.append(again)
        self.called.set()
        if self.answer is not None and self.hub is not None:
            got = self.answer(key)
            if got is not None:
                self.hub.publish(key, got)  # type: ignore[attr-defined]
