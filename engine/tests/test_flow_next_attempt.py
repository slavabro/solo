"""A step's own session that goes on into a new attempt is told that attempt's folder and the files it must make there
(flow.attempt_lines, the one owner). By the code's syntax tree: every prompt that continues a session (a FlowNext that
resumes one) is built by a function of the owner's, and each of those tells the attempt's lines; a new way to continue a
session that builds its own text fails here, by file and line, whether or not a test reaches it. By the real flow_next,
with no Temporal server and no agent: a run in each state that continues a session (the world failed its last try, the
machine slept through it, a person's yes with nothing sent back) gets a prompt naming the new attempt's folder; an
answer to the step's own question (the same attempt) keeps its words; a fresh step resumes nothing.
Run: (cd engine && python -m unittest tests.test_flow_next_attempt)"""

from __future__ import annotations

import ast
import asyncio
import json
import os
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

from engine.activities import flows as flow_acts
from engine.factory import agentsession, endingsources, install, outputs, runlog
from engine.factory import flow as factory_flow
from engine.factory import starts as factory_starts
from engine.models import FlowRef, FlowStepInput
from engine.settings import EngineSettings
from tests.repo_fixture import git
from tests.test_flow_engine import as_workflow, make_flow_repo

ROOT = Path(__file__).resolve().parents[2]
TREES = (ROOT / "plugins" / "factory" / "sfactory", ROOT / "engine" / "engine", ROOT / "runtime" / "factory_runtime")
FLOW = "plugins/factory/sfactory/flow.py"
CONTINUES = {"go_on_after_world", "go_on_after_sleep", "goes_on"}  # each continues a session into a new attempt
SAME_ATTEMPT = {"answer_prompt"}  # a person's answer to the step's own question: its session's attempt goes on
TELLS = "_continued"  # what each of CONTINUES builds its text with: the said words, then the attempt's lines
OWNER = "attempt_lines"


def modules() -> Iterator[tuple[str, ast.Module]]:
    for top in TREES:
        for path in sorted(top.rglob("*.py")):
            if "tests" not in path.parts:
                yield str(path.relative_to(ROOT)), ast.parse(path.read_text(), str(path))


def called(node: ast.AST) -> str:
    """The name a call calls (`f(…)` or `mod.f(…)`); "" for anything else."""
    if not isinstance(node, ast.Call):
        return ""
    return node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id if isinstance(node.func, ast.Name) else ""


def calls(fn: ast.AST) -> set[str]:
    return {called(n) for n in ast.walk(fn)} - {""}


def keyword(call: ast.Call, name: str) -> ast.AST | None:
    return next((k.value for k in call.keywords if k.arg == name), None)


def resumed_prompts(tree: ast.AST) -> list[tuple[int, str]]:
    """Each place a function that builds a FlowNext resuming a session (`resume=` naming a variable, its fallback) sets
    that variable, with the text its prompt (`prompt=`) is set to in the same statement: (line, what breaks the rule),
    "" when the prompt comes from a function of CONTINUES or SAME_ATTEMPT (or a name bound from one)."""
    found: list[tuple[int, str]] = []
    for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        nexts = [n for n in ast.walk(fn) if isinstance(n, ast.Call) and called(n) == "FlowNext" and keyword(n, "resume")]
        if not nexts or any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n is not fn and
                            any(c in ast.walk(n) for c in nexts) for n in ast.walk(fn)):
            continue  # not this function's own FlowNext: the nested function that builds it is walked itself
        resume, prompt = keyword(nexts[0], "resume"), keyword(nexts[0], "prompt")
        fallback = {n.id for n in ast.walk(resume) if isinstance(n, ast.Name)}  # type: ignore[arg-type]
        said = prompt.id if isinstance(prompt, ast.Name) else ""
        bound = {n.target.id: n.value for n in ast.walk(fn) if isinstance(n, ast.NamedExpr)
                 and isinstance(n.target, ast.Name)}
        bound |= {t.id: n.value for n in ast.walk(fn) if isinstance(n, ast.Assign) for t in n.targets
                  if isinstance(t, ast.Name)}

        def allowed(value: ast.AST) -> bool:
            value = bound.get(value.id, value) if isinstance(value, ast.Name) else value
            return called(value) in CONTINUES | SAME_ATTEMPT

        for node in (n for n in ast.walk(fn) if isinstance(n, ast.Assign)):
            for target in node.targets:
                pairs = (list(zip(target.elts, node.value.elts)) if isinstance(target, ast.Tuple)
                         and isinstance(node.value, ast.Tuple) else [(target, node.value)])
                sets = {t.id: v for t, v in pairs if isinstance(t, ast.Name)}
                if not fallback & set(sets) or all(isinstance(sets[f], ast.Constant) and not sets[f].value
                                                   for f in fallback & set(sets)):
                    continue  # it does not set the fallback, or sets it empty: no session is resumed
                if said not in sets:
                    found.append((node.lineno, "resumes a session without setting its prompt in the same statement"))
                elif not allowed(sets[said]):
                    found.append((node.lineno, f"resumes a session with `{ast.unparse(sets[said])}`, not a prompt of "
                                               f"{sorted(CONTINUES | SAME_ATTEMPT)}"))
    return found


class EveryContinuedSessionIsToldItsAttempt(unittest.TestCase):
    def test_every_prompt_that_resumes_a_session_comes_from_the_owner(self):
        breaches = [f"{name}:{line}: {why}" for name, tree in modules() for line, why in resumed_prompts(tree)]
        self.assertEqual(breaches, [], "a prompt that continues a session into a new attempt is built by a function "
                                       "that tells the attempt's lines (flow._continued)")

    def test_each_continuing_prompt_tells_the_attempts_lines_and_the_first_prompt_does_too(self):
        tree = ast.parse((ROOT / FLOW).read_text())
        fns = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        for name in sorted(CONTINUES):
            with self.subTest(name):
                self.assertIn(TELLS, calls(fns[name]))
        self.assertIn(OWNER, calls(fns[TELLS]))
        self.assertIn(OWNER, calls(fns["context"]))
        self.assertIn("to_make", calls(fns[OWNER]))  # what must be made, and where: told as the ending tells it
        self.assertIn("to_make", {called(n) for f in ("_close_outputs", "check_record", "_execute")
                                  for n in ast.walk(fns[f])})

    def test_the_guard_sees_a_new_way_to_continue_a_session(self):
        """The guard itself, on code that adds a branch with its own text: it is not silent because it sees nothing."""
        tree = ast.parse("def flow_next():\n"
                         "    def go():\n"
                         "        prompt = fallback = ''\n"
                         "        if a:\n"
                         "            prompt, fallback = flow.go_on_after_world(p, e, r, 2), prompt\n"
                         "        elif b and (going_on := flow.goes_on(p, r, e, 2)):\n"
                         "            prompt, fallback = going_on, prompt\n"
                         "        elif c:\n"
                         "            prompt, fallback = 'Go on.', prompt\n"
                         "        elif d:\n"
                         "            fallback = prompt\n"
                         "        return FlowNext(prompt=prompt, resume=bool(fallback), fallback_prompt=fallback)\n")
        self.assertEqual([line for line, _ in resumed_prompts(tree)], [9, 11])


PLAN = {"name": "Attempts", "runs_in": ["engine"], "triggers": [{"manual": True}],
        "steps": [{"id": "plan", "block": "repo:plan", "makes": ["plan.md"]},
                  {"id": "scope", "block": "repo:scope", "exits": {"widened": "plan"}}]}
SCOPE = 'kind = "script"\nname = "Scope"\ndoes = "Says what widened."\nrun = ["true"]\nruns_in = ["engine"]\n' \
        'outcomes = ["widened"]\n'


class FlowNextTellsTheAttempt(unittest.TestCase):
    """The real flow_next, as an activity outside a worker, over a run the run log puts in each state."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo = make_flow_repo(self.base)
        (self.repo / ".factory/blocks/scope.toml").write_text(SCOPE)
        (self.repo / ".factory/processes/attempts.json").write_text(json.dumps(PLAN))
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "attempts", cwd=self.repo)
        git("push", "-q", "origin", "main", cwd=self.repo)
        toml = self.base / "engine.toml"
        toml.write_text(f'repos = ["{self.repo}"]\ntime_zone = "UTC"\nunattended = false\n')
        for patch in (mock.patch.object(install, "SETTINGS", toml),
                      mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(self.base / "state"),
                                                   "FACTORY_RUNS_DB": str(self.base / "runs.db")})):
            patch.start()
            self.addCleanup(patch.stop)
        self.settings = EngineSettings(repos=(str(self.repo),), time_zone="UTC")
        self.ref = FlowRef(repo=str(self.repo), project_id="local/demo", process="attempts")
        with flow_acts.merged(self.ref) as project:
            self.run_id = factory_starts.begin(project, "attempts", "engine", root=str(self.repo), who="cli").id

    def next(self):  # noqa: ANN201 — the activity's FlowNext
        acts = flow_acts.FlowActivities(None, self.settings)  # type: ignore[arg-type]
        return asyncio.run(as_workflow("").run(acts.flow_next, FlowStepInput(ref=self.ref, run_id=self.run_id)))

    def plan_ends(self, result: str, cause: str = "") -> None:
        runlog.begin(self.run_id, "plan")
        ending = {"interrupted": endingsources.EngineSource().ending(endingsources.EngineFact(
                      "", "slept", since="2026-12-01T02:10:00+00:00", until="2026-12-01T07:40:00+00:00")),
                  "failed": factory_flow.not_ready("Plan", runlog.WORLD, "the network went away", 20)}.get(result)
        runlog.end(self.run_id, result, cause=cause, ending=ending)

    def assertToldItsAttempt(self, got, attempt: int) -> None:  # noqa: ANN001, N802
        self.assertEqual((got.step, got.resume, got.attempt), ("plan", True, attempt))
        self.assertIn(f"\nAttempt {attempt}: save any file worth keeping (for a later step, or for the person who "
                      f"decides) in {outputs.folder(self.run_id, 'plan', attempt)};", got.prompt)
        self.assertIn("\nThis step must save there: plan.md.", got.prompt)
        self.assertNotIn(str(outputs.folder(self.run_id, "plan", attempt - 1)), got.prompt)

    def test_after_the_world_failed_its_last_try(self):
        self.plan_ends("failed", runlog.WORLD)
        got = self.next()
        self.assertToldItsAttempt(got, 2)
        self.assertTrue(got.prompt.startswith("Your session was stopped by a failure outside the change"))

    def test_after_the_machine_slept_through_its_last_try(self):
        self.plan_ends("interrupted")
        got = self.next()
        self.assertToldItsAttempt(got, 2)
        self.assertTrue(got.prompt.startswith("Your session was cut off while the machine slept"))

    def test_after_a_yes_with_nothing_sent_back(self):
        self.plan_ends("ok")
        runlog.begin(self.run_id, "scope")
        runlog.end(self.run_id, "ok", cause="widened")
        got = self.next()
        self.assertToldItsAttempt(got, 2)
        self.assertTrue(got.prompt.startswith("This step runs again. What sent it back:"))

    def test_an_answer_to_its_own_question_keeps_its_words(self):
        runlog.begin(self.run_id, "plan")  # its attempt stays open, its session asked
        agentsession.ask(self.run_id, "plan", "Which table is the source?")
        agentsession.answer(self.run_id, "plan", "The orders table", "cli")
        got = self.next()
        self.assertEqual((got.resume, got.attempt), (True, 1))
        self.assertEqual(got.prompt, factory_flow.answer_prompt(self.run_id, "plan"))

    def test_a_fresh_step_resumes_nothing(self):
        got = self.next()
        self.assertEqual((got.step, got.resume, got.attempt), ("plan", False, 1))


if __name__ == "__main__":
    unittest.main()
