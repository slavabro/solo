# CI on every project: see it, and choose where it runs

The factory shows every project's CI the same way, whatever CI system runs it: where it runs and why, whether each
place can take jobs, what is queued or stuck, and each pipeline as stages left to right with the gate as its own
shape. A project that declares `[ci]` is also **steered**: you give an order of places to try, and CI control keeps
CI on the first healthy one, moves it when that goes down, and brings it back.

Settings: [`.factory.toml` `[ci]`](factory-toml.md). Design and what comes next: [designs/ci.md](designs/ci.md).
Code: `plugins/factory/sfactory/ci/` (standard library), `engine/engine/workflows/ci.py`, `engine/engine/desk/ci_pages.py`.

## Words

| Word | Means |
|------|-------|
| **CI system** (provider) | What runs the jobs: GitHub Actions today. Everything above it reads one model, so another system is one new provider class |
| **Target** | A place jobs can run. `hosted`: the CI system's own runners (they cost its minutes). `pool`: runners on your own machines, found by a label (free) |
| **Order** | The targets in order of preference. CI runs on the first healthy one |
| **Health** | Whether a target can take jobs now: a pool while at least one of its runners is online; GitHub's hosted runners while GitHub reports no Actions outage. Once refused by GitHub on billing, it stays down until a run there starts, a person sets the order, or `[ci] refused_retry_minutes` passes and it is tried once |
| **Pipeline** | One run of one workflow on one commit; its jobs, where each ran, how long it waited for a runner and how long it took |
| **Stage** | Jobs that became ready together: a job made ready after one of the stage before it finished may need it and starts the next stage; one made ready while that stage was still going shares it. Read from when each job became ready and ended, so it holds for any CI system without reading its workflow files |
| **Gate** | The job merge and deploy wait for (`[ci] gate`, e.g. FamilyOffice's `CI OK`): drawn as ◆ |
| **Stuck** | A job queued past `stall_minutes` that nothing will take, or a run the CI system refused |

## What a run means

A run is read the same way for every project, and the project's own words make it plainer (`.factory.toml`):

```toml
[ci]
plumbing = ["CI retry", "skills / runner"]   # workflows or jobs that only run CI itself: folded away, never a stage

[[ci.stages]]                                # in order; each claims jobs by name (globs)
name = "Checks"
jobs = ["SDLC", "Reuse PR proof", "skills / Skills"]

[[ci.stages]]
name = "Tests"
jobs = ["Python Lint*", "Temporal Tests", "Database Tests", "Frontend Tests"]

[ci.checks]                                  # what a job proves, by name (glob): shown beside it
"Python Lint*" = "lint, then every standalone test"
```

- The provider's own router (`Pick runner`) is always plumbing.
- A job none of the stages claims goes into a stage of the jobs that became ready with it, named after what it holds.
  The gate (`[ci] gate`) always stands last, as ◆.
- A job run across a matrix (`Engine (linux)`, `Engine (macos)`) is one check with its variants. A test suite split into
  shards (`[ci.suites]`, below) is one check with a variant for each shard.
- **Usual** is the median of the same check in the last 10 passing runs of the same workflow on the default branch
  (none from fewer than three); a check at 1.5 times its usual and a minute more is marked ▲ slower than usual.
- The run's first sentence is the decision: `CI OK passed: all 9 checks passed in 2 min 01 s (usual 3 min 42 s)`, or
  `Failed: Engine (macos); 5 other checks passed`.

## How CI control decides

Every minute (the engine's `ci/control` schedule, which exists while some project declares `[ci]`), for each
project that declares `[ci]`:

1. **Choose.** The first healthy target in the order. A target in use that goes down keeps CI for
   `fail_over_minutes` (a pool rebuilding its image, a blip at GitHub), then the next healthy one takes over; a target the CI
   system *refuses* to start jobs on (GitHub's billing: Actions minutes or the spending limit) loses CI at once, since waiting
   does not bring it back, and stays down for three hours after the last refusal, because the failed runs stop being evidence once
   CI has moved off the target (without that CI would flap back on its own and be refused again). When an
   earlier target is healthy again, CI moves back at once. When none is healthy, CI stays and jobs wait in the
   queue: they never run nowhere.
2. **Route.** When the choice changed, it is written where the CI system reads it before any runner exists, and the
   move is recorded with its reason (the project's Changes on the Desk; `factory ci status`).
3. **Rescue.** A job left queued on a target CI moved away from, or a run the CI system refused while CI was
   somewhere that couldn't take it, has its run re-run once: a re-run is placed again. Only the newest run of a
   workflow on a branch is re-run. Nothing is re-run in a project whose jobs don't follow the router.

The order in force is the live one (set on the Desk or with `factory ci use`), else `[ci] order`. `factory ci use
default` (or the Desk's "Back to .factory.toml's order") drops the live one.

Examples: `["pool", "hosted"]`: the free pool first, GitHub's runners while it is down (FamilyOffice).
`["hosted", "pool"]`: GitHub's runners, your own while GitHub is down or out of minutes. `["pool"]`: only your own;
jobs wait while it is down.

## GitHub Actions

Routing lives in repository variables, because GitHub reads a job's `runs-on` before any runner exists (with no
minutes left, no hosted job could run to make the decision):

| Variable | Holds | Written by |
|----------|-------|------------|
| `FACTORY_CI_TARGET` | the target new runs go to | CI control |
| `FACTORY_CI_LIGHT`, `FACTORY_CI_HEAVY` | that target's `runs-on`, as JSON, for short jobs and for test tiers | CI control |
| `FACTORY_CI_ORDER` | a live order (`pool,hosted`); absent: `.factory.toml` | the Desk, `factory ci use` |

**The router** (`.github/workflows/factory-ci-router.yml`, written by `factory ci init` from `[ci]`) is the first job
of every workflow. It reads the variables once per run, so every job of a run lands on the same target; before CI
control first sets them it uses the order's first target, and a fork's pull request always runs on the first hosted
target, never on a pool. Its job is named `Pick runner`. Every other job:

```yaml
jobs:
  runner:
    uses: ./.github/workflows/factory-ci-router.yml
  tests:
    needs: runner
    runs-on: ${{ fromJSON(needs.runner.outputs.heavy) }}   # or .light for short, single-threaded jobs
```

`factory ci check` (run it in the repo's CI) fails when the router differs from what `[ci]` gives, or when a job
names its runner itself, which would leave it behind when CI moves. A reusable workflow takes the router's output as
an input (`runs-on: ${{ fromJSON(inputs.runs-on) }}`).

It also fails when a workflow a pull request starts lacks the factory's concurrency at its top level (the check prints
it word for word):

```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.event_name == 'pull_request' && format('pr-{0}', github.event.pull_request.number) || github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

A new push to a pull request cancels its older runs. A push (the default branch, the lane's candidates) is a group per
branch that never cancels: a run that started finishes, and of the pushes waiting behind it only the newest runs,
because GitHub replaces a waiting run with a newer one and the newest commit's run tests every commit before it.
Nothing needs a verdict on every commit of the default branch: a release ships the newest that passed, and the lane
reads the newest base commit CI has a verdict on. Each lane candidate has a branch of its own (`lane/<n>`), so each is
tested. A repo with an older block is told to replace it. The router and the suites set none: their
caller's group covers them. A cancelled run is never red for the head after it: CI is judged on the head's own commit,
where a run that goes or passed after the cancel stands for the check, and a cancelled run makes no CI event.

`gh` is the only credential: the user's login on the machine that runs the engine (variables and re-runs need write
access to the repo; reading runners needs admin, as GitHub requires).

## On the Desk

- **CI** (in the menu): every project the engine serves — where its CI runs and whether that is healthy, its order,
  what is stuck, its own runners online, a link to its Settings — then the newest runs across projects. Each run's
  **Progress** names its stages in order with their state, `Checks ✓ → Tests ▶ running → CI OK ◆`: a stage that passed
  shows its shape, any other says its state in a word too.
- **A project's CI**: the finding first, then where CI runs (its targets and their health, and the order as buttons
  that switch it at once, live), its **Settings**, what is stuck with what to do, its runs and its runners.
- **Settings** is one form for the project's `[ci]`: the order the file gives, fail-over and stuck times, the gate,
  each target's labels, its stages, what each check proves and its plumbing. **Review changes…** shows each change
  before → after; **Open the PR** saves them as one PR to `.factory.toml` (and the router workflow when its fallback
  changes), which applies once merged. A line you didn't change is kept exactly as written, comments included.
- **A run**: the decision first, then each stage as a table of its checks with what each proves, its variants and
  its time against its usual; the time line and the mechanics folded away.

A project without `[ci]` is shown, not steered: its page says what to add.

## The record of runs

No face asks the CI system. The factory keeps a copy of each project's CI (`sfactory/ci/store.py`, `ci-runs.db` in the
state folder): its runs for the record's window (engine.toml `retention_days`), each run's jobs, a re-run's earlier
attempts, and what the CI system last said of where runs go (the routing, the runners, each target's health, the
default branch's newest commit and its tests). A projection: the CI system is the record, and the copy is rebuilt by
reading it again.

- **One reader on a clock.** The `ci` feed (`engine/feedkinds.py`, one per project on a forge: a local checkout has
  no CI system to read, and its faces ask as before; `sfactory/ci/feed.py` is its read) keeps the copy, as every feed keeps its source's (docs/designs/platform.md §5): pull at its interval, a full
  read of the window at its reconcile interval, and a GitHub `workflow_run` event pushes a read where push is on. So
  what the faces cost the CI system does not grow with the pages open, the people looking or the history's length.
- **A read asks only what is behind.** Nothing going on is told by one call (no held run is unfinished, and the runs
  started since the newest held one are as held); the whole picture (the runs going, their jobs, the routing, the
  runners) is asked while something goes on, on a pushed event and on a full read. CI control's tick asks the CI
  system itself, as it acts on what it reads, and keeps what it read (`control.keep`), so a project it steers is
  listed once a tick and not again by its feed. The newest commit's tests are asked again when the branch moved or
  that commit's runs changed. What the one call cannot see, a run of before the newest held one run again by hand
  while nothing else goes on, shows at the next pushed event or full read.
- **Every face reads the copy** through the same port (`sfactory/ci/held.py`): the CI pages, a run's page, the Tests
  part, the API's `ci` and `tests` reads. A change to the copy tells the Desk, which pushes the pages that show it. A
  run the copy does not hold (older than the window, or started since the last read) is asked of the CI system once.
  `factory ci status` and `factory ci pipeline` read the copy while a feed keeps it on this machine (its last read is
  younger than its reconcile interval), and the CI system itself otherwise. A copy its feed could not bring up to
  date says so in the snapshot's `error`, with why.
- **Flows ask the CI system itself.** What a step, the lane, CI control or support acts on is never the copy
  (`providers.for_project`).
- **A new copy fills by itself.** Each read of the feed asks one round of the finished runs whose jobs it does not
  hold yet (`control.fill`, the newest first), so usual times and the week's figures fill in the background and no
  view waits on them or asks for them.

## Commands

| Command | Does |
|---------|------|
| `factory ci status [--json]` | where CI runs and why, each target's health, runners, recent pipelines with their stages, what is stuck, the last changes; the default branch's newest commit and its tests; then the Tests part ("The full tests" below; `--json` carries it under `tests`) |
| `factory ci pipeline ID [--json]` | one pipeline's stages and jobs |
| `factory ci use pool,hosted` · `factory ci use default` | the live order; CI control routes by it at once |
| `factory ci tick` | one pass of CI control now (what the engine does every `poll_seconds`) |
| `factory ci init` | write the router workflow from `[ci]`, the suite workflow when `[ci.suites]` declares a suite, and the test workflows' triggers ("What starts them" below) |
| `factory ci check` | `[ci]` is valid, every job follows the router, every pull request workflow cancels its superseded runs, nothing but the factory starts the full tests, and no part of them runs only on a pull request while they start on none; exit 1 with each problem |

## The full tests

A project's **full tests** are one unit, owned by `sfactory/ci/fulltests.py` (`of`), and every reader takes it from
there: the start, the measures, the CLI, the API and the Desk. They are:

- **the workflows the CI system names as them** (`Provider.full_tests`). On GitHub Actions: the workflows a push to a
  lane branch (`lane/**`) starts, where the lane has always tested its candidate. A docs check on pull requests, a
  retry workflow (`workflow_run`), a reusable one (`workflow_call`) or a CodeQL scan is never started by a lane push, so
  it is never taken for them, whether or not it calls the router;
- **their checks**, as their newest finished run on any branch reported them;
- **the gate** (`[ci] gate`), when one is named: the one check the verdict waits on; with none, every check decides.

Every start runs all of them today; naming groups of them later is an added argument to `Provider.start` whose default
is all, so no caller changes. A build's own named tests (`factory verify`, the tests the build skill names) are the
build's, not this unit: nothing here starts, waits on or measures them.

Each case reads in one sentence on every face: the usual ("The full tests are 1 workflow (CI), 14 checks; every check
decides."), a gate, no CI configured ("a change has no full tests: it lands on its review"; with a gate, it can never
pass), CI in a system the factory has no port for (its checks on the default branch's newest commit decide, but the
factory cannot start, measure or move them; the step and the lane wait on them), a CI that runs but has no workflow
known as them (the CI system's own advice, `Provider.full_tests_rule`: on GitHub Actions, add `lane/**` to the
workflow's push branches; until then every run on a commit counts), and not read. Whether CI runs here is one rule
(`fulltests.runs_here`: the port's answer, else checks on the default branch's newest commit), which the step and the
lane act on and every face shows.

### Starting them

One CI-port call starts them: `Provider.start(commit, name)`. It starts nothing on a commit that has a run of them,
going or ended: a commit is tested once, and the CI system's own record of the commit is the rule, so a result from
the lane, an earlier test step or a pull request's own trigger is kept. Running a red commit again is `rerun`'s,
never `start`'s. GitHub Actions starts them with a push of the commit to `lane/<name>`, which the test workflows'
`lane/**` push trigger runs on, and the push carries the commit's change: the branch first stands where the change
starts (the commit's merge base with the default branch, or its parent once it is on it), on a commit that changes
nothing and says `[skip ci]` (GitHub's words for a push that starts no workflow), and the next push moves it to the
commit. GitHub reads a push's `paths` and `paths-ignore` between its before and after, so a workflow with those filters
starts exactly when the change touches what it tests. A branch made right at a commit GitHub already has (a pull
request's head) would carry no change at all, and such a workflow would start nothing. A branch already at the commit
is a start on its way, and nothing is pushed again. A refusal for good (a branch rule, no permission: `merge/gitrepo.py` `refused`, the one
reading of git's words) is `StartRefused`; a CI system it could not reach is a `ProviderError`, and the step runs again.
Its other half, `Provider.forget(name)`, drops what a start left under a name once nothing reads it (on GitHub Actions,
the `lane/<name>` branch): the lane calls it for a change's names when it lands, is put out or is closed, and for the
default branch's name once its newest commit has checks; "Run the full tests" calls it for its own name when the pull
request is merged or closed. Those are early drops; the net under them is the landing's pass: `Provider.names_left()`
lists the names a start left something under (on GitHub Actions, the `lane/*` branches), and each pass forgets those of
a pull request no longer open, however it ended (`merge/lane.py` `sweep`; the landing's look counts them as work, so its
hourly schedule runs it). A name whose pull request is open, and the default branch's, are kept. `forget` returns only
once the name is dropped: a drop the CI system refuses for good (a protected `lane/*` ref, a token that may push and
not delete) is `ForgetRefused`, said by the pass and never said dropped, and kept in the CI port's memory
(`ci/<project>.json`, key `refused_drops`, `ci/control.py` `refuse_drop`; never the lane's store, whose format is its
version's), which the landing read and the full-tests read show in every face (`refused_drops`: the Desk's lane part
and the CI page's Tests part say "Not dropped", `factory pr queued` and `factory ci status` "NOT DROPPED", the API's
landing and Tests reads carry it, each with one sentence, `merge/lane.py` `refused_words`: whose pull request it was, what the CI system kept
in its own words, and that a person ends it by deleting it or lifting what protects it); the landing's look counts such a name as no work, so one stuck name never
starts a landing every hour, and a later pass that drops it (or finds it dropped by hand) lets the record go. `Provider.started_as(run)` reads a run back to the name it was started under, which is
how the measures tell where a run happened, never by a CI system's branches.

Who calls it:

- **the lane** (`factory pr lane`), under the pull request's number: each built candidate (the start is its one push
  to `lane/<n>`, which publishes it; a push of the lane's own over an older candidate would carry what the base moved
  by, not the change), a head already current with main, and the default branch's newest commit when it has no tests (it reached
  main outside the lane) and reads as work by the rule below (not docs-only, and CI runs here), without holding the
  queue on it. A start the CI system refused for good is kept on the
  queue's entry and the lane holds, trying that start again first on each pass until it goes through.
- **A wait for a commit's verdict ends on state.** Checks that give no verdict with none still going (no check at
  all, or every check done and the gate's not among them) are red once every run of the full tests on the commit has
  ended (`Provider.ended`, read by `checks.settle`, the one rule the lane and "Run the full tests" share): no verdict
  is coming, whatever kept the run from giving one (the CI system could not read the commit's own CI files, the run
  ended before any job, every job was skipped). The runs are asked only then; a verdict or a check still going never
  asks. A commit no run ever shows on is not ended by this rule.
- **"Run the full tests"** (`factory:ci-checks`, `factory pr checks`), under `pr-<number>` (`lane/pr-<number>`): the
  pull request's head when it has no checks, then it waits on that commit (`{"commit": <head>}`). A refusal for good
  ends it with the word `refused`, which the shipped flows route to the run's end, never to an agent step.

A commit with no checks is read one way by both (`merge/checks.py` `without_checks`): docs-only (`[merge] docs_only`)
passes, no CI configured passes unless `[ci] gate` names a check (which can then never pass), and otherwise its tests
are started. Each reading names its reason (`why`: `docs-only`, `no-ci`). The default branch's newest commit is read by
it too (`merge/lane.py` `untested_reading`, its files against the commit before it, every page of them), so a docs-only
commit or a project with no CI is no work for the lane, and the CI page words the same reason.

### Where they run, and how to move them

`fulltests.places` reads the flows in force (the config branch once the project moved), by role, never by a block's
name: **at landing, always** (the step of role `lands`, the lane), then **each "Run the full tests" step** (role `ci`)
a flow places, with the step after it. The landing's run cannot be removed: every change lands through the lane, and
only its run, on the change on top of main as it is now, proves what lands. The shipped delivery flows (feature
delivery, quick change, design to main) leave the full tests to the landing: their merge question no longer waits for
them, and says they run at landing.

Moving them is the live flow change, with no action of its own: the flow's draft, then publish (`flow.change`).

| Face | Place it before the merge question | Move it | Take it out |
|---|---|---|---|
| Desk | The flow's page → "Add a step" → "Run the full tests" → its stage, "Where in the stage": after `open-pr` → "Add to the draft" → "Review and change it live…" | The step's panel, "Place in the flow": "↑ Earlier", "↓ Later" or "Move to stage", then "Review and change it live…" | The step's panel: "Remove Run the full tests from the flow", then "Review and change it live…" |
| API | `POST /projects/{project}/flows/draft/add` with `process=feature-delivery`, `op=insert`, `block=factory:ci-checks`, `stage=<n>`, `after=open-pr`; then `POST /projects/{project}/flows/draft/publish` with `process=feature-delivery` | `draft/add` with `op=move`, `step=<id>`, `to=earlier`, `later` or a stage index; then `draft/publish` | `draft/add` with `op=remove`, `step=<id>`; then `draft/publish` |
| CLI | `factory engine do draft-add project=<p> process=feature-delivery op=insert block=factory:ci-checks stage=<n> after=open-pr`, then `factory engine do draft-publish project=<p> process=feature-delivery` | `factory engine do draft-add project=<p> process=feature-delivery op=move step=<id> to=earlier`, then `draft-publish` | `factory engine do draft-add project=<p> process=feature-delivery op=remove step=<id>`, then `draft-publish` |

Every run started after the publish reads the new placement. `factory sdlc check` warns, and the live change refuses,
two placements: "Run the full tests" with no step of role `opens_pr` before it (it tests the run's pull request; the
block's `needs_before`), and a project whose flows queue changes with no step of role `lands` in any flow (the queue's
`needs_elsewhere`). Placing it after the queue is allowed: it tests the head once more, and the week's "test step" row
shows what that costs.

### A failed landing

A change whose full tests fail at landing (after their one re-run) is put out with the word `checks`, and its run goes
back to the build with the failed jobs' log, which follows implement-feature's "When the tests failed": fix the code,
never the test's strictness. The log, with the round's commits named by role, is the step's cause, so the same tests
failing again read as the same failure and the engine asks continue or stop (never an approval question). After the
fix the yes at the merge question stands (`factory pr unasked`), whatever files the fix needed, unless
`[landing] ask_after_failed_tests` is true.

### This week's measures

`sfactory/ci/measure.py` `week()` reads the last seven days from records the factory already holds: the copy of the
project's CI ("The record of runs"), the lane's queue and the run log. A figure whose source could not be read says
"not read" and why, never 0.

A finished run's jobs and earlier attempts are asked of the CI system once and held in the copy as each answer comes,
keyed by the run and its attempt, so a read cut short keeps what it read. The feed's read asks them; a face that reads
the copy asks nothing, and one that reads the CI system itself (a machine with no feed) asks as the feed does. One
read asks at most one round of calls about the finished runs it does not hold, side by side: `[at_once] remote` calls, the most the forge takes at once (`ci/control.py` `Round`). A run's jobs
are one call; its earlier attempts are what the CI system says they cost (`Provider.attempts_calls`: on GitHub, three
for each earlier attempt, the attempt, its jobs and its failed jobs' log), asked one after another; a run that alone
costs more than a round is read by a round of its own. The runs still going change, and are asked at every read. The
week's list itself is read side by side too (`gh.py` `api_all`, the one pager): GitHub's first page says how many runs
there are, and the rest are asked at once; a list that changed meanwhile is read again in order. GitHub gives at most
1,000 runs of a filtered list however many it counts (`ci/github.py` `FILTERED_RUNS`, from its documentation), so no
page past that is asked; a list that came back with fewer runs than GitHub counted is read on from its oldest run
(`created` up to that run's time), so a week of more than 1,000 runs is read whole. More than 1,000 runs created in
one second, which GitHub gives no way past, fail the read in words: the figures then say "not read" and why, never
the 1,000 as the week's. A read therefore costs
the list and at most one round of calls, and waits about as long as the longest run's calls in turn, however many runs
the week holds, so no face, API caller or Desk stop waits on a cold copy. (Measured on this project, 846 runs: reads
of jobs took 9 to 12 s each; the read that reached the re-runs' attempts and logs took 38.5 s, inside an agent's box
that refuses the log's download host, before attempts were charged their calls.) The CI page's snapshot asks its runs' jobs side by side the same way. Until every run of the week is read, the CI
system's figures say "N of M runs read so far" and the next read goes on from there; never a partial sum shown as the
week's. A pipeline's usual times read the same way: the runs whose jobs are held.

| Figure | From |
|---|---|
| Test runs per landed change (the aim: 1, plus 1 for each fix round) and job-minutes, by place: landing, test step, pull request, the default branch, elsewhere | the CI system's runs, jobs and earlier attempts; the lane's queue (which commits the landing judged, how many landed) |
| On the clock and waiting for a runner (median, slowest) | the CI system's runs and jobs |
| From your yes to landed (median, slowest) | the lane's queue and the run log (the person's last yes at the approval the change was queued on; one that passed on its own is left out) |
| Landings whose tests failed, fix rounds per landed change, runs that reached "go on or stop" | the CI system's runs; the run log and each step's kept causes |
| Re-runs: the flaky list (a check that failed and then passed on the same commit, by check and by the test its log names) and the jobs the world ended | the CI system's earlier attempts (whoever asked for the re-run) |
| The lane now (waiting, the longest wait) and landings an hour it can do (`[landing] candidates` × an hour ÷ the median test at landing) | the lane's queue, the clock figure and the setting |

The flaky list names a test by the failure lines of the runners in `sfactory/ci/testnames.toml` (unittest, pytest, go
test, jest), read once when the attempt is first read: the copy holds the tests a log names, never the log. A
runner it does not hold gets the list by check only, until an entry is added there.

### The settings that steer them

One Tests form, the same on the Desk, the API and the CLI (`fulltests.SETTINGS`), each with its home and the action
that changes it. Two homes cannot change in one save, so each home has its own group:

| Setting | Home | Changed by |
|---|---|---|
| `[ci] provider`, `order`, `gate`, `pull_requests` | the code (`.factory.toml`): a pull request | `ci-settings` (CI's own settings form) |
| `[landing] ask_after_failed_tests`, `candidates` | live (`factory/config`): the next run, the lane's next pass | `settings-set` |
| Re-runs before a red check counts | fixed, shown with why: red checks run again once, a job the world ended once (the once-per-cause rule; `landing.reruns` is retired), and the flaky list names every flake it would hide | none |

`[ci] pull_requests` ("Full tests on pull requests", default false) turns on a start on every push to a pull request
too ("What starts them" below). Turn it on only for a project that takes pull requests from outside its flows
(contributors, a bot), so their tests show before anyone looks; the flows' own pull requests are tested at landing and
where a flow places the tests. On the Desk it is the "When the full tests start" select in CI's settings form; the
Tests form shows it in its code group.

### What starts them

The factory owns two things in each workflow of the full tests (the ones `Provider.full_tests` names), and nothing
else: **the `push` branch list**, which is the lane's branches only (`['lane/**']`, where `Provider.start` pushes; a
`branches-ignore` under `push` goes too, as GitHub takes one or the other), never the default branch, which moves by
fast-forward to a commit the lane already tested and keeps its checks; and **whether `pull_request` is there**, only
when `[ci] pull_requests` is true. Turned on, a workflow without `pull_request` gains one filtered on the default
branch, and the factory's `CONCURRENCY` when it has no `concurrency` of its own (one with its own is refused, naming
the block to put in its place); an existing `pull_request` is kept as written. Add the push's `paths` filters to it by
hand if you want them: copying filters written for another event is a guess. Every other event, filter, comment and
YAML anchor (`paths-ignore`, `tags`, `schedule`, `workflow_dispatch`, `workflow_call`, `merge_group`) stays as you wrote
it. A rewrite that would drop a line defining an anchor a kept line uses is refused: define it on a kept line first.
A workflow that is not the full tests (a CodeQL scan, a docs check on pull requests, a retry) is never written.

- **Who writes them:** `factory ci init` (in a checkout), and every save of CI's settings (`ci-settings`, on every
  face), whose pull request rewrites them beside `.factory.toml` and the router. A save that changes no value still
  opens that pull request when a workflow differs: it rewrites only the triggers, the fix `check` names, from the Desk,
  the API or the CLI. The confirm page lists each workflow it rewrites, with what starts the full tests in it now and
  after (`Provider.trigger_words`, which names a `branches-ignore` beside the branches, so a rewrite that only drops
  it still reads differently).
- **What holds them:** `factory ci check` names each workflow of the full tests that also starts them on a push to
  another branch or on every push to a pull request, one that does not start them on pull requests when
  `pull_requests` asks it, one the factory cannot rewrite, and a workflow on `workflow_run` of them whose `branches`
  match no lane branch (a deploy on `branches: [main]`): it would never start again, so have it listen for `lane/**`
  or start it another way. With `pull_requests` off it also names each job or step of the full tests whose `if:` holds
  only on a pull request (it needs `github.event_name == 'pull_request'` in every way it can hold), which never runs
  now (`Provider.never_run_problems`); a condition the reading cannot be sure of (a function, a negation) is left out. The Tests sentence on every face makes its promise ("They start only where the factory
  starts them") only when none of their own workflows breaks it, and otherwise names the first that does, by its
  sentence (a problem's first line, as the port's contract makes it: `providers.problem_sentence`; a block to copy
  after it is for `check` and the refusal); a workflow on `workflow_run` of them is left to `check`.
- **When a rewrite is refused:** while any open run of the project waits for CI on a branch the new triggers never
  start (a test step recorded before the full tests started through the CI port waits on its pull request's branch;
  `ci/control.py` `branch_waits`, read from this machine's run log). `init`, the save and its preview name each run, a
  line each, and the way out: stop each from its run's page (Stop), or let CI run on its branch, then try again.
  Nothing is written meanwhile.
- **What stays told:** `ci.failed` and `ci.passed` are CI's verdict on the default branch's newest commit, wherever
  the factory ran it ([factory-sdlc.md](factory-sdlc.md), "Events from GitHub"), so support's `ci` cases on the
  default branch raise and clear as before; when one workflow has more than one run on that commit, its newest is
  the verdict. A support `ci` case of the full tests' workflows open on a pull request's branch can no longer be
  cleared by a run there once the default branch's workflows no longer start them on pull requests: support's sweep
  closes it then (a fact the sweep hands the support core, which closes it), with the reason "this project's full
  tests no longer run on pull requests", and a note under the confirm page of a save that turns those starts off says
  how many it will close. Another workflow's case on that branch (a docs check that still runs on pull requests)
  stays.

### The read on every face

The API's `tests` read (`/projects/{project}/tests`), `factory ci status` (and `--json` under `tests`) and the CI page's
"Tests" part show the one read (`fulltests.read`), led by the week's headline; each flow's page opens with where its
changes have their full tests run.

### A commit that reaches main another way

A commit merged by the forge's button or pushed by hand has no checks. Releases read it `none` (not shippable: the
deploy keeps the newest commit that passed); the lane does not hold on it (`base_ci` reads the commit before); the CI
page and `factory ci status` say "main's newest commit (abc1234) has no tests yet: the landing starts them", and the
API's `ci` read carries `tip` and `tip_ci = "none"`. The landing flow's next pass (a change queued, a rollout's end,
or its hourly net) starts its tests under the default branch's name (`lane/<default branch>` on GitHub Actions). A
commit the landing will not start says why instead, by the rule's reason: `docs-only` ("has no tests, and needs
none", marked "» No tests needed", never passed) or `no-ci` ("no CI runs here, so nothing starts them"). A commit
the lane landed carries its candidate's result, because main moves by fast-forward to the commit the lane tested:
main's newest commit reads passed with no run on main.

### Proven: the conformance suite

`tests/ci_contract.py` `StartContract` holds every CI system's `start` to one contract, run against the stand-in CI
system and against GitHub Actions over real git: a commit started once under one name, a commit with a result never
started, a refusal for good told apart from a CI system it could not reach, a start that needs only a commit and
a name, a run read back to the name it was started under, `forget` dropping what a start left, the landing's
sweep forgetting the names of pull requests no longer open (twice is no error; an open one's are kept), and a drop
refused for good raised to the caller and never said dropped.

## Adding

- **A CI system:** a `Provider` subclass in `sfactory/ci/` (reads: pipelines, jobs, runners, health, the routing
  state; changes: route, set the order, re-run; the router files and their check; the full tests: `full_tests`,
  `full_tests_rule`, `start`, `started_as`, `forget`, `names_left`, `attempts`, `attempts_calls`; `tests_on` and `ended` are the base class's, over `pipelines_where`) and its name in `PROVIDERS`. Its `start` and `ended` pass `StartContract` (`tests/ci_contract.py`). The
  model, policy, graph, CLI, engine and Desk need no change.
- **A test runner the flaky list reads:** one `[[runner]]` entry in `sfactory/ci/testnames.toml` (its pattern, a sample
  failure line and the test it names); `tests/test_ci_measure.py` holds every entry to its sample.
- **A kind of target:** a `Kind`, its keys in `settings.TARGET_KEYS`, and how each provider places jobs on it and
  tells its health.

## Test suites in shards

A check that is a test suite can be declared in `[ci.suites.<name>]` ([factory-toml.md](factory-toml.md#ci)), and then no
number of jobs and no list of tests is written anywhere: the suite's units are found on each run, the shard count is
`ceil(measured total / budget_seconds)` (never past `max_shards`; with no timings yet, the ceiling), and the units are
balanced by their measured seconds, longest first. Every shard computes its own share from the same inputs. The runs'
timings are kept by CI, and a final job proves the shards together ran every unit exactly once, failing otherwise.
`factory ci shard count | run | verify` are the three steps, and `factory ci init` writes the reusable workflow that runs them as
three jobs (`plan`, the `shard` matrix, `verify`), from `[ci.suites]`, for a job that `uses:` it; `factory ci check` fails
when it was edited or a declared suite has no caller. The caller must grant `actions: read` (the plan job reads the last
successful run's timings, wherever it ran: the full tests run where a flow starts them, not on the default branch; a called workflow cannot hold more than its caller), and its runners need `gh`; design and proofs: [designs/test-sharding.md](designs/test-sharding.md).
