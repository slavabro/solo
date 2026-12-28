# Review #806: a cut-off step's work is committed by its next attempt

**Verdict:** a small fix in how a step's commit is made (`flow.py`), with one new way a step can end, proved by eight tests.

**What is wrong.** A step commits what changed during its own attempt. If an attempt is cut off after editing, the next attempt starts with those edits already in place, counts them as not its own, and ends ok with nothing committed. Task 780 hit this: 13 files stayed uncommitted and the review gate had nothing to review.

**The fix.**
1. When an attempt of a step ends, its commit also takes in what earlier attempts of that step left uncommitted (cut off, or their commit failed). This works across any number of cut-offs. A file that a commit or merge brought in since then is left out. Each attempt still records the tree it began on, so what a resumed agent is told ("what changed since your last attempt") stays true.
2. A step (agent or script) that would end ok while its commit leaves other files uncommitted fails, naming the files: "Build ended with notes.txt uncommitted in the worktree, which no step's commit holds: commit or remove them before the run goes on." The run goes to a person. The step's own work is still committed, and its commit says it failed.

**Proof.** Tests on a real temporary git repo:
- cut off, then resumed with no further edit: one commit holds the files;
- resumed with other edits too: one commit holds all of them;
- two cut-offs in a row: one commit holds both;
- a commit in between: its files stay out, and the rest is carried;
- a person's own session after a cut-off: their base is kept, and both sets of work are committed;
- a resumed attempt is told about the cut-off attempt's files;
- a dirty tree fails an agent step, and a script step, with the paths; a clean tree ends ok.

**Decision for you.** None blocking. The design's Open Questions record what the review changed: where the carry is held, the new ending, script steps, and a person's base.

## Modified Files

- `plugins/factory/sfactory/flow.py`
  `carried` (new) and `_left` (new); `_close_outputs` commits the carried paths and fails a step that leaves others; `_end` and `_close_script` record that ending's class
- `plugins/factory/sfactory/endings.toml`
  The kind `step.left_uncommitted`
- `plugins/factory/sfactory/endingsources.py`
  `StepSource` gives the new kind
- `tests/test_flow.py`
  `CutOffWorkTests`: the eight tests above
- `tests/test_endings_sources.py`
  The new kind's contract case
- `tests/test_outputs.py`
  Drops a developer's scratch edit that the guard now refuses
- `docs/factory-sdlc.md`
  "Repo changes": the carry and the guard

Totals: 0 new, 7 modified, 0 deleted
