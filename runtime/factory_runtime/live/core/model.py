"""What a live read is: its key, its declared spec, what a producer answers, what is pushed, and the version that
decides whether anything changed (the answer without its clock fields)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

SEPARATOR = ":"
PATH = "."


class UnknownRead(ValueError):
    """A key naming no declared read, a scope a read does not take, or a scope it needs and has none."""


class Scope:
    """Whether a read's key takes a scope: declared by the read, never guessed from the keys it happens to hold."""

    NONE = "none"  # one key: `kind`
    NEEDED = "needed"  # one key per scope: `kind:scope` (a project, a run)
    OPTIONAL = "optional"  # both: `kind` and `kind:scope` (a figure overall and by days)
    ALL = (NONE, NEEDED, OPTIONAL)


@dataclass(frozen=True, order=True)
class ReadKey:
    """A read and its scope (one run, one project): `kind` or `kind:scope` on the wire."""

    kind: str
    scope: str = ""

    def __str__(self) -> str:
        return f"{self.kind}{SEPARATOR}{self.scope}" if self.scope else self.kind

    @classmethod
    def parse(cls, raw: str) -> "ReadKey":
        kind, _, scope = raw.partition(SEPARATOR)
        if not kind:
            raise UnknownRead(f"a read key names a read: {raw!r}")
        return cls(kind, scope)


@dataclass(frozen=True)
class ReadSpec:
    """One kind of read, declared once.

    - `scope`: a `Scope` value: whether the key takes a scope
    - `clock_fields`: dotted paths of fields stamped with a clock on every answer, left out of the change test
    - `probe_every`: seconds between probes while viewed, the reader's own declared freshness; None when the
      source tells (events) and nothing is probed
    - `send_value`: the push carries the value (a component binding draws it); off for a server-rendered page
    """

    kind: str
    scope: str = Scope.NONE
    clock_fields: frozenset[str] = frozenset()
    probe_every: float | None = None
    send_value: bool = True


@dataclass(frozen=True)
class Answer:
    """What a producer gives the hub: a value (or why it could not read it), and how current it is."""

    value: Any = None
    error: str = ""
    stale: bool = False
    as_of: float | None = None  # wall time the source was last read, as the page says it; never part of the version
    stale_at: float | None = None  # wall time the value turns stale with no new answer; never part of the version


@dataclass(frozen=True)
class Push:
    key: str
    version: str
    value: Any = None
    error: str = ""
    stale: bool = False
    as_of: float | None = None
    stale_at: float | None = None


@dataclass(frozen=True)
class Beat:
    """Nothing changed and the stream is alive; `bound` is how long silence may last before a client calls the
    connection lost, `every` how often a beat comes, `at` the server's wall time (what a client compares `stale_at`
    with, so its own clock never decides)."""

    bound: float
    every: float
    at: float


def strip(value: Any, paths: frozenset[str]) -> Any:
    """`value` without the fields at `paths` (dotted); a list is walked item by item."""
    if isinstance(value, dict):
        here = {p for p in paths if PATH not in p}
        deeper: dict[str, set[str]] = {}
        for p in paths:
            head, dot, rest = p.partition(PATH)
            if dot:
                deeper.setdefault(head, set()).add(rest)
        return {k: strip(v, frozenset(deeper.get(k, ()))) for k, v in value.items() if k not in here}
    if isinstance(value, list):
        return [strip(v, paths) for v in value]
    return value


def version_of(answer: Answer, clock_fields: frozenset[str]) -> str:
    """The change test: equal versions mean nothing a person reads changed."""
    body = {"v": strip(answer.value, clock_fields), "e": answer.error, "s": answer.stale}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()  # whole: a cut digest could hide a change
