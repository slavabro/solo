# Review: #827 — A step that goes on in its own session is told its new attempt's folder

**Design:** [design.md](design.md)

## What This Does

Stops finished builds failing "did not make build.md" because the agent saved the file in the earlier attempt's folder.

- Every prompt that continues a session into a new attempt now names that attempt's folder and the files to make.
- A test holds every way a session can continue, so a new one cannot skip this.
- The "did not make" message now says which folder was searched.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `engine/tests/test_flow_next_attempt.py`
  The conformance test over every session-continuing branch of the real `flow_next`.

## Modified Files

- `plugins/factory/sfactory/flow.py`
  `attempt_lines` owns the attempt-dependent lines of `context`; `WORLD_GO_ON` and `SLEPT_GO_ON` become `go_on_after_world` / `go_on_after_sleep`; `goes_on` carries the lines; the missing-file endings pass the folder.
- `engine/engine/activities/flows.py`
  `flow_next` builds the three go-on prompts with the new attempt's lines.
- `plugins/factory/sfactory/endingsources.py`
  `StepFact.where`, required for `missing_file`, named in the ending.
- `plugins/factory/sfactory/endings.toml`
  `step.missing_file` names `where` and says where it looked.
- `tests/test_flow.py`
  Tests of `attempt_lines`, `context` and `goes_on` on a fixture project.
- `engine/tests/test_flow_engine.py`
  The two assertions on the go-on constants use the new functions.
- `engine/tests/test_scenarios.py`
  The assertion on `WORLD_GO_ON` uses the new function.
- `tests/test_endings_sources.py`
  The `missing file` case carries `where` and the new names.
- `tests/fixtures/endings/real_failures.json`
  The recorded missing-file fact gains `where`; its sentence follows the catalogue.

Totals: 1 new, 9 modified, 0 deleted

## Key Decisions

- Why tell the agent instead of finding the file in the old folder? The cause is a missing instruction; moving files by code would hide an agent writing in the wrong place.

## Open Questions

- Adopt a file from an earlier attempt's folder? Recommended: no.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
