# #754: A new task can carry images (screenshots) the drafting agent sees, added in the new-task box

**Design:** drafting

## Description

The new-task screen takes only words, so a person who has a screenshot cannot give it to the agent that drafts the task.
The screen gets a small "+" and a drop target on its box; the images travel in the start request of `task.capture` (the
flow run's own input, in Temporal's record), the run log records only that they were given (names, types, sizes), and
the draft step has them written into its own inputs folder when it starts. Nothing outside the run holds them, so
nothing sweeps them. The first build (branch `save/754-images-first-build`) is reused for the screen only.

## Files to Create/Modify

| # | File | Action | Description |
|---|---|---|---|
| 1 | `engine/engine/attachments.py` | Create | The one owner of an image's rules: parse the `images` value, check type (by signature), count and size, read files for the CLI, the run-record summary, the room a request has |
| 2 | `engine/engine/models.py` | Modify | `Image`; `FlowInput.images`, `FlowStepInput.images`, `FlowNext.images` |
| 3 | `engine/engine/actions.py` | Modify | `plan` checks an `images` input; `act` starts the flow with the images in its input and their summary in the run's data; the action log keeps the summary |
| 4 | `engine/engine/workflows/flow.py` | Modify | Hand the start's images to the steps that ask for them (`FlowNext.images`), versioned with `workflow.patched` |
| 5 | `engine/engine/activities/flows.py` | Modify | `flow_next` says a step wants images; `flow_begin` and `flow_exec` pass them to the flow code |
| 6 | `engine/engine/discuss.py` | Modify | Its `prepare_inputs` call passes no images (a person's own session has none) |
| 7 | `engine/engine/cli.py` | Modify | `--image FILE` (repeatable) on `act` and `plan` |
| 8 | `engine/engine/ops.py` | Modify | The `images` row of `_WORDS` and the form's reading of an `images` input |
| 9 | `engine/engine/desk/act_pages.py` | Modify | `images_html`: the "+", the hidden field, the list of added images |
| 10 | `engine/engine/desk/backlog_pages.py` | Modify | The new-task page's CSS and script for pick, drop, thumbnail, remove |
| 11 | `engine/engine/desk/server.py` | Modify | The new-task page alone may show `blob:` images (its CSP) |
| 12 | `engine/engine/desk/samples.py` | Modify | The "/design" sample of the image control (a new component gets one) |
| 13 | `plugins/factory/sfactory/sdlc.py` | Modify | `ACTION_INPUT_TYPES` gains `images`; `INPUT_KINDS` gains `images` |
| 14 | `plugins/factory/sfactory/flow.py` | Modify | The `images` input form in `_VALUE`, `_PREPARE`, `_ABOUT`; `prepare_inputs` and `begin` take the images; `wants_images` |
| 15 | `plugins/factory/sdlc/catalog.toml` | Modify | `task.capture` asks for `images` (optional) |
| 16 | `plugins/factory/sdlc/flows/task-intake.json` | Modify | The draft and revise-draft steps take `images` as an input |
| 17 | `plugins/factory/skills/draft-task/SKILL.md` | Modify | Grants: the agent opens each image in its inputs folder and reads it with the ask |
| 18 | `plugins/factory/sfactory/tasks/cli.py` | Modify | `factory task new --ask … --image FILE` |
| 19 | `docs/factory-sdlc.md` | Modify | The `images` action input and the `images` input form |
| 20 | `docs/designs/backlog.md` | Modify | "A task from your words" says images and where they live |
| 21 | `engine/tests/test_attachments.py` | Create | The contract of `attachments` |
| 22 | `engine/tests/test_actions.py` | Modify | Plan refuses, act starts with images, log holds the summary only |
| 23 | `engine/tests/test_backlog_engine.py` | Modify | The served screen: control present, add/remove/send through a browser-less contract plus the form post |
| 24 | `engine/tests/test_flow_desk.py` | Modify | A sample of the new input form |
| 25 | `tests/test_inputs.py` | Modify | A sample of the new input form in the tables |
| 26 | `tests/test_backlog.py` | Modify | `factory task new --ask --image` reaches `task.capture` |
| 27 | `engine/tests/test_flow_engine.py` | Modify | A run started with images has them in the draft step's inputs folder, and none outside the run |

Rules files this build changes: items 15, 16 and 17 (the action's inputs, the flow, the draft skill's reading). No
`stores.py` change: the images land in the run's own inputs folder, inside the declared `outputs` place ("with its
run"), so no state-folder entry is added.

## Technical Design

**Flow of an image.** Desk form / API body / CLI file → `actions.plan` (checked by `attachments.parse`) → `actions.act`
builds `FlowInput(images=…, data["images"]=summary)` → Temporal history (the run's input) → `flow_next` says the next
step wants images → the workflow puts them on that step's `FlowStepInput` → `flow_begin`/`flow_exec` → `prepare_inputs`
writes them into `<outputs>/<run>/<step>.<n>.in/images/` → the agent reads the files named in its context. A run started
again after a failure or a "changes" answer finds them in the same history: nothing was kept elsewhere, so nothing is lost
or swept, and the folder goes with its run.

**Agent step judgment.** Only the draft (and its revision) reads the images and the words: judgment. Receiving, checking
type and size, summarising for the record, writing the files are code (`attachments`, the `images` input form).

**Prior art read.** The first build (`save/754-images-first-build`: its screen, and why its own folder plus a sweep
failed); Temporal's payload limit; GitHub's and Slack's composers (a small attach control beside the box, a chip list
under it, a drop outline with words). Taken: the composer shape. Left: upload-then-reference stores, which need an owner
that deletes.

| Decision | Choice | Rationale |
|---|---|---|
| Where the bytes live | `FlowInput.images` (Temporal history), copied into the step's inputs folder at its start | The run's own input; follows the run, nothing to remove (`principles.one-owner`, no new store) |
| What the run log keeps | `data["images"]` = JSON of `{name, type, size}` | Rule 12 and the ask: the record shows that images were given, not the images |
| How a step gets them | A new input form `{"images": true}`, one row in each table keyed by `INPUT_FORMS` | The existing mechanism for what a step is given (`principles.reuse`); a flow chooses which step reads them |
| How the workflow knows | `FlowNext.images` computed by `flow.wants_images(entry)` | Code decides from the step's declared inputs; no step id hard-coded |
| Type check | By the file's signature (PNG, JPEG, GIF, WebP), never the declared type alone | The declared type is a claim |
| Size limit | Derived: Temporal's blob limit minus the rest of the encoded `FlowInput` | `principles.no-magic-values`: the signal is the limit of the system that carries it; 2 MiB is its documented default (source comment) |
| Count | No separate cap: the size room is the cap | One limit, not two |
| Face | One action input of type `images` on `task.capture` | Rule 12: Desk, API and CLI read the same table; the CLI turns files into the same value |
| Session-run flows | `prepare_inputs` writes an empty folder; context says none were given | A person's own session has no start request |

**The `images` value.** A JSON list of `{"name", "type", "data"}` (data is base64) as one string, as every action input
is a string. The Desk's hidden field and the API body carry it; the CLI builds it from files.

## Code Examples

```python
# engine/engine/attachments.py
"""The images a start carries: one owner of what is accepted, how it is read, and what the record says of them.

An action input of type `images` is a JSON list of {"name", "type", "data"} (base64). The bytes travel in the flow's
start request (`FlowInput.images`); the run log holds only `summary`. Nothing here writes a file: the step that is
given them does, into its own inputs folder (sfactory/flow.py `_prepare_images`).
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from engine.models import Image

KIND = "images"  # the action input type and the input form
# source: Temporal server dynamic config `limit.blobSize.error`, default 2 MiB: the most one payload (here the encoded
# FlowInput, which holds the images) may be before the server refuses the start
BLOB_LIMIT = 2 * 1024 * 1024
# each type is told by its first bytes (the signature), the way a browser or `file` tells it
SIGNATURES: Mapping[str, tuple[bytes, ...]] = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/gif": (b"GIF87a", b"GIF89a"),
    "image/webp": (b"RIFF",),  # with WEBP at byte 8, checked in `kind_of`
}
EXTENSIONS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
SUFFIX = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}


def kind_of(raw: bytes) -> str:
    """The image type the bytes are, by signature; "" when none of the accepted ones."""
    for kind, heads in SIGNATURES.items():
        if any(raw.startswith(h) for h in heads) and (kind != "image/webp" or raw[8:12] == b"WEBP"):
            return kind
    return ""


def parse(value: str) -> list[Image]:
    """The images an `images` input holds; ValueError says what is wrong, in the words a person reads."""
    if not value.strip():
        return []
    try:
        got = json.loads(value)
    except ValueError:
        raise ValueError("the images are not a list of {name, type, data}") from None
    if not isinstance(got, list):
        raise ValueError("the images are not a list of {name, type, data}")
    images: list[Image] = []
    for item in got:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not isinstance(item.get("data"), str):
            raise ValueError("each image needs a name and its data")
        name = Path(item["name"]).name or "image"
        try:
            raw = base64.b64decode(item["data"], validate=True)
        except (binascii.Error, ValueError):
            raise ValueError(f"{name}: its data is not base64") from None
        kind = kind_of(raw)
        if not kind:
            raise ValueError(f"{name}: only PNG, JPEG, GIF and WebP images can be added")
        images.append(Image(name=name, type=kind, data=item["data"]))
    return images


def from_files(paths: Sequence[str]) -> str:
    """The `images` value for files on disk (the CLI's `--image`); ValueError when one can't be read."""
    items = []
    for p in paths:
        file = Path(p).expanduser()
        try:
            raw = file.read_bytes()
        except OSError as e:
            raise ValueError(f"{p}: {e.strerror or e}") from None
        items.append({"name": file.name, "type": EXTENSIONS.get(file.suffix.lower(), ""),
                      "data": base64.b64encode(raw).decode()})
    return json.dumps(items)


def summary(images: Sequence[Image]) -> str:
    """What the run's record says of them: names, types and sizes, never the bytes."""
    return json.dumps([{"name": i.name, "type": i.type, "size": len(base64.b64decode(i.data))} for i in images])


def room(rest_bytes: int) -> int:
    """How many bytes of encoded images a start may carry when the rest of its encoded input takes `rest_bytes`."""
    return max(0, BLOB_LIMIT - rest_bytes)


def names(images: Sequence[Image]) -> list[str]:
    """One file name per image, unique and with the extension its type needs (two screenshots share a name)."""
    seen: dict[str, int] = {}
    out = []
    for i in images:
        stem = Path(i.name).stem or "image"
        seen[stem] = seen.get(stem, 0) + 1
        out.append(f"{stem}{'' if seen[stem] == 1 else f'-{seen[stem]}'}{SUFFIX[i.type]}")
    return out
```

```python
# engine/engine/models.py  (added near FlowInput; FlowInput, FlowStepInput and FlowNext each gain one field)
class Image(BaseModel):
    name: str
    type: str  # image/png, image/jpeg, image/gif, image/webp: what `attachments.kind_of` found
    data: str  # base64


class FlowInput(BaseModel):
    # … existing fields unchanged …
    answer_note: str = ""  # what the person said with it, for the step that runs again
    images: list[Image] = Field(default_factory=list)  # what an action's `images` input carried; the run's own input


class FlowStepInput(BaseModel):
    # … existing fields unchanged …
    discussed: bool = False  # a person's own session did the step's work (engine/discuss.py): `flow_check` asks for its files
    images: list[Image] = Field(default_factory=list)  # with a step that `wants_images`: the start's, for its inputs folder


class FlowNext(BaseModel):
    # … existing fields unchanged …
    images: bool = False  # this step has an `images` input: the workflow hands it the start's images
```

```python
# engine/engine/actions.py  (in plan(), the loop over the inputs: one more branch after the `flag` one)
            elif value_in and i.type == attachments.KIND:
                try:
                    attachments.parse(value_in)
                except ValueError as e:
                    refused = f"{i.label}: {e}"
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
    if images and (over := len(start.model_dump_json()) - attachments.BLOB_LIMIT) > 0:
        raise ops.OpError(f"the images are {over} bytes too large to start the run with (the limit is for the "
                          "words and the images together)")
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
# engine/engine/activities/flows.py  (flow_next: the FlowNext it returns for a step gains `images`; shown is the line
# that builds it from the same entry the other step facts come from)
                images = nxt["state"] == "step" and factory_flow.wants_images(project, nxt["step"])
                # … and the returned FlowNext(state="step", …) is given images=images
```

```python
# engine/engine/workflows/flow.py  (_drive: where `this` is built from the step, after `nxt` is read)
            this = step_in.model_copy(update={
                "step": nxt.step, "attempt": nxt.attempt,
                # a run begun before this field goes on without it: its history has no images to hand over
                "images": inp.images if nxt.images and workflow.patched("step-images") else []})
```

```python
# plugins/factory/sfactory/sdlc.py
ACTION_INPUT_TYPES = ("text", "long", "choice", "flag", "images")  # flag: ticked ("yes") or not (""); images: pictures sent with the action (engine/attachments.py)
INPUT_KINDS = ("from", "template", "source", "path", "data", "decision", "images")  # besides plain text
```

```python
# plugins/factory/sfactory/flow.py  (the three tables gain one row each; `wants_images` and `_prepare_images` are new)
_VALUE row:    "images": lambda project, run, folder, item: str(folder / "images"),
_ABOUT row:    "images": lambda item: " (the pictures the person added: open each file; they are part of the ask)",
_PREPARE row:  "images": _prepare_images,


def wants_images(project: sdlc.Project, step: str) -> bool:
    """Whether the step has an `images` input, so the workflow hands it the images the run was started with."""
    entry = next((e for e in plan(project, project_process(project, step)) if e["id"] == step), None)
    return bool(entry) and any(sdlc.input_kind(i) == "images" for i in entry.get("inputs", {}).values())


def _prepare_images(project: sdlc.Project, run: runlog.Run, item: Any, name: str, target: Path,
                    files: Sequence[tuple[str, str]] = ()) -> str:
    """The images the run was started with, written into the step's inputs folder (`target` is its `images` folder);
    an empty folder when none were given. The only copy outside Temporal's record, and it goes with the run."""
    import base64

    target.mkdir(parents=True, exist_ok=True)
    for file, data in files:
        (target / file).write_bytes(base64.b64decode(data))
    return ""
```

```python
# plugins/factory/sfactory/flow.py  (prepare_inputs: the files ride in, and reach the one form that writes them)
def prepare_inputs(project: sdlc.Project, run: runlog.Run, entry: dict[str, Any], attempt: int,
                   files: Sequence[tuple[str, str]] = ()) -> tuple[dict[str, str], str]:
    values = input_values(project, run, entry, attempt)
    if problem := unmet(project, run, entry):
        return values, problem
    for name, item in entry.get("inputs", {}).items():
        kind = sdlc.input_kind(item)
        problem = (_prepare_images(project, run, item, name, Path(values[name]), files) if kind == "images"
                   else _PREPARE[kind](project, run, item, name, Path(values[name])))
        if problem:
            return values, problem
    return values, ""
```

```toml
# plugins/factory/sdlc/catalog.toml  ([actions."task.capture"] inputs)
inputs = [
  { name = "ask", label = "What do you want?", type = "long", required = true, help = "in your own words; you approve the drafted task before it is made" },
  { name = "images", label = "Images", type = "images", help = "screenshots or pictures the agent reads with your words; they go with the run and nowhere else" },
]
```

```json
// plugins/factory/sdlc/flows/task-intake.json  (the draft step; revise-draft gets the same "images" input)
    {"id": "draft", "block": "factory:draft-task", "description": "Draft the task",
     "inputs": {"backlog": {"from": "gather", "file": "backlog.md"}, "images": {"images": true}}, "makes": ["draft.json"]},
```

```python
# engine/engine/desk/act_pages.py  (input_html gains the first branch; images_html is new)
def images_html(i: Any, label: str, room: int) -> str:
    """An `images` input: a small "+" beside the box and a row of what was added (thumbnail, name, Remove); one hidden
    field holds the value, desk.js fills it. Without script the control is absent and the form still sends words."""
    types = ",".join(sorted(attachments.SIGNATURES))
    return (f'<div class="images-field" data-images data-room="{room}" data-types="{e(types)}">'
            f'<input type="hidden" name="in.{e(i.name)}" value="">'
            f'<button type="button" class="images-add" aria-label="Add an image">+</button>'
            f'<input type="file" class="images-pick" accept="{e(types)}" multiple hidden>'
            '<span class="note" role="status" aria-live="polite" data-images-say></span>'
            '<ul class="images-list"></ul></div>')
```

## Principles

- principles.reuse: The `task.capture` action and `task-intake` flow, the step inputs tables (`INPUT_FORMS`, `closed.covering`), the declared `outputs` place and the first build's screen are used; a new input form and a new action input type are added because none of text, data or source can hold binary files.
- principles.a-flow: The capture is still the one action starting the flow; the draft step reads the images as a step input; no special path in the engine.
- principles.generic: Any flow's step may take `{"images": true}`; any action may declare an `images` input; no project is named.
- principles.root-cause: The first build's trouble was a store beside the run and a sweep racing it; here the run's own input and inputs folder are the only homes, so the class (a second owner of the bytes) cannot recur.
- principles.simple: No new store, sweep, endpoint or setting; one module (`attachments`), one input form, one workflow field.
- principles.prior-art: GitHub and Slack composers for the screen; Temporal's payload limit for the carrier; the first build for what failed.
- principles.scales: Any number of images, runs, steps and actions: a flow declares the input, a catalog row declares the action input.
- principles.a-setting: None needed: the limit is Temporal's, and the types are the ones models read.
- principles.one-owner: `attachments` owns type, size and summary; `flow._prepare_images` owns the written files; Temporal's history owns the bytes.
- principles.one-pattern: The control is a design-system part ("+" button, note, list) with a `/design` sample.
- principles.decision-first: The page keeps the words first; the added row sits under the box and carries only thumbnail, name and Remove.
- principles.no-magic-values: The size room is Temporal's limit minus the encoded rest of the request (a derived value, source cited); the type is read from the bytes; no timeout, no sweep.
- principles.code-over-agent: Checking, summarising and writing the files are code; the agent only reads and drafts.

## Constraints & Verification

- New names: `engine/engine/attachments.py` and its functions, `flow.wants_images`, `flow._prepare_images`. `plugins/` never imports `engine` (stdlib only): `prepare_inputs` and `_prepare_images` take `files`, a list of `(file name, base64 data)` pairs that the engine activity builds with `attachments.names`.
- Errors: unparseable or wrong-type image → plan refuses with the input's label and the reason; start over the limit → `OpError` naming the excess; run started with no images → draft step's folder is empty and the context says so; a run begun before `step-images` goes on without images.
- No bytes in the run log, action log, run page or environment (`data["images"]` is the summary). Never write images anywhere outside the step's inputs folder. No `stores.py` entry, no sweep, no `time.sleep`.
- Screen: no change when no image is added; the row wraps and is never above the main action; drop target is shown by an outline and the words "Drop the image here to add it." (not colour alone); every control is at least tap-size; the page works without script (words only).
- The Desk CSP change is for the new-task page only.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | Signature, base64, summary, room, unique names | `engine/tests/test_attachments.py` | unit | Contract of `attachments` |
| 2 | Plan refuses bad images; act starts with them; action log and run data hold the summary only | `engine/tests/test_actions.py` | engine | Uses the existing fake Temporal client |
| 3 | The served new-task page has the control, hidden field and CSP; a posted value starts `task.capture` with images | `engine/tests/test_backlog_engine.py` | engine (served page) | Add, remove (value empty again) and send |
| 4 | The action on all three faces | `engine/tests/test_actions.py`, `engine/tests/test_backlog_engine.py`, `tests/test_backlog.py` | engine/unit | Desk post, API `act` body, `factory task new --image` give the same start |
| 5 | The draft step's inputs folder holds the images, none elsewhere | `engine/tests/test_flow_engine.py` | engine | A run started with two images; a rerun finds them |
| 6 | The new input form is in every table | `tests/test_inputs.py`, `engine/tests/test_flow_desk.py` | unit | The samples the tables demand |

Reuse: the engine tests' fake client and served-desk fixture; the first build's `test_attachments.py` and screen tests
(branch `save/754-images-first-build`) as a start.

## Looks

```toml
[[look]]
id = "new-task"
page = "/backlog/new"
widths = [390, 1280]
schemes = ["light", "dark"]
```

## Implementation Checklist

1. Create `engine/engine/attachments.py` as specified.
2. Modify `engine/engine/models.py`: `Image` and the three fields.
3. Modify `plugins/factory/sfactory/sdlc.py`: the action input type and the input kind.
4. Modify `plugins/factory/sfactory/flow.py`: `wants_images`, `_prepare_images`, the table rows, `prepare_inputs` and `begin` taking images.
5. Modify `engine/engine/activities/flows.py`: `FlowNext.images`; pass the step's images to `begin` and `_execute`.
6. Modify `engine/engine/workflows/flow.py`: hand the images to the step, patched.
7. Modify `engine/engine/discuss.py`: keep its call as it is with no images.
8. Modify `engine/engine/ops.py`: the `images` row of `_WORDS`.
9. Modify `engine/engine/actions.py`: plan check, act with images, log the summary.
10. Modify `plugins/factory/sdlc/catalog.toml` and `plugins/factory/sdlc/flows/task-intake.json`.
11. Modify `plugins/factory/skills/draft-task/SKILL.md`: open the images in the inputs.
12. Modify `engine/engine/cli.py` and `plugins/factory/sfactory/tasks/cli.py`: `--image`.
13. Modify `engine/engine/desk/act_pages.py`, `engine/engine/desk/backlog_pages.py`, `engine/engine/desk/server.py` and `engine/engine/desk/samples.py`: the control, script, CSP and sample, reusing the first build's script with `data-room` in place of the body limit.
14. Modify `docs/factory-sdlc.md` and `docs/designs/backlog.md`.
15. Create `engine/tests/test_attachments.py`; modify the other test files of the Files table.
16. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [ ] `task.capture` has an optional `images` input in `catalog.toml`, shown and changed on Desk, API and CLI through the one action table.
- [ ] A "+" opens a picker and a dropped file is added; the drag-over state is an outline with words (look:new-task).
- [ ] An added image shows a thumbnail, its name and Remove; the row does not push the main action out of view at 390 and 1280 px (look:new-task).
- [ ] The new-task page without images is unchanged.
- [ ] `FlowInput.images` carries the bytes; the run log's `data["images"]` and the action log hold names, types and sizes only.
- [ ] The draft step's inputs folder holds the images when it starts; no file of them exists outside the run's `outputs` folder, and `stores.py` has no new entry.
- [ ] An image of another type (checked by signature) or a start over the limit is refused with a message.
- [ ] A test covers add, remove and send through the served screen and the action on the Desk, API and CLI.

## Open Questions

- [ ] Screenshots can exceed 2 MiB. Recommended: refuse with the excess named for now, and decide later whether the screen should shrink large ones before sending, because a size change on the client is a second owner of what the agent sees.
- [x] Plugin code takes `(file name, base64)` pairs, built by the engine activity: `plugins/` stays free of `engine` imports.
