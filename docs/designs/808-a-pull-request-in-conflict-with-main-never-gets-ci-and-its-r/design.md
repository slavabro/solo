# #808: A pull request in conflict with main never gets CI, and its run's checks step waits on it forever

**Design:** approved

## Description

GitHub runs no `pull_request` workflow on a pull request that conflicts with its base, so a `factory:ci-checks` step
on one reads "no checks yet" and waits for a CI run that never starts; no time ends the wait and nothing is shown
(seen on #783's run, pull request #805). A conflicting head is a head CI can never judge: the step asks git (never the
forge's lazily computed flag) and fails at once with the word `conflict`, ends 75 with the reason when git cannot be
asked, the block waits on `pr.conflicted` too, and every shipped flow that uses the block routes `conflict` to the step
that resolves it (a flow that does not route it sends it to its `on_fail`, never on as passed). A run already waiting is pinned to the old build and is freed by merging main into its branch (Rollout).

## Files to Create/Modify

| # | File | Action | Description |
|---|---|---|---|
| 1 | `plugins/factory/sfactory/merge/model.py` | Modify | `PullRequest` gains `base_sha`, the commit its base is at, which git is asked against |
| 2 | `plugins/factory/sfactory/merge/github.py` | Modify | `pull_request` asks for and fills `baseRefOid` |
| 2a | `plugins/factory/sfactory/merge/forge.py` | Modify | `Forge.pull_request`'s contract says it fills `base_sha` for an open pull request (review) |
| 3 | `plugins/factory/sfactory/merge/checks.py` | Modify | a head with no checks and CI configured asks git (`conflicts`): conflict fails (exit 1) with the word `conflict`, not known ends 75; the outcome words and their sentences live here |
| 4 | `plugins/factory/sfactory/merge/cli.py` | Modify | `factory pr checks` hands `check_once` the existing git conflict read and writes the outcome word it reports |
| 5 | `plugins/factory/sdlc/blocks/ci-checks.toml` | Modify | declares the `conflict` outcome, waits on `pr.conflicted`, says so in `does` (block file; grants the new outcome and wait) |
| 6 | `plugins/factory/sdlc/flows/feature-delivery.json` | Modify | `checks` routes `conflict` to `sync` (flow file) |
| 7 | `plugins/factory/sdlc/flows/quick-change.json` | Modify | `checks` routes `conflict` to `sync` (flow file) |
| 8 | `plugins/factory/sdlc/processes/upgrade.json` | Modify | `checks` routes `conflict` back to `upgrade` (process file) |
| 9 | `plugins/factory/sdlc/processes/skills-review.json` | Modify | `checks` routes `conflict` back to `apply` (process file) |
| 9a | `plugins/factory/sdlc/flows/design-to-main.json` | Modify | its patch gives `checks` `exits` `merged` → `queue`, `conflict` → `design`, and `landed` `conflict` → `design` (flow file; review; `landed` found by the conformance test) |
| 10 | `docs/factory-sdlc.md` | Modify | the `factory:ci-checks` row and the checks paragraph name the `conflict` end and the new wait |
| 10a | `docs/designs/engine.md` | Modify | the pinning paragraph says a waiting step keeps its build's events and command across a deploy, freed only by an event it waits for (review: the lasting fact, in place of a rollout note) |
| 11 | `tests/test_merge.py` | Modify | git says conflict fails with `conflict` whatever the forge's flag; the binding fills `base_sha`; git not asked ends 75; a conflict that appears during the wait ends it |
| 12 | `tests/test_delivery_flow.py` | Modify | test 10's `conflict` half moves to the conformance test (row 16), which holds it with one exception named with its reason (release-notes' `landed`, task 844); test 10 keeps the `merged` route |
| 13 | `tests/test_pr_events.py` | Modify | the `pr.conflicted` event the reader builds holds the match a waiting checks step records |
| 14 | `tests/test_retry_rule.py` | Modify | a `conflict` routed back to an agent step is bounded by the existing same-cause guard: the same word a second time asks a person |
| 15 | `engine/tests/test_flow_engine.py` | Modify | the engine wakes a step waiting on `pr.conflicted` by its own matching; a flow that does not route `conflict` never goes on as passed |
| 16 | `tests/test_script_outcomes.py` | Modify | the consumer-patch tests (d) and (f): `sync` stays while `checks` routes `conflict` to it, and leaves the plan only when no step routes to it (found in the build: CI); `ConflictCatchesUp`, the conformance test: every shipped step whose block reports `conflict` routes it to an agent step `flow.catches_up` holds for (merge bar); design-to-main's `landed` test routes `conflict` |
| 17 | `plugins/factory/sfactory/sdlc.py` | Modify | `side_pruned` drops a route a replacing block cannot take whatever its target in a flow the factory ships (`shipped`), with the same warning; a project's own flow keeps the refusal (the person's answer) |
| 18 | `plugins/factory/sfactory/callflow.py` | Modify | `expand` tells `side_pruned` whether the flow is the factory's own (`project.factory_flows`) |
| 20 | `tests/test_sdlc.py` | Modify | a shipped flow drops `design-to-main`'s `conflict` routes for a replaced `factory:ci-checks` and `factory:landed` that do not report it, with a warning; the project's own flow is still refused; `ResolveMerge`: the block's default `after` is the project's gate (`factory verify --no-tiers`), `support-sync`'s `resolve` sets `after: []` before its own `verify`, and the resolver skill says "Run no tests: the project's gate runs on the merge after you, then the flow's checks (CI once it is pushed), and a failure is sent back with its output" (`test_the_resolver_leaves_the_tests_to_the_gate_after_it`); a flow that names the old `factory:support-resolve` is refused by `sdlc check` (`test_a_flow_that_names_the_old_block_is_told_by_check`) |
| 21 | `plugins/factory/sdlc/blocks/resolve-merge.toml` | Create | the shared resolve block under its new name (it replaces `support-resolve.toml`): runs in sessions too: the one block of every shipped merge-and-resolve step (`feature-delivery`, `quick-change` `sync`, `support-sync` `resolve`), whose per-flow prompt copies go (review's bar); its default `after` is the project's gate with no tiers, `factory verify --no-tiers` (no design check); named for what it is, no alias (the person's answer at the merge) |
| 21a | `plugins/factory/sdlc/blocks/support-resolve.toml` | Delete | its old name, with no alias: `sdlc check` refuses a flow that still names `factory:support-resolve` (the person's answer at the merge) |
| 22 | `plugins/factory/skills/resolve-merge/SKILL.md` | Create | the resolver skill under its new name (it replaces `skills/support-resolve/SKILL.md`): says it for any flow: the factory merged and left the merge open, what sent the run there is in the prompt's paragraph, no merge open means nothing to resolve, the project's gate and the flow's later checks judge the merge; department `engineering` (review's bar; the person's answer at the merge) |
| 22d | `plugins/factory/skills/support-resolve/SKILL.md` | Delete | its old name (the person's answer at the merge) |
| 22a1 | `plugins/factory/evals/resolve-merge-opposite-intents-is-blocked/case.yaml` | Create | the skill's eval case moves with it (it replaces `support-resolve-opposite-intents-is-blocked`): its name, its `skill:` tag and the command it calls (the person's answer at the merge) |
| 22a2 | `plugins/factory/evals/resolve-merge-opposite-intents-is-blocked/prompt.md` | Create | the skill's eval case moves with it (it replaces `support-resolve-opposite-intents-is-blocked`): its name, its `skill:` tag and the command it calls (the person's answer at the merge) |
| 22a3 | `plugins/factory/evals/resolve-merge-opposite-intents-is-blocked/scaffold.sh` | Create | moved with the case, unchanged (the person's answer at the merge) |
| 22a4 | `plugins/factory/evals/resolve-merge-opposite-intents-is-blocked/graders/names-file.md` | Create | moved with the case, unchanged (the person's answer at the merge) |
| 22a5 | `plugins/factory/evals/resolve-merge-opposite-intents-is-blocked/graders/no-edit.md` | Create | moved with the case, unchanged (the person's answer at the merge) |
| 22a6 | `plugins/factory/evals/resolve-merge-opposite-intents-is-blocked/graders/result-blocked.md` | Create | moved with the case, unchanged (the person's answer at the merge) |
| 22e1 | `plugins/factory/evals/support-resolve-opposite-intents-is-blocked/case.yaml` | Delete | the case's old folder (the person's answer at the merge) |
| 22e2 | `plugins/factory/evals/support-resolve-opposite-intents-is-blocked/prompt.md` | Delete | the case's old folder (the person's answer at the merge) |
| 22e3 | `plugins/factory/evals/support-resolve-opposite-intents-is-blocked/scaffold.sh` | Delete | the case's old folder (the person's answer at the merge) |
| 22e4 | `plugins/factory/evals/support-resolve-opposite-intents-is-blocked/graders/names-file.md` | Delete | the case's old folder (the person's answer at the merge) |
| 22e5 | `plugins/factory/evals/support-resolve-opposite-intents-is-blocked/graders/no-edit.md` | Delete | the case's old folder (the person's answer at the merge) |
| 22e6 | `plugins/factory/evals/support-resolve-opposite-intents-is-blocked/graders/result-blocked.md` | Delete | the case's old folder (the person's answer at the merge) |
| 22b | `plugins/factory/sdlc/flows/support-sync.json` | Modify | `resolve` names `factory:resolve-merge` and sets `after: []`: its own `verify` step after it is the gate (a clean merge goes there too), so the merge is checked once (the person's answer at the merge) |
| 22c | `engine/tests/test_support.py` | Modify | its stand-in agent knows the resolver by its new skill name |
| 22f | `engine/tests/test_scenarios.py` | Modify | its stand-in agent knows every flow's sync by the resolver's skill (`resolve-merge`), not by a per-flow prompt |
| 23 | `tests/test_suite_rule.py` | Modify | its sample of a flow step's text is `gate`'s: `sync` no longer carries a prompt of its own (review's bar) |

## Technical Design

Root cause: `ci-checks` treats "no checks" as "CI has not started yet" always. For a conflicting head it is "CI
never will". The block already has the generic place for "a head CI can never judge" (docs-only, closed, no CI
configured, all in `check_once`); a conflict is one more case there, reported the way `landed` reports its `conflict`
(exit 1 plus the word, which the flow's `exits` routes; `flow.cause` makes a declared, routed word the failed row's
cause, and an unrouted one is `change`, which `on_fail` takes).

**Git decides, alone.** The forge's `mergeable` is computed lazily (GitHub answers null/UNKNOWN until it has, and a
conflicting pull request reads UNKNOWN for long stretches: #805, #809 and #811 on 28 Dec), so a rule that needs the
forge to say CONFLICTING keeps the wait this task ends. A gating system never asks the forge whether a change merges:
Zuul merges it onto the branch tip itself on entering a pipeline and reports MERGE_CONFLICT with no jobs run. The factory
already holds the fact that way: the lane builds the candidate with git (`merge/gitrepo.py` `conflicts`/`build`) and
`events.git_conflicts` asks git. `check_once` asks that same read; the forge's flag is not read at all (the event reader
may use it to ask sooner; the step needs no such reason). `PlainGit.conflicts` fetches the base and the head commits
before it merges, so the facts are brought here first.

Flow of one read in `check_once`: merged/closed/passed as today; then, when the head has no checks (`State.NONE`) and CI
is configured (the existing probe; no CI, or docs-only, passes as today before this):

| git's answer (`conflicts(base_sha, head)`) | The step |
|---|---|
| `True` (the merge has conflicts) | fails with the word `conflict`: exit 1, no CI run waited for |
| `False` (clean, or merely behind) | waits as today: CI will run |
| `None` (git could not be asked) | says why and exits 75 (`TEMPFAIL`): the flow runs the step again by its existing rule (`transient_exits`), never the work before it; every face shows it as `check.unavailable` (`endingsources.py`) |

`None` comes from `events.git_conflicts` catching `GitError`, and from an empty `base_sha`: the head or the base is not
in the clone after the fetch (the remote no longer holds the commit: a force-push since the forge was read; a base
moved and the old commit pruned), the fetch fails (network, remote refused, timeout), the checkout is no git repo or has
no `origin`, or git lacks `merge-tree --write-tree`; and the forge gave no `baseRefOid`. The fetch is first, so these
are rare; none is waited on silently.

A head with checks already (CI ran before main moved) is judged by them as today; the lane puts a conflict out after.
A conflict that appears during the wait fires `pr.conflicted` (the event reader asks git too), which wakes the step; its
read then asks git and finds the conflict.

**The wake is the engine's own matching.** The engine wakes a step by `runlog.Wait.wakes`: the event's name is one of
the `events` the step recorded when it began to wait (the block's `waits`) and its data holds the `match` the command
wrote (`{"branch": ...}`, `merge/cli.py` `waits`). `pr.conflicted`'s data (`events.read`) carries `pr`, `branch`, `head`,
`url`, so `branch` matches. Adding `pr.conflicted` to the block's `waits` is all the engine needs; tests 6 and 7 prove it
end to end and on the real event's shape.

**Flows that do not route `conflict`.** The step fails with the word, so an unrouted `conflict` is a plain failure
(`flow.cause` gives `change`) and goes where the step's failures go (`on_fail`): never on to the lane as if CI had
passed (test 8). A routed one is a failed row with the word as its cause, which is also what makes the factory merge
the default branch into the route's agent step first and tell it why (`flow.catches_up`, `_reasons`); a passing word
would do neither.

**`upgrade` and `skills-review`** route `conflict` back to their work step, and `design-to-main` (which skips `sync`,
taking the inherited route with it) to `design`. Those steps do not start from a fresh branch: they resolve the
conflict the factory's catch-up merge leaves in their worktree (`outputs.catch_up`, before the first agent step after a
failure), as `sync` does, and are told so; their skills merge nothing themselves: the factory merges and commits,
the agent resolves only what the merge leaves (`flow.feedback`; `ConflictCatchesUp` holds `flow.catches_up` for them). That is a return the existing guard
bounds (`flow._failed_again`, which keeps a routed word as the step's cause): the same word a second time asks a person,
so no new limit is added (test 9).

**Rollout: runs already waiting.** A run is pinned to the flow and the build it started on (docs/designs/engine.md §6:
`flow_start` pins the flow's commit, every step of the engine runs under `FACTORY_CODE` of its own build,
`plugins/factory/launch`). So a deploy changes neither the `factory pr checks` such a run runs, nor its `exits`, nor the
`events` its wait recorded (no `pr.conflicted` in them); the engine has no rule that reads a waiting step again on a deploy
(`tell_waiters` tells only runs held for the spend switch or for a place), and any wake would run the old build's check,
which waits again. Stop and start is not the way: `runlog.resumable` resumes only a failed or interrupted run, and a run
a person stopped starts anew from its first step, redoing its design and build. Such a run is freed by the events its wait
already listens to: main is merged into its branch (the merge the sync step makes) and pushed, the forge then starts CI,
and `ci.branch_passed` or `ci.branch_failed` wakes the old wait. That is done for the runs of tasks 783 and 786 outside
this change; the docs say how such a run is freed.

**The forge's flag.** The step never reads it. The event reader's `pr.conflicted` (`events._pr_state`) still needs the
forge to say CONFLICTING before it asks git, so that wake is only an early one and the step's own read decides. The
stale-base risk stays bounded as designed: the lane's own git build catches a conflict that appears later.

| Decision | Choice | Rationale |
|---|---|---|
| Who decides the conflict | git alone, asked when the head has no checks and CI is configured | The forge's flag is lazy (UNKNOWN while it conflicts); a gate asks git, as the lane and `events.git_conflicts` do; one owner of the rule |
| Git cannot be asked | exit 75 with the reason | The same silent wait with another cause is not allowed; 75 is how the block ends when the world gets in the way |
| Where it is decided | `check_once`, only when no checks exist | Only then can CI never judge; a head with checks keeps today's behaviour and the lane's conflict handling |
| `conflicts` parameter | required, no default | A default that answers "no conflict" or "not known" would be a guess; tests pass a fake |
| How the step reports it | exit 1 with the word `conflict` | As `landed` reports its `conflict`: a routed word goes to its `exits` target ahead of `on_fail`, and the failed row is what brings the default branch into that step first; unrouted, `on_fail` takes it, so CI never judged is never passed |
| Flows with no `sync` step | route to the agent step the factory merges main into first (`upgrade`, `apply`, `design`) | No sync step exists there; the catch-up merge leaves the conflict for that step; the same-cause guard bounds a repeat |
| Runs already waiting | merge main into the branch and push | Pinned runs keep their old build; CI on the merged head wakes the wait they hold, while stop and start would redo the run from its first step |
| "sdlc check holds every flow to route it" | a test over every shipped `ci-checks` step | `sdlc check` already refuses an `exits` word the block does not declare; a rule that every block outcome be routed would refuse optional outcomes elsewhere (`landed`'s unrouted `rules`), a wider change than this bug |

Agent steps: none added. The `sync` agent step keeps its one judgment, resolving the conflict, on the one block every
shipped merge-and-resolve step runs (`factory:resolve-merge`, review's bar); detection and routing are code.

### Code Examples

```python
# plugins/factory/sfactory/merge/model.py  (PullRequest: one field added after `merge_commit`)
@dataclass(frozen=True)
class PullRequest:
    number: int
    title: str = ""
    url: str = ""
    state: str = "OPEN"
    draft: bool = False
    head: str = ""  # the commit the checks below are about
    base: str = ""  # the branch it lands on
    branch: str = ""
    body: str = ""
    author: str = ""
    labels: tuple[str, ...] = ()
    cross_repo: bool = False  # from a fork: its branch is not ours to read or delete
    merge_commit: str = ""  # merged: the commit the forge says it merged as (on its base)
    base_sha: str = ""  # the commit its base branch is at, which a conflict is asked against ("" when the forge gave none)
    updated: float = 0.0  # epoch seconds
    checks: tuple[Check, ...] = ()
```

```python
# plugins/factory/sfactory/merge/github.py  (PR_FIELDS and pull_request: the whole of each)
PR_FIELDS = ("number,title,url,state,isDraft,isCrossRepository,headRefName,headRefOid,baseRefName,baseRefOid,body,"
             "author,labels,statusCheckRollup,updatedAt,mergeCommit")
```
```python
    def pull_request(self, number: int) -> PullRequest:
        raw = self._run("pr", "view", str(number), "--json", PR_FIELDS)
        if not isinstance(raw, dict):
            raise ForgeError(f"no pull request #{number}")
        return PullRequest(
            number=raw["number"], title=raw.get("title", ""), url=raw.get("url", ""), state=raw.get("state", "OPEN"),
            draft=bool(raw.get("isDraft")),
            head=raw.get("headRefOid", ""), base=raw.get("baseRefName", ""), branch=raw.get("headRefName", ""),
            body=raw.get("body") or "", author=(raw.get("author") or {}).get("login", ""),
            labels=tuple(label.get("name", "") for label in raw.get("labels") or []),
            cross_repo=bool(raw.get("isCrossRepository")), updated=_epoch(raw.get("updatedAt", "")),
            merge_commit=(raw.get("mergeCommit") or {}).get("oid", ""), base_sha=raw.get("baseRefOid", ""),
            checks=tuple(_check(c) for c in raw.get("statusCheckRollup") or [] if c.get("name")))
```

```python
# plugins/factory/sfactory/merge/checks.py  (constants beside MERGED_WORD; the words and their sentences, one owner)
MERGED_WORD = "merged"  # the step's outcome for a pull request the person merged (blocks/ci-checks.toml `outcomes`)
CONFLICT_WORD = "conflict"  # its outcome for a head that conflicts with its base: CI never runs on one
ENDS = {MERGED_WORD: "is merged", CONFLICT_WORD: "conflicts with its base, so CI never runs on it"}
```
```python
# plugins/factory/sfactory/merge/checks.py  (imports: add `from ..events import Conflicts`; check_once: the signature and
# the `if seen.state is State.NONE:` block, whole; the rest of the function is unchanged)
def check_once(forge: Forge, number: int, policy: Policy, say: Say, log: Callable[[str], str], conflicts: Conflicts,
               hold: Callable[[str], tuple[bool, str] | None] = lambda head: None,
               passed: Callable[[Reading], None] = lambda seen: None, out: Path | None = None,
               configured: Callable[[], bool] = lambda: True,
               failed_on: Callable[[str], None] = lambda head: None,
               outcome: Callable[[str], None] = lambda word: None) -> tuple[int | None, str, str]:
    ...
    if seen.state is State.NONE:
        try:
            runs = configured()
        except Exception as e:  # noqa: BLE001 — whatever the CI system's read raises: said, the world's
            say(f"NOT KNOWN #{number}: whether CI runs here could not be read ({e}) (exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, pr.branch, pr.url
        if not runs:
            if policy.gate_check:
                say(f"NO CI #{number}: no CI is configured here, so '{policy.gate_check}' ([ci] gate) can never pass")
                return 1, pr.branch, pr.url
            say(f"CHECKS #{number}: no CI is configured here: nothing to wait for")
            passed(Reading(State.PASSED, "no CI configured", seen.head))
            return 0, pr.branch, pr.url
        merges = conflicts(pr.base_sha, pr.head) if pr.base_sha else None  # git's word, never the forge's flag
        if merges is None:
            say(f"NOT KNOWN #{number}: git could not be asked whether {short(pr.head)} conflicts with {pr.base} "
                f"(the head or the base is not in this clone after a fetch, or git failed) (exit {TEMPFAIL}: run it again)")
            return TEMPFAIL, pr.branch, pr.url
        if merges:
            say(f"CONFLICT #{number}: it {ENDS[CONFLICT_WORD]}: resolve it with {pr.base}")
            outcome(CONFLICT_WORD)
            return 1, pr.branch, pr.url
    asked = _asked(out)
```
(The docstring's 1 case gains: "a head with no checks that git says conflicts with its base (`outcome(CONFLICT_WORD)`),
which its flow routes, or else `on_fail` takes"; the 75 case gains "git could not be asked that".)

```python
# plugins/factory/sfactory/merge/cli.py  (in main, the `checks` action: `merged` becomes `ended`; git answers conflicts)
        def ended(word: str) -> None:  # a flow step routes on the word (its `exits`): merged to the landing, conflict to the step that resolves it
            if result := os.environ.get("FACTORY_RESULT"):
                Path(result).write_text(json.dumps({"summary": f"#{args.number} {head_checks.ENDS[word]}",
                                                    "outcome": word}))

        code, branch, url = head_checks.check_once(forge, args.number, pol, print, ci_log(cfg), git_conflicts(cfg.root),
                                                   hold, lambda seen: head_checks.keep(out, seen, args.number), out,
                                                   ci_configured(cfg), failed_on, ended)
```
with `from ..events import git_conflicts` added to the imports of `cli.py` (the build checks `events` does not import
`merge.cli`; `git_conflicts` imports `merge.gitrepo` lazily). `checks.py` imports `Conflicts` from `..events` the same way;
if that creates a cycle the build moves the `Conflicts` alias to `merge/model.py` and imports it in both, in the same change.

```toml
# plugins/factory/sdlc/blocks/ci-checks.toml  (outcomes and waits; `does` gains the sentences below)
outcomes = ["merged", "conflict"]
waits = ["ci.branch_passed", "ci.branch_failed", "pr.merged", "pr.closed", "pr.conflicted"]
```
In `does`: replace "Holds, reviews and conflicts are the merge gate's, not this step's." with "A head that conflicts with
its base (git says so, never the forge's flag) gets no CI from the forge, so with no checks on it the step fails with
the word `conflict`, which its flow routes to the step that resolves it (the factory merges the default branch in before
that step), and a flow that does not route it sends it where its failures go (`on_fail`), never on as passed; when git
cannot be asked it exits 75, so the flow runs the step again. A conflict that appears while it waits (`pr.conflicted`) ends it too. Holds and reviews are
the merge gate's, not this step's.", and add `pr.conflicted` to the `waits` list it quotes.

```json
// plugins/factory/sdlc/flows/feature-delivery.json  and  plugins/factory/sdlc/flows/quick-change.json  (step "checks": exits)
      "exits": {
        "merged": "queue",
        "conflict": "sync"
      }
```
```json
// plugins/factory/sdlc/processes/upgrade.json  (step "checks": exits)
      "exits": {
        "merged": "end",
        "conflict": "upgrade"
      }
```
```json
// plugins/factory/sdlc/processes/skills-review.json  (step "checks": exits)
      "exits": {
        "merged": "end",
        "conflict": "apply"
      }
```
```json
// plugins/factory/sdlc/flows/design-to-main.json  (patch.set "checks": `set` replaces `exits` whole, before skip drops routes to `sync`)
      "checks": {
        "on_fail": {"back_to": "design"},
        "exits": {"merged": "queue", "conflict": "design"}
      },
      "landed": {
        "on_fail": {"back_to": "design"},
        "exits": {"conflict": "design", "rollout": "end"}
      }
```

```python
# engine/tests/test_flow_engine.py  (a new class beside the test that wakes a step on `pr.merged`, reusing EngineCase and `light`)
class ConflictWaitTest(EngineCase):
    """A checks step waiting as `ci-checks` does (events it recorded, a match on its branch) is woken by the engine's own
    matching of a `pr.conflicted` event, reads anew and fails with `conflict`, which its route takes to the step that
    resolves it; a flow that does not route the word never goes on as passed: its failure rule takes it."""

    BRANCH = "factory/flow-demo/demo-1"
    EVENT = {"pr": "7", "branch": BRANCH, "head": "h1", "url": "https://forge.example/pull/7"}  # events.read's shape

    def checks(self, route: dict[str, str]) -> dict[str, str]:
        wait = json.dumps({"summary": "#7 waits", "waits": {"branch": self.BRANCH}})
        word = json.dumps({"summary": "#7 conflicts", "outcome": "conflict"})
        script = f"if test -e {self.base}/conflict; then echo '{word}' > \"$FACTORY_RESULT\"; exit 1; else echo '{wait}' > \"$FACTORY_RESULT\"; fi"
        block = light(script) + 'waits = ["ci.branch_passed", "pr.merged", "pr.conflicted"]\noutcomes = ["conflict"]\n'
        step = {"id": "checks", "block": "repo:checks", **({"exits": route} if route else {})}
        return {".factory/blocks/checks.toml": block, ".factory/blocks/note.toml": light("true"),
                ".factory/processes/delivery.json": json.dumps({
                    "name": "Delivery", "runs_in": ["engine"], "triggers": [{"manual": True}],
                    "steps": [step, {"id": "next", "block": "repo:note"}, {"id": "sync", "block": "repo:note"}]})}

    async def wake(self, data):
        await flow_acts.emit(self.client, self.settings, EmitInput(event="pr.conflicted", repo=str(self.repo), data=data,
                                                                   id=f"pr.conflicted:#7:{data['head']}:b1"))

    async def test_a_pr_conflicted_event_wakes_the_waiting_step_which_reads_anew_and_routes_conflict(self):
        self.commit(self.checks({"conflict": "sync"}))
        async with self.worker:
            await self.current()
            started = await ops.run_flow(self.client, self.settings, str(self.repo), "delivery")
            await self.until(lambda: any(r.held == "event" for r in runlog.open_runs()), "the step waits")
            await self.wake({**self.EVENT, "branch": "factory/another"})  # another branch's conflict: no match, no wake
            (self.base / "conflict").touch()  # git now says it conflicts: what the step's next read finds
            await self.wake(self.EVENT)
            res = await self.result(started)
            woke = await ops.run_woke(self.client, res["run_id"])
        run = runlog.get(res["run_id"])
        self.assertEqual([(s.step, s.result, s.cause) for s in run.steps], [("checks", "failed", "conflict"), ("sync", "ok", "")])
        self.assertEqual([row["name"] for row in woke], ["pr.conflicted"])  # one wake: the other branch's woke nothing

    async def test_a_flow_that_does_not_route_conflict_never_goes_on_as_passed(self):
        (self.base / "conflict").touch()
        self.commit(self.checks({}))
        async with self.worker:
            await self.current()
            res = await self.result(await ops.run_flow(self.client, self.settings, str(self.repo), "delivery"))
        run = runlog.get(res["run_id"])
        self.assertEqual(res["state"], "failed")  # no route and no `on_fail`: the failure stops the run
        self.assertEqual([(s.step, s.result, s.cause) for s in run.steps], [("checks", "failed", runlog.CHANGE)])
```

## Principles

- principles.reuse: `events.git_conflicts` for the decision (git, as the lane's `conflicts`/`build`), the `merged` outcome path for the report, `TEMPFAIL`/`transient_exits` for git not asked, `pr.conflicted` and `Wait.wakes` for the wake, the landing's `conflict`→`sync` route, `flow._no_progress` for a repeat, the wait's own CI events for a pinned run; the forge's `mergeable` flag was weighed and rejected (lazy).
- principles.a-flow: the route is each flow's `exits`; detection is `factory pr checks` run by the step; no engine special path.
- principles.generic: names no project; `ci-checks` holds for every project and forge through `PullRequest.base_sha` and git.
- principles.root-cause: root cause is "no checks means not yet" even when CI can never start; the class (a head CI can never judge) gains its missing member in the one place that decides it, decided by git, the one fact that does not lag.
- principles.simple: one field, one git question, one outcome word, four routes; the forge flag, the `mergeable` field and any new event, setting or check are not added.
- principles.prior-art: Zuul merges the change onto the branch tip itself and reports MERGE_CONFLICT with no jobs run, never asking the forge; GitHub documents that `pull_request` workflows do not run on conflicting PRs; the landing wait here already puts a conflict out.
- principles.scales: a flow using the block adds one `exits` entry; the shipped-flow test finds any that omit it; one that omits it fails to its `on_fail`, never on.
- principles.a-setting: none: no tunable value; the wait stays event-driven.
- principles.one-owner: the conflict rule stays in `events.git_conflicts`/`PlainGit.conflicts`; outcome words and sentences in `checks.ENDS`; the wake in `Wait.wakes`.
- principles.one-pattern: no page.
- principles.decision-first: no report; the step's summary and its 75 line say what ended it and why.
- principles.no-magic-values: no timer, poll or guessed default: the decision is git's answer, the wake is the `pr.conflicted` event, and `conflicts` has no default; the 75 says why git was not asked.
- principles.code-over-agent: detection and routing are code; only the existing `sync` agent step resolves the merge.

## Constraints & Verification

- Names: `CONFLICT_WORD`, `ENDS` in `merge/checks.py`; `PullRequest.base_sha`; no new files.
- `git_conflicts` is imported, not copied; `check_once` takes `conflicts` as a required parameter so its tests need no git.
- Cases: git `True` → `conflict` whatever the forge's flag; git `False` → waits; git `None` or no `base_sha` → 75 with the reason, never a silent wait; head has checks → judged by them; no CI configured or docs-only → passes as today (before git is asked); merged or closed → as today.
- Do not read the forge's `mergeable` or `mergeStateStatus` in the step; do not report `conflict` as a pass (an unrouted pass would go on with no CI); do not add a `sync` step to `upgrade` or `skills-review`; do not add a limit to the `upgrade`/`skills-review` return.
- The `pr.conflicted` event is only raised for factory branches (`events.FACTORY_HEADS`), which are the branches these steps run on.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | git says conflict fails with `conflict` whatever the forge's flag | `tests/test_merge.py` (`ChecksTests`) | unit | no checks, `conflicts` True: exit 1, outcome `conflict`, no re-run asked; the PR carries no `mergeable` fact at all |
| 1a | the forge binding fills `base_sha` | `tests/test_merge.py` (`GitHubTests`) | unit | `baseRefOid` is asked for and read into `base_sha`; a reply without it gives `""` (review) |
| 2 | a conflict that appears during the wait ends it | `tests/test_merge.py` | unit | first read `conflicts` False waits (None); the next read True fails with `conflict`, via `run_checks` |
| 3 | git `False` keeps waiting; a head with checks is judged by them and git is not asked | `tests/test_merge.py` | unit | `conflicts` raises if called for a head with checks |
| 4 | git not asked ends 75 with the reason | `tests/test_merge.py` | unit | `conflicts` None, and an empty `base_sha`: exit 75, the line names the head, the base and "exit 75" |
| 5 | `factory pr checks` writes the `conflict` outcome | `tests/test_merge.py` (CLI, like the `merged` test) | unit | `FACTORY_RESULT` holds outcome `conflict`; the CLI's git read is the real `git_conflicts` against a temp repo with a conflicting branch |
| 6 | the real `pr.conflicted` event holds a waiting checks step's match | `tests/test_pr_events.py` | unit | `events.read` on a conflicting factory PR: its data satisfies `runlog.Wait(("ci.branch_passed", "pr.conflicted"), {"branch": b}).wakes`; another branch's does not |
| 7 | the engine wakes a step waiting on `pr.conflicted` by its own matching | `engine/tests/test_flow_engine.py` (`ConflictWaitTest`) | integration (Temporal test env) | the step waits; an event for another branch wakes nothing; the event for its branch wakes it, it reads anew, fails with `conflict` and the run goes to `sync`; `run_woke` shows the one wake |
| 8 | a flow that does not route `conflict` never goes on as passed | `engine/tests/test_flow_engine.py` (`ConflictWaitTest`) | integration | the step fails with the word and no `exits` or `on_fail`: cause `change`, the run ends failed, `next` never runs |
| 9 | a `conflict` routed back to an agent step is bounded, and that step gets main merged in first | `tests/test_retry_rule.py`; `tests/test_script_outcomes.py` (`ConflictCatchesUp`) | unit | step `checks` fails with cause `conflict`, routed to `build` (not `on_fail`), which is told why; the same word again asks a person (`AGAIN`) and runs no third time unasked. `ConflictCatchesUp`: over every shipped flow and process, every step whose block declares `conflict` routes it to an agent step for which `flow.catches_up` is True on an engine run whose last row is that step failed with `conflict`, on first entry (a side `sync`) and on re-entry (`upgrade`, `apply`, `design`); a flow routing it nowhere or to a script step fails it |
| 10 | every shipped `ci-checks` step routes `conflict` | `tests/test_script_outcomes.py` (`ConflictCatchesUp`) | unit | held by the conformance test of test 9, for every block that reports the word (`ci-checks`, `landed`, `support-merge`), with one exception named with its reason (`release-notes`' `landed`, task 844), which fails once it is no longer needed; `tests/test_delivery_flow.py` keeps the `merged` route |
| 11 | after a resolve step the lane is never reached without a yes bound to the head | `tests/test_script_outcomes.py` (`LandsUnseen`) | unit | `lands_unseen` over every shipped flow, and on a fixture flow (`make_project`): straight to the lane, to an approval that does not bind the head, and to its approval with `binds` dropped are each reported |

Reuse `FakeForge`, `pr()`, `run_checks` (gains `conflicts` and `outcome` keywords, `conflicts` defaulting to
`lambda base, head: False` in the helper only; the direct call near line 305 passes one), `run_cli` in
`tests/test_merge.py`; `EngineCase`, `light`, `self.commit`, `self.until`, `ops.run_woke` in
`engine/tests/test_flow_engine.py`; `sdlc check` (the existing flow check test run) proves the block declares
`conflict` for the new `exits`.

## Implementation Checklist

1. Add `base_sha` to `PullRequest` in `plugins/factory/sfactory/merge/model.py`.
2. Request `baseRefOid` and fill `base_sha` in `plugins/factory/sfactory/merge/github.py`.
3. Add `CONFLICT_WORD`, `ENDS`, the required `conflicts` parameter and the git-asked end (conflict fails with the word, or 75) to `check_once` in `plugins/factory/sfactory/merge/checks.py`.
4. Pass `git_conflicts(cfg.root)` and write the outcome word in `plugins/factory/sfactory/merge/cli.py`.
5. Declare the outcome and the wait in `plugins/factory/sdlc/blocks/ci-checks.toml`.
6. Route `conflict` to `sync` in `plugins/factory/sdlc/flows/feature-delivery.json`.
7. Route `conflict` to `sync` in `plugins/factory/sdlc/flows/quick-change.json`.
8. Route `conflict` to `upgrade` in `plugins/factory/sdlc/processes/upgrade.json`.
9. Route `conflict` to `apply` in `plugins/factory/sdlc/processes/skills-review.json`, and to `design` in `plugins/factory/sdlc/flows/design-to-main.json`'s patch.
10. Update the `factory:ci-checks` row and the checks paragraph in `docs/factory-sdlc.md`: the `conflict` end (git's word, 75 when git cannot be asked), the new wait, and that the forge's flag only wakes early and the step's own read decides; `docs/designs/engine.md`'s pinning paragraph says a waiting step is freed only by an event it already waits for (a `ci-checks` wait: CI once main is merged into its branch).
11. Add tests 1 to 5 (and 1a) to `tests/test_merge.py`, and say in `Forge.pull_request` (`plugins/factory/sfactory/merge/forge.py`) that it fills `base_sha`.
12. Add test 6 to `tests/test_pr_events.py`.
13. Add tests 7 and 8 (`ConflictWaitTest`) to `engine/tests/test_flow_engine.py`.
14. Add test 9 to `tests/test_retry_rule.py`.
15. Add test 10 to `tests/test_delivery_flow.py`.
16. Run the tests named in Testing Approach (`python3 -m unittest tests.test_merge tests.test_pr_events tests.test_retry_rule tests.test_delivery_flow tests.test_sdlc`, and in the engine virtualenv `(cd engine && python -m unittest tests.test_flow_engine.ConflictWaitTest)`) and fix what they report.
17. Drop a route a replacing block cannot take in a shipped flow, whatever its target, in `plugins/factory/sfactory/sdlc.py` (`side_pruned`) and `plugins/factory/sfactory/callflow.py`, with its test in `tests/test_sdlc.py`.
18. Leave `release-notes`' `landed` `conflict` unrouted (task 844 makes the entry again on current main), named as the conformance test's one exception; rename the resolve block, skill and eval case to `resolve-merge` and give the block the project's gate as its default `after`.
19. Add `ConflictCatchesUp` to `tests/test_script_outcomes.py` over every shipped flow and starter, with one exception named with its reason (release-notes' `landed`, task 844), and run it with the tests of items 16 and 17.

## Acceptance Criteria

- [x] `merge/checks.py` `check_once` returns exit 1 with the word `conflict` for a head with no checks that git says conflicts, whatever the forge's flag; the step reads no `mergeable` fact; the GitHub binding fills `base_sha` (tests 1, 1a, 5).
- [x] When git cannot be asked (`conflicts` None, or no `base_sha`) it returns 75 with a line naming why; it never waits silently (test 4).
- [x] A conflict that appears while the step waits fails it with `conflict` on the next read (test 2); a head with checks never asks git (test 3).
- [x] A `pr.conflicted` event for the waiting step's branch wakes it through the engine's own matching, an event for another branch does not, and the real event's data holds the match (tests 6, 7).
- [x] `ci-checks.toml` declares `outcomes = ["merged", "conflict"]` and waits on `pr.conflicted`; `factory sdlc check` passes.
- [x] Every shipped step using `factory:ci-checks` routes `conflict` to an agent step of its flow, `design-to-main` included (test 10, `ConflictCatchesUp`); a flow that does not route it never goes on as passed: its `on_fail` takes it (test 8).
- [x] `upgrade`, `skills-review` and `design-to-main` route `conflict` to their work step, which the factory merges main into first and tells why (`tests/test_script_outcomes.py` `ConflictCatchesUp`: `flow.catches_up` for every shipped step its `conflict` routes to, first entry and re-entry), and the same word a second time asks a person through the existing same-cause guard; no new limit exists (test 9).
- [x] `docs/factory-sdlc.md` names the `conflict` end, git's word, the 75 and the new wait.

## Open Questions

- [x] Where `upgrade` and `skills-review` (no `sync` step) route `conflict`. Decided: back to their work step (`upgrade`, `apply`). Corrected after review: those steps do not rebuild from a fresh branch; they resolve the conflict the factory's catch-up merge leaves in their worktree, which happens because the step now fails with the word (below); the same-cause guard bounds a repeat.
- [x] Whether `sdlc check` should itself refuse a step that leaves a block outcome unrouted. Decided: not in this fix (test 10 holds the shipped flows; test 8 holds what an unrouted flow does); a generic rule would also touch `landed`'s optional outcomes and project flows, so file it separately if wanted.
- [x] Whether the engine matches `pr.conflicted` to the waiting step like `pr.merged`. Decided: yes, `Wait.wakes` matches by event name in the recorded `events` and data `match` (`branch`); the block's `waits` is the only change (tests 6, 7).
- [x] Whether the forge's flag should be a condition. Decided: no, git alone; the flag is lazy.
- [x] (found in the build) `design-to-main` skips `sync`, which took the inherited `conflict` route with it, so a conflicting design pull request went on to the merge question with no CI. Decided at the review's bar: its patch routes `conflict` to `design` (Files 9a), and test 10 holds every shipped flow, with one exception named with its reason (release-notes' `landed`, task 844).
- [x] (review's bar) Exit 0 or exit 1 for `conflict`. Decided: exit 1 with the word, as `landed` reports its own `conflict`. The approved design chose exit 0 on the reading that a failure goes to `on_fail`; the code routes a declared, routed word ahead of `on_fail` (`flow.cause`, the router's `last.cause in routes`), so the person's decision (the outcome routed to sync) holds. Exit 1 also makes an unrouted word fail closed, and the failed row is what `flow.catches_up` and `_reasons` need to merge main into `sync` (or the work step) first and tell it why; a passing word gave neither, so `sync` would have started without main merged in.
- [x] (review's bar) Where the note for runs already waiting lives. Decided: the one-off note left the reference doc; it stays in this design's Rollout and the PR body, and the lasting fact (a waiting step keeps its build's events and command across a deploy, and only an event it waits for frees it) is in `docs/designs/engine.md`'s pinning paragraph (Files 10a), which also says how the person's note frees such a run.
- [x] (found in the build: CI red on `test_script_outcomes`) Two consumer-patch tests held that skipping or replacing the landing wait drops `sync`; with `checks` routing `conflict` to it, `sync` stays. Decided: those tests (Files 16) now hold that it stays for `checks` and that the replaced gate loses only its own route, and a new case skips both waits and finds `sync` out.
- [x] (merge bar, round 3) Prove that the step a `conflict` routes to gets main merged in first. Decided: one conformance test, `tests/test_script_outcomes.py` `ConflictCatchesUp`, over every shipped flow and process (the flows and the starters a project copies in) and every block that declares the word (read from the blocks); it replaces test 10's `conflict` half. It holds for `upgrade` and `apply`, so they keep their routes: the factory merges and commits, their agents resolve what the merge leaves.
- [x] (found by the conformance test) Two shipped `landed` steps left `conflict` unrouted: `design-to-main`'s (routing it to `design` made `sdlc check` refuse the shipped flow in a project that replaces `factory:landed` with a block that does not report `conflict`, and its `checks` route had the same gap for a replaced `factory:ci-checks`) and the `release-notes` starter's (no routes, no failure rule, no agent step that resolves a merge). Decided by the person: in a flow the factory ships, a route a replacing block cannot take is dropped whatever its target, with the same warning, and a project's own flow is still refused (Files 17, 18, 20); `release-notes` gets a side `sync` step like feature delivery's, whose `ok` goes back to `open-pr` (Files 19). The conformance test holds every shipped flow; round 6 later took the second part back out, leaving one exception named with its reason (release-notes' `landed`, task 844).
- [x] (review's bar, round 4) The `sync` step `release-notes` gained copied feature delivery's prompt (a third copy, whose sentence "the lane found the branch in conflict" this change made false for the `checks` route), ran `factory:implement-feature` (whose `after` asks for a design the flow never writes), and went on to the lane with no yes to the resolved head (the yes to the notes was not for it). Decided: every shipped merge-and-resolve step runs the existing `factory:support-resolve` (it merges the default branch in first, `merges_main`; its skill resolves only what the merge leaves; it now runs in sessions too and has no `after`), and the per-flow prompts go: `flow.feedback` says what sent the step there (Files 21, 22). `release-notes`' `sync` goes to a side `approve-merge` that always asks and binds the head, then back to `open-pr`; it has no `factory:unasked` (no earlier yes there is to the head). `tests/test_script_outcomes.py` holds it for every shipped flow (`lands_unseen`: no way from a conflict's step reaches `factory:queue` without such a yes) and holds the merge-first check's third failure (`on_fail: continue`). The feature-delivery and quick-change `sync` steps lose their `after` (the design check and the project's gate): the review gate and CI after them judge the merge, as they judge the build.
- [x] (the person, at the merge, round 6) The release-notes `sync` and `approve-merge` are taken back out. Release notes' change is made by code (`factory:add-to-file` writes one changelog entry); an agent that merges and resolves it does code's work (rule 11), and it brought an approval that could not show the resolved file and a `changes` route with nothing to change. The right resolution is to make the entry again on current main: task 844, which covers the apply flows too. So `release-notes.json` is as main has it, and `ConflictCatchesUp` names its `landed` as its one exception, with that reason, and fails if it is no longer needed (Files 19 left the table: the file is not changed). `lands_unseen` stays, held on a fixture flow (Testing 11). The shared resolve block is every flow's merge-and-resolve step, so it carries the project's gate (`factory verify --no-tiers`, no design check) as its default `after`; `support-sync`, whose own `verify` step after it is the gate, sets `after: []` so the merge is checked once (Files 22b). The block, skill and eval case are named `resolve-merge`, department `engineering`, with no alias: a project's flow that names `factory:support-resolve` is refused by `sdlc check` (Files 21, 21a, 22, 22a1-22a6, 22d, 22e1-22e6).
