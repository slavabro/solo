"""The one writer of the branch `factory/config`, and its history. A change is applied in a worktree at the branch's
head, checked, committed and pushed as a fast-forward; a push the remote rejects because the branch moved means another
change landed first. Only a flow's script step calls `commit` (a face starts the action, an agent step may not:
guard.py)."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import confighome, tomledit
from . import gh as gh_mod

TRAILERS = ("Factory-By", "Factory-Why", "Factory-Run", "Factory-Change", "Factory-Kind", "Factory-Settings")
REMOTE_REF = f"refs/remotes/origin/{confighome.BRANCH}"
COMMITTED = "Committed"  # the first word of a step's result that committed a change: the faces read it back


class ConfigBranchError(Exception):
    """A change that did not land and will not by trying again: the reason in words (the step exits 1)."""


class Conflict(ConfigBranchError):
    """Another change landed first: nothing of this one did."""


class Refused(ConfigBranchError):
    """The remote refused the push for a reason of its own (a ruleset, a permission): git's words."""


class Transient(Exception):
    """The remote could not be asked or fetched: the step exits 75 (causes.TEMPFAIL) and its one rerun is safe."""


@dataclass(frozen=True)
class Entry:
    sha: str
    when: str  # ISO 8601
    title: str
    who: str
    why: str
    run: str
    change: str
    kind: str
    settings: tuple[str, ...]
    paths: tuple[str, ...]


def _git(args: list[str], cwd: Path, error: type[Exception] = ConfigBranchError) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        lines = (done.stderr or done.stdout).strip().splitlines()
        raise error(f"git {args[0]} failed: {lines[-1] if lines else f'exit {done.returncode}'}")
    return done.stdout.strip()


def _remote(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """A git call that asks the remote (ls-remote, fetch, push), through the one door every outside command takes
    (runner.outside: no prompt, the liveness bound). Unheard for the bound: Transient, the step's one rerun is safe."""
    from .runner import outside  # runner reads config, which reads this module's callers: imported when asked

    try:
        return outside(["git", *args], cwd=cwd)
    except subprocess.TimeoutExpired as e:
        raise Transient(f"git {args[0]} was not heard from for {e.timeout:.0f} s") from None


def _fetch(root: Path) -> None:
    fetched = _remote(["fetch", "--quiet", "origin", f"+refs/heads/{confighome.BRANCH}:{REMOTE_REF}"], root)
    if fetched.returncode:
        lines = (fetched.stderr or fetched.stdout).strip().splitlines()
        raise Transient(f"git fetch failed: {lines[-1] if lines else f'exit {fetched.returncode}'}")


def _local_head(root: Path) -> str:
    found = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{REMOTE_REF}^{{commit}}"], cwd=root,
                           capture_output=True, text=True)
    return found.stdout.strip() if found.returncode == 0 else ""


def head(root: Path) -> str:
    """The branch's head as the remote has it now; "" when the remote has no such branch. Transient when the remote
    cannot be asked: a writer never falls back to the last fetch."""
    asked = _remote(["ls-remote", "--exit-code", "origin", f"refs/heads/{confighome.BRANCH}"], root)
    if asked.returncode == 2:  # source: git-ls-remote(1), --exit-code: "exit with status 2 when no matching refs"
        return ""
    if asked.returncode:
        raise Transient(f"could not ask origin for {confighome.BRANCH}: {asked.stderr.strip()}")
    _fetch(root)
    return _local_head(root)


def _lost(root: Path, tip: str, code: str) -> str:
    """`tip` (the remote's head); ConfigBranchError when the remote has none but the project has moved, by this clone's
    last sight of the branch or by the code commit `code`'s own word (confighome.MARK): the remote lost its branch,
    so the writer fails closed rather than start a second history. The rule is confighome.branch_state's, the one the
    `config-history` read shows (config.lost), asked with origin's own answer; its words name the push that restores
    it."""
    from . import config  # its reader of `.factory.toml` at a commit (config never imports this module)

    text = config.text_at(root, code) if code else None
    state = confighome.branch_state(tip or _local_head(root), bool(tip),
                                    None if text is None else config.marked(text))
    if state is not None and state.saves_refused:
        raise ConfigBranchError(state.words)
    return tip


def _landed(root: Path, tip: str, key: str) -> dict[str, str] | None:
    """The commit this run's change already made, found by its key on the branch at `tip`."""
    found = _git(["log", "-1", "--format=%H", f"--grep=^Factory-Change: {key}$", tip], root)
    return {"sha": found, "branch": confighome.BRANCH, "title": _git(["log", "-1", "--format=%s", found], root)} \
        if found else None


def _message(title: str, body: str, trailers: dict[str, str]) -> str:
    lines = "\n".join(f"{k}: {' '.join(v.split())}" for k, v in trailers.items() if v)  # a trailer is one line
    return f"{title}\n\n{body}\n\n{lines}\n"


def commit(root: Path, folder: str, sha_of_code: str, change: Callable[[Path], tuple[list[str], str, str]],
           check: Callable[[Path], list[str]], *, key: str, run: str, kind: str, who: str, why: str,
           settings: tuple[str, ...] = ()) -> dict[str, str]:
    """`change(tree) -> (paths it may touch, title, body)` applied on the branch's head, then
    `check(tree) -> problems`, then committed and pushed. `key` (the change's `Factory-Change`) is what a retry is found by;
    `run` (its `Factory-Run`) the run whose script step writes it, the only kind of writer the branch has. {sha, branch, title}. ConfigBranchError (Conflict, Refused)
    says why it did not land; Transient when the remote could not be reached or the push failed on the transport. Safe to run again under the same `key`,
    one try after another or two at once."""
    tip = _lost(root, head(root), sha_of_code)
    if not tip:
        raise ConfigBranchError(f"{root.name} has no {confighome.BRANCH} branch: the settings change of kind `move` "
                                f"makes it")
    if landed := _landed(root, tip, key):
        return landed
    subprocess.run(["git", "worktree", "prune"], cwd=root, capture_output=True)  # a cancelled try's leftover
    scratch = Path(tempfile.mkdtemp(prefix="factory-config-")).resolve()
    tree = scratch / "tree"
    _git(["worktree", "add", "--quiet", "--detach", str(tree), tip], root)
    try:
        lay_pair(root, folder, sha_of_code, tree)  # the branch's side is the worktree itself
        allowed, title, body = change(tree)
        outside = [p for p in allowed if confighome.path_home(p, folder) != confighome.FACTORY]
        if outside:
            raise ConfigBranchError(f"the change touched {', '.join(sorted(outside))}: not on {confighome.BRANCH}")
        if problems := check(tree):
            raise ConfigBranchError("refused: " + "; ".join(problems))
        _git(["add", "--all", "--", *allowed], tree)
        if not _git(["diff", "--cached", "--name-only"], tree):
            raise ConfigBranchError("nothing to change: the branch already says that")
        trailers = {"Factory-By": who, "Factory-Why": why, "Factory-Run": run, "Factory-Change": key,
                    "Factory-Kind": kind, "Factory-Settings": ",".join(settings)}
        _git(["commit", "--quiet", "-m", _message(title, body, trailers)], tree)
        pushed = _remote(["push", "--porcelain", "origin", f"HEAD:refs/heads/{confighome.BRANCH}"], tree)
        if pushed.returncode == 0:
            sha = _git(["rev-parse", "HEAD"], tree)
            _git(["update-ref", REMOTE_REF, sha], root)  # the branch as this clone last saw it: what it reads next
            return {"sha": sha, "branch": confighome.BRANCH, "title": title}
        now = head(root)  # Transient when the remote cannot be asked: the rerun finds the key or tries again
        if landed := _landed(root, now, key):
            return landed  # another try of this step landed it
        if now != tip:
            raise Conflict("another change landed first, so this one did not: read the branch again and repeat it")
        rejected = [ln for ln in pushed.stdout.splitlines() if ln.startswith("!")]  # source: git-push(1), --porcelain
        lines = pushed.stderr.strip().splitlines()
        said = lines[-1] if lines else f"exit {pushed.returncode}"
        if rejected:
            raise Refused(f"the remote refused the push: {rejected[0].split(chr(9))[-1]} ({said})")
        raise Transient(f"the push did not reach origin: {said}")  # the transport, not the remote's say
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=root, capture_output=True)
        shutil.rmtree(scratch, ignore_errors=True)


def lay(root: Path, commit: str, paths: list[str], into: Path) -> None:
    """`paths` of `commit` (those it has) laid into the folder `into`: the one way a commit's files are laid out to be
    read (a run's tree, the writer's tree, the pair `factory sdlc check` reads)."""
    listed = subprocess.run(["git", "ls-tree", "--name-only", commit, "--", *paths], cwd=root, capture_output=True,
                            text=True)
    present = [p for p in listed.stdout.splitlines() if p] if listed.returncode == 0 else []
    if not present:
        return
    archive = subprocess.run(["git", "archive", "--format=tar", commit, "--", *present], cwd=root, capture_output=True)
    if archive.returncode:
        raise ConfigBranchError(f"git archive {commit} failed")
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(into, filter="data")


def lay_code(root: Path, sha: str, tree: Path, folder: str) -> None:
    """The code commit's files a flow reads that are not the branch's (`.factory.toml`, the SDLC folder's blocks and
    templates, the skills), laid beside it (never staged), so the resolved flows can be loaded and checked in one
    folder."""
    from . import config  # its reader of `[sdlc] skills_dirs` (config never imports this module)

    shown = subprocess.run(["git", "show", f"{sha}:{confighome.CODE_FILE}"], cwd=root, capture_output=True, text=True)
    skills = config.parse(root, shown.stdout if shown.returncode == 0 else None, Path(confighome.CODE_FILE),
                          "", settings="").sdlc.skills_dirs
    listed = _git(["ls-tree", "-r", "--name-only", sha], root).splitlines()
    wanted = [p for p in listed if confighome.path_home(p, folder) == confighome.CODE
              and (p == confighome.CODE_FILE or p.startswith(f"{folder}/") or any(p.startswith(f"{d}/") for d in skills))]
    if wanted:
        lay(root, sha, wanted, tree)


def lay_branch(root: Path, folder: str, into: Path, *, config: str = "",
               files: Mapping[str, str] | None = None) -> None:
    """The config branch's side of a pair laid into `into`, over the code side already there (lay_code, or a checkout's
    mirror): its paths (confighome.FACTORY_PATHS) from the commit `config`, or `files` (path from the repo's root ->
    text: a change not yet committed), or neither when `into` is the branch's own worktree; then its `settings.toml`
    when it has none: the factory's half of the commit's own `.factory.toml` (`split`), which only a code commit from
    before the move has (the move's first commit is laid so, and a run pinned before the move reads its files so),
    else an empty one, so `config.load(into)` reads this pair alone and never the last fetch."""
    from . import config as config_mod  # its reader of a commit's `.factory.toml` (config never imports this module)

    if config:
        lay(root, config, [f"{folder}/{p}" for p in confighome.FACTORY_PATHS], into)
    for rel, text in (files or {}).items():
        (into / rel).parent.mkdir(parents=True, exist_ok=True)
        (into / rel).write_text(text)
    own = into / folder / confighome.SETTINGS_FILE
    if not own.is_file():
        own.parent.mkdir(parents=True, exist_ok=True)
        own.write_text(split(config_mod.text_at(root, config) or "")[1] if config else "")


def split(text: str) -> tuple[str, str, tuple[str, ...]]:
    """`.factory.toml`'s text as the two homes' files: (what stays with the code, `<dir>/settings.toml`'s text, the
    settings carried across), each keeping what it says as written."""
    from . import config as config_mod  # its reader of a value as written (config never imports this module)

    raw = tomllib.loads(text or "")
    carried = [p for p, _ in confighome.leaves(raw) if confighome.home(p) == confighome.FACTORY]
    whole = [s for s in raw if confighome.home((s,)) == confighome.FACTORY
             and not any(p[0] == s and confighome.home(p) == confighome.CODE for p, _ in confighome.leaves(raw))]
    code, factory = text, {}
    for section in whole:
        code = tomledit.set_table(code, (section,), "")
    for path in carried:
        if path[0] in whole:
            continue
        value = config_mod.as_written(text, ".".join(path))
        tables = isinstance(value, dict) or (isinstance(value, list) and value and all(isinstance(v, dict) for v in value))
        code = tomledit.set_table(code, path, "") if tables else tomledit.set_key(code, path[:-1], path[-1], None)
    for path in carried:
        node = factory
        for part in path[:-1]:
            node = node.setdefault(part, {})
        node[path[-1]] = config_mod.as_written(text, ".".join(path))
    for env in (raw.get("deploy") or {}).get("environments") or {}:  # each environment named on the branch, even one
        # whose keys all stay with the code (its health path) or are left at their defaults
        factory.setdefault("deploy", {}).setdefault("environments", {}).setdefault(env, {})
    settings = "\n".join(tomledit.table_text((section,), body).strip("\n") + "\n" for section, body in factory.items())
    return code, settings, tuple(".".join(p) for p in carried)


def lay_pair(root: Path, folder: str, code: str, into: Path, *, config: str = "",
             files: Mapping[str, str] | None = None) -> None:
    """The code commit `code` and the config branch laid into one folder to be read or written: the one way a pair is
    laid (a run's tree, the writer's worktree, the engine's `config-check`). The code side is `lay_code`; the branch's
    side is `lay_branch` (`config`, `files` or the worktree's own)."""
    lay_code(root, code, into, folder)
    lay_branch(root, folder, into, config=config, files=files)


def undone(root: Path, sha: str) -> list[tuple[str, str | None, str | None]]:
    """Each file commit `sha` changed: (its path, its text at `sha`, its text before it), None where it is absent.
    What undoing the change writes back (`inverse`) and what its preview shows, read once here."""
    def at(ref: str, path: str) -> str | None:
        shown = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=root, capture_output=True, text=True)
        return shown.stdout if shown.returncode == 0 else None

    paths = _git(["diff-tree", "--no-commit-id", "--name-only", "-r", sha], root).splitlines()
    return [(path, at(sha, path), at(f"{sha}^", path)) for path in paths]


def log(root: Path) -> list[Entry]:
    """Every change on the branch as last fetched, newest first: who, why, which run, its kind, the settings it
    changed and the files it touched. A read: it never fetches and never fails for a missing branch."""
    tip = _local_head(root)
    if not tip:
        return []
    sep, start = "\x01", "\x00"  # never whitespace: the output is stripped, and \x1c-\x1f count as whitespace
    fmt = "%x00" + "%x01".join(["%H", "%cI", "%s"] + [f"%(trailers:key={t},valueonly,separator=%x2C)" for t in TRAILERS])
    out = _git(["log", f"--format={fmt}", "--name-only", "--no-renames", tip], root)
    entries = []
    for block in out.split(start)[1:]:  # each commit's line, then the files it touched
        head_line, _, names = block.strip("\n").partition("\n")
        parts = head_line.split(sep)
        if len(parts) < 3 + len(TRAILERS):
            continue
        sha, when, title, who, why, run, change, kind, settings = (p.strip() for p in parts[:9])
        entries.append(Entry(sha, when, title, who, why, run, change, kind,
                             tuple(s for s in settings.split(",") if s), tuple(n for n in names.splitlines() if n)))
    return entries


def blocked_by(entries: list[Entry]) -> dict[str, Entry]:
    """For each change whose revert the writer would refuse, the nearest later change that touched one of its files
    (the one to undo first); the move maps to itself. A face shows the reason instead of a button."""
    out: dict[str, Entry] = {}
    seen: dict[str, int] = {}  # path -> the place of the nearest later change that wrote it
    for n, e in enumerate(entries):  # newest first
        if e.kind == "move":
            out[e.sha] = e
        elif later := [seen[p] for p in e.paths if p in seen]:
            out[e.sha] = entries[max(later)]  # the nearest: the oldest of the later ones
        for p in e.paths:
            seen[p] = n
    return out


def last_set(entries: list[Entry]) -> dict[str, Entry]:
    """Each setting's newest change: who set it, when and why. A setting no change names is absent, never ""."""
    out: dict[str, Entry] = {}
    for e in entries:  # newest first
        for s in e.settings:
            out.setdefault(s, e)
    return out


def inverse(root: Path, folder: str, sha: str) -> Callable[[Path], tuple[list[str], str, str]]:
    """The change that writes back what commit `sha` changed. Refuses, naming the path, one a later change touched.
    The revert kind commits it with the reverted entry's settings, so who set each one reads the revert."""
    def change(tree: Path) -> tuple[list[str], str, str]:
        files = undone(root, sha)
        for path, made, before in files:
            now = (tree / path).read_text() if (tree / path).is_file() else None
            if now != made:
                raise ConfigBranchError(f"{path} changed after {sha[:12]}: revert the later change first")
            if before is not None:
                (tree / path).parent.mkdir(parents=True, exist_ok=True)
                (tree / path).write_text(before)
            else:
                (tree / path).unlink()
        title = _git(["log", "-1", "--format=%s", sha], root)
        return [path for path, _, _ in files], f"undo: {title}", f"Reverts {sha}."
    return change


def files(tree: Path, folder: str) -> dict[str, str]:
    """The branch's files in `tree` (every confighome.FACTORY_PATHS entry under `folder`), as text by their paths from
    the repo's root: what the engine is asked whether its build reads (the `config-check` read)."""
    out: dict[str, str] = {}
    for entry in confighome.FACTORY_PATHS:
        base = tree / folder / entry
        found = sorted(p for p in base.rglob("*") if p.is_file()) if base.is_dir() else [base] if base.is_file() else []
        for path in found:
            out[str(path.relative_to(tree))] = path.read_text()
    return out


def _moved(root: Path, tip: str) -> Entry | None:
    """The move's own commit on the branch at `tip`, None when it has none."""
    found = _git(["log", "-1", "--format=%H", "--grep=^Factory-Kind: move$", tip], root)
    return next((e for e in log(root) if e.sha == found), None) if found else None


def ensure(root: Path, tree_files: dict[str, str], *, code: str, key: str, who: str, why: str,
           settings: tuple[str, ...], title: str, body: str,
           forge: Callable[[Path, str], object] | None = None) -> dict[str, str]:
    """Make the branch for the move, check then act: its first commit holds `tree_files` (path from the repo's root ->
    text), carried from the code commit `code`, of kind `move` under the run's `key`, and the forge's ruleset guards
    it. A branch the remote has already is pushed nothing: the move of this run is answered with its commit, another
    run's is refused naming its date, and a ruleset found by name is made again by none. A branch the remote lost is
    never made again (`_lost`). {sha, branch, title, guarded}; Transient as `commit`."""
    tip = _lost(root, head(root), code)
    if tip:
        made = _landed(root, tip, key)
        if made is None:
            earlier = _moved(root, tip)
            raise ConfigBranchError(f"already moved on {earlier.when[:10]}" if earlier else
                                    f"{confighome.BRANCH} is there already, made by hand: nothing is moved onto it")
    else:
        made = _root_commit(root, tree_files, title, body, {
            "Factory-By": who, "Factory-Why": why, "Factory-Run": key, "Factory-Change": key,
            "Factory-Kind": "move", "Factory-Settings": ",".join(settings)})
    try:
        (forge or gh_mod.ensure_ruleset)(root, confighome.BRANCH)  # the forge provider's: the one code that asks it
        guarded = "yes"
    except gh_mod.NoRulesets as e:
        guarded = f"no: {e}"
    except gh_mod.GhError as e:
        raise Transient(f"the ruleset of {confighome.BRANCH} could not be asked for: {e}") from None
    return {**made, "guarded": guarded}


def _root_commit(root: Path, tree_files: dict[str, str], title: str, body: str,
                 trailers: dict[str, str]) -> dict[str, str]:
    """The branch's first commit, made from `tree_files` alone (no worktree, nothing of the checkout's), pushed as the
    branch's creation; one that landed meanwhile under the same key is the answer."""
    index = Path(tempfile.mkdtemp(prefix="factory-config-index-")).resolve()
    try:
        env = {**os.environ, "GIT_INDEX_FILE": str(index / "index")}
        for path, text in sorted(tree_files.items()):
            blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=root, input=text, capture_output=True,
                                  text=True, check=True).stdout.strip()
            subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}"], cwd=root, env=env,
                           capture_output=True, check=True)
        tree = subprocess.run(["git", "write-tree"], cwd=root, env=env, capture_output=True, text=True,
                              check=True).stdout.strip()
    except subprocess.CalledProcessError as e:
        raise ConfigBranchError(f"the branch's files could not be written: {(e.stderr or '').strip()}") from None
    finally:
        shutil.rmtree(index, ignore_errors=True)
    sha = _git(["commit-tree", tree, "-m", _message(title, body, trailers)], root)
    pushed = _remote(["push", "--porcelain", "origin", f"{sha}:refs/heads/{confighome.BRANCH}"], root)
    if pushed.returncode == 0:
        _fetch(root)
        return {"sha": sha, "branch": confighome.BRANCH, "title": title}
    now = head(root)
    if now and (landed := _landed(root, now, trailers["Factory-Change"])):
        return landed
    if now:
        raise Conflict("another change made the branch first, so this move did not land: read the branch again")
    lines = pushed.stderr.strip().splitlines()
    said = lines[-1] if lines else f"exit {pushed.returncode}"
    if any(ln.startswith("!") for ln in pushed.stdout.splitlines()):
        raise Refused(f"the remote refused the push: {said}")
    raise Transient(f"the push did not reach origin: {said}")
