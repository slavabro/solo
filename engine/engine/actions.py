"""The service for the catalog's actions (plugins/factory/sdlc/catalog.toml [actions.*]) on any target: the project, a
task, an environment (sfactory/targets.py). The Desk's pages (the backlog, production), `factory engine act|task …`
and the API's `act` all go through here. Functions return dataclasses and print nothing; a refusal is an
`ops.OpError`, or a Plan's `refused`, in words.

Every change is a flow run (CLAUDE.md rule 9): `plan` checks an action against the catalog, the subject, the
project's bindings (.factory/actions.toml, by the target's filter value) and the port its `needs` names, and says what
would run; `act` starts that flow on the subject, one run per (project, target, subject) at a time. The spend switch
holds agent steps, not runs: a plan says when its agent steps would wait for it.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from dataclasses import dataclass, field

from temporalio.client import Client
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

from engine import attachments, ops
from engine.activities import flows as flow_acts
from engine.factory import bindings as factory_bindings
from engine.factory import delivery as factory_delivery
from engine.factory import config as factory_config
from engine.factory import flow as factory_flow
from engine.factory import flowsteps as factory_flowsteps
from engine.factory import flowlib as factory_flowlib
from engine.factory import locks as factory_locks
from engine.factory import org as factory_org
from engine.factory import runlog as factory_runlog
from engine.factory import sdlc as factory_sdlc
from engine.factory import starts as factory_starts
from engine.factory import targets as factory_targets
from engine.models import FlowInput, FlowRef, Image
from engine.settings import EngineSettings

Who = ops.Who
ACTIONS_LOG = "act"
# the answers by which Temporal's frontend says it did not take a start (it checked the request and refused it): only
# then do its staged images belong to no one. Any other failure leaves the start's outcome unknown
NOT_STARTED = frozenset({RPCStatusCode.ALREADY_EXISTS, RPCStatusCode.INVALID_ARGUMENT, RPCStatusCode.NOT_FOUND,
                         RPCStatusCode.PERMISSION_DENIED, RPCStatusCode.UNAUTHENTICATED,
                         RPCStatusCode.FAILED_PRECONDITION, RPCStatusCode.RESOURCE_EXHAUSTED})


@dataclass(frozen=True)
class Input:
    name: str
    label: str
    type: str  # text, long, choice, flag, images (sdlc.ACTION_INPUT_TYPES)
    required: bool
    help: str
    options: tuple[tuple[str, str], ...] = ()  # (value, label) for a choice
    value: str = ""  # what it holds now (the subject's own, for a change)


@dataclass(frozen=True)
class Plan:
    """What an action would do, before anything runs: shown as its preview, and refused with why when it can't."""
    project: str
    action: str
    action_name: str
    does: str
    target: str  # what it acts on: project, task, environment
    target_label: str  # "a task"
    subject: str  # which one ("" for the project)
    subject_title: str  # how a page names it: a task's title
    flow: str
    flow_name: str
    flow_department: str
    flow_factory: bool  # the factory's default flow, not the project's own
    steps: tuple[str, ...]  # the flow's steps, in words
    light: bool  # no step needs the code: it starts at once
    spends: bool  # it runs agents
    spend_switch: bool  # the spend switch is on: its agent steps run (off: they wait for it)
    inputs: tuple[Input, ...]
    given: dict[str, str] = field(default_factory=dict)
    refused: str = ""
    production: tuple[str, ...] = ()  # its steps that change production (factory:production-*), in words
    running: Any = None  # the open run that keeps it back (runlog.Run): a page links it rather than name its id
    running_name: str = ""  # that run's flow, by its name
    fillable: bool = False  # refused only for an input not yet given: a form still shows the box to give it in
    # bytes of base64 images (with the typed words) its start may carry, as the screen's script counts them
    # (attachments.room of engine.toml's `image_bytes`), 0 when its flow reads none; `act` checks the same measure
    image_room: int = 0
    # how many images its start may carry as references (attachments.count_room, measured on the start without the
    # words: `act` measures again with them), 0 when its flow reads none
    image_most: int = 0

    @property
    def ok(self) -> bool:
        return not self.refused

    @property
    def held_for_spend(self) -> bool:
        """It runs agents and the spend switch is off: it starts, and its agent steps wait for the switch."""
        return self.spends and not self.spend_switch


@dataclass(frozen=True)
class Acted:
    plan: Plan
    workflow_id: str
    run: str = ""  # the run it started, "" while the run log has not recorded it yet

    @property
    def destination(self) -> dict[str, str] | None:
        """What a face opens next: the run it started (the Desk its page, the CLI its id), None while it has none."""
        if not self.run:
            return None
        return {"kind": "run", "project": self.plan.project, "flow": self.plan.flow, "run": self.run}

    def as_dict(self) -> dict[str, Any]:
        """What the API returns: its fields, and where to go next (`destination`)."""
        return {"plan": self.plan, "workflow_id": self.workflow_id, "run": self.run, "destination": self.destination}


def _project(settings: EngineSettings, project_id: str) -> FlowRef:
    root, _ = ops._sdlc_repo(settings, project_id)
    return FlowRef(repo=str(root), project_id=project_id, process="")


def plan(settings: EngineSettings, project_id: str, action: str, subject: str = "", flow: str = "",
         given: dict[str, str] | None = None) -> Plan:
    """Check an action on a subject of its target (a task's id, an environment's name; none for the project) and say
    what it would run (nothing is started). `flow`: run this flow instead of the one bound to it (Run ▸), when it
    takes the subject."""
    given = {k: v for k, v in (given or {}).items() if v is not None}
    ref = _project(settings, project_id)
    with flow_acts.merged(ref) as project:
        catalog = project.catalog.actions
        if action not in catalog:
            raise ops.OpError(f"no action `{action}` (the catalog's: {', '.join(sorted(catalog))})")
        spec = catalog[action]
        target = factory_targets.BY_KEY[spec["on"]]
        cfg = project.cfg
        try:
            bound = factory_bindings.load(cfg)
        except factory_bindings.BindingsError as e:
            raise ops.OpError(str(e)) from None
        refused = ""
        found = None
        if target.data and not subject:
            refused = f"{spec['name']} acts on {target.label}: name it ({target.names})"
        elif subject and not target.data:
            refused = f"{spec['name']} acts on {target.label}, not on {subject}"
        elif subject and target.find is not None:
            try:
                found = target.find(cfg, subject)
            except factory_targets.TargetError as e:
                refused = str(e)
            else:
                refused = target.refuses(cfg, action, found) if target.refuses else ""
        # the ports it needs: its target's, the one its `needs` names, the ones its choices come from
        ports: dict[str, factory_targets.Port] = {}
        if target.port is not None:
            ports[target.port.key] = target.port
        needs = str(spec.get("needs", ""))
        needs_port = factory_targets.port_of(target, needs) if needs else None
        if needs_port is not None:
            ports[needs_port.key] = needs_port
        choices = {i["name"]: factory_targets.CHOICE_BY_OF[i["of"]] for i in spec.get("inputs", [])
                   if i["type"] == "choice"}
        ports |= {c.port.key: c.port for c in choices.values() if c.port is not None}
        opened: dict[str, factory_targets.Opened] = {}
        for key, port in ports.items():
            try:
                opened[key] = port.open(cfg, subject if port is target.port else "")
            except factory_targets.TargetError as e:
                if not refused:
                    refused = str(e)
        inputs = []
        for i in spec.get("inputs", []):
            options: tuple[tuple[str, str], ...] = ()
            choice = choices.get(i["name"])
            if choice is not None and (choice.port is None or choice.port.key in opened):
                try:
                    options = choice.options(cfg, subject)
                except factory_targets.TargetError as e:
                    refused = refused or str(e)
            inputs.append(Input(name=i["name"], label=i["label"], type=i["type"], required=bool(i.get("required")),
                                help=str(i.get("help", "")), options=options,
                                value=str(found.fields.get(i["name"], "")) if found else ""))
        value = found.value if found else (subject if target.filter_names_subjects else "")
        chosen, unbound = (flow, "") if flow else factory_bindings.resolve(bound, action, value, spec)
        process = project.processes.get(chosen)
        # images: the plan keeps what the record says of them (names, types, sizes), never their bytes, so no face
        # echoes or stores them; `act` reads the bytes from what it was given. A flow that reads none is not offered them
        bad_images = ""
        for i in [i for i in inputs if i.type == attachments.KIND]:
            why_not = factory_sdlc.images_refusal(project, chosen) if process is not None else ""
            if why_not:
                inputs.remove(i)
            if not (value_in := given.get(i.name, "")):
                continue
            if why_not:
                bad_images, given[i.name] = f"{i.label}: {why_not}", ""
                continue
            try:
                given[i.name] = attachments.summary([d.image for d in attachments.parse(value_in)])
            except ValueError as e:
                bad_images, given[i.name] = f"{i.label}: {e}", ""
        if not refused and unbound:
            refused = unbound
        elif not refused and process is None:
            refused = f"{project_id} has no flow `{chosen}`"
        elif not refused and process is not None and (taken := _takes(cfg, process, chosen, target.key, subject)):
            refused = taken
        elif not refused and process is not None and (
                said := factory_starts.check(project, chosen, "engine", target.key, subject)):
            refused = said  # the executor, the subject, what its blocks need: what the run's own start checks
        elif not refused and bad_images:
            refused = bad_images
        unknown = sorted(set(given) - {i.name for i in inputs})
        if not refused and unknown:
            refused = f"{spec['name']} doesn't take {', '.join(unknown)}"
        for i in inputs:
            value_in = given.get(i.name, "")
            if refused:
                break
            if value_in and i.type == "choice" and value_in not in {v for v, _ in i.options}:
                refused = f"{i.label}: one of {', '.join(v for v, _ in i.options) or 'nothing yet'}"
            elif value_in and i.type == "flag" and value_in != "yes":
                refused = f"{i.label}: ticked (yes) or left out"
        if not refused and needs_port is not None and needs_port.key in opened:
            port_now = opened[needs_port.key]
            if needs not in port_now.can:
                refused = f"{port_now.where} can't {needs_port.capabilities.get(needs, needs)}"
        # last, so it is the only thing wrong: a confirm page asks for it rather than saying the action can't run
        fillable = False
        if not refused and (missing := next((i for i in inputs if i.required and not given.get(i.name, "").strip()), None)):
            refused, fillable = f"{missing.label} is required", True
        light = spends = False
        steps: tuple[str, ...] = ()
        touching: tuple[str, ...] = ()
        if process is not None:
            light = not factory_flow.needs_checkout(project, chosen)
            spends = factory_flow.has_agents(project, chosen)
            entries = factory_flow.plan(project, chosen)
            steps = tuple(str(e["name"]) for e in entries)
            touching = tuple(str(e["name"]) for e in entries if e.get("face") == "production")
        running, running_name = None, ""
        parallel = bool((process or {}).get("parallel"))
        if not refused and (holder := factory_runlog.busy(project_id, chosen, target.key, subject, parallel=parallel)):
            running = holder
            running_name = str(project.processes.get(holder.process, {}).get("name", holder.process))
            refused = f"{running_name} is running on {target.display(subject) or 'the project'}; it finishes first"
        names = {d.id: d.name for d in factory_org.load().departments}  # the confirm page's department, as /flows shows it
        made = Plan(
            project=project_id, action=action, action_name=spec["name"], does=spec["does"], target=target.key,
            target_label=target.label, subject=subject, subject_title=found.title if found else "", flow=chosen,
            flow_name=str((process or {}).get("name", chosen)),
            flow_department=names.get(factory_flowlib.department(chosen, process or {}, frozenset(names)), ""),
            flow_factory=chosen in project.factory_flows, steps=steps, light=light, spends=spends,
            spend_switch=settings.unattended, inputs=tuple(inputs), given=given, refused=refused, production=touching,
            running=running, running_name=running_name, fillable=fillable)
        return made if process is None else room_of(made, ref, settings)


def start_input(p: Plan, ref: FlowRef, by: Who = "cli", person: bool = True, extra: Mapping[str, str] | None = None,
                depth: int = 0, images: Sequence[Image] = (), upload: str = "") -> FlowInput:
    """The flow's start for a checked plan, started `by` whom: the one builder of what `act` sends; it changes nothing.
    The run's data holds the action, the target, the subject and what it was given; the images only as their
    references in `images`, once (`flow_start` writes the run's record of them, `outputs.GIVEN_KEY`). The bytes are in
    the file store, never in the start."""
    target = factory_targets.BY_KEY[p.target]
    pictures = attachments.names_of(p)  # their summary is the plan's and the log's: the references say more
    data = {**(extra or {}), "action": p.action, "target": target.key, **({target.data: p.subject} if p.subject else {}),
            **{k: v for k, v in p.given.items() if v and k not in pictures}}
    return FlowInput(ref=ref.model_copy(update={"process": p.flow}), target=target.key, subject=p.subject, who=by,
                     person=person, trigger="manual", data=data, depth=depth, images=list(images), upload=upload)


def room_of(p: Plan, ref: FlowRef, settings: EngineSettings) -> Plan:
    """The plan with the room its start leaves for images (`image_room`, base64 bytes as the screen's script counts
    them) and how many it may carry (`image_most`), when it takes them; as it was otherwise."""
    if not any(i.type == attachments.KIND for i in p.inputs):
        return p
    return dataclasses.replace(p, image_room=attachments.room(settings.image_bytes), image_most=attachments.count_room(
        start_input(p, ref), settings.temporal.error_bytes, attachments.name_max()))


def _takes(cfg: object, process: dict[str, object], name: str, target: str, subject: str) -> str:
    """Why the flow can't be run on the subject by hand (targets.check, a manual trigger on it), or ""."""
    try:
        factory_targets.check(cfg, process, name, target, subject, ("manual",))
    except factory_targets.TargetError as e:
        return str(e)
    return ""


def workflow_key(plan_: Plan) -> str:
    """The run's workflow key under its flow (`flow/<project>/<process>/<key>`): `<target>-<subject>` for a run on a
    subject, so Temporal refuses a second start of the same flow on it while one runs; a fresh key for an action on
    the project. Which runs may be open together across flows is the run log's rule (runlog.busy)."""
    if plan_.subject:
        return f"{plan_.target}-{plan_.subject}"
    return f"{plan_.action.split('.')[-1]}-{uuid.uuid4().hex[:8]}"


async def act(client: Client, settings: EngineSettings, project_id: str, action: str, subject: str = "",
              flow: str = "", given: dict[str, str] | None = None, who: Who = "cli", person: bool = True,
              extra: Mapping[str, str] | None = None, key: str = "", depth: int = 0) -> Acted:
    """Start the flow bound to the action (or `flow`) on the subject, with the action, the target, the subject and
    what it was given as the run's data; logged. `extra`: run data that is no input of the action (a hand-over's).
    `key`: a workflow key that starts once ever (Temporal refuses it again), for a start that may be tried twice.
    A run that takes a run place waits for one when none is free, as every start does (runlog.take).
    `depth`: how many flows started each other before this one (the catalog's `chain_depth` bounds it)."""
    checked = await asyncio.to_thread(plan, settings, project_id, action, subject, flow, given)
    if not checked.ok:
        raise ops.OpError(checked.refused)
    ref = _project(settings, project_id)
    # the bytes, from what it was given, are written once into the file store (`stage`) and the start carries their
    # references; the plan, the run's data and the log hold the summary `plan` put in their place
    decoded = next((attachments.parse(raw) for i in checked.inputs
                    if i.type == attachments.KIND and (raw := (given or {}).get(i.name))), [])
    wkey = key or workflow_key(checked)
    bare = start_input(checked, ref, who, person, extra, depth)
    upload = attachments.new_upload() if decoded else ""  # the staged folder: a new one per start
    images: list[Image] = []
    if decoded:
        words = sum(len(v.encode()) for k, v in checked.given.items() if v and k not in attachments.names_of(checked))
        most = attachments.count_room(bare, settings.temporal.error_bytes, await asyncio.to_thread(attachments.name_max))
        if why := attachments.limit_problem(decoded, words, settings.image_bytes, most):
            raise ops.OpError(why)
    # the sweep leaves a staged folder alone while its lock is held: from staging until the start is made
    with factory_locks.held(attachments.lock_of(upload), gone=True) if upload else contextlib.nullcontext():
        try:
            if decoded:
                images = await asyncio.to_thread(attachments.stage, upload, f"{bare.ref.workflow_prefix}/{wkey}",
                                                 decoded)
        except BaseException:  # nothing was started: what was written is no one's
            await asyncio.to_thread(attachments.discard, upload)
            raise
        start = start_input(checked, ref, who, person, extra, depth, images, upload)
        try:
            workflow_id = await flow_acts.start_flow(client, start, wkey, once=bool(key))
        except (RPCError, WorkflowAlreadyStartedError) as e:
            # only a start the server said no to owns nothing; any other failure (a timeout, the server gone, a
            # cancel once it was sent) may have started it, so its folder is left to the upkeep pass, which asks
            # Temporal whether the start is open before it removes it (upkeep.sweep_uploads)
            if isinstance(e, WorkflowAlreadyStartedError) or e.status in NOT_STARTED:
                await asyncio.to_thread(attachments.discard, upload)
            if isinstance(e, RPCError) and e.status == RPCStatusCode.ALREADY_EXISTS:
                raise ops.OpError(f"a run of {checked.flow} on {subject} is already starting") from None
            raise
    ops.log_action(settings, who, ACTIONS_LOG, f"{project_id}/{action}" + (f"/{subject}" if subject else ""), None,
                   {"flow": checked.flow, "workflow": workflow_id, "given": checked.given})
    if refused := await flow_acts.started(client, workflow_id):
        raise ops.OpError(f"{checked.flow} did not start: {refused}")
    made = await asyncio.to_thread(factory_runlog.of_workflow, workflow_id)
    return Acted(plan=checked, workflow_id=workflow_id, run=made.id if made else "")


@dataclass(frozen=True)
class ProjectChange:
    """One project's part of a picker's answer, checked as its own action."""
    project: str
    verb: str  # attach, detach or configure
    flow_name: str
    means: str  # what a person loses or gains, or why it can't be done
    plan: Plan
    setting: str = ""  # the label of the setting the run sets, "" none
    live: bool = False  # nothing of it opens a PR: a commit on the config branch, read by every run that starts after it


def plan_flow_projects(settings: EngineSettings, flow_id: str, home: str, picked: frozenset[str],
                       was: frozenset[str], said: Mapping[tuple[str, str], str]) -> tuple[ProjectChange, ...]:
    """What the ticks and the typed settings ask for, one checked plan per run (nothing is started)."""
    view = ops.flows_view(settings)
    entry = next((x for x in view.entries if x.id == flow_id and x.home == home), None)
    if entry is None:
        raise ops.OpError(f"no such flow {flow_id}")
    uses = {u.project: u for u in entry.uses}
    now = {(p, n.name): n.value for p, found in entry.needs for n in found}
    labels = {n.name: n.label for _, found in entry.needs for n in found}
    out = []
    for change in factory_flowlib.wanted_changes(frozenset(uses), picked, was, said, now):
        project, verb = change.project, change.verb
        checked = plan(settings, project, f"flow.{verb}", given=given_of(flow_id, change))
        left = [labels.get(n, n) for (p, n), v in now.items()
                if p == project and not v and n != change.setting]
        found: tuple[str, str, int] | None
        try:  # a change of this flow still open there is the model's refusal, whatever face asked
            found = factory_flowlib.open_change(factory_delivery.open_heads(Path(view.roots[project]), "gh"), flow_id)
        except (factory_delivery.DeliveryError, KeyError) as e:
            found = None
            checked = dataclasses.replace(checked, refused=checked.refused or f"GitHub could not be read: {e}")
        if found is not None:
            checked = dataclasses.replace(checked, refused=factory_flowlib.open_words(found))
        moved = bool(factory_config.revision(Path(view.roots[project])).config) if project in view.roots else False
        by_pr = factory_flowsteps.lands_by_pr(moved, verb, change.setting)  # the step's own rule
        setting_pr = (not by_pr and verb == "attach" and bool(change.setting)
                      and factory_flowsteps.lands_by_pr(moved, "configure", change.setting))
        how = ("a PR you merge" if by_pr else "live for every run that starts after it"
               + ("; its setting, the code's, by a PR you merge" if setting_pr else ""))
        if checked.refused:
            means = f"can't: {checked.refused}"
        elif verb == "detach":
            means = f"{uses[project].remove[1]}; {how}"
        else:
            sets = f"sets {labels.get(change.setting, change.setting)}; " if change.setting else ""
            means = f"{sets}{how}" + (f"; still to set: {', '.join(left)}" if verb == "attach" and left else "")
        out.append(ProjectChange(project, verb, entry.name, means, checked, labels.get(change.setting, ""),
                                 live=not (by_pr or setting_pr)))
    return tuple(out)


def given_of(flow_id: str, change: factory_flowlib.Change) -> dict[str, str]:
    """A change's action inputs: the flow, and its setting when it sets one."""
    return {"flow_id": flow_id, **({"setting": change.setting, "value": change.value} if change.setting else {})}


async def act_flow_projects(client: Client, settings: EngineSettings, flow_id: str, home: str, picked: frozenset[str],
                            was: frozenset[str], said: Mapping[tuple[str, str], str],
                            who: Who = "cli") -> tuple[Acted, ...]:
    """One run per change: flow.attach (with its setting), flow.detach or flow.configure. One that can't start
    doesn't stop the others; the refusal names each and how many started."""
    changes = await asyncio.to_thread(plan_flow_projects, settings, flow_id, home, picked, was, said)
    if not changes:
        raise ops.OpError("nothing to change: tick, untick or set something first")
    started, failed = [], []
    for change in changes:
        if change.plan.refused:  # refused by the model (an open change of this flow there): never started
            failed.append(f"{change.verb} in {change.project}: {change.plan.refused}")
            continue
        try:
            started.append(await act(client, settings, change.project, f"flow.{change.verb}",
                                     given=change.plan.given, who=who))
        except ops.OpError as e:
            failed.append(f"{change.verb} in {change.project}: {e}")
    if failed:
        raise ops.OpError(f"Not started: {'; '.join(failed)}. Started: {len(started)}.")
    return tuple(started)
