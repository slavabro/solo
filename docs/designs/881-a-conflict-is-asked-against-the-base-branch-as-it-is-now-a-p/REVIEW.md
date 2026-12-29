# Review: #881 — A conflict is asked against the base branch as it is now

**Design:** [design.md](design.md)

## What This Does

A pull request that comes into conflict because main moved after its last push is now seen as in conflict, so its run's checks step ends `conflict` and goes to its sync instead of waiting with nothing to wake it (task 789's run, pull request #874).

- The cause was one wrong mapping: the GitHub adapter filled "where the base branch is" from GitHub's `baseRefOid`, which is where the base was at the pull request's last push. It stays behind when main moves, so git was asked about an old base and said "merges clean".
- The adapter now reads the base branch's own tip, through the forge port's existing "where is this branch now" read, which already serves the head.
- The event reader asks git against that same tip (read once per base branch per poll), so a conflict caused by main moving wakes a waiting checks step.
- A new conformance suite for the forge port holds every adapter to it: a base that moved after the last push must be read at its new tip. It fails on today's adapter.
- The test forge now behaves like GitHub here (it keeps a stale record of the base until the next push), and one end-to-end engine test replays the real case: the step waits, main moves into a conflict, the step ends `conflict` with no person, and the run goes to sync and lands.

## New Files

- `tests/test_forge_port.py`
  the forge port's conformance suite: an open pull request's `base_sha` is its base branch's tip, also after the base moved with no push; run against the GitHub adapter over the stand-in forge

## Modified Files

- `plugins/factory/sfactory/merge/github.py`
  `pull_request` fills `base_sha` from the base branch's tip now (`pushed(base)`), and no longer asks GitHub for `baseRefOid`, the pull request's old record of its base
- `plugins/factory/sfactory/merge/forge.py`
  the port's contract says `base_sha` is where the base branch is now, never the pull request's record of it
- `plugins/factory/sfactory/merge/model.py`
  the `base_sha` field's comment says the same
- `plugins/factory/sfactory/events.py`
  the event reader asks git against the base branch's tip read through the forge port (once per base a read), and the event's id carries that tip; it no longer reads `baseRefOid`
- `tests/forge_standin.py`
  the stand-in forge records a pull request's base at each push as GitHub does (so a base that moves after it is stale there), can hold CI from starting, and says CI is configured
- `tests/test_merge.py`
  the GitHub adapter's reading tests: `base_sha` comes from the base branch's ref, is empty when the forge has no such branch (a failed read is the forge's error) or the pull request is not open, and `baseRefOid` is never asked
- `tests/test_flow.py`
  the event reader's pull-request-state tests answer the base from the branch's ref; a new test: git is asked against the base branch's tip, never the pull request's record, a base the forge lacks fires nothing, and a base ref that cannot be read is a read error
- `tests/test_pr_events.py`
  the conflict-wakes-a-waiting-checks-step test answers the base from the branch's ref
- `engine/tests/test_scenarios.py`
  the end-to-end case: a checks step waiting for CI that has not started ends `conflict` when main moves into a conflict, and the run goes to its sync and lands with no person asked
- `docs/factory-sdlc.md`
  the events paragraph and the checks paragraph say git is asked against the base branch as it is now

Totals: 1 new, 10 modified, 0 deleted

## Key Decisions

- Why read the base branch's ref rather than a GitHub field of the pull request? Every field GitHub gives with the pull request (`baseRefOid`, the REST `base.sha`) is the same old record; the branch's own ref is the only place the tip is now, and the port already reads it.
- Why does the same conflict on the same head not fire again each time main moves? The change that matters (clean at one base, conflicting at the next) already changes the event's name and wakes the step; firing on every move of main would also re-raise support's "behind" items each time.

## Open Questions

- Does a run already stuck like this need freeing? Recommended: no; none is open now (task 789's was freed by hand), and runs on an older build keep its behaviour until they end.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
