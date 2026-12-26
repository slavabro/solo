"""The project's own gate: one owner of which commands prove a change here. Standard library only.

`[verify] commands` are the gate; `[[verify.tier]]` are the tests that go with each path, which run when the change touches
a path they declare (a path no tier declares runs every tier). The flow's verify step and the
agent that builds a change ask the same function, so what an agent proved while building is what the flow then proves:

    factory verify [--base BRANCH] [--list] [--affected]   run the gate for this branch's change (--list: say what it
                                                           would run; --affected: only the tests of what it touched)

When the change cannot be known (git cannot tell), every tier runs: a tier is never skipped for want of information.

`--affected` is the build's own proof before its PR, in seconds or minutes, not the suite's: the gate's commands, then for
each tier the change touches that says how to run some of its tests (`affected`), the test modules that read what the
change touched (`affected`, below), decided from the code: a test module the change edits, one that imports a module
it edits (through a module that hands that module on, as a package's `from x import y` does), and one whose text names
a file it edits that is no Python (a flow, a setting, a page's template). CI still runs every test: this only finds
earlier what CI would, and a tier with no `affected` is left to CI.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import os
import shlex
import subprocess
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import config as config_mod
from . import causes, lenses, runenv


def commands(cfg: config_mod.Config, changed: list[str] | None, every: bool = False,
             base: list[str] | None = None) -> list[str]:
    """The gate's commands (`base`, else `[verify] commands`), then those of each tier the change touches, each once. `changed`
    None means unknown: every tier. `every`: every tier whatever changed (a health check)."""
    found = list(cfg.verify if base is None else base)
    tiers = cfg.verify_tiers if (every or changed is None) else config_mod.tiers_for(cfg, changed)
    for tier in tiers:
        found += [c for c in tier.commands if c not in found]
    return found


def named(cfg: config_mod.Config, changed: list[str] | None, names: list[str]) -> list[str]:
    """The commands of the tiers `names` the change touches by their own paths, and nothing else: no gate, no other tier
    (a step that runs a tier no other step runs, such as one the CI never runs). `changed` None means unknown: each of
    them runs. A name the project has no tier for names nothing."""
    found: list[str] = []
    for tier in _touched(cfg, changed, names):
        found += [c for c in tier.commands if c not in found]
    return found


def _touched(cfg: config_mod.Config, changed: list[str] | None, names: list[str]) -> list[config_mod.Tier]:
    return [t for t in cfg.verify_tiers if t.name in names
            and (changed is None or any(config_mod.glob_match(c, g) for c in changed for g in t.when))]


KEPT = "tiers.md"  # what a step that names its tiers keeps: which ran and how they ended, or why none did


def record(cfg: config_mod.Config, changed: list[str] | None, names: list[str], results: list[dict], out: Path,
           fold: Callable[[str], list[str]]) -> str:
    """The record of a step that ran the tiers `names` (`named`), for a later step and the person: a view, with what it
    shows kept whole in the step's folder `out`. Per tier whether it ran, each command's end (`results`:
    `flow.run_action`'s, by command, each with its whole output's file) and, for one that failed, what `fold` takes
    of its output (the first failure first); a tier's typed result (`result`), every case of it; a tier that did not
    run, why. Results stop at the first failure: a command after it is "not reached"."""
    from . import evalresult

    ran = {t.name for t in _touched(cfg, changed, names)}
    by = {r["name"]: r for r in results}
    lines = [f"Tiers asked for: {', '.join(names)}."]
    if not results:
        lines.append("Nothing ran: this change selects no command of the tiers asked for.")
    for name in names:
        tier = next((t for t in cfg.verify_tiers if t.name == name), None)
        if tier is None:
            lines.append(f"- {name}: not run, the project has no tier of that name")
        elif name not in ran:
            lines.append(f"- {name}: not run, the change touches none of its paths ({', '.join(tier.when)})")
        else:
            lines.append(f"- {name}: ran" + ("" if changed is not None else " (git could not tell what changed)"))
            for command in tier.commands:
                got = by.get(command)
                if got is None:
                    lines.append(f"  - `{command}`: not reached, an earlier command failed")
                    continue
                end = "passed" if got["code"] == 0 else f"failed ({causes.said(got['code'])})"
                whole = Path(got["log"]) if got.get("log") else None
                lines.append(f"  - `{command}`: {end} in {got['seconds']:.0f} s"
                             + (f"; its whole output: {whole.name}" if whole else ""))
                if got["code"] != 0 and whole is not None and not tier.result:
                    with contextlib.suppress(OSError):
                        lines += [f"    {line}" for line in fold(whole.read_text())]
            if tier.result:
                lines += _result(tier.result, out, evalresult)
    return "\n".join(lines) + "\n"


def _result(name: str, out: Path, reader: Any) -> list[str]:
    """A tier's typed result, as the record shows it: kept whole beside it, and every case of it read."""
    path = out / name
    if not path.exists():
        return [f"  - its result: {name} was not written"]
    got = reader.read(path)
    if got is None:
        return [f"  - its result: kept whole as {name}; its shape is not one the factory reads"]
    return [f"  - its result, kept whole as {name}:", *(f"    {line}" if line else "" for line in reader.lines(got))]


def unwritten(cfg: config_mod.Config, changed: list[str] | None, names: list[str], out: Path) -> list[str]:
    """The typed results (`result`) of the tiers that ran which their commands did not write in the step's folder."""
    return [t.result for t in _touched(cfg, changed, names) if t.result and not (out / t.result).exists()]


def changed(cfg: config_mod.Config, branch: str, work_tree: bool = False) -> list[str] | None:
    """What the checkout's branch changed against `branch`, or None when git cannot tell. `work_tree`: what is not
    committed yet too (a step's checks run before the factory commits its work)."""
    got = lenses.diff(cfg.root, branch, work_tree=work_tree)
    return got[0] if got else None


SKIPPED = frozenset({".git", ".venv", "node_modules", "__pycache__"})  # folders whose files are no module of the repo's


def module_of(root: Path, rel: str) -> str:
    """The dotted name a repo file is imported by: its path from the first folder up that is no package (has no
    `__init__.py`), as Python finds it from that folder."""
    path = Path(rel).with_suffix("")
    parts = list(path.parts)
    folder = (root / rel).parent
    keep = 1
    while keep < len(parts) and (folder / "__init__.py").exists():
        keep += 1
        folder = folder.parent
    if parts[-1] == "__init__":
        parts, keep = parts[:-1], keep - 1
    return ".".join(parts[len(parts) - keep:]) if keep > 0 else ""


def _read(path: Path) -> ast.Module | None:
    try:
        with warnings.catch_warnings():  # a module's own warnings are its tests' to show, not the selection's
            warnings.simplefilter("ignore")
            return ast.parse(path.read_text(errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return None


def _base(node: ast.ImportFrom, module: str, is_package: bool) -> str:
    """The module a `from ... import` reads from, a relative one resolved from the importing module's package."""
    if not node.level:
        return node.module or ""
    package = module.split(".") if is_package else module.split(".")[:-1]
    up = package[:len(package) - (node.level - 1)] if node.level > 1 else package
    return ".".join([*up, *([node.module] if node.module else [])])


def imported(tree: ast.Module, module: str, is_package: bool = False) -> set[str]:
    """The dotted names a module's code imports: `import a.b` → a.b; `from a import b` → a and a.b; a relative import
    from the module's own package."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = _base(node, module, is_package)
            if base:
                found.add(base)
            found |= {f"{base}.{a.name}" if base else a.name for a in node.names}
    return found


def _handed_on(root: Path, files: dict[str, str]) -> dict[str, set[str]]:
    """What each repo module hands on by name (`from x import y as z` in it: its `z` is x.y, and x): a test that
    imports the name reads the module it came from."""
    found: dict[str, set[str]] = {}
    for module, rel in files.items():
        tree = _read(root / rel)
        if tree is None:
            continue
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and (base := _base(node, module, rel.endswith("__init__.py"))):
                for a in node.names:
                    found.setdefault(f"{module}.{a.asname or a.name}", set()).update({base, f"{base}.{a.name}"})
    return found


def affected(cfg: config_mod.Config, tier: config_mod.Tier, changed: list[str]) -> list[str]:
    """The test modules of `tier` (its `test*.py` under `top`, named from there) that read what `changed` touched (see
    the module's words), sorted."""
    root = cfg.root
    top = root / tier.top
    py = [c for c in changed if c.endswith(".py")]
    edited = {module_of(root, c) for c in py} - {""}
    names = _named_by(root, [c for c in changed if not c.endswith(".py")])
    sources: dict[str, str] = {}  # every module of the repo, by the name it is imported by
    for path in root.rglob("*.py"):
        rel = path.relative_to(root)
        if SKIPPED & set(rel.parts):
            continue
        if name := module_of(root, rel.as_posix()):
            sources[name] = rel.as_posix()
    handed = _handed_on(root, sources)
    chosen = []
    for path in sorted(top.rglob("test*.py")):
        rel = path.relative_to(root).as_posix()
        if SKIPPED & set(Path(rel).parts):
            continue
        name = path.relative_to(top).with_suffix("").as_posix().replace("/", ".")
        if rel in changed:
            chosen.append(name)
            continue
        tree = _read(path)
        if tree is None:
            chosen.append(name)  # a test that does not parse is the change's to fix
            continue
        reads = imported(tree, module_of(root, rel), rel.endswith("__init__.py"))
        reads |= {m for r in list(reads) for m in handed.get(r, ())}
        if reads & edited or any(r.startswith(f"{e}.") for r in reads for e in edited if "." in e):
            chosen.append(name)
            continue
        text = path.read_text(errors="replace") if names else ""
        if any(n in text for n in names):
            chosen.append(name)
    return chosen


def _named_by(root: Path, files: list[str]) -> set[str]:
    """The words a test's text names each file by: its path, its last folder and name (`draft-task/SKILL.md`), and its
    name alone where no other file of the repo has that name."""
    if not files:
        return set()
    seen: dict[str, int] = {}
    for path in root.rglob("*"):
        if path.is_file() and not SKIPPED & set(path.relative_to(root).parts):
            seen[path.name] = seen.get(path.name, 0) + 1
    words = set()
    for rel in files:
        parts = Path(rel).parts
        words.add(rel)
        if len(parts) > 1:
            words.add("/".join(parts[-2:]))
        if seen.get(parts[-1], 0) <= 1:
            words.add(parts[-1])
    return words


def affected_commands(cfg: config_mod.Config, changed: list[str] | None) -> list[str]:
    """The gate's commands, then each touched tier's `affected` command with the test modules the change touched (a
    tier with none runs nothing); `changed` None (git cannot tell): each such tier's own commands, whole."""
    found = list(cfg.verify)
    tiers = cfg.verify_tiers if changed is None else config_mod.tiers_for(cfg, changed)
    for tier in tiers:
        if not tier.affected:
            continue
        if changed is None:
            found += [c for c in tier.commands if c not in found]
            continue
        if modules := affected(cfg, tier, changed):
            files = [m.replace(".", "/") + ".py" for m in modules]
            found.append(tier.affected.replace("{modules}", " ".join(shlex.quote(m) for m in modules))
                         .replace("{files}", " ".join(shlex.quote(f) for f in files)))
    return found


def main(argv: list[str], cfg: config_mod.Config, out: Callable[[str], None] = print) -> int:
    ap = argparse.ArgumentParser(prog="factory verify", description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", default=cfg.default_branch, help="the branch the change is measured against (default: the default branch)")
    ap.add_argument("--list", action="store_true", help="say what would run and run nothing")
    ap.add_argument("--affected", action="store_true",
                    help="the build's proof before its PR: the gate, and only the tests of what the change touched")
    args = ap.parse_args(argv)
    paths = changed(cfg, args.base, work_tree=args.affected)
    todo = affected_commands(cfg, paths) if args.affected else commands(cfg, paths)
    if not cfg.explicit >= {"verify.commands"}:
        out("factory verify: .factory.toml states no [verify] commands: say how a change is proven here")
        return 1
    if paths is None:
        out(f"cannot tell what changed against {args.base}: every tier runs")
    if args.list:
        for line in todo:
            out(line)
        return 0
    env = runenv.with_tools(cfg, cfg.root, dict(os.environ))
    for line in todo:
        out(f"$ {line}")
        done = subprocess.run(line, shell=True, cwd=cfg.root, env=env)
        if done.returncode:
            out(f"FAILS ({done.returncode}): {line}")
            return done.returncode
    out(f"passes: {len(todo)} command{'s' if len(todo) != 1 else ''}")
    return 0
