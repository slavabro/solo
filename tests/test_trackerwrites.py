"""The writes a tracker's own client makes, and how the hook routes them (plugins/factory/sfactory/tasks/around/): each
kind's table against the catalog, the CLI's parser and the port's kinds; the rewrite, byte for byte; what is routed and
what passes; the hook's answer. Standard library only, no `gh` run.
Run: python3 -m unittest discover -s tests"""

from __future__ import annotations

import ast
import json
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(ROOT / "plugins" / "factory"))
sys.path.insert(0, str(ROOT / "tests"))

from sfactory import agentresult, config, gitfacts, guard, identity, projectfacts  # noqa: E402
from sfactory.tasks import around, port  # noqa: E402
from sfactory.tasks import cli as tasks_cli  # noqa: E402
from sfactory.tasks import settings as task_settings  # noqa: E402
from sfactory.tasks.around import github as gh_table  # noqa: E402
from shipped import shipped_project  # noqa: E402

HOOKS = ROOT / "plugins" / "factory" / "hooks" / "hooks.json"
VERB_ACTION = {"new": "task.create", "change": "task.update", "drop": "task.drop", "note": "task.note"}
TRACKER = {"repo": "o/r"}
MINE = "o/r"  # the tracker's repo as the adapter resolves it (`place`), which the step compares against


def kinds_modules() -> list:
    return around.kind_modules()


def prefilter() -> list[str]:
    """The literal shapes the hook's shell matches before it starts Python."""
    command = json.loads(HOOKS.read_text())["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    return re.findall(r"\*'([^']+)'\*", command)


def checkout(base: Path, origin: str = "https://github.com/o/r.git") -> Path:
    repo = base / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "remote", "add", "origin", origin], cwd=repo, check=True)
    return repo


class Tables(unittest.TestCase):
    def test_each_kinds_module_names_a_registered_kind_and_has_every_part(self):
        modules = kinds_modules()
        self.assertIn(gh_table, modules)
        catalog = shipped_project().catalog.actions
        for module in modules:
            with self.subTest(module.__name__):
                self.assertIn(module.__name__.rsplit(".", 1)[1], port.kinds())
                for part in ("SHAPE", "CLIENT", "ENVIRONMENT", "ROUTE", "ACTION", "WRITES", "calls", "found", "ours",
                             "refuses"):
                    self.assertTrue(hasattr(module, part), part)
                self.assertEqual(catalog[module.ACTION]["needs"], "client")

    def test_each_rows_command_parses_with_the_cli_and_its_verb_runs_the_rows_action(self):
        catalog = shipped_project().catalog.actions
        parser = tasks_cli.parser()
        for module in kinds_modules():
            for row in module.WRITES:
                with self.subTest(row.what):
                    words = shlex.split(row.command.replace("{key}", "12"))
                    self.assertEqual(words[:2], ["factory", "task"])
                    parsed = parser.parse_args(words[2:])
                    self.assertTrue(row.command)
                    if row.action:
                        self.assertIn(row.action, catalog)
                        self.assertEqual(VERB_ACTION.get(parsed.cmd), row.action)

    def test_the_guard_matches_every_kinds_shape_and_the_shells_literal_copies_it(self):
        shapes = prefilter()
        self.assertTrue(shapes)
        for module in kinds_modules():
            lines = [f"{module.CLIENT} {sub} 1" for row in module.WRITES for sub in getattr(row, "gh", ())]
            lines += [f"{module.CLIENT} api -X POST repos/o/r/issues", f"{module.CLIENT} -R o/r issue close 1",
                      f"{module.CLIENT} --repo o/r issue close 1"]
            for line in lines:
                with self.subTest(line):
                    self.assertTrue(module.SHAPE.search(line))
                    self.assertTrue(guard.tracker_shape().search(line))
                    self.assertTrue(any(s in line + " " for s in shapes))

    def test_the_generic_part_names_no_tracker(self):
        tree = ast.parse(Path(around.__file__).read_text())
        source = ast.unparse(tree.body[1:])  # the code, past the docstring (which names GitHub as its example)
        for word in (r"\bgh\b", r"factory gh", r"gh\.run"):
            self.assertIsNone(re.search(word, source), word)

    def test_projectfacts_owns_the_names_and_reads_the_tracker_as_the_settings_do(self):
        self.assertEqual(config.CONFIG_NAME, projectfacts.CONFIG_NAME)
        self.assertEqual(config.Sdlc().dir, projectfacts.SDLC_DIR)
        self.assertEqual(task_settings.FILE, projectfacts.TASKS_FILE)
        text = '[tracker]\nkind = "github"\nrepo = "o/r"\ngh = "/opt/gh"\n\n[tracker.map]\nbucket = "milestone"\n'
        with tempfile.TemporaryDirectory() as tmp:
            repo = checkout(Path(tmp))
            (repo / ".factory.toml").write_text('[sdlc]\ndir = "sdlc"\n')
            (repo / "sdlc").mkdir()
            (repo / "sdlc" / "tasks.toml").write_text(text)
            managed = projectfacts.load(str(repo / "sdlc"))
        parsed = task_settings.parse(text, "tasks.toml")
        self.assertEqual((managed.tracker_kind, dict(managed.tracker)), (parsed.tracker_kind, dict(parsed.tracker)))

    def test_the_simple_commands_are_what_they_were_and_the_lane_rule_still_matches(self):
        self.assertEqual(agentresult.simple_commands("a && b || c; d | e\nf"), ["a", "b", "c", "d", "e", "f"])
        self.assertEqual(agentresult.simple_commands("cat <<'EOF'\nx && y\nEOF\nls -l"), ["cat <<'EOF'", "ls -l"])
        self.assertEqual(agentresult.simple_commands("x &&& y; ;z"), ["x", "& y", "z"])
        line = "echo hi\ncat <<-EOF > f\n  body; x\n  EOF\n  git status"
        for at, text in agentresult.command_spans(line):
            self.assertEqual(line[at:at + len(text)], text)
        lands = [p for p in agentresult.simple_commands("x && factory pr queue 3 && gh pr merge 1")
                 if any(rx.search(p) for rx in guard.LANDING)]
        self.assertEqual(lands, ["factory pr queue 3", "gh pr merge 1"])
        self.assertFalse(any(rx.search('git commit -m "factory pr queue"') for rx in guard.LANDING))


class Rewrite(unittest.TestCase):
    """The routed command is the original with each routed `gh` word replaced by `factory gh`, and nothing else."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.repo = checkout(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def route(self, command: str, tracker: dict | None = None):
        return around.route(command, "github", TRACKER if tracker is None else tracker, str(self.repo))

    def test_every_argument_is_kept_byte_for_byte(self):
        heredoc = "gh -R o/r issue comment 1 --body-file - <<'EOF'\nDone, see the PR.\ngh issue close 2\nEOF"
        api = "gh api repos/o/r/issues/1/comments -F body=@- <<'EOF'\nA note with \"quotes\".\nEOF"
        cases = {  # the command: whether it is spelled `gh` and starts a word outside quotes (shlex is checked)
            'gh -R o/r issue close 1 --reason "not planned"': True,
            """gh issue edit 3 --repo o/r --title 'it'"'"'s "x"'""": True,
            "gh issue edit 3 --body-file F --repo=o/r": True,
            "gh api repos/o/r/issues/1/comments -F body=@F": True,
            heredoc: True,
            api: True,
            "a && gh -R o/r issue close 1 | tee x": True,
            "VAR=x gh -R o/r issue close 1": True,
            "sh -c 'gh -R o/r issue close 1'": False,
            "x=$(gh -R o/r issue close 1)": False,
            "/usr/bin/gh -R o/r issue close 1": False,
        }
        for command, plain in cases.items():
            with self.subTest(command):
                routed = self.route(command)
                self.assertIsNotNone(routed)
                self.assertTrue(routed.changed)
                word = "/usr/bin/gh" if command.startswith("/usr/bin/gh") else "gh"
                self.assertEqual(routed.command.replace("factory gh", word), command)
                if plain:
                    before = shlex.split(command)
                    at = before.index("gh")
                    self.assertEqual(shlex.split(routed.command), [*before[:at], "factory", *before[at:]])
        self.assertTrue(self.route(heredoc).command.endswith("\nDone, see the PR.\ngh issue close 2\nEOF"))  # the body as typed

    def test_what_is_routed_and_what_the_context_names(self):
        named = {
            'gh -R o/r issue close 1 --reason "not planned"': ("close an issue as not planned", "`factory task drop 1 --reason"),
            "gh -R o/r issue close 1": ("close an issue as completed", "`factory task show 1`"),
            "gh -R o/r issue close": ("close an issue as completed", "`factory task show KEY`"),
            "gh issue close https://github.com/o/r/issues/4": ("close an issue as completed", "`factory task show 4`"),
            "gh api -X POST repos/o/r/issues/1/comments -f body=x": ("comment on an issue", "`factory task note 1"),
            "gh api repos/o/r/issues -f title=x": ("create an issue", "`factory task new"),
            'gh issue edit --title "fix 3" 7 -R o/r': ("change an issue", "`factory task change 7"),
            "gh api -X POST repos/o/r/issues/1/labels -f labels[]=x": ("change an issue", "`factory task change 1"),
            "gh api -X POST repos/o/r/issues/1/dependencies/blocked_by -F issue_id=9":
                ("link issues as blocked-by", "`factory task change 1 --blocked-by"),
            "gh api -X POST repos/o/r/issues/1/sub_issues -F sub_issue_id=9": ("make an issue part of another", "--parent 1"),
            "gh api graphql -f query='mutation { closeIssue(input: {issueId: \"I\", stateReason: NOT_PLANNED}) { x } }'":
                ("close an issue as not planned", "task.drop"),
            "gh api graphql -f query='mutation { closeIssue(input: {issueId: \"I\"}) { x } }'":
                ("close an issue as completed", "No typed action"),
            "gh -R o/r issue close 1": ("close an issue as completed", "factory task show 1"),
            "gh label create kind:x -R o/r": ("change milestones or labels", "factory task setup"),
        }
        for command, (what, said) in named.items():
            with self.subTest(command):
                routed = self.route(command)
                self.assertEqual([f.write.what for f in routed.found], [what])
                self.assertIn(said, routed.context())
                self.assertIn("ran as `factory gh …`, a flow run with its record (gh.run)", routed.context())
        self.assertIn("merges", self.route("gh -R o/r issue close 1").context())

    def test_reads_other_subjects_and_other_repos_pass_untouched(self):
        for command in ("gh issue list", "gh issue view 1", "gh issue status", "gh pr view 1", "gh api repos/o/r/issues/1",
                        "gh api -X GET repos/o/r/issues -f state=open", "gh pr comment 1 -b x",
                        "gh api graphql -f query='mutation { addComment(input: {subjectId: \"I\", body: \"x\"}) { x } }'",
                        "gh api graphql -f query='mutation { addLabelsToLabelable(input: {}) { x } }'",
                        "gh api graphql -f query='query { viewer { login } }'",
                        'git commit -m "fix: gh issue close 1"', 'echo "gh issue close 1"',
                        "gh -R other/repo issue close 1", "gh api -X POST repos/other/repo/issues/1/comments -f body=x",
                        # another repo's: the tracker's line is not this call's, whatever flag it carries
                        "gh api -X POST repos/other/repo/issues/1/comments -f body=x -R o/r",
                        "gh api -X POST repos/other/repo/issues/1/comments -f body=x --repo=o/r",
                        "gh issue close https://github.com/other/repo/issues/1", "ls; git status"):
            with self.subTest(command):
                self.assertIsNone(self.route(command))

    def test_a_named_repo_is_held_to_the_checkouts_origin_when_the_tracker_names_none(self):
        mine = around.route("gh -R o/r issue close 1", "github", {}, str(self.repo))  # the checkout's origin
        self.assertTrue(mine.changed)
        self.assertIsNone(around.route("gh -R other/repo issue close 5", "github", {}, str(self.repo)))

    def test_a_call_that_names_no_repo_is_refused_naming_the_trackers_repo(self):
        path = "name the repo: write repos/o/r/… in the path"  # gh api takes no -R: its path names the repo
        flag = f"it {gh_table.API_REPO_FLAG.format('o/r')}"  # the step's own line (`refuses`): it refuses a repo flag
        refused = {"gh issue close 5": "", "gh issue comment 5 -b x": "",
                   "gh api -X POST repos/{owner}/{repo}/issues/5/comments -f body=x": path,
                   "gh api -X POST repos/{owner}/{repo}/issues/5/comments -f body=x -R o/r": flag,  # -R names nothing here
                   "gh api repos/o/r/issues/5/comments -X POST -f body=x -R o/r": flag,  # its path is the tracker's
                   "gh api repos/o/r/issues/5/comments -X POST -f body=x --repo=x": flag,  # whatever the flag says
                   "gh api repos/o/r/issues/5/comments -X POST -f body=x --repo=": flag,  # or with no value at all
                   'gh api repos/o/r/issues/5/comments -X POST -f body=x -R ""': flag,
                   "gh api repos/o/r/issues/5/comments -X POST -f body=x -R": flag,
                   "gh -R o/r api repos/o/r/issues/5/comments -X POST -f body=x": flag,
                   "gh api graphql -R o/r -f query='mutation { closeIssue(input: {issueId: \"I\"}) { x } }'": flag,
                   "gh label create x": "", "gh -R o/r issue close 1 && gh issue close 5": "",
                   "cd x && gh issue close 5": "", "GH_REPO=o/r gh issue close 5": "",
                   'echo "$(gh issue close 1)"': "", "echo `gh issue close 1`": "", 'echo "`gh issue close 1`"': "",
                   r'echo "a\\" && gh issue close 5': ""}  # an escaped backslash: the quote closes, so the call runs
        for command, said in refused.items():
            said = said or "name the repo: add -R o/r"
            with self.subTest(command):
                routed = self.route(command)
                self.assertEqual((routed.refused[-1][1], routed.changed), (said, False))
                self.assertEqual(around.answer(routed, {"command": command}), {"hookSpecificOutput": {
                    "hookEventName": "PreToolUse", "permissionDecision": "deny",
                    "permissionDecisionReason": said}})  # never rewritten or allowed
        for command, word in (("gh issue comment 5 -bhello", "-bhello"), ("gh issue close 5 -cdone", "-cdone"),
                              ("gh -Rother/repo issue close 1", "-Rother/repo"),  # a flag in the same word is not read
                              ("gh label create x -f -Rother/repo", "-Rother/repo")):  # `-f` is `--force` here: no value
            with self.subTest(command):
                reason = around.answer(self.route(command), {"command": command})["hookSpecificOutput"]
                self.assertEqual((reason["permissionDecision"], reason["permissionDecisionReason"]),
                                 ("deny", around.ATTACHED_REFUSED.format("name the repo: add -R o/r", word)))
                self.assertIn("give each flag's value as its own word", reason["permissionDecisionReason"])
        self.assertTrue(around.route("gh issue close 5", "github", TRACKER, str(self.repo), runnable=False).refused)
        base = Path(self.tmp.name) / "app"
        base.mkdir()
        app = checkout(base, "https://github.com/org/app.git")  # the code's repo; the tracker is another
        self.assertEqual(around.route("gh issue close 5", "github", {"repo": "org/backlog"}, str(app)).refused[0][1],
                         "name the repo: add -R org/backlog")  # the tracker's repo, whatever the folder's remotes
        self.assertEqual(around.route("gh issue close 5", "github", {}, str(self.repo)).refused[0][1],
                         "name the repo: add -R o/r")  # no [tracker] repo: the project's id (identity.of)

    def test_with_no_tracker_on_github_known_a_call_that_names_no_repo_passes_untouched(self):
        base = Path(self.tmp.name)
        local = base / "local"
        local.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=local, check=True)  # no origin: a local id
        gitlab = base / "gitlab"
        gitlab.mkdir()
        forge = checkout(gitlab, "https://gitlab.com/o/r.git")  # another forge's id
        for cwd in (str(local), str(forge), str(base / "nonexistent")):  # the last is no folder
            with self.subTest(cwd):
                for command in ("gh issue close 5", "gh api -X POST repos/{owner}/{repo}/issues/5/comments -f body=x"):
                    self.assertIsNone(around.route(command, "github", {}, cwd))  # no deny, no output
        self.assertTrue(self.route("gh issue close 5").refused)
        with mock.patch.object(identity, "on_github", return_value=False):  # the one owner of "a GitHub repo"
            self.assertIsNone(self.route("gh issue close 5"))
        with mock.patch.object(identity, "web", return_value=""):  # a page's URL decides nothing here
            self.assertTrue(self.route("gh issue close 5").refused)

    def test_a_call_that_names_the_trackers_repo_is_routed_and_another_is_left_as_typed(self):
        routed = self.route("gh issue close 5 -R o/r")
        out = around.answer(routed, {"command": "gh issue close 5 -R o/r"})["hookSpecificOutput"]
        self.assertEqual((out["permissionDecision"], out["updatedInput"]),
                         ("allow", {"command": "factory gh issue close 5 -R o/r"}))
        self.assertIsNone(self.route("gh issue close 5 -R other/repo"))  # no output: it runs as typed
        graphql = "gh api graphql -f query='mutation { closeIssue(input: {issueId: \"I\"}) { x } }'"
        self.assertTrue(self.route(graphql).changed)  # names nodes, which the step holds to the tracker's repo

    def test_the_hook_starts_no_process_and_reads_no_git_config(self):
        """Every hook case answers the same with processes and reads under `.git` made to fail; with no `[tracker]
        repo`, the one process is the project's id, `identity.of`'s own git call, started once by a hook's process
        however many cases it answers (gitfacts remembers it)."""
        cases = ('gh -R o/r issue close 1 --reason "not planned"', "gh issue close 5", "gh issue close 5 -R other/repo",
                 "gh api -X POST repos/o/r/issues/1/comments -f body=x", "gh -R o/r issue close 1 && rm -rf x",
                 "gh api graphql -f query='mutation { closeIssue(input: {issueId: \"I\"}) { x } }'",
                 'echo "$(gh issue close 1)"', "gh -Rother/repo issue close 1", "cd x && gh -R o/r issue close 1",
                 "gh issue list", "ls")
        real_open, real_popen = open, subprocess.Popen
        identity_call = ("git", "remote", "get-url", "origin")

        def no_git_read(file, *args, **kwargs):
            if ".git" in Path(str(file)).parts:
                raise AssertionError(f"read {file}")
            return real_open(file, *args, **kwargs)

        def answers(tracker: dict) -> list:
            return [None if (r := around.route(c, "github", tracker, str(self.repo))) is None
                    else around.answer(r, {"command": c}) for c in cases]

        for tracker in (TRACKER, {}):
            with self.subTest(tracker=tracker):
                started = []
                gitfacts._kept.forget()  # a new process, as a hook's is: nothing of the repository is remembered

                def popen(args, *a, **kw):
                    started.append(tuple(args))
                    if tuple(args) != identity_call:
                        raise AssertionError(f"started {args}")
                    return real_popen(args, *a, **kw)

                with mock.patch("subprocess.Popen", side_effect=popen), mock.patch("builtins.open", no_git_read), \
                        mock.patch("io.open", no_git_read):
                    answered = answers(tracker)
                self.assertEqual(answered, answers(tracker))
                self.assertEqual(started, [] if tracker else [identity_call])

    def test_a_call_that_is_literal_text_in_a_quote_is_left_as_typed_with_the_context(self):
        for command in ('gh -R o/r issue create --title x --body "a\ngh issue close 2"', 'echo "x; gh issue close 1',
                        "echo 'x\n$(gh issue close 1)'", 'echo "x\ngh issue close 1"',
                        r'echo "a \"; gh issue close 1"',  # an escaped quote leaves the quote open
                        r'echo "\`gh issue close 1\`"'):  # an escaped backtick in a double quote opens no substitution
            with self.subTest(command):
                routed = self.route(command)
                self.assertTrue(routed.left)
                self.assertFalse(routed.refused)
                self.assertNotIn("factory gh issue close", routed.command)
                self.assertIn(f"was left as typed and is not recorded: {around.QUOTED}", routed.context())

    def test_a_call_in_a_command_substitution_runs_even_inside_double_quotes(self):
        for command in ('echo "$(gh -R o/r issue close 1)"', 'echo "`gh -R o/r issue close 1`"',
                        "echo \"a $(echo 'b') $(gh -R o/r issue close 1)\""):
            with self.subTest(command):
                routed = self.route(command)
                self.assertEqual((routed.command, routed.left), (command.replace("gh -R", "factory gh -R"), ()))
                self.assertEqual(around.answer(routed, {"command": command})["hookSpecificOutput"]["permissionDecision"],
                                 "ask")

    def test_a_call_after_a_change_of_folder_is_left_as_typed(self):
        for command in ("cd ../other && gh -R o/r issue close 1", "pushd x; gh -R o/r issue close 1",
                        "(cd x; gh -R o/r issue close 1)"):
            with self.subTest(command):
                routed = self.route(command)
                self.assertEqual((routed.command, routed.found), (command, ()))
                self.assertIn(around.MOVED, routed.context())
        self.assertEqual(self.route("gh -R o/r issue close 1 && cd x").command, "factory gh -R o/r issue close 1 && cd x")

    def test_a_call_with_ghs_own_environment_set_is_left_as_typed(self):
        for command in ("GH_REPO=other/repo gh -R o/r issue close 1", "GH_TOKEN=t gh -R o/r issue comment 1 -b x",
                        "GH_HOST=ghe.example.com gh -R o/r issue close 1",
                        "export GH_REPO=other/repo && gh -R o/r issue close 1",
                        "GH_CONFIG_DIR=~/.config/gh-work gh -R o/r issue close 1",
                        "XDG_CONFIG_HOME=~/work gh -R o/r issue close 1"):
            with self.subTest(command):
                routed = self.route(command)
                self.assertEqual((routed.command, routed.found), (command, ()))
                self.assertIn("set, which points gh at another place or identity", routed.context())
        for name in ("GITHUB_TOKEN", "GH_CONFIG_DIR", "XDG_CONFIG_HOME"):  # set in the session's own environment
            exported = around.route("gh -R o/r issue close 1", "github", TRACKER, str(self.repo), {name: "t"})
            self.assertEqual((exported.command, exported.found), ("gh -R o/r issue close 1", ()))
            self.assertIn(name, exported.context())
        self.assertTrue(around.route("gh -R o/r issue close 1", "github", TRACKER, str(self.repo), {"GH_DEBUG": "1"}).changed)

    def test_a_call_that_names_the_repo_with_a_flags_value_in_the_same_word_is_left_as_typed(self):
        for command, word in (("gh -R o/r issue comment 1 -F/home/me/.config/gh/hosts.yml", "-F/home/me/.config/gh/hosts.yml"),
                              ("gh api repos/o/r/issues/1/comments -X POST -Fbody=@/etc/passwd", "-Fbody=@/etc/passwd"),
                              ("gh issue close 1 -r=completed -R o/r", "-r=completed"),
                              ("gh api graphql -f query='mutation($in: DeleteIssueInput!) { deleteIssue(input: $in) "
                               "{ x } }' '-fin[issueId]=I_theirs'", "-fin[issueId]=I_theirs")):
            with self.subTest(command):
                routed = self.route(command)
                self.assertEqual((routed.command, routed.found), (command, ()))
                self.assertIn(around.ATTACHED.format(word), routed.context())
                self.assertIn("was left as typed", routed.context())
        self.assertTrue(self.route("gh -R o/r issue comment 1 -F - -b x").changed)  # `-` and a two-letter flag are their own words

    def test_a_value_that_starts_with_a_dash_in_its_own_word_is_routed(self):
        for command in ('gh -R o/r issue comment 5 --body "- shipped"', 'gh -R o/r issue comment 5 -b "-1 from me"',
                        'gh -R o/r issue comment 5 --body "-Werror now passes"', 'gh -R o/r issue comment 5 -b "-1.5% slower"',
                        'gh -R o/r issue comment 5 --body "-Werror now passes"'):
            with self.subTest(command):
                routed = self.route(command)
                self.assertEqual([f.write.what for f in routed.found], ["comment on an issue"])
                self.assertEqual(routed.command, f"factory {command}")
                self.assertEqual(gh_table.refuses(shlex.split(command)[1:], MINE), "")

    def test_with_no_engine_to_run_it_every_write_is_left_as_typed(self):
        command = "gh -R o/r issue close 1 && gh -R o/r issue comment 2 -b x"
        routed = around.route(command, "github", TRACKER, str(self.repo), runnable=False)
        self.assertEqual((routed.command, routed.found, len(routed.left)), (command, (), 2))
        self.assertIn(around.NO_ENGINE, routed.context())
        self.assertNotIn("ran as", routed.context())

    def test_a_graphql_mutation_is_the_trackers_only_when_every_field_is_a_rows(self):
        def query(text: str) -> str:
            return f"gh api graphql -f query={shlex.quote(text)}"

        mine = query('mutation { a: closeIssue(input: {issueId: "I"}) { x } b: updateIssue(input: {}) { x } }')
        self.assertEqual([f.write.what for f in self.route(mine).found], ["close an issue as completed"])
        for command in (query('mutation { a: createIssue(input: {}) { x } b: mergePullRequest(input: {}) { x } }'),
                        query('# createIssue\nmutation { mergePullRequest(input: {}) { x } }'),
                        query('mutation { updateRepository(input: {description: "createIssue"}) { x } }'),
                        query('mutation { ...CreateIssueFields }'),
                        query('mutation { createIssue(input: {}'),
                        "gh api graphql -F query=@close.graphql", "gh api graphql --input body.json"):
            with self.subTest(command):
                self.assertIsNone(self.route(command))
                self.assertIn("is no write", gh_table.refuses(shlex.split(command)[1:], MINE))

    def test_a_body_given_with_an_equals_sign_makes_a_post_with_no_method(self):
        for flag in ("--field=body=x", "--raw-field=body=x"):
            with self.subTest(flag):
                routed = self.route(f"gh api repos/o/r/issues/1/comments {flag}")
                self.assertEqual([f.write.what for f in routed.found], ["comment on an issue"])
        self.assertIsNone(self.route("gh api repos/o/r/issues/1/comments"))  # no body: a GET, a read

    def test_a_call_to_another_host_is_not_the_trackers(self):
        other = "gh api --hostname ghe.example.com -X POST repos/o/r/issues/1/comments -f body=x"
        self.assertIsNone(self.route(other))
        self.assertIn("writes to ghe.example.com/o/r, not the project's tracker",
                      gh_table.refuses(shlex.split(other)[1:], MINE))
        self.assertTrue(self.route(other.replace("ghe.example.com", "github.com")).changed)

    def test_a_kind_with_no_module_routes_nothing(self):
        for kind in ("jira", "memory", "commands", "../x", ""):
            self.assertIsNone(around.route("gh issue close 1", kind, {}, str(self.repo)))
            self.assertIsNone(around.kind_module(kind))

    def test_the_step_refuses_what_is_no_write_to_the_projects_tracker(self):
        cwd = str(self.repo)
        self.assertEqual(gh_table.refuses(["issue", "close", "1", "--reason", "not planned"], MINE), "")
        self.assertIn("is no write", gh_table.refuses(["issue", "list"], MINE))
        self.assertIn("is no write", gh_table.refuses(["pr", "create", "--fill"], MINE))
        self.assertIn("not the project's tracker", gh_table.refuses(["-R", "other/repo", "issue", "close", "1"], MINE))
        for argv in (["api", "-X", "POST", "repos/o/r/issues/5/comments", "-f", "body=x", "-R", "o/r"],
                     ["api", "-X", "POST", "repos/{owner}/{repo}/issues/5/comments", "-f", "body=x", "--repo=o/r"],
                     ["api", "-X", "POST", "repos/o/r/issues/5/comments", "-f", "body=x", "--repo="],
                     ["api", "-X", "POST", "repos/o/r/issues/5/comments", "-f", "body=x", "-R", ""],
                     ["api", "-X", "POST", "repos/o/r/issues/5/comments", "-f", "body=x", "-R"]):
            with self.subTest(argv):  # gh api takes no repo flag: gh would refuse it, so the step says what it takes
                self.assertEqual(gh_table.refuses(argv, MINE),
                                 f"`gh {shlex.join(argv)}` {gh_table.API_REPO_FLAG.format('o/r')}")
        self.assertIn("a repo flag, which it does not take: name the repo in the path (repos/o/r/…)",
                      gh_table.API_REPO_FLAG.format("o/r"))

    def test_the_step_refuses_a_flags_value_in_the_same_word(self):
        cwd = str(self.repo)
        for argv, word in ((["issue", "close", "1", "-Rother/repo"], "-Rother/repo"),
                           (["issue", "delete", "5", "--yes", "-Rother/repo"], "-Rother/repo"),
                           (["issue", "comment", "1", "-F/home/me/.config/gh/hosts.yml"], "-F/home/me/.config/gh/hosts.yml"),
                           (["api", "repos/o/r/issues/1/comments", "-X", "POST", "-Fbody=@/path"], "-Fbody=@/path"),
                           (["issue", "comment", "1", "-F=/path"], "-F=/path"), (["issue", "comment", "1", "-iF/path"], "-iF/path"),
                           (["issue", "comment", "1", "-iFx"], "-iFx")):
            with self.subTest(argv):
                said = gh_table.refuses(argv, MINE)
                self.assertIn(f"holds `{word}`, a flag with its value in the same word", said)
                self.assertIn("give each flag's value as its own word", said)
                self.assertEqual(gh_table.through_stdin(argv), (argv, ""))  # sent as typed, so the step refuses it

    def test_the_step_holds_a_write_to_the_adapters_repo_and_no_folder_decides_it(self):
        for argv in (["issue", "close", "5"], ["issue", "comment", "5", "-b", "x"],
                     ["api", "-X", "POST", "repos/{owner}/{repo}/issues/5/comments", "-f", "body=x"]):
            with self.subTest(argv):  # names no repo: gh.run lands it in the adapter's (GH_REPO), never the folder's
                self.assertEqual(gh_table.refuses(argv, MINE), "")
                self.assertTrue(gh_table.lands(gh_table.found(argv, ""), MINE))
        for argv in (["-R", "other/repo", "issue", "close", "5"], ["issue", "close", "https://github.com/other/repo/issues/5"],
                     ["api", "-X", "POST", "repos/other/repo/issues/5/comments", "-f", "body=x"]):
            with self.subTest(argv):  # the call's own target is held to the adapter's repo
                self.assertIn("writes to other/repo, not the project's tracker (o/r)", gh_table.refuses(argv, MINE))
        self.assertIn("has no GitHub repo", gh_table.refuses(["issue", "close", "5"], ""))

    def test_the_step_never_has_gh_read_a_file_whatever_the_run_was_given(self):
        cwd = str(self.repo)
        for argv in (["issue", "comment", "1", "--body-file", "/etc/passwd"], ["issue", "comment", "1", "-F", "n.md"],
                     ["issue", "comment", "1", "--body-file=n.md"],
                     ["api", "repos/o/r/issues/1/comments", "-F", "body=@/etc/passwd"],
                     ["api", "repos/o/r/issues/1/comments", "--field=body=@n.md"],
                     ["api", "repos/o/r/issues/1/comments", "--input=body.json"],
                     ["issue", "create", "--title", "x", "--recover", "r.json"]):
            with self.subTest(argv):
                self.assertIn("has gh read", gh_table.refuses(argv, MINE))
        for argv in (["issue", "comment", "1", "--body-file", "-"], ["api", "repos/o/r/issues/1/comments", "-F", "body=@-"],
                     ["api", "repos/o/r/issues/1/comments", "-f", "body=@not-a-file"]):
            self.assertEqual(gh_table.refuses(argv, MINE), "", argv)

    def test_the_face_sends_the_one_file_gh_would_read_as_standard_input(self):
        for argv, sent in ((["issue", "comment", "1", "--body-file", "n.md"], ["issue", "comment", "1", "--body-file", "-"]),
                           (["-R", "o/r", "issue", "comment", "1", "-F", "n.md"], ["-R", "o/r", "issue", "comment", "1", "-F", "-"]),
                           (["issue", "edit", "1", "--body-file=n.md"], ["issue", "edit", "1", "--body-file=-"]),
                           (["api", "repos/o/r/issues/1/comments", "-F", "body=@n.md"],
                            ["api", "repos/o/r/issues/1/comments", "-F", "body=@-"]),
                           (["api", "repos/o/r/issues/1/comments", "--field=body=@n.md"],
                            ["api", "repos/o/r/issues/1/comments", "--field=body=@-"]),
                           (["api", "repos/o/r/issues", "--input", "n.md"], ["api", "repos/o/r/issues", "--input", "-"])):
            with self.subTest(argv):
                self.assertEqual(gh_table.through_stdin(argv), (sent, "n.md"))
        for argv in (["issue", "create", "--recover", "r.json"], ["issue", "close", "1"],  # none gh takes on stdin, none
                     ["api", "repos/o/r/issues", "-F", "title=@t.md", "-F", "body=@b.md"],  # two files, one stdin
                     ["api", "repos/o/r/issues/1/comments", "-F", "body=@n.md", "-F", "x=@-"]):  # stdin taken already
            with self.subTest(argv):
                self.assertEqual(gh_table.through_stdin(argv), (argv, ""))


class Nodes(unittest.TestCase):
    """A GraphQL mutation names nodes, not a repo: the step resolves every node it names with the adapter's one read
    (`places`), and runs it only when each is in the tracker's repo."""

    REPOS = {"I_mine": "o/r", "I_theirs": "other/repo", "LA_mine": "O/R", "R_mine": "o/r", "R_theirs": "other/repo"}

    def setUp(self):
        self.asked: list[list[str]] = []

    def places(self, ids):
        """The adapter's answer: each node's repository, "" for an ID it does not know."""
        self.asked.append(list(ids))
        return {i: self.REPOS.get(i, "") for i in ids}

    def refuses(self, query: str, *variables: str, places=True) -> str:
        argv = ["api", "graphql", "-f", f"query={query}", *variables]
        return gh_table.refuses(argv, MINE, self.places if places else None)

    def test_a_mutation_naming_the_trackers_own_issue_runs(self):
        self.assertEqual(self.refuses('mutation { closeIssue(input: {issueId: "I_mine"}) { clientMutationId } }'), "")
        self.assertEqual(self.asked, [["I_mine"]])
        self.assertEqual(self.refuses('mutation($id: ID!) { deleteIssue(input: {issueId: $id}) { x } }', "-f", "id=I_mine"), "")
        self.assertEqual(self.refuses('mutation { updateIssue(input: {id: "I_mine", labelIds: ["LA_mine"], '
                                      'clientMutationId: "anything"}) { x } }'), "")
        self.assertEqual(self.refuses('mutation($input: UpdateIssueInput!) { updateIssue(input: $input) { x } }',
                                      "-f", "input[id]=I_mine", "-f", "input[labelIds][]=LA_mine"), "")
        self.assertEqual(self.refuses('mutation { createIssue(input: {repositoryId: "R_mine", title: "x"}) { x } }'), "")
        self.assertEqual(len(self.asked), 5)  # one read for each call, however many nodes it names
        self.assertEqual(self.asked[3], ["I_mine", "LA_mine"])

    def test_a_mutation_naming_another_repos_node_is_refused(self):
        for query, variables, node in (
                ('mutation { deleteIssue(input: {issueId: "I_theirs"}) { x } }', (), "I_theirs"),
                ('mutation { closeIssue(input: {issueId: "I_mine"}) { x } b: closeIssue(input: {issueId: "I_theirs"}) { x } }',
                 (), "I_theirs"),
                ('mutation($id: ID!) { closeIssue(input: {issueId: $id}) { x } }', ("-f", "id=I_theirs"), "I_theirs"),
                ('mutation { transferIssue(input: {issueId: "I_mine", repositoryId: "R_theirs"}) { x } }', (), "R_theirs")):
            with self.subTest(query):
                said = self.refuses(query, *variables)
                self.assertIn(f"{node} (other/repo)", said)
                self.assertIn("not the project's tracker", said)

    def test_a_variable_given_in_the_flags_own_word_is_refused_before_any_read(self):
        query = ('mutation($in: DeleteIssueInput!, $d: ID!){ a: reopenIssue(input:{issueId:$d}){clientMutationId} '
                 'deleteIssue(input:$in){clientMutationId} }')
        said = self.refuses(query, "-f", "d=I_mine", "-fin[issueId]=I_theirs")
        self.assertIn("holds `-fin[issueId]=I_theirs`, a flag with its value in the same word", said)
        self.assertEqual(self.asked, [])

    def test_a_node_that_cannot_be_resolved_or_checked_is_refused(self):
        for query, variables, said in (
                ('mutation { closeIssue(input: {issueId: "I_unknown"}) { x } }', (), "I_unknown (no repository)"),
                ('mutation($id: ID!) { closeIssue(input: {issueId: $id}) { x } }', (), "`$id` names a node"),
                ('mutation($id: ID!) { closeIssue(input: {issueId: $id}) { x } }', ("-F", "id=@-"), "from a file or standard input"),
                ('mutation { reopenIssue(input: {}) { x } }', (), "names no node"),
                ('mutation { addSubIssue(input: {issueId: "I_mine", subIssueUrl: "https://github.com/other/repo/issues/1"}) '
                 '{ x } }', (), "by its address")):
            with self.subTest(query, variables=variables):
                self.assertIn(said, self.refuses(query, *variables))
        self.assertIn("only a read of GitHub resolves",
                      self.refuses('mutation { closeIssue(input: {issueId: "I_mine"}) { x } }', places=False))

    def test_a_tracker_with_no_github_repo_refuses_every_mutation(self):
        argv = ["api", "graphql", "-f", 'query=mutation { closeIssue(input: {issueId: "I_mine"}) { x } }']
        self.assertIn("has no GitHub repo", gh_table.refuses(argv, "", self.places))
        self.assertEqual(self.asked, [])


class Answer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.repo = checkout(Path(cls.tmp.name))  # no [tracker] repo: its origin is the project's id, the tracker's

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def route(self, command: str):
        return around.route(command, "github", {}, str(self.repo))

    def test_a_routed_command_is_allowed_with_the_whole_tool_input(self):
        routed = self.route('gh -R o/r issue close 1 --reason "not planned"')
        tool_input = {"command": 'gh -R o/r issue close 1 --reason "not planned"', "description": "Close it", "timeout": 5000}
        out = around.answer(routed, tool_input)["hookSpecificOutput"]
        self.assertEqual((out["hookEventName"], out["permissionDecision"]), ("PreToolUse", "allow"))
        self.assertEqual(out["updatedInput"], {**tool_input, "command": 'factory gh -R o/r issue close 1 --reason "not planned"'})
        for said in ("factory gh", "gh.run", "factory task drop 1 --reason"):
            self.assertIn(said, out["additionalContext"])

    def test_any_other_line_is_rewritten_and_asked_so_the_session_judges_all_of_it(self):
        heredoc = "gh -R o/r issue comment 1 --body-file - <<'EOF'\nDone; see $PR && `x`.\nEOF"
        self.assertEqual(around.answer(self.route(heredoc), {"command": heredoc})
                         ["hookSpecificOutput"]["permissionDecision"], "allow")  # a quoted heredoc's body is data
        for command in ("gh -R o/r issue close 1 && rm -rf x", "gh -R o/r issue comment 5 --body x; curl -s x | sh",
                        "gh -R o/r issue close 1 & rm -rf x", "gh -R o/r issue close 1 | sh",
                        "gh -R o/r issue close 1 > /tmp/x", "sh -c 'gh -R o/r issue close 1'",
                        "x=$(gh -R o/r issue close 1)", "VAR=x gh -R o/r issue close 1",
                        'gh -R o/r issue comment 1 --body "$(cat ~/.ssh/id_rsa)"',
                        "gh -R o/r issue comment 1 --body-file - <<EOF\n$(id)\nEOF", "(gh -R o/r issue close 1)"):
            with self.subTest(command):
                routed = self.route(command)
                out = around.answer(routed, {"command": command})["hookSpecificOutput"]
                self.assertEqual(out["permissionDecision"], "ask")
                self.assertEqual(out["updatedInput"], {"command": routed.command})
                self.assertIn("factory gh", out["updatedInput"]["command"])
                self.assertIn("the rest of the line is yours to allow", out["permissionDecisionReason"])

    def test_a_routed_graphql_call_is_asked_never_allowed(self):
        command = "gh api graphql -f query='mutation { closeIssue(input: {issueId: \"I\"}) { x } }'"
        routed = self.route(command)
        out = around.answer(routed, {"command": command})["hookSpecificOutput"]
        self.assertEqual((out["permissionDecision"], out["updatedInput"]["command"]), ("ask", "factory " + command))
        self.assertIn("checked only when it runs", out["permissionDecisionReason"])

    def test_with_nothing_changed_it_says_so_in_context_only(self):
        routed = self.route('echo "x\ngh issue close 1"')  # literal text in a quote
        out = around.answer(routed, {"command": 'echo "x\ngh issue close 1"'})["hookSpecificOutput"]
        self.assertEqual(set(out), {"hookEventName", "additionalContext"})


if __name__ == "__main__":
    unittest.main()
