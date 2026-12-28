# #812: New-task images travel by reference, never as bytes in Temporal history; and 754's three open findings

**Design:** approved

## Description

Task 754 sends a new task's images as base64 inside `FlowInput`, so the start event, the `flow_start` activity input and
a `behind` continue-as-new each hold up to about 2 MiB in Temporal's history, next to the server's payload error limit
(`workflows.bounded-history`). The fix: `act` writes each image once, when the start is accepted, into the engine's file
store; `FlowInput` carries only a reference (name, type, size, file and the store folder); `flow_start` moves the files
into the run's own outputs folder; the steps that declare `{"images": true}` read them from there, and a missing or
unreadable file stops the step with its reason. The size limit becomes the engine setting `image_bytes` (derived
default), seen and changed in the Desk, API and CLI by the engine-settings machinery that already serves every
`engine.toml` key. The same change closes 754's three minor findings (Desk body limit, the refused look of the images
part, a test for `images_refusal` through a called flow).

## Files to Create/Modify

| # | File | Action | Description |
|---|---|---|---|
| 1 | `engine/engine/models.py` | Modify | `Image` becomes the reference (name, type, size, file); `FlowInput.images` holds references and `FlowInput.upload` names the staged folder; no bytes in any model |
| 2 | `engine/engine/attachments.py` | Modify | One owner of the stored images: `stage` (write at accept), `promote` (move into the run's folder, safe to run twice), `restore` (read back, verified, with the reason when not), the size and count limits from `image_bytes`; the Temporal-bound `room` and `over` are deleted |
| 3 | `engine/engine/actions.py` | Modify | `act` stages the images and starts the flow with references; `room_of` and `plan` take the room from the setting; the run's data records the references (`given_images`) |
| 4 | `engine/engine/activities/flows.py` | Modify | `flow_start` promotes the staged files into the run's folder instead of writing bytes from its input |
| 5 | `engine/engine/activities/upkeep.py` | Modify | The upkeep pass removes staged folders no open or finished start owns (a crash between staging and start) |
| 6 | `engine/engine/settings.py` | Modify | `image_bytes`: key, field with derived default, validation, reference line in the docstring |
| 7 | `engine/engine/desk/server.py` | Modify | `body_limit(settings)` derives the request body limit from the largest webhook and from what an `act` may carry; the wrong comment goes |
| 8 | `plugins/factory/sfactory/stores.py` | Modify | A `Place` for the engine's staged uploads, with what removes them |
| 9 | `plugins/factory/sfactory/outputs.py` | Modify | `uploads(upload_id)`: the one owner of the staged folder's path, beside `given_images` |
| 10 | `plugins/factory/sfactory/flow.py` | Modify | `_copy_images` reads the run's recorded references through `restore` and returns the reason when one is missing or unreadable, so the step stops visibly |
| 11 | `plugins/factory/sfactory/ui/form.py` | Modify | `ImagesState.refused`: the part draws the refused note (class `refused`, warning sign, tint, words) on the server from the same markup the script toggles |
| 12 | `engine/engine/desk/design_page.py` | Modify | `ROOM` from `EngineSettings().image_bytes`, the part's sample passes a refusal |
| 13 | `engine/engine/desk/samples.py` | Modify | The new-task sample draws the refused note |
| 14 | `engine/tests/test_attachments.py` | Modify | Stage, promote, restore, limits; the old room-from-Temporal tests are replaced |
| 15 | `engine/tests/test_actions.py` | Modify | `act` sends references and refuses over the limit and over the count |
| 16 | `engine/tests/test_flow_engine.py` | Modify | A `task.capture` start's recorded history holds only references; flow_start retry; a missing file stops the step |
| 17 | `engine/tests/test_desk.py` | Modify | The body limit follows `image_bytes` and a request over it is refused 413 |
| 18 | `engine/tests/test_desk_samples.py` | Modify | The `/design` sample shows the refused look |
| 19 | `tests/test_inputs.py` | Modify | `images_refusal` through a called flow; `_copy_images` stops on a missing file |
| 20 | `tests/test_stores.py` | Modify | The new place is declared with its owner and what ends it |

## Technical Design

**Root cause.** A start's input is the one thing Temporal records for ever; 754 put the data in it because `flow_start`
is the first activity and no run folder exists yet at `act`. The class is "big data in a workflow, activity, signal,
Update or continue-as-new payload": the fix gives big data one home outside history (a file store) and lets payloads
hold only a reference. Prior art: Temporal's own guidance (claim-check: pass a reference to external storage, "Data
Converter" docs and the large-payload sample) and the same pattern in object-store-backed queues (SQS extended client).
The Temporal data-converter variant (a codec that offloads every payload) was weighed and left: it hides which data is
big and needs a store for every payload; here one field is big.

**Flow of an image**

```
Desk/API/CLI -> act: parse + check -> attachments.stage -> uploads/<upload>/<file>   (engine file store)
                   FlowInput{ images: [ref], upload } (a few hundred bytes)  -> Temporal
flow_start (activity) -> attachments.promote -> outputs/<run>/given/images/<file>; staged folder removed
                   run data given_images = refs (JSON)
step input {"images": true} -> flow._copy_images -> attachments.restore(run) -> step inputs folder
                   missing/short file -> the problem string -> the step stops with the reason
```

| Decision | Choice | Rationale |
|---|---|---|
| Where bytes live at accept | engine file store `uploads/<upload>/` (a declared `Place`), then the run's `outputs/<run>/given/images/` | no run folder exists before `flow_start`; the run folder goes with its run (stores.OUTPUTS rule), so nothing new to sweep after it |
| The reference | `Image(name, type, size, file)` and `FlowInput.upload` | the ask's "name, type, size and where it is"; `file` is the stored name (`names()`), `upload` the folder; no absolute path, so it is the same on every machine |
| Who knows what was given | run data `given_images` (JSON of the references), written by `start_input` | the run's own record decides whether images were expected, so an empty folder is "gone", never "none given" |
| Retry safety of `promote` | check-then-act: a file already in the run's folder with the recorded size is done; a staged file is moved; neither is a permanent failure naming the file | `workflows.idempotent-activities`; a retry finds the same run and writes the same files |
| Staged files whose start never happened | upkeep removes an `uploads` folder whose marked workflow is not open (a probe of Temporal) and whose lock is not held; `act` removes it when the start is refused | no timer: the probe asks the engine; the marker is the workflow id `stage` wrote first |
| Size limit | engine setting `image_bytes` (raw bytes of images and the typed words in all), default derived | the limit is the engine's own, not Temporal's; the key is an `engine.toml` int, so the generic engine-settings read and change serve it in all three faces (rule 12) without a face-specific line; `test_every_face.py` holds it |
| Default of `image_bytes` | the largest request the drafting agent's API takes, 32 MiB (cited: Anthropic Messages API request size limit), as raw bytes after base64's 4/3: 24 MiB | no state, event or probe tells it; derived from a cited fact of the outside world, with the source in the comment (rule 10, step 4 with reason) |
| Count of images | derived: the most references whose serialized form (longest allowed name, probed from the store's file-name limit) fits Temporal's error size with the rest of the start | keeps "the payload of the largest allowed start small and fixed"; no chosen number |
| Desk body limit | `max(largest webhook, 3 x base64(image_bytes))` read from the settings per request | 3x is the worst case of form-urlencoding base64 (each of `+ / =` becomes three bytes; WHATWG urlencoded serializer); the typed words count inside `image_bytes`, as the script already counts them |
| Refused look | `ImagesState.refused` draws `<span class="note refused">` with the part's own CSS; the script keeps toggling the same class | one pattern for server and script (`principles.one-pattern`); the CSS is already in `FORM_CSS` |

Agent steps: none added or changed. The draft and revise-draft steps still read their `images` input folder; what they
judge is unchanged. Everything here is code (`principles.code-over-agent`).

### Code Examples

```python
# engine/engine/models.py  (replaces `Image`; `FlowInput` gains `upload`, `images` holds references)
class Image(BaseModel):
    """One image an action's `images` input carried, by reference: the bytes are in a file (engine/attachments.py)."""
    name: str  # what the person named it
    type: str  # image/png, image/jpeg, image/gif, image/webp: what `attachments.kind_of` found
    size: int  # raw bytes
    file: str  # the stored file's name (`attachments.names`)


class FlowInput(BaseModel):
    # ... the fields before `images` are unchanged ...
    images: list[Image] = Field(default_factory=list)  # the references of what an action's `images` input carried
    upload: str = ""  # the staged folder those files wait in until `flow_start` moves them into the run's folder
```

```python
# engine/engine/attachments.py  (the module docstring's second paragraph, and these functions, replace the byte-carrying
# `parse` result, `keep`, `room`, `over`, `too_big`, `words`; `kind_of`, `safe_name`, `names`, `from_files` and `summary`
# keep their bodies, `summary` reading `size` instead of decoding)
"""... An action input of type `images` is a JSON list of {"name", "data"} (base64). `act` writes each file once
(`stage`) and the flow carries references (`models.Image`) and the staged folder's id; `flow_start` moves the files into
the run's own folder (`promote`), and each step that declares the `images` input form gets a copy from there
(sfactory/flow.py `_copy_images`, which reads them through `restore`). No bytes are in any workflow, activity, signal,
Update or continue-as-new input. The run log holds only `summary`."""

import hashlib
import shutil

GIVEN_KEY = "given_images"  # the run data key holding the references (JSON), written by `actions.start_input`


class Decoded(NamedTuple):
    image: Image
    raw: bytes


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


def limit_problem(decoded: Sequence[Decoded], words: int, image_bytes: int, most: int) -> str:
    """Why the images and the typed words (`words` raw bytes) can't be taken, in the screen's words, or "": more than
    `image_bytes` in all, or more images than `most` (`count_room`)."""
    if len(decoded) > most:
        return TOO_MANY.format(most=most)
    if sum(d.image.size for d in decoded) + words > image_bytes:
        return TOO_BIG.format(name=max(decoded, key=lambda d: d.image.size).image.name, room=room_words(image_bytes))
    return ""


def count_room(start: FlowInput, error_bytes: int, name_max: int) -> int:
    """The most images a start may carry as references: Temporal's error size less the start serialized without images,
    over the serialized size of one reference with the longest name the store's files take (`name_max`, probed from the
    disk). A lower bound: compression only shrinks it."""
    def size(images: list[Image]) -> int:
        converter = data_converter(*(error_bytes,) * 2).payload_converter  # below the compress limit: uncompressed
        return converter.to_payloads([start.model_copy(update={"images": images})])[0].ByteSize()
    one = Image(name="n" * name_max, type="image/webp", size=2**63, file="f" * name_max)
    each = size([one, one]) - size([one])
    return max(0, (error_bytes - size([])) // each)


def stage(upload: str, workflow_id: str, decoded: Sequence[Decoded]) -> list[Image]:
    """Write each image into the staged folder `upload` (`outputs.uploads`) under its distinct file name, and return the
    references. The `workflow` marker, the id of the start that owns the folder, is written first (`sweep_uploads`)."""
    folder = factory_outputs.uploads(upload)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "workflow").write_text(workflow_id)
    files = names([d.image for d in decoded], os.pathconf(folder, "PC_NAME_MAX"))
    refs = [d.image.model_copy(update={"file": f}) for d, f in zip(decoded, files)]
    for ref, d in zip(refs, decoded):
        (folder / ref.file).write_bytes(d.raw)
    return refs


def promote(run_id: str, upload: str, images: Sequence[Image]) -> None:
    """Move the staged files into the run's own folder (`outputs.given_images`), then remove the staged folder. Safe to
    run twice: a file already there at its recorded size is done; one in neither place is a permanent failure naming it
    (ValueError, which the activity raises as non-retryable)."""
    if not images:
        return
    staged, home = factory_outputs.uploads(upload), factory_outputs.given_images(run_id)
    home.mkdir(parents=True, exist_ok=True)
    for image in images:
        target = home / image.file
        if target.is_file() and target.stat().st_size == image.size:
            continue
        source = staged / image.file
        if not source.is_file():
            raise ValueError(f"{image.name}: the image was not kept ({image.file} is in neither the staged nor the run's folder)")
        shutil.move(source, target)
    shutil.rmtree(staged, ignore_errors=True)


def restore(run_id: str, recorded: str) -> tuple[list[Path], str]:
    """The run's images as files, read from its record (`recorded`: the run data's `given_images`, "" when none were
    given) and checked against it: (the files, "") or ([], the reason a person reads naming the image). Unknown stays
    unknown: a missing or short file is a reason, never an empty list."""
    if not recorded:
        return [], ""
    home = factory_outputs.given_images(run_id)
    files = []
    for item in json.loads(recorded):
        file = home / item["file"]
        try:
            ok = file.stat().st_size == item["size"]
        except OSError as e:
            return [], f"{item['name']}: its stored image can't be read ({e.strerror or e}); add it again by starting the task anew"
        if not ok:
            return [], f"{item['name']}: its stored image is not the size recorded ({item['size']} bytes); add it again by starting the task anew"
        files.append(file)
    return files, ""
```

```python
# engine/engine/attachments.py  (added strings, beside TOO_BIG, which now reads "...may be about {room} in all..." unchanged)
TOO_MANY = "no more than {most} images can be added to one start."
```

```python
# engine/engine/settings.py  (KEYS gains "image_bytes"; the module docstring gains the reference line below; the dataclass
# gains the field; `load` gains the check beside `join_minutes`)
# docstring, after join_minutes:
# image_bytes = 25165824  # the most raw bytes of images and typed words one start may carry in all; default: 24 MiB,
#                         # the drafting agent's API request limit (32 MiB, source: Anthropic Messages API "Request
#                         # size limits") less base64's one third. Stored once in the engine's file store, never in
#                         # Temporal's history.

# the dataclass field:
    # raw bytes of images (and the words typed with them) one start carries; read at each `act`, so a change is live
    # source: Anthropic Messages API request size limit, 32 MiB; base64 carries 3 bytes in 4
    image_bytes: int = 32 * 1024 * 1024 * 3 // 4

# in `load`, after the join_minutes check:
    if "image_bytes" in raw and (type(raw["image_bytes"]) is not int or raw["image_bytes"] < 1):
        raise ValueError(f"{path}: image_bytes is a whole number of bytes, at least 1")
```

```python
# engine/engine/actions.py  (`start_input`, `room_of` and `act` replace the ones of 754; the rest of the file is unchanged)
def start_input(p: Plan, ref: FlowRef, by: Who = "cli", person: bool = True, extra: Mapping[str, str] | None = None,
                depth: int = 0, images: Sequence[Image] = (), upload: str = "") -> FlowInput:
    """The flow's start for a checked plan, started `by` whom: the one builder of what `act` sends; it changes nothing.
    The run's data holds the action, the target, the subject, what it was given (an image's summary) and the images'
    references (`attachments.GIVEN_KEY`); the bytes are in the file store, never in the start."""
    target = factory_targets.BY_KEY[p.target]
    data = {**(extra or {}), "action": p.action, "target": target.key, **({target.data: p.subject} if p.subject else {}),
            **{k: v for k, v in p.given.items() if v},
            **({attachments.GIVEN_KEY: json.dumps([i.model_dump() for i in images])} if images else {})}
    return FlowInput(ref=ref.model_copy(update={"process": p.flow}), target=target.key, subject=p.subject, who=by,
                     person=person, trigger="manual", data=data, depth=depth, images=list(images), upload=upload)


def room_of(p: Plan, settings: EngineSettings) -> Plan:
    """The plan with the room its start leaves for images (`image_room`, base64 bytes as the screen's script counts
    them), when it takes them; as it was otherwise."""
    if not any(i.type == attachments.KIND for i in p.inputs):
        return p
    return dataclasses.replace(p, image_room=attachments.room(settings.image_bytes))
```

```python
# engine/engine/actions.py  (in `act`, replacing from `images = ...` to the `start_flow` call; `plan` calls
# `room_of(made, settings)`)
    decoded = next((attachments.parse(raw) for i in checked.inputs
                    if i.type == attachments.KIND and (raw := (given or {}).get(i.name))), [])
    workflow_id = f"{ref.workflow_prefix}/{key or workflow_key(checked)}"  # the id `start_flow` will use
    upload = uuid.uuid4().hex  # names the staged folder: a new id per start, so nothing else writes there
    images: list[Image] = []
    if decoded:
        words = sum(len(v.encode()) for k, v in checked.given.items() if v and k not in attachments.names_of(checked))
        name_max = await asyncio.to_thread(attachments.name_max)
        most = attachments.count_room(start_input(checked, ref), settings.temporal.error_bytes, name_max)
        if why := attachments.limit_problem(decoded, words, settings.image_bytes, most):
            raise ops.OpError(why)
        images = await asyncio.to_thread(attachments.stage, upload, workflow_id, decoded)
    start = start_input(checked, ref, who, person, extra, depth, images, upload if images else "")
    try:
        workflow_id = await flow_acts.start_flow(client, start, key or workflow_key(checked), once=bool(key))
    except BaseException:  # refused or failed: nothing owns the staged files
        await asyncio.to_thread(attachments.discard, upload)
        raise
```

`attachments.room(image_bytes)` is `(image_bytes + 2) // 3 * 4` (base64 bytes), `attachments.name_max()` is
`os.pathconf(outputs.root(), "PC_NAME_MAX")` (the disk's own file-name limit, as `stage` uses), `attachments.names_of(plan)`
is the names of the plan's `images` inputs, and `attachments.discard(upload)` is `shutil.rmtree(outputs.uploads(upload),
ignore_errors=True)`. A start that `start_flow` refuses with `ALREADY_EXISTS` is also discarded by the clause above (the
existing `except RPCError` re-raise stays after it).

```python
# engine/engine/activities/flows.py  (replaces the `attachments.keep(run.id, inp.images)` call and its comment)
            # the start's images, staged by `act`, move into the run's own folder, once: a retry finds them there
            # and moves nothing. A file in neither place fails the start as the engine's own, with its name
            try:
                attachments.promote(run.id, inp.upload, inp.images)
            except ValueError as e:
                raise ApplicationError(str(e), non_retryable=True) from None
```

```python
# plugins/factory/sfactory/outputs.py  (beside `given_images`)
def uploads(upload: str) -> Path:
    """Images `act` staged for a start that has no run yet: `attachments.stage` writes them, `attachments.promote` moves
    them into `given_images` once `flow_start` has made the run. The one owner of the folder's name; its id is a
    generated hex string, which the caller never takes from a person."""
    return stores.place(runlog.db_path().parent, "uploads") / upload
```

```python
# plugins/factory/sfactory/stores.py  (in PLACES, with the engine's and the machine's)
    Place("uploads", "sfactory/outputs.py", "a start's staged images go as `flow_start` moves them into its run's folder "
          "(attachments.promote), or as the start is refused (attachments.discard); the engine's upkeep pass removes "
          "the folder of a start Temporal does not know (attachments.orphans)"),
```

```python
# engine/engine/activities/upkeep.py  (a step of the pass that already sweeps locks and test servers; it has the engine's
# client as `tell_waiters` does)
async def sweep_uploads(client: Client) -> int:
    """Remove the staged image folders of starts that never happened (a crash between `act`'s staging and the start).
    Each folder holds a `workflow` marker `stage` wrote first: the workflow id its start uses. A folder is left while
    its lock is held (`act` is between staging and starting) or while that workflow is open (a probe: `describe`), and
    removed otherwise: the workflow never started, or has closed having promoted or never to. Returns how many."""
    gone = 0
    for upload in attachments.staged():
        try:
            with locks.held(attachments.lock_of(upload), blocking=False):  # `act` holds it between staging and starting
                if not await attachments.start_is_open(client, upload):
                    attachments.discard(upload)
                    gone += 1
        except BlockingIOError:
            continue  # held: `act` is starting it
    return gone
```

`attachments.stage(upload, workflow_id, decoded)` writes the `workflow` marker before the files; `act` holds the lock
`attachments.lock_of(upload)` (`locks.held`) from `stage` until `start_flow` returns; `attachments.staged()` lists the
folder names under the staged place; `attachments.start_is_open(client, upload)` reads the marker and asks Temporal
whether that workflow is running (a probe, no timer). A folder whose marker is missing is removed too (nothing can own it).

```python
# engine/engine/desk/server.py  (replaces BODY_LIMIT and its comment; `_serve` reads `body_limit(settings)`)
# The most a request's body may hold, before anything says who sent it: the larger of the largest provider webhook and
# the most an `act` may carry (attachments.body_bytes: the images and typed words in all, as a form encodes them).
def body_limit(settings: EngineSettings) -> int:
    return max(max(p.payload_bytes for p in hooks.PROVIDERS.values()), attachments.body_bytes(settings.image_bytes))
```

```python
# engine/engine/attachments.py  (beside `room`)
def room(image_bytes: int) -> int:
    """The room the screen's script counts in: base64 bytes, 4 for every 3 raw."""
    return (image_bytes + 2) // 3 * 4


def body_bytes(image_bytes: int) -> int:
    """The most a request carrying `image_bytes` of images and words may weigh: base64 of them, each of its `+ / =`
    percent-encoded as three bytes when a form posts them (the WHATWG urlencoded serializer), so three times in the
    worst case."""
    return 3 * room(image_bytes)
```

```python
# engine/engine/desk/server.py  (in `Handler._serve`: the line that read BODY_LIMIT)
        if not 0 <= length <= body_limit(self.desk.load_settings()):
```

```python
# plugins/factory/sfactory/ui/form.py  (ImagesState and the part's status line; `images_field` otherwise unchanged)
@dataclass(frozen=True)
class ImagesState:
    """What the part shows drawn on the server: nothing on a real page (the script adds rows); a sample's images, drop
    target and refusal, so a look sees the states the script makes, from the same markup."""
    added: tuple[tuple[str, str], ...] = ()  # (name, thumbnail src from 'self')
    dropping: bool = False
    refused: str = ""  # a refusal's words, drawn as the script draws one (`note refused`)

# in images_field, replacing the `say = ...` line and the status-line span:
    say = shown.refused or ("Drop the image here to add it." if shown.dropping else "")
    mark = " refused" if shown.refused else ""
    # ... and the span:
        f'<span class="note{mark}" role="status" aria-live="polite" data-images-say>{ui.e(say)}</span>'
```

```python
# plugins/factory/sfactory/flow.py  (replaces `_copy_images`)
def _copy_images(project: sdlc.Project, run: runlog.Run, item: Any, name: str, target: Path) -> str:
    """The images the run was started with, copied into the step's inputs folder from the run's own folder, as the run's
    record (`given_images`) lists them; an empty folder when none were given. A missing or unreadable one is the
    problem returned, naming it, so the step stops and says why instead of going on without it."""
    target.mkdir(parents=True, exist_ok=True)
    files, problem = attachments.restore(run.id, run.data.get(attachments.GIVEN_KEY, ""))
    if problem:
        return problem
    for file in files:
        shutil.copyfile(file, target / file.name)
    return ""
```

`flow.py` is in the plugin and the engine's `attachments` lives in `engine/`; the plugin never imports the engine, so the
reading half (`restore` and `GIVEN_KEY`) moves to the plugin's `sfactory/outputs.py` as `given_images_of(run_id,
recorded)` and the engine's `attachments` imports it for `promote`. The code example above is shown in `attachments`
for the reader; the build puts `restore` in `outputs.py` (the owner of the folder's name, which the plugin already
owns) and `GIVEN_KEY` beside it, and `_copy_images` calls `outputs.restore_images(run.id, run.data.get(outputs.GIVEN_KEY,
""))`. Likewise `uploads`, `given_images` stay there, and the engine's `attachments` calls them.

The two other findings:

- `ImagesState.refused` and the sample: `design_page.images()` gains a fourth section "A file refused" with
  `ImagesState(refused=attachments.TOO_BIG.format(name="screenshot.png", room=attachments.room_words(IMAGE_BYTES)))`.
- `images_refusal` through a called flow: a test in `tests/test_inputs.py` builds a flow whose only step is a `call` of a
  flow that reads images (expected `""`), one whose called flow reads none (the refusal names the outer flow), one whose
  call cannot be resolved (`""`: unknown stays unknown, `images_refusal` returns no reason it cannot prove) and one
  whose called flow is `coalesce`.

## Principles

- principles.reuse: the engine-settings read and change (`ENGINE_SET`, `ops.set_engine_settings`) serve `image_bytes` in all three faces; `outputs.given_images`, `stores.Place`, `ImagesState` and `FORM_CSS` carry the files, the store and the refused look; a codec-based payload offloader and a new store module were weighed and left (one field is big).
- principles.a-flow: `act` still only checks and starts the flow bound to the action; the draft steps and their flow are unchanged; the files are state the flow's steps read.
- principles.generic: names no project; any flow with an `images` input form, any action with an `images` input, every OS (`os.pathconf`, `shutil`).
- principles.root-cause: the class "bytes in a payload" is removed for images by construction (`FlowInput` has no byte field, and a test reads recorded history for any base64); the Temporal-bound `room`/`over` that caused the coupling are deleted.
- principles.simple: one reference type, three functions (`stage`, `promote`, `restore`), one setting; no codec, no new service.
- principles.prior-art: Temporal's claim-check guidance and object-store-backed queues (a reference in the message, the data in a store); the data-converter offload was left, as above.
- principles.scales: any number of images up to the derived count; a new image type is a `SIGNATURES` row; a new reader of images is an `images` input.
- principles.a-setting: `image_bytes` is an `engine.toml` key shown and changed through the engine-settings machinery (`settings=` rows), held by `test_every_face.py`.
- principles.one-owner: the folder names live in `sfactory/outputs.py`, the rules of an image in `attachments.py`, the limit in `settings.py`; the Desk body limit and the screen's room derive from the setting.
- principles.one-pattern: the refused look is a state of the `images_field` part, drawn by one markup for server and script and shown on `/design`.
- principles.decision-first: no new report; the refusal says the image, the limit and what to do.
- principles.no-magic-values: `image_bytes` derives from the cited 32 MiB API limit; the count from Temporal's error size and one reference's serialized size; the body limit from the setting; the orphan sweep from a probe of Temporal, no timer; tests drive no time.
- principles.code-over-agent: every step here is code; the agent steps keep only their judgment.

## Constraints & Verification

- No image bytes in any `FlowInput`, `FlowStepInput`, activity input, signal, Update or continue-as-new: `Image` has no `data`; a test greps recorded history for the base64 of its images.
- Names: `attachments.stage|promote|restore|discard|room|body_bytes|count_room|limit_problem`, `outputs.uploads`, run data key `given_images`.
- Errors: over the limit or the count: `OpError` with the screen's words, nothing staged beyond what `discard` removes; a refused start discards its staged folder; `promote` with a file in neither place fails the start non-retryable naming it; `_copy_images` returns the reason when the run's record lists a file that is missing or of another size, and the step stops (never goes on without the image); a run with no record gets an empty folder.
- No compatibility for 754's byte-carrying `FlowInput.images`: runs in flight at deploy hold an `images` list with `data`; `Image` is read with `extra="ignore"`-free strictness, so the build adds the versioning `workflows.versioning` asks: `flow_start` reads old histories through `workflow.patched("images-by-reference")`, and old starts' `data` is kept in the run folder as 754 did. The only open runs of this shape are `task.capture` starts of the last day; the build's replay test (Testing Approach 4) proves it.
- Do not read settings in workflow code (`workflows.config-at-start`): limits are applied in `act`, an activity-side service, never in the workflow.
- Do not add a face-specific line for `image_bytes`: `test_every_face.py` must pass untouched.
- `_copy_images` and `restore` stay in the plugin (`sfactory/outputs.py`); the engine imports the plugin, never the reverse.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | The recorded history of a `task.capture` start holds only references | `engine/tests/test_flow_engine.py` | integration (test environment, real workflow, mocked activities) | start with images of the largest allowed size; fetch the start's history; assert no payload contains the images' base64 or raw bytes and every payload is under a size worked out from the reference's own serialized size |
| 2 | The payload of the largest allowed start stays small and fixed | `engine/tests/test_attachments.py` | unit | the start with `count_room` references serialized is at most Temporal's error size; one more is refused |
| 3 | stage then promote moves the files, twice is safe | `engine/tests/test_attachments.py` | unit | files in the run's folder at their sizes; staged folder gone; a second call changes nothing; a file in neither place raises naming it |
| 4 | A start recorded by 754 (bytes in `images`) still replays | `engine/tests/test_flow_engine.py` | integration | replay a recorded 754 history with the patched workflow |
| 5 | Draft step still sees the images | `tests/test_inputs.py` | unit | `_copy_images` copies each file into the step's inputs folder |
| 6 | A missing or short stored image stops the step with the reason | `tests/test_inputs.py` | unit | the problem names the image; not an empty folder |
| 7 | `image_bytes` limit | `engine/tests/test_actions.py` | integration | `act` over the setting is refused in words; a changed setting changes the limit without a restart; refused start discards the staged folder |
| 8 | Setting seen and changed in every face | `engine/tests/test_every_face.py` (unchanged) | unit | the key parses (whole number, at least 1) and the face test passes with no gap file |
| 9 | Body limit follows the setting | `engine/tests/test_desk.py` | integration | a body of an `act` at the largest image size is read; one over `body_bytes` is 413; a webhook-size body is still read |
| 10 | Refused look is drawn | `engine/tests/test_desk_samples.py` | unit | `/design` holds `note refused` with the warning sign's CSS rule and the words; `ImagesInARealBrowser` (`engine/tests/test_images_browser.py`) runs unchanged in CI and is shown passing in its log |
| 11 | `images_refusal` through a called flow | `tests/test_inputs.py` | unit | the four cases above, unknown stays `""` |
| 12 | The staged place and the sweep | `tests/test_stores.py` | unit | `uploads` is declared with an owner and what ends it; an orphan folder is removed, an owned one stays |

Fixtures to reuse: `Isolated` and `Served` (`engine/tests/test_desk.py`), `make_backlog_repo`, the PNG/JPEG heads in
`test_attachments.py`, the engine test environment and worker fixture in `engine/tests/worker_fixture.py`.

## Looks

```toml
[[look]]
id = "design-images"
page = "/design"
widths = [1280, 390]
schemes = ["light", "dark"]
```

## Implementation Checklist

1. [x] Modify `engine/engine/settings.py`: add `image_bytes` (key, field, validation, docstring line).
2. [x] Modify `plugins/factory/sfactory/stores.py`: declare the `uploads` place.
3. [x] Modify `plugins/factory/sfactory/outputs.py`: add `uploads`, `GIVEN_KEY` and `restore_images`.
4. [x] Modify `engine/engine/models.py`: `Image` as the reference; `FlowInput.upload`.
5. [x] Modify `engine/engine/attachments.py`: add `Decoded`, `limit_problem`, `count_room`, `stage`, `promote`, `discard`, `staged`, `owned`, `room`, `body_bytes`, `name_max`, `names_of`, `TOO_MANY`; delete `keep`, the Temporal `room`, `over`, `too_big`; adapt `summary` and `words`.
6. [x] Modify `engine/engine/actions.py`: `start_input`, `room_of`, `plan` and `act` as above.
7. [x] Modify `engine/engine/activities/flows.py`: `flow_start` promotes; version old histories with `workflow.patched`.
8. [x] Modify `engine/engine/activities/upkeep.py`: add `sweep_uploads` to the pass.
9. [x] Modify `engine/engine/desk/server.py`: `body_limit` replaces `BODY_LIMIT`.
10. [x] Modify `plugins/factory/sfactory/flow.py`: `_copy_images` reads the record and returns the problem.
11. [x] Modify `plugins/factory/sfactory/ui/form.py`: `ImagesState.refused` and the status line.
12. [x] Modify `engine/engine/desk/design_page.py`: `ROOM` from `image_bytes`; add the refused section.
13. [x] Modify `engine/engine/desk/samples.py`: the new-task sample draws the refused note and takes the room from the setting.
14. [x] Modify `engine/tests/test_attachments.py`, `engine/tests/test_actions.py`, `engine/tests/test_flow_engine.py`, `engine/tests/test_desk.py`, `engine/tests/test_desk_samples.py`, `tests/test_inputs.py`, `tests/test_stores.py` as the Testing Approach says.
15. [x] Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [x] `FlowInput` and `Image` (`engine/engine/models.py`) hold no image bytes; a test reads a `task.capture` start's recorded history and finds only references, and the largest allowed start's payload is at most Temporal's error size by construction (`count_room`).
- [x] The draft and revise-draft steps copy every stored image into their inputs (`flow._copy_images`); a missing or wrong-size one returns the reason naming it and the step stops.
- [x] `image_bytes` in `engine/engine/settings.py` has a derived default, is shown and changed in the Desk, API and CLI, and `engine/tests/test_every_face.py` passes with no gap entry.
- [x] The Desk's body limit (`engine/engine/desk/server.py`) derives from `image_bytes`, and a request over it is refused with 413.
- [ ] `ImagesState` draws the refused look and `/design` shows it, at phone width and in both themes (look:design-images).
- [x] `images_refusal` through a called flow has its tests, with unknown staying unknown (`tests/test_inputs.py`).
- [ ] `ImagesInARealBrowser` passes in CI's log.
- [x] A refused or failed start leaves no staged folder; the upkeep pass removes an orphan.

## Open Questions

- [ ] The default of `image_bytes`. Recommended: 24 MiB raw (the drafting agent's 32 MiB request limit less base64's third), because no state or probe tells what the agent client accepts and the limit is a cited fact of its API; a person lowers it in the Desk. The Desk then reads up to about 96 MiB for one request at the worst case of urlencoding.
- [ ] Runs in flight at deploy that hold 754's byte-carrying start. Recommended: version `flow_start` with `workflow.patched` and keep writing the old bytes for them, because only `task.capture` starts of the last day are affected and the replay test proves it.
- [ ] The staged-folder sweep's owner. Recommended: the existing upkeep pass, with a probe of the marked workflow and the stage's lock, because it already removes leftover files the engine owns and needs no timer.
- [ ] Build: `images_refusal` refused a flow whose call cannot be resolved (the test in `tests/test_inputs.py` failed
  first), and its home, `plugins/factory/sfactory/sdlc.py`, is not in the Files table. Recommended and done: it returns
  `""` when the expansion has problems (unknown stays unknown; `check` already reports the bad call), a one-function
  change the finding itself names.
- [ ] Build: `workflow.patched` cannot be called in an activity, and replay never compares activity inputs, so it does
  not apply. Recommended and done: a 754 start (bytes in `images`) is read by a `FlowInput` before-validator into
  `old_images` (no bytes in `Image`), `flow_start` writes them as 754 did (`attachments.keep_old`), and
  `outputs.restore_images` gives a run with no record the files its folder holds (a 754 run answered after the
  deploy). The replay test starts a 754-shaped input on the test server and replays its own history, so no recorded
  history file is added.
- [ ] Build: the pass's `sweep_test_servers` has no client; `sweep_uploads` lives in `activities/upkeep.py` and runs in
  `send_missed`, the pass's activity that holds the engine's client (no workflow change). The probe is
  `attachments.start_is_open` (the code example's name; the checklist said `owned`). Its test is in
  `engine/tests/test_attachments.py`: `tests/test_stores.py` (the plugin's) cannot import the engine.
- [ ] Build: `count_room` measures one more reference in both places a start holds it (`images` and the run data's
  record) with a name of `"` (the character JSON grows most), and `stage` cuts a person's image name to the disk's
  file-name limit, so the bound holds for any name. `room_words` keeps taking the base64 room (callers pass
  `room(image_bytes)`), so the CLI's line is unchanged.
- [ ] Build: the new-task sample now shows the refused note in place of the drop target (one status line says one
  thing); `/design` keeps the drop target and adds "A file refused".
- [ ] Build, after the review's bar: the start holds the references once. `start_input` no longer writes the record or
  the images input's summary into the start's data; `flow_start` writes the run's `given_images` from
  `FlowInput.images` when it records the run, so `count_room` measures one reference per image. The summary stays in
  the plan and the action log.
- [ ] Build, after the review's bar: `flow_start` checks every image is staged (or, on a retry, already in the run's
  folder) before it records the run (`attachments.unkept`), and returns `FlowStart(ok=False)` naming it, so no run is
  left open; `promote` no longer raises (one gone in between is the step's reason, from `restore_images`). `act`
  discards the staged folder only when nothing started (staging failed) or the server refused the start
  (`actions.NOT_STARTED`, `WorkflowAlreadyStartedError`); any other failure leaves it to `sweep_uploads`, which now
  runs after `tell_waiters`, its failure logged.
- [ ] Build, after the review's bar: the Desk chooses the body limit by route, from the head: the largest webhook for
  every request, `body_bytes(image_bytes)` only for an act from a signed-in Desk page or the API's `act` with a token
  that may make it; engine.toml is read once per request, and its one failure sentence names it.
- [ ] Build, after the review's bar: the count `count_room` allows is given to the images part (`data-most`, with
  `TOO_MANY` in the screen's words), and its script refuses one more before the form is sent; the help does not name
  the count, which is in the hundreds and only binds for many tiny images. It touches three files the Files table
  does not list: `engine/engine/desk/act_pages.py` and `engine/engine/desk/backlog_pages.py` (pass the plan's
  `image_most` to the part) and `plugins/factory/sfactory/ui/html.py` (the script's check).
- [ ] Follow-up task to file (the build step files none). Recommended title: "Remove the 754 image path once no run
  started before references is open". It removes `FlowInput.old_images` and its before-validator
  (`engine/engine/models.py`), `attachments.keep_old`, and the no-record branch of `outputs.restore_images`, once
  `runlog.open_runs()` holds no run whose data lacks `given_images` while its folder holds images; then an absent
  record means none were given. The condition is written beside `restore_images`.
