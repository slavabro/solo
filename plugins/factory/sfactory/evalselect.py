"""Which eval cases a change runs (plugins/factory/evals/README.md): a case is tagged with the skills it reads
(`skill:<name>`), and a change runs the cases that read a skill whose folder it touched, all of them when it touched an
input every case reads. Standard library only.

    factory evals run -- CMD...   CMD (the tier's `claude plugin eval ...`) with `--tag skill:<name>` for each touched skill,
                                  as is when a shared input changed, nothing run when no skill a case reads changed

When no case runs, the tier's typed result is still written where CMD's `--output-dir` says, with no case in it: a tier
that ran without writing its result fails the step (docs/factory-toml.md), and "no case ran" is this one's result.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from . import agentresult, frontmatter, gate
from . import config as config_mod

PLUGIN = Path(__file__).resolve().parents[1]
PREFIX = "skill:"
RESULT = "aggregate-result.json"  # what `claude plugin eval --output-dir` writes, the shape sfactory/evalresult.py reads


def case_tags(plugin: Path) -> dict[str, list[str]]:
    """Each case's name -> its `skill:` tags, from the frontmatter of its prompt.md."""
    found: dict[str, list[str]] = {}
    for prompt in sorted((plugin / "evals").glob("*/prompt.md")):
        block = prompt.read_text().split("---\n")[1]
        tags = frontmatter.load(block, str(prompt), sequences=True).get("tags") or []
        found[prompt.parent.name] = [t for t in tags if str(t).startswith(PREFIX)]
    return found


def select(changed: list[str] | None, plugin: Path, root: Path) -> list[str] | None:
    """The `skill:` tags to pass, [] when no case is concerned, None when every case runs."""
    if changed is None:
        return None
    base = plugin.relative_to(root).as_posix()
    shared = Path(agentresult.__file__).resolve().relative_to(root).as_posix()
    cases = case_tags(plugin)
    tags: set[str] = set()
    for path in changed:
        if path == shared:
            return None
        parts = path.split("/")
        if path.startswith(f"{base}/skills/") and len(parts) > len(base.split("/")) + 2:
            tags.add(PREFIX + parts[len(base.split("/")) + 1])
        elif path.startswith(f"{base}/evals/"):
            below = parts[len(base.split("/")) + 1:]
            if len(below) < 2 or below[0] == "results":
                if len(below) < 2:
                    return None  # a file of evals/ itself: the README, a shared scaffold
                continue
            tags.update(cases.get(below[0], []))
    return sorted(tags & {t for read in cases.values() for t in read})  # a skill no case reads selects no case


def run(command: list[str], cfg: config_mod.Config, out=print) -> int:
    tags = select(gate.changed(cfg, cfg.default_branch), PLUGIN, cfg.root.resolve())
    if tags is None:
        return subprocess.run(command, cwd=cfg.root).returncode
    if not tags:
        out("evals: no skill a case reads changed: no case runs")
        _none_ran(command, cfg.root)
        return 0
    flags = [f for t in tags for f in ("--tag", t)]
    return subprocess.run([*command, *flags], cwd=cfg.root).returncode


def _none_ran(command: list[str], root: Path) -> None:
    """The result of a run of no case, where the command would have written its own (no `--output-dir`: nowhere)."""
    if "--output-dir" in command[:-1]:
        where = root / command[command.index("--output-dir") + 1]
        where.mkdir(parents=True, exist_ok=True)
        (where / RESULT).write_text(json.dumps({"schemaVersion": 1, "cases": [], "aggregates": {"casesPassed": 0},
                                                "costUsd": 0, "durationSeconds": 0}) + "\n")


def main(argv: list[str], cfg: config_mod.Config) -> int:
    if len(argv) < 3 or argv[0] != "run" or argv[1] != "--":
        print("usage: factory evals run -- COMMAND...", file=sys.stderr)
        return 2
    return run(argv[2:], cfg)
