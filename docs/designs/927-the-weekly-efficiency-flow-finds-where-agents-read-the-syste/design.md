# #927: The weekly efficiency flow finds where agents read the system's own data directly instead of through the CLI, and files the missing command

**Design:** approved

## Description

Nothing tells us which facts agents could not get from the CLI. Over 14 days agents ran `sqlite3`, `temporal`, `tail`
and `docker` against the factory's own stores, logs, Temporal server and containers, and the only record is a tally
made by hand. This change adds one detector, `direct-read`, to the efficiency scan that the weekly flow's first step
already runs. It derives what "the system's own data" is from the modules that own those facts (`stores.py` for the
state folder, `engine.py` for the engine's log folder, Temporal ports and Compose project). Each finding names what was
reached, never a command's arguments. It carries a typical fix ("add the read to the engine's table"), so the flow's
existing agent and file-tasks steps file the missing command.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/stores.py` | Modify | Adds `entry_name`: the declared name (store or place) of an entry at the top of the state folder. `undeclared` now uses it, so one function says what is declared. |
| 2 | `plugins/factory/sfactory/engine.py` | Modify | Adds `log_dir()`, the one owner of the engine's log folder. `worker_log` and `retired_logs` build on it. |
| 3 | `plugins/factory/sfactory/efficiency.py` | Modify | Adds the `direct-read` detector. `SystemData` (derived at each scan) says what a path or a command word reaches. `Call.reaches` keeps that name. The detector comes with its typical fix, a section in the scan's markdown and the projects behind each pattern. |
| 4 | `tests/test_efficiency.py` | Modify | Adds unit tests. A store read names the store. The same command on a file that is not the system's finds nothing. No argument text survives. The session's own run and checkouts are left out. Temporal's port and the engine's containers are named. The CLI scan shows the section. |
| 5 | `tests/test_efficiency_patterns.py` | Modify | Adds unit tests. A direct read found makes the flow's first step end `found`, with the engine-table fix and its projects. A week with none ends `nothing`. |
| 6 | `tests/repo/test_stores.py` | Modify | Adds a unit test of `entry_name` over stores (any version, SQLite companions), places and an undeclared name. |
| 7 | `docs/tasks/F-32-efficiency-scout.md` | Modify | Adds the `direct-read` row to the detector table and one paragraph on what counts as the system's data. |

The review also added `run_of` to `runner.py` (the inverse of `run_place`), `outputs.py` and `agentsession.py` (see Open Questions).

No rules file changes. Turning the flow on for one project is a live configuration action, not a repository change
(see Open Questions).

## Technical Design

### What is wrong

The scan reduces a Bash call to its `command_head` (`sqlite3`, `tail`) for privacy. So no finding can say *what* a
command reached, and the flow cannot find that an agent went to the runs database instead of `factory engine get`.

### The fix

While a transcript is read (in its reading process, the one place the command text exists), each Read, Grep, Glob and
Bash call is checked against `SystemData`. Only the name of what it reached is kept, in `Call.reaches`, beside the
command head. The text is dropped as before. The new detector `Scout.direct` turns a session's reaching calls into one
`direct-read` finding:

- its items are the names reached, with counts (`runs ×12`, `logs ×4`);
- its project and department are the session's, as for every finding;
- its time and dollars come from `_sum` over those calls.

`patterns()` groups it by department like any detector and keeps it when time was measured. So the flow's existing
route applies unchanged: patterns step `found`, then the `efficiency` agent, then `file-tasks`. A week with none ends
`nothing` and no agent runs.

```
transcript line ──read_session──▶ Call(target="sqlite3", reaches="runs")   # text dropped here
                                        │
                Scout.direct ───────────▶ Finding(direct-read, project, items=["runs ×12"])
                                        │
           patterns() ─ found ─▶ efficiency agent (judges the read to add) ─▶ file-tasks
                      └ nothing ─▶ end
```

### What "the system's own data" is (derived, never a list of commands)

| Reached | Derived from | Name in the finding |
|---|---|---|
| A path under the state folder | `stores.state_dir()`; the entry's declared name via `stores.entry_name` (any store version, a database's companions, any place) | the store or place name (`runs`, `tasks.db`, `logs`, `outputs` …); `state folder` for the folder itself or an undeclared entry |
| A store file an environment variable names | `stores.path` for each store with `env` set | the store's name |
| The engine's log folder | `engine.log_dir()` | `engine logs` |
| The engine's Temporal server or its UI | `engine.shared().server_port`, `ui_port` in a `host:port` word | `temporal` |
| The engine's containers | `engine.PROJECT`: a `<project>-<service>-<n>` container name, or the project after `-p` / `--project-name` | `engine containers` |

Two kinds of path are the session's own work, not the system's data:

- **A run's checkout.** The `worktrees` place holds code, read through git.
- **Anything of the session's own run.** Asked of `runner.run_of`, the inverse of `runner.run_place` (its worktree,
  its log and report; its `outputs/<run>` and `sessions/<run>` folders through `outputs.run_of` and
  `agentsession.run_of`). A path counts as the run's own when `run_of` gives the session's run id for it.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where a command is matched | In `read_session`, in the reading process, before the text is dropped | The scanner's privacy rule: only names leave the reading. |
| What counts | Paths and words checked against facts the owners hold | The ask forbids a command list; `sqlite3`, `tail` and `cat` all reduce to "reached `runs`". |
| Counted or priced | Added to `COUNTED` (never dropped by `min_usd`) | A cheap direct read still shows a missing CLI read. No new threshold is needed, because each read is the signal. |
| One finding per session | Items carry every source with its count (`_top(reached, len(reached))`) | There are about 20 possible sources, a small set; the agent sees them all. |
| Per project | Each pattern gains `projects` (project ×events) for every detector, and the markdown gets a per-project table for `direct-read` | The ask wants "per project". A pattern is by department, so projects ride on it generically. |
| Processes (`ps`, `pgrep`, `lsof`) | Not matched | A process has no declared name to derive from (Open Questions). |
| The flow being on | A live action after the change lands, not code | Code never names a project, and a new schedule starts paused until its first run by hand (`schedules.NEW_FLOW_NOTE`). |

### Code Examples

```python
# plugins/factory/sfactory/stores.py — replaces `undeclared`, with `entry_name` added above it
def entry_name(name: str) -> str:
    """The declared name of `name`, an entry at the top of the state folder: the place's (a database's SQLite
    companions folded in), the store's for any file of it whatever its version (`_family`), or "" when nothing here
    declares it."""
    bare = next((name.removesuffix(c) for c in SIDECARS if name.endswith(c)), name)
    if bare in PLACE:
        return bare
    return next((s.name for s in STORES if _family(s).fullmatch(name)), "")


def undeclared(state: Path) -> list[str]:
    """The names at the top of the state folder `state` that nothing here declares, sorted (`entry_name`)."""
    if not state.is_dir():
        return []
    return [entry.name for entry in sorted(state.iterdir()) if not entry_name(entry.name)]
```

```python
# plugins/factory/sfactory/engine.py — replaces `worker_log` and `retired_logs`, with `log_dir` added above them
def log_dir() -> Path:
    """The engine's own log folder: each build's worker log, and logs/retired/ for the retired builds' logs."""
    return SHARE / "logs"


def worker_log(build: str) -> Path:
    """A build's worker log: it lives with its build; retire keeps it in logs/retired/ (`keep_worker_log`)."""
    return log_dir() / f"worker-{build}.log"


def retired_logs() -> Path:
    return log_dir() / "retired"
```

```python
# plugins/factory/sfactory/efficiency.py — imports: add `import os` after `import json`
import os
```

```python
# plugins/factory/sfactory/efficiency.py — DETECTORS and COUNTED
DETECTORS = (
    "repeat-read", "big-read", "oversized-result", "repeat-call", "retry-unchanged", "polling", "cache-rebuild",
    "long-context", "subagent-overspawn", "subagent-reread", "base-context", "duplicate-effort",
    "permission-prompts", "user-correction", "direct-read",
    "runtime-repeat-prompt", "runtime-expensive-model", "runtime-retry", "runtime-unused",
)
# Detectors that count events rather than dollars: reported by count, never dropped by min_usd. A direct read is a read
# the CLI lacks whatever it cost.
COUNTED = {"permission-prompts", "user-correction", "direct-read"}
```

```python
# plugins/factory/sfactory/efficiency.py — the Call dataclass
@dataclass
class Call:
    """One tool call, reduced to what is safe to keep: no input values except paths, the command head and the name of
    the system's data it reached."""

    id: str
    name: str
    ts: float
    turn: int
    key: str  # hash of the normalised input: equal keys = identical calls
    target: str = ""  # file path, command head, skill or subagent type
    span: str = ""  # a Read's offset:limit ("" = whole file)
    sleep: float = 0.0  # seconds of `sleep` in a shell command
    result_tokens: int = 0
    error: bool = False
    prompted: bool = False  # the user had to approve it
    rejected: bool = False
    reaches: str = ""  # the system's own data it reached directly, by name (SystemData.reached); "" for none
```

```python
# plugins/factory/sfactory/efficiency.py — new section after `_tokens`, before TWO_WORD
# The names a direct read gives what it reached outside the state folder's declared entries (stores.py names those).
ENGINE_LOGS = "engine logs"
TEMPORAL = "temporal"
CONTAINERS = "engine containers"
STATE_FOLDER = "state folder"  # the folder itself, or an entry of it nothing in stores.py declares
HOST_PORT = re.compile(r"(?:[a-z][a-z0-9+.-]*://)?[\w.-]+:(\d+)(?:/\S*)?")
COMMAND_SPLIT = re.compile(r"[=|;&<>()]")


def _within(path: str, folder: str) -> bool:
    return bool(folder) and (path == folder or path.startswith(folder.rstrip("/") + "/"))


@dataclass(frozen=True)
class SystemData:
    """Where the factory keeps its own data on this machine, each with the name a finding gives it. It is derived at
    each scan from the owners of those facts (`system_data`), never a list of commands. It is plain values, so it
    travels to the reading processes."""

    state: str  # stores.state_dir()
    logs: str  # engine.log_dir()
    checkouts: str  # the runs' checkouts (the state folder's `worktrees` place): code, read through git, not data
    home: str = ""  # the user's home folder, for a word that spells it $HOME
    named: tuple[tuple[str, str], ...] = ()  # (file, store name): each store file an environment variable names
    ports: tuple[int, ...] = ()  # the engine's Temporal server and UI host ports
    compose: str = ""  # the engine's Docker Compose project

    def own_run(self, cwd: str) -> str:
        """The run a session works for, as the run's layout says its working folder is one of its own
        (`runner.run_of`); "" for a session outside a run."""
        path = os.path.normpath(cwd) if cwd else ""
        return runner.run_of(Path(self.state), Path(path)) if _within(path, self.state) else ""

    def reached(self, word: str, own: str = "") -> str:
        """The name of the system's own data a path or a command word reaches; "" for none. It is one of: a store or
        a place of the state folder by its declared name, the engine's logs, its Temporal server, its containers. A
        path in a checkout, or one the run's layout says is of the session's own run (`own`, `runner.run_of`), is the
        session's own work."""
        if self.compose and re.fullmatch(rf"{re.escape(self.compose)}-[\w.-]+-\d+", word):
            return CONTAINERS
        if (m := HOST_PORT.fullmatch(word)) and int(m.group(1)) in self.ports:
            return TEMPORAL
        path = word.removeprefix("file:").split("?")[0]
        for var, value in (("HOME", self.home), (stores.STATE_VAR, self.state)):  # only these two: another variable
            for form in (f"${var}", f"${{{var}}}"):  # (a step's $FACTORY_OUT) meant the session's, not the scanner's
                if path == form or path.startswith(form + "/"):
                    path = value + path[len(form):]
        if not path.startswith(("/", "~")):
            return ""
        full = os.path.normpath(os.path.expanduser(path))
        named = dict(self.named)
        if full in named:
            return named[full]
        if _within(full, self.logs):
            return ENGINE_LOGS
        if not _within(full, self.state):
            return ""
        parts = Path(full).relative_to(self.state).parts
        if not parts:
            return STATE_FOLDER
        if _within(full, self.checkouts) or (own and runner.run_of(Path(self.state), Path(full)) == own):
            return ""
        return stores.entry_name(parts[0]) or STATE_FOLDER

    def reached_by(self, command: str, own: str = "") -> str:
        """What a shell command reaches of the system's own data: the first of its words `reached` names, or the
        engine's Compose project after `-p` / `--project-name`; "" for none."""
        try:
            words = shlex.split(command, comments=True)
        except ValueError:
            words = command.split()
        parts = [p for w in words for p in COMMAND_SPLIT.split(w) if p]
        for before, word in zip(["", *parts], parts):
            if self.compose and before in ("-p", "--project-name") and word == self.compose:
                return CONTAINERS
            if found := self.reached(word, own):
                return found
        return ""


def system_data() -> SystemData:
    """Where the system keeps its own data on this machine, read from the owner of each fact: stores.py (the state
    folder, its entries, the store files an environment variable names) and engine.py (its log folder, its Temporal
    server's ports, its Compose project)."""
    from . import engine  # read when a scan asks: it reads engine.toml

    state = stores.state_dir()
    shared = engine.shared()
    return SystemData(
        state=os.path.normpath(state), logs=os.path.normpath(engine.log_dir()), home=str(Path.home()),
        named=tuple((os.path.normpath(stores.path(state, s.name)), s.name) for s in stores.STORES
                    if s.env and os.environ.get(s.env)),
        ports=(shared.server_port, shared.ui_port), compose=engine.PROJECT)
```

```python
# plugins/factory/sfactory/efficiency.py — replaces `_call`
def _call(block: dict, ts: float, turn: int, system: SystemData | None = None, own: str = "") -> Call:
    name, inp = block.get("name", "?"), block.get("input") or {}
    call = Call(id=block.get("id", ""), name=name, ts=ts, turn=turn, key=_key(name, inp))
    if name in ("Read", *EDIT_TOOLS):
        call.target = str(inp.get("file_path") or inp.get("notebook_path") or "")
        if name == "Read" and (inp.get("offset") or inp.get("limit")):
            call.span = f"{inp.get('offset', '')}:{inp.get('limit', '')}"
    elif name in ("Grep", "Glob"):
        call.target = str(inp.get("path") or "")
    elif name == "Bash":
        cmd = str(inp.get("command") or "")
        call.target = command_head(cmd)
        call.sleep = sum(float(s) for s in re.findall(r"(?:^|[\s;&|(])sleep\s+(\d+(?:\.\d+)?)", cmd))
        call.reaches = system.reached_by(cmd, own) if system else ""
    elif name in SPAWN_TOOLS:
        call.target = str(inp.get("subagent_type") or "general-purpose")
    elif name == "Skill":
        call.target = str(inp.get("skill") or "")
    if system and name in ("Read", "Grep", "Glob") and call.target:
        call.reaches = system.reached(call.target, own)
    if call.target and not SAFE_WORD.match(call.target.replace(" ", "_")) and name not in ("Read", "Grep", "Glob", *EDIT_TOOLS):
        call.target = "?"
    return call
```

```python
# plugins/factory/sfactory/efficiency.py — replaces `read_session` (the signature, its docstring and the `_call` line change)
def read_session(path: str, corrections: list[tuple[str, str]] | None = None,
                 system: SystemData | None = None) -> Session | None:
    """One transcript, reduced (see the module docstring). None if it holds no model request. With `system`, each
    call that reached the system's own data keeps that data's name (`Call.reaches`), never the words that reached it."""
    p = Path(path)
    patterns = [(n, re.compile(rx, re.I)) for n, rx in (corrections or list(DEFAULT_CORRECTIONS.items()))]
    s = Session(id=p.stem, path=path)
    if p.parent.name == "subagents":
        s.is_subagent, s.parent_id = True, p.parent.parent.name
        meta = p.with_suffix(".meta.json")
        if meta.is_file():
            try:
                info = json.loads(meta.read_text())
                s.agent_type = str(info.get("agentType") or "")
            except (OSError, ValueError):
                pass
    by_msg: dict[str, int] = {}
    calls: dict[str, Call] = {}
    try:
        f = open(p, errors="replace")
    except OSError:
        return None
    with f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not isinstance(r, dict):
                continue
            kind = r.get("type")
            if kind not in ("assistant", "user", "system"):
                continue
            if r.get("isSidechain") and not s.is_subagent:
                continue  # an old-format subagent inside its parent's file: its cost is not split out in v0.1
            if not s.cwd and r.get("cwd"):
                s.cwd = r["cwd"]
            if r.get("gitBranch") and r["gitBranch"] != "HEAD":
                s.branch = r["gitBranch"]
            ts = _ts(r.get("timestamp"))
            msg = r.get("message") if isinstance(r.get("message"), dict) else {}
            if kind == "assistant":
                mid = msg.get("id") or r.get("uuid") or str(len(s.turns))
                usage = msg.get("usage") or {}
                if mid not in by_msg:
                    by_msg[mid] = len(s.turns)
                    s.turns.append(Turn(ts=ts, model=str(msg.get("model") or ""), mid=str(mid)))
                t = s.turns[by_msg[mid]]
                t.input = max(t.input, int(usage.get("input_tokens") or 0))
                t.output = max(t.output, int(usage.get("output_tokens") or 0))
                t.cache_write = max(t.cache_write, int(usage.get("cache_creation_input_tokens") or 0))
                t.cache_write_1h = max(t.cache_write_1h, int((usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0))
                t.cache_read = max(t.cache_read, int(usage.get("cache_read_input_tokens") or 0))
                for b in msg.get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        c = _call(b, ts, by_msg[mid], system, system.own_run(s.cwd) if system else "")
                        t.n_tools += 1
                        s.calls.append(c)
                        calls[c.id] = c
                        if c.name == "Skill" and c.target:
                            s.skills[c.target] += 1
                            s.skill_order.append(c.target)
            elif kind == "user":
                content = msg.get("content")
                blocks = content if isinstance(content, list) else []
                results = [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_result"]
                if results:
                    decision = r.get("permissionDecision") or {}
                    tur = r.get("toolUseResult")
                    for b in results:
                        c = calls.get(b.get("tool_use_id", ""))
                        if c is None:
                            continue
                        c.result_tokens = _tokens(_result_len(b.get("content")))
                        c.error = bool(b.get("is_error")) or (isinstance(tur, str) and tur.startswith("Error"))
                        src = str(decision.get("source") or "")
                        c.prompted = src.startswith("user")
                        c.rejected = decision.get("decision") == "reject" and src.startswith("user")
                    continue
                text = content if isinstance(content, str) else " ".join(
                    str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
                m = re.search(r"<command-name>/?([\w:.-]+)</command-name>", text[:500])
                if m:
                    s.skills[m.group(1)] += 1
                    s.skill_order.append(m.group(1))
                if text.lstrip().startswith("This session is being continued"):
                    s.compactions.append(len(s.turns))
                pk = _prompt_kind(r, text)
                if pk:
                    s.prompts.append(Prompt(ts=ts, turn=len(s.turns), kind=pk,
                                            correction=_correction(text, patterns) if pk == "typed" else ""))
            elif r.get("subtype") == "compact_boundary":
                s.compactions.append(len(s.turns))
    return s if s.turns else None
```

```python
# plugins/factory/sfactory/efficiency.py — Scout: replaces `session`, adds `direct` after `people`
    def session(self, s: Session) -> None:
        self.reads(s)
        self.results(s)
        self.repeats(s)
        self.polling(s)
        self.cache(s)
        self.people(s)
        self.direct(s)

    def direct(self, s: Session) -> None:
        """The session's reads of the system's own data around the CLI, by what each reached (never its words)."""
        calls = [c for c in s.calls if c.reaches]
        if calls:
            reached = Counter(c.reaches for c in calls)
            self.add(s, "direct-read", _sum(s, calls), len(calls),
                     f"{len(calls)} reads of the system's own data around the CLI ({len(reached)} sources)",
                     _top(reached, len(reached)))
```

```python
# plugins/factory/sfactory/efficiency.py — replaces `_read_all`
def _read_all(paths: list[Path], corrections, workers: int) -> list[Session]:
    """Each transcript read in a process of its own, `workers` at once: parsing holds the interpreter. Each reads
    against where the system keeps its own data, derived once for the scan (`system_data`)."""
    system = system_data()
    found = atonce.run(_read_one, [(str(p), corrections, system) for p in paths], workers, processes=True)
    return [s for s in found if s]
```

```python
# plugins/factory/sfactory/efficiency.py — replaces `markdown`: the new "Direct reads" section after "Permission prompts"
def markdown(report: Report, top: int = 20) -> str:
    out = [
        f"# Efficiency scan: {report.scope}, since {report.since} UTC",
        "",
        f"{report.sessions} sessions ({report.factory_runs} factory runs) and {report.subagents} subagents · "
        f"${report.usd:,.2f} estimated · {ui_fmt.tokens(report.tokens)} tokens · cache reads {report.cache_read_share:.0%} of input",
    ]
    if report.runtime_calls:
        out.append(f"Runtime: {report.runtime_calls} model calls, ${report.runtime_usd:,.2f}")
    per: Counter = Counter()
    each = display.glance()  # a glance of each detector's: the full list is --json
    priced = []
    for f in report.findings:  # sorted by $: keep the biggest few of each detector so one pattern can't fill the table
        if f.detector not in COUNTED and per[f.detector] < each:
            per[f.detector] += 1
            priced.append(f)
    out += ["", "## Top findings", "",
            f"At most {each} per detector; the full list is `--json`. At stake = what the pattern cost (an upper "
            "bound on the saving; findings can overlap).", "",
            "| # | Detector | At stake | Tokens | Project | Department | Session | When | What | Top items |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for i, f in enumerate(priced[:top], 1):
        sess = short_id(f.session) if f.session else (", ".join(short_id(x) for x in f.sessions[:3]) or "all")
        out.append(f"| {i} | {f.detector} | ${f.usd:,.2f} | {ui_fmt.tokens(f.tokens)} | {f.project} | {f.department} | {sess} ({f.source}) | "
                   f"{f.when} | {_cell(f.what)} | {_cell('; '.join(f.items[:4]))} |")
    if not priced:
        out.append("| — | nothing above the thresholds | | | | | | | | |")
    out += ["", "## By department", "",
            "Fixes go to the department that owns the work: its skills, its agents, its runs.", "",
            "| Department | Spend | Findings | At stake | Biggest patterns ($) |", "|---|---|---|---|---|"]
    for d in report.departments:
        out.append(f"| {d['department']} | ${d['usd']:,.2f} | {d['findings']} | ${d['at_stake_usd']:,.2f} | "
                   f"{_cell('; '.join(d['detectors']))} |")
    totals: dict[str, list[float]] = defaultdict(lambda: [0, 0.0])
    for f in report.findings:
        totals[f.detector][0] += f.count
        totals[f.detector][1] += f.usd
    out += ["", "## By detector", "", "| Detector | Findings | Events | At stake |", "|---|---|---|---|"]
    for name in DETECTORS:
        n = sum(f.detector == name for f in report.findings)
        if n:
            out.append(f"| {name} | {n} | {int(totals[name][0])} | ${totals[name][1]:,.2f} |")
    corr = [f for f in report.findings if f.detector == "user-correction"]
    if corr:
        out += ["", "## Corrections (learning-loop candidates)", "",
                "| Session | Project | Department | When | Corrections | Work before them | Categories |",
                "|---|---|---|---|---|---|---|"]
        for f in sorted(corr, key=lambda f: -f.count)[:top]:
            out.append(f"| {short_id(f.session)} | {f.project} | {f.department} | {f.when} | {f.count} | ${f.usd:,.2f} | "
                       f"{_cell('; '.join(i for i in f.items if '×' in i))} |")
    perm = [f for f in report.findings if f.detector == "permission-prompts"]
    if perm:
        heads: Counter = Counter()
        for f in perm:
            for item in f.items:
                name, _, n = item.rpartition(" ×")
                heads[name] += int(n or 0)
        out += ["", "## Permission prompts", "",
                f"{sum(f.count for f in perm)} approvals in {len(perm)} sessions; most asked: "
                + ", ".join(_top(heads, 8))]
    direct = [f for f in report.findings if f.detector == "direct-read"]
    if direct:
        out += ["", "## Direct reads of the system's data", "",
                "Reads around the CLI, by what they reached: each is a read the CLI lacks.", "",
                "| Project | Sessions | Reads | Reached |", "|---|---|---|---|"]
        rows = []
        for project in {f.project for f in direct}:
            mine = [f for f in direct if f.project == project]
            reached: Counter = Counter()
            for f in mine:
                for item in f.items:
                    name, _, n = item.rpartition(" ×")
                    reached[name] += int(n or 0)
            rows.append((sum(f.count for f in mine), project, len(mine), reached))
        for reads, project, n, reached in sorted(rows, key=lambda r: (-r[0], r[1]))[:top]:
            out.append(f"| {project} | {n} | {reads} | {_cell(', '.join(_top(reached, len(reached))))} |")
    out += ["", "## By project", "", "| Project | Sessions | Cost | Subagents | Factory runs | Cache read share |",
            "|---|---|---|---|---|---|"]
    for r in report.projects:
        out.append(f"| {r['project']} | {r['sessions']} | ${r['usd']:,.2f} | ${r['subagent_usd']:,.2f} | "
                   f"${r['factory_run_usd']:,.2f} | {r['cache_read_share']:.0%} |")
    if report.errors:
        out += ["", "Problems: " + "; ".join(report.errors)]
    return "\n".join(out)
```

```python
# plugins/factory/sfactory/efficiency.py — replaces `timeline`
def timeline(s: Session) -> list[dict]:
    """A session's tool calls, safe to show: names, paths, command heads, what they reached, sizes and costs."""
    rows = []
    for c in s.calls:
        tokens, usd = call_cost(s, c)
        rows.append({"turn": c.turn, "when": _when(c.ts), "tool": c.name, "target": rel(s, c.target),
                     "span": c.span, "reaches": c.reaches, "result_tokens": c.result_tokens, "error": c.error,
                     "prompted": c.prompted, "sleep": c.sleep, "usd": round(usd, 4), "key": c.key})
    return rows
```

```python
# plugins/factory/sfactory/efficiency.py — FIXES: one entry added after "user-correction"
    "direct-read": "a read in the engine's table (`engine/api.py` READS, served by `factory engine get`, the API and "
                   "the Desk) for the fact the session went to the store, log, server or container for",
```

```python
# plugins/factory/sfactory/efficiency.py — replaces `patterns`: each pattern gains `projects`
def patterns(report: Report, show: Callable[[str], str]) -> dict:
    """The scan's findings as patterns, one per (department, detector): a fix removes a pattern, not one session's
    symptom, and goes to the department that owns what it changes. Ranked by the machine time at stake (`seconds`),
    then by how many sessions it recurs in: time lost is what the principal optimises, so its $ is shown beside and
    never ranked by. Every pattern with time lost measured is kept, and a scan error (a pattern of its own): by what
    was measured, no count. Each carries its class of time lost (`LOST_CLASS`), its typical fix, the projects it was
    found in with their events, and the timeline of its worst session (`show`). One with no time measured is folded
    into `later` (`left` says how many), on a line with no timeline: shown, not filed. `outcome` is `nothing` when
    none is kept."""
    groups: dict[tuple[str, str], list[Finding]] = {}
    for f in report.findings:
        groups.setdefault((f.department, f.detector), []).append(f)
    made = []
    for (department, detector), found in groups.items():
        found.sort(key=lambda f: (-f.seconds, -f.count, -f.usd))
        sessions = list(dict.fromkeys(s for f in found for s in ([f.session] if f.session else f.sessions)))
        items = Counter(i for f in found for i in f.items)
        projects: Counter = Counter()
        for f in found:
            projects[f.project] += f.count
        made.append({"department": department, "detector": detector, "lost": LOST_CLASS.get(detector, ""),
                     "seconds": round(sum(f.seconds for f in found), 1), "usd": round(sum(f.usd for f in found), 2),
                     "count": sum(f.count for f in found), "sessions": sessions,
                     "projects": _top(projects, len(projects)),
                     "items": [i for i, _ in items.most_common()], "what": [f.what for f in found],
                     "fix": fix_for(detector)})
    made.sort(key=lambda p: (-p["seconds"], -len(p["sessions"]), -p["count"], p["department"], p["detector"]))
    made += [{"department": "", "detector": "scan-error", "lost": "", "seconds": 0.0, "usd": 0.0, "count": 1,
              "sessions": [], "projects": [], "items": [e],
              "what": [e], "fix": fix_for("scan-error")} for e in report.errors]
    kept = [p for p in made if p["seconds"] > 0 or p["detector"] == "scan-error"]
    later = [p for p in made if p not in kept]
    for p in kept:
        p["worst"] = {"session": p["sessions"][0], "timeline": show(p["sessions"][0])} if p["sessions"] else None
    return {"since": report.since, "scope": report.scope, "sessions": report.sessions, "usd": report.usd,
            "patterns": kept, "left": len(later), "later": later,
            "outcome": "found" if kept else "nothing"}
```

```python
# plugins/factory/sfactory/efficiency.py — replaces `write_patterns`: a "Projects" line per pattern
def write_patterns(made: dict, out) -> str:
    """patterns.json (for code) and patterns.md (for the agent) into `out`; the step's summary."""
    out = Path(out)
    (out / "patterns.json").write_text(json.dumps(made, indent=1) + "\n")
    lines = ["# Efficiency patterns", "",
             f"{made['scope']}, since {made['since']} UTC: {made['sessions']} sessions, ${made['usd']:,.2f} estimated. "
             f"{len(made['patterns'])} patterns, ranked by the machine time at stake, then by how often they recur "
             "($ beside each, not ranked by)"
             + (f"; {made['left']} more with no time measured, not filed." if made["left"] else ".")]
    for n, p in enumerate(made["patterns"], 1):
        lines += ["", f"## {n}. {p['department'] or 'The scan'}: {p['detector']}", "",
                  f"- Time at stake: {_minutes(p['seconds'])}" + (f" ({p['lost']})" if p["lost"] else "")
                  + f" · ${p['usd']:,.2f} · {p['count']} times · {len(p['sessions'])} sessions",
                  f"- Typical fix: {p['fix']}"]
        lines += [f"- Projects: {', '.join(p['projects'])}"] if p.get("projects") else []
        lines += [f"- Behind it: {', '.join(p['items'])}"] if p["items"] else []
        lines += [f"- {w}" for w in p["what"]]
        if p.get("worst"):
            lines += ["", f"Worst session `{p['worst']['session']}`:", "", "```", p["worst"]["timeline"], "```"]
    if made.get("later"):
        lines += ["", "## No time measured: shown, not filed", ""]
        lines += [f"- {p['department'] or 'The scan'}: {p['detector']} · {_minutes(p['seconds'])} · ${p['usd']:,.2f} · "
                  f"{len(p['sessions'])} sessions" for p in made["later"]]
    (out / "patterns.md").write_text("\n".join(lines) + "\n")
    return f"{len(made['patterns'])} pattern{'s' if len(made['patterns']) != 1 else ''} to fix" + (
        f", {made['left']} with no time measured" if made["left"] else "")
```

```python
# plugins/factory/sfactory/efficiency.py — replaces `session_for_show` and `show_text`: the timeline says what a call reached
def session_for_show(cfg: Config, session: str) -> Session | None:
    """One session as `factory efficiency show` reads it, placed and owned; None when it has no model requests."""
    found = find_transcript(Path(cfg.efficiency.projects_dir).expanduser(), session)
    s = read_session(str(found), system=system_data()) if found else None
    if s is not None:
        place(s)
        s.department = department_of(s, Org([s.repo_root]))
    return s


def show_text(s: Session) -> str:
    head = (f"session {s.id} · {s.repo} · {s.department} · {s.origin}{' ' + s.capability if s.capability else ''} · branch {s.branch or '?'}"
            f" · {len(s.turns)} requests · ${s.usd:,.2f} · {len(s.compactions)} compactions · "
            f"{sum(p.kind == 'typed' for p in s.prompts)} prompts")
    lines = [head, f"{'turn':>5}  {'when':16}  {'tool':12}  {'result':>7}  {'$':>7}  flags  target"]
    for r in timeline(s):
        flags = ("E" if r["error"] else "-") + ("P" if r["prompted"] else "-") + ("S" if r["sleep"] else "-")
        lines.append(f"{r['turn']:>5}  {r['when']:16}  {r['tool'][:12]:12}  {ui_fmt.tokens(r['result_tokens']):>7}  "
                     f"{r['usd']:>7.3f}  {flags:5}  {r['target']}{' [' + r['span'] + ']' if r['span'] else ''}"
                     f"{' reached ' + r['reaches'] if r['reaches'] else ''}")
    lines.append("flags: E = error, P = waited for approval, S = slept; reached = the system's own data, read directly")
    return "\n".join(lines)
```

The docs row (`docs/tasks/F-32-efficiency-scout.md`, the detector table, after `user-correction`):

```markdown
| direct-read | a Read, Grep, Glob or shell command reaches the system's own data around the CLI: a store or place of the state folder (`stores.py`), the engine's log folder, its Temporal server's ports, its Compose containers; a run's checkout and the session's own run are its own | counted; names what was reached, per project; fix: a read in the engine's table |
```

## Principles

- principles.reuse: it is one more detector in the existing `efficiency` flow and scan (`Scout`, `Finding`, `patterns`, `FIXES`, the `efficiency-patterns` → `efficiency` → `task-file` route), with no new flow, block, setting or store. Also weighed: a hook that blocks `sqlite3` (it would stop the work, not find the gap), and the `permission-prompts` detector's items (they hold command heads only, so they cannot say what was reached).
- principles.a-flow: the finding, filing and schedule are the existing flow's steps. Turning it on for a project is the `flow.attach` action (a `flow-apply` run) plus the schedule's `resume` action, never code.
- principles.generic: nothing names a project or a command. The sources are read from `stores.py` and `engine.py`, so any project's sessions are scanned against the same derived set. The one project named in this doc, under Open Questions, is a consumer cited as an example.
- principles.root-cause: the root cause is that a Bash call keeps only its command head, so no finding can say what it reached. The fix keeps the *name* of what was reached for every call at read time, so each new store, place or port declared by its owner is covered by construction.
- principles.simple: it adds one detector, one derived value class and two small owner functions (`entry_name`, `log_dir`), and no threshold. The projects field and the markdown section serve the ask's "per project" and "scan shows it by hand".
- principles.prior-art: Kubernetes makes etcd reachable only through its API server, and its audit log records reads by resource, never payload; taken: name the resource reached, drop the body; left: blocking access. PostgreSQL's `pg_stat_statements` normalises queries by dropping their constants; taken: keep the shape (the command head and the source), drop the arguments.
- principles.scales: a new store or place is one entry in `stores.py` and is found with no change here. Items list every source a session reached (a small set), and the markdown section is capped at `top` rows.
- principles.a-setting: no new setting. What counts is derived, and `[efficiency] disabled` and `ignore` already turn the detector off or leave paths out.
- principles.one-owner: the state folder and its entry names belong to `stores.py` (`state_dir`, `entry_name`, `path`); the engine's log folder, ports and Compose project belong to `engine.py` (`log_dir`, `shared()`, `PROJECT`); the run layout belongs to `runner.run_place`, and `own_run` and `reached` ask `runner.run_of`, its inverse (which asks `outputs.run_of` and `agentsession.run_of` for their folders and checks the rest by building the place with `run_place`); the checkouts folder is `stores.place(state, "worktrees")`, kept on `SystemData`.
- principles.one-pattern: no page. The Desk shows the flow's state through its existing flow and schedule parts.
- principles.decision-first: the patterns file the agent reads leads each pattern with the time at stake, the typical fix and its projects, and the scan's section leads with the count of reads per project.
- principles.no-magic-values: there is no threshold. Each direct read is itself the signal, so `direct-read` is counted and never dropped by `min_usd`. The ports and names are read from the engine's settings and constants.
- principles.code-over-agent: code finds, names, groups and files (the scan, `patterns`, `file-tasks`). The agent step only judges which read the engine lacks and writes its task, as the flow already does.

## Constraints & Verification

- Privacy: `Call.reaches` holds only a name from `SystemData.reached`: a declared store or place name or one of the four
  constants. It never holds a path or a word of the command, nor an undeclared entry's file name (that is `state folder`).
  The existing privacy test (`SECRET` never in `repr(s)`, JSON or markdown) still passes.
- `SystemData` is a frozen dataclass of plain strings, ints and tuples, so it pickles to the reading processes. It is
  built once per scan in `_read_all` and once in `session_for_show`. `read_session` without `system` keeps today's
  behaviour, with `reaches` empty.
- Do not join onto the state folder outside `stores.py` (`tests/repo/test_stores.py`). `SystemData` only compares
  normalised strings and uses `relative_to`.
- A word's variables are not expanded from the scanner's environment: only `$HOME` and `$FACTORY_ENGINE_STATE`
  (`stores.STATE_VAR`) are replaced, with the values `SystemData` holds. Any other variable (a step's `$FACTORY_OUT`)
  meant the session's value, which the scanner does not know, so the word is not a path.
- A path reached through a symlink to the state folder, a relative path after `cd`, and a Temporal CLI whose address
  comes from its environment are not recognised. This is stated, not worked around (Open Questions).
- Keep `engine` imported inside `system_data` only: `efficiency` loads without reading `engine.toml`.
- No change to the flow JSON, the blocks or the `efficiency` skill: the new detector rides the existing route and its
  fix text is in `FIXES`.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `test_a_command_on_a_declared_store_is_a_direct_read_named_by_the_store` | `tests/test_efficiency.py` | unit | A session runs `sqlite3 <stores.path(stores.state_dir(), "runs")> "select … SECRET"` and then another turn. It yields one `direct-read` with `items == ["runs ×1"]`, the session's project and `seconds > 0`. |
| 2 | `test_the_same_command_on_a_file_not_the_systems_finds_nothing` | `tests/test_efficiency.py` | unit | The same command on a `.db` in the test's own tmp repo yields no `direct-read`. |
| 3 | `test_a_direct_read_keeps_no_argument_text` | `tests/test_efficiency.py` | unit | For test 1's session, `SECRET` and the store's path are absent from `json.dumps(report.as_dict())`, `markdown(report)`, `show_text(s)` and `repr(s)`. |
| 4 | `test_the_sessions_own_run_and_checkouts_are_its_own_work` | `tests/test_efficiency.py` | unit | The cwd is `runner.run_place(state, "p", "x", RUN).worktree`. Reads of `outputs/RUN/…` (Read) and of another run's worktree file find nothing. `outputs/OTHER/…` and the `logs` place find `outputs` and `logs`. With `FACTORY_OUT` set (by `mock.patch.dict`) to another run's outputs folder, `cat $FACTORY_OUT/x` finds nothing. The scan runs with `all_repos=True`. |
| 5 | `test_the_engines_server_containers_and_logs_are_named` | `tests/test_efficiency.py` | unit | `SystemData` built by `system_data()` names `temporal` for `--address localhost:<server_port>`, `engine containers` for `docker logs <PROJECT>-db-1` and for `docker compose -p <PROJECT> ps`, and `engine logs` for a `tail` under `engine.log_dir()`. |
| 6 | `test_cli_scan_shows_direct_reads_by_project` | `tests/test_efficiency.py` | unit | `factory efficiency scan` (markdown) shows the "Direct reads of the system's data" section with the project, the reads and `runs ×1`. |
| 7 | `test_a_direct_read_found_ends_the_first_step_found_with_the_engine_table_fix` | `tests/test_efficiency_patterns.py` | unit | A `direct-read` finding with seconds gives `outcome == "found"`, a kept pattern whose fix names `engine/api.py` READS and whose `projects` is `["shop ×2"]`. `write_patterns` writes the "Projects:" line. The existing `test_nothing_found_ends_the_run_without_an_agent` covers `nothing`, and `TheFlow` covers the route to `file-tasks`. |
| 8 | `test_entry_name_names_stores_places_and_nothing_else` | `tests/repo/test_stores.py` | unit | `runs.v<N>.db`, an older version's `-wal`, `tasks.db-shm` and `logs` map to `runs`, `runs`, `tasks.db` and `logs`; `runsx.db` and `attachments` map to `""`. The existing `undeclared` test still passes. |

Existing fixtures to reuse: `Transcript`, `Base` (`save`, `scan`, `found`) and `git_repo` in `tests/test_efficiency.py`;
`found()` and `report()` in `tests/test_efficiency_patterns.py`; the isolated state folder from `tests/isolation.py`
(`stores.state_dir()`, `FACTORY_ENGINE_HOME` and `FACTORY_ENGINE_CONFIG` all point into it). Tests 1 to 4 and 6 call
a turn after the direct read, so it has a measured time. `test_every_detector_has_its_typical_fix` holds `FIXES` to
`DETECTORS` unchanged.

## Implementation Checklist

- [x] 1. Add `entry_name` to `plugins/factory/sfactory/stores.py` and make `undeclared` use it.
- [x] 2. Add `log_dir()` to `plugins/factory/sfactory/engine.py` and build `worker_log` and `retired_logs` on it.
- [x] 3. Add `import os`, the `direct-read` entry in `DETECTORS` and `COUNTED`, `Call.reaches`, the constants, `_within`, `SystemData` and `system_data` to `plugins/factory/sfactory/efficiency.py`.
- [x] 4. Change `_call`, `read_session` and `_read_all` in `plugins/factory/sfactory/efficiency.py` to record `reaches`.
- [x] 5. Add `Scout.direct` and call it from `Scout.session` in `plugins/factory/sfactory/efficiency.py`.
- [x] 6. Add the `direct-read` fix to `FIXES`, `projects` to `patterns`, the "Projects" line to `write_patterns`, the section to `markdown`, and `reaches` to `timeline`, `show_text` and `session_for_show` in `plugins/factory/sfactory/efficiency.py`.
- [x] 7. Add the `direct-read` row and its paragraph to `docs/tasks/F-32-efficiency-scout.md`.
- [x] 8. Write tests 1 to 6 in `tests/test_efficiency.py`, test 7 in `tests/test_efficiency_patterns.py` and test 8 in `tests/repo/test_stores.py`.
- [x] 9. Run `pants test tests/test_efficiency.py tests/test_efficiency_patterns.py tests/repo/test_stores.py` and fix what they report.

## Acceptance Criteria

- [x] `efficiency.DETECTORS` holds `direct-read`, and a session whose Bash or Read call reaches a file of a store declared in `stores.STORES` yields a `direct-read` finding whose items name that store with its count (test 1).
- [x] The same command on a file outside the system's data yields no `direct-read` (test 2).
- [x] No `direct-read` output (report JSON, markdown, `show_text`, the `Session` in memory) carries a command's argument text or the path reached (test 3).
- [x] What counts is derived from `stores.py` and `engine.py` (`state_dir`, `entry_name`, `path`, `log_dir`, `shared()`, `PROJECT`); `efficiency.py` holds no list of command names for it (reading `SystemData`).
- [x] The session's own run and the runs' checkouts are not counted; another run's outputs, the logs place, the engine's logs, its Temporal ports and its containers are (tests 4, 5).
- [x] With a `direct-read` found, `efficiency.patterns` ends `found` with the engine-table fix and the projects behind it, so the flow goes on to the agent and `file-tasks`; with none, it ends `nothing` (test 7, existing `TheFlow` and `nothing` tests).
- [x] `factory efficiency scan` shows the "Direct reads of the system's data" section per project (test 6).
- [x] `stores.entry_name` names every store version, companion and place, and `undeclared` is built on it (test 8).

## Open Questions

- [ ] Turning the flow on for Solo. It is a live configuration action on the `factory/config` branch, not a change this
  pull request can make. Recommended: once this lands, the principal attaches it through the factory:
  `factory engine act --project solo --action flow.attach --input flow_id=efficiency`, or the Desk's Flows page. They
  then run it once by hand (`factory engine flow run --repo solo --process efficiency`) and resume its schedule
  (`factory engine resume --repo solo --flow efficiency`). Reasons: code never names a project; a new flow's schedule
  is created paused until its first run by hand (`engine/engine/schedules.py` `NEW_FLOW_NOTE`); and its state (on,
  last run, next run) then shows in the `projects` and `flow` reads, the Desk and the CLI with no code.
- [ ] Processes (`ps`, `pgrep`, `lsof`) are not matched. Recommended: leave them out. A process has no declared name
  to derive from, and matching command names is the hand-kept list the ask forbids; revisit if the weekly findings
  show the gap.
- [ ] A Temporal CLI whose address comes from its environment or a profile (no port in the command), a relative path
  after `cd`, and a symlinked path are not recognised. Recommended: accept, because recognising them needs either the
  command names or the session's environment, neither of which the transcript keeps safely.
- [ ] "or, for a project, to its own list". No project-level list of reads exists, and every source found is the
  factory's own. Recommended: the fix names only the engine's table (`engine/api.py` READS).
- [ ] A shell command that writes the system's data is counted too, since a name cannot tell a read from a write.
  Recommended: accept, because the fix is the same (a command of the engine's: a read or an action).
- [ ] One pattern per department holds every source it reached. Recommended: the agent may file one task per missing
  read (the skill already lets it write several tasks), so no split in code.
- [x] Split: no. It is seven files, one cohesive detector.
- [ ] The review held that `own_run` and `reached` copied the run layout (`parts[3]`, `CHECKOUTS = "worktrees"`, "any
  part starting with the run id"). The fix asks the layout's owners instead, and so touches three files the Files table
  does not list: `runner.py` gains `run_of(state, path)`, the inverse of `run_place`, checked by building the place
  again; `outputs.py` and `agentsession.py` each gain the `run_of` of their own folder. `SystemData` keeps the checkouts
  folder as a path from `stores.place(state, "worktrees")`, and `~` is read with the scan's `home`, as `$HOME` is.
  Recommended: accept. The Technical Design and principles.one-owner now say "asked of `runner.run_of`".
