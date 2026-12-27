"""The project's own gate: one owner of which commands prove a change here. Standard library only.

`[verify] commands` are the gate; `[[verify.tier]]` are the tests that go with each path, which run when the change touches
a path they declare (a path no tier declares runs every tier). The flow's verify step and the
agent that builds a change ask the same function, so what an agent proved while building is what the flow then proves:

    factory verify [--base BRANCH] [--list] [--no-tiers]   run the gate for this branch's change (--list: say what it
                                                           would run; --no-tiers: `[verify] commands` only)

When the change cannot be known (git cannot tell), every tier runs: a tier is never skipped for want of information.

`--no-tiers` is what a build step runs after its agent, before the PR: the gate the project states for every change, and
no tier. The tiers' tests are the checks on the pull request (CI), which runs them once, on clean machines.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import config as config_mod
from . import causes, lenses, runenv


def commands(cfg: config_mod.Config, changed: list[str] | None, every: bool = False,
             base: list[str] | None = None) -> list[str]:
    """The gate's commands (`base`, else `[verify] commands`), then those of each tier the change touches, each once. `changed`
    None means unknown: every tier. `every`: every tier whatever changed (a health check), and all of each: its commands are
    told so (`told`), so one that narrows what it runs from the change (the evals tier's) runs all it has."""
    found = list(cfg.verify if base is None else base)
    tiers = cfg.verify_tiers if (every or changed is None) else config_mod.tiers_for(cfg, changed)
    for tier in tiers:
        found += [c for c in tier.commands if c not in found]
    return found


def named(cfg: config_mod.Config, changed: list[str] | None, names: list[str]) -> list[str]:
    """The commands of the tiers `names` the change touches by their own paths, and nothing else: no gate, no other tier
    (a step that runs a tier no other step runs, such as one the CI never runs). `changed` None means unknown: each of
    them runs. A name the project has no tier for names nothing."""
    found: list[str] = []
    for tier in _touched(cfg, changed, names):
        found += [c for c in tier.commands if c not in found]
    return found


def _touched(cfg: config_mod.Config, changed: list[str] | None, names: list[str]) -> list[config_mod.Tier]:
    return [t for t in cfg.verify_tiers if t.name in names
            and (changed is None or any(config_mod.glob_match(c, g) for c in changed for g in t.when))]


KEPT = "tiers.md"  # what a step that names its tiers keeps: which ran and how they ended, or why none did
TIER = "FACTORY_TIER"  # set for each command of a tier a step names: the tier it is one of
EVERY = "FACTORY_EVERY_TIER"  # set for each tier's command when a step asks every tier whatever changed: run all it has
TOLD = (TIER, EVERY)  # every name `told` sets: a test run clears each (tests/isolation.py, held by tests/test_isolation.py)
NOTHING = "ran-nothing"  # `<tier>.ran-nothing` in the step's folder: the tier's command found nothing of its own to run


def ran_nothing(why: str, env: dict[str, str] | None = None) -> None:
    """A tier's command says it found nothing of its own to run (`why`, one line): in a step that names its tier, a file
    beside its result, which then is not asked for (`unwritten`), and the record shows why. Outside such a step
    (by hand, CI) there is no step to tell: nothing is written."""
    env = os.environ if env is None else env
    if env.get(TIER) and env.get("FACTORY_OUT"):
        (Path(env["FACTORY_OUT"]) / f"{env[TIER]}.{NOTHING}").write_text(why.strip() + "\n")


def told(cfg: config_mod.Config, names: list[str], every: bool) -> dict[str, dict[str, str]]:
    """What a step tells each tier's command, as its environment: for the tiers it names (`names`), the first of them the
    command belongs to (`TIER`); when it asks every tier whatever changed (`every`, as `commands` takes it), that it is
    asked for all it has (`EVERY`). A command it tells nothing is not in it."""
    found: dict[str, dict[str, str]] = {}
    for tier in cfg.verify_tiers:
        for command in tier.commands:
            if tier.name in names:
                found.setdefault(command, {TIER: tier.name})
            elif every:
                found.setdefault(command, {EVERY: "1"})
    return found


def _nothing(out: Path, tier: str) -> str | None:
    """Why the tier's command said it found nothing to run (`ran_nothing`), or None when it did not say so."""
    try:
        return (out / f"{tier}.{NOTHING}").read_text().strip()
    except OSError:
        return None


def record(cfg: config_mod.Config, changed: list[str] | None, names: list[str], results: list[dict], out: Path,
           fold: Callable[[str], list[str]]) -> str:
    """The record of a step that ran the tiers `names` (`named`), for a later step and the person: a view, with what it
    shows kept whole in the step's folder `out`. Per tier whether it ran, each command's end (`results`:
    `flow.run_action`'s, by command, each with its whole output's file) and, for one that failed, what `fold` takes
    of its output (the first failure first); a tier's typed result (`result`), every case of it; a tier that did not
    run, why; one whose command found nothing of its own to run, why it said so (`ran_nothing`), in place of its result.
    Results stop at the first failure: a command after it is "not reached"."""
    from . import evalresult

    ran = {t.name for t in _touched(cfg, changed, names)}
    by = {r["name"]: r for r in results}
    lines = [f"Tiers asked for: {', '.join(names)}."]
    if not results:
        lines.append("Nothing ran: this change selects no command of the tiers asked for.")
    for name in names:
        tier = next((t for t in cfg.verify_tiers if t.name == name), None)
        if tier is None:
            lines.append(f"- {name}: not run, the project has no tier of that name")
        elif name not in ran:
            lines.append(f"- {name}: not run, the change touches none of its paths ({', '.join(tier.when)})")
        else:
            lines.append(f"- {name}: ran" + ("" if changed is not None else " (git could not tell what changed)"))
            for command in tier.commands:
                got = by.get(command)
                if got is None:
                    lines.append(f"  - `{command}`: not reached, an earlier command failed")
                    continue
                end = "passed" if got["code"] == 0 else f"failed ({causes.said(got['code'])})"
                whole = Path(got["log"]) if got.get("log") else None
                lines.append(f"  - `{command}`: {end} in {got['seconds']:.0f} s"
                             + (f"; its whole output: {whole.name}" if whole else ""))
                if got["code"] != 0 and whole is not None and not tier.result:
                    with contextlib.suppress(OSError):
                        lines += [f"    {line}" for line in fold(whole.read_text())]
            if (why := _nothing(out, name)) is not None:
                lines.append(f"  - it found nothing of its own to run: {why}")
            elif tier.result:
                lines += _result(tier.result, out, evalresult)
    return "\n".join(lines) + "\n"


def _result(name: str, out: Path, reader: Any) -> list[str]:
    """A tier's typed result, as the record shows it: kept whole beside it, and every case of it read."""
    path = out / name
    if not path.exists():
        return [f"  - its result: {name} was not written"]
    got = reader.read(path)
    if got is None:
        return [f"  - its result: kept whole as {name}; its shape is not one the factory reads"]
    return [f"  - its result, kept whole as {name}:", *(f"    {line}" if line else "" for line in reader.lines(got))]


def unwritten(cfg: config_mod.Config, changed: list[str] | None, names: list[str], out: Path) -> list[str]:
    """The typed results (`result`) of the tiers that ran which their commands did not write in the step's folder, but
    for a tier whose command said it found nothing to run (`ran_nothing`)."""
    return [t.result for t in _touched(cfg, changed, names)
            if t.result and not (out / t.result).exists() and _nothing(out, t.name) is None]


def changed(cfg: config_mod.Config, branch: str) -> list[str] | None:
    """What the checkout's branch changed against `branch`, or None when git cannot tell."""
    got = lenses.diff(cfg.root, branch)
    return got[0] if got else None


def main(argv: list[str], cfg: config_mod.Config, out: Callable[[str], None] = print) -> int:
    ap = argparse.ArgumentParser(prog="factory verify", description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", default=cfg.default_branch, help="the branch the change is measured against (default: the default branch)")
    ap.add_argument("--list", action="store_true", help="say what would run and run nothing")
    ap.add_argument("--no-tiers", action="store_true", help="only [verify] commands, the gate every change passes: no tier's "
                                                            "tests (a build's check before its PR)")
    args = ap.parse_args(argv)
    paths = [] if args.no_tiers else changed(cfg, args.base)  # no tier is asked for, so what changed is not asked either
    todo = list(cfg.verify) if args.no_tiers else commands(cfg, paths)
    if not cfg.explicit >= {"verify.commands"}:
        out("factory verify: .factory.toml states no [verify] commands: say how a change is proven here")
        return 1
    if paths is None:
        out(f"cannot tell what changed against {args.base}: every tier runs")
    if args.list:
        for line in todo:
            out(line)
        return 0
    env = runenv.with_tools(cfg, cfg.root, dict(os.environ))
    for line in todo:
        out(f"$ {line}")
        done = subprocess.run(line, shell=True, cwd=cfg.root, env=env)
        if done.returncode:
            out(f"FAILS ({done.returncode}): {line}")
            return done.returncode
    out(f"passes: {len(todo)} command{'s' if len(todo) != 1 else ''}")
    return 0
