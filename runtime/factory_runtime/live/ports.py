"""What the live core needs from whoever runs it."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from .core.model import ReadKey


class Clock(Protocol):
    def now(self) -> float:
        """Seconds on a monotonic clock."""

    def wall(self) -> float:
        """Seconds since the epoch: the time `as_of` and `stale_at` are in, carried by each beat."""


class Producer(Protocol):
    def produce(self, key: ReadKey) -> None:
        """Read `key` again and answer with `Hub.publish` (from any thread, now or later). A call while a read of the
        key runs makes it read once more after, and calls made meanwhile are one."""


class Ticker(Protocol):
    def every(self, seconds: float, fn: Callable[[], None]) -> Callable[[], None]:
        """Call `fn` every `seconds` until the returned cancel is called."""


class ChangeSource(Protocol):
    def listen(self, changed: Callable[[str, str | None], None]) -> Callable[[], None]:
        """Call `changed(kind, subject)` for each change it hears (`kind` "" for every kind it covers) until the
        returned stop is called. The Desk's is the notice socket; a product's may be its database's notifications."""
