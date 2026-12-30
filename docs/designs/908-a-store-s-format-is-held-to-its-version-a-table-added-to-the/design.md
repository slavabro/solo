# #908: A store's format is held to its version: a table added to the lane's store without a new version stopped every landing on every project for three hours

**Design:** approved

## Description

Task 891 added the table `refused_drops` to the lane's store (`plugins/factory/sfactory/merge/queue.py` `SCHEMA`) and
kept version 1. A store's tables are made only when its file is made (`stores.open_db`), so every machine that already
had `lane.v1.db` failed every landing pass at its first read (`no such table: refused_drops`), and CI stayed green
because every test makes a fresh store. **Root cause:** `stores.py` says a change to a store's format is a new version,
and nothing holds a change to that rule. This fix moves what 891 keeps out of the lane's store (into the CI port's own
memory, `ci/<project>.json`), adds one guard that holds every SQLite store in `stores.STORES` to its version's recorded
format, adds a contract case that today's code reads a file an earlier build made, and makes support raise a case when
the lane cannot be read, which the support sweep failed to do here.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/stores.py` | Modify | `Store` gains `schema` and `indexes`: the names of the constants in its owner that hold its tables and its access aids. Each SQLite store names them; the docstring says what holds a format to its version |
| 2 | `tests/store_formats.json` | Create | The recorded format (tables, columns, unique rules) of each SQLite store's current version, as `stores.open_db` makes it |
| 3 | `tests/test_store_formats.py` | Create | The guard: a store whose format differs from its version's record fails, naming the store and "a new version, or put it back". The contract case: a file made from the record opens and is read by today's code |
| 4 | `plugins/factory/sfactory/merge/queue.py` | Modify | Remove the `refused_drops` table from `SCHEMA`, and remove `refuse_drop` and `refused_drops`: the lane's store is version 1 again |
| 5 | `plugins/factory/sfactory/ci/control.py` | Modify | `refuse_drop` and `refused_drops` keep the names the CI system refused to drop in the CI port's memory (`ci/<project>.json`, key `refused_drops`) |
| 6 | `plugins/factory/sfactory/merge/lane.py` | Modify | The pass (`sweep`, `kept`) and the look (`pending`) read and write refused names through `ci/control.py` |
| 7 | `plugins/factory/sfactory/merge/cli.py` | Modify | `factory pr queued` reads refused names from `ci/control.py` |
| 8 | `engine/engine/ops.py` | Modify | The API's landing read takes `refused_drops` from `ci/control.py` |
| 9 | `plugins/factory/sfactory/ci/fulltests.py` | Modify | The full-tests read (`Tests`) carries the refused names with their sentence; `summary` (the API's Tests read, `factory ci status --json`) and `text` (`factory ci status`) show them |
| 10 | `engine/engine/desk/ci_pages.py` | Modify | The CI page's Tests part shows each refused name as the same "Not dropped" notice the lane part shows |
| 11 | `engine/engine/desk/samples.py` | Modify | The sample full tests carry one refused name, so `/sample/ci` shows the notice |
| 12 | `engine/engine/support/service.py` | Modify | A standing read (the lane, the limits) that cannot be read (`OpError` or `sqlite3.Error`) raises its own case in the Inbox. The sweep goes on, and the case clears once the read works |
| 13 | `tests/test_lane.py` | Modify | The refused-drop case records, shows, retries and lets go of a name from its new home |
| 14 | `tests/test_ci_fulltests.py` | Modify | The summary's keys include `refused`, and `summary` and `text` show a refused name with its sentence |
| 15 | `engine/tests/test_api.py` | Modify | The landing read's refused name is kept through `ci.refuse_drop` |
| 16 | `engine/tests/test_ci_desk.py` | Modify | The Tests part shows "Not dropped" with the sentence and since when |
| 17 | `engine/tests/test_support.py` | Modify | A lane that cannot be read is one case, reported once and cleared when the lane is read again |
| 18 | `docs/factory-ci.md` | Modify | The paragraph on refused drops says the record is kept in the CI port's memory and shown by the Tests read and `factory ci status` too |

## Technical Design

### Where the refused names live

The CI port owns the names it starts the full tests under (`Provider.start`, `forget`, `names_left`). It already keeps
a memory per project in the state folder, `ci/<project>.json` (`ci/control.py` `read_memory`, `update_memory` under its
lock, the `ci` place in `stores.PLACES`). The run attempts of 891 are already kept there under `attempts`. The memory
is a JSON object, and every reader uses `.get`, so a new key changes no format and needs no version. The refused names
move there under the key `refused_drops`:

```json
{"refused_drops": {"pr-42": {"reason": "GitHub refused to delete the branch lane/pr-42: ...", "since": "2026-12-30T04:12:00+00:00"}}}
```

The lane's file goes back to version 1's tables (`entries`, `holds`), which every installed `lane.v1.db` already holds.
A version 2 of the lane would start empty (`stores.py`: nothing is moved across) and drop the changes that wait and the
word owed to runs. That is why the names move to the CI port's memory and the lane gets no version 2.

| Decision | Choice | Rationale |
|---|---|---|
| Home of the refused names | The CI port's memory (`ci/control.py`) | The names are the CI port's; the memory is a JSON place whose readers tolerate a new key; 891 already keeps `attempts` there. A lane v2 would drop the waiting changes |
| What the guard compares | The format `open_db` makes from the owner's constant: each table's columns (name, type, NOT NULL, default, key position) and its unique rules | Read from SQLite, never the SCHEMA's text, so a comment or spacing is no change. An index that only speeds a read is not format (`stores.py`), so it is left out |
| How the guard finds each store's format | `Store.schema` and `Store.indexes` name the constants in `Store.owner`; the guard reads them from source with `ast.literal_eval` | The guard is found from `STORES`, so a store added later is held by construction. It reads the source and does not import it: the engine's owner (`engine/tokens.py`) needs dependencies the plain test job does not install |
| Where the record lives | `tests/store_formats.json`, by store and version | Test data only; `SCHEMA` stays the one owner of today's format, and the guard is the check between it and the record |
| How the record is written | When a version has no record, the guard's message prints the entry; the build pastes it | No command or machinery; the record of an existing version is never edited (review sees it) |
| Earlier build's file | Tables and columns with their key from the record, then `open_db` with today's indexes, then `SELECT` of every column today's `SCHEMA` declares | Every read of a store reads only what its `SCHEMA` declares, so this generic read stands for "each store's reads". It also proves an index made in place works on an earlier file |
| Stores the guard covers | Every `Store` with suffix `.db` and an owner (runs, run-ids, api, lane, line, support) | `trigger-reads` is retired with no owner. `production-events` and `agent-proof` are JSON, not tables (Open Questions) |
| An unreadable lane | `support/service.py` `sweep` turns `OpError` or `sqlite3.Error` from a standing read into that read's case (`_standing`, key `landing` or `limits`) | Today a `sqlite3.Error` escapes the sweep, which ends support's look at the project; here that was three hours with no case. The existing case path reaches the Inbox, the tracker and the desktop notice |
| Faces of a refused name | Unchanged ones (Desk lane part, `factory pr queued`, the API's landing read) plus the full-tests read (`factory ci status`, the API's Tests read, the CI page's Tests part) | The ask names `factory ci status` and the Tests read. Rule 12: every face that shows the full tests shows it too, in one sentence (`lane.refused_words`) |

### What showed the three hours, and what did not (point 4)

- **Showed:** the landing flow's runs on the Desk's runs list and `factory engine` runs. Each pass failed at its first
  step, with the traceback as the step's cause.
- **Did not:** support. Its sweep reads the lane (`_landing` → `ops.landing` → `refused_drops`), and the
  `sqlite3.OperationalError` passed the `except ops.OpError`. So the sweep raised for each project and no case opened.
  Everything after it in the sweep (the rules' look at every case, the runs they start) did not run either. The health
  line (`engine/health.py` `vitals`) speaks of Temporal, the build, the worker and stuck runs: a run that fails is no
  stuck run, so the line said "Engine running". No Inbox entry and no notice.
- **Fixed here:** the standing reads' failure becomes a case (Code Examples, `sweep`). The broader class is a
  scheduled flow whose every run fails reaching nobody. That is larger than this fix: Open Questions records it as a
  follow-up to file.

### Code Examples

```python
# plugins/factory/sfactory/stores.py — the Store dataclass, whole, and STORES, whole
@dataclass(frozen=True)
class Store:
    name: str
    version: int
    suffix: str = ""  # ".db": a SQLite database; "": a folder
    owner: str = ""  # the code that reads and writes it
    env: str = ""  # an environment variable that names another file for it (tests, a second log)
    children: str = ""  # a place (PLACES) with one entry per row of `ids` (the run log's outputs/<run>)
    ids: str = ""  # the SQL that lists the ids its children are named by
    # a SQLite store's: the string constants in `owner` that hold its tables, its format (`open_db`'s `schema`), and its
    # access aids (`open_db`'s `indexes`); tests/test_store_formats.py holds the format to the version's record
    schema: str = ""
    indexes: str = ""

    @property
    def file(self) -> str:
        return f"{self.name}.v{self.version}{self.suffix}"


STORES = (
    # a change to runlog.SCHEMA is a new version
    Store("runs", 5, ".db", "sfactory/runlog.py", "FACTORY_RUNS_DB", "outputs", "SELECT id FROM runs",
          schema="SCHEMA", indexes="INDEXES"),
    # the last run number each flow took in each second on this machine, which every run log's version numbers on
    # from: its form never changes (a new version would number from 0 again)
    Store("run-ids", 1, ".db", "sfactory/runlog.py", schema="NUMBERS"),
    # retired: a flow's reads at its trigger are Temporal's (engine/attributes.py READ). No code makes version 2, so an
    # upgrade deletes version 1 as any older version
    Store("trigger-reads", 2, ".db"),
    Store("api", 1, ".db", "engine/tokens.py", schema="SCHEMA"),
    # what was seen, by project: one JSON file each; 2: the newest succeeded rollout too
    Store("production-events", 2, "", "engine/watch.py"),
    Store("agent-proof", 1, ".json", "sfactory/agentprobe.py"),  # what the agent probe last proved, by project
    # the landing lane's order and outcomes
    Store("lane", 1, ".db", "sfactory/merge/queue.py", "FACTORY_LANE_DB", schema="SCHEMA", indexes="INDEXES"),
    Store("line", 1, ".db", "sfactory/limits.py", schema="SCHEMA"),  # the crossings a person ended the stop for
    Store("support", 1, ".db", "runtime/factory_runtime/support/bindings/sqlite/store.py", "FACTORY_SUPPORT_DB",
          schema="SCHEMA", indexes="INDEXES"),
)
```

In the module docstring of `stores.py`, the paragraph that starts "A store's format (its tables) is never migrated"
gains this sentence at its end: "What holds a change to that rule: each SQLite store names the constant of its owner
that holds its tables (`schema`), and tests/test_store_formats.py compares the format `open_db` makes from it with what
its version recorded (tests/store_formats.json), so a table, a column or a rule added without a new version fails CI."

```python
# plugins/factory/sfactory/merge/queue.py — SCHEMA, whole; `refuse_drop` and `refused_drops` are deleted
SCHEMA = """
CREATE TABLE IF NOT EXISTS entries(project TEXT, pr INTEGER, title TEXT DEFAULT '', head TEXT, queued TEXT,
    priority INTEGER DEFAULT 0, by TEXT DEFAULT '', state TEXT, reason TEXT DEFAULT '', outcome TEXT DEFAULT '', log TEXT DEFAULT '',
    candidate TEXT DEFAULT '', base TEXT DEFAULT '', reruns INTEGER DEFAULT 0, landed TEXT DEFAULT '',
    landed_at TEXT DEFAULT '', revert_of INTEGER DEFAULT 0, rollout TEXT DEFAULT '', rollout_state TEXT DEFAULT '',
    updated TEXT, PRIMARY KEY(project, pr));
CREATE TABLE IF NOT EXISTS holds(project TEXT PRIMARY KEY, reason TEXT, since TEXT);
"""
```

```python
# plugins/factory/sfactory/ci/control.py — after `moves` (the memory section)
REFUSED = "refused_drops"  # the memory's key for what the CI system refused for good to drop, by the name started under


def refuse_drop(name: str, left: str, reason: str, now: float | None = None) -> None:
    """Keep that the CI system refused for good to drop what a full tests' start left under `left` (`reason`, its
    words), or that it no longer does (""): kept in the CI port's memory, since the names are its, where a new key
    changes no store's format. A refusal kept again keeps its first `since`; letting go of a name not kept writes
    nothing."""
    if not reason and left not in refused_drops(name):
        return
    at = _now_iso(time.time() if now is None else now)

    def change(m: dict) -> dict:
        kept = _refused(m)
        if reason:
            kept[left] = (reason, kept.get(left, ("", at))[1])
        else:
            kept.pop(left, None)
        return {**m, REFUSED: {n: {"reason": r, "since": s} for n, (r, s) in sorted(kept.items())}}
    update_memory(name, change)


def refused_drops(name: str) -> dict[str, tuple[str, str]]:
    """The names whose drop the CI system refused for good, by name: name → (its words, since when)."""
    return _refused(read_memory(name))


def _refused(memory: dict) -> dict[str, tuple[str, str]]:
    """What the memory keeps under REFUSED; an entry that cannot be read is left out (the next refusal keeps it
    again)."""
    kept = memory.get(REFUSED)
    if not isinstance(kept, dict):
        return {}
    return {n: (str(v["reason"]), str(v.get("since", ""))) for n, v in sorted(kept.items())
            if isinstance(v, dict) and v.get("reason")}
```

```python
# plugins/factory/sfactory/merge/lane.py — the import, beside `from ..ci.providers import ...`
from ..ci import control as ci_control
```

```python
# plugins/factory/sfactory/merge/lane.py — in the lane's pass class, `sweep` and `kept`, whole
    def sweep(self) -> None:
        """Drop what the CI port's starts left under the names of pull requests that are no longer open (`sweep`):
        whatever ended them. What cannot be read or dropped is said, never raised: the next pass sweeps again. A
        refusal kept for a name no start left anything under any more (dropped by hand) is let go."""
        if self.names_left is None or self.forget is None:
            return
        seen: list[str] | None = None

        def left() -> list[str]:
            nonlocal seen
            seen = list(self.names_left())  # type: ignore[misc]
            return seen
        sweep(left, self.forget, self.is_open, self.say, self.kept)
        for name in set(ci_control.refused_drops(self.project)) - set(seen) if seen is not None else ():
            ci_control.refuse_drop(self.project, name, "")

    def kept(self, name: str, refused: str) -> None:
        """Keep that the CI system refused for good to drop `name` (its words), or that it dropped it (""): in the CI
        port's memory (ci/control.py `refuse_drop`)."""
        ci_control.refuse_drop(self.project, name, refused)
```

In `lane.py` `pending`, the line `refused = queue.refused_drops(project)  # refused for good: ...` becomes
`refused = ci_control.refused_drops(project)  # refused for good: kept, and no work until a pass drops it`. The
docstrings of `pending` and `refused_words` name `ci_control.refused_drops` where they named `queue.refused_drops`.

```python
# plugins/factory/sfactory/merge/cli.py — the import, beside `from ..ci.providers import ProviderError`
from ..ci import control as ci_control
```

In `merge/cli.py` `lane_command`, the line `refused = lane_queue.refused_drops(cfg.project)` becomes
`refused = ci_control.refused_drops(cfg.project)`. In `engine/engine/ops.py` `landing`, the line
`for n, (r, at) in lane_queue.refused_drops(project_id).items()]}` becomes
`for n, (r, at) in factory_ci.refused_drops(project_id).items()]}` (`factory_ci` is already imported:
`from engine.factory import ci as factory_ci`). The docstring's "(`refused_drops`: what the full tests' starts left...")
adds "kept in the CI port's memory, ci/control.py".

```python
# plugins/factory/sfactory/ci/fulltests.py — the import, beside `from ..merge.forge import Forge, ForgeError`
from ..merge.lane import refused_words
```

```python
# plugins/factory/sfactory/ci/fulltests.py — `Refused` (new, before `Tests`) and `Tests`, whole
@dataclass(frozen=True)
class Refused:
    """A name whose drop the CI system refused for good (ci/control.py `refused_drops`): its words, since when, and
    the sentence every face shows (merge/lane.py `refused_words`)."""
    name: str
    reason: str
    since: str
    words: str


@dataclass(frozen=True)
class Tests:
    """A project's full tests, one read for every face."""
    project: str
    default_branch: str
    unit: FullTests
    places: tuple[Place, ...]
    week: measure.Week
    settings: tuple[Shown, ...]
    error: str = ""  # the project's flows could not be read: `places` is empty for that reason, not for none
    refused: tuple[Refused, ...] = ()  # what the full tests' starts left, which the CI system will not drop
```

```python
# plugins/factory/sfactory/ci/fulltests.py — `read`, whole
def read(root: Path, provider: Provider | None = None, now: float | None = None, forge: Forge | None = None) -> Tests:
    """The project's full tests now. A part that cannot be read says why in its own place; the rest is read."""
    now = time.time() if now is None else now
    proj = control.project(root)  # a project whose settings cannot be read raises ConfigError, as every read says it
    cfg = config_mod.load(proj.root)
    provider = provider or for_project(proj.root, proj.settings)
    window = now - install.shared().retention_days * fmt.DAY
    try:
        files = provider.ci_files(config_mod.revision(proj.root, proj.default_branch).code)
    except ProviderError as e:
        files, unit = {}, FullTests(provider.name, None, (), (), proj.settings.gate, str(e))
    else:
        unit = of(provider, files, proj.settings.gate, window, forge or forge_of(proj.root), proj.default_branch)
    try:
        found, error = places(sdlc.load(cfg)), ""
    except (config_mod.ConfigError, sdlc.SdlcError, OSError) as e:
        found, error = (), str(e)
    week = measure.week(proj.name, proj.default_branch, provider, {n for n, _ in unit.workflows},
                        cfg.landing.candidates, now)
    refused = tuple(Refused(n, r, at, refused_words(n, r)) for n, (r, at) in control.refused_drops(proj.name).items())
    return Tests(proj.name, proj.default_branch, unit, found, week, shown(cfg), error, refused)
```

```python
# plugins/factory/sfactory/ci/fulltests.py — `summary`, whole
def summary(t: Tests) -> dict[str, Any]:
    """The read as data (the API's `tests`, `factory ci status --json`): every figure a number or null, never 0 for
    one not read."""
    return {"project": t.project, "default_branch": t.default_branch, "lede": measure.lede(t.week),
            "unit": {"sentence": t.unit.sentence(), "provider": t.unit.provider, "configured": t.unit.configured,
                     "workflows": [{"name": n, "file": f} for n, f in t.unit.workflows], "checks": list(t.unit.checks),
                     "gate": t.unit.gate, "outside": list(t.unit.outside), "rule": t.unit.rule,
                     "error": t.unit.error},
            "places": [vars(p) for p in t.places], "places_error": t.error,
            "week": measure.summary(t.week, t.default_branch),
            "settings": [{"name": s.setting.name, "label": label(s.setting), "value": s.value,
                          "value_words": s.value_words(), "choices": [{"value": v, "words": w}
                                                                      for v, w in s.setting.choices],
                          "home": s.home, "does": s.setting.does, "fixed": s.setting.fixed, "change": s.action}
                         for s in t.settings],
            "refused": [vars(r) for r in t.refused]}
```

```python
# plugins/factory/sfactory/ci/fulltests.py — `text`, whole
def text(t: Tests, zone: tzinfo | None = None) -> str:
    """The read as `factory ci status` prints it, the decision first: the week's headline (`measure.lede`), then what
    the full tests are (and what their starts left that the CI system will not drop), where they run, the week's
    figures and re-runs, and the settings; moments in `zone` (None: this machine's)."""
    out = [measure.lede(t.week), t.unit.sentence()]
    out += [f"    NOT DROPPED {r.name} since {fmt.instant(r.since, zone)}: {r.words}" for r in t.refused]
    out.append("Where they run:")
    out += [f"    {p.flow_name} · {p.step_name}" + (f" (before {p.before_name or p.before})" if p.before else "")
            + (f": always, because {p.always}" if p.always else ": placed in the flow") for p in t.places]
    if t.error:
        out.append(f"    the flows could not be read: {t.error}")
    elif not any(p.always for p in t.places):
        out.append("    no flow lands changes here: the full tests run only where a flow places them")
    out.append(f"This week ({measure.window_words(t.week, zone)}):")
    out += [f"    {x.what}: {x.words}  [{x.source}]" for x in measure.lines(t.week, t.default_branch)]
    out += [f"    {line}" for line in measure.place_lines(t.week, t.default_branch)]
    out += [f"    {line}" for line in measure.rerun_lines(t.week)]
    out.append("Settings:")
    out += [f"    {label(s.setting)}" + (f" ([{s.setting.name.replace('.', '] ', 1)})" if s.setting.name else "")
            + f": {s.value_words()}; {s.home}" + (f"; change with `factory engine do {s.action}`." if s.action else ".")
            + f" {s.setting.does}" + (f" Fixed: {s.setting.fixed}" if s.setting.fixed else "") for s in t.settings]
    return "\n".join(out)
```

In `engine/engine/desk/ci_pages.py` `tests_part`, the line `body += f"<h3>The full tests</h3>{unit}"` is preceded by
the same notice the lane part draws (`line_pages.lane_part`, `alert("paused", "Not dropped", ...)`):

```python
# engine/engine/desk/ci_pages.py — in tests_part, just before `body += f"<h3>The full tests</h3>{unit}"`
    unit += "".join(alert("paused", "Not dropped", f"{e(x.words)} <span class=\"note\">Since "
                                                   f"{e(ui_fmt.instant(x.since, zone))}.</span>")
                    for x in t.refused)
```

```python
# engine/engine/desk/samples.py — ci_tests, its last three lines
    cfg = factory_config.Config(project=PROJECT, root=Path("/sample"))
    cfg.ci = _CI
    refused = "GitHub refused to delete the branch lane/pr-64: ! [remote rejected] lane/pr-64 (protected)"
    return ci_fulltests.Tests(PROJECT, "main", unit, places, week, ci_fulltests.shown(cfg), "",
                              (ci_fulltests.Refused("pr-64", refused, _at(-200),
                                                    merge_lane.refused_words("pr-64", refused)),))
```

```python
# engine/engine/support/service.py — `import sqlite3` with the standard imports; in `sweep`, the standing reads' loop
    for owner, read, key, tag in (("the limits", _limits, factory_limits.CASE_KEY, "limits"),
                                  ("the lane", _landing, lane_queue.CASE_KEY, "lane")):
        try:
            cases = await asyncio.to_thread(read, settings, cfg.project, support.log, now)
        except (ops.OpError, sqlite3.Error) as e:  # it can't be read: its own case says so in the Inbox (cleared by
            said.append(f"{owner} could not be read: {e}")  # its read once it reads again), and the sweep goes on
            cases = await asyncio.to_thread(_standing, cfg.project, support.log, now,
                                            {key: f"{owner.capitalize()} could not be read: {e}"},
                                            lambda key: False, tag)
        for case in cases:
            await flow_acts.emit(client, settings, case.model_copy(update={"repo": str(repo)}))
```

```python
# tests/test_store_formats.py — new
"""A store's format is held to its version (sfactory/stores.py: a change to a store's tables is a new version). Each
SQLite store's current version has its format recorded in tests/store_formats.json, read from a store `stores.open_db`
makes, never from its SCHEMA's text, so a comment or spacing is no change. The guard fails when a store's format is not
what its version recorded; the contract case opens a file an earlier build made (the recorded format) with today's code
and reads every table and column today's code declares. Both are found from `stores.STORES`."""

from __future__ import annotations

import ast
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import stores  # noqa: E402
from test_stores import owner_file  # noqa: E402

RECORD = Path(__file__).resolve().parent / "store_formats.json"
ADDED_BY_891 = ("CREATE TABLE IF NOT EXISTS refused_drops(project TEXT, name TEXT, reason TEXT, since TEXT, "
                "PRIMARY KEY(project, name));")


def sqlite_stores() -> list[stores.Store]:
    """Every store whose format is SQLite tables that code makes: a `.db` file with an owner."""
    return [s for s in stores.STORES if s.suffix == ".db" and s.owner]


def literal(store: stores.Store, constant: str) -> str:
    """The string constant `constant` of the store's owner, read from its source: an owner may need what this job does
    not install (the engine's)."""
    for node in ast.parse(owner_file(store.owner).read_text()).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == constant for t in node.targets):
            value = ast.literal_eval(node.value)
            if isinstance(value, str):
                return value
    raise AssertionError(f"{store.name}: {store.owner} has no string literal {constant} (sfactory/stores.py names it "
                         "as the store's schema or indexes; the guard reads it without importing its owner)")


def format_of(con: sqlite3.Connection) -> dict:
    """A database's format as the record keeps it: each table's columns in their order (name, type, NOT NULL,
    default, place in the primary key) and its unique rules (their columns, and whether partial), sorted; SQLite's own
    tables and the indexes that only speed a read are left out (stores.py: no format)."""
    out = {}
    for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                                "ORDER BY name"):
        columns = [list(row[1:]) for row in con.execute(f"PRAGMA table_info('{table}')")]
        unique = sorted([[row[2] for row in con.execute(f"PRAGMA index_info('{index[1]}')")], index[4]]
                        for index in con.execute(f"PRAGMA index_list('{table}')") if index[2])
        out[table] = {"columns": columns, "unique": unique}
    return out


def made(store: stores.Store, folder: Path, schema: str | None = None) -> dict:
    """The format `stores.open_db` makes today for the store, from its owner's constants (or `schema`)."""
    indexes = literal(store, store.indexes) if store.indexes else ""
    with closing(stores.open_db(folder / store.file, schema or literal(store, store.schema), indexes,
                                record=False)) as con:
        return format_of(con)


def recorded() -> dict:
    return json.loads(RECORD.read_text())


def changes(was: dict, now: dict) -> str:
    """What differs between two formats, by table, in words."""
    said = [f"table {t} added" for t in sorted(set(now) - set(was))]
    said += [f"table {t} removed" for t in sorted(set(was) - set(now))]
    said += [f"table {t} changed" for t in sorted(set(was) & set(now)) if was[t] != now[t]]
    return "; ".join(said)


def problem(store: stores.Store, now: dict, record: dict) -> str:
    """Why the store's format `now` is not held to its version, in words; "" when it is what the version recorded."""
    was = record.get(store.name, {}).get(str(store.version))
    if was is None:
        return (f"{store.name} v{store.version}: no format recorded for this version; add it to "
                f"tests/store_formats.json under {store.name!r}: "
                f"{json.dumps({str(store.version): now}, sort_keys=True)}")
    if now != was:
        return (f"{store.name} v{store.version}: its format is not what version {store.version} recorded "
                f"({changes(was, now)}). A store's format is never migrated, and every installed file keeps the "
                "recorded one: make it a new version (sfactory/stores.py STORES) and record that, or put it back.")
    return ""


def create(fmt: dict) -> str:
    """The statements that make a file of the recorded format `fmt`, as an earlier build made it: every table and
    column with its primary key (a unique rule that is not the key is left out: no read depends on it)."""
    out = []
    for table, t in fmt.items():
        cols = [f"{quoted(n)} {kind}" + (" NOT NULL" if notnull else "") + (f" DEFAULT {default}" if default is not None
                                                                          else "")
                for n, kind, notnull, default, _ in t["columns"]]
        key = [quoted(c[0]) for c in sorted((c for c in t["columns"] if c[4]), key=lambda c: c[4])]
        if key:
            cols.append("PRIMARY KEY(" + ", ".join(key) + ")")
        out.append(f"CREATE TABLE {quoted(table)}(" + ", ".join(cols) + ");")
    return "\n".join(out)


def quoted(name: str) -> str:
    """A table's or a column's name as SQL quotes it."""
    return '"' + name.replace('"', '""') + '"'


class FormatGuardTest(unittest.TestCase):
    """Every SQLite store of STORES is held to the format its version recorded: a table, a column or a rule added
    without a new version fails here, before it breaks every installed file at its first read (#908)."""

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_each_sqlite_store_names_the_constant_that_holds_its_format(self):
        self.assertEqual([s.name for s in sqlite_stores() if not s.schema], [],
                         "name the owner's constant that holds the store's tables (Store.schema in sfactory/stores.py)")

    def test_each_stores_format_is_what_its_version_recorded(self):
        record = recorded()
        found = [p for s in sqlite_stores() if (p := problem(s, made(s, self.folder / s.name), record))]
        self.assertEqual(found, [], "\n".join(found))

    def test_a_table_added_without_a_new_version_names_the_store_and_what_to_do(self):
        """The change of #908: the lane's SCHEMA with 891's table, at version 1."""
        lane = stores.BY_NAME["lane"]
        said = problem(lane, made(lane, self.folder, literal(lane, lane.schema) + ADDED_BY_891), recorded())
        for words in ("lane v1", "table refused_drops added", "make it a new version", "or put it back"):
            self.assertIn(words, said)

    def test_spacing_and_comments_are_no_change(self):
        lane = stores.BY_NAME["lane"]
        spaced = "-- the lane\n" + literal(lane, lane.schema).replace(", ", ",\n    ")
        self.assertEqual(problem(lane, made(lane, self.folder, spaced), recorded()), "")


class EarlierFileTest(unittest.TestCase):
    """A store's file made by an earlier build of the current version opens and is read by today's code: its indexes
    are made in place, and every table and column today's SCHEMA declares is there."""

    def test_a_file_of_the_recorded_format_is_read_by_todays_code(self):
        record = recorded()
        for store in sqlite_stores():
            with self.subTest(store.name), tempfile.TemporaryDirectory() as d:
                fmt = record.get(store.name, {}).get(str(store.version))
                self.assertIsNotNone(fmt, f"{store.name} v{store.version}: no recorded format (FormatGuardTest)")
                earlier = Path(d) / store.file
                with closing(sqlite3.connect(earlier)) as con:
                    con.executescript(create(fmt))
                today = made(store, Path(d) / "today")
                indexes = literal(store, store.indexes) if store.indexes else ""
                try:
                    with closing(stores.open_db(earlier, literal(store, store.schema), indexes, record=False)) as con:
                        for table, t in today.items():
                            names = ", ".join(quoted(c[0]) for c in t["columns"])
                            con.execute(f"SELECT {names} FROM {quoted(table)} LIMIT 0")
                except sqlite3.Error as e:
                    self.fail(f"{store.name} v{store.version}: a file an earlier build made cannot be read by today's "
                              f"code ({e}): make it a new version (sfactory/stores.py STORES), or put it back")

    def test_the_lane_of_908_would_have_failed_here(self):
        """A lane.v1.db made before 891, read by code whose SCHEMA has 891's table: the read fails, naming it."""
        lane = stores.BY_NAME["lane"]
        with tempfile.TemporaryDirectory() as d:
            earlier = Path(d) / lane.file
            with closing(sqlite3.connect(earlier)) as con:
                con.executescript(create(recorded()["lane"][str(lane.version)]))
            with closing(stores.open_db(earlier, literal(lane, lane.schema) + ADDED_BY_891, record=False)) as con:
                with self.assertRaisesRegex(sqlite3.OperationalError, "no such table: refused_drops"):
                    con.execute("SELECT name, reason, since FROM refused_drops LIMIT 0")


if __name__ == "__main__":
    unittest.main()
```

`tests/store_formats.json` holds one entry per SQLite store, keyed by its name, then its current version, then each
table's `{"columns": [...], "unique": [...]}`, written as `json.dumps(record, indent=1, sort_keys=True)` plus a newline.
The build makes it by running the guard once with an empty object in the file (`{}`) and pasting each entry its message
prints. The lane's entry is exactly this (version 1 as every installed file has it, without `refused_drops`):

```json
{"lane": {"1": {"entries": {"columns": [["project", "TEXT", 0, null, 1], ["pr", "INTEGER", 0, null, 2], ["title", "TEXT", 0, "''", 0], ["head", "TEXT", 0, null, 0], ["queued", "TEXT", 0, null, 0], ["priority", "INTEGER", 0, "0", 0], ["by", "TEXT", 0, "''", 0], ["state", "TEXT", 0, null, 0], ["reason", "TEXT", 0, "''", 0], ["outcome", "TEXT", 0, "''", 0], ["log", "TEXT", 0, "''", 0], ["candidate", "TEXT", 0, "''", 0], ["base", "TEXT", 0, "''", 0], ["reruns", "INTEGER", 0, "0", 0], ["landed", "TEXT", 0, "''", 0], ["landed_at", "TEXT", 0, "''", 0], ["revert_of", "INTEGER", 0, "0", 0], ["rollout", "TEXT", 0, "''", 0], ["rollout_state", "TEXT", 0, "''", 0], ["updated", "TEXT", 0, null, 0]], "unique": [[["project", "pr"], 0]]}, "holds": {"columns": [["project", "TEXT", 0, null, 1], ["reason", "TEXT", 0, null, 0], ["since", "TEXT", 0, null, 0]], "unique": [[["project"], 0]]}}}}
```

The other stores' entries are what the guard prints at this design's base: runs v5 (`hooks`, `outputs`, `runs`,
`steps`, `trust_lost`), run-ids v1 (`last`), api v1 (`codes`, `done`, `tokens`), line v1 (`ended`), support v1
(`attempts`, `cases`, `cleared`, `signals`). Each of these was compared, read-only, with this machine's installed file
on 30 Dec, and each is the same.

## Principles

- principles.reuse: The refused names move into the CI port's existing per-project memory (`ci/control.py`
  `update_memory`, the `ci` place), the same place 891 used for `attempts`. Weighed against a lane v2, which starts
  empty and drops waiting changes. The guard reuses `stores.open_db`, `STORES` and `test_stores.owner_file`. The unreadable lane
  becomes a case through the existing `_standing` path. The faces reuse `lane.refused_words` and the lane part's
  `alert("paused", "Not dropped")`. Nothing new beside an existing mechanism.
- principles.a-flow: No behaviour a person tunes changes. The landing pass and support's sweep stay what their flows
  and the engine run, and the record changes only inside the lane pass's own step.
- principles.generic: The guard holds every SQLite store found from `STORES`; it names no project. The CI memory and the
  support case are per project for any CI port that implements `forget`/`names_left`.
- principles.root-cause: Root cause: a store's format can change without a new version and nothing catches it,
  because every test makes a fresh store. The guard compares every store's made format with its version's record, so
  the next table, column or unique rule added to any store fails CI. The earlier-file case proves an older file is
  read. The lane's own instance goes away by moving the data off the lane's store.
- principles.simple: One JSON record, one test module, two `Store` fields. Each part traces to a numbered point of the
  ask (1: the move; 2: the guard; 3: the earlier file; 4: the support case). No command writes the record: the guard's
  message prints it.
- principles.prior-art: Schema snapshot tests do the same job elsewhere. Django's `makemigrations --check` fails CI when
  the models differ from the recorded migrations. Room (Android) exports each database version's schema JSON and tests
  that a migration exists between versions. Taken: a recorded format per version, compared with what code makes, read
  from the database and not the text (Room's JSON). Left: migrations themselves, since this factory's rule is a new
  version, never a migration.
- principles.scales: A new store is one `Store` entry with `schema=`. The guard finds it, and its missing record fails
  with the entry to paste. A hundred stores need no new code.
- principles.a-setting: No tunable value is added. The guard and the case are rules, not numbers.
- principles.one-owner: Today's format: each owner's `SCHEMA`. Each version's frozen format: `tests/store_formats.json`,
  checked against `SCHEMA` by the guard. The refused names: the CI port's memory (`ci/control.py`), read by every face.
  The sentence: `lane.refused_words`.
- principles.one-pattern: The CI page's new notice is the design system's callout (`alert` → `ui_detail.callout`,
  status `paused`), the same one the lane part draws. No page-local markup.
- principles.decision-first: The notice sits with what the full tests are, leading with what was left and what ends it
  (`refused_words`). The support case's title names what cannot be read and the error.
- principles.no-magic-values: No wait, poll or threshold is added. The case follows the read's failure (state) and
  clears on the next read that succeeds. The tests use `tempfile` folders and no clock: `refuse_drop` takes `now`.
- principles.code-over-agent: No agent step is added or changed. The record, the guard and the case are code.

## Constraints & Verification

- Names: `Store.schema`, `Store.indexes`, `ci/control.py` `REFUSED`, `refuse_drop(name, left, reason, now=None)`,
  `refused_drops(name)`; `fulltests.Refused`, `Tests.refused`; the test module `tests/test_store_formats.py`, the record
  `tests/store_formats.json`.
- Imports: `merge/lane.py` and `merge/cli.py` import `from ..ci import control as ci_control`; `ci/fulltests.py`
  imports `from ..merge.lane import refused_words` (neither `ci/control.py` nor `merge/lane.py` imports
  `ci/fulltests.py`, so there is no cycle); the engine uses `factory_ci` (already `engine.factory.ci`).
- No `refused_drops` table, no `queue.refuse_drop` and no `queue.refused_drops` remain anywhere, and no shim
  re-exports them.
- An owner's format constant stays a string literal, so the guard reads it without importing its owner. A
  constant that is not a literal fails the guard with that message.
- The record of an existing version is never edited to match a changed `SCHEMA`: a changed format is a new version
  with its own entry, or the change is put back. The guard's message says so.
- What was in this machine's hand-added `refused_drops` table is not carried over. The next landing pass that cannot
  drop a name keeps it again in the CI memory.
- `refuse_drop` writes nothing when letting go of a name it does not keep. A memory entry that cannot be read is left
  out, never raised.
- In the support sweep, `OpError` and `sqlite3.Error` from a standing read become that read's case. Any other error
  still raises: it is a bug in the read, not the state.
- Do not version the lane (no `lane.v2`), do not migrate any store, and do not add a command to write the record.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `FormatGuardTest.test_each_stores_format_is_what_its_version_recorded` | `tests/test_store_formats.py` | unit | Every SQLite store of `STORES` makes the format its version recorded. Seen failing on the lane while `SCHEMA` still has `refused_drops`, passing after |
| 2 | `FormatGuardTest.test_a_table_added_without_a_new_version_names_the_store_and_what_to_do` | `tests/test_store_formats.py` | unit | 891's change gives a message naming `lane v1`, the added table, "make it a new version" and "or put it back" |
| 3 | `FormatGuardTest.test_spacing_and_comments_are_no_change` | `tests/test_store_formats.py` | unit | A reflowed, commented SCHEMA passes |
| 4 | `FormatGuardTest.test_each_sqlite_store_names_the_constant_that_holds_its_format` | `tests/test_store_formats.py` | unit | Every `.db` store with an owner names `schema` |
| 5 | `EarlierFileTest.test_a_file_of_the_recorded_format_is_read_by_todays_code` | `tests/test_store_formats.py` | integration | For each store, a file from the record opens with today's `open_db` (indexes made in place), and every declared column is selected |
| 6 | `EarlierFileTest.test_the_lane_of_908_would_have_failed_here` | `tests/test_store_formats.py` | integration | A pre-891 lane file read by 891's SCHEMA raises `no such table: refused_drops` |
| 7 | the refused-drop case in `LaneDropTests` (the test at `tests/test_lane.py` around line 1020) | `tests/test_lane.py` | integration | Recorded by a pass in `ci_control.refused_drops`, shown by `factory pr queued`, no work for the look, let go once dropped or dropped by hand: every `queue.refused_drops` / `queue.refuse_drop` becomes `ci_control.*` |
| 8 | `ReadTest.test_summary_and_text_carry_every_part` | `tests/test_ci_fulltests.py` | integration | The key set gains `refused`, which is `[]` with none |
| 9 | `ReadTest.test_a_refused_name_is_in_the_summary_and_the_text` (new) | `tests/test_ci_fulltests.py` | integration | After `control.refuse_drop(project, "pr-42", "GitHub refused to delete the branch lane/pr-42: protected", now=NOW)`, `summary(t)["refused"]` holds that name and reason with the sentence of `refused_words`, and `text(t)` has a line starting `    NOT DROPPED pr-42 since ` that holds the sentence |
| 10 | `test_the_landing_read` case at `engine/tests/test_api.py` line 828 | `engine/tests/test_api.py` | integration | `lane_queue.refuse_drop(...)` becomes `factory_ci.refuse_drop(...)` (import `from engine.factory import ci as factory_ci`); the read is unchanged |
| 11 | `test_the_tests_part_shows_what_the_ci_system_would_not_drop` (new) | `engine/tests/test_ci_desk.py` | unit | `samples.ci_tests()` rendered holds "Not dropped", `e(refused_words("pr-64", ...))` and "Since"; with `refused=()` it holds no "Not dropped" |
| 12 | `test_a_lane_that_cannot_be_read_is_its_case_and_clears_once_read` (new) | `engine/tests/test_support.py` | integration | With `ops.landing` raising `sqlite3.OperationalError("no such table: refused_drops")`, a sweep reports one `support.reported` with key `landing:unread` (built so; first design: `landing`) and title "The lane could not be read: no such table: refused_drops". A sweep 5 minutes later reports nothing, and once `ops.landing` returns an empty lane, one `support.cleared` for `landing` |

Fixtures to reuse: `test_stores.owner_file`; `tests/isolation.py` (its own state folder); `LaneCase` and the
`ForgetRefused` setup of the existing refused-drop test in `tests/test_lane.py`; `StateCase`, `ReadTest.provider` and
`NOW` in `tests/test_ci_fulltests.py`; `render_tests` and `samples.ci_tests` in `engine/tests/test_ci_desk.py`; the
`keep`/`sent`/`self.took`/`self.sweep(later)` pattern of
`test_a_held_lane_and_a_change_made_by_hand_put_out_of_it_are_cases` in `engine/tests/test_support.py`.

## Looks

```toml
[[look]]
id = "ci-tests-refused"
page = "/sample/ci"
wait = "#tests"
```

## Implementation Checklist

1. Add `schema` and `indexes` to `Store` in `plugins/factory/sfactory/stores.py`, name them on each SQLite store, and add the docstring sentence.
2. Create `tests/test_store_formats.py` as written, and create `tests/store_formats.json` as `{}`.
3. Run `python3 -m unittest tests.test_store_formats` and paste each entry the guard prints into `tests/store_formats.json`. For the lane, paste the entry this design gives (without `refused_drops`), not the one printed. See the guard fail on `lane v1: ... table refused_drops added`.
4. Remove the `refused_drops` table, `refuse_drop` and `refused_drops` from `plugins/factory/sfactory/merge/queue.py`; see the guard pass.
5. Add `REFUSED`, `refuse_drop`, `refused_drops` and `_refused` to `plugins/factory/sfactory/ci/control.py`.
6. Point `sweep`, `kept`, `pending` and the docstrings in `plugins/factory/sfactory/merge/lane.py` at `ci_control`.
7. Point `lane_command` in `plugins/factory/sfactory/merge/cli.py` at `ci_control.refused_drops`.
8. Point `landing` in `engine/engine/ops.py` at `factory_ci.refused_drops`.
9. Add `Refused` and `Tests.refused`, and fill and show them in `read`, `summary` and `text` in `plugins/factory/sfactory/ci/fulltests.py`.
10. Draw each refused name in `tests_part` in `engine/engine/desk/ci_pages.py`.
11. Give `ci_tests` one refused name in `engine/engine/desk/samples.py`.
12. Turn a standing read's `OpError` or `sqlite3.Error` into its case in `sweep` in `engine/engine/support/service.py`.
13. Change the refused-drop test in `tests/test_lane.py` to the new home.
14. Update the summary's key set and add the refused-name test in `tests/test_ci_fulltests.py`.
15. Change the landing read test in `engine/tests/test_api.py` to `factory_ci.refuse_drop`.
16. Add the Tests part's refused-name test in `engine/tests/test_ci_desk.py`.
17. Add the unreadable-lane case test in `engine/tests/test_support.py`.
18. Update the refused-drops paragraph in `docs/factory-ci.md`: the record is in the CI port's memory (`ci/<project>.json`, `refused_drops`), and the full-tests read (`factory ci status`, the API's Tests read, the CI page's Tests part) shows it too.
19. Run the tests named in Testing Approach (`python3 -m unittest tests.test_store_formats tests.test_stores tests.test_lane tests.test_ci_fulltests`; `(cd engine && python -m unittest tests.test_api tests.test_ci_desk tests.test_support)`; `(cd engine && python -m mypy engine)`) and fix what they report.

## Acceptance Criteria

- [x] `plugins/factory/sfactory/merge/queue.py` `SCHEMA` holds only `entries` and `holds`, and no code names a `refused_drops` table (grep).
- [x] `tests/store_formats.json` records each SQLite store's current version, and the lane's version 1 has no `refused_drops`.
- [x] `FormatGuardTest` fails, naming the store and saying "make it a new version ... or put it back", when a store's format differs from its version's record. It is found from `stores.STORES`, and its test of 891's change passes.
- [x] `EarlierFileTest` opens a file of each store's recorded format with today's `open_db` and selects every declared column, for every SQLite store of `STORES`.
- [x] `ci/control.py` `refuse_drop`/`refused_drops` keep the refused names in `ci/<project>.json` under `refused_drops`. `tests/test_lane.py`'s refused-drop case records, shows (`factory pr queued`), counts as no work and lets go of a name through it.
- [x] `fulltests.summary` has `refused` and `fulltests.text` a `NOT DROPPED <name>` line with the `refused_words` sentence (`factory ci status`, the API's Tests read), proven in `tests/test_ci_fulltests.py`.
- [ ] The CI page's Tests part shows a refused name as a "Not dropped" notice with its sentence and since when, readable at phone width and in both themes (look:ci-tests-refused).
- [x] `support/service.py` `sweep` turns a lane read that raises `sqlite3.Error` into one case of its own key `landing:unread` (departure from the first design, which used `landing`; see Open Questions) titled "The lane could not be read: …". The sweep goes on, and the case clears on the next readable sweep (`engine/tests/test_support.py`).

## Open Questions

- [x] Another home than the CI port's memory? Decided: the CI port's memory. The names are the CI port's, a new key
  changes no format, and a lane v2 would start empty.
- [x] Do `factory ci status` and the Tests read show refused names today? They did not: only the Desk's lane part,
  `factory pr queued` and the API's landing read showed them. Decided: the full-tests read shows them too, as the ask's
  test line asks, through the same sentence.
- [ ] Should a JSON store's form (`production-events`, `agent-proof`) be held too? Recommended: not in this fix. Their
  readers already treat a missing key as absent (`read_memory`-style), so adding a key is no break; the class that
  failed is SQLite tables.
- [ ] A scheduled flow whose every run fails reaches nobody: the landing's runs failed for three hours, and the health
  line and the Inbox said nothing. Recommended: file it as its own quality task (a flow that fails N passes in a row
  raises a support case, with N derived from its schedule), since it is larger than this fix. Point 4 is met here for
  the cause that hid this incident: support's sweep no longer dies on an unreadable lane, and it raises the lane's
  case.
- [ ] Split? Recommended: no. 18 files, but one cohesive fix: most are one-line moves of a read, and nothing is usable
  in parts (the move without the guard leaves the class open; the guard without the move fails CI).
- [x] (build) Where the lane's record comes from, and what the other stores' records were checked against? Answered
  by the approval: the lane's version 1 is what `open_db` makes from `queue.py` SCHEMA and INDEXES at d3686e4 (the last
  commit before 891), which equals the entry above. Every other store's is what `open_db` makes today. Each was
  compared, read-only, with this machine's file of that version: runs v5, run-ids v1, api v1, line v1 and support v1
  are the same, and the lane differs only by the hand-added `refused_drops`. No second instance was found.
- [x] (build) What the unreadable-read case says. Decided, by the approval's note: the read's own words. An `OpError`
  is said as it is. A `sqlite3.Error` names the store's file and the code that read it (the deepest frame of the
  traceback in a `STORES` owner), then the error's kind and text, for example "The lane could not be read:
  lane.v1.db, read by held (sfactory/merge/queue.py): OperationalError: no such table: holds". The person can then
  tell a bug in the read from a file an earlier build made. The test makes a real lane file without a table instead of
  mocking `ops.landing`, so the traceback is the real one.
- [x] (build) The lane tests' fixture project was `p<id>`, which is no project id, and the CI memory keys its file by
  a project id (`identity.slug`). Decided: the fixture is `local/p<id>`, as the lane is always given one.
- [x] (build, from the review) The unreadable read's case key. The design gave it the read's own key (`landing`,
  `limits`), which made one key stand for two facts: support.toml's `end-stop` (keyed on `limits`) was offered for limits
  that could not be read, a lane's open hold case hid the unreadable lane, and a read that worked again kept the
  "could not be read" title. Decided: its own key, `<key>:unread` (`landing:unread`, `limits:unread`, service.py
  `unread`), which no operation's `when` matches. Each read's `ours` claims it, so it clears on the next read that
  works, and the fact's own case is raised in its own words. The acceptance criterion's "one `landing` case" is met as
  one case of the lane (`landing:unread`).
- [x] (build, from the review) What keeps the record append-only. Decided: each SQLite store in `STORES` pins its
  version's record's fingerprint (`Store.recorded`, sha256 of the record's canonical JSON, 16 hex), and
  `test_store_formats.py` fails when the record is not the pinned one, naming the store and "put the record back, and
  make a new version". Editing a version's record now means changing that version's identity in the registry beside
  `version`, not only the test data; no git history is read, so the check is the same in CI and on a laptop.
- [ ] After it lands (by hand, as the ask says): drop the hand-added `refused_drops` table from this machine's
  `~/.local/state/solo/lane.v1.db` and remove the kept copy. Recommended: done by the person once the change is
  deployed, since nothing reads the table then. Other machines need nothing: their `lane.v1.db` never had it.
