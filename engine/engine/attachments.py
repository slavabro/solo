"""The images a start carries: one owner of what is accepted, how it is read, where the run keeps them and what the
record says of them.

An action input of type `images` is a JSON list of {"name", "data"} (base64). `act` writes each file once
(`stage`) and the flow carries references (`models.Image`) and the staged folder's id; `flow_start` moves the files into
the run's own folder (`promote`), and each step that declares the `images` input form gets a copy from there
(sfactory/flow.py `_copy_images`, which reads them through `outputs.restore_images`). No bytes are in any workflow,
activity, signal, Update or continue-as-new input. The start holds the references once (`FlowInput.images`); the run's
record of them (`outputs.GIVEN_KEY`) is written by `flow_start`. The limits are the engine's own: `image_bytes` in all
(engine.toml), measured as the screen's script measures them (`room`), and as many images as Temporal's error size
takes as references (`count_room`).
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import shutil
import uuid
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.service import RPCError, RPCStatusCode

from factory_runtime.temporal.converter import data_converter

from engine.factory import flow as factory_flow, outputs as factory_outputs, ui_fmt, ui_form
from engine.models import FlowInput, Image

KIND = "images"  # the action input type and the input form
# each type is told by its first bytes (the signature), the way a browser or `file` tells it; its file suffix beside it
SIGNATURES: Mapping[str, tuple[tuple[bytes, ...], str]] = {
    "image/png": ((b"\x89PNG\r\n\x1a\n",), ".png"),
    "image/jpeg": ((b"\xff\xd8\xff",), ".jpg"),
    "image/gif": ((b"GIF87a", b"GIF89a"), ".gif"),
    "image/webp": ((b"RIFF",), ".webp"),  # with WEBP at byte 8, checked in `kind_of`
}


WRONG_TYPE = "{name}: only PNG, JPEG, GIF and WebP images can be added."  # the types of SIGNATURES, as people name them
TOO_BIG = "{name} does not fit: the images may be about {room} in all, with the words. Use a smaller or cropped image."
TOO_MANY = "{name}: no more than {most} images can be added at once."
MARKER = "workflow"  # in a staged folder, written first: the workflow id of the start that owns it (`sweep_uploads`)


class Decoded(NamedTuple):
    """An image `parse` read: its reference (no file yet) and its bytes, which only `stage` writes."""
    image: Image
    raw: bytes


def kind_of(raw: bytes) -> str:
    """The image type the bytes are, by signature; "" when none of the accepted ones."""
    for kind, (heads, _) in SIGNATURES.items():
        if any(raw.startswith(h) for h in heads) and (kind != "image/webp" or raw[8:12] == b"WEBP"):
            return kind
    return ""


def parse(value: str) -> list[Decoded]:
    """The images an `images` value holds, decoded; ValueError says what is wrong, in the words a person reads. One bad
    image refuses the whole value, naming it."""
    if not value.strip():
        return []
    try:
        got = json.loads(value)
    except ValueError:
        raise ValueError("the images are not a list of {name, data}") from None
    if not isinstance(got, list):
        raise ValueError("the images are not a list of {name, data}")
    out: list[Decoded] = []
    for item in got:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not isinstance(item.get("data"), str):
            raise ValueError("each image needs a name and its data")
        name = safe_name(item["name"])
        try:
            raw = base64.b64decode(item["data"], validate=True)
        except (binascii.Error, ValueError):
            raise ValueError(f"{name}: its data is not base64") from None
        if not (kind := kind_of(raw)):
            raise ValueError(WRONG_TYPE.format(name=name).rstrip("."))
        out.append(Decoded(Image(name=name, type=kind, size=len(raw), file=""), raw))
    return out


def safe_name(given: str) -> str:
    """A name a person reads and a file can take: its last part only, no control characters, and `image` in place of
    one that is empty or would be hidden (starts with a dot). Its length is fitted to the disk by `names`."""
    name = "".join(c for c in Path(given.replace("\\", "/")).name if c.isprintable()).strip()
    return name if name and not name.startswith(".") else "image" + (name if name.startswith(".") else "")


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
    return json.dumps([{"name": i.name, "type": i.type, "size": i.size} for i in images])


def names(images: Sequence[Image], limit: int) -> list[str]:
    """One file name per image, all distinct, each with the suffix its type needs (two screenshots share a name), and
    each at most `limit` bytes (the folder's file-name limit: `stage` asks the disk), the stem cut to leave room for the
    suffix and a counter."""
    used: set[str] = set()  # case-folded: "Shot.png" and "shot.png" are one file on a case-insensitive disk (macOS)
    out = []
    for i in images:
        suffix = SIGNATURES[i.type][1]
        fits = limit - len(suffix) - len(f"-{len(images)}")
        stem = (Path(safe_name(i.name)).stem or "image").encode()[:fits].decode(errors="ignore") or "image"
        name, n = f"{stem}{suffix}", 1
        while name.casefold() in used:  # the whole name, so "shot.png", "shot.png", "shot-2.png" stay three files
            n += 1
            name = f"{stem}-{n}{suffix}"
        used.add(name.casefold())
        out.append(name)
    return out


def limit_problem(decoded: Sequence[Decoded], words: int, image_bytes: int, most: int) -> str:
    """Why the images and the typed words (`words` raw bytes) can't be taken, in the screen's words, or "": measured as
    the screen's script measures them (each image's base64 and the words' bytes, against `room(image_bytes)`), so the
    screen and `act` take the same set; or more images than `most` (`count_room`)."""
    if len(decoded) > most:
        return TOO_MANY.format(name=decoded[most].image.name, most=most)
    if sum(room(d.image.size) for d in decoded) + words > room(image_bytes):
        return TOO_BIG.format(name=max(decoded, key=lambda d: d.image.size).image.name,
                              room=room_words(room(image_bytes)))
    return ""


def new_upload() -> str:
    """A staged folder's id: new for every start, so nothing else writes there. The one owner of its form, so
    `count_room` measures the id a start carries."""
    return uuid.uuid4().hex


def count_room(start: FlowInput, error_bytes: int, name_max: int) -> int:
    """The most images a start may carry as references: Temporal's error size less the start serialized without images,
    over the serialized size of one more reference (the start holds each once, in `images`), with the longest name the
    store's files take (`name_max`, probed from the disk) made of the character JSON grows most, and a staged folder's
    id (`new_upload`). A lower bound: compression only shrinks it."""
    converter = data_converter(error_bytes, error_bytes).payload_converter  # below the compress limit: uncompressed
    upload = new_upload()

    def size(images: list[Image]) -> int:
        made = start.model_copy(update={"images": images, "upload": upload if images else ""})
        return converter.to_payloads([made])[0].ByteSize()
    one = Image(name='"' * name_max, type="image/webp", size=2**63, file='"' * name_max)
    each = size([one, one]) - size([one])
    return max(0, (error_bytes - size([one]) + each) // each)


def name_max() -> int:
    """The disk's own file-name limit where the images are kept (the nearest folder of the staged place that exists)."""
    here = factory_outputs.uploads("x").parent
    while not here.exists():
        here = here.parent
    return os.pathconf(here, "PC_NAME_MAX")


def names_of(plan: object) -> set[str]:
    """The names of a plan's `images` inputs (actions.Plan)."""
    return {i.name for i in getattr(plan, "inputs", ()) if i.type == KIND}


def lock_of(upload: str) -> Path:
    """The lock `act` holds from staging until its start is made, so the sweep leaves the folder alone meanwhile."""
    folder: Path = factory_flow.held_folder()
    return folder / f"upload-{upload}"


def stage(upload: str, workflow_id: str, decoded: Sequence[Decoded]) -> list[Image]:
    """Write each image into the staged folder `upload` (`outputs.uploads`) under its distinct file name, and return the
    references, each name cut to what the disk takes (so `count_room` bounds them). The `workflow` marker, the id of the
    start that owns the folder, is written first (`sweep_uploads`)."""
    folder = factory_outputs.uploads(upload)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MARKER).write_text(workflow_id)
    limit = os.pathconf(folder, "PC_NAME_MAX")
    files = names([d.image for d in decoded], limit)
    refs = [d.image.model_copy(update={"name": d.image.name.encode()[:limit].decode(errors="ignore") or "image",
                                       "file": f}) for d, f in zip(decoded, files)]
    for ref, d in zip(refs, decoded):
        (folder / ref.file).write_bytes(d.raw)
    return refs


def _moved(home: Path, image: Image) -> bool:
    """The image is already in the run's folder `home`, at its recorded size: a try before this one moved it."""
    target = home / image.file
    return target.is_file() and target.stat().st_size == image.size


def unkept(run_id: str, upload: str, images: Sequence[Image]) -> str:
    """Why the start can't take its images, in the words a person reads naming the first one in neither the staged
    folder `upload` nor the run's folder (`run_id`, "" while no run is recorded), or "". `flow_start` asks before it
    records the run, so a start that lost an image records none."""
    staged, home = factory_outputs.uploads(upload), factory_outputs.given_images(run_id) if run_id else None
    for image in images:
        if not (home is not None and _moved(home, image)) and not (upload and (staged / image.file).is_file()):
            return str(factory_outputs.NOT_KEPT.format(name=image.name))
    return ""


def promote(run_id: str, upload: str, images: Sequence[Image]) -> None:
    """Move the staged files into the run's own folder (`outputs.given_images`), then remove the staged folder. Safe to
    run twice: a file already there at its recorded size is done. `flow_start` checked that each is in one place
    (`unkept`); one gone since stays gone, and the step that reads it stops naming it (`outputs.restore_images`)."""
    if not images:
        return
    staged, home = factory_outputs.uploads(upload), factory_outputs.given_images(run_id)
    home.mkdir(parents=True, exist_ok=True)
    for image in images:
        if not _moved(home, image) and upload and (source := staged / image.file).is_file():
            shutil.move(source, home / image.file)
    discard(upload)


def keep_old(run_id: str, old: Sequence[Mapping[str, str]]) -> None:
    """Write the images of a start recorded before references (task 754: `FlowInput.old_images`, each with its base64)
    into the run's own folder, as that build did; `outputs.restore_images` finds them there with no record. Goes with
    `FlowInput.old_images`, as the note below `outputs.restore_images` says."""
    if not old:
        return
    folder = factory_outputs.given_images(run_id)
    folder.mkdir(parents=True, exist_ok=True)
    raws = [base64.b64decode(i["data"]) for i in old]
    refs = [Image(name=i["name"], type=i["type"], size=len(raw), file="") for i, raw in zip(old, raws)]
    for name, raw in zip(names(refs, os.pathconf(folder, "PC_NAME_MAX")), raws):
        (folder / name).write_bytes(raw)


def discard(upload: str) -> None:
    """Remove a staged folder: its start was refused, or no start owns it."""
    if upload:
        shutil.rmtree(factory_outputs.uploads(upload), ignore_errors=True)


def staged() -> Iterator[str]:
    """The staged folders there are, by id."""
    place = factory_outputs.uploads("x").parent
    if place.is_dir():
        yield from sorted(p.name for p in place.iterdir() if p.is_dir())


async def start_is_open(client: Client, upload: str) -> bool:
    """The start that owns the staged folder may still move it: its marker names a workflow Temporal says is running
    (a probe). No marker, or a workflow Temporal does not know or that closed: False. Any other answer keeps it (True):
    what can't be told is never removed."""
    try:
        workflow_id = (factory_outputs.uploads(upload) / MARKER).read_text().strip()
    except OSError:
        return False
    if not workflow_id:
        return False
    try:
        described = await client.get_workflow_handle(workflow_id).describe()
    except RPCError as e:
        return e.status != RPCStatusCode.NOT_FOUND
    return described.status == WorkflowExecutionStatus.RUNNING


def room(image_bytes: int) -> int:
    """The room the screen's script counts in: base64 bytes, 4 for every 3 raw."""
    return (image_bytes + 2) // 3 * 4


def body_bytes(image_bytes: int) -> int:
    """The most a request carrying `image_bytes` of images and words may weigh: base64 of them, each of its `+ / =`
    percent-encoded as three bytes when a form posts them (the WHATWG urlencoded serializer), so three times in the
    worst case."""
    return 3 * room(image_bytes)


def room_words(start_room: int) -> str:
    """The room as a person reads a file's size: raw bytes (base64 carries 3 in 4), `fmt.size`."""
    return str(ui_fmt.size(start_room * 3 // 4))


def words(start_room: int, most: int | None = None) -> ui_form.ImagesWords:
    """What the screen's part says, these same words: the room, and the refusals with `{name}` for its script to fill
    (`most`: the count `count_room` allows, which its script checks too, when the part is given it)."""
    return ui_form.ImagesWords(room=room_words(start_room), wrong_type=WRONG_TYPE,
                               too_big=TOO_BIG.format(name="{name}", room=room_words(start_room)),
                               too_many=TOO_MANY.format(name="{name}", most=most) if most is not None else "")
