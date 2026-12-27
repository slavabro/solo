"""The review gate only reports, and its report is data built by code: `review.json` (sfactory/lenses.py `REPORT`) is
written by `factory lenses --report` from each planned lens's answer file, after the step's check (`factory lenses
--check-lens`, the block's default) held every lens the plan runs to an answer, so a gate that falls short goes back to
its own session as any failing check does, by any executor. The bar step after it (`factory step bar`) holds the report
to the bar: findings at it go back to the build through its `on_fail`, and when the same findings come back after a
build the person decides at the merge question. The factory renders the PR's block; no markdown an agent wrote is
parsed. And the principle the order keeps: every head the merge question is asked about passed review and CI as it is.
Seen live (24 Dec): the gate said done 146 s in, "before any lens reported"; the same day a blocking fix the gate made
went to main unread.
Run: python3 -m unittest discover -s tests -p 'test_gate_contract.py'"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "factory"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sfactory import brief, flow, lenses, outputs, runlog  # noqa: E402
from test_reentry import Session  # noqa: E402

FINDING = {"lenses": ["code"], "severity": "major", "place": "engine/flows.py", "finding": "a hang could end interrupted",
           "fix": "count only a sleep after the last beat"}
MINOR = {**FINDING, "lenses": ["testing"], "severity": "minor", "place": "tests/x.py", "finding": "a nit", "fix": ""}
REPORTED = {
    "head": "abc1234", "base": "def5678", "review": "full", "why": "this is the first review",
    "lenses": [{"name": "code", "reported": True, "attempt": 1}, {"name": "architect", "reported": True, "carried": True,
                                                                  "attempt": 1},
               {"name": "designer", "reported": True}, {"name": "testing", "reported": True}],
    "findings": [FINDING, MINOR],
}
CLEAN = {**REPORTED, "findings": [MINOR]}


def of_head(repo: Path, report: dict) -> dict:
    """The report as the gate writes it: of the head it read (its check holds the work to it)."""
    return {**report, "head": outputs.head(repo)[:7]}


EARLY = {"lenses": [{"name": "code", "reported": False, "why": "launched, no answer yet"},
                    {"name": "architect", "reported": False}], "findings": []}


class Contract(unittest.TestCase):
    def test_an_answer_off_its_shape_is_named(self):
        said = lenses.answer_problems({"findings": [{"severity": "high", "place": ""}]})
        for part in ("`severity` is one of", "`place` says it", "`finding` says it", "`looked_at` says"):
            self.assertTrue(any(part in line for line in said), (part, said))
        self.assertEqual(lenses.answer_problems({"findings": [], "looked_at": "the diff"}), [])
        self.assertIn("`findings` is a list", lenses.answer_problems({"findings": "none"})[0])

    def test_the_bar_splits_the_findings_and_always_holds_blocking(self):
        self.assertEqual(lenses.bar_of("major"), ("blocking", "major"))
        self.assertEqual(lenses.bar_of(""), ("blocking",))
        self.assertEqual(lenses.at_bar(REPORTED, ("blocking", "major")), [FINDING])
        self.assertEqual(lenses.below_bar(REPORTED, ("blocking", "major")), [MINOR])
        self.assertEqual(lenses.lines([FINDING, MINOR]), [
            "- [code, major] `engine/flows.py`: a hang could end interrupted. Fix: count only a sleep after the last beat.",
            "- [testing, minor] `tests/x.py`: a nit."])

    def test_the_block_is_rendered_from_the_report_alone(self):
        block = lenses.render(REPORTED, ("blocking", "major"), ran_at={"code": 1, "architect": 1})
        self.assertTrue(block.startswith("## Review gate\n\nReviewed `abc1234` against `def5678`. Full, because this is "
                                         "the first review. The bar: every finding in the change, and blocking, "
                                         "major anywhere."), block)
        for line in ("- code: ran at attempt 1: 1 finding (0 blocking, 1 major, 0 minor)",
                     "- architect: carried forward from attempt 1: no findings",
                     "Request changes: findings at the bar remain.", "### At the bar", "### Left, filed",
                     "- [testing, minor] `tests/x.py`: a nit."):
            self.assertIn(line, block)
        self.assertIn("Approve: no finding at the bar.", lenses.render(CLEAN, ("blocking", "major")))

    def test_which_attempt_each_lens_ran_at_comes_from_the_run_not_the_report(self):
        # the report says what each lens found; when it ran is the run's record: an agent's `attempt` is not read
        block = lenses.render(REPORTED, ("blocking", "major"), ran_at={"code": 2, "architect": 1})
        self.assertIn("- code: ran at attempt 2: 1 finding", block)
        self.assertIn("- architect: carried forward from attempt 1: no findings", block)
        bare = lenses.render(REPORTED, ("blocking", "major"))  # outside a run: no attempts to name
        self.assertIn("- code: ran: 1 finding", bare)
        self.assertIn("- architect: carried forward: no findings", bare)
        self.assertEqual(lenses.ran_at([(1, REPORTED), (2, {**REPORTED, "lenses": [
            {"name": "code", "reported": True}, {"name": "architect", "reported": True, "carried": True}]})]),
            {"code": 2, "designer": 1, "testing": 1})  # architect never ran in these: it carries no attempt

    def test_a_reason_that_ends_its_sentence_is_not_given_a_second_period(self):
        block = lenses.render({**REPORTED, "review": "incremental", "why": "the build moved forward."}, ("blocking",))
        self.assertIn("Incremental, because the build moved forward. The bar", block)

    def test_a_finding_in_the_change_is_at_the_bar_whatever_its_severity(self):
        # the files the change touched are fixed in the change; outside them, the bar's severities still go back
        ours = {**MINOR, "scope": lenses.CHANGE}
        theirs = {**MINOR, "place": "tests/y.py", "scope": lenses.OUTSIDE}
        broken = {**FINDING, "scope": lenses.OUTSIDE}
        report = {**REPORTED, "findings": [ours, theirs, broken]}
        self.assertEqual(lenses.at_bar(report, ("blocking", "major")), [ours, broken])
        self.assertEqual(lenses.below_bar(report, ("blocking", "major")), [theirs])

    def test_a_place_is_read_as_paths_whatever_the_reviewer_wrote_around_them(self):
        self.assertEqual(lenses.places("engine/a.py:512 versus engine/b.py:283-290"), ["engine/a.py", "engine/b.py"])
        self.assertEqual(lenses.places("`engine/a.py` sweep (may_begin)"), ["engine/a.py"])
        self.assertEqual(lenses.places("./tests/t.py:~401"), ["tests/t.py"])
        self.assertEqual(lenses.places("the whole design"), [])

    def test_the_files_a_finding_names_decide_its_scope_from_the_diff(self):
        changed = {"a.py", "new.py", "gone.py"}
        known = {"a.py", "new.py", "old.py"}

        def scope(place: str) -> str:
            return lenses.scope_of({"place": place}, changed, known)
        self.assertEqual(scope("a.py:11"), lenses.CHANGE)  # a file the change touched
        self.assertEqual(scope("a.py"), lenses.CHANGE)  # with no line
        # a line decides nothing: reviewers count lines in the diff's own text as often as in the file (seen live, 27
        # Dec: `evalselect.py:604-613` for a new file of 86 lines, sent outside the change that wrote it)
        self.assertEqual(scope("new.py:604-613"), lenses.CHANGE)
        self.assertEqual(scope("a.py:40"), lenses.CHANGE)
        self.assertEqual(scope("gone.py:3"), lenses.CHANGE)  # a deleted file is the change's
        self.assertEqual(scope("old.py:3"), lenses.OUTSIDE)  # a file the change did not touch
        self.assertEqual(scope("old.py:3; a.py:12"), lenses.CHANGE)  # any file of the change is enough
        self.assertEqual(scope("the error handling"), lenses.CHANGE)  # no path code can read: never left unread
        self.assertEqual(scope("nothere.py:3"), lenses.CHANGE)  # a path the repo does not hold: no reading

    def test_the_change_is_read_from_git_as_the_paths_it_touched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def git(*args: str) -> str:
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=root,
                                      check=True, capture_output=True, text=True).stdout.strip()
            git("init", "-q", "-b", "main")
            for name in ("kept.py", "edited.py", "gone.py"):
                (root / name).write_text("one\n")
            git("add", "."), git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD")
            (root / "edited.py").write_text("two\n"), (root / "new.py").write_text("x\n"), (root / "gone.py").unlink()
            git("add", "-A"), git("commit", "-qm", "change")
            head = git("rev-parse", "HEAD")
            self.assertEqual(lenses.touched(root, base, head), {"edited.py", "new.py", "gone.py"})
            self.assertIsNone(lenses.touched(root, "no-such-commit", head))
            report = {"base": base, "head": head, "findings": [{"place": "new.py:900"}, {"place": "kept.py:1"}]}
            self.assertEqual([f["scope"] for f in lenses.scoped(report, root)["findings"]], [lenses.CHANGE, lenses.OUTSIDE])

    def test_findings_left_open_at_the_bar_lead_the_block(self):
        block = lenses.render(REPORTED, ("blocking", "major"), open_at_bar=True)
        self.assertLess(block.index("**Open at the bar:**"), block.index("**Lenses:**"))
        self.assertLess(block.index("`engine/flows.py`"), block.index("**Lenses:**"))
        self.assertNotIn("### At the bar", block)


class WithFactory(Session):
    """A session whose step commands and checks run `factory` from this checkout."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"PATH": f"{ROOT / 'home' / 'bin'}{os.pathsep}{os.environ['PATH']}"})
        env.start()  # the check is `factory lenses`, from this checkout
        self.addCleanup(env.stop)


class GateStep(WithFactory):
    """Through the real flow: the shipped gate step (`factory:review-code`) is planned by code before its agent starts,
    and after the agent says it is done its check holds every planned lens to an answer, then code builds the report.
    A lens the agent never launched goes back to the same session by name; no prose the agent wrote is read."""

    def gate(self, answered: bool, block: str = "## Review gate\n\nAll four lenses reported.\n") -> tuple[str, dict, dict]:
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        began = flow.begin(self.p, run_id, "gate")
        self.assertTrue(began["ok"], began)
        out = Path(began["out"])
        (out / "review-gate.md").write_text(block)
        plan = json.loads((out / lenses.PLAN).read_text())  # written by the step's `before`, never by the agent
        if answered:
            for e in plan["lenses"]:
                Path(e["answer"]).write_text(json.dumps({"findings": [FINDING] if e["name"] == "code" else [],
                                                         "looked_at": "the diff"}))
        return run_id, plan, flow.check(self.p, run_id, "gate")

    def test_the_gate_has_its_plan_and_checks_by_its_block_whatever_flow_runs_it(self):
        entry = {e["id"]: e for e in flow.plan(self.p, "gate")}["gate"]
        self.assertEqual([a["run"] for a in entry["before"]], ['factory lenses --plan "$FACTORY_OUT"'])
        self.assertEqual([a["run"] for a in entry["after"]], ['factory lenses --check-lens "$FACTORY_OUT"',
                                                              'factory lenses --report "$FACTORY_OUT"'])
        self.assertIn(lenses.REPORT, entry["makes"])

    def test_a_gate_whose_lenses_did_not_answer_goes_back_to_its_session_naming_them(self):
        _, plan, checked = self.gate(False)  # the prose says all is well; no lens answered
        self.assertFalse(checked["ok"])
        for name in sum(plan["batches"], []):
            self.assertIn(f"{name}: no answer at", checked["feedback"])

    def test_a_gate_whose_every_lens_answered_ends_ok_with_the_report_code_built(self):
        run_id, plan, checked = self.gate(True)
        self.assertTrue(checked["ok"], checked)
        self.assertTrue(flow.end(self.p, run_id, "gate", "ok", checked=True)["ok"])
        self.assertEqual(runlog.get(run_id).steps[-1].result, "ok")
        report = json.loads((outputs.folder(run_id, "gate", 1) / lenses.REPORT).read_text())
        self.assertEqual([e["name"] for e in report["lenses"]], [e["name"] for e in plan["lenses"]])
        self.assertEqual([(f["lenses"], f["place"]) for f in report["findings"]], [(["code"], FINDING["place"])])

    def test_the_report_says_where_each_finding_is_from_the_diff_the_lenses_read(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\ny = 2\n"})
        began = flow.begin(self.p, run_id, "gate")
        out = Path(began["out"])
        (out / "review-gate.md").write_text("## Review gate\n")
        said = [{**FINDING, "place": "code.py:2", "finding": "on the change"},
                {**FINDING, "place": ".factory.toml:1", "finding": "on a file the change left alone"},
                {**FINDING, "place": "the whole change", "finding": "no place code can read"}]
        for e in json.loads((out / lenses.PLAN).read_text())["lenses"]:
            Path(e["answer"]).write_text(json.dumps({"findings": said if e["name"] == "code" else [],
                                                     "looked_at": "the diff"}))
        self.assertTrue(flow.check(self.p, run_id, "gate")["ok"])
        report = json.loads((out / lenses.REPORT).read_text())
        self.assertEqual({f["finding"]: f["scope"] for f in report["findings"]},
                         {"on the change": lenses.CHANGE, "on a file the change left alone": lenses.OUTSIDE,
                          "no place code can read": lenses.CHANGE})


class Bar(WithFactory):
    """Through the real flow: the bar step holds the gate's report to the bar. Findings at it fail it, and its `on_fail`
    sends them back to the build, listed; when the same come back after a build it passes with them open at the head
    of the block, and the run goes on to the merge question. It renders the block and what is left, and changes nothing."""

    def reviewed(self, run_id: str, report: dict) -> dict:
        began = flow.begin(self.p, run_id, "gate")
        self.assertTrue(began["ok"], began)
        (Path(began["out"]) / lenses.REPORT).write_text(json.dumps(of_head(self.repo, report)))
        self.assertTrue(flow.end(self.p, run_id, "gate", "ok", checked=True)["ok"])  # the report as given, not built
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "bar")
        return flow.execute(self.p, run_id, "bar")

    def kept(self, run_id: str, name: str) -> str:
        row = [s for s in runlog.get(run_id).steps if s.step == "bar"][-1]
        return (outputs.folder(run_id, "bar", row.attempt) / name).read_text()

    def left(self, run_id: str) -> list[list[str]]:
        """The finding lines of each task the bar kept for later (tasks.json), as one title of the run says them."""
        kept = json.loads(self.kept(run_id, "tasks.json"))["tasks"]
        self.assertTrue(all(t["title"].startswith("Left by the review of ") for t in kept), kept)
        self.assertTrue(all(t["body"].endswith(f"Left by the review of run `{run_id}`.\n") for t in kept), kept)
        return [t["body"].split("\n\n")[0].splitlines() for t in kept]

    def test_nothing_at_the_bar_passes_and_renders_the_block_and_what_is_left(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        done = self.reviewed(run_id, CLEAN)
        self.assertTrue(done["ok"], done)
        self.assertEqual(self.kept(run_id, "review-gate.md"),  # each lens that ran, at the gate's one attempt
                         lenses.render(of_head(self.repo, CLEAN), ("blocking", "major"),
                                       ran_at={"code": 1, "designer": 1, "testing": 1}))
        self.assertEqual(self.left(run_id), [lenses.lines([MINOR])])
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "approve-merge")

    def test_findings_at_the_bar_go_back_to_the_build_once_and_what_the_next_review_holds_goes_to_the_person(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        done = self.reviewed(run_id, REPORTED)  # the first time: the send back names the findings for the build
        self.assertFalse(done["ok"])
        said = done["hooks"][-1]["excerpt"]
        self.assertIn("1 finding at the review's bar (in the change, or blocking, major)", said)
        self.assertIn("`engine/flows.py`: a hang could end interrupted", said)
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "build")
        self.agent(run_id, "build", **{"code.py": "x = 2\n"})
        # the next review words it otherwise and finds one more: the build has answered once, so the person decides
        reworded = {**FINDING, "finding": "an interrupted end can follow a hang", "place": "engine/flows.py:3"}
        more = {**REPORTED, "findings": [reworded, {**FINDING, "place": "engine/other.py", "finding": "new"}, MINOR]}
        done = self.reviewed(run_id, more)
        self.assertTrue(done["ok"], done)
        self.assertIn("still open after the build answered the review", done["outputs"]["summary"])
        self.assertTrue(self.kept(run_id, "review-gate.md").startswith("## Review gate\n\n**Open at the bar:**"))
        self.assertEqual(self.left(run_id), [lenses.lines([MINOR])])  # only what is outside the change and below
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "approve-merge")
        self.assertNotEqual(runlog.get(run_id).steps[-1].result, "failed")

    def test_after_the_person_sends_the_work_back_the_bar_may_send_back_once_more(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        self.assertFalse(self.reviewed(run_id, REPORTED)["ok"])  # once, back to the build
        self.agent(run_id, "build", **{"code.py": "x = 2\n"})
        self.assertTrue(self.reviewed(run_id, REPORTED)["ok"])  # open, to the person
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "approve-merge")
        flow.answer(self.p, run_id, "approve-merge", "changes", who="p", person=True, note="handle the hang")
        self.agent(run_id, "build", **{"code.py": "x = 3\n"})
        done = self.reviewed(run_id, REPORTED)  # new work since the person's answer: one way back again
        self.assertFalse(done["ok"])
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "build")  # not a question to the person
        self.agent(run_id, "build", **{"code.py": "x = 4\n"})
        self.assertTrue(self.reviewed(run_id, REPORTED)["ok"])
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "approve-merge")

    def test_a_minor_finding_on_the_changes_own_lines_goes_back_and_one_elsewhere_is_left(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        ours = {**MINOR, "place": "code.py:1", "finding": "name x for what it holds", "scope": lenses.CHANGE}
        theirs = {**MINOR, "scope": lenses.OUTSIDE}
        done = self.reviewed(run_id, {**CLEAN, "findings": [ours, theirs]})
        self.assertFalse(done["ok"])
        self.assertIn("`code.py:1`: name x for what it holds", done["hooks"][-1]["excerpt"])
        self.assertEqual(self.left(run_id), [lenses.lines([theirs])])

    def test_the_block_names_the_attempt_each_lens_ran_at_from_the_runs_record(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        first = {**REPORTED, "lenses": [{"name": n, "reported": True} for n in ("code", "architect", "testing")]}
        self.assertFalse(self.reviewed(run_id, first)["ok"])  # at the bar: back to the build
        self.agent(run_id, "build", **{"code.py": "x = 2\n"})
        again = {**CLEAN, "lenses": [{"name": "code", "reported": True, "attempt": 1},  # the agent's word is not read
                                     {"name": "architect", "reported": True, "carried": True},
                                     {"name": "testing", "reported": True, "carried": True}]}
        done = self.reviewed(run_id, again)
        self.assertTrue(done["ok"], done)
        block = self.kept(run_id, "review-gate.md")
        self.assertIn("- code: ran at attempt 2: no findings", block)
        self.assertIn("- architect: carried forward from attempt 1: no findings", block)


class MergeBrief(WithFactory):
    """The merge question says how many of the gate's lenses reported, from the report the gate kept."""

    def test_the_gate_line_counts_the_lenses_that_reported_and_the_findings(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        began = flow.begin(self.p, run_id, "gate")
        (Path(began["out"]) / lenses.REPORT).write_text(json.dumps(REPORTED))
        flow.end(self.p, run_id, "gate", "ok", checked=True)
        run = runlog.get(run_id)
        view = brief.FACTS["tests_ci"](rec=brief.record(run), run=run, plan=flow.plan(self.p, "gate"),
                                       kept=brief._kept(self.p, run))  # the Tests and CI view of the merge's brief
        self.assertIn("- Review gate: 4 of 4 lenses reported (code, architect, designer, testing); findings: 1 major, "
                      "1 minor", view["text"])

    def test_a_gate_line_says_which_lenses_did_not_report(self):
        self.assertEqual(brief.gate_line(EARLY), "Review gate: 0 of 2 lenses reported; no report from code, architect; "
                                                 "no findings")


class NoProseIsParsed(unittest.TestCase):
    """The principle: the factory reads the gate's typed report, and nothing parses the markdown an agent wrote."""

    def test_the_markdown_readers_and_the_gate_special_cases_are_gone(self):
        for module, names in ((lenses, ("reports", "unreported", "bar_fixes", "unread", "gate_problem", "GATE_BLOCK",
                                        "check_report", "report_problems", "report_shape")),
                              (flow, ("gate_contract", "gate_again"))):
            for name in names:
                self.assertFalse(hasattr(module, name), f"{module.__name__}.{name}")
        agent = (ROOT / "engine" / "engine" / "activities" / "agent.py").read_text()
        self.assertNotIn("_gate_broken", agent)


if __name__ == "__main__":
    unittest.main()
