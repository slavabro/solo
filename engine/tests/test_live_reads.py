"""A push-driven redraw reads only what the Desk keeps (engine/readings.py), never what grows with history (audit
generic §4.10): every page of the Desk that draws a live region (`ui.live`, naming its reads in `data-reads`) asks for
the whole page again on each push of a read it names, per open tab, so a read made per request is made per push. The
walk is over every path the Desk answers (test_desk_samples.desk_branches), with and without a project, so a page added
later is held to the same rule."""

from __future__ import annotations

import collections
import math
import re
from html.parser import HTMLParser
import unittest
from typing import Any
from unittest import mock
from urllib.parse import urlencode, urlsplit

from engine import ops
from engine.desk import pages as desk_pages, samples
from engine.factory import lane_queue, runlog
from engine.readings import READERS, Kept
from engine.settings import EngineSettings
from tests import test_agent_question_waits as question
from tests.repo_fixture import make_repo
from tests.test_desk import Isolated, Served
from tests.test_desk_samples import desk_branches

PROJECT = "local/demo"
# The reads behind the pages: the run log (every read of it opens it), the actions log, the lane and the machine
# registry, each of which grows with history or the fleet. A redraw takes them only through its reading.
KEPT = ((runlog, ("connect",)), (ops, ("read_actions", "fleet")), (lane_queue, ("entries",)))


AGE = re.compile(r"\bago\b|\bjust now\b|\bSilent for\b")  # an age (ui_fmt.ago, `Silent for 5 min`),
# which goes untrue between pushes
# a moment as a page writes it (`fmt.clock`: `14:03` today, `Thu 19 Nov 23:59` else): inside a live part, only inside
# the one formatter's `<time data-clock>`, which the page's script writes again, so "today" moves on with no redraw
MOMENT = re.compile(r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{2} [A-Z][a-z]{2} \d{2}:\d{2}\b|\b\d{2}:\d{2}\b")
# a schedule's time of day as `pages.cron_words` writes it (`Daily 02:00`, `Mondays, Fridays 06:00`): a rule, never a
# moment, so it never goes untrue
DAYS = "|".join(("Daily", "Weekdays", *desk_pages.DAYS))
SCHEDULE = re.compile(rf"\b(?:{DAYS})(?:, (?:{DAYS}))* \d{{2}}:\d{{2}}\b")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class LiveText(HTMLParser):
    """The text inside each live part of a page, one string per part: `data-live`, or `live-plain` where the part names
    no read yet (a sample, drawn with no stream behind it: the same part the Desk draws live)."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.loose: list[str] = []  # each part's text outside the one formatter of a moment (`<time data-clock>`)
        self._depth = 0  # open elements inside the current part; 0: outside any
        self._clock = 0  # the part's depth at which a `<time data-clock>` opened; 0: outside any

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in VOID:
            return
        if self._depth:
            self._depth += 1
            self.loose[-1] += " "  # an element's edge parts words, as a page reads: `demo` then `Daily 02:00`
            if tag == "time" and not self._clock and any(name == "data-clock" for name, _ in attrs):
                self._clock = self._depth
        elif any(name == "data-live" or (name == "class" and "live-plain" in (value or "").split())
                 for name, value in attrs):
            self._depth = 1
            self.parts.append("")
            self.loose.append("")

    def handle_endtag(self, tag: str) -> None:
        if self._depth and tag not in VOID:
            self.loose[-1] += " "
            if self._clock == self._depth:
                self._clock = 0
            self._depth -= 1

    def handle_data(self, data: str) -> None:
        if self._depth:
            self.parts[-1] += data
            if not self._clock:
                self.loose[-1] += data


def said_outside_a_clock(parser: LiveText) -> list[str]:
    """The moments a page's live parts write outside `<time data-clock>`: each goes untrue past midnight."""
    return [m.group(0) for text in parser.loose for m in MOMENT.finditer(SCHEDULE.sub("", text))]


class NoAgeInASamplesLivePart(unittest.TestCase):
    """The same rule over every sample page (desk/samples.py), drawn by the real page functions: its fixtures hold what a
    bare Desk does not, a product with its deploys and a running rollout, the fleet with a silent machine, the runs and
    the Overview, so the parts that only draw with them are walked too."""

    def test_no_sample_pages_live_part_says_an_age(self) -> None:
        walked = []
        for key, draw in samples.PAGES.items():
            parser = LiveText()
            parser.feed(draw())
            walked += [key] * bool(parser.parts)
            for text in parser.parts:
                with self.subTest(key):
                    self.assertIsNone(AGE.search(text), " ".join(text.split())[:300])
            with self.subTest(key, moments="outside the one formatter"):
                self.assertEqual(said_outside_a_clock(parser), [])
        for key in ("production", "production-list", "fleet", "overview", "run-going"):  # a walk that misses them
            self.assertIn(key, walked)  # proves nothing; the running run draws what its step was last heard doing
        self.assertIn("Last heard", samples.PAGES["run-going"]())
        self.assertIn("Running now", samples.PAGES["production"]())  # the running rollout's line is drawn


class NothingALivePartShowsTurnsWithThePagesMoment(unittest.TestCase):
    """A live part is redrawn only when a read it names changes, never by the clock: so nothing it shows may be
    measured to the moment the page is drawn (a wait, a duration to now, a run turning slow, a run leaving the last
    24 hours). Each comes as a fact of a read (`overview.Counted`) or a moment (`ui.clock`). The Overview's sample,
    with its open runs, waits, PRs and CI queue, is drawn from the same reads at two moments ten minutes apart: every
    live part says the same."""

    def test_the_overview_drawn_from_the_same_reads_later_says_the_same_in_every_live_part(self) -> None:
        from dataclasses import replace

        from engine.desk import overview

        reads = samples.overview_reads()
        reads = replace(reads, counted=overview.counted(reads.runs, reads.now))  # as the run log's read found it
        drawn = []
        for later in (0.0, 600.0):
            parser = LiveText()
            parser.feed(overview.page(samples.settings(), replace(reads, now=reads.now + later), "token"))
            drawn.append(parser.parts)
        self.assertGreaterEqual(len(drawn[0]), 2)  # the finding and the flow of work at least: a walk that finds none
        for first, then in zip(*drawn):
            self.assertEqual(" ".join(then.split()), " ".join(first.split()))


class ARefreshReadsOnlyWhatIsKept(unittest.TestCase, Isolated, Served):
    def setUp(self) -> None:
        self.base = self.isolate(self)
        self.repo, _, tmp = make_repo(self, "true")
        self.addCleanup(tmp.cleanup)
        self.settings = EngineSettings(repos=(str(self.repo),), time_zone="UTC", server_port=1)
        self.serve(self, self.settings)
        self.sign_in()
        for n in range(30):  # history the pages must not read per request
            run = runlog.start(PROJECT, str(self.repo), "qa", target="task", subject=str(n))
            runlog.finish(run.id, "ok")

    def live_pages(self) -> list[str]:
        """Every address of the Desk whose page holds a live region naming its reads, as a person would open it."""
        found = []
        for path in sorted(desk_branches()):
            for target in (path, f"{path}?project={PROJECT}"):
                status, _, page = self.get(target)
                if status == 200 and re.search(r"data-live[^>]*data-reads=", page):  # a region ui.live drew
                    found.append(target)
        return found

    def test_no_live_part_says_an_age(self) -> None:
        """A part is redrawn only when what it shows changes, so a time in it is a time of day (ui.clock), never an
        age ("2 min ago"), which would go untrue on a page left open."""
        pages = self.live_pages()
        self.assertIn("/", pages)
        for target in pages:
            parser = LiveText()
            parser.feed(self.get(target)[2])
            self.assertTrue(parser.parts, target)
            for text in parser.parts:
                with self.subTest(target):
                    self.assertIsNone(AGE.search(text), " ".join(text.split())[:300])
            with self.subTest(target, moments="outside the one formatter"):
                self.assertEqual(said_outside_a_clock(parser), [])

    def test_a_live_pages_refresh_runs_no_read_of_its_own(self) -> None:
        pages = self.live_pages()
        self.assertIn("/", pages)  # a walk that finds nothing proves nothing
        made: collections.Counter[str] = collections.Counter()

        def counted(module: Any, name: str) -> Any:
            real = getattr(module, name)

            def call(*a: Any, **kw: Any) -> Any:
                made[f"{module.__name__.rsplit('.', 1)[-1]}.{name}"] += 1
                return real(*a, **kw)
            return call

        real_read = Kept._read

        def read(kept: Kept[Any], key: Any, fetch: Any) -> Any:
            made[f"reading {kept.reader.kind}"] += 1
            return real_read(kept, key, fetch)

        for target in pages:
            self.get(target)  # its readings warm, as an open tab's are
            made.clear()
            patches = [mock.patch.object(m, n, counted(m, n)) for m, names in KEPT for n in names]
            patches.append(mock.patch.object(Kept, "_read", read))
            # what the warm request read stays current for the count, however long it took on this machine (a read
            # due at its period is the reading's own, behind the page: never this refresh's)
            patches += [mock.patch.object(self.desk.readings.of(kind), "fresh", math.inf) for kind in READERS]
            for p in patches:
                p.start()
            try:
                self.get(target)
            finally:
                for p in patches:
                    p.stop()
            with self.subTest(target):
                self.assertEqual(dict(made), {}, "a refresh read this itself; take it through its reading")


CAUSE = "the store is locked, its refresh refused"
NOT_READ = ("Couldn’t read", "could not be read", "can’t be read", "Can’t read")
# The pages that did not hold the class for a reading when #820 brought it under test, by (reading, page), with what
# they do. They are task 851, "Every Desk page keeps its page and says how current it is when a kept reading's refresh
# fails: one owner draws it for every page, and the 20 known gaps close", done when this list is empty and the
# allowance is removed. Every other (reading, page) pair is held; a listed pair that
# now holds, or that no page asks any more, fails, so the list only shrinks, page by page.
EVERY = "every page"  # the frame: the one layout draws it on every page, so each page that asks it is one gap
GAPS: dict[tuple[str, str], str] = {
    ("frame", EVERY): "the sidebar and top bar draw the kept answer and never say it is not current",
    ("frame.health", EVERY): "the top bar draws the kept health and never says it is not current",
    ("answered", "/"): "the Overview draws the kept answers and never says they are not current",
    ("answered", "/inbox"): "the Inbox draws the kept answers and never says they are not current",
    ("costs", "/costs"): "no answer at all is a 500 page",
    ("engine.state", "/backlog"): "the board's dispatch strip draws the kept schedule and never says it is not current",
    ("engine.state", "/flow"): "the flow page draws the kept state and never says it is not current",
    ("engine.state", "/projects"): "the projects draw the kept state and never say it is not current",
    ("fleet", "/"): "the Overview draws the kept machines and never says they are not current",
    ("fleet", "/fleet"): "the machines draw the kept answer unsaid; no answer at all is a 500 page",
    ("fleet", "/production"): "the products draw the kept machines unsaid; no answer at all is a 500 page",
    ("fleet", "/production/project"): "the product draws the kept machines unsaid; no answer at all is a 500 page",
    ("flows.catalogue", "/flows"): "no answer at all is a 500 page",
    ("inbox", "/"): "the Overview draws the kept queue and never says it is not current",
    ("inbox", "/inbox"): "with no answer at all it does not say why",
    ("overview.plan", "/"): "the Overview draws the kept deploy plan and never says it is not current",
    ("overview.runs", "/"): "the Overview says the cause once per figure, three times",
    ("production", "/"): "the Overview draws the kept products and never says they are not current",
    ("production", "/production"): "the products draw the kept answer unsaid; no answer at all is a 500 page",
    ("production", "/production/project"): "the product draws the kept answer unsaid; no answer at all is a 500 page",
}


class AFailedRefreshKeepsThePage(unittest.TestCase, Isolated, Served):
    """#820, the class: a page that draws from a kept reading keeps working when the reading's last refresh failed but
    an earlier answer is held: it answers 200, draws what it has and says once how current it is (pages.as_of), never
    the cause on every card. With no answer at all it says it could not be read and, when it is no page of its own,
    offers a way out that is not itself. The pages are every path the Desk answers (desk_branches), bare, with a
    project and with every argument the fixture has, and the readings are those each page asks as it draws: no
    hand-kept list of either. The fixture: a project with a tracker and a run open at its agent step. That the held
    answer is what the board pages draw is test_every_face_waits' (a run waiting on its question)."""

    maxDiff = None

    setUp = question.AnAgentsQuestionWaitsOnEveryFace.setUp

    def asked(self) -> dict[str, set[str]]:
        """Each address whose page (HTML) answers 200, with the kinds of reading it asks itself. A reading asked inside
        another's read (the top bar's health reads the engine's state when its own refresh is due) is that reading's
        part, not the page's: counted, it would come and go with the clock."""
        full = urlencode({"project": question.PROJECT, "process": "demo", "id": self.run_id, "task": question.KEY})
        found: dict[str, set[str]] = {}
        here: list[str] = []
        inside: list[str] = []  # the readings whose read is under way, outermost first
        real_get, real_ask = Kept.get, Kept.ask

        def asking(kept: Kept[Any], call: Any) -> Any:
            if not inside:
                found[here[0]].add(kept.declared.kind)
            inside.append(kept.declared.kind)
            try:
                return call()
            finally:
                inside.pop()

        def get(kept: Kept[Any], key: Any, fetch: Any, until_read: bool = False) -> Any:
            return asking(kept, lambda: real_get(kept, key, fetch, until_read))

        def ask(kept: Kept[Any], key: Any, fetch: Any) -> Any:
            return asking(kept, lambda: real_ask(kept, key, fetch))
        with mock.patch.object(Kept, "get", get), mock.patch.object(Kept, "ask", ask):
            for path in sorted(desk_branches()):
                for target in (path, f"{path}?project={question.PROJECT}", f"{path}?{full}"):
                    here[:] = [target]
                    found[target] = set()
                    status, headers, _ = self.get(target)
                    if status != 200 or not headers.get("content-type", "").startswith("text/html"):
                        del found[target]
        return found

    def settled(self, kept: Kept[Any]) -> None:
        """Wait until no read of `kept` is under way, as an open tab waits (/settled) before it asks again: a page
        that asks a reading behind itself is looked at once that read has ended, never in a race with it."""
        while kept.under_way():
            self.desk.readings.settle()

    def broken_pairs(self, pages: dict[str, set[str]]) -> tuple[dict[tuple[str, str], list[str]], set[tuple[str, str]]]:
        """Each (reading, page path) that broke the class, with how, over every address of that path; and every pair
        tried (one whose reading came back with an answer to hold)."""
        failing: set[str] = set()
        real_read = Kept._read

        def read(kept: Kept[Any], key: Any, fetch: Any) -> Any:
            def refused() -> Any:
                raise OSError(CAUSE)
            return real_read(kept, key, refused if kept.declared.kind in failing else fetch)

        broken: dict[tuple[str, str], list[str]] = collections.defaultdict(list)
        tried: set[tuple[str, str]] = set()
        with mock.patch.object(Kept, "_read", read):
            for target, kinds in sorted(pages.items()):
                path = urlsplit(target).path
                for kind in sorted(kinds):
                    kept = self.desk.readings.of(kind)
                    self.get(target)  # its readings read, as an open tab's are
                    self.settled(kept)
                    keys = kept.keys()
                    if not keys or any(kept.peek(k).value is None for k in keys):
                        continue  # nothing came back to hold (a source this box cannot reach): not tried, said below
                    tried.add((kind, path))
                    failing.add(kind)
                    try:
                        kept.expire(True)  # its refresh is due now, and fails
                        status, _, body = self.get(target)
                        if status != 200 or body.count(CAUSE) != 1:
                            broken[(kind, path)].append(
                                f"{target}: an earlier answer held, it answered {status} and said the cause "
                                f"{body.count(CAUSE)} times (once: its as-of line)")
                        for k in keys:
                            kept.forget(k)  # no answer at all
                        self.get(target)  # its read starts (behind the page, for one that does not wait)
                        self.settled(kept)
                        status, _, body = self.get(target)  # and it is looked at again once that read has ended
                        main = body.split("<main", 1)[-1]
                        ways = [h for h in re.findall(r'<a [^>]*href="([^"#]*)', main)
                                if h and urlsplit(h).path != path]
                        if CAUSE not in body or not any(w in body for w in NOT_READ) or (status != 200 and not ways):
                            broken[(kind, path)].append(
                                f"{target}: no answer, it answered {status} without saying it could not be read, why, "
                                "and a way out that is not itself")
                    finally:
                        failing.discard(kind)
                        self.settled(kept)
                        for k in kept.keys():
                            kept.forget(k)  # read afresh by the next page
        return broken, tried

    def test_a_page_keeps_what_it_has_when_a_refresh_fails_and_says_it_could_not_read_when_it_has_nothing(self) -> None:
        pages = self.asked()
        broken, tried = self.broken_pairs(pages)
        # #820's own reading is tried on its pages: a walk that never holds it to the class proves nothing of it
        self.assertIn(("run.waits", "/backlog"), tried)
        every = {kind for kind, page in GAPS if page == EVERY}
        for kind, path in sorted(tried):
            known = (kind, EVERY if kind in every else path) in GAPS
            with self.subTest(kind=kind, page=path):
                if known:
                    self.assertTrue(broken[(kind, path)], f"{kind} now holds on {path}: take it out of GAPS")
                else:
                    self.assertEqual(broken[(kind, path)], [], f"{kind}: {path} lost its page or its age")
        for kind, page in sorted(GAPS):  # a listed gap no page asks, or that is not tried, is stale: take it out
            with self.subTest(gap=(kind, page)):
                self.assertTrue(any(k == kind and (page == EVERY or p == page) for k, p in tried),
                                f"no page tries {kind} on {page} any more: take it out of GAPS")


if __name__ == "__main__":
    unittest.main()
