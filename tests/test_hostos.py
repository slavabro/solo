"""sfactory/hostos.py: the one owner of what differs between operating systems. Every OS it knows passes the same
contract (a service written, started, read back, stopped; a notification; keeping awake; memory), so a new OS is one
entry in each table and nothing else changes."""

from __future__ import annotations

import ast
import io
import os
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import hostos, pin  # noqa: E402
from sfactory import engine as install  # noqa: E402

BOUND = float(install.Shared().heartbeat_timeout_seconds)  # how long the OS may take to answer: the shipped bound

SVC = hostos.Service(
    label="com.example.job", description="an example job", argv=["/opt/my tools/run", "--x", "50%"],
    cwd=Path("/srv/my job"), log=Path("/tmp/job %d.log"), env={"PATH": "/usr/bin", "A": 'quote " and space'},
    restart=hostos.Restart.ON_FAILURE, stop_timeout=40, stop_main_only=True,
)  # fmt: skip


class Recorded:
    def __init__(self, codes=None):
        self.calls, self.codes = [], codes or {}

    def __call__(self, argv):
        self.calls.append(argv)
        for prefix, code in self.codes.items():
            if tuple(argv[: len(prefix)]) == prefix:
                return code, "said no"
        return 0, ""


class Watches:
    """`hostos.watch_exit` as it is, each step of each watch also put on `seen` as it happens: ("watches", pid) once
    registered, ("waits", pid) as its wait starts, ("ended", pid, what it said) as the wait returns, ("closed", pid).
    A test follows a wait by these events, never by giving it time; `made` holds each watch by its pid."""

    def __init__(self) -> None:
        self.seen: queue.Queue[tuple] = queue.Queue()
        self.made: dict[int, hostos.Exit] = {}
        self._real = hostos.watch_exit
        self._patch = mock.patch.object(hostos, "watch_exit", self._watch)

    def __enter__(self) -> Watches:
        self._patch.start()
        return self

    def __exit__(self, *exc) -> None:
        self._patch.stop()

    def _watch(self, pid: int) -> hostos.Exit | None:
        real = self._real(pid)
        if real is None:
            return None

        def wait(within: float | None) -> bool:
            self.seen.put(("waits", pid))
            ended = real._wait(within)
            self.seen.put(("ended", pid, ended))
            return ended

        def close() -> None:
            self.seen.put(("closed", pid))
            real.close()

        self.seen.put(("watches", pid))
        self.made[pid] = hostos.Exit(wait, close)
        return self.made[pid]


class Until(unittest.TestCase):
    """An answer no event gives, asked again at the pace a person waiting on it never notices."""

    def test_it_asks_again_at_its_pace_until_yes_or_the_deadline(self):
        now, slept = [0.0], []

        def sleep(s: float) -> None:
            slept.append(s)
            now[0] += s
        answers = iter([False, False, True])
        self.assertTrue(hostos.until(None, lambda: next(answers), lambda: now[0], sleep))
        self.assertEqual(slept, [hostos.PACE, hostos.PACE])
        self.assertLess(hostos.PACE, 0.5)  # quicker than the half second it was: a wait ends sooner
        slept.clear()
        self.assertFalse(hostos.until(3 * hostos.PACE, lambda: False, lambda: len(slept) * hostos.PACE, slept.append))
        self.assertEqual(len(slept), 3)


class EveryOsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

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
        self.addCleanup(child.stdout.close)
        self.addCleanup(child.stdin.close)
        self.assertEqual(child.stdout.readline().strip(), "open")  # its file is open: an event, never a wait
        with open(folder / "read.txt") as reading:
            held = {(h.pid, h.how, Path(h.path).name) for h in hostos.holders([folder], BOUND)}
        self.assertLessEqual({(child.pid, hostos.WORKS_IN, "held"), (child.pid, hostos.WRITES, "log.txt"),
                              (os.getpid(), hostos.READS, "read.txt")}, held)
        self.assertEqual(hostos.holders([self.tmp / "nothing-here"], BOUND), [])

    def test_lsof_fields_are_read_as_holders_on_every_os(self):
        """macOS's entry, fed lsof's -F output on any host: the working folder, w and u write, r reads, a name outside
        the folders is left out, and each file is its own process's."""
        out = "\n".join(["p101", "cgit", "fcwd", "a ", "n/work/repo", "f3", "aw", "n/work/repo/.git/objects/maintenance.lock",
                         "f4", "ar", "n/etc/hosts", "p202", "cpython3", "f5", "au", "n/work/repo/log.txt", "f6", "ar",
                         "n/work/repo/read.txt", "f7", "ar", "n/work/repository/other.txt"]) + "\n"
        self.assertEqual(hostos._lsof_fields(out, ("/work/repo",)), [
            hostos.Holder(101, "git", "/work/repo", hostos.WORKS_IN),
            hostos.Holder(101, "git", "/work/repo/.git/objects/maintenance.lock", hostos.WRITES),
            hostos.Holder(202, "python3", "/work/repo/log.txt", hostos.WRITES),
            hostos.Holder(202, "python3", "/work/repo/read.txt", hostos.READS)])
        self.assertEqual(hostos._lsof_fields("", ("/work/repo",)), [])

    def test_what_is_started_detached_is_asked_after_by_its_own_process_and_its_end_is_an_event(self):
        """No time says whether a detached start still runs: its process (with the machine's boot, so a pid a reboot
        handed on is not it) or its unit; and waiting for it is waiting for its exit, which the OS reports."""
        self.assertEqual(set(hostos.BOOT_TIMES), set(hostos.MANAGERS))
        self.assertEqual(set(hostos.EXIT_WATCHES), set(hostos.MANAGERS))
        self.assertGreater(hostos.boot_time(), 0)
        log = self.tmp / "d.log"
        with mock.patch.object(hostos, "manager", lambda: None):  # a session of its own
            spawned = hostos.spawn_detached("x", ["sh", "-c", "exec sleep 60"], self.tmp, log, {})
        self.assertTrue(spawned.how.startswith("its own session"))
        self.assertEqual(hostos.Spawned.from_json(spawned.to_json()), spawned)
        self.assertEqual(hostos.spawned_pid(spawned), spawned.pid)
        self.assertEqual(hostos.spawned_pid(hostos.Spawned("x", spawned.pid, boot=spawned.boot - 1)), 0)  # rebooted since
        self.assertEqual(hostos.spawned_pid(hostos.Spawned("")), 0)  # nothing recorded: nothing runs
        watch = hostos.watch_exit(spawned.pid)
        assert watch is not None
        self.assertFalse(hostos.watch_exit(spawned.pid).wait(0.2))  # type: ignore[union-attr]  # not yet, within that
        ended = threading.Thread(target=watch.wait)
        ended.start()
        ended.join(0.3)
        self.assertTrue(ended.is_alive())  # it runs: no answer yet, and no look again either
        os.kill(spawned.pid, 15)
        ended.join(10)
        self.assertFalse(ended.is_alive())
        for _ in range(100):  # reaped by the starter's thread
            if not hostos.spawned_pid(spawned):
                break
            threading.Event().wait(0.05)
        self.assertEqual(hostos.spawned_pid(spawned), 0)
        self.assertIsNone(hostos.watch_exit(spawned.pid))  # gone: nothing to wait for

    def test_reaped_returns_once_what_was_started_in_its_own_session_has_ended(self):
        """A test that starts a detached process waits with `reaped` for it to end and be reaped, its reaping thread
        joined by the one that started it; with nothing left it returns at once."""
        others = set(threading.enumerate())
        with mock.patch.object(hostos, "manager", lambda: None):  # a session of its own
            spawned = hostos.spawn_detached("y", ["sh", "-c", "exec sleep 60"], self.tmp, self.tmp / "y.log", {})
        reapers = set(threading.enumerate()) - others
        os.kill(spawned.pid, signal.SIGTERM)
        hostos.reaped()
        self.assertTrue(reapers and not any(t.is_alive() for t in reapers))
        with self.assertRaises(ChildProcessError):  # reaped: nothing of it is left to wait for
            os.waitpid(spawned.pid, os.WNOHANG)
        hostos.reaped()

    def test_spawned_ended_waits_for_a_unit_and_a_session_of_its_own_alike(self):
        """What a test that starts something detached waits for before its folders go: each start's process has
        exited, a unit's main process (the service manager's to reap) as much as one in a session of its own, whose
        reaping thread is then joined. Nothing timed: it returns on the exits, and at once when nothing runs."""
        unit_child = subprocess.Popen(["sh", "-c", "exec sleep 60"])
        self.addCleanup(unit_child.wait)
        self.addCleanup(unit_child.kill)
        unit_manager = mock.Mock(main_pid=lambda unit, run: unit_child.pid if unit_child.poll() is None else 0)
        others = set(threading.enumerate())
        with mock.patch.object(hostos, "manager", lambda: None):  # a session of its own
            own = hostos.spawn_detached("z", ["sh", "-c", "exec sleep 60"], self.tmp, self.tmp / "z.log", {})
        reapers = set(threading.enumerate()) - others
        unit = hostos.Spawned("systemd unit u", unit="u")
        watches = Watches()

        def next_seen(count: int) -> list[tuple]:
            return [watches.seen.get(timeout=BOUND) for _ in range(count)]

        with mock.patch.object(hostos, "manager", lambda: unit_manager), watches:
            waiting = threading.Thread(target=hostos.spawned_ended, args=(unit, own))
            waiting.start()
            self.assertEqual(next_seen(2), [("watches", unit_child.pid), ("waits", unit_child.pid)])  # the unit first
            unit_child.terminate()
            self.assertEqual(next_seen(4), [("ended", unit_child.pid, True), ("closed", unit_child.pid),  # its exit,
                                            ("watches", own.pid), ("waits", own.pid)])  # then the other, still running
            os.kill(own.pid, signal.SIGTERM)
            self.assertEqual(next_seen(2), [("ended", own.pid, True), ("closed", own.pid)])  # then the other's exit
            waiting.join(BOUND)
            self.assertFalse(waiting.is_alive())
            self.assertFalse(any(t.is_alive() for t in reapers))  # reaped, its thread joined
            self.assertEqual((hostos.spawned_pid(unit), hostos.spawned_pid(own)), (0, 0))
            hostos.spawned_ended(unit, own, hostos.Spawned(""))  # nothing runs: at once
            self.assertTrue(watches.seen.empty())  # and nothing was watched for it

    def test_the_exit_of_a_start_counts_only_while_the_process_is_still_it(self):
        """`spawned_exit` asks again once the watch is registered: a unit whose main process moved on in between is
        watched at the process it moved to, never at the one it left (whose pid another process may take)."""
        first, then = (subprocess.Popen(["sh", "-c", "exec sleep 60"]) for _ in range(2))
        for child in (first, then):
            self.addCleanup(child.wait)
            self.addCleanup(child.kill)
        answers = iter([first.pid, then.pid, then.pid, then.pid])  # moved between the look and the watch
        moving = mock.Mock(main_pid=lambda unit, run: next(answers, 0))
        watches = Watches()
        with mock.patch.object(hostos, "manager", lambda: moving), watches:
            watch = hostos.spawned_exit(hostos.Spawned("systemd unit u", unit="u"))
            self.assertEqual([watches.seen.get_nowait() for _ in range(3)],  # the one it left, let go
                             [("watches", first.pid), ("closed", first.pid), ("watches", then.pid)])
            self.assertTrue(watches.seen.empty())
            self.assertIs(watch, watches.made[then.pid])  # watched at the process it moved to, not the one it left
            then.kill()
            assert watch is not None
            self.assertTrue(watch.wait(BOUND))  # the exit of the one it moved to
        with mock.patch.object(hostos, "manager", lambda: mock.Mock(main_pid=lambda unit, run: 0)):
            self.assertIsNone(hostos.spawned_exit(hostos.Spawned("systemd unit u", unit="u")))  # ended: nothing

    def test_every_os_that_finds_tools_knows_where_a_browser_lives(self):
        for os_name in hostos.TOOL_DIRS:
            with self.subTest(os_name):
                self.assertTrue(hostos.BROWSERS.get(os_name))

    def test_a_browser_is_the_override_else_the_first_of_this_os_that_exists(self):
        folder = self.tmp / "apps"
        folder.mkdir()
        first, second = folder / "sf-browser-a", folder / "sf-browser-b"
        for exe in (first, second):
            exe.write_text("#!/bin/sh\n")
            exe.chmod(0o755)
        plain = folder / "sf-not-executable"
        plain.write_text("")
        table = {"testos": [str(plain), "sf-no-such-browser", "sf-browser-b", str(first)]}
        with mock.patch.object(hostos, "PLATFORM", "testos"), mock.patch.object(hostos, "BROWSERS", table), \
                mock.patch.object(hostos, "TOOL_DIRS", {}), mock.patch.dict(os.environ, {"PATH": str(folder)}):
            self.assertEqual(hostos.find_browser(), str(second))  # a non-executable path and a missing command skipped
            self.assertEqual(hostos.find_browser(str(first)), str(first))  # the override wins
            self.assertEqual(hostos.find_browser("sf-browser-a"), str(first))  # an override command, on PATH
            self.assertIsNone(hostos.find_browser(str(plain)))  # an absolute path must be executable
            self.assertIsNone(hostos.find_browser("sf-no-such-browser"))  # the override alone is tried
        with mock.patch.object(hostos, "PLATFORM", "plan9"):
            self.assertIsNone(hostos.find_browser())

    def test_a_service_is_written_under_its_label_and_read_back(self):
        for os_name, sm in hostos.MANAGERS.items():
            with self.subTest(os_name):
                files = sm.render(SVC)
                self.assertTrue(files)
                for name in files:
                    self.assertTrue(name.startswith(SVC.label) and Path(name).suffix in sm.suffixes, name)
                folder = sm.folder(self.tmp / os_name)
                folder.mkdir(parents=True)
                for name, content in files.items():
                    (folder / name).write_bytes(content)
                self.assertEqual(sm.env(SVC.label, folder), SVC.env)  # what it runs with, read back exactly
                self.assertEqual(sm.env("com.example.none", folder), {})

    def test_start_says_why_it_failed_and_stop_reaches_each_of_its_files(self):
        for os_name, sm in hostos.MANAGERS.items():
            with self.subTest(os_name), mock.patch.object(hostos.time, "sleep", lambda s: None):
                gone = Recorded({("launchctl", "print"): 113})
                self.assertEqual(sm.start(SVC.label, self.tmp, gone), "")
                failing = Recorded({("launchctl", "print"): 113, ("launchctl", "bootstrap"): 37,
                                    ("systemctl", "--user", "restart"): 1})  # fmt: skip
                self.assertIn("said no", sm.start(SVC.label, self.tmp, failing))
                for suffix in sm.suffixes:
                    self.assertTrue(any(SVC.label in " ".join(c) for c in sm.stop_commands(SVC.label, suffix)))

    def test_install_writes_starts_and_leaves_an_unchanged_one_alone(self):
        for os_name, sm in hostos.MANAGERS.items():
            with self.subTest(os_name), mock.patch.object(hostos, "PLATFORM", os_name), \
                    mock.patch.object(hostos.shutil, "which", lambda t: "/bin/" + t), \
                    mock.patch.object(hostos, "_home", lambda: self.tmp / os_name), \
                    mock.patch.object(hostos.time, "sleep", lambda s: None):
                run = Recorded({("launchctl", "print"): 113})
                svc = hostos.Service("com.example.x", "x", ["x"], self.tmp, self.tmp / "logs" / "x.log")
                self.assertEqual(hostos.install(svc, run), f"{sm.name} com.example.x")
                self.assertTrue(hostos.installed("com.example."))
                running = Recorded()
                self.assertIsNone(hostos.install(svc, running, unchanged_ok=True))
                self.assertEqual(hostos.remove("com.example.x", Recorded()), f"stopped {sm.name} com.example.x")
                self.assertEqual(hostos.installed("com.example."), [])

    def test_a_tool_is_found_on_path_else_in_this_os_app_folders(self):
        for os_name in hostos.TOOL_DIRS:
            home = self.tmp / os_name
            first = hostos.TOOL_DIRS[os_name][0]
            folder = home / first[2:] if first.startswith("~/") else self.tmp / "apps" / os_name
            folder.mkdir(parents=True)
            tool = folder / "sf-demo-tool"
            tool.write_text("#!/bin/sh\n")
            tool.chmod(0o755)
            dirs = {os_name: [str(folder) if not first.startswith("~/") else first]}
            with self.subTest(os_name), mock.patch.object(hostos, "PLATFORM", os_name), \
                    mock.patch.object(hostos, "_home", lambda home=home: home), \
                    mock.patch.object(hostos, "TOOL_DIRS", dirs), mock.patch.dict(os.environ, {"PATH": "/nonexistent"}):
                self.assertEqual(hostos.find_tool("sf-demo-tool"), str(tool))
                self.assertIsNone(hostos.find_tool("sf-no-such-tool"))
                self.assertEqual(hostos.find_tool("sh"), shutil.which("sh", path="/nonexistent") or None)  # PATH is empty
            with self.subTest(os_name, on="path"), mock.patch.dict(os.environ, {"PATH": str(folder)}):
                self.assertEqual(hostos.find_tool("sf-demo-tool"), str(tool))

    def test_an_os_it_does_not_know_says_so_in_words(self):
        with mock.patch.object(hostos, "PLATFORM", "plan9"):
            self.assertIsNone(hostos.manager())
            with self.assertRaises(RuntimeError) as caught:
                hostos.install(SVC, Recorded())
            self.assertIn("plan9", str(caught.exception))
            self.assertIsNone(hostos.keep_awake(1))
            self.assertEqual(hostos.sleeps_anyway(Recorded()), "")
            self.assertIsNone(hostos.memory_bytes())
            with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                self.assertFalse(hostos.notify("Title", "words"))
            self.assertEqual(out.getvalue().strip(), "Title: words")

    def test_a_notification_runs_this_os_tool_or_is_printed(self):
        for os_name in hostos.NOTIFIERS:
            with self.subTest(os_name), mock.patch.object(hostos, "PLATFORM", os_name), \
                    mock.patch.object(hostos.shutil, "which", lambda t: "/bin/" + t):
                run = Recorded()
                self.assertTrue(hostos.notify('A "title"', "done", run))
                (call,) = run.calls
                self.assertEqual(call, hostos.NOTIFIERS[os_name]('A "title"', "done"))
                self.assertIn("done", " ".join(call))
                with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                    self.assertFalse(hostos.notify("T", "m", Recorded({(call[0],): 1})))  # it failed: printed
                self.assertIn("T: m", out.getvalue())

    def test_a_hold_only_holds_and_waking_a_mac_from_a_dark_wake_is_asked_for_apart(self):
        for os_name in hostos.KEEP_AWAKE:
            with self.subTest(os_name), mock.patch.object(hostos, "PLATFORM", os_name), \
                    mock.patch.object(hostos.shutil, "which", lambda t: "/bin/" + t):
                isolation.STARTED.clear()  # what a test asks hostos to start is recorded, never started
                hostos.keep_awake(42)
                self.assertEqual(isolation.STARTED, [hostos.KEEP_AWAKE[os_name](42)])  # no wake: the display stays off
                isolation.STARTED.clear()
                hostos.wake_up()
                wake = hostos.WAKE_UP[os_name]
                self.assertEqual(isolation.STARTED, [wake] if wake else [])
        # macOS: -u ends a dark wake; -s holds through one (AC), -i holds off idle sleep from a full wake
        self.assertEqual(hostos.WAKE_UP["darwin"][:2], ["caffeinate", "-u"])
        self.assertEqual(hostos.KEEP_AWAKE["darwin"](42), ["caffeinate", "-s", "-i", "-w", "42"])
        self.assertIsNone(hostos.WAKE_UP["linux"])  # a Linux machine that runs code is awake
        self.assertIn("--what=idle:sleep", hostos.KEEP_AWAKE["linux"](42))

    def test_on_battery_a_mac_says_a_hold_may_not_hold_and_on_ac_says_nothing(self):
        ac = "Now drawing from 'AC Power'\n -InternalBattery-0 (id=1)\t80%; AC attached; not charging present: true"
        battery = "Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1)\t55%; discharging; 4:10 remaining"
        with mock.patch.object(hostos, "PLATFORM", "darwin"):
            for said, expected in ((ac, False), (battery, True), ("pmset: no such thing", False)):
                asked = []
                with self.subTest(said[:30]):
                    words = hostos.sleeps_anyway(lambda argv: (asked.append(argv), (0, said))[1])
                    self.assertEqual(asked, [["pmset", "-g", "batt"]])
                    self.assertEqual("on battery" in words, expected)
                    self.assertEqual(bool(words), expected)
        with mock.patch.object(hostos, "PLATFORM", "linux"):  # systemd-inhibit holds on battery too
            run = Recorded()
            self.assertEqual(hostos.sleeps_anyway(run), "")
            self.assertEqual(run.calls, [])

    def test_each_os_reads_its_own_record_of_the_last_sleep_and_one_with_none_says_so(self):
        darwin = hostos.SLEEP_RECORD["darwin"]
        said = ("{ sec = 1798142167, usec = 730408 } Thu Dec 24 21:56:07 2026\n"
                "{ sec = 1798142409, usec = 852315 } Thu Dec 24 22:00:09 2026")
        asked: list[list[str]] = []
        got = darwin(lambda argv: (asked.append(argv), (0, said))[1])
        self.assertEqual(asked, [["sysctl", "-n", "kern.sleeptime", "kern.waketime"]])
        self.assertEqual((got.began, got.ended), (1798142167.730408, 1798142409.852315))
        self.assertEqual(darwin(lambda argv: (0, said)).mark, got.mark)  # one sleep, one mark, whoever reads it
        never = "{ sec = 0, usec = 0 } Thu Jan  1 01:00:00 1970\n{ sec = 0, usec = 0 } Thu Jan  1 01:00:00 1970"
        self.assertIsNone(darwin(lambda argv: (0, never)))  # no sleep since boot
        self.assertIsNone(darwin(lambda argv: (1, "unknown oid")))
        linux = hostos.SLEEP_RECORD["linux"]
        self.assertEqual(linux(lambda argv: (0, "b00t\n3")), hostos.LastSleep("b00t:3"))  # a count: no times kept
        self.assertIsNone(linux(lambda argv: (0, "b00t\n0")))
        self.assertIsNone(linux(lambda argv: (1, "No such file or directory")))
        with mock.patch.object(hostos, "PLATFORM", "plan9"):
            self.assertFalse(isolation._real_knows_sleep())
            self.assertIsNone(isolation._real_last_sleep(Recorded()))  # unknown: never guessed from clocks

    def test_a_running_job_is_left_running_when_asked_not_to_restart_it(self):
        run = Recorded()
        hostos.Systemd().start("com.example.w", self.tmp, run, restart=False)
        self.assertEqual(run.calls[-1], ["systemctl", "--user", "start", "com.example.w.service"])  # no-op if running
        run = Recorded()
        hostos.Systemd().start("com.example.w", self.tmp, run)
        self.assertEqual(run.calls[-1], ["systemctl", "--user", "restart", "com.example.w.service"])

    def test_opening_uses_this_os_opener_and_says_when_there_is_none(self):
        for os_name, opener in hostos.OPENERS.items():
            with self.subTest(os_name), mock.patch.object(hostos, "PLATFORM", os_name), \
                    mock.patch.object(hostos.shutil, "which", lambda t: "/bin/" + t):
                run = Recorded()
                self.assertTrue(hostos.open_target("https://x", run))
                self.assertEqual(run.calls, [[*opener, "https://x"]])
                self.assertFalse(hostos.open_target("https://x", Recorded({(opener[0],): 1})))
        with mock.patch.object(hostos.shutil, "which", lambda t: None):
            self.assertFalse(hostos.open_target("https://x", Recorded()))  # no desktop: never a terminal browser

    def test_a_terminal_runs_the_line_in_a_new_window_of_this_os_or_says_it_cannot(self):
        line = 'cd \'/my work\' && say "hi" \\ there'
        for os_name, terminal in hostos.TERMINALS.items():
            with self.subTest(os_name), mock.patch.object(hostos, "PLATFORM", os_name), \
                    mock.patch.object(hostos.shutil, "which", lambda t: "/bin/" + t):
                run = Recorded()
                self.assertTrue(hostos.open_terminal(line, run))
                self.assertEqual(run.calls, [terminal.argv(line)])
                self.assertFalse(hostos.open_terminal(line, Recorded({(terminal.argv(line)[0],): 1})))  # it failed
            with self.subTest(os_name, tool="missing"), mock.patch.object(hostos, "PLATFORM", os_name), \
                    mock.patch.object(hostos.shutil, "which", lambda t: None):
                run = Recorded()
                self.assertFalse(hostos.open_terminal(line, run))
                self.assertEqual(run.calls, [])
        with mock.patch.object(hostos, "PLATFORM", "plan9"):
            self.assertFalse(hostos.open_terminal(line, Recorded()))

    def test_a_quote_or_backslash_in_the_line_reaches_the_shell_as_it_was(self):
        line = 'cd \'/my work\' && say "hi" \\ there'
        script = hostos.TERMINALS["darwin"].argv(line)[2]
        # AppleScript's string: every backslash and quote escaped, so it ends where the line ends
        self.assertEqual(script, 'tell application "Terminal" to do script "cd \'/my work\' && say \\"hi\\" \\\\ there"')
        self.assertEqual(hostos.TERMINALS["linux"].argv(line)[-3:], ["sh", "-c", line])

    def test_a_window_is_open_once_its_line_runs_and_one_that_fails_at_once_is_reported(self):
        """No settling time: the line says it ran (a pipe it opens), or the window's command ends and says how."""
        pid_file = self.tmp / "pid"

        def opened(argv) -> bool:
            with mock.patch.dict(hostos.TERMINALS, {hostos.PLATFORM: hostos.Terminal(argv, window=True)}), \
                    mock.patch.object(hostos.shutil, "which", lambda t: "/bin/" + t):
                return hostos.open_terminal(f'echo $$ > "{pid_file}"')

        started = time.monotonic()
        self.assertTrue(opened(lambda line: ["sh", "-c", f"{line}; exec sleep 30"]))  # the window stays: it ran
        self.assertLess(time.monotonic() - started, 10)
        os.kill(int(pid_file.read_text()), signal.SIGTERM)
        self.assertFalse(opened(lambda line: ["sh", "-c", "exit 3"]))  # ended at once, failed, its line never ran
        self.assertTrue(opened(lambda line: ["true"]))  # handed on: the command ended well
        self.assertFalse(opened(lambda line: [str(self.tmp / "no-such-program")]))

    def test_nothing_it_starts_carries_the_pin_to_this_trees_factory_code(self):
        """An OS tool is never factory code, and an app the OS starts for one (a terminal) keeps its environment for
        every window opened in it later, long after the build the pin names is retired (hostos.own_env)."""
        said = self.tmp / "said"
        os.mkfifo(said)  # the window's line writes here and this reads to its end: no settling time
        window = hostos.Terminal(lambda line: ["sh", "-c", line], window=True)
        with mock.patch.dict(os.environ, {pin.VAR: str(self.tmp / "a-build-long-retired")}), \
                mock.patch.dict(hostos.TERMINALS, {hostos.PLATFORM: window}), \
                mock.patch.object(hostos.shutil, "which", lambda t: "/bin/" + t):
            self.assertEqual(hostos.run_here(["printenv", pin.VAR])[0], 1)  # printenv: 1 for a name that is not set
            self.assertEqual(hostos.run_here(["printenv", "PATH"])[0], 0)  # the rest of the environment is there
            self.assertTrue(hostos.open_terminal(f'{{ printenv {pin.VAR}; echo end; }} > "{said}"'))
            self.assertEqual(said.read_text(), "end\n")

    def test_every_process_it_starts_says_which_environment_it_runs_with(self):
        """A start added later cannot leave the pin in by saying nothing: each names `own_env()`, or its caller's
        (spawn_detached, which runs the code its caller names)."""
        tree = ast.parse(Path(hostos.__file__).read_text())
        starts = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                  and isinstance(n.func.value, ast.Name) and n.func.value.id == "subprocess"]
        self.assertTrue(starts)
        silent = [f"line {n.lineno}: subprocess.{n.func.attr}" for n in starts  # type: ignore[attr-defined]
                  if "env" not in {k.arg for k in n.keywords}]
        self.assertEqual(silent, [], "pass env=own_env()")

    @unittest.skipIf(isolation.IN_A_RUN, "a flow step's box refuses reading the machine's memory size")
    def test_this_machine_reads_its_own_size_and_name(self):
        self.assertTrue(hostos.system())
        self.assertTrue(hostos.hostname())
        if hostos.PLATFORM in hostos.MEMORY:
            self.assertGreater(hostos.memory_bytes() or 0, 0)


if __name__ == "__main__":
    unittest.main()
