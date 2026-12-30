# Review: #913 — The Runs page has one-tap quick filters with counts: waiting for a person, failed, stopped, finished, all

**Design:** [design.md](design.md)

## What This Does

The Runs page, and each project's Runs tab, gets a row of pills above the list: Waiting for a person, Failed, Stopped,
Finished and All. Each pill shows its count, and one tap narrows the list.

- Runs are told apart in one place, the run log (`runlog.kind`). It splits "still open" into waiting for a person and
  running, and "didn't finish" into failed and stopped. The four totals the Overview shows now come from the same split.
- The existing quick views of every list become pills. Choosing one now keeps the other filters (project, flow) and
  the search, which is what makes them work on a project's tab.
- The API and CLI list runs by the same kinds: `factory engine get /runs kind=failed`, and
  `factory engine get /runs/kinds` for the counts.

## Modified Files

- `plugins/factory/sfactory/runlog.py`
  Adds the one classification of runs: `Kind`, `KINDS`, `KIND`, `OUTCOMES`, `ENDED_KINDS`, `kind(run, waiting)`, `outcome(run)`, `tally(runs, waiting)`
- `plugins/factory/sfactory/ui/listview.py`
  A quick view changes only the filters the list's quick views name. The other filters and the search stay, and its count is taken under them (`Spec.quick_keys`, `State.with_quick`, `quick_url`, `in_quick`)
- `plugins/factory/sfactory/ui/html.py`
  Quick views are drawn as a row of pills: count in each, the one in use shaded, ticked and `aria-current`. The row wraps at phone width (`quick_views`, `nav.quick` CSS)
- `engine/engine/desk/pages.py`
  The Runs list's State filter and grouping go by `runlog.kind`, and its quick views are the kinds marked `quick` plus All. `runs_page` and `flow_runs_html` take who waits. `run_outcome`, `RUN_FINISHED`, `RUN_OUTCOMES` and `RUN_OUTCOME_WORDS` are removed (now in `runlog`)
- `engine/engine/desk/overview.py`
  The runs trend counts with `runlog.outcome` and `runlog.OUTCOMES` instead of the removed page names
- `engine/engine/desk/server.py`
  `/runs` passes the kept waits reading (`waits_read`) to `runs_page`
- `engine/engine/api.py`
  The `runs` read takes `project=`, `flow=` and `kind=`. New `run-kinds` read (`/runs/kinds`): the count of each kind, and all
- `engine/engine/desk/samples.py`
  Adds `runs` and `runs-project` samples, so a look can open the Runs page and a project's Runs tab. `/runs` moves from `UNSAMPLED` to `ROUTES`
- `docs/designs/design-system.md`
  Quick views are a row of pills, separate from `tabs`. A quick view keeps the other filters and the search
- `tests/test_runlog.py`
  Tests that every kind and outcome comes from the run's state, result and who waits, with every kind counted
- `tests/test_listview.py`
  Tests the pill markup, and that a quick view keeps a filter it does not name
- `engine/tests/test_api.py`
  Tests `runs` narrowed by kind and flow, `run-kinds` counts, and that an unknown kind is refused
- `engine/tests/test_flow_desk.py`
  Tests the Runs page pills, their counts, the chosen one and the project kept. The State filter test uses a kind. Every run result shown has a kind
- `engine/tests/test_overview.py`
  The `RunCountTest` docstring names `runlog.outcome`, the classification it now checks

Totals: 0 new, 14 modified, 0 deleted

## Key Decisions

- Why does the change reach every list's quick views, not just the Runs page? A fix on one page would make two
  patterns. Every list that has quick views today behaves the same; they only look like pills now.
- Why are interrupted runs counted as Failed but runs with no answer as Stopped? Failed means something broke and
  someone should look. Stopped means a person, a limit or a missing answer ended the run.

## Open Questions

- Running and Didn't start get no pill. Recommended: they count in All and stay in the State filter menu.
- If the list of who waits cannot be read, no run counts as waiting. Recommended: the page says the read failed
  rather than guessing a count.
