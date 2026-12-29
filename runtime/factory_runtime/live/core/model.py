"""What a live read is: its key, its declared spec, what a producer answers, what is pushed, and the version that
decides whether anything changed (the answer without its clock fields)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

SEPARATOR = ":"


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

    - `reread_every`: seconds between reads while it is viewed. Every read has one, whatever tells it of a change: a
      notice only brings the next read forward and never replaces reading again, so a change no notice told (another
      machine, a write no hook sees, a value that turns with time alone, as a machine falling silent) reaches the page
      within this, and a same-version answer carries its later `stale_at` to the page (`Still`)
    - `scope`: a `Scope` value: whether the key takes a scope
    - `accepts(scope)`: whether a scope exists now (a served project, a configured repo, a number of days that
      parses); a read that takes a scope declares it, and the hub refuses any other before it subscribes
    - `clock_fields`: the fields stamped with a clock on every answer, left out of the change test, each by where it
      sits: a dotted path matched as a suffix at any depth (`reading.read_at` is a nested reading's own clock, never a
      `read_at` of the value's own, as a feed's last read, which is what a person reads)
    - `send_value`: the push carries the value (a component binding draws it); off for a server-rendered page
    """

    kind: str
    reread_every: float
    scope: str = Scope.NONE
    accepts: Callable[[str], bool] | None = None
    clock_fields: frozenset[str] = frozenset()
    send_value: bool = True

    def __post_init__(self) -> None:
        if not self.reread_every or self.reread_every <= 0:
            raise ValueError(f"{self.kind}: every read is read again while viewed (reread_every > 0), never only on a "
                             "notice")
        if self.scope not in Scope.ALL:
            raise ValueError(f"{self.kind}: scope is one of {Scope.ALL}")
        if self.scope != Scope.NONE and self.accepts is None:
            raise ValueError(f"{self.kind}: a read that takes a scope says which scopes exist (accepts)")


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
class Still:
    """A read was answered again with the same version: nothing a person reads changed, so the page is not redrawn,
    but when it was read (`as_of`) and when it turns stale with no new answer (`stale_at`) moved on, and the page's
    state follows them."""

    key: str
    version: str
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


def strip(value: Any, names: frozenset[str]) -> Any:
    """`value` without the fields `names` say, each a dotted path matched as a suffix of a field's path at any depth
    (`at` is every field named `at`; `reading.read_at` only a `read_at` inside a `reading`); a list is walked item by
    item and adds nothing to the path."""
    paths = [tuple(name.split(".")) for name in names]
    return _strip(value, paths, ())


def _strip(value: Any, paths: list[tuple[str, ...]], at: tuple[str, ...]) -> Any:
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            here = (*at, str(k))
            if not any(here[-len(p):] == p for p in paths if len(p) <= len(here)):
                out[k] = _strip(v, paths, here)
        return out
    if isinstance(value, list):
        return [_strip(v, paths, at) for v in value]
    return value


def version_of(answer: Answer, clock_fields: frozenset[str]) -> str:
    """The change test: equal versions mean nothing a person reads changed."""
    body = {"v": strip(answer.value, clock_fields), "e": answer.error, "s": answer.stale}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()  # whole: a cut digest could hide a change
