"""A live region's refresh reads only what the Desk keeps (engine/readings.py), never what grows with history (audit
generic §4.10): every page of the Desk that draws a live region (`ui.live`) asks for the whole page again every few
seconds per open tab, so a read made per request is made per refresh. The walk is over every path the Desk answers
(test_desk_samples.desk_branches), with and without a project, so a page added later is held to the same rule."""

from __future__ import annotations

import collections
import re
import unittest
from typing import Any
from unittest import mock
from urllib.parse import urlencode, urlsplit

from engine import ops
from engine.factory import lane_queue, runlog
from engine.readings import Kept
from engine.settings import EngineSettings
from tests import test_agent_question_waits as question
from tests.repo_fixture import make_repo
from tests.test_desk import Isolated, Served
from tests.test_desk_samples import desk_branches

PROJECT = "local/demo"
# The reads behind the pages: the run log (every read of it opens it), the actions log, the lane and the machine
# registry, each of which grows with history or the fleet. A refresh takes them only through its reading.
KEPT = ((runlog, ("connect",)), (ops, ("read_actions", "fleet")), (lane_queue, ("entries",)))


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
        """Every address of the Desk whose page holds a live region, as a person would open it."""
        found = []
        for path in sorted(desk_branches()):
            for target in (path, f"{path}?project={PROJECT}"):
                status, _, page = self.get(target)
                if status == 200 and 'class="live"' in page:  # a region ui.live drew
                    found.append(target)
        return found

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
# The readings whose pages did not hold the class when #820 brought it under test, with what they do: one follow-up task
# brings each to it (#820's build.md names it). The list only shrinks: a reading here that holds on every page fails.
GAPS = {
    "frame": "the sidebar and top bar draw the kept answer and never say it is not current",
    "frame.health": "the top bar draws the kept health and never says it is not current",
    "answered": "the Inbox and the Overview draw the kept answers and never say they are not current",
    "costs": "no answer at all is a 500 page",
    "engine.state": "/projects, /flow and /line draw the kept state and never say it is not current",
    "fleet": "the machines draw the kept answer unsaid; no answer at all is a 500 page",
    "flows.catalogue": "no answer at all is a 500 page",
    "inbox": "the Overview draws the kept queue unsaid; the Inbox with no answer at all does not say why",
    "overview.plan": "the Overview draws the kept deploy plan and never says it is not current",
    "overview.runs": "the Overview says the cause once per figure, three times",
    "production": "the products draw the kept answer unsaid; no answer at all is a 500 page",
}


class AFailedRefreshKeepsThePage(unittest.TestCase, Isolated, Served):
    maxDiff = None
    """#820, the class: a page that draws from a kept reading keeps working when the reading's last refresh failed but
    an earlier answer is held: it answers 200, draws what it has and says once how current it is (pages.as_of), never
    the cause on every card. With no answer at all it says it could not be read and, when it is no page of its own,
    offers a way out that is not itself. The pages are every path the Desk answers (desk_branches), bare, with a
    project and with every argument the fixture has, and the readings are those each page asks as it draws: no
    hand-kept list of either. The fixture: a project with a tracker and a run open at its agent step."""

    setUp = question.AnAgentsQuestionWaitsOnEveryFace.setUp

    def asked(self) -> dict[str, set[str]]:
        """Each address whose page (HTML) answers 200, with the kinds of reading it asks."""
        full = urlencode({"project": question.PROJECT, "process": "demo", "id": self.run_id, "task": question.KEY})
        found: dict[str, set[str]] = {}
        here: list[str] = []
        real_get, real_ask = Kept.get, Kept.ask

        def get(kept: Kept[Any], key: Any, fetch: Any, until_read: bool = False) -> Any:
            found[here[0]].add(kept.declared.kind)
            return real_get(kept, key, fetch, until_read)

        def ask(kept: Kept[Any], key: Any, fetch: Any) -> Any:
            found[here[0]].add(kept.declared.kind)
            return real_ask(kept, key, fetch)
        with mock.patch.object(Kept, "get", get), mock.patch.object(Kept, "ask", ask):
            for path in sorted(desk_branches()):
                for target in (path, f"{path}?project={question.PROJECT}", f"{path}?{full}"):
                    here[:] = [target]
                    found[target] = set()
                    status, headers, _ = self.get(target)
                    if status != 200 or not headers.get("content-type", "").startswith("text/html"):
                        del found[target]
        return found

    def test_a_page_keeps_what_it_has_when_a_refresh_fails_and_says_it_could_not_read_when_it_has_nothing(self) -> None:
        pages = self.asked()
        self.assertIn("run.waits", set().union(*pages.values()))  # a walk that reaches none of #820's pages proves little
        failing: set[str] = set()
        real_read = Kept._read

        def read(kept: Kept[Any], key: Any, fetch: Any) -> Any:
            def refused() -> Any:
                raise OSError(CAUSE)
            return real_read(kept, key, refused if kept.declared.kind in failing else fetch)

        broken: dict[str, list[str]] = collections.defaultdict(list)
        tried: set[str] = set()
        with mock.patch.object(Kept, "_read", read):
            for target, kinds in sorted(pages.items()):
                for kind in sorted(kinds):
                    if kind in GAPS and broken[kind]:
                        continue  # a known gap, already shown: its other pages add nothing
                    kept = self.desk.readings.of(kind)
                    self.get(target)  # its readings read, as an open tab's are
                    keys = kept.keys()
                    if not keys or any(kept.peek(k).value is None for k in keys):
                        continue  # nothing came back to hold (a source this box cannot reach)
                    tried.add(kind)
                    failing.add(kind)
                    try:
                        kept.expire(True)  # its refresh is due now, and fails
                        status, _, body = self.get(target)
                        if status != 200 or body.count(CAUSE) != 1:
                            broken[kind].append(f"{target}: an earlier answer held, it answered {status} and said the "
                                                f"cause {body.count(CAUSE)} times (once: its as-of line)")
                        for k in keys:
                            kept.forget(k)  # no answer at all
                        status, _, body = self.get(target)
                        main = body.split("<main", 1)[-1]
                        ways = [h for h in re.findall(r'<a [^>]*href="([^"#]*)', main)
                                if h and urlsplit(h).path != urlsplit(target).path]
                        if CAUSE not in body or not any(w in body for w in NOT_READ) or (status != 200 and not ways):
                            broken[kind].append(f"{target}: no answer, it answered {status} without saying it could "
                                                "not be read, why, and a way out that is not itself")
                    finally:
                        failing.discard(kind)
                        for k in kept.keys():
                            kept.forget(k)  # read afresh by the next page
        for kind in sorted(tried):
            with self.subTest(kind):
                if kind in GAPS:
                    self.assertTrue(broken[kind], f"{kind} now holds on every page: take it out of GAPS")
                else:
                    self.assertEqual(broken[kind], [], f"{kind}: a page that draws it lost its page or its age")


if __name__ == "__main__":
    unittest.main()
