"""The full tests of a project, one unit (docs/factory-ci.md, "The full tests"): what they are (`of`), where they run
(`places`), what they cost and how they behave this week (ci/measure.py), and the settings that steer them
(`SETTINGS`). The one owner every face reads: the API's `tests` read, `factory ci status` and the CI page's "Tests" part
all show `read()`, and the flow page shows its own line of it (`flow_sentence`)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import tzinfo
from pathlib import Path
from typing import Any

from .. import config as config_mod
from .. import confighome, sdlc
from .. import engine as install
from ..ui import fmt
from . import control, measure, write
from .model import Pipeline
from ..merge.forge import Forge, ForgeError
from ..merge.lane import refused_words
from .providers import Provider, ProviderError, problem_sentence

LANDS, CI = "lands", sdlc.CI  # the roles (catalog [roles]) of the step that lands changes and of a test step


def always(default_branch: str) -> str:
    """Why the landing's place cannot be removed, naming the project's own default branch: shown as plain text."""
    return (f"every change lands through the lane, and only the lane's run, on the change on top of {default_branch} "
            "as it is now, proves what lands")


@dataclass(frozen=True)
class FullTests:
    """What a project's full tests are: the CI system, whether it runs anything here (None: it could not be asked),
    the workflows it names as them, the checks those reported on their newest finished run, the gate, and the checks
    a CI with no port reports on the default branch (`outside`, read only when the port runs nothing here), what
    makes a workflow count as them in this CI system (`rule`, the port's words), whether they also start on pull
    requests (`[ci] pull_requests`), each workflow of them that still starts them elsewhere (`problems`, the
    port's `trigger_problems`), and each part of them that never runs where they start (`never_run`, the port's
    `never_run_problems`). Every start runs all of them today; naming groups of them later is an added argument
    whose default is all, so no caller changes."""
    provider: str
    configured: bool | None
    workflows: tuple[tuple[str, str], ...]  # (the name its runs carry, its file)
    checks: tuple[str, ...]  # "<workflow> / <job>"; () when none ran yet
    gate: str = ""  # [ci] gate: the one check the verdict waits on; "" every check decides
    error: str = ""
    outside: tuple[str, ...] = ()  # the checks on the default branch's newest commit when the port runs nothing here
    rule: str = ""  # Provider.full_tests_rule: what makes a workflow count as them, said when none is known
    pull_requests: bool = False  # [ci] pull_requests: they also start on every push to a pull request
    problems: tuple[str, ...] = ()  # Provider.trigger_problems of their own workflows: each that starts them elsewhere
    never_run: tuple[str, ...] = ()  # Provider.never_run_problems: each part of them that runs only where none starts

    def sentence(self) -> str:
        if self.configured is None:
            return f"What the full tests are could not be read: {self.error}."
        if not self.configured and self.outside:
            return (f"CI runs in a system the factory has no port for (its checks: {', '.join(self.outside[:5])}"
                    + (" …" if len(self.outside) > 5 else "") + "): they decide, but the factory cannot start, measure "
                    "or move them.")
        if not self.configured:
            return ("No CI is configured here, so a change has no full tests: it lands on its review"
                    + (f"; and the gate '{self.gate}' ([ci] gate) can never pass." if self.gate else "."))
        if not self.workflows:
            return (f"CI runs here, but no workflow is known as the full tests: {self.rule}. Until then every CI run on "
                    "a commit counts as them.")
        names = ", ".join(n for n, _ in self.workflows)
        checks = fmt.plural(len(self.checks), "check") if self.checks else "no finished run yet to name its checks"
        gate = f"the gate is '{self.gate}' ([ci] gate)" if self.gate else "every check decides"
        where = ("at landing and where a flow places them"
                 + (", and on every push to a pull request ([ci] pull_requests)" if self.pull_requests else ""))
        # what happens now first: the promise only when no workflow breaks it
        starts = (f"They start only where the factory starts them: {where}." if not self.problems else
                  f"The factory starts them {where}, but {fmt.plural(len(self.problems), 'workflow')} "
                  f"{'does' if len(self.problems) == 1 else 'do'} not follow that yet: {self.problems[0]}"
                  + (f" (and {len(self.problems) - 1} more)" if len(self.problems) > 1 else "") + ".")
        never = ("" if not self.never_run else f" {fmt.plural(len(self.never_run), 'part')} of them never "
                 f"{'runs' if len(self.never_run) == 1 else 'run'}: {self.never_run[0]}"
                 + (f" (and {len(self.never_run) - 1} more)" if len(self.never_run) > 1 else "") + ".")
        return (f"The full tests are {fmt.plural(len(self.workflows), 'workflow')} ({names}), {checks}; {gate}. They "
                f"always run whole: no step runs a part of them. {starts}{never}")


def runs_here(provider: Provider, forge: Forge, branch: str) -> tuple[bool, tuple[str, ...]]:
    """Whether CI runs here at all, and the checks of a CI the factory has no port for: the one rule the "Run the full
    tests" step and the lane act on (`merge/cli.py` `ci_configured`) and every face shows (`of`). The project's CI
    system says so (its port's `configured`), or the forge shows checks on `branch`'s newest commit (a CI app with no
    port reports there): (True, those checks' names), and a commit with no checks then waits for them, never passed as
    "no CI configured". ProviderError or ForgeError when it could not be asked: never taken for no."""
    if provider.configured():
        return True, ()
    outside = tuple(sorted({c.name for c in forge.commit_checks(forge.pushed(branch) or branch) if c.name}))
    return bool(outside), outside


def of(provider: Provider, files: dict[str, str], gate: str, since: float, forge: Forge, branch: str) -> FullTests:
    """The project's full tests as its CI system names them (`Provider.full_tests`), their checks from each workflow's
    newest finished run since `since` on any branch, and the gate; whether CI runs here is `runs_here`'s (`forge`,
    `branch`: the default branch, whose newest commit's checks say a CI with no port runs here)."""
    try:
        runs, outside = runs_here(provider, forge, branch)
        if not runs or outside:
            return FullTests(provider.name, False, (), (), gate, outside=outside, rule=provider.full_tests_rule())
        workflows = provider.full_tests(files)
        names = {n for n, _ in workflows}
        newest: dict[str, Pipeline] = {}
        for p in provider.pipelines_where(since=since, enough=lambda ps: names <= {q.workflow for q in ps
                                                                                   if q.state.finished}):
            if p.workflow in names and p.state.finished and p.workflow not in newest:
                newest[p.workflow] = p
        checks = tuple(sorted({f"{w} / {j.name}" for w, p in newest.items() for j in provider.jobs(p)}))
    except (ProviderError, ForgeError) as e:
        return FullTests(provider.name, None, (), (), gate, str(e))
    # the promise is about their own workflows: another that waits on their runs is `factory ci check`'s to name
    own = {path: text for path, text in files.items() if path in {f for _, f in workflows}}
    return FullTests(provider.name, True, workflows, checks, gate, rule=provider.full_tests_rule(),
                     pull_requests=provider.settings.pull_requests,
                     problems=tuple(map(problem_sentence, provider.trigger_problems(own, branch))),
                     never_run=tuple(map(problem_sentence, provider.never_run_problems(own))))


@dataclass(frozen=True)
class Place:
    """A step that runs the full tests, in a flow in force: the lane's (always) or one a flow author placed."""
    flow: str
    flow_name: str
    step: str
    step_name: str
    before: str  # the step that follows it; "" at the flow's end
    before_name: str = ""  # that step's name, as the flow's page shows it
    always: str = ""  # why it cannot be removed; "" for a place a flow author chose


def places(project: sdlc.Project) -> tuple[Place, ...]:
    """Where the full tests run, from the flows in force (`project`, as `sdlc.load` reads them: the config branch once
    the project moved): the step of role `lands` first, always, then every step of role `ci`, flow by flow."""
    found = []
    for pid, proc in sorted(project.processes.items()):
        steps = sdlc.flow_steps(project, pid)
        for n, step in enumerate(steps):
            block = project.blocks.get(str(step.get("block", "")))
            if block is None or block.role not in (LANDS, CI):
                continue
            after = next((s for s in steps[n + 1:] if not s.get("side")), None)
            after_block = project.blocks.get(str(after.get("block", ""))) if after else None
            found.append(Place(pid, str(proc.get("name") or pid), str(step.get("id")), shown_name(step, block),
                               str(after.get("id")) if after else "", shown_name(after, after_block) if after else "",
                               always(project.cfg.default_branch) if block.role == LANDS else ""))
    return tuple(sorted(found, key=lambda p: (not p.always, p.flow)))


def shown_name(step: dict[str, Any], block: sdlc.Block | None) -> str:
    """A step's name as its flow's page shows it: its own name, else its description, else its block's name."""
    return str(step.get("name") or step.get("description") or (block.name if block else step.get("id")))


def lands(project: sdlc.Project, pid: str) -> bool:
    """Whether a flow hands its change to the lane: a step whose block leaves its work to a step of role `lands`
    elsewhere (`needs_elsewhere`, as `factory:queue` does)."""
    return any((b := project.blocks.get(str(s.get("block", "")))) is not None and LANDS in b.needs_elsewhere
               for s in sdlc.flow_steps(project, pid))


def flow_sentence(project: sdlc.Project, found: tuple[Place, ...], pid: str) -> str:
    """Where one flow's changes have their full tests run, for its page, in the step names the page shows and no
    markup; "" for a flow that neither lands a change nor runs them."""
    mine = [p for p in found if p.flow == pid]
    if any(p.always for p in mine):
        return (f"This flow's step \"{mine[0].step_name}\" runs the full tests on every change it lands; it cannot be "
                "removed while a flow queues changes.")
    if not mine and not lands(project, pid):
        return ""
    extra = "; ".join(f"at \"{p.step_name}\"" + (f", before \"{p.before_name or p.before}\"" if p.before else "")
                      for p in mine)
    return ("The full tests run at landing on every change; " + (f"this flow also runs them {extra}." if mine else
                                                                 "this flow leaves them to the landing."))


@dataclass(frozen=True)
class Setting:
    """A setting of the full tests, as every face shows it: the setting, what changing it does (the one thing this
    module adds: its name for a person is its owner's, `label`), the words for each of its choices when it has a few,
    and, for a rule no face changes, its name and why."""
    name: str  # "<section>.<key>"; "" for a rule that is no key
    does: str  # whole sentences, each with a capital and a full stop
    fixed: str = ""
    rule: str = ""  # the name of a rule that is no key
    choices: tuple[tuple[str, str], ...] = ()  # (a value as `_words` says it, its words): every face shows the same


def label(s: Setting) -> str:
    """A setting's name for a person, from its one owner: `config.WRITABLE_FACTS` for a `[landing]` key, `ci/write.py`
    `WORDS` (the CI form's and `changes`' words) for a `[ci]` key."""
    if not s.name:
        return s.rule
    section, key = s.name.split(".", 1)
    return write.WORDS[key] if section == "ci" else config_mod.WRITABLE_FACTS[s.name].label


PULL_REQUESTS = Setting(
    "ci.pull_requests", "On: the full tests also start on every push to a pull request, for pull requests from "
    "outside this project's flows. Off: they start at landing and where a flow places them. Changing it rewrites the "
    "test workflows' triggers.",
    choices=(("false", "Off: at landing, and where a flow places them"),
             ("true", "On: also on every push to a pull request")))


def choice(key: str, value: str) -> str:
    """The words of `value` among the choices of the setting `key` (write.changes reads them), or `value` itself, as
    `Shown.value_words` says a shown value."""
    return next((dict(s.choices).get(value, value) for s in SETTINGS if s.name == key), value)


SETTINGS = (
    Setting("ci.provider", "The CI system that runs the full tests. Changing it rewrites the router workflow."),
    Setting("ci.order", "The targets they run on, the first healthy one first. Changing it rewrites the router "
            "workflow; the CI page's live order overrides it for now."),
    Setting("ci.gate", "The one check the verdict waits on; with none, every check decides. Changing it changes what "
            "passes a change at landing and at a test step."),
    PULL_REQUESTS,
    Setting("landing.ask_after_failed_tests", "Off: your yes stands after the build fixed failed landing tests, "
            "whatever files the fix needed. On: you are asked again.",
            choices=(("false", "Off: your yes stands"), ("true", "On: ask again"))),
    Setting("landing.candidates", "More changes land sooner when they pass, and CI is spent on runs thrown away when "
            "one below fails."),
)
RERUNS = Setting("", "Red checks run again once on the same commit. A job the world ended runs again once.",
                 fixed="The once-per-cause rule (`landing.reruns` was retired for it): a second re-run would hide a "
                       "flaky test, which this week's re-runs name instead.",
                 rule="Re-runs before a red check counts")
CHANGED_BY = {confighome.CODE: ("ci-settings", "in the code (.factory.toml): a pull request"),
              confighome.FACTORY: ("settings-set", "live (factory/config): read by the next run and the lane's next "
                                                   "pass")}  # held against each action's `settings=` in engine/api.py
                                                             # by engine/tests/test_every_face.py


@dataclass(frozen=True)
class Shown:
    """A setting as a face shows it: its value, its home in words, and the action that changes it."""
    setting: Setting
    value: str
    home: str
    action: str  # "" for a rule no face changes

    def value_words(self) -> str:
        """The value as every face says it: a choice's own words when the setting names its choices."""
        return dict(self.setting.choices).get(self.value, self.value)


def _words(value: Any) -> str:
    """A setting's value in words: true or false, a list joined, "none" for an empty one."""
    value = config_mod.plain(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) or "none"
    return str(value) if value not in (None, "") else "none"


def shown(cfg: config_mod.Config) -> tuple[Shown, ...]:
    out = []
    for s in SETTINGS:
        section, key = s.name.split(".", 1)
        value, _ = config_mod.fact(cfg, s.name) or ("", "")
        action, home = CHANGED_BY[confighome.home((section, key)) or confighome.CODE]
        out.append(Shown(s, _words(value), home, action))
    return (*out, Shown(RERUNS, "once", "fixed", ""))


@dataclass(frozen=True)
class Refused:
    """A name whose drop the CI system refused for good (ci/control.py `refused_drops`): its words, since when, and
    the sentence every face shows (merge/lane.py `refused_words`)."""
    name: str
    reason: str
    since: str
    words: str


@dataclass(frozen=True)
class Tests:
    """A project's full tests, one read for every face."""
    project: str
    default_branch: str
    unit: FullTests
    places: tuple[Place, ...]
    week: measure.Week
    settings: tuple[Shown, ...]
    error: str = ""  # the project's flows could not be read: `places` is empty for that reason, not for none
    refused: tuple[Refused, ...] = ()  # what the full tests' starts left, which the CI system will not drop


def forge_of(root: Path) -> Forge:
    """The project's forge, as the merge commands build it (merge/github.py)."""
    from ..merge.github import GitHubForge

    return GitHubForge(root)


def read(root: Path, provider: Provider | None = None, now: float | None = None, forge: Forge | None = None,
         held: bool = False) -> Tests:
    """The project's full tests now, as the factory holds its CI (`control.reader`, which `held` is for). A part that
    cannot be read says why in its own place; the rest is read."""
    now = time.time() if now is None else now
    proj = control.project(root)  # a project whose settings cannot be read raises ConfigError, as every read says it
    cfg = config_mod.load(proj.root)
    provider = provider or control.reader(proj, now, held)
    window = now - install.shared().retention_days * fmt.DAY
    try:
        files = provider.ci_files(config_mod.revision(proj.root, proj.default_branch).code)
    except ProviderError as e:
        files, unit = {}, FullTests(provider.name, None, (), (), proj.settings.gate, str(e))
    else:
        unit = of(provider, files, proj.settings.gate, window, forge or forge_of(proj.root), proj.default_branch)
    try:
        found, error = places(sdlc.load(cfg)), ""
    except (config_mod.ConfigError, sdlc.SdlcError, OSError) as e:
        found, error = (), str(e)
    week = measure.week(proj.name, proj.default_branch, provider, {n for n, _ in unit.workflows},
                        cfg.landing.candidates, now)
    refused = tuple(Refused(n, r, at, refused_words(n, r)) for n, (r, at) in control.refused_drops(proj.name).items())
    return Tests(proj.name, proj.default_branch, unit, found, week, shown(cfg), error, refused)


# what summary answers, each key with its sentence (the engine's `tests` read's answer)
SUMMARY_KEYS: tuple[tuple[str, str], ...] = (
    ("project", "the project's id"), ("default_branch", "its default branch"),
    ("lede", "what the tests are, in one sentence"), ("unit", "the tests as one unit: their command and groups"),
    ("places", "where they run: at landing, always, and each step a flow places"),
    ("places_error", "why the places could not be read (\"\": they were)"),
    ("week", "this week's measures, each with its source"),
    ("settings", "the settings that steer them, each with its home and the action that changes it"),
    ("refused", "what the CI system refused, and why"))


def summary(t: Tests) -> dict[str, Any]:
    """The read as data (the API's `tests`, `factory ci status --json`): every figure a number or null, never 0 for
    one not read."""
    return {"project": t.project, "default_branch": t.default_branch, "lede": measure.lede(t.week),
            "unit": {"sentence": t.unit.sentence(), "provider": t.unit.provider, "configured": t.unit.configured,
                     "workflows": [{"name": n, "file": f} for n, f in t.unit.workflows], "checks": list(t.unit.checks),
                     "gate": t.unit.gate, "outside": list(t.unit.outside), "rule": t.unit.rule,
                     "error": t.unit.error, "pull_requests": t.unit.pull_requests, "problems": list(t.unit.problems),
                     "never_run": list(t.unit.never_run)},
            "places": [vars(p) for p in t.places], "places_error": t.error,
            "week": measure.summary(t.week, t.default_branch),
            "settings": [{"name": s.setting.name, "label": label(s.setting), "value": s.value,
                          "value_words": s.value_words(), "choices": [{"value": v, "words": w}
                                                                      for v, w in s.setting.choices],
                          "home": s.home, "does": s.setting.does, "fixed": s.setting.fixed, "change": s.action}
                         for s in t.settings],
            "refused": [vars(r) for r in t.refused]}


def text(t: Tests, zone: tzinfo | None = None) -> str:
    """The read as `factory ci status` prints it, the decision first: the week's headline (`measure.lede`), then what
    the full tests are (and what their starts left that the CI system will not drop), where they run, the week's
    figures and re-runs, and the settings; moments in `zone` (None: this machine's)."""
    out = [measure.lede(t.week), t.unit.sentence()]
    out += [f"    NOT DROPPED {r.name} since {fmt.instant(r.since, zone)}: {r.words}" for r in t.refused]
    out.append("Where they run:")
    out += [f"    {p.flow_name} · {p.step_name}" + (f" (before {p.before_name or p.before})" if p.before else "")
            + (f": always, because {p.always}" if p.always else ": placed in the flow") for p in t.places]
    if t.error:
        out.append(f"    the flows could not be read: {t.error}")
    elif not any(p.always for p in t.places):
        out.append("    no flow lands changes here: the full tests run only where a flow places them")
    out.append(f"This week ({measure.window_words(t.week, zone)}):")
    out += [f"    {x.what}: {x.words}  [{x.source}]" for x in measure.lines(t.week, t.default_branch)]
    out += [f"    {line}" for line in measure.place_lines(t.week, t.default_branch)]
    out += [f"    {line}" for line in measure.rerun_lines(t.week)]
    out.append("Settings:")
    out += [f"    {label(s.setting)}" + (f" ([{s.setting.name.replace('.', '] ', 1)})" if s.setting.name else "")
            + f": {s.value_words()}; {s.home}" + (f"; change with `factory engine do {s.action}`." if s.action else ".")
            + f" {s.setting.does}" + (f" Fixed: {s.setting.fixed}" if s.setting.fixed else "") for s in t.settings]
    return "\n".join(out)
