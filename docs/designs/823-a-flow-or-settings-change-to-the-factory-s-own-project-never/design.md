# #823: A flow or settings change to the factory's own project never turns its tests red

**Design:** approved

## Description

Tests of what the factory ships load this repository's own project (`sdlc.load(config.load(ROOT))`), so a valid change to its settings (pull request #819 patching Feature delivery's Design model) turns CI red, and the change opened by `flow-apply` is then never seen again. The fix: tests read the shipped parts or a fixture project, only the self-checks read the real settings, one conformance test holds the class, and the flows that open a pull request for a change wait on it through the delivery flows' own steps.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `tests/shipped.py` | Create | `shipped_project()`: the project of an empty temporary folder, so every flow, block and catalog entry is the factory's own |
| 2 | `tests/test_no_own_settings.py` | Create | The conformance test: no test module loads the repository's own project outside `SELF_CHECKS` |
| 3 | `tests/test_backlog.py` | Modify | 7 calls move to `shipped_project()`; the `sdlc.check(config.load(ROOT))` assertion (twice) leaves for the self-check list |
| 4 | `tests/test_report_steps.py` | Modify | 2 calls move to `shipped_project()` |
| 5 | `tests/test_delivery_flow.py` | Modify | `QuickChange` reads `shipped_project()`; its `check` assertion leaves |
| 6 | `tests/test_step_waits.py` | Modify | `CiWaits` reads `shipped_project()` |
| 7 | `tests/test_bindings.py` | Modify | Its module `CFG` reads `shipped_project().cfg`; the test pinning this project's own `decision` binding leaves (`sdlc check` runs `bindings.problems`) |
| 8 | `tests/test_targets.py` | Modify | Its `sdlc.check` of the root leaves: CI's `sfactory sdlc check` runs it |

Out of this change, by the principal's decision at the build: the waiting on the PR a flow or settings change opens (the
`checks` and `queue` steps in `flow-apply.json` and `settings-change.json`, the `opened` outcome in `flowsteps.py`, `cli.py` and
the two blocks, and `tests/test_flow_apply_waits.py`). Its root cause is a separate task: a step learns which PR is the run's by
asking the checkout (`gh pr view`), not the run.

## Technical Design

**Root cause.** 14 calls in 6 files read `ROOT`'s live project. Two kinds:

| Call | Kind | Where it goes |
|---|---|---|
| `test_backlog.py` 173, 298, 919, 1102, 1114, 1122 | pins what the factory ships | `shipped_project()` |
| `test_report_steps.py` 33, 80; `test_delivery_flow.py` 398; `test_step_waits.py` 120 | pins what the factory ships | `shipped_project()` |
| `sdlc.check(config.load(ROOT))` at `test_backlog.py` 1111 and `test_delivery_flow.py` 405 | asks if the real settings are valid | deleted: CI's `sfactory sdlc check` already runs it |
| `test_oscheck.py` 95 | asks if this repo keeps OS differences in hostos | stays, listed: self-check |
| `test_evals.py` 218 | reads this repo's declared `evals` tier | stays, listed: self-check of the real `.factory.toml` |

`factory_flows` is "the flows the project has not replaced": for a project of an empty folder it is every shipped flow, which is what the catalog test means. The count is 14 calls (some lines are `check` calls, not `load`); the conformance test below is the one list that must stay true.

**Conformance.** `tests/test_no_own_settings.py` parses each `tests/test_*.py` (and `engine/tests`, `runtime/tests`) with `ast`, and finds a call `config.load(...)`/`config.load_committed(...)`/`sdlc.load(...)`/`sdlc.check(...)` whose argument mentions `ROOT` (by name, directly or through a local assigned from it). Modules in `SELF_CHECKS = {"test_oscheck.py": "...", "test_evals.py": "..."}` (each with its reason) are exempt; a listed module that no longer loads ROOT fails too, so the list cannot rot. Same shape as `tests/test_every_test_runs.py`.

**The shipped-only project.** `shipped_project()` makes a temporary directory with a minimal `.factory.toml` and returns `sdlc.load(config.load(tmp))`; the folder is cached per process, the project loaded fresh on each call. No git needed if `config.load` accepts a plain folder (verify; else use `make_project` from `tests/test_flow.py` with `processes={}`).

**What a change shows after "Opened the PR".** *Out of this change (see the Files table): kept as the plan the separate task starts from.* Today the apply step ends the run ok. Reuse the delivery flows' own steps: after `apply`/`publish`, when it opened a PR, the run goes on to `factory:ci-checks` (waits on `ci.branch_passed`, `ci.branch_failed`, `pr.merged`, `pr.closed`) and then `factory:queue` (the lane lands it, as every change does). A red PR fails the run `checks`, which the Desk and the inbox already show for any run; a green one waits in the lane and the run shows "waiting" until it lands. A change committed live on the config branch opens nothing and reports no outcome, so the run ends ok as before.

| Decision | Choice | Rationale |
|---|---|---|
| Where tests read | shipped parts / fixture | The factory is an ordinary project: its tests hold for any valid settings |
| Validity of the real settings | the existing self-checks only | One owner; they say what is wrong in the settings |
| Conformance | AST test with a reasoned list | Fixes the class; the next call fails CI |
| Waiting on the PR | `ci-checks` + `queue` after an `opened` outcome | Both exist; script-step outcomes route (docs/factory-sdlc.md) |
| Red PR | run fails at `checks`, no way back | No build to repair; the run's failure is the signal, shown in every face |

## Code Examples

```python
# tests/shipped.py
"""The project every project starts from: the factory's own flows, blocks and catalog, no settings of any repo."""
import tempfile
from functools import lru_cache
from pathlib import Path

import isolation  # noqa: F401
from sfactory import config, sdlc


@lru_cache(maxsize=1)
def shipped_project() -> sdlc.Project:
    folder = Path(tempfile.mkdtemp(prefix="shipped-"))
    (folder / ".factory.toml").write_text("")
    return sdlc.load(config.load(folder))
```

```python
# tests/test_no_own_settings.py
"""No test's result depends on this repository's own settings: a test of what the factory ships reads `shipped.shipped_project()`
or a fixture project; whether the real settings are valid is asked only by the self-checks CI runs."""
import ast
import unittest
from pathlib import Path

import isolation  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ("tests", "engine/tests", "runtime/tests")
READS = {("config", "load"), ("config", "load_committed"), ("sdlc", "load"), ("sdlc", "check")}
SELF_CHECKS = {
    "test_oscheck.py": "asks whether this repository keeps every OS difference in hostos (the self-check `os check`)",
    "test_evals.py": "asks whether this repository's `.factory.toml` declares the evals tier its cases select",
}


def reads_root(tree: ast.Module) -> list[int]:
    """Lines of a call to one of READS whose arguments name ROOT."""
    lines = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and (node.func.value.id, node.func.attr) in READS
                and any(isinstance(n, ast.Name) and n.id == "ROOT" for a in node.args for n in ast.walk(a))):
            lines.append(node.lineno)
    return lines


class NoOwnSettings(unittest.TestCase):
    def modules(self):
        for folder in FOLDERS:
            yield from sorted((ROOT / folder).glob("test_*.py"))

    def test_no_test_reads_the_repositorys_own_project_outside_the_self_checks(self):
        for path in self.modules():
            lines = reads_root(ast.parse(path.read_text()))
            if path.name in SELF_CHECKS:
                continue
            with self.subTest(module=str(path.relative_to(ROOT))):
                self.assertEqual(lines, [], "reads this repository's own settings: use shipped.shipped_project() "
                                            "or a fixture project, or list the module in SELF_CHECKS with its reason")

    def test_a_listed_self_check_still_reads_the_repositorys_own_project(self):
        for name in SELF_CHECKS:
            path = next(p for p in self.modules() if p.name == name)
            self.assertTrue(reads_root(ast.parse(path.read_text())), f"{name} no longer reads it: delist it")


if __name__ == "__main__":
    unittest.main()
```

```json
// plugins/factory/sdlc/flows/flow-apply.json (steps; settings-change.json gets the same two after `publish`)
"steps": [
  {"id": "apply", "block": "factory:flow-apply", "stage": "Apply", "description": "Check the change and commit it, or open the PR",
   "exits": {"opened": "checks"}},
  {"id": "checks", "block": "factory:ci-checks", "stage": "Checks", "description": "Wait for the checks on the PR it opened: red fails the run, where every face shows it",
   "exits": {"merged": "end"}},
  {"id": "queue", "block": "factory:queue", "stage": "Land", "description": "Put it in the lane: green checks are its place in line"}
]
```
(`exits.ok` of `apply` stays "end" by `exits: {"ok": "end"}` so a live commit skips the two; the build agent writes it and `factory sdlc check` proves the routes.)

## Principles

- principles.reuse: `ci-checks`, `queue`, script-step outcomes, `make_project`/the ast pattern of `test_every_test_runs.py`; nothing new but one test helper.
- principles.a-flow: the waiting is flow steps, not code in the apply command.
- principles.generic: names no project; the factory is a project whose settings tests no longer read.
- principles.root-cause: the cause is tests reading live settings; one conformance test holds the class, not the one failing assertion.
- principles.simple: one helper, one test, two steps; no setting.
- principles.prior-art: pins of a repo's own config in CI are what linters' self-check jobs do; kept in `sdlc check`.
- principles.scales: a new flow or setting needs no test edit; the self-check list is the exception, with reasons.
- principles.a-setting: none needed; no value chosen.
- principles.one-owner: validity of the real settings is owned by `sdlc check`, `skillcheck`, `os check`.
- principles.one-pattern: no page.
- principles.decision-first: no page; the face is the run's own waiting/failed state.
- principles.no-magic-values: waits are CI and PR events; no timer.
- principles.code-over-agent: no agent step added.

## Constraints & Verification

- A test never loads `ROOT`'s project except the listed self-checks; new tests use `shipped_project()` or `make_project`.
- `apply` reports `opened` only when it opened or found a PR (its `url` is set); a live commit reports none.
- Do not keep the two `sdlc.check(config.load(ROOT))` assertions in tests: CI runs the same.
- Rule 12 (every face): no new setting; the run states already appear in the Desk, API and CLI.

## Testing Approach

| # | Test | File | Kind | Description |
|---|---|---|---|---|
| 1 | no test reads own settings | `tests/test_no_own_settings.py` | unit | the conformance, with the list rot check |
| 2 | the moved tests pass with `.factory/processes/feature-delivery.json` patching `design.model` present and absent | `tests/test_no_own_settings.py` (`APatchedProject`) | integration | runs a written-out list of the moved tests on a temp copy of the repository whose project is a fixture (an empty `.factory.toml` and #819's patch, none of this repository's settings); absent is CI itself |
| 3 | ~~opened PR is waited on and queued~~ (out of this change) | | | |

Reuse `make_project` (`tests/test_flow.py`).

## Implementation Checklist

1. [x] Create `tests/shipped.py`.
2. [x] Modify `tests/test_backlog.py`, `tests/test_report_steps.py`, `tests/test_delivery_flow.py`, `tests/test_step_waits.py` to read `shipped_project()`; delete the two real-settings `check` assertions.
3. [x] Create `tests/test_no_own_settings.py`.
4. [x] Modify `tests/test_bindings.py` and `tests/test_targets.py`, which the scan also found (Files rows 7 and 8).
   The waiting on the opened PR (the former items 4 to 6) is out of this change: see the note under the Files table.
5. [x] Run the tests named in Testing Approach and fix what they report, plus `sfactory sdlc check`.

## Acceptance Criteria

- [x] `tests/test_backlog.py`, `test_report_steps.py`, `test_delivery_flow.py`, `test_step_waits.py` pass with and without a project patch of `feature-delivery`.
- [x] `tests/test_no_own_settings.py` fails when a module outside `SELF_CHECKS` loads `ROOT`'s project.
- [x] All 14 calls are moved, deleted as a duplicate of the self-checks, or listed with a reason.
- [ ] ~~`flow-apply` and `settings-change` wait on the PR they opened (`checks`) and queue it (`queue`); a live commit ends the run at once.~~ Out of this change: the separate task on how a step learns the run's PR.
- [ ] PR #819 is re-run on the new base (done when this lands, by the principal's flow, not by this change).

## Open Questions

- [x] Does `config.load` accept an empty plain folder? Answered by the build: yes, `tests/shipped.py` uses one.
- [x] Should a green PR queue by itself or wait for the person? Answered at the approval: it queues by itself; the change made on a face is the yes.
- [x] Which module holds `factory step settings-change` (row 12)? Answered by the build: `plugins/factory/sfactory/cli.py` (`settings_change`, and `step`, which writes the outcome); there is no `settingsstep.py`.
- [x] The scan finds more than the 14 calls (build). Following the root by what it is, not its name, it also finds
  `Path(__file__).resolve().parents[1]` passed inline: `tests/test_bindings.py` (its module `CFG` and a test pinning this
  repository's `decision` binding), `tests/test_targets.py` (an `sdlc.check` of the root), `tests/test_ci_suites.py` (2) and
  `tests/test_engine_record.py`. Done in the design's own terms: `test_bindings` reads `shipped_project().cfg` and loses the
  test that pinned this project's own binding (`sdlc check` already runs `bindings.problems`); `test_targets`' check of the root
  is deleted as a duplicate of CI's `sfactory sdlc check`; `test_ci_suites` and `test_engine_record` ask about this repository's
  own workflows and deploy config and are listed in `SELF_CHECKS` with their reasons. Two test files outside the Files table changed.
- [x] **How the `checks` and `queue` steps find the PR (blocks items 5 and 6).** Answered by the principal: the narrower choice. The waiting
  leaves this change whole (routes, the `opened` outcome, its test); `FACTORY_PR` is not added. A step learning the run's PR from the
  run's record, as a declared input, is its own task and design, across the four blocks. What was found: `factory:ci-checks` and `factory:queue` run
  `factory pr checks "$(gh pr view --json number -q .number)"`: the PR of the branch the run's checkout is on. `flow-apply` and
  `settings-change` are light flows (no checkout: `test_task_flows_are_light_and_spend_nothing`), and the PR they open is on a
  branch of its own (`flowlib.branch`, `settingskinds.publish`), so as designed the step reads the checkout's branch: on the
  engine none (the step fails on an empty number), in a session on a feature branch someone else's PR. And ci-checks has no
  `checkout = false`, so adding it would make both flows take a worktree. Recommended: every step is told its run's PR once a
  step of the run left one (`FACTORY_PR`, set in `flow._env` from `delivery.run_pr` over the steps that left a PR link, and
  cleared by `tests/isolation.py`); the four blocks that ask `gh pr view` (ci-checks, queue, landed, unasked) read
  `${FACTORY_PR:-$(gh pr view --json number -q .number)}`; ci-checks and queue take `checkout = false`. Files added:
  `plugins/factory/sfactory/flow.py`, the four blocks, `tests/isolation.py`, `tests/test_isolation.py`, docs/factory-sdlc.md.
  The other way, if that is too wide: the two flows do not wait, and the open PR is only listed where the change was made.
- [x] Task 808's `conflict` outcome on `factory:ci-checks` (approval note 4). Answered by the narrower scope: these two flows take no
  `checks` step in this change, so they have nothing to route; the separate task routes it (`"conflict": "end"`, ending the run
  with that reason) when it adds the steps.
