"""Every page that moved onto the design system (#434), drawn from its sample (desk/samples.py) by the real page
function: in the one frame, with no stylesheet, inline style or colour of its own, and every state in a word and a
shape. The looks (`/sample/<key>`, desk/preview.py) open the same samples."""

from __future__ import annotations

import ast
import inspect
import re
import textwrap
import unittest
from typing import Any

from engine.desk import assets, flows_pages, pages, preview, samples, server
from engine.factory import report_page, ui
from engine.settings import EngineSettings

KEYS = ("run", "run-going", "flow", "add-step", "skill", "setup", "templates", "overview", "flows", "ci", "ci-pipeline",
        "engine", "deploy", "production", "fleet", "costs", "confirm", "confirm-settings", "message", "error", "act",
        "new-task", "settings", "decide", "report", "project-settings", "confirm-revert", "confirm-flow-live",
        "project-settings-unmoved")  # the designs' sample keys; each has a look, or will once served (#690)
HEX = re.compile(r"(?<![&\w])#(?:(?=[0-9]*[a-fA-F])[0-9a-fA-F]{3,8}|[0-9]{6}|[0-9]{8})\b")  # not "#209", a task


class EverySamplePageTest(unittest.TestCase):
    def test_every_moved_page_has_a_sample_and_the_preview_serves_it(self):
        self.assertEqual(sorted(set(KEYS) - set(samples.PAGES)), [])
        for key in samples.PAGES:
            with self.subTest(key):
                served = preview.answer(f"/sample/{key}")
                self.assertIsNotNone(served)
                self.assertEqual(served[1], "text/html")
        self.assertIsNone(preview.answer("/sample/no-such-page"))

    def test_the_overview_is_at_its_own_path_and_each_route_serves_its_sample(self):
        served = preview.answer("/")
        self.assertIsNotNone(served)
        self.assertEqual(served, (samples.PAGES["overview"](), "text/html"))
        self.assertNotEqual(served, preview.answer("/design"))  # the design page stays at /design only
        self.assertIn("Sample runs", preview.answer("/design")[0])
        for path, key in samples.ROUTES.items():
            with self.subTest(path):
                self.assertIn(key, samples.PAGES)
                self.assertEqual(preview.answer(path), (samples.PAGES[key](), "text/html"))
        self.assertIsNone(preview.answer("/no-such-page"))

    def test_the_report_page_and_its_frame_are_sent_the_policy_the_desk_gives_them(self):
        for address in ("/sample/report", "/kept"):
            with self.subTest(address):
                self.assertEqual(preview.policy(address), report_page.HOST_CSP)
        for address in ("/design", "/design?part=images", "/sample/new-task", "/"):  # every other page: the Desk's own
            self.assertEqual(preview.policy(address), server.HEADERS["Content-Security-Policy"])

    def test_a_samples_added_images_are_drawn_by_the_part_from_its_own_row(self):
        from engine import attachments
        from engine.factory import ui_form
        row = re.search(r"<template>(.*?)</template>", ui_form.images_field(
            "in.x", "X", "", 1000, ["image/png"], attachments.words(1000, 2)), re.S).group(1)
        empty_row = re.sub(r'(src|class)="[^"]*"', "", row)
        for address, dropping in (("/sample/new-task", 0), ("/design?part=images", 1)):
            with self.subTest(address):
                page = preview.answer(address)[0]
                drawn = re.sub(r"<template>.*?</template>", "", page, flags=re.S)
                rows = re.findall(r'<li class="images-row">.*?</li>', drawn, re.S)
                self.assertEqual(len(rows), 2)
                for r in rows:  # the template's row, filled: the same markup but for its name and picture
                    self.assertEqual(re.sub(r'(src|class)="[^"]*"', "", re.sub(r'(<span[^>]*>)[^<]*', r"\1", r)),
                                     empty_row)
                self.assertEqual(drawn.count('class="images-field dropping"'), dropping)
                self.assertEqual("Drop the image here to add it." in drawn, bool(dropping))

    def test_a_refusal_is_drawn_as_the_script_draws_one(self):
        """`ImagesState.refused`: the status line the script marks `refused` (FORM_CSS: the warning sign, the attention
        tint) with the refusal's words, on `/design` and on the new-task sample; the script marks the same class. How
        it looks is the `design-images` look's and the real browser's (test_images_browser)."""
        import html
        from engine.desk import design_page
        from engine.factory import ui, ui_form
        said = html.escape(design_page.REFUSED, quote=False)
        self.assertRegex(ui_form.FORM_CSS, r"\.note\.refused[^{]*\{")  # the part's CSS has a rule for it
        self.assertRegex(ui.JS, r"classList\.toggle\(\s*[\"']refused[\"']")  # and its script sets that class
        for address in ("/design?part=images", "/sample/new-task"):
            with self.subTest(address):
                page = re.sub(r"<template>.*?</template>", "", preview.answer(address)[0], flags=re.S)
                [note] = re.findall(r'<span class="note refused" role="status"[^>]*data-images-say>([^<]*)</span>', page)
                self.assertEqual(note, said)
                self.assertIn("does not fit", note)
        self.assertIn("A file refused", preview.answer("/design?part=images")[0])

    def test_the_part_is_given_how_many_images_a_start_takes_with_the_words_its_script_says(self):
        """The count `act` checks (attachments.count_room) is the part's too (data-most), with its refusal in the
        screen's words, so the script refuses one more before the form is sent."""
        import html
        from engine import attachments
        from engine.desk import design_page
        self.assertGreater(design_page.MOST, 0)
        many = html.escape(attachments.TOO_MANY.format(name="{name}", most=design_page.MOST))
        for address in ("/design?part=images", "/sample/new-task"):
            with self.subTest(address):
                page = preview.answer(address)[0]
                self.assertIn(f'data-most="{design_page.MOST}" data-says-many="{many}"', page)
                self.assertNotIn(" start", html.unescape(many))  # the screen's words, not the engine's

    def test_every_picture_a_sample_draws_is_served_and_allowed_by_the_policy_it_is_sent_with(self):
        addresses = [f"/sample/{k}" for k in samples.PAGES] + ["/design", "/design?part=images"]
        seen = 0
        for address in addresses:
            page = re.sub(r"<template>.*?</template>", "", preview.answer(address)[0], flags=re.S)  # rows not drawn yet
            policy = dict(d.strip().split(" ", 1) for d in preview.policy(address).split(";") if " " in d.strip())
            sources = policy.get("img-src", policy.get("default-src", "")).split()
            for src in re.findall(r'<img[^>]* src="([^"]*)"', page):
                seen += 1
                with self.subTest(address, src=src):
                    if src.startswith("data:"):
                        self.assertIn("data:", sources)
                        continue
                    self.assertTrue(src.startswith("/"), src)  # from 'self', so the policy's 'self' allows it
                    self.assertIn("'self'", sources)
                    self.assertIsNotNone(preview.answer(src.replace("&amp;", "&")))
        self.assertGreaterEqual(seen, 2)  # the new-task sample's thumbnails at least

    def test_every_page_a_sample_frames_is_served_too(self):
        # a look fails a page when a frame in it answers 404, so the preview serves each frame's address
        for key, build in samples.PAGES.items():
            for src in re.findall(r'<iframe[^>]* src="([^"]*)"', build()):
                with self.subTest(key, src=src):
                    served = preview.answer(src.replace("&amp;", "&"))
                    self.assertIsNotNone(served)
                    self.assertEqual(served[1], "text/html")

    def test_each_page_is_in_the_one_frame_and_styles_nothing_itself(self):
        for key, build in samples.PAGES.items():
            if key == "report":  # a document of its own: the report frame's host (test below)
                continue
            with self.subTest(key):
                page = build()
                self.assertEqual(page.count('<main class="wrap"'), 1)
                self.assertEqual(page.count("<h1"), 1)
                self.assertNotIn("style=", page)
                self.assertNotIn("<style", page)
                body = page.split("<body>", 1)[1]
                self.assertEqual(HEX.findall(re.sub(r'href="[^"]*"|id="[^"]*"', "", body)), [])

    def test_the_report_host_takes_its_look_from_the_tokens(self):
        """The host serves the template in a sandboxed frame (its CSP allows no stylesheet link, so the host's own
        frame rules are inline); what the host draws itself has no colour and no inline style."""
        host = re.sub(r'srcdoc="[^"]*"', "", samples.PAGES["report"]())
        self.assertNotIn("style=", host)
        outside = re.sub(r"<style>.*?</style>", "", host, flags=re.S)
        self.assertEqual(HEX.findall(re.sub(r'href="[^"]*"|id="[^"]*"', "", outside)), [])
        self.assertIn("var(--", host)

    def test_no_old_class_is_written(self):
        old = ("alert", "notice", "draft-mark", "draft-strip", "draft-bar", "sticky-submit", "chips", "meta",
               "schedule", "trow-svg", "add-tile", "add-stage", "with-unit", "field", "boxes", "row", "links", "needs")
        for key, build in samples.PAGES.items():
            classes = {c for found in re.findall(r'class="([^"]+)"', build()) for c in found.split()}
            with self.subTest(key):
                self.assertEqual(sorted(classes & set(old)), [])

    def test_the_failed_run_says_its_state_in_a_word(self):
        page = samples.run()
        self.assertIn("Failed", page)
        self.assertIn('role="note"', page)  # why it ended: the one reader's part (ui.detail.ending) in its row
        self.assertIn("At Build, its check was not met.", page)

    def test_a_running_run_is_a_detail_page_with_its_actions_behind_more(self):
        page = samples.run_going()
        main = page.split('<main class="wrap"', 1)[1]
        self.assertIn('class="back" href="/runs?project=acme%2Fshop"', main)
        head = main.split("</h1>", 1)[0]
        self.assertRegex(head, r'class="mark \w+ pill"')  # its state, a pill
        self.assertIn('<dl class="facts grid">', main)
        more = main.split("More actions", 1)[1].split("</details>", 1)[0]
        for action in ("Stop…", "Resume…", "The run’s log"):
            self.assertIn(action, more)

    def test_the_changed_step_carries_the_draft_mark_with_its_word(self):
        page = samples.PAGES["flow"]()
        self.assertRegex(page, r'data-state="draft"><svg[^>]*>.*?</svg><span>(?:new|changed|moved)</span>')
        self.assertNotIn("Unknown", page.split('data-state="draft"', 1)[1][:400])


class LiveStatesSampleTest(unittest.TestCase):
    def test_the_design_page_draws_the_five_states_with_their_words_and_times_and_the_updated_note(self):
        """Test 27: each state a word and a shape (never colour alone), the ones with a time say it as a time of day."""
        drawn = samples.live_states()
        at = re.search(r'<time datetime="[^"]+" data-clock>([^<]+)</time>', drawn)
        assert at is not None
        for state, key, word in ui.STATES:
            entry = drawn.split(f'<span data-state="{state}">', 1)[1].split("</span></span></p>", 1)[0]
            self.assertIn(f'data-state="{key}"><svg', entry, state)
            self.assertIn(f"<span>{word}</span>", entry, state)
            self.assertEqual(at.group(0) in entry, state in ui.STATE_TIME, state)
        self.assertIn("Reload", drawn.split('<span data-state="lost">', 1)[1])
        self.assertIn('data-updated role="status">Updated <button type="button" class="quiet">Show</button>', drawn)
        self.assertIn(drawn, pages.design_page(EngineSettings(), {}))  # on /design


class LiveSamplesTest(unittest.TestCase):
    """Test 28 (#690): the samples hold what the looks of the config branch show."""

    def test_a_moved_projects_settings_show_both_homes_split_forms_and_the_history_with_its_undo_states(self):
        from engine.factory import confighome
        page = samples.PAGES["project-settings"]()
        for label in confighome.LABELS.values():
            self.assertIn(f"[sdlc] · {label}", page)  # one form per home
        self.assertIn("Undo limits: window 25 → 20…", page)
        self.assertIn("undo that change first", page)
        self.assertIn("the move is not undone here", page)
        self.assertIn("pat, 20 Dec: fewer tasks at once", page)
        self.assertNotIn("Open the PR", page)
        unmoved = samples.PAGES["project-settings-unmoved"]()
        self.assertIn("moving them makes changes live", unmoved)
        self.assertIn("applies once you merge it", unmoved)

    def test_the_flow_draft_and_the_confirms_of_a_moved_project_say_the_change_is_live(self):
        bar = samples.PAGES["flow"]().split('<section class="pending"', 1)[1].split("</section>", 1)[0]
        self.assertIn("live for every run that starts after it", bar)
        for words in ("Open the PR", "reviewed as code"):
            self.assertNotIn(words, bar)
        tasks = samples.PAGES["confirm-settings"]()
        self.assertIn("Change these 2 live?", tasks)  # two changes; the button: "Change it live"
        self.assertIn(">Change it live</button>", tasks)
        self.assertIn("Change it live?", samples.PAGES["confirm-flow-live"]())
        revert = samples.PAGES["confirm-revert"]()
        self.assertIn("Undo pat&#x27;s change of 20 Dec?", revert)
        self.assertIn('<td data-label="Now">20</td><td data-label="After"><strong>25</strong>', revert)
        self.assertIn('<td data-label="Where">.factory/settings.toml</td>', revert)
        self.assertNotIn("c3d4e5f6" * 5, revert)  # the commit is what the action is given, never a row

    def test_a_moved_flow_page_promises_no_pr_and_its_settings_anchors_are_ids(self):
        page = samples.PAGES["flow"]()
        self.assertNotIn("one PR opens", page)
        self.assertIn("then one change goes live", page)
        self.assertNotIn("A change opens a PR", page)
        self.assertIn("read by every run that starts after it", page)
        settings = samples.PAGES["project-settings"]()
        ids = re.findall(r'id="(s-[^"]*)"', settings)
        self.assertTrue(ids)
        self.assertEqual([i for i in ids if " " in i], [])  # an id with a space is no anchor
        self.assertIn("s-limits", ids)  # what the Line page's "Change the limits" links to
        self.assertIn("s-sdlc-factory", ids)
        self.assertIn("s-sdlc-code", ids)


class NoticesStayAnnouncedTest(unittest.TestCase):
    def test_the_result_of_an_action_is_a_live_callout(self):
        started = pages.notice("running", "Started", "Feature delivery runs now.")
        self.assertIn('role="status"', started)
        sent = flows_pages.notices({"done": "act", "what": "Feature delivery"}, "")
        self.assertIn('role="status"', sent)
        self.assertIn("Sent", sent)
        self.assertIn('role="status"', pages.change_started("Tracker"))


ASSETS = set(assets.FILES) | {"/design"}  # served by the Desk and the preview alike, not a sample
PREVIEW_OWN = {"/inbox"}  # drawn by preview._inbox, not a PAGES sample


def _resolve(expr: ast.expr, scope: dict[str, Any]) -> Any:
    """The object a dotted name (`pages.INBOX`, `overview_page.page`) names in a module's globals; None when it names
    none (`self.inbox`, a local)."""
    if isinstance(expr, ast.Name):
        return scope.get(expr.id)
    if isinstance(expr, ast.Attribute):
        base = _resolve(expr.value, scope)
        return None if base is None else getattr(base, expr.attr, None)
    return None


def _drawn(node: ast.If, path: str, scope: dict[str, Any]) -> set[Any]:
    """The page functions the branch for `path` draws its 200 answer with: the call that is `Response(200, ...)`'s
    body, in the branch's own `body` (never its `orelse`) and not in a nested `if` that tests only other paths."""
    def calls(stmts: list[ast.stmt]) -> set[Any]:
        found: set[Any] = set()
        for stmt in stmts:
            if isinstance(stmt, ast.If):
                literals, _ = _paths(stmt.test, scope)
                if literals and path not in literals:
                    continue
                found |= calls(stmt.body) | calls(stmt.orelse)
                continue
            for n in ast.walk(stmt):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "Response" \
                        and len(n.args) > 1 and isinstance(n.args[0], ast.Constant) and n.args[0].value == 200 \
                        and isinstance(n.args[1], ast.Call) and (f := _resolve(n.args[1].func, scope)) is not None:
                    found.add(f)
        return found
    return calls(node.body)


def _delegate(body: list[ast.stmt]) -> str:
    """The Desk method a branch hands `path` to (`self.backlog_page(path, ...)`), or ''."""
    return next((n.func.attr for b in body for n in ast.walk(b) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
                 and n.func.value.id == "self" and n.args and isinstance(n.args[0], ast.Name)
                 and n.args[0].id == "path"), "")


def _paths(test: ast.expr, scope: dict[str, Any]) -> tuple[set[str], bool]:
    """The paths an `if` test names (`path == "/x"`, `path in ("/x", "/y")`, `path == pages.INBOX`, `path in
    assets.FILES`), and whether it is a prefix (`path.startswith("/backlog")`). A test of `path` the walk cannot read
    fails, so no page hides."""
    paths: set[str] = set()
    prefix = False
    for n in ast.walk(test):
        if isinstance(n, ast.Compare) and isinstance(n.left, ast.Name) and n.left.id == "path":
            for c in n.comparators:
                if isinstance(c, ast.Constant) and isinstance(c.value, str):
                    paths.add(c.value)
                elif isinstance(c, (ast.Tuple, ast.Set, ast.List)) and all(
                        isinstance(e, ast.Constant) and isinstance(e.value, str) for e in c.elts):
                    paths |= {e.value for e in c.elts if isinstance(e, ast.Constant)}
                elif isinstance(value := _resolve(c, scope), str):
                    paths.add(value)
                elif isinstance(value, dict) and all(isinstance(k, str) for k in value):  # a table: `path in assets.FILES`
                    paths |= set(value)
                else:
                    raise AssertionError(f"a test of path the walk cannot read: {ast.unparse(n)}")
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                and n.func.value.id == "path":
            if n.func.attr != "startswith":
                raise AssertionError(f"a test of path the walk cannot read: {ast.unparse(n)}")
            prefix = True
    return {p for p in paths if p.startswith("/")}, prefix


def desk_branches() -> dict[str, set[Any]]:
    """Each path `Desk.page` answers, with the page functions its branch draws a 200 answer with: the most specific
    branch (`path == "/production"` inside `path in ("/production", "/production/project")`), so a path drawn with
    its sibling's page does not pass on the sibling's calls. A branch that hands `path` to another Desk method
    (`self.backlog_page(path, ...)`) is followed into it; a prefix (`path.startswith(...)`) that hands it to none
    fails, since its paths cannot be listed."""
    scope = vars(server)
    tree = ast.parse(textwrap.dedent(inspect.getsource(server.Desk)))
    methods = {n.name: n for n in tree.body[0].body if isinstance(n, ast.FunctionDef)}  # type: ignore[attr-defined]
    found: dict[str, set[Any]] = {}
    narrowest: dict[str, int] = {}  # how many paths the branch that set `found[path]` tests
    walked: set[str] = set()

    def walk(name: str) -> None:
        walked.add(name)
        for node in ast.walk(methods[name]):
            if not isinstance(node, ast.If):
                continue
            literals, prefix = _paths(node.test, scope)
            into = _delegate(node.body)
            if prefix and not into:
                raise AssertionError(f"a prefix branch whose pages cannot be listed: {ast.unparse(node.test)}")
            for path in literals:
                calls = _drawn(node, path, scope)
                if len(literals) < narrowest.get(path, len(literals) + 1):
                    found[path], narrowest[path] = set(), len(literals)
                if len(literals) == narrowest[path]:
                    found[path] |= calls
            if into and into not in walked:
                walk(into)

    walk("page")
    return found


def route_mismatch(path: str, key: str, branches: dict[str, set[Any]]) -> str:
    """Why `ROUTES[path] = key` would draw another page than the Desk draws at `path`, or '' when it draws the same."""
    if path not in branches:
        return "the Desk answers no such path"
    sample = ast.parse(textwrap.dedent(inspect.getsource(samples.PAGES[key])))
    drawn = {f for n in ast.walk(sample) if isinstance(n, ast.Call) and (f := _resolve(n.func, vars(samples))) is not None}
    if not branches[path] & drawn:
        names = sorted(f"{f.__module__}.{f.__qualname__}" for f in branches[path])
        return f"{path} draws {names}, its sample {key} draws none of them"
    return ""


class PreviewKeepsStepWithDeskTest(unittest.TestCase):
    """The preview answers a Desk path with the page the Desk draws there: a new, renamed or re-drawn Desk page fails
    here instead of a look drawing the wrong page (#512)."""

    def test_the_walk_finds_the_desks_pages(self):
        # a walk that finds nothing proves nothing; /inbox is a named constant, /backlog/new behind a prefix and a method
        self.assertTrue({"/", "/flows", "/fleet", "/costs", "/inbox", "/backlog", "/backlog/new", "/ci/project"}
                        <= set(desk_branches()))

    def test_every_route_is_a_path_the_desk_answers_with_the_same_page(self):
        branches = desk_branches()
        for path, key in samples.ROUTES.items():
            with self.subTest(path):
                self.assertEqual(route_mismatch(path, key, branches), "")

    def test_a_route_to_another_page_fails(self):
        branches = desk_branches()
        self.assertIn("draws none of them", route_mismatch("/costs", "error", branches))  # the branch's error page is not its page
        self.assertIn("draws none of them", route_mismatch("/", "flows", branches))
        self.assertIn("draws none of them", route_mismatch("/flows/one", "flows", branches))
        self.assertIn("no such path", route_mismatch("/nowhere", "overview", branches))

    def test_the_walk_reads_only_a_branchs_own_body(self):
        def a_page() -> str: return "a"
        def b_page() -> str: return "b"
        node = ast.parse(textwrap.dedent("""
            if path == "/a":
                return Response(200, a_page())
            elif path == "/b":
                return Response(200, b_page())
            """)).body[0]
        assert isinstance(node, ast.If)
        self.assertEqual(_drawn(node, "/a", {"a_page": a_page, "b_page": b_page}), {a_page})

    def test_every_desk_page_is_a_route_or_named_with_its_reason(self):
        covered = set(samples.ROUTES) | set(samples.UNSAMPLED) | ASSETS | PREVIEW_OWN
        self.assertEqual(sorted(set(desk_branches()) - covered), [], "a Desk page with no ROUTES entry and no UNSAMPLED reason")
        self.assertTrue(all(samples.UNSAMPLED.values()))
        self.assertEqual(sorted((set(samples.UNSAMPLED) | set(samples.ROUTES)) - set(desk_branches())), [], "a path the Desk no longer answers")
        self.assertEqual(sorted(set(samples.ROUTES) & set(samples.UNSAMPLED)), [])


if __name__ == "__main__":
    unittest.main()
