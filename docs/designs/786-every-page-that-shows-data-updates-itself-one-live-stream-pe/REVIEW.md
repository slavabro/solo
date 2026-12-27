# Review: #786 — Every page that shows data updates itself: one live stream per tab, pushed on change, the same module in the Desk and every project

**Design:** [design.md](design.md)

## What This Does

Pages that show data change in place when the data changes, in the Desk and in any project, through one shared module instead of a timer per page.

- A new runtime module, `live`, keeps one stream open per browser tab and pushes a read's new version only when it really changed.
- A change the factory makes itself is pushed at once; a source that cannot tell (GitHub, CI, health checks) is checked at the freshness its reader already declares, only while someone is looking, and stops when the last viewer leaves.
- The Desk's page timer and its "wait until a read ends" call go; the top bar of every page says "Live", "As of 14:03" or "Connection lost, showing values from 14:03", with a word and a shape each.
- A part you are using (focus, an open menu, an unsent edit) is never swapped under you: it says "Updated" and lets you show it.
- The API offers the same stream, the CLI can watch a read, and the Desk shows the hub's numbers (viewers, keys, producers, pushes, lag, reconnects).
- A project check refuses a page that polls on its own timer or opens a stream of its own.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `runtime/factory_runtime/live/__init__.py`
  The module's public names: `Hub`, `ReadSpec`, `ReadKey`, `Answer`, `Push`, `Beat`, ports.
- `runtime/factory_runtime/live/core/__init__.py`
  Marks the core (the module contract's `core/`); re-exports model and hub.
- `runtime/factory_runtime/live/core/model.py`
  Read keys, specs, answers, pushes, beats and the version (the change test without clock fields).
- `runtime/factory_runtime/live/core/hub.py`
  The hub: one channel per key, one producer per key, latest-wins subscriptions, heartbeat derived from the liveness bound, resume by versions, measures.
- `runtime/factory_runtime/live/ports.py`
  `Clock`, `Producer`, `Ticker`: what the core needs.
- `runtime/factory_runtime/live/events.py`
  The wire's event names (`read`, `beat`) the stream and the clients share.
- `runtime/factory_runtime/live/bindings/__init__.py`
  Package marker for the bindings.
- `runtime/factory_runtime/live/bindings/sse.py`
  Server-Sent Events framing of a push or beat, and parsing of the `seen` versions a client resumes with.
- `runtime/factory_runtime/live/bindings/threaded.py`
  The threaded binding: system clock, a thread ticker and `stream()`, one blocking frame iterator per connection (the Desk's server is threaded).
- `runtime/factory_runtime/live/bindings/web/client.js`
  The browser client every page binding uses: one stream, closed while hidden, resumed from the versions seen, the page's live/as-of/lost state, and `holds` (never swap under a person's input).
- `runtime/factory_runtime/live/bindings/web/react.js`
  The component binding: `useLive(reads)` returns the latest values and the state, applied through `holds`.
- `runtime/factory_runtime/live/testing/__init__.py`
  Package marker for the test kit.
- `runtime/factory_runtime/live/testing/fakes.py`
  `FakeClock`, `FakeTicker`, `FakeProducer`: drive time and answers by hand.
- `runtime/factory_runtime/live/testing/conformance.py`
  `HubContract`: the cases every hub wiring must pass (one producer per key, no push without a change, latest wins, heartbeat, resume, stop at the last viewer).
- `runtime/factory_runtime/live/testing/client_conformance.js`
  The browser cases every page binding must pass, run by node over fake `EventSource`, timers and visibility.
- `runtime/tests/test_live_hub.py`
  Runs `HubContract` on the fakes, plus the core's own edge cases.
- `runtime/tests/test_live_stream.py`
  The SSE framing and the threaded `stream()` through a real hub.
- `runtime/tests/test_live_client.py`
  Runs the client conformance under node for the Desk's binding and the React hook.
- `engine/engine/live.py`
  The Desk's composition root for the module: its specs from the readers, its producer over `Kept`, the one hub, the measures.
- `plugins/factory/sfactory/livecheck.py`
  `factory live check`: no page polls on its own timer or opens a stream of its own.
- `tests/test_livecheck.py`
  The check's findings, its exemptions and a run on this repo.
- `engine/tests/test_live_desk.py`
  The Desk's producer, its stream route, event-first and probed pushes, the measures.

## Modified Files

- `runtime/pyproject.toml`
  Ship the `.js` files of `live/bindings/web` and `live/testing` as package data.
- `engine/engine/readings.py`
  A kept read says where it ended and what it is called on the wire; `Kept` remembers each key's fetch; `every`, `settle` and the ended-counter go.
- `engine/engine/desk/server.py`
  `GET /live` streams the hub to the page and to API clients; `/settled` and the page-level reading wait go; changes tell the hub.
- `engine/engine/desk/pages.py`
  The one script's live block is the push client plus the swap; `live_region` names the readings it draws; the page's state word; the hub's measures part.
- `engine/engine/desk/assets.py`
  Serve the runtime's `client.js` inside the one script.
- `engine/engine/desk/ci_pages.py`
  Its live regions name their readings instead of an interval.
- `engine/engine/desk/flows_pages.py`
  Same.
- `engine/engine/desk/inbox_pages.py`
  Same.
- `engine/engine/desk/overview.py`
  Same.
- `engine/engine/desk/repos.py`
  Same.
- `engine/engine/desk/samples.py`
  A sample of the state word in its three states and of an "Updated" part on `/design`.
- `plugins/factory/sfactory/ui/html.py`
  `live(region, reads, body)` replaces `live(region, every, body)`; `live_state()` draws the state word in its three shapes; `updated_note()`.
- `plugins/factory/sfactory/status.py`
  Three states, `live`, `asof` and `lost`, each with a word and a shape.
- `engine/engine/api.py`
  The one table declares the stream and the `live` read (the hub's measures).
- `engine/engine/cli.py`
  `factory engine live` (the measures) and `factory engine watch READ` (the stream).
- `plugins/factory/sfactory/config.py`
  Parse `[live]` in `.factory.toml`, as `[os]` is.
- `plugins/factory/sfactory/cli.py`
  Register `factory live check`.
- `.factory.toml`
  Rules file: adds `[live]` (the page code the check scans, and each exempt file with why). It grants the check its scope; no tool, permission or lens.
- `CLAUDE.md`
  Rules file: the self-checks list gains `factory live check`.
- `engine/tests/test_readings.py`
  Drop the `every`/`settle` cases; add the kept-read hook and stored fetch.
- `engine/tests/test_live_reads.py`
  A push-driven redraw reads only what the Desk keeps (its walk uses `data-reads`).
- `tests/test_page_scripts.py`
  The page script test follows the new live block under node.
- `docs/designs/modules.md`
  Section 9 table: the `live` module; the shape of a client-side binding.
- `docs/designs/desk.md`
  How a Desk page stays current: pushes, the state word, "Updated" parts.
- `docs/designs/design-system.md`
  The state word and the "Updated" marker as parts of the design system.

Totals: 22 new, 25 modified, 0 deleted

## Key Decisions

- Why Server-Sent Events and not WebSocket? The stream is one-way, plain HTTP, reconnects by itself in the browser, and runs on the Desk's simple server.
- Why does a push make the page fetch itself instead of carrying the new HTML? One drawing path stays (the page function and the swap code that exist); a fragment endpoint can come later if a measure asks for it.
- Why no new setting? How often a probed read is checked is the reader's existing freshness, and the heartbeat is half the engine's liveness bound, so there is nothing left to tune.

## Open Questions

- Split? About 47 files. Recommended: one task, built in the checklist's order; if it must split, after the module and its suite, then the Desk, API, CLI and check.
- FamilyOffice's move is a separate task in its repo, blocked by this one. Recommended: yes.
- A worker's writes to the run log are not heard by the Desk process, so those reads are also checked at their freshness while viewed. Recommended: keep, and file a follow-up for the run log's writer to announce changes.
- Recommended: keep the page fetch per push; add a regions-only endpoint only if a measure shows a cost.
- Recommended: the React binding ships as source in the runtime and a product copies it at its pin move.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
