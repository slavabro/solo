# #900: The full tests start only where a flow starts them: the factory owns the test workflows' triggers, and a pull request or a push to main starts none

**Design:** approved

## Description

Task 891 sent every start of the full tests the factory makes through the CI port, and the delivery flows stopped
waiting for tests before the merge question. Each project's test workflows still start the tests on every push to a
pull request and again on every push to the default branch: 138 of the 154 runs measured on 26 to 29 Dec, about 8,000
job-minutes, and none of them proves what lands. This task makes `factory ci init` own two things in each workflow of
the full tests: the `push` branch list (the lane's branches only) and whether `pull_request` is there (the new
`[ci] pull_requests`, default false). `factory ci check` holds both, a `[ci]` change rewrites them (one that changes
no value, too: it rewrites only the triggers), and a rewrite is refused while a run of the project still waits on a
branch's CI. Since no run then has the default branch as its branch, `ci.failed` and `ci.passed` become CI's verdict
on the default branch's newest commit, read by commit wherever the factory ran it, so support's `ci` cases and the
flows that listen for them go on as before.

It builds 891's [design-part-2.md](../891-the-full-tests-run-in-one-place-at-landing-as-a-step-a-flow/design-part-2.md),
checked against the code as 891 landed it, with three corrections: task 695 and its in-flight test are out (the task's
comment), the `[ci] pull_requests` control sits in CI's own settings form, where every `[ci]` control is, and shows as a
row in the Tests form's code group, and the "drops a start" port method is gone, because the ask refuses every trigger
change while a branch wait is open.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/ci/settings.py` | Modify | The new `[ci] pull_requests` key (true or false, default false): it is declared, held on the settings and checked when read |
| 2 | `plugins/factory/sfactory/ci/write.py` | Modify | CI's settings form reads and writes `pull_requests` under the name "Full tests on pull requests". False is never written to the file |
| 3 | `plugins/factory/sfactory/ci/providers.py` | Modify | The CI port gains `trigger_files` (the test workflows as the factory writes their triggers), `trigger_problems` (each one that starts the tests elsewhere) and `TriggerError` |
| 4 | `plugins/factory/sfactory/ci/github.py` | Modify | `on_block()`, the one reader of a workflow's `on:`, which `push_branches`, `on_events` and `triggers` all read. `triggers()` rewrites a GitHub workflow's `on:`: a push to `lane/**` only, and `pull_request` as the setting says (with the factory's concurrency when it adds one). Every other event, filter, comment and anchor stays. GitHub Actions implements both port methods over the full tests' workflows only, and names a `workflow_run` that would never start again |
| 5 | `plugins/factory/sfactory/ci/control.py` | Modify | `branch_waits(project)`: the open runs that wait on CI on a branch the new triggers never start. A `[ci]` change, and its preview, rewrite the test workflows' triggers beside the router, and are refused while such a run exists |
| 6 | `plugins/factory/sfactory/ci/cli.py` | Modify | `factory ci init` writes the test workflows' triggers, or names the waiting runs and writes none. `factory ci check` fails on a workflow that still starts the tests elsewhere |
| 7 | `plugins/factory/sfactory/ci/fulltests.py` | Modify | The full tests' sentence on every face says what starts them, and names a workflow that still starts them elsewhere. The new setting joins the Tests settings |
| 8 | `engine/engine/desk/ci_pages.py` | Modify | CI's settings form on the Desk gains a "When the full tests start" group with the one `pull_requests` select. The confirm page's note and `SETTINGS_INFO` say the PR rewrites the test workflows it lists |
| 9 | `.github/workflows/ci.yml` | Modify | This repository's test workflow, rewritten by `factory ci init`: a push to `lane/**` only and no `pull_request`. Its concurrency and jobs stay |
| 10 | `docs/factory-ci.md` | Modify | "The full tests": what starts them, the two triggers the factory owns, `[ci] pull_requests` and when to turn it on, and the refusal while runs wait |
| 11 | `docs/factory-toml.md` | Modify | `[ci] pull_requests` in the `[ci]` example and in the table of keys by home |
| 12 | `tests/ci_contract.py` | Modify | `TriggerContract`: the trigger rules every CI system's port keeps. Only the full tests' workflows are rewritten, they stay the full tests, and a second rewrite changes nothing |
| 13 | `tests/test_ci_triggers.py` | Create | The rewrite in every form, the refusals, the problems `check` names, `branch_waits`, `init`, the `[ci]` change, GitHub's contract, and a replay of the measured runs |
| 14 | `tests/fixtures/ci/runs-2026-12-26.json` | Create | The runs of the full tests from 26 Dec 12:00 to 29 Dec 14:00 UTC, each as its event, branch and workflow, read once from GitHub for the replay |
| 15 | `tests/test_ci.py` | Modify | The stand-in CI system implements the two port methods and passes the contract. Tests that `[ci] pull_requests` is read, refused when not true or false, and written by the form, and that `factory ci status` shows it |
| 16 | `tests/test_ci_fulltests.py` | Modify | The sentence says what starts the tests and names a workflow that still starts them elsewhere. The settings test gains the `ci.pull_requests` row |
| 17 | `engine/tests/test_ci_desk.py` | Modify | Tests the `pull_requests` select in CI's settings form, its row in the Tests form's code group, and the confirm page's rewritten workflows |
| 18 | `plugins/factory/sfactory/events.py` | Modify | `ci.failed` and `ci.passed` are read from the runs on the default branch's newest commit (`--commit`), not from runs whose branch is the default branch, and keep the default branch as their `branch` |
| 19 | `docs/factory-sdlc.md` | Modify | "Events from GitHub": `ci.failed` and `ci.passed` are CI's verdict on the default branch's newest commit, wherever the factory ran it |
| 20 | `tests/test_flow.py` | Modify | `EventTests`: the default branch's CI events come from the runs on its newest commit, on a lane branch too |

## Scope

```toml
blocked_by = ["891"]
```

## Technical Design

### The class of the problem

The extra runs come from triggers nobody owned. 891 gave the full tests one starter, the CI port's `start` (a push to
`lane/<name>`), and one reader of which workflows they are, `Provider.full_tests` (on GitHub, the workflows a lane
push starts). The triggers that start the same workflows from somewhere else (a pull request's push, a push to the
default branch) are still whatever each project wrote. This task makes the factory own them the way it owns the
router workflow. One writer renders them: `factory ci init`, and the `[ci]` change behind `ci-settings`. One check
holds them: `factory ci check`. A new project, or a project that edits its triggers by hand, is held by construction.

```
                    .factory.toml [ci] pull_requests (default false)
                                     │
          ┌──────────────────────────┼─────────────────────────────┐
          ▼                          ▼                             ▼
  factory ci init           [ci] change and its preview     factory ci check / every face
  router + suite files      (ci-settings): .factory.toml    Provider.trigger_problems
  Provider.trigger_files    + router + trigger_files        FullTests.problems → sentence
          │                          │
          └──── control.branch_waits(project) non-empty? ── yes ─► refused, naming each run and how to end it
                                     │ no
                                     ▼
       each workflow Provider.full_tests names: push → [lane/**] only; pull_request only when on (and the
       factory's concurrency when it adds one); every other event, filter, comment and anchor as the project
       wrote it; no other workflow written (a workflow_run on them that would never start again is named)
```

### The triggers the factory owns

`factory ci init` owns exactly two things in each workflow of the full tests:

- **the `push` event's branch list:** `['lane/**']`, the branches `Provider.start` pushes to (`events.LANE_HEADS`).
  Never the default branch: it moves by fast-forward to a commit the lane already tested, whose checks GitHub keeps
  on the commit (`merge/github.py` `base_ci` reads them by commit, not by branch). A `branches-ignore` under `push`
  goes too, because GitHub takes one or the other.
- **whether `pull_request` is there:** only when `[ci] pull_requests` is true. When it is turned on and the workflow
  has no `pull_request`, one is added with the default branch as its branch filter, and, when the workflow has no
  top-level `concurrency`, the factory's `CONCURRENCY` with it, which `concurrency_problems` already asks of every
  workflow a pull request starts. A workflow with a `concurrency` of its own is refused (`TriggerError`, naming the
  block to put in its place), because the factory never overwrites what the project wrote. An existing `pull_request`
  is kept exactly as written.

Everything else under `on:` stays as the project wrote it: `paths`, `paths-ignore` (which `[merge] docs_only` mirrors),
`tags`, `schedule`, `workflow_dispatch`, `workflow_call`, `merge_group`, comments and YAML anchors. A workflow that is
not one of the full tests (a CodeQL scan, a labeler, a docs check on pull requests, a retry on `workflow_run`) is never
written, even when it calls the router. It is read for one thing: a `workflow_run` that lists a workflow of the full
tests with a `branches` filter that no lane branch matches (a deploy on `workflow_run: {workflows: [CI], branches:
[main]}`) would never start again, and `trigger_problems` names it with what to change. The rewrite always keeps the
lane push that marks a workflow as the full tests, so the unit `full_tests` reads is the same after it, and it
compares what starts the tests, not the text: a workflow that already starts them only on the lane's branches,
however it spells the list, is left byte-identical and named by no problem.

**What stops when the default branch's push goes, and what replaces it.** Every reader of a CI run whose branch is the
default branch loses its runs, and each is accounted for:

- `events.read` turned runs listed with `--branch <default>` into `ci.failed` and `ci.passed` (`events.CI_MAIN`), which
  support's `ci` kind raises and clears on (keyed `<workflow>:<branch>`), and which any project flow may listen for.
  They become CI's verdict on the default branch's newest commit: the runs on that commit (`gh run list --commit
  <tip>`, the tip read through the forge port's `pushed`, as `PR_STATES` reads a base), whatever branch the factory
  ran them on (the lane's candidate on `lane/<n>`, the lane's own start on `lane/<default branch>` after a merge by
  hand, or a push to the default branch in a project not yet rewritten), told with the default branch as their
  `branch`. So a red default branch still raises a `ci` case keyed `<workflow>:<default>` (support's `signal_of` drops
  only lane branches, and the event's branch is the default one), a landing that turns it green clears it, and a flow
  on `ci.failed` still starts. A commit the tip passed between two reads is not told: the verdict is on the newest
  commit, as the lane reads it.
- open runs waiting for CI on a pull request's branch (a test step recorded before 891): `branch_waits` refuses the
  rewrite while one is open, naming it and the action that ends it (below).
- an open support `ci` case keyed on a pull request's branch (`<workflow>:factory/…`): no run on that branch clears it
  once `pull_request` is gone. See Open Questions.

| Decision | Choice | Rationale |
|---|---|---|
| Which workflows | Those `Provider.full_tests` names | 891's one owner of the unit. A workflow that is not the full tests belongs to the project |
| What is owned | The push branch list and whether `pull_request` is there | The least that ends the extra starts. Everything else stays the project's |
| `[ci] pull_requests` | Default false, in code. True keeps or adds `pull_request` | A project that takes pull requests from outside its flows (contributors, a bot) still sees tests before a person looks. Why a setting and not the head branch (rule 10): GitHub's `pull_request` `branches` filter matches the base branch, never the head, so no trigger can leave out the flows' own pull requests (`events.FACTORY_HEADS`); a skip inside the router still starts a workflow run, takes a runner for the router job and shows a skipped check on every push of every flow's pull request, which is the start this task removes; and whether code from outside (a fork, a bot) runs on the project's runners is a person's policy that no state holds. The ask names the setting |
| Where the rule lives | The CI port: `trigger_files`, `trigger_problems` (GitHub: `triggers`) | Only a provider reads a CI system's files (engineering rules §3). A second CI system plugs in and passes `TriggerContract` |
| The port reads the setting | From `self.settings` (the provider is built for one project's `[ci]`), as `router_files` does | One source for the setting. The `[ci]` change builds its provider from the new settings, so it renders what will be |
| When the rewrite happens | `factory ci init`, and every `[ci]` change (the `ci` settings kind), one that changes no value included: it opens a PR that rewrites only the triggers | One writer of generated CI files, as for the router today. The Desk, the API and the CLI change the setting through `ci-settings`, so every face can apply the fix the check names (rule 12), not only a person in a checkout |
| A run that waits on a branch's CI | Every trigger rewrite is refused while one is open, naming each run and the `flow-stop` action that ends it; the preview refuses the same way, before any run starts | The ask: "refused while any run of the project still waits on a branch's CI". The wait is read from the runs' own records at the moment it matters. Such a wait has no bound of its own, so the refusal names a person's act that ends it |
| Which waits count | An open run waiting on `ci.branch_passed`/`ci.branch_failed` matched on a `branch` that is not a lane branch | Only those are stranded: a lane branch keeps its starts, and `ci.passed`/`ci.failed` are still told (by the default branch's newest commit) |
| `ci.failed` and `ci.passed` | CI's verdict on the default branch's newest commit, from the runs on that commit, with the default branch as their `branch` | No run has the default branch as its branch any more. Read by commit, as `base_ci` reads it, the events keep their meaning for support's `ci` kind and every flow that listens, in a project rewritten or not |
| A workflow that waits on the full tests' runs (`workflow_run`) | Never written; named by `trigger_problems` when its `branches` filter matches no lane branch | It would never start again, and only the project knows what it should listen for instead |
| What the check compares | What starts the tests (`push_branches`, `branches-ignore`, whether `pull_request` is there), not the bytes | A workflow that already starts them only on the lane, written its own way, is not "started elsewhere" |
| One reader of `on:` | `on_block` in `github.py`, read by `push_branches`, `on_events` and `triggers` | Which workflows are the full tests and what the rewrite changes come from the same reading, by construction (principles.one-owner) |
| A line the rewrite drops defines an anchor a kept line uses | `TriggerError`, saying to define it elsewhere first | Rewriting it would change what the project wrote somewhere else |
| A workflow whose `on:` or `push:` is written on one line | Never reached: `full_tests` only names workflows whose push lists its branches in the long form. `triggers` refuses one with `TriggerError` | `push_branches` returns `[]` for `on: push` and for `push: {branches: …}`, so neither counts as the full tests. No short-form rewriting code is needed |
| The "drops a start" port method of 891's part 2 | Left out | The ask refuses every trigger change while a branch wait is open, so no second method has to say which changes matter (principles.simple) |
| The Desk control | In CI's settings form (`settings_section`, posting to `/act/ci-settings`). The Tests form shows the value in its code group, with the link "Change them in CI's settings below" | Every `[ci]` control lives in that form today, and the Tests form lists `[ci]` keys as facts (`tests_settings`). One pattern (principles.one-pattern) |
| Groups of the full tests (task 899) | `trigger_files` covers every workflow `full_tests` names, as `start` runs all of them | 891's approval: one unit today. No refusal, check or type forbids a later argument that names groups |

### What a branch wait is, and how code reads it

A test step recorded before 891 waits on `{"branch": <the pull request's branch>}` for `ci.branch_passed` or
`ci.branch_failed`. Only a CI run on that branch wakes it, and the pull request's own trigger starts that run. Since
891 every test step and the lane wait on `{"commit": …}`, which the CI port's start satisfies. Taking `pull_request`
away while such a branch wait is open would leave its run waiting for a run nobody starts. The check reads the run
log (`runlog.find(open_only=True)`, `runlog.waiting`), which is the record every page reads. It counts a wait on
`events.CI_BRANCH` matched on a branch that is not a lane branch (`events.LANE_HEADS`): a lane branch keeps its
starts, and a wait on `events.CI_MAIN` is still woken, because those events are now read by the default branch's
newest commit and carry the default branch as their `branch`.

Such a wait has no bound of its own: it ends only when CI runs on its branch again, which may never happen. So every
refusal that names the runs also names the act that ends each one: the `flow-stop` action (Stop on the run's page, in
the API and the CLI), after which the rewrite goes through.

```python
# plugins/factory/sfactory/ci/control.py  (new, after _attempts_of. The imports gain: `runlog` joins
# `from .. import atonce, display, identity, locks, stores`, and `from ..events import CI_BRANCH, LANE_HEADS`
# follows `from .. import engine as install`)
# What every refusal over branch waits says after the runs: the person's act that ends the block
END_WAITS = "Stop each from its run's page (Stop), or let CI run on its branch, then try again."
# built as a line each, then this; the CLI's parenthesis keeps the lower-case form (a departure: review finding)


def branch_waits(name: str) -> list[str]:
    """The open runs of the project that wait for a CI run's end on a branch the factory's triggers never start (a
    test step recorded before the full tests started through the CI port matched its pull request's branch): a
    rewrite of the test workflows' triggers could leave each waiting for a run nobody starts. Each as "<run> (<what
    it acts on>): <what it waits for>", or "<run>: <what it waits for>" when it acts on nothing, from the run log this
    machine keeps (the engine's, where flows run)."""
    out = []
    for run in runlog.find(name, open_only=True):
        wait = runlog.waiting(run)
        branch = str(wait.match.get("branch", "")) if wait is not None else ""
        if branch and not branch.startswith(LANE_HEADS) and set(wait.events) & set(CI_BRANCH):
            out.append(f"{run.id}" + (f" ({run.about})" if run.about else "") + f": {wait.words}")
    return out


def _triggers(provider: Provider, files: dict[str, str], default_branch: str, project: str) -> dict[str, str]:
    """The test workflows a `[ci]` change rewrites (`Provider.trigger_files`), for the change and its preview alike.
    CiSettingsError when one cannot be rewritten, or when it rewrites any while `branch_waits` names a run."""
    try:
        rewritten = provider.trigger_files(files, default_branch)
    except TriggerError as e:
        raise CiSettingsError(f"the test workflows' triggers cannot be written: {e}") from None
    if rewritten and (waiting := branch_waits(project)):
        raise CiSettingsError("the test workflows' triggers cannot change yet: these runs wait for CI on a branch, "
                              f"which the new triggers would never start: {'; '.join(waiting)}. {END_WAITS}")
    return rewritten
```

### The port

```python
# plugins/factory/sfactory/ci/providers.py  (after ForgetRefused)
class TriggerError(ProviderError):
    """A workflow of the full tests whose triggers the factory cannot rewrite without changing what the project wrote
    elsewhere: the message names the file and what to move first."""
```

```python
# plugins/factory/sfactory/ci/providers.py  (inside class Provider, in "the full tests" after `attempts_calls`)
    @abstractmethod
    def trigger_files(self, files: dict[str, str], default_branch: str) -> dict[str, str]:
        """The full tests' workflows among the CI files `files` (`ci_files`) whose triggers differ from the factory's,
        each rewritten: they start the full tests only where `start` does, and on every push to a pull request when
        the settings' `pull_requests` is on. Only what the factory owns changes, and only in the workflows
        `full_tests` names, which it still names afterwards; one that already starts them only there, however it
        spells it, is not returned, so applied to its own output it returns {}. TriggerError, naming the file, when one
        cannot be rewritten without changing what the project wrote elsewhere."""

    @abstractmethod
    def trigger_problems(self, files: dict[str, str], default_branch: str) -> list[str]:
        """Each way `files` start the full tests other than the factory's, in words that name the file, what differs
        and how to fix it: a workflow of them that also starts them elsewhere, one that does not start them on pull
        requests when the settings' `pull_requests` asks it, one the factory cannot rewrite, and a workflow that waits
        on their runs where they no longer run. Exactly the full tests' workflows `trigger_files` returns are named
        among them; none of those once its output is written."""
```

### GitHub Actions

One reader of `on:` replaces the two that `push_branches` and `on_events` each carry today (each strips comments and
finds the block its own way, and `push_branches` takes the first `push:` at any depth). Both keep their signatures and
docstrings and read it; `triggers` reads the same spans, so the workflow `full_tests` names is the one `triggers`
rewrites, by construction. The one change of behaviour: a `push:` nested under another key is no longer read as the
workflow's push.

```python
# plugins/factory/sfactory/ci/github.py  (module level, before push_branches. `TriggerError` joins the
# `from .providers import` line, and `dataclass` is imported)
def _code(line: str) -> str:
    """The line less its comment: what GitHub reads of it."""
    return re.sub(r"(^|\s)#.*$", "", line).rstrip()


def _depth(line: str) -> int:
    return len(line) - len(line.lstrip())


def _span(lines: list[str], start: int) -> int:
    """The index after the block `lines[start]` opens: the lines after it that are blank, a comment or deeper, less
    the blank and comment lines at its end (they belong to what follows)."""
    end = start + 1
    while end < len(lines) and (not _code(lines[end]) or _depth(lines[end]) > _depth(lines[start])):
        end += 1
    while end > start + 1 and not _code(lines[end - 1]):
        end -= 1
    return end


@dataclass(frozen=True)
class OnBlock:
    """A workflow's `on:` as GitHub reads it, by index into `text.split("\\n")`: the one reader of it."""
    line: int  # the `on:` line
    end: int  # the index after its block
    short: str  # what follows `on:` on its line (`push`, `[push, pull_request]`); "" in the long form
    events: dict[str, tuple[int, int]]  # the long form: each key at event depth -> (its line, the index after its block)


def on_block(text: str) -> OnBlock | None:
    """The workflow's `on:`, or None when it has none."""
    lines = text.split("\n")
    on = next((i for i, x in enumerate(lines) if re.match(r"^(on|\"on\"|'on'):", x)), None)
    if on is None:
        return None
    end = _span(lines, on)
    keyed = [i for i in range(on + 1, end) if _code(lines[i])]
    depth = min((_depth(lines[i]) for i in keyed), default=0)
    return OnBlock(on, end, _code(lines[on]).split(":", 1)[1].strip(),
                   {lines[i].strip().split(":", 1)[0]: (i, _span(lines, i)) for i in keyed if _depth(lines[i]) == depth})


def _keys(lines: list[str], start: int, end: int) -> dict[str, int]:
    """The keys one level inside the block `lines[start]` opens (to `end`), each with its line's index."""
    inner = [i for i in range(start + 1, end) if _code(lines[i])]
    depth = min((_depth(lines[i]) for i in inner), default=0)
    return {lines[i].strip().split(":", 1)[0]: i for i in inner if _depth(lines[i]) == depth}


def _listed(lines: list[str], at: int) -> list[str]:
    """The values the key on `lines[at]` lists, in the flow (`[a, 'b']`) or block (`- a`) form."""
    flow = _code(lines[at]).split(":", 1)[1].strip()
    if flow:
        return [v.strip().strip("'\"") for v in flow.strip("[]").split(",") if v.strip()]
    return [_code(x).strip()[1:].strip().strip("'\"") for x in lines[at + 1:_span(lines, at)]
            if _code(x).strip().startswith("-")]


def push_branches(text: str) -> list[str] | None:  # docstring as today
    block = on_block(text)
    if block is None:
        return None
    if block.short:  # on: push  |  on: [push, pull_request]
        return [] if "push" in re.findall(r"[\w-]+", block.short) else None
    if "push" not in block.events:
        return None
    lines = text.split("\n")
    keys = _keys(lines, *block.events["push"])
    return _listed(lines, keys["branches"]) if "branches" in keys else []


def on_events(text: str) -> set[str]:  # docstring as today
    block = on_block(text)
    return set() if block is None else set(re.findall(r"[\w-]+", block.short)) if block.short else set(block.events)
```

```python
# plugins/factory/sfactory/ci/github.py  (module level, after on_events)
# The trailing comment on the one line the factory writes in a workflow of the full tests: what owns it
OWNED = "  # the factory's starts only (factory ci init): the full tests run where a flow starts them"


def triggers(text: str, pull_requests: bool, default_branch: str) -> str:
    """`text`, a workflow of the full tests (`GitHubActions.full_tests`), with its `on:` as the factory owns it: a push
    only to the lane's branches, and `pull_request` only when `pull_requests` (added with `default_branch` as its
    filter, and the factory's CONCURRENCY when the workflow has no concurrency, when missing; kept as written when
    there). `text` itself when it already starts the tests only there, however it spells it, so applied to its own
    output it changes nothing. Every other event, filter, comment and anchor stays as written. TriggerError when the
    workflow's push does not list its branches in the long form (it is not a workflow of the full tests), when a line
    it drops defines an anchor that a kept line uses, or when it adds `pull_request` to a workflow with a concurrency
    of its own."""
    from ..events import LANE_HEADS

    lane, lines, block = f"{LANE_HEADS}**", text.split("\n"), on_block(text)
    if block is None or block.short or "push" not in block.events or not push_branches(text):
        raise TriggerError("its push does not list its branches under `on:` in the long form, as a workflow of the "
                           "full tests does")
    push, stop = block.events["push"]
    keys, has_pr = _keys(lines, push, stop), "pull_request" in block.events
    if push_branches(text) == [lane] and "branches-ignore" not in keys and has_pr == pull_requests:
        return text  # already the factory's starts
    step = " " * _depth(lines[keys["branches"]])
    edits: list[tuple[int, int, list[str]]] = []  # (from, to, the lines in their place), applied from the bottom up
    if pull_requests and not has_pr:
        add = [f"{' ' * _depth(lines[push])}pull_request:", f"{step}branches: [{default_branch}]"]
        if CONCURRENCY not in text:
            if any(re.match(r"concurrency:", x) for x in lines):
                raise TriggerError("it would start on pull requests with a concurrency of its own: put the factory's "
                                   f"in its place first:\n{CONCURRENCY}")
            add += ["", *CONCURRENCY.rstrip("\n").split("\n")]
        edits.append((block.end, block.end, add))
    if has_pr and not pull_requests:
        edits.append((*block.events["pull_request"], []))
    for key in ("branches", "branches-ignore"):
        if key in keys:
            edits.append((keys[key], _span(lines, keys[key]),
                          [f"{step}branches: ['{lane}']{OWNED}"] if key == "branches" else []))
    out, dropped = list(lines), []
    for start, end, put in sorted(edits, reverse=True):
        dropped += out[start:end]
        out[start:end] = put
    kept = "\n".join(out)
    for anchor in re.findall(r"&([\w-]+)", "\n".join(dropped)):
        if re.search(r"\*" + re.escape(anchor) + r"\b", kept):
            raise TriggerError(f"a line the factory drops defines the anchor `&{anchor}`, which a kept line uses: "
                               "define it on a line the factory keeps first")
    return kept
```

```python
# plugins/factory/sfactory/ci/github.py  (inside class GitHubActions, in "the full tests" after `attempts_calls`)
    def trigger_files(self, files: dict[str, str], default_branch: str) -> dict[str, str]:
        out = {}
        for _, path in self.full_tests(files):
            try:
                text = triggers(files[path], self.settings.pull_requests, default_branch)
            except TriggerError as e:
                raise TriggerError(f"{path}: {e}") from None
            if text != files[path]:
                out[path] = text
        return out

    def trigger_problems(self, files: dict[str, str], default_branch: str) -> list[str]:
        from ..events import LANE_HEADS
        from ..merge.decide import glob_regex

        on, fix = self.settings.pull_requests, ": `factory ci init`, or saving CI's settings, rewrites its triggers"
        problems, names = [], set()
        for name, path in self.full_tests(files):
            names.add(name)
            have = files[path]
            try:
                if triggers(have, on, default_branch) == have:
                    continue
            except TriggerError as e:
                problems.append(f"{path}: the factory cannot write its triggers: {e}")
                continue
            extra = [b for b in push_branches(have) or [] if b != f"{LANE_HEADS}**"]
            starts = ([f"on a push to {' and '.join(extra)}"] if extra else []) + (
                ["on every push to a pull request"] if "pull_request" in on_events(have) and not on else [])
            said = len(problems)
            if starts:
                problems.append(f"{path} also starts the full tests {' and '.join(starts)}{fix}")
            if on and "pull_request" not in on_events(have):
                problems.append(f"{path} does not start the full tests on pull requests, which [ci] pull_requests "
                                f"asks{fix}")
            if len(problems) == said:  # only a branches-ignore beside the branches, which GitHub does not take
                problems.append(f"{path} lists branches-ignore beside branches under push, which GitHub refuses{fix}")
        for path, text in sorted(files.items()):  # a workflow that waits on their runs where they no longer run
            block, lines = on_block(text), text.split("\n")
            if block is None or "workflow_run" not in block.events:
                continue
            keys = _keys(lines, *block.events["workflow_run"])
            listens = set(_listed(lines, keys["workflows"])) if "workflows" in keys else set()
            branches = _listed(lines, keys["branches"]) if "branches" in keys else []
            if listens & names and branches and not any(glob_regex(b).fullmatch(f"{LANE_HEADS}1") for b in branches):
                problems.append(f"{path} waits for {', '.join(sorted(listens & names))}'s runs on "
                                f"{' and '.join(branches)}, where the full tests no longer run, so it will never start: "
                                f"have it listen for the lane's branches ({LANE_HEADS}**), or start it another way")
        return problems
```

Applied to this repository's `ci.yml`, `triggers` turns

```yaml
on:
  pull_request:
  push:
    branches: [main, 'lane/**']  # lane/<n>: the lane tests a change on main before it lands (sfactory/merge/lane.py)
```

into

```yaml
on:
  push:
    branches: ['lane/**']  # the factory's starts only (factory ci init): the full tests run where a flow starts them
```

and leaves its `concurrency`, `permissions` and jobs as they are. A workflow with `paths-ignore: &docs-only [...]`
under `push` and `paths-ignore: *docs-only` under `pull_request` keeps the anchor and loses the `pull_request`. The
reverse (the anchor under `pull_request`, the alias under `push`) is refused.

### The setting

```python
# plugins/factory/sfactory/ci/settings.py  (KEYS)
KEYS = {"provider", "order", "gate", "fail_over_minutes", "stall_minutes", "refused_retry_minutes", "listed_hours", "targets", "stages", "checks", "plumbing",
        "suites", "pull_requests"}
```

```python
# plugins/factory/sfactory/ci/settings.py  (inside class CiSettings, after `listed_hours`)
    # start the full tests on every push to a pull request too: a person's choice, on only for a project that takes
    # pull requests from outside its flows (contributors, a bot), so tests show before anyone looks; off, they start
    # at landing and where a flow places them (the CI port's starts)
    pull_requests: bool = False
```

```python
# plugins/factory/sfactory/ci/settings.py  (parse: from `gate = raw.get("gate", "")` to its return)
    gate = raw.get("gate", "")
    if not isinstance(gate, str):
        raise CiSettingsError(f"{path}: ci.gate must be a job's name")
    pull_requests = raw.get("pull_requests", CiSettings.pull_requests)
    if not isinstance(pull_requests, bool):
        raise CiSettingsError(f"{path}: ci.pull_requests must be true or false")
    minutes = {}
    for key, low, high in (("fail_over_minutes", 1, 24 * 60), ("stall_minutes", 1, 24 * 60)):
        value = raw.get(key, getattr(CiSettings, key))
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise CiSettingsError(f"{path}: ci.{key} must be a whole number of minutes from {low} to {high}")
        minutes[key] = value
    for key, unit in (("refused_retry_minutes", "minutes"), ("listed_hours", "hours")):
        value = raw.get(key, getattr(CiSettings, key))
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise CiSettingsError(f"{path}: ci.{key} must be a whole number of {unit}, at least 1")
        minutes[key] = value
    return CiSettings(provider=provider, order=order, gate=gate.strip(), targets=targets, declared=True,
                      stages=_stages(raw.get("stages", []), path), checks=_checks(raw.get("checks", {}), path),
                      plumbing=_globs(raw.get("plumbing", []), f"{path}: ci.plumbing"),
                      suites=_suites(raw.get("suites", {}), path), pull_requests=pull_requests, **minutes)
```

`write.py` changes in six places. The false value, the default, is never written, so turning the setting off takes
the line out of the file, and `changes` (the confirm page's rows and the PR's body) shows a key that has choices by
its choice words, so the person reads "Off: … → On: …", the words of the form, not "false → true":

```python
# plugins/factory/sfactory/ci/write.py  (changes: the WORDS loop)
    from .fulltests import choice  # here, not at the top: fulltests imports this module
    for key, word in WORDS.items():
        if a[key] != b[key]:
            out.append((word, choice(f"ci.{key}", a[key]) or "—", choice(f"ci.{key}", b[key]) or "—"))
```

`fulltests.choice(key, value)` is the words of `value` among the choices of the Tests setting `key`, or `value` itself
when that setting has none: one reader of `Setting.choices`, beside `PULL_REQUESTS`.

```python
# plugins/factory/sfactory/ci/write.py  (FORM_KEYS)
FORM_KEYS = ("provider", "order", "gate", *NUMBERS, "plumbing", "pull_requests", "targets", "stages", "checks")
```

```python
# plugins/factory/sfactory/ci/write.py  (to_raw: after `if s.plumbing:`)
    if s.plumbing:
        raw["plumbing"] = list(s.plumbing)
    if s.pull_requests:
        raw["pull_requests"] = True
```

```python
# plugins/factory/sfactory/ci/write.py  (from_fields: after the `plumbing` field, and the clean-up loop at its end)
    if "plumbing" in fields:
        raw["plumbing"] = _split(fields["plumbing"])
    if "pull_requests" in fields:
        value = fields["pull_requests"].strip()
        if value not in ("true", "false"):
            raise CiSettingsError("pull_requests: true or false")
        raw["pull_requests"] = value == "true"
```

```python
# plugins/factory/sfactory/ci/write.py  (the end of from_fields)
    for key in ("gate", "plumbing", "pull_requests", "stages", "checks"):
        if key in raw and not raw[key]:
            del raw[key]
    return raw
```

```python
# plugins/factory/sfactory/ci/write.py  (to_fields)
def to_fields(s: CiSettings) -> dict[str, str]:
    """The settings as the form shows them (the inverse of from_fields)."""
    out = {"provider": s.provider, "order": ", ".join(s.order), "gate": s.gate,
           **{k: str(getattr(s, k)) for k in NUMBERS}, "plumbing": ", ".join(s.plumbing),
           "pull_requests": "true" if s.pull_requests else "false",
           "stages": "\n".join(f"{n}: {', '.join(js)}" for n, js in s.stages),
           "checks": "\n".join(f"{g} = {w}" for g, w in s.checks)}
    for name, t in s.targets.items():
        if t.kind is Kind.POOL:
            out[f"target.{name}.label"] = t.label
        else:
            out[f"target.{name}.light"] = ", ".join(t.light)
            out[f"target.{name}.heavy"] = ", ".join(t.heavy)
    return out


# the name each `[ci]` key has on the form and in `changes`: the one set of words, which the Tests form reads too
WORDS = {"provider": "Provider", "order": "Order", "gate": "Gate", "fail_over_minutes": "Fail over after (minutes)",
         "stall_minutes": "Stuck after (minutes)", "refused_retry_minutes": "Try a refused target again after (minutes)",
         "listed_hours": "Finished runs listed (hours)", "plumbing": "Plumbing",
         "pull_requests": "Full tests on pull requests"}
```

```python
# plugins/factory/sfactory/ci/write.py  (render: the key loop of the [ci] table)
    lines = head("ci", "[ci]")
    for k in ("provider", "order", "gate", "plumbing", "pull_requests", *NUMBERS):
        if k not in raw or (k in DEFAULTS and raw[k] == DEFAULTS[k] and ("ci", k) not in old):
            continue
        lines += above.get(f"ci.{k}", []) + [line("ci", k, raw[k])]
```

`engine/engine/api.py` needs no change: `CI_FORM` comes from `FORM_KEYS` and `TESTS_FORM` from `fulltests.SETTINGS`,
and `settingskinds.ELSEWHERE` from `FORM_KEYS`. `config.declared()` reads `KEYS`, so `engine/tests/test_every_face.py`
holds the new key to its read (`tests`, `ci`) and its action (`ci-settings`). `confighome` gives every `ci.*` key the
code as its home already.

### Where the rewrite happens

```python
# plugins/factory/sfactory/ci/cli.py  (main's `init` branch. `TriggerError` is a ProviderError, which main's
# `except` already prints as "factory ci: <file>: <why>" and exits 1: by then the router and suite files are written,
# as they do not depend on the triggers, and no workflow of the full tests is)
        if args.cmd == "init":
            for path, text in {**provider.router_files(), **provider.suite_files()}.items():
                target = cfg.root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                changed = not target.is_file() or target.read_text() != text
                target.write_text(text)
                print(f"{'wrote' if changed else 'unchanged'} {path}")
            rewritten = provider.trigger_files(provider.ci_files(None), cfg.default_branch)
            if rewritten and (waiting := control.branch_waits(cfg.project)):
                print("the test workflows' triggers are not written: these runs wait for CI on a branch, which the "
                      f"new triggers would never start ({control.END_WAITS}):")
                print("\n".join(f"    {w}" for w in waiting))
                return 1
            for path, text in rewritten.items():
                (cfg.root / path).write_text(text)
                print(f"wrote the triggers of {path}: the full tests start only where the factory starts them"
                      + (", and on every push to a pull request ([ci] pull_requests)" if cfg.ci.pull_requests else ""))
            print("every other job: runs-on: ${{ fromJSON(needs.<router job>.outputs.light) }} (or .heavy); "
                  "`factory ci check` lists any that isn't, and any workflow a pull request starts without the "
                  "factory's concurrency (a new push cancels the pull request's older runs; a branch runs its newest push)")
            return 0
        if args.cmd == "check":
            files = provider.ci_files(None)
            problems = (provider.router_problems(files) + provider.suite_problems(files)
                        + provider.branch_problems(files, f"{lane.BRANCH}1") + provider.concurrency_problems(files)
                        + provider.trigger_problems(files, cfg.default_branch))
            for p in problems:
                print(p)
            if problems:
                print(f"factory ci check: {len(problems)} problem(s)", file=sys.stderr)
                return 1
            print(f"factory ci check passed: [ci] is valid; every job takes its runner from the router "
                  f"(targets: {', '.join(cfg.ci.targets)}; order {' → '.join(cfg.ci.order)})")
            return 0
```

The module docstring's `init` line becomes `factory ci init   write the router workflow from .factory.toml [ci], and
the test workflows' triggers` and the `check` line gains `, and nothing else starts the full tests`.

```python
# plugins/factory/sfactory/ci/control.py  (settings_change, whole. `TriggerError` joins the
# `from .providers import` line)
def settings_change(cfg: config_mod.Config, name: str, fields: dict[str, str]) -> Callable[[Path], tuple[list[str], str, str]]:
    """The `ci` kind of a settings change (sfactory/settingskinds.py): the form's change to [ci], applied to the tree
    off the default branch: `.factory.toml`, the router workflow when the settings change what it falls back to, and
    the test workflows' triggers wherever they differ from the factory's (the provider's files, rendered from the new
    settings). Runs read the default branch, so it applies once merged. A form that changes no value still opens a
    PR when the triggers differ: that PR rewrites only them, the fix `factory ci check` names, from every face.
    CiSettingsError when the form can't be written, changes nothing at all, or would rewrite triggers it cannot or
    while a run waits for CI on a branch (`_triggers`)."""
    from . import write

    if name:
        raise CiSettingsError(f"a change to [ci] takes no name (given {name!r})")

    def change(tree: Path) -> tuple[list[str], str, str]:
        path = tree / config_mod.CONFIG_NAME
        text, after, changed = write.apply(path.read_text() if path.is_file() else "", cfg.project, fields)
        provider = for_project(tree, after)
        rewritten = _triggers(provider, provider.ci_files(None), cfg.default_branch, cfg.project)
        if not changed and not rewritten:
            raise CiSettingsError("nothing to change: the form matches the project's [ci], and the test workflows' "
                                  "triggers are the factory's")
        touched = [config_mod.CONFIG_NAME] if changed else []
        for rel, body in provider.router_files().items():
            target = tree / rel
            if target.is_file() and target.read_text() != body:  # only a project that uses the router
                target.write_text(body)
                touched.append(rel)
        for rel, body in rewritten.items():
            (tree / rel).write_text(body)
            touched.append(rel)
        lines = "\n".join(f"- **{what}:** {before} → {after_}" for what, before, after_ in changed)
        title = (f"ci: {changed[0][0][0].lower()}{changed[0][0][1:]}" if len(changed) == 1
                 else f"ci: {len(changed)} changes to [ci]" if changed else "ci: the test workflows' triggers")
        rewrote = ", ".join(f"`{rel}`" for rel in touched if rel != config_mod.CONFIG_NAME)
        body = ((f"Changes `[ci]` in `.factory.toml` from the Solo Desk:\n\n{lines}\n\n" if changed else
                 "Rewrites the test workflows' triggers to the factory's, from the Solo Desk: the full tests start only "
                 "where the factory starts them.\n\n")
                + (f"Rewritten to match (`factory ci init`): {rewrote}.\n\n" if rewrote else "")
                + "Runs read the default branch, so this applies once it merges.")
        return touched, title, body

    return change
```

Nothing is written before the refusal, so a refused change leaves the tree as it was.

The preview runs the same check before any run starts, so a refusal shows on the Desk's existing error page (409)
naming each waiting run and how to end it, and the confirm page lists every workflow the PR rewrites:

```python
# plugins/factory/sfactory/ci/control.py  (settings_preview, whole)
def settings_preview(root: Path, fields: dict[str, str]) -> list[tuple[str, str, str]]:
    """What the form would change in the project's [ci], as its default branch has it: (what, before, after) rows,
    validated by the reader every run uses, then a row for each test workflow whose triggers the PR rewrites.
    CiSettingsError with the reason when the form can't be written, or the triggers can't be rewritten now
    (`_triggers`, the same refusal the change makes)."""
    from . import write

    proj = project(root)
    _, after, changed = write.apply(_committed_toml(proj), proj.name, fields)
    provider = for_project(root, after)
    rewritten = _triggers(provider, provider.ci_files(proj.default_branch), proj.default_branch, proj.name)
    return changed + [("Test workflow triggers", path, "rewritten: the factory's starts only") for path in rewritten]
```

`proj.default_branch` stands for however `project(root)` names the default branch today; `ci_files(ref)` already
reads the CI files at a ref. An empty list is the Desk's "nothing to change", as today.

### The default branch's CI events

```python
# plugins/factory/sfactory/events.py  (read: the CI_MAIN branch, whole)
    if wanted & set(CI_MAIN):  # CI's verdict on the default branch's newest commit, wherever the factory ran it (the
        tip = _tip(root, gh, default_branch)  # lane's lane/<n>, its own lane/<default>, or a push there before 900)
        runs = _gh(root, gh, "run", "list", "--commit", tip, "--json", CI_FIELDS) if tip else []
        out += _ci(runs, CI_MAIN, default_branch, wanted, read_at)
```

`_tip` is the default branch's commit read through the forge port's `pushed`, as the `PR_STATES` branch's `tip`
reads a base (the same `EventReadError` when it fails); the build lifts that inner function to module level so both
read it. `_ci` with the default branch given already tells each run with that branch, so support's `signal_of`
(which drops lane branches) takes it and keys it `<workflow>:<default>` as before. Neither of the list's marks
(`since["ci.main"]`, `since["ci.main.ended"]`) is kept: a commit has one short list of runs, which every read gives
whole while it is the tip, so `events.new`'s seen list (a read's own ids) tells each run once. An ended mark would be
wrong here: a candidate tested beside another can end before the one that landed first, and would never be told.

### What every face shows

`FullTests` gains two fields, which `of` sets from the files it already reads and the port's settings:

```python
# plugins/factory/sfactory/ci/fulltests.py  (class FullTests, whole)
@dataclass(frozen=True)
class FullTests:
    """What a project's full tests are: the CI system, whether it runs anything here (None: it could not be asked),
    the workflows it names as them, the checks those reported on their newest finished run, the gate, and the checks
    a CI with no port reports on the default branch (`outside`, read only when the port runs nothing here), what
    makes a workflow count as them in this CI system (`rule`, the port's words), whether they also start on pull
    requests (`[ci] pull_requests`), and each workflow of them that still starts them elsewhere (`problems`, the
    port's `trigger_problems`). Every start runs all of them today; naming groups of them later is an added argument
    whose default is all, so no caller changes."""
    provider: str
    configured: bool | None
    workflows: tuple[tuple[str, str], ...]  # (the name its runs carry, its file)
    checks: tuple[str, ...]  # "<workflow> / <job>"; () when none ran yet
    gate: str = ""  # [ci] gate: the one check the verdict waits on; "" every check decides
    error: str = ""
    outside: tuple[str, ...] = ()  # the checks on the default branch's newest commit when the port runs nothing here
    rule: str = ""  # Provider.full_tests_rule: what makes a workflow count as them, said when none is known
    pull_requests: bool = False  # [ci] pull_requests: they also start on every push to a pull request
    problems: tuple[str, ...] = ()  # Provider.trigger_problems: each workflow of them that starts them elsewhere

    def sentence(self) -> str:
        if self.configured is None:
            return f"What the full tests are could not be read: {self.error}."
        if not self.configured and self.outside:
            return (f"CI runs in a system the factory has no port for (its checks: {', '.join(self.outside[:5])}"
                    + (" …" if len(self.outside) > 5 else "") + "): they decide, but the factory cannot start, measure "
                    "or move them.")
        if not self.configured:
            return ("No CI is configured here, so a change has no full tests: it lands on its review"
                    + (f"; and the gate '{self.gate}' ([ci] gate) can never pass." if self.gate else "."))
        if not self.workflows:
            return (f"CI runs here, but no workflow is known as the full tests: {self.rule}. Until then every CI run on "
                    "a commit counts as them.")
        names = ", ".join(n for n, _ in self.workflows)
        checks = fmt.plural(len(self.checks), "check") if self.checks else "no finished run yet to name its checks"
        gate = f"the gate is '{self.gate}' ([ci] gate)" if self.gate else "every check decides"
        where = ("at landing and where a flow places them"
                 + (", and on every push to a pull request ([ci] pull_requests)" if self.pull_requests else ""))
        # what happens now first: the promise only when no workflow breaks it
        starts = (f"They start only where the factory starts them: {where}." if not self.problems else
                  f"The factory starts them {where}, but {fmt.plural(len(self.problems), 'workflow')} "
                  f"{'does' if len(self.problems) == 1 else 'do'} not follow that yet: {self.problems[0]}"
                  + (f" (and {len(self.problems) - 1} more)" if len(self.problems) > 1 else "") + ".")
        return (f"The full tests are {fmt.plural(len(self.workflows), 'workflow')} ({names}), {checks}; {gate}. They "
                f"always run whole: no step runs a part of them. {starts}")
```

```python
# plugins/factory/sfactory/ci/fulltests.py  (of: its last line)
    return FullTests(provider.name, True, workflows, checks, gate, rule=provider.full_tests_rule(),
                     pull_requests=provider.settings.pull_requests,
                     problems=tuple(provider.trigger_problems(files, branch)))
```

```python
# plugins/factory/sfactory/ci/fulltests.py  (PULL_REQUESTS before SETTINGS, and SETTINGS whole)
PULL_REQUESTS = Setting(
    "ci.pull_requests", "On: the full tests also start on every push to a pull request, for pull requests from "
    "outside this project's flows. Off: they start at landing and where a flow places them. Changing it rewrites the "
    "test workflows' triggers.",
    choices=(("false", "Off: at landing, and where a flow places them"),
             ("true", "On: also on every push to a pull request")))


def choice(key: str, value: str) -> str:
    """The words of `value` among the choices of the setting `key` (write.changes reads them), or `value` itself, as
    `Shown.value_words` says a shown value."""
    return next((dict(s.choices).get(value, value) for s in SETTINGS if s.name == key), value)
SETTINGS = (
    Setting("ci.provider", "The CI system that runs the full tests. Changing it rewrites the router workflow."),
    Setting("ci.order", "The targets they run on, the first healthy one first. Changing it rewrites the router "
            "workflow; the CI page's live order overrides it for now."),
    Setting("ci.gate", "The one check the verdict waits on; with none, every check decides. Changing it changes what "
            "passes a change at landing and at a test step."),
    PULL_REQUESTS,
    Setting("landing.ask_after_failed_tests", "Off: your yes stands after the build fixed failed landing tests, "
            "whatever files the fix needed. On: you are asked again.",
            choices=(("false", "Off: your yes stands"), ("true", "On: ask again"))),
    Setting("landing.candidates", "More changes land sooner when they pass, and CI is spent on runs thrown away when "
            "one below fails."),
)
```

`summary` gains `"pull_requests": t.unit.pull_requests, "problems": list(t.unit.problems)` in its `unit` object, so
the API's `tests` read and `factory ci status --json` carry them. `factory ci status` prints the sentence and the
settings row as it prints the others. On the Desk, the Tests part shows the sentence (`tests_part`, unchanged), and
its code group lists "Full tests on pull requests: Off: at landing, and where a flow places them" with the link to
CI's settings. CI's settings form gains one group:

```python
# engine/engine/desk/ci_pages.py  (settings_section: from `meaning = (...)` to `inner = ...`)
    meaning = (area("stages", "Stages", "one per line, in order: Name: job, job* (globs on job names)")
               + area("checks", "What each check proves", "one per line: job (or glob) = what it proves")
               + text("plumbing", "Plumbing", "workflows or jobs that only run CI itself, comma-separated", wide=True))
    pr = ci_fulltests.PULL_REQUESTS  # its words and choices have one owner, which the Tests form reads too
    pr_options = "".join(f'<option value="{e(v)}"{" selected" if v == f.get("pull_requests") else ""}>{e(w)}</option>'
                         for v, w in pr.choices)
    starts = str(ui_form.field(ci_fulltests.label(pr),
                               f'<select id="ci-pull-requests" name="pull_requests">{pr_options}</select>',
                               help=pr.does, wide=True, for_id="ci-pull-requests"))
    inner = (f'<h3>Where it runs</h3>{ui_form.form_grid([where, targets])}'
             f'<h3>What a run means</h3>{ui_form.form_grid([meaning])}'
             f'<h3>When the full tests start</h3>{ui_form.form_grid([starts])}')
```

The control posts with the rest of the form to `/act/ci-settings`, which previews the change and opens its pull
request. The preview (`settings_preview`) holds a row for each test workflow the PR rewrites, so the confirm page
lists them, and refuses as the change would, so a refused change shows the existing error page, naming each waiting
run and how to end it, before any run starts. The confirm page's note and the form's info say what the PR touches:

```python
# engine/engine/desk/ci_pages.py  (confirm_ci_settings: the note; and SETTINGS_INFO's first sentence)
    "<p class=\"note\">This opens one PR that changes the [ci] table, and the router workflow and the test "
    "workflows listed above when the change rewrites them.</p>"
SETTINGS_INFO = ("Saved as one PR to the project's .factory.toml ([ci]) and the workflows it rewrites, which applies "
                 "once you merge it; …")  # the rest as today
```

Saving the form with no value changed, when a workflow still starts the tests elsewhere, previews only the trigger
rows and opens the PR that rewrites them: the Desk's way to apply what the Tests sentence names.

The sample page `/sample/ci` shows the select with no change to `samples.py`, because its form fields come from
`ci_write.to_fields(_CI)` and its settings rows from `fulltests.shown(cfg)`.

### This repository, and every other project

- **This repository:** the build runs `PYTHONPATH=plugins/factory python3 -m sfactory ci init`, which rewrites
  `.github/workflows/ci.yml` as shown above. Its `.factory.toml` gets no key, because the default lives in code. Its
  pull requests then show no checks of their own: the lane's run on `lane/<n>` tests the commit that lands, and the
  checks stay on that commit.
- **Every other project** changes at its next `factory ci init` or save of CI's settings (on any face, with or
  without a changed value), once no run of it waits on a branch. Until then `factory ci check` names each workflow
  that still starts the tests elsewhere, and the Tests sentence says "but 1 workflow does not follow that yet". A
  consumer whose test workflow defines a `paths-ignore` anchor under `push` and uses it under `pull_request` keeps its
  anchor and loses the `pull_request`. Its other router-calling workflows (a docs check on pull requests, a retry on
  `workflow_run`, a reusable `workflow_call`) are not the full tests and stay as they are; one that waits on the full
  tests' runs on the default branch (a deploy on `workflow_run` with `branches: [main]`) is named by `check`, because
  it would never start again. Its `ci.failed` and `ci.passed` keep their meaning, read by the default branch's newest
  commit, before and after its rewrite.

## Principles

- principles.reuse: Reuses 891's unit (`Provider.full_tests`) and its starter's branch (`events.LANE_HEADS`), the
  existing trigger readers (`push_branches`, `on_events`, now reading one `on_block`), `CONCURRENCY` and
  `merge.decide.glob_regex`, the forge port's `pushed`, `factory ci init`/`check` and their writer pattern
  (`router_files`/`router_problems`), the `ci` settings kind and its pull request, the `ci-settings` action and CI's
  settings form, the run log's waits (`runlog.find`, `runlog.waiting`, `Wait.words`), the CI event names
  (`events.CI_MAIN`, `CI_BRANCH`), the `flow-stop` action as the way out of a refusal, and the start contract's module
  (`tests/ci_contract.py`). New pieces: `on_block`, `triggers`, two port methods, `branch_waits` and `_triggers` (one
  check for the change and its preview), one key and one select. No existing piece writes a workflow's `on:`.
- principles.a-flow: A trigger change is a `[ci]` change, which runs as the settings-change flow and lands as its pull
  request, or `init` by a person in a checkout, writing files the same pull request carries. Neither touches a run.
  The guard reads the runs' own records.
- principles.generic: The rule sits behind the CI port (`trigger_files`, `trigger_problems`), which a second CI system
  implements and proves with `TriggerContract`. GitHub's rewrite owns two things and keeps every other key, so any
  project's filters, anchors and dispatch survive. Code, tests and checks name no project.
- principles.root-cause: Root cause: the triggers that start the full tests outside the CI port had no owner. Now
  `init` and the `[ci]` change write them and `check` holds them, so a new project or a hand edit is caught by
  construction, not one workflow at a time. What read CI by the default branch's name (`ci.failed`/`ci.passed`, and
  support's `ci` kind on them) reads it by its newest commit, so dropping the push takes no signal away.
- principles.simple: One key, two port methods, one reader of `on:`, one rewrite function, one guard. No short-form rewriting (unreachable:
  `full_tests` never names such a workflow) and no "drops a start" method, because the ask refuses every rewrite
  while a branch wait is open. No other workflow is touched.
- principles.prior-art: GitHub's merge queue (`merge_group`): the required checks run on the queued merge commit, and
  a workflow opts into pull-request runs by keeping `pull_request`. Taken: tests where the change lands, pull-request
  runs off by default and a project's opt-in. Left: GitHub's own queue, which the lane replaces. GitLab's merge
  trains with `workflow:rules` (pipelines for merge requests are a rule the project writes): taken, the trigger as an
  owned, generated rule; left, the rules language.
- principles.scales: Any number of test workflows (each one `full_tests` names), any number of open runs
  (`branch_waits` reads the project's open runs once), any number of projects (each its own `[ci]`). A new CI system
  is a class and passes the contract.
- principles.a-setting: `[ci] pull_requests`, default false in code (`CiSettings`), a person's policy that no signal
  can replace: whether pull requests come from outside the flows. The head branch cannot stand in for it: GitHub's
  `pull_request` filter matches the base branch only, and a skip inside the router still starts a run and a runner
  on every flow's push (the decision table's reason). It appears on every face (the Tests form's row, CI's
  settings form, the API's `tests` and `ci` reads, `factory ci status`) with its home (the code: a pull request) and
  what changing it does. `engine/tests/test_every_face.py` holds it.
- principles.one-owner: Which workflows: `Provider.full_tests`. How a workflow's `on:` reads: `github.on_block`,
  for `full_tests`, the check and the rewrite alike. What their triggers are: the port (`triggers` on GitHub). Who writes them: `init` and the `[ci]` change. The lane's branch: `events.LANE_HEADS`. The key's name:
  `write.WORDS`. Its words and choices: `fulltests.PULL_REQUESTS`, which both Desk forms and `write.changes`
  (through `fulltests.choice`) read. The refusal's way out: `control.END_WAITS`.
- principles.one-pattern: The select is `ui_form.field` in a `ui_form.form_grid`, inside CI's settings form, built the
  way that form already builds its provider select. The Tests form lists it with `facts_list`, as every `[ci]` key.
- principles.decision-first: The Tests sentence keeps what the full tests are first, then says what starts them now:
  the promise ("only where the factory starts them") when no workflow breaks it, otherwise what the factory starts
  and the first workflow that does not follow it yet, with how to fix it.
- principles.no-magic-values: The guard is the runs' own state (open runs held on a branch's CI event matched on a
  branch the new triggers never start).
  The branch pattern is where `Provider.start` pushes (`LANE_HEADS`). The pull-request filter added when the setting
  is turned on is the project's default branch. No time, count or threshold is involved, and the tests drive no clock.
- principles.code-over-agent: No agent step. Code rewrites, checks and guards. No flow, block or skill changes.

## Constraints & Verification

- Build only after 891 has landed (`blocked_by`). Add no key to this repository's `.factory.toml` or config branch.
- Rewrite only the push branch list (and a `branches-ignore` under `push`) and whether `pull_request` is there, and
  only in workflows `Provider.full_tests` names. Never write another workflow; read one only for a `workflow_run` on
  the full tests. Never touch `permissions` or jobs, nor `concurrency`, with one exception: when the rewrite adds
  `pull_request` to a workflow that has no concurrency, it adds the factory's `CONCURRENCY` (one with its own is
  refused).
- `push_branches` and `on_events` keep their signatures and read `on_block`; every existing test of them and of
  `full_tests` (`FullTestsGitHubTest`, `RouterTest` in `tests/test_ci.py`) passes unchanged.
- Names: `github.on_block`, `github.OnBlock`, `github.triggers`, `github.OWNED`, `github._code`, `github._depth`,
  `github._span`, `github._keys`, `github._listed`, `Provider.trigger_files`, `Provider.trigger_problems`,
  `providers.TriggerError`, `control.branch_waits`, `control._triggers`, `control.END_WAITS`,
  `CiSettings.pull_requests`, `fulltests.PULL_REQUESTS`, `fulltests.choice`, `FullTests.pull_requests`,
  `FullTests.problems`, `events._tip`. Write the lane's branch through
  `events.LANE_HEADS`, never as a second literal `lane/`.
- Errors, and what happens:
  - a workflow of the full tests whose push does not list its branches in the long form, whose drop would orphan an
    anchor, or that would gain `pull_request` beside a concurrency of its own: `TriggerError` naming the file and
    what to move. `check` lists it as a problem; `init` prints it and exits 1, with the router and suite files written
    and no workflow of the full tests; the `[ci]` change and its preview raise `CiSettingsError` with it, writing
    nothing;
  - `[ci] pull_requests` not true or false: `CiSettingsError` naming `ci.pull_requests` (read), or "pull_requests: true
    or false" (the form);
  - open branch waits with a rewrite pending: `init` writes the router and suite as before, writes no trigger, prints
    each run and the way out (`END_WAITS`) and exits 1. The `[ci]` change and its preview raise `CiSettingsError`
    naming each run and the way out, and write nothing. In a project whose triggers are not yet the factory's, that is
    every `[ci]` change, not only one to `pull_requests`;
  - a form that changes no value while the triggers are the factory's: "nothing to change", as today.
- `branch_waits` reads the run log of the machine it runs on, as `board.py` and `limits.py` do. The `[ci]` change runs
  on the engine's machine, where the runs are.
- Do not: add a sleep or a timer; start tests from a trigger the factory did not write; restate the setting's words
  outside `fulltests.PULL_REQUESTS` and `write.WORDS`; change `samples.py`; touch task 695's in-flight case or
  `engine/tests/test_config_live.py`; add a refusal, check or type that forbids a later argument naming groups of the
  full tests (task 899).
- Tests read no file of this repository's own settings or workflows: the workflows they rewrite are written inside
  each test (`tests/test_no_own_settings.py`). The replay reads only its fixture.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `TriggersTest.test_a_push_to_the_lane_only_and_no_pull_request` | `tests/test_ci_triggers.py` | unit | A workflow shaped like a usual test workflow (`pull_request`, push `[main, 'lane/**']` with a trailing comment, `concurrency`, jobs) becomes a push to `['lane/**']` with `OWNED` and no `pull_request`; every line after `on:`'s block is byte-identical |
| 2 | `TriggersTest.test_every_other_event_and_filter_stays` | `tests/test_ci_triggers.py` | unit | `paths-ignore`, `tags`, `schedule`, `workflow_dispatch`, `merge_group`, `workflow_call`, a comment at column 0 inside `on:`, a quoted `"on":` key, and a `branches-ignore` (dropped): the output's lines, less the one owned line, equal the input's lines less the dropped branch lines and the `pull_request` block (`difflib`) |
| 3 | `TriggersTest.test_pull_requests_on_keeps_or_adds_it` | `tests/test_ci_triggers.py` | unit | With the setting on: an existing `pull_request` with its filters stays as written; a missing one is added with the default branch given (`trunk`, so nothing assumes `main`) at the workflow's own indentation, with `CONCURRENCY` at the top level when the workflow had none (and `concurrency_problems` of the output is empty); a workflow with a concurrency of its own: `TriggerError` naming the block to put in its place |
| 4 | `TriggersTest.test_anchors_are_kept_or_the_rewrite_is_refused` | `tests/test_ci_triggers.py` | unit | An anchor under `push` used under `pull_request`: rewritten, the anchor kept. An anchor under `pull_request` used under `push`, and one on push's `branches` used by a kept `pull_request`: `TriggerError` naming the anchor |
| 5 | `TriggersTest.test_a_workflow_not_of_the_full_tests_is_refused` | `tests/test_ci_triggers.py` | unit | No `on:`, `on: push`, `on: [push, pull_request]` and `push: {branches: [main, 'lane/**']}`: `TriggerError` |
| 6 | `TriggersTest.test_applied_to_its_own_output_it_changes_nothing` | `tests/test_ci_triggers.py` | unit | `triggers(triggers(t)) == triggers(t)` for every fixture of tests 1 to 4 that rewrites, with the setting off and on; and a workflow that already starts only on the lane but spells it its own way (`- 'lane/**'` block list, double quotes, no `OWNED`, a comment of its own) comes back byte-identical |
| 7 | `GitHubTriggersTest.test_only_the_full_tests_are_written_and_named` | `tests/test_ci_triggers.py` | unit | Over the files of `FullTestsGitHubTest` (a CI workflow, `noname.yml` whose push already lists only `- 'lane/**'`, a docs check on `pull_request` calling the router, a retry, a reusable one, `on: push`, CodeQL): `trigger_files` holds the CI workflow alone (not `noname.yml`); `trigger_problems` names it once, with "also starts the full tests on a push to main and on every push to a pull request", and names nothing of `noname.yml`; with the setting on, a workflow without `pull_request` is named "does not start the full tests on pull requests"; after writing the output, `trigger_files` is empty and no problem names those files; `full_tests` names the same workflows before and after. A full-tests workflow with an orphaned anchor: `trigger_files` raises `TriggerError` with its path, and `trigger_problems` says "the factory cannot write its triggers". A deploy on `workflow_run: {workflows: [CI], branches: [main]}` is named "will never start"; one with `branches: ['**']` or no `branches` is not |
| 8 | `GitHubTriggerContract` | `tests/test_ci_triggers.py` | unit | GitHub Actions passes `TriggerContract` (`tests/ci_contract.py`) |
| 9 | `FakeTriggerContract` | `tests/test_ci.py` | unit | The stand-in CI system (`FakeProvider`) passes `TriggerContract` |
| 10 | `BranchWaitsTest.test_only_open_runs_waiting_on_ci_on_a_branch_the_triggers_never_start` | `tests/test_ci_triggers.py` | unit | A run log in a temporary folder (`FACTORY_RUNS_DB`, `import isolation`): an open run awaiting `ci.branch_passed`/`ci.branch_failed` on `{"branch": "factory/x"}` is listed as "<id> (<about>): <words>", and one with an empty `about` as "<id>: <words>"; not listed: runs awaiting the same events on `{"commit": …}` or on `{"branch": "lane/3"}` (a lane branch keeps its starts), awaiting `ci.passed`/`ci.failed` on `{"branch": "main"}` (still told, by the newest commit), awaiting `pr.merged` on a branch, finished, and of another project |
| 11 | `InitCheckTest.test_init_writes_the_triggers_and_check_holds_them` | `tests/test_ci_triggers.py` | integration | In a temporary repository with `[ci]` and a router-calling test workflow on push `[main, 'lane/**']` and `pull_request`: `check` exits 1 naming it; `init` exits 0, writes it and says so; `check` then passes; `init` again writes no trigger |
| 12 | `InitCheckTest.test_init_writes_no_trigger_it_cannot_or_while_a_run_waits_on_a_branch` | `tests/test_ci_triggers.py` | integration | The same repository with an open branch wait in the temporary run log: `init` exits 1, names the run and the `flow-stop` way out, writes the router and suite, and leaves the workflow byte-identical. With an orphaned anchor in the workflow instead: `init` exits 1 naming the file and the anchor, the router and suite written, the workflow byte-identical |
| 13 | `SettingsChangeTest.test_a_ci_change_rewrites_the_triggers_beside_the_router` | `tests/test_ci_triggers.py` | unit | `control.settings_change(cfg, "", {"pull_requests": "true"})` on a tree: `.factory.toml` gains `pull_requests = true`, the full tests' workflow without `pull_request` gains it (and `CONCURRENCY`) and is in `touched` and the body's "Rewritten to match" line; a workflow that is not the full tests is untouched. A form that changes no value on a tree whose workflow still pushes to `main`: the PR touches only that workflow, titled "ci: the test workflows' triggers"; on a tree already the factory's: "nothing to change" |
| 14 | `SettingsChangeTest.test_a_ci_change_is_refused_while_a_run_waits_on_a_branch_or_a_trigger_cannot_be_written` | `tests/test_ci_triggers.py` | unit | With an open branch wait and a rewrite pending: `CiSettingsError` names the run and the `flow-stop` way out, and every file of the tree is byte-identical; in a tree not yet rewritten, a change of `gate` alone is refused the same way. With no rewrite pending (the triggers already the factory's), the same wait does not refuse a change of `gate`. With an orphaned anchor: `CiSettingsError` says "the test workflows' triggers cannot be written", every file byte-identical |
| 15 | `ReplayTest.test_the_measured_runs_start_only_at_landing` | `tests/test_ci_triggers.py` | unit | Each run of `tests/fixtures/ci/runs-2026-12-26.json` against each workflow tests 1 to 4 rewrite, as `triggers` writes it with the setting off and on: a push starts when a push branch filter matches its branch (`merge.decide.glob_regex`), a pull request when `pull_request` is there. Off: every push to `lane/<n>` starts, and no pull-request run or push to the default branch does. On: every lane push and every pull-request run starts, no push to the default branch. No count is asserted: the fixture's `window` records the counts measured (16, 43, 95) and the counts read |
| 16 | `SettingsTest.test_pull_requests_is_true_or_false_and_round_trips` | `tests/test_ci.py` | unit | Read: absent is false, `"yes"` and `1` are refused naming `ci.pull_requests`. `write.apply` with "true" writes `pull_requests = true` and `changes` says "Full tests on pull requests", "Off: at landing, and where a flow places them" → "On: also on every push to a pull request"; with "false" the line is gone; "maybe" raises "pull_requests: true or false" |
| 17 | `UnitTest.test_the_sentence_says_what_starts_them_and_where_else` | `tests/test_ci_fulltests.py` | unit | `of` with a stub provider: off with no problems says "They start only where the factory starts them"; on says "and on every push to a pull request"; with two problems it does not say "only", says "but 2 workflows do not follow that yet", names the first and "(and 1 more)"; `summary` carries `pull_requests` and `problems` |
| 18 | `SettingsTest.test_every_setting_has_a_home_a_value_and_its_action` | `tests/test_ci_fulltests.py` | unit | Modified: the `ci.pull_requests` row has the value `false`, the code's home and `ci-settings`, and its label is `write.WORDS`' |
| 19 | `CiRenderTest.test_the_settings_form_says_when_the_full_tests_start` | `engine/tests/test_ci_desk.py` | unit | CI's settings form has the "When the full tests start" heading and the `pull_requests` select with both choices' words ("Off: …", "On: …"), the current one selected, inside the form posting to `/act/ci-settings`; the form's info says "and the workflows it rewrites"; the confirm page with a "Test workflow triggers" row lists its path and its note names the test workflows |
| 20 | `CiRenderTest.test_the_tests_settings_are_two_groups_by_home_and_the_rerun_rule_is_fixed` | `engine/tests/test_ci_desk.py` | unit | Modified: the code group lists `ci.pull_requests` among its rows (membership), shown by its words and not as a control |
| 21 | `engine/tests/test_every_face.py` (existing) | `engine/tests/test_every_face.py` | unit | Run, unchanged: the new key is on the `tests` and `ci` reads and the `ci-settings` action |
| 22 | `SettingsChangeTest.test_the_preview_lists_the_rewritten_workflows_and_refuses_as_the_change_does` | `tests/test_ci_triggers.py` | unit | `control.settings_preview` on a repository whose test workflow still pushes to `main`: the rows end with ("Test workflow triggers", its path, "rewritten: …"); with no value changed, only that row; with an open branch wait, `CiSettingsError` naming the run, as test 14's |
| 23 | `EventTests.test_the_default_branchs_ci_is_the_verdict_on_its_newest_commit` | `tests/test_flow.py` | unit | `events.read` with a fake `gh` whose default branch's tip is a commit with a failed run on `lane/4` and a passed run on another commit: one `ci.failed`, its `branch` the default branch and its `commit` the tip; a second read of the same tip tells nothing new; a passed run on `lane/main` at a new tip is a `ci.passed` |
| 24 | `CiStatusCliTest.test_text_ends_with_the_tests_read_and_json_carries_it` | `tests/test_ci.py` | integration | Modified: the text holds the "Full tests on pull requests" row and "They start only where the factory starts them"; `--json` carries the unit's `pull_requests` and `problems` |

`TriggerContract` (in `tests/ci_contract.py`, beside `StartContract`) asks the subclass for `provider(pull_requests:
bool) -> Provider` and `files() -> dict[str, str]` (one workflow of the full tests that also starts them elsewhere, and
one that is not the full tests). It proves: `trigger_files` returns only paths `full_tests` names, `full_tests` names
the same workflows after the output is written, a second `trigger_files` returns `{}`, `trigger_problems` names
each rewritten path before and none of them after, and `concurrency_problems` names none of them after, for both
settings. `FakeProvider` implements the two methods over its
`_full` workflows. It gives each the text `"on: the factory's starts\n"`, followed by `"and pull requests\n"` when the
setting is on, and names as a problem each workflow whose text differs.

Fixtures to reuse: `FullTestsGitHubTest`'s files and `settings()` in `tests/test_ci.py`; `FakeGh`, `GitHubActions(Path,
settings, run=FakeGh({}), status=…)`; `import isolation` and `mock.patch.dict(os.environ, {"FACTORY_RUNS_DB": …})`
with `runlog.start`, `runlog.begin`, `runlog.await_event` and `runlog.finish` from `tests/test_runlog.py`; the
temporary repository and `cli.main(["--repo", root, …])` of `CiStatusCliTest`.

The fixture is read once by the build, from this repository's GitHub runs of the full tests' workflow (`CI`):
`gh api "repos/{owner}/{repo}/actions/runs?created=2026-12-26T12:00:00Z..2026-12-29T14:00:00Z&per_page=100"
--paginate --jq '[.workflow_runs[] | select(.name == "CI") | {event, branch: .head_branch, workflow: .name}]'`, kept
as `{"window": …, "read_with": <that command>, "counts": {"measured": [16, 43, 95], "read": [...]}, "runs": […]}`:
the counts are a record for the reader, which no test asserts.

## Looks

```toml
[[look]]
id = "ci-pull-requests"
page = "/sample/ci"
widths = [1280, 390]
schemes = ["light", "dark"]
```

## Implementation Checklist

1. [x] Modify `plugins/factory/sfactory/ci/settings.py`: add `pull_requests` to `KEYS` and `CiSettings`, and read and check it in `parse`.
2. [x] Modify `plugins/factory/sfactory/ci/write.py`: `pull_requests` in `FORM_KEYS`, `to_raw`, `from_fields`, `to_fields`, `WORDS` and `render`'s key loop; `changes` shows a key's choice words (`fulltests.choice`).
3. [x] Modify `plugins/factory/sfactory/ci/providers.py`: add `TriggerError` and the abstract `trigger_files` and `trigger_problems`.
4. [x] Modify `tests/ci_contract.py`: add `TriggerContract`.
5. [x] Modify `plugins/factory/sfactory/ci/github.py`: add `_code`, `_depth`, `_span`, `OnBlock`, `on_block`, `_keys` and `_listed`, and make `push_branches` and `on_events` read `on_block`; run `FullTestsGitHubTest` and `RouterTest` unchanged; add `OWNED` and `triggers`, and `GitHubActions.trigger_files` and `trigger_problems`.
6. [x] Modify `plugins/factory/sfactory/ci/control.py`: add `END_WAITS`, `branch_waits`, `_triggers` and their imports; `settings_change` rewrites the test workflows' triggers (a form with no changed value too) and refuses before writing anything; `settings_preview` adds the trigger rows and refuses the same way.
7. [x] Modify `plugins/factory/sfactory/ci/cli.py`: `init` writes the triggers or names the waiting runs; `check` adds `trigger_problems`; the docstring's two lines.
8. [x] Modify `plugins/factory/sfactory/ci/fulltests.py`: `FullTests.pull_requests`, `problems` and the sentence; `of` sets them; `PULL_REQUESTS` in `SETTINGS` and `choice`; `summary` carries both.
9. [x] Modify `engine/engine/desk/ci_pages.py`: the "When the full tests start" group in `settings_section`; the confirm page's note and `SETTINGS_INFO`.
10. [x] Modify `plugins/factory/sfactory/events.py`: lift `tip` to `_tip`, and read `ci.failed`/`ci.passed` from the runs on the default branch's newest commit.
11. [x] Modify `.github/workflows/ci.yml`: run `PYTHONPATH=plugins/factory python3 -m sfactory ci init` and keep what it writes.
12. [x] Modify `docs/factory-ci.md`: in "The full tests", what starts them and the two owned triggers (and the concurrency added with `pull_request`); `[ci] pull_requests` in the settings table and when to turn it on; saving CI's settings with no change to apply the rewrite; the refusal while runs wait and its way out; a `workflow_run` on the full tests; replace the paragraph that says the triggers are Part 2's.
13. [x] Modify `docs/factory-sdlc.md`: in "Events from GitHub", `ci.failed` and `ci.passed` are CI's verdict on the default branch's newest commit, wherever the factory ran it.
14. [x] Modify `docs/factory-toml.md`: `pull_requests` in the `[ci]` example with its reason, and in the `[ci]` row of the table of keys by home.
15. [x] Create `tests/fixtures/ci/runs-2026-12-26.json`: read the runs once with the command in Testing Approach.
16. [x] Create `tests/test_ci_triggers.py` with tests 1 to 8, 10 to 15 and 22.
17. [x] Modify `tests/test_ci.py`: `FakeProvider.trigger_files` and `trigger_problems`, `FakeTriggerContract` (test 9), test 16, and test 24's assertions.
18. [x] Modify `tests/test_ci_fulltests.py`: add test 17 and the `ci.pull_requests` row of test 18.
19. [x] Modify `tests/test_flow.py`: add test 23 to `EventTests`.
20. [x] Modify `engine/tests/test_ci_desk.py`: add test 19 and change test 20's code-group assertion to membership including `ci.pull_requests`.
21. [x] Run the tests named in Testing Approach (`python3 -m unittest tests.test_ci_triggers tests.test_ci tests.test_ci_fulltests tests.test_flow.EventTests tests.test_confighome tests.test_no_own_settings`, and `(cd engine && python -m unittest tests.test_ci_desk tests.test_every_face)`), then `PYTHONPATH=plugins/factory python3 -m sfactory ci check`, and fix what they report.

## Acceptance Criteria

- [x] `github.triggers` changes only the push branch list (to the lane's branches) and whether `pull_request` is there (adding the factory's concurrency with one it adds), keeps every other event, filter, comment and anchor, refuses an orphaned anchor, a workflow not of the full tests and a concurrency of the project's own, leaves a workflow that already starts the tests only on the lane byte-identical however it spells it, and changes nothing applied to its own output (tests 1 to 6).
- [x] `push_branches`, `on_events` and `triggers` read one `on_block`, and the existing tests of `full_tests` pass unchanged (tests 7, `FullTestsGitHubTest`, `RouterTest`).
- [x] `Provider.trigger_files` and `trigger_problems` are on the CI port, and GitHub Actions and the stand-in both pass `TriggerContract`: only the full tests' workflows are rewritten, they stay the full tests, a second rewrite changes nothing, and no rewritten workflow is left without the factory's concurrency (tests 7 to 9).
- [x] `factory ci init` writes the full tests' workflows' triggers and no other workflow's, and `factory ci check` fails naming a workflow that still starts them on the default branch's push or on pull requests, in words that say what differs, and a `workflow_run` on them that would never start again (tests 7, 11).
- [x] A trigger rewrite is refused while `control.branch_waits` names an open run, in `init`, in a `[ci]` change and in its preview, naming each run and the `flow-stop` way out and writing nothing; a workflow the factory cannot rewrite is refused the same way (tests 10, 12, 14, 22).
- [x] A `[ci]` change rewrites the differing test workflows beside `.factory.toml` and the router in its one pull request, and a save with no changed value opens the PR that rewrites only them; the confirm page lists the workflows it rewrites (tests 13, 19, 22).
- [x] `ci.failed` and `ci.passed` are told from the runs on the default branch's newest commit, whatever branch they ran on, with the default branch as their `branch`, each once (test 23).
- [x] `[ci] pull_requests` defaults false in code, accepts only true or false, is never written when false, reads "Off: …"/"On: …" on the form and the confirm page, and shows with its home and effect in the Tests settings of the Desk, `factory ci status` and the API's `tests` read; `engine/tests/test_every_face.py` passes (tests 16, 18, 20, 21, 24).
- [x] The full tests' sentence says what starts them, makes the promise only when no workflow breaks it, and otherwise names the first workflow that does not follow it yet (test 17).
- [x] Replayed on the measured runs, a test workflow as `init` writes it starts every landing run and none of the pull-request runs or pushes to the default branch with the setting off, and the pull-request runs too with it on (test 15).
- [x] `.github/workflows/ci.yml` starts on a push to `lane/**` only, with no `pull_request`, and `factory ci check` passes on this repository (checklist 11, 21).
- [ ] CI's settings form shows the "When the full tests start" select at desk and phone width in both schemes, with no sideways scroll (look:ci-pull-requests).

## Open Questions

- [x] Task 695 and the in-flight case: left out, with `engine/tests/test_config_live.py`, as the task's comment says.
- [x] Group words: the full tests are one unit, and nothing here forbids naming groups later (task 899).
- [ ] Where the `pull_requests` control sits on the Desk. Recommended: in CI's own settings form, with a row in the
  Tests form's code group that links to it. Every `[ci]` key works this way today, and
  `engine/tests/test_ci_desk.py` asserts that the Tests form shows `[ci]` keys as facts. A control of its own in the
  Tests form would be a second form posting to `ci-settings` and a second pattern.
- [ ] Refuse every trigger rewrite while a branch wait is open, or only one that drops a start (891's `drops_starts`).
  Recommended: every rewrite, because the ask says so and it removes a port method. The cost: in a project whose
  triggers are not yet the factory's, every `[ci]` change (gate, order, targets, plumbing too) is refused while a run
  recorded before 891 still waits on a pull request's branch, and such a wait has no bound of its own. So the refusal
  names the way out, the `flow-stop` action on each run, and the block ends by a person's act, not by an event that
  may never come.
- [ ] Turning `pull_requests` on adds `pull_request` with the default branch only, not the push's `paths` filters.
  Recommended: accept. Copying filters the project wrote for another event is a guess, and `docs/factory-ci.md` says
  to add them by hand.
- [ ] Other projects: `factory ci check` fails there until their next `factory ci init` or save of CI's settings.
  Recommended: accept. That is how `router_problems` already holds a stale router, the message names the fix, and
  the save works from every face, with or without a changed value.
- [ ] An open support `ci` case keyed on a pull request's branch (`<workflow>:factory/…`, raised by
  `ci.branch_failed` before the rewrite) is never cleared by a pass once `pull_request` is gone. Recommended: no
  refusal over it, because a case has no bound and the delivery flows no longer wait on a pull request's CI since
  891. Departure, from the approval's point 1: nothing is left for a person; support's sweep closes such a case by
  code (see the Build item below) and `docs/factory-ci.md` says so. Cases on the default branch keep raising and
  clearing, now by its newest commit.
- [ ] `ci.failed` and `ci.passed` read by the default branch's newest commit, or retired. Recommended: read by
  commit, because support's `ci` kind and any project flow listen for them, and the lane already reads the base by
  commit (`base_ci`). A commit the tip passed between two reads is not told, as the lane does not read it either.
- [ ] `branch_waits` reads the run log of the machine it runs on. A person's `factory ci init` on a laptop other than
  the engine's sees no runs there. Recommended: accept, because `board.py` and `limits.py` read the same way and the
  `[ci]` change, the path every face takes, runs on the engine's machine.
- [ ] The fixture's counts. Recommended: keep what GitHub returns for the window, with the measured 16, 43 and 95
  and the counts read kept in the fixture as a record; the replay asserts only the class rule (every lane push
  starts, nothing else does with the setting off), so a run deleted or re-run since changes no test.
- [ ] 891's `design-part-2.md`. Recommended: leave 891's design folder unchanged as its record. This file is the
  design the build follows, and `docs/factory-ci.md` stops linking to part 2.
- [ ] Split: the build touches 20 files, all for one capability: the triggers, their setting, their faces and the
  default branch's CI events the rewrite would otherwise silence. Nothing is usable alone: the events change is what
  keeps the rewrite from taking a signal away. Recommended: no split.
- [ ] Build: the approval's two points reach four files beyond the 20. `engine/engine/support/service.py` closes, in
  the support sweep, each open `ci` case on a branch that is neither the default branch nor a lane's once the
  committed `[ci]` has `pull_requests` off and `trigger_files` has nothing left to rewrite, through the existing
  `model.closed_as` path with the reason "this project's full tests no longer run on pull requests";
  `engine/engine/ops.py` adds the row "Support CI cases on pull requests' branches" with that count to the `[ci]`
  confirm page when the change rewrites triggers; `engine/tests/test_support.py` and `engine/tests/test_production.py`
  hold the tests the approval asked for. Recommended: keep them, as the approval asks for that behaviour and those
  tests, and no other file holds the support sweep, the confirm rows or the engine-level release path. The open
  question above on such cases is answered by them: code closes them, `docs/factory-ci.md` says so.
- [ ] Build: the design's `settings_change` snippet omits writing `.factory.toml` back when its `[ci]` table changed.
  Recommended: write it (`if changed: path.write_text(text)`), as the change existed to do before.
- [ ] Build: the confirm row's label "Test workflow triggers" is one constant (`control.TRIGGER_ROW`) read by the
  preview and by the engine's row for cases, and the preview reads the workflows at the default branch's committed
  revision, as `_committed_toml` reads `.factory.toml`. `events._tip` takes a per-read cache so one read asks for a
  branch's tip once. Recommended: keep; each fills a detail the design left open in the repo's own pattern.
- [ ] Build, after the review's bar (12 findings): five more files. `runtime/factory_runtime/support/core/support.py`
  gains `Facts.closes` (case id → why), which `Support.sweep` closes through `model.closed_as`, so the support core
  makes every case transition; the engine's `facts()` hands it the stranded cases (only the full tests' own workflows'),
  and `_close_stranded` is gone. `runtime/factory_runtime/support/testing/cases.py` holds the conformance case.
  `engine/engine/api.py` and `engine/engine/desk/server.py` carry the preview's note ("" when none) beside its rows,
  so the cases count is a note under the confirm table, not a row the title counts. `engine/engine/desk/pages.py`
  `error_page` shows a refusal's lines as lines, so each waiting run sits on its own. The port gains
  `Provider.trigger_words` (what starts the full tests in a workflow, in plain words), the confirm row's before and
  after, and `control.settings_preview` returns a `Preview` (its rows, and the full tests' names when its PR leaves
  them off pull requests), so `ops` no longer applies the form itself. Recommended: keep them; each is the fix a
  finding names, and no file of the 20 holds the core's transitions, the API's preview or the error page.
