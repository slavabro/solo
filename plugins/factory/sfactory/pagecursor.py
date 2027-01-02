"""An opaque cursor: where a paged read goes on, as the read that answered the page wrote it. A reader hands back the
`next` it was given and never builds one; a cursor no read wrote, or one another read wrote, is refused in the
caller's words (`BadCursor`)."""

from __future__ import annotations

import base64
import binascii
import json
from typing import Any


class BadCursor(ValueError):
    """A cursor no read wrote: typed by hand, cut short, or another read's."""


def encode(of: str, position: dict[str, Any]) -> str:
    """The cursor of `position` in the read `of`."""
    raw = json.dumps({"of": of, **position}, separators=(",", ":"), sort_keys=True).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode(cursor: str, of: str) -> dict[str, Any]:
    """The position `cursor` names in the read `of`; BadCursor when it is not one that read wrote."""
    refused = BadCursor(f"cursor: not one the {of} read wrote (give the `next` its page answered)")
    try:
        position = json.loads(base64.urlsafe_b64decode((cursor + "=" * (-len(cursor) % 4)).encode()))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise refused from None
    if not isinstance(position, dict) or position.get("of") != of:
        raise refused
    return position
