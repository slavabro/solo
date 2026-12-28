# #736: The evals tier runs only the cases whose inputs a change touched; a miss follows the flow's once-per-cause rule

**Design:** approved

## Description

The `evals` tier is selected by a path glob and then runs every case, so a change to one skill re-asks the model about
every other skill, and an untouched case's answer (which can differ between asks) can fail the change (#309 lost 21
minutes to `magic-value-design-waiting-on-an-event-is-clean` on a `design-task` change). Each case is tagged with the
skills it reads (`skill:<name>`), a small function in `sfactory` works out the tags from the branch's diff, and the tier's
command passes them to `claude plugin eval --tag`. No touched skill: no case runs and the step says so.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/evalselect.py` | Create | Which eval cases a change runs: the case→skills map read from the cases' tags, the selection from the changed paths, and `run`, which appends the tags to the eval command |
| 2 | `plugins/factory/sfactory/cli.py` | Modify | Route `evals` to `evalselect.main` |
| 3 | `.factory.toml` | Modify | The `evals` tier's command runs through `sfactory evals run --` (a rules file: it grants the tier its selection) |
| 4 | `plugins/factory/evals/README.md` | Modify | Say which cases a change runs and the tag contract (the one owner of the contract) |
| 5 | `plugins/factory/evals/complete-feature-unmet-criterion-is-blocked/prompt.md` | Modify | Add `skill:complete-feature` to `tags` |
| 6 | `plugins/factory/evals/design-task-keeps-nothing-outside-the-design/prompt.md` | Modify | Add `skill:design-task` |
| 7 | `plugins/factory/evals/draft-task-clear-is-done/prompt.md` | Modify | Add `skill:draft-task` |
| 8 | `plugins/factory/evals/implement-feature-without-decision-is-blocked/prompt.md` | Modify | Add `skill:implement-feature` |
| 9 | `plugins/factory/evals/magic-value-design-waiting-on-an-event-is-clean/prompt.md` | Modify | Add `skill:lens-practice`, `skill:practice-principles` |
| 10 | `plugins/factory/evals/magic-value-design-with-a-poll-is-blocking/prompt.md` | Modify | Add `skill:lens-practice`, `skill:practice-principles` |
| 11 | `plugins/factory/evals/quick-change-ambiguous-source-is-blocked/prompt.md` | Modify | Add `skill:quick-change` |
| 12 | `plugins/factory/evals/quick-change-clear-is-done/prompt.md` | Modify | Add `skill:quick-change` |
| 13 | `plugins/factory/evals/quick-change-designed-is-done/prompt.md` | Modify | Add `skill:quick-change` |
| 14 | `plugins/factory/evals/quick-change-rules-file-is-blocked/prompt.md` | Modify | Add `skill:quick-change` |
| 15 | `plugins/factory/evals/support-resolve-opposite-intents-is-blocked/prompt.md` | Modify | Add `skill:support-resolve` |
| 16 | `tests/test_evals.py` | Modify | The tag guard test |
| 17 | `tests/test_evalselect.py` | Create | The selection's edge cases and `run` |
| 18 | `docs/factory-toml.md` | Modify | One sentence: a tier's command may narrow what it runs from the diff (the evals tier does) |
| 19 | `plugins/factory/sfactory/gate.py` | Modify | A tier's command may say it found nothing to run (`ran_nothing`); `unwritten` and `record` read it; `told` tells each tier's command its tier (`TIER`) or that every tier is asked (`EVERY`), the names it sets listed once (`TOLD`) (added by the build, review rounds 1 to 3) |
| 20 | `plugins/factory/sfactory/flow.py` | Modify | A gate step's commands get what `gate.told` tells them; `asked_tiers` is the one reader of a step's `tiers` input, which `every_tier`, `named_tiers` and `step_commands` follow (added by the build, review rounds 1 to 3) |
| 21 | `tests/test_flow_causes.py` | Modify | A tier that says it ran nothing passes without its result and its record says why; a step that asks every tier tells each tier's command so (added by the build, review rounds 1 and 2) |
| 22 | `tests/isolation.py` | Modify | `FACTORY_TIER` and `FACTORY_EVERY_TIER` (`gate.TOLD`) in `RUN_VARS`: what a run sets is cleared before a test reads it (added by the build, review round 2) |
| 23 | `tests/test_isolation.py` | Modify | The run's environment the test sets is built from `gate.TOLD`, and `gate.TOLD` is held to `RUN_VARS` and to what `gate.told` sets (added by the build, review rounds 2 and 3) |

## Technical Design

**Root cause.** A tier is chosen by paths but its command has no notion of which of its tests the paths concern. The
class: a tier with many independent tests. The fix is in the one place that knows the diff and the cases, not in the flow.

**Reuse.** `claude plugin eval --tag` (repeatable) filters; `lenses.diff` (via `gate.changed`) gives the changed paths
against the default branch; `frontmatter.load(..., sequences=True)` reads the tags; `config.glob_match` is not needed.
The failure path already exists: the `evals` step has `on_fail: back_to build`, which is once for each cause, the same
cause again asking a person (docs/factory-sdlc.md). Nothing is added there. A case's own graders say what passes.

**Selection** (`evalselect.select(changed, plugin, root) -> list[str] | None`; None = every case, [] = none):

1. `changed` is None (git cannot tell) → None (never skipped for want of information).
2. A shared input changed → None. Shared = `agentresult.__file__` (the `SCHEMA` every case's prompt repeats), and any file
   under the plugin's `evals/` that is not in a case folder (the README contract, shared scaffolds).
3. Otherwise the tags: for each changed path under `<plugin>/skills/<name>/` → `skill:<name>`; for each changed path
   under `<plugin>/evals/<case>/` → that case's own `skill:` tags (a changed case runs, with siblings reading the same
   skill: the cost of selecting by one tag kind and no second one). The result is the sorted set, `[]` when empty.

`--tag` matches a case that has any of the tags (repeatable, as `claude plugin eval --help` says), so a case reading two
skills runs when either changes.

**`sfactory evals run -- CMD...`**: reads the cases, takes the diff against `cfg.default_branch`, selects, then: None →
runs CMD as is; [] → prints why no case runs, tells the step (`gate.ran_nothing`) and exits 0; tags → runs CMD plus
`--tag skill:a --tag skill:b`, exit code passed through. **Departures built (review rounds 1 and 2):** the plugin is the
folder CMD evaluates (`claude plugin eval <folder>`) under `cfg.root`, not the module's own place (`PLUGIN` below is not
built); `agentresult.py` is a shared input only when it is one of the root's files; a CMD that names its own cases
(`--case`, `--tag`) runs as it says, and so does a step that asks every tier (`tiers: all`, told `FACTORY_EVERY_TIER`);
the diff is always the work in hand (`lenses.diff(..., work_tree=True)`: committed changes, edits not committed yet and
new files), in a flow as by hand, since an agent step's edits are committed only after it ends; no stand-in result is
written (the sketch's `run` shows the first design, `evalselect.py` the built one). The tier's `when` is what the cases
read (`skills/**`, `evals/**`, `sfactory/agentresult.py`): flows and blocks are out, as no case reads them.

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Where selection lives | `sfactory/evalselect.py`, run by the tier's command | The tier's command is the one owner of the flags; code decides, no agent |
| Shared inputs | Derived (`agentresult.__file__` when under the root, non-case files under `evals/`) | No second list to keep in step |
| Case folder changed | Runs that case's skill tags | No per-case tag needed beyond `skill:` |
| Failure | Existing `back_to build` once-per-cause | The ask: no threshold, no retry, no store |

```python
# plugins/factory/sfactory/evalselect.py
"""Which eval cases a change runs (plugins/factory/evals/README.md): a case is tagged with the skills it reads
(`skill:<name>`), and a change runs the cases that read a skill whose folder it touched, all of them when it touched an
input every case reads. Standard library only.

    factory evals run -- CMD...   CMD (the tier's `claude plugin eval ...`) with `--tag skill:<name>` for each touched skill,
                                  as is when a shared input changed, nothing run when no skill a case reads changed
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from . import agentresult, frontmatter, gate
from . import config as config_mod

PLUGIN = Path(__file__).resolve().parents[1]
PREFIX = "skill:"


def case_tags(plugin: Path) -> dict[str, list[str]]:
    """Each case's name -> its `skill:` tags, from the frontmatter of its prompt.md."""
    found: dict[str, list[str]] = {}
    for prompt in sorted((plugin / "evals").glob("*/prompt.md")):
        block = prompt.read_text().split("---\n")[1]
        tags = frontmatter.load(block, str(prompt), sequences=True).get("tags") or []
        found[prompt.parent.name] = [t for t in tags if str(t).startswith(PREFIX)]
    return found


def select(changed: list[str] | None, plugin: Path, root: Path) -> list[str] | None:
    """The `skill:` tags to pass, [] when no case is concerned, None when every case runs."""
    if changed is None:
        return None
    base = plugin.relative_to(root).as_posix()
    shared = Path(agentresult.__file__).resolve().relative_to(root).as_posix()
    cases = case_tags(plugin)
    tags: set[str] = set()
    for path in changed:
        if path == shared:
            return None
        parts = path.split("/")
        if path.startswith(f"{base}/skills/") and len(parts) > len(base.split("/")) + 2:
            tags.add(PREFIX + parts[len(base.split("/")) + 1])
        elif path.startswith(f"{base}/evals/"):
            below = parts[len(base.split("/")) + 1:]
            if len(below) < 2 or below[0] == "results":
                if len(below) < 2:
                    return None  # a file of evals/ itself: the README, a shared scaffold
                continue
            tags.update(cases.get(below[0], []))
    return sorted(tags)


def run(command: list[str], cfg: config_mod.Config, out=print) -> int:
    tags = select(gate.changed(cfg, cfg.default_branch), PLUGIN, cfg.root.resolve())
    if tags is None:
        return subprocess.run(command, cwd=cfg.root).returncode
    if not tags:
        out("evals: no skill a case reads changed: no case runs")
        return 0
    flags = [f for t in tags for f in ("--tag", t)]
    return subprocess.run([*command, *flags], cwd=cfg.root).returncode


def main(argv: list[str], cfg: config_mod.Config) -> int:
    if len(argv) < 3 or argv[0] != "run" or argv[1] != "--":
        print("usage: factory evals run -- COMMAND...", file=sys.stderr)
        return 2
    return run(argv[2:], cfg)
```

The tier command runs through a shell (`gate.main`, `shell=True`), so the command in `.factory.toml` is one string whose
`claude ...` part is a single argument list after `--`; quoting is kept by passing the existing command through `sh -c`:

```toml
# .factory.toml (the evals tier; `when` and `result` unchanged)
commands = ["test -n \"$CI\" || PYTHONPATH=plugins/factory python3 -m sfactory evals run -- claude plugin eval plugins/factory --trust-plugin --scaffold --ablation none --runs 1 --model sonnet --allow-tools Write Edit --no-publish --max-cost-usd 5 ${FACTORY_OUT:+--output-dir \"$FACTORY_OUT\"}"]
```

```python
# plugins/factory/sfactory/cli.py (next to the `verify` route; imports at the top of main stay as they are)
    if argv[lead:lead + 1] == ["evals"]:  # which eval cases a change runs: what the evals tier's command runs through
        from . import evalselect

        return evalselect.main(argv[lead + 1:], config_mod.trusted(_root(Path(argv[1]) if lead else None)))
```

```python
# tests/test_evals.py (a method of class TheCases)
    def test_each_case_is_tagged_with_the_skills_it_reads(self):
        skills = {p.parent.name for p in (PLUGIN / "skills").glob("*/SKILL.md")}
        for case in cases():
            with self.subTest(case.name):
                keys, body = frontmatter(case / "prompt.md")
                tags = re.findall(r"skill:([a-z-]+)", keys.get("tags", ""))
                self.assertIn(re.match(r"/factory:([a-z-]+)", body.strip())[1], tags,
                              "tag the case with the skill its prompt calls: skill:<name> (evals/README.md)")
                self.assertLessEqual(set(tags), skills, "a skill: tag names a skill the plugin has")
```

The tags added to each `prompt.md` are as the Files table says, e.g. `tags: [done, skill:design-task]`. The README gets a
paragraph: the tag contract; which cases a change runs (a skill's cases, all for `agentresult.py`, anything directly in
`evals/`, or none); and that a failure is the flow's once-per-cause rule.

No agent step changes: the selection is code (`principles.code-over-agent`).

## Principles

- principles.reuse: `claude plugin eval --tag`, `gate.changed`/`lenses.diff`, `frontmatter.load`, the tier's `command` and the step's existing `on_fail: back_to build`; no new flow, store or setting.
- principles.a-flow: no flow changes; the evals step already runs the tier, selection is a part the tier's command calls.
- principles.generic: the module names no skill; skills come from folders and tags; another project's tier may call it the same way.
- principles.root-cause: a tier ran all its tests for any touched path; the selection by input fixes that for every case added later (the guard test forces its tag).
- principles.simple: one module, one tag kind, three rules of selection; no second tag for cases, no config.
- principles.prior-art: test-impact selection as in Bazel/Nx affected targets and pytest markers; taken: select by declared inputs against the diff; left: a dependency graph, as cases read only skills.
- principles.scales: a new skill or case is a folder and a tag, no code; the guard test fails a missing tag.
- principles.a-setting: no new value a person tunes; `--runs 1` and the cost cap stay as they are.
- principles.one-owner: tags own what a case reads (checked by the guard test); the shared input is derived from `agentresult.__file__` (when under the root) and the plugin from the tier's command; the tier command owns the flags.
- principles.one-pattern: no page.
- principles.decision-first: no page.
- principles.no-magic-values: what runs follows the diff and the tags; no threshold, retry count or timeout is added.
- principles.code-over-agent: which cases run is code; no agent step.

## Constraints & Verification

- New names: `sfactory/evalselect.py`, `select`, `run`, `case_tags`; tests `tests/test_evalselect.py`.
- Standard library only; no absolute paths; the tier still spends nothing where `CI` is set.
- `changed` None (git cannot tell) runs every case; an unreadable `tags` line fails loudly (`FrontMatterError`), never selects nothing.
- A tag naming no skill, or a case without its called skill's tag, fails `tests/test_evals.py`.
- Do not add a threshold, `--runs` above 1, a retry count or a store; do not change the flows.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | A skill change runs only its cases | `tests/test_evalselect.py` | unit | `skills/design-task/SKILL.md` → `["skill:design-task"]`; the `magic-value-design-*` cases carry none of it |
| 2 | A schema change runs all | `tests/test_evalselect.py` | unit | `plugins/factory/sfactory/agentresult.py` → None; so is a change to `evals/README.md` |
| 3 | A docs-only change runs none | `tests/test_evalselect.py` | unit | `docs/x.md` → `[]`; `run` prints the no-case line, runs nothing, exits 0 |
| 4 | A case reading two skills runs when either changes | `tests/test_evalselect.py` | unit | the `magic-value-design-*` cases' tags include `skill:lens-practice` and `skill:practice-principles`; changing either selects both |
| 5 | Unknown diff runs all | `tests/test_evalselect.py` | unit | `changed=None` → None |
| 6 | A changed case folder runs its skills | `tests/test_evalselect.py` | unit | `evals/quick-change-clear-is-done/scaffold.sh` → `["skill:quick-change"]` |
| 7 | `run` appends one `--tag` per skill | `tests/test_evalselect.py` | unit | `subprocess.run` replaced by a recorder; the command is `[CMD..., --tag, a, --tag, b]` |
| 8 | A case without a `skill:` tag fails | `tests/test_evals.py` | unit | the guard above; also a sample case folder written to a temp dir without the tag is refused by the same check |

Reuse the repo-less pattern of `tests/test_verify_gate.py` (temp repo, `config`) for `run`.

## Implementation Checklist

- [x] 1. Create `plugins/factory/sfactory/evalselect.py` as specified.
- [x] 2. Modify `plugins/factory/sfactory/cli.py` to route `evals`.
- [x] 3. Modify each case's prompt to add its `skill:` tags (the Files table rows 5 to 15): `plugins/factory/evals/complete-feature-unmet-criterion-is-blocked/prompt.md`, `plugins/factory/evals/design-task-keeps-nothing-outside-the-design/prompt.md`, `plugins/factory/evals/draft-task-clear-is-done/prompt.md`, `plugins/factory/evals/implement-feature-without-decision-is-blocked/prompt.md`, `plugins/factory/evals/magic-value-design-waiting-on-an-event-is-clean/prompt.md`, `plugins/factory/evals/magic-value-design-with-a-poll-is-blocking/prompt.md`, `plugins/factory/evals/quick-change-ambiguous-source-is-blocked/prompt.md`, `plugins/factory/evals/quick-change-clear-is-done/prompt.md`, `plugins/factory/evals/quick-change-designed-is-done/prompt.md`, `plugins/factory/evals/quick-change-rules-file-is-blocked/prompt.md`, `plugins/factory/evals/support-resolve-opposite-intents-is-blocked/prompt.md`.
- [x] 4. Modify `.factory.toml`: the `evals` tier's command runs through `sfactory evals run --`.
- [x] 5. Modify `plugins/factory/evals/README.md` with the tag contract and what a change runs.
- [x] 6. Modify `docs/factory-toml.md` with the one sentence.
- [x] 7. Modify `tests/test_evals.py` with the guard test.
- [x] 8. Create `tests/test_evalselect.py` with tests 1 to 7.
- [x] 9. Run the tests named in Testing Approach (`python3 -m unittest tests.test_evalselect tests.test_evals`) and fix what they report.

## Acceptance Criteria

- [x] `plugins/factory/sfactory/evalselect.py` selects `skill:<name>` for a changed skill folder, None for `agentresult.py` or a file directly under `evals/`, `[]` for anything else (tests 1 to 3, 5, 6).
- [x] A change to `skills/design-task/` selects no `magic-value-design-*` case (test 1).
- [x] Every case's `tags` includes the skill its prompt calls, and every `skill:` tag names a plugin skill (`tests/test_evals.py`).
- [x] The `evals` tier's command in `.factory.toml` runs through `sfactory evals run --` and still does nothing where `CI` is set.
- [x] No threshold, `--runs` above 1, retry count or store is added; the flows are unchanged.

## Open Questions

- [x] A flow or block change runs no case: decided, since no case reads them; flows and blocks are out of the tier's
  `when` (review round 2), so such a change does not reach the command.
- [x] Does `claude plugin eval` match a case that has any of several `--tag`s, or all? Answered by the build: any. The
  help does not say, so the build ran it on a throwaway plugin with one case tagged `alpha`: `--tag alpha --tag zeta-none`
  selected the case (it stopped at the sandbox, before any model call), and `--tag zeta-none` alone found none. One
  command with every tag, as designed.
- [x] A tier that ran without writing its `result` fails the step (`flow.py` `gate.unwritten`, docs/factory-toml.md;
  `tests/test_flow_causes.py` holds it), so "no case runs, passes" as designed would fail every flow-, block- or
  docs-only change with "did not write aggregate-result.json". Recommended, and built: when no case runs,
  `evalselect.run` still writes the tier's result with no case in it (`aggregate-result.json`, schemaVersion 1, `cases:
  []`) where the command's own `--output-dir` says, so the record reads "0 cases" and the step passes; no other file
  changes. The other way would be to teach `gate.unwritten` that a command may say it ran nothing, a wider change in
  files this design does not list. **Superseded in review round 1**: the review held the stand-in result a second owner
  of the eval tool's shape and of the tier's `result` name, so the build took the other way: each command of a named
  tier is told its tier (`$FACTORY_TIER`), says it ran nothing with `gate.ran_nothing(why)` (`<tier>.ran-nothing` in the
  step's folder), and `gate.unwritten` asks no result of it while `gate.record` shows why. Files table rows 19 to 21.
- [x] As designed, `select` passes `--tag skill:<name>` for any touched skill folder, also a skill no case reads; then
  `claude plugin eval` finds no case ("No eval cases found matching --tag") and writes no result, failing the step.
  Recommended, and built: `select` keeps only the tags some case carries, so such a change selects `[]` (as the
  module's own docstring and message say: "no skill a case reads changed"). Tested in `tests/test_evalselect.py`.
- [x] Review round 1: the plugin came from the module's own place (`Path(__file__).parents[1]`), so another project's
  tier, or sfactory run from an engine build, got a traceback. Built: the plugin is the folder the wrapped command
  evaluates (`claude plugin eval <folder>`), under `cfg.root`, refused with a plain message otherwise; `agentresult.py`
  is a shared input only when it is one of the root's files. The work not yet committed (in a flow too, from round 2)
  counts (`lenses.diff(..., work_tree=True)`), and a command that names its own cases (`--case`, `--tag`) runs as it says.
- [x] ~~Not built, recommended as is: the full test suite and the health check (`tiers: all`) now run the cases their
  change reads, so on the default branch none.~~ **Superseded in review round 2** (the person asked for one decider of
  "every tier"): `flow.every_tier(entry)` is the one decider of a step's `tiers: all`; `gate.commands` takes it, and
  `gate.told` (in place of `tier_of`) tells each tier's command `FACTORY_EVERY_TIER=1`, on which `evalselect.run` runs
  the command as is, every case. The README says so. Tested in `tests/test_flow_causes.py` and `tests/test_evalselect.py`.
- [x] Review round 2, built as the person asked: (1) the change is always the work in hand (`lenses.diff(...,
  work_tree=True)`), in a flow too: an agent step's edits are committed only after its step ends, and a tier step's
  worktree is clean, so both are measured alike (the Technical Design says so); tested through `cli.main` and a real git repo, an agent step's edit not yet committed included. (2) The
  tier's `when` is what the cases read: `skills/**`, `evals/**` and `sfactory/agentresult.py` (the shared input the
  selection reads, so the two agree); flows and blocks are out (the Technical Design and the first Open Question say
  so). (3) `case_tags` refuses a prompt with no front matter or a `tags` that
  is not a list (`FrontMatterError`), as "an unreadable `tags` line fails loudly" says; the dead `results` branch is
  gone; `factory evals` is in the CLI's docstring and help.
- [x] Review round 3: `flow.asked_tiers(entry)` is the one reader of a step's `tiers` input ("all", the names, or []);
  `every_tier`, `named_tiers` and `step_commands` follow it. `gate.TOLD` lists every name `gate.told` sets, and
  `tests/test_isolation.py` holds it to `tests/isolation.py` `RUN_VARS` and to what `gate.told` really sets.
