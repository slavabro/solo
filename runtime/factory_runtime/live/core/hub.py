"""The live hub: who views which read, what was last answered, and what each viewer is owed next.

One channel per key in the process, whatever the number of viewers; one producer and one ticker per channel, started
with the first viewer and stopped with the last. The hub is level-triggered: every viewed key is read again at its
declared period, and a change told (`changed`) only brings a read forward; it never assumes it heard every change. A subscription holds only the latest push per key. Nothing
here blocks or does I/O: a binding waits (`Subscription.next_beat_in`) and carries frames to a person."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import partial

from ..ports import Clock, Producer, Ticker
from .model import Answer, Beat, Push, ReadKey, ReadSpec, Scope, Still, UnknownRead, version_of

Frame = Push | Still | Beat


@dataclass(frozen=True)
class Measures:
    """What the hub shows about itself (the `live` read, in every face)."""

    viewers: int = field(metadata={"says": "streams open: a tab, an API client or a CLI watch each"})
    keys: int = field(metadata={"says": "reads watched, each read again at its period while watched"})
    changes: int = field(metadata={"says": "changes heard: one per key named, or one per kind when it names none"})
    pushes: int = field(metadata={"says": "changes pushed to a page"})
    lag_last: float | None = field(metadata={"says": "the seconds from the last change to its push being taken by a "
                                                     "viewer (null before any)"})
    lag_max: float | None = field(metadata={"says": "the worst of them (null before any)"})
    reconnects: int = field(metadata={"says": "streams that came back: a subscription its client said resumes one it "
                                              "had"})
    since: float = field(metadata={"says": "the time the counts start, seconds since the epoch"})
    # beside `pushes`, the asks the stream saved
    polls: int = field(metadata={"says": "the asks a timer per open page would have made instead: each viewer's "
                                         "quickest read's period, once per period it was open"})


@dataclass(eq=False)
class _Channel:
    key: ReadKey
    spec: ReadSpec
    viewers: set["Subscription"] = field(default_factory=set)
    latest: Push | None = None
    cancel: Callable[[], None] | None = None
    period: float = 0.0  # the period its ticker was armed at: the spec's as tuned then
    asked_at: float | None = None  # when the latest change was announced, until a viewer took its push


class Subscription:
    """One connection's view: the latest push per key it has not been given, and when it was last sent anything."""

    def __init__(self, hub: "Hub", wake: Callable[[], None]) -> None:
        self._hub, self.wake = hub, wake
        self.keys: set[ReadKey] = set()
        self.pending: dict[str, Push] = {}
        self.still: dict[str, Still] = {}  # new times of a version this viewer holds: no redraw, its state follows
        self.told: dict[str, tuple[float | None, float | None]] = {}  # the (as_of, stale_at) last sent per key
        self.seen: dict[str, str] = {}  # the version of each key this viewer holds: never pushed again
        self.sent: float | None = None
        self.opened = 0.0  # when it subscribed (the hub's clock)
        self.period: float | None = None  # its quickest read's period: how often a timer would have asked instead
        self.left = False  # it left the hub (its own close, or the hub's): its binding ends the stream

    def take(self) -> list[Frame]:
        """The frames owed now: a beat first when nothing was ever sent (it carries the bound), the pending pushes and
        new times (`Still`), or a beat when `every` has passed since the last frame; else none."""
        return self._hub._take(self)

    def next_beat_in(self) -> float:
        """Seconds until a beat is due: what the binding waits at most."""
        return self._hub._next_beat_in(self)

    def close(self) -> None:
        self._hub._leave(self)


class Hub:
    def __init__(self, spec_of: Callable[[str], ReadSpec], producer: Producer, ticker: Ticker, clock: Clock,
                 bound: Callable[[], float]) -> None:
        """`spec_of(kind)` raises UnknownRead for a kind nobody declared; `bound()` is the liveness bound as it is set
        now (its owner reads it at each use, so a change from any face applies at the next beat)."""
        self._spec_of, self._producer, self._ticker, self._clock = spec_of, producer, ticker, clock
        self._bound = bound
        self._lock = threading.RLock()
        self._channels: dict[ReadKey, _Channel] = {}
        self._viewers: set[Subscription] = set()  # every open view, one of no key too: what `close` ends
        self._closed = False  # closed (`close`): a view asked for after it has left at once
        self._changes = 0
        self._pushes = 0
        self._reconnects = 0
        self._lag: tuple[float | None, float | None] = (None, None)
        self._since = clock.wall()
        self._polls_left = 0  # `Measures.polls` of the viewers that left

    def key(self, raw: str) -> ReadKey:
        """`raw` as a key of a declared read whose scope exists now (`ReadSpec.accepts`); UnknownRead else."""
        key = ReadKey.parse(raw)
        spec = self._spec_of(key.kind)
        if spec.scope == Scope.NEEDED and not key.scope:
            raise UnknownRead(f"{key.kind} needs a scope ({key.kind}:<scope>)")
        if key.scope and spec.scope == Scope.NONE:
            raise UnknownRead(f"{key.kind} takes no scope")
        if key.scope and (spec.accepts is None or not spec.accepts(key.scope)):
            raise UnknownRead(f"{key.kind} has no {key.scope!r}")
        return key

    def close(self) -> None:
        """Every viewer leaves and is woken, so each open stream ends, and one asked for after has left at once
        (`subscribe`): what a server that closes calls before it waits for its connections, never left to a write that
        fails."""
        with self._lock:
            self._closed = True
            viewers = list(self._viewers)
        for sub in viewers:
            sub.close()
            sub.wake()

    def subscribe(self, keys: Iterable[str], seen: Mapping[str, str], wake: Callable[[], None],
                  resumed: bool = False) -> Subscription:
        """A viewer of `keys`; `seen` maps a key to the version the viewer already holds, so only a different one is
        owed (a page drawn from those versions sends them on its first stream too). `resumed`: the client says this
        stream comes back after one it had (a return to the tab, after a loss): what `Measures.reconnects` counts.
        UnknownRead for a key nobody declared, before anything starts. On a closed hub (`close`) the view has left
        already, so its binding ends the stream at once, and nothing starts."""
        parsed = list(dict.fromkeys(self.key(k) for k in keys))
        sub = Subscription(self, wake)
        begin: list[ReadKey] = []
        with self._lock:
            if self._closed:
                sub.left = True
                return sub
            self._viewers.add(sub)
            sub.opened = self._clock.now()
            sub.period = min((self._spec_of(key.kind).reread_every for key in parsed), default=None)
            if resumed:
                self._reconnects += 1
            for key in parsed:
                channel = self._channels.get(key)
                if channel is None:
                    spec = self._spec_of(key.kind)
                    channel = self._channels[key] = _Channel(key, spec)
                    self._arm(channel, spec.reread_every)
                    begin.append(key)
                channel.viewers.add(sub)
                sub.keys.add(key)
                if str(key) in seen:
                    sub.seen[str(key)] = seen[str(key)]
                if channel.latest is not None and channel.latest.version != seen.get(str(key)):
                    sub.pending[str(key)] = channel.latest
                elif channel.latest is not None:  # it holds this version: its times may be newer than the page's
                    sub.still[str(key)] = Still(str(key), channel.latest.version, channel.latest.as_of,
                                                channel.latest.stale_at)
        for key in begin:
            self._producer.produce(key, again=False)  # a current value held is answered as it is
        sub.wake()
        return sub

    def _arm(self, channel: _Channel, period: float) -> None:
        """Every viewed key is read again at its period: the tick is the reason, never an age. Held under the lock."""
        channel.period = period
        channel.cancel = self._ticker.every(period, partial(self._tick, channel))

    def _tick(self, channel: _Channel) -> None:
        """A channel's period came round: read it again, and follow its period as it is tuned now (a live setting):
        a changed one re-arms the ticker, so the next read comes at the new period, not the one it started with."""
        try:
            period = self._spec_of(channel.key.kind).reread_every
        except UnknownRead:  # no longer declared: read no more; its viewers keep what they have
            period = channel.period
        with self._lock:
            live = self._channels.get(channel.key) is channel
            if live and period != channel.period and channel.cancel is not None:
                channel.cancel()
                self._arm(channel, period)
        if live:
            self._producer.produce(channel.key)

    def changed(self, kind: str, scope: str | None = None) -> None:
        """An event said `kind` changed (only `scope` when given): every viewed key of it is read now, ahead of its
        period, which goes on as before."""
        now = self._clock.now()
        with self._lock:
            self._changes += 1
            hit = [c.key for c in self._channels.values()
                   if c.key.kind == kind and (scope is None or c.key.scope == scope)]
            for key in hit:
                self._channels[key].asked_at = now
        for key in hit:
            self._producer.produce(key, again=True)  # a change: read again, whatever is held

    def publish(self, key: ReadKey, answer: Answer) -> None:
        """A producer's answer. Nobody views the key: dropped. A new version: the latest push of every viewer that
        does not hold it is replaced, never queued. A viewer that holds the answer's version is owed no push (and one
        it was owed for another version is dropped: the value came back to what it holds), only the answer's new
        times when they moved (`Still`), so its state follows without a redraw."""
        with self._lock:
            channel = self._channels.get(key)
            if channel is None:
                return
            push = Push(str(key), version_of(answer, channel.spec.clock_fields),
                        answer.value if channel.spec.send_value else None, answer.error, answer.stale, answer.as_of,
                        answer.stale_at)
            if channel.latest is not None and channel.latest.version == push.version:
                channel.asked_at = None  # the change it answered found nothing new: no later push is measured from it
            channel.latest = push
            woken = []
            for sub in channel.viewers:
                if sub.seen.get(push.key) != push.version:
                    sub.pending[push.key] = push
                    sub.still.pop(push.key, None)
                    woken.append(sub)
                    continue
                sub.pending.pop(push.key, None)
                if sub.told.get(push.key) != (push.as_of, push.stale_at):
                    sub.still[push.key] = Still(push.key, push.version, push.as_of, push.stale_at)
                    woken.append(sub)
        for sub in woken:
            sub.wake()

    def measures(self) -> Measures:
        with self._lock:
            viewers = self._viewers
            now = self._clock.now()
            return Measures(len(viewers), len(self._channels), self._changes,
                            self._pushes, self._lag[0], self._lag[1], self._reconnects, self._since,
                            self._polls_left + sum(self._polls(s, now) for s in viewers))

    @staticmethod
    def _polls(sub: Subscription, now: float) -> int:
        """The asks a timer at the viewer's quickest period would have made since it subscribed."""
        return int((now - sub.opened) // sub.period) if sub.period else 0

    def _every(self) -> tuple[float, float]:
        bound = self._bound()
        return bound, bound / 2  # one beat lost on the way, and the next still lands inside the bound

    def _take(self, sub: Subscription) -> list[Frame]:
        with self._lock:
            now = self._clock.now()
            bound, every = self._every()
            frames: list[Frame] = []
            if sub.sent is None or (not sub.pending and not sub.still and now - sub.sent >= every):
                frames.append(Beat(bound, every, self._clock.wall()))
            for still in sub.still.values():
                frames.append(still)
                sub.told[still.key] = (still.as_of, still.stale_at)
            sub.still = {}
            for push in sub.pending.values():
                frames.append(push)
                sub.seen[push.key] = push.version
                sub.told[push.key] = (push.as_of, push.stale_at)
                self._pushes += 1
                channel = self._channels.get(ReadKey.parse(push.key))
                if channel is not None and channel.asked_at is not None:
                    lag = now - channel.asked_at
                    channel.asked_at = None
                    self._lag = (lag, lag if self._lag[1] is None else max(self._lag[1], lag))
            sub.pending = {}
            if frames:
                sub.sent = now
            return frames

    def _next_beat_in(self, sub: Subscription) -> float:
        with self._lock:
            if sub.sent is None or sub.pending or sub.still:
                return 0.0
            return max(0.0, sub.sent + self._every()[1] - self._clock.now())

    def _leave(self, sub: Subscription) -> None:
        cancels: list[Callable[[], None]] = []
        with self._lock:
            if sub in self._viewers:  # left once: a second close counts nothing
                self._viewers.discard(sub)
                self._polls_left += self._polls(sub, self._clock.now())
            for key in sub.keys:
                channel = self._channels.get(key)
                if channel is None:
                    continue
                channel.viewers.discard(sub)
                if not channel.viewers:
                    del self._channels[key]
                    if channel.cancel is not None:
                        cancels.append(channel.cancel)
            sub.keys.clear()
            sub.left = True
        for cancel in cancels:
            cancel()
