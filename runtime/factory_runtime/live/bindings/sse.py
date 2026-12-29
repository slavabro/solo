"""Server-Sent Events framing of the hub's frames, and the versions a client resumes with."""

from __future__ import annotations

import json
from dataclasses import asdict

from .. import events
from ..core.model import Beat, Push, Still

VERSION_MARK = "@"
RESUME = "resume"  # the query parameter a client adds to a stream it opens again (a return to the tab, after a loss)


def resumed(query: dict[str, list[str]], last_event_id: str | None = None) -> bool:
    """Whether a stream comes back after one the client had: it says so (`resume=1`), or the browser's own retry
    names the last push it heard (`Last-Event-ID`). A first stream, even one that names versions drawn into its page,
    is not."""
    return bool(last_event_id) or any(v not in ("", "0") for v in query.get(RESUME, []))


def frame(item: Push | Still | Beat) -> bytes:
    """One SSE message. A push's `id` is its version; a beat names the bound a client may stay unheard; a still says
    a read's new times."""
    if isinstance(item, Beat):
        return f"event: {events.BEAT}\ndata: {json.dumps(asdict(item))}\n\n".encode()
    if isinstance(item, Still):
        return f"event: {events.STILL}\ndata: {json.dumps(asdict(item))}\n\n".encode()
    return f"id: {item.version}\nevent: {events.READ}\ndata: {json.dumps(asdict(item), default=str)}\n\n".encode()


def parse_seen(entries: list[str]) -> dict[str, str]:
    """`key@version` entries (the `seen` query parameter, repeated) as a map; one with no version is ignored."""
    seen: dict[str, str] = {}
    for entry in entries:
        key, mark, version = entry.rpartition(VERSION_MARK)
        if mark and key and version:
            seen[key] = version
    return seen
