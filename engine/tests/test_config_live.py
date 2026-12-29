"""Live for the next run (#690, test 27), end to end: the engine (a real local Temporal server, the real worker and
activities, only the agent stood in) over a repo whose settings and flows have moved to its config branch on a local
bare remote. A change pushed from a second clone (another machine) is one commit that the next run reads, with no PR,
CI run or deploy; a run open before it keeps the pair it started on; an undo is live the same way; a change the check
refuses ends its run failed with the check's words and the branch unmoved; a schedule changed on the branch is in the
engine's schedules once the config feed reads the push. The writer's own race (a conflict forced by a second clone)
is tests/test_configbranch.py's."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from unittest import mock

from engine import actions, feeds, ops
from engine.factory import config as factory_config
from engine.factory import ci_fulltests, configbranch, confighome, runlog, sdlc
from engine.factory import flow as factory_flow
from engine.models import FeedRef
from tests.repo_fixture import git
from tests.test_flow_engine import EngineCase, make_flow_repo


def told(run: runlog.Run) -> str:
    """Why the run ended, as the terminal tells it (runlog.why, the one reader): empty when nothing ended badly."""
    said = runlog.why(run, when=str)
    return said.text() if said is not None else ""

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "local/demo"
FOLDER = ".factory"
TWO = {"name": "Two", "triggers": [{"manual": True, "on": "task"}],
       "steps": [{"id": "plan", "block": "repo:plan"},
                 {"id": "approve", "block": "factory:approve", "description": "Approve the plan",
                  "review": {"set": "code", "form": "pr-review"}},
                 {"id": "build", "block": "repo:build", "model": "haiku"}]}
SHIP = {"name": "Ship", "triggers": [{"manual": True, "on": "task"}],  # a flow that opens a PR: tests can go after it
        "steps": [{"id": "plan", "block": "repo:plan"},
                  {"id": "approve", "block": "factory:approve", "description": "Approve the plan",
                   "review": {"set": "code", "form": "pr-review"}},
                  {"id": "open", "block": "factory:open-pr"},
                  {"id": "build", "block": "repo:build", "model": "haiku"}]}
NIGHTLY = {"name": "Nightly", "triggers": [{"schedule": "0 3 * * *"}],
           "steps": [{"id": "plan", "block": "repo:plan"}]}


def out(*args: str, cwd: Path) -> str:
    import subprocess
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def written(rel: str, text: str) -> Any:
    """A change that writes `text` to `rel` in the branch's tree."""
    def change(tree: Path) -> tuple[list[str], str, str]:
        (tree / rel).parent.mkdir(parents=True, exist_ok=True)
        (tree / rel).write_text(text)
        return [rel], f"set {rel}", "a change from another machine"
    return change


class LiveConfig(EngineCase):
    """The engine's repo has moved: the agent's settings, a limit and the flows live on its config branch."""

    def make_repo(self) -> Path:
        repo = make_flow_repo(self.base)
        code = (repo / ".factory.toml").read_text()
        verify, agent = code.split("\n[agent]\n", 1)
        git("checkout", "-q", "--orphan", confighome.BRANCH, cwd=repo)
        git("rm", "-rqf", ".", cwd=repo)
        (repo / FOLDER / "processes").mkdir(parents=True, exist_ok=True)
        (repo / FOLDER / confighome.SETTINGS_FILE).write_text(f"[agent]\n{agent}\n[limits]\nwindow = 30\n")
        for name, flow in (("two", TWO), ("ship", SHIP)):
            (repo / FOLDER / "processes" / f"{name}.json").write_text(json.dumps(flow, indent=2))
        git("add", "-A", cwd=repo)
        git("commit", "-q", "-m", "move", cwd=repo)
        git("push", "-q", "origin", confighome.BRANCH, cwd=repo)
        git("checkout", "-q", "-f", "main", cwd=repo)
        (repo / ".factory.toml").write_text(verify + "\n")  # the move's PR: only what the code needs stays
        git("rm", "-rq", "--cached", f"{FOLDER}/processes", cwd=repo)  # the flows live on the branch now
        git("add", "-A", cwd=repo)
        git("commit", "-q", "-m", "the move's PR", cwd=repo)
        git("push", "-q", "origin", "main", cwd=repo)
        git("fetch", "-q", "origin", cwd=repo)
        return repo

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        (bin_dir / "factory").symlink_to(ROOT / "home" / "bin" / "factory")  # what the flow-apply step runs
        path = mock.patch.dict(os.environ, {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                                            "FACTORY_ENGINE_CONFIG": str(self.toml)})
        path.start()
        self.addCleanup(path.stop)
        self.other = self.base / "other"  # another machine's clone
        git("clone", "-q", str(self.base / "origin.git"), str(self.other), cwd=self.base)
        for key, value in (("user.email", "pat@example.com"), ("user.name", "pat"), ("commit.gpgsign", "false")):
            git("config", key, value, cwd=self.other)

    def head(self) -> str:
        return out("rev-parse", confighome.BRANCH, cwd=self.base / "origin.git")

    def from_the_other_clone(self, change: Any, key: str, kind: str, settings: tuple[str, ...] = ()) -> str:
        """One checked commit on the branch, made on the other machine; its sha."""
        factory_config.fetch(self.other, "main")
        made = factory_flow.commit_change(factory_config.load(self.other, PROJECT), change, key, kind=kind, who="pat",
                                          why="from the other laptop", settings=settings)
        return str(made["sha"])

    async def changed(self, kind: str, name: str = "", values: dict[str, str] | None = None, why: str = "") -> str:
        """One settings.change run on the engine (the action, its flow, its script step), live: the commit it made,
        which its step's result names, and the branch's head now."""
        acted = await actions.act(self.client, self.settings, PROJECT, "settings.change", who="desk", given={
            "kind": kind, "name": name, "values": json.dumps(values or {}), "why": why})
        await self.result(acted.workflow_id)
        run = runlog.of_workflow(acted.workflow_id)
        assert run is not None
        self.assertEqual(run.result, "ok", told(run))
        said = [str(o.get("summary") or "") for o in runlog.outputs(run.id)]
        self.assertTrue(any(x.startswith(f"{configbranch.COMMITTED} ") for x in said), said)  # what the Desk reads
        self.assertFalse([link for o in runlog.outputs(run.id) for link in o.get("links") or []])  # no PR
        factory_config.fetch(self.repo, "main")
        self.assertIn(self.head()[:12], " ".join(said))
        return self.head()

    async def waiting(self, task: str) -> str:
        wid = await ops.run_flow(self.client, self.settings, str(self.repo), "two", "task", task)
        first = await self.result(wid)
        self.assertEqual(first["state"], "waiting", first)
        return str(first["run_id"])

    async def finish(self, run_id: str) -> None:
        wid = await ops.answer_flow(self.client, self.settings, run_id, "approve", "approved", ticked=True)
        await self.result(wid)
        self.assertEqual(runlog.get(run_id).result, "ok", [(s.step, s.result) for s in runlog.get(run_id).steps])

    def window_of(self, run_id: str) -> int:
        pair = factory_config.pinned_revision(self.repo, run_id)
        assert pair is not None, f"{run_id} has no pin"
        return int(factory_config.load_at(self.repo, pair, PROJECT).limits.window)

    async def test_a_change_from_another_machine_is_read_by_the_next_run_and_an_open_run_keeps_its_own(self):
        async with self.worker:
            await self.current()
            first = await self.waiting("T-1")  # open before the change
            self.assertEqual(self.window_of(first), 30)
            before = self.head()
            model = self.from_the_other_clone(
                factory_flow.ops_change("two", [factory_flow.Change("build", "model", "opus")]), "other-1", "flow")
            limit = await self.changed("limits", values={"window": "20"}, why="fewer at once")  # the action, the run
            self.assertEqual(out("rev-list", "--count", f"{before}..{confighome.BRANCH}",
                                 cwd=self.base / "origin.git"), "2")  # one commit each
            entry = configbranch.log(self.repo)[0]
            self.assertEqual((entry.sha, entry.kind, entry.why, entry.settings),
                             (limit, "limits", "fewer at once", ("limits.window",)))
            self.assertEqual(self.window_of(first), 30)  # the open run keeps the pair it started on
            await self.finish(first)
            self.assertIn("/build-note T-1 --model haiku", self.calls())  # its build on the old model
            second = await self.waiting("T-2")  # started after: its start fetched the pair
            self.assertEqual(self.window_of(second), 20)
            await self.finish(second)
            self.assertIn("/build-note T-2 --model opus", self.calls())
            # no PR, CI run or deploy: the remote holds the two branches it had
            self.assertEqual(sorted(out("for-each-ref", "--format=%(refname:short)", "refs/heads",
                                        cwd=self.base / "origin.git").split()), sorted(["main", confighome.BRANCH]))
            # the undo is live the same way: one run of settings.change kind revert, one commit, read by the next run
            undone = await self.changed("revert", name=model, why="back to haiku")
            self.assertEqual(configbranch.log(self.repo)[0].sha, undone)
            third = await self.waiting("T-3")
            await self.finish(third)
            self.assertIn("/build-note T-3 --model haiku", self.calls())
            self.assertEqual(sorted(out("for-each-ref", "--format=%(refname:short)", "refs/heads",
                                        cwd=self.base / "origin.git").split()), sorted(["main", confighome.BRANCH]))

    async def test_a_change_the_check_refuses_ends_its_run_failed_with_its_words_and_the_branch_unmoved(self):
        async with self.worker:
            await self.current()
            before = self.head()
            change = [factory_flow.op_to_dict(factory_flow.Change("plan", "model", "no-such-model"))]
            acted = await actions.act(self.client, self.settings, PROJECT, "flow.change",
                                      given={"process": "two", "ops": json.dumps(change)}, who="desk")
            await self.result(acted.workflow_id)
            run = runlog.of_workflow(acted.workflow_id)
            self.assertIsNotNone(run)
            self.assertEqual(run.result, "failed", told(run))
            self.assertIn("no-such-model", told(run))
            self.assertEqual(self.head(), before)

    async def test_a_schedule_changed_on_the_branch_is_in_the_engines_schedules_once_the_feed_reads_it(self):
        async with self.worker:
            await self.current()
            nightly = f"schedule/{PROJECT}/flow-nightly-0"
            self.assertNotIn(nightly, [s.id async for s in await self.client.list_schedules()])
            self.from_the_other_clone(written(f"{FOLDER}/processes/nightly.json", json.dumps(NIGHTLY)), "other-1",
                                      "flow")
            kind = feeds.kinds()["config"]
            self.assertEqual([s.id for s in await kind.subjects(self.settings)], [PROJECT])
            result, _ = await kind.read(feeds.Context(self.client, self.settings, None),  # type: ignore[arg-type]
                                        FeedRef(repo=str(self.repo), project_id=PROJECT, kind="config"), False)
            self.assertTrue(result.ok, result.message)
            have = [s.id async for s in await self.client.list_schedules()]
            self.assertIn(nightly, have)  # no deploy, no reconcile by hand

    async def test_a_placed_test_step_is_read_by_the_next_run(self):
        """"Run the full tests" placed, moved and taken out through the draft and its publish: each a flow.change run,
        a commit on the branch, and the next run's pinned flow and fulltests.places follow it (the in-flight case is
        Part 2's)."""
        async def published(step: str, form: dict[str, str]) -> None:
            before = self.head()
            ops.add_to_draft(self.settings, PROJECT, "ship", step, form, who="desk")
            made = await ops.publish_draft(self.client, self.settings, PROJECT, "ship", who="desk")
            await self.result(made["workflow"])
            run = runlog.of_workflow(made["workflow"])
            assert run is not None
            self.assertEqual(run.result, "ok", told(run))
            self.assertNotEqual(self.head(), before)  # one commit on the branch, no PR
            factory_config.fetch(self.repo, "main")
            self.assertEqual(ops.draft_ops(self.settings, PROJECT, "ship"), [])  # the draft is cleared

        async def next_run(task: str) -> sdlc.Project:
            """The flows a run started now reads: the pair its start pinned."""
            wid = await ops.run_flow(self.client, self.settings, str(self.repo), "ship", "task", task)
            first = await self.result(wid)
            self.assertEqual(first["state"], "waiting", first)  # at approve, before anything opens a PR
            pair = factory_config.pinned_revision(self.repo, str(first["run_id"]))
            assert pair is not None
            return sdlc.load(factory_config.load_at(self.repo, pair, PROJECT))

        def steps(project: sdlc.Project) -> list[str]:
            return [str(s["id"]) for s in sdlc.flow_steps(project, "ship")]

        def placed(project: sdlc.Project) -> list[tuple[str, str]]:
            return [(p.step, p.before) for p in ci_fulltests.places(project) if p.flow == "ship"]

        async with self.worker:
            await self.current()
            first = await next_run("T-1")
            self.assertEqual(placed(first), [])  # nothing places them yet: the landing alone runs them
            await published("", {"op": "insert", "block": "factory:ci-checks", "stage": "0", "after": "open"})
            second = await next_run("T-2")
            self.assertEqual(steps(second), ["plan", "approve", "open", "ci-checks", "build"])
            self.assertEqual(placed(second), [("ci-checks", "build")])
            self.assertEqual([p.always for p in ci_fulltests.places(second) if p.flow == "ship"], [""])  # removable
            await published("ci-checks", {"op": "move", "to": "later"})
            third = await next_run("T-3")
            self.assertEqual(steps(third), ["plan", "approve", "open", "build", "ci-checks"])
            self.assertEqual(placed(third), [("ci-checks", "")])  # at the flow's end now
            await published("ci-checks", {"op": "remove"})
            fourth = await next_run("T-4")
            self.assertEqual(steps(fourth), ["plan", "approve", "open", "build"])
            self.assertEqual(placed(fourth), [])
            self.assertEqual(placed(second), [("ci-checks", "build")])  # a run keeps the flow it started with
