"""The record of how a step or run ended and its catalogue of sentences (sfactory/endings.py, endings.toml): the codec,
the catalogue's rules, the sentence rules, redaction, and the runtime's copies of the core and its suite.
Run: python3 -m unittest discover -s tests"""

from __future__ import annotations

import re
import string
import sys
import tomllib
import unittest
from pathlib import Path

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import causes, endings, endingsources, runlog, status  # noqa: E402
from sfactory.ui import detail  # noqa: E402

PLUGIN = ROOT / "plugins" / "factory" / "sfactory"
RUNTIME = ROOT / "runtime" / "factory_runtime" / "endings"
TABLE = tomllib.loads(endingsources.HERE.read_text())
HOME = "/Users/someone"


def keep(text: str) -> str:
    return text


def full() -> endings.Ending:
    inner = endings.Ending("check.failed", causes.CHANGE, {"step": "Verify", "check": "tests"},
                           endings.Quote("2 tests failed", "command"), "verify-output.txt")
    return endings.Ending("flow.inner", causes.CHANGE, {"step": "Ship", "flow": "Release"},
                          endings.Quote("it broke", "command"), "ship-output.txt", (inner,))


def minimal() -> dict:
    """The smallest catalogue table that loads: a class, a tone, a source and the two kinds the core needs."""
    return {"class": {"change": {"whose": "the change itself"}}, "tone": {"failed": {"mark": "✕", "word": "Failed"}},
            "source": {"command": {"label": "What the command said"}},
            "kind": [{"id": endings.FALLBACK, "source": "command", "names": ["step"], "tone": "failed",
                      "says": "{step} ended badly."},
                     {"id": "x.done", "source": "command", "names": ["step"], "classes": ["change"],
                      "tone": "failed", "says": "{step} broke: {whose}."}]}


class Codec(unittest.TestCase):
    def test_every_field_round_trips_also_included(self):
        e = full()
        self.assertEqual(endings.decode(endings.encode(e)), e)
        self.assertTrue(endings.encode(e).startswith('{"ending": 1'))

    def test_what_crosses_a_workflow_drops_only_the_quotes(self):
        e = full()
        crossed = endings.of_plain(endings.plain(e, quote=False))
        self.assertEqual((crossed.kind, crossed.cls, dict(crossed.names), crossed.evidence),
                         (e.kind, e.cls, dict(e.names), e.evidence))
        self.assertIsNone(crossed.said)
        self.assertIsNone(crossed.also[0].said)
        self.assertEqual(crossed.also[0].kind, "check.failed")

    def test_text_that_is_not_an_envelope_decodes_to_none(self):
        for text in ("", "the tests failed", "{}", '{"kind": "x"}', '{"ending": 1', "[1, 2]", '{"ending": 1}'):
            with self.subTest(text):
                self.assertIsNone(endings.decode(text))

    def test_a_row_from_before_reads_as_legacy_with_its_words_redacted_bounded_and_home_as_tilde(self):
        said = f"failed in {HOME}/repo/x.py with token=abc123\n" + "\n".join(f"line {n}" for n in range(50))
        e = endings.legacy(said, causes.WORLD, {"step": "Build"}, lambda t: "\n".join(t.splitlines()[:3]), HOME)
        self.assertEqual((e.kind, e.cls, e.said.by), (endings.LEGACY, causes.WORLD, "recorded"))
        self.assertEqual(e.said.text.splitlines(), [f"failed in ~/repo/x.py with token={endings.HIDDEN}", "line 0",
                                                    "line 1"])


class TheCatalogue(unittest.TestCase):
    def test_the_file_loads_and_every_entry_is_whole(self):
        cat = endingsources.catalogue(Path(""))
        self.assertIn(endings.LEGACY, cat.entries)
        self.assertIn(endings.FALLBACK, cat.entries)
        for entry in cat.entries.values():
            with self.subTest(entry.id):
                self.assertIn(entry.tone, cat.tone)
                self.assertIn(entry.source, cat.source)
                self.assertTrue(entry.sample or not entry.names, "every entry has a sample")
                self.assertLessEqual(set(entry.names), set(entry.sample) | {"whose"})
                sentence, fell_back, _ = cat.sentence(endingsources.sample(cat, entry))
                self.assertFalse(fell_back)
                self.assertNotIn("{", sentence)

    def test_a_kind_not_in_the_catalogue_is_the_fallback_never_an_error(self):
        cat = endingsources.catalogue(Path(""))
        sentence, fell_back, complete = cat.sentence(endings.Ending("no.such", "", {"step": "Build"}))
        self.assertEqual((sentence, fell_back, complete), ("Build ended badly, and how was not recorded.", True, False))

    def test_a_broken_table_says_what_is_wrong(self):
        def broken(change) -> dict:
            table = minimal()
            change(table)
            return table

        cases = {
            "declared twice": lambda t: t["kind"].append(dict(t["kind"][1])),
            "does not declare": lambda t: t["kind"][1].update(says="{step} broke on {branch}."),
            "optional names need": lambda t: t["kind"][1].update(optional=["check"]),
            "unknown classes": lambda t: t["kind"][1].update(classes=["weather"]),
            "unknown tone": lambda t: t["kind"][1].update(tone="loud"),
        }
        endings.Catalogue([minimal()])
        for said, change in cases.items():
            with self.subTest(said), self.assertRaisesRegex(endings.CatalogueError, said):
                endings.Catalogue([broken(change)])

    def test_a_second_table_may_reword_a_kind_and_change_nothing_else_of_it(self):
        reworded = endings.Catalogue([minimal(), {"kind": [{"id": "x.done", "says": "{step} did not go through."}]}])
        self.assertEqual(reworded.sentence(endings.Ending("x.done", causes.CHANGE, {"step": "Build"}))[0],
                         "Build did not go through.")
        self.assertEqual(reworded.entries["x.done"].tone, "failed")
        for field, value in (("source", "agent"), ("names", ["step", "branch"]), ("tone", "failed")):
            with self.subTest(field), self.assertRaisesRegex(endings.CatalogueError, "may change only"):
                endings.Catalogue([minimal(), {"kind": [{"id": "x.done", field: value}]}])

    def test_a_project_file_is_checked_by_the_same_loader(self):
        with self.assertRaises(endings.CatalogueError):
            endingsources.check('[[kind]]\nid = "check.failed"\nsource = "agent"\n')
        with self.assertRaises(endings.CatalogueError):
            endingsources.check("[[kind]\n")
        cat = endingsources.check('[[kind]]\nid = "deploy.held"\nsource = "command"\nnames = ["step"]\n'
                                  'tone = "stopped"\nsays = "{step} waits for the deploy window."\n'
                                  'sample = { step = "Ship" }\n')
        self.assertEqual(cat.sentence(endings.Ending("deploy.held", "", {"step": "Ship"}))[0],
                         "Ship waits for the deploy window.")


class Sentences(unittest.TestCase):
    """No path, backtick, exit code, error class name or banned word in any sentence the catalogue can say."""

    BANNED = TABLE["rules"]["banned"]
    SHAPES = (re.compile(r"/"), re.compile(r"`"), re.compile(r"\bexit \d"), re.compile(r"\w+(Error|Failed|Interrupted)\b"))

    def said(self) -> dict[str, str]:
        cat = endingsources.catalogue(Path(""))
        found = {}
        for entry in cat.entries.values():
            found[f"{entry.id} says"] = entry.says
            if entry.says_without:
                found[f"{entry.id} says_without"] = entry.says_without
            found[f"{entry.id} sample"] = cat.sentence(endingsources.sample(cat, entry), when=lambda iso: "02:10")[0]
        found.update({f"next.{k}": v for k, v in cat.next.items()})
        found.update({f"do.{k}": v for k, v in cat.do.items()})
        return found

    def test_no_sentence_holds_a_path_a_command_an_exit_code_or_an_error_class(self):
        for where, words in self.said().items():
            for shape in self.SHAPES:
                with self.subTest(where=where, shape=shape.pattern):
                    self.assertIsNone(shape.search(words), words)

    def test_no_sentence_holds_a_banned_word(self):
        for where, words in self.said().items():
            for word in self.BANNED:  # by word boundary: "because" holds no "cause"; a word written with a capital
                # is a label, matched as written ("Lost", the engine's label; "taken as lost" is plain words)
                flags = 0 if word != word.lower() else re.I
                with self.subTest(where=where, word=word):
                    self.assertIsNone(re.search(rf"\b{re.escape(word)}\b", words, flags), words)

    def test_every_hole_is_a_declared_name(self):
        for raw in TABLE["kind"]:
            declared = {*raw.get("names", ()), *raw.get("optional", ()), "whose"}
            for words in filter(None, (raw["says"], raw.get("says_without", ""))):
                holes = {n for _, n, _, _ in string.Formatter().parse(words) if n}
                with self.subTest(raw["id"]):
                    self.assertLessEqual(holes, declared)

    def test_a_time_is_said_through_when(self):
        cat = endingsources.catalogue(Path(""))
        e = endings.Ending("engine.slept", "", {"step": "Build", "from": "2026-12-21T00:10:00+00:00",
                                                 "to": "2026-12-21T05:40:00+00:00"})
        pinned = {"2026-12-21T00:10:00+00:00": "02:10", "2026-12-21T05:40:00+00:00": "07:40"}
        self.assertEqual(cat.sentence(e, when=pinned.__getitem__)[0],
                         "The machine slept from 02:10 to 07:40 while Build ran, so it was cut short.")


class WhatAFaceDraws(unittest.TestCase):
    """What the catalogue gives every face agrees with how a page draws it, and says every result it may be handed."""

    CAT = endingsources.catalogue(Path(""))

    def test_a_step_row_and_its_callout_carry_one_shape_and_one_tone(self):
        """A row's mark and the callout's head are the one status of the tone (ui/detail.py ENDING_MARKS): its glyph
        is the catalogue's mark (the terminal's), its tone the callout's edge."""
        for tone, (mark, word) in self.CAT.tone.items():
            with self.subTest(tone):
                shown = status.STATUSES[detail.ENDING_MARKS[tone]]
                self.assertEqual(mark, shown.glyph)
                self.assertEqual(detail.ENDING_TONES[tone], shown.tone)
                told = self.CAT.told(endings.Ending(next(e.id for e in self.CAT.entries.values() if e.tone == tone),
                                                    names={"step": "Build"}))
                row, callout = detail.ending_mark(told), detail.ending(told)
                self.assertIn(row, callout)  # the very mark, shape, tone and word, in both

    def test_every_result_a_run_or_step_can_hold_has_its_words(self):
        """What came next names the run's result in words: every result the run log holds has them, and one the
        catalogue does not name is never formatted (no "The run ok.")."""
        for result in ("ok", "approved", "changes", "rejected", *runlog.ENDED_BADLY, "stopped", "refused"):
            with self.subTest(result):
                self.assertIn(result, self.CAT.result)
        e = endings.Ending("check.failed", causes.CHANGE, {"step": "Build"})
        self.assertEqual(self.CAT.told(e, endings.Next("ended", result="no such result")).next, "")

    def test_what_rode_along_is_shown_folded_and_never_in_the_sentence(self):
        """The session a revision ran in and what the step asked a person ride as names (endings.NOTES): the part
        shows them folded, the terminal after the rest, and the sentence never holds them."""
        e = endingsources.compose([endings.Ending("check.failed", causes.CHANGE, {"step": "Build"},
                                                  endings.Quote("2 tests failed", "command"))],
                                  session="resumed the plan step's session", asked="asked “which file?”, answered “a.md”")
        assert e is not None
        told = self.CAT.told(e)
        self.assertEqual(told.notes, ("resumed the plan step's session", "asked “which file?”, answered “a.md”"))
        self.assertNotIn("session", told.sentence)
        self.assertEqual(told.text().splitlines()[-2:], list(told.notes))
        html = detail.ending(told)
        self.assertIn("How it ran", html)
        self.assertIn("resumed the plan step&#x27;s session", html)

    def test_the_engines_own_classes_are_the_class_words(self):
        self.assertEqual((endings.WORLD, endings.CONTRACT), (causes.WORLD, causes.CONTRACT))


class Redaction(unittest.TestCase):
    CASES = {  # the shared fixture: runtime/tests/test_endings_module.py reads the same through evidence.redact
        "token=abc123 and more": f"token={endings.HIDDEN} and more",
        "Authorization: Bearer eyJhbGciOi.payload": f"Authorization: Bearer {endings.HIDDEN}",
        "push https://user:pa55@github.com/o/r": f"push https://{endings.HIDDEN}@github.com/o/r",
        "key ghp_abcdefghijklmnop used": f"key {endings.HIDDEN} used",
        '"api_key": "sk-abcdefghijklmnopqrst"': f'"api_key": "{endings.HIDDEN}"',
        "nothing secret here": "nothing secret here",
    }

    def test_a_credential_in_the_words_is_hidden_in_the_quote(self):
        for said, shown in self.CASES.items():
            with self.subTest(said):
                self.assertEqual(endings.redact(said), shown)
                quote = endings.Quote.of(said, "command", keep)
                assert quote is not None
                self.assertEqual(quote.text, shown)

    def test_the_home_folder_is_written_as_tilde(self):
        self.assertEqual(endings.redact(f"open {HOME}/repo/a.py", HOME), "open ~/repo/a.py")
        self.assertEqual(endings.redact(f"open {HOME}/repo/a.py", HOME + "/"), "open ~/repo/a.py")

    def test_redaction_comes_before_the_bound(self):
        quote = endings.Quote.of("token=" + "x" * 50, "command", lambda t: t[:12])
        assert quote is not None
        self.assertNotIn("xxxx", quote.text)

    def test_a_long_word_is_tried_only_where_a_pattern_can_start(self):
        """Redaction stays one pass over a long line by its patterns' shape, never by a clock: each starts with a
        literal, a word boundary or a look-behind, so no pattern is tried again at every letter of a long word, and
        the name pattern is tried only where a name starts."""
        anchored = re.compile(r"^(\\b|\(\?<[=!]|[A-Za-z]|[a-z]\[)")
        for pattern in (*endings._SECRETS, endings._NAMED):
            with self.subTest(pattern.pattern):
                self.assertRegex(pattern.pattern, anchored)
        self.assertTrue(endings._NAMED.pattern.startswith(r"(?<![\w.-])"))
        self.assertEqual(endings.redact("a" * 10_000), "a" * 10_000)  # nothing in it is a secret


class RuntimeCopies(unittest.TestCase):
    """The runtime carries the core and the suite as byte-identical copies (a product installs the runtime without the
    plugin): one owner, the plugin's file, and this check."""

    def test_the_runtime_copies_equal_the_plugin_files(self):
        for source, copy in ((PLUGIN / "endings.py", RUNTIME / "core" / "model.py"),
                             (PLUGIN / "endingscontract.py", RUNTIME / "testing" / "conformance.py")):
            with self.subTest(copy.name):
                self.assertEqual(copy.read_bytes(), source.read_bytes(),
                                 f"{copy.relative_to(ROOT)} differs from its source: "
                                 f"cp {source.relative_to(ROOT)} {copy.relative_to(ROOT)}")


if __name__ == "__main__":
    unittest.main()
