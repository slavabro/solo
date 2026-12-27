# #780: A run waiting for a person shows as waiting in every face, and the inbox lists an agent step's question

**Design:** approved

## Description

A run whose agent step stopped to ask a question waits for a person, but the board (so `factory task show`, the task
page, the Backlog and the API's board read) shows it "running", and on 26 Dec the inbox listed nothing. The board
decides "waits" on its own, from the step's kind being `human` (`plugins/factory/sfactory/board.py`, `mark`), beside
the one reader the inbox uses (`brief.waiting` → `flow.waiting`), which already counts an agent step's open question.
The fix removes the board's own rule and has every caller hand it the one reader's answer, with the question; the
inbox gap is reproduced first by a failing test through the real reader and fixed where it fails.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/brief.py` | Modify | `wait_marks(items)`: run id → what the run asks, from `waiting`'s items: the one shape every face's mark is built from |
| 2 | `plugins/factory/sfactory/board.py` | Modify | `load` takes `waits`; `RunMark` gets `asks`; the `kinds == "human"` rule is deleted |
| 3 | `plugins/factory/sfactory/dispatch.py` | Modify | `of_project` passes its `waiting` ids on to `board.load` |
| 4 | `plugins/factory/sfactory/tasks/cli.py` | Modify | `task show` and `task board` read `brief.waiting` and pass it; the runs line says "waits for you" with the step and its question |
| 5 | `engine/engine/ops.py` | Modify | `Waits` carries the question of each run (`asks`); `waits()` fills it from the same items |
| 6 | `engine/engine/backlog.py` | Modify | `_board_of` passes `ops.waits(settings)` to `board.load` |
| 7 | `engine/engine/desk/backlog_pages.py` | Modify | the task page and board card show the question beside "Waits for you" (a word, not colour alone) |
| 8 | `engine/engine/desk/samples.py` | Modify | a sample of the Backlog board with one card whose run waits on an agent's question (`backlog-board`), served at `/sample/backlog-board`, so the page can be looked at |
| 9 | `tests/test_board_waits.py` | Create | board marks a run waiting by the reader's answer, for a human step and an agent's question |
| 10 | `engine/tests/test_agent_question_waits.py` | Create | one blocked run: inbox on the engine's read, the CLI, the Desk and the API; the board on all faces; answered, it leaves and runs |
| 11 | `engine/engine/cli.py` | Modify | `factory engine inbox` prints an agent step's question and how to answer it (the gap checklist 1 found) |
| 12 | `tests/test_backlog.py` | Modify | its board builds pass `waits` (now required); a run waits at a human step when the reader says so |
| 13 | `engine/tests/test_backlog_engine.py` | Modify | its board builds pass `waits` (now required) |
| 14 | `engine/engine/desk/server.py` | Modify | the Desk's board builds pass the request's one read of `ops.waits` (the review's finding) |
| 15 | `engine/engine/api.py` | Modify | the API's board and task reads pass `ops.waits` (the review's finding) |
| 16 | `engine/tests/test_deploy_source.py` | Modify | its stand-in `factory` records only the upgrade: the deploy's later call wrote into the test's folder while it was removed, failing the after-build test run at random |

## Technical Design

One owner of "does a run wait, and on what": `brief.waiting` (its items come from `flow.waiting`, which covers a
human step and an agent step blocked on a question, and marks an overdue session as `working`). Every other read takes
its answer; none works it out (rule 12).

| Decision | Choice | Rationale |
|---|---|---|
| Where the board gets "waits" | A `waits: Mapping[str, str]` (run id → question, "" for a human step) given to `board.load` by the caller | `board.py` is pure and reads no run state itself; the caller owns the read, as `dispatch.of_project` already does with `waiting`. No second rule in the board. |
| Required, not optional | `waits` has no default | A caller that forgets it fails loudly, not as "running" |
| Support-handled and overdue runs | Same as `ops.waits`: unread and `working` items are not waits | One filter, already in `ops.waits`; `wait_marks` is its core |
| The inbox gap | Red test first through `ops.inbox` with an agent step blocked (`agentsession.ask` + open step), then fix at the failing line | The code path exists (`flow.waiting` line `agentsession.asked`); what lost it on 26 Dec is not visible from the code, so the test, not a guess, finds it. The same test guards the Desk and API inbox reads, which share `ops.inbox`. |

### Code Examples

```python
# plugins/factory/sfactory/brief.py (new function, after waiting_runs)
def wait_marks(items: list[dict[str, Any]]) -> dict[str, str]:
    """Run id → what the run asks, for the runs that wait for a person: an agent step's question, "" at a human step.
    Items whose wait can't be read, or whose session works on (`working`), are no wait. What every face's mark of a run
    is built from."""
    return {str(i["run"]): str(i.get("question", "")) for i in items if not i.get("unread") and not i.get("working")}
```

```python
# plugins/factory/sfactory/board.py (RunMark and mark inside load; the rest of load is unchanged)
@dataclass(frozen=True)
class RunMark:
    """A flow run on a task, as a card shows it."""
    run: str
    flow: str
    flow_name: str
    step: str
    stage: str
    waits: bool  # a person is waited on (brief.wait_marks), at a human step or an agent's question
    result: str  # "" while it runs
    started: str
    ended: str
    asks: str = ""  # the question an agent step waits on; "" at a human step or when it does not wait

    # in load(..., waits: Mapping[str, str], ...) the mark becomes:
    #     def mark(run): ...
    #         return RunMark(run=run.id, flow=run.process, flow_name=..., step=step, stage=..., waits=run.id in waits,
    #                        result=run.result or "", started=run.started, ended=run.ended or "",
    #                        asks=waits.get(run.id, ""))
```

```python
# plugins/factory/sfactory/tasks/cli.py (in the board read of task show/board, before board_mod.load)
from . import brief  # at the top with the other imports

waits = brief.wait_marks(brief.waiting(handled=True))
built, settings, bindings = board_mod.load(project, filters, runs=runs, designs_root=cfg.root, waits=waits)
# render_task's runs line:
#   f"{m.flow_name} · {m.stage or m.step} · {m.result or (('waits for you' + (': ' + m.asks if m.asks else '')) if m.waits else 'running')} ..."
```

```python
# engine/engine/ops.py (Waits and waits(): the question travels with the id)
@dataclass(frozen=True)
class Waits:
    ids: frozenset[str] = frozenset()
    support: Mapping[str, int] = field(default_factory=dict)
    asks: Mapping[str, str] = field(default_factory=dict)  # run id → the question an agent step waits on

def waits(settings: EngineSettings) -> Waits:
    from engine.support import service as support_service  # it reads ops: imported where it is used

    found = factory_brief.waiting(resolve=_resolver(settings), handled=True)
    marks = factory_brief.wait_marks(found)
    handled = [str(i["run"]) for i in found if i.get("handled") and str(i["run"]) in marks]
    return Waits(frozenset(marks), support_service.asking_cases(settings, handled) if handled else {}, marks)
```

```python
# engine/engine/backlog.py (_board_of: pass the engine's read of who waits)
built, task_settings, bindings = factory_board.load(project, filters, runs=runs, waits=ops.waits(settings).asks)
```

`_board_of` has no `settings` today: its callers (`board`, `board_if_any`) pass theirs through. `waits` carries a
run id for every waiting run, so `board.load` takes `ops.waits(settings).asks` for the question and `.ids` for the
set: the build passes a `Mapping` of both (`{i: w.asks.get(i, "") for i in w.ids}`). The Desk's two board renderings
add the question in `backlog_pages.py`: `mark("waiting", "Waits for you")` is followed by `: {question}` (escaped)
when `c.run.asks` is set, on the card, the task page and the runs table. The words carry the state; the diamond mark
and colour stay what the status table gives it.

## Principles

- principles.reuse: `brief.waiting`/`flow.waiting` (the inbox's reader, already counting an agent's question) and `ops.waits`; no new reader.
- principles.a-flow: no state changes; reads only. Answering stays `flow answer`.
- principles.generic: names no project or flow; any step kind that asks a question.
- principles.root-cause: the cause is a second derivation of "waits" in `board.py`; it is deleted, not patched, and the inbox gap gets a reproducing test before any fix.
- principles.simple: one helper, one parameter, one field; no new store.
- principles.prior-art: Temporal's UI and merge queues show one status from one record; the board now does.
- principles.scales: a new step kind that waits needs no change in any face.
- principles.a-setting: no value to tune.
- principles.one-owner: `brief.waiting` owns "waits and on what"; board, task show, dispatch, Desk and API read it.
- principles.one-pattern: the existing `mark("waiting", ...)` part, with the question in words.
- principles.decision-first: the run line leads with "waits for you" and the question.
- principles.no-magic-values: follows the run's open step and recorded ask; no timer.
- principles.code-over-agent: all code; no agent step.

## Constraints & Verification

- No second rule for "waits" anywhere: `board.py` no longer reads step kinds for it (`StepInfo.kinds` stays for `parallel`/stage use only if still used; delete it if not).
- `waits` is required on `board.load`; every caller (`dispatch.of_project`, `engine/backlog.py`, `tasks/cli.py`) passes it. No default, no shim.
- A run whose wait can't be read is not "waiting" on the board and stays listed as unknown in the inbox (unchanged).
- Overdue sessions (`working`) show as running, as today.
- The question is escaped in every page; the CLI prints it on one line.
- Rule 12: the answer is the same on the Desk, the API (`board_json` carries `asks` per run) and the CLI.

## Testing Approach

| # | Test | File | Kind | Description |
|---|------|------|------|-------------|
| 1 | board marks waits by the reader | `tests/test_board_waits.py` | unit | a run on an agent step with an open question: `card.waits`, `run.asks`; a run not in `waits`: running; a human step not in `waits` is not waiting |
| 2 | blocked run on every face | `engine/tests/test_agent_question_waits.py` | engine | an agent step blocked: `ops.inbox` lists it with its question; `factory engine inbox`, the Desk inbox page and the API inbox read show it; `task show`, the task page and the board show "waits for you" with the question |
| 3 | answered | same | engine | after `agentsession.answer`/`flow answer`: gone from the inbox, shown "running" |
| 4 | board JSON | same | engine | `board_json` carries `waits_for_you` and `asks` |

Reuse the fixtures of `engine/tests/test_flow_engine.py` (a blocked agent step) and `engine/tests/test_backlog_engine.py`.

## Looks

```toml
[[look]]
id = "board-waits"
page = "/sample/backlog-board"
widths = [1280, 390]
schemes = ["light", "dark"]

[[look]]
id = "task-waits"
page = "/sample/backlog-task"
widths = [1280, 390]
schemes = ["light", "dark"]
```

## Implementation Checklist

- [x] 1. Write `engine/tests/test_agent_question_waits.py` first for the inbox on all three faces and run it; where it fails is the 26 Dec gap: fix it at that line, in the file that holds it, and add that file to the Files table in a note on the PR.
- [x] 2. Add `wait_marks` to `plugins/factory/sfactory/brief.py`.
- [x] 3. Change `plugins/factory/sfactory/board.py`: `RunMark.asks`, `waits` parameter of `load`, delete the `kinds == "human"` rule.
- [x] 4. Pass `waits` in `plugins/factory/sfactory/dispatch.py`.
- [x] 5. Read and pass `waits` in `plugins/factory/sfactory/tasks/cli.py`, and word the runs line.
- [x] 6. Extend `Waits` and `waits()` in `engine/engine/ops.py`.
- [x] 7. Pass the engine's waits in `engine/engine/backlog.py`.
- [x] 8. Show the question beside the mark in `engine/engine/desk/backlog_pages.py`.
- [x] 9. Add the `backlog-board` sample to `engine/engine/desk/samples.py`, drawn by `backlog_pages` from a board whose card has a run with `waits` and `asks` set.
- [x] 10. Write `tests/test_board_waits.py`.
- [x] 11. Run the tests named in Testing Approach (and `python3 -m unittest tests.test_board_waits tests.test_dispatch tests.test_backlog`, `(cd engine && python -m unittest tests.test_agent_question_waits tests.test_backlog_engine tests.test_every_face)`) and fix what they report.

## Acceptance Criteria

- [x] `board.py` has no step-kind rule for waiting; `board.load` requires `waits`.
- [x] `factory task show` prints "waits for you" with the step and the question for a run blocked on an agent's question.
- [x] The task page and board card show the same in words; `board_json` and the API board read carry `asks`.
- [x] `ops.inbox`, `factory engine inbox`, the Desk inbox and the API inbox list an agent step's question while it waits and drop it once answered.
- [ ] The backlog board and the task page show a run waiting on a question with its words, no sideways scroll at phone width, in both themes (look:board-waits on `/sample/backlog-board`, look:task-waits on `/sample/backlog-task`).
- [x] Tests 1–4 pass.

## Open Questions

- [x] The 26 Dec inbox gap's cause is not visible from the code (the reader already handles an agent's question). Recommended: reproduce first (checklist 1); if it is a stale reading or a run-log read that differs by process, fix that owner and note it in the PR.
  Found by the build (checklist 1): through the real reader, `ops.inbox`, the Desk inbox and the API's `decisions`
  read all list the blocked run with its question; `factory engine inbox` listed the run but not its question
  (`engine/engine/cli.py`, `cmd_inbox`), fixed there: it prints "<step> asks: <question>" on one line and the answer
  command with `--note`. That file joins the Files table in a note on the PR. The empty inbox itself did not reproduce
  through the reader; the board's "running" did (its own `kinds == "human"` rule), and is gone.
- [x] The look can only name a page the preview serves now, and the board has none (`/backlog` is in `samples.UNSAMPLED`). Recommended: the look is `/` (Overview) for this step; the build adds the `backlog-board` sample (checklist 9), and a later change may point the look at `/sample/backlog-board`, because a look on a 404 fails the plan step.
- [x] `task show`'s runs line: the code example words it `{stage or step} · waits for you: {question}`, which drops the
  step when the flow has stages, while the acceptance criterion asks for the step. Recommended, and built: `waits for
  you at {step}: {question}`, the words `task board`'s card line and the Desk card already use (`tasks/cli.py`
  `waits_words`, shared by both lines).
- [x] `plugins/factory/sfactory/reports/fill.py` (`engine_blocks`) still says "Needs you" from a step's kind being
  `human`: a second derivation of "waits" outside this design's Files table, so a run blocked on an agent's question
  reads "Running" in its report. `FlowInfo.kinds` stays for it. Recommended: a follow-up task that hands the report
  the same `brief.wait_marks` answer; not built here.
- [x] Every board build now reads `ops.waits` (the inbox's reader over every open run; a kept brief answers without
  opening a checkout). The Desk's `/backlog` builds the board twice per page. Recommended: keep it (one reader, no
  cache of its own); if the page is slow, read `ops.waits` once per page and pass it to both builds.
- [x] The build added rows 11–13 to the Files table: `engine/engine/cli.py` (checklist 1's gap, as it asks), and the two
  test files whose board builds had to pass the now-required `waits`. Recommended: keep them in scope.
- [x] The review asked the look to point at the screens the change draws, not the Overview. Built: look:board-waits
  points at `/sample/backlog-board`, and a second sample, `backlog-task` (`/sample/backlog-task`, task 7's details
  open), carries look:task-waits for the task page's run note and runs table; the acceptance criterion names both.
  The criterion stays unticked for the look step.
- [x] The review found that a wait support's case asks about (`handled`) was marked "Waits for you" on the board while
  the inbox leaves it out and the Overview says "Support case N". Built, as the Technical Design's "same as
  `ops.waits`" row asks: the board takes only the runs that wait for the person (`Waits.for_you_marks()` in the
  engine; the inbox's own items, `brief.waiting()`, in `task show`/`task board`). `Waits` keeps one record of the
  waiting runs (`asks`; `ids` derived from it), and `backlog.board`/`board_if_any` take the request's one read of
  `ops.waits` (the Desk's `/backlog` page and its index read it once), which settles the earlier question about the
  cost of a read per build. Dispatch keeps every wait (its run places), as before.
