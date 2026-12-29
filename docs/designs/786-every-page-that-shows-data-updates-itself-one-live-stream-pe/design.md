# #786: Every page that shows data updates itself: one live stream per tab, pushed on change, the same module in the Desk and every project

**Design:** approved

## Description

Pages that show data are drawn once and then go stale: the Desk reloads a region on a page timer (`data-every`, a `setTimeout` in its one script) and waits on `/settled` for a value being read; FamilyOffice has a good hub for three topics but each producer polls on an interval and other pages still poll on their own. This adds one runtime module, `factory_runtime.live` (framework-free core, ports, a threaded stream binding, a browser client, a server-rendered regions binding and a React hook, one conformance suite), that pushes a read's new version to every tab that shows it, from the write when the factory holds the write and from a probe at the read's own declared freshness when it cannot tell. Writes to the factory's own record happen in other processes (the worker's activities, a step's CLI), so each announces itself to the Desk on this machine: a store's commit and an activity's end send a change notice the Desk's hub hears. The Desk moves onto it (its page timer and `/settled` go), the API and CLI offer the same stream through one entry of the table, the hub's measures are shown, and a project check refuses a page that polls on its own timer or opens a stream of its own. FamilyOffice's move is its own task in its repo (Open Questions).

## Files to Create/Modify

| # | File | Action | Description |
|---|---|---|---|
| 1 | `runtime/factory_runtime/live/__init__.py` | Create | The module's public names: `Hub`, `ReadSpec`, `ReadKey`, `Answer`, `Push`, `Beat`, `Scope`, ports. |
| 2 | `runtime/factory_runtime/live/core/__init__.py` | Create | Marks the core (the module contract's `core/`); re-exports model and hub. |
| 3 | `runtime/factory_runtime/live/core/model.py` | Create | Read keys, the scope rule (none, needed, optional), specs, answers, pushes, beats and the version (the change test without clock fields). |
| 4 | `runtime/factory_runtime/live/core/hub.py` | Create | The hub: one channel per key, one producer per key, latest-wins subscriptions, heartbeat derived from the liveness bound read at each use, resume by versions, measures. |
| 5 | `runtime/factory_runtime/live/ports.py` | Create | `Clock`, `Producer`, `Ticker`, `ChangeSource`: what the core needs and what tells it. |
| 6 | `runtime/factory_runtime/live/events.py` | Create | The wire's event names (`read`, `beat`) the stream and the clients share. |
| 7 | `runtime/factory_runtime/live/bindings/__init__.py` | Create | Package marker for the bindings. |
| 8 | `runtime/factory_runtime/live/bindings/sse.py` | Create | Server-Sent Events framing of a push or beat, and parsing of the `seen` versions a client resumes with. |
| 9 | `runtime/factory_runtime/live/bindings/threaded.py` | Create | The threaded binding: system clock, a thread ticker and `stream()`, which subscribes before it returns (an unknown read raises at once) and then yields one connection's frames. |
| 10 | `runtime/factory_runtime/live/bindings/web/client.js` | Create | The browser client every page binding uses: one stream (it opens the `EventSource` itself), closed while hidden, resumed from the versions seen, the page's state, and `holds` (never swap under a person's input). |
| 11 | `runtime/factory_runtime/live/bindings/web/regions.js` | Create | The server-rendered binding: a push makes the page fetch itself once and swap its named regions, holding one the person is using with the "Updated · Show" note. |
| 12 | `runtime/factory_runtime/live/bindings/web/react.js` | Create | The component binding: `useLive(reads)` returns the latest values and the state, applied through `holds`. |
| 13 | `runtime/factory_runtime/live/testing/__init__.py` | Create | Package marker for the test kit. |
| 14 | `runtime/factory_runtime/live/testing/fakes.py` | Create | `FakeClock`, `FakeTicker`, `FakeProducer`: drive time and answers by hand. |
| 15 | `runtime/factory_runtime/live/testing/conformance.py` | Create | `HubContract` (one producer per key, no push without a change, latest wins, heartbeat, resume, stop at the last viewer) and `TickerContract` (calls again and again, stops at its cancel), each run on the fakes and on the threaded binding. |
| 16 | `runtime/factory_runtime/live/testing/client_conformance.js` | Create | The browser cases every page binding must pass, run by node over fake `EventSource`, timers, visibility and document, on `regions.js` and on `react.js`. |
| 17 | `runtime/factory_runtime/live/testing/react_stub.js` | Create | The stand-in `react` module (`useState`, `useEffect`, `useRef`) node maps in when it runs `react.js` under the client conformance: no npm dependency. |
| 18 | `runtime/pyproject.toml` | Modify | Ship the `.js` files of `live/bindings/web` and `live/testing` as package data. |
| 19 | `runtime/tests/node.py` | Create | The runtime tests' own node guard: skipped where node is missing, a failure when `CI` is set (the runtime job cannot import the repo's `tests/isolation`). |
| 20 | `runtime/tests/test_live_hub.py` | Create | Runs `HubContract` and `TickerContract` on the fakes, plus the core's own edge cases. |
| 21 | `runtime/tests/test_live_stream.py` | Create | The SSE framing, the threaded `stream()` through a real hub, and `TickerContract` on `ThreadTicker`. |
| 22 | `runtime/tests/test_live_client.py` | Create | Runs the client conformance under node on `regions.js` and `react.js`, loaded from the installed package (`importlib.resources`), so it also proves the package data ships. |
| 23 | `.github/workflows/ci.yml` | Modify | The runtime job sets up node, so `test_live_client` runs there and is never skipped. |
| 24 | `engine/engine/live.py` | Create | The engine's wiring of the module: its specs from the readers, its producer over `Kept`, the one hub, the measures, the Desk's listener for change notices (its `ChangeSource`) and the worker's activity interceptor that announces an activity's end. |
| 25 | `engine/engine/readings.py` | Modify | A `Reader` declares its scope and whether it is local; each kind's fetch is declared once and takes the wire scope; a kept read names its wire key and says when it is kept and when it turns stale; `every`, `settle` and the ended-counter go. |
| 26 | `plugins/factory/sfactory/stores.py` | Modify | `announce(kind, subject)`: a change notice to the Desk on this machine, never waiting and silent when no Desk listens; `open_db`'s connections announce on a commit that changed rows; the notice socket is a declared `Place`. |
| 27 | `engine/engine/worker.py` | Modify | Registers the activity interceptor from `engine/engine/live.py`: every activity's end announces a change. |
| 28 | `engine/engine/activities/feeds.py` | Modify | Announces each `(kind, subject)` the feed's events said changed, beside expiring its own reads. |
| 29 | `engine/engine/desk/server.py` | Modify | `GET /live` streams the hub to the page through the table's stream handler; `/settled` and the page-level reading wait go; the Desk's own changes tell the hub; the Desk's settings read through each kind's declared fetch. |
| 30 | `engine/engine/desk/pages.py` | Modify | The one script's live block is one wiring call of `regions.js`; `live_region` names the readings it draws; the page's state word (drawn when the page has a live part); the hub's measures part on the System page. |
| 31 | `engine/engine/desk/assets.py` | Modify | Serve the runtime's `client.js` and `regions.js` inside the one script, their `export` keywords and `regions.js`'s import line dropped. |
| 32 | `engine/engine/desk/ci_pages.py` | Modify | Its live regions name their readings instead of an interval, and read through the kind's declared fetch. |
| 33 | `engine/engine/desk/flows_pages.py` | Modify | Same. |
| 34 | `engine/engine/desk/inbox_pages.py` | Modify | Same. |
| 35 | `engine/engine/desk/overview.py` | Modify | Same. |
| 36 | `engine/engine/desk/repos.py` | Modify | Same. |
| 37 | `engine/engine/desk/samples.py` | Modify | A sample of the state word in its five states and of an "Updated" part on `/design`. |
| 38 | `plugins/factory/sfactory/ui/html.py` | Modify | `live(region, reads, body)` replaces `live(region, every, body)`; `live_state()` draws the state word; `updated_note()`; `as_of` says the read's time of day in a `<time>` the one script formats, not an age. |
| 39 | `plugins/factory/sfactory/ui/fmt.py` | Modify | `clock(at)`: a time of day (HH:MM, 24-hour; the date too when it is not today) and `iso(at)`, what `ui.clock` writes. |
| 40 | `plugins/factory/sfactory/status.py` | Modify | Three states, `connecting`, `live` and `lost`, each with a word and a shape; stale and failed reuse `degraded` and `unknown`, as `ui.as_of` does. |
| 41 | `engine/engine/api.py` | Modify | The one table gains a `Stream` entry kind: the `live` stream at `/api/v1/live` (scope `read`), served by one handler the Desk's `/live` also calls; and the `live` read (the hub's measures). |
| 42 | `engine/engine/cli.py` | Modify | `factory engine live` (the measures) and `factory engine watch READ` (the table's stream, with the CLI's token). |
| 43 | `.skillcheck.toml` | Modify | Two `[[banned]]` page rules over the Desk modules and UI parts: no page timer, no stream of its own. |
| 44 | `plugins/factory/skillcheck/config.py` | Modify | A `[[banned]]` rule's `paths` is unset (docs) or set (the files it names, code too). |
| 45 | `plugins/factory/skillcheck/checks.py` | Modify | `discover` reads the code files a rule's `paths` name; only the rules that name them check them. |
| 46 | `tests/test_skillcheck.py` | Modify | Tests for code under a `[[banned]]` rule and for the two page rules. |
| 47 | `CLAUDE.md` | Modify | Rules file: no `factory live check` line in the self-checks list. Departure: the page rule is two `[[banned]]` rules in `.skillcheck.toml` (the last Open Question), not a check of its own, so no `sfactory/livecheck.py`, `[live]` or CLI command is built and `skillcheck --strict` already holds the rule. |
| 49 | `tests/test_stores.py` | Modify | A commit that changed rows announces its store once; one that changed none announces nothing; with no listener `announce` returns at once and says nothing. |
| 50 | `engine/tests/test_live_desk.py` | Create | The Desk's producer, declared scopes and fetches, change notices, the stream route and the API stream, the measures. |
| 51 | `engine/tests/test_readings.py` | Modify | Drop the `every`/`settle` cases; add the declared scope and fetch, the kept-read hook and `stale_at`. |
| 52 | `engine/tests/test_live_reads.py` | Modify | A push-driven redraw reads only what the Desk keeps (its walk uses `data-reads`). |
| 53 | `engine/tests/test_desk_samples.py` | Modify | The `/design` sample's five states, their words and times, and the updated note. |
| 54 | `tests/test_page_scripts.py` | Modify | The page script test runs the assembled script under node. |
| 55 | `docs/designs/modules.md` | Modify | Section 9 table: the `live` module; the shape of a client-side binding. |
| 56 | `docs/designs/desk.md` | Modify | How a Desk page stays current: notices, pushes, the state word, "Updated" parts. |
| 57 | `docs/designs/design-system.md` | Modify | The state word, the "Updated" marker and times of day as parts of the design system. |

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
 the Desk's own change ── Readings.changed / stale ─────────────────┐
 another process on this machine (an activity's end, a store's      │
   commit, a feed's stale pairs) ── stores.announce ─► live.sock ───┤ Desk's listener: hub.changed(kind, subject)
 every viewed read: re-read at its reader's fresh (period) ─────────┤
                                                                     v
   Producer.produce(key) ──► kept and fresh? publish it : read again via the kind's declared fetch ──► hub.publish
                                                                     │ version = hash(value minus clock fields)
                                  same version ──► nothing        new version ──► latest per key, per subscription
                                                                                      │
   tab: ONE EventSource /live?read=a&read=b:scope&seen=a@v1 ◄── stream(): beat, read, read …
        │ client.js: closed while hidden · reopened with seen · silence > bound = lost
        └─ regions.js (the Desk): push → fetch the page once → swap regions (never one under input)
           react.js: push → state (never over a dirty field)
```

- **A read is the unit, declared once.** `ReadSpec(kind, scope, clock_fields, probe_every, send_value)`. The Desk's specs are derived from the `READERS` it already has: `kind`; `scope` from the reader's own declaration (`Reader.scope`: `none`, `needed` for a read per project or per run, `optional` for one read both ways, as `flows.figures` is, overall and by days); `reread_every` = the reader's declared (or `engine.toml`-tuned) `fresh`, for every reader, local ones too (departure: it was none for a local one); `accepts` = the kind's existence test for a scope; `clock_fields` = the reading's own clock (`read_at`, `tried_at`, which are not in the pushed value); `send_value=False` (the Desk redraws on the server). How a key is read is declared once too: each kind's fetch is registered with `Readings.declare(kind, fetch)`, taking the wire scope (a string, or none), and pages read with `readings.read(kind, scope)`; the producer calls the same fetch, so a key no page has drawn since the Desk started (a tab reconnecting after a restart, a CLI `watch`) is read like any other. A kind's keys are its wire scopes: a key that was a tuple is one string its fetch parses (`project|days`), and a key that was the Desk's `settings.repos` is no scope (the fetch reads the settings as loaded now). A page part names the reads it draws by the `Reading` objects it was given (`Reading.wire`): `live_region` derives `data-reads` from them, so no page writes code to be live.
- **Change comes from events first.** Three sources tell the hub, and none is a timer. (1) The Desk's own change: `Readings.changed` and `Readings.stale` take an `on_change=` callable that calls `hub.changed(kind, subject)` after expiring. (2) A write in another process on this machine: every write to the factory's own record is a flow's (rule 9), so it happens in a worker's activity or a step's CLI, which the Desk process does not hear. Each announces itself with `stores.announce(kind, subject)`, a datagram to the Desk's notice socket (`live.sock`, a declared `Place` in the state folder): `open_db`'s connections announce on every commit that changed rows, the worker's activity interceptor announces every activity's end, and the feed activity announces each `(kind, subject)` its events said changed (what it already passes to its own `Readings.stale`). A notice with no kind means every local kind, as `Readings.stale()` with no kind does. The Desk's listener thread (`engine/engine/live.py`, the `ChangeSource` port) calls `hub.changed`; only viewed keys are read again, `Kept` makes calls during a read into one more read after it, and the change test drops a re-read that found nothing new. (3) Every viewed read is re-read at its period (`reread_every`, the reader's `fresh` as tuned now, read again at each tick), by one ticker per viewed key started with the first viewer and cancelled with the last, local readers and those whose source cannot tell (GitHub, CI, health checks) alike; a notice only brings that read forward. No page has an interval. A same-version answer with later times goes to the tab as a `Still` frame, with no redraw (see the Open Questions).
- **One stream per tab; latest only.** A subscription holds the latest `Push` per key, never a queue. A new viewer gets the key's latest at once if its version differs from the `seen` version it sends; a key with no value yet is produced: the producer publishes what `Kept` holds when it is fresh and reads again only when it is old, expired or announced changed, and a first read's end is the push that replaces `/settled`. A channel with no viewer is dropped with its ticker and its latest value (a stopped producer's value is history).
- **Heartbeat from the liveness bound.** The hub is given `bound`, a callable that returns the engine's `heartbeat_timeout_seconds` as it is set now (`runner.liveness_bound`, read at each use), and beats every `bound / 2` while nothing changed: with one beat lost on the way the next still lands inside the bound, so a client calls the connection lost only after `bound` of silence. Every beat carries `bound`, `every` and the server's wall time `at`, so a client holds no number of its own and follows a retuned bound at the next beat.
- **State is a word and a shape.** `connecting`: drawn by the server, until the first beat is heard. `live`: a beat was heard and every shown read is current. `stale`: a shown read is past its `stale_at` (its `read_at` plus the reader's `fresh` and `bound`), judged on every frame against the frame's server time, so a read whose refresh hangs turns stale without a new answer and with no timer of the client's own: "Stale · as of 14:03". `failed`: a shown read's last try failed: "Not current · as of 14:03", or "Not current" alone when it was never read. `lost`: nothing heard for `bound`, or the stream closed for good: "Connection lost, showing values from 14:03", the time of the last frame heard (every change until then was pushed); when the browser will not reconnect by itself (`readyState` closed, as after a 401), a "Reload" link follows. A transient error the browser is retrying keeps the word until `bound` of silence passes. `stale` and `failed` reuse the `degraded` and `unknown` statuses and words `ui.as_of` uses for one part; `connecting`, `live` and `lost` are new `status.py` entries with a shape (⧗ ● ▲) and a word. The frame draws the five entries, `connecting` shown, only on a page that has a live part; the client unhides one and fills the time inside the entry it shows.
- **Times are times of day.** A part's own line (`ui.as_of`) says when it was read as a time of day ("Read from GitHub at 14:03"), not an age: an unchanged re-read pushes nothing (the read time is a clock field), so an age would go untrue with no timer to redraw it, and a time of day never does. The server writes each time as `<time datetime="…" data-clock>` with its own text as the fallback; the one script formats every `time[data-clock]` in the browser's zone (HH:MM, 24-hour; the date too when it is not today) on load and after each swap, and the top bar's time through the same function: one formatter on the page.
- **It never disturbs the person.** `holds(region, active)` is true when the region holds the focus, an open popover, or a field whose value differs from its default (an unsent answer). A held region is not swapped: `regions.js` keeps the latest fetched version on the region and shows the "Updated · Show" note on it, the note alone announced politely (`role="status"`); "Show" swaps in the latest version, clears the note and moves focus to the region (`tabindex="-1"`). Scroll positions of the swapped region's `[data-scroll]` containers and `details` open states are restored; the Desk's folded groups and ticks (`data-band`, `data-keep`) are restored by a `keep` hook its wiring call passes.
- **Three bindings share the client.** `client.js` is one ES module (`connect`, `stateOf`, `holds`); `connect` opens the `EventSource` itself (a test passes a stand-in `open`). `regions.js` and `react.js` import it. The Desk inlines `client.js` then `regions.js` into its one script (`assets.py` drops their `export ` keywords and `regions.js`'s one `import` line; a test pins that nothing else is changed), and its page script is one wiring call; a React product imports the files from its pinned runtime package through its bundler's path alias, never a copy.
- **Every face (rule 12).** The stream is a `Stream` entry of `engine/api.py`'s one table: `/api/v1/live`, scope `read`, served by one handler (`api.stream(ctx, reads, seen)`) that the Desk's `/live` route (its cookie) and the API's route (a bearer token) both call; `factory engine watch READ` reads it with the CLI's token. The `live` read gives the hub's measures to the Desk, the API and `factory engine live`.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Transport | one `EventSource` per tab; versions of what the tab holds in the URL (`seen=key@version`) | One-way, browser reconnect, plain HTTP; `Last-Event-ID` carries one id and a page has many keys. A version is a hash, so a restarted engine (counter reset) still compares by equality. |
| Change notices across processes | a datagram to a Unix socket in the state folder, sent without waiting; no data in it, only a kind and a subject | Every writer is a process on this machine (rule 9 puts them in activities and steps). A datagram costs a writer nothing and needs no listener; a lost one is healed by the next notice of the same kind, since a notice re-reads every viewed key it names and the version decides. Unix datagram sockets behave the same on macOS and Linux, so nothing is added to `hostos.py`. |
| What a push carries | key, version, error, stale, as_of, stale_at, and the value only when `send_value` | The Desk redraws on the server, so it never ships data it does not use; a React page gets the value. |
| Change test | the full SHA-256 of the answer's value without its `clock_fields` (dotted paths), plus error and stale | FamilyOffice's rule, kept: a clock field never makes a push. The whole digest: a page's `seen` list is a few dozen keys, so its length costs nothing, and a cut digest would open a missed push. |
| Core is synchronous and thread-safe; waiting is the binding's | `Subscription.take()` returns frames and `next_beat_in()` says how long to wait; the binding waits on its own primitive | One core serves the Desk's threads now and an asyncio server later without a second core. |
| Desk redraw | a push makes the page fetch itself once (the existing ETag fetch) and swap named regions | One render path (the page function); the swap code already exists. A regions-only endpoint is not needed for the ask (Open Questions). |
| Re-read period | the reader's declared `fresh` (engine.toml tunes it), for every viewed read, local ones too, read again at each tick | Existing owner; no number per page. A retune applies at the next tick of that key. |
| Beat every `bound / 2` | derived from the liveness bound, read at each use | A lost beat still leaves the next inside the bound. |
| Silence timer in the client | one timer of `bound` re-armed on every frame | A half-open connection sends no event; the bound is the one signal there is, and it comes from the server's beats. |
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


class Scope:
    """Whether a read's key takes a scope: declared by the read, never guessed from the keys it happens to hold."""

    NONE = "none"  # one key: `kind`
    NEEDED = "needed"  # one key per scope: `kind:scope` (a project, a run)
    OPTIONAL = "optional"  # both: `kind` and `kind:scope` (a figure overall and by days)
    ALL = (NONE, NEEDED, OPTIONAL)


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

    - `reread_every`: seconds between reads while viewed, required for every read (departure after "Approve the
      merge": a notice only brings the next read forward; there is no `probe_every=None`)
    - `scope`: a `Scope` value: whether the key takes a scope
    - `accepts(scope)`: whether a scope exists now; the hub refuses any other before it subscribes (departure)
    - `clock_fields`: dotted paths of fields stamped with a clock on every answer, left out of the change test
    - `send_value`: the push carries the value (a component binding draws it); off for a server-rendered page
    """

    kind: str
    reread_every: float
    scope: str = Scope.NONE
    accepts: Callable[[str], bool] | None = None
    clock_fields: frozenset[str] = frozenset()
    send_value: bool = True


@dataclass(frozen=True)
class Answer:
    """What a producer gives the hub: a value (or why it could not read it), and how current it is."""

    value: Any = None
    error: str = ""
    stale: bool = False
    as_of: float | None = None  # wall time the source was last read, as the page says it; never part of the version
    stale_at: float | None = None  # wall time the value turns stale with no new answer; never part of the version


@dataclass(frozen=True)
class Push:
    key: str
    version: str
    value: Any = None
    error: str = ""
    stale: bool = False
    as_of: float | None = None
    stale_at: float | None = None


@dataclass(frozen=True)
class Beat:
    """Nothing changed and the stream is alive; `bound` is how long silence may last before a client calls the
    connection lost, `every` how often a beat comes, `at` the server's wall time (what a client compares `stale_at`
    with, so its own clock never decides)."""

    bound: float
    every: float
    at: float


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
    return hashlib.sha256(text.encode()).hexdigest()  # whole: a cut digest could hide a change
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
from .model import Answer, Beat, Push, ReadKey, ReadSpec, Scope, UnknownRead, version_of

Frame = Push | Beat


@dataclass(frozen=True)
class Measures:
    """What the hub shows about itself (the `live` read, in every face)."""

    viewers: int  # streams open: a tab, an API client or a CLI watch each
    keys: int  # reads watched, each read again at its period while watched
    changes: int  # changes announced (`changed`)
    pushes: int
    lag_last: float | None  # seconds from a change to its push being taken by a viewer; None: no push yet
    lag_max: float | None
    reconnects: int  # streams that came back: a subscription its client said resumes one (`resume=1`, Last-Event-ID)
    since: float  # wall time the hub started: what the counts are counted since
    polls: int  # what a timer per open page would have asked instead, beside `pushes`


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
                 bound: Callable[[], float]) -> None:
        """`spec_of(kind)` raises UnknownRead for a kind nobody declared; `bound()` is the liveness bound as it is set
        now (its owner reads it at each use, so a change from any face applies at the next beat)."""
        self._spec_of, self._producer, self._ticker, self._clock = spec_of, producer, ticker, clock
        self._bound = bound
        self._lock = threading.RLock()
        self._channels: dict[ReadKey, _Channel] = {}
        self._changes = 0
        self._pushes = 0
        self._reconnects = 0
        self._lag: tuple[float | None, float | None] = (None, None)

    def key(self, raw: str) -> ReadKey:
        key = ReadKey.parse(raw)
        spec = self._spec_of(key.kind)
        if spec.scope == Scope.NEEDED and not key.scope:
            raise UnknownRead(f"{key.kind} needs a scope ({key.kind}{':'}<scope>)")
        if key.scope and spec.scope == Scope.NONE:
            raise UnknownRead(f"{key.kind} takes no scope")
        return key

    def subscribe(self, keys: Iterable[str], seen: Mapping[str, str], wake: Callable[[], None],
                  resumed: bool = False) -> Subscription:
        """A viewer of `keys`; `seen` maps a key to the version the viewer already holds, so only a different one is
        owed. UnknownRead for a key nobody declared, before anything starts."""
        parsed = list(dict.fromkeys(self.key(k) for k in keys))
        sub = Subscription(self, wake)
        begin: list[ReadKey] = []
        with self._lock:
            if resumed:  # the client says it comes back; a first open with drawn versions is not a reconnect
                self._reconnects += 1
            for key in parsed:
                channel = self._channels.get(key)
                if channel is None:
                    spec = self._spec_of(key.kind)
                    channel = self._channels[key] = _Channel(key, spec)
                    self._arm(channel, spec.reread_every)  # each tick reads the period as tuned now and re-arms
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
            self._changes += 1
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
                        answer.value if channel.spec.send_value else None, answer.error, answer.stale, answer.as_of,
                        answer.stale_at)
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
                            self._changes, self._pushes, self._lag[0], self._lag[1], self._reconnects, self._since,
                            self._polls)

    def _every(self) -> tuple[float, float]:
        bound = self._bound()
        return bound, bound / 2

    def _take(self, sub: Subscription) -> list[Frame]:
        with self._lock:
            now = self._clock.now()
            bound, every = self._every()
            frames: list[Frame] = []
            if sub.sent is None or (not sub.pending and now - sub.sent >= every):
                frames.append(Beat(bound, every, self._clock.wall()))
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
            return max(0.0, sub.sent + self._every()[1] - self._clock.now())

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

from ..core.hub import Hub, Subscription
from . import sse


class SystemClock:
    def now(self) -> float:
        return time.monotonic()

    def wall(self) -> float:
        return time.time()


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
    """Subscribe now, so an unknown read raises UnknownRead here, before a route has sent any header; then the SSE
    bytes of one connection until the caller closes the iterator (the client went away: a write failed)."""
    cond = threading.Condition()
    woke = [False]

    def wake() -> None:
        with cond:
            woke[0] = True
            cond.notify_all()

    sub = hub.subscribe(keys, seen, wake)  # not inside the generator: a generator's body runs at its first next()
    return _frames(sub, cond, woke)


def _frames(sub: Subscription, cond: threading.Condition, woke: list[bool]) -> Iterator[bytes]:
    """It waits at most until the next beat is due, which the hub derives from the liveness bound."""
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
// reopened with the versions it holds, and the page's state. Both page bindings (regions.js, react.js) use it; neither
// opens a stream of its own.

// The page's state from what the client knows. `now` is the server's time from the last frame, so the browser's
// clock never decides. connecting (no beat yet) · lost · failed (a read's last try failed) · stale (a read is past
// its stale_at) · live.
export function stateOf({ heard, lost, closed, reads, heardAt, now }) {
  if (lost) return { state: "lost", at: heardAt, closed };
  if (!heard) return { state: "connecting", at: null };
  const all = Object.values(reads);
  const earliest = (rs) => {
    const times = rs.map((r) => r.as_of).filter((t) => t !== null && t !== undefined);
    return times.length ? Math.min(...times) : null;
  };
  const failed = all.filter((r) => r.error);
  if (failed.length) return { state: "failed", at: earliest(failed) };
  const stale = all.filter((r) => r.stale || (r.stale_at !== null && r.stale_at !== undefined && now >= r.stale_at));
  if (stale.length) return { state: "stale", at: earliest(stale) };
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

// Connect the page's reads. `env` carries what the page gives: timer(fn, ms) -> handle, clear(handle), onPush(push),
// onState({state, at, closed}); `open(url)` only in a test (the client opens the one EventSource itself).
// Returns {visible(bool), close()}.
export function connect({ url, reads, env, visible = true }) {
  const open = env.open || ((u) => new EventSource(u));
  const seen = {};
  const meta = {};
  let source = null, silence = null, bound = null, heardAt = null, now = null;
  let heard = false, lost = false, closed = false;
  const report = () => env.onState(stateOf({ heard, lost, closed, reads: meta, heardAt, now }));
  const arm = () => {
    if (silence !== null) env.clear(silence);
    silence = bound === null ? null : env.timer(() => { lost = true; report(); }, bound * 1000);
  };
  const frame = (at) => { heard = true; heardAt = now = at; lost = false; closed = false; arm(); report(); };
  const start = () => {
    if (source !== null || !visible) return;
    const query = reads.map((r) => "read=" + encodeURIComponent(r))
      .concat(Object.entries(seen).map(([k, v]) => "seen=" + encodeURIComponent(k + "@" + v)));
    source = open(url + "?" + query.join("&"));
    source.addEventListener("beat", (e) => { const b = JSON.parse(e.data); bound = b.bound; frame(b.at); });
    source.addEventListener("read", (e) => {
      const push = JSON.parse(e.data);
      seen[push.key] = push.version;
      meta[push.key] = push;
      frame(now);  // a push carries no time of its own: the last beat's stands
      env.onPush(push);
    });
    source.onerror = () => {
      // The browser retries by itself, and silence past `bound` says lost. It never retries a refused stream (a 401
      // after the sign-in lapsed, a 422): that is lost at once, with a way out.
      if (source && source.readyState === 2) { lost = true; closed = true; report(); }
    };
  };
  const stop = () => {
    if (source !== null) { source.close(); source = null; }
    if (silence !== null) { env.clear(silence); silence = null; }
  };
  start();
  return {
    visible(shown) { visible = shown; if (shown) start(); else stop(); },
    close() { visible = false; stop(); },
  };
}
```

```javascript
// runtime/factory_runtime/live/bindings/web/regions.js
// The server-rendered binding: the page's parts marked `data-live` name their reads (`data-reads`); a push makes the
// page fetch itself once and swap each part's new HTML in, unless the person is using it.
import { connect, holds } from "./client.js";

// `keep(region)` (optional) saves what the page wants kept across a swap and returns the function that restores it.
// `onState(state)` draws the page's state. Returns the client's link, or null on a page with no live part.
export function liveRegions({ url, keep = () => () => {}, onState, env = {} }) {
  const regions = () => [...document.querySelectorAll("[data-live]")];
  if (!regions().length) return null;
  const reads = [...new Set(regions().flatMap((r) => (r.dataset.reads || "").split(" ").filter(Boolean)))];
  let busy = false, again = false, tag = null;
  const latest = new WeakMap();  // a held region's newest version: what "Show" puts in
  const swap = (region, next) => {
    const was = new Map([...region.querySelectorAll("details > summary")].map((s) => [s.textContent, s.parentElement.open]));
    const scrolls = [...region.querySelectorAll("[data-scroll]")].map((s) => s.scrollTop);
    const restore = keep(region);
    region.innerHTML = next.innerHTML;
    region.dataset.reads = next.dataset.reads;
    region.querySelectorAll("details > summary").forEach((s) => {
      if (was.has(s.textContent)) s.parentElement.open = was.get(s.textContent);
    });
    region.querySelectorAll("[data-scroll]").forEach((s, i) => { s.scrollTop = scrolls[i] || 0; });
    restore();
    region.classList.remove("updated");
    latest.delete(region);
  };
  const hold = (region, next) => {  // the person is using it: keep the newest version and say it was updated
    latest.set(region, next);
    region.classList.add("updated");
    if (region.querySelector("[data-updated]")) return;
    const note = document.getElementById("live-updated").content.firstElementChild.cloneNode(true);
    note.querySelector("button").addEventListener("click", () => {
      swap(region, latest.get(region));
      region.tabIndex = -1;
      region.focus();
      document.dispatchEvent(new Event("factory:updated"));
    });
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
    url, reads, visible: !document.hidden,
    env: {timer: (f, ms) => setTimeout(f, ms), clear: (h) => clearTimeout(h), onState, onPush: () => { redraw(); },
          ...env},
  });
  document.addEventListener("visibilitychange", () => link.visible(!document.hidden));
  return link;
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
  const [state, setState] = useState({ state: "connecting", at: null });
  const held = useRef({});
  useEffect(() => {
    const link = connect({
      url, reads, visible: !document.hidden,
      env: {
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
# engine/engine/readings.py  (changes: a Reader declares its scope; each kind's fetch is declared once and takes the
# wire scope; a kept read names its wire key, says when it turns stale and tells the hub it is kept; `every`, `settle`,
# `_ends`, `_a_read_ended` and Kept's `ended` argument are deleted)
@dataclass(frozen=True)
class Reader:
    ...  # kind, source, fresh, bound, local, heavy: as now
    scope: str = Scope.NONE  # factory_runtime.live Scope: NEEDED for a read per project or per run, OPTIONAL for both

@dataclass(frozen=True)
class Reading(Generic[T]):
    value: T | None = None
    read_at: float | None = None
    error: str = ""
    tried_at: float = 0.0
    reader: Reader | None = None
    rereading: bool = False
    wire: str = ""  # "kind" or "kind:scope": the live key a page part subscribes to

    def stale_at(self) -> float | None:
        """When this value turns stale with no new answer: what `stale(now)` compares, as a time."""
        return None if self.read_at is None or self.reader is None else self.read_at + self.reader.fresh + self.reader.bound

Fetch = Callable[[str | None], Any]  # a kind's one way to read a key: its wire scope (None for none) to the value

class Kept(Generic[T]):
    def __init__(self, reader: Reader, background: bool = True, heavy: AbstractContextManager[Any] | None = None,
                 kept: Callable[[str, "Reading[T]"], None] = lambda kind, reading: None) -> None:
        ...  # as now, less `ended`; keys are wire scopes (str | None)
        self._fetch: Fetch | None = None  # declared once by the house that reads it (Readings.declare)

    @property
    def declared_fetch(self) -> bool:
        return self._fetch is not None

    def behind(self, scope: str | None) -> bool:
        """Expired, announced changed, failed or older than `fresh`: what a look would read again."""

    def wire(self, scope: str | None) -> str:
        return str(ReadKey(self.reader.kind, scope or ""))

    def produce(self, scope: str | None) -> None:
        """What the hub's producer calls: a fresh kept value is told to the hub as it is; an old, expired or announced
        one is read again behind the page. UnknownRead when the kind has no declared fetch."""
        if self._fetch is None:
            raise UnknownRead(f"no fetch is declared for {self.reader.kind}")
        have = self.peek(scope)
        if have.read_at is not None and not self.behind(scope):
            self._kept(self.reader.kind, have)
            return
        self.refresh(scope, lambda: self._fetch(scope))

    def _read(self, key: str | None, fetch: Callable[[], T | Stamped[T]]) -> Reading[T]:
        ...  # as now, every Reading made with wire=self.wire(key); then:
        self._kept(self.reader.kind, got)  # the hub is told a read of this key is kept: a change or its end is a push
        return got

class Readings:
    def __init__(self, background: bool = True, readers: dict[str, Reader] | None = None,
                 kept: Callable[[str, Reading[Any]], None] = lambda kind, reading: None,
                 on_change: Callable[[str, str | None], None] = lambda kind, subject: None) -> None: ...

    def declare(self, kind: str, fetch: Fetch) -> None:
        """How `kind` is read, once: the Desk declares every kind it shows when it starts (its fetches read its
        settings as loaded at the call), and pages, the API and the producer all read through it."""

    def read(self, kind: str, scope: str | None = None) -> Reading[Any]: ...  # get() through the declared fetch
    def ask(self, kind: str, scope: str | None = None) -> Reading[Any]: ...   # ask() through the declared fetch
    # changed() and stale() call on_change(kind, subject) for each kind they expire
```

```python
# engine/engine/live.py
"""The engine's wiring of the live module (factory_runtime.live): its reads from the readers it has, its producer over
the kept readings, the one hub every tab shares, and the change notices that tell it what other processes on this
machine wrote (docs/designs/modules.md, the live module)."""

from __future__ import annotations

import socket
import threading
from collections.abc import Callable
from typing import Any

from temporalio import worker as temporal_worker

from factory_runtime.live.core.hub import Hub
from factory_runtime.live.core.model import Answer, ReadKey, ReadSpec, UnknownRead
from factory_runtime.live.ports import Clock, Ticker

from engine import api
from engine.factory import stores
from engine.readings import Reading, Readings

CLOCK_FIELDS = frozenset({"read_at", "tried_at"})


class DeskProducer:
    """Produces a viewed key through its kind's declared fetch (`Kept.produce`): a fresh kept value at once, else a
    read behind the page; the read's end reaches the hub through `Readings`' kept hook, which calls `answer`."""

    def __init__(self, readings: Readings) -> None:
        self.readings = readings
        self.hub: Hub | None = None

    def produce(self, key: ReadKey) -> None:
        self.readings.of(key.kind).produce(key.scope or None)

    def answer(self, kind: str, reading: Reading[Any]) -> None:
        """A read of `kind` was kept: the hub gets it as an answer, its clock fields apart."""
        assert self.hub is not None
        self.hub.publish(ReadKey.parse(reading.wire),
                         Answer(api.encode(reading.value), reading.error, reading.stale(), reading.read_at,
                                reading.stale_at()))


class Specs:
    """`spec_of(kind)` for the hub, from the readers as they are declared and tuned now: the scope is the reader's
    own; every read is re-read at its reader's freshness as tuned now, and a notice only brings that read forward."""

    def __init__(self, readings: Readings) -> None:
        self.readings = readings

    def __call__(self, kind: str) -> ReadSpec:
        try:
            kept = self.readings.of(kind)
        except KeyError:
            raise UnknownRead(f"no read named {kind}") from None
        if not kept.declared_fetch:
            raise UnknownRead(f"{kind} is not read by this Desk")
        return ReadSpec(kind, scope=kept.reader.scope, clock_fields=CLOCK_FIELDS,
                        reread_every=kept.fresh, accepts=..., send_value=False)  # departure: see the Open Questions


class Notices:
    """The Desk's ChangeSource: the datagrams `stores.announce` sends to the notice socket, one thread reading them.
    A notice with no kind is every local kind."""

    def __init__(self, readings: Readings) -> None:
        self.readings = readings

    def listen(self, changed: Callable[[str, str | None], None]) -> Callable[[], None]:
        ...  # bind stores.notice_path() (removing a stale file first), read each datagram, `stores.parse_notice`, and
        #     call changed(kind, subject) for its kind, or for every local reader's kind when it names none;
        #     the returned stop closes the socket and joins the thread


class Announcing(temporal_worker.Interceptor):
    """The worker's: every activity's end announces a change (rule 9 puts every write of the factory's record in an
    activity or a step, so this tells the Desk of each by construction)."""
    ...  # an ActivityInboundInterceptor whose execute_activity awaits the activity and, in `finally`,
    #     calls stores.announce() (no kind: every local kind)


def build(readings: Readings, bound: Callable[[], float], ticker: Ticker, clock: Clock) -> tuple[Hub, DeskProducer]:
    """The Desk passes `ThreadTicker()` and `SystemClock()`; a test passes the fakes."""
    producer = DeskProducer(readings)
    hub = Hub(Specs(readings), producer, ticker, clock, bound)
    producer.hub = hub
    return hub, producer
```

The Desk builds its `Readings` with `kept=producer.answer` and `on_change=hub.changed` (so `Readings` imports no hub), declares every kind's fetch when it starts, starts `Notices(readings).listen(hub.changed)` and stops it on shutdown. `bound` is `runner.liveness_bound` (the setting's owner, read at each use).

```python
# plugins/factory/sfactory/stores.py  (added)
PLACES += (Place("live.sock", "sfactory/stores.py", "the Desk's change-notice socket: made when the Desk starts"),)

def notice_path() -> Path:
    return place(state_dir(), "live.sock")

def announce(kind: str = "", subject: str = "") -> None:
    """Tell a Desk on this machine that `kind` (every local kind when empty) changed for `subject`. Never waits and
    never fails: no Desk listening, a full queue or a refused path are all nothing (a later notice heals a lost one)."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.setblocking(False)
            s.sendto(f"{kind}\t{subject}".encode(), str(notice_path()))
    except OSError:
        pass

# open_db(...) makes its connection with `factory=NoticingConnection`: a sqlite3.Connection whose commit (explicit, or at the
# end of a `with con:` block) announces the store's readers (`announce()`) when `total_changes` moved.
```

```javascript
// engine/engine/desk/pages.py: SCRIPT — the live block, replacing "live regions" (the page timer, /settled and the
// backoff go). `liveRegions` is regions.js, inlined before this by assets.py. The block names no stream and sets no
// timer.
(() => {
  // The Desk's one time-of-day formatter in the browser: the form of `fmt.clock` (HH:MM, 24-hour; the date too when
  // it is not today), in the browser's zone.
  const clockText = (at) => { /* … */ };
  const keep = (region) => {  // the Desk's folded groups and ticks survive a swap
    const folded = [...region.querySelectorAll("input[data-band]")].filter((b) => !b.checked).map((b) => b.dataset.band);
    const ticked = new Map([...region.querySelectorAll("input[data-keep]")].map((b) => [b.dataset.keep, b.checked]));
    return () => {
      region.querySelectorAll("input[data-band]").forEach((b) => { if (folded.includes(b.dataset.band)) b.checked = false; });
      region.querySelectorAll("input[data-keep]").forEach((b) => { if (ticked.has(b.dataset.keep)) b.checked = ticked.get(b.dataset.keep); });
    };
  };
  const show = (s) => {  // unhide the one entry, and fill the time inside it
    for (const el of document.querySelectorAll(".live-state > [data-state]")) {
      el.hidden = el.dataset.state !== s.state;
      if (el.hidden) continue;
      const at = el.querySelector("time[data-live-at]");
      if (at) { at.hidden = !s.at; if (s.at) at.textContent = clockText(s.at); }
      const again = el.querySelector("[data-reload]");
      if (again) again.hidden = !s.closed;
    }
  };
  liveRegions({url: "/live", keep, onState: show});
  document.addEventListener("factory:updated", () => document.querySelectorAll("time[data-clock]").forEach(
    (t) => { t.textContent = clockText(Date.parse(t.dateTime) / 1000); }));
})();
```

```python
# plugins/factory/sfactory/ui/html.py  (replaces `live`; adds the state word and the updated note; `as_of` says a time)
def live(region: str, reads: Sequence[str], body: str) -> str:
    """A part of a page kept current while it is open: it names the reads it draws (`Reading.wire`), the page
    subscribes to the union of every part's reads over one stream, and a push of one of them swaps this part's new HTML
    in place (regions.js). A part the person is using is left as it is and says it was updated. Read-only parts only."""
    names = " ".join(dict.fromkeys(reads))
    return f'<div class="live" id="live-{e(region)}" data-live data-reads="{e(names)}">{body}</div>'


STATES = (("connecting", "connecting", "Connecting…"), ("live", "live", "Live"), ("stale", "degraded", "Stale"),
          ("failed", "unknown", "Not current"), ("lost", "lost", "Connection lost"))


def live_state() -> str:
    """The page's state as a word and a shape, in the top bar of a page with a live part: all five drawn, `connecting`
    shown until the client hears the first beat. Never colour alone: each is a status of status.py, and `stale` and
    `failed` are the words `as_of` uses for one part."""
    def one(state: str, key: str, word: str) -> str:
        after = {"stale": " · as of", "failed": " · as of", "lost": ", showing values from"}.get(state)
        time = f'{e(after)} <time data-live-at hidden></time>' if after else ""
        reload = ' <a href="" data-reload hidden>Reload</a>' if state == "lost" else ""
        return (f'<span data-state="{state}"{"" if state == "connecting" else " hidden"}>'
                f'{mark(key, word)}{time}{reload}</span>')
    return ('<span class="live-state" role="status" aria-live="polite">'
            + "".join(one(*s) for s in STATES) + "</span>")


def updated_note() -> str:
    """The note a held part shows: it was updated, and a way to show it (a template the client copies). The note alone
    is announced; the button is the design system's quiet button (its tap target at phone width)."""
    return ('<template id="live-updated"><p class="note updated-note" data-updated role="status">Updated '
            '<button type="button" class="quiet">Show</button></p></template>')


def clock(at: float) -> str:
    """A time of day the one script formats in the browser's zone (`clockText`); the server's own text is the
    fallback. What `as_of` and every live time use: one formatter on the page."""
    return f'<time datetime="{e(fmt.iso(at))}" data-clock>{e(fmt.clock(at))}</time>'

# as_of(read_at, source, error, stale): "Read from GitHub at <clock>", "Stale · read from GitHub at <clock>",
# "Not current · read from GitHub at <clock>; the last try failed: …": a time of day, never an age.
```

```python
# plugins/factory/sfactory/status.py  (three entries added to STATUSES, after "reading")
    Status("connecting", "Connecting…", "⧗", NEUTRAL, _HOURGLASS),  # the page has not yet heard its stream
    Status("live", "Live", "●", INFO, _DOT),  # the page hears every change as it is made
    Status("lost", "Connection lost", "▲", ATTENTION, _TRIANGLE),  # nothing heard for the liveness bound: last values
```

```python
# engine/engine/api.py  (the table gains a stream kind; one handler serves the Desk's and the API's routes)
@dataclass(frozen=True)
class Stream:
    """An open stream of the one table: its path under /api/v1, the scope a token needs, and the handler that
    subscribes (raising UnknownRead before any byte is sent) and returns the stream's bytes."""
    name: str
    path: str
    scope: str
    open: Callable[[Ctx, list[str], dict[str, str]], Iterator[bytes]]

# `Ctx` gains `hub`: the Desk's one hub, which both routes hand the handler.
STREAMS = (Stream("live", "/api/v1/live", "read",
                  lambda ctx, reads, seen: threaded.stream(ctx.hub, reads, seen)),)
```

```python
# engine/engine/desk/server.py  (inside Desk.handle, replacing the `/settled` branch; the API route at /api/v1/live,
# after the bearer token is checked, calls the same `open`)
        if parts.path == "/live":  # one stream per tab: the person's cookie, as any page
            query = parse_qs(parts.query, keep_blank_values=True)
            try:
                chunks = api.STREAMS[0].open(ctx, query.get("read", []), sse.parse_seen(query.get("seen", [])))
            except UnknownRead as e:  # raised by the subscribe, before any header is sent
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

This repo's `[live]` lists the Desk's page modules by name (`engine/engine/desk/pages.py`, `ci_pages.py`, `flows_pages.py`, `inbox_pages.py`, `overview.py`, `repos.py`, `samples.py` and `plugins/factory/sfactory/ui/html.py`), with no exemption: the Desk's one script names no `EventSource` (the module's client opens it) and sets no self-timed poll. `engine/engine/desk/server.py`, `engine/engine/live.py` and `engine/engine/api.py` serve the stream and are not page code, so they are not listed. `[live]` is a project setting like `[os]`: `config.SECTIONS` registers its keys (`livecheck.KEYS`), so `config.declared()` lists them, the project settings read shows them, and `engine/tests/test_every_face.py` holds them to its faces unchanged.

## Principles

- principles.reuse: Weighed and reused: FamilyOffice's hub (its rules are the contract; its enum-of-topics, per-topic interval and asyncio core are not taken), the Desk's `Readings`/`Kept` (the producer, the dirty re-read and `Readings.changed/stale` are the Desk's own change source; `/settled` and `every()` are deleted, since a kept read's end is now the push), `stores.open_db` (the one opener of the factory's record, so its commits announce themselves), the worker's interceptor chain (an activity's end), the feed's stale pairs, `ui.live` and the one script's swap, `status.py` for the states (`degraded` and `unknown` as `ui.as_of` uses them), the `[os]` check's shape for `[live]`, the API table for the read and the stream. New only where none fits: a hub (nothing keeps viewers per key), a client (nothing opens one stream per tab), a notice socket (nothing tells the Desk process of another process's write).
- principles.a-flow: A change is made through the existing actions and flows (rule 9); the hub only announces what already changed. No process is hard-coded: which page shows which read is the page's declaration.
- principles.generic: The module names no project, page or domain: reads are keys, specs are data, bindings are per framework. The Desk is one house using it; the React hook and the project check serve any house; FamilyOffice is named only here as an example, never in code.
- principles.root-cause: The root cause of stale pages is that no mechanism connects a write to a drawn page, so each page invented a timer. Two links were missing: from a write in another process to the Desk, and from the Desk to a drawn page. The fix is both connections (notices from every writer by construction: the store opener and the activity interceptor; one hub, versions, one stream) and the project check, which scans every Desk page module with no exemption and refuses a new page's own timer or stream, so the next page is live by construction.
- principles.simple: Each part has a stated case: notices (a write in another process), hub (one producer per key), versions (no push without a change), beats (true "as of"), client (hidden close, resume), holds (never disturb), state word, check. Notices are coarse on purpose (a kind and a subject, often only "something local changed"): the version drops a re-read that found nothing, so no writer has to know which page reads it. No regions-only endpoint, no second transport, no new engine setting.
- principles.prior-art: FamilyOffice's hub, Phoenix LiveView / HTMX SSE, Postgres `LISTEN/NOTIFY` and Firestore listeners, and `EventSource` itself were read: what is taken and left is in the table in Technical Design.
- principles.scales: A new read is one `READERS` entry (data), its declared fetch and a part naming it; a hundred scopes are a hundred channels, each with one producer, cost only while viewed. Viewers cost a subscription and a thread each; the latest-per-key hold bounds memory. A burst of notices costs at most one read in flight and one after it per viewed key (`Kept` coalesces), whatever the number of writes.
- principles.a-setting: One new project setting, `[live]` (`pages`, `exempt`) in `.factory.toml`: which files are page code is a fact of each project, so it cannot be derived; it is registered in `config.SECTIONS` like `[os]`, shown by the faces that show the project's settings and held by `engine/tests/test_every_face.py`. No new engine setting: freshness is the existing `[readings."<kind>"] fresh_seconds`, the bound is the existing `heartbeat_timeout_seconds` read at each use, the beat is derived from it.
- principles.one-owner: Versions and change tests: the core's `version_of`. The wire names: `events.py`. A read's freshness, scope and locality: its `Reader` in `READERS`; how it is read: its one declared fetch. The liveness bound: `runner.liveness_bound`, read at each use. The notice: `stores.announce`. The page's state words: `status.py`. A time of day on a page: `fmt.clock` on the server, `clockText` in the browser, the same form. Where pages may not poll: `[live]`. The client: `client.js`, inlined by the Desk and imported by React from the pinned package, never copied.
- principles.one-pattern: The state word, its shapes and the "Updated" note are added to the design system (`design-system.md`) with a sample on `/design`; no page draws its own.
- principles.decision-first: The state word sits in the top bar of every page, first thing read, before the page's data; a held part says "Updated" where the person is looking.
- principles.no-magic-values: No poll or interval is chosen here. Change: an event first (the Desk's own `Readings.changed` and `stale`; another process's write through its notice: a store's commit, an activity's end, a feed's stale pairs), and every viewed read is re-read at its reader's declared freshness, which a notice only brings forward. The beat is `bound / 2` (derived, and why: one lost beat still lands inside the bound). Lost: `bound` of silence, the server's own number carried by every beat; written reason for the one timer: a half-open connection sends no event. Stale: `read_at + fresh + bound`, the reader's own numbers, judged on each frame. The digest is whole. Tests drive a `FakeClock` and `FakeTicker`; none sleeps.
- principles.code-over-agent: No agent step; the module, the check and the wiring are code. The check is run by `factory live check` and a test, not by an agent's reading.

## Constraints & Verification

- Names: package `factory_runtime.live` (`core/`, `ports.py`, `events.py`, `bindings/`, `testing/`), the engine's wiring `engine/engine/live.py`, the notice `sfactory.stores.announce` and its socket `live.sock` (a declared `Place`), the check `sfactory/livecheck.py`, the CLI `factory live check`, `factory engine live`, `factory engine watch`, the API stream `/api/v1/live`.
- The core (`live/core`, `ports.py`, `events.py`) imports only the standard library and itself and reads no environment (the module contract); the bindings import the core, never the reverse; `engine/engine/readings.py` imports no hub (it takes `kept=` and `on_change=` callables) and only `Scope` and `ReadKey` from the module's model.
- Errors: an unknown read, a kind with no declared fetch or a scope mismatch is `UnknownRead`, raised by `stream()` itself, so `/live` and `/api/v1/live` answer 422 with its words before any header of the stream is sent. A producer failure is an `Answer(error=...)` pushed as data, never a dropped stream. A write to a closed stream ends the connection and the stream's `finally` leaves the hub. `Hub.publish` for a key nobody views is dropped. `hub.changed` for a kind nobody views does nothing.
- Notices: `stores.announce` never waits and never raises (no Desk listening, a full queue or a path the OS refuses are each nothing), so a writer is never slowed or failed by the Desk; it is silent when healthy. The Desk's listener removes a stale socket file before it binds and closes it on shutdown. A notice carries a kind and a subject, never data a person reads.
- A push carries no data a person may not read: the Desk's `/live` is served after the Desk's own cookie check, as every page; `/api/v1/live` after the bearer token, with scope `read`, as every read of the table.
- Delete, do not keep: `every()`, `Readings.settle`, `Readings._ends`, `Kept`'s captured fetches by key, `/settled`, `data-every`, `Reader`'s "asks again" wording, `ui.as_of`'s ages; no alias of `ui.live(region, every, body)`.
- A part is `live` only if read-only (as before). No `setInterval` or self-timed `fetch`, and no `EventSource` outside the module's `client.js` and the tests' stand-ins; `[live]` has no exemption in this repo.
- Not done: no change to a flow, block or skill; no FamilyOffice file changes; no ASGI binding; nothing sleeps in a test.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | `HubContract`: one producer and one ticker per key for any viewers, stopped with the last | `runtime/tests/test_live_hub.py` | unit | Two subscriptions to one key start one ticker and one first produce; closing both cancels the ticker and drops the channel. (Departure: a spec without `reread_every` is refused; every viewed key has a ticker.) |
| 2 | No push without a change | same | unit | An answer whose only difference is a clock field, `as_of` or `stale_at` is kept for new viewers and pushed to none; a changed value, error or stale flag is pushed; the version is the whole 64-character digest. |
| 3 | Latest wins | same | unit | Three answers before a take leave one pending push per key: the last. |
| 4 | Heartbeat from the bound, read at each use | same | unit | The first take is a beat carrying `bound`, `bound/2` and the fake clock's wall time; none is due before `every` on the fake clock, one is due at it; after the fake bound changes between two takes, the next beat carries the new bound and comes at its `every`. |
| 5 | Resume by versions | same | unit | A subscription whose `seen` equals the latest version is owed nothing; a different one is owed that push; a fresh hub (an engine restart) given an old `seen` version pushes the current value once, and nothing when the version is equal. |
| 6 | Scopes and unknown reads | same | unit | An undeclared kind, a scope on a `none` read and no scope on a `needed` read raise `UnknownRead` before anything starts; an `optional` read accepts `kind` and `kind:scope` as two keys. |
| 7 | Measures and lag | same | unit | Viewers, keys, changes, pushes, reconnects (only a resumed subscribe) and lag (change announced → taken) on the fake clock; lag is None before any push. |
| 8 | Nobody viewing | same | unit | `publish` to an unviewed key and `changed` on an unviewed kind leave `measures()` as they were (but `changes`) and owe no subscription anything. |
| 9 | `TickerContract` on `FakeTicker` | same | unit | `fn` is called at each interval the test advances and never after its cancel. |
| 10 | The core imports no framework | `runtime/tests/test_module_contract.py` (existing check, now covering `live/`) | unit | Run unchanged: `live/core`, `ports.py`, `events.py` stay clean. |
| 11 | SSE framing and `seen` parsing | `runtime/tests/test_live_stream.py` | unit | `frame` for a push and a beat; `parse_seen` keeps keys containing `:` and ignores an entry with no version. |
| 12 | `stream()` through a real hub | same | integration | A fake producer and fake ticker: an unknown read raises `UnknownRead` from `stream()` itself, before the first `next()`; a publish yields a frame; closing the iterator ends it and `measures().viewers` is 0. |
| 13 | `TickerContract` on `ThreadTicker` | same | integration | `fn` sets a `threading.Event` the test waits on (with the test's own bound as its limit), twice; after the cancel the test joins the ticker's thread and sees no further call. No sleep. |
| 14 | Client conformance | `runtime/tests/test_live_client.py` | integration | Node runs `client_conformance.js` on `regions.js` (over a stand-in document) and on `react.js` (with `react_stub.js` mapped in as `react`), all loaded from the installed package through `importlib.resources`, under `runtime/tests/node.py`'s guard (skipped without node, a failure in CI), with fake `EventSource`, timers and visibility: one stream per page; `connecting` until the first beat; closed while hidden and reopened with `seen`; a transient error keeps the word until `bound` of silence, then `lost`; a closed stream (`readyState` 2) is `lost` at once with `closed`; `stale` once a beat's `at` passes a read's `stale_at` with no new push; `failed` for a read with `error`; `at` worked out from the inputs (two behind reads with `as_of` 100 and 160 give 100; `lost` gives the last frame's time; a failed read never read gives null); `holds` true for focus, open popover and an edited field, false otherwise; a held region gets one note, two pushes while held then "Show" puts in the second, and focus moves to the region; the React hook holds a push while the part is held. |
| 15 | The Desk's producer | `engine/tests/test_live_desk.py` | integration | Built with `FakeTicker` and `FakeClock`: a key changed by `Readings.changed` is read again through the kind's declared fetch and the hub pushes once; an unchanged re-read pushes nothing; subscribing to a fresh kept key publishes it with the fetch not called; every kind's `FakeTicker` interval is the reader's tuned `fresh`, local kinds too, and a period tuned while viewed takes effect at the next tick; a fetch that raises gives one push whose `error` is the reason, keeps the last good value, and the subscription stays open. |
| 16 | Declared scopes and fetches | same | integration | Every reader declares a scope from `Scope.ALL`; a `needed` kind with no kept key yet (a fresh Desk) accepts `kind:scope` and produces it; `flows.figures` is accepted with and without a scope; every read a live region names has a declared fetch; a kind with none is refused with 422. |
| 17 | Notices reach the hub | same | integration | Over a socket in a temporary state folder: `stores.announce("flow.runs", "p")` makes the listener call `hub.changed("flow.runs", "p")`; a notice with no kind calls it for every local kind; the worker's interceptor announces once when an activity ends, raising or not; the feed activity announces each stale pair. The test waits on the fake hub's event, never a sleep. |
| 18 | A store's commit announces | `tests/test_stores.py` | integration | A test binds the notice socket in a temporary state folder: a commit through `open_db` that changed rows sends one notice (explicit `commit()` and `with con:` alike); one that changed none sends none; with no socket bound, `announce` returns at once and prints nothing. |
| 19 | `/live` route | `engine/tests/test_live_desk.py` | integration | Over `Served`, with the hub's fakes: the Desk's cookie is accepted; an unknown read answers 422 with no stream; a first read's end arrives as a push (the `/settled` replacement); closing the stream iterator brings `measures().viewers` to 0. |
| 20 | The API stream and `watch` | same | integration | Over `Served`: `/api/v1/live` with a `read` bearer token gets the first beat; with no token it is refused (401); an unknown read is 422; `factory engine watch <kind>` with the CLI's token prints the first beat and then a push after `Readings.changed`. |
| 21 | Measures in every face | same | integration | The `live` read returns the hub's measures; `factory engine live` and the System page's part show them with their units; with no push yet the part says "no push yet", never 0. |
| 22 | A push-driven redraw reads only what is kept | `engine/tests/test_live_reads.py` | integration | The existing walk, over `data-reads` pages. |
| 23 | Readings after the change | `engine/tests/test_readings.py` | unit | `every`/`settle` cases gone; `read` and `ask` go through the declared fetch, and a kind with none raises; the kept hook is called per kept read with its wire key; `stale_at` is `read_at + fresh + bound`; `changed` and `stale` call `on_change` per expired kind. |
| 24 | The page script | `tests/test_page_scripts.py` | integration | Node, with `TZ=UTC`, runs the assembled script (`assets.py`'s output) over the stand-in document; the test delivers a beat and a push: a push redraws once; a held region gets the note; the only `EventSource` is the one in `client.js`'s `connect`; no `setInterval` and no timer whose callback calls `fetch`; exactly one pending timer, of `bound * 1000` from the beat; the inlined script holds no `export ` and no `import ` line and is otherwise `client.js` and `regions.js` as shipped; the top bar reads "Stale · as of 14:03" for a stale read at 14:03 UTC, and `clockText` gives `fmt.clock`'s text for the same instant. |
| 25 | The check | `tests/test_skillcheck.py` | unit | Over a `repo_fixture.make_repo` tree with the file list given: a timer and a stream in a page file are found; an exempt file and a non-page file are not; each settings error. |
| 26 | The check on this repo | same | integration | `skillcheck --strict` on this checkout is clean; the one ignore is the server's, with its why. |
| 27 | Samples | `engine/tests/test_desk_samples.py` | integration | The `/design` sample draws the five states with their words and times and the updated note. |

Reuse: `FakeClock`/`FakeTicker`/`FakeProducer` (new, in the module's test kit), `runtime/tests/node.py` (new, the runtime's own guard) and `tests/isolation.need_node`, the Desk's `Isolated`/`Served` fixtures and `desk_branches()` from `test_desk_samples`, `repo_fixture.make_repo`.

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

[[look]]
id = "measures"
page = "/engine"
widths = [390, 1280]
schemes = ["light", "dark"]
```

### The hub's measures part (System page, beside the readings table)

A finding first, then the figures: "3 streams watch 7 reads; the last push came 0.4 s after its change." With no push yet: "3 streams watch 7 reads; no push yet." Then a short table, one row each, every number with its unit:

| Label | Value | Precision |
|---|---|---|
| Streams open | `viewers` (tabs, API clients, CLI watches) | whole |
| Reads watched | `keys` | whole |
| Changes heard | `changes` | whole |
| Pushes | `pushes` | whole |
| From change to page, last / worst | `lag_last`, `lag_max` | seconds to 0.1 s; "no push yet" when None, never 0 or blank |
| Streams that came back | `reconnects` | whole |

## Implementation Checklist

1. [x] Create `runtime/factory_runtime/live/core/model.py`, `runtime/factory_runtime/live/core/__init__.py` and `runtime/factory_runtime/live/ports.py` as in Code Examples.
2. [x] Create `runtime/factory_runtime/live/core/hub.py`, `runtime/factory_runtime/live/events.py` and `runtime/factory_runtime/live/__init__.py`.
3. [x] Create `runtime/factory_runtime/live/testing/fakes.py`, `runtime/factory_runtime/live/testing/__init__.py` and `runtime/factory_runtime/live/testing/conformance.py` (`HubContract` and `TickerContract`, the cases of Testing rows 1 to 9).
4. [x] Create `runtime/tests/test_live_hub.py` running both contracts on the fakes and see it pass.
5. [x] Create `runtime/factory_runtime/live/bindings/__init__.py`, `runtime/factory_runtime/live/bindings/sse.py` and `runtime/factory_runtime/live/bindings/threaded.py` (`stream()` subscribing before it returns), and `runtime/tests/test_live_stream.py` (rows 11 to 13).
6. [x] Create `runtime/factory_runtime/live/bindings/web/client.js`, `runtime/factory_runtime/live/bindings/web/regions.js`, `runtime/factory_runtime/live/bindings/web/react.js`, `runtime/factory_runtime/live/testing/client_conformance.js` and `runtime/factory_runtime/live/testing/react_stub.js`; modify `runtime/pyproject.toml` to ship the `.js` files; create `runtime/tests/node.py` and `runtime/tests/test_live_client.py`; modify `.github/workflows/ci.yml` so the runtime job sets up node.
7. [x] Modify `plugins/factory/sfactory/stores.py`: the `live.sock` place, `notice_path`, `announce` and `open_db`'s announcing connection; modify `tests/test_stores.py`.
8. [x] Modify `engine/engine/readings.py`: `Reader.scope`, `Readings.declare`, `read` and `ask` through the declared fetch, keys as wire scopes, `Kept.produce`, `Reading.wire` and `stale_at`, the `kept=` hook and the `on_change=` argument that `Readings.changed` and `Readings.stale` call; delete `every`, `settle`, the ended-counter and the captured fetches; declare each reader's scope in `READERS`.
9. [x] Create `engine/engine/live.py` (producer, specs, `Notices`, `Announcing`, `build`); modify `engine/engine/worker.py` to register `Announcing` and `engine/engine/activities/feeds.py` to announce its stale pairs.
10. [x] Modify `engine/engine/api.py` (the `Stream` kind with the `live` stream, and the `live` read) and `engine/engine/desk/server.py`: build the hub with `runner.liveness_bound`, the threaded ticker and the system clock; declare every kind's fetch; start and stop the notice listener; serve `GET /live` through the table's stream and `/api/v1/live` after the token; add `Response.stream` and the Handler's stream write; delete `/settled`.
11. [x] Modify `plugins/factory/sfactory/status.py` (the three states), `plugins/factory/sfactory/ui/fmt.py` (`clock`, `iso`) and `plugins/factory/sfactory/ui/html.py` (`live`, `live_state`, `updated_note`, `clock`, `as_of` as a time of day).
12. [x] Modify `engine/engine/desk/assets.py` to inline `runtime/factory_runtime/live/bindings/web/client.js` and `runtime/factory_runtime/live/bindings/web/regions.js` ahead of the pages' script, and `engine/engine/desk/pages.py`: the live block as one wiring call with `clockText`, `live_region` over readings, the state word and the `<template>` in the frame of a page with a live part, the hub's measures part on the System page as Looks specifies.
13. [x] Modify `engine/engine/desk/ci_pages.py`, `engine/engine/desk/flows_pages.py`, `engine/engine/desk/inbox_pages.py`, `engine/engine/desk/overview.py` and `engine/engine/desk/repos.py` so each live region names the readings it draws and reads through the declared fetch.
14. [x] Modify `engine/engine/desk/samples.py` with the five-state sample and the updated-note sample.
15. [x] Modify `engine/engine/cli.py` (`factory engine live`, `factory engine watch READ` over `/api/v1/live` with the CLI's token).
16. [x] Hold the pages to the live module with two `[[banned]]` rules in `.skillcheck.toml` over the page globs (a departure from the first plan of a check of its own and a `[live]` setting: see the last Open Question), reading code through `plugins/factory/skillcheck/config.py` and `plugins/factory/skillcheck/checks.py`; the CLAUDE.md self-check line is not added; tests in `tests/test_skillcheck.py`.
17. [x] Create `engine/tests/test_live_desk.py`; modify `engine/tests/test_readings.py`, `engine/tests/test_live_reads.py` and `tests/test_page_scripts.py`.
18. [x] Modify `docs/designs/modules.md`, `docs/designs/desk.md` and `docs/designs/design-system.md` to say what is true now.
19. [x] Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [x] `runtime/factory_runtime/live/` holds a core, ports, a threaded binding, a browser client, a regions binding and a React hook; `HubContract` and `TickerContract` pass on the fakes and the threaded binding, and the client conformance passes on both page bindings, in CI with node (tests 1 to 9, 12, 13, 14).
- [x] The core imports only the standard library and itself, and `Readings` imports no hub (test 10; `engine/engine/readings.py`).
- [x] A change made in the Desk, a commit to a store in another process, an activity's end and a feed's stale pair each reach a viewing tab as one push, and a re-read with an unchanged payload reaches none; every read is re-read at its period, and a notice only brings it forward (tests 15, 17, 18; `HubContract.test_every_read_is_read_again_at_its_period_whatever_tells_it`, `test_a_period_tuned_while_viewed_takes_effect_at_the_next_tick`; `engine/tests/test_live_desk.py` `test_no_declared_reader_is_without_a_period_or_a_scope_rule`).
- [x] A tab that reconnects after a Desk restart, and a `watch` of a read no page has drawn, are produced like any other key (tests 5, 16).
- [x] No Desk page sets a timer to redraw or opens a stream of its own: `data-every`, `every()`, `Readings.settle` and `/settled` are gone, and the assembled script holds one `EventSource`, in the module's client (tests 24, 26).
- [x] A held part (focus, open popover, an unsent edit) is not swapped and shows "Updated" with a way to show its newest version (tests 14, 24).
- [ ] Every page with a live part shows connecting, live, stale, not current or connection lost in its top bar as a word and a shape with its time, never colour alone, and a read whose refresh hangs turns stale on its own, at phone and desk width and in both themes (tests 14, 24, 27; look:state, look:overview).
- [ ] `/live`, `/api/v1/live` and `factory engine watch` carry the same stream through the table's one entry; the `live` read, `factory engine live` and the System page show streams, reads watched, changes, pushes, page asks, lag and streams that came back with their units (tests 19, 20, 21; look:measures).
- [x] `skillcheck --strict` finds a page's own timer or stream through two `[[banned]]` rules over the page globs, takes a line's `skillcheck: ignore SC021 (why)`, and is clean on this repo (tests 25, 26).
- [x] `docs/designs/modules.md`, `docs/designs/desk.md` and `docs/designs/design-system.md` say what is true now.

## Open Questions

- [ ] Split? About 57 files, but the Desk and its tests cannot ship before the module, and a half-live Desk keeps two mechanisms. Recommended: one task, built in the checklist's order; if it must split, cut after item 6 (the module, with its suite and its three bindings, usable on its own) and after item 18 (the notices, the Desk, API, CLI, measures and check).
- [ ] FamilyOffice's move (its three topics, its polling hooks, an asyncio transport binding passing `HubContract`, its own `ChangeSource`, its hub removed) is in its repo, through its flow. Recommended: a separate task there, blocked by this one and its pin move; this design ships the React hook and the contract it needs.
- [ ] A push makes a page fetch itself once, the existing path. Recommended: keep, and add a regions-only fragment endpoint only if a measure shows the fetch costing something.
- [ ] A React product imports `client.js` and `react.js` from its pinned runtime package through its bundler's path alias, never a copy. Recommended: keep; the FamilyOffice task wires the alias, and if its bundler cannot reach the installed package it ships a check that the file it builds from has the pin's hash.
- [ ] Parts say when they were read as a time of day ("Read from GitHub at 14:03") instead of an age ("2 min ago"), on every Desk page. Recommended: yes, because an unchanged re-read pushes nothing, so an age would go untrue with no timer to redraw it, and a time of day stays true with none.
- [ ] Notices are coarse: an activity's end and a store's commit say "something local changed", so every viewed local key is read again (at most one read in flight and one after it per key). Recommended: keep, because a writer then needs to know nothing of pages and the version drops re-reads that found nothing; narrow a notice to its kind and subject only if the measures show the re-reads costing something.
- [ ] Build: `live.sock`'s owner in `stores.PLACES` is `engine/live.py`, not `sfactory/stores.py` as the Files table says, because `tests/test_stores.py` holds a place's owner to the file that calls `stores.place(..., "live.sock")` and leaves `stores.py` out of that scan. Recommended: keep `engine/live.py`, which binds the socket.
- [ ] Build: the API takes only a bearer token (its existing rule, `test_the_desk_cookie_never_opens_the_api`), and there is no CLI token yet. `factory engine watch` and `factory engine live` read `/api/v1/...` with the token in `FACTORY_ENGINE_TOKEN` (a `read` token from `factory engine token new`), and say how to make one when it is unset. Recommended: keep; if the CLI should need no setup, give it a read token of its own made at install, as `desk.token` is, in a task of its own.
- [ ] Build: the production pages' live parts name the composite `production` read (with the run page's `flow.runs:<project>`), not each component read: a component read (`deploy.record`, `instance.health`) is read only inside production's own read, with its context, so it cannot be produced from its scope alone. A change in a component reaches the page at `production`'s probe or a notice. Recommended: keep.
- [ ] Build: a notice from another process expires what it names (`Readings.stale(kind, subject, wait=False)`) before the hub reads again; otherwise a kept value still inside its `fresh` would be told as it is and the change missed. Recommended: keep.
- [ ] Build: `Readings.read` and `ask` take an optional fetch for a house whose read needs context at the call (production's reads in the feed activity, `run.heard`, `run.woke`, `flow.reads`); every kind a live part names has a declared fetch (test 16). Recommended: keep.
- [ ] Build: the GitHub reads' scope is the checkout's path, so a path with a space would split in `data-reads`. Recommended: keep (checkout paths are the engine's own), and key them by project if one ever has a space.
- [ ] Build: beyond the Files table: `engine/engine/desk/design_page.py` (the `/design` section "A page that stays current"), `engine/engine/desk/__main__.py` (the Desk starts its notice listener), `runtime/factory_runtime/live/bindings/web/__init__.py` (the one owner of inlining the bindings into a classic script, used by `assets.py` and `tests/test_page_scripts.py`, which has no engine dependencies), `docs/designs/platform.md` (its live-region lines said `/settled` and `every`), and existing tests that used the removed API (`test_desk`, `test_feeds`, `test_flows_desk`). The "Updated" `<template>` sits in the document's head (`pages.document(templates=)`), so no page body carries a button it is not showing. Recommended: keep.
- [ ] Build: the hub's `Subscription` remembers the version each viewer holds (`seen`), so a restarted hub never pushes a version the tab already has (test 5); the threaded binding's `stream()` returns a `Frames` iterator whose `close()` leaves the hub even when no frame was read (test 12); `Kept.produce` clears a key's expired mark when it reads it, as `get` does. Recommended: keep.
- [ ] Build (after the review's bar): `[live] pages` lists globs (`engine/engine/desk/*.py`, `plugins/factory/sfactory/ui/*.py`) with one exemption, `engine/engine/desk/server.py` (it serves the stream), not the eight files by name the design gives: a page module listed by hand left real page code unchecked (backlog_pages.py's script is part of the Desk's one script), and a new one would be unchecked by default. Recommended: keep the globs.
- [ ] Build (after the review's bar): the `Producer` port's `produce(key, again=True)`: a probe's tick and a change read again whatever is held, and only a key's first viewer may be answered a current value as it is. Re-deciding freshness at each tick read every second tick (the read's own stamp lands just after the tick). Recommended: keep; a product's producer takes the flag.
- [ ] Build (after the review's bar): a read of the table answered only inside the Desk's process (the `live` read, its hub) is marked `desk=True`; the CLI's `factory engine get` asks the Desk's API for it, as `factory engine live` does, so every face reaches it the same way. Recommended: keep.
- [ ] Build (after the review's bar): `stores.open_db(..., record=False)` for a store that is not the factory's record: the usage scan's cache stays quiet, so a transcript scan no longer re-reads every viewed local key. Recommended: keep.
- [ ] Build (after the review's bar): `regions.js` takes the held part's note (`note`, the module's own by default; the Desk passes its template), the view-only controls (`views`, `viewKey`: the Desk's disclosures and folds, whose focus does not hold a part and is put back after the swap) and the page's liveness bound (`bound`, from `ui.live_state(bound)`'s `data-bound`, so a first load or a return that hears nothing turns "Connection lost"); `connect` gains `reads(list)`, which reopens the stream when a swap names more reads. Recommended: keep.
- [x] Build (look step; decided by the person, 2026-12-28: "generic, the same way as FamilyOffice, one place, no new mechanism"): the page rule is not a `[live]` section of `.factory.toml` with a check of its own (the engine's build of main refused the section, so every `factory` command in this worktree failed). It is two `[[banned]]` rules in `.skillcheck.toml`, the mechanism FamilyOffice already keeps its own rules in (CLAUDE.md rule 3), over the page globs; skillcheck's `[[banned]]` now reads the files its `paths` name, code too (`plugins/factory/skillcheck/config.py`, `plugins/factory/skillcheck/checks.py`; a rule with no `paths` reads the docs as before, so FamilyOffice's output is unchanged), and the server's one line says why on it (`# skillcheck: ignore SC021 (...)`). So `sfactory/livecheck.py`, `factory live check`, `[live]` in `config.py`, `.factory.toml` and the CLAUDE.md line are gone; tests 25 and 26 are in `tests/test_skillcheck.py`, and test 24 reads the timer rule from `.skillcheck.toml`.
- [ ] Build (after "Approve the merge" asked for changes): every viewed read is re-read at its reader's period, local ones too (`ReadSpec.reread_every`, required: the hub refuses a spec without one, so no `probe_every=None`), since not every change is announced and a value that moves with time alone (silent since, stale) is found only by a re-read; a notice only brings the next read forward. Same-version answers with new times reach the tab as a `still` frame (no redraw), so the top bar's Stale never lies on a quiet page. Held by `HubContract` (`test_a_same_version_answer_with_later_times_keeps_the_page_live`, `test_every_read_is_read_again_at_its_period_whatever_tells_it`) and `engine/tests/test_live_desk.py` (`test_no_declared_reader_is_without_a_period_or_a_scope_rule`). Recommended: keep. This supersedes "Notices are coarse" above where it implies a local read needs no period.
- [ ] Build (after "Approve the merge"): a scoped read declares which scopes exist now (`ReadSpec.accepts`; the Desk's `Readings.declare(kind, fetch, exists)`: a served project, a configured checkout, a whole number of days); the hub refuses any other key with 422 before it subscribes, reads or keeps anything (`ScopesTest`: `github.ci:/tmp` and others). Recommended: keep.
- [ ] Build (after "Approve the merge"): `data-reads` carries each key percent-encoded with the version drawn (`key@version`), and the client starts from those versions: the first push after connecting no longer refetches the page just drawn, and a checkout path with a space stays one entry. This supersedes the "path with a space" question above. Recommended: keep.
- [ ] Build (after "Approve the merge"): the CLI reads the Desk's API with its own read token (`tokens.cli_token`, kept in `cli.token` in the config folder, mode 0600, made again when revoked), so no person makes or exports one; `FACTORY_ENGINE_TOKEN` is gone. This supersedes the CLI-token question above. Recommended: keep.
- [ ] Build (after "Approve the merge"): every moment a page shows is written by `fmt.clock` in the engine's zone (`html.ZONE`, set per Desk request; `<html data-zone>` for the script), the not-today form is the day with its weekday (`Sat 26 Dec 14:03`, `fmt.MOMENT`); the Fleet's state says "Silent since 09:12" (`Machine.read_state`, derived at read, never stored). Recommended: keep.
- [ ] Build (after "Approve the merge"): the measured benefit is a hub measure (`Measures.polls`: the page asks a timer at each viewer's quickest read would have made, what each page did before the stream), shown beside the pushes on the System page's "Live pages" part, the API and `factory engine live`; a push costs at most one page ask, so the saving shown is a floor. Recommended: keep.
- [ ] Build (after "Approve the merge"): the looks' 404s were the Overview sample's live parts opening `/live` on the preview (a part with no read is now `live-plain` and opens no stream) and the browser's own `/favicon.ico` (every Desk page names `/icon.svg`; the report page, whole in itself, names an empty `data:` icon). The Desk and its preview answer files from one table (`assets.FILES`); `test_everything_a_page_asks_the_server_for_is_answered_by_the_preview_and_the_desk` holds it. Recommended: keep.
- [ ] Build (after "Approve the merge"): `live.sock`'s owner is `sfactory/stores.py` again, as the Files table says (the store test reads its own bare `place(...)` calls); `python -m factory_runtime.live.bindings.web` prints the bindings' folder for a product's bundler alias (`bindings/web/__main__.py`, beyond the Files table). This supersedes the `live.sock` owner question above. Recommended: keep.
- [ ] Build (after the review's bar, attempt 7): the fleet read carries facts, never words: `ops.fleet_now` gives the machines and the ids that are silent by the reader's stale bound against `reported_at` (`ops.FleetNow`); the page says them through `pages.machine_state` with the moment drawn by `ui.clock`. `Machine.read_state` is gone. This supersedes the `Machine.read_state` clause above. Recommended: keep.
- [ ] Build (after the review's bar, attempt 7): what turns with time alone is a moment or a fact of a read, never a duration measured to the page's render. The Overview says "in Build since 13:20, usually 12 min", "the oldest waiting since …", "open since …", and the slow mark and the day's counts are worked out by the run log's read (`overview.Counted`), so its re-read finds a run turning slow. The step trend counts an open step with its time as of the run log's read (`Counted.open`, see below) and says "one still open". The run page says "Last heard at 14:03: …" from the `run.heard` read (declared, keyed by run id, named by the run part). Recommended: keep.
- [ ] Build (after "Approve the merge" asked for changes, attempt 9; this corrects attempt 7's answer, which let `run.heard` turn a new version as its `seconds` moved and so pushed every open run page once a period with the same words): a kept reading's value holds facts, never a measure to the read's moment (an age, "now", a countdown). `ops.Heard` holds `step`, `what`, `at` and `overdue`; `run_heard` picks the newest record by `at`; a face that says how long ago works it out from `at` as it draws (`cli.heard_words`). A kind that must carry the read's moment declares the field by its path (`Reader.clock`, which `live.clock_fields` adds to what the change test leaves out): `overview.runs` declares `counted.open` and `counted.at` (each open step's time as of the read, which the step trend counts in its shares and its empty check, saying "one still open, counted to 09:05" with the moment they are counted to, `Counted.at`, never the page's, drawn with no live key so a Still moves neither it nor the shares; after the review's bar, attempt 10, and the checks, attempt 11), and `flows.figures` declares `since` (the window's start, the read's moment less its days). The class is held by `ClockTest` in `engine/tests/test_live_desk.py`: each kind the hub serves is read twice over the same facts (a fixture project, its run log, a waiting question, a machine, one product with an instance whose health answers, its deploy record, releases and a rollout running on Temporal, and Temporal, GitHub and the transcripts fixed at the call that reaches them), with the clock moved between, and its versions must be equal. A kind the hub does not serve is only checked as refused by it, never read on its own: production's parts (`deploy.record`, `deploy.paused`, `deploy.releases`, `deploy.inventory`, `instance.health`, `rollout.run`, `environment.flows`) are read inside production's read, which the test asserts carries each with a value, so they are inside a version it holds (attempt 10); `flow.reads`, `run.woke` and `machine.report` are read by a page as it draws (a flow's trigger reads, a run's woke events, a machine's report), inside no served read, and the test only checks them refused. Recommended: keep.
- [ ] Build (after the review's bar, attempt 7): which projects exist for a subscribe's scope check is read from the kept frame (`frame` read's projects), never by reading every served repo again per key; a project added a moment ago is accepted once the frame is read again (at most its period). `test_a_subscribe_reads_no_repo_to_tell_which_projects_exist` holds it. Recommended: keep.
- [ ] Build (after the review's bar, attempt 7): a part names every reading it draws: the product page's environment parts name `production`, `flow.runs`, the fleet and, on the first, the costs reading; `product-now` names what it draws itself. A stream counts a reconnect only when its client says it resumes (`resume=1`, sent by `client.js` on a reopen, or a Last-Event-ID); `Measures.probed` is gone, since every viewed read has a ticker. A same-version re-read moves each part's `<time data-read>` moment too (`regions.js` `retime`), and a page drawn while its read was stale carries that reading's version as drawn (`Kept.drawn`), so it is owed the fresh answer. The CLI's token name `cli` is reserved (`tokens.make` refuses it) and made under the store's write lock, so CLIs that start at once share one and no person's token is revoked. Recommended: keep.
