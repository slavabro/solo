"""A session's run runs in the engine (#789, tests 32 and 33): the session starts it, watches it and answers it through
the engine's commands, and an open run of the old session executor is taken over by `reconcile`, previewed first.

Real workflows on a local Temporal server, the engine's real worker and flow activities, the CLI's own commands."""

from __future__ import annotations

import contextlib
import io
import json
import unittest
from typing import Any

from engine import ops
from engine.cli import COMMANDS, parser
from engine.factory import runlog
from tests.test_flow_engine import EngineCase


class SessionRun(EngineCase):
    async def cli(self, *argv: str) -> str:
        """What `factory engine <argv>` prints."""
        args = parser().parse_args(list(argv))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(await COMMANDS[argv[0]](self.client, self.settings, args), 0)
        return out.getvalue()

    async def test_a_session_starts_watches_and_answers_its_run_through_the_engines_commands(self):
        async with self.worker:
            await self.current()
            said = await self.cli("flow", "run", "--repo", str(self.repo), "--process", "demo", "--task", "T-1")
            [run] = runlog.open_runs()
            self.assertEqual(run.executor, runlog.ENGINE_EXECUTOR)
            self.assertIn(f"run {run.id}: started in", said)
            self.assertIn("plan: Plan → Approve the plan → Build", said)
            self.assertIn(f"watch it: factory engine flow watch {run.id}", said)
            watched = json.loads(await self.cli("flow", "watch", run.id, "--json"))
            self.assertEqual({k: watched[k] for k in ("state", "kind", "step", "command")},
                             {"state": "waits", "kind": "person", "step": "approve",
                              "command": f"factory engine flow answer {run.id} approve OUTCOME"})
            self.assertTrue(watched["says"])
            # the command it gave answers it, as a session types it
            answer = watched["command"].replace("OUTCOME", "approved").split()[2:] + ["--ticked"]
            await self.cli(*answer)
            ended = json.loads(await self.cli("flow", "watch", run.id, "--json"))
            self.assertEqual((ended["state"], ended["result"]), ("ended", "ok"))
            with self.assertRaisesRegex(ops.OpError, "no run nobody"):
                await ops.watch_run(self.client, self.settings, "nobody")

    async def test_a_watch_asked_again_of_a_waiting_run_answers_at_once_and_the_answer_is_taken(self):
        """Abandoned watches, a failed run and the API's `still` are test_flow_wait.Watches and test_api's."""
        async with self.worker:
            await self.current()
            first = await self.result(await ops.run_flow(self.client, self.settings, str(self.repo), "demo", "task",
                                                         "T-1"))
            run_id = first["run_id"]
            for _ in range(3):  # each returns at once: the run waits; a watch asked again is the same Update
                self.assertEqual((await ops.watch_run(self.client, self.settings, run_id))["state"], "waits")
            await ops.answer_flow(self.client, self.settings, run_id, "approve", "approved", ticked=True)
            self.assertEqual((await ops.watch_run(self.client, self.settings, run_id))["state"], "ended")


class TakenOver(EngineCase):
    def old_session_run(self, subject: str, waiting: bool) -> Any:
        """An open run the old session executor drove (its row as such runs were written; `start` makes none now)."""
        run = runlog.start("local/demo", str(self.repo), "demo", target="task", subject=subject, who="cli")
        runlog._set(run.id, executor="session")
        runlog.begin(run.id, "plan")
        if waiting:
            runlog.end(run.id, "ok")
            runlog.begin(run.id, "approve")
        return runlog.get(run.id)

    async def test_open_session_runs_are_previewed_then_taken_over_by_the_engine_and_a_second_pass_starts_none(self):
        waits, works = self.old_session_run("T-1", waiting=True), self.old_session_run("T-2", waiting=False)
        async with self.worker:
            await self.current()
            preview = await ops.reconcile_preview(self.client, self.settings)
            lines = preview["opens"]
            self.assertEqual(lines[-1], "2 runs, none started yet")
            for run in (waits, works):
                [line] = [x for x in lines if f"for run {run.id} " in x]
                self.assertTrue(line.endswith("(taken over from a session)"), line)
            self.assertIn(" at approve", next(x for x in lines if waits.id in x))
            started = [w async for w in self.client.list_workflows("WorkflowType = 'FlowWorkflow'")]
            self.assertEqual(started, [])  # the preview started nothing
            self.assertEqual(await ops.keep_waits(self.client, self.settings), ["opened a workflow for 2 runs that had none"])
            await self.until(lambda: all(runlog.get(r.id).executor == runlog.ENGINE_EXECUTOR for r in (waits, works)),
                             "both runs taken over by the engine")
            self.assertEqual(await ops.keep_waits(self.client, self.settings), [])  # the second pass starts nothing
            watched = await ops.watch_run(self.client, self.settings, waits.id)
            self.assertEqual((watched["state"], watched["step"]), ("waits", "approve"))  # it waits open now


if __name__ == "__main__":
    unittest.main()
