# Review: #808 — A pull request in conflict with main never gets CI

**Design:** [design.md](design.md)

## What This Does

A run whose pull request conflicts with main no longer waits forever for CI that GitHub will never start.

- The checks step asks git, not GitHub's flag (which stays "unknown" for long stretches), whether a pull request with no CI conflicts with its base; if it does, the step fails at once with the word `conflict`, which the flow routes to the step that resolves it.
- If git cannot be asked (a commit missing from the clone after a fetch, a failed fetch), the step ends with exit 75 and says why, so the flow runs it again and every face shows the reason: never a silent wait.
- It also wakes and ends when a conflict appears while it is waiting.
- Feature delivery and quick change send `conflict` to their sync step; design to main sends it to its design step, and the upgrade and skills-review processes to their work step. The factory merges main into that step first and leaves the conflict for it to resolve; the same conflict a second time asks you. A flow that does not route `conflict` treats it as a failure (its `on_fail`), so a pull request CI never checked is never passed.
- A run already waiting (task 783's, pull request 805) is pinned to the old build, so the deploy alone does not free it: stopping and starting it would redo its design and build, so it is freed by merging main into its branch and pushing: CI then runs and wakes the wait it already holds. That is done outside this change.

## Modified Files

- `plugins/factory/sfactory/merge/model.py`
  `PullRequest` gains `base_sha`, the commit its base is at, which git is asked against
- `plugins/factory/sfactory/merge/github.py`
  `pull_request` asks for and fills `baseRefOid`
- `plugins/factory/sfactory/merge/forge.py`
  the forge's contract says it fills `base_sha` for an open pull request
- `plugins/factory/sfactory/merge/checks.py`
  a head with no checks and CI configured asks git (`conflicts`): conflict fails with the word `conflict`, not known ends 75; the outcome words and their sentences live here
- `plugins/factory/sfactory/merge/cli.py`
  `factory pr checks` hands `check_once` the existing git conflict read and writes the outcome word it reports
- `plugins/factory/sdlc/blocks/ci-checks.toml`
  declares the `conflict` outcome, waits on `pr.conflicted`, says so in `does` (block file; grants the new outcome and wait)
- `plugins/factory/sdlc/flows/feature-delivery.json`
  `checks` routes `conflict` to `sync` (flow file)
- `plugins/factory/sdlc/flows/quick-change.json`
  `checks` routes `conflict` to `sync` (flow file)
- `plugins/factory/sdlc/processes/upgrade.json`
  `checks` routes `conflict` back to `upgrade` (process file)
- `plugins/factory/sdlc/processes/skills-review.json`
  `checks` routes `conflict` back to `apply` (process file)
- `plugins/factory/sdlc/flows/design-to-main.json`
  `checks` and `landed` route `conflict` to `design` (flow file)
- `plugins/factory/sdlc/processes/release-notes.json`
  unchanged, by your answer at the merge: its change is one changelog entry that code writes, so a conflict there is to be fixed by writing the entry again on main as it is now (task 844), not by an agent; the check over every shipped flow names it as its one exception
- `plugins/factory/sdlc/blocks/resolve-merge.toml`, `plugins/factory/skills/resolve-merge/SKILL.md` and its eval case
  the shared step that merges main and resolves a conflict, renamed from `support-resolve` for what it now is; the project's quick gate runs after it in every flow (support-sync keeps its own gate step instead, so the merge is checked once)
- `plugins/factory/sfactory/sdlc.py`
  in a flow the factory ships, a route a replacing block cannot take is left out whatever its target, with a warning
- `plugins/factory/sfactory/callflow.py`
  tells that rule whether the flow is the factory's own
- `tests/test_sdlc.py`
  a replaced checks or landing block that does not report `conflict` leaves design-to-main valid, with a warning
- `docs/factory-sdlc.md`
  the `factory:ci-checks` row and the checks paragraph name the `conflict` end and the new wait
- `docs/designs/engine.md`
  a waiting step keeps its build's events across a deploy and is freed only by an event it already waits for
- `tests/test_merge.py`
  git says conflict fails with `conflict` whatever the forge's flag; GitHub's base commit is read; git not asked ends 75; a conflict that appears during the wait ends it
- `tests/test_delivery_flow.py`
  keeps the `merged` route; the `conflict` route is held by the conformance test in `tests/test_script_outcomes.py`
- `tests/test_pr_events.py`
  the `pr.conflicted` event the reader builds holds the match a waiting checks step records
- `tests/test_retry_rule.py`
  a `conflict` routed back to an agent step is bounded by the "failed the same way again" guard
- `tests/test_script_outcomes.py`
  every shipped step whose block reports `conflict` routes it to an agent step the factory merges main into first, on first entry and on re-entry; `sync` stays in a patched feature delivery while `checks` routes to it
- `engine/tests/test_flow_engine.py`
  the engine wakes a step waiting on `pr.conflicted` by its own matching; a flow that does not route `conflict` never goes on as passed

Totals: 0 new, 23 modified, 0 deleted

## Key Decisions

- Git decides alone: GitHub computes its conflict flag lazily, so needing it to agree keeps the wait this task ends. A gating system (Zuul) merges the change itself and never asks the forge; the lane here already does the same.
- Git cannot be asked: exit 75 with the reason, the block's way of ending when the world gets in the way.
- Why a failure with the word, as the landing reports its own conflict? A word the flow routes goes to its route (the sync step), never back to the build; the failure is what makes the factory merge main into that step first; and a flow that does not route the word sends it to its `on_fail`, so a pull request CI never checked is never passed. (Changed at the review's bar: this design first said exit 0.)
- Why only when there are no checks? A head that already has CI results is judged by them; the lane still puts a late conflict out.
- Runs already waiting: the engine pins each run to its build and flow, so no wake or deploy makes them read with new code; merge main into the branch and push, and the CI that follows wakes the old wait. Stop and start would redo the run from its first step.

## Open Questions

- The forge's flag: the step never reads it; the event reader's `pr.conflicted` still needs the forge to say CONFLICTING before it asks git, so that wake is only an early one and the step's own read decides. A conflict that appears later is caught by the lane's own git build.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
