# #806: A cut-off step's work is committed by its next attempt: a resumed build ended ok and left its changes uncommitted

**Design:** approved

## Description

A step commits only what it `touched` between its begin-snapshot and its end-snapshot (`flow._close_outputs`). When an attempt is cut off after editing, the next attempt of the same step begins with those edits already in its begin-snapshot, so no attempt ever "touched" them: the step ends ok, the files stay uncommitted, and every later step and the review gate work on top of them (task 780). The fix: the commit of an attempt that ends also takes in what earlier attempts of the same step left uncommitted; and a step that would end ok while its commit leaves other paths uncommitted fails with the paths.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/flow.py` | Modify | `carried` (new); `_close_outputs` commits the carried paths, fails a step whose commit fails, and fails an ok step whose commit leaves others; `_end` and `_close_script` record that ending's class |
| 1a | `plugins/factory/sfactory/outputs.py` | Modify | `leaves` and `merge_brings` (new) beside `commit`; the open-merge rule (`_merge_takes`) written once, which `commit` stages by and `leaves` reads (see Open Questions) |
| 2 | `tests/test_flow.py` | Modify | `CutOffWorkTests`: both behaviours on a real temporary git repo |
| 2a | `tests/test_catch_up.py` | Modify | `SentBack`: the open-merge branches of `leaves` and `merge_brings`; the rejecting hook in the fixture's own hooks folder, pinned by the repo's `core.hooksPath` (see Open Questions) |
| 2b | `tests/test_script_outcomes.py` | Modify | `cause` takes the class of the close's record (see Open Questions) |
| 2c | `tests/test_retry_rule.py` | Modify | `NoBudget`: the test's own control files sit outside the repo, not left uncommitted in it (see Open Questions) |
| 2d | `tests/isolation.py` | Modify | Every test process and its children get an empty global git config and no system one (see Open Questions) |
| 2e | `tests/test_isolation.py` | Modify | `test_no_test_reads_this_machines_git_config`: a stand-in global `core.hooksPath` and system `init.defaultBranch` never reach a test's git |
| 3 | `plugins/factory/sfactory/endings.toml` | Modify | The kind `step.left_uncommitted` (departure from the first design: see Open Questions) |
| 4 | `plugins/factory/sfactory/endingsources.py` | Modify | `StepSource` gives the new kind, with its `files` |
| 5 | `tests/test_endings_sources.py` | Modify | The new kind's contract case |
| 6 | `tests/test_outputs.py` | Modify | Drop the developer's scratch edit the guard now refuses (see Open Questions) |
| 7 | `docs/factory-sdlc.md` | Modify | "Repo changes": the carry and the guard |

## Technical Design

Root cause confirmed by reading: `_open_outputs` records `outputs.snapshot(root)` as `base` for every new step row, including a retry or resume of the same step after a failed/interrupted row. `outputs.touched(base, after)` then excludes the dead attempt's edits. (`_begin` with an *open* row reuses its recorded base, so only the new-row path is affected.)

Class of the bug: "work of this step" was defined as "what changed during this attempt". It is defined instead as "what changed since the step last left the tree committed": the earliest of the step's latest consecutive attempts that committed nothing.

```
attempt 2: base=T0 ── edits ── cut off (no output_end commit)
attempt 3: base=T1 (its own, holds attempt 2's edits) ── edits? ── after=T2
           carried(...) = (T0, paths that differ T0→T1); commit = touched(T1,T2) + those paths → one commit, named by the step
```

| Decision | Choice | Rationale |
|---|---|---|
| Where the carry is held | Worked out at the close by `flow.carried(run, row, record)`; each attempt's recorded `base` stays the tree it began on | `_no_progress` and changes.md read `base` as that tree; storing the carry there told a resumed agent nothing changed. No new column (a column is a new store version) |
| Where the earlier work is found | The step's earlier rows in the run log: their `outputs` records (`base`, `head`, `after`, `files`, `commit_sha`), walked back over rows cut off before they closed (no `after`) or whose commit failed (`files`, no `commit_sha`); the walk ends at one that committed or closed with nothing to commit | Chains across any number of cut-offs; works for rows whose `output_end` never ran |
| What is not carried | A path a commit since brought in (`head` moved: another step, the catch-up merge) or an open merge brings in (`outputs.merge_brings`) | Not this step's work; its paths are never named as the step's |
| Guard | `outputs.leaves(root, paths)`, beside `commit` and by its rule, gives the uncommitted non-ignored paths a commit of `paths` leaves out: read before the commit, its message says the step failed; read after the attempt, an ok step with any fails as `step.left_uncommitted`, class `contract`, naming them. A commit that raises fails the step as `step.not_committed`, and its next attempt carries the work | The ask's second criterion; caught at the step that sees it, not at the review gate. A kind of its own, since `step.not_committed` says the step's change could not be saved; a person must act, so a retry of the step is no help |
| Agent vs code | No agent step changes; all of it is code in the factory's close of a step (rule 11) | |

## Principles

- principles.reuse: the run log's `outputs` record, `touched`/`statuses`/`commit`, with `leaves` and `merge_brings` beside `commit`; one ending kind added because no existing sentence is true. Weighed: a new "carried paths" column (more state to keep in step), or committing everything dirty (loses the step's own boundary, sweeps a person's edits).
- principles.a-flow: no new process; the change is inside the step's close that every flow already runs.
- principles.generic: any step kind, project, client and OS; names nothing project-specific.
- principles.root-cause: the root is "a step's work = this attempt's delta"; fixed as "since the step last left the tree committed", plus a guard that catches any other source of dirt at the step itself.
- principles.simple: one helper for the carry, one for the leftover paths, one new ending kind; no setting.
- principles.prior-art: git's own model (a commit is the delta from the last commit, not from a session start); Temporal-style retries redo the activity from its start state, here the start state is the last committed one.
- principles.scales: derived per row from the run log; no list, no count.
- principles.one-pattern: no page; the failure shows through the existing ending text in every face.
- principles.decision-first: no page.
- principles.a-setting: none; nothing to tune.
- principles.one-owner: `outputs.py` owns snapshot/touched/commit and what a commit takes and leaves (`leaves`, `merge_brings`, one open-merge rule); `_close_outputs` stays the one place a step's commit is made.
- principles.no-magic-values: both rules derive from facts held (recorded `head`, `commit_sha`, `base`, the worktree's status); no timer or count.
- principles.code-over-agent: all code; no agent step touched.

## Constraints & Verification

- Carry only from the step's own earlier rows in the same run: rows cut off before their outputs closed, or whose close recorded files and no `commit_sha`; stop at one that committed or closed with nothing to commit.
- A person's session base stays the attempt's recorded base; the cut-off attempt's work is still carried and committed with theirs.
- Errors: a git failure while committing is `step.not_committed` and fails the step; leftover paths after the commit attempt are `step.left_uncommitted`; a step already failing keeps its own ending (the guard runs only for `ok`).
- Do not add a settings key or a column; do not read `.factory-run/` (excluded by the repo's git info) specially.
- The files list of a carried attempt includes the earlier attempts' files: that is the commit's content.

## Testing Approach

`CutOffWorkTests` in `tests/test_flow.py`, on a real temporary git repo with the file's fixtures, driven by `flow` entry points; no sleeping.

| # | Test | Proves |
|---|------|--------|
| 1 | `test_resumed_attempt_commits_the_cut_off_attempts_edits` | cut off, resumed with no edit: one commit holds the files |
| 2 | `test_resumed_attempt_commits_both_attempts_files` | resumed with other edits: one commit holds both |
| 3 | `test_carrying_chains_across_cut_offs` | two cut-offs in a row: one commit holds both |
| 4 | `test_a_commit_since_keeps_its_paths_and_the_rest_is_carried` | a commit between attempts: its paths stay out |
| 5 | `test_each_attempt_keeps_its_own_base_and_a_resumed_one_is_told_the_cut_off_paths` | bases differ; changes.md lists the cut-off paths |
| 6 | `test_a_persons_base_is_the_attempts_base_and_the_cut_off_work_goes_in_with_theirs` | a person's session base |
| 7 | `test_ok_step_with_a_dirty_worktree_fails_with_the_paths` | agent step: `step.left_uncommitted`, paths named |
| 8 | `test_a_script_step_on_a_dirty_worktree_fails_with_the_paths_and_on_a_clean_one_ends_ok` | script step, both trees |
| 9 | `test_an_attempt_that_closed_with_nothing_to_commit_ends_the_carry` | a stray file after an attempt with nothing to commit fails the next with `step.left_uncommitted`, uncommitted |
| 10 | `test_a_commit_that_fails_fails_the_step_and_the_next_attempt_commits_its_work` | a hook rejects the commit: the step fails as `step.not_committed`; the next attempt commits the work |
| 11 | `test_catch_up.SentBack.test_a_conflict_beside_a_clean_change_from_main_is_committed_whole_and_the_step_ends_ok` | `leaves`' open-merge rule: main's clean path is the merge's, the commit says ok |
| 12 | `test_catch_up.SentBack.test_a_cut_off_attempts_work_is_carried_across_a_merge_and_main_s_paths_are_not_the_steps` | `merge_brings`: the carry across an open merge names none of main's paths |
| 13 | `test_catch_up.SentBack.test_a_merge_commit_a_hook_rejects_fails_the_step_and_leaves_names_all_of_it` | a rejected merge commit: the step fails as `step.not_committed`, and `leaves` with no paths names the merge's and the step's paths |
| 14 | `test_a_worktree_that_cannot_be_read_after_the_commit_fails_the_step_as_not_committed` | `outputs.leaves` raises after the commit attempt: the step fails as `step.not_committed`, its note `repo changes not read` |

Also the new kind's case in `tests/test_endings_sources.py`, and `test_isolation.Isolation.test_no_test_reads_this_machines_git_config`.

## Implementation Checklist

1. [x] Add `carried` to `plugins/factory/sfactory/flow.py`, and `leaves` and `merge_brings` beside `commit` in `plugins/factory/sfactory/outputs.py`; `_close_outputs` commits the carried paths and applies the guard.
2. [x] Add the ending kind `step.left_uncommitted` and its source; record its class in `_end` and `_close_script`.
3. [x] Add the tests above.
4. [x] Run `python3 -m unittest tests.test_flow tests.test_flow_retries tests.test_endings_sources tests.test_outputs tests.test_catch_up` and fix what they report.

## Acceptance Criteria

- [x] `flow.carried` takes in the work of the step's latest attempts cut off before they closed or whose commit failed, chaining across any number of them, and leaves out paths a commit or merge since brought in, and stops at an attempt that closed with nothing to commit (tests 1–4, 9).
- [x] An attempt ending ok after a cut-off attempt leaves one commit holding the earlier attempt's edits, with or without its own edits (tests 1, 2).
- [x] `_close_outputs` fails an ok step with `step.left_uncommitted` naming the paths when its commit leaves others uncommitted, for agent and script steps (tests 7, 8).
- [x] No new setting or column; one ending kind.

## Open Questions

- [x] Does the dirty-worktree guard cover script steps too? Decided: yes. `_close_outputs` closes both kinds (`_close_script` goes through it, and `_execute` records a begin-tree through `_open_outputs`), which fits the ask's "no later step starts on top of a step's uncommitted work". A script step's own new files are its work and are committed; only paths in its begin-tree that its commit leaves out fail it (`CutOffWorkTests.test_a_script_step_on_a_dirty_worktree_fails_with_the_paths_and_on_a_clean_one_ends_ok`).
- [x] `tests/test_outputs.py` (not in the first Files table) asserted the old contract the guard reverses: a developer's edit made before the step stays uncommitted and the step still ends ok (`StepsLeave.test_each_step_leaves_one_commit_its_files_by_kind_and_kept_files`). Decided and built: drop that scratch edit from that test (its subject is the commit and kept files, which stand). Test 4 asserts that the step's own edit is committed without the edit that was not its own, which stays and is named.
- [x] Where the carry is held. Decided at the review's bar: not in the outputs record's `base`. `base` stays the tree each attempt began on, which `_no_progress` and changes.md read as such. Storing the carry there told a resumed agent nothing changed, and made two attempts look equal whenever a carry happened. The carry is worked out at the close: `flow.carried(run, row, record)` replaces `carried_base` and `_open_outputs` is back as it was. It walks back over the step's latest attempts that committed nothing, so it chains, and returns the earliest one's begin-tree and the paths that differ from it in this attempt's begin-tree. A path a commit since brought in (`head` moved: another step, the catch-up merge) or an open merge brings in (MERGE_HEAD) is not carried. So a catch-up merge no longer stops the carry, and its paths are never named as the step's. No new column: a column is a new store version (`runlog.py`).
- [x] A person-supplied base. With the carry no longer a base, the person's base is still the attempt's recorded base, so it "wins" where a base is read. The cut-off attempt's work goes into the step's commit with theirs, because it is the step's work. Leaving it out would fail the step on its own earlier work, the very bug (`test_a_persons_base_is_the_attempts_base_and_the_cut_off_work_goes_in_with_theirs`).
- [x] The guard's ending. Decided at the review's bar: a kind of its own, `step.left_uncommitted` ("{step} ended with {files} uncommitted in the worktree, which no step's commit holds: commit or remove them before the run goes on."), class `contract`, the class `step.moved_head` already uses for the factory's commit contract: a person changes it. `_end` and `_close_script` record that class as the row's cause. `step.not_committed` stays for a commit that failed. The leftover paths are worked out before the commit, so the step's own commit says it failed. This restates acceptance criteria 1, 3 and 4: `flow.carried` (not `carried_base`) chains across cut-offs and excludes paths that commits or merges since brought in; the guard fails with `step.left_uncommitted`; one ending kind is added, and no setting or column.
- [x] Main moved under the build (checks run 1 at 64aff38 failed on the PR's merge with main). #821 replaced `outputs.uncommitted` with `outputs.statuses` (renames read as their deletion and addition), and #784 added `read_only` steps and `ReadOnlyKeepsItsWord`. Decided and built: `_left` reads `outputs.statuses(root, ["."])` (since replaced by `outputs.leaves`, below); a `read_only` step keeps its own close (it commits nothing and fails as `step.changed_repo`), so the carry and the guard apply to steps that commit; and `test_a_read_only_step_that_wrote_only_its_folder_passes_and_a_writer_is_committed_as_ever` removes its stray `kept.py` before the writer step, as test 4's decision did for `test_outputs.py`.
- [x] The merge question asked for changes (one round): what a step's commit takes and what it leaves was decided in three places (`outputs.commit`, `flow._left`, `flow.carried`). Decided and built as asked: `outputs.leaves(root, paths)` and `outputs.merge_brings(root)` beside `commit`, the open-merge rule written once (`outputs._merge_takes`: the paths the index holds changed from HEAD, which git lists a merge's conflicted paths among), which `commit` stages by and `leaves` reads; `flow._left` is gone and flow.py calls `outputs._git` for none of this. `carried` walks back only over rows cut off before they closed (no `after`) or whose close recorded files and no `commit_sha`, and stops at one that closed with nothing to commit (test 9). A commit that raises fails the step as `step.not_committed`, merge open or not, and the next attempt carries the work (test 10); after the commit attempt, what `outputs.leaves(root, [])` reports fails an ok step as `step.left_uncommitted`. The open-merge lines have tests that fail without them (tests 11, 12). This adds `outputs.py` and `tests/test_catch_up.py` to the Files table (rows 1a, 2a).
- [x] The review's bar (round 4) asked that what a step's commit left have one answer, true in every state. A merge-mode commit a hook rejects leaves the merge open with all of it staged, so `leaves(root, [])` read the open merge as still to be committed and reported nothing, and `_close_outputs` failed the step on the raise by a rule of its own. Decided and built: `outputs.leaves(root)`, with no paths, is what the worktree holds uncommitted, a merge open or not (no commit is to come, so no merge rule applies); with paths it stays the prediction for a commit of them. `_close_outputs` takes its verdict from that one read, whether the commit raised or not: any path left fails an ok step; the ending is `step.not_committed` (git's words) when the commit raised, else `step.left_uncommitted`. Only when git failed and nothing could be read as left does the raise alone fail the step (`test_a_worktree_that_cannot_be_read_after_the_commit_fails_the_step_as_not_committed`, test 14). The commit message still says ok or failed from `leaves(root, paths)` read before the commit: the message is written before git runs, so a hook that passes and writes a file of its own cannot be foreseen there; the step's ending, read after, names that file. `flow.cause` takes the class of the close's record (`closed`), so a failed script row's class is named in one place. This adds `tests/test_script_outcomes.py` to the Files table (row 2b).
- [x] Checks run 3 at cd2c7e8 failed on `test_retry_rule.NoBudget.test_a_way_back_through_scripts_alone_asks_at_its_second_time_round_whatever_the_cause`: it writes its control files (`lint.ok`, `why.txt`) into the run's worktree between steps and never commits them, so the second `lint` ended ok on a worktree holding `why.txt` and the guard failed it as `step.left_uncommitted`, as this design means (test 9). The same old contract as `test_outputs.py` above. Decided and built: those files sit in a folder of the test's own beside the repo, and the commands read them there; what the test proves (a way back through scripts alone asks at its second time round) is unchanged. This adds `tests/test_retry_rule.py` to the Files table (row 2c).
- [x] The merge question asked for changes (round 3). (1) No test isolated git's config, so a test's git followed the person's global and system settings (`core.hooksPath`, signing, `init.defaultBranch`, `autocrlf`), and test 13 wrote its hook at a path `--git-path` resolved through them. Decided and built, as the class in its one owner: `tests/isolation.py` sets `GIT_CONFIG_GLOBAL` at an empty file it makes (outside the state folder, whose names `stores.py` declares; removed at exit) and `GIT_CONFIG_NOSYSTEM=1`, held by `test_isolation.Isolation.test_no_test_reads_this_machines_git_config`; `engine/tests/__init__.py` already imports `tests/isolation.py`, so the engine's tests get it unchanged. `runtime/tests` has no isolation entry and runs no git; recommended and taken: leave it, since importing the plain tests' isolation would bring the factory's state checks into the runtime's own job. Test 13 writes its hook in `self.base/hooks`, pinned by the repo's own `core.hooksPath`. (2) The fallback where what the commit left cannot be read had no test: test 14 now holds it. (3) REVIEW.md follows this design. This adds `tests/isolation.py` and `tests/test_isolation.py` to the Files table (rows 2d, 2e).
