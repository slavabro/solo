"""The images a start carries: one owner of what is accepted, how it is read, where the run keeps them and what the
record says of them.

An action input of type `images` is a JSON list of {"name", "data"} (base64). The bytes travel in the flow's start
request (`FlowInput.images`); `flow_start` keeps them in the run's own folder (`keep`), from which each step that
declares the `images` input form gets a copy (sfactory/flow.py `_copy_images`). The run log holds only `summary`.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from factory_runtime.temporal import TemporalSettings
from factory_runtime.temporal.converter import data_converter

from engine.factory import outputs as factory_outputs, ui_fmt
from engine.models import FlowInput, Image

KIND = "images"  # the action input type and the input form
# each type is told by its first bytes (the signature), the way a browser or `file` tells it; its file suffix beside it
SIGNATURES: Mapping[str, tuple[tuple[bytes, ...], str]] = {
    "image/png": ((b"\x89PNG\r\n\x1a\n",), ".png"),
    "image/jpeg": ((b"\xff\xd8\xff",), ".jpg"),
    "image/gif": ((b"GIF87a", b"GIF89a"), ".gif"),
    "image/webp": ((b"RIFF",), ".webp"),  # with WEBP at byte 8, checked in `kind_of`
}


def kind_of(raw: bytes) -> str:
    """The image type the bytes are, by signature; "" when none of the accepted ones."""
    for kind, (heads, _) in SIGNATURES.items():
        if any(raw.startswith(h) for h in heads) and (kind != "image/webp" or raw[8:12] == b"WEBP"):
            return kind
    return ""


def parse(value: str) -> list[Image]:
    """The images an `images` input holds; ValueError says what is wrong, in the words a person reads. One bad image
    refuses the whole value, naming it."""
    if not value.strip():
        return []
    try:
        got = json.loads(value)
    except ValueError:
        raise ValueError("the images are not a list of {name, data}") from None
    if not isinstance(got, list):
        raise ValueError("the images are not a list of {name, data}")
    images: list[Image] = []
    for item in got:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not isinstance(item.get("data"), str):
            raise ValueError("each image needs a name and its data")
        name = Path(item["name"]).name or "image"
        try:
            raw = base64.b64decode(item["data"], validate=True)
        except (binascii.Error, ValueError):
            raise ValueError(f"{name}: its data is not base64") from None
        if not (kind := kind_of(raw)):
            raise ValueError(f"{name}: only PNG, JPEG, GIF and WebP images can be added")
        images.append(Image(name=name, type=kind, data=item["data"]))
    return images


def from_files(paths: Sequence[str]) -> str:
    """The `images` value for files on disk (the engine CLI's `--image`); ValueError when one can't be read."""
    items = []
    for p in paths:
        file = Path(p).expanduser()
        try:
            raw = file.read_bytes()
        except OSError as e:
            raise ValueError(f"{p}: {e.strerror or e}") from None
        items.append({"name": file.name, "data": base64.b64encode(raw).decode()})
    return json.dumps(items)


def summary(images: Sequence[Image]) -> str:
    """What the run's record says of them: names, types and sizes, never the bytes."""
    return json.dumps([{"name": i.name, "type": i.type, "size": len(base64.b64decode(i.data))} for i in images])


def names(images: Sequence[Image]) -> list[str]:
    """One file name per image, all distinct, each with the suffix its type needs (two screenshots share a name)."""
    used: set[str] = set()  # case-folded: "Shot.png" and "shot.png" are one file on a case-insensitive disk (macOS)
    out = []
    for i in images:
        stem, suffix = Path(i.name).stem or "image", SIGNATURES[i.type][1]
        name, n = f"{stem}{suffix}", 1
        while name.casefold() in used:  # the whole name, so "shot.png", "shot.png", "shot-2.png" stay three files
            n += 1
            name = f"{stem}-{n}{suffix}"
        used.add(name.casefold())
        out.append(name)
    return out


def keep(run_id: str, images: Sequence[Image]) -> None:
    """Write the start's images into the run's own folder (`outputs.given`), once, from `flow_start`. Goes with its
    run; an empty start writes nothing."""
    if not images:
        return
    folder = factory_outputs.given(run_id) / KIND
    folder.mkdir(parents=True, exist_ok=True)
    for name, image in zip(names(images), images):
        (folder / name).write_bytes(base64.b64decode(image.data))


def room(start: FlowInput, temporal: TemporalSettings) -> int:
    """How many bytes of base64 images a start may still carry: the server's error size minus the start serialized
    without images and uncompressed (a lower bound: compression only shrinks it)."""
    rest = data_converter(temporal.compress_min_bytes, temporal.warn_bytes).payload_converter.to_payloads(
        [start.model_copy(update={"images": []})])[0].ByteSize()
    return max(0, temporal.error_bytes - rest)


async def over(start: FlowInput, temporal: TemporalSettings) -> int:
    """How many bytes the start is over the server's error size as the client sends it (encoded and compressed); <= 0
    when it fits."""
    converter = data_converter(temporal.compress_min_bytes, temporal.warn_bytes)
    payloads = await converter.encode([start])
    return payloads[0].ByteSize() - temporal.error_bytes


def too_big(images: Sequence[Image], start_room: int) -> str:
    """The refusal a person reads, the screen's words: the largest image named, the room in raw bytes (`fmt.size`)."""
    largest = max(images, key=lambda i: len(i.data))
    return (f"{largest.name} does not fit: a new task carries about {ui_fmt.size(start_room * 3 // 4)} of images "
            "with its words. Use a smaller or cropped screenshot.")
