"""The one parser of every `factory` command, and how asked words are matched to what exists: a command that does
not exist answers with the nearest that do and the search line, never the whole usage. clihelp.py draws the help and
the search from the same items.

    Parser                                  argparse's, answering a subcommand that is not there `unknown`'s way
    Item                                    a topic, command, read, action or stream, as help and search show it
    rank(asked, items) -> (best, missing)   the items with the most of the asked words, best first
    spelled(word, names) -> [str]           the names spelled most like the word (the factory's one such matcher)
    nearest(word, items) -> [Item]          spelled like the word, then having it
    unknown(prog, word, items) -> str       the answer to a command line that names nothing
    rows(items, labelled) -> [str]          one line an item, the commands lined up
"""

from __future__ import annotations

import argparse
import difflib
import math
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

# argparse's exit status for a command line it refuses: a command that is not there exits the same
# source: ArgumentParser.error, "exits with status code 2" (https://docs.python.org/3/library/argparse.html#exiting-methods)
EXIT_USAGE = 2
# How alike (difflib.SequenceMatcher's ratio) a name must be to a word to be "spelled like" it. No state or fact holds
# that judgment and the names cannot derive it (with no floor `xyz` answers `inbox`), so it is the measure's own
# documented "close", declared once: reports/layout.py reads it via spelled.
# source: difflib.get_close_matches, "cutoff (default 0.6)" (https://docs.python.org/3/library/difflib.html#difflib.get_close_matches)
SPELLED_LIKE = 0.6


@dataclass(frozen=True)
class Item:
    """Something a person can run or read, as help and search show it."""

    kind: str  # "topic", "command", "read", "action" or "stream"
    name: str
    says: str  # its own sentence
    command: str  # the command line that runs or shows it
    topic: str  # its topic's id (topics.TOPICS); "" for a subcommand, whose parser knows none
    more: str = ""  # the words of its options, fields and answer: searched, and weighed below its own


def words(text: str) -> list[str]:
    """The words of a text as search compares them, in order: lower case, a possessive or plural `s` dropped, so
    `run's`, `runs` and `run` are one word (a word ending in `ss` keeps it)."""
    out = []
    for token in re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower()):
        word = token.split("'")[0]
        out.append(word[:-1] if len(word) > 1 and word.endswith("s") and not word.endswith("ss") else word)
    return out


def rank(asked: Iterable[str], items: Sequence[Item]) -> tuple[list[Item], list[str]]:
    """(the items that have the most of the asked words, best first; the asked words no item has). Best first: more of
    the words in its name or command, then in its own sentence, then the rarer words, each weighing
    log(items / items that have it), so a word nearly every item has (`a`, `the`) counts for almost nothing; a tie
    keeps the items' own order. How many show is the words' to say: every item with the most of them."""
    wanted = list(dict.fromkeys(w for text in asked for w in words(text)))
    texts = [(set(words(f"{i.name} {i.command}")), set(words(i.says)),
              set(words(f"{i.name} {i.command} {i.says} {i.more}"))) for i in items]
    have = {w: sum(w in every for _, _, every in texts) for w in wanted}
    there = [w for w in wanted if have[w]]
    weight = {w: math.log(len(items) / have[w]) for w in there}
    scored = []
    for n, (item, (named, own, every)) in enumerate(zip(items, texts)):
        matched = [w for w in there if w in every]
        if matched:
            key = (len(matched), sum(w in named for w in matched), sum(w in own for w in matched),
                   sum(weight[w] for w in matched), -n)
            scored.append((key, item))
    best = max((key[0] for key, _ in scored), default=0)
    ranked = sorted((s for s in scored if s[0][0] == best), key=lambda s: s[0], reverse=True)
    return [item for _, item in ranked], [w for w in wanted if not have[w]]


def spelled(word: str, names: Iterable[str]) -> list[str]:
    """The names spelled most like a word that names nothing: every one that ties for the best SequenceMatcher ratio
    with it, in their own order, when that ratio reaches SPELLED_LIKE. How many show is the names' to say: no count."""
    scored = [(difflib.SequenceMatcher(None, word, name).ratio(), name) for name in dict.fromkeys(names)]
    best = max((ratio for ratio, _ in scored), default=0.0)
    return [name for ratio, name in scored if best >= SPELLED_LIKE and ratio == best]


def nearest(word: str, items: Sequence[Item]) -> list[Item]:
    """The items nearest a word that names nothing: those whose name is spelled like it (`spelled`), then those that
    have it (`rank`), each once."""
    close = spelled(word, (i.name for i in items))
    by_spelling = [i for name in close for i in items if i.name == name]
    return list(dict.fromkeys([*by_spelling, *rank([word], items)[0]]))


def rows(items: Sequence[Item], labelled: bool = False) -> list[str]:
    """One line an item: the command that runs it, then (labelled: its kind and topic, then) its sentence; the
    commands lined up by the longest among them."""
    width = max((len(i.command) for i in items), default=0)
    return [f"  {i.command:<{width}}  " + (f"{i.kind} · {i.topic} · " if labelled else "") + i.says for i in items]


def unknown(prog: str, word: str, items: Sequence[Item]) -> str:
    """What a command line that names nothing answers (on stderr, exit EXIT_USAGE): the nearest that exist, each with
    the command that runs it, and the search over everything with every word of the line; never the whole usage."""
    near = nearest(word, items)
    lines = [f"{prog}: no command `{word}`." + (" The nearest:" if near else f" Its commands: {prog} --help")]
    lines += rows(near)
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
            siblings = [Item("command", name, said.get(name, ""), f"{self.prog} {name}", "")
                        for name in action.choices or {}]
            self.exit(EXIT_USAGE, unknown(self.prog, value, [*siblings, *(self.nearby() if self.nearby else [])]))
        super()._check_value(action, value)
