# Review: #900 — The full tests start only where a flow starts them

**Design:** [design.md](design.md)

## What This Does

Stops each project's test workflows from running the full tests on every pull-request push and every push to the
default branch. Those were 138 of the 154 runs measured on 26 to 29 Dec, about 8,000 job-minutes, and none of them
proved what lands.

- `factory ci init` now owns two things in each test workflow: the push trigger, which becomes the lane's branches
  only, and whether there is a pull-request trigger. Everything else in the workflow stays as the project wrote it. A
  workflow that already starts the tests only on the lane, however it is written, is left alone.
- A new setting, `[ci] pull_requests` (Off by default), keeps the pull-request trigger for a project that takes pull
  requests from outside its flows, such as contributors or a bot. Turning it on also adds the factory's concurrency
  block when the workflow has none. A workflow with its own concurrency block is refused and never overwritten.
- `factory ci check` fails on a test workflow that still starts the tests elsewhere, saying exactly what differs. It
  also names a workflow that waits on the tests' runs on the default branch, such as a deploy, because that workflow
  would never start again.
- A `[ci]` change rewrites the triggers in the same pull request. Saving CI's settings with nothing changed opens a
  pull request that rewrites only the triggers, so the Desk, the API and the CLI can all apply the fix. The confirm
  page lists every workflow the pull request rewrites.
- No trigger is rewritten while a run still waits for CI on a pull request's branch (an old test step from before
  891). The refusal shows on the preview, before anything starts. It names each run and how to end it: stop the run.
- The `ci.failed` and `ci.passed` events now give CI's verdict on the default branch's newest commit, wherever the
  factory ran it. Without this, dropping the push to main would silently stop support's CI cases and any flow that
  listens for these events.
- The Tests sentence says what starts the tests. It makes the "only where the factory starts them" promise only when
  every workflow keeps it; otherwise it names the first workflow that does not, and the fix.

## New Files

- `tests/test_ci_triggers.py`
  The rewrite in every form, the refusals, the problems `check` names, `branch_waits`, `init`, the `[ci]` change, GitHub's contract, and a replay of the measured runs
- `tests/fixtures/ci/runs-2026-12-26.json`
  The runs of the full tests from 26 Dec 12:00 to 29 Dec 14:00 UTC, each as its event, branch and workflow, read once from GitHub for the replay

## Modified Files

- `plugins/factory/sfactory/ci/settings.py`
  The new `[ci] pull_requests` key (true or false, default false): it is declared, held on the settings and checked when read
- `plugins/factory/sfactory/ci/write.py`
  CI's settings form reads and writes `pull_requests` under the name "Full tests on pull requests". False is never written to the file
- `plugins/factory/sfactory/ci/providers.py`
  The CI port gains `trigger_files` (the test workflows as the factory writes their triggers), `trigger_problems` (each one that starts the tests elsewhere) and `TriggerError`
- `plugins/factory/sfactory/ci/github.py`
  `on_block()`, the one reader of a workflow's `on:`, which `push_branches`, `on_events` and `triggers` all read. `triggers()` rewrites a GitHub workflow's `on:`: a push to `lane/**` only, and `pull_request` as the setting says (with the factory's concurrency when it adds one). Every other event, filter, comment and anchor stays. GitHub Actions implements both port methods over the full tests' workflows only, and names a `workflow_run` that would never start again
- `plugins/factory/sfactory/ci/control.py`
  `branch_waits(project)`: the open runs that wait on CI on a branch the new triggers never start. A `[ci]` change, and its preview, rewrite the test workflows' triggers beside the router, and are refused while such a run exists
- `plugins/factory/sfactory/ci/cli.py`
  `factory ci init` writes the test workflows' triggers, or names the waiting runs and writes none. `factory ci check` fails on a workflow that still starts the tests elsewhere
- `plugins/factory/sfactory/ci/fulltests.py`
  The full tests' sentence on every face says what starts them, and names a workflow that still starts them elsewhere. The new setting joins the Tests settings
- `engine/engine/desk/ci_pages.py`
  CI's settings form on the Desk gains a "When the full tests start" group with the one `pull_requests` select. The confirm page's note and `SETTINGS_INFO` say the PR rewrites the test workflows it lists
- `.github/workflows/ci.yml`
  This repository's test workflow, rewritten by `factory ci init`: a push to `lane/**` only and no `pull_request`. Its concurrency and jobs stay
- `docs/factory-ci.md`
  "The full tests": what starts them, the two triggers the factory owns, `[ci] pull_requests` and when to turn it on, and the refusal while runs wait
- `docs/factory-toml.md`
  `[ci] pull_requests` in the `[ci]` example and in the table of keys by home
- `tests/ci_contract.py`
  `TriggerContract`: the trigger rules every CI system's port keeps. Only the full tests' workflows are rewritten, they stay the full tests, and a second rewrite changes nothing
- `tests/test_ci.py`
  The stand-in CI system implements the two port methods and passes the contract. Tests that `[ci] pull_requests` is read, refused when not true or false, and written by the form, and that `factory ci status` shows it
- `tests/test_ci_fulltests.py`
  The sentence says what starts the tests and names a workflow that still starts them elsewhere. The settings test gains the `ci.pull_requests` row
- `engine/tests/test_ci_desk.py`
  Tests the `pull_requests` select in CI's settings form, its row in the Tests form's code group, and the confirm page's rewritten workflows
- `plugins/factory/sfactory/events.py`
  `ci.failed` and `ci.passed` are read from the runs on the default branch's newest commit (`--commit`), not from runs whose branch is the default branch, and keep the default branch as their `branch`
- `docs/factory-sdlc.md`
  "Events from GitHub": `ci.failed` and `ci.passed` are CI's verdict on the default branch's newest commit, wherever the factory ran it
- `tests/test_flow.py`
  `EventTests`: the default branch's CI events come from the runs on its newest commit, on a lane branch too

Totals: 2 new, 18 modified, 0 deleted

## Key Decisions

- Why read `ci.failed` and `ci.passed` by commit instead of retiring them? Support's CI cases and project flows listen
  for them. The lane already judges the default branch by its newest commit, so the events keep their meaning in a
  project whether or not it has been rewritten yet.
- Why a setting for pull-request runs, and not "skip the factory's own pull requests"? GitHub's pull-request filter
  can only match the target branch, never the source branch. A skip inside the workflow would still start a run and
  take a runner on every push, which is exactly the cost this task removes. Letting outside code run on the project's
  runners is a person's choice.
- Why refuse every trigger rewrite while an old branch wait is open? The ask says so, and it removes a port method.
  The cost: in a project not yet rewritten, every `[ci]` change waits too. That is why the refusal names how to end
  each run.

## Open Questions

- Should every `[ci]` change be refused while a run from before 891 still waits on a pull request's branch?
  Recommended: yes. The refusal names how to end each run (stop it), so a person can always clear the block.
- Turning `pull_requests` on adds a pull-request trigger for the default branch only, without the push's path
  filters. Recommended: accept, and say in the docs to add filters by hand.
- Other projects fail `factory ci check` until someone runs `factory ci init` there or saves CI's settings, from any
  face. Recommended: accept. A stale router workflow is caught the same way today, and the message names the fix.
- A support CI case opened on a pull request's branch before the rewrite will never be cleared by a passing run.
  Recommended: don't refuse over it (a case has no time limit); the docs say to close it in support.
- `ci.failed` and `ci.passed`: read them by the default branch's newest commit, or retire them? Recommended: read by
  commit. A commit that the branch moved past between two reads is not reported, as the lane does not read it either.
- `factory ci init` run on a laptop other than the engine's machine sees no waiting runs. Recommended: accept. Other
  commands read the run log the same way, and the Desk's change runs on the engine's machine.
- If GitHub's run list for the measured window no longer gives exactly 16, 43 and 95, the counts are kept as a record
  and no test asserts them. Recommended: accept. The replay proves the rule: only the landing's runs start.
- 891's part-2 design stays as 891's record, and this design is the one the build follows. Recommended: accept.
- The work is not split. Recommended: one task. Its 20 files serve one capability, and the events change is what
  stops the rewrite from silencing a signal.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
