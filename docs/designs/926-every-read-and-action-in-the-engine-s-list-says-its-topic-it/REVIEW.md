# Review: #926 — Every read and action in the engine's list says its topic, its options, what it answers and one example

**Design:** [design.md](design.md)

## What This Does

The engine's list of reads and actions becomes something an agent can learn the system from. Today it reads the
database and Temporal directly instead.

- Every read says, as data, its topic, every option it takes, what its answer holds (each top-level key with a
  sentence) and one example call. Every action says its topic and one example, and its fields stay as they are.
- A read refuses an option it does not declare, naming the ones it does take. Its code can't even ask for an
  undeclared one: asking fails loudly, and a test catches it.
- `factory engine get / topic=runs` or `entry=ruler` answers just that part of the list. The whole list stays
  available for programs.
- `factory doc show api` prints the API's document, generated from the list each time, never written by hand.
- One test runs every read's example against a fixture project and checks the answer has only the keys it
  describes. It also runs every action's preview example, and checks that asking for a topic or an entry gives
  exactly those entries.

## New Files

- `plugins/factory/sfactory/apidoc.py`
  `render(table)`: the API's document as Markdown, built from the table's own answer (`GET /`): the topics, then per topic each read's options, answer and example, and each action's fields and example.
- `engine/tests/test_every_entry.py`
  The table's contract, beside `test_every_face.py`. Every entry has a declared topic and an example that calls it. A read declares its path values and refuses an undeclared option. A handler that reads an undeclared option fails. Every example runs on a fixture world and answers, a read's with only described keys. One topic or one entry gives exactly those entries. The generated document covers every entry.
- `tests/test_apidoc.py`
  `apidoc.render` on a small table built in the test: one section per topic in the table's order, each entry's options, answer and example in it, and no colour. `doc_show("api")` prints the rendering of what the engine answers.

## Modified Files

- `engine/engine/api.py`
  The table's facts as data. New: `Topic` with the one `TOPICS` list; `Example` with `SAMPLE` (the ids examples name); the `Options` mapping and `Undeclared`; the shared option fields (`DAYS`, `PER`, `PAGE`, `BACKLOG_OPTIONS`). `Read` gains `topic`, `options`, `answer`, `many` and `example`; `Action` and `Stream` gain `topic` and `example`. `perform` refuses an option a read does not declare, and hands the handler `Options`. `describe(topic, entry)` carries the new facts and narrows to one topic or one entry. Every entry is filled in, and each read's `says` is cut to what it answers.
- `plugins/factory/sfactory/board.py`
  Each `Filters` field says what it is (dataclass `metadata["says"]`, with its choices taken from `VIEWS`, `LANES` and `SORTS`). The backlog read's options come from this, the one owner.
- `plugins/factory/sfactory/cli.py`
  `doc_show` adds generated documents: `api` is rendered from the engine's table on the current build (`factory_engine.get("/")`), never from a file. Its "no document" message names `api` too.
- `plugins/factory/sfactory/agent.py`
  `remote` finds an action's path by asking the table for that one entry (`/?entry=<name>`), not by fetching the whole list.
- `engine/engine/cli.py`
  The `get` and `do` help texts and the "no read at …" and "no action …" messages point to `get / topic=…`, `get / entry=…` and `factory doc show api`.
- `engine/tests/test_api.py`
  Over HTTP: `GET /api/v1/?topic=runs` and `?entry=spend-on` give exactly those entries, and a read given an unknown query option answers 400 `unknown-option`.
- `docs/designs/platform.md`
  §2 and §3: each entry's topic, options, answer and example are data in the table. The document is `factory doc show api`, generated from it. `GET /api/v1/` takes `topic=` and `entry=`. The OpenAPI document stays deferred.
- `CLAUDE.md`
  A rules file. One "Adding" line: a read or an action is an entry in `engine/engine/api.py` with its topic, options or fields, answer and example, and `factory engine get / topic=…` and `factory doc show api` are where an agent learns the API. It grants nothing to an agent tier.

Totals: 3 new, 8 modified, 0 deleted

## Key Decisions

- Why are actions not held to their fields the way reads are? The ask keeps actions' fields as they are. The Desk's
  forms and the flow editor post keys that belong to the service reading them, so holding actions would mean
  declaring those forms as a change of their own (an open question below).
- Why render the document on each ask instead of committing `docs/api.md`? A committed file is a copy that needs a
  check to stay true. Rendering from the running build's list has no copy, and it shows the API the person actually
  calls.
- Why do examples use sample ids (`owner/repo`, a sample run and task) that the test's world builds? So each example
  reads as a real call in the document, and still runs in the test. The project's id is the one thing swapped,
  because a project's id comes from where its code lives.

## Open Questions

- Should actions also be held to their declared fields? Recommended: not now. Fold it into the next task that
  changes the flow editor's or the tasks form's fields, where those services declare their forms.
- Does a refusal in words count as an answer for an action's preview example? Recommended: yes for actions, because
  it proves the path, the fields and the service's checks. A read must answer with a value and its described keys.
- Should an action with no preview have its example run? Recommended: no. Running it acts on the engine, and it waits
  for a record the test's engine never writes. Its example is still checked against what the action takes.
- Split into two tasks? Recommended: no. It is about eleven files, and half a list would fail its own test.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
