"""The lane (sfactory/merge/lane.py): changes land on the default branch one after another, each on a candidate built by
plain git and tested on its own commit. Stand-in cases over a real git remote on disk and a stand-in forge."""

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import config, engine, flow, gh as gh_mod, runlog, sdlc  # noqa: E402
from sfactory.merge import cli as merge_cli  # noqa: E402
from sfactory.deploy.model import Rollout  # noqa: E402
from sfactory.merge import gitrepo, lane, queue, rollouts, unasked  # noqa: E402
from sfactory.merge.decide import Policy  # noqa: E402
from sfactory.merge.gitrepo import PlainGit  # noqa: E402
from sfactory.causes import TEMPFAIL  # noqa: E402
from sfactory.ci import control as ci_control  # noqa: E402
from sfactory.ci.model import Pipeline, State as RunState  # noqa: E402
from sfactory.ci.providers import ForgetRefused, ProviderError, StartRefused  # noqa: E402
from sfactory.merge.forge import ForgeError  # noqa: E402
from sfactory.merge.model import BaseCi, Check, PullRequest  # noqa: E402

GREEN = (Check("Tests", True, "success"), Check("CI OK", True, "success"))
RED = (Check("Tests", True, "failure"), Check("CI OK", True, "failure"))
RUNNING = (Check("Tests", False), Check("CI OK", False))
CANCELLED = (Check("Tests", True, "cancelled"), Check("CI OK", True, "failure"))
POLICY = Policy(gate_check="CI OK")


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


class Forge:
    """A forge over the repo on disk: pull requests by number, and each one's checks as a script per candidate (the
    next reading each time a commit is asked about, the last repeating); a commit no script names is green."""

    def __init__(self, repo, lane_repo):
        self.repo, self.lane_repo, self.prs, self.scripts, self.base_red = repo, lane_repo, {}, {}, False
        self.calls, self.comments, self.labels = [], {}, {}
        self.untested = ""  # the base's newest commit when it has no checks at all
        self.untested_files = ("src/x.py",)  # the files it changes
        self.changed = ("src/x.py",)  # the files every pull request changes

    def add(self, number, branch, **over):
        head = git(self.repo, "rev-parse", f"origin/{branch}")
        over.setdefault("title", f"change {number}")
        self.prs[number] = PullRequest(number=number, head=head, base="main", branch=branch, checks=GREEN, **over)
        self.labels[number] = set(over.get("labels", ()))

    def owner(self, sha):
        """The pull request a commit is the candidate of: its head, or the head it merged in."""
        parents = git(self.lane_repo, "log", "-1", "--format=%P", sha).split()
        return next((n for n, p in self.prs.items() if p.head in (sha, *parents[1:])), None)

    def pull_request(self, number):
        p = self.prs[number]
        return replace(p, labels=tuple(sorted(self.labels[number])))

    def files(self, number):
        return self.changed

    def base_ci(self, base):
        return BaseCi(self.base_red, "https://ci/main", self.untested, self.untested_files)

    def commit_checks(self, sha):
        script = self.scripts.get(self.owner(sha))
        if not script:
            return GREEN
        seen = script.pop(0) if len(script) > 1 else script[0]
        tries = sum(1 for c in self.calls if c[0] in ("rerun", "rerun-world") and c[1] == self.owner(sha))
        return tuple(replace(c, started=f"try {tries}") for c in seen)  # a re-run's runs start after the ones before

    def rerun_failed(self, head):
        self.calls.append(("rerun", self.owner(head)))
        return True

    def rerun_world_failures(self, head):
        self.calls.append(("rerun-world", self.owner(head)))
        return True

    def reran(self, head):
        took = {"rerun": "failure", "rerun-world": "cancelled"}  # how what it ran again had ended
        return frozenset(took[c[0]] for c in self.calls if c[0] in took and c[1] == self.owner(head))

    def labelled(self, label):
        return tuple(n for n, ls in sorted(self.labels.items()) if label in ls and self.prs[n].state == "OPEN")

    def set_label(self, number, label, on):
        (self.labels[number].add if on else self.labels[number].discard)(label)

    def comment(self, number, body):
        self.comments.setdefault(number, []).append(body)

    def delete_branch(self, branch):
        self.calls.append(("delete", branch))
        return "branch deleted"


class LaneCase(unittest.TestCase):
    """A remote on disk, a person's clone that makes branches, and the lane's own checkout."""

    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.origin, self.work, self.here = tmp / "origin.git", tmp / "work", tmp / "lane"
        git(tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        git(tmp, "clone", "-q", str(self.origin), str(self.work))
        (self.work / "a.txt").write_text("one\ntwo\nthree\n")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-qm", "start")
        git(self.work, "push", "-q", "origin", "HEAD:main")
        git(tmp, "clone", "-q", str(self.origin), str(self.here))
        git(self.here, "config", "user.name", "lane")
        git(self.here, "config", "user.email", "lane@t")
        self.forge = Forge(self.work, self.here)
        self.said = []
        self.project = f"local/p{id(self)}"  # a project id, as the lane is given one (the CI memory is kept by it)

    def branch(self, name, path, text, base="origin/main"):
        git(self.work, "fetch", "-q")
        git(self.work, "checkout", "-q", "-B", name, base)
        (self.work / path).write_text(text)
        git(self.work, "add", "-A")
        git(self.work, "commit", "-qm", name)
        git(self.work, "push", "-q", "-f", "origin", f"{name}:{name}")
        git(self.work, "fetch", "-q")

    def main(self):
        return git(self.here, "ls-remote", "origin", "refs/heads/main").split()[0]

    def lane(self, here=None, ships=None, **landing):
        return lane.Lane(self.project, "main", self.forge, PlainGit(here or self.here), POLICY, config.Landing(**landing),
                         lambda sha: "FAILED tests/test_x.py::test_y", self.said.append, ships)

    def landing(self, lane_=None, reads=20):
        """The landing step as a flow runs it: one pass, and one more each time CI's word on the candidate it waits
        for comes, up to `reads`. Its exit; None while it still waits."""
        lane_ = lane_ or self.lane()
        for _ in range(reads):
            code, on = lane_.run()
            if on is None:
                return code
        return None

    def queued(self, number, branch, path, text, **over):
        self.branch(branch, path, text)
        self.forge.add(number, branch, **over)
        self.assertEqual(self.lane().enter(number, "test"), 0)

    def entry(self, number):
        return queue.get(self.project, number)

    def landed_files(self):
        git(self.here, "fetch", "-q")
        return set(git(self.here, "ls-tree", "--name-only", "origin/main").split())

class LaneTests(LaneCase):
    def test_two_ready_at_once_land_one_after_the_other(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.queued(2, "two", "c.txt", "c\n")
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual([self.entry(n).state for n in (1, 2)], [queue.LANDED, queue.LANDED])
        self.assertEqual(self.landed_files(), {"a.txt", "b.txt", "c.txt"})
        self.assertEqual(self.main(), self.entry(2).landed)  # what was tested is what landed
        self.assertTrue(git(self.here, "merge-base", "--is-ancestor", self.entry(1).landed, self.entry(2).landed) == "")
        self.assertNotIn(lane.LABEL, self.forge.labels[1])

    def test_a_change_already_current_and_green_lands_on_its_own_head_without_a_second_run(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual(self.main(), self.forge.prs[1].head)
        self.assertEqual(git(self.here, "ls-remote", "origin", "refs/heads/lane/*"), "")  # no candidate branch was made

    def merged_by_hand(self, number):
        """A person merges the pull request outside the lane (a merge commit on main), as the forge then says."""
        git(self.work, "fetch", "-q")
        git(self.work, "checkout", "-q", "-B", "main", "origin/main")
        git(self.work, "merge", "-q", "--no-ff", "-m", f"Merge #{number}", f"origin/{self.forge.prs[number].branch}")
        git(self.work, "push", "-q", "origin", "main")
        merge = git(self.work, "rev-parse", "HEAD")
        self.forge.prs[number] = replace(self.forge.prs[number], state="MERGED", merge_commit=merge)
        return merge

    def test_a_change_merged_by_hand_while_it_waits_has_landed_and_one_closed_is_gone(self):
        # a merged pull request is the goal: never put out, never back to its build; landing() reads it as landed
        self.queued(1, "one", "b.txt", "b\n")
        self.queued(2, "two", "c.txt", "c\n")
        merge = self.merged_by_hand(1)
        self.forge.prs[2] = replace(self.forge.prs[2], state="CLOSED")
        self.assertEqual(self.landing(self.lane()), 0)
        one, two = self.entry(1), self.entry(2)
        self.assertEqual((one.state, one.landed, one.by), (queue.LANDED, merge, "test"))
        self.assertEqual(two.state, queue.GONE)
        self.assertEqual(lane.landing(self.project, 1, self.said.append), 0)
        self.assertEqual(lane.landing(self.project, 2, self.said.append), 1)

    def test_the_yes_for_a_change_already_merged_records_it_landed(self):
        # the run's queue step finds it merged by hand: the lane records it landed, and the run's wait reads that
        self.branch("one", "b.txt", "b\n")
        self.forge.add(1, "one")
        merge = self.merged_by_hand(1)
        self.assertEqual(self.lane().enter(1, "run-1"), 0)
        one = self.entry(1)
        self.assertEqual((one.state, one.landed, one.by), (queue.LANDED, merge, "run-1"))
        self.assertEqual(lane.landing(self.project, 1, self.said.append), 0)
        self.branch("two", "c.txt", "c\n")
        self.forge.add(2, "two", state="CLOSED")
        self.assertEqual(self.lane().enter(2, "run-2"), 1)  # closed without merging: nothing landed
        self.assertIsNone(self.entry(2))

    def test_a_conflict_is_put_out_and_the_lane_goes_on(self):
        self.queued(1, "one", "a.txt", "one\nTWO\nthree\n")
        self.queued(2, "two", "a.txt", "one\nZWEI\nthree\n")
        self.queued(3, "three", "c.txt", "c\n")
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual([self.entry(n).state for n in (1, 2, 3)], [queue.LANDED, queue.OUT, queue.LANDED])
        out = self.entry(2)
        self.assertEqual(out.outcome, "conflict")
        self.assertIn("a.txt", out.reason)
        self.assertEqual(out.base, self.entry(1).landed)  # the commit it conflicts with: its run's cause names it
        self.assertIn("Put out of the lane", self.forge.comments[2][0])
        self.assertNotIn(lane.LABEL, self.forge.labels[2])

    def test_red_checks_are_put_out_with_the_log_after_one_re_run_and_the_lane_goes_on(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.queued(2, "two", "c.txt", "c\n")
        self.forge.scripts[1] = [RED, RUNNING, RED]
        before = self.main()
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual((self.entry(1).state, self.entry(1).outcome, self.entry(2).state),
                         (queue.OUT, "checks", queue.LANDED))
        self.assertEqual(self.entry(1).base, before)  # the base its red candidate was built on
        self.assertEqual(self.forge.calls.count(("rerun", 1)), 1)
        self.assertIn("FAILED tests/test_x.py::test_y", self.entry(1).log)
        self.assertIn("FAILED tests/test_x.py::test_y", self.forge.comments[1][0])
        self.assertEqual(self.landed_files(), {"a.txt", "c.txt"})

    def test_the_put_out_comment_carries_the_log_as_kept_and_fits_what_the_forge_takes(self):
        self.queued(1, "one", "b.txt", "b\n")
        log = "".join(f"line {n}\n" for n in range(300))  # the excerpt the CI read made: told as it is
        self.lane().put_out(self.entry(1), "checks", "checks failed", log=log)
        self.assertIn("line 0\n", self.forge.comments[1][-1])
        self.assertIn("line 299", self.forge.comments[1][-1])
        self.queued(2, "two", "c.txt", "c\n")
        self.lane().put_out(self.entry(2), "checks", "checks failed", log="x" * 100 + "\n" + "y" * 70_000 + "\nthe end")
        said = self.forge.comments[2][-1]
        self.assertLessEqual(len(said), gh_mod.BODY_CHARS)
        self.assertIn("the end", said)
        self.assertIn("the lane's record has all of it", said)

    def test_a_flaky_check_passes_on_its_re_run_and_lands(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.forge.scripts[1] = [RED, RUNNING, GREEN]
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual(self.entry(1).state, queue.LANDED)
        self.assertEqual(self.forge.calls.count(("rerun", 1)), 1)

    def test_the_worlds_failure_is_run_again_without_using_the_changes_re_run(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.forge.scripts[1] = [CANCELLED, RUNNING, RED, GREEN]
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual(self.entry(1).state, queue.LANDED)
        self.assertEqual((self.forge.calls.count(("rerun-world", 1)), self.forge.calls.count(("rerun", 1))), (1, 1))

    def moved(self):
        """Main moves on by another change, so a change queued before it is behind, not in conflict."""
        self.branch("other", "c.txt", "c\n")
        git(self.work, "push", "-q", "origin", "other:main")

    def test_a_change_behind_main_that_git_merges_clean_lands(self):
        """The lane asks git whether a change merges, never the forge's stored flag (the model carries none)."""
        self.queued(1, "one", "b.txt", "b\n")
        self.moved()
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual(self.entry(1).state, queue.LANDED)
        self.assertEqual(self.landed_files(), {"a.txt", "b.txt", "c.txt"})
        self.assertNotEqual(self.entry(1).landed, self.forge.prs[1].head)  # a candidate of its own: main plus the change

    def test_a_branch_the_forge_cannot_update_is_a_conflict_because_git_says_so(self):
        """22 Dec: the forge's stored flag said mergeable while the branch could not be brought current. The lane asks
        git, so it is a conflict and goes back to its resolve step."""
        self.queued(1, "one", "a.txt", "one\nTWO\nthree\n")
        self.branch("other", "a.txt", "one\nDOS\nthree\n")
        git(self.work, "push", "-q", "origin", "other:main")
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual((self.entry(1).state, self.entry(1).outcome), (queue.OUT, "conflict"))

    def test_main_red_holds_the_lane_and_only_a_change_marked_first_passes(self):
        self.forge.base_red = True
        self.queued(1, "one", "b.txt", "b\n")
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual(self.entry(1).state, queue.QUEUED)
        self.assertIn("main's checks are red", queue.held(self.project)[0])
        self.branch("fix", "c.txt", "c\n")
        self.forge.add(2, "fix")
        self.assertEqual(self.lane().enter(2, "test", first=True), 0)
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual((self.entry(1).state, self.entry(2).state), (queue.QUEUED, queue.LANDED))
        self.forge.base_red = False
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual((self.entry(1).state, queue.held(self.project)[0]), (queue.LANDED, ""))

    def test_a_red_default_branch_holds_landing_and_is_shown_where_a_person_sees_it(self):
        """A red main is a fact the lane owns whether or not a change waits: its look says it has work, its run records
        the hold and why (the record the landing page and the lane's support case read), and a green main lifts it."""
        self.forge.base_red = True
        self.assertIn("main's checks are red", lane.pending(self.project, "main", self.forge, POLICY, lambda: True))
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertIn("main's checks are red (https://ci/main)", queue.held(self.project)[0])
        self.forge.base_red = False
        self.assertIn("holds", lane.pending(self.project, "main", self.forge, POLICY, lambda: True))  # the next look may lift it
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual((queue.held(self.project)[0], lane.pending(self.project, "main", self.forge, POLICY, lambda: True)), ("", ""))

    def test_main_moved_outside_the_lane_rebuilds_the_candidate(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.branch("outside", "c.txt", "c\n")
        moved = []

        def checks(sha):  # main moves by someone else's hand while the candidate's checks run
            if not moved:
                moved.append(sha)
                git(self.work, "push", "-q", "origin", "outside:main")
                return RUNNING
            return GREEN

        self.forge.commit_checks = checks
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual(self.entry(1).state, queue.LANDED)
        self.assertNotEqual(self.entry(1).landed, moved[0])  # built again on the moved main
        self.assertEqual(self.landed_files(), {"a.txt", "b.txt", "c.txt"})

    def test_a_restart_in_the_middle_of_a_landing_goes_on_with_the_same_candidate(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.moved()
        self.forge.scripts[1] = [RUNNING]
        on = self.lane().run()  # the step stops while it waits: the next pass is a new one, maybe elsewhere
        testing = self.entry(1)
        self.assertEqual(on, (0, {"commit": testing.candidate[:12]}))
        self.assertEqual(testing.state, queue.TESTING)
        self.forge.scripts[1] = [GREEN]
        elsewhere = self.here.parent / "elsewhere"  # a new run of the step: a new checkout, the same record
        git(self.here.parent, "clone", "-q", str(self.origin), str(elsewhere))
        self.forge.lane_repo = elsewhere
        self.assertEqual(self.landing(self.lane(elsewhere)), 0)
        self.assertEqual(self.entry(1).landed, testing.candidate)  # the candidate it had, not one built again

    def test_a_landing_made_just_before_the_lane_stopped_is_recorded_when_it_goes_on(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.moved()
        self.forge.scripts[1] = [RUNNING]
        self.lane().run()
        git(self.here, "push", "-q", "origin", f"{self.entry(1).candidate}:refs/heads/main")  # it moved main, then stopped
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual((self.entry(1).state, self.entry(1).landed), (queue.LANDED, self.main()))

    def test_a_push_since_the_yes_is_put_out_and_a_pull_request_labelled_by_hand_enters(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.forge.prs[1] = replace(self.forge.prs[1], head="f" * 40)
        self.branch("hand", "c.txt", "c\n")
        self.forge.add(2, "hand", labels=(lane.LABEL,))
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual((self.entry(1).state, self.entry(1).outcome), (queue.OUT, "rules"))
        self.assertEqual((self.entry(2).state, self.entry(2).by), (queue.LANDED, "label"))

    def test_the_merge_gate_still_owns_may_this_land(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.forge.labels[1].add("hold")  # a person held it again after the yes
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual(self.entry(1).state, queue.OUT)
        self.assertIn("ASK", self.entry(1).reason)

    def test_a_change_marked_first_and_a_revert_jump_the_line_and_one_put_out_keeps_its_place(self):
        for n, name in ((1, "one"), (2, "two")):
            self.branch(name, f"{name}.txt", "x\n")
            self.forge.add(n, name)
            self.lane().enter(n, "test")
        self.branch("rev", "r.txt", "x\n")
        self.forge.add(3, "rev", title='Revert "change 1"', body="Reverts owner/repo#1\n\nWhy.")
        self.lane().enter(3, "test")
        self.assertEqual([e.pr for e in queue.waiting(self.project)], [3, 1, 2])
        self.assertEqual(self.entry(3).revert_of, 1)
        queue.put(self.entry(1), state=queue.OUT)
        self.lane().enter(1, "test")
        self.assertEqual([e.pr for e in queue.waiting(self.project)], [3, 1, 2])

    def test_two_candidates_at_once_test_the_second_on_main_plus_the_first(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.queued(2, "two", "d.txt", "d\n")
        self.moved()
        seen = []
        real = self.forge.commit_checks
        self.forge.commit_checks = lambda sha: seen.append(sha) or real(sha)
        self.assertEqual(self.landing(self.lane(candidates=2)), 0)
        self.assertEqual([self.entry(n).state for n in (1, 2)], [queue.LANDED, queue.LANDED])
        second = self.entry(2).landed
        self.assertEqual(git(self.here, "log", "-1", "--format=%P", second).split()[0], self.entry(1).landed)


class RolloutTests(LaneCase):
    """The lane does not wait while a rollout soaks: it records which rollout carries each change, and holds when one
    failed."""

    def rollout(self, sha, outcome, minute):
        return Rollout(version=sha, started=f"2026-12-23T10:{minute:02d}:00+00:00", outcome=outcome, id=f"r{minute}")

    def test_the_lane_records_which_rollout_carries_a_change_and_how_it_went(self):
        seen = []
        self.queued(1, "one", "b.txt", "b\n")
        self.assertEqual(self.landing(self.lane(ships=lambda: seen)), 0)
        self.assertEqual((self.entry(1).state, self.entry(1).rollout_state), (queue.LANDED, rollouts.WAITING))
        seen[:] = [self.rollout(self.main(), "running", 1)]
        self.landing(self.lane(ships=lambda: seen))
        self.assertEqual((self.entry(1).rollout, self.entry(1).rollout_state), ("r1", rollouts.RUNNING))
        seen[:] = [self.rollout(self.main(), "deployed", 1)]
        self.landing(self.lane(ships=lambda: seen))
        self.assertEqual(self.entry(1).rollout_state, rollouts.HEALTHY)

    def test_a_project_that_ships_nothing_is_done_once_it_lands(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.landing(self.lane())
        self.assertEqual(self.entry(1).rollout_state, rollouts.NONE)

    def test_a_failed_rollout_holds_the_lane_and_a_revert_or_a_fix_forward_passes_it(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.landing(self.lane())
        failed = [self.rollout(self.main(), "failed", 1)]
        self.queued(2, "two", "c.txt", "c\n")
        self.assertEqual(self.landing(self.lane(ships=lambda: failed)), 0)
        self.assertEqual(self.entry(2).state, queue.QUEUED)
        self.assertIn("the rollout of", queue.held(self.project)[0])
        self.branch("fix", "d.txt", "d\n")
        self.forge.add(3, "fix")
        self.lane().enter(3, "test", first=True)
        self.assertEqual(self.landing(self.lane(ships=lambda: failed)), 0)
        self.assertEqual((self.entry(2).state, self.entry(3).state), (queue.QUEUED, queue.LANDED))
        healed = [self.rollout(self.main(), "deployed", 2), *failed]
        self.assertEqual(self.landing(self.lane(ships=lambda: healed)), 0)
        self.assertEqual((self.entry(2).state, queue.held(self.project)[0]), (queue.LANDED, ""))

    def test_the_lane_has_work_only_while_a_change_waits_a_rollout_ended_unrecorded_it_holds_or_one_is_labelled(self):
        self.assertEqual(lane.pending(self.project, "main", self.forge, POLICY, lambda: True), "")
        self.queued(1, "one", "b.txt", "b\n")
        self.assertIn("#1", lane.pending(self.project, "main", self.forge, POLICY, lambda: True))
        seen = []
        self.landing(self.lane(ships=lambda: seen))
        contains = PlainGit(self.here).contains

        def work():
            return lane.pending(self.project, "main", self.forge, POLICY, lambda: True, lambda: seen, contains)
        self.assertEqual(work(), "")  # landed, no rollout yet: its own rollout's event starts the lane, nothing else
        seen[:] = [self.rollout(self.main(), "running", 1)]
        self.assertEqual(work(), "")  # still rolling out: the same
        seen[:] = [self.rollout(self.main(), "deployed", 1)]
        self.assertIn("the rollout of #1 ended", work())  # ended, and not recorded: the lane records it and tells
        self.landing(self.lane(ships=lambda: seen))
        self.assertEqual(work(), "")

        def unreadable():
            raise OSError("no record")
        self.queued(3, "three", "d.txt", "d\n")
        self.landing(self.lane(ships=lambda: []))
        self.assertIn("could not be read", lane.pending(self.project, "main", self.forge, POLICY, lambda: True, unreadable, contains))
        seen[:] = [self.rollout(self.main(), "deployed", 2)]
        self.landing(self.lane(ships=lambda: seen))
        queue.hold(self.project, "the rollout of r2 failed")
        self.assertIn("holds", lane.pending(self.project, "main", self.forge, POLICY, lambda: True))  # a hold the next look may lift
        queue.hold(self.project, "")
        self.branch("two", "c.txt", "c\n")
        self.forge.add(2, "two", labels=(lane.LABEL,))
        self.assertIn("#2", lane.pending(self.project, "main", self.forge, POLICY, lambda: True))  # labelled by hand: the lane adopts it
        self.forge.prs[2] = replace(self.forge.prs[2], state="CLOSED")
        self.assertEqual(lane.pending(self.project, "main", self.forge, POLICY, lambda: True), "")


class WaitForTheLanding(LaneCase):
    """`factory pr landed`: a delivery run's wait reads the lane's record once, and says where a change put out goes;
    not settled yet, the step waits for the lane's word on it, which a landing pass owes every run that waits."""

    def read(self, number):
        words, said, self.facts = [], [], []
        code = lane.landing(self.project, number, said.append,
                            lambda word, why, facts, cause: (words.append(word), self.facts.append(facts)))
        return code, words, said

    def waiting_run(self, number):
        """A delivery run whose `landed` step waits for the lane's word on #number."""
        run = runlog.start(self.project, str(self.work), "quick-change")
        runlog.begin(run.id, "landed")
        runlog.await_event(run.id, lane.TOLD, {"pr": str(number)}, f"#{number} waits for the lane")
        return run.id

    def test_one_read_says_not_yet_and_the_next_after_the_landing_says_landed(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.assertEqual(self.read(1)[0], None)  # queued: not settled, the step waits (no clock, no sleep)
        self.landing(self.lane())
        code, words, said = self.read(1)
        self.assertEqual((code, words), (0, []))
        self.assertTrue(said[-1].startswith("LANDING #1: landed as"), said)

    def test_put_out_it_says_the_word_its_flow_routes_and_the_log_last(self):
        self.queued(1, "one", "a.txt", "one\nTWO\nthree\n")
        self.queued(2, "two", "a.txt", "one\nZWEI\nthree\n")
        self.queued(3, "three", "c.txt", "c\n")
        self.forge.scripts[3] = [RED]
        self.landing(self.lane())
        self.assertEqual(self.read(2)[:2], (1, ["conflict"]))
        self.assertEqual(self.facts, [{"against": self.entry(1).landed}])  # the step's cause names the commit
        code, words, said = self.read(3)
        self.assertEqual((code, words), (1, ["checks"]))
        self.assertIn("FAILED tests/test_x.py::test_y", said[-1])  # the build it goes back to reads what broke

    def test_it_waits_for_the_rollout_and_a_failed_one_is_its_own_word(self):
        seen = []
        self.queued(1, "one", "b.txt", "b\n")
        self.landing(self.lane(ships=lambda: seen))
        self.assertEqual(self.read(1)[0], None)  # landed, its rollout not yet seen: still waiting
        seen[:] = [Rollout(version=self.main(), started="2026-12-23T10:01:00+00:00", outcome="failed", id="r1")]
        self.landing(self.lane(ships=lambda: seen))
        self.assertEqual(self.read(1)[:2], (1, ["rollout"]))

    def test_a_change_never_queued_is_said_and_fails(self):
        code, _, said = self.read(9)
        self.assertEqual(code, 1)
        self.assertIn("NOT QUEUED #9", said[0])

    def test_a_pass_owes_its_word_to_each_run_waiting_on_a_settled_change_until_it_ends(self):
        self.queued(1, "one", "b.txt", "b\n")
        self.queued(2, "two", "c.txt", "c\n")
        run = self.waiting_run(1)
        self.assertEqual(lane.owed(self.project), [])  # not settled: no word yet
        self.landing(self.lane())
        owed = lane.owed(self.project)
        self.assertEqual([(w["event"], w["data"]["pr"]) for w in owed], [(lane.LANDED_EVENT, "1")])  # #2: nobody waits
        self.assertIn("a run waits for the lane's word on #1", lane.pending(self.project, "main", self.forge, POLICY, lambda: True))
        runlog.end(run, "ok")  # the step read it and went on: nothing is owed any more
        self.assertEqual((lane.owed(self.project), lane.pending(self.project, "main", self.forge, POLICY, lambda: True)), ([], ""))

    def test_a_change_put_out_is_owed_as_out(self):
        self.queued(1, "one", "c.txt", "c\n")
        self.forge.scripts[1] = [RED]
        self.waiting_run(1)
        self.landing(self.lane())
        self.assertEqual([(w["event"], w["data"]) for w in lane.owed(self.project)],
                         [(lane.OUT_EVENT, {"pr": "1", "outcome": "checks"})])

    def test_by_hand_not_yet_exits_75_and_in_a_step_it_says_what_it_waits_for(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = Path(tmp) / "result.json"
            for env, code in (({}, TEMPFAIL), ({"FACTORY_RESULT": str(result)}, 0)):
                with self.subTest(env=env), contextlib.redirect_stdout(io.StringIO()), mock.patch.dict("os.environ", env):
                    if not env:  # by hand: a FACTORY_RESULT of the run this test runs inside is not this case's
                        os.environ.pop("FACTORY_RESULT", None)
                    self.assertEqual(merge_cli.waits("#1 waits for the lane's word on it", {"pr": "1"}), code)
            self.assertEqual(json.loads(result.read_text()), {"summary": "#1 waits for the lane's word on it",
                                                              "waits": {"pr": "1"}})


class TheYesAfterARepair(LaneCase):
    """`factory pr unasked`: the person's yes stands after a sync only when its resolution stayed within the lines the
    two sides conflicted on; a flow the project names lands without asking."""

    def sync(self, resolution):
        """The branch `one` (a yes at its head) gets main merged in with a conflict, resolved as `resolution` says."""
        self.branch("one", "a.txt", "one\nTWO\nthree\n")
        yes = git(self.work, "rev-parse", "HEAD")
        self.branch("other", "a.txt", "one\nZWEI\nthree\n")
        git(self.work, "push", "-q", "origin", "other:main")
        git(self.work, "checkout", "-q", "one")
        merged = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "merge", "-q", "origin/other"],
                                cwd=self.work, capture_output=True, text=True)
        self.assertIn("CONFLICT", merged.stdout + merged.stderr)  # a merge left open with its conflict
        for path, text in resolution.items():
            (self.work / path).write_text(text)
        git(self.work, "add", "-A")
        git(self.work, "commit", "-qm", "merge main")
        git(self.work, "push", "-q", "origin", "one:one")
        return yes, git(self.work, "rev-parse", "HEAD")

    def run_with_yes(self, basis):
        from sfactory import runlog
        run = runlog.start(self.project, str(self.work), "feature-delivery")
        runlog.begin(run.id, "approve-merge")
        runlog.end(run.id, "approved", person=True, basis=basis)
        runlog.finish(run.id, "ok")  # what is read is its record
        return run.id

    def decide(self, run_id, head, **landing):
        cfg = config.Config(root=self.here, landing=config.Landing(**landing))
        self.forge.prs[1] = PullRequest(number=1, head=head, base="main", branch="one", checks=GREEN, title="one")
        self.forge.labels[1] = set()
        return unasked.decide(cfg, POLICY, self.forge, PlainGit(self.here), 1, "approve-merge", run_id, head)

    def test_the_approval_it_is_about_is_the_one_its_step_skips_to(self):
        """No step named: the approval is the one the step's `exits.unasked` leads to in the run's flow, whatever
        it is called."""
        from sfactory import runlog
        cfg = config.Config(root=self.here)
        run = runlog.start(self.project, str(self.work), "feature-delivery")
        self.assertEqual(unasked.asked_at(cfg, run.id, "unasked"), "approve-merge")
        self.assertEqual(unasked.asked_at(cfg, run.id, "build"), "")  # a step that skips to no approval
        self.assertEqual(unasked.asked_at(cfg, "", "unasked"), "")  # by hand, no run: nothing to read

    def test_a_resolution_within_the_conflicting_lines_keeps_the_yes(self):
        yes, head = self.sync({"a.txt": "one\nTWO ZWEI\nthree\n"})
        self.assertIn("your yes for", self.decide(self.run_with_yes(yes), head))
        self.assertEqual(self.decide(self.run_with_yes(yes), head, ask_after_repair="always"), "")

    def test_a_resolution_beyond_them_asks_again(self):
        yes, head = self.sync({"a.txt": "one\nTWO ZWEI\nthree\nand more\n"})
        self.assertEqual(self.decide(self.run_with_yes(yes), head), "")

    def test_a_resolution_that_changes_a_file_git_merged_clean_asks_again(self):
        yes, head = self.sync({"a.txt": "one\nTWO\nthree\n", "elsewhere.txt": "new\n"})
        self.assertEqual(self.decide(self.run_with_yes(yes), head), "")

    def test_work_of_its_own_since_the_yes_asks_again(self):
        self.branch("one", "a.txt", "one\nTWO\nthree\n")
        yes = git(self.work, "rev-parse", "HEAD")
        self.branch("one", "b.txt", "b\n", base="one")
        self.assertEqual(self.decide(self.run_with_yes(yes), git(self.work, "rev-parse", "HEAD")), "")

    def test_a_flow_the_project_names_lands_without_asking_on_a_clean_review_and_no_protected_file(self):
        self.branch("one", "b.txt", "b\n")
        head = git(self.work, "rev-parse", "HEAD")
        from sfactory import runlog
        run_id = runlog.start(self.project, str(self.work), "quick-change").id
        runlog.finish(run_id, "ok")
        self.assertEqual(self.decide(run_id, head), "")  # none by default: every change asks
        self.assertIn("lands without asking", self.decide(run_id, head, unasked=["quick-change"]))
        cfg = config.Config(root=self.here, landing=config.Landing(unasked=["quick-change"]))
        for checks in ((), RUNNING):  # the shipped flow tests at landing: the head has no checks yet, or they still run
            with self.subTest(checks=checks):
                self.forge.prs[1] = replace(self.forge.prs[1], checks=checks)
                self.assertIn("lands without asking", unasked.unasked(cfg, POLICY, self.forge, 1, "quick-change"))
        self.assertIsNotNone(sdlc.shipped("quick-change"))  # a shipped flow, as the setting names it
        guarded = replace(POLICY, protected=(re.compile(r"b\.txt"),))
        self.forge.files = lambda number: ("b.txt",)
        self.assertEqual(unasked.unasked(cfg, guarded, self.forge, 1, "quick-change"), "")


class TheLiveConfig(LaneCase):
    """A candidate is read with the config branch's head as it lands: a code change that would break the live flows is
    put out naming what breaks, in any project; with no config branch nothing is read."""
    BLOCK = 'kind = "script"\nname = "Mine"\ndoes = "the project\'s own step"\nrun = ["true"]\n'
    FLOW = json.dumps({"name": "Mine", "triggers": [{"manual": True}],
                       "steps": [{"id": "mine", "block": "repo:mine"}]})

    def setUp(self):
        super().setUp()
        (self.work / ".factory.toml").write_text("[verify]\ncommands = ['true']\n")
        (self.work / ".factory" / "blocks").mkdir(parents=True)
        (self.work / ".factory" / "blocks" / "mine.toml").write_text(self.BLOCK)
        git(self.work, "add", "-A")
        git(self.work, "commit", "-qm", "the project's block")
        git(self.work, "push", "-q", "origin", "HEAD:main")
        git(self.work, "checkout", "-q", "--orphan", "config")
        git(self.work, "rm", "-rq", "--cached", ".")
        for rel in list(self.work.iterdir()):
            if rel.name != ".git":
                subprocess.run(["rm", "-rf", str(rel)], check=True)
        (self.work / ".factory" / "processes").mkdir(parents=True)
        (self.work / ".factory" / "processes" / "mine.json").write_text(self.FLOW)
        (self.work / ".factory" / "settings.toml").write_text("")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-qm", "the move")
        git(self.work, "push", "-q", "origin", "HEAD:factory/config")

    def lane(self, here=None, ships=None, **landing):
        made = super().lane(here, ships, **landing)
        made.live = lambda rev: lane.live_at(self.here, rev)
        return made

    def queued_removal(self, number, branch, rel):
        git(self.work, "fetch", "-q")
        git(self.work, "checkout", "-q", "-f", "-B", branch, "origin/main")
        git(self.work, "rm", "-q", rel)
        git(self.work, "commit", "-qm", branch)
        git(self.work, "push", "-q", "-f", "origin", f"{branch}:{branch}")
        self.forge.add(number, branch)
        self.assertEqual(self.lane().enter(number, "test"), 0)

    def test_a_candidate_removing_a_block_the_live_flow_uses_does_not_land_naming_both(self):
        before = self.main()
        self.queued_removal(1, "drop-block", ".factory/blocks/mine.toml")
        self.landing(self.lane())
        entry = self.entry(1)
        self.assertEqual((entry.state, entry.outcome), (queue.OUT, "rules"))
        self.assertIn("would break the live config on factory/config", entry.reason)
        self.assertIn("repo:mine", entry.reason)
        self.assertIn("mine", entry.reason.replace("repo:mine", ""))
        self.assertEqual(self.main(), before)  # nothing landed

    def test_a_candidate_the_live_config_reads_lands(self):
        git(self.work, "checkout", "-q", "-f", "-B", "main", "origin/main")
        self.queued(1, "other", "b.txt", "b\n")
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual(self.entry(1).state, queue.LANDED)

    def test_a_config_already_broken_on_the_base_puts_out_no_candidate_that_did_not_cause_it(self):
        broken = json.dumps({"name": "Gone", "triggers": [{"manual": True}],
                             "steps": [{"id": "gone", "block": "repo:gone"}]})
        (self.work / ".factory" / "processes" / "gone.json").write_text(broken)  # on the config checkout still
        git(self.work, "add", "-A")
        git(self.work, "commit", "-qm", "a flow whose block the default branch never had")
        git(self.work, "push", "-q", "origin", "HEAD:factory/config")
        git(self.work, "checkout", "-q", "-f", "-B", "main", "origin/main")
        self.queued(1, "other", "b.txt", "b\n")
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual(self.entry(1).state, queue.LANDED, self.entry(1).reason)

    def test_with_no_config_branch_nothing_is_read(self):
        git(self.work, "push", "-q", "origin", ":factory/config")
        self.queued_removal(1, "drop-block", ".factory/blocks/mine.toml")
        self.assertEqual(self.landing(self.lane()), 0)
        self.assertEqual(self.entry(1).state, queue.LANDED)


class RecordingGit(PlainGit):
    """Plain git that records each push and delete it is asked for; a push to a lane branch answers `refuse` when set
    (the forge's words), else goes through."""

    def __init__(self, root, refuse=""):
        super().__init__(root)
        self.pushes, self.deletes, self.refuse = [], [], refuse

    def push(self, sha, branch, force=False):
        self.pushes.append((sha, branch, force))
        if self.refuse and branch.startswith(lane.BRANCH):
            return self.refuse
        return super().push(sha, branch, force)

    def delete(self, branch):
        self.deletes.append(branch)
        return super().delete(branch)


class Starts:
    """The CI port's start as the lane calls it: each (commit, name) recorded; `fail` the CI system out of reach,
    `refuse` the names it refuses for good, `only` the names `fail` is about (none: every one); a commit started once
    has a run, so it is not started again (False). A start pushes the commit to lane/<name> through `git`, as GitHub
    Actions' does, which publishes it."""

    def __init__(self, git=None):
        self.calls, self.refuse, self.fail, self.only, self.ran, self.git = [], set(), "", set(), set(), git

    def __call__(self, commit, name):
        self.calls.append((commit, name))
        if self.fail and (not self.only or name in self.only):
            raise ProviderError(f"{self.fail} ({commit[:12]})")
        if name in self.refuse:
            raise StartRefused(f"lane/{name} is protected")
        if commit in self.ran:
            return False
        if self.git is not None and (pushed := self.git.push(commit, f"{lane.BRANCH}{name}", force=True)):
            raise (StartRefused if gitrepo.refused(pushed) else ProviderError)(pushed)
        self.ran.add(commit)
        return True


class StartingCase(LaneCase):
    def setUp(self):
        super().setUp()
        self.git, self.moves = RecordingGit(self.here), 0
        self.starts = Starts(self.git)

    def starting(self, policy=POLICY, configured=True, log=None, git=None, ended=None):
        self.forgot = getattr(self, "forgot", [])
        return lane.Lane(self.project, "main", self.forge, git or self.git, policy, config.Landing(),
                         log or (lambda sha: "FAILED tests/test_x.py::test_y"), self.said.append,
                         start=self.starts, configured=lambda: configured, forget=self.forgot.append, ended=ended)

    def move(self):
        """Main moves on by another change: a change queued before it gets a candidate of its own."""
        self.moves += 1
        self.branch(f"move{self.moves}", f"m{self.moves}.txt", "m\n")
        git(self.work, "push", "-q", "origin", f"move{self.moves}:main")


class LaneStartsTests(StartingCase):
    """The lane starts the full tests through the CI port (`Lane.start`): on a candidate it built and published, on a
    head already current, on the default branch's newest commit with none; a refusal holds and is tried again."""

    def test_a_built_candidate_is_published_and_started(self):
        self.queued(7, "seven", "b.txt", "b\n")
        self.move()
        self.forge.scripts[7] = [RUNNING]
        code, on = self.starting().run()
        entry = self.entry(7)
        self.assertEqual((code, on, entry.state), (0, {"commit": entry.candidate[:12]}, queue.TESTING))
        self.assertNotEqual(entry.candidate, entry.head)
        self.assertEqual(self.git.pushes, [(entry.candidate, "lane/7", True)])  # the one publishing push
        self.assertEqual(self.starts.calls, [(entry.candidate, "7")])

    def test_a_head_current_with_main_is_started_and_lands_on_its_result(self):
        self.queued(1, "one", "b.txt", "b\n")
        head = self.forge.prs[1].head
        self.starts.ran.add(head)  # tested once already, on its pull request: nothing new is started
        self.assertEqual(self.landing(self.starting()), 0)
        self.assertEqual(self.starts.calls, [(head, "1")])
        self.assertEqual((self.entry(1).state, self.main()), (queue.LANDED, head))
        self.assertEqual(self.git.pushes, [(head, "main", False)])  # the landing alone: nothing published

    def test_an_untested_newest_commit_on_main_is_started_and_does_not_hold(self):
        tip = self.main()
        self.assertEqual(self.starting().run(), (0, None))
        self.assertEqual((self.starts.calls, self.forgot), ([], ["main"]))  # tested: what its start left is dropped
        self.forge.untested = tip
        self.assertIn(f"{tip[:7]} has no tests", lane.pending(self.project, "main", self.forge, POLICY, lambda: True))
        self.assertEqual(self.starting().run(), (0, None))
        self.assertEqual((self.starts.calls, queue.held(self.project)[0]), ([(tip, "main")], ""))
        self.starts.fail, self.starts.only = "the CI system could not be reached", {"main"}
        self.queued(1, "one", "b.txt", "b\n")
        self.assertEqual(self.landing(self.starting()), 0)  # said, and the queue goes on
        self.assertTrue(any("could not be started" in s and tip[:7] in s for s in self.said), self.said)
        self.assertEqual(self.entry(1).state, queue.LANDED)

    def test_an_untested_newest_commit_that_needs_no_tests_is_no_work(self):
        """A docs-only commit, or one in a project where CI does not run, reads as the step reads a commit with none:
        the lane neither starts it nor reports it as work, so a project with no CI is idle."""
        tip = self.main()
        self.forge.untested = tip
        docs = replace(POLICY, docs_only=(re.compile(r"docs/.*"),))
        for why, policy, files, configured in (("docs-only", docs, ("docs/a.md",), True),
                                               ("no CI here", Policy(), ("src/x.py",), False)):
            with self.subTest(why):
                self.forge.untested_files = files
                self.starts.calls.clear()
                self.assertEqual(lane.pending(self.project, "main", self.forge, policy, lambda: configured), "")
                self.assertEqual(self.starting(policy, configured).run(), (0, None))
                self.assertEqual(self.starts.calls, [])
                self.assertEqual(self.git.pushes, [])  # no stray branch pushed for it

    def test_start_failures(self):
        self.queued(7, "seven", "b.txt", "b\n")
        self.move()
        self.starts.fail = "the CI system could not be reached"
        self.assertEqual(self.starting().run(), (TEMPFAIL, None))
        self.assertIn("could not be reached", self.said[-1])
        self.starts.fail, self.starts.refuse = "", {"7"}
        self.assertEqual(self.starting().run(), (0, None))  # a hold, never a failure of the step
        entry = self.entry(7)
        self.assertEqual((entry.outcome, bool(entry.candidate)), (lane.REFUSED, True))
        self.assertIn("because the CI system refused", queue.held(self.project)[0])
        self.assertEqual(self.starting().run(), (0, None))  # still refused: the hold stands
        self.assertIn("#7", queue.held(self.project)[0])
        self.starts.refuse = set()
        self.starts.calls.clear()
        self.forge.scripts[7] = [RUNNING]
        code, on = self.starting().run()
        entry = self.entry(7)
        self.assertEqual((code, entry.outcome, entry.state, queue.held(self.project)[0]),
                         (0, "", queue.TESTING, ""))
        self.assertEqual(self.starts.calls[0], (entry.candidate, "7"))

    def test_a_pass_that_lands_one_and_is_refused_on_the_next_still_sends_the_first_ones_word(self):
        self.queued(5, "five", "b.txt", "b\n")
        self.queued(6, "six", "c.txt", "c\n")
        WaitForTheLanding.waiting_run(self, 5)
        self.starts.refuse = {"6"}
        self.assertEqual(self.starting().run(), (0, None))
        self.assertEqual((self.entry(5).state, self.entry(6).outcome), (queue.LANDED, lane.REFUSED))
        self.assertEqual([(w["event"], w["data"]["pr"]) for w in lane.owed(self.project)], [(lane.LANDED_EVENT, "5")])

    def test_a_publishing_push_the_forge_refuses_for_good_is_a_hold(self):
        self.queued(7, "seven", "b.txt", "b\n")
        self.move()
        refusing = RecordingGit(self.here, "! [remote rejected] lane/7 -> lane/7 (protected branch hook declined)")
        no_ci = lane.Lane(self.project, "main", self.forge, refusing, POLICY, config.Landing(),
                          lambda sha: "", self.said.append)  # no CI port: the lane publishes the candidate itself
        self.assertEqual(no_ci.run(), (0, None))
        self.assertEqual(self.entry(7).outcome, lane.REFUSED)
        self.assertEqual(refusing.pushes[0][1], "lane/7")

    def test_with_a_ci_port_its_start_is_the_one_push_of_a_candidate_built_again(self):
        """The base moves under a candidate in its tests: the candidate built again reaches lane/<n> only through the
        port's start, which carries the change; the lane's own push over the older candidate would carry what the base
        moved by."""
        self.queued(7, "seven", "b.txt", "b\n")
        self.move()
        self.forge.scripts[7] = [RUNNING, RUNNING]
        self.starting().run()
        first = self.entry(7).candidate
        self.move()
        self.starting().run()
        second = self.entry(7).candidate
        self.assertNotEqual(first, second)
        self.assertEqual(self.starts.calls, [(first, "7"), (second, "7")])
        self.assertEqual(self.git.pushes, [(first, "lane/7", True), (second, "lane/7", True)])  # each the start's

    def test_a_testing_candidate_with_no_checks_is_started_and_waits(self):
        self.queued(7, "seven", "b.txt", "b\n")
        self.move()
        self.forge.commit_checks = lambda sha: ()
        self.starting().run()
        self.starts.calls.clear()
        code, on = self.starting().run()
        entry = self.entry(7)
        self.assertEqual((code, on, entry.state), (0, {"commit": entry.candidate[:12]}, queue.TESTING))
        self.assertEqual(self.starts.calls, [(entry.candidate, "7")])

    def test_a_candidate_whose_tests_ended_with_no_check_is_put_out_and_the_one_behind_it_goes_on(self):
        """The CI system could not run the candidate's tests (it could not read the commit's own CI files): no check
        ever shows, and the lane would wait for ever, holding every change behind it. Once every run of them on the
        candidate has ended, it is red: out for its checks (its run goes back to the build), and the lane goes on."""
        self.queued(7, "seven", "b.txt", "b\n")
        self.queued(8, "eight", "c.txt", "c\n")
        self.move()
        real = self.forge.commit_checks
        self.forge.commit_checks = lambda sha: () if sha == self.entry(7).candidate else real(sha)
        ended = []  # nothing has ended yet: the lane waits, as it always has
        self.starting(ended=lambda sha: tuple(ended)).run()
        self.assertEqual(self.entry(7).state, queue.TESTING)
        ended.append(Pipeline("9", "ci.yml", RunState.FAILED, "lane/7", self.entry(7).candidate, "push", "t", None, None,
                              url="https://ci/9"))
        over = lambda sha: tuple(ended) if sha == self.entry(7).candidate else ()  # noqa: E731
        self.starting(ended=over).run()  # red: run again once before it counts, as failed checks are
        self.assertIn("running them again, once", self.entry(7).reason)
        self.starting(ended=over).run()
        seven = self.entry(7)
        self.assertEqual((seven.state, seven.outcome), (queue.OUT, lane.CHECKS))
        self.assertIn("ended with no check: ci.yml failed (https://ci/9)", seven.reason)
        self.assertTrue(seven.candidate)  # the commit the landing judged, kept for its run
        self.assertNotEqual(self.entry(8).state, queue.QUEUED)  # the one behind it is taken up

    def no_checks(self, policy, files, configured):
        """A change whose candidate has no checks at all, landed with `policy` where CI does (not) run: its entry, and
        the starts it made. Each case on its own lane and queue (setUp)."""
        self.forge.commit_checks = lambda sha: ()
        self.forge.changed = files
        self.queued(1, "c1", "f1.txt", "x\n")
        self.move()
        self.landing(self.starting(policy, configured), reads=3)
        return self.entry(1)

    def test_a_docs_only_commit_with_no_checks_lands(self):
        entry = self.no_checks(replace(POLICY, docs_only=(re.compile(r"docs/.*"),)), ("docs/a.md",), True)
        self.assertEqual(entry.state, queue.LANDED, entry.reason)

    def test_a_commit_with_no_checks_where_no_ci_runs_lands(self):
        entry = self.no_checks(Policy(), ("src/x.py",), False)
        self.assertEqual(entry.state, queue.LANDED, entry.reason)

    def test_a_gate_with_no_ci_to_make_it_holds_never_lands_never_put_out(self):
        entry = self.no_checks(POLICY, ("src/x.py",), False)
        self.assertEqual(entry.state, queue.TESTING, entry.reason)
        self.assertIn("can never pass", entry.reason)

    def test_a_commit_with_no_checks_where_ci_runs_is_started_and_waits(self):
        entry = self.no_checks(POLICY, ("src/x.py",), True)
        self.assertEqual(entry.state, queue.TESTING, entry.reason)
        self.assertIn((entry.candidate, "1"), self.starts.calls)

    def test_a_change_that_lands_leaves_or_closes_has_what_its_starts_left_dropped(self):
        """The lane deletes its own published candidate, and asks the CI port to drop what a start left under the
        change's names (the landing's and a test step's): it names no CI system's branches."""
        self.queued(1, "one", "b.txt", "b\n")
        self.assertEqual(self.landing(self.starting()), 0)
        self.assertEqual(self.entry(1).state, queue.LANDED)
        self.assertEqual(self.git.deletes, ["lane/1"])
        self.assertIn(["1", "pr-1"], [self.forgot[i:i + 2] for i in range(len(self.forgot))])
        self.forgot.clear()
        self.queued(2, "two", "c.txt", "c\n")
        self.forge.scripts[2] = [RED]
        self.landing(self.starting())
        self.assertEqual(self.entry(2).state, queue.OUT)
        self.assertIn(["2", "pr-2"], [self.forgot[i:i + 2] for i in range(len(self.forgot))])  # put out
        self.forgot.clear()
        self.queued(3, "three", "d.txt", "d\n")
        self.forge.prs[3] = replace(self.forge.prs[3], state="CLOSED")
        self.landing(self.starting())
        self.assertEqual(self.entry(3).state, queue.GONE)
        self.assertIn(["3", "pr-3"], [self.forgot[i:i + 2] for i in range(len(self.forgot))])  # closed outside it

    def test_a_name_left_by_a_pull_request_that_ended_outside_the_lane_is_dropped_by_the_next_pass(self):
        """A run stopped at its test step (`pr-8` left), whose pull request is then closed by hand without entering
        the lane: the landing's look counts it as work, so its hourly net runs, and the pass forgets it; the names of an
        open pull request and the default branch's are kept."""
        self.branch("eight", "e.txt", "e\n")
        self.forge.add(8, "eight")
        self.branch("nine", "n.txt", "n\n")
        self.forge.add(9, "nine")
        left = {"pr-8", "pr-9"}

        def names_left():
            return tuple(sorted(left))

        def forget(name):
            self.forgot.append(name)
            left.discard(name)
        self.assertEqual(lane.pending(self.project, "main", self.forge, POLICY, lambda: True, names_left=names_left),
                         "")  # both open: nothing to do
        self.forge.prs[8] = replace(self.forge.prs[8], state="CLOSED")
        self.assertIn("pr-8", lane.pending(self.project, "main", self.forge, POLICY, lambda: True,
                                           names_left=names_left))
        lane_ = self.starting()
        lane_.names_left, lane_.forget = names_left, forget
        self.assertEqual(lane_.run(), (0, None))
        self.assertEqual(left, {"pr-9"})
        self.assertEqual(lane.pending(self.project, "main", self.forge, POLICY, lambda: True, names_left=names_left),
                         "")

    def test_a_drop_that_fails_is_said_and_the_lane_goes_on(self):
        self.queued(1, "one", "b.txt", "b\n")

        def unreachable(name):
            raise ProviderError("the CI system could not be reached")
        lane_ = self.starting()
        lane_.forget = unreachable
        self.assertEqual(self.landing(lane_), 0)
        self.assertEqual(self.entry(1).state, queue.LANDED)
        self.assertTrue(any("could not be dropped" in s for s in self.said), self.said)

    def test_what_the_net_cannot_read_is_said_and_the_lane_lands_as_before(self):
        """The net (`sweep`) never stops a pass: the CI system's list out of reach, or the forge unable to say whether a
        pull request is open, is said, and the queue lands as it would have."""
        for broken in ("ci", "forge"):
            with self.subTest(broken):
                n = 11 if broken == "ci" else 12
                self.queued(n, f"b{n}", f"b{n}.txt", "b\n")
                self.said.clear()

                def names_left():
                    if broken == "ci":
                        raise ProviderError("the CI system could not be reached")
                    return ("pr-40",)

                def is_open(number):
                    raise ForgeError("the forge could not be reached")
                lane_ = self.starting()
                lane_.names_left = names_left
                lane_.is_open = is_open
                self.assertEqual(self.landing(lane_), 0)
                self.assertEqual(self.entry(n).state, queue.LANDED)
                self.assertTrue(any("starts left could not be read" in s for s in self.said), self.said)

    def test_a_drop_that_fails_for_one_name_still_drops_the_others(self):
        self.branch("b41", "b41.txt", "b\n")
        self.forge.add(41, "b41")
        self.forge.prs[41] = replace(self.forge.prs[41], state="CLOSED")
        left = {"41", "pr-41"}

        def forget(name):
            if name == "41":
                raise ProviderError("the CI system could not be reached")
            left.discard(name)
        self.said.clear()
        lane_ = self.starting()
        lane_.names_left, lane_.forget = lambda: tuple(sorted(left)), forget
        self.assertEqual(lane_.run(), (0, None))
        self.assertEqual(left, {"41"})
        self.assertTrue(any("under 41 could not be dropped" in s for s in self.said), self.said)
        self.assertIn("LANE: dropped what the tests' starts left under pr-41: their pull requests ended", self.said)

    def test_a_drop_refused_for_good_is_kept_shown_and_no_work_until_a_pass_drops_it(self):
        """A drop the CI system refuses for good (a protected ref) is never said dropped, is kept in the CI port's
        memory (ci/control.py, never the lane's store: #908), where `factory pr queued` shows it, and the landing's look
        counts it as no work, so one stuck name never starts a landing every
        hour; once a pass drops it (the rule lifted), or a person dropped it by hand, the record lets it go."""
        self.branch("b42", "b42.txt", "b\n")
        self.forge.add(42, "b42")
        self.forge.prs[42] = replace(self.forge.prs[42], state="CLOSED")
        left, refusing = {"pr-42"}, {"pr-42"}

        def forget(name):
            if name in refusing:
                raise ForgetRefused(f"GitHub refused to delete the branch lane/{name}: ! [remote rejected] (protected)")
            left.discard(name)

        def names_left():
            return tuple(sorted(left))

        def look():
            return lane.pending(self.project, "main", self.forge, POLICY, lambda: True, names_left=names_left)
        self.assertIn("pr-42", look())  # not tried yet: work
        self.said.clear()
        lane_ = self.starting()
        lane_.names_left, lane_.forget = names_left, forget
        self.assertEqual(lane_.run(), (0, None))
        self.assertFalse(any(s.startswith("LANE: dropped") for s in self.said), self.said)
        self.assertTrue(any("refused to drop" in s and "pr-42" in s for s in self.said), self.said)
        self.assertTrue(any("It starts no landing and stays listed until it is gone" in s for s in self.said),
                        self.said)  # what it is to the person, and what ends it
        self.assertIn("pr-42", ci_control.refused_drops(self.project))
        self.assertIn("pr-42", ci_control.read_memory(self.project)[ci_control.REFUSED])  # its home: the CI memory
        self.assertEqual(look(), "")  # kept: no work for the hourly look
        out = io.StringIO()
        with contextlib.redirect_stdout(out):  # tests/isolation.py clears FACTORY_RESULT: no flow step's word
            merge_cli.lane_command(mock.Mock(action="queued", json=False), mock.Mock(project=self.project,
                                                                                    default_branch="main"),
                                   POLICY, self.forge)
        self.assertIn("NOT DROPPED pr-42", out.getvalue())
        self.assertIn("the full tests of #42 left stays: GitHub refused to delete the branch lane/pr-42",
                      out.getvalue())  # the pull request, the branch to delete, and what ends it
        self.assertIn("delete it by hand or lift what protects it", out.getvalue())
        refusing.clear()  # the rule is lifted: the next pass drops it, and lets the record go
        self.assertEqual(lane_.run(), (0, None))
        self.assertEqual((left, ci_control.refused_drops(self.project)), (set(), {}))
        left.add("pr-43")  # refused, then dropped by hand: the record goes with it
        ci_control.refuse_drop(self.project, "pr-43", "refused")
        left.discard("pr-43")
        self.assertEqual(lane_.run(), (0, None))
        self.assertEqual(ci_control.refused_drops(self.project), {})

    def test_a_look_whose_ci_list_cannot_be_read_leaves_it_to_the_lanes_run(self):
        def names_left():
            raise ProviderError("the CI system could not be reached")
        self.assertIn("could not be read", lane.pending(self.project, "main", self.forge, POLICY, lambda: True,
                                                        names_left=names_left))

    def test_failed_tests_give_the_log_as_cause_and_no_base(self):
        self.queued(1, "one", "a.txt", "one\nTWO\nthree\n")
        self.queued(2, "two", "a.txt", "one\nZWEI\nthree\n")
        self.queued(3, "three", "c.txt", "c\n")
        self.forge.scripts[3] = [RED]
        self.landing(self.starting())
        told = []

        def read(number):
            lane.landing(self.project, number, lambda line: None,
                         lambda word, why, facts, cause: told.append((word, facts, cause)))
            return told.pop()
        three = self.entry(3)
        self.assertEqual(read(3), ("checks", {}, lane.failure_cause(three)))
        self.assertTrue(lane.failure_cause(three))
        self.assertEqual(read(2), ("conflict", {"against": self.entry(1).landed}, ""))

    def test_a_refused_drop_of_the_default_branchs_start_names_that_name_and_no_pull_request(self):
        """The default branch's tests start under its own name (the lane's base), no pull request's: the sentence
        names that name, holds no '#', and still says what ends the entry."""
        self.assertIsNone(lane.pr_of("main"))
        words = lane.refused_words("main", "GitHub refused to delete the branch lane/main: protected")
        self.assertIn("the full tests started under main left stays", words)
        self.assertIn("GitHub refused to delete the branch lane/main: protected", words)
        self.assertNotIn("#", words)
        self.assertIn("delete it by hand or lift what protects it", words)
        self.assertIn("the full tests of #42", lane.refused_words(lane.names(42)[1], "refused"))  # a change's: its PR


class TheYesAfterAFix(LaneCase):
    """`unasked.fixed`: the person's yes stands after the lane put the change out for its full tests and the build
    fixed it, whatever files the fix changed; `[landing] ask_after_failed_tests` asks again."""

    def run_with(self, *steps):
        """A delivery run with these (step, result, cause, person) rows, ended."""
        run = runlog.start(self.project, str(self.work), "feature-delivery")
        for step, result, cause, person in steps:
            runlog.begin(run.id, step)
            runlog.end(run.id, result, person=person, cause=cause,
                       ending=flow.not_ready("the step", runlog.CHANGE, "put out", 20) if result == "failed" else None)
        runlog.finish(run.id, "ok")
        return run.id

    def decide(self, run_id, **landing):
        self.branch("one", "a.txt", "fixed\n")  # the fix: any file it needed
        head = git(self.work, "rev-parse", "HEAD")
        cfg = config.Config(root=self.here, landing=config.Landing(**landing))
        self.forge.prs[1] = PullRequest(number=1, head=head, base="main", branch="one", checks=GREEN, title="one")
        self.forge.labels[1] = set()
        return unasked.decide(cfg, POLICY, self.forge, PlainGit(self.here), 1, "approve-merge", run_id, head)

    YES = ("approve-merge", "approved", "", True)
    BUILD = ("build", "ok", "", False)

    def test_a_fix_of_failed_tests_keeps_the_yes(self):
        run = self.run_with(self.YES, ("landed", "failed", lane.CHECKS, False), self.BUILD)
        self.assertIn("your yes stands", self.decide(run))
        self.assertIn("1 time", self.decide(run))

    def test_the_setting_asks_again(self):
        run = self.run_with(self.YES, ("landed", "failed", lane.CHECKS, False), self.BUILD)
        self.assertEqual(self.decide(run, ask_after_failed_tests=True), "")

    def test_a_rules_put_out_or_a_persons_later_answer_asks_again(self):
        rules = self.run_with(self.YES, ("landed", "failed", "rules", False), self.BUILD)
        self.assertEqual(self.decide(rules), "")
        later = self.run_with(self.YES, ("landed", "failed", lane.CHECKS, False), self.BUILD,
                              ("approve-merge", "changes", "", True))
        self.assertEqual(self.decide(later), "")


class TheSameFailureAgain(StartingCase):
    """A change put out for the same failing tests on two bases reads as one cause (`failure_cause`), so the flow's
    one try per cause sees the same failure again; other failing tests are another cause."""

    def test_two_landings_failing_on_the_same_tests_share_one_cause(self):
        failing = {"test": "test_y"}

        def log(sha):  # as Provider.failed_logs gives it: the workflow, its link, the excerpt naming the commit
            return (f"CI (https://github.com/o/r/actions/runs/{len(self.said)}):\nHEAD is now at {sha[:12]} Merge\n"
                    f"FAILED tests/test_x.py::{failing['test']} - AssertionError\n")
        for n, name in ((1, "one"), (2, "two"), (3, "three")):
            self.queued(n, name, f"{name}.txt", "x\n")
            self.move()
            self.forge.scripts[n] = [RED]
            failing["test"] = "test_z" if n == 3 else "test_y"
            self.landing(self.starting(log=log))
        out = {e.pr: e for e in queue.entries(self.project, (queue.OUT,))}
        self.assertEqual(sorted(out), [1, 2, 3])
        for e in out.values():
            self.assertEqual(e.outcome, lane.CHECKS)
            self.assertTrue(e.candidate and e.candidate != e.head)
            self.assertIn(e.candidate[:12], e.log)
        self.assertNotEqual(out[1].base, out[2].base)
        causes = {n: lane.failure_cause(e) for n, e in out.items()}
        self.assertIn("HEAD is now at <candidate> Merge", causes[1])
        self.assertEqual(flow.cause_key("change", causes[1]), flow.cause_key("change", causes[2]))
        self.assertNotEqual(flow.cause_key("change", causes[1]), flow.cause_key("change", causes[3]))


class LandedCliTest(unittest.TestCase):
    def test_a_checks_put_out_writes_its_cause(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".factory.toml").write_text("")
            cfg = config.load(Path(tmp))
            queue.queue(cfg.project, 4, "a" * 40, "four")
            entry = queue.put(queue.get(cfg.project, 4), state=queue.OUT, outcome=lane.CHECKS, reason="checks failed",
                              log=f"FAILED tests/test_x.py::test_y on {'b' * 12}\n", candidate="b" * 40, base="c" * 40)
            result = Path(tmp, "result.json")
            with contextlib.redirect_stdout(io.StringIO()), mock.patch.dict("os.environ", {"FACTORY_RESULT": str(result)}), \
                    mock.patch.object(merge_cli, "GitHubForge", lambda *a, **k: None):
                self.assertEqual(merge_cli.main(["landed", "4", "--repo", tmp]), 1)
            said = json.loads(result.read_text())
        self.assertEqual((said["outcome"], said["facts"], said["cause"]), ("checks", {}, lane.failure_cause(entry)))
        self.assertIn("<candidate>", said["cause"])


class Within(unittest.TestCase):
    def test_a_resolution_is_within_the_conflict_blocks_only_when_every_clean_line_stays(self):
        marked = "a\n<<<<<<< ours\nb\n=======\nc\n>>>>>>> theirs\nd\n"
        self.assertTrue(gitrepo.within(marked, "a\nb c\nmore\nd\n"))
        self.assertTrue(gitrepo.within(marked, "a\nd\n"))
        self.assertFalse(gitrepo.within(marked, "a\nb\nd\ne\n"))
        self.assertFalse(gitrepo.within(marked, "A\nb\nd\n"))
        self.assertTrue(gitrepo.within("x\n", "x\n"))
        self.assertFalse(gitrepo.within("x\n", "y\n"))


class CliTests(unittest.TestCase):
    def test_queued_says_the_lane_in_order_with_each_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".factory.toml").write_text("")
            cfg = config.load(Path(tmp))
            queue.queue(cfg.project, 4, "a" * 40, "four")
            queue.hold(cfg.project, "main's checks are red")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(merge_cli, "GitHubForge", lambda *a, **k: None):
                self.assertEqual(merge_cli.main(["queued", "--json", "--repo", tmp]), 0)
            shown = json.loads(out.getvalue())
            self.assertEqual((shown["held"], [e["pr"] for e in shown["entries"]]), ("main's checks are red", [4]))
            self.assertEqual(shown["entries"][0]["reason"], "waiting its turn")


    def test_queued_in_a_flow_step_outside_any_checkout_reads_the_projects_and_says_idle_when_nothing_is_to_do(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, light = Path(tmp, "repo"), Path(tmp, "run")
            light.mkdir()
            git(tmp, "init", "-q", "-b", "main", str(repo))
            (repo / ".factory.toml").write_text("")
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", "start")
            git(tmp, "init", "-q", "--bare", str(Path(tmp, "origin")))  # its remote, where the CI port's starts push
            git(repo, "remote", "add", "origin", str(Path(tmp, "origin")))
            git(repo, "push", "-q", "origin", "main")
            project = config.load(repo).project
            result = Path(tmp, "result.json")

            def look():
                env = {"FACTORY_PROJECT": project, "FACTORY_RESULT": str(result)}
                with contextlib.redirect_stdout(io.StringIO()), mock.patch.dict("os.environ", env), \
                        mock.patch.object(engine, "settings", lambda path=None: {"repos": [str(repo)]}), \
                        mock.patch.object(merge_cli, "GitHubForge", lambda *a, **k: Forge(repo, repo)):
                    self.assertEqual(merge_cli.main(["queued", "--repo", str(light)]), 0)
                return json.loads(result.read_text())
            self.assertEqual(look()["outcome"], "idle")
            queue.queue(project, 4, "a" * 40, "four")
            self.assertEqual(look()["outcome"], "")
            self.assertIn("#4", look()["summary"])

    def test_a_queued_change_wakes_the_landing_flow_at_once_by_an_event(self):
        """Queueing leaves `lane.queued` for the runner to deliver (as a task step leaves task.*), and the landing flow
        starts on it: a queued pull request starts landing at once, with no schedule tick involved."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".factory.toml").write_text("")
            result = Path(tmp, "result.json")
            with contextlib.redirect_stdout(io.StringIO()), mock.patch.dict("os.environ", {"FACTORY_RESULT": str(result)}), \
                    mock.patch.object(merge_cli, "GitHubForge", lambda *a, **k: None), \
                    mock.patch.object(lane.Lane, "enter", lambda self, number, by, first=False: 0):
                self.assertEqual(merge_cli.main(["queue", "7", "--repo", tmp]), 0)
            said = json.loads(result.read_text())
        self.assertEqual(said["events"], [{"event": lane.QUEUED, "data": {"pr": "7"}}])
        self.assertIn(lane.QUEUED, flow.events_listened({"landing": sdlc.shipped("landing")}))


class LandingWakesOnEvents(unittest.TestCase):
    """The landing flow runs because something it reads changed, never because a clock ticked: each reason it has
    work (lane.pending) has an event that starts it. A red default branch is fixed through the lane (a change marked
    to go first is queued like any other); its schedule is only the net for a missed event."""

    def test_each_reason_the_lane_has_work_is_an_event_the_landing_flow_starts_on(self):
        listened = flow.events_listened({"landing": sdlc.shipped("landing")})
        for event, why in ((lane.QUEUED, "a change was queued"),
                           ("rollout.succeeded", "a landed change's rollout went out healthy"),
                           ("rollout.failed", "a landed change's rollout failed")):
            with self.subTest(why):
                self.assertIn(event, listened)


if __name__ == "__main__":
    unittest.main()
