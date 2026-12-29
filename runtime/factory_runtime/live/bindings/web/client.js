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

// A region a person is using is never swapped: the focus is on a control inside it (the region itself, focused by
// "Show", is not use; nor is a control matching `views`, one that only changes what the part shows, as a disclosure),
// it has an open popover, or a field they changed and have not sent.
export function holds(region, active, views = "") {
  if (active && active !== region && region.contains(active) && !(views && active.matches(views))) return true;
  if (region.querySelector(":popover-open")) return true;
  return [...region.querySelectorAll("input, textarea, select")].some(liveEdited);
}

// A field changed from what the page drew: a select by its options (it has no defaultValue; with no option drawn
// selected, a single select starts on its first), any other by its value.
function liveEdited(f) {
  if (f.type === "hidden" || f.type === "checkbox") return false;
  if (f.options) {
    const options = [...f.options];
    const drawn = options.some((o) => o.defaultSelected);
    return options.some((o, i) => o.selected !== (drawn ? o.defaultSelected : !f.multiple && i === 0));
  }
  return f.value !== f.defaultValue;
}

// Connect the page's reads. `env` carries what the page gives: timer(fn, ms) -> handle, clear(handle), onPush(push),
// onState({state, at, closed}), and optionally onStill(still): a read answered again with the version held, whose
// read time (`as_of`) a page that shows it moves in place; `open(url)` only in a test (the client opens the one EventSource itself). `bound`: the
// liveness bound as the page was drawn with it, until a beat says it; each stream opened is lost after that much
// silence. `seen`: the version of each read the page was drawn from, so the first stream owes nothing it already
// shows. A stream opened again on a return to the tab says it resumes (`resume=1`), so the hub counts it as one that
// came back; the first does not, even with the versions drawn into its page, nor one reopened for other reads. Returns {visible(bool), reads(list), close()}: `reads`
// reopens the stream for other reads, with the versions held.
export function connect({ url, reads, env, visible = true, bound: drawn = null, seen: drawnFrom = {} }) {
  const open = env.open || ((u) => new EventSource(u));
  const seen = { ...drawnFrom };
  const meta = {};
  let source = null, silence = null, bound = drawn, heardAt = null, now = null;
  let heard = false, lost = false, closed = false, opened = false;
  const report = () => env.onState(stateOf({ heard, lost, closed, reads: meta, heardAt, now }));
  const arm = () => {
    if (silence !== null) env.clear(silence);
    silence = bound === null ? null : env.timer(() => { lost = true; report(); }, bound * 1000);
  };
  const frame = (at) => { heard = true; heardAt = now = at; lost = false; closed = false; arm(); report(); };
  const start = (resume) => {
    if (source !== null || !visible) return;
    const query = reads.map((r) => "read=" + encodeURIComponent(r))
      .concat(Object.entries(seen).map(([k, v]) => "seen=" + encodeURIComponent(k + "@" + v)))
      .concat(resume && opened ? ["resume=1"] : []);
    opened = true;
    source = open(url + "?" + query.join("&"));
    arm();  // silence past the bound from now says lost: a stream that never answers too, on a return or a first load
    source.addEventListener("beat", (e) => { const b = JSON.parse(e.data); bound = b.bound; frame(b.at); });
    source.addEventListener("read", (e) => {
      const push = JSON.parse(e.data);
      const held = seen[push.key] === push.version;  // the version the page shows already: nothing to redraw
      seen[push.key] = push.version;
      meta[push.key] = push;
      frame(now);  // a push carries no time of its own: the last beat's stands
      if (!held) env.onPush(push);
    });
    source.addEventListener("still", (e) => {  // read again and unchanged: only its times moved, nothing is redrawn
      const still = JSON.parse(e.data);
      meta[still.key] = { ...(meta[still.key] || { key: still.key, version: still.version }),
                          as_of: still.as_of, stale_at: still.stale_at };
      frame(now);
      if (env.onStill) env.onStill(still);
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
  start(false);
  return {
    visible(shown) { visible = shown; if (shown) start(true); else stop(); },
    reads(next) { reads = next; if (source !== null) { stop(); start(false); } },
    close() { visible = false; stop(); },
  };
}
