"""`gh.run` and `factory gh` (plugins/factory/sfactory/tasks/steps.py `client`, tasks/gh.py): the step runs the tracker's
own client exactly as given and records it, and refuses what is no write to the project's tracker; the face sends the
arguments, the folder and its stdin to the engine and gives back what `gh` printed and its exit; whom `gh` acts as has
one owner (sfactory/gh.py `env`). A stub `gh` stands in for GitHub's, and a stub build's `python` for the engine's
CLI (tests/ runs with the standard library alone).
Run: python3 -m unittest discover -s tests"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(ROOT / "plugins" / "factory"))
sys.path.insert(0, str(ROOT / "tests"))

from sfactory import engine as engine_mod  # noqa: E402
from sfactory import gh as gh_mod  # noqa: E402
from sfactory import config, runlog  # noqa: E402
from sfactory.tasks import around, steps  # noqa: E402
from sfactory.tasks.around import github as gh_table  # noqa: E402
from sfactory.tasks import gh as tasks_gh  # noqa: E402
from sfactory.tasks.providers import github as github_provider  # noqa: E402
from test_flow import git, make_project  # noqa: E402

PLUGIN = ROOT / "plugins" / "factory"
NOT_PLANNED = 'gh -R o/r issue close 1 --reason "not planned"'  # names the tracker's repo, so the hook routes it


def stub_gh(folder: Path) -> tuple[Path, Path]:
    """A `gh` that records each call (its arguments, folder, stdin, token and GH_REPO) and answers: `fail` in its
    arguments exits 3 with GitHub's words; the adapter's read of nodes (a GraphQL body on stdin, its IDs a variable)
    answers each one's repository from `nodes.json` beside it (null for one it does not hold), or, with `nodes.fail`
    beside it, exits 1 with GitHub's refusal of a bad credential; `api` prints JSON, as GitHub's does."""
    log = folder / "gh.log"
    gh = folder / "gh"
    gh.write_text(f"""#!{sys.executable}
import json, os, sys
stdin = sys.stdin.read()
with open({str(log)!r}, "a") as f:
    f.write(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd(), "stdin": stdin,
                        "token": os.environ.get("GH_TOKEN", ""), "repo": os.environ.get("GH_REPO", "")}}) + "\\n")
if sys.argv[1:3] == ["api", "graphql"] and "nodes(ids: $ids)" in stdin:
    if os.path.exists({str(folder / "nodes.fail")!r}):
        print("HTTP 401: Bad credentials (https://api.github.com/graphql)", file=sys.stderr)
        sys.exit(1)
    known = json.load(open({str(folder / "nodes.json")!r})) if os.path.exists({str(folder / "nodes.json")!r}) else {{}}
    print(json.dumps({{"data": {{"nodes": [{{"repository": {{"nameWithOwner": known[i]}}}} if i in known else None
                                         for i in json.loads(stdin)["variables"]["ids"]]}}}}))
    sys.exit(0)
if "fail" in sys.argv:
    print("GitHub said no", file=sys.stderr)
    sys.exit(3)
print("{{}}" if sys.argv[1:2] == ["api"] else "closed")
print("a note from gh", file=sys.stderr)
""")
    gh.chmod(0o755)
    return gh, log


def calls(log: Path) -> list[dict]:
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def caller(base: Path) -> Path:
    """The folder a session is in: a checkout whose origin is the tracker's repo on GitHub."""
    here = base / "caller"
    here.mkdir()
    subprocess.run(["git", "init", "-q", str(here)], check=True)
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/o/r.git"], cwd=here, check=True)
    return here.resolve()


class Step(unittest.TestCase):
    """`steps.client`, gh.run's one step, on a project whose tracker is GitHub with a stub `gh`."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        patch = mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(self.base / "state"),
                                             "FACTORY_TASKS_DB": str(self.base / "tasks.db")})
        patch.start()
        self.addCleanup(patch.stop)
        self.gh, self.log = stub_gh(self.base)
        self.repo = make_project(self.base)
        self.here = caller(self.base)
        self.tracker(f'[tracker]\nkind = "github"\nrepo = "o/r"\ngh = "{self.gh}"\n')

    def tracker(self, text: str | None) -> None:
        path = self.repo / ".factory/tasks.toml"
        if text is None:
            path.unlink()
        else:
            path.write_text(text)
        git("add", "-A", cwd=self.repo)
        git("commit", "-qm", "tasks", cwd=self.repo)
        git("push", "-q", "origin", "main", cwd=self.repo)

    def run_step(self, argv: object, cwd: Path | None = None, stdin: str = "") -> tuple[str, dict]:
        run = runlog.start(config.load(self.repo).project, str(self.repo), "gh-run")
        result = self.base / f"{run.id}.json"
        env = {"FACTORY_RUN": run.id, "FACTORY_RESULT": str(result),
               "FACTORY_DATA_ARGV": argv if isinstance(argv, str) else json.dumps(argv),
               "FACTORY_DATA_CWD": str(cwd or self.here), "FACTORY_DATA_STDIN": stdin}
        try:
            said = steps.client(env, self.repo)
        finally:
            runlog.finish(run.id, "ok")
        return said, json.loads(json.loads(result.read_text())["summary"]) if result.exists() else {}

    def test_it_runs_gh_as_given_in_the_callers_folder_and_records_it(self):
        argv = ["issue", "close", "1", "--reason", "not planned"]
        said, record = self.run_step(argv)
        [call] = calls(self.log)
        self.assertEqual((call["argv"], Path(call["cwd"]).resolve(), call["stdin"]), (argv, self.here, ""))
        self.assertEqual(record, {"command": "gh issue close 1 --reason 'not planned'", "cwd": str(self.here), "exit": 0,
                                  "stdout": "closed\n", "stderr": "a note from gh\n"})
        self.assertEqual(json.loads(said), record)

    def test_a_heredoc_reaches_gh_as_given(self):
        self.run_step(["issue", "comment", "1", "--body-file", "-"], stdin="line one\nline 'two'\n")
        [call] = calls(self.log)
        self.assertEqual(call["stdin"], "line one\nline 'two'\n")

    def test_a_failing_gh_fails_the_step_with_its_words_and_still_leaves_its_record(self):
        run = runlog.start(config.load(self.repo).project, str(self.repo), "gh-run")
        result = self.base / "failed.json"
        env = {"FACTORY_RUN": run.id, "FACTORY_RESULT": str(result), "FACTORY_DATA_CWD": str(self.here),
               "FACTORY_DATA_ARGV": json.dumps(["issue", "close", "1", "fail"])}
        with self.assertRaisesRegex(steps.StepError, "exited 3: GitHub said no"):
            steps.client(env, self.repo)
        self.assertEqual(json.loads(json.loads(result.read_text())["summary"])["exit"], 3)
        self.assertEqual(len(calls(self.log)), 1)  # one run, one call

    def test_an_api_call_with_a_folder_and_a_file_to_read_is_refused_and_no_gh_runs(self):
        (self.here / "note.md").write_text("from a file\n")
        for argv in (["-R", "o/r", "issue", "comment", "1", "--body-file", "/etc/passwd"],
                     ["api", "repos/o/r/issues/1/comments", "-F", "body=@note.md"]):
            with self.subTest(argv), self.assertRaisesRegex(steps.StepError, "has gh read"):
                self.run_step(argv, cwd=self.here)  # a folder sent, as the Desk's and the API's form may
        self.assertEqual(calls(self.log), [])
        self.run_step(["-R", "o/r", "issue", "comment", "1", "--body-file", "-"], stdin="a note")  # stdin is no file
        self.assertEqual([c["stdin"] for c in calls(self.log)], ["a note"])

    def test_a_graphql_write_runs_only_when_every_node_it_names_is_in_the_trackers_repo(self):
        (self.base / "nodes.json").write_text(json.dumps({"I_mine": "o/r", "I_theirs": "other/repo"}))
        theirs = ["api", "graphql", "-f", 'query=mutation { deleteIssue(input: {issueId: "I_theirs"}) { clientMutationId } }']
        with self.assertRaisesRegex(steps.StepError, r"I_theirs \(other/repo\).*not the project's tracker"):
            self.run_step(theirs)
        [read] = calls(self.log)  # the adapter's one read ran, its IDs a variable; the mutation did not
        self.assertEqual((read["argv"][:3], json.loads(read["stdin"])["variables"]), (["api", "graphql", "--input"],
                                                                                      {"ids": ["I_theirs"]}))
        mine = ["api", "graphql", "-f", 'query=mutation { closeIssue(input: {issueId: "I_mine"}) { clientMutationId } }']
        self.run_step(mine)
        _, read, ran = calls(self.log)
        self.assertEqual(json.loads(read["stdin"])["variables"], {"ids": ["I_mine"]})
        self.assertEqual(ran["argv"], mine)

    def test_a_write_is_held_to_the_adapters_repo_not_the_folder_the_run_names(self):
        git("remote", "set-url", "--push", "origin", git("remote", "get-url", "origin", cwd=self.repo), cwd=self.repo)
        git("remote", "set-url", "origin", "https://github.com/o/r.git", cwd=self.repo)  # the project is o/r on GitHub
        self.tracker(f'[tracker]\nkind = "github"\ngh = "{self.gh}"\n')  # no `[tracker] repo`: the adapter's is o/r
        theirs = self.base / "theirs"
        theirs.mkdir()
        subprocess.run(["git", "init", "-q", str(theirs)], check=True)
        subprocess.run(["git", "remote", "add", "origin", "https://github.com/other/repo.git"], cwd=theirs, check=True)
        (self.base / "nodes.json").write_text(json.dumps({"I_theirs": "other/repo"}))
        with self.assertRaisesRegex(steps.StepError, r"I_theirs \(other/repo\), not the project's tracker \(o/r\)"):
            self.run_step(["api", "graphql", "-f", 'query=mutation { deleteIssue(input: {issueId: "I_theirs"}) { x } }'],
                          cwd=theirs)
        self.run_step(["issue", "close", "5"], cwd=theirs)  # names no repo: gh lands it in the adapter's, whatever the folder
        read, ran = calls(self.log)
        self.assertEqual((read["argv"][:2], ran["argv"], ran["repo"]), (["api", "graphql"], ["issue", "close", "5"], "o/r"))

    def test_gh_lands_where_the_adapter_says_not_where_the_folder_points_it(self):
        fork = self.base / "fork"  # origin is the tracker's repo; gh's default (`gh repo set-default`) is another repo
        fork.mkdir()
        for args in (["init", "-q"], ["remote", "add", "origin", "https://github.com/o/r.git"],
                     ["remote", "add", "upstream", "https://github.com/other/repo.git"],
                     ["config", "remote.upstream.gh-resolved", "base"]):
            subprocess.run(["git", *args], cwd=fork, check=True)
        for argv in (["issue", "close", "5"], ["api", "-X", "POST", "repos/{owner}/{repo}/issues/5/comments", "-f", "body=x"]):
            with self.subTest(argv):
                self.run_step(argv, cwd=fork)
                self.assertEqual((calls(self.log)[-1]["argv"], calls(self.log)[-1]["repo"]), (argv, "o/r"))

    def test_a_body_that_starts_with_a_dash_runs_as_given(self):
        argv = ["issue", "comment", "5", "--body", "- shipped"]
        self.run_step(argv)
        self.assertEqual([c["argv"] for c in calls(self.log)], [argv])

    def test_a_failed_read_of_what_a_mutation_names_refuses_it_and_the_mutation_never_runs(self):
        (self.base / "nodes.fail").write_text("")
        with self.assertRaisesRegex(steps.StepError, r"the read of what it names failed: .*Bad credentials"):
            self.run_step(["api", "graphql", "-f", 'query=mutation { closeIssue(input: {issueId: "I_mine"}) { x } }'])
        [read] = calls(self.log)  # the read alone: no mutation ran
        self.assertIn("nodes(ids: $ids)", read["stdin"])

    def test_a_flags_value_in_the_same_word_is_refused_and_no_gh_runs(self):
        for argv in (["issue", "comment", "1", "-F/etc/passwd"], ["api", "repos/o/r/issues/1/comments", "-Fbody=@/etc/passwd"],
                     ["issue", "close", "1", "-Rother/repo"], ["issue", "comment", "1", "-iFx"]):
            with self.subTest(argv), self.assertRaisesRegex(steps.StepError, "a flag with its value in the same word"):
                self.run_step(argv)
        self.assertEqual(calls(self.log), [])

    def test_a_gh_that_cannot_start_fails_with_the_adapters_words(self):
        self.tracker(f'[tracker]\nkind = "github"\nrepo = "o/r"\ngh = "{self.base / "no-such-gh"}"\n')
        with self.assertRaisesRegex(steps.StepError, "gh could not run"):
            self.run_step(["issue", "close", "1"])

    def test_what_is_no_write_to_the_projects_tracker_is_refused_and_no_gh_runs(self):
        for argv, said in ((["issue", "list"], "is no write"), (["pr", "create", "--fill"], "is no write"),
                           (["-R", "other/repo", "issue", "close", "1"], "not the project's tracker"),
                           ([], "a JSON list of text"), ('{"a": 1}', "a JSON list of text"), ("[1, 2]", "a JSON list")):
            with self.subTest(argv):
                with self.assertRaisesRegex(steps.StepError, said):
                    self.run_step(argv)
        with self.assertRaisesRegex(steps.StepError, "is not on this machine"):
            self.run_step(["issue", "close", "1"], cwd=self.base / "gone")
        self.assertEqual(calls(self.log), [])

    def test_a_tracker_with_no_client_of_its_own_or_none_at_all_is_refused(self):
        for text, said in (('[tracker]\nkind = "memory"\nboard = "b"\n', "can't run the tracker's own command-line client"),
                           ('[tracker]\nkind = "jira"\nurl = "https://x.atlassian.net"\nproject = "FO"\n',
                            "can't run the tracker's own command-line client"),
                           (None, "no tracker")):
            with self.subTest(text):
                self.tracker(text)
                with self.assertRaisesRegex(steps.StepError, said):
                    self.run_step(["issue", "close", "1"])
        self.assertEqual(calls(self.log), [])


class Face(unittest.TestCase):
    """`factory gh` against a stand-in engine CLI: a real child process, the current build's `python`."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.share = self.base / "share"
        python = self.share / "builds" / "b1" / ".venv" / "bin" / "python"
        python.parent.mkdir(parents=True)
        (self.share / "current").write_text("b1\n")
        self.sent, self.answer = self.base / "engine.log", self.base / "answer.json"
        python.write_text(f"""#!{sys.executable}
import json, sys
with open({str(self.sent)!r}, "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
sys.stdout.write(open({str(self.answer)!r}).read())
""")
        python.chmod(0o755)
        for name, value in (("BUILDS", self.share / "builds"), ("CURRENT", self.share / "current")):
            patch = mock.patch.object(engine_mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.answers(exit=0, stdout="closed\n", stderr="a note from gh\n")
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        for name in gh_table.ENVIRONMENT:
            os.environ.pop(name, None)

    def answers(self, outputs: list | None = None, **record: object) -> None:
        if outputs is None:
            outputs = [{"step": "run", "summary": json.dumps({"command": "gh …", "cwd": "/x", **record}), "why": None}]
        self.answer.write_text(json.dumps({"ok": record.get("exit", 1) == 0, "run": "r1", "outputs": outputs}))

    def inputs(self) -> list[dict[str, str]]:
        found = []
        for line in self.sent.read_text().splitlines():
            argv = json.loads(line)
            self.assertEqual(argv[:6], ["-m", "engine.cli", "task", "act", "--project", "o/r"])
            self.assertIn("--wait", argv)
            found.append(dict(argv[i + 1].split("=", 1) for i, w in enumerate(argv) if w == "--input"))
        return found

    def face(self, argv: list[str], stdin: str = "") -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(stdin)), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = tasks_gh.main(argv, SimpleNamespace(project="o/r"))
        return code, out.getvalue(), err.getvalue()

    def test_it_prints_what_gh_printed_on_its_streams_and_exits_with_its_exit(self):
        self.assertEqual(self.face(["issue", "close", "1"]), (0, "closed\n", "a note from gh\n"))
        self.answers(exit=3, stdout="", stderr="GitHub said no\n")
        self.assertEqual(self.face(["issue", "close", "1"]), (3, "", "GitHub said no\n"))
        [sent, _] = self.inputs()
        self.assertEqual((json.loads(sent["argv"]), sent["cwd"]), (["issue", "close", "1"], str(Path.cwd())))
        self.assertNotIn("stdin", sent)  # no word of gh's asks for it: nothing is read

    def test_stdin_is_sent_when_a_word_is_one_of_ghs_own_for_it(self):
        for argv in (["issue", "comment", "1", "--body-file", "-"], ["api", "repos/o/r/issues/1/comments", "-F", "body=@-"],
                     ["issue", "comment", "1", "--body-file=-"], ["api", "repos/o/r/issues", "--input", "-"]):
            self.face(argv, stdin="The note.\nWith 'quotes' and $HOME.\n")
        self.assertEqual([i["stdin"] for i in self.inputs()], ["The note.\nWith 'quotes' and $HOME.\n"] * 4)

    def test_usage_refusals_and_a_missing_engine_say_why(self):
        code, out, err = self.face([])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("usage: factory gh", err)
        code, out, err = self.face(["--help"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("usage: factory gh", out)
        self.answer.write_text(json.dumps({"error": {"code": "refused", "message": "In memory · b can't run the client"}}))
        self.assertEqual(self.face(["issue", "close", "1"])[::2], (1, "factory gh: In memory · b can't run the client\n"))
        self.answers(outputs=[{"step": "run", "summary": "", "why": {"text": "`gh issue list` is no write"}}])
        self.assertEqual(self.face(["issue", "list"])[::2], (1, "factory gh: `gh issue list` is no write\n"))
        self.answer.write_text("not json")
        self.assertEqual(self.face(["issue", "close", "1"])[0], 1)
        (self.share / "current").unlink()
        code, _, err = self.face(["issue", "close", "1"])
        self.assertEqual(code, 1)
        self.assertIn("not installed", err)

    def test_a_file_gh_would_read_is_sent_as_its_text_on_standard_input(self):
        note = self.base / "note.md"
        note.write_text("From a file, with 'quotes'.\n")
        self.face(["issue", "comment", "1", "--body-file", str(note)])
        self.face(["api", "repos/o/r/issues/1/comments", "-F", f"body=@{note}"])
        first, second = self.inputs()
        self.assertEqual(json.loads(first["argv"]), ["issue", "comment", "1", "--body-file", "-"])
        self.assertEqual(json.loads(second["argv"]), ["api", "repos/o/r/issues/1/comments", "-F", "body=@-"])
        self.assertEqual([first["stdin"], second["stdin"]], ["From a file, with 'quotes'.\n"] * 2)
        code, out, err = self.face(["issue", "comment", "1", "--body-file", str(self.base / "gone.md")])
        self.assertEqual((code, out), (1, ""))
        self.assertIn(f"factory gh: could not read {self.base / 'gone.md'}", err)
        self.assertEqual(len(self.inputs()), 2)  # no run for a file that does not read

    def test_ghs_own_variables_set_here_are_refused_and_no_run_starts(self):
        for name in ("GH_REPO", "GH_HOST", "GH_TOKEN", "GH_CONFIG_DIR", "XDG_CONFIG_HOME"):
            with self.subTest(name), mock.patch.dict(os.environ, {name: "x"}):
                code, out, err = self.face(["issue", "close", "1"])
                self.assertEqual((code, out), (1, ""))
                self.assertIn(f"factory gh: {name} is set here", err)
        self.assertFalse(self.sent.exists())

    def test_the_hooks_rewrite_run_by_sh_reaches_the_face_with_the_same_arguments(self):
        here = caller(self.base)
        (here / ".factory.toml").write_text("")
        routed = around.route(NOT_PLANNED, "github", {}, str(here)).command
        bin_ = self.base / "bin"
        bin_.mkdir()
        (bin_ / "factory").write_text(f'#!/bin/sh\nexec sh "{PLUGIN / "launch"}" sfactory "$@"\n')
        (bin_ / "factory").chmod(0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith("FACTORY_RUN")}
        env |= {"PATH": f"{bin_}{os.pathsep}{env['PATH']}", "FACTORY_ENGINE_HOME": str(self.share)}
        done = subprocess.run(["sh", "-c", routed], cwd=here, env=env, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (0, "closed\n"), done.stderr)
        [sent] = self.inputs()
        self.assertEqual(json.loads(sent["argv"]), ["-R", "o/r", "issue", "close", "1", "--reason", "not planned"])
        self.assertEqual(Path(sent["cwd"]).resolve(), here)
        heredoc = "factory gh issue comment 1 --body-file - <<'EOF'\nThe note, whole.\nEOF"
        subprocess.run(["sh", "-c", heredoc], cwd=here, env=env, capture_output=True, text=True, check=True)
        self.assertEqual(self.inputs()[1]["stdin"], "The note, whole.\n")


class OneCredential(unittest.TestCase):
    """Whom `gh` acts as is sfactory/gh.py `env()` alone: `factory gh` and a typed write both see a change there."""

    def test_the_client_and_a_typed_write_both_take_gh_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            gh, log = stub_gh(Path(tmp))
            with mock.patch.object(gh_mod, "env", lambda: {**os.environ, **gh_mod.ENV, "GH_TOKEN": "the-factory's"}):
                tracker = github_provider.GitHubTracker(
                    SimpleNamespace(tracker={"repo": "o/r", "gh": str(gh)}, map={}), Path(tmp))
                tracker.client(["issue", "close", "1"], Path(tmp), "")
                rest, _ = github_provider.gh_transport(str(gh))
                rest("POST", "repos/o/r/issues/1/comments", {"body": "a note"})
            self.assertEqual([c["token"] for c in calls(log)], ["the-factory's", "the-factory's"])


if __name__ == "__main__":
    unittest.main()
