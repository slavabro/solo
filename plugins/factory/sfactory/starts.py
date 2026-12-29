"""The one place a run begins. Every run executes in the engine (docs/factory-sdlc.md, "Where a run executes: the
engine"): every starter (the engine's `flow_start`, and the faces that preview one) asks `check` and begins through
`begin`, so no starter has its own idea of it."""

from __future__ import annotations

from typing import Any

from . import runlog, sdlc, targets

GONE = sdlc.RUNS_IN_GONE  # why a flow, a block or a start that names one is refused (sdlc owns it: it refuses them)


class StartRefused(ValueError):
    """A run that may not start, in words: what is wrong and what to run instead."""


def check(project: sdlc.Project, process_id: str, target: str, subject: str,
          kinds: tuple[str, ...] = targets.BY_HAND) -> str:
    """Every check a start passes, in the order a person meets them: the flow exists, the flow takes the subject, the
    project has what its blocks need. "" when the run may start; else the reason."""
    process = project.processes.get(process_id)
    if process is None:
        return f"no flow `{process_id}`"
    try:
        targets.check(project.cfg, process, process_id, target, subject, kinds)
    except targets.TargetError as e:
        return str(e)
    if unmet := sdlc.unmet_needs(project, process_id):
        return f"{process_id} cannot start here: " + "; ".join(unmet)
    broken = [*(p for _, p in sdlc.landing_problems(project, process_id)),
              *sdlc.step_input_problems(sdlc.process_steps(project, process_id, process)["steps"], project)]
    if broken:
        return f"{process_id} cannot start here ({project.paths[process_id]}): " + "; ".join(broken)
    return ""


def begin(project: sdlc.Project, process_id: str, *, target: str = targets.PROJECT.key,
          subject: str = "", kinds: tuple[str, ...] = targets.BY_HAND, **fields: Any) -> runlog.Run:
    """Check, then insert the run: the only way a run starts. `fields` are `runlog.start`'s (who, person, session,
    billing, data, trigger, workflow, ...). Raises StartRefused, or runlog.Busy when the subject has an open run."""
    if said := check(project, process_id, target, subject, kinds):
        raise StartRefused(said)
    return runlog.start(project.cfg.project, fields.pop("root", ""), process_id, target=target, subject=subject,
                        parallel=bool(project.processes[process_id].get("parallel")), **fields)
