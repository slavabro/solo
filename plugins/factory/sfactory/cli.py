"""factory — Solo's command line. Its commands are declared once, in COMMANDS: `factory` alone lists the topics,
`factory TOPIC` a topic's commands and the engine's reads and actions in it, `factory COMMAND --help` one command, and
`factory find WORDS` searches them all (clihelp.py draws each from what is declared, never from text kept here)."""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import config as config_mod
from . import clihelp, cliparse, deprecations, efficiency, engine, sdlc, specs, taskfiles, topics, upgrade
from .clihelp import Command


def _root(path: Path | None) -> Path:
    base = path or Path.cwd()
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=base, capture_output=True, text=True)
    return Path(out.stdout.strip()) if out.returncode == 0 else base.resolve()


def _repo_after(argv: list[str], repo: Path | None) -> tuple[list[str], Path | None]:
    """`--repo PATH` given after the command's name, for the commands that take it there too."""
    if "--repo" in argv and argv.index("--repo") + 1 < len(argv):
        i = argv.index("--repo")
        return argv[:i] + argv[i + 2:], Path(argv[i + 1])
    return argv, repo


def task(argv: list[str], repo: Path | None) -> int:
    """`factory task …`: the factory's task system, or the repo's own commands when [tasks] system = "commands"."""
    argv, repo = _repo_after(argv, repo)  # also accepted after the subcommand
    # in a flow step, the run's own settings (a step's command names any of these, as the look names design-path);
    # `check` judges the files as they are
    cfg = (config_mod.load if argv[:1] == ["check"] else config_mod.governing)(_root(repo))
    from .tasks import cli as tasks_cli

    if argv[:1] == ["step"] or tasks_cli.uses_tracker(cfg):  # the tracker (docs/designs/backlog.md)
        return tasks_cli.main(argv, cfg)
    if cfg.tasks_system == "factory":  # the task files, until the project moves to a tracker (F-77)
        return taskfiles.main(argv, cfg.root)
    ap = cliparse.Parser(prog="factory task", description="file or find a task with the repo's [tasks] commands")
    sub = ap.add_subparsers(dest="action", required=True)
    tn = sub.add_parser("new", help="file a task: the repo's [tasks] new command")
    tn.add_argument("--title", required=True)
    tn.add_argument("--body-file", required=True, type=Path)
    tn.add_argument("--priority", default="2")
    sub.add_parser("exists", help="whether a task matches: the repo's [tasks] exists command").add_argument("query")
    args = ap.parse_args(argv)
    if args.action == "new":
        values = {"title": args.title, "body_file": str(args.body_file.resolve()), "priority": args.priority}
        template = cfg.new_task
    else:
        values = {"query": args.query}
        template = cfg.task_exists
    cmd = template
    for k, v in values.items():
        cmd = cmd.replace("{" + k + "}", shlex.quote(v))
    return subprocess.run(cmd, shell=True, cwd=cfg.root).returncode


def show_rules(name: str) -> int:
    """`factory rules [NAME]`: the factory's rules files, so a project's skills read them from their one owner."""
    from .practices import RULES_DIR as RULES

    files = sorted(RULES.glob("*.md"))
    if name:
        files = [f for f in files if f.stem == name]
        if not files:
            known = ", ".join(f.stem for f in sorted(RULES.glob("*.md")))
            print(f"factory rules: no rules named {name!r} (known: {known})", file=sys.stderr)
            return 1
    print("\n\n".join(f.read_text().rstrip() for f in files))
    return 0


def show_brief(args: argparse.Namespace) -> int:
    """`factory brief RUN`: built from the run's checkout when it is there (and kept), else as it was kept when the
    run started waiting (an engine run's worktree is gone by then; a light run never had one, only its own folder)."""
    from . import brief, flow, runlog

    run = runlog.get(args.run)
    if run is None:
        print(f"factory brief: no run `{args.run}`", file=sys.stderr)
        return 1
    step = args.step or (run.open_step.step if run.open_step else "")
    if not step:
        print(f"factory brief: run `{run.id}` waits for no decision (give --step)", file=sys.stderr)
        return 1
    found = None
    root = Path(run.root)
    if (root / ".git").exists():
        try:
            with flow.at_ref(root, config_mod.revision(root, run=run.id)) as project:  # the run's own, as the engine reads
                found = brief.build(project, run, step, write=not args.facts_only)
            brief.save(found)
        except (flow.FlowError, config_mod.ConfigError) as e:
            print(f"factory brief: {e}", file=sys.stderr)
            return 1
    found = found or brief.load(run.id, step)
    if found is None:
        print(f"factory brief: run `{run.id}`'s checkout is gone and no brief was kept for {step}", file=sys.stderr)
        return 1
    print(json.dumps(found, indent=2) if args.json else brief.text(found))
    return 0


def show_inbox(as_json: bool) -> int:
    from . import brief
    from . import flow as flow_mod

    items = brief.waiting()
    if as_json:
        print(json.dumps(items, indent=2))
        return 0
    if not items:
        print("Nothing waits for you.")
        return 0
    for i in items:
        if i.get("unread"):
            print(f"{i['step_name']} · {i['name']} · {i['project']} · whether it waits for you is unknown: {i['unread']}")
            print(f"  run {i['run']}")
            continue
        kind = i.get("kind", "person")
        late = flow_mod.late_words(flow_mod.item_wait(i))  # from the item's facts, as it prints
        print(f"{i['step_name']} · {i['name']} · {i['project']}" + (f" · {i['subject']}" if i["subject"] else "")
              + f" · {i.get('waits_for') or kind} since {i['since']}" + (f" ({late})" if late else ""))
        if i.get("says") and kind not in flow_mod.ANSWER_KINDS:
            print(f"  {i['says']}")
        if kind in flow_mod.ANSWER_KINDS:
            print(f"  factory brief {i['run']}")
        if command := i.get("command"):  # what the kind offers (brief.command_for); a hold offers nothing
            print(f"  {command.replace('OUTCOME', ' | '.join(i.get('outcomes') or ['OUTCOME']))}")
    return 0


def step(cfg: config_mod.Config, args: argparse.Namespace) -> int:
    """A delivery Script (sfactory/delivery.py) as a flow step: options, else the step's inputs ($FACTORY_IN_<NAME>);
    its result (summary and link) into $FACTORY_RESULT; exit 1 with the reason when it can't."""
    import os

    from . import causes, configbranch, delivery, runlog

    def given(name: str) -> str:
        return os.environ.get(f"FACTORY_IN_{name.upper()}", "")

    def as_file(value: str) -> Path | None:
        return Path(value) if value else None

    run = runlog.get(os.environ["FACTORY_RUN"]) if os.environ.get("FACTORY_RUN") else None
    outcome = ""  # the word the step reports, for the flow to route on
    try:
        if args.action == "open-pr":
            if args.body_file is not None and not args.body_file.is_file():
                raise delivery.DeliveryError(f"no body at {args.body_file}")
            own = args.body_file.read_text() if args.body_file else ""  # replaces the run's record
            extra = delivery.given_text(given("body"))  # added below it: a file (e.g. a review a step kept) or text
            made = delivery.open_pr(cfg, run, title=args.title or given("title"), body=own, extra=extra,
                                    branch=args.branch or given("branch"),
                                    draft=args.draft or given("draft").lower() in ("yes", "true", "1"),
                                    hold=config_mod.trusted(cfg.root).merge.hold_label
                                    if args.hold or given("hold").lower() in ("yes", "true", "1") else "")
            summary = f"{'Updated' if made['updated'] else 'Opened'} PR #{made['number']} from {made['branch']}"
            links = [{"label": f"PR #{made['number']}", "url": made["url"]}]
        elif args.action == "publish-release":
            notes = args.notes or as_file(given("notes"))
            if notes is None:
                raise delivery.DeliveryError("give the release notes: the input `notes` (a file), or --notes")
            made = delivery.publish_release(cfg, run, args.tag or given("tag"), notes)  # else the run's data
            summary = f"{'Updated' if made['updated'] else 'Published'} the release {made['tag']}"
            links = [{"label": f"Release {made['tag']}", "url": made["url"]}] if made["url"] else []
        elif args.action == "production-facts":
            from .deploy import facts

            env = args.environment or (run.subject if run and run.target == "environment" else "")
            if not env:
                raise delivery.DeliveryError("give the environment: run it on one, or --environment")
            out = Path(os.environ["FACTORY_OUT"]) if os.environ.get("FACTORY_OUT") else Path.cwd()
            try:
                kept = facts.keep(cfg, env, out)
            except facts.FactsError as e:
                raise delivery.DeliveryError(str(e)) from None
            summary = f"Kept {env}'s production facts in {kept.name}"
            links = []
        elif args.action == "settings-change":
            summary, links = settings_change(cfg, run, os.environ)
        elif args.action == "changed":
            from . import flow

            if run is None:
                raise delivery.DeliveryError("this runs inside a flow run (no FACTORY_RUN)")
            ref = config_mod.revision(cfg.root, cfg.default_branch, run.id)
            with flow.at_ref(cfg.root, ref) as project:  # the flow this run follows, not the one its branch may change
                if step := given("step"):
                    moved, name = flow.changed_since_tests(project, run, step, os.environ.get("FACTORY_STEP", ""))
                    summary = f"{name} changed {'' if moved else 'no '}files since the tests last passed"
                else:
                    moved = flow.branch_changed(project, run)
                    summary = f"This run's branch has {'changes' if moved else 'nothing'} to land"
            outcome, links = "changed" if moved else "unchanged", []
        elif args.action == "bar":
            summary, links = review_bar(cfg, run, given), []
        elif args.action == "skills-inventory":
            from . import skillsinventory

            out = Path(os.environ["FACTORY_OUT"]) if os.environ.get("FACTORY_OUT") else Path.cwd()
            summary, links = skillsinventory.write(cfg.root, out), []
        elif args.action == "deprecations":
            from . import upgrade

            summary, links = upgrade.check_deprecations(cfg), []
        elif args.action == "upgrade-plan":
            from . import upgrade

            made = upgrade.plan(cfg.root, upgrade.scan(cfg))
            out = Path(os.environ["FACTORY_OUT"]) if os.environ.get("FACTORY_OUT") else Path.cwd()
            summary, links, outcome = upgrade.write_plan(made, out), [], made["outcome"]
        elif args.action == "efficiency-patterns":
            def shown(session: str) -> str:
                s = efficiency.session_for_show(cfg, session)
                return efficiency.show_text(s) if s else f"no session {session} with model requests"

            made = efficiency.patterns(efficiency.scan(cfg), shown)
            out = Path(os.environ["FACTORY_OUT"]) if os.environ.get("FACTORY_OUT") else Path.cwd()
            summary, links, outcome = efficiency.write_patterns(made, out), [], made["outcome"]
        else:
            src = args.file or as_file(given("file"))
            into = args.into or given("into")  # a folder: the file is named after the day and what the run acts on
            target = delivery.named_in(into, run) if into else args.to or given("to")
            if src is None or not target:
                raise delivery.DeliveryError("give the file to add (input `file`) and the repo file (input `to`) or "
                                             "the folder (input `into`)")
            path = delivery.add_to_file(cfg.root, src, target, args.at or given("at") or "top")
            summary = f"Added {src.name} to the {args.at or given('at') or 'top'} of {path.relative_to(cfg.root.resolve())}"
            links = []
    except configbranch.Transient as e:  # the remote could not be asked: the world's, the step's one rerun is safe
        if result := os.environ.get("FACTORY_RESULT"):
            Path(result).write_text(json.dumps({"summary": f"Not done: {e}"}))
        print(f"factory step {args.action}: {e}", file=sys.stderr)
        return causes.TEMPFAIL
    except (delivery.DeliveryError, ValueError) as e:
        if result := os.environ.get("FACTORY_RESULT"):
            said, facts = getattr(e, "cause", ""), getattr(e, "facts", {})
            Path(result).write_text(json.dumps({"summary": f"Not done: {e}", **({"cause": said} if said else {}),
                                                **({"facts": facts} if facts else {})}))
        print(f"factory step {args.action}: {e}", file=sys.stderr)
        return 1
    if result := os.environ.get("FACTORY_RESULT"):
        Path(result).write_text(json.dumps({"summary": summary, "links": links,
                                            **({"outcome": outcome} if outcome else {})}))
    print(summary + "".join(f"\n{x['label']}: {x['url']}" for x in links))
    return 0


def _gate_reports(run: Any, report: Path) -> list[tuple[int, dict[str, Any]]]:
    """Every report the step that kept `report` kept in the run, with its attempt: the run's record of the gate."""
    from . import lenses, outputs, runlog

    kept = [(o["step"], int(o["attempt"])) for o in runlog.outputs(run.id)
            if any(k.get("name") == lenses.REPORT for k in o.get("kept") or [])]
    step = next((s for s, a in kept if outputs.folder(run.id, s, a) / lenses.REPORT == report), None)
    found = []
    for s, a in sorted({(s, a) for s, a in kept if s == step}):
        read, _ = lenses.read_report(outputs.folder(run.id, s, a) / lenses.REPORT)
        if read is not None:
            found.append((a, read))
    return found


def review_bar(cfg: config_mod.Config, run: Any, given: Callable[[str], str]) -> str:
    """The `bar` step: the review gate's report (input `review`) held to the bar (input `fix`; `lenses.at_bar`: every
    finding in the change, and the bar's severities anywhere), each finding routed by its key (`lenses.route`) from
    the run's record since the person last answered (`lenses.answered_at`): the times the bar sent it to the build
    (`lenses.sent_of`, the SENT file each attempt keeps) and the build's answer to it since the last time
    (`lenses.answers_of`). One the build has not answered goes back, new or not answered, while it went back fewer
    than `[review] finding_returns` times (`Review.returns`), whatever round it was first raised in; one the build
    answered that the review still holds (its lens named it `again`, `lenses.SAME`, or it has no rule and is keyed by
    its own words), or one at its bound, is the person's; one that holds its key by rule and file alone (`lenses.matched`) never reaches the person before it went
    to the build. Any finding for the build fails the
    step, listed by key, so its `on_fail` sends them back; that failure's facts are the keys and their counts, so no two
    sends are one cause and the engine's rule never asks for one. What ends a loop of honest new findings is the engine's
    own: a gate that runs again with nothing it reads changed (the tree, the build's report and its answers, its
    inputs) asks the person, and the run's budget. With none for the build it passes, the person's findings open at
    the head of the `## Review gate` block (review-gate.md), each with why. What is outside the change and below the bar
    is one task for later (tasks.json, filed by the step that files what the run kept). The summary."""
    import os

    from . import delivery, lenses
    from .tasks import steps as task_steps

    if run is None:
        raise delivery.DeliveryError("this runs inside a flow run (no FACTORY_RUN)")
    report, why = lenses.read_report(Path(given("review"))) if given("review") else \
        (None, f"give the review gate's {lenses.REPORT} (input `review`)")
    if report is None:
        raise delivery.DeliveryError(why)
    bar = lenses.bar_of(given("fix"))
    step = os.environ.get("FACTORY_STEP", "")
    since = lenses.answered_at(run)
    sent, last = lenses.sent_of(run, step, since)
    found, problems = lenses.answers_of(run, since)
    answered = {k: a for k, (seq, a) in found.items() if seq > last.get(k, since)}  # given since it last went back
    before = {k: a for k, (_, a) in found.items() if k not in answered}  # given to a finding sent before the last send
    bound = cfg.review.returns()
    routes = lenses.route(lenses.at_bar(report, bar), sent, answered, bound, before)
    back = [r for r in routes if r.to == lenses.BUILD]
    out = Path(os.environ.get("FACTORY_OUT") or Path.cwd())
    (out / lenses.SENT).write_text(json.dumps({"sent": [r.key for r in back]}) + "\n")
    (out / "review-gate.md").write_text(lenses.render(report, bar, [] if back else lenses.routed(routes, bound),
                                                      lenses.ran_at(_gate_reports(run, Path(given("review"))))))
    left = lenses.lines(lenses.below_bar(report, bar))
    (out / task_steps.KEPT_TASKS).write_text(json.dumps({"tasks": [{
        "title": task_steps.left_title(cfg, run),
        "body": "\n".join(left) + f"\n\n{task_steps.LEFT} run `{run.id}`.\n"}] if left else []}))
    if back:
        raise delivery.DeliveryError(
            f"{len(back)} finding{'s' if len(back) != 1 else ''} at the review's bar for the build (in the change, or "
            f"{', '.join(bar)}). Fix each, or say why it stands: answer each by its key in {lenses.ANSWERS} in your "
            f"folder for kept files, as {lenses.ANSWERS_SHAPE}; one left without an answer comes back to you, and the "
            "next review reads your answers:\n" + "\n".join(lenses.routed(back, bound))
            + "".join(f"\n{p}" for p in problems),
            cause="the review's findings at the bar",
            facts={"answer": str(since), "sent": " ".join(f"{r.key}:{r.sent + 1}" for r in back)})
    if routes:
        return (f"{len(routes)} finding{'s' if len(routes) != 1 else ''} at the bar for you at the merge question "
                f"({lenses.counted(routes)}): the block shows them first, each with why")
    return f"Nothing at the review's bar (in the change, or {', '.join(bar)})"


def settings_change(cfg: config_mod.Config, run: Any, env: Mapping[str, str]) -> tuple[str, list[dict[str, str]]]:
    """The `settings.change` action's step: the run's kind, name and values (FACTORY_DATA_*) as one checked commit on
    the config branch when they describe how the factory works here, else as one PR (code-home settings, a project
    that has not moved, the move's own PR), under the run's id (a retry makes no second). (summary, links);
    DeliveryError with the reason when it can't; configbranch.Transient passes up (the step exits 75)."""
    from . import configbranch, delivery, settingskinds
    from .tasks import steps as task_steps

    if run is None:
        raise delivery.DeliveryError("a settings change runs inside a flow run (no FACTORY_RUN)")
    given = task_steps.data(env)
    try:
        values = json.loads(given.get("values") or "{}")
    except json.JSONDecodeError as e:
        raise delivery.DeliveryError(f"values: not JSON ({e})") from None
    if not isinstance(values, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in values.items()):
        raise delivery.DeliveryError("values: a JSON object of text fields")
    try:
        root = engine.checkout_of(run.project, cfg.root)
        made = settingskinds.publish(config_mod.load(root, run.project), given.get("kind", ""), given.get("name", ""),
                                     values, run.id, who=run.who, why=given.get("why", ""))
    except (settingskinds.KindError, LookupError) as e:
        raise delivery.DeliveryError(str(e)) from None
    if not made.get("url"):  # a commit on the config branch: live for every run that starts now
        return (f"{configbranch.COMMITTED} {made['title']} ({made['sha'][:12]} on {made['branch']}): every run that "
                "starts now reads it"), []
    number = made["url"].rstrip("/").rsplit("/", 1)[-1]
    return f"Opened {made['title']}", [{"label": f"PR #{number}" if number.isdigit() else "PR", "url": made["url"]}]


def config_change(cfg: config_mod.Config, args: argparse.Namespace) -> int:
    """`factory config history|revert|move`: thin forms of the one table (engine/api.py), as every face is. The
    history is the `config-history` read; a revert is the `config-revert` action, the move the `act` action starting
    settings.change kind `move`: each checked and started by the engine's service, never here."""
    from . import engine

    if args.action == "history":
        answer = engine.get(f"/projects/{cfg.project}/config-history")
    elif args.action == "revert":
        answer = engine.do("config-revert", {"project": cfg.project, "commit": args.commit, "why": args.why})
    else:
        answer = engine.do("act", {"project": cfg.project, "act": "settings.change", "in.kind": "move",
                                   "in.why": args.why})
    if "error" in answer:
        print(f"factory config {args.action}: {answer['error'].get('message', '')}", file=sys.stderr)
        return 1
    data = answer.get("data") or {}
    if args.action != "history":
        print(data.get("notice") or f"started {data.get('workflow', '')}: the Desk's Runs shows it")
        return 0
    if getattr(args, "json", False):
        print(json.dumps(data, indent=2))
        return 0
    rows = data.get("changes", [])
    if problem := data.get("problem"):
        print(f"{problem['heading']}: {problem['said']}")  # the read's own heading and words, as the Desk shows them
    if not rows and not problem:
        print(data.get("empty", "No change yet"))
    for row in rows:
        print(f"{row['day']}  {row['sha'][:12]}  {row['title']}")  # the day as the Desk shows the same read
        print(f"  {row['who']}" + (f": {row['why']}" if row.get("why") else "")
              + (f" · run {row['run']}" if row.get("run") else ""))
        print(f"  {row['undo']}" if row.get("undo") else f"  undo: factory config revert {row['sha'][:12]}")
    return 0


def doc_show(name: str) -> int:
    """Print the factory's own document `name`: a generated one (`api`, the engine's table on the current build), or
    its docs folder's, without .md; 1 with the names there are."""
    from . import apidoc, org
    from . import engine as factory_engine

    if name == "api":
        answer = factory_engine.get("/")
        if "data" not in answer:
            print(f"factory doc show: {answer['error']['message']}", file=sys.stderr)
            return 1
        print(apidoc.render(answer["data"]))
        return 0
    folder = (org.FACTORY_ROOT / "docs").resolve()
    path = (folder / f"{name}.md").resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        names = sorted(["api", *(str(p.relative_to(folder).with_suffix("")) for p in folder.glob("*.md"))])
        print(f"factory doc show: no document `{name}` (there are {', '.join(names)}; and tasks/<id> under tasks)",
              file=sys.stderr)
        return 1
    print(path.read_text(), end="")
    return 0


def doc_check(cfg: config_mod.Config, document: Path | None, template: str) -> int:
    """Check a Document (D-31): every section of its template answered. Inside a step its inputs give both, and the
    result's summary says what is missing."""
    import os

    from . import templates

    doc = document or (Path(os.environ["FACTORY_IN_DOCUMENT"]) if os.environ.get("FACTORY_IN_DOCUMENT") else None)
    given = template or os.environ.get("FACTORY_IN_TEMPLATE", "")
    if doc is None or not given:
        print("factory doc check: give the document and its template (or run it as a step with inputs "
              "`document` and `template`)", file=sys.stderr)
        return 2
    path = Path(given)
    if path.suffix == ".md" and path.is_file():
        found = templates.parse(path.stem, path, path.read_text(), "given")
    else:
        found = templates.resolve(cfg.root / cfg.sdlc.dir, given)
        if found is None:
            print(f"factory doc check: no template `{given}` (see `factory sdlc templates`)", file=sys.stderr)
            return 2
    if not doc.is_file():
        print(f"factory doc check: no document at {doc}", file=sys.stderr)
        return 1
    problems = templates.check(found, doc.read_text())
    summary = (f"{doc.name}: every section of {found.name} answered" if not problems
               else f"{doc.name}: {len(problems)} of {len(found.sections)} sections unanswered: " + "; ".join(problems))
    if result := os.environ.get("FACTORY_RESULT"):
        Path(result).write_text(json.dumps({"summary": summary}))
    print(summary if not problems else "\n".join([summary.split(": ", 1)[0] + ":", *(f"- {p}" for p in problems)]))
    return 1 if problems else 0


def run_gh(argv: list[str], repo: Path | None) -> int:  # its own arguments: they are gh's
    from .tasks import gh as tasks_gh

    return tasks_gh.main(argv, config_mod.load(_root(repo)))


def run_dispatch(argv: list[str], repo: Path | None) -> int:
    from . import dispatch_steps

    return dispatch_steps.main(argv)


def run_flows(argv: list[str], repo: Path | None) -> int:
    import os

    from . import causes, configbranch, flow, flowsteps

    ap = cliparse.Parser(prog="factory flows", description=BY_NAME["flows"].says)
    ap.add_subparsers(dest="action", required=True).add_parser(
        "step", help="a run's flow edit (change, add, attach, detach, a setting a flow needs) as one commit on "
                     "factory/config once the project has moved, else as one PR")
    ap.parse_args(argv)
    try:
        print(flowsteps.apply_step(os.environ, Path.cwd()))
    except configbranch.Transient as e:  # the remote could not be asked: the step's one rerun is safe
        if result := os.environ.get("FACTORY_RESULT"):
            Path(result).write_text(json.dumps({"summary": f"Not done: {e}"}))
        print(f"factory flows step: {e}", file=sys.stderr)
        return causes.TEMPFAIL
    except (flow.FlowError, sdlc.SdlcError, config_mod.ConfigError, LookupError, ValueError) as e:
        if result := os.environ.get("FACTORY_RESULT"):
            Path(result).write_text(json.dumps({"summary": f"Not done: {e}"}))
        print(f"factory flows step: {e}", file=sys.stderr)
        return 1
    return 0


def run_report(argv: list[str], repo: Path | None) -> int:
    from .reports import cli as report_cli

    argv, repo = _repo_after(argv, repo)
    return report_cli.main(argv, config_mod.load(_root(repo)))


def run_sdlc(argv: list[str], repo: Path | None) -> int:
    argv, repo = _repo_after(argv, repo)
    try:
        return sdlc.main(argv, config_mod.load(_root(repo)))
    except sdlc.SdlcError as e:  # a factory file is broken: say which, never a traceback
        print(f"factory sdlc: {e}", file=sys.stderr)
        return 1


def run_ci(argv: list[str], repo: Path | None) -> int:
    from .ci import cli as ci_cli

    return ci_cli.main(argv, repo)


def run_skillcheck(argv: list[str], repo: Path | None) -> int:  # the one lint, through the command every flow has
    from skillcheck import cli as skillcheck_cli

    return skillcheck_cli.main(argv)


def run_verify(argv: list[str], repo: Path | None) -> int:  # the project's own gate: what the verify step runs
    from . import gate

    return gate.main(argv, config_mod.trusted(_root(repo)))


def run_evals(argv: list[str], repo: Path | None) -> int:  # which eval cases a change runs
    from . import evalselect

    return evalselect.main(argv, config_mod.trusted(_root(repo)))


def run_look(argv: list[str], repo: Path | None) -> int:  # the pages a design declares: what the look step runs
    from .look import cli as look_cli

    return look_cli.main(argv, config_mod.trusted(_root(repo)))


def run_page(argv: list[str], repo: Path | None) -> int:  # a page a step made for a person
    from . import keptpage

    return keptpage.main(argv)


def run_practices(argv: list[str], repo: Path | None) -> int:
    from . import practices

    return practices.main(argv, config_mod.trusted(_root(repo)))


def run_lenses(argv: list[str], repo: Path | None) -> int:
    from . import lenses

    return lenses.main(argv, config_mod.trusted(_root(repo)))


def run_pr(argv: list[str], repo: Path | None) -> int:  # the merge gate
    from .merge import cli as merge_cli

    return merge_cli.main(argv, repo)


def run_rules(argv: list[str], repo: Path | None) -> int:  # the factory's own files: no repo needed
    ap = cliparse.Parser(prog="factory rules", description=BY_NAME["rules"].says)
    ap.add_argument("name", nargs="?", default="", help="one rules file, e.g. engineering; none: every one")
    return show_rules(ap.parse_args(argv).name)


def run_engine(argv: list[str], repo: Path | None) -> int:  # machine-wide: its own commands take --repo
    return engine.main(argv)


def run_fleet(argv: list[str], repo: Path | None) -> int:
    from . import agent

    return agent.main(argv)


def run_machine(argv: list[str], repo: Path | None) -> int:
    from .machine import cli as machine_cli

    return machine_cli.main(argv)


def run_notify(argv: list[str], repo: Path | None) -> int:
    from . import hostos

    ap = cliparse.Parser(prog="factory notify", description=BY_NAME["notify"].says)
    ap.add_argument("title")
    ap.add_argument("message")
    a = ap.parse_args(argv)
    hostos.notify(a.title, a.message)
    return 0


def run_branches(argv: list[str], repo: Path | None) -> int:
    from .branches import tidy as branches_tidy

    return branches_tidy.main(argv, repo)


def run_cost(argv: list[str], repo: Path | None) -> int:  # every repo's spend, and the budgets of the repo given
    from . import cost

    return cost.main(argv, repo)


def run_find(argv: list[str], repo: Path | None) -> int:
    ap = cliparse.Parser(prog="factory find", description=BY_NAME["find"].says)
    ap.add_argument("words", nargs="+", help="what you look for, in your own words: e.g. time lost")
    a = ap.parse_args(argv)
    answer, why = engine.table_of("words=" + " ".join(a.words))  # the table is searched by its own read
    text, code = clihelp.found(a.words, COMMANDS, answer, why)
    print(text, end="")
    return code


def _here(name: str) -> Callable[[list[str], Path | None], int]:
    """The runner of a command this module parses itself (`local`, defined below: looked up when the command runs)."""
    return lambda argv, repo: local(name, argv, repo)


COMMANDS: tuple[Command, ...] = (
    Command("engine", topics.ENGINE.id, "the factory engine on this machine: setting it up and running it, and its "
            "own commands", "factory engine status", run_engine,
            no_repo="it serves this machine: its own commands take --repo after their name where they act on one"),
    Command("doctor", topics.ENGINE.id, "does a run work here? prepare a scratch worktree like a run and check it",
            "factory doctor --no-agent", _here("doctor")),
    Command("agent", topics.ENGINE.id, "the agent's isolation: probe a real run's sandbox, or check what the settings "
            "make of it", "factory agent check", _here("agent")),
    Command("fleet", topics.FLEET.id, "this machine in the factory's fleet, and the control plane's reads and "
            "actions", "factory fleet get /", run_fleet, no_repo="it acts on this machine's place in the fleet"),
    Command("machine", topics.FLEET.id, "the parts this machine hosts: setting each up and leaving it",
            "factory machine show", run_machine, no_repo="it acts on this machine"),
    Command("notify", topics.FLEET.id, "a desktop notification on this machine (printed where it can show none)",
            "factory notify 'Build done' 'run 12 passed'", run_notify, no_repo="it shows on this machine's desktop"),
    Command("config", topics.PROJECTS.id, "the repo's resolved settings, each with its home, and their history",
            "factory config history", _here("config")),
    Command("branches", topics.PROJECTS.id, "merged branches leave no trace: tidy this clone and its remote",
            "factory branches tidy --local", run_branches),
    Command("upgrade", topics.PROJECTS.id, "what the repo's dependencies can move to, and what our own code uses "
            "that is going away", "factory upgrade scan", _here("upgrade")),
    Command("sdlc", topics.FLOWS.id, "the repo's SDLC: what its flows are made of, shown and checked",
            "factory sdlc check", run_sdlc),
    Command("flows", topics.FLOWS.id, "the factory:flow-apply block's step: a run's flow edit as one commit or one PR",
            "factory flows step", run_flows,
            no_repo="a run's step: it works in the run's worktree, the current directory"),
    Command("step", topics.FLOWS.id, "the delivery scripts a flow's steps run", "factory step changed",
            _here("step")),
    Command("dispatch", topics.FLOWS.id, "the dispatch blocks' steps", "factory dispatch look",
            run_dispatch, hidden="only the dispatch flow's own script steps run it, inside a run",
            no_repo="a run's step: it works in the run's worktree, the current directory"),
    Command("inbox", topics.DECISIONS.id, "every decision that waits, from sessions and the engine, with its answer",
            "factory inbox", _here("inbox")),
    Command("brief", topics.DECISIONS.id, "what a waiting decision shows: its views, kept files and form",
            "factory brief RUN --facts-only", _here("brief")),
    Command("task", topics.TASKS.id, "the project's tasks and what is done to them",
            "factory task board --view list", task),
    Command("gh", topics.TASKS.id, "a gh write to the project's GitHub tracker, as a recorded flow run",
            "factory gh issue comment 12 --body 'seen'", run_gh),
    Command("ci", topics.CI.id, "the repo's CI and where it runs", "factory ci status", run_ci),
    Command("verify", topics.CI.id, "run the project's tests for this branch's change: the gate and the tiers",
            "factory verify --list", run_verify),
    Command("evals", topics.CI.id, "run the evals tier's command over the eval cases the change reads",
            "factory evals run -- CMD", run_evals),
    Command("pr", topics.CI.id, "the merge gate and the lane: may a pull request land, and landing it",
            "factory pr lane", run_pr),
    Command("cost", topics.MEASURES.id, "agent spend, what agent usage cost, by who spent it, on what and when, and "
            "the budgets that hold it",
            "factory cost --by model --since 7d", run_cost),
    Command("efficiency", topics.MEASURES.id, "wasted tokens and repeated work in agent sessions, runs and the app's own "
            "model calls", "factory efficiency scan --since 7d", _here("efficiency")),
    Command("rules", topics.CHECKS.id, "the engineering rules every system the factory builds follows",
            "factory rules engineering", run_rules, no_repo="it prints the factory's own files"),
    Command("practices", topics.CHECKS.id, "best practice per technology, read by builders and reviewers, and which "
            "apply here", "factory practices --applicable --digest", run_practices),
    Command("lenses", topics.CHECKS.id, "which of the project's reviewers a change or a design calls for",
            "factory lenses --design DESIGN", run_lenses),
    Command("skillcheck", topics.CHECKS.id, "lint the repo's skills, commands, subagents and CLAUDE.md files",
            "factory skillcheck . --strict", run_skillcheck,
            no_repo="it lints the folder it is given"),
    Command("spec", topics.CHECKS.id, "every capability spec is well formed and each cited test exists",
            "factory spec check", _here("spec")),
    Command("os", topics.CHECKS.id, "OS-specific code only in the repo's owners of it", "factory os check", _here("os")),
    Command("doc", topics.DOCS.id, "the factory's own documents (`api`: the engine's table), and a document checked "
            "against its template", "factory doc show api", _here("doc")),
    Command("page", topics.DOCS.id, "a page made for a person draws as written where it is shown; the Desk's look as "
            "CSS", "factory page style", run_page, no_repo="it checks the page or folder it is given"),
    Command("report", topics.DOCS.id, "the report page for a piece of work", "factory report template list",
            run_report),
    Command("look", topics.DOCS.id, "look at the pages a design declares, at its widths and colour schemes",
            "factory look DESIGN --plan", run_look),
    Command("find", topics.TABLE.id, "search every topic, command, read and action by words; each match with the "
            "command that runs it", "factory find time lost", run_find,
            no_repo="it searches the CLI and the engine, not a repo"),
)
BY_NAME: dict[str, Command] = {c.name: c for c in COMMANDS}


def main(argv: list[str] | None = None) -> int:
    """The one dispatch: a topic alone is level 2, a command runs (with its example after its --help), anything else
    answers with the nearest (cliparse.unknown), never the whole usage; nothing alone (or `help`) is level 1. A
    `--repo PATH` before the name goes to the command, and a command that acts on no one repo refuses it."""
    argv = sys.argv[1:] if argv is None else argv
    repo, argv = (Path(argv[1]), argv[2:]) if argv[:1] == ["--repo"] and len(argv) > 1 else (None, argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(clihelp.overview(COMMANDS), end="")
        return 0
    name, rest = argv[0], argv[1:]
    if name in topics.TOPICS and not rest:
        table, why = engine.table_of()
        print(clihelp.topic_page(topics.TOPICS[name], COMMANDS, table, why), end="")
        return 0
    command = BY_NAME.get(name)
    if command is None:
        items = [*clihelp.topic_items(), *(clihelp.command_item(c) for c in COMMANDS)]
        print(cliparse.unknown("factory", name, items), end="", file=sys.stderr)
        return cliparse.EXIT_USAGE
    if repo is not None and command.no_repo:  # never run it on another repo than the one asked, unsaid
        print(f"factory {name} takes no --repo: {command.no_repo}", file=sys.stderr)
        return cliparse.EXIT_USAGE
    if rest[:1] not in (["-h"], ["--help"]):
        return command.run(rest, repo)
    try:
        code = command.run(rest, repo)
    except SystemExit as done:  # argparse's help ends by exiting 0: the example follows it
        if done.code not in (0, None):
            raise
        code = 0
    if code == 0:  # a runner that refused --help (returned non-zero) keeps its status, and no example follows
        print(f"\nExample: {command.example}")
    return code


def local(name: str, argv: list[str], repo: Path | None) -> int:
    """The commands this module parses itself (config, upgrade, spec, os, agent, doctor, doc, brief, inbox, step,
    efficiency), each under `factory NAME` with its own subcommands and options."""
    ap = cliparse.Parser(prog="factory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    cf = sub.add_parser("config").add_subparsers(dest="action")  # alone: the settings in force, with each one's home
    ch = cf.add_parser("history", help="the config branch's changes, newest first, each with whether it can be undone")
    ch.add_argument("--json", action="store_true")
    cr = cf.add_parser("revert", help="undo one change of the config branch: starts settings.change kind revert")
    cr.add_argument("commit")
    cr.add_argument("--why", default="")
    cm = cf.add_parser("move", help="carry the factory's settings and flows to the config branch: starts "
                                    "settings.change kind move")
    cm.add_argument("--why", default="")
    up = sub.add_parser("upgrade").add_subparsers(dest="action", required=True)
    sc = up.add_parser("scan")
    sc.add_argument("--json", action="store_true")
    pl = up.add_parser("plan")
    pl.add_argument("--json", action="store_true")
    dp = up.add_parser("deprecations")
    dp.add_argument("file", nargs="?", type=Path)
    dp.add_argument("--json", action="store_true")
    dp.add_argument("--base", type=Path, help="directory the tool ran in (default: repo root)")
    spc = sub.add_parser("spec").add_subparsers(dest="action", required=True).add_parser("check")
    osc = sub.add_parser("os", help="OS-specific code only where [os] owners says: factory os check").add_subparsers(
        dest="action", required=True).add_parser("check")
    ag = sub.add_parser("agent", help="the agent's isolation: factory agent probe").add_subparsers(dest="action", required=True)
    agp = ag.add_parser("probe", help="run a fixed set of commands under a real run's sandbox and report what ran")
    agp.add_argument("--model", default="", help="the model tier (default: the catalog's cheap_model)")
    agp.add_argument("--keep", action="store_true", help="keep the scratch worktree")
    agp.add_argument("--if-changed", action="store_true",
                     help="no session when the last one proved this same client, version, settings and rules")
    ag.add_parser("check", help="the probes evaluated from the config, no model: what the settings and rules make of each")
    dr = sub.add_parser("doctor", help="does a run work here? prepare a scratch worktree like a run and check it")
    dr.add_argument("--no-agent", action="store_true", help="skip the sandbox probe (it runs one short agent session)")
    dr.add_argument("--model", default="", help="the model tier the probe uses (default: the catalog's cheap_model)")
    dr.add_argument("--keep", action="store_true", help="keep the scratch worktree")
    dr.add_argument("--ref", default="", help="check this branch or commit (e.g. origin/my-branch) instead of the default branch")
    dr.add_argument("what", nargs="?", choices=["report"], help="`report RUN`: the verdict step of a health check run")
    dr.add_argument("run_id", nargs="?")
    docs = sub.add_parser("doc").add_subparsers(dest="action", required=True)
    docs.add_parser("show", help="print one of the factory's own documents by name (e.g. factory-sdlc, "
                    "tasks/F-32-efficiency-scout)").add_argument("name")
    dc = docs.add_parser("check")
    dc.add_argument("document", nargs="?", type=Path)
    dc.add_argument("--template", default="", help="a template's name, or its file")
    bf = sub.add_parser("brief")
    bf.add_argument("run")
    bf.add_argument("--step", default="", help="a decision of the run (default: the one it waits for)")
    bf.add_argument("--json", action="store_true")
    bf.add_argument("--facts-only", action="store_true", help="no agent pass: the written views wait")
    ib = sub.add_parser("inbox")
    ib.add_argument("--json", action="store_true")
    st = sub.add_parser("step").add_subparsers(dest="action", required=True)
    so = st.add_parser("open-pr")
    so.add_argument("--branch", default="")
    so.add_argument("--title", default="")
    so.add_argument("--body-file", type=Path)
    so.add_argument("--draft", action="store_true")
    so.add_argument("--hold", action="store_true", help="open it with the merge gate's hold label (`[merge] hold_label`) on")
    sr = st.add_parser("publish-release")
    sr.add_argument("--tag", default="")
    sr.add_argument("--notes", type=Path)
    sa = st.add_parser("add-to-file")
    sa.add_argument("--file", type=Path)
    sa.add_argument("--to", default="")
    sa.add_argument("--at", default="")
    sa.add_argument("--into", default="")
    sf = st.add_parser("production-facts")
    sf.add_argument("--environment", default="")
    st.add_parser("settings-change", help="the run's settings change as one PR (inputs kind, name, values)")
    st.add_parser("changed", help="did a step (input step), or the run's branch, change files: reports `changed` or `unchanged`")
    st.add_parser("bar", help="hold the change to the review's bar (inputs review, fix): findings at it go back to the build")
    st.add_parser("skills-inventory", help="what loads into an agent's context here, its token cost, what names each "
                  "skill and skillcheck's findings, for the skills review")
    st.add_parser("deprecations", help="run [upgrade] deprecation_check; fails on a deprecation from our code")
    st.add_parser("upgrade-plan", help="the upgrade's plan (plan.json, plan.md): what this run's PR takes, what waits, "
                  "what becomes a task; reports `nothing` when nothing is left for the agent")
    st.add_parser("efficiency-patterns", help="the scan's findings as ranked patterns with their typical fix and worst "
                  "session (patterns.json, patterns.md); reports `nothing` when there is none")
    ef = sub.add_parser("efficiency").add_subparsers(dest="action", required=True)
    es = ef.add_parser("scan")
    es.add_argument("--since", help=f"window: {', '.join(efficiency.SINCE_FORMS)} (default: [efficiency] since)")
    es.add_argument("--all", action="store_true", help="every project, not only this repo and its worktrees")
    es.add_argument("--json", action="store_true")
    es.add_argument("--top", type=int, default=20, help="rows in the top findings table")
    eh = ef.add_parser("show")
    eh.add_argument("session", help="a session id or its first characters")
    eh.add_argument("--json", action="store_true")
    for p in (sc, dp, spc, osc, es, eh, dc, so, sr, sa, bf, ib):
        p.add_argument("--repo", type=Path, default=argparse.SUPPRESS)
    args = ap.parse_args([name, *argv])
    cfg = (config_mod.governing if args.cmd == "step" else config_mod.load)(_root(getattr(args, "repo", None) or repo))
    if args.cmd == "config" and args.action:
        return config_change(cfg, args)
    if args.cmd == "config":
        from . import confighome

        data = asdict(cfg)
        data["root"] = str(cfg.root)
        data["explicit"] = sorted(cfg.explicit)  # a set is not JSON
        data["homes"] = {name: {"home": confighome.LABELS[home], "file": confighome.file_of(home, cfg.sdlc.dir)}
                         for name, home in config_mod.declared().items() if home}
        print(json.dumps(data, indent=2))
        return 0
    if args.cmd == "upgrade" and args.action == "scan":
        result = upgrade.scan(cfg)
        print(json.dumps(result.as_dict(), indent=2) if args.json else upgrade.markdown(result))
        return 0
    if args.cmd == "upgrade" and args.action == "plan":
        made = upgrade.plan(cfg.root, upgrade.scan(cfg))
        if args.json:
            print(json.dumps(made, indent=2))
        else:
            import tempfile

            with tempfile.TemporaryDirectory() as tmp:
                upgrade.write_plan(made, tmp)
                print((Path(tmp) / "plan.md").read_text(), end="")
        return 0
    if args.cmd == "upgrade" and args.action == "deprecations":
        text = args.file.read_text(errors="replace") if args.file else sys.stdin.read()
        base = (cfg.root / args.base) if args.base and not args.base.is_absolute() else args.base
        found = deprecations.parse(text, cfg.root, base)
        if args.json:
            print(json.dumps([d.as_dict() for d in found], indent=2))
        else:
            for d in found:
                where = f"{d.file}:{d.line} " if d.file else ""
                print(f"{d.kind:<10} {where}{d.category}: {d.message}")
            print(f"{sum(d.kind == 'ours' for d in found)} in our code · {len(found)} total", file=sys.stderr)
        return 1 if any(d.kind == "ours" for d in found) else 0
    if args.cmd == "spec":
        report = specs.check(cfg.root, cfg.specs.dir, cfg.specs.resolver, cfg.tasks_id_pattern)
        for failure in report.failures:
            print(failure)
        counts = f"{report.specs} specs, {report.requirements} requirements, {report.proofs} proofs"
        if report.failures:
            print(f"spec check FAILED: {len(report.failures)} problems ({counts})", file=sys.stderr)
            return 1
        print(f"spec check passed: {counts}")
        return 0
    if args.cmd == "doc":
        if args.action == "show":
            return doc_show(args.name)
        return doc_check(cfg, args.document, args.template)
    if args.cmd == "doctor":
        from . import doctor

        if args.what == "report":
            return doctor.report(cfg, args.run_id or "")
        return doctor.run(cfg, agent=not args.no_agent, model=args.model, keep=args.keep, ref=args.ref)
    if args.cmd == "agent":
        from . import agentprobe

        if args.action == "check":
            return agentprobe.check_main(cfg)
        return agentprobe.run(cfg, args.model, args.keep, args.if_changed)
    if args.cmd == "os":
        from . import oscheck

        return oscheck.check(cfg.root, cfg.os)
    if args.cmd == "step":
        return step(cfg, args)
    if args.cmd == "brief":
        return show_brief(args)
    if args.cmd == "inbox":
        return show_inbox(args.json)
    if args.cmd == "efficiency" and args.action == "scan":
        try:
            report = efficiency.scan(cfg, since=args.since, all_repos=True if args.all else None)
        except ValueError as exc:
            print(f"factory: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(report.as_dict(), indent=2) if args.json else efficiency.markdown(report, args.top))
        return 0
    if args.cmd == "efficiency" and args.action == "show":
        s = efficiency.session_for_show(cfg, args.session)
        if s is None:
            print(f"factory: no session {args.session!r} with model requests", file=sys.stderr)
            return 1
        print(json.dumps(efficiency.timeline(s), indent=2) if args.json else efficiency.show_text(s))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
