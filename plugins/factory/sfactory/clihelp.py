"""The CLI's help in three levels, and its search, drawn from what is declared: the topics (topics.py), the commands
(cli.COMMANDS, each a `Command`) and the engine's table (its `/` read, engine/api.py), searched by search.py and
written as the CLI writes them (cliparse.command). No line here is written for one command, read or topic.

    overview(commands) -> str                          `factory`: the topics, one line each, and how to search
    topic_page(topic, commands, table, why) -> str     `factory TOPIC`: its commands, and the engine's entries in it
    found(asked, commands, answer, why) -> (str, int)  `factory find WORDS`: what has the words, best first
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import topics
from .cliparse import rows
from .search import Item, entries, rank

FIND = "factory find WORDS"
HEADS = (("read", "Reads (`factory engine get PATH --help`: its options, answer and one example):"),
         ("action", "Actions (`factory engine do NAME --help`: its fields and one example):"),
         ("stream", "Streams (the API's, followed live):"))


@dataclass(frozen=True)
class Command:
    """One top-level command of the CLI, declared once (cli.COMMANDS): the dispatch, the help and the search read it."""

    name: str
    topic: str  # its topic's id (topics.TOPICS)
    says: str  # what it does, in one line
    example: str  # one command line that runs it: `factory NAME --help` ends with it
    run: Callable[[list[str], Path | None], int]  # its arguments after the name, and the --repo given before it
    hidden: str = ""  # why `factory TOPIC` leaves it out (search still finds it, with this reason); empty: listed
    no_repo: str = ""  # why it takes no `--repo PATH` before its name (what it acts on instead); empty: it takes one


def command_item(c: Command) -> Item:
    return Item("command", c.name, c.says + (f" (not listed: {c.hidden})" if c.hidden else ""), c.topic)


def topic_items() -> list[Item]:
    return [Item("topic", t.id, t.says, t.id) for t in topics.TOPICS.values()]


def overview(commands: Sequence[Command]) -> str:
    """Level 1, `factory` alone: how to search, then every topic in one line with the commands listed in it."""
    width = max(len(t) for t in topics.TOPICS)
    lines = ["usage: factory TOPIC | factory COMMAND [--help] | factory find WORDS", "",
             f"Solo's command line. To find anything (a command, a read, an action), start at `{FIND}`: each match "
             "prints with the command that runs it (e.g. `factory find time lost`).", "",
             "Topics: `factory TOPIC` lists its commands and the engine's reads and actions in it."]
    for t in topics.TOPICS.values():
        names = [c.name for c in commands if c.topic == t.id and not c.hidden]
        lines.append(f"  {t.id:<{width}}  {t.says}" + (f"; commands: {', '.join(names)}" if names else ""))
    anywhere = [c.name for c in commands if c.no_repo and not c.hidden]
    lines += ["", "A command acts on the repo at --repo PATH given before its name (default: the git root of the current "
              "directory)" + (f"; these act on no one repo and refuse it: {', '.join(anywhere)}." if anywhere else ".")]
    return "\n".join(lines) + "\n"


def topic_page(topic: topics.Topic, commands: Sequence[Command], table: Mapping[str, Any] | None, why: str) -> str:
    """Level 2, `factory TOPIC`: its commands, then the engine's reads, actions and streams in it, one line each.
    Without the table (`why`: no build installed, or its refusal) the commands alone, and why the rest is missing."""
    lines = [f"{topic.id}: {topic.says}", ""]
    mine = [command_item(c) for c in commands if c.topic == topic.id and not c.hidden]
    if mine:
        lines += ["Commands (`factory COMMAND --help`: its options and one example):", *rows(mine), ""]
    if table is None:
        lines += [f"The engine's reads and actions are not shown: {why}.", ""]
    else:
        own = [i for i in entries(table) if i.topic == topic.id]
        for kind, head in HEADS:
            part = [i for i in own if i.kind == kind]
            if part:
                lines += [head, *rows(part), ""]
        if not own:
            lines += ["The engine has no read or action in this topic.", ""]
    lines.append(f"Search everything: {FIND}")
    return "\n".join(lines) + "\n"


def found(asked: Sequence[str], commands: Sequence[Command], answer: Mapping[str, Any] | None,
          why: str) -> tuple[str, int]:
    """`factory find WORDS`: the topics and commands with the most of the words (ranked here, search.rank: they are
    the CLI's own), then the reads, actions and streams the `/` read found for them (`answer`: its `words` answer,
    in its order; None: `why` it is not there), each with the command that runs it; exit 1 when nothing has any."""
    mine, missing = rank(asked, [*topic_items(), *(command_item(c) for c in commands)])
    theirs: list[Item] = []
    if answer is not None:
        row = {(i.kind, i.name): i for i in entries(answer)}
        theirs = [row[(f["kind"], f["name"])] for f in answer["found"]]
        missing = [w for w in missing if w in answer["missing"]]
    asked_line = " ".join(asked)
    lines = [f"factory find {asked_line}: {len(mine) + len(theirs)} found"] if mine or theirs else \
        [f"Nothing has the words `{asked_line}`. The topics: factory"]
    if mine:
        lines += ["Topics and commands:", *rows(mine, labelled=True)]
    if theirs:
        lines += ["The engine's reads and actions:", *rows(theirs, labelled=True)]
    if (mine or theirs) and missing:
        lines.append("Nothing has: " + ", ".join(missing))
    lines.append(f"The engine's reads and actions were not searched: {why}." if answer is None else
                 "One read's options, answer and example: factory engine get PATH --help; one action's: "
                 "factory engine do NAME --help")
    return "\n".join(lines) + "\n", 0 if mine or theirs else 1
