# #806: A cut-off step's work is committed by its next attempt: a resumed build ended ok and left its changes uncommitted

**Design:** approved

## Description

A step commits only what it `touched` between its begin-snapshot and its end-snapshot (`flow._close_outputs`). When an attempt is cut off after editing, the next attempt of the same step begins with those edits already in its begin-snapshot, so no attempt ever "touched" them: the step ends ok, the files stay uncommitted, and every later step and the review gate work on top of them (task 780). The fix: an attempt that follows a cut-off attempt of the same step starts from that attempt's begin-tree, so the work of both is its own; and a step that would end ok with the worktree still dirty fails with the paths.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/flow.py` | Modify | `carried_base` (new); `_open_outputs` uses it; `_close_outputs` fails an ok step that leaves the worktree dirty |
| 2 | `tests/test_flow.py` | Modify | Tests of both behaviours on a real temporary git repo |

No rules file changes: `step.not_committed` (`endings.toml`) already says "What {step} changed could not be saved as a commit" and quotes `said`.

## Technical Design

Root cause confirmed by reading: `_open_outputs` records `outputs.snapshot(root)` as `base` for every new step row, including a retry or resume of the same step after a failed/interrupted row (`_begin`, `flow.py` ~1794). `outputs.touched(base, after)` then excludes the dead attempt's edits. (`_begin` with an *open* row reuses its recorded base, so only the new-row path is affected.)

Class of the bug: "work of this step" was defined as "what changed during this attempt". It is defined instead as "what changed since the step last left the tree clean": the begin-tree of the earliest consecutive attempt of the step that committed nothing, while HEAD has not moved.

```
attempt 2: base=T0 ── edits ── cut off (no output_end commit)
attempt 3: base=T0 (carried) ── edits? ── after=T2
           touched(T0,T2) = attempt 2's paths + attempt 3's → one commit, named by the step
```

| Decision | Choice | Rationale |
|---|---|---|
| Where the earlier work is found | The previous row of the same step in the run log: its `outputs` record (`base`, `head`, `commit_sha`), already stored | No new field or table (principles.reuse); works for cut-off rows whose `output_end` never ran, and chains across any number of cut-offs because each carried base is itself recorded |
| When a base is carried | Previous attempt of the step has no `commit_sha` and its `head` equals the current HEAD | Derived from facts held (no flag, no timer). A moved HEAD (another step committed, a merge) means the old base would claim others' work, so a fresh base is taken |
| Guard | After the commit, an ok step whose worktree still has uncommitted, non-ignored paths fails as `step.not_committed` with the paths in `said` | The ask's second criterion; covers dirt from any source (a person's edit, a carry not possible after a merge), caught at the step that sees it, not the review gate. Reuses the existing ending kind, so every face shows it (rule 12) |
| Agent vs code | No agent step changes; all of it is code in the factory's close of a step (rule 11) | |

## Code Examples

```python
# plugins/factory/sfactory/flow.py — new, beside _open_outputs
def carried_base(run: runlog.Run, row: runlog.StepRow) -> str:
    """The tree an attempt starts from when the attempt before it, of the same step, left its work uncommitted (cut off,
    or ended with nothing committed) and nothing was committed since: that attempt's own begin-tree, so its work is this
    step's work and this attempt's commit holds it. "" when there is nothing to carry (take a fresh snapshot)."""
    earlier = next((s for s in reversed(run.steps) if s.seq < row.seq and s.step == row.step), None)
    if earlier is None:
        return ""
    record = next((o for o in runlog.outputs(run.id) if o["seq"] == earlier.seq), None)
    root = Path(run.root)
    if not record or not record["base"] or record["commit_sha"] or not outputs.is_repo(root):
        return ""
    return record["base"] if record["head"] == outputs.head(root) else ""
```

```python
# plugins/factory/sfactory/flow.py — replaces _open_outputs
def _open_outputs(run: runlog.Run, row: runlog.StepRow, base: str = "") -> None:
    """A step attempt starts: its output folder, the working tree it starts from (`base`: the tree a person's
    session started from, when the step's work is already done; else the tree an earlier attempt of this step left
    uncommitted began on, `carried_base`; else the tree as it is) and the commit it starts on (`head_moved` reads it)."""
    outputs.folder(run.id, row.step, row.attempt).mkdir(parents=True, exist_ok=True)
    root, head = Path(run.root), ""
    try:
        base = base or carried_base(run, row) or outputs.snapshot(root)
    except OSError:
        base = ""
    with contextlib.suppress(OSError):
        head = outputs.head(root) if outputs.is_repo(root) else ""
    runlog.output_begin(run.id, row.seq, row.step, row.attempt, base, head)
```

```python
# plugins/factory/sfactory/flow.py — in _close_outputs, the try block and what follows it (the rest unchanged)
    try:
        after = outputs.snapshot(root)
        files = outputs.changes(root, record["base"], after, outputs.sort_rules(project.cfg))
        made = outputs.commit(root, outputs.touched(root, record["base"], after),
                              commit_message(project, run, row, entry, ok, files))
        if ok and outputs.is_repo(root) and not outputs.merging(root) and (left := outputs.uncommitted(root, ["."])):
            raise OSError("left uncommitted: " + ", ".join(left))  # no later step or review starts on top of it
    except OSError as e:
        ok = ok and not outputs.merging(root)  # a step that left the merge open has not done its work
        notes.append(f"repo changes not committed: {e}")
        unsaved = endingsources.StepSource().ending(endingsources.StepFact(name, "not_committed", runlog.CHANGE, lines,
                                                                           said=str(e)))
```

(Note the existing `ok and not merging` line: a leftover-paths failure sets `ok` false only when no merge is open, so the guard's own raise must fail the step too; the build writes it as `ok = False` for that branch: `ok = False if left else ok and not outputs.merging(root)`, with `left` initialised to `[]` before the try.)

## Principles

- principles.reuse: the run log's `outputs` record, `touched`/`commit`/`uncommitted`, the `step.not_committed` ending; no new table, field or kind. Weighed: a new "carried paths" column (more state to keep in step), or committing everything dirty (loses the step's own boundary, sweeps a person's edits).
- principles.a-flow: no new process; the change is inside the step's close that every flow already runs.
- principles.generic: any step kind, project, client and OS; names nothing project-specific.
- principles.root-cause: the root is "a step's work = this attempt's delta"; fixed as "since the step last left the tree committed", plus a guard that catches any other source of dirt at the step itself.
- principles.simple: one helper, one derived base, one check; no setting.
- principles.prior-art: git's own model (a commit is the delta from the last commit, not from a session start); Temporal-style retries redo the activity from its start state, here the start state is the last committed one.
- principles.scales: derived per row from the log; no list.
- principles.a-setting: none; nothing to tune.
- principles.one-owner: `outputs.py` owns snapshot/touched/commit; `_close_outputs` stays the one place a step's commit is made.
- principles.one-pattern: no page; the failure shows through the existing ending text.
- principles.decision-first: no page.
- principles.no-magic-values: both rules derive from facts held (recorded `head`, `commit_sha`, `base`, the worktree's status); no timer or count.
- principles.code-over-agent: all code; no agent step touched.

## Constraints & Verification

- Carry only from the immediately previous row of the same step in the same run; never across a moved HEAD, never after a recorded commit.
- A person-supplied `base` (the session path) wins over a carried one.
- Errors: a git failure while carrying falls to `base = ""` as `_open_outputs` already does; a dirty tree after the commit fails an ok step with `step.not_committed` naming the paths; a step already failing keeps its own ending (the guard runs only for `ok`).
- Do not add a settings key, a column, or a new ending kind; do not read `.factory-run/` (excluded by the repo's git info) specially.
- The files list of a carried attempt includes the earlier attempt's files: that is the commit's content.

## Testing Approach

| # | Test | File | Kind | Description |
|---|------|------|------|-------------|
| 1 | `test_resumed_attempt_commits_the_cut_off_attempts_edits` | `tests/test_flow.py` | unit (real temp git repo) | attempt 1 edits `a.txt`, ends interrupted with no commit; attempt 2 ends ok with no edit; one commit holds `a.txt` |
| 2 | `test_resumed_attempt_commits_both_attempts_files` | `tests/test_flow.py` | unit | as 1, attempt 2 also edits `b.txt`; one commit holds both, message lists both |
| 3 | `test_no_carry_when_head_moved` | `tests/test_flow.py` | unit | a commit between attempts: fresh base, no earlier paths in the files list |
| 4 | `test_ok_step_with_a_dirty_worktree_fails_with_the_paths` | `tests/test_flow.py` | unit | dirt present before the step (not carried): the step ends failed, `step.not_committed`, the path named; a clean tree ends ok |

Reuse the repo and run fixtures of `tests/test_flow.py` (`make_project`, `write_run`, the `GIT` helper) and drive attempts by `flow` entry points as its existing step tests do; no sleeping.

## Implementation Checklist

1. [x] Add `carried_base` to `plugins/factory/sfactory/flow.py` and use it in `_open_outputs`.
2. [x] Add the leftover-paths guard to `_close_outputs` in `plugins/factory/sfactory/flow.py`.
3. [x] Add tests 1–4 to `tests/test_flow.py`.
4. [x] Run `python3 -m unittest tests.test_flow tests.test_flow_retries` and fix what they report.

## Acceptance Criteria

- [x] `flow.carried_base` returns the earlier same-step attempt's base only when it recorded no `commit_sha` and HEAD equals its recorded `head` (tests 1–3).
- [x] An attempt ending ok after a cut-off attempt leaves one commit holding the earlier attempt's edits, with or without its own edits (tests 1, 2).
- [x] `_close_outputs` fails an ok step with `step.not_committed` naming the paths when the worktree is dirty after its commit (test 4).
- [x] No new setting, column or ending kind.

## Open Questions

- [ ] Should the dirty-worktree guard also run for steps that make no commit by design (script steps with `after` actions)? Recommended: yes for agent steps only, as `_close_outputs` is their close; script steps are not changed here, because they have no begin-tree.
- [ ] The question above assumes `_close_outputs` closes only agent steps. It closes script steps too (`_close_script`), and they do record a begin-tree (`_execute` calls `_open_outputs`). Built as the Code Examples place it: the guard is in `_close_outputs`, so it holds for both kinds, which matches the ask's "no later step starts on top of a step's uncommitted work". Recommended: keep it.
- [ ] `tests/test_outputs.py` (not in the Files table) asserted the old contract the guard reverses: a developer's edit made before the step stays uncommitted and the step still ends ok (`StepsLeave.test_each_step_leaves_one_commit_its_files_by_kind_and_kept_files`). Recommended, and built: drop that scratch edit from that test (its subject is the commit and kept files, which stand), and assert in test 4 that the step's own edit is committed without the edit that was not its own, which stays and is named.
