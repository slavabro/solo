# #823: A flow or settings change to the factory's own project never turns its tests red

**Design:** drafting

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
| 7 | `plugins/factory/sdlc/flows/flow-apply.json` | Modify | `apply` routes `opened` to a new `checks` then `queue` |
| 8 | `plugins/factory/sdlc/flows/settings-change.json` | Modify | The same two steps after `publish` |
| 9 | `plugins/factory/sdlc/blocks/flow-apply.toml` | Modify | Declares `outcomes = ["opened"]` |
| 10 | `plugins/factory/sdlc/blocks/settings-change.toml` | Modify | Declares `outcomes = ["opened"]` |
| 11 | `plugins/factory/sfactory/flowsteps.py` | Modify | A step that opened a PR reports the `opened` outcome beside its summary |
| 12 | `plugins/factory/sfactory/settingsstep.py` | Modify | The same, where `factory step settings-change` opens its PR (build agent: find the module that holds that command) |
| 13 | `tests/test_flow_apply_waits.py` | Create | The two flows wait on and queue the PR they open, and end at once when nothing was opened |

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

**The shipped-only project.** `shipped_project()` makes a temporary directory with a minimal `.factory.toml` and returns `sdlc.load(config.load(tmp))`; the folder is cached per process. No git needed if `config.load` accepts a plain folder (verify; else use `make_project` from `tests/test_flow.py` with `processes={}`).

**What a change shows after "Opened the PR".** Today the apply step ends the run ok. Reuse the delivery flows' own steps: after `apply`/`publish`, when it opened a PR, the run goes on to `factory:ci-checks` (waits on `ci.branch_passed`, `ci.branch_failed`, `pr.merged`, `pr.closed`) and then `factory:queue` (the lane lands it, as every change does). A red PR fails the run `checks`, which the Desk and the inbox already show for any run; a green one waits in the lane and the run shows "waiting" until it lands. A change committed live on the config branch opens nothing and reports no outcome, so the run ends ok as before.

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
| 2 | the moved tests pass with `.factory/processes/feature-delivery.json` patching `design.model` present and absent | the 4 moved modules | unit | run both ways once by hand-of-the-build, via a temp copy of the folder (never committing #819's file) |
| 3 | opened PR is waited on and queued; live commit ends at once | `tests/test_flow_apply_waits.py` | unit | `flow.plan(shipped_project(), "flow-apply")`, and the routes |

Reuse `make_project` (`tests/test_flow.py`).

## Implementation Checklist

1. Create `tests/shipped.py`.
2. Modify `tests/test_backlog.py`, `tests/test_report_steps.py`, `tests/test_delivery_flow.py`, `tests/test_step_waits.py` to read `shipped_project()`; delete the two real-settings `check` assertions.
3. Create `tests/test_no_own_settings.py`.
4. Modify `plugins/factory/sfactory/flowsteps.py` and `plugins/factory/sfactory/settingsstep.py` to report `opened`; modify `plugins/factory/sdlc/blocks/flow-apply.toml` and `plugins/factory/sdlc/blocks/settings-change.toml` to declare it.
5. Modify `plugins/factory/sdlc/flows/flow-apply.json` and `plugins/factory/sdlc/flows/settings-change.json` with the `checks` and `queue` steps.
6. Create `tests/test_flow_apply_waits.py`.
7. Run the tests named in Testing Approach and fix what they report, plus `sfactory sdlc check`.

## Acceptance Criteria

- [ ] `tests/test_backlog.py`, `test_report_steps.py`, `test_delivery_flow.py`, `test_step_waits.py` pass with and without a project patch of `feature-delivery`.
- [ ] `tests/test_no_own_settings.py` fails when a module outside `SELF_CHECKS` loads `ROOT`'s project.
- [ ] All 14 calls are moved, deleted as a duplicate of the self-checks, or listed with a reason.
- [ ] `flow-apply` and `settings-change` wait on the PR they opened (`checks`) and queue it (`queue`); a live commit ends the run at once.
- [ ] PR #819 is re-run on the new base (done when this lands, by the principal's flow, not by this change).

## Open Questions

- [ ] Does `config.load` accept an empty plain folder? Recommended: yes; if not, use `make_project(processes={})`.
- [ ] Should a green PR queue by itself or wait for the person? Recommended: queue by itself, because the person already asked for the change on the Desk.
- [ ] Which module holds `factory step settings-change` (row 12)? The build agent finds it with `grep -rn settings-change plugins/factory/sfactory`.
