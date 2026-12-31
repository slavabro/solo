"""The full tests start only where a flow starts them: the factory owns two triggers of each workflow of them, the push
branch list and whether `pull_request` is there (sfactory/ci/github.py `triggers`, the CI port's `trigger_files` and
`trigger_problems`), `factory ci init` and a `[ci]` change write them, `factory ci check` holds them, and a rewrite is
refused while a run waits for CI on a branch (sfactory/ci/control.py `branch_waits`). Standard library only, no
network: the workflows are written here, and the replay reads only its fixture."""

from __future__ import annotations

import contextlib
import difflib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))
from ci_contract import TriggerContract  # noqa: E402

from sfactory import config, runlog  # noqa: E402
from sfactory.ci import cli, control, github, providers  # noqa: E402
from sfactory.ci.providers import TriggerError  # noqa: E402
from sfactory.ci.settings import CiSettingsError, parse  # noqa: E402
from sfactory.merge.decide import glob_regex  # noqa: E402

W = ".github/workflows/"
ROUTER = "  runner:\n    uses: ./.github/workflows/factory-ci-router.yml\n"
JOBS = ("jobs:\n" + ROUTER + "  test:\n    needs: runner\n    runs-on: ${{ fromJSON(needs.runner.outputs.heavy) }}\n"
        "    steps:\n      - run: python3 -m unittest\n")
REST = ("concurrency:\n  group: ci-${{ github.ref }}\n  cancel-in-progress: false\npermissions:\n  contents: read\n"
        + JOBS)
# a usual test workflow: started on pull requests and on pushes to main and the lane's branches
USUAL = ("name: CI\non:\n  pull_request:\n  push:\n    branches: [main, 'lane/**']  # lane/<n>: the lane tests a change\n"
         + REST)
# every other event and filter the project may write, a comment at column 0 inside `on:`, and a quoted key
EVERY = ('name: CI\n"on":\n  push:\n    branches: [main, \'lane/**\']\n    branches-ignore: [\'wip/**\']\n'
         "    paths-ignore: ['docs/**']  # docs need no tests\n    tags: ['v*']\n"
         "# the rest is the project's own\n  pull_request:\n    branches: [main]\n  schedule:\n"
         "    - cron: '0 3 * * *'\n  workflow_dispatch:\n  merge_group:\n  workflow_call:\n" + JOBS)
# an anchor defined under push and used under pull_request: kept when pull_request goes
ANCHORED = ("name: CI\non:\n  push:\n    branches: [main, 'lane/**']\n    paths-ignore: &docs-only ['docs/**']\n"
            "  pull_request:\n    paths-ignore: *docs-only\n" + JOBS)
# an anchor defined under pull_request and used under push: dropping pull_request would orphan it
ORPHANED = ("name: CI\non:\n  pull_request:\n    paths-ignore: &docs-only ['docs/**']\n  push:\n"
            "    branches: [main, 'lane/**']\n    paths-ignore: *docs-only\n" + JOBS)
# an anchor on push's branches that a kept pull_request uses
BRANCH_ANCHOR = ("name: CI\non:\n  push:\n    branches: &main-only [main, 'lane/**']\n  pull_request:\n"
                 "    branches: *main-only\n" + JOBS)
# indented by four, no pull_request and no concurrency
NO_PR = "name: CI\non:\n    push:\n        branches: [trunk, 'lane/**']\n" + JOBS
# with pull_request and its own filters
WITH_PR = ("name: CI\non:\n  push:\n    branches: [main, 'lane/**']\n  pull_request:\n    branches: [main]\n"
           "    paths: ['src/**']\n" + github.CONCURRENCY + JOBS)
OWN_CONCURRENCY = "name: CI\non:\n  push:\n    branches: [main, 'lane/**']\n" + REST
# already only on the lane, spelled its own way
LANE_ONLY = 'name: CI\non:\n  push:\n    branches:\n      - "lane/**"   # where the lane pushes\n' + JOBS
REWRITES = (USUAL, EVERY, ANCHORED, NO_PR, WITH_PR, OWN_CONCURRENCY)  # the fixtures a rewrite takes, some one way only
LANE = "lane/**"


def settings(**over):
    return parse({"provider": "github-actions", **over}, "f.toml", "App")


def provider(pull_requests: bool = False) -> github.GitHubActions:
    from test_ci import FakeGh

    return github.GitHubActions(Path("."), settings(pull_requests=pull_requests), run=FakeGh({}),
                                status=lambda: "operational")


def on_lines(text: str) -> list[str]:
    lines, block = text.split("\n"), github.on_block(text)
    assert block is not None
    return lines[block.line:block.end]


def full_tests_files() -> dict[str, str]:
    """The files of FullTestsGitHubTest (tests/test_ci.py): one CI workflow, a lane-only one with no name, and the
    workflows that are not the full tests."""
    return {
        f"{W}ci.yml": "name: CI\non:\n  push:\n    branches: [main, 'lane/**']\n  pull_request:\njobs:\n" + ROUTER,
        f"{W}docs.yml": "name: Docs\non:\n  pull_request:\njobs:\n" + ROUTER,
        f"{W}retry.yml": "name: CI retry\non:\n  workflow_run:\n    workflows: [CI]\njobs:\n" + ROUTER,
        f"{W}skills.yml": "name: Skills\non:\n  workflow_call:\njobs:\n" + ROUTER,
        f"{W}every.yml": "name: Every push\non: push\njobs:\n" + ROUTER,
        f"{W}codeql.yml": "name: CodeQL\non:\n  pull_request:\njobs: {}\n",
        github.ROUTER_PATH: github.render_router(settings()),
        f"{W}noname.yml": "on:\n  push:\n    branches:\n      - 'lane/**'\njobs:\n" + ROUTER,
    }


class TriggersTest(unittest.TestCase):
    def test_a_push_to_the_lane_only_and_no_pull_request(self):
        out = github.triggers(USUAL, False, "main")
        self.assertEqual(on_lines(out), ["on:", "  push:", f"    branches: ['{LANE}']{github.OWNED}"])
        self.assertEqual(out.split("\n")[4:], USUAL.split("\n")[5:])  # every line after on's block, byte for byte
        self.assertEqual(github.push_branches(out), [LANE])
        self.assertNotIn("pull_request", github.on_events(out))

    def test_every_other_event_and_filter_stays(self):
        out = github.triggers(EVERY, False, "main")
        diff = list(difflib.ndiff(EVERY.split("\n"), out.split("\n")))
        removed = [d[2:] for d in diff if d.startswith("- ")]
        added = [d[2:] for d in diff if d.startswith("+ ")]
        self.assertEqual(added, [f"    branches: ['{LANE}']{github.OWNED}"])
        self.assertEqual(removed, ["    branches: [main, 'lane/**']", "    branches-ignore: ['wip/**']",
                                   "  pull_request:", "    branches: [main]"])
        self.assertEqual(github.on_events(out), {"push", "schedule", "workflow_dispatch", "merge_group", "workflow_call"})
        self.assertIn("# the rest is the project's own", out)
        self.assertIn("    paths-ignore: ['docs/**']  # docs need no tests\n    tags: ['v*']", out)

    def test_pull_requests_on_keeps_or_adds_it(self):
        kept = github.triggers(WITH_PR, True, "main")
        self.assertIn("  pull_request:\n    branches: [main]\n    paths: ['src/**']\n", kept)  # as written
        self.assertEqual(github.push_branches(kept), [LANE])
        added = github.triggers(NO_PR, True, "trunk")
        self.assertIn("\n    pull_request:\n        branches: [trunk]\n", added)  # the workflow's own indentation
        self.assertIn("\n" + github.CONCURRENCY, added)  # at the top level, as the workflow had none
        self.assertEqual(github.concurrency_problems({f"{W}ci.yml": added}), [])
        self.assertEqual(github.on_events(added), {"push", "pull_request"})
        with self.assertRaises(TriggerError) as said:
            github.triggers(OWN_CONCURRENCY, True, "main")
        self.assertIn(github.CONCURRENCY, str(said.exception))  # the block to put in its place
        first = providers.problem_sentence(str(said.exception))  # after its sentence, which reads whole on its own
        self.assertNotIn(github.CONCURRENCY.strip(), first)
        self.assertFalse(first.endswith(":"), first)
        self.assertEqual(github.triggers(OWN_CONCURRENCY, False, "main").split("\n")[4:],
                         OWN_CONCURRENCY.split("\n")[4:])  # off, its concurrency is never touched

    def test_anchors_are_kept_or_the_rewrite_is_refused(self):
        out = github.triggers(ANCHORED, False, "main")
        self.assertIn("paths-ignore: &docs-only ['docs/**']", out)
        self.assertNotIn("*docs-only", out)
        for text, on, anchor in ((ORPHANED, False, "&docs-only"), (BRANCH_ANCHOR, True, "&main-only")):
            with self.subTest(anchor=anchor), self.assertRaisesRegex(TriggerError, anchor):
                github.triggers(text, on, "main")

    def test_a_workflow_not_of_the_full_tests_is_refused(self):
        for text in ("name: X\njobs: {}\n", "name: X\non: push\njobs: {}\n", "name: X\non: [push, pull_request]\n",
                     "name: X\non:\n  push: {branches: [main, 'lane/**']}\njobs: {}\n"):
            with self.subTest(text=text), self.assertRaises(TriggerError):
                github.triggers(text, False, "main")

    def test_applied_to_its_own_output_it_changes_nothing(self):
        for text in REWRITES:
            for on in (False, True):
                try:
                    once = github.triggers(text, on, "main")
                except TriggerError:
                    continue  # the fixture a rewrite refuses one way (a concurrency of its own, turned on)
                with self.subTest(text=text[:40], on=on):
                    self.assertEqual(github.triggers(once, on, "main"), once)
        self.assertEqual(github.triggers(LANE_ONLY, False, "main"), LANE_ONLY)  # byte-identical, however it spells it


class GitHubTriggersTest(unittest.TestCase):
    def test_only_the_full_tests_are_written_and_named(self):
        files, ci = full_tests_files(), f"{W}ci.yml"
        p = provider()
        written = p.trigger_files(files, "main")
        self.assertEqual(list(written), [ci])
        problems = p.trigger_problems(files, "main")
        self.assertEqual(problems, [f"{ci} also starts the full tests on a push to main and on every push to a pull "
                                    "request: run factory ci init, or save CI's settings, to rewrite its triggers"])
        after = {**files, **written}
        self.assertEqual((p.trigger_files(after, "main"), p.trigger_problems(after, "main")), ({}, []))
        self.assertEqual(p.full_tests(after), p.full_tests(files))
        on = provider(True)
        said = on.trigger_problems(files, "main")
        self.assertTrue(any(s.startswith(f"{W}noname.yml does not start the full tests on pull requests") for s in said),
                        said)
        after = {**files, **on.trigger_files(files, "main")}
        self.assertEqual((on.trigger_files(after, "main"), on.trigger_problems(after, "main")), ({}, []))
        self.assertEqual(on.full_tests(after), on.full_tests(files))
        orphaned = {**files, ci: ORPHANED}
        with self.assertRaisesRegex(TriggerError, rf"^{ci}: .*&docs-only"):
            p.trigger_files(orphaned, "main")
        self.assertTrue(any(s.startswith(f"{ci}: the factory cannot write its triggers") for s in
                            p.trigger_problems(orphaned, "main")))

    def test_a_branches_ignore_beside_the_lanes_branches_alone_is_named_and_rewritten(self):
        ci = f"{W}ci.yml"
        ignoring = ("name: CI\non:\n  push:\n    branches: ['lane/**']\n    branches-ignore: ['wip/**']\n" + JOBS)
        p, files = provider(), {ci: ignoring}
        self.assertEqual(p.trigger_problems(files, "main"),
                         [f"{ci} lists branches-ignore beside branches under push, which GitHub refuses: run factory ci "
                          "init, or save CI's settings, to rewrite its triggers"])
        written = p.trigger_files(files, "main")
        self.assertEqual(list(written), [ci])
        self.assertNotIn("branches-ignore", written[ci])
        self.assertEqual(p.trigger_problems(written, "main"), [])

    def test_what_starts_them_reads_in_plain_words(self):
        p = provider()
        self.assertEqual(p.trigger_words(USUAL), "a push to main and lane/**, and every push to a pull request")
        self.assertEqual(p.trigger_words(github.triggers(USUAL, False, "main")), "a push to lane/**")
        self.assertEqual(p.trigger_words(github.triggers(USUAL, True, "main")),
                         "a push to lane/**, and every push to a pull request")
        self.assertNotIn("`", " ".join(p.trigger_problems({f"{W}ci.yml": USUAL, f"{W}x.yml": ORPHANED}, "main")))
        ignoring = "name: CI\non:\n  push:\n    branches: ['lane/**']\n    branches-ignore: ['wip/**']\n" + JOBS
        self.assertEqual(p.trigger_words(ignoring), "a push to lane/** except wip/** (GitHub refuses this pair)")
        self.assertEqual(p.trigger_words(github.triggers(ignoring, False, "main")), "a push to lane/**")

    def test_a_workflow_waiting_on_their_runs_where_they_no_longer_run_is_named(self):
        files, p = full_tests_files(), provider()
        files = {**files, **p.trigger_files(files, "main")}
        deploy = "name: Deploy\non:\n  workflow_run:\n    workflows: [CI]\n    types: [completed]\n{}jobs: {{}}\n"
        never = p.trigger_problems({**files, f"{W}deploy.yml": deploy.format("    branches: [main]\n")}, "main")
        self.assertEqual(len(never), 1)
        self.assertIn(f"{W}deploy.yml waits for CI's runs on main", never[0])
        self.assertIn("will never start", never[0])
        for branches in ("    branches: ['**']\n", ""):
            with self.subTest(branches=branches):
                self.assertEqual(p.trigger_problems({**files, f"{W}deploy.yml": deploy.format(branches)}, "main"), [])


class GitHubTriggerContract(TriggerContract, unittest.TestCase):
    """GitHub Actions keeps the trigger rules."""

    def provider(self, pull_requests):  # type: ignore[override]
        return provider(pull_requests)

    def files(self):
        return {f"{W}ci.yml": "name: CI\non:\n  push:\n    branches: [main, 'lane/**']\n" + JOBS,
                f"{W}codeql.yml": "name: CodeQL\non:\n  pull_request:\njobs: {}\n"}

    def pull_request_only(self):
        return {f"{W}ci.yml": PR_ONLY}


# a workflow of the full tests with parts that run only on a pull request, each `if:` spelled another way, beside parts
# that run on the lane's push and ones this reading cannot be sure of
PR_ONLY = ("name: CI\non:\n  push:\n    branches: ['lane/**']\n  workflow_dispatch:\njobs:\n"
           "  review:\n    if: github.event_name == 'pull_request'\n    runs-on: x\n    steps:\n"
           "      - if: github.event_name == 'pull_request'  # a step of a job named already\n        run: x\n"
           "  test:\n    runs-on: x\n    steps:\n      - uses: actions/checkout@v4\n"
           "      - name: Review gate\n        if: >-\n          github.event_name == 'pull_request' &&\n"
           "          github.actor != 'bot'\n        run: check\n"
           "      - if: \"(github.event_name == 'pull_request')\"\n        id: proof\n        run: x\n"
           "      - run: |\n          echo settings\n        if: ${{ 'Pull_Request' == github.event_name }}\n"
           "      - name: Either\n        if: github.event_name == 'pull_request' || github.event_name == 'push'\n"
           "        run: x\n"
           "      - name: Unsure\n        if: contains(github.event_name, 'pull_request')\n        run: x\n"
           "      - name: Not on one\n        if: \"!(github.event_name == 'pull_request')\"\n        run: x\n")


class PullRequestOnlyTest(unittest.TestCase):
    def test_a_condition_that_holds_only_on_a_pull_request(self):
        for condition, only in (("github.event_name == 'pull_request'", True),
                                ("${{ github.event_name == 'pull_request' }}", True),
                                ("'PULL_REQUEST' == github.event_name", True),
                                ("always() && (github.event_name == 'pull_request' && x)", True),
                                ("(github.event_name == 'pull_request') || (github.event_name == 'pull_request' && x)",
                                 True),
                                ("github.event_name == 'pull_request' || github.event_name == 'push'", False),
                                ("!(github.event_name == 'pull_request')", False),
                                ("github.event_name != 'pull_request'", False),
                                ("(a) && (b)", False),
                                ("contains(github.event_name, 'pull_request')", False),
                                ("github.event_name == 'pull_request_target'", False),
                                ("github.event_name == 'pull_request' && ${{ x }}", False)):
            with self.subTest(condition):
                self.assertEqual(github.needs_pull_request(condition), only)

    def test_each_job_and_step_only_a_pull_request_runs_is_found_however_its_if_is_written(self):
        self.assertEqual(github.pull_request_only(PR_ONLY), [
            ("job review", "github.event_name == 'pull_request'"),
            ("step 'Review gate' of job test", "github.event_name == 'pull_request' && github.actor != 'bot'"),
            ("step 'proof' of job test", "(github.event_name == 'pull_request')"),
            ("step 4 of job test", "${{ 'Pull_Request' == github.event_name }}")])
        self.assertEqual(github.pull_request_only(JOBS), [])
        self.assertEqual(github.pull_request_only("name: x\non: push\n"), [])

    def test_the_check_names_them_in_the_full_tests_only_while_pull_requests_are_off(self):
        files = {f"{W}ci.yml": PR_ONLY, f"{W}docs.yml": "name: Docs\non:\n  pull_request:\njobs:" + PR_ONLY.split("jobs:")[1]}
        said = provider().never_run_problems(files)
        self.assertEqual(len(said), 4, said)
        self.assertTrue(all(s.startswith(f"{W}ci.yml: ") for s in said), said)  # docs.yml is not the full tests
        self.assertIn(f"{W}ci.yml: step 'Review gate' of job test runs only on a pull request (if: github.event_name == "
                      "'pull_request' && github.actor != 'bot'), and the full tests no longer start on one "
                      "([ci] pull_requests is off), so it never runs", said[1])
        self.assertNotIn("`", " ".join(said))
        self.assertEqual(provider(True).never_run_problems(files), [])


class RunLog:
    """A run log of the test's own (`FACTORY_RUNS_DB`)."""

    def runlog(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)  # type: ignore[attr-defined]
        env = mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": str(Path(tmp.name) / "runs.db")})
        env.start()
        self.addCleanup(env.stop)  # type: ignore[attr-defined]

    def waiting(self, project: str, events, match, subject: str = "", process: str = "feature") -> runlog.Run:
        run = runlog.start(project, "", process, target="task" if subject else "project", subject=subject)
        runlog.begin(run.id, "test")
        runlog.await_event(run.id, events, match)
        return runlog.get(run.id)


BRANCH = ("ci.branch_passed", "ci.branch_failed")


class BranchWaitsTest(RunLog, unittest.TestCase):
    def setUp(self):
        self.runlog()

    def test_only_open_runs_waiting_on_ci_on_a_branch_the_triggers_never_start(self):
        on_task = self.waiting("acme/App", BRANCH, {"branch": "factory/x"}, "F-1")
        on_project = self.waiting("acme/App", BRANCH, {"branch": "factory/y"}, process="quick")
        self.waiting("acme/App", BRANCH, {"commit": "abc123456789"}, "F-2")
        self.waiting("acme/App", BRANCH, {"branch": "lane/3"}, "F-3")  # a lane branch keeps its starts
        self.waiting("acme/App", ("ci.passed", "ci.failed"), {"branch": "main"}, "F-4")  # still told, by the tip
        self.waiting("acme/App", ("pr.merged",), {"branch": "factory/z"}, "F-5")
        ended = self.waiting("acme/App", BRANCH, {"branch": "factory/w"}, "F-6")
        runlog.finish(ended.id, "stopped")
        self.waiting("acme/Other", BRANCH, {"branch": "factory/x"}, "F-1")
        words = runlog.waiting(runlog.get(on_task.id)).words
        self.assertEqual(control.branch_waits("acme/App"),
                         [f"{on_task.id} (task F-1): {words}",
                          f"{on_project.id}: {runlog.waiting(runlog.get(on_project.id)).words}"])


TOML = '[ci]\ngate = "CI OK"\n'
SUITE = '\n[ci.suites.unit]\ncheck = "Tests"\n'


def sh(cwd, *args) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


class Repo(RunLog):
    """A project with `[ci]` and its workflows, committed and pushed to a bare origin as its default branch."""

    def repo(self, workflows: dict[str, str], toml: str = TOML) -> Path:
        tmp = Path(tempfile.mkdtemp())
        origin, work = tmp / "origin.git", tmp / "work"
        sh(tmp, "init", "-q", "--bare", "-b", "main", str(origin))
        sh(tmp, "clone", "-q", str(origin), str(work))
        sh(work, "remote", "set-url", "--push", "origin", str(origin))
        (work / W).mkdir(parents=True)
        (work / ".factory.toml").write_text(toml)
        for name, text in workflows.items():
            (work / name).write_text(text)
        sh(work, "add", ".")
        sh(work, "commit", "-q", "-m", "ci")
        sh(work, "push", "-q", "origin", "HEAD:refs/heads/main")
        sh(work, "fetch", "-q", "origin")
        return work

    def tree(self, root: Path) -> dict[str, str]:
        return {str(p.relative_to(root)): p.read_text() for p in sorted(root.rglob("*"))
                if p.is_file() and ".git" not in p.relative_to(root).parts}

    def project(self, root: Path) -> str:
        return config.load(root).project


def cli_run(root: Path, *args: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = cli.main(["--repo", str(root), *args])
    return code, out.getvalue()


class InitCheckTest(Repo, unittest.TestCase):
    def setUp(self):
        self.runlog()

    def test_init_writes_the_triggers_and_check_holds_them(self):
        root = self.repo({f"{W}ci.yml": USUAL.replace("  # lane/<n>: the lane tests a change", "")})
        code, said = cli_run(root, "check")
        self.assertEqual(code, 1)
        self.assertIn(f"{W}ci.yml also starts the full tests on a push to main and on every push to a pull request",
                      said)
        code, said = cli_run(root, "init")
        self.assertEqual(code, 0, said)
        self.assertIn(f"wrote the triggers of {W}ci.yml: the full tests start only where the factory starts them", said)
        self.assertEqual(github.push_branches((root / W / "ci.yml").read_text()), [LANE])
        code, said = cli_run(root, "check")
        self.assertEqual(code, 0, said)
        code, said = cli_run(root, "init")
        self.assertEqual(code, 0, said)
        self.assertNotIn("wrote the triggers", said)  # once written, nothing to write

    def test_check_names_a_part_that_runs_only_on_a_pull_request(self):
        root = self.repo({f"{W}ci.yml": PR_ONLY.replace("  workflow_dispatch:\n", "")})
        code, said = cli_run(root, "init")
        self.assertEqual(code, 0, said)
        code, said = cli_run(root, "check")
        self.assertEqual(code, 1, said)
        self.assertIn(f"{W}ci.yml: job review runs only on a pull request", said)

    def test_init_writes_no_trigger_it_cannot_or_while_a_run_waits_on_a_branch(self):
        root = self.repo({f"{W}ci.yml": USUAL}, TOML + SUITE)
        before = (root / W / "ci.yml").read_text()
        run = self.waiting(self.project(root), BRANCH, {"branch": "factory/x"}, "F-1")
        code, said = cli_run(root, "init")
        self.assertEqual(code, 1)
        self.assertIn(run.id, said)
        self.assertIn(control.END_WAITS, said)
        self.assertTrue((root / github.ROUTER_PATH).is_file() and (root / github.SUITE_PATH).is_file())
        self.assertEqual((root / W / "ci.yml").read_text(), before)
        runlog.finish(run.id, "stopped")
        (root / W / "ci.yml").write_text(ORPHANED)
        code, said = cli_run(root, "init")
        self.assertEqual(code, 1)
        self.assertIn(f"{W}ci.yml", said)
        self.assertIn("&docs-only", said)
        self.assertEqual((root / W / "ci.yml").read_text(), ORPHANED)
        self.assertTrue((root / github.ROUTER_PATH).is_file())


FACTORY_CI = "name: CI\non:\n  push:\n    branches: ['lane/**']\n" + JOBS  # the factory's starts, the setting off
DOCS = "name: Docs\non:\n  pull_request:\njobs:\n" + ROUTER  # not the full tests


class SettingsChangeTest(Repo, unittest.TestCase):
    def setUp(self):
        self.runlog()

    def change(self, root: Path, fields: dict[str, str]):
        return control.settings_change(config.load(root), "", fields)(root)

    def test_a_ci_change_rewrites_the_triggers_beside_the_router(self):
        root = self.repo({f"{W}ci.yml": FACTORY_CI, f"{W}docs.yml": DOCS})
        touched, title, body = self.change(root, {"pull_requests": "true"})
        self.assertEqual(touched, [".factory.toml", f"{W}ci.yml"])
        self.assertIn("pull_requests = true", (root / ".factory.toml").read_text())
        ci = (root / W / "ci.yml").read_text()
        self.assertIn("pull_request", github.on_events(ci))
        self.assertIn(github.CONCURRENCY, ci)
        self.assertEqual((root / W / "docs.yml").read_text(), DOCS)
        self.assertIn(f"Rewritten to match (`factory ci init`): `{W}ci.yml`.", body)
        stale = self.repo({f"{W}ci.yml": USUAL, f"{W}docs.yml": DOCS})
        touched, title, body = self.change(stale, {"gate": "CI OK"})  # no value changed
        self.assertEqual((touched, title), ([f"{W}ci.yml"], "ci: the test workflows' triggers"))
        self.assertEqual((stale / ".factory.toml").read_text(), TOML)
        done = self.repo({f"{W}ci.yml": FACTORY_CI})
        with self.assertRaisesRegex(CiSettingsError, "nothing to change"):
            self.change(done, {"gate": "CI OK"})

    def test_a_ci_change_is_refused_while_a_run_waits_on_a_branch_or_a_trigger_cannot_be_written(self):
        root = self.repo({f"{W}ci.yml": USUAL})
        run = self.waiting(self.project(root), BRANCH, {"branch": "factory/x"}, "F-1")
        before = self.tree(root)
        for fields in ({"pull_requests": "true"}, {"gate": "Tests"}):  # every change, while the triggers differ
            with self.subTest(fields=fields), self.assertRaises(CiSettingsError) as said:
                self.change(root, fields)
            self.assertIn(f"\n- {run.id}", str(said.exception))  # a run a line
            self.assertTrue(str(said.exception).endswith(f"\n{control.END_WAITS}"))
            self.assertEqual(self.tree(root), before)
        done = self.repo({f"{W}ci.yml": FACTORY_CI})
        touched, _, _ = self.change(done, {"gate": "Tests"})  # no rewrite pending: the same wait refuses nothing
        self.assertEqual(touched, [".factory.toml"])
        runlog.finish(run.id, "stopped")
        orphaned = self.repo({f"{W}ci.yml": ORPHANED})
        before = self.tree(orphaned)
        with self.assertRaisesRegex(CiSettingsError, "the test workflows' triggers cannot be written"):
            self.change(orphaned, {"gate": "Tests"})
        self.assertEqual(self.tree(orphaned), before)

    def test_the_preview_lists_the_rewritten_workflows_and_refuses_as_the_change_does(self):
        root = self.repo({f"{W}ci.yml": USUAL, f"{W}docs.yml": DOCS})
        shown = control.settings_preview(root, {"gate": "Tests"})
        row = (control.TRIGGER_ROW.format(f"{W}ci.yml"), "a push to main and lane/**, and every push to a pull request",
               "a push to lane/**")  # what starts them now and after, never only a path
        self.assertEqual((shown.rows[0][0], shown.rows[-1], shown.off_pull_requests), ("Gate", row, ("CI",)))
        self.assertEqual(control.settings_preview(root, {"gate": "CI OK"}), control.Preview([row], ("CI",)))
        on = control.settings_preview(root, {"pull_requests": "true"})  # they go on starting on pull requests
        self.assertEqual((on.rows[-1][2], on.off_pull_requests),
                         ("a push to lane/**, and every push to a pull request", ()))
        run = self.waiting(self.project(root), BRANCH, {"branch": "factory/x"}, "F-1")
        with self.assertRaises(CiSettingsError) as said:
            control.settings_preview(root, {"gate": "Tests"})
        self.assertIn(run.id, str(said.exception))
        self.assertIn(control.END_WAITS, str(said.exception))


class ReplayTest(unittest.TestCase):
    def test_the_measured_runs_start_only_at_landing(self):
        fixture = json.loads((Path(__file__).parent / "fixtures" / "ci" / "runs-2026-12-26.json").read_text())
        runs = fixture["runs"]
        self.assertTrue(runs)

        def starts(text: str, run: dict[str, str]) -> bool:
            if run["event"] == "pull_request":
                return "pull_request" in github.on_events(text)
            return run["event"] == "push" and any(glob_regex(b).match(run["branch"])
                                                  for b in github.push_branches(text) or [])
        for text in (USUAL, EVERY, ANCHORED, NO_PR):
            for on in (False, True):
                written = github.triggers(text, on, "main")
                with self.subTest(text=text[:40], on=on):
                    for run in runs:
                        landing = run["event"] == "push" and run["branch"].startswith("lane/")
                        pr = run["event"] == "pull_request"
                        self.assertEqual(starts(written, run), landing or (on and pr), run)


if __name__ == "__main__":
    unittest.main()
