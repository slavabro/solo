"""The writes a session can make to the project's tracker with the tracker's own client, and how the hook routes them:
a write a kind's table knows has its client's word replaced by the kind's route (GitHub: `factory gh`, the catalog's
gh.run), so it is a flow run with a record. Nothing else of the command changes. This part names no tracker.

Which writes a client makes is the tracker kind's fact: one module per kind beside this one, named as the port
registers the kind (`github` → around/github.py), with the words a write starts with (`SHAPE`), its client's name
(`CLIENT`), the variables that point the client at another place or identity (`ENVIRONMENT`), the face and action
that run a routed call (`ROUTE`, `ACTION`), its rows (`WRITES`), the calls in a simple command (`calls`), what one call
writes (`found`), whether that lands in the project's tracker (`ours`: True, False, or the one line that refuses a
write the kind will not guess the place of, a call that names none) and the step's check (`refuses`, against the adapter's own place, with the adapter's `places`
for what only the tracker resolves). Running the client and reading the tracker are the adapter's (port.Client). A
kind with no module has none the hook knows.
A routed line is allowed when it is that one call and nothing else, and the call names what it changes in its words;
any other line, and a call that names it only by IDs the step resolves (`Found.opaque`), is rewritten and asked, so
the session's own permission checks judge it. A line with a write `ours` refuses is denied with that line, never
rewritten or allowed, whatever else the call holds: with a flag whose value is in the same word (`Call.attached`), the
line also says to give each flag's value as its own word. Only literal text in a quote is no call: a call in a command
substitution (`$( … )`, a backtick) runs even inside double quotes, so it is judged as any other. A call the hook
routes is left as typed, with a line of context, when the route could not run it as the caller meant: as literal text
in a quote, after a change of folder, with the client's environment set, with a flag whose value is in the same word
(which the kind does not read), or with no engine on the machine to run it.
Imported by the hook and by the `gh.run` step: no adapter, no config, standard library only; it starts no process.
tests/test_trackerwrites.py holds each module to a registered kind, each row's action to the catalog and each row's
command to the CLI's parser.
"""

from __future__ import annotations

import importlib
import importlib.util
import pkgutil
import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import ModuleType
from typing import Any

from ...agentresult import LEAD, blank_heredocs, command_spans

_QUOTED_LEAD = re.compile(r"\s-c\s+['\"]\s*$")  # the quote after `sh -c`: what the quote holds is a command
_MOVES = re.compile(LEAD + r"(?:cd|pushd|popd)\b")  # a simple command that changes the shell's folder
_ASSIGNS = re.compile(r"(?<![\w$])([A-Za-z_]\w*)=")  # `NAME=` as the shell sets a variable
_DATA_HEREDOC = re.compile(r"<<-?\s*(['\"])\w+\1")  # a heredoc whose end word is quoted: its body is never expanded

QUOTED = "it is literal text inside a quoted string"
MOVED = "it follows a change of folder on the same line, and the route runs it from the session's folder"
ATTACHED = "it holds `{}`, a flag with its value in the same word, which is not read here: give each flag's value as its own word"
ATTACHED_REFUSED = ("{}, and give each flag's value as its own word (`{}` holds one in the same word, which is "
                    "not read here)")
NO_ENGINE = "this machine has no engine to run it (`factory engine install`), so it is not recorded until it has one"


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
    target: str  # the tracker the command names (GitHub: owner/name); "" when it names none, which the hook refuses
    # (`ours`): the step would run it in the tracker's own (the adapter's place, which the client is given; GitHub: as
    # GH_REPO), not where the client as typed would take it; the folder is only where the client runs
    host: str = ""  # the host the command names; "" when it names none: the tracker's own
    opaque: bool = False  # what it changes is named by IDs only the step resolves (`refuses`): asked, never allowed


@dataclass(frozen=True)
class Call:
    at: int  # where the client's word starts in the simple command
    size: int  # its length (`gh`, or a path to it)
    words: tuple[str, ...]  # the arguments after it, less the repo flag and any word `attached` names
    repo: str | None  # the value of the call's own repo flag as given ("" when it has none), None for no such flag
    attached: str = ""  # its first flag with the value in the same word (`-Rx`): not read, so a call that names no repo
    # is refused saying so, and one that names the tracker's is left as typed


@dataclass(frozen=True)
class Routed:
    command: str  # the command to run: the original with each routed client word replaced
    found: tuple[Found, ...]  # each write routed
    left: tuple[tuple[Found, str], ...] = ()  # each write left as typed, and why
    client: str = ""  # the kind's CLIENT
    route: str = ""  # the kind's ROUTE
    action: str = ""  # the kind's ACTION
    whole: bool = False  # the line is the one routed call and nothing else, and not opaque: allowed; else asked
    refused: tuple[tuple[Found, str], ...] = ()  # each write the kind's `ours` refuses, and its one line: the line is
    # denied, never rewritten or allowed

    @property
    def changed(self) -> bool:
        return bool(self.found) and not self.refused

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
        for hit, why in dict.fromkeys(self.left):
            said.append(f"factory: a write ({hit.write.what}) was left as typed and is not recorded: {why}. "
                        f"`{self.route} …` runs it as a flow run with its record.")
        return " ".join(said)


def kind_module(kind: str) -> ModuleType | None:
    """The module of the tracker kind's writes; None when the kind has none the hook knows."""
    name = f"{__name__}.{kind}"
    return importlib.import_module(name) if kind.isidentifier() and importlib.util.find_spec(name) else None


def kind_modules() -> list[ModuleType]:
    """Every kind's module beside this one."""
    return [importlib.import_module(f"{__name__}.{m.name}") for m in pkgutil.iter_modules(__path__)]


def _literal(before: str) -> bool:
    """Whether a word after this text is literal text in a quote, which the shell never runs: the text leaves a single
    or double quote open, and no command substitution (`$( … )`, a backtick) opened inside it, where a command runs
    even inside double quotes. The quote of `sh -c` holds a command."""
    if _QUOTED_LEAD.search(before):
        return False
    stack, escaped, i = [""], False, 0  # each open context: "" or "(" or "`" runs commands; "'" or '"' is a quote
    while i < len(before):
        ch, top = before[i], stack[-1]
        closes = (top == "'" and ch == "'") or (top == '"' and ch == '"' and not escaped) \
            or (top == "`" and ch == "`" and not escaped) or (top == "(" and ch == ")" and not escaped)
        if escaped:
            escaped = False
        elif closes:
            stack.pop()
        elif top == "'":
            pass
        elif ch == "\\":
            escaped = True
        elif ch == "$" and before[i + 1:i + 2] == "(":
            stack.append("(")
            i += 1
        elif ch == "`" or (top != '"' and ch in "'\"("):
            stack.append(ch)
        i += 1
    return stack[-1] in ("'", '"')


def _plain(command: str) -> bool:
    """Whether the line runs nothing but its words: no expansion (`$`, a backtick), no redirection, subshell, pipe,
    background or list, outside single quotes. A heredoc whose end word is quoted is data and passes."""
    text, quote, escaped = _DATA_HEREDOC.sub(lambda m: " " * len(m[0]), blank_heredocs(command)), "", False
    for ch in text:
        if escaped:
            escaped = False
        elif quote == "'":
            quote = "" if ch == "'" else quote
        elif ch == "\\":
            escaped = True
        elif ch in "$`":
            return False
        elif quote:
            quote = "" if ch == '"' else quote
        elif ch in "'\"":
            quote = ch
        elif ch in ";&|<>()":
            return False
    return not quote


def route(command: str, kind: str, tracker: Mapping[str, Any], cwd: str, environ: Mapping[str, str] | None = None,
          runnable: bool = True) -> Routed | None:
    """The command with each tracker write of the kind's client routed through the kind's route; None when it has none.
    `environ` is the caller's environment (the client's own variables there leave every call as typed); `runnable`,
    whether this machine can run the route (no: every call is left as typed)."""
    module = kind_module(kind)
    if module is None:
        return None
    blanked = blank_heredocs(command)
    spans = command_spans(command)
    exported = [n for n in module.ENVIRONMENT if (environ or {}).get(n)]
    sites, found, left, refused, moved = [], [], [], [], False
    for offset, part in spans:
        for call in module.calls(part):
            hit = module.found(call.words, call.repo)
            where = module.ours(hit, tracker, cwd) if hit is not None else False
            if hit is None or where is False:
                continue
            at = offset + call.at
            literal = _literal(blanked[:at])  # text in a quote, which never runs: no call
            if isinstance(where, str) and not literal:  # refused, whatever else the call holds
                refused.append((hit, ATTACHED_REFUSED.format(where, call.attached) if call.attached else where))
                continue
            named = [*exported, *(n for n in module.ENVIRONMENT if n in _ASSIGNS.findall(command[:at]))]
            why = (QUOTED if literal else ATTACHED.format(call.attached) if call.attached else MOVED if moved
                   else f"it runs with {', '.join(dict.fromkeys(named))} set, which points {module.CLIENT} at another "
                        f"place or identity than the one the route runs it as" if named
                   else NO_ENGINE if not runnable else "")
            if why:
                left.append((hit, why))
            else:
                sites.append((at, call.size))
                found.append(hit)
        moved = moved or bool(_MOVES.search(part))
    if not found and not left and not refused:
        return None
    out = command
    for at, size in reversed(sites):
        out = out[:at] + module.ROUTE + out[at + size:]
    whole = (len(spans) == 1 and len(sites) == 1 and sites[0][0] == spans[0][0] and _plain(command)
             and not any(hit.opaque for hit in found))
    return Routed(out, tuple(found), tuple(left), module.CLIENT, module.ROUTE, module.ACTION, whole, tuple(refused))


def answer(routed: Routed, tool_input: Mapping[str, Any]) -> dict[str, Any]:
    """The PreToolUse answer: the whole tool input with the new command, and what ran as what, in context. A line that
    is the one routed call is allowed; any other, or an opaque call, is asked, so the session's permission checks
    judge all of it. A line with a refused write is denied with the refusal's one line, and nothing is rewritten."""
    if routed.refused:
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": "; ".join(dict.fromkeys(w for _, w in routed.refused))}}
    out: dict[str, Any] = {"hookEventName": "PreToolUse", "additionalContext": routed.context()}
    if routed.changed:
        why = f"the factory runs a {routed.client} write to the project's tracker as a flow run ({routed.action})"
        rest = ("what it changes is checked only when it runs" if any(hit.opaque for hit in routed.found)
                else "the rest of the line is")
        out |= {"permissionDecision": "allow" if routed.whole else "ask",
                "permissionDecisionReason": why if routed.whole else f"{why}; {rest} yours to allow",
                "updatedInput": {**tool_input, "command": routed.command}}
    return {"hookSpecificOutput": out}
