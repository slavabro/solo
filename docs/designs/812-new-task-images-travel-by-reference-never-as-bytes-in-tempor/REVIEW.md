# Review: #812 — New-task images travel by reference, never as bytes in Temporal history; and 754's three open findings

**Design:** [design.md](design.md)

## What This Does

Stops a new task's screenshots from being copied into Temporal's history, and closes the three small findings 754 left.

- An image is written once to a file when the start is accepted; the flow carries only its name, type, size and file name.
- The draft steps still read the images from the run's folder; if one is missing or damaged, the step stops and says which.
- The size limit becomes an engine setting with a derived default, shown and changed in the Desk, API and CLI like the others.
- The Desk's request limit follows that setting, the images part can show its refused look on `/design`, and the images check through a called flow gets its test.

## Data Changes

- Engine file store: a new `uploads` folder holds images between accept and the run's start; the start moves them into the run's own folder, and the upkeep pass removes any a crash left.
- Run data: a `given_images` record lists each image (name, type, size, file).
- `engine.toml`: a new key `image_bytes`.

## New Files, Modified Files, Deleted Files and Totals

## Modified Files

- `engine/engine/models.py`
  `Image` becomes the reference (name, type, size, file); `FlowInput.images` holds references and `FlowInput.upload` names the staged folder; no bytes in any model
- `engine/engine/attachments.py`
  One owner of the stored images: `stage` (write at accept), `promote` (move into the run's folder, safe to run twice), `restore` (read back, verified, with the reason when not), the size and count limits from `image_bytes`; the Temporal-bound `room` and `over` are deleted
- `engine/engine/actions.py`
  `act` stages the images and starts the flow with references; `room_of` and `plan` take the room from the setting; the run's data records the references (`given_images`)
- `engine/engine/activities/flows.py`
  `flow_start` promotes the staged files into the run's folder instead of writing bytes from its input
- `engine/engine/activities/upkeep.py`
  The upkeep pass removes staged folders no open or finished start owns (a crash between staging and start); `act` discards one itself only when the start is known not to have happened
- `engine/engine/settings.py`
  `image_bytes`: key, field with derived default, validation, reference line in the docstring
- `engine/engine/desk/server.py`
  `body_limit(settings)` derives the request body limit from the largest webhook and, only for an act from a signed-in page or a token that may make it, from what an `act` may carry; the wrong comment goes
- `plugins/factory/sfactory/stores.py`
  A `Place` for the engine's staged uploads, with what removes them
- `plugins/factory/sfactory/outputs.py`
  `uploads(upload_id)`: the one owner of the staged folder's path, beside `given_images`
- `plugins/factory/sfactory/flow.py`
  `_copy_images` reads the run's recorded references through `restore` and returns the reason when one is missing or unreadable, so the step stops visibly
- `plugins/factory/sfactory/ui/form.py`
  `ImagesState.refused`: the part draws the refused note (class `refused`, warning sign, tint, words) on the server from the same markup the script toggles
- `engine/engine/desk/design_page.py`
  `ROOM` from `EngineSettings().image_bytes`, the part's sample passes a refusal
- `engine/engine/desk/samples.py`
  The new-task sample draws the refused note
- `engine/tests/test_attachments.py`
  Stage, promote, restore, limits; the old room-from-Temporal tests are replaced
- `engine/tests/test_actions.py`
  `act` sends references and refuses over the limit and over the count
- `engine/tests/test_flow_engine.py`
  A `task.capture` start's recorded history holds only references; flow_start retry; a missing file stops the step
- `engine/tests/test_desk.py`
  The body limit follows `image_bytes` and a request over it is refused 413
- `engine/tests/test_desk_samples.py`
  The `/design` sample shows the refused look
- `tests/test_inputs.py`
  `images_refusal` through a called flow; `_copy_images` stops on a missing file
- `tests/test_stores.py`
  The new place is declared with its owner and what ends it

Totals: 0 new, 20 modified, 0 deleted

## Key Decisions

- Why a file store and not a Temporal codec that offloads every payload? One field is big; a codec hides which data is big and needs a store for everything.
- Why 24 MiB as the default? No state or probe tells it; it is the drafting agent's API request limit (32 MiB) less base64's third, and a person can change it.
- Why an in-flight migration? Runs started under 754 hold bytes in their input; the flow start reads them as before so none breaks.

## Open Questions

- The default of `image_bytes`: recommended 24 MiB, as above (the Desk then reads up to about 96 MiB for one worst-case request).
- Runs in flight at deploy: recommended to keep reading 754's byte start through a versioned branch.
- The sweep of staged folders: recommended in the existing upkeep pass, probing the marked workflow.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
