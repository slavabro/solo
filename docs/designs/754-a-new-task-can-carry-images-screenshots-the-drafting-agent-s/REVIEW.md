# Review: #754 — A new task can carry images (screenshots) the drafting agent sees

**Design:** [design.md](design.md)

## What This Does

A person can add screenshots to a new task, with a small "+" or by dropping files on the box, and the agent that drafts the task reads them with the words.

- The images travel in the start request of the capture action, so they are part of that run and nowhere else.
- When the draft step starts, they are written into its own inputs folder; they go with the run, so nothing needs a sweep (the cause of the first build's trouble).
- The run's record says only that images were given: names, types and sizes.
- The same works on the API and the CLI (`factory task new --ask … --image FILE`), through the one action.

## Data Changes

- No stored data changes and no new entry in the state folder.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `engine/engine/attachments.py`
  The one owner of an image's rules: parse the `images` value, check type (by signature), count and size, read files for the CLI, the run-record summary, the room a request has
- `engine/tests/test_attachments.py`
  The contract of `attachments`

## Modified Files

- `engine/engine/models.py`
  `Image`; `FlowInput.images`, `FlowStepInput.images`, `FlowNext.images`
- `engine/engine/actions.py`
  `plan` checks an `images` input; `act` starts the flow with the images in its input and their summary in the run's data; the action log keeps the summary
- `engine/engine/workflows/flow.py`
  Hand the start's images to the steps that ask for them (`FlowNext.images`), versioned with `workflow.patched`
- `engine/engine/activities/flows.py`
  `flow_next` says a step wants images; `flow_begin` and `flow_exec` pass them to the flow code
- `engine/engine/discuss.py`
  Its `prepare_inputs` call passes no images (a person's own session has none)
- `engine/engine/cli.py`
  `--image FILE` (repeatable) on `act` and `plan`
- `engine/engine/ops.py`
  The `images` row of `_WORDS` and the form's reading of an `images` input
- `engine/engine/desk/act_pages.py`
  `images_html`: the "+", the hidden field, the list of added images
- `engine/engine/desk/backlog_pages.py`
  The new-task page's CSS and script for pick, drop, thumbnail, remove
- `engine/engine/desk/server.py`
  The new-task page alone may show `blob:` images (its CSP)
- `engine/engine/desk/samples.py`
  The "/design" sample of the image control (a new component gets one)
- `plugins/factory/sfactory/sdlc.py`
  `ACTION_INPUT_TYPES` gains `images`; `INPUT_KINDS` gains `images`
- `plugins/factory/sfactory/flow.py`
  The `images` input form in `_VALUE`, `_PREPARE`, `_ABOUT`; `prepare_inputs` and `begin` take the images; `wants_images`
- `plugins/factory/sdlc/catalog.toml`
  `task.capture` asks for `images` (optional)
- `plugins/factory/sdlc/flows/task-intake.json`
  The draft and revise-draft steps take `images` as an input
- `plugins/factory/skills/draft-task/SKILL.md`
  Grants: the agent opens each image in its inputs folder and reads it with the ask
- `plugins/factory/sfactory/tasks/cli.py`
  `factory task new --ask … --image FILE`
- `docs/factory-sdlc.md`
  The `images` action input and the `images` input form
- `docs/designs/backlog.md`
  "A task from your words" says images and where they live
- `engine/tests/test_actions.py`
  Plan refuses, act starts with images, log holds the summary only
- `engine/tests/test_backlog_engine.py`
  The served screen: control present, add/remove/send through a browser-less contract plus the form post
- `engine/tests/test_flow_desk.py`
  A sample of the new input form
- `tests/test_inputs.py`
  A sample of the new input form in the tables
- `tests/test_backlog.py`
  `factory task new --ask --image` reaches `task.capture`
- `engine/tests/test_flow_engine.py`
  A run started with images has them in the draft step's inputs folder, and none outside the run

Totals: 2 new, 25 modified, 0 deleted

## Key Decisions

- Why a new step-input form instead of a folder of their own? A folder of their own needs something to remove it; the run's inputs folder already goes with its run.
- Why is the size limit Temporal's own? The images ride in the start request, so the limit of that request is the real limit; no number is invented.

## Open Questions

- Screenshots over about 2 MiB are refused with the excess named. Recommended: leave it so, and decide later whether the screen should shrink big ones.
