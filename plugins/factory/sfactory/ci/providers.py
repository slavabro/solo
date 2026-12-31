"""The CI systems the factory can read and steer. Each is a `Provider`: it reads its system's API into the model's
types (sfactory/ci/model.py) and makes the few changes routing needs. Nothing above this layer knows which system a
project uses, so adding one (GitLab CI, Buildkite, …) is a new class here and an entry in PROVIDERS.

A provider is built for one project checkout (`root`) and its `[ci]` settings.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

from .. import excerpt
from .model import Attempt, Health, Job, Pipeline, Runner, State, Target
from .settings import CiSettings


class ProviderError(RuntimeError):
    """The CI system could not be read or changed; the message is the reason in words."""


class StartRefused(ProviderError):
    """The CI system refused to start the tests and a retry will not change that (no permission, a protected ref): the
    message names what refused. A ProviderError that is not this one is the world's, and passes."""


class ForgetRefused(ProviderError):
    """The CI system refused to drop what a start left (`Provider.forget`: a protected ref, a token that may push and
    not delete), and a retry will not change that: the message names what refused."""


class TriggerError(ProviderError):
    """A workflow of the full tests whose triggers the factory cannot rewrite without changing what the project wrote
    elsewhere: the message names the file and what to move first."""


def problem_sentence(problem: str) -> str:
    """The sentence of a trigger problem (`Provider.trigger_problems`): its first line, as the port's contract makes
    it; the block to copy after it is for the check and the refusal."""
    return problem.split("\n", 1)[0]


class Provider(ABC):
    name: str = ""

    def __init__(self, root: Path, settings: CiSettings) -> None:
        self.root = root
        self.settings = settings

    # ---- reads -------------------------------------------------------------------------------------------------

    @abstractmethod
    def pipelines(self, since: float) -> list[Pipeline]:
        """The pipelines now, newest first, without their jobs: every one not finished, whenever it started, and every
        one started at or after `since` or after the oldest unfinished one, whichever is earlier (so the newest of each
        workflow on its branch is among them)."""

    @abstractmethod
    def pipeline(self, pipeline_id: str) -> Pipeline | None:
        """One pipeline, read by its id; None when the system has no such pipeline."""

    @abstractmethod
    def pipelines_where(self, commit: str = "", branch: str = "", since: float | None = None, failed: bool = False,
                        enough: Callable[[list[Pipeline]], bool] | None = None) -> list[Pipeline]:
        """Every pipeline of `commit`, of `branch`, started at or after `since`, that failed: each one asked for,
        newest first, however many there are; with `enough`, read until what is read is enough."""

    def tests_on(self, commit: str) -> list[Pipeline]:
        """The runs of the full tests on `commit`, going or ended. A run is a workflow's by its name or by its file:
        a CI system that could not read a workflow's file on that commit names the run by the file. With no full
        tests declared here, every run of the commit."""
        tests = self.full_tests(self.ci_files(None))
        named = {name for name, _ in tests} | {path for _, path in tests}
        return [p for p in self.pipelines_where(commit=commit) if not tests or p.workflow in named]

    def ended(self, commit: str) -> tuple[Pipeline, ...]:
        """The runs of the full tests on `commit`, once it has at least one and every one of them has ended; () while
        one still goes or none shows yet. What ends a wait for that commit's verdict: checks that give none after
        this never will (`merge/checks.py` `settle`). Raises ProviderError."""
        runs = self.tests_on(commit)
        return tuple(runs) if runs and all(p.state.finished for p in runs) else ()

    @abstractmethod
    def jobs(self, pipeline: Pipeline) -> tuple[Job, ...]:
        """A pipeline's jobs (its latest attempt)."""

    @abstractmethod
    def failed_log(self, pipeline_id: str) -> str:
        """What the pipeline's failed jobs printed, whole; "" when the system keeps none."""

    def failed_logs(self, commit: str, lines: int) -> str:
        """What the failed pipelines of `commit` printed (each one's excerpt of `lines`, under its name and link); ""
        when none of them failed or the system keeps no log."""
        failed = [p for p in self.pipelines_where(commit=commit, failed=True) if p.state is State.FAILED]
        return "\n\n".join(f"{p.workflow} ({p.url or p.id}):\n{excerpt.excerpt(self.failed_log(p.id), lines, p.url or p.id)}"
                           for p in failed)

    def suite_files(self) -> dict[str, str]:
        """The workflow files that run `[ci.suites]` in shards, by path; none for a system that has not got them."""
        return {}

    def branch_problems(self, files: dict[str, str], branch: str) -> list[str]:
        """Why a push to `branch` would start no CI run (the lane's candidates run their checks on such a branch);
        none when it would, or the system cannot tell."""
        return []

    def concurrency_problems(self, files: dict[str, str]) -> list[str]:
        """Why a pull request's superseded runs would keep going (a new push does not cancel them); none when they
        would not, or the system cannot tell."""
        return []

    def suite_problems(self, files: dict[str, str]) -> list[str]:
        """Why a declared suite would not run in shards; none when it would, or none are declared."""
        return []

    @abstractmethod
    def runners(self) -> list[Runner]:
        """The project's own runners, as the CI system sees them."""

    @abstractmethod
    def health(self, target: Target, runners: list[Runner], now: float) -> Health:
        """Whether `target` can take jobs now."""

    @abstractmethod
    def live(self) -> dict[str, str]:
        """The routing state kept in the CI system: `order` (a live override, "" for none) and `target` (where new
        runs go; "" before the controller first set it)."""

    @abstractmethod
    def routes_to(self, live: dict[str, str], target: Target) -> bool:
        """Whether the routing state read by `live` sends new runs to `target` (all of it, not only its name)."""

    # ---- changes -----------------------------------------------------------------------------------------------

    @abstractmethod
    def route(self, target: Target) -> None:
        """Send new runs to `target`."""

    @abstractmethod
    def set_order(self, order: tuple[str, ...] | None) -> None:
        """Keep a live order (None: back to the project's file)."""

    @abstractmethod
    def rerun(self, pipeline: Pipeline) -> None:
        """Cancel the pipeline if it still runs, then run it again (a new attempt is placed again)."""

    # ---- the full tests ---------------------------------------------------------------------------------------------

    @abstractmethod
    def full_tests(self, files: dict[str, str]) -> tuple[tuple[str, str], ...]:
        """The workflows that make the project's full tests, as (the name its runs carry, its file), from the CI
        files `files` (`ci_files`): the one answer to "which runs are the full tests" (ci/fulltests.py asks it). ()
        when no workflow is known as them. All of them: a later reading by groups is an added argument whose default
        is all."""

    @abstractmethod
    def start(self, commit: str, name: str) -> bool:
        """Make the full tests run on `commit`, under `name` (a pull request's number for the lane's candidate,
        `pr-<number>` for a flow's test step, or the default branch's name): the one way the factory starts them.
        False, and nothing started, when the commit has a run of the full tests already, going or ended: a commit is
        tested once, and running it again is `rerun`'s. True when it started them, or when a start of the same commit
        under the same name is on its way and its run does not show yet (nothing new is started then either). The same
        commit under the same name twice starts nothing new. The start carries the commit's change (what it changes
        where it leaves the default branch, or against its parent once it is on it), whether or not the commit is on
        the CI system already, so a workflow that filters by path starts exactly when that change touches what it
        tests; it puts the commit where every checkout can fetch it. StartRefused when the CI system refused for good;
        ProviderError when it could not be reached. Every start runs all of the full tests: naming groups later is an
        added argument whose default is all, so no caller changes."""

    @abstractmethod
    def started_as(self, pipeline: Pipeline) -> str | None:
        """The name `start` was given for the run `pipeline` (a pull request's number, `pr-<number>`, the default
        branch's name); None for a run `start` did not start (a push, a pull request's own trigger). The measure tells
        where a run happened by it, never by how this CI system starts one."""

    @abstractmethod
    def forget(self, name: str) -> None:
        """Drop whatever `start` left under `name` once nothing reads it (a pull request landed, put out or closed): the
        other half of `start`. Nothing left under it is no error; ForgetRefused when the CI system refused for good;
        ProviderError when it could not be reached. It returns only once the name is dropped."""

    @abstractmethod
    def names_left(self) -> tuple[str, ...]:
        """The names `start` left something under that `forget` has not dropped, whatever they were started for: what
        the landing's pass reads to forget the names of pull requests that ended outside the lane and outside a running
        test step (merge/lane.py `sweep`). ProviderError when the CI system could not be reached."""

    @abstractmethod
    def full_tests_rule(self) -> str:
        """What makes a workflow count as the full tests in this CI system, and how to make one so, in words (one
        clause, no full stop): what a face says when none is known."""

    @abstractmethod
    def attempts(self, pipeline: Pipeline) -> tuple[Attempt, ...]:
        """The earlier attempts of a run the CI system ran again (`pipeline.attempt` > 1), oldest first: how each
        ended, its failed jobs, its job-minutes and its failed jobs' log (read once: the memory keeps only the tests it
        names). () for a first attempt."""

    @abstractmethod
    def attempts_calls(self, pipeline: Pipeline) -> int:
        """The most calls `attempts(pipeline)` makes of the CI system (0 for a first attempt): what a read's round of
        calls (ci/control.py `Round`) charges for it."""

    @abstractmethod
    def trigger_files(self, files: dict[str, str], default_branch: str) -> dict[str, str]:
        """The full tests' workflows among the CI files `files` (`ci_files`) whose triggers differ from the factory's,
        each rewritten: they start the full tests only where `start` does, and on every push to a pull request when
        the settings' `pull_requests` is on. Only what the factory owns changes, and only in the workflows
        `full_tests` names, which it still names afterwards; one that already starts them only there, however it
        spells it, is not returned, so applied to its own output it returns {}. TriggerError, naming the file, when one
        cannot be rewritten without changing what the project wrote elsewhere."""

    @abstractmethod
    def trigger_problems(self, files: dict[str, str], default_branch: str) -> list[str]:
        """Each way `files` start the full tests other than the factory's, in words that name the file, what differs
        and how to fix it: a workflow of them that also starts them elsewhere, one that does not start them on pull
        requests when the settings' `pull_requests` asks it, one the factory cannot rewrite, and a workflow that waits
        on their runs where they no longer run. Exactly the full tests' workflows `trigger_files` returns are named
        among them; none of those once its output is written. A problem's first line is its whole sentence (it names
        the file, and does not lead into what follows: `problem_sentence`); any lines after it are a block to copy,
        which the check and the refusal print and a one-sentence summary leaves out."""

    @abstractmethod
    def never_run_problems(self, files: dict[str, str]) -> list[str]:
        """Each part of a workflow of the full tests among `files` that never runs where the factory starts them, in
        one sentence that names the file and the part and says why: a job or step that runs only on a pull request,
        while the settings' `pull_requests` is off. Only what the reading is sure of is named; nothing when
        `pull_requests` is on."""

    @abstractmethod
    def trigger_words(self, text: str) -> str:
        """What starts the full tests in the workflow `text` (one of `ci_files`), of what the factory owns, in plain
        words: "a push to main and lane/**, and every push to a pull request". What a rewrite's confirm page shows
        before and after, so it differs between a workflow `trigger_files` rewrites and its rewrite, and between the
        rewrites with `pull_requests` off and on."""

    @abstractmethod
    def plumbing(self) -> tuple[str, ...]:
        """Names (globs) of the jobs this provider adds to run CI itself (its router): folded away, never a stage."""

    # ---- the project's files -----------------------------------------------------------------------------------

    @abstractmethod
    def router_files(self) -> dict[str, str]:
        """The files that make the project's jobs take their runner from the routing state: repo path → text."""

    @abstractmethod
    def router_problems(self, files: dict[str, str]) -> list[str]:
        """Given the project's CI files (repo path → text), why its jobs would not follow the routing state."""

    @abstractmethod
    def configured(self) -> bool:
        """Whether the CI system runs anything for the repo at all (a workflow that is on): asked when a head has no
        checks, so a wait for CI that can never come ends at once."""

    @abstractmethod
    def ci_files(self, ref: str | None) -> dict[str, str]:
        """The project's CI files at `ref`, or in the checkout when None (repo path → text)."""


def providers() -> dict[str, type[Provider]]:
    from .github import GitHubActions

    return {GitHubActions.name: GitHubActions}


PROVIDERS = ("github-actions",)  # the names settings accept; providers() maps them to classes (a test keeps them equal)


def for_project(root: Path, settings: CiSettings) -> Provider:
    return providers()[settings.provider](root, settings)
