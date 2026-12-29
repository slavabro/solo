# Review: #885 — A run open when its project moves to the config branch keeps reading its settings

**Design:** [design.md](design.md)

## What This Does

A run that was open when its project moved its settings to the config branch keeps reading the settings it started
with, so no one ever has to set its pin by hand again.

- The rule: a run reads the pair it started on. A run pinned before the move has only a code pin. Once its branch
  merges main, its factory files are read at that code commit, laid out exactly as a config commit is.
- A run that never merges main reads its own folder, as before. A run started after the move reads its config pin,
  as before. A run with no pin at all is refused, and the refusal names the run.
- Nothing happens at the move itself. The rule covers this machine's runs, another machine's, and a run started a
  second before the move, FamilyOffice's move included.
- One shape: the move and the reader lay a pre-move commit by the same function (`split` moves beside
  `lay_branch`), so they cannot disagree.

## Modified Files

- `plugins/factory/sfactory/configbranch.py`
  `split` moves here from settingskinds, beside `lay_branch`. `lay_branch` writes a missing `settings.toml` from the factory half of the commit's own `.factory.toml` (`split`); a config commit has none, so it stays empty as now. One shape for every commit laid.
- `plugins/factory/sfactory/settingskinds.py`
  `split` is deleted; `_move` calls `configbranch.split`. `_moving` builds the move's first commit through `lay_branch`, so the move and the reader lay a pre-move commit by one function.
- `plugins/factory/sfactory/projectfacts.py`
  `side`: for a run with a code pin and no config pin, the code commit, when the checkout's `.factory.toml` says the project has moved. A checkout that has not moved keeps reading its folder. One `for-each-ref`, as now.
- `plugins/factory/sfactory/config.py`
  `laid` keeps the laid trees of commits a code pin reads. `load` names the run when it refuses a run that has no pin in the clone.
- `tests/test_factory_side.py`
  Over a real local remote: a run pinned before the move whose branch merged main answers every command from its code commit; the same on a second clone; a run started after the move reads its config pin; a run that never merges reads as before; a run with no pin is refused, naming it.
- `docs/factory-toml.md`
  "Every reader reads the same place" says where a run pinned before the move reads.

Totals: 0 new, 6 modified, 0 deleted

## Key Decisions

- Why no pinning at the move, though the ask asked for it? The reader rule alone covers every run, on every machine.
  Pinning at the move would be a second mechanism for the same fact, and only in the engine's clone.
- Why no move preview listing the runs, though the ask asked for it? With no pinning there is nothing to list, and a
  preview for the move is its own work, to be filed as its own task if wanted.
- Why tools-tier tests, not an engine test? What failed was the checkout's reader, which the CLI runs. The engine's
  own read of a run's pair never failed.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
