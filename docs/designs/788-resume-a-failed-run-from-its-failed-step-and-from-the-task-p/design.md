# #788: Resume a failed run from its failed step and from the task page

**Design:** drafting

## Description

A failed run that can go on has its Resume only in the run page's "More" menu and the overview's failed list, away from where a person reads the failure. The run page shows "Resume…" on the last step's row (where the run stopped) and the task page shows it beside the task's resumable run. Both are the existing `flow-resume` confirm button: same action, same preview (`ops.resume_preview`), same test (`runlog.resumable`); no new action, no page logic.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/board.py` | Modify | `RunMark` gains `resumable`, set in `build()`'s `mark()` from the run, the same expression `flow.py` gives the run page |
| 2 | `engine/engine/desk/pages.py` | Modify | `run_page`: the last step's row carries "Resume…" when `run["resumable"]` |
| 3 | `engine/engine/desk/backlog_pages.py` | Modify | `drawer_html`: a run row's last cell carries "Resume…" when `m.resumable` |
| 4 | `engine/tests/test_flow_desk.py` | Modify | Run page: shown on a resumable failed run, not on ended-ok or non-resumable |
| 5 | `engine/tests/test_backlog_engine.py` | Modify | Task page: same three cases; the button targets `/confirm?action=flow-resume` |

## Technical Design

Reuse: `confirm_button("flow-resume", {"run": id}, "Resume…", quiet=True)` (`pages.py`, opens `/confirm`, which renders `confirm_resume_run` from `ops.resume_preview`). Nothing is stored, nothing changes state from the page (rule 9); the face only links to the action's confirm page. The run's menu entry stays (the same test shows both).

| Decision | Choice | Rationale |
|---|---|---|
| Which step row | the last step, when the run is resumable and `runlog.reruns` names a step (`run["reruns"]`) | the button sits where the rerun happens. A run the engine failed between steps, or one with no steps, reruns no step: its Resume stays in "More actions" (accepted, not a gap) |
| Test | `run["resumable"]` (run page) and a new `RunMark.resumable` (task page), both from the one helper `runlog.engine_resumable(run)` (`executor == "engine" and resumable`), called by `flow.py` and `board.py` | one owner of the pair; `resumable` is a fact of the run, so the card reads it rather than deriving it from `result` |
| Phone width | the button goes in the step's name cell (shown at phone width) and the task page's last cell, which the table already keeps | the `#` and `Step` columns are `phone=False`; the name cell is not. The word "Resume…" is the state, no colour |
| Superseded run | the task page shows Resume on the task's newest run only (`mark(r, latest=i == 0)`) | an older failed run beside a newer one would start a second run on the task; the overview already drops such runs |
| Open run | `resumable` is false while it runs (`runlog.resumable` needs `ended`) | no button on a running run |

```python
# plugins/factory/sfactory/board.py — RunMark: one field added after `ended`
    started: str
    ended: str
    resumable: bool = False  # the task's newest run, ended in a way it can go on from (runlog.engine_resumable)
```

```python
# plugins/factory/sfactory/board.py — build(): mark() returns it (the lazy `runlog` import the file already uses at its other site)
    def mark(run: Any, latest: bool = False) -> RunMark:  # called as mark(r, latest=i == 0) over the task's runs, newest first
        from . import runlog
        info = flows.get(run.process)
        step = run.steps[-1].step if run.steps else ""
        stage_i = info.stage_of(step) if info else 0
        open_step = run.steps[-1] if run.steps and run.steps[-1].ended is None else None
        waits = bool(info and open_step and info.kinds.get(open_step.step) == "human")
        return RunMark(run=run.id, flow=run.process, flow_name=info.name if info else run.process, step=step,
                       stage=info.stages[stage_i][0] if info and info.stages else "", waits=waits,
                       result=run.result or "", started=run.started, ended=run.ended or "",
                       resumable=latest and runlog.engine_resumable(run))
```

```python
# engine/engine/desk/pages.py — run_page(): after `rows.append([...])` for a step, the name cell gains the button on the last step.
# Replace the `rows.append([...])` call's second cell:
        resume = (actions(confirm_button("flow-resume", {"run": run["id"]}, "Resume…", quiet=True))
                  if run.get("resumable") and run.get("reruns") and s is run["steps"][-1] else "")
        rows.append([f'<a id="step-{e(s["seq"])}"></a>{e(s["seq"])}',
                     f'<strong>{e(entry["name"])}</strong>{attempt}{resume}{did_html}', face(entry),
                     when(datetime.fromisoformat(s["begun"]), settings), took(s["seconds"]),
                     e(model_word(s["model"])) if s["model"] else "—", count(s["tokens"]), usd(s["cost"]),
                     result_mark(s["result"], bool(s.get("auto")))])
```

```python
# engine/engine/desk/backlog_pages.py — drawer_html(): the runs loop; the last cell holds Open and, when resumable, Resume…, in one actions row
    for m in c.runs:
        state = (mark("waiting", "Waits for you") if m.waits else mark("running", "Running") if not m.ended
                 else mark({"ok": "done"}.get(m.result, m.result if m.result in ("failed", "interrupted") else "done"),
                           {"ok": "Done", "approved": "Approved"}.get(m.result, m.result.capitalize() or "Ended")))
        resume = confirm_button("flow-resume", {"run": m.run}, "Resume…", quiet=True) if m.resumable else ""
        runs_rows.append([link(flow_url(project_id, m.flow), m.flow_name), e(m.stage or "—"), state,
                          _when(m.started), actions(link(run_url(project_id, m.flow, m.run), "Open"), resume)])
```

`backlog_pages.py` imports `confirm_button` from `engine.desk.pages` beside `flow_url` (line 28).

## Principles

- principles.reuse: the existing `confirm_button("flow-resume")`, `confirm_resume_run`, `ops.resume_preview` and `runlog.resumable`; no new action or page.
- principles.a-flow: Resume stays the `flow-resume` action, a flow run; the page only opens its confirm.
- principles.generic: any project's run; no project named.
- principles.root-cause: the cause is the button's place, not these two runs; every resumable run now shows it on both pages by the one test.
- principles.simple: one field and two cells; no setting, no new route.
- principles.prior-art: Temporal's own UI puts the retry/reset on the failed event's row; the same placement here.
- principles.scales: any number of runs; each shows by its own `resumable`.
- principles.a-setting: no setting; nothing to tune.
- principles.one-owner: `runlog.resumable` owns the test; the card carries its answer, never its own copy of the rule.
- principles.one-pattern: the `confirm_button` quiet pattern already used for Resume and Stop.
- principles.decision-first: the action sits on the failure, where the decision is read.
- principles.no-magic-values: shown by the run's state (`resumable`), no timer or threshold.
- principles.code-over-agent: no agent step; code decides from the run's state.

## Constraints & Verification

- No new action, route, setting or stored thing; nothing here is stored.
- The page never tests `result` itself; only `run["resumable"]` / `RunMark.resumable`.
- Not shown on a running, ended-ok, ended-by-person or non-engine run (what `runlog.resumable` and the executor say).
- The "More" menu entry and the overview's button stay: one test shows all of them.
- `resumable` on `RunMark` has a default so existing constructions (`tests/test_dispatch.py`) stand.

## Testing Approach

| # | Test | File | Kind | Description |
|---|------|------|------|-------------|
| 1 | run page shows Resume on the last step's row only when resumable | `engine/tests/test_flow_desk.py` | unit (served page html) | failed + `resumable`: one `flow-resume` button inside the last step's row; ended ok and failed non-resumable: none in the steps table |
| 2 | task page shows Resume beside a resumable run | `engine/tests/test_backlog_engine.py` | unit (`drawer_html`) | `RunMark` resumable: button with `action=flow-resume` and `run=`; ok and non-resumable: none |
| 3a | the card carries the answer | `tests/test_backlog.py` | unit (`board.build` with real run records) | engine failed newest run: `resumable`; ok, open, non-engine failed, and an older failed run under a newer one: not |
| 3b | run page edge cases | `engine/tests/test_flow_desk.py` | unit | resumable with no steps, or `reruns` empty: no step button, no error |
| 3 | pressing it reaches the existing confirm page | `engine/tests/test_flow_desk.py` | unit | the button's form is `GET /confirm` with `action=flow-resume`; `confirm_resume_run` renders for that run |

Reuse the `view()` fixture and `v.spend["runs"][0]` (set `resumable`, `result`, `steps[-1].result`) and `BoardView` built as in the drawer tests.

## Looks

```toml
[[look]]
id = "run-resume"
page = "/run?project=demo&process=feature&id=feature-1"
widths = [390, 1280]
schemes = ["light", "dark"]
```

```toml
[[look]]
id = "task-drawer-resume"
page = "/backlog?project=demo&task=1"
widths = [390, 1280]
schemes = ["light", "dark"]
```

## Implementation Checklist

0. Add `runlog.engine_resumable`; `flow.py` supplies `reruns` beside `resumable`.
1. Modify `plugins/factory/sfactory/board.py`: add `RunMark.resumable` and set it in `mark()`.
2. Modify `engine/engine/desk/pages.py`: put the Resume button in the last step's name cell when the run is resumable.
3. Modify `engine/engine/desk/backlog_pages.py`: import `confirm_button`; add Resume to the run row.
4. Modify `engine/tests/test_flow_desk.py`: add tests 1 and 3.
5. Modify `engine/tests/test_backlog_engine.py`: add test 2.
6. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [ ] `run_page` shows "Resume…" (a `flow-resume` confirm button) on the last step's row when `run["resumable"]`, and not otherwise (test 1).
- [ ] `drawer_html` shows "Resume…" beside a run whose `RunMark.resumable` is true, and not otherwise (test 2).
- [ ] The button opens `/confirm?action=flow-resume&run=…`, the existing confirm page (test 3).
- [ ] The state is the word and the mark, never colour alone; the run page reads at phone width and in both themes (look:run-resume).

## Open Questions

- [ ] `run.executor == "engine" and runlog.resumable(run)` is now spelled in `flow.py:2355` and `board.py`. Recommended: leave as is for this change and move the executor test into `runlog.resumable` in its own task, because `ops.py:2833` and the overview use it with their own checks.
