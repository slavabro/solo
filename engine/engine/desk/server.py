"""The Solo Desk's server (docs/designs/desk.md, "The desk itself" and "Safety").

A standard-library `ThreadingHTTPServer` on engine.toml's `listen` (127.0.0.1 by default) that renders each page on the server from fresh reads. The
Temporal client lives on one asyncio loop in a background thread, and only Temporal calls run there; request threads
hand it coroutines with `run_coroutine_threadsafe`. Pages are GETs; a change is a form POSTed to `/act/<action>` and
made through `engine.ops` (as the CLI makes it, logged with who = desk), then redirected to a page that reads the
result back from the engine (post-redirect-get). Changes that spend money or deploy (and removing a repo) open a
server-rendered confirm page first (`/confirm`), so no script is needed.

Every request, reads included, passes these checks before anything is read:

- **Host** is `localhost:<port>`, `127.0.0.1:<port>` or `public_url`'s host (defeats DNS rebinding); pages served over
  https (public_url) set a Secure cookie and take changes only from that Origin.
- **Token**: the first visit carries `?token=` (the link `factory engine desk` prints); it is traded for an
  HttpOnly, SameSite=Strict cookie and a redirect to the URL without it. The cookie holds a value derived from the
  token, never the token: cookies are not scoped by port, so every other app on localhost receives it.
- **A POST** also needs an `Origin` equal to `http://<its Host>` (a missing one is refused: SameSite treats every
  localhost port as the same site) and the form token (`form_token`, derived from the token, compared in constant
  time).
- Responses carry CSP `default-src 'self'` and no CORS headers; a run's log is found from its run in the run log,
  never from a path the client gives.

Every response carries `X-Factory-Desk`, so `factory engine status` can tell the desk from another program on its
port (`probe`).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import hmac
import logging
import http.client
import re
import sqlite3
import sys
import threading
import time
from collections.abc import Callable, Coroutine, Hashable, Iterator
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field, replace
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Literal, TypeVar, cast
from urllib.parse import unquote, parse_qs, parse_qsl, urlencode, urlsplit

from temporalio.client import Client
from temporalio.service import RPCError

from factory_runtime.live.bindings import sse
from factory_runtime.live.bindings.threaded import SystemClock, ThreadTicker
from factory_runtime.live.core.model import UnknownRead
from factory_runtime.temporal import get_client
from engine import (actions, api, attachments, backlog, hooks, live as live_mod, ops, production, registry, reports,
                    schedules, tokens)
from engine import health as engine_health
from engine import settings as settings_mod
from engine.activities import flows as flow_acts
from engine.desk import act_pages, assets, backlog_pages, ci_pages, flows_pages, inbox_pages, overview, pages, repos
from engine.factory import atonce
from engine.desk import line_pages, review_pages, settings_pages, user_pages
from engine.factory import board as factory_board
from engine.factory import brief as factory_brief
from engine.factory import report_page as factory_report_page
from engine.factory import targets as factory_targets
from engine.readings import (Kept, Reading, Readings, Stamped, Unanswered, days_of, is_days, parts, scope,
                             key_subject)
from engine.factory import agent as factory_agent
from engine.factory import flow as factory_flow
from engine.factory import servicelog as factory_servicelog
from engine.factory import usage as factory_usage
from engine.factory import install, keptpage, outputs, runlog, runner, stores, ui, ui_list
from engine.models import FlowRef
from engine.settings import EngineSettings
from engine.support import service as support_service

LOG = logging.getLogger("engine.desk")  # its failure lines, at their level (a print is INFO)

T = TypeVar("T")

# The most a request's body may hold before it has shown who sent it: the largest a provider's webhook sends, the one
# body that comes before anything says who sent it. An act that has shown it may carry images (`Desk.body_limit`).
WEBHOOK_BYTES = max(p.payload_bytes for p in hooks.PROVIDERS.values())

# Kept files served as they are (in a sandbox); every other kept file shows as text.
KEPT_TYPES = {**dict.fromkeys(keptpage.PAGES, "text/html; charset=utf-8"), **keptpage.PICTURES, ".pdf": "application/pdf"}
# The sign-in holds while desk.token stays the same (a changed token refuses it): kept as long as a browser keeps any.
# source: draft-ietf-httpbis-rfc6265bis, "The Max-Age Attribute": a user agent caps Max-Age at 400 days
COOKIE_MAX_AGE = 400 * 24 * 3600
MARKER = "X-Factory-Desk"
HEADERS = {
    # img-src: an image a person adds to a form shows as a thumbnail from the file itself (a blob: URL, ui/form.py
    # images_field), before anything is sent
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; "
                                "form-action 'self'"),
    "X-Content-Type-Options": "nosniff",
    # same-origin, not no-referrer: under no-referrer a browser sends `Origin: null` even on a same-origin form POST
    # (Fetch, "serialize a request origin"), and the Origin check would refuse every change. same-origin still sends
    # no Referer (so no ?token=) to another site. The confirm page's form and every other form post from a page the
    # desk served under this policy, so they carry the desk's real Origin; a 303 after a POST becomes a GET, which
    # needs none.
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
    MARKER: "1",
}
# What a file asked for by its content's name is answered with (assets.address): that address never holds anything
# else, so the browser keeps it and asks no more (`immutable`, RFC 8246). `max-age` must be a number: a year is the
# longest a cache is asked to honour (RFC 9111 has no "for ever"); `private`, as the Desk is one signed-in person's.
KEPT_FOR_GOOD = {"Cache-Control": "private, max-age=31536000, immutable"}
SECRET = re.compile(r"(token=)[^&\s'\"]*")
REFUSED = ("This is the Solo Desk. Open it with the link `factory engine desk` prints (`factory engine desk --open` "
           "opens it); the link signs this browser in.\n")


def base_url(settings: EngineSettings) -> str:
    """The Desk's address as people reach it (engine.toml `public_url`, default http://localhost:<port>)."""
    return settings.desk_url + "/"


def signed_url(settings: EngineSettings, token: str) -> str:
    """The link that signs a browser in: what `factory engine desk` prints."""
    return base_url(settings) + "?" + urlencode({"token": token})


def served_hosts(settings: EngineSettings, port: int) -> dict[str, str]:
    """Each Host the Desk answers → the scheme pages are served over to it: the public address, and loopback on the
    port it listens on (a request naming any other host is refused: DNS rebinding)."""
    public = urlsplit(settings.desk_url)
    return {f"localhost:{port}": "http", f"127.0.0.1:{port}": "http", public.netloc: public.scheme}


def on_this_machine(settings: EngineSettings, host: str, port: int) -> bool:
    """The request came from this machine: its Host is loopback and not the public address (a person at another
    machine reaches the Desk by `public_url`), so a terminal opened here is in front of them."""
    public = urlsplit(settings.public_url).netloc if settings.public_url else ""
    return host in (f"localhost:{port}", f"127.0.0.1:{port}") and host != public


def answer_words(given: dict[str, str]) -> dict[str, str]:
    """An answer's words as the service takes them (`note`), refused when they are in the wrong box. The decision
    page sends two: `approve_note` (a note for later steps, with Approve) and `note` (what to change, with the other
    answers); words in the box the answer does not send are never dropped. Revise and Ask for changes need words."""
    given = dict(given)
    outcome = given.get("outcome", "")
    if "approve_note" in given:
        kept, note = given.pop("approve_note").strip(), given.get("note", "").strip()
        if outcome == "approved" and note:
            raise ops.OpError(inbox_pages.CHANGE_WORDS)
        if outcome != "approved" and kept:
            raise ops.OpError(inbox_pages.NOTE_WORDS)
        if outcome == "approved":
            given["note"] = kept
    if outcome in inbox_pages.NEEDS_WORDS and not given.get("note", "").strip():
        raise ops.OpError("say what to change: the step that runs again reads your words")
    return given


def cookie_value(token: str) -> str:
    """What the cookie holds: derived from the token, so an app on another localhost port that receives the cookie
    still can't make the sign-in link."""
    return hmac.new(token.encode(), b"desk-cookie", hashlib.sha256).hexdigest()


def form_token(token: str) -> str:
    """What every form carries: derived from the token and the cookie's value, so only a page the desk served (to a
    browser holding the cookie) has it, and a new token voids old pages' forms."""
    return hmac.new(token.encode(), b"desk-form|" + cookie_value(token).encode(), hashlib.sha256).hexdigest()


def cookie_name(port: int) -> str:
    """The sign-in cookie's name: one per desk port (a browser sends every localhost port's cookies to each)."""
    return f"factory_desk_{port}"


def signed_in(cookie: str | None, port: int, token: str) -> bool:
    """The request carries this desk's sign-in cookie for `token`."""
    sent = cookie_named(cookie, cookie_name(port))
    return sent is not None and hmac.compare_digest(sent.encode(), cookie_value(token).encode())


def cookie_named(header: str | None, name: str) -> str | None:
    """The cookie `name` from a Cookie header, parsed by hand: other localhost apps' cookies (JSON values, spaces,
    stray quotes) must not hide the desk's, as they would from http.cookies."""
    for part in (header or "").split(";"):
        key, sep, value = part.partition("=")
        if sep and key.strip() == name:
            return value.strip()
    return None


DeskState = Literal["up", "not running", "not answering", "port held by something else"]


WILDCARDS = ("0.0.0.0", "::")  # a listen address meaning every interface


def local_host(host: str) -> str:
    """Where a client on this machine reaches a Desk listening on `host`: loopback when it listens on every
    interface, else that host."""
    return "127.0.0.1" if host in WILDCARDS else host


def probe(port: int, timeout: float | None = None, host: str = "127.0.0.1") -> DeskState:
    """Whether the desk answers on `port`: an unauthenticated request it refuses, recognised by its header. Its
    answer is waited for; `timeout` (the engine's liveness bound, heartbeat_timeout_seconds) is how long a Desk that
    listens may go unheard before it is "not answering"."""
    conn = http.client.HTTPConnection(local_host(host), port, timeout=timeout)
    try:
        conn.request("GET", "/", headers={"Host": f"localhost:{port}"})
        resp = conn.getresponse()
        resp.read()
        return "up" if resp.getheader(MARKER) == "1" else "port held by something else"
    except ConnectionRefusedError:
        return "not running"
    except TimeoutError:  # something listens but went unheard for the liveness bound: a desk that is stuck
        return "not answering"
    except (OSError, http.client.HTTPException):
        return "port held by something else"
    finally:
        conn.close()


@dataclass(frozen=True)
class Request:
    method: str
    target: str  # path and query, as sent
    host: str | None
    cookie: str | None
    port: int  # the port the desk listens on
    origin: str | None = None
    body: bytes = b""  # a POST's form, or the API's JSON
    authorization: str | None = None  # the API's bearer token
    idempotency_key: str | None = None  # the API: a retried action answers what it answered
    referer: str | None = None  # the Desk page a change was sent from (sent same-origin only: Referrer-Policy)
    headers: dict[str, str] = field(default_factory=dict)  # every header, names lowercased (a webhook's signature, event)


API_ROOT = "/api/v1"


def came_from(referer: str | None, scheme: str, host: str | None) -> str:
    """The Desk page a change was sent from (path and query), for the way back from a refusal: only the Desk's own
    origin, never a change's own address; the Overview when it can't be told."""
    if not referer:
        return "/"
    parts = urlsplit(referer)
    if f"{parts.scheme}://{parts.netloc}" != f"{scheme}://{host}" or not parts.path.startswith("/") \
            or parts.path.startswith("/act/"):
        return "/"
    return parts.path + (f"?{parts.query}" if parts.query else "")


def counted(settings: EngineSettings, project_id: str, waits: Callable[[], ops.Waits]) -> overview.Tasks | None:
    """A project's board counts (sfactory/board.py) and its tasks' titles, or None when it keeps no tasks in a
    tracker. `waits`: the one kept read of who waits on what, shared by every project's count."""
    if not backlog.has_tracker(settings, project_id):
        return None
    board = backlog.board(settings, project_id, factory_board.Filters(), waits=waits()).board
    return overview.Tasks(dict(board.counts), {c.task.key: c.task.title for c in board.cards})


class EngineDown(Exception):
    """The engine's Temporal server can't be reached, so a change could not be made."""


class BeingRead(Exception):
    """A page's slow read has no value yet and none failed: the page says so, and its end is pushed (`read`: the
    reading being read, which the page's live part names)."""

    def __init__(self, title: str, what: str, back: str = "", read: Reading[Any] | None = None) -> None:
        super().__init__(what)
        self.title, self.what, self.back, self.read = title, what, back, read


def transcripts_read() -> str:
    """What a page whose transcript read is under way says it reads: the usage store, while it is rebuilt once after
    an update (usage.rebuilding), else the transcripts."""
    try:
        rebuilt = factory_usage.rebuilding()
    except Exception:  # noqa: BLE001 — the store can't be opened: the read itself says why when it ends
        rebuilt = False
    return ("the usage store, being rebuilt from the session transcripts (once, after an update)" if rebuilt
            else "the session transcripts")


@dataclass
class Response:
    status: int
    body: str | bytes
    content_type: str = "text/html; charset=utf-8"
    headers: dict[str, str] = field(default_factory=dict)
    stream: Iterator[bytes] | None = None  # an open stream (/live): written chunk by chunk, closed when a write fails


def refused(status: int, text: str) -> Response:
    return Response(status, text, "text/plain; charset=utf-8")


def _short(error: BaseException) -> str:
    text = str(error).strip() or type(error).__name__
    return text.splitlines()[0][:300]


def unreadable(error: BaseException) -> Response:
    """The one answer when engine.toml can't be read, wherever it is read: said, never a dead server."""
    return refused(500, f"Solo Desk: engine.toml could not be read: {_short(error)}\n")


def bearer(settings: EngineSettings, authorization: str | None) -> tokens.Token | None:
    """The API token an Authorization header names, when it is one (tokens.check); None otherwise."""
    auth = (authorization or "").strip()
    return tokens.check(settings, auth[7:].strip()) if auth.lower().startswith("bearer ") else None


def changed_only(fields: dict[str, str]) -> dict[str, str]:
    """An action's form as it is sent on: a box still holding what the page was filled with (`was.<name>`) is left
    out, so a change writes only what you changed and never writes back a value someone else has moved on since. A
    browser sends a textarea's lines with CRLF; they are compared and kept with LF."""
    lf = {k: v.replace("\r\n", "\n") for k, v in fields.items()}
    was = {k.removeprefix("was."): v.replace("\r\n", "\n") for k, v in lf.items() if k.startswith("was.")}
    return {k: v for k, v in lf.items()
            if not k.startswith("was.") and not (k.startswith("in.") and was.get(k[3:]) == v)}


def _schedule_owner(settings: EngineSettings, sid: str) -> str:
    """The project a flow's schedule belongs to, "" when none of the engine's."""
    return next((p for _, p in ops.ci_projects(settings) if sid.startswith(f"schedule/{p}/flow-")), "")


class Desk:
    """The pages and their reads. `handle` is the whole request path: checks first, then the page."""

    def __init__(self, load_settings: Callable[[], EngineSettings] = settings_mod.load,
                 github: repos.GitHub | None = None, background: bool = True) -> None:
        self.load_settings = load_settings
        # every live read, kept and refreshed behind the pages (readings.py); each read kept and each change told to the
        # live hub, which pushes it to the pages that show it (engine/live.py)
        self.readings = Readings(background, kept=lambda kind, reading: self.producer.answer(kind, reading),
                                 on_change=lambda kind, subject: self.hub.changed(kind, subject), version=live_mod.version)
        self.hub, self.producer = live_mod.build(self.readings, runner.liveness_bound, ThreadTicker(), SystemClock())
        self.github = github or repos.GitHub(self.readings, roots=lambda: self.load_settings().repo_paths())
        self.declare_reads()
        self._stop_notices: Callable[[], None] | None = None
        self._flows_lock = threading.Lock()
        self._refused: dict[tuple[str, str, str], str] = {}  # a draft change refused: shown once, in its panel
        self._discussed: dict[str, dict[str, Any]] = {}  # run -> what Discuss answered: its notice, never from a URL
        # what each transcript reading read last (usage.Kept), by its reading and key: its next read costs what changed
        self._kept: dict[tuple[str, Hashable], factory_usage.Kept] = {}
        self._kept_lock = threading.Lock()
        self._closing = threading.Event()
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self.loop.run_forever, name="desk-temporal", daemon=True)
        self._thread.start()

    def declare_reads(self) -> None:
        """How each kind the Desk shows is read, once: pages, the API and the live producer read a key through it, so a
        key no page has drawn since the Desk started (a tab reconnecting after a restart, a CLI watch) is read like any
        other. Each fetch reads the settings as loaded at the call, and a kind read per project or per window says which
        of its scopes exist now (a served project, a number of days), so the live hub refuses any other."""
        now, declare = self.load_settings, self.readings.declare

        def served(key: str) -> bool:
            """A project the engine serves, from the kept frame (`frame`, every page's, which reads each repo once per
            its fresh): a stream's subscribe asks this once per key, and must never read every repo again for each."""
            frame = self.readings.answering().read("frame").value
            return frame is not None and key in frame.projects

        def usage(key: str) -> bool:
            project, days = parts(key, 2)
            return served(project or "") and (days is None or is_days(days))
        declare("engine.state", lambda key: self._live_read(now()))
        declare("flows.catalogue", lambda key: ops.flows_view(now()))
        declare("engine.feeds", lambda key: self._feeds_read(now()))
        declare("flow.usage", lambda key: self._usage_read(now(), key), usage)
        declare("fleet", lambda key: self._fleet_read(now()))
        declare("costs", lambda key: ops.costs_view(now(), days=days_of(key), kept=self.usage_kept("costs", key)),
                is_days)
        declare("ci.snapshot", lambda key: ops.ci_snapshot(now(), key or ""), served)
        declare("ci.tests", lambda key: ops.tests_read(now(), key or ""), served)
        declare("backlog.counts", lambda key: counted(now(), key or "", partial(self.waits_kept, now())), served)
        declare("flow.steps", lambda key: ops.flow_step_names(now(), key or ""), served)
        declare("flow.runs", lambda key: ops.open_flow_runs(now(), key or ""), served)
        declare("production", lambda key: self.production_read(now()))
        declare("inbox", lambda key: self._inbox_read(now()))
        declare("run.waits", lambda key: ops.waits(now()))
        declare("run.wait", lambda key: ops.run_wait(now(), key or ""),
                lambda key: runlog.get(key) is not None)  # a run the run log holds
        declare("answered", lambda key: ops.answered(now(), days=days_of(key)), is_days)
        declare("overview.runs", lambda key: self._runs_read(now().retention_days))
        declare("overview.plan", lambda key: ops.deploy_plan(now()))
        declare("flows.figures", lambda key: self.flows_figures(now(), self.catalogue(now())[0], days_of(key)),
                is_days)
        declare("frame", lambda key: ops.frame_state(now()))
        declare("frame.health", lambda key: self._frame_health(now()))
        declare("run.heard", lambda key: self.on_engine(now(), lambda c: ops.run_heard(c, runlog.get(key or ""))),
                lambda key: runlog.get(key) is not None)  # a run the run log holds

    def _usage_read(self, settings: EngineSettings, key: str | None) -> Any:
        """A project's spend over a window (`flow.usage`, keyed `project|days`)."""
        project, days = parts(key, 2)
        return ops.flow_usage(settings, project or "", days_of(days), self.usage_kept("flow.usage", key))

    def listen(self) -> None:
        """Hear the change notices other processes on this machine send (engine/live.py, `Notices`): each expires
        what it names, behind the next look, and the hub reads again the keys a page views. A notice socket that can't
        be made is said once; the pages still follow their own changes and their probes."""
        def heard(kind: str, subject: str | None) -> None:
            self.readings.stale(kind, subject or "", wait=False)
        try:
            self._stop_notices = live_mod.Notices(self.readings).listen(heard)
        except OSError as e:
            LOG.warning("factory desk: can't hear other processes' changes (%s): a page shows them after the Desk's "
                        "own next change or read", _short(e))

    def close(self) -> None:
        """End every open live stream (each one's thread returns once its view has left the hub; one opened later ends
        at once), shut the reads behind the pages and wait for those under way to end, saying how many when any is (the
        loop still runs for those that need it; none starts after), then stop
        the engine loop and return once its thread has ended (the loop's own stop, waited for), and the threads of its
        default executor too (a name lookup of a connect), as asyncio.run ends its own."""
        self._closing.set()
        self.hub.close()
        self.readings.close(lambda reads: print(
            f"factory desk: stopping; waiting for {pages.plural(reads, 'page read')} still under way", file=sys.stderr))
        if self._stop_notices is not None:
            self._stop_notices()
            self._stop_notices = None
        if self.loop.is_closed():
            return
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join()
        self.loop.run_until_complete(self.loop.shutdown_default_executor())
        self.loop.close()

    # ---- reads on the Temporal loop -----------------------------------------------------------------------------

    def _on_loop(self, settings: EngineSettings, coro: Coroutine[Any, Any, T]) -> T:
        """`coro` on the Temporal loop, to its end, or TimeoutError once it has gone unheard for the engine's liveness
        bound (heartbeat_timeout_seconds), as anything the engine waits on: a server that is up with its worker down
        or stuck keeps the connection alive and never answers an update. A refused connection fails at once, and a
        server gone silent is closed by the client's keep-alive."""
        future: Future[T] = asyncio.run_coroutine_threadsafe(coro, self.loop)
        try:
            return future.result(settings.heartbeat_timeout_seconds)
        except FutureTimeout:
            future.cancel()
            raise TimeoutError(f"the engine went unheard for {settings.heartbeat_timeout_seconds} s"
                               " (heartbeat_timeout_seconds, its liveness bound)") from None

    def on_engine(self, settings: EngineSettings, op: Callable[[Client], Coroutine[Any, Any, T]]) -> T:
        """A read or an action on the Temporal loop, to its end or the liveness bound (`_on_loop`); EngineDown when
        the server can't be reached."""
        async def run() -> T:
            try:
                client = await self._client(settings)
            except Exception as e:  # noqa: BLE001 — down or refusing: the error page says so
                raise EngineDown(f"the engine's Temporal server is not answering ({_short(e)})") from None
            return await op(client)
        return self._on_loop(settings, run())

    def _wait(self, run_id: str) -> Reading[factory_flow.WaitOf | None]:
        """What the run waits on (`run.wait`, read through its declared fetch, so the run part names it and a pause or a
        reminder recorded is pushed): its pause, and the facts its lateness is said from as the page draws. A read that
        failed is forgotten: the page says the rest without it, and the next look asks again."""
        got: Reading[factory_flow.WaitOf | None] = self.readings.read("run.wait", run_id)
        if got.error:
            self.readings.of("run.wait").forget(run_id)
        return got

    def _heard(self, settings: EngineSettings, run: Any) -> Reading[ops.Heard | None] | None:
        """What the run's running activity was last heard doing, kept behind the page (`run.heard`, read through its
        declared fetch, so the run part names it and a new heard record is pushed), as every engine read is; None for
        no run. A read that failed is forgotten: the page says the rest without it, and the next look asks again."""
        if run is None:
            return None
        got: Reading[ops.Heard | None] = self.readings.read("run.heard", run.id)
        if got.error:
            self.readings.of("run.heard").forget(run.id)
        return got

    async def _client(self, settings: EngineSettings) -> Client:
        """The engine's client, its server asked to answer: a refused connection fails at once, and a server gone
        silent is closed by the client's keep-alive (temporalio KeepAliveConfig.default), never by a time of ours."""
        client = await get_client(settings.temporal)
        await client.service_client.check_health()
        return client

    async def _read(self, settings: EngineSettings) -> pages.Live:
        try:
            client = await self._client(settings)
        except Exception as e:  # noqa: BLE001 — down, refusing, or not there yet: the page says so
            return pages.Live(None, _short(e), reachable=False)
        return await engine_health.read(client, settings)  # each read that fails is said, the snapshot stays

    def _live_read(self, settings: EngineSettings) -> Stamped[pages.Live]:
        try:
            live = self._on_loop(settings, self._read(settings))
        except TimeoutError as e:
            live = pages.Live(None, _short(e))
        return Stamped(live, time.time(), live.error if live.snap is None else "")

    def live(self, settings: EngineSettings) -> pages.Live:
        """What the engine is now, kept behind the pages (`engine.state`): a look takes the last answer at once and a
        refresh runs behind it. A down engine is kept too, with why, and asked again at its `fresh` (or Try again): a look
        never waits for a connect that is known to fail. One not read yet is being read behind the page: neither up nor
        down, and its read's end is pushed to the page.
        Every answer carries the reading it came from: its age, and why it failed."""
        got: Reading[pages.Live] = self.readings.read("engine.state")
        if got.value is None and not got.error:
            return pages.Live(None, reading=True, read=got)
        return replace(got.value or pages.Live(None, got.error), read=got)  # the pages say how old it is (pages.as_of)

    def waits_read(self, settings: EngineSettings) -> Reading[ops.Waits]:
        """Who waits on what (ops.waits), read once and kept behind the pages (`run.waits`: the inbox's source and
        freshness), whichever of the projects' counts, the Backlog pages, the run page or the flow page asks first. The
        reading carries its age and why its last try failed: the run, flow and Backlog pages say them once
        (pages.as_of) and draw what is kept; with no answer at all, each run in its own state."""
        kept: Kept[ops.Waits] = self.readings.of("run.waits")
        return kept.get(None, kept.fetch_of(None), until_read=True)

    def waits_kept(self, settings: EngineSettings) -> ops.Waits:
        """Who waits on what, as `waits_read` keeps it, for a count that shows no reading's age (`counted`, which is a
        reading of its own with its age): the last answer, even when its refresh failed since. Raised only when there
        is no answer at all: that count's reading keeps the cause."""
        read = self.waits_read(settings)
        if read.value is None:
            raise ops.OpError(f"Couldn’t read who waits on what: {read.error or 'it is being read'}")
        return read.value

    def catalogue(self, settings: EngineSettings) -> tuple[ops.FlowsView, Reading[ops.FlowsView]]:
        """Every flow, read from each repo at its merged commit, kept behind the pages (`flows.catalogue`): local, so an
        action (a flow edited or published) makes the next look read it again. Read-only for the callers, who share it.
        With the reading, so the pages say how old it is and why a refresh failed (pages.as_of). A read that failed
        with nothing kept raises and is not kept, as `live` does: the next look asks again."""
        got = self.readings.read("flows.catalogue")
        if got.value is None:
            self.readings.of("flows.catalogue").forget(None)
            raise ops.OpError(got.error or "the flows were not read")
        return got.value, got

    def _feeds_read(self, settings: EngineSettings) -> list[Any]:
        return self.on_engine(settings, lambda c: ops.feed_views(c, settings))

    def feeds(self, settings: EngineSettings) -> Reading[list[Any]]:
        """Every running feed, kept behind the pages (`engine.feeds`), as `live` keeps the engine's state: the reading,
        so the page says how old it is. A read that failed is shown and not kept: its value None and its error the
        reason, which the page puts where the feeds would be; the next look asks again."""
        got: Reading[list[Any]] = self.readings.read("engine.feeds")
        if got.error or got.value is None:
            self.readings.of("engine.feeds").forget(None)
            return replace(got, value=None, error=got.error or "the feeds were not read")
        return got

    def repo_reads(self, live: pages.Live) -> tuple[dict[str, repos.RepoGitHub], dict[str, tuple[str, ...] | None]]:
        roots = self.repo_roots(live)
        return self.github.repos(roots), {str(r): repos.factory_pins(r) for r in roots}

    @staticmethod
    def repo_roots(live: pages.Live) -> list[Path]:
        """The checkouts whose GitHub is read: a broken config still has its CI, PRs and pin to show."""
        return ([Path(r.root) for r in live.snap.repos if r.problem is None or r.problem.kind != "checkout"]
                if live.snap else [])

    @staticmethod
    def runs_behind_page(settings: EngineSettings, args: dict[str, str]) -> Response:
        """`/runs?process&figure[&step]` with `project` (a flow page's figure) or `home` (a Flows list row's): the runs
        the figure counts (`ops.runs_behind`); a figure that can't be read is a 404 with why."""
        process, step, project = args.get("process", ""), args.get("step", ""), args.get("project", "")
        home = args.get("home") if "home" in args else None
        try:
            metric, runs, times, step_name = ops.runs_behind(settings, process, args.get("figure", ""), step, project,
                                                             home, days=ui_list.window(args.get("days")))
        except ops.OpError as e:
            return Response(404, pages.error_page(settings, "Runs", str(e), "/runs"))
        every = pages.flow_url(project, process) if project else pages.base_flow_url(process, home or "")
        return Response(200, pages.runs_page(settings, runs, project, behind=(metric, times, step, step_name, every)))

    def flow(self, settings: EngineSettings, project_id: str, process: str, days: int | None = None) -> ops.FlowView:
        """A process as merged, with its draft, and its spend worked out from its kept usage, every run's or over the
        `days` the person picked: one read per project and window, shared by all its flows (only a flow's first page
        waits for its transcripts; a change to the draft never reads them again)."""
        got = self.readings.read("flow.usage", scope(project_id, days))
        if got.value is None:
            if got.error:
                raise ops.OpError(got.error)
            raise BeingRead("Flow", transcripts_read(), pages.flow_url(project_id, process), got)
        view = ops.flow_view(settings, project_id, process, usage=got.value, days=days)
        if not view.trigger_read:
            return view
        # what its reads at the trigger found, counted by the engine (`flow.reads`): a look within its freshness asks
        # nothing again; a read that fails leaves the figure out, and the next look asks again
        kept = self.readings.of("flow.reads")
        key = scope(project_id, process, days)
        reads = kept.get(key, lambda: self.on_engine(
            settings, lambda c: ops.trigger_reads_figure(c, project_id, process, days)))
        if reads.error:
            kept.forget(key)
        return replace(view, trigger_reads=reads.value)

    def flows_figures(self, settings: EngineSettings, catalogue: ops.FlowsView,
                      days: int | None = None) -> ops.FlowsFigures:
        """The catalogue's figures over the window, with what its deciding flows' reads at the trigger found, counted by
        the engine (`ops.flows_with_reads`); the engine not answering leaves the reads out, and the next read asks
        again."""
        figures = ops.flows_figures(settings, catalogue, days=days, kept=self.usage_kept("flows.figures", days))
        if not figures.deciding:
            return figures
        try:
            return self.on_engine(settings, lambda c: ops.flows_with_reads(c, figures))
        except (EngineDown, TimeoutError, RPCError):
            return figures

    def fleet(self, settings: EngineSettings) -> list[Any]:
        """Every machine, kept behind the pages (`fleet`), so a live page's refresh does not read the registry again;
        a change the Desk makes reads it afresh (Readings.changed). OpError says why it couldn't be read."""
        got = self.readings.read("fleet")
        if got.value is None:
            raise ops.OpError(got.error or "the machines were not read")
        return list(got.value.machines)

    @staticmethod
    def _fleet_read(settings: EngineSettings) -> ops.FleetNow:
        """Every machine, and which are silent as of this read (`ops.fleet_now`): silence comes with time alone and
        writes nothing, so the read carries it as a fact, and the hub's re-read at the reader's `fresh` finds it."""
        return ops.fleet_now(settings, time.time())

    def fleet_reading(self) -> Reading[Any]:
        """The machines' kept read itself, for the page part that names it."""
        return self.readings.read("fleet")

    def costs(self, settings: EngineSettings, days: int | None) -> ops.CostsView:
        """Agent spend, every day or the person's window (`days`), kept and read again behind the pages."""
        got = self.readings.read("costs", scope(days))
        if got.value is None:
            if got.error:
                raise ops.OpError(got.error)
            raise BeingRead("Costs", transcripts_read(), "/costs", got)
        return cast(ops.CostsView, got.value)

    def ci(self, settings: EngineSettings, project_id: str) -> Any:
        """A project's CI, kept and read again behind the pages."""
        return self.readings.read("ci.snapshot", project_id)

    def tests(self, settings: EngineSettings, project_id: str) -> Any:
        """A project's full tests (ops.tests_read), kept and read again behind the CI page as its CI is."""
        return self.readings.read("ci.tests", project_id)

    def ci_all(self, settings: EngineSettings) -> list[tuple[str, Any]]:
        """Every project's CI at once, so the page waits for the slowest project, not the sum."""
        names = [name for _, name in ops.ci_projects(settings)]
        return list(zip(names, atonce.run(lambda n: self.ci(settings, n), names, settings.at_once.remote)))

    def report_self(self) -> None:
        """The control plane reports on itself, as every joined machine does (sfactory/agent.py), each liveness beat: the
        Desk's process is its agent, so a machine that runs the Desk needs no other service."""
        def loop() -> None:
            while not self._closing.is_set():
                try:
                    settings = self.load_settings()
                    registry.machines(settings)  # registers itself the first time
                    registry.report(settings, settings.machine, factory_agent.observe())
                except Exception:  # noqa: BLE001 — a failed report shows as silence, never a dead Desk
                    pass
                self._closing.wait(factory_agent.every())
        threading.Thread(target=loop, name="desk-report", daemon=True).start()

    def warm(self) -> None:
        """Every slow read made once, behind the pages, as the desk starts: its first pages don't wait either."""
        try:
            settings = self.load_settings()
        except Exception:  # noqa: BLE001 — a broken engine.toml is the pages' to say
            return
        warm = [("costs", None), ("costs", scope(settings.retention_days)), ("production", None),
                ("engine.state", None), ("inbox", None), ("answered", scope(1)), ("answered", None),
                ("overview.runs", None), ("fleet", None), ("overview.plan", None)]
        for _, name in ops.ci_projects(settings):
            warm += [("ci.snapshot", name), ("backlog.counts", name), ("flow.steps", name)]
        for entry in settings.repos:
            repo = schedules.read_committed(Path(entry))  # a repo that can't be read: its card says why
            if repo.processes:  # one read per project, whatever its number of flows
                warm.append(("flow.usage", scope(repo.project, None)))
        for kind, key in warm:
            kept = self.readings.of(kind)
            kept.refresh(key, kept.fetch_of(key))
        self.readings.ask("flows.figures")  # the catalogue read behind the pages too: the start never waits

    def usage_kept(self, kind: str, key: Hashable) -> factory_usage.Kept:
        """What the reading `kind` read last for `key`, kept beside it: the readings run one read of a key at a time,
        so each is brought up to date by one read at once."""
        with self._kept_lock:
            return self._kept.setdefault((kind, key), factory_usage.Kept())

    def production_read(self, settings: EngineSettings) -> production.Production:
        """Every product's production with each environment's next release decided (delivery.decide), which needs
        its rollout runs from the engine: read behind the pages, never by a request."""
        return production.read(settings, self.readings, lambda project, env: self.on_engine(
            settings, lambda c: production.rollout_run(c, project, env)))

    def _runs_read(self, days: int) -> overview.Window:
        runs = list(runlog.started_since(overview.since_trend(days)))  # runlog is untyped here: its runs, as a list
        endings = runlog.endings_of(runs)
        return overview.Window(runs, endings, overview.counted(runs, time.time()), runlog.measure_of(runs, endings))

    def answered(self, settings: EngineSettings, days: int | None) -> Reading[list[dict[str, Any]]]:
        """Decisions answered, every one or those in the last `days`, kept behind the pages (`answered`): with no value
        yet, a page says they are being read or why they couldn't be, never that nothing was answered."""
        return self.readings.ask("answered", scope(days))

    def overview_reads(self, settings: EngineSettings) -> overview.Reads:
        """Everything the Overview shows, each slow read kept behind the page (readings)."""
        live = self.live(settings)
        github = self.github.repos(self.repo_roots(live))  # not the pins: the Overview doesn't show them
        projects = [r.project for r in live.snap.repos if r.project] if live.snap else []
        runs = self.readings.ask("overview.runs")
        machines = self.readings.ask("fleet")
        plan = self.readings.ask("overview.plan")
        answered = self.answered(settings, 1)
        inbox = self.inbox_reading(settings)
        return overview.Reads(  # the queue not read yet is `inbox`'s to say (overview.waits_unknown), never none
            live=live, github=github, waiting=list(inbox.value[0]) if inbox.value is not None else [], inbox=inbox,
            glance=settings.glance, days=settings.retention_days,
            runs_read=runs, machines_read=machines, plan_read=plan, answered=answered,
            answered_today=overview.answered_today(answered.value or [], settings),
            counted=runs.value.counted if runs.value else None,
            runs=runs.value.runs if runs.value else [], endings=runs.value.endings if runs.value else None,
            measured=runs.value.measured if runs.value else None,
            running={name: self.readings.ask("flow.runs", name)
                     for name in projects},  # each project's open runs, named, as the production console reads them
            steps={name: self.readings.ask("flow.steps", name)
                   for name in projects},  # each flow's step names, read behind the page
            ci={name: self.readings.ask("ci.snapshot", name)
                for name in projects},  # the engine's projects (ops.ci_projects, without reading each repo again)
            costs=self.readings.ask("costs", scope(settings.retention_days)),
            production=self.readings.ask("production"),
            backlog={name: self.readings.ask("backlog.counts", name)
                     for name in projects},
            machines=list(machines.value.machines) if machines.value else [], plan=plan.value, now=time.time())

    def inbox(self, settings: EngineSettings, args: dict[str, str], form: str) -> str:
        open_ = args.get("open", "")
        items, boards, failed = self.inboxed(settings, (lambda i: inbox_pages.key_of(i) == open_) if open_ else None)
        # a kept queue whose refresh failed says so; never read, the page's finding says it can't be read
        notice = pages.notice("unknown", "Couldn’t read", f"what waits for you again: {failed}") if failed and items else ""
        if args.get("done") == "answer":
            still = any(i["run"] == args.get("run") and i["step"] == args.get("step") for i in items)
            notice += pages.answer_notice(args, recorded=not still)
        elif args.get("done") == "act":  # a support case closed from its row
            notice += pages.notice("running", "Started", f"{args.get('what', '')}: {args.get('flow_name', '')} runs now.")
        elif args.get("done") == "discuss":
            with self._flows_lock:
                said = self._discussed.get(args.get("run", ""))
            if said is not None:
                notice += pages.discuss_notice(bool(said.get("opened")), str(said.get("machine", "")),
                                              str(said.get("command", "")))
        chosen = {f: args[f] for f, _ in inbox_pages.FILTERS if args.get(f)}
        detail: dict[str, Any] = {}
        found = next((i for i in items if inbox_pages.key_of(i) == open_), None)
        if found is not None:
            try:
                detail = ops.inbox_detail(settings, found["run"], found["step"])
            except Exception as e:  # noqa: BLE001 — the files can't be read: the decision is still shown and answered
                notice += pages.notice("unknown", "Couldn’t read", f"the run’s files: {_short(e)}")
        titles: dict[tuple[str, str], str] = {}
        for name in {i["project"] for i in items if not i.get("title")}:
            read = self.readings.ask("backlog.counts", name)
            if isinstance(read.value, overview.Tasks):
                titles |= {(name, k): t for k, t in read.value.titles.items()}
        days = ui_list.window(args.get("days"))  # what was answered: every one until the person picks a window
        return inbox_pages.inbox_page(settings, items, self.answered(settings, days), form, notice, chosen,
                                      open_, detail, titles, boards, "" if items else failed, answered_days=days)

    def support(self, settings: EngineSettings, waiting: list[dict[str, Any]]) -> list[support_service.Board]:
        """Every project's support; one that cannot be read says so on the page (service.board)."""
        asks = frozenset(i["run"] for i in waiting)
        return [support_service.board(settings, root, asks) for root in settings.repo_paths()]

    def decide(self, settings: EngineSettings, decision: dict[str, Any], form: str,
               typed: dict[str, str] | None = None, refused: str = "") -> str:
        """A decision's page, with whether it still waits and whether a discussion holds it (the inbox's reader)."""
        run_id, step = decision["run"], decision["step"]
        def asked(i: dict[str, Any]) -> bool:
            return bool(i["run"] == run_id and i["step"] == step)
        item = next((i for i in self.waiting(asked) if asked(i)), None)
        decision = decision | {"case": ops.decision_case(run_id, decision),
                               "discussion": (item or {}).get("discussion", "")}
        return inbox_pages.decide_page(settings, decision, form, item is not None, typed, refused)

    def _inbox_read(self, settings: EngineSettings) -> tuple[list[dict[str, Any]], list[support_service.Board]]:
        items = ops.inbox(settings)
        return items, self.support(settings, items)

    def inbox_reading(self, settings: EngineSettings,
                      want: Callable[[dict[str, Any]], bool] | None = None) -> Reading[Any]:
        """The kept read of what waits for a person and every project's support (`inbox`), as `Reading`: the value is
        (items, boards), the error says why the latest read failed. `want`: the one item a page opened; missing from
        what is kept (asked since the last read), it is read again."""
        read = self.readings.read("inbox")
        if want is not None and read.value is not None and not any(want(i) for i in read.value[0]):
            kept = self.readings.of("inbox")
            read = kept.reread(None, kept.fetch_of(None))
        return read

    def inboxed(self, settings: EngineSettings, want: Callable[[dict[str, Any]], bool] | None = None,
                boards: bool = True) -> tuple[list[dict[str, Any]], list[support_service.Board], str]:
        """What waits for a person and every project's support, kept behind the pages (`inbox_reading`): read-only for
        the callers, who share it; with why the latest read failed ("" when it didn't). Never read: nothing is kept as
        waiting, and with `boards` each project's support is read on its own (a board that can't be read says so)."""
        read = self.inbox_reading(settings, want)
        if read.value is None:
            return [], self.support(settings, []) if boards else [], read.error or "not read"
        return read.value[0], read.value[1], read.error

    def waiting(self, want: Callable[[dict[str, Any]], bool] | None = None) -> list[dict[str, Any]]:
        try:
            return self.inboxed(self.load_settings(), want, boards=False)[0]
        except Exception:  # noqa: BLE001 — the inbox never fails the overview
            return []

    # ---- the request path ---------------------------------------------------------------------------------------

    def body_limit(self, head: Request, settings: EngineSettings) -> int:
        """The most this request's body may hold, told from its head before the body is read: the largest webhook
        (`WEBHOOK_BYTES`), or, for an act that has shown who sent it (a change POSTed to `/act/` on a served host with
        this desk's cookie, or the API's `act` with a token that may make it), the most an act may carry
        (attachments.body_bytes of engine.toml's `image_bytes`: the images and words as a form encodes them)."""
        return max(WEBHOOK_BYTES, attachments.body_bytes(settings.image_bytes)) if self._acts(head, settings) \
            else WEBHOOK_BYTES

    def _acts(self, head: Request, settings: EngineSettings) -> bool:
        """The request is an act that may carry images, from someone `handle` would let make it."""
        if head.method != "POST" or served_hosts(settings, head.port).get(head.host or "") is None:
            return False
        path = urlsplit(head.target).path
        if path.startswith("/act/"):
            token = install.read_desk_token()
            return token is not None and signed_in(head.cookie, head.port, token)
        found = api.match("POST", unquote(path[len(API_ROOT):]) or "/") if path.startswith(API_ROOT + "/") else None
        if found is None or found[0] is not api.ACTIONS["act"]:
            return False
        who, needs = bearer(settings, head.authorization), "read" if found[2] else found[0].scope
        return who is not None and api.allowed(who.scope, needs)  # type: ignore[arg-type]

    def handle(self, req: Request, settings: EngineSettings | None = None) -> Response:
        """The answer to a request; `settings`: engine.toml as the server read it for this request (read here when
        not given)."""
        method, target, host, cookie, port = req.method, req.target, req.host, req.cookie, req.port
        if settings is None:
            try:
                settings = self.load_settings()
            except Exception as e:  # noqa: BLE001 — a broken engine.toml: say so, don't crash
                return unreadable(e)
        # how fresh each reading is kept (engine.toml's, else its own), stale the liveness bound after
        self.readings.tune(settings.readings, settings.heartbeat_timeout_seconds)
        ui.ZONE.set(settings.zone)  # every moment this request's page says, in the engine's zone
        scheme = served_hosts(settings, port).get(host or "")
        if scheme is None:
            return refused(403, "Solo Desk: this host name is not served here; use the link `factory engine "
                                "desk` prints.\n")
        if (path := urlsplit(target).path) == API_ROOT or path.startswith(API_ROOT + "/"):
            return self.api(req, settings)  # its own auth: a bearer token, never the Desk's cookie
        token = install.read_desk_token()  # only read: a request never makes the token
        if token is None:
            return refused(403, "Solo Desk: there is no desk token yet; `factory engine desk` makes one.\n")
        parts = urlsplit(target)
        query = parse_qs(parts.query, keep_blank_values=True)
        name = cookie_name(port)
        if "token" in query:
            if not hmac.compare_digest(query["token"][-1].encode(), token.encode()):
                return refused(403, "Solo Desk: that link's token is not this desk's (desk.token has changed). "
                                    + REFUSED)
            rest = {k: v for k, v in query.items() if k != "token"}
            clean = parts.path + ("?" + urlencode(rest, doseq=True) if rest else "")
            return Response(303, "", headers={
                "Location": clean,
                "Set-Cookie": f"{name}={cookie_value(token)}; HttpOnly; SameSite=Strict; Path=/; "
                              f"Max-Age={COOKIE_MAX_AGE}" + ("; Secure" if scheme == "https" else ""),
            })
        if not signed_in(cookie, port, token):
            return refused(403, REFUSED)
        if method not in ("GET", "POST"):
            return Response(405, "", "text/plain; charset=utf-8", {"Allow": "GET, POST"})
        form: dict[str, str] = {}
        if method == "POST":
            # SameSite treats every localhost port as one site, so a change must also show it comes from the desk's
            # own page: its exact origin (scheme, host and port) and the form token only the desk's pages carry.
            if req.origin is None or req.origin != f"{scheme}://{host}":
                return refused(403, f"Solo Desk: a change is taken only from the desk's own pages (Origin "
                                    f"{scheme}://{host}); this request's Origin is {req.origin or 'missing'}.\n")
            form = {k: v[-1] for k, v in parse_qs(req.body.decode("utf-8", "replace"), keep_blank_values=True).items()}
            if not hmac.compare_digest(form.get("form", "").encode(), form_token(token).encode()):
                return refused(403, "Solo Desk: this form's token is missing or out of date; reload the page and "
                                    "try again.\n")
        if method == "POST":
            return self.post(parts.path, form, settings, came_from(req.referer, scheme, host), on_this_machine(
                settings, host or "", port))
        if parts.path == "/live":  # one stream per tab, for every read its parts name: the person's cookie, as any page
            return self.stream(settings, "desk", query, req.headers.get("last-event-id"))
        args = {k: v[-1] for k, v in query.items()}
        framed = self.framed(settings, form_token(token))
        try:
            return self.page(parts.path, args, framed, form_token(token))
        except BeingRead as reading:  # a slow read's first answer is not in yet: said, and asked again when it is
            return Response(200, pages.reading_page(framed, reading.title, reading.what, reading.back, reading.read))

    def _frame_health(self, settings: EngineSettings) -> tuple[str, str]:
        """The engine's health as the top bar shows it: (key, word). While its first read is under way there is no
        answer to keep: the reading says so (`Unanswered`) and the next look asks again."""
        key, word, _ = pages.health(self.live(settings))
        if key == engine_health.READING.key:
            raise Unanswered
        return key, word

    def framed(self, settings: EngineSettings, form: str = "") -> pages.DeskSettings:
        """The settings with what every page's sidebar and top bar show. A change expires the reading (it is local), so
        an answered decision leaves the count at once. A read that fails keeps the projects last read, so they can still
        be opened, and says the count is not read instead of showing the old one."""
        # no live region keeps the frame current, so a first read of it is waited for (the run log and the repos' files)
        frame = self.readings.of("frame")
        read = frame.get(None, frame.fetch_of(None), until_read=True)
        # never waits: a page that reads the engine itself passes `live`, the others show what was last read
        health = self.readings.ask("frame.health")
        reading = (engine_health.READING.key, engine_health.READING.word)  # neither up nor down: never "degraded"
        shell = read.value or ops.FrameState(read=False)
        if read.error:
            shell = replace(shell, waiting=(), read=False)
        return pages.framed(settings, replace(shell, health=health.value or reading), form)

    def page(self, path: str, args: dict[str, str], settings: pages.DeskSettings, form: str) -> Response:
        done = args.get("done", "")
        tab = next((key for key, _, at in pages.PROJECT_TABS if at == path), "")
        if args.get("project") in settings.shell.broken and tab in ("backlog", "ci", "production"):  # read from its setup
            return Response(200, pages.unreadable_page(settings, args["project"], tab))
        if path in assets.FILES:
            body, kind = assets.FILES[path]
            return Response(200, body, f"{kind}; charset=utf-8", dict(KEPT_FOR_GOOD) if assets.named(path, args) else {})
        if path == "/design":
            return Response(200, pages.design_page(settings, args))
        if path == "/":
            notice = pages.spend_notice(settings) if done == "spend" else ""
            return Response(200, overview.page(settings, self.overview_reads(settings), form, notice))
        if path == pages.INBOX:
            return Response(200, self.inbox(settings, args, form))
        if path == "/projects":
            live = self.live(settings)
            notice = pages.repo_notice(done, args, settings, live) if done in ("add-repo", "remove-repo") else ""
            notice = pages.setup_notice(args) if done == "sdlc-init" else notice
            return Response(200, pages.projects(settings, live, *self.repo_reads(live), form, notice,
                                                only=args.get("project", ""), args=args))
        if path == "/line":
            project = args.get("project", "")
            if project not in {n for _, n in ops.ci_projects(settings)}:
                return Response(404, pages.message_page(settings, "Not found", "That is not one of the engine's repos."))
            since = args.get("since") or line_pages.RULER_WINDOWS[0]
            ctx = api.Ctx(settings, "desk", lambda op: self.on_engine(settings, op))
            reads: dict[str, tuple[Any, str]] = {}
            for name, asked in (("limits", {"project": project}), ("landing", {"project": project}),
                                ("places", {}), ("ruler", {"project": project, "since": since})):
                try:  # the API's reads, as the API and the CLI return them; one that can't be read says why
                    reads[name] = (api.perform(api.READS[name], ctx, asked), "")
                except api.Refused as e:
                    reads[name] = (None, str(e))
            return Response(200, line_pages.line_page(settings, project, since, reads))
        if path == "/settings":
            project = args.get("project", "")
            if project not in {n for _, n in ops.ci_projects(settings)}:
                return Response(404, pages.message_page(settings, "Not found", "That is not one of the engine's repos."))
            project_read: dict[str, Any] | None = None
            history: dict[str, Any] | None = None
            try:
                project_read, error = ops.project_settings(settings, project), ""
            except ops.OpError as e:
                error = str(e)
            try:  # read on its own: a lost config branch is its problem even where the settings refuse to read
                history = ops.config_history(settings, project)  # paged on the page, by the list's own paging
            except ops.OpError as e:
                error = error or str(e)
            report: dict[str, Any] | None = None
            try:  # the `waits` read, as the API gives it: how long runs wait for a person, and whether reminders help
                report, waits_error = ops.wait_report(settings, project), ""
            except (ops.OpError, OSError, sqlite3.Error) as e:
                waits_error = str(e)[:300]
            return Response(200, settings_pages.settings_page(settings, project, project_read, error, form, done,
                                                              args.get("workflow", ""), history, args, report,
                                                              waits_error))
        if path == settings_pages.ENDINGS:
            project = args.get("project", "")
            if project not in {n for _, n in ops.ci_projects(settings)}:
                return Response(404, pages.message_page(settings, "Not found", "That is not one of the engine's repos."))
            ctx = api.Ctx(settings, "desk", lambda op: self.on_engine(settings, op), None, self.readings)
            endings_read: dict[str, Any] | None = None
            try:  # the API's read, as the API and the CLI return it
                endings_read, error = api.perform(api.READS["endings"], ctx, {"project": project}), ""
            except api.Refused as e:
                error = str(e)
            return Response(200, settings_pages.endings_page(settings, project, endings_read, error, form, done,
                                                             args.get("workflow", "")))
        if path == "/review":
            project = args.get("project", "")
            if project not in {n for _, n in ops.ci_projects(settings)}:
                return Response(404, pages.message_page(settings, "Not found", "That is not one of the engine's repos."))
            ctx = api.Ctx(settings, "desk", lambda op: self.on_engine(settings, op), None, self.readings)
            practices_read = lenses_read = None
            try:
                practices_read = api.perform(api.READS["practices"], ctx, {"project": project})
                lenses_read, error = api.perform(api.READS["lenses"], ctx, {"project": project}), ""
            except (ops.OpError, api.Refused) as e:
                error = str(e)
            return Response(200, review_pages.review_page(settings, project, practices_read, lenses_read, error, form,
                                                          done, args.get("workflow", "")))
        if path == "/rules":
            return Response(200, review_pages.rules_page(settings, api.perform(api.READS["rules"], api.Ctx(
                settings, "desk", lambda op: self.on_engine(settings, op), None, self.readings), {})))
        if path in ("/flows", "/flows/one"):
            try:
                catalogue, flows_read = self.catalogue(settings)
            except ops.OpError as e:
                return Response(500, pages.error_page(settings, "Flows", str(e), "/"))
            github = self.github.repos([Path(r) for r in catalogue.roots.values()])
            if path == "/flows":
                # never waits: the first read starts behind the page, an old one refreshes (as the Overview's costs)
                days = ui_list.window(args.get("days"))  # every run until the person picks a window
                figures = self.readings.ask("flows.figures", scope(days))  # through its one declared fetch
                return Response(200, flows_pages.flows_page(settings, catalogue, github, args, form, figures, flows_read))
            entry = next((x for x in catalogue.entries if x.id == args.get("id") and x.home == args.get("home", "")), None)
            if entry is None:
                return Response(404, pages.error_page(settings, "Flow", "no such flow", "/flows"))
            live = self.live(settings)
            scheduled = [f for r in live.snap.repos for f in r.flows] if live.snap else []
            try:
                flow, problem = ops.base_flow_view(settings, catalogue, entry), ""
            except ops.OpError as e:
                flow, problem = None, f"Its steps can't be drawn: {e}"
            return Response(200, flows_pages.flow_entry_page(settings, catalogue, entry, flow, problem, scheduled, github,
                                                             args, form, flows_read))
        if path == "/report":
            try:
                body = reports.page(settings, args.get("project", ""), args.get("subject", ""))
            except ops.OpError as e:
                return Response(404, pages.error_page(settings, "Report", str(e), pages.INBOX))
            # the page sets its own policy: the template's script runs in a locked frame inside it (reports/page.py)
            return Response(200, body, headers={"Content-Security-Policy": factory_report_page.HOST_CSP})
        if path == "/decide":
            run_id, step = args.get("run", ""), args.get("step", "")
            try:
                decision = ops.decision_brief(settings, run_id, step)
            except ops.OpError as e:
                return Response(404, pages.error_page(settings, "Decision", str(e), pages.INBOX))
            return Response(200, self.decide(settings, decision, form))
        if path in ("/templates", "/template"):
            project_id = args.get("project", "")
            try:
                found = ops.templates_view(settings, project_id)
            except ops.OpError as e:
                return Response(404, pages.error_page(settings, "Templates", str(e), "/projects"))
            if path == "/templates":
                note = pages.template_notice(args) if done == "template-override" else ""
                return Response(200, pages.templates_page(settings, project_id, found, form, note))
            t = next((x for x in found if x.name == args.get("name")), None)
            if t is None:
                return Response(404, pages.error_page(settings, "Template", "no such template",
                                                      pages.templates_url(project_id)))
            return Response(200, pages.template_page(settings, project_id, t))
        if path == "/setup":
            project_id = args.get("project", "")
            try:
                skills = ops.flow_skills(settings, project_id)
                scripts = ops.flow_scripts(settings, project_id)
            except ops.OpError as e:
                return Response(404, pages.error_page(settings, "Add a flow", str(e), "/projects"))
            values: dict[str, str] = {k: args[k] for k in ("process", "name", "steps") if k in args}
            return Response(200, pages.setup_page(settings, project_id, skills, scripts, form, values,
                                                  ops.moved(settings, project_id)))
        if path == "/add-step":
            try:
                view = self.flow(settings, args.get("project", ""), args.get("process", ""))
                choices = ops.step_choices(settings, view.project_id, view.process)
            except ops.OpError as e:
                return Response(404, pages.error_page(settings, "Add a step", str(e), "/projects"))
            return Response(200, pages.add_step_page(settings, view, args.get("stage", ""), choices, form))
        if path == "/skill":
            try:
                view = self.flow(settings, args.get("project", ""), args.get("process", ""))
                skill, source, text = ops.skill_text(settings, view.project_id, view.process, args.get("step", ""))
            except ops.OpError as e:
                return Response(404, pages.error_page(settings, "Skill", str(e), "/projects"))
            return Response(200, pages.skill_page(settings, view, args.get("step", ""), skill, source, text))
        if path == "/run":
            try:
                view = self.flow(settings, args.get("project", ""), args.get("process", ""))
            except ops.OpError as e:
                return Response(404, pages.error_page(settings, "Run", str(e), "/projects"))
            waits = self.waits_read(settings)  # who waits on what: the run's state and open step; a failure is said
            run = next((r for r in view.spend.get("runs", []) if r["id"] == args.get("id")), None)
            if run is None:
                return Response(404, pages.error_page(settings, "Run", "no such run of this flow",
                                                      pages.flow_url(view.project_id, view.process)))
            # the events that woke its waits, from its workflows' history (`run.woke`): a failed read leaves them out
            kept, run_id = self.readings.of("run.woke"), str(run["id"])
            woke = kept.get(run_id, lambda: self.on_engine(
                settings, lambda c: ops.run_woke(c, run_id)))
            if woke.error:
                kept.forget(run_id)
            return Response(200, pages.run_page(settings, view, run, ops.run_actions(run["id"], woke.value or []),
                                                waits, ops.run_plan(settings, runlog.get(run["id"])),
                                                ops.run_slept(settings, run["id"]),
                                                self._heard(settings, runlog.get(run["id"])),
                                                runs_now=self.readings.ask("flow.runs", view.project_id),
                                                told=ops.run_told(settings, run_id), wait=self._wait(run_id)))
        if path == "/flow":
            try:
                view = self.flow(settings, args.get("project", ""), args.get("process", ""), ui_list.window(args.get("days")))
            except ops.OpError as e:
                return Response(404, pages.error_page(settings, "Flow", str(e), "/projects"))
            waits = self.waits_read(settings)  # who waits on what: its runs table says it; a failure is said there
            prs = self.github.repo(Path(view.root)).prs
            notice = (pages.flow_notice(args.get("workflow", ""), args.get("step", ""))
                      if done == "flow-change" else pages.untrust_notice(args.get("step", "")) if done == "trust-stop"
                      else "")
            live = self.live(settings)
            scheduled = [fs for r in (live.snap.repos if live.snap else ()) if r.project == view.project_id
                         for fs in r.flows if fs.process == view.process]
            if done == "draft":
                notice = pages.notice("active", "In the draft", "nothing is published until you review it")
            if done in ("pause", "resume"):
                notice = pages.notice("paused" if done == "pause" else "active",
                                      "Paused" if done == "pause" else "Resumed", "the flow's schedule")
            just_added = args.get("step", "") if done == "draft" else ""
            refused = ""
            if done == "refused":
                with self._flows_lock:
                    refused = self._refused.pop((view.project_id, view.process, args.get("step", "")), "")
                if refused and not args.get("step"):
                    notice = pages.notice("failed", "Not added", refused)
            read = self.readings.of("flow.usage").peek(scope(view.project_id, view.days))
            return Response(200, pages.flow_page(settings, view, prs, form, notice, scheduled, just_added,
                                                 (args.get("step", ""), refused) if refused else None, read,
                                                 ops.flow_goals(settings, view), waits=waits))
        if path in ("/production", "/production/project"):
            read = self.readings.read("production")
            if read.value is None:
                return Response(500, pages.error_page(settings, "Production", read.error or "not read"))
            prod = read.value
            try:
                fleet = self.fleet(settings)
            except ops.OpError as e:
                return Response(500, pages.error_page(settings, "Production", str(e)))
            machines = {m.id: m.label for m in fleet}
            if path == "/production":
                return Response(200, pages.production_page(settings, prod, machines, read))
            chosen = next((p for p in prod.products if p.project == args.get("project", "")), None)
            if chosen is None:
                if args.get("project", "") in settings.shell.projects:
                    return Response(200, pages.no_production_page(settings, args["project"]))
                return Response(404, pages.message_page(settings, "Not found", "No such product declares [deploy]."))
            control = next((m.id for m in fleet if m.control_plane), settings.machine)
            said = {"production-deploy": "The rollout started; it goes wave by wave.",
                    "production-approve": "Yes given: the wave's instances are being asked for the release.",
                    "production-rollback": "Asked its deployer to roll back.",
                    "production-pause": "Paused: its deployer starts no rollout until it is resumed.",
                    "production-resume": "Resumed.",
                    "production-retire": "Retired: nothing ships to it again; its history stays.",
                    }.get(args.get("done", ""), "")
            costs = self.readings.ask("costs", scope(settings.retention_days))  # never waits for it
            started = (pages.notice("running", "Started", f"{args.get('what', '')}: {args.get('flow_name', '')} runs "
                                    "now; Running now shows where it is.") if args.get("done") == "act" else "")
            if args.get("done") == "production-settings":  # its settings.change run opens the PR: not Done
                started = pages.change_started(workflow=args.get("workflow", ""))
            return Response(200, pages.product_production_page(
                settings, chosen, machines, control, form, pages.notice("done", "Done", said) if said else started,
                fleet=fleet, spend=costs,
                runs_now=self.readings.ask("flow.runs", chosen.project), read=read, fleet_read=self.fleet_reading()))
        if path == "/fleet":
            done = args.get("done", "")
            said = {"fleet-set": "The machine is changed.", "fleet-remove": "The machine left the fleet; its token "
                    "no longer works."}.get(done, "")
            try:
                every = self.fleet(settings)
            except ops.OpError as e:
                return Response(500, pages.error_page(settings, "Machines", str(e)))
            return Response(200, pages.fleet_page(settings, every, form, time.time(), None,
                                                  pages.notice("done", "Done", said) if said else "",
                                                  self.yours(settings, ("machine",), form, "fleet", done),
                                                  self.fleet_reading()))
        if path == "/costs":
            try:
                days = ui_list.window(args.get("days"))  # every day until the person picks a window
                spend = self.costs(settings, days)
            except BeingRead:
                raise
            except Exception as e:  # noqa: BLE001 — the reason, never a traceback
                return Response(500, pages.error_page(settings, "Costs", _short(e)))
            return Response(200, pages.costs_page(settings, spend, self.readings.of("costs").peek(scope(days)), args,
                                                  self.yours(settings, ("cost", "budgets", "org"), form, "costs",
                                                             args.get("done", ""))))
        if path in ("/ci", "/ci/project", "/ci/pipeline"):
            return self.ci_page(path, args, settings, form)
        if path.startswith("/backlog"):
            return self.backlog_page(path, args, settings, form)
        if path == "/runs":
            project = args.get("project", "")
            if "figure" in args:  # the runs behind one figure: a read, it changes nothing
                return self.runs_behind_page(settings, args)
            return Response(200, pages.runs_page(settings, runlog.recent(project=project), project, args,
                                                 waits=self.waits_read(settings)))
        if path == "/engine":
            live = self.live(settings)
            running = self.feeds(settings)  # its value None: the page says why the feeds couldn't be read
            said = (pages.notice("done", "Changed", "How many run at once is changed: the engine takes it when it next "
                                 "starts its worker and Desk.") if args.get("done") == "at-once" else "")
            return Response(200, pages.engine_page(settings, live, ops.deploy_plan(settings),
                                                   ops.recent_deploys(settings), form, running.value, running,
                                                   readers=self.readings.overview(), changeable=api.ENGINE_SET,
                                                   notice_html=said, measures=self.hub.measures(), stuck_runs={
                                                       r.id: r for st in live.stuck if st.run
                                                       and (r := runlog.get(st.run)) is not None}))
        if path == "/deploy":
            run = ops.read_deploy(settings, args.get("id", ""))
            if run is None:
                return Response(404, pages.message_page(settings, "Not found", "No such deploy."))
            return Response(200, pages.deploy_page(settings, run))
        if path == "/confirm":
            return self.confirm(args, settings, form)
        if path == "/log":
            return self.log(args.get("run", ""), settings)
        if path == "/kept":
            return self.kept(args, settings)
        if path == "/changed":
            return self.changed(args, settings)
        return Response(404, pages.message_page(settings, "Not found", "The desk has no such page."))

    @staticmethod
    def project_backlog(settings: EngineSettings, project_id: str, waits: ops.Waits) -> backlog_pages.ProjectBacklog:
        try:
            return backlog_pages.ProjectBacklog(project_id, backlog.board_if_any(settings, project_id,
                                                                                 factory_board.Filters(), waits=waits))
        except Exception as err:  # noqa: BLE001 — one project that can't be read shows why; the others still show
            return backlog_pages.ProjectBacklog(project_id, None, str(err) or type(err).__name__)

    def backlogs(self, settings: EngineSettings, names: list[str],
                 waits: Reading[ops.Waits]) -> list[backlog_pages.ProjectBacklog]:
        """Every project's backlog at once, so the page waits for the slowest project, not the sum; who waits on what
        read once for them all (`waits`): what it keeps, or, with no answer at all, each run in its own state (the
        page says how current it is, once)."""
        kept = waits.value or ops.Waits()
        found: list[backlog_pages.ProjectBacklog] = atonce.run(lambda n: self.project_backlog(settings, n, kept),
                                                               names, settings.at_once.remote)
        return found

    def backlog_page(self, path: str, args: dict[str, str], settings: EngineSettings, form: str) -> Response:
        """A project's backlog (board, list, plan, a task's details), its new-task form, its Tasks settings; with no
        project, every project and whether it has a backlog."""
        project_id = args.get("project", "")
        known = [name for _, name in flow_acts.repo_refs(settings)]
        if path == "/backlog" and not project_id:
            every = self.waits_read(settings)  # who waits on what, once for every project; how current, said once
            return Response(200, backlog_pages.backlog_index(settings, self.backlogs(settings, known, every), every))
        if project_id not in known:
            return Response(404, pages.message_page(settings, "Not found", "That is not one of the engine's repos."))
        if path == "/backlog" and not backlog.has_tracker(settings, project_id):
            return Response(200, backlog_pages.no_tracker_page(settings, project_id))
        try:
            if path == "/backlog/settings":
                view = backlog.settings_view(settings, project_id)
                board = None
                if view.settings is not None and not view.problems:  # its actions and bindings: no run is drawn,
                    board = backlog.board(settings, project_id, factory_board.Filters(),  # so who waits is not read
                                          waits=ops.Waits())
                return Response(200, backlog_pages.settings_page(settings, view, board, form, args,
                                                                 ops.moved(settings, project_id)))
            if path == "/backlog/new":
                made = actions.plan(settings, project_id, "task.create", given={
                    k[3:]: v for k, v in args.items() if k.startswith("in.")})
                words = actions.plan(settings, project_id, "task.capture")
                return Response(200, backlog_pages.new_task_page(settings, made, form, words))
            if path == "/backlog":
                filters = factory_board.Filters.parse(backlog_pages.board_query(args))
                runs = factory_board.runs_of(project_id, filters.days, [args["task"]] if args.get("task") else [])
                # read once for the page's three builds: the whole board places a task closed before the window by
                # its open runs, and the card a link opens (`task`) is whole wherever it sits
                read = self.waits_read(settings)  # who waits on what, read once for both builds; how current, said
                waits = read.value or ops.Waits()  # once: with no answer at all, each run in its own state
                shown = backlog.board(settings, project_id, filters, runs, waits=waits)
                whole = backlog.board(settings, project_id, backlog_pages.whole_filters(filters), runs,  # counts
                                      waits=waits).board
                snap = self.live(settings).snap
                dispatch = backlog.dispatch_flow(settings, project_id)
                schedule = next((s for s in (snap.schedules if snap else []) if dispatch and s.project_id == project_id
                                 and s.name.startswith(f"flow-{dispatch}-")), None)
                over = backlog.dispatch_passed_over(project_id, dispatch) if dispatch else {}
                strip_html = backlog_pages.dispatch_strip(backlog.dispatch_queue(settings, project_id, runs), over, schedule,
                                                          snap is not None, settings.unattended, form)
                return Response(200, backlog_pages.backlog_page(settings, shown, project_id, args, form, strip_html,
                                                                whole, waits=read))
        except ops.OpError as e:
            return Response(409, pages.error_page(settings, "Backlog", str(e), backlog_pages.settings_url(project_id)))
        return Response(404, pages.message_page(settings, "Not found", "The desk has no such page."))

    def ci_page(self, path: str, args: dict[str, str], settings: EngineSettings, form: str) -> Response:
        now = time.time()
        if path == "/ci":
            return Response(200, ci_pages.ci_page(settings, self.ci_all(settings), now))
        name = args.get("project", "")
        if name not in {n for _, n in ops.ci_projects(settings)}:
            return Response(404, pages.message_page(settings, "Not found", "That is not one of the engine's repos."))
        if path == "/ci/project":
            read = self.ci(settings, name)
            note = ci_pages.ci_notice(args.get("done", ""), read.value, args.get("workflow", ""))
            return Response(200, ci_pages.ci_project_page(settings, name, read, form, note, now,
                                                          self.tests(settings, name)))
        try:
            ci_settings, view = ops.ci_pipeline(settings, name, args.get("id", ""))
        except ops.OpError as e:
            return Response(404, pages.error_page(settings, "Pipeline", str(e), ci_pages.ci_url(name)))
        return Response(200, ci_pages.ci_pipeline_page(settings, name, ci_settings.gate, view, now))

    # ---- changes ------------------------------------------------------------------------------------------------

    def confirm(self, args: dict[str, str], settings: EngineSettings, form: str) -> Response:
        """The confirm page of a change that spends money, deploys or deletes schedules (nothing changes yet)."""
        action = args.get("action", "")
        if action == "spend-on":
            return Response(200, pages.confirm_spend_on(settings, form))
        if action == "resume":
            sid = args.get("schedule", "")
            owner = _schedule_owner(settings, sid)
            snap = self.live(settings).snap
            if not any(s.schedule_id == sid and s.coalesce for s in (snap.schedules if snap else [])):
                return Response(404, pages.message_page(settings, "Not found", "That schedule needs no confirming."))
            dispatch = backlog.dispatch_flow(settings, owner)
            if not dispatch or not sid.startswith(f"schedule/{owner}/flow-{dispatch}-"):
                return Response(200, pages.confirm_turn_on(settings, owner, sid, form))
            if not backlog.has_tracker(settings, owner):  # nothing it could start: what the Backlog itself says
                return Response(200, backlog_pages.no_tracker_page(settings, owner))
            try:
                queue = backlog.dispatch_queue(settings, owner)
            except ops.OpError as e:
                return Response(409, pages.error_page(settings, "Dispatch", str(e), backlog_pages.settings_url(owner)))
            return Response(200, backlog_pages.confirm_dispatch_on(settings, queue, owner, sid, form))
        if action == "flow-run":
            if "flow" in args:  # the Overview's picker: one value, <project>/<process> (a project id holds a slash)
                args = {**args, "project": args["flow"].rpartition("/")[0], "process": args["flow"].rpartition("/")[2]}
            try:
                view = self.flow(settings, args.get("project", ""), args.get("process", ""))
            except ops.OpError as e:
                return Response(404, pages.error_page(settings, "Run", str(e), "/projects"))
            return Response(200, pages.confirm_flow_run(settings, view.project_id, view.process, form,
                                                        args.get("schedule", "")))
        if action == "flow-stop":
            try:
                said = ops.stop_preview(settings, args.get("run", ""))
            except ops.OpError as e:
                return Response(409, pages.error_page(settings, "Stop", str(e), "/runs"))
            return Response(200, pages.confirm_stop_run(settings, said, form, pages.run_url_of(
                said["project"], said["flow"], said["run"])))
        if action == "flow-pause":  # the refusal when no step runs is the preview's words
            try:
                said = ops.pause_preview(settings, args.get("run", ""))
            except ops.OpError as e:
                return Response(409, pages.error_page(settings, "Pause", str(e), "/runs"))
            run = runlog.get(args.get("run", ""))
            assert run is not None  # the preview found it
            return Response(200, pages.confirm_pause_run(settings, run.id, said, form, pages.run_url_of(
                run.project, run.process, run.id)))
        if action == "flow-unpause":
            run = runlog.get(args.get("run", "")) if 0 < len(args.get("run", "")) <= 200 else None
            if run is None or run.ended:
                return Response(409, pages.error_page(settings, "Unpause", f"run {args.get('run', '')} is not paused",
                                                      "/runs"))
            return Response(200, pages.confirm_unpause_run(settings, run.id, factory_flow.pause_wait(run), form, pages.run_url_of(
                run.project, run.process, run.id)))
        if action == "flow-resume":
            try:
                said = ops.resume_preview(settings, args.get("run", ""))
            except ops.OpError as e:
                return Response(409, pages.error_page(settings, "Resume", str(e), "/runs"))
            return Response(200, pages.confirm_resume_run(settings, said, form, pages.run_url_of(
                said["project"], said["flow"], said["run"])))
        if action == "remove-repo":
            entry = args.get("entry", "")
            if entry not in settings.repos:
                return Response(404, pages.message_page(settings, "Not found", "That is not one of the engine's repos."))
            return Response(200, pages.confirm_remove_repo(settings, self.live(settings), entry, form))
        if action == "template-override":
            return Response(200, pages.confirm_template_override(settings, args.get("project", ""), args.get("name", ""),
                                                                 form))
        if action == "sdlc-init":
            project_id = args.get("project", "")
            values = {k: args.get(k, "").strip() for k in ("process", "name", "steps")}
            try:
                process = ops.preview_flow(settings, project_id, values["process"], values["name"], values["steps"])
            except ops.OpError as e:
                back = "/setup?" + urlencode({"project": project_id, **values})
                return Response(409, pages.error_page(settings, "Add a flow", str(e), back))
            return Response(200, pages.confirm_setup(settings, project_id, values, process, form,
                                                     ops.moved(settings, project_id)))
        if action == "draft-publish":
            try:
                view = self.flow(settings, args.get("project", ""), args.get("process", ""))
                shown = ops.draft_preview(settings, view.project_id, view.process)
            except ops.OpError as e:
                return Response(409, pages.error_page(settings, "Review", str(e), "/projects"))
            fields = {"project": view.project_id, "process": view.process}
            return Response(200, pages.confirm_flow_change(settings, view, "", shown, fields, form, "draft-publish"))
        if action == "flow-change":
            try:
                view = self.flow(settings, args.get("project", ""), args.get("process", ""))
            except ops.OpError as e:
                return Response(404, pages.error_page(settings, "Change", str(e), "/projects"))
            step = args.get("step", "")
            back = pages.flow_url(view.project_id, view.process) + (f"#step-{step}" if step else "")
            try:
                shown = ops.preview_change(settings, view.project_id, view.process, step, args)
            except ops.OpError as e:
                return Response(409, pages.error_page(settings, "Change", str(e), back))
            fields = {k: v for k, v in args.items() if k not in ("action", "form", "confirmed")}
            return Response(200, pages.confirm_flow_change(settings, view, step, shown, fields, form))
        if action == "ci-settings":
            name = args.get("project", "")
            fields = {k: v for k, v in args.items() if k not in ("action", "project", "form", "confirmed")}
            back = ci_pages.ci_url(name) + "#settings"
            try:
                rows, note = ops.ci_settings_preview(settings, name, fields)
            except ops.OpError as e:
                return Response(409, pages.error_page(settings, "CI settings", str(e), back))
            if not rows:
                return Response(200, pages.message_page(settings, "Nothing to change",
                                                        "The form matches the project's [ci]; nothing was saved.", back))
            return Response(200, ci_pages.confirm_ci_settings(settings, name, rows, fields, form, note))
        if action == "ci-use":
            name = args.get("project", "")
            if name not in {n for _, n in ops.ci_projects(settings)}:
                return Response(404, pages.message_page(settings, "Not found", "That is not one of the engine's repos."))
            return Response(200, ci_pages.confirm_ci_use(settings, name, self.readings.of("ci.snapshot").peek(name).value,
                                                         args.get("order", ""), form))
        if action == "act":
            project_id = args.get("project", "")
            back = act_pages.default_back(project_id, args)  # the target's page (sfactory/targets.py), or where from
            try:
                made = actions.plan(settings, project_id, args.get("act", ""), api.subject_of(args),
                                    args.get("flow", ""), {k[3:]: v for k, v in args.items() if k.startswith("in.")})
            except (ops.OpError, api.Refused) as e:
                return Response(409, pages.error_page(settings, "Not possible", str(e), back))
            return Response(200, act_pages.confirm_act(settings, made, form, act_pages.act_back(made, back)))
        if action == "tasks-settings":
            project_id = args.get("project", "")
            fields = {k: v for k, v in args.items() if k not in ("action", "project", "form", "confirmed")}
            try:
                before, after, changes = backlog.settings_preview(settings, project_id, fields)
            except ops.OpError as e:
                return Response(409, pages.error_page(settings, "Tasks settings", str(e),
                                                      backlog_pages.settings_url(project_id)))
            return Response(200, backlog_pages.confirm_settings(settings, project_id, before, after, changes, fields,
                                                                 form, ops.moved(settings, project_id)))
        if action == "practice-set":
            fields = {k: v for k, v in args.items() if k not in ("action", "form", "confirmed")}
            back = review_pages.review_url(fields.get("project", ""))
            try:
                shown = api.perform(api.ACTIONS[action], api.Ctx(settings, "desk",
                                    lambda op: self.on_engine(settings, op), None, self.readings), fields, preview=True)
            except api.Refused as e:
                return Response(409, pages.error_page(settings, "Practice", str(e), back))
            return Response(200, pages.confirm_preview(settings, api.ACTIONS[action].says, action, shown, fields,
                                                       form, back))
        if action == "endings-set":
            fields = {k: v for k, v in args.items() if k not in ("action", "form", "confirmed")}
            back = settings_pages.endings_url(fields.get("project", "")) + "#endings"
            try:
                shown = api.perform(api.ACTIONS[action], api.Ctx(settings, "desk",
                                    lambda op: self.on_engine(settings, op), None, self.readings), fields, preview=True)
            except api.Refused as e:
                return Response(409, pages.error_page(settings, "How it ended", str(e), back))
            return Response(200, pages.confirm_preview(settings, api.ACTIONS[action].says, action, shown, fields,
                                                       form, back))
        if action == "user-set":
            fields = {k: v for k, v in args.items() if k not in ("action", "form", "confirmed")}
            back = "/fleet#yours" if fields.get("page") == "fleet" else "/costs#yours"
            try:
                shown = api.perform(api.ACTIONS[action], api.Ctx(settings, "desk",
                                    lambda op: self.on_engine(settings, op), None, self.readings),
                                    {k: v for k, v in fields.items() if k != "page"}, preview=True)
            except api.Refused as e:
                return Response(409, pages.error_page(settings, "Your settings", str(e), back))
            return Response(200, pages.confirm_preview(settings, api.ACTIONS[action].says, action, shown, fields,
                                                       form, back))
        if action == "at-once-set":
            fields = {k: v for k, v in args.items() if k not in ("action", "form", "confirmed")}
            try:
                shown = api.perform(api.ACTIONS[action], api.Ctx(settings, "desk", lambda op: self.on_engine(settings, op),
                                                                 None, self.readings), fields, preview=True)
            except api.Refused as e:
                if e.code == "nothing":
                    return Response(200, pages.message_page(settings, "Nothing to change",
                                                            "Set a count, or empty one, first.", "/engine#at-once"))
                return Response(e.status, pages.error_page(settings, "How many at once", str(e), "/engine#at-once"))
            return Response(200, pages.confirm_preview(settings, api.ACTIONS[action].says, action, shown, fields, form,
                                                       "/engine#at-once"))
        if action in ("settings-set", "config-revert", "engine-set", "feed-set"):
            fields = {k: v for k, v in args.items() if k not in ("action", "form", "confirmed")}
            back = (settings_pages.settings_url(fields.get("project", "")) if action in ("settings-set", "config-revert")
                    else "/engine")
            try:
                shown = api.perform(api.ACTIONS[action], api.Ctx(settings, "desk",
                                    lambda op: self.on_engine(settings, op), None, self.readings), fields, preview=True)
            except api.Refused as e:
                return Response(409, pages.error_page(settings, "Settings", str(e), back))
            return Response(200, pages.confirm_preview(settings, api.ACTIONS[action].says, action, shown, fields,
                                                       form, back))
        if action == "flow-projects":
            fields = {k: v for k, v in args.items() if k not in ("action", "form", "confirmed")}
            back = act_pages.default_back("", fields)
            try:
                shown = api.perform(api.ACTIONS[action], api.Ctx(settings, "desk",
                                    lambda op: self.on_engine(settings, op), None, self.readings), fields, preview=True)
            except api.Refused as e:
                if e.code == "nothing":  # the picker sent as it was read: said, as an unchanged settings form is
                    return Response(200, pages.message_page(settings, "Nothing to change",
                                                            "Tick, untick or set something first.", back))
                return Response(409, pages.error_page(settings, "Not possible", str(e), back))
            except ops.OpError as e:
                return Response(409, pages.error_page(settings, "Not possible", str(e), back))
            return Response(200, pages.confirm_preview(settings, api.ACTIONS[action].says, action, shown, fields,
                                                       form, back))
        if action.startswith("production-") or action == "deploy-source-set":  # its own preview, first
            prod_action = api.ACTIONS[action]
            fields = {k: v for k, v in args.items() if k not in ("action", "form", "confirmed")}
            back = pages.production_url(fields["project"]) if fields.get("project") else "/production"
            try:
                shown = api.perform(prod_action, api.Ctx(settings, "desk", lambda op: self.on_engine(settings, op),
                                                 None, self.readings), fields, preview=True)
            except api.Refused as e:
                return Response(e.status, pages.error_page(settings, "Production", str(e), back))
            for c in shown.get("changes", []) if isinstance(shown, dict) else []:  # what the yes was given to
                if isinstance(c, dict) and "field" in c:
                    fields[f"was.{c['field']}"] = c["was"]
            return Response(200, pages.confirm_preview(settings, prod_action.says, action, shown, fields, form, back))
        if action == "fleet-remove":
            machine = registry.get(settings, args.get("machine", ""))
            if machine is None or machine.control_plane:
                return Response(404, pages.message_page(settings, "Not found", "No such machine to remove."))
            body = (f"<p><strong>{pages.e(machine.label)}</strong> (<code>{pages.e(machine.id)}</code>) leaves the "
                    "fleet: its token stops working at once, and its reports stop being shown. It can join again "
                    "with a new code.</p>")
            return Response(200, pages.confirm_page(settings, f"Remove {machine.label}?", body, "fleet-remove",
                                                    {"machine": machine.id}, "Remove the machine", form, "/fleet"))
        if action == "deploy":
            plan = ops.deploy_plan(settings)
            reason = ("there is no deploy source to read yet (factory engine deploy-source)" if plan is None else plan.refusal)
            if plan is None or reason:
                return Response(409, pages.error_page(settings, "Deploy", reason, "/engine"))
            return Response(200, pages.confirm_deploy(settings, plan, form))
        return Response(404, pages.message_page(settings, "Not found", "The desk has no such change."))

    def post(self, path: str, form: dict[str, str], settings: EngineSettings, back: str = "/",
             local: bool = False) -> Response:
        """A change, then a redirect to the page that reads it back (post-redirect-get). A refusal or an engine that
        can't be reached is a page with the reason and a way back to the page it was sent from, never a
        traceback; an answer refused on a decision's page is that page again, with the words as they were typed.
        `local`: the request came from this machine (a discussion opens in front of the person)."""
        shown = self.framed(settings)
        action = path.removeprefix("/act/") if path.startswith("/act/") else ""
        if action not in pages.ACTIONS:
            return Response(404, pages.message_page(shown, "Not found", "The desk has no such change."))
        fields = {k: v for k, v in form.items() if k not in ("form", "confirmed")}
        if action in pages.CONFIRM and form.get("confirmed") != "yes":
            return Response(303, "", headers={"Location": pages.confirm_url(action, fields)})
        if action == "fleet-code":  # the code is shown once, on this page: never in a URL or the browser's history
            try:
                code = api.perform(api.ACTIONS["fleet-code"], api.Ctx(settings, "desk", lambda op: self.on_engine(settings, op)),
                                                     fields)
            except api.Refused as e:
                return Response(409, pages.error_page(shown, "Fleet", str(e), "/fleet"))
            return Response(200, pages.fleet_page(shown, ops.fleet(settings), form.get("form", ""), time.time(), code),
                            headers={"Cache-Control": "no-store"})
        try:
            location = self.act(action, fields, settings, local)
            if action == "reading-again":  # tried again where the person was
                location = back
        except ops.OpError as e:
            if action == "answer" and ("approve_note" in fields or back.startswith("/decide?")):
                try:
                    decision = ops.decision_brief(settings, fields.get("run", ""), fields.get("step", ""))
                except ops.OpError:
                    return Response(409, pages.error_page(shown, "Not done", str(e), back))
                typed = {k: fields.get(k, "") for k in ("note", "approve_note")}
                return Response(409, self.decide(shown, decision, form.get("form", ""), typed, str(e)))
            if action == "draft-add" and fields.get("project") and fields.get("process"):
                # back into the panel it came from, with the reason (kept here once, never read from a URL)
                key = (fields["project"], fields["process"], fields.get("step", ""))
                with self._flows_lock:
                    self._refused[key] = str(e)
                step = fields.get("step", "")
                return Response(303, "", headers={"Location": pages.flow_url(fields["project"], fields["process"]) + "&"
                                                  + urlencode({"done": "refused", "step": step})
                                                  + (f"#step-{step}" if step else "")})
            return Response(409, pages.error_page(shown, "Not done", str(e), back))
        except EngineDown as e:
            return Response(api.engine_down(str(e)).status, pages.error_page(shown, "Not done", str(e), back))
        except TimeoutError as e:
            return Response(504, pages.error_page(shown, "Not done", f"{_short(e)}; it may still finish — reload "
                                                                        "the page to see", back))
        except Exception as e:  # noqa: BLE001 — a bug or a broken file: the reason, never a traceback
            return Response(500, pages.error_page(shown, "Not done", _short(e), back))
        return Response(303, "", headers={"Location": location})

    def yours(self, settings: EngineSettings, sections: tuple[str, ...], form: str, page: str, done: str) -> str:
        """The person's own settings this page holds, from the `user-settings` read (the API's and the CLI's)."""
        said = pages.notice("done", "Done", "Your settings are changed.") if done == "user-set" else ""
        try:
            read = api.perform(api.READS["user-settings"], api.Ctx(settings, "desk",
                               lambda op: self.on_engine(settings, op), None, self.readings), {})
        except (ops.OpError, api.Refused) as e:
            return pages.part("Your settings", pages.alert("failed", "Not read", pages.e(str(e))))
        return said + user_pages.user_part(read, sections, form, page)

    def act(self, action: str, fields: dict[str, str], settings: EngineSettings, local: bool = False) -> str:
        """Make the change through the one table of actions (engine/api.py, as the API and the CLI do), logged as the
        desk's; where to go next. `local`: the request came from this machine."""
        entry = api.ACTIONS.get(action)
        if entry is None:
            raise ops.OpError(f"no such change: {action}")
        given = changed_only(fields) if action == "act" else dict(fields)
        then = given.pop("then", "") if action in ("answer", "discuss") else ""
        to = given.pop("to", "") if action in ("pause", "resume") else ""
        page = given.pop("page", "") if action == "user-set" else ""
        keep = dict(parse_qsl(given.pop("keep", ""))) if action in ("answer", "discuss") else {}
        if action == "answer":
            given = answer_words(given)
        ctx = api.Ctx(settings, "desk", lambda op: self.on_engine(settings, op), readings=self.readings.answering(),
                      local=local, hub=self.hub)
        try:
            result = api.perform(entry, ctx, given)
        except api.Refused as e:
            raise ops.OpError(str(e)) from e
        self.readings.changed()
        if to == "backlog":
            return backlog_pages.backlog_url(_schedule_owner(settings, given["schedule"]), {"done": action})
        if action == "user-set":
            return ("/fleet" if page == "fleet" else "/costs") + "?" + urlencode({"done": action}) + "#yours"
        where = self.after(action, given, result, settings)
        keep = {k: v for k, v in keep.items() if k in dict(inbox_pages.FILTERS)} | ({"open": then} if then else {})
        return where + "&" + urlencode(keep) if keep else where

    def after(self, action: str, f: dict[str, str], result: Any, settings: EngineSettings) -> str:
        """Where the Desk goes once a change is made, with what to read again behind the pages."""
        project, process, step = f.get("project", ""), f.get("process", ""), f.get("step", "")
        if action in ("spend-on", "spend-off"):
            return "/?done=spend"
        if action == "deploy-source-set":
            return "/production?" + urlencode({"done": "deploy-source"})
        if action == "at-once-set":
            return "/engine?" + urlencode({"done": "at-once"}) + "#at-once"
        if action in ("engine-set", "feed-set"):
            return "/engine?" + urlencode({"done": action})
        if action in ("pause", "resume"):
            sid = f.get("schedule", "")
            owner = _schedule_owner(settings, sid)
            flow = sid[len(f"schedule/{owner}/flow-"):].rpartition("-")[0]
            return pages.flow_url(owner, flow) + "&" + urlencode({"done": action})
        if action == "flow-run":
            return "/runs?" + urlencode({"done": "flow-run"})
        if action in ("flow-stop", "flow-resume"):
            return pages.run_url_of(result["project"], result["flow"], result["run"])
        if action in ("flow-pause", "flow-unpause"):  # the run page reads its own write: the mark is in the run log
            run = runlog.get(f.get("run", ""))
            return pages.run_url_of(run.project, run.process, run.id) if run is not None else "/runs"
        if action == "add-repo":
            return "/projects?" + urlencode({"done": "add-repo", "about": result.project}) + "#" + pages.anchor(result.project)
        if action == "remove-repo":
            return "/projects?" + urlencode({"done": "remove-repo", "entry": result.entry, "about": result.project})
        if action in ("settings-set", "config-revert"):
            return settings_pages.settings_url(project, {"done": action, "workflow": result["workflow"]})
        if action == "endings-set":
            return "/design?" + urlencode({"project": project, "done": action, "workflow": result["workflow"]}) + \
                "#endings"
        if action == "practice-set":
            return review_pages.review_url(project, {"done": "practice-set", "workflow": result["workflow"]}) + \
                "#practices"
        if action == "ci-settings":
            return ci_pages.ci_url(project) + "&" + urlencode({"done": "ci-settings", "workflow": result["workflow"]}) \
                + "#settings"
        if action in ("ci-use", "ci-tick"):
            self.readings.of("ci.snapshot").reread(project, self.readings.of("ci.snapshot").fetch_of(project))
            return ci_pages.ci_url(project) + "&" + urlencode({"done": action})
        if action == "deploy":
            return pages.deploy_url(result.deploy_id)
        if action == "answer":
            return pages.INBOX + "?" + urlencode({"done": "answer", "run": f.get("run", ""), "step": step,
                                                  "outcome": f.get("outcome", "")})
        if action == "discuss":  # its notice is kept here (the command is never read back from a URL)
            with self._flows_lock:
                self._discussed[f.get("run", "")] = dict(result)
            return pages.INBOX + "?" + urlencode({"done": "discuss", "run": f.get("run", "")})
        if action == "sdlc-init":
            self.github.forget(ops.repo_root(settings, project))
            return "/projects?" + urlencode({"done": "sdlc-init", "project": project, "process": process.strip(),
                                             "workflow": result["workflow"]}) + "#" + pages.anchor(project)
        if action == "template-override":
            self.github.forget(ops.repo_root(settings, project))
            return pages.templates_url(project) + "&" + urlencode({"done": "template-override", "name": f.get("name", ""),
                                                                   "workflow": result["workflow"]})
        if action == "trust-stop":
            return pages.flow_url(project, process) + "&" + urlencode({"done": "trust-stop", "step": step})
        if action == "flow-projects":
            for made in result:
                self.github.forget(ops.repo_root(settings, made.plan.project))
            what = f"{len(result)} project{'' if len(result) == 1 else 's'} to change"
            return act_pages.with_query(act_pages.default_back("", f), {"done": "act", "what": what})
        back = pages.flow_url(project, process)
        if action == "draft-add":
            return back + "&" + urlencode({"done": "draft", "step": step}) + (
                f"#step-{step}" if step and f.get("op") != "remove" else "")
        if action in ("draft-publish", "flow-change"):
            self.github.forget(ops.repo_root(settings, project))
            done = {"done": "flow-change", "workflow": result["workflow"]} | ({"step": step} if action == "flow-change"
                                                                              else {})
            return back + "&" + urlencode(done)
        if action == "act":
            p = result.plan
            if p.action.startswith("flow."):
                self.github.forget(ops.repo_root(settings, p.project))
            where = result.destination  # what the action started; a form that asks to open it (`open=run`) goes there
            if where is not None and f.get("open") == "run":
                return pages.run_url_of(where["project"], where["flow"], where["run"])
            back = act_pages.act_back(p, f.get("back", ""))
            what = p.action_name + (f" {factory_targets.BY_KEY[p.target].display(p.subject)}" if p.subject else "")
            done = {"done": "act", "flow_name": p.flow_name, "what": what} | ({"asks": "1"} if p.spends else {})
            return act_pages.with_query(back, done)  # never waits on the run: the page shows it as it goes
        if action == "task-sync":
            back = backlog_pages.settings_url(project) if f.get("full") else backlog_pages.backlog_url(project)
            read = {} if ": reading " in str(result) else {"read": "1"}
            return back + "&" + urlencode({"done": "task-sync", **read})
        if action == "tasks-settings":
            self.github.forget(ops.repo_root(settings, project))
            return backlog_pages.settings_url(project) + "&" + urlencode({"done": "tasks-settings",
                                                                          "workflow": result["workflow"]})
        if action.startswith("production-"):
            for kind in ("deploy.record", "deploy.paused", "rollout.run"):
                for key in [k for k in self.readings.of(kind).keys() if key_subject(k) == project]:
                    self.readings.of(kind).forget(key)  # read again: the next page shows what it did
            self.readings.of("production").forget(None)  # the next page composes the view again, from what it changed
            done = {"done": action} | ({"workflow": result["workflow"]} if action == "production-settings" else {})
            return pages.production_url(project) + "&" + urlencode(done)
        if action in ("fleet-set", "fleet-remove"):
            return "/fleet?" + urlencode({"done": action})
        return back

    def stream(self, settings: EngineSettings, who: str, query: dict[str, list[str]],
               last_event_id: str | None = None) -> Response:
        """The live stream of the reads `query` names (`read=`, with the versions held as `seen=key@version`, and
        `resume=1` or a `Last-Event-ID` on a stream that comes back, `sse.resumed`), through
        the table's one stream entry (api.STREAMS): what the Desk's /live and the API's /api/v1/live both serve. An
        unknown read is refused (422) before any byte of the stream is sent."""
        ctx = api.Ctx(settings, who, lambda op: self.on_engine(settings, op), readings=self.readings, hub=self.hub)
        try:
            chunks = api.STREAMS[0].open(ctx, query.get("read", []), sse.parse_seen(query.get("seen", [])),
                                         sse.resumed(query, last_event_id))
        except UnknownRead as e:  # raised by the subscribe, before any header is sent
            return refused(422, f"Solo Desk: {e}\n")
        # skillcheck: ignore SC021 (the Desk's server serves the one live stream; it is not a page opening its own)
        return Response(200, b"", "text/event-stream", {"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
                        stream=chunks)

    def api(self, req: Request, settings: EngineSettings) -> Response:
        """/api/v1: the reads and actions of engine/api.py, JSON in and out, with a bearer token's scope."""
        def answer(status: int, text: str, headers: dict[str, str] | None = None) -> Response:
            return Response(status, text, "application/json; charset=utf-8", headers or {})

        def refused_json(e: api.Refused) -> Response:
            return answer(e.status, api.error_json(e))

        parts = urlsplit(req.target)
        if req.method == "GET" and parts.path.rstrip("/") == f"{API_ROOT}/health":  # what a probe reads: no token
            # read now, never the kept page read: a probe (production.down, a rollout's soak) must see a down engine
            doc = engine_health.document(engine_health.vitals(self._live_read(settings).value))  # facts, never data
            return answer(200, json.dumps(doc))
        if req.method == "POST" and parts.path.startswith(f"{API_ROOT}/hooks/"):  # the signature is its proof
            try:
                got = self.on_engine(settings, lambda client: hooks.receive(
                    client, settings, parts.path.removeprefix(f"{API_ROOT}/hooks/").strip("/"), req.headers, req.body))
            except (EngineDown, TimeoutError) as e:  # not an answer a provider should take as delivered: it retries
                return refused_json(api.engine_down(str(e) or "the engine took too long to answer"))
            if "data" in got.body:
                return answer(got.status, api.body_json(got.body["data"]))
            return refused_json(api.Refused(got.body["error"]["message"], got.status, got.body["error"]["code"]))
        if req.method == "POST" and parts.path.rstrip("/") == f"{API_ROOT}/machines/join":  # the code is its proof
            try:
                asked = json.loads(req.body or b"{}")
                if not isinstance(asked, dict):
                    raise ValueError
            except ValueError:
                return refused_json(api.Refused("the body must be a JSON object"))
            try:
                return answer(200, api.body_json(api.join(settings, asked)))
            except api.Refused as e:
                return refused_json(e)
        if req.method not in ("GET", "POST"):
            return answer(405, api.error_json(api.Refused("only GET (a read) and POST (an action)", 405,
                                                          "method-not-allowed")), {"Allow": "GET, POST"})
        auth = (req.authorization or "").strip()
        who = bearer(settings, auth)
        if who is None and auth:
            return answer(401, api.error_json(api.Refused("this token is not taken: revoked, or not this control "
                                                          "plane's (factory engine token list)", 401, "unauthorized")),
                          {"WWW-Authenticate": "Bearer"})
        if who is None:
            return answer(401, api.error_json(api.Refused("a token is needed: Authorization: Bearer <token> "
                                                          "(factory engine token new NAME)", 401, "unauthorized")),
                          {"WWW-Authenticate": "Bearer"})
        parts = urlsplit(req.target)
        stream = next((x for x in api.STREAMS if x.path == parts.path.rstrip("/")), None)
        if stream is not None and req.method == "GET":  # the table's stream: the same handler as the Desk's /live
            if not api.allowed(who.scope, stream.scope):  # type: ignore[arg-type]
                return refused_json(api.Refused(f"this token may {who.scope}; this needs {stream.scope}", 403,
                                                "forbidden"))
            streamed = self.stream(settings, f"token:{who.name}", parse_qs(parts.query, keep_blank_values=True),
                                   req.headers.get("last-event-id"))
            if streamed.stream is None:
                return refused_json(api.Refused(str(streamed.body).strip(), 422, "unknown-read"))
            return streamed
        found = api.match(req.method, unquote(parts.path[len(API_ROOT):]) or "/")
        if found is None:
            return refused_json(api.Refused(f"no {req.method} {parts.path} here (GET {API_ROOT}/ lists them)", 404,
                                            "not-found"))
        entry, values, preview = found
        needs: api.Scope = "read" if preview or isinstance(entry, api.Read) else entry.scope
        if not api.allowed(who.scope, needs):  # type: ignore[arg-type]
            return refused_json(api.Refused(f"this token may {who.scope}; this needs {needs}", 403, "forbidden"))
        fields = {k: v[-1] for k, v in parse_qs(parts.query).items()} | values
        sent: dict[str, Any] = {}
        if req.method == "POST" and req.body:
            try:
                sent = json.loads(req.body)
            except ValueError:
                return refused_json(api.Refused("the body must be a JSON object"))
            if not isinstance(sent, dict):
                return refused_json(api.Refused("the body must be a JSON object"))
            try:
                fields = api.fields_of(sent) | values
            except api.Refused as e:
                return refused_json(e)
        key = (req.idempotency_key or "").strip()[:200]
        acting = isinstance(entry, api.Action) and not preview and entry.keeps_answer
        if acting and key:
            asked = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
            try:
                before = tokens.claim(settings, who.name, key, entry.name, asked)
            except tokens.InProgress as e:
                return refused_json(api.Refused(str(e), 409, "in-progress"))
            except tokens.TokenError as e:
                return refused_json(api.Refused(str(e), 409, "conflict"))
            if before is not None:
                return answer(before[0], before[1], {"Idempotent-Replay": "true"})
        ctx = api.Ctx(settings, f"token:{who.name}", lambda op: self.on_engine(settings, op), sent, self.readings.answering(),
                      person=who.person, hub=self.hub)
        try:
            status, text = 200, api.body_json(api.run(entry, ctx, fields, preview))
            if acting:
                self.readings.changed(wait=False)  # a flow's or an agent's change: a person's page doesn't wait for it
        except api.Refused as e:
            status, text = e.status, api.error_json(e)
        except EngineDown as e:
            refusal = api.engine_down(str(e))
            status, text = refusal.status, api.error_json(refusal)
        except TimeoutError:
            still = getattr(entry, "still", None) if isinstance(entry, api.Read) else None
            if still is not None:  # a long poll (`flow-watch`): at the liveness bound it says so; its caller asks again
                status, text = 200, api.body_json(still)
            else:
                status, text = 504, api.error_json(api.Refused("the engine took too long to answer; try again", 504,
                                                               "timeout"))
        except Exception as e:  # noqa: BLE001 — a bug: said in words, never a traceback; the log has its kind
            LOG.error("factory desk: api %s failed: %s", entry.name, type(e).__name__)
            status, text = 500, api.error_json(api.Refused(
                f"this failed in the Desk; why: `{factory_servicelog.asked(install.service_name(install.desk_log()), 'error')}`", 500,
                "failed"))
        if acting and key:
            tokens.settle(settings, who.name, key, status, text)
        return answer(status, text)

    def kept(self, args: dict[str, str], settings: EngineSettings) -> Response:
        """A file a step kept, found from its run's record (a name the record lists), never from a client path.
        Text shows as text; a page or a picture is served as it is, sandboxed: no script, no form, no network."""
        run = runlog.get(args.get("run", "")) if 0 < len(args.get("run", "")) <= 200 else None
        seq = args.get("seq", "")
        path = outputs.kept_file(run.id, int(seq), args.get("name", "")) if run and seq.isdigit() else None
        if run is None or path is None:
            return Response(404, pages.message_page(settings, "Not found", "No such kept file."))
        back = pages.run_url_of(run.project, run.process, run.id)
        return self.shown_file(settings, run, args.get("name", ""), path.read_bytes(), back, kept=path)

    def changed(self, args: dict[str, str], settings: EngineSettings) -> Response:
        """A document, page or picture a run wrote in the repo, as it is at the run's head commit, found from the run's
        record (a path it lists), never from a client path."""
        run = runlog.get(args.get("run", "")) if 0 < len(args.get("run", "")) <= 200 else None
        data = factory_brief.changed_file(run, args.get("path", "")) if run else None
        if run is None or data is None:
            return Response(404, pages.message_page(settings, "Not found", "No such file in this run's changes."))
        return self.shown_file(settings, run, args["path"], data, pages.decide_url(run.id, run.open_step.step)
                               if run.open_step else pages.run_url_of(run.project, run.process, run.id))

    @staticmethod
    def shown_file(settings: EngineSettings, run: Any, name: str, whole: bytes, back: str,
                   kept: Path | None = None) -> Response:
        """A file of a run as the Desk shows it: a page or a picture sandboxed (no script, no form, no network); text as
        a page of text with a way back. A page a step kept (`kept`: its file) has the pictures beside it inlined and
        may open its links."""
        suffix = Path(name).suffix.lower()
        kind = KEPT_TYPES.get(suffix)
        if kind and kept is not None and suffix in keptpage.PAGES:
            return Response(200, keptpage.shown(kept), kind, dict(keptpage.HEADERS))
        if kind:
            return Response(200, whole, kind, dict(keptpage.STRICT))
        return Response(200, pages.text_page(settings, f"{run.process} · {name}", back, whole.decode(errors="replace"),
                                             "", markdown=suffix == ".md"))

    def log(self, run_id: str, settings: EngineSettings) -> Response:
        """A flow run's agent log, found from its run in the run log, never from a client path."""
        run = runlog.get(run_id) if 0 < len(run_id) <= 200 else None
        if run is None:
            return Response(404, pages.message_page(settings, "Not found", "No such run."))
        ref = FlowRef(repo=run.root, project_id=run.project, process=run.process)
        file, within = Path(flow_acts.flow_paths(settings, ref, run.id).log), stores.place(settings.state, "logs")
        back = pages.run_url_of(run.project, run.process, run.id)
        heading = f"{run.project} · {run.process} · log of {run.subject or run.id}"
        # under the state's logs (a name from a repo's config could hold `..`), and no symlink leading out
        if not file.is_file() or not file.resolve().is_relative_to(within.resolve()):
            return Response(200, pages.text_page(settings, heading, back, "", "This run wrote no log: a run that "
                                                 "stops before its first agent session writes none."))
        return Response(200, pages.text_page(settings, heading, back, file.read_bytes().decode(errors="replace"), ""))


class Handler(BaseHTTPRequestHandler):
    desk: Desk
    server_version = "FactoryDesk"
    sys_version = ""
    # a browser's connection is kept open for its next request (every answer but the stream says its length): a page
    # and its files come down one connection, with no new one opened per click
    protocol_version = "HTTP/1.1"
    # how long a connection's client may go silent, mid-request or idle between kept-alive requests, before its thread
    # is given back (StreamRequestHandler.timeout): a client that stopped sending says nothing to the server. The
    # engine's one liveness bound, heartbeat_timeout_seconds, set by make_server

    def _serve(self) -> None:
        port = cast(ThreadingHTTPServer, self.server).server_port
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        head = Request(self.command, self.path, self.headers.get("Host"), self.headers.get("Cookie"), port,
                       self.headers.get("Origin"), b"", self.headers.get("Authorization"),
                       self.headers.get("Idempotency-Key"), self.headers.get("Referer"),
                       {k.lower(): v for k, v in self.headers.items()})
        try:
            settings = self.desk.load_settings()  # once per request, for its body's limit and its answer
        except Exception as e:  # noqa: BLE001 — a broken engine.toml: say so, don't crash
            resp, self.close_connection = unreadable(e), True  # its body is never read
        else:
            if not 0 <= length <= self.desk.body_limit(head, settings):  # read per request: image_bytes is live
                resp = refused(413, "Solo Desk: that request's body is not a form the desk takes.\n")
                self.close_connection = True
            else:
                try:
                    resp = self.desk.handle(replace(head, body=self.rfile.read(length) if length else b""), settings)
                except Exception as e:  # noqa: BLE001 — a bug in a page: a short error, never a dead server
                    resp = refused(500, f"Solo Desk: this page failed: {_short(e)}\n")
        if resp.stream is not None:
            self._stream(resp)
            return
        body = resp.body if isinstance(resp.body, bytes) else resp.body.encode()
        if self.command == "GET" and resp.status == HTTPStatus.OK and resp.content_type.startswith("text/html"):
            tag = '"' + hashlib.sha256(body).hexdigest()[:20] + '"'  # a live region asks again: unchanged costs nothing
            resp.headers["ETag"] = tag
            if self.headers.get("If-None-Match") == tag:
                resp, body = Response(304, b"", resp.content_type, {"ETag": tag}), b""
        self.send_response(resp.status)
        sized = {} if resp.status == HTTPStatus.NOT_MODIFIED else {"Content-Type": resp.content_type,
                                                                   "Content-Length": str(len(body))}
        closing = {"Connection": "close"} if self.close_connection else {}  # a body left unread: no next request
        for key, value in {**HEADERS, **resp.headers, **sized, **closing}.items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the browser went elsewhere before the page arrived: nothing to tell anyone

    def _stream(self, resp: Response) -> None:
        """An open stream (/live): its headers, then each chunk as it comes, until the client goes (a write fails);
        closing the stream leaves the hub."""
        assert resp.stream is not None
        self.send_response(resp.status)
        for key, value in {**HEADERS, **resp.headers, "Content-Type": resp.content_type,
                           "Connection": "close"}.items():  # its end is the connection's: it has no length to say
            self.send_header(key, value)
        self.end_headers()
        try:
            for chunk in resp.stream:
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass  # the tab closed or went hidden: its viewer leaves the hub below
        finally:
            close = getattr(resp.stream, "close", None)
            if close is not None:
                close()
        self.close_connection = True

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _serve

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        """Only failures, and never the query (a first visit carries the token)."""
        if str(code).isdigit() and int(code) >= HTTPStatus.INTERNAL_SERVER_ERROR:
            LOG.error("factory desk: %s %s %s", self.command, urlsplit(self.path).path, code)

    def log_error(self, format: str, *args: Any) -> None:
        """A kept-open connection whose browser sent nothing more to the bound (`timeout`) is given back: that is
        how every one of them ends, so nothing is said of it."""
        if not any(isinstance(arg, TimeoutError) for arg in args):
            super().log_error(format, *args)

    def log_message(self, format: str, *args: Any) -> None:
        """Errors (log_error) only; anything that could quote the request line has its token blanked."""
        LOG.warning("factory desk: %s", SECRET.sub(r"\1…", format % args))


def make_server(desk: Desk, port: int, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    handler = type("DeskHandler", (Handler,), {"desk": desk,
                                               "timeout": float(desk.load_settings().heartbeat_timeout_seconds)})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server
