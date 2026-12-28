# Review: #808 — A pull request in conflict with main never gets CI

**Design:** [design.md](design.md)

## What This Does

A run whose pull request conflicts with main no longer waits forever for CI that GitHub will never start.

- The checks step notices a conflicting pull request that has no CI, and ends at once with a `conflict` outcome.
- It also wakes and ends when a conflict appears while it is waiting.
- Feature delivery and quick change send `conflict` to their sync step, which merges main and resolves it; the upgrade and skills-review processes send it back to their work step.

## New Files, Modified Files, Deleted Files and Totals

## Modified Files

- `plugins/factory/sfactory/merge/model.py`
  `PullRequest` gains `mergeable` and `base_sha`, the forge's two facts the conflict read needs
- `plugins/factory/sfactory/merge/github.py`
  `pull_request` asks for and fills the two new fields
- `plugins/factory/sfactory/merge/checks.py`
  a head with no checks that git says conflicts ends the step `conflict`; the outcome words and their sentences live here
- `plugins/factory/sfactory/merge/cli.py`
  `factory pr checks` hands `check_once` git's conflict answer and writes the outcome word it reports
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
  conflicting head ends `conflict` with no CI run; a conflict that appears during the wait ends it
- `tests/test_delivery_flow.py`
  every shipped step using `factory:ci-checks` routes `conflict`

Totals: 0 new, 12 modified, 0 deleted

## Key Decisions

- Why not a failure? A failure goes back to the build, which cannot resolve a merge; an outcome routes to the sync step, as the landing wait already does.
- Why only when there are no checks? A head that already has CI results is judged by them; the lane still puts a late conflict out.

## Open Questions

- Where do upgrade and skills-review send `conflict`? Recommended: back to their work step, as they have no sync step.
- Should `sdlc check` refuse any unrouted block outcome? Recommended: not here; a test covers the shipped flows.
- Does the engine match `pr.conflicted` to the waiting step like `pr.merged`? Recommended: the build confirms it and fixes it in the same change.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
