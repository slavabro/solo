---
name: quick-change
description: Builds, tests and documents a task by its short design in one pass. Use when the quick flow's build step runs.
argument-hint: <task key>
metadata:
  department: engineering
  needs: shell file-edit
---

# Build and document a change by its short design

The task key is the first word of `$ARGUMENTS` (the `#` is optional). The design step before you wrote the task's short
design (`factory task design-path KEY`), and nobody reviews or approves it: build what it says. A task of any size may
come this way; a bigger one has a longer design and a longer build, never a stop to ask for another flow.

The project's guidance, if given below or in `<sdlc dir>/guidance/quick-change.md`, adds its own rules for building.
Follow it and the repo's CLAUDE.md files for every folder you touch.

1. The task is the task file your step's context names (by hand, `factory task show KEY --json`): the ask and its
   comments are what to build and its acceptance criteria. No key: stop.
2. Read the design (none, in a run with no design step: the task's ask is the design). When building shows it is wrong (a file it missed, a stored thing it did not name), change the
   design file first, then build, and say what you changed in `build.md`.
3. Build by the design, with its tests, in the repo's existing patterns. Run the tests you add or touch as you go,
   by file, with the project's own test tool (its CLAUDE.md says which); after you, the flow's test step runs the
   project's tests of what you changed and proves the work, and a failure comes back to you here with its record.
   The full suite is CI's, never yours, here or in a subagent.
4. Fix the docs and CLAUDE.md lines the change made false, with minimal edits, and nothing else.
5. List in `build.md` the acceptance criteria you proved and any you could not. When the review's bar sent you
   findings, beside it keep `answers.json`, your answer to each by its key (when it sent none, the factory keeps an
   empty one); the review reads both. The factory commits what you leave.

Leave the task's status, labels and milestone alone: a flow moves a task, and closes it once its change
lands and its rollout is healthy. Never edit the project's rules (its skills folders, `.factory.toml`, the SDLC folder).

## When this step runs again

If your prompt has the paragraph "This step runs again. What sent it back: ...", read what failed or what the person
asked for: the paragraph, the task's comments (`factory task show KEY`) and the pull request's comments
(`gh pr view --comments`). When the tests failed, read what the paragraph quotes and follow "When the tests failed" in `implement-feature`'s skill
(`../implement-feature/SKILL.md`). Fix only that, and run the tests it names again, by name; the full suite is CI's, never yours, here or in a
subagent. When the review's bar sent it back, the paragraph lists the findings at the bar, each with its key: fix each, or, when you hold it stands, say why. Answer every one by its key in `answers.json` in your folder for kept files, in the shape the paragraph gives (`fixed` with what you changed, or `stands` with why, and the file and line or the test that shows it). One you leave without an answer comes back to you as not answered; one you answered that the next review still holds goes to the person with your answer beside it. When the paragraph says a merge is open and your step asks only to resolve it, resolve the conflicts `git status` shows and change nothing else.
