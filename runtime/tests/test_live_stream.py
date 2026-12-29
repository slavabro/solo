"""The live module's stream binding: SSE framing, `stream()` through a real hub, and the thread ticker's contract.
Nothing sleeps: a test waits on an event, with its own bound as the limit."""

import json
import threading
import unittest

from factory_runtime.live.bindings import sse, threaded
from factory_runtime.live.core.hub import Hub
from factory_runtime.live.core.model import Answer, Beat, Push, ReadKey, Still, UnknownRead
from factory_runtime.live.testing.conformance import WAIT_LIMIT, TickerContract, spec_of
from factory_runtime.live.testing.fakes import FakeClock, FakeProducer, FakeTicker


class FramingTest(unittest.TestCase):
    def test_a_push_and_a_beat(self):
        push = sse.frame(Push("per:a", "v1", {"n": 1}, as_of=5.0)).decode()
        self.assertTrue(push.startswith("id: v1\nevent: read\ndata: ") and push.endswith("\n\n"))
        self.assertEqual(json.loads(push.split("data: ", 1)[1])["value"], {"n": 1})
        beat = sse.frame(Beat(60.0, 30.0, 7.0)).decode()
        self.assertEqual(beat, 'event: beat\ndata: {"bound": 60.0, "every": 30.0, "at": 7.0}\n\n')

    def test_a_still_names_its_key_version_and_new_times_and_no_id(self):
        still = sse.frame(Still("per:a", "v1", 5.0, 9.0)).decode()
        self.assertEqual(still, 'event: still\ndata: {"key": "per:a", "version": "v1", "as_of": 5.0, "stale_at": 9.0}\n\n')

    def test_seen_keeps_keys_with_a_colon_and_ignores_one_with_no_version(self):
        self.assertEqual(sse.parse_seen(["flow.usage:p|7@abc", "plain", "x@", "@v", "per:a@1@2"]),
                         {"flow.usage:p|7": "abc", "per:a@1": "2"})

    def test_a_stream_resumes_when_its_client_says_so_or_names_the_last_push_never_by_its_versions(self):
        drawn = {"read": ["plain"], "seen": ["plain@v1"]}
        self.assertEqual([sse.resumed(drawn), sse.resumed({**drawn, "resume": ["1"]}), sse.resumed(drawn, "v1"),
                          sse.resumed({**drawn, "resume": ["0"]})], [False, True, True, False])


class StreamTest(unittest.TestCase):
    def setUp(self):
        self.producer = FakeProducer()
        self.hub = Hub(spec_of, self.producer, FakeTicker(), FakeClock(), lambda: 60.0)

    def test_an_unknown_read_raises_from_stream_itself(self):
        with self.assertRaises(UnknownRead):
            threaded.stream(self.hub, ["nothing"], {})
        self.assertEqual(self.hub.measures().viewers, 0)

    def test_a_publish_yields_a_frame_and_closing_leaves_the_hub(self):
        chunks = threaded.stream(self.hub, ["plain"], {})
        self.assertTrue(next(chunks).startswith(b"event: beat"))
        got: list[bytes] = []
        reader = threading.Thread(target=lambda: got.append(next(chunks)))
        reader.start()
        self.hub.publish(ReadKey("plain"), Answer({"n": 1}))
        reader.join(WAIT_LIMIT)
        self.assertEqual(len(got), 1)
        self.assertIn(b"event: read", got[0])
        chunks.close()
        self.assertEqual(self.hub.measures().viewers, 0)

    def test_closing_a_stream_never_read_leaves_the_hub(self):
        threaded.stream(self.hub, ["plain"], {}).close()
        self.assertEqual(self.hub.measures().viewers, 0)

    def test_a_stream_waiting_for_its_next_frame_ends_when_the_hub_closes(self):
        """Nothing written and no beat due (the clock never moves): the stream's own wait ends at the hub's close, not at
        a write to a client that has gone."""
        chunks = threaded.stream(self.hub, ["plain"], {})
        self.assertTrue(next(chunks).startswith(b"event: beat"))
        got: list[bytes] = []
        reader = threading.Thread(target=lambda: got.extend(chunks))
        reader.start()
        self.hub.close()
        reader.join(WAIT_LIMIT)
        self.assertFalse(reader.is_alive())
        self.assertEqual((got, self.hub.measures().viewers), ([], 0))

    def test_a_stream_opened_after_the_hub_closed_ends_at_once(self):
        """A request accepted before its server stopped that subscribes after the close: no frame, no wait."""
        self.hub.close()
        self.assertEqual((list(threaded.stream(self.hub, ["plain"], {})), self.hub.measures().viewers), ([], 0))


class ThreadTickerTest(TickerContract, unittest.TestCase):
    interval = 0.01  # the shortest a test waits between calls: the contract counts calls, never times them

    def setUp(self):
        self.event = threading.Event()

    def called(self):
        self.event.set()

    def make_ticker(self):
        return threaded.ThreadTicker()

    def run_until(self, ticker, calls, want):
        while calls[0] < want:
            self.assertTrue(self.event.wait(WAIT_LIMIT), "the ticker never called")
            self.event.clear()

    def after_cancel(self, ticker, calls):
        # the proof: every ticker thread has ended, so nothing is left that could call again
        for thread in [t for t in threading.enumerate() if t.name == threaded.ThreadTicker.NAME]:
            thread.join(WAIT_LIMIT)
            self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
