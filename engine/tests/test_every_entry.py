"""Every entry of the one table says itself, as data, and is held to it (#926; engine/api.py, beside
test_every_face.py).

An entry names its topic (one of `topics.TOPICS`, sfactory/topics.py) and one example call. A read declares its options (its path's values
first, each required) and its answer's top-level keys; it is handed only the options it declares (`api.Options`), so an
undeclared option can't be read, and a caller's unknown one is refused by name. Every example runs on a fixture world
that holds exactly what the examples name (`api.SAMPLE`): a read's answers with only the keys it describes, an action's
preview with a value. The table can be asked for one topic or one entry, and `factory doc show api` is rendered from
it. Nothing here names an entry: every test walks the table.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import logging
import os
import re
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from factory_runtime.live.testing.fakes import FakeClock, FakeTicker
from factory_runtime.temporal import data_converter
from engine import api, attributes, cli, feeds, live, ops, registry
from engine import settings as settings_mod
from engine.factory import causes, ci as ci_control, configbranch, confighome, enginedeploy, endingsources, install
from engine.factory import outputs, report_model, runlog, runner, servicelog, tasks_model, tasks_store
from engine.models import RolloutProgress
from engine.workflows.rollout import rollout_id
from engine.readings import Readings
from engine.settings import NAMESPACE
from sfactory import apidoc, costconfig, topics, usage
from tests import leftovers
from tests.devserver import local_env
from tests.test_desk import Isolated
from tests.test_flows_desk import flow_file, no_github
from test_ci import FakeProvider, pipe  # noqa: E402 — the CI system as a provider answers (tests/test_ci.py)
from test_configbranch import window  # noqa: E402 — a change of the config branch's settings
from test_flow_pin import Remote  # noqa: E402 — a project with a config branch

PLACEHOLDER = re.compile(r"\{(\w+)\}")
# The topics that hold no entry of the table yet, each with why: their commands are the CLI's alone, a gap every face
# should close (CLAUDE.md rule 12). A closed list that may only shrink: a topic here that now holds an entry fails.
NO_ENTRY_YET = {
    "docs": "the factory's documents and the pages a step writes are the CLI's alone until they are reads of the table",
}


def entries() -> list[api.Read | api.Action | api.Stream]:
    return [*api.READS.values(), *api.ACTIONS.values(), *api.STREAMS]


def takes(field: str, name: str) -> bool:
    """A field the entry declares takes the value named `name`: the same name, or, for a family written with `<…>`
    (in.<input>, <section>.<key>), a name of that shape."""
    if "<" not in field:
        return field == name
    return re.fullmatch(re.sub(r"<[^>]+>", ".+", re.escape(field).replace(r"\<", "<").replace(r"\>", ">")),
                        name) is not None


class EveryEntrySaysItself(unittest.TestCase):
    def test_every_entry_names_a_declared_topic_and_every_topic_holds_one(self):
        for e in entries():
            with self.subTest(entry=e.name):
                self.assertIs(topics.TOPICS.get(e.topic.id), e.topic, "a topic of TOPICS, the one list")
        self.assertEqual(set(NO_ENTRY_YET) - set(topics.TOPICS), set(), "NO_ENTRY_YET names a topic that is not one")
        for topic in topics.TOPICS.values():
            with self.subTest(topic=topic.id):
                self.assertTrue(topic.says.strip())
                held = any(e.topic is topic for e in entries())
                if topic.id in NO_ENTRY_YET:
                    self.assertTrue(NO_ENTRY_YET[topic.id].strip(), "a topic with no entry yet says why")
                    self.assertFalse(held, "it holds an entry now: delist it from NO_ENTRY_YET")
                else:
                    self.assertTrue(held, "a topic with no entry")

    def test_every_read_declares_its_path_values_as_required_options(self):
        for r in api.READS.values():
            with self.subTest(read=r.name):
                names = [f.name for f in r.options]
                self.assertEqual(len(names), len(set(names)), "an option declared twice")
                for key in PLACEHOLDER.findall(r.path):
                    found = next((f for f in r.options if f.name == key), None)
                    self.assertIsNotNone(found, f"its path's {{{key}}} is not an option")
                    assert found is not None
                    self.assertTrue(found.required, f"its path's {{{key}}} is always given: required")
                for f in (*r.options, *r.answer):
                    self.assertTrue(f.says.strip(), f"{f.name} says nothing")
                keys = [f.name for f in r.answer]
                self.assertEqual(len(keys), len(set(keys)), "an answer key declared twice")

    def test_every_example_calls_its_own_entry_with_what_it_takes(self):
        for r in api.READS.values():
            with self.subTest(read=r.name):
                shown = api.shown(r)
                found = api.match("GET", shown["path"].removeprefix("/api/v1"))
                self.assertIsNotNone(found)
                assert found is not None
                self.assertIs(found[0], r, f"{shown['path']} is another read's")
                given = dict(r.example.values)
                declared = {f.name for f in r.options}
                self.assertEqual(set(given) - declared, set(), "it gives an option the read does not declare")
                self.assertEqual({f.name for f in r.options if f.required} - set(given), set(),
                                 "it leaves out a required option")
        for a in api.ACTIONS.values():
            with self.subTest(action=a.name):
                given = dict(a.example.values)
                self.assertEqual([k for k in given if not any(takes(f.name, k) for f in a.fields)], [],
                                 "it gives a field the action does not declare")
                self.assertEqual([f.name for f in a.fields if f.required and f.name not in given], [],
                                 "it leaves out a required field")
                found = api.match("POST", api.shown(a)["path"].removeprefix("/api/v1"))
                self.assertIsNotNone(found)
                assert found is not None
                self.assertIs(found[0], a)

    def test_a_read_refuses_an_option_it_does_not_declare(self):
        ctx = api.Ctx(api.settings_mod.EngineSettings(), "test", lambda op: self.fail("the handler ran"))
        for r in api.READS.values():
            with self.subTest(read=r.name), self.assertRaises(api.Refused) as caught:
                api.perform(r, ctx, {**dict(r.example.values), "nonsense": "1"})
            self.assertEqual((caught.exception.status, caught.exception.code), (400, "unknown-option"))
            self.assertIn("nonsense", str(caught.exception))

    def test_a_handler_that_asks_for_an_undeclared_option_fails(self):
        ctx = api.Ctx(api.settings_mod.EngineSettings(), "test", lambda op: None)
        hidden = api.Read("hidden", "/hidden", "asks for what it does not declare", lambda c, p: p.get("hidden"),
                          topic=topics.TABLE, options=(), answer=(), example=api.Example.of())
        with self.assertRaises(api.Undeclared):
            api.perform(hidden, ctx, {})
        told = api.Options("told", (api.Field("a", "one"), api.Field("b", "two", False)), {"a": "1"})
        self.assertEqual((told["a"], told.get("a"), told.get("b"), told.get("b", "none"), "a" in told, "b" in told),
                         ("1", "1", None, "none", True, False))
        self.assertEqual((list(told), len(told)), (["a"], 1), "it holds only what was sent")
        for ask in (lambda: told["c"], lambda: told.get("c"), lambda: "c" in told):
            with self.assertRaises(api.Undeclared):
                ask()

    def test_one_topic_or_one_entry_is_exactly_those_entries(self):
        ctx = api.Ctx(api.settings_mod.EngineSettings(), "test", lambda op: self.fail("the table asks no engine"))
        routes = api.READS["routes"]

        def asked(**values: str) -> dict[str, Any]:
            return api.run(routes, ctx, values)

        def named(table: dict[str, Any]) -> set[tuple[str, str]]:
            return {(kind, e["name"]) for kind in ("reads", "actions", "streams") for e in table[kind]}

        for topic in topics.TOPICS:
            with self.subTest(topic=topic):
                got = asked(topic=topic)
                self.assertEqual(named(got), {(k, e.name) for k, es in (("reads", api.READS.values()),
                                                                        ("actions", api.ACTIONS.values()),
                                                                        ("streams", api.STREAMS))
                                              for e in es if e.topic.id == topic})
                self.assertEqual([t["id"] for t in got["topics"]], [topic])
        for e in entries():
            with self.subTest(entry=e.name):
                got = named(asked(entry=e.name))
                self.assertIn(e.name, {n for _, n in got})
                self.assertEqual({n for _, n in got}, {e.name})
        for shared in set(api.READS) & set(api.ACTIONS):
            with self.subTest(shared=shared):
                self.assertEqual(named(asked(entry=shared)), {("reads", shared), ("actions", shared)})
        whole = asked()
        self.assertEqual(len(named(whole)), len(api.READS) + len(api.ACTIONS) + len(api.STREAMS))
        self.assertEqual([t["id"] for t in whole["topics"]], list(topics.TOPICS))
        for read in whole["reads"]:
            self.assertTrue({"topic", "options", "answer", "example"} <= set(read))
        for action in whole["actions"]:
            self.assertTrue({"topic", "fields", "example"} <= set(action))
        with self.assertRaises(api.Refused) as caught:
            asked(topic="nonsense")
        self.assertEqual((caught.exception.status, caught.exception.code), (400, "unknown-topic"))
        with self.assertRaises(api.Refused) as caught:
            asked(entry="nonsense")
        self.assertEqual((caught.exception.status, caught.exception.code), (404, "not-found"))
        self.assertIn("no read, action or stream named nonsense", str(caught.exception))

    def test_the_api_document_is_the_table(self):
        text = apidoc.render(api.describe())
        heads = [m.group(1) for m in re.finditer(r"^## (\S+)$", text, re.M)]
        self.assertEqual(heads, list(topics.TOPICS))
        for topic in topics.TOPICS:
            start = text.index(f"\n## {topic}\n")
            part = text[start:text.find("\n## ", start + 1) if topic != list(topics.TOPICS)[-1] else len(text)]
            if topic in NO_ENTRY_YET:
                with self.subTest(topic=topic):
                    self.assertIn("No read or action yet", part)
                    self.assertIn(f"`factory {topic}`", part)
            for e in entries():
                if e.topic.id != topic:
                    continue
                with self.subTest(entry=e.name):
                    self.assertIn(f"`{e.name}`", part)
                    if not isinstance(e, api.Stream):
                        self.assertIn(api.shown(e)["cli"], part)


class TheTableAnswersWhileTheEngineIsOff(unittest.TestCase, Isolated):
    def test_the_table_answers_while_the_engine_is_off(self):
        self.isolate(self)
        install.SETTINGS.write_text('repos = []\ntime_zone = "UTC"\nserver_port = 1\n')

        async def off(*_: Any, **__: Any) -> Any:
            raise ConnectionRefusedError("nothing answers")

        def ran(*argv: str) -> tuple[int, str]:
            out = io.StringIO()
            with mock.patch.object(cli, "get_client", off), contextlib.redirect_stdout(out):
                code = asyncio.run(cli.run(list(argv)))
            return code, out.getvalue()

        code, out = ran("get", "/", "entry=ruler")
        self.assertEqual(code, 0, out)
        data = json.loads(out)["data"]
        self.assertEqual(([r["name"] for r in data["reads"]], data["actions"], data["streams"]), (["ruler"], [], []))
        code, out = ran("get", "/engine")
        self.assertEqual(code, 1, out)
        off_words = cli.engine_off(settings_mod.load())
        # the API's code for the engine down (desk/server.py's 503 engine-down), in the words every command says it
        self.assertEqual(json.loads(out)["error"], {"code": "engine-down", "message": off_words})
        with self.assertRaises(SystemExit) as connecting:  # a command that connects first says the same sentence
            ran("status")
        self.assertEqual(str(connecting.exception), f"factory engine: {off_words}")


# ---- the world every example runs on ---------------------------------------------------------------------------------

FLOW = {"extends": f"factory:{api.SAMPLE.library_flow}"}  # the project has the library's flow as it is
# the project has moved: how it verifies and its production (the engine's own record, as test_production.py declares
# one) stay with the code; its agent, its flow and its tracker live on the config branch
CODE = f"""[repo]
config = "{confighome.BRANCH}"
[verify]
commands = ["true"]
[deploy]
record = "factory-engine"
order = ["production"]
[deploy.environments.production]
"""
TRACKER = '[tracker]\nkind = "memory"\n[buckets]\norder = ["M1"]\n'
LIVE = '[agent]\ncommand = ["true"]\n'  # an agent that calls no model


class World:
    """One project with the library's flow, the engine on a Temporal dev server (no worker: no example starts a run),
    and the records the examples name, each written by the module that writes it. What the world can't choose (the
    project's id, its checkout, the run log's ids, a commit) is swapped into every example (`values`)."""

    def __init__(self, case: type[unittest.TestCase]) -> None:
        self.tmp = leftovers.Folder()
        case.addClassCleanup(self.tmp.cleanup)
        self.case = SimpleNamespace(addCleanup=case.addClassCleanup)  # what a fixture made for one test registers
        base = self.base = Path(self.tmp.name).resolve()
        for name, value in (("DESK_TOKEN", base / "desk.token"), ("CLI_TOKEN", base / "cli.token"),
                            ("SETTINGS", base / "engine.toml"), ("BUILDS", base / "builds"),
                            ("CURRENT", base / "current"), ("SOURCE", base / "source"),
                            ("DEPLOY_SOURCE", base / "deploy-source.toml"), ("DEPLOY_CLONE", base / "deploy-clone"),
                            ("DEPLOY_LOCK", base / "deploy.lock"), ("DEPLOY_GATE", base / "deploy.gate")):
            self.patch(mock.patch.object(install, name, value))
        offline = base / "bin" / "gh"  # GitHub, as it answers when it can't be reached: no read here asks it
        offline.parent.mkdir()
        offline.write_text("#!/bin/sh\necho 'error connecting to api.github.com' >&2\nexit 1\n")
        offline.chmod(0o755)
        self.patch(mock.patch.dict(os.environ, {"PATH": f"{offline.parent}{os.pathsep}{os.environ['PATH']}",
                                                "FACTORY_ENGINE_STATE": str(base / "state"),
                                                "FACTORY_RUNS_DB": str(base / "runs.db"),
                                                "FACTORY_TASKS_DB": str(base / "tasks.db"),
                                                "FACTORY_ENGINE_CONFIG": str(install.SETTINGS)}))
        for target, name, value in ((usage, "PROJECTS", base / "transcripts"), (usage, "DB", base / "usage.db"),
                                    (costconfig, "USER_CONFIG", base / "user.toml")):  # the world's spend, not ours
            self.patch(mock.patch.object(target, name, value))
        no_github(self.case)  # type: ignore[arg-type]
        remote = Remote(base, {".factory.toml": CODE}, settings=LIVE,
                        flows={flow_file(api.SAMPLE.process): json.dumps(FLOW), ".factory/tasks.toml": TRACKER})
        self.repo = remote.clone()
        self.project = f"local/{self.repo.name}"
        # the engine: a dev server on its own loop, where every entry's `on_engine` runs
        self.loop = asyncio.new_event_loop()
        thread = threading.Thread(target=self.loop.run_forever, name="the-world's-engine", daemon=True)
        thread.start()
        case.addClassCleanup(thread.join)
        case.addClassCleanup(self.loop.call_soon_threadsafe, self.loop.stop)
        case.addClassCleanup(lambda: self.on_loop(self.loop.shutdown_default_executor()))
        self.env = self.on_loop(local_env(search_attributes=attributes.KEYS, namespace=NAMESPACE,
                                          data_converter=data_converter()))
        case.addClassCleanup(lambda: self.on_loop(self.env.shutdown()))
        host, port = self.env.client.service_client.config.target_host.rsplit(":", 1)
        install.SETTINGS.write_text(f'repos = ["{self.repo}"]\ntime_zone = "UTC"\nserver_host = "{host}"\n'
                                    f'server_port = {port}\nmachine = "{api.SAMPLE.machine}"\n')
        self.settings = settings_mod.load()
        self.swaps = {api.SAMPLE.project: self.project, api.SAMPLE.checkout: str(self.repo)}
        self.records()

    def patch(self, patch: Any) -> None:
        patch.start()
        self.case.addCleanup(patch.stop)

    GONE = "a run of a flow the project no longer has"  # the name its id is swapped in by

    def on_loop(self, op: Any) -> Any:
        return asyncio.run_coroutine_threadsafe(op, self.loop).result()

    def ctx(self) -> api.Ctx:
        hub, _ = live.build(Readings(background=False), runner.liveness_bound, FakeTicker(), FakeClock())
        return api.Ctx(self.settings, "test", lambda op: self.on_loop(op(self.env.client)),
                       readings=Readings(background=False), hub=hub)

    def values(self, entry: api.Read | api.Action) -> dict[str, str]:
        """The example's values, each sample the world can't choose swapped for the world's own."""
        def swapped(text: str) -> str:
            for sample, own in self.swaps.items():
                text = text.replace(sample, own)
            return text
        return {swapped(k): swapped(v) for k, v in entry.example.values}

    def run(self, name: str, process: str = api.SAMPLE.process) -> str:
        """A run of the project's flow on its own task, started by the run log's own writer, its first step begun; its
        id is swapped in for the sample's `name`."""
        run = runlog.start(self.project, str(self.repo), process, target="task", subject=f"t{len(self.swaps)}",
                           who="cli", person=True)
        runlog.begin(run.id, api.SAMPLE.step)
        runlog.output_begin(run.id, 1, api.SAMPLE.step, 1, "")
        self.swaps[name] = run.id
        return run.id

    def records(self) -> None:
        s = api.SAMPLE
        ended = self.run(s.run)  # ended, its first attempt keeping a file
        out = outputs.folder(ended, s.step, 1)
        out.mkdir(parents=True, exist_ok=True)
        (out / s.kept).write_text("| case | result |\n|---|---|\n| a | pass |\n")
        runlog.output_end(ended, 1, kept=outputs.kept(out))
        runlog.end(ended, "passed")
        runlog.finish(ended, "ok")
        self.run(s.open_run)  # at work on its first step
        waiting = self.run(s.waiting_run)  # waits for a person at the flow's decision
        runlog.end(waiting, "passed")
        runlog.begin(waiting, "approve")
        failed = self.run(s.failed_run)
        runlog.end(failed, "failed", cause=causes.CHANGE, ending=endingsources.CheckSource().ending(
            endingsources.CheckFact(s.step, "", 1, causes.CHANGE, 20, line="a check failed")))
        runlog.finish(failed, "failed")
        self.run(self.GONE, process="gone")  # its wait can't be read
        tasks_store.TaskStore().apply(self.project, "memory", [tasks_model.Task(
            key=s.task, title="Say what a read answers", kind="feature", updated="2027-01-01T00:00:00Z")])
        kind, key = report_model.parse_subject(s.report)
        report_model.set_blocks(report_model.path_of(self.project, kind, key),
                                {"states": [{"word": "running", "text": "Running: Design"}]},
                                create=(kind, key, "Say what a read answers"))
        registry.join(self.settings, s.machine, "the laptop")
        ops.log_action(self.settings, "cli", "user-set", "cost.plan_monthly_usd", None, 100)
        ops.add_to_draft(self.settings, self.project, s.process, s.step, {"f.model": "haiku"}, who="cli")
        deploys = enginedeploy.folder(self.settings.state)
        deploys.mkdir(parents=True, exist_ok=True)
        (deploys / f"{s.deploy}.log").write_text(f"factory engine: current build: b-new\n{enginedeploy.EXIT_MARK}0\n")
        (deploys / f"{s.deploy}.json").write_text(json.dumps({"source": "~/Dev/solo", "head": "2222222bbbbb"}))
        # the engine's releases, each made when its facts say, never at the clock's time: b-new by the deploy (its id's
        # time), b-old before it, so b-old is what a rollback goes back to at any hour the test runs
        deployed = datetime.strptime(s.deploy, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
        for build, commit, made in (("b-old", "1111111aaaaa", deployed - 1), ("b-new", "2222222bbbbb", deployed)):
            (install.BUILDS / build).mkdir(parents=True)
            (install.BUILDS / build / install.COMMIT).write_text(commit + "\n")
            os.utime(install.BUILDS / build, (made, made))
        install.CURRENT.write_text("b-new")
        # the service logs: the world's own folder, never this machine's; one Desk record at the deploy's time (the
        # world's facts, no clock), as servicelog writes it
        base = self.base
        self.patch(mock.patch.object(install, "log_dir", lambda: base / "logs"))
        desk = install.desk_log()
        desk.parent.mkdir(parents=True, exist_ok=True)
        desk.write_text(servicelog.Formatter().format(logging.makeLogRecord(
            {"name": "engine.desk", "levelno": logging.WARNING, "levelname": "WARNING", "msg": "a page failed",
             "created": deployed})) + "\n")
        install.SOURCE.write_text(str(self.repo))  # where b-new was deployed from: the deploy source is its origin's
        install.deploy_source().refresh()  # its deploy-only clone, fetched as the deploy before left it
        for n, why in ((20, "fewer tasks at once"), (25, "a little more")):  # the config branch's changes
            made = configbranch.commit(self.repo, ".factory", "origin/main", window(n), lambda tree: [],
                                       key=f"run-{n}/apply", run=f"run-{n}", kind="limits", who="pat", why=why,
                                       settings=("limits.window",))
        self.swaps[s.commit] = str(made["sha"])[:12]
        self.patch(mock.patch.object(ci_control, "for_project", lambda root, got: FakeProvider(  # the CI system
            got, {t: True for t in got.targets}, pipelines=[pipe(s.pipeline)])))  # as its provider answers
        self.on_loop(self.env.client.start_workflow(  # a rollout that waits for a yes to its first wave
            "RolloutWorkflow", id=rollout_id(self.project, "production"), task_queue="none-polls-it",
            memo={"progress": RolloutProgress(version="2222222bbbbb", by="desk", doing="waiting", wave=1, waves=1)}))
        self.on_loop(ops.reconcile(self.env.client, self.settings))  # its schedules and feeds, as the engine keeps them
        async def not_read_yet(client: Any, kind: str, subject: str) -> dict[str, Any]:
            return {}  # no worker runs a feed here: each answers as before its first read (feeds.status)
        self.patch(mock.patch.object(feeds, "status", not_read_yet))


class EveryExampleAnswersOnTheWorld(unittest.TestCase):
    world: World

    @classmethod
    def setUpClass(cls) -> None:
        cls.world = World(cls)

    def test_every_read_example_answers_with_the_keys_it_describes(self):
        for r in api.READS.values():
            with self.subTest(read=r.name):
                got = api.run(r, self.world.ctx(), self.world.values(r))
                self.assertIsInstance(got, list if r.many else dict, "a list exactly when `many`")
                items = got if r.many else [got]
                if r.many:
                    self.assertTrue(items, "the world holds no item of it")
                described = {f.name for f in r.answer}
                required = {f.name for f in r.answer if f.required}
                for item in items:
                    self.assertEqual(sorted(set(item) - described), [], "keys it answers and does not describe")
                    self.assertEqual(sorted(required - set(item)), [], "keys it describes as always there")

    def test_every_action_example_answers(self):
        for a in api.ACTIONS.values():
            if a.preview is None:  # its example is test 3's: running it acts on the engine
                continue
            with self.subTest(action=a.name):
                got = api.run(a, self.world.ctx(), self.world.values(a), preview=True)
                self.assertTrue(got, "a preview that finds nothing: the world holds what it reads")

    def test_a_wait_that_cant_be_read_is_answered_with_why(self):
        gone = self.world.swaps[World.GONE]
        items = api.run(api.READS["decisions"], self.world.ctx(), {})
        unread = [i.get("unread") for i in items if i["run"] == gone]
        self.assertEqual(len(unread), 1, "the run is listed, never hidden")
        self.assertTrue(unread[0], "why its wait can't be read")


if __name__ == "__main__":
    unittest.main()
