// The server-rendered binding: the page's parts marked `data-live` name their reads (`data-reads`); a push makes the
// page fetch itself once and swap each part's new HTML in, unless the person is using it. `data-reads` is a list of
// `key@version` separated by spaces: each key percent-encoded (a scope may hold a space or an @), and the version the
// part was drawn from, so the stream owes the page nothing it already shows.
import { connect, holds } from "./client.js";

// The note a held part shows when the page gives none of its own: "Updated" and a Show button.
function liveNote() {
  const note = document.createElement("p");
  note.setAttribute("data-updated", "");
  note.setAttribute("role", "status");
  note.textContent = "Updated ";
  const show = document.createElement("button");
  show.type = "button";
  show.textContent = "Show";
  note.append(show);
  return note;
}

// `keep(region)` (optional) saves what the page wants kept across a swap and returns the function that restores it.
// `onState(state)` draws the page's state. `note()` makes the note a held part shows: an element with
// `[data-updated]` holding one button (by default the module's own). `views`: a selector for the controls that only
// change what a part shows (a disclosure by default); focus on one is no use of the part, and the swap puts the focus
// back on the same control, found by `viewKey`. `bound`: the liveness bound the page was drawn with (connect).
// `clock(at)` writes a moment as the page does (seconds since the epoch): a re-read that found nothing new moves each
// `time[data-read]` of its key to the new read time in place, never a redraw.
// Returns the client's link, or null on a page with no live part.
export function liveRegions({ url, keep = () => () => {}, onState, note = liveNote, views = "summary",
                              viewKey = (el) => el.textContent, bound = null, env = {},
                              clock = (at) => new Date(at * 1000).toISOString() }) {
  const regions = () => [...document.querySelectorAll("[data-live]")];
  if (!regions().length) return null;
  const drawn = () => regions().flatMap((r) => (r.dataset.reads || "").split(" ").filter(Boolean)).map((entry) => {
    const at = entry.lastIndexOf("@");
    return at < 0 ? [decodeURIComponent(entry), null] : [decodeURIComponent(entry.slice(0, at)), entry.slice(at + 1)];
  });
  const readsOf = () => [...new Set(drawn().map(([key]) => key))];
  const versions = () => Object.fromEntries(drawn().filter(([, version]) => version));
  let reads = readsOf();
  let busy = false, again = false, tag = null;
  const latest = new WeakMap();  // a held region's newest version: what "Show" puts in
  const swap = (region, next) => {
    const at = document.activeElement;
    const focused = at && at !== region && region.contains(at) && at.matches(views) ? viewKey(at) : null;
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
    if (focused !== null) [...region.querySelectorAll(views)].find((c) => viewKey(c) === focused)?.focus({preventScroll: true});
    region.classList.remove("updated");
    latest.delete(region);
  };
  const hold = (region, next) => {  // the person is using it: keep the newest version and say it was updated
    latest.set(region, next);
    region.classList.add("updated");
    if (region.querySelector("[data-updated]")) return;
    const said = note();
    said.querySelector("button").addEventListener("click", () => {
      swap(region, latest.get(region));
      region.tabIndex = -1;
      region.focus();  // the part itself, never a control in it: it is not held for that (holds)
      document.dispatchEvent(new Event("factory:updated"));
    });
    region.prepend(said);
  };
  const redraw = async () => {  // one page fetch at a time; a push that comes meanwhile asks for one more
    if (busy) { again = true; return; }
    busy = true;
    try {
      do {
        again = false;
        let res;
        try {
          res = await fetch(location.href, {credentials: "same-origin", headers: tag ? {"If-None-Match": tag} : {}});
        } catch { continue; }  // the Desk did not answer: nothing is swapped, the next push asks again
        if (res.status !== 200) continue;  // unchanged (304) or refused: nothing is swapped, the tag stays
        const fresh = new DOMParser().parseFromString(await res.text(), "text/html");
        let all = true;
        for (const region of regions()) {
          const next = fresh.getElementById(region.id);
          if (!next && "reload" in region.dataset) { location.reload(); return; }  // a page whose first read came back
          if (!next) continue;
          if (holds(region, document.activeElement, views)) { hold(region, next); all = false; continue; }
          swap(region, next);
        }
        tag = all ? res.headers.get("ETag") : null;
        const now = readsOf();  // a swap may name reads the stream does not carry yet (a project added)
        if ([...now].sort().join(" ") !== [...reads].sort().join(" ")) { reads = now; link.reads(now); }
        document.dispatchEvent(new Event("factory:updated"));
      } while (again);
    } finally { busy = false; }
  };
  const retime = (still) => {  // read again, unchanged: the moment a part says it was read moves on, in place
    if (still.as_of === null || still.as_of === undefined) return;
    const iso = new Date(still.as_of * 1000).toISOString().replace(/\.\d{3}Z$/, "+00:00");
    for (const region of regions()) {
      for (const t of region.querySelectorAll("time[data-read]")) {
        if (t.dataset.read !== still.key) continue;
        t.setAttribute("datetime", iso);
        t.textContent = clock(still.as_of);
      }
    }
  };
  const link = connect({
    url, reads, bound, seen: versions(), visible: !document.hidden,
    env: {timer: (f, ms) => setTimeout(f, ms), clear: (h) => clearTimeout(h), onState, onPush: () => { redraw(); },
          onStill: retime, ...env},
  });
  document.addEventListener("visibilitychange", () => link.visible(!document.hidden));
  return link;
}
