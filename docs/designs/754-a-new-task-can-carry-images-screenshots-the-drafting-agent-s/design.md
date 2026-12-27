# #754: A new task can carry images (screenshots) the drafting agent sees, added in the new-task box

**Design:** approved

## Description

The new-task screen takes only words, so a person who has a screenshot cannot give it to the agent that drafts the task.
The screen gets a small "+" and a drop (and paste) target on its box. The images travel in the start request of
`task.capture` (`FlowInput.images`, the run's own input in Temporal's record). The run's first activity, `flow_start`,
writes them once into the run's own outputs folder (`outputs/<run>/given/images/`), and the `images` input form copies
them into the inputs folder of each step that declares it, when that step starts. The run log records only that they
were given (names, types, sizes). Every execution of the run (an answer, a resume) and a person's own session
(`discuss.py`) find them in the run's folder, which goes with its run: nothing outside the run holds them, so nothing
sweeps them. `FlowWorkflow` is unchanged. The first build (branch `save/754-images-first-build`) is reused for the
screen only.

## Files to Create/Modify

| # | File | Action | Description |
|---|---|---|---|
| 1 | `engine/engine/attachments.py` | Create | The one owner of an image's rules: parse the `images` value, check type (by signature) and size, read files for the CLI, keep the start's images in the run's folder, the run-record summary, the room a start has |
| 2 | `engine/engine/models.py` | Modify | `Image`; `FlowInput.images` (the only new field: no step or workflow model changes) |
| 3 | `engine/engine/actions.py` | Modify | `plan` checks an `images` input and says the room (`Plan.image_room`); `act` starts the flow with the images in its input and their summary in the run's data, refusing a start the server would refuse; the action log keeps the summary |
| 4 | `engine/engine/activities/flows.py` | Modify | `flow_start` writes the start's images into the run's `given/images/` folder right after the run is recorded (`attachments.keep`) |
| 5 | `engine/engine/cli.py` | Modify | `--image FILE` (repeatable) on `act` and `plan`: `attachments.from_files` reads them, no encoded value in argv |
| 6 | `engine/engine/ops.py` | Modify | The `images` row of `_WORDS`: "the images the person added when starting it" |
| 7 | `engine/engine/desk/act_pages.py` | Modify | `input_html` renders every `images` input with the `ui.form.images_field` part, given the plan's room and an `ImagesState` (empty unless a sample passes one); `confirm_act` passes the room |
| 8 | `engine/engine/desk/backlog_pages.py` | Modify | `words_form` and `new_task_page` pass the plan's room and an optional `ImagesState` to `input_html`; no CSS or script of its own for images |
| 9 | `engine/engine/desk/server.py` | Modify | The Desk's one CSP header allows `blob:` images (`img-src 'self' blob:`), for the thumbnails; it serves the sample picture (`/sample-picture.svg`) beside `/desk.css` and `/desk.js` |
| 10 | `engine/engine/desk/samples.py` | Modify | The existing `/sample/new-task` draws the page through `new_task_page` with two images added (one with a long screenshot name, thumbnails from `/sample-picture.svg`) and the drop target shown, passed as `ui.form.ImagesState` |
| 11 | `engine/engine/desk/design_page.py` | Modify | The `/design` sample of the part, also alone at `/design?part=images`: empty, with two images added, and with the drop target shown |
| 12 | `engine/engine/desk/preview.py` | Modify | `policy` sends the Desk's own CSP (`server.HEADERS`) for every page but the report's, so the looks see what the Desk serves; `answer` serves `/sample-picture.svg` |
| 13 | `engine/engine/desk/assets.py` | Modify | `SAMPLE_PICTURE`: the SVG a sample draws as a thumbnail, served from `'self'` by the Desk and the preview |
| 14 | `plugins/factory/sfactory/ui/form.py` | Modify | `images_field` and `ImagesState`: the design-system part (label, help with the how-to and the room, "+", hidden field, status line, list of added images drawn from one `<template>` row, the drop state) and its styles in `FORM_CSS` |
| 15 | `plugins/factory/sfactory/ui/html.py` | Modify | The part's behaviour in the shared `JS` (served in `/desk.js`): pick, drop, paste, thumbnail, remove, room check, drops elsewhere on the page caught; each row cloned from the part's `<template>`, the drop state set by the part's own class |
| 16 | `plugins/factory/sfactory/outputs.py` | Modify | `given(run_id)`: the run's folder of what it was started with (`outputs/<run>/given`), the one owner of that path |
| 17 | `plugins/factory/sfactory/sdlc.py` | Modify | `ACTION_INPUT_TYPES` gains `images`; `INPUT_KINDS` gains `images`; the check refuses an action with more than one `images` input |
| 18 | `plugins/factory/sfactory/flow.py` | Modify | The `images` input form: one row each in `_VALUE`, `_PREPARE` (`_copy_images`, same signature as every row) and `_ABOUT`; `prepare_inputs` unchanged |
| 19 | `plugins/factory/sdlc/catalog.toml` | Modify | `task.capture` asks for `images` (optional) |
| 20 | `plugins/factory/sdlc/flows/task-intake.json` | Modify | The draft and revise-draft steps take `images` as an input |
| 21 | `plugins/factory/skills/draft-task/SKILL.md` | Modify | Grants: the agent opens each image in its inputs folder and reads it with the ask |
| 22 | `plugins/factory/sfactory/tasks/cli.py` | Modify | `factory task new --ask … --image PATH` passes each path on as `--image PATH` to the engine CLI's `act`/`plan` |
| 23 | `runtime/factory_runtime/temporal/settings.py` | Modify | `BLOB_SIZE_ERROR` (the server's `limit.blobSize.error`, with its source) and `TemporalSettings.error_bytes`, beside `BLOB_SIZE_WARN` and `warn_bytes` |
| 24 | `docs/factory-sdlc.md` | Modify | The `images` action input and the `images` input form |
| 25 | `docs/designs/backlog.md` | Modify | "A task from your words" says images and where they live |
| 26 | `engine/tests/test_attachments.py` | Create | The contract of `attachments` (unit) |
| 27 | `engine/tests/test_actions.py` | Modify | Plan refuses, act starts with images or refuses over the limit, log holds the summary only, the API face |
| 28 | `engine/tests/test_backlog_engine.py` | Modify | The served new-task page and the Desk post (integration) |
| 29 | `engine/tests/test_images_browser.py` | Create | Add, paste, drop, remove and send in a real browser (end-to-end, the `RealBrowserTest` pattern of `tests/test_look_browser.py`) |
| 30 | `engine/tests/test_flow_desk.py` | Modify | A sample of the new input form |
| 31 | `engine/tests/test_desk_samples.py` | Modify | Every `<img src>` a sample or the `/design` part draws is served, and allowed by the policy it is sent with; the preview sends the Desk's CSP |
| 32 | `tests/test_inputs.py` | Modify | A sample of the new input form in the tables; `_copy_images` |
| 33 | `tests/test_backlog.py` | Modify | `factory task new --ask --image` reaches the engine CLI with the paths |
| 34 | `engine/tests/test_flow_engine.py` | Modify | The images reach `draft`, `revise-draft` after a revise answer, `draft` after changes, and a resumed run; none without images; a kept history replays |
| 35 | `engine/tests/test_discuss.py` | Modify | A discussed `revise-draft` finds the run's images |
| 36 | `runtime/tests/test_core.py` | Modify | `error_bytes` from the environment and its default |

Rules files this build changes: items 16, 17 and 18 (the action's inputs, the flow, the draft skill's reading). No
`stores.py` change: the images land in the run's own outputs folder, inside the declared `outputs` place ("with its
run"), so no state-folder entry is added.

Removed from the first version, by the review: `engine/engine/workflows/flow.py` (the images no longer pass through step
inputs, so the workflow and its `step-images` patch are gone) and `engine/engine/discuss.py` (it needs no change: its
`prepare_inputs` call finds the images in the run's folder like any other).

## Technical Design

**Flow of an image.** Desk form / API body / CLI file → `actions.plan` (checked by `attachments.parse`; says the room)
→ `actions.act` builds `FlowInput(images=…, data["images"]=summary)` and refuses it when its encoded size is over the
server's limit → Temporal history (the start's input) → `flow_start` records the run, then `attachments.keep` writes the
images into `outputs/<run>/given/images/` → when a step that declares `{"images": true}` starts, `_copy_images` copies
that folder into `<outputs>/<run>/<step>-<n>.in/images/` → the agent reads the files named in its context.

A person's answer and a resume start a new execution of the same run with a `FlowInput` that has no images and a
`run_id`, so `flow_start` does not run again and the run's folder is untouched: `revise-draft` after a revise answer,
`draft` after a "changes" answer, a resumed run and a discussed step (`discuss.py`) all copy from the same folder. In
Temporal the bytes are recorded twice per run (the start's input and `flow_start`'s argument), never per step.

**Agent step judgment.** Only the draft (and its revision) reads the images and the words: judgment. Receiving, checking
type and size, summarising for the record, writing and copying the files are code (`attachments`, the `images` input
form).

**Prior art read.** The first build (`save/754-images-first-build`: its screen, and why its own folder plus a sweep
failed); Temporal's payload limit and the runtime's compressing converter; GitHub's and Slack's composers (a small
attach control beside the box, a chip list under it, a drop outline with words, a pasted screenshot added). Taken: the
composer shape and paste. Left: upload-then-reference stores, which need an owner that deletes.

| Decision | Choice | Rationale |
|---|---|---|
| Where the bytes live | `FlowInput.images` (the start's input), written once by `flow_start` into the run's `given/images/` folder, copied into each step's inputs folder at its start | The run's own input and folder: every execution and a person's session find them; nothing outside the run, nothing to remove (`principles.one-owner`, no new store) |
| What the run log keeps | `data["images"]` = JSON of `{name, type, size}` | Rule 12 and the ask: the record shows that images were given, not the images |
| How a step gets them | A new input form `{"images": true}`, one row in each table keyed by `INPUT_FORMS`, same signature as every row | The existing mechanism for what a step is given (`principles.reuse`); a flow chooses which step reads them |
| Workflow | Unchanged: only `flow_start`, which already takes the `FlowInput`, reads the images | No command changes for open executions, no patch; a defaulted model field decodes old histories |
| Type check | By the file's signature (PNG, JPEG, GIF, WebP); the value carries no declared type | The bytes say what they are; a declared type would be a second, unchecked claim |
| Size limit | Probe: the start as the runtime's data converter encodes it (compressed when large), against the server's error size, held by the runtime's `TemporalSettings.error_bytes` | `principles.no-magic-values`: the limit of the system that carries it, declared once where the warn size already is; measured as the server sees it |
| Room shown | `Plan.image_room` = `error_bytes` minus the start without images, serialized but not compressed; shown on all faces, the Desk's `data-room` | A safe lower bound read before the words are typed: what fits it always fits; `act`'s check is the exact one |
| Count | No separate cap: the size room is the cap | One limit, not two |
| Face | One action input of type `images` on `task.capture`, at most one per action | Rule 12: Desk, API and CLI read the same table; the CLI reads the files in the engine |

**The `images` value.** A JSON list of `{"name", "data"}` (data is base64) as one string, as every action input is a
string. The Desk's hidden field and the API body carry it; the engine CLI builds it from files.

**The screen.** The control sits under the words box: the label "Images (optional)", the help (the catalog's words, then "Add one
with +, or drop or paste it on the box. Up to about {room} in all.", the room in raw bytes, `fmt.size`), the "+" (tap-size), a
status line and the list of added images (thumbnail, name, Remove). Pick, drop on the words box and paste into it go
through one add path: the type is checked by the file's type, the room against the base64 of every image plus the typed
words, and a refusal is said in the status line, e.g. "Screenshot 2026-12-27 at 09.14.png does not fit: a new task
carries about 1.5 MB of images with its words. Use a smaller or cropped screenshot." While a file is dragged over the
box, it gets a dashed outline and the status line says "Drop the image here to add it." A file dropped anywhere else on
the page is never opened by the browser; the status line says "Drop images on the box under “What do you want?”". The
same check runs again on submit. Without script the control is absent and the form sends words.

## Code Examples

```python
# engine/engine/attachments.py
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
```

```python
# engine/engine/models.py  (added near FlowInput; FlowInput gains one field, no other model changes)
class Image(BaseModel):
    name: str
    type: str  # image/png, image/jpeg, image/gif, image/webp: what `attachments.kind_of` found
    data: str  # base64


class FlowInput(BaseModel):
    # … existing fields unchanged …
    answer_note: str = ""  # what the person said with it, for the step that runs again
    images: list[Image] = Field(default_factory=list)  # what an action's `images` input carried; `flow_start` keeps them
```

```python
# engine/engine/actions.py  (in plan(), the loop over the inputs: one more branch after the `flag` one)
            elif value_in and i.type == attachments.KIND:
                try:
                    attachments.parse(value_in)
                except ValueError as e:
                    refused = f"{i.label}: {e}"
# … and the Plan it returns carries image_room: attachments.room(<the start act would build>, settings.temporal) when
# the action has an `images` input, else 0; shown by the API's plan read, the CLI's `plan` and the Desk's data-room
```

```python
# engine/engine/actions.py  (act(): the whole body from `target =` to the return)
    target = factory_targets.BY_KEY[checked.target]
    images: list[Image] = []
    given = dict(checked.given)
    for i in checked.inputs:  # the bytes go in the start's input; the run's data holds names, types and sizes
        if i.type == attachments.KIND and given.get(i.name):
            images = attachments.parse(given[i.name])
            given[i.name] = attachments.summary(images)
    data = {**(extra or {}), "action": action, "target": target.key, **({target.data: subject} if subject else {}),
            **{k: v for k, v in given.items() if v}}
    start = FlowInput(ref=ref.model_copy(update={"process": checked.flow}), target=target.key, subject=subject,
                      who=who, person=person, trigger="manual", data=data, depth=depth, images=images)
    if images and await attachments.over(start, settings.temporal) > 0:
        raise ops.OpError(attachments.too_big(images, checked.image_room))
    try:
        workflow_id = await flow_acts.start_flow(client, start, key or workflow_key(checked), once=bool(key))
    except RPCError as e:
        if e.status == RPCStatusCode.ALREADY_EXISTS:
            raise ops.OpError(f"a run of {checked.flow} on {subject} is already starting") from None
        raise
    ops.log_action(settings, who, ACTIONS_LOG, f"{project_id}/{action}" + (f"/{subject}" if subject else ""), None,
                   {"flow": checked.flow, "workflow": workflow_id, "given": given})
    if refused := await flow_acts.started(client, workflow_id):
        raise ops.OpError(f"{checked.flow} did not start: {refused}")
    made = await asyncio.to_thread(factory_runlog.of_workflow, workflow_id)
    return Acted(plan=checked, workflow_id=workflow_id, run=made.id if made else "")
```

```python
# engine/engine/activities/flows.py  (flow_start's go(): right after factory_starts.begin has recorded the run, before
# anything else; an OSError here fails the start like any other error of this activity)
            attachments.keep(run.id, inp.images)
```

```python
# runtime/factory_runtime/temporal/settings.py  (beside BLOB_SIZE_WARN; TemporalSettings gains error_bytes, read from
# <prefix>ERROR_BYTES like warn_bytes, and checked >= 1 with them)
BLOB_SIZE_ERROR = 2 * 1024 * 1024  # source: Temporal server dynamic config `limit.blobSize.error`, default 2 MiB
    error_bytes: int = BLOB_SIZE_ERROR  # the most one payload may be before the server refuses it
```

```python
# plugins/factory/sfactory/outputs.py
def given(run_id: str) -> Path:
    """What the run was started with, kept with it (the `images` of its start): no step's folder, which is `<step>-<n>`."""
    return root() / run_id / "given"
```

```python
# plugins/factory/sfactory/sdlc.py
ACTION_INPUT_TYPES = ("text", "long", "choice", "flag", "images")  # flag: ticked ("yes") or not (""); images: pictures sent with the action (engine/attachments.py), at most one per action
INPUT_KINDS = ("from", "template", "source", "path", "data", "decision", "images")  # besides plain text
```

```python
# plugins/factory/sfactory/flow.py  (the three tables gain one row each; `_copy_images` has the signature of every row)
_VALUE row:    "images": lambda project, run, folder, item: str(folder / "images"),
_ABOUT row:    "images": lambda item: " (the pictures the person added with the ask: open each file; an empty folder when none were given)",
_PREPARE row:  "images": _copy_images,


def _copy_images(project: sdlc.Project, run: runlog.Run, item: Any, name: str, target: Path) -> str:
    """The images the run was started with (`outputs.given`), copied into the step's inputs folder; an empty folder when
    none were given. Every execution of the run and a person's own session find the same ones."""
    target.mkdir(parents=True, exist_ok=True)
    kept = outputs.given(run.id) / "images"
    for file in sorted(kept.iterdir()) if kept.is_dir() else ():
        shutil.copyfile(file, target / file.name)
    return ""
```

```toml
# plugins/factory/sdlc/catalog.toml  ([actions."task.capture"] inputs)
inputs = [
  { name = "ask", label = "What do you want?", type = "long", required = true, help = "in your own words; you approve the drafted task before it is made" },
  { name = "images", label = "Images", type = "images", help = "screenshots or pictures the drafting agent reads with your words; they are not added to the task itself" },
]
```

```json
// plugins/factory/sdlc/flows/task-intake.json  (the draft step; revise-draft gets the same "images" input)
    {"id": "draft", "block": "factory:draft-task", "description": "Draft the task",
     "inputs": {"backlog": {"from": "gather", "file": "backlog.md"}, "images": {"images": true}}, "makes": ["draft.json"]},
```

```python
# plugins/factory/sfactory/ui/form.py  (a design-system part; its styles join FORM_CSS, its behaviour ui/html.py JS;
# `from . import fmt` joins the imports)
@dataclass(frozen=True)
class ImagesState:
    """What the part shows drawn on the server: nothing on a real page (the script adds rows); a sample's images and
    drop target, so a look sees the states the script makes, from the same markup."""
    added: tuple[tuple[str, str], ...] = ()  # (name, thumbnail src from 'self')
    dropping: bool = False


def _row(name: str, src: str) -> str:
    """One added image: thumbnail, name, Remove. The `<template>` the script clones is this row, empty."""
    return (f'<li class="images-row"><img class="images-thumb" src="{ui.e(src)}" alt="">'
            f'<span class="images-name">{ui.e(name)}</span>'
            '<button type="button" class="images-remove secondary">Remove</button></li>')


def images_field(name: str, label: str, help: str, room: int, types: Sequence[str],
                 shown: ImagesState = ImagesState()) -> str:
    """An `images` input: label, help (the given help, then how to add one and the room in MB), a small "+", a status
    line and the list of added images. One hidden field holds the value. The script (ui JS) adds from pick, from a drop
    on the form's words box (its textarea, named by its label in what it says) and from a paste into it, through one
    path; clones `_row` from the part's `<template>` for each; sets the part's `dropping` class while a file is dragged
    over; checks each against `room` (base64 bytes, with the typed words); and catches a file dropped elsewhere on the
    page. Without script the control is absent and the form still sends words."""
    how = (f"{help.rstrip('.')}. Add one with +, or drop or paste it on the box. "
           f"Up to about {fmt.size(room * 3 // 4)} in all.")
    say = "Drop the image here to add it." if shown.dropping else ""
    return field(label, (
        f'<div class="images-field{" dropping" if shown.dropping else ""}" data-images data-room="{room}" '
        f'data-types="{ui.e(",".join(types))}">'
        f'<input type="hidden" name="{ui.e(name)}" value="">'
        '<button type="button" class="images-add" aria-label="Add an image">+</button>'
        f'<input type="file" class="images-pick" accept="{ui.e(",".join(types))}" multiple hidden>'
        f'<span class="note" role="status" aria-live="polite" data-images-say>{ui.e(say)}</span>'
        f'<template>{_row("", "")}</template>'
        f'<ul class="images-list">{"".join(_row(n, src) for n, src in shown.added)}</ul></div>'), help=how)
```

```python
# engine/engine/desk/act_pages.py  (input_html(i, value, room=0, shown=ui_form.ImagesState()) gains the first branch,
# after `label` is set; every caller passes p.image_room, and only a sample passes `shown`)
    if i.type == attachments.KIND:
        return str(ui_form.images_field(f"in.{i.name}", label, i.help, room, sorted(attachments.SIGNATURES), shown))
```

```python
# engine/engine/desk/preview.py  (the looks are served with the Desk's own policy, so a thumbnail the Desk allows is
# allowed in a look, and one it refuses is refused there too)
def policy(target: str) -> str:
    path = urlsplit(target).path
    return (report_page.HOST_CSP if path in ("/sample/report", "/kept")
            else server.HEADERS["Content-Security-Policy"])
```

## Principles

- principles.reuse: The `task.capture` action and `task-intake` flow, the step inputs tables (`INPUT_FORMS`, `closed.covering`), the declared `outputs` place, the runtime's Temporal settings and data converter, `fmt.size`, the design system's form parts and the first build's screen are used; a new input form and a new action input type are added because none of text, data or source can hold binary files.
- principles.a-flow: The capture is still the one action starting the flow; `flow_start`, the run's first activity, keeps the images; the draft step reads them as a step input; no special path in the engine and no workflow change.
- principles.generic: Any flow's step may take `{"images": true}`; any action may declare one `images` input (the check refuses a second); no project is named.
- principles.root-cause: The first build's trouble was a store beside the run and a sweep racing it; here the run's own input and its own folder are the only homes, so the class (a second owner of the bytes) cannot recur, and every execution of the run finds the same images.
- principles.simple: No new store, sweep, endpoint, workflow change or setting of the Desk; one module (`attachments`), one input form, one model field, one design-system part.
- principles.prior-art: GitHub and Slack composers for the screen (pick, drop, paste); Temporal's payload limit and the runtime's converter for the carrier; the first build for what failed.
- principles.scales: Any number of images, runs, steps and actions: a flow declares the input, a catalog row declares the action input, every row of `_PREPARE` has the same signature.
- principles.a-setting: The server's error size is the runtime's `TemporalSettings.error_bytes`, set like `warn_bytes` from the environment with the server's default; no other setting.
- principles.one-owner: `attachments` owns type, size, names, the kept files and the summary; `outputs.given` owns the run folder's path; the runtime owns Temporal's size facts; Temporal's history owns the start's bytes.
- principles.one-pattern: The control is a design-system part (`ui.form.images_field`, its styles in `FORM_CSS`, its behaviour in the shared ui script) with a `/design` sample, used by `input_html` on every form that shows an `images` input; one row markup (`_row`) drawn on the server for a sample and cloned by the script; the Desk keeps one CSP, which the look preview sends too.
- principles.decision-first: The page keeps the words first; the added row sits under the box and carries only thumbnail, name and Remove.
- principles.no-magic-values: The size limit is a probe (the start as the runtime's converter encodes it) against the server's own error size, declared once in the runtime with its source; the type is read from the bytes; no timeout, no sweep.
- principles.code-over-agent: Checking, summarising, keeping and copying the files are code; the agent only reads and drafts.

## Constraints & Verification

- New names: `engine/engine/attachments.py` and its functions, `outputs.given`, `flow._copy_images`, `ui.form.images_field`, `ui.form.ImagesState`, `assets.SAMPLE_PICTURE`, `Plan.image_room`, `TemporalSettings.error_bytes`. `plugins/` never imports `engine` (stdlib only): the engine writes the run's folder (`attachments.keep`), the plugin only copies it.
- `FlowWorkflow` is unchanged: no new activity call, argument or patch. The only new field is `FlowInput.images`, defaulted, so histories recorded before decode as before.
- Errors: unparseable or wrong-type image → plan refuses with the input's label and the image's name; start over the limit → `OpError` with `attachments.too_big`'s words; run started with no images → the step's `images` folder is empty and the context says so; an unreadable `--image` path → refused naming the path.
- No bytes in the run log, action log, run page or environment (`data["images"]` is the summary). The images are written only into `outputs/<run>/given/images/` and the inputs folders of the steps that declare them. No `stores.py` entry, no sweep, no `time.sleep`.
- Screen: without an image added, the page gains only the images control (label, help, "+"); the words box, notes and buttons are as before. The row wraps and is never above the main action; the drop target is shown by a dashed outline and the words "Drop the image here to add it." (not colour alone); a file dropped elsewhere is never opened by the browser; every control is at least tap-size; the page works without script (words only).
- The Desk's one CSP header gains `img-src 'self' blob:`; nothing else in it changes. The preview sends that same header for every sample but the report's, so a look is judged under the Desk's policy; a sample's thumbnails come from `'self'` (`/sample-picture.svg`, `assets.SAMPLE_PICTURE`), never `data:`.
- The added-image row has one owner: `ui.form._row`, drawn on the server for a sample and cloned from the part's `<template>` by the script.

## Testing Approach

| # | Test | File | Tier | Description |
|---|---|---|---|---|
| 1 | `attachments` contract | `engine/tests/test_attachments.py` | unit | Each signature accepted; a RIFF that is not WebP (a WAV) refused; bytes whose name says `.jpg` but are PNG stored as `image/png`; non-base64 refused; a list with one good and one bad image refused whole, naming the bad one; `names` distinct after case-folding for `["shot.png", "shot.png", "shot-2.png"]`, `["Shot.PNG", "shot.png"]` and others, one per image, each with its type's suffix, and `keep` writes as many files as there were images; `summary` sizes equal `len` of the raw bytes the test built; `room` at 0, mid and above `error_bytes`; `from_files` refuses an unreadable path naming it; `keep` writes nothing for no images |
| 2 | Plan and act | `engine/tests/test_actions.py` | integration | Plan refuses a bad image with the label and name; plan's `image_room` is shown; with `error_bytes` set in the test, the room worked out by hand in a comment (`image_room * 3 // 4` raw bytes, then the formatted MB) is the string the refusal and the help hold; act with images starts with them in `FlowInput.images` and the summary in data and the action log; with `error_bytes` set small in the test, a start just over is refused with `too_big`'s words and `start_flow` is never called, one just under starts; a start with words only has empty `FlowInput.images` and no `images` key in data |
| 3 | API face | `engine/tests/test_actions.py` | integration | The API's `act` body with an `images` value gives the same start as row 2 |
| 4 | Desk face: served page and post | `engine/tests/test_backlog_engine.py` | integration | `/backlog/new` has the control's markup, label, help (the catalog's words and the how-to) and `data-room` equal to the plan's `image_room`; without images its words box, notes and buttons are those of today's page, the control the only addition; the CSP header has `img-src 'self' blob:`; a posted hidden-field value starts `task.capture` with the images; a post with words only starts as before |
| 5 | CLI face | `tests/test_backlog.py` | integration | `factory task new --ask … --image PATH` calls the engine CLI with `--image PATH`, no encoded value in argv |
| 6 | The screen in a browser | `engine/tests/test_images_browser.py` | end-to-end (runs in CI, skipped where there is no browser, as `RealBrowserTest`) | On the served new-task page: a dragover on the box sets the part's `dropping` class and the words "Drop the image here to add it."; a file added through the picker, a drop and a paste each add a row holding an `img` whose `naturalWidth > 0` (the CSP lets the blob thumbnail load), the file's name and Remove; Remove takes the row away and leaves the hidden field empty again; a too-large image is refused in the status line; a drop outside the box leaves the page in place; submit sends the value |
| 7 | The run's images reach every step that declares them | `engine/tests/test_flow_engine.py` | integration | A run started with two images: `draft` has them; a "revise" answer's `revise-draft` and a "changes" answer's `draft` have them; a resumed run's step has them; no image file exists outside `outputs/<run>/` |
| 8 | No images | `engine/tests/test_flow_engine.py` | integration | A `task.capture` run with no images: the draft step's `images` folder is empty, its context says none were given, no `given` folder |
| 9 | Old histories replay | `engine/tests/test_flow_engine.py` | integration | The kept `engine/tests/histories/flow-417.json` replays with the new code and model without a failure |
| 10 | A person's session | `engine/tests/test_discuss.py` | integration | A discussed `revise-draft` of a run started with images finds them in its inputs folder |
| 11 | The new input form in every table | `tests/test_inputs.py`, `engine/tests/test_flow_desk.py` | unit | The samples the tables demand; `_copy_images` copies the run's images and makes an empty folder when there are none; `factory sdlc check` refuses an action with two `images` inputs |
| 12 | The error size setting | `runtime/tests/test_core.py` | unit | `error_bytes` defaults to `BLOB_SIZE_ERROR` and is read from `<prefix>ERROR_BYTES` |
| 13 | Samples draw what the looks show | `engine/tests/test_desk_samples.py` | unit | `/sample/new-task` and `/design?part=images` hold two `images-row`s and the `dropping` class, drawn by `images_field` (the same row markup as its `<template>`); every `<img src>` a sample draws is answered by the preview and allowed by the policy it is sent with; `preview.policy` of a sample equals the Desk's CSP |

Reuse: the engine tests' fake client and served-desk fixture; the kept histories and their replay in
`engine/tests/test_support.py`; the browser launch of `tests/test_look_browser.py`; the first build's
`test_attachments.py` and screen tests (branch `save/754-images-first-build`) as a start.

## Looks

```toml
[[look]]
id = "new-task"
page = "/sample/new-task"
widths = [390, 1280]
schemes = ["light", "dark"]

[[look]]
id = "images-part"
page = "/design?part=images"
widths = [390, 1280]
schemes = ["light", "dark"]
```

`/sample/new-task` is the new-task page with two images added and the drop target shown; `/design?part=images` is the
part alone, empty, with two images and dropping. Both are drawn by `images_field` on the server (`ImagesState`), so a
look sees the markup the script makes; both pages answer today (the part's address shows the whole `/design` page until
the part is added).

## Implementation Checklist

1. [x] Modify `runtime/factory_runtime/temporal/settings.py`: `BLOB_SIZE_ERROR` and `TemporalSettings.error_bytes`.
2. [x] Modify `engine/engine/models.py`: `Image` and `FlowInput.images`.
3. [x] Modify `plugins/factory/sfactory/outputs.py`: `given`.
4. [x] Create `engine/engine/attachments.py` as specified.
5. [x] Modify `plugins/factory/sfactory/sdlc.py`: the action input type, the input kind and the one-per-action check.
6. [x] Modify `plugins/factory/sfactory/flow.py`: `_copy_images` and the three table rows.
7. [x] Modify `engine/engine/activities/flows.py`: `flow_start` keeps the images right after the run is recorded.
8. [x] Modify `engine/engine/ops.py`: the `images` row of `_WORDS`.
9. [x] Modify `engine/engine/actions.py`: plan check and `image_room`, act with images and the size probe, log the summary.
10. [x] Modify `plugins/factory/sdlc/catalog.toml` and `plugins/factory/sdlc/flows/task-intake.json`.
11. [x] Modify `plugins/factory/skills/draft-task/SKILL.md`: open the images in the inputs.
12. [x] Modify `engine/engine/cli.py` and `plugins/factory/sfactory/tasks/cli.py`: `--image`, paths passed on.
13. [x] Modify `plugins/factory/sfactory/ui/form.py` and `plugins/factory/sfactory/ui/html.py`: the `images_field` part with `ImagesState` and its `<template>` row, its styles and its script (pick, drop, paste, rows cloned from the template, the `dropping` class, remove, room check, drops elsewhere), reusing the first build's script with `data-room` in place of the body limit.
14. [x] Modify `engine/engine/desk/assets.py`, `engine/engine/desk/act_pages.py`, `engine/engine/desk/backlog_pages.py`, `engine/engine/desk/server.py` and `engine/engine/desk/preview.py`: the sample picture, the part on every `images` input with the room and an optional `ImagesState`, the Desk's CSP, `/sample-picture.svg` served by both, and the preview sending the Desk's CSP.
15. [x] Modify `engine/engine/desk/samples.py` and `engine/engine/desk/design_page.py`: `/sample/new-task` with two images added (one with a long screenshot name) and the drop target shown, and the `images` part on `/design` (empty, two images, dropping).
16. [x] Modify `docs/factory-sdlc.md` and `docs/designs/backlog.md`.
17. [x] Create `engine/tests/test_attachments.py` and `engine/tests/test_images_browser.py`; modify the other test files of the Files table.
18. [x] Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [x] `task.capture` has an optional `images` input in `catalog.toml`, shown and changed on Desk, API and CLI through the one action table, with the room it has (`image_room`) on each.
- [ ] A "+" opens a picker, and a file dropped on the box or pasted into it is added; the drag-over state is a dashed outline with words (look:new-task, look:images-part).
- [ ] An added image shows a thumbnail, its name and Remove; the row does not push the main action out of view at 390 and 1280 px (look:new-task, look:images-part).
- [ ] Without an image added, the new-task page gains only the images control (label, help, "+"); its words box, notes and buttons are as before (look:images-part shows the empty control; the served-page test holds the rest).
- [x] `FlowInput.images` carries the bytes; the run log's `data["images"]` and the action log hold names, types and sizes only.
- [x] The draft step's inputs folder holds the images when it starts, and so does `revise-draft` and a step run again after an answer, a resume or in a person's session; no file of them exists outside the run's `outputs` folder, and `stores.py` has no new entry.
- [x] An image of another type (checked by signature) or a start over the server's limit is refused with a message naming the image and the room in MB.
- [x] A test covers add, paste, drop, remove and send through the served screen, and the action on the Desk, API and CLI.

## Open Questions

- [ ] Screenshots can be larger than the room (about 1.5 MB of images in all, less with long words; a full-screen screenshot is often larger). Recommended: refuse on the screen when the image is added, naming it and the room, and decide later whether the screen should shrink large ones before sending, because a size change on the client is a second owner of what the agent sees.
- [ ] The images rest in the run's own outputs folder (`given/images/`) as well as in each reading step's inputs folder, not only in the draft step's, so that a revise, a "changes" answer, a resume and a discussion find them. Recommended: yes, because only the first execution of a run has the start's input, and the run's folder goes with its run, so nothing outside the run keeps them and nothing removes them.
- [x] Plugin code only copies what the engine wrote: `plugins/` stays free of `engine` imports.
- [ ] Details the build filled in where the design was silent, each in the repo's own pattern: `sdlc.input_shape_problems` accepts exactly `{"images": true}`; the part's markup carries `data-room-says` (the room as `fmt.size` says it, so the script's refusal uses the server's one formatter), its "+" is a `quiet` button and the field is `wide`; the part is hidden until its script marks it `ready` (FORM_CSS), so a page without script shows no control; `assets.SAMPLE_PICTURE_PATH` names `/sample-picture.svg` once; the engine CLI's plan lines name the images (never their base64) and the room; `factory task new --image` without `--ask` is refused; the `/design` sample's room is worked out by `attachments.room` (rule 10). Recommended: keep them.
- [ ] Details the second build filled in for the review's findings, each in the repo's own pattern: `plan` puts the images' summary in `Plan.given` (the bytes are read by `act` from what it was given), so no face echoes or keeps them; the `images` input is offered only when the chosen flow has a step that takes `{"images": true}` and does not `coalesce` (`sdlc.images_refusal`), and `factory sdlc check` refuses binding such an action to any other flow (`sdlc.images_binding_problems`); `actions.start_input` is the one builder of the start (`act`, `actions.room_of`, the samples); `outputs.given_images` names the folder once; `attachments.safe_name` and a file-name limit asked of the disk make every kept name safe; `attachments` owns the screen's words (`ui.form.ImagesWords`, passed as `data-says-*`), worded for any action, and the help names the box only when the form has one; a refusal is marked on the status line (`.note.refused`, a sign and the attention background), and one pass says every file it refused. Recommended: keep them.
- [x] The images travel by value in the start (`FlowInput.images`), so Temporal's history holds them while the run waits, and a `coalesce`d flow takes none: a departure from the practice's "pass a reference", kept as the principal chose (the ask says they travel in the start request and nothing outside the run holds them). Writing them before the run exists needed a sweep that raced the run, and a failed start left files nothing owned. The room (`image_room`) keeps a start well under the server's error size.
