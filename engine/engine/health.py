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
from typing import TYPE_CHECKING, Any

from engine import ops

if TYPE_CHECKING:
    from engine.desk.pages import Live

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


def document(v: Vitals) -> dict[str, Any]:
    """`GET /api/v1/health`: what every product's health check answers, so the generic probe reads it as is."""
    return {"status": STATUS[v.key], "says": v.why, "services": v.parts, "runs": v.runs_why}
