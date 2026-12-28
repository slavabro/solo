"""The endings module of the runtime (factory_runtime/endings): its core is the one shared base any layer may import
(contract.SHARED_CORE), and nothing else of it or of another module is; its copied suite holds a product's own source;
support's redaction is the core's."""

import dataclasses
import unittest
from pathlib import Path

import factory_runtime
from factory_runtime.endings.core import model
from factory_runtime.endings.testing.conformance import Case, SourceContract
from factory_runtime.support.core import evidence
from factory_runtime.testing import contract

from tests.test_module_contract import build


class TheContract(unittest.TestCase):
    CLEAN = {"a/__init__.py": "", "a/core/__init__.py": "", "a/core/m.py": "import json\n",
             "endings/__init__.py": "", "endings/core/__init__.py": "", "endings/core/model.py": "import re\n",
             "endings/testing/__init__.py": "", "endings/testing/conformance.py": "import unittest\n"}

    def test_the_real_package_follows_it(self):
        self.assertEqual(contract.check(Path(factory_runtime.__file__).parent), [])

    def test_any_layer_may_import_the_shared_core(self):
        for line in ("from factory_runtime.endings.core import model\n",
                     "from factory_runtime.endings.core.model import Ending\n", "import factory_runtime.endings.core\n"):
            with self.subTest(line):
                self.assertEqual(contract.check(build({**self.CLEAN, "a/core/m.py": line})), [])

    def test_nothing_else_of_it_nor_another_modules_core_is_shared(self):
        for line in ("from factory_runtime.endings.testing import conformance\n",
                     "from factory_runtime.endings import bindings\n"):
            with self.subTest(line):
                self.assertTrue(contract.check(build({**self.CLEAN, "a/core/m.py": line})))
        other = {**self.CLEAN, "b/__init__.py": "", "b/core/__init__.py": "", "b/core/n.py": "import json\n",
                 "a/core/m.py": "from factory_runtime.b.core import n\n"}
        self.assertTrue(contract.check(build(other)))


@dataclasses.dataclass(frozen=True)
class Fact:
    job: str
    lines: int
    words: str = ""
    evidence: str = ""


class JobSource:
    """A product's own source of endings, kept in memory: what the copied suite holds any source to."""

    id = "job"
    kinds = ("job.failed",)

    def ending(self, fact: Fact) -> model.Ending:
        said = model.Quote.of(fact.words, "command", lambda t: "\n".join(t.splitlines()[:fact.lines]), contract_home())
        return model.Ending("job.failed", "world", {"job": fact.job}, said, Path(fact.evidence).name if fact.evidence
                            else "")

    def requote(self, e: model.Ending, kept: str, lines: int) -> model.Quote | None:
        return model.Quote.of(kept, "command", lambda t: "\n".join(t.splitlines()[:lines]), contract_home())


def contract_home() -> str:
    return str(Path.home())


CATALOGUE = model.Catalogue([{
    "class": {"world": {"whose": "something outside the change"}},
    "tone": {"failed": {"mark": "✕", "word": "Failed"}},
    "source": {"command": {"label": "What the command said"}},
    "kind": [{"id": model.FALLBACK, "source": "command", "names": ["step"], "tone": "failed",
              "says": "{step} ended badly."},
             {"id": "job.failed", "source": "command", "names": ["job"], "classes": ["world"], "tone": "failed",
              "quotes": True, "says": "The job {job} failed because of {whose}."}]}])


class AProductsSource(SourceContract, unittest.TestCase):
    core, source, catalogue = model, JobSource(), CATALOGUE
    cases = (Case("failed", Fact("nightly", 20, "the disk is full"), "job.failed", "world", {"job": "nightly"},
                  "the disk is full", lambda f, w: dataclasses.replace(f, words=w),
                  lambda f, p: dataclasses.replace(f, evidence=p), "the disk is full"),)


class SupportsRedaction(unittest.TestCase):
    SAID = ("token=abc123 and more", "Authorization: Bearer eyJhbGciOi.payload", "push https://user:pa55@github.com/o/r",
            "key ghp_abcdefghijklmnop used", '"api_key": "sk-abcdefghijklmnopqrst"', "12 tokens were used",
            '{"token": "abc", "password": "pw"}', "AWS_SECRET_ACCESS_KEY=abc", "nothing secret here", "a" * 100_000)

    def test_support_redacts_as_the_core_does(self):
        for said in self.SAID:
            with self.subTest(said[:30]):
                self.assertEqual(evidence.redact(said), model.redact(said))
        self.assertEqual(evidence.HIDDEN, model.HIDDEN)


if __name__ == "__main__":
    unittest.main()
