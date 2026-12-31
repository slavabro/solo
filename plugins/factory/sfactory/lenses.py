"""Lenses: which reviewers a change or a design calls for. Standard library only.

The delivery flow reviews a design and a diff with fresh-context reviewers: the factory's general ones (sdlc/lenses.toml) and
the project's own (`[[lens]]` in .factory.toml; one of the same `name` replaces fields of the shipped one, `enabled = false`
switches it off). Which of them a change calls for is matching, so it is code that answers it, once and the same for every
run, and a skill reads the answer instead of re-judging a table in prose:

    factory lenses --changed [--base BRANCH]   the lenses the branch's diff against BRANCH (default branch) calls for
    factory lenses --design FILE               the lenses a design file calls for, by its Scope (else the paths and words it holds)
    factory lenses --plan [FOLDER] [--design F] a review's run (the gate's of the branch, or of the design F): its inputs,
                                               which lenses run and in what batches, and each lens's whole prompt
                                               (lens-plan.json in FOLDER)
    factory lenses --check-lens FOLDER         every lens the plan runs left a valid answer: exit 1 names each that did not
    factory lenses --report FOLDER             a review's report (review.json) from the answers, built by code
    factory lenses --render FILE [--fix BAR]   the `## Review gate` block of a report, for a PR's body
    factory lenses --answers FOLDER            a build's answers to the review's bar (answers.json in FOLDER): an empty
                                               list when the bar sent it nothing, else exit 1 naming the keys it owes
                                               when it kept none (its `after`)

**Unknown means all**: when the diff cannot be computed, or a design names no paths, a lens that needs that knowledge runs,
and the answer says `complete: false` and why. A reviewer is never skipped for want of information.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import config as config_mod
from . import practices as practices_mod
from .config import Lens, glob_match

SHIPPED = Path(__file__).resolve().parents[1] / "sdlc" / "lenses.toml"
# A path a design names: in backticks, with a folder (`common/data/x`) or a file's extension (`x.py`, `*.sql`); `Makefile` has
# neither, and `self.render` is a name, not a path: its "extension" is no file's
FILE_EXTENSIONS = frozenset("py js jsx ts tsx mjs cjs json toml yaml yml md txt sql sh bash zsh html css scss vue svelte go rs java kt "
                            "swift rb php c h cc cpp hpp cs xml ini cfg lock env ipynb".split())
NAMED = re.compile(r"`([\w.*\-]+(?:/[\w.*\-]+)+|[\w.*\-]+\.([A-Za-z0-9]{1,8}))`")


def matching(globs: list[str], paths: list[str]) -> list[str]:
    """The paths some glob matches (`**` crosses folders, `*` does not cross `/`)."""
    return [p for p in paths if any(glob_match(p, g) for g in globs)]


def named_paths(text: str) -> list[str]:
    """The paths a design names, each once, in order."""
    return list(dict.fromkeys(m.group(1) for m in NAMED.finditer(text) if "/" in m.group(1) or m.group(2).lower() in FILE_EXTENSIONS))


def shipped() -> list[dict[str, Any]]:
    """The factory's lenses as tables, checked: the factory is broken when one is not."""
    raw = tomllib.loads(SHIPPED.read_text()).get("lens", [])
    found = [p for n, body in enumerate(raw, 1) for p in config_mod.lens_problems(n, body)]
    if found:
        raise ValueError(f"{SHIPPED}: {'; '.join(found)}")
    return [dict(body) for body in raw]


def effective(cfg: config_mod.Config) -> list[Lens]:
    """The lenses that apply to the project: the factory's in order, then one per applicable practice (docs/designs/practice-rules.md),
    each updated by the project's table of its name, then the project's own; disabled ones are kept (a card shows them) and skipped
    by `calls_for`. An entry naming a practice sets only its `enabled`, `mode` and triggers; one naming a practice that does not
    apply here is inert; one that also names a `skill` is the project's own reviewer and shadows the practice, so a practice the
    factory adds later never breaks a project that already has a reviewer of that name."""
    tables = shipped()
    known, derived = practices_mod.lens_tables(cfg)
    tables += derived
    for own in cfg.lenses:
        for table in tables:
            if table["name"] == own["name"]:
                table.update({k: v for k, v in own.items() if not table.get("practice") or k in PRACTICE_KEYS})
                break
        else:
            if own["name"] not in known or own.get("skill"):  # a project's own reviewer, also when it shadows a practice
                tables.append(dict(own))
    for table in tables:  # `when_also` adds to what the lens already covers, so a project never restates the factory's globs
        table["when"] = [*table.get("when", []), *(g for g in table.pop("when_also", []) if g not in table.get("when", []))]
    return [Lens(**table) for table in tables]


PRACTICE_KEYS = ("name", "mode", "when", "when_also", "when_text", "when_added", "enabled")


def shown(cfg: config_mod.Config) -> list[dict[str, Any]]:
    """Each lens that applies to the project (`effective`) as the faces show it, with where it comes from: the
    factory's (sdlc/lenses.toml), a practice's, or the project's own `[[lens]]`; a project's entry of the same name
    changes the first two, and is shown and changed as `[[lens]]` on its Settings page."""
    factory = {t["name"] for t in shipped()}
    changed = {t["name"] for t in cfg.lenses}
    out = []
    for lens in effective(cfg):
        source = (f"practice {lens.practice}" if lens.practice else "the factory" if lens.name in factory
                  else "the project ([[lens]])")
        if lens.name in changed and source != "the project ([[lens]])":
            source += ", changed by the project ([[lens]])"
        out.append({"name": lens.name, "skill": lens.skill, "mode": lens.mode, "when": list(lens.when),
                    "when_text": list(lens.when_text), "when_added": list(lens.when_added), "enabled": lens.enabled,
                    "practice": lens.practice, "from": source})
    return out


def problems(cfg: config_mod.Config, skill_exists: Callable[[str], bool]) -> list[str]:
    """What `factory sdlc check` reports about the project's lenses: a new one names a skill, and every skill exists; an entry that
    names a practice does not change its skill."""
    found = []
    known = {t["name"] for t in shipped()} | practices_mod.all_practices(cfg)[0].keys()
    for own in cfg.lenses:
        if own["name"] not in known and not own.get("skill"):
            found.append(f"[[lens]] `{own['name']}` is new here, so it names the `skill` it runs")
    for lens in effective(cfg):
        if lens.enabled and lens.skill and not skill_exists(lens.skill):
            found.append(f"[[lens]] `{lens.name}`: skill `{lens.skill}` not found")
    return found + practices_mod.problems(cfg)


def _says(lens: Lens, hits: list[str]) -> str:
    return "reviews every change" if not hits else "; ".join(hits)


def calls_for(cfg: config_mod.Config, mode: str, *, paths: list[str] | None = None, text: str | None = None,
              added: list[str] | None = None, guidance: Callable[[str], str] = lambda skill: "",
              scoped: bool = False) -> dict[str, Any]:
    """The lenses of `mode` the input calls for, each with its reason; `None` for an input means it could not be had, and
    a lens that needs it runs (`complete` is then false). `scoped`: the paths are a design's declared Scope, the whole of
    what it touches, so its words decide nothing. `at_once`: how many a review runs at once."""
    called, skipped, complete = [], [], True
    for lens in effective(cfg):
        if not lens.enabled:
            skipped.append({"name": lens.name, "skill": lens.skill, "why": "switched off (enabled = false)"})
            continue
        if lens.mode not in (mode, "both"):
            continue  # another mode's lens: not a skip, not this review's concern
        if not (lens.when or lens.when_text or lens.when_added):
            called.append({"name": lens.name, "skill": lens.skill, "mode": lens.mode, "why": "reviews every change",
                           "guidance": guidance(lens.skill), **({"practice": lens.practice} if lens.practice else {})})
            continue
        hits: list[str] = []
        unknown: list[str] = []
        # a design is read for paths and words, a diff for paths and added lines: the other mode's trigger is not "unknown", it
        # does not apply (a lens with only that trigger runs in this mode only for the triggers it has)
        words, lines = mode == "design" and not scoped, mode == "code"
        if not (lens.when or (lens.when_text and words) or (lens.when_added and lines)):
            called.append({"name": lens.name, "skill": lens.skill, "mode": lens.mode, "why": "reviews every change",
                           "guidance": guidance(lens.skill), **({"practice": lens.practice} if lens.practice else {})})
            continue
        if lens.when:
            # a diff that changed nothing is known; a design that names no path tells nothing about what it touches
            if paths is None or (mode == "design" and not paths and not (lens.practice and lens.when_text)):
                unknown.append("no paths are known to match it against")
            elif found := matching(lens.when, paths):
                hits.append("covers " + ", ".join(found[:3]) + (f" and {len(found) - 3} more" if len(found) > 3 else ""))
        if lens.when_text and words:
            if text is None:
                unknown.append("the design's words are not known")
            elif sum(bool(re.search(rx, text, re.I)) for rx in lens.when_text) >= (2 if lens.practice and len(lens.when_text) > 1 else 1):
                hits.append("the design's words call for it")
        if lens.when_added and lines:
            if added is None:
                unknown.append("the diff's added lines are not known")
            elif any(re.search(rx, line) for rx in lens.when_added for line in added):
                hits.append("an added line calls for it")
        if hits:
            called.append({"name": lens.name, "skill": lens.skill, "mode": lens.mode, "why": _says(lens, hits),
                           "guidance": guidance(lens.skill), **({"practice": lens.practice} if lens.practice else {})})
        elif unknown:
            complete = False
            called.append({"name": lens.name, "skill": lens.skill, "mode": lens.mode,
                           "why": "runs because it cannot be ruled out: " + "; ".join(unknown), "guidance": guidance(lens.skill), **({"practice": lens.practice} if lens.practice else {})})
        else:
            skipped.append({"name": lens.name, "skill": lens.skill, "why": "nothing it covers is in this change"})
    at_once = cfg.review.lenses_at_once if cfg.review.lenses_at_once is not None else len(called)  # [review] lenses_at_once
    return {"mode": mode, "complete": complete, "lenses": called, "skipped": skipped, "at_once": at_once}


def for_design(cfg: config_mod.Config, text: str, guidance: Callable[[str], str] = lambda skill: "") -> dict[str, Any]:
    """The lenses a design calls for. A design that declares its `## Scope` (designscope.read) is matched by those files
    alone: they are what it touches, checked and approved, while its words may only mention a page or a schema. One that
    declares none is matched by the paths it names and its words."""
    from . import designscope

    scope, _ = designscope.read(text)
    if scope is not None and scope.files:
        return calls_for(cfg, "design", paths=list(scope.files), text=text, guidance=guidance, scoped=True)
    return calls_for(cfg, "design", paths=named_paths(text), text=text, guidance=guidance)


def _git(root: Path, *args: str) -> str | None:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


def added_lines(patch: str) -> list[str]:
    """The lines a `git diff -U0` adds. Only a hunk's own lines count: the `+++ b/path` header above the first `@@` is not one, and
    an added line that itself starts with `++` is."""
    lines, inside = [], False
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            inside = False
        elif line.startswith("@@"):
            inside = True
        elif inside and line.startswith("+"):
            lines.append(line[1:])
    return lines


def base(root: Path, branch: str) -> str | None:
    """The commit the checkout's branch starts from against `branch` (the merge base, the remote's copy first), or None
    when git cannot tell. What a change is measured from: `diff` and a test tool's `--changed-since`."""
    for ref in (f"origin/{branch}", branch):
        got = _git(root, "merge-base", ref, "HEAD")
        if got is not None and got.strip():
            return got.strip()
    return None


def diff(root: Path, branch: str, work_tree: bool = False) -> tuple[list[str], list[str]] | None:
    """(changed paths, added lines) of the branch against `branch` (the remote's copy first), or None when git cannot
    tell. Paths are NUL-separated and renames are listed as a delete and an add, so a path with a space or a moved file is
    not lost. `work_tree`: also what is not committed yet (edits and new files), measured from `base`, for a builder
    asking what applies to the work in hand."""
    if work_tree:
        start = base(root, branch)
        if start is None:
            return None
        names = _git(root, "diff", "--name-only", "-z", "--no-renames", start)
        patch = _git(root, "diff", "-U0", "--no-renames", start)
        fresh = _git(root, "ls-files", "-z", "--others", "--exclude-standard")
        if names is None or patch is None or fresh is None:
            return None
        paths = [p for p in names.split("\0") if p]
        added = added_lines(patch)
        for rel in (p for p in fresh.split("\0") if p):
            paths.append(rel)
            try:
                added += (root / rel).read_text(errors="replace").splitlines()  # a new file is added whole
            except OSError:
                pass
        return paths, added
    for ref in (f"origin/{branch}", branch):
        names = _git(root, "diff", "--name-only", "-z", "--no-renames", f"{ref}...HEAD")
        patch = _git(root, "diff", "-U0", "--no-renames", f"{ref}...HEAD")
        if names is not None and patch is not None:
            return [p for p in names.split("\0") if p], added_lines(patch)
    return None


def judging_skills(cfg: config_mod.Config) -> list[str]:
    """The repo-relative folders of the skills that judge a change in this project: its own lenses and the blocks it has put in
    place of the factory's. A step that keeps skills true to the code (`edits_rules`) may not rewrite the reviewer that reads it."""
    names = [lens.skill for lens in effective(cfg) if lens.enabled and lens.skill and not lens.skill.startswith("factory:")]
    names += [v.partition(":")[2] for v in cfg.sdlc.replace.values() if v.startswith("skill:")]
    found = []
    for name in dict.fromkeys(names):
        homes = [d for d in cfg.sdlc.skills_dirs if (cfg.root / d / name).exists()] or cfg.sdlc.skills_dirs[:1]
        found += [f"{d}/{name}" for d in homes]
    return found


# ---- the review gate's report: the data the factory reads, and the block it renders for people --------------------

REPORT = "review.json"  # what the review gate keeps (review-code, "The report"): each lens it chose and its findings
SEVERITIES = ("blocking", "major", "minor")


def plan_review(chosen: list[dict[str, Any]], *, earlier: dict[str, Any] | None, asked_full: bool,
                moved: list[str] | None, moved_calls: set[str], rules_moved: bool,
                bar: tuple[str, ...]) -> dict[str, Any]:
    """What a review gate that runs again reviews, decided from state, never by the reviewer: {review: full or
    incremental, why, lenses: each chosen lens with `rerun` and why}. Full when no earlier review ended ok (`earlier`:
    its report), the person asked for one (`asked_full`), or what moved since cannot be told (`moved` None). Otherwise
    incremental: nothing moved carries every lens forward; else a lens runs again when it was not in the earlier
    report, had a finding at the bar there (`bar`: what goes back to the build; one below it was filed, not fixed),
    covers what moved (`moved_calls`: the lenses the branch's own move calls for), or the move changes the project's
    rules (`rules_moved`); every other lens is carried forward as the earlier report has it."""
    full = ("no earlier review ended ok" if earlier is None else
            "the person asked for a full review" if asked_full else
            "what moved since the last review cannot be told" if moved is None else "")
    if full:
        return {"review": "full", "why": full,
                "lenses": [{"name": c["name"], "rerun": True, "why": c.get("why", "")} for c in chosen]}
    assert earlier is not None and moved is not None
    if not moved:
        return {"review": "incremental", "why": "nothing moved since the last review",
                "lenses": [{"name": c["name"], "rerun": False, "why": "nothing moved since the last review"}
                           for c in chosen]}
    reported = {e.get("name") for e in earlier.get("lenses", []) if isinstance(e, dict) and e.get("reported") is True}
    planned = []
    for c in chosen:
        name = c["name"]
        found = sum(name in f.get("lenses", []) for f in at_bar(earlier, bar))
        why = ("it was not in the last review" if name not in reported else
               f"it had {found} finding{'s' if found != 1 else ''} at the bar at the last review" if found else
               "the move changes the project's rules" if rules_moved else
               f"what moved is in its area ({c.get('why', '')})" if name in moved_calls else "")
        planned.append({"name": name, "rerun": bool(why),
                        "why": why or "no finding at the last review, and nothing it covers moved"})
    return {"review": "incremental", "why": "an earlier review ended ok and the branch moved since", "lenses": planned}


def read_report(path: Path) -> tuple[dict[str, Any] | None, str]:
    """(the report, "") or (None, why it cannot be read)."""
    try:
        found = json.loads(path.read_text())
    except OSError:
        return None, f"there is no {path.name} in {path.parent}"
    except ValueError as e:
        return None, f"{path.name} is not JSON ({e})"
    return (found, "") if isinstance(found, dict) else (None, f"{path.name} is not an object")


def bar_of(words: str) -> tuple[str, ...]:
    """The severities a bar holds (`fix`, e.g. "blocking major"), in order; blocking always."""
    named = set(words.replace(",", " ").split())
    return tuple(s for s in SEVERITIES if s == "blocking" or s in named)


def _held(finding: dict[str, Any], bar: tuple[str, ...]) -> bool:
    return finding.get("scope") == CHANGE or finding.get("severity") in bar


def at_bar(report: dict[str, Any], bar: tuple[str, ...]) -> list[dict[str, Any]]:
    """The report's findings at the bar: what goes back to the build. Each one in the change (its `scope`, which code
    set from the diff: `scope_of`), whatever its severity: the files the change touched are fixed in the change, while
    its author has them in hand. Anywhere else, those of the bar's severities (blocking always): what the change breaks
    beyond its own files."""
    return [f for f in report.get("findings", []) if _held(f, bar)]


def below_bar(report: dict[str, Any], bar: tuple[str, ...]) -> list[dict[str, Any]]:
    """The report's findings below the bar: outside the change and under the bar's severities, what is left for a task."""
    return [f for f in report.get("findings", []) if not _held(f, bar)]


CHANGE, OUTSIDE = "change", "outside"  # a finding's `scope`: on a file the change touched, or only on files it left alone
_PLACE = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)*[\w.-]+\.[A-Za-z0-9]{1,8}|(?:[\w.-]+/)+[\w.-]+)")


def places(place: str) -> list[str]:
    """The paths a finding's place names, in the order it names them, whatever the reviewer wrote around them (a line, a
    range, a function's name). Only candidates: `scope_of` keeps those that are paths of the repo or the change."""
    return [m.group(1).removeprefix("./") for m in _PLACE.finditer(place.replace("`", " "))]


def touched(root: Path, base: str, head: str) -> set[str] | None:
    """The paths the change from `base` to `head` touched: added, edited or deleted. None when git cannot tell."""
    names = _git(root, "diff", "--name-only", "--no-renames", base, head)
    return None if names is None else set(names.splitlines())


def scope_of(finding: dict[str, Any], changed: set[str], known: set[str]) -> str:
    """CHANGE or OUTSIDE, decided from the diff alone (`changed`: `touched`; `known`: the repo's paths at the head):
    a finding is outside the change only when its place names paths code can read and none of them is a file the
    change touched. A place that names no path code can read is about the change, so nothing is left out unread.
    The line a place names is not read: a reviewer counts lines in whatever it read (the diff's own text, as often as
    the file), so a line decides nothing. Of the first 50 findings routed by line, 11 named a line their file did not
    have, and the 9 sent outside were each on a file the change touched (3 of them major)."""
    named = [p for p in places(str(finding.get("place") or "")) if p in changed or p in known]
    return OUTSIDE if named and not any(p in changed for p in named) else CHANGE


def scoped(report: dict[str, Any], root: Path) -> dict[str, Any]:
    """The report with each finding's `scope` (`scope_of`), from the diff of the base and head it reviewed; as it was
    when git cannot tell (the bar then holds the severities alone)."""
    base, head = str(report.get("base") or ""), str(report.get("head") or "")
    changed = touched(root, base, head) if base and head else None
    tree = _git(root, "ls-tree", "-r", "--name-only", head) if changed is not None else None
    if changed is None or tree is None:
        return report
    known = set(tree.splitlines())
    return {**report, "findings": [{**f, "scope": scope_of(f, changed, known)} for f in report.get("findings", [])]}


def lines(findings: list[dict[str, Any]]) -> list[str]:
    """Each finding as one line: `- [lens, severity] `place`: finding. Fix: fix.`"""
    return [f"- [{'+'.join(f['lenses'])}, {f['severity']}] `{f['place']}`: {f['finding'].rstrip('.')}."
            + (f" Fix: {f['fix'].rstrip('.')}." if f.get("fix") else "") for f in findings]


def verdict(report: dict[str, Any], name: str) -> str:
    """What one lens reported, in words: `no findings`, `2 findings (0 blocking, 1 major, 1 minor)`, or `no report`."""
    entry = next((e for e in report.get("lenses", []) if e.get("name") == name), {})
    if entry.get("reported") is not True:
        return "no report" + (f" ({entry['why']})" if entry.get("why") else "")
    mine = [f for f in report.get("findings", []) if name in f.get("lenses", [])]
    if not mine:
        return "no findings"
    counts = ", ".join(f"{sum(f['severity'] == s for f in mine)} {s}" for s in SEVERITIES)
    return f"{len(mine)} finding{'s' if len(mine) != 1 else ''} ({counts})"


def ran_at(reports: list[tuple[int, dict[str, Any]]]) -> dict[str, int]:
    """The attempt each lens last ran at, from the gate's reports in the run (attempt, report), oldest first: the run's
    record says when, never a report's own word. A lens carried forward keeps the attempt it ran at before."""
    found: dict[str, int] = {}
    for attempt, report in sorted(reports, key=lambda r: r[0]):
        for e in report.get("lenses", []):
            if isinstance(e, dict) and e.get("reported") is True and not e.get("carried"):
                found[str(e.get("name"))] = attempt
    return found


ANSWERS = "answers.json"  # what a build the bar sent findings to keeps: its answer to each, by the finding's key
ANSWER_KINDS = ("fixed", "stands")
ANSWERS_SHAPE = ('{"answers": [{"key": "<the finding\'s key>", "answer": "fixed|stands", "why": "<what you changed, '
                 'or why it stands, with the file and line or the test that shows it>"}]}')
SENT = "bar.json"  # what the bar keeps at each attempt: {"sent": the keys of the findings it sent to the build}
BUILD, PERSON = "build", "person"  # where a finding at the bar goes
NEW, UNANSWERED = config_mod.BAR_SENDS_BACK  # why it goes there: the causes it sends a finding to the build for,
ANSWERED, BOUND = "answered", "at the bound"  # and those it hands a finding to the person for


def key(finding: dict[str, Any]) -> str:
    """A finding's key, kept from review to review: its `id` (`build_report`: a finding a lens reports `again` keeps the
    earlier one's), else its digest (`finding_id`)."""
    return str(finding.get("id") or finding_id(finding))


def answered_at(run: Any) -> int:
    """The record's place (a step row's `seq`) of the person's latest answer that sent the work back (`changes` or
    `revise`, as `flow.review_plan` reads their words), or 0 when they have sent nothing back."""
    return max((r.seq for r in run.steps if r.result in ("changes", "revise")), default=0)


def read_answers(path: Path) -> tuple[dict[str, dict[str, str]], list[str]]:
    """The build's answers in an ANSWERS file, by key ({key: {"answer", "why"}}), and why any of them is off
    ANSWERS_SHAPE: an answer off its shape is no answer."""
    found, why = read_report(path)
    if found is None:
        return {}, [why]
    items = found.get("answers")
    if not isinstance(items, list):
        return {}, ["`answers` is a list of objects"]
    answers: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    for n, item in enumerate(items, 1):
        if not (isinstance(item, dict) and isinstance(item.get("key"), str) and item["key"].strip()):
            problems.append(f"answer {n}: `key` names the finding")
        elif item.get("answer") not in ANSWER_KINDS:
            problems.append(f"answer {n} ({item['key']}): `answer` is one of {', '.join(ANSWER_KINDS)}")
        elif not (isinstance(item.get("why"), str) and item["why"].strip()):
            problems.append(f"answer {n} ({item['key']}): `why` says it")
        else:
            answers[item["key"].strip()] = {"answer": item["answer"], "why": item["why"].strip()}
    return answers, problems


def sent_of(run: Any, step: str, since: int) -> tuple[dict[str, int], dict[str, int]]:
    """From the run's record after its place `since`: the times the bar `step` sent each finding to the build (the keys
    in each SENT file its attempts kept), and the place (a step row's `seq`) of the last time."""
    from . import outputs, runlog

    counts: dict[str, int] = {}
    last: dict[str, int] = {}
    for o in runlog.outputs(run.id):
        if o["step"] != step or o["seq"] <= since or SENT not in {k.get("name") for k in o.get("kept") or []}:
            continue
        read = read_report(outputs.folder(run.id, o["step"], int(o["attempt"])) / SENT)[0] or {}
        for k in {str(k) for k in read.get("sent") or []}:
            counts[k] = counts.get(k, 0) + 1
            last[k] = o["seq"]
    return counts, last


def answers_of(run: Any, since: int) -> tuple[dict[str, tuple[int, dict[str, str]]], list[str]]:
    """From the run's record after its place `since`: the build's latest answer to each finding, by key, with the place
    of the attempt that kept it ({key: (seq, answer)}, from every ANSWERS file a step kept: a build's, a revision's),
    and what is off its shape in the newest of those files, in words for the build."""
    from . import outputs, runlog

    found: dict[str, tuple[int, dict[str, str]]] = {}
    problems: list[str] = []
    for o in runlog.outputs(run.id):
        if o["seq"] <= since or ANSWERS not in {k.get("name") for k in o.get("kept") or []}:
            continue
        answers, said = read_answers(outputs.folder(run.id, o["step"], int(o["attempt"])) / ANSWERS)
        problems = [f"{ANSWERS} of {o['step']} (attempt {o['attempt']}): {p}" for p in said]
        found.update({k: (o["seq"], a) for k, a in answers.items()})
    return found, problems


def owed_answers(run: Any) -> list[str]:
    """From the run's record since the person last answered (`answered_at`): the keys the review's bar sent the build
    at its latest send (the newest SENT file a step kept) that no ANSWERS file kept since that send answers. [] outside
    a run, when no bar sent anything since, or when its latest send held no key."""
    from . import outputs, runlog

    if run is None:
        return []
    since = answered_at(run)
    sends = [o for o in runlog.outputs(run.id)
             if o["seq"] > since and SENT in {k.get("name") for k in o.get("kept") or []}]
    if not sends:
        return []
    last = max(sends, key=lambda o: o["seq"])
    read = read_report(outputs.folder(run.id, last["step"], int(last["attempt"])) / SENT)[0] or {}
    answered = answers_of(run, last["seq"])[0]
    return [str(k) for k in read.get("sent") or [] if str(k) not in answered]


def keep_answers(out: Path, owed: list[str] | tuple[str, ...] = ()) -> str:
    """A build's ANSWERS in its folder `out`, decided from the run's record (`owed`: `owed_answers`, the keys the bar
    sent this build since its last send and no answer kept since answers). A file the build wrote stays as it is: the
    bar reads it and names what is off its shape. With none (or an empty file) and nothing owed, the bar sent this build
    nothing, so code keeps the empty list: the flow's build `makes` it, so the gate reads it (input `answers`) and the
    engine's "nothing changed" sees it. With none and keys owed, ValueError naming them: the build step fails, so the
    same session answers them, and no review round or bound count is spent on a file it forgot. What it did, in words."""
    path = out / ANSWERS
    if path.is_file() and path.stat().st_size > 0:
        return f"{ANSWERS}: the build's, kept"
    if owed:
        raise ValueError(
            f"no {ANSWERS} in {out}, and the review's bar sent this build {len(owed)} finding"
            f"{'s' if len(owed) != 1 else ''} to answer by key: {', '.join(f'`{k}`' for k in owed)}. Answer each there, "
            f"as {ANSWERS_SHAPE}: `fixed` with what you changed, or `stands` with why.")
    out.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"answers": []}) + "\n")
    return f"{ANSWERS}: no answer, kept (the bar sent this build nothing)"


@dataclass(frozen=True)
class Route:
    """Where one finding at the bar goes (`route`): to the build or the person, why, the times its key went to the build
    before, and the build's answer to its key, when it gave one ({} when not): the finding's own when it goes to the
    person as ANSWERED, else one to an earlier finding (one matched by rule and file, or one given before the key last
    went to the build, so for another finding than the one sent then)."""

    finding: dict[str, Any]
    key: str
    to: str  # BUILD or PERSON
    why: str  # NEW, UNANSWERED, ANSWERED or BOUND
    sent: int
    answer: dict[str, str]


def route(at: list[dict[str, Any]], sent: Mapping[str, int], answered: Mapping[str, dict[str, str]],
          bound: int, before: Mapping[str, dict[str, str]] | None = None) -> list[Route]:
    """Each finding at the bar, routed by its key: one the build answered since it last went there (`answered`) goes to
    the person, the answer beside it, when the finding is the one answered (not `matched`: the lens named it `again`, it
    stands carried, or it has no rule and so is keyed by its own words); one it has not answered goes to the build, new
    or not answered, while it went there fewer than `bound` times (`Review.returns`), whatever round it was first
    raised in, and to the person once it reached the bound. A finding that holds its key by rule and file alone
    (`matched`) may be another defect than the one that key went to the build for, so no finding reaches the person
    before the build had it once, whatever the identity: its count is the key's up to `bound` - 1, so it goes to the
    build until the lens names it `again` (the engine's "nothing changed" rule and the run's budget end a lens that
    never does). An answer to its key was to a finding the lens did not name, and so was one given before the key last
    went to the build (`before`: such a send was for a matched finding, the answered one having gone to the person):
    either goes with the route, for the build and the person to read, and routes nothing. Nothing is judged from a
    finding's words."""
    out: list[Route] = []
    for f in at:
        k = key(f)
        n = sent.get(k, 0)
        earlier = dict(answered.get(k) or (before or {}).get(k) or {})
        if k in answered and not matched(f):
            out.append(Route(f, k, PERSON, ANSWERED, n, dict(answered[k])))
        elif (min(n, max(bound - 1, 0)) if matched(f) else n) < bound:
            out.append(Route(f, k, BUILD, UNANSWERED if n else NEW, n, earlier))
        else:
            out.append(Route(f, k, PERSON, BOUND if n else NEW, n, earlier))
    return out


def _times(n: int) -> str:
    return f"{n} time{'s' if n != 1 else ''}"


def routed(routes: list[Route], bound: int) -> list[str]:
    """Each routed finding as one line: its key, the finding (`lines`), and why it goes where it goes."""
    out: list[str] = []
    setting = f"`[review] finding_returns` = {bound}"
    for r, line in zip(routes, lines([r.finding for r in routes])):
        said = f"{r.answer['answer']}: {r.answer['why'].rstrip('.')}" if r.answer else ""
        # an answer on a route that is not ANSWERED was given to an earlier finding the review did not name again
        # (`route`): never this finding's
        earlier = (f" The build's answer on its key ({said}) was to an earlier finding the review did not name again, so "
                   "it is not this finding's.") if said else ""
        if r.why == ANSWERED:
            why = f"Still held after the build answered it ({r.answer['answer']}): {r.answer['why'].rstrip('.')}."
        elif r.sent and r.to == BUILD and matched(r.finding):
            why = (f"Matched by rule and file to an earlier finding that went to the build {_times(r.sent)}; the review "
                   "did not name it again, so it goes to the build before it can reach the person." + earlier)
        elif r.why == BOUND and said:  # the key's count holds the sends of the earlier finding the build answered
            why = (f"At the bound: its key went to the build {_times(r.sent)}, counting the sends of an earlier finding "
                   f"on it that the build answered ({said}) and the review did not name again; this finding has no "
                   f"answer of its own ({setting}).")
        elif r.why == BOUND:
            why = f"At the bound: it went to the build {_times(r.sent)} and was never answered ({setting})."
        elif r.why == UNANSWERED:
            why = f"Not answered: it went to the build {_times(r.sent)} before." + earlier
        elif r.to == BUILD:
            why = "New." + earlier
        else:
            why = f"New: the bound ({setting}) sends nothing to the build." + earlier
        out.append(f"- `{r.key}` {line[2:]} {why}")
    return out


def counted(routes: list[Route]) -> str:
    """How many routed findings there are of each why, in words: `2 answered and still held, 1 at the bound`."""
    said = {ANSWERED: "answered and still held", BOUND: "at the bound", NEW: "new", UNANSWERED: "not answered"}
    return ", ".join(f"{n} {said[w]}" for w in (ANSWERED, BOUND, NEW, UNANSWERED)
                     if (n := sum(r.why == w for r in routes)))


def render(report: dict[str, Any], bar: tuple[str, ...], open_lines: list[str] | None = None,
           ran_at: dict[str, int] | None = None) -> str:
    """The `## Review gate` block the PR's body carries, from the report: what was reviewed, each lens's verdict,
    the findings at the bar and those left. `open_lines`: the findings at the bar the person decides at the merge
    question (`routed`: each with why, the build's answer beside one it answered), which lead the block. `ran_at`: the
    attempt each lens ran at, from the run (`ran_at`); without it (outside a run) no attempt is named."""
    at, below = at_bar(report, bar), below_bar(report, bar)
    head, base = report.get("head", "?"), report.get("base", "?")
    why = str(report.get("why") or "").strip().rstrip(".")
    how = (f" {str(report['review']).capitalize()}" + (f", because {why}" if why else "") + "."
           if report.get("review") else "")
    when = ran_at or {}
    out = ["## Review gate", ""]
    if open_lines:
        out += ["**Open at the bar:** each is yours to decide at the merge question: the build answered it and the "
                "review still holds it, or it reached the bound.", "", *open_lines, ""]
    out += [f"Reviewed `{head}` against `{base}`.{how} The bar: every finding in the change, and "
            f"{', '.join(bar)} anywhere.", "", "**Lenses:**"]
    for e in report.get("lenses", []):
        ran = "carried forward" if e.get("carried") else "ran"
        if e["name"] in when:
            ran += f" {'from' if e.get('carried') else 'at'} attempt {when[e['name']]}"
        ran += f", because {e['why']}" if e.get("why") else ""
        out.append(f"- {e['name']}: {ran}: {verdict(report, e['name'])}")
    skipped = "; ".join(f"{s.get('name')}: {s.get('why', '')}" for s in report.get("skipped", []) if isinstance(s, dict))
    out.append(f"**Lenses skipped:** {skipped or 'none'}")
    if report.get("complete") is False:
        out.append("**The lens list was incomplete: every lens of the mode ran.**")
    out += ["", "### Verdict", "", ("Request changes: findings at the bar remain." if at else
                                    "Approve: no finding at the bar.")]
    if report.get("summary"):
        out += ["", "### What it changes", "", str(report["summary"])]
    if not open_lines:
        out += ["", "### At the bar", "", *(lines(at) or ["none"])]
    out += ["", "### Left, filed", "", *(lines(below) or ["none"])]
    return "\n".join(out) + "\n"


def as_reviewed(root: Path, report: dict[str, Any]) -> list[str]:
    """Why the work is not as the review read it, [] when it is: the commit the plan read (`head`) is still HEAD, and
    the worktree holds no change on it. The gate changes nothing: the build fixes what it finds."""
    head = (_git(root, "rev-parse", "HEAD") or "").strip()
    if not head:
        return []
    found: list[str] = []
    named = report.get("head") if isinstance(report.get("head"), str) else ""
    if len(named) < 7 or not head.startswith(named):
        found.append(f"the branch's head moved from {named or 'an unknown commit'} to {head[:12]} during the review: "
                     "undo it; the review changes nothing, and the build fixes what it finds")
    if changed := (_git(root, "status", "--porcelain", "--untracked-files=all") or "").splitlines():
        found.append("the work changed during the review (" + ", ".join(c[3:] for c in changed[:8])
                     + (" …" if len(changed) > 8 else "") + "): undo it, as `git status` shows; the review changes "
                     "nothing, and the build fixes what it finds")
    return found


def guidance_for(cfg: config_mod.Config) -> Callable[[str], str]:
    """A lens skill's guidance file (`<sdlc dir>/guidance/<skill>.md`), when the project has one: the orchestrator hands it to
    the reviewer, which a subagent would not otherwise be given. Read as committed (the run's pair, else the default
    branch and the config branch), never the branch's own; once the project has moved, guidance lives on the config
    branch, so the path handed over is the file in the pair's tree (kept while the run that pinned it is open)."""
    def of(skill: str) -> str:
        own = f"guidance/{skill.removeprefix('factory:')}.md"
        rel = f"{cfg.sdlc.dir}/{own}"
        rev = config_mod.revision(cfg.root, cfg.default_branch)
        if rev.config:
            from . import flow

            if _git(cfg.root, "cat-file", "-e", f"{rev.config}:{rel}") is None:
                return ""
            with flow.at_ref(cfg.root, rev) as project:
                return str(project.dir / own)
        ref = rev.code
        if _git(cfg.root, "rev-parse", "--verify", "-q", ref) is not None:
            return rel if _git(cfg.root, "cat-file", "-e", f"{ref}:{rel}") is not None else ""
        return rel if (cfg.root / rel).is_file() else ""
    return of


# ---- the review gate's run: code plans it, each lens answers in a file, code reports -----------------------------
# The gate's agent only launches the planned prompts as subagents (review-code); everything that can be decided is here.

PLAN = "lens-plan.json"  # what `--plan` writes: the run of the review, read by the launcher, `--check-lens` and `--report`
INPUTS = "review-gate"  # under the git dir: the diff and the lists every lens reads, written afresh by each plan
SPECS_CHECK = "specs check"  # the gate's own check, not a lens (a space: no lens id has one): a cited test changed alone
ANSWER = ('{"findings": [{"severity": "blocking|major|minor", "place": "<path:line or section>", '
          '"finding": "<what is wrong>", "fix": "<what to do>"%s}], "looked_at": "<what you read>", '
          '"summary": "<what the change does, in two or three sentences>"}')
AGAIN = (', "rule": "<the one defect it is: a practice\'s rule id, else a short name for this defect that no other '
         'finding of yours on that file has, now or in your earlier findings>", '
         '"again": "<in a re-review, the key of your earlier finding this one reports again; else leave it out>"'
         )  # a finding's fields in code mode only, what its key is made of (`build_report`): a design review has none


def answer_shape(mode: str) -> str:
    """The one JSON object a lens of a review in `mode` answers in (ANSWER; in code mode a finding names its `rule`
    (`answer_problems` requires it), and may name `again`)."""
    return ANSWER % (AGAIN if mode == "code" else "")


def batches(names: list[str], size: int) -> list[list[str]]:
    """`names` in order, `size` at a time."""
    return [names[i:i + size] for i in range(0, len(names), size)]


def answer_path(out: Path, name: str) -> Path:
    return out / f"lens-{name}.json"


def rules_files(root: Path, files: list[str]) -> list[str]:
    """The project rules a lens reads: the root CLAUDE.md and the CLAUDE.md of every folder that holds a changed file,
    and of its ancestors, those that exist."""
    folders = {""}
    for rel in files:
        parts = Path(rel).parts[:-1]
        folders |= {"/".join(parts[:n]) for n in range(1, len(parts) + 1)}
    found = [f"{d}/CLAUDE.md" if d else "CLAUDE.md" for d in sorted(folders)]
    return [rel for rel in found if (root / rel).is_file()]


def _base(root: Path, branch: str) -> str | None:
    for ref in (f"origin/{branch}", branch):
        if (found := _git(root, "merge-base", ref, "HEAD")) is not None:
            return found.strip()
    return None


def _prompt(entry: dict[str, Any], plan: dict[str, Any], rules: list[str], guidance: str,
            again: str) -> str:
    inputs = plan["inputs"]
    practice = f", for the practice `{entry['practice']}`," if entry.get("practice") else ""
    if plan["mode"] == "design":
        read = (f"You are a reviewer of a design you did not write. Follow the skill `{entry['skill']}`{practice} in "
                f"mode `design`; the input is the design file `{plan['design']}`, with its `REVIEW.md` and any mockup "
                "beside it. Read the design in full and any repo file you need.")
        scope = ("Report only problems of the design, each with its place: the section and the words it is about, so "
                 "it can be applied without looking again. Leave out what you are not sure of.")
    else:
        read = (f"You are a reviewer of a pull request you did not write. Follow the skill `{entry['skill']}`{practice} "
                f"in mode `code`; the input is the diff against `{plan['base_branch']}`, saved in "
                f"`{inputs}/diff.patch`, with the changed files in `{inputs}/files.txt` and the commit messages in "
                f"`{inputs}/log.txt`. Read the diff in full (a very large one file by file) and any repo file you need.")
        scope = ("Do not report what the repo's own gate already enforces (what `factory verify --list` runs: linters, "
                 "formatters, type checks, tests, invariant checks). Report only problems this diff introduces or makes "
                 "worse, each with a place, and leave out what you are not sure of. A place is the repo path and the "
                 "line or lines it is about, as `path:line` or `path:first-last` (several separated by `;`): code "
                 "reads it against the diff to decide where the finding goes, so name the lines of the change a "
                 "problem comes from, and lines elsewhere only when the problem is there.")
    told = [read,
            ("Read these project rules: " + ", ".join(f"`{r}`" for r in rules) + "." if rules else
             "The project has no CLAUDE.md rules for these paths.")
            + (f" Read the project's review guidance: `{guidance}`." if guidance else "")
            + (f" First read your lens's own guidance: `{entry['guidance']}`." if entry.get("guidance") else ""),
            "Read only: edit no file and run nothing that changes state; the one file you write is your answer.",
            scope]
    if again:
        told.append(again)
    told += [f"Write your answer to `{entry['answer']}` as one JSON object, and nothing else in that file:",
             answer_shape(plan["mode"]),
             "`findings` is empty when you found nothing. Severity: blocking breaks behaviour or an explicit rule of "
             "the project and must change before the merge; major is real and worth fixing; minor is a nit or an "
             "improvement. Then reply with the one word: done."]
    return "\n\n".join(told) + "\n"


def _again(name: str, rereview: dict[str, Any], earlier: dict[str, Any] | None) -> str:
    """What a lens that runs again in an incremental review is told: what moved, the person's words, its own earlier
    findings and where the author answered them. In code mode each earlier finding carries its key and the build's
    answer to it (`rereview["answers"]`, by key), and a finding the lens reports again names that key (`again`), so the
    bar knows it from round to round. A lens that was not in the earlier review reviews it all."""
    if rereview.get("review") != "incremental" or earlier is None or not any(
            e.get("name") == name and e.get("reported") is True for e in earlier.get("lenses", [])):
        return ""
    mine = [f for f in earlier.get("findings", []) if name in f.get("lenses", [])]
    author = rereview.get("author", "")
    code = rereview.get("mode") != "design"
    what = "the change" if code else "the design"
    if code:  # the build's answers are beside each finding: they are by key, and nowhere else
        answers = rereview.get("answers") or {}
        listed = [f"- `{key(f)}` {line[2:]}" + (f" Rule: {f['rule']}." if f.get("rule") else "")
                  + (f" The build: {answers[key(f)]['answer']}, {answers[key(f)]['why'].rstrip('.')}."
                     if key(f) in answers else " The build gave no answer to it.")
                  for f, line in zip(mine, lines(mine))]
        said = (f"The build's report of its round is `{author}`. " if author else "")
    else:
        listed = lines(mine)
        said = f"The author answered them in `{author}`. " if author else "The author said nothing on them. "
    return (f"This is a re-review. Since the last review {what} moved as "
            f"`git diff {rereview.get('since', '')} HEAD` shows, and the person said: {rereview.get('words') or 'nothing'}. "
            "Your earlier findings: " + ("\n" + "\n".join(listed) + "\n" if mine else "none. ") + said
            + f"Say for each whether the change resolves it or the {'build' if code else 'author'}'s reason holds; "
            "report again, at its severity, each that neither does"
            + (", with `again`: its key, and its rule as before (only a finding you name by `again` is the one the "
               "build answered; give a different defect a rule of its own)" if code else "")
            + ". Then review what moved, and report on an untouched part only what the move breaks.")


def _with_habit(cfg: config_mod.Config, called: dict[str, Any], decided: dict[str, Any]) -> str:
    """The bar habit's rule: when the person gave reasons since the last review (`decided["words"]`), the lens of the
    practice that owns the habit (`practices.bar_habit_owner`) runs, in either mode, to judge them; added to the lenses
    when the change did not call for it, unless the project switched it off. Its name, or "" when there is none to run."""
    owner = practices_mod.bar_habit_owner(cfg) if decided.get("words") else None
    if owner is None or owner.name in {s["name"] for s in called["skipped"]}:
        return ""
    why = "the person gave reasons since the last review, and its practice owns the bar habit"
    if owner.name not in {c["name"] for c in called["lenses"]}:
        called["lenses"].append({"name": owner.name, "skill": "factory:lens-practice", "mode": owner.mode, "why": why,
                                 "guidance": guidance_for(cfg)("lens-practice"), "practice": owner.name})
    decided["lenses"] = [e for e in decided["lenses"] if e["name"] != owner.name] + [
        {"name": owner.name, "rerun": True, "why": why}]
    return owner.name


def _lessons(plan: dict[str, Any]) -> str:
    """What the habit's lens is asked besides its review: each reason the person gave, judged for the bar."""
    open_ = "\n".join(f"- {key}: {title}" for key, title in plan["bar_tasks"]) or "none"
    return ("The person sent the work back since the last review, saying: " + plan["words"] + "\n\nEach reason they "
            'gave is a lesson for the bar. Add to your answer "lessons": a list with one entry per reason, '
            '{"reason": "<the reason in a few words>", "words": "<their words it comes from>", "rule": "<the id of '
            'the rule of your practice that covers it, or empty>", "same_as": "<the id of the open bar task below '
            'that holds the same reason, or empty>"}. A reason a rule covers is a miss of that rule: report the '
            "work's miss as a finding too. The open bar tasks:\n" + open_)


def write_plan(cfg: config_mod.Config, root: Path, out: Path, *,
               rereview: Callable[[list[dict[str, Any]]], dict[str, Any] | None] = lambda chosen: None,
               before: list[Path] | tuple[Path, ...] = (), design: Path | None = None,
               bar_tasks: Callable[[], list[tuple[str, str]]] = lambda: []) -> dict[str, Any]:
    """A review's run, written before its agent starts: the inputs every lens reads, the lenses called for, which of
    them run (`rerun`; the rest are carried from the earlier report, as `rereview` decides for the chosen lenses:
    `flow.review_plan`'s answer, or None for a first, full review), in batches of `at_once`, and each running lens's
    whole prompt. `out` gets the plan (PLAN) and, later, each lens's answer.

    The mode is the input's. Code (the review gate): the branch's diff, changed files and commit messages, under the
    git dir, and the lenses the diff calls for. Design (`design`, the design review): the design file, and the lenses
    its Files table calls for (`for_design`); the rules read are those of the folders the table names.

    `before`: the step's earlier attempts' folders, newest first. A lens that already answered the same prompt at the
    same head in one of them keeps that answer (`answered_before`) and is not launched again: a step run again after
    a lens died, or the world failed it, asks only what is missing. When the person gave reasons since the last review,
    the lens whose practice owns the bar habit runs (`_with_habit`) and is handed them with the open bar tasks
    (`bar_tasks`: (id, title) of each, asked only then). Raises ValueError when the branch's base cannot be found
    (code), or the design file cannot be read (design)."""
    branch = cfg.default_branch
    base = _base(root, branch)
    git_dir = _git(root, "rev-parse", "--absolute-git-dir")
    if git_dir is None or (base is None and design is None):
        raise ValueError(f"the branch's base against {branch} cannot be found in {root}")
    inputs = Path(git_dir.strip()) / INPUTS
    shutil.rmtree(inputs, ignore_errors=True)
    inputs.mkdir(parents=True)
    out.mkdir(parents=True, exist_ok=True)
    for old in [*out.glob("lens-*.json"), out / PLAN]:
        old.unlink(missing_ok=True)  # an earlier plan's answers are not this one's
    if design is not None:
        from . import designscope

        path = design if design.is_absolute() else root / design
        try:
            text = path.read_text()
        except OSError as e:
            raise ValueError(f"the design {design} cannot be read: {e}") from e
        rel = path.resolve().relative_to(root.resolve()).as_posix()
        rows, _ = designscope.table(text)
        files = [rel, *(r.path for r in rows)]
        called = for_design(cfg, text, guidance=guidance_for(cfg))
        why_none = "the design calls for no lens"
    else:
        (inputs / "diff.patch").write_text(_git(root, "diff", f"{base}...HEAD") or "")
        names = _git(root, "diff", "--name-only", "-z", "--no-renames", f"{base}...HEAD")
        files = [n for n in (names or "").split("\0") if n]
        (inputs / "files.txt").write_text("".join(f"{f}\n" for f in files))
        (inputs / "log.txt").write_text(_git(root, "log", "--format=%s%n%b", f"{base}..HEAD") or "")
        found = diff(root, branch)
        called = (calls_for(cfg, "code", paths=found[0], added=found[1], guidance=guidance_for(cfg)) if found
                  else calls_for(cfg, "code", guidance=guidance_for(cfg))) if files else \
            {"complete": True, "lenses": [], "skipped": []}
        why_none = f"the branch changes nothing against {branch}"
    decided = rereview(called["lenses"]) or plan_review(called["lenses"], earlier=None, asked_full=False, moved=None,
                                                        moved_calls=set(), rules_moved=False, bar=())
    habit = _with_habit(cfg, called, decided)
    rerun = {e["name"]: e for e in decided["lenses"]}
    earlier = read_report(Path(decided["earlier"]))[0] if decided.get("earlier") else None
    plan: dict[str, Any] = {
        "mode": "design" if design is not None else "code", "root": str(root), "base_branch": branch,
        "inputs": str(inputs), "head": (_git(root, "rev-parse", "--short=12", "HEAD") or "").strip(),
        "base": (base or "")[:12], "review": decided["review"], "why": decided["why"] if files else why_none,
        "complete": called["complete"], "skipped": called["skipped"], "earlier": decided.get("earlier", ""),
        "files": files, "lenses": [], "habit": habit, "words": str(decided.get("words") or ""),
        "run": str(decided.get("run") or ""), "subject": str(decided.get("subject") or ""),
        "bar_tasks": [list(t) for t in bar_tasks()] if habit else []}
    if design is not None:
        plan["design"] = files[0]
    rules, guidance = rules_files(root, files), guidance_for(cfg)(f"review-{plan['mode']}")
    for lens in called["lenses"]:
        again = rerun.get(lens["name"], {"rerun": True, "why": lens["why"]})
        entry = {**lens, "rerun": bool(again["rerun"]), "rerun_why": again["why"], "prompt": "", "answer": ""}
        if entry["rerun"]:
            entry["answer"] = str(answer_path(out, lens["name"]))
            entry["prompt"] = str(inputs / f"lens-{lens['name']}.prompt.md")
            told = "\n\n".join(t for t in (_again(lens["name"], {**decided, "mode": plan["mode"]}, earlier),
                                           _lessons(plan) if lens["name"] == habit else "") if t)
            text = _prompt(entry, plan, rules, guidance, told)
            Path(entry["prompt"]).write_text(text)
            # what was asked, apart from where the answer goes: the same question at the same head has the same answer
            entry["asked"] = hashlib.sha256(text.replace(entry["answer"], "").encode()).hexdigest()
            if kept := _answered_before(before, lens["name"], plan["head"], entry["asked"]):
                shutil.copyfile(kept, entry["answer"])
                entry["answered_before"] = str(kept)
        plan["lenses"].append(entry)
    running = [e["name"] for e in plan["lenses"] if e["rerun"] and not e.get("answered_before")]
    plan["at_once"] = max(called.get("at_once") or len(running), 1)  # calls_for's: the setting, else every lens
    plan["batches"] = batches(running, plan["at_once"])
    (out / PLAN).write_text(json.dumps(plan, indent=2) + "\n")
    return plan


def _answered_before(before: list[Path] | tuple[Path, ...], name: str, head: str, asked: str) -> Path | None:
    """The valid answer lens `name` gave to the same prompt (`asked`) at the same head in an earlier plan, or None."""
    for folder in before:
        plan = read_plan(folder)[0]
        entry = next((e for e in (plan or {}).get("lenses", []) if e.get("name") == name and e.get("asked") == asked),
                     None)
        if plan is None or entry is None or plan.get("head") != head or not entry.get("answer"):
            continue
        try:
            answer = json.loads(Path(entry["answer"]).read_text())
        except (OSError, ValueError):
            continue
        if not answer_problems(answer, plan.get("mode", "code") == "code"):
            return Path(entry["answer"])
    return None


def read_plan(out: Path) -> tuple[dict[str, Any] | None, str]:
    plan, why = read_report(out / PLAN)
    return (plan, "") if plan is not None else (None, f"{why}: run `factory lenses --plan {out}` first")


def answer_problems(answer: object, code: bool = False) -> list[str]:
    """Why a lens's answer is off its shape (ANSWER; `code`: a code review's, `answer_shape("code")`, where each finding
    names its `rule`, what its key is made of), [] when it keeps it."""
    if not isinstance(answer, dict):
        return ["the answer is not a JSON object"]
    found = []
    findings = answer.get("findings")
    if not isinstance(findings, list) or not all(isinstance(f, dict) for f in findings):
        return ["`findings` is a list of objects (empty when there are none)"]
    for n, item in enumerate(findings, 1):
        if item.get("severity") not in SEVERITIES:
            found.append(f"finding {n}: `severity` is one of {', '.join(SEVERITIES)}")
        for key_ in ("place", "finding", *(["rule"] if code else [])):
            if not (isinstance(item.get(key_), str) and item[key_].strip()):
                found.append(f"finding {n}: `{key_}` says it")
        for key_ in ("fix", "rule", "again"):
            if not isinstance(item.get(key_, ""), str):
                found.append(f"finding {n}: `{key_}` is text")
    if not (isinstance(answer.get("looked_at"), str) and answer["looked_at"].strip()):
        found.append("`looked_at` says what the lens read")
    lessons = answer.get("lessons", [])
    if not isinstance(lessons, list) or not all(isinstance(x, dict) for x in lessons):
        return [*found, "`lessons` is a list of objects"]
    for n, lesson in enumerate(lessons, 1):
        if not (isinstance(lesson.get("reason"), str) and lesson["reason"].strip()):
            found.append(f"lesson {n}: `reason` says it in a few words")
        found += [f"lesson {n}: `{k}` is text" for k in ("words", "rule", "same_as")
                  if not isinstance(lesson.get(k, ""), str)]
    return found


def check_lenses(out: Path) -> list[str]:
    """`factory lenses --check-lens`: why the review's run is not done, [] when it is. Each lens the plan runs, launched
    or not, has a valid answer file and, in code mode (the gate, which changes nothing), the work is as the plan read
    it (`as_reviewed`); a design review applies its findings to the design, so its work moves."""
    plan, why = read_plan(out)
    if plan is None:
        return [why]
    found = []
    for entry in (e for e in plan["lenses"] if e["rerun"]):
        path = Path(entry["answer"])
        if not path.is_file():
            found.append(f"{entry['name']}: no answer at {path}")
            continue
        try:
            answer = json.loads(path.read_text())
        except ValueError as e:
            found.append(f"{entry['name']}: {path.name} is not JSON ({e})")
            continue
        found += [f"{entry['name']}: {problem}" for problem in answer_problems(answer, plan.get("mode", "code") == "code")]
    return found + (as_reviewed(Path(plan["root"]), plan) if plan.get("mode", "code") == "code" else [])


def _same(finding: dict[str, Any]) -> tuple[str, str]:
    return finding["place"].strip(), " ".join(finding["finding"].lower().rstrip(".").split())


def finding_id(finding: dict[str, Any]) -> str:
    """A finding's stable id: a digest of its lenses, place and problem (`_same`), the same each time the report is
    built from the same answers. A design review's orchestrator marks what it applied by it."""
    said = "\n".join([",".join(finding["lenses"]), *_same(finding)])
    return hashlib.sha256(said.encode()).hexdigest()[:12]


MARKS = ("applied", "why")  # what a design review's orchestrator adds to a finding in the report: kept by its id


def _marks(path: Path) -> dict[str, dict[str, Any]]:
    """The orchestrator's marks on the report's findings, by id, from the report as it stands ({} when none)."""
    report = read_report(path)[0] if path.is_file() else None
    return {f["id"]: {k: f[k] for k in MARKS if k in f} for f in (report or {}).get("findings", [])
            if isinstance(f, dict) and isinstance(f.get("id"), str)}


def about(finding: dict[str, Any]) -> tuple[str, str]:
    """What a finding is about, the part of its key code reads (`fingerprint`): the rule it names (case and spacing
    aside) and its file (the first path its place names, its lines left out; the place itself when it names none). Never
    its words: a reviewer words one finding afresh each round, and its lines move with the code."""
    place = str(finding.get("place") or "")
    named = places(place)
    return " ".join(str(finding.get("rule") or "").lower().split()), named[0] if named else " ".join(place.split())


def fingerprint(finding: dict[str, Any], taken: set[str]) -> str:
    """A code review's key for a finding no earlier one is (`_keyed`): a digest of its lenses and what it is about
    (`about`), the way a code-scanning tool tracks one issue across runs by its rule id and location; the second of a
    kind in one report is told apart by its count, as theirs is, so no two findings share a key (`taken`: the keys
    already given). One with no rule (the gate's own SPECS_CHECK, a finding an older report carries) is no identity of
    a file: its words are (`_same`)."""
    what = about(finding)
    said = "\n".join([",".join(finding["lenses"]), *(what if what[0] else _same(finding))])
    n, found = 1, hashlib.sha256(said.encode()).hexdigest()[:12]
    while found in taken:
        n += 1
        found = hashlib.sha256(f"{said}\n{n}".encode()).hexdigest()[:12]
    return found


SAME = "again"  # what the report marks a finding that is its earlier one by the lens's word, or carried as it stood:
# such a finding, or one with no rule (keyed by its own words: `matched`), carries the build's answer to the person


def matched(finding: dict[str, Any]) -> bool:
    """Whether a code review's finding holds its key by what it is about alone (`about`: its rule and file, by `_keyed`
    or `fingerprint`), its lens never naming it `again` (SAME): what that key went to the build for may have been
    another finding of the same rule and file. One with no rule is keyed by its words, so it is that finding (`merged`
    gives a finding with no rule the rule of one that joins it, so a key held by rule and file stays matched)."""
    return not finding.get(SAME) and bool(about(finding)[0])


def _keyed(findings: list[dict[str, Any]], name: str, earlier: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A lens's findings as the report holds them: each with its lens, and as its `id` the key of one of the lens's own
    earlier findings (`earlier`) it is again, each earlier key taken once: first the one it names (`again`; marked SAME,
    so the build's answer to that key goes with it), then, for one it calls new, the first earlier finding about the
    same rule and file (`about`, never an empty rule): it keeps that key's count, so rewording does not reset it, but
    not its answer, which was to a finding the lens did not name. Any other `again` is dropped; a finding with no
    earlier key gets its own after the merge (`fingerprint`)."""
    free = {key(f): about(f) for f in earlier}
    out = [{**{k: v for k, v in f.items() if k != "again"}, "lenses": [name]} for f in findings]
    for f, said in zip(out, findings):
        if (again := said.get("again")) in free:
            del free[again]
            f["id"], f[SAME] = again, True
    for f in out:
        what = about(f)
        if "id" not in f and what[0] and (k := next((k for k, a in free.items() if a == what), None)) is not None:
            del free[k]
            f["id"] = k
    return out


def merged(findings: list[dict[str, Any]], order: list[str]) -> list[dict[str, Any]]:
    """One finding per place and problem (the same words, case and spacing aside), and per key (an `id` it carries: a
    finding reported again, or one a carried lens holds): a key only joins findings, so one that carries it gives it to
    those it joins, and two that carry different keys stay apart. At the highest severity any lens gave it, naming
    every lens that raised it (in `order`); blocking first. Nothing is judged or dropped."""
    kept_all: list[dict[str, Any]] = []
    by: dict[str | tuple[str, str], dict[str, Any]] = {}
    for f in findings:
        fid, same = f.get("id"), _same(f)
        kept = by.get(fid) if fid else None
        if kept is None and (near := by.get(same)) is not None and not (fid and near.get("id")):
            kept = near
        if kept is None:
            kept = {**f, "lenses": []}
            kept_all.append(kept)
        if fid:
            kept["id"] = fid
            by[fid] = kept
            if f.get(SAME):  # the lens named it as its earlier finding: the one it joins is that finding too
                kept[SAME] = True
            if f.get("rule") and not kept.get("rule"):  # a key held by rule and file stays `matched` when it joins
                kept["rule"] = f["rule"]
        by.setdefault(same, kept)
        kept["lenses"] = [n for n in order if n in {*kept["lenses"], *f["lenses"]}]
        kept["severity"] = min(kept["severity"], f["severity"], key=SEVERITIES.index)
        kept["fix"] = kept.get("fix") or f.get("fix", "")
    return sorted(kept_all, key=lambda f: SEVERITIES.index(f["severity"]))


def _keep_lessons(plan: dict[str, Any], out: Path, lessons: list[dict[str, Any]]) -> None:
    """The bar habit's tasks, kept for the flow to file (tasks.steps.KEPT_TASKS): what an earlier round kept, then a
    task per lesson no rule covers: the open bar task it is the same as, raised (`BAR_TWICE`; filing raises one open
    under its title), or a new one. A lesson a rule covers is that rule's miss, a finding of the lens, and no task."""
    from .tasks import steps as task_steps

    kept: list[dict[str, Any]] = []
    if plan.get("earlier"):
        try:
            kept = json.loads((Path(plan["earlier"]).parent / task_steps.KEPT_TASKS).read_text()).get("tasks", [])
        except (OSError, ValueError, AttributeError):
            kept = []
    titles = dict(tuple(t) for t in plan.get("bar_tasks", []))
    said = f"Given when the work on {plan.get('subject') or 'this run'} was sent back (run {plan.get('run') or '?'})."
    for lesson in lessons:
        if lesson.get("rule"):
            continue
        body = f"{lesson.get('words') or lesson['reason']}\n\n{said}"
        same = titles.get(lesson.get("same_as", ""))
        kept.append({"title": same, "body": body, "priority": task_steps.BAR_TWICE} if same else
                    {"title": f"{task_steps.BAR}{lesson['reason']}", "body": body})
    if kept:
        seen: set[str] = set()
        unique = [t for t in kept if not (t["title"].lower() in seen or seen.add(t["title"].lower()))]
        (out / task_steps.KEPT_TASKS).write_text(json.dumps({"tasks": unique}, indent=2) + "\n")


def build_report(cfg: config_mod.Config, out: Path, save: bool = True) -> dict[str, Any]:
    """`factory lenses --report`: the review's report (REPORT) from the plan and the answers, saved in `out` (unless
    not `save`: what a check compares the kept report with). A lens
    the plan carries stands with its findings as the earlier report has them; in code mode, a requirement whose cited
    test the change edits while it leaves the requirement alone is the gate's own finding (SPECS_CHECK), and a finding a
    re-run lens reports again (`again`, else the same rule and file) keeps the key of its earlier one (`_keyed`), so the
    bar knows it from round to round. Each finding has its `id` (that key; else, in code mode, what it is about,
    `fingerprint`; in design mode its words, `finding_id`); the marks the earlier report and a report already in `out` hold
    on an id (MARKS: a design review's `applied` and `why`) are kept, and nothing else of it: the findings are the
    answers'. Raises ValueError while `check_lenses` finds the run not done."""
    if problems := check_lenses(out):
        raise ValueError("; ".join(problems))
    plan = read_plan(out)[0]
    assert plan is not None
    earlier = read_report(Path(plan["earlier"]))[0] if plan.get("earlier") else None
    code = plan.get("mode", "code") == "code"
    entries, findings, summary, lessons = [], [], "", []
    for e in plan["lenses"]:
        if e["rerun"]:
            answer = json.loads(Path(e["answer"]).read_text())
            lessons += answer.get("lessons", [])
            entries.append({"name": e["name"], "reported": True, "why": e["rerun_why"], "looked_at": answer["looked_at"]})
            # a design review's marks stand by id: only the code mode carries a key, so no mark passes to a finding
            mine = [f for f in (earlier or {}).get("findings", []) if e["name"] in f.get("lenses", [])] \
                if code else []
            findings += _keyed(answer["findings"], e["name"], mine)
            summary = summary or str(answer.get("summary") or "")
            continue
        before = next((x for x in (earlier or {}).get("lenses", []) if x.get("name") == e["name"]), {})
        entries.append({"name": e["name"], "reported": True, "carried": True, "why": e["rerun_why"],
                        **({"looked_at": before["looked_at"]} if before.get("looked_at") else {})})
        # a carried finding stands as the earlier report has it, its key with it (SAME in code mode: it is that finding)
        findings += [{**f, "lenses": [e["name"]], **({SAME: True} if code and f.get("id") else {})}
                     for f in (earlier or {}).get("findings", []) if e["name"] in f.get("lenses", [])]
    root = Path(plan["root"])
    if code and (root / cfg.specs.dir).is_dir():
        entries.append({"name": SPECS_CHECK, "reported": True,
                        "looked_at": f"the `Proven by:` lists in {cfg.specs.dir}/"})
        from . import specs
        findings += [{"lenses": [SPECS_CHECK], "severity": "major", "place": f"{spec} `{slug}`",
                      "finding": f"the change edits {test.partition('::')[0]}, which this requirement cites as its "
                                 "proof, and leaves the requirement as it was",
                      "fix": "say in the requirement what the test now proves, or why it still proves it as written"}
                     for spec, slug, test in specs.citing(root, cfg.specs.dir, cfg.tasks_id_pattern, plan["files"])
                     if spec not in plan["files"]]
    if save:  # a check that compares builds it in memory and keeps nothing
        _keep_lessons(plan, out, lessons)
    order = [e["name"] for e in entries]
    # the marks stand by id: the earlier report's (a carried finding was judged there), then this one's
    marks = {**(_marks(Path(plan["earlier"])) if plan.get("earlier") else {}), **_marks(out / REPORT)}
    found = merged(findings, order)
    taken = {f["id"] for f in found if f.get("id")}
    for f in found:  # a code review's key is what the finding is about (`fingerprint`); a design review's, its words
        if not f.get("id"):
            f["id"] = fingerprint(f, taken) if code else finding_id(f)
            taken.add(f["id"])
    report = {"head": plan["head"], "base": plan["base"], "review": plan["review"], "why": plan["why"],
              "complete": plan["complete"], "summary": summary or str((earlier or {}).get("summary") or ""),
              "lenses": entries, "skipped": [{"name": s["name"], "why": s["why"]} for s in plan["skipped"]],
              "findings": [{**f, **marks.get(f["id"], {})} for f in found]}
    if code:  # where each finding is, against the diff the lenses read: the bar's to hold
        report = scoped(report, root)
    if save:
        (out / REPORT).write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv: list[str], cfg: config_mod.Config, out: Callable[[str], None] = print) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="factory lenses", description=__doc__.split("\n\n")[0])
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--changed", action="store_true", help="the branch's diff against --base")
    ap.add_argument("--design", type=Path, help="a design file: the lenses it calls for; with --plan, the review of it")
    what.add_argument("--plan", nargs="?", const="", metavar="FOLDER",
                      help=f"a review's run: inputs, the lenses that run and their prompts ({PLAN} in FOLDER; default "
                           f"the git dir's {INPUTS}); of the branch's diff, or of the --design file")
    what.add_argument("--check-lens", type=Path, metavar="FOLDER", help="every lens the plan runs left a valid answer")
    what.add_argument("--report", type=Path, metavar="FOLDER", help=f"the review's {REPORT} from the plan and the answers")
    what.add_argument("--render", type=Path, metavar="FILE", help=f"print the `## Review gate` block of a {REPORT}")
    what.add_argument("--answers", type=Path, metavar="FOLDER",
                      help=f"the build's {ANSWERS} in FOLDER: an empty one when the bar sent it nothing, else exit 1 naming "
                           "the keys it owes when it kept none (the build's `after`)")
    ap.add_argument("--fix", default="", help="with --render: the severities at the bar besides blocking, e.g. major")
    ap.add_argument("--base", default=cfg.default_branch, help="the branch the diff is against (default: the default branch)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    chose = [args.changed, args.plan is not None, args.check_lens, args.report, args.render, args.answers]
    if sum(map(bool, chose)) + bool(args.design and args.plan is None) != 1:
        ap.error("give one of --changed, --design, --plan, --check-lens, --report, --render, --answers (--design may go "
                 "with --plan)")
    if args.answers:
        from . import runlog

        run = runlog.get(run_id) if (run_id := os.environ.get("FACTORY_RUN", "")) else None
        try:  # in a flow's build (FACTORY_RUN), what the bar sent it is the run's record; by hand, nothing
            out(keep_answers(args.answers, owed_answers(run)))
        except ValueError as e:
            out(f"factory lenses: {e}")
            return 1
        return 0
    if args.plan is not None:
        return _plan(cfg, args.plan, out, args.design)
    if args.check_lens:
        if problems := check_lenses(args.check_lens):
            out("The review is not done:")
            out("\n".join(f"- {p}" for p in problems))
            out(f"Launch each lens named, with its prompt file as {PLAN} gives it, and wait for its answer; then say "
                "you are done.")
            return 1
        out("every lens the plan runs answered")
        return 0
    if args.report:
        try:
            report = build_report(cfg, args.report)
        except ValueError as e:
            out(f"factory lenses: {e}")
            return 1
        out(str(args.report / REPORT))
        out("\n".join(f"- {e['name']}: {verdict(report, e['name'])}" for e in report["lenses"]))
        return 0
    if args.render:
        report, why = read_report(args.render)
        if report is None:
            out(f"factory lenses: {why}")
            return 1
        out(render(report, bar_of(args.fix)).rstrip("\n"))
        return 0
    guidance = guidance_for(cfg)
    if args.design:
        if not args.design.is_file():
            out(f"factory lenses: no design file {args.design}")
            return 1
        text = args.design.read_text()
        found = for_design(cfg, text, guidance)
    else:
        got = diff(cfg.root, args.base)
        found = (calls_for(cfg, "code", paths=got[0], added=got[1], guidance=guidance) if got
                 else calls_for(cfg, "code", guidance=guidance))
        if plan := _rereview(cfg, found["lenses"]):  # a gate that runs again: what it reviews, decided here
            found["plan"] = plan
    if args.json:
        out(json.dumps(found, indent=2))
        return 0
    for lens in found["lenses"]:
        out(f"runs     {lens['name']} ({lens['skill']}): {lens['why']}")
    for lens in found["skipped"]:
        out(f"skipped  {lens['name']}: {lens['why']}")
    if not found["complete"]:
        out("incomplete: what the change touches could not be fully known, so the reviewers that need it run")
    if plan := found.get("plan"):
        out(f"{plan['review']}: {plan['why']}")
        for lens in plan["lenses"]:
            out(f"{'again' if lens['rerun'] else 'carried'}  {lens['name']}: {lens['why']}")
    return 0


def _rereview(cfg: config_mod.Config, chosen: list[dict[str, Any]], mode: str = "code") -> dict[str, Any] | None:
    """In a flow's step that ran before (FACTORY_RUN, FACTORY_STEP): what it reviews again (`flow.review_plan`), in
    the review's `mode`, with the build's answers by key since the person last answered (`answers_of`)."""
    from . import flow, runlog

    run = runlog.get(os.environ.get("FACTORY_RUN", ""))
    step = os.environ.get("FACTORY_STEP", "")
    if run is None or not step:
        return None
    with flow.at_ref(cfg.root, config_mod.revision(cfg.root, cfg.default_branch, run.id)) as project:
        plan = flow.review_plan(project, run, step, cfg.root, chosen, mode)
    answers = {k: a for k, (_, a) in answers_of(run, answered_at(run))[0].items()}
    # the author's account (the step's input `author`) and the answers, handed to a lens only beside its own findings
    return plan and {**plan, "author": os.environ.get("FACTORY_IN_AUTHOR", ""), "answers": answers, "run": run.id,
                     "subject": run.subject}


def _open_bar_tasks(cfg: config_mod.Config) -> list[tuple[str, str]]:
    """(id, title) of each open bar task on the project's board (tasks.steps.BAR), for the habit's lens; none when the
    project has no tracker."""
    from .tasks import steps as task_steps

    try:
        _, _, _, tracker = task_steps.context(os.environ, cfg.root)
        return [(t.key, t.title) for t in tracker.tasks()
                if not t.is_closed and t.title.lower().startswith(task_steps.BAR.lower())]
    except task_steps.StepError:
        return []


def _attempts_before() -> list[Path]:
    """In a flow's step (FACTORY_RUN, FACTORY_STEP, FACTORY_ATTEMPT): its earlier attempts' folders, newest first."""
    from . import outputs

    run, step = os.environ.get("FACTORY_RUN", ""), os.environ.get("FACTORY_STEP", "")
    attempt = os.environ.get("FACTORY_ATTEMPT", "")
    if not (run and step and attempt.isdigit()):
        return []
    return [outputs.folder(run, step, n) for n in range(int(attempt) - 1, 0, -1)]


def _plan(cfg: config_mod.Config, folder: str, out: Callable[[str], None], design: Path | None = None) -> int:
    """`factory lenses --plan [FOLDER] [--design FILE]`: write the review's run (`write_plan`) and say what it runs."""
    root = cfg.root
    git_dir = _git(root, "rev-parse", "--absolute-git-dir")
    where = Path(folder) if folder else Path((git_dir or ".").strip()) / INPUTS
    try:
        mode = "code" if design is None else "design"
        plan = write_plan(cfg, root, where, rereview=lambda chosen: _rereview(cfg, chosen, mode),
                          before=_attempts_before(), design=design, bar_tasks=lambda: _open_bar_tasks(cfg))
    except ValueError as e:
        out(f"factory lenses: {e}")
        return 1
    out(f"{where / PLAN}: {plan['review']}, because {plan['why']}")
    for e in plan["lenses"]:
        said = "answered" if e.get("answered_before") else "runs" if e["rerun"] else "carried"
        out(f"{said}  {e['name']}: {e['rerun_why']}"
            + (f" (its answer at this head kept from {e['answered_before']})" if e.get("answered_before") else ""))
    out("batches: " + (" then ".join(", ".join(b) for b in plan["batches"]) or "none"))
    return 0
