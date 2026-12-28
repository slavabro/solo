"""The real failures (tests/fixtures/endings/real_failures.json): the steps that ended badly from 20 to 27 Dec, one row
frozen per shape with how many rows had it. Each row's facts, through its adapter, give the kind and the sentence the
design's table expects; its recorded text reads as `ending.legacy` without error, the home folder as `~`.
Run: python3 -m unittest discover -s tests"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import causes, endings, endingsources as es  # noqa: E402

FROZEN = json.loads((Path(__file__).parent / "fixtures" / "endings" / "real_failures.json").read_text())
SOURCES = {"check": (es.CheckSource, es.CheckFact), "step": (es.StepSource, es.StepFact),
           "agent": (es.AgentSource, es.AgentFact), "engine": (es.EngineSource, es.EngineFact),
           "flow": (es.FlowSource, es.RunFact)}
CAT = es.catalogue(Path(""))


class RealFailures(unittest.TestCase):
    def test_the_frozen_rows_are_the_115_steps_of_the_week(self):
        self.assertEqual((FROZEN["total"], sum(r["rows"] for r in FROZEN["rows"])), (115, 115))

    def test_each_rows_facts_give_its_kind_and_sentence(self):
        for row in FROZEN["rows"]:
            source, fact = SOURCES[row["source"]]
            with self.subTest(row["shape"]):
                e = source().ending(fact(**row["fact"]))
                sentence, fell_back, complete = CAT.sentence(e)
                self.assertEqual((e.kind, sentence, fell_back), (row["kind"], row["sentence"], False))
                self.assertTrue(complete or not CAT.entries[e.kind].quotes)

    def test_each_recorded_text_reads_as_legacy(self):
        home = "/Users/someone"
        for row in FROZEN["rows"]:
            with self.subTest(row["shape"]):
                said = row["today"].replace("~/", home + "/")  # as it was stored, with the home folder written out
                e = endings.legacy(said, causes.class_of(row["cause"]), {"step": row["step"], "result": row["result"]},
                                   es.shorten_to(20, ""), home)
                told = CAT.told(e)
                self.assertEqual(told.kind, endings.LEGACY)
                self.assertTrue(told.sentence.endswith(
                    "this was written before endings were recorded, shown as it was kept."))
                self.assertNotIn(home + "/", told.quote)
                self.assertEqual(bool(told.quote), bool(row["today"].strip()))


if __name__ == "__main__":
    unittest.main()
