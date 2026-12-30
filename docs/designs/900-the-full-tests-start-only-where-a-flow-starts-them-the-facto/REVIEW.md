# Review: #900 — The full tests start only where a flow starts them

**Design:** [design.md](design.md)

## What This Does

Stops each project's test workflows from running the full tests on every pull-request push and every push to the
default branch. Those were 138 of the 154 runs measured on 26 to 29 Dec, about 8,000 job-minutes, and none of them
proved what lands.

- `factory ci init` now owns two things in each test workflow: the push trigger, which becomes the lane's branches
  only, and whether there is a pull-request trigger. Everything else in the workflow stays as the project wrote it.
- A new setting, `[ci] pull_requests` (off by default), keeps the pull-request trigger for a project that takes pull
  requests from outside its flows, such as contributors or a bot.
- `factory ci check` fails on a test workflow that still starts the tests elsewhere, and a `[ci]` change rewrites the
  triggers in the same pull request that changes the setting.
- No trigger is rewritten while a run still waits for CI on a branch (an old test step from before 891). The refusal
  names each such run and writes nothing.
- The Tests sentence on every face says what starts the tests and names any workflow that still starts them
  elsewhere. CI's settings form on the Desk gets a "When the full tests start" select.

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
  `triggers()` rewrites a GitHub workflow's `on:`: a push to `lane/**` only, and `pull_request` as the setting says. Every other event, filter, comment and anchor stays. GitHub Actions implements both port methods over the full tests' workflows only
- `plugins/factory/sfactory/ci/control.py`
  `branch_waits(project)`: the open runs that wait on a branch's CI. A `[ci]` change rewrites the test workflows' triggers beside the router, and is refused while such a run exists
- `plugins/factory/sfactory/ci/cli.py`
  `factory ci init` writes the test workflows' triggers, or names the waiting runs and writes none. `factory ci check` fails on a workflow that still starts the tests elsewhere
- `plugins/factory/sfactory/ci/fulltests.py`
  The full tests' sentence on every face says what starts them, and names a workflow that still starts them elsewhere. The new setting joins the Tests settings
- `engine/engine/desk/ci_pages.py`
  CI's settings form on the Desk gains a "When the full tests start" group with the one `pull_requests` select
- `.github/workflows/ci.yml`
  This repository's test workflow, rewritten by `factory ci init`: a push to `lane/**` only and no `pull_request`. Its concurrency and jobs stay
- `docs/factory-ci.md`
  "The full tests": what starts them, the two triggers the factory owns, `[ci] pull_requests` and when to turn it on, and the refusal while runs wait
- `docs/factory-toml.md`
  `[ci] pull_requests` in the `[ci]` example and in the table of keys by home
- `tests/ci_contract.py`
  `TriggerContract`: the trigger rules every CI system's port keeps. Only the full tests' workflows are rewritten, they stay the full tests, and a second rewrite changes nothing
- `tests/test_ci.py`
  The stand-in CI system implements the two port methods and passes the contract. Tests that `[ci] pull_requests` is read, refused when not true or false, and written by the form
- `tests/test_ci_fulltests.py`
  The sentence says what starts the tests and names a workflow that still starts them elsewhere. The settings test gains the `ci.pull_requests` row
- `engine/tests/test_ci_desk.py`
  Tests the `pull_requests` select in CI's settings form, and its row in the Tests form's code group

Totals: 2 new, 15 modified, 0 deleted

## Key Decisions

- Why does the control sit in CI's own settings form and not in the Tests form? Every `[ci]` setting is changed in
  that form today, and the Tests form lists `[ci]` settings as values with a link down to it. A second form would be a
  second way to do the same thing. The Tests form still shows the new setting, its home and what changing it does.
- Why refuse every trigger rewrite while a branch wait is open, not only one that drops a trigger? The ask says
  "refused while any run still waits on a branch's CI", and this removes a port method 891's draft needed. The only
  cost: turning the setting on waits for the few runs recorded before 891, which end with their pull requests.
- Why can a rewrite ignore one-line `on: push` workflows? The factory never counts such a workflow as the full tests,
  so the rewrite never sees one. It refuses one rather than guess.

## Open Questions

- Other projects fail `factory ci check` until someone runs `factory ci init` there or makes a `[ci]` change.
  Recommended: accept. A stale router workflow is caught the same way today, and the message names the fix.
- `factory ci init` run on a laptop other than the engine's machine sees no waiting runs. Recommended: accept. Other
  commands read the run log the same way, and the Desk's change runs on the engine's machine.
- Turning `pull_requests` on adds a pull-request trigger for the default branch only, without the push's path
  filters. Recommended: accept, and say in the docs to add filters by hand.
- If GitHub's run list for the measured window no longer gives exactly 16, 43 and 95, the replay test keeps what
  GitHub returns. Recommended: accept, because the rule it proves (only the landing's runs start) does not change.
- 891's part-2 design stays as 891's record, and this design is the one the build follows. Recommended: accept.
- The work is not split. Recommended: one task, because its 17 files serve one capability and none is usable alone.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
