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

import json
import re
import shlex
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import subprocess

from ...agentresult import LEAD
from . import Call, Found, Write

CLIENT = "gh"
SHAPE = re.compile(r"\bgh\s+(?:issue|api|label|-R|--repo)\b")  # what a write starts with; hooks.json's prefilter is a
# literal copy (the shell matches before Python starts), which tests/test_trackerwrites.py holds to it
# gh's own variables for which repo, host and identity it acts on (`gh help environment`; GH_CONFIG_DIR picks the
# hosts.yml that holds its login): the route runs gh with the engine's environment, so a call with one of these set
# would not be the same call there
ENVIRONMENT = ("GH_REPO", "GH_HOST", "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN",
               "GH_CONFIG_DIR")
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
# GraphQL's tokens (its spec, "Lexical Tokens"): a block string, a string, a comment, a name, a spread, a punctuator
_GQL = re.compile(r'"""(?:[^"\\]|\\.|"(?!""))*"""|"(?:[^"\\\n]|\\.)*"|#[^\n]*|[_A-Za-z]\w*|\.\.\.|\S')
_NAME = re.compile(r"[_A-Za-z]\w*")
_OPEN = {"(": ")", "{": "}", "[": "]"}
STDIN = re.compile(r"(?:^|[=@])-$")  # gh's words for standard input: `--input -`, `--body-file=-`, `-F body=@-`
# a GraphQL argument or variable that names nodes (`id`, `issueId`, `labelIds`), and one that names an issue by its
# address (`subIssueUrl`), which no read of nodes resolves; `clientMutationId` is the caller's own text, echoed back
_NODE_ARG = re.compile(r"(?:^ids?|[a-z0-9]Ids?)$")
_URL_ARG = re.compile(r"(?:^urls?|[a-z0-9]Urls?)$")
_ECHO = "clientMutationId"
NODE_TYPES = ("Issue", "IssueComment", "Label", "Milestone")  # the rows' subjects, each in a repository
Ask = Callable[[list[str]], "subprocess.CompletedProcess[str]"]  # runs one read with the tracker's client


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


def _given(words: Sequence[str]) -> list[tuple[str, str, str]]:
    """Each `gh api` field as (flag, name, value): `-f k=v`, `-F k=v`, `--raw-field k=v`, `--field=k=v`."""
    out = []
    for i, w in enumerate(words):
        flag, eq, inline = w.partition("=") if w.startswith("--") else (w, "", "")
        if flag in ("-f", "-F", "--field", "--raw-field"):
            name, _, text = (inline if eq else (words[i + 1] if i + 1 < len(words) else "")).partition("=")
            out.append((flag, name, text))
    return out


def _close(tokens: Sequence[str], at: int) -> int:
    """The index after the bracket that closes the one at `at`; -1 when it is never closed."""
    depth = 0
    for i in range(at, len(tokens)):
        if tokens[i] in _OPEN:
            depth += 1
        elif tokens[i] in _OPEN.values():
            depth -= 1
            if depth == 0:
                return i + 1
    return -1


def _top_fields(tokens: Sequence[str]) -> list[str] | None:
    """The field names of one level of a selection set (`alias: name(args) @directive { … }`); None when it holds what
    names no field here (a fragment spread, an inline fragment) or does not parse."""
    names, i = [], 0
    while i < len(tokens):
        if not _NAME.fullmatch(tokens[i]):
            return None
        name, i = tokens[i], i + 1
        if i < len(tokens) and tokens[i] == ":":
            if i + 1 >= len(tokens) or not _NAME.fullmatch(tokens[i + 1]):
                return None
            name, i = tokens[i + 1], i + 2
        names.append(name)
        while i < len(tokens) and tokens[i] in ("(", "{", "@"):
            i = i + 2 if tokens[i] == "@" else _close(tokens, i)
            if i < 0:
                return None
    return names


def _tokens(query: str, strings: bool = False) -> list[str]:
    """A GraphQL document's tokens less its comments and commas, and its strings unless `strings`: none of them names
    an operation or a field."""
    return [t for t in _GQL.findall(query) if not t.startswith("#") and t != "," and (strings or not t.startswith('"'))]


def _text(token: str) -> str:
    """A GraphQL string token's value (its escapes are JSON's)."""
    if token.startswith('"""'):
        return token[3:-3]
    try:
        return str(json.loads(token))
    except ValueError:
        return token[1:-1]


def _named_in_query(tokens: Sequence[str]) -> tuple[list[str], set[str], str]:
    """What a document's arguments name: the node IDs written in it, the variables that carry node IDs (declared `ID`,
    or given to an argument that names nodes), and why it cannot be checked ("" when it can)."""
    ids, variables, depth, i = [], set(), 0, 0
    while i < len(tokens):
        t = tokens[i]
        depth += (t == "(") - (t == ")")
        if t == "$" and i + 2 < len(tokens) and tokens[i + 2] == ":":  # a declaration, `$name: [ID!]!`
            if next((x for x in tokens[i + 3:] if x != "["), "") == "ID":
                variables.add(tokens[i + 1])
            i += 3
            continue
        if depth and _NAME.fullmatch(t) and t != _ECHO and tokens[i + 1:i + 2] == [":"]:
            if _URL_ARG.search(t):
                return ids, variables, f"`{t}` names an issue by its address, which no read of nodes resolves: name it by its node ID"
            if _NODE_ARG.search(t):
                at = i + 2
                end = _close(tokens, at) if tokens[at:at + 1] == ["["] else at + (2 if tokens[at:at + 1] == ["$"] else 1)
                value = tokens[at + 1:end - 1] if tokens[at:at + 1] == ["["] else tokens[at:end]
                j = 0
                while j < len(value):
                    if value[j] == "$" and j + 1 < len(value):
                        variables.add(value[j + 1])
                        j += 2
                        continue
                    if value[j].startswith('"'):
                        ids.append(_text(value[j]))
                    elif value[j] != "null":
                        return ids, variables, f"`{t}` holds what is no node ID"
                    j += 1
                i = max(end, i + 1)
                continue
        i += 1
    return ids, variables, ""


def nodes(words: Sequence[str]) -> tuple[list[str], str]:
    """Every node ID a `gh api graphql` call's arguments and variables name, once each, in order, and why they cannot
    all be known from its words ("" when they can): a variable read from a file or standard input, one that names
    nodes and is given no value, an issue named by its address, or no node named at all."""
    given = _given(words)
    query = next((text for _, name, text in given if name == "query"), "")
    ids, variables, why = _named_in_query(_tokens(query, strings=True))
    if why:
        return [], why
    bases = set()
    for flag, name, text in given:
        if name in ("query", "operationName"):
            continue
        keys = [name.partition("[")[0], *re.findall(r"\[([^\]]*)\]", name)]
        field, bases = next(k for k in reversed(keys) if k), bases | {keys[0]}
        if flag in ("-F", "--field") and text.startswith("@"):
            return [], f"it reads `{name}` from a file or standard input, which this cannot check: give it in the command"
        if _URL_ARG.search(field):
            return [], f"`{name}` names an issue by its address, which no read of nodes resolves: name it by its node ID"
        if keys[0] in variables or (field != _ECHO and _NODE_ARG.search(field)):
            ids.append(text)
    if missing := sorted(variables - bases):
        return [], f"`${missing[0]}` names a node and is given no value here"
    if not ids:
        return [], "it names no node this can check"
    return list(dict.fromkeys(ids)), ""


def node_read(ids: Sequence[str], host: str = "") -> list[str]:
    """gh's arguments for the one read that answers the repository of each node (null for one GitHub does not know)."""
    on = " ".join(f"... on {kind} {{ repository {{ nameWithOwner }} }}" for kind in NODE_TYPES)
    query = f"query {{ nodes(ids: {json.dumps(list(ids))}) {{ {on} ... on Repository {{ nameWithOwner }} }} }}"
    return ["api", "graphql", "-f", f"query={query}", *(["--hostname", host] if host else [])]


def mutation_fields(query: str) -> list[str] | None:
    """The top-level fields of every mutation in a GraphQL document, in order; [] when it holds none; None when it does
    not parse, or a mutation holds what names no field here."""
    tokens, names, i = _tokens(query), [], 0
    while i < len(tokens):
        if tokens[i] not in ("query", "mutation", "subscription", "fragment", "{"):
            return None
        mutation, j = tokens[i] == "mutation", i
        while 0 <= j < len(tokens) and tokens[j] != "{":  # its name, variables and directives, up to its selection set
            j = _close(tokens, j) if tokens[j] in ("(", "[") else j + 1
        end = _close(tokens, j) if 0 <= j < len(tokens) else -1
        if end < 0:
            return None
        if mutation:
            got = _top_fields(tokens[j + 1:end - 1])
            if got is None:
                return None
            names += got
        i = end
    return names


def _graphql(words: Sequence[str], repo: str, host: str) -> Found | None:
    """The write a `gh api graphql` call makes when every top-level field of its mutations is one of the rows'; none of
    the tracker's when one is not (another subject's beside it), or when the query is given by file or `--input`, which
    this does not read."""
    given = _given(words)
    query = [(flag, text) for flag, name, text in given if name == "query"]
    if len(query) != 1 or any(w == "--input" or w.startswith("--input=") for w in words):
        return None
    flag, text = query[0]
    if flag in ("-F", "--field") and text.startswith("@"):
        return None
    names = mutation_fields(text)
    if not names:
        return None
    said = {*_tokens(text), *(t for _, name, t in given if name != "query")}
    reason = "not planned" if "NOT_PLANNED" in said else ""
    rows = [next((w for w in WRITES if w.reason in ("", reason) and name in w.graphql), None) for name in names]
    if any(row is None for row in rows):
        return None
    return Found(rows[0], "KEY", repo, host, opaque=True)  # a mutation names nodes, not a repo: the step resolves them


def _method(words: Sequence[str]) -> str:
    for i, w in enumerate(words):
        if w in ("-X", "--method") and i + 1 < len(words):
            return words[i + 1].upper()
        if w.startswith("--method="):
            return w.split("=", 1)[1].upper()
    return "POST" if any(w.partition("=")[0] in BODY_FLAGS for w in words) else "GET"


def _api(words: Sequence[str], repo: str) -> Found | None:
    """The write a `gh api …` makes (`words` start at `api`). The path is the word that is `graphql` or starts with
    `repos/`, so a flag's value (`-X POST`, `-f body=…`) is never taken for it."""
    path = next((w.lstrip("/").split("?")[0] for w in words[1:] if w == "graphql" or w.lstrip("/").startswith("repos/")), "")
    host = _flag(words, "--hostname")
    if path == "graphql":
        return _graphql(words, repo, host)
    method = _method(words)
    row = next((w for w in WRITES if w.api and method in w.methods and re.fullmatch(w.api, path)), None)
    if row is None:
        return None
    number, target = re.search(r"issues/(\d+)", path), _TARGET.match(path)
    return Found(row, number[1] if number else "KEY", repo or (_repo(target[1]) if target else ""), host)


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
    """Whether the write lands in the project's tracker: on GitHub's own host (the only one the adapter keeps a tracker
    on), and the repo it targets (else the checkout's origin, the one `gh` takes) is the tracker's (`[tracker] repo`,
    else the checkout's origin, as the adapter takes it)."""
    from ... import identity

    if hit.host and hit.host.lower() not in identity.GITHUB_HOSTS:
        return False
    mine = str(tracker.get("repo", "") or "").lower()
    if not hit.target and not mine:
        return True  # both are the checkout's origin: no git call
    here = "" if hit.target and mine else identity.of(Path(cwd)).lower()
    return (hit.target.lower() or here) == (mine or here)


def _file_reads(words: Sequence[str]) -> list[tuple[int, str | None, str]]:
    """Each argument that has gh read a file on the machine it runs on (`gh api -F k=@path` or `--input path`; `gh issue
    … -F|--body-file path` or `--recover path`) as (its index, the same argument reading standard input instead, None
    when gh has no such form, the path); standard input (`-`, `@-`) is no file."""
    api, found = bool(words) and words[0] == "api", []
    for i, w in enumerate(words):
        flag, eq, inline = w.partition("=") if w.startswith("--") else (w, "", "")
        at, value = (i, inline) if eq else (i + 1, words[i + 1] if i + 1 < len(words) else "")
        name, _, field = value.partition("=")
        if api and flag in ("-F", "--field") and field.startswith("@") and field != "@-":
            found.append((at, f"{flag}={name}=@-" if eq else f"{name}=@-", field[1:]))
        elif flag in (("--input",) if api else ("-F", "--body-file")) and value not in ("", "-"):
            found.append((at, f"{flag}=-" if eq else "-", value))
        elif not api and flag == "--recover" and value:
            found.append((at, None, value))
    return found


def reads_file(words: Sequence[str]) -> str:
    """The first file a call has gh read on the machine it runs on, or ""."""
    return next((path for _, _, path in _file_reads(words)), "")


def through_stdin(argv: Sequence[str]) -> tuple[list[str], str]:
    """The arguments with the one file gh would read replaced by gh's own word for standard input, and that file's
    path, so the caller sends its text; the arguments as given and "" when they read no file, more than one, one gh
    cannot take on standard input, or standard input already."""
    reads = _file_reads(argv)
    if len(reads) != 1 or reads[0][1] is None or any(STDIN.search(w) for w in argv):
        return list(argv), ""
    at, word, path = reads[0]
    return [*argv[:at], str(word), *argv[at + 1:]], path


def _outside(hit: Found, words: Sequence[str], mine: str, ask: Ask | None) -> str:
    """Why the nodes a GraphQL write names are not all the tracker's (`mine`, owner/name), by one read through `ask`
    (the tracker's client); "" when each is."""
    ids, why = nodes(words)
    if why:
        return why
    if ask is None:
        return "it names nodes, which only a read of GitHub resolves"
    done = ask(node_read(ids, hit.host))
    try:
        got = json.loads(done.stdout)["data"]["nodes"]
    except (ValueError, KeyError, TypeError):
        got = None
    if done.returncode or not isinstance(got, list) or len(got) != len(ids):
        return f"the read of the nodes it names failed: {(done.stderr or done.stdout).strip() or 'no answer'}"
    bad = []
    for node_id, node in zip(ids, got):
        node = node if isinstance(node, dict) else {}
        repo = str(node.get("nameWithOwner") or (node.get("repository") or {}).get("nameWithOwner") or "")
        if repo.lower() != mine.lower():
            bad.append(f"{node_id} ({repo or 'no repository'})")
    return f"it names {', '.join(bad)}, not the project's tracker ({mine})" if bad else ""


def refuses(argv: Sequence[str], tracker: Mapping[str, Any], cwd: str, ask: Ask | None = None) -> str:
    """Why `gh.run` may not run these arguments, or "": what is no write to the project's tracker is for `gh` itself.
    gh never reads a file here, whatever the run was given (`factory gh` sends a file's text as standard input). A
    GraphQL write runs only when every node it names is in the tracker's repo: `ask` runs the one read that says so
    with the tracker's client (none: refused)."""
    words, repo = _strip_repo(argv)
    hit = found(words, repo)
    line = f"{CLIENT} {shlex.join(argv)}"
    if hit is None:
        return (f"`{line}` is no write to the tracker's issues, comments, links, milestones or labels (a read, another "
                f"subject, or a GraphQL document that holds more than those): run it with `{CLIENT}` itself")
    if not ours(hit, tracker, cwd):
        where = "/".join(x for x in (hit.host, hit.target) if x) or f"the repo of {cwd}"
        return f"`{line}` writes to {where}, not the project's tracker: run it with `{CLIENT}` itself"
    if path := reads_file(words):
        return (f"`{line}` has gh read {path} on the machine the run runs on, which no run's input decides: send the "
                f"text as standard input (`-`; `factory gh` sends a file's text so)")
    if hit.opaque:
        from ... import identity

        mine = str(tracker.get("repo", "") or "") or identity.of(Path(cwd))
        if why := _outside(hit, words, mine, ask):
            return f"`{line}` is refused: {why}"
    return ""
