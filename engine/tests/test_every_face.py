"""Every setting is seen and changed in all three faces: the Desk, the API and the CLI (CLAUDE.md rule 12, engineering
rules §8).

The three faces are one table (engine/api.py): the API serves it, `factory engine get|do` runs it, and the Desk posts
its forms to the same actions. So a setting has its faces when

  - a read of the table shows it with its value (`Read.settings`): the API and the CLI read it, and
  - an action of the table changes it (`Action.settings`) and the Desk offers that action (desk/pages.py ACTIONS): the
    Desk shows the form with the value in force, and the API and the CLI make the same change through the same
    service, which checks and previews it.

A setting no face may change (`api.SHOWN_ONLY`) is still shown, and says why it is fixed.

Every setting a reader declares counts, taken from the readers' own key sets, so a new one can't be left out: each
file's (`.factory.toml` and the config branch's settings.toml through config.declared(), each key by its home; tasks.toml, engine.toml, deploy-source.toml and the user's
factory.toml). What has no face today is in engine/tests/faces_gaps/, one file per group, each naming the face that
closes it: "read" (no read shows it), "change" (no action changes it) or "change on the Desk" (an action does, but the
Desk does not offer it). The list only shrinks: a setting short of a face and not listed fails, and so does a line
whose face has landed.
"""

from __future__ import annotations

import contextlib
import fnmatch
import io
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from engine import api
from engine import settings as settings_mod
from engine.desk import pages
from engine.factory import ci_fulltests, config, confighome, enginesource, endingsources, tasks_settings
from sfactory import cli as factory_cli, costconfig, engine as factory_engine, org
from sfactory.machine import settings as machine_settings

GAPS = Path(__file__).with_name("faces_gaps")  # one file per group


def declared() -> set[str]:
    """Every setting a reader takes, as `<file>:<section>.<key>`."""
    user = {*(f"cost.{k}" for k in costconfig.COST_KEYS), *(f"org.{k}" for k in org.ORG_KEYS), "budgets",
            *(f"machine.{k}" for k in machine_settings.LOCAL_KEYS)}
    return {*(api.setting(n) for n in config.declared()),  # its file by its home: .factory.toml or settings.toml
            *(f"tasks.toml:{k}" for k in tasks_settings.TOP_KEYS),
            *(f"engine.toml:{k}" for k in settings_mod.KEYS),
            *(f"deploy-source.toml:{s.key}" for s in enginesource.SETTINGS),
            *(f"factory.toml:{n}" for n in user),
            *(f"endings.toml:{f}" for f in endingsources.ENTRY_FIELDS)}  # a project's own sentences (`endings`)


def named(patterns: tuple[str, ...], every: set[str]) -> set[str]:
    return {s for s in every if any(fnmatch.fnmatchcase(s, p) for p in patterns)}


def missing() -> dict[str, str]:
    """Each declared setting short of a face, and which: "read", "change", "change on the Desk", joined by "and"."""
    every = declared()
    shown = set().union(*(named(r.settings, every) for r in api.READS.values()))
    changed = set().union(*(named(a.settings, every) for a in api.ACTIONS.values()))
    on_desk = set().union(*(named(a.settings, every) for a in api.ACTIONS.values() if a.name in pages.ACTIONS))
    out = {}
    for s in sorted(every):
        fixed = s in api.SHOWN_ONLY
        short = [face for face, has in (("read", s in shown), ("change", s in changed or fixed),
                                        ("change on the Desk", s in on_desk or fixed or s not in changed)) if not has]
        if short:
            out[s] = " and ".join(short)
    return out


def gaps() -> list[dict]:
    return [tomllib.loads(p.read_text()) | {"file": p.name} for p in sorted(GAPS.glob("*.toml"))]


def listed() -> dict[str, str]:
    out: dict[str, str] = {}
    for group in gaps():
        for line in group["entries"]:
            name, _, short = (part.strip() for part in line.partition("|"))
            out[name] = short
    return out


class EverySettingHasEveryFace(unittest.TestCase):
    def test_every_setting_is_shown_and_changed_through_the_one_table_or_listed(self):
        now, known = missing(), listed()
        new = {s: f for s, f in now.items() if known.get(s) != f}
        self.assertEqual(new, {}, "a setting without its read or its action: add it to the read that shows it and "
                                  "the action that changes it (engine/api.py, Read.settings and Action.settings)")

    def test_the_list_names_only_what_is_still_missing(self):
        now = missing()
        closed = {s: f for s, f in listed().items() if now.get(s) != f}
        self.assertEqual(closed, {}, "its face landed, or the setting is gone: delete its line from engine/tests/faces_gaps/"
                                     " (a setting short of fewer faces is listed again with what it still lacks)")

    def test_a_setting_is_listed_once_and_each_group_names_the_face_that_closes_it(self):
        lines = [line.partition("|")[0].strip() for g in gaps() for line in g["entries"]]
        self.assertEqual(sorted(s for s in set(lines) if lines.count(s) > 1), [])
        for group in gaps():
            with self.subTest(group["file"]):
                self.assertTrue(group.get("name", "").strip() and group.get("closes", "").strip())

    def test_every_name_the_table_gives_is_a_setting(self):
        every = declared()
        for entry in (*api.READS.values(), *api.ACTIONS.values()):
            for pattern in entry.settings:
                with self.subTest(entry=entry.name, pattern=pattern):
                    self.assertTrue(named((pattern,), every), "no such setting: a reader's key sets name them")

    def test_a_setting_no_face_may_change_is_shown_and_says_why(self):
        every = declared()
        shown = set().union(*(named(r.settings, every) for r in api.READS.values()))
        changed = set().union(*(named(a.settings, every) for a in api.ACTIONS.values()))
        for setting, why in api.SHOWN_ONLY.items():
            with self.subTest(setting):
                self.assertIn(setting, every)
                self.assertIn(setting, shown)
                self.assertNotIn(setting, changed)
                self.assertGreater(len(why.split()), 5, "say why no face may change it")

    def test_every_section_a_reader_takes_is_counted(self):
        """A section `.factory.toml` takes (its own, a reader's apart, cost's) has its keys in config.declared()."""
        sections = {n.split(".")[0] for n in config.declared()}
        self.assertEqual(sorted({*config.SECTIONS, *config.APART, *config.COST_SECTIONS, "lens"} - sections), [])

    def test_a_pattern_finds_every_key_of_its_table_and_nothing_else(self):
        every = {".factory.toml:limits.window", ".factory.toml:limits.lead_hours", ".factory.toml:landing.unasked",
                 "engine.toml:repos"}
        self.assertEqual(named((".factory.toml:limits.*",), every),
                         {".factory.toml:limits.window", ".factory.toml:limits.lead_hours"})
        self.assertEqual(named(("engine.toml:*",), every), {"engine.toml:repos"})


class EveryKeyHasItsHome(unittest.TestCase):
    """Each project setting has a home in the registry, the faces name its file as the registry says, and the CLI's
    `factory config history|revert|move` are forms of the one table."""

    def test_every_key_has_a_home_and_the_table_names_its_file(self):
        for name, home in config.declared().items():
            with self.subTest(name):
                self.assertIn(home, (confighome.CODE, confighome.FACTORY), "a setting with no home: confighome")
                file = api.setting(name).split(":")[0]
                self.assertTrue(confighome.file_of(home, ".factory").removeprefix(".factory/").startswith(file))

    def test_the_settings_read_carries_each_keys_home(self):
        rows = config.settings_shown(config.Config(root=Path(".")), "")
        self.assertEqual({r["name"]: r["home"] for r in rows}, config.declared())

    def test_the_clis_config_forms_go_through_the_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)
            (Path(tmp) / ".factory.toml").write_text("")
            asked: list[tuple[str, str, dict]] = []

            undoable = {"sha": "a" * 40, "when": "2026-12-20T09:12:00+00:00", "day": "20 Dec", "title": "limits: window",
                        "who": "pat", "why": "fewer at once", "run": "run-1", "undo": "", "blocked_by": ""}
            blocked = {**undoable, "sha": "b" * 40, "title": "move", "why": "", "run": "",
                       "undo": "the move is not undone: it carried the project's settings"}
            changes: list[dict] = [undoable, blocked]

            def table(verb: str):
                def answer(target: str, values: dict | None = None) -> dict:
                    asked.append((verb, target, values or {}))
                    return {"data": {"workflow": "w", "changes": changes, "empty": "No change yet on factory/config"}}
                return answer
            with mock.patch.object(factory_engine, "do", table("do")), \
                    mock.patch.object(factory_engine, "get", table("get")), \
                    contextlib.redirect_stdout(io.StringIO()) as said:
                for argv in (["config", "history"], ["config", "revert", "abc123", "--why", "wrong"],
                             ["config", "move"]):
                    self.assertEqual(factory_cli.main(["--repo", tmp, *argv]), 0, argv)
            printed = said.getvalue()
            self.assertIn(f"20 Dec  {'a' * 12}  limits: window\n  pat: fewer at once · run run-1\n", printed)
            self.assertIn(f"  undo: factory config revert {'a' * 12}\n", printed)
            self.assertIn(f"  {blocked['undo']}\n", printed)
            self.assertNotIn(f"factory config revert {'b' * 12}", printed)
            self.assertNotIn("2026-12-20T", printed)  # the day, as the Desk shows it
            changes.clear()
            with mock.patch.object(factory_engine, "get", table("get")), \
                    contextlib.redirect_stdout(io.StringIO()) as said:
                self.assertEqual(factory_cli.main(["--repo", tmp, "config", "history"]), 0)
            self.assertEqual(said.getvalue(), "No change yet on factory/config\n")
            from engine.desk import settings_pages
            states = [confighome.branch_state("c" * 40, False, True), confighome.branch_state("", False, True),
                      confighome.branch_state("c" * 40, True, False)]  # lost, absent, unmarked
            for state, rows in ((s, r) for s in states for r in ([undoable], [])):  # first, with rows and without
                assert state is not None
                changes[:] = rows
                read = {"changes": changes, "empty": "No change yet on factory/config", "problem": state.shown(),
                        "saves_refused": state.saves_refused}

                def troubled(target: str, values: dict | None = None) -> dict:
                    return {"data": read}
                with mock.patch.object(factory_engine, "get", troubled), \
                        contextlib.redirect_stdout(io.StringIO()) as said:
                    self.assertEqual(factory_cli.main(["--repo", tmp, "config", "history"]), 0)
                printed = said.getvalue()
                heading, words = state.shown()["heading"], state.shown()["said"]
                self.assertTrue(printed.startswith(f"{heading}: {words}\n"), printed)
                self.assertIn(state.consequence, printed)  # whether the next save is refused
                desk = settings_pages.branch_problem(read)  # the Desk draws the same heading and the same words
                self.assertIn(heading, desk)
                self.assertIn(pages.e(words), desk)
                self.assertEqual(f"{'a' * 12}  limits: window" in printed, bool(rows))
                self.assertNotIn("No change yet", printed)  # the problem is what an empty history says
            asked = asked[:3]
        (_, history, _), (_, revert, given), (_, act, moved) = asked
        self.assertTrue(history.endswith("/config-history"))
        self.assertIsNotNone(api.match("GET", history))
        self.assertEqual((revert, given["commit"], given["why"]), ("config-revert", "abc123", "wrong"))
        self.assertIn(revert, api.ACTIONS)
        self.assertEqual((act, moved["act"], moved["in.kind"]), ("act", "settings.change", "move"))
        self.assertIn(act, api.ACTIONS)


class TheFullTestsHaveEveryFace(unittest.TestCase):
    """The full tests' settings (fulltests.shown) name the action that changes each, and the `tests` read is the one
    read every face takes (ops.tests_read, as fulltests.summary words it)."""

    def test_each_full_tests_setting_names_an_action_that_changes_it(self):
        every = declared()
        rows = ci_fulltests.shown(config.Config(root=Path(".")))
        self.assertTrue([s for s in rows if s.action])
        for s in rows:
            with self.subTest(s.setting.name or "the re-run rule"):
                if not s.action:  # a rule that is no key: no face changes it, and it says why
                    self.assertEqual(s.setting.name, "")
                    self.assertTrue(s.setting.fixed.strip())
                    continue
                name = api.setting(s.setting.name)
                self.assertIn(s.action, api.ACTIONS)
                self.assertIn(name, named(api.ACTIONS[s.action].settings, every),
                              f"{s.action} does not change {s.setting.name}: its settings= in engine/api.py")
                self.assertIn(s.action, pages.ACTIONS)  # the Desk offers it
                self.assertIn(name, named(api.READS["tests"].settings, every))  # and the tests read shows it
                self.assertEqual(s.action, ci_fulltests.CHANGED_BY[config.declared()[s.setting.name]][0])

    def test_the_tests_read_is_the_summary_of_the_one_read(self):
        from engine import ops
        from engine.desk import samples
        from tests.repo_fixture import make_repo
        repo, _, tmp = make_repo(self, "true")
        self.addCleanup(tmp.cleanup)
        settings = settings_mod.EngineSettings(repos=(str(repo),), time_zone="UTC")
        [(root, project)] = ops.ci_projects(settings)
        t = samples.ci_tests()
        with mock.patch.object(ci_fulltests, "read", return_value=t) as read:  # nothing reaches the network
            ctx = api.Ctx(settings, "api", lambda op: None)
            got = api.perform(api.READS["tests"], ctx, {"project": project})
        read.assert_called_once_with(root, held=True)  # the copy its feed keeps: no face asks the CI system
        self.assertEqual(got, ci_fulltests.summary(t))
        self.assertEqual(api.match("GET", f"/projects/{project}/tests")[0].name, "tests")
        with self.assertRaises(api.Refused):
            api.perform(api.READS["tests"], ctx, {"project": "nobody/nothing"})


if __name__ == "__main__":
    unittest.main()
