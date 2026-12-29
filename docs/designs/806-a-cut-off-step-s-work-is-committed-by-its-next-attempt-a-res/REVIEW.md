# Review #806: a cut-off step's work is committed by its next attempt

**Verdict:** a small fix in how a step's commit is made (`flow.py`, with what a commit takes and leaves owned by `outputs.py`), with one new way a step can end, proved by fourteen tests.

**What is wrong.** A step commits what changed during its own attempt. If an attempt is cut off after editing, the next attempt starts with those edits already in place, counts them as not its own, and ends ok with nothing committed. Task 780 hit this: 13 files stayed uncommitted and the review gate had nothing to review.

**The fix.**
1. When an attempt of a step ends, its commit also takes in what earlier attempts of that step left uncommitted (cut off before they closed, or their commit failed). This works across any number of cut-offs, and stops at an attempt that committed or had nothing to commit. A file that a commit or merge brought in since then is left out. Each attempt still records the tree it began on, so what a resumed agent is told ("what changed since your last attempt") stays true.
2. A step whose commit fails (a hook rejects it) ends failed, and its next attempt commits the work.
3. A step (agent or script) that would end ok while its commit leaves other files uncommitted fails, naming the files: "Build ended with notes.txt uncommitted in the worktree, which no step's commit holds: commit or remove them before the run goes on." The run goes to a person. The step's own work is still committed, and its commit says it failed.

**Proof.** Tests on a real temporary git repo:
- cut off, then resumed with no further edit: one commit holds the files;
- resumed with other edits too: one commit holds all of them;
- two cut-offs in a row: one commit holds both;
- a commit in between: its files stay out, and the rest is carried;
- a person's own session after a cut-off: their base is kept, and both sets of work are committed;
- a resumed attempt is told about the cut-off attempt's files;
- a dirty tree fails an agent step, and a script step, with the paths; a clean tree ends ok;
- a stray file after an attempt that had nothing to commit fails the next attempt, and is not committed;
- a commit a hook rejects fails the step, and the next attempt commits the work;
- a catch-up merge where main changes a file beside the conflicted one ends ok as one merge commit, and a cut-off attempt's work carried across it names none of main's files;
- a merge commit a hook rejects fails the step, and leaves the merge open with all of it, none committed;
- when what the commit left cannot be read, the step fails as not committed, its note "repo changes not read".

No test reads this machine's git config: every test gets an empty global git config and no system one, so a person's own settings (a hooks folder, signing, the default branch) never change what a test's git does.

**Decision for you.** None blocking. The design's Open Questions record what the review changed: where the carry is held, the new ending, script steps, and a person's base.

## Modified Files

- `plugins/factory/sfactory/flow.py`
  `carried` (new); `_close_outputs` commits the carried paths, fails a step whose commit fails, and fails a step that leaves others; `_end` and `_close_script` record that ending's class
- `plugins/factory/sfactory/outputs.py`
  `leaves` and `merge_brings` (new) beside `commit`, the open-merge rule written once
- `plugins/factory/sfactory/endings.toml`
  The kind `step.left_uncommitted`
- `plugins/factory/sfactory/endingsources.py`
  `StepSource` gives the new kind
- `tests/test_flow.py`
  `CutOffWorkTests`: the tests above
- `tests/test_catch_up.py`
  `SentBack`: the three merge cases, the rejecting hook in the fixture's own hooks folder
- `tests/test_script_outcomes.py`
  A failed script step's class is read from the close's record
- `tests/test_retry_rule.py`
  `NoBudget`: the test's own control files sit outside the repo
- `tests/isolation.py`
  Every test gets an empty global git config and no system one
- `tests/test_isolation.py`
  A stand-in global and system git setting never reach a test's git
- `tests/test_endings_sources.py`
  The new kind's contract case
- `tests/test_outputs.py`
  Drops a developer's scratch edit that the guard now refuses
- `docs/factory-sdlc.md`
  "Repo changes": the carry and the guard

Totals: 0 new, 13 modified, 0 deleted
