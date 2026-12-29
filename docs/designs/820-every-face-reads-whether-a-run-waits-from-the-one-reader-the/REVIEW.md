# Review: #820 — Every face reads whether a run waits from the one reader

**Design:** [design.md](design.md)

## What This Does

Makes the run report and the run page say the same thing as the board about a run that waits, and holds it with a test.

- An agent's question reads "Waits for you" with the question on the run report, the run page's state and its step picture, as it already does on the task page.
- A wait that support handles reads as with support everywhere, not "Needs you".
- A test replaces the one reader with a stand-in and checks that every face shows it, and fails if a face again decides from a step's kind.
- Seven small findings from task 780 are fixed: the waits are read once per request, the board joins them in the service, the drawer says the question once, the CLI board line is cut to the terminal's width, the sample uses its own clock, and a test stops pinning markup.

## Data Changes

Nothing stored changes.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table.

## Risks

- The run report says "With support" without the case number the Desk shows; the plugin cannot see support's cases.
- The Desk reads who waits on what through one kept reading of its own (`run.waits`, with the inbox's source and freshness), so a page can be as old as the inbox. When a refresh fails, the run, flow and Backlog pages keep what they have and say once how current it is; Tasks settings does not read it at all.

## New Files

- `engine/tests/test_every_face_waits.py`
  The conformance test: a stand-in reader, every face shows its marker; no step-kind decision of waiting in a face module

## Modified Files

- `plugins/factory/sfactory/brief.py`
  Own the wait's words once (`WAITS_FOR_YOU`, `support_words`, `wait_says`); the reader's item filter for one run (`person_wait`)
- `plugins/factory/sfactory/reports/fill.py`
  The report's run state comes from the reader's item, never the step kind; the timeline's "you" flag moves to its own helper
- `engine/engine/ops.py`
  `Waits.mark` uses the one words owner; `Waits.asks_of` gives a run's question
- `engine/engine/desk/pages.py`
  `run_state`, `runs_html`, `run_picture` and `run_page` take the run's mark from `ops.Waits`
- `engine/engine/desk/server.py`
  Read the waits once per request: the run page, `counted`, the Backlog pages; drop the `waits=` from callers that build one board
- `engine/engine/backlog.py`
  `board` and `board_if_any` join the waits in the service; `waits` is an optional read shared by a request that builds several boards
- `engine/engine/api.py`
  The backlog and task reads no longer pass `waits`
- `engine/engine/desk/backlog_pages.py`
  The task drawer says the agent's question once
- `plugins/factory/sfactory/tasks/cli.py`
  `factory task board` shortens the question to the terminal's width
- `engine/engine/desk/samples.py`
  The backlog samples' feed `read_at` from the sample clock; the run samples pass their waits
- `tests/test_report_fill.py`
  The report's states from the reader's item (waiting, support, not waiting)
- `engine/tests/test_agent_question_waits.py`
  Assert behaviour (plain text of the card), the question once in the drawer, the CLI board line shortened
- `engine/tests/test_flows_desk.py`
  `run_picture` takes the run's mark
- `engine/tests/test_flow_desk.py`
  `run_page` calls pass the waits
- `engine/tests/test_desk_design.py`
  `run_page` call passes the waits
- `engine/tests/test_endings_faces.py`
  `engine_blocks` call takes the wait
- `engine/tests/test_desk.py`
  `counted` reads the waits once for every project; the sample's `read_at` is the sample clock
- `engine/engine/readings.py`
  Who waits on what has a reading of its own, `run.waits`, with the inbox's source and freshness
- `engine/tests/test_live_reads.py`
  Every Desk page that asks a kept reading keeps its page when a refresh fails, and says it could not read when it has nothing
- `tests/test_board_waits.py`
  The CLI card line is whole when it is given the width for it
- `engine/tests/test_backlog_engine.py`
  The report says "Waits for you at …", not "Needs you"

Totals: 1 new, 21 modified, 0 deleted

## Open Questions

- Accept "With support" without the number in the report? Recommended: yes.
- Resolved: who waits on what has a reading of its own, `run.waits`, with the inbox's source and freshness (not the engine's state).
- Some pages that were there before this change do not yet keep their page, or say how current they are, when another reading's refresh fails (the sidebar and top bar on every page, the Overview, the Inbox, the board's dispatch strip, Machines, Production, Costs, Flows). The new test lists each as a known gap by reading and page, and fails when one of them holds or is no longer asked, so the list only gets shorter. They are one follow-up task, filed: task 851, "Every Desk page keeps its page and says how current it is when a kept reading's refresh fails: one owner draws it for every page, and the 20 known gaps close", done when the test's list is empty and the allowance is removed.
- `waits_note` (the board's not-current line for who waits on what) is a third form of the not-current line beside the two the other pages draw. Task 851 owns it: it makes the three helpers one, so it is not changed here.
- The one 404 the look logged on `/sample/run-going` is the browser's own request for `/favicon.ico`: the Desk has no route for it and no page here links to it, so it is not this change's. Leave it? Recommended: yes (every Desk page logs it alike). Accepted as explained.
