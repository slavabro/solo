"""The full tests of a project, one unit (docs/factory-ci.md, "The full tests"): what they are (`of`), where they run
(`places`), what they cost and how they behave this week (ci/measure.py), and the settings that steer them
(`SETTINGS`). The one owner every face reads: the API's `tests` read, `factory ci status` and the CI page's "Tests" part
all show `read()`, and the flow page shows its own line of it (`flow_sentence`)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import config as config_mod
from .. import confighome, sdlc
from .. import engine as install
from ..ui import fmt
from . import control, measure, write
from .model import Pipeline
from .providers import Provider, ProviderError, for_project

LANDS, CI = "lands", sdlc.CI  # the roles (catalog [roles]) of the step that lands changes and of a test step
ALWAYS = ("every change lands through the lane, and only the lane's run, on the change on top of main as it is now, "
          "proves what lands; factory sdlc check refuses flows that queue changes with no lane")  # shown as plain text


@dataclass(frozen=True)
class FullTests:
    """What a project's full tests are: the CI system, whether it runs anything here (None: it could not be asked),
    the workflows it names as them, the checks those reported on their newest finished run, the gate, and the checks
    a CI with no port reports on the default branch (`outside`, read only when the port runs nothing here). Every
    start runs all of them today; naming groups of them later is an added argument whose default is all, so no
    caller changes."""
    provider: str
    configured: bool | None
    workflows: tuple[tuple[str, str], ...]  # (the name its runs carry, its file)
    checks: tuple[str, ...]  # "<workflow> / <job>"; () when none ran yet
    gate: str = ""  # [ci] gate: the one check the verdict waits on; "" every check decides
    error: str = ""
    outside: tuple[str, ...] = ()  # the checks on the default branch's newest commit when the port runs nothing here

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
            return ("CI runs here, but no workflow runs on a push to the lane's branches (lane/**), so none is known as "
                    "the full tests: add 'lane/**' to the push branches of the workflow that runs them (`factory ci "
                    "check` says which). Until then every CI run on a commit counts as them.")
        names = ", ".join(n for n, _ in self.workflows)
        checks = fmt.plural(len(self.checks), "check") if self.checks else "no finished run yet to name its checks"
        gate = f"the gate is '{self.gate}' ([ci] gate)" if self.gate else "every check decides"
        return (f"The full tests are {fmt.plural(len(self.workflows), 'workflow')} ({names}), {checks}; {gate}. They "
                "always run whole: no step runs a part of them.")


def of(provider: Provider, files: dict[str, str], gate: str, since: float, tip_checks: tuple[str, ...] = ()) -> FullTests:
    """The project's full tests as its CI system names them (`Provider.full_tests`), their checks from each workflow's
    newest finished run since `since` on any branch, and the gate. `tip_checks`: the check names the forge shows on the
    default branch's newest commit, which say a CI with no port runs here when the port runs nothing."""
    try:
        configured = provider.configured()
        if not configured:
            return FullTests(provider.name, False, (), (), gate, outside=tuple(sorted(set(tip_checks))))
        workflows = provider.full_tests(files)
        names = {n for n, _ in workflows}
        newest: dict[str, Pipeline] = {}
        for p in provider.pipelines_where(since=since, enough=lambda ps: names <= {q.workflow for q in ps
                                                                                   if q.state.finished}):
            if p.workflow in names and p.state.finished and p.workflow not in newest:
                newest[p.workflow] = p
        checks = tuple(sorted({f"{w} / {j.name}" for w, p in newest.items() for j in provider.jobs(p)}))
    except ProviderError as e:
        return FullTests(provider.name, None, (), (), gate, str(e))
    return FullTests(provider.name, configured, workflows, checks, gate)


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
                               str(after.get("id")) if after else "",
                               shown_name(after, after_block) if after else "", ALWAYS if block.role == LANDS else ""))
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
    module adds: its name for a person is its owner's, `label`), and, for a rule no face changes, its name and why."""
    name: str  # "<section>.<key>"; "" for a rule that is no key
    does: str  # whole sentences, each with a capital and a full stop
    fixed: str = ""
    rule: str = ""  # the name of a rule that is no key


def label(s: Setting) -> str:
    """A setting's name for a person, from its one owner: `config.WRITABLE_FACTS` for a `[landing]` key, `ci/write.py`
    `WORDS` (the CI form's and `changes`' words) for a `[ci]` key."""
    if not s.name:
        return s.rule
    section, key = s.name.split(".", 1)
    return write.WORDS[key] if section == "ci" else config_mod.WRITABLE_FACTS[s.name].label


SETTINGS = (
    Setting("ci.provider", "The CI system that runs the full tests. Changing it rewrites the router workflow."),
    Setting("ci.order", "The targets they run on, the first healthy one first. Changing it rewrites the router "
            "workflow; the CI page's live order overrides it for now."),
    Setting("ci.gate", "The one check the verdict waits on; with none, every check decides. Changing it changes what "
            "passes a change at landing and at a test step."),
    Setting("landing.ask_after_failed_tests", "Off: your yes stands after the build fixed failed landing tests, "
            "whatever files the fix needed. On: you are asked again."),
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
class Tests:
    """A project's full tests, one read for every face."""
    project: str
    default_branch: str
    unit: FullTests
    places: tuple[Place, ...]
    week: measure.Week
    settings: tuple[Shown, ...]
    error: str = ""  # the project's flows could not be read: `places` is empty for that reason, not for none


def tip_checks(root: Path, branch: str) -> tuple[str, ...]:
    """The names of the checks on `branch`'s newest commit as the forge shows them (any CI that reports there, with a
    port or not); () when it has none or the forge could not be read (the unit then reads as the port says). The same
    read `merge/cli.py` `ci_configured` makes, through the forge port as `releases.ci` builds it."""
    from ..merge import github as forge_mod
    from ..merge.forge import ForgeError

    forge = forge_mod.GitHubForge(root)
    try:
        return tuple(c.name for c in forge.commit_checks(forge.pushed(branch) or branch))
    except ForgeError:
        return ()


def read(root: Path, provider: Provider | None = None, now: float | None = None) -> Tests:
    """The project's full tests now. A part that cannot be read says why in its own place; the rest is read."""
    now = time.time() if now is None else now
    proj = control.project(root)  # a project whose settings cannot be read raises ConfigError, as every read says it
    cfg = config_mod.load(proj.root)
    provider = provider or for_project(proj.root, proj.settings)
    window = now - install.shared().retention_days * fmt.DAY
    try:
        files = provider.ci_files(config_mod.revision(proj.root, proj.default_branch).code)
    except ProviderError as e:
        files, unit = {}, FullTests(provider.name, None, (), (), proj.settings.gate, str(e))
    else:  # the checks on the default branch's newest commit, as the forge shows them (the read releases.ci makes)
        unit = of(provider, files, proj.settings.gate, window, tip_checks(proj.root, proj.default_branch))
    try:
        found, error = places(sdlc.load(cfg)), ""
    except (config_mod.ConfigError, sdlc.SdlcError, OSError) as e:
        found, error = (), str(e)
    week = measure.week(proj.name, proj.default_branch, provider, {n for n, _ in unit.workflows},
                        cfg.landing.candidates, now)
    return Tests(proj.name, proj.default_branch, unit, found, week, shown(cfg), error)


def summary(t: Tests) -> dict[str, Any]:
    """The read as data (the API's `tests`, `factory ci status --json`): every figure a number or null, never 0 for
    one not read."""
    return {"project": t.project, "default_branch": t.default_branch, "lede": measure.lede(t.week),
            "unit": {"sentence": t.unit.sentence(), "provider": t.unit.provider, "configured": t.unit.configured,
                     "workflows": [{"name": n, "file": f} for n, f in t.unit.workflows], "checks": list(t.unit.checks),
                     "gate": t.unit.gate, "outside": list(t.unit.outside), "error": t.unit.error},
            "places": [vars(p) for p in t.places], "places_error": t.error,
            "week": measure.summary(t.week, t.default_branch),
            "settings": [{"name": s.setting.name, "label": label(s.setting), "value": s.value, "home": s.home,
                          "does": s.setting.does, "fixed": s.setting.fixed, "change": s.action} for s in t.settings]}


def text(t: Tests) -> str:
    """The read as `factory ci status` prints it, the decision first: the week's headline (`measure.lede`), then what
    the full tests are, where they run, the week's figures and re-runs, and the settings."""
    out = [measure.lede(t.week), t.unit.sentence(), "Where they run:"]
    out += [f"    {p.flow_name} · {p.step_name}" + (f" (before {p.before_name or p.before})" if p.before else "")
            + (f": always, because {p.always}" if p.always else ": placed in the flow") for p in t.places]
    if t.error:
        out.append(f"    the flows could not be read: {t.error}")
    elif not any(p.always for p in t.places):
        out.append("    no flow lands changes here: the full tests run only where a flow places them")
    out.append(f"This week ({measure.window_words(t.week)}):")
    out += [f"    {what}: {words}  [{source}]" for what, words, source in measure.lines(t.week, t.default_branch)]
    out += [f"    {line}" for line in measure.place_lines(t.week, t.default_branch)]
    out += [f"    {line}" for line in measure.rerun_lines(t.week)]
    out.append("Settings:")
    out += [f"    {label(s.setting)}" + (f" ([{s.setting.name.replace('.', '] ', 1)})" if s.setting.name else "")
            + f": {s.value}; {s.home}" + (f"; change with `factory engine do {s.action}`." if s.action else ".")
            + f" {s.setting.does}" + (f" Fixed: {s.setting.fixed}" if s.setting.fixed else "") for s in t.settings]
    return "\n".join(out)
