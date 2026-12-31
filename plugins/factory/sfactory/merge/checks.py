"""Run the full tests on a pull request's head and wait for them: its own part, apart from whether it may land
(decide.permits).

It answers one question, the checks of the exact commit the pull request's branch is at, whichever branch they ran on:
passed, red (with the failed jobs' log handed back, so the build that made the head can fix it), or ended by the world
(a cancelled or timed-out job, re-run once per head). A head with no checks has the full tests started on it through
the CI port (`Provider.start`, under `pr-<number>`: on GitHub Actions a push of the commit to `lane/pr-<number>`),
which starts nothing on a commit that has a run of them; one that git says conflicts with its base fails at once with
the word `conflict`, and a start the CI system refused for good ends with the word `refused`. Holds, reviews, a behind
branch and a conflict that appears after the checks are read are the lane's. Read once: not known yet, a flow step
waits for the next CI run to finish on that commit (`ci.branch_passed`, `ci.branch_failed`, or a pull request event
naming it) and reads again; no time ends it.

    factory pr checks <n>    exit 0 passed, 1 red, not open, a conflicting head with no checks (the word `conflict`)
                             or a start the CI system refused for good (the word `refused`), 75 the world or git could
                             not be asked (run the step again); not yet: a step's result says what it waits for (exit
                             0), and by hand it says so and exits 75

Passed, it keeps `checks.md` in the step's output folder: the commit they passed on, which a report cites.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from ..causes import TEMPFAIL
from ..ci.model import Pipeline
from ..ci.providers import StartRefused
from ..events import Conflicts
from .decide import Policy, ci_words, gate_green, short, standing, world_failed
from .forge import Forge, ForgeError
from .model import FAILED_CONCLUSIONS, MERGED, WORLD_CONCLUSIONS, Check, PullRequest

Say = Callable[[str], None]


MERGED_WORD = "merged"  # the step's outcome for a pull request the person merged (blocks/ci-checks.toml `outcomes`)
CONFLICT_WORD = "conflict"  # the word it fails with for a head that conflicts with its base: CI never runs on one
STEP_NAME = "pr-{}"  # the name a flow's test step starts the full tests under: the measure tells them from the
# landing's own run (its number) by it, read back through the CI port (Provider.started_as)
REFUSED_WORD = "refused"  # the step's outcome when the CI system refused to start the tests for good: no code change
# fixes it, so a flow routes it to where a person sees it, never back to an agent step
ENDS = {MERGED_WORD: "is merged", CONFLICT_WORD: "conflicts with its base, so CI never runs on it",
        REFUSED_WORD: "could not have its full tests started: the CI system refused"}
KEPT = "checks.md"  # what a step that waited keeps: CI passed on the pull request, and the commit it passed on


class State(StrEnum):
    PASSED = "passed"
    RED = "red"  # the code's: a check failed
    WORLD = "world"  # every red check was ended by the world (cancelled, timed out, never started)
    WAIT = "wait"  # not known yet
    NONE = "none"  # no checks on the commit (yet, or CI skipped it)
    GONE = "gone"  # the pull request closed without merging
    MERGED = "merged"  # the person merged it: the goal, which the landing takes from here


@dataclass(frozen=True)
class Reading:
    state: State
    words: str
    head: str = ""
    why: str = ""  # a commit with no checks: the reason `without_checks` read it by (DOCS_ONLY, NO_CI), which a face words


DOCS_ONLY, NO_CI = "docs-only", "no-ci"  # why a commit with no checks needs no start: it changes only what CI skips; no CI


def read(pr: PullRequest, head: str, checks: tuple[Check, ...], policy: Policy) -> Reading:
    """The checks of the commit `head` (the pull request's branch as the forge has it now), judged once none of them
    runs; a commit with none is NONE, which `without_checks` reads. Pure."""
    if pr.state == MERGED:
        return Reading(State.MERGED, "the pull request is merged: the landing takes it from here", head)
    if pr.state != "OPEN":
        return Reading(State.GONE, f"the pull request is {pr.state.lower()}", head)
    return judge(checks, policy, head)


def without_checks(head: str, policy: Policy, files: tuple[str, ...], configured: bool) -> Reading | None:
    """How a commit with no checks at all reads: the one rule the "Run the full tests" step and the lane share.
    Docs-only (`[merge] docs_only`, the paths CI skips) passes. With no CI configured (`configured`, the CI system's
    own answer, or checks the forge shows on the default branch from a CI the factory has no port for) it passes,
    unless `[ci] gate` names a check, which can then never pass: GONE, with the words. Each reading names its reason
    (`why`), which a face words (ci/control.py TIP_WORDS). None: CI runs here, so the commit's full tests are to be
    started."""
    if policy.is_docs_only(files):
        return Reading(State.PASSED, "docs-only, no checks", head, DOCS_ONLY)
    if configured:
        return None
    if policy.gate_check:
        return Reading(State.GONE, f"no CI is configured here, so '{policy.gate_check}' ([ci] gate) can never pass",
                       head, NO_CI)
    return Reading(State.PASSED, "no CI configured", head, NO_CI)


def judge(checks: tuple[Check, ...], policy: Policy, head: str = "") -> Reading:
    """CI's one verdict on a commit from all its check runs, which every reader uses: the lane on its candidate and on
    the default branch (the forge's `base_ci`), and a release (deploy/releases.py). Each check as it
    stands (`decide.standing`); judged once none of them goes; with a gate named (`[ci] gate`), passed only once it
    passed too. Pure."""
    checks = tuple(c for c in checks if c.name)
    words, failed, pending = ci_words(checks, policy)
    if words == "no checks yet":
        return Reading(State.NONE, words, head)
    if pending:
        return Reading(State.WAIT, words, head)
    if failed:
        return Reading(State.WORLD if world_failed(checks, policy) else State.RED, words, head)
    if not gate_green(checks, policy):
        return Reading(State.WAIT, f"no green '{policy.gate_check}' yet", head)
    return Reading(State.PASSED, words, head)


def settle(seen: Reading, checks: tuple[Check, ...], policy: Policy,
           ended: Callable[[], tuple[Pipeline, ...]]) -> Reading:
    """A reading with no verdict and no check still going (no checks at all, or every check done and the gate's not
    among them) is settled by the CI system's own runs: once every run of the full tests on the commit has ended
    (`ended`, the CI port's `Provider.ended`), no verdict is coming, so the commit is red, naming the runs. While one
    goes or none shows, and for every reading that has a verdict or a check going, `seen` as it is: `ended` is asked
    only where the checks alone leave the wait without an end."""
    if seen.state not in (State.NONE, State.WAIT) or ci_words(checks, policy)[2]:
        return seen
    runs = ended()
    if not runs:
        return seen
    missing = "no check" if seen.state is State.NONE else seen.words.removesuffix(" yet")
    return Reading(State.RED, f"ended with {missing}: " + "; ".join(
        f"{p.workflow} {p.state}" + (f" ({p.url})" if p.url else "") for p in runs), seen.head)


def keep(out: Path | None, seen: Reading, number: int) -> None:
    """Keep the passed checks in a step's output folder, saying what they are (CI on the pull request) and naming the
    whole commit they ran on: whoever reads only this file (a report, the brief's written pass) knows CI passed."""
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / KEPT).write_text(f"CI on pull request #{number} passed on commit {seen.head}: {seen.words}.\n")


ASKED = "checks-asked.json"  # in the step's output folder: the re-runs asked for on each head, kept between its reads


def _asked(out: Path | None) -> dict[str, dict[str, object]]:
    try:
        data = json.loads((out / ASKED).read_text()) if out else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _ask(out: Path | None, asked: dict[str, dict[str, object]], head: str, **mark: object) -> None:
    asked[head] = {**asked.get(head, {}), **mark}
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / ASKED).write_text(json.dumps(asked))


def newest_failed(checks: tuple[Check, ...]) -> str:
    """When the newest failed check run on a commit started: a re-run asked for has shown once a failure is newer."""
    return max((c.started for c in standing(checks) if c.conclusion in FAILED_CONCLUSIONS), default="")


def check_once(forge: Forge, number: int, policy: Policy, say: Say, log: Callable[[str], str], conflicts: Conflicts,
               hold: Callable[[str], tuple[bool, str] | None] = lambda head: None,
               passed: Callable[[Reading], None] = lambda seen: None, out: Path | None = None,
               configured: Callable[[], bool] = lambda: True,
               failed_on: Callable[[str], None] = lambda head: None,
               outcome: Callable[[str], None] = lambda word: None,
               start: Callable[[str], bool] = lambda head: False,
               forget: Callable[[], None] = lambda: None,
               ended: Callable[[str], tuple[Pipeline, ...]] = lambda head: ()) -> tuple[int | None, str, str]:
    """One read of the full tests on the pull request's head: (exit, the head, its url). The head is the commit its
    branch points at on the forge now (the pull request's own view can lag a push), and its checks are the commit's,
    whichever branch they ran on. 0 passed, or merged by the person (the goal: `outcome(MERGED_WORD)`, which the
    step's flow routes to the landing, never back to the build); 1 red, with `log(head)` said last (where a step's
    tail shows it), closed without merging, no CI that could ever judge it, or a head with no checks that git says
    conflicts with its base (`outcome(CONFLICT_WORD)`: it is sent to the step that resolves it before anything tests
    it), or the CI system refused to start the tests for good (`StartRefused`: `outcome(REFUSED_WORD)`, never sent to
    the build as red); 75 git could not be asked that, the forge could not be read, the CI system could not be reached
    to start the tests, or the world ended a job again after one re-run (the step runs again: never the work before
    it); None not known yet, the tests just started (`start(head)`, the CI port's: a head with no checks has them
    started here, and the port starts nothing on a commit that has a run of them), a re-run asked for, or the CI
    system re-running it itself (`hold(head)`, as the merge gate reads it): the step waits for CI to finish on that
    commit. A head whose checks give no verdict with none still going is red once every run of the full tests on it
    has ended (`ended(head)`, the CI port's, by `settle`): no verdict is coming. A head with no checks is read once
    more by `without_checks`, the rule the lane shares: docs-only passes,
    and a repo with no CI configured passes unless a gate check is named that can never be green. Red checks run again
    once before they count, so one flaky test does not send the work back, and checks red on their own re-run count; a
    job the world ended has its own one re-run. Whether a head was re-run, and for which kind, is the CI system's
    record (`forge.reran`); `out` keeps only that a re-run asked for has not shown yet. Red, `failed_on(head)` is told
    the commit it failed on: the step's cause names it. A pull request merged or closed has nothing more tested under
    the step's name: `forget()` (the CI port's) drops what its start left, and one that cannot be dropped is said."""
    try:
        pr = forge.pull_request(number)
        head = (None if pr.cross_repo or pr.state != "OPEN" else forge.pushed(pr.branch)) or pr.head
        checks = forge.commit_checks(head)
        seen = read(pr, head, checks, policy)
    except ForgeError as e:
        say(f"NOT KNOWN #{number}: the forge could not be read ({e}) (exit {TEMPFAIL}: run it again)")
        return TEMPFAIL, "", ""
    say(f"CHECKS #{number}" + (f" at {short(seen.head)}" if seen.head else "") + f": {seen.words}")

    def settled() -> Reading | None:
        """`seen`, red when no verdict is coming (`settle`); None, said, when the CI system's runs could not be read."""
        try:
            found = settle(seen, checks, policy, lambda: ended(seen.head))
        except Exception as e:  # noqa: BLE001 — whatever the CI system's read raises: said, the world's
            say(f"NOT KNOWN #{number}: the runs of the full tests on {short(seen.head)} could not be read ({e}) "
                f"(exit {TEMPFAIL}: run it again)")
            return None
        if found is not seen:
            say(f"CHECKS #{number} at {short(seen.head)}: {found.words}")
        return found
    if seen.state is State.PASSED:
        passed(seen)
        return 0, seen.head, pr.url
    if seen.state in (State.MERGED, State.GONE):
        try:
            forget()
        except Exception as e:  # noqa: BLE001 — whatever the CI system's drop raises: said, the step still ends
            say(f"CHECKS #{number}: what its tests' start left could not be dropped ({e})")
        if seen.state is State.MERGED:
            outcome(MERGED_WORD)
            return 0, seen.head, pr.url
        return 1, seen.head, pr.url
    if seen.state is State.NONE:
        try:
            runs, files = configured(), forge.files(number)
        except Exception as e:  # noqa: BLE001 — whatever the CI system's or the forge's read raises: said, the world's
            say(f"NOT KNOWN #{number}: whether CI runs here could not be read ({e}) (exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        if (ruled := without_checks(seen.head, policy, files, runs)) is not None:
            say(f"CHECKS #{number}: {ruled.words}")
            if ruled.state is State.PASSED:
                passed(ruled)
                return 0, seen.head, pr.url
            return 1, seen.head, pr.url
        merges = conflicts(pr.base_sha, seen.head) if pr.base_sha else None  # git's word, never the forge's flag
        if merges is None:
            say(f"NOT KNOWN #{number}: git could not be asked whether {short(seen.head)} conflicts with {pr.base} "
                f"(the head or the base is not in this clone after a fetch, or git failed) (exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        if merges:
            say(f"CONFLICT #{number}: it {ENDS[CONFLICT_WORD]}: resolve it with {pr.base}")
            outcome(CONFLICT_WORD)
            return 1, seen.head, pr.url
        if (found := settled()) is None:
            return TEMPFAIL, seen.head, pr.url
        seen = found
    if seen.state is State.NONE:
        try:
            started = start(seen.head)
        except StartRefused as e:  # the CI system refused for good: a retry would refuse again, and no code change
            outcome(REFUSED_WORD)  # fixes it, so its own word, which a flow routes to where a person sees it
            say(f"NOT STARTED #{number}: the full tests could not be started on {short(seen.head)}, because the CI "
                f"system refused: {e}")
            return 1, seen.head, pr.url
        except Exception as e:  # noqa: BLE001 — whatever else the CI system's start raises: said, the world's
            say(f"NOT KNOWN #{number}: the full tests could not be started on {short(seen.head)} ({e}) "
                f"(exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        say(f"TESTS #{number}: the full tests " + ("started" if started else "already run") + f" on {short(seen.head)}")
        return None, seen.head, pr.url
    asked = _asked(out)
    mine = asked.get(seen.head, {})
    if mine.get("since") is not None:
        if seen.state in (State.RED, State.WORLD) and mine["since"] and newest_failed(checks) <= str(mine["since"]):
            return None, seen.head, pr.url  # a re-run was asked for, and what shows is still the run before it (a CI
            # system that gives no start time is taken at its word)
        _ask(out, asked, seen.head, since=None)  # it showed
    if seen.state is State.WAIT:
        if (found := settled()) is None:
            return TEMPFAIL, seen.head, pr.url
        seen = found
    if seen.state is State.WAIT:
        return None, seen.head, pr.url
    try:
        ended = forge.reran(seen.head)  # the CI system's own record: how each attempt it ran again had ended
    except ForgeError as e:
        say(f"NOT KNOWN #{number}: the forge could not be read ({e}) (exit {TEMPFAIL}: run it again)")
        return TEMPFAIL, seen.head, pr.url
    if ended is None:
        return None, seen.head, pr.url  # a re-run goes: the next CI run to finish is the word
    if seen.state is State.WORLD:
        if ended & WORLD_CONCLUSIONS:  # its one re-run for what the world ended was had
            say(f"NOT KNOWN #{number}: the world, not the code, ended a CI job again (exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        say(f"CI: the world ended a job, not the code: re-running {short(seen.head)}")
        try:
            taken = forge.rerun_world_failures(seen.head)
        except ForgeError:
            taken = False
        if not taken:
            say(f"NOT KNOWN #{number}: the re-run was not taken (exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, seen.head, pr.url
        _ask(out, asked, seen.head, since=newest_failed(checks))
        return None, seen.head, pr.url
    answer = hold(seen.head)
    if answer is None and not ended & (FAILED_CONCLUSIONS - WORLD_CONCLUSIONS):  # once: red on their own re-run counts
        try:
            taken = forge.rerun_failed(seen.head)
        except ForgeError:
            taken = False
        if taken:
            say(f"CI: {seen.words}: running the failed jobs again, once, before it counts")
            _ask(out, asked, seen.head, since=newest_failed(checks))
            return None, seen.head, pr.url
    if answer:
        say(f"CI SYSTEM: {answer[1]}")
        if answer[0]:
            return None, seen.head, pr.url
    try:
        text = log(seen.head).strip()
    except Exception as e:  # noqa: BLE001 — whatever the CI system's command does: said, never raised
        text = f"(the log could not be read: {str(e)[:200]})"
    failed_on(seen.head)
    say(f"RED #{number} at {short(seen.head)}: fix it on this branch. The failed jobs' log:")
    say(text or "(the CI system kept no log of the failed jobs)")
    return 1, seen.head, pr.url
