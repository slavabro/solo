"""The project's tests: the one owner of what proves a change here, and the one runner of it. Standard library only.

    factory verify [--tiers WORDS] [--scope changed|all] [--base BRANCH] [--list] [--step]

`[verify] commands` are the gate, the tier `gate`: the quick checks and the tests whose subject is the whole
repository, run whole by every step that asks for it. `[[verify.tier]]` are the project's tests in groups. Which of a
tier's tests a change needs is the project's own test tool's to say: its `changed` command, given the commit the
change starts from as $FACTORY_BASE. A tier its tool cannot narrow runs whole when the change touches its `when`
paths. A step asks with two words:

- `tiers`: `all` (the default: the gate and every tier but the paid ones) or tier names (`gate`, `evals`): only those;
- `scope`: `changed` (the default: what the change touches) or `all` (every test).

When git cannot tell what changed, `changed` is read as `all`: no test is skipped for want of information. `--step`
reads the words from the step's inputs ($FACTORY_IN_TIERS, $FACTORY_IN_SCOPE) and keeps the record (`tiers.md`)
and each command's whole output in the step's folder ($FACTORY_OUT). Each tier runs holding one of the machine's test
slots (`[at_once] tests`).
"""

from __future__ import annotations

import argparse
import contextlib
import os
import shlex
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import atonce, causes, junit, lenses, runenv
from . import config as config_mod
from .excerpt import failure_lines
from .ui import fmt

ALL, CHANGED = config_mod.SCOPE_ALL, config_mod.SCOPE_CHANGED
SCOPES = (CHANGED, ALL)
GATE = "gate"  # the tier that is `[verify] commands`
PAID = config_mod.PAID  # a tier `all` leaves out: it runs where a step names it
KEPT = "tiers.md"  # the record a step keeps in its folder
SCOPE = "FACTORY_SCOPE"  # told to each tier's commands: the scope they run at (an evals command runs all at `all`)
BASE = "FACTORY_BASE"  # told to each tier's commands: the commit the change starts from ("" when git cannot tell)
TIER = "FACTORY_TIER"  # told to each tier's commands in a step: the tier they run for (`ran_nothing`)
TOLD = (SCOPE, BASE, TIER)  # every name a run tells its commands: a test run clears each (tests/isolation.py)
NOTHING = "ran-nothing"  # `<tier>.ran-nothing` in the step's folder: its command found nothing of its own to run
SLOT = "tests"  # the machine's test slots: `[at_once] tests`


@dataclass(frozen=True)
class Ask:
    """What a step asks the runner for."""
    names: tuple[str, ...]  # the tiers it names; (): all of them but the paid ones, the gate first
    scope: str

    def words(self) -> str:
        return f"tiers {', '.join(self.names) or ALL}, scope {self.scope}"


def asked(tiers: str = "", scope: str = "") -> Ask:
    """The two words as a step's inputs or a command line give them; a word left out is its default."""
    names = tuple(tiers.replace(",", " ").split())
    return Ask(() if names == (ALL,) else names, scope.strip() or CHANGED)


def declared(cfg: config_mod.Config) -> list[config_mod.Tier]:
    """Every tier of the project, the gate first."""
    return [config_mod.Tier(GATE, list(cfg.verify)), *cfg.verify_tiers]


def problems(cfg: config_mod.Config, ask: Ask) -> list[str]:
    """What is wrong with an ask, in words; [] when nothing is."""
    known = [t.name for t in declared(cfg)]
    found = [f"no tier `{n}`: the project's tiers are {', '.join(known)}" for n in ask.names if n not in known + [ALL]]
    if ALL in ask.names:
        found.append("`all` asks every tier: it is not named beside others")
    if ask.scope not in SCOPES:
        found.append(f"scope is one of {', '.join(SCOPES)}, not `{ask.scope}`")
    return found


@dataclass(frozen=True)
class Planned:
    """A tier asked for: what it runs, or why it does not."""
    tier: config_mod.Tier
    commands: tuple[str, ...]  # (): it does not run, for `why`
    why: str = ""


def plan(cfg: config_mod.Config, ask: Ask, changed: list[str] | None) -> list[Planned]:
    """Each tier the ask selects (by name; `all`: every one but the paid ones), with its commands at the scope; at
    `changed`, a tier the change does not touch (`config.tiers_for`) says so. `changed` None (git could not tell):
    every one at `all`."""
    scope = ALL if changed is None else ask.scope
    touched = None if scope == ALL else {t.name for t in config_mod.tiers_for(cfg, changed)}
    out = []
    for tier in declared(cfg):
        if ask.names and tier.name not in ask.names:
            continue
        if not ask.names and tier.cost == PAID:  # `all` spends nothing: a paid tier runs where a step names it
            continue
        if touched is not None and tier.name != GATE and tier.name not in touched:
            out.append(Planned(tier, (), f"the change touches none of its paths ({', '.join(tier.when)})"))
            continue
        out.append(Planned(tier, tuple(tier.at(scope)), "" if tier.at(scope) else "it runs nothing of its own"))
    return out


def whole(cfg: config_mod.Config) -> list[str]:
    """Every command that runs a tier whole (scope `all`), the gate's too: what an agent never runs (guard.py)."""
    return list(dict.fromkeys(c for t in declared(cfg) for c in t.commands))


def may_run(cfg: config_mod.Config, ask: Ask) -> list[str]:
    """Every command the ask could run, at either scope and whatever changes: what a preflight must find."""
    return list(dict.fromkeys(c for t in declared(cfg) if (t.name in ask.names if ask.names else t.cost != PAID)
                              for c in [*t.commands, *([t.changed] if t.changed else [])]))


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="factory verify", description=__doc__.split("\n\n")[0])
    ap.add_argument("--tiers", default="", help="`all` (the default: the gate and every tier) or tier names, `gate` too")
    ap.add_argument("--scope", default="", help="`changed` (the default: what the change touches) or `all`")
    ap.add_argument("--base", default="", help="the branch the change is measured against (default: the default branch)")
    ap.add_argument("--list", action="store_true", help="say what would run and run nothing")
    ap.add_argument("--step", action="store_true", help="in a flow step: its inputs ask, and its folder keeps the record")
    return ap


def line_asks(line: str, inputs: dict[str, Any]) -> Ask | None:
    """What a before or after action's shell line asks the runner for: `factory verify` and its flags (`--step`: the
    step's own `inputs`); None when the line does not run it."""
    try:
        words = shlex.split(line)
    except ValueError:
        return None
    if words[:2] != ["factory", "verify"]:
        return None
    args = _parser().parse_known_args(words[2:])[0]
    if args.step:
        said = {k: v for k, v in inputs.items() if isinstance(v, str)}
        return asked(said.get("tiers", ""), said.get("scope", ""))
    return asked(args.tiers, args.scope)


def ran_nothing(why: str, env: dict[str, str] | None = None) -> None:
    """A tier's command says it found nothing of its own to run (`why`, one line): in a step, a file beside its result,
    which then is not asked for (`unwritten`), and the record says why. Outside a step nothing is written."""
    env = os.environ if env is None else env
    if env.get(TIER) and env.get("FACTORY_OUT"):
        (Path(env["FACTORY_OUT"]) / f"{env[TIER]}.{NOTHING}").write_text(why.strip() + "\n")


def _nothing(out: Path, tier: str) -> str | None:
    try:
        return (out / f"{tier}.{NOTHING}").read_text().strip()
    except OSError:
        return None


@dataclass(frozen=True)
class Ran:
    """One command's end."""
    command: str
    code: int
    seconds: float
    log: str  # its whole output's file in the step's folder; "" by hand, where it went to the terminal


@dataclass(frozen=True)
class TierEnd:
    """One tier's run."""
    planned: Planned
    scope: str
    ran: tuple[Ran, ...]  # stops at the first command that failed
    report: junit.Report | None  # None: the tier keeps no report, or its tool wrote none
    seconds: float

    @property
    def passed(self) -> bool:
        return all(r.code == 0 for r in self.ran)


def run_tier(cfg: config_mod.Config, p: Planned, scope: str, env: dict[str, str], out: Path | None,
             say: Callable[[str], None]) -> TierEnd:
    """The tier's commands one after another, holding one of the machine's test slots, to the first that fails; its
    report folder emptied before and read after (kept whole in the step's folder). `out` None (by hand): each
    command's output goes to the terminal."""
    report = cfg.root / p.tier.report if p.tier.report else None
    if report is not None:
        shutil.rmtree(report, ignore_errors=True)
    env = {**env, TIER: p.tier.name} if out is not None else env
    ran: list[Ran] = []
    began = time.monotonic()
    with atonce.held(SLOT, atonce.machine().tests):
        for n, line in enumerate(p.commands, 1):
            say(f"$ {line}")
            start = time.monotonic()
            log = f"{p.tier.name}.{n}.log" if out is not None else ""
            with open(out / log, "wb") if out is not None else contextlib.nullcontext() as sink:
                code = subprocess.run(line, shell=True, cwd=cfg.root, env=env, stdout=sink,
                                      stderr=subprocess.STDOUT if sink is not None else None).returncode
            ran.append(Ran(line, code, time.monotonic() - start, log))
            if code:
                break
    got = junit.read(report) if report is not None else None
    if got is not None and out is not None:
        shutil.copytree(report, out / f"{p.tier.name}.report", dirs_exist_ok=True)
    return TierEnd(p, scope, tuple(ran), got, time.monotonic() - began)


def record(ask: Ask, against: str, changed: list[str] | None, planned: list[Planned], ends: list[TierEnd],
           out: Path, absent: tuple[str, ...] = ()) -> str:
    """The step's record (`tiers.md`), for a later step and the person: what was asked and against what; per tier
    whether it ran and at which scope, how each command ended with its whole output beside it, the tool's count of
    tests and each failing test by name (else the failing lines of the output); a tier's typed result whole; why a tier
    did not run, or why its command found nothing of its own to run; a tier a step names that the project does not
    declare (`absent`), that it ran nothing for it."""
    from . import evalresult

    lines = [f"Asked: {ask.words()}."]
    lines.append(f"Git could not tell what changed against {against}: every tier ran whole." if changed is None else
                 f"The change: {len(changed):,} file{'s' if len(changed) != 1 else ''} against {against}.")
    lines += [f"- {name}: not run: the project declares no tier of that name" for name in absent]
    ended = {e.planned.tier.name: e for e in ends}
    for p in planned:
        name = p.tier.name
        if name not in ended:
            lines.append(f"- {name}: not run: {p.why}")
            continue
        e = ended[name]
        counted = (f"; {e.report.tests:,} tests, {e.report.failed:,} failed, {e.report.skipped:,} skipped "
                   f"(its report kept as {name}.report)" if e.report is not None else
                   "; its tool wrote no report" if p.tier.report else "")
        lines.append(f"- {name}, at scope {e.scope}: {'passed' if e.passed else 'did not pass'} in "
                     f"{fmt.duration(e.seconds)}{counted}")
        for command in p.commands:
            got = next((r for r in e.ran if r.command == command), None)
            if got is None:
                lines.append(f"  - `{command}`: not reached, an earlier command did not pass")
                continue
            end = "passed" if got.code == 0 else f"did not pass ({causes.said(got.code)})"
            lines.append(f"  - `{command}`: {end} in {fmt.duration(got.seconds)}; its whole output: {got.log}")
            if got.code and e.report is not None and e.report.failures:
                lines += [f"    - {f.test}: {f.says}" if f.says else f"    - {f.test}" for f in e.report.failures]
            elif got.code:
                with contextlib.suppress(OSError):
                    lines += [f"    {line}" for line in failure_lines((out / got.log).read_text(errors="replace"))]
        if e.report is not None and e.report.unread:
            lines.append(f"  - its report folder held files that are not JUnit XML: {', '.join(e.report.unread)}")
        if (why := _nothing(out, name)) is not None:
            lines.append(f"  - it found nothing of its own to run: {why}")
        elif p.tier.result:
            lines += _result(p.tier.result, out, evalresult)
    return "\n".join(lines) + "\n"


def first_failure(ends: list[TierEnd], out: Path | None) -> str:
    """The first failure's own words, for the line the runner ends on (what a question about the step quotes): the
    first failing test the tool's report names, else the line of the first failed command's kept output that names
    its problem; "" when neither says (no step folder, an output that names nothing)."""
    for e in ends:
        if e.passed:
            continue
        if e.report is not None and e.report.failures:
            f = e.report.failures[0]
            return f"{f.test}: {f.says}" if f.says else f.test
        got = next((r for r in e.ran if r.code), None)
        if got is not None and out is not None:
            with contextlib.suppress(OSError):
                said = failure_lines((out / got.log).read_text(errors="replace"))
                return said[0] if said else ""
    return ""


def _result(name: str, out: Path, reader: Any) -> list[str]:
    """A tier's typed result, as the record shows it: kept whole beside it, and every case of it read."""
    path = out / name
    if not path.exists():
        return [f"  - its result: {name} was not written"]
    got = reader.read(path)
    if got is None:
        return [f"  - its result: kept whole as {name}; its shape is not one the factory reads"]
    return [f"  - its result, kept whole as {name}:", *(f"    {line}" if line else "" for line in reader.lines(got))]


def unwritten(ends: list[TierEnd], out: Path) -> list[str]:
    """The typed results (`result`) of the tiers that ran which their commands did not write in the step's folder, but
    for a tier whose command said it found nothing to run."""
    return [e.planned.tier.result for e in ends if e.planned.tier.result and not (out / e.planned.tier.result).exists()
            and _nothing(out, e.planned.tier.name) is None]


def main(argv: list[str], cfg: config_mod.Config, out: Callable[[str], None] = print) -> int:
    args = _parser().parse_args(argv)
    folder = os.environ.get("FACTORY_OUT", "")
    if args.step and not folder:
        out("factory verify --step: runs in a flow step ($FACTORY_OUT names its folder)")
        return 2
    env_in = os.environ.get
    ask = (asked(env_in("FACTORY_IN_TIERS", ""), env_in("FACTORY_IN_SCOPE", ""))
           if args.step else asked(args.tiers, args.scope))
    # a step of a flow the factory ships may name a tier this project does not declare (`evals`): it runs nothing for
    # it, as `sdlc check` lets such a flow through (sdlc.declared_problems); by hand an unknown name is refused
    known = [t.name for t in declared(cfg)]
    absent = tuple(n for n in ask.names if n not in known and n != ALL) if args.step else ()
    named = Ask(tuple(n for n in ask.names if n not in absent), ask.scope)
    if wrong := problems(cfg, named):
        out("factory verify: " + "; ".join(wrong))
        return 2
    if not cfg.explicit >= {"verify.commands"}:
        out("factory verify: .factory.toml states no [verify] commands: say how a change is proven here")
        return 1
    against = args.base or cfg.default_branch
    got = lenses.diff(cfg.root, against, work_tree=True)
    changed = got[0] if got else None
    base = (lenses.base(cfg.root, against) or "") if got else ""
    if changed is None:
        out(f"cannot tell what changed against {against}: every tier runs whole")
    planned = plan(cfg, named, changed) if named.names or not absent else []
    if args.list:
        for p in planned:
            out(f"{p.tier.name}: " + ("; ".join(p.commands) if p.commands else f"not run: {p.why}"))
        return 0
    scope = ALL if changed is None else ask.scope
    step = Path(folder) if args.step else None
    env = {**runenv.with_tools(cfg, cfg.root, dict(os.environ)), SCOPE: scope, BASE: base}
    ends = [run_tier(cfg, p, scope, env, step, out) for p in planned if p.commands]
    code = next((r.code for e in ends for r in e.ran if r.code), 0)
    if step is not None:
        (step / KEPT).write_text(record(ask, against, changed, planned, ends, step, absent))
        out((step / KEPT).read_text())  # the record last: the step's ending, in the build's re-entry files, names the failing tests
        if not code and (missing := unwritten(ends, step)):
            out(f"did not write {', '.join(missing)}")
            return 1
    first = first_failure(ends, step) if code else ""
    out(f"passes: {len(ends)} tier{'s' if len(ends) != 1 else ''}" if not code else
        f"FAILS: {', '.join(e.planned.tier.name for e in ends if not e.passed)}" + (f": {first}" if first else ""))
    return 128 - code if code < 0 else code  # a command a signal ended: as a shell says it (causes.stopped reads it)
