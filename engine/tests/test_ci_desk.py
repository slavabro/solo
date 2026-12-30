"""The Desk's CI pages (engine/desk/ci_pages.py) and their changes: every state a word and a shape, the gate its own
shape, no inline style (the CSP), names escaped, and the order changed only through a confirm page and engine.ops."""

from __future__ import annotations

import asyncio
import re
import unittest
from dataclasses import replace
from unittest import mock

from engine import ops
from engine.desk import ci_pages, pages, samples
from engine.desk.pages import e, lede, mark
from engine.readings import Reading
from engine.factory import ci, ci_fulltests, ci_measure, ci_model, ci_settings, ci_view, ci_write, display, ui_fmt
from engine.factory import merge_lane
from engine.settings import EngineSettings
from tests.repo_fixture import make_repo
from tests.test_desk import Isolated, Served

M = ci_model
NOW = 1_800_000_000.0
SCRIPT = "<script>alert(1)</script>"
TIP = "5d1e0c2a21797c0ffee"
WAITS = Reading(ops.Waits(), NOW)
SETTINGS = ci_settings.parse({"order": ["pool", "hosted"], "gate": "CI OK", "targets": {
    "pool": {"kind": "pool", "label": "demo-ci"}, "hosted": {"kind": "hosted"}}}, "f", "demo")
POOL = ("self-hosted", "demo-ci")


def job(name, state=M.State.PASSED, created=NOW - 600, started=NOW - 590, finished=NOW - 500, labels=POOL, **kw):
    return M.Job(id=name, name=name, state=state, created=created, started=started, finished=finished,
                 labels=labels, runner="minipc-1", **kw)


def pipeline(pid="1", state=M.State.PASSED, jobs=None, branch="main", title="Merge #1"):
    jobs = jobs if jobs is not None else (job("Pick runner", created=NOW - 700), job("Tests", created=NOW - 650),
                                          job("CI OK", created=NOW - 400))
    return M.Pipeline(id=pid, workflow="Tests", state=state, branch=branch, commit="abcdef123456", event="push",
                      title=title, created=NOW - 700, updated=NOW - 300, url="https://example.com/r", jobs=tuple(jobs))


def snap(**kw) -> M.Snapshot:
    kw.setdefault("fields", ci_write.to_fields(SETTINGS))
    pipes = kw.get("pipelines", (pipeline(),))
    kw.setdefault("views", {p.id: ci_view.build(p, SETTINGS, ("Pick runner",)) for p in pipes})
    base = dict(project="demo", provider="github-actions", order=("pool", "hosted"), order_source="file",
                current="pool", routable=True, steered=True, problems=(), targets=dict(SETTINGS.targets),
                health={"pool": M.Health("pool", True, "3 runners online, 0 busy", 3),
                        "hosted": M.Health("hosted", True, "GitHub reports Actions: operational")},
                runners=(M.Runner("minipc-1", True, False, POOL),), pipelines=(pipeline(),), gate="CI OK",
                default_branch="main")
    base.update(kw)
    return M.Snapshot(**base)


class CiRenderTest(unittest.TestCase):
    settings = EngineSettings(time_zone="UTC")

    def project(self, s, form="x"):
        return ci_pages.ci_project_page(self.settings, "demo", Reading(s, NOW), form, "", NOW)

    def test_every_project_shows_where_ci_runs_and_its_pipelines_as_shapes(self):
        html = ci_pages.ci_page(self.settings, [("demo", Reading(snap(), NOW)), ("broken", Reading(None, None, "gh failed"))],
                                NOW)
        self.assertIn("Healthy", html)
        self.assertIn("pool → hosted", html)
        progress = html.split('class="progress"')[1].split("</td>")[0]
        self.assertIn("<span>Tests</span>", progress)  # each stage by its name; the router is plumbing, not a stage
        self.assertIn("<span>CI OK ◆</span>", progress)  # the gate by the job it is, its diamond after
        running = ci_pages.progress(ci_view.build(pipeline(state=M.State.RUNNING, jobs=(
            job("Tests", M.State.RUNNING, finished=None),)), SETTINGS, ()))
        self.assertIn("<span>Tests running</span>", running)  # a state other than passed is said in a word
        self.assertIn("gh failed", html)  # a project that can't be read says why; the others still show

    def test_a_days_runs_show_what_needs_you_and_a_glance_and_fold_the_rest(self):
        passed = [pipeline(f"p{n}", title=f"Passed {n}") for n in range(40)]
        going = [pipeline("q", M.State.QUEUED, title="Still queued"), pipeline("f", M.State.FAILED, title="Broke")]
        html = self.project(snap(pipelines=(*passed, *going)))
        top, folded = html.split("<h2>Runs</h2>", 1)[1].split("<details", 1)
        self.assertIn("Still queued", top)
        self.assertIn("Broke", top)  # what needs you is always in sight, however many passed
        self.assertEqual(sum(f"Passed {n}<" in top for n in range(40)), display.glance())
        self.assertIn(f"{40 - display.glance()} more runs", folded)  # the rest one click away, none cut

    def test_the_order_is_offered_only_where_it_can_move_ci(self):
        html = self.project(snap())
        self.assertIn('data-state="current"', html)  # the order in force, marked
        self.assertIn("hosted → pool", html)
        self.assertIn('name="action" value="ci-use"', html)  # each choice opens the confirm page
        not_steered = self.project(snap(steered=False))
        self.assertNotIn('value="ci-use"', not_steered)
        self.assertIn("no <code>[ci]</code>", not_steered)
        blocked = self.project(snap(routable=False, problems=("no workflow calls the router",)))
        self.assertNotIn('value="ci-use"', blocked)
        self.assertIn("no workflow calls the router", blocked)
        self.assertNotIn('value="ci-use"', self.project(snap(), form=""))  # read-only without the form token
        old = self.project(snap(superseded=(".github/workflows/ci.yml runs on pull requests without the factory's "
                                            "concurrency: a new push leaves its older runs going.\nconcurrency: …",)))
        self.assertIn("Old runs keep going", old)  # factory ci check's problem, on the page
        self.assertIn("ci.yml runs on pull requests without the factory&#x27;s concurrency", old)
        self.assertIn('value="ci-use"', old)  # it moves CI all the same

    def test_the_settings_form_shows_the_project_ci_and_saves_through_a_review(self):
        html = self.project(snap())
        self.assertIn('id="settings"', html)
        self.assertIn('action="/act/ci-settings"', html)
        self.assertIn('name="target.pool.label" value="demo-ci"', html)
        self.assertIn('<select id="ci-provider" name="provider"><option selected>github-actions</option>', html)
        self.assertIn("Review changes…", html)
        self.assertNotIn('action="/act/ci-settings"', self.project(snap(), form=""))  # read-only when not signed in
        self.assertNotIn('action="/act/ci-settings"', self.project(snap(steered=False)))  # no [ci]: nothing to edit
        page = ci_pages.confirm_ci_settings(self.settings, "demo", [("Stuck after (minutes)", "10", "15")],
                                            {"stall_minutes": "15"}, "x")
        self.assertIn('<td data-label="Now">10</td>', page)
        self.assertIn('name="stall_minutes" value="15"', page)
        self.assertIn("Open the PR", page)

    def test_the_settings_form_says_when_the_full_tests_start(self):
        html = self.project(snap())
        form = html.split('action="/act/ci-settings"', 1)[1].split("</form>", 1)[0]
        self.assertIn("<h3>When the full tests start</h3>", form)
        select = form.split('<select id="ci-pull-requests" name="pull_requests">', 1)[1].split("</select>", 1)[0]
        for value, words in ci_fulltests.PULL_REQUESTS.choices:  # the one owner of its words, which every face reads
            self.assertIn(f'<option value="{value}"', select)
            self.assertIn(e(words), select)
        self.assertIn('<option value="false" selected>', select)  # the current value
        on = self.project(snap(fields={**ci_write.to_fields(SETTINGS), "pull_requests": "true"}))
        self.assertIn('<option value="true" selected>', on)
        self.assertIn(e(ci_fulltests.label(ci_fulltests.PULL_REQUESTS)), form)
        self.assertIn("and the workflows it rewrites", html)  # the form's info says what the PR touches
        note = "Once this merges, support closes 2 open CI cases on pull requests' branches, which no run can clear"
        page = ci_pages.confirm_ci_settings(self.settings, "demo",
                                            [("Gate", "CI OK", "Tests"),
                                             (ci.TRIGGER_ROW.format(".github/workflows/ci.yml"),
                                              "a push to main and lane/**, and every push to a pull request",
                                              "a push to lane/**")], {"gate": "Tests"}, "x", note)
        self.assertIn(e(ci.TRIGGER_ROW.format(".github/workflows/ci.yml")), page)
        self.assertIn("a push to main and lane/**, and every push to a pull request", page)  # before and after
        self.assertIn("the test workflows listed above", page)
        self.assertIn(f'<p class="note">{e(note)}</p>', page)  # a note under the table, not a change of the PR's
        self.assertIn("these 2 changes", page)

    def test_a_down_target_and_a_stuck_job_say_why_and_what_to_do(self):
        queued = job("Tests", M.State.QUEUED, created=NOW - 900, started=None, finished=None)
        p = pipeline("9", M.State.QUEUED, (queued,))
        s = snap(health={"pool": M.Health("pool", False, "no runner online"), "hosted": M.Health("hosted", True, "ok")},
                 stuck=(M.Stuck(p, queued, "queued 15 min on pool, where CI no longer runs", "re-run it", True),),
                 current="hosted")
        html = self.project(s)
        self.assertIn('data-state="stuck"', html)
        self.assertIn("no runner online", html)
        self.assertIn("where CI no longer runs", html)
        self.assertIn('action="/act/ci-tick"', html)

    def test_a_pipeline_draws_stages_left_to_right_with_the_gate_apart_and_no_inline_style(self):
        slow = job("Frontend", created=NOW - 650, started=NOW - 300, finished=NOW - 200)
        p = pipeline(jobs=(job("Pick runner", created=NOW - 700), job("Tests", created=NOW - 650), slow,
                           job("CI OK", created=NOW - 150, started=NOW - 140, finished=NOW - 130)))
        def earlier(i: int) -> M.Pipeline:  # a run of the same workflow before it, each wait a few seconds
            t = NOW - 5000 - 100 * i
            return replace(pipeline(f"h{i}", jobs=(job("Tests", created=t, started=t + 5 + i, finished=t + 60),
                                                    job("Frontend", created=t, started=t + 5 + i, finished=t + 60))),
                           created=t)
        history = [earlier(i) for i in range(4)]
        html = ci_pages.ci_pipeline_page(self.settings, "demo", "CI OK",
                                         ci_view.build(p, SETTINGS, ("Pick runner",), history), NOW)
        self.assertIn("<h2>◆ Gate</h2>", html)
        self.assertIn("CI OK passed: all 2 checks passed in", html)  # the decision first
        self.assertIn("waited</span></span> 5 min 50 s for a runner", html)  # past how long it usually waits: marked
        self.assertIn("Jobs waited up to 5 min 50 s for a runner.", html)  # and said once in the finding
        bare = ci_pages.ci_pipeline_page(self.settings, "demo", "CI OK", ci_view.build(p, SETTINGS, ("Pick runner",)),
                                         NOW)
        self.assertNotIn("for a runner.", bare)  # no usual wait to say it against: nothing is marked
        self.assertIn("Pick runner", html.split("Technical details")[1])  # the router: mechanics, not a stage
        self.assertIn('class="seg wait ', html)  # the wait drawn dashed on the timeline (detail.timeline)
        self.assertIn('aria-label="waited 5 min 50 s, took 1 min 40 s"', html)  # and said in words
        self.assertNotIn("style=", html)

    def test_a_sharded_suite_is_one_part_with_its_shards_budget_and_proof_and_a_finding_at_the_ceiling(self):
        settings = ci_settings.parse({"suites": {"engine": {"check": "Engine", "budget_seconds": 90, "max_shards": 2}}},
                                     "f", "demo")
        jobs = [job("Engine / plan", labels=()), job("Engine / verify", labels=(), created=NOW - 100, started=NOW - 90,
                                                      finished=NOW - 50)]
        jobs += [job(f"Engine / shard ({k})", labels=(), started=NOW - 590, finished=NOW - 590 + sec)
                 for k, sec in ((1, 200), (2, 80))]
        html = ci_pages.ci_pipeline_page(self.settings, "demo", "", ci_view.build(pipeline(jobs=jobs), settings, ()), NOW)
        self.assertIn("Test suite: engine", html)
        self.assertIn("2 shards, slowest 3 min 20 s of a 1 min 30 s budget, every unit ran once", html)
        self.assertIn("raise max_shards in [ci.suites.engine]", html)  # over budget with both shards the ceiling allows

    def test_the_finding_says_the_default_branchs_newest_commit_and_its_tests_with_the_mark_after(self):
        for word, (said, key, own) in ci.TIP_WORDS.items():
            with self.subTest(word):
                html = ci_pages.finding(snap(tip=TIP, tip_ci=word, tip_error="ignored when read"))
                self.assertIn(f"main&#x27;s newest commit (5d1e0c2) {said}", html)
                self.assertTrue(html.endswith(f"{said} {mark(key, own)}"), html)  # the state in words, its mark after
                self.assertNotIn("ignored when read", html)
        self.assertIn('data-state="failed">', ci_pages.finding(snap(tip=TIP, tip_ci="failed")))  # ✕ Failed
        self.assertIn("<span>Failed</span></span>", ci_pages.finding(snap(tip=TIP, tip_ci="failed")))
        self.assertIn("<span>Running</span></span>", ci_pages.finding(snap(tip=TIP, tip_ci="running")))  # ▶ Running
        self.assertIn("main&#x27;s newest commit (5d1e0c2) has no tests yet: the landing starts them.",
                      ci_pages.finding(snap(tip=TIP, tip_ci="none")))
        docs = ci_pages.finding(snap(tip=TIP, tip_ci=ci.DOCS_ONLY))  # no tests run: never marked passed
        self.assertIn("<span>No tests needed</span></span>", docs)
        self.assertNotIn('data-state="passed"', docs)
        unread = ci_pages.finding(snap(tip=TIP, tip_ci="", tip_error="gh: rate limited"))
        self.assertTrue(unread.endswith("main&#x27;s newest commit&#x27;s tests could not be read: gh: rate limited. "
                                        + mark("unknown")), unread)
        self.assertIn("could not be read: not read.", ci_pages.finding(snap()))  # nothing read and no reason given
        self.assertIn("could not be read", ci_pages.finding(snap(tip="", tip_ci="passed")))  # a verdict with no commit
        self.assertIn("trunk&#x27;s newest commit (5d1e0c2) passed its tests.",  # the default branch, whatever its name
                      ci_pages.finding(snap(tip=TIP, tip_ci="passed", default_branch="trunk")))
        self.assertNotIn("latest run", ci_pages.finding(snap(tip=TIP, tip_ci="passed")))  # no run of main stands for it
        self.assertNotIn("<script", ci_pages.finding(snap(tip=SCRIPT, tip_ci="passed")))  # escaped as it comes

    def render_tests(self, t, form="x", zone=None, ci_form=True) -> str:
        return ci_pages.tests_part("demo", Reading(t, NOW), form, zone, ci_form)

    def test_the_weeks_start_reads_as_every_moment_in_the_engines_zone(self):
        from datetime import datetime, timezone
        from zoneinfo import ZoneInfo
        t = samples.ci_tests()
        zone = ZoneInfo("Asia/Tokyo")
        html = self.render_tests(t, zone=zone)
        start = ui_fmt.moment(datetime.fromtimestamp(t.week.since, timezone.utc), zone)
        self.assertIn(f"<h3>This week (since {e(start)})</h3>", html)

    def test_the_tests_part_leads_with_the_weeks_headline_in_each_of_its_sentences(self):
        t = samples.ci_tests()
        week = t.week  # 16 + 4 + 3 test runs, 944 + 236 + 177 job-minutes, 11 landed, 2 failed at landing
        ci_source, lane = ci_measure.CI_SOURCE, ci_measure.LANE_SOURCE
        for w, said in (
                (week, "2.1 test runs per landed change this week; the aim is 1, plus 1 for each fix round. "
                       "2 landings&#x27; tests failed; 2 checks were flaky."),
                (replace(week, failed_at_landing=1, reruns=week.reruns[2:]),  # only the world's: no check was flaky
                 "2.1 test runs per landed change this week; the aim is 1, plus 1 for each fix round. "
                 "1 landing&#x27;s tests failed; no check was flaky."),
                (replace(week, landed=0), "No change landed this week: 23 test runs, 1,357 job-minutes."),
                (replace(week, landed=None, errors=((lane, "database is locked"),)),
                 "This week&#x27;s landings could not be read: database is locked; 23 test runs, 1,357 job-minutes."),
                (replace(week, places=None, errors=((ci_source, "gh: rate limited"),)),
                 "This week&#x27;s test runs could not be read: gh: rate limited.")):
            with self.subTest(said):
                html = self.render_tests(replace(t, week=w))
                self.assertIn('id="tests"', html)
                first = html.split('<div class="lede">', 1)[1].split("</div>", 1)[0]
                self.assertEqual(first, said)  # the part's first sentence, before what the tests are
                self.assertLess(html.index(said), html.index("<h3>The full tests</h3>"))
        self.assertIn("The full tests have not been read yet.", ci_pages.tests_part("demo", Reading(None, None), "x"))
        self.assertIn("gh failed", ci_pages.tests_part("demo", Reading(None, None, "gh failed"), "x"))

    def test_the_tests_part_shows_what_the_ci_system_would_not_drop(self):
        """A name the CI system refused for good to drop is the same "Not dropped" notice the lane part draws, with
        what it is, what ends it, and since when; with none, no notice."""
        t = samples.ci_tests()
        x = t.refused[0]
        html = self.render_tests(t)
        self.assertIn("Not dropped", html)
        self.assertIn(e(merge_lane.refused_words("pr-64", x.reason)), html)
        self.assertIn(f"Since {e(ui_fmt.instant(x.since))}.", html)
        self.assertLess(html.index("Not dropped"), html.index("<h3>Where they run"))  # with what the tests are
        self.assertNotIn("Not dropped", self.render_tests(replace(t, refused=())))

    def test_the_tests_part_says_what_they_are_where_they_run_and_this_weeks_figures(self):
        t = samples.ci_tests()
        html = self.render_tests(t)
        self.assertIn(e(t.unit.sentence()), html)
        self.assertIn("14 checks", html)
        self.assertIn("<td data-label=\"Workflow\">Tests</td>", html)
        self.assertIn("<code>.github/workflows/test.yml</code>", html)
        rows = html.split("<h3>Where they run", 1)[1].split("<h3>", 1)[0].split("<tr")
        always = next(r for r in rows if "Always, because" in r)
        self.assertIn(f"Always, because {e(ci_fulltests.always('main'))}", always)  # the project's own branch
        self.assertNotIn("data-state", always)  # a plain word, no state mark
        self.assertNotIn("<a ", always)  # the landing's run is no step a flow author placed
        placed = next(r for r in rows[1:] if "Run the full tests" in r)
        self.assertIn(f'href="{e(pages.flow_url("demo", "feature-delivery"))}"', placed)  # opens its flow
        self.assertIn("Approve the merge", placed)
        self.assertIn("placed in the flow", placed)
        week = html.split("<h3>This week (", 1)[1]
        self.assertIn("Test runs", week)
        for where, n, minutes in (("Landing<", "16", "944"), ("main<", "3", "177"), ("Total", "23", "1,357")):
            row = next(r for r in week.split("<tr") if where in r)
            self.assertIn(f">{n}<", row)
            self.assertIn(f">{minutes}<", row)
        again = html.split("<h3>Re-runs this week: flaky checks (failed, then passed on the same commit) and jobs the "
                           "world ended</h3>", 1)[1].split("<h3>", 1)[0]
        flaky = [r for r in again.split("<tr") if mark("failed", "Flaky") in r]
        world = [r for r in again.split("<tr") if mark("cancelled", "The world ended it") in r]
        self.assertEqual(len(flaky), 2)  # by hand: the shard (2 times, 2 commits) and web (once)
        self.assertEqual(len(world), 1)  # lint, which the world ended once
        self.assertIn("tests.test_lane.LaneStartsTests.test_x", flaky[0])  # the most often first
        self.assertIn('data-label="Times">2<', flaky[0])
        self.assertIn("no test named", flaky[1])
        self.assertIn("Tests / lint", world[0])
        self.assertLess(again.index("Flaky"), again.index("The world ended it"))
        self.assertNotIn("style=", html)

    def test_a_figure_not_read_says_not_read_and_never_a_number(self):
        t = samples.ci_tests()
        why = (ci_measure.CI_SOURCE, "gh: rate limited"), (ci_measure.LANE_SOURCE, "database is locked")
        unread = ci_measure.Week(t.week.since, t.week.now, None, None, None, None, None, None, None, None, None, None,
                                 None, None, None, t.week.candidates, why)
        html = self.render_tests(replace(t, week=unread))
        week = html.split("<h3>This week (", 1)[1].split("</h3>", 1)[1].split("<h3>Settings</h3>", 1)[0]
        self.assertIn(mark("unknown", ci_pages.NOT_READ), week)
        self.assertIn("gh: rate limited", week)
        self.assertIn("database is locked", week)
        self.assertNotIn("Total", week)
        self.assertNotIn("Flaky", week)
        cells = [c.split(">", 1)[1].split("</td>", 1)[0] for c in week.split('<td data-label="This week"')[1:]]
        self.assertTrue(cells)
        self.assertEqual(sum(ci_pages.NOT_READ in c for c in cells),
                         sum(x.unread is not None for x in ci_measure.lines(unread, "main")))  # by the read's field
        self.assertTrue(all("not read:" not in c for c in cells))  # the reason alone, beside its mark
        for cell in cells:  # each figure's cell: its words, or Not read and why; a zero never stands for unread
            with self.subTest(cell):
                if ci_pages.NOT_READ in cell:
                    self.assertNotRegex(re.sub(r"<[^>]+>", "", cell).replace(ci_pages.NOT_READ, ""), r"\d")
        landed_none = self.render_tests(replace(t, week=replace(t.week, landed=0, failed_at_landing=0, yes_to_landed=None)))
        self.assertIn("No change landed this week", landed_none)

    def test_the_tests_settings_are_two_groups_by_home_and_the_rerun_rule_is_fixed(self):
        t = samples.ci_tests()
        settings = self.render_tests(t).split("<h3>Settings</h3>", 1)[1]
        live, code = settings.split("<h4>In the code: a pull request</h4>", 1)
        self.assertIn("<h4>Live: read by the next run</h4>", live)
        self.assertIn('action="/act/settings-set"', live)
        self.assertIn('name="project" value="demo"', live)
        self.assertIn('name="form" value="x"', live)
        for s in t.settings:
            with self.subTest(s.setting.name or "re-runs"):
                if s.action == "settings-set":
                    self.assertIn(f'name="{s.setting.name}"', live)
                elif s.action == "ci-settings":
                    self.assertIn(e(ci_fulltests.label(s.setting)), code)
                    self.assertNotIn(f'name="{s.setting.name.removeprefix("ci.")}"', code)  # CI's own form changes it
                else:
                    self.assertIn(f"Fixed: {e(s.setting.fixed)}", code)
        self.assertLessEqual({"ci.provider", "ci.order", "ci.gate", "ci.pull_requests"},
                             {s.setting.name for s in t.settings if s.action == "ci-settings"})
        prs = next(s for s in t.settings if s.setting.name == "ci.pull_requests")
        self.assertIn(e(prs.value_words()), code)  # shown by its words, a fact of the code group: no control here
        self.assertNotIn('name="pull_requests"', code)
        self.assertIn('href="#settings"', code)
        no_ci = self.render_tests(t, ci_form=False).split("<h4>In the code: a pull request</h4>", 1)[1]
        self.assertNotIn('href="#settings"', no_ci)  # no [ci]: the page has no CI settings to link to
        self.assertIn("Add <code>[ci]</code>", no_ci)
        asked = next(s for s in t.settings if s.setting.name == "landing.ask_after_failed_tests")
        for value, words in asked.setting.choices:  # the setting's own words, the same the API and the CLI carry
            self.assertIn(f'<option value="{value}"', live)
            self.assertIn(e(words), live)
        self.assertIn('type="number"', live)
        for home in {s.home for s in t.settings if s.action}:  # each group's heading says it: never on each line
            self.assertNotIn(e(home), settings)
        signed_out = self.render_tests(t, form="")
        self.assertNotIn('action="/act/settings-set"', signed_out)
        self.assertIn("Sign in", signed_out)

    def test_the_flow_page_opens_with_where_its_full_tests_run(self):
        sentence = ('The full tests run at landing on every change; this flow also runs them at "Run the full tests", '
                    'before "Approve the merge".')  # fulltests.flow_sentence's words, which ops.flow_view sets
        view = replace(samples.flow_view(), full_tests=sentence)
        body = pages.flow_body(self.settings, view, None, "", [], waits=WAITS)
        self.assertTrue(body.startswith(lede(e(sentence))), body[:300])
        self.assertNotIn("`", body.split("</div>", 1)[0])  # words, no markup a reader would see as code
        plain = pages.flow_body(self.settings, replace(view, full_tests=""), None, "", [], waits=WAITS)
        self.assertFalse(plain.startswith('<div class="lede">'))  # a flow that neither lands nor tests: no sentence

    def test_names_from_github_are_escaped(self):
        html = ci_pages.ci_page(self.settings, [("demo", Reading(snap(pipelines=(pipeline(title=SCRIPT),)), NOW))], NOW)
        self.assertNotIn(SCRIPT, html)
        self.assertIn("&lt;script&gt;", html)

    def test_the_confirm_page_says_what_hosted_runners_cost(self):
        html = ci_pages.confirm_ci_use(self.settings, "demo", snap(), "hosted,pool", "x")
        self.assertIn("spend its minutes", html)
        self.assertIn('name="confirmed" value="yes"', html)
        self.assertNotIn("spend its minutes", ci_pages.confirm_ci_use(self.settings, "demo", snap(), "pool", "x"))


class CiServedTest(unittest.TestCase, Isolated, Served):
    def setUp(self):
        self.base = self.isolate(self)
        self.repo, _, _ = make_repo(self, "true")
        self.settings = EngineSettings(repos=(str(self.repo),), time_zone="UTC", server_port=1)
        self.serve(self, self.settings)
        self.sign_in()
        for name, fake in (("ci_snapshot", lambda settings, name: snap()),
                           ("ci_settings_preview", mock.MagicMock(return_value=([("Stuck after (minutes)", "10", "15")], ""))),
                           ("ci_settings_save", mock.AsyncMock(return_value={"workflow": "w"})),
                           ("ci_use", mock.MagicMock(return_value=["order: hosted → pool"])),
                           ("ci_tick", mock.MagicMock(return_value=[]))):
            patch = mock.patch.object(ops, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_ci_pages_are_served_and_a_stranger_repo_is_not(self):
        status, _, body = self.get("/ci")
        self.assertEqual(status, 200)
        self.assertRegex(body, r'<a href="/ci" aria-current="page">(?:(?!</a>).)*<span>CI</span>')
        self.assertEqual(self.get("/ci/project?project=local/demo")[0], 200)
        self.assertEqual(self.get("/ci/project?project=elsewhere")[0], 404)

    def test_the_ci_pages_stay_current_and_an_unchanged_page_costs_nothing(self):
        status, headers, body = self.get("/ci/project?project=local/demo")
        self.assertIn('id="live-ci-now" data-live', body)  # the finding and targets, read again while open
        self.assertIn('id="live-ci-runs" data-live', body)
        settings_form = body.index('id="settings"')
        self.assertNotIn("data-live", body[settings_form:body.index('id="live-ci-runs"')])  # a form is never live
        again = self.get("/ci/project?project=local/demo", headers={"If-None-Match": headers["etag"]})
        self.assertEqual((again[0], again[2]), (304, ""))
        self.assertNotIn("content-type", again[1])  # a 304 has no body to describe
        self.assertEqual(self.get("/ci/project?project=local/demo", headers={"If-None-Match": '"other"'})[0], 200)
        refused = self.post("ci-tick", project="local/demo")
        self.assertNotIn("etag", refused[1])  # only a page read again is ever answered as unchanged

    def test_buttons_never_sit_in_a_live_region(self):
        _, _, body = self.get("/ci/project?project=local/demo")
        for region in body.split('data-live')[1:]:
            inside = region.split("</div>", 1)[0]
            self.assertNotIn("<form", inside)
            self.assertNotIn("<button", inside)

    def test_the_order_changes_only_after_its_confirm_page_and_as_the_desk(self):
        status, headers, _ = self.post("ci-use", project="local/demo", order="hosted,pool")
        self.assertEqual(status, 303)
        self.assertTrue(headers["location"].startswith("/confirm?"))
        ops.ci_use.assert_not_called()  # type: ignore[attr-defined]
        status, _, body = self.get(headers["location"])
        self.assertIn("Change where CI runs?", body)
        page = self.follow("ci-use", project="local/demo", order="hosted,pool", confirmed="yes")
        ops.ci_use.assert_called_once_with(self.settings, "local/demo", ["hosted", "pool"], who="desk")  # type: ignore[attr-defined]
        self.assertIn("Order set", page)
        self.follow("ci-use", project="local/demo", order="default", confirmed="yes")
        self.assertEqual(ops.ci_use.call_args.args[2], None)  # type: ignore[attr-defined]

    def test_ci_settings_open_a_pr_only_after_the_review_and_as_the_desk(self):
        from engine.desk import server
        engine = mock.patch.object(server.Desk, "on_engine", lambda desk, settings, op, *a: asyncio.run(op(None)))
        engine.start()  # the save runs on the engine (its settings.change run): here, with no client
        self.addCleanup(engine.stop)
        status, headers, _ = self.post("ci-settings", project="local/demo", stall_minutes="15")
        self.assertEqual(status, 303)
        _, _, review = self.get(headers["location"])
        self.assertIn("Stuck after (minutes)", review)
        ops.ci_settings_save.assert_not_called()  # type: ignore[attr-defined]
        page = self.follow("ci-settings", project="local/demo", stall_minutes="15", confirmed="yes")
        ops.ci_settings_save.assert_called_once_with(None, self.settings, "local/demo", {"stall_minutes": "15"},  # type: ignore[attr-defined]
                                                     who="desk", person=True)
        self.assertIn("the change runs now", page)  # started: the page never waits on its run
        ops.ci_settings_preview.return_value = ([], "")  # type: ignore[attr-defined]
        status, headers, _ = self.post("ci-settings", project="local/demo", stall_minutes="10")
        self.assertIn("Nothing to change", self.get(headers["location"])[2])
        ops.ci_settings_preview.side_effect = ops.OpError("these runs wait:\n- r1: CI\n- r2: CI\nStop each")  # type: ignore[attr-defined]
        status, headers, _ = self.post("ci-settings", project="local/demo", stall_minutes="10")
        self.assertIn("these runs wait:<br>- r1: CI<br>- r2: CI<br>Stop each", self.get(headers["location"])[2])

    def test_rerunning_what_is_stuck_needs_no_confirm(self):
        page = self.follow("ci-tick", project="local/demo")
        ops.ci_tick.assert_called_once_with(self.settings, "local/demo", who="desk")  # type: ignore[attr-defined]
        self.assertIn("Checked", page)


if __name__ == "__main__":
    unittest.main()
