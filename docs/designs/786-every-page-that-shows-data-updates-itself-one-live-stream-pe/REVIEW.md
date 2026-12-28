# Review: #786 — Every page that shows data updates itself: one live stream per tab, pushed on change, the same module in the Desk and every project

**Design:** [design.md](design.md)

## What This Does

Pages that show data change in place when the data changes, in the Desk and in any project, through one shared module instead of a timer per page.

- A new runtime module, `live`, keeps one stream open per browser tab and pushes a read's new version only when it really changed.
- The Desk hears every change, wherever it is made: a change made from the Desk itself, and a write by a flow's worker or a step's command on the same machine, which now sends the Desk a small notice ("something changed") when it commits or finishes. Nothing that the factory writes itself is checked on a timer any more.
- Only a source that cannot tell (GitHub, CI, health checks) is checked, at the freshness its reader already declares, only while someone is looking, and stops when the last viewer leaves.
- The Desk's page timer and its "wait until a read ends" call go. The top bar of a page with live parts says "Connecting…", "Live", "Stale · as of 14:03", "Not current · as of 14:03" or "Connection lost, showing values from 14:03", each with a word and a shape; a read that hangs turns "Stale" on its own.
- Each part says when it was read as a time of day ("Read from GitHub at 14:03") instead of an age, so it stays true without a timer.
- A part you are using (focus, an open menu, an unsent edit) is never swapped under you: it says "Updated" and "Show" puts in its newest version.
- The API offers the same stream from the one table, the CLI can watch a read, and the System page shows the hub's numbers (streams open, reads watched, reads checked on a timer, changes, pushes, time from change to page, reconnects).
- A project check refuses a page that polls on its own timer or opens a stream of its own; the Desk's own pages are checked by glob, with one exemption: the server that serves the stream.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `runtime/factory_runtime/live/__init__.py`
  The module's public names: `Hub`, `ReadSpec`, `ReadKey`, `Answer`, `Push`, `Beat`, `Scope`, ports.
- `runtime/factory_runtime/live/core/__init__.py`
  Marks the core (the module contract's `core/`); re-exports model and hub.
- `runtime/factory_runtime/live/core/model.py`
  Read keys, the scope rule (none, needed, optional), specs, answers, pushes, beats and the version (the change test without clock fields).
- `runtime/factory_runtime/live/core/hub.py`
  The hub: one channel per key, one producer per key, latest-wins subscriptions, heartbeat derived from the liveness bound read at each use, resume by versions, measures.
- `runtime/factory_runtime/live/ports.py`
  `Clock`, `Producer`, `Ticker`, `ChangeSource`: what the core needs and what tells it.
- `runtime/factory_runtime/live/events.py`
  The wire's event names (`read`, `beat`) the stream and the clients share.
- `runtime/factory_runtime/live/bindings/__init__.py`
  Package marker for the bindings.
- `runtime/factory_runtime/live/bindings/sse.py`
  Server-Sent Events framing of a push or beat, and parsing of the `seen` versions a client resumes with.
- `runtime/factory_runtime/live/bindings/threaded.py`
  The threaded binding: system clock, a thread ticker and `stream()`, which subscribes before it returns (an unknown read raises at once) and then yields one connection's frames.
- `runtime/factory_runtime/live/bindings/web/client.js`
  The browser client every page binding uses: one stream (it opens the `EventSource` itself), closed while hidden, resumed from the versions seen, the page's state, and `holds` (never swap under a person's input).
- `runtime/factory_runtime/live/bindings/web/regions.js`
  The server-rendered binding: a push makes the page fetch itself once and swap its named regions, holding one the person is using with the "Updated · Show" note.
- `runtime/factory_runtime/live/bindings/web/react.js`
  The component binding: `useLive(reads)` returns the latest values and the state, applied through `holds`.
- `runtime/factory_runtime/live/testing/__init__.py`
  Package marker for the test kit.
- `runtime/factory_runtime/live/testing/fakes.py`
  `FakeClock`, `FakeTicker`, `FakeProducer`: drive time and answers by hand.
- `runtime/factory_runtime/live/testing/conformance.py`
  `HubContract` (one producer per key, no push without a change, latest wins, heartbeat, resume, stop at the last viewer) and `TickerContract` (calls again and again, stops at its cancel), each run on the fakes and on the threaded binding.
- `runtime/factory_runtime/live/testing/client_conformance.js`
  The browser cases every page binding must pass, run by node over fake `EventSource`, timers, visibility and document, on `regions.js` and on `react.js`.
- `runtime/factory_runtime/live/testing/react_stub.js`
  The stand-in `react` module (`useState`, `useEffect`, `useRef`) node maps in when it runs `react.js` under the client conformance: no npm dependency.
- `runtime/tests/node.py`
  The runtime tests' own node guard: skipped where node is missing, a failure when `CI` is set (the runtime job cannot import the repo's `tests/isolation`).
- `runtime/tests/test_live_hub.py`
  Runs `HubContract` and `TickerContract` on the fakes, plus the core's own edge cases.
- `runtime/tests/test_live_stream.py`
  The SSE framing, the threaded `stream()` through a real hub, and `TickerContract` on `ThreadTicker`.
- `runtime/tests/test_live_client.py`
  Runs the client conformance under node on `regions.js` and `react.js`, loaded from the installed package (`importlib.resources`), so it also proves the package data ships.
- `engine/engine/live.py`
  The engine's wiring of the module: its specs from the readers, its producer over `Kept`, the one hub, the measures, the Desk's listener for change notices (its `ChangeSource`) and the worker's activity interceptor that announces an activity's end.
- `plugins/factory/sfactory/livecheck.py`
  `factory live check`: no page polls on its own timer or opens a stream of its own.
- `tests/test_livecheck.py`
  The check's findings, its exemptions and settings over a made repo; and a run on this repo.
- `engine/tests/test_live_desk.py`
  The Desk's producer, declared scopes and fetches, change notices, the stream route and the API stream, the measures.

## Modified Files

- `runtime/pyproject.toml`
  Ship the `.js` files of `live/bindings/web` and `live/testing` as package data.
- `.github/workflows/ci.yml`
  The runtime job sets up node, so `test_live_client` runs there and is never skipped.
- `engine/engine/readings.py`
  A `Reader` declares its scope and whether it is local; each kind's fetch is declared once and takes the wire scope; a kept read names its wire key and says when it is kept and when it turns stale; `every`, `settle` and the ended-counter go.
- `plugins/factory/sfactory/stores.py`
  `announce(kind, subject)`: a change notice to the Desk on this machine, never waiting and silent when no Desk listens; `open_db`'s connections announce on a commit that changed rows; the notice socket is a declared `Place`.
- `engine/engine/worker.py`
  Registers the activity interceptor from `engine/engine/live.py`: every activity's end announces a change.
- `engine/engine/activities/feeds.py`
  Announces each `(kind, subject)` the feed's events said changed, beside expiring its own reads.
- `engine/engine/desk/server.py`
  `GET /live` streams the hub to the page through the table's stream handler; `/settled` and the page-level reading wait go; the Desk's own changes tell the hub; the Desk's settings read through each kind's declared fetch.
- `engine/engine/desk/pages.py`
  The one script's live block is one wiring call of `regions.js`; `live_region` names the readings it draws; the page's state word (drawn when the page has a live part); the hub's measures part on the System page.
- `engine/engine/desk/assets.py`
  Serve the runtime's `client.js` and `regions.js` inside the one script, their `export` keywords and `regions.js`'s import line dropped.
- `engine/engine/desk/ci_pages.py`
  Its live regions name their readings instead of an interval, and read through the kind's declared fetch.
- `engine/engine/desk/flows_pages.py`
  Same.
- `engine/engine/desk/inbox_pages.py`
  Same.
- `engine/engine/desk/overview.py`
  Same.
- `engine/engine/desk/repos.py`
  Same.
- `engine/engine/desk/samples.py`
  A sample of the state word in its five states and of an "Updated" part on `/design`.
- `plugins/factory/sfactory/ui/html.py`
  `live(region, reads, body)` replaces `live(region, every, body)`; `live_state()` draws the state word; `updated_note()`; `as_of` says the read's time of day in a `<time>` the one script formats, not an age.
- `plugins/factory/sfactory/ui/fmt.py`
  `clock(at)`: a time of day (HH:MM, 24-hour; the date too when it is not today) and `iso(at)`, what `ui.clock` writes.
- `plugins/factory/sfactory/status.py`
  Three states, `connecting`, `live` and `lost`, each with a word and a shape; stale and failed reuse `degraded` and `unknown`, as `ui.as_of` does.
- `engine/engine/api.py`
  The one table gains a `Stream` entry kind: the `live` stream at `/api/v1/live` (scope `read`), served by one handler the Desk's `/live` also calls; and the `live` read (the hub's measures).
- `engine/engine/cli.py`
  `factory engine live` (the measures) and `factory engine watch READ` (the table's stream, with the CLI's token).
- `plugins/factory/sfactory/config.py`
  Register `[live]` in `SECTIONS`, as `[os]` is, so `declared()` lists it and the faces show it.
- `plugins/factory/sfactory/cli.py`
  Register `factory live check`.
- `.factory.toml`
  Rules file: adds `[live]` (the Desk's page modules by name, no exemption). It grants the check its scope; no tool, permission or lens.
- `CLAUDE.md`
  Rules file: the self-checks list gains `factory live check`.
- `tests/test_stores.py`
  A commit that changed rows announces its store once; one that changed none announces nothing; with no listener `announce` returns at once and says nothing.
- `engine/tests/test_readings.py`
  Drop the `every`/`settle` cases; add the declared scope and fetch, the kept-read hook and `stale_at`.
- `engine/tests/test_live_reads.py`
  A push-driven redraw reads only what the Desk keeps (its walk uses `data-reads`).
- `engine/tests/test_desk_samples.py`
  The `/design` sample's five states, their words and times, and the updated note.
- `tests/test_page_scripts.py`
  The page script test runs the assembled script under node.
- `docs/designs/modules.md`
  Section 9 table: the `live` module; the shape of a client-side binding.
- `docs/designs/desk.md`
  How a Desk page stays current: notices, pushes, the state word, "Updated" parts.
- `docs/designs/design-system.md`
  The state word, the "Updated" marker and times of day as parts of the design system.

Totals: 25 new, 32 modified, 0 deleted

## Key Decisions

- Why does every write send a notice instead of the Desk checking the run log every few seconds? The writes happen in other processes (the worker, a step's commands), so without a notice the only way to see them is a timer, which this task removes. A notice costs the writer nothing, needs no Desk to be running, and a lost one is healed by the next.
- Why are notices coarse ("something local changed") rather than naming exactly what changed? A writer then needs to know nothing about pages; the Desk re-reads only what someone is looking at, and drops a re-read that found nothing new.
- Why does a push make the page fetch itself instead of carrying the new HTML? One drawing path stays (the page function and the swap code that exist); a fragment endpoint can come later if a measure asks for it.

## Open Questions

- Split? About 57 files. Recommended: one task, built in the checklist's order; if it must split, after the module and its suite, then the notices, the Desk, API, CLI and check.
- FamilyOffice's move is a separate task in its repo, blocked by this one. Recommended: yes.
- Recommended: keep the page fetch per push; add a regions-only endpoint only if a measure shows a cost.
- A React product imports the shared client from its pinned runtime package, never a copy. Recommended: yes; the FamilyOffice task wires it.
- Parts say "read at 14:03" instead of "read 2 min ago" on every Desk page. Recommended: yes, because an age would go untrue without a timer to redraw it.
- Notices stay coarse until the numbers on the System page show the re-reads cost something. Recommended: yes.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
