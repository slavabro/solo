"""`factory live check`: every page that shows data stays current through the live module, so no page code polls on
its own timer or opens a stream of its own (engineering rules §6, docs/designs/modules.md, the live module). It reads
`[live]` in .factory.toml:

    [live]
    pages = ["engine/engine/desk/*.py", "frontend/**/*.js"]     # the page code (globs) the check reads
    [live.exempt]                                               # a file that may, each with why
    "frontend/chat/stream.js" = "the chat reply stream: a reply, not a read"

and fails on a file of `pages` that names a self-timed poll (`setInterval`, `setTimeout` that calls `fetch`, a
`refetchInterval`) or opens a stream (`EventSource`, `WebSocket`, `text/event-stream`, `EventSourceResponse`). The
module's own client is not page code and is never in `pages`. A repo with no `[live]` section is not checked."""

from __future__ import annotations

import fnmatch
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

KEYS = ("pages", "exempt")  # [live]: every key it takes

MARKERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("a timer", re.compile(r"\bsetInterval\s*\(|\brefetchInterval\b|\bsetTimeout\s*\([^;]*\bfetch\s*\(")),
    ("its own stream", re.compile(r"\bnew\s+EventSource\b|\bnew\s+WebSocket\b|\btext/event-stream\b|\bEventSourceResponse\b")),
)


class LiveSettingsError(ValueError):
    pass


@dataclass(frozen=True)
class LiveSettings:
    pages: tuple[str, ...] = ()
    exempt: dict[str, str] = field(default_factory=dict)

    @property
    def on(self) -> bool:
        return bool(self.pages)


def parse(raw: object, source: Path | str) -> LiveSettings:
    if raw is None:
        return LiveSettings()
    if not isinstance(raw, dict):
        raise LiveSettingsError(f"{source}: [live] must be a table")
    unknown = sorted(set(raw) - set(KEYS))
    if unknown:
        raise LiveSettingsError(f"{source}: [live] has no key {', '.join(unknown)} (it takes {', '.join(KEYS)})")
    pages, exempt = raw.get("pages", []), raw.get("exempt", {})
    if not isinstance(pages, list) or not all(isinstance(p, str) for p in pages):
        raise LiveSettingsError(f"{source}: [live] pages is a list of globs")
    if not isinstance(exempt, dict) or not all(isinstance(k, str) and isinstance(v, str) and v
                                               for k, v in exempt.items()):
        raise LiveSettingsError(f"{source}: [live.exempt] maps each file to why it may")
    return LiveSettings(tuple(pages), dict(exempt))


def tracked(root: Path) -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True).stdout
    return out.splitlines()


def scan(root: Path, settings: LiveSettings, files: list[str]) -> list[str]:
    """One line per finding: `path:line: names <what>: use a live read (docs/designs/modules.md), or exempt it with why`."""
    found = []
    for path in files:
        if not any(fnmatch.fnmatch(path, g) for g in settings.pages) or path in settings.exempt:
            continue
        if any(fnmatch.fnmatch(path, g) for g in settings.exempt):
            continue
        for number, line in enumerate((root / path).read_text(errors="replace").splitlines(), 1):
            for what, pattern in MARKERS:
                if pattern.search(line):
                    found.append(f"{path}:{number}: names {what}: draw the part with `live` over a read "
                                 "(docs/designs/modules.md, the live module), or list the file under [live.exempt] with why")
    return found


def check(root: Path, settings: LiveSettings) -> int:
    if not settings.on:
        return 0
    found = scan(root, settings, tracked(root))
    for line in found:
        print(line)
    return 1 if found else 0
