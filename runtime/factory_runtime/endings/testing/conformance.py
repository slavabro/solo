"""The suite every source adapter passes (engineering rules §2: the generic interface and its contract tests before the
first implementation). A subclass is a `unittest.TestCase` that sets `core` (the endings module: `sfactory.endings`, or
`factory_runtime.endings.core.model` for a product), `source`, `catalogue` and `cases`, with this as a mixin. It imports
nothing from its own package, so these bytes are also `factory_runtime/endings/testing/conformance.py`
(tests/test_endings.py holds them equal). A case holds a fact, what it must give, the words inside it, how to make the
same fact with other words, and how to place its evidence elsewhere."""

from __future__ import annotations

import unittest
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    _Contract = unittest.TestCase
else:
    _Contract = object

SECRET = "ghp_" + "a1b2c3d4e5f6a7b8c9d0e1f2"
HOME = str(Path.home())


@dataclass(frozen=True)
class Case:
    name: str
    fact: Any
    kind: str
    cls: str
    names: Mapping[str, str]
    words: str
    reword: Callable[[Any, str], Any]
    place: Callable[[Any, str], Any] | None = None  # the same fact with its evidence at this path; None: it has none
    kept: str = ""  # the kept evidence's text the case's words are in, in the source's own format


class SourceContract(_Contract):
    core: ModuleType
    source: Any  # a core.Source
    catalogue: Any  # a core.Catalogue
    cases: tuple[Case, ...]

    def test_every_case_gives_the_kind_class_and_names_its_code_holds(self) -> None:
        for case in self.cases:
            with self.subTest(case.name):
                got = self.source.ending(case.fact)
                self.assertEqual((got.kind, got.cls), (case.kind, case.cls))
                self.assertEqual({k: got.names[k] for k in case.names}, dict(case.names))

    def test_every_kind_it_declares_is_in_the_catalogue_and_renders(self) -> None:
        for kind in self.source.kinds:
            self.assertIn(kind, self.catalogue.entries)
        for case in self.cases:
            _, fell_back, complete = self.catalogue.sentence(self.source.ending(case.fact))
            self.assertFalse(fell_back, case.name)
            self.assertTrue(complete, case.name)

    def test_the_kind_never_depends_on_the_words(self) -> None:
        for case in self.cases:
            with self.subTest(case.name):
                a, b = self.source.ending(case.fact), self.source.ending(case.reword(case.fact, "anything else entirely"))
                self.assertEqual((a.kind, a.cls, dict(a.names)), (b.kind, b.cls, dict(b.names)))

    def test_its_words_are_the_sources_verbatim_redacted_and_the_home_folder_is_tilde(self) -> None:
        for case in self.cases:
            if not case.words:
                continue
            with self.subTest(case.name):
                got = self.source.ending(case.reword(case.fact, f"{case.words} {SECRET} {HOME}/kept/out.md"))
                self.assertIsNotNone(got.said)
                assert got.said is not None
                self.assertNotIn(SECRET, got.said.text)
                self.assertNotIn(HOME + "/", got.said.text)
                self.assertIn("~/kept/out.md", got.said.text)
                self.assertIn(case.words.strip().splitlines()[0], got.said.text)

    def test_its_evidence_is_a_name_never_a_path(self) -> None:
        for case in self.cases:
            if case.place is None:
                continue
            with self.subTest(case.name):
                got = self.source.ending(case.place(case.fact, f"{HOME}/state/outputs/run/build.agent.md"))
                self.assertEqual(got.evidence, "build.agent.md")

    def test_its_words_come_back_from_the_kept_evidence(self) -> None:
        for case in self.cases:
            if not case.kept:
                continue
            with self.subTest(case.name):
                made = self.source.ending(case.fact)
                bare = self.core.of_plain(self.core.plain(made, quote=False))
                self.assertIsNone(bare.said)
                self.assertEqual(self.source.requote(bare, case.kept, case.fact.lines), made.said)

    def test_it_never_raises_on_empty_or_odd_words(self) -> None:
        for case in self.cases:
            for words in ("", "\x00\n\n", "x" * 100_000):
                self.source.ending(case.reword(case.fact, words))
