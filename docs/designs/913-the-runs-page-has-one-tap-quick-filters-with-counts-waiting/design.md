# #913: The Runs page has one-tap quick filters with counts: waiting for a person, failed, stopped, finished, all

**Design:** drafting

## Description

The Runs page narrows by state only through the Add filter menu, and its states are the four outcomes of
`pages.run_outcome` (open, finished, didn't start, didn't finish). "Open" does not say which runs wait for a person,
and "didn't finish" does not tell failed from stopped. This change makes one classification of runs, `runlog.kind`,
which splits open into waiting for a person and running, and didn't finish into failed and stopped. The outcomes
become a coarser view of the same kinds. The Runs page and a project's Runs tab show a row of pills above the list:
Waiting for a person, Failed, Stopped, Finished and All, each with its count. The API's `runs` read takes `kind=`,
and a new `run-kinds` read gives the counts, so the CLI lists runs by the same kinds.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/runlog.py` | Modify | Adds the one classification of runs: `Kind`, `KINDS`, `KIND`, `OUTCOMES`, `ENDED_KINDS`, `kind(run, waiting)`, `outcome(run)`, `tally(runs, waiting)` |
| 2 | `plugins/factory/sfactory/ui/listview.py` | Modify | A quick view changes only the filters the list's quick views name. The other filters and the search stay, and its count is taken under them (`Spec.quick_keys`, `State.with_quick`, `quick_url`, `in_quick`) |
| 3 | `plugins/factory/sfactory/ui/html.py` | Modify | Quick views are drawn as a row of pills: count in each, the one in use shaded, ticked and `aria-current`. The row wraps at phone width (`quick_views`, `nav.quick` CSS) |
| 4 | `engine/engine/desk/pages.py` | Modify | The Runs list's State filter and grouping go by `runlog.kind`, and its quick views are the kinds marked `quick` plus All. `runs_page` and `flow_runs_html` take who waits. `run_outcome`, `RUN_FINISHED`, `RUN_OUTCOMES` and `RUN_OUTCOME_WORDS` are removed (now in `runlog`) |
| 5 | `engine/engine/desk/overview.py` | Modify | The runs trend counts with `runlog.outcome` and `runlog.OUTCOMES` instead of the removed page names |
| 6 | `engine/engine/desk/server.py` | Modify | `/runs` passes the kept waits reading (`waits_read`) to `runs_page` |
| 7 | `engine/engine/api.py` | Modify | The `runs` read takes `project=`, `flow=` and `kind=`. New `run-kinds` read (`/runs/kinds`): the count of each kind, and all |
| 8 | `engine/engine/desk/samples.py` | Modify | Adds `runs` and `runs-project` samples, so a look can open the Runs page and a project's Runs tab. `/runs` moves from `UNSAMPLED` to `ROUTES` |
| 9 | `docs/designs/design-system.md` | Modify | Quick views are a row of pills, separate from `tabs`. A quick view keeps the other filters and the search |
| 10 | `tests/test_runlog.py` | Modify | Tests that every kind and outcome comes from the run's state, result and who waits, with every kind counted |
| 11 | `tests/test_listview.py` | Modify | Tests the pill markup, and that a quick view keeps a filter it does not name |
| 12 | `engine/tests/test_api.py` | Modify | Tests `runs` narrowed by kind and flow, `run-kinds` counts, and that an unknown kind is refused |
| 13 | `engine/tests/test_flow_desk.py` | Modify | Tests the Runs page pills, their counts, the chosen one and the project kept. The State filter test uses a kind. Every run result shown has a kind |
| 14 | `engine/tests/test_overview.py` | Modify | The `RunCountTest` docstring names `runlog.outcome`, the classification it now checks |
| 15 | `engine/tests/test_backlog_engine.py` | Modify | The backlog's chosen quick view is now `aria-current="true"` with the ✓ tick (the pill markup) |
| 16 | `docs/designs/desk.md` | Modify | "Runs are counted one way" names `runlog.kind` and the kinds, not the removed `pages.run_outcome` |

## Technical Design

### One classification, two levels

`runlog.kind(run, waiting)` is the one place that tells runs apart. The run log owns the `Run` record, and the API, the
CLI and the Desk all read it (`principles.one-owner`). An open run is `waiting` when its id is in `waiting`, else
`running`. An ended run's kind comes from its result through `ENDED_KINDS`. Each `Kind` names the outcome it counts in,
so `runlog.outcome(run)` (the old `pages.run_outcome`) is derived from the kind and is not a second classification. The
Overview, the Runs page's lede and its tally keep counting by outcome, unchanged.

| Kind (`key`) | Words | Outcome | A quick filter | Which runs |
|---|---|---|---|---|
| `waiting` | Waiting for a person | open | yes | not ended, id in `ops.waits(...).ids` |
| `failed` | Failed | didnt_finish | yes | result failed or interrupted, or a result `ENDED_KINDS` does not name |
| `stopped` | Stopped | didnt_finish | yes | result stopped, rejected, budget, timeout (no answer), changes, revise |
| `running` | Running | open | no | not ended, not waiting (held by the spend switch or a place, or working) |
| `didnt_start` | Didn't start | didnt_start | no | result skipped (refused at its start) |
| `finished` | Finished | finished | yes | result ok or approved |

`KINDS` is listed in the order a reader looks. The pills are the kinds marked `quick`, in that order, then All. A new
kind or pill is one `Kind` entry (`principles.scales`).

Who waits comes from `ops.waits` (`Waits.ids`), the inbox's reader. Run places and stalls use the same set. The Desk
keeps it as the `run.waits` reading (`Desk.waits_read`), and the API calls `ops.waits` itself. Both pass the ids to
`runlog.kind`.

### Data flow

```
run log (runlog.each / recent) ──┐
                                 ├─ runlog.kind(run, waiting) ─┬─ Desk: runs_list facet "state" + quick views → pills, list
ops.waits(settings).ids ─────────┘                             ├─ API/CLI: GET /runs?kind=…  (narrowed, paged)
                                                               └─ API/CLI: GET /runs/kinds   (runlog.tally)
```

### The list toolkit's quick views (generic, every list)

The quick views already exist (`listview.Quick`, `html.quick_views`, used by the backlog and `/design`). Today they
have two faults, and both are fixed in the toolkit, not on the Runs page (`principles.one-pattern`):

- Choosing a quick view replaces every filter, so the project tab would lose its project. Now a quick view sets only
  the facets the list's quick views name (`Spec.quick_keys`). The other filters and the search stay, and its count is
  taken under them.
- They are drawn as `tabs` with an underline. Now they are a row of pills at the right above the toolbar, with the
  chosen pill shaded, bold, ticked (✓) and `aria-current`. No pill has a status tone, so none relies on red versus
  green. The row wraps (`flex-wrap`), so it fits a phone.

Existing quick views whose filters all fall within `quick_keys` behave as before. The backlog's and `/design`'s quick
views pick up the pill look.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where the classification lives | `runlog` (`kind`, `outcome`, `tally`); `pages.run_outcome` and its constants move there | The API cannot import a Desk page. One owner, and the outcome is derived from it |
| Interrupted, no answer, changes asked | interrupted → failed; timeout, changes, revise, budget, rejected → stopped | Failed means the work or its machine broke and someone should look. Stopped means a person, a limit or no answer ended it |
| Running and Didn't start | No pill. They count in All and stay in the State filter | The ask names four pills plus All. The State menu still reaches every kind |
| The address key | `state` stays, and its values become the kind keys | The filter is the same one. No stored link to an outcome value was found |
| Who waits when the waits reading has no value | Open runs count as running, and the page says the waits read failed or is stale (`as_of(waits)`) when any run is open | The page says the read failed rather than guessing. The same as the flow page's runs table (`pages.runs_html`) |
| API shape | `runs` stays a paged list (it gains filters), and the counts are a read of their own (`run-kinds`) | Existing callers of `runs` keep a list. The counts read walks the log only when it is asked for |

### Code Examples

```python
# plugins/factory/sfactory/runlog.py — add `Collection` to the `from collections.abc import ...` line; place this
# block right after `class Run` (before `SLOT = "slot"`); add to the module docstring's list, after the `get(...)` line:
#     kind(run, waiting) / outcome(run) / tally(runs, waiting)   how a run is told apart (KINDS) and counted at a glance
@dataclass(frozen=True)
class Kind:
    """A kind of run, the one way every face tells runs apart: its key (an address's and the API's), its words, the
    outcome it counts in at a glance (OUTCOMES), and whether a person comes to see it first (`quick`: the Runs list
    offers it in one tap)."""
    key: str
    word: str
    outcome: str
    quick: bool = False


OUTCOMES = ("finished", "didnt_finish", "didnt_start", "open")  # how a page counts runs at a glance (`outcome`)
KINDS = (Kind("waiting", "Waiting for a person", "open", True), Kind("failed", "Failed", "didnt_finish", True),
         Kind("stopped", "Stopped", "didnt_finish", True), Kind("running", "Running", "open"),
         Kind("didnt_start", "Didn’t start", "didnt_start"),
         Kind("finished", "Finished", "finished", True))  # in the order a reader looks
KIND = {k.key: k for k in KINDS}
ENDED_KINDS = {"ok": "finished", "approved": "finished", "skipped": "didnt_start",  # skipped: refused at its start
               "failed": "failed", "interrupted": "failed",  # its work or its machine broke
               "stopped": "stopped", "rejected": "stopped", "budget": "stopped", "timeout": "stopped",
               "changes": "stopped", "revise": "stopped"}  # a person, a limit or no answer ended it
# an ended run's result → its kind (a KINDS key); a result not named here failed


def kind(run: Run, waiting: Collection[str] = frozenset()) -> str:
    """How a run is told apart (a KINDS key): open, it waits for a person (its id in `waiting`, the runs the inbox's
    reader finds waiting, ops.waits) or it runs; ended, by its result (ENDED_KINDS)."""
    if not run.ended:
        return "waiting" if run.id in waiting else "running"
    return ENDED_KINDS.get(run.result or "", "failed")


def outcome(run: Run) -> str:
    """How a run counts at a glance (an OUTCOMES key), its kind's: whether it waits does not change that it is open."""
    return KIND[kind(run)].outcome


def tally(runs: Iterable[Run], waiting: Collection[str] = frozenset()) -> dict[str, int]:
    """How many runs of each kind, every KINDS key present."""
    out = dict.fromkeys(KIND, 0)
    for r in runs:
        out[kind(r, waiting)] += 1
    return out
```

```python
# plugins/factory/sfactory/ui/listview.py — class Spec: add this property after `defaults`
    @property
    def quick_keys(self) -> frozenset[str]:
        """The filters the list's quick views set: choosing one changes these only, every other filter stays."""
        return frozenset(k for q in self.quick for k in q.filters)
```

```python
# plugins/factory/sfactory/ui/listview.py — class State: replace `count_of` with these four methods
    def with_quick(self, quick: Quick) -> State[T]:
        """This state with `quick` chosen: its filters in place of the quick views' own, every other filter and the
        search kept."""
        kept = {k: v for k, v in self.chosen.items() if k not in self.spec.quick_keys}
        return replace(self, chosen={**kept, **quick.filters})

    def count_of(self, quick: Quick, items: Sequence[T]) -> int:
        """How many items `quick` would show, under the other filters and the search in use."""
        return len(self.with_quick(quick).shown(items))

    def quick_url(self, quick: Quick) -> str:
        """The list's address with `quick` chosen (`with_quick`)."""
        return self.url(**{k: quick.filters.get(k, "") for k in self.spec.quick_keys})

    def in_quick(self, quick: Quick) -> bool:
        """Whether `quick` is the view in use: the quick views' filters in use are exactly its own."""
        return {k: v for k, v in self.chosen.items() if k in self.spec.quick_keys} == dict(quick.filters)
```

```python
# plugins/factory/sfactory/ui/html.py — replace `quick_views`
def quick_views(state: listview.State[T], items: Sequence[T]) -> str:
    """The list's named views above its toolbar, as a row of pills, each with how many it would show under the other
    filters and the search; the one in use is shaded, bold, ticked and `aria-current`, never colour alone. Choosing one
    keeps every filter it does not set (listview.State.quick_url). "" when the list names none."""
    out = ""
    for q in state.spec.quick:
        on = state.in_quick(q)
        here = ' aria-current="true"' if on else ""
        tick = '<span class="tick" aria-hidden="true">✓</span>' if on else ""
        out += (f'<a href="{e(state.quick_url(q))}"{here}>{tick}{e(q.label)} '
                f'<span class="count">{state.count_of(q, items):,}</span></a>')
    return f'<nav class="quick" aria-label="Quick views">{out}</nav>' if out else ""
```

```css
/* plugins/factory/sfactory/ui/html.py — in CSS, right after the three `nav.tabs` rules */
nav.quick{display:flex;flex-wrap:wrap;gap:var(--space-s);margin:0 0 var(--space-s)}
nav.quick a{display:inline-flex;align-items:center;gap:var(--space-xs);min-height:var(--control);
padding:0 var(--space-m);border:1px solid var(--border);border-radius:999px;color:var(--fg);text-decoration:none}
nav.quick a[aria-current]{background:var(--track);border-color:var(--fg);font-weight:600}
```

```python
# engine/engine/desk/pages.py — delete RUN_OUTCOME_WORDS (above run_took); add `Collection` to the
# `from collections.abc import ...` line; replace runs_list
def runs_list(runs: list[Any], waiting: Collection[str] = frozenset()) -> ui_list.Spec[Any]:
    """The Runs list's registry: narrowed by flow, project and kind (runlog.kind; `waiting`: the runs that wait for a
    person), grouped by any of them; newest first. Its quick views are the kinds a person comes to see first
    (runlog.Kind.quick), then All. A new filter is one more `Facet`."""
    flows = sorted({r.process for r in runs})
    projects_ = sorted({r.project for r in runs})
    order = list(runlog.KIND)

    def kind(r: Any) -> runlog.Kind:
        return runlog.KIND[runlog.kind(r, waiting)]

    def words(r: Any) -> list[str]:
        return [w for w in (r.id, r.project, project_label(r.project), r.process, r.target, r.who, r.event,
                            kind(r).word) if w]

    return ui_list.Spec(
        "/runs", name=lambda r: r.subject or r.id, words=words, per=50,
        facets=(ui_list.Facet("flow", "Flow", [ui_list.Choice(f, f) for f in flows], lambda r: (r.process,)),
                ui_list.Facet("project", "Project", [ui_list.Choice(p, project_label(p)) for p in projects_],
                              lambda r: (r.project,)),
                ui_list.Facet("state", "State", [ui_list.Choice(k.key, k.word) for k in runlog.KINDS],
                              lambda r: (kind(r).key,))),
        groupings=(ui_list.ONE_LIST,
                   ui_list.Grouping("flow", "Flow", lambda r: ui_list.Band(0, r.process, r.process)),
                   ui_list.Grouping("project", "Project",
                                    lambda r: ui_list.Band(0, r.project, project_label(r.project))),
                   ui_list.Grouping("state", "State", lambda r: ui_list.Band(
                       order.index(kind(r).key), kind(r).key, kind(r).word))),
        sorts=(ui_list.Sort("started", "Newest first", lambda r: datetime.fromisoformat(r.started).timestamp()),
               ui_list.Sort("took", "Took longest", run_took)),
        quick=(*(ui_list.Quick(k.key, k.word, {"state": k.key}) for k in runlog.KINDS if k.quick),
               ui_list.Quick("all", "All")))
```

```python
# engine/engine/desk/pages.py — replace flow_runs_html
def flow_runs_html(runs: list[Any], settings: EngineSettings, project: str = "",
                   args: Mapping[str, str] | None = None, step: str = "", reasons: Mapping[str, str] | None = None,
                   none: str = "", behind: bool = False, waiting: Collection[str] = frozenset()) -> str:
    """The latest flow runs (`project`: whose), from the run log (every run in the engine), newest first; narrowed,
    grouped and sorted through the list's quick views and toolbar (`args`: the address's choices; `waiting`: the runs
    that wait for a person, runlog.kind). `step`: each run links to that step's latest attempt on its page; `reasons`:
    run id → the words kept with that step's bad attempt, a Reason column when given; `none`: what an empty list says
    instead of how to start a run; `behind`: a figure's runs, no toolbar."""
    if not runs:
        if none:
            return f'<p class="note">{e(none)}</p>'
        on = f" on {e(project_label(project))}" if project else ""
        return (f'<p class="note">No flow has run{on} yet. Start one with <code>factory engine flow run</code> '
                '(<code>/factory:run</code> in a session starts and watches one the same way).</p>')
    state = ui_list.State.read(runs_list(runs, waiting), {**({"project": project} if project else {}), **(args or {})})
    out = "" if behind else str(ui.toolbar(state, runs, "run", "Search runs"))
    page = state.paged(runs)
    if not page.bands:
        return out + empty("No run matches.", link(state.cleared_url(), "Show all"))
    return out + str(ui.list_table(state, page.bands, runs_columns(settings, step, reasons), "run", page))
```

```python
# engine/engine/desk/pages.py — replace runs_page
def runs_page(settings: EngineSettings, flow_runs: list[Any], project: str = "", args: Mapping[str, str] | None = None,
              behind: tuple[Any, Any, str, str, str] | None = None, waits: Reading[ops.Waits] | None = None) -> str:
    """The latest flow runs, from the run log: every project's, or one's (its Runs tab), with a quick filter for each
    kind a person comes to see (runlog.KINDS). `waits`: who waits on what (Desk.waits_read), which tells a run waiting
    for a person from one that runs; while a run is open the page says how current that read is (as_of). With `behind`
    (the figure's `flowstats.Metric`, its own times, its step, the step's name, the URL of every run of the flow),
    `flow_runs` are the runs that figure counts (`ops.runs_behind`), said in words first, each linked to its step and
    with the words kept with it."""
    if behind is not None:
        metric, times, step, step_name, all_runs = behind
        whys = getattr(times, "whys", ())
        reasons = {w.run: w.text or "no reason recorded" for w in reversed(whys)} if whys else None  # the latest wins
        body = figures.behind_body(metric, step_name, flow_runs, times, all_runs)
        body += part("Runs", flow_runs_html(flow_runs, settings, project, None, step, reasons,
                                            "No run counts in this figure.", True))
        return layout(f"Runs behind {metric.label.lower()}", "/runs", settings, None, body, project=project, tab="runs")
    waiting = waits.value.ids if waits is not None and waits.value is not None else frozenset()
    current = as_of(waits) if waits is not None and any(not r.ended for r in flow_runs) else ""
    older = info("Every run, newest first, a page at a time. Each run's steps, spend and log are on its page.")
    said = tally_words(run_tally(flow_runs))
    finding = ((f"{plural(len(flow_runs), 'run')}: " + ", ".join(said) if said
                else f"{plural(len(flow_runs), 'run')}, all finished well") if flow_runs else "")
    body = ((lede(e(finding.rstrip(": ")) + ".") if finding else "")
            + part("Flow runs", current + flow_runs_html(flow_runs, settings, project, args, waiting=waiting), older))
    return layout(f"{project_label(project)} runs" if project else "Runs", "/runs", settings, None, body,
                  project=project, tab="runs")
```

```python
# engine/engine/desk/pages.py — delete RUN_FINISHED, RUN_OUTCOMES and run_outcome (above run_tally; keep
# RUN_RESULT_MARKS); replace run_tally
def run_tally(runs: list[Any]) -> dict[str, int]:
    """How many runs of each outcome (runlog.OUTCOMES, the kinds counted at a glance), every key present."""
    out = dict.fromkeys(runlog.OUTCOMES, 0)
    for r in runs:
        out[runlog.outcome(r)] += 1
    return out
```

```python
# engine/engine/desk/overview.py — in runs_trend: the docstring's "(pages.run_outcome)" becomes "(runlog.outcome)",
# and these three lines change (the rest of the function stays)
    parts = {k: dict.fromkeys(days, 0.0) for k in runlog.OUTCOMES}
            parts[runlog.outcome(x)][d] += 1
    whole = [sum(parts[k][d] for k in runlog.OUTCOMES) for d in days]
# and inside runs_trend's `needs`:
        return x.id in waits or (latest_of[(x.project, x.process)] == x.id and runlog.outcome(x) == "didnt_finish")
```

```python
# engine/engine/desk/server.py — the `/runs` branch of Desk.page
        if path == "/runs":
            project = args.get("project", "")
            if "figure" in args:  # the runs behind one figure: a read, it changes nothing
                return self.runs_behind_page(settings, args)
            return Response(200, pages.runs_page(settings, runlog.recent(project=project), project, args,
                                                 waits=self.waits_read(settings)))
```

```python
# engine/engine/api.py — after `_paged`
def _runs_of(p: dict[str, str]) -> Iterator[Any]:
    """The runs a read asks for, newest first, read as they are walked: every run, or one project's (project=) and
    one flow's (flow=)."""
    project, flow = (p.get("project") or "").strip(), (p.get("flow") or "").strip()
    return factory_runlog.each(project, **({"process": flow} if flow else {}))


def _runs_read(ctx: Ctx, p: dict[str, str]) -> list[Any]:
    """A page of runs (`_paged`), narrowed to one kind (kind=, a runlog.KINDS key) by the one classification,
    runlog.kind, with who waits as the inbox's reader finds it (ops.waits): read only when a kind is asked for."""
    runs = _runs_of(p)
    if asked := (p.get("kind") or "").strip():
        if asked not in factory_runlog.KIND:
            raise Refused("kind: one of " + ", ".join(factory_runlog.KIND))
        waiting = ops.waits(ctx.settings).ids
        runs = (r for r in runs if factory_runlog.kind(r, waiting) == asked)
    return _paged(runs, p)


def _run_kinds(ctx: Ctx, p: dict[str, str]) -> dict[str, Any]:
    """How many runs of each kind (runlog.tally), narrowed as `runs` is, each kind with its words and whether the Runs
    page offers it in one tap; `all`: every run counted."""
    counted = factory_runlog.tally(_runs_of(p), ops.waits(ctx.settings).ids)
    return {"kinds": [{"key": k.key, "word": k.word, "runs": counted[k.key], "quick": k.quick}
                      for k in factory_runlog.KINDS], "all": sum(counted.values())}
```

```python
# engine/engine/api.py — in READS, replace the `runs` entry and add `run-kinds` right after it (before `run`, so
# /runs/kinds is matched before /runs/{id})
    Read("runs", "/runs", "every flow run, newest first, a page at a time (per, page); project= and flow= narrow it to "
         "one project's or one flow's runs, kind= to one kind of run (a key run-kinds lists)", _runs_read),
    Read("run-kinds", "/runs/kinds", "how many runs of each kind, the one way every face tells runs apart: each kind's "
         "key, words, count and whether the Runs page offers it in one tap (quick), and all: every run; project= and "
         "flow= narrow it as runs does", _run_kinds),
```

```python
# engine/engine/desk/samples.py — after `overview()`
WAITING_RUN = "feature-delivery-21"  # the sample run that waits for a person


def flow_runs() -> list[runlog.Run]:
    """The run log's latest runs over two projects, newest first: one waits for a person, one runs, and the rest
    ended each way a run ends."""
    def ran(n: int, hours: float, result: str | None, process: str = "feature-delivery",
            project: str = PROJECT) -> runlog.Run:
        start = NOW - timedelta(hours=hours)
        end = None if result is None else (start + timedelta(minutes=20)).isoformat()
        return runlog.Run(f"{process}-{n}", project, f"/srv/{project}", process, "task", str(n), "desk", "", "engine",
                          "plan", start.isoformat(), end, result)

    return [ran(21, 0.2, None), ran(20, 0.5, None), ran(19, 1, "failed"), ran(18, 2, "ok"),
            ran(7, 3, "stopped", "upgrade", "acme/site"), ran(17, 4, "ok"), ran(6, 5, "failed", "upgrade", "acme/site"),
            ran(16, 6, "rejected"), ran(15, 8, "ok"), ran(14, 9, "skipped"), ran(13, 10, "ok"), ran(12, 12, "budget"),
            ran(11, 14, "ok"), ran(10, 16, "interrupted"), ran(9, 20, "ok")]


def _waits() -> Reading[ops.Waits]:
    return Reading(ops.Waits({WAITING_RUN: ""}), _T)


def runs() -> str:
    """Every project's runs with the quick filters: 1 waiting for a person, 3 failed, 3 stopped, 6 finished, 15 in all."""
    return pages.runs_page(settings(), flow_runs(), waits=_waits())


def runs_project() -> str:
    """`acme/shop`'s Runs tab: the same quick filters, counted over its runs alone, the project kept in each."""
    return pages.runs_page(settings(), [r for r in flow_runs() if r.project == PROJECT], PROJECT, waits=_waits())
# PAGES: add "runs": runs, "runs-project": runs_project
# ROUTES: add "/runs": "runs"
# UNSAMPLED: delete the "/runs" entry
```

```markdown
<!-- docs/designs/design-system.md — the `tabs` row, and a row added after it -->
| `tabs` | A project's places, the parts of one detail page, each with its count; the address holds the tab | Quick views (in `toolbar`) |
| Quick views (in `toolbar`) | A list's named views as a row of pills above its toolbar, each with its count, the one in use shaded, ticked and `aria-current`; choosing one keeps the filters it does not set and the search | A filter of one value: Add filter |
<!-- the "Quick views first" rule row -->
| Quick views first | A named set of filters above the toolbar, as pills, each with its count under the other filters and the search; choosing one changes only the filters the quick views set |
```

## Principles

- principles.reuse: Reuses the list toolkit's quick views (`listview.Quick`, `html.quick_views`) and its State facet, the
  inbox's reader of who waits (`ops.waits`, kept as `run.waits`), the run log's `each`, and the API table's `runs` read
  with `_paged`. The Desk's `status_counts` was weighed: it has no address-kept choice, and the design system keeps it
  for lists without quick views. A second filter beside State was weighed and dropped: the kinds replace State's
  values. One read is new, `run-kinds`. Changing `runs` to return counts would break callers that expect a list.
- principles.a-flow: No behaviour a person tunes and no change of state: a read and a filter. No flow is named in code.
- principles.generic: Kinds come from the run log's state and results, the same for every project and flow. Nothing
  names a project.
- principles.root-cause: The root cause is that runs were counted at one coarse level only (`run_outcome`), owned by a
  page. The fix gives the classification one finer owner (`runlog.kind`), with the outcome derived from it. The
  generic quick view kept no other filter; that is fixed in the toolkit, so every list's quick views keep them.
- principles.simple: Adds one dataclass, three functions and one read. The pills are existing quick views. No new
  setting, store or component.
- principles.prior-art: GitHub's issue and Actions run lists keep the status in the address and show the count beside
  each status. Taken: one tap, the count, the address. Temporal's Workflows list filters by execution status with a
  count per status. Taken: status as the first filter. Left: its separate Terminated, Canceled and TimedOut, which
  fold into Stopped here because a person reads them alike.
- principles.scales: Pills, State values and API kinds are all derived from `runlog.KINDS`. A new kind is one entry. Flow
  and project values come from the runs, and counts hold for any number of runs.
- principles.a-setting: Which kinds are quick filters is data on the kind, not a setting. That is the ask's fixed
  set, and nobody needs to tune it per project.
- principles.one-owner: `runlog` owns the kinds, their words and the outcome map. `ops.waits` owns who waits. Pages and
  the API read both. The page's run-result marks (`RUN_RESULT_MARKS`) are a separate fact, and a test checks that
  `ENDED_KINDS` names every one of their results.
- principles.one-pattern: The pill look and keeping the other filters are changes to the design system's
  `quick_views`, recorded in `docs/designs/design-system.md`. No page-local markup or CSS.
- principles.decision-first: What needs the person comes first: Waiting for a person is the first pill, then Failed.
  The lede keeps the count of runs.
- principles.no-magic-values: Kinds follow the run's own state (ended, result) and the inbox's reading of who waits.
  No time, count or threshold is added. Tests build runs and waits directly and do not sleep.
- principles.code-over-agent: No agent step. Classification, counts and drawing are code.

## Constraints & Verification

- Names: `runlog.Kind`, `runlog.KINDS`, `runlog.KIND`, `runlog.OUTCOMES`, `runlog.ENDED_KINDS`, `runlog.kind`,
  `runlog.outcome`, `runlog.tally`, read as `factory_runlog.` in `engine/api.py` and as `runlog.` in the Desk.
- Remove `pages.run_outcome`, `pages.RUN_FINISHED`, `pages.RUN_OUTCOMES` and `pages.RUN_OUTCOME_WORDS` outright. Keep
  no alias or re-export. `pages.run_tally` and `pages.tally_words` stay, counting by `runlog.outcome`.
- `runlog.kind` never reads who waits itself. The caller passes the ids, so the run log stays free of the engine and
  the brief.
- `GET /runs`: an unknown `kind=` is refused, saying the allowed keys. With no `kind=`, `ops.waits` is not called and
  the read stays a page of the walk (the existing test that counts the rows read still passes). `GET /runs/kinds` walks
  every run asked for.
- `run-kinds` must come before `run` in `READS`, or `/runs/kinds` would be matched as the run with id `kinds`.
- The Desk's waits reading with no value means no run counts as waiting. With a run open, the page shows `as_of(waits)`,
  which says why the read failed.
- Quick views draw no status tone and no colour of their own. The chosen one differs by ground, weight, tick and
  `aria-current`.
- Do not add a second facet for kinds. The State facet carries them.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `KindTest.test_a_run_is_told_apart_by_its_state_its_result_and_who_waits` | `tests/test_runlog.py` | unit | Builds open runs (one whose id is in `waiting`) and ended runs with ok, approved, failed, interrupted, stopped, rejected, budget, timeout, skipped and an unknown result. Asserts each `runlog.kind` and `runlog.outcome` against the table in this design. `tally` has every `KINDS` key and sums to the number of runs. Asserts membership of the listed kinds, not the exact set (testing.no-inventory) |
| 2 | `test_a_quick_view_keeps_the_filters_it_does_not_name` | `tests/test_listview.py` | unit | A spec whose quick views set `tag` alone (`replace(SPEC, quick=(Quick("all", "All"), Quick("new", "New", {"tag": "new"}), Quick("long", "Long", {"tag": "long"})))`), read with `shelf=b`: New's and All's addresses keep `shelf=b`, and the counts are taken on shelf b (New 2, Long 1, All 2, worked out from `BOOKS`). Choosing New from `tag=long&shelf=b` replaces the tag and keeps the shelf |
| 3 | `test_quick_views_stand_above_the_toolbar` (updated) | `tests/test_listview.py` | unit | The new markup: `nav class="quick"`, `aria-current="true"` with the ✓ tick on the chosen one, the count span, one chosen at most |
| 4 | `test_runs_narrow_by_kind_and_flow_and_the_kinds_are_counted` | `engine/tests/test_api.py` | integration | Writes runs to the run log (`write_run`), patches `ops.waits` to return `ops.Waits({"<open id>": ""})`. Asserts that `GET /runs kind=waiting`, `kind=failed` and `flow=` narrow as expected, that `GET /runs/kinds` counts each kind and `all`, and that `kind=nope` is refused. Also asserts `ops.waits` is not called without `kind=` |
| 5 | `test_the_quick_filters_count_each_kind_and_keep_the_project` | `engine/tests/test_flow_desk.py` | unit | `runs_page` with waiting, running, failed, stopped, rejected and ok runs and `known(ops.Waits({...}))`. Asserts each pill's words and count (All counts every run), and that with `project` and `args={"state": "stopped"}` the Stopped pill is `aria-current` with ✓, its link keeps `project=`, and the list holds only the stopped runs |
| 6 | `test_a_filter_narrows_the_runs_and_the_address_keeps_it` (updated) | `engine/tests/test_flow_desk.py` | unit | `{"state": "failed"}` in place of `{"state": "didnt_finish"}` |
| 7 | `test_every_run_result_shown_has_a_kind` | `engine/tests/test_flow_desk.py` | unit | Every key of `pages.RUN_RESULT_MARKS` is in `runlog.ENDED_KINDS`: the drift check between the two owners |
| 8 | `test_a_run_whose_waits_were_not_read_says_so` | `engine/tests/test_flow_desk.py` | unit | `runs_page` with an open run and `Reading(None, error="the inbox is locked")`: no run counts as waiting (pill count 0) and the page carries the read's failure (`as_of`) |
| 9 | `RunCountTest` (docstring only), `PreviewKeepsStepWithDeskTest` (existing) | `engine/tests/test_overview.py`, `engine/tests/test_desk_samples.py` | unit | The Overview still counts by outcome. The `/runs` route draws `pages.runs_page`, the page the Desk draws there |

Fixtures to reuse: `known()` and `runlog.Run(...)` in `engine/tests/test_flow_desk.py`; `write_run` and `api.Ctx` as in
`test_runs_and_changes_are_read_a_page_at_a_time_not_the_history` (`engine/tests/test_api.py`); `QUICK`, `BOOKS` and
`state()` in `tests/test_listview.py`.

## Looks

The look server answers only pages that exist before the build, and the Runs samples (`/runs`, `/sample/runs-project`)
are added by this build. So the looks open the pages that draw the same shared part, `quick_views`, today: the design
system's sample list with one quick view chosen, and the backlog board. The Runs page's own pills, counts and project
tab are proved by tests 5 and 8.

```toml
[[look]]
id = "quick"
page = "/design?state=failed"
wait = "nav.quick"

[[look]]
id = "backlog-quick"
page = "/sample/backlog-board"
wait = "nav.quick"
```

## Implementation Checklist

1. Add `Kind`, `OUTCOMES`, `KINDS`, `KIND`, `ENDED_KINDS`, `kind`, `outcome` and `tally` to `plugins/factory/sfactory/runlog.py`, with the docstring line.
2. Add `Spec.quick_keys` and `State.with_quick`, `quick_url` and `in_quick` to `plugins/factory/sfactory/ui/listview.py`, and make `count_of` use `with_quick`.
3. Replace `quick_views` and add the `nav.quick` CSS in `plugins/factory/sfactory/ui/html.py`.
4. Replace `runs_list`, `flow_runs_html`, `runs_page` and `run_tally` in `engine/engine/desk/pages.py`, and delete `RUN_OUTCOME_WORDS`, `RUN_FINISHED`, `RUN_OUTCOMES` and `run_outcome`.
5. Point `runs_trend` in `engine/engine/desk/overview.py` at `runlog.OUTCOMES` and `runlog.outcome`.
6. Pass `waits=self.waits_read(settings)` to `runs_page` in `engine/engine/desk/server.py`.
7. Add `_runs_of`, `_runs_read` and `_run_kinds`, and the `runs` and `run-kinds` entries, in `engine/engine/api.py`.
8. Add `flow_runs`, `runs` and `runs_project` samples to `engine/engine/desk/samples.py`, register them in `PAGES`, route `/runs` in `ROUTES` and drop its `UNSAMPLED` entry.
9. Update the `tabs` row, add the `quick_views` row and update the "Quick views first" rule in `docs/designs/design-system.md`.
10. Add test 1 to `tests/test_runlog.py`.
11. Add test 2 and update test 3 in `tests/test_listview.py`.
12. Add test 4 to `engine/tests/test_api.py`.
13. Add tests 5, 7 and 8 and update test 6 in `engine/tests/test_flow_desk.py`.
14. Change the `RunCountTest` docstring in `engine/tests/test_overview.py` to name `runlog.outcome`.
15. Run the tests named in Testing Approach (`python3 -m unittest tests.test_runlog tests.test_listview`; in `engine/`: `python -m unittest tests.test_api tests.test_flow_desk tests.test_overview tests.test_desk_samples tests.test_desk`; `python -m mypy engine`) and fix what they report.

## Acceptance Criteria

- [ ] The Runs page shows the pills Waiting for a person, Failed, Stopped, Finished and All, in that order, each with its count (`pages.runs_list` quick views; test 5)
- [ ] Quick views are drawn as a row of pills, each with its count, and read in both themes (look:quick) (look:backlog-quick)
- [ ] Choosing a pill narrows the list to that kind (`state=` in the address). The chosen pill is shaded, bold, ticked and `aria-current`, and no pill carries a status tone (tests 3 and 5) (look:quick)
- [ ] Each count is what that pill would show under the other filters and the search, classified by `runlog.kind` alone. `runlog.outcome` is derived from it, and `pages.run_outcome` no longer exists (tests 1, 2, 5 and 7; reading `engine/engine/desk/pages.py`)
- [ ] The chosen pill is in the page's address, and choosing a pill keeps the flow and project filters (`listview.State.quick_url`; tests 2 and 5)
- [ ] A project's Runs tab (`/runs?project=…`) shows the same pills, counted over its runs, each link keeping the project (test 5)
- [ ] The pill row wraps at phone width with no sideways scroll (`nav.quick` CSS) (look:quick) (look:backlog-quick)
- [ ] `GET /api/v1/runs` takes `kind=`, `project=` and `flow=`, and `GET /api/v1/runs/kinds` counts each kind and all, by `runlog.kind` with `ops.waits`, so `factory engine get /runs kind=failed` and `factory engine get /runs/kinds` answer the same way (test 4)

## Open Questions

- [ ] Which kind is an interrupted run, a run with no answer (timeout), and one ended at "changes asked"? Recommended: interrupted is Failed; timeout, changes, revise, rejected and budget are Stopped. Failed is for work or a machine that broke and needs a look; Stopped is for a person, a limit or no answer that ended it.
- [ ] Should Running and Didn't start get pills? Recommended: no. The ask names four kinds plus All. Both count in All and stay in the State filter menu.
- [ ] Does "Waiting for a person" include a wait that support's case asks the person about? Recommended: yes (`Waits.ids`). The run still waits for a person, and run places and stalls already go by that set.
- [ ] What should the page show when who waits could not be read? Recommended: no run counts as waiting, and the page says why the read failed (`as_of`), as the flow page's runs table does. It never invents a count.
  Changed at the review's bar: while a run is open, its open runs are one kind, `runlog.OPEN` ("Open": `runlog.kind` with `waiting` None), in the State menu and its grouping, never Running; the Waiting for a person pill's count is a dash read as "not known" (`listview.Quick.known`), never 0, and the pill leads to the open runs (`state=open`), a choice the State menu names. With no run open, 0 is known and shown. The pill row starts at the left edge, in line with the toolbar under it.
- [ ] Should the pill look and the filters a quick view keeps change for every list, including the backlog and `/design`, or the Runs page alone? Recommended: every list. One pattern (`principles.one-pattern`). Every existing quick view behaves the same, because each sets all of its list's quick keys.
- [ ] Should the address key stay `state` once its values are the kind keys? Recommended: yes. It is the same filter, and no stored link to the old outcome values was found.
- [ ] Is a split needed? Recommended: no. One cohesive change of 14 files, most of them small edits and tests.
