"""The factory's state folder and its entries (sfactory/stores.py): one owner of where the folder is and of every
entry's name, each entry declared with what removes it, and what an upgrade deletes of the versioned stores."""

from __future__ import annotations

import ast
import io
import os
import re
import sqlite3
import sys
import tempfile
import tokenize
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "factory"))

from sfactory import runlog, runner, stores  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OWN = ROOT / "plugins/factory/sfactory/stores.py"
VERSIONED = re.compile(r"\.v\{|[\w-]\.v\d+(?:\.db|['\"/])")  # a store's file name with its version in it
# The state folder, as code holds it: the folder itself, the settings' and any object's `state`, a variable or a
# parameter named `state`, and the run log's folder (`runlog.db_path().parent`, which FACTORY_RUNS_DB moves)
STATE = r"(?:\bstate_dir\(\)|\b_state\(\)|\.state\b|(?<![\w.])state\b|\bPath\(state\)|\bdb_path\(\)\.parent\b)"
JOIN = re.compile(rf"{STATE}(?:/|\.joinpath\()|\bos\.path\.join\([\w.]*{STATE}")  # on code with no spaces


def sources() -> list[Path]:
    """The code of the factory, the engine, the runtime and the user's tools: not tests, nor a hidden folder (.venv)."""
    found = []
    for folder in ("plugins", "engine", "runtime", "home"):
        for path in (ROOT / folder).rglob("*.py"):
            rel = path.relative_to(ROOT)
            if "tests" not in rel.parts and not any(p.startswith(".") for p in rel.parts) and path != OWN:
                found.append(path)
    return sorted(found)


def code_lines(text: str) -> list[tuple[int, str]]:
    """Each logical line of Python, as (its first line's number, its code): comments dropped, strings emptied, and
    no space but between two words, so a pattern reads `settings.state/"x"` however it was spaced or wrapped."""
    blank = {tokenize.COMMENT, tokenize.NL, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER, tokenize.ENCODING}
    middles = {getattr(tokenize, n) for n in ("FSTRING_MIDDLE", "TSTRING_MIDDLE") if hasattr(tokenize, n)}
    lines, line, first = [], "", 0
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.NEWLINE:
            lines.append((first, line))
            line = ""
            continue
        if tok.type in blank:
            continue
        word = '""' if tok.type == tokenize.STRING else "" if tok.type in middles else tok.string
        if not line:
            first = tok.start[0]
        if line and word[:1].isidentifier() and (line[-1].isalnum() or line[-1] == "_"):
            line += " "
        line += word
    return lines


def strings(tree: ast.AST) -> list[ast.Constant]:
    """Every string constant of the code that is not a docstring."""
    docs = {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body
            and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)}
    return [n for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def named(tree: ast.AST, function: str) -> list[tuple[int, str | None]]:
    """Each `stores.<function>(folder, name)` call: its line and the name it gives (None: no string written there)."""
    out = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == function
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "stores"):
            arg = node.args[1] if len(node.args) > 1 else None
            out.append((node.lineno, arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                        else None))
    return out


def owner_file(owner: str) -> Path:
    """A store's or a place's owner, as STORES and PLACES write it, as a file of this checkout."""
    return ROOT / {"sfactory": "plugins/factory", "engine": "engine"}.get(owner.split("/")[0], "") / owner


class StateFolderTest(unittest.TestCase):
    """Every entry of the state folder is declared once, in sfactory/stores.py, with the code that owns it and what
    removes it; code names one only through `stores.path` or `stores.place`, and only stores.py knows where the folder
    is. So a new folder can't be made with a lifecycle of its own without the one file a reviewer reads saying so."""

    def test_only_stores_py_says_where_the_state_folder_is(self):
        found = []
        for path in sources():
            for node in strings(ast.parse(path.read_text())):
                if node.value == stores.STATE_VAR or "local/state/solo" in node.value:
                    found.append(f"{path.relative_to(ROOT)}:{node.lineno}: {node.value[:80]}")
        self.assertEqual(found, [], "the state folder's variable and default belong to sfactory/stores.py "
                                    "(stores.state_dir; stores.STATE_VAR to pass the variable on)")

    def test_no_code_joins_a_name_onto_the_state_folder_but_through_stores(self):
        found = [f"{path.relative_to(ROOT)}:{n}: {line[:120]}" for path in sources()
                 for n, line in code_lines(path.read_text()) if JOIN.search(line)]
        self.assertEqual(found, [], "name an entry of the state folder with stores.place (or stores.path for a "
                                    "versioned store), declared in sfactory/stores.py with what removes it")

    def test_the_scan_sees_each_way_code_holds_the_state_folder(self):
        for code in ('x = settings.state / "logs"', "x = self.settings.state /'events' / name", "p = state/name",
                     'stores.state_dir() / "ci"', "Path(state) / NAME", 'runlog.db_path().parent / "locks"',
                     'os.path.join(state, "x")', 'state.joinpath("x")', 'x = (state\n     / "x")',
                     'f"{state / name}"'):
            with self.subTest(code):
                self.assertTrue(any(JOIN.search(line) for _, line in code_lines(code + "\n")))
        for code in ('stores.place(state, "logs") / slug', 'state = "running"', "# state / x", '"state / x"',
                     "self.estate / x", "upstate / 2", 'stores.path(stores.state_dir(), "runs")'):
            with self.subTest(code):
                self.assertFalse(any(JOIN.search(line) for _, line in code_lines(code + "\n")))

    def test_every_place_is_named_by_its_owner_and_every_name_given_is_declared(self):
        given: dict[Path, set[str]] = {}
        found = []
        for path in sources():
            tree = ast.parse(path.read_text())
            for n, name in named(tree, "place"):
                given.setdefault(path, set()).add(str(name))
                if name not in stores.PLACE:
                    found.append(f"{path.relative_to(ROOT)}:{n}: {name!r} is no entry of PLACES (a name written "
                                 "in the call, declared in sfactory/stores.py)")
            found += [f"{path.relative_to(ROOT)}:{n}: {name!r} is no store of STORES" for n, name in
                      named(tree, "path") if name is not None and name not in stores.BY_NAME]
        given[OWN] = {node.args[1].value for node in ast.walk(ast.parse(OWN.read_text()))  # stores.py's own `place`
                      if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "place"
                      and len(node.args) > 1 and isinstance(node.args[1], ast.Constant)}
        for p in stores.PLACES:
            if p.name not in given.get(owner_file(p.owner), set()):
                found.append(f"{p.name}: its owner {p.owner} names it with no stores.place call")
        self.assertEqual(found, [])

    def test_each_entry_is_declared_once_with_what_removes_it(self):
        names = [p.name for p in stores.PLACES]
        self.assertEqual(len(names), len(set(names)))
        files = {s.file for s in stores.STORES} | {s.name for s in stores.STORES}
        self.assertEqual(files & set(names), set())
        for p in stores.PLACES:
            with self.subTest(p.name):
                self.assertTrue(owner_file(p.owner).is_file(), p.owner)
                self.assertTrue(p.ends.strip())
        for s in stores.STORES:
            if s.children:
                self.assertIn(s.children, stores.PLACE, "a store's children are a place of their own")

    def test_the_staged_images_place_is_declared_with_its_owner_and_every_way_it_ends(self):
        """`uploads`: the images `act` staged for a start that has no run yet (#812). Its owner names the folder, and
        what ends one is said: moved into its run, discarded with a refused start, swept when no start owns it."""
        from sfactory import outputs
        place = stores.PLACE["uploads"]
        self.assertEqual(place.owner, "sfactory/outputs.py")
        for way in ("attachments.promote", "attachments.discard", "upkeep.sweep_uploads"):
            self.assertIn(way, place.ends)
        with mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": "/s/runs.db"}):
            self.assertEqual(outputs.uploads("ab12"), Path("/s/uploads/ab12"))

    def test_a_name_not_declared_is_refused(self):
        self.assertEqual(stores.place(Path("/s"), "logs"), Path("/s/logs"))
        with self.assertRaisesRegex(KeyError, "declare it in sfactory/stores.py"):
            stores.place(Path("/s"), "attachments")

    def test_the_state_folder_is_its_variable_else_the_default_read_at_each_call(self):
        with mock.patch.dict(os.environ):
            os.environ[stores.STATE_VAR] = "/one"
            self.assertEqual(stores.state_dir(), Path("/one"))
            os.environ[stores.STATE_VAR] = "/two"
            self.assertEqual(stores.state_dir(), Path("/two"))
            del os.environ[stores.STATE_VAR]
            self.assertEqual(stores.state_dir(), Path("~/.local/state/solo").expanduser())

    def test_undeclared_lists_what_neither_a_place_nor_any_version_of_a_store_is(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name)
        runs = stores.BY_NAME["runs"].version
        for name in (f"runs.v{runs}.db", f"runs.v{runs}.db-wal", f"runs.v{runs - 1}.db-shm", "runs.db",
                     "runs.db-journal", f"api.v{stores.BY_NAME['api'].version}.db", "trigger-reads.v1.db",
                     "agent-proof.v1.json", "tasks.db", "tasks.db-wal", "registry.db-shm", "actions.jsonl",
                     "attachments.json", "runs.db.bak", "runsx.db"):
            (state / name).write_text("x")
        for name in ("logs", "outputs", f"production-events.v{stores.BY_NAME['production-events'].version}",
                     "attachments"):
            (state / name).mkdir()
        self.assertEqual(stores.undeclared(state), ["attachments", "attachments.json", "runs.db.bak", "runsx.db"])
        self.assertEqual(stores.undeclared(state / "missing"), [])

    def test_entry_name_names_stores_places_and_nothing_else(self):
        runs = stores.BY_NAME["runs"].version
        names = {f"runs.v{runs}.db": "runs", f"runs.v{runs - 1}.db-wal": "runs", "tasks.db-shm": "tasks.db",
                 "logs": "logs", "runsx.db": "", "attachments": ""}
        self.assertEqual({n: stores.entry_name(n) for n in names}, names)


class StoresTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)

    def touch(self, *names: str) -> None:
        for name in names:
            (self.state / name).write_text("x")

    def test_only_the_owner_names_a_versioned_store(self):
        found = []
        for folder in ("plugins", "engine", "runtime", "home"):
            for path in (ROOT / folder).rglob("*.py"):
                if "tests" in path.parts or path == ROOT / "plugins/factory/sfactory/stores.py":
                    continue
                found += [f"{path.relative_to(ROOT)}:{n}" for n, line in enumerate(path.read_text().splitlines(), 1)
                          if VERSIONED.search(line)]
        self.assertEqual(found, [], "a versioned store's name belongs in sfactory/stores.py (STORES)")

    def test_each_store_has_one_entry_and_its_code_takes_its_path_from_it(self):
        self.assertEqual(len(stores.BY_NAME), len(stores.STORES))
        self.assertEqual(stores.path(self.state, "runs"), self.state / f"runs.v{stores.BY_NAME['runs'].version}.db")
        self.assertEqual(runlog.db_path().name, stores.BY_NAME["runs"].file)

    def test_the_support_log_is_a_store_of_its_own_and_its_variable_names_another(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("FACTORY_SUPPORT_DB", None)
            self.assertEqual(stores.path(self.state, "support"),
                             self.state / f"support.v{stores.BY_NAME['support'].version}.db")
            os.environ["FACTORY_SUPPORT_DB"] = str(self.state / "other.db")
            self.assertEqual(stores.path(self.state, "support"), self.state / "other.db")
        self.assertTrue((ROOT / stores.BY_NAME["support"].owner).is_file())

    def db(self, name: str, *ids: str) -> None:
        with closing(sqlite3.connect(self.state / name)) as con:
            con.execute("CREATE TABLE runs(id TEXT PRIMARY KEY)")
            con.executemany("INSERT INTO runs VALUES(?)", [(i,) for i in ids])
            con.commit()

    def outputs(self, *ids: str) -> None:
        for i in ids:
            (self.state / "outputs" / i / "step-1").mkdir(parents=True)

    def left(self) -> list[str]:
        return sorted(str(p.relative_to(self.state)) for p in self.state.rglob("*") if p.parent == self.state
                      or p.parent == self.state / "outputs")

    def test_older_versions_and_the_unversioned_name_go_with_sqlites_companions_newer_ones_stay(self):
        runs, api = stores.BY_NAME["runs"].version, stores.BY_NAME["api"].version
        self.touch(f"runs.v{runs - 1}.db", f"runs.v{runs - 1}.db-wal", f"runs.v{runs - 1}.db-shm", f"runs.v{runs}.db",
                   f"runs.v{runs}.db-wal", f"runs.v{runs + 1}.db", "runs.db", "runs.db-journal", "api.db",
                   f"api.v{api}.db", "tasks.db", "registry.db", f"runs.v{runs - 1}.db.bak", "runsx.db", "actions.jsonl")
        (self.state / f"production-events.v{stores.BY_NAME['production-events'].version}").mkdir()
        (self.state / "production-events").mkdir()
        (self.state / "runs.v2").mkdir()  # not a database: not one of the run log's files
        gone = stores.prune(self.state, set(), {})
        self.assertEqual([p.name for p in gone], sorted(["api.db", "production-events", "runs.db", "runs.db-journal",
                                                         f"runs.v{runs - 1}.db", f"runs.v{runs - 1}.db-shm",
                                                         f"runs.v{runs - 1}.db-wal"]))
        stores.delete(gone)
        self.assertIn(f"runs.v{runs + 1}.db", self.left())  # a newer schema's (a rollback): never deleted

    def test_a_retired_stores_file_goes_once_no_installed_build_uses_it(self):
        (self.state / "trigger-reads.v1.db").touch()  # its records are Temporal's now (engine/attributes.py READ)
        self.assertEqual(stores.prune(self.state, set(), {}), [self.state / "trigger-reads.v1.db"])
        self.assertEqual(stores.prune(self.state, {"trigger-reads.v1.db"}, {}), [])  # an older build still running

    def test_files_an_older_build_uses_are_kept(self):
        runs = stores.BY_NAME["runs"].version
        self.touch(f"runs.v{runs - 1}.db", f"runs.v{runs}.db")
        self.assertEqual(stores.prune(self.state, {f"runs.v{runs - 1}.db"}, {}), [])
        self.assertEqual(stores.prune(self.state / "missing", set(), {}), [])

    def test_a_file_an_environment_variable_names_is_never_deleted_and_its_runs_keep_their_outputs(self):
        self.db("runs.db", "r-env")
        self.db("runs.v1.db", "r-old")
        self.outputs("r-env", "r-old")
        protect = stores.named([{}, {"FACTORY_RUNS_DB": str(self.state / "runs.db")}])
        self.assertEqual(protect, {"runs": {(self.state / "runs.db").resolve()}})
        with mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": str(self.state / "runs.db")}):
            self.assertEqual(stores.path(self.state, "runs"), self.state / "runs.db")
        gone = stores.prune(self.state, set(), protect)
        self.assertEqual([str(p.relative_to(self.state)) for p in gone], ["outputs/r-old", "runs.v1.db"])

    def test_a_runs_outputs_go_with_the_last_log_that_names_it(self):
        runs = stores.BY_NAME["runs"].version
        self.db(f"runs.v{runs - 1}.db", "r-old", "r-both")
        self.db(f"runs.v{runs}.db", "r-new", "r-both")
        self.outputs("r-old", "r-both", "r-new")
        gone = stores.prune(self.state, set(), {})
        self.assertEqual([str(p.relative_to(self.state)) for p in gone], ["outputs/r-old", f"runs.v{runs - 1}.db"])
        self.assertEqual(stores.prune(self.state / "x", set(), {}), [])

    def test_outputs_stay_when_a_remaining_log_cant_be_read(self):
        runs = stores.BY_NAME["runs"].version
        self.db(f"runs.v{runs - 1}.db", "r-old")
        self.touch(f"runs.v{runs}.db")  # not a database: which runs it holds can't be told
        self.outputs("r-old")
        self.assertEqual([p.name for p in stores.prune(self.state, set(), {})], [f"runs.v{runs - 1}.db"])

    def test_outputs_are_left_alone_when_no_run_log_goes(self):
        runs = stores.BY_NAME["runs"].version
        self.db(f"runs.v{runs}.db")
        self.outputs("r-gone")
        self.touch(f"runs.v{runs - 1}.db-wal")  # only a companion left behind
        self.assertEqual([p.name for p in stores.prune(self.state, set(), {})], [f"runs.v{runs - 1}.db-wal"])


class BusyWaitTest(unittest.TestCase):
    """A store's busy lock is waited on for the one liveness bound (heartbeat_timeout_seconds): a writer that holds it
    longer is taken as gone. No store names a wait of its own."""

    def test_a_store_waits_on_a_busy_lock_for_the_liveness_bound(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(runner, "liveness_bound", return_value=7.0):
            with closing(stores.open_db(Path(tmp.name) / "a.db", "CREATE TABLE t(x);")) as con:
                self.assertEqual(con.execute("PRAGMA busy_timeout").fetchone()[0], 7000)


class NoticeTest(unittest.TestCase):
    """A commit that changed rows tells a Desk on this machine (`announce` to its notice socket); one that changed none
    says nothing, and with no Desk listening `announce` returns at once and prints nothing."""

    LIMIT = 10.0  # the test's own bound on a wait for a datagram: a lost one fails the test, it never decides it

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        patch = mock.patch.dict(os.environ, {stores.STATE_VAR: str(self.state)})
        patch.start()
        self.addCleanup(patch.stop)

    def listen(self):
        import socket
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.addCleanup(sock.close)
        sock.bind(str(stores.notice_path()))
        return sock

    def heard(self, sock) -> list[tuple[str, str]]:
        """Every notice waiting now, after one more the test sends as a marker (datagrams keep their order)."""
        stores.announce("marker")
        sock.settimeout(self.LIMIT)
        got = []
        while (notice := stores.parse_notice(sock.recv(4096))) != ("marker", ""):
            got.append(notice)
        return got

    def test_a_commit_that_changed_rows_announces_once(self):
        sock = self.listen()
        with closing(stores.open_db(self.state / "a.db", "CREATE TABLE t(x);")) as con:
            self.assertEqual(self.heard(sock), [])  # making the file is no change of the record
            con.execute("INSERT INTO t VALUES (1)")
            con.execute("INSERT INTO t VALUES (2)")
            con.commit()
            self.assertEqual(self.heard(sock), [("", "")])
            with con:
                con.execute("UPDATE t SET x = 3")
            self.assertEqual(self.heard(sock), [("", "")])
            con.commit()
            with con:
                con.execute("SELECT * FROM t").fetchall()
            self.assertEqual(self.heard(sock), [])

    def test_a_notice_names_its_kind_and_subject(self):
        sock = self.listen()
        stores.announce("flow.runs", "p")
        self.assertEqual(self.heard(sock), [("flow.runs", "p")])

    def test_with_no_desk_listening_announce_returns_and_says_nothing(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            stores.announce("flow.runs", "p")
            with closing(stores.open_db(self.state / "a.db", "CREATE TABLE t(x);")) as con, con:
                con.execute("INSERT INTO t VALUES (1)")
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))

    def test_an_explicit_commit_after_begin_immediate_announces_once(self):
        told = []
        with mock.patch.object(stores, "announce", lambda *a: told.append(a)):
            with closing(stores.open_db(self.state / "a.db", "CREATE TABLE t(x);")) as con:
                con.execute("BEGIN IMMEDIATE")  # as the run log's start and its refusals write
                con.execute("INSERT INTO t VALUES (1)")
                self.assertEqual(told, [])  # not committed yet: nothing a page could read
                con.execute("COMMIT")
                self.assertEqual(told, [()])
                con.execute("BEGIN IMMEDIATE")
                con.execute("SELECT * FROM t").fetchall()
                con.execute("COMMIT")
            self.assertEqual(told, [()])  # a commit that changed nothing, and the close after it: silent
            with closing(stores.open_db(self.state / "a.db", "CREATE TABLE t(x);")) as con:
                con.execute("BEGIN IMMEDIATE")
                con.execute("INSERT INTO t VALUES (2)")
            self.assertEqual(told, [()])  # closed before its commit: rolled back, nothing to tell

    def test_a_cache_that_is_not_the_record_says_nothing_and_the_usage_cache_is_one(self):
        told = []
        with mock.patch.object(stores, "announce", lambda *a: told.append(a)):
            with closing(stores.open_db(self.state / "a.db", "CREATE TABLE t(x);")) as con, con:
                con.execute("INSERT INTO t VALUES (1)")
            self.assertEqual(told, [()])  # the record: one notice, every local kind
            with closing(stores.open_db(self.state / "c.db", "CREATE TABLE t(x);", record=False)) as con, con:
                con.execute("INSERT INTO t VALUES (1)")
            from sfactory import usage
            with closing(usage.connect(self.state / "usage.db")) as con, con:
                con.execute("INSERT OR REPLACE INTO meta VALUES('probe', '1')")
        self.assertEqual(told, [()])  # neither cache said anything


class IndexesTest(unittest.TestCase):
    """A store's tables are its format (part of its version); its indexes are access aids, made in place when it opens,
    with no new version: an older file gains them and keeps every row, and an older build neither sees nor needs them.
    Each hot query of the run log seeks through an index, so its work scales with what it reads, not with history."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "runs.db"
        self.enterContext(mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": str(self.db)}))

    def indexes(self) -> set[str]:
        with closing(sqlite3.connect(self.db)) as con:
            return {n for (n,) in con.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")}

    def test_an_older_file_opens_gains_the_indexes_and_keeps_its_rows(self):
        with closing(sqlite3.connect(self.db)) as con:  # a file as a build before the indexes made it: tables only
            con.executescript(runlog.SCHEMA)
            con.execute("INSERT INTO hooks VALUES('r1', 1, 'run', 'check', 'command', 0, 1.0, 't')")
            con.commit()
        self.assertNotIn("hooks_run", self.indexes())
        self.assertEqual(runlog.hooks("r1")[0]["name"], "check")  # opened by the new code: the row is there
        self.assertLessEqual({"hooks_run", "runs_execution", "runs_open", "runs_started", "runs_recent",
                              "runs_handover"},
                             self.indexes())

    def test_the_run_logs_hot_queries_seek_through_an_index(self):
        runlog.connect().close()
        hot = {
            "a run's hooks": ("SELECT * FROM hooks WHERE run=? ORDER BY ts", ("r",)),
            "a wake's check": ("SELECT 1 FROM hooks WHERE run=? AND seq=? AND phase=? AND name=? AND ts=?",
                               ("r", 1, "woke", "e", "t")),
            "the open runs": ("SELECT * FROM runs WHERE ended IS NULL ORDER BY started", ()),
            "a run by its execution": ("SELECT * FROM runs WHERE execution=?", ("x",)),
            "the latest runs": ("SELECT * FROM runs ORDER BY started DESC LIMIT ?", (20,)),
            "a project's latest runs": ("SELECT * FROM runs WHERE project=? ORDER BY started DESC LIMIT ?", ("p", 20)),
            "runs since": ("SELECT * FROM runs WHERE started >= ? ORDER BY started DESC", ("t",)),
            "a flow's runs": ("SELECT * FROM runs WHERE project=? AND process=? ORDER BY started", ("p", "f")),
            "a handover's run": ("SELECT * FROM runs WHERE project=? AND json_extract(data, '$.handover')=? "
                                 "ORDER BY started", ("p", "h")),
            "the steps of runs": ("SELECT * FROM steps WHERE run IN (?, ?) ORDER BY run, seq", ("a", "b")),
            "a board's runs": ("SELECT * FROM runs WHERE project=? AND target=? ORDER BY started", ("p", "task")),
            "a flow's runs newest first": ("SELECT * FROM runs WHERE project=? AND process=? ORDER BY started DESC",
                                           ("p", "f")),
        }
        with closing(sqlite3.connect(self.db)) as con:
            for name, (sql, args) in hot.items():
                plan = " ".join(row[-1] for row in con.execute("EXPLAIN QUERY PLAN " + sql, args))
                with self.subTest(name):
                    self.assertNotRegex(plan, r"SCAN (hooks|runs|steps)(?! USING)", plan)


class OtherStoresIndexesTest(unittest.TestCase):
    """The lane's and support's hot reads seek too: a project's waiting entries past every one it landed, and a
    project's cases by key, open or closed."""

    def plan(self, schema: str, indexes: str, sql: str, args: tuple) -> str:
        with closing(sqlite3.connect(":memory:")) as con:
            con.executescript(schema + indexes)
            return " ".join(row[-1] for row in con.execute("EXPLAIN QUERY PLAN " + sql, args))

    def test_the_lane_and_support_seek(self):
        from sfactory.merge import queue
        sys.path.insert(0, str(ROOT / "runtime"))
        from factory_runtime.support.bindings.sqlite import store as support
        lane = {"entries_state": ("SELECT * FROM entries WHERE project=? AND state IN (?, ?)", ("p", "queued", "testing")),
                "entries_by": ("SELECT * FROM entries WHERE project=? AND state IN (?) AND by=?", ("p", "landed", "r")),
                "entries_updated": ("SELECT * FROM entries WHERE project=? AND state IN (?, ?) ORDER BY updated DESC "
                                    "LIMIT ?", ("p", "out", "gone", 5))}
        for index, (sql, args) in lane.items():
            with self.subTest(index):
                self.assertNotIn("SCAN entries", self.plan(queue.SCHEMA, queue.INDEXES, sql, args))
        landed = self.plan(queue.SCHEMA, queue.INDEXES, "SELECT * FROM entries WHERE project=? AND state IN (?) AND "
                           "landed_at >= ?", ("p", "landed", "t"))
        self.assertIn("entries_state (project=? AND state=? AND landed_at>?)", landed)
        for sql in ("SELECT id, body FROM cases WHERE project=? AND key=? ORDER BY id",
                    "SELECT id, body FROM cases WHERE project=? ORDER BY id"):
            with self.subTest(sql):
                self.assertIn("cases_by_key", self.plan(support.SCHEMA, support.INDEXES, sql,
                                                        ("p", "k") if "key" in sql else ("p",)))


if __name__ == "__main__":
    unittest.main()
