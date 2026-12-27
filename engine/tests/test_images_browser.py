"""The new-task page's images (#754) in a real browser, end-to-end: the Desk serves `/backlog/new` and a Chrome-family
browser (the look step's own launch, sfactory/look/providers) adds images to it by the "+", a drop on the words box and
a paste into it; each shows a thumbnail the Desk's policy lets load, its name and Remove; Remove takes it away; one too
large, or of another type, is refused in words marked apart from the notes, and a pass of several files says each one
it refused; a file dropped elsewhere never replaces the page; submit over the room is stopped, and one within it sends
the value. Skipped where
there is no browser or inside an agent's box, as tests/test_look_browser.py's RealBrowserTest; CI always runs it."""

from __future__ import annotations

import base64
import json
import os
import unittest
from typing import Any
from unittest import mock

from engine.factory import hostos, install
from engine.settings import EngineSettings
from tests import IN_A_RUN
from tests.test_backlog_engine import PROJECT, make_backlog_repo
from tests.test_desk import Isolated, Served

BROWSER = hostos.find_browser()
IN_CI = bool(os.environ.get("CI"))
# a whole 1×1 PNG, so a thumbnail decodes to a real width
DOT = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
# What the tests run in the page: a File made from bytes, a DataTransfer holding it, and a wait on the part's own
# changes (a row added, a word said), resolved by a MutationObserver, never a timer.
HELPERS = """
window.part = document.querySelector("[data-images]");
window.box = part.closest("form").querySelector("textarea");
window.file = (name, b64, size, type) => {
  const head = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  const bytes = new Uint8Array(Math.max(size || 0, head.length));
  bytes.set(head);
  return new File([bytes], name, {type: type || "image/png"});
};
window.carrying = (...fs) => { const dt = new DataTransfer(); fs.forEach((f) => dt.items.add(f)); return dt; };
window.until = (ok) => new Promise((done) => {
  if (ok()) return done(true);
  new MutationObserver((_, seen) => { if (ok()) { seen.disconnect(); done(true); } })
    .observe(part, {subtree: true, childList: true, characterData: true, attributes: true});
});
window.rows = () => [...part.querySelectorAll(".images-list .images-row")];
window.said = () => part.querySelector("[data-images-say]").textContent;
window.refused = () => part.querySelector("[data-images-say]").classList.contains("refused");
window.held = () => part.querySelector('input[type="hidden"]').value;
window.sent = null;
document.addEventListener("submit", (ev) => { ev.preventDefault(); window.sent = Object.fromEntries(new FormData(ev.target)); });
true
"""


@unittest.skipIf(not IN_CI and (BROWSER is None or IN_A_RUN),
                 "needs a Chrome-family browser outside an agent's box (CI always runs it)")
class ImagesInARealBrowser(unittest.TestCase, Isolated, Served):
    def setUp(self):
        self.assertIsNotNone(BROWSER, "CI needs a Chrome-family browser for the new-task page's real test")
        base = self.isolate(self).resolve()
        env = mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(base / "state"),
                                           "FACTORY_RUNS_DB": str(base / "runs.db"),
                                           "FACTORY_TASKS_DB": str(base / "tasks.db")})
        env.start()
        self.addCleanup(env.stop)
        repo = make_backlog_repo(base)
        # no Temporal here: the page only plans, and nothing is sent (the test takes the submit)
        self.serve(self, EngineSettings(repos=(str(repo),), time_zone="UTC", unattended=True))
        from sfactory.look.providers import chrome
        self.driver = chrome.open(BROWSER or "")
        self.addCleanup(self.driver.close)
        self.open(f"/?token={install.desk_token()}")  # signs this browser in
        self.open(f"/backlog/new?project={PROJECT}")
        self.assertTrue(self.js(HELPERS))

    def open(self, path: str) -> None:
        cdp = self.driver.cdp
        cdp.forget()
        cdp.call("Page.navigate", {"url": f"http://localhost:{self.port}{path}"})
        self.assertIsNotNone(cdp.event("Page.loadEventFired"), path)

    def js(self, expression: str, settles: bool = False) -> Any:
        done = self.driver.cdp.call("Runtime.evaluate", {"expression": expression, "returnByValue": True,
                                                         **({"awaitPromise": True} if settles else {})})
        self.assertNotIn("exceptionDetails", done, done.get("exceptionDetails"))
        return done.get("result", {}).get("value")

    def add_by(self, how: str, name: str, size: int = 0) -> None:
        """One image added the way a person does: picked with "+", dropped on the words box, or pasted into it."""
        made = f"file({json.dumps(name)}, {json.dumps(base64.b64encode(DOT).decode())}, {size})"
        self.js({
            "pick": f"(() => {{ const p = part.querySelector('.images-pick'); p.files = carrying({made}).files;"
                    " p.dispatchEvent(new Event('change')); return true; })()",
            "drop": f"(() => {{ const dt = carrying({made});"
                    " box.dispatchEvent(new DragEvent('dragover', {dataTransfer: dt, bubbles: true, cancelable: true}));"
                    " box.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true}));"
                    " return true; })()",
            "paste": f"box.dispatchEvent(new ClipboardEvent('paste', {{clipboardData: carrying({made}),"
                     " bubbles: true, cancelable: true}}))",
        }[how])

    def test_add_paste_drop_remove_refuse_and_send(self):
        self.assertTrue(self.js("part.classList.contains('ready') && part.closest('.setting').offsetHeight > 0"))
        # a file dragged over the words box: the part's dropping state, said in words
        self.js("box.dispatchEvent(new DragEvent('dragover', {dataTransfer: carrying(file('x.png', '', 0)),"
                " bubbles: true, cancelable: true}))")
        self.assertEqual(self.js("[part.classList.contains('dropping'), said()]"),
                         [True, "Drop the image here to add it."])
        self.js("box.dispatchEvent(new DragEvent('dragleave', {bubbles: true}))")
        self.assertFalse(self.js("part.classList.contains('dropping')"))
        for n, (how, name) in enumerate((("pick", "picked.png"), ("drop", "dropped.png"), ("paste", "pasted.png")), 1):
            with self.subTest(how):
                self.add_by(how, name)
                self.assertTrue(self.js(f"until(() => rows().length === {n})", settles=True))
                row = self.js(f"(async () => {{ const r = rows()[{n - 1}]; const img = r.querySelector('img');"
                              " await img.decode(); return {name: r.querySelector('.images-name').textContent,"
                              " width: img.naturalWidth, src: img.src.slice(0, 5),"
                              " remove: r.querySelector('.images-remove').textContent}; })()", settles=True)
                # the thumbnail is the file itself (blob:), and the Desk's policy lets it load
                self.assertEqual(row, {"name": name, "width": 1, "src": "blob:", "remove": "Remove"})
        held = json.loads(self.js("held()"))
        self.assertEqual([(i["name"], base64.b64decode(i["data"])) for i in held],
                         [("picked.png", DOT), ("dropped.png", DOT), ("pasted.png", DOT)])
        # Remove takes its row and its image away; with none left the field is empty again
        self.js("rows()[1].querySelector('.images-remove').click()")
        self.assertEqual([i["name"] for i in json.loads(self.js("held()"))], ["picked.png", "pasted.png"])
        self.js("rows().forEach((r) => r.querySelector('.images-remove').click())")
        self.assertEqual(self.js("[rows().length, held()]"), [0, ""])
        self.assertFalse(self.js("refused()"))  # a note: not marked as a refusal
        # more than the room: refused in words, marked as a refusal, nothing added
        room = int(self.js("Number(part.dataset.room)"))
        self.add_by("pick", "huge.png", room)
        self.assertTrue(self.js("until(() => said().includes('does not fit'))", settles=True))
        self.assertIn("huge.png does not fit: the images may be about", self.js("said()"))
        self.assertTrue(self.js("refused()"))
        self.assertEqual(self.js("[rows().length, held()]"), [0, ""])
        # a file of another type: refused in the server's words, nothing added
        self.js(f"(() => {{ const p = part.querySelector('.images-pick'); p.files = carrying(file('notes.txt', "
                f"{json.dumps(base64.b64encode(b'words').decode())}, 0, 'text/plain')).files;"
                " p.dispatchEvent(new Event('change')); return true; })()")
        self.assertTrue(self.js("until(() => said().startsWith('notes.txt'))", settles=True))
        self.assertEqual(self.js("[said(), refused(), rows().length]"),
                         ["notes.txt: only PNG, JPEG, GIF and WebP images can be added.", True, 0])
        # several at once: what was added and each one refused, all said after the pass
        self.js(f"(() => {{ const p = part.querySelector('.images-pick'); p.files = carrying("
                f"file('ok.png', {json.dumps(base64.b64encode(DOT).decode())}, 0), "
                f"file('big.png', {json.dumps(base64.b64encode(DOT).decode())}, {room})).files;"
                " p.dispatchEvent(new Event('change')); return true; })()")
        self.assertTrue(self.js("until(() => said().includes('big.png'))", settles=True))
        self.assertTrue(self.js("said().startsWith('ok.png added. big.png does not fit: ') && refused()"))
        self.assertEqual(self.js("rows().map((r) => r.querySelector('.images-name').textContent)"), ["ok.png"])
        self.js("rows()[0].querySelector('.images-remove').click()")
        self.assertEqual(self.js("[said(), refused()]"), ["ok.png removed.", False])
        # a file dropped anywhere else: the page stays, and says where to drop it
        here = self.js("location.href")
        self.js("document.querySelector('h1').dispatchEvent(new DragEvent('drop', {dataTransfer:"
                " carrying(file('lost.png', '', 0)), bubbles: true, cancelable: true}))")
        self.assertEqual(self.js("location.href"), here)
        self.assertEqual(self.js("said()"), "Drop images on the box under “What do you want?”.")
        # words typed after the images push them over the room: submit is stopped and says so
        self.add_by("pick", "sent.png")
        self.assertTrue(self.js("until(() => rows().length === 1)", settles=True))
        self.js(f"box.value = 'x'.repeat({room}); part.closest('form').requestSubmit(); true")
        self.assertIsNone(self.js("sent"))
        self.assertEqual(self.js("[said().startsWith('sent.png does not fit: '), refused()]"), [True, True])
        # within the room, submit sends the words and the images in the one hidden field
        self.js("box.value = 'make it look like this'; part.closest('form').requestSubmit(); true")
        sent = self.js("sent")
        self.assertEqual((sent["act"], sent["in.ask"]), ("task.capture", "make it look like this"))
        self.assertEqual([(i["name"], base64.b64decode(i["data"])) for i in json.loads(sent["in.images"])],
                         [("sent.png", DOT)])


if __name__ == "__main__":
    unittest.main()
