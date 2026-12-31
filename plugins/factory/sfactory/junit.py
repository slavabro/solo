"""Test reports in JUnit XML, as a project's test tool writes them (Pants' `[test] report`, pytest's `--junitxml`,
jest-junit, go-junit-report, Gradle, Maven Surefire): how many tests ran, failed and were skipped, and each failure
with its first line. The one reader of them. Standard library only; the files are the project's own tool's, and
expat refuses the entity expansions that would make one costly to read."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

SUITES = ("testsuites", "testsuite")  # the root element of a report, either form


@dataclass(frozen=True)
class Failed:
    test: str  # `classname.name`, as the report names the case
    says: str  # the first line of its failure or error message; "" when it gives none


@dataclass(frozen=True)
class Report:
    tests: int
    failed: int  # failures and errors alike: a test that did not pass
    skipped: int
    seconds: float  # the cases' own times, summed: not the clock of the run, which runs them side by side
    failures: tuple[Failed, ...]
    unread: tuple[str, ...]  # files under the folder that are not a report this reads: named, never counted as none


def read(folder: Path) -> Report | None:
    """Every `*.xml` under `folder`, summed; None when it holds none (the tool wrote no report, or ran no test)."""
    files = sorted(folder.rglob("*.xml")) if folder.is_dir() else []
    if not files:
        return None
    tests = failed = skipped = 0
    seconds = 0.0
    failures: list[Failed] = []
    unread: list[str] = []
    for path in files:
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError):
            unread.append(path.relative_to(folder).as_posix())
            continue
        if root.tag not in SUITES:
            unread.append(path.relative_to(folder).as_posix())
            continue
        for case in root.iter("testcase"):
            tests += 1
            seconds += _seconds(case.get("time"))
            bad = case.find("failure")
            if bad is None:
                bad = case.find("error")
            if bad is not None:
                failed += 1
                failures.append(Failed(_name(case), _first(bad.get("message") or bad.text or "")))
            elif case.find("skipped") is not None:
                skipped += 1
    return Report(tests, failed, skipped, seconds, tuple(failures), tuple(unread))


def _name(case: ET.Element) -> str:
    return ".".join(p for p in (case.get("classname", ""), case.get("name", "")) if p)


def _first(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def _seconds(raw: str | None) -> float:
    try:
        return max(float(raw or 0), 0.0)
    except ValueError:
        return 0.0
