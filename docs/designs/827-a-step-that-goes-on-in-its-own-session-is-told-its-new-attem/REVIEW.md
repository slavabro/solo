# Review: #827 — A step that goes on in its own session is told its new attempt's folder

**Design:** [design.md](design.md)

## What This Does

Stops finished builds failing "did not make build.md" because the agent saved the file in the earlier attempt's folder.

- Every prompt that continues a session into a new attempt now names that attempt's folder and the files to make.
- A test holds every way a session can continue, so a new one cannot skip this.
- The "did not make" message now says which kind of place was searched (its folder, or the repo), and the engine's quote gives the folder.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `engine/tests/test_flow_next_attempt.py`
  The conformance test over every session-continuing branch of the real `flow_next`.

## Modified Files

- `plugins/factory/sfactory/flow.py`
  `attempt_lines` owns the attempt-dependent lines of `context`; `to_make` owns what a step must make and where, which the prompt and the missing-file ending both read; `WORLD_GO_ON` and `SLEPT_GO_ON` become `go_on_after_world` / `go_on_after_sleep`; `goes_on` carries the lines, led by "Attempt N: save … in <folder>".
- `engine/engine/activities/flows.py`
  `flow_next` builds the three go-on prompts with the new attempt's lines.
- `plugins/factory/sfactory/endingsources.py`
  `StepFact.where`, optional, named in the `missing_file` ending.
- `plugins/factory/sfactory/endings.toml`
  `step.missing_file` names `where` (each file with the kind of place: "its folder", "the repo", the same in every attempt so failures group as one cause), is the engine's words, and its quote gives the folder; a record without `where` keeps the old sentence.
- `tests/test_flow.py`
  Tests of `attempt_lines`, `context` and `goes_on` on a fixture project.
- `engine/tests/test_flow_engine.py`
  The two assertions on the go-on constants use the new functions.
- `engine/tests/test_scenarios.py`
  The assertion on `WORLD_GO_ON` uses the new function.
- `tests/test_endings_sources.py`
  The `missing file` case carries `where` and the new names.
- `tests/test_outputs.py`, `tests/test_report_steps.py`, `tests/test_script_outcomes.py`
  Their assertions on the old sentence now carry the place.

Totals: 1 new, 11 modified, 0 deleted

## Key Decisions

- Why name the kind of place, not the folder, in the ending's names? Names are an ending's identity (failures are grouped by them) and are not redacted; the folder, with the home written `~`, goes in the quote.
- Why tell the agent instead of finding the file in the old folder? The cause is a missing instruction; moving files by code would hide an agent writing in the wrong place.

## Open Questions

- Adopt a file from an earlier attempt's folder? Recommended: no.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
