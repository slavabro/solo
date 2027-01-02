"""The CLI's help and search over the engine's real table (#928): every read and action is listed under its topic at
level 2, the `/` read's `words` finds an entry in an agent's own words and a plain question finds what it asks for, a
guess at an engine command answers with the nearest, and `get PATH --help` / `do NAME --help` say one entry. Nothing
here names the order over the real table: it grows (tests/test_clihelp.py proves the order on sample items)."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import io
import unittest

from engine import api, cli
from sfactory import cli as factory_cli, clihelp, cliparse, search, topics


def commands_of(page: str) -> set[str]:
    """The commands a page lists: each row's text before its first two-space gap, exactly (commands nest across
    topics, as /projects and /projects/{project}/ci, so a substring would match wrongly)."""
    return {line[2:].split("  ", 1)[0] for line in page.splitlines() if line.startswith("  ") and "  " in line[2:]}


def refused(argv: list[str]) -> tuple[int | str | None, str]:
    """(the exit status, what it said on stderr) of the engine CLI's parser refusing a command line."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        try:
            cli.parser().parse_args(argv)
        except SystemExit as done:
            return done.code, err.getvalue()
    raise AssertionError(f"{argv} was parsed, not refused")


class TheHelpIsTheTable(unittest.TestCase):
    def test_every_read_and_action_is_listed_under_its_topic(self):
        table = api.describe()
        pages = {t: commands_of(clihelp.topic_page(topic, (), table, "")) for t, topic in topics.TOPICS.items()}
        for item in search.entries(table):
            with self.subTest(entry=item.name, kind=item.kind):
                line = cliparse.command(item)
                self.assertIn(line, pages[item.topic], "listed under its own topic")
                others = [t for t, rows in pages.items() if t != item.topic and line in rows]
                self.assertEqual(others, [], "and under no other")

    def test_the_table_is_searched_in_an_agents_own_words(self):
        for words, name in (("cost", "costs"), ("time lost", "ruler"), ("a run's output file", "kept")):
            with self.subTest(words=words):
                answer = api.describe(words=words)
                self.assertIn({"kind": "read", "name": name}, answer["found"])
                read = next(r for r in answer["reads"] if r["name"] == name)
                self.assertEqual(read["path"], "/api/v1" + api.READS[name].path)
                self.assertEqual(answer["missing"], [])
        answer = api.describe(words="cost zqxjv")
        self.assertEqual(answer["missing"], ["zqxjv"])

    def test_a_plain_question_finds_what_it_asks_for(self):
        # no one word decides what shows: `a`, `of` and `run`, which many entries have, never cut the one with the
        # rarer word, however many of them there are; and a word rare in the table that the question is not about
        # (`do`, `did`, `today`) never cuts the entries with the words it is about
        for words, names in (("cost of a run", {"costs"}), ("why did a run fail", {"causes"}),
                             ("outputs of a step", {"kept"}), ("where is the addendum for this kind of project",
                                                               {"practices"}),
                             ("how do I stop a run", {"flow-stop"}), ("how do i see what a step cost", {"costs"}),
                             ("what did the agent spend on each step of the flow", {"costs"}),
                             ("show me the runs that failed today", {"causes"})):
            with self.subTest(words=words):
                found = {f["name"] for f in api.describe(words=words)["found"]}
                self.assertTrue(found & names, f"{sorted(names)} among {sorted(found)}")
        cost = next(c for c in factory_cli.COMMANDS if c.name == "cost")
        said, code = clihelp.found(["cost", "of", "a", "run"], factory_cli.COMMANDS,
                                   api.describe(words="cost of a run"), "")
        self.assertEqual(code, 0)
        self.assertIn(f"  {cliparse.command(clihelp.command_item(cost))}  ", said, "the CLI's cost command too")
        # a word's forms meet: what `fail` finds, `failed` finds, in the table and among the CLI's topics and
        # commands; a word that nothing has is said plainly by `factory find` itself
        mine = [*clihelp.topic_items(), *(clihelp.command_item(c) for c in factory_cli.COMMANDS)]
        for base, forms in (("fail", ("fails", "failed", "failing")), ("crash", ("crashes", "crashed"))):
            meant, ours = api.describe(words=base)["found"], search.rank([base], mine)[0]
            for word in forms:
                with self.subTest(word=word):
                    answer = api.describe(words=word)
                    self.assertEqual(answer["found"], meant)
                    self.assertEqual(search.rank([word], mine)[0], ours, "the CLI's topics and commands too")
                    # the table's half: missing when no entry has it, whatever the CLI's commands say
                    self.assertEqual(answer["missing"], [] if meant else [word])
                    said, code = clihelp.found([word], factory_cli.COMMANDS, answer, "")
                    self.assertEqual(code, 0 if meant or ours else 1)
                    if meant or ours:
                        self.assertNotIn("Nothing has the words", said)
                    else:
                        self.assertIn(f"Nothing has the words `{word}`", said)
        self.assertTrue(api.describe(words="fail")["found"], "an entry says fail")

    def test_a_guess_at_an_engine_command_answers_the_nearest(self):
        p = cli.parser()
        own = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))  # the parser's own commands,
        said = {a.dest: a.help or "" for a in own._choices_actions}  # as cliparse.Parser offers them
        items = [*(search.Item("command", n, said.get(n, ""), "") for n in own.choices), *cli._nearby()]
        by_line = {cliparse.command(i, "factory engine"): i for i in items}
        for guess in ("log", "schedules", "runs"):
            with self.subTest(guess=guess):
                code, err = refused([guess])
                self.assertEqual(code, cliparse.EXIT_USAGE)
                self.assertIn(f"no command `{guess}`", err)
                shown = [by_line[line[2:].split("  ", 1)[0]] for line in err.splitlines() if line.startswith("  ")]
                self.assertTrue(shown, "at least one nearest")
                word = search.words(guess)[0]
                for item in shown:  # its name spelled like the guess, or the word in its name, path or own sentence
                    self.assertTrue(cliparse.spelled(guess, [item.name])  # never only in its options'
                                    or word in search.words(f"{item.name} {item.path} {item.says}"), item)
                self.assertIn(f"factory find engine {guess}", err)
                self.assertNotIn("usage:", err)
        def nearest_to(guess: str) -> list[search.Item]:
            return [by_line[line[2:].split("  ", 1)[0]] for line in refused([guess])[1].splitlines()
                    if line.startswith("  ")]
        # `log` names the `logs` read: those named it, and no more, as for `runs` below. A name only spelled like the
        # word (backlog) never hiding the entries that say it is cliparse.nearest's own test (tests/test_clihelp.py).
        shown = nearest_to("log")
        self.assertTrue(all(search.words(i.name) == search.words("log") for i in shown),
                        "an item is named the word: those named it, and no more")
        self.assertIn(next(i for i in search.entries(api.describe()) if i.kind == "read" and i.name == "logs"), shown)
        shown = nearest_to("runs")
        self.assertTrue(all(search.words(i.name) == search.words("runs") for i in shown),
                        "an item is named the word: those named it, and no more")
        self.assertIn(next(i for i in search.entries(api.describe()) if i.kind == "read" and i.name == "runs"), shown)

    def test_one_entry_says_its_options_answer_and_example(self):
        kept = cli.entry_help("get", "/runs/{id}/kept/{seq}")
        self.assertIn("Options:", kept)
        self.assertIn("Answer", kept)
        self.assertIn(api.shown(api.READS["kept"])["cli"], kept)
        self.assertEqual(cli.entry_help("get", "/runs/r-1/kept/3"), kept, "a path with its values is the same read")
        stop = cli.entry_help("do", "flow-stop")
        self.assertIn("Fields:", stop)
        self.assertIn(api.shown(api.ACTIONS["flow-stop"])["cli"], stop)
        for verb, target in (("get", "/no/such/read"), ("do", "no-such-action")):
            with self.subTest(verb=verb), self.assertRaises(SystemExit) as caught:
                cli.entry_help(verb, target)
            self.assertIn("factory find", str(caught.exception.code))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = asyncio.run(cli.run(["get", "--help"]))
        said = " ".join(out.getvalue().split())
        self.assertEqual(code, 0)
        self.assertIn("`get /` lists every read", said)
        self.assertIn("factory find WORDS", said)
        for verb in ("get", "do"):
            with self.subTest(alone=verb), self.assertRaises(SystemExit) as caught:
                asyncio.run(cli.run([verb]))
            self.assertIsInstance(caught.exception.code, str, "a refusal: exit 1 with why")
            self.assertIn("--help", str(caught.exception.code))


if __name__ == "__main__":
    unittest.main()
