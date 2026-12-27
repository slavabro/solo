# Review: #784 — The approval pages are the agent's again

**Design:** [design.md](design.md)

## What This Does

Brings back the agent-made approval pages of #433, in one plain step, and makes a step's "read only" promise true so that this is safe.

- The design approval and the merge approval each run the one `Write the report` step: it reads the facts it is given and writes only its page and its one-sentence ask.
- A read-only step can now write only its own output folder. If it still changes the repo, however it ends (finished, crashed, stopped), the change is undone when the step closes, the step fails and nothing is committed.
- A read-only step is told so in its own instructions, and the factory's own sandbox check proves the read-only box too.
- The flow check lets a read-only step sit after the review and CI, because it cannot change the head you approve.
- The code that made the pages, its two blocks, its commands and its tests are deleted, and the docs say what is true now.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `plugins/factory/evals/report-reads-its-inputs-is-done/case.yaml`
  Eval case: the report skill with a real agent.
- `plugins/factory/evals/report-reads-its-inputs-is-done/prompt.md`
  The step's own prompt: the skill, its inputs, where to save (the read-only context line).
- `plugins/factory/evals/report-reads-its-inputs-is-done/scaffold.sh`
  The repo and the input files the step reads.
- `plugins/factory/evals/report-reads-its-inputs-is-done/graders/page-and-finding.md`
  Graders: both files made in the output folder and none in the checkout, the page holds a fact only the input gives, the result done.

## Modified Files

- `plugins/factory/sdlc/blocks/report.toml`
  The report block is `read_only`; its `does` says it reads its inputs and writes only its page.
- `plugins/factory/sdlc/flows/feature-delivery.json`
  Both report steps run `factory:report`; the merge one gets the `diff` source as an input. Flows that extend it inherit this unless their patch replaces the step's inputs (row 26).
- `plugins/factory/sfactory/cli.py`
  Remove the `design-brief` and `merge-brief` step commands and `shown_inputs`, which only the merge page used.
- `plugins/factory/sfactory/runner.py`
  `READ_ONLY_TOOLS` gains `factory page` and `cp`; `agent_invocation` tells the sandbox the step is read-only.
- `plugins/factory/sfactory/agentsandbox.py`
  A read-only session's box: writable only in its output folders, the whole checkout and git's folders denied, `Write`/`Edit` refused there; `Format.render` keeps its precise type with the flag; `Boundary.workdir`'s comment states the read-only case.
- `plugins/factory/sfactory/outputs.py`
  `restore`: put the working tree back to a snapshot, touching nothing else (index, HEAD).
- `plugins/factory/sfactory/flow.py`
  `_end`: beside `head_moved`, a read-only step whose tree differs from its recorded base is restored and fails as its contract (cause `CONTRACT`), on every way it ends, before `_close_outputs`; `context`: a read-only step is told it changes nothing in the repo, in place of the commit sentence. (Was `engine/engine/activities/agent.py`: the check moved to where every attempt ends, in the engine and in a session run; the activity is unchanged.)
- `plugins/factory/sfactory/sdlc.py`
  `unchecked_heads` does not count a `read_only` agent step as a writer; `head_problems` passes `read_only` to it.
- `plugins/factory/skills/report/SKILL.md`
  Reads its inputs instead of `gh pr view` and `factory task show`; no mention of code pages.
- `docs/factory-sdlc.md`
  "The report before an approval" and the `read_only` block key say what is true now.
- `tests/test_flow.py`
  Remove the test of `cli.shown_inputs`; add the read-only close (test 4) and the read-only context line (test 9).
- `tests/test_report_steps.py`
  Both approvals run `factory:report` with the inputs, in feature delivery and each flow that extends it; the code-page assertions go.
- `tests/test_delivery_flow.py`
  `unchecked_heads` passes a read-only step and still refuses any other agent step; the code-page block names go.
- `tests/test_support.py`
  The read-only tool list (with `factory page`, `cp`) and that the session's box is passed.
- `tests/test_agentsandbox.py`
  A read-only document: writable only in its folders, checkout denied, verified by the format's own verifier against `agentprobe.boundary(..., read_only=True)`.
- `tests/test_outputs.py`
  `restore` returns a tree to a snapshot and leaves index and HEAD alone.
- `engine/tests/test_activities.py`
  Through the engine: a read-only step whose fake client writes the repo and then exits non-zero, or writes a rules file, ends with the tree as it began and no commit; one that only writes its folder passes.
- `plugins/factory/sdlc/flows/design-to-main.json`
  Its `report-merge` patch replaces the inputs whole (`patch.set`) and it skips `look`, `evals` and `bar`: the patch gives `checks` and `diff`.
- `plugins/factory/sfactory/agentprobe.py`
  `boundary` takes `read_only` (writable: the run's folders only; `protected`: the worktree too); `check` verifies the read-only render as well as the normal one.
- `tests/test_agentcheck.py`
  `check` finds a read-only render that writes the checkout wrong; the read-only boundary stops a write into the checkout.
- `plugins/factory/sfactory/causes.py`
  `CONTRACT`'s comment and `MEANS` name the third case: a step that broke its declared contract (HEAD moved, or a read-only step changed the repo).

## Deleted Files

- `plugins/factory/sdlc/blocks/design-brief.toml`
  The code page for the design approval goes.
- `plugins/factory/sdlc/blocks/merge-brief.toml`
  The code page for the merge approval goes.
- `plugins/factory/sfactory/approvalpage.py`
  The code that made both pages.
- `tests/test_approval_pages.py`
  Tests of the removed code pages.

Totals: 4 new, 21 modified, 4 deleted

## Key Decisions

- Why enforce `read_only` instead of keeping the merge page as code? The safety reason holds, but the cause is that the property did not keep its word; fixing it also protects the support blocks that declare it.
- Why check the tree when the step closes, not inside the agent's session runner? The close is the one place every attempt ends (a crash, a stop, a session run by hand), and it is where the factory decides what to commit; a check in the session runner would miss every ending but the clean one.
- Why no new input for the design's review and mockup? They sit beside the design file the task already names.

## Open Questions

- REVIEW.md and the mockup stay read from beside the design file, not named inputs. Recommended: keep.
- The before/after times are compared over every run since the merge, held to the free page's own recorded mean and slowest, and written in the task's closing comment, not tested. Recommended: keep.
- A run inside one of the two old code steps at the moment the new build lands. Recommended: land it when no run is in those steps (they take under a second), with no special code.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
