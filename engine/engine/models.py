"""Every input and output that crosses a workflow, activity or message boundary: one Pydantic model per call.
Pure (no I/O), so workflows import it through the sandbox as a passthrough module."""

from __future__ import annotations

import hashlib
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from engine.settings import EngineSettings


class RunPaths(BaseModel):
    worktree: str
    branch: str
    log: str
    report: str


class StepInput(BaseModel):
    """A run's worktree, agent and report step: the repo's main checkout (its config) and the run's paths."""
    repo: str  # absolute path of the repo's main checkout
    paths: RunPaths
    prompt: str = ""
    model: str = ""  # a flow step's model (the agent command's [agent] model_args); "" = the agent's default
    process: str = ""  # the flow the worktree is for: an environment it changes gets its own build (`private_for`)
    edits_rules: bool = False  # the step's block may edit the repo's own rules (skills folders); every other step may not
    read_only: bool = False  # the step's block only looks and reports: its session gets runner.READ_ONLY_TOOLS
    start_ref: str = ""  # what the worktree starts at (the flow's `starts_at`); "" = the default branch
    resume: bool = False  # the prompt continues the step's session: a failed check sent back
    run_id: str = ""  # the flow run and step the session is for: where its session ID is kept (sfactory/agentsession.py)
    step: str = ""
    resume_from: str = ""  # a revision: continue the newest session of this step or of the one it names
    fallback_prompt: str = ""  # the prompt when a session was wanted and there is none to resume ("" = `prompt`)


class StepResult(BaseModel):
    ok: bool
    message: str = ""
    permanent: bool = False  # not ok, and trying again cannot help (the repo is not opted in, its config is invalid)
    # a flow step's agent session: the result it returned (agentresult.Answer), "done" or "blocked" with its question;
    # not ok with the failure's `cause` (causes.py: world, contract when it returned none, change), and with `feedback`,
    # the prompt that asks the same session once more
    status: str = ""
    question: str = ""
    cause: str = ""
    feedback: str = ""
    # not ok: the step's record (sfactory/endings.py), as `endings.plain(e, quote=False)`: kind, class, names, evidence,
    # never the source's words (no words in history; flow_end gives them back from the kept evidence)
    ending: dict[str, Any] = Field(default_factory=dict)


# resume: the one take-over of a run (a run the engine failed between steps, reconcile's workflow for a run that waits
# with none, a coalesced flow's hand-off); moved: the same run going on in a new execution after continue-as-new
Trigger = Literal["manual", "schedule", "event", "resume", "moved"]


class FlowRef(BaseModel):
    repo: str  # absolute path of the repo's main checkout
    project_id: str
    process: str

    @property
    def workflow_prefix(self) -> str:
        return f"flow/{self.project_id}/{self.process}"

    def schedule_id(self, n: int) -> str:
        """The Temporal Schedule of the flow's `n`-th `schedule:` trigger, counted among those alone
        (sfactory/flow.py schedule_triggers): no other trigger renames it."""
        return f"schedule/{self.project_id}/flow-{self.process}-{n}"


def schedule_of(schedule_id: str) -> tuple[str, str, int] | None:
    """(project, flow, n) a flow schedule's id names (FlowRef.schedule_id); None when it is not one."""
    project, _, rest = schedule_id.removeprefix("schedule/").rpartition("/flow-")
    process, _, n = rest.rpartition("-")
    return (project, process, int(n)) if schedule_id.startswith("schedule/") and project and process and n.isdigit() \
        else None


class Image(BaseModel):
    """One image an action's `images` input carried, by reference: the bytes are in a file (engine/attachments.py)."""
    name: str  # what the person named it
    type: str  # image/png, image/jpeg, image/gif, image/webp: what `attachments.kind_of` found
    size: int  # raw bytes
    file: str  # the stored file's name (`attachments.names`)


class Carried(BaseModel):
    """What the run's workflow knew that the run log does not hold, carried across continue-as-new."""
    agents: bool = False  # a step of this run ran an agent session: the run delivers its report when it ends
    failed: str = ""  # the failure the run ends with, once one is decided
    again: bool = False  # a coalesced flow was asked to look once more
    first_id: str = ""  # a start held behind the repo: the workflow id the start first had, which its run takes
    trigger: str = ""  # what started the pass, once it went on as new (`moved`): a coalesced flow's next pass keeps it
    asks: str = ""  # an agent's question a coalesced pass handed over with the run: the run's own workflow opens its wait
    asks_step: str = ""  # the step that asked it


class FlowInput(BaseModel):
    ref: FlowRef
    run_id: str = ""  # "" starts a new run; set when a run is taken over or goes on as new
    target: str = "project"  # what the run acts on (sfactory/targets.py): project, task, environment, ...
    subject: str = ""  # which one: a task's id, an environment's name
    who: str = ""  # who started it: the action log's principal; "factory" for a schedule or an event no person sent
    person: bool = False  # a person started it (the Desk, the CLI, a person's API token), not a script or a trigger
    trigger: Trigger = "manual"
    event: str = ""  # the event that started it, with `data`
    data: dict[str, str] = Field(default_factory=dict)
    depth: int = 0  # flows started by events from flows: stops at the catalog's chain_depth
    coalesce: bool = False  # one run of the flow at a time: a start while it is open makes it run once more
    images: list[Image] = Field(default_factory=list)  # the references of what an action's `images` input carried
    upload: str = ""  # the staged folder those files wait in until `flow_start` moves them into the run's folder
    # a start recorded before images travelled by reference (task 754) carried each one's base64 in `images`: only such
    # a start, continued as new on this build (a build wait), has any here, and `flow_start` writes them as it did then
    # (it goes, with its validator, as the note below `outputs.restore_images` says)
    old_images: list[dict[str, str]] = Field(default_factory=list)
    carried: Carried = Field(default_factory=Carried)  # what a continue-as-new hands the next execution

    @model_validator(mode="before")
    @classmethod
    def _old_images(cls, raw: Any) -> Any:
        """An old start's images ({name, type, data}) are read into `old_images`, never into a reference."""
        if isinstance(raw, dict) and any(isinstance(i, dict) and "data" in i for i in raw.get("images") or ()):
            return {**raw, "images": [], "old_images": raw["images"]}
        return raw


class AnswerInput(BaseModel):
    """What the `answer` Update takes: one object, so a field can be added without breaking an open run."""
    run_id: str
    step: str
    attempt: int
    outcome: str
    who: str
    note: str = ""
    person: bool = True
    ask: int = 0  # which question of the attempt an agent's wait is (flow.ask_seq): 0 at a human step's decision


class Answered(BaseModel):
    """What the Update returns once the run log shows the answer."""
    run_id: str
    step: str
    outcome: str
    who: str
    at: str  # the run log's time
    update_id: str  # the Update the answer was recorded under: another one means this wait was already answered
    next: str = ""  # what the run does next, in words


class WaitFacts(BaseModel):
    """What `flow_wait` reads of the wait from `flow.wait_of`, for the workflow's Temporal-side copy and its reminders."""
    ok: bool = True  # False: another workflow took the run over before this one waited (it records nothing and ends)
    kind: str = ""  # one of sfactory.flow.WAIT_KINDS
    step: str = ""
    attempt: int = 0
    ask: int = 0  # which question of the attempt it is (flow.ask_seq): the wait's identity is (step, attempt, ask)
    says: str = ""  # one line: what it asks
    since: str = ""
    trouble: str = ""  # why the wait has no brief or no reminder timer; "" when nothing is wrong (shown on every face)
    reminded: int = 0  # reminders already sent for this wait (the run log's count: a new execution goes on counting)
    remind_after: float = 0.0  # seconds from now to the next reminder; 0: none (a person turned reminders off)


class FlowAnswerInput(BaseModel):
    """What the `answer` Update hands `flow_answer`: the run, the Update it is recorded under, and the answer."""
    ref: FlowRef
    run_id: str
    update_id: str
    answer: AnswerInput


class SettledInput(BaseModel):
    """What a watch asks `settled` about: the run it watches (the validator refuses another execution's run)."""
    run_id: str


class Settling(BaseModel):
    """What the `settled` Update returns: why a watch ends. The facts of the wait are read from the run log, never from here."""
    state: Literal["waits", "moving", "ended"]  # moving: the run goes on in a new execution: ask again
    run_id: str


class PauseNote(BaseModel):
    """What a step activity tells its workflow of a pause: the step, and the words a face shows."""
    step: str
    says: str = ""


def flow_key(project: str, process: str, target: str, subject: str) -> str:
    """The piece of work a flow's start is for: a second start of it joins the first's wait for the build."""
    return f"flow\n{project}\n{process}\n{target}\n{subject}"


def build_wait_id(key: str) -> str:
    """The one workflow that waits for the build for a piece of work (`flow_key`): two starts of it make one waiter."""
    return "build-wait/" + hashlib.sha256(key.encode()).hexdigest()[:32]


BUILD_WAIT = "build-wait/"  # the prefix of every start held behind the repo (ops.build_waiters lists them)


class FlowStart(BaseModel):
    ok: bool
    reason: str = ""  # why it didn't start
    behind: bool = False  # not started because the repo is ahead of this build (a deploy puts it right): ask again
    flow_key: str = ""  # with `behind`: the piece of work it is for (`flow_key`), whose one waiter it joins
    wants: str = ""  # with `behind`: what of the repo this build cannot read, in words
    idle: bool = False  # not started because the flow's trigger read found nothing to do (sdlc.trigger_read)
    said: str = ""  # what the flow's read at its trigger said, and why no run started after it; "" no read was made
    run_id: str = ""
    paths: RunPaths | None = None


class FlowNext(BaseModel):
    state: Literal["step", "done", "moved"]  # moved: another workflow took the run over (a resume)
    result: str = ""  # with done
    workflow: str = ""  # with moved: the workflow the run goes on in
    step: str = ""
    kind: str = ""
    how: str = ""  # conversation | subagent | exec | ask | engine
    prompt: str = ""
    model: str = ""
    attempt: int = 0  # which try of the step this is (a step sent back runs again): names what a retry must not redo
    edits_rules: bool = False  # an agent step whose block may edit the repo's skills folders
    read_only: bool = False  # an agent step whose block only looks and reports
    paths: RunPaths | None = None
    checkout: bool = False  # this step needs the run's worktree and it is not there yet
    code: bool = False  # this step needs the run's code (an agent's, or a script block's `checkout`): it holds a run place
    start_ref: str = ""  # with `checkout`: what it starts at (the flow's `starts_at`); "" = the default branch
    resume_from: str = ""  # an agent step that revises another (its `resume`): that step's session is continued
    resume: bool = False  # an agent step a person answered: `prompt` (their answer) continues its own session
    fallback_prompt: str = ""  # with `resume`: the prompt when there is no session to continue
    # with `after_world`: seconds to wait before the one rerun (activities/flows.py `world_pause`), else 0
    world_pause: int = 0
    question: str = ""  # with how "ask" at a step that is not a person's: what it asks (it failed the same way again)
    after_world: bool = False  # this step runs again because the world failed its last try: it waits `world_pause` first


class FlowStepInput(BaseModel):
    ref: FlowRef
    run_id: str
    step: str = ""
    attempt: int = 0  # FlowNext's: the try of the step this acts on
    result: str = ""  # an agent step's ok / failed
    outcome: str = ""  # a human step's answer
    note: str = ""  # with an answer: the person's words
    who: str = ""  # with an answer: who gave it, and whether a person did
    person: bool = False
    # an agent step's session was lost to a timeout (a heartbeat that stopped): flow_end ends it interrupted when the
    # machine's record shows it slept during it, else it is the world's
    lost: bool = False
    # with `lost`: when the server gave the session up (the workflow's clock at its failure). Only a sleep
    # before it can be why; one after it, before the step ends, is not ("" from an older build: until the step ends)
    gave_up: str = ""
    # why the step (or, with flow_close, the run) ended badly: its record as `endings.plain(e, quote=False)`; flow_end
    # gives it its quote back from the kept evidence (`endingsources.requote`)
    ending: dict[str, Any] = Field(default_factory=dict)
    # deprecated, one release: the words an execution begun before the record still sends; read as `endings.legacy`
    # when `ending` is empty
    problem: str = ""
    cause: str = ""  # the failure's class where it happened (causes.py: world, contract); none is the change's
    checked: bool = False  # the step's `after` checks already ran (`flow_check`): end it on their result
    permanent: bool = False  # with flow_close's problem: trying again cannot help (`StepResult.permanent`, a non-retryable error)
    discussed: bool = False  # a person's own session did the step's work (engine/discuss.py): `flow_check` asks for its files
    reminded: int = 0  # flow_remind: which reminder of the open wait this is (the run log counts them)


class FlowStepResult(BaseModel):
    ok: bool
    message: str = ""
    discussed: bool = False  # flow_begin: a discussion already did this step's work, so no first session runs
    interrupted: bool = False  # flow_end: the machine slept through the step's session: it ended interrupted, no verdict
    # flow_exec: the script step waits for an event (flow.execute's `waits`: events, match, says): the step stays open,
    # the run holds nothing, and the workflow waits for the `event` signal, then runs the step again
    waits: dict[str, Any] = Field(default_factory=dict)
    # flow_end: the links the step's result gave ({label, url}), so the run's history holds what the step made
    links: list[dict[str, str]] = Field(default_factory=list)


class FlowCheck(BaseModel):
    """An agent step's `after` checks, run while its session can still be resumed (`flow_check`)."""
    ok: bool
    why: str = ""  # the failing check and what it printed
    feedback: str = ""  # the prompt that sends it back to the agent
    asks: str = ""  # it failed the same way it did before in this run: the question its open step now waits on
    retries: int = 0  # read only by a workflow begun before once-per-cause, replaying a check it already ran
    capped: bool = False  # the run's cost cap is reached: no more turns
    # not ok: the check's record as `endings.plain(e, quote=False)` (`check.failed`, `check.cost_cap`, a file it
    # did not make), its words given back by flow_end from the check's kept output. A workflow begun before
    # once-per-cause that reaches its sends-back bound replays a check already in its history: it ends on that record
    ending: dict[str, Any] = Field(default_factory=dict)


class FlowHold(BaseModel):
    """Whether a run may go on now (to its agent step: the spend switch; to its first step that works: a run place);
    else what holds it (a run-log HOLDS key) and its words."""
    go: bool
    held: str = ""
    says: str = ""


BEHIND = "behind"  # support_take: the repo's config needs a newer engine build, which SupportSignal waits for


class SignalInput(BaseModel):
    repo: str
    project: str
    event: str
    data: dict[str, str] = {}
    id: str
    at: str  # when it happened (ISO, UTC); fixed here, so a retry writes the same


class SweepInput(BaseModel):
    repo: str


class FlowResult(BaseModel):
    state: str  # ok, failed, stopped, a human outcome that ended it, waiting, skipped, budget, moved (FlowNext)
    run_id: str = ""
    summary: str = ""


class EmitInput(BaseModel):
    event: str
    who: str = "factory"  # who sent it: a person (desk, cli, token:<name>) or the factory (a flow, GitHub)
    person: bool = False
    repo: str = ""  # a repo's path: only its flows; "" = every repo the engine serves
    data: dict[str, str] = Field(default_factory=dict)
    depth: int = 0
    id: str = ""  # a stable id: sent again under it, it starts each listening flow at most once ("" every time)
    at: str = ""  # when it happened, by its source (ISO, UTC; "" = now)
    listeners: bool = True  # False: the support case log only, no flow starts


MACHINE = "machine"  # the subject of a feed that is the machine's own, not a project's


class FeedRef(BaseModel):
    """One feed: the FeedWorkflow that keeps one source's copy current (docs/designs/platform.md §5, "Feeds"). `kind`
    names what it keeps (engine/feeds.py: the tasks of a project's tracker, delivery's reads of every product), its
    subject whose it is: a project, or the machine."""
    repo: str = ""  # a project's feed: the absolute path of the repo's main checkout
    project_id: str = ""  # a project's feed: its id; "" for the machine's
    kind: str = "tasks"
    pull_seconds: int = EngineSettings.poll_seconds  # feeds.intervals gives each feed its own; the engine's by default
    reconcile_seconds: int = EngineSettings.feed_reconcile_seconds

    @property
    def subject(self) -> str:
        return self.project_id or MACHINE

    @property
    def workflow_id(self) -> str:
        return f"feed/{self.subject}/{self.kind}"


class FeedState(BaseModel):
    """What a feed carries over when it continues as new."""
    ref: FeedRef
    reconciled_at: float = 0.0  # workflow time of the last full read
    # the readings pushed events said changed since the last read, [reading kind, subject]: read again by the next one
    stale: list[list[str]] = []


class FeedResult(BaseModel):
    ok: bool
    changed: int = 0
    events: list[str] = Field(default_factory=list)
    message: str = ""
    verdict: str = ""  # a state the read holds of its subject, kept apart from its news (delivery: the engine rescue's)
    reason: str = ""  # that state's kind, as data (delivery: the rescue's `Reason`): what a face words it by


class PrListenInput(BaseModel):
    """The pull requests of one project that runs wait on, to stream (engine/prlisten.py)."""
    project: str
    urls: list[str] = Field(default_factory=list)


class PrListenResult(BaseModel):
    refused: dict[str, str] = Field(default_factory=dict)  # url → why the forge gave it no stream (the poll hears it)


class EmitResult(BaseModel):
    started: list[str] = Field(default_factory=list)  # workflow ids
    stopped: str = ""  # why nothing started past the chain depth


class CiControlResult(BaseModel):
    """What one pass of CI control did, per project that declares [ci] (sfactory/ci/control.py)."""

    said: dict[str, list[str]] = Field(default_factory=dict)  # project → what changed, in words
    failed: dict[str, str] = Field(default_factory=dict)  # project → why it could not be read or changed


class SweepResult(BaseModel):
    """What one upkeep pass did, in words: the leftover Temporal test servers it stopped or could not
    (factory_runtime/testing/servers.py), and the waiting runs it told what they missed (ops.tell_waiters)."""

    stopped: list[str] = Field(default_factory=list)
    failed: list[str] = Field(default_factory=list)
    told: list[str] = Field(default_factory=list)


class RolloutWave(BaseModel):
    instances: list[str]  # each instance's key, environment/instance
    asks: bool = False  # an instance in it has a gate that asks: a later wave waits for a person's yes


class RolloutPlan(BaseModel):
    waves: list[RolloutWave]
    soak_minutes: int
    yes_within_days: int  # a wave waiting for a yes this long stops the rollout ([deploy] yes_within_days)


class RolloutInput(BaseModel):
    """A release to roll out through one environment of a project, wave by wave (workflows/rollout.py)."""

    project: str
    environment: str
    version: str  # a commit or a tag the record's deployer can check out
    by: str  # who asked: the action log's principal
    plan: RolloutPlan  # read with the request (production.rollout_plan): fixed for the rollout's life
    yes: int = 1  # the waves a person said yes to by starting it: 1 when a person did, 0 when delivery control did


class RolloutCheck(BaseModel):
    outcome: str  # the requested rollout on the instance: deployed | running | failed | superseded | none
    health: str  # healthy | degraded | down | unknown | unchecked
    paused: str = ""  # why the instance is paused on its record; "" when it isn't


class RolloutProgress(BaseModel):
    """A rollout as a page shows it: while it runs (the workflow's `progress` query) and once it ended (its result)."""

    version: str
    by: str
    outcome: str = "running"  # running | done | failed | stopped
    doing: str = "planning"  # planning | asking | deploying | soaking | waiting (for a person's yes) | ended
    since: str = ""  # ISO time `doing` began
    wave: int = 0  # the wave it is on, from 1
    waves: int = 0
    soak_minutes: int = 0
    says: str = ""  # why it ended, or what it waits for
    reached: list[str] = Field(default_factory=list)  # instances that run the release and stayed healthy
    asked: dict[str, str] = Field(default_factory=dict)  # this wave's instances → their request's id in the record
