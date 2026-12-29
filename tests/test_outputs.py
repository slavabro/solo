"""What a step leaves (sfactory/outputs.py, D-31): repo changes sorted by kind and committed one commit per step, kept
files in the step's output folder, a result file's summary and links, and `makes`. Every repo here is local.
Run: python3 -m unittest discover -s tests"""

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sfactory import config, flow, outputs, runlog, sdlc  # noqa: E402
from test_flow import git, make_project, told  # noqa: E402

PROCESS = {
    "name": "Notes", "description": "Write, then publish.", "runs_in": ["session"], "triggers": [{"manual": True}],
    "steps": [
        {"id": "write", "block": "repo:design", "stage": "Write", "makes": ["notes.md"]},
        {"id": "publish", "block": "repo:publish", "on_fail": "stop"},
    ],
}
PUBLISH = ('kind = "script"\nname = "Publish"\ndoes = "Publishes."\nruns_in = ["session", "engine"]\nrun = ['
           '"printf \'# Notes\\\\n\' > CHANGELOG.md", "cp \\"$FACTORY_OUT\\"/../write-1/notes.md \\"$FACTORY_OUT\\"/'
           'published.md", "printf \'{\\"summary\\": \\"published\\", \\"links\\": [{\\"label\\": \\"PR #3\\", '
           '\\"url\\": \\"https://example.com/pr/3\\"}]}\' > \\"$FACTORY_RESULT\\""]\n')


class Sorting(unittest.TestCase):
    def test_paths_sort_by_the_projects_globs_then_the_defaults(self):
        rules = outputs.sort_rules(config.Config(root=Path("."), files=config.Files(code=["docs/api/*.json"],
                                                                                     docs=["notes/**"])))
        cases = {"src/app.py": "code", "tests/test_app.py": "tests", "src/app.test.ts": "tests",
                 "README.md": "docs", "specs/pay.md": "docs", "docs/guide.txt": "docs", "notes/x.py": "docs",
                 "docs/api/v1.json": "code", "pyproject.toml": "config", ".github/workflows/ci.yml": "config",
                 "db/migrations/0001.py": "schema", "web/package.json": "config", "CHANGELOG.md": "docs"}
        for path, kind in cases.items():
            self.assertEqual(outputs.kind_of(path, rules), kind, path)
        files = [{"kind": k} for k in ("code", "code", "tests", "docs")]
        self.assertEqual(outputs.tally_words(files), "2 code · 1 test · 1 doc")

    def test_files_globs_are_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".factory.toml").write_text('[files]\ndocs = ["../out/**"]\n')
            with self.assertRaisesRegex(config.ConfigError, "files.docs must be repo-relative globs"):
                config.load(root)
            (root / ".factory.toml").write_text('[files]\nimages = ["*.png"]\n')
            with self.assertRaisesRegex(config.ConfigError, "unknown key files.images"):
                config.load(root)


class Restore(unittest.TestCase):
    """`restore`: the working tree put back to a snapshot, the index and HEAD left as they are."""

    def test_a_tree_returns_to_its_snapshot_and_nothing_else_moves(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
            for rel, text in {"src/changed.py": "a = 1\n", "gone.md": "here\n", "kept.md": "kept\n"}.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text)
            git("add", "-A", cwd=root)
            git("commit", "-qm", "start", cwd=root)
            (root / "staged.md").write_text("staged\n")
            git("add", "staged.md", cwd=root)  # in the index, not in HEAD: the step began with it
            (root / "loose.md").write_text("untracked\n")  # untracked when the step began
            base, head = outputs.snapshot(root), git("rev-parse", "HEAD", cwd=root)
            index = git("ls-files", "-s", cwd=root)
            (root / "src/changed.py").write_text("a = 2\n")
            (root / "gone.md").unlink()
            (root / "loose.md").write_text("rewritten\n")
            (root / "src/new").mkdir()
            (root / "src/new/added.py").write_text("b = 1\n")
            left = outputs.snapshot(root)
            found, put_back = outputs.restore(root, base)
            self.assertEqual(sorted(put_back), ["gone.md", "loose.md", "src/changed.py", "src/new/added.py"])
            self.assertEqual(found, left)  # what it put back is kept as a tree: had again from it, path by path
            git("restore", f"--source={found}", "--worktree", "--", "loose.md", cwd=root)
            self.assertEqual((root / "loose.md").read_text(), "rewritten\n")
            git("restore", f"--source={base}", "--worktree", "--", "loose.md", cwd=root)
            self.assertEqual(outputs.snapshot(root), base)
            self.assertEqual(((root / "src/changed.py").read_text(), (root / "gone.md").read_text(),
                              (root / "loose.md").read_text(), (root / "kept.md").read_text()),
                             ("a = 1\n", "here\n", "untracked\n", "kept\n"))
            self.assertFalse((root / "src/new/added.py").exists())
            self.assertEqual((git("rev-parse", "HEAD", cwd=root), git("ls-files", "-s", cwd=root)), (head, index))
            self.assertEqual(outputs.restore(root, base), (base, []))  # nothing left to put back


class ReadStarts(unittest.TestCase):
    """What a step hands over, read from its result file: only the agreed shape."""

    def read(self, starts):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "step-1"
            outputs.result_path(out).write_text(json.dumps({"summary": "s", "starts": starts}))
            return outputs.read_starts(out)

    def test_each_malformed_one_is_left_out_beside_a_good_one(self):
        good = {"action": "task.start", "subject": "7", "flow": "feature-delivery", "data": {"a": 1}, "note": "why"}
        read = {"action": "task.start", "subject": "7", "flow": "feature-delivery", "note": "why", "given": {},
                "data": {"a": "1"}}
        for bad in ("task.start", {}, {"action": ""}, {"action": 3}, {"subject": "7"}, {"action": "a", "subject": 7},
                    {"action": "a", "flow": None}, {"action": "a", "given": []}, {"action": "a", "data": "x"},
                    {"action": "a", "note": ["x"]}):
            self.assertEqual(self.read([bad, good]), [read], bad)

    def test_no_list_is_nothing_and_a_long_one_is_read_whole(self):
        self.assertEqual(self.read({"action": "task.start"}), [])
        self.assertEqual(self.read(None), [])
        # every start is read: what bounds them is the step's block, the spend switch and the run places (handover.py)
        self.assertEqual(len(self.read([{"action": "task.create"}] * 25)), 25)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(outputs.read_starts(Path(tmp) / "none-1"), [])  # no result file

    def test_every_link_a_step_leaves_is_kept(self):
        """No count cuts a step's links: the run page shows a glance of them and folds the rest."""
        links = [{"label": f"PR {n}", "url": f"https://example.com/{n}"} for n in range(15)]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "step-1"
            outputs.result_path(out).write_text(json.dumps({"summary": "s", "links": links}))
            self.assertEqual(outputs.read_result(out)[1], links)

    def test_a_steps_summary_is_kept_whole(self):
        said = "word " * 1000  # what the step said, however long: the next step and the run page read it all
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "step-1"
            outputs.result_path(out).write_text(json.dumps({"summary": said}))
            self.assertEqual(outputs.read_result(out)[0], said.strip())


class StepsLeave(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        env = mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(self.base / "state")})
        env.start()
        self.addCleanup(env.stop)
        self.repo = make_project(self.base, {"notes": PROCESS})
        (self.repo / ".factory/blocks/publish.toml").write_text(PUBLISH)
        git("add", "-A", cwd=self.repo)
        git("commit", "-qm", "publish block", cwd=self.repo)
        git("push", "-q", "origin", "main", cwd=self.repo)

    def tearDown(self):
        self.tmp.cleanup()

    @contextlib.contextmanager
    def merged(self):
        with flow.at_ref(self.repo, config.Revision("origin/main", "")) as project:
            yield project

    def test_each_step_leaves_one_commit_its_files_by_kind_and_kept_files(self):
        (self.repo / "scratch.txt").write_text("the developer's own edit\n")  # not the step's: never committed
        run = runlog.start("shop", str(self.repo), "notes")
        with self.merged() as p:
            began = flow.begin(p, run.id, "write")
            out = Path(began["out"])
            self.assertTrue(out.is_dir())
            self.assertIn(str(out), began["context"])
            self.assertIn("notes.md", began["context"])
            (self.repo / "src").mkdir()
            (self.repo / "src/app.py").write_text("print('hi')\n")
            (self.repo / "README.md").write_text("# Shop\n")
            (out / "notes.md").write_text("# Notes\n- new\n")
            ended = flow.end(p, run.id, "write", "ok")
            self.assertTrue(ended["ok"], ended)
            self.assertEqual(ended["outputs"]["changed"], "1 code · 1 doc")
            commit = ended["outputs"]["commit"]
            self.assertTrue(commit)
            self.assertEqual(git("log", "-1", "--format=%s", commit, cwd=self.repo), "Design")
            self.assertEqual(git("log", "-1", "--format=%(trailers)", commit, cwd=self.repo).strip(), "")  # no attribution
            self.assertEqual(sorted(git("show", "--name-only", "--format=", commit, cwd=self.repo).split()),
                             ["README.md", "src/app.py"])
            self.assertIn("scratch.txt", git("status", "--porcelain", cwd=self.repo))
            done = flow.execute(p, run.id, "publish")
            self.assertTrue(done["ok"], done)
            self.assertEqual(done["outputs"]["summary"], "published")
            self.assertEqual(done["outputs"]["links"], [{"label": "PR #3", "url": "https://example.com/pr/3"}])
            self.assertEqual([k["name"] for k in done["outputs"]["kept"]], ["published.md"])
        recorded = runlog.outputs(run.id)
        self.assertEqual([(o["step"], o["attempt"]) for o in recorded], [("write", 1), ("publish", 1)])
        self.assertEqual([f["path"] for f in recorded[1]["files"]], ["CHANGELOG.md"])
        self.assertEqual(recorded[0]["kept"][0]["name"], "notes.md")
        path = outputs.kept_file(run.id, 1, "notes.md")
        self.assertEqual(path.read_text(), "# Notes\n- new\n")
        self.assertIsNone(outputs.kept_file(run.id, 1, "../../runs.db"))
        text = flow.outputs_text(runlog.get(run.id))
        self.assertIn("changed 1 code · 1 doc", text)
        self.assertIn("PR #3: https://example.com/pr/3", text)

    def test_a_step_commit_on_a_task_names_the_task_and_what_it_changed(self):
        from sfactory.tasks import settings as task_settings
        from sfactory.tasks.model import Draft
        from sfactory.tasks.port import open_tracker
        from sfactory.tasks.providers import memory
        from sfactory.tasks.store import TaskStore

        memory.BOARDS.clear()
        toml = '[tracker]\nkind = "memory"\nboard = "shop"\n'
        (self.repo / ".factory/tasks.toml").write_text(toml)
        git("add", "-A", cwd=self.repo)
        git("commit", "-qm", "tasks", cwd=self.repo)
        git("push", "-q", "origin", "main", cwd=self.repo)
        project = config.load(self.repo).project
        with mock.patch.dict(os.environ, {"FACTORY_TASKS_DB": str(self.base / "tasks.db")}):
            tracker = open_tracker(task_settings.parse(toml, "tasks.toml"), self.repo)
            task = tracker.create(Draft(title="Export to CSV"))
            TaskStore().apply(project, tracker.where(), [task])
            run = runlog.start(project, str(self.repo), "notes", target="task", subject=task.key)
            with self.merged() as p:
                began = flow.begin(p, run.id, "write")
                (self.repo / "src").mkdir()
                (self.repo / "src/export.py").write_text("print('csv')\n")
                (self.repo / "README.md").write_text("# Shop\n")
                (Path(began["out"]) / "notes.md").write_text("# Notes\n")
                commit = flow.end(p, run.id, "write", "ok")["outputs"]["commit"]
        subject, body = git("log", "-1", "--format=%s%n%b", commit, cwd=self.repo).split("\n", 1)
        self.assertEqual(subject, f"#{task.key} Design: Export to CSV")
        self.assertIn("Changed 1 code · 1 doc: src/export.py, README.md", body)
        self.assertEqual(body.strip().splitlines()[-1], f"Part of {task.key}")  # last, where a trailer is read
        self.assertIn(f"notes run {run.id}, step 1: ok.", body)
        self.assertNotIn("commit you make", began["context"])  # the factory's commit is the only one: no naming to tell

    def test_a_step_that_doesnt_make_its_file_fails_and_says_which(self):
        run = runlog.start("shop", str(self.repo), "notes")
        with self.merged() as p:
            flow.begin(p, run.id, "write")
            ended = flow.end(p, run.id, "write", "ok")
        self.assertFalse(ended["ok"])
        self.assertIn("did not leave notes.md in its folder, which it must make", told(run.id, "write"))
        self.assertIn(f"Looked for notes.md in {outputs.folder(run.id, 'write', 1)}.", told(run.id, "write"))
        self.assertEqual(runlog.get(run.id).steps[0].result, "failed")

    def test_a_step_that_makes_its_file_empty_has_not_made_it(self):
        run = runlog.start("shop", str(self.repo), "notes")
        with self.merged() as p:
            began = flow.begin(p, run.id, "write")
            (Path(began["out"]) / "notes.md").write_text("")
            ended = flow.end(p, run.id, "write", "ok")
        self.assertFalse(ended["ok"])
        self.assertIn("did not leave notes.md in its folder, which it must make", told(run.id, "write"))
        self.assertIn(f"Looked for notes.md in {outputs.folder(run.id, 'write', 1)}.", told(run.id, "write"))

    def test_a_step_that_changes_nothing_leaves_no_commit_and_makes_is_validated(self):
        run = runlog.start("shop", str(self.repo), "notes")
        with self.merged() as p:
            began = flow.begin(p, run.id, "write")
            (Path(began["out"]) / "notes.md").write_text("x")
            ended = flow.end(p, run.id, "write", "ok")
        self.assertTrue(ended["ok"])
        self.assertEqual((ended["outputs"]["commit"], ended["outputs"]["files"]), ("", []))
        bad = json.loads(json.dumps(PROCESS))
        bad["steps"][0]["makes"] = ["../escape.md"]
        project = sdlc.load(config.load(self.repo))
        self.assertTrue(any("makes:" in p for p in sdlc.validate_process(project, "notes", bad)))

    def test_the_cli_prints_a_runs_outputs(self):
        run = runlog.start("shop", str(self.repo), "notes")
        with self.merged() as p:
            began = flow.begin(p, run.id, "write")
            (Path(began["out"]) / "notes.md").write_text("x")
            flow.end(p, run.id, "write", "ok")
        done = subprocess.run([sys.executable, "-m", "sfactory", "--repo", str(self.repo), "sdlc", "run", "outputs",
                               run.id], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(
                                   Path(__file__).resolve().parents[1] / "plugins" / "factory")})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("kept in", done.stdout)
        self.assertIn("notes.md", done.stdout)


class ACommitHoldsHowEverTheStepStaged(unittest.TestCase):
    """`outputs.commit` takes a step's work whatever the agent staged itself: a deletion by `git rm` (gone from index
    and tree, which `git add` refuses as a pathspec), a rename by `git mv`, a file staged and then edited, a file staged
    and then deleted from the tree; in an ordinary close and in a merge `catch_up` left open (task 821)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.repo = make_project(self.base)
        for name in ("keep.txt", "gone.txt", "old.txt"):
            (self.repo / name).write_text(f"{name}\n")
        git("add", "-A", cwd=self.repo)
        git("commit", "-qm", "files", cwd=self.repo)

    def held(self, commit: str, against: str = "") -> set[tuple[str, str]]:
        shown = (git("diff", "--name-status", "--no-renames", against, commit, cwd=self.repo) if against
                 else git("show", "--name-status", "--no-renames", "--format=", commit, cwd=self.repo))
        return {tuple(line.split("\t")) for line in shown.splitlines() if line}

    def assertClean(self):
        self.assertEqual(git("status", "--porcelain", "--untracked-files=all", cwd=self.repo), "")

    def test_a_deletion_staged_by_git_rm_is_committed_with_the_rest(self):
        git("rm", "-q", "gone.txt", cwd=self.repo)
        (self.repo / "keep.txt").write_text("edited\n")
        (self.repo / "added.txt").write_text("new\n")
        commit = outputs.commit(self.repo, ["gone.txt", "keep.txt", "added.txt"], "step")
        self.assertEqual(self.held(commit), {("D", "gone.txt"), ("M", "keep.txt"), ("A", "added.txt")})
        self.assertClean()

    def test_a_rename_staged_by_git_mv_commits_both_paths(self):
        git("mv", "old.txt", "new.txt", cwd=self.repo)
        commit = outputs.commit(self.repo, ["new.txt", "old.txt"], "step")
        self.assertEqual(self.held(commit), {("D", "old.txt"), ("A", "new.txt")})
        self.assertClean()

    def test_a_file_staged_then_edited_is_committed_as_it_ends(self):
        (self.repo / "added.txt").write_text("first\n")
        (self.repo / "keep.txt").write_text("first\n")
        git("add", "added.txt", "keep.txt", cwd=self.repo)
        (self.repo / "added.txt").write_text("last\n")
        (self.repo / "keep.txt").write_text("last\n")
        commit = outputs.commit(self.repo, ["added.txt", "keep.txt"], "step")
        self.assertEqual(self.held(commit), {("A", "added.txt"), ("M", "keep.txt")})
        self.assertEqual([git("show", f"{commit}:{p}", cwd=self.repo) for p in ("added.txt", "keep.txt")],
                         ["last", "last"])
        self.assertClean()

    def test_a_file_staged_then_deleted_from_the_tree(self):
        (self.repo / "fresh.txt").write_text("brief\n")
        git("add", "fresh.txt", cwd=self.repo)
        (self.repo / "fresh.txt").unlink()  # new, staged, gone: in no commit, and out of the index
        self.assertEqual(outputs.commit(self.repo, ["fresh.txt"], "step"), "")
        self.assertClean()
        (self.repo / "keep.txt").write_text("edited\n")
        git("add", "keep.txt", cwd=self.repo)
        (self.repo / "keep.txt").unlink()  # tracked, staged, gone: its deletion is the commit
        commit = outputs.commit(self.repo, ["keep.txt"], "step")
        self.assertEqual(self.held(commit), {("D", "keep.txt")})
        self.assertClean()

    def test_a_merge_left_open_commits_every_staging_state_with_it(self):
        seed = self.base / "seed"
        (seed / "theirs.txt").write_text("from main\n")
        git("add", "-A", cwd=seed)
        git("commit", "-qm", "theirs", cwd=seed)
        git("push", "-q", "origin", "main", cwd=seed)
        git("fetch", "-q", "origin", cwd=self.repo)
        git("merge", "-q", "--no-commit", "--no-ff", "origin/main", cwd=self.repo)
        self.assertTrue(outputs.merging(self.repo))
        git("rm", "-q", "gone.txt", cwd=self.repo)  # "D "
        git("mv", "old.txt", "new.txt", cwd=self.repo)  # "D " and "A "
        (self.repo / "added.txt").write_text("first\n")
        (self.repo / "fresh.txt").write_text("brief\n")
        (self.repo / "keep.txt").write_text("staged\n")
        git("add", "added.txt", "fresh.txt", "keep.txt", cwd=self.repo)
        (self.repo / "added.txt").write_text("last\n")  # "AM"
        (self.repo / "fresh.txt").unlink()  # "AD": in no commit
        (self.repo / "keep.txt").unlink()  # "MD": its deletion is committed
        paths = ["gone.txt", "old.txt", "new.txt", "added.txt", "fresh.txt", "keep.txt"]
        self.assertEqual({xy for xy, _ in outputs.statuses(self.repo, paths)}, {"D ", "A ", "AM", "AD", "MD"})
        commit = outputs.commit(self.repo, paths, "merge")
        self.assertEqual(len(git("log", "-1", "--format=%P", commit, cwd=self.repo).split()), 2)
        self.assertEqual(self.held(commit, f"{commit}^1"),
                         {("D", "gone.txt"), ("D", "old.txt"), ("A", "new.txt"), ("A", "added.txt"),
                          ("D", "keep.txt"), ("A", "theirs.txt")})
        self.assertEqual(git("show", f"{commit}:added.txt", cwd=self.repo), "last")
        self.assertFalse(outputs.merging(self.repo))
        self.assertClean()


class KeptFromTheRepo(unittest.TestCase):
    """A file the step `makes` that one of its `path` inputs names (by its file name) is the factory's to keep: copied
    from the repo as the step's commit left it, so the kept copy is always the committed one (seen live, 24 Dec: an
    agent's own copy, made before it finished editing, differed from the committed file)."""

    tearDown, merged = StepsLeave.tearDown, StepsLeave.merged

    def setUp(self):
        StepsLeave.setUp(self)
        doc = json.loads(json.dumps(PROCESS))
        doc["steps"][0]["makes"] = ["architecture.md"]
        doc["steps"][0]["inputs"] = {"write_to": {"path": "docs/architecture.md"}}
        doc["steps"] = doc["steps"][:1]
        (self.repo / ".factory/processes/notes.json").write_text(json.dumps(doc))
        git("add", "-A", cwd=self.repo)
        git("commit", "-qm", "write to a repo path", cwd=self.repo)
        git("push", "-q", "origin", "main", cwd=self.repo)

    def test_the_kept_copy_is_the_committed_file_not_the_agents(self):
        run = runlog.start("shop", str(self.repo), "notes")
        with self.merged() as p:
            began = flow.begin(p, run.id, "write")
            self.assertIn("docs/architecture.md", began["context"])
            self.assertNotIn("must save there: architecture.md", began["context"])
            self.assertIn("never save a copy of a repo file", began["context"])  # for every step, the design's too
            (Path(began["out"]) / "architecture.md").write_text("an early copy\n")  # the agent's own, stale
            (self.repo / "docs").mkdir(exist_ok=True)
            (self.repo / "docs/architecture.md").write_text("# Architecture\n- final\n")
            ended = flow.end(p, run.id, "write", "ok")
        self.assertTrue(ended["ok"], ended)
        kept = Path(ended["outputs"]["out"]) / "architecture.md"
        committed = git("show", f"{ended['outputs']['commit']}:docs/architecture.md", cwd=self.repo)
        self.assertEqual(kept.read_text().strip(), committed.strip())
        self.assertEqual([k["name"] for k in ended["outputs"]["kept"]], ["architecture.md"])

    def test_a_step_that_leaves_no_such_repo_file_has_not_made_it(self):
        run = runlog.start("shop", str(self.repo), "notes")
        with self.merged() as p:
            flow.begin(p, run.id, "write")
            ended = flow.end(p, run.id, "write", "ok")
        self.assertFalse(ended["ok"])
        # where it looked: the worktree, not the attempt's folder
        self.assertIn("did not leave docs/architecture.md in the repo, which it must make", told(run.id, "write"))
        self.assertIn(f"Looked for docs/architecture.md in {self.repo}.", told(run.id, "write"))


if __name__ == "__main__":
    unittest.main()
