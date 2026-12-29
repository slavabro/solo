# #893: A test that leaves something running is failed by its kit, naming it: main went red on a proven commit when a test's folder was removed under a writer

**Design:** approved

## Description

`ProductionTest` errored in its cleanup on main (`OSError: [Errno 39] Directory not empty` from `TemporaryDirectory.cleanup`)
on a commit that had passed on its branch. The writer was not the test's code. Since git 2.47, every `git commit`,
`fetch` and `receive-pack` ends by starting `git maintenance run --auto --detach`. That process outlives the command
and creates and removes `objects/maintenance.lock` inside the test's repo, so a folder removed at that moment fails on a
busy runner. The fix has two parts. The tests' own git config turns auto maintenance off, so no git a test starts
leaves anything behind. And the kits that make a test's folders (`Isolated`, `make_repo`) check, before removing a
folder, that nothing the test started still runs in it. When something does, the kit fails that test and names it.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `tests/isolation.py` | Modify | The tests' own global git config turns git's auto maintenance off (`maintenance.auto = false`). Then no git that a test or the code under test starts leaves a detached process writing in the test's repo. |
| 2 | `tests/test_isolation.py` | Modify | Test: a commit made under the tests' environment starts no `git maintenance run`. |
| 3 | `plugins/factory/sfactory/hostos.py` | Modify | Adds `holders(folders, within)`: every process that works in a folder or has a file open under it, read from `/proc` on Linux and from `lsof` on macOS (the `HOLDERS` table), answered within the caller's bound. At the review: lsof's output is read by its own function (`_lsof_fields`), and `reaped()` returns once every process `spawn_detached` started in its own session has ended and been reaped. |
| 4 | `tests/test_hostos.py` | Modify | Contract test for `holders` on the host OS, and `HOLDERS` added to the every-OS table check. At the review: lsof's fields read on every OS from sample output, and a test of `reaped`. |
| 5 | `engine/tests/leftovers.py` | Create | `Folder`: a temporary directory whose cleanup first names what the test left running in it, then fails the test. |
| 6 | `engine/tests/test_leftovers.py` | Create | Kit tests: a leftover daemon thread, another process in the folder, or a file this process still writes fails the cleanup and is named in the error. A clean folder is just removed. |
| 7 | `engine/tests/test_desk.py` | Modify | `Isolated.isolate` makes its folder with `leftovers.Folder`. `Served.serve` stops what it starts: it joins its serving thread, and `server_close` joins every request thread. |
| 8 | `engine/tests/repo_fixture.py` | Modify | `make_repo` makes its folder with `leftovers.Folder` and registers its cleanup as it makes it (at the review), so its callers in `engine/tests/` (`test_activities`, `test_ci_desk`, `test_desk`, `test_desk_design`, `test_desk_links`, `test_flow_desk`, `test_line_desk`, `test_live_desk`, `test_live_reads`, `test_ops`, `test_production`, `test_rescue`, `test_server`) drop their own `addCleanup(tmp.cleanup)`. |
| 9 | `engine/engine/desk/server.py` | Modify | Departure from the plan, found when the kit named live streams and an executor thread left open: `Desk.close` calls `hub.close()` first, then shuts the reads behind the pages and waits for those under way (`readings.close(waiting)`, at the review; it prints one line to stderr naming how many when any is, silent otherwise), and joins the loop's default executor threads. |
| 10 | `runtime/factory_runtime/live/core/hub.py`, `live/bindings/threaded.py`, `live/testing/conformance.py`, `runtime/tests/test_live_stream.py` | Modify | Departure, same cause: `Hub.close()` makes every viewer leave and wakes it (`Subscription.left`); the threaded binding's frame loop ends once its view has left; a `HubContract` case and a stream test cover it. At the review: the hub keeps every open view (one of no key too) and a closed state, so a view asked for after the close has left at once. |
| 11 | `engine/tests/test_live_desk.py` | Modify | Departure, same cause: the live-stream tests end their streams before `server_close` joins the request threads. |
| 12 | `engine/engine/readings.py` | Modify | At the review: `Kept` keeps the reads it starts behind the pages and `close()` shuts then joins them; `Readings.close(waiting)` shuts every reader, tells `waiting` how many reads are under way, then closes each. The Desk waits for them as it closes, so no test finds them by their thread's name. |

## Technical Design

### What left a writer in `ProductionTest`'s folder

I ran `ProductionTest` with a probe at each `TemporaryDirectory.cleanup`: no thread it started and no child of the test
process was alive at that moment. The writer is a grandchild that nothing in the process can see.
`GIT_TRACE=1 git commit` under git 2.56 shows `run_command: git maintenance run --auto --quiet --detach`. Watching
`.git` after one such run shows `objects/maintenance.lock` being created and then removed by the detached process.
`make_repo` runs `git commit` and `git push` (the push runs `receive-pack`, and auto maintenance, in `origin.git`) just
before the test body starts. So every test on a `make_repo` folder has a detached git in its folder for a few
milliseconds. A short test (`test_the_engine_ships_like_any_product_the_newest_merge_that_passed_ci` makes no request)
on a loaded runner removes the folder while that process still works there. The rmtree lists `objects/`, the lock
appears, and the final `rmdir` finds the folder not empty. With `maintenance.auto = false`, git does not start the run
at all (checked: `GIT_TRACE` shows no `maintenance run`). The setting covers commit, fetch, merge and receive-pack,
because `run_auto_maintenance` reads it before it spawns anything.

The owner of "what git a test runs with" already exists: `tests/isolation.py` gives every test process and its children
an empty global git config of its own (`GIT_CONFIG_GLOBAL`). That file now holds the one setting the tests need.
Product code that runs git in a test's repo inherits it too, through the environment.

### The kit's check: found on every run, in the test that made it

```
setUp:   Folder() ── snapshot threads ──► kits start things (Served: desk, server thread) ── registered later
test body
cleanups (last in, first out):
         Served's stops (shutdown → join serving thread → desk.close ends live streams and reads → server_close joins request threads)
         Folder.cleanup ─► leftovers():
              daemon threads started since the snapshot, still alive
              hostos.holders([folder]): other processes working in it or holding a file under it;
                                        this process's files under it open for writing
           none  → remove (an error is raised as today: no retry)
           some  → remove (its error is the leftover's effect), then AssertionError naming each
```

unittest runs cleanups last-in, first-out. A folder's cleanup is registered when the folder is made, at the start of
`setUp`, so every stop the test registers afterwards runs before the check. Whatever is still alive at the check was
left by the test.

| Decision | Choice | Rationale |
|---|---|---|
| Root cause fix | `maintenance.auto = false` in the tests' own global git config | One owner (`tests/isolation.py`) already decides the config every test's git runs with. A per-repo setting in `make_repo` would miss repos the code under test clones. Running maintenance in the foreground (`maintenance.autoDetach = false`) would spend test time on work no test needs. |
| Which threads count | Daemon threads started since the folder was made and alive at its cleanup | A non-daemon thread holds the process's exit, so its owner always joins it (thread pools, asyncio's executor). A daemon thread is the one nothing waits for, and that is the shape of every leftover in the class (request handlers, `desk-refresh`, `desk-report`). Naming threads one by one would be an exception list. |
| What a process leaves | Another process with its working folder in, or a file open under, the test's folder; this process's own files open for writing there | This is what makes a removal fail. A detached grandchild (the git above) is not a child of the test process, so a child-process listing misses it. Only the OS's own table of open files and working folders sees it. A file this process only reads does not stop a removal. |
| Where the OS lookup lives | `hostos.holders`, a table per OS (`/proc` on Linux, `lsof -F` on macOS) | The rule that everything that differs between OSes lives in hostos (CLAUDE.md rule 2; `factory os check`). |
| On a leftover | Remove the folder; its error, if any, is dropped; raise `AssertionError` naming each leftover | The named leftover is the failure. The removal error is only its effect, reported in a less useful place. Nothing waits and nothing is tried again (engineering rules §6). |
| Served's own threads | Join the serving thread; `server.daemon_threads = False`, so `server_close` joins every request thread | The kit stops what it starts. Otherwise a request thread still finishing after its response would be a leftover, and the new check would be the next flake. |
| The dev-server kit | Unchanged | `local_env` is an `async with` environment that stops its server on exit. It makes no test folder. |
| A repeat of the suite | Not added | No repeat exists in CI (`.github/workflows/ci.yml`, docs/designs/test-sharding.md). The fix is proved by tests that fail on every run without it (the trace test, the kit tests), not by a run that loses the race less often. See Open Questions. |

### Who re-runs a red main on content already proven

CI control re-runs a run that is stuck or that the CI system refused (docs/factory-ci.md, "a re-run is placed again"),
never a run that failed. That is right: a failure is a verdict, not a stall. A red main on a tree that passed on its
branch is the case task 891 (a check runs once per content) removes, because main then takes the branch's verdict
for the same content. Until 891 lands, a person re-runs it. This task adds no owner. It removes the cause of this red
and makes the next leftover fail in the test that made it, on every run.

### Code Examples

```python
# tests/isolation.py: the git block, replacing `Path(GIT_CONFIG).touch()`
# No test reads or writes this machine's git config: the person's global and system settings (core.hooksPath, commit
# signing, init.defaultBranch, autocrlf) would decide what a test's git does. Every test process and its children get
# a global config of their own, outside the state folder (stores.py declares that folder's names), and none of the
# system's; a repo's own config, which a test sets, still applies. Its one setting: git's auto maintenance is off. From
# git 2.47 a commit, a fetch or a push ends by starting it detached, and it writes in the repo after the command has
# returned, so a test's folder removed meanwhile fails. With it off, every git a test starts is over when it returns.
GIT_HOME = tempfile.mkdtemp(prefix="factory-test-git-")
GIT_CONFIG = os.path.join(GIT_HOME, "config")
Path(GIT_CONFIG).write_text("[maintenance]\n\tauto = false\n")
os.environ["GIT_CONFIG_GLOBAL"] = GIT_CONFIG
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
```

```python
# tests/test_isolation.py: a method of the class that holds test_no_test_reads_this_machines_git_config
    def test_no_git_a_test_starts_leaves_its_maintenance_running(self):
        """git ends a commit by starting its auto maintenance detached (2.47 on), which writes objects/maintenance.lock
        in the repo after the commit has returned: a test folder removed meanwhile fails. Under the tests' own config
        no git starts it."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True, capture_output=True)
            said = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                                   "commit", "-q", "--allow-empty", "-m", "one"], cwd=tmp, env={**os.environ, "GIT_TRACE": "1"},
                                  capture_output=True, text=True, check=True)
        self.assertIn("trace: built-in: git commit", said.stderr)  # the trace is on: an empty one proves nothing
        self.assertNotIn("maintenance run", said.stderr)
```

```python
# plugins/factory/sfactory/hostos.py: added after memory_bytes(); add `Iterable` to the typing import and `HOLDERS`
# to the docstring's list of tables
WORKS_IN, WRITES, READS = "works in", "writes", "reads"


@dataclass(frozen=True)
class Holder:
    """A process that holds a path under a folder: its working folder (WORKS_IN), or a file it has open (WRITES, READS)."""
    pid: int
    command: str
    path: str
    how: str

    def __str__(self) -> str:
        return f"{self.command} (pid {self.pid}) {self.how} {self.path}"


def _under(path: str, roots: tuple[str, ...]) -> bool:
    return any(path == root or path.startswith(root + os.sep) for root in roots)


def _proc_fd(base: str, fd: str, roots: tuple[str, ...]) -> tuple[str, bool] | None:
    """One open file of a process: its path and whether it is open for writing, or None when it is not under `roots`."""
    target = os.readlink(f"{base}/fd/{fd}")
    if not _under(target, roots):
        return None
    flags = next(int(line.split()[1], 8) for line in Path(base, "fdinfo", fd).read_text().splitlines()
                 if line.startswith("flags:"))
    return target, flags & os.O_ACCMODE in (os.O_WRONLY, os.O_RDWR)


def _proc_holders(roots: tuple[str, ...], within: float) -> list[Holder]:
    """Linux: each process's working folder and open files, from /proc (files: nothing to wait on, so `within` is
    not needed). A process or file that ends meanwhile, or one this user may not read, is skipped: it holds nothing of
    this user's folder."""
    found: list[Holder] = []
    gone = (FileNotFoundError, ProcessLookupError, PermissionError, NotADirectoryError, StopIteration)
    for pid in (name for name in os.listdir("/proc") if name.isdigit()):
        base = f"/proc/{pid}"
        try:
            command = Path(base, "comm").read_text().strip()
            cwd = os.readlink(f"{base}/cwd")
            fds = os.listdir(f"{base}/fd")
        except gone:
            continue
        if _under(cwd, roots):
            found.append(Holder(int(pid), command, cwd, WORKS_IN))
        for fd in fds:
            try:
                held = _proc_fd(base, fd, roots)
            except gone:
                continue
            if held:
                found.append(Holder(int(pid), command, held[0], WRITES if held[1] else READS))
    return found


def _lsof_holders(roots: tuple[str, ...], within: float) -> list[Holder]:
    """macOS: lsof, answered within `within` seconds. It exits 1 when nothing holds the folders: its output says, not
    its code."""
    argv = ["lsof", "-nPw", "-F", "pcfan", *(arg for root in roots for arg in ("+D", root))]
    return _lsof_fields(subprocess.run(argv, capture_output=True, text=True, timeout=within).stdout, roots)


def _lsof_fields(out: str, roots: tuple[str, ...]) -> list[Holder]:
    """lsof's -F output, one field per line: p<pid> and c<command> per process, then f<fd>, a<access> and n<name> per
    file; the fd `cwd` is its working folder, an access of w or u writes. Names outside `roots` are left out."""
    found: list[Holder] = []
    pid, command, fd, access = 0, "", "", ""
    for line in out.splitlines():
        tag, value = line[:1], line[1:]
        if tag == "p":
            pid, command = int(value), ""
        elif tag == "c":
            command = value
        elif tag == "f":
            fd, access = value, ""
        elif tag == "a":
            access = value
        elif tag == "n" and _under(value, roots):
            how = WORKS_IN if fd == "cwd" else WRITES if access in ("w", "u") else READS
            found.append(Holder(pid, command, value, how))
    return found


HOLDERS: dict[str, Callable[[tuple[str, ...], float], list[Holder]]] = {"darwin": _lsof_holders,
                                                                        "linux": _proc_holders}


def holders(folders: Iterable[Path | str], within: float) -> list[Holder]:
    """Every process, this one included, that works in one of `folders` or has a file open under one, once per path.
    `within`: how long the OS may take to answer, the caller's bound (a test kit's check reads no setting a test may
    change); subprocess.TimeoutExpired past it."""
    roots = tuple(os.path.realpath(folder) for folder in folders)
    return HOLDERS[PLATFORM](roots, within)
```

```python
# tests/test_hostos.py: add `import subprocess` to its imports; in EveryOsTest, the table list gains hostos.HOLDERS
    def test_every_os_is_in_every_table(self):
        oses = set(hostos.MANAGERS)
        for table in (hostos.KEEP_AWAKE, hostos.WAKE_UP, hostos.SLEEPS_ANYWAY, hostos.AWAKE_WRAPPERS, hostos.NOTIFIERS, hostos.MEMORY, hostos.OPENERS,
                      hostos.TOOL_DIRS, hostos.BROWSERS, hostos.TERMINALS, hostos.HOLDERS):
            self.assertEqual(set(table), oses)

    def test_what_holds_a_folder_is_asked_of_the_os(self):
        """A process working in a folder, a file it writes there and one this process reads are each named, from the
        OS's own table: a detached process that is no child of ours is seen too."""
        folder = self.tmp / "held"
        folder.mkdir()
        (folder / "read.txt").write_text("x")
        child = subprocess.Popen([sys.executable, "-c", "import sys; f = open(sys.argv[1], 'w'); print('open', flush=True); "
                                  "sys.stdin.read()", str(folder / "log.txt")], cwd=folder, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, text=True)
        self.addCleanup(child.wait)
        self.addCleanup(child.stdin.close)
        self.assertEqual(child.stdout.readline().strip(), "open")  # its file is open: an event, never a wait
        with open(folder / "read.txt") as reading:
            held = {(h.pid, h.how, Path(h.path).name) for h in hostos.holders([folder], BOUND)}
        self.assertLessEqual({(child.pid, hostos.WORKS_IN, "held"), (child.pid, hostos.WRITES, "log.txt"),
                              (os.getpid(), hostos.READS, "read.txt")}, held)
        self.assertEqual(hostos.holders([self.tmp / "nothing-here"], BOUND), [])
```

```python
# engine/tests/leftovers.py
"""A test's folder, removed only once nothing the test started still runs in it. The kits that make a test's folders
(Isolated, make_repo) make them with `Folder` and register its cleanup as soon as it is made. unittest runs cleanups
last-in, first-out, so every stop the test registered later has run by then, and what is still there was left by the
test: a daemon thread started since the folder was made and still alive, another process working in the folder or
holding a file under it, or a file under it this process still writes. The test fails naming each, on every run,
instead of the folder's removal failing once in fifty runs somewhere else. Nothing waits and nothing is tried again:
what is named is stopped where it is started."""

from __future__ import annotations

import os
import tempfile
import threading

from engine.factory import hostos, install

# How long the OS may take to say what holds a folder: the liveness bound as the factory ships it, never engine.toml,
# which a test may change or break.
BOUND = float(install.Shared().heartbeat_timeout_seconds)


class Folder(tempfile.TemporaryDirectory):
    """A temporary directory whose cleanup first names what the test left running in it."""

    def __init__(self) -> None:
        super().__init__()
        self._before = set(threading.enumerate())

    def leftovers(self) -> list[str]:
        """Daemon threads started since the folder was made and still alive (a non-daemon thread holds the process's
        exit, so its owner joins it), every other process that holds the folder, and this process's writers in it."""
        if not os.path.isdir(self.name):
            return []
        threads = [t for t in threading.enumerate() if t.daemon and t.is_alive() and t not in self._before]
        me = os.getpid()
        held = [h for h in hostos.holders([self.name], BOUND) if h.pid != me or h.how == hostos.WRITES]
        return [*(f"daemon thread {t.name}" for t in threads), *(str(h) for h in held)]

    def cleanup(self) -> None:
        left = self.leftovers()
        try:
            super().cleanup()
        except OSError:
            if not left:
                raise
        if left:
            raise AssertionError(f"the test left {len(left)} running in its folder {self.name}: {'; '.join(left)}. "
                                 "Stop each where the test or its kit starts it, before the test ends")
```

```python
# engine/tests/test_desk.py: Isolated.isolate, its first two lines (add `from tests import leftovers` to the imports)
    def isolate(self, case: unittest.TestCase) -> Path:
        tmp = leftovers.Folder()
        case.addCleanup(tmp.cleanup)
```

```python
# engine/tests/test_desk.py: Served.serve
    def serve(self, case: unittest.TestCase, settings: EngineSettings | None = None) -> None:
        """With `settings` fixed, else read from engine.toml at each request (as the desk does). What it starts it
        stops, in this order: the server, its serving thread, the desk (which ends every open live stream), then every
        request's thread (joined by server_close: no request is still running when the test's folders are removed)."""
        load = settings_mod.load if settings is None else (lambda: settings)
        self.desk = Desk(load_settings=load, github=repos.GitHub(background=False), background=False)
        self.server = make_server(self.desk, 0)
        self.server.daemon_threads = False  # server_close joins each request's thread
        self.port = self.server.server_port
        thread = threading.Thread(target=self.server.serve_forever, name="served-desk", daemon=True)
        thread.start()
        case.addCleanup(self.server.server_close)
        case.addCleanup(self.desk.close)
        case.addCleanup(thread.join)
        case.addCleanup(self.server.shutdown)
        self.cookie = ""
```

```python
# engine/tests/repo_fixture.py: make_repo's first lines (add `from tests import leftovers` to the imports)
    tmp = leftovers.Folder()
    case.addCleanup(tmp.cleanup)
    base = Path(tmp.name)
```

```python
# engine/tests/test_leftovers.py
"""The test kits' folder (tests/leftovers.py): what a test leaves running in it fails the test at teardown, named."""

from __future__ import annotations

import subprocess
import sys
import threading
import unittest
from pathlib import Path

from tests import leftovers


class FolderTest(unittest.TestCase):
    def test_a_folder_nothing_holds_is_removed(self):
        folder = leftovers.Folder()
        Path(folder.name, "done.txt").write_text("written and closed")
        ended = threading.Thread(target=lambda: None, daemon=True)
        ended.start()
        ended.join()
        folder.cleanup()
        self.assertFalse(Path(folder.name).exists())

    def test_a_daemon_thread_left_alive_fails_the_cleanup_named(self):
        folder = leftovers.Folder()
        stop = threading.Event()
        thread = threading.Thread(target=stop.wait, name="left-behind", daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(stop.set)
        with self.assertRaises(AssertionError) as said:
            folder.cleanup()
        self.assertIn("daemon thread left-behind", str(said.exception))
        self.assertFalse(Path(folder.name).exists())  # nothing held the folder itself: removed all the same

    def test_a_thread_running_before_the_folder_was_made_is_not_the_tests(self):
        stop = threading.Event()
        thread = threading.Thread(target=stop.wait, name="before", daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(stop.set)
        folder = leftovers.Folder()
        folder.cleanup()
        self.assertFalse(Path(folder.name).exists())

    def test_another_process_writing_in_the_folder_fails_the_cleanup_named(self):
        folder = leftovers.Folder()
        child = subprocess.Popen([sys.executable, "-c", "import sys; f = open(sys.argv[1], 'w'); print('open', flush=True); "
                                  "sys.stdin.read()", str(Path(folder.name, "objects.lock"))],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(child.wait)
        self.addCleanup(child.stdin.close)
        self.assertEqual(child.stdout.readline().strip(), "open")
        with self.assertRaises(AssertionError) as said:
            folder.cleanup()
        self.assertIn(f"(pid {child.pid}) writes", str(said.exception))
        self.assertIn("objects.lock", str(said.exception))

    def test_a_file_this_process_still_writes_is_named_and_one_it_reads_is_not(self):
        folder = leftovers.Folder()
        Path(folder.name, "read.txt").write_text("x")
        reading = open(Path(folder.name, "read.txt"))
        writing = open(Path(folder.name, "log.txt"), "w")
        self.addCleanup(reading.close)
        self.addCleanup(writing.close)
        with self.assertRaises(AssertionError) as said:
            folder.cleanup()
        self.assertIn("log.txt", str(said.exception))
        self.assertNotIn("read.txt", str(said.exception))


if __name__ == "__main__":
    unittest.main()
```

## Principles

- principles.reuse: The root-cause fix reuses the tests' own global git config, which `tests/isolation.py` already owns (`GIT_CONFIG_GLOBAL`). The check reuses unittest's cleanup order and `TemporaryDirectory`, as a subclass with the same API, so no caller of `isolate` or `make_repo` changes. The OS lookup is one more table in `hostos`, next to `MEMORY` and `BOOT_TIMES`. Weighed and rejected: a child-process listing, which misses a detached grandchild; CPython's `threading_helper`, which waits for threads.
- principles.a-flow: Test kits only. No behaviour a person tunes, and no flow or state change.
- principles.generic: Nothing names a project. `holders` covers both supported OSes through the existing hostos table pattern, and the git setting holds for any repo a test makes.
- principles.root-cause: Root cause: git's detached auto maintenance writes into a test's repo after the git command returns. The fix stops git starting it, for every git under test. The class is "a test ends while something it started still runs". The kit check names any leftover in the test that left it, on every run where it is still there. Served's own threads are joined, so the check cannot itself become a race. No retry and no sleep.
- principles.simple: Three parts, each for a stated case: the git setting (this incident), the folder check (the class the ask names), and Served joining its threads (needed so the check is not a new race). No suite repeat, no exception list, no new setting.
- principles.prior-art: CPython's regrtest reports "dangling threads" and processes left after a test, from a snapshot before and after: the snapshot is taken, its wait for threads to end is left. Go's goleak fails a test that leaves goroutines and names their stacks: failing in the test that leaked is taken, its ignore list is left (the daemon rule replaces it). pytest-threadleak does the same per test.
- principles.scales: A new kit that makes a folder uses `leftovers.Folder`. A new OS is one more `HOLDERS` entry, held by the every-OS table test.
- principles.a-setting: Nothing to tune. The git setting is fixed for tests by what tests need (no detached work), and the check has no threshold.
- principles.one-owner: The tests' git config stays owned by `tests/isolation.py`, the OS lookup by `hostos`, and the leftover rule by `engine/tests/leftovers.py`. The kits only use them.
- principles.one-pattern: No page.
- principles.decision-first: No page or report. The failure message leads with how many leftovers there are and names each one.
- principles.no-magic-values: The check reads state: threads alive, and the OS's own table of open files and working folders. It does not wait, poll or retry. The only timeout is the caller's bound on the OS query (`holders(folders, within)`): the kit passes the liveness bound as the factory ships it (`Shared().heartbeat_timeout_seconds`), never engine.toml, which a test may change. Tests wait on a child's "open" line, an event.
- principles.code-over-agent: No agent step. All of it is test code.

## Constraints & Verification

- Names: the module is `engine/tests/leftovers.py` and its class is `Folder`. The hostos parts are `Holder`, `holders`,
  `HOLDERS`, `WORKS_IN`, `WRITES` and `READS`. Engine tests import hostos as `from engine.factory import hostos`.
- Only hostos names an OS or `/proc` or `lsof`. `leftovers.py` stays OS-free.
- `Folder.cleanup` never waits, never retries and never calls `time.sleep`. It removes the folder once. A removal error
  is dropped only when leftovers were already named; without leftovers it is raised as before.
- Callers of `isolate` do not change: `Folder` keeps `TemporaryDirectory`'s `name` and `cleanup`. `make_repo` registers
  its folder's cleanup itself (at the review), so its callers drop their own.
- Do not add an exception list of thread names or commands to the check. When the stricter kit names a leftover in
  another test, stop it at its owner, as Served now joins its threads. If a fix needs more than a few lines, see Open
  Questions.
- macOS runs `lsof` once per folder at cleanup (a fraction of a second). Tests run on the machine only by name, and
  CI's Linux reads `/proc`.
- Error cases. A process that ends during the scan is skipped, and so is one the user may not read (it cannot hold this
  user's temp folder). A folder already removed (a second `cleanup`) reports nothing. A process holding the folder
  fails the test, naming its command, pid, how it holds the folder and the path.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `test_no_git_a_test_starts_leaves_its_maintenance_running` | `tests/test_isolation.py` | unit | A commit under the tests' environment, traced, starts no `git maintenance run`. Without the setting the trace shows it, so the test is red first. |
| 2 | `test_what_holds_a_folder_is_asked_of_the_os` | `tests/test_hostos.py` | integration (the host OS) | A child working in a folder and writing a file there, and this process reading one, are each named. A folder nothing holds gives none. |
| 3 | `test_every_os_is_in_every_table` | `tests/test_hostos.py` | unit | `HOLDERS` has every OS `MANAGERS` has. |
| 4 | `FolderTest` (8 tests) | `engine/tests/test_leftovers.py` | unit | A clean folder is removed. A daemon thread left alive is named. A thread from before the folder is not. Another process writing in the folder is named with its pid. This process's writer is named and its reader is not. At the review: a removal that fails with nothing left raises its own error; one that fails with something left raises only the AssertionError naming it; a second cleanup says nothing. |
| 4a | `test_lsof_fields_are_read_as_holders_on_every_os`, `test_reaped_returns_once_what_was_started_in_its_own_session_has_ended` | `tests/test_hostos.py` | unit | At the review: macOS's lsof fields read from sample output on any host; `reaped` joins what `spawn_detached` started. |
| 4b | `test_closing_the_hub_ends_a_view_of_no_key_too`, `test_a_view_asked_for_after_the_close_has_left_at_once` (`HubContract`), `test_a_stream_opened_after_the_hub_closed_ends_at_once`, `test_close_returns_once_every_read_behind_the_pages_has_ended`, `test_a_read_asked_for_after_close_starts_no_thread` | `runtime/factory_runtime/live/testing/conformance.py`, `runtime/tests/test_live_stream.py`, `engine/tests/test_desk.py` | unit | At the review: the hub's close ends every view and every later one; `Kept.close` shuts, then joins its reads; none starts after. |
| 5 | `ProductionTest`, `ProductionActionsTest`, `ConsoleTest` | `engine/tests/test_production.py` | integration (existing) | Pass under the stricter kits. |
| 6 | the `Served` users in `engine/tests/test_desk.py` and `engine/tests/test_live_desk.py` | existing | integration (existing) | Pass with request threads joined at `server_close` (proves no stream is left open past a test). |

Fixtures reused: `Isolated`, `Served` and `make_repo`, unchanged in their callers. The tests use a real child process
that waits on its stdin and is ended by closing it.

## Looks

```toml
[[look]]
id = "design-draws"
page = "/design"
```

## Implementation Checklist

1. [x] Change `tests/isolation.py` to write `[maintenance] auto = false` into the tests' global git config, with its comment.
2. [x] Add `test_no_git_a_test_starts_leaves_its_maintenance_running` to `tests/test_isolation.py`.
3. [x] Add `Holder`, `WORKS_IN`, `WRITES`, `READS`, `_under`, `_proc_fd`, `_proc_holders`, `_lsof_holders`, `HOLDERS` and `holders` to `plugins/factory/sfactory/hostos.py`, import `Iterable`, and list `HOLDERS` in its docstring.
4. [x] Add `HOLDERS` to `test_every_os_is_in_every_table` and add `test_what_holds_a_folder_is_asked_of_the_os` in `tests/test_hostos.py`.
5. [x] Create `engine/tests/leftovers.py` with `Folder`.
6. [x] Change `Isolated.isolate` in `engine/tests/test_desk.py` to make its folder with `leftovers.Folder`. Change `Served.serve` to set `daemon_threads = False`, name and join its serving thread, and register its stops in the order shown.
7. [x] Change `make_repo` in `engine/tests/repo_fixture.py` to make its folder with `leftovers.Folder`.
8. [x] Create `engine/tests/test_leftovers.py`.
9. [x] Run the tests named in Testing Approach and fix what they report. A leftover the kit names in an existing test is stopped at its owner.
10. [x] (build) Stop what the kit named at its owner: the live streams and executor threads above, the `desk-refresh` readers and deploy reaping threads joined in `engine/tests/test_desk.py`, and `engine/tests/test_live_desk.py` adjusted. Product code: no factory code removes a git folder right after a git command there (places read in the build's findings), so the git runner needed no option.

## Acceptance Criteria

- [ ] The Desk's design page still draws, with no console error, after `Desk.close` ends live streams and joins the executor (look:design-draws).
- [x] `tests/isolation.py` writes `maintenance.auto = false` into the tests' global git config, and a commit traced under it starts no `git maintenance run` (test 1).
- [x] `hostos.holders` names a process working in a folder, a file it writes there and a file this process reads there, on Linux from `/proc` and on macOS from `lsof`. `HOLDERS` covers every OS in `MANAGERS` (tests 2, 3).
- [x] `leftovers.Folder.cleanup` raises `AssertionError` naming each daemon thread started since the folder was made and still alive, each other process holding the folder, and each file under it this process still writes. It removes a folder nothing holds, without waiting or retrying (test 4; read the code: no sleep or loop around the removal).
- [x] `Isolated.isolate` and `make_repo` make their folders with `leftovers.Folder`, and no caller of `isolate` changes; `make_repo` registers its folder's cleanup as it makes it, so its callers drop their own (read the code; changed at the review, Open Questions).
- [x] `Served.serve` joins its serving thread and, through `server_close` with `daemon_threads = False`, every request thread before the folders are removed (read the code; tests 5, 6).
- [x] `ProductionTest` and the other `Served` and `make_repo` users named in Testing Approach pass under the stricter kits (tests 5, 6).
- [x] No `hostos` lookup (`/proc`, `lsof`) appears outside `plugins/factory/sfactory/hostos.py` (`factory os check`).

## Open Questions

- [x] What left a writer in `ProductionTest`'s folder? Decided: git's detached auto maintenance, started by `make_repo`'s commit and push. A probe found no thread or child alive at cleanup, and the trace shows the detached run and its `objects/maintenance.lock`.
- [ ] The ask wants `ProductionTest` run many times in a row in CI. No repeat of the suite exists in CI. Recommended: do not build one in this task, because the fix is proved by tests that fail on every run without it (test 1 fails red without the setting, and the kit tests fail without the check). A repeat is a separate mechanism; file it as a task if it is still wanted.
- [ ] The stricter kit may name leftovers in other tests that use `Isolated`, `Served` or `make_repo`. Recommended: stop each at its owner in this task, as Served now does, because naming them is the point of the task. If one needs a change to product code beyond a few lines (for example a live ticker that does not join its thread), file it as its own task and stop it in the test that starts it.
- [ ] The dev-server kit (`tests/devserver.py`, `local_env`) is listed in the ask. Recommended: leave it unchanged, because it is an `async with` environment that stops its server on exit and makes no test folder. It needs no check of its own.
- [ ] Who re-runs a red main on content already proven? Recommended: nobody new. CI control re-runs only a stuck or refused run, never a failed one. Task 891 (a check runs once per content) removes the case, and until then a person re-runs it.
- [ ] `Desk.report_self` starts a `desk-report` thread that `Desk.close` signals but does not join. No test starts it. Recommended: leave it to its owner. It is only a leftover in production, where the process ends after the Desk closes.
- [x] (build) Three `RoutesTest` tests in `engine/tests/test_live_desk.py` open a live stream (`/live`, `/api/v1/live`, the CLI's watch). With `daemon_threads = False`, `server_close` waits for each stream's request thread, and it hangs: the thread only notices that its client closed when it writes. The test's hub runs on a fake clock, so no beat is ever written. The test cannot stop the stream itself, because nothing in the Desk or the hub ends an open stream from the server side. Before this change those threads were daemons, left running after every one of these tests. Recommended: the Desk ends its streams when it closes. That means `Hub.close()` (every viewer leaves and is woken), a `left` mark on `Subscription` that ends the threaded binding's `_frames` loop, a `HubContract` case in `runtime/factory_runtime/live/testing/conformance.py`, `Desk.close` calling `hub.close()` first, and `Served` calling `desk.close` before `server_close`. That is about 15 lines of product code across runtime and engine, and four files beyond the Files table, so per the approved answer above it is a person's call. The alternative is a task of its own, with these three tests hanging until it lands. Decided (the person, at the build): build it here, no timeout and no daemon thread as a way out. Built in `runtime/factory_runtime/live/core/hub.py` (`Hub.close`, `Subscription.left`), `runtime/factory_runtime/live/bindings/threaded.py` (`_frames` ends once its view has left), `runtime/factory_runtime/live/testing/conformance.py` (`test_closing_the_hub_leaves_every_viewer_and_wakes_each`), `runtime/tests/test_live_stream.py` (`test_a_stream_waiting_for_its_next_frame_ends_when_the_hub_closes`), `engine/engine/desk/server.py` (`Desk.close` calls `hub.close()` first; it also joins its loop's executor threads, the `asyncio_0` leftover) and `Served` (the desk closes before `server_close`).
- [x] (build) `hostos._lsof_holders` takes its timeout from the liveness bound, which is read from engine.toml; `_proc_holders` reads no setting. So on macOS a folder's check fails in a test that left engine.toml broken. One test does that on purpose (`test_a_broken_engine_toml_is_said_once_in_one_sentence_naming_it`). Done: that test restores engine.toml at its end. Replaced at the review: `holders(folders, within)` takes its bound from the caller, the kit passes the shipped liveness bound, and the restore is gone.
- [x] (review, build attempt 2) The review's findings, each answered in the build's `answers.json`. Built: the hub keeps every open view (a keyless one too) and a closed state, so a request that subscribes after `Desk.close` gets a view that has left and its stream ends at once; `Kept` keeps the reads it starts and `Desk.close` waits for them (`Readings.close`), replacing the test's join by thread name; hostos keeps its reaping threads (`reaped()`), replacing the test's rebuilt deploy thread name; `make_repo` registers its folder's cleanup itself; lsof's output is read by `_lsof_fields`, tested on every OS. One extra `self.addCleanup(self.desk.close)` stays in `test_add_a_repo_needs_its_factory_toml_and_remove_lists_what_goes`: that test makes its repo after the Desk started, so the folder's removal comes before Served's stops whatever `make_repo` registers; a second `Desk.close` does nothing. Production effect, recommended and taken: `factory desk` stopped by a person now waits for the reads under way behind its pages before it exits, saying on stderr how many it waits for.
- [x] (review, build attempt 7) Two review findings: the wait for a deploy's end was written inside one test (`source_checkout`), and that copy left out `_end_of_running`'s check that the pid is still the deploy's once watched. Built, and recorded here because `plugins/factory/sfactory/enginedeploy.py` is not in the Files table: hostos now has `spawned_exit` (the exit of what `spawn_detached` started, watched only while the process is still it) and `spawned_ended` (waits for each start's exit, a unit's main process or a process in a session of its own, then `reaped`). `enginedeploy._end_of_running` and `source_checkout` use them instead of their own loops. Tests: `test_spawned_ended_waits_for_a_unit_and_a_session_of_its_own_alike` and `test_the_exit_of_a_start_counts_only_while_the_process_is_still_it` in `tests/test_hostos.py`. Recommended and taken: no product behaviour changes; `_end_of_running` waits on the same exit as before.
