# #784: The approval pages are the agent's again: one plain report step that reads its inputs and writes only its page

**Design:** drafting

## Description

Since Dec 25 feature delivery's two approval pages are made by code (`factory:design-brief`, `factory:merge-brief`), not by
an agent that decides how best to present, as #433 had it. The reason for the merge page was real: an agent step after the
review and CI could change the head a person approves, and `read_only`, the block property meant for "looks and reports",
does not hold (its session can still write anywhere in the checkout, and the factory commits what it leaves). This
makes `read_only` true (a session that writes only its output folder; a repo change fails the step and is undone, nothing
committed; `unchecked_heads` does not count it), then puts one plain `factory:report` step, `read_only`, back at both
approvals with its facts as inputs, and deletes the code pages.

## Files to Create/Modify

| # | File | Action | Description |
|---|---|---|---|
| 1 | `plugins/factory/sdlc/blocks/report.toml` | Modify | The report block is `read_only`; its `does` says it reads its inputs and writes only its page. |
| 2 | `plugins/factory/sdlc/blocks/design-brief.toml` | Delete | The code page for the design approval goes. |
| 3 | `plugins/factory/sdlc/blocks/merge-brief.toml` | Delete | The code page for the merge approval goes. |
| 4 | `plugins/factory/sdlc/flows/feature-delivery.json` | Modify | Both report steps run `factory:report`; the merge one gets the `diff` source as an input. Flows that extend it inherit this. |
| 5 | `plugins/factory/sfactory/approvalpage.py` | Delete | The code that made both pages. |
| 6 | `plugins/factory/sfactory/cli.py` | Modify | Remove the `design-brief` and `merge-brief` step commands and `shown_inputs`, which only the merge page used. |
| 7 | `plugins/factory/sfactory/runner.py` | Modify | `READ_ONLY_TOOLS` gains `factory page` and `cp`; `agent_invocation` tells the sandbox the step is read-only. |
| 8 | `plugins/factory/sfactory/agentsandbox.py` | Modify | A read-only session's box: writable only in its output folders, the whole checkout and git's folders denied, `Write`/`Edit` refused there. |
| 9 | `plugins/factory/sfactory/outputs.py` | Modify | `restore`: put the working tree back to a snapshot, touching nothing else (index, HEAD). |
| 10 | `engine/engine/activities/agent.py` | Modify | After a read-only session, a changed checkout is restored and fails the step as its contract (cause `CONTRACT`). |
| 11 | `plugins/factory/sfactory/sdlc.py` | Modify | `unchecked_heads` does not count a `read_only` agent step as a writer; `head_problems` passes `read_only` to it. |
| 12 | `plugins/factory/skills/report/SKILL.md` | Modify | Reads its inputs instead of `gh pr view` and `factory task show`; no mention of code pages. |
| 13 | `docs/factory-sdlc.md` | Modify | "The report before an approval" and the `read_only` block key say what is true now. |
| 14 | `plugins/factory/evals/report-reads-its-inputs-is-done/case.yaml` | Create | Eval case: the report skill with a real agent. |
| 15 | `plugins/factory/evals/report-reads-its-inputs-is-done/prompt.md` | Create | The step's own prompt: the skill, its inputs, where to save. |
| 16 | `plugins/factory/evals/report-reads-its-inputs-is-done/scaffold.sh` | Create | The repo and the input files the step reads. |
| 17 | `plugins/factory/evals/report-reads-its-inputs-is-done/graders/page-and-finding.md` | Create | Graders: both files made, the result done. |
| 18 | `tests/test_approval_pages.py` | Delete | Tests of the removed code pages. |
| 19 | `tests/test_flow.py` | Modify | Remove the test of `cli.shown_inputs`. |
| 20 | `tests/test_report_steps.py` | Modify | Both approvals run `factory:report` with the inputs; the code-page assertions go. |
| 21 | `tests/test_delivery_flow.py` | Modify | `unchecked_heads` passes a read-only step and still refuses any other agent step; the code-page block names go. |
| 22 | `tests/test_support.py` | Modify | The read-only tool list (with `factory page`, `cp`) and that the session's box is passed. |
| 23 | `tests/test_agentsandbox.py` | Modify | A read-only document: writable only in its folders, checkout denied, verified by the format's own verifier. |
| 24 | `tests/test_outputs.py` | Modify | `restore` returns a tree to a snapshot and leaves index and HEAD alone. |
| 25 | `engine/tests/test_activities.py` | Modify | A read-only step that changes the repo fails with nothing left; one that only writes its folder passes. |

Rules files in this list: `plugins/factory/skills/report/SKILL.md`, `plugins/factory/sdlc/blocks/report.toml`,
`design-brief.toml`, `merge-brief.toml` and `plugins/factory/sdlc/flows/feature-delivery.json`. They are the factory's own
shipped skills, blocks and flow, changed in this task; no project's rules file (`.factory.toml`, `.factory/`) changes.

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

Today `read_only` only narrows the *tool list* (`runner.READ_ONLY_TOOLS`). Three things undo it:
`Write` is in that list and, with the sandbox, writes anywhere in the worktree (`agentsandbox._claude` allows the
worktree and git's folders); the engine commits whatever the step left (`flow._close_outputs`); and `unchecked_heads`
counts every non-review agent step as a writer, so a "looking" step cannot sit before a head question. The class is "a
declared property that nothing enforces", and the fix enforces it in the two places that can: the OS box (a write is
refused where it happens) and the engine (whatever still changed is undone and fails the step). The check is by state
(the working tree against the snapshot the step began on, `outputs.snapshot`), not by a list of tools, so it holds for
any route (`cp`, `git` plumbing, a client with no sandbox: `[agent] isolation = "allowlist"`).

| Layer | Holds | Where |
|---|---|---|
| The box (sandbox) | a read-only session can write only its output folders; the checkout and git's folders are denied, `Write`/`Edit` there are refused | `agentsandbox._claude(read_only=True)` |
| The engine's check | the checkout is the tree the step began on; else restore it and fail the step as its contract, nothing committed | `activities/agent.py`, `outputs.restore` |
| The flow check | a `read_only` step is not a writer of the head | `sdlc.unchecked_heads` |

### The report's inputs

| Approval | Inputs | Given by |
|---|---|---|
| Design | the task and its design file path | every agent step (`task.md`, source `task`) |
| Design | `looks` (what will be looked at) | `from look-plan looks.md` |
| Design | the design, its `REVIEW.md`, the mockup | beside the design file the task names (the design step's own contract: `REVIEW.md`, `mockup.html` in that folder), read by the skill |
| Merge | `checks`, `looks`, `evals`, `review` | `from` the steps that made them, as `merge-brief` took them |
| Merge | `diff` | source `diff` (the run's patch, made by code once per attempt) |

The merge step needs `checks` (an input of kind `from` that must exist: `flow.unmet`/`_kept_file` fail the step with
"step `checks` hasn't kept `checks.md`" when it is missing), as the code page's one required input was. A record a step did
not leave is the skill's to say is missing: it is not guessed.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| How the box is made read-only | An argument on the existing `agentsandbox` build (`read_only`), not a second settings builder | One owner of the box; the format's own `verify` and `weaken` cover it (testing.real-subject). |
| How a write that gets through is caught | The snapshot the engine already takes (`before`) against the tree after; restore, fail | State, not a tool list; no new record; catches `allowlist` isolation and git plumbing too. |
| Restoring | Per touched path, `git restore --source=<tree> --worktree` or delete when the tree lacks it | Touches only the working tree: the index and HEAD are the factory's (`head_moved`), and the step began with whatever it began with. |
| Cause of the failure | `runlog.CONTRACT` | The step's setup was broken by the step; a retry changes nothing; same as a denied tool. |
| What the page needs beyond reading | `READ_ONLY_TOOLS` gains `Bash(factory page *)` and `Bash(cp *)` | The skill runs `factory page style/check` and copies a look's picture into `$FACTORY_OUT`; with the box, `cp` cannot write the checkout. |
| REVIEW.md and mockup inputs | Read from beside the design file; no new input form | The design file's folder is the one owner of them (`board.design_file`); a new input kind would copy that fact. |
| Step ids and descriptions | Keep `report`, `report-merge`, "Show the design", "Show the merge" | Routes, `review.files` and the extending flows key by id; the run shows the block's name, "Write the report". |
| `unchecked_heads` | Skip a step whose block is `read_only` | The guarantee it holds is now true; the walk is unchanged for every other agent step. |
| Changing the block shape | None | `read_only` already exists; no new property, rule or kind (principles.reuse). |

### Times, compared with the table

The step's own times are in `runs.v5.db` (the run record), measured per step id `report` and `report-merge`.
Expectation, from the free page of Dec 21 to 25: design median 26 s (mean 31, slowest 83), merge median 30 s (mean 44,
slowest 257); the code pages took under a second but showed no judgment. The same agent, skill, model (`sonnet`) and no
JSON contract, so the table's last three rows are the bound, and the first row (61 s median, 901 s slowest) is not.
After the build lands and the next ten approvals have run, the same query gives the new row; it goes in the task's closing
comment, not in the code. The merge page gets one more input (`diff`), which the agent reads: a little more reading.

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

```python
# plugins/factory/sfactory/runner.py: READ_ONLY_TOOLS (replaces the one defined above `_allowed`)
# All an agent step whose block is `read_only` may use, in place of `[agent] allowed_tools`: it looks, and writes its
# answer in its output folder (the box: agentsandbox, `read_only`; the engine's check of the tree). An allow list,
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
# plugins/factory/sfactory/agentsandbox.py: Format.render's type, build and write (the rest of the module is as it is)
@dataclass(frozen=True)
class Format:
    name: str
    render: Callable[..., dict[str, Any]]  # (config, worktree, the run's folders, edits_rules, interactive, allowed, read_only) -> the client's document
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
# plugins/factory/sfactory/outputs.py: after `snapshot`
def restore(root: Path, tree: str) -> list[str]:
    """Put the working tree back to `tree` (a snapshot of it, `snapshot`): each path the tree and the tree now differ in
    is written as `tree` has it, or deleted when `tree` lacks it. The index and HEAD are not touched. The paths put back."""
    now = snapshot(root)
    paths = touched(root, tree, now)
    for path in paths:
        held = subprocess.run(["git", "cat-file", "-e", f"{tree}:{path}"], cwd=root, capture_output=True).returncode == 0
        if held:
            _git(root, "restore", f"--source={tree}", "--worktree", "--", path)
        else:
            (root / path).unlink(missing_ok=True)
    return paths
```

```python
# engine/engine/activities/agent.py: after the `if changed:` block that fails a step for changing the project's rules
    if inp.read_only and before:  # a block that only looks and reports: the checkout is the tree it began on, or it failed
        now = await asyncio.to_thread(outputs.snapshot, worktree)
        if now != before:
            put_back = await asyncio.to_thread(outputs.restore, worktree, before)
            said = ("a step that only looks and reports changed the repo, which it may not (put back): "
                    + ", ".join(put_back))
            with open(inp.paths.log, "a") as log:
                log.write(f"\nfactory engine: {said}\n")
            return StepResult(ok=False, message=said, cause=runlog.CONTRACT)
```

```python
# plugins/factory/sfactory/sdlc.py: unchecked_heads, the writers line and its docstring's opening (the rest is as it is)
def unchecked_heads(entries: list[dict[str, Any]]) -> list[str]:
    """The routes `writer → asker` along which a step that asks a person about the head (`binds: head`) is reached from
    a step that may change the work without the flow's review and then its CI after it (each when the flow has one). A writer is every agent step but the review
    itself and a step whose block is `read_only` (its session writes only its output folder and a change to the repo
    fails it, nothing committed): the factory commits whatever any other agent step leaves, whatever its block is for.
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
what no input gives. You only look and report: you write nothing but the files below, in `$FACTORY_OUT`; a change to the
repo fails your step. Present it as you would to a colleague at a whiteboard, in two minutes.

In `$FACTORY_OUT` write:
```

The remainder of the skill (the guidelines, "Where the page is shown", the `factory page check` line) is unchanged: it is
#433's wording. The description in its front matter drops nothing; its first sentence still says when it runs.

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
Save any file worth keeping (for a later step, or for the person who decides) in out/report; repo changes stay in the repo, where the factory commits them after this step: never save a copy of a repo file there, the commit is its record.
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
type: regex
target: { source: file, path: out/report/brief.html }
pattern: '(?i)status'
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
        """`read_only` keeps its word (its box and the engine's check), so the walk does not count it; any other agent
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

- principles.reuse: Uses the existing `factory:report` block and `report` skill, the `read_only` block key, the box (`agentsandbox`), the engine's `before` snapshot, `unchecked_heads` and the `task`/`diff` sources and `from` inputs; no new property, input form, step kind or command. A second settings builder, a "report-only" flag and a third page maker were weighed: each copies a fact one of these owns.
- principles.a-flow: The page is a step of the flow, run by the engine; the agent writes only its output folder and changes no state; the pages stay a flow's choice (a department's flow adds or leaves the step). Nothing special-cased in the engine except enforcing a block's own declared property.
- principles.generic: Names no project; holds for every flow that has the block, any agent client (the box is per format, and the engine's tree check does not depend on the client) and both operating systems (no OS code).
- principles.root-cause: The cause is that `read_only` is declared but not enforced; the fix enforces it for every block that has it (`support-triage`, `support-diagnose` too) in the box and by state in the engine, and makes the head walk read it, instead of keeping the page as code.
- principles.simple: One ordinary step per approval; the enforcement is one argument on the box, one tree comparison and one skipped term in the walk; two blocks, a module, two commands and their tests are deleted.
- principles.prior-art: A read-only mount or a container with a read-only root and a scratch volume (Docker `--read-only` with a tmpfs), and CI jobs that run on a read-only checkout with artifacts uploaded elsewhere: the working tree is denied, the output folder is the artifact. Taken: the split (read-only tree, one writable output); left: a second container or process, since the client's own box already is that.
- principles.scales: A new flow takes the same step by naming the block; a new `read_only` block is fenced by declaring it; the inputs are data in the flow.
- principles.a-setting: No new setting: the fence follows the block's property, the folders follow the step's output folder, and the check follows the snapshot.
- principles.one-owner: `read_only` is owned by the block; the box, the check and the walk read it. The design file's folder owns REVIEW.md and the mockup (read from beside it, not copied into an input). Docs point at the block rather than restate the list of tools.
- principles.one-pattern: No Desk page or part changes; the agent's page keeps `factory page style` and the check that it draws.
- principles.decision-first: The page's own guidelines (#433) put the ask and the main considerations first; this brings them back unchanged.
- principles.no-magic-values: No number or time is chosen: the restore and the failure follow the tree's state; the expected step times come from the recorded runs; nothing sleeps or polls.
- principles.code-over-agent: What code can do stays code and is handed to the agent: the task and design file path (source `task`), the patch (source `diff`), the checks, the page's check (`after`). The agent's judgment is what to show and how: which facts decide the approval and how to draw them.

## Constraints & Verification

- Names: no new module. New function `outputs.restore`; new argument `read_only` (last, default `False`) on `agentsandbox._claude`, `build`, `write`; the same name as the block key everywhere. Imports as the neighbouring code.
- A read-only session's box must verify: the document's `allowWrite` is exactly its output folders; `denyWrite` and the `Edit` rules include the worktree; `_verify_claude` is fed a `Boundary` whose `writable` is those folders and `protected` has the worktree (a test builds it).
- Errors: a read-only step that changed the repo: restored, failed as `CONTRACT`, message names the paths, nothing committed (the tree equals its base, so `_close_outputs` has nothing to commit). A step outside a git repo (`before` is empty) is not checked: there is no tree to compare. A `checks` input that is missing fails the merge report step before the agent starts (`flow.unmet`), as the code page did. `factory page check` failing sends the step back, as for any report.
- Existing flows: a project's copy of feature delivery that names `factory:design-brief` or `factory:merge-brief` fails `factory sdlc check` with the block unknown; its `copied_from` drift mark says it is behind (docs). No alias, no re-export.
- Not to do: no new input form; no template for the page; no step beside the report; no list of the paths a session may touch other than its folders; no sleeping or timing in the tests; no change to the Desk, API or the `unchecked_heads` rule for any non-read-only agent step.
- `READ_ONLY_TOOLS` is the only list of what a read-only step may run; `Write` stays in it because the box limits where it lands.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | A read-only session's box | `tests/test_agentsandbox.py` | unit | `build(..., read_only=True)` writes only its folders, denies the worktree to Bash and Edit, drops git's folders; the format's `verify` accepts it for the read-only `Boundary` and each weakening of it is refused; a normal build is unchanged. |
| 2 | The read-only tools and the box reach the invocation | `tests/test_support.py` | unit | `agent_invocation(read_only=True)` has `READ_ONLY_TOOLS` including `factory page` and `cp` and no `Edit`/bare `Bash`, and its settings file is the read-only document. |
| 3 | `restore` | `tests/test_outputs.py` | unit | A temp repo: a modified, a deleted, an added and an untracked file are returned to the snapshot; HEAD and the index are as before; untouched files stay. |
| 4 | The engine fails a read-only step that changed the repo | `engine/tests/test_activities.py` | integration | The agent activity with a fake client that writes a file into the repo: the result is not ok, cause `CONTRACT`, the tree equals its start. A client that writes only into its output folder passes; a non-read-only step that writes passes. |
| 5 | The head walk | `tests/test_delivery_flow.py` | unit | A read-only step before the merge question after review and CI passes; any other agent step there is refused; every shipped flow still passes `test_every_head_the_merge_question_is_asked_about_passed_review_and_ci_as_it_is`; `sdlc.check` of a project flow with a read-only report step after CI has no error. |
| 6 | Both approvals run the report | `tests/test_report_steps.py` | unit | Every approval of a task flow has a `factory:report` step before it; the design one has `looks`, the merge one `checks`, `looks`, `evals`, `review` and `diff`; the block makes both files, is `read_only` and checks the page draws. |
| 7 | The removed blocks and commands are gone | `tests/test_report_steps.py` | unit | `factory:design-brief` and `factory:merge-brief` are not blocks; `sfactory.approvalpage` does not import; `factory step` has no such action. |
| 8 | The report skill with a real agent | `plugins/factory/evals/report-reads-its-inputs-is-done` | evals (paid, not in CI) | Skill from inputs: both files made, the page mentions the ask, the result is done. |

Existing fixtures to reuse: `repo_with` and `make_project` (`tests/test_delivery_flow.py`, `tests/test_flow.py`), `test_agentsandbox.IsolationTest`'s repo, the activity fixtures and the rules-violation test in `engine/tests/test_activities.py` (`test_a_step_that_changed_the_projects_rules_fails_by_whatever_route`), and the evals tier's existing cases as the template.

## Implementation Checklist

1. Modify `plugins/factory/sfactory/agentsandbox.py`: add `read_only` to `_claude`, `build`, `write` and the `Format.render` type, as in Code Examples.
2. Modify `plugins/factory/sfactory/outputs.py`: add `restore` after `snapshot`.
3. Modify `plugins/factory/sfactory/runner.py`: extend `READ_ONLY_TOOLS` and pass `read_only` to `agentsandbox.write` in `agent_invocation`.
4. Modify `engine/engine/activities/agent.py`: add the read-only tree check after the rules check.
5. Modify `plugins/factory/sfactory/sdlc.py`: `unchecked_heads` skips a `read_only` step as a writer; `head_problems` passes `read_only`.
6. Modify `plugins/factory/sdlc/blocks/report.toml`: `read_only = true` and the new `does`.
7. Modify `plugins/factory/sdlc/flows/feature-delivery.json`: both steps run `factory:report`; add the `diff` input to `report-merge`.
8. Delete `plugins/factory/sdlc/blocks/design-brief.toml` and `plugins/factory/sdlc/blocks/merge-brief.toml`.
9. Delete `plugins/factory/sfactory/approvalpage.py`.
10. Modify `plugins/factory/sfactory/cli.py`: remove the `merge-brief`/`design-brief` branch, their two parsers and `shown_inputs`.
11. Modify `plugins/factory/skills/report/SKILL.md`: the opening as in Code Examples.
12. Modify `docs/factory-sdlc.md`: rewrite "The report before an approval" (the report step at both approvals, read only, its inputs, `factory page check`, `unchecked_heads` passing a read-only step), the `read_only` key line, and the "no agent step may come between…" sentence; drop every mention of the code pages; list the removed blocks as a drift note for a project's copy.
13. Create the eval case files `plugins/factory/evals/report-reads-its-inputs-is-done/case.yaml`, `plugins/factory/evals/report-reads-its-inputs-is-done/prompt.md`, `plugins/factory/evals/report-reads-its-inputs-is-done/scaffold.sh` and `plugins/factory/evals/report-reads-its-inputs-is-done/graders/page-and-finding.md`.
14. Delete `tests/test_approval_pages.py`; modify `tests/test_flow.py` to remove the `shown_inputs` test.
15. Modify `tests/test_agentsandbox.py`, `tests/test_outputs.py`, `tests/test_support.py` and `engine/tests/test_activities.py` for tests 1 to 4.
16. Modify `tests/test_delivery_flow.py`: the walk tests (replace the `factory:report` sum-up in the project-flow refusal test with a block that is not `read_only`, add the read-only test; drop the code-page block names) and `tests/test_report_steps.py` for tests 5 to 7.
17. Run the tests named in Testing Approach (`python3 -m unittest tests.test_agentsandbox tests.test_outputs tests.test_support tests.test_delivery_flow tests.test_report_steps tests.test_flow`, and in `engine`: `python -m unittest tests.test_activities`, with `python -m mypy engine`) and fix what they report; then `skillcheck`, `sdlc check` and `os check`.

## Acceptance Criteria

- [ ] `plugins/factory/sdlc/flows/feature-delivery.json`: its `report` and `report-merge` steps run block `factory:report`, with the inputs in the table above (looks; checks, looks, evals, review, diff); the flows that extend it resolve with them (tests 6).
- [ ] `plugins/factory/sdlc/blocks/report.toml` is `read_only = true` and makes `brief.html` and `finding.txt` and runs `factory page check` after (test 6).
- [ ] `agentsandbox.build(read_only=True)`: the session can write only its output folders, the checkout and git's folders are denied, and the format's own verifier accepts the document (tests 1, 2).
- [ ] `engine/engine/activities/agent.py`: a read-only step whose session changed the repo fails as `CONTRACT`, with the tree restored and nothing committed; the paths are named in the message (test 4).
- [ ] `sdlc.unchecked_heads` passes a flow with a read-only step between the review and CI and the merge question, and still refuses one with any other agent step there (test 5).
- [ ] `plugins/factory/skills/report/SKILL.md` takes its facts from its inputs and keeps #433's guidelines; it names no code page (read; test 6 reads it).
- [ ] `plugins/factory/sdlc/blocks/design-brief.toml`, `merge-brief.toml`, `plugins/factory/sfactory/approvalpage.py`, their `factory step` commands, `cli.shown_inputs` and `tests/test_approval_pages.py` are gone, and no file under `plugins`, `docs`, `tests`, `engine` names them except a design's history (test 7; `grep` finds none).
- [ ] `docs/factory-sdlc.md`, "The report before an approval" and the `read_only` key, say what is true now, with no mention of code pages (read).
- [ ] The step's times after the change are compared with the table and recorded in the task's closing comment: the design report's median stays near 26 s and the merge report's near 30 s (query of `runs.v5.db` by step id; after the rollout, not by a test).
- [ ] The report skill's eval case `report-reads-its-inputs-is-done` passes with a real agent, and the checks in CLAUDE.md pass.

## Open Questions

- [ ] REVIEW.md and the mockup are read from beside the design file, not given as inputs of their own. Recommended: keep it so, because the task already names the design file and a new input form would copy where a design lives; if the principal wants them as named inputs, add a source `design` that makes one file listing them.
- [ ] Should a step outside a git repo (no snapshot) be unchecked? Recommended: yes, as now for every step: the engine's flows always run in a repo; the box still holds.
- [ ] The comparison of times can only be taken after the change runs. Recommended: record it in the task's closing comment after ten approvals have run, rather than make a test of it (a test of a time is a magic value).
