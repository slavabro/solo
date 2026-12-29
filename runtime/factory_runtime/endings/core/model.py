"""The record of an ending and the sentence a person reads for it. Standard library only, no I/O: `plugins/factory`
is stdlib only and a product installs the runtime without the plugin, so this file is also the runtime's
`factory_runtime/endings/core/model.py`, byte for byte (tests/test_endings.py holds them equal).

An `Ending` is set by code where something ends, from what that code holds: its kind is never worked out from words.
The catalogue (endings.toml, and a project's) says each kind's sentence; `told` builds what a face shows. The source's
own words ride beside, quoted and labelled, and nothing is decided from them."""

from __future__ import annotations

import json
import re
import string
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

ENVELOPE = "ending"  # the first key of an encoded record: its format's version
# source: the stored record's format, defined here and documented at runlog.SCHEMA: a new shape is a new number
VERSION = 1
LEGACY = "ending.legacy"  # a row written before the record: its text, as recorded
FALLBACK = "ending.fallback"  # a kind the catalogue does not hold
HIDDEN = "[redacted]"
REWORDABLE = ("says", "says_without", "sample", "sample_said")  # what a project's file may change of a factory kind
CALM = ("again_running", "again_passed", "held_by_system")  # what came next when the person has nothing to do
NOTES = ("session", "asked")  # names that ride along with a record, shown folded and never in the sentence: the session
# a revision ran in, what the step asked a person and was told
WORLD, CONTRACT = "world", "contract"  # the classes of the engine's own endings (causes.py's; tests keep them equal)


class CatalogueError(ValueError):
    """A catalogue that cannot be used: a duplicate id, a hole its entry does not declare, an unknown class or tone."""


@dataclass(frozen=True)
class Quote:
    """The source's own words: verbatim, redacted and bounded, and who said them (a `[source.*]` of the catalogue)."""

    text: str
    by: str

    @classmethod
    def of(cls, text: str, by: str, shorten: Callable[[str], str], home: str = "") -> Quote | None:
        said = shorten(redact(text.strip(), home)).strip()
        return cls(said, by) if said else None


@dataclass(frozen=True)
class Ending:
    kind: str
    cls: str = ""
    names: Mapping[str, str] = field(default_factory=dict)
    said: Quote | None = None
    evidence: str = ""
    also: tuple[Ending, ...] = ()

    def facts(self) -> dict[str, str]:
        """What two endings are compared by besides their words: the kind and the names, as they are."""
        return {"kind": self.kind, **{f"name {k}": v for k, v in sorted(self.names.items())}}


_SECRETS = (
    re.compile(r"\b[a-z]+_pat_\w{10,}"),
    re.compile(r"gh[pousr]_\w+"),
    re.compile(r"sk-[\w-]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?<=\bBearer )\S+", re.I),
    re.compile(r"(?<=\bBasic )[\w+/=.-]+", re.I),
    re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"),
)
# A name that says it holds a secret, then `=` or `:`: its value. Tried only where a name starts (the look-behind), so a
# long word costs one pass, not one per letter; a match starting inside a word is the same match from the word's start.
_NAMED = re.compile(r"""(?<![\w.-])(["']?[\w.-]*(?:token|secret|passw(?:or)?d|pwd|apikey|(?:\b|_|-)key)["']?"""
                    r"""\s*[=:]\s*["']?)([^\s"',;}]+)""", re.I)


def redact(text: str, home: str = "") -> str:
    """The text with what looks like a credential taken out, and the home folder (`home`, given by the caller: this
    file does no I/O) written `~`."""
    if home:
        text = text.replace(home.rstrip("/") + "/", "~/")
    for pattern in _SECRETS:
        text = pattern.sub(HIDDEN, text)
    return _NAMED.sub(lambda m: m.group(1) + HIDDEN, text)


def plain(e: Ending, quote: bool = True) -> dict[str, Any]:
    """The record as plain data: the codec's and Temporal's (`quote=False`: what crosses a workflow boundary)."""
    said = None if e.said is None or not quote else {"text": e.said.text, "by": e.said.by}
    return {"kind": e.kind, "cls": e.cls, "names": dict(e.names), "said": said, "evidence": e.evidence,
            "also": [plain(a, quote) for a in e.also]}


def of_plain(data: Mapping[str, Any]) -> Ending:
    said = data.get("said")
    return Ending(str(data["kind"]), str(data.get("cls", "")), {str(k): str(v) for k, v in data.get("names", {}).items()},
                  Quote(str(said["text"]), str(said["by"])) if isinstance(said, dict) else None,
                  str(data.get("evidence", "")), tuple(of_plain(a) for a in data.get("also", ())))


def encode(e: Ending) -> str:
    """The text the run log keeps in the column that held free text."""
    return json.dumps({ENVELOPE: VERSION, **plain(e)}, ensure_ascii=False)


def decode(text: str) -> Ending | None:
    """The record in a stored value; None when it is not one (a row written before the record)."""
    try:
        data = json.loads(text)
        return of_plain(data) if isinstance(data, dict) and data.get(ENVELOPE) == VERSION else None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def legacy(text: str, cls: str, names: Mapping[str, str], shorten: Callable[[str], str], home: str = "") -> Ending:
    """A row written before the record: its text, as recorded, redacted and bounded like any quote, and never read."""
    return Ending(LEGACY, cls, names, Quote.of(text, "recorded", shorten, home))


@dataclass(frozen=True)
class Entry:
    id: str
    says: str
    source: str
    classes: tuple[str, ...]
    names: tuple[str, ...]
    optional: tuple[str, ...]
    says_without: str
    times: tuple[str, ...]
    tone: str
    quotes: bool
    by: str  # "core" for the kinds the core sets (legacy, fallback); "" for an adapter's
    sample: Mapping[str, str]
    sample_said: str


@dataclass(frozen=True)
class Next:
    """What happened after the ending, as the run log shows it (the reader derives it): a catalogue `[next.*]` id."""

    state: str
    at: str = ""
    what: str = ""
    result: str = ""


@dataclass(frozen=True)
class Do:
    """What a person can do: an action of the one table (engine/api.py) and its fields. Its words are the catalogue's
    `[do.<key>]`; `key` is the action, or the action and a variant (`flow-resume.run`)."""

    key: str
    action: str
    fields: Mapping[str, str]


@dataclass(frozen=True)
class Told:
    """What a face shows for one ending. The same value on every face; `text()` is the terminal's."""

    kind: str
    tone: str
    mark: str
    word: str
    sentence: str
    next: str
    you: str
    can_do: tuple[tuple[Do, str], ...]
    quote_head: str
    quote: str
    by: str
    evidence: str
    evidence_label: str
    also: tuple[str, ...]
    complete: bool
    fell_back: bool
    notes: tuple[str, ...] = ()  # what rode along (NOTES), shown folded

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "tone": self.tone, "mark": self.mark, "word": self.word, "sentence": self.sentence,
                "next": self.next, "you": self.you,
                "can_do": [{"action": d.action, "fields": dict(d.fields), "says": says} for d, says in self.can_do],
                "quote_head": self.quote_head, "quote": self.quote, "by": self.by, "evidence": self.evidence,
                "evidence_label": self.evidence_label, "also": list(self.also), "complete": self.complete,
                "fell_back": self.fell_back, "notes": list(self.notes)}

    def text(self) -> str:
        """The part's order: the mark and the sentence, the source's words, the also lines, then what next."""
        lines = [f"{self.mark} {self.word}: {self.sentence}".strip()]
        lines += [f"{self.by}: “{self.quote}”"] if self.quote else []
        lines += [f"Also: {a}" for a in self.also]
        lines += [" ".join(x for x in (self.next, self.you) if x)]
        lines += list(self.notes)
        return "\n".join(line for line in lines if line)


class Catalogue:
    """The sentences: the factory's table and a project's beside it (which may add kinds and reword a factory kind's
    sentence). Loaded from parsed TOML by the caller."""

    def __init__(self, tables: Iterable[Mapping[str, Any]]) -> None:
        self.whose: dict[str, str] = {}
        self.source: dict[str, tuple[str, str]] = {}  # id → (its label, its evidence link's label)
        self.tone: dict[str, tuple[str, str]] = {}  # id → (mark, word)
        self.next: dict[str, str] = {}
        self.result: dict[str, str] = {}
        self.do: dict[str, str] = {}
        self.you: dict[str, str] = {}
        self.entries: dict[str, Entry] = {}
        for depth, table in enumerate(tables):
            self.whose.update({k: str(v["whose"]) for k, v in table.get("class", {}).items()})
            self.source.update({k: (str(v["label"]), str(v.get("evidence", ""))) for k, v in table.get("source", {}).items()})
            self.tone.update({k: (str(v["mark"]), str(v["word"])) for k, v in table.get("tone", {}).items()})
            self.next.update({k: str(v["says"]) for k, v in table.get("next", {}).items()})
            self.result.update({k: str(v) for k, v in table.get("result", {}).items()})
            self.do.update({k: str(v["says"]) for k, v in table.get("do", {}).items()})
            self.you.update({k: str(v) for k, v in table.get("you", {}).items()})
            seen: set[str] = set()
            for raw in table.get("kind", ()):
                if str(raw["id"]) in seen:
                    raise CatalogueError(f"kind `{raw['id']}` is declared twice in one file")
                seen.add(str(raw["id"]))
                self._add(raw, reword=depth > 0 and str(raw["id"]) in self.entries)

    def _add(self, raw: Mapping[str, Any], reword: bool) -> None:
        if reword:  # a project's own words for a factory kind: only the words change
            if extra := set(raw) - {"id", *REWORDABLE}:
                raise CatalogueError(f"kind `{raw['id']}` is the factory's: a project may change only "
                                     f"{', '.join(REWORDABLE)}, not {sorted(extra)}")
            raw = {**self._raw(self.entries[str(raw["id"])]), **raw}
        entry = Entry(str(raw["id"]), str(raw["says"]), str(raw["source"]), tuple(raw.get("classes", ())),
                      tuple(raw.get("names", ())), tuple(raw.get("optional", ())), str(raw.get("says_without", "")),
                      tuple(raw.get("times", ())), str(raw.get("tone", "")), bool(raw.get("quotes", False)),
                      str(raw.get("by", "")), {str(k): str(v) for k, v in raw.get("sample", {}).items()},
                      str(raw.get("sample_said", "")))
        declared = {*entry.names, *entry.optional, "whose"}
        for words in filter(None, (entry.says, entry.says_without)):
            holes = {name for _, name, _, _ in string.Formatter().parse(words) if name}
            if unknown := holes - declared:
                raise CatalogueError(f"kind `{entry.id}`: its sentence uses {sorted(unknown)} that it does not declare")
            if "whose" in holes and not entry.classes:
                raise CatalogueError(f"kind `{entry.id}`: `{{whose}}` needs a class the kind declares")
        if entry.optional and not entry.says_without:
            raise CatalogueError(f"kind `{entry.id}`: optional names need `says_without`")
        if unknown := set(entry.classes) - set(self.whose):
            raise CatalogueError(f"kind `{entry.id}`: unknown classes {sorted(unknown)}")
        if entry.tone not in self.tone:
            raise CatalogueError(f"kind `{entry.id}`: unknown tone `{entry.tone}`")
        self.entries[entry.id] = entry

    @staticmethod
    def _raw(entry: Entry) -> dict[str, Any]:
        return {"id": entry.id, "says": entry.says, "source": entry.source, "classes": list(entry.classes),
                "names": list(entry.names), "optional": list(entry.optional), "says_without": entry.says_without,
                "times": list(entry.times), "tone": entry.tone, "quotes": entry.quotes, "by": entry.by,
                "sample": dict(entry.sample), "sample_said": entry.sample_said}

    def sentence(self, e: Ending, when: Callable[[str], str] = str) -> tuple[str, bool, bool]:
        """(the sentence, the kind was not in the catalogue, the record is complete). `when` says an instant as the
        face does, with its day when it is not today."""
        entry = self.entries.get(e.kind)
        if entry is None:
            return self.entries[FALLBACK].says.format(step=e.names.get("step", "A step")), True, False
        names = {**{n: "" for n in (*entry.names, *entry.optional)}, **e.names}
        names.update({t: when(names[t]) for t in entry.times if names.get(t)})
        words = entry.says_without if any(not names[o] for o in entry.optional) else entry.says
        if e.kind == LEGACY:
            names["result"] = self.result.get(names.get("result", ""), names.get("result", ""))
        complete = (set(entry.names) <= {k for k, v in e.names.items() if v} and (not entry.classes or e.cls in entry.classes)
                    and (e.said is not None or not entry.quotes))
        return words.format(whose=self.whose.get(e.cls, ""), **names), False, complete

    def told(self, e: Ending, nxt: Next | None = None, can_do: Iterable[Do] = (),
             when: Callable[[str], str] = str) -> Told:
        """Everything a face shows for `e`; `when` says a time as the face does."""
        words, fell_back, complete = self.sentence(e, when)
        entry = self.entries.get(e.kind) or self.entries[FALLBACK]
        mark, word = self.tone[entry.tone]
        later = ""
        if nxt is not None and nxt.state in self.next and (nxt.state != "ended" or nxt.result in self.result):
            later = self.next[nxt.state].format(at=when(nxt.at), what=nxt.what,
                                                result=self.result.get(nxt.result, nxt.result))
        doing = tuple((d, self.do[d.key]) for d in can_do)
        state = nxt.state if nxt is not None else ""
        you = (self.you["can"] + " " + "; ".join(says for _, says in doing) if doing else
               self.you["nothing"] if state in CALM else self.you["ended"] if later and state == "ended" else "")
        quote = e.said.text if e.said else ""
        by, link = self.source.get(e.said.by, (e.said.by, "")) if e.said else ("", "")
        if e.evidence and not link:
            link = self.source.get(entry.source, ("", ""))[1]
        return Told(e.kind, entry.tone, mark, word, words, later, you, doing, quote.splitlines()[0] if quote else "",
                    quote, by, e.evidence, link, tuple(self.sentence(a, when)[0] for a in e.also), complete, fell_back,
                    tuple(e.names[n] for n in NOTES if e.names.get(n)))


F = TypeVar("F", contravariant=True)


class Source(Protocol[F]):
    """One kind of source of an ending. It takes the typed fact its caller holds where the ending happens, returns the
    record, and never raises. It reads the source's words only to quote them; `requote` gives a record that crossed a
    workflow boundary without its quote its words back from the kept evidence."""

    id: str
    kinds: tuple[str, ...]

    def ending(self, fact: F) -> Ending: ...

    def requote(self, e: Ending, kept: str, lines: int) -> Quote | None: ...


@dataclass(frozen=True)
class EngineFact:
    """What the engine knows of a failure from its type alone (a timeout's kind, `non_retryable`), set where it meets
    it: in a workflow too, so it lives in the core, which does no I/O."""

    step: str
    how: str  # silent | out_of_time | slept | paused | between_steps | anything else: the fallback, with the step named
    permanent: bool = False  # the typed failure's non_retryable
    since: str = ""  # instants, as the run log stores times
    until: str = ""


class EngineSource:
    id = "engine"
    kinds = ("engine.silent", "engine.out_of_time", "engine.slept", "engine.paused", "engine.between_steps")

    def ending(self, fact: EngineFact) -> Ending:
        kind = f"engine.{fact.how}" if f"engine.{fact.how}" in self.kinds else FALLBACK
        names = {**({"step": fact.step} if fact.step else {}),
                 **({"from": fact.since, "to": fact.until} if fact.how == "slept" else {})}
        cls = "" if fact.how in ("slept", "paused") else CONTRACT if fact.permanent else WORLD  # no one's failure
        return Ending(kind, cls, names)

    def requote(self, e: Ending, kept: str, lines: int) -> Quote | None:
        return None  # what the engine knows is in the names
