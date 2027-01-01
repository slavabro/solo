"""The one table of reads and actions, served as /api/v1 and run by the CLI (engine/api.py, docs/designs/platform.md)."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
import re
import sys
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import unittest
from unittest import mock

from engine import actions, api, backlog, cli, ops, tokens
from engine import settings as settings_mod
from engine.desk import pages
from engine.factory import causes as factory_causes, install, topics as factory_topics
from engine.readings import READERS, Reader, Reading, Readings
from tests import STATE
from tests.test_desk import Isolated, Served
from tests.test_flows_desk import Fixture

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_runlog import write_run  # noqa: E402 — runs written at given times (tests/test_runlog.py)


class TableTest(unittest.TestCase):
    def test_every_desk_change_is_in_the_table_and_every_confirmed_one_previews(self):
        self.assertEqual(set(pages.ACTIONS) - set(api.ACTIONS), set())  # the Desk can't do what the API can't
        self.assertEqual({a for a in pages.CONFIRM if api.ACTIONS[a].preview is None}, set())
        for a in api.ACTIONS.values():
            self.assertTrue(a.says and a.path.startswith("/"), a.name)

    def test_pause_and_unpause_are_actions_of_the_one_table_offered_on_the_desk_with_the_note_on_pause(self):
        pause, unpause = api.ACTIONS["flow-pause"], api.ACTIONS["flow-unpause"]
        self.assertEqual([(f.name, f.required) for f in pause.fields], [("run", True), ("note", False)])
        self.assertEqual([f.name for f in unpause.fields], ["run"])
        self.assertIsNotNone(pause.preview)  # a pause is previewed first, as every confirmed change
        self.assertLessEqual({"flow-pause", "flow-unpause"}, set(pages.ACTIONS))  # the Desk offers both
        self.assertLessEqual({"flow-pause", "flow-unpause"}, set(pages.CONFIRM))

    def test_the_watch_is_a_read_that_answers_still_at_the_faces_bound_and_no_other_read_does(self):
        self.assertEqual(api.READS["flow-watch"].still, {"state": "still"})
        self.assertEqual([r.name for r in api.READS.values() if r.still is not None], ["flow-watch"])
        self.assertEqual(api.READS["waits"].settings, (api.setting("waits.*"),))

    def test_every_change_the_service_makes_has_an_action(self):
        import inspect
        source = inspect.getsource(api)
        internal = {"set_current",  # a step of `factory engine upgrade` (the deploy action runs the whole of it)
                    "log_action"}  # what every action does, not one of its own
        changes = {name for name, f in vars(ops).items() if inspect.isfunction(f) and f.__module__ == ops.__name__
                   and not name.startswith("_") and "who" in inspect.signature(f).parameters} - internal
        self.assertEqual({n for n in changes if not re.search(rf"\bops\.{n}\b", source)}, set())
        tasks = {name for name, f in vars(backlog).items() if inspect.isfunction(f)
                 and f.__module__ == backlog.__name__ and not name.startswith("_")
                 and "who" in inspect.signature(f).parameters}
        self.assertEqual(tasks, {"poke", "settings_save"})
        self.assertEqual({n for n in tasks if not re.search(rf"\bbacklog\.{n}\b", source)}, set())
        acts = {name for name, f in vars(actions).items() if inspect.isfunction(f)
                and f.__module__ == actions.__name__ and "who" in inspect.signature(f).parameters}
        self.assertEqual(acts, {"act", "act_flow_projects"})
        self.assertEqual({n for n in acts if not re.search(rf"\bactions\.{n}\b", source)}, set())

    def test_paths_take_any_forges_ids_and_previews_have_their_own(self):
        entry, values, preview = api.match("GET", "/projects/git.example.com/team/sub/app/ci")
        self.assertEqual((entry.name, values, preview), ("ci", {"project": "git.example.com/team/sub/app"}, False))
        entry, values, preview = api.match("POST", "/projects/acme/app/ci/use/preview")
        self.assertEqual((entry.name, values["project"], preview), ("ci-use", "acme/app", True))
        self.assertIsNone(api.match("GET", "/projects/../etc/ci"))
        self.assertIsNone(api.match("POST", "/engine/spend/off/preview"))  # it says what it does: no preview

    def test_one_encoder_for_every_value(self):
        r = Reading({"a": (1, 2)}, time.time() - 5, "", 0, Reader("t", "GitHub", fresh=60, bound=540))
        out = api.encode(r)
        self.assertEqual(out["value"], {"a": [1, 2]})
        self.assertEqual((out["reading"]["source"], out["reading"]["stale"]), ("GitHub", False))
        self.assertEqual(api.encode(ops.Change("t", "desk", "spend", "x", 1, 2))["who"], "desk")


class ScheduleNoteTest(unittest.TestCase):
    def test_a_pause_keeps_the_persons_note_whole(self):
        """Why a schedule is paused, in the person's words: kept as they wrote it, never cut at a count."""
        said = "the staging database is being moved, " * 40
        ctx = api.Ctx(mock.Mock(), "cli", lambda op: op(None))
        with mock.patch.object(ops, "ci_projects", return_value=[(Path("/r"), "local/web")]), \
                mock.patch.object(ops, "pause", lambda client, settings, sid, note, who: note):
            got = api._schedule(True)(ctx, {"schedule": "schedule/local/web/flow-nightly", "note": f"  {said}  "})
        self.assertEqual(got, said.strip())


class JsonFieldsTest(unittest.TestCase):
    def test_a_json_body_becomes_fields_without_guessing(self):
        self.assertEqual(api.fields_of({"box-1": False, "box-2": True, "note": None, "n": 3, "s": "x"}),
                         {"box-1": "", "box-2": "on", "n": "3", "s": "x"})  # false is an unticked box, not "False"
        with self.assertRaises(api.Refused):
            api.fields_of({"order": ["pool", "hosted"]})

    def test_a_long_list_is_paged_never_cut(self):
        """Values E: a read pages through every item, newest first (`per` and `page`); none is out of reach."""
        items = list(range(1, 451))
        self.assertEqual(api._paged(items, {}), items[:100])  # the list's default page (listview.Spec.per)
        self.assertEqual(api._paged(items, {"per": "200", "page": "3"}), items[400:])
        self.assertEqual(api._paged(items, {"per": "200", "page": "4"}), [])
        for wrong in ({"per": "0"}, {"page": "-1"}, {"per": "many"}):
            with self.assertRaises(api.Refused):
                api._paged(items, wrong)

    def test_a_page_reads_its_list_only_as_far_as_it_reaches(self):
        """A reader that yields as it reads (newest first) costs the page asked for, however long the list."""
        reached: list[int] = []

        def items():
            for n in range(1, 10_001):
                reached.append(n)
                yield n

        self.assertEqual(api._paged(items(), {"per": "10", "page": "2"}), list(range(11, 21)))
        self.assertEqual(len(reached), 20)

    def test_a_window_is_every_record_unless_one_is_asked_for_and_a_wrong_one_is_refused(self):
        self.assertEqual([api._window(p) for p in ({}, {"days": ""}, {"days": "all"}, {"days": "40000"})],
                         [None, None, None, 40000])  # no ceiling: the window is the asker's
        for wrong in ("0", "-3", "soon"):
            with self.assertRaises(api.Refused):
                api._window({"days": wrong})

    def test_a_setting_typed_in_the_flow_picker_reaches_its_project_even_when_both_hold_dots(self):
        _, _, _, _, said = api._ticks({"flow_id": "land-pr", "set.git.example.com/team/app.ci.gate": "build",
                                       "set.local/api.verify": "make test", "set.local/api.nope": "x"})
        self.assertEqual(said, {("git.example.com/team/app", "ci.gate"): "build", ("local/api", "verify"): "make test"})


class ServedApiTest(unittest.TestCase, Isolated, Served):
    def setUp(self):
        base = self.isolate(self)
        os.environ["FACTORY_ENGINE_STATE"] = str(base / "state")
        self.addCleanup(os.environ.__setitem__, "FACTORY_ENGINE_STATE", STATE)  # back to the tests' own
        install.SETTINGS.write_text('repos = []\ntime_zone = "UTC"\nserver_port = 1\nmachine = "home-mbp"\n')
        self.settings = settings_mod.load()
        self.serve(self)
        self.read = tokens.make(self.settings, "laptop", "read", "person")
        self.act = tokens.make(self.settings, "script", "act", "script")

    def call(self, method: str, path: str, token: str | None, body: dict | None = None, key: str = ""):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        if key:
            headers["Idempotency-Key"] = key
        if body is not None:
            headers["Content-Type"] = "application/json"
        status, got, text = self.get(path, method=method, cookie="", headers=headers,
                                     body=json.dumps(body).encode() if body is not None else b"")
        return status, got, json.loads(text) if text else None

    def test_how_many_a_list_shows_is_an_engine_setting_like_the_others(self):
        """Values area 10, group E: `glance` is read and changed with the engine's other settings (engine-set), in
        every face; a wrong value is refused and nothing is written."""
        status, _, out = self.call("POST", "/api/v1/engine/settings", self.act, {"glance": "0"})
        self.assertNotEqual(status, 200)
        self.assertNotIn("glance", install.settings())
        status, _, out = self.call("POST", "/api/v1/engine/settings", self.act, {"glance": "6"})
        self.assertEqual(status, 200, out)
        self.assertEqual(settings_mod.load().glance, 6)
        status, _, out = self.call("POST", "/api/v1/engine/settings", self.act, {"glance": ""})
        self.assertEqual((status, settings_mod.load().glance), (200, 4))  # empty: back to its default

    def test_a_watch_says_still_at_the_faces_bound_and_is_refused_with_the_engine_off(self):
        """The watch's long poll: when the face's bound passes before the run moves, it answers `still` (200), which
        the CLI says as a line to watch again; any other read at its bound is a 504; with no engine answering, 503."""
        from engine.desk import server as desk_server
        from engine.factory import runlog

        run = runlog.start("local/demo", "/repo", "demo", who="cli").id
        status, _, out = self.call("GET", f"/api/v1/runs/{run}/watch", self.read)
        self.assertEqual((status, out["error"]["code"]), (503, "engine-down"))  # no engine answering here: refused

        def bound_passed(desk: Any, settings: Any, op: Any, *a: Any) -> Any:
            raise TimeoutError
        with mock.patch.object(desk_server.Desk, "on_engine", bound_passed):
            status, _, out = self.call("GET", f"/api/v1/runs/{run}/watch", self.read)
            self.assertEqual((status, out["data"]), (200, {"state": "still"}))
            status, _, out = self.call("GET", "/api/v1/engine/feeds", self.read)
            self.assertEqual((status, out["error"]["code"]), (504, "timeout"))
        self.assertEqual(cli.watch_words({"run": "run-1", "state": "still"}), "run run-1: still working; watch it again")

    def test_a_token_is_needed_and_its_scope_decides(self):
        status, headers, out = self.call("GET", "/api/v1/machines", None)
        self.assertEqual((status, out["error"]["code"]), (401, "unauthorized"))
        self.assertEqual(headers["www-authenticate"], "Bearer")
        self.assertEqual(self.call("GET", "/api/v1/machines", "sft_wrong")[0], 401)
        status, _, out = self.call("GET", "/api/v1/machines", self.read)
        self.assertEqual((status, [m["id"] for m in out["data"]]), (200, ["home-mbp"]))
        status, _, out = self.call("POST", "/api/v1/engine/spend/off", self.read, {})
        self.assertEqual((status, out["error"]["code"]), (403, "forbidden"))  # a read token reads only

    def test_an_action_is_logged_as_its_token_and_a_retry_never_acts_twice(self):
        status, _, out = self.call("POST", "/api/v1/engine/spend/off", self.act, {}, key="k-1")
        self.assertEqual((status, out["data"]["who"]), (200, "token:script"))
        status, headers, again = self.call("POST", "/api/v1/engine/spend/off", self.act, {}, key="k-1")
        self.assertEqual((status, headers.get("idempotent-replay"), again), (200, "true", out))
        self.assertEqual(len([c for c in ops.read_actions(self.settings) if c.action == "spend"]), 1)
        self.assertEqual(self.call("POST", "/api/v1/machines/set", self.act, {"machine": "home-mbp"}, key="k-1")[0],
                         409)  # one key, one request

    def test_a_run_read_names_each_steps_kept_files_and_one_reads_as_text(self):
        """What a step kept (the tiers' per-case table, a result file) is read here, as the Desk's /kept shows it: by a
        name the run's record lists, never a path."""
        from engine.factory import outputs as factory_outputs, runlog as factory_runlog
        run = factory_runlog.start("local/demo", "/tmp/demo", "fix")
        factory_runlog.output_begin(run.id, 1, "verify", 1, "")
        out = factory_outputs.folder(run.id, "verify", 1)
        (out / "evals").mkdir(parents=True)
        (out / "tiers.md").write_text("| case | result |\n|---|---|\n| a | pass |\n")
        (out / "evals" / "aggregate-result.json").write_text('{"cases": []}')
        factory_runlog.output_end(run.id, 1, kept=factory_outputs.kept(out))
        status, _, got = self.call("GET", f"/api/v1/runs/{run.id}", self.read)
        self.assertEqual((status, [k["name"] for k in got["data"]["outputs"][0]["kept"]]),
                         (200, ["evals/aggregate-result.json", "tiers.md"]))
        status, _, got = self.call("GET", f"/api/v1/runs/{run.id}/kept/1?name=tiers.md", self.read)
        self.assertEqual((status, got["data"]["text"]), (200, "| case | result |\n|---|---|\n| a | pass |\n"))
        status, _, got = self.call("GET", f"/api/v1/runs/{run.id}/kept/1?name=evals/aggregate-result.json", self.read)
        self.assertEqual(got["data"]["text"], '{"cases": []}')
        status, _, got = self.call("GET", f"/api/v1/runs/{run.id}/kept/1?name=tiers.md&offset=2&limit=1", self.read)
        self.assertEqual((got["data"]["text"], got["data"]["lines"], got["data"]["next_offset"]),
                         ("|---|---|\n", 3, 3))  # a page of it, and where the next one starts
        status, _, got = self.call("GET", f"/api/v1/runs/{run.id}/kept/1?name=tiers.md&offset=3", self.read)
        self.assertEqual((got["data"]["text"], got["data"]["next_offset"]), ("| a | pass |\n", 0))  # 0: no more
        status, _, got = self.call("GET", f"/api/v1/runs/{run.id}/kept/1?name=../../runs.db", self.read)
        self.assertEqual((status, got["error"]["code"]), (404, "not-found"))

    def test_a_preview_changes_nothing_and_the_table_describes_itself(self):
        status, _, out = self.call("POST", "/api/v1/engine/spend/on/preview", self.read, {})
        self.assertEqual((status, out["data"]["unattended"]["after"]), (200, True))
        self.assertEqual(ops.read_actions(self.settings), [])
        status, _, out = self.call("GET", "/api/v1/", self.read)
        names = {a["name"] for a in out["data"]["actions"]}
        self.assertTrue({"spend-on", "ci-use", "fleet-set"} <= names)
        status, _, out = self.call("GET", "/api/v1/nowhere", self.read)
        self.assertEqual((status, out["error"]["code"]), (404, "not-found"))
        status, _, out = self.call("POST", "/api/v1/machines/set", self.act, {"machine": "nowhere", "label": "x"})
        self.assertEqual(status, 400)
        self.assertIn("no machine", out["error"]["message"])
        # #926: one topic's entries, or one entry, over HTTP
        status, _, out = self.call("GET", "/api/v1/?topic=runs", self.read)
        self.assertEqual(status, 200)
        every = [*out["data"]["reads"], *out["data"]["actions"], *out["data"]["streams"]]
        self.assertTrue(every)
        self.assertEqual({e["topic"] for e in every}, {"runs"})
        self.assertEqual([t["id"] for t in out["data"]["topics"]], ["runs"])
        status, _, out = self.call("GET", "/api/v1/?entry=spend-on", self.read)
        self.assertEqual((status, [a["name"] for a in out["data"]["actions"]], out["data"]["reads"]),
                         (200, ["spend-on"], []))
        # a read given an option it does not take is refused by name
        status, _, out = self.call("GET", "/api/v1/runs?nonsense=1", self.read)
        self.assertEqual((status, out["error"]["code"]), (400, "unknown-option"))
        self.assertIn("nonsense", out["error"]["message"])
        # a read whose handler asks for an option it does not declare is the table's bug: 500, never a refusal
        hidden = api.Read("hidden", "/hidden-for-the-test", "asks for what it does not declare",
                          lambda ctx, p: p.get("hidden"), topic=factory_topics.TABLE, options=(), answer=(),
                          example=api.Example.of())
        with mock.patch.dict(api.READS, {hidden.name: hidden}), \
                mock.patch.object(api, "_READ_PATTERNS", [(hidden, api._pattern(hidden.path)), *api._READ_PATTERNS]):
            status, _, out = self.call("GET", "/api/v1/hidden-for-the-test", self.read)
        self.assertEqual((status, out["error"]["code"]), (500, "failed"))

    def test_the_deploy_source_is_set_through_the_one_action_and_a_bad_value_changes_nothing(self):
        path = "/api/v1/engine/deploy-source"
        status, _, out = self.call("POST", path + "/preview", self.read, {"from": "checkout"})
        self.assertEqual((status, "as it is" in out["data"]["deploy source"]["after"]), (200, True))
        self.assertFalse(install.DEPLOY_SOURCE.exists())  # a preview writes nothing
        status, _, out = self.call("POST", path, self.act, {"from": "checkout", "path": "~/Dev/x"})
        self.assertEqual((status, out["data"]["action"], out["data"]["who"]), (200, "deploy-source-setting", "token:script"))
        self.assertEqual((install.deploy_source_config().source, install.deploy_source_config().path),
                         ("checkout", "~/Dev/x"))
        status, _, out = self.call("POST", path, self.act, {"from": "ftp"})
        self.assertEqual(status, 400)
        self.assertIn("one of origin, checkout", out["error"]["message"])
        self.assertEqual(install.deploy_source_config().source, "checkout")  # refused: nothing written
        self.assertEqual(self.call("POST", path, self.act, {})[0], 400)  # asking for nothing is a mistake
        self.call("POST", path, self.act, {"from": "", "path": ""})  # empty: back to the defaults
        self.assertFalse(install.DEPLOY_SOURCE.exists())

    def test_how_many_run_at_once_is_read_and_set_through_the_one_action_and_empty_is_the_default(self):
        status, _, out = self.call("GET", "/api/v1/engine/at-once", self.read)
        got = {c["count"]["key"]: c for c in out["data"]}
        self.assertEqual((status, got["local"]["chosen"], got["local"]["value"]), (200, False, os.cpu_count() or 1))
        self.assertEqual((got["temporal"]["value"], got["temporal"]["count"]["derived"]), (None, "every one that is planned"))
        path = "/api/v1/engine/at-once"
        status, _, out = self.call("POST", path + "/preview", self.read, {"local": "3"})
        self.assertEqual((status, out["data"]["Work on this machine"]["after"]), (200, "3"))
        self.assertEqual(settings_mod.load().at_once.local, os.cpu_count() or 1)  # a preview writes nothing
        status, _, out = self.call("POST", path, self.act, {"local": "3", "max_parallel": "5"})
        self.assertEqual((status, out["data"]["action"], out["data"]["who"]), (200, "at-once-setting", "token:script"))
        self.assertEqual((settings_mod.load().at_once.local, settings_mod.load().max_parallel), (3, 5))
        for bad in ({"local": "0"}, {"local": "many"}, {"nowhere": "3"}, {}):
            self.assertEqual(self.call("POST", path, self.act, bad)[0], 400, bad)
        self.assertEqual(settings_mod.load().at_once.local, 3)  # refused: nothing written
        self.call("POST", path, self.act, {"local": "", "max_parallel": ""})  # empty: back to the derived defaults
        self.assertEqual(settings_mod.load().at_once.local, os.cpu_count() or 1)
        self.assertNotIn("at_once", install.settings())
        out = io.StringIO()  # the CLI: the same counts, set through the same service
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.cmd_at_once(self.settings, cli.parser().parse_args(["at-once", "set", "streams=2"])), 0)
            cli.cmd_at_once(self.settings, cli.parser().parse_args(["at-once"]))
        self.assertEqual(settings_mod.load().at_once.streams, 2)
        self.assertIn("default: this machine's cores", out.getvalue())

    def test_a_feeds_intervals_are_set_through_the_one_action_with_a_preview_that_writes_nothing(self):
        path = "/api/v1/engine/feeds/set"
        body = {"feed": "machine/delivery", "pull_seconds": "20"}
        status, _, out = self.call("POST", path + "/preview", self.read, body)
        self.assertEqual((status, out["data"]["pull seconds"]["after"]), (200, 20))
        self.assertEqual(settings_mod.load().feeds, {})  # a preview writes nothing
        status, _, out = self.call("POST", path, self.act, body)
        self.assertEqual((status, out["data"]["action"], out["data"]["who"]), (200, "feed-setting", "token:script"))
        self.assertEqual(settings_mod.load().feeds, {"machine/delivery": {"pull_seconds": 20}})
        for bad in ({"feed": "machine/delivery", "pull_seconds": "0"}, {"feed": "machine/delivery"},
                    {"feed": "nowhere", "pull_seconds": "30"}, {"feed": "machine/delivery", "pull_seconds": "soon"}):
            self.assertEqual(self.call("POST", path, self.act, bad)[0], 400, bad)
        self.assertEqual(settings_mod.load().feeds, {"machine/delivery": {"pull_seconds": 20}})  # refused: nothing written
        self.assertEqual(self.call("GET", "/api/v1/engine/feeds", self.read)[0], 503)  # no engine answering here: said

    def test_how_fresh_each_reading_is_kept_is_read_and_set_through_the_one_table(self):
        status, _, out = self.call("GET", "/api/v1/engine/readings", self.read, None)
        self.assertEqual(status, 200)
        rows = {r["kind"]: r for r in out["data"]}
        self.assertEqual(set(rows), set(READERS))
        self.assertEqual(rows["github.ci"]["fresh_seconds"], READERS["github.ci"].fresh)
        path = "/api/v1/engine/readings/set"
        body = {"kind": "github.ci", "fresh_seconds": "120"}
        status, _, out = self.call("POST", path + "/preview", self.read, body)
        self.assertEqual((status, settings_mod.load().readings), (200, {}))  # a preview writes nothing
        status, _, out = self.call("POST", path, self.act, body)
        self.assertEqual((status, out["data"]["action"]), (200, "reading-setting"))
        self.assertEqual(settings_mod.load().readings, {"github.ci": {"fresh_seconds": 120}})
        for bad in ({"kind": "github.ci", "fresh_seconds": "0"}, {"kind": "nothing", "fresh_seconds": "30"},
                    {"kind": "github.ci", "fresh_seconds": "soon"}, {"kind": "github.ci"}):
            self.assertEqual(self.call("POST", path, self.act, bad)[0], 400, bad)
        status, _, out = self.call("GET", "/api/v1/engine/readings", self.read, None)
        self.assertEqual({r["kind"]: r["fresh_seconds"] for r in out["data"]}["github.ci"], 120)  # in force at once
        status, _, out = self.call("POST", "/api/v1/engine/readings/again", self.act, {})
        self.assertEqual((status, out["data"]["tried_again"]), (200, 0))  # nothing failed: nothing to try again
    def test_the_engines_settings_are_set_through_the_one_action_checked_and_previewed(self):
        """engine.toml's own keys (api.ENGINE_SET: not those with an action of their own, nor the fleet's identity):
        each typed by its default, an empty one back to its default, a field that holds left out, the Desk's address
        check refused before anything is written; the deploy source is read back as its values."""
        self.assertNotIn("machine", api.ENGINE_SET)
        self.assertNotIn("repos", api.ENGINE_SET)
        self.assertNotIn("max_parallel", api.ENGINE_SET)  # how many at once: at-once-set
        self.assertIn("world_pause_seconds", api.ENGINE_SET)
        path = "/api/v1/engine/settings"
        status, _, out = self.call("POST", path + "/preview", self.read, {"world_pause_seconds": "3", "listen": "127.0.0.1:9000"})
        self.assertEqual(status, 200)
        self.assertEqual({r["what"]: r["after"] for r in out["data"]["changes"]},
                         {"world_pause_seconds": "3", "listen": "127.0.0.1:9000 (once the engine restarts)"})
        self.assertNotIn("world_pause_seconds", install.settings())  # a preview writes nothing
        status, _, out = self.call("POST", path, self.act, {"world_pause_seconds": "3", "discuss_in": "terminal"})
        self.assertEqual((status, out["data"]["action"]), (200, "engine-setting"))
        self.assertEqual(out["data"]["after"], {"world_pause_seconds": "3"})  # discuss_in said what holds: left out
        self.assertEqual(settings_mod.load().world_pause_seconds, 3)
        for bad, said in (({"world_pause_seconds": "-1"}, "whole number"), ({"world_pause_seconds": "many"}, "whole number"),
                          ({"listen": "0.0.0.0:8245"}, "public_url"), ({"machine": "other"}, "can't be set here"),
                          ({"world_pause_seconds": "3"}, "nothing to change")):
            status, _, out = self.call("POST", path, self.act, bad)
            self.assertEqual(status, 400, bad)
            self.assertIn(said, out["error"]["message"])
        self.assertEqual(settings_mod.load().world_pause_seconds, 3)  # refused: nothing written
        self.call("POST", path, self.act, {"world_pause_seconds": ""})  # empty: back to its default
        self.assertNotIn("world_pause_seconds", install.settings())
        status, _, out = self.call("GET", "/api/v1/engine/deploy-source", self.read)
        self.assertEqual((status, out["data"]["from"]), (200, "origin"))

    def test_a_tick_set_reaches_the_engines_schedules_and_feeds_at_once(self):
        """poll_seconds and feed_reconcile_seconds are what Temporal's schedules and feeds keep: set, they are
        reconciled with the new value, not left for the next reconcile."""
        seen: list[int] = []

        async def reconcile(client: Any, settings: Any, who: str = "cli") -> list[str]:
            seen.append(settings.poll_seconds)
            return []
        ctx = api.Ctx(self.settings, "cli", lambda op: asyncio.run(op(None)))
        with mock.patch.object(ops, "reconcile", reconcile):
            api._engine_set(ctx, {"poll_seconds": "30"})
            api._engine_set(ctx, {"world_pause_seconds": "3"})  # not a tick: nothing reconciled
        self.assertEqual(seen, [30])

    def test_the_failure_classes_are_read_with_what_each_means(self):
        status, _, out = self.call("GET", "/api/v1/causes", self.read)
        self.assertEqual(status, 200)
        self.assertEqual([c["class"] for c in out["data"]], list(factory_causes.CLASSES))
        self.assertTrue(all(c["means"] for c in out["data"]))

    def test_another_machine_manages_the_engines_deploy_source_through_the_api_alone(self):
        # The engine runs on one machine; a person on another uses `factory fleet do …`, which is only the API with their
        # token. Nothing connects in, and nothing here is special-cased: any action in the table works this way.
        import tempfile
        from sfactory import agent
        url = f"http://localhost:{self.port}"
        install.SETTINGS.write_text(f'repos = []\ntime_zone = "UTC"\nserver_port = 1\nmachine = "home-mbp"\n'
                                    f'control_plane_url = "{url}"\n')
        token = Path(tempfile.mkdtemp()) / "api.token"
        token.write_text(self.act + "\n")
        with mock.patch.object(agent, "API_TOKEN", token):
            shown = agent.remote("do", "deploy-source-set", ["from=checkout"], preview=True)
            self.assertIn("as it is", shown["deploy source"]["after"])
            self.assertFalse(install.DEPLOY_SOURCE.exists())  # a preview writes nothing, from anywhere
            done = agent.remote("do", "deploy-source-set", ["from=checkout"])
            self.assertEqual((done["action"], done["who"]), ("deploy-source-setting", "token:script"))
            with self.assertRaises(agent.AgentError) as caught:
                agent.remote("do", "deploy-source-set", ["from=ftp"])
            self.assertIn("one of origin, checkout", str(caught.exception))
        self.assertEqual(install.deploy_source_config().source, "checkout")

    def test_only_get_and_post_and_a_retry_with_another_body_is_refused(self):
        status, headers, out = self.call("DELETE", "/api/v1/projects/remove", self.act)
        self.assertEqual((status, headers["allow"], out["error"]["code"]), (405, "GET, POST", "method-not-allowed"))
        self.call("POST", "/api/v1/machines/set", self.act, {"machine": "home-mbp", "label": "A"}, key="k-2")
        status, _, out = self.call("POST", "/api/v1/machines/set", self.act, {"machine": "home-mbp", "label": "B"},
                                   key="k-2")
        self.assertEqual((status, out["error"]["code"]), (409, "conflict"))  # the key names one request
        other = tokens.make(self.settings, "other", "act", "script")
        status, _, out = self.call("POST", "/api/v1/machines/set", other, {"machine": "home-mbp", "label": "B"},
                                   key="k-2")
        self.assertEqual(status, 200)  # keys are each token's own

    def test_the_desk_cookie_never_opens_the_api(self):
        self.sign_in()
        self.assertEqual(self.get("/api/v1/machines")[0], 401)


class BaseFlowReadTest(unittest.TestCase, Isolated, Served):
    """Test 14 (#367): GET /api/v1/flows/{id} answers the flow as every project starts from it, as the Desk shows it."""

    def setUp(self):
        from tests.test_flows_desk import MINE, flow_file, make_project

        self.base = self.isolate(self).resolve()
        os.environ["FACTORY_ENGINE_STATE"] = str(self.base / "state")
        self.addCleanup(os.environ.__setitem__, "FACTORY_ENGINE_STATE", STATE)
        self.web = make_project(self.base, "web", {flow_file("mine"): MINE})
        install.SETTINGS.write_text(f'repos = ["{self.web}"]\ntime_zone = "UTC"\n')
        self.settings = settings_mod.load()
        self.serve(self)
        self.read = tokens.make(self.settings, "laptop", "read", "person")

    def call(self, path: str):
        status, _, body = self.get(path, cookie="", headers={"Authorization": f"Bearer {self.read}"})
        return status, json.loads(body)

    def test_the_base_flow_read(self):
        status, out = self.call("/api/v1/flows/upgrade")
        self.assertEqual(status, 200, out)
        self.assertEqual((out["data"]["project_id"], out["data"]["home"], out["data"]["editable"]), ("", "", False))
        self.assertEqual([x["id"] for x in out["data"]["plan"]],
                         ["plan", "upgrade", "file-tasks", "moved", "deprecations.run", "open-pr", "checks"])
        status, out = self.call("/api/v1/flows/mine?home=local/web")
        self.assertEqual(status, 200, out)
        self.assertEqual((out["data"]["project_id"], out["data"]["home"]), ("", "local/web"))
        self.assertEqual([x["id"] for x in out["data"]["plan"]], ["a"])
        status, out = self.call("/api/v1/flows/nothing")
        self.assertEqual((status, out["error"]["code"]), (404, "not-found"))
        real = ops.flows_view  # the home can't be read: a refusal in its words, never a 500
        with mock.patch.object(ops, "flows_view", lambda s: replace(real(s), roots={})):
            status, out = self.call("/api/v1/flows/mine?home=local/web")
        self.assertEqual((status, out["error"]["message"]), (400, "local/web can't be read"))

    def test_the_blocks_a_step_can_be_made_of_are_read_as_the_add_step_page_lists_them(self):
        status, out = self.call("/api/v1/projects/local/web/blocks")
        self.assertEqual(status, 200, out)
        refs = {b["ref"]: b for b in out["data"]}
        self.assertIn("factory:approve", refs)
        verify = refs["factory:verify"]
        self.assertEqual((verify["kind"], bool(verify["does"])), ("script", True))
        self.assertTrue({"needs", "outcomes", "defaults"} <= set(verify))


class ConfigOnTheTableTest(unittest.TestCase, Isolated, Served):
    """Test 24 (#690): the config branch's history, who set each live setting, the undo and the engine's own check,
    read and started through the one table, over a real local bare remote."""

    def setUp(self):
        import tempfile
        from engine.factory import configbranch, confighome
        from test_configbranch import DEMO, FLOW, MOVED, window
        from test_flow_pin import Remote

        self.base = self.isolate(self).resolve()
        os.environ["FACTORY_ENGINE_STATE"] = str(self.base / "state")
        self.addCleanup(os.environ.__setitem__, "FACTORY_ENGINE_STATE", STATE)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.remote = Remote(Path(tmp.name), {".factory.toml": MOVED}, settings="[limits]\nwindow = 30\n",
                             flows={FLOW: json.dumps(DEMO)})
        self.repo = self.remote.clone()
        self.project = f"local/{self.repo.name}"
        self.demo, self.flow = DEMO, FLOW

        def commit(n: int, who: str, why: str) -> str:
            made = configbranch.commit(self.repo, ".factory", "origin/main", window(n), lambda tree: [],
                                       key=f"run-{n}/apply", run=f"run-{n}", kind="limits", who=who, why=why,
                                       settings=("limits.window",))
            return str(made["sha"])
        self.first = commit(20, "pat", "fewer tasks at once")
        self.second = commit(25, "sam", "a little more")
        self.branch = confighome.BRANCH
        install.SETTINGS.write_text(f'repos = ["{self.repo}"]\ntime_zone = "UTC"\nserver_port = 1\n')
        self.settings = settings_mod.load()
        self.serve(self)
        self.read = tokens.make(self.settings, "laptop", "read", "person")
        self.act = tokens.make(self.settings, "script", "act", "script")
        self.started: list[tuple[str, dict[str, str]]] = []

        async def act(client: Any, settings: Any, project_id: str, action: str, subject: str = "", flow: str = "",
                      given: dict[str, str] | None = None, **_: Any) -> Any:
            self.started.append((action, dict(given or {})))
            return actions.Acted(plan=None, workflow_id=f"flow/{project_id}/{len(self.started)}")  # type: ignore[arg-type]
        from engine.desk import server as desk_server
        for patch in (mock.patch.object(actions, "act", act),
                      mock.patch.object(desk_server.Desk, "on_engine", lambda desk, s, op, *a: asyncio.run(op(None)))):
            patch.start()
            self.addCleanup(patch.stop)

    def call(self, method: str, path: str, body: dict | None = None):
        token = self.act if method == "POST" else self.read
        headers = {"Authorization": f"Bearer {token}", **({"Content-Type": "application/json"} if body else {})}
        status, _, text = self.get(path, method=method, cookie="", headers=headers,
                                   body=json.dumps(body).encode() if body is not None else b"")
        return status, json.loads(text) if text else None

    def test_the_history_lists_each_change_newest_first_with_its_undo_state(self):
        status, out = self.call("GET", f"/api/v1/projects/{self.project}/config-history")
        self.assertEqual(status, 200, out)
        changes = out["data"]["changes"]
        self.assertEqual([c["sha"] for c in changes[:2]], [self.second, self.first])
        newest, older = changes[0], changes[1]
        self.assertEqual((newest["who"], newest["why"], newest["kind"], newest["settings"], newest["undo"]),
                         ("sam", "a little more", "limits", ["limits.window"], ""))
        self.assertEqual(older["blocked_by"], self.second)  # touched again since: that one is undone first
        self.assertIn("undo that change first", older["undo"])
        status, out = self.call("GET", f"/api/v1/projects/{self.project}/config-history?per=1&page=1")
        self.assertEqual((status, [c["sha"] for c in out["data"]["changes"]], out["data"]["total"]),
                         (200, [self.second], len(changes)))

    def test_each_live_setting_says_who_set_it_last_and_a_code_one_or_an_untouched_one_says_nobody(self):
        status, out = self.call("GET", f"/api/v1/projects/{self.project}/settings")
        self.assertEqual(status, 200, out)
        rows = {r["name"]: r for r in out["data"]["settings"]}
        window = rows["limits.window"]
        self.assertEqual((window["home"], window["file"], window["set_by"]["who"], window["set_by"]["why"],
                          window["set_by"]["sha"]), ("factory", f".factory/settings.toml on {self.branch}", "sam",
                                                     "a little more", self.second))
        untouched = [r for name, r in rows.items() if r["home"] == "factory" and name != "limits.window"]
        self.assertTrue(untouched and not any("set_by" in r for r in untouched))  # no change names it
        code = [r for r in rows.values() if r["home"] == "code"]
        self.assertTrue(code and not any("set_by" in r for r in code))  # its history is the default branch's
        self.assertEqual({r["file"] for r in code}, {".factory.toml"})

    def test_an_undo_starts_settings_change_of_kind_revert_and_a_blocked_one_is_refused_with_why(self):
        status, out = self.call("POST", f"/api/v1/projects/{self.project}/config-revert",
                                {"commit": self.second[:12], "why": "too many"})
        self.assertEqual(status, 200, out)
        self.assertEqual([(a, g["kind"], g["name"], g["why"]) for a, g in self.started],
                         [("settings.change", "revert", self.second, "too many")])
        status, out = self.call("POST", f"/api/v1/projects/{self.project}/config-revert", {"commit": self.first})
        self.assertNotEqual(status, 200)
        self.assertIn("undo that change first", out["error"]["message"])
        self.assertEqual(len(self.started), 1)  # refused: nothing started

    def test_the_undo_preview_shows_each_setting_and_file_now_and_after(self):
        from engine.factory import configbranch
        from test_configbranch import SETTINGS, write

        def preview(sha: str) -> dict:
            return ops.config_revert_preview(self.settings, self.project, sha[:12])

        shown = preview(self.second)
        self.assertEqual(shown["changes"], [{"where": SETTINGS, "setting": "limits.window", "before": "25",
                                             "after": "20"}])  # 25 followed 20: undoing it gives 20 back
        self.assertEqual((shown["commit"], shown["who"], shown["made_because"]), (self.second, "sam", "a little more"))

        def commit(change, key: str) -> str:
            return str(configbranch.commit(self.repo, ".factory", "origin/main", change, lambda tree: [], key=key,
                                           run=key, kind="limits", who="pat", why="", settings=())["sha"])
        added = commit(write(SETTINGS, "[limits]\nwindow = 25\n\n[dispatch]\nmax_parallel = 2\n"), "run-add")
        self.assertEqual(preview(added)["changes"], [{"where": SETTINGS, "setting": "dispatch.max_parallel",
                                                      "before": "2", "after": "default"}])
        other = ".factory/processes/other.json"
        made = commit(write(other, json.dumps(self.demo)), "run-flow")
        self.assertEqual(preview(made)["changes"], [{"where": other, "setting": "", "before": "as changed",
                                                     "after": "absent"}])

    def test_a_branch_origin_lost_is_the_historys_problem_naming_the_push_that_restores_it(self):
        from engine.factory import config, confighome
        from test_flow_pin import git

        seen = subprocess_out(self.repo, "rev-parse", f"origin/{self.branch}")
        git("update-ref", "-d", f"refs/heads/{self.branch}", cwd=self.remote.bare)
        config.fetch(self.repo)  # what the engine's next fetch finds
        status, out = self.call("GET", f"/api/v1/projects/{self.project}/config-history")
        self.assertEqual(status, 200, out)
        problem = out["data"]["problem"]  # every face shows the read's problem, by its kind
        self.assertEqual((problem["kind"], problem["words"], problem["heading"]),
                         (confighome.LOST, confighome.lost(seen), "Branch lost"))
        self.assertEqual(out["data"]["changes"][0]["sha"], self.second)  # still read: the commit last seen
        from engine.desk import settings_pages
        self.assertTrue(out["data"]["saves_refused"])
        self.assertFalse(problem["reads_refused"])
        view = ops.project_settings(self.settings, self.project)
        page = settings_pages.settings_page(self.settings, self.project, view, "", "form-token", "",
                                            found=out["data"])  # signed in: its forms drawn
        top = page.index("Branch lost")  # the Desk draws the same read, before anything else on the page
        self.assertLess(top, page.index('class="lede"'))
        self.assertLess(top, page.index("<form"))
        self.assertIn(f"git push origin {seen}:refs/heads/{self.branch}", page)
        self.assertIn("Live saves are refused until that push restores it", page)
        self.assertEqual(page.count("Branch lost"), 1)  # and not again beside the history

    def clone_of(self, name: str, code: str, lost: bool) -> str:
        """A clone the engine reads, of a remote whose default branch has `code` and which has the config branch,
        unless `lost` before the clone was made; its project's name."""
        from test_flow_pin import Remote, git
        (self.base / name).mkdir()
        made = Remote(self.base / name, {".factory.toml": code}, settings="[limits]\nwindow = 30\n")
        if lost:
            git("update-ref", "-d", f"refs/heads/{self.branch}", cwd=made.bare)
        clone = made.clone()
        install.SETTINGS.write_text(f'repos = ["{clone}"]\ntime_zone = "UTC"\nserver_port = 1\n')
        return f"local/{clone.name}"

    def settings_route(self, project: str) -> str:
        """The Desk's real /settings page for `project`, as a person signed in reads it."""
        from urllib.parse import quote
        self.sign_in()
        status, _, page = self.get(f"/settings?project={quote(project, safe='')}")
        self.assertEqual(status, 200, page)
        return page

    def test_a_fresh_moved_clone_with_no_branch_shows_one_branch_lost_on_the_desks_own_page(self):
        from engine.factory import confighome
        project = self.clone_of("marked", f'[repo]\nconfig = "{self.branch}"\n', lost=True)
        shown = ops.config_history(settings_mod.load(), project)  # no history: the problem alone
        self.assertEqual((shown["moved"], shown["changes"], shown["problem"]["kind"], shown["problem"]["words"]),
                         (True, [], confighome.ABSENT, confighome.lost()))
        self.assertTrue(shown["saves_refused"] and shown["problem"]["reads_refused"])
        with self.assertRaises(ops.OpError):  # the settings refuse to read, for the same cause
            ops.project_settings(settings_mod.load(), project)
        page = self.settings_route(project)
        self.assertEqual((page.count("Branch lost"), "Not read" in page), (1, False))  # one heading for one cause
        self.assertIn("Live saves are refused until that push restores it", page)

    def test_a_branch_the_default_branch_does_not_say_it_moved_to_still_saves_and_says_move_not_merged(self):
        from engine.factory import confighome
        project = self.clone_of("unmarked", '[verify]\ncommands = ["true"]\n', lost=False)
        shown = ops.config_history(settings_mod.load(), project)
        self.assertEqual((shown["problem"]["kind"], shown["problem"]["words"], shown["saves_refused"]),
                         (confighome.UNMARKED, confighome.unmarked(), False))
        self.assertFalse(shown["problem"]["reads_refused"])
        ops.project_settings(settings_mod.load(), project)  # its settings read: the branch's
        page = self.settings_route(project)
        self.assertEqual(page.count("Move not merged"), 1)
        for wrong in ("Branch lost", "Live saves are refused", "Not read"):
            self.assertNotIn(wrong, page)
        self.assertIn(f"Live saves still land on {self.branch}", page)

    def test_the_engines_own_build_checks_a_change_and_refuses_a_block_it_lacks(self):
        from urllib.parse import urlencode
        code = subprocess_out(self.repo, "rev-parse", "origin/main")
        lacks = {**self.demo, "steps": [{"id": "x", "block": "factory:no-such-block"}]}

        def check(flow: dict) -> tuple[int, Any]:
            query = urlencode({"code": code, "files": json.dumps({self.flow: json.dumps(flow)})})
            return self.call("GET", f"/api/v1/projects/{self.project}/config-check?{query}")
        status, out = check(self.demo)
        self.assertEqual((status, out["data"]["problems"]), (200, []))
        status, out = check(lacks)
        self.assertEqual(status, 200, out)
        self.assertTrue(any("no-such-block" in p for p in out["data"]["problems"]), out)
        query = urlencode({"code": code, "files": json.dumps({".factory.toml": ""})})
        status, out = self.call("GET", f"/api/v1/projects/{self.project}/config-check?{query}")
        self.assertNotEqual(status, 200)  # only the branch's own files
        self.assertIn(f"not a file of {self.branch}", out["error"]["message"])

    def test_adding_a_flow_to_a_moved_project_starts_flow_add(self):
        with mock.patch.object(ops, "preview_flow", lambda *a: None):
            status, out = self.call("POST", f"/api/v1/projects/{self.project}/flows/add",
                                    {"process": "notes", "name": "Notes", "steps": "write-plan, approve"})
        self.assertEqual(status, 200, out)
        self.assertEqual([(a, g["process"], g["name"]) for a, g in self.started], [("flow.add", "notes", "Notes")])


def subprocess_out(root: Path, *args: str) -> str:
    import subprocess
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


class CliTableTest(unittest.TestCase):
    def test_get_and_do_print_what_the_api_answers(self):
        import tempfile
        from pathlib import Path
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings = settings_mod.EngineSettings(state=Path(tmp.name), machine="home-mbp", time_zone="UTC")
        out = io.StringIO()

        async def go() -> None:
            with contextlib.redirect_stdout(out):
                await cli.cmd_table(None, settings, cli.parser().parse_args(["get", "/machines"]))  # type: ignore[arg-type]

        import asyncio
        asyncio.run(go())
        self.assertEqual(json.loads(out.getvalue())["data"][0]["id"], "home-mbp")
        token = io.StringIO()
        with contextlib.redirect_stdout(token), contextlib.redirect_stderr(io.StringIO()):
            cli.cmd_token(settings, cli.parser().parse_args(["token", "new", "phone", "--scope", "read", "--kind", "person"]))
        self.assertTrue(token.getvalue().startswith(tokens.PREFIX))
        self.assertEqual([t.name for t in tokens.listed(settings)], ["phone"])



class FlowsReadTest(Fixture, unittest.TestCase):
    def test_the_flows_read_carries_the_pages_figures_from_the_same_kept_reading(self):
        """Test 17 (#380): a page then an API call read the usage store once; before any read, null, never zeros."""
        from sfactory import cost
        self.desk()
        entry, values, _ = api.match("GET", "/flows")
        with mock.patch.object(cost, "session_records", wraps=cost.session_records) as read:
            self.page("/flows")
            ctx = api.Ctx(self.settings, "cli", lambda op: self.fail("a read needs no engine"),
                          readings=self.desk.readings)
            shown = api.encode(api.run(entry, ctx, values))
        self.assertEqual(read.call_count, 1)
        kept = self.desk.readings.of("flows.figures").peek(None)  # every run: no window asked for
        upgrade = next(x for x in shown["entries"] if x["id"] == "upgrade" and not x["home"])
        self.assertEqual(upgrade["figures"], api.encode(kept.value.by_flow[("", "upgrade")]))
        self.assertEqual(upgrade["figures"]["missing"], [])
        self.assertEqual(shown["figures_as_of"], kept.read_at)
        self.assertIsNone(shown["figures_since"])  # no window: from the first run
        self.assertEqual((shown["figures_error"], shown["figures_unread"]), ("", []))
        unread = Readings()
        with mock.patch.object(unread, "ask", return_value=Reading()):
            never = api.encode(api.run(entry, api.Ctx(self.settings, "cli", lambda op: None, readings=unread), values))
        self.assertTrue(never["entries"])
        self.assertTrue(all(x["figures"] is None for x in never["entries"]))
        self.assertIsNone(never["figures_as_of"])

    def test_api_reads_carry_times(self):
        """#450 test 25: the flows read and the flow read carry each timing figure's value and backing, never the
        samples behind them."""
        write_run([{"id": "w1", "project": "local/web", "process": "upgrade", "started": 3600, "ended": 600,
                    "result": "ok", "steps": [{"step": "upgrade", "begun": 3600, "ended": 3000, "result": "failed",
                                               "note": "it broke"},
                                              {"step": "upgrade", "begun": 3000, "ended": 600, "result": "ok"}]}],
                  datetime.now(timezone.utc))
        ctx = api.Ctx(self.settings, "cli", lambda op: self.fail("a read needs no engine"), readings=Readings())
        entry, values, _ = api.match("GET", "/flows")
        with mock.patch.object(Readings, "ask", lambda _self, _kind, _key, read: Reading(read(), time.time())):
            listed = api.encode(api.run(entry, ctx, values))
        upgrade = next(x for x in listed["entries"] if x["id"] == "upgrade" and not x["home"])
        self.assertEqual(upgrade["figures"]["times"],
                         {"wall": {"value": 3000.0, "backing": 1}, "finish": {"value": 1.0, "backing": 1},
                          "sent-back": {"value": None, "backing": 0}})
        entry, values, _ = api.match("GET", "/projects/local/web/flows/upgrade")
        flow = api.encode(api.run(entry, ctx, values))
        self.assertEqual(set(flow["spend"]["times"]), {"wall", "finish", "sent-back"})
        step = next(x for x in flow["spend"]["steps"] if x["id"] == "upgrade")["times"]
        self.assertEqual(step["took"], {"value": 1500.0, "backing": 2})  # of 600 and 2400 s
        self.assertEqual(step["failed"], {"value": 0.5, "backing": 2})
        # a row kept before endings were recorded: the one reader's line, its words as they were kept
        self.assertEqual([(w["project"], w["run"], w["text"]) for w in step["whys"]], [(
            "local/web", "w1", "upgrade failed; this was written before endings were recorded, shown as it was kept. "
                               "As recorded: “it broke”")])
        for read in (listed, flow):
            text = json.dumps(read)
            for sample in (r'"walls"', r'"waits": \[[\d.]', r'"took": \['):  # a step's `waits` names events
                self.assertNotRegex(text, sample)

    def test_the_ruler_read_is_the_command_lines_ruler(self):
        """Plan item 1: the read and `factory sdlc ruler` call the one function over the flows as merged, so the Desk,
        the API and the command line can't disagree; it needs no engine."""
        from sfactory import config as factory_config, flow as factory_flow

        write_run([{"id": "w1", "project": "local/web", "process": "upgrade", "started": 3600, "ended": 600,
                    "result": "failed", "steps": [{"step": "upgrade", "begun": 3600, "ended": 3000, "result": "failed",
                                                   "cause": "world"}]}], datetime.now(timezone.utc))
        ctx = api.Ctx(self.settings, "cli", lambda op: self.fail("a read needs no engine"), readings=Readings())
        entry, values, _ = api.match("GET", "/projects/local/web/ruler")
        read = api.encode(api.run(entry, ctx, {**values, "since": "1d", "process": "upgrade"}))
        upgrade = read["flows"]["upgrade"]
        self.assertEqual((upgrade["runs_failed"], upgrade["classes"]), (1, {"world": 1}))
        cfg = factory_config.load(self.web)
        with factory_flow.at_ref(self.web, factory_flow.config_mod.Revision("origin/main", "")) as project:
            direct = factory_flow.ruler(project, self.web, factory_flow.since_window(read["since"]),
                                        factory_flow.since_window(read["until"]), "upgrade")
        self.assertEqual(read["flows"], api.encode(direct["flows"]))
        self.assertEqual(cfg.project, read["project"])
        with self.assertRaises(api.Refused):
            api.run(entry, ctx, {**values, "since": "soon"})

    def test_the_run_read_says_where_its_machine_time_was_lost_as_the_ruler_does(self):
        write_run([{"id": "w2", "project": "local/web", "process": "upgrade", "started": 3600, "ended": 3000,
                    "result": "failed", "steps": [{"step": "upgrade", "begun": 3600, "ended": 3000, "result": "failed",
                                                   "cause": "world"}]}], datetime.now(timezone.utc))
        ctx = api.Ctx(self.settings, "cli", lambda op: self.fail("a read needs no engine"), readings=Readings())
        entry, values, _ = api.match("GET", "/runs/w2")
        lost = api.encode(api.run(entry, ctx, values))["lost"]
        self.assertEqual((lost["machine"], lost["lost"]["failed"], lost["value"]), (600, 600, 0))
        self.assertEqual([(p["kind"], p["step"], p["about"]) for p in lost["lost_parts"]],
                         [("failed", "upgrade", "world")])

    def test_the_limits_read_says_which_limit_the_line_is_over(self):
        """Plan item 10: which limit is crossed is one read, the same function dispatch holds by; it needs no engine."""
        from sfactory import config as factory_config, flow as factory_flow, limits as factory_limits

        ctx = api.Ctx(self.settings, "cli", lambda op: self.fail("a read needs no engine"), readings=Readings())
        entry, values, _ = api.match("GET", "/projects/local/web/limits")
        read = api.encode(api.run(entry, ctx, values))
        self.assertEqual([f["key"] for f in read["figures"]], list(factory_config.LIMIT_WORDS))
        self.assertEqual((read["window"], read["over"], read["says"]), (20, [], ""))
        with factory_flow.at_ref(self.web, factory_flow.config_mod.Revision("origin/main", "")) as project:
            line = sorted(factory_limits.delivery_flows(project))
        self.assertTrue(line)
        write_run([{"id": "o1", "project": "local/web", "process": line[0], "target": "task", "subject": "7",
                    "started": 11 * 3600, "ended": None, "result": None, "steps": []}], datetime.now(timezone.utc))
        read = api.encode(api.run(entry, ctx, values))
        self.assertEqual((read["over"], read["tasks"]), (["open_hours"], ["7"]))  # a change open 11 h: over 10
        self.assertIn("the oldest open change is 11.0 h, over its limit of 10 h", read["says"])

    def test_the_landing_read_says_the_lane_with_each_reason(self):
        """Plan item 6: the landing queue is one read, from the lane's own record; it needs no engine."""
        from sfactory.merge import queue as lane_queue
        from engine.factory import ci as factory_ci

        ctx = api.Ctx(self.settings, "cli", lambda op: self.fail("a read needs no engine"), readings=Readings())
        entry, values, _ = api.match("GET", "/projects/local/web/landing")
        self.assertEqual(api.encode(api.run(entry, ctx, values))["queue"], [])
        lane_queue.queue("local/web", 4, "a" * 40, "four")
        out = lane_queue.queue("local/web", 5, "b" * 40, "five")
        lane_queue.put(out, state=lane_queue.OUT, outcome="checks", reason="checks failed", log="x\n" * 100)
        lane_queue.hold("local/web", "main's checks are red")
        read = api.encode(api.run(entry, ctx, values))
        self.assertEqual((read["held"], [e["pr"] for e in read["queue"]], [e["pr"] for e in read["recent"]]),
                         ("main's checks are red", [4], [5]))
        self.assertEqual((read["queue"][0]["reason"], read["recent"][0]["reason"]), ("waiting its turn", "checks failed"))
        self.assertEqual(read["recent"][0]["log"], "x\n" * 100)  # kept as the excerpt it was made: told as kept
        self.assertEqual(read["refused_drops"], [])
        factory_ci.refuse_drop("local/web", "pr-5", "! [remote rejected] lane/pr-5")  # kept in the CI memory
        refused = api.encode(api.run(entry, ctx, values))["refused_drops"]
        self.assertEqual([(x["name"], x["reason"]) for x in refused], [("pr-5", "! [remote rejected] lane/pr-5")])
        self.assertIn("#5", refused[0]["words"])  # the pull request it was for, and what ends it
        self.assertIn("delete it by hand", refused[0]["words"])

    def test_every_deploy_is_read_a_page_at_a_time(self):
        deploys = [ops.DeployRun(f"202611{n:02}T090000Z", "", "done", 0, {}) for n in range(28, 1, -1)]
        ctx = api.Ctx(self.settings, "cli", lambda op: self.fail("a read needs no engine"), readings=Readings())
        entry, values, _ = api.match("GET", "/engine/deploys")
        with mock.patch.object(ops, "deploys_newest", side_effect=lambda settings: iter(deploys)):
            self.assertEqual(len(api.encode(api.run(entry, ctx, values))), 27)
            page = api.encode(api.run(entry, ctx, {"per": "10", "page": "3"}))
        self.assertEqual([d["deploy_id"][:8] for d in page], [f"202611{n:02}" for n in range(8, 1, -1)])
        self.assertEqual(api.match("GET", "/engine/deploys/20261128T090000Z")[0].name, "deploy")

    def test_every_change_that_left_the_lane_is_read_a_page_at_a_time(self):
        """No count cuts what left the lane: support reads every change put out (a case each), and the API pages them."""
        from sfactory.merge import queue as lane_queue

        for n in range(1, 26):
            lane_queue.put(lane_queue.queue("local/web", n, f"{n:040}", f"pr {n}"), state=lane_queue.OUT,
                           outcome="checks", reason="checks failed")
        self.assertEqual(len(ops.landing(self.settings, "local/web")["recent"]), 25)
        ctx = api.Ctx(self.settings, "cli", lambda op: self.fail("a read needs no engine"), readings=Readings())
        entry, values, _ = api.match("GET", "/projects/local/web/landing")
        self.assertEqual(len(api.encode(api.run(entry, ctx, values))["recent"]), 25)
        asked: list[dict] = []
        entries = lane_queue.entries

        def spied(*a, **k):
            asked.append(k)
            return entries(*a, **k)

        with mock.patch.object(ops.lane_queue, "entries", spied):
            page = api.encode(api.run(entry, ctx, {**values, "per": "10", "page": "3"}))["recent"]
        self.assertEqual([e["pr"] for e in page], [5, 4, 3, 2, 1])
        self.assertEqual([(k["offset"], k["limit"]) for k in asked if "offset" in k], [(20, 10)])  # the page, in SQL

    def test_the_test_server_sweeps_are_read_back_to_the_latest_sweep_not_the_whole_log(self):
        """Every server stopped so far is the total the latest sweep's record carries; a record kept before the total
        adds its own. Newer changes of any other kind are walked past, older ones never read."""
        from engine.activities import upkeep

        def swept(stopped: int, total: int | None = None, failed: tuple[str, ...] = ()) -> None:
            after = {"stopped": [f"server {n}" for n in range(stopped)], "failed": list(failed), "told": []}
            ops.log_action(self.settings, "engine", upkeep.ACTION, "this machine", None,
                           after if total is None else {**after, ops.SWEEP_TOTAL: total})

        swept(2)
        swept(1, failed=("pid 9: did not stop",))  # kept before the total: summed
        self.assertEqual(ops.test_server_sweeps(self.settings).stopped, 3)
        swept(1, total=4)
        for n in range(100):
            ops.log_action(self.settings, "cli", "user-set", f"key{n}", n, n + 1)
        newest, walked = ops.actions_newest, []

        def counted(settings):
            for c in newest(settings):
                walked.append(c)
                yield c

        with mock.patch.object(ops, "actions_newest", counted):
            sweeps = ops.test_server_sweeps(self.settings)
        self.assertEqual((sweeps.stopped, sweeps.failed), (4, ()))
        self.assertEqual(len(walked), 101)  # the 100 newer changes and the sweep: none before it
        with mock.patch.object(upkeep.servers, "sweep", return_value=(["a", "b"], [])), \
                mock.patch.object(upkeep.settings_mod, "load", return_value=self.settings):
            asyncio.run(upkeep.sweep_test_servers())
        self.assertEqual(ops.read_actions(self.settings)[-1].after[ops.SWEEP_TOTAL], 6)  # the next sweep goes on from it
        self.assertEqual(ops.test_server_sweeps(self.settings).stopped, 6)

    def test_runs_and_changes_are_read_a_page_at_a_time_not_the_history(self):
        """/runs and /actions read newest first as they go: the page asked for, never the whole log."""
        from sfactory import runlog as factory_runlog

        now = datetime.now(timezone.utc)
        write_run([{"id": f"r{n}", "project": "local/web", "process": "upgrade", "started": 3600 * (60 - n),
                    "ended": None, "result": None, "steps": []} for n in range(50)], now)
        for n in range(50):
            ops.log_action(self.settings, "cli", "user-set", f"key{n}", n, n + 1)
        ctx = api.Ctx(self.settings, "cli", lambda op: self.fail("a read needs no engine"), readings=Readings())
        loads, read = factory_runlog._loads, []

        def counted(con, rows):
            got = loads(con, rows)
            read.append(len(got))
            return got

        entry, values, _ = api.match("GET", "/runs")
        with mock.patch.object(factory_runlog, "_loads", counted):
            page = api.encode(api.run(entry, ctx, {**values, "per": "5", "page": "2"}))
        self.assertEqual([r["id"] for r in page], [f"r{n}" for n in range(44, 39, -1)])
        self.assertEqual(sum(read), 10)  # the two pages it walked, of the 50
        entry, values, _ = api.match("GET", "/actions")
        with mock.patch.object(ops, "read_actions", side_effect=AssertionError("the whole log is not read")):
            page = api.encode(api.run(entry, ctx, {**values, "per": "5"}))
        self.assertEqual([c["target"] for c in page], [f"key{n}" for n in range(49, 44, -1)])

    def test_runs_narrow_by_kind_and_flow_and_the_kinds_are_counted(self):
        """#913: /runs takes kind= and flow=, /runs/kinds counts each kind and all, by runlog.kind with who waits as
        the inbox's reader finds it; an unknown kind is refused, and without kind= who waits is not read."""
        now = datetime.now(timezone.utc)
        write_run([{"id": "asks", "process": "upgrade", "started": 600, "ended": None, "result": None},
                   {"id": "works", "process": "upgrade", "started": 500, "ended": None, "result": None},
                   {"id": "broke", "process": "feature", "started": 400, "ended": 300, "result": "failed"},
                   {"id": "slept", "process": "upgrade", "started": 350, "ended": 300, "result": "interrupted"},
                   {"id": "capped", "process": "upgrade", "started": 300, "ended": 200, "result": "budget"},
                   {"id": "done", "process": "feature", "started": 200, "ended": 100, "result": "ok"}], now)
        ctx = api.Ctx(self.settings, "cli", lambda op: self.fail("a read needs no engine"), readings=Readings())

        def read(path: str, **args: str) -> Any:
            entry, values, _ = api.match("GET", path)
            return api.encode(api.run(entry, ctx, {**values, **args}))

        with mock.patch.object(ops, "waits", return_value=ops.Waits({"asks": ""})) as waits:
            self.assertEqual([r["id"] for r in read("/runs")], ["done", "capped", "slept", "broke", "works", "asks"])
            waits.assert_not_called()
            self.assertEqual([r["id"] for r in read("/runs", kind="waiting")], ["asks"])
            self.assertEqual([r["id"] for r in read("/runs", kind="failed")], ["slept", "broke"])
            self.assertEqual([r["id"] for r in read("/runs", kind="failed", flow="feature")], ["broke"])
            self.assertEqual([r["id"] for r in read("/runs", flow="feature")], ["done", "broke"])
            counted = read("/runs/kinds")
            with self.assertRaises(api.Refused):
                read("/runs", kind="nope")
        by = {k["key"]: k for k in counted["kinds"]}
        self.assertEqual({k: by[k]["runs"] for k in ("waiting", "running", "failed", "stopped", "finished")},
                         {"waiting": 1, "running": 1, "failed": 2, "stopped": 1, "finished": 1})
        self.assertEqual(counted["all"], 6)
        self.assertTrue(by["waiting"]["quick"] and not by["running"]["quick"])
        self.assertEqual(by["waiting"]["word"], "Waiting for a person")


if __name__ == "__main__":
    unittest.main()
