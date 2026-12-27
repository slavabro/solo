# Review: #736 — The evals tier runs only the cases whose inputs a change touched

**Design:** [design.md](design.md)

## What This Does

A change to one skill no longer re-runs the paid evals of every other skill.

- Each eval case is tagged with the skills it reads, and a test keeps that true for every new case.
- Code works out, from the branch's diff, which skills changed and runs only those cases; a change to what every case reads (the result schema, the evals README) runs all of them; a docs-only change runs none and says so.
- A failing case goes back to the build once for each cause, then asks the person: the flow's existing rule, unchanged.
- By hand the same command runs the cases your uncommitted work reads, and `--case` or `--tag` on it runs the ones you name; when no case runs, the step's record says why instead of showing a result.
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

Totals: 2 new, 16 modified, 0 deleted
