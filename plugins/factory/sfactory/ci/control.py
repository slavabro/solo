"""CI control for one project: read its CI (`snapshot`), keep it running where the order says (`tick`), and change
the order (`use`). The engine ticks every project each minute (engine/workflows/ci.py); `factory ci` and the Desk call
the same functions.

What a tick does, in order:

1. reads the order in force (the live one, else `.factory.toml`), every target's health and the routing state;
2. decides the target (policy.choose) and, when it changed or the CI system's routing state is not that target's,
   routes there, recording the move and why;
3. re-runs the pipelines a re-run would place again (policy.rescues): jobs left queued on a target CI moved away
   from, and runs the CI system refused while CI was somewhere that can't take them.

Its memory between ticks (since when each target has been down), the jobs of the finished runs a usual is read from
(`held_jobs`) and the moves it made live in the factory's state folder (`ci/`, sfactory/stores.py), so the history
survives restarts and the Desk shows it.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .. import config as config_mod
from .. import atonce, display, identity, locks, runlog, stores
from .. import engine as install
from ..events import CI_BRANCH, LANE_HEADS
from ..merge.checks import DOCS_ONLY, NO_CI
from ..ui import fmt
from . import policy
from . import view as view_mod
from . import write as write_mod
from .model import Attempt, Health, Job, Pipeline, Snapshot, State
from .providers import Provider, ProviderError, TriggerError, for_project
from .settings import CiSettings, CiSettingsError


def folder() -> Path:
    return stores.place(stores.state_dir(), "ci")


@dataclass
class Project:
    root: Path
    name: str
    settings: CiSettings
    default_branch: str


def project(root: Path) -> Project:
    """The project's CI settings as its default branch has them (what every run uses)."""
    root = root.expanduser().resolve()
    cfg = config_mod.load_committed(root)
    return Project(root, cfg.project, cfg.ci, cfg.default_branch)


# ---- memory between ticks ------------------------------------------------------------------------------------------

def _memory_path(project: str) -> Path:
    return folder() / f"{identity.slug(project)}.json"


def moves_path(project: str) -> Path:
    """Where every change CI's controller and people made for the project is kept (a moves list shows the latest)."""
    return _moves_path(project)


def _moves_path(project: str) -> Path:
    return folder() / f"{identity.slug(project)}.moves.jsonl"


def read_memory(name: str) -> dict:
    try:
        data = json.loads(_memory_path(name).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_memory(name: str, data: dict) -> None:
    path = _memory_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, sort_keys=True))
    os.replace(tmp, path)


def update_memory(name: str, change: Callable[[dict], dict]) -> dict:
    """Changes the memory as `change` makes it of what is there now, under its lock: a tick and a view (or two) write
    it, and neither loses what the other wrote."""
    path = _memory_path(name)
    with locks.held(path.with_name(path.name + ".lock")):
        data = change(read_memory(name))
        write_memory(name, data)
    return data


def record_move(name: str, entry: dict) -> None:
    path = _moves_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:  # one write per line: appends never interleave
        f.write(json.dumps(entry, sort_keys=True) + "\n")


def moves(name: str, limit: int | None = None) -> tuple[dict, ...]:
    """The controller's and people's changes for this project, newest first: the latest `limit`, else the latest a
    list shows at a glance (display.glance: none needs the person); the whole log is `moves_path`."""
    limit = display.glance() if limit is None else limit
    try:
        lines = _moves_path(name).read_text(errors="replace").splitlines()
    except OSError:
        return ()
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
        if len(out) >= limit:
            break
    return tuple(out)


REFUSED = "refused_drops"  # the memory's key for what the CI system refused for good to drop, by the name started under


def refuse_drop(name: str, left: str, reason: str, now: float | None = None) -> None:
    """Keep that the CI system refused for good to drop what a full tests' start left under `left` (`reason`, its
    words), or that it no longer does (""): kept in the CI port's memory, since the names are its, where a new key
    changes no store's format. A refusal kept again keeps its first `since`; letting go of a name not kept writes
    nothing."""
    if not reason and left not in refused_drops(name):
        return
    at = _now_iso(time.time() if now is None else now)

    def change(m: dict) -> dict:
        kept = _refused(m)
        if reason:
            kept[left] = (reason, kept.get(left, ("", at))[1])
        else:
            kept.pop(left, None)
        return {**m, REFUSED: {n: {"reason": r, "since": s} for n, (r, s) in sorted(kept.items())}}
    update_memory(name, change)


def refused_drops(name: str) -> dict[str, tuple[str, str]]:
    """The names whose drop the CI system refused for good, by name: name → (its words, since when)."""
    return _refused(read_memory(name))


def _refused(memory: dict) -> dict[str, tuple[str, str]]:
    """What the memory keeps under REFUSED; an entry that cannot be read is left out (the next refusal keeps it
    again)."""
    kept = memory.get(REFUSED)
    if not isinstance(kept, dict):
        return {}
    return {n: (str(v["reason"]), str(v.get("since", ""))) for n, v in sorted(kept.items())
            if isinstance(v, dict) and v.get("reason")}


def _now_iso(now: float) -> str:
    return datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds")


# ---- reads ---------------------------------------------------------------------------------------------------------

def order_in_force(settings: CiSettings, live: dict[str, str]) -> tuple[tuple[str, ...], str, str]:
    """(order, "live" or "file", a problem with the live order in words)."""
    raw = live.get("order", "").strip()
    if not raw:
        return settings.order, "file", ""
    try:
        return settings.check_order([t.strip() for t in raw.split(",") if t.strip()]), "live", ""
    except CiSettingsError as e:
        return settings.order, "file", f"the live order {raw!r} is not usable ({e}); the file's order is in force"


def routable(provider: Provider, ref: str, files: dict[str, str] | None = None) -> tuple[bool, list[str]]:
    problems = provider.router_problems(provider.ci_files(ref) if files is None else files)
    return not problems, problems


@dataclass
class Read:
    """What one pass over the CI system found (shared by snapshot and tick)."""

    live: dict[str, str]
    order: tuple[str, ...]
    order_source: str
    health: dict[str, Health]
    runners: list = field(default_factory=list)
    pipelines: list[Pipeline] = field(default_factory=list)
    note: str = ""
    held: dict[str, float] = field(default_factory=dict)  # targets refused on billing, held since (policy.hold_refused)
    seen: dict[str, float] = field(default_factory=dict)  # the newest refusal counted per target (kept by tick)


def read(proj: Project, provider: Provider, now: float) -> Read:
    """CI now: the live routing, each target's health with its billing refusals held (policy.hold_refused), and the
    pipelines (provider.pipelines): every one still going and every one of the last `[ci] listed_hours`, each with
    its jobs (a finished one's are kept, read once), and any older one the newest of its workflow on its branch is
    told from, without them."""
    s = proj.settings
    live = provider.live()
    order, source, note = order_in_force(s, live)
    runners = provider.runners()
    since = now - s.listed_hours * 3600
    listed = provider.pipelines(since)
    wanted = [i for i, p in enumerate(listed) if not p.state.finished or (p.created or 0.0) >= since]
    pipelines = list(listed)
    for i, got in zip(wanted, atonce.run(lambda i: _with_jobs(provider, listed[i]), wanted,
                                          atonce.machine().remote)):  # each run's jobs asked side by side
        pipelines[i] = got
    memory = read_memory(proj.name)
    held, seen = (_times(memory.get(k)) for k in ("held", "seen"))
    refused, started = policy.refusals(pipelines, s.targets)
    health, held, seen = policy.hold_refused({name: provider.health(t, runners, now) for name, t in s.targets.items()},
                                             refused, started, held, seen, now, s.refused_retry_minutes * 60)
    return Read(live, order, source, health, runners, pipelines, note, held, seen)


def _times(kept: object) -> dict[str, float]:
    return {k: float(v) for k, v in kept.items() if isinstance(v, (int, float))} if isinstance(kept, dict) else {}


def _with_jobs(provider: Provider, p: Pipeline) -> Pipeline:
    return replace(p, jobs=provider.jobs(p))


def snapshot(root: Path, provider: Provider | None = None, now: float | None = None) -> Snapshot:
    """One project's CI now. A part that can't be read leaves `error` saying why; the rest is what could be read."""
    now = time.time() if now is None else now
    try:
        proj = project(root)
    except (config_mod.ConfigError, CiSettingsError, OSError) as e:
        return Snapshot(Path(root).name, "", (), "file", "", False, error=str(e))
    provider = provider or for_project(proj.root, proj.settings)
    s = proj.settings
    try:
        files = provider.ci_files(config_mod.revision(proj.root, proj.default_branch).code)
        ok, problems = routable(provider, "", files)
        superseded = provider.concurrency_problems(files)
        r = read(proj, provider, now)
    except ProviderError as e:
        return Snapshot(proj.name, s.provider, s.order, "file", "", False, s.declared, (), dict(s.targets),
                        gate=s.gate, moves=moves(proj.name), error=str(e), default_branch=proj.default_branch)
    found = will_rescue(policy.stuck(r.pipelines, s.targets, r.health, r.live.get("target", ""), now,
                                     s.stall_minutes * 60), r.pipelines)
    plumbing = provider.plumbing()
    tip, tip_ci, tip_error = tip_of(proj.root, proj.default_branch, provider)
    return Snapshot(proj.name, s.provider, r.order, r.order_source, r.live.get("target", ""), ok, s.declared,
                    tuple(problems), dict(s.targets), r.health, tuple(r.runners), tuple(r.pipelines), tuple(found),
                    s.gate, moves(proj.name), error=r.note,
                    views={p.id: view_mod.build(p, s, plumbing) for p in r.pipelines if p.jobs is not None},
                    fields=write_mod.to_fields(s), superseded=tuple(superseded), default_branch=proj.default_branch,
                    tip=tip, tip_ci=tip_ci, tip_error=tip_error)


def tip_of(root: Path, branch: str, provider: Provider) -> tuple[str, str, str]:
    """(the default branch's newest commit, its tests as a release reads them: passed, failed, running or none, why
    either could not be read): the commit's own checks, whichever branch they ran on, judged by the one verdict
    (deploy/releases.py `ci`), so a commit the lane tested on its candidate branch reads passed with no run on main. A
    commit with none is read as the lane reads it (merge/lane.py `untested_reading`): `none` when the landing starts
    them, else the reason the one rule gives (DOCS_ONLY, NO_CI), so no sentence promises a start that never comes."""
    from ..deploy import releases
    from ..gh import GhError
    from ..merge import lane as lane_mod
    from ..merge.github import GitHubForge
    from ..merge.forge import ForgeError
    from ..merge.model import BaseCi
    from ..merge.settings import policy as policy_of
    from . import fulltests

    try:
        forge = GitHubForge(root)
        sha = forge.pushed(branch) or ""
        if not sha:
            return "", "", f"the forge has no branch {branch}"
        policy = policy_of(config_mod.load_committed(root))
        said = releases.ci(root, sha, policy)
        if said != "none":
            return sha, said, ""
        base = BaseCi(False, untested=sha, untested_files=forge.commit_files(sha))
        ruled = lane_mod.untested_reading(base, policy, lambda: fulltests.runs_here(provider, forge, branch)[0])
        return sha, "none" if ruled is None else ruled.why, ""
    except (ForgeError, GhError, ProviderError, config_mod.ConfigError, OSError) as e:
        return "", "", str(e)


# (the sentence, its mark's key: sfactory/status.py, the mark's word when the key's own would mislead) for the default
# branch's newest commit, by its tests; a commit with no tests and no start, by the one rule's reason (checks.DOCS_ONLY,
# checks.NO_CI)
TIP_WORDS = {"passed": ("passed its tests.", "passed", None), "failed": ("failed its tests.", "failed", None),
             "running": ("is being tested.", "running", None),
             "none": ("has no tests yet: the landing starts them.", "unknown", None),
             DOCS_ONLY: ("has no tests, and needs none: it changes only paths CI skips.", "skipped", "No tests needed"),
             NO_CI: ("has no tests: no CI runs here, so nothing starts them.", "unknown", None)}


def tip_words(snap: Snapshot) -> tuple[str, str, str | None]:
    """The one sentence for the default branch's newest commit and its tests, its mark's key and the mark's word (None:
    the key's own), which the finding, `factory ci status` and the API's `ci` read all take from here; the mark comes
    after the sentence, so the state is never told by colour alone."""
    branch = snap.default_branch or "the default branch"
    if snap.tip_ci in TIP_WORDS and snap.tip:
        said, mark, word = TIP_WORDS[snap.tip_ci]
        return f"{branch}'s newest commit ({snap.tip[:7]}) {said}", mark, word
    return f"{branch}'s newest commit's tests could not be read: {snap.tip_error or 'not read'}.", "unknown", None


def will_rescue(found: list, pipelines: list[Pipeline]) -> list:
    """The stuck jobs, each marked rescued only when CI control's next tick will re-run its pipeline (the newest of
    its workflow on its branch, below the attempt cap): what the Desk, `factory ci status` and a lander read."""
    chosen = {p.id for p in policy.rescues(found, pipelines)}
    return [replace(x, rescue=x.pipeline.id in chosen) for x in found]


HELD = "jobs"  # the memory's key for the finished runs' jobs a usual is read from (held_jobs)


def pipeline(root: Path, pipeline_id: str, provider: Provider | None = None,
             now: float | None = None) -> tuple[CiSettings, view_mod.View | None]:
    """One pipeline's meaning (view.py), with its usual times from the earlier passing runs of the same workflow on any
    branch (the full tests run where a flow starts them, not on the default branch) the record's window holds
    (engine.toml `retention_days`): those held, and one round more (`Round`), so a view never waits on a cold memory
    and each one reads further; None when the CI system has no such pipeline."""
    proj = project(root)
    provider = provider or for_project(proj.root, proj.settings)
    found = provider.pipeline(pipeline_id)
    if found is None:
        return proj.settings, None
    until = found.created if found.created is not None else (time.time() if now is None else now)
    since = until - install.shared().retention_days * fmt.DAY

    def older(got: list[Pipeline]) -> bool:  # listed newest first: a page reaching past the window is the last
        return any(p.created is not None and p.created < since for p in got)
    earlier = [p for p in provider.pipelines_where(enough=older)
               if p.workflow == found.workflow and p.state is State.PASSED and p.id != found.id
               and p.created is not None and since <= p.created < until]
    history = [p for p in held_jobs(proj.name, provider, earlier, since) if p.jobs is not None]
    return proj.settings, view_mod.build(_with_jobs(provider, found), proj.settings, provider.plumbing(), history)


@dataclass
class Round:
    """What one read may still ask the CI system about finished runs it does not hold, counted in calls: one round of
    calls at once (`[at_once] remote`, the most calls the forge takes at once), asked side by side. A run's jobs cost
    one call; its earlier attempts cost what its provider says they ask (`Provider.attempts_calls`), each run's in
    turn, so a read waits about as long as the longest run's calls one after another, however many runs the window
    holds, and a caller (a face, the Desk's stop) never waits on a cold memory. The runs past it are left for the next
    read, which goes on from them, since what each read asks is held as it comes. `held_jobs` and `held_attempts` draw
    on the same round, so one read asks at most one round of calls over both; a run that alone costs more than a whole
    round is read by a round of its own (`take`), so it is never left out for good."""
    left: int
    fresh: bool = True  # nothing taken from it yet

    @classmethod
    def one(cls) -> Round:
        return cls(atonce.machine().remote)

    def take(self, costs: list[int]) -> int:
        """How many of the runs, in their order, this round asks, each `costs` calls: up to the first that does not
        fit in what is left; a fresh round takes its first whatever it costs."""
        got = 0
        for cost in costs:
            if cost > self.left and not (self.fresh and got == 0):
                break
            self.left, got = max(self.left - cost, 0), got + 1
        self.fresh = self.fresh and got == 0
        return got


def _hold(name: str, section: str, runs: list[Pipeline], since: float, round_: Round | None,
          load: Callable[[dict, Pipeline], Any], ask: Callable[[Pipeline], Any],
          store: Callable[[Pipeline, Any], dict], cost: Callable[[Pipeline], int] = lambda p: 1) -> list[Any]:
    """Each of `runs` (finished, newest first) with what the memory's `section` holds of it (`load`), else what `ask`
    asks the CI system, for as many as `round_` leaves (a fresh round when None), each charged the calls `ask` makes
    for it (`cost`), the newest first; None for a run past it. Each answer is held as it comes (`store`, keyed by the run and its attempt), so a read cut short keeps what it
    read and the next one goes on from there; an entry older than `since` (the record's window) is dropped."""
    held = read_memory(name).get(section, {})
    held = held if isinstance(held, dict) else {}
    found = [load(held, p) for p in runs]
    missing = [i for i, got in enumerate(found) if got is None]
    asked = missing[:(round_ or Round.one()).take([cost(runs[i]) for i in missing])]

    def one(i: int) -> Any:
        p = runs[i]
        got = ask(p)
        entry = {f"{p.id}/{p.attempt}": store(p, got)}

        def keep(m: dict) -> dict:
            was = m.get(section) if isinstance(m.get(section), dict) else {}
            return {**m, section: {k: v for k, v in {**was, **entry}.items()
                                   if isinstance(v, dict) and (v.get("at") or 0) >= since}}
        update_memory(name, keep)
        return got

    for i, got in zip(asked, atonce.run(one, asked, atonce.machine().remote)):
        found[i] = got
    return found


def _held_entry(held: dict, p: Pipeline) -> object:
    """What the memory holds for the run `p`: its entry by run and attempt; for a run on its first attempt, an entry an
    earlier engine held by the run alone (its jobs are that attempt's, and a finished run's never change). A run on a
    later attempt held by the run alone is asked again: which attempt was held cannot be known."""
    kept = held.get(f"{p.id}/{p.attempt}")
    return held.get(p.id) if kept is None and p.attempt <= 1 else kept


def held_jobs(name: str, provider: Provider, runs: list[Pipeline], since: float,
              round_: Round | None = None) -> list[Pipeline]:
    """`runs` (finished, newest first), each with its jobs; `jobs` None for a run this read did not reach (`Round`).
    A finished run's jobs never change, so each run's are asked of the CI system once and held in the memory, keyed by
    the run and its attempt (a re-run keeps its run's id, and its jobs are its last attempt's), until the run is older
    than `since` (the record's window): a view costs calls only for the runs it has not seen, at most one round of
    them. What is held is what a usual reads of a job: its name, state and times."""
    got = _hold(name, HELD, runs, since, round_, lambda held, p: _jobs_of(_held_entry(held, p)),
                lambda p: tuple(provider.jobs(p)),
                lambda p, jobs: {"at": p.created, "jobs": [[j.name, j.state.value, j.created, j.started, j.finished]
                                                           for j in jobs]})
    return [replace(p, jobs=jobs) for p, jobs in zip(runs, got)]


def _jobs_of(kept: object) -> tuple[Job, ...] | None:
    """A held run's jobs; None when it isn't held, or what is held can't be read (it is asked again)."""
    if not isinstance(kept, dict) or not isinstance(kept.get("jobs"), list):
        return None
    try:
        return tuple(Job("", str(n), State(st), c, s, f) for n, st, c, s, f in kept["jobs"])
    except (TypeError, ValueError):
        return None


ATTEMPTS = "attempts"  # the memory's key for the finished runs' earlier attempts the week's re-runs read


def held_attempts(name: str, provider: Provider, runs: list[Pipeline], since: float,
                  named: Callable[[str], tuple[tuple[str, str], ...]] = lambda log: (),
                  round_: Round | None = None) -> list[tuple[Pipeline, tuple[Attempt, ...] | None]]:
    """`runs` (finished, each on its second attempt or more, newest first), each with its earlier attempts; None for a
    run this read did not reach (`Round`). Finished attempts never change, so each run's are asked of the CI system
    once and held in the memory as they come, keyed by the run and its attempt, until the run is older than `since`
    (the record's window), as held_jobs holds its jobs. A log is read once, as it comes: what is held is the (job,
    test) pairs `named` finds in it, never the log itself, so the memory stays small."""
    got = _hold(name, ATTEMPTS, runs, since, round_, lambda held, p: _attempts_of(held.get(f"{p.id}/{p.attempt}")),
                lambda p: tuple(replace(a, log="", tests=named(a.log)) for a in provider.attempts(p)),
                lambda p, attempts: {"at": p.created, "attempts": [[a.number, a.conclusion, list(a.failed), a.minutes,
                                                                    [list(t) for t in a.tests]] for a in attempts]},
                provider.attempts_calls)
    return list(zip(runs, got))


def _attempts_of(kept: object) -> tuple[Attempt, ...] | None:
    """A held run's earlier attempts; None when they aren't held, or what is held can't be read (asked again)."""
    if not isinstance(kept, dict) or not isinstance(kept.get("attempts"), list):
        return None
    try:
        return tuple(Attempt(int(n), str(c), tuple(str(x) for x in f), float(m),
                             tests=tuple((str(j), str(t)) for j, t in _listed(tests)))
                     for n, c, f, m, tests in kept["attempts"])
    except (TypeError, ValueError):
        return None  # held in another shape (an earlier one kept the log itself): asked again


def _listed(value: object) -> list:
    if not isinstance(value, list):
        raise TypeError("not a list")
    return value


# What every refusal over branch waits says after the runs, a line each: the person's act that ends the block
END_WAITS = "Stop each from its run's page (Stop), or let CI run on its branch, then try again."


def branch_waits(name: str) -> list[str]:
    """The open runs of the project that wait for a CI run's end on a branch the factory's triggers never start (a
    test step recorded before the full tests started through the CI port matched its pull request's branch): a
    rewrite of the test workflows' triggers could leave each waiting for a run nobody starts. Each as "<run> (<what
    it acts on>): <what it waits for>", or "<run>: <what it waits for>" when it acts on nothing, from the run log this
    machine keeps (the engine's, where flows run)."""
    out = []
    for run in runlog.find(name, open_only=True):
        wait = runlog.waiting(run)
        branch = str(wait.match.get("branch", "")) if wait is not None else ""
        if wait is not None and branch and not branch.startswith(LANE_HEADS) and set(wait.events) & set(CI_BRANCH):
            out.append(f"{run.id}" + (f" ({run.about})" if run.about else "") + f": {wait.words}")
    return out


def _triggers(provider: Provider, files: dict[str, str], default_branch: str, project: str) -> dict[str, str]:
    """The test workflows a `[ci]` change rewrites (`Provider.trigger_files`), for the change and its preview alike.
    CiSettingsError when one cannot be rewritten, or when it rewrites any while `branch_waits` names a run."""
    try:
        rewritten = provider.trigger_files(files, default_branch)
    except TriggerError as e:
        raise CiSettingsError(f"the test workflows' triggers cannot be written: {e}") from None
    if rewritten and (waiting := branch_waits(project)):
        runs = "".join(f"\n- {w}" for w in waiting)
        raise CiSettingsError("the test workflows' triggers cannot change yet: these runs wait for CI on a branch, "
                              f"which the new triggers would never start:{runs}\n{END_WAITS}")
    return rewritten



# ---- changes -------------------------------------------------------------------------------------------------------

def tick(root: Path, provider: Provider | None = None, now: float | None = None, who: str = "control") -> list[str]:
    """Keep the project's CI where its order says; what it did, in words ([] when nothing changed)."""
    now = time.time() if now is None else now
    proj = project(root)
    provider = provider or for_project(proj.root, proj.settings)
    s = proj.settings
    r = read(proj, provider, now)
    report = [r.note] if r.note else []
    memory = read_memory(proj.name)
    down: dict[str, float] = {k: float(v) for k, v in memory.get("down_since", {}).items() if isinstance(v, (int, float))}
    for name, h in r.health.items():
        if h.ok:
            down.pop(name, None)
        else:
            down.setdefault(name, now)
    current = r.live.get("target", "")
    decision = policy.choose(r.order, r.health, current, down.get(current), now, s.fail_over_minutes * 60)
    target = s.targets[decision.target]
    if decision.moved or not provider.routes_to(r.live, target):
        provider.route(target)
        entry = {"at": _now_iso(now), "who": who, "from": current, "to": target.name, "why": decision.why}
        record_move(proj.name, entry)
        report.append(f"CI now runs on {target.name} (was {current or 'not set'}): {decision.why}")
        current = target.name
    update_memory(proj.name, lambda m: {**m, "down_since": down, "checked_at": now, "target": current, "held": r.held,
                                        "seen": r.seen})
    ok, _ = routable(provider, config_mod.revision(proj.root, proj.default_branch).code)
    if not ok:
        return report  # its jobs don't follow the router: a re-run would land where it already waits
    found = policy.stuck(r.pipelines, s.targets, r.health, current, now, s.stall_minutes * 60)
    for p in policy.rescues(found, r.pipelines):
        try:
            provider.rerun(p)
            report.append(f"re-ran {p.workflow} on {p.branch} ({p.id}): it goes to {current}")
            record_move(proj.name, {"at": _now_iso(now), "who": who, "rerun": p.id, "workflow": p.workflow,
                                    "branch": p.branch, "to": current})
        except ProviderError as e:  # someone re-ran it first, or GitHub was slow: said, the next tick tries again
            report.append(f"could not re-run {p.workflow} on {p.branch} ({p.id}): {e}")
    return report


def live_order(root: Path) -> str:
    """The live order as the CI system keeps it ("" for none: the file's order is in force)."""
    proj = project(root)
    return for_project(proj.root, proj.settings).live().get("order", "")


def use(root: Path, order: list[str] | None, who: str, provider: Provider | None = None,
        now: float | None = None) -> list[str]:
    """Set the live order (None: back to the project's file), then tick at once so it takes effect now."""
    now = time.time() if now is None else now
    proj = project(root)
    provider = provider or for_project(proj.root, proj.settings)
    checked = proj.settings.check_order(order) if order is not None else None
    before = provider.live().get("order", "")
    provider.set_order(checked)
    if read_memory(proj.name).get("held"):  # a person set the order: a target held as refused is tried now
        update_memory(proj.name, lambda m: {**m, "held": {}})
    after = ",".join(checked) if checked else ""
    if before != after:
        record_move(proj.name, {"at": _now_iso(now), "who": who, "order": after or "file",
                                "was": before or "file"})
    said = (f"order: {' → '.join(checked)}" if checked else
            f"order: back to .factory.toml ({' → '.join(proj.settings.order)})")
    return [said, *tick(root, provider, now, who)]


def _median(usual: fmt.Spread | None) -> float | None:
    return usual.median if usual is not None else None


def check_summary(c: view_mod.Check, now: float) -> dict:
    return {"name": c.name, "proves": c.proves, "state": c.state.value, "took": c.took(now), "usual": _median(c.usual),
            "variants": [{"label": v.label, "state": v.job.state.value, "runner": v.job.runner,
                          "labels": list(v.job.labels), "waited": v.job.waited(now), "took": v.job.took(now),
                          "refused": v.job.refused} for v in c.variants]}


def view_summary(v: view_mod.View, gate: str, now: float) -> dict:
    """One pipeline's meaning as plain data (`factory ci pipeline --json`)."""
    p = v.pipeline
    return {"id": p.id, "workflow": p.workflow, "state": p.state.value, "branch": p.branch, "commit": p.commit,
            "verdict": view_mod.verdict(v, gate, now), "took": p.took(), "usual": _median(v.usual), "url": p.url,
            "stages": [{"name": st.name, "gate": st.gate, "state": st.state.value,
                        "checks": [check_summary(c, now) for c in st.checks]} for st in v.stages],
            "suites": [{"name": r.name, "shards": r.shards, "slowest": r.slowest, "budget": r.budget, "ceiling": r.ceiling,
                        "proof": r.proof.value if r.proof else None, "says": r.says, "finding": r.finding}
                       for r in v.suites],
            "skipped": [c.name for c in v.skipped], "plumbing": [j.name for j in v.plumbing]}


def summary(snap: Snapshot, now: float) -> dict:
    """The snapshot as plain data (`factory ci status --json`, and the Desk's tests)."""
    def check(c):
        return check_summary(c, now)

    return {
        "project": snap.project, "provider": snap.provider, "order": list(snap.order), "order_source": snap.order_source,
        "current": snap.current, "routable": snap.routable, "steered": snap.steered, "problems": list(snap.problems),
        "superseded": list(snap.superseded), "gate": snap.gate, "error": snap.error,
        "default_branch": snap.default_branch,
        "tip": snap.tip, "tip_ci": snap.tip_ci, "tip_words": tip_words(snap)[0],
        "health": {k: {"ok": h.ok, "why": h.why, "online": h.online, "busy": h.busy} for k, h in snap.health.items()},
        "runners": [{"name": r.name, "online": r.online, "busy": r.busy, "labels": list(r.labels)} for r in snap.runners],
        "pipelines": [{"id": p.id, "workflow": p.workflow, "state": p.state.value, "branch": p.branch,
                       "commit": p.commit[:12], "event": p.event, "title": p.title, "url": p.url, "took": p.took(),
                       "stages": [{"name": st.name, "gate": st.gate, "state": st.state.value,
                                   "checks": [check(c) for c in st.checks]} for st in snap.views[p.id].stages]
                       if p.id in snap.views else None} for p in snap.pipelines],
        "stuck": [{"pipeline": s.pipeline.id, "commit": s.pipeline.commit, "workflow": s.pipeline.workflow,
                   "job": s.job.name, "refused": s.job.refused, "why": s.why, "fix": s.fix, "rescue": s.rescue}
                  for s in snap.stuck],
        "moves": list(snap.moves),
    }


# ---- changing the project's [ci]: reviewed, then one PR ------------------------------------------------------------

def _committed_toml(proj: Project) -> str:
    return config_mod.text_at(proj.root, config_mod.revision(proj.root, proj.default_branch).code) or ""  # [ci] is the code's


# The confirm page's row for each test workflow whose triggers a [ci] change rewrites, by its file
TRIGGER_ROW = "What starts the full tests in {}"


@dataclass(frozen=True)
class Preview:
    """What a `[ci]` change would do: its (what, before, after) rows, and the names the full tests' runs carry when its
    PR rewrites their workflows so they start on no pull request (`off_pull_requests`; () when they still start there
    or nothing is rewritten)."""
    rows: list[tuple[str, str, str]]
    off_pull_requests: tuple[str, ...] = ()


def settings_preview(root: Path, fields: dict[str, str]) -> Preview:
    """What the form would change in the project's [ci], as its default branch has it: (what, before, after) rows,
    validated by the reader every run uses, then a row for each test workflow whose triggers the PR rewrites, with
    what starts the full tests in it before and after (`Provider.trigger_words`). CiSettingsError with the reason when
    the form can't be written, or the triggers can't be rewritten now (`_triggers`, the same refusal the change
    makes)."""
    from . import write

    proj = project(root)
    _, after, changed = write.apply(_committed_toml(proj), proj.name, fields)
    provider = for_project(root, after)
    files = provider.ci_files(config_mod.revision(proj.root, proj.default_branch).code)  # as `_committed_toml` reads
    rewritten = _triggers(provider, files, proj.default_branch, proj.name)
    rows = changed + [(TRIGGER_ROW.format(path), provider.trigger_words(files[path]), provider.trigger_words(text))
                      for path, text in rewritten.items()]
    off = () if not rewritten or after.pull_requests else tuple(name for name, _ in provider.full_tests(files))
    return Preview(rows, off)


def settings_change(cfg: config_mod.Config, name: str, fields: dict[str, str]) -> Callable[[Path], tuple[list[str], str, str]]:
    """The `ci` kind of a settings change (sfactory/settingskinds.py): the form's change to [ci], applied to the tree
    off the default branch: `.factory.toml`, the router workflow when the settings change what it falls back to, and
    the test workflows' triggers wherever they differ from the factory's (the provider's files, rendered from the new
    settings). Runs read the default branch, so it applies once merged. A form that changes no value still opens a
    PR when the triggers differ: that PR rewrites only them, the fix `factory ci check` names, from every face.
    CiSettingsError when the form can't be written, changes nothing at all, or would rewrite triggers it cannot or
    while a run waits for CI on a branch (`_triggers`)."""
    from . import write

    if name:
        raise CiSettingsError(f"a change to [ci] takes no name (given {name!r})")

    def change(tree: Path) -> tuple[list[str], str, str]:
        path = tree / config_mod.CONFIG_NAME
        text, after, changed = write.apply(path.read_text() if path.is_file() else "", cfg.project, fields)
        provider = for_project(tree, after)
        rewritten = _triggers(provider, provider.ci_files(None), cfg.default_branch, cfg.project)
        if not changed and not rewritten:
            raise CiSettingsError("nothing to change: the form matches the project's [ci], and the test workflows' "
                                  "triggers are the factory's")
        touched = [config_mod.CONFIG_NAME] if changed else []
        if changed:
            path.write_text(text)
        for rel, body in provider.router_files().items():
            target = tree / rel
            if target.is_file() and target.read_text() != body:  # only a project that uses the router
                target.write_text(body)
                touched.append(rel)
        for rel, body in rewritten.items():
            (tree / rel).write_text(body)
            touched.append(rel)
        lines = "\n".join(f"- **{what}:** {before} → {after_}" for what, before, after_ in changed)
        title = (f"ci: {changed[0][0][0].lower()}{changed[0][0][1:]}" if len(changed) == 1
                 else f"ci: {len(changed)} changes to [ci]" if changed else "ci: the test workflows' triggers")
        rewrote = ", ".join(f"`{rel}`" for rel in touched if rel != config_mod.CONFIG_NAME)
        body = ((f"Changes `[ci]` in `.factory.toml` from the Solo Desk:\n\n{lines}\n\n" if changed else
                 "Rewrites the test workflows' triggers to the factory's, from the Solo Desk: the full tests start only "
                 "where the factory starts them.\n\n")
                + (f"Rewritten to match (`factory ci init`): {rewrote}.\n\n" if rewrote else "")
                + "Runs read the default branch, so this applies once it merges.")
        return touched, title, body

    return change
