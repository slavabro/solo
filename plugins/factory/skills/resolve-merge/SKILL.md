---
name: resolve-merge
description: Use when a flow's step resolves the merge of the default branch the factory left open in its worktree.
disable-model-invocation: true
metadata:
  department: engineering
---

# Resolve a merge's conflicts

The factory has merged the default branch into the run's branch. The merge is open in this worktree, with any
conflicts in it. You finish the resolution; the factory commits it, and the flow's later steps check it and push it.
What sent the run here (a check that found the conflict, the lane) is in the prompt's paragraph on why the step runs.

## 1. See both sides

- `git status` lists the files in conflict. When there are none and the prompt says a check on the merge failed,
  mend what the merge broke there, and only that; with neither, nothing is left to resolve: say so.
- For each file, read what each side changed and why: `git log --merge -p -- FILE`, the branch's own commits and the
  default branch's.

## 2. Resolve

- Keep what both sides meant. Take one side whole only when it holds everything the other one wanted.
- Change nothing the merge does not need: no tidying, no new behaviour.
- A generated file (a lock file, a snapshot) is made again by its tool, never joined by hand.
- Leave no conflict marker. Run no tests: the project's gate runs on the merge after you, then the flow's checks (CI
  once it is pushed), and a failure is sent back with its output.

## 3. When you must not

Stop and return the step's result as blocked, naming the file and why as your question, when:

- the two sides want different behaviour and keeping both is not possible: that choice is a person's;
- the conflict is in a file you may not write.

Leave what you could not resolve as it is. Do not commit, push, abort the merge or change the pull request.
