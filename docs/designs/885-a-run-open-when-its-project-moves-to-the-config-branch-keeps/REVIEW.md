# Review: #885 — A run open when its project moves to the config branch keeps reading its settings

**Design:** [design.md](design.md) · **Mockup:** [mockup.html](mockup.html)

## What This Does

A run that was open when its project moved its settings to the config branch no longer loses them, so the factory
never again refuses its commands until someone sets its pin by hand.

- The problem: a run pinned before the move has a code pin and no config pin. Once its branch merges main, its
  checkout's `.factory/` folder is empty. The one reader then looked only there, so every `factory` command in the run
  failed.
- The reader: such a run now reads its factory files at its own code pin, laid out the new way. A run that never
  merges main reads its checkout as before. A run with no pin at all is refused, and the refusal names the run.
- The move: its own step pins every run open at that moment to a config commit holding that run's own files. That is
  the move's commit when they are the same, which is the usual case. The step's result lists the runs it pinned.
- The preview: the move gets its own confirm page (`config-move`, like the undo's `config-revert`). It shows the
  settings the move carries and the open runs it will pin. The Settings tab's button, `factory config move` and the
  API all go through it.
- The gain: FamilyOffice's move, and every later move, needs no hand fix for the runs in flight.

## Modified Files

- `plugins/factory/sfactory/configbranch.py`
  Moves `split` here from settingskinds, so laying out a commit the new way has one owner. `lay_branch` now writes a pre-move code commit's `settings.toml` from the factory half of its `.factory.toml`. `_tree` is taken out of `_root_commit`. New `side_commit` gives the config commit a run pinned before the move reads.
- `plugins/factory/sfactory/settingskinds.py`
  `split` is removed (callers use `configbranch.split`). `_moving` lays the default branch's side through `lay_branch`, pins the open runs (`flow.pin_moved`) after the branch is made, and returns `pinned`.
- `plugins/factory/sfactory/flow.py`
  `_refs` becomes a module function. New `before_move` lists the open runs that have a code pin and no config pin. New `pin_moved` gives each of them its config pin, and pins none twice.
- `plugins/factory/sfactory/projectfacts.py`
  `side` reads a run's code pin when the run was pinned before the move and its checkout has since taken the move in. One `for-each-ref`, as before.
- `plugins/factory/sfactory/config.py`
  `laid` keeps code pins' laid trees too. `load` names the run when it refuses a run that has no pin at all.
- `plugins/factory/sfactory/cli.py`
  The settings-change step's result names the runs the move pinned. `factory config move` calls the new `config-move` action.
- `engine/engine/ops.py`
  New `config_move_preview`: the settings the move carries and the runs it pins. New `config_move`: starts settings.change kind move, checked as its preview was.
- `engine/engine/api.py`
  New action `config-move` with its preview, beside `config-revert`.
- `engine/engine/desk/server.py`
  `config-move` gets the same confirm page and the same return to the Settings tab as `config-revert`.
- `engine/engine/desk/settings_pages.py`
  The history's "Move them to the config branch…" button opens the `config-move` confirm page. The page then says that the move's run has started.
- `engine/engine/desk/pages.py`
  Adds `config-move` to the actions and confirm lists, its question and yes button, and the words for its preview rows.
- `engine/engine/desk/samples.py`
  Adds a sample of the move's confirm page (`confirm-move`), so the look can see it.
- `tests/test_factory_side.py`
  Tests for a run pinned before the move: its branch merges main and it still reads its files; it never merges and reads as before; a run with no pin is refused, naming it.
- `tests/test_settings_kinds.py`
  Tests that the move pins every open run to the config commit holding its own files, and that a second move run pins none twice.
- `engine/tests/test_api.py`
  Tests that the `config-move` preview names the runs it pins and is refused once the project has moved.
- `engine/tests/test_every_face.py`
  `factory config move` now calls `config-move`, which is in the one table.
- `engine/tests/test_desk.py`
  The unmoved Settings tab offers the move through `config-move`, and its confirm page lists the runs it pins.
- `docs/factory-toml.md`
  Two paragraphs: the move pins the runs open at it, and a run pinned before the move reads its code commit's files.

Totals: 0 new, 18 modified, 0 deleted

## Key Decisions

- Why not pin every open run to the move's own commit, as the ask words it? A run that started at an older main may
  have different flows or settings, and pinning it to the move's commit would switch them partway through its run.
  Such a run gets a commit of its own files, laid out the new way. Every other run gets the move's commit.
- Why fix the reader as well as pin at the move? Pins are local to each clone. A run on a machine the move did not
  run on, or a run open before this ships, still needs a rule. The reader rule covers it.
- Why a new `config-move` action instead of the generic "act" preview? The generic preview has no place for what
  one kind of change does. The undo already has its own action and preview, and this reuses that pattern.

## Open Questions

- The task touches 18 files, which is over the usual 15. Recommended: keep it as one task, because the move's pinning
  uses the reader's new way of laying out a commit. The split, if wanted: first the reader rule, then the move's pins
  and preview.
- Runs on another machine's clone are not pinned by the move. Recommended: leave them to the reader rule, which
  covers them.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
