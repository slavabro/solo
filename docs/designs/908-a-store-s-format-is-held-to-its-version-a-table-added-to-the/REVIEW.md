# Review: #908 — A store's format is held to its version

**Design:** [design.md](design.md)

## What This Does

Stops a change to a store's tables from breaking every installed machine while CI stays green. This is what stopped
every landing for three hours on 30 Dec.

- The lane's file goes back to the tables every machine already has. The names the CI system would not delete (what
  task 891 added a table for) move to the CI port's own memory file, where adding a key breaks nothing.
- A new test holds every database store to the format its version recorded. A table or column added without a new
  version fails CI, naming the store and saying "make it a new version, or put it back".
- A second test opens a file an earlier build made with today's code, for every store. This is the case that would
  have caught the incident.
- When the lane cannot be read, support opens a case in the Inbox. Until now, support's own sweep failed on the same
  error and said nothing.
- `factory ci status`, the API's Tests read and the CI page's Tests part now also show a name the CI system would not
  delete, with the same sentence the lane already shows.

## Data Changes

- `lane.v1.db`
  Loses the `refused_drops` table in code. No installed file has it, except this machine, where it was added by hand.
  No new version, so the waiting changes and the word owed to runs are kept.
- `ci/<project>.json` (the CI port's memory)
  Gains the key `refused_drops`: name, the CI system's words, since when. What the hand-added table held on this
  machine is not carried over: the next landing pass that cannot delete a name records it again.
- `tests/store_formats.json` (new, test data)
  Each database store's current version and its tables and columns, as the store is made.

## New Files

- `tests/store_formats.json`
  The recorded format (tables, columns, unique rules) of each SQLite store's current version, as `stores.open_db` makes it
- `tests/test_store_formats.py`
  The guard: a store whose format differs from its version's record fails, naming the store and "a new version, or put it back". The contract case: a file made from the record opens and is read by today's code

## Modified Files

- `plugins/factory/sfactory/stores.py`
  `Store` gains `schema` and `indexes`: the names of the constants in its owner that hold its tables and its access aids. Each SQLite store names them; the docstring says what holds a format to its version
- `plugins/factory/sfactory/merge/queue.py`
  Remove the `refused_drops` table from `SCHEMA`, and remove `refuse_drop` and `refused_drops`: the lane's store is version 1 again
- `plugins/factory/sfactory/ci/control.py`
  `refuse_drop` and `refused_drops` keep the names the CI system refused to drop in the CI port's memory (`ci/<project>.json`, key `refused_drops`)
- `plugins/factory/sfactory/merge/lane.py`
  The pass (`sweep`, `kept`) and the look (`pending`) read and write refused names through `ci/control.py`
- `plugins/factory/sfactory/merge/cli.py`
  `factory pr queued` reads refused names from `ci/control.py`
- `engine/engine/ops.py`
  The API's landing read takes `refused_drops` from `ci/control.py`
- `plugins/factory/sfactory/ci/fulltests.py`
  The full-tests read (`Tests`) carries the refused names with their sentence; `summary` (the API's Tests read, `factory ci status --json`) and `text` (`factory ci status`) show them
- `engine/engine/desk/ci_pages.py`
  The CI page's Tests part shows each refused name as the same "Not dropped" notice the lane part shows
- `engine/engine/desk/samples.py`
  The sample full tests carry one refused name, so `/sample/ci` shows the notice
- `engine/engine/support/service.py`
  A standing read (the lane, the limits) that cannot be read (`OpError` or `sqlite3.Error`) raises its own case in the Inbox. The sweep goes on, and the case clears once the read works
- `tests/test_lane.py`
  The refused-drop case records, shows, retries and lets go of a name from its new home
- `tests/test_ci_fulltests.py`
  The summary's keys include `refused`, and `summary` and `text` show a refused name with its sentence
- `engine/tests/test_api.py`
  The landing read's refused name is kept through `ci.refuse_drop`
- `engine/tests/test_ci_desk.py`
  The Tests part shows "Not dropped" with the sentence and since when
- `engine/tests/test_support.py`
  A lane that cannot be read is one case, reported once and cleared when the lane is read again
- `docs/factory-ci.md`
  The paragraph on refused drops says the record is kept in the CI port's memory and shown by the Tests read and `factory ci status` too

Totals: 2 new, 16 modified, 0 deleted

## Key Decisions

- Why move the names, not make a lane version 2? A new version starts empty: the changes waiting to land and the
  answers runs wait for would be lost. The names belong to the CI port anyway.
- Why compare what SQLite makes, not the schema text? So spacing or a comment is no change, and a real column change
  always is.
- Why does the guard read each store's schema from source, not import it? The engine's store needs packages the
  plain test job does not install.

## Open Questions

- Should JSON stores (production events, the agent probe's proof) be held too? Recommended: not now. Their readers
  already treat a missing key as absent.
- A scheduled flow whose every run fails reaches nobody. Recommended: file it as its own task (a flow that fails
  several passes in a row raises a support case). This fix covers the cause that hid this incident.
- Split the task? Recommended: no. Most of the 18 files change one line, and the parts are not useful alone.
- After it lands: drop the hand-added table from this machine's `lane.v1.db` and delete the kept copy, by hand.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
