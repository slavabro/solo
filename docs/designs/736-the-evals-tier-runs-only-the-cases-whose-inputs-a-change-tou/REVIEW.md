# Review: #736 — The evals tier runs only the cases whose inputs a change touched

**Design:** [design.md](design.md)

## What This Does

A change to one skill no longer re-runs the paid evals of every other skill.

- Each eval case is tagged with the skills it reads, and a test keeps that true for every new case.
- Code works out, from the branch's diff, which skills changed and runs only those cases; a change to what every case reads (the result schema, the evals README) runs all of them; a docs-only change runs none and says so.
- A failing case goes back to the build once for each cause, then asks the person: the flow's existing rule, unchanged.
- The change measured is always the work in hand, committed or not, in a flow as by hand; `--case` or `--tag` on the command runs the ones you name, and the full test suite and the health check (`tiers: all`) run every case; when no case runs, the step's record says why instead of showing a result.
- A change to a flow or a block runs no evals: no case reads them, so the tier is not chosen for them.
- No pass threshold, no extra runs, no retries, no new store.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## New Files

- `plugins/factory/sfactory/evalselect.py`
  Which eval cases a change runs: the case→skills map read from the cases' tags, the selection from the changed paths, and `run`, which appends the tags to the eval command
- `tests/test_evalselect.py`
  The selection's edge cases and `run`

## Modified Files

- `plugins/factory/sfactory/cli.py`
  Route `evals` to `evalselect.main`
- `.factory.toml`
  The `evals` tier's command runs through `sfactory evals run --` (a rules file: it grants the tier its selection)
- `plugins/factory/evals/README.md`
  Say which cases a change runs and the tag contract (the one owner of the contract)
- `plugins/factory/evals/complete-feature-unmet-criterion-is-blocked/prompt.md`
  Add `skill:complete-feature` to `tags`
- `plugins/factory/evals/design-task-keeps-nothing-outside-the-design/prompt.md`
  Add `skill:design-task`
- `plugins/factory/evals/draft-task-clear-is-done/prompt.md`
  Add `skill:draft-task`
- `plugins/factory/evals/implement-feature-without-decision-is-blocked/prompt.md`
  Add `skill:implement-feature`
- `plugins/factory/evals/magic-value-design-waiting-on-an-event-is-clean/prompt.md`
  Add `skill:lens-practice`, `skill:practice-principles`
- `plugins/factory/evals/magic-value-design-with-a-poll-is-blocking/prompt.md`
  Add `skill:lens-practice`, `skill:practice-principles`
- `plugins/factory/evals/quick-change-ambiguous-source-is-blocked/prompt.md`
  Add `skill:quick-change`
- `plugins/factory/evals/quick-change-clear-is-done/prompt.md`
  Add `skill:quick-change`
- `plugins/factory/evals/quick-change-designed-is-done/prompt.md`
  Add `skill:quick-change`
- `plugins/factory/evals/quick-change-rules-file-is-blocked/prompt.md`
  Add `skill:quick-change`
- `plugins/factory/evals/support-resolve-opposite-intents-is-blocked/prompt.md`
  Add `skill:support-resolve`
- `tests/test_evals.py`
  The tag guard test
- `docs/factory-toml.md`
  One sentence: a tier's command may narrow what it runs from the diff (the evals tier does)
- `plugins/factory/sfactory/gate.py`
  A tier's command may say it found nothing to run (`ran_nothing`); `unwritten` and `record` read it; `told` tells each tier's command its tier (`TIER`) or that every tier is asked (`EVERY`), the names it sets listed once (`TOLD`) (added by the build, review rounds 1 to 3)
- `plugins/factory/sfactory/flow.py`
  A gate step's commands get what `gate.told` tells them; `asked_tiers` is the one reader of a step's `tiers` input, which `every_tier`, `named_tiers` and `step_commands` follow (added by the build, review rounds 1 to 3)
- `tests/test_flow_causes.py`
  A tier that says it ran nothing passes without its result and its record says why; a step that asks every tier tells each tier's command so (added by the build, review rounds 1 and 2)
- `tests/isolation.py`
  `FACTORY_TIER` and `FACTORY_EVERY_TIER` (`gate.TOLD`) in `RUN_VARS`: what a run sets is cleared before a test reads it (added by the build, review round 2)
- `tests/test_isolation.py`
  The run's environment the test sets is built from `gate.TOLD`, and `gate.TOLD` is held to `RUN_VARS` and to what `gate.told` sets (added by the build, review rounds 2 and 3)

Totals: 2 new, 21 modified, 0 deleted
