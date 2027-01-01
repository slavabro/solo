"""Readings: every live read the Desk (and, next, the API) shows, the one way (docs/designs/platform.md §5).

A reading is a value plus where it came from, when it was read, and why the last try failed (if it did). Each kind of
reading is declared once in READERS: its source in the reader's words and how long it stays fresh. A page calls it
stale once its refresh has not come back within the liveness bound after that (engine.toml's
`heartbeat_timeout_seconds`): no number of its own. No page decides any of these.

No page waits a set time for a read. A key a person's change expired (`Readings.changed`) is read before the next
page, to the read's end: they see what they did. Any other key with no value, or an old one, is read behind the
page, which shows what is kept (none: being read); the read's end is kept (the `kept` hook), and the live hub pushes it
to every page that shows it (engine/live.py), never a timer of the page's. The hub reads every viewed key again each
`fresh` whatever told it of a change (a notice only brings that read forward), so a change no notice told, or a value
that turns with time alone, reaches an open page within `fresh`. After that a face gets the last answer at
once; one older than `fresh` starts a single refresh in the background, and its end is pushed the same way. A key is
its wire scope (`scope`): a string, or None for a kind read once, and each kind's fetch is declared once
(`Readings.declare`), so the pages, the API and the live producer read a key the same way. A failed read
keeps the last good value with the reason it failed, and is tried again after `fresh`, as any read is, or at once
when a person asks (`Readings.again`, the reading-again action). How fresh is engine.toml's
`[readings."<kind>"] fresh_seconds` when set (`Readings.tune`), else the reader's own.
"""

from __future__ import annotations

import copy
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field, replace
from typing import Any, Generic, TypeVar

from factory_runtime.live.core.model import ReadKey, Scope, UnknownRead

from engine.factory import atonce, install

T = TypeVar("T")
SCOPE_PARTS = "|"  # the parts of a compound scope: `project|days`


def scope(*parts: object) -> str | None:
    """A key's wire scope from its parts (`project`, `project|days`): None parts are written empty, and a key with no
    part at all, or only None, is no scope (a kind read once)."""
    if not parts or all(p is None for p in parts):
        return None
    return SCOPE_PARTS.join("" if p is None else str(p) for p in parts)


def parts(scope: str | None, n: int) -> list[str | None]:
    """A compound scope's `n` parts, an empty one None: what a declared fetch reads its key from."""
    got: list[str | None] = [p or None for p in (scope or "").split(SCOPE_PARTS)]
    return (got + [None] * n)[:n]


def days_of(scope: str | None) -> int | None:
    """A window in days from its scope: none, every day."""
    return int(scope) if scope else None


def is_days(scope: str) -> bool:
    """A scope that is a window in days: a whole number of days, one or more."""
    return scope.isdigit() and int(scope) > 0


def key_subject(key: str | None) -> str:
    """A key's subject: the key itself, or a compound key's first part (`project` of `project|days`)."""
    return (key or "").split(SCOPE_PARTS)[0]


@dataclass(frozen=True)
class Reader:
    """One kind of reading, declared once."""

    kind: str
    source: str  # where it comes from, as a page says it: "GitHub", "the session transcripts"
    fresh: float  # seconds: read again behind the page after this long, and while viewed, at this period
    local: bool = False  # read from the factory's own record: a change (a notice) brings its next read forward
    heavy: bool = False  # parses every transcript: shares the machine's `at_once.local` slots with the others
    bound: float = install.Shared.heartbeat_timeout_seconds  # the liveness bound (`Readings.tune` gives engine.toml's)
    scope: str = Scope.NONE  # factory_runtime.live Scope: NEEDED for a read per project or per run, OPTIONAL for both
    # the fields of its value that are the read's own moment (a time as of the read, which moves with the clock alone),
    # each by its path as the live hub's change test matches it (`strip`): left out of the version, so a re-read that
    # found the same facts is no push. Every other field holds facts, never a measure to the read's moment (an age, a
    # countdown): `ClockTest` in engine/tests/test_live_desk.py reads every kind twice with the clock moved between
    clock: frozenset[str] = frozenset()

    @property
    def stale(self) -> float:
        """Past this age a page calls the value stale: its refresh, due at `fresh`, has not come back within the
        liveness bound, so it is failing or slow. No number of its own."""
        return self.fresh + self.bound


# its builds, schedules and what waits for you
ENGINE = Reader("engine.state", "the engine",
                fresh=60,  # chosen: notices bring a read forward: how late a change none told may show is a person's
                local=True)
# what waits for you, and every project's support
INBOX = Reader("inbox", "the run log, the repos and the case logs", local=True,
               fresh=15)  # chosen: notices bring a read forward: how late a change none told may show is a person's
# a project's CI: targets, runs, runners, read from the copy its feed keeps (sfactory/ci/store.py)
CI_SNAPSHOT = Reader("ci.snapshot", scope=Scope.NEEDED, source="the CI feed", local=True,
                     fresh=30)  # chosen: notices bring a read forward: how late a change none told may show is a person's
READERS: dict[str, Reader] = {r.kind: r for r in (
    replace(ENGINE, kind="flow.reads", local=False, scope=Scope.NEEDED),  # a flow's reads at its trigger, counted: kept as the engine's state
    replace(ENGINE, kind="run.woke", local=False, scope=Scope.NEEDED),  # the events that woke a run's waits, from its history: the same
    replace(ENGINE, kind="run.heard", local=False, scope=Scope.NEEDED),  # what a run's running step was last heard doing: the same
    Reader("github.ci", scope=Scope.NEEDED, source="GitHub",  # main's latest CI run, per project
           fresh=600),  # chosen: GitHub sends no change: its calls against a value's age are a person's
    Reader("github.prs", scope=Scope.NEEDED, source="GitHub",  # the factory's open PRs, per project
           fresh=600),  # chosen: GitHub sends no change: its calls against a value's age are a person's
    CI_SNAPSHOT,
    replace(CI_SNAPSHOT, kind="ci.tests",  # a project's full tests (fulltests.read): the same copy, read alike
            clock=frozenset({"week.since", "week.now"})),  # the week's window, to the read's moment (measure.Week)
    Reader("flow.usage", scope=Scope.NEEDED, source="the session transcripts", heavy=True,  # a project's spend, every flow's part
           fresh=120),  # chosen: no event says new spend, and a read parses every transcript: a person's
    Reader("costs", scope=Scope.OPTIONAL, source="the session transcripts", heavy=True,  # the costs page
           fresh=120),  # chosen: no event says new spend, and a read parses every transcript: a person's
    Reader("flows.figures", scope=Scope.OPTIONAL, source="the session transcripts and the run log", heavy=True,  # every flow's runs and spend
           clock=frozenset({"since"}),  # the window's start, the read's moment less its days (ops.FlowsFigures.since)
           fresh=120),  # chosen: no event says new spend, and a read parses every transcript: a person's
    Reader("flows.catalogue", "the repos' flows", local=True,  # every flow, at its merge
           fresh=30),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    ENGINE,
    Reader("engine.feeds", "the engine", local=True,  # every running feed and what it last read
           fresh=60),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    Reader("deploy.record", scope=Scope.NEEDED, source="the deploy record", local=True,  # an instance's rollouts
           fresh=120),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    Reader("rollout.run", scope=Scope.NEEDED, source="the engine", local=True,  # an environment's rollout, as it goes
           fresh=15),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    Reader("deploy.releases", scope=Scope.NEEDED, source="GitHub",  # what can ship, with CI's verdict on each
           fresh=60),  # chosen: GitHub sends no change: its calls against a value's age are a person's
    Reader("deploy.paused", scope=Scope.NEEDED, source="the deploy record", local=True,  # an instance paused, and why
           fresh=60),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    Reader("deploy.inventory", scope=Scope.NEEDED, source="the deploy record",  # the instances that joined
           fresh=60),  # chosen: a joining machine sends no change: its calls against a value's age are a person's
    Reader("instance.health", scope=Scope.NEEDED, source="its health check",  # an instance's health, from outside
           fresh=30),  # chosen: a health check sends no change: its calls against a value's age are a person's
    Reader("flow.runs", scope=Scope.NEEDED, source="the run log", local=True,  # a project's open flow runs, named
           fresh=15),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    Reader("flow.steps", scope=Scope.NEEDED, source="the project's flows",  # each flow's step names, by id
           fresh=300),  # chosen: a project's repo sends no change: its calls against a value's age are a person's
    Reader("environment.flows", scope=Scope.NEEDED, source="the project's flows and the run log", local=True,  # Start… on one
           fresh=30),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    Reader("machine.report", scope=Scope.NEEDED, source="each machine's own report",  # silent past `stale`: said so
           fresh=30),  # chosen: a machine sends no change: its calls against a value's age are a person's
    Reader("backlog.counts", scope=Scope.NEEDED, source="the tracker", local=True,  # a project's tasks: open, waiting, blocked
           fresh=60),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    Reader("production", "each product's record and health check",  # every product, at once
           fresh=30),  # chosen: a health check sends no change: its calls against a value's age are a person's
    Reader("frame", "the repos and the run log", local=True,  # the sidebar and top bar
           fresh=15),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    INBOX,
    replace(INBOX, kind="run.waits"),  # who waits on what, for every face's mark of a run (ops.waits): the inbox's read
    replace(INBOX, kind="run.wait", scope=Scope.NEEDED),  # what one run waits on, with the facts its lateness is said
    # from (ops.run_wait: since when, the gap it is judged by, how often reminded), never late itself: the same read
    Reader("answered", scope=Scope.OPTIONAL, source="the action log", local=True,  # decisions answered, by days back
           fresh=15),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    Reader("overview.runs", "the run log", local=True,  # the Overview's run trend
           clock=frozenset({"counted.open", "counted.at"}),  # each open step's time as of the read, and that moment
           # (overview.Counted.open, .at)
           fresh=15),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    Reader("fleet", "the machine registry", local=True,  # every machine and its roles
           fresh=15),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    Reader("overview.plan", "the deploy record", local=True,  # its deploy plan
           fresh=15),  # chosen: notices bring a read forward: how late a change none told may show is a person's
    Reader("frame.health", "the engine",  # its health, on every page: not `local`, since a change would make every
           fresh=30),  # chosen: the engine sends no change: its calls against a value's age are a person's
    # next page wait for the engine to answer
)}


READING_CLOCK = frozenset({"reading.read_at", "reading.age_seconds"})  # a nested reading's own clock where a face
# writes it (`api.encode`: `{"value", "reading": reading_meta}`), matched by where it sits, never by the name alone (a
# feed's own `read_at` is what a person reads): it moves at every read whatever the value, so the live hub's change test
# leaves it out (engine/live.py); its staleness stays, since a page says "Stale" and turning so is a change a person sees


@dataclass(frozen=True)
class Reading(Generic[T]):
    """One kept read: the last good value and when it was read, why the latest try failed ("" if it didn't), and the
    reader it belongs to (None for a value made without one, as in tests)."""

    value: T | None = None
    read_at: float | None = None
    error: str = ""
    tried_at: float = 0.0
    reader: Reader | None = None
    rereading: bool = False  # what a face was given while a read of it runs behind the page: its end is pushed
    wire: str = ""  # "kind" or "kind:scope": the live key a page part subscribes to
    version: str = field(default="", compare=False)  # the live hub's version of it as kept ("" never answered): a page
    # part draws it beside its key, so the tab's stream owes it nothing it already shows

    def age(self, now: float | None = None) -> float | None:
        return None if self.read_at is None else (time.time() if now is None else now) - self.read_at

    def stale(self, now: float | None = None) -> bool:
        """Older than its reader allows: a page says so rather than show it as current."""
        age = self.age(now)
        return age is not None and self.reader is not None and age > self.reader.stale

    def stale_at(self) -> float | None:
        """When this value turns stale with no new answer: what `stale(now)` compares, as a time."""
        return None if self.read_at is None or self.reader is None else self.read_at + self.reader.stale

    @property
    def source(self) -> str:
        return self.reader.source if self.reader else ""

    @property
    def under_way(self) -> bool:
        """Its first read is under way: nothing has come back and no try has failed. The one owner of "being read"
        as against "couldn't be read"."""
        return self.read_at is None and not self.error


@dataclass(frozen=True)
class Stamped(Generic[T]):
    """What a fetch returns when its source keeps its own time: a store fed elsewhere (a feed's projection) knows
    when it was last read from upstream, and why its last try failed; the reading takes those, not "now"."""

    value: T
    read_at: float
    error: str = ""


def _reason(e: Exception) -> str:
    return (str(e) or type(e).__name__)[:300]


class Unanswered(Exception):
    """Raised by a fetch that has no answer yet (a value that says "being read"): nothing is kept, and what was kept
    stays, so the next look asks again."""


Fetch = Callable[[str | None], Any]  # a kind's one way to read a key: its wire scope (None for none) to the value
Key = str | None  # a kept key is its wire scope (`scope`)


class Kept(Generic[T]):
    """Reads of one reader by key (its wire scope), shared by request threads; at most one read of a key runs at a
    time. Each read kept is told to `kept(kind, reading)`: the live hub's producer, so its end is a push."""

    def __init__(self, reader: Reader, background: bool = True, heavy: AbstractContextManager[Any] | None = None,
                 kept: Callable[[str, "Reading[Any]"], None] = lambda kind, reading: None,
                 version: Callable[["Reading[Any]"], str] = lambda reading: "") -> None:
        self.reader, self.background, self._kept, self._version = reader, background, kept, version
        self.declared, self.fresh = reader, reader.fresh
        self._heavy = heavy if reader.heavy else None  # slots shared by every heavy reader (Readings makes them)
        self._fetch: Fetch | None = None  # declared once by the house that reads it (Readings.declare)
        self._exists: Callable[[str], bool] | None = None  # which scopes exist now, declared with the fetch
        self._lock = threading.Lock()  # guards the dicts
        self._settled = threading.Condition(self._lock)  # a refresh ended: pages waiting on it look again
        self._reads: dict[Key, Reading[T]] = {}
        self._key_locks: dict[Key, threading.Lock] = {}
        self._refreshing: set[Key] = set()
        self._threads: list[threading.Thread] = []  # the reads it started behind the pages: `close` joins them
        self._closed = False  # `shut`: no read starts from then on, so `close` waits for every read there will be
        self._expired: set[Key] = set()  # changed since it was read: the next look reads it again (a local one waits for it)
        self._dirty: set[Key] = set()  # changed while its read ran: that read may be from before, so it reads again

    @property
    def declared_fetch(self) -> bool:
        return self._fetch is not None

    def declare(self, fetch: Fetch, exists: Callable[[str], bool] | None = None) -> None:
        """How a key is read, and, for a reader that takes a scope, which scopes exist now (`exists`): a served
        project, a configured repo, a number of days. A reader that takes a scope and says none is refused here."""
        if self.reader.scope != Scope.NONE and exists is None:
            raise ValueError(f"{self.reader.kind} takes a scope: its fetch says which exist (exists=)")
        self._fetch, self._exists = fetch, exists

    def accepts(self, scope: str) -> bool:
        """Whether `scope` exists now, by the rule declared with the fetch; none declared: none does."""
        exists = self._exists
        return exists is not None and exists(scope)

    def fetch_of(self, key: Key) -> Callable[[], T | Stamped[T]]:
        """The declared fetch for `key`; UnknownRead when the kind has none."""
        fetch = self._fetch
        if fetch is None:
            raise UnknownRead(f"no fetch is declared for {self.reader.kind}")
        return lambda: fetch(key)

    def wire(self, key: Key) -> str:
        return str(ReadKey(self.reader.kind, key or ""))

    def _none(self, key: Key) -> Reading[T]:
        """What is kept for a key never read: nothing, under its wire key (a page part names it while it is read)."""
        return Reading(reader=self.reader, wire=self.wire(key))

    def _key_lock(self, key: Key) -> threading.Lock:
        with self._lock:
            return self._key_locks.setdefault(key, threading.Lock())

    def _read(self, key: Key, fetch: Callable[[], T | Stamped[T]]) -> Reading[T]:
        now = time.time()
        with self._lock:
            have = self._reads.get(key, self._none(key))
        wire = self.wire(key)
        try:
            value = fetch()
            got: Reading[T] = (Reading(value.value, value.read_at, value.error, now, self.reader, wire=wire)
                               if isinstance(value, Stamped) else
                               Reading(value, time.time(), "", now, self.reader, wire=wire))
        except Unanswered:
            return have
        except Exception as e:  # noqa: BLE001 — a read that fails keeps the last good value, with why
            got = Reading(have.value, have.read_at, _reason(e), now, self.reader, wire=wire)
        got = replace(got, version=self._version(got))
        with self._lock:
            self._reads[key] = got
        self._kept(self.reader.kind, got)  # the hub is told a read of this key is kept: a change or its end is a push
        return got

    def _refresh(self, key: Key, fetch: Callable[[], T | Stamped[T]]) -> None:
        """Read `key`, and again while a change came in during the read: what a read that began before a change
        returns may be from before it, and must not be kept as the answer to it. Pages waiting on it are told once
        the last read is kept."""
        slot: AbstractContextManager[Any] = self._heavy if self._heavy is not None else nullcontext()
        done = False
        try:
            while not done:
                with slot, self._key_lock(key):
                    self._read(key, fetch)
                with self._settled:
                    done = key not in self._dirty
                    self._dirty.discard(key)
                    if done:  # this read began after every change to the key: it answers a person's too
                        self._refreshing.discard(key)
                        self._expired.discard(key)
                        self._settled.notify_all()
        finally:
            if not done:
                with self._settled:
                    self._refreshing.discard(key)
                    self._dirty.discard(key)
                    self._settled.notify_all()

    def under_way(self) -> bool:
        """A read of some key is running."""
        with self._lock:
            return bool(self._refreshing)

    def _wait(self, key: Key, seconds: float | None) -> None:
        """Wait for the refresh of `key` that is under way: to its end, or at most `seconds` (a test's bound)."""
        with self._settled:
            self._settled.wait_for(lambda: key not in self._refreshing, seconds)

    def drawn(self, reading: Reading[T]) -> Reading[T]:
        """`reading` as a page draws it now: kept while current, its version is the one stamped when kept; once stale
        (a page says "Stale"), the version of the stale answer, so the page is owed the fresh answer its stale value
        starts (a different version), never only its new times."""
        return replace(reading, version=self._version(reading)) if reading.stale() else reading

    def get(self, key: Key, fetch: Callable[[], T | Stamped[T]], until_read: bool = False) -> Reading[T]:
        """What is kept for `key`, as a page draws it (`drawn`): `_get`."""
        return self.drawn(self._get(key, fetch, until_read))

    def _get(self, key: Key, fetch: Callable[[], T | Stamped[T]], until_read: bool = False) -> Reading[T]:
        """What is kept for `key`. Current or merely old: at once (an old one starts a refresh behind the page). Nothing
        kept: the read is started behind the page, which gets what is kept (none: being read) and is pushed its end.
        Changed by a person since (`expire`): the page waits for the read to end, so they see what they did.
        `until_read`: a cold key is waited for too, to its read's end (a part of every page that no live region keeps
        current: the frame). A key whose last try failed is not tried again before `fresh` is over, unless a person
        asked (`again`)."""
        with self._lock:
            have = self._reads.get(key, self._none(key))
            expired = key in self._expired
            self._expired.discard(key)
        now = time.time()
        if have.read_at is not None and not expired:
            if now - have.tried_at >= self.fresh:
                self.refresh(key, fetch)
                if not self.background:
                    return self.peek(key)
                return replace(have, rereading=True)
            return have
        if not expired and have.error and now - have.tried_at < self.fresh:
            return have
        self.refresh(key, fetch)
        if not self.background:
            return self.peek(key)
        if expired or until_read:  # a person changed it, or nothing keeps it current after: read to its end
            self._wait(key, None)
            return self.peek(key)
        return replace(self.peek(key), rereading=True)

    def ask(self, key: Key, fetch: Callable[[], T | Stamped[T]]) -> Reading[T]:
        """What is kept for `key`, at once, as a page draws it (`drawn`): `_ask`."""
        return self.drawn(self._ask(key, fetch))

    def _ask(self, key: Key, fetch: Callable[[], T | Stamped[T]]) -> Reading[T]:
        """What is kept for `key`, at once: an old value starts a refresh (as `get`), and a key with no value starts its
        read behind the page, which shows it as being read, or why the last try failed (a page of many slow reads, like
        the Overview, never waits for the slowest). Only a key expired by a change, whether its last try failed or not,
        is read again first: a person sees what they just did."""
        with self._lock:
            have = self._reads.get(key, self._none(key))
            changed = key in self._expired  # only a key tried before is ever expired
        if have.read_at is not None or changed:
            return self.get(key, fetch)
        if not have.error or time.time() - have.tried_at >= self.fresh:
            self.refresh(key, fetch)
        return self.peek(key)

    def refresh(self, key: Key, fetch: Callable[[], T | Stamped[T]]) -> None:
        """Read `key` again behind the pages (inline when `background` is off, as in tests); one at a time. Once shut
        (`shut`), nothing is read: a page asking meanwhile gets what is kept, or the reading of a key never read."""
        thread: threading.Thread | None = None
        with self._lock:
            if self._closed or key in self._refreshing:
                return
            self._refreshing.add(key)
            if self.background:  # kept with its key marked, started after: `close` waits for the mark to go
                thread = threading.Thread(target=self._refresh, args=(key, fetch), name="desk-refresh", daemon=True)
                self._threads = [t for t in self._threads if t.ident is None or t.is_alive()] + [thread]
        if thread is None:
            self._refresh(key, fetch)
        else:
            thread.start()

    def start(self, keys: Iterable[Key]) -> None:
        """Read each of `keys` behind the pages now, where the kind declares how it is read; a key whose read is
        under way is left to it (`refresh`). Nothing where reads run inline (`background` off): there is no page to
        get ahead of."""
        if not self.background or self._fetch is None:
            return
        for key in keys:
            self.refresh(key, self.fetch_of(key))

    def shut(self) -> int:
        """Start no read from now on (`refresh`): closed is a state, so a page request still running after the close
        starts none. How many reads are under way, which `close` waits for."""
        with self._lock:
            self._closed = True
            return len(self._refreshing)

    def close(self) -> None:
        """Shut (`shut`), then return once every read it started behind the pages has ended, its thread joined. Only a
        read's own thread unmarks its key, so once none is marked every thread kept has started."""
        self.shut()
        while True:
            with self._settled:
                self._settled.wait_for(lambda: not self._refreshing)
                threads, self._threads = self._threads, []
            if not threads:
                return
            for thread in threads:
                thread.join()

    def behind(self, key: Key) -> bool:
        """Expired, never read, or tried `fresh` ago or more (a failed try too: it is not tried again before `fresh`
        is over, as `get` says): what a look would read again."""
        with self._lock:
            have = self._reads.get(key)
            expired = key in self._expired
        return expired or have is None or time.time() - have.tried_at >= self.fresh

    def produce(self, key: Key, again: bool = True) -> None:
        """What the hub's producer calls. `again` (a probe's tick, a change): read it again now; a read under way reads
        once more after. Not (its first viewer): a kept value that is not `behind` is told to the hub as it is, else it
        is read behind the page. The expired mark stays until the read is kept, so a page loaded meanwhile waits for
        that read (`get`). UnknownRead when the kind has no declared fetch."""
        fetch = self.fetch_of(key)
        if not again and not self.behind(key):
            self._kept(self.reader.kind, self.peek(key))
            return
        with self._lock:
            if key in self._refreshing:
                if again:
                    self._dirty.add(key)
                return
        self.refresh(key, fetch)

    def reread(self, key: Key, fetch: Callable[[], T | Stamped[T]]) -> Reading[T]:
        """Read `key` now and keep it, waiting for it (after a change: the next page shows what it did)."""
        with self._key_lock(key):
            return self._read(key, fetch)

    def peek(self, key: Key) -> Reading[T]:
        with self._lock:
            return self._reads.get(key, self._none(key))

    def keys(self) -> list[Key]:
        with self._lock:
            return list(self._reads)

    def expire(self, wait: bool = True, of: Callable[[Key], bool] = lambda key: True) -> list[Key]:
        """Changed (the keys `of` picks; every key by default): `wait`, the next look reads again and waits `first`
        for it (a person sees what they did); not, the reads count as old, and the next look refreshes them behind the
        page. A read under way reads again once it ends, either way. The keys it picked, kept or being read."""
        with self._lock:
            reading = [k for k in self._refreshing if of(k)]
            kept = [k for k in self._reads if of(k)]
            self._dirty.update(reading)
            if wait:
                self._expired.update(kept)
            else:
                self._reads = {k: replace(r, tried_at=0.0) if of(k) else r for k, r in self._reads.items()}
            return list(dict.fromkeys([*kept, *reading]))

    def again(self) -> int:
        """A person asked to try again: each key whose last try failed is read before it is next shown. How many."""
        with self._lock:
            failed = {k for k, r in self._reads.items() if r.error}
            self._expired.update(failed)
            return len(failed)

    def tune(self, fresh: float, bound: float) -> None:
        """Read again behind the pages after `fresh` seconds (the engine's setting for this reader, or its own), and
        called stale `bound` seconds after that (the liveness bound)."""
        self.reader, self.fresh = replace(self.declared, fresh=fresh, bound=bound), fresh

    def forget(self, key: Key) -> None:
        with self._lock:
            self._reads.pop(key, None)


# what Readings.overview answers for each reader, each key with its sentence (the API's `readings` read's answer)
OVERVIEW_KEYS: tuple[tuple[str, str], ...] = (
    ("kind", "the reading, e.g. github.ci"), ("source", "where it is read from"),
    ("fresh_seconds", "seconds it is kept before it is read again, as set"),
    ("declared_fresh_seconds", "the seconds its source declares"),
    ("stale_seconds", "past this age it is shown as stale"), ("local", "whether it is read on this machine"),
    ("kept", "how many keys it holds"), ("failed", "how many of them failed their last read"))


class Readings:
    """Every reader's kept reads, by kind: what the Desk's request threads share. `kept(kind, reading)` hears each read
    kept and `on_change(kind, scope)` what a change expired: the live hub's producer and its `changed`, given as
    callables so this imports no hub; `version(reading)` is the hub's version of a reading, stamped on it as kept. `scope` is one key it expired (its wire scope, "" for a kind read once), or None
    when it expired every key of the kind; a kind with no key kept or being read is not told."""

    def __init__(self, background: bool = True, readers: dict[str, Reader] | None = None,
                 kept: Callable[[str, Reading[Any]], None] = lambda kind, reading: None,
                 on_change: Callable[[str, str | None], None] = lambda kind, subject: None,
                 version: Callable[[Reading[Any]], str] = lambda reading: "") -> None:
        heavy = atonce.slots(atonce.machine().local)  # the heavy readers' reads of every transcript at once
        self._kept: dict[str, Kept[Any]] = {k: Kept(r, background, heavy, kept, version)
                                            for k, r in (readers or READERS).items()}
        self._on_change = on_change
        self._until_read = False

    def answering(self) -> "Readings":
        """The same kept reads, for a face that ends with its answer (an API call): a key with no value is read to the
        end of its read, never shown as being read."""
        view = copy.copy(self)
        view._until_read = True
        return view

    def declare(self, kind: str, fetch: Fetch, exists: Callable[[str], bool] | None = None) -> None:
        """How `kind` is read, once, and which of its scopes exist now (`Kept.declare`): the Desk declares every kind
        it shows when it starts (its fetches read its settings as loaded at the call), and pages, the API and the live
        producer all read through it; the live hub refuses a scope that does not exist before it subscribes."""
        self._kept[kind].declare(fetch, exists)

    def changed(self, wait: bool = True) -> None:
        """A change was made: what is read from the factory's own record is read again. `wait`: before it is next
        shown (a person's own change); not: behind the next look (a flow's step, an agent's call). Each kind expired
        is told to `on_change`, so the pages that show it are pushed its new version. A person's change starts the
        read of every key it expired at once (`Kept.start`), while they are sent on: the next page waits for the
        slowest read it shows, not for each in turn."""
        for kind, kept in self._kept.items():
            if kept.reader.local and (keys := kept.expire(wait)):
                self._on_change(kind, None)
                if wait:
                    kept.start(keys)

    def again(self, kind: str = "") -> int:
        """A person asked to try again (the reading-again action): every failed read of `kind`, or of every kind, is
        read before it is next shown. How many."""
        return sum(kept.again() for k, kept in self._kept.items() if not kind or k == kind)

    def tune(self, table: Mapping[str, Mapping[str, int]], bound: float | None = None) -> None:
        """How fresh each reading is kept: engine.toml's `[readings."<kind>"] fresh_seconds`, else the reader's own;
        and the liveness bound past that a reading is stale (engine.toml's `heartbeat_timeout_seconds`), else the
        reader's own."""
        for kind, kept in self._kept.items():
            fresh = (table.get(kind) or {}).get("fresh_seconds", kept.declared.fresh)
            limit = kept.declared.bound if bound is None else bound
            if (fresh, limit) != (kept.reader.fresh, kept.reader.bound):  # changed since it was last tuned
                kept.tune(fresh, limit)

    def overview(self) -> list[dict[str, Any]]:
        """Each reader as it is in force: where it reads, how fresh it is kept (and its own), past what age it is
        stale, and its keys kept now and how many of them failed (what the System page and the readings read show)."""
        out = []
        for kind, kept in self._kept.items():
            reads = [kept.peek(k) for k in kept.keys()]
            r = kept.reader
            out.append({"kind": kind, "source": r.source, "fresh_seconds": kept.fresh,
                        "declared_fresh_seconds": kept.declared.fresh, "stale_seconds": r.stale, "local": r.local,
                        "kept": len(reads), "failed": sum(1 for x in reads if x.error)})
        return out

    def stale(self, kind: str = "", subject: str = "", wait: bool = True) -> None:
        """An event said these changed: each key of `kind` whose subject is `subject` (the key itself, or a compound
        key's first part) is read again before it is next used. No subject: every key of the kind; no kind: every key
        kept (a full read). `wait` as `changed` says (a notice from another process: not). `on_change` is told each
        key a subject picked, by its exact scope (the hub matches scopes exactly; the subject rule is this one's), or
        the kind once when there is no subject."""
        def of(key: Key) -> bool:
            return not subject or key == subject or key_subject(key) == subject
        for name, kept in self._kept.items():
            if kind and name != kind:
                continue
            picked = kept.expire(wait, of)
            if not subject and picked:
                self._on_change(name, None)
            elif subject:
                for key in picked:
                    self._on_change(name, key or "")

    def close(self, waiting: Callable[[int], None] = lambda reads: None) -> None:
        """Shut every reader, so no read starts after this, then return once every read behind the pages has ended
        (`Kept.close`): what the Desk waits for as it closes. `waiting(reads)` is told first how many are still under
        way, when any is (the Desk says it, so a stop that waits is not taken for a hang)."""
        if reads := sum(kept.shut() for kept in self._kept.values()):
            waiting(reads)
        for kept in self._kept.values():
            kept.close()

    def of(self, kind: str) -> Kept[Any]:
        return self._kept[kind]

    def read(self, kind: str, key: Key = None, fetch: Callable[[], Any] | None = None) -> Reading[Any]:
        """What is kept for `key`, read through the kind's declared fetch (`Kept.get`); a house whose read needs its own
        context (production's, in the feed's activity) passes `fetch`. UnknownRead for a kind with neither."""
        kept: Kept[Any] = self._kept[kind]
        return kept.get(key, fetch or kept.fetch_of(key), until_read=self._until_read)

    def ask(self, kind: str, key: Key = None, fetch: Callable[[], Any] | None = None) -> Reading[Any]:
        """What is kept for `key`, at once (`Kept.ask`), through the declared fetch or the one given."""
        kept: Kept[Any] = self._kept[kind]
        if self._until_read:
            return kept.get(key, fetch or kept.fetch_of(key), until_read=True)
        return kept.ask(key, fetch or kept.fetch_of(key))
