"""The live hub's contract on the fakes (factory_runtime/live/testing/conformance.py), and the core's own edges."""

import unittest

from factory_runtime.live.core.model import Answer, ReadKey, strip, version_of
from factory_runtime.live.testing.conformance import HubContract, TickerContract
from factory_runtime.live.testing.fakes import FakeTicker


class HubOnFakesTest(HubContract, unittest.TestCase):
    pass


class FakeTickerTest(TickerContract, unittest.TestCase):
    def make_ticker(self):
        return FakeTicker()

    def run_until(self, ticker, calls, want):
        ticker.advance(self.interval * want)
        self.assertEqual(calls[0], want)

    def after_cancel(self, ticker, calls):
        was = calls[0]
        ticker.advance(self.interval * 3)
        self.assertEqual(calls[0], was)


class ModelTest(unittest.TestCase):
    def test_strip_drops_a_clock_field_at_any_depth(self):
        value = {"a": 1, "at": 2, "rows": [{"v": 1, "at": 3}, {"v": 2, "deep": {"at": 4}}]}
        self.assertEqual(strip(value, frozenset({"at"})), {"a": 1, "rows": [{"v": 1}, {"v": 2, "deep": {}}]})

    def test_strip_matches_a_dotted_clock_field_by_where_it_sits(self):
        value = {"read_at": 1, "feed": {"read_at": 2}, "rows": [{"reading": {"read_at": 3, "stale": False}}]}
        self.assertEqual(strip(value, frozenset({"reading.read_at"})),
                         {"read_at": 1, "feed": {"read_at": 2}, "rows": [{"reading": {"stale": False}}]})

    def test_the_version_ignores_clock_fields_and_key_order(self):
        clock = frozenset({"at"})
        self.assertEqual(version_of(Answer({"a": 1, "b": 2, "at": 1}), clock),
                         version_of(Answer({"b": 2, "a": 1, "at": 9}), clock))
        self.assertNotEqual(version_of(Answer(1), clock), version_of(Answer(1, stale=True), clock))

    def test_a_key_keeps_a_scope_with_the_separator(self):
        key = ReadKey.parse("flow.usage:p|7:x")
        self.assertEqual((key.kind, key.scope, str(key)), ("flow.usage", "p|7:x", "flow.usage:p|7:x"))


if __name__ == "__main__":
    unittest.main()
