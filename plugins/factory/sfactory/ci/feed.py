"""The CI feed's read of one project (engine/feedkinds.py, the `ci` kind): it asks the CI system and keeps the answer
in the factory's copy (ci/store.py), which every face reads (ci/held.py). The one place that reads a project's CI on a
clock, so what the faces cost the CI system does not grow with who looks or how often.

What one read asks, each only when the state it holds says it is behind:

- **what goes on now** (`control.read`: the runs still going and those of the listed window, their jobs, the routing,
  the runners): not asked when CI control's tick has asked since this feed's last read (the tick keeps what it
  reads, `control.keep`), so a project the tick steers is listed once a tick, not twice; and not asked while nothing
  goes on, which one call tells (`_moved`: no held run is unfinished, and the runs started since the newest held one
  are as held), so a project at rest costs the CI system one call a read. A read a pushed event started always
  asks. What the one call cannot see, a run of before the newest held one that was run again, shows at the next
  read that asks: a pushed event's, or the full read.
- **every run of the record's window** (engine.toml `retention_days`): a full read, the feed's first and then at its
  reconcile interval. It also drops what left the window and what the CI system no longer lists, and asks whether
  the CI system runs anything here at all.
- **the default branch's newest commit and its tests** (`control.tip_of`): asked when the branch moved (as the
  checkout last fetched it), when the held runs of that commit changed, on a full read, or when the last ask failed.
- **the finished runs' jobs and earlier attempts not held yet**: one round a read (`control.fill`), the newest
  first, so a new install fills its window in the background and a view never waits on it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from .. import engine as install
from .. import gitfacts
from ..ui import fmt
from . import control, measure
from .providers import Provider, ProviderError, for_project
from .store import CONFIGURED, TIP, CiStore


@dataclass(frozen=True)
class Said:
    """What one read did: whether the CI system answered, how many runs are new or changed, and a sentence."""
    ok: bool
    changed: int
    message: str


def _moved(store: CiStore, name: str, system: Provider) -> bool:
    """Whether anything goes on that the copy does not hold as it is: a held run is unfinished (no call says more),
    or the runs the CI system lists from the newest held one on differ from what is held (one call)."""
    held = {p.id: p for p in store.runs(name)}
    if not held or any(not p.state.finished for p in held.values()):
        return True
    newest = max(p.created or 0.0 for p in held.values())
    return any(held.get(p.id) != p for p in system.pipelines_where(since=newest))


def _tip_runs(store: CiStore, name: str, sha: str) -> list[list[object]]:
    """The held runs of the commit `sha`, as what a change to its tests would change: each run, its state, its
    attempt."""
    return sorted([p.id, p.state.value, p.attempt] for p in store.runs(name) if sha and p.commit == sha)


def _tip(store: CiStore, proj: control.Project, system: Provider, full: bool) -> None:
    """Keep the default branch's newest commit and its tests, asked only when what is held is behind (the module's
    words)."""
    kept = store.now(proj.name, TIP)
    here = gitfacts.commit(proj.root, f"origin/{proj.default_branch}")
    if (not full and kept is not None and not kept["error"] and kept["sha"] == here
            and kept["runs"] == _tip_runs(store, proj.name, kept["sha"])):
        return
    sha, ci, error = control.tip_of(proj.root, proj.default_branch, system)
    store.keep_now(proj.name, TIP, {"sha": sha, "ci": ci, "error": error, "runs": _tip_runs(store, proj.name, sha)})


def read(root: Path, full: bool, every: float, pushed: bool = False, now: float | None = None,
         provider: Provider | None = None) -> Said:
    """One read of the project at `root`. `full`: read every run of the record's window (the feed's first read is
    one whatever it says); `every`: the feed's reconcile interval in seconds, which the copy keeps as how long it
    stands without a read (`Feed.kept`); `pushed`: an event of the CI system started this read. A read the CI system
    refused leaves the copy as it was, with why."""
    now = time.time() if now is None else now
    proj = control.project(root)
    system = provider or for_project(proj.root, proj.settings)
    store = CiStore()
    feed = store.feed(proj.name)
    if feed is not None and feed.source and feed.source != system.name:  # another CI system now: start the copy again
        store.forget(proj.name)
        feed = None
    full = full or feed is None or not feed.read_at
    window = now - install.shared().retention_days * fmt.DAY
    try:
        changed = 0
        if full or pushed or feed is None or (feed.pictured_at <= feed.read_at and _moved(store, proj.name, system)):
            changed += control.keep(proj.name, control.read(proj, system, now), now)
        if full:
            changed += store.keep_runs(proj.name, system.pipelines_where(since=window), whole_since=window)
            store.keep_now(proj.name, CONFIGURED, system.configured())
        _tip(store, proj, system, full)
        left = control.fill(proj.name, system, window, measure.failed_tests)
    except ProviderError as e:
        store.failed(proj.name, system.name, str(e), now)
        return Said(False, 0, str(e))
    store.read_done(proj.name, system.name, now, every, full)
    held = len(store.runs(proj.name))
    return Said(True, changed, f"{fmt.plural(held, 'run')} held, {changed} changed"
                + (f"; {fmt.plural(left, 'finished run')} still to read" if left else ""))
