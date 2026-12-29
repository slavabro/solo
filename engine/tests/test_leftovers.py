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
        self.addCleanup(child.stdout.close)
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
