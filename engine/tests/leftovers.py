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
