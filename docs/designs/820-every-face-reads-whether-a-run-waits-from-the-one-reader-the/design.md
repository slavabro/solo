# #820: Every face reads whether a run waits from the one reader: the run report and run page too, held by a conformance test

**Design:** approved

## Description

Task 780 made the board, the Desk card, the task page, the CLI, the API and the inbox read "does this run wait for a person, and on what" from one reader (`flow.waiting`, gathered by `brief.waiting`/`brief.wait_marks`, joined with support by `ops.waits`). Three places still decide it from the open step's kind being human: the run report (`reports/fill.py`), the run page's state (`pages.run_state`) and its step picture (`pages.run_picture`'s `state_of`). An agent's question therefore reads "Running" there and "Waits for you" on the task page, and a wait support handles reads "Needs you" there and "With support" on the board. This task makes those three read the reader, adds a conformance test that replaces the reader with a stand-in and finds no face that decides alone, and fixes 780's seven minor findings.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/brief.py` | Modify | Own the wait's words once (`WAITS_FOR_YOU`, `support_words`, `wait_says`); the reader's item filter for one run (`person_wait`) |
| 2 | `plugins/factory/sfactory/reports/fill.py` | Modify | The report's run state comes from the reader's item, never the step kind; the timeline's "you" flag moves to its own helper |
| 3 | `engine/engine/ops.py` | Modify | `Waits.mark` uses the one words owner; `Waits.asks_of` gives a run's question |
| 4 | `engine/engine/desk/pages.py` | Modify | `run_state`, `runs_html`, `run_picture` and `run_page` take the run's mark from `ops.Waits` |
| 5 | `engine/engine/desk/server.py` | Modify | Read the waits once per request: the run page, `counted`, the Backlog pages; drop the `waits=` from callers that build one board |
| 6 | `engine/engine/backlog.py` | Modify | `board` and `board_if_any` join the waits in the service; `waits` is an optional read shared by a request that builds several boards |
| 7 | `engine/engine/api.py` | Modify | The backlog and task reads no longer pass `waits` |
| 8 | `engine/engine/desk/backlog_pages.py` | Modify | The task drawer says the agent's question once |
| 9 | `plugins/factory/sfactory/tasks/cli.py` | Modify | `factory task board` shortens the question to the terminal's width |
| 10 | `engine/engine/desk/samples.py` | Modify | The backlog samples' feed `read_at` from the sample clock; the run samples pass their waits |
| 11 | `engine/tests/test_every_face_waits.py` | Create | The conformance test: a stand-in reader, every face shows its marker; no step-kind decision of waiting in a face module |
| 12 | `tests/test_report_fill.py` | Modify | The report's states from the reader's item (waiting, support, not waiting) |
| 13 | `engine/tests/test_agent_question_waits.py` | Modify | Assert behaviour (plain text of the card), the question once in the drawer, the CLI board line shortened |
| 14 | `engine/tests/test_flows_desk.py` | Modify | `run_picture` takes the run's mark |
| 15 | `engine/tests/test_flow_desk.py` | Modify | `run_page` calls pass the waits |
| 16 | `engine/tests/test_desk_design.py` | Modify | `run_page` call passes the waits |
| 17 | `engine/tests/test_endings_faces.py` | Modify | `engine_blocks` call takes the wait |
| 18 | `engine/tests/test_desk.py` | Modify | `counted` reads the waits once for every project; the sample's `read_at` is the sample clock |
| 19 | `engine/engine/readings.py` | Modify | Who waits on what has a reading of its own, `run.waits`, with the inbox's source and freshness (build, after review) |
| 20 | `engine/tests/test_live_reads.py` | Modify | Every Desk page that asks a kept reading keeps its page when a refresh fails, and says it could not read when it has nothing (build, after the merge question) |
| 21 | `tests/test_board_waits.py` | Modify | The CLI card line is whole when it is given the width for it (build) |
| 22 | `engine/tests/test_backlog_engine.py` | Modify | The report says "Waits for you at …", not "Needs you" (build) |

No rules file (skill, `.factory.toml`, `.factory/`) changes.

## Technical Design

**Root cause.** "Does this run wait, on what" has one reader, but each face that predates it kept its own derivation from the step's kind. The class is "a face derives a fact the reader owns". The fix is to remove the three remaining derivations and hold the class with a test that fails on a new one (the conformance test), not only to patch the three.

**Reader and words.** `flow.waiting` stays the one reader (task 789 later widens it to `flow.wait_of`; nothing here anticipates it). `brief.wait_marks` already drops a wait that cannot be read or whose session works on (`working`). The words a face says for a wait move to one owner in `brief.py`, next to that filter, and `ops.Waits.mark` (board, CLI `run_line`, task page) and the report read them from there.

| Face | Reads the wait from |
|---|---|
| inbox, board, task page, CLI, API | unchanged: `ops.waits` → `brief.waiting` → `flow.waiting` |
| run report (`fill.refresh`, the engine's write) | `flow.waiting(project, run)` it already holds the project for, filtered by `brief.person_wait` |
| run page state and step picture | `ops.waits(settings)` read once by the request, `Waits.mark(run_id)` and `Waits.asks_of(run_id)` |

**Run page.** The page has the run (a row of `view.spend["runs"]`) and gets a `Waits`. `run_state` says the mark in a `waiting` status with the question after it; any other open run says what `result_mark(None)` says today; an ended run is unchanged. `run_picture` gets the run's mark as a string: the open step of the latest attempt is drawn with the mark's words when the run waits ("Waits for you", "Support case N" or "With support"), "Running" otherwise. The step's kind is no longer read there (`kinds` is deleted from both functions). `runs_html` (the flow page's table of the latest runs) reads each run's state the same way, from one `Waits` the page read.

**Report.** `engine_blocks` takes the reader's item (or None) in place of reading `info.kinds`. A wait reads "Waits for you at <step>: <question>"; one support handles reads "With support at <step>". The report lives in the plugin, which does not know support case numbers (the engine's `support.service`), so it says "With support" where the engine's faces may add the case. The timeline's "you" flag (a step a person worked, not a wait) stays and moves to `_by_person` so no function that says a state also compares a kind.

**Minor findings (780).**

| # | Finding | Fix |
|---|---|---|
| 1 | `counted` reads `ops.waits` once per project per refresh | one kept read of the waits (`Desk.waits_read`/`waits_kept`, the `run.waits` reader: the inbox's source and freshness) shared by every project's `counted`, the inbox titles and `backlogs` |
| 2 | each caller passes `waits` to the board | `backlog.board`/`board_if_any` read it when not given; only a request that builds several boards passes its one read |
| 3 | the drawer prints the question twice | the runs table's state cell says "Waits for you"; the `runnow` line above carries the question |
| 4 | `factory task board` prints the whole question | cut to the terminal's width (`_width`, a probe: a terminal on stdout or `COLUMNS`) after the rest of the card line, ending in "…"; piped or captured, whole |
| 5 | backlog sample `read_at` from the real clock | `_at(-2)`, the sample clock (`NOW`) |
| 6 | test pins exact markup | assert the card's plain text and the question's count |
| 7 | (the conformance test, the ask's own) | file 11 |

**Conformance test.** Two parts:

1. Behaviour: over a real run fixture whose open step is an agent step with no question (so a step-kind decision would say "Running"), `flow.waiting` is replaced by a stand-in returning an item with the question `MARKER`. Every face shows it: the report's state text, the run page's state, the board card, the task page's drawer, `factory task show` and `factory task board`, the API's board and task reads. A second pass with the stand-in's `handled` = "support": no face says "Waits for you", each says support, and the step picture's word and the board agree. With the stand-in returning None, none says waiting.
2. Class: an `ast` scan of the face modules (`reports/fill.py`, `engine/desk/*.py`, `engine/cli.py`, `engine/api.py`, `tasks/cli.py`, `board.py`) fails on any function that compares a value with the string "human" and also holds a waiting state string ("waiting", "Waits for you", "Needs you", "Waiting for you"). The failure names the function and says to read `ops.Waits`/`brief.wait_says`. Functions that compare "human" for another reason (a step's form, trust) hold no waiting word and pass.

**Agent steps.** None added or changed: everything here is code.

### Code Examples

```python
# plugins/factory/sfactory/brief.py  (after wait_marks, the end of the file's waiting reads)
WAITS_FOR_YOU = status.status("waiting").word  # the design system's words for a run at a person's decision


def support_words(case: int | None) -> str:
    """What a run waits on when support's case asks the person instead: the case's number when it has one."""
    return f"Support case {case}" if case else "With support"


def wait_says(item: dict[str, Any]) -> str:
    """One run's wait in a sentence, from the reader's item: the mark's words, where it waits and the question an agent
    step asks the person (what the report says; the faces' marks are `ops.Waits.mark`, from the same words). A question
    support's case asks the person about is the case's: left out, as every face leaves it out (`ops.Waits.asks_of`)."""
    if item.get("handled"):
        return f"{support_words(0)} at {item.get('step_name') or item['step']}"
    question = " ".join(str(item.get("question", "")).split())
    return f"{WAITS_FOR_YOU} at {item.get('step_name') or item['step']}" + (f": {question}" if question else "")


def person_wait(project: sdlc.Project, run: runlog.Run) -> dict[str, Any] | None:
    """The reader's item for `run` when it counts as a wait (it can be read and its session does not work on: what
    `wait_marks` keeps), else None."""
    from . import flow

    item = flow.waiting(project, run)
    return item if item is not None and str(run.id) in wait_marks([item]) else None
```

```python
# plugins/factory/sfactory/reports/fill.py  (the states block of engine_blocks, and the new helpers)
def _states(run: Any, steps: list[Any], wait: dict[str, Any] | None, names: dict[str, str], task: Any | None) -> list[dict[str, str]]:
    """The run's state words: how it ended, or that it waits (the reader's item, never the step's kind), else running."""
    name = lambda step: names.get(step, step)  # noqa: E731
    states: list[dict[str, str]] = []
    open_step = run.open_step
    if run.ended:
        word = RESULT_STATE.get(run.result or "", "unknown")
        failed_at = next((r for r in reversed(steps) if r.result == "failed"), None)
        told = runlog.why(run, when=fmt.instant) if word == "failed" else None  # the one reader's sentence, as every face says it
        text = told.sentence if told is not None else f"Failed at {name(failed_at.step)}" if word == "failed" and \
            failed_at else ENDED_WORDS.get(word, (run.result or "Ended").capitalize())
        states.append({"word": word, "text": text})
    elif wait is not None:
        states.append({"word": "waiting", "text": brief.wait_says({**wait, "step_name": name(wait["step"])})})
    else:
        states.append({"word": "running", "text": f"Running: {name(open_step.step)}" if open_step else "Running"})
    if task is not None and task.status in ("done", "dropped"):
        states.append({"word": "done" if task.status == "done" else "cancelled", "text": "The task is " + ("done" if task.status == "done" else "dropped")})
    return states


def _by_person(row: Any, info: Any | None) -> bool:
    """Whether a person worked this step (a human step or one a person answered): the timeline's "you" flag, which says
    who did the work and nothing about waiting."""
    return bool(row.person or (info and info.kinds.get(row.step) == "human"))


# in engine_blocks, the signature gains `wait` and the states block becomes one line:
def engine_blocks(run: Any, usual_of: Callable[[str], fmt.Spread | None], info: Any | None, names: dict[str, str],
                  hooks: list[dict[str, Any]], task: Any | None, now: dt.datetime,
                  wait: dict[str, Any] | None = None) -> dict[str, Any]:
    steps = run.steps
    name = lambda step: names.get(step, step)  # noqa: E731
    blocks: dict[str, Any] = {}
    blocks["states"] = _states(run, steps, wait, names, task)
    # ... stages block unchanged; in the timeline loop: human = _by_person(row, info)
```

`wait` has no default in the shipped code: the three callers (refresh and two tests) pass it. (The `= None` above is only to keep the sketch of the function head short; the build writes it without a default.)

```python
# plugins/factory/sfactory/reports/fill.py  (refresh: the reader's item, from the project it already holds)
    task = TaskStore().get(run.project, key) if kind == "task" else None
    wait = None if run.ended else brief.person_wait(project, run)
    blocks = engine_blocks(run, usual_of(run), flows.get(run.process), names, runlog.checks(runlog.hooks(run.id)), task,
                           dt.datetime.now(dt.timezone.utc), wait)
```

(the import line becomes `from .. import board, brief, flow as flow_mod, org, runlog`.)

```python
# engine/engine/ops.py  (inside class Waits: mark and asks_of)
    def mark(self, run_id: str) -> str:
        """What the run waits on, in a mark's words; "" when it does not wait."""
        if run_id in self.support:
            return factory_brief.support_words(self.support[run_id])
        return factory_brief.WAITS_FOR_YOU if run_id in self.asks else ""

    def asks_of(self, run_id: str) -> str:
        """What the run's agent step asks the person, "" at a human step or when the run does not wait on them."""
        return self.asks.get(run_id, "") if self.for_you(run_id) else ""
```

```python
# engine/engine/desk/pages.py  (run_state, and the head of run_picture's state_of)
def run_state(run: dict[str, Any], waits: ops.Waits) -> str:
    """The run's state in the flow's table and on its page: its end, else what it waits on (the one reader, as the
    board says it), else running."""
    if run["result"] is None and (said := waits.mark(run["id"])):
        return mark("waiting", said) + (f": {e(asked)}" if (asked := waits.asks_of(run["id"])) else "")
    return result_mark(run["result"])


def run_picture(plan: ops.EntryPlan, steps: list[dict[str, Any]], waiting: str = "") -> str:
    """... `waiting`: what the run waits on in a mark's words (Waits.mark), "" when it does not: the open step is
    drawn with it."""
    # (the docstring's first lines stay as they are; `kinds` is deleted)
    ...
    def state_of(node: flowgraph.Node) -> tuple[str, str, int]:
        st = latest.get(node.id)
        if st is None:
            return "", "", 0
        if not st["result"]:
            return ("waiting", waiting, st["attempt"]) if waiting else ("running", "Running", st["attempt"])
        key, word = STEP_STATES.get(st["result"]) or RESULT_MARKS.get(st["result"], ("unknown", st["result"]))
        return key, AUTO_APPROVED if st.get("auto") and st["result"] == "approved" else word, st["attempt"]
```

The build writes `run_picture` with `waiting: str` required and the full existing body; `CALL_WORDS["waiting"]` becomes `brief.WAITS_FOR_YOU` (imported as `factory_brief`, as `ops` does); `runs_html(view, runs, settings, waits)` and `run_page(settings, view, run, actions_done, waits, plan=None, ...)` pass `waits` down, and `run_page` calls `run_picture(plan, run["steps"], waits.mark(run["id"]))`.

```python
# engine/engine/backlog.py  (board and board_if_any: the service joins the waits)
def board(settings: EngineSettings, project_id: str, filters: Any, runs: list[Any] | None = None, *,
          waits: ops.Waits | None = None) -> BoardView:
    """The project's board as its default branch defines it, from the projection and the run log (`runs`: the
    board's runs, board.runs_of, when the caller read them for more than one build), with who waits on what from the
    one reader (ops.waits), joined here: a request that builds several boards passes the one read (`waits`)."""
    _, ref = _project(settings, project_id)
    with flow_acts.merged(ref) as project:
        return _board_of(project, project_id, filters, runs, waits or ops.waits(settings))


def board_if_any(settings: EngineSettings, project_id: str, filters: Any, *, waits: ops.Waits | None = None) -> BoardView | None:
    """The board, or None when the project keeps no tasks in a tracker: one read of its default branch (the Backlog
    page reads every project this way; `waits` as `board` takes it)."""
    _, ref = _project(settings, project_id)
    with flow_acts.merged(ref) as project:
        try:
            if tasks_settings.load(project.cfg) is None:
                return None
        except tasks_settings.SettingsError as e:
            raise ops.OpError(str(e)) from None
        return _board_of(project, project_id, filters, None, waits or ops.waits(settings))
```

```python
# engine/engine/desk/server.py  (counted, and the kept read of the waits)
def counted(settings: EngineSettings, project_id: str, waits: Callable[[], ops.Waits]) -> overview.Tasks | None:
    """A project's board counts (sfactory/board.py) and its tasks' titles, or None when it keeps no tasks in a
    tracker. `waits`: the one kept read of who waits on what, shared by every project's count."""
    if not backlog.has_tracker(settings, project_id):
        return None
    board = backlog.board(settings, project_id, factory_board.Filters(), waits=waits()).board
    return overview.Tasks(dict(board.counts), {c.task.key: c.task.title for c in board.cards})


# in class Desk
    def waits_read(self, settings: EngineSettings) -> Reading[ops.Waits]:
        """Who waits on what, kept behind the pages (`run.waits`), with its age and last failure (pages.as_of)."""
        kept: Kept[ops.Waits] = self.readings.of("run.waits")
        return kept.get(settings.repos, partial(ops.waits, settings), until_read=True)

    def waits_kept(self, settings: EngineSettings) -> ops.Waits:
        """The value of `waits_read` for a face that shows no age; raises OpError when the read, or its last try, failed."""
```

Callers: `partial(counted, settings, name, partial(self.waits_kept, settings))` at server.py lines for `warm`, `overview_reads` and `inbox`; `backlogs` uses `waits = self.waits_kept(settings)`; the Backlog page's two builds and `/backlog/settings` use it (the page's `waits` comment stays); `api.py`'s `_task` and the `backlog` read drop `waits=ops.waits(ctx.settings)`. The run and flow routes read `Desk.waits_read` outside the not-found guard and draw the page with the run's own state and the cause when it failed, never a 404.

```python
# engine/engine/desk/backlog_pages.py  (drawer: the runs table says the wait, the runnow line says the question)
    for m in c.runs:
        state = (mark("waiting", "Waits for you") if m.waits else mark("running", "Running") if not m.ended
                 else mark({"ok": "done"}.get(m.result, m.result if m.result in ("failed", "interrupted") else "done"),
                           {"ok": "Done", "approved": "Approved"}.get(m.result, m.result.capitalize() or "Ended")))
```

```python
# plugins/factory/sfactory/tasks/cli.py  (the card's line: the question cut to what the terminal has left)
import shutil


def waits_words(m: board_mod.RunMark, room: int | None = None) -> str:
    """A run that waits for you, in words on one line: the step, and the question when an agent step asks one, cut to
    `room` columns (the terminal's width less the rest of the line; None: whole, as `task show` prints it)."""
    said = f"waits for you at {m.step}"
    if not m.asks:
        return said
    question = " ".join(m.asks.split())
    left = None if room is None else room - len(said) - 2
    if left is not None and len(question) > left:
        question = question[:max(left - 1, 0)].rstrip() + "…"
    return f"{said}: {question}"
```

`card_line` builds the line without the wait mark, measures the rest, and passes `room = _width() - len(rest) - len("  ◆ ")` to `waits_words`, or `None` (the line whole) when `_width()` has no width; `task show` calls `waits_words(m)` whole.

```python
# engine/engine/desk/samples.py  (backlog_view and settings_view: the sample clock)
    read = _at(-2)
```

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where the report reads the wait | `flow.waiting(project, run)` through `brief.person_wait` | it holds the committed project already; opening a checkout (`brief.waiting`'s path) would be a second read of the same fact |
| Words | one owner in `brief.py`, `ops.Waits.mark` reads it | `principles.one-owner`; the board's "Waits for you" and the report's can never differ |
| Support case number in the report | not shown ("With support") | the case belongs to the engine's `support.service`; the plugin may not import it (see Open Questions) |
| Run page's read | the Desk's kept `Waits` | the same read as the counts and the inbox, once per request |
| Conformance | patch the reader, plus an `ast` class scan | the behaviour test proves today's faces; the scan fails on the next face that derives it |
| CLI cut | terminal width, only when there is one | a probe (rule 10); no chosen column count. `tasks/cli.py` `_width` gives a width only for a terminal on stdout or `COLUMNS`; piped or captured there is no width and the line stays whole (no 80-column fallback) |

## Principles

- principles.reuse: `flow.waiting`, `brief.wait_marks`, `ops.Waits`, the kept `run.waits` reader (readings) and `_at` of the samples are used; nothing new is a mechanism, only `person_wait`/`wait_says` as the words' owner.
- principles.a-flow: no process change; the report and pages read state, and the one change (a wait) is already a flow run.
- principles.generic: names no project, tracker or flow.
- principles.root-cause: three faces derived a fact the reader owns; the class is held by the conformance test's stand-in and its ast scan, not only patched.
- principles.simple: three call-site fixes, one words owner, one test file; no new reading kind, no new setting.
- principles.prior-art: Temporal's own guidance (search attributes find, Queries are not polled by faces) as task 781's D3 records it: the run log owns the wait, faces read the one reader.
- principles.scales: a new face is covered by listing its module in the scan; a hundred runs read one `Waits`.
- principles.a-setting: none; the CLI cut is the terminal's width, not a setting.
- principles.one-owner: the wait is the run log's, read by `flow.waiting`; its words are `brief.WAITS_FOR_YOU` and `support_words`.
- principles.one-pattern: the run page uses the same `mark("waiting", …)` part as the board; no new part, no markup change.
- principles.decision-first: the run state now leads with what the run waits on and the question.
- principles.no-magic-values: no timer or count added; the CLI width is a probe; the waits read follows the existing reader's freshness.
- principles.code-over-agent: all code; no agent step.

## Constraints & Verification

- No function of a face module decides waiting from a step's kind; the scan fails the build naming it.
- `run_picture`, `run_state`, `runs_html`, `run_page` and `engine_blocks` take the wait as an argument with no default; no caller passes a guess.
- A wait that cannot be read, or whose session works on (`working`), is not a wait: every face shows the run as running (the reader already says it).
- The Backlog pages, the run page and the flow page take the kept `Reading` (`Desk.waits_read`): they draw what it keeps (no answer at all: each run in its own state) and say once how current it is, with the cause when a read failed; no page becomes an error page and no face invents "nothing waits". Only `counted` reads `waits_kept`, which raises `OpError` only with no answer at all.
- Names: `person_wait`, `wait_says`, `support_words`, `WAITS_FOR_YOU` in `brief.py`; `Waits.asks_of`; `Desk.waits_read`, `Desk.waits_kept`; `_states`, `_by_person` in `fill.py`; test file `engine/tests/test_every_face_waits.py`.
- Delete, with no alias: the `kinds` locals in `run_state` and `run_picture`, the "Needs you" and "Waiting for you" literals, the `waits=ops.waits(...)` at single-board callers.
- Not done here: `flow.wait_of` and the other kinds of wait (task 789).

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | every face shows the stand-in's marker | `engine/tests/test_every_face_waits.py` | unit, no Temporal | report state, run page state, board card, task page, `task show`, `task board`, API board and task |
| 2 | a support-handled stand-in reads as support everywhere | `engine/tests/test_every_face_waits.py` | unit | no "Waits for you"; the step picture's word and the board's mark agree |
| 3 | a stand-in returning None shows running everywhere | `engine/tests/test_every_face_waits.py` | unit | the open agent step is "Running" in report, run state and picture |
| 4 | no face function decides waiting from a kind | `engine/tests/test_every_face_waits.py` | unit (ast scan) | fails, naming the function, on a seeded sample module; passes on the faces |
| 5 | the report's states from the item | `tests/test_report_fill.py` | unit | waiting with question, support, working (running), ended |
| 6 | the run page's state and picture | `engine/tests/test_flows_desk.py`, `engine/tests/test_flow_desk.py` | unit | the open step draws the mark's words; an ended run is unchanged |
| 7 | the waits are read once for N projects | `engine/tests/test_desk.py` | unit | `counted` for three projects calls `ops.waits` once |
| 8 | the board joins the waits itself | `engine/tests/test_agent_question_waits.py` | unit | `backlog.board` with no `waits` marks the card |
| 9 | the drawer says the question once | `engine/tests/test_agent_question_waits.py` | unit | the question's text occurs once in the page |
| 10 | the CLI card line fits the terminal | `engine/tests/test_agent_question_waits.py` | unit | with `COLUMNS` set, the line is no wider and ends in "…"; `task show` is whole |
| 11 | the sample's `read_at` is the sample clock | `engine/tests/test_desk.py` | unit | two renders of `/sample/backlog-board` are identical |
| 12 | no pinned markup | `engine/tests/test_agent_question_waits.py` | unit | the card's plain text says "Waits for you at plan: <question>" |

Fixtures: `Isolated`, `Served`, `make_flow_repo`, `as_workflow` (`test_agent_question_waits.py` and `test_flow_engine.py`), `INFO`/`NAMES` and `run(...)` of `tests/test_report_fill.py`, the `desk/samples.py` views. Tests 1 to 3 run `test_agent_question_waits.py`'s setup with a running agent step that asked nothing.

## Looks

```toml
[[look]]
id = "run-page"
page = "/sample/run-going"

[[look]]
id = "backlog-board"
page = "/sample/backlog-board"

[[look]]
id = "backlog-task"
page = "/sample/backlog-task"
```

## Implementation Checklist

1. [x] Modify `plugins/factory/sfactory/brief.py`: add `WAITS_FOR_YOU`, `support_words`, `wait_says`, `person_wait`.
2. [x] Modify `plugins/factory/sfactory/reports/fill.py`: add `_states` and `_by_person`, take `wait` in `engine_blocks`, read `brief.person_wait` in `refresh`.
3. [x] Modify `engine/engine/ops.py`: `Waits.mark` from the words owner; add `Waits.asks_of`.
4. [x] Modify `engine/engine/desk/pages.py`: `run_state`, `runs_html`, `run_picture`, `run_page` and `CALL_WORDS` read the wait from the arguments.
5. [x] Modify `engine/engine/backlog.py`: `waits` optional in `board` and `board_if_any`, joined in the service.
6. [x] Modify `engine/engine/api.py`: drop `waits=` from the backlog read and `_task`.
7. [x] Modify `engine/engine/desk/server.py`: add `waits_kept`; `counted` takes it; the run route, `backlogs`, the Backlog page and settings use it.
8. [x] Modify `engine/engine/desk/backlog_pages.py`: the runs table's waiting state drops the question.
9. [x] Modify `plugins/factory/sfactory/tasks/cli.py`: `waits_words` takes the room; `card_line` passes it.
10. [x] Modify `engine/engine/desk/samples.py`: `read_at` from `_at(-2)`; the run samples pass `ops.Waits()`.
11. [x] Create `engine/tests/test_every_face_waits.py`: tests 1 to 4.
12. [x] Modify `tests/test_report_fill.py`: test 5, and the existing `engine_blocks` call takes `wait`.
13. [x] Modify `engine/tests/test_flows_desk.py`, `engine/tests/test_flow_desk.py`, `engine/tests/test_desk_design.py` and `engine/tests/test_endings_faces.py`: the new arguments; test 6.
14. [x] Modify `engine/tests/test_desk.py`: tests 7 and 11.
15. [x] Modify `engine/tests/test_agent_question_waits.py`: tests 8 to 10 and 12.
16. [x] Run the tests named in Testing Approach (`python3 -m unittest tests.test_report_fill`, and in `engine/`: `test_every_face_waits`, `test_agent_question_waits`, `test_flows_desk`, `test_flow_desk`, `test_desk_design`, `test_endings_faces`, `test_desk`, `test_every_face`) and `python -m mypy engine`, and fix what they report.

## Acceptance Criteria

- [x] `reports/fill.py`'s run state comes from `brief.person_wait`: an agent's question reads "Waits for you at <step>: <question>", a support-handled wait "With support at <step>" (`tests/test_report_fill.py`).
- [x] `pages.run_state` and `pages.run_picture` read `ops.Waits`; neither reads a step kind (`test_every_face_waits`, tests 1 to 4).
- [x] The conformance test passes with the reader replaced by a stand-in on all eight faces, and fails when a face function compares "human" and says a waiting state.
- [x] `counted` for every project reads `ops.waits` once per refresh (`engine/tests/test_desk.py`).
- [x] `backlog.board` and `board_if_any` need no `waits` from a caller that builds one board (`engine/engine/backlog.py`).
- [ ] The run page's state and step picture read in both themes at phone width with the wait's words and no sideways scroll (look:run-page); the backlog board card keeps its wait mark and question (look:backlog-board); the task drawer shows the agent's question once (look:backlog-task); `factory task board` cuts it to the terminal's width; the backlog samples use the sample clock; `test_agent_question_waits.py` pins no markup.

## Open Questions

- [ ] The report cannot say the support case's number the engine's faces say ("Support case 12"): the plugin may not import the engine. Recommended: accept "With support" in the report, because the case is one click away on the task page and the words' owner stays one place; a later change can pass the engine's mark into `refresh` from `activities/flows.py` if the principal wants the number there.
- [x] `Desk.waits_kept` rode the `engine.state` reader. Resolved after review: one reading kind held two facts of different types, under the wrong source. The waits have a reader of their own, `run.waits` = `replace(INBOX, kind="run.waits")` in `readings.py` (the inbox's source and freshness, `local`), so no new chosen value; `Desk.waits_read` returns that reading.
- [ ] (build) `flow_page`/`flow_body` had no wait to pass to `runs_html`, which the design makes take `waits`. Filled in
  the repo's pattern: `flow_page` takes `waits` (keyword, required; the `/flow` route reads `Desk.waits_kept`), and
  `flow_body` takes `waits` optional, refusing (ValueError) a project's view without it; the base flow lists no runs
  and passes none (`flows_pages.py` unchanged). Recommended: keep.
- [ ] (build) `Desk.waits_kept` reads with `until_read=True`: a cold key otherwise returns "being read" at once, and a
  background count (`counted`, run by `warm`) would keep that as its failure until the reader's freshness passes.
  Recommended: keep (it waits only for the first read, as `counted`'s own `ops.waits` call did before).
- [x] (build) The run page's head says the run's mark too (`ui.pill("waiting", Waits.mark)`), so the page's state and
  its step picture agree. Resolved after review: the open step's Result cell says the same mark, and the page shows
  the question whole ("Asks you"); a call box holding the wait says the run's mark, as the step inside it does
  (`CALL_WORDS` has no "waiting" entry).
- [x] (build, after review) The run page, the flow page, `runs_html` and `run_state` take the waits as the kept
  `Reading[ops.Waits]` (`Desk.waits_read`), not a bare `ops.Waits`: an open run says how current that read is
  (`pages.as_of`), and a failed first read draws the page with the run's own state and the cause, never a 404.
  Resolved at the merge question: the Backlog pages do the same. A project's board and every project's Backlog take
  the `Reading`, draw what it keeps (no answer at all: each run in its own state) and say once above the board or the
  cards when it is not current (`backlog_pages.waits_note`); no card repeats the cause and no page becomes an error
  page. Tasks settings draws no run, so it builds its board with no waits and never reads them: its link always
  opens. `Desk.waits_kept` raises only with no answer at all, as before the move; only `counted` reads it.
- [x] (build, after the merge question) The class (a page that draws from a kept reading keeps its page when a
  refresh fails, says how current it is once, and says it could not read when it has nothing) is held by
  `test_live_reads.AFailedRefreshKeepsThePage`, over every path the Desk answers (`desk_branches`) and the readings
  each page asks as it draws. Eleven readings already broke it on pages this change does not touch (the sidebar and
  top bar, the Overview, the Inbox, Machines, Production, Costs, Flows); the test lists them in `GAPS`, each with what
  it does, and fails when one of them holds on every page, so the list only shrinks. Recommended: file one task, "Every
  Desk page keeps its page and says how current it is when a kept reading's refresh fails", which empties `GAPS`.
  Resolved at the bar: `GAPS` is keyed by (reading, page), so every other pair is held and a listed pair that holds,
  or that no page tries any more, fails; the frame's two readings are one gap on every page, since the one layout
  draws them. `run.waits` must be tried on `/backlog`. A reading asked inside another's read (the top bar's health
  reads the engine's state when its refresh is due) counts as that reading's, so the pairs do not change with the
  clock. The follow-up is filed: task 851, done when `GAPS` is empty and the allowance is removed.
- [x] (build, after the bar) The board pages' line names what is not current ("Who waits on what is not current: read
  5 min ago; the last try failed: …", `ui.read_note`), so it is not taken for the board's own age. With no answer at
  all, the all-projects cards draw "need you" as a dash, not linked and not as zero, and both findings say "who waits
  for you is not known". A held answer keeps its numbers. The class scan of `test_every_face_waits` covers
  `engine/engine` and `plugins/factory/sfactory` whole, not a list of face modules.
- [ ] (build) Three tests outside the Files table pinned words this design changes and were updated by one line each:
  `tests/test_board_waits.py` (the card line is now cut to the terminal: the test sets `COLUMNS=200` for "whole"),
  `engine/tests/test_backlog_engine.py` (the report says "Waits for you at You decide", not "Needs you: …").
  `pages.support_case_words` duplicated `brief.support_words` and was deleted (its one caller reads the owner), and
  the report sample in `samples.py` says the new words. Recommended: keep (one owner of the words).
- [x] (build) The backlog samples read `read_at` on the sample clock (`_at(-2)`). Resolved after review:
  `backlog_page`, `settings_page`, `freshness`, `read_age` and `read_age_of` take the page's moment (`now`, the clock
  when None) and the samples pass `samples.NOW`, so the looks say "read 2 min ago" on any day.
- [ ] (build, after review) `factory task board` cuts the question only when there is a width to fit (a terminal on
  stdout, or `COLUMNS`); piped or captured, the line is whole (rule 10: no fallback of 80 columns deciding it).
  Recommended: keep.
