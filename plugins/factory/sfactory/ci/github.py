"""GitHub Actions as a CI provider, through the `gh` CLI (its login; no token of the factory's own).

Routing lives in repository variables, because GitHub reads a job's `runs-on` before any runner exists (with no
Actions minutes left, no hosted job could run to make the decision):

    FACTORY_CI_TARGET   the target new runs go to (its name; for people and the Desk)
    FACTORY_CI_LIGHT    JSON runs-on of short, single-threaded jobs on that target
    FACTORY_CI_HEAVY    JSON runs-on of test tiers and multi-threaded jobs on that target
    FACTORY_CI_ORDER    a live order of targets ("pool,hosted"); absent = the project's .factory.toml

The router workflow (`router_files`, written by `factory ci init`) is the first job of every workflow: it reads the
variables once per run, so every job of a run lands on the same target, and a fork's pull request never reaches a
pool. Every other job takes `runs-on: ${{ fromJSON(needs.<router>.outputs.light|heavy) }}`.

A hosted target is down while GitHub's status page reports an Actions outage; a pool is down while none of its runners
is online. A hosted target GitHub refused on billing is CI control's state (policy.hold_refused).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .. import atonce, confighome, gitfacts, runner
from .. import gh as gh_mod
from .model import Attempt, Health, Job, Kind, Pipeline, Runner, State, Target
from .providers import ForgetRefused, Provider, ProviderError, StartRefused, TriggerError
from .settings import CiSettings

VAR_TARGET, VAR_LIGHT, VAR_HEAVY, VAR_ORDER = "FACTORY_CI_TARGET", "FACTORY_CI_LIGHT", "FACTORY_CI_HEAVY", "FACTORY_CI_ORDER"
ROUTER_PATH = ".github/workflows/factory-ci-router.yml"
SUITE_PATH = ".github/workflows/factory-ci-suite.yml"
ROUTER_JOB = "Pick runner"  # the router's job name: the check name deployers and gates already know
WORKFLOWS = ".github/workflows/"
STATUS_URL = "https://www.githubstatus.com/api/v2/components.json"
DOWN = {"partial_outage", "major_outage"}
# GitHub's annotation on a job it would not start: "…recent account payments have failed or your spending limit
# needs to be increased…" — money, not code.
BILLING = re.compile(r"spending limit|billing|payments? (have )?failed", re.IGNORECASE)
RUNS_ON = re.compile(r"^\s*runs-on:\s*(\S.*)$")

Run = Callable[..., subprocess.CompletedProcess[str]]
# A finished pipeline's jobs never change: kept across reads (by checkout, run and attempt) while the newest list read
# (`pipelines`) still shows the run.
_finished: dict[tuple[str, str, int], tuple[Job, ...]] = {}
_finished_lock = threading.Lock()


NAME_LINE = re.compile(r"^name:\s*['\"]?(?P<name>[^'\"#\n]+?)['\"]?\s*(#.*)?$", re.MULTILINE)
LANE_PROBE = "lane/0"  # a lane branch, as Provider.start pushes one: a workflow whose push filters take it is the full tests'
# What `start` pushes first: where the change starts, on a commit that changes nothing and whose message carries GitHub's
# own words for a push that starts no workflow ("Skipping workflow runs"), so no workflow tests the default branch's
# commit again. The push after it moves the branch to the commit, and GitHub reads that push's change (its `paths`
# filters) between the two: exactly what the commit changes. A branch made at a commit already on GitHub (a pull
# request's head) would carry no change, and a workflow with a `paths` filter would start nothing.
STANDS = "[skip ci] where the change starts: the push after this one starts the full tests"


def workflow_name(path: str, text: str) -> str:
    """The name a workflow's runs carry: its top-level `name:`, else its path, as GitHub names it."""
    found = NAME_LINE.search(text)
    return found.group("name").strip() if found else path


def iso(stamp: object) -> float | None:
    if not isinstance(stamp, str) or not stamp:
        return None
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


# the calls `attempts` makes for each earlier attempt: the attempt, its jobs (one page: up to gh.PER_PAGE jobs), and its
# failed jobs' log when a job failed
ATTEMPT_CALLS = len(("attempt", "jobs", "log"))
# source: GitHub REST API, "List workflow runs for a repository": the `status` values of a run that has not completed
UNFINISHED = ("queued", "waiting", "pending", "requested", "action_required", "in_progress")
# The most runs GitHub gives of a filtered list, however many `total_count` says: "This endpoint will return up to
# 1,000 results for each search when using the following parameters: actor, branch, check_suite_id, created, event,
# head_sha, status"; every query `_where` asks names one of them, and it reads on past the cap by `created`
FILTERED_RUNS = 1000  # source: GitHub REST API, "List workflow runs for a repository"


def state_of(status: object, conclusion: object) -> State:
    if status in UNFINISHED and status != "in_progress":
        return State.QUEUED
    if status == "in_progress":
        return State.RUNNING
    return {"success": State.PASSED, "neutral": State.PASSED, "skipped": State.SKIPPED,
            "cancelled": State.CANCELLED}.get(str(conclusion), State.FAILED)


def runs_on_json(target: Target, weight: str) -> str:
    return json.dumps(target.runs_on(weight), separators=(",", ":"))


def actions_status(fetch: Callable[[str], bytes] | None = None) -> str:
    """GitHub's own word for Actions (operational, degraded_performance, partial_outage, major_outage), or "" when the
    status page could not be read. A provider reads it once a pass (one provider is one pass)."""
    try:
        raw = (fetch or _fetch)(STATUS_URL)
        components = json.loads(raw).get("components", [])
        word = next((str(c.get("status", "")) for c in components if c.get("name") == "Actions"), "")
    except Exception:  # noqa: BLE001 — the status page is one signal; unread, it says nothing
        word = ""
    return word


def _fetch(url: str) -> bytes:
    """With curl, which uses the system's certificates (a python.org Python on macOS ships none of its own)."""
    out = subprocess.run(["curl", "-fsS", "--max-filesize", "1000000", url], capture_output=True,
                         timeout=runner.liveness_bound(), stdin=subprocess.DEVNULL)  # unanswered that long: gone
    if out.returncode:
        raise OSError(out.stderr.decode(errors="replace").strip()[:200] or f"curl exit {out.returncode}")
    return out.stdout


def _pipeline(r: dict[str, Any]) -> Pipeline:
    """A workflow run as GitHub's REST API gives it, as the model's pipeline."""
    return Pipeline(
        id=str(r["id"]), workflow=str(r.get("name") or ""), state=state_of(r.get("status"), r.get("conclusion")),
        branch=str(r.get("head_branch") or ""), commit=str(r.get("head_sha") or ""),
        event=str(r.get("event") or ""), title=str(r.get("display_title") or ""),
        created=iso(r.get("run_started_at") or r.get("created_at")), updated=iso(r.get("updated_at")),
        url=str(r.get("html_url") or ""), attempt=int(r.get("run_attempt") or 1))


class GitHubActions(Provider):
    name = "github-actions"

    def __init__(self, root: Path, settings: CiSettings, run: Run = subprocess.run,
                 status: Callable[[], str] = actions_status, sleep: Callable[[float], None] = time.sleep) -> None:
        super().__init__(root, settings)
        self._run, self._status, self._sleep = run, status, sleep
        self._pipelines: dict[float, list[Pipeline]] = {}
        self._jobs: dict[tuple[str, int, float | None], tuple[Job, ...]] = {}
        self._word: str | None = None  # GitHub's status for Actions, read once a pass (one provider is one pass)

    # ---- gh ----------------------------------------------------------------------------------------------------

    def gh(self, *args: str, method: str = "GET", fields: dict[str, str] | None = None) -> Any:
        """`gh api` in the checkout (sfactory/gh.py), its refusal as a ProviderError."""
        try:
            return gh_mod.api(self.root, *args, method=method, fields=fields, run_=self._run)
        except gh_mod.GhError as e:
            raise ProviderError(str(e)) from None

    def every(self, path: str, key: str) -> list[Any]:
        """Every item of a REST list (sfactory/gh.py `api_all`), its refusal as a ProviderError."""
        try:
            return gh_mod.api_all(self.root, path, key, run_=self._run)
        except gh_mod.GhError as e:
            raise ProviderError(str(e)) from None

    # ---- reads -------------------------------------------------------------------------------------------------

    def pipelines(self, since: float) -> list[Pipeline]:
        if since in self._pipelines:
            return self._pipelines[since]
        going = [p for by in atonce.run(lambda status: self._where([("status", status)]), UNFINISHED,
                                         atonce.machine().remote) for p in by]  # each status asked, side by side
        start = min([since, *(p.created for p in going if p.created is not None)])
        found = {p.id: p for p in [*going, *self.pipelines_where(since=start)]}  # a run's newest word wins
        out = sorted(found.values(), key=lambda p: p.created or 0.0, reverse=True)
        self._pipelines[since] = out
        shown = {p.id for p in out}
        with _finished_lock:  # what the list shows is what is worth keeping: a run gone from it is not read again
            for key in [k for k in _finished if k[0] == str(self.root) and k[1] not in shown]:
                del _finished[key]
        return out

    def pipeline(self, pipeline_id: str) -> Pipeline | None:
        try:
            return _pipeline(self.gh(f"repos/{{owner}}/{{repo}}/actions/runs/{quote(pipeline_id, safe='')}") or {})
        except ProviderError as e:
            if gh_mod.missing(gh_mod.GhError(str(e))):
                return None
            raise

    def pipelines_where(self, commit: str = "", branch: str = "", since: float | None = None, failed: bool = False,
                        enough: Callable[[list[Pipeline]], bool] | None = None) -> list[Pipeline]:
        query = [("head_sha", commit), ("branch", branch), ("status", "failure" if failed else "")]
        start = "" if since is None else datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return self._where([(k, v) for k, v in query if v], start, enough)

    def _where(self, query: list[tuple[str, str]], since: str = "",
               enough: Callable[[list[Pipeline]], bool] | None = None) -> list[Pipeline]:
        """The runs a query lists (`query`, created at or after `since` when given), newest first, each once
        (sfactory/gh.py `api_all`, the one pager: the pages side by side when GitHub gives the list's length); with
        `enough`, a page at a time to the page it says is enough (`enough` reads every run listed so far). GitHub gives
        at most FILTERED_RUNS runs of a filtered list: a window that came back with fewer runs than its pages said it
        holds is read on from its oldest run (`created` up to that run's time; the run at the edge comes twice and is
        kept once), so every run is read however many the list holds. ProviderError when more runs than that share one
        second, which GitHub gives no way past: a list cut there is never shown as whole."""
        raw: list[Any] = []
        listed: list[Pipeline] = []
        seen: set[str] = set()
        enough_said = False

        def reached(items: list[Any]) -> bool:
            nonlocal enough_said
            for r in items:
                if str(r.get("id")) not in seen:
                    seen.add(str(r.get("id")))
                    listed.append(_pipeline(r))
            enough_said = enough is not None and enough(listed)
            return enough_said
        counted = 0  # the most runs a page of this window said the list holds (`total_count`)

        def read(path: str) -> Any:
            nonlocal counted
            got = self.gh(path)
            if isinstance(got, dict) and isinstance(got.get("total_count"), int):
                counted = max(counted, got["total_count"])
            return got
        upto = ""
        while True:
            created = f"{since}..{upto}" if since and upto else f"<={upto}" if upto else f">={since}" if since else ""
            asked = "&".join(f"{k}={quote(v, safe='')}" for k, v in [*query, ("created", created)] if v)
            path = f"repos/{{owner}}/{{repo}}/actions/runs{'?' if asked else ''}{asked}"
            counted = 0
            window = gh_mod.api_all(self.root, path, "workflow_runs", until=reached if enough is not None else None,
                                    get=read, most=FILTERED_RUNS if asked else None)
            raw += window
            if not asked or counted <= len(window) or enough_said:
                return [_pipeline(r) for r in gh_mod.once(raw)]
            oldest = min(str(r.get("created_at") or "") for r in window)
            if oldest == upto or not oldest:
                raise ProviderError(f"GitHub lists more than {FILTERED_RUNS} runs created at {oldest or 'one time'} "
                                    "and gives no way to read past them, so this list of runs is not whole")
            upto = oldest

    def jobs(self, pipeline: Pipeline) -> tuple[Job, ...]:
        key = (pipeline.id, pipeline.attempt, pipeline.updated)
        if key in self._jobs:
            return self._jobs[key]
        done = (str(self.root), pipeline.id, pipeline.attempt)
        with _finished_lock:
            kept = _finished.get(done) if pipeline.state.finished else None
        if kept is not None:
            return kept
        jobs = tuple(self._job(j) for j in self.every(f"repos/{{owner}}/{{repo}}/actions/runs/{pipeline.id}/jobs"
                                                      "?filter=latest", "jobs"))
        self._jobs[key] = jobs
        if pipeline.state.finished and all(j.state.finished for j in jobs):
            with _finished_lock:
                _finished[done] = jobs
        return jobs

    def failed_log(self, pipeline_id: str) -> str:
        try:
            done = gh_mod.call(self.root, "run", "view", pipeline_id, "--log-failed", runner=self._run)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ProviderError(f"gh run view failed: {e}") from None
        if done.returncode:
            said = (done.stderr or done.stdout or "").strip()
            raise ProviderError(f"gh run view failed: {said[-200:]}")
        return done.stdout or ""

    def _job(self, j: dict[str, Any]) -> Job:
        state = state_of(j.get("status"), j.get("conclusion"))
        refused = ""
        if state is State.FAILED and not j.get("runner_id") and not j.get("steps"):  # never started: ask why
            try:
                notes = self.gh(f"repos/{{owner}}/{{repo}}/check-runs/{j['id']}/annotations") or []
            except ProviderError:
                notes = []
            refused = next((str(n.get("message", ""))[:300] for n in notes if BILLING.search(str(n.get("message")))), "")
        started = iso(j.get("started_at")) if state is not State.QUEUED else None
        return Job(id=str(j["id"]), name=str(j.get("name") or ""), state=state, created=iso(j.get("created_at")),
                   started=started, finished=iso(j.get("completed_at")) if state.finished else None,
                   labels=tuple(str(x) for x in j.get("labels") or ()), runner=str(j.get("runner_name") or ""),
                   url=str(j.get("html_url") or ""), refused=refused)

    def configured(self) -> bool:
        return any(w.get("state") == "active" for w in self.every("repos/{owner}/{repo}/actions/workflows", "workflows"))

    def runners(self) -> list[Runner]:
        return [Runner(name=str(r.get("name") or ""), online=r.get("status") == "online", busy=bool(r.get("busy")),
                       labels=tuple(str(lb.get("name")) for lb in r.get("labels") or ()))
                for r in self.every("repos/{owner}/{repo}/actions/runners", "runners")]

    def health(self, target: Target, runners: list[Runner], now: float) -> Health:
        if target.kind is Kind.POOL:
            mine = [r for r in runners if target.label in r.labels]
            online = [r for r in mine if r.online]
            busy = sum(r.busy for r in online)
            if online:
                return Health(target.name, True, f"{len(online)} runner{'s' if len(online) != 1 else ''} online, "
                                                 f"{busy} busy", len(online), busy)
            why = (f"none of its {len(mine)} runners is online" if mine
                   else f"no runner with the label {target.label} is registered")
            return Health(target.name, False, why)
        if self._word is None:
            self._word = self._status()
        word = self._word
        if word in DOWN:
            return Health(target.name, False, f"GitHub reports Actions: {word.replace('_', ' ')}")
        # a billing refusal is CI control's state, read from the runs it reads (policy.refusals, policy.hold_refused)
        say = "GitHub reports Actions: operational" if word == "operational" else (
            f"GitHub reports Actions: {word.replace('_', ' ')}" if word else "GitHub's status page could not be read")
        return Health(target.name, True, say)

    def routes_to(self, live: dict[str, str], target: Target) -> bool:
        return (live.get("target") == target.name and live.get("light") == runs_on_json(target, "light")
                and live.get("heavy") == runs_on_json(target, "heavy"))

    def live(self) -> dict[str, str]:
        found = {str(v.get("name")): str(v.get("value", ""))
                 for v in self.every("repos/{owner}/{repo}/actions/variables", "variables")}
        return {"order": found.get(VAR_ORDER, ""), "target": found.get(VAR_TARGET, ""),
                "light": found.get(VAR_LIGHT, ""), "heavy": found.get(VAR_HEAVY, "")}

    # ---- changes -----------------------------------------------------------------------------------------------

    def _set(self, name: str, value: str) -> None:
        try:
            self.gh(f"repos/{{owner}}/{{repo}}/actions/variables/{name}", method="PATCH",
                    fields={"name": name, "value": value})
        except ProviderError as e:
            if "404" not in str(e) and "Not Found" not in str(e):
                raise
            self.gh("repos/{owner}/{repo}/actions/variables", method="POST", fields={"name": name, "value": value})

    def route(self, target: Target) -> None:
        now = self.live()
        light, heavy = runs_on_json(target, "light"), runs_on_json(target, "heavy")
        # the labels first, the name last: a reader that sees the new name sees its labels
        for name, key, value in ((VAR_LIGHT, "light", light), (VAR_HEAVY, "heavy", heavy), (VAR_TARGET, "target", target.name)):
            if now.get(key) != value:
                self._set(name, value)

    def set_order(self, order: tuple[str, ...] | None) -> None:
        if order is None:
            try:
                self.gh(f"repos/{{owner}}/{{repo}}/actions/variables/{VAR_ORDER}", method="DELETE")
            except ProviderError as e:
                if "404" not in str(e) and "Not Found" not in str(e):
                    raise
            return
        self._set(VAR_ORDER, ",".join(order))

    def rerun(self, pipeline: Pipeline) -> None:
        base = f"repos/{{owner}}/{{repo}}/actions/runs/{pipeline.id}"
        status = (self.gh(base) or {}).get("status")
        if status != "completed":
            self.gh(f"{base}/cancel", method="POST")
            # a run GitHub keeps saying is stopping, past the liveness bound, is taken as stuck
            bound = runner.liveness_bound()
            deadline = time.monotonic() + bound
            while (self.gh(base) or {}).get("status") != "completed":
                if time.monotonic() > deadline:
                    raise ProviderError(f"run {pipeline.id} did not stop within {bound:g} s of its cancel "
                                        "(heartbeat_timeout_seconds, the liveness bound)")
                self._sleep(3)
        self.gh(f"{base}/rerun", method="POST")

    # ---- the full tests ---------------------------------------------------------------------------------------------

    def full_tests(self, files: dict[str, str]) -> tuple[tuple[str, str], ...]:
        """The workflows a push to a lane branch starts (their `push` branch filters, written out, take `lane/<n>`):
        where the lane has always tested its candidate and where `start` pushes. Never a workflow only a pull
        request, a schedule, another workflow's end or a call starts (a docs check, a retry, a reusable workflow),
        whether or not it calls the router; never one on a push with no branch filter, which every branch starts."""
        from ..merge.decide import glob_regex

        return tuple((workflow_name(path, text), path) for path, text in sorted(files.items())
                     if (filters := push_branches(text))
                     and any(glob_regex(f).match(LANE_PROBE) for f in filters if not f.startswith("!")))

    def start(self, commit: str, name: str) -> bool:
        from .. import config as config_mod
        from ..events import LANE_HEADS
        from ..merge.gitrepo import GitError, PlainGit, refused as refused_for_good

        mine = {n for n, _ in self.full_tests(self.ci_files(None))}
        try:
            found = self.pipelines_where(commit=commit)
        except ProviderError as e:
            raise ProviderError(f"the runs on {commit[:12]} could not be read to start its tests: {e}") from None
        if any(p.workflow in mine or not mine for p in found):
            return False  # a run of them is on the commit, going or ended: tested once
        git, branch = PlainGit(self.root), f"{LANE_HEADS}{name}"
        try:
            if git.tip(branch) == commit:
                return True  # started already, and its run has not shown yet: nothing new
            since = git.since(commit, config_mod.default_branch(self.root))
            pushes = ((git.same(since, STANDS),) if since else ()) + (commit,)
        except GitError as e:
            raise ProviderError(f"{commit[:12]} could not be read to start its tests: {e}") from None
        for sha in pushes:  # the branch stands where the change starts, then moves to the commit: the push that starts
            refused = git.push(sha, branch, force=True)  # them carries exactly the change, as `paths` filters read it
            if refused:
                kind = StartRefused if refused_for_good(refused) else ProviderError
                raise kind(f"the full tests on {commit[:12]} could not be started (a push to {branch}): {refused}")
        return True

    def started_as(self, pipeline: Pipeline) -> str | None:
        from ..events import LANE_HEADS

        return pipeline.branch[len(LANE_HEADS):] if pipeline.branch.startswith(LANE_HEADS) else None  # start pushes there

    def forget(self, name: str) -> None:
        from ..events import LANE_HEADS
        from ..merge.gitrepo import GitError, PlainGit, refused as refused_for_good

        branch = f"{LANE_HEADS}{name}"
        try:
            refused = PlainGit(self.root).delete(branch)  # the branch `start` pushed; one already gone is no error
        except GitError as e:
            raise ProviderError(f"what the full tests' start left under {name} could not be dropped: {e}") from None
        if refused:
            kind = ForgetRefused if refused_for_good(refused) else ProviderError
            raise kind(f"GitHub refused to delete the branch {branch}: {refused}")

    def names_left(self) -> tuple[str, ...]:
        from ..events import LANE_HEADS
        from ..merge.gitrepo import GitError, PlainGit

        try:
            return PlainGit(self.root).heads(LANE_HEADS)  # the branches `start` pushed and `forget` has not deleted
        except GitError as e:
            raise ProviderError(f"what the full tests' starts left could not be read: {e}") from None

    def full_tests_rule(self) -> str:
        return ("a workflow counts as them when a push to the lane's branches (lane/**) starts it: add 'lane/**' to the "
                "push branches of the workflow that runs them (`factory ci check` says which)")

    def attempts(self, pipeline: Pipeline) -> tuple[Attempt, ...]:
        out = []
        for n in range(1, pipeline.attempt):
            run = self.gh(f"repos/{{owner}}/{{repo}}/actions/runs/{pipeline.id}/attempts/{n}") or {}
            jobs = [self._job(j) for j in self.every(f"repos/{{owner}}/{{repo}}/actions/runs/{pipeline.id}/attempts/{n}"
                                                     "/jobs", "jobs")]
            failed = tuple(j.name for j in jobs if j.state in (State.FAILED, State.CANCELLED))
            minutes = sum((j.finished or j.started) - j.started for j in jobs if j.started is not None) / 60
            log = self._attempt_log(pipeline.id, n) if failed else ""
            out.append(Attempt(n, str(run.get("conclusion") or "").lower(), failed, minutes, log))
        return tuple(out)

    def attempts_calls(self, pipeline: Pipeline) -> int:
        return ATTEMPT_CALLS * max(pipeline.attempt - 1, 0)

    def trigger_files(self, files: dict[str, str], default_branch: str) -> dict[str, str]:
        out = {}
        for _, path in self.full_tests(files):
            try:
                text = triggers(files[path], self.settings.pull_requests, default_branch)
            except TriggerError as e:
                raise TriggerError(f"{path}: {e}") from None
            if text != files[path]:
                out[path] = text
        return out

    def trigger_problems(self, files: dict[str, str], default_branch: str) -> list[str]:
        from ..events import LANE_HEADS
        from ..merge.decide import glob_regex

        on, fix = self.settings.pull_requests, ": run factory ci init, or save CI's settings, to rewrite its triggers"
        problems, names = [], set()
        for name, path in self.full_tests(files):
            names.add(name)
            have = files[path]
            try:
                if triggers(have, on, default_branch) == have:
                    continue
            except TriggerError as e:
                problems.append(f"{path}: the factory cannot write its triggers: {e}")
                continue
            extra = [b for b in push_branches(have) or [] if b != f"{LANE_HEADS}**"]
            starts = ([f"a push to {' and '.join(extra)}"] if extra else []) + (
                [PR_WORDS] if "pull_request" in on_events(have) and not on else [])
            said = len(problems)
            if starts:
                problems.append(f"{path} also starts the full tests on {' and on '.join(starts)}{fix}")
            if on and "pull_request" not in on_events(have):
                problems.append(f"{path} does not start the full tests on pull requests, which [ci] pull_requests "
                                f"asks{fix}")
            if len(problems) == said:  # only a branches-ignore beside the branches, which GitHub does not take
                problems.append(f"{path} lists branches-ignore beside branches under push, which GitHub refuses{fix}")
        for path, text in sorted(files.items()):  # a workflow that waits on their runs where they no longer run
            block, lines = on_block(text), text.split("\n")
            if block is None or "workflow_run" not in block.events:
                continue
            keys = _keys(lines, *block.events["workflow_run"])
            listens = set(_listed(lines, keys["workflows"])) if "workflows" in keys else set()
            branches = _listed(lines, keys["branches"]) if "branches" in keys else []
            if listens & names and branches and not any(glob_regex(b).fullmatch(f"{LANE_HEADS}1") for b in branches):
                problems.append(f"{path} waits for {', '.join(sorted(listens & names))}'s runs on "
                                f"{' and '.join(branches)}, where the full tests no longer run, so it will never start: "
                                f"have it listen for the lane's branches ({LANE_HEADS}**), or start it another way")
        return problems

    def never_run_problems(self, files: dict[str, str]) -> list[str]:
        if self.settings.pull_requests:
            return []
        return [f"{path}: {part} runs only on a pull request (if: {condition}), and the full tests no longer start on "
                f"one ([ci] pull_requests is off), so it never runs: drop it, or have it run on the lane's push"
                for _, path in self.full_tests(files) for part, condition in pull_request_only(files[path])]

    def trigger_words(self, text: str) -> str:
        push, ignored = push_branches(text), push_ignored(text)
        pushes = (f"a push to {' and '.join(push)}" if push else "a push to any branch") + (
            f" except {' and '.join(ignored)} (GitHub refuses this pair)" if push and ignored else "")
        starts = ([pushes] if push is not None else []) + ([PR_WORDS] if "pull_request" in on_events(text) else [])
        return ", and ".join(starts) or "nothing the factory owns"

    def _attempt_log(self, pipeline_id: str, n: int) -> str:
        """The failed jobs' log of one attempt (`gh run view --attempt`); "" when GitHub no longer keeps it."""
        try:
            done = gh_mod.call(self.root, "run", "view", pipeline_id, "--attempt", str(n), "--log-failed",
                               runner=self._run)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ProviderError(f"gh run view failed: {e}") from None
        return "" if done.returncode else (done.stdout or "")

    def plumbing(self) -> tuple[str, ...]:
        return (ROUTER_JOB, f"* / {ROUTER_JOB}")  # called as a reusable workflow, GitHub prefixes the caller's job

    # ---- the project's files -----------------------------------------------------------------------------------

    def router_files(self) -> dict[str, str]:
        return {ROUTER_PATH: render_router(self.settings)}

    def router_problems(self, files: dict[str, str]) -> list[str]:
        return router_problems(self.settings, files)

    def suite_files(self) -> dict[str, str]:
        return {SUITE_PATH: render_suite()} if self.settings.suites else {}

    def suite_problems(self, files: dict[str, str]) -> list[str]:
        return suite_problems(self.settings, files)

    def branch_problems(self, files: dict[str, str], branch: str) -> list[str]:
        return branch_problems(files, branch)

    def concurrency_problems(self, files: dict[str, str]) -> list[str]:
        return concurrency_problems(files)

    def ci_files(self, ref: str | None) -> dict[str, str]:
        if ref is None:
            folder = self.root / WORKFLOWS
            return ({f"{WORKFLOWS}{p.name}": p.read_text() for p in sorted(folder.iterdir())
                     if p.suffix in (".yml", ".yaml")} if folder.is_dir() else {})
        commit = gitfacts.commit(self.root, ref)  # one commit for the listing and every file, whatever moves `ref`
        if commit is None:
            return {}
        listed = gitfacts.of_commit(self.root, commit, "ls-tree", "--name-only", f"{{commit}}:{WORKFLOWS}")
        out = {}
        for name in (listed or "").split():
            if name.endswith((".yml", ".yaml")) and (text := gitfacts.text(self.root, commit, WORKFLOWS + name)) is not None:
                out[WORKFLOWS + name] = text
        return out


def _fallbacks(settings: CiSettings) -> tuple[Target, Target]:
    """(where a run goes before the controller first set the variables, where a fork's pull request goes): the
    project's first target, and its first hosted target (GitHub's default labels when it has none: a fork never
    runs on the project's machines)."""
    from .settings import hosted

    first = settings.targets[settings.order[0]]
    fork = next((t for t in settings.targets.values() if t.kind is Kind.HOSTED), hosted())
    return first, fork


def render_router(settings: CiSettings) -> str:
    first, fork = _fallbacks(settings)
    light, heavy = runs_on_json(first, "light"), runs_on_json(first, "heavy")
    fork_light, fork_heavy = runs_on_json(fork, "light"), runs_on_json(fork, "heavy")
    is_fork = "github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name != github.repository"
    return f"""\
# Generated by `factory ci init` from .factory.toml [ci]; `factory ci check` fails when it differs. Do not edit.
#
# Where this run's jobs go: the target the factory's CI control chose (repository variables FACTORY_CI_*, set from
# the Solo Desk or `factory ci use`), read once so every job of the run lands on the same target. Before the
# control first set them: {first.name}. A fork's pull request always runs on {fork.name}, never on a pool.
# Every other job: runs-on: ${{{{ fromJSON(needs.<this job>.outputs.light) }}}} (or .heavy for multi-threaded jobs).
name: Factory CI router

on:
  workflow_call:
    outputs:
      light:
        description: JSON runs-on for short, single-threaded jobs
        value: ${{{{ jobs.pick.outputs.light }}}}
      heavy:
        description: JSON runs-on for test tiers and multi-threaded jobs
        value: ${{{{ jobs.pick.outputs.heavy }}}}
      target:
        description: the target's name
        value: ${{{{ jobs.pick.outputs.target }}}}

permissions: {{}}

jobs:
  pick:
    name: {ROUTER_JOB}
    runs-on: ${{{{ fromJSON(({is_fork}) && '{fork_light}' || vars.{VAR_LIGHT} || '{light}') }}}}
    timeout-minutes: 5
    outputs:
      light: ${{{{ steps.pick.outputs.light }}}}
      heavy: ${{{{ steps.pick.outputs.heavy }}}}
      target: ${{{{ steps.pick.outputs.target }}}}
    steps:
      - id: pick
        env:
          FORK: ${{{{ {is_fork} }}}}
          LIGHT: ${{{{ vars.{VAR_LIGHT} || '{light}' }}}}
          HEAVY: ${{{{ vars.{VAR_HEAVY} || '{heavy}' }}}}
          TARGET: ${{{{ vars.{VAR_TARGET} || '{first.name}' }}}}
        run: |
          if [ "$FORK" = true ]; then
            LIGHT='{fork_light}' HEAVY='{fork_heavy}' TARGET='{fork.name} (a fork never runs on a pool)'
          fi
          {{ echo "light=$LIGHT"; echo "heavy=$HEAVY"; echo "target=$TARGET"; }} >> "$GITHUB_OUTPUT"
          echo "Runs on: $TARGET" | tee -a "$GITHUB_STEP_SUMMARY"
"""


ACTIONS = {
    "checkout": "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1",
    "python": "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0",
    "cache": "actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0",
    "upload": "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2",
    "download": "actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2",
}


# Once a project has moved (`[repo] config`), its factory settings and flows are on the config branch, and a checkout
# that says it has moved is never read without it (config.parse_pair refuses, naming the fetch). A CI checkout holds
# the one ref it was started for, so every job that reads `.factory.toml` fetches the branch beside it first. Not moved
# (origin has none): nothing is fetched and the code is read alone. Origin unreachable: nothing is fetched, and a moved
# project's reader refuses in the lost branch's words rather than read defaults.
FETCH_CONFIG = f"""\
if git ls-remote --exit-code origin refs/heads/{confighome.BRANCH} >/dev/null; then
  git fetch --no-tags --depth=1 origin +refs/heads/{confighome.BRANCH}:refs/remotes/origin/{confighome.BRANCH}
fi
"""
FETCH_CONFIG_STEP = "      - name: Fetch the config branch when it exists\n        run: |\n" + "".join(
    f"          {line}\n" for line in FETCH_CONFIG.splitlines())


def _start(narrow: bool) -> str:
    """The first steps of each job of the suite workflow: the checkout (only the factory's own files for the jobs that run
    nothing of the project: `plan` and `verify`), then Python from a cache keyed on the project's `.python-version`. GitHub's
    hosted images do not carry the interpreter the factory requires, so without the cache every job downloads it first
    (measured: 19 to 56 s each, for jobs whose own work is 5 s)."""
    a = ACTIONS
    sparse = """
        with:
          sparse-checkout: |
            .factory.toml
            ${{ inputs.factory }}
            ${{ inputs.python-version-file }}
          sparse-checkout-cone-mode: false""" if narrow else ""
    return f"""\
      - uses: {a['checkout']}{sparse}
{FETCH_CONFIG_STEP}      - id: pyver
        run: echo "version=$(tr -d '[:space:]' < "${{{{ inputs.python-version-file }}}}")" >> "$GITHUB_OUTPUT"
      - uses: {a['cache']}
        with:
          path: ${{{{ runner.tool_cache }}}}/Python/${{{{ steps.pyver.outputs.version }}}}.*
          key: toolcache-python-${{{{ runner.os }}}}-${{{{ runner.arch }}}}-${{{{ steps.pyver.outputs.version }}}}
      - uses: {a['python']}
        with:
          python-version-file: ${{{{ inputs.python-version-file }}}}
"""


def render_suite() -> str:
    """The reusable workflow that runs one `[ci.suites]` suite in shards (docs/designs/test-sharding.md): the same for every
    suite and project, so it names none. The suite's own facts (its setup, folder, budget) are read from `.factory.toml` by
    `factory ci shard`, never copied here."""
    a = ACTIONS
    return f"""\
# Generated by `factory ci init` from .factory.toml [ci.suites]; `factory ci check` fails when it differs. Do not edit.
#
# A test suite split across parallel jobs by measured time (docs/designs/test-sharding.md): `plan` (how many shards, from
# the last successful run's timings, wherever it ran; none yet: the suite's ceiling), the shards, and `verify`, which proves they
# together ran every unit exactly once and keeps this run's timings for the next. Call it from a job named as the check:
#
#   engine:
#     name: Engine
#     needs: runner
#     uses: ./.github/workflows/factory-ci-suite.yml
#     with:
#       suite: engine
#       runner: ${{{{ needs.runner.outputs.heavy }}}}
#       light: ${{{{ needs.runner.outputs.light }}}}
name: Factory CI suite

on:
  workflow_call:
    inputs:
      suite:
        description: the suite's name in .factory.toml [ci.suites]
        required: true
        type: string
      runner:
        description: JSON runs-on for the shards (the router's heavy output)
        required: true
        type: string
      light:
        description: JSON runs-on for plan and verify (the router's light output)
        required: true
        type: string
      factory:
        description: where the factory's plugin is in the checkout
        required: false
        type: string
        default: plugins/factory
      python-version-file:
        required: false
        type: string
        default: .python-version

permissions:
  contents: read
  actions: read

jobs:
  plan:
    name: plan
    runs-on: ${{{{ fromJSON(inputs.light) }}}}
    outputs:
      count: ${{{{ steps.plan.outputs.count }}}}
      matrix: ${{{{ steps.plan.outputs.matrix }}}}
      timings: ${{{{ steps.plan.outputs.timings }}}}
    steps:
{_start(True)}      - id: plan
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          SUITE: ${{{{ inputs.suite }}}}
          FACTORY: ${{{{ inputs.factory }}}}
          CALLER: ${{{{ github.workflow_ref }}}}
        run: |
          set -euo pipefail
          # The last successful run's merged timings, wherever it ran (the full tests run where a flow starts them,
          # not on the default branch); none: a first run, or expired: a cold start.
          file="${{CALLER#*/.github/workflows/}}"; file="${{file%%@*}}"
          run=$(gh run list --workflow "$file" --status success --limit 1 --json databaseId --jq '.[0].databaseId // empty' || true)
          mkdir -p prior
          if [ -n "$run" ]; then gh run download "$run" -n "timings-$SUITE" -D prior || true; fi
          args=(); [ -f prior/merged.json ] && args=(--timings prior/merged.json)
          export PYTHONPATH="$FACTORY"
          {{
            echo "count=$(python3 -m sfactory ci shard count "$SUITE" ${{args[@]+"${{args[@]}}"}})"
            echo "matrix=$(python3 -m sfactory ci shard count "$SUITE" ${{args[@]+"${{args[@]}}"}} --matrix)"
            echo "timings=$([ -f prior/merged.json ] && python3 -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1]))))' prior/merged.json || echo '{{}}')"
          }} >> "$GITHUB_OUTPUT"

  shard:
    name: shard
    needs: plan
    runs-on: ${{{{ fromJSON(inputs.runner) }}}}
    strategy:
      fail-fast: false
      matrix: ${{{{ fromJSON(needs.plan.outputs.matrix) }}}}
    steps:
{_start(False)}      - name: Set up
        env:
          SUITE: ${{{{ inputs.suite }}}}
          FACTORY: ${{{{ inputs.factory }}}}
        run: |
          set -euo pipefail
          export PYTHONPATH="$FACTORY"
          python3 -m sfactory ci shard setup "$SUITE" | while IFS= read -r cmd; do echo "+ $cmd"; bash -ec "$cmd" || exit 1; done
      - name: Run shard ${{{{ matrix.shard }}}} of ${{{{ needs.plan.outputs.count }}}}
        env:
          SUITE: ${{{{ inputs.suite }}}}
          FACTORY: ${{{{ inputs.factory }}}}
          TIMINGS: ${{{{ needs.plan.outputs.timings }}}}
        run: |
          set -euo pipefail
          export PYTHONPATH="$FACTORY"
          printf '%s' "$TIMINGS" > "$RUNNER_TEMP/timings.json"
          python3 -m sfactory ci shard run "$SUITE" ${{{{ matrix.shard }}}} ${{{{ needs.plan.outputs.count }}}} --timings "$RUNNER_TEMP/timings.json" --out shard-out
      - uses: {a['upload']}
        if: ${{{{ !cancelled() }}}}
        with:
          name: shard-${{{{ inputs.suite }}}}-${{{{ matrix.shard }}}}
          path: shard-out
          if-no-files-found: ignore

  verify:
    name: verify
    needs: [plan, shard]
    if: ${{{{ !cancelled() }}}}
    runs-on: ${{{{ fromJSON(inputs.light) }}}}
    steps:
{_start(True)}      - uses: {a['download']}
        continue-on-error: true  # no shard left a file: the next step says so, which is better than this step's words
        with:
          pattern: shard-${{{{ inputs.suite }}}}-*
          path: shard-in
          merge-multiple: true
      - name: Every unit ran exactly once
        env:
          SUITE: ${{{{ inputs.suite }}}}
          FACTORY: ${{{{ inputs.factory }}}}
        run: |
          set -euo pipefail
          export PYTHONPATH="$FACTORY"
          mkdir -p shard-in merged
          python3 -m sfactory ci shard verify "$SUITE" shard-in --merge merged/merged.json
      - uses: {a['upload']}
        with:
          name: timings-${{{{ inputs.suite }}}}
          path: merged/merged.json
"""


def suite_problems(settings: CiSettings, files: dict[str, str]) -> list[str]:
    """Why a declared suite would not run in shards: the reusable workflow missing or edited, or a suite no job calls."""
    if not settings.suites:
        return []
    problems = []
    have = files.get(SUITE_PATH)
    if have is None:
        problems.append(f"{SUITE_PATH} is missing (factory ci init writes it)")
    elif have != render_suite():
        problems.append(f"{SUITE_PATH} differs from what it should be (factory ci init rewrites it)")
    callers = "\n".join(text for path, text in files.items() if path != SUITE_PATH)
    for name in settings.suites:
        if not re.search(r"uses:\s*\./" + re.escape(SUITE_PATH) + r"[\s\S]*?suite:\s*" + re.escape(name) + r"\b", callers):
            problems.append(f"no job calls {SUITE_PATH} with suite: {name} (the suite is declared in [ci.suites.{name}])")
    return problems


def _code(line: str) -> str:
    """The line less its comment: what GitHub reads of it."""
    return re.sub(r"(^|\s)#.*$", "", line).rstrip()


def _depth(line: str) -> int:
    return len(line) - len(line.lstrip())


def _span(lines: list[str], start: int) -> int:
    """The index after the block `lines[start]` opens: the lines after it that are blank, a comment or deeper, less
    the blank and comment lines at its end (they belong to what follows)."""
    end = start + 1
    while end < len(lines) and (not _code(lines[end]) or _depth(lines[end]) > _depth(lines[start])):
        end += 1
    while end > start + 1 and not _code(lines[end - 1]):
        end -= 1
    return end


@dataclass(frozen=True)
class OnBlock:
    """A workflow's `on:` as GitHub reads it, by index into `text.split("\\n")`: the one reader of it."""
    line: int  # the `on:` line
    end: int  # the index after its block
    short: str  # what follows `on:` on its line (`push`, `[push, pull_request]`); "" in the long form
    events: dict[str, tuple[int, int]]  # the long form: each key at event depth -> (its line, the index after its block)


def on_block(text: str) -> OnBlock | None:
    """The workflow's `on:`, or None when it has none."""
    lines = text.split("\n")
    on = next((i for i, x in enumerate(lines) if re.match(r"^(on|\"on\"|'on'):", x)), None)
    if on is None:
        return None
    end = _span(lines, on)
    keyed = [i for i in range(on + 1, end) if _code(lines[i])]
    depth = min((_depth(lines[i]) for i in keyed), default=0)
    return OnBlock(on, end, _code(lines[on]).split(":", 1)[1].strip(),
                   {lines[i].strip().split(":", 1)[0]: (i, _span(lines, i)) for i in keyed if _depth(lines[i]) == depth})


def _keys(lines: list[str], start: int, end: int) -> dict[str, int]:
    """The keys one level inside the block `lines[start]` opens (to `end`), each with its line's index."""
    inner = [i for i in range(start + 1, end) if _code(lines[i])]
    depth = min((_depth(lines[i]) for i in inner), default=0)
    return {lines[i].strip().split(":", 1)[0]: i for i in inner if _depth(lines[i]) == depth}


def _listed(lines: list[str], at: int) -> list[str]:
    """The values the key on `lines[at]` lists, in the flow (`[a, 'b']`) or block (`- a`) form."""
    flow = _code(lines[at]).split(":", 1)[1].strip()
    if flow:
        return [v.strip().strip("'\"") for v in flow.strip("[]").split(",") if v.strip()]
    return [_code(x).strip()[1:].strip().strip("'\"") for x in lines[at + 1:_span(lines, at)]
            if _code(x).strip().startswith("-")]


def push_branches(text: str) -> list[str] | None:
    """The branch filters of a workflow's `on: push:` trigger: None when it has no push trigger, [] when a push to any
    branch starts it. Read by indentation, as GitHub's own short and long forms write it."""
    block = on_block(text)
    if block is None:
        return None
    if block.short:  # on: push  |  on: [push, pull_request]
        return [] if "push" in re.findall(r"[\w-]+", block.short) else None
    if "push" not in block.events:
        return None
    lines = text.split("\n")
    keys = _keys(lines, *block.events["push"])
    return _listed(lines, keys["branches"]) if "branches" in keys else []


def push_ignored(text: str) -> list[str]:
    """The branches-ignore filters of a workflow's `on: push:` trigger in the long form; [] when it has none."""
    block = on_block(text)
    if block is None or block.short or "push" not in block.events:
        return []
    lines = text.split("\n")
    keys = _keys(lines, *block.events["push"])
    return _listed(lines, keys["branches-ignore"]) if "branches-ignore" in keys else []


# What every workflow a pull request starts carries, at its top level: a new push to a pull request cancels that pull
# request's runs still going (they judge a head nobody reads any more). A push is a group per branch that never
# cancels: a run that started finishes, and of the pushes waiting behind it only the newest runs (GitHub replaces a
# waiting run with a newer one), because the newest commit's run tests everything before it. Nothing reads a verdict
# on every commit of the default branch: a release ships the newest that passed (deploy/releases.py) and the lane
# reads the newest base commit CI has a verdict on (merge/github.py `base_ci`); a commit whose run was replaced has
# none. Each lane candidate is a branch of its own (lane/<n>), so each is tested. A reusable workflow (the router, a
# suite) sets none: its caller's group covers it.
CONCURRENCY = """concurrency:
  group: ${{ github.workflow }}-${{ github.event_name == 'pull_request' && format('pr-{0}', github.event.pull_request.number) || github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
"""


def on_events(text: str) -> set[str]:
    """The events a workflow's `on:` names, in GitHub's short (`on: [push, pull_request]`) or long form."""
    block = on_block(text)
    return set() if block is None else set(re.findall(r"[\w-]+", block.short)) if block.short else set(block.events)


# How every reading of a workflow's triggers says the pull-request start (trigger_problems, trigger_words)
PR_WORDS = "every push to a pull request"

# The trailing comment on the one line the factory writes in a workflow of the full tests: what owns it
OWNED = "  # the factory's starts only (factory ci init): the full tests run where a flow starts them"


def triggers(text: str, pull_requests: bool, default_branch: str) -> str:
    """`text`, a workflow of the full tests (`GitHubActions.full_tests`), with its `on:` as the factory owns it: a push
    only to the lane's branches, and `pull_request` only when `pull_requests` (added with `default_branch` as its
    filter, and the factory's CONCURRENCY when the workflow has no concurrency, when missing; kept as written when
    there). `text` itself when it already starts the tests only there, however it spells it, so applied to its own
    output it changes nothing. Every other event, filter, comment and anchor stays as written. TriggerError when the
    workflow's push does not list its branches in the long form (it is not a workflow of the full tests), when a line
    it drops defines an anchor that a kept line uses, or when it adds `pull_request` to a workflow with a concurrency
    of its own."""
    from ..events import LANE_HEADS

    lane, lines, block = f"{LANE_HEADS}**", text.split("\n"), on_block(text)
    if block is None or block.short or "push" not in block.events or not push_branches(text):
        raise TriggerError("its push does not list its branches under on: in the long form, as a workflow of the "
                           "full tests does")
    push, stop = block.events["push"]
    keys, has_pr = _keys(lines, push, stop), "pull_request" in block.events
    if push_branches(text) == [lane] and "branches-ignore" not in keys and has_pr == pull_requests:
        return text  # already the factory's starts
    step = " " * _depth(lines[keys["branches"]])
    edits: list[tuple[int, int, list[str]]] = []  # (from, to, the lines in their place), applied from the bottom up
    if pull_requests and not has_pr:
        add = [f"{' ' * _depth(lines[push])}pull_request:", f"{step}branches: [{default_branch}]"]
        if CONCURRENCY not in text:
            if any(re.match(r"concurrency:", x) for x in lines):
                raise TriggerError("it would start on pull requests with a concurrency of its own: put the factory's "
                                   f"concurrency (factory ci check prints it) in its place first\n{CONCURRENCY}")
            add += ["", *CONCURRENCY.rstrip("\n").split("\n")]
        edits.append((block.end, block.end, add))
    if has_pr and not pull_requests:
        edits.append((*block.events["pull_request"], []))
    for key in ("branches", "branches-ignore"):
        if key in keys:
            edits.append((keys[key], _span(lines, keys[key]),
                          [f"{step}branches: ['{lane}']{OWNED}"] if key == "branches" else []))
    out, dropped = list(lines), []
    for start, end, put in sorted(edits, reverse=True):
        dropped += out[start:end]
        out[start:end] = put
    kept = "\n".join(out)
    for anchor in re.findall(r"&([\w-]+)", "\n".join(dropped)):
        if re.search(r"\*" + re.escape(anchor) + r"\b", kept):
            raise TriggerError(f"a line the factory drops defines the anchor &{anchor}, which a kept line uses: "
                               "define it on a line the factory keeps first")
    return kept


def _scalar(lines: list[str], at: int, column: int) -> str:
    """The value of the key on `lines[at]` whose name starts at `column`, as YAML reads it: on its line, and on the
    lines deeper than the key that follow (a block scalar's, or a plain one's that goes on), unquoted."""
    first = _code(lines[at])[column:].split(":", 1)[1].strip()
    rest, end = [], at + 1
    while end < len(lines) and (not _code(lines[end]) or _depth(lines[end]) > column):
        rest.append(_code(lines[end]).strip())
        end += 1
    words = " ".join(x for x in ([] if first[:1] in ("|", ">") else [first]) + rest if x)
    if len(words) > 1 and words[0] == words[-1] == "'":
        return words[1:-1].replace("''", "'")
    if len(words) > 1 and words[0] == words[-1] == '"':
        return words[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return words


def _keyed(lines: list[str], start: int, end: int, column: int) -> dict[str, int]:
    """The keys whose names start at `column` on the lines from `start` to `end` (a list item's first key after its
    dash included), each with its line's index."""
    out: dict[str, int] = {}
    for i in range(start, end):
        code = _code(lines[i])
        key = re.match(r"(['\"]?)([\w.-]+)\1\s*:(\s|$)", code[column:])
        if key and code[:column].strip() in ("", "-"):
            out.setdefault(key.group(2), i)
    return out


# A condition GitHub holds only on a pull request's run: its event, compared as GitHub compares strings (any case)
PULL_REQUEST_EVENT = re.compile(r"github\.event_name\s*==\s*'pull_request'|'pull_request'\s*==\s*github\.event_name",
                                re.IGNORECASE)


def _top(expression: str, operator: str) -> list[str]:
    """`expression` split at each `operator` outside parentheses and strings."""
    parts, depth, quoted, last, i = [], 0, False, 0, 0
    while i < len(expression):
        c = expression[i]
        if c == "'":
            quoted = not quoted
        elif not quoted and c in "()":
            depth += 1 if c == "(" else -1
        elif not quoted and depth == 0 and expression.startswith(operator, i):
            parts.append(expression[last:i])
            last = i = i + len(operator)
            continue
        i += 1
    return parts + [expression[last:]]


def _outer(expression: str) -> str:
    """`expression` less the parentheses that wrap all of it."""
    e = expression.strip()
    while e.startswith("(") and e.endswith(")"):
        depth, quoted = 0, False
        for i, c in enumerate(e):
            quoted = quoted != (c == "'")
            depth += 0 if quoted else (c == "(") - (c == ")")
            if depth == 0 and i < len(e) - 1:
                return e  # the first parenthesis closes before the end: two groups, not one
        e = e[1:-1].strip()
    return e


def needs_pull_request(condition: str) -> bool:
    """Whether an `if:` holds only on a pull request's run: it needs `github.event_name == 'pull_request'` in every
    way it can hold (each side of an `||`, one side of an `&&`). False for whatever this reading cannot be sure of
    (a function, a negation, an expression mixed with text)."""
    e = condition.strip()
    if e.startswith("${{") and e.endswith("}}"):
        e = e[3:-2]
    if "${{" in e or "}}" in e:
        return False
    e = _outer(e)
    if len(either := _top(e, "||")) > 1:
        return all(needs_pull_request(x) for x in either)
    if len(both := _top(e, "&&")) > 1:
        return any(needs_pull_request(x) for x in both)
    return PULL_REQUEST_EVENT.fullmatch(e) is not None


def pull_request_only(text: str) -> list[tuple[str, str]]:
    """The jobs and steps of the workflow `text` whose `if:` holds only on a pull request (`needs_pull_request`), each
    as (the part in words: "job test", "step 'Review gate' of job test"; its condition). A step of a job named is not
    named again."""
    lines = text.split("\n")
    jobs = next((i for i, x in enumerate(lines) if re.match(r"^(jobs|\"jobs\"|'jobs'):\s*$", _code(x))), None)
    if jobs is None:
        return []
    out = []
    for job, at in _keys(lines, jobs, _span(lines, jobs)).items():
        end, column = _span(lines, at), _depth(lines[at])
        inner = [i for i in range(at + 1, end) if _code(lines[i])]
        keys = _keyed(lines, at + 1, end, min((_depth(lines[i]) for i in inner), default=column + 1))
        if "if" in keys and needs_pull_request(condition := _scalar(lines, keys["if"], _depth(lines[keys["if"]]))):
            out.append((f"job {job}", condition))
            continue
        if "steps" not in keys:
            continue
        stop = _span(lines, keys["steps"])
        dashes = [i for i in range(keys["steps"] + 1, stop) if _code(lines[i]).lstrip().startswith("- ")]
        top = min((_depth(lines[i]) for i in dashes), default=0)
        items = [i for i in dashes if _depth(lines[i]) == top]
        for n, (first, last) in enumerate(zip(items, items[1:] + [stop]), 1):
            column = len(re.match(r"^\s*-\s+", lines[first]).group())  # type: ignore[union-attr]
            step = _keyed(lines, first, last, column)
            if "if" not in step or not needs_pull_request(condition := _scalar(lines, step["if"], column)):
                continue
            named = next((_scalar(lines, step[k], column) for k in ("name", "id") if k in step), "")
            out.append((f"step '{named}' of job {job}" if named else f"step {n} of job {job}", condition))
    return out


def concurrency_problems(files: dict[str, str]) -> list[str]:
    """A workflow a pull request starts without the factory's concurrency (CONCURRENCY, word for word), an older one
    included: a push to a pull request would leave its older runs going, or every push to a branch would queue a run
    of its own, and CI would test heads nobody reads."""
    return [f"{path} runs on pull requests without the factory's concurrency, word for word: older runs would go on "
            f"testing heads nobody reads. Put at its top level, in place of any concurrency it has:\n{CONCURRENCY}"
            for path, text in sorted(files.items())
            if "pull_request" in on_events(text) and CONCURRENCY not in text]


def branch_problems(files: dict[str, str], branch: str) -> list[str]:
    """No workflow that a push to `branch` starts: the lane's candidates would wait for checks that never come."""
    from ..merge.decide import glob_regex

    for text in files.values():
        filters = push_branches(text)
        if filters is not None and (not filters or any(glob_regex(f).match(branch) for f in filters
                                                         if not f.startswith("!"))):
            return []
    return [f"no workflow runs on a push to {branch.rpartition('/')[0]}/…, where the lane tests a change before it "
            f"lands: add '{branch.rpartition('/')[0]}/**' to the push branches of the workflow that runs the gate check"]


def router_problems(settings: CiSettings, files: dict[str, str]) -> list[str]:
    """Why the project's jobs would not follow the routing state: the router missing or edited, or a job that names
    its runner itself (it would stay behind when CI moves)."""
    problems = []
    want = render_router(settings)
    have = files.get(ROUTER_PATH)
    if have is None:
        problems.append(f"{ROUTER_PATH} is missing (factory ci init writes it)")
    elif have != want:
        problems.append(f"{ROUTER_PATH} differs from what .factory.toml [ci] gives (factory ci init rewrites it)")
    callers = [p for p in files if p != ROUTER_PATH]
    if not any("uses: ./" + ROUTER_PATH in files[p] for p in callers):
        problems.append(f"no workflow calls the router (a job `uses: ./{ROUTER_PATH}`)")
    for path in sorted(callers):
        for n, line in enumerate(files[path].splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            m = RUNS_ON.match(line)
            if m and "needs." not in m.group(1) and "inputs." not in m.group(1):
                problems.append(f"{path}:{n} names its runner itself ({m.group(1).strip()}): it would not move "
                                "with CI; use the router's light or heavy output")
    return problems
