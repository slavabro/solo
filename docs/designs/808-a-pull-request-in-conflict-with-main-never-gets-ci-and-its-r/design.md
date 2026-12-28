# #808: A pull request in conflict with main never gets CI, and its run's checks step waits on it forever

**Design:** drafting

## Description

GitHub runs no `pull_request` workflow on a pull request that conflicts with its base, so a `factory:ci-checks` step
on one reads "no checks yet" and waits for a CI run that never starts; no time ends the wait and nothing is shown
(seen on #783's run, pull request #805). A conflicting head is a head CI can never judge: the step ends at once with
a `conflict` outcome, the block waits on `pr.conflicted` too, and every shipped flow that uses the block routes
`conflict` to the step that resolves it.

## Files to Create/Modify

| # | File | Action | Description |
|---|---|---|---|
| 1 | `plugins/factory/sfactory/merge/model.py` | Modify | `PullRequest` gains `mergeable` and `base_sha`, the forge's two facts the conflict read needs |
| 2 | `plugins/factory/sfactory/merge/github.py` | Modify | `pull_request` asks for and fills the two new fields |
| 3 | `plugins/factory/sfactory/merge/checks.py` | Modify | a head with no checks that git says conflicts ends the step `conflict`; the outcome words and their sentences live here |
| 4 | `plugins/factory/sfactory/merge/cli.py` | Modify | `factory pr checks` hands `check_once` git's conflict answer and writes the outcome word it reports |
| 5 | `plugins/factory/sdlc/blocks/ci-checks.toml` | Modify | declares the `conflict` outcome, waits on `pr.conflicted`, says so in `does` (block file; grants the new outcome and wait) |
| 6 | `plugins/factory/sdlc/flows/feature-delivery.json` | Modify | `checks` routes `conflict` to `sync` (flow file) |
| 7 | `plugins/factory/sdlc/flows/quick-change.json` | Modify | `checks` routes `conflict` to `sync` (flow file) |
| 8 | `plugins/factory/sdlc/processes/upgrade.json` | Modify | `checks` routes `conflict` back to `upgrade` (process file) |
| 9 | `plugins/factory/sdlc/processes/skills-review.json` | Modify | `checks` routes `conflict` back to `apply` (process file) |
| 10 | `docs/factory-sdlc.md` | Modify | the `factory:ci-checks` row and the checks paragraph name the `conflict` end and the new wait |
| 11 | `tests/test_merge.py` | Modify | conflicting head ends `conflict` with no CI run; a conflict that appears during the wait ends it |
| 12 | `tests/test_delivery_flow.py` | Modify | every shipped step using `factory:ci-checks` routes `conflict` |

## Technical Design

Root cause: `ci-checks` treats "no checks" as "CI has not started yet" always. For a conflicting head it is "CI
never will". The block already has the generic place for "a head CI can never judge" (docs-only, closed, no CI
configured, all in `check_once`); a conflict is one more case there, decided from the facts the forge and git hold, and
reported the way `merged` already is (exit 0 plus an outcome word the flow's `exits` routes).

Reuse (no new mechanism): the conflict decision is `events._pr_state`'s rule (the forge's `mergeable` is
`CONFLICTING`) confirmed by `events.git_conflicts` (git merges base and head; the forge's flag can lag); the outcome
path is `merged`'s (`outcome` callback, `FACTORY_RESULT`); the wake-up is the existing `pr.conflicted` event
(`events.PR_STATES`, already in the catalog and `endings.toml`); the route is the landing wait's own
(`"conflict": "sync"`), after which `sync` goes through the review gate and the checks again.

Flow of one read in `check_once`: merged/closed/passed as today; then, when the head has no checks (`State.NONE`),
CI is configured (the existing probe) and the forge says `CONFLICTING`, `conflicts(base_sha, head)` asks git: `True`
ends the step `conflict` (exit 0, outcome `conflict`); `False` (merely behind) or `None` (git cannot be asked) keeps
waiting as today. A head with checks already (CI ran before main moved) is judged by them as today; the lane puts
a conflict out after. A conflict that appears during the wait fires `pr.conflicted` (the event reader asks git too),
which wakes the step; its read then finds the conflict.

| Decision | Choice | Rationale |
|---|---|---|
| Where the conflict is decided | `check_once`, only when no checks exist | Only then can CI never judge; a head with checks keeps today's behaviour and the lane's conflict handling |
| Forge flag vs git | forge `mergeable == CONFLICTING` and git confirms | The forge flag lags after a push (the rule `events.read` already follows); one owner of the rule |
| How the step reports it | exit 0 with outcome `conflict` | Same as `merged`; the flow routes it, a failure would send the build back, which cannot resolve a merge |
| Processes with no `sync` step | route back to their work step (`upgrade`, `apply`) | No sync step exists there; see Open Questions |
| "sdlc check holds every flow to route it" | a test over every shipped `ci-checks` step | `sdlc check` already refuses an `exits` word the block does not report; a rule that every block outcome be routed would refuse `ok`-style optional outcomes elsewhere (`landed` unrouted `rules`), a wider change than this bug |

Agent steps: none added. The `sync` agent step is unchanged (its judgment is resolving the conflict); detection and
routing are code.

### Code Examples

```python
# plugins/factory/sfactory/merge/model.py  (PullRequest: two fields added after `merge_commit`)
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
    mergeable: str = ""  # the forge's word on merging it into its base (MERGEABLE, CONFLICTING); "" until it knows
    base_sha: str = ""  # the commit its base branch is at, which a conflict is asked against
    updated: float = 0.0  # epoch seconds
    checks: tuple[Check, ...] = ()
```

```python
# plugins/factory/sfactory/merge/github.py  (pull_request: the whole function; PR_FIELDS gains the two fields)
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
            merge_commit=(raw.get("mergeCommit") or {}).get("oid", ""),
            mergeable=raw.get("mergeable", ""), base_sha=raw.get("baseRefOid", ""),
            checks=tuple(_check(c) for c in raw.get("statusCheckRollup") or [] if c.get("name")))
```
The build appends `mergeable,baseRefOid` to the existing `PR_FIELDS` string in `github.py` (read it first; both are
`gh pr view --json` fields).

```python
# plugins/factory/sfactory/merge/checks.py  (constants beside MERGED_WORD; the words and their sentences, one owner)
MERGED_WORD = "merged"  # the step's outcome for a pull request the person merged (blocks/ci-checks.toml `outcomes`)
CONFLICT_WORD = "conflict"  # its outcome for a head that conflicts with its base: CI never runs on one
ENDS = {MERGED_WORD: "is merged", CONFLICT_WORD: "conflicts with its base, so CI never runs on it"}

Conflicts = Callable[[str, str], bool | None]  # (the base's commit, the head) -> do they conflict; None: not known yet
```

```python
# plugins/factory/sfactory/merge/checks.py  (check_once: signature gains `conflicts`; in the body, the block after
# the `if seen.state is State.NONE:` block that ends with the "no CI is configured" pass, before `asked = _asked(out)`)
               outcome: Callable[[str], None] = lambda word: None,
               conflicts: Conflicts = lambda base, head: None) -> tuple[int | None, str, str]:
...
    if seen.state is State.NONE and pr.mergeable == "CONFLICTING" and conflicts(pr.base_sha, pr.head):
        say(f"CONFLICT #{number}: it {ENDS[CONFLICT_WORD]}: resolve it with {pr.base}")
        outcome(CONFLICT_WORD)
        return 0, pr.branch, pr.url
    asked = _asked(out)
```
(The docstring's first sentence gains: "a head that conflicts with its base and has no checks ends the step
`conflict`: `outcome(CONFLICT_WORD)`".)

```python
# plugins/factory/sfactory/merge/cli.py  (in main, the `checks` action: `merged` becomes `ended`; git answers conflicts)
        def ended(word: str) -> None:  # a flow step routes on the word (its `exits`): merged to the landing, conflict to the sync
            if result := os.environ.get("FACTORY_RESULT"):
                Path(result).write_text(json.dumps({"summary": f"#{args.number} {head_checks.ENDS[word]}",
                                                    "outcome": word}))

        code, branch, url = head_checks.check_once(forge, args.number, pol, print, ci_log(cfg), hold,
                                                   lambda seen: head_checks.keep(out, seen, args.number), out,
                                                   ci_configured(cfg), failed_on, ended, git_conflicts(cfg.root))
```
with `from ..events import git_conflicts` added to the imports of `cli.py` (the build checks `events` does not import
`merge.cli`; `git_conflicts` already imports `merge.gitrepo` lazily).

```toml
# plugins/factory/sdlc/blocks/ci-checks.toml  (outcomes and waits; `does` gains the sentences below)
outcomes = ["merged", "conflict"]
waits = ["ci.branch_passed", "ci.branch_failed", "pr.merged", "pr.closed", "pr.conflicted"]
```
In `does`: replace "Holds, reviews and conflicts are the merge gate's, not this step's." with "A head that conflicts with
its base (git says so) gets no CI from the forge, so with no checks on it the step ends `conflict`, which its flow
routes to the step that merges the default branch in; a conflict that appears while it waits (`pr.conflicted`) ends it
too. Holds and reviews are the merge gate's, not this step's.", and add `pr.conflicted` to the `waits` list it quotes.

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

## Principles

- principles.reuse: `_pr_state`/`git_conflicts` for the decision, the `merged` outcome path for the report, `pr.conflicted` for the wake, the landing's `conflict`→`sync` route; nothing new weighed against them.
- principles.a-flow: the route is each flow's `exits`; detection is `factory pr checks` run by the step; no engine special path.
- principles.generic: names no project; `ci-checks` holds for every project and forge through `PullRequest` fields.
- principles.root-cause: root cause is "no checks means not yet" even when CI can never start; the class (a head CI can never judge) gains its missing member in the one place that decides it.
- principles.simple: two fields, one condition, one outcome word, four routes; no new event, setting or check.
- principles.prior-art: GitHub documents that `pull_request` workflows do not run on conflicting PRs; merge queues (GitHub's, Bors) likewise put a conflicting change out rather than wait; the landing wait here already does.
- principles.scales: a flow using the block adds one `exits` entry; the shipped-flow test finds any that omit it.
- principles.a-setting: none: no tunable value.
- principles.one-owner: conflict rule stays in `events` (`_pr_state`, `git_conflicts`); outcome words and sentences in `checks.ENDS`.
- principles.one-pattern: no page.
- principles.decision-first: no report; the step's summary says what ended it.
- principles.no-magic-values: no timer or poll: the decision is the forge's state confirmed by a git probe, the wake is the `pr.conflicted` event.
- principles.code-over-agent: detection and routing are code; only the existing `sync` agent step resolves the merge.

## Constraints & Verification

- Names: `CONFLICT_WORD`, `ENDS`, `Conflicts` in `merge/checks.py`; no new files.
- `git_conflicts` is imported, not copied; `check_once` takes `conflicts` as a parameter (default: not known) so its tests need no git.
- Cases: `mergeable` not `CONFLICTING` → as today; git says `False` (behind) or `None` → keeps waiting; head has checks → judged by them; no CI configured → passes as today (the conflict check comes after it); merged or closed → as today.
- The `pr.conflicted` event is only raised for factory branches (`events.FACTORY_HEADS`), which are the branches these steps run on.
- Do not make `conflict` a failure (`on_fail` would send the build back), and do not add a `sync` step to the processes.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | a conflicting head with no checks ends `conflict` with no CI run | `tests/test_merge.py` (`ChecksTests`) | unit | forge `CONFLICTING`, no checks, `conflicts` returns True: exit 0, outcome `conflict`, no re-run asked |
| 2 | a conflict that appears during the wait ends it | `tests/test_merge.py` | unit | first read `MERGEABLE` and no checks waits (None); the next read `CONFLICTING` ends `conflict`, via `run_checks` |
| 3 | not a conflict git confirms keeps waiting | `tests/test_merge.py` | unit | `CONFLICTING` but `conflicts` False or None: waits; a head with checks is judged by them |
| 4 | `factory pr checks` writes the `conflict` outcome | `tests/test_merge.py` (CLI, like the `merged` test) | unit | `FACTORY_RESULT` holds outcome `conflict` |
| 5 | every shipped `ci-checks` step routes `conflict` | `tests/test_delivery_flow.py` | unit | beside the `merged` loop: `exits["conflict"]` is a step that exists |

Reuse `FakeForge`, `pr()`, `run_checks`, `run_cli` in `tests/test_merge.py`; `sdlc check` (the existing flow check
test run) proves the block declares `conflict` for the new `exits`.

## Implementation Checklist

1. Add `mergeable` and `base_sha` to `PullRequest` in `plugins/factory/sfactory/merge/model.py`.
2. Request and fill them in `plugins/factory/sfactory/merge/github.py`.
3. Add `CONFLICT_WORD`, `ENDS`, `Conflicts` and the conflict end to `check_once` in `plugins/factory/sfactory/merge/checks.py`.
4. Pass git's answer and write the outcome word in `plugins/factory/sfactory/merge/cli.py`.
5. Declare the outcome and the wait in `plugins/factory/sdlc/blocks/ci-checks.toml`.
6. Route `conflict` to `sync` in `plugins/factory/sdlc/flows/feature-delivery.json`.
7. Route `conflict` to `sync` in `plugins/factory/sdlc/flows/quick-change.json`.
8. Route `conflict` to `upgrade` in `plugins/factory/sdlc/processes/upgrade.json`.
9. Route `conflict` to `apply` in `plugins/factory/sdlc/processes/skills-review.json`.
10. Update the `factory:ci-checks` row and the checks paragraph in `docs/factory-sdlc.md`.
11. Add tests 1 to 4 to `tests/test_merge.py`.
12. Add test 5 to `tests/test_delivery_flow.py`.
13. Run the tests named in Testing Approach (`python3 -m unittest tests.test_merge tests.test_delivery_flow tests.test_sdlc tests.test_pr_events`) and fix what they report.

## Acceptance Criteria

- [ ] `merge/checks.py` `check_once` returns exit 0 with outcome `conflict` for a head with no checks that the forge and git say conflicts (test 1).
- [ ] A conflict that appears while the step waits ends it `conflict` on the next read (test 2).
- [ ] A merely behind head, or one git cannot be asked about, keeps waiting (test 3).
- [ ] `ci-checks.toml` declares `outcomes = ["merged", "conflict"]` and waits on `pr.conflicted`; `factory sdlc check` passes.
- [ ] Every shipped step using `factory:ci-checks` routes `conflict` (test 5).
- [ ] `docs/factory-sdlc.md` names the `conflict` end and the wait.

## Open Questions

- [ ] Where `upgrade` and `skills-review` (no `sync` step) route `conflict`. Recommended: back to their work step (`upgrade`, `apply`), because those steps rebuild on a fresh branch from the default branch and no sync step exists there; adding a sync step is a bigger change for processes that run on a schedule.
- [ ] Whether `sdlc check` should itself refuse a step that leaves a block outcome unrouted. Recommended: not in this fix (test 5 holds the shipped flows); a generic rule would also touch `landed`'s optional outcomes and project flows, so file it separately if wanted.
- [ ] Whether the engine matches a `pr.conflicted` event to the waiting step by pull request like `pr.merged`. Recommended: the build reads the wait matching (event data carries `pr`, `branch`, `url`) and, if it matches only some events, adds `pr.conflicted` there in the same change.
