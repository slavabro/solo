# Review: #926 — Every read and action in the engine's list says its topic, its options, what it answers and one example

**Design:** [design.md](design.md)

## What This Does

The engine's list of reads and actions becomes something an agent can learn the system from. Today agents read the
database and Temporal directly instead.

- Every read says, as data, its topic, every option it takes, what its answer holds (each top-level key with a
  sentence) and one example call. Every action says its topic and one example, and its fields stay as they are.
- A read refuses an option it does not declare, naming the ones it does take. Its code can't ask for an undeclared
  one either: asking fails loudly, and a test catches it.
- `factory engine get / topic=runs` or `entry=ruler` answers just that part of the list. The whole list stays
  available for programs. It answers even while the engine is off, because the list needs nothing from it.
- `factory doc show api` prints the API's document, generated from the list each time, never written by hand.
- What a key of an answer means is written once, next to the type that builds it, so adding a field touches one file.
  No sentence repeats a default value, which is how the old text drifted from the code.
- One test runs every read's example and every action's preview example against a fixture project. Each must answer
  with a value; a read's answer may hold only the keys it describes.

## New Files

- `plugins/factory/sfactory/apidoc.py`
  `render(table)`: the API's document as Markdown, built from the table's own answer (`GET /`): the topics, then per topic each read's options, answer and example, and each action's fields and example.
- `engine/tests/test_every_entry.py`
  The table's contract, beside `test_every_face.py`. Every entry has a declared topic and an example that calls it. A read declares its path values and refuses an undeclared option. A handler that reads an undeclared option fails. Every example runs on a fixture world and answers, a read's with only described keys and an action's preview with a value. One topic or one entry gives exactly those entries. The generated document covers every entry. The table answers while the engine is off.
- `tests/test_apidoc.py`
  `apidoc.render` on a small table built in the test: one section per topic in the table's order, each entry's options, answer and example in it, and no colour. `doc_show("api")` prints the rendering of what the engine answers, or the engine's refusal or "not installed" with exit 1.

## Modified Files

- `engine/engine/api.py`
  The table's facts as data. New: `Topic` with the one `TOPICS` list; `Example` with `SAMPLE` (the ids examples name); the `Options` mapping and `Undeclared`; the shared option fields (`DAYS`, `PER`, `PAGE`, `BACKLOG_OPTIONS`); `keys_of(type)`, an answer's keys derived from a dataclass's fields and their sentences. `Read` gains `topic`, `options`, `answer`, `many` and `example`; `Action` and `Stream` gain `topic` and `example`. `perform` refuses an option a read does not declare, and hands the handler `Options`. `describe(topic, entry)` carries the new facts and narrows to one topic or one entry. Every entry is filled in, and each read's `says` is cut to what it answers.
- `plugins/factory/sfactory/board.py`
  Each `Filters` field says what it means (dataclass `metadata["says"]`, with its choices taken from `VIEWS`, `LANES`, `SORTS`, `ALL` and `CURRENT`; its default is read from the field, never written in the sentence). The backlog read's options come from this, the one owner. `CARD_KEYS` and `BOARD_KEYS`, beside `card_json` and `board_json`: each key those functions build, with its sentence.
- `plugins/factory/sfactory/runlog.py`
  Each `Run` field says what it is (`metadata["says"]`): the `runs` read's answer keys are derived from it.
- `engine/engine/ops.py`
  Each field of `FlowsView`, `FlowView` and `CostsView` says what it is (`metadata["says"]`): the `flows`, `flow-base`, `flow` and `costs` answers are derived from them.
- `engine/engine/backlog.py`
  Each `SettingsView` field says what it is (`metadata["says"]`), for the `tasks-settings` answer.
- `plugins/factory/sfactory/sdlc.py`
  Each `Block` field the `blocks` read encodes says what it is (`metadata["says"]`).
- `plugins/factory/sfactory/ci/model.py`
  Each `Snapshot` field says what it is (`metadata["says"]`), for the `ci` answer.
- `plugins/factory/sfactory/cli.py`
  `doc_show` adds generated documents: `api` is rendered from the engine's table on the current build (`factory_engine.get("/")`), never from a file. Its "no document" message names `api` too.
- `plugins/factory/sfactory/agent.py`
  `remote` finds an action's path by asking the table for that one entry (`/?entry=<name>`), not by fetching the whole list.
- `engine/engine/cli.py`
  The `get` and `do` help texts and the "no read at …" and "no action …" messages point to `get / topic=…`, `get / entry=…` and `factory doc show api`. `run` hands `cmd_table` a connector, not a client: the engine is reached on an entry's first call to `on_engine`, so a read that asks no engine (the table's own `routes`) answers while the engine is off.
- `engine/tests/test_api.py`
  Over HTTP: `GET /api/v1/?topic=runs` and `?entry=spend-on` give exactly those entries, a read given an unknown query option answers 400 `unknown-option`, and a read whose handler asks for an undeclared option answers 500.
- `engine/tests/test_fleet.py`
  `agent.remote` asks the table for the one entry it calls (`/?entry=<action>`), and an unknown name reaches the person as the table's 404 words.
- `docs/designs/platform.md`
  §2 and §3: each entry's topic, options, answer and example are data in the table. The document is `factory doc show api`, generated from it. `GET /api/v1/` takes `topic=` and `entry=`. The hand-written "**Resources:**" list of §3 becomes a pointer: the areas are `TOPICS` in `engine/engine/api.py`, asked with `GET /api/v1/?topic=`. The OpenAPI document stays deferred.
- `CLAUDE.md`
  A rules file. One "Adding" line: a read or an action is an entry in `engine/engine/api.py` with its topic, options or fields, answer and example, and `factory engine get / topic=…` and `factory doc show api` are where an agent learns the API. It grants nothing to an agent tier.

Totals: 3 new, 14 modified, 0 deleted

## Key Decisions

- Why are actions not held to their fields the way reads are? The ask keeps actions' fields as they are. The Desk's
  forms and the flow editor post keys that belong to the service reading them, so holding actions would mean
  declaring those forms, a change of its own (an open question below).
- Why render the document on each ask instead of committing `docs/api.md`? A committed file is a copy that needs a
  check to stay true. Rendering from the running build's list has no copy, and it shows the API the person calls.
- Why do the table's error words name `GET /` and not `factory engine get /`? The same words reach the CLI, HTTP
  callers and the fleet's own command, so they name the list itself, not one way of asking it.

## Open Questions

- Should actions also be held to their declared fields? Recommended: not now. Fold it into the next task that
  changes the flow editor's or the tasks form's fields, where those services declare their forms.
- Does a refusal count as an answer for an action's preview example? Recommended: no (changed at review). A refusal
  also passes when the example itself is wrong, so every preview must answer with a value, and the test's project
  holds what each preview reads.
- Should an action with no preview have its example run? Recommended: no. Running it acts on the engine and waits for
  a record the test's engine never writes. Its example is still checked against what the action takes.
- Should the document be committed as `docs/api.md` with a freshness check? Recommended: no. Generated on each ask,
  it has no copy to drift.
- Should a read's shown settings also appear in the list? Recommended: not now. The ask doesn't name them, and the
  existing face test already holds them.
- Split into two tasks? Recommended: no. About seventeen files, but half a list would fail its own test.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
