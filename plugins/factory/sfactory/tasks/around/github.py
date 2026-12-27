"""`gh` and the writes it makes to GitHub Issues, the tracker tasks/providers/github.py keeps (tasks/around/__init__.py
says what a kind's module holds).

Each row: the write, the catalog action that is the same change, the factory command that runs it, and the `gh`
subcommands, `gh api` paths and GraphQL mutations that make it. Reads (`gh issue list|view|status`, `gh pr …`, a GET)
are in no row; nor are `gh pr comment`, GraphQL `addComment` and the Labelable mutations, which reach pull requests.
The table decides whether a call is a tracker write (to route it, or to let `gh.run` run it); it reads a flag only to
classify a call (its repo, its method, a close's reason) and never builds or changes one. Running `gh` is the adapter's
(providers/github.py `client`, through sfactory/gh.py, which alone says whom gh acts as).
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ...agentresult import LEAD
from . import Call, Found, Write

CLIENT = "gh"
SHAPE = re.compile(r"\bgh\s+(?:issue|api|label|-R|--repo)\b")  # what a write starts with; guard.TRACKER_SHAPE and
# hooks.json's prefilter are literal copies, which tests/test_trackerwrites.py holds to it
ROUTE = "factory gh"  # the face that runs a routed call (tasks/gh.py)
ACTION = "gh.run"  # the catalog action it starts
BODY_FLAGS = {"-f", "-F", "--field", "--raw-field", "--input"}  # given with no method, `gh api` sends POST
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
REPO = r"repos/[^/]+/[^/]+/"


@dataclass(frozen=True)
class GhWrite(Write):
    gh: tuple[str, ...] = ()  # `gh <a> <b>` subcommands that make it
    api: str = ""  # a regex on the `gh api` path (no leading slash) that makes it
    methods: frozenset[str] = WRITE_METHODS
    graphql: tuple[str, ...] = ()  # the mutations that make it
    reason: str = ""  # only when closed with this reason (`--reason`, GraphQL `stateReason`); "" for any


WRITES: tuple[GhWrite, ...] = (
    GhWrite("create an issue", "task.create", 'factory task new --title "…" --body-file F --blocked-by A,B',
            gh=("issue create",), api=REPO + "issues", methods=frozenset({"POST"}), graphql=("createIssue",)),
    GhWrite("change an issue", "task.update", 'factory task change {key} --title "…" --body-file F --blocked-by A,B',
            gh=("issue edit",), api=REPO + r"issues/\d+(/labels(/.*)?)?", graphql=("updateIssue",)),
    GhWrite("link issues as blocked-by", "task.update", "factory task change {key} --blocked-by A,B",
            api=REPO + r"issues/\d+/dependencies/blocked_by(/.*)?", graphql=("addBlockedBy", "removeBlockedBy")),
    GhWrite("close an issue as not planned", "task.drop", 'factory task drop {key} --reason "…"',
            gh=("issue close",), graphql=("closeIssue",), reason="not planned"),
    GhWrite("close an issue as completed", "", "factory task show {key}",
            note="a task is done when the pull request that says `Closes #{key}` merges",
            gh=("issue close",), graphql=("closeIssue",)),
    GhWrite("comment on an issue", "task.note", "factory task note {key} --body-file F",
            gh=("issue comment",), api=REPO + r"issues/\d+/comments", methods=frozenset({"POST"})),
    GhWrite("reopen an issue", "", "factory task change {key}", gh=("issue reopen",), graphql=("reopenIssue",)),
    GhWrite("delete, transfer, lock or pin an issue", "", 'factory task drop {key} --reason "…"', note="to end it",
            gh=("issue delete", "issue transfer", "issue lock", "issue unlock", "issue pin", "issue unpin"),
            graphql=("deleteIssue", "transferIssue", "lockLockable", "unlockLockable", "pinIssue", "unpinIssue")),
    GhWrite("edit or delete a comment", "", "factory task note {key} --body-file F", note="a new note",
            api=REPO + r"issues/comments/\d+", methods=frozenset({"PATCH", "DELETE"}),
            graphql=("updateIssueComment", "deleteIssueComment")),
    GhWrite("make an issue part of another", "", 'factory task new --title "…" --parent {key}', note="for a new task",
            api=REPO + r"issues/\d+/sub_issues?", graphql=("addSubIssue", "removeSubIssue")),
    GhWrite("change milestones or labels", "", "factory task setup", note="makes the labels and milestones the mapping needs",
            gh=("label create", "label edit", "label delete", "label clone"), api=REPO + r"(milestones|labels)(/.*)?",
            graphql=("createMilestone", "updateMilestone", "deleteMilestone", "createLabel", "updateLabel", "deleteLabel")),
)

_CALL = re.compile(LEAD + r"gh\s")  # gh where a command starts (agentresult.LEAD), so a commit message naming one passes
_WORD = re.compile(r"[^\s'\"`(]*gh$")  # the client's word as the shell reads it: `gh`, or a path to it
_ISSUE = re.compile(r"^(?:#?(\d+)|https://github\.com/([^/\s]+/[^/\s]+)/issues/(\d+))/?$")
_TARGET = re.compile(r"^repos/([^/]+/[^/]+)/")


def _flag(words: Sequence[str], *names: str) -> str:
    """The value of the first of the flags `names` (`-R x`, `--repo x`, `--repo=x`), or ""."""
    for i, w in enumerate(words):
        if w in names and i + 1 < len(words):
            return words[i + 1]
        if "=" in w and w.split("=", 1)[0] in names:
            return w.split("=", 1)[1]
    return ""


def _repo(value: str) -> str:
    """owner/name of a `-R` value or a path's repo (`owner/name`, `HOST/owner/name`, a URL); "" for none or for gh's
    `{owner}/{repo}` placeholders (the checkout's)."""
    parts = [p for p in value.removesuffix(".git").split("/") if p]
    return "" if len(parts) < 2 or "{" in value else "/".join(parts[-2:])


def _strip_repo(words: Sequence[str]) -> tuple[list[str], str]:
    """The words without `-R/--repo` (anywhere among them), and the repo that flag names."""
    kept, skip = [], False
    for w in words:
        if skip or w.startswith("--repo="):
            skip = False
            continue
        skip = w in ("-R", "--repo")
        if not skip:
            kept.append(w)
    return kept, _repo(_flag(words, "-R", "--repo"))


def calls(part: str) -> list[Call]:
    """Each gh call that starts a command in this simple command. An unparseable quote falls back to whitespace words."""
    found = []
    for match in _CALL.finditer(part):
        word = _WORD.search(part[:match.end() - 1])
        if word is None:
            continue
        rest = part[match.end():]
        try:
            words = shlex.split(rest)
        except ValueError:
            words = rest.replace("'", " ").replace('"', " ").split()
        words = [w.rstrip(")`") for w in words]  # a `$( … )` or backtick call ends at its close
        kept, repo = _strip_repo(words)
        found.append(Call(word.start(), len(word.group()), tuple(kept), repo))
    return found


def _key(words: Sequence[str]) -> tuple[str, str]:
    """The task a gh command names and the repo its URL names: the first argument that is wholly a number, `#N` or an
    issue's URL, so a flag's value such as `--title "fix 3"` is no key; ("KEY", "") when none."""
    for w in words:
        if m := _ISSUE.match(w):
            return m[1] or m[3], m[2] or ""
    return "KEY", ""


def _method(words: Sequence[str]) -> str:
    for i, w in enumerate(words):
        if w in ("-X", "--method") and i + 1 < len(words):
            return words[i + 1].upper()
        if w.startswith("--method="):
            return w.split("=", 1)[1].upper()
    return "POST" if BODY_FLAGS & set(words) else "GET"


def _api(words: Sequence[str], repo: str) -> Found | None:
    """The write a `gh api …` makes (`words` start at `api`). The path is the word that is `graphql` or starts with
    `repos/`, so a flag's value (`-X POST`, `-f body=…`) is never taken for it."""
    path = next((w.lstrip("/").split("?")[0] for w in words[1:] if w == "graphql" or w.lstrip("/").startswith("repos/")), "")
    if path == "graphql":
        query = " ".join(words)
        if "mutation" not in query:
            return None
        reason = "not planned" if re.search(r"stateReason\s*:\s*NOT_PLANNED", query) else ""
        row = next((w for w in WRITES if w.reason in ("", reason)
                    and any(re.search(rf"\b{name}\b", query) for name in w.graphql)), None)
        return Found(row, "KEY", repo) if row else None  # a mutation names nodes, not a repo: the checkout's
    method = _method(words)
    row = next((w for w in WRITES if w.api and method in w.methods and re.fullmatch(w.api, path)), None)
    if row is None:
        return None
    number, target = re.search(r"issues/(\d+)", path), _TARGET.match(path)
    return Found(row, number[1] if number else "KEY", repo or (_repo(target[1]) if target else ""))


def found(words: Sequence[str], repo: str) -> Found | None:
    """The tracker write one call makes (its words less the repo flag, the repo that flag names), the task it names and
    the repo it targets; None when it makes none."""
    if len(words) >= 2:
        sub, reason = f"{words[0]} {words[1]}", _flag(words, "-r", "--reason").lower()
        row = next((w for w in WRITES if sub in w.gh and w.reason in ("", reason)), None)
        if row:
            key, at = _key(words[2:])
            return Found(row, key, repo or at)
    return _api(words, repo) if words and words[0] == "api" else None


def ours(hit: Found, tracker: Mapping[str, Any], cwd: str) -> bool:
    """Whether the write lands in the project's tracker: the repo it targets (else the checkout's origin, the one `gh`
    takes) is the tracker's (`[tracker] repo`, else the checkout's origin, as the adapter takes it)."""
    mine = str(tracker.get("repo", "") or "").lower()
    if not hit.target and not mine:
        return True  # both are the checkout's origin: no git call
    from ... import identity

    here = "" if hit.target and mine else identity.of(Path(cwd)).lower()
    return (hit.target.lower() or here) == (mine or here)


def refuses(argv: Sequence[str], tracker: Mapping[str, Any], cwd: str) -> str:
    """Why `gh.run` may not run these arguments, or "": what is no write to the project's tracker is for `gh` itself."""
    words, repo = _strip_repo(argv)
    hit = found(words, repo)
    line = f"{CLIENT} {shlex.join(argv)}"
    if hit is None:
        return (f"`{line}` is no write to the tracker's issues, comments, links, milestones or labels (a read, or another "
                f"subject): run it with `{CLIENT}` itself")
    if not ours(hit, tracker, cwd):
        return f"`{line}` writes to {hit.target}, not the project's tracker: run it with `{CLIENT}` itself"
    return ""
