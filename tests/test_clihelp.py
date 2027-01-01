"""The CLI's help in three levels, its search and its answer to a command that is not there (#928), drawn from what is
declared: the topics (sfactory/topics.py), the commands (cli.COMMANDS) and the engine's table (its `/` read). The
engine's real table is engine/tests/test_help.py's; here the real commands and small sample tables.
Run: python3 -m unittest tests.test_clihelp"""

from __future__ import annotations

import contextlib
import io
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import agentclients, cli, clihelp, cliparse, cost, dispatch_steps, engine, evalselect  # noqa: E402
from sfactory import config as config_mod, topics  # noqa: E402
from sfactory.machine import cli as machine_cli  # noqa: E402
from sfactory.tasks import cli as tasks_cli  # noqa: E402
from skillcheck import checks as skill_checks, config as skill_config  # noqa: E402
from test_flow import make_project  # noqa: E402

PLUGIN = Path(clihelp.__file__).resolve().parents[1]  # the plugin `{plugin}` names: the one this code runs from
TOPIC_NAMED = {"engine", "fleet", "ci", "flows"}  # the commands whose name is a topic id (topics.py's rule)


def commands_of(page: str) -> set[str]:
    """The commands a page lists: each row's text before its first two-space gap, compared exactly, never by
    substring (`factory engine get /runs` is inside `factory engine get /runs/{id}`)."""
    return {line[2:].split("  ", 1)[0] for line in page.splitlines() if line.startswith("  ") and "  " in line[2:]}


def said(call: Any) -> tuple[int | str | None, str, str]:
    """(its exit status, stdout, stderr) of a call that returns its status or exits with it."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = call()
        except SystemExit as done:
            code = done.code
    return code, out.getvalue(), err.getvalue()


def field(name: str, says: str, required: bool = True) -> dict:
    return {"name": name, "says": says, "required": required}


def sample_table(reads: list[dict], actions: list[dict], streams: list[dict] = ()) -> dict:  # type: ignore[assignment]
    """A table as the `/` read answers it, over the real topics."""
    return {"api": 1, "topics": [{"id": t.id, "says": t.says} for t in topics.TOPICS.values()],
            "reads": reads, "actions": actions, "streams": list(streams)}


def sample_read(name: str, path: str, topic: str, says: str, options: list[dict] = (),  # type: ignore[assignment]
                keys: list[dict] = ()) -> dict:  # type: ignore[assignment]
    return {"name": name, "topic": topic, "method": "GET", "path": "/api/v1" + path, "says": says, "scope": "read",
            "desk": False, "options": list(options), "answer": {"many": False, "keys": list(keys)},
            "example": {"cli": f"factory engine get {path}", "path": "/api/v1" + path, "values": {}}}


def sample_action(name: str, topic: str, says: str, fields: list[dict] = ()) -> dict:  # type: ignore[assignment]
    return {"name": name, "topic": topic, "method": "POST", "path": f"/api/v1/{name}", "says": says, "scope": "act",
            "preview": False, "fields": list(fields),
            "example": {"cli": f"factory engine do {name}", "path": f"/api/v1/{name}", "values": {}}}


class Fixture(unittest.TestCase):
    """A fixture project, and no process but git's reads of it: the engine's build, its CLI and the table are faked
    at the module boundary (engine.py), and any other subprocess fails the test."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = make_project(Path(tmp.name))
        real = subprocess.run

        def only_git(args: Any, *a: Any, **k: Any) -> subprocess.CompletedProcess:
            if not (isinstance(args, (list, tuple)) and args[:1] == ["git"]):
                raise AssertionError(f"a command's help or bare run started {args!r}")
            return real(args, *a, **k)

        for patch in (mock.patch.object(engine, "current_build", return_value=None),
                      mock.patch.object(engine, "engine_cli", side_effect=AssertionError("the engine's CLI ran")),
                      mock.patch.object(engine, "table_of", return_value=(None, "no build in the test")),
                      mock.patch("subprocess.run", side_effect=only_git)):
            patch.start()
            self.addCleanup(patch.stop)

    def main(self, *argv: str) -> tuple[int | str | None, str, str]:
        return said(lambda: cli.main(["--repo", str(self.repo), *argv]))


class TheLevels(Fixture):
    def test_every_command_is_reachable_from_level_one(self):
        names = [c.name for c in cli.COMMANDS]
        self.assertEqual(len(names), len(set(names)), "a command declared twice")
        self.assertEqual(set(cli.BY_NAME), set(names))
        overview = clihelp.overview(cli.COMMANDS)
        listed = {line.split()[0] for line in overview.splitlines() if line.startswith("  ")}
        pages = {t: commands_of(clihelp.topic_page(topic, cli.COMMANDS, None, "no build"))
                 for t, topic in topics.TOPICS.items()}
        for c in cli.COMMANDS:
            with self.subTest(command=c.name):
                self.assertIn(c.topic, topics.TOPICS)
                self.assertIn(c.topic, listed, "its topic is a line of level 1")
                if not c.hidden:
                    self.assertIn(f"factory {c.name}", pages[c.topic])
                    continue
                self.assertTrue(c.hidden.strip(), "a hidden command says why")
                self.assertEqual([t for t, rows in pages.items() if f"factory {c.name}" in rows], [])
                text, code = clihelp.found([c.name], cli.COMMANDS, None, "no build")
                self.assertEqual(code, 0)
                self.assertIn(f"factory {c.name}", commands_of(text))
                self.assertIn(c.hidden, text)
        with mock.patch.object(engine, "table_of", side_effect=AssertionError("level 1 asked the engine")):
            for argv in ([], ["--help"]):
                with self.subTest(argv=argv):
                    code, out, _ = self.main(*argv)
                    self.assertEqual(code, 0)
                    self.assertTrue(out.startswith("usage: factory"))
                    self.assertIn("factory find WORDS", out)
                    for t in topics.TOPICS.values():
                        self.assertIn(f"  {t.id}", out)
                        self.assertIn(t.says, out)

    def test_every_example_names_its_own_command(self):
        for c in cli.COMMANDS:
            with self.subTest(command=c.name):
                self.assertEqual(shlex.split(c.example)[:2], ["factory", c.name])
        own = [c for c in cli.COMMANDS
               if c.run.__qualname__.startswith("_here") or c.name in ("rules", "notify", "flows", "find")]
        self.assertTrue(own)
        for c in own:
            with self.subTest(parsed_here=c.name):
                code, out, err = self.main(*shlex.split(c.example)[1:], "--help")
                self.assertEqual(code, 0, err)  # argparse parsed every subcommand of the example, then stopped
                self.assertIn(f"usage: factory {c.name}", out)
        code, out, _ = self.main("rules", "--help")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("usage: factory rules"))
        self.assertEqual(out.rstrip().splitlines()[-1], "Example: factory rules engineering")

    def test_a_topic_page_lists_the_tables_entries_under_their_topic(self):
        table = sample_table(
            [sample_read("page-runs", "/runs", topics.RUNS.id, "every flow run of the sample"),
             sample_read("page-routes", "/", topics.TABLE.id, "the sample's own table")],
            [sample_action("flow-stop", topics.RUNS.id, "end an open run of the sample")],
            [{"name": "page-live", "topic": topics.TABLE.id, "method": "GET", "path": "/api/v1/live",
              "says": "the sample's live stream", "scope": "read"}])
        pages = {t: clihelp.topic_page(topic, cli.COMMANDS, table, "") for t, topic in topics.TOPICS.items()}
        for item in clihelp.entries(table):
            with self.subTest(entry=item.name):
                own = pages[item.topic]
                self.assertIn(item.command, commands_of(own))
                self.assertIn(item.says, own)
                self.assertEqual([t for t, page in pages.items() if t != item.topic and item.command in commands_of(page)],
                                 [])
        self.assertIn("factory engine get /runs", commands_of(pages["runs"]))
        self.assertIn("factory engine do flow-stop", commands_of(pages["runs"]))
        self.assertIn("factory engine get /", commands_of(pages["api"]))
        self.assertIn("GET /api/v1/live", commands_of(pages["api"]))
        self.assertIn("The engine has no read or action in this topic.", pages["support"])
        without = clihelp.topic_page(topics.CI, cli.COMMANDS, None, "no build here")
        self.assertIn("factory verify", commands_of(without))
        self.assertIn("The engine's reads and actions are not shown: no build here.", without)
        with mock.patch.object(engine, "table_of", return_value=(table, "")) as asked:
            code, out, _ = self.main("runs")
        asked.assert_called_once_with()
        self.assertEqual((code, out), (0, pages["runs"]))


class TheNearestAnswer(Fixture):
    def test_a_command_that_is_not_there_answers_the_nearest_never_the_usage(self):
        code, _, err = self.main("run")
        self.assertEqual(code, cliparse.EXIT_USAGE)
        self.assertIn("no command `run`", err)
        self.assertIn("factory runs", commands_of(err))
        self.assertIn("Search everything: factory find run", err)
        self.assertNotIn("usage:", err)
        code, _, err = self.main("tsak")
        self.assertEqual(code, cliparse.EXIT_USAGE)
        self.assertEqual(sorted(commands_of(err)), ["factory task"], "spelled like it, and no command has the word")

    def test_a_subcommand_that_is_not_there_answers_its_nearest_sibling(self):
        code, _, err = said(lambda: tasks_cli.parser().parse_args(["list"]))
        self.assertEqual(code, cliparse.EXIT_USAGE)
        self.assertIn("factory task board", commands_of(err), "its help says board, list or plan")
        self.assertIn("Search everything: factory find task list", err)
        self.assertNotIn("usage:", err)
        outer = cliparse.Parser(prog="factory sample")
        inner = outer.add_subparsers(dest="cmd", required=True).add_parser("shelf", help="the shelf")
        leaves = inner.add_subparsers(dest="leaf", required=True)
        leaves.add_parser("books", help="every book on the shelf")
        leaves.add_parser("lamps", help="the lamps beside it")
        code, _, err = said(lambda: outer.parse_args(["shelf", "book"]))
        self.assertEqual(code, cliparse.EXIT_USAGE)
        self.assertIn("factory sample shelf: no command `book`", err)
        self.assertEqual(commands_of(err), {"factory sample shelf books"})
        self.assertIn("Search everything: factory find sample shelf book", err)
        self.assertNotIn("usage:", err)

    def test_every_refusal_answers_its_nearest(self):
        cfg = config_mod.load(self.repo)
        cases = [
            # a word that names nothing, spelled like one action or subcommand
            (lambda: cost.main(["bugdets"]), "factory cost budgets", "factory find cost bugdets"),
            (lambda: evalselect.main(["rn"], cfg), "factory evals run", "factory find evals rn"),
            (lambda: dispatch_steps.main(["lok"]), "factory dispatch look", "factory find dispatch lok"),
        ]
        for call, row, search in cases:
            with self.subTest(row=row):
                code, _, err = said(call)
                self.assertEqual(code, cliparse.EXIT_USAGE)
                self.assertIn(row, commands_of(err))
                self.assertIn(search, err)
                self.assertNotIn("usage:", err)
        for call, prog in ((lambda: cost.main(["nope"]), "factory cost"),
                           (lambda: evalselect.main(["nope"], cfg), "factory evals"),
                           (lambda: dispatch_steps.main(["nope"]), "factory dispatch")):
            with self.subTest(nothing_near=prog):
                code, _, err = said(call)
                self.assertEqual(code, cliparse.EXIT_USAGE)
                self.assertIn(f"Its commands: {prog} --help", err)
                self.assertIn(f"factory find {prog.split()[1]} nope", err)
                self.assertNotIn("usage:", err)
        code, out, _ = said(lambda: evalselect.main(["--help"], cfg))
        self.assertEqual(code, 0)
        self.assertIn("usage: factory evals", out)
        code, out, _ = said(lambda: machine_cli.main([]))
        self.assertEqual(code, 0)
        self.assertIn("usage: factory machine", out)
        self.assertIn("setup", out)


class TheSearch(unittest.TestCase):
    def test_find_ranks_by_the_words_and_reports_the_missing(self):
        self.assertEqual(cliparse.words("run's runs class"), ["run", "run", "class"])
        named = cliparse.Item("command", "deploy", "ships the build", "factory deploy", "ci")
        told = cliparse.Item("read", "status", "where the deploy stands", "factory engine get /status", "ci")
        deeper = cliparse.Item("read", "builds", "every build", "factory engine get /builds", "ci", more="deploy id")
        # deploy: in named's name, in told's own sentence, in deeper's options only: that order, whatever the list's
        self.assertEqual(cliparse.rank(["deploy"], [deeper, told, named]), ([named, told, deeper], []))
        dog1 = cliparse.Item("read", "one", "the dog", "factory one", "ci")
        dog2 = cliparse.Item("read", "two", "the dog", "factory two", "ci")
        cat = cliparse.Item("read", "three", "the cat", "factory three", "ci")
        # cat or dog: each item has one of them, in its sentence; cat is in one item of three (weight log 3), dog in
        # two (log 1.5), so cat's item first, then the dogs in the list's order
        self.assertEqual(cliparse.rank(["cat", "dog"], [dog1, dog2, cat])[0], [cat, dog1, dog2])
        # the dog: the dogs have both words, the cat only `the`: only the best tier shows
        self.assertEqual(cliparse.rank(["the", "dog"], [dog1, dog2, cat])[0], [dog1, dog2])
        self.assertEqual(cliparse.rank(["dog", "zebra"], [dog1, dog2, cat]), ([dog1, dog2], ["zebra"]))
        self.assertEqual(cliparse.rank(["zebra"], [dog1]), ([], ["zebra"]))
        self.assertEqual(cliparse.spelled("abcd", ["abce", "abcf", "xyz"]), ["abce", "abcf"], "every name tied best")
        self.assertEqual(cliparse.spelled("tsak", ["task", "test", "tasks"]), ["task"])
        self.assertEqual(cliparse.spelled("xyz", ["inbox"]), [], f"below SPELLED_LIKE ({cliparse.SPELLED_LIKE})")
        self.assertEqual(cliparse.spelled("ab", []), [])

        table = sample_table(
            [sample_read("find-waits", "/find/waits", topics.DECISIONS.id, "how long runs wait for a person"),
             sample_read("find-kept", "/find/kept", topics.RUNS.id, "a file a step kept",
                         options=[field("wait", "the step that waits", False)])],
            [sample_action("find-stop", topics.RUNS.id, "end an open run")])
        self.assertEqual(clihelp.searched(table, ["wait", "zqx"]),
                         {"found": [{"kind": "read", "name": "find-waits"}, {"kind": "read", "name": "find-kept"}],
                          "missing": ["zqx"]})
        answer = {**table, **clihelp.searched(table, ["stop"])}
        answer["reads"], answer["actions"] = [], table["actions"]
        commands = (clihelp.Command("halt", topics.RUNS.id, "stop what runs here", "factory halt", lambda a, r: 0),
                    clihelp.Command("other", topics.CI.id, "something else", "factory other", lambda a, r: 0))
        text, code = clihelp.found(["stop"], commands, answer, "")
        self.assertEqual(code, 0)
        mine, theirs = text.index("Topics and commands:"), text.index("The engine's reads and actions:")
        self.assertLess(mine, theirs)
        self.assertIn("factory halt", commands_of(text[mine:theirs]))
        self.assertEqual(commands_of(text[theirs:]), {"factory engine do find-stop"})
        self.assertNotIn("factory other", text)
        text, code = clihelp.found(["stop"], commands, None, "no build here")
        self.assertEqual(code, 0)
        self.assertIn("factory halt", commands_of(text))
        self.assertIn("The engine's reads and actions were not searched: no build here.", text)
        empty = {**table, "reads": [], "actions": [], "found": [], "missing": ["zqxjv"]}
        text, code = clihelp.found(["zqxjv"], commands, empty, "")
        self.assertEqual(code, 1)
        self.assertIn("Nothing has the words `zqxjv`. The topics: factory", text)

    def test_table_of_says_why_the_table_is_missing(self):
        with mock.patch.object(engine, "current_build", return_value=None), \
                mock.patch.object(engine, "_asked", side_effect=AssertionError("asked with no build")):
            table, why = engine.table_of()
        self.assertIsNone(table)
        self.assertTrue(why.startswith("the engine is not installed here"))
        for answer, expected in (((None, "the build's last line"), (None, "the build's last line")),
                                 (({"error": {"message": "no option words"}}, ""), (None, "no option words")),
                                 (({"api": 1, "data": {"reads": []}}, ""), ({"reads": []}, ""))):
            with self.subTest(answer=answer), mock.patch.object(engine, "current_build", return_value="b1"), \
                    mock.patch.object(engine, "_asked", return_value=answer) as asked:
                self.assertEqual(engine.table_of("words=time lost"), expected)
            asked.assert_called_once_with("get", "/", "words=time lost")


class TopicsAndCommands(Fixture):
    def test_every_commands_help_ends_with_its_example_or_keeps_its_refusal(self):
        for c in cli.COMMANDS:
            with self.subTest(command=c.name):
                code, out, err = self.main(c.name, "--help")
                if code == 0:
                    self.assertEqual(out.rstrip().splitlines()[-1], f"Example: {c.example}")
                else:
                    self.assertNotIn("Example:", out + err)

    def test_a_command_named_like_a_topic_needs_a_subcommand(self):
        self.assertEqual({c.name for c in cli.COMMANDS if c.name in topics.TOPICS}, TOPIC_NAMED,
                         "a new command named like a topic: decide it (topics.py's rule)")
        for name in sorted(TOPIC_NAMED):
            with self.subTest(command=name):
                code, out, err = said(lambda: cli.BY_NAME[name].run([], None))
                if code == 0:
                    self.assertIn("usage: factory", out, "alone it prints its help")
                else:
                    self.assertEqual(code, cliparse.EXIT_USAGE)
                    self.assertIn("required", err, "alone it refuses for a missing subcommand")


class ThePointer(unittest.TestCase):
    def test_the_pointer_is_among_what_a_session_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            self.assertIn("--plugin-dir", agentclients.CLIENTS["claude"].plugin_args)
            self.assertIn("{plugin}", agentclients.CLIENTS["claude"].plugin_args)
            loaded = [d for root in (project, PLUGIN) for d in skill_checks.discover(skill_config.load(root))
                      if d.kind == "skill" and d.fm and not d.fm.error]
        self.assertTrue(any(d.path.is_relative_to(project) for d in loaded), "the project's own skills load")
        pointers = [d for d in loaded if d.fm.data.get("disable-model-invocation") is not True
                    and "`factory find " in str(d.fm.data.get("description", ""))]
        self.assertEqual(len(pointers), 1, "one model-invocable skill carries the pointer")
        named = re.search(r"`factory (\w+)", str(pointers[0].fm.data["description"]))
        assert named is not None
        self.assertIn(named.group(1), cli.BY_NAME, "the pointer names a command that exists")


if __name__ == "__main__":
    unittest.main()
