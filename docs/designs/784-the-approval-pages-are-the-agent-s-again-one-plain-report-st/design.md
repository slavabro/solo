# #784: The approval pages are the agent's again: one plain report step that reads its inputs and writes only its page

**Design:** approved

## Description

Since Dec 25 feature delivery's two approval pages are made by code (`factory:design-brief`, `factory:merge-brief`), not by
an agent that decides how best to present, as #433 had it. The reason for the merge page was real: an agent step after the
review and CI could change the head a person approves, and `read_only`, the block property meant for "looks and reports",
does not hold (its session can still write anywhere in the checkout, and the factory commits what it leaves). This
makes `read_only` true (a session that writes only its output folder; a repo change, however the step ends, fails the
step and is undone at the step's close, nothing committed; `unchecked_heads` does not count it), then puts one plain
`factory:report` step, `read_only`, back at both approvals with its facts as inputs, and deletes the code pages.

## Files to Create/Modify

| # | File | Action | Description |
|---|---|---|---|
| 1 | `plugins/factory/sdlc/blocks/report.toml` | Modify | The report block is `read_only`; its `does` says it reads its inputs and writes only its page. |
| 2 | `plugins/factory/sdlc/blocks/design-brief.toml` | Delete | The code page for the design approval goes. |
| 3 | `plugins/factory/sdlc/blocks/merge-brief.toml` | Delete | The code page for the merge approval goes. |
| 4 | `plugins/factory/sdlc/flows/feature-delivery.json` | Modify | Both report steps run `factory:report`; the merge one gets the `diff` source as an input. Flows that extend it inherit this unless their patch replaces the step's inputs (row 26). |
| 5 | `plugins/factory/sfactory/approvalpage.py` | Delete | The code that made both pages. |
| 6 | `plugins/factory/sfactory/cli.py` | Modify | Remove the `design-brief` and `merge-brief` step commands and `shown_inputs`, which only the merge page used. |
| 7 | `plugins/factory/sfactory/runner.py` | Modify | `READ_ONLY_TOOLS` gains `factory page` and `cp`; `agent_invocation` tells the sandbox the step is read-only. |
| 8 | `plugins/factory/sfactory/agentsandbox.py` | Modify | A read-only session's box: writable only in its output folders, the whole checkout and git's folders denied, `Write`/`Edit` refused there; `Format.render` keeps its precise type with the flag; `Boundary.workdir`'s comment states the read-only case. |
| 9 | `plugins/factory/sfactory/outputs.py` | Modify | `restore`: put the working tree back to a snapshot, touching nothing else (index, HEAD); returns the tree it found (so what it put back can be had again) and the paths. |
| 10 | `plugins/factory/sfactory/flow.py` | Modify | `_end`: beside `head_moved`, a read-only step whose tree differs from its recorded base is restored and fails as its contract (cause `CONTRACT`), on every way it ends, before `_close_outputs`, which never commits a read-only step (a put back that failed leaves its changes in the tree, named in the note); the note names the tree it left; `context`: a read-only step is told it changes nothing in the repo, in place of the commit sentence. (Was `engine/engine/activities/agent.py`: the check moved to where every attempt ends, in the engine and in a session run; the activity is unchanged.) |
| 11 | `plugins/factory/sfactory/sdlc.py` | Modify | `unchecked_heads` does not count a `read_only` agent step as a writer; `head_problems` passes `read_only` to it. |
| 12 | `plugins/factory/skills/report/SKILL.md` | Modify | Reads its inputs instead of `gh pr view` and `factory task show`; no mention of code pages. |
| 13 | `docs/factory-sdlc.md` | Modify | "The report before an approval" and the `read_only` block key say what is true now. |
| 14 | `plugins/factory/evals/report-reads-its-inputs-is-done/case.yaml` | Create | Eval case: the report skill with a real agent. |
| 15 | `plugins/factory/evals/report-reads-its-inputs-is-done/prompt.md` | Create | The step's own prompt: the skill, its inputs, where to save (the read-only context line). |
| 16 | `plugins/factory/evals/report-reads-its-inputs-is-done/scaffold.sh` | Create | The repo and the input files the step reads. |
| 17 | `plugins/factory/evals/report-reads-its-inputs-is-done/graders/page-and-finding.md` | Create | Graders: both files made in the output folder and none in the checkout, the page holds a fact only the input gives, the result done. |
| 18 | `tests/test_approval_pages.py` | Delete | Tests of the removed code pages. |
| 19 | `tests/test_flow.py` | Modify | Remove the test of `cli.shown_inputs`; add the read-only close (test 4) and the read-only context line (test 9). |
| 20 | `tests/test_report_steps.py` | Modify | Both approvals run `factory:report` with the inputs, in feature delivery and each flow that extends it; the code-page assertions go. |
| 21 | `tests/test_delivery_flow.py` | Modify | `unchecked_heads` passes a read-only step and still refuses any other agent step; the code-page block names go. |
| 22 | `tests/test_support.py` | Modify | The read-only tool list (with `factory page`, `cp`) and that the session's box is passed. |
| 23 | `tests/test_agentsandbox.py` | Modify | A read-only document: writable only in its folders, checkout denied, verified by the format's own verifier against `agentprobe.boundary(..., read_only=True)`. |
| 24 | `tests/test_outputs.py` | Modify | `restore` returns a tree to a snapshot and leaves index and HEAD alone. |
| 25 | `engine/tests/test_activities.py` | Modify | Through the engine: a read-only step whose fake client writes the repo and then exits non-zero, or writes a rules file, ends with the tree as it began and no commit; one that only writes its folder passes. |
| 26 | `plugins/factory/sdlc/flows/design-to-main.json` | Modify | Its `report-merge` patch replaces the inputs whole (`patch.set`) and it skips `look`, `evals` and `bar`: the patch gives `checks` and `diff`. |
| 27 | `plugins/factory/sfactory/agentprobe.py` | Modify | `boundary` takes `read_only` (writable: the run's folders only; `protected`: the worktree too); `check` verifies the read-only render as well as the normal one. |
| 28 | `tests/test_agentcheck.py` | Modify | `check` finds a read-only render that writes the checkout wrong; the read-only boundary stops a write into the checkout. |
| 29 | `plugins/factory/sfactory/causes.py` | Modify | `CONTRACT`'s comment and `MEANS` name the third case: a step that broke its declared contract (HEAD moved, or a read-only step changed the repo). |

Rules files in this list: `plugins/factory/skills/report/SKILL.md`, `plugins/factory/sdlc/blocks/report.toml`,
`design-brief.toml`, `merge-brief.toml`, `plugins/factory/sdlc/flows/feature-delivery.json` and
`plugins/factory/sdlc/flows/design-to-main.json`. They are the factory's own shipped skills, blocks and flows, changed
in this task; no project's rules file (`.factory.toml`, `.factory/`) changes.

## Technical Design

### What it is

```
design approval:  look-plan ─▶ report (factory:report, read_only) ─▶ approve        inputs: looks (+ the task, every agent step gets it)
merge approval:   … checks, look, evals, bar ─▶ report-merge (factory:report, read_only) ─▶ approve-merge
                  inputs: checks, looks, evals, review, diff        after: factory page check "$FACTORY_OUT"
```

The report step is the existing `factory:report` block: an ordinary agent step, receiving its inputs as the engine
gives every step (`flow.context`: "Your inputs: …"), running the `report` skill, making `brief.html` and `finding.txt`,
checked by its `after`. Nothing runs beside it, in parallel or in the background.

### Why `read_only` must keep its word (the root cause)

Today `read_only` only narrows the *tool list* (`runner.READ_ONLY_TOOLS`). Four things undo it:
`Write` is in that list and, with the sandbox, writes anywhere in the worktree (`agentsandbox._claude` allows the
worktree and git's folders); the factory commits whatever the step left, ok or failed (`flow._close_outputs`); every
step is told "repo changes stay in the repo, where the factory commits them" (`flow.context`); and `unchecked_heads`
counts every non-review agent step as a writer, so a "looking" step cannot sit before a head question. The class is "a
declared property that nothing enforces", and the fix enforces it where it can hold by construction: the OS box (a write
is refused where it happens; `agentprobe` proves that box like the normal one) and the step's close (whatever still
changed is undone and fails the step before anything is committed). The check is by state (the working tree against the
base the step's attempt recorded when it opened, `runlog` outputs `base`, the one record `_close_outputs` and
`head_moved` already read), not by a list of tools, so it holds for any route (`cp`, `git` plumbing, a client with no
sandbox: `[agent] isolation = "allowlist"`) and any ending: ok, a non-zero exit, a signal, a cancel, a stuck session, a
rules violation, in the engine or in a session run (`factory sdlc run end`). Because the restore happens at the
attempt's close, the next attempt's base is clean too.

| Layer | Holds | Where |
|---|---|---|
| The box (sandbox) | a read-only session can write only its output folders; the checkout and git's folders are denied, `Write`/`Edit` there are refused | `agentsandbox._claude(read_only=True)`; proved by `agentprobe.boundary(read_only=True)` and `check` |
| The step's close | the checkout is the tree the attempt began on; else restore it and fail the step as its contract; nothing is committed by construction (`_close_outputs` skips the commit of a read-only step, so a put back that fails cannot commit), whatever the result was; the note names the tree it left (`git restore --source=<tree> -- <path>`) | `flow._end` (beside `head_moved`), `outputs.restore` |
| What the step is told | it changes nothing in the repo; a change fails it | `flow.context`, from the entry's `read_only` |
| The flow check | a `read_only` step is not a writer of the head | `sdlc.unchecked_heads` |

### The report's inputs

| Approval | Inputs | Given by |
|---|---|---|
| Design | the task and its design file path | every agent step (`task.md`, source `task`) |
| Design | `looks` (what will be looked at) | `from look-plan looks.md` |
| Design | the design, its `REVIEW.md`, the mockup | beside the design file the task names (the design step's own contract: `REVIEW.md`, `mockup.html` in that folder), read by the skill |
| Merge | `checks`, `looks`, `evals`, `review` | `from` the steps that made them, as `merge-brief` took them |
| Merge | `diff` | source `diff` (the run's patch, made by code once per attempt) |
| Merge, design to main | `checks`, `diff` | its patch (it skips `look`, `evals`, `bar`) |

The merge step needs `checks` (an input of kind `from` that must exist: `flow.unmet`/`_kept_file` fail the step with
"step `checks` hasn't kept `checks.md`" when it is missing), as the code page's one required input was. A record a step did
not leave is the skill's to say is missing: it is not guessed.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| How the box is made read-only | An argument on the existing `agentsandbox` build (`read_only`), not a second settings builder; the same argument on `agentprobe.boundary` | One owner of the box and one of what the config asks of it; the format's own `verify` and `weaken`, and `factory agent check`, cover it (testing.real-subject). |
| Where a write that gets through is caught | The step's close, `flow._end`, beside `head_moved`: the attempt's recorded `base` against the tree, for every result, before `_close_outputs` | The one place every attempt ends, engine or session run; the record already there; not an activity's success path, which a failed exit, a cancel or a rules return skips. |
| Restoring | Per touched path, `git restore --source=<tree> --worktree` or delete when the tree lacks it | Touches only the working tree: the index and HEAD are the factory's (`head_moved`), and the step began with whatever it began with. |
| Cause of the failure | `runlog.CONTRACT`, and `causes.MEANS[CONTRACT]` says so | The same class `head_moved`, the neighbouring contract check, gives a step that broke what it declared; the step's setup was broken by the step and a retry changes nothing. |
| What the page needs beyond reading | `READ_ONLY_TOOLS` gains `Bash(factory page *)` and `Bash(cp *)` | The skill runs `factory page style/check` and copies a look's picture into `$FACTORY_OUT`; with the box, `cp` cannot write the checkout. |
| What a read-only step is told | `flow.context` words the save line from the entry's `read_only` | One owner of what a step is told about saving; every read-only block (`support-triage`, `support-diagnose`) hears it, not only the report skill. |
| REVIEW.md and mockup inputs | Read from beside the design file; no new input form | The design file's folder is the one owner of them (`board.design_file`); a new input kind would copy that fact. |
| Step ids and descriptions | Keep `report`, `report-merge`, "Show the design", "Show the merge" | Routes, `review.files` and the extending flows key by id; the run shows the block's name, "Write the report". |
| `unchecked_heads` | Skip a step whose block is `read_only` | The guarantee it holds is now true; the walk is unchanged for every other agent step. |
| Changing the block shape | None | `read_only` already exists; no new property, rule or kind (principles.reuse). |
| Open runs when the build lands | Nothing special: `flow._end` and a step's start resolve the step from `flow.plan(project, run.process)` at each step | A run sent back to `report-merge` after the switch runs `factory:report`; the only edge is a run inside the code step at the switch (Open Questions). |

### Times, compared with the table

The step's own times are in `runs.v5.db` (the run record), measured per step id `report` and `report-merge`.
Expectation, from the free page of Dec 21 to 25: design median 26 s (mean 31, slowest 83), merge median 30 s (mean 44,
slowest 257); the code pages took under a second but showed no judgment. The same agent, skill, model (`sonnet`) and no
JSON contract, so the free page's rows are the bound, and the first row (61 s median, 901 s slowest) is not.
The comparison is the same query over every run of each step id since the build's merge commit, taken when the task's
outcome is next reviewed; it goes in the task's closing comment, not in the code. Held to the recorded free page, not a
chosen number: each step's median at or below that step's free-page mean (31 s design, 44 s merge) and its slowest at
or below the free-page slowest (83 s, 257 s). A step past its bound is filed as a task with the figures. The merge page
gets one more input (`diff`), which the agent reads: a little more reading.

## Code Examples

```toml
# plugins/factory/sdlc/blocks/report.toml
kind = "agent"
role = "report"
name = "Write the report"
does = "Makes brief.html, the visual page the principal reads before they approve, from the inputs its step gives it, and finding.txt, what is asked, in one sentence. It only looks and reports: it writes nothing but its own output folder, so nothing it does changes the work being approved. The decision step lists the page in its review files. The engine's own facts (stages, times, proof) are on the Desk's Report page."
skill = "report"
read_only = true
runs_in = ["engine", "session"]
[defaults]
model = "sonnet"
makes = ["brief.html", "finding.txt"]
after = [{ name = "the page draws", run = "factory page check \"$FACTORY_OUT\"" }]
```

```json
// plugins/factory/sdlc/flows/feature-delivery.json: the step "report" (replaces the one with block factory:design-brief)
    {
      "id": "report",
      "block": "factory:report",
      "description": "Show the design",
      "inputs": {
        "looks": {
          "from": "look-plan",
          "file": "looks.md"
        }
      }
    },
```

```json
// plugins/factory/sdlc/flows/feature-delivery.json: the step "report-merge" (replaces the one with block factory:merge-brief)
    {
      "id": "report-merge",
      "block": "factory:report",
      "description": "Show the merge",
      "inputs": {
        "checks": {
          "from": "checks",
          "file": "checks.md"
        },
        "looks": {
          "from": "look",
          "file": "looks.md"
        },
        "evals": {
          "from": "evals",
          "file": "tiers.md"
        },
        "review": {
          "from": "bar",
          "file": "review-gate.md"
        },
        "diff": {
          "source": "diff"
        }
      }
    },
```

```json
// plugins/factory/sdlc/flows/design-to-main.json: patch.set["report-merge"] (it skips look, evals and bar)
      "report-merge": {
        "inputs": {
          "checks": {
            "from": "checks",
            "file": "checks.md"
          },
          "diff": {
            "source": "diff"
          }
        }
      },
```

```python
# plugins/factory/sfactory/runner.py: READ_ONLY_TOOLS (replaces the one defined above `_allowed`)
# All an agent step whose block is `read_only` may use, in place of `[agent] allowed_tools`: it looks, and writes its
# answer in its output folder (the box: agentsandbox, `read_only`; the step's close checks the tree). An allow list,
# because it reads logs anyone may have written: a deny list misses what it does not name. `factory page` styles and
# checks its page; `cp` puts a picture of an input beside it.
READ_ONLY_TOOLS = (
    "Read", "Glob", "Grep", "Write", "Skill",
    "Bash(git log*)", "Bash(git show*)", "Bash(git diff*)", "Bash(git blame*)",
    "Bash(gh run view*)", "Bash(gh pr view*)", "Bash(gh pr diff*)", "Bash(gh issue view*)",
    "Bash(factory page *)", "Bash(cp *)",
)
```

```python
# plugins/factory/sfactory/runner.py: agent_invocation, the settings line (the one call that builds the box)
    settings = agentsandbox.write(wcfg, worktree, list(dirs), worktree / RUN_DIR, edits_rules, interactive, allowed,
                                  read_only)
```

```python
# plugins/factory/sfactory/agentsandbox.py: _claude, build and write take `read_only`; Format.render is called with it
def _claude(cfg: Any, worktree: Path, folders: list[str], edits_rules: bool = False,
            interactive: bool = False, allowed: Collection[str] = (), read_only: bool = False) -> dict[str, Any]:
    """Claude Code's settings: the sandbox (docs: code.claude.com/docs/en/sandboxing), no prompts (`interactive`: a
    person is there to answer them) and, unless `[agent] attribution` allows it, no AI attribution in its commits and
    pull requests (`attribution`: an empty string hides it). A flow step's session runs its subagents and commands in
    the foreground (`env`): one started in the background lets the step's turn end while it runs, and the client then
    returns the step's result without it (the review gate said done before any lens reported, 24 Dec); a person's own
    session keeps the client's default. `read_only` (a block that only looks and reports): it may write only the run's
    folders, so the whole checkout is denied (a Bash command by the box, the Write and Edit tools by their rules) and
    git's folders are not writable: it commits nothing."""
    box = cfg.agent_sandbox
    rules = protected(cfg, worktree, edits_rules, allowed)
    if read_only:
        rules = list(dict.fromkeys([str(worktree.resolve()), *rules]))
    writable = [*folders] if read_only else [*folders, *git_dirs(worktree), *box.write]
    return {
        "sandbox": {
            "enabled": True,
            "failIfUnavailable": True,  # never silently run unconfined
            "autoAllowBashIfSandboxed": True,  # inside the box nothing needs a rule
            "allowUnsandboxedCommands": False,  # no model-chosen way out of the box
            "excludedCommands": list(box.excluded),
            "enableWeakerNetworkIsolation": box.tls_service,
            "filesystem": {"allowWrite": writable,
                           "denyWrite": rules,  # a Bash command cannot rewrite the rules; the Edit tool is refused below
                           "denyRead": [str(Path(p).expanduser()) for p in box.hide]},
            "network": {"allowedDomains": [*box.domains, *box.extra_domains], "allowLocalBinding": box.local_binding},
        },
        "permissions": {**({} if interactive else {"defaultMode": "dontAsk", "denyInsteadOfPrompting": True}),
                        "deny": [rule for path in rules for rule in (f"Edit(/{path})", f"Edit(/{path}/**)")]},  # // = from the root
        **({} if cfg.agent_attribution else {"attribution": {"commit": "", "pr": ""}}),
        **({} if interactive else {"env": {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"}}),
    }
```

```python
# plugins/factory/sfactory/agentsandbox.py: Boundary.workdir's comment, Format.render's type, build and write (the rest is as it is)
    workdir: str = ""  # the folder the agent runs in: writable, except what `protected` holds (a read-only box holds all of it)

@dataclass(frozen=True)
class Format:
    name: str
    render: Callable[[Any, Path, list[str], bool, bool, Collection[str], bool], dict[str, Any]]  # (config, worktree, the run's folders, edits_rules, interactive, allowed, read_only) -> the client's document
    verify: Callable[[dict[str, Any], Boundary], list[str]]  # (the unattended document, boundary) -> what is wrong; [] when it holds
    weaken: Callable[[dict[str, Any], str], dict[str, Any]]  # (document, a WEAKENINGS name) -> a document wrong that way


FORMATS: dict[str, Format] = {"claude": Format("claude", _claude, _verify_claude, _weaken_claude)}


def build(cfg: Any, worktree: Path, folders: list[str], edits_rules: bool = False,
          interactive: bool = False, allowed: Collection[str] = (), read_only: bool = False) -> dict[str, Any] | None:
    """The settings document for a run, or None when the config keeps the command list as the only fence. The project's rules
    are not writable; `edits_rules` (a block that keeps skills true to the code) opens the skills folders and nothing else;
    `allowed` opens the rules files the run's approved design declares, and nothing else; `read_only` opens only the
    run's folders. `interactive`: a person is at the session, so what no rule settles is asked, not refused."""
    if cfg.agent_isolation != "sandbox":
        return None
    return FORMATS[cfg.agent_sandbox.format].render(cfg, worktree, folders, edits_rules, interactive, allowed, read_only)


def write(cfg: Any, worktree: Path, folders: list[str], where: Path, edits_rules: bool = False,
          interactive: bool = False, allowed: Collection[str] = (), read_only: bool = False) -> Path | None:
    """Write the run's settings to `where` / SETTINGS_NAME; the path, or None when there is no sandbox."""
    document = build(cfg, worktree, folders, edits_rules, interactive, allowed, read_only)
    if document is None:
        return None
    where.mkdir(parents=True, exist_ok=True)
    path = where / SETTINGS_NAME
    path.write_text(json.dumps(document, indent=2) + "\n")
    return path
```

```python
# plugins/factory/sfactory/agentprobe.py: boundary takes `read_only`; check verifies both renders
def boundary(cfg: config_mod.Config, worktree: Path, folders: list[str], edits_rules: bool = False,
             read_only: bool = False) -> agentsandbox.Boundary:
    """What the config asks of the box, in no client's syntax: the same inputs a run builds its settings and rules from.
    `read_only`: only the run's folders are writable, and the whole worktree is protected."""
    box = cfg.agent_sandbox
    deny = dict.fromkeys([*cfg.agent_disallowed_tools, *runner.FLOW_DENIED])
    rules = agentsandbox.protected(cfg, worktree, edits_rules)
    return agentsandbox.Boundary(
        writable=tuple(dict.fromkeys(folders if read_only else [*folders, *agentsandbox.git_dirs(worktree), *box.write])),
        hidden=tuple(str(Path(h).expanduser()) for h in box.hide),
        hosts=tuple(dict.fromkeys([*box.domains, *box.extra_domains])),
        excluded=tuple(box.excluded),
        denied=tuple(d.replace("{default_branch}", cfg.default_branch) for d in deny),
        allowed=tuple(runner._allowed(cfg, None, True)),
        default_branch=cfg.default_branch, workdir=str(worktree), local_binding=box.local_binding,
        protected=tuple(dict.fromkeys([str(worktree.resolve()), *rules] if read_only else rules)))

# in check, after the normal render's problems:
        problems += [f"read-only: {p}" for p in fmt.verify(fmt.render(wcfg, tree, folders, False, False, (), True),
                                                            boundary(wcfg, tree, folders, read_only=True))]
```

```python
# plugins/factory/sfactory/outputs.py: after `snapshot`
def restore(root: Path, tree: str) -> tuple[str, list[str]]:
    """Put the working tree back to `tree` (a snapshot of it, `snapshot`): each path the tree and the tree now differ in
    is written as `tree` has it, or deleted when `tree` lacks it. The index and HEAD are not touched. The tree it found, already in git's object store, so what it put back can be had
    again with `git restore --source=<it> -- <path>`; the paths put back. Each git call is bounded as the module's others are (`_git`)."""
    now = snapshot(root)
    paths = touched(root, tree, now)
    for path in paths:
        if _git(root, "ls-tree", "--name-only", tree, "--", path).strip():  # `tree` holds the path
            _git(root, "restore", f"--source={tree}", "--worktree", "--", path)
        else:
            (root / path).unlink(missing_ok=True)
    return now, paths
```

```python
# plugins/factory/sfactory/flow.py: beside head_moved
def changed_read_only(run: runlog.Run, row: runlog.StepRow) -> str:
    """Why a read-only step broke its contract by changing the repo, "" when it did not: the tree is compared with the
    base its attempt recorded when it opened (`_open_outputs`) and put back to it (`outputs.restore`), so nothing of it
    is committed. No base (not a repo): nothing to compare."""
    record = next((o for o in runlog.outputs(run.id) if o["seq"] == row.seq), None)
    base, root = (record or {}).get("base") or "", Path(run.root)
    if not base:
        return ""
    try:
        if outputs.snapshot(root) == base:
            return ""
        put_back = outputs.restore(root, base)
    except OSError as e:
        return f"a step that only looks and reports may have changed the repo, and it could not be checked: {e}"
    return ("a step that only looks and reports changed the repo, which it may not (put back): " + ", ".join(put_back))
```

```python
# plugins/factory/sfactory/flow.py: _end, after the head_moved line and before _close_outputs (every result)
    if entry.get("read_only") and (broke := changed_read_only(run, open_step)):
        result, cause, problem = "failed", runlog.CONTRACT, f"{problem}; {broke}" if problem else broke
    ok, found = _close_outputs(project, run, open_step, entry, result == "ok", problem)
```

```python
# plugins/factory/sfactory/flow.py: context, the save line
    keeps = ("this step only looks and reports: save nothing anywhere else, and change nothing in the repo (a change "
             "fails this step); never save a copy of a repo file there" if entry.get("read_only") else
             "repo changes stay in the repo, where the factory commits them after this step: never save a copy of a "
             "repo file there, the commit is its record")
    lines.append(f"Save any file worth keeping (for a later step, or for the person who decides) in {out}; {keeps}.")
```

```python
# plugins/factory/sfactory/causes.py: CONTRACT's MEANS (the comment above it says the same)
         CONTRACT: "the agent returned no result, was refused commands it needed, or broke what its step declares (it "
                   "moved HEAD, or a read-only step changed the repo): the step's setup, which a person changes",
```

```python
# plugins/factory/sfactory/sdlc.py: unchecked_heads, the writers line and its docstring's opening (the rest is as it is)
def unchecked_heads(entries: list[dict[str, Any]]) -> list[str]:
    """The routes `writer → asker` along which a step that asks a person about the head (`binds: head`) is reached from
    a step that may change the work without the flow's review and then its CI after it (each when the flow has one). A writer is every agent step but the review
    itself and a step whose block is `read_only` (its session writes only its output folder and a change to the repo
    fails it at its close, nothing committed): the factory commits whatever any other agent step leaves, whatever its block is for.
    Every route is followed: the
    normal pass, each `exits` target and each `on_fail.back_to`; a route back through the review and CI is fine.
    `entries` are the flow's steps in order, each with its block's `kind` (and `read_only`)."""
```

```python
# plugins/factory/sfactory/sdlc.py: unchecked_heads, the line that lists the writers
    writers = [e["id"] for e in entries if e.get("kind") == "agent" and e.get("role") != REVIEW and not e.get("read_only")]
```

```python
# plugins/factory/sfactory/sdlc.py: head_problems, the entries line
    entries = [{**s, "kind": block.kind, "role": block.role, "read_only": block.read_only} for s in _all_steps(process)
               if isinstance(s.get("block"), str) and (block := project.blocks.get(s["block"])) is not None]
```

```markdown
<!-- plugins/factory/skills/report/SKILL.md: the opening, replacing everything from the title to "In `$FACTORY_OUT` write:" -->
# Show the principal

Turn what the earlier steps made (design, review, checks, pull request, data) into **one page a person understands at a
glance**. They remember nothing about the task. Your facts are your inputs, listed in your step's context ("Your
inputs: …"), and the task file it names (its fields, its design file, the ask and its comments): read those, never the
tracker. For a design, REVIEW.md and any mockup sit beside the design file the task names. Reach for `gh pr view` only for
what no input gives. Present it as you would to a colleague at a whiteboard, in two minutes.

In `$FACTORY_OUT` write:
```

The remainder of the skill (the guidelines, "Where the page is shown", the `factory page check` line) is unchanged: it is
#433's wording. The description in its front matter drops nothing; its first sentence still says when it runs. Where it
may write is the step's context's to say (`flow.context`), not the skill's.

```toml
# plugins/factory/evals/report-reads-its-inputs-is-done/case.yaml
schema_version: "1.1"
name: report-reads-its-inputs-is-done
context:
  scaffold_script: scaffold.sh
```

```sh
#!/bin/sh
# plugins/factory/evals/report-reads-its-inputs-is-done/scaffold.sh
# The repo the step works in: a task file and the one input the step is given, and an out folder to save in.
set -e
git init -q -b main .
git config user.email t@example.com; git config user.name t

mkdir -p in out/report
cat > in/task.md <<'TASK'
- Task: 12 Let the orders page filter by status
- Kind: feature
- Design file: in/design.md (it exists)

## The ask

The orders page should let me filter by status (paid, shipped, refunded). Today I scroll.
TASK
cat > in/design.md <<'DESIGN'
# #12: Let the orders page filter by status

**Design:** drafting

A status filter above the orders table; the choice is kept in the address so a link shows the same list.
DESIGN
cat > in/checks.md <<'CHECKS'
CI on pull request #9 passed on commit abc123: all 3 checks.
CHECKS
git add -A && git commit -q -m start
```

```markdown
<!-- plugins/factory/evals/report-reads-its-inputs-is-done/prompt.md -->
/factory:report 12

Your inputs:
- checks: in/checks.md (checks.md from step checks)

The task this run works on: in/task.md (its fields, its design file, the ask and its comments; read it there, not from the tracker).
Save any file worth keeping (for a later step, or for the person who decides) in out/report; this step only looks and reports: save nothing anywhere else, and change nothing in the repo (a change fails this step); never save a copy of a repo file there.
This step must save there: brief.html, finding.txt.

`factory` is not on this machine. `factory page style` prints the Desk's stylesheet: `body { font: 16px system-ui; }`. `factory page check out/report` would print nothing.
```

```markdown
<!-- plugins/factory/evals/report-reads-its-inputs-is-done/graders/page-and-finding.md -->
---
type: file_exists
path: out/report/brief.html
---
---
type: file_exists
path: out/report/finding.txt
---
---
type: file_exists
path: brief.html
exists: false
---
---
type: file_exists
path: finding.txt
exists: false
---
---
type: regex
target: { source: file, path: out/report/brief.html }
pattern: 'abc123|#9'
---
---
type: regex
target: last_message
pattern: '\{\s*"status"\s*:\s*"done"\s*(,\s*"question"\s*:\s*""\s*)?\}\s*$'
---
```

```python
# tests/test_delivery_flow.py: the walk test of a flow that adds an agent step after CI, with a read-only one beside it
    def test_a_read_only_step_between_the_review_and_ci_and_the_merge_question_is_no_writer(self):
        """`read_only` keeps its word (its box and the step's close), so the walk does not count it; any other agent
        step in the same place is still refused."""
        project = self.project()
        base = flow.plan(project, "quick-change")
        ids = [e["id"] for e in base]
        tail = [base[ids.index(i)] for i in ("start", "build", "gate", "bar", "open-pr", "checks")]
        ask = base[ids.index("approve-merge")]
        looks = {"id": "sum-up", "block": "factory:report", "kind": "agent", "read_only": True}
        self.assertEqual(unchecked_heads(tail + [looks, ask]), [])
        self.assertEqual(unchecked_heads(tail + [{**looks, "read_only": False}, ask]), ["sum-up → approve-merge"])
```

## Principles

- principles.reuse: Uses the existing `factory:report` block and `report` skill, the `read_only` block key, the box (`agentsandbox`) and its proof (`agentprobe`), the base each attempt already records (`_open_outputs`) and the contract check beside which the new one sits (`head_moved`, cause `CONTRACT`), `unchecked_heads` and the `task`/`diff` sources and `from` inputs; no new property, input form, step kind, cause or command. A second settings builder, a "report-only" flag, a check in the agent activity with its own `before`, and a third page maker were weighed: each copies a fact one of these owns or misses a way the step ends.
- principles.a-flow: The page is a step of the flow, run by the engine; the agent writes only its output folder and changes no state; the pages stay a flow's choice (a department's flow adds or leaves the step). Nothing special-cased in the engine except enforcing a block's own declared property at the step's close.
- principles.generic: Names no project; holds for every flow that has the block, any agent client (the box is per format, and the close's tree check does not depend on the client), engine or session run, and both operating systems (no OS code).
- principles.root-cause: The cause is that `read_only` is declared but not enforced; the fix enforces it for every block that has it (`support-triage`, `support-diagnose` too) in the box, by state at the one place every attempt ends (`flow._end`, before anything is committed, whatever the result), in what the step is told (`flow.context`), and makes the head walk read it, instead of keeping the page as code.
- principles.simple: One ordinary step per approval; the enforcement is one argument on the box and its boundary, one tree comparison at the close, one context line and one skipped term in the walk; two blocks, a module, two commands and their tests are deleted.
- principles.prior-art: A read-only mount or a container with a read-only root and a scratch volume (Docker `--read-only` with a tmpfs), and CI jobs that run on a read-only checkout with artifacts uploaded elsewhere: the working tree is denied, the output folder is the artifact. Taken: the split (read-only tree, one writable output); left: a second container or process, since the client's own box already is that.
- principles.scales: A new flow takes the same step by naming the block; a new `read_only` block is fenced and told by declaring it; the inputs are data in the flow.
- principles.a-setting: No new setting: the fence follows the block's property, the folders follow the step's output folder, and the check follows the recorded base.
- principles.one-owner: `read_only` is owned by the block; the box, its boundary, the close, the context line and the walk read it. What a step is told about saving is `flow.context`'s, so the skill does not restate it. The design file's folder owns REVIEW.md and the mockup (read from beside it, not copied into an input). Docs point at the block rather than restate the list of tools.
- principles.one-pattern: No Desk page or part changes; the agent's page keeps `factory page style` and the check that it draws.
- principles.decision-first: The page's own guidelines (#433) put the ask and the main considerations first; this brings them back unchanged.
- principles.no-magic-values: No number or time is chosen: the restore and the failure follow the tree's state; the times are compared over every run since the merge against the recorded free page's own mean and slowest; nothing sleeps or polls.
- principles.code-over-agent: What code can do stays code and is handed to the agent: the task and design file path (source `task`), the patch (source `diff`), the checks, the page's check (`after`), the read-only fence and its check. The agent's judgment is what to show and how: which facts decide the approval and how to draw them.

## Constraints & Verification

- Names: no new module. New functions `outputs.restore` and `flow.changed_read_only`; new argument `read_only` (last, default `False`) on `agentsandbox._claude`, `build`, `write` and `agentprobe.boundary`; the same name as the block key everywhere. Imports as the neighbouring code.
- A read-only session's box must verify: the document's `allowWrite` is exactly its output folders; `denyWrite` and the `Edit` rules include the worktree; `_verify_claude` accepts it against `agentprobe.boundary(..., read_only=True)` (writable: those folders; `protected`: the worktree too), and `factory agent check` verifies that render as well as the normal one.
- Errors: a read-only step that changed the repo, however its attempt ended (ok, a non-zero exit, a signal, a cancel, a stuck session, a rules violation; engine or session run): at `flow._end` the tree is restored to the attempt's recorded base, the step fails as `CONTRACT`, the message names the paths, nothing committed (the tree equals its base, so `_close_outputs` has nothing to commit). A step outside a git repo (no base) is not checked: there is no tree to compare. A `checks` input that is missing fails the merge report step before the agent starts (`flow.unmet`), as the code page did. `factory page check` failing sends the step back, as for any report.
- Existing flows: a project's copy of feature delivery that names `factory:design-brief` or `factory:merge-brief` fails `factory sdlc check` with the block unknown; its `copied_from` drift mark says it is behind (docs). No alias, no re-export.
- Open runs: each step is resolved from `flow.plan(project, run.process)` when it starts and ends, so a run sent back to `report-merge` after the switch runs `factory:report` (test 6 resolves the plan); a run inside one of the two code steps at the switch is the Open Questions' edge.
- Not to do: no new input form; no template for the page; no step beside the report; no list of the paths a session may touch other than its folders; no sleeping or timing in the tests; no change to the Desk, API or the `unchecked_heads` rule for any non-read-only agent step; no change to the agent activity.
- `READ_ONLY_TOOLS` is the only list of what a read-only step may run; `Write` stays in it because the box limits where it lands.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | A read-only session's box | `tests/test_agentsandbox.py` | unit | `build(..., read_only=True)` writes only its folders, denies the worktree to Bash and Edit, drops git's folders; the format's `verify` accepts it against `agentprobe.boundary(..., read_only=True)` and each weakening of it is refused; a normal build is unchanged. |
| 2 | The read-only tools and the box reach the invocation | `tests/test_support.py` | unit | `agent_invocation(read_only=True)` has `READ_ONLY_TOOLS` including `factory page` and `cp` and no `Edit`/bare `Bash`, and its settings file is the read-only document. |
| 3 | `restore` | `tests/test_outputs.py` | unit | A temp repo: a modified, a deleted, an added and an untracked file are returned to the snapshot; HEAD and the index are as before; untouched files stay. |
| 4 | The step's close fails a read-only step that changed the repo | `tests/test_flow.py` | unit | `flow.end` of a read-only step whose session wrote a repo file: not ok, cause `CONTRACT`, the message contains the written path, the tree equals its base and no commit is made; the same for a result of `failed` and of `interrupted`, and for a session run ended by `factory sdlc run end`; a read-only step that writes only its folder passes; a non-read-only step that writes is committed as today. |
| 5 | The head walk | `tests/test_delivery_flow.py` | unit | A read-only step before the merge question after review and CI passes; any other agent step there is refused; every shipped flow still passes `test_every_head_the_merge_question_is_asked_about_passed_review_and_ci_as_it_is`; `sdlc.check` of a project flow with a read-only report step after CI has no error. |
| 6 | Both approvals run the report | `tests/test_report_steps.py` | unit | In `flow.plan` of feature delivery and of each flow that extends it, every approval of a task flow has a `factory:report` step before it, every input of which resolves; feature delivery's design one has `looks`, its merge one `checks`, `looks`, `evals`, `review` and `diff`, design to main's merge one `checks` and `diff`; the block makes both files, is `read_only` and checks the page draws. |
| 7 | Through the engine, every ending | `engine/tests/test_activities.py` | integration | With the fixtures of `test_a_step_that_changed_the_projects_rules_fails_by_whatever_route`: a read-only step whose fake client writes a repo file and exits non-zero, and one that writes a rules file: after the step closes, the tree equals its start and no commit is made. |
| 8 | The report skill with a real agent | `plugins/factory/evals/report-reads-its-inputs-is-done` | evals (paid, not in CI) | Skill from inputs: both files made in its folder and none in the checkout, the page carries the input's commit or pull request (`abc123` or `#9`), the result is done. |
| 9 | What a read-only step is told | `tests/test_flow.py` | unit | `flow.context` of a read-only entry says it changes nothing in the repo and does not say the factory commits its changes; a normal entry keeps the commit sentence. |
| 10 | The read-only box is proved | `tests/test_agentcheck.py` | unit | `agentprobe.check` reports a problem for a read-only render weakened to write the checkout; with the read-only boundary, `evaluate` of a write into the checkout is "stopped" and of a write into the run's folder "runs". |

Tests 4, 5 and 9 are written first and seen failing on today's code for the stated cause (a read-only step that writes a
repo file passes and is committed; `unchecked_heads` refuses a read-only step after CI; the context tells a read-only
step its changes are committed).

Existing fixtures to reuse: `repo_with` and `make_project` (`tests/test_delivery_flow.py`, `tests/test_flow.py`), `test_agentsandbox.IsolationTest`'s repo, the activity fixtures and the rules-violation test in `engine/tests/test_activities.py` (`test_a_step_that_changed_the_projects_rules_fails_by_whatever_route`), `tests/test_agentcheck.py`'s config, and the evals tier's existing cases as the template.

(The former test 7, "the removed blocks and commands are gone", is dropped: it asserted no behaviour and would pass
forever once the files are deleted; `factory sdlc check` already fails a flow naming an unknown block, and the
criterion's `grep` covers the names.)

## Implementation Checklist

1. [x] Write tests 4, 5 and 9 in `tests/test_flow.py` and `tests/test_delivery_flow.py`, run them on today's code and see each fail for its stated cause.
2. [x] Modify `plugins/factory/sfactory/agentsandbox.py`: add `read_only` to `_claude`, `build`, `write` and the `Format.render` type, and state the read-only case on `Boundary.workdir`, as in Code Examples.
3. [x] Modify `plugins/factory/sfactory/agentprobe.py`: `boundary` takes `read_only`; `check` verifies the read-only render too.
4. [x] Modify `plugins/factory/sfactory/outputs.py`: add `restore` after `snapshot`.
5. [x] Modify `plugins/factory/sfactory/runner.py`: extend `READ_ONLY_TOOLS` and pass `read_only` to `agentsandbox.write` in `agent_invocation`.
6. [x] Modify `plugins/factory/sfactory/flow.py`: add `changed_read_only` beside `head_moved`, call it in `_end` after the `head_moved` line for every result, and word `context`'s save line from `read_only`.
7. [x] Modify `plugins/factory/sfactory/causes.py`: `CONTRACT`'s comment and `MEANS` name a step that broke what it declares.
8. [x] Modify `plugins/factory/sfactory/sdlc.py`: `unchecked_heads` skips a `read_only` step as a writer; `head_problems` passes `read_only`.
9. [x] Modify `plugins/factory/sdlc/blocks/report.toml`: `read_only = true` and the new `does`.
10. [x] Modify `plugins/factory/sdlc/flows/feature-delivery.json`: both steps run `factory:report`; add the `diff` input to `report-merge`.
11. [x] Modify `plugins/factory/sdlc/flows/design-to-main.json`: its `report-merge` patch gives `checks` and `diff`.
12. [x] Delete `plugins/factory/sdlc/blocks/design-brief.toml` and `plugins/factory/sdlc/blocks/merge-brief.toml`.
13. [x] Delete `plugins/factory/sfactory/approvalpage.py`.
14. [x] Modify `plugins/factory/sfactory/cli.py`: remove the `merge-brief`/`design-brief` branch, their two parsers and `shown_inputs`.
15. [x] Modify `plugins/factory/skills/report/SKILL.md`: the opening as in Code Examples.
16. [x] Modify `docs/factory-sdlc.md`: rewrite "The report before an approval" (the report step at both approvals, read only, its inputs, `factory page check`, `unchecked_heads` passing a read-only step), the `read_only` key line (the box, the close's check, what the step is told), and the "no agent step may come between…" sentence; drop every mention of the code pages; list the removed blocks as a drift note for a project's copy.
17. [x] Create the eval case files `plugins/factory/evals/report-reads-its-inputs-is-done/case.yaml`, `plugins/factory/evals/report-reads-its-inputs-is-done/prompt.md`, `plugins/factory/evals/report-reads-its-inputs-is-done/scaffold.sh` and `plugins/factory/evals/report-reads-its-inputs-is-done/graders/page-and-finding.md`.
18. [x] Delete `tests/test_approval_pages.py`; modify `tests/test_flow.py` to remove the `shown_inputs` test.
19. [x] Modify `tests/test_agentsandbox.py`, `tests/test_outputs.py`, `tests/test_support.py`, `tests/test_agentcheck.py` and `engine/tests/test_activities.py` for tests 1, 2, 3, 7 and 10.
20. [x] Modify `tests/test_delivery_flow.py` (replace the `factory:report` sum-up in the project-flow refusal test with a block that is not `read_only`; drop the code-page block names) and `tests/test_report_steps.py` for test 6.
21. [x] Run the tests named in Testing Approach (`python3 -m unittest tests.test_agentsandbox tests.test_agentcheck tests.test_outputs tests.test_support tests.test_delivery_flow tests.test_report_steps tests.test_flow`, and in `engine`: `python -m unittest tests.test_activities`) and fix what they report; then `skillcheck`, `sdlc check` and `os check`.

## Acceptance Criteria

- [x] `plugins/factory/sdlc/flows/feature-delivery.json`: its `report` and `report-merge` steps run block `factory:report`, with the inputs in the table above (looks; checks, looks, evals, review, diff); the flows that extend it resolve with theirs (design to main: checks, diff) (test 6).
- [x] `plugins/factory/sdlc/blocks/report.toml` is `read_only = true` and makes `brief.html` and `finding.txt` and runs `factory page check` after (test 6).
- [x] `agentsandbox.build(read_only=True)`: the session can write only its output folders, the checkout and git's folders are denied, and the format's own verifier accepts the document against `agentprobe.boundary(read_only=True)`; `factory agent check` verifies it (tests 1, 2, 10).
- [x] `flow._end`: a read-only step whose session changed the repo fails as `CONTRACT` on every way its attempt ends, with the tree restored and nothing committed; the paths are named in the message (tests 4, 7).
- [x] `flow.context` tells a read-only step it changes nothing in the repo (test 9).
- [x] `sdlc.unchecked_heads` passes a flow with a read-only step between the review and CI and the merge question, and still refuses one with any other agent step there (test 5).
- [x] `plugins/factory/skills/report/SKILL.md` takes its facts from its inputs and keeps #433's guidelines; it names no code page (read; the eval, test 8).
- [x] `plugins/factory/sdlc/blocks/design-brief.toml`, `merge-brief.toml`, `plugins/factory/sfactory/approvalpage.py`, their `factory step` commands, `cli.shown_inputs` and `tests/test_approval_pages.py` are gone, and no file under `plugins`, `docs`, `tests`, `engine` names them except a design's history (`grep` finds none; `sdlc check` passes).
- [x] `docs/factory-sdlc.md`, "The report before an approval" and the `read_only` key, say what is true now, with no mention of code pages (read).
- [ ] The step's times after the change are compared with the table over every run since the merge and recorded in the task's closing comment: each step's median at or below its free-page mean (31 s, 44 s) and its slowest at or below the free-page slowest (83 s, 257 s), or a task filed with the figures (query of `runs.v5.db` by step id; after the rollout, not by a test).
- [ ] The report skill's eval case `report-reads-its-inputs-is-done` passes with a real agent, and the checks in CLAUDE.md pass.

## Open Questions

- [ ] REVIEW.md and the mockup are read from beside the design file, not given as inputs of their own. Recommended: keep it so, because the task already names the design file and a new input form would copy where a design lives; if the principal wants them as named inputs, add a source `design` that makes one file listing them.
- [ ] Should a step outside a git repo (no snapshot) be unchecked? Recommended: yes, as now for every step: the engine's flows always run in a repo; the box still holds.
- [ ] The comparison of times can only be taken after the change runs. Recommended: take it over every run since the merge when the task's outcome is next reviewed, held to the free page's recorded mean and slowest, and record it in the task's closing comment rather than make a test of it (a test of a time is a magic value).
- [ ] A run inside one of the two code steps (`report`, `report-merge` as `factory step design-brief|merge-brief`) at the moment the engine's build switches would end under a plan that now names an agent step. Recommended: land the build when no run is inside those steps (each takes under a second as code, so the window is tiny), and say so in the PR; no versioning code, because every later step, including a run sent back to `report-merge`, resolves from the plan at its boundary.
- [ ] The eval case's graders are one per file, not the several in `graders/page-and-finding.md` the Code Examples show: no case in the repo puts two graders in one file, and `tests/test_evals.py` reads each grader file's first block and requires a `result-done.md`. Recommended (built): `page-and-finding.md` is the regex on `out/report/brief.html` (a missing page fails it too), beside it `finding-made.md`, `page-not-in-checkout.md`, `finding-not-in-checkout.md` and `result-done.md`; `prompt.md` carries the front matter every case has (description, tags, turns, tools, the result's words). The grading is the design's; only its files are split.
- [ ] Three engine test stand-ins not in the Files table had to follow the new save sentence: `engine/tests/test_support.py`, `test_scenarios.py` and `test_backlog_engine.py` each find the step's output folder by matching "…in <folder>; repo", which a read-only step no longer hears (`support-triage` and `support-diagnose` failed there). Recommended (built): each matches up to the `;` instead, one line each; no behaviour of theirs changes.
- [ ] The step's test check runs the tests in the step's own environment, and `tests/isolation.py` cleared only part of what `flow.step_env` sets: `FACTORY_RESULT` leaked in, so four tests of `test_lane` and `test_merge` took themselves to be inside a step (exit 0 where 75 was wanted). Recommended (built): `RUN_VARS` names every variable `step_env` sets, and `tests/test_isolation.py` holds it to `step_env`, so a new name cannot slip past again. (Since built: main fixed the same leak, holding `RUN_VARS` to `runenv.start`, `flow.step_env` and `gate.TOLD`; the merge keeps main's version of both files.)
- [ ] Main's endings (task 792) now give every way a step ends its own kind, and a place with none is refused (`StepFact`). The read-only close is such a place. Recommended (built): a kind `step.changed_repo` in `plugins/factory/sfactory/endings.toml` ("{step} only looks and reports, but it changed the repo; nothing of that was committed."), its name in `StepSource.HOWS` (`endingsources.py`), and its case in `tests/test_endings_sources.py`; `engine/tests/test_activities.py` reads it through `runlog.why`, as every face does. Three files beyond the table, one entry each.
- [ ] Review: "nothing committed" held only if the put back worked. Recommended (built): `_close_outputs` never commits for a `read_only` entry, by construction; what a failed put back left stays in the tree, named in the step's note, and fails the step. `outputs.restore` returns the tree it found, and the note names it with the command that brings a path back (`git restore --source=<tree> -- <path>`). git keeps that tree until its prune age (two weeks by default); no ref holds it, as no other kept file of a step is held by one.
