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
