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


def refused(of: str) -> BadCursor:
    """The refusal of a cursor the read `of` did not write, in its caller's words: raised by `decode`, and by the read
    itself when a position that decodes as its own does not hold the fields it writes."""
    return BadCursor(f"cursor: not one the {of} read wrote (give the `next` its page answered)")


def encode(of: str, position: dict[str, Any]) -> str:
    """The cursor of `position` in the read `of`."""
    raw = json.dumps({"of": of, **position}, separators=(",", ":"), sort_keys=True).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode(cursor: str, of: str) -> dict[str, Any]:
    """The position `cursor` names in the read `of`; BadCursor when it is not one that read wrote."""
    try:
        position = json.loads(base64.urlsafe_b64decode((cursor + "=" * (-len(cursor) % 4)).encode()))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise refused(of) from None
    if not isinstance(position, dict) or position.get("of") != of:
        raise refused(of)
    return position
