"""A project's CI as the factory holds it (ci/store.py): the port's reads of what goes on, answered from the copy the
CI feed keeps (ci/feed.py), so a face never waits on the CI system and never spends its calls. What is not such a read
(the project's files and the rules about them, and every change) is the CI system's own port, unchanged.

A face takes it from `control.reader`, which gives the CI system itself where no feed keeps a copy (a machine with no
engine). What flows and control loops act on (the tick, a test step's wait, the lane, support) is never this: they ask
the CI system (`providers.for_project`).

One thing is asked through: a run the copy does not hold (older than the record's window, or started since the last
read) and a held run's jobs not read yet are asked of the CI system once, and a finished run's jobs are then held.
"""

from __future__ import annotations

from collections.abc import Callable

from .model import Attempt, Health, Job, Pipeline, Runner, State, Target
from .providers import Provider
from .store import CONFIGURED, TIP, CiStore, Feed


class Held(Provider):
    def __init__(self, system: Provider, project: str, store: CiStore | None = None) -> None:
        super().__init__(system.root, system.settings)
        self.name = system.name
        self.system, self.project, self.store = system, project, store or CiStore()

    # ---- what goes on: from the copy -----------------------------------------------------------------------------

    def pipelines(self, since: float) -> list[Pipeline]:
        going = self.store.runs(self.project, unfinished=True)
        start = min([since, *(p.created for p in going if p.created is not None)])
        found = {p.id: p for p in [*going, *self.store.runs(self.project, since=start)]}
        return sorted(found.values(), key=lambda p: p.created or 0.0, reverse=True)

    def pipeline(self, pipeline_id: str) -> Pipeline | None:
        return self.store.run(self.project, pipeline_id) or self.system.pipeline(pipeline_id)

    def pipelines_where(self, commit: str = "", branch: str = "", since: float | None = None, failed: bool = False,
                        enough: Callable[[list[Pipeline]], bool] | None = None) -> list[Pipeline]:
        return [p for p in self.store.runs(self.project, since=since)
                if (not commit or p.commit == commit) and (not branch or p.branch == branch)
                and (not failed or p.state is State.FAILED)]

    def jobs(self, pipeline: Pipeline) -> tuple[Job, ...]:
        [held] = self.store.jobs(self.project, [pipeline])
        if held is not None:
            return held
        jobs = self.system.jobs(pipeline)
        if pipeline.state.finished and all(j.state.finished for j in jobs):
            self.store.hold_jobs(self.project, pipeline, jobs)
        return jobs

    def attempts(self, pipeline: Pipeline) -> tuple[Attempt, ...]:
        [held] = self.store.attempts(self.project, [pipeline])
        return held if held is not None else self.system.attempts(pipeline)

    def runners(self) -> list[Runner]:
        kept = self.store.routing(self.project)
        return list(kept.runners) if kept is not None else self.system.runners()

    def live(self) -> dict[str, str]:
        kept = self.store.routing(self.project)
        return dict(kept.live) if kept is not None else self.system.live()

    def health(self, target: Target, runners: list[Runner], now: float) -> Health:
        kept = self.store.routing(self.project)
        if kept is not None and target.name in kept.health:
            return kept.health[target.name]
        return self.system.health(target, runners, now)

    def configured(self) -> bool:
        kept = self.store.now(self.project, CONFIGURED)
        return bool(kept) if kept is not None else self.system.configured()

    def tip(self) -> tuple[str, str, str] | None:
        """The default branch's newest commit and its tests as last read (control.tip_of); None when never read."""
        kept = self.store.now(self.project, TIP)
        return (kept["sha"], kept["ci"], kept["error"]) if kept is not None else None

    def behind(self) -> str:
        """Why the copy is not what the CI system says now, in words; "" while its feed's last read succeeded."""
        feed = self.store.feed(self.project) or Feed(self.project)
        return (f"the CI system could not be read ({feed.error}): this is what it said last" if feed.error else "")

    # ---- everything else: the CI system's own port ---------------------------------------------------------------

    def failed_log(self, pipeline_id: str) -> str:
        return self.system.failed_log(pipeline_id)

    def suite_files(self) -> dict[str, str]:
        return self.system.suite_files()

    def branch_problems(self, files: dict[str, str], branch: str) -> list[str]:
        return self.system.branch_problems(files, branch)

    def concurrency_problems(self, files: dict[str, str]) -> list[str]:
        return self.system.concurrency_problems(files)

    def suite_problems(self, files: dict[str, str]) -> list[str]:
        return self.system.suite_problems(files)

    def routes_to(self, live: dict[str, str], target: Target) -> bool:
        return self.system.routes_to(live, target)

    def route(self, target: Target) -> None:
        self.system.route(target)

    def set_order(self, order: tuple[str, ...] | None) -> None:
        self.system.set_order(order)

    def rerun(self, pipeline: Pipeline) -> None:
        self.system.rerun(pipeline)

    def full_tests(self, files: dict[str, str]) -> tuple[tuple[str, str], ...]:
        return self.system.full_tests(files)

    def start(self, commit: str, name: str) -> bool:
        return self.system.start(commit, name)

    def started_as(self, pipeline: Pipeline) -> str | None:
        return self.system.started_as(pipeline)

    def forget(self, name: str) -> None:
        self.system.forget(name)

    def names_left(self) -> tuple[str, ...]:
        return self.system.names_left()

    def full_tests_rule(self) -> str:
        return self.system.full_tests_rule()

    def attempts_calls(self, pipeline: Pipeline) -> int:
        return self.system.attempts_calls(pipeline)

    def trigger_files(self, files: dict[str, str], default_branch: str) -> dict[str, str]:
        return self.system.trigger_files(files, default_branch)

    def trigger_problems(self, files: dict[str, str], default_branch: str) -> list[str]:
        return self.system.trigger_problems(files, default_branch)

    def never_run_problems(self, files: dict[str, str]) -> list[str]:
        return self.system.never_run_problems(files)

    def trigger_words(self, text: str) -> str:
        return self.system.trigger_words(text)

    def plumbing(self) -> tuple[str, ...]:
        return self.system.plumbing()

    def router_files(self) -> dict[str, str]:
        return self.system.router_files()

    def router_problems(self, files: dict[str, str]) -> list[str]:
        return self.system.router_problems(files)

    def ci_files(self, ref: str | None) -> dict[str, str]:
        return self.system.ci_files(ref)
