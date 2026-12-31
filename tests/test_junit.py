"""JUnit XML reports (sfactory/junit.py), as the tools a project runs write them: the counts, each failure by name with
its first line, a skipped and an errored case, and what it cannot read named, never counted as no tests.
Run: python3 -m unittest discover -s tests -p 'test_junit.py'"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import junit  # noqa: E402

# Pants writes one file per test file, as pytest's --junitxml does: <testsuites> with one <testsuite>
PANTS = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" errors="1" failures="1" skipped="1" tests="4" time="1.5">
<testcase classname="tests.test_flow.Plan" name="test_one" time="0.25"/>
<testcase classname="tests.test_flow.Plan" name="test_two" time="0.5"><failure message="AssertionError: 1 != 2&#10;second line">Traceback ...</failure></testcase>
<testcase classname="tests.test_flow.Plan" name="test_three" time="0.25"><error message="">

KeyError: 'x'
</error></testcase>
<testcase classname="tests.test_flow.Plan" name="test_four" time="0.5"><skipped message="not here"/></testcase>
</testsuite></testsuites>
"""
# jest-junit: <testsuites> holding several <testsuite>, the failure's text in the element, no message
JEST = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites name="jest tests" tests="3" failures="1" errors="0" time="2.0">
  <testsuite name="sum" tests="2" failures="1" time="1.0">
    <testcase classname="sum adds" name="sum adds" time="0.5"></testcase>
    <testcase classname="sum subtracts" name="sum subtracts" time="0.5"><failure>Error: expected 1 to be 2
    at Object.&lt;anonymous&gt;</failure></testcase>
  </testsuite>
  <testsuite name="mul" tests="1" time="1.0">
    <testcase classname="mul" name="mul twice" time="1"/>
  </testsuite>
</testsuites>
"""
# go-junit-report: a bare <testsuite> root, a time it could not measure
GO = """<testsuite tests="2" failures="0" time="0.010" name="example.com/pkg">
  <testcase classname="pkg" name="TestA" time="0.010"></testcase>
  <testcase classname="pkg" name="TestB" time="n/a"></testcase>
</testsuite>
"""


class Read(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def write(self, name: str, text: str) -> None:
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def test_a_pants_report_counts_failures_and_errors_as_failed_and_names_each_with_its_first_line(self):
        self.write("tests.test_flow.xml", PANTS)
        got = junit.read(self.folder)
        self.assertEqual((got.tests, got.failed, got.skipped, got.seconds), (4, 2, 1, 1.5))
        self.assertEqual(got.failures, (junit.Failed("tests.test_flow.Plan.test_two", "AssertionError: 1 != 2"),
                                        junit.Failed("tests.test_flow.Plan.test_three", "KeyError: 'x'")))
        self.assertEqual(got.unread, ())

    def test_reports_under_the_folder_are_summed_over_every_file_and_suite(self):
        self.write("js/jest.xml", JEST)
        self.write("go/report.xml", GO)
        got = junit.read(self.folder)
        self.assertEqual((got.tests, got.failed, got.skipped), (5, 1, 0))
        self.assertAlmostEqual(got.seconds, 0.5 + 0.5 + 1 + 0.01)  # an unreadable time counts as none
        self.assertEqual(got.failures, (junit.Failed("sum subtracts.sum subtracts", "Error: expected 1 to be 2"),))

    def test_no_folder_or_no_report_is_none_never_zero_tests(self):
        self.assertIsNone(junit.read(self.folder / "absent"))
        self.write("notes.txt", "not a report")
        self.assertIsNone(junit.read(self.folder))

    def test_a_file_it_cannot_read_and_one_of_another_root_are_named_beside_what_it_read(self):
        self.write("good.xml", GO)
        self.write("broken.xml", "<testsuite><testcase")
        self.write("deep/other.xml", "<coverage line-rate='1'/>")
        got = junit.read(self.folder)
        self.assertEqual(got.tests, 2)
        self.assertEqual(got.unread, ("broken.xml", "deep/other.xml"))

    def test_only_unreadable_files_are_a_report_of_none_run_that_names_them(self):
        self.write("broken.xml", "<")
        got = junit.read(self.folder)
        self.assertEqual((got.tests, got.unread), (0, ("broken.xml",)))


if __name__ == "__main__":
    unittest.main()
