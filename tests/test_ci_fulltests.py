"""The full tests of a project, one unit (sfactory/ci/fulltests.py): what they are in each case, where they run in the
flows in force, each flow's sentence, the settings that steer them with their owners' names, and the one read every
face shows. Standard library only, no network."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import timezone
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))
from shipped import shipped_project  # noqa: E402
from test_ci import NOW, FakeProvider, job, settings  # noqa: E402
from test_flow import make_project  # noqa: E402

from sfactory import config, sdlc  # noqa: E402
from sfactory.ci import control, fulltests, github, measure, write  # noqa: E402
from sfactory.ci.model import Attempt, Pipeline, State  # noqa: E402
from sfactory.ci.providers import ProviderError  # noqa: E402
from sfactory.merge import cli as merge_cli  # noqa: E402
from sfactory.merge.lane import refused_words  # noqa: E402
from sfactory.merge.forge import ForgeError  # noqa: E402
from sfactory.merge.model import Check  # noqa: E402
from sfactory.ui import fmt  # noqa: E402

CI_TOML = """[ci]
provider = "github-actions"
order = ["pool", "hosted"]
gate = "CI OK"

[ci.targets.pool]
kind = "pool"
label = "app-ci"

[ci.targets.hosted]
kind = "hosted"
light = "ubuntu-slim"
heavy = "ubuntu-latest"
"""
PLACED = {"feature-delivery": {"extends": "factory:feature-delivery", "patch": {"insert": [
    {"before": "approve-merge", "step": {"id": "checks", "block": "factory:ci-checks", "on_fail": {"back_to": "build"},
                                         "exits": {"conflict": "sync", "refused": "end"}}}]}}}


def run(pid, workflow="CI", state=State.PASSED, branch="lane/3", commit="c1", jobs=(), created=NOW - 3600,
        updated=NOW - 3000, event="push", attempt=1) -> Pipeline:
    return Pipeline(pid, workflow, state, branch, commit, event, "t", created, updated, attempt=attempt,
                    jobs=tuple(jobs))

AT_NOW = "2027-01-15T08:00:00+00:00"  # test_ci.NOW, as the CI memory keeps a moment (UTC, to the second)


class Stub(FakeProvider):
    """The stand-in CI system with what this file needs: whether it runs here, its files, and a read that fails."""

    def __init__(self, *a, runs_here=True, files=None, broken="", **kw):
        super().__init__(*a, **kw)
        self.runs_here, self.files, self.broken = runs_here, dict(files or {}), broken

    def configured(self):
        if self.broken:
            raise ProviderError(self.broken)
        return self.runs_here

    def ci_files(self, ref):
        return dict(self.files)

    def pipelines_where(self, commit="", branch="", since=None, failed=False, enough=None):
        if self.broken:
            raise ProviderError(self.broken)
        return super().pipelines_where(commit, branch, since, failed, enough)


class TipForge:
    """The forge's two reads `runs_here` makes: a branch's newest commit, and that commit's checks (or a refusal)."""

    def __init__(self, checks=(), broken=""):
        self.checks, self.broken, self.asked = tuple(checks), broken, []

    def pushed(self, branch):
        self.asked.append(branch)
        return f"tip-of-{branch}"

    def commit_checks(self, sha):
        if self.broken:
            raise ForgeError(self.broken)
        self.asked.append(sha)
        return tuple(Check(n, True, "success") for n in self.checks)


class StateCase(unittest.TestCase):
    """Its own state folder: the CI memory, the lane's queue and the run log a read writes and reads."""

    def setUp(self):
        env = mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": tempfile.mkdtemp()})
        env.start()
        self.addCleanup(env.stop)


class UnitTest(unittest.TestCase):
    RUNS = [run("new", state=State.RUNNING, created=NOW - 60, jobs=[job("engine", State.RUNNING, finished=None)]),
            run("done", jobs=[job("engine"), job("tools")]),
            run("older", jobs=[job("gone")], created=NOW - 7200),
            run("scan", workflow="CodeQL", jobs=[job("analyze")])]

    def of(self, gate="", tip=(), forge=None, pull_requests=False, files=None, **kw):
        p = Stub(settings(pull_requests=pull_requests), {}, self.RUNS,
                 full=kw.pop("full", (("CI", ".github/workflows/ci.yml"),)), **kw)
        files = {path: p._triggered() for _, path in p._full} if files is None else files  # the factory's triggers
        return fulltests.of(p, files, gate, NOW - 86400, forge or TipForge(tip), "trunk")

    def test_the_sentence_says_what_starts_them_and_where_else(self):
        off = self.of()
        self.assertEqual((off.pull_requests, off.problems), (False, ()))
        self.assertTrue(off.sentence().endswith("They start only where the factory starts them: at landing and where "
                                                "a flow places them."), off.sentence())
        on = self.of(pull_requests=True)
        self.assertTrue(on.sentence().endswith("They start only where the factory starts them: at landing and where a "
                                               "flow places them, and on every push to a pull request ([ci] "
                                               "pull_requests)."), on.sentence())
        two = self.of(full=(("CI", ".github/workflows/ci.yml"), ("Engine", ".github/workflows/engine.yml")), files={})
        self.assertEqual(len(two.problems), 2)
        self.assertNotIn("only", two.sentence())
        self.assertIn("The factory starts them at landing and where a flow places them, but 2 workflows do not follow "
                      f"that yet: {two.problems[0]} (and 1 more).", two.sentence())
        self.assertIn("but 1 workflow does not follow that yet", self.of(files={}).sentence())
        tests = fulltests.Tests("p", "trunk", two, (), None, ())  # type: ignore[arg-type]
        with mock.patch.object(fulltests.measure, "lede", lambda week: ""), \
                mock.patch.object(fulltests.measure, "summary", lambda week, branch: {}):
            unit = fulltests.summary(tests)["unit"]
        self.assertEqual((unit["pull_requests"], unit["problems"]), (False, list(two.problems)))

    def test_a_part_that_never_runs_is_said_after_where_they_start(self):
        ci = ".github/workflows/ci.yml"
        files = {ci: "on: the factory's starts\na job that runs only on a pull request\n"}
        with mock.patch.object(Stub, "trigger_problems", lambda provider, files, branch: []):  # its starts are the factory's
            dead = self.of(files=files)
        self.assertEqual(dead.never_run, (f"{ci}: a part runs only on a pull request",))
        self.assertTrue(dead.sentence().endswith("They start only where the factory starts them: at landing and where "
                                                 f"a flow places them. 1 part of them never runs: {ci}: a part runs "
                                                 "only on a pull request."), dead.sentence())
        self.assertEqual(self.of(files=files, pull_requests=True).never_run, ())
        tests = fulltests.Tests("p", "trunk", dead, (), None, ())  # type: ignore[arg-type]
        with mock.patch.object(fulltests.measure, "lede", lambda week: ""), \
                mock.patch.object(fulltests.measure, "summary", lambda week, branch: {}):
            self.assertEqual(fulltests.summary(tests)["unit"]["never_run"], list(dead.never_run))

    def test_a_workflow_that_waits_on_their_runs_does_not_withhold_their_promise(self):
        # the promise is about the full tests' own workflows: a deploy on their runs is factory ci check's to name
        ci, deploy = ".github/workflows/ci.yml", ".github/workflows/deploy.yml"
        asked = []

        def problems(provider, files, branch):
            asked.append(set(files))
            return [f"{deploy} waits for CI's runs on main, where the full tests no longer run, so it will never start"
                    ] if deploy in files else []
        with mock.patch.object(Stub, "trigger_problems", problems):
            unit = self.of(files={ci: "on: the factory's starts\n", deploy: "on: workflow_run\n"})
        self.assertEqual((asked, unit.problems), ([{ci}], ()))
        self.assertTrue(unit.sentence().endswith("They start only where the factory starts them: at landing and where "
                                                 "a flow places them."), unit.sentence())

    def test_a_problems_sentence_is_its_first_line(self):
        block = "concurrency:\n  group: x\n"
        with mock.patch.object(Stub, "trigger_problems",
                               lambda provider, files, branch: [f"ci.yml: put the factory's in its place first\n{block}"]):
            unit = self.of()
        self.assertEqual(unit.problems, ("ci.yml: put the factory's in its place first",))
        self.assertNotIn("group:", unit.sentence())

    def test_each_case_reads_in_words(self):
        usual = self.of()
        self.assertEqual((usual.configured, usual.workflows, usual.checks),
                         (True, (("CI", ".github/workflows/ci.yml"),), ("CI / engine", "CI / tools")))
        starts = " They start only where the factory starts them: at landing and where a flow places them."
        self.assertEqual(usual.sentence(), "The full tests are 1 workflow (CI), 2 checks; every check decides. They "
                                           "always run whole: no step runs a part of them." + starts)
        self.assertEqual(self.of("CI OK").sentence(), "The full tests are 1 workflow (CI), 2 checks; the gate is "
                                                      "'CI OK' ([ci] gate). They always run whole: no step runs a part "
                                                      "of them." + starts)
        self.assertEqual(self.of(runs_here=False).sentence(),
                         "No CI is configured here, so a change has no full tests: it lands on its review.")
        self.assertEqual(self.of("CI OK", runs_here=False).sentence(),
                         "No CI is configured here, so a change has no full tests: it lands on its review; and the "
                         "gate 'CI OK' ([ci] gate) can never pass.")
        outside = self.of(runs_here=False, tip=("ci/circleci: test", "ci/circleci: build", "ci/circleci: test"))
        self.assertEqual(outside.outside, ("ci/circleci: build", "ci/circleci: test"))
        self.assertEqual(outside.sentence(), "CI runs in a system the factory has no port for (its checks: "
                                             "ci/circleci: build, ci/circleci: test): they decide, but the factory "
                                             "cannot start, measure or move them.")
        none = self.of(full=())
        self.assertEqual((none.configured, none.workflows), (True, ()))
        self.assertEqual(none.sentence(), "CI runs here, but no workflow is known as the full tests: a workflow "
                                          "counts as them when the fake says so. Until then every CI run on a commit "
                                          "counts as them.")  # the port's own words, never another CI system's
        broken = self.of(broken="gh: could not resolve host")
        self.assertEqual((broken.configured, broken.sentence()),
                         (None, "What the full tests are could not be read: gh: could not resolve host."))
        unread = self.of(runs_here=False, forge=TipForge(broken="HTTP 502"))
        self.assertEqual((unread.configured, unread.error), (None, "HTTP 502"))  # never taken for "no CI here"


class RunsHereTest(unittest.TestCase):
    """The one rule for "CI runs here": the port's answer, else checks on the default branch's newest commit."""

    def test_the_port_then_the_default_branchs_newest_commit(self):
        forge = TipForge(("ci/circleci: test",))
        self.assertEqual(fulltests.runs_here(Stub(settings(), {}), forge, "trunk"), (True, ()))
        self.assertEqual(forge.asked, [])  # the port said yes: the forge is not asked
        self.assertEqual(fulltests.runs_here(Stub(settings(), {}, runs_here=False), forge, "trunk"),
                         (True, ("ci/circleci: test",)))
        self.assertEqual(forge.asked, ["trunk", "tip-of-trunk"])  # the default branch's newest commit
        self.assertEqual(fulltests.runs_here(Stub(settings(), {}, runs_here=False), TipForge(), "trunk"), (False, ()))
        with self.assertRaises(ForgeError):
            fulltests.runs_here(Stub(settings(), {}, runs_here=False), TipForge(broken="HTTP 502"), "trunk")

    def test_the_step_and_the_lane_ask_the_same_rule_on_the_projects_default_branch(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / config.CONFIG_NAME).write_text('[repo]\ndefault_branch = "trunk"\n\n' + CI_TOML)
        cfg = config.load(root)
        port = Stub(settings(), {}, runs_here=False)
        for checks, expected in ((("ci/circleci: test",), True), ((), False)):
            forge = TipForge(checks)
            with self.subTest(checks=checks), \
                    mock.patch("sfactory.ci.providers.for_project", lambda root, s: port), \
                    mock.patch.object(merge_cli, "GitHubForge", lambda root: forge):
                self.assertIs(merge_cli.ci_configured(cfg)(), expected)
                self.assertEqual(forge.asked[0], "trunk")
        with mock.patch("sfactory.ci.providers.for_project", lambda root, s: port), \
                mock.patch.object(merge_cli, "GitHubForge", lambda root: TipForge(broken="HTTP 502")), \
                self.assertRaises(ForgeError):
            merge_cli.ci_configured(cfg)()  # not known: the step and the lane run again, never pass it


class PlacesTest(unittest.TestCase):
    def placed(self, processes=None):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(base / "state")}):
            return sdlc.load(config.load(make_project(base, processes or PLACED)))

    def test_the_landing_first_always_and_each_placed_step(self):
        shipped = fulltests.places(shipped_project())
        self.assertEqual((shipped[0].flow, shipped[0].step), ("landing", "land"))
        self.assertEqual(shipped[0].always, fulltests.always(shipped_project().cfg.default_branch))
        self.assertIn("on top of trunk as it is now", fulltests.always("trunk"))
        self.assertNotIn("sdlc check", fulltests.always("trunk"))
        self.assertNotIn("feature-delivery", [p.flow for p in shipped])
        found = fulltests.places(self.placed())
        self.assertEqual(found[0].flow, "landing")
        mine = next(p for p in found if p.flow == "feature-delivery")
        self.assertEqual((mine.step, mine.step_name, mine.before, mine.before_name, mine.always),
                         ("checks", "Run the full tests", "approve-merge", "Approve the merge", ""))
        # found by its role, never by a block's id: a project's own test block is listed
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(base / "state")}):
            repo = make_project(base, {"tests": {"name": "Our tests", "triggers": [{"manual": True}], "steps": [
                {"id": "ours", "block": "repo:our-tests"}]}})
            (repo / ".factory/blocks/our-tests.toml").write_text(
                'kind = "script"\nname = "Our own tests"\ndoes = "runs them our way"\nrun = ["true"]\nrole = "ci"\n')
            own = sdlc.load(config.load(repo))
        self.assertIn(("tests", "ours", "Our own tests"), [(p.flow, p.step, p.step_name) for p in fulltests.places(own)])

    def test_flow_sentence_for_the_landing_a_placing_flow_a_leaving_flow_and_others(self):
        shipped = shipped_project()
        found = fulltests.places(shipped)
        self.assertEqual(fulltests.flow_sentence(shipped, found, "landing"),
                         "This flow's step \"Land what is queued, one after another\" runs the full tests on every "
                         "change it lands; it cannot be removed while a flow queues changes.")
        self.assertEqual(fulltests.flow_sentence(shipped, found, "feature-delivery"),
                         "The full tests run at landing on every change; this flow leaves them to the landing.")
        self.assertEqual(fulltests.flow_sentence(shipped, found, "dispatch"), "")
        placed = self.placed()
        said = fulltests.flow_sentence(placed, fulltests.places(placed), "feature-delivery")
        self.assertEqual(said, "The full tests run at landing on every change; this flow also runs them at \"Run the "
                               "full tests\", before \"Approve the merge\".")
        self.assertNotIn("`", said)


class SettingsTest(unittest.TestCase):
    def test_every_setting_has_a_home_a_value_and_its_action(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / config.CONFIG_NAME).write_text(CI_TOML + "\n[landing]\ncandidates = 2\nask_after_failed_tests = true\n")
        shown = {s.setting.name: s for s in fulltests.shown(config.load(root))}
        code = ("ci-settings", "in the code (.factory.toml): a pull request")
        live = ("settings-set", "live (factory/config): read by the next run and the lane's next pass")
        self.assertEqual({n: (s.value, s.action, s.home) for n, s in shown.items() if n},
                         {"ci.provider": ("github-actions", *code), "ci.order": ("pool, hosted", *code),
                          "ci.gate": ("CI OK", *code), "ci.pull_requests": ("false", *code),
                          "landing.ask_after_failed_tests": ("true", *live),
                          "landing.candidates": ("2", *live)})
        rule = shown[""]
        self.assertEqual((rule.value, rule.home, rule.action), ("once", "fixed", ""))
        self.assertIn("landing.reruns", rule.setting.fixed)
        declared = config.declared()
        for s in fulltests.SETTINGS:
            with self.subTest(setting=s.name):
                self.assertIn(s.name, declared)
                section, key = s.name.split(".", 1)
                owner = write.WORDS[key] if section == "ci" else config.WRITABLE_FACTS[s.name].label
                self.assertEqual(fulltests.label(s), owner)
        self.assertEqual(fulltests.label(fulltests.RERUNS), "Re-runs before a red check counts")
        for words in [*(s.does for s in fulltests.SETTINGS), fulltests.RERUNS.does, fulltests.RERUNS.fixed]:
            with self.subTest(words=words):
                self.assertTrue(words[0].isupper() and words.endswith("."), words)


class RefusedDropsTest(StateCase):
    """The names whose drop the CI system refused for good, kept in the CI port's memory (ci/control.py)."""
    NAME = "local/p"

    def test_a_refusal_kept_again_keeps_its_first_since_and_takes_the_new_words(self):
        control.refuse_drop(self.NAME, "pr-42", "protected", now=NOW)
        control.refuse_drop(self.NAME, "pr-42", "protected by a rule", now=NOW + 3600)
        self.assertEqual(control.refused_drops(self.NAME), {"pr-42": ("protected by a rule", AT_NOW)})

    def test_letting_go_of_a_name_not_kept_writes_nothing(self):
        control.refuse_drop(self.NAME, "pr-42", "", now=NOW)
        self.assertFalse(control._memory_path(self.NAME).exists())
        control.refuse_drop(self.NAME, "pr-42", "protected", now=NOW)
        before = control._memory_path(self.NAME).read_bytes()
        control.refuse_drop(self.NAME, "pr-7", "", now=NOW + 60)
        self.assertEqual(control._memory_path(self.NAME).read_bytes(), before)
        control.refuse_drop(self.NAME, "pr-42", "", now=NOW + 60)
        self.assertEqual(control.refused_drops(self.NAME), {})

    def test_an_entry_that_cannot_be_read_is_left_out(self):
        control.write_memory(self.NAME, {control.REFUSED: {"pr-1": "protected", "pr-2": {"since": AT_NOW},
                                                           "pr-3": {"reason": "protected", "since": AT_NOW}}})
        self.assertEqual(control.refused_drops(self.NAME), {"pr-3": ("protected", AT_NOW)})
        control.write_memory(self.NAME, {control.REFUSED: ["pr-1"]})
        self.assertEqual(control.refused_drops(self.NAME), {})


class ReadTest(StateCase):
    def setUp(self):
        super().setUp()
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = make_project(base, toml='[verify]\ncommands = ["true"]\n\n' + CI_TOML)
        forge = mock.patch.object(fulltests, "forge_of", lambda root: TipForge())  # no forge
        forge.start()
        self.addCleanup(forge.stop)

    def provider(self, **kw):
        return Stub(settings(), {}, [run("r1", jobs=[job("engine", created=NOW - 3500, started=NOW - 3490,
                                                         finished=NOW - 2890)])],
                    full=(("CI", ".github/workflows/ci.yml"),), **kw)

    def test_summary_and_text_carry_every_part(self):
        t = fulltests.read(self.root, self.provider(), NOW)
        data = fulltests.summary(t)
        self.assertEqual(set(data), {"project", "default_branch", "lede", "unit", "places", "places_error", "week",
                                     "settings", "refused"})
        self.assertEqual(data["refused"], [])  # none refused: an empty list
        self.assertEqual(data["lede"], measure.lede(t.week))
        self.assertEqual(data["lede"], "No change landed this week: 1 test run, 10 job-minutes.")
        self.assertEqual((data["unit"]["workflows"], data["unit"]["gate"], data["unit"]["configured"]),
                         ([{"name": "CI", "file": ".github/workflows/ci.yml"}], "CI OK", True))
        self.assertEqual(data["places"][0]["flow"], "landing")
        self.assertEqual(data["places_error"], "")
        self.assertEqual(data["week"]["tests"], 1)
        self.assertIsNone(data["week"]["per_landed"])  # nothing landed: no ratio, never 0
        self.assertEqual([s["change"] for s in data["settings"]],
                         ["ci-settings", "ci-settings", "ci-settings", "ci-settings", "settings-set", "settings-set",
                          ""])
        json.dumps(data)  # data, as the API and --json give it
        text = fulltests.text(t)
        lines = text.splitlines()
        self.assertEqual(lines[0], measure.lede(t.week))
        self.assertEqual(lines[1], t.unit.sentence())
        self.assertIn("Landing · Land what is queued, one after another: always, because every change lands", text)
        for line in ("    Landing: 1 test run, 10 job-minutes", "    Test step: 0 test runs, 0 job-minutes",
                     "    Pull request: 0 test runs, 0 job-minutes", "    main: 0 test runs, 0 job-minutes",
                     "    Elsewhere: 0 test runs, 0 job-minutes"):
            self.assertIn(line, lines)
        self.assertIn("    Gate ([ci] gate): CI OK; in the code (.factory.toml): a pull request; change with "
                      "`factory engine do ci-settings`.", text)

    def test_a_refused_name_is_in_the_summary_and_the_text(self):
        """What the full tests' starts left that the CI system will not drop is shown by the full-tests read too
        (`factory ci status`, the API's Tests read), from the CI port's memory, in the sentence every face shows."""
        project = fulltests.read(self.root, self.provider(), NOW).project
        reason = "GitHub refused to delete the branch lane/pr-42: protected"
        control.refuse_drop(project, "pr-42", reason, now=NOW)
        t = fulltests.read(self.root, self.provider(), NOW)
        refused = fulltests.summary(t)["refused"]
        self.assertEqual([(r["name"], r["reason"], r["words"]) for r in refused],
                         [("pr-42", reason, refused_words("pr-42", reason))])
        self.assertEqual(refused[0]["since"], AT_NOW)  # NOW in UTC, to the second (control._now_iso)
        line = next(x for x in fulltests.text(t, timezone.utc).splitlines() if x.startswith("    NOT DROPPED pr-42 "))
        self.assertEqual(line, f"    NOT DROPPED pr-42 since {fmt.instant(AT_NOW, timezone.utc)}: "
                               f"{refused_words('pr-42', reason)}")
        self.assertIn("since Fri 15 Jan 08:00: ", line)

    def test_nulls_where_unread_and_flows_that_cannot_be_read(self):
        t = fulltests.read(self.root, self.provider(broken="gh: no answer"), NOW)
        data = fulltests.summary(t)
        self.assertIsNone(data["unit"]["configured"])
        self.assertIsNone(data["week"]["places"])
        self.assertIsNone(data["week"]["tests"])
        self.assertIsNone(data["week"]["clock"])
        self.assertEqual(fulltests.text(t).splitlines()[0], "This week's test runs could not be read: gh: no answer.")
        with mock.patch.object(fulltests.sdlc, "load", side_effect=config.ConfigError("the flows are broken")):
            t = fulltests.read(self.root, self.provider(), NOW)
        self.assertEqual((t.places, fulltests.summary(t)["places_error"]), ((), "the flows are broken"))
        text = fulltests.text(t)
        self.assertIn("    the flows could not be read: the flows are broken", text)
        self.assertNotIn("no flow lands", text)


OWN_RETRY_PROJECT = {
    ".github/workflows/test.yml": """name: Tests
on:
  push:
    branches: [main, 'lane/**']
    paths-ignore: &docs-only
      - 'docs/**'
      - '**/*.md'
  pull_request:
    paths-ignore: *docs-only
  workflow_dispatch:
jobs:
  runner:
    uses: ./.github/workflows/factory-ci-router.yml
""",
    ".github/workflows/skills-docs.yml": """name: Skills docs
on:
  pull_request:
jobs:
  runner:
    uses: ./.github/workflows/factory-ci-router.yml
""",
    ".github/workflows/ci-retry.yml": """name: CI retry
on:
  workflow_run:
    workflows: [Tests]
    types: [completed]
jobs:
  runner:
    uses: ./.github/workflows/factory-ci-router.yml
""",
    ".github/workflows/skills.yml": """name: Skills
on:
  workflow_call:
jobs:
  runner:
    uses: ./.github/workflows/factory-ci-router.yml
""",
}


class GitHubShaped(Stub):
    """The stand-in with GitHub Actions' own reading of which workflows are the full tests."""

    def full_tests(self, files):
        return github.GitHubActions.full_tests(self, files)  # type: ignore[arg-type]


class ProjectWithItsOwnRetryShapeTest(StateCase):
    def test_its_tests_its_gate_its_pool_and_its_own_retry(self):
        s = settings(order=["pool", "hosted"], gate="CI OK")
        self.assertEqual(s.order, ("pool", "hosted"))
        tests = run("t1", workflow="Tests", branch="lane/12", commit="f1", attempt=2,
                    jobs=[job("Tests / unit", created=NOW - 3600, started=NOW - 3540, finished=NOW - 3000)])
        docs = run("d1", workflow="Skills docs", branch="docs-fix", event="pull_request", commit="f2",
                   jobs=[job("check")])
        retry = run("x1", workflow="CI retry", branch="main", event="workflow_run", commit="f3", jobs=[job("retry")])
        p = GitHubShaped(s, {}, [tests, docs, retry], files=OWN_RETRY_PROJECT, attempts={"t1": (
            Attempt(1, "failure", ("Tests / unit",), 7.0, "Tests / unit\tRun\tFAILED tests/test_cart.py::test_total"),)})
        p.started_as = github.GitHubActions.started_as.__get__(p)  # type: ignore[method-assign]
        unit = fulltests.of(p, p.ci_files(None), s.gate, NOW - 86400, TipForge(), "main")
        self.assertEqual(unit.workflows, (("Tests", ".github/workflows/test.yml"),))  # a lane push starts it alone
        self.assertIn("1 workflow (Tests)", unit.sentence())
        self.assertIn("the gate is 'CI OK' ([ci] gate)", unit.sentence())
        week = measure.week("acme/shop", "main", p, {n for n, _ in unit.workflows}, 1, NOW)
        self.assertEqual(week.tests, 1)  # the docs check and the retry workflow are never counted
        self.assertEqual(dict((w, (n, round(m, 2))) for w, n, m in week.places)["landing"], (1, 16.0))  # 9 + 7
        self.assertEqual([(r.check, r.test, r.world, r.times) for r in week.reruns],
                         [("Tests / Tests / unit", "tests/test_cart.py::test_total", False, 1)])  # its own retry


if __name__ == "__main__":
    unittest.main()
