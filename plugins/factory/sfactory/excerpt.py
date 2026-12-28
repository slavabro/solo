"""The part of a long output a reader is told, one owner for every one: a step's failed command, a stopped agent's
commands, a failed CI log, what support reads about a case. The lines that name a failure come first, then the end
(where a run says how it ended); a note says how much there was and where the whole is. How many lines is the
project's `[logs] excerpt_lines` (.factory.toml): an output that fits is told whole, with no note."""

from __future__ import annotations

import re

# A line that names what failed, in the words of the tools that print it (each one's own output format):
# source: unittest ("FAIL: test_x (mod.Class)", "ERROR: ..."), pytest's short summary ("FAILED path::test - why"),
# go test ("--- FAIL: TestX"), cargo test and unittest -v ("test x ... FAILED"), jest/vitest ("● Suite › test",
# "✕ test", "FAIL path"), mypy/gcc/tsc ("path:line: error: ..."), GitHub Actions ("##[error]...").
FAILURE_LINE = re.compile(r"(?:^|\s)(?:FAIL|ERROR|FAILED):? \S|--- FAIL: |\.\.\. (?:FAIL|FAILED|ERROR)\s*$"
                          r"|^\s*[●✕×] \S|:\d+(?::\d+)?:? error\b|##\[error\]")
GAP = "…"  # between the lines that name a failure and the end

# A line of a failed command's output that names a problem, and one that only counts none: what `cause_line` and
# `failure_lines` pick a command's own words with (a step's check, a script step; endingsources quotes them).
CAUSE = re.compile(r"error|cannot|can't|not found|no such|no rule|failed|\bfail\b|refused|denied|missing|not permitted", re.I)
NOT_A_CAUSE = re.compile(r"\b0 (failed|errors?)\b|\b(failed|errors?)[:=] ?0\b", re.I)  # "2 passed; 0 failed" names no problem


def cause_line(tail: list[str]) -> str:
    """The line of a command's output that says why it failed: the first of the last forty that names a problem, with
    the last line after it when that is another (what the command ended on); else the last line."""
    text = [line.strip() for line in tail[-40:] if line.strip()]
    if not text:
        return ""
    cause = next((line for line in text if CAUSE.search(line) and not NOT_A_CAUSE.search(line)), text[-1])
    return cause if cause == text[-1] else f"{cause} | ... | {text[-1]}"


def failure_lines(output: str) -> list[str]:
    """What a person needs of a failed command's whole output: the first line that names a problem, then the line it
    ended on (a test run's verdict) when that is another. A view: the whole output stays in its file."""
    text = [line.strip() for line in output.splitlines() if line.strip()]
    first = next((line for line in text if CAUSE.search(line) and not NOT_A_CAUSE.search(line)), "")
    return [line for line in dict.fromkeys([first, text[-1] if text else ""]) if line]


def excerpt(text: str, lines: int, whole: str = "") -> str:
    """At most `lines` lines of `text`: every line that names a failure (the first ones, when they are more), then the
    last lines in the room left; `whole` is where the reader finds all of it (a path, a link)."""
    every = text.splitlines()
    if len(every) <= lines:
        return text
    named = [i for i, line in enumerate(every) if FAILURE_LINE.search(line)]
    where = f"; whole: {whole}" if whole else ""
    if not named:
        return "\n".join([f"(last {lines} of {len(every)} lines{where})", *every[-lines:]])
    if len(named) >= lines:
        note = f"({lines} of {len(every)} lines: the first {lines} of the {len(named)} that name a failure{where})"
        return "\n".join([note, *(every[i] for i in named[:lines])])
    picked, last = set(named), []
    for i in range(len(every) - 1, -1, -1):  # the end, a line at a time, in the room the named ones leave
        if len(picked) == lines:
            break
        if i not in picked:
            picked.add(i)
            last.append(i)
    start = min(last)
    note = f"({lines} of {len(every)} lines: the {len(named)} that name a failure, then the last {len(last)}{where})"
    head = [every[i] for i in named if i < start]
    gap = [GAP] if head else []
    return "\n".join([note, *head, *gap, *(every[i] for i in range(start, len(every)) if i in picked)])
