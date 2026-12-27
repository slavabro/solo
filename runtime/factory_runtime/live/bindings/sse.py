"""Server-Sent Events framing of the hub's frames, and the versions a client resumes with."""

from __future__ import annotations

import json
from dataclasses import asdict

from .. import events
from ..core.model import Beat, Push

VERSION_MARK = "@"


def frame(item: Push | Beat) -> bytes:
    """One SSE message. A push's `id` is its version; a beat names the bound a client may stay unheard."""
    if isinstance(item, Beat):
        return f"event: {events.BEAT}\ndata: {json.dumps(asdict(item))}\n\n".encode()
    return f"id: {item.version}\nevent: {events.READ}\ndata: {json.dumps(asdict(item), default=str)}\n\n".encode()


def parse_seen(entries: list[str]) -> dict[str, str]:
    """`key@version` entries (the `seen` query parameter, repeated) as a map; one with no version is ignored."""
    seen: dict[str, str] = {}
    for entry in entries:
        key, mark, version = entry.rpartition(VERSION_MARK)
        if mark and key and version:
            seen[key] = version
    return seen
