"""The engine's API document (#926): rendered from the table's own answer by sfactory/apidoc.py, and shown by
`factory doc show api` from the engine's table on the current build, never from a file.
Run: python3 -m unittest tests.test_apidoc"""

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import apidoc, cli, engine as factory_engine  # noqa: E402


def field(name: str, says: str, required: bool = True) -> dict:
    return {"name": name, "says": says, "required": required}


# a table as GET /api/v1/ answers it, two topics in the order the table gives them
TABLE = {
    "api": 1,
    "topics": [{"id": "runs", "says": "flow runs and steering them"}, {"id": "api", "says": "this table itself"}],
    "reads": [{"name": "runs", "topic": "runs", "method": "GET", "path": "/api/v1/runs", "says": "every flow run",
               "scope": "read", "desk": False, "options": [field("kind", "only runs of this kind", False)],
               "answer": {"many": True, "keys": [field("id", "the run's id")]},
               "example": {"cli": "factory engine get /runs kind=waiting", "path": "/api/v1/runs",
                           "values": {"kind": "waiting"}}},
              {"name": "routes", "topic": "api", "method": "GET", "path": "/api/v1/", "says": "this table",
               "scope": "read", "desk": False, "options": [],
               "answer": {"many": False, "keys": [field("reads", "each read")]},
               "example": {"cli": "factory engine get /", "path": "/api/v1/", "values": {}}}],
    "actions": [{"name": "flow-stop", "topic": "runs", "method": "POST", "path": "/api/v1/runs/stop",
                 "says": "end an open run", "scope": "act", "preview": True, "fields": [field("run", "the run's id")],
                 "example": {"cli": "factory engine do flow-stop run=r-1", "path": "/api/v1/runs/stop",
                             "values": {"run": "r-1"}}}],
    "streams": [{"name": "live", "topic": "api", "method": "GET", "path": "/api/v1/live", "says": "the live stream",
                 "scope": "read"}],
}


class TheDocumentIsTheTable(unittest.TestCase):
    def test_render_groups_each_entry_under_its_topic(self):
        text = apidoc.render(TABLE)
        runs, api = text.index("## runs"), text.index("## api")
        self.assertLess(runs, api, "the topics in the table's order")
        in_runs, in_api = text[runs:api], text[api:]
        self.assertIn("### `runs`: GET /api/v1/runs", in_runs)
        self.assertIn("| `kind` | no | only runs of this kind |", in_runs)
        self.assertIn("| Option | Required | What it is |", in_runs)
        self.assertIn("a list of items with these keys", in_runs)
        self.assertIn("| Key | Always there | What it is |", in_runs, "an answer's key is there or not, never sent")
        self.assertNotIn("| Key | Required |", text)
        self.assertIn("| `id` | yes | the run's id |", in_runs)
        self.assertIn("| Field | Required | What it is |", in_runs)
        self.assertIn("    factory engine get /runs kind=waiting", in_runs)
        self.assertIn("### `flow-stop`: POST /api/v1/runs/stop", in_runs)
        self.assertIn("It previews first", in_runs)
        self.assertIn("| `run` | yes | the run's id |", in_runs)
        self.assertIn("    factory engine do flow-stop run=r-1", in_runs)
        self.assertIn("### `routes`: GET /api/v1/", in_api)
        self.assertIn("Options:\n\nNone.", in_api)
        self.assertNotIn("a list of items", in_api)
        self.assertIn("### stream `live`: GET /api/v1/live", in_api)
        self.assertNotIn("\x1b[", text, "no colour: a document, never a terminal's")

    def test_doc_show_api_prints_the_engine_table_and_its_refusal(self):
        def shown(answer: object) -> tuple[int, str, str]:
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(factory_engine, "get", return_value=answer) as asked, \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.doc_show("api")
            asked.assert_called_once_with("/")
            return code, out.getvalue(), err.getvalue()

        self.assertEqual(shown({"api": 1, "data": TABLE}), (0, apidoc.render(TABLE) + "\n", ""))
        code, out, err = shown({"api": 1, "error": {"code": "refused", "message": "the table said no"}})
        self.assertEqual((code, out), (1, ""))
        self.assertIn("the table said no", err)
        # no engine installed: the engine's own "not installed" exit, its message and exit 1
        said = "factory engine: not installed; run `factory engine install --repo PATH`"
        with mock.patch.object(factory_engine, "get", side_effect=SystemExit(said)), \
                self.assertRaises(SystemExit) as caught:
            cli.doc_show("api")
        self.assertEqual(caught.exception.code, said)  # Python prints it and exits 1
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(cli.doc_show("no-such-document"), 1)
        self.assertIn("api", err.getvalue().split("there are ", 1)[1])


if __name__ == "__main__":
    unittest.main()
