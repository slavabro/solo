"""The pages' scripts run by node over the components' own HTML: the list's search and menus (`ui.JS`) and the Desk's
live parts (the script assets.py assembles: `ui.JS`, the live module's client and regions binding as the runtime ships
them, and the Desk's live block, cut from the text of engine/engine/desk/pages.py: this suite has no engine
dependencies). The document is a stand-in that answers only the selectors the scripts use and throws on any other, so a
script that starts to read something else says so here."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
from isolation import need_node  # noqa: E402
sys.path.insert(0, str(ROOT / "plugins" / "factory"))
sys.path.insert(0, str(ROOT / "runtime"))  # the live module's bindings: standard library only

from factory_runtime.live.bindings import web  # noqa: E402
from skillcheck import config as skillcheck_config  # noqa: E402
from sfactory import flow  # noqa: E402
from sfactory.ui import fmt, html as ui  # noqa: E402
from sfactory.ui.listview import ONE_LIST, Band, Choice, Facet, Grouping, Sort, Spec, State  # noqa: E402

VOID = {"input", "br", "hr", "img", "meta", "link"}

DOM = r"""
const fs = require("fs");
const has = (name) => (el) => name in el.attrs;
const cls = (el, c) => (el.attrs.class || "").split(/\s+/).includes(c);
const inside = (el, test) => { for (let p = el.parentElement; p; p = p.parentElement) if (test(p)) return true; return false; };
const MATCH = {
  "[data-row]": has("data-row"), "[data-why]": has("data-why"), "[data-list]": has("data-list"),
  "[data-group]": has("data-group"), "[data-nomatch]": has("data-nomatch"), "[data-found]": has("data-found"),
  "[data-live]": has("data-live"), "[data-close]": has("data-close"), "[data-images]": has("data-images"),
  "summary": (el) => el.tag === "summary",
  "[data-scroll]": has("data-scroll"), "[data-updated]": has("data-updated"), "[data-reload]": has("data-reload"),
  "time[data-clock]": (el) => el.tag === "time" && "data-clock" in el.attrs,
  "time[data-live-at]": (el) => el.tag === "time" && "data-live-at" in el.attrs,
  "[data-turns]": has("data-turns"),
  ".live-state > [data-state]": (el) => "data-state" in el.attrs && cls(el.parentElement || {attrs: {}}, "live-state"),
  ".live-state": (el) => cls(el, "live-state"), ".row-panel": (el) => cls(el, "row-panel"), ".toolbar": (el) => cls(el, "toolbar"),
  ":popover-open": (el) => el.popped, "input[data-keep]": (el) => el.tag === "input" && "data-keep" in el.attrs,
  "input:checked": (el) => el.tag === "input" && el.checked,
  "input[data-band]": (el) => el.tag === "input" && "data-band" in el.attrs,
  "input.filter[data-filter]": (el) => el.tag === "input" && cls(el, "filter") && "data-filter" in el.attrs,
  "details.menu[open]": (el) => el.tag === "details" && cls(el, "menu") && el.open,
  "details > summary": (el) => el.tag === "summary" && el.parentElement?.tag === "details",
  "details.projects:not([open]) ul": (el) => el.tag === "ul" && inside(el, (p) => p.tag === "details" && cls(p, "projects") && !p.open),
  "table.t td:not(.num):not(.title)": (el) => el.tag === "td" && !cls(el, "num") && !cls(el, "title") && inside(el, (p) => p.tag === "table" && cls(p, "t")),
  "a": (el) => el.tag === "a", "details": (el) => el.tag === "details", "form": (el) => el.tag === "form",
  "button": (el) => el.tag === "button", "input": (el) => el.tag === "input", "select": (el) => el.tag === "select",
  "textarea": (el) => el.tag === "textarea", ".menu": (el) => cls(el, "menu"),
  ".drawer.is-open": (el) => cls(el, "drawer") && cls(el, "is-open"),
  ".drawer.is-open [data-close]": (el) => "data-close" in el.attrs && inside(el, (p) => cls(p, "drawer") && cls(p, "is-open")),
};
const matcher = (s) => {
  if (MATCH[s]) return MATCH[s];
  if (s.includes(", ")) { const any = s.split(", ").map(matcher); return (el) => any.some((test) => test(el)); }
  const facet = /^\[data-facet=([\w-]+)\] li$/.exec(s);
  if (facet) return (el) => el.tag === "li" && inside(el, (p) => p.attrs["data-facet"] === facet[1]);
  const link = /^a\[href="(#[\w-]+)"\]$/.exec(s);
  if (link) return (el) => el.tag === "a" && el.attrs.href === link[1];
  throw new Error("the stand-in document does not answer: " + s);
};
class Element {
  constructor(node, parent) {
    this.tag = node.tag; this.attrs = {...node.attrs}; this.parentElement = parent;
    this.value = this.attrs.value || "";
    this.checked = "checked" in this.attrs; this.clicked = 0;
    this.nodes = (node.nodes || []).map((n) => (typeof n === "string" ? n : make(n, this)));
    const el = this;
    this.dataset = new Proxy({}, {
      get: (_, k) => el.attrs["data-" + k], set: (_, k, v) => { el.attrs["data-" + k] = v; return true; }});
  }
  get id() { return this.attrs.id || ""; }
  get title() { return this.attrs.title || ""; }
  set title(t) { this.attrs.title = t; }
  get tabIndex() { return "tabindex" in this.attrs ? Number(this.attrs.tabindex) : -1; }
  set tabIndex(n) { this.attrs.tabindex = String(n); }
  get scrollWidth() { return Number(this.attrs["data-text-width"] || 0); }  // the text's width, set by the scenario's page
  get clientWidth() { return Number(this.attrs["data-box-width"] || 0); }  // the room the column gives it
  setAttribute(k, v) { this.attrs[k] = v; }
  removeAttribute(k) { delete this.attrs[k]; }
  get hidden() { return "hidden" in this.attrs; }
  set hidden(on) { this.toggleAttribute("hidden", on); }
  get open() { return "open" in this.attrs; }
  set open(on) { this.toggleAttribute("open", on); }
  get textContent() { return this.nodes.map((n) => (typeof n === "string" ? n : n.textContent)).join(""); }
  set textContent(t) { this.nodes = t ? [t] : []; }
  get innerHTML() { return this.nodes; }
  set innerHTML(nodes) { this.nodes = nodes.map((n) => (typeof n === "string" ? n : make(n, this))); }
  hasAttribute(k) { return k in this.attrs; }
  toggleAttribute(k, on) { if (on) this.attrs[k] = ""; else delete this.attrs[k]; }
  get form() { for (let p = this.parentElement; p; p = p.parentElement) if (p.tag === "form") return p; return null; }
  closest(s) { for (let p = this; p; p = p.parentElement) if (matcher(s)(p)) return p; return null; }
  matches(s) { return matcher(s)(this); }
  all() { return this.nodes.flatMap((n) => (typeof n === "string" ? [] : [n, ...n.all()])); }
  querySelectorAll(s) { return this.all().filter(matcher(s)); }
  querySelector(s) { return this.querySelectorAll(s)[0] || null; }
  getElementById(id) { return this.all().find((el) => el.id === id) || null; }
  contains(other) { for (let p = other; p; p = p.parentElement) if (p === this) return true; return false; }
  focus() { document.activeElement = this; }
  click() { this.clicked += 1; (this.heard?.click || []).forEach((f) => f({type: "click"})); }
  addEventListener(kind, f) { ((this.heard ||= {})[kind] ||= []).push(f); }
  get classList() {
    const el = this, list = () => (el.attrs.class || "").split(/\s+/).filter(Boolean);
    return {contains: (c) => list().includes(c), add: (c) => { if (!list().includes(c)) el.attrs.class = [...list(), c].join(" "); },
            remove: (c) => { el.attrs.class = list().filter((x) => x !== c).join(" "); }};
  }
  get type() { return this.attrs.type || "text"; }
  get defaultValue() { return this.attrs.value || ""; }
  get dateTime() { return this.attrs.datetime || ""; }
  get firstElementChild() { return this.nodes.find((n) => typeof n !== "string") || null; }
  get content() { return this; }  // a <template>'s: its own children, never drawn
  cloneNode() { return make(this, null); }
  prepend(node) { node.parentElement = this; this.nodes.unshift(node); }
}
class HTMLInputElement extends Element {}
const make = (node, parent) => new (node.tag === "input" ? HTMLInputElement : Element)(node, parent);
const given = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const heard = {};
const document = make(given.tree, null);
Object.assign(document, {activeElement: null, hidden: false, documentElement: {dataset: {zone: given.zone}},
  addEventListener: (kind, f) => { (heard[kind] ||= []).push(f); },
  dispatchEvent: (ev) => { (heard[ev.type] || []).forEach((f) => f(ev)); }});
const window = {addEventListener: (kind, f) => { (heard[kind] ||= []).push(f); }};
const location = {hash: "", href: "http://desk/flows", reloaded: 0, reload() { this.reloaded += 1; }};
const fire = (type, more) => document.dispatchEvent({type, preventDefault() {}, ...more});
const out = {};
(async () => {
  %s
  console.log(JSON.stringify(out));
})().catch((err) => { console.error(err); process.exit(1); });
"""


class Tree(HTMLParser):
    """HTML as nested {tag, attrs, nodes}: what the stand-in document is built from."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.root: dict[str, Any] = {"tag": "body", "attrs": {}, "nodes": []}
        self._open = [self.root]
        self.feed(html)
        if len(self._open) != 1:
            raise ValueError(f"left open: {[n['tag'] for n in self._open[1:]]}")

    def handle_starttag(self, tag, attrs):
        node = {"tag": tag, "attrs": {k: v or "" for k, v in attrs}, "nodes": []}
        self._open[-1]["nodes"].append(node)
        if tag not in VOID:
            self._open.append(node)

    def handle_startendtag(self, tag, attrs):
        self._open[-1]["nodes"].append({"tag": tag, "attrs": {k: v or "" for k, v in attrs}, "nodes": []})

    def handle_endtag(self, tag):
        if self._open[-1]["tag"] != tag:
            raise ValueError(f"</{tag}> closes <{self._open[-1]['tag']}>")
        self._open.pop()

    def handle_data(self, data):
        self._open[-1]["nodes"].append(data)


def run(html: str, script: str, scenario: str, **given: Any) -> dict[str, Any]:
    """The script loaded over `html`, then the scenario (JS, which fills `out`); `given`: more JSON for it."""
    need_node()
    with tempfile.TemporaryDirectory() as tmp:
        code, data = Path(tmp) / "run.js", Path(tmp) / "given.json"
        code.write_text(DOM.replace("%s", script + "\n" + scenario))
        data.write_text(json.dumps({"tree": Tree(html).root, **given}))
        done = subprocess.run(["node", str(code), "", str(data)], capture_output=True, text=True, timeout=60,
                              env={**os.environ, "TZ": "UTC"})  # the browser's zone, as the test reads its times
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


ITEMS = [("Upgrade", "ops", "web-app"), ("Deliver", "build", "api"), ("Review", "build", "web-app")]
SPEC = Spec("/flows", name=lambda x: x[0],
            facets=(Facet("team", "Team", [Choice("ops", "Operations"), Choice("build", "Building")], lambda x: (x[1],)),),
            groupings=(Grouping("team", "Team", lambda x: Band(0, x[1], x[1])), ONE_LIST), sorts=(Sort("name", "Name"),),
            words=lambda x: (x[2],))


def page(view: str, group: str = "team", **args: str) -> str:
    """A toolbar and its list, each item found by its project too, which it does not show."""
    state = State.read(SPEC, {"group": group, **args})
    bands = state.arranged(ITEMS)
    made = (ui.list_table(state, bands, [ui.ListCol("Flow", lambda x: f'<a href="/f">{x[0]}</a>')], "flow",
                          actions=lambda x: ['<a href="/s">Stop it</a>'])
            if view == "table" else
            ui.list_cards(state, bands, lambda xs: ui.flow_cards([ui.FlowCard("/f", x[0], x[0].lower(), ["agent"], [], [x[2]])
                                                                  for x in xs]), "flow"))
    return ui.toolbar(state, ITEMS, "flow", "Search flows") + made


SEARCH = r"""
  const box = document.querySelectorAll("input.filter[data-filter]").find((b) => b.hasAttribute("data-list-search"));
  const look = (words) => {
    box.value = words;
    fire("input", {target: box});
    const rows = document.querySelectorAll("[data-row]");
    return {rows: rows.length, shown: rows.filter((r) => !r.hidden).map((r) => r.querySelector("[data-why]").textContent),
      names: rows.filter((r) => !r.hidden).map((r) => r.textContent),
      groups: document.querySelectorAll("[data-group]").map((g) => g.hidden),
      none: document.querySelector("[data-nomatch]").hidden, said: document.querySelector("[data-found]").textContent,
      searching: document.querySelector("[data-list]").hasAttribute("data-searching")};
  };
  out.box = box.hidden;
  out.name = look("deliver"); out.unseen = look("WEB-app review"); out.project = look("web-app");
  out.nothing = look("nowhere"); out.cleared = look("");
  box.value = "deliver"; fire("factory:updated"); // the list was read again under a typed search
  out.again = document.querySelectorAll("[data-row]").filter((r) => !r.hidden).length;
"""


class ListScriptTest(unittest.TestCase):
    def test_the_search_finds_what_the_components_draw(self):
        """Test 24."""
        for view in ("table", "cards"):
            for group in ("team", "none"):
                with self.subTest(view=view, group=group):
                    got = run(page(view, group), ui.JS, SEARCH)
                    grouped = group == "team"
                    self.assertFalse(got["box"])  # the script shows the box it makes work
                    self.assertEqual(got["name"]["rows"], len(ITEMS))  # one element an item, never a band
                    self.assertEqual(got["name"]["shown"], [""])  # its own name: no reason to give
                    self.assertIn("Deliver", got["name"]["names"][0])
                    self.assertEqual(got["name"]["said"], "1 matches the search")
                    self.assertTrue(got["name"]["searching"])
                    self.assertEqual(got["name"]["groups"], [False, True] if grouped else [])  # build, then ops: empty
                    self.assertEqual(got["unseen"]["shown"], ["matches web-app"])  # found by a word it does not show
                    self.assertEqual(got["project"]["shown"], ["matches web-app"] * 2)
                    self.assertEqual(got["project"]["said"], "2 match the search")
                    self.assertTrue(got["project"]["none"])
                    self.assertEqual((got["nothing"]["shown"], got["nothing"]["none"]), ([], False))
                    self.assertEqual(got["nothing"]["said"], "0 match the search")
                    self.assertEqual((len(got["cleared"]["shown"]), got["cleared"]["said"], got["cleared"]["searching"]),
                                     (len(ITEMS), "", False))
                    self.assertEqual(got["cleared"]["groups"], [False, False] if grouped else [])
                    self.assertEqual(got["again"], 1)
        hiding = re.findall(r"[^{}]*input:not\(:checked\)\)>[^{}]*\{display:none\}", ui.TOOLBAR_CSS)
        self.assertEqual(len(hiding), 1)
        for selector in hiding[0].split("{")[0].split(",\n"):
            self.assertTrue(selector.strip().startswith("[data-list]:not([data-searching]) "), selector)
        self.assertIn("tbody:has(>.band", hiding[0])  # rows and cards alike
        self.assertIn(".band-cards:has(>.band", hiding[0])

    def test_a_page_of_a_longer_list_says_so_and_one_opened_by_a_search_says_why(self):
        """Test 9."""
        got = run(page("table", q="web-app"), ui.JS, r"""
  const rows = document.querySelectorAll("[data-row]"), said = () => document.querySelector("[data-found]").textContent;
  out.loaded = [rows.map((r) => r.querySelector("[data-why]").textContent), said()];
  const box = document.querySelectorAll("input.filter[data-filter]")[0];
  box.value = "stop"; fire("input", {target: box});
  out.action = rows.filter((r) => !r.hidden).length;
""")
        self.assertEqual(got["loaded"], [["matches web-app"] * 2, "2 match the search on this page. Enter searches all"])
        self.assertEqual(got["action"], 0)  # what a row's menu says is not what the row is

    def test_esc_and_a_click_outside_close_a_menu(self):
        """Test 24a."""
        got = run(page("table") + ui.panel("d", "k", "Step", "<p>b</p>", opened=True), ui.JS, r"""
  const menu = document.all().find((el) => el.tag === "details" && cls(el, "menu"));
  const button = menu.querySelector("summary"), close = document.querySelector("[data-close]");
  const esc = () => fire("keydown", {key: "Escape", target: document});
  menu.open = true; esc();
  out.esc = [menu.open, document.activeElement === button, close.clicked];
  esc();
  out.panel = close.clicked;
  menu.open = true; fire("click", {target: button});
  out.inside = menu.open;
  fire("click", {target: document.querySelector("[data-row]")});
  out.outside = menu.open;
""")
        self.assertEqual(got, {"esc": [False, True, 0], "panel": 1, "inside": True, "outside": False})


class CellScriptTest(unittest.TestCase):
    def test_a_cut_cell_says_all_its_text_and_takes_focus_and_a_cell_that_fits_or_holds_controls_does_not(self):
        wide = 'data-text-width="400" data-box-width="100"'
        fits = 'data-text-width="50" data-box-width="100"'
        html = (f'<table class="t"><tbody><tr><td {wide}>a   long\n reason</td><td {fits}>short</td>'
                f'<td {wide}><a href="/x">a linked reason</a></td><td {wide}><button>Stop it, all of it</button></td>'
                f'<td {wide}><details class="menu"><summary>m</summary>x</details></td>'
                f'<td class="num" {wide}>12345678</td></tr></tbody></table>')
        got = run(html, ui.JS, r"""
  const cells = document.querySelectorAll("table.t td:not(.num):not(.title)");
  const read = () => cells.map((td) => [td.title, td.tabIndex, td.hasAttribute("data-cut")]);
  out.first = read();
  cells[1].attrs["data-text-width"] = "500";  // the page was narrowed: the short one no longer fits
  cells[0].attrs["data-text-width"] = "50";   // and the long one now does
  fire("resize"); out.narrowed = read();
  const [long] = cells;
  cells[0].attrs["data-text-width"] = "900"; fire("resize");
  long.focus(); cells[0].attrs["data-text-width"] = "50"; fire("factory:updated");  // being read: left as it was
  out.focused = read()[0];
  document.activeElement = null; fire("resize");
  out.left = read()[0];
""")
        self.assertEqual(got["first"], [["a long reason", 0, True], ["", -1, False], ["a linked reason", -1, True],
                                        ["", -1, False], ["", -1, False]])  # a link is already focusable
        self.assertEqual(got["narrowed"][:2], [["", -1, False], ["short", 0, True]])
        self.assertEqual(got["narrowed"][2:], [["a linked reason", -1, True], ["", -1, False], ["", -1, False]])
        self.assertEqual(got["focused"], ["a long reason", 0, True])  # the cell in focus keeps title, state and focus
        self.assertEqual(got["left"], ["", -1, False])  # and is measured again once the reader leaves it

    def test_the_cut_never_touches_what_the_one_list_of_controls_holds(self):
        for control in ui.UNCUT.split(", "):
            self.assertIn(control, ui.CUT_CELL)  # the style's exclusion is that list
            self.assertIn(control, ui.JS)


def live_block() -> str:
    """The Desk's live block, from the text of the module that serves it."""
    desk = (ROOT / "engine" / "engine" / "desk" / "pages.py").read_text()
    found = re.search(r"^// live regions \(ui\.live\).*?^\}\)\(\);$", desk, re.S | re.M)
    if not found:
        raise AssertionError("engine/engine/desk/pages.py has no live-regions block")
    return found.group()


def assembled() -> str:
    """The Desk's one script as assets.py puts it together (its backlog part apart: it draws no live part)."""
    return str(ui.JS) + web.script(web.REGIONS) + live_block()


STUBS = r"""
  const RealDate = globalThis.Date;  // "today" is the scenario's (given.today), never the machine's
  class Date extends RealDate {
    constructor(...a) { if (a.length) super(...a); else super(given.today === undefined ? RealDate.now() : given.today * 1000); }
  }
  const timers = [], asked = [], answers = [], sources = [];
  let updates = 0;
  const setTimeout = (f, ms) => { const t = {f, ms, live: true}; timers.push(t); return t; };
  const clearTimeout = (t) => { if (t) t.live = false; };
  const fetch = async (url, opts) => {
    asked.push(opts.headers["If-None-Match"] || "");
    const a = answers.shift();
    if (!a) throw new Error("offline");
    return {status: a.status, ok: a.status === 200, headers: {get: () => a.tag}, text: async () => a.tree};
  };
  class DOMParser { parseFromString(tree) { return make(tree, null); } }
  class Event { constructor(type) { this.type = type; } preventDefault() {} }
  class EventSource {
    constructor(url) { this.url = url; this.readyState = 1; this.heard = {}; sources.push(this); }
    addEventListener(kind, f) { (this.heard[kind] ||= []).push(f); }
    close() { this.readyState = 2; }
    emit(kind, data) { (this.heard[kind] || []).forEach((f) => f({data: JSON.stringify(data)})); }
  }
  document.addEventListener("factory:updated", () => { updates += 1; });
  const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); };
  const page = (tree, tag) => ({status: 200, tag, tree});
  const push = async (version, more) => {
    sources[0].emit("read", {key: "costs", version, error: "", stale: false, as_of: given.at, stale_at: null, ...more});
    await settle();
  };
  const word = () => document.querySelectorAll(".live-state > [data-state]").find((e) => !e.hidden)
    .textContent.replace(/\s+/g, " ").trim();
"""
AT = datetime(2026, 11, 20, 14, 3, tzinfo=timezone.utc).timestamp()  # a read: 20 Nov 14:03 UTC
TODAY = AT + 3600  # the scenario's now, 15:03 the same day: the browser's `Date` and fmt.clock's `now` both take it


class LiveScriptTest(unittest.TestCase):
    def test_the_assembled_script_opens_one_stream_and_sets_no_timer_of_its_own(self):
        """Test 24: the module's client opens the page's one stream; no page code polls."""
        script = assembled()
        self.assertEqual(script.count("new EventSource"), 1)
        client = web.source("client.js")
        connect = client[client.index("export function connect"):]
        self.assertIn("new EventSource", connect)  # the one: in the client's connect
        self.assertNotIn("setInterval", script)
        timer = next(re.compile(b.pattern) for b in skillcheck_config.load(ROOT).banned  # this repo's page rule
                     if b.message.startswith("a page polls on its own timer"))
        self.assertEqual([line for line in script.splitlines() if timer.search(line)], [])
        inlined = web.script(web.REGIONS)
        self.assertFalse(re.search(r"^(export|import) ", inlined, re.M))
        shipped = [line.removeprefix("export ") for name in web.REGIONS for line in web.source(name).splitlines()
                   if not line.startswith("import ")]
        self.assertEqual(inlined.splitlines(), shipped)  # otherwise the files as the runtime ships them

    def desk(self, age: str, names: tuple[str, ...] = ("A", "B", "C")) -> str:
        """A page with two live parts drawing the `costs` read, the top bar's state and the held part's note."""
        items = [(n, "ops", "web-app") for n in names]
        state = State.read(SPEC, {"group": "none"})
        listed = ui.list_table(state, state.arranged(items), [ui.ListCol("Flow", lambda x: f'<a href="/f">{x[0]} {age}</a>')],
                               "flow", select=lambda x: x[0], bulk=ui.Bulk("/confirm", {}, (("Stop", "stop", "danger"),)),
                               actions=lambda x: ['<a href="/s">Stop</a>'])
        return (f'<div class="top-right">{ui.live_state()}</div>' + ui.updated_note()
                + ui.live("as-of", ["costs"], f"<p>{age}</p><p>Read at {ui.clock(AT)}</p>"
                          "<details open><summary>How</summary>x</details>")
                + ui.live("list", ["costs", "costs"], listed))

    def test_a_push_redraws_the_page_once_and_a_part_in_use_is_held_with_its_note(self):
        """Test 24: a beat, then pushes; the state word and its time; a held part; ticks and folds kept by their row."""
        got = run(self.desk("old"), STUBS + assembled(), r"""
  const text = (id) => document.getElementById(id).textContent.replace(/\s+/g, " ");
  const kept = () => Object.fromEntries(document.querySelectorAll("input[data-keep]").map((b) => [b.dataset.keep, b.checked]));
  out.opened = sources.map((s) => s.url);
  out.connecting = word();
  sources[0].emit("beat", {bound: 60, every: 30, at: given.at + 30});
  out.live = word();
  out.timers = timers.filter((t) => t.live).map((t) => t.ms);
  document.querySelector("details > summary").parentElement.open = false;  // drawn open; the reader closed it
  document.querySelectorAll("input[data-keep]").find((b) => b.dataset.keep === "pick:A").checked = true;
  answers.push(page(given.next, "t1"));
  await push("v1", {stale: true});
  out.pushed = {fetched: asked.length, asOf: text("live-as-of").includes("new"), updates, word: word(),
    open: document.querySelector("details > summary").parentElement.open, kept: kept(),
    clock: document.querySelector("time[data-clock]").textContent};
  document.getElementById("live-list").querySelector("a").focus();
  answers.push(page(given.last, "t2"));
  await push("v2");
  const list = document.getElementById("live-list");
  out.held = {fetched: asked.length, asOf: text("live-as-of").includes("newer"), list: text("live-list").includes("newer"),
    notes: list.querySelectorAll("[data-updated]").length, asked: asked.at(-1), word: word()};
  answers.push(page(given.last, "t3"));
  await push("v3");
  out.twice = list.querySelectorAll("[data-updated]").length;
  list.querySelector("[data-updated]").querySelector("button").click();
  out.shown = {list: text("live-list").includes("newer"), notes: list.querySelectorAll("[data-updated]").length,
    focus: document.activeElement === list};
  out.timers_after = timers.filter((t) => t.live).length;
""", next=Tree(self.desk("new", ("D", "A", "C"))).root, last=Tree(self.desk("newer", ("D", "A", "C"))).root, at=AT,
                  today=TODAY)
        self.assertEqual(got["opened"], ["/live?read=costs"])  # one stream for the page's reads, each named once
        self.assertEqual((got["connecting"], got["live"]), ("Connecting…", "Live"))
        self.assertEqual(got["timers"], [60_000])  # one: the silence past the beat's bound
        said = fmt.clock(AT, now=TODAY, tz=timezone.utc)
        self.assertEqual(said, "14:03")  # read today: the time alone
        self.assertEqual(got["pushed"], {"fetched": 1, "asOf": True, "updates": 1, "word": f"Stale · as of {said}",
                                         "open": False, "kept": {"pick:A": True, "pick:C": False, "pick:D": False},
                                         "clock": said})  # clockText writes fmt.clock's text
        self.assertEqual(got["held"], {"fetched": 2, "asOf": True, "list": False, "notes": 1, "asked": "t1",
                                       "word": "Live"})  # held: the next look is not taken as read
        self.assertEqual(got["twice"], 1)  # one note however many pushes come while it is held
        self.assertEqual(got["shown"], {"list": True, "notes": 0, "focus": True})
        self.assertEqual(got["timers_after"], 1)


class LateWordTest(unittest.TestCase):
    """A wait's word before the moment it turns late, as engine/engine/desk/pages.py `late_html` draws it: the browser
    says "due" until the moment and "late since" from it, switched by one timer set for that moment, so a page left
    open never says late before a wait is, nor due after; the words are `flow.late_word`'s, given by the page."""

    @staticmethod
    def word(at: float, drawn: str) -> str:
        return (f'<span data-turns="{fmt.iso(at)}" data-due="{flow.DUE}" data-late="{flow.LATE_SINCE}">{drawn}</span> '
                f'{ui.clock(at)}')

    def test_the_word_turns_at_its_moment_by_one_timer_and_a_redraw_sets_it_again(self):
        soon, gone = TODAY + 600, TODAY - 600  # due in ten minutes; late ten minutes ago
        page = f'<p id="soon">{self.word(soon, "late since")}</p><p id="gone">{self.word(gone, "due")}</p>'
        got = run(page, STUBS + assembled(), r"""
  const said = (id) => document.getElementById(id).querySelector("[data-turns]").textContent;
  out.drawn = [said("soon"), said("gone")];  // the server's word as of its draw is set again as of now
  out.timers = timers.filter((t) => t.live).map((t) => t.ms);
  given.today += 601;  // the moment passes, and the one timer comes
  timers.filter((t) => t.live).forEach((t) => { t.live = false; t.f(); });
  out.turned = [said("soon"), said("gone")];
  out.after = timers.filter((t) => t.live).length;  // no moment left to come: no timer
  fire("factory:updated");
  out.redrawn = [said("soon"), said("gone"), timers.filter((t) => t.live).length];
""", today=TODAY)
        self.assertEqual(got["drawn"], [flow.DUE, flow.LATE_SINCE])
        self.assertEqual(got["timers"], [600_000 + 1])  # one, for the moment to come, never a poll
        self.assertEqual(got["turned"], [flow.LATE_SINCE, flow.LATE_SINCE])
        self.assertEqual((got["after"], got["redrawn"]), (0, [flow.LATE_SINCE, flow.LATE_SINCE, 0]))


class ClockTest(unittest.TestCase):
    """A time of day, the one form on the server (fmt.clock) and in the browser (`clockText`): the date before it only
    when it is not today. Zone and today are given, never the machine's."""

    UTC = timezone.utc
    TIMES = {"same day": AT, "a minute before midnight, the day before": AT - (14 * 3600 + 4 * 60),
             "midnight, its own day": AT - (14 * 3600 + 3 * 60)}

    def test_today_is_the_time_alone_and_any_other_day_says_its_date(self):
        said = {what: fmt.clock(at, now=TODAY, tz=self.UTC) for what, at in self.TIMES.items()}
        self.assertEqual(said, {"same day": "14:03", "a minute before midnight, the day before": "Thu 19 Nov 23:59",
                                "midnight, its own day": "00:00"})
        plus_two = timezone(timedelta(hours=2))  # the same instant in another zone: 16:03 there
        self.assertEqual(fmt.clock(AT, now=TODAY, tz=plus_two), "16:03")

    def test_the_browser_writes_what_the_server_writes_in_the_zone_the_page_names(self):
        """The browser runs in UTC (`run`); the page names the engine's zone, five hours behind in November, where
        14:03 UTC is 09:03 and UTC's midnight is 19:00 the day before: the browser's own zone never decides."""
        zone = ZoneInfo("America/New_York")
        token = ui.ZONE.set(zone)
        self.addCleanup(ui.ZONE.reset, token)
        page = "".join(f'<p id="t{i}">{ui.clock(at)}</p>' for i, at in enumerate(self.TIMES.values()))
        server = [fmt.clock(at, tz=zone) for at in self.TIMES.values()]  # its own today: the page's fallback text
        self.assertEqual([re.sub(r"<[^>]+>", "", p) for p in re.findall(r"<p[^>]*>(.*?)</p>", page)], server)
        got = run(page, STUBS + assembled(), r"""
  out.said = [0, 1, 2].map((i) => document.getElementById("t" + i).textContent);
""", today=TODAY, zone=ui.zone_name())
        self.assertEqual(got["said"], [fmt.clock(at, now=TODAY, tz=zone) for at in self.TIMES.values()])
        self.assertEqual((got["said"][0], got["said"][2]), ("09:03", "Thu 19 Nov 19:00"))


if __name__ == "__main__":
    unittest.main()
