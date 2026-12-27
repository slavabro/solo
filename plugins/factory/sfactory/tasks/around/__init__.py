"""The writes a session can make to the project's tracker with the tracker's own client, and how the hook routes them:
a write a kind's table knows has its client's word replaced by the kind's route (GitHub: `factory gh`, the catalog's
gh.run), so it is a flow run with a record. Nothing else of the command changes. This part names no tracker.

Which writes a client makes is the tracker kind's fact: one module per kind beside this one, named as the port
registers the kind (`github` → around/github.py), with the words a write starts with (`SHAPE`), its client's name
(`CLIENT`), the face and action that run a routed call (`ROUTE`, `ACTION`), its rows (`WRITES`), the calls in a simple
command (`calls`), what one call writes (`found`), whether that lands in the project's tracker (`ours`) and the step's
check (`refuses`). Running the client is the adapter's (port.Client). A kind with no module has none the hook knows.
Imported by the hook (after its cheap match) and by the `gh.run` step: no adapter, no config, standard library only.
tests/test_trackerwrites.py holds each module to a registered kind, each row's action to the catalog and each row's
command to the CLI's parser.
"""

from __future__ import annotations

import importlib
import importlib.util
import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from types import ModuleType
from typing import Any

from ...agentresult import blank_heredocs, command_spans

_QUOTED_LEAD = re.compile(r"\s-c\s+['\"]\s*$")  # the quote after `sh -c`: what the quote holds is a command


@dataclass(frozen=True)
class Write:
    what: str  # the write, in words ("close an issue as not planned")
    action: str  # the catalog action that is the same change; "" when the factory has none yet
    command: str  # the factory command, `{key}` the task the write named (KEY when it named none); parses as typed
    note: str = ""  # words after the command, `{key}` as above


@dataclass(frozen=True)
class Found:
    write: Write
    key: str  # the task the command names, or "KEY"
    target: str  # the tracker the command names (GitHub: owner/name); "" when it names none: the checkout's own


@dataclass(frozen=True)
class Call:
    at: int  # where the client's word starts in the simple command
    size: int  # its length (`gh`, or a path to it)
    words: tuple[str, ...]  # the arguments after it, less the repo flag
    repo: str  # the repo the call's own flag names, "" for none


@dataclass(frozen=True)
class Routed:
    command: str  # the command to run: the original with each routed client word replaced
    found: tuple[Found, ...]  # each write routed
    left: tuple[Found, ...] = ()  # writes seen where a word may not be changed (inside a quoted string)
    client: str = ""  # the kind's CLIENT
    route: str = ""  # the kind's ROUTE
    action: str = ""  # the kind's ACTION

    @property
    def changed(self) -> bool:
        return bool(self.found)

    def context(self) -> str:
        said = []
        for hit in dict.fromkeys(self.found):
            row = hit.write
            command = row.command.replace("{key}", hit.key)
            typed = (f" The same change, typed, on any tracker: `{command}` ({row.action})." if row.action
                     else f" No typed action does this yet; the nearest: `{command}`.")
            note = f" ({row.note.replace('{key}', hit.key)})" if row.note else ""
            said.append(f"factory: this write ({row.what}) ran as `{self.route} …`, a flow run with its record "
                        f"({self.action}).{typed}{note}")
        for hit in dict.fromkeys(self.left):
            said.append(f"factory: a write ({hit.write.what}) sits inside a quoted string and was left as typed: run it "
                        f"as `{self.route} …` to have it recorded.")
        return " ".join(said)


def kind_module(kind: str) -> ModuleType | None:
    """The module of the tracker kind's writes; None when the kind has none the hook knows."""
    name = f"{__name__}.{kind}"
    return importlib.import_module(name) if kind.isidentifier() and importlib.util.find_spec(name) else None


def _outside_quotes(before: str) -> bool:
    """Whether the text before a word leaves no quote open, or ends in the quote of `sh -c`."""
    if _QUOTED_LEAD.search(before):
        return True
    try:
        shlex.split(before)
    except ValueError:
        return False
    return True


def route(command: str, kind: str, tracker: Mapping[str, Any], cwd: str) -> Routed | None:
    """The command with each tracker write of the kind's client routed through the kind's route; None when it has none."""
    module = kind_module(kind)
    if module is None:
        return None
    blanked = blank_heredocs(command)
    sites, found, left = [], [], []
    for offset, part in command_spans(command):
        for call in module.calls(part):
            hit = module.found(call.words, call.repo)
            if hit is None or not module.ours(hit, tracker, cwd):
                continue
            at = offset + call.at
            if _outside_quotes(blanked[:at]):
                sites.append((at, call.size))
                found.append(hit)
            else:
                left.append(hit)
    if not found and not left:
        return None
    out = command
    for at, size in reversed(sites):
        out = out[:at] + module.ROUTE + out[at + size:]
    return Routed(out, tuple(found), tuple(left), module.CLIENT, module.ROUTE, module.ACTION)


def answer(routed: Routed, tool_input: Mapping[str, Any]) -> dict[str, Any]:
    """The PreToolUse answer: the whole tool input with the new command, allowed, and what ran as what, in context."""
    out: dict[str, Any] = {"hookEventName": "PreToolUse", "additionalContext": routed.context()}
    if routed.changed:
        out |= {"permissionDecision": "allow",
                "permissionDecisionReason": f"the factory runs a {routed.client} write to the project's tracker as a "
                                            f"flow run ({routed.action})",
                "updatedInput": {**tool_input, "command": routed.command}}
    return {"hookSpecificOutput": out}
