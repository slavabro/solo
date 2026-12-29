# Review: #821 — A step's commit holds the files its work deleted with git rm

**Design:** [design.md](design.md)

## What This Does

Fixes the step commit that fails, and leaves a step's work uncommitted, when the agent deleted a file with `git rm`.

- The factory now looks at git's own status of each path and skips `git add` for files already staged as deleted, then commits them all together.
- Renames, files staged then edited and files staged then deleted commit correctly too, in the ordinary close and the open-merge close.
- Runs 784 and 786 can go on once this is deployed.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## Modified Files

- `plugins/factory/sfactory/outputs.py`
  `statuses` reads each path with its status letters; `uncommitted` (no caller left) is deleted; `commit` stages by status in both paths
- `tests/test_outputs.py`
  Real-repo tests, one per staging state, for both commit paths

Totals: 0 new, 2 modified, 0 deleted
