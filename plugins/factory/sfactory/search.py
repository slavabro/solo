"""The one search of what the system has: its topics, the CLI's commands and the engine's reads, actions and streams,
matched to asked words by their names, paths, sentences and fields. It belongs to no face: the engine's `/` read
(engine/api.py `describe`, so the API and the Desk too), the CLI's `factory find` and its nearest answer (clihelp.py,
cliparse.py) all rank by it. How a face writes an item (the CLI's command line) is that face's own, and no rank reads it.

    Item                                        a topic, command, read, action or stream, as search sees it
    words(text) -> [str]                        the words of a text as search compares them
    rank(asked, items, deep) -> (best, missing) the items the asked words find, by what they weigh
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
    """The words of a text as search compares them, in order: lower case, each in its one form (`_form`), so `run's`,
    `runs` and `run` are one word, and so are `crash`, `crashes`, `crashed` and `crashing`."""
    return [_form(token.split("'")[0]) for token in _tokens(text)]


def _tokens(text: str) -> list[str]:
    """The words of a text as it spells them: lower case, a possessive kept (`run's`)."""
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower())


def _form(word: str) -> str:
    """The one form of an English word that its plural, past and -ing forms share, by one rule of endings (no list of
    words): a plural's `s`, `es` or `ies` (to `y`) goes, then an `ed` or `ing` with a vowel before it, one of a doubled
    last letter with it (`stopped`, `running`), then a last `e` and a last `ur` (`use`, `used`, `using`; `fail`,
    `failure`). A word ending in `ss` or `us` is no plural (`class`, `status`); `eed` keeps its `ed`
    (`need`); a short word keeps what would leave it too short to say (`red`, `ring`, `our`)."""
    if len(word) > 4 and word.endswith(("ies", "ied")):
        return word[:-3] + "y"
    if word.endswith("es") and word[:-2].endswith(("s", "x", "z", "ch", "sh")):
        word = word[:-2]
    elif len(word) > 1 and word.endswith("s") and not word.endswith(("ss", "us")):
        word = word[:-1]
    for ending in ("ing", "ed"):
        stem = word[:-len(ending)]
        if word.endswith(ending) and re.search("[aeiouy]", stem) and not (ending == "ed" and stem.endswith("e")):
            word = stem[:-1] if len(stem) > 3 and stem[-1] == stem[-2] and stem[-1] not in "aeioulsz" else stem
            break
    if len(word) > 2 and word.endswith("e"):
        word = word[:-1]
    if len(word) > 4 and word.endswith("ur"):
        word = word[:-2]
    return word


def rank(asked: Iterable[str], items: Sequence[Item], deep: bool = True) -> tuple[list[Item], list[str]]:
    """(the items the asked words find, best first; the asked words no item has, as they were asked). An item has a
    word in its name or path, in its own sentence, or (deep) in the words of its options, fields and answer. What the
    words weigh decides: each weighs log(items / items that have it), so a word nearly every item has (`a`, `of`)
    weighs almost nothing and a rare one much. How many show is the words' and the items' to say, no count: every
    item that has an asked word and lacks less of their weight than the heaviest of them weighs, or lacks no more
    than any item does (so the best always show). So an item may lack only the common words, never the rare one, and
    one that has it is never cut by those with only the common ones. Best first: the most weight it has, then more of
    the words in its name or path, then in its own sentence; a tie keeps the items' own order."""
    wanted = list(dict.fromkeys(w for text in asked for w in words(text)))
    texts = []
    for i in items:
        named, own = set(words(f"{i.name} {i.path}")), set(words(i.says))
        texts.append((named, own, named | own | (set(words(i.more)) if deep else set())))
    have = {w: sum(w in every for _, _, every in texts) for w in wanted}
    there = [w for w in wanted if have[w]]
    weight = {w: math.log(len(items) / have[w]) for w in there}
    heaviest = max(weight.values(), default=0.0)
    lacks = [sum(weight[w] for w in there if w not in every) for _, _, every in texts]
    least = min((lacked for lacked, (_, _, every) in zip(lacks, texts) if every & set(there)), default=0.0)
    scored = []
    for n, (item, (named, own, every), lacked) in enumerate(zip(items, texts, lacks)):
        matched = [w for w in there if w in every]
        if matched and (lacked < heaviest or lacked <= least):
            key = (sum(weight[w] for w in matched), sum(w in named for w in matched),
                   sum(w in own for w in matched), -n)
            scored.append((key, item))
    ranked = sorted(scored, key=lambda s: s[0], reverse=True)
    spelt = dict.fromkeys(t for text in asked for t in _tokens(text))
    return [item for _, item in ranked], [t for t in spelt if not have[_form(t.split("'")[0])]]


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
    searches the table by this code): the entries the words find, best first, as `found` (each one's kind
    and name), and the words no entry has as `missing`."""
    hits, missing = rank(asked, entries(table))
    return {"found": [{"kind": i.kind, "name": i.name} for i in hits], "missing": missing}
