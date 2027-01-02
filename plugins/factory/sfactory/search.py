"""The one search of what the system has: its topics, the CLI's commands and the engine's reads, actions and streams,
matched to asked words by their names, paths, sentences and fields. It belongs to no face: the engine's `/` read
(engine/api.py `describe`, so the API and the Desk too), the CLI's `factory find` and its nearest answer (clihelp.py,
cliparse.py) all rank by it. How a face writes an item (the CLI's command line) is that face's own, and no rank reads it.

    Item                                        a topic, command, read, action or stream, as search sees it
    words(text) -> [str]                        the words of a text as search compares them
    rank(asked, items, deep) -> (best, missing) the items the asked words find, the rarest word first
    entries(table) -> [Item]                    the table's reads, actions and streams (its `/` read's answer)
    searched(table, asked) -> dict              the `/` read's `words` answer: found (best first), missing
"""

from __future__ import annotations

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
    more: str = ""  # the words of its options, fields and answer: searched, and a tie goes to its own words


def words(text: str) -> list[str]:
    """The words of a text as search compares them, in order: lower case, each in its one form (`_form`), so `run's`,
    `runs` and `run` are one word, and so are `crash`, `crashes`, `crashed` and `crashing`."""
    return [_form(token.split("'")[0]) for token in _tokens(text)]


def _tokens(text: str) -> list[str]:
    """The words of a text as it spells them: lower case, a possessive kept (`run's`)."""
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower())


VOWELS = "aeiouy"  # the Snowball English stemmer's vowels; a `y` it marks as a consonant is written `Y`
DOUBLES = ("bb", "dd", "ff", "gg", "mm", "nn", "pp", "rr", "tt")  # its doubles, undone after an ending goes


def _form(word: str) -> str:
    """The one form of an English word that its plural, its past and its -ing form share: steps 1a, 1b, 1c and 5 of
    the Snowball English stemmer (Porter2, snowballstem.org/algorithms/english/stemmer.html), so `crashes`, `crashed`
    and `crashing` are `crash`, `used` and `using` are `use`, and `entries` and `entry` are `entri`. When an ending
    goes is the word's own to say, by its regions R1 and R2 and its short syllables, never by a length: `note` keeps
    its `e` and never meets `not`, `one` never meets `on`, and `red`, `ring` and `this` keep their endings. Left out:
    steps 2 to 4 (a word's derivations: `failure` is not `fail`), its list of exceptional words, and its three
    prefixes that move R1."""
    if len(word) <= 2:
        return word
    marked = ""
    for c in word:  # a first `y`, and a `y` after a vowel, is a consonant
        marked += "Y" if c == "y" and (not marked or marked[-1] in VOWELS) else c
    w, r1 = marked, _region(marked, 0)
    r2 = _region(w, r1)
    if w.endswith("sses"):
        w = w[:-2]
    elif w.endswith(("ied", "ies")):
        w = w[:-3] + ("i" if len(w) > 4 else "ie")
    elif w.endswith("s") and not w.endswith(("us", "ss")) and any(c in VOWELS for c in w[:-2]):
        w = w[:-1]
    ending = next((e for e in ("eedly", "ingly", "edly", "eed", "ing", "ed") if w.endswith(e)), "")
    stem = w[:len(w) - len(ending)]
    if ending.startswith("ee"):
        w = stem + "ee" if len(stem) >= r1 else w
    elif ending and any(c in VOWELS for c in stem):
        if stem.endswith(("at", "bl", "iz")) or (r1 >= len(stem) and _short(stem)):  # `sized`, `hoping`: size, hope
            w = stem + "e"
        else:
            w = stem[:-1] if stem.endswith(DOUBLES) else stem  # `stopped`: stop
    if len(w) > 2 and w[-1] in "yY" and w[-2] not in VOWELS:
        w = w[:-1] + "i"
    if w.endswith("e") and (len(w) > r2 or (len(w) > r1 and not _short(w[:-1]))):
        w = w[:-1]
    elif w.endswith("ll") and len(w) > r2:
        w = w[:-1]
    return w.replace("Y", "y")


def _region(word: str, start: int) -> int:
    """Where the Snowball region after `start` begins: after the first non-vowel that follows a vowel (R1 from the
    word's start, R2 from R1's); the word's length when there is none."""
    return next((i + 1 for i in range(start + 1, len(word)) if word[i] not in VOWELS and word[i - 1] in VOWELS),
                len(word))


def _short(word: str) -> bool:
    """Whether a word ends in a short syllable, as Snowball says it: a vowel and then a non-vowel other than `w`, `x`
    or `Y`, after a non-vowel; or a word of a vowel and a non-vowel."""
    if len(word) == 2:
        return word[0] in VOWELS and word[1] not in VOWELS
    return len(word) > 2 and word[-3] not in VOWELS and word[-2] in VOWELS and word[-1] not in VOWELS + "wxY"


def rank(asked: Iterable[str], items: Sequence[Item], deep: bool = True) -> tuple[list[Item], list[str]]:
    """(the items the asked words find, best first; the asked words no item has, as they were asked). An item has a
    word in its name or path, in its own sentence, or (deep) in the words of its options, fields and answer. The
    rarer a word, the more it weighs (the fewer items have it: its idf, log(items / items that have it), in that
    order), and the heaviest word decides first: two items are compared by whether they have the heaviest asked word,
    then the next, words that weigh the same taken as one step and counted. So an item with a rarer asked word always
    ranks above one with only lighter words, however many of them, and `a` and `of` never outrank `cost`.
    No one word decides what shows, since a word rare in the items (`do`, `did`, `today`) is not always the one a
    question is about. An item is cut only when another beats it on every asked word: that one has each word this one
    has, in a place as strong (the name or path, then the own sentence, then the options), and also a word this one
    lacks that is rarer than this one's rarest. So many lighter words never cut a rarer one (`cost of a run` keeps
    `costs`), and a rare word no other word goes with never cuts the others (`how do I stop a run` keeps
    `flow-stop`). All of it is taken from the words and the items, with no stop-word list, count or tuned number.
    Ties go to more of the words in the name or path, then in the own sentence, then the items' own order."""
    wanted = list(dict.fromkeys(w for text in asked for w in words(text)))
    texts = []
    for i in items:
        named, own = set(words(f"{i.name} {i.path}")), set(words(i.says))
        texts.append((named, own, named | own | (set(words(i.more)) if deep else set())))
    have = {w: sum(w in every for _, _, every in texts) for w in wanted}
    steps = sorted({have[w] for w in wanted if have[w]})  # heaviest first: the fewest items have it
    held = [tuple(_where(w, places) for w in wanted) for places in texts]
    matched = [n for n, h in enumerate(held) if any(h)]

    def beaten(n: int) -> bool:
        rarest = min(have[w] for w, h in zip(wanted, held[n]) if h)
        return any(all(o >= h for o, h in zip(held[m], held[n]))
                   and any(o and not h and have[w] < rarest for w, o, h in zip(wanted, held[m], held[n]))
                   for m in matched)

    scored = []
    for n in matched:
        if not beaten(n):
            named, own, every = texts[n]
            key = tuple(sum(w in every for w in wanted if have[w] == step) for step in steps)
            scored.append(((key, sum(w in named for w in wanted), sum(w in own for w in wanted), -n), items[n]))
    ranked = sorted(scored, key=lambda s: s[0], reverse=True)
    spelt = dict.fromkeys(t for text in asked for t in _tokens(text))
    return [item for _, item in ranked], [t for t in spelt if not have[_form(t.split("'")[0])]]


def _where(word: str, places: Sequence[set[str]]) -> int:
    """How strongly an item has a word: by the first of its places (its name or path, its own sentence, all its words)
    that has it, the first the strongest; 0 when none has it."""
    return next((len(places) - n for n, place in enumerate(places) if word in place), 0)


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
