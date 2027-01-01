"""The one search of what the system has: its topics, the CLI's commands and the engine's reads, actions and streams,
matched to asked words by their names, paths, sentences and fields. It belongs to no face: the engine's `/` read
(engine/api.py `describe`, so the API and the Desk too), the CLI's `factory find` and its nearest answer (clihelp.py,
cliparse.py) all rank by it. How a face writes an item (the CLI's command line) is that face's own, and no rank reads it.

    Item                                        a topic, command, read, action or stream, as search sees it
    words(text) -> [str]                        the words of a text as search compares them
    rank(asked, items, deep) -> (best, missing) the items with the most of the asked words, best first
    entries(table) -> [Item]                    the table's reads, actions and streams (its `/` read's answer)
    searched(table, asked) -> dict              the `/` read's `words` answer: found (best first), missing
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Item:
    """Something a person can run or read, as search sees it: no face's spelling of it."""

    kind: str  # "topic", "command", "read", "action" or "stream"
    name: str
    says: str  # its own sentence
    topic: str  # its topic's id (topics.TOPICS); "" for a subcommand, whose parser knows none
    path: str = ""  # where it is reached, beside its name: a read's path below /api/v<version>, a stream's path
    more: str = ""  # the words of its options, fields and answer: searched, and weighed below its own


def words(text: str) -> list[str]:
    """The words of a text as search compares them, in order: lower case, a possessive or plural `s` dropped, so
    `run's`, `runs` and `run` are one word (a word ending in `ss` keeps it)."""
    out = []
    for token in re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower()):
        word = token.split("'")[0]
        out.append(word[:-1] if len(word) > 1 and word.endswith("s") and not word.endswith("ss") else word)
    return out


def rank(asked: Iterable[str], items: Sequence[Item], deep: bool = True) -> tuple[list[Item], list[str]]:
    """(the items that have the most of the asked words, best first; the asked words no item has). An item has a word
    in its name or path, in its own sentence, or (deep) in the words of its options, fields and answer. Best first:
    more of the words in its name or path, then in its own sentence, then the rarer words, each weighing
    log(items / items that have it), so a word nearly every item has (`a`, `the`) counts for almost nothing; a tie
    keeps the items' own order. How many show is the words' to say: every item with the most of them."""
    wanted = list(dict.fromkeys(w for text in asked for w in words(text)))
    texts = []
    for i in items:
        named, own = set(words(f"{i.name} {i.path}")), set(words(i.says))
        texts.append((named, own, named | own | (set(words(i.more)) if deep else set())))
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


def entries(table: Mapping[str, Any]) -> list[Item]:
    """The table's reads, actions and streams as search finds them (and help lists them): a read by its path as the
    table declares it, below `/api/v<version>`, an action by its name, a stream by its path; each with the words of
    its options, fields and answer."""
    root = f"/api/v{table['api']}"

    def said(fields: Sequence[Mapping[str, Any]]) -> str:
        return " ".join(f"{f['name']} {f['says']}" for f in fields)

    out = [Item("read", r["name"], r["says"], r["topic"], r["path"].removeprefix(root) or "/",
                said([*r["options"], *r["answer"]["keys"]])) for r in table["reads"]]
    out += [Item("action", a["name"], a["says"], a["topic"], more=said(a["fields"])) for a in table["actions"]]
    out += [Item("stream", x["name"], x["says"], x["topic"], x["path"]) for x in table["streams"]]
    return out


def searched(table: Mapping[str, Any], asked: Sequence[str]) -> dict[str, list[Any]]:
    """The `/` read's answer to `words` (engine/api.py `describe` calls it on its own table's answer, so every face
    searches the table by this code): the entries with the most of the words, best first, as `found` (each one's kind
    and name), and the words no entry has as `missing`."""
    hits, missing = rank(asked, entries(table))
    return {"found": [{"kind": i.kind, "name": i.name} for i in hits], "missing": missing}
