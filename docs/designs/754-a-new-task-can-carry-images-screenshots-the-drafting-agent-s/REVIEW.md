# Review: #754 — A new task can carry images (screenshots) the drafting agent sees

**Design:** [design.md](design.md)

## What This Does

A person can add screenshots to a new task, with a small "+", by dropping a file on the box or by pasting it, and the agent that drafts the task reads them with the words.

- The images travel in the start request of the capture action. The run's first step writes them once into the run's own folder, and each step that reads them gets a copy in its inputs folder when it starts.
- A revision, a "changes" answer, a resumed run and a step done in a person's own session all find the same images. Nothing outside the run keeps them, so nothing has to clean them up (the cause of the first build's trouble).
- The run's record says only that images were given: names, types and sizes.
- The same works on the API and the CLI (`factory task new --ask … --image FILE`), through the one action, and each face shows how much room is left.
- The screen says what the "+" is for and that the images are read by the drafting agent, not added to the task, refuses an image that will not fit as soon as it is added (naming it), and never loses the page when a file is dropped in the wrong place.

## Data Changes

- No stored data changes and no new entry in the state folder: the images sit in the run's own outputs folder, which goes with its run.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `engine/engine/attachments.py`
  The one owner of an image's rules: parse the `images` value, check type (by signature) and size, read files for the CLI, keep the start's images in the run's folder, the run-record summary, the room a start has
- `engine/tests/test_attachments.py`
  The contract of `attachments` (unit)
- `engine/tests/test_images_browser.py`
  Add, paste, drop, remove and send in a real browser (end-to-end, the `RealBrowserTest` pattern of `tests/test_look_browser.py`)

## Modified Files

- `engine/engine/models.py`
  `Image`; `FlowInput.images` (the only new field: no step or workflow model changes)
- `engine/engine/actions.py`
  `plan` checks an `images` input and says the room (`Plan.image_room`); `act` starts the flow with the images in its input and their summary in the run's data, refusing a start the server would refuse; the action log keeps the summary
- `engine/engine/activities/flows.py`
  `flow_start` writes the start's images into the run's `given/images/` folder right after the run is recorded (`attachments.keep`)
- `engine/engine/cli.py`
  `--image FILE` (repeatable) on `act` and `plan`: `attachments.from_files` reads them, no encoded value in argv
- `engine/engine/ops.py`
  The `images` row of `_WORDS`: "the images the person added when starting it"
- `engine/engine/desk/act_pages.py`
  `input_html` renders every `images` input with the `ui.form.images_field` part, given the plan's room and an `ImagesState` (empty unless a sample passes one); `confirm_act` passes the room
- `engine/engine/desk/backlog_pages.py`
  `words_form` and `new_task_page` pass the plan's room and an optional `ImagesState` to `input_html`; no CSS or script of its own for images
- `engine/engine/desk/server.py`
  The Desk's one CSP header allows `blob:` images (`img-src 'self' blob:`), for the thumbnails; it serves the sample picture (`/sample-picture.svg`) beside `/desk.css` and `/desk.js`
- `engine/engine/desk/samples.py`
  The existing `/sample/new-task` draws the page through `new_task_page` with two images added (one with a long screenshot name, thumbnails from `/sample-picture.svg`) and the drop target shown, passed as `ui.form.ImagesState`
- `engine/engine/desk/design_page.py`
  The `/design` sample of the part, also alone at `/design?part=images`: empty, with two images added, and with the drop target shown
- `engine/engine/desk/preview.py`
  `policy` sends the Desk's own CSP (`server.HEADERS`) for every page but the report's, so the looks see what the Desk serves; `answer` serves `/sample-picture.svg`
- `engine/engine/desk/assets.py`
  `SAMPLE_PICTURE`: the SVG a sample draws as a thumbnail, served from `'self'` by the Desk and the preview
- `plugins/factory/sfactory/ui/form.py`
  `images_field` and `ImagesState`: the design-system part (label, help with the how-to and the room, "+", hidden field, status line, list of added images drawn from one `<template>` row, the drop state) and its styles in `FORM_CSS`
- `plugins/factory/sfactory/ui/html.py`
  The part's behaviour in the shared `JS` (served in `/desk.js`): pick, drop, paste, thumbnail, remove, room check, drops elsewhere on the page caught; each row cloned from the part's `<template>`, the drop state set by the part's own class
- `plugins/factory/sfactory/outputs.py`
  `given(run_id)`: the run's folder of what it was started with (`outputs/<run>/given`), the one owner of that path
- `plugins/factory/sfactory/sdlc.py`
  `ACTION_INPUT_TYPES` gains `images`; `INPUT_KINDS` gains `images`; the check refuses an action with more than one `images` input
- `plugins/factory/sfactory/flow.py`
  The `images` input form: one row each in `_VALUE`, `_PREPARE` (`_copy_images`, same signature as every row) and `_ABOUT`; `prepare_inputs` unchanged
- `plugins/factory/sdlc/catalog.toml`
  `task.capture` asks for `images` (optional)
- `plugins/factory/sdlc/flows/task-intake.json`
  The draft and revise-draft steps take `images` as an input
- `plugins/factory/skills/draft-task/SKILL.md`
  Grants: the agent opens each image in its inputs folder and reads it with the ask
- `plugins/factory/sfactory/tasks/cli.py`
  `factory task new --ask … --image PATH` passes each path on as `--image PATH` to the engine CLI's `act`/`plan`
- `runtime/factory_runtime/temporal/settings.py`
  `BLOB_SIZE_ERROR` (the server's `limit.blobSize.error`, with its source) and `TemporalSettings.error_bytes`, beside `BLOB_SIZE_WARN` and `warn_bytes`
- `docs/factory-sdlc.md`
  The `images` action input and the `images` input form
- `docs/designs/backlog.md`
  "A task from your words" says images and where they live
- `engine/tests/test_actions.py`
  Plan refuses, act starts with images or refuses over the limit, log holds the summary only, the API face
- `engine/tests/test_backlog_engine.py`
  The served new-task page and the Desk post (integration)
- `engine/tests/test_flow_desk.py`
  A sample of the new input form
- `engine/tests/test_desk_samples.py`
  Every `<img src>` a sample or the `/design` part draws is served, and allowed by the policy it is sent with; the preview sends the Desk's CSP
- `tests/test_inputs.py`
  A sample of the new input form in the tables; `_copy_images`
- `tests/test_backlog.py`
  `factory task new --ask --image` reaches the engine CLI with the paths
- `engine/tests/test_flow_engine.py`
  The images reach `draft`, `revise-draft` after a revise answer, `draft` after changes, and a resumed run; none without images; a kept history replays
- `engine/tests/test_discuss.py`
  A discussed `revise-draft` finds the run's images
- `runtime/tests/test_core.py`
  `error_bytes` from the environment and its default

Totals: 3 new, 33 modified, 0 deleted

## Key Decisions

- Why keep the images in the run's folder and not only in the draft step's inputs folder? Only the first part of a run gets the start request. A person's answer or a resume starts a new part without it, so the revision would find no images.
- Why is the size limit Temporal's own? The images ride in the start request, so the limit of that request is the real limit. It is read from the runtime's Temporal settings and measured the way the server measures it, so no number is invented.
- Why a part of the design system and not code on the new-task page? Any form that shows an images input gets the same working control, and the Desk keeps one security policy for all pages.
- How do the screenshots of the screen show added images and the drop target, which only appear after a person acts? The part can draw those states itself for a sample, from the same row the page's script copies, so the pictures show the real markup. The sample pictures are served by the Desk itself, and the preview the screenshots come from uses the Desk's own security policy, so a thumbnail the Desk would block is blocked there too.

## Open Questions

- Images over about 1.5 MB in total (less with long words) are refused, and a full-screen screenshot is often larger. Recommended: refuse on the screen as soon as the image is added, naming it, and decide later whether the screen should shrink big ones.
- The images rest in the run's own folder as well as in the reading steps' inputs folders. Recommended: yes, because otherwise a revision or a resumed run cannot see them; the folder still goes with its run.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
