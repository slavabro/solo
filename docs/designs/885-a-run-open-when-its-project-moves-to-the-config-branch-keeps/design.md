# #885: A run open when its project moves to the config branch keeps reading its settings

**Design:** approved

## Description

A run pinned before its project moved has a code pin and no config pin. Once its branch merges main, its checkout says
"moved" and holds no `.factory/`, so the one reader of the factory files (`projectfacts.side`, task 879) finds no
config pin, falls back to that empty folder, and `config.load` refuses every `factory` command in the run. The root
cause: the rule "a run reads the pair it started on" has no answer in the reader for a run whose pair is its code
commit alone. The fix is that one rule in the reader: such a run's factory files are those of its code commit, laid
the way any config commit is laid. It covers every run open at a move, in every clone, with nothing done at the move.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/configbranch.py` | Modify | `split` moves here from settingskinds, beside `lay_branch`. `lay_branch` writes a missing `settings.toml` from the factory half of the commit's own `.factory.toml` (`split`); a config commit has none, so it stays empty as now. One shape for every commit laid. |
| 2 | `plugins/factory/sfactory/settingskinds.py` | Modify | `split` is deleted; `_move` calls `configbranch.split`. `_moving` builds the move's first commit through `lay_branch`, so the move and the reader lay a pre-move commit by one function. |
| 3 | `plugins/factory/sfactory/projectfacts.py` | Modify | `side`: for a run with a code pin and no config pin, the code commit, when the checkout's `.factory.toml` says the project has moved. A checkout that has not moved keeps reading its folder. One `for-each-ref`, as now. |
| 4 | `plugins/factory/sfactory/config.py` | Modify | `laid` keeps the laid trees of commits a code pin reads. `load` names the run when it refuses a run that has no pin in the clone. |
| 5 | `tests/test_factory_side.py` | Modify | Over a real local remote: a run pinned before the move whose branch merged main answers every command from its code commit; the same on a second clone; a run started after the move reads its config pin; a run that never merges reads as before; a run with no pin is refused, naming it. |
| 6 | `docs/factory-toml.md` | Modify | "Every reader reads the same place" says where a run pinned before the move reads. |

## Technical Design

### Now, and after

```
run r pinned at code C before the move ── its branch merges main ──▶ checkout: .factory.toml says moved, no .factory/
  now:   side() → folder has no settings.toml → config pin? none → "" → empty folder → config.load: ConfigError
  after: side() → folder has no settings.toml → config pin? none → code pin C, checkout says moved
         → config.laid(C) → configbranch.lay_branch(config=C): C's <folder>/FACTORY_PATHS, and settings.toml
           from C's .factory.toml (split) → the files r read at its start, in the shape every reader reads
```

The engine never failed: it reads a run's pair through `config.pinned_revision` and `flow.at_ref`, and `(C, "")`
reads `C` alone (`flow._extract`). Only the reader of the checkout failed: `config.load(root)` through
`config.factory_folder` and `projectfacts.side`, which the task CLI, the task settings, the bindings, `sdlc.load` and
the gh hook use. The fix is in that reader alone.

**The one rule.** A run reads the pair it started on. A run with a config pin started after the move (or in the move's
window, once the branch was fetched) and reads that pin, as now. A run with a code pin and no config pin started
before its project moved, so its factory files are those of its code commit. While its checkout has not taken the
move in, that commit's files are still in its folder, and it reads the folder, as now. Once its `.factory.toml` says
moved, the folder is empty, and it reads the code commit itself, laid once in the clone's git folder. The rule needs
no step at the move, so it holds for this machine's runs, another machine's, and a run started a second before the
move.

**One shape.** `config.laid` lays any commit through `configbranch.lay_branch`. Today `lay_branch` fills a missing
`settings.toml` with an empty one. It now fills it with the factory half of the commit's own `.factory.toml`
(`split`). A config commit has no `.factory.toml`, so its result is unchanged. A pre-move code commit gets exactly the
`settings.toml` the move would carry. `_moving` lays the move's first commit the same way, so `split` and
`lay_branch` are the one owner of "a commit laid as the config branch holds it".

**Laid trees kept.** `laid` removes every laid tree no ref reads. It now counts the code pins (`refs/factory/flows`)
as readers too, so a reader laying the fetched branch never deletes a run's laid code commit while the run reads it.
The tree goes when the run ends: `flow.unpin_run` removes the pin, and the next `laid` sweeps it.

| Decision | Choice | Rationale |
|---|---|---|
| Where the fix lives | The reader (`projectfacts.side`) alone, nothing at the move | One rule covers every case: this clone, another clone, a run started just before the move. Pinning at the move would be a second mechanism for the same fact, and only for the engine's clone. |
| When `side` reads the code pin | Code pin, no config pin, and the checkout's `.factory.toml` says moved | A run whose checkout has not taken the move in still has the files in its folder (acceptance 2). An unmoved project is never affected. |
| How a code commit is laid | `configbranch.lay_branch`, with `split` beside it | It is already "the one way a commit's files are laid". The move's first commit is laid by it too, so the reader and the move cannot disagree about the shape. |
| Laid trees of code pins | `config.laid` keeps commits that `PIN` refs read | Otherwise another reader's clean-up deletes a run's laid tree while it reads it. |
| A run with no pin at all | Refused as now, the words name the run | The ask: "only a run with neither is refused, saying which". |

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
    """Where a project's factory files (confighome.FACTORY_PATHS) are read in `root`, the one rule, a run reads the pair
    it started on: "" for its folder `<root>/<folder>` itself, when that holds them (a tree laid with the branch's side
    always has `settings.toml`) or there is nothing else to read; else the config commit (`config_commit`); else, for a
    run pinned before its project moved (a code pin, no config pin) whose checkout has since taken the move in (its
    `.factory.toml` says so), the run's code commit, where its files are: `config.laid` lays it as any config commit
    (configbranch.lay_branch). A copy left in a checkout's folder after the move is never read (`factory sdlc check`
    names it). One `git for-each-ref`."""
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

`projectfacts` already imports `os`, `subprocess`, `tomllib`, `Mapping` and `confighome`; it gains no import.

```python
# plugins/factory/sfactory/config.py  (load: names the run it refuses; laid: keeps the code pins' trees)
def load(root: Path, project: str | None = None) -> Config:
    """The checkout's config. `project`: its repository's id when `root` is not a checkout of it (an extracted tree).
    The factory's settings: `<dir>/settings.toml` where the project's factory files are read (`factory_folder`: the
    folder when it holds them, a run's pinned config commit, the config branch as last fetched, the code commit of a
    run pinned before the move), else `.factory.toml` alone (not moved). A run refused because its reader found nothing
    to read (`refuse_unread`) and that has no pin in `root` is named, so the words say which run it is; every other
    refusal keeps its own words."""
    path = root.resolve() / CONFIG_NAME
    code = path.read_text() if path.is_file() else None
    folder = sdlc_folder(code)
    own = factory_folder(root, folder) / confighome.SETTINGS_FILE  # a laid commit's side always has one
    settings = own.read_text() if own.is_file() else None
    try:
        refuse_unread(settings is not None, code)  # parse_pair's own check, asked here so its cause is known
    except ConfigError as e:
        run = os.environ.get(FLOW_RUN, "")
        if run and not pinned(root, run):
            raise ConfigError(f"run {run} has no pin in {root}, neither its code commit nor its config commit: "
                              f"{e}") from None
        raise
    return parse(root, code, path, project, settings=settings)


def laid(root: Path, commit: str, folder: str) -> Path:
    """The commit `commit`'s side laid out in the clone's git folder (`<git common dir>/factory/config/<sha>`), once
    per commit and read-only: a file a reader is handed (a flow, an agent's guidance) is a real file, the same in
    every worktree of the clone and for every reader of that commit. `commit` is a config commit, or the code commit of
    a run pinned before its project moved (configbranch.lay_branch lays both the one way). Laid beside, then put in
    place in one rename, so a reader never sees half of it; the commits no ref reads any more (the fetched branch, a
    run's pins) are taken away."""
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

`config` already imports `os` and defines `FLOW_RUN`, `PIN`, `PIN_CONFIG` and `pinned`; it gains no import.

```python
# plugins/factory/sfactory/configbranch.py  (imports: `import tomllib` beside the others; `from . import confighome,
# tomledit`. `split` is moved here from settingskinds unchanged except for its local import of config)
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
```

```python
# plugins/factory/sfactory/settingskinds.py  (`split` deleted; in `_move`'s `change`, the line
#   `code, _, carried = split(before)` becomes `code, _, carried = configbranch.split(before)`; `_moving` becomes:)
def _moving(cfg: Config, key: str, who: str, why: str, gh: str) -> dict[str, str]:
    """The move: the config branch made with its ruleset (one commit of kind `move` naming every setting it carried,
    the default branch's side laid as the branch holds it, configbranch.lay_branch: the shape a run pinned before the
    move reads its own commit in), then the PR that takes them out of the default branch. Each half is safe to run
    again under the same key."""
    config_mod.fetch(cfg.root, cfg.default_branch)
    ref = f"origin/{cfg.default_branch}"
    text = config_mod.text_at(cfg.root, ref) or ""
    carried = configbranch.split(text)[2]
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
    pr = flow_mod.publish_change(cfg, "factory/move", _move(cfg, "", {}), key, gh=gh)
    return {**made, "url": pr["url"]}
```

`settingskinds` keeps its `tomllib` and `tempfile` imports (both still used elsewhere in it).

```python
# tests/test_factory_side.py  (imports: `from test_flow_pin import Remote, commit_all, git`; after `branch_files`)
UNMOVED = '[verify]\ncommands = ["true"]\n\n[limits]\nwindow = {window}\n'  # a project's code before its move


def move(remote: Remote, settings: str, flows: dict[str, str]) -> None:
    """The project moves, as its move run leaves origin: the config branch's first commit holding `settings` and
    `flows`, then main saying it has moved, with none of the branch's files."""
    mover = remote.clone()
    git("checkout", "-q", "--orphan", confighome.BRANCH, cwd=mover)
    git("rm", "-rqf", ".", cwd=mover)
    commit_all(mover, {f".factory/{confighome.SETTINGS_FILE}": settings, **flows}, "move")
    git("push", "-q", "origin", confighome.BRANCH, cwd=mover)
    git("checkout", "-q", "-f", "main", cwd=mover)
    git("rm", "-rq", ".factory", cwd=mover)
    commit_all(mover, {".factory.toml": MOVED}, "moved")
    git("push", "-q", "origin", "main", cwd=mover)


class OpenAtTheMove(unittest.TestCase):
    """Runs pinned before their project moved (a code pin, no config pin), on two machines' clones, each at its own
    commit of main; then the project moves, its branch holding other settings and flows than either run started on."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.remote = Remote(Path(tmp.name), {".factory.toml": UNMOVED.format(window=7), **branch_files()})
        self.one = self.remote.clone()
        self.start(self.one, "r1")
        other = self.remote.clone()  # main moves on before the second machine's run starts
        commit_all(other, {".factory.toml": UNMOVED.format(window=8), **branch_files(repo="two")}, "main moves on")
        git("push", "-q", "origin", "main", cwd=other)
        self.two = self.remote.clone()
        self.start(self.two, "r2")
        move(self.remote, "[limits]\nwindow = 30\n", branch_files(repo="moved", model="sonnet"))

    def start(self, repo: Path, run: str) -> None:
        """A run starts in `repo`, pinned to main as it is (before the move: its code commit alone), on its branch."""
        self.assertEqual(flow.pin_run(repo, run, config.revision(repo, "main")).config, "")
        git("checkout", "-q", "-b", f"work/{run}", cwd=repo)
        commit_all(repo, {"work.txt": run}, "work")

    def take_in_the_move(self, repo: Path) -> None:
        """The run's branch merges main, which has moved: its checkout holds no `.factory/` any more."""
        git("fetch", "-q", "origin", cwd=repo)
        git("merge", "-q", "--no-edit", "origin/main", cwd=repo)
        self.assertFalse((repo / ".factory").exists())

    def answers(self, repo: Path, run: str) -> list[object]:
        """What every reader of the checkout says inside `run`: the window, the tracker's repo (task settings, then
        the gh hook's view), whether `factory task` is the tracker's, the bindings' decision, the flow's model, and
        `factory sdlc show demo`'s exit and words."""
        with mock.patch.dict(os.environ, {config.FLOW_RUN: run}):
            cfg = config.load(repo, "o/shop")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                shown = cli.main(["--repo", str(repo), "sdlc", "show", "demo"])
            return [cfg.limits.window, tasks_settings.load(cfg).tracker["repo"],
                    projectfacts.load(str(repo)).tracker.get("repo"), tasks_cli.uses_tracker(cfg),
                    bindings.load(cfg).by_action["task.start"]["decision"],
                    sdlc.load(cfg).processes["demo"]["steps"][0]["model"], shown, out.getvalue()]

    def test_a_run_pinned_before_the_move_whose_branch_merged_main_answers_every_command_from_its_code_commit(self):
        self.take_in_the_move(self.one)
        *said, shown, words = self.answers(self.one, "r1")
        self.assertEqual(said, [7, "o/shop", "o/shop", True, "design-to-main", "opus"])
        self.assertEqual(shown, 0)
        self.assertIn("model opus (step)", words)
        self.assertEqual(config.load(self.one, "o/shop").limits.window, 30)  # outside the run: the branch as fetched
        laid = self.one / ".git" / config.LAID / flow.pinned(self.one, "r1")
        self.assertTrue(laid.is_dir())  # laying the fetched branch took nothing the run's pin reads

    def test_the_same_on_a_second_clone_reads_that_runs_own_code_commit(self):
        self.take_in_the_move(self.two)
        *said, shown, words = self.answers(self.two, "r2")
        self.assertEqual(said, [8, "o/two", "o/two", True, "design-to-main", "opus"])
        self.assertEqual(shown, 0)
        self.assertIn("model opus (step)", words)

    def test_a_run_started_after_the_move_reads_its_config_pin_while_the_branch_moves_on(self):
        self.take_in_the_move(self.one)
        self.assertNotEqual(flow.pin_run(self.one, "r3", config.revision(self.one, "main")).config, "")
        self.remote.push_config({f".factory/{confighome.SETTINGS_FILE}": "[limits]\nwindow = 40\n"})
        git("fetch", "-q", "origin", cwd=self.one)
        with mock.patch.dict(os.environ, {config.FLOW_RUN: "r3"}):
            self.assertEqual((config.load(self.one, "o/shop").limits.window,
                              projectfacts.load(str(self.one)).tracker["repo"]), (30, "o/moved"))
        with mock.patch.dict(os.environ, {config.FLOW_RUN: "r1"}):
            self.assertEqual(config.load(self.one, "o/shop").limits.window, 7)
        self.assertEqual(config.load(self.one, "o/shop").limits.window, 40)

    def test_a_run_pinned_before_the_move_that_never_merges_main_reads_its_checkout_as_before(self):
        git("fetch", "-q", "origin", cwd=self.one)
        with mock.patch.dict(os.environ, {config.FLOW_RUN: "r1"}):
            cfg = config.load(self.one, "o/shop")
            self.assertEqual(config.factory_folder(self.one, cfg.sdlc.dir), self.one / ".factory")
            self.assertEqual((cfg.limits.window, tasks_settings.load(cfg).tracker["repo"]), (7, "o/shop"))
        self.assertFalse((self.one / ".git" / config.LAID).exists())

    def test_a_run_with_no_pin_that_finds_nothing_is_refused_naming_it(self):
        self.take_in_the_move(self.one)
        git("update-ref", "-d", projectfacts.FETCHED, cwd=self.one)
        with mock.patch.dict(os.environ, {config.FLOW_RUN: "r9"}), self.assertRaises(config.ConfigError) as caught:
            config.load(self.one, "o/shop")
        self.assertEqual(str(caught.exception), f"run r9 has no pin in {self.one}, neither its code commit nor its "
                                                f"config commit: {confighome.read_state(False, True).words}")
```

The docs paragraph in `docs/factory-toml.md` ("Every reader reads the same place") becomes:

```markdown
**Every reader reads the same place** (`config.factory_folder`, whose rule is `projectfacts.side`: a run reads the
pair it started on): the folder itself when it holds the branch's side (a tree laid with it always has
`settings.toml`: the engine's, the writer's), else the config commit: a run's own pin, else `factory/config` as last
fetched. A run that started before its project moved has a code pin and no config pin: while its checkout has not
taken the move in, its folder still holds its files; once its branch has merged the move, its files are read at its
code commit, laid as the branch holds them (`settings.toml` from that commit's `.factory.toml`), in every clone and
with nothing done at the move. A commit's files are laid once, read-only, in the clone's git folder
(`.git/factory/config/<sha>/`), so the engine, a run's steps and agents, the task CLI, the gh hook, `factory sdlc` and a
stage's guidance read the same files in every worktree; a commit no ref reads any more (the fetched branch, a run's
pins) is taken away. A run with no pin whose reader finds nothing is refused, naming the run. `factory sdlc set`
without `--pr` is refused once moved: it would write a copy nothing reads.
```

## Principles

- principles.reuse: reuses the pin refs (`refs/factory/flows`, `refs/factory/config-pins`), the one reader
  (`projectfacts.side`, `config.factory_folder`, `config.laid`) and the one way a commit is laid
  (`configbranch.lay_branch`, with `split` beside it). Weighed and dropped: pinning open runs at the move (a second
  mechanism for the same fact, and only in the engine's clone); a `config-move` preview (not this task).
- principles.a-flow: no state changes. The fix is a read: which commit a run's factory files are read at. No face
  and no step writes anything new.
- principles.generic: nothing names a project. Every project's runs open at its move are covered, FamilyOffice's to
  come included, on every machine.
- principles.root-cause: root cause: the reader had no answer for a run whose pair is its code commit alone, and fell
  back to a checkout the move had emptied. The rule now answers it for every such run, wherever it runs.
- principles.simple: one rule in `side`, one line in `laid`, one message in `load`; `split` moving takes a duplicate
  away (the move and the reader lay a commit one way). Six files.
- principles.prior-art: git's own model: a ref keeps its commit, and a run's pin is that ref; a build pinned to a
  lockfile reads the lockfile it started with, whatever main later says (Bazel, Nix flake locks). Taken: read the
  pinned commit itself, never the moving branch. Left: migrating each run's pin at the move.
- principles.scales: one `for-each-ref` per read, as now; one laid tree per pinned pre-move commit, swept when its run
  ends.
- principles.a-setting: nothing to tune. Which commit to read is state: the run's pins and the checkout's own mark.
- principles.one-owner: where a checkout reads has one owner, `projectfacts.side`. How a commit is laid as the branch
  holds it has one owner, `configbranch.lay_branch` with `split`.
- principles.one-pattern: the code commit is laid and read exactly as a config commit is (`config.laid`), so every
  reader reads one shape.
- principles.decision-first: no page changes; the refusal's words name the run first.
- principles.no-magic-values: no wait, count or threshold. The rule follows the pins and the checkout's mark.
- principles.code-over-agent: all code in the reader; no agent step is added or changed.

## Constraints & Verification

- `configbranch.split` replaces `settingskinds.split`. Delete the old one; leave no alias. Its callers are `_move` and
  `_moving`.
- `configbranch` imports `config` only inside functions (`lay_code`, `lay_branch`, `split`). `config` never imports
  `configbranch` at module load.
- `projectfacts` stays standard library plus `confighome`: no import of `config` (the gh hook reads it on every line).
- `side` returns the code pin only when all three hold: `FLOW_RUN` names a run with a code pin, that run has no config
  pin, and the checkout's `.factory.toml` says moved. Every other case answers as today.
- Nothing is written at the move: no pin, no commit, no ref. `flow.pin_run`, `flow.unpin_run`, `pinned_revision` and
  `flow.at_ref` are unchanged.
- `lay_branch` on a config commit gives the same tree as today (`text_at` finds no `.factory.toml`, so `settings.toml`
  stays empty when the commit has none).
- Errors: a pre-move code commit that is not in the clone makes `laid` raise `ConfigError` ("not a commit"), as for
  any config commit. A run with no pin in the clone, whose reader finds nothing, is refused with "run R has no pin in
  ROOT, …" followed by the reason the parser gave.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `test_a_run_pinned_before_the_move_whose_branch_merged_main_answers_every_command_from_its_code_commit` | `tests/test_factory_side.py` | tools | Real local remote. `r1` pinned at main (window 7). The project moves; the branch holds window 30, another tracker repo and model. `r1`'s branch merges main. In `r1`, the window, the task settings, the gh hook's view, `uses_tracker`, the bindings, the flow and `factory sdlc show` all answer from its code commit. Outside the run: the branch. Its laid tree survives laying the branch. |
| 2 | `test_the_same_on_a_second_clone_reads_that_runs_own_code_commit` | `tests/test_factory_side.py` | tools | A second clone's run `r2`, pinned at a later main (window 8, repo two), merges the move and answers from its own code commit. |
| 3 | `test_a_run_started_after_the_move_reads_its_config_pin_while_the_branch_moves_on` | `tests/test_factory_side.py` | tools | `r3` started after the move has a config pin. A live change then lands (window 40). `r3` reads 30, `r1` reads 7, outside reads 40. |
| 4 | `test_a_run_pinned_before_the_move_that_never_merges_main_reads_its_checkout_as_before` | `tests/test_factory_side.py` | tools | `r1` without the merge reads its checkout's `.factory`; nothing is laid. |
| 5 | `test_a_run_with_no_pin_that_finds_nothing_is_refused_naming_it` | `tests/test_factory_side.py` | tools | After the merge and with no fetched branch, an unpinned `r9` is refused with "run r9 has no pin" followed by the reader's own reason. |
| 6 | `test_a_run_with_no_pin_that_reads_the_fetched_branch_is_refused_in_the_settings_own_words`, `test_a_tree_that_is_no_checkout_is_refused_in_the_settings_own_words`, `test_a_pinned_run_whose_factory_toml_breaks_after_the_move_is_refused_in_the_parsers_words` | `tests/test_factory_side.py` | tools | A refusal that is not "the reader found nothing" (a bad setting in the fetched branch or in a tree that is no checkout; a broken `.factory.toml` in a pinned run) keeps its own words, with no "has no pin", and lays nothing. |

The existing tests that cover what moves: `tests/test_factory_side.py` (`Moved`, `ItsOwnFolder`: a config commit is
laid as before), `tests/test_settings_kinds.py` (the move's tests: `_moving` through `lay_branch` carries the same
keys and files), `tests/test_configbranch.py` and `tests/test_flow_pin.py`.

Fixtures to reuse: `Remote`, `git`, `commit_all` (`tests/test_flow_pin.py`); `MOVED`, `TASKS`, `branch_files`
(`tests/test_factory_side.py`).

## Implementation Checklist

1. [x] Move `split` into `plugins/factory/sfactory/configbranch.py` (with `import tomllib` and `tomledit`), and make `lay_branch` fill a missing settings file with the factory half (`split`) of the commit's own code config.
2. [x] Delete `split` from `plugins/factory/sfactory/settingskinds.py`; make `_move` call `configbranch.split` and `_moving` lay its files through `configbranch.lay_branch`.
3. [x] Change `config_commit` and `side` in `plugins/factory/sfactory/projectfacts.py`, adding `_refs`, `_config_of` and `_says_moved`.
4. [x] Change `load` and `laid` in `plugins/factory/sfactory/config.py`.
5. [x] Replace the "Every reader reads the same place" paragraph in `docs/factory-toml.md`.
6. [x] Add `UNMOVED`, `move` and the `OpenAtTheMove` class (tests 1–5) to `tests/test_factory_side.py`.
7. [x] Run the tests named in Testing Approach (`python3 -m unittest tests.test_factory_side tests.test_settings_kinds tests.test_configbranch tests.test_flow_pin`) and fix what they report.

## Acceptance Criteria

- [x] A run pinned before its project moved, whose branch then merged main, answers every `factory` reader from its code commit: `config.load`, the task settings, `tasks_cli.uses_tracker`, the bindings, `sdlc.load`, the gh hook's view and `factory sdlc show` (test 1).
- [x] The same holds for such a run on a second clone, reading its own code commit (test 2).
- [x] A run started after the move reads its config pin, however the branch moves on (test 3).
- [x] A run pinned before the move that never merges main reads its checkout's folder as before, and nothing is laid (test 4).
- [x] A run with no pin, whose reader finds nothing, is refused with words naming the run (test 5).
- [x] `config.laid` keeps the laid tree of a commit a code pin reads (test 1).
- [x] `settingskinds.split` no longer exists; `configbranch.split` is its one definition, and `lay_branch` is the one place a commit's `settings.toml` is filled (reading the code).
- [x] Nothing is written at the move: `settingskinds._moving` creates no pin and no commit beyond the branch's first (reading the code).

## Open Questions

- [x] Pin the runs open at the move to a config commit, as the ask's first item says? Decided by the principal: no.
  One rule in the reader covers every run (this clone, another clone, one started a second before the move); pinning
  at the move would be a second mechanism for the same fact.
- [x] The move's preview naming the runs it pins (the ask's third criterion)? Decided by the principal: not in this
  task. There are no runs to pin now, and a `config-move` preview is its own work: filed as its own task if wanted.
- [x] Acceptance 1 says "engine test on a fixture project". Decided: tools-tier tests over a real local remote and
  clones (`tests/test_factory_side.py`), because what failed was the checkout's reader, which the CLI runs; the
  engine's read of a pair (`flow.at_ref`) never failed.
- [x] Task 789's hand-set config pin: no action. It ends with that run (`flow.unpin_run`).
