"""Which eval cases a change runs (plugins/factory/evals/README.md): a case is tagged with the skills it reads
(`skill:<name>`), and a change runs the cases that read a skill whose folder it touched, all of them when it touched an
input every case reads. Standard library only.

    factory evals run -- CMD...   CMD (a tier's `claude plugin eval <plugin> ...`) with `--tag skill:<name>` for each
                                  touched skill, as is when a shared input changed or CMD names its own cases (`--case`,
                                  `--tag`), nothing run when no skill a case reads changed

The plugin is the one CMD evaluates, under the project's root. In a flow step the change is the branch's commits against
the default branch; by hand, what is not committed yet counts too. When no case runs, the step is told so
(`gate.ran_nothing`), and its record shows why in place of the tier's result.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import agentresult, frontmatter, gate, lenses
from . import config as config_mod

PREFIX = "skill:"
OWN = ("--case", "--tag")  # CMD's own filters: a command that names its cases runs them as it says


def case_tags(plugin: Path) -> dict[str, list[str]]:
    """Each case's name -> its `skill:` tags, from the frontmatter of its prompt.md."""
    found: dict[str, list[str]] = {}
    for prompt in sorted((plugin / "evals").glob("*/prompt.md")):
        block = prompt.read_text().split("---\n")[1]
        tags = frontmatter.load(block, str(prompt), sequences=True).get("tags") or []
        found[prompt.parent.name] = [t for t in tags if str(t).startswith(PREFIX)]
    return found


def _under(path: Path, root: Path) -> str | None:
    """`path` relative to `root`, or None when it lies outside it."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def select(changed: list[str] | None, plugin: Path, root: Path) -> list[str] | None:
    """The `skill:` tags to pass, [] when no case is concerned, None when every case runs. `plugin` lies under `root`.
    The schema every case's prompt repeats (`agentresult.py`) is a shared input when it is one of `root`'s files."""
    if changed is None:
        return None
    base = _under(plugin, root)
    if base is None:
        raise ValueError(f"{plugin} is not under {root}")
    shared = _under(Path(agentresult.__file__), root)
    cases = case_tags(plugin)
    depth = len(base.split("/"))
    tags: set[str] = set()
    for path in changed:
        if path == shared:
            return None
        parts = path.split("/")
        if path.startswith(f"{base}/skills/") and len(parts) > depth + 2:
            tags.add(PREFIX + parts[depth + 1])
        elif path.startswith(f"{base}/evals/"):
            below = parts[depth + 1:]
            if len(below) < 2:
                return None  # a file of evals/ itself: the README, a shared scaffold
            if below[0] != "results":
                tags.update(cases.get(below[0], []))
    return sorted(tags & {t for read in cases.values() for t in read})  # a skill no case reads selects no case


def plugin_of(command: list[str]) -> str | None:
    """The plugin folder `claude plugin eval <folder> ...` evaluates, as CMD names it, or None when it names none."""
    for n in range(len(command) - 2):
        if command[n:n + 2] == ["plugin", "eval"] and not command[n + 2].startswith("-"):
            return command[n + 2]
    return None


def names_its_cases(command: list[str]) -> bool:
    """Whether CMD already says which cases run (`--case X`, `--tag=X`): then it runs as it says."""
    return any(arg.split("=", 1)[0] in OWN for arg in command)


def run(command: list[str], cfg: config_mod.Config, out=print, env: dict[str, str] | None = None) -> int:
    env = dict(os.environ) if env is None else env
    root = cfg.root.resolve()
    if names_its_cases(command):
        return subprocess.run(command, cwd=root).returncode
    named = plugin_of(command)
    plugin = (root / named).resolve() if named else None
    if plugin is None or _under(plugin, root) is None:
        out("factory evals run: the command must name a plugin folder of this project: "
            f"`claude plugin eval <folder> ...` (it names {named or 'none'})")
        return 2
    if env.get(config_mod.FLOW_RUN):  # a flow step proves the branch's commits
        tags = select(gate.changed(cfg, cfg.default_branch), plugin, root)
    else:  # by hand: the work in hand, committed or not
        got = lenses.diff(root, cfg.default_branch, work_tree=True)
        tags = select(got[0] if got else None, plugin, root)
    if tags is None:
        return subprocess.run(command, cwd=root).returncode
    if not tags:
        why = f"no skill a case reads changed against {cfg.default_branch}: no case runs"
        out(f"evals: {why} (`--case <glob>` or `--tag <tag>` runs the ones you name)")
        gate.ran_nothing(why, env)
        return 0
    flags = [f for t in tags for f in ("--tag", t)]
    return subprocess.run([*command, *flags], cwd=root).returncode


def main(argv: list[str], cfg: config_mod.Config) -> int:
    if len(argv) < 3 or argv[0] != "run" or argv[1] != "--":
        print("usage: factory evals run -- COMMAND...", file=sys.stderr)
        return 2
    return run(argv[2:], cfg)
