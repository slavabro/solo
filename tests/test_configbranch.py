"""sfactory/configbranch.py: the one writer of the config branch. A change is checked, committed once with who, why and
the run, and pushed as a fast-forward; a push the remote rejects because the branch moved is a conflict, one refused
for another reason is not; a retried step commits once; a revert writes back one change and refuses after a later
touch. Over a real local bare remote, the race forced by a second clone: no thread, no sleep."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import config, configbranch, confighome, sdlc  # noqa: E402
from test_flow_pin import Remote, git  # noqa: E402

SETTINGS = f".factory/{confighome.SETTINGS_FILE}"
FLOW = ".factory/processes/demo.json"
DEMO = {"name": "Demo", "runs_in": ["engine"], "triggers": [{"manual": True}],
        "steps": [{"id": "efficiency", "block": "factory:efficiency"}, {"id": "task-file", "block": "factory:task-file"}]}


def write(rel: str, text: str):
    """A change that writes `text` to `rel` in the branch's tree."""
    def change(tree: Path) -> tuple[list[str], str, str]:
        (tree / rel).parent.mkdir(parents=True, exist_ok=True)
        (tree / rel).write_text(text)
        return [rel], f"set {rel}", "a test's change"
    return change


MOVED = f'[repo]\nconfig = "{confighome.BRANCH}"\n\n[verify]\ncommands = ["true"]\n'  # a moved project's code


def window(n: int):
    return write(SETTINGS, f"[limits]\nwindow = {n}\n")


def flow_with(steps: list[dict]):
    return write(FLOW, json.dumps({**DEMO, "steps": steps}))


def check(tree: Path) -> list[str]:
    return sdlc.live_problems(sdlc.load(config.load(tree, "o/r")))


class Writer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.remote = Remote(Path(tmp.name), {".factory.toml": MOVED},
                             settings="[limits]\nwindow = 30\n", flows={FLOW: json.dumps(DEMO)})
        self.repo = self.remote.clone()

    def remote_head(self) -> str:
        return git("rev-parse", confighome.BRANCH, cwd=self.remote.bare)

    def commit(self, change, key: str = "run-1", **kw):
        return configbranch.commit(self.repo, ".factory", "origin/main", change, kw.pop("check", check), key=key,
                                   run=key.split("/")[0], kind=kw.pop("kind", "limits"), who=kw.pop("who", "pat"),
                                   why=kw.pop("why", "fewer tasks"), settings=kw.pop("settings", ("limits.window",)))

    def test_a_change_lands_as_one_commit_carrying_who_why_the_run_its_kind_and_settings(self):
        before = self.remote_head()
        made = self.commit(window(20), key="run-1/apply")
        self.assertEqual((made["branch"], made["sha"]), (confighome.BRANCH, self.remote_head()))
        self.assertEqual(git("rev-parse", f"{made['sha']}^", cwd=self.remote.bare), before)  # a fast-forward of one
        entry = configbranch.log(self.repo)[0]
        self.assertEqual((entry.who, entry.why, entry.run, entry.change, entry.kind, entry.settings, entry.paths),
                         ("pat", "fewer tasks", "run-1", "run-1/apply", "limits", ("limits.window",), (SETTINGS,)))
        self.assertEqual(config.load_committed(self.repo).limits.window, 20)

    def test_a_refused_check_commits_nothing_and_names_the_missing_step(self):
        before = self.remote_head()
        broken = [{**DEMO["steps"][0], "exits": {"ok": "nowhere"}}, DEMO["steps"][1]]
        with self.assertRaises(configbranch.ConfigBranchError) as caught:
            self.commit(flow_with(broken), kind="flow")
        self.assertIn("`nowhere` is not a step", str(caught.exception))
        self.assertEqual(self.remote_head(), before)

    def test_a_floor_cannot_be_removed(self):
        before = self.remote_head()
        with self.assertRaises(configbranch.ConfigBranchError) as caught:
            self.commit(flow_with(DEMO["steps"][:1]), kind="flow")  # the step that files what efficiency kept, gone
        self.assertIn("floor broken: step `efficiency` leaves work for a later step", str(caught.exception))
        self.assertEqual(self.remote_head(), before)

    def test_two_concurrent_changes_one_lands_and_the_other_is_told_it_conflicts(self):
        other: dict[str, str] = {}

        def racing(tree: Path):
            other["sha"] = self.remote.push_config({SETTINGS: "[limits]\nwindow = 25\n"}, "the other change")
            return window(20)(tree)

        with self.assertRaises(configbranch.Conflict) as caught:
            self.commit(racing, key="run-2/apply")
        self.assertIn("another change landed first", str(caught.exception))
        self.assertEqual(self.remote_head(), other["sha"])
        self.assertEqual(git("log", "--format=%H", "--grep=^Factory-Change: run-2/apply$", confighome.BRANCH,
                             cwd=self.remote.bare), "")

    def test_a_push_the_remote_refuses_for_its_own_reason_is_not_a_conflict(self):
        hook = self.remote.bare / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho 'pushes are closed' >&2\nexit 1\n")
        hook.chmod(0o755)
        with self.assertRaises(configbranch.Refused) as caught:
            self.commit(window(20))
        self.assertNotIsInstance(caught.exception, configbranch.Conflict)
        self.assertIn("the remote refused the push", str(caught.exception))

    def test_a_push_lost_on_the_way_is_transient_not_refused(self):
        git("remote", "set-url", "--push", "origin", str(self.remote.base / "nowhere.git"), cwd=self.repo)
        with self.assertRaises(configbranch.Transient):
            self.commit(window(20))

    def test_a_push_not_heard_from_within_the_bound_is_transient_and_the_branch_is_unmoved(self):
        from sfactory import runner

        real = runner.outside  # the one door every outside command takes, its liveness bound the TimeoutExpired

        def outside(cmd, **kw):
            if cmd[:2] == ["git", "push"]:
                raise subprocess.TimeoutExpired(cmd, 30)
            return real(cmd, **kw)

        before = self.remote_head()
        with mock.patch.object(runner, "outside", outside), self.assertRaises(configbranch.Transient) as caught:
            self.commit(window(20), key="run-6/apply")
        self.assertEqual(str(caught.exception), "git push was not heard from for 30 s")
        self.assertEqual(self.remote_head(), before)
        self.assertEqual(git("log", "--format=%H", "--grep=^Factory-Change: run-6/apply$", confighome.BRANCH,
                             cwd=self.remote.bare), "")

    def test_a_retried_step_commits_once(self):
        first = self.commit(window(20), key="run-3/apply")
        again = self.commit(window(20), key="run-3/apply")  # the step's rerun: found by its key, nothing made
        self.assertEqual(again["sha"], first["sha"])
        self.assertEqual(self.remote_head(), first["sha"])

    def test_a_try_whose_push_is_rejected_because_its_twin_landed_returns_the_twins_commit(self):
        twin: dict[str, str] = {}

        def both_at_once(tree: Path):
            twin.update(self.commit(window(20), key="run-4/apply"))  # the other try of this step lands first
            return window(20)(tree)

        made = self.commit(both_at_once, key="run-4/apply")
        self.assertEqual(made["sha"], twin["sha"])
        self.assertEqual(self.remote_head(), twin["sha"])

    def test_a_retry_that_cannot_fetch_is_transient_and_makes_no_commit(self):
        before = self.remote_head()
        git("remote", "set-url", "origin", str(self.remote.base / "nowhere.git"), cwd=self.repo)
        with self.assertRaises(configbranch.Transient):
            self.commit(window(20), key="run-5/apply")
        self.assertEqual(self.remote_head(), before)

    def test_revert_writes_back_one_change_and_refuses_after_a_later_touch(self):
        made = self.commit(window(20), key="run-6/apply")
        configbranch.head(self.repo)
        undo = configbranch.commit(self.repo, ".factory", "origin/main", configbranch.inverse(self.repo, ".factory",
                                                                                              made["sha"]), check,
                                   key="run-7/apply", run="run-7", kind="revert", who="pat", why="too few",
                                   settings=("limits.window",))
        self.assertEqual(undo["title"], "undo: set .factory/settings.toml")
        self.assertEqual(config.load_committed(self.repo).limits.window, 30)
        self.assertEqual(configbranch.log(self.repo)[0].settings, ("limits.window",))
        self.commit(window(15), key="run-8/apply")
        with self.assertRaises(configbranch.ConfigBranchError) as caught:
            configbranch.commit(self.repo, ".factory", "origin/main",
                                configbranch.inverse(self.repo, ".factory", made["sha"]), check, key="run-9/apply", run="run-9",
                                kind="revert", who="pat", why="", settings=())
        self.assertIn(f"{SETTINGS} changed after {made['sha'][:12]}: revert the later change first",
                      str(caught.exception))

    def test_the_branch_holds_only_its_paths(self):
        before = self.remote_head()
        for rel in (".factory.toml", ".factory/blocks/mine.toml"):
            with self.subTest(rel=rel), self.assertRaises(configbranch.ConfigBranchError) as caught:
                self.commit(write(rel, "x = 1\n"))
            self.assertIn(f"not on {confighome.BRANCH}", str(caught.exception))
        self.assertEqual(self.remote_head(), before)

    def test_nothing_to_change_is_said_and_the_head_stays(self):
        before = self.remote_head()
        with self.assertRaises(configbranch.ConfigBranchError) as caught:
            self.commit(window(30))
        self.assertIn("nothing to change", str(caught.exception))
        self.assertEqual(self.remote_head(), before)

    def test_a_branch_the_remote_lost_is_still_read_here_and_the_writer_fails_closed(self):
        seen = git("rev-parse", f"origin/{confighome.BRANCH}", cwd=self.repo)
        git("update-ref", "-d", f"refs/heads/{confighome.BRANCH}", cwd=self.remote.bare)  # lost on the remote alone
        config.fetch(self.repo)
        self.assertEqual(config.revision(self.repo).config, f"origin/{confighome.BRANCH}")  # still moved here
        self.assertEqual(config.load_committed(self.repo).limits.window, 30)  # the last commit seen, not a default
        for write_it in (lambda: self.commit(window(20)),
                         lambda: configbranch.ensure(self.repo, {SETTINGS: ""}, code="origin/main", key="run-m",
                                                     who="", why="", settings=(), title="move", body="",
                                                     forge=lambda root, branch: None)):
            with self.assertRaises(configbranch.ConfigBranchError) as caught:
                write_it()
            self.assertIn(f"push it back (git push origin {seen}:refs/heads/{confighome.BRANCH})", str(caught.exception))
        self.assertEqual(git("ls-remote", "--heads", "origin", confighome.BRANCH, cwd=self.repo), "")  # nothing made
        self.assertEqual(config.lost(self.repo), confighome.BranchState(confighome.LOST, confighome.lost(seen)))
        git("push", "-q", "origin", f"{seen}:refs/heads/{confighome.BRANCH}", cwd=self.repo)  # the push it names
        config.fetch(self.repo)
        self.assertIsNone(config.lost(self.repo))

    def test_a_fresh_clone_of_a_moved_project_with_no_config_branch_refuses_naming_the_cause(self):
        (self.remote.base / "moved").mkdir()
        remote = Remote(self.remote.base / "moved",
                        {".factory.toml": MOVED},
                        settings="[limits]\nwindow = 30\n")
        git("update-ref", "-d", f"refs/heads/{confighome.BRANCH}", cwd=remote.bare)  # lost before this clone was made
        fresh = remote.clone()
        reads = {"revision": lambda: config.revision(fresh),
                 "load_at": lambda: config.load_at(fresh, config.Revision("origin/main", "")),
                 "load_committed": lambda: config.load_committed(fresh),
                 "trusted": lambda: config.trusted(fresh, "main"),
                 "load": lambda: config.load(fresh)}
        for name, read in reads.items():
            with self.subTest(name), self.assertRaises(config.ConfigError) as caught:
                read()  # never .factory.toml alone, whose limits would be the defaults
            self.assertEqual(str(caught.exception), confighome.lost())
        self.assertIn(f"git push origin <its head>:refs/heads/{confighome.BRANCH}", confighome.lost())
        self.assertIn("[repo] config", confighome.lost())
        self.assertEqual(config.lost(fresh), confighome.BranchState(confighome.ABSENT, confighome.lost()))
        for write_it in (lambda: configbranch.commit(fresh, ".factory", "origin/main", window(20), check, key="r",
                                                     run="r", kind="limits", who="", why=""),
                         lambda: configbranch.ensure(fresh, {SETTINGS: ""}, code="origin/main", key="run-m", who="",
                                                     why="", settings=(), title="move", body="",
                                                     forge=lambda root, branch: None)):
            with self.assertRaises(configbranch.ConfigBranchError) as caught:
                write_it()
            self.assertEqual(str(caught.exception), confighome.lost())  # never a second history
        self.assertEqual(git("ls-remote", "--heads", "origin", confighome.BRANCH, cwd=fresh), "")

    def test_a_project_with_no_branch_is_told_the_move_makes_it(self):
        (self.remote.base / "unmoved").mkdir()
        repo = Remote(self.remote.base / "unmoved", {".factory.toml": ""}).clone()
        with self.assertRaises(configbranch.ConfigBranchError) as caught:
            configbranch.commit(repo, ".factory", "origin/main", window(20), check, key="r", run="r", kind="limits", who="",
                                why="")
        self.assertIn("the settings change of kind `move` makes it", str(caught.exception))


def entry(sha: str, kind: str = "limits", settings: tuple[str, ...] = (), paths: tuple[str, ...] = (),
          who: str = "pat") -> configbranch.Entry:
    return configbranch.Entry(sha, f"2026-12-2{sha[-1]}T10:00:00+00:00", f"change {sha}", who, "", "", "", kind,
                              settings, paths)


class History(unittest.TestCase):
    def test_who_set_each_setting_is_its_newest_change_and_one_no_change_names_is_absent(self):
        newest = [entry("c3", settings=("limits.window",), who="sam"), entry("c2", settings=("limits.window",
                                                                                             "dispatch.kinds")),
                  entry("c1", kind="move", settings=("limits.window", "merge.hold_label"))]
        said = configbranch.last_set(newest)
        self.assertEqual((said["limits.window"].sha, said["dispatch.kinds"].sha, said["merge.hold_label"].sha),
                         ("c3", "c2", "c1"))
        self.assertNotIn("review.set", said)

    def test_what_cannot_be_undone_names_the_nearest_later_change_and_the_move(self):
        newest = [entry("c4", paths=("a",)), entry("c3", paths=("b",)), entry("c2", paths=("a", "b")),
                  entry("c1", kind="move", paths=("a", "b"))]
        blocked = configbranch.blocked_by(newest)
        self.assertEqual({k: v.sha for k, v in blocked.items()}, {"c2": "c3", "c1": "c1"})
        self.assertNotIn("c4", blocked)


if __name__ == "__main__":
    unittest.main()
