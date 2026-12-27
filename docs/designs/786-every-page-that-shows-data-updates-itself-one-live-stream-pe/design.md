# #786: Every page that shows data updates itself: one live stream per tab, pushed on change, the same module in the Desk and every project

**Design:** drafting

## Description

Pages that show data are drawn once and then go stale: the Desk reloads a region on a page timer (`data-every`, a `setTimeout` in its one script) and waits on `/settled` for a value being read; FamilyOffice has a good hub for three topics but each producer polls on an interval and other pages still poll on their own. This adds one runtime module, `factory_runtime.live` (framework-free core, ports, a threaded stream binding, a browser client and a React hook, one conformance suite), that pushes a read's new version to every tab that shows it, from the write when the factory holds the write and from a probe at the read's own declared freshness when it cannot tell. The Desk moves onto it (its page timer and `/settled` go), the API and CLI offer the same stream, the hub's measures are shown, and a project check refuses a page that polls on its own timer or opens a stream of its own. FamilyOffice's move is its own task in its repo (Open Questions).

## Files to Create/Modify

| # | File | Action | Description |
|---|---|---|---|
| 1 | `runtime/factory_runtime/live/__init__.py` | Create | The module's public names: `Hub`, `ReadSpec`, `ReadKey`, `Answer`, `Push`, `Beat`, ports. |
| 2 | `runtime/factory_runtime/live/core/__init__.py` | Create | Marks the core (the module contract's `core/`); re-exports model and hub. |
| 3 | `runtime/factory_runtime/live/core/model.py` | Create | Read keys, specs, answers, pushes, beats and the version (the change test without clock fields). |
| 4 | `runtime/factory_runtime/live/core/hub.py` | Create | The hub: one channel per key, one producer per key, latest-wins subscriptions, heartbeat derived from the liveness bound, resume by versions, measures. |
| 5 | `runtime/factory_runtime/live/ports.py` | Create | `Clock`, `Producer`, `Ticker`: what the core needs. |
| 6 | `runtime/factory_runtime/live/events.py` | Create | The wire's event names (`read`, `beat`) the stream and the clients share. |
| 7 | `runtime/factory_runtime/live/bindings/__init__.py` | Create | Package marker for the bindings. |
| 8 | `runtime/factory_runtime/live/bindings/sse.py` | Create | Server-Sent Events framing of a push or beat, and parsing of the `seen` versions a client resumes with. |
| 9 | `runtime/factory_runtime/live/bindings/threaded.py` | Create | The threaded binding: system clock, a thread ticker and `stream()`, one blocking frame iterator per connection (the Desk's server is threaded). |
| 10 | `runtime/factory_runtime/live/bindings/web/client.js` | Create | The browser client every page binding uses: one stream, closed while hidden, resumed from the versions seen, the page's live/as-of/lost state, and `holds` (never swap under a person's input). |
| 11 | `runtime/factory_runtime/live/bindings/web/react.js` | Create | The component binding: `useLive(reads)` returns the latest values and the state, applied through `holds`. |
| 12 | `runtime/factory_runtime/live/testing/__init__.py` | Create | Package marker for the test kit. |
| 13 | `runtime/factory_runtime/live/testing/fakes.py` | Create | `FakeClock`, `FakeTicker`, `FakeProducer`: drive time and answers by hand. |
| 14 | `runtime/factory_runtime/live/testing/conformance.py` | Create | `HubContract`: the cases every hub wiring must pass (one producer per key, no push without a change, latest wins, heartbeat, resume, stop at the last viewer). |
| 15 | `runtime/factory_runtime/live/testing/client_conformance.js` | Create | The browser cases every page binding must pass, run by node over fake `EventSource`, timers and visibility. |
| 16 | `runtime/pyproject.toml` | Modify | Ship the `.js` files of `live/bindings/web` and `live/testing` as package data. |
| 17 | `runtime/tests/test_live_hub.py` | Create | Runs `HubContract` on the fakes, plus the core's own edge cases. |
| 18 | `runtime/tests/test_live_stream.py` | Create | The SSE framing and the threaded `stream()` through a real hub. |
| 19 | `runtime/tests/test_live_client.py` | Create | Runs the client conformance under node for the Desk's binding and the React hook. |
| 20 | `engine/engine/live.py` | Create | The Desk's composition root for the module: its specs from the readers, its producer over `Kept`, the one hub, the measures. |
| 21 | `engine/engine/readings.py` | Modify | A kept read says where it ended and what it is called on the wire; `Kept` remembers each key's fetch; `every`, `settle` and the ended-counter go. |
| 22 | `engine/engine/desk/server.py` | Modify | `GET /live` streams the hub to the page and to API clients; `/settled` and the page-level reading wait go; changes tell the hub. |
| 23 | `engine/engine/desk/pages.py` | Modify | The one script's live block is the push client plus the swap; `live_region` names the readings it draws; the page's state word; the hub's measures part. |
| 24 | `engine/engine/desk/assets.py` | Modify | Serve the runtime's `client.js` inside the one script. |
| 25 | `engine/engine/desk/ci_pages.py` | Modify | Its live regions name their readings instead of an interval. |
| 26 | `engine/engine/desk/flows_pages.py` | Modify | Same. |
| 27 | `engine/engine/desk/inbox_pages.py` | Modify | Same. |
| 28 | `engine/engine/desk/overview.py` | Modify | Same. |
| 29 | `engine/engine/desk/repos.py` | Modify | Same. |
| 30 | `engine/engine/desk/samples.py` | Modify | A sample of the state word in its three states and of an "Updated" part on `/design`. |
| 31 | `plugins/factory/sfactory/ui/html.py` | Modify | `live(region, reads, body)` replaces `live(region, every, body)`; `live_state()` draws the state word in its three shapes; `updated_note()`. |
| 32 | `plugins/factory/sfactory/status.py` | Modify | Three states, `live`, `asof` and `lost`, each with a word and a shape. |
| 33 | `engine/engine/api.py` | Modify | The one table declares the stream and the `live` read (the hub's measures). |
| 34 | `engine/engine/cli.py` | Modify | `factory engine live` (the measures) and `factory engine watch READ` (the stream). |
| 35 | `plugins/factory/sfactory/livecheck.py` | Create | `factory live check`: no page polls on its own timer or opens a stream of its own. |
| 36 | `plugins/factory/sfactory/config.py` | Modify | Parse `[live]` in `.factory.toml`, as `[os]` is. |
| 37 | `plugins/factory/sfactory/cli.py` | Modify | Register `factory live check`. |
| 38 | `.factory.toml` | Modify | Rules file: adds `[live]` (the page code the check scans, and each exempt file with why). It grants the check its scope; no tool, permission or lens. |
| 39 | `CLAUDE.md` | Modify | Rules file: the self-checks list gains `factory live check`. |
| 40 | `tests/test_livecheck.py` | Create | The check's findings, its exemptions and a run on this repo. |
| 41 | `engine/tests/test_live_desk.py` | Create | The Desk's producer, its stream route, event-first and probed pushes, the measures. |
| 42 | `engine/tests/test_readings.py` | Modify | Drop the `every`/`settle` cases; add the kept-read hook and stored fetch. |
| 43 | `engine/tests/test_live_reads.py` | Modify | A push-driven redraw reads only what the Desk keeps (its walk uses `data-reads`). |
| 44 | `tests/test_page_scripts.py` | Modify | The page script test follows the new live block under node. |
| 45 | `docs/designs/modules.md` | Modify | Section 9 table: the `live` module; the shape of a client-side binding. |
| 46 | `docs/designs/desk.md` | Modify | How a Desk page stays current: pushes, the state word, "Updated" parts. |
| 47 | `docs/designs/design-system.md` | Modify | The state word and the "Updated" marker as parts of the design system. |

## Technical Design

### Prior art, and what is taken

| System | Taken | Left |
|---|---|---|
| FamilyOffice's live hub (`services/api/live.py`, `lib/api/live.js`) | its rules become the contract: one stream per tab, one producer per key whatever the viewers, push only on a changed payload without clock fields, latest value never a backlog, `alive` beat, a producer failure is data not a dropped stream | a poll interval per topic; topics as an enum; asyncio in the core |
| Phoenix LiveView / HTMX SSE | the server redraws, the client swaps a fragment; server-rendered pages need no per-page code | a socket per view with its own server state |
| Postgres `LISTEN/NOTIFY`, Firestore listeners | the write tells the listener; a notification carries a key, not the data | a delivery guarantee: a missed push is healed by the version a reconnect sends |
| Server-Sent Events / `EventSource` | one HTTP stream, browser-owned reconnect, `id`, text framing; not WebSocket (one-way, no upgrade, proxies and the Desk's plain `ThreadingHTTPServer` carry it) | `Last-Event-ID` (it holds one id; a page has many keys, so versions travel in the URL) |

### The picture

```
 write in this process ─ Readings.changed / stale ─┐
 probe at declared fresh (while viewed) ───────────┤
                                                   v
   Producer.produce(key) ──► Kept re-reads ──► hub.publish(key, Answer)
                                                   │ version = hash(value minus clock fields)
                                  same version ──► nothing        new version ──► latest per key, per subscription
                                                                                      │
   tab: ONE EventSource /live?read=a&read=b:scope&seen=a@v1 ◄── stream(): beat, read, read …
        │ client.js: closed while hidden · reopened with seen · silence > bound = lost
        └─ Desk binding: push → fetch the page once → swap regions (never one under input)
           React binding: push → state (never over a dirty field)
```

- **A read is the unit, declared once.** `ReadSpec(kind, scoped, clock_fields, probe_every, send_value)`. The Desk's specs are derived from the `READERS` it already has: `kind`, `probe_every` = the reader's declared (or `engine.toml`-tuned) `fresh`, `clock_fields` = the reading's own clock (`read_at`, `tried_at`, which are not in the pushed value), `send_value=False` (the Desk redraws on the server). A page part names the reads it draws by the `Reading` objects it was given (`Reading.wire`): `live_region` derives `data-reads` from them, so no page writes code to be live.
- **Change comes from events first.** `Readings.changed` and `Readings.stale` (called by the one place a change is made, `server.py`, and by the API's acting path) call `hub.changed(kind, scope)`; the producer re-reads the viewed keys at once. A read whose source cannot tell (`local=False` readers: GitHub, CI, health checks) and a local read whose record another process also writes (a worker's run-log writes are not heard by the Desk process today: Open Questions) is probed by one ticker per viewed key at `probe_every`, started with the first viewer and cancelled with the last. No page has an interval.
- **One stream per tab; latest only.** A subscription holds the latest `Push` per key, never a queue. A new viewer gets the key's latest at once if its version differs from the `seen` version it sends; a key with no value yet is produced, and its end is the push that replaces `/settled`. A channel with no viewer is dropped with its ticker and its latest value (a stopped producer's value is history).
- **Heartbeat from the liveness bound.** The hub is built with `bound`, the engine's `heartbeat_timeout_seconds`, and beats every `bound / 2` while nothing changed: with one beat lost on the way the next still lands inside the bound, so a client calls the connection lost only after `bound` of silence. The first frame is a beat carrying `bound` and `every`, so a client holds no number of its own.
- **State is a word and a shape.** `live`: connected and every shown read is current. `asof`: connected, but a shown read is stale or failed: "As of 14:03", the read's own `as_of`. `lost`: nothing heard for `bound`, or the connection dropped: "Connection lost, showing values from 14:03". Each is a `status.py` entry with a shape (● ◷ ▲) and a word; the server draws all three hidden in the top bar and the client unhides one.
- **It never disturbs the person.** `holds(region, active)` is true when the region holds the focus, an open popover, or a field whose value differs from its default (an unsent answer). A held region is not swapped: the client shows the "Updated · Show" note on it, announced politely (`role="status"`, `aria-live="polite"`); "Show" swaps it and clears the note. Scroll positions of the swapped region's scroll containers are restored; disclosures, folded groups and ticks keep their existing treatment.
- **Both bindings share the client.** `client.js` is one ES module (`connect`, `stateOf`, `holds`). The Desk inlines it into its one script (`assets.py` strips the `export ` keyword; a test pins that it is the only use of it); `react.js` imports it. The Desk binding swaps server-rendered regions; the React binding keeps `values` in state.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Transport | one `EventSource` per tab; versions of what the tab holds in the URL (`seen=key@version`) | One-way, browser reconnect, plain HTTP; `Last-Event-ID` carries one id and a page has many keys. A version is a hash, so a restarted engine (counter reset) still compares by equality. |
| What a push carries | key, version, error, stale, as_of, and the value only when `send_value` | The Desk redraws on the server, so it never ships data it does not use; a React page gets the value. |
| Change test | hash of the answer's value without its `clock_fields` (dotted paths), plus error and stale | FamilyOffice's rule, kept: a clock field never makes a push. |
| Core is synchronous and thread-safe; waiting is the binding's | `Subscription.take()` returns frames and `next_beat_in()` says how long to wait; the binding waits on its own primitive | One core serves the Desk's threads now and an asyncio server later without a second core. |
| Desk redraw | a push makes the page fetch itself once (the existing ETag fetch) and swap named regions | One render path (the page function); the swap code already exists. A regions-only endpoint is not needed for the ask (Open Questions). |
| Probe interval | the reader's declared `fresh` (engine.toml tunes it), read at the time a viewer arrives | Existing owner; no number per page. A retune applies from the next viewing of that key. |
| Beat every `bound / 2` | derived from the liveness bound | A lost beat still leaves the next inside the bound. |
| Silence timer in the client | one timer of `bound` re-armed on every frame | A half-open connection sends no event; the bound is the one signal there is, and it comes from the server's own first beat. |
| Transport for FamilyOffice (ASGI) | not built here | A second binding is written when a product needs it (modules.md section 4); it is the FamilyOffice task and passes the same `HubContract`. |

### Agent steps

No flow, block or skill changes: no agent step is added. The design step's `## Looks` and the check run by existing steps.

## Code Examples

```python
# runtime/factory_runtime/live/core/model.py
"""What a live read is: its key, its declared spec, what a producer answers, what is pushed, and the version that
decides whether anything changed (the answer without its clock fields)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

SEPARATOR = ":"
PATH = "."


class UnknownRead(ValueError):
    """A key naming no declared read, a scope a read does not take, or a scope it needs and has none."""


@dataclass(frozen=True, order=True)
class ReadKey:
    """A read and its scope (one run, one project): `kind` or `kind:scope` on the wire."""

    kind: str
    scope: str = ""

    def __str__(self) -> str:
        return f"{self.kind}{SEPARATOR}{self.scope}" if self.scope else self.kind

    @classmethod
    def parse(cls, raw: str) -> "ReadKey":
        kind, _, scope = raw.partition(SEPARATOR)
        if not kind:
            raise UnknownRead(f"a read key names a read: {raw!r}")
        return cls(kind, scope)


@dataclass(frozen=True)
class ReadSpec:
    """One kind of read, declared once.

    - `scoped`: the key needs a scope (`kind:scope`); an unscoped read refuses one
    - `clock_fields`: dotted paths of fields stamped with a clock on every answer, left out of the change test
    - `probe_every`: seconds between probes while viewed, the reader's own declared freshness; None when the
      source tells (events) and nothing is probed
    - `send_value`: the push carries the value (a component binding draws it); off for a server-rendered page
    """

    kind: str
    scoped: bool = False
    clock_fields: frozenset[str] = frozenset()
    probe_every: float | None = None
    send_value: bool = True


@dataclass(frozen=True)
class Answer:
    """What a producer gives the hub: a value (or why it could not read it), and how current it is."""

    value: Any = None
    error: str = ""
    stale: bool = False
    as_of: float | None = None  # when the source was last read, as the page says it; never part of the version


@dataclass(frozen=True)
class Push:
    key: str
    version: str
    value: Any = None
    error: str = ""
    stale: bool = False
    as_of: float | None = None


@dataclass(frozen=True)
class Beat:
    """Nothing changed and the stream is alive; `bound` is how long silence may last before a client calls the
    connection lost, `every` how often a beat comes."""

    bound: float
    every: float


def strip(value: Any, paths: frozenset[str]) -> Any:
    """`value` without the fields at `paths` (dotted); a list is walked item by item."""
    if isinstance(value, dict):
        here = {p for p in paths if PATH not in p}
        deeper: dict[str, set[str]] = {}
        for p in paths:
            head, dot, rest = p.partition(PATH)
            if dot:
                deeper.setdefault(head, set()).add(rest)
        return {k: strip(v, frozenset(deeper.get(k, ()))) for k, v in value.items() if k not in here}
    if isinstance(value, list):
        return [strip(v, paths) for v in value]
    return value


def version_of(answer: Answer, clock_fields: frozenset[str]) -> str:
    """The change test: equal versions mean nothing a person reads changed."""
    body = {"v": strip(answer.value, clock_fields), "e": answer.error, "s": answer.stale}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]
```

```python
# runtime/factory_runtime/live/ports.py
"""What the live core needs from whoever runs it."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from .core.model import ReadKey


class Clock(Protocol):
    def now(self) -> float:
        """Seconds on a monotonic clock."""


class Producer(Protocol):
    def produce(self, key: ReadKey) -> None:
        """Read `key` again and answer with `Hub.publish` (from any thread, now or later). A call while a read of the
        key runs makes it read once more after, and calls made meanwhile are one."""


class Ticker(Protocol):
    def every(self, seconds: float, fn: Callable[[], None]) -> Callable[[], None]:
        """Call `fn` every `seconds` until the returned cancel is called."""
```

```python
# runtime/factory_runtime/live/core/hub.py
"""The live hub: who views which read, what was last answered, and what each viewer is owed next.

One channel per key in the process, whatever the number of viewers; one producer and at most one ticker per channel,
started with the first viewer and stopped with the last. A subscription holds only the latest push per key. Nothing
here blocks or does I/O: a binding waits (`Subscription.next_beat_in`) and carries frames to a person."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from ..ports import Clock, Producer, Ticker
from .model import Answer, Beat, Push, ReadKey, ReadSpec, UnknownRead, version_of

Frame = Push | Beat


@dataclass(frozen=True)
class Measures:
    """What the hub shows about itself (the `live` read, in every face)."""

    viewers: int
    keys: int
    producers: int  # tickers running: one per probed key
    pushes: int
    lag_last: float | None  # seconds from a change to its push being taken by a viewer
    lag_max: float | None
    reconnects: int  # subscriptions that came with versions already seen


@dataclass(eq=False)
class _Channel:
    key: ReadKey
    spec: ReadSpec
    viewers: set["Subscription"] = field(default_factory=set)
    latest: Push | None = None
    cancel: Callable[[], None] | None = None
    asked_at: float | None = None  # when the latest change was announced, until a viewer took its push


class Subscription:
    """One connection's view: the latest push per key it has not been given, and when it was last sent anything."""

    def __init__(self, hub: "Hub", wake: Callable[[], None]) -> None:
        self._hub, self.wake = hub, wake
        self.keys: set[ReadKey] = set()
        self.pending: dict[str, Push] = {}
        self.sent: float | None = None

    def take(self) -> list[Frame]:
        """The frames owed now: a beat first when nothing was ever sent (it carries the bound), the pending pushes,
        or a beat when `every` has passed since the last frame; else none."""
        return self._hub._take(self)

    def next_beat_in(self) -> float:
        """Seconds until a beat is due: what the binding waits at most."""
        return self._hub._next_beat_in(self)

    def close(self) -> None:
        self._hub._leave(self)


class Hub:
    def __init__(self, spec_of: Callable[[str], ReadSpec], producer: Producer, ticker: Ticker, clock: Clock,
                 bound: float) -> None:
        """`spec_of(kind)` raises UnknownRead for a kind nobody declared; `bound` is the liveness bound."""
        self._spec_of, self._producer, self._ticker, self._clock = spec_of, producer, ticker, clock
        self.bound = bound
        self.every = bound / 2
        self._lock = threading.RLock()
        self._channels: dict[ReadKey, _Channel] = {}
        self._pushes = 0
        self._reconnects = 0
        self._lag: tuple[float | None, float | None] = (None, None)

    def key(self, raw: str) -> ReadKey:
        key = ReadKey.parse(raw)
        spec = self._spec_of(key.kind)
        if spec.scoped and not key.scope:
            raise UnknownRead(f"{key.kind} needs a scope ({key.kind}{':'}<scope>)")
        if key.scope and not spec.scoped:
            raise UnknownRead(f"{key.kind} takes no scope")
        return key

    def subscribe(self, keys: Iterable[str], seen: Mapping[str, str], wake: Callable[[], None]) -> Subscription:
        """A viewer of `keys`; `seen` maps a key to the version the viewer already holds, so only a different one is
        owed. UnknownRead for a key nobody declared, before anything starts."""
        parsed = list(dict.fromkeys(self.key(k) for k in keys))
        sub = Subscription(self, wake)
        begin: list[ReadKey] = []
        with self._lock:
            if seen:
                self._reconnects += 1
            for key in parsed:
                channel = self._channels.get(key)
                if channel is None:
                    spec = self._spec_of(key.kind)
                    channel = self._channels[key] = _Channel(key, spec)
                    if spec.probe_every is not None:
                        channel.cancel = self._ticker.every(spec.probe_every, lambda k=key: self._producer.produce(k))
                    begin.append(key)
                channel.viewers.add(sub)
                sub.keys.add(key)
                if channel.latest is not None and channel.latest.version != seen.get(str(key)):
                    sub.pending[str(key)] = channel.latest
        for key in begin:
            self._producer.produce(key)
        sub.wake()
        return sub

    def changed(self, kind: str, scope: str | None = None) -> None:
        """An event said `kind` changed (only `scope` when given): every viewed key of it is read again now."""
        now = self._clock.now()
        with self._lock:
            hit = [c.key for c in self._channels.values()
                   if c.key.kind == kind and (scope is None or c.key.scope == scope)]
            for key in hit:
                self._channels[key].asked_at = now
        for key in hit:
            self._producer.produce(key)

    def publish(self, key: ReadKey, answer: Answer) -> None:
        """A producer's answer. Nobody views the key: dropped. The same version as the last: kept for new viewers,
        pushed to none. A new version: the latest push of every viewer is replaced, never queued."""
        with self._lock:
            channel = self._channels.get(key)
            if channel is None:
                return
            push = Push(str(key), version_of(answer, channel.spec.clock_fields),
                        answer.value if channel.spec.send_value else None, answer.error, answer.stale, answer.as_of)
            same = channel.latest is not None and channel.latest.version == push.version
            channel.latest = push
            woken = [] if same else list(channel.viewers)
            for sub in woken:
                sub.pending[push.key] = push
        for sub in woken:
            sub.wake()

    def measures(self) -> Measures:
        with self._lock:
            return Measures(len({s for c in self._channels.values() for s in c.viewers}), len(self._channels),
                            sum(1 for c in self._channels.values() if c.cancel is not None), self._pushes,
                            self._lag[0], self._lag[1], self._reconnects)

    def _take(self, sub: Subscription) -> list[Frame]:
        with self._lock:
            now = self._clock.now()
            frames: list[Frame] = []
            if sub.sent is None or (not sub.pending and now - sub.sent >= self.every):
                frames.append(Beat(self.bound, self.every))
            for push in sub.pending.values():
                frames.append(push)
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
            if sub.sent is None or sub.pending:
                return 0.0
            return max(0.0, sub.sent + self.every - self._clock.now())

    def _leave(self, sub: Subscription) -> None:
        cancels: list[Callable[[], None]] = []
        with self._lock:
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
        for cancel in cancels:
            cancel()
```

```python
# runtime/factory_runtime/live/events.py
"""The names on the wire: every client listens for these two."""

READ = "read"  # a read's new version (and its value, when the read sends one)
BEAT = "beat"  # nothing changed; the stream is alive
```

```python
# runtime/factory_runtime/live/bindings/sse.py
"""Server-Sent Events framing of the hub's frames, and the versions a client resumes with."""

from __future__ import annotations

import json
from dataclasses import asdict

from .. import events
from ..core.model import Beat, Push

VERSION_MARK = "@"


def frame(item: Push | Beat) -> bytes:
    """One SSE message. A push's `id` is its version; a beat names the bound a client may stay unheard."""
    if isinstance(item, Beat):
        return f"event: {events.BEAT}\ndata: {json.dumps(asdict(item))}\n\n".encode()
    return f"id: {item.version}\nevent: {events.READ}\ndata: {json.dumps(asdict(item), default=str)}\n\n".encode()


def parse_seen(entries: list[str]) -> dict[str, str]:
    """`key@version` entries (the `seen` query parameter, repeated) as a map; one with no version is ignored."""
    seen: dict[str, str] = {}
    for entry in entries:
        key, mark, version = entry.rpartition(VERSION_MARK)
        if mark and key and version:
            seen[key] = version
    return seen
```

```python
# runtime/factory_runtime/live/bindings/threaded.py
"""The threaded binding: what the Desk's `ThreadingHTTPServer` runs the hub with."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator, Mapping

from ..core.hub import Hub
from . import sse


class SystemClock:
    def now(self) -> float:
        return time.monotonic()


class ThreadTicker:
    """One daemon thread per ticker, ended by its cancel."""

    def every(self, seconds: float, fn: Callable[[], None]) -> Callable[[], None]:
        stop = threading.Event()

        def run() -> None:
            while not stop.wait(seconds):
                fn()

        threading.Thread(target=run, name="live-ticker", daemon=True).start()
        return stop.set


def stream(hub: Hub, keys: list[str], seen: Mapping[str, str]) -> Iterator[bytes]:
    """The SSE bytes of one connection until the caller closes the iterator (the client went away: a write failed).
    It waits at most until the next beat is due, which the hub derives from the liveness bound."""
    cond = threading.Condition()
    woke = [False]

    def wake() -> None:
        with cond:
            woke[0] = True
            cond.notify_all()

    sub = hub.subscribe(keys, seen, wake)
    try:
        while True:
            for item in sub.take():
                yield sse.frame(item)
            with cond:
                if not woke[0]:
                    cond.wait(sub.next_beat_in())
                woke[0] = False
    finally:
        sub.close()
```

```javascript
// runtime/factory_runtime/live/bindings/web/client.js
// The browser client of the live module: ONE stream for the page's reads, closed while the tab is hidden and
// reopened with the versions it holds, and the page's state as a word. Both page bindings (the Desk's regions, React)
// use it; neither opens a stream of its own.

// The page's state from what the client knows: lost, as of a read that is stale or failed, or live.
export function stateOf({ lost, reads, heardAt }) {
  if (lost) return { state: "lost", at: heardAt };
  const behind = Object.values(reads).filter((r) => r.stale || r.error);
  if (behind.length) {
    const times = behind.map((r) => r.as_of).filter((t) => t !== null && t !== undefined);
    return { state: "asof", at: times.length ? Math.min(...times) : null };
  }
  return { state: "live", at: heardAt };
}

// A region a person is using is never swapped: it has the focus, an open popover, or a field they changed and have not
// sent (its value differs from its default).
export function holds(region, active) {
  if (active && region.contains(active)) return true;
  if (region.querySelector(":popover-open")) return true;
  return [...region.querySelectorAll("input, textarea, select")].some(
    (f) => f.type !== "hidden" && f.type !== "checkbox" && f.value !== f.defaultValue);
}

// Connect the page's reads. `env` carries what the page gives: open(url) -> EventSource-like, now(), timer(fn, ms) ->
// handle, clear(handle), onPush(push), onState({state, at}). Returns {visible(bool), close()}.
export function connect({ url, reads, env, visible = true }) {
  const seen = {};
  const meta = {};
  let source = null, silence = null, bound = null, heardAt = null, lost = false;
  const report = () => env.onState(stateOf({ lost, reads: meta, heardAt }));
  const arm = () => {
    if (silence !== null) env.clear(silence);
    silence = bound === null ? null : env.timer(() => { lost = true; report(); }, bound * 1000);
  };
  const heard = () => { heardAt = env.now(); lost = false; arm(); report(); };
  const start = () => {
    if (source !== null || !visible) return;
    const query = reads.map((r) => "read=" + encodeURIComponent(r))
      .concat(Object.entries(seen).map(([k, v]) => "seen=" + encodeURIComponent(k + "@" + v)));
    source = env.open(url + "?" + query.join("&"));
    source.addEventListener("beat", (e) => { bound = JSON.parse(e.data).bound; heard(); });
    source.addEventListener("read", (e) => {
      const push = JSON.parse(e.data);
      seen[push.key] = push.version;
      meta[push.key] = push;
      heard();
      env.onPush(push);
    });
    source.onerror = () => { lost = true; report(); };  // the browser reconnects by itself
  };
  const stop = () => {
    if (source !== null) { source.close(); source = null; }
    if (silence !== null) { env.clear(silence); silence = null; }
  };
  start();
  return {
    visible(now) { visible = now; if (now) start(); else stop(); },
    close() { visible = false; stop(); },
  };
}
```

```javascript
// runtime/factory_runtime/live/bindings/web/react.js
// The component binding: `useLive(reads)` gives a component the latest value of each read and the page's state.
// A value that arrives while the person has an unsent edit in the part is held back and offered (`pending`).
import { useEffect, useRef, useState } from "react";
import { connect, holds } from "./client.js";

export function useLive(reads, { url = "/live", part = null } = {}) {
  const [values, setValues] = useState({});
  const [pending, setPending] = useState({});
  const [state, setState] = useState({ state: "live", at: null });
  const held = useRef({});
  useEffect(() => {
    const link = connect({
      url, reads, visible: !document.hidden,
      env: {
        open: (u) => new EventSource(u),
        now: () => Date.now() / 1000,
        timer: (fn, ms) => setTimeout(fn, ms),
        clear: (h) => clearTimeout(h),
        onState: setState,
        onPush: (push) => {
          const busy = part && part.current && holds(part.current, document.activeElement);
          if (busy) { held.current[push.key] = push.value; setPending({ ...held.current }); return; }
          setValues((v) => ({ ...v, [push.key]: push.value }));
        },
      },
    });
    const onVisible = () => link.visible(!document.hidden);
    document.addEventListener("visibilitychange", onVisible);
    return () => { document.removeEventListener("visibilitychange", onVisible); link.close(); };
  }, [url, reads.join("|")]);
  const show = () => { setValues((v) => ({ ...v, ...held.current })); held.current = {}; setPending({}); };
  return { values, state, updated: Object.keys(pending).length > 0, show };
}
```

```python
# engine/engine/readings.py  (changes: Reading names its wire key; Kept keeps each key's fetch and says when a read
# is kept; `every`, `settle`, `_ends`, `_a_read_ended` and Kept's `ended` argument are deleted)
@dataclass(frozen=True)
class Reading(Generic[T]):
    value: T | None = None
    read_at: float | None = None
    error: str = ""
    tried_at: float = 0.0
    reader: Reader | None = None
    rereading: bool = False
    wire: str = ""  # "kind" or "kind:scope": the live key a page part subscribes to (Kept.wire)

class Kept(Generic[T]):
    def __init__(self, reader: Reader, background: bool = True, heavy: AbstractContextManager[Any] | None = None,
                 kept: Callable[[Hashable, "Reading[T]"], None] = lambda key, reading: None) -> None:
        self.reader, self.background, self._kept = reader, background, kept
        self.declared, self.fresh = reader, reader.fresh
        self._heavy = heavy if reader.heavy else None
        self._lock = threading.Lock()
        self._settled = threading.Condition(self._lock)
        self._reads: dict[Hashable, Reading[T]] = {}
        self._fetches: dict[Hashable, Callable[[], T | Stamped[T]]] = {}  # each key's last fetch: what a push re-reads
        self._key_locks: dict[Hashable, threading.Lock] = {}
        self._refreshing: set[Hashable] = set()
        self._expired: set[Hashable] = set()
        self._dirty: set[Hashable] = set()

    def wire(self, key: Hashable) -> str:
        """The key as a page names it: the reader's kind, and the key's parts after a colon."""
        parts = key if isinstance(key, tuple) else (key,)
        scope = "|".join(str(p) for p in parts if p not in ("", None))
        return f"{self.reader.kind}:{scope}" if scope else self.reader.kind

    def again_now(self, scope: str) -> bool:
        """Read the key whose wire scope is `scope` again from its last fetch (what the hub's producer calls); False
        when no fetch is known (nobody asked for it yet)."""
        with self._lock:
            found = next(((k, f) for k, f in self._fetches.items() if self.wire(k) == f"{self.reader.kind}:{scope}"
                          or (not scope and self.wire(k) == self.reader.kind)), None)
        if found is None:
            return False
        self.refresh(*found)
        return True

    def _read(self, key: Hashable, fetch: Callable[[], T | Stamped[T]]) -> Reading[T]:
        now = time.time()
        with self._lock:
            self._fetches[key] = fetch
            have = self._reads.get(key, Reading(reader=self.reader, wire=self.wire(key)))
        try:
            value = fetch()
            got: Reading[T] = (Reading(value.value, value.read_at, value.error, now, self.reader, wire=self.wire(key))
                               if isinstance(value, Stamped)
                               else Reading(value, time.time(), "", now, self.reader, wire=self.wire(key)))
        except Unanswered:
            return have
        except Exception as e:  # noqa: BLE001 — a read that fails keeps the last good value, with why
            got = Reading(have.value, have.read_at, _reason(e), now, self.reader, wire=self.wire(key))
        with self._lock:
            self._reads[key] = got
        self._kept(key, got)  # the hub is told a read of this key is kept: a change or its end is a push
        return got
```

```python
# engine/engine/live.py
"""The Desk's wiring of the live module (factory_runtime.live): its reads from the readers it has, its producer over
the kept readings, and the one hub every tab shares (docs/designs/modules.md, the live module)."""

from __future__ import annotations

from collections.abc import Hashable
from typing import Any

from factory_runtime.live.bindings.threaded import SystemClock, ThreadTicker
from factory_runtime.live.core.hub import Hub
from factory_runtime.live.core.model import Answer, ReadKey, ReadSpec, UnknownRead

from engine import api
from engine.readings import Kept, Reading, Readings

CLOCK_FIELDS = frozenset({"read_at", "tried_at"})


class DeskProducer:
    """Produces a viewed key by reading it again behind the page (`Kept.refresh`, one at a time per key); the end of
    that read reaches the hub through `Readings`' kept hook, which calls `answer`."""

    def __init__(self, readings: Readings) -> None:
        self.readings = readings
        self.hub: Hub | None = None

    def produce(self, key: ReadKey) -> None:
        kept = self.readings.of(key.kind)
        if not kept.again_now(key.scope):
            # nobody has asked the Desk for this key yet: there is nothing to re-read, and its first look reads it
            return

    def answer(self, kind: str, reading: Reading[Any]) -> None:
        """A read of `kind` was kept: the hub gets it as an answer, its clock fields apart."""
        assert self.hub is not None
        self.hub.publish(ReadKey.parse(reading.wire),
                         Answer(api.encode(reading.value), reading.error, reading.stale(), reading.read_at))


def specs(readings: Readings) -> "Specs":
    return Specs(readings)


class Specs:
    """`spec_of(kind)` for the hub, derived from the readers as they are tuned now: the reader's own freshness is the
    probe interval, and nothing is a number of this module's."""

    def __init__(self, readings: Readings) -> None:
        self.readings = readings

    def __call__(self, kind: str) -> ReadSpec:
        try:
            kept = self.readings.of(kind)
        except KeyError:
            raise UnknownRead(f"no read named {kind}") from None
        return ReadSpec(kind, scoped=False, clock_fields=CLOCK_FIELDS, probe_every=kept.fresh, send_value=False)


def build(readings: Readings, bound: float) -> tuple[Hub, DeskProducer]:
    producer = DeskProducer(readings)
    hub = Hub(Specs(readings), producer, ThreadTicker(), SystemClock(), bound)
    producer.hub = hub
    return hub, producer
```

The build agent finishes `engine/engine/live.py` on these lines: `Readings.__init__` passes `kept=` a function that calls `DeskProducer.answer`; `Readings.changed` and `Readings.stale` call `hub.changed(kind, subject)` after expiring (the hook is a `Readings(on_change=...)` argument, so `Readings` imports no hub); a reader whose keys take a scope declares `scoped=True` in `Specs` from whether its kept keys are tuples (the reader kinds already say it: `flow.runs` per project, `ci.snapshot` per project). The `Specs` above sets `scoped=False` for the unscoped kinds and the build derives it from `Kept.keys()`; a key that is not yet kept is accepted as a scope of a kind that has any scoped key. This is the only judgment left in the file and `test_live_desk` pins it.

```javascript
// engine/engine/desk/pages.py: SCRIPT — the live block, replacing "live regions" (the page timer, /settled and the
// backoff go). `connect` and `holds` are client.js, inlined before this by assets.py.
(() => {
  const regions = () => [...document.querySelectorAll("[data-live]")];
  if (!regions().length) return;
  const reads = [...new Set(regions().flatMap((r) => (r.dataset.reads || "").split(" ").filter(Boolean)))];
  const words = {live: document.getElementById("live-live"), asof: document.getElementById("live-asof"), lost: document.getElementById("live-lost")};
  const clock = (t) => new Date(t * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
  const show = (s) => {
    for (const [k, el] of Object.entries(words)) if (el) el.hidden = k !== s.state;
    const at = document.querySelector("[data-live-at]");
    if (at) at.textContent = s.at ? clock(s.at) : "";
  };
  let busy = false, again = false, tag = null;
  const swap = (region, next, shown) => {
    const was = new Map([...region.querySelectorAll("details > summary")].map((s) => [s.textContent, s.parentElement.open]));
    const folded = [...region.querySelectorAll("input[data-band]")].filter((b) => !b.checked).map((b) => b.dataset.band);
    const ticked = new Map([...region.querySelectorAll("input[data-keep]")].map((b) => [b.dataset.keep, b.checked]));
    const scrolls = [...region.querySelectorAll("[data-scroll]")].map((s) => s.scrollTop);
    region.innerHTML = next.innerHTML;
    region.dataset.reads = next.dataset.reads;
    region.querySelectorAll("details > summary").forEach((s) => {
      if (was.has(s.textContent)) s.parentElement.open = was.get(s.textContent);
    });
    region.querySelectorAll("input[data-band]").forEach((b) => { if (folded.includes(b.dataset.band)) b.checked = false; });
    region.querySelectorAll("input[data-keep]").forEach((b) => {
      if (ticked.has(b.dataset.keep)) b.checked = ticked.get(b.dataset.keep);
    });
    region.querySelectorAll("[data-scroll]").forEach((s, i) => { s.scrollTop = scrolls[i] || 0; });
    region.classList.remove("updated");
    region.querySelector("[data-updated]")?.remove();
  };
  const hold = (region, next) => {  // the person is using it: say it was updated, and offer it
    region.classList.add("updated");
    if (region.querySelector("[data-updated]")) return;
    const note = document.getElementById("live-updated").content.firstElementChild.cloneNode(true);
    note.querySelector("button").addEventListener("click", () => swap(region, next));
    region.prepend(note);
  };
  const redraw = async () => {  // one page fetch at a time; a push that comes meanwhile asks for one more
    if (busy) { again = true; return; }
    busy = true;
    try {
      do {
        again = false;
        const res = await fetch(location.href, {credentials: "same-origin", headers: tag ? {"If-None-Match": tag} : {}});
        if (res.status !== 200) continue;
        const fresh = new DOMParser().parseFromString(await res.text(), "text/html");
        let all = true;
        for (const region of regions()) {
          const next = fresh.getElementById(region.id);
          if (!next && "reload" in region.dataset) { location.reload(); return; }  // a page whose first read came back
          if (!next) continue;
          if (holds(region, document.activeElement)) { hold(region, next); all = false; continue; }
          swap(region, next);
        }
        tag = all ? res.headers.get("ETag") : null;
        document.dispatchEvent(new Event("factory:updated"));
      } while (again);
    } finally { busy = false; }
  };
  const link = connect({
    url: "/live", reads, visible: !document.hidden,
    env: {open: (u) => new EventSource(u), now: () => Date.now() / 1000, timer: (f, ms) => setTimeout(f, ms),
          clear: (h) => clearTimeout(h), onState: show, onPush: () => { redraw(); }},
  });
  document.addEventListener("visibilitychange", () => link.visible(!document.hidden));
})();
```

```python
# plugins/factory/sfactory/ui/html.py  (replaces `live`; adds the state word and the updated note)
def live(region: str, reads: Sequence[str], body: str) -> str:
    """A part of a page kept current while it is open: it names the reads it draws (`Reading.wire`), the page
    subscribes to the union of every part's reads over one stream, and a push of one of them swaps this part's new HTML
    in place (desk.js). A part the person is using is left as it is and says it was updated. Read-only parts only."""
    names = " ".join(dict.fromkeys(reads))
    return f'<div class="live" id="live-{e(region)}" data-live data-reads="{e(names)}">{body}</div>'


def live_state() -> str:
    """The page's state as a word and a shape, in the top bar: all three drawn, one shown by the client. Never colour
    alone: each is a status of status.py."""
    one = lambda key, hidden: (f'<span id="live-{key}"{" hidden" if hidden else ""}>{mark(key, status.status(key).word)}'
                               f'{" <span data-live-at></span>" if key != "live" else ""}</span>')
    return ('<span class="live-state" role="status" aria-live="polite">'
            + one("live", False) + one("asof", True) + one("lost", True) + "</span>")


def updated_note() -> str:
    """The note a held part shows: it was updated, and a way to show it (a template the client copies)."""
    return ('<template id="live-updated"><p class="note updated-note" data-updated role="status">Updated '
            '<button type="button" class="link">Show</button></p></template>')
```

```python
# plugins/factory/sfactory/status.py  (three entries added to STATUSES, after "reading")
    Status("live", "Live", "●", INFO, _DOT),  # the page hears every change as it is made
    Status("asof", "As of", "◷", NEUTRAL, _CLOCK),  # a read the page shows is stale or failed: its time is said
    Status("lost", "Connection lost", "▲", ATTENTION, _TRIANGLE),  # nothing heard for the liveness bound: last values
```

```python
# engine/engine/desk/server.py  (inside Desk.handle, replacing the `/settled` branch; the Handler streams a Stream)
        if parts.path == "/live":  # one stream per tab (and the API's): a person's own token or cookie, as any read
            query = parse_qs(parts.query, keep_blank_values=True)
            try:
                chunks = threaded.stream(self.hub, query.get("read", []), sse.parse_seen(query.get("seen", [])))
            except UnknownRead as e:
                return refused(422, f"Solo Desk: {e}\n")
            return Response(200, b"", "text/event-stream", {"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
                            stream=chunks)
```

```python
# engine/engine/desk/server.py  (Response gains `stream`; the Handler writes it until the client goes)
@dataclass
class Response:
    status: int
    body: str | bytes
    content_type: str = "text/html; charset=utf-8"
    headers: dict[str, str] = field(default_factory=dict)
    stream: Iterator[bytes] | None = None  # an open stream (/live): written chunk by chunk, closed when a write fails

# in Handler._serve, after `self.end_headers()`:
        if resp.stream is not None:
            try:
                for chunk in resp.stream:
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass  # the tab closed or went hidden: its viewer leaves the hub below
            finally:
                resp.stream.close()
            self.close_connection = True
            return
```

```python
# plugins/factory/sfactory/livecheck.py
"""`factory live check`: every page that shows data stays current through the live module, so no page code polls on
its own timer or opens a stream of its own (engineering rules §6, docs/designs/modules.md). It reads `[live]` in
.factory.toml:

    [live]
    pages = ["engine/engine/desk/*.py", "frontend/**/*.js"]     # the page code (globs) the check reads
    [live.exempt]                                               # a file that may, each with why
    "frontend/chat/stream.js" = "the chat reply stream: a reply, not a read"

and fails on a file of `pages` that names a self-timed poll (`setInterval`, `setTimeout` that calls `fetch`, a
`refetchInterval`) or opens a stream (`EventSource`, `WebSocket`, `text/event-stream`, `EventSourceResponse`). The
module's own client is not page code and is never in `pages`. A repo with no `[live]` section is not checked."""

from __future__ import annotations

import fnmatch
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

KEYS = ("pages", "exempt")

MARKERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("a timer", re.compile(r"\bsetInterval\s*\(|\brefetchInterval\b|\bsetTimeout\s*\([^;]*\bfetch\s*\(")),
    ("its own stream", re.compile(r"\bnew\s+EventSource\b|\bnew\s+WebSocket\b|\btext/event-stream\b|\bEventSourceResponse\b")),
)


class LiveSettingsError(ValueError):
    pass


@dataclass(frozen=True)
class LiveSettings:
    pages: tuple[str, ...] = ()
    exempt: dict[str, str] = field(default_factory=dict)

    @property
    def on(self) -> bool:
        return bool(self.pages)


def parse(raw: object, source: Path) -> LiveSettings:
    if raw is None:
        return LiveSettings()
    if not isinstance(raw, dict):
        raise LiveSettingsError(f"{source}: [live] must be a table")
    unknown = sorted(set(raw) - set(KEYS))
    if unknown:
        raise LiveSettingsError(f"{source}: [live] has no key {', '.join(unknown)} (it takes {', '.join(KEYS)})")
    pages, exempt = raw.get("pages", []), raw.get("exempt", {})
    if not isinstance(pages, list) or not all(isinstance(p, str) for p in pages):
        raise LiveSettingsError(f"{source}: [live] pages is a list of globs")
    if not isinstance(exempt, dict) or not all(isinstance(k, str) and isinstance(v, str) and v for k, v in exempt.items()):
        raise LiveSettingsError(f"{source}: [live.exempt] maps each file to why it may")
    return LiveSettings(tuple(pages), dict(exempt))


def tracked(root: Path) -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True).stdout
    return out.splitlines()


def scan(root: Path, settings: LiveSettings, files: list[str]) -> list[str]:
    """One line per finding: `path:line: names <what>: use a live read (docs/designs/modules.md), or exempt it with why`."""
    found = []
    for path in files:
        if not any(fnmatch.fnmatch(path, g) for g in settings.pages) or path in settings.exempt:
            continue
        if any(fnmatch.fnmatch(path, g) for g in settings.exempt):
            continue
        for number, line in enumerate((root / path).read_text(errors="replace").splitlines(), 1):
            for what, pattern in MARKERS:
                if pattern.search(line):
                    found.append(f"{path}:{number}: names {what}: draw the part with `live` over a read "
                                 "(docs/designs/modules.md, the live module), or list the file under [live.exempt] with why")
    return found


def check(root: Path, settings: LiveSettings) -> int:
    if not settings.on:
        return 0
    found = scan(root, settings, tracked(root))
    for line in found:
        print(line)
    return 1 if found else 0
```

`engine/engine/desk/pages.py` is page code that holds the Desk's one script, and the Desk's script is where `EventSource` now lives (through `connect`). The `[live]` table therefore lists the Desk's page modules in `pages` and puts `engine/engine/desk/pages.py` under `[live.exempt]` with the reason "the one script holds the Desk's single `EventSource`, through the module's client"; `engine/engine/desk/server.py` and `engine/engine/live.py` are not page code and are not in `pages`.

## Principles

- principles.reuse: Weighed and reused: FamilyOffice's hub (its rules are the contract; its enum-of-topics, per-topic interval and asyncio core are not taken), the Desk's `Readings`/`Kept` (the producer, the dirty re-read and `Readings.changed/stale` are the change source; `/settled` and `every()` are deleted, since a kept read's end is now the push), `ui.live` and the one script's swap, `status.py` for the three states, the `[os]` check's shape for `[live]`, the API table for the read and stream. New only where none fits: a hub (nothing keeps viewers per key), a client (nothing opens one stream per tab).
- principles.a-flow: A change is made through the existing actions and flows (rule 9); the hub only announces what already changed. No process is hard-coded: which page shows which read is the page's declaration.
- principles.generic: The module names no project, page or domain: reads are keys, specs are data, bindings are per framework. The Desk is one house using it; the React hook and the project check serve any house; FamilyOffice is named only here as an example, never in code.
- principles.root-cause: The root cause of stale pages is that no mechanism connects a write to a drawn page, so each page invented a timer. The fix is the connection (one hub, versions, one stream) and the project check that refuses a new page's own timer or stream, so the next page is live by construction.
- principles.simple: Each part has a stated case: hub (one producer per key), versions (no push without a change), beats (true "as of"), client (hidden close, resume), holds (never disturb), state word, check. No regions-only endpoint, no second transport, no new setting.
- principles.prior-art: FamilyOffice's hub, Phoenix LiveView / HTMX SSE, Postgres `LISTEN/NOTIFY` and Firestore listeners, and `EventSource` itself were read: what is taken and left is in the table in Technical Design.
- principles.scales: A new read is one `READERS` entry (data) and a part naming it; a hundred scopes are a hundred channels, each with one producer, cost only while viewed. Viewers cost a subscription and a thread each; the latest-per-key hold bounds memory.
- principles.a-setting: No new setting. Freshness is the existing `[readings."<kind>"] fresh_seconds`, the bound is the existing `heartbeat_timeout_seconds`, the beat is derived from it; nothing tunable is left.
- principles.one-owner: Versions and change tests: the core's `version_of`. The wire names: `events.py`. A read's freshness: `READERS`. The page's state words: `status.py`. Where pages may not poll: `[live]`. The client: `client.js`, inlined by the Desk and imported by React, never copied.
- principles.one-pattern: The state word, its shapes and the "Updated" note are added to the design system (`design-system.md`) with a sample on `/design`; no page draws its own.
- principles.decision-first: The state word sits in the top bar of every page, first thing read, before the page's data; a held part says "Updated" where the person is looking.
- principles.no-magic-values: No poll or interval is chosen here. Change: an event first (`Readings.changed`, `stale`), else the reader's declared freshness while viewed. The beat is `bound / 2` (derived, and why: one lost beat still lands inside the bound). Lost: `bound` of silence, the server's own number carried by its first beat; written reason for the one timer: a half-open connection sends no event. Tests drive a `FakeClock` and `FakeTicker`; none sleeps.
- principles.code-over-agent: No agent step; the module, the check and the wiring are code. The check is run by `factory live check` and a test, not by an agent's reading.

## Constraints & Verification

- Names: package `factory_runtime.live` (`core/`, `ports.py`, `events.py`, `bindings/`, `testing/`), the Desk's wiring `engine/engine/live.py`, the check `sfactory/livecheck.py`, the CLI `factory live check`, `factory engine live`, `factory engine watch`.
- The core (`live/core`, `ports.py`, `events.py`) imports only the standard library and itself and reads no environment (the module contract); the bindings import the core, never the reverse; `engine/engine/readings.py` imports no hub (it takes `kept=` and `on_change=` callables).
- Errors: an unknown read or a scope mismatch is `UnknownRead`, and `/live` answers 422 with its words before streaming. A producer failure is an `Answer(error=...)` pushed as data, never a dropped stream. A write to a closed stream ends the connection and the generator's `finally` leaves the hub. `Hub.publish` for a key nobody views is dropped. `hub.changed` for a kind nobody views does nothing.
- A push carries no data a person may not read: `/live` is served only after the Desk's own auth (cookie or token), as every route; the API's stream takes the bearer token the API takes.
- Delete, do not keep: `every()`, `Readings.settle`, `Readings._ends`, `/settled`, `data-every`, `Reader`'s "asks again" wording; no alias of `ui.live(region, every, body)`.
- A part is `live` only if read-only (as before). No new `setInterval`/`EventSource` outside the client, the Desk's one script (exempt, with why) and the tests' stand-ins.
- Not done: no change to a flow, block or skill; no FamilyOffice file changes; no ASGI binding; nothing sleeps in a test.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | `HubContract` on fakes: one producer and one ticker per key for any viewers, stopped with the last | `runtime/tests/test_live_hub.py` | unit | Two subscriptions to one key start one ticker and one first produce; closing both cancels the ticker and drops the channel. |
| 2 | No push without a change | same | unit | An answer whose only difference is a clock field is kept for new viewers and pushed to none; a changed value, error or stale flag is pushed. |
| 3 | Latest wins | same | unit | Three answers before a take leave one pending push per key: the last. |
| 4 | Heartbeat from the bound | same | unit | The first take is a beat carrying `bound` and `bound/2`; none is due before `every` on the fake clock, one is due at it. |
| 5 | Resume by versions | same | unit | A subscription whose `seen` equals the latest version is owed nothing; a different one is owed that push. |
| 6 | Unknown and scope errors | same | unit | An undeclared kind, a scope on an unscoped read and a missing scope raise `UnknownRead` before anything starts. |
| 7 | Measures and lag | same | unit | Viewers, keys, producers, pushes, reconnects and lag (change announced → taken) on the fake clock. |
| 8 | The core imports no framework | `runtime/tests/test_module_contract.py` (existing check, now covering `live/`) | unit | Run unchanged: `live/core`, `ports.py`, `events.py` stay clean. |
| 9 | SSE framing and `seen` parsing | `runtime/tests/test_live_stream.py` | unit | `frame` for a push and a beat; `parse_seen` keeps keys containing `:` and ignores an entry with no version. |
| 10 | `stream()` through a real hub | same | integration | A thread-driven hub and a fake producer: a publish yields a frame, a close ends the generator and removes the viewer. |
| 11 | Client conformance (Desk binding adapter and React hook) | `runtime/tests/test_live_client.py` | integration | Under node with fake `EventSource`, timers and visibility: one stream per page; closed while hidden and reopened with `seen`; `lost` after `bound` of silence and on error; `asof` for a stale read; `holds` true for focus, open popover and an edited field, false otherwise; the React hook holds a push while the part is held. |
| 12 | The Desk's producer | `engine/tests/test_live_desk.py` | integration | A kept read changed by `Readings.changed` re-reads from its stored fetch and the hub pushes once; an unchanged re-read pushes nothing; a probed kind's ticker uses the reader's tuned `fresh`. |
| 13 | `/live` route | same | integration | Served after auth; a bad read is 422; a first read's end arrives as a push (the `/settled` replacement); the client leaving frees its viewer. |
| 14 | Measures in every face | same | integration | The `live` read returns the hub's measures; `factory engine live` and the Desk's part show them. |
| 15 | A push-driven redraw reads only what is kept | `engine/tests/test_live_reads.py` | integration | The existing walk, over `data-reads` pages. |
| 16 | Readings after the change | `engine/tests/test_readings.py` | unit | `every`/`settle` cases gone; `Kept` hook called per kept read; `again_now` re-reads from the stored fetch. |
| 17 | The page script | `tests/test_page_scripts.py` | integration | Node runs the new live block over the stand-in document: a push redraws once, a held region gets the note, no timer is set. |
| 18 | The check | `tests/test_livecheck.py` | unit | A timer and a stream in a page file are found; an exempt file and a non-page file are not; settings errors; the repo itself is clean. |
| 19 | Samples | `engine/tests/test_desk_samples.py` (existing) | integration | The `/design` sample draws the three states and the updated note. |

Reuse: `FakeClock`/`FakeTicker`/`FakeProducer` (new, in the module's test kit), `tests/isolation.need_node`, the Desk's `Isolated`/`Served` fixtures and `desk_branches()` from `test_desk_samples`, `repo_fixture.make_repo`.

## Looks

```toml
[[look]]
id = "state"
page = "/design"
widths = [390, 1280]
schemes = ["light", "dark"]

[[look]]
id = "overview"
page = "/"
widths = [390, 1280]
schemes = ["light", "dark"]
```

## Implementation Checklist

1. Create `runtime/factory_runtime/live/core/model.py`, `runtime/factory_runtime/live/core/__init__.py` and `runtime/factory_runtime/live/ports.py` as in Code Examples.
2. Create `runtime/factory_runtime/live/core/hub.py`, `runtime/factory_runtime/live/events.py` and `runtime/factory_runtime/live/__init__.py`.
3. Create `runtime/factory_runtime/live/testing/fakes.py`, `runtime/factory_runtime/live/testing/__init__.py` and `runtime/factory_runtime/live/testing/conformance.py` (`HubContract`, the cases of Testing rows 1 to 7).
4. Create `runtime/tests/test_live_hub.py` running `HubContract` on the fakes and see it pass.
5. Create `runtime/factory_runtime/live/bindings/__init__.py`, `runtime/factory_runtime/live/bindings/sse.py` and `runtime/factory_runtime/live/bindings/threaded.py`, and `runtime/tests/test_live_stream.py`.
6. Create `runtime/factory_runtime/live/bindings/web/client.js`, `runtime/factory_runtime/live/bindings/web/react.js` and `runtime/factory_runtime/live/testing/client_conformance.js`; modify `runtime/pyproject.toml` to ship the `.js` files; create `runtime/tests/test_live_client.py`.
7. Modify `engine/engine/readings.py`: `Reading.wire`, `Kept.wire`, the stored fetches, `again_now`, the `kept=` hook and an `on_change=` argument that `Readings.changed` and `Readings.stale` call; delete `every`, `settle` and the ended-counter.
8. Create `engine/engine/live.py` (producer, specs, `build`) and modify `engine/engine/desk/server.py`: build the hub from `heartbeat_timeout_seconds`, serve `GET /live`, add `Response.stream`, the Handler's stream write and the announcing of changes to the hub; delete `/settled`.
9. Modify `plugins/factory/sfactory/status.py` (the three states) and `plugins/factory/sfactory/ui/html.py` (`live`, `live_state`, `updated_note`).
10. Modify `engine/engine/desk/assets.py` to inline `runtime/factory_runtime/live/bindings/web/client.js` ahead of the pages' script, and `engine/engine/desk/pages.py`: the new live block, `live_region` over readings, the state word and the `<template>` in the frame, the hub's measures part beside the readings table.
11. Modify `engine/engine/desk/ci_pages.py`, `engine/engine/desk/flows_pages.py`, `engine/engine/desk/inbox_pages.py`, `engine/engine/desk/overview.py` and `engine/engine/desk/repos.py` so each live region names the readings it draws.
12. Modify `engine/engine/desk/samples.py` with the state sample and the updated-note sample.
13. Modify `engine/engine/api.py` (the `live` read and the stream declared in the table) and `engine/engine/cli.py` (`factory engine live`, `factory engine watch READ`, authenticating the way the CLI's other desk calls do).
14. Create `plugins/factory/sfactory/livecheck.py`; modify `plugins/factory/sfactory/config.py` and `plugins/factory/sfactory/cli.py`; modify `.factory.toml` (`[live]`) and `CLAUDE.md` (the self-check line); create `tests/test_livecheck.py`.
15. Create `engine/tests/test_live_desk.py`; modify `engine/tests/test_readings.py`, `engine/tests/test_live_reads.py` and `tests/test_page_scripts.py`.
16. Modify `docs/designs/modules.md`, `docs/designs/desk.md` and `docs/designs/design-system.md` to say what is true now.
17. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [ ] `runtime/factory_runtime/live/` holds a core, ports, a threaded binding, a browser client and a React hook, and `HubContract` plus the client conformance pass on both page bindings (tests 1 to 7, 11).
- [ ] The core imports only the standard library and itself, and `Readings` imports no hub (the module contract check; `engine/engine/readings.py`).
- [ ] A change announced by `Readings.changed` reaches a viewing tab as one push and a re-read with an unchanged payload reaches none (`test_live_desk`).
- [ ] No Desk page sets a timer to redraw: `data-every`, `every()`, `Readings.settle` and `/settled` are gone (`tests/test_page_scripts.py`, `factory live check` clean on this repo).
- [ ] A held part (focus, open popover, an unsent edit) is not swapped and shows "Updated" with a way to show it (test 11, 17).
- [ ] Every page's top bar shows live, as-of or connection-lost as a word and a shape, never colour alone, at phone and desk width and in both themes (look:state, look:overview).
- [ ] `GET /live` and `factory engine watch` carry the same stream; the `live` read, `factory engine live` and the Desk show viewers, keys, producers, pushes, lag and reconnects (test 13, 14).
- [ ] `factory live check` finds a page's own timer or stream, takes `[live.exempt]` with why, and `tests/test_livecheck.py` runs it on this repo clean.
- [ ] `docs/designs/modules.md`, `docs/designs/desk.md` and `docs/designs/design-system.md` say what is true now.

## Open Questions

- [ ] Split? About 47 files, but the Desk and its tests cannot ship before the module, and a half-live Desk keeps two mechanisms. Recommended: one task, built in the checklist's order; if it must split, cut after item 6 (the module, with its suite and both bindings, usable on its own) and after item 16 (the Desk, API, CLI, measures and check).
- [ ] FamilyOffice's move (its three topics, its polling hooks, an asyncio transport binding passing `HubContract`, its hub removed) is in its repo, through its flow. Recommended: a separate task there, blocked by this one and its pin move; this design ships the React hook and the contract it needs.
- [ ] A worker process's writes to the run log are not heard by the Desk process, so a local reader is also probed at its declared `fresh` while viewed. Recommended: keep that, and file a follow-up for the run log's one writer to announce a change to a running Desk (then those reads drop their probe).
- [ ] A push makes a page fetch itself once, the existing path. Recommended: keep, and add a regions-only fragment endpoint only if a measure shows the fetch costing something.
- [ ] The React binding ships as source in the runtime package and the product copies it at its pin move. Recommended: keep until a second JS product exists.
