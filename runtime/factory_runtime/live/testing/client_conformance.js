// The browser cases every page binding of the live module passes, run by node:
//   node client_conformance.js regions     (bindings/web/regions.js over a stand-in document)
//   node client_conformance.js react       (bindings/web/react.js, with react_stub.js mapped in as `react`)
// EventSource, timers, visibility, fetch and the document are stand-ins the cases drive by hand; nothing waits on a
// clock. Prints one line per case and exits 1 when any fails.
import { register } from "node:module";

const here = new URL(".", import.meta.url);
const web = new URL("../bindings/web/", import.meta.url);
const which = process.argv[2];

// ---- stand-ins -----------------------------------------------------------------------------------------------------

const timers = { now: 0, list: [], next: 1 };
globalThis.setTimeout = (fn, ms) => { const id = timers.next++; timers.list.push({ id, fn, due: timers.now + ms }); return id; };
globalThis.clearTimeout = (id) => { timers.list = timers.list.filter((t) => t.id !== id); };
const advance = (ms) => {
  const end = timers.now + ms;
  for (;;) {
    const due = timers.list.filter((t) => t.due <= end).sort((a, b) => a.due - b.due)[0];
    if (!due) break;
    timers.list = timers.list.filter((t) => t !== due);
    timers.now = due.due;
    due.fn();
  }
  timers.now = end;
};

const sources = [];
class FakeEventSource {
  constructor(url) { this.url = url; this.readyState = 1; this.on = {}; this.closed = false; sources.push(this); }
  addEventListener(name, fn) { (this.on[name] ||= []).push(fn); }
  close() { this.closed = true; this.readyState = 2; }
  emit(name, data) { for (const fn of this.on[name] || []) fn({ data: JSON.stringify(data) }); }
  fail(state) { this.readyState = state; this.onerror && this.onerror(); }
}
globalThis.EventSource = FakeEventSource;
const open = () => sources.filter((s) => !s.closed);
const beat = (at, bound = 60) => open()[0].emit("beat", { bound, every: bound / 2, at });
const push = (key, extra = {}) => open()[0].emit("read", { key, version: key + "-" + (extra.v || 1), value: extra.value ?? null,
  error: extra.error || "", stale: false, as_of: extra.as_of ?? null, stale_at: extra.stale_at ?? null });

class El {
  constructor(tag, attrs = {}, kids = []) {
    this.tag = tag; this.attrs = { ...attrs }; this.kids = []; this.parentElement = null; this.listeners = {};
    this.value = attrs.value || ""; this.defaultValue = attrs.value || ""; this.type = attrs.type || "text";
    this.popped = false; this.open = false; this.scrollTop = 0; this.focused = 0; this.textContent = attrs.text || "";
    this.classes = new Set();
    this.classList = { add: (c) => this.classes.add(c), remove: (c) => this.classes.delete(c), contains: (c) => this.classes.has(c) };
    const el = this;
    this.dataset = new Proxy({}, {
      get: (_, k) => el.attrs["data-" + k], set: (_, k, v) => { el.attrs["data-" + k] = v; return true; },
      has: (_, k) => ("data-" + k) in el.attrs });
    kids.forEach((k) => this.append(k));
  }
  get id() { return this.attrs.id || ""; }
  append(k) { k.parentElement = this; this.kids.push(k); }
  prepend(k) { k.parentElement = this; this.kids.unshift(k); }
  all() { return this.kids.flatMap((k) => [k, ...k.all()]); }
  contains(x) { return x === this || this.all().includes(x); }
  matches(sel) {
    return sel.split(", ").some((s) => ({
      "[data-live]": () => "data-live" in this.attrs, "[data-updated]": () => "data-updated" in this.attrs,
      "[data-scroll]": () => "data-scroll" in this.attrs, ":popover-open": () => this.popped,
      "input": () => this.tag === "input", "textarea": () => this.tag === "textarea", "select": () => this.tag === "select",
      "button": () => this.tag === "button", "details > summary": () => this.tag === "summary" && this.parentElement?.tag === "details",
    }[s] || (() => { throw new Error("the stand-in does not answer " + s); }))());
  }
  querySelectorAll(sel) { return this.all().filter((k) => k.matches(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); }
  click() { for (const fn of this.listeners.click || []) fn(); }
  focus() { this.focused += 1; document.activeElement = this; }
  cloneNode() { const c = new El(this.tag, this.attrs, this.kids.map((k) => k.cloneNode())); c.textContent = this.textContent; return c; }
  // a region's HTML is the name of a fragment the case made (FRAGMENTS), so swapping in a version is exact
  get innerHTML() { return this.attrs["data-fragment"] || ""; }
  set innerHTML(name) { this.attrs["data-fragment"] = name; this.kids = []; (FRAGMENTS[name] || (() => []))().forEach((k) => this.append(k)); }
}
const FRAGMENTS = {
  plain: () => [new El("p")], v2: () => [new El("p")], v3: () => [new El("p")],
  form: () => [new El("input", { value: "kept" })],
};
const region = (id, reads, fragment = "plain") => { const r = new El("div", { id, "data-live": "", "data-reads": reads }); r.innerHTML = fragment; return r; };

const docListeners = {};
const note = new El("p", { "data-updated": "" }, [new El("button")]);
globalThis.document = {
  hidden: false, activeElement: null, body: null,
  querySelectorAll: (sel) => document.body.querySelectorAll(sel),
  getElementById: (id) => id === "live-updated" ? { content: { firstElementChild: note } } : document.body.all().find((k) => k.id === id) || null,
  addEventListener: (name, fn) => { (docListeners[name] ||= []).push(fn); },
  removeEventListener: (name, fn) => { docListeners[name] = (docListeners[name] || []).filter((f) => f !== fn); },
  dispatchEvent: (ev) => { for (const fn of docListeners[ev.type] || []) fn(ev); },
};
const setHidden = (hidden) => { document.hidden = hidden; document.dispatchEvent(new Event("visibilitychange")); };

// the page as the server would draw it next: region id -> fragment name
let served = {};
const fetched = [];
globalThis.location = { href: "http://desk/page", reload: () => { fetched.push("reload"); } };
globalThis.fetch = async (url, opts) => {
  fetched.push(url);
  const page = JSON.stringify(served);
  return { status: 200, text: async () => page, headers: { get: () => "etag-1" } };
};
globalThis.DOMParser = class {
  parseFromString(text) {
    const page = JSON.parse(text);
    return { getElementById: (id) => id in page ? (() => { const r = new El("div", { id, "data-reads": "a" }); r.attrs["data-fragment"] = page[id]; return r; })() : null };
  }
};
const flush = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); };

// ---- the binding under test, behind one shape: mount(reads) -> {state(), values?, part} --------------------------------

const reset = (bodyKids) => {
  sources.length = 0; timers.list = []; timers.now = 0; fetched.length = 0; served = {};
  for (const k of Object.keys(docListeners)) delete docListeners[k];
  document.hidden = false; document.activeElement = null;
  document.body = new El("body", {}, bodyKids);
};

let mount;
if (which === "regions") {
  const { liveRegions } = await import(new URL("regions.js", web));
  mount = (reads) => {
    const parts = reads.map((r, i) => region("live-" + i, r));
    reset(parts);
    let last = null;
    liveRegions({ url: "/live", onState: (s) => { last = s; } });
    return { state: () => last || { state: "connecting", at: null }, parts };
  };
} else if (which === "react") {
  const stub = new URL("react_stub.js", here).href;
  register("data:text/javascript," + encodeURIComponent(
    `export async function resolve(spec, ctx, next) { return spec === "react" ? { url: ${JSON.stringify(stub)}, shortCircuit: true } : next(spec, ctx); }`));
  const { useLive } = await import(new URL("react.js", web));
  const { render } = await import(stub);
  mount = (reads) => {
    const box = new El("div", {}, [new El("input", { value: "" })]);
    reset([box]);
    const part = { current: box };
    const inst = render(() => useLive(reads, { url: "/live", part }));
    return { state: () => inst.out.state, inst, box };
  };
} else {
  console.error("usage: node client_conformance.js regions|react");
  process.exit(2);
}

// ---- the cases ----------------------------------------------------------------------------------------------------

const cases = [];
const it = (name, fn) => cases.push([name, fn]);
const eq = (got, want, what) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) throw new Error(`${what}: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`);
};

it("one stream per page, for every read it shows", async () => {
  mount(["a", "b:7"]);
  eq(sources.length, 1, "streams");
  eq(sources[0].url, "/live?read=a&read=b%3A7", "url");
});

it("connecting until the first beat, then live", async () => {
  const page = mount(["a"]);
  eq(page.state().state, "connecting", "before");
  beat(1000);
  eq(page.state(), { state: "live", at: 1000 }, "after");
});

it("closed while hidden, reopened with the versions seen", async () => {
  mount(["a"]);
  beat(1000);
  push("a", { v: 3 });
  setHidden(true);
  eq([open().length, timers.list.length], [0, 0], "hidden: no stream, no timer");
  setHidden(false);
  eq(open().length, 1, "shown again");
  eq(open()[0].url, "/live?read=a&seen=a%40a-3", "resumes");
});

it("a transient error keeps the word until the bound of silence, then lost", async () => {
  const page = mount(["a"]);
  beat(1000, 60);
  open()[0].fail(0);
  eq(page.state().state, "live", "retrying");
  advance(59_999);
  eq(page.state().state, "live", "inside the bound");
  advance(1);
  eq(page.state(), { state: "lost", at: 1000, closed: false }, "past it");
});

it("a stream the browser will not reopen is lost at once, closed", async () => {
  const page = mount(["a"]);
  beat(1000);
  open()[0].fail(2);
  eq(page.state(), { state: "lost", at: 1000, closed: true }, "closed");
});

it("stale once a beat's time passes a read's stale_at with no new push", async () => {
  const page = mount(["a"]);
  beat(1000);
  push("a", { as_of: 900, stale_at: 1100 });
  eq(page.state().state, "live", "before");
  beat(1100);
  eq(page.state(), { state: "stale", at: 900 }, "after");
});

it("failed for a read whose last try failed; the earliest time, or none", async () => {
  const page = mount(["a", "b", "c"]);
  beat(1000);
  push("a", { as_of: 160, stale_at: 200 });
  push("b", { as_of: 100, stale_at: 200 });
  eq(page.state(), { state: "stale", at: 100 }, "two behind reads");
  push("c", { error: "down" });
  eq(page.state(), { state: "failed", at: null }, "never read");
});

it("holds: focus, an open popover and an edited field hold a part; nothing else does", async () => {
  const { holds } = await import(new URL("client.js", web));
  const field = new El("input", { value: "x" });
  const part = new El("div", {}, [new El("p"), field]);
  eq(holds(part, null), false, "idle");
  eq(holds(part, field), true, "focus");
  field.value = "y";
  eq(holds(part, null), true, "edited");
  field.value = "x";
  part.kids[0].popped = true;
  eq(holds(part, null), true, "popover");
  part.kids[0].popped = false;
  eq(holds(part, new El("p")), false, "focus elsewhere");
});

if (which === "regions") {
  it("a push redraws the page once and swaps the part", async () => {
    const page = mount(["a"]);
    beat(1000);
    served = { "live-0": "v2" };
    push("a");
    await flush();
    eq([fetched.length, page.parts[0].innerHTML], [1, "v2"], "swapped");
  });

  it("a held part gets one note; Show puts in the newest version and takes the focus", async () => {
    const page = mount(["a"]);
    const part = page.parts[0];
    part.innerHTML = "form";
    beat(1000);
    document.activeElement = part.kids[0];
    served = { "live-0": "v2" };
    push("a", { v: 1 });
    await flush();
    served = { "live-0": "v3" };
    push("a", { v: 2 });
    await flush();
    eq([part.innerHTML, part.querySelectorAll("[data-updated]").length, part.classList.contains("updated")],
       ["form", 1, true], "held");
    part.querySelector("[data-updated]").querySelector("button").click();
    eq([part.innerHTML, part.querySelectorAll("[data-updated]").length, document.activeElement === part],
       ["v3", 0, true], "shown");
  });
} else {
  it("a push gives the value", async () => {
    const page = mount(["a"]);
    beat(1000);
    push("a", { value: 5 });
    eq([page.inst.out.values, page.inst.out.updated], [{ a: 5 }, false], "values");
  });

  it("a push while the part is held is kept back and offered", async () => {
    const page = mount(["a"]);
    beat(1000);
    push("a", { value: 1 });
    document.activeElement = page.box.kids[0];
    push("a", { value: 2, v: 2 });
    eq([page.inst.out.values, page.inst.out.updated], [{ a: 1 }, true], "held");
    page.inst.out.show();
    eq([page.inst.out.values, page.inst.out.updated], [{ a: 2 }, false], "shown");
  });
}

let failed = 0;
for (const [name, fn] of cases) {
  try { await fn(); console.log("ok   " + which + ": " + name); }
  catch (e) { failed += 1; console.log("FAIL " + which + ": " + name + "\n     " + (e.stack || e)); }
}
process.exit(failed ? 1 : 0);
