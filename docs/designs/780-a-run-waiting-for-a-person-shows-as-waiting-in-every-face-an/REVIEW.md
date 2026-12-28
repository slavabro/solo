# Review: #780 — A run waiting for a person shows as waiting in every face

**Design:** [design.md](design.md)

## What This Does

A run waiting on an agent's question now shows as waiting everywhere, with its question, and the inbox lists it.

- The board no longer works out "waits" on its own (it only knew human steps); it reads the inbox's answer.
- `factory task show`, the task page, the board and the API say "waits for you" and what it asks.
- A test blocks an agent step and checks the inbox on the Desk, the API and the CLI, then answers it and checks it leaves.
- The reason the inbox said "nothing waits" on 26 Dec is not visible in the code: the first step is a test that reproduces it.

## Data Changes

Nothing stored changes.

## New Files

- `tests/test_board_waits.py`
  board marks a run waiting by the reader's answer, for a human step and an agent's question
- `engine/tests/test_agent_question_waits.py`
  one blocked run: inbox on the engine's read, the CLI, the Desk and the API; the board on all faces; answered, it leaves and runs

## Modified Files

- `plugins/factory/sfactory/brief.py`
  `wait_marks(items)`: run id → what the run asks, from `waiting`'s items: the one shape every face's mark is built from
- `plugins/factory/sfactory/board.py`
  `load` takes `waits`; `RunMark` gets `asks`; the `kinds == "human"` rule is deleted
- `plugins/factory/sfactory/dispatch.py`
  `of_project` passes its `waiting` ids on to `board.load`
- `plugins/factory/sfactory/tasks/cli.py`
  `task show` and `task board` read `brief.waiting` and pass it; the runs line says "waits for you" with the step and its question
- `engine/engine/ops.py`
  `Waits` carries the question of each run (`asks`); `waits()` fills it from the same items
- `engine/engine/backlog.py`
  `_board_of` passes `ops.waits(settings)` to `board.load`
- `engine/engine/desk/backlog_pages.py`
  the task page and board card show the question beside "Waits for you" (a word, not colour alone)
- `engine/engine/desk/samples.py`
  a sample of the Backlog board with one card whose run waits on an agent's question (`backlog-board`), served at `/sample/backlog-board`, so the page can be looked at

Totals: 2 new, 8 modified, 0 deleted
