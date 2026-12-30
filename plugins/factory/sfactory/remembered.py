"""An answer kept against the state it was read from (standard library only; no framework, no project).

A read that costs something (a process, a query, a parse) and is asked again and again is read once and kept with a
stamp: what a cheap probe of its source said when it was read. The next ask takes the stamp again; the same stamp, the
kept answer stands and nothing is read; another, it is read again. Nothing is timed and nothing is guessed: how long an
answer holds is how long its source stays as it was.

A stamp is whatever says the source has not changed, compared by equality: the stat of the files a tool reads
(`files`), a row's version, a table's change counter, a commit id. It is taken before the read, so a source that changes
while it is read is read again at the next ask. The same stamp is what a face answers "unchanged" from before it builds
anything (an HTTP validator).

The factory's own readers of a repository keep their answers this way (`gitfacts`).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Hashable
from pathlib import Path
from typing import Generic, TypeVar

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


class Remembered(Generic[K, V]):
    """Answers by key, each with the stamp of its source as it was read; shared by threads. Two threads that ask a
    key whose source just changed may both read it: each answer is true, and the later one is kept."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._kept: dict[K, tuple[Hashable, V]] = {}

    def ask(self, key: K, stamp: Callable[[], Hashable], read: Callable[[], V]) -> V:
        """The answer for `key`: the kept one while `stamp()` says what it said when that was read, else `read()`,
        kept with the stamp taken before it. A read that raises keeps nothing."""
        now = stamp()
        with self._lock:
            had = self._kept.get(key)
        if had is not None and had[0] == now:
            return had[1]
        answer = read()
        with self._lock:
            self._kept[key] = (now, answer)
        return answer

    def forget(self, key: K | None = None) -> None:
        """Drop the answer kept for `key`, or every answer: the next ask reads."""
        with self._lock:
            if key is None:
                self._kept.clear()
            else:
                self._kept.pop(key, None)

    def __len__(self) -> int:
        with self._lock:
            return len(self._kept)


def files(*paths: Path) -> tuple[tuple[int, int, int] | None, ...]:
    """The stamp of files a tool reads: for each, when it changed, its size and which file it is (a folder made again
    holds another file), or None while it is not there. A tool that replaces a file to change it, or writes it in
    place, moves this."""
    out: list[tuple[int, int, int] | None] = []
    for path in paths:
        try:
            st = path.stat()
            out.append((st.st_mtime_ns, st.st_size, st.st_ino))
        except OSError:
            out.append(None)
    return tuple(out)
