"""`gh` in a checkout: the one way factory code reads and writes GitHub (CI's provider, the deploy record, pull
requests). gh fills in {owner}/{repo} from the checkout's remote; its auth is the user's own `gh auth`.

gh prints hints for people on stderr (`hint: …` and its indented lines, e.g. how to wait with `gh event listen`).
They are not what GitHub said: `call` drops them from what it captures, and `without_hints` drops them from any
output that holds gh's, such as a flow step's command, so a reader (an agent told why its step runs again, an error
message) gets what broke and not advice for a terminal."""

from __future__ import annotations

import itertools
import json
import os
import re
import subprocess
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

Run = Callable[..., subprocess.CompletedProcess[str]]
# gh's hint: a `hint: ` line and the indented lines under it (git's hints differ: every line of theirs says `hint:`)
HINT = re.compile(r"^hint: [^\n]*(?:\n[ \t]+[^\n]*)+\n?", re.M)
# The most characters an issue's or a pull request's body may have.
BODY_CHARS = 65_536  # source: GitHub, which refuses a longer one: "body is too long (maximum is 65536 characters)"
PER_PAGE = 100  # source: GitHub's REST API, the most a list endpoint gives in one page (`per_page` "max 100")
SEARCH_RESULTS = 1000  # source: GitHub's search API, "up to 1,000 results for each search"
ENV = {"GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"}  # never a prompt, never a colour code in captured text


def without_hints(text: str) -> str:
    """`text` without gh's hints for people; everything else as it was."""
    return HINT.sub("", text) if "hint: " in text else text


def unheard() -> float:
    """How long a gh call may go unanswered before it is taken as gone: the factory's one liveness bound (engine.toml
    `heartbeat_timeout_seconds`, runner.liveness_bound). A call is one answer; no call names a time of its own."""
    from .runner import liveness_bound

    return liveness_bound()


def env() -> dict[str, str]:
    """The environment every factory `gh` call runs in, and so whom it acts as: today the person's own `gh auth` (the
    environment as it is, with ENV). The factory's own GitHub identity is a separate task: it changes this function
    and nothing else, and the typed actions and `factory gh` follow it, as both run gh through `call`."""
    return dict(os.environ, **ENV)


def call(root: Path | None, *args: str, gh: str = "gh", runner: Run | None = None,
         stdin: str | None = None, repo: str = "") -> subprocess.CompletedProcess[str]:
    """`gh <args>` in the checkout at `root` (None: the current folder), captured, its hints dropped (`without_hints`).
    `repo` (owner/name) is the repo gh acts on when the call names none (GH_REPO), whatever the folder's remotes say.
    Raises what subprocess.run raises (gh missing; TimeoutExpired, unanswered for the liveness bound)."""
    done = (runner or subprocess.run)([gh, *args], cwd=root, capture_output=True, text=True, timeout=unheard(),
                                      env=dict(env(), **({"GH_REPO": repo} if repo else {})),
                                      **({"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}))
    return subprocess.CompletedProcess(done.args, done.returncode, without_hints(done.stdout or ""),
                                       without_hints(done.stderr or ""))


class GhError(Exception):
    """GitHub couldn't be asked or refused, in words."""


def run(root: Path, *args: str, runner: Run | None = None, stdin: str | None = None) -> Any:
    """`gh <args>` in the checkout at `root`: the parsed JSON, None for an empty answer; GhError otherwise."""
    try:
        out = call(root, *args, runner=runner, stdin=stdin)
    except FileNotFoundError:
        raise GhError("gh is not installed or not on PATH") from None
    except subprocess.TimeoutExpired as e:
        raise GhError(f"GitHub went unanswered for {e.timeout:g} s (heartbeat_timeout_seconds)") from None
    except OSError as e:
        raise GhError(f"gh could not run: {e}") from None
    if out.returncode:
        lines = (out.stderr or out.stdout or "").strip().splitlines()
        raise GhError(f"GitHub said: {lines[-1][:200] if lines else f'exit {out.returncode}'}")
    text = (out.stdout or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        raise GhError("GitHub returned something that isn't JSON") from None


def api(root: Path, *args: str, method: str = "GET", fields: dict[str, str] | None = None,
        run_: Run | None = None, body: dict[str, Any] | None = None) -> Any:
    """`gh api` in the checkout at `root` (see run); `body` is sent as the request's JSON (arrays, booleans)."""
    extra: list[str] = []
    for key, value in (fields or {}).items():
        extra += ["-f", f"{key}={value}"]
    if body is not None:
        extra += ["--input", "-"]
    return run(root, "api", "-X", method, *args, *extra, runner=run_,
               stdin=json.dumps(body) if body is not None else None)


def every(read: Callable[[int], list[Any]], until: Callable[[list[Any]], bool] | None = None) -> list[Any]:
    """All of a list a `gh … list --limit N` reads (`read(N)`): asked again for twice as many while it comes back full,
    so nothing is left out however long the list is; with `until`, no further once it says the list reached past what
    is wanted (a list sorted newest first)."""
    limit = PER_PAGE
    while len(got := read(limit)) >= limit and not (until is not None and until(got)):
        # Asking for twice as many each time reads at most twice the list, plus a page, in all.
        # source: the doubling of a dynamic table (Cormen et al., Introduction to Algorithms, 17.4)
        limit *= 2
    return got


def _paged(path: str, page: int) -> str:
    """`path` asked for one page of its list: the one place a page's path is built."""
    return f"{path}{'&' if '?' in path else '?'}per_page={PER_PAGE}&page={page}"


def _items(got: Any, key: str) -> list[Any]:
    return list((got.get(key, []) if key else got) if got else [])


def pages(root: Path, path: str, key: str = "", run_: Run | None = None,
          get: Callable[[str], Any] | None = None, start: int = 1) -> Iterator[list[Any]]:
    """A REST list (`path`, its items under `key` when the answer is an object), a page at a time from page `start` to
    the last: the reader stops when it has what it wants, and nothing past that is asked for. `get`: a reader of its own
    (a path in, the JSON out) for one that calls GitHub another way; by default `api` in the checkout at `root`."""
    read = get or (lambda asked: api(root, asked, run_=run_))
    for page in itertools.count(start):
        items = _items(read(_paged(path, page)), key)
        yield items
        if len(items) < PER_PAGE:
            return


IDENTS = ("id", "sha")  # what names an item of a REST list: its id, or a commit's sha (a commit has no id)


def _ident(item: Any) -> object:
    return next((item[k] for k in IDENTS if k in item), None) if isinstance(item, dict) else None


def once(items: Iterable[Any]) -> list[Any]:
    """`items` in their order, each once (`IDENTS`; one with no name is kept as it is): a list read while it changed
    gives an item that moved to the next page twice, and its first word is kept."""
    seen: set[object] = set()
    out = []
    for item in items:
        name = _ident(item)
        if name is None or name not in seen:
            out.append(item)
            if name is not None:
                seen.add(name)
    return out


def _length(answer: Any, most: int | None) -> int | None:
    """The length a list's answer says it has (`total_count`), at most `most` (what the forge gives of it); None when
    it says none."""
    total = answer.get("total_count") if isinstance(answer, dict) else None
    return None if not isinstance(total, int) else total if most is None else min(total, most)


def api_all(root: Path, path: str, key: str = "", until: Callable[[list[Any]], bool] | None = None,
            run_: Run | None = None, get: Callable[[str], Any] | None = None, most: int | None = None) -> list[Any]:
    """Every item of a REST list, each once (`once`). With `until`, a page at a time (`pages`) up to the first page
    `until` says is past what is wanted (a list sorted newest first). Without, when the first page gives the list's
    length (`total_count`), the rest of its pages are asked side by side (`[at_once] remote`, the most calls the forge
    takes at once), so a long list costs about two calls' time, not one per page; an answer with no length is read a
    page at a time. A list that changed while its pages were read side by side (fewer items found than the newest
    length a page gave) is read again a page at a time from the first, which an item added or removed meanwhile only
    repeats, never hides; a last page that came back full goes on a page at a time to a short one. `most`: the most
    items the forge gives for this list however long it says it is (a filtered list's cap, from the forge's own
    documentation): the length is taken as at most that, so no page past it is asked and a list at its cap is not
    taken as changed; the caller reads on past it (`ci/github.py` `_where`, by the time its runs were created)."""
    from . import atonce

    read = get or (lambda asked: api(root, asked, run_=run_))
    first = read(_paged(path, 1))
    found = _items(first, key)
    total = _length(first, most)
    if until is not None or not isinstance(total, int) or len(found) < PER_PAGE:
        out: list[Any] = found
        if until is None or not until(found):
            for items in (pages(root, path, key, get=read, start=2) if len(found) == PER_PAGE else ()):
                out += items
                if (until is not None and until(items)) or (most is not None and len(out) >= most):
                    break
        return once(out)
    answers = atonce.run(lambda n: read(_paged(path, n)), range(2, -(-total // PER_PAGE) + 1), atonce.machine().remote)
    rest = [_items(a, key) for a in answers]
    found = once([*found, *(i for items in rest for i in items)])
    newest = max([total, *(t for a in answers if isinstance(t := _length(a, most), int))])
    if len(found) < newest:  # it changed while read: once more in order, where a move only repeats an item
        return once([*found, *(i for items in pages(root, path, key, get=read) for i in items)])
    if rest and len(rest[-1]) == PER_PAGE and (most is None or len(found) < most):
        found = once([*found, *(i for items in pages(root, path, key, get=read, start=len(rest) + 2) for i in items)])
    return found


def missing(e: GhError) -> bool:
    """Whether GitHub said the thing asked for isn't there (a 404), as opposed to failing."""
    return "Not Found" in str(e) or "HTTP 404" in str(e)


# ---- a branch's ruleset: what the forge holds a branch to, whoever pushes -----------------------------------------

RULESET_RULES = ("deletion", "non_fast_forward")  # the branch is never deleted, and moves only forward


class NoRulesets(GhError):
    """The forge has no rulesets for this repository (a plan without them, another forge): the branch is then guarded
    by the factory's own writer and the agent guard alone."""


def ruleset(root: Path, name: str, run_: Run | None = None) -> dict[str, Any] | None:
    """The repository's ruleset called `name`, or None when it has none by that name. NoRulesets when the forge has
    none to read."""
    try:
        found = api_all(root, "repos/{owner}/{repo}/rulesets", run_=run_)
    except GhError as e:
        if missing(e) or "HTTP 403" in str(e) or "Upgrade to GitHub Pro" in str(e):
            raise NoRulesets(f"the forge holds no rulesets here ({e})") from None
        raise
    return next((r for r in found if isinstance(r, dict) and r.get("name") == name), None)


def ensure_ruleset(root: Path, branch: str, run_: Run | None = None) -> dict[str, Any]:
    """The ruleset that keeps `branch` from being deleted or moved other than forward, named by the branch: found when
    it is there, made when it is not (check, then act), so asking twice makes one. NoRulesets when the forge has none."""
    if (found := ruleset(root, branch, run_)) is not None:
        return found
    body = {"name": branch, "target": "branch", "enforcement": "active",
            "conditions": {"ref_name": {"include": [f"refs/heads/{branch}"], "exclude": []}},
            "rules": [{"type": rule} for rule in RULESET_RULES]}
    return api(root, "repos/{owner}/{repo}/rulesets", method="POST", run_=run_, body=body) or body
