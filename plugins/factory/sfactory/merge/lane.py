"""The lane: one way onto the default branch per project, one change after another (docs/designs/merge-gate.md, "The
lane").

Entry is the yes: `factory pr queue N` writes the change's place in the lane's own record (queue.py) at the head the
yes was for, and puts the lane's label on the pull request, which shows it. A pull request a person labels by hand
enters the same way when the lane next looks. A pull request marked to go first (FIRST), or a revert, jumps the line.

The lane builds a candidate, the base plus the change, as a commit of its own on a branch of its own (BRANCH), starts
the full tests on it through the CI port (`Provider.start`: the one place they always run), and moves the base to that
same commit: what was tested is what lands. The change's own branch is not touched, so the yes still stands for its
head. Each fact is about one exact commit:

- a conflict is what git says when it merges the base and the change, never the forge's stored flag;
- the checks are the checks of the candidate, whichever branch they ran on; none yet, they are started; not known yet
  means wait; a commit with no checks at all is read as the "Run the full tests" step reads one (checks.without_checks);
- a change already current with the base lands on its own head's checks, without a second run (the port starts
  nothing on a commit that has a run of them);
- a start the CI system refused for good is kept on the entry and the lane holds, trying it again first on each pass;
- a candidate whose checks give no verdict with none still going (no check at all, or not the gate's) is red once
  every run of the full tests on it has ended (the CI port's `ended`, by `checks.settle`): no verdict is coming, so
  the wait ends, whatever kept the run from giving one;
- the base's newest commit with no tests (it reached the base outside the lane) has them started, holding nothing,
  unless it reads as the step reads a commit with none (docs-only, or no CI here: `untested`);
- what the CI port's starts left under a change's names is dropped (`Provider.forget`) once it lands or leaves, and
  each pass drops what they left under a pull request that is no longer open, however it ended (`sweep`): the net under
  every other drop, which `pending` counts as work so the hourly look runs it;
- failed checks are run again once before the change is put out, so one flaky test does not eject it, and checks
  that fail on their own re-run put it out;
- the base moved by someone outside the lane: the candidate is built again on it;
- a candidate that would break the live config (the flows and settings on the config branch, read with the candidate's
  code at the branch's head as it lands) is put out naming what breaks: the branch may have moved after CI ran.

A change that conflicts, fails, was pushed since its yes, or no longer passes the merge gate's rules (`decide.permits`,
the one owner of may-this-land) is put out: the reason, and the failed jobs' log, are written on the pull request and
in the record, with a word its own run routes on (OUTCOMES), and the lane goes on. While the base's own checks are
red, or while production's newest rollout failed, the lane holds; only a change marked to go first (a revert, a fix
forward) may pass. The lane does not wait while a rollout soaks: it records which rollout carries each change it
landed (rollouts.py) and takes the next. `[landing] candidates` changes are tested at once: the
second on the base plus the first, and so on.

`run` is one pass: it lands what it can until nothing is queued, the lane holds, or a candidate's checks are not known
yet; then its flow step waits, holding nothing, for CI to finish on that commit, and runs again. Everything it knows is
in the record, so a pass goes on from where the last one was: a candidate still on the current base keeps its checks.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from ..causes import TEMPFAIL
from ..ci import control as ci_control
from ..ci.model import Pipeline
from ..ci.providers import ForgetRefused, ProviderError, StartRefused
from .. import config as config_mod
from .. import confighome
from .. import gh as gh_mod, runlog
from ..events import LANE_HEADS, commit_of
from . import gitrepo, queue
from . import rollouts as rollouts_mod
from .checks import STEP_NAME, Reading, Say, State, judge, newest_failed, settle, without_checks
from .decide import Policy, permits, short
from .forge import Forge, ForgeError
from .gitrepo import Git, GitError
from .model import MERGED, BaseCi, PullRequest

QUEUED = "lane.queued"  # the event a change entering the lane leaves: the landing flow starts on it
LANDED_EVENT = "lane.landed"  # the lane's word that a change landed and its rollout is final: a run waiting on it goes on
OUT_EVENT = "lane.out"  # the lane's word that a change was put out, or closed outside it
TOLD = (LANDED_EVENT, OUT_EVENT)
LABEL = "landing"  # on a pull request in the lane: it shows the place, and a person labels one made by hand with it
FIRST = "landing:first"  # marked to go first: it jumps the line, and may pass a held lane (keep it rare)
BRANCH = LANE_HEADS  # the lane's own branches, lane/<number>: a candidate's checks run there
OUT_MARKER = "<!-- lane:out -->"
CHECKS = "checks"  # put out for its full tests: the build fixes it, and its yes stands (unasked.fixed)
OUTCOMES = ("conflict", CHECKS, "rules")  # why a change was put out: its resolve step, its build, a person
REFUSED = "refused"  # an entry whose start (or publishing push) the CI system refused for good: the lane holds on it,
# and tries that start again first on each pass, until it goes through
SHA_WORD = re.compile(r"\b[0-9a-f]{7,40}\b")  # a commit as a log names it, short or whole
REVERTS = re.compile(r"^Reverts\s+(?:[\w.-]+/[\w.-]+)?#(\d+)\b", re.M)  # the body the forge writes for a revert


RERUNNING = "lane-reruns.json"  # in the step's output folder: the candidates whose re-run was asked for


def read_rerunning(path: Path | None) -> dict[str, str]:
    try:
        data = json.loads(path.read_text()) if path else {}
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def keep_rerunning(path: Path | None, rerunning: dict[str, str]) -> None:
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rerunning))


class Turn(StrEnum):
    AGAIN = "again"  # something changed: look again now
    WAIT = "wait"  # a candidate's checks are not known yet: look again once CI's word on it comes
    DONE = "done"  # nothing is queued
    HELD = "held"  # the lane holds, and nothing queued may pass it


def reverts(title: str, body: str) -> int:
    """The pull request a revert reverts, from the body the forge writes for one; 0 for any other."""
    found = REVERTS.search(body or "")
    return int(found.group(1)) if found and title.startswith("Revert ") else 0


@dataclass
class Lane:
    project: str
    base: str  # the default branch
    forge: Forge
    git: Git
    policy: Policy
    landing: config_mod.Landing
    log: Callable[[str], str]  # the failed jobs' log of a commit
    say: Say
    rollouts: rollouts_mod.Read | None = None  # production's rollouts; None: the project ships nothing
    # candidates whose re-run was asked for: the newest failure then (checks.newest_failed), kept by the step between
    # its passes; a newer one is the re-run's
    rerunning: dict[str, str] = field(default_factory=dict)
    waits_on: str = ""  # the candidate whose checks the pass ended waiting for
    about: str = ""  # its pull request's url when the candidate is that pull request's own head (its CI is the PR's)
    # what keeps a pair (a candidate's code, the config branch's head) from being live (`live_at`); None: not checked
    live: Callable[[config_mod.Revision], list[str]] | None = None
    # the CI port's start (ci/providers.py Provider.start): the full tests on a commit under a name, nothing new on a
    # commit that has a run of them; None: nothing here starts them (a test's lane)
    start: Callable[[str, str], bool] | None = None
    # whether CI runs here (merge/cli.py ci_configured, as the checks step reads it): a commit with no checks is read
    # by checks.without_checks
    configured: Callable[[], bool] = lambda: True
    # the CI port's other half of `start` (Provider.forget): drops what a start left under a name; None: nothing to drop
    forget: Callable[[str], None] | None = None
    # the names the CI port's starts left something under (Provider.names_left), which each pass sweeps; None: none
    names_left: Callable[[], Iterable[str]] | None = None
    # the CI port's word that every run of the full tests on a commit has ended (Provider.ended): what ends the wait
    # for a candidate whose checks give no verdict (checks.settle); None: nothing here can say (a test's lane)
    ended: Callable[[str], tuple[Pipeline, ...]] | None = None

    # ---- entry -------------------------------------------------------------------------------------------------

    def enter(self, number: int, by: str, first: bool = False) -> int:
        """The yes: put the pull request in the queue at its head now. The merge gate's hold comes off (this is the
        person's release), the lane's label goes on. 0 queued; 1 not open, or the forge refused."""
        try:
            pr = self.forge.pull_request(number)
            if pr.state == MERGED:  # the person merged it themselves: it has landed, and the run's wait reads so
                self.merged(queue.queue(self.project, number, pr.head, pr.title, by), pr)
                return 0
            if pr.state != "OPEN":
                self.say(f"#{number} is {pr.state.lower()}: nothing to land")
                return 1
            revert = reverts(pr.title, pr.body)
            entry = queue.queue(self.project, number, pr.head, pr.title, by, first or bool(revert), revert)
            if self.policy.hold_label in pr.labels:
                self.forge.set_label(number, self.policy.hold_label, False)  # the yes is the person's release
            for label in (LABEL, *([FIRST] if entry.priority else [])):
                if label not in pr.labels:
                    self.forge.set_label(number, label, True)
        except ForgeError as e:
            self.say(f"#{number}: {e}")
            return 1
        place = [e.pr for e in queue.waiting(self.project)].index(number) + 1
        self.say(f"QUEUED #{number} at {short(pr.head)}: place {place} in the lane"
                 + (" (marked to go first)" if entry.priority else ""))
        return 0

    def adopt(self) -> None:
        """A pull request labelled by hand enters at its head now; one put out and labelled again takes its place
        back."""
        for number in unknown_labelled(self.project, self.forge):
            pr = self.forge.pull_request(number)
            if pr.state == "OPEN":
                revert = reverts(pr.title, pr.body)
                queue.queue(self.project, number, pr.head, pr.title, "label", FIRST in pr.labels or bool(revert), revert)
                self.say(f"QUEUED #{number} at {short(pr.head)}: labelled `{LABEL}` by hand")

    # ---- the loop ----------------------------------------------------------------------------------------------

    def run(self) -> tuple[int, dict[str, str] | None]:
        """One pass: land what is queued, one after another, until the lane must wait. (0, None) nothing is left or
        the lane holds (the record says why); (0, match) a candidate's checks are not known yet: the step waits for
        CI to finish on that commit (`ci.branch_passed`, `ci.branch_failed` with this data) and runs again, going on
        from the lane's record; (75, None) the world could not be read (the step runs again)."""
        last = ""
        self.sweep()
        while True:
            self.waits_on = self.about = ""
            try:
                turn, words = self.turn()
            except (ForgeError, GitError, ProviderError) as e:
                self.say(f"LANE: the world could not be read: {e} (exit {TEMPFAIL}: run it again, it goes on from here)")
                return TEMPFAIL, None
            if words != last:
                self.say(f"LANE: {words}")
                last = words
            if turn in (Turn.DONE, Turn.HELD):
                return 0, None
            if turn is not Turn.AGAIN:
                return 0, {"commit": commit_of(self.waits_on)} if self.waits_on else {}

    def turn(self) -> tuple[Turn, str]:
        """One look at the lane, and the one thing it does next."""
        failed = self.follow()
        self.adopt()
        holds = [f"the rollout of {failed.release} failed: revert it, or fix forward (a change marked to go first)"
                 ] if failed else []
        for entry in queue.entries(self.project, queue.WAITING):  # a refused start, tried again first
            if entry.outcome != REFUSED:
                continue
            try:
                self.publish_and_start(entry, entry.candidate)
            except StartRefused:
                holds.append(f"#{entry.pr}: {entry.reason}")  # still refused: the record stands, the lane holds
            else:
                queue.put(entry, outcome="", state=queue.TESTING, reason=f"testing {short(entry.candidate)}")
        waiting = queue.waiting(self.project)
        base = self.forge.base_ci(self.base)
        if self.start is not None and (tip := untested(base, self.policy, self.configured)):  # it reached the default
            try:  # branch outside the lane (a merge by hand): its tests start here, and no change waits on them, so a
                self.start(tip, self.base)  # start that fails is said and the queue goes on
            except ProviderError as e:
                self.say(f"LANE: the tests on {self.base}'s newest commit {short(tip)} could not be started: {e} (the "
                         "next pass tries again)")
        elif base.untested == "":  # the newest commit has its checks: what its start left is no longer read
            self.drop(self.base)
        if base.red:  # whether or not a change waits: a red base is the lane's fact
            holds.append(f"{self.base}'s checks are red ({base.url}): nothing lands on top of it but a change marked to "
                         "go first")
        queue.hold(self.project, "; ".join(holds))
        if not waiting:
            return Turn.DONE, "nothing queued" + (f"; held: {holds[0]}" if holds else "")
        if holds:
            waiting = [e for e in waiting if e.priority]
            if not waiting:
                return Turn.HELD, "; ".join(holds)
        tip = self.git.tip(self.base)
        self.git.fetch(tip)
        train: list[queue.Entry] = []
        for entry in waiting[:self.landing.candidates]:
            made = self.prepare(entry, tip, first=not train)
            if made is Turn.AGAIN:
                return made, f"#{entry.pr} left the lane"
            if made is Turn.HELD:  # the CI system refused its start: kept on the entry, the lane holds on it
                said = f"#{entry.pr}: {(queue.get(self.project, entry.pr) or entry).reason}"
                queue.hold(self.project, "; ".join([*holds, said]))
                return made, said
            if isinstance(made, Turn):
                break  # it waits for the ones before it to land
            train.append(made)
            tip = made.candidate
        return self.judge(train)

    def prepare(self, entry: queue.Entry, tip: str, first: bool) -> queue.Entry | Turn:
        """The entry's candidate on `tip`, built, published and started when it has none there yet. Turn.AGAIN when
        the entry left the lane; Turn.WAIT when it conflicts with an earlier candidate (it is tested once those landed);
        Turn.HELD when the CI system refused its start for good (`refused`)."""
        pr = self.forge.pull_request(entry.pr)
        if entry.state == queue.TESTING and entry.candidate:
            try:
                self.git.fetch(entry.candidate)  # a run that goes on may be in another checkout than the one that built it
            except GitError:
                entry = queue.put(entry, state=queue.QUEUED, candidate="", base="", reason="its candidate is gone: "
                                  "building it again")
            else:
                if self.git.contains(tip, entry.candidate):
                    return self.landed(entry, pr.branch, pr.cross_repo)  # moved before the lane stopped: recorded now
        if pr.state == MERGED:  # merged outside the lane: the goal, reached by the person's own hand
            self.merged(entry, pr)
            return Turn.AGAIN
        if pr.state != "OPEN":
            queue.put(entry, state=queue.GONE, reason=f"{pr.state.lower()} outside the lane")
            self.drop(*names(entry.pr))
            return Turn.AGAIN
        if pr.head != entry.head:
            return self.put_out(entry, "rules", f"pushed since the yes (now {short(pr.head)}, the yes was for "
                                                f"{short(entry.head)}): its own run queues it again")
        denied = permits(pr, self.forge.files(entry.pr), self.policy)
        if denied:
            return self.put_out(entry, "rules", f"the merge gate says {denied[0]}: {denied[1]}")
        if entry.state == queue.TESTING and entry.candidate and entry.base == tip:
            return entry  # built on this base already: its checks go on
        self.git.fetch(entry.head)
        if self.git.contains(entry.head, tip):
            candidate = entry.head  # current with the base: the candidate is its head, tested once wherever it was
        else:
            built = self.git.build(tip, entry.head, f"Merge pull request #{entry.pr} from {pr.branch}\n\n{pr.title}")
            if built.conflicts:
                if not first:
                    return Turn.WAIT
                return self.put_out(entry, "conflict", f"conflicts with {self.base} at {short(tip)} in "
                                    + ", ".join(built.conflicts[:8]) + (" …" if len(built.conflicts) > 8 else ""),
                                    against=tip)
            candidate = built.sha
        try:  # started, which publishes it; the port starts nothing on a commit with a run of them
            self.publish_and_start(entry, candidate)
        except StartRefused as e:
            return self.refused(queue.put(entry, base=tip), candidate, e)
        return queue.put(entry, state=queue.TESTING, candidate=candidate, base=tip, reruns=0, outcome="", log="",
                         reason=f"testing {short(candidate)}" + ("" if candidate == entry.head else
                                                                 f" ({self.base} at {short(tip)} with the change)"))

    def judge(self, train: list[queue.Entry]) -> tuple[Turn, str]:
        """The first candidate's checks: land it, run them again, put it out, or wait."""
        if not train:
            return Turn.WAIT, "waiting for the changes before it"
        entry = train[0]
        self.waits_on = entry.candidate
        if entry.candidate == entry.head:  # current with the base: its checks run on the pull request, which can be heard
            self.about = self.forge.pull_request(entry.pr).url
        found = self.forge.commit_checks(entry.candidate)
        seen: Reading = judge(found, self.policy, entry.candidate)
        if seen.state is State.NONE:
            ruled = without_checks(entry.candidate, self.policy, self.forge.files(entry.pr), self.configured())
            if ruled is not None and ruled.state is State.GONE:  # a gate with no CI to make it: the project's fact
                queue.put(entry, reason=ruled.words)
                return Turn.HELD, f"#{entry.pr}: {ruled.words}"
            seen = ruled or seen
        if (ended := self.ended) is not None:  # no verdict and no check going: red once its runs have all ended
            seen = settle(seen, found, self.policy, lambda: ended(entry.candidate))
        asked = self.rerunning.get(entry.candidate)
        if seen.state in (State.RED, State.WORLD) and asked and newest_failed(found) <= asked:
            return Turn.WAIT, f"#{entry.pr}: waiting for the re-run to show"  # what shows is the run before it
        self.rerunning.pop(entry.candidate, None)
        if seen.state in (State.WAIT, State.NONE):
            if seen.state is State.NONE and self.start is not None:
                try:
                    self.start(entry.candidate, str(entry.pr))  # none yet: started (a commit with a run is not)
                except StartRefused as e:
                    return self.refused(entry, entry.candidate, e), f"#{entry.pr}: refused"
            queue.put(entry, reason=f"testing {short(entry.candidate)}: {seen.words}")
            return Turn.WAIT, f"#{entry.pr} at {short(entry.candidate)}: {seen.words}"
        if seen.state is State.WORLD:  # the world ended a job, not the code: run it again, never at the change's cost
            self.forge.rerun_world_failures(entry.candidate)
            self.rerunning[entry.candidate] = newest_failed(found)
            queue.put(entry, reason=f"checks {seen.words}: the world ended a job, running it again")
            return Turn.WAIT, f"#{entry.pr}: the world ended a job, running it again"
        if seen.state is State.RED:
            if not entry.reruns and self.forge.rerun_failed(entry.candidate):  # once: red again on its re-run counts
                self.rerunning[entry.candidate] = newest_failed(found)
                queue.put(entry, reruns=entry.reruns + 1, reason=f"checks {seen.words}: running them again, once")
                return Turn.WAIT, f"#{entry.pr}: checks {seen.words}, running them again"
            try:
                text = self.log(entry.candidate).strip()
            except Exception as e:  # noqa: BLE001 — whatever the CI system's command does: said, never raised
                text = f"(the log could not be read: {str(e)[:200]})"
            self.put_out(entry, CHECKS, f"checks {seen.words} on {short(entry.candidate)}"
                         + (f" after {entry.reruns} re-run(s)" if entry.reruns else ""), text)
            self.rebuild(train[1:])  # built on top of it
            return Turn.AGAIN, f"#{entry.pr} put out: checks {seen.words}"
        if self.git.tip(self.base) != entry.base:
            self.rebuild(train)
            return Turn.AGAIN, f"{self.base} moved outside the lane: building the candidate again"
        if broken := self.breaks_config(entry.candidate, entry.base):
            self.put_out(entry, "rules", f"it would break the live config on {confighome.BRANCH}: "
                         + "; ".join(broken))  # each, whole: the PR's comment is where the author reads them
            self.rebuild(train[1:])  # built on top of it
            return Turn.AGAIN, f"#{entry.pr} put out: it would break the live config"
        refused = self.git.push(entry.candidate, self.base)
        if refused:
            self.rebuild(train)
            return Turn.AGAIN, f"{self.base} moved while landing #{entry.pr}: building the candidate again"
        pr = self.forge.pull_request(entry.pr)
        self.landed(entry, pr.branch, pr.cross_repo)
        return Turn.AGAIN, f"#{entry.pr} landed as {short(entry.candidate)}"

    def refused(self, entry: queue.Entry, candidate: str, e: StartRefused) -> Turn:
        """The CI system refused for good to take this candidate's full tests: kept on the entry (`outcome` REFUSED,
        the words as its reason, the candidate kept), so `turn` holds on it on every pass until a start goes through.
        A hold, never a failure of the landing step."""
        queue.put(entry, candidate=candidate, outcome=REFUSED,
                  reason=f"the full tests on {short(candidate)} could not be started, because the CI system refused: {e}")
        self.say(f"LANE: #{entry.pr}: the CI system refused to start its full tests: {e} (the lane holds until a start "
                 "goes through)")
        return Turn.HELD

    def publish_and_start(self, entry: queue.Entry, candidate: str) -> None:
        """Start a candidate's full tests (the CI port's), which publishes it too (a run that goes on in another
        checkout fetches it); with no CI port, publish a built candidate (the lane's git duty). The port's start is the
        one push of it: a push of the lane's own over an older candidate would carry what the base moved by, never the
        change, and a CI system that filters by path would start nothing. A push the forge refused for good
        (`gitrepo.refused`) is a StartRefused, as the port's own refusal is: one class for one cause."""
        if self.start is not None:
            self.start(candidate, str(entry.pr))
        elif candidate != entry.head:
            pushed = self.git.push(candidate, f"{BRANCH}{entry.pr}", force=True)
            if pushed:
                kind = StartRefused if gitrepo.refused(pushed) else GitError
                raise kind(f"the candidate {short(candidate)} could not be pushed to {BRANCH}{entry.pr}: {pushed}")

    def breaks_config(self, candidate: str, base: str) -> list[str]:
        """What the candidate's code breaks in the live config: the problems of the config branch's head now (the
        remote's) read with it that the same head read with `base` does not already have, so a config already broken
        on the default branch (a stricter engine, a change landed outside the lane) puts out no PR that did not cause
        it. Nothing for a project with no config branch: its own checks read its one file."""
        if self.live is None or not (head := self.git.tip(confighome.BRANCH)):
            return []
        self.git.fetch(head)
        found = self.live(config_mod.Revision(candidate, head))
        if not found:
            return []
        already = set(self.live(config_mod.Revision(base, head)))
        return [p for p in found if p not in already]

    def follow(self) -> rollouts_mod.Rollout | None:
        """Record which rollout carries each landed change and how it went; the newest finished rollout when it
        failed (the lane then holds). A record that cannot be read changes nothing and is said."""
        if self.rollouts is None:
            return None
        try:
            found = self.rollouts()
        except Exception as e:  # noqa: BLE001 — the deploy record is the world's: said, and landing goes on
            self.say(f"LANE: the rollouts could not be read ({str(e)[:200]})")
            return None
        for entry, carrier, seen, key in carried(self.project, found, self.git.contains):
            if (seen, key) != (entry.rollout_state, entry.rollout):
                queue.put(entry, rollout=key, rollout_state=seen)
                if carrier:
                    self.say(f"ROLLOUT #{entry.pr}: {seen} ({carrier.release}, {carrier.version[:7]})")
        return rollouts_mod.newest_failed(found)

    # ---- what becomes of a change ------------------------------------------------------------------------------

    def landed(self, entry: queue.Entry, branch: str, fork: bool) -> Turn:
        queue.put(entry, state=queue.LANDED, landed=entry.candidate, landed_at=queue.now(),
                  rollout_state=rollouts_mod.WAITING if self.rollouts else rollouts_mod.NONE,
                  reason=f"landed on {self.base} as {short(entry.candidate)}")
        self.say(f"LANDED #{entry.pr} as {short(entry.candidate)}  {entry.title}")
        self.git.delete(f"{BRANCH}{entry.pr}")  # its published candidate; one already gone is no error
        self.drop(*names(entry.pr))
        try:
            self.forge.set_label(entry.pr, LABEL, False)
        except ForgeError:
            pass  # the forge marks it merged; a label left on a merged pull request is no fact the lane reads
        if not fork:
            self.forge.delete_branch(branch)
        return Turn.AGAIN

    def merged(self, entry: queue.Entry, pr: PullRequest) -> None:
        """A pull request the person merged outside the lane has landed, as the forge merged it (its merge commit,
        else its head): recorded as the lane records its own landings, so its rollout is followed and its run told."""
        at = pr.merge_commit or pr.head
        queue.put(entry, state=queue.LANDED, landed=at, landed_at=queue.now(), candidate="", base="",
                  rollout_state=rollouts_mod.WAITING if self.rollouts else rollouts_mod.NONE,
                  reason=f"merged by hand on {self.base} as {short(at)}")
        self.say(f"LANDED #{entry.pr} as {short(at)}: merged by hand  {entry.title}")
        self.drop(*names(entry.pr))

    def put_out(self, entry: queue.Entry, outcome: str, reason: str, log: str = "", against: str | None = None) -> Turn:
        """Out of the lane, with the reason (and the log) on the pull request and in the record; its run takes it back.
        The record keeps the base it failed against (`against`: the tip it conflicts with; else the base its candidate
        was built on), which its run's cause names (`landing`), and, put out for its tests, the candidate the landing
        judged (`failure_cause` names the round's commits by it, and the week reads which commit was judged)."""
        queue.put(entry, state=queue.OUT, outcome=outcome, reason=reason, log=log,
                  candidate=entry.candidate if outcome == CHECKS else "",
                  base=entry.base if against is None else against)
        self.say(f"PUT OUT #{entry.pr}: {reason}")
        body = f"{OUT_MARKER}\n**Put out of the lane:** {reason}."
        if log:  # kept as its excerpt ([logs] excerpt_lines); its end, when longer than the forge takes
            fold = ("<details><summary>The failed jobs' log</summary>\n\n```\n", "\n```\n</details>")
            cut = "(cut to what a comment may hold: the lane's record has all of it)\n"
            room = gh_mod.BODY_CHARS - len(body) - len("\n\n") - sum(map(len, fold))
            shown = log if len(log) <= room else cut + log[-(room - len(cut)):]
            body += f"\n\n{fold[0]}{shown}{fold[1]}"
        try:
            self.forge.comment(entry.pr, body)
            self.forge.set_label(entry.pr, LABEL, False)
        except ForgeError as e:
            self.say(f"#{entry.pr}: the forge was not told ({e}); the lane's record says it")
        self.git.delete(f"{BRANCH}{entry.pr}")
        self.drop(*names(entry.pr))
        return Turn.AGAIN

    def drop(self, *names_: str) -> None:
        """Drop what the CI port's starts left under these names (`forget`): nothing reads it any more. One that
        cannot be dropped is said, never raised: the next landing, put-out or pass drops it (`forget_one`)."""
        for name in names_ if self.forget is not None else ():
            forget_one(name, self.forget, self.say, self.kept)  # type: ignore[arg-type]

    def sweep(self) -> None:
        """Drop what the CI port's starts left under the names of pull requests that are no longer open (`sweep`):
        whatever ended them. What cannot be read or dropped is said, never raised: the next pass sweeps again. A
        refusal kept for a name no start left anything under any more (dropped by hand) is let go."""
        if self.names_left is None or self.forget is None:
            return
        seen: list[str] | None = None

        def left() -> list[str]:
            nonlocal seen
            seen = list(self.names_left())  # type: ignore[misc]
            return seen
        sweep(left, self.forget, self.is_open, self.say, self.kept)
        for name in set(ci_control.refused_drops(self.project)) - set(seen) if seen is not None else ():
            ci_control.refuse_drop(self.project, name, "")

    def kept(self, name: str, refused: str) -> None:
        """Keep that the CI system refused for good to drop `name` (its words), or that it dropped it (""): in the CI
        port's memory (ci/control.py `refuse_drop`)."""
        ci_control.refuse_drop(self.project, name, refused)

    def is_open(self, number: int) -> bool:
        return self.forge.pull_request(number).state == "OPEN"

    def rebuild(self, entries: list[queue.Entry]) -> None:
        for e in entries:
            queue.put(e, state=queue.QUEUED, candidate="", base="", reruns=0, reason="waiting its turn")


def names(pr: int) -> tuple[str, str]:
    """The names the full tests of a change are started under: the landing's (its number) and a flow's test step's."""
    return str(pr), STEP_NAME.format(pr)


def pr_of(name: str) -> int | None:
    """The pull request a name the full tests were started under is for (the other half of `names`): its number, or
    `pr-<number>`; None for a name of no pull request (the default branch's)."""
    number = name.removeprefix(STEP_NAME.format(""))
    return int(number) if number.isdigit() else None


def ended_names(names_: Iterable[str], is_open: Callable[[int], bool]) -> list[str]:
    """The names among `names_` started for a pull request that is no longer open (`is_open`); a name of no pull
    request is never one."""
    open_: dict[int, bool] = {}
    out = []
    for name in names_:
        number = pr_of(name)
        if number is not None and not open_.setdefault(number, is_open(number)):
            out.append(name)
    return out


def refused_words(name: str, reason: str) -> str:
    """What a drop the CI system refused for good (`ci_control.refused_drops`) is to a person, and what ends it: the one
    sentence every face shows (the Desk's lane part, `factory pr queued`, the API's landing read) and the pass says.
    `reason`: the CI system's own words, which name what it kept (on GitHub Actions, the branch)."""
    number = pr_of(name)
    whose = f"the full tests of #{number}" if number is not None else f"the full tests started under {name}"
    return (f"What {whose} left stays: {reason}. It starts no landing and stays listed until it is gone: delete it by "
            "hand or lift what protects it, and the lane's next pass clears this.")


def forget_one(name: str, forget: Callable[[str], None], say: Say,
               kept: Callable[[str, str], None] = lambda name, refused: None) -> bool:
    """Drop what the CI port's start left under `name` (`forget`): whether it was dropped. One the CI system could
    not drop is said, never raised; one it refused for good (ForgetRefused) is also kept (`kept(name, words)`) and said
    as `refused_words` says it; the landing's look counts it as no work (`pending`) until a pass drops it, which lets
    it go (`kept(name, "")`)."""
    try:
        forget(name)
    except ForgetRefused as e:
        kept(name, str(e))
        say(f"LANE: the CI system refused to drop what the tests' start left under {name}. "
            f"{refused_words(name, str(e))}")
        return False
    except ProviderError as e:
        say(f"LANE: what the tests' start left under {name} could not be dropped: {e} (the next pass tries again)")
        return False
    kept(name, "")
    return True


def sweep(names_left: Callable[[], Iterable[str]], forget: Callable[[str], None], is_open: Callable[[int], bool],
          say: Say, kept: Callable[[str, str], None] = lambda name, refused: None) -> list[str]:
    """Forget what the CI port's starts left under the names of pull requests that are no longer open, however they
    ended (landed, put out, closed by hand, merged outside the lane, a run stopped before it got there): the net under
    every other drop, so nothing a start left outlives what it was started for. The names forgotten; a name already
    forgotten is no error, and one whose pull request is open is kept. What cannot be read or dropped is said, and
    only what was dropped is said dropped (`forget_one`, `kept` its record of a refusal for good)."""
    try:
        gone = ended_names(names_left(), is_open)
    except (ProviderError, ForgeError) as e:
        say(f"LANE: what the tests' starts left could not be read: {e} (the next pass looks again)")
        return []
    out = [name for name in gone if forget_one(name, forget, say, kept)]
    if out:
        say("LANE: dropped what the tests' starts left under " + ", ".join(out) + ": their pull requests ended")
    return out


def untested(base: BaseCi, policy: Policy, configured: Callable[[], bool]) -> str:
    """The base's newest commit when it has no checks and is the lane's to test; "" when it has checks, or when the
    step's rule reads it as needing no start (`untested_reading`), which is no work for the lane."""
    return base.untested if base.untested and untested_reading(base, policy, configured) is None else ""


def untested_reading(base: BaseCi, policy: Policy, configured: Callable[[], bool]) -> Reading | None:
    """How the "Run the full tests" step reads the base's newest commit with no checks (`base.untested`), by the one
    rule (checks.without_checks), its reason with it: None when CI runs here, so its tests are to be started. Whether
    CI runs here is asked only of a commit that is not docs-only."""
    files = base.untested_files
    return without_checks(base.untested, policy, files, not policy.is_docs_only(files) and configured())


def live_at(root: Path, rev: config_mod.Revision) -> list[str]:
    """What keeps the pair `rev` of the repo at `root` from being live (sdlc.live_problems), each in words, its files
    named from the repo's root (never the folder the pair was read in, so two pairs' problems compare); a pair that
    cannot be read at all says why."""
    from .. import flow, sdlc

    try:
        with flow.at_ref(root, rev) as project:
            return [p.replace(f"{project.cfg.root}/", "") for p in sdlc.live_problems(project)]
    except (flow.FlowError, sdlc.SdlcError, config_mod.ConfigError) as e:
        return [str(e)]


def unknown_labelled(project: str, forge: Forge) -> list[int]:
    """The open pull requests labelled for the lane that it does not hold: labelled by hand, or put out and labelled
    again."""
    labelled = tuple(forge.labelled(LABEL))
    known = {e.pr: e.state for e in queue.entries(project, prs=labelled)} if labelled else {}
    return [n for n in labelled if known.get(n) not in (*queue.WAITING, queue.LANDED)]


def carried(project: str, found: list[rollouts_mod.Rollout], contains: rollouts_mod.Contains,
            ) -> list[tuple[queue.Entry, rollouts_mod.Rollout | None, str, str]]:
    """What the rollout record says of each landed change whose rollout the lane has not recorded final: (the change,
    the rollout carrying it or None, its state, the rollout's key). The one reading the lane records (`follow`) and
    looks for work by (`pending`)."""
    out = []
    for entry in queue.entries(project, (queue.LANDED,), rollout_not_in=tuple(rollouts_mod.FINAL)):
        carrier = rollouts_mod.carrying(found, entry.landed, contains)
        out.append((entry, carrier, rollouts_mod.state(carrier), (carrier.id or carrier.version) if carrier else ""))
    return out


def pending(project: str, base: str, forge: Forge, policy: Policy, configured: Callable[[], bool],
            rollouts: rollouts_mod.Read | None = None, contains: rollouts_mod.Contains | None = None,
            names_left: Callable[[], Iterable[str]] | None = None) -> str:
    """What the lane has to do, in words; "" when it has nothing: no change waits, no landed change's rollout ended
    without the lane recording it, it holds nothing, the base's checks are not red, its newest commit is not one the
    lane is to test (`untested`, with `policy` and `configured`), no pull request is labelled for it by hand, and the CI
    port's starts left nothing under a pull request that is no longer open (`names_left`, which the pass sweeps), but
    what the CI system refused for good to drop (`ci_control.refused_drops`, shown by `factory pr queued`). Read from
    the lane's record, the rollout record (`rollouts`, with `contains` to tell which rollout carries a change) and the forge, with no checkout: a landing that has nothing to do starts no run. A rollout not
    begun or still going is no work: only its own event (`rollout.succeeded`, `rollout.failed`) can end it, and that
    starts the landing. A red base is work: the lane's run records the hold, which shows where a person looks."""
    if waiting := queue.waiting(project):
        return "waiting: " + ", ".join(f"#{e.pr}" for e in waiting)
    if words := owed(project):
        return "a run waits for the lane's word on " + ", ".join(f"#{w['data']['pr']}" for w in words)
    if landed := queue.entries(project, (queue.LANDED,), rollout_not_in=tuple(rollouts_mod.FINAL)):
        if rollouts is None or contains is None:  # no record to read it from: the lane's run reads it
            return "the rollout of " + ", ".join(f"#{e.pr}" for e in landed) + " is not recorded yet"
        try:
            ended = [e for e, _, seen, _ in carried(project, rollouts(), contains) if seen in rollouts_mod.FINAL]
        except Exception as e:  # noqa: BLE001 — the deploy record is the world's: the lane's run reads it and says
            return f"the rollouts could not be read ({str(e)[:200]}): the lane's run reads them"
        if ended:
            return "the rollout of " + ", ".join(f"#{e.pr}" for e in ended) + " ended, and the lane has not recorded it"
    if held := queue.held(project)[0]:
        return f"it holds ({held}): the next look may lift it"
    base_ci = forge.base_ci(base)
    if base_ci.red:
        return f"{base}'s checks are red ({base_ci.url}): the lane records the hold"
    if tip := untested(base_ci, policy, configured):
        return f"{base}'s newest commit {short(tip)} has no tests: the lane starts them"
    if labelled := unknown_labelled(project, forge):
        return "labelled by hand: " + ", ".join(f"#{n}" for n in labelled)
    if names_left is not None:
        refused = ci_control.refused_drops(project)  # refused for good: kept, and no work until a pass drops it
        try:
            gone = [n for n in ended_names(names_left(), lambda n: forge.pull_request(n).state == "OPEN")
                    if n not in refused]
        except ProviderError as e:  # the CI system's: the lane's run reads it and says
            return f"what the tests' starts left could not be read ({str(e)[:200]}): the lane's run reads it"
        if gone:
            return "the tests' starts left something under ended pull requests: " + ", ".join(gone)
    return ""


def failure_cause(entry: queue.Entry) -> str:
    """The failed jobs' log as the step's cause, with the commits of this round (its candidate, the base it was built
    on, the pull request's head) named by role: the same tests failing again on a newer base and a new fix read as the
    same failure. `flow.normal` masks times, numbers and paths, not a commit's sha."""
    roles = (("<candidate>", entry.candidate), ("<base>", entry.base), ("<head>", entry.head))
    return SHA_WORD.sub(lambda m: next((role for role, sha in roles if sha and sha.startswith(m.group(0))),
                                       m.group(0)), entry.log)


def landing(project: str, number: int, say: Say,
            outcome: Callable[[str, str, dict[str, str], str], None] = lambda word, summary, facts, cause: None,
            ) -> int | None:
    """One read of the lane's record for the pull request: the delivery run's "wait for the landing". The landing flow
    writes the record; this only reads it. 0 landed and its rollout healthy (or the project ships nothing); 1 put out
    (`outcome(word, why, facts, cause)`: conflict, checks or rules, the failed jobs' log said last, so the step it goes
    back to reads it; `facts`, the base a conflict failed against, which the step's cause names; `cause`, for failed
    tests, the log with the round's commits named by role (`failure_cause`), so the same tests failing again read as
    the same failure), its rollout failed (`rollout`), closed outside the lane, or not in the lane; None while it is not
    settled: the step waits for the lane's word on it (TOLD), which the landing flow sends once it is."""
    entry = queue.get(project, number)
    if entry is None:
        say(f"NOT QUEUED #{number}: the lane has no record of it (factory pr queue {number})")
        return 1
    held = queue.held(project)[0]
    words = f"{entry.state}: {entry.reason}" + (f" (the lane holds: {held})" if held and entry.state in
                                                 queue.WAITING else "")
    if entry.state == queue.LANDED:
        words = f"landed as {short(entry.landed)}; its rollout: {entry.rollout_state or rollouts_mod.WAITING}"
    say(f"LANDING #{number}: {words}")
    if entry.state == queue.OUT:
        # the base it failed against tells two conflicts apart; for failed tests the log is the cause, so the same
        # tests failing again on a newer base read as the same failure (flow's one try per cause)
        facts = {"against": entry.base} if entry.base and entry.outcome != CHECKS else {}
        outcome(entry.outcome, entry.reason, facts, failure_cause(entry) if entry.outcome == CHECKS else "")
        if entry.log:
            say("The failed jobs' log:")
            say(entry.log)
        return 1
    if entry.state == queue.GONE:
        return 1
    if entry.state == queue.LANDED and entry.rollout_state in rollouts_mod.FINAL:
        if entry.rollout_state == rollouts_mod.FAILED:
            outcome("rollout", f"the rollout that carries it failed ({entry.rollout}): revert it, or fix forward",
                    {"landed": entry.landed}, "")
            return 1
        return 0
    return None


def settled(entry: queue.Entry) -> dict[str, Any] | None:
    """The lane's word on a change it is done with, as an event: LANDED_EVENT once it landed and its rollout is final
    (or nothing ships), OUT_EVENT once it was put out or closed outside the lane; None while it is not settled."""
    data = {"pr": str(entry.pr)}
    if entry.state == queue.LANDED and entry.rollout_state in rollouts_mod.FINAL:
        return {"event": LANDED_EVENT, "data": {**data, "landed": entry.landed, "rollout": entry.rollout_state}}
    if entry.state in (queue.OUT, queue.GONE):
        return {"event": OUT_EVENT, "data": {**data, "outcome": entry.outcome or entry.state}}
    return None


def owed(project: str) -> list[dict[str, Any]]:
    """The lane's word owed to the runs waiting on it: for each open run of the project waiting for a TOLD event on a
    pull request (runlog.waiting), that change's `settled` event once it is settled. Read from the lane's record and the
    run log, so a word lost on its way (an engine that was down, the lane run by hand) is sent by the next pass."""
    prs = {w.match["pr"] for r in runlog.open_runs() if r.project == project and (w := runlog.waiting(r)) is not None
           and set(w.events) & set(TOLD) and w.match.get("pr", "").isdigit()}
    out = []
    for pr in sorted(prs, key=int):
        entry = queue.get(project, int(pr))
        if entry is not None and (said := settled(entry)) is not None:
            out.append(said)
    return out
