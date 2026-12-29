# #881: A conflict is asked against the base branch as it is now

**Design:** approved

## Description

`Forge.pull_request` promises `base_sha`, "the commit its base branch is at", but the GitHub adapter fills it from
`baseRefOid`, the base as the pull request last recorded it at its last push. When main moves after that push, both
readers 808 added (`merge/checks.py` and `events.read`) ask git about an old base, read a conflicting pull request as
clean, and the checks step waits with nothing to wake it (task 789's run, pull request #874). The adapter fills
`base_sha` from the base branch's own tip through the port's existing `pushed`, the event reader reads the base
through the same port, and a forge conformance suite and an engine scenario prove it with a base that moves.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/merge/github.py` | Modify | `pull_request` fills `base_sha` from the base branch's tip now (`pushed(base)`), and no longer asks GitHub for `baseRefOid`, the pull request's old record of its base |
| 2 | `plugins/factory/sfactory/merge/forge.py` | Modify | the port's contract says `base_sha` is where the base branch is now, never the pull request's record of it |
| 3 | `plugins/factory/sfactory/merge/model.py` | Modify | the `base_sha` field's comment says the same |
| 4 | `plugins/factory/sfactory/events.py` | Modify | the event reader asks git against the base branch's tip read through the forge port (once per base a read), and the event's id carries that tip; it no longer reads `baseRefOid` |
| 5 | `tests/forge_standin.py` | Modify | the stand-in forge records a pull request's base at each push as GitHub does (so a base that moves after it is stale there), can hold CI from starting, and says CI is configured |
| 6 | `tests/test_forge_port.py` | Create | the forge port's conformance suite: an open pull request's `base_sha` is its base branch's tip, also after the base moved with no push; run against the GitHub adapter over the stand-in forge |
| 7 | `tests/test_merge.py` | Modify | the GitHub adapter's reading tests: `base_sha` comes from the base branch's ref, is empty when that cannot be read or the pull request is not open, and `baseRefOid` is never asked |
| 8 | `tests/test_flow.py` | Modify | the event reader's pull-request-state tests answer the base from the branch's ref; a new test: git is asked against the base branch's tip, never the pull request's record, and a base the forge does not have fires nothing, and one it cannot be read for is an `EventReadError` |
| 9 | `tests/test_pr_events.py` | Modify | the conflict-wakes-a-waiting-checks-step test answers the base from the branch's ref |
| 10 | `engine/tests/test_scenarios.py` | Modify | the end-to-end case: a checks step waiting for CI that has not started ends `conflict` when main moves into a conflict, and the run goes to its sync and lands with no person asked |
| 11 | `docs/factory-sdlc.md` | Modify | the events paragraph and the checks paragraph say git is asked against the base branch as it is now |

## Technical Design

### Root cause and the class

The class: a fact a port promises, filled from a forge field that means something else. `base_sha` ("where the base
branch is") was mapped to `baseRefOid` ("where the base was when this pull request last synchronised"). The two agree
only until the base branch moves without a push to the head, which is exactly when a conflict appears. Every reader
that trusted the port was wrong together, and no test could see it: `FakeForge` scripts `base_sha` by hand, and the
stand-in forge gave no base at all.

The fix keeps one owner for "where a branch is now": the port's `Forge.pushed(branch)` (today used for the head, "its
ref moves before the pull request's view can lag"). `PullRequest.base_sha` is derived from it in the adapter, and the
event reader asks it directly. Nothing else in the code names a base commit.

```
            before                                    after
checks.py ──► pr.base_sha ◄── baseRefOid      checks.py ──► pr.base_sha ◄── Forge.pushed(base)
events.read ─────────────────► baseRefOid     events.read ────────────────► Forge.pushed(baseRefName)
```

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where the base tip comes from | the adapter's existing `pushed(base)` (`git/ref/heads/<base>`), read after `gh pr view` | the port already owns "where a branch is now"; reusing it adds no port method. `gh pr view --json` has no field for the base branch's tip; GitHub's REST `pulls/N` `base.sha` is the same stale record as `baseRefOid`. Read after the view, the tip is never older than the pull request read |
| When it is read | only for an open pull request | the port promises `base_sha` only for an open one; a merged or closed one needs no extra call |
| An unreadable base ref | departure from the plan, made at the review's bar: `pushed` returns None only for a branch the forge does not have (`base_sha` is `""`: the checks step ends 75, "git could not be asked", the event reader fires nothing); any other failed read (a limit, a token, the network) raises `ForgeError` | a failed read taken for a missing branch blamed git for the forge's failure and left conflict events stopping with no word anywhere: the checks step now says "the forge could not be read (<error>)" and the event reader raises `EventReadError`, which the poll logs, as for every other list |
| How the event reader reads the base | `GitHubForge(root, runner).pushed(baseRefName)`, once per base branch per read | the same port fact the checks step reads; one REST call per base branch (usually one), not one per pull request. The import of `merge.github` stays inside `read`, since `merge.checks` imports `events` |
| The event's id | `name:#N:head:<base tip>` | as asked; whether a stand is news stays `events.new`'s rule (its name and head), see Open Questions |
| The conformance suite | a new `tests/test_forge_port.py` in the shape of `tests/test_tracker_port.py` (a `Contract` mixin, one class per adapter over a stand-in) | there is no forge contract suite today; the port gets one with this case so the next adapter must pass it |
| How the stand-in models a moving base | records `base_oid` at `pr create` and again whenever the head it serves has changed (a push), and serves it as `baseRefOid` | GitHub's own behaviour: the record moves on a push to the head, not when the base moves. Today's adapter then fails the contract, as the ask requires |
| How the scenario gets a step waiting before main moves | the stand-in can hold CI from starting (`hold_ci`): a commit CI has not run yet has no checks while held | the real case's order: the step waits with no checks, then main moves. Held by a switch the test turns, driven by events, never by time |

### Data flow after the fix (task 789's case)

1. `open-pr` pushes; the stand-in (and GitHub) record the base as `f0eee01`.
2. `checks` reads: no checks yet, CI configured, git asked `conflicts(tip of main, head)`: clean, so the step waits on
   `ci.branch_*`, `pr.merged`, `pr.closed`, `pr.conflicted`.
3. Main moves twice. GitHub says CONFLICTING and starts no CI; its `baseRefOid` still says `f0eee01`.
4. The event reader lists the pull request as CONFLICTING, reads main's tip through `Forge.pushed("main")`, git says
   conflict: `pr.conflicted` (its name differs from the stand last seen, so it is news) wakes the step.
5. `checks` reads again: `base_sha` is main's tip, git says conflict, the step ends `conflict`; the flow routes it to
   `sync` (808's route).

### Code Examples

```python
# plugins/factory/sfactory/merge/github.py  (the field list at the top of the module)
PR_FIELDS = ("number,title,url,state,isDraft,isCrossRepository,headRefName,headRefOid,baseRefName,body,"
             "author,labels,statusCheckRollup,updatedAt,mergeCommit")
# Never `baseRefOid`: that is the base as the pull request last recorded it (at its last push), which stays behind when
# the base branch moves on, so a conflict asked against it is asked against an old base. `base_sha` is the branch's
# own tip (`pushed`).
```

```python
# plugins/factory/sfactory/merge/github.py  (GitHubForge.pull_request, whole)
    def pull_request(self, number: int) -> PullRequest:
        raw = self._run("pr", "view", str(number), "--json", PR_FIELDS)
        if not isinstance(raw, dict):
            raise ForgeError(f"no pull request #{number}")
        state, base = raw.get("state", "OPEN"), raw.get("baseRefName", "")
        return PullRequest(
            number=raw["number"], title=raw.get("title", ""), url=raw.get("url", ""), state=state,
            draft=bool(raw.get("isDraft")),
            head=raw.get("headRefOid", ""), base=base, branch=raw.get("headRefName", ""),
            body=raw.get("body") or "", author=(raw.get("author") or {}).get("login", ""),
            labels=tuple(label.get("name", "") for label in raw.get("labels") or []),
            cross_repo=bool(raw.get("isCrossRepository")), updated=_epoch(raw.get("updatedAt", "")),
            merge_commit=(raw.get("mergeCommit") or {}).get("oid", ""),
            base_sha=(self.pushed(base) or "") if state == "OPEN" and base else "",  # read after the view: never older
            checks=tuple(_check(c) for c in raw.get("statusCheckRollup") or [] if c.get("name")))
```

```python
# plugins/factory/sfactory/merge/forge.py  (Forge.pull_request, whole)
    def pull_request(self, number: int) -> PullRequest:
        """The pull request with the checks of its head commit, and, open, `base_sha`: the commit its base branch is at
        now (as `pushed(base)` reads it, after the pull request), never the base the pull request last recorded, which
        stays behind when the branch moves on without a push to the head. `ci-checks` and the event reader ask git
        whether the head conflicts with it (left empty, a head with no checks ends 75, never a wait)."""
```

```python
# plugins/factory/sfactory/merge/model.py  (PullRequest, the one changed line)
    base_sha: str = ""  # open: the commit its base branch is at now (Forge.pushed), which a conflict is asked against ("" when the forge gave none)
```

```python
# plugins/factory/sfactory/events.py  (read: its docstring's first paragraph and the PR_STATES block; the rest of read is unchanged)
def read(root: Path, default_branch: str, wanted: set[str], gh: str = "gh",
         conflicts: Conflicts | None = None, since: MutableMapping[str, str] | None = None) -> list[Event]:
    """The GitHub events `wanted` names, as GitHub shows them now. A pull request the forge says conflicts is
    `pr.conflicted` only once git says so too (`conflicts`, default: git in `root`), asked against its base branch
    where it is now (the forge port's `pushed`, the fact `PullRequest.base_sha` holds; never the base the pull request
    last recorded): one git merges clean is behind, and one git cannot be asked about yet (or whose base cannot be
    read) fires nothing. `since` (since_of: where each list's last read reached) is where each list is read from, to
    its end, and is moved to where this read reached; none for a list: its newest page, as its first read takes
    stock. What stands now (the open pull requests) is read whole each time.

    An item a list shows again (a pull request or an issue changed since, a CI run read again while an older one
    goes on) is news only for what happened to it since the last read reached: a pull request merged or closed, a
    run finished (`<list>.ended`: where its finished runs reached), a label added (the issue's own timeline). So the
    reader needs no memory of what it sent besides where each list reached."""
    out: list[Event] = []
    read_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    since = {} if since is None else since
    if wanted & {"pr.opened", *PR_ENDS}:
        prs = _rest(root, gh, "repos/{owner}/{repo}/pulls?state=all&sort=updated&direction=desc", since.get("pr", ""),
                    "updated_at")
        for pr in map(_pr_of, prs):
            if "pr.opened" in wanted and str(pr.get("createdAt") or "") >= since.get("pr", ""):  # opened since
                out.append(Event("pr.opened", f"pr.opened:#{pr['number']}", _pr_data(pr),
                                 str(pr.get("updatedAt") or read_at)))
            out += _pr_ended(pr, wanted, read_at, since.get("pr", ""))
        since["pr"] = _reached(prs, "updated_at", since.get("pr", ""))
    if wanted & set(CI_MAIN):
        runs = _runs(root, gh, since.get("ci.main", ""), "run", "list", "--branch", default_branch, "--json",
                       CI_FIELDS)
        out += _ci(runs, CI_MAIN, default_branch, wanted, read_at, since.get("ci.main.ended", ""))
        since["ci.main"] = _runs_reached(runs, since.get("ci.main", ""))
        since["ci.main.ended"] = _ended_reached(runs, since.get("ci.main.ended", ""))
    if wanted & set(CI_BRANCH):
        runs = _runs(root, gh, since.get("ci.branch", ""), "run", "list", "--json", CI_FIELDS)
        out += _ci(runs, CI_BRANCH, "", wanted, read_at, since.get("ci.branch.ended", ""))
        since["ci.branch"] = _runs_reached(runs, since.get("ci.branch", ""))
        since["ci.branch.ended"] = _ended_reached(runs, since.get("ci.branch.ended", ""))
    if wanted & set(PR_STATES):
        from .merge.github import GitHubForge  # here, not at the top: merge.checks imports this module

        forge, tips = GitHubForge(root, _runner(gh)), {}

        def tip(base: str) -> str:
            """Where the base branch is now, read once a read through the forge port; "" when it cannot be read."""
            if base not in tips:
                tips[base] = (forge.pushed(base) or "") if base else ""
            return tips[base]

        open_ = []
        for pr in gh_mod.every(lambda n: _gh(root, gh, "pr", "list", "--state", "open", "--limit", str(n), "--json",
                                             "number,url,headRefName,headRefOid,baseRefName,mergeable,mergeStateStatus")):
            name, branch, head = _pr_state(pr), str(pr.get("headRefName", "")), str(pr.get("headRefOid", ""))
            if not branch.startswith(FACTORY_HEADS):
                continue
            open_.append(f"#{pr['number']}")
            if not name:
                continue
            base = tip(str(pr.get("baseRefName", "")))
            if name == "pr.conflicted":
                said = (conflicts or git_conflicts(root))(base, head) if base else None
                name = "" if said is None else name if said else "pr.behind"
            if name in wanted:
                out.append(Event(name, f"{name}:#{pr['number']}:{head}:{base}", {
                    "pr": str(pr["number"]), "branch": branch, "head": head, "url": str(pr.get("url", ""))}, read_at))
        since[OPEN] = ",".join(open_) or "-"  # "-": none open (an empty value is not kept)
    if wanted & {"issue.opened", "issue.labeled"}:
        issues = [i for i in _rest(root, gh, "repos/{owner}/{repo}/issues?state=open&sort=updated&direction=desc",
                                   since.get("issue", ""), "updated_at") if "pull_request" not in i]
        for issue in issues:
            data = {"issue": str(issue["number"]), "title": str(issue.get("title", "")),
                    "url": str(issue.get("html_url", ""))}
            at = str(issue.get("updated_at") or read_at)
            if "issue.opened" in wanted and str(issue.get("created_at") or "") >= since.get("issue", ""):
                out.append(Event("issue.opened", f"issue.opened:#{issue['number']}", data, at))
            if "issue.labeled" in wanted:
                names = (_labeled(root, gh, issue, since["issue"]) if since.get("issue")
                         else [str(label.get("name", "")) for label in issue.get("labels") or []])  # first: stock
                for name in names:
                    out.append(Event("issue.labeled", f"issue.labeled:#{issue['number']}:{name}", {**data, "label": name},
                                     at))
        since["issue"] = _reached(issues, "updated_at", since.get("issue", ""))
    return out
```

The stand-in forge (`tests/forge_standin.py`). Inside `GH_SCRIPT`, `check_runs` and `pr_json` change whole; the
`pr create` branch records the base; the `api` routes gain `actions/workflows` (placed before the final `else`); the
class gains `hold_ci`, and the module imports `fcntl`.

```python
# tests/forge_standin.py  (GH_SCRIPT: check_runs, whole)
def check_runs(sha):
    """The commit's checks: none while CI is held and has not started on it (`hold_ci`: a pull request whose CI has
    not begun yet); running for one reading after a re-run was asked for (as CI shows it), then done."""
    if db.get("ci_held") and sha not in db.get("runs", {}):
        return []
    r = run_of(sha)
    if r.get("running"):
        r["running"] -= 1
        save()
        return [{"name": n, "status": "in_progress", "conclusion": None, "html_url": "https://ci.example/" + sha[:7],
                 "started_at": r["started"]} for n in ("Tests", "CI OK")]
    c = conclusion(sha)
    return [{"name": n, "status": "completed", "conclusion": c, "html_url": "https://ci.example/" + sha[:7],
             "started_at": r["started"]} for n in ("Tests", "CI OK")]
```

```python
# tests/forge_standin.py  (GH_SCRIPT: pr_json, whole)
def pr_json(n):
    p = db["prs"][str(n)]
    head = tip(p["branch"]) or p["head"]
    if head != p["head"]:  # a push: the forge records the base anew (GitHub's baseRefOid), and only then, so a base
        p["head"], p["base_oid"] = head, tip(p["base"])  # that moves after the push leaves the record behind
        save()
    state = p.get("state", "OPEN")
    if state == "OPEN" and ancestor(head, p["base"]):
        state = "MERGED"
    clean = git("merge-tree", "--write-tree", tip(p["base"]), head)[0] == 0 if head else True
    return {"number": int(n), "title": p["title"], "url": f"https://forge.example/pull/{n}", "state": state,
            "isDraft": False, "isCrossRepository": False, "mergeable": "MERGEABLE" if clean else "CONFLICTING",
            "headRefName": p["branch"], "headRefOid": head, "baseRefName": p["base"],
            "baseRefOid": p.get("base_oid", ""), "body": p.get("body", ""),
            "author": {"login": "factory"}, "labels": [{"name": l} for l in sorted(p.get("labels", []))],
            "mergeCommit": {"oid": tip(p["base"])} if state == "MERGED" else None,
            "mergedAt": "2026-12-23T00:00:00Z" if state == "MERGED" else None,
            "updatedAt": "2026-12-23T00:00:00Z", "comments": [{"body": b} for b in p.get("comments", [])],
            "files": [{"path": x} for x in files_of(n)],
            "statusCheckRollup": [{"name": c["name"], "status": c["status"].upper(),
                                   "conclusion": (c["conclusion"] or "").upper(), "startedAt": c["started_at"]}
                                  for c in check_runs(head)] if head else []}
```

```python
# tests/forge_standin.py  (GH_SCRIPT: the `pr create` branch, whole)
elif cmd == ["pr", "create"]:
    n = str(len(db["prs"]) + 1)
    branch = opt("--head")
    db.setdefault("branches_seen", []).append(branch)
    db["prs"][n] = {"branch": branch, "base": opt("--base"), "title": opt("--title"), "head": tip(branch),
                    "base_oid": tip(opt("--base")),  # the base as the pull request records it, until its next push
                    "body": open(opt("--body-file")).read(), "labels": [opt("--label")] if "--label" in args else []}
    save()
    print(f"https://forge.example/pull/{n}")
```

```python
# tests/forge_standin.py  (GH_SCRIPT: a new api route, before the route's final `else: unknown()`)
    elif route == "actions/workflows":  # the CI this forge runs: one workflow, always on (what `configured` asks)
        print(json.dumps({"workflows": [{"id": 1, "name": "CI", "state": "active"}]
                          if params.get("page", "1") == "1" else []}))
```

```python
# tests/forge_standin.py  (the module's imports, and StandinForge.hold_ci added after `reruns`)
from __future__ import annotations

import fcntl
import json
import os
import stat
from pathlib import Path


    def hold_ci(self, on: bool) -> None:
        """Hold CI from starting on any commit it has not run yet (a pull request whose CI has not begun), or let it
        start. Written under the lock the forge's `gh` takes, so no call in flight loses it."""
        with open(str(self.state) + ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            db = self.read()
            db["ci_held"] = on
            new = Path(str(self.state) + ".new")
            new.write_text(json.dumps(db))
            os.replace(new, self.state)
```

```python
# tests/test_forge_port.py  (new, whole)
"""The forge port's conformance suite (sfactory/merge/forge.py): one contract, run against every adapter the factory
ships. An adapter that passes it plugs in; a new one adds a class here, against a stand-in of its forge (for GitHub,
tests/forge_standin.py, which records a pull request's base at each push as GitHub does). Run:
python3 -m unittest tests.test_forge_port"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(ROOT / "plugins" / "factory"))
sys.path.insert(0, str(ROOT / "tests"))

from forge_standin import StandinForge  # noqa: E402
from sfactory.merge.forge import Forge  # noqa: E402
from sfactory.merge.github import GitHubForge  # noqa: E402


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Contract:
    """What every adapter must do. A subclass gives `make()` and `open_pr(branch)` over its stand-in; `setUp` makes
    the origin (main, and a branch `topic` pushed on top of it) and a clone of it at `self.work`."""

    def make(self) -> Forge:
        raise NotImplementedError

    def open_pr(self, branch: str) -> int:
        """A pull request of the pushed `branch` onto main, as the forge opens it; its number."""
        raise NotImplementedError

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.origin, self.work = self.tmp / "origin.git", self.tmp / "work"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        git(self.tmp, "clone", "-q", str(self.origin), str(self.work))
        self.commit("a.txt", "start")
        git(self.work, "push", "-q", "origin", "HEAD:main")
        git(self.work, "checkout", "-q", "-b", "topic")
        self.commit("b.txt", "topic")
        git(self.work, "push", "-q", "origin", "topic:topic")

    def commit(self, path: str, text: str) -> str:
        (self.work / path).write_text(text + "\n")
        git(self.work, "add", path)
        git(self.work, "commit", "-q", "-m", text)
        return git(self.work, "rev-parse", "HEAD")

    def tip(self, branch: str) -> str:
        return git(self.tmp, "--git-dir", str(self.origin), "rev-parse", f"refs/heads/{branch}")

    def move_main(self) -> str:
        """Main moves on the forge with no push to the pull request's branch; its new tip."""
        git(self.work, "checkout", "-q", "main")
        moved = self.commit("c.txt", "main moves")
        git(self.work, "push", "-q", "origin", "main:main")
        git(self.work, "checkout", "-q", "topic")
        return moved

    def test_an_open_pull_requests_base_sha_is_where_its_base_branch_is(self):
        forge, number = self.make(), self.open_pr("topic")
        self.assertEqual(forge.pull_request(number).base_sha, self.tip("main"))

    def test_a_base_that_moved_after_the_last_push_is_read_at_its_new_tip(self):
        forge, number = self.make(), self.open_pr("topic")
        before = forge.pull_request(number).base_sha
        moved = self.move_main()
        self.assertNotEqual(before, moved)
        self.assertEqual(forge.pull_request(number).base_sha, moved)


class GitHub(Contract, unittest.TestCase):
    """GitHubForge over `gh`, against the stand-in forge: its `gh` first on PATH, its state beside the origin."""

    def setUp(self) -> None:
        super().setUp()
        self.standin = StandinForge(self.tmp, self.origin)
        self.enterContext(mock.patch.dict(os.environ, self.standin.env()))

    def make(self) -> Forge:
        return GitHubForge(self.work)

    def open_pr(self, branch: str) -> int:
        body = self.tmp / "body.md"
        body.write_text("the change\n")
        url = subprocess.run(["gh", "pr", "create", "--head", branch, "--base", "main", "--title", branch,
                              "--body-file", str(body)], cwd=self.work, check=True, capture_output=True,
                             text=True).stdout.strip()
        return int(url.rsplit("/", 1)[1])


if __name__ == "__main__":
    unittest.main()
```

```python
# tests/test_merge.py  (RAW_PR without baseRefOid, and GitHubTests' first two tests replaced; REF is new beside RAW_PR)
RAW_PR = {"number": 7, "title": "t", "url": "u", "state": "OPEN", "isDraft": False, "isCrossRepository": False,
          "headRefName": "topic", "headRefOid": HEAD, "baseRefName": "main", "body": "b",
          "author": {"login": "dev"}, "labels": [{"name": "hold"}], "updatedAt": "2033-05-18T03:33:20Z",
          "statusCheckRollup": [{"name": "Tests", "status": "COMPLETED", "conclusion": "SUCCESS"},
                                {"name": "CI OK", "status": "IN_PROGRESS", "conclusion": ""}, {"context": "old-style"}]}
REF = ("gh", "api", "-X", "GET", "repos/{owner}/{repo}/git/ref/heads/main")  # where the base branch is now


class GitHubTests(unittest.TestCase):
    def forge(self, answers):
        runner = Runner(answers)
        return github.GitHubForge(Path("."), runner, d.Policy(gate_check="CI OK")), runner

    def test_a_pull_request_is_read_into_the_model(self):
        forge, _ = self.forge({("gh", "pr", "view", "7"): (0, RAW_PR), REF: (0, {"object": {"sha": BASE}})})
        pr_ = forge.pull_request(7)
        self.assertEqual((pr_.head, pr_.base, pr_.base_sha, pr_.author, pr_.labels), (HEAD, "main", BASE, "dev", ("hold",)))
        self.assertEqual([(c.name, c.completed, c.conclusion) for c in pr_.checks], [("Tests", True, "success"), ("CI OK", False, "")])
        self.assertEqual(pr_.updated, 2_000_000_000.0)

    def test_the_base_commit_is_the_base_branchs_tip_never_the_pull_requests_record_of_it(self):
        # the checks step and the event reader ask git against it: the record (baseRefOid) stays behind when main
        # moves with no push to the head, so it is never asked for; a base that cannot be read is no base commit
        # (that step then ends 75), and a pull request no longer open needs none
        forge, runner = self.forge({("gh", "pr", "view", "7"): (0, RAW_PR), REF: (0, {"object": {"sha": BASE}})})
        self.assertEqual(forge.pull_request(7).base_sha, BASE)
        fields = next(c for c in runner.calls if c[:3] == ["gh", "pr", "view"])
        self.assertNotIn("baseRefOid", fields[fields.index("--json") + 1].split(","))
        unread, _ = self.forge({("gh", "pr", "view", "7"): (0, RAW_PR)})
        self.assertEqual(unread.pull_request(7).base_sha, "")
        merged, runner = self.forge({("gh", "pr", "view", "7"): (0, {**RAW_PR, "state": "MERGED"})})
        self.assertEqual(merged.pull_request(7).base_sha, "")
        self.assertFalse([c for c in runner.calls if c[:2] == ["gh", "api"]])
```

```python
# tests/test_flow.py  (the event reader's class: these three tests replace their old versions; the fourth is new,
# placed after test_a_conflict_the_forge_says_is_sent_to_repair_only_once_git_says_so_too)
    def test_how_a_factory_pull_request_stands_is_an_event_each_time_it_changes(self):
        from sfactory import events
        wanted = set(events.PR_STATES)

        def pr(mergeable, state="CLEAN", number=4, branch="factory/fix", head="h1"):
            return {"number": number, "headRefName": branch, "headRefOid": head, "baseRefName": "main", "url": "u",
                    "mergeable": mergeable, "mergeStateStatus": state}

        def fired(seen, *prs, base="b1"):  # base: where main is now, as the forge's ref says
            gh = self.gh({"pr list": list(prs), "api -X": {"object": {"sha": base}}})
            fresh, seen = events.new(events.read(self.base, "main", wanted, gh=gh, conflicts=lambda b, h: True),
                                     seen, wanted)
            return [e.id for e in fresh], seen
        self.assertEqual(fired([], pr("CONFLICTING"))[0], [])  # what stands when it is first read is history
        _, seen = fired([])
        got = []
        for step, base in ((pr("CONFLICTING"), "b1"), (pr("CONFLICTING"), "b1"), (pr("CONFLICTING"), "b2"),
                           (pr("UNKNOWN", "UNKNOWN"), "b3"), (pr("MERGEABLE"), "b3"), (pr("CONFLICTING"), "b4"),
                           (pr("MERGEABLE", "BEHIND"), "b5"), (pr("MERGEABLE", "BEHIND", head="h2"), "b5")):
            ids, seen = fired(seen, step, pr("CONFLICTING", number=5, branch="a-persons"), base=base)
            got += ids
        self.assertEqual(got, ["pr.conflicted:#4:h1:b1", "pr.clean:#4:h1:b3", "pr.conflicted:#4:h1:b4",
                               "pr.behind:#4:h1:b5", "pr.behind:#4:h2:b5"])
        data = events.read(self.base, "main", wanted,
                           gh=self.gh({"pr list": [pr("CONFLICTING")], "api -X": {"object": {"sha": "b1"}}}),
                           conflicts=lambda b, h: True)[0]
        self.assertEqual(data.data, {"pr": "4", "branch": "factory/fix", "head": "h1", "url": "u"})
        self.assertTrue(data.at.endswith("+00:00"))

    def test_a_conflict_the_forge_says_is_sent_to_repair_only_once_git_says_so_too(self):
        from sfactory import events
        wanted = set(events.PR_STATES)
        stale = {"number": 4, "headRefName": "factory/fix", "headRefOid": "h1", "baseRefName": "main", "url": "u",
                 "mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY"}
        read = lambda said: [e.name for e in events.read(  # noqa: E731
            self.base, "main", wanted, gh=self.gh({"pr list": [stale], "api -X": {"object": {"sha": "b1"}}}),
            conflicts=lambda base, head: said)]
        self.assertEqual(read(True), ["pr.conflicted"])
        self.assertEqual(read(False), ["pr.behind"])  # the forge's flag lagged: git merges it clean
        self.assertEqual(read(None), [])  # git can't be asked yet: not known, so no repair starts

    def test_git_is_asked_against_the_base_branch_as_it_is_now_never_the_pull_requests_record(self):
        # task 808's case with main moved after the push: the pull request's record of its base (b1) is inside the
        # branch and merges clean; main now (b2) conflicts. A base that cannot be read asks git nothing and fires
        # nothing, as git not asked
        from sfactory import events
        wanted = set(events.PR_STATES)
        listed = {"number": 4, "headRefName": "factory/fix", "headRefOid": "h1", "baseRefName": "main", "url": "u",
                  "mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY", "baseRefOid": "b1"}
        asked = []

        def conflicts(base, head):
            asked.append((base, head))
            return base == "b2"
        got = events.read(self.base, "main", wanted, conflicts=conflicts,
                          gh=self.gh({"pr list": [listed], "api -X": {"object": {"sha": "b2"}}}))
        self.assertEqual([(e.name, e.id) for e in got], [("pr.conflicted", "pr.conflicted:#4:h1:b2")])
        self.assertEqual(asked, [("b2", "h1")])
        listing = next(c for c in self.calls() if c.startswith("pr list"))
        self.assertNotIn("baseRefOid", listing)
        asked.clear()
        self.assertEqual(events.read(self.base, "main", wanted, conflicts=conflicts,
                                     gh=self.gh({"pr list": [listed], "api -X": []})), [])
        self.assertEqual(asked, [])

    def test_a_stand_github_has_not_worked_out_yet_forgets_nothing_and_a_closed_pr_is_forgotten(self):
        from sfactory import events
        wanted = set(events.PR_STATES)

        def pr(mergeable, number=4, state="DIRTY"):
            return {"number": number, "headRefName": "factory/fix", "headRefOid": "h1", "baseRefName": "main",
                    "url": "u", "mergeable": mergeable, "mergeStateStatus": state}
        seen: list[str] = []
        fired = []
        for prs in ([], [pr("CONFLICTING")], [pr("UNKNOWN", state="UNKNOWN")], [pr("CONFLICTING")],
                    [pr("CONFLICTING"), pr("CONFLICTING", 5)], [pr("CONFLICTING", 5)]):
            since = events.since_of(seen)
            got = events.read(self.base, "main", wanted, since=since, conflicts=lambda base, head: True,
                              gh=self.gh({"pr list": prs, "api -X": {"object": {"sha": "b1"}}}))
            fresh, seen = events.new(got, seen, wanted, since)
            fired += [e.id for e in fresh]
        self.assertEqual(fired, ["pr.conflicted:#4:h1:b1", "pr.conflicted:#5:h1:b1"])  # #4 once, across the gap
        self.assertFalse(any(i.startswith("pr.conflicted:#4") for i in seen))  # #4 is no longer open: forgotten
```

`self.calls()` reads the fake `gh`'s call log; `EventTests` has no such reader yet, so it gets the one
`tests/test_pr_events.py` has:

```python
# tests/test_flow.py  (EventTests, after its `gh` helper)
    def calls(self):
        return (self.base / "gh-state.json.calls").read_text().splitlines()
```

```python
# tests/test_pr_events.py  (ReadOnePullRequest: the test, whole)
    def test_a_conflict_on_its_branch_wakes_a_waiting_checks_step_and_one_on_another_branch_does_not(self):
        # the waits the checks block records and the match `factory pr checks` writes, against the real event's data
        waits = tuple(tomllib.loads((ROOT / "plugins/factory/sdlc/blocks/ci-checks.toml").read_text())["waits"])
        listed = {"number": 4, "url": URL, "headRefName": "factory/fix", "headRefOid": "h1", "baseRefName": "main",
                  "mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY"}
        gh = self.gh({"pr list": [listed, {**listed, "number": 5, "headRefName": "factory/other"}],
                      "api -X": {"object": {"sha": "b1"}}})
        got = events.read(self.base, "main", set(events.PR_STATES), gh=gh, conflicts=lambda base, head: True)
        self.assertEqual([(e.name, e.data["branch"]) for e in got],
                         [("pr.conflicted", "factory/fix"), ("pr.conflicted", "factory/other")])
        wait = runlog.Wait(waits, {"branch": "factory/fix"})
        self.assertEqual([wait.wakes(e.name, e.data) for e in got], [True, False])
```

```python
# engine/tests/test_scenarios.py  (Scenario: a new test, after test_a_conflict_in_the_lane_goes_back_to_the_sync_and_lands)
    async def test_a_checks_step_waiting_for_ci_ends_conflict_when_main_moves_under_it(self):
        # task 808's case with the base moved after the push: CI has not started on the pull request when main moves
        # into a conflict with it, and the forge's record of its base stays where it was; the wait hears the conflict,
        # the step's read asks git against main as it is now, and the run goes to its sync with no person asked
        self.behave(T_1=["shared"])
        self.forge.hold_ci(True)
        async with self.worker:
            await self.current()
            run_id = await self.start("T-1")
            await self.watch(lambda: self.ran(run_id)[-1:] == ["checks"] and runlog.waiting(runlog.get(run_id)),
                             "its checks step waits for CI", run_id)
            self.main_moves("shared.txt", "the shared file\nmain was here\n")  # another change took the same line
            await self.watch(lambda: "sync" in self.ran(run_id)[self.ran(run_id).index("checks"):],
                             "the checks step ends and the run goes to its sync", run_id)
            self.forge.hold_ci(False)
            await self.answer(run_id, "approve-merge")
            await self.land(run_id)
            await self.ended(run_id)
        run = self.assert_landed(run_id, "T-1")
        first = next(s for s in run.steps if s.step == "checks")
        self.assertEqual(first.cause, "conflict", self.story(run_id))
        self.assertFalse(first.person)
        ran = self.ran(run_id)
        self.assertEqual(ran[ran.index("checks"):][:2], ["checks", "sync"])
        self.assertEqual(self.on_main().count("was here"), 2)  # both sides kept
```

`docs/factory-sdlc.md`, the events paragraph (line ~173), as it will read:

> `pr.conflicted` fires only once git, asked in the checkout, conflicts merging the head into the base too, the base
> branch where it is now (the forge's ref, read once a read), never where the pull request last recorded it, which
> stays behind when the branch moves with no push to the head: the forge's flag can lag after a push, so one git
> merges clean is `pr.behind`, and one git cannot be asked about yet, or whose base cannot be read, fires nothing.

and in the checks paragraph (line ~1293), "so a head with no checks is asked of git (`events.git_conflicts`, the read
the lane's own build makes)" becomes "so a head with no checks is asked of git against its base branch as it is now
(`base_sha`, from the branch's own ref, never the pull request's record of its base; `events.git_conflicts`, the read
the lane's own build makes)".

## Principles

- principles.reuse: reuses the forge port's `pushed` (the branch's ref now), its GitHub adapter, `events.git_conflicts`, 808's `conflict` route and the stand-in forge; weighed GraphQL `baseRef.target.oid` (would replace `gh pr view`'s read for one field) and REST `pulls/N` `base.sha` (the same stale record). The one new file is the port's conformance suite, which did not exist.
- principles.a-flow: no flow, step or block changes; the checks block's `conflict` outcome and route stay 808's.
- principles.generic: the port names a branch and a commit, not GitHub; the contract holds every forge adapter to the same base, and names no project.
- principles.root-cause: the root cause is one wrong mapping (`base_sha` ← `baseRefOid`) read by both readers; the class (a port fact filled from a field that means something else) is closed by deriving `base_sha` from the port's own "where a branch is now" and by a conformance case every adapter must pass with a base that moves.
- principles.simple: three code changes (the adapter's mapping, the event reader's base, the field list); the stand-in learns only what the cases need (a base record that moves on a push, CI held, a configured workflow).
- principles.prior-art: Zuul and GitHub's merge queue test a change against the branch tip at the time they test it, never the base the change recorded; Gerrit's mergeability check is computed against the target branch's current tip. Taken: ask against the tip now. Left: their own merge of the two, which the lane already builds.
- principles.scales: one base read per base branch per event read, however many pull requests are open; a new forge is a new contract class.
- principles.a-setting: no value to tune: the base is a fact read from the forge.
- principles.one-owner: "where a branch is now" is owned by `Forge.pushed`; `PullRequest.base_sha` derives from it in the adapter and the event reader reads it there; `baseRefOid` is named only in the adapter's comment that says why it is never read.
- principles.one-pattern: no page.
- principles.decision-first: no page or report; the checks step's words are 808's.
- principles.no-magic-values: no wait, timer or count is added; the step is woken by `pr.conflicted`, and the scenario drives CI's start with a switch and events, never a sleep.
- principles.code-over-agent: no agent step is added or changed; reading the base is code.

## Constraints & Verification

- `baseRefOid` appears in no code but the adapter's comment that says why it is not read (`grep -rn baseRefOid plugins engine runtime` finds `merge/github.py` only). The stand-in forge serves it, as GitHub does, so a reader that went back to it fails the contract.
- `merge/checks.py` does not change: it reads `pr.base_sha`, which is now right.
- `events.read` imports `merge.github` inside the `PR_STATES` branch: a top-level import is a cycle (`merge.checks` imports `events`).
- A base branch the forge does not have is `""`: the checks step's 75 with its reason, and no event from the reader. A base ref the forge cannot be read for raises `ForgeError`: the checks step names the forge, the reader raises `EventReadError`. Never a guess from `baseRefOid`.
- `events.new` is unchanged: a stand is news when its name or head changes (see Open Questions).
- The base is read after the pull request in `pull_request`, never before (a tip older than the view could miss a move).
- No new port method, no setting, no flow or block change.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `GitHub.test_a_base_that_moved_after_the_last_push_is_read_at_its_new_tip` | `tests/test_forge_port.py` | unit (conformance) | fails on today's adapter (it returns the stand-in's recorded base); passes after |
| 2 | `GitHub.test_an_open_pull_requests_base_sha_is_where_its_base_branch_is` | `tests/test_forge_port.py` | unit (conformance) | an open pull request's `base_sha` is main's tip |
| 3 | `GitHubTests.test_a_pull_request_is_read_into_the_model` | `tests/test_merge.py` | unit | `base_sha` comes from the base branch's ref |
| 4 | `GitHubTests.test_the_base_commit_is_the_base_branchs_tip_never_the_pull_requests_record_of_it` | `tests/test_merge.py` | unit | `baseRefOid` never asked; a missing ref is `""`, a failed read is a `ForgeError` naming the forge; a merged one asks nothing |
| 5 | `test_git_is_asked_against_the_base_branch_as_it_is_now_never_the_pull_requests_record` | `tests/test_flow.py` | unit | git asked against the ref's tip, the id carries it, a base the forge lacks fires nothing, a failed ref read is an `EventReadError` |
| 6 | `test_how_a_factory_pull_request_stands_is_an_event_each_time_it_changes`, `test_a_conflict_the_forge_says_is_sent_to_repair_only_once_git_says_so_too`, `test_a_stand_github_has_not_worked_out_yet_forgets_nothing_and_a_closed_pr_is_forgotten` | `tests/test_flow.py` | unit | unchanged promises, the base now from the ref |
| 7 | `test_a_conflict_on_its_branch_wakes_a_waiting_checks_step_and_one_on_another_branch_does_not` | `tests/test_pr_events.py` | unit | unchanged promise, the base now from the ref |
| 8 | `Scenario.test_a_checks_step_waiting_for_ci_ends_conflict_when_main_moves_under_it` | `engine/tests/test_scenarios.py` | end-to-end (engine) | the waiting checks step ends `conflict` with no person, the run goes to sync and lands |
| 9 | the existing `Scenario` tests and `ChecksTests` | `engine/tests/test_scenarios.py`, `tests/test_merge.py` | end-to-end, unit | unchanged: the stand-in's new base record and routes break none |

Fixtures reused: `StandinForge` (tests/forge_standin.py), `Scenario` and its `main_moves`, `watch`, `assert_landed`
(engine/tests/test_scenarios.py), `Runner` and `RAW_PR` (tests/test_merge.py), the fake `gh` of the event tests
(`FAKE_GH_EVENTS`, `self.gh`).

## Implementation Checklist

1. [x] Change `PR_FIELDS` and `GitHubForge.pull_request` in `plugins/factory/sfactory/merge/github.py` as shown.
2. [x] Update `Forge.pull_request`'s docstring in `plugins/factory/sfactory/merge/forge.py`.
3. [x] Update the `base_sha` comment in `plugins/factory/sfactory/merge/model.py`.
4. [x] Change `read` in `plugins/factory/sfactory/events.py`: its docstring's first paragraph and the `PR_STATES` block.
5. [x] Change `tests/forge_standin.py`: `check_runs`, `pr_json`, the `pr create` branch, the new workflows route of its `api` answers, the `fcntl` import and `StandinForge.hold_ci`.
6. [x] Create `tests/test_forge_port.py` as shown.
7. [x] Update `RAW_PR`, add `REF` and replace the two `GitHubTests` tests in `tests/test_merge.py`.
8. [x] Replace the three event tests, add the new one and `EventTests.calls` in `tests/test_flow.py`.
9. [x] Update the conflict-wakes test in `tests/test_pr_events.py`.
10. [x] Add the scenario test to `engine/tests/test_scenarios.py`.
11. [x] Update the two paragraphs of `docs/factory-sdlc.md`.
12. [x] Run the tests named in Testing Approach (`python3 -m unittest tests.test_forge_port tests.test_merge tests.test_flow tests.test_pr_events`; `(cd engine && python -m unittest tests.test_scenarios)`) and fix what they report.

## Acceptance Criteria

- [x] `tests/test_forge_port.py` `GitHub.test_a_base_that_moved_after_the_last_push_is_read_at_its_new_tip` fails against the adapter as it was (base from `baseRefOid`) and passes after.
- [x] `GitHubForge.pull_request` fills `base_sha` of an open pull request from `pushed(base)`, read after the view, and asks GitHub for no `baseRefOid` (test 4).
- [x] `events.read` asks git against the base branch's tip read through `GitHubForge.pushed`, once per base branch a read, and its `PR_STATES` ids end with that tip (test 5).
- [x] A waiting checks step whose pull request comes into conflict because main moved ends `conflict` with no person, and the run goes to sync and lands (`engine/tests/test_scenarios.py`, test 8).
- [x] `grep -rn baseRefOid plugins engine runtime` finds `plugins/factory/sfactory/merge/github.py` only.
- [x] `docs/factory-sdlc.md` says git is asked against the base branch as it is now, in the events and the checks paragraphs.

## Open Questions

- [x] Should a moved base with the same stand (still `pr.conflicted` on the same head) fire again? Decided no: `events.new` keeps a stand's news to its name and head (the existing test holds that `b1` → `b2` on the same conflicted head is not news). The case that wakes the step, clean or behind at one base and conflicting at the next, changes the name and fires; a step that starts waiting on a head already in conflict finds it on its own first read. Firing on every move of main would also raise support's `pr.behind` items again each time.
- [x] One read of the pull request and one of the base ref, or a single GraphQL query? Decided two calls: `gh pr view` stays the one reader of a pull request, and the ref read is the port's existing `pushed`; one more REST call per open pull request read is well inside the forge's rate limit.
- [x] Does a run already waiting like this need freeing? Decided no (the approver agreed): none open now (task 789's run was freed by hand on 29 Dec); runs pinned to an older build keep its behaviour until they end, as for 808.
- [x] The event's id carries the base tip, and the same conflict on the same head does not fire again when main moves: which is it? Both, in one sentence (now in `events.py`'s module docstring): the id ends with the tip git was asked against, so it names the exact fact, but news is judged on the name and the head alone (`events.new`), so the same stand on the same head is not news again each time the base moves, and what wakes a waiting step is a change of stand (clean at one tip, conflicting at the next). Tested by `test_a_base_that_moves_is_news_only_when_the_stand_on_the_head_changes` (`tests/test_flow.py`), added at the approver's ask.
- [x] The order that bit task 789 (the conflict event already fired before the checks step begins to wait): the step's own first read, against the base as it is now, ends it `conflict` with no event. Tested by `ChecksTests.test_a_conflict_already_told_before_the_step_waits_ends_it_on_its_own_first_read` (`tests/test_merge.py`), added at the approver's ask, through the real pieces (the GitHub adapter over the stand-in forge, the event reader, git); a test below the engine, since no step lies between `open-pr` and `checks` where an engine scenario could move main without a race. It fails on the code before this change with 789's symptom (`pr.behind`).
