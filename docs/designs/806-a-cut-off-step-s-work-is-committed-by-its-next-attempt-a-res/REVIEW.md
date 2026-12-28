# Review #806: a cut-off step's work is committed by its next attempt

**Verdict:** small fix in one file (`flow.py`), proved by four tests.

**What is wrong.** A step commits what changed during its own attempt. If an attempt is cut off after editing, the next attempt starts with those edits already in place, counts them as not its own, and ends ok with nothing committed. Task 780 hit this: 13 files stayed uncommitted and the review gate had nothing to review.

**The fix.**
1. A new attempt of a step starts from the begin-point of the previous attempt of that step when that one committed nothing and no commit has landed since. Its commit then holds both attempts' work.
2. A step that would end ok while the worktree still has uncommitted files fails, naming the paths, with the existing "could not be saved as a commit" message.

**Proof.** Tests on a real temporary git repo: cut-off then resumed with no further edit (one commit holds the files); resumed with other edits (one commit holds all); a commit in between (nothing carried); a dirty tree (fails with the paths).

**Decision for you.** None blocking; one open question about whether the guard should also cover script steps (recommended: not in this change).

## Modified Files

- `plugins/factory/sfactory/flow.py`
  `carried_base` (new); `_open_outputs` uses it; `_close_outputs` fails an ok step that leaves the worktree dirty
- `tests/test_flow.py`
  Tests of both behaviours on a real temporary git repo

Totals: 0 new, 2 modified, 0 deleted
