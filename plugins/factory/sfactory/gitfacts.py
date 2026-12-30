"""What a git repository is now, asked without starting a process per question (standard library only): the
factory's own reading of the repositories it works in, never a mechanism a product is given.

A page, a kept read or a command asks the same few things of a repository again and again: which commit a ref is at,
what a file says at a commit, where origin is, which branch origin calls its default, where the main checkout is. Each
used to be one `git` process; hundreds of them made one page. Here an answer is kept against the state git read to
give it, so nothing is timed and nothing is guessed:

- **Refs and objects** (`commit`, `text`, `has`, `at`) are asked of git's own long-lived reader, one
  `git cat-file --batch` per repository. It resolves every name anew on each question (a ref moved, made, packed or
  deleted since it started is read as it is now, and so is an object fetched since), so there is nothing to
  invalidate. A run's worktree shares its repository's reader: how many run is how many repositories are asked.
- **What a commit holds** beyond one file (`of_commit`: a listing of its tree) is kept against the commit's id: a
  commit never changes, so git is asked again only when the ref names another.
- **What git reads from its files** (`origin_url`, `origin_head`) is remembered against the stat of those files
  (`remembered`, the general mechanism: an answer kept against the state it was read from): unchanged files, no
  process; a remote set again or a folder cloned again is read again. A rewrite rule (`url.*.insteadOf`) added in
  a file the user's git config only includes is seen at the process's next start.
- **Where things are** (`layout`, `is_repo`, `main_checkout`) is read from the checkout's `.git` and its `commondir`,
  as gitrepository-layout(5) lays them.

Whatever these cannot say (a revision each worktree reads differently, such as `HEAD`; a bare repository; a checkout
found through `GIT_DIR`) is one `git` call, as before. Writes, fetches and listings are never made here.
"""

from __future__ import annotations

import atexit
import os
import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from . import remembered

# What names where a repository is, in the environment: a process given one is answered by git itself.
PLACED = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")
# A ref each worktree keeps for itself (gitrepository-layout(5), "refs"): never asked of the shared reader.
OWN_REFS = ("refs/worktree/", "refs/bisect/", "refs/rewritten/")
_OBJECT_ID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
ORIGIN_HEAD = "refs/remotes/origin/HEAD"


@dataclass(frozen=True)
class Layout:
    """Where a checkout's repository is: its own top folder, its own git dir and the dir every worktree shares."""

    top: Path
    git_dir: Path
    common: Path

    @property
    def main(self) -> Path | None:
        """The main checkout's folder; None for a repository that has none (a bare one with worktrees)."""
        return self.common.parent if self.common.name == ".git" else None


NOWHERE = "nowhere"  # `_place`'s word for a folder that is in no repository at all


def _place(root: Path) -> Layout | str | None:
    """Where `root`'s repository is, read from its checkout's `.git`: its Layout; NOWHERE when `root` is no folder
    or no folder above it is a checkout or a bare repository (nothing of git's is there to read: no process is
    started to hear it say so); None when git must say (a bare repository, one placed by the environment, a `.git`
    this cannot read)."""
    if any(os.environ.get(name) for name in PLACED):
        return None
    try:
        here = Path(root).expanduser().resolve()  # a caller may hold the folder as text, as `cwd=` took it
        if not here.is_dir():
            return NOWHERE
        for top in (here, *here.parents):
            marker = top / ".git"
            if marker.is_dir():
                git_dir = marker
            elif marker.is_file():
                said = marker.read_text().strip()
                if not said.startswith("gitdir:"):
                    return None
                git_dir = (top / said.removeprefix("gitdir:").strip()).resolve()
            elif (top / "HEAD").is_file() and (top / "objects").is_dir():
                return None  # a bare repository, or a git dir itself: git's to read
            else:
                continue
            common = git_dir
            if (shared := git_dir / "commondir").is_file():
                common = (git_dir / shared.read_text().strip()).resolve()
            return Layout(top, git_dir, common) if (git_dir / "HEAD").is_file() else None
    except OSError:
        return None
    return NOWHERE


def layout(root: Path) -> Layout | None:
    """The layout of the checkout `root` is in; None when `root` is in none, or git must be asked (`_place`)."""
    found = _place(root)
    return found if isinstance(found, Layout) else None


def is_repo(root: Path) -> bool:
    """Whether `root` is in a git checkout: a folder that is not there (a removed worktree) is not."""
    found = _place(root)
    if found is None:
        return _git(root, "rev-parse", "--git-dir") is not None
    return found != NOWHERE


def main_checkout(root: Path) -> Path | None:
    """The repository's main checkout when `root` is a linked worktree of it; None when `root` is the main checkout
    itself, or in no checkout."""
    found = _place(root)
    if found == NOWHERE:
        return None
    if not isinstance(found, Layout) or found.main is None:
        listed = _git(root, "worktree", "list", "--porcelain") or ""
        first = next((ln.removeprefix("worktree ") for ln in listed.splitlines() if ln.startswith("worktree ")), "")
        return Path(first) if first and Path(first).resolve() != Path(root).resolve() else None
    return found.main if found.main != found.top else None


def main_folder(root: Path) -> Path:
    """The folder of the checkout whose repository `root` is: `root` itself, or for a linked worktree the main
    checkout's, so what is named after the repository's folder is the same in all its worktrees."""
    root, found = Path(root), _place(root)
    if found == NOWHERE:
        return root
    if isinstance(found, Layout):
        return found.main or root
    said = _git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    common = Path(said.strip()) if said and said.strip() else None
    return common.parent if common is not None and common.name == ".git" else root


# ---- what git reads from its files, remembered against them --------------------------------------------------------

_kept: remembered.Remembered[tuple[str, ...], str | None] = remembered.Remembered()


def _user_config() -> tuple[Path, ...]:
    """The user's own git config files (git-config(1), FILES): the one the environment names, else both of its."""
    if named := os.environ.get("GIT_CONFIG_GLOBAL"):
        return (Path(named),)
    home = Path.home()
    return (Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "git" / "config", home / ".gitconfig")


def _remember(question: str, found: Layout, files: tuple[Path, ...], ask: list[str]) -> str | None:
    """git's answer to `ask` in the checkout `found`, asked again only when one of `files` (what git reads for it)
    changed. One answer is kept per repository, not per worktree: every worktree whose files are the same is
    answered by it, so what is kept does not grow with the runs' worktrees."""
    return _kept.ask((question, str(found.common)), lambda: remembered.files(*files),
                     lambda: _git(found.top, *ask))


def origin_url(root: Path) -> str | None:
    """Where the checkout's `origin` is (`git remote get-url origin`, with the user's rewrite rules applied); None
    when it has no such remote. Asked of git again when the repository's config or the user's changed."""
    found = _place(root)
    if found == NOWHERE:
        return None
    if not isinstance(found, Layout):
        said = _git(root, "remote", "get-url", "origin")
    else:
        said = _remember("origin-url", found, (found.common / "config", found.git_dir / "config.worktree",
                                               *_user_config()), ["remote", "get-url", "origin"])
    return said.strip() or None if said is not None else None


def origin_head(root: Path) -> str:
    """The branch the clone records as origin's default (`origin/HEAD`), by its short name; "" when it records
    none. Asked of git again when that ref's file changed (or the reftable's list, where a repository keeps one)."""
    ask = ["symbolic-ref", "--quiet", "--short", ORIGIN_HEAD]
    found = _place(root)
    if found == NOWHERE:
        return ""
    if not isinstance(found, Layout):
        said = _git(root, *ask)
    else:
        said = _remember("origin-head", found, (found.common / ORIGIN_HEAD, found.common / "reftable" /
                                                "tables.list"), ask)
    return (said or "").strip().removeprefix("origin/")


# ---- refs and objects, asked of the repository's reader -------------------------------------------------------------

class _Gone(Exception):
    """The reader did not answer (it ended, or its repository went): the question is one `git` call then."""


class _Reader:
    """One `git cat-file --batch` on a repository, for every thread: a question in, its object out."""

    def __init__(self, common: Path) -> None:
        self.common = common
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None

    def _exchange(self, spec: str) -> tuple[str, str, bytes] | None:
        if self._proc is not None and self._proc.poll() is not None:
            self.close()  # it ended since the last question: its pipes go with it
        if self._proc is None:
            self._proc = subprocess.Popen(["git", "--git-dir", str(self.common), "cat-file", "--batch"],
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        proc = self._proc
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(spec.encode() + b"\n")
        proc.stdin.flush()
        head = proc.stdout.readline()
        if not head.endswith(b"\n"):
            raise _Gone
        parts = head.decode(errors="replace").split()
        if len(parts) != 3 or not parts[2].isdigit():  # `<spec> missing`, `<spec> ambiguous`: git has no one object
            return None
        size = int(parts[2])
        body = proc.stdout.read(size + 1)
        if len(body) != size + 1:
            raise _Gone
        return parts[0], parts[1], body[:size]

    def ask(self, spec: str) -> tuple[str, str, bytes] | None:
        """(object id, type, content) of the object `spec` names now, None when it names none; _Gone when the reader
        cannot say. A reader that ended is started once more: a repository that is still there answers."""
        with self._lock:
            for _ in range(2):
                try:
                    return self._exchange(spec)
                except (OSError, ValueError, _Gone):
                    self.close()
            raise _Gone

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        for pipe in (proc.stdin, proc.stdout):
            try:
                if pipe is not None:
                    pipe.close()
            except OSError:
                pass
        try:
            proc.wait()  # its input closed: it ends
        except OSError:
            pass


_readers: dict[Path, _Reader] = {}
_readers_lock = threading.Lock()


def _reader(common: Path) -> _Reader:
    with _readers_lock:
        return _readers.setdefault(common, _Reader(common))


def close() -> None:
    """End every reader (the process is ending; a test's repository is going)."""
    with _readers_lock:
        readers = list(_readers.values())
        _readers.clear()
    for reader in readers:
        with reader._lock:
            reader.close()


_inherited: list[_Reader] = []  # a forked child's copies of its parent's readers: held, never asked, never ended


def _forget_inherited() -> None:
    """In a forked child: the parent's readers are the parent's, and two processes on one pipe read each other's
    answers. The child closes its own copies of their pipes, unflushed (a question half written when the fork came
    is the parent's to send; while the child held the pipe open the parent's reader could not end), and starts its
    own readers."""
    global _readers_lock, _kept
    for reader in _readers.values():
        proc = reader._proc
        for pipe in (proc.stdin, proc.stdout) if proc is not None else ():
            try:
                getattr(pipe, "raw", pipe).close()
            except (OSError, ValueError):
                pass
    _inherited.extend(_readers.values())
    _readers.clear()
    _readers_lock, _kept = threading.Lock(), remembered.Remembered()


atexit.register(close)
os.register_at_fork(after_in_child=_forget_inherited)


def _shared(rev: str) -> bool:
    """Whether every worktree of a repository reads `rev` the same: a ref all share, an origin branch, an object id."""
    if rev.startswith("refs/"):
        return not rev.startswith(OWN_REFS)
    return rev.startswith("origin/") or _OBJECT_ID.fullmatch(rev.split("^", 1)[0].split("~", 1)[0]) is not None


def _object(root: Path, spec: str, rev: str) -> tuple[str, str, bytes] | None:
    """The object `spec` names in `root`'s repository through its reader; _Gone when the reader is not the one to
    ask (`rev` is a linked worktree's own, the layout is not read from `.git`, the question holds a line break)."""
    found = _place(root)
    if found == NOWHERE:
        return None  # no repository: no object
    if not isinstance(found, Layout) or "\n" in spec or not (_shared(rev) or found.git_dir == found.common):
        raise _Gone  # the main checkout's own is the reader's too: it reads through that checkout's git dir
    return _reader(found.common).ask(spec)


def at(root: Path, ref: str) -> str | None:
    """The id of the object `ref` is at now (`git rev-parse --verify --quiet ref`); None when there is none."""
    try:
        got = _object(root, ref, ref)
        return got[0] if got is not None else None
    except _Gone:
        said = _git(root, "rev-parse", "--verify", "--quiet", ref)
        return said.strip() or None if said is not None else None


def commit(root: Path, rev: str) -> str | None:
    """The commit `rev` names now (`git rev-parse --verify --quiet rev^{commit}`); None when it names none."""
    spec = rev + "^{commit}"
    try:
        got = _object(root, spec, rev)
        return got[0] if got is not None and got[1] == "commit" else None
    except _Gone:
        said = _git(root, "rev-parse", "--verify", "--quiet", spec)
        return said.strip() or None if said is not None else None


def text(root: Path, rev: str, path: str, errors: str = "strict") -> str | None:
    """The file `path` as committed at `rev` (`git show rev:path`); None when the commit has no such file."""
    spec = f"{rev}:{path}"
    try:
        got = _object(root, spec, rev)
        return got[2].decode(errors=errors) if got is not None and got[1] == "blob" else None
    except _Gone:
        return _git(root, "show", spec, errors=errors)


def of_commit(root: Path, rev: str, *args: str, errors: str = "strict") -> str | None:
    """What `git <args>` says of the commit `rev` is at now, `{commit}` in `args` standing for its id: a listing of
    its tree, what a file held through its history. A commit never changes, so the answer is kept against the
    commit's id and git is asked again only when it is asked of another: one answer per question and repository,
    so what is kept does not grow with the commits asked of. None when `rev` names no commit, or git refuses."""
    found, now = layout(root), commit(root, rev)
    if now is None:
        return None
    asked = [arg.replace("{commit}", now) for arg in args]
    return _kept.ask(("of-commit", str(found.common if found is not None else root), *args), lambda: now,
                     lambda: _git(root, *asked, errors=errors))


def has(root: Path, rev: str, path: str) -> bool:
    """Whether the commit at `rev` holds `path` (`git cat-file -e rev:path`)."""
    spec = f"{rev}:{path}"
    try:
        return _object(root, spec, rev) is not None
    except _Gone:
        return _git(root, "cat-file", "-e", spec) is not None


def _git(root: Path, *args: str, errors: str = "strict") -> str | None:
    """One `git` call in `root`, for what nothing above can say: its output, None when it failed or `root` is not
    there."""
    try:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, errors=errors)
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None
