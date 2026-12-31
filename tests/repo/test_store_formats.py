"""A store's format is held to its version (sfactory/stores.py: a change to a store's tables is a new version). Each
SQLite store's current version has its format recorded in tests/repo/store_formats.json, read from a store `stores.open_db`
makes, never from its SCHEMA's text, so a comment or spacing is no change. The guard fails when a store's format is not
what its version recorded, and when that record is not the one the version was recorded with (the fingerprint STORES
pins); the contract case opens a file an earlier build made (the recorded format) with today's code and reads every
table and column today's code declares. Both are found from `stores.STORES`."""

from __future__ import annotations

import ast
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "factory"))

from sfactory import stores  # noqa: E402
from repo.test_stores import owner_file  # noqa: E402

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
                f"tests/repo/store_formats.json under {store.name!r}: "
                f"{json.dumps({str(store.version): now}, sort_keys=True)}, and pin it in sfactory/stores.py STORES: "
                f"recorded={fingerprint(now)!r}")
    if now != was:
        return (f"{store.name} v{store.version}: its format is not what version {store.version} recorded "
                f"({changes(was, now)}). A store's format is never migrated, and every installed file keeps the "
                "recorded one: make it a new version (sfactory/stores.py STORES) and record that, or put it back.")
    return ""


def fingerprint(fmt: dict) -> str:
    """A recorded format's fingerprint, as a store of STORES pins it (`Store.recorded`)."""
    return hashlib.sha256(json.dumps(fmt, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


def edited(store: stores.Store, record: dict) -> str:
    """Why the record of the store's version is not the one that version was recorded with, in words; "" when it is
    (or none is recorded yet: `problem` says so)."""
    fmt = record.get(store.name, {}).get(str(store.version))
    if fmt is None or fingerprint(fmt) == store.recorded:
        return ""
    if not store.recorded:
        return (f"{store.name} v{store.version}: pin its record's fingerprint in sfactory/stores.py STORES: "
                f"recorded={fingerprint(fmt)!r}")
    return (f"{store.name} v{store.version}: its record in tests/repo/store_formats.json is not the one version "
            f"{store.version} was recorded with (sfactory/stores.py STORES pins {store.recorded}, the record is "
            f"{fingerprint(fmt)}). A version's record never changes, as no installed file of it does: put the record "
            "back, and make a new version for a new format.")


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

    def test_each_versions_record_is_the_one_it_was_recorded_with(self):
        record = recorded()
        found = [p for s in sqlite_stores() if (p := edited(s, record))]
        self.assertEqual(found, [], "\n".join(found))

    def test_a_record_edited_to_fit_a_changed_format_names_the_store_and_what_to_do(self):
        """891's change with the lane's record of version 1 edited to fit it: the format guard passes, this does not."""
        lane = stores.BY_NAME["lane"]
        changed = made(lane, self.folder, literal(lane, lane.schema) + ADDED_BY_891)
        record = {**recorded(), "lane": {str(lane.version): changed}}
        self.assertEqual(problem(lane, changed, record), "")
        said = edited(lane, record)
        for words in ("lane v1", f"pins {lane.recorded}", "never changes", "put the record back",
                      "make a new version"):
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
