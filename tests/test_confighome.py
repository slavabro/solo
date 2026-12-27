"""sfactory/confighome.py: every setting has one home, `code` (`.factory.toml` on the default branch, by PR) or `factory`
(`<dir>/settings.toml` on the config branch, live); the loader refuses a setting in the other home's file, naming its
home, and ignores a factory setting left in `.factory.toml` once the project has moved; the reference names each key's
home as the registry does."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "plugins" / "factory"))

from sfactory import config, confighome  # noqa: E402

REFERENCE = REPO / "docs" / "factory-toml.md"
HEADING = "## Where each setting lives"


def reference_homes() -> dict[str, str]:
    """Each setting the reference's table names, with the home its row gives (by the home's label)."""
    text = REFERENCE.read_text()
    assert HEADING in text, f"{REFERENCE} has no `{HEADING}` table"
    part = text.split(HEADING, 1)[1].split("\n## ", 1)[0]
    by_label = {label: where for where, label in confighome.LABELS.items()}
    out: dict[str, str] = {}
    for line in part.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 3 or not cells[0].startswith("`["):
            continue
        section = cells[0].strip("`[]")
        keys = re.findall(r"`([^`]+)`", cells[1])
        for name in ([f"{section}.{k}" for k in keys] or [section]):
            out[name] = by_label.get(cells[2], f"no such home: {cells[2]}")
    return out


class EveryKeyHasAHome(unittest.TestCase):
    def test_every_declared_setting_has_a_home_and_a_made_up_one_has_none(self):
        homes = config.declared()
        self.assertEqual([n for n, h in homes.items() if h not in (confighome.CODE, confighome.FACTORY)], [])
        self.assertIsNone(confighome.home(("nonsense", "key")))
        self.assertEqual(homes["verify.commands"], confighome.CODE)
        self.assertEqual(homes["limits.window"], confighome.FACTORY)

    def test_the_reference_names_every_declared_setting_with_the_registrys_home_and_no_other(self):
        named = reference_homes()
        declared = config.declared()
        self.assertEqual(sorted(set(declared) - set(named)), [], "declared but not in the reference's table")
        wrong = {n: h for n, h in named.items() if confighome.home(tuple(n.split("."))) != h}
        self.assertEqual(wrong, {}, "the reference names a setting the registry lacks or puts elsewhere")


class BranchStates(unittest.TestCase):
    """The one rule for a config branch's trouble (confighome.branch_state), which the writer and every face follow by
    its kind, never by its words."""

    def test_each_kind_follows_from_the_facts_and_carries_its_refusals_heading_and_consequence(self):
        seen = "c" * 40
        cases = {  # (here, origin has it, the code says it moved) -> kind, saves refused, reads refused
            (seen, False, True): (confighome.LOST, True, False),
            (seen, False, None): (confighome.LOST, True, False),
            ("", False, True): (confighome.ABSENT, True, True),
            ("", True, True): (confighome.ABSENT, True, True),
            (seen, True, False): (confighome.UNMARKED, False, False),
        }
        for facts, (kind, saves, reads) in cases.items():
            with self.subTest(facts):
                state = confighome.branch_state(*facts)
                assert state is not None
                self.assertEqual((state.kind, state.saves_refused, state.reads_refused), (kind, saves, reads))
                shown = state.shown()
                self.assertEqual((shown["kind"], shown["heading"], shown["words"]), (kind, state.heading, state.words))
                self.assertEqual(shown["said"], f"{state.words}. {state.consequence}.")
                self.assertEqual("refused" in state.consequence, saves)  # the words say what the writer does
                self.assertEqual(state.heading == "Branch lost", saves)
                self.assertEqual((shown["saves_refused"], shown["reads_refused"]), (saves, reads))
        self.assertEqual(confighome.branch_state(seen, False, True).words, confighome.lost(seen))
        self.assertEqual(confighome.branch_state("", False, True).words, confighome.lost())
        self.assertEqual(confighome.branch_state(seen, True, False).words, confighome.unmarked())
        for facts in ((seen, True, True), (seen, True, None), ("", False, False), ("", False, None)):
            self.assertIsNone(confighome.branch_state(*facts), facts)  # in step, or a project that never moved

    def test_a_reader_refuses_exactly_when_the_rule_says_reads_are_refused(self):
        moved = '[repo]\nconfig = "factory/config"\n'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for code in (moved, "", None):
                for here in (True, False):
                    with self.subTest(code=code, here=here):
                        says = None if code is None else confighome.marked(config.tomllib.loads(code))
                        state = confighome.read_state(here, says)
                        writers = [confighome.branch_state("c" * 40 if here else "", has, says) for has in (True, False)]
                        refused = state is not None and state.reads_refused
                        self.assertTrue(all(refused == (w is not None and w.reads_refused) for w in writers))
                        read = lambda: config.parse_pair(root, code, root / config.CONFIG_NAME, "o/r",
                                                         settings="" if here else None)
                        if refused:
                            with self.assertRaises(config.ConfigError) as caught:
                                read()
                            self.assertEqual(str(caught.exception), state.words)
                        else:
                            read()
                        self.assertEqual(refused, code == moved and not here)  # the moved project with no branch


class Refusals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def parse(self, code: str, settings: str | None) -> config.Config:
        return config.parse(self.root, code, self.root / config.CONFIG_NAME, "o/r", settings=settings)

    def test_verify_in_the_branch_file_is_refused_naming_its_home_word_for_word(self):
        with self.assertRaises(config.ConfigError) as caught:
            self.parse("", '[verify]\ncommands = ["make ci"]\n')
        self.assertEqual(str(caught.exception),
                         "verify.commands is in .factory/settings.toml on factory/config, which holds how the factory "
                         "works here; it is what the code needs, so it belongs in .factory.toml and changes by a PR to "
                         "the default branch")

    def test_a_repo_config_naming_anything_but_the_config_branch_is_refused_naming_the_one_value(self):
        """A typo would read as "not moved", the silent default the marker exists to end: so it is refused."""
        for value in ("elsewhere", "factory/confg"):
            with self.subTest(value=value), self.assertRaises(config.ConfigError) as caught:
                self.parse(f'[repo]\nconfig = "{value}"\n', None)
            self.assertIn(f'repo.config must be "{confighome.BRANCH}"', str(caught.exception))
            self.assertIn(repr(value), str(caught.exception))
        self.assertEqual(self.parse(f'[repo]\nconfig = "{confighome.BRANCH}"\n', "").repo_config, confighome.BRANCH)

    def test_a_section_that_splits_has_a_home_per_path(self):
        self.assertEqual(confighome.home(("deploy", "record")), confighome.CODE)
        self.assertEqual(confighome.home(("deploy", "environments", "prod", "gate")), confighome.FACTORY)
        self.assertEqual(confighome.home(("deploy", "environments", "prod", "health")), confighome.CODE)
        self.assertEqual(confighome.home(("sdlc", "dir")), confighome.CODE)
        self.assertEqual(confighome.home(("sdlc", "model")), confighome.FACTORY)
        table = {"deploy": {"environments": {"prod": {"gate": "approve", "health": "/health"}}}}
        self.assertEqual(confighome.misplaced(table, confighome.FACTORY),
                         [("deploy.environments.prod.health", confighome.CODE)])
        with self.assertRaises(config.ConfigError) as caught:
            self.parse("", '[deploy.environments.prod]\ngate = "approve"\nhealth = "/health"\n')
        self.assertIn("deploy.environments.prod.health is in", str(caught.exception))
        self.assertIn("changes by a PR to the default branch", str(caught.exception))

    def test_a_factory_key_left_in_the_code_file_is_ignored_once_moved_and_read_before(self):
        code = "[limits]\nwindow = 7\n[verify]\ncommands = [\"make test\"]\n"
        before = self.parse(code, None)
        self.assertEqual((before.limits.window, before.strays), (7, ()))
        after = self.parse(code, "[limits]\nwindow = 30\n")
        self.assertEqual((after.limits.window, after.verify, after.strays), (30, ["make test"], ("limits.window",)))
        defaulted = self.parse(code, "")  # moved, the branch has no settings file yet: the default, not the stray
        self.assertEqual((defaulted.limits.window, defaulted.strays), (config.Limits().window, ("limits.window",)))


if __name__ == "__main__":
    unittest.main()
