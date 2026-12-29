"""The source adapters (sfactory/endingsources.py): each passes the suite every adapter passes (endingscontract), they
and the catalogue agree, the weekly limit reads in the agent's own words and no code names a limit, and a project's
own catalogue is checked by the same loader and falls back to the factory's.
Run: python3 -m unittest discover -s tests"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import agentresult, causes, endings, endingsources as es, runlog  # noqa: E402
from sfactory.ui import fmt as ui_fmt  # noqa: E402
from sfactory.endingscontract import Case, SourceContract  # noqa: E402
from test_flow import Base, SHOP, make_project  # noqa: E402

LINES = 20
CAT = es.catalogue(Path(""))
TABLE = tomllib.loads(es.HERE.read_text())


def reword(field: str):
    return lambda fact, words: dataclasses.replace(fact, **{field: words})


def placed(fact, path: str):
    return dataclasses.replace(fact, evidence=path)


def agent(how: str, **more) -> es.AgentFact:
    return es.AgentFact("Build", how, LINES, **more)


def check(code: int, how: str = "", **more) -> es.CheckFact:
    return es.CheckFact("Verify", more.pop("check", "tests"), code, more.pop("cls", causes.CHANGE), LINES, how=how,
                        **more)


class Agent(SourceContract, unittest.TestCase):
    core, source, catalogue = endings, es.AgentSource(), CAT
    STREAM = json.dumps({"type": "result", "is_error": True, "result": "the tests would not run"})
    cases = (
        Case("exited", agent("exited", last_words="the tests would not run", fmt="claude-stream"), "agent.exited",
             causes.WORLD, {"step": "Build"}, "the tests would not run", reword("last_words"), placed, STREAM),
        Case("signalled", agent("signalled", last_words="stopping now"), "agent.signalled", causes.WORLD,
             {"step": "Build"}, "stopping now", reword("last_words"), placed),
        Case("over budget", agent("over_budget", minutes="30", stated="out of time"), "agent.over_budget",
             causes.BUDGET, {"step": "Build", "minutes": "30"}, "", reword("stated"), placed),
        Case("no result", agent("no_result", last_words="I am done"), "agent.no_result", causes.CONTRACT,
             {"step": "Build"}, "I am done", reword("last_words"), placed),
        Case("refused", agent("refused", listed="rm -rf build"), "agent.refused", causes.CONTRACT, {"step": "Build"},
             "rm -rf build", reword("listed"), placed, f"{es.LOGGED}rm -rf build\n"),
        Case("changed rules", agent("changed_rules", listed=".factory/flows/x.toml"), "agent.changed_rules",
             causes.CHANGE, {"step": "Build"}, ".factory/flows/x.toml", reword("listed"), placed),
        Case("missing", agent("missing", client="claude"), "agent.missing", causes.CONTRACT,
             {"step": "Build", "client": "claude"}, "", reword("last_words")),
    )


class Script(SourceContract, unittest.TestCase):
    core, source, catalogue = endings, es.ScriptSource(), CAT
    cases = (
        Case("reported", es.ScriptFact("Land", "conflict", causes.CHANGE, LINES, "main moved under the branch"),
             "script.reported", causes.CHANGE, {"step": "Land", "word": "conflict"}, "main moved under the branch",
             reword("line"), placed, "$ land\nmain moved under the branch\n"),
    )


KEPT = "$ make test\nFAIL: test_total\n2 tests failed\n"  # a check's kept output, headed by its command


class Check(SourceContract, unittest.TestCase):
    core, source, catalogue = endings, es.CheckSource(), CAT
    cases = (
        Case("exit 1, named", check(1, line=es.output_words(KEPT)), "check.failed", causes.CHANGE,
             {"step": "Verify", "check": "tests"}, "FAIL: test_total", reword("line"), placed, KEPT),
        Case("exit 1, unnamed", check(1, check="", line="2 tests failed"), "check.failed", causes.CHANGE,
             {"step": "Verify"}, "2 tests failed", reword("line"), placed),
        Case("exit 75", check(causes.TEMPFAIL, cls=causes.WORLD, line="the registry is down"), "check.unavailable",
             causes.WORLD, {"step": "Verify"}, "the registry is down", reword("line"), placed),
        Case("exit -15", check(-15, cls=causes.WORLD, line="terminated"), "check.stopped", causes.WORLD,
             {"step": "Verify"}, "terminated", reword("line"), placed),
        Case("timed out", check(causes.TIMED_OUT, cls=causes.WORLD, line="still running"), "check.timed_out",
             causes.WORLD, {"step": "Verify"}, "still running", reword("line"), placed),
        Case("cost cap", check(0, how="cost_cap", line="spent 12.40"), "check.cost_cap", causes.BUDGET,
             {"step": "Verify"}, "spent 12.40", reword("line")),
    )


class Step(SourceContract, unittest.TestCase):
    core, source, catalogue = endings, es.StepSource(), CAT
    cases = (
        Case("missing file", es.StepFact("Design", "missing_file", causes.CHANGE, LINES, files="design.md",
                                         where="design.md in its folder",
                                         said="Looked for design.md in /outputs/run/design-2."),
             "step.missing_file", causes.CHANGE,
             {"step": "Design", "files": "design.md", "where": "design.md in its folder"},
             "Looked for design.md in /outputs/run/design-2.", reword("said")),
        Case("unprepared", es.StepFact("Build", "unprepared", causes.WORLD, LINES, said="npm ci failed"),
             "step.unprepared", causes.WORLD, {"step": "Build"}, "npm ci failed", reword("said"), placed,
             "$ npm ci\nnpm ci failed\n"),
        Case("no worktree", es.StepFact("Build", "no_worktree", causes.WORLD, LINES), "step.no_worktree",
             causes.WORLD, {"step": "Build"}, "", reword("said")),
        Case("not ready", es.StepFact("Build", "not_ready", causes.CHANGE, LINES, said="the task: no design file"),
             "step.not_ready", causes.CHANGE, {"step": "Build"}, "the task: no design file", reword("said")),
        Case("not caught up", es.StepFact("Build", "not_caught_up", causes.CHANGE, LINES, said="CONFLICT in a.md"),
             "step.not_caught_up", causes.CHANGE, {"step": "Build"}, "CONFLICT in a.md", reword("said")),
        Case("moved head", es.StepFact("Build", "moved_head", causes.CONTRACT, LINES, said="HEAD moved"),
             "step.moved_head", causes.CONTRACT, {"step": "Build"}, "HEAD moved", reword("said")),
        Case("changed the repo", es.StepFact("Report", "changed_repo", causes.CONTRACT, LINES, said="put back: a.md"),
             "step.changed_repo", causes.CONTRACT, {"step": "Report"}, "put back: a.md", reword("said")),
        Case("not committed", es.StepFact("Docs", "not_committed", causes.CHANGE, LINES, said="cannot lock ref"),
             "step.not_committed", causes.CHANGE, {"step": "Docs"}, "cannot lock ref", reword("said")),
        Case("left uncommitted", es.StepFact("Build", "left_uncommitted", causes.CONTRACT, LINES, files="notes.txt"),
             "step.left_uncommitted", causes.CONTRACT, {"step": "Build", "files": "notes.txt"}, "", reword("said")),
        Case("not done", es.StepFact("Deploy", "not_done", causes.WORLD, LINES, said="Not done: held"),
             "step.not_done", causes.WORLD, {"step": "Deploy"}, "Not done: held", reword("said")),
        Case("said failed", es.StepFact("Build", "said_failed", causes.CHANGE, LINES), "step.said_failed",
             causes.CHANGE, {"step": "Build"}, "", reword("said")),
    )

    def test_a_place_with_no_kind_of_its_own_is_refused_where_it_is_built(self):
        """A place that ends a step badly names its own kind first: never the fallback by a `how` no kind has."""
        with self.assertRaisesRegex(ValueError, "no step kind `step.unrecorded`"):
            es.StepFact("Build", "unrecorded", causes.CHANGE, LINES)

    def test_a_missing_file_says_where_it_looked_and_one_recorded_before_reads_as_it_did(self):
        e = es.StepSource().ending(es.StepFact("Build", "missing_file", causes.CHANGE, LINES,
                                               files="build.md, docs/a.md",
                                               where="build.md in its folder and docs/a.md in the repo"))
        self.assertEqual(CAT.sentence(e)[0], "Build did not leave build.md in its folder and docs/a.md in "
                                             "the repo, which it must make.")
        old = es.StepSource().ending(es.StepFact("Build", "missing_file", causes.CHANGE, LINES, files="build.md"))
        self.assertEqual((CAT.sentence(old)[0], "where" in old.names),
                         ("Build did not leave build.md, which it must make.", False))


class Human(SourceContract, unittest.TestCase):
    core, source, catalogue = endings, es.HumanSource(), CAT
    cases = tuple(
        Case(outcome, es.HumanFact("Approve", outcome, LINES, "mind the docs"), kind, "",
             {"step": "Approve"}, "mind the docs", reword("note"))
        for outcome, kind in (("changes", "human.changes"), ("rejected", "human.rejected"),
                              ("approved", "person.noted"))) + (
        Case("stopped past its time", es.HumanFact("Report", "stop", LINES, "long enough", stopped=True),
             "person.stopped", causes.BUDGET, {"step": "Report"}, "long enough", reword("note")),)


class Flow(SourceContract, unittest.TestCase):
    core, source, catalogue = endings, es.FlowSource(), CAT
    INNER = endings.Ending("check.failed", causes.CHANGE, {"step": "Verify", "check": "tests"},
                           endings.Quote("2 tests failed", "command"))
    cases = (
        Case("inner", es.InnerFact("Ship", "Release", INNER), "flow.inner", causes.CHANGE,
             {"step": "Ship", "flow": "Release"}, "", lambda f, w: f),
        Case("refused", es.RunFact("refused", LINES, step=es.THE_RUN, flow="Nightly", said="the switch is off",
                                   cls=causes.CONTRACT), "flow.refused", causes.CONTRACT,
             {"step": es.THE_RUN, "flow": "Nightly"}, "the switch is off", reword("said")),
        Case("move refused", es.RunFact("move_refused", LINES, step="Build", cls=causes.CONTRACT,
                                        said="step `build` is not the open step"), "flow.move_refused",
             causes.CONTRACT, {"step": "Build"}, "step `build` is not the open step", reword("said")),
        Case("unreadable", es.RunFact("unreadable", LINES, cls=causes.CONTRACT, said="bad .factory.toml"),
             "flow.unreadable", causes.CONTRACT, {}, "bad .factory.toml", reword("said")),
        Case("handover", es.RunFact("handover", LINES, step="Hand over", said="see PR 12"), "handover.said", "",
             {"step": "Hand over"}, "see PR 12", reword("said")),
        Case("stopped", es.RunFact("stopped", LINES, who="you", said="not needed"), "run.stopped", "",
             {"who": "you"}, "not needed", reword("said")),
        Case("cost cap", es.RunFact("cost_cap", LINES, said="spent 40.00", cls=causes.BUDGET), "run.cost_cap",
             causes.BUDGET, {}, "spent 40.00", reword("said")),
        Case("unfiled", es.RunFact("unfiled", LINES, count="2", said="the tracker refused", cls=causes.WORLD),
             "run.unfiled", causes.WORLD, {"count": "2"}, "the tracker refused", reword("said")),
    )


class Engine(SourceContract, unittest.TestCase):
    core, source, catalogue = endings, es.EngineSource(), CAT
    cases = (
        Case("silent", es.EngineFact("Build", "silent"), "engine.silent", causes.WORLD, {"step": "Build"}, "",
             lambda f, w: f),
        Case("out of time", es.EngineFact("Build", "out_of_time"), "engine.out_of_time", causes.WORLD,
             {"step": "Build"}, "", lambda f, w: f),
        Case("slept", es.EngineFact("Build", "slept", since="2026-12-21T00:10:00+00:00",
                                    until="2026-12-21T05:40:00+00:00"), "engine.slept", "",
             {"step": "Build", "from": "2026-12-21T00:10:00+00:00"}, "", lambda f, w: f),
        Case("between steps", es.EngineFact("", "between_steps"), "engine.between_steps", causes.WORLD, {}, "",
             lambda f, w: f),
    )


class EngineFailures(unittest.TestCase):
    def test_a_failure_of_no_known_type_is_the_fallback_with_the_step_named_and_permanent_is_the_contract(self):
        for permanent, cls in ((False, causes.WORLD), (True, causes.CONTRACT)):
            e = es.EngineSource().ending(es.EngineFact("Build", "unknown", permanent=permanent))
            self.assertEqual((e.kind, e.cls, dict(e.names)), (endings.FALLBACK, cls, {"step": "Build"}))
        self.assertEqual(CAT.sentence(e)[0], "Build ended badly, and how was not recorded.")


class Operator(SourceContract, unittest.TestCase):
    core, source, catalogue = endings, es.OperatorSource(), CAT
    cases = (
        Case("not done", es.OperatorFact("Try the run again", "the worktree is gone", LINES), "support.not_done", "",
             {"operation": "Try the run again"}, "the worktree is gone", reword("says")),
    )


class TheyAgree(unittest.TestCase):
    def test_every_kind_an_adapter_declares_is_in_the_catalogue(self):
        for source in es.SOURCES:
            for kind in source.kinds:
                with self.subTest(kind):
                    self.assertIn(kind, CAT.entries)

    def test_every_kind_of_the_file_is_an_adapters_but_the_cores_and_the_signals(self):
        declared = {kind for source in es.SOURCES for kind in source.kinds}
        for raw in TABLE["kind"]:
            if raw.get("by") == "core" or raw["source"] == "signal":
                continue
            with self.subTest(raw["id"]):
                self.assertIn(raw["id"], declared)

    def test_one_end_told_two_ways_is_one_record_whose_first_part_decides(self):
        """A step that failed two ways at once (its HEAD moved and its check failed): one record, the first part's
        kind and class, the rest told as `also`, its names given to every part."""
        moved = es.StepSource().ending(es.StepFact("Build", "moved_head", causes.CONTRACT, LINES, said="HEAD moved"))
        unmet = es.CheckSource().ending(check(1, line="2 tests failed"))
        one = es.compose([moved, None, unmet], asked="")
        assert one is not None
        self.assertEqual((one.kind, one.cls, [a.kind for a in one.also]), ("step.moved_head", causes.CONTRACT,
                                                                           ["check.failed"]))
        told = CAT.told(one)
        self.assertEqual(told.also, ("At Verify, the check “tests” was not met.",))
        self.assertIsNone(es.compose([None, None]))

    def test_every_adapter_is_in_sources_once(self):
        self.assertEqual(len({type(s) for s in es.SOURCES}), len(es.SOURCES))
        self.assertEqual(sum(len(s.kinds) for s in es.SOURCES), len(es.BY_KIND))


class TheWeeklyLimit(unittest.TestCase):
    """The ask's example: the agent's own words carry the limit; nothing in the code names one."""

    SAID = "You've hit your weekly limit · resets Dec 29 at 11am (Asia/Jerusalem)"

    def setUp(self):
        tz = mock.patch.dict(os.environ, {"TZ": "UTC"})
        tz.start()
        self.addCleanup(lambda: (tz.stop(), time.tzset()))
        time.tzset()

    def test_a_claude_stream_ending_on_the_limit_reads_in_its_own_words(self):
        stream = "\n".join((json.dumps({"type": "system", "subtype": "init", "session_id": "s-1"}),
                            json.dumps({"type": "result", "subtype": "success", "is_error": True,
                                        "result": self.SAID})))
        read = agentresult.read("claude-stream", stream)
        self.assertEqual(read.last_words, self.SAID)
        e = es.AgentSource().ending(es.AgentFact("Build", "exited", LINES, last_words=read.last_words,
                                                 fmt="claude-stream"))
        later = dt.datetime(2026, 12, 27, 17, 28, tzinfo=dt.UTC).isoformat()
        told = CAT.told(e, endings.Next("again_running", at=later), when=lambda iso: ui_fmt.instant(iso, dt.UTC))
        self.assertEqual(told.text(), "\n".join((
            "! Stopped: Build stopped by something outside the change.",
            f"The agent's last words: “{self.SAID}”",
            "Started again at Sun 27 Dec 17:28; it is running. Nothing for you to do.")))

    # a tracker's own HTTP rate limits (its 429 and Retry-After: tasks/, atonce.py) are not an ending: what pacing
    # writes to a tracker names is not what ends a step
    TRACKERS = ("plugins/factory/sfactory/tasks/", "plugins/factory/sfactory/atonce.py")

    def test_no_code_names_a_limit_and_no_kind_holds_one(self):
        words = re.compile(r"weekly limit|usage limit|rate limit", re.I)
        for top in (ROOT / "plugins", ROOT / "engine" / "engine"):
            for path in top.rglob("*.py"):
                if "tests" in path.parts or str(path.relative_to(ROOT)).startswith(self.TRACKERS):
                    continue
                with self.subTest(str(path.relative_to(ROOT))):
                    self.assertIsNone(words.search(path.read_text(errors="replace")))
        self.assertFalse([k for k in CAT.entries if "limit" in k])


class AProjectsCatalogue(Base):
    """A project's own `<sdlc dir>/endings.toml`: checked strictly by `factory sdlc check`; every other reader tells
    with the factory's table when it cannot be used."""

    def project_with(self, text: str) -> Path:
        repo = make_project(self.base / f"p{len(text)}", {})
        own = repo / ".factory" / es.PROJECT_FILE
        own.parent.mkdir(parents=True, exist_ok=True)
        own.write_text(text)
        return repo

    def test_a_broken_file_is_named_strictly_and_falls_back_elsewhere(self):
        for text, said in (('[[kind]]\nid = "check.failed"\nsource = "agent"\n', "may change only"),
                           ('[[kind]]\nid = "deploy.held"\nsource = "command"\nnames = ["step"]\ntone = "stopped"\n'
                            'says = "{step} waits for {window}."\n', "does not declare"),
                           ("[[kind]\n", "")):
            with self.subTest(said or "does not parse"):
                repo = self.project_with(text)
                with self.assertRaises(endings.CatalogueError) as raised:
                    es.catalogue(repo, strict=True)
                self.assertIn(es.PROJECT_FILE, str(raised.exception))
                self.assertIn(said, str(raised.exception))
                with self.assertLogs(es.log, "WARNING"):
                    es._broken_once.cache_clear()
                    cat = es.catalogue(repo)
                self.assertEqual(cat.entries["check.failed"].says, CAT.entries["check.failed"].says)

    def test_a_project_kind_renders_through_the_reader(self):
        repo = self.project_with('[[kind]]\nid = "deploy.held"\nsource = "command"\nnames = ["step"]\n'
                                 'tone = "stopped"\nsays = "{step} waits for the deploy window."\n'
                                 'sample = { step = "Ship" }\n')
        run = runlog.start(SHOP, str(repo), "feature")
        row = runlog.begin(run.id, "design")
        runlog.end(run.id, "failed", cause=causes.WORLD, ending=endings.Ending("deploy.held", causes.WORLD,
                                                                                {"step": "Ship"}))
        told = runlog.why(runlog.get(run.id), row.seq, when=str)
        assert told is not None
        self.assertEqual((told.sentence, told.fell_back), ("Ship waits for the deploy window.", False))

    def test_a_run_whose_worktree_is_gone_is_told_in_its_projects_words(self):
        """The reader finds the project's catalogue in the project's checkout (endingsources.home), never in the
        run's worktree, which goes when the run ends: a reworded kind reads the same before and after."""
        repo = self.project_with('[[kind]]\nid = "check.failed"\nsays = "At {step}, a check we keep was not met."\n')
        worktree = self.base / "run-tree"
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(worktree)], cwd=repo, check=True)
        run = runlog.start(SHOP, str(worktree), "feature")
        row = runlog.begin(run.id, "design")
        runlog.end(run.id, "failed", cause=causes.CHANGE, ending=es.CheckSource().ending(check(1)))
        runlog.finish(run.id, "failed")
        before = runlog.why(runlog.get(run.id), row.seq, when=str)
        subprocess.run(["git", "worktree", "remove", "--force", str(worktree)], cwd=repo, check=True)
        es._home.cache_clear()  # a new reader, as a later page is: it finds the checkout again, the worktree gone
        with mock.patch.object(es, "_home", wraps=lambda project, root: repo if project == SHOP else Path(root)):
            after = runlog.why(runlog.get(run.id), row.seq, when=str)
        assert before is not None and after is not None
        self.assertEqual(before.sentence, "At Verify, a check we keep was not met.")
        self.assertEqual(after.sentence, before.sentence)


if __name__ == "__main__":
    unittest.main()
