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
