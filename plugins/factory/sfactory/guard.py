"""PreToolUse guard for an agent's work inside a factory run: refuse the few actions it must never take, whatever the
permission mode or allowlist says. The git and GitHub rules hold in unattended runs (the runner set FACTORY_RUN), which
fail closed (any error blocks). The full test suite (suite.py) is refused in any agent step, unattended or driven by a
chat that has the step open. The guard's own failure never stops an ordinary session.

In every session of a managed repo (`.factory.toml` at its checkout root), outside a run, a `gh` write to the project's
tracker is routed through `factory gh` (the catalog's gh.run, a flow run with its record): the hook answers with the
same command, its `gh` word replaced, allowed when it is the line's one command and asked otherwise (tasks/around/).
A write that names no repo is denied with the one line that says which to name. With no engine on the machine to run it, the write runs as typed, with a line saying it is not recorded. Reads and every
other command pass with no output, and so does every `gh` command in a repo the factory does not manage. The rules for an agent in a run stay as they are.

Blocked: changing what lands (the lane's CLI, a pull request's merge, labels, state or branch; REST and GraphQL merges), pushing / force-pushing / deleting the default branch, pushing
or deleting the config branch (a settings or flow change run's writer commits there), pushing HEAD from anything but a
factory/* branch (or from the config branch), starting a config change (`factory sdlc set|init --pr`, `factory config
revert|move`), write calls through `gh api`, repo and secret changes, `find -exec`.
Exit 2 with a reason blocks the tool call (Claude Code hook contract).
"""

from __future__ import annotations

import functools
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from . import confighome, suite
from .agentresult import LEAD

# git's global options may sit between `git` and the subcommand: `git -C dir push`, `git -c k=v push`.
GIT = r"\bgit(?:\s+(?:-C\s+\S+|-c\s+\S+|--git-dir[= ]\S+|--work-tree[= ]\S+|--no-pager|-P|--bare))*\s+"
GH = r"\bgh(?:\s+(?:-R\s+\S+|--repo[= ]\S+))*\s+"
# What changes what lands is the flow's script steps' to do, never an agent's: the lane's whole CLI (`factory pr`, and its
# module run directly) and the forge's writes to a pull request: merging it, marking it ready, editing its labels, body
# or base, closing or reopening it, opening one (a label on it puts it in the lane), reverting it, moving its branch.
# An agent opens its run's pull request with `factory step open-pr`, which opens it held.
PR_WRITES = ("merge", "ready", "edit", "close", "reopen", "create", "revert", "update-branch")
LANDS = "what lands is the flow's to change (its queue, landed and lane steps), never an agent step's"
# Matched where a command starts (a simple command, a subshell, `sh -c '...'`; after any VAR=value), so a commit message
# that names one is not refused: the factory's CLI however it is started (`factory [--repo DIR] pr`, `python3 -m
# sfactory pr`, the module itself) and gh.
# (agentresult.LEAD says where a command starts.)
LANDING = (re.compile(LEAD + r"(?:factory|\S*python\S*\s+-m\s+sfactory)(?:\s+--repo[= ]\S+)?\s+pr\b"),
           re.compile(LEAD + r"\S*python\S*\s+-m\s+sfactory\.merge\b"),
           re.compile(LEAD + GH.removeprefix(r"\b") + r"pr\s+(?:" + "|".join(map(re.escape, PR_WRITES)) + r")\b"))
CONFIG = f"{confighome.BRANCH} changes by a settings or flow change run, never by an agent step"
# What starts a change of the live config (a flow edit published with `--pr`, an undo, the move) is a person's, never an
# agent step's: matched where a command starts, as LANDING is.
CONFIG_WRITES = (re.compile(LEAD + r"(?:factory|\S*python\S*\s+-m\s+sfactory)(?:\s+--repo[= ]\S+)?\s+sdlc\s+"
                            r"(?:set|init)\b[^|;&]*\s--pr\b"),
                 re.compile(LEAD + r"(?:factory|\S*python\S*\s+-m\s+sfactory)(?:\s+--repo[= ]\S+)?\s+config\s+"
                            r"(?:revert|move)\b"))


def rules(default_branch: str) -> list[tuple[re.Pattern, str]]:
    b = re.escape(default_branch)
    c = re.escape(confighome.BRANCH)
    return [
        (re.compile(GH + r"api\b[^|;&]*(-X|--method)\s*['\"]?(POST|PUT|PATCH|DELETE)", re.I), "gh api is read-only in a factory run"),
        (re.compile(GH + r"api\b[^|;&]*/(merges?|pulls/\d+/merge)\b"), "merging is the repo's gate's job"),
        (re.compile(GH + r"api\s+graphql\b[^|;&]*(mutation|merge|automerge)", re.I), "gh api graphql is read-only in a factory run"),
        (re.compile(GH + r"(repo|secret|ruleset|variable|auth)\s"), "repo settings, secrets and auth are out of scope"),
        (re.compile(GIT + r"push\b[^|;&]*(\s--force\b|\s-f\b|\s--force-with-lease\b|\s--delete\b|\s-d\b|\s\+|\s--mirror\b|\s--all\b)"),
         "no force pushes, remote deletes or bulk pushes"),
        (re.compile(GIT + rf"push\b[^|;&]*(\s|:|/){b}(\s|$|[;&|])"), f"never push {default_branch}; open a PR"),
        (re.compile(GIT + rf"push\b[^|;&]*{c}(\s|$|[;&|])"), CONFIG),
        (re.compile(GIT + r"push(\s+-u)?(\s+origin)?\s*($|[;&|])"), "push a named factory/* branch explicitly"),
        (re.compile(r"\bfind\b[^|;&]*\s-(exec|execdir|ok|okdir|delete)\b"), "find may only list files in a factory run"),
    ]


HEAD_PUSH = re.compile(GIT + r"push\b[^|;&]*\sHEAD(\s|$|[;&|])")


def check(command: str, default_branch: str, cwd: str | None = None) -> str | None:
    from .agentresult import simple_commands

    parts = simple_commands(command)
    if any(rx.search(part) for part in parts for rx in LANDING):
        return LANDS
    if any(rx.search(part) for part in parts for rx in CONFIG_WRITES):
        return CONFIG
    for rx, why in rules(default_branch):
        if rx.search(command):
            return why
    if HEAD_PUSH.search(command):
        branch = subprocess.run(
            ["git", "symbolic-ref", "--short", "-q", "HEAD"], cwd=cwd or None, capture_output=True, text=True
        ).stdout.strip()
        if branch == confighome.BRANCH:
            return CONFIG
        if not branch.startswith("factory/"):
            return f"HEAD is {branch or 'unknown'}, not a factory/* branch"
    return None


def _root(cwd: str) -> Path:
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd or None, capture_output=True, text=True)
    return Path(top.stdout.strip() or cwd or ".")


def agent_step(event: dict) -> tuple[str, Path] | None:
    """(flow run id, the checkout) when this tool call is an agent's inside a flow run, else None. Only an agent's
    calls reach this hook: unattended, the run says so in its environment; a chat that drives a run has that run's
    agent step open."""
    if os.environ.get("FACTORY_RUN"):
        return os.environ.get("FACTORY_FLOW_RUN", ""), _root(event.get("cwd", ""))
    from . import runlog

    run = runlog.driven(event.get("session_id") or "")
    return (run.id, Path(run.root)) if run else None


def full_suite(event: dict, command: str) -> str | None:
    """Why an agent step may not run `command`, or None."""
    found = agent_step(event)
    if found is None:
        return None
    from . import config, gate

    run, root = found
    cfg = config.governing(root, run=run)  # the run's rules, not the ones the agent may be editing
    if command.strip() in cfg.agent_sandbox.must_run:  # the sandbox probe's own commands
        return None
    listed = [*gate.commands(cfg, None, every=True), *cfg.upgrade.deprecation_check]
    if not suite.full_run(command, listed):
        return None
    if os.environ.get("FACTORY_RUN"):
        return suite.REFUSED
    return (f"{suite.REFUSED}. This chat has an agent step of flow run {run} open: end the step, or end the run with "
            f"`factory sdlc run stop {run}`, and this chat runs what it likes again")


@functools.cache
def tracker_shape() -> re.Pattern:
    """What a write to any tracker kind starts with: every kind's SHAPE (tasks/around/<kind>.py) as one pattern."""
    from .tasks import around

    return re.compile("|".join(f"(?:{m.SHAPE.pattern})" for m in around.kind_modules()))


def tracker_route(command: str, cwd: str | None):  # -> tasks.around.Routed | None
    """The command with a write to the project's tracker routed through its kind's route, or None. A repo with no
    `.factory.toml`, or a project with no tracker kept through the factory, is not the hook's. With no engine on this
    machine the route could not run, so each write is left as typed, with a line saying so."""
    if not tracker_shape().search(command):
        return None  # the cheap match first: no file read, no parsing
    from . import enginehome, projectfacts
    from .tasks import around

    managed = projectfacts.load(cwd)
    if managed is None or not managed.tracker_kind:
        return None
    return around.route(command, managed.tracker_kind, managed.tracker, str(cwd or managed.root), os.environ,
                        runnable=enginehome.installed())


def main() -> int:
    unattended = bool(os.environ.get("FACTORY_RUN"))
    routed = None
    try:
        event = json.load(sys.stdin)
        if event.get("tool_name") not in ("Bash", "Monitor"):
            return 0
        tool_input = event.get("tool_input") or {}
        command = tool_input.get("command", "")
        why = check(command, os.environ.get("FACTORY_DEFAULT_BRANCH", "main"), event.get("cwd")) if unattended else None
        why = why or full_suite(event, command)
        if not why and not unattended:
            try:
                routed = tracker_route(command, event.get("cwd"))
            except Exception:
                routed = None  # the route's own failure: the command runs as typed
    except Exception as exc:
        if not unattended:
            return 0  # an ordinary session is never stopped by the guard's own failure
        print(f"factory guard: could not check the command ({exc}); blocked", file=sys.stderr)
        return 2
    if why:
        print(f"factory guard: blocked `{command[:120]}` — {why}", file=sys.stderr)
        return 2
    if routed is not None:
        from .tasks import around

        print(json.dumps(around.answer(routed, tool_input)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
