# #788 Review: Resume from the failed step and the task page

**What changes.** A failed run that can go on shows "Resume…" on its last step's row in the run page, and beside the run on the task page.

**What stays.** Same `flow-resume` action, same confirm page and preview, same "is it resumable" test. The More menu entry stays.

**Stored things added:** none.

**Check.** Tests show the button for a resumable failed run and not for an ended-ok or non-resumable one; the button opens the existing confirm page; the run page is looked at in phone and desk width, both themes.

**Open question.** Whether to fold the "engine" test into `runlog.resumable` (recommended: later, own task).

## Modified Files

- `plugins/factory/sfactory/board.py`
  `RunMark` gains `resumable`, set in `build()`'s `mark()` from the run, the same expression `flow.py` gives the run page
- `engine/engine/desk/pages.py`
  `run_page`: the last step's row carries "Resume…" when `run["resumable"]`
- `engine/engine/desk/backlog_pages.py`
  `drawer_html`: a run row's last cell carries "Resume…" when `m.resumable`
- `engine/tests/test_flow_desk.py`
  Run page: shown on a resumable failed run, not on ended-ok or non-resumable
- `engine/tests/test_backlog_engine.py`
  Task page: same three cases; the button targets `/confirm?action=flow-resume`

Totals: 0 new, 5 modified, 0 deleted
