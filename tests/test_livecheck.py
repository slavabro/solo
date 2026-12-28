"""sfactory/livecheck.py (`factory live check`): no page code polls on its own timer or opens a stream of its own."""

from __future__ import annotations

import contextlib
import fnmatch
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import config, livecheck  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class LiveCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def files(self, texts: dict[str, str]) -> list[str]:
        for rel, text in texts.items():
            path = self.tmp / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        return list(texts)

    def test_a_timer_and_a_stream_in_a_page_file_are_found(self):
        files = self.files({
            "web/poll.js": "const t = setInterval(load, 5000);\n",
            "web/later.js": "setTimeout(() => fetch('/x'), 10);\n",
            "web/query.js": "useQuery({queryKey: ['x'], refetchInterval: 1000});\n",
            "web/stream.js": "const s = new EventSource('/s');\n",
            "web/socket.js": "const w = new WebSocket(url);\n",
            "web/views.py": "return Response(media_type='text/event-stream')\n",
            "web/calm.js": "setTimeout(close, 10);\nfetch('/once');\n",
        })
        found = livecheck.scan(self.tmp, livecheck.LiveSettings(pages=("web/*",)), files)
        named = {line.split(":")[0]: line for line in found}
        self.assertEqual(set(named), {"web/poll.js", "web/later.js", "web/query.js", "web/stream.js",
                                      "web/socket.js", "web/views.py"})
        self.assertIn("names a timer", named["web/poll.js"])
        self.assertIn("names its own stream", named["web/stream.js"])
        self.assertTrue(named["web/poll.js"].startswith("web/poll.js:1: "))
        self.assertIn("[live.exempt]", named["web/poll.js"])

    def test_an_exempt_file_and_a_file_outside_the_pages_are_not_read(self):
        files = self.files({
            "web/chat.js": "const s = new EventSource('/reply');\n",
            "web/old/poll.js": "setInterval(load, 5000);\n",
            "tools/poll.js": "setInterval(load, 5000);\n",
        })
        settings = livecheck.LiveSettings(pages=("web/**",), exempt={"web/chat.js": "the chat reply: a reply, not a read",
                                                                      "web/old/*": "being removed"})
        self.assertEqual(livecheck.scan(self.tmp, settings, files), [])

    def test_a_repo_without_the_section_is_not_checked(self):
        self.assertFalse(livecheck.parse(None, "x").on)
        self.assertEqual(livecheck.check(self.tmp, livecheck.LiveSettings()), 0)

    def test_each_settings_error_names_the_file_and_the_fix(self):
        for raw, says in (([], "must be a table"),
                          ({"page": []}, "has no key page"),
                          ({"pages": "web/*"}, "list of globs"),
                          ({"pages": [1]}, "list of globs"),
                          ({"pages": [], "exempt": {"a.js": ""}}, "why it may"),
                          ({"pages": [], "exempt": ["a.js"]}, "why it may")):
            with self.subTest(raw=raw), self.assertRaises(livecheck.LiveSettingsError) as caught:
                livecheck.parse(raw, "repo/.factory.toml")
            self.assertIn("repo/.factory.toml", str(caught.exception))
            self.assertIn(says, str(caught.exception))
        parsed = livecheck.parse({"pages": ["a/*.py"], "exempt": {"a/b.py": "why"}}, "x")
        self.assertEqual((parsed.pages, parsed.exempt, parsed.on), (("a/*.py",), {"a/b.py": "why"}, True))


class ThisRepoTest(unittest.TestCase):
    def test_the_factory_s_pages_stay_current_through_the_live_module_and_only_the_server_is_exempt(self):
        settings = config.load(ROOT).live
        self.assertTrue(settings.on)
        self.assertEqual(list(settings.exempt), ["engine/engine/desk/server.py"])  # it serves the stream
        pages = [p for p in livecheck.tracked(ROOT) if p.endswith(".py")
                 and p.startswith(("engine/engine/desk/", "plugins/factory/sfactory/ui/"))]
        unread = [p for p in pages if p not in settings.exempt
                  and not any(fnmatch.fnmatch(p, g) for g in settings.pages)]
        self.assertEqual(unread, [])  # every Desk module and UI part is page code, a new one too
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = livecheck.check(ROOT, settings)
        self.assertEqual((code, out.getvalue()), (0, ""))


if __name__ == "__main__":
    unittest.main()
