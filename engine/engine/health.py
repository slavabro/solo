"""The engine's own health, in one place (docs/designs/engine.md §6): whether the engine is up, in the three facts that
make it so, each read from what the engine already knows.

- `temporal`: the engine's Temporal server answers.
- `build`: the build this machine runs is the one the server routes new runs to.
- `worker`: a worker of that build is polling.
- `runs`: every open run can move (ops.stuck_runs, from Temporal's visibility): a workflow task that keeps failing, or a
  run pinned to a build no worker polls, is `degraded`, named by run and cause in `runs_why`. It is shown on every face
  and never decides the engine's `key`, which a deploy's soak reads: a stuck run never holds the rollout that fixes it.

Before the Desk's first read of it comes back, it is being read: unknown, never degraded.

Three faces take it from here, so none computes it twice: the Desk's header ("Engine running / degraded / stopped", via
`pages.health`), `GET /api/v1/health` (below), and the factory's own product page. The answer is shaped as every
product's health check is read (sfactory/deploy/health.py: a status and the state of each service), so the factory's
`[deploy]` declares it like any product declares its own, the Production page shows it, a rollout of the engine stays
unfinished until it holds for the environment's soak, and a change to it is sent as an event for flows that listen.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from temporalio.client import Client

from engine import ops
from engine.readings import Reading
from engine.settings import EngineSettings

@dataclass(frozen=True)
class Live:
    """What the engine's Temporal said for one read, or why it could not be read: the one value every face's health
    is made from (`read`)."""

    snap: ops.EngineSnapshot | None
    error: str = ""  # why there is no snapshot
    reachable: bool = True  # False: the server did not answer at all
    reading: bool = False  # True: its first read is under way, so nothing is known yet: neither up nor down
    # build → when its worker last polled; None when that read failed (pollers_error says why)
    pollers: dict[str, datetime] | None = field(default_factory=dict)
    pollers_error: str = ""
    # the open runs that cannot move (ops.stuck_runs, from Temporal's visibility); stuck_error: why that read failed
    stuck: list[ops.Stuck] = field(default_factory=list)
    stuck_error: str = ""
    read: Reading[Any] | None = field(default=None, compare=False)  # the kept read it came from: its age on the page


def _short(e: BaseException) -> str:
    return (str(e) or type(e).__name__)[:200]


async def read(client: Client, settings: EngineSettings, snap: ops.EngineSnapshot | None = None) -> Live:
    """The engine's health reads, made once for every face (the Desk's kept read, `factory engine status`, the API's
    `stuck-runs`): the snapshot (unless the caller has it), then each secondary read; one that fails is said ("unknown"
    with its reason), never "none"."""
    if snap is None:
        try:
            snap = await ops.snapshot(client, settings)
        except Exception as e:  # noqa: BLE001 — the faces say why there are no schedules
            return Live(None, _short(e))
    try:
        pollers: dict[str, Any] | None = await ops.pollers(client)
        pollers_error = ""
    except Exception as e:  # noqa: BLE001
        pollers, pollers_error = None, _short(e)
    try:  # the open runs that cannot move: a failed read is "unknown" on every face, never "none"
        stuck, stuck_error = await ops.stuck_runs(client, settings), ""
    except Exception as e:  # noqa: BLE001
        stuck, stuck_error = [], _short(e)
    return Live(snap, pollers=pollers, pollers_error=pollers_error, stuck=stuck, stuck_error=stuck_error)


# what stuck_view answers, each key with its sentence (the API's `stuck-runs` read's answer)
STUCK_KEYS: tuple[tuple[str, str], ...] = (
    ("runs", "each stuck run, its flow and why"),
    ("error", "why they could not be read (unknown, never none; \"\": they were)"),
    ("says", "the engine's health, in one sentence about them"))


def stuck_view(live: Live) -> dict[str, Any]:
    """The open runs that cannot move, as the API's `stuck-runs` read gives them: each run and why, the read's error
    ("" when it was read), and the health's sentence for them."""
    return {"runs": [{"workflow": s.workflow, "run": s.run, "flow": s.flow, "why": s.why} for s in live.stuck],
            "error": live.stuck_error, "says": vitals(live).runs_why}


STATUS = {"running": "healthy", "degraded": "degraded", "stopped": "down", "unknown": "unknown",
          "reading": "unknown"}  # the vitals' word → the probe's


@dataclass(frozen=True)
class Vitals:
    key: str  # running | degraded | stopped | reading (its first read is under way)
    word: str  # "Engine running"
    why: str  # in words, when it is not running
    parts: dict[str, str] = field(default_factory=dict)  # temporal | build | worker | runs → healthy | degraded | down | unknown
    runs_why: str = ""  # with `runs` degraded or unknown: how many runs cannot move, the first and why


READING = Vitals("reading", "Engine being read", "",
                 {"temporal": "unknown", "build": "unknown", "worker": "unknown", "runs": "unknown"})


def vitals(live: Live) -> Vitals:
    """The whole engine: running, degraded or stopped, with the reason in words and each fact's state; while its
    first read is under way, being read: nothing is known yet, so it is never called degraded."""
    snap = live.snap
    if live.reading:
        return READING
    if not live.reachable:
        return Vitals("stopped", "Engine stopped", f"its Temporal server is not answering ({live.error})",
                      {"temporal": "down", "build": "unknown", "worker": "unknown", "runs": "unknown"})
    parts = {"temporal": "healthy", "build": "unknown", "worker": "unknown", "runs": "unknown"}
    if snap is None:
        return Vitals("degraded", "Engine degraded", f"the engine's state could not be read ({live.error})", parts)
    build = snap.current_build
    if build is None:
        parts["build"] = "down"
        return Vitals("degraded", "Engine degraded",
                      f"no build is deployed on {ops.here(snap.settings).label} (factory engine install)", parts)
    view = next((b for b in snap.builds if b.build_id == build), None)
    if view is None or view.server is None or not view.server.current:
        parts["build"] = "degraded"
        return Vitals("degraded", "Engine degraded", f"build {build} is not the server's current build", parts)
    parts["build"] = "healthy"
    if live.pollers is None:
        return Vitals("degraded", "Engine degraded",
                      f"whether a worker is polling could not be read ({live.pollers_error})", parts)
    if build not in live.pollers:
        parts["worker"] = "down"
        return Vitals("degraded", "Engine degraded", f"no worker of build {build} is polling (factory engine start)", parts)
    parts["worker"] = "healthy"
    parts["runs"], runs_why = runs_part(live)
    return Vitals("running", "Engine running", "", parts, runs_why)


def runs_part(live: Live) -> tuple[str, str]:
    """(the `runs` part, its sentence): unknown when the read failed, degraded naming the count and the first run that
    cannot move, healthy otherwise."""
    if live.stuck_error:
        return "unknown", f"whether open runs can move could not be read ({live.stuck_error})"
    if not live.stuck:
        return "healthy", ""
    first = live.stuck[0]
    name = f"{first.run} ({first.flow})" if first.run else f"workflow {first.workflow} (no run recorded)"
    many = len(live.stuck) > 1
    return "degraded", (f"{len(live.stuck)} run{'s' if many else ''} cannot move: {name}: {first.why}"
                        + ("; see the engine page" if many else ""))


RUNS = "runs"  # the part `runs_part` makes: the one part a deploy's probe never reads (said beside `services`)


def document(v: Vitals) -> dict[str, Any]:
    """`GET /api/v1/health`: what every product's health check answers, so the generic probe reads it as is. The probe
    counts every entry of `services` (sfactory/deploy/health.py): every part `vitals` makes is one, so a part added
    later gates a deploy by default, but the `runs` part, said beside them as its own state and sentence: a run that
    cannot move, or a read of them that failed, never holds the deploy that would fix it."""
    return {"status": STATUS[v.key], "says": v.why, "services": {k: s for k, s in v.parts.items() if k != RUNS},
            RUNS: {"state": v.parts.get(RUNS, "unknown"), "says": v.runs_why}}
