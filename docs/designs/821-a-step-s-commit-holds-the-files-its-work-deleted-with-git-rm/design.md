# #821: A step's commit holds the files its work deleted with git rm

**Design:** approved

## Description

`outputs.commit` runs `git add -A -- <paths>` with every path `outputs.uncommitted` returns. A path deleted with `git rm` is gone from index and tree, so git refuses the pathspec ("did not match any files") and the step's whole work stays uncommitted (runs 784 and 786). The fix: `outputs` reads git's two status letters per path (it already parses them and drops them) and adds only the paths that are not already staged deletions; then commits all of them. One owner stays: `outputs.commit`, for the ordinary close and the open merge.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/outputs.py` | Modify | `statuses` (built; first drafted as `changes`, a name `outputs.py` already has) reads each path with its status letters; `uncommitted` derives from it; `commit` stages by status in both paths |
| 2 | `tests/test_outputs.py` | Modify | Real-repo tests, one per staging state, for both commit paths |

## Technical Design

Root cause: the commit step treats "differs from HEAD" as "needs `git add`". A staged deletion differs from HEAD but needs no add. `git status --porcelain -z` says which is which (`D ` = deleted and staged, nothing in the tree).

Flow in `commit`: `statuses(root, paths)` gives `(xy, path)` pairs; add `-A` only paths whose `xy != "D "`; commit the rest of the list with `--only`, which takes the staged deletions along (reproduced in the task). Two more states fall out of reading status with `--no-renames`:

- `git mv` shows as `D ` (old) + `A ` (new). Today's parser reads the rename's source from the next entry and drops it, so the old path's deletion would stay staged and uncommitted under `--only`; with `--no-renames` both are plain entries, and the `R`/`C` special case is deleted. `touched` already names both paths.
- A file staged then deleted from the tree is `AD`: after `git add -A` it is in neither HEAD, index nor tree, and `git commit --only` would refuse it ("not known to git"). It is added (to clear the stale index entry) and left out of the commit list. Staged-then-edited (`AM`) and tracked-staged-then-deleted (`MD`) add and commit normally.

| Decision | Choice | Rationale |
|---|---|---|
| Tell paths apart | git's status letters, read by `statuses` | The ask: never try-and-read-the-error (`principles.root-cause`) |
| API | `statuses` new; `uncommitted` stays, returns `statuses`' paths | Only `commit` calls `uncommitted`; one parse, one owner (`principles.one-owner`) |
| Merge path | Same staging helper | Same defect on the same line; the merge commit has no `--only`, the index already holds deletions |
| Code vs agent | Entirely code | A commit is code (`principles.code-over-agent`); no flow or skill changes |

### Code Examples

```python
# plugins/factory/sfactory/outputs.py  (replaces `uncommitted`; `commit` below it)
def statuses(root: Path, paths: list[str]) -> list[tuple[str, str]]:
    """(status letters, path) of each of `paths` that differs from HEAD in the working tree, as git says it:
    the index letter then the tree letter ("D " is a deletion already staged). Renames are read as the deletion
    and the addition they are, so each path stands alone."""
    if not paths:
        return []
    found = _git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames", "--", *paths)
    return [(entry[:2], entry[3:]) for entry in found.split("\0") if len(entry) > 3]


def uncommitted(root: Path, paths: list[str]) -> list[str]:
    """Which of `paths` differ from HEAD in the working tree (what a step left for the factory to commit)."""
    return [path for _, path in statuses(root, paths)]


def _stage(root: Path, found: list[tuple[str, str]], extra: list[str] = ()) -> list[str]:
    """Stage what needs staging and name what the commit holds. A deletion already staged needs no `git add` (git
    refuses a pathspec that matches nothing). A file added and then deleted ("AD") is cleared from the index and is
    in no commit."""
    add = [path for xy, path in found if xy != "D "]
    if add := list(dict.fromkeys([*extra, *add])):
        _git(root, "add", "-A", "--", *add)
    return [path for xy, path in found if xy != "AD"]


def commit(root: Path, paths: list[str], message: str) -> str:
    """Commit only `paths` (what the step touched and left uncommitted), with the repo's own hooks and identity.
    A merge `catch_up` left open is committed whole, once no file of it still holds a conflict marker (OSError names
    those that do). Returns the new commit, or "" when there was nothing to commit."""
    if merging(root):
        open_ = conflicted(root)
        marked = [p for p in open_ if (root / p).is_file()
                  and re.search(rb"(?m)^(<<<<<<<|>>>>>>>) ", (root / p).read_bytes())]
        if marked:
            raise OSError("conflicts left unresolved in " + ", ".join(marked))
        _stage(root, statuses(root, paths), open_)
        _git(root, "commit", "-q", "-m", message)
        return _git(root, "rev-parse", "HEAD").strip()
    found = statuses(root, paths)
    left = _stage(root, found)
    if not left:
        return ""
    _git(root, "commit", "-q", "-m", message, "--only", "--", *left)
    return _git(root, "rev-parse", "HEAD").strip()
```

(In the file, `extra: list[str] = ()` is written `extra: Sequence[str] = ()` if `Sequence` is already imported there, else `extra: list[str] | None = None`; the build picks what the module already imports.)

## Principles

- principles.reuse: reads the status `uncommitted` already parses; `outputs.commit` stays the one commit path.
- principles.a-flow: no flow change; a step's close already runs `commit`.
- principles.generic: git behaviour only; no project named.
- principles.root-cause: the class is "staged state is not worktree state"; every staging state (rm, mv, staged+edited, staged+deleted) is handled by status letters, none by error handling.
- principles.simple: one new function, one helper, the rename special case deleted.
- principles.prior-art: `git commit --only` and porcelain v1 status, per git's own docs and the reproduction in the task.
- principles.scales: any number of paths; no per-path code.
- principles.a-setting: no tunable value.
- principles.one-owner: `statuses` is the one parse of status; `commit` the one committer.
- principles.one-pattern: no page.
- principles.decision-first: no report or page.
- principles.no-magic-values: status letters come from git; no timeout or count.
- principles.code-over-agent: all code, no agent step.

## Constraints & Verification

- No retry or error-matching on `did not match any files`.
- `commit` still returns "" when nothing is left; a path that is only `AD` yields no commit.
- Merge path still refuses conflict markers first, unchanged.
- No shim: `uncommitted` stays only because `commit` and tests read it; it keeps its name and meaning.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | git rm deletion | `tests/test_outputs.py` | unit on a real temp git repo | `git rm` a tracked file plus an edit and a new file; `commit` holds all three (`git show --name-status`), status clean; fails on today's code with the pathspec error |
| 2 | git mv rename | `tests/test_outputs.py` | same | commit holds the old path deleted and new added; clean |
| 3 | staged then edited | `tests/test_outputs.py` | same | `git add` then edit again; commit holds the final content; clean |
| 4 | staged then deleted | `tests/test_outputs.py` | same | new file `git add`ed then removed from the tree: nothing committed, clean; a tracked file staged-modified then removed: deletion committed |
| 5 | open merge with a rm | `tests/test_outputs.py` | same | merge left open by `catch_up`-style `git merge --no-commit`, a `git rm` among the paths: merge commit holds it, clean |

Reuse `git` and the temp-repo helpers from `tests/test_flow.py` (`make_project`), as `StepsLeave` does.

## Implementation Checklist

1. [x] Modify `plugins/factory/sfactory/outputs.py`: add `statuses`, rewrite `uncommitted` on it, add `_stage`, rewrite `commit` to use both.
2. [x] Add the five tests to `tests/test_outputs.py`.
3. [x] Run `python3 -m unittest tests.test_outputs` and fix what it reports.

## Acceptance Criteria

- [ ] `outputs.commit` commits a `git rm` deletion, a `git mv` rename, a staged-then-edited file and a staged-then-deleted file, in the ordinary and the open-merge path, leaving the worktree clean of them (`tests/test_outputs.py`).
- [ ] `outputs.statuses` is the only reader of `git status` letters and `commit` never adds a path whose status is `D ` (read the code).
- [ ] The `git rm` test fails on the old code with the pathspec error.
- [ ] A resume of runs 784 and 786 can commit their left files once deployed (follows from the first criterion; no code of its own).

## Open Questions

- [ ] `--no-renames` on status changes `uncommitted`'s output for renames (old path now included when named). Recommended: accept, because `touched` already names both paths and the old path's deletion must be committed.
- [ ] (Build) `outputs.py` already has a public `changes(root, before, after, rules)` (called by `flow.py` and `engine/engine/discuss.py`), so the reader the design calls `changes(root, paths)` would replace it. Built as `statuses(root, paths)`, with the same body, contract and docstring; the second acceptance criterion reads "`outputs.statuses`". Recommended: keep that name.
- [ ] (Build) With `commit` reading `statuses` directly, as the code example has it, `uncommitted` has no caller left (no test reads it either). Kept as the checklist says, as the list-of-paths view for the guard of task 806 ("a step that would end ok with uncommitted paths fails"). Recommended: 806 uses `uncommitted`, or removes it if it reads `statuses`.
- [ ] (Build) A new file that is staged and then deleted from the tree (`AD`) is cleared from the index only when `commit` is given its path. The flow gives `commit` the paths from `outputs.touched`, which compares two snapshots of the tree, and such a file is in neither. So a step that leaves one still leaves an `AD` entry in the index, and no commit. Nothing is lost (the file is gone), but `git status` is not clean. Recommended: a small follow-up task, outside this design's files.
