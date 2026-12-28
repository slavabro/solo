# Review: #808 — A pull request in conflict with main never gets CI

**Design:** [design.md](design.md)

## What This Does

A run whose pull request conflicts with main no longer waits forever for CI that GitHub will never start.

- The checks step asks git, not GitHub's flag (which stays "unknown" for long stretches), whether a pull request with no CI conflicts with its base; if it does, the step ends at once with a `conflict` outcome.
- If git cannot be asked (a commit missing from the clone after a fetch, a failed fetch), the step ends with exit 75 and says why, so the flow runs it again and every face shows the reason: never a silent wait.
- It also wakes and ends when a conflict appears while it is waiting.
- Feature delivery and quick change send `conflict` to their sync step; the upgrade and skills-review processes send it back to their work step, where the existing "came back with nothing changed" question bounds a repeat. A flow that does not route `conflict` goes on to its next step, as an unrouted word does today.
- A run already waiting (task 783's, pull request 805) is pinned to the old build, so the deploy alone does not free it: stopping and starting it would redo its design and build, so it is freed by merging main into its branch and pushing: CI then runs and wakes the wait it already holds. That is done outside this change.

## Modified Files

- `plugins/factory/sfactory/merge/model.py`
  `PullRequest` gains `base_sha`, the commit its base is at, which git is asked against
- `plugins/factory/sfactory/merge/github.py`
  `pull_request` asks for and fills `baseRefOid`
- `plugins/factory/sfactory/merge/checks.py`
  a head with no checks and CI configured asks git (`conflicts`): conflict ends `conflict`, not known ends 75; the outcome words and their sentences live here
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
- `docs/factory-sdlc.md`
  the `factory:ci-checks` row and the checks paragraph name the `conflict` end and the new wait
- `tests/test_merge.py`
  git says conflict ends `conflict` whatever the forge's flag; git not asked ends 75; a conflict that appears during the wait ends it
- `tests/test_delivery_flow.py`
  every shipped step using `factory:ci-checks` routes `conflict`
- `tests/test_pr_events.py`
  the `pr.conflicted` event the reader builds holds the match a waiting checks step records
- `tests/test_retry_rule.py`
  a `conflict` routed back to an agent step is bounded by the "came back with nothing changed" guard
- `engine/tests/test_flow_engine.py`
  the engine wakes a step waiting on `pr.conflicted` by its own matching; a flow that does not route `conflict` goes on to its next step

Totals: 0 new, 15 modified, 0 deleted

## Key Decisions

- Git decides alone: GitHub computes its conflict flag lazily, so needing it to agree keeps the wait this task ends. A gating system (Zuul) merges the change itself and never asks the forge; the lane here already does the same.
- Git cannot be asked: exit 75 with the reason, the block's way of ending when the world gets in the way.
- Why not a failure? A failure goes back to the build, which cannot resolve a merge; an outcome routes to the sync step.
- Why only when there are no checks? A head that already has CI results is judged by them; the lane still puts a late conflict out.
- Runs already waiting: the engine pins each run to its build and flow, so no wake or deploy makes them read with new code; merge main into the branch and push, and the CI that follows wakes the old wait. Stop and start would redo the run from its first step.

## Open Questions

- The forge's flag: the step never reads it; the event reader's `pr.conflicted` still needs the forge to say CONFLICTING before it asks git, so that wake is only an early one and the step's own read decides. A conflict that appears later is caught by the lane's own git build.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
