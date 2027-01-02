"""The CLI's help in three levels, its search and its answer to a command that is not there (#928), drawn from what is
declared: the topics (sfactory/topics.py), the commands (cli.COMMANDS) and the engine's table (its `/` read). The
engine's real table is engine/tests/test_help.py's; here the real commands and small sample tables.
Run: python3 -m unittest tests.test_clihelp"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import agentclients, cli, clihelp, cliparse, cost, dispatch_steps, engine, evalselect, search  # noqa: E402
from sfactory import config as config_mod, topics  # noqa: E402
from sfactory.branches import tidy as branches_tidy  # noqa: E402
from sfactory.machine import cli as machine_cli  # noqa: E402
from sfactory.tasks import cli as tasks_cli  # noqa: E402
from skillcheck import checks as skill_checks, config as skill_config  # noqa: E402
from test_flow import make_project  # noqa: E402

PLUGIN = Path(clihelp.__file__).resolve().parents[1]  # the plugin `{plugin}` names: the one this code runs from
TOPIC_NAMED = {"engine", "fleet", "ci", "flows"}  # among the commands whose name is a topic id (topics.py's rule)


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
        """`factory --repo FIXTURE ARGV…`, the --repo left out for a command that acts on no one repo (it refuses it)."""
        command = cli.BY_NAME.get(argv[0]) if argv else None
        lead = [] if command is not None and command.no_repo else ["--repo", str(self.repo)]
        return said(lambda: cli.main([*lead, *argv]))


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
                line = cliparse.command(clihelp.command_item(c))
                if not c.hidden:
                    self.assertIn(line, pages[c.topic])
                    continue
                self.assertTrue(c.hidden.strip(), "a hidden command says why")
                self.assertEqual([t for t, rows in pages.items() if line in rows], [])
                text, code = clihelp.found([c.name], cli.COMMANDS, None, "no build")
                self.assertEqual(code, 0)
                self.assertIn(line, commands_of(text))
                self.assertIn(c.hidden, text)
        with mock.patch.object(engine, "table_of", side_effect=AssertionError("level 1 asked the engine")):
            for argv in ([], ["--help"], ["help"]):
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
        for item in search.entries(table):
            with self.subTest(entry=item.name):
                own, line = pages[item.topic], cliparse.command(item)
                self.assertIn(line, commands_of(own))
                self.assertIn(item.says, own)
                self.assertEqual([t for t, page in pages.items() if t != item.topic and line in commands_of(page)], [])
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
        for argv, expected in ((["--help"], 0), ([], cliparse.EXIT_USAGE)):  # the pointer `factory dispatch --help` works
            with self.subTest(dispatch=argv):
                code, out, err = said(lambda: dispatch_steps.main(argv))
                self.assertEqual(code, expected)
                self.assertEqual(commands_of(out + err), {"factory dispatch look", "factory dispatch start"})
        code, _, err = said(lambda: dispatch_steps.main(["look", "extra"]))
        self.assertEqual(code, cliparse.EXIT_USAGE)
        self.assertIn("factory dispatch look takes no arguments", err)
        self.assertNotIn("no command", err)
        code, out, _ = said(lambda: evalselect.main(["--help"], cfg))
        self.assertEqual(code, 0)
        self.assertIn("usage: factory evals", out)
        code, out, _ = said(lambda: machine_cli.main([]))
        self.assertEqual(code, 0)
        self.assertIn("usage: factory machine", out)
        self.assertIn("setup", out)


class TheSearch(unittest.TestCase):
    def test_find_ranks_by_the_words_and_reports_the_missing(self):
        self.assertEqual(search.words("run's runs class"), ["run", "run", "class"])
        named = search.Item("command", "deploy", "ships the build", "ci")
        told = search.Item("read", "status", "where the deploy stands", "ci", "/status")
        deeper = search.Item("read", "builds", "every build", "ci", "/builds", more="deploy id")
        # deploy: in named's name, in told's own sentence, in deeper's options only: that order, whatever the list's
        self.assertEqual(search.rank(["deploy"], [deeper, told, named]), ([named, told, deeper], []))
        self.assertEqual(search.rank(["deploy"], [deeper, told, named], deep=False)[0], [named, told], "not by options")
        # a read is found by its path, never by the words a face writes it with (`factory engine get`)
        self.assertEqual(search.rank(["status"], [deeper, told])[0], [told])
        self.assertEqual(search.rank(["factory", "engine", "get"], [deeper, told]), ([], ["factory", "engine", "get"]))
        dog1 = search.Item("read", "one", "the dog", "ci")
        dog2 = search.Item("read", "two", "the dog", "ci")
        cat = search.Item("read", "three", "the cat", "ci")
        # cat or dog: each item has one of them, in its sentence; cat is in one item of three (log 3 = 1.10), dog in
        # two (log 1.5 = 0.41): the heavier cat ranks first, and no item has both, so none beats another
        self.assertEqual(search.rank(["cat", "dog"], [dog1, dog2, cat])[0], [cat, dog1, dog2])
        # the dog: `the` is in every item and weighs nothing; each dog has `the` as the cat does, and the rarer dog
        # too, so the cat (only `the`) is beaten and cut
        self.assertEqual(search.rank(["the", "dog"], [dog1, dog2, cat])[0], [dog1, dog2])
        self.assertEqual(search.rank(["the"], [dog1, dog2, cat])[0], [dog1, dog2, cat], "alone, it finds them all")
        # two words that weigh the same (each in one item of three) are one step: an item with either shows
        bird = search.Item("read", "four", "the bird", "ci")
        self.assertEqual(search.rank(["cat", "bird"], [dog1, cat, bird])[0], [cat, bird])
        # cost of a run: three items have `of`, `a` and `run` (each in 3 of 4: log 4/3 = 0.29), one has the rare
        # `cost` (log 4 = 1.39) in its name: cost ranks it first, and the three lack cost, so none of them beats it
        costs = search.Item("read", "costs", "agent spend", "measures", "/costs")
        runs = [search.Item("read", n, f"the {n} of a run", "runs") for n in ("flow", "step", "file")]
        self.assertEqual(search.rank(["cost of a run"], [*runs, costs]), ([costs, *runs], []))
        # the common words weigh more together than the rare one, and still never outrank or cut it: of ten items one
        # says spend (log 10 = 2.30), four say step, run and flow (log 2.5 = 0.92 each, 2.75 together), five none
        spender = search.Item("read", "spender", "agent spend", "measures")
        steps = [search.Item("read", f"s{n}", "step run flow", "flows") for n in range(4)]
        rest = [search.Item("read", f"r{n}", "nothing here", "ci") for n in range(5)]
        self.assertEqual(search.rank(["spend step run flow"], [*steps, *rest, spender])[0], [spender, *steps])
        # a rare word no other word goes with never cuts the rest: how, do and i are each in one item of five
        # (support), stop and a in two (flow-stop, trust-stop), run in three (flow-stop, every, log). The old rule,
        # the rarest word alone, showed support only. Support ranks first, then flow-stop (stop, a and run), then
        # trust-stop (stop and a): neither beats the other, as each lacks a word the other has or has nothing rarer.
        # Every and log have only run, which flow-stop has in a place as strong (its sentence), with the rarer stop:
        # both are cut
        support = search.Item("read", "support", "how do I ask for help", "ci")
        stopper = search.Item("action", "flow-stop", "stop a run", "runs")
        trust = search.Item("action", "trust-stop", "stop trusting a place", "ci")
        every = search.Item("read", "every", "each run", "runs")
        log = search.Item("read", "log", "what the run wrote", "runs")
        self.assertEqual(search.rank(["how do I stop a run"], [every, log, trust, stopper, support])[0],
                         [support, stopper, trust])
        # the words' weight orders before the name: cost is in two items of five (log 2.5 = 0.92), run in three
        # (log 5/3 = 0.51); named has cost in its name, said has cost and run in its sentence: said has the next
        # word too, so it ranks first, though named has cost in its name. Said does not cut named, as run, the word
        # said has and named lacks, is in three items: not rarer than cost, named's rarest. So both show
        named_cost = search.Item("read", "cost", "what it took", "measures")
        said = search.Item("read", "tally", "the cost of a run", "measures")
        others = [search.Item("read", n, s, "runs") for n, s in (("a", "a run"), ("b", "another run"), ("c", "nothing"))]
        self.assertEqual(search.rank(["cost run"], [named_cost, *others, said])[0], [said, named_cost])
        # the place keeps an item: cost is in both items (log 1 = 0), today in tally2 alone (log 2 = 0.69). Tally2
        # has cost and the rarer today, so by the words alone it would cut named_cost; but tally2 has cost only in its
        # sentence, a weaker place than named_cost's name, so it does not beat named_cost on cost, and both show
        tally2 = search.Item("read", "tally2", "the cost today", "measures")
        self.assertEqual(search.rank(["cost today"], [named_cost, tally2])[0], [tally2, named_cost])
        # one form for a word's plural, past and -ing, by the Snowball English stemmer's steps, never a list of pairs
        for same in (["crash", "crashes", "crashed", "crashing"], ["fail", "fails", "failed", "failing"],
                     ["use", "uses", "used", "using"], ["stop", "stops", "stopped", "stopping"], ["note", "notes"],
                     ["entry", "entries"], ["need", "needs", "needed"], ["class", "classes"], ["status", "statuses"],
                     ["api", "apis"]):
            with self.subTest(same=same):
                self.assertEqual(len(set(search.words(" ".join(same)))), 1, search.words(" ".join(same)))
        # what stays apart: a word the ending would leave too short to say keeps it, by the word's own syllables
        self.assertEqual(search.words("red ring our this note not one on here her"),
                         ["red", "ring", "our", "this", "note", "not", "one", "on", "here", "her"])
        self.assertEqual(search.rank(["crashes"], [dog1]), ([], ["crashes"]), "a missing word as it was asked")
        self.assertEqual(search.rank(["dog", "zebra"], [dog1, dog2, cat]), ([dog1, dog2], ["zebra"]))
        self.assertEqual(search.rank(["zebra"], [dog1]), ([], ["zebra"]))
        # the nearest: a name that is the word (as words() compares) and no more; else the word in a name, path or
        # sentence (never options), then the names spelled like it, each once
        tasks = search.Item("command", "tasks", "every task", "tasks")
        says_task = search.Item("read", "board", "where each task sits", "tasks", "/board")
        self.assertEqual(cliparse.nearest("taks", [named, told, tasks]), [tasks])
        self.assertEqual(cliparse.nearest("task", [says_task, tasks]), [tasks], "the name is the word: no more")
        self.assertEqual(cliparse.nearest("deploy", [deeper, told]), [told], "not through its options")
        self.assertEqual(cliparse.nearest("zqx", [deeper, told]), [])
        backlog = search.Item("read", "backlog", "every task where it sits", "tasks", "/backlog")
        deploys = search.Item("read", "deploys", "a deploy: its log", "ci", "/deploys")
        self.assertEqual(cliparse.nearest("log", [backlog, deploys]), [deploys, backlog],
                         "spelled like backlog never hides the sentence that says log")
        log_named = search.Item("read", "logs", "a deploy: its log", "ci", "/logs")
        self.assertEqual(cliparse.nearest("logx", [log_named, deploys]), [log_named], "spelled only: it alone")
        self.assertEqual(cliparse.spelled("abcd", ["abce", "abcf", "xyz"]), ["abce", "abcf"], "every name tied best")
        self.assertEqual(cliparse.spelled("tsak", ["task", "test", "tasks"]), ["task"])
        self.assertEqual(cliparse.spelled("xyz", ["inbox"]), [], f"below SPELLED_LIKE ({cliparse.SPELLED_LIKE})")
        self.assertEqual(cliparse.spelled("ab", []), [])

        table = sample_table(
            [sample_read("find-waits", "/find/waits", topics.DECISIONS.id, "how long runs wait for a person"),
             sample_read("find-kept", "/find/kept", topics.RUNS.id, "a file a step kept",
                         options=[field("wait", "the step that waits", False)])],
            [sample_action("find-stop", topics.RUNS.id, "end an open run")])
        self.assertEqual(search.searched(table, ["wait", "zqx"]),
                         {"found": [{"kind": "read", "name": "find-waits"}, {"kind": "read", "name": "find-kept"}],
                          "missing": ["zqx"]})
        answer = {**table, **search.searched(table, ["stop"])}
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
    def test_every_commands_help_ends_with_its_example(self):
        for c in cli.COMMANDS:  # every one answers --help: none may refuse it
            with self.subTest(command=c.name):
                code, out, err = self.main(c.name, "--help")
                self.assertEqual(code, 0, err)
                self.assertEqual(out.rstrip().splitlines()[-1], f"Example: {c.example}")
        code, out, _ = said(lambda: cost.main(["--help"]))
        self.assertEqual(code, 0)
        for name, says in cost.ACTIONS.items():  # one action a line, never one paragraph
            with self.subTest(action=name):
                self.assertTrue(any(line.split() == ["factory", "cost", name, *says.split()] for line in out.splitlines()))

    def test_a_command_named_like_a_topic_needs_a_subcommand(self):
        named = {c.name for c in cli.COMMANDS if c.name in topics.TOPICS}
        self.assertLessEqual(TOPIC_NAMED, named)
        for name in sorted(named):
            with self.subTest(command=name):
                code, out, err = said(lambda: cli.BY_NAME[name].run([], None))
                if code == 0:
                    self.assertIn("usage: factory", out, "alone it prints its help")
                else:
                    self.assertEqual(code, cliparse.EXIT_USAGE)
                    self.assertIn("required", err, "alone it refuses for a missing subcommand")
                line = cliparse.command(clihelp.command_item(cli.BY_NAME[name]))
                self.assertEqual(line, f"factory {name} --help", "its row reaches the command, not the topic")

    def test_a_repo_given_first_reaches_the_command_or_is_refused(self):
        other = make_project(Path(self.enterContext(tempfile.TemporaryDirectory())))
        with mock.patch.object(branches_tidy, "tidy", return_value=0) as tidied:
            code, _, err = said(lambda: cli.main(["--repo", str(other), "branches", "tidy", "--dry-run"]))
        self.assertEqual(code, 0, err)
        self.assertEqual(tidied.call_args.args[0], other)
        with mock.patch.object(cost, "run_blockers", return_value=[]) as checked:
            code, _, err = said(lambda: cli.main(["--repo", str(other), "cost", "check", "--capability", "c"]))
        self.assertEqual(code, 0, err)
        self.assertEqual(checked.call_args.args[0].resolve(), other.resolve())
        overview = clihelp.overview(cli.COMMANDS)
        for c in cli.COMMANDS:
            if c.no_repo:
                with self.subTest(refuses=c.name):
                    code, out, err = said(lambda: cli.main(["--repo", str(other), c.name, "--help"]))
                    self.assertEqual((code, out), (cliparse.EXIT_USAGE, ""))
                    self.assertIn(f"factory {c.name} takes no --repo: {c.no_repo}", err)
                    if not c.hidden:
                        self.assertIn(c.name, overview.split("refuse it:")[1])


class TheAction(unittest.TestCase):
    def test_the_action_runs_a_repo_command_on_its_path_and_a_no_repo_command_as_it_is(self):
        """The shipped action's own script, run as GitHub runs it (bash, its env, from the workspace): `--repo` before
        a no_repo command is refused, so the action hands the repo as the folder it runs in, never as a lead."""
        text = (ROOT / "action.yml").read_text()
        script = textwrap.dedent(text.split("      run: |\n", 1)[1])
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        repo = make_project(tmp / "project")
        (tmp / "workspace").mkdir()
        env = {**os.environ, "DIR": str(ROOT), "ARGS": "",
               "PYTHONPATH": os.pathsep.join([str(ROOT / "plugins/factory"), os.environ.get("PYTHONPATH", "")]),
               "REPO": str(repo), "GITHUB_PATH": str(tmp / "path"), "GITHUB_ENV": str(tmp / "env")}

        def action(run: str) -> subprocess.CompletedProcess:
            return subprocess.run(["bash", "-c", script], env={**env, "RUN": run}, cwd=tmp / "workspace",
                                  capture_output=True, text=True)

        done = action("rules engineering")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("# Engineering rules", done.stdout)
        done = action("config")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(Path(json.loads(done.stdout)["root"]).resolve(), repo.resolve())


class TheFind(Fixture):
    def test_find_searches_the_cli_and_the_tables_own_read(self):
        table = sample_table([], [sample_action("seam-tidy", topics.RUNS.id, "tidy an open run")])
        answer = {**table, **search.searched(table, ["tidy", "zqx"])}
        with mock.patch.object(engine, "table_of", return_value=(answer, "")) as asked:
            code, out, _ = self.main("find", "tidy", "zqx")
        asked.assert_called_once_with("words=tidy zqx")
        self.assertEqual(code, 0)
        mine, theirs = out.index("Topics and commands:"), out.index("The engine's reads and actions:")
        self.assertLess(mine, theirs)
        self.assertIn("factory branches", commands_of(out[mine:theirs]), "its sentence says tidy")
        self.assertEqual(commands_of(out[theirs:]), {"factory engine do seam-tidy"})
        self.assertIn("Nothing has: zqx", out)
        nothing = {**table, "actions": [], "found": [], "missing": ["zqxjv"]}
        with mock.patch.object(engine, "table_of", return_value=(nothing, "")):
            code, out, _ = self.main("find", "zqxjv")
        self.assertEqual(code, 1)
        self.assertIn("Nothing has the words `zqxjv`", out)


class TheOrder(unittest.TestCase):
    def test_what_was_printed_comes_before_a_childs_output(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from sfactory import engine; print('first'); "
                "engine._run([sys.executable, '-c', 'print(\\'second\\')'])")
        got = subprocess.run([sys.executable, "-c", code, str(ROOT / "plugins" / "factory")], capture_output=True,
                             text=True, check=True)
        self.assertEqual(got.stdout.split(), ["first", "second"])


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
