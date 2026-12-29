# #885: A run open when its project moves to the config branch keeps reading its settings

**Design:** drafting

## Description

A run pinned before its project moved has a code pin and no config pin. Once its branch merges main, its checkout says
"moved" and its `.factory/` folder is empty. The one reader of the factory files (`projectfacts.side`, task 879) then
finds no config pin, falls back to that empty folder, and `config.load` refuses every `factory` command in the run.
The root cause: the move makes a config commit for runs that start after it, and none for the runs open at that
moment, and the reader has no rule for a run that has a code pin but no config pin. The fix has three parts. The
reader reads such a run's factory files at its code pin, laid out the new way. The move's own step pins every open run
to the config commit holding those same files. The move gets a preview of its own (`config-move`) that names the runs
it will pin.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/configbranch.py` | Modify | Moves `split` here from settingskinds, so laying out a commit the new way has one owner. `lay_branch` now writes a pre-move code commit's `settings.toml` from the factory half of its `.factory.toml`. `_tree` is taken out of `_root_commit`. New `side_commit` gives the config commit a run pinned before the move reads. |
| 2 | `plugins/factory/sfactory/settingskinds.py` | Modify | `split` is removed (callers use `configbranch.split`). `_moving` lays the default branch's side through `lay_branch`, pins the open runs (`flow.pin_moved`) after the branch is made, and returns `pinned`. |
| 3 | `plugins/factory/sfactory/flow.py` | Modify | `_refs` becomes a module function. New `before_move` lists the open runs that have a code pin and no config pin. New `pin_moved` gives each of them its config pin, and pins none twice. |
| 4 | `plugins/factory/sfactory/projectfacts.py` | Modify | `side` reads a run's code pin when the run was pinned before the move and its checkout has since taken the move in. One `for-each-ref`, as before. |
| 5 | `plugins/factory/sfactory/config.py` | Modify | `laid` keeps code pins' laid trees too. `load` names the run when it refuses a run that has no pin at all. |
| 6 | `plugins/factory/sfactory/cli.py` | Modify | The settings-change step's result names the runs the move pinned. `factory config move` calls the new `config-move` action. |
| 7 | `engine/engine/ops.py` | Modify | New `config_move_preview`: the settings the move carries and the runs it pins. New `config_move`: starts settings.change kind move, checked as its preview was. |
| 8 | `engine/engine/api.py` | Modify | New action `config-move` with its preview, beside `config-revert`. |
| 9 | `engine/engine/desk/server.py` | Modify | `config-move` gets the same confirm page and the same return to the Settings tab as `config-revert`. |
| 10 | `engine/engine/desk/settings_pages.py` | Modify | The history's "Move them to the config branch…" button opens the `config-move` confirm page. The page then says that the move's run has started. |
| 11 | `engine/engine/desk/pages.py` | Modify | Adds `config-move` to the actions and confirm lists, its question and yes button, and the words for its preview rows. |
| 12 | `engine/engine/desk/samples.py` | Modify | Adds a sample of the move's confirm page (`confirm-move`), so the look can see it. |
| 13 | `tests/test_factory_side.py` | Modify | Tests for a run pinned before the move: its branch merges main and it still reads its files; it never merges and reads as before; a run with no pin is refused, naming it. |
| 14 | `tests/test_settings_kinds.py` | Modify | Tests that the move pins every open run to the config commit holding its own files, and that a second move run pins none twice. |
| 15 | `engine/tests/test_api.py` | Modify | Tests that the `config-move` preview names the runs it pins and is refused once the project has moved. |
| 16 | `engine/tests/test_every_face.py` | Modify | `factory config move` now calls `config-move`, which is in the one table. |
| 17 | `engine/tests/test_desk.py` | Modify | The unmoved Settings tab offers the move through `config-move`, and its confirm page lists the runs it pins. |
| 18 | `docs/factory-toml.md` | Modify | Two paragraphs: the move pins the runs open at it, and a run pinned before the move reads its code commit's files. |

## Technical Design

### What happens now, and after

```
run r pinned at code C (before the move) ── branch merges main ──▶ checkout: .factory.toml says moved, .factory/ empty
  now:   side() → config pin? none → "" → reads the empty folder → config.load: settings None + marked → ConfigError
  after: side() → config pin? none → code pin C (checkout says moved) → config.laid(C) lays C's files the new way
         the move's step: pin_moved → PIN_CONFIG/r = side_commit(C) → side() reads it like any run's config pin
```

The engine itself never failed: it reads a run's pair through `config.pinned_revision` and `flow.at_ref`, and
`(C, "")` reads `C` alone. Only the reader of the checkout failed: `config.load(root)` through `factory_folder` and
`projectfacts.side`, which the CLI, the task settings, the bindings, `sdlc.load` and the gh hook use. The fix is in
that reader, plus the move's step that gives each open run its config pin.

**Laid out the new way, one owner.** `configbranch.lay_branch(config=X)` lays `X`'s `<folder>/FACTORY_PATHS`. It now
also writes `settings.toml` when `X` has none: the factory half of `X`'s `.factory.toml` (`split`), and `""` for a
config commit, which has no `.factory.toml`. Laid on a pre-move code commit, it gives exactly the files the move
carries to the branch. `_moving` therefore builds its first commit through `lay_branch` too, so the move, the reader
and the run's config pin all lay a commit out by one function.

**The move's step pins the open runs.** After `configbranch.ensure` returns the move's commit, `flow.pin_moved` lists
the runs with a code pin and no config pin (`before_move`). These are the runs open in this clone that started
before the move. For each one, `configbranch.side_commit` lays its code commit out the new way:

- if that tree is the move commit's tree (the usual case), the run is pinned to the move commit;
- otherwise (the run started at an older main, whose flows or settings differ), it is pinned to a commit of its own
  side. That commit is a child of the move commit, made here and pushed nowhere; the pin keeps it.

The update is one `git update-ref --stdin` transaction: `verify` the code pin, `create` the config pin. So a run that
ended meanwhile is skipped, and a run already pinned is never pinned twice. The step's result names the runs it
pinned, which is the run's record.

**The preview.** The move gets its own action, `config-move`, as the undo has `config-revert`. Its preview
(`ops.config_move_preview`) lists the settings it carries and `pins`, the runs `flow.before_move` names in the
engine's clone, which is the same list the step pins. The Desk's button, `factory config move` and the API all use it.
The confirm page draws the preview with the generic `preview_rows`.

| Decision | Choice | Rationale |
|---|---|---|
| What an open run is pinned to | The move commit when its code commit's side has the same tree; else a local commit of its own side | The ask says "the same content the run already reads, laid out the new way". Pinning every run to the move commit would give a run started at an older main newer flows partway through. Equal trees, the usual case, reuse the move commit. |
| Where "open runs" comes from | The pin refs: a code pin with no config pin (`flow.before_move`) | The pins are the state of which runs are open in this clone (`unpin_run` removes them when a run ends). No runlog query, no count. |
| The reader's safety net | `side` returns the code pin only when the checkout says moved | A run that never merges main keeps reading its own folder, as before (acceptance 2). A run in a clone the move did not run in (another machine) still reads its own files. |
| Who lays a commit out the new way | `configbranch.lay_branch` (with `split` moved beside it) | It is already "the one way a commit's files are laid". The move, the reader and `side_commit` all use it, so the same commit is always laid the same way. |
| The move's preview | A `config-move` action like `config-revert`, drawn by the generic confirm page | The generic `act` plan has no kind-specific preview. Adding one to every action is more than this needs. |
| Laid trees of code pins | `config.laid` keeps the commits that `PIN` refs read | Otherwise another reader's clean-up would delete a run's laid tree while it is being read. |

### Code Examples

```python
# plugins/factory/sfactory/projectfacts.py  (replaces config_commit and side; adds _refs, _config_of, _says_moved)
def _refs(root: Path, run: str) -> dict[str, str]:
    """The run's two pins (none when `run` is "") and the config branch as last fetched, by ref name -> commit: one
    `git for-each-ref`; {} where `root` is no repo."""
    names = [*((f"{PIN}/{run}", f"{PIN_CONFIG}/{run}") if run else ()), FETCHED]
    try:
        found = subprocess.run(["git", "for-each-ref", "--format=%(refname) %(objectname)", *names], cwd=root,
                               capture_output=True, text=True)
    except OSError:  # no such folder: nothing is committed there
        return {}
    return dict(line.split(" ", 1) for line in found.stdout.splitlines()) if found.returncode == 0 else {}


def _config_of(have: Mapping[str, str], run: str) -> str:
    """`config_commit`'s answer from the refs `_refs` read."""
    if run and f"{PIN}/{run}" in have:
        return have.get(f"{PIN_CONFIG}/{run}", "")
    return f"origin/{confighome.BRANCH}" if FETCHED in have else ""


def config_commit(root: Path, run: str | None = None) -> str:
    """The config commit a project's factory files are read at in the clone at `root`, the one answer: the run's own
    pin (`run`; None: FLOW_RUN's, "": none; "" for a run pinned before its project moved, whose pair is its code commit
    alone), else the config branch as last fetched (`origin/factory/config`); "" when there is neither. One
    `git for-each-ref`."""
    run = os.environ.get(FLOW_RUN, "") if run is None else run
    return _config_of(_refs(root, run), run)


def side(root: Path, folder: str) -> str:
    """Where a project's factory files (confighome.FACTORY_PATHS) are read in `root`, the one rule: "" for its folder
    `<root>/<folder>` itself, when that holds them (a tree laid with the branch's side always has `settings.toml`) or
    there is nothing else to read; else the config commit (`config_commit`); else, for a run pinned before its project
    moved (a code pin, no config pin) whose checkout has since taken the move in (its `.factory.toml` says so, and its
    folder holds none of them), the run's code commit, where they are: `config.laid` lays it out the new way
    (configbranch.lay_branch), the files the run read at its start. A copy left in a checkout's folder after the move
    is never read (`factory sdlc check` names it). One `git for-each-ref`."""
    if (root / folder / confighome.SETTINGS_FILE).is_file():
        return ""
    run = os.environ.get(FLOW_RUN, "")
    have = _refs(root, run)
    if commit := _config_of(have, run):
        return commit
    return have.get(f"{PIN}/{run}", "") if run and _says_moved(root) else ""


def _says_moved(root: Path) -> bool:
    """Whether the checkout's `.factory.toml` says the project has moved (confighome.MARK); a missing or broken one
    says nothing (its reader refuses it with the parser's words)."""
    try:
        return confighome.marked(tomllib.loads((root / CONFIG_NAME).read_text()))
    except (OSError, tomllib.TOMLDecodeError):
        return False
```

```python
# plugins/factory/sfactory/config.py  (load: names the run it refuses; laid: keeps the code pins' trees)
def load(root: Path, project: str | None = None) -> Config:
    """The checkout's config. `project`: its repository's id when `root` is not a checkout of it (an extracted tree).
    The factory's settings: `<dir>/settings.toml` where the project's factory files are read (`factory_folder`: the
    folder when it holds them, a run's pinned config commit, the config branch as last fetched, a run's code commit
    from before the move laid out the new way), else `.factory.toml` alone (not moved). A run refused here that is
    pinned to nothing in `root` is named, so the words say which run has no pin."""
    path = root.resolve() / CONFIG_NAME
    code = path.read_text() if path.is_file() else None
    folder = sdlc_folder(code)
    own = factory_folder(root, folder) / confighome.SETTINGS_FILE  # a config commit's laid side always has one
    try:
        return parse_pair(root, code, path, project, settings=own.read_text() if own.is_file() else None)
    except ConfigError as e:
        run = os.environ.get(FLOW_RUN, "")
        if run and not pinned(root, run):
            raise ConfigError(f"run {run} has no pin in {root}, neither its code commit nor its config commit: "
                              f"{e}") from None
        raise


def laid(root: Path, commit: str, folder: str) -> Path:
    """The commit `commit`'s side laid out in the clone's git folder (`<git common dir>/factory/config/<sha>`), once
    per commit and read-only: a file a reader is handed (a flow, an agent's guidance) is a real file, the same in
    every worktree of the clone and for every reader of that commit. `commit` is a config commit, or a run's code
    commit from before the move (configbranch.lay_branch lays it out the new way). Laid beside, then put in place in
    one rename, so a reader never sees half of it; the commits no ref reads any more (the fetched branch, a run's
    pins) are taken away."""
    from . import configbranch  # the one way a commit's files are laid (configbranch reads config, never the reverse)

    got = subprocess.run(["git", "rev-parse", "--git-common-dir", f"{commit}^{{commit}}"], cwd=root,
                         capture_output=True, text=True)
    if got.returncode or len(got.stdout.split()) != 2:
        raise ConfigError(f"{commit}: not a commit in {root}: {got.stderr.strip()}")
    common, sha = got.stdout.split()
    home = (root / common).resolve() / LAID
    there = home / sha
    if (there / folder / confighome.SETTINGS_FILE).is_file():
        return there
    home.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=f".{sha}-", dir=home))
    configbranch.lay_branch(root, folder, scratch, config=sha)
    for laid_file in (p for p in scratch.rglob("*") if p.is_file()):
        laid_file.chmod(0o444)  # a reader's copy: changes go through a settings or flow change run
    try:
        scratch.rename(there)
    except OSError:  # another reader laid it first: theirs is the same commit's
        shutil.rmtree(scratch, ignore_errors=True)
    read = subprocess.run(["git", "for-each-ref", "--format=%(objectname)", projectfacts.FETCHED, PIN_CONFIG, PIN],
                          cwd=root, capture_output=True, text=True)
    kept = {sha, *read.stdout.split()}
    for old in home.iterdir():
        if not old.name.startswith(".") and old.name not in kept:
            shutil.rmtree(old, ignore_errors=True)
    return there
```

```python
# plugins/factory/sfactory/configbranch.py  (imports: add `import tomllib` and `tomledit` to `from . import ...`)
from . import confighome, tomledit
from . import gh as gh_mod


def _text(root: Path, ref: str, path: str) -> str:
    """`path`'s text as committed at `ref`; "" when it has none."""
    shown = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=root, capture_output=True, text=True)
    return shown.stdout if shown.returncode == 0 else ""


def lay_branch(root: Path, folder: str, into: Path, *, config: str = "",
               files: Mapping[str, str] | None = None) -> None:
    """The config branch's side of a pair laid into `into`, over the code side already there (lay_code, or a checkout's
    mirror): its paths (confighome.FACTORY_PATHS) from the commit `config`, or `files` (path from the repo's root ->
    text: a change not yet committed), or neither when `into` is the branch's own worktree; then its `settings.toml`
    when it has none: the factory's half of the commit's own `.factory.toml` (`split`) when `config` is a code commit
    from before the move (the move's first commit is laid so, and a run pinned before the move reads its own files
    so), else an empty one, so `config.load(into)` reads this pair alone and never the last fetch."""
    if config:
        lay(root, config, [f"{folder}/{p}" for p in confighome.FACTORY_PATHS], into)
    for rel, text in (files or {}).items():
        (into / rel).parent.mkdir(parents=True, exist_ok=True)
        (into / rel).write_text(text)
    own = into / folder / confighome.SETTINGS_FILE
    if not own.is_file():
        own.parent.mkdir(parents=True, exist_ok=True)
        own.write_text(split(_text(root, config, confighome.CODE_FILE))[1] if config else "")


def split(text: str) -> tuple[str, str, tuple[str, ...]]:
    """`.factory.toml`'s text as the two homes' files: (what stays with the code, `<dir>/settings.toml`'s text, the
    settings carried across), each keeping what it says as written."""
    from . import config as config_mod  # its reader of a value as written (config never imports this module at load)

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


def side_commit(root: Path, folder: str, code: str, made: str) -> str:
    """The config commit a run pinned at the code commit `code` reads once its project has moved: the move's own
    commit `made` when `code`'s side laid out the new way (`lay_branch`) is the same tree, else a commit of that side,
    a child of `made`, made here and pushed nowhere: the run's pin keeps it, and `config.laid` lays it as any other."""
    with tempfile.TemporaryDirectory(prefix="factory-side-") as tmp:
        lay_branch(root, folder, Path(tmp), config=code)
        tree = _tree(root, files(Path(tmp), folder))
    if tree == _git(["rev-parse", f"{made}^{{tree}}"], root):
        return made
    return _git(["commit-tree", tree, "-p", made, "-m", _message(
        f"the settings and flows of {code[:12]}, as the move lays them",
        f"What a run pinned at {code} before the move reads to its end. No branch holds it: the run's pin does.",
        {})], root)


def _tree(root: Path, tree_files: Mapping[str, str]) -> str:
    """A tree object of `tree_files` (path from the repo's root -> text) alone, written through an index of its own:
    nothing of the checkout's."""
    index = Path(tempfile.mkdtemp(prefix="factory-config-index-")).resolve()
    try:
        env = {**os.environ, "GIT_INDEX_FILE": str(index / "index")}
        for path, text in sorted(tree_files.items()):
            blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=root, input=text, capture_output=True,
                                  text=True, check=True).stdout.strip()
            subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}"], cwd=root, env=env,
                           capture_output=True, check=True)
        return subprocess.run(["git", "write-tree"], cwd=root, env=env, capture_output=True, text=True,
                              check=True).stdout.strip()
    except subprocess.CalledProcessError as e:
        raise ConfigBranchError(f"the branch's files could not be written: {(e.stderr or '').strip()}") from None
    finally:
        shutil.rmtree(index, ignore_errors=True)


def _root_commit(root: Path, tree_files: dict[str, str], title: str, body: str,
                 trailers: dict[str, str]) -> dict[str, str]:
    """The branch's first commit, made from `tree_files` alone (`_tree`), pushed as the branch's creation; one that
    landed meanwhile under the same key is the answer."""
    sha = _git(["commit-tree", _tree(root, tree_files), "-m", _message(title, body, trailers)], root)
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
```

```python
# plugins/factory/sfactory/flow.py  (replaces _pinned; adds _refs, before_move, pin_moved beside pin_run)
def _refs(root: Path, namespace: str) -> dict[str, str]:
    """Each ref under `namespace` by its name below it (a run's id) -> its commit; {} where `root` is no repo."""
    try:
        out = subprocess.run(["git", "for-each-ref", "--format=%(refname) %(objectname)", namespace], cwd=root,
                             capture_output=True, text=True)
    except OSError:  # the repo is gone: none of its runs is open
        return {}
    rows = (line.split() for line in out.stdout.splitlines()) if out.returncode == 0 else iter(())
    return {r[0].removeprefix(f"{namespace}/"): r[1] for r in rows if len(r) == 2}


def _pinned(root: Path) -> set[tuple[str, str]]:
    """The (code, config) pairs the repo's open flow runs are pinned to: the trees still wanted besides the newest."""
    code, config = _refs(root, config_mod.PIN), _refs(root, config_mod.PIN_CONFIG)
    return {(sha, config.get(run, "")) for run, sha in code.items()}


def before_move(root: Path) -> dict[str, str]:
    """The open runs of the repo at `root` pinned before their project moved (a code pin, no config pin): each run's
    id -> its code commit. What the move pins (`pin_moved`) and what its preview names."""
    config = _refs(root, config_mod.PIN_CONFIG)
    return {run: sha for run, sha in _refs(root, config_mod.PIN).items() if run not in config}


def pin_moved(root: Path, folder: str, made: str) -> tuple[str, ...]:
    """The move's own step: each run open now that was pinned before it (`before_move`) gets the config commit it
    reads from now on, its own files laid out the new way (configbranch.side_commit, `made` the move's commit), so its
    pair holds to its end whatever its branch merges. One transaction per run: its code pin still there (a run that
    ended meanwhile is left out), its config pin created (one already there is never moved). Run again, it pins none
    twice. The ids it pinned, in order."""
    done: list[str] = []
    for run, code in sorted(before_move(root).items()):
        try:
            sha = configbranch.side_commit(root, folder, code, made)
        except configbranch.ConfigBranchError as e:
            raise FlowError(f"could not pin run {run}: {e}") from None
        moved = subprocess.run(["git", "update-ref", "--stdin"], cwd=root, capture_output=True, text=True,
                               input=f"start\nverify {config_mod.PIN}/{run} {code}\n"
                                     f"create {config_mod.PIN_CONFIG}/{run} {sha}\ncommit\n")
        if moved.returncode == 0:
            done.append(run)
        elif pinned(root, run) == code and not config_mod.pinned_revision(root, run).config:
            raise FlowError(f"could not pin run {run}: {moved.stderr.strip()}")
    return tuple(done)
```

```python
# plugins/factory/sfactory/settingskinds.py  (_moving; `split` is deleted here, _move calls configbranch.split)
def _move(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    """The second half of the move, as a PR off the default branch: the factory's settings and the branch's paths
    taken out of it (they are read from the config branch from the move's commit on). The first half is
    `configbranch.ensure` (`publish`)."""
    _no_name("move", name)
    if fields:
        raise KindError(f"a move takes no fields (given {', '.join(sorted(fields))})")

    def change(tree: Path) -> tuple[list[str], str, str]:
        path = tree / CONFIG_NAME
        before = path.read_text() if path.is_file() else ""
        code, _, carried = configbranch.split(before)
        code = tomledit.set_key(code, confighome.MARK[:-1], confighome.MARK[-1], confighome.BRANCH,
                                create=True)  # the code's own word that it has moved
        touched = [CONFIG_NAME] if code != before else []
        if touched:
            path.write_text(code)
        for entry in confighome.FACTORY_PATHS:
            found = tree / cfg.sdlc.dir / entry
            if found.exists():
                listed = [p for p in found.rglob("*") if p.is_file()] if found.is_dir() else [found]
                touched += [str(p.relative_to(tree)) for p in listed]
                for p in listed:
                    p.unlink()
        if not touched:
            raise KindError("nothing to change: the default branch holds nothing the config branch does")
        return touched, f"move: {len(carried)} settings and the flows to {confighome.BRANCH}", (
            f"The project's settings of how the factory works here, and its flows, guidance, practices and tracker "
            f"mapping, are read from `{confighome.BRANCH}` since the move's commit there, and change live. This takes "
            f"the copies out of the default branch, which no reader reads any more, and says the project has moved "
            f"(`[{confighome.MARK[0]}] {confighome.MARK[1]}`), so no clone reads the default branch alone again.")
    return change


def _moving(cfg: Config, key: str, who: str, why: str, gh: str) -> dict[str, str]:
    """The move: the config branch made with its ruleset (one commit of kind `move` naming every setting it carried,
    the default branch's side laid out the new way, configbranch.lay_branch), then every run open now that started
    before it pinned to the config commit it reads from now on (flow.pin_moved), then the PR that takes them out of the
    default branch. Each part is safe to run again under the same key. `pinned`: the runs it pinned."""
    config_mod.fetch(cfg.root, cfg.default_branch)
    ref = f"origin/{cfg.default_branch}"
    text = config_mod.text_at(cfg.root, ref) or ""
    _, _, carried = configbranch.split(text)
    # the default branch reads: alone before the move; as the pair just fetched once its PR has merged (a step run
    # again after it), never the run's pin (the commit the run started at, before the move)
    rev = config_mod.merged_revision(cfg.root, cfg.default_branch) if config_mod.marked(text) else \
        config_mod.Revision(ref, "")
    with flow_mod.at_ref(cfg.root, rev):
        pass
    with tempfile.TemporaryDirectory(prefix="factory-move-") as tmp:
        configbranch.lay_branch(cfg.root, cfg.sdlc.dir, Path(tmp), config=ref)
        files = configbranch.files(Path(tmp), cfg.sdlc.dir)
    title = f"move: {len(carried)} settings and the flows to {confighome.BRANCH}"
    made = configbranch.ensure(cfg.root, files, code=ref, key=key, who=who, why=why, settings=carried, title=title,
                               body="The project's settings of how the factory works here, and its flows, carried "
                                    f"from {ref} as they were.")
    pinned = flow_mod.pin_moved(cfg.root, cfg.sdlc.dir, made["sha"])
    pr = flow_mod.publish_change(cfg, "factory/move", _move(cfg, "", {}), key, gh=gh)
    return {**made, "url": pr["url"], "pinned": ", ".join(pinned)}
```

```python
# plugins/factory/sfactory/cli.py  (settings_change: the result names the runs pinned; config_change: config-move)
def settings_change(cfg: config_mod.Config, run: Any, env: Mapping[str, str]) -> tuple[str, list[dict[str, str]]]:
    """The `settings.change` action's step: the run's kind, name and values (FACTORY_DATA_*) as one checked commit on
    the config branch when they describe how the factory works here, else as one PR (code-home settings, a project
    that has not moved, the move's own PR), under the run's id (a retry makes no second). The move's result also names
    the runs open at it that it pinned. (summary, links); DeliveryError with the reason when it can't;
    configbranch.Transient passes up (the step exits 75)."""
    from . import configbranch, delivery, settingskinds
    from .tasks import steps as task_steps

    if run is None:
        raise delivery.DeliveryError("a settings change runs inside a flow run (no FACTORY_RUN)")
    given = task_steps.data(env)
    try:
        values = json.loads(given.get("values") or "{}")
    except json.JSONDecodeError as e:
        raise delivery.DeliveryError(f"values: not JSON ({e})") from None
    if not isinstance(values, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in values.items()):
        raise delivery.DeliveryError("values: a JSON object of text fields")
    try:
        root = engine.checkout_of(run.project, cfg.root)
        made = settingskinds.publish(config_mod.load(root, run.project), given.get("kind", ""), given.get("name", ""),
                                     values, run.id, who=run.who, why=given.get("why", ""), executor=run.executor)
    except (settingskinds.KindError, LookupError) as e:
        raise delivery.DeliveryError(str(e)) from None
    pinned = (f"; pinned the runs open at the move to the config commit they read to their end: {made['pinned']}"
              if made.get("pinned") else "")
    if not made.get("url"):  # a commit on the config branch: live for every run that starts now
        return (f"{configbranch.COMMITTED} {made['title']} ({made['sha'][:12]} on {made['branch']}): every run that "
                "starts now reads it"), []
    number = made["url"].rstrip("/").rsplit("/", 1)[-1]
    return f"Opened {made['title']}{pinned}", [{"label": f"PR #{number}" if number.isdigit() else "PR",
                                                 "url": made["url"]}]
```

In `config_change` (same file), the docstring's last sentence becomes "a revert is the `config-revert` action, the
move the `config-move` action: each checked and started by the engine's service, never here.", and the move's branch
becomes:

```python
# plugins/factory/sfactory/cli.py  (config_change, the move's branch)
    else:
        answer = engine.do("config-move", {"project": cfg.project, "why": args.why})
```

```python
# engine/engine/ops.py  (after config_revert)
def config_move_preview(settings: EngineSettings, project_id: str) -> dict[str, Any]:
    """What the move does, before it starts: the settings it carries to the config branch, as the default branch holds
    them (last fetched), and the open runs it pins to the config commit they read to their end (each pinned before
    it: flow.before_move, in the engine's clone, where the move's step pins them). Refused for a project that has
    moved: the move is made once."""
    if config_history(settings, project_id)["moved"]:
        raise OpError(f"{project_id} has moved to {factory_confighome.BRANCH} already: the move is made once")
    root = _engine_repo(settings, project_id).root
    text = config.text_at(root, f"origin/{config.default_branch(root)}") or ""
    return {"carries": list(factory_configbranch.split(text)[2]), "pins": sorted(factory_flow.before_move(root))}


async def config_move(client: Client, settings: EngineSettings, project_id: str, why: str = "", who: Who = "cli",
                      person: bool = True) -> dict[str, str]:
    """The move, checked as its preview was: settings.change kind `move`. Returns once the run is recorded."""
    from engine import settings_change

    shown = await asyncio.to_thread(config_move_preview, settings, project_id)
    made = await settings_change.change(client, settings, project_id, "move", "", {}, who, person, why=why)
    log_action(settings, who, "config-move", project_id, None, {"workflow": made["workflow"], **shown})
    return made
```

```python
# engine/engine/api.py  (in ACTIONS, right after the config-revert Action)
    Action("config-move", "/projects/{project}/config-move",
           "carry the factory's settings and flows to the config branch: starts settings.change kind move, which makes "
           "the branch, pins each run open now to the config commit it reads to its end, and opens the PR that takes "
           "them out of the default branch",
           _saved(lambda ctx, f, c: ops.config_move(c, ctx.settings, _project(ctx, f), f.get("why", ""), who=ctx.who,
                                                    person=ctx.person)),
           (P, Field("why", "why it moves, kept on the commit", False)),
           preview=lambda ctx, f: ops.config_move_preview(ctx.settings, _project(ctx, f))),
```

```python
# engine/engine/desk/server.py  (the confirm page's branch, in the GET /confirm handler)
        if action in ("settings-set", "config-revert", "config-move", "engine-set", "feed-set"):
            fields = {k: v for k, v in args.items() if k not in ("action", "form", "confirmed")}
            back = (settings_pages.settings_url(fields.get("project", ""))
                    if action in ("settings-set", "config-revert", "config-move") else "/engine")
            try:
                shown = api.perform(api.ACTIONS[action], api.Ctx(settings, "desk",
                                    lambda op: self.on_engine(settings, op), None, self.readings), fields, preview=True)
            except api.Refused as e:
                return Response(409, pages.error_page(settings, "Settings", str(e), back))
            return Response(200, pages.confirm_preview(settings, api.ACTIONS[action].says, action, shown, fields,
                                                       form, back))
```

```python
# engine/engine/desk/server.py  (where a done action goes back to)
        if action in ("settings-set", "config-revert", "config-move"):
            return settings_pages.settings_url(project, {"done": action, "workflow": result["workflow"]})
```

```python
# engine/engine/desk/settings_pages.py  (history: the move's button; settings_page: its started note)
def history(project: str, found: dict[str, Any] | None, args: Mapping[str, str], form: str) -> str:
    """The config branch's changes, newest first: when, the change, who and why, and its undo; the commit, its files
    and its run folded under each. On a phone the fold's columns drop, so When, Change and the button fit. A project
    that has not moved offers the move (`config-move`, whose confirm names the runs it pins)."""
    if found is None:
        return ""
    if not found["moved"]:
        move = (actions(confirm_button("config-move", {"project": project}, "Move them to the config branch…"))
                if form else "")
        return part("History", empty(e(found["empty"]), move), anchor="history")
    changes = found["changes"]
    state = ui_list.State.read(history_spec(project), args)
    page = state.paged(changes)
    rows = []
    for _, shown in page.bands:
        for c in shown:
            run = (link(run_url_of(project, c["process"], c["run"]), c["run"]) if c["process"] else
                   e(c["run"] or "—"))  # a run this engine did not record (another machine's) is named, not linked
            fold = ui.facts([("Commit", f'<code>{e(ui_fmt.commit(c["sha"]))}</code>'),
                             ("Files", ", ".join(f"<code>{e(p)}</code>" for p in c["paths"]) or "—"),
                             ("Settings", ", ".join(f"<code>{e(n)}</code>" for n in c["settings"]) or "—"),
                             ("Run", run)])
            who = e(c["who"] or "—") + (f'<div class="note">{e(c["why"])}</div>' if c["why"] else "")
            rows.append(ui.Fold([f'<span id="c-{e(c["sha"][:12])}">{e(c["day"])}</span>', e(c["title"]), who,
                                 _undo(project, c, form)], fold, c["title"], key=c["sha"]))
    table = ui.table([Col("When"), Col("Change"), Col("Who and why", phone=False), Col("")], rows)
    note = f'<p class="note">{e(found["empty"])}</p>' if found["empty"] else ""
    if not changes and found.get("problem"):  # a clone that never had the branch: its problem, at the top of the
        return ""  # page (branch_problem), is all there is
    return part("History", note + table + ui.table_footer(state, page, "change", ()), anchor="history")


def settings_page(settings: EngineSettings, project: str, view: dict[str, Any] | None, error: str, form: str,
                  done: str, workflow: str = "", found: dict[str, Any] | None = None,
                  args: Mapping[str, str] | None = None) -> str:
    title = f"{project_label(project)} · Settings"
    top = branch_problem(found)
    if view is None:  # a branch whose kind refuses every read is the cause the settings read refused with: said once
        cause = (found or {}).get("problem") or {}
        unread = "" if cause.get("reads_refused") else alert("failed", "Not read", e(error))
        return layout(title, "/projects", settings, None, top + unread, project=project, tab="settings")
    rows, moved = view["settings"], bool(view.get("moved"))
    note = top + (change_started(workflow=workflow) if done in ("settings-set", "config-revert", "config-move")
                  else "")
    set_here = sum(1 for r in rows if r["written"] is not None)
    where = f"{view['ref']} and {confighome.BRANCH}" if moved else view["ref"]
    body = note + lede(f"{plural(len(rows), 'setting')} on {e(where)}: {set_here} set by the project, the rest "
                       f"their defaults.") + info(SETTINGS_INFO[moved])
    for title_, group in groupby(rows, key=lambda r: r["name"].rpartition(".")[0] or r["name"]):
        listed = list(group)
        homes = sorted({r["home"] for r in listed})
        if moved and len(homes) > 1:  # a section that splits: one form per home, so no save mixes them
            for home in homes:
                body += section(project, title_, [r for r in listed if r["home"] == home], form,
                                confighome.LABELS[home], split=home)
        else:
            body += section(project, title_, listed, form, listed[0]["label"] if moved and listed else "")
    body += history(project, found, args or {}, form)
    body += part("How runs end, in your words", f'<p>Every sentence a run can end with, and the project\'s own words '
                 f'for any of them: <a href="{e(endings_url(project))}">read and change them</a>.</p>')
    return layout(title, "/projects", settings, None, body, project=project, tab="settings")
```

```python
# engine/engine/desk/pages.py  (the action lists, the preview's words, the move's question and yes)
ACTIONS = ("production-deploy", "production-approve", "production-rollback", "production-pause", "production-resume",
           "production-retire",
           "production-settings",
           "fleet-code", "fleet-set", "fleet-remove", "spend-on", "spend-off", "deploy-source-set", "at-once-set", "pause", "resume", "add-repo",
           "remove-repo", "deploy", "flow-change",
           "draft-add", "draft-undo", "draft-discard", "draft-publish",
           "sdlc-init", "answer", "discuss", "trust-stop", "flow-run", "flow-stop", "flow-resume", "template-override", "ci-use", "ci-tick", "ci-settings",
            "act", "flow-projects", "task-sync", "tasks-settings", "reading-set", "reading-again", "settings-set",
            "engine-set", "feed-set", "user-set", "practice-set", "config-revert", "config-move", "endings-set")
CONFIRM = ("production-deploy", "production-approve", "production-rollback", "production-pause", "production-retire",
           "production-resume", "production-settings", "deploy-source-set", "at-once-set", "fleet-remove", "spend-on", "remove-repo", "deploy", "flow-change", "sdlc-init", "flow-run", "flow-stop", "flow-resume",
           "draft-publish", "template-override", "ci-use", "ci-settings", "act", "flow-projects", "tasks-settings",
           "settings-set", "engine-set", "feed-set", "user-set", "practice-set", "config-revert", "config-move",
           "endings-set")

PREVIEW_WORDS = {"now": "Runs now", "back_to": "Goes back to", "release": "Release", "environment": "Environment",
                 "instance": "Instance", "waves": "Waves, in order", "soak_minutes": "Each wave stays healthy for",
                 "yes_within_days": "A wave waits for your yes for",
                 "asks_again": "Asks you again before", "paused": "Paused because", "until": "Until",
                 "resumes": "Then", "then": "Then", "wave": "Wave", "undoes": "Undoes", "made_because": "Why it was made",
                 "carries": "Settings it carries", "pins": "Runs open now it pins, each to the files it started with"}

CONFIRM_TITLES = {  # the question a confirm page asks, from its fields; the action's own words below it
    "production-deploy": "Release {version:.7} into {environment}?",
    "production-approve": "Go on to wave {wave} in {environment}?",
    "production-rollback": "Roll {instance} back?",
    "production-pause": "Pause {instance}?",
    "production-retire": "Retire {instance}?",
    "production-resume": "Resume releases into {where}?",
    "production-settings": "Open a PR for this change?",
    "at-once-set": "Change how many run at once?",
    "deploy-source-set": "Change where the engine deploys from?",
    "flow-projects": "Change which projects have {flow_name}?",
    "settings-set": "Open a PR for this change?",
    "engine-set": "Change this machine's engine settings?",
    "feed-set": "Change {feed}'s intervals?",
    "user-set": "Change your settings?",
    "practice-set": "Open a PR for this change to {name}?",
    "endings-set": "Open a PR for this change to how a run ending reads?",
    "config-move": "Move the settings to the config branch?",
}
CONFIRM_LABELS = {"production-settings": "Open the PR", "settings-set": "Open the PR", "user-set": "Change them",
                  "practice-set": "Open the PR", "endings-set": "Open the PR", "deploy-source-set": "Change it", "at-once-set": "Change it",
                  "engine-set": "Change it", "feed-set": "Change it",
                  "flow-projects": "Open the PRs", "config-move": "Move them"}  # the yes button, when "Yes, do it" says too little
```

```python
# engine/engine/desk/samples.py  (after confirm_revert; and "confirm-move": confirm_move added to PAGES)
def confirm_move() -> str:
    """The move, before it starts: the settings it carries and the two runs open now that it pins, each to the files
    it started with."""
    preview = {"carries": ["limits.window", "landing.unasked"],
               "pins": ["feature-delivery-20261228-0001", "quality-fix-20261229-0002"]}
    return pages.confirm_preview(settings(), "carry the factory's settings and flows to the config branch",
                                 "config-move", preview, {"project": PROJECT}, TOKEN,
                                 pages.project_url(PROJECT, "settings"))
```

In `PAGES` the entry `"confirm-move": confirm_move` goes after `"confirm-revert": confirm_revert`.

## Principles

- principles.reuse: reuses the move's own flow run (`settings.change` kind `move`, its one script step), the pin refs
  (`refs/factory/flows`, `refs/factory/config-pins`, `flow.pin_run`'s store), the one reader (`projectfacts.side`,
  `config.laid`), the one way a side is laid (`configbranch.lay_branch`), and `config-revert`'s pattern for its own
  action and preview (`api.Action` with `preview=`, the generic `confirm_preview`). Weighed: a new flow step (the move
  is one step and its pinning needs the commit that step makes, so it belongs in that step); a kind-specific
  preview inside `actions.plan` (it would change every action's plan to serve one).
- principles.a-flow: the pinning is part of the move's own run (its script step); no face writes a pin. The preview
  only reads. The Desk, the CLI and the API start the move through `config-move`, which starts the flow.
- principles.generic: nothing names a project. Every project's open runs are pinned at its move. FamilyOffice's move,
  still to come, gets the same handling. A run on a machine whose clone the move did not touch is covered by the
  reader rule.
- principles.root-cause: root cause: the move makes a config commit only for runs that start after it, and the reader
  had no rule for a code pin without a config pin, so it fell back to a checkout that the move had emptied. Both are
  fixed for every run: every open run gets its pair at the move, and the reader reads the code pin whenever a run
  has no config pin.
- principles.simple: each part traces to a criterion. The reader rule → criteria 1 and 2. `pin_moved` and
  `side_commit` → the ask's first item and the pinned pair. `config-move` → criterion 3. Moving `split` takes a
  duplicate away: the move and the reader no longer lay a side out in two ways.
- principles.prior-art: git's own model: refs keep objects alive (a commit no branch holds, kept by the pin), and
  `update-ref --stdin` with verify and create makes the update atomic, as Gerrit and GitHub's merge queue update refs
  under a check. Terraform's state migration pins in-flight plans to the state they were made against. Taken: pin the
  work in flight to the content it started with, and migrate that content's layout once. Left: a migration log; the
  pin ref and the step's result are the record.
- principles.scales: one transaction per open run, run ids read from the refs; the preview is a list, drawn by
  the generic `preview_rows`. A hundred open runs is a hundred refs, with no new markup.
- principles.a-setting: there is nothing to tune. Which runs to pin is state (the pins), and which commit to pin them
  to is derived (an equal tree, or the run's own side).
- principles.one-owner: laying a commit out the new way has one owner, `configbranch.lay_branch` with `split` beside
  it (the move, the reader and `side_commit` all call it). Which runs are open before the move has one owner,
  `flow.before_move` (the step and the preview). Where a checkout reads has one owner, `projectfacts.side`.
- principles.one-pattern: the confirm page is the generic `confirm_preview` and `preview_rows`; the only page
  change is a button target and the words for two preview keys. Its sample (`confirm-move`, added by the build) is drawn by test 7; the look takes the Settings tab that offers the move (`/sample/project-settings-unmoved`), the page a look server serves today.
- principles.decision-first: the move's confirm page asks the question ("Move the settings to the config branch?"),
  then shows what it carries and which open runs it pins, before the person says yes.
- principles.no-magic-values: no wait, count or threshold. The runs to pin come from the pin refs. The commit to pin
  them to comes from a tree comparison. A run that ended meanwhile is caught by the transaction's `verify`, not by a
  retry.
- principles.code-over-agent: every part is code in a script step or a read; no agent step is added or changed.

## Constraints & Verification

- `configbranch.split` replaces `settingskinds.split`. Delete the old function and leave no alias; every caller
  (`_move`, `_moving`, `ops.config_move_preview`) calls `configbranch.split`.
- `configbranch` imports `config` only inside functions (`split`, `lay_code`), as now. `config` never imports
  `configbranch` at module load.
- `projectfacts` stays standard library plus `confighome`: no import of `config` (the hook reads it on every `gh`
  line).
- `side` returns the code pin only when all three hold: `FLOW_RUN` names a run with a code pin, the run has no config
  pin, and the checkout's `.factory.toml` says the project moved. An unmoved checkout's run reads its folder, as now.
- `pin_moved` never moves an existing config pin (`create`, not `update`). It skips a run whose code pin is gone. It
  raises `FlowError` (which the settings change refuses as a `KindError`) only when a run that is still open could not
  be pinned.
- `side_commit` pushes nothing and touches no branch. Its commit lives only behind the run's pin, and `config.laid`
  keeps its laid tree while that pin is there.
- The engine's read of a run's pair (`config.pinned_revision`, `flow.at_ref`) is unchanged. A pair of a pre-move code
  commit and a config commit already parses: the code side's factory keys are strays, which `parse` drops and
  `factory sdlc check` names.
- Errors: a move whose pinning fails ends the step failed, with "could not pin run R: …". The branch is made by then,
  and a rerun under the same key reuses it (`ensure`) and pins what is left. A `config-move` on a moved project is
  refused with "has moved … already". A run with no pin, whose reader finds nothing, is refused naming the run.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `test_a_run_open_at_the_move_whose_branch_takes_it_in_reads_its_pinned_files` | `tests/test_factory_side.py` | tools | Fixture: an unmoved remote (`Remote`, `[limits] window = 7`, `branch_files()`), run `r1` pinned at main. Then the remote moves (an orphan config branch plus a marked main without `.factory/`) and the clone pulls. With `FACTORY_FLOW_RUN=r1`: `config.load` gives window 7, `tasks_cli.uses_tracker` is true, `projectfacts.load` sees the tracker, and `cli.main([... "sdlc", "show", "demo"])` exits 0. |
| 2 | `test_a_run_pinned_before_the_move_that_never_takes_it_in_reads_as_before` | `tests/test_factory_side.py` | tools | The same fixture, no pull: `factory_folder` is the checkout's `.factory`, window 7, nothing laid under `.git/factory/config`. |
| 3 | `test_a_run_with_no_pin_that_finds_nothing_is_refused_naming_it` | `tests/test_factory_side.py` | tools | After the pull, the fetched config branch removed and `FACTORY_FLOW_RUN=r9` unpinned: `config.load` raises `ConfigError` naming `run r9 has no pin`. |
| 4 | `test_the_move_pins_each_open_run_to_its_own_files_laid_out_the_new_way` | `tests/test_settings_kinds.py` | tools | Runs `r1` (pinned at main as moved) and `r2` (pinned at an older commit with another `tasks.toml`) are open. After `move()`: `made["pinned"] == "r1, r2"`; `r1`'s config pin is the move commit; `r2`'s is a child of it whose `tasks.toml` is `r2`'s own; `config.load_at` of each pair reads as before. A second move run under the same key pins nothing again, and the pins are unchanged. |
| 5 | `test_the_move_preview_names_the_runs_it_pins_and_is_refused_once_moved` | `engine/tests/test_api.py` | engine | `config-move`'s preview on an unmoved project lists the run pinned before the move and the carried settings. After the move it is refused with "already". |
| 6 | the existing config-faces test | `engine/tests/test_every_face.py` | engine | `factory config move` calls `config-move` with `why`, which is in `api.ACTIONS`. |
| 7 | the existing unmoved-settings test, plus `test_the_move_preview_lists_the_runs_it_pins` | `engine/tests/test_desk.py` | engine | The unmoved Settings tab's button opens `action=config-move`. `confirm_preview` for `config-move` asks "Move the settings to the config branch?" and lists both runs. |

Fixtures to reuse: `Remote`, `git`, `commit_all` (`tests/test_flow_pin.py`); `MOVED`, `TASKS`, `branch_files`
(`tests/test_factory_side.py`); the move test's `write_main`, `move`, `head` (`tests/test_settings_kinds.py`); the
API test's project and `call` helper (`engine/tests/test_api.py`); `self.page` and `self.settings`
(`engine/tests/test_desk.py`).

## Looks

```toml
[[look]]
id = "settings-unmoved"
page = "/sample/project-settings-unmoved"
```

## Implementation Checklist

1. Move `split` into `plugins/factory/sfactory/configbranch.py`, add `_text`, `_tree` and `side_commit`, make `_root_commit` use `_tree`, and make `lay_branch` write a pre-move code commit's settings file from `split`.
2. Delete `split` from `plugins/factory/sfactory/settingskinds.py`; make `_move` call `configbranch.split`, and `_moving` lay its files through `lay_branch`, call `flow.pin_moved` and return `pinned`.
3. Add `_refs`, `before_move` and `pin_moved` to `plugins/factory/sfactory/flow.py`, and make `_pinned` use `_refs`.
4. Change `side` in `plugins/factory/sfactory/projectfacts.py` and add `_refs`, `_config_of` and `_says_moved`.
5. Change `load` and `laid` in `plugins/factory/sfactory/config.py`.
6. Change `settings_change` and the move's branch of `config_change` in `plugins/factory/sfactory/cli.py`.
7. Add `config_move_preview` and `config_move` to `engine/engine/ops.py`.
8. Add the `config-move` Action to `engine/engine/api.py`.
9. Add `config-move` to the confirm and return branches in `engine/engine/desk/server.py`.
10. Point the history's button at `config-move`, and add it to the started note, in `engine/engine/desk/settings_pages.py`.
11. Add `config-move` to `ACTIONS`, `CONFIRM`, `CONFIRM_TITLES` and `CONFIRM_LABELS`, and `carries` and `pins` to `PREVIEW_WORDS`, in `engine/engine/desk/pages.py`.
12. Add `confirm_move` and its `PAGES` entry to `engine/engine/desk/samples.py`.
13. Update the two paragraphs in `docs/factory-toml.md` (the move, and "Every reader reads the same place").
14. Write tests 1–3 in `tests/test_factory_side.py`.
15. Write test 4 in `tests/test_settings_kinds.py`.
16. Write test 5 in `engine/tests/test_api.py`.
17. Change the config-faces test in `engine/tests/test_every_face.py`.
18. Change the unmoved-settings assertion and add the preview test in `engine/tests/test_desk.py`.
19. Run the tests named in Testing Approach (`python3 -m unittest tests.test_factory_side tests.test_settings_kinds tests.test_configbranch tests.test_flow_pin`; `(cd engine && python -m unittest tests.test_api tests.test_every_face tests.test_desk)`; `(cd engine && python -m mypy engine)`) and fix what they report.

## Acceptance Criteria

- [ ] A run pinned before its project moved, whose branch then merges main, reads its pinned factory files in its checkout: `config.load`, the task settings, `tasks_cli.uses_tracker`, the gh hook's view and `factory sdlc show` all pass (test 1).
- [ ] A run pinned before the move that never merges main reads its checkout's folder as before, and nothing is laid (test 2).
- [ ] A run with no pin, whose reader finds nothing, is refused with words naming the run (test 3).
- [ ] The move's step (`settingskinds._moving`) pins every open run that has a code pin and no config pin, to a config commit holding that run's own files laid out the new way (the move commit when the trees are equal), and its result names them; run again, it pins none twice (test 4).
- [ ] The `config-move` action's preview names the runs the move will pin and the settings it carries, and is refused once the project has moved (test 5).
- [ ] `factory config move`, the Settings tab's button and `POST /projects/{project}/config-move` all start the move through `config-move` (tests 6, 7).
- [ ] The move's confirm page lists the runs it pins and asks in its own words (test 7, on `samples.confirm_move`).
- [ ] The unmoved Settings tab still offers the move from its history's empty state, readable at desk and phone width in both themes (look:settings-unmoved).
- [ ] `settingskinds.split` no longer exists; `configbranch.split` is its one definition (reading the code).

## Open Questions

- [x] What do the runs open at the move get pinned to? Decided: the move commit when the run's code commit, laid out
  the new way, has the same tree; else a local commit of the run's own side, a child of the move commit. The ask says
  "the config commit the move makes", with "the same content the run already reads". Only this choice keeps both true
  for a run that started at an older main.
- [x] Acceptance 1 says "engine test on a fixture project". Decided: a tools-tier test over a real local remote and
  clone (`tests/test_factory_side.py`), because what failed was the checkout's reader, which the CLI runs, not the
  engine. The engine's read of a pair (`at_ref`) never failed. Recommended: accept this, because an engine-tier test
  would only run the same reader in a slower harness.
- [ ] Should the work be split? It touches 18 files, which is over the guide of about 15. Recommended split, if the
  approver wants one: (a) the reader rule (`projectfacts`, `config`, `configbranch.lay_branch` and `split`,
  `settingskinds` import, `tests/test_factory_side.py`, `docs/factory-toml.md`), which fixes the class alone; then
  (b) the move pins and `config-move` (the rest). Recommended answer: keep it as one task, because (b) uses the
  `lay_branch` change from (a), and the face wiring is small.
- [ ] Runs open on another machine's clone at the move are not pinned by the move's step, which runs in the engine's
  clone. Recommended: leave them to the reader rule (they read their own code commit), because pins are local to each
  clone and nothing else reads them.
