"""The flows that ask the principal to approve a design or a merge write the report first: one visual page, `brief.html`,
made by the step `factory:report` (skill `report`, a `read_only` block) from the facts its step gives it as inputs,
checked to draw, and shown by the approval that follows it."""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "factory"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sfactory import config, flow, outputs, runlog, sdlc  # noqa: E402
from shipped import shipped_project  # noqa: E402
from test_flow import make_project, told  # noqa: E402

DELIVERS = {"factory:design-task", "factory:implement-feature"}
MAKES = ["brief.html", "finding.txt"]
CHECK = 'factory page check "$FACTORY_OUT"'
PAGE = '<!doctype html><meta name="viewport" content="width=device-width"><p>Export the table</p>'
SKILL = ROOT / "plugins" / "factory" / "skills" / "report" / "SKILL.md"


class ReportSteps(unittest.TestCase):
    def flows(self):
        return {pid: sdlc.shipped(pid) for pid in sdlc.action_flows()}  # whole: a variant is a patch

    def resolved(self, step):
        project = shipped_project()
        return {k: v for k, (v, _) in sdlc.resolve(step, project.blocks["factory:report"], project.catalog).items()}

    def test_a_bare_report_step_makes_the_page_and_the_ask_and_checks_that_the_page_draws(self):
        found = self.resolved({"id": "report", "block": "factory:report"})
        self.assertEqual(found["makes"], MAKES)
        self.assertEqual([h["run"] for h in found["after"]], [CHECK])

    def test_every_approval_of_a_task_flow_has_a_report_written_since_the_last_approval(self):
        checked = 0
        blocks = sdlc.factory_blocks()
        pages = {ref for ref, b in blocks.items() if "brief.html" in b.defaults.get("makes", [])}
        self.assertIn("factory:report", pages)
        self.assertFalse({"factory:design-brief", "factory:merge-brief"} & set(blocks))  # the code pages are gone
        self.assertEqual([ref for ref in sorted(pages) if not blocks[ref].read_only], [])  # each only looks and reports
        for name, flow in self.flows().items():
            blocks = [s["block"] for s in flow["steps"]]
            if not DELIVERS & set(blocks) or not pages & set(blocks):
                continue  # a flow that shows no page asks by the review alone (quick-change: test_delivery_flow.py)
            wrote = False
            for step in flow["steps"]:
                if step["block"] in pages:
                    wrote = True
                elif step["block"] == "factory:approve":
                    self.assertTrue(wrote, f"{name}: the approval '{step['id']}' comes before any report is written for it")
                    wrote = False
                    checked += 1
        self.assertGreaterEqual(checked, 6)  # three flows, a design and a merge approval each

    def test_a_report_step_makes_the_page_and_the_next_approval_shows_it(self):
        seen = 0
        blocks = sdlc.factory_blocks()
        pages = {ref for ref, b in blocks.items() if "brief.html" in b.defaults.get("makes", [])}
        self.assertTrue(blocks["factory:report"].read_only)  # it only looks and reports: its page, nothing in the repo
        for name, flow in self.flows().items():
            steps = flow["steps"]
            for i, step in enumerate(steps):
                if step["block"] not in pages:
                    continue
                where = f"{name}.{step['id']}"
                self.assertEqual(blocks[step["block"]].defaults["makes"], MAKES, where)
                self.assertEqual([h["run"] for h in self.resolved(step)["after"]], [CHECK], where)
                approval = next(s for s in steps[i + 1:] if s["block"] == "factory:approve")
                self.assertIn({"from": step["id"], "file": "brief.html"}, approval.get("review", {}).get("files", []),
                              f"{where}: the approval '{approval['id']}' does not show the page")
                seen += 1
        self.assertGreaterEqual(seen, 2)  # the design approval and the merge approval of feature delivery

    def test_both_approvals_of_feature_delivery_and_the_flows_it_extends_to_run_the_report_with_their_facts(self):
        """Each approval of feature delivery, and of every flow that extends it, is reached through a `factory:report`
        step whose every input resolves to a step of that flow (or a source): the design's `looks`; the merge's looks,
        evals, the review and the patch; design to main, which skips look, evals and the bar, its patch. No checks: the
        merge question no longer waits for the full tests, which run at landing."""
        project = shipped_project()
        pids = ["feature-delivery", *sorted(f.stem for f in (ROOT / "plugins/factory/sdlc/flows").glob("*.json")
                                            if json.loads(f.read_text()).get("extends") == "feature-delivery")]
        self.assertLessEqual({"design-to-main", "quality-fix"}, set(pids))
        want = {"report": ["looks"], "report-merge": ["looks", "evals", "review", "diff"]}
        for pid in pids:
            with self.subTest(flow=pid):
                entries = flow.plan(project, pid)
                ids = [e["id"] for e in entries]
                by = {e["id"]: e for e in entries}
                for step, names in want.items():
                    if pid == "design-to-main" and step == "report-merge":
                        names = ["diff"]
                    entry = by[step]
                    self.assertEqual((entry["block"], entry["kind"], entry["read_only"]), ("factory:report", "agent", True))
                    self.assertEqual(list(entry["inputs"]), names)
                    for name, item in entry["inputs"].items():
                        if sdlc.input_kind(item) == "from":
                            self.assertIn(item["from"], ids[:ids.index(step)], f"{pid}.{step}: {name}")
                    self.assertEqual(entry["inputs"].get("diff", {"source": "diff"}), {"source": "diff"})
                    asker = next(e for e in entries[ids.index(step) + 1:] if e["block"] == "factory:approve")
                    self.assertIn({"from": step, "file": "brief.html"}, asker["review"]["files"])
                self.assertNotIn("checks", by["report-merge"]["inputs"])
                self.assertIn("they run at landing", by["report-merge"]["instructions"])

    def test_the_shipped_flows_load_without_a_problem_about_the_report(self):
        project = shipped_project()
        about = [p for p in project.report.errors if "report" in p or "brief" in p]
        self.assertEqual(about, [])

    def test_the_skill_asks_for_the_ask_and_its_data_and_fixes_no_template(self):
        text = SKILL.read_text()
        for need in ("`brief.html`", "`finding.txt`", "What is asked, first", "main considerations", "Show the data",
                     "Do not explain the answers", "First view", "`factory page style`", "factory page check",
                     "The files the step requires win"):
            self.assertIn(need, text, need)
        self.assertIn("Your facts are your inputs", text)  # read from its inputs, not looked up
        self.assertIsNone(re.search(r"factory:\w+-brief", text))  # no page made by code beside it
        for gone in ("factory report write", "JSON", "what is the decision", "each way cost", "template",
                     "`factory task show`"):
            self.assertNotIn(gone, text)
        self.assertNotIn("## Verdict", text)  # no fixed heading list: the agent shapes the page to the task


class ReportStepRun(unittest.TestCase):
    """A bare report step through a run, with this checkout's `factory` first on PATH: no agent, no model call."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        bin_dir = base / "bin"
        bin_dir.mkdir()
        factory = bin_dir / "factory"
        factory.write_text(f'#!/bin/sh\nPYTHONPATH="{ROOT / "plugins" / "factory"}" exec "{sys.executable}" -m sfactory "$@"\n')
        factory.chmod(0o755)
        env = mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(base / "state"),
                                           "PATH": f"{bin_dir}:{os.environ['PATH']}"})
        env.start()
        self.addCleanup(env.stop)
        process = {"name": "Show", "description": "Show a page.", "triggers": [{"manual": True}],
                   "steps": [{"id": "report", "block": "factory:report", "stage": "Show"}]}
        self.repo = make_project(base, {"show": process})

    def begin(self, project):
        run = runlog.start("local/shop", str(self.repo), "show")
        began = flow.begin(project, run.id, "report")
        self.assertTrue(began["ok"], began)
        out = Path(began["out"])
        (out / "finding.txt").write_text("Approve the export of the table.\n")
        return run, out

    def test_a_page_that_would_not_draw_goes_back_and_a_sound_one_ends_the_step_with_both_files_kept(self):
        with flow.at_ref(self.repo, config.Revision("origin/main", "")) as p:
            run, out = self.begin(p)
            (out / "brief.html").write_text(PAGE + "<script>x()</script>")
            sent_back = flow.check(p, run.id, "report", attempt=1)
            self.assertFalse(sent_back["ok"])
            self.assertIn("brief.html: <script>", sent_back["feedback"])
            (out / "brief.html").write_text(PAGE)
            again = flow.check(p, run.id, "report", attempt=1)
            self.assertTrue(again["ok"], again)
            ended = flow.end(p, run.id, "report", "ok", attempt=1, checked=True)
        self.assertTrue(ended["ok"], ended)
        self.assertEqual(sorted(k["name"] for k in runlog.outputs(run.id)[0]["kept"]), MAKES)

    def test_a_step_that_made_no_page_fails(self):
        with flow.at_ref(self.repo, config.Revision("origin/main", "")) as p:
            run, _ = self.begin(p)
            self.assertTrue(flow.check(p, run.id, "report", attempt=1)["ok"])  # nothing to draw is not the check's to say
            ended = flow.end(p, run.id, "report", "ok", attempt=1, checked=True)
        self.assertFalse(ended["ok"])
        self.assertIn("did not leave brief.html in its folder, which it must make", told(run.id, "report"))
        self.assertIn(f"Looked for brief.html in {outputs.folder(run.id, 'report', 1)}.", told(run.id, "report"))


if __name__ == "__main__":
    unittest.main()
