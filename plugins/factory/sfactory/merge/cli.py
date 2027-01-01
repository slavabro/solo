"""`factory pr checks <n>`: run the full tests on its head and wait for them; `factory pr unasked <n>`: does it land without asking again;
`factory pr queue <n>` (or `land`), `factory pr landed <n>`, `factory pr lane` and `factory pr queued`: the lane onto the
default branch. See docs/designs/merge-gate.md."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

from ..causes import TEMPFAIL
from .. import cliparse
from .. import config as config_mod
from .. import engine as install
from ..events import commit_of, git_conflicts
from . import checks as head_checks
from . import lane as lane_mod
from . import queue as lane_queue
from . import rollouts
from . import unasked as unasked_mod
from ..ci import control as ci_control
from ..ci.providers import ProviderError
from .forge import ForgeError
from .github import GitHubForge
from .gitrepo import PlainGit
from .settings import command_hold, policy

trusted_config = config_mod.trusted  # the one reader: a pull request cannot change the rules it is judged by


IDLE = "idle"  # `queued`'s word in a flow step: the lane has nothing to do


def ci_configured(cfg: config_mod.Config) -> Callable[[], bool]:
    """Whether CI runs here at all, asked when a head has no checks: the one rule every face shows too
    (ci/fulltests.py `runs_here`), on the default branch."""
    from ..ci import fulltests, providers

    return lambda: fulltests.runs_here(providers.for_project(cfg.root, cfg.ci), GitHubForge(cfg.root),
                                       cfg.default_branch)[0]


def ci_log(cfg: config_mod.Config) -> Callable[[str], str]:
    """The failed jobs' log of a commit, read from the project's CI system (`[ci]`), as each one's excerpt
    (`[logs] excerpt_lines`)."""
    from ..ci import providers

    return lambda head: providers.for_project(cfg.root, cfg.ci).failed_logs(head, cfg.logs.excerpt_lines)


def parser(repo: Path | None = None) -> argparse.ArgumentParser:
    """`factory pr`'s commands: the flow's script steps run them, never an agent (guard.py refuses the whole family)."""
    ap = cliparse.Parser(prog="factory pr", description=__doc__)
    sub = ap.add_subparsers(dest="action", required=True)
    checks = sub.add_parser("checks", help="run the full tests on the pull request's head, read once: started on a "
                            "head with none; 0 passed, 1 red (the failed jobs' log is printed last), closed or refused, "
                            "75 the world ended a job again; not yet, a flow step waits for CI to finish on its commit "
                            "(exit 0, its result says so), and by hand it says so and exits 75")
    checks.add_argument("number", type=int)
    queue = sub.add_parser("queue", aliases=["land"], help="put the pull request in the lane at its head now (the "
                           "yes): it lands after the ones before it, on its own candidate's checks (`factory pr landed` "
                           "waits for it)")
    queue.add_argument("number", type=int)
    queue.add_argument("--first", action="store_true", help="mark it to go first: it jumps the line and may pass a held "
                       "lane (a revert, an urgent fix; keep it rare)")
    lane = sub.add_parser("lane", help="land what is queued, one after another, in one pass: exit 0 when nothing is "
                          "left or the lane holds; a candidate's checks not known yet, a flow step waits for CI to finish "
                          "on it (exit 0), and by hand it says so and exits 75")
    landed = sub.add_parser("landed", help="whether the lane landed the pull request and the rollout that carries it is "
                            "final, read once: 0 landed and healthy, 1 put out (the reason, and the log last) or its "
                            "rollout failed; not yet, a flow step waits for the lane's word on it (exit 0, its result "
                            "says what it waits for), and by hand it says so and exits 75")
    landed.add_argument("number", type=int)
    unasked = sub.add_parser("unasked", help="whether the change lands without asking the person again, by the "
                             "project's [landing] rules: keeps yes.md with the reason and reports `unasked` when it "
                             "does; always exit 0")
    unasked.add_argument("number", type=int)
    unasked.add_argument("--step", default="", help="the approval it is about (default: the one this flow step's "
                         "`exits.unasked` leads to)")
    queued = sub.add_parser("queued", help="the lane: each change in its order, with its state and why")
    queued.add_argument("--json", action="store_true")
    for p in (checks, queue, lane, landed, unasked, queued):
        p.add_argument("--repo", type=Path, default=repo or Path("."))
    return ap


def main(argv: list[str], repo: Path | None = None) -> int:
    args = parser(repo).parse_args(argv)
    repo = args.repo
    if project := os.environ.get("FACTORY_PROJECT"):  # a flow step with no checkout of its own reads the project's
        try:
            repo = install.checkout_of(project, repo)
        except LookupError:
            pass  # none is known: the folder given is read, and says why it is no checkout
    cfg = trusted_config(repo.resolve())
    pol = policy(cfg)
    forge = GitHubForge(cfg.root, policy=pol)
    hold = command_hold(cfg.merge.ci_hold, cfg.root) if cfg.merge.ci_hold else (lambda head: None)

    if args.action in ("queue", "land", "lane", "landed", "queued"):
        return lane_command(args, cfg, pol, forge)
    if args.action == "unasked":
        return unasked_command(args, cfg, pol, forge)
    if args.action == "checks":
        out = Path(os.environ["FACTORY_OUT"]) if os.environ.get("FACTORY_OUT") else None
        def failed_on(head: str) -> None:  # the commit it failed on: the step's cause names it
            if result := os.environ.get("FACTORY_RESULT"):
                Path(result).write_text(json.dumps({"summary": f"#{args.number} is red at {head[:7]}",
                                                    "facts": {"head": head}}))

        def ended(word: str) -> None:  # a flow step routes on the word (its `exits`): merged to the landing, conflict to the step that resolves it
            if result := os.environ.get("FACTORY_RESULT"):
                Path(result).write_text(json.dumps({"summary": f"#{args.number} {head_checks.ENDS[word]}",
                                                    "outcome": word}))

        from ..ci import providers

        ci, name = providers.for_project(cfg.root, cfg.ci), head_checks.STEP_NAME.format(args.number)
        code, head, url = head_checks.check_once(forge, args.number, pol, print, ci_log(cfg), git_conflicts(cfg.root),
                                                 hold, lambda seen: head_checks.keep(out, seen, args.number), out,
                                                 ci_configured(cfg), failed_on, ended,
                                                 start=lambda sha: ci.start(sha, name), forget=lambda: ci.forget(name),
                                                 ended=ci.ended)
        if code is not None:
            return code
        return waits(f"#{args.number} waits for the full tests on {head[:12]}", {"commit": commit_of(head)}, about=url)
    return 2


def unasked_command(args: argparse.Namespace, cfg: config_mod.Config, pol, forge: GitHubForge) -> int:
    try:
        head = forge.pull_request(args.number).head
    except ForgeError as e:
        print(f"ASK: the pull request could not be read ({e})")
        return 0
    run_id = os.environ.get("FACTORY_RUN", "")
    step = args.step or unasked_mod.asked_at(cfg, run_id, os.environ.get("FACTORY_STEP", ""))
    why = unasked_mod.decide(cfg, pol, forge, PlainGit(cfg.root), args.number, step, run_id, head)
    if not why:
        print(f"ASK: #{args.number} at {head[:10]} waits for your answer")
        return 0
    print(f"UNASKED: {why}")
    unasked_mod.keep(Path(os.environ["FACTORY_OUT"]) if os.environ.get("FACTORY_OUT") else None, why)
    if result := os.environ.get("FACTORY_RESULT"):
        Path(result).write_text(json.dumps({"summary": why, "outcome": unasked_mod.WORD}))
    return 0


def lane_command(args: argparse.Namespace, cfg: config_mod.Config, pol, forge: GitHubForge) -> int:
    if args.action == "queued":
        held, since = lane_queue.held(cfg.project)
        shown = lane_queue.entries(cfg.project)
        refused = ci_control.refused_drops(cfg.project)
        if args.json:
            print(json.dumps({"held": held, "since": since, "entries": [asdict(e) for e in shown],
                              "refused_drops": [{"name": n, "reason": r, "since": at,
                                                 "words": lane_mod.refused_words(n, r)}
                                                for n, (r, at) in refused.items()]},
                             indent=2))
            return 0
        print(f"LANE {cfg.default_branch}: " + (f"held since {since[:16]}: {held}" if held else "goes on"))
        for e in shown:
            print(f"   #{e.pr:<6} {e.state:<8} {e.reason}  {e.title}")
        for name, (reason, at) in refused.items():  # what the tests' start left, which the CI system will not drop
            print(f"   NOT DROPPED {name} since {at[:16]}: {lane_mod.refused_words(name, reason)}")
        if result := os.environ.get("FACTORY_RESULT"):  # a flow step routes on the word (its `exits`)
            from ..ci import providers

            try:
                work = lane_mod.pending(cfg.project, cfg.default_branch, forge, pol, ci_configured(cfg),
                                        rollouts.reader(cfg), PlainGit(cfg.root).contains,
                                        providers.for_project(cfg.root, cfg.ci).names_left)
            except (ForgeError, ProviderError) as e:  # the lane's own run says what it cannot read
                work = f"the forge could not be read ({e})"
            Path(result).write_text(json.dumps({"summary": work or "nothing to do", "outcome": "" if work else IDLE}))
        return 0
    if args.action == "landed":
        # a flow step routes on the word (its `exits`), and its cause names the facts
        def outcome(word: str, summary: str, facts: dict[str, str], cause: str) -> None:
            if result := os.environ.get("FACTORY_RESULT"):  # a declared cause: the same failure again shares its key
                Path(result).write_text(json.dumps({"summary": summary, "outcome": word, "facts": facts,
                                                    **({"cause": cause} if cause else {})}))
        code = lane_mod.landing(cfg.project, args.number, print, outcome)
        if code is not None:
            return code
        return waits(f"#{args.number} waits for the lane's word on it", {"pr": str(args.number)})
    from ..ci import providers

    ci = providers.for_project(cfg.root, cfg.ci)
    lane = lane_mod.Lane(cfg.project, cfg.default_branch, forge, PlainGit(cfg.root), pol, cfg.landing, ci_log(cfg),
                         print, rollouts.reader(cfg), live=lambda rev: lane_mod.live_at(cfg.root, rev),
                         start=ci.start, configured=ci_configured(cfg), forget=ci.forget,
                         names_left=ci.names_left, ended=ci.ended)
    if args.action in ("queue", "land"):
        code = lane.enter(args.number, os.environ.get("FACTORY_RUN") or "cli", args.first)
        if code == 0 and (result := os.environ.get("FACTORY_RESULT")):  # the runner delivers it: landing starts now
            Path(result).write_text(json.dumps({"summary": f"#{args.number} is in the lane",
                                                "events": [{"event": lane_mod.QUEUED, "data": {"pr": str(args.number)}}]}))
        return code
    kept = Path(os.environ["FACTORY_OUT"]) / lane_mod.RERUNNING if os.environ.get("FACTORY_OUT") else None
    lane.rerunning = lane_mod.read_rerunning(kept)
    code, on = lane.run()
    lane_mod.keep_rerunning(kept, lane.rerunning)
    if code:
        return code
    owed = lane_mod.owed(cfg.project)
    told = "told " + ", ".join(f"#{w['data']['pr']}" for w in owed) if owed else "nothing owed"
    if on is not None:
        return waits(f"the lane waits for CI on {on.get('commit') or 'its candidate'} ({told})", on, owed, lane.about)
    if result := os.environ.get("FACTORY_RESULT"):  # the runner delivers them: the waiting runs go on
        Path(result).write_text(json.dumps({"summary": told, "events": owed}))
    return 0


def waits(says: str, match: dict[str, str], events: list[dict] | None = None, about: str = "") -> int:
    """Not yet: in a flow step, its result says what it waits for (the event its block names, with this data), the step
    stays open and runs again when the event comes (exit 0); `events` are sent meanwhile; `about`, the pull request it
    is about, which the engine listens to while it waits. Run by hand, it says so and exits 75 (run it again)."""
    if result := os.environ.get("FACTORY_RESULT"):
        Path(result).write_text(json.dumps({"summary": says, "waits": match, **({"events": events} if events else {}),
                                            **({"about": about} if about else {})}))
        print(f"WAITING: {says}")
        return 0
    print(f"NOT YET: {says} (exit {TEMPFAIL}: run it again)")
    return TEMPFAIL


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
