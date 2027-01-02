"""The one parser of every `factory` command, and the CLI's spelling of what search finds: a command that does not
exist answers with the nearest that do and the search line, never the whole usage. The search itself is search.py's
(no face's own); clihelp.py draws the help and `factory find` from the same items.

    Parser                                  argparse's, answering a subcommand that is not there `unknown`'s way
    command(item, prog) -> str              the command line that runs or shows an item: the CLI's spelling of it
    spelled(word, names) -> [str]           the names spelled most like the word (the factory's one such matcher)
    nearest(word, items) -> [Item]          named the word; else having it (name, path, sentence), then spelled like it
    unknown(prog, word, items) -> str       the answer to a command line that names nothing
    rows(items, labelled, prog) -> [str]    one line an item, the commands lined up
"""

from __future__ import annotations

import argparse
import difflib
from collections.abc import Callable, Iterable, Sequence

from . import topics
from .search import Item, rank, words

# argparse's exit status for a command line it refuses: a command that is not there exits the same
# source: ArgumentParser.error, "exits with status code 2" (https://docs.python.org/3/library/argparse.html#exiting-methods)
EXIT_USAGE = 2
# How alike (difflib.SequenceMatcher's ratio) a name must be to a word to be "spelled like" it. No state or fact holds
# that judgment and the names cannot derive it (with no floor `xyz` answers `inbox`), so it is the measure's own
# documented "close", declared once: reports/layout.py reads it via spelled.
# source: difflib.get_close_matches, "cutoff (default 0.6)" (https://docs.python.org/3/library/difflib.html#difflib.get_close_matches)
SPELLED_LIKE = 0.6


def spelled(word: str, names: Iterable[str]) -> list[str]:
    """The names spelled most like a word that names nothing: every one that ties for the best SequenceMatcher ratio
    with it, in their own order, when that ratio reaches SPELLED_LIKE. How many show is the names' to say: no count."""
    scored = [(difflib.SequenceMatcher(None, word, name).ratio(), name) for name in dict.fromkeys(names)]
    best = max((ratio for ratio, _ in scored), default=0.0)
    return [name for ratio, name in scored if best >= SPELLED_LIKE and ratio == best]


def command(item: Item, prog: str = "factory") -> str:
    """The command line that runs or shows an item, as the CLI writes it (search ranks none of it): a read by `get`
    and its path, an action by `do` and its name, a stream by the API's path, a topic or command under `prog` (the
    command line it is a subcommand of). A top-level command named like a topic gets `--help`: the word alone opens
    the topic (topics.py), so its row reaches the command."""
    if item.kind == "read":
        return f"factory engine get {item.path or '/'}"
    if item.kind == "action":
        return f"factory engine do {item.name}"
    if item.kind == "stream":
        return f"GET {item.path}"
    line = f"{prog} {item.name}"
    return f"{line} --help" if item.kind == "command" and prog == "factory" and item.name in topics.TOPICS else line


def nearest(word: str, items: Sequence[Item]) -> list[Item]:
    """The items nearest a word that names nothing: when a name spelled like it (`spelled`) is the word itself as
    search compares words (`runs` names the `runs` read), those and no more; else, each once, those that have the word
    in their name, path or own sentence (`rank`, not through their options' words), then those whose name is spelled
    like it (so `log` spelled like `backlog` never hides the reads that say log). The rest is the search's: `unknown`
    ends with its line."""
    close = spelled(word, (i.name for i in items))
    alike = [i for name in close for i in items if i.name == name]
    if any(words(name) == words(word) for name in close):
        return list(dict.fromkeys(alike))
    return list(dict.fromkeys([*rank([word], items, deep=False)[0], *alike]))


def rows(items: Sequence[Item], labelled: bool = False, prog: str = "factory") -> list[str]:
    """One line an item: the command that runs it (`command`, under `prog`), then (labelled: its kind and topic, then)
    its sentence; the commands lined up by the longest among them."""
    lines = [command(i, prog) for i in items]
    width = max((len(line) for line in lines), default=0)
    return [f"  {line:<{width}}  " + (f"{i.kind} · {i.topic} · " if labelled else "") + i.says
            for line, i in zip(lines, items)]


def unknown(prog: str, word: str, items: Sequence[Item]) -> str:
    """What a command line that names nothing answers (on stderr, exit EXIT_USAGE): the nearest that exist, each with
    the command that runs it, and the search over everything with every word of the line; never the whole usage.
    `items` are `prog`'s subcommands (and what its parser adds nearby)."""
    near = nearest(word, items)
    lines = [f"{prog}: no command `{word}`." + (" The nearest:" if near else f" Its commands: {prog} --help")]
    lines += rows(near, prog=prog)
    lines.append("Search everything: factory find " + " ".join([*prog.split()[1:], word]))
    return "\n".join(lines) + "\n"


class Parser(argparse.ArgumentParser):
    """argparse's parser with one difference: a subcommand that does not exist is answered `unknown`'s way, from its
    siblings (each with its help) and the items `nearby` adds (the engine's CLI adds its host commands and its table).
    A subparser is made of its parent's class (argparse's `parser_class` default), so the answer holds at every depth."""

    def __init__(self, *args: object, nearby: Callable[[], list[Item]] | None = None, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.nearby = nearby

    def _check_value(self, action: argparse.Action, value: object) -> None:
        # argparse names no public hook for a choice that is not there: this is the one method that checks it, on the
        # one Python the factory runs (.python-version); tests/test_clihelp.py holds the answer to it
        if action.nargs == argparse.PARSER and isinstance(value, str) and value not in (action.choices or {}):
            said = {a.dest: a.help or "" for a in getattr(action, "_choices_actions", ())}
            siblings = [Item("command", name, said.get(name, ""), "") for name in action.choices or {}]
            self.exit(EXIT_USAGE, unknown(self.prog, value, [*siblings, *(self.nearby() if self.nearby else [])]))
        super()._check_value(action, value)
