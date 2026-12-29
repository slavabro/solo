"""Where each setting lives, the one owner of the answer. `code`: what the code needs to be built, tested, run or
shipped; it sits in `.factory.toml` on the default branch and changes by a PR judged with the code. `factory`: how the
factory works on this repo; it sits in `<dir>/settings.toml` on the branch `factory/config` and changes live
(docs/factory-toml.md)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

CODE = "code"
FACTORY = "factory"
LABELS = {CODE: "with the code: by PR", FACTORY: "live: config branch"}  # what every face shows for a home
HOLDS = {CODE: "what the code needs", FACTORY: "how the factory works here"}
BRANCH = "factory/config"
SETTINGS_FILE = "settings.toml"
CODE_FILE = ".factory.toml"
# What the branch holds under the SDLC folder; nothing else is ever staged on it. Blocks, templates and skills are
# code and stay with the default branch.
FACTORY_PATHS = ("processes", "guidance", "practices", "actions.toml", "tasks.toml", SETTINGS_FILE)
# The code commit's own word that the project has moved: `[repo] config = "factory/config"`, written by the move's PR
# alone. Whether a project has moved is a fact of its code, never of what one clone happens to have fetched: a code
# commit that says it is never read alone (its factory keys and flows are on the branch, so it would read defaults).
MARK = ("repo", "config")


def marked(raw: dict[str, Any]) -> bool:
    """Whether a parsed `.factory.toml` says the project has moved its factory settings to the config branch."""
    section = raw.get(MARK[0])
    return isinstance(section, dict) and section.get(MARK[1]) == BRANCH


def lost(seen: str = "", forge: str = "") -> str:
    """The words for a moved project whose config branch is not here to read: `seen`, the commit this clone last saw
    when origin no longer has it; `forge`, the forge that answered it has no such branch (read with no clone at all);
    neither when this clone has none at all. Each names the push that restores it."""
    restore = f"push it back from a clone that has it (git push origin <its head>:refs/heads/{BRANCH})"
    if seen:
        return (f"origin has no {BRANCH} any more, which this clone last saw at {seen[:12]}: push it back "
                f"(git push origin {seen}:refs/heads/{BRANCH}); nothing else makes it again")
    if forge:
        return (f"{CODE_FILE} says the project has moved to {BRANCH} ([{MARK[0]}] {MARK[1]}), but {forge} has no "
                f"{BRANCH}: {restore}; nothing is read from {CODE_FILE} alone")
    return (f"{CODE_FILE} says the project has moved to {BRANCH} ([{MARK[0]}] {MARK[1]}), but this clone has no "
            f"{BRANCH}: fetch it (git fetch origin {BRANCH}); when origin has lost it, {restore}; nothing is read "
            f"from {CODE_FILE} alone")


def unmarked() -> str:
    """The words for a config branch whose default branch does not say the project has moved: the move's window until
    its pull request merges, or a move whose pull request was closed without merging."""
    return (f"{BRANCH} exists, but {CODE_FILE} on the default branch does not say the project has moved "
            f"([{MARK[0]}] {MARK[1]}): every reader reads {BRANCH}, and the copies left in {CODE_FILE} are read by "
            f"nothing. Merge the move's pull request, which says it; if it was closed without merging, reopen it and "
            f"merge it")


LOST = "lost"  # origin no longer has the branch this clone last saw: readers read that commit, saves are refused
ABSENT = "absent"  # the code says the project has moved and this clone has no branch: reads and saves are refused
UNMARKED = "unmarked"  # the branch is here and the code does not say the project has moved: reads and saves go on
SAVES_REFUSED = frozenset({LOST, ABSENT})  # the branch is lost, at origin or here: the writer fails closed
READS_REFUSED = frozenset({ABSENT})  # no branch side to read: nothing is read from the code alone
# The heading and the consequence every face shows, by whether a save is refused, so the words follow the behaviour
# and each is written once.
SHOWN = {True: ("Branch lost", "Live saves are refused until that push restores it"),
         False: ("Move not merged", f"Live saves still land on {BRANCH}")}


def kind(here: bool, origin_has: bool | None, moved: bool | None) -> str | None:
    """The one rule for a config branch's trouble, None when there is none, from the facts its asker holds: `here`,
    whether this clone has the branch (its side, for a reader); `origin_has`, whether origin has it (None: the asker
    does not know, as a reader of what it holds); `moved`, whether the code commit says the project has moved (None:
    no `.factory.toml` to say). The writer, the `config-history` read and every reader ask it."""
    if here and origin_has is False:
        return LOST
    if not here:
        return ABSENT if moved else None
    return UNMARKED if moved is False else None


@dataclass(frozen=True)
class BranchState:
    """Why a clone cannot trust a project's config branch: its `kind` (LOST, ABSENT, UNMARKED), which every behaviour
    follows, and `words`, which name what restores it. The heading and the consequence every face shows follow
    whether a save is refused."""
    kind: str
    words: str

    @property
    def saves_refused(self) -> bool:
        """Whether the writer refuses a live save (configbranch fails closed rather than start a second history)."""
        return self.kind in SAVES_REFUSED

    @property
    def reads_refused(self) -> bool:
        """Whether every reader of the project's settings refuses (config.parse_pair and config.merged_revision raise
        these words: nothing is read from the code alone)."""
        return self.kind in READS_REFUSED

    @property
    def heading(self) -> str:
        return SHOWN[self.saves_refused][0]

    @property
    def consequence(self) -> str:
        return SHOWN[self.saves_refused][1]

    def shown(self) -> dict[str, Any]:
        """What the `config-history` read carries, so every face says the same and follows the same rule: the kind,
        the heading, the words, the consequence for a save, `said` (the words with the consequence), and whether
        saves and reads are refused."""
        return {"kind": self.kind, "heading": self.heading, "words": self.words, "consequence": self.consequence,
                "said": f"{self.words}. {self.consequence}.", "saves_refused": self.saves_refused,
                "reads_refused": self.reads_refused}


def _state(found: str | None, seen: str) -> BranchState | None:
    if found is None:
        return None
    return BranchState(found, lost(seen) if found == LOST else lost() if found == ABSENT else unmarked())


def branch_state(here: str, origin_has: bool, moved: bool | None) -> BranchState | None:
    """The trouble of a config branch (`kind`) with its words, for an asker that knows origin's answer: `here`, the
    branch's commit this clone has ("" when none). The writer (configbranch) asks it with origin's own answer, the
    `config-history` read (config.lost) with this clone's last fetch."""
    return _state(kind(bool(here), origin_has, moved), here)


def read_state(here: bool, moved: bool | None) -> BranchState | None:
    """The same rule for a reader of the settings, from what it holds: whether it has the branch's side and whether
    the code says the project has moved; origin's answer is not a reader's to ask. Every reader raises its words when
    `reads_refused` is set."""
    return _state(kind(here, None, moved), "")


SECTION_HOMES = {
    **{s: CODE for s in ("repo", "verify", "worktree", "ci", "look", "os", "commits", "specs", "files")},
    **{s: FACTORY for s in ("tasks", "dispatch", "limits", "landing", "merge", "review", "support", "upgrade",
                            "efficiency", "sdlc", "agent", "report", "logs", "branches", "practices", "org", "cost",
                            "departments", "budgets", "lens", "deploy", "machine", "waits")},
}
# A section that splits: the longest matching path wins; `*` stands for any one name.
PATH_HOMES = {
    ("sdlc", "dir"): CODE,
    ("sdlc", "skills_dirs"): CODE,
    ("deploy", "record"): CODE,
    ("deploy", "services"): CODE,
    ("deploy", "environments", "*", "health"): CODE,
}


def home(path: tuple[str, ...]) -> str | None:
    """The home of the setting at `path` (`("limits", "window")`), or None when no section by that name is declared."""
    best: tuple[int, str] | None = None
    for pattern, where in PATH_HOMES.items():
        if len(pattern) <= len(path) and all(p in ("*", q) for p, q in zip(pattern, path)):
            if best is None or len(pattern) > best[0]:
                best = (len(pattern), where)
    if best is not None:
        return best[1]
    return SECTION_HOMES.get(path[0]) if path else None


def path_home(rel: str, folder: str) -> str:
    """The home of a file by its path from the repo's root: the branch's paths under `folder` are the factory's."""
    owned = [f"{folder}/{p}" for p in FACTORY_PATHS]
    return FACTORY if any(rel == o or rel.startswith(o + "/") for o in owned) else CODE


def _refined(path: tuple[str, ...]) -> bool:
    """Whether some deeper path of the table at `path` has a home of its own (so the table is read key by key)."""
    return any(len(p) > len(path) and all(a in ("*", b) for a, b in zip(p, path)) for p in PATH_HOMES)


def leaves(raw: dict[str, Any], prefix: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], Any]]:
    """Each setting a parsed file sets, as its path: a section's keys each (`verify.commands`), and a table below that
    is one setting unless a path inside it has another home."""
    for key, value in raw.items():
        path = (*prefix, key)
        if isinstance(value, dict) and (not prefix or _refined(path)):
            yield from leaves(value, path)
        else:
            yield path, value


def misplaced(raw: dict[str, Any], where: str) -> list[tuple[str, str]]:
    """(setting, its home) for each setting `raw` (a file held at `where`) sets that belongs to the other home."""
    return [(".".join(p), home(p) or "") for p, _ in leaves(raw) if home(p) not in (None, where)]


def file_of(where: str, folder: str) -> str:
    """The file a home's settings sit in, as a person finds it."""
    return CODE_FILE if where == CODE else f"{folder}/{SETTINGS_FILE} on {BRANCH}"


def refusal(name: str, belongs: str, folder: str) -> str:
    """The words for a setting found in the other home's file: where it is, what that file holds, where it belongs."""
    found = FACTORY if belongs == CODE else CODE
    how = "changes by a PR to the default branch" if belongs == CODE else "changes live"
    return (f"{name} is in {file_of(found, folder)}, which holds {HOLDS[found]}; it is {HOLDS[belongs]}, "
            f"so it belongs in {file_of(belongs, folder)} and {how}")


def merged(code: dict[str, Any], factory: dict[str, Any]) -> dict[str, Any]:
    """The two files as one table of settings: their homes are disjoint, so a table both sit in joins."""
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in code.items()}
    for key, value in factory.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merged(out[key], value)
        else:
            out[key] = value
    return out
