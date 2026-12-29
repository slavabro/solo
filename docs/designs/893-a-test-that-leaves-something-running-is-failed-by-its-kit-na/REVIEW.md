# Review: #893 — A test that leaves something running is failed by its kit, naming it

**Design:** [design.md](design.md)

## What This Does

It removes the cause of the red main on 29 Dec and makes the next leftover fail in the test that made it, on every run,
not once in fifty runs somewhere else.

- The cause: since git 2.47, every commit, fetch and push ends by starting a background git maintenance run. That run
  keeps writing in the test's repo after the command has returned. A test that finished quickly removed its folder
  while git was still working there.
- The fix for it: the tests' own git settings (which already shield tests from this machine's git settings) turn that
  background maintenance off. Every git a test starts has finished by the time it returns.
- The fix for the class: the test kits that make a test's folders check, just before removing one, whether anything
  the test started still runs. That means a background thread, another process working in the folder, or a file still
  open for writing. If so, the kit fails that test and names what was left.
- The served Desk kit now waits for its own threads and requests to finish, so the new check cannot itself become the
  next flaky failure.
- What the check found was stopped where it starts, and some of that is product code, not only tests. When the Desk
  closes, it now ends every open live page stream (including one that opens just after the close) and waits for the
  reads it was making behind the pages. So a person stopping `factory desk` waits for any read still under way before
  it exits.

## New Files

- `engine/tests/leftovers.py`
  `Folder`: a temporary directory whose cleanup first names what the test left running in it, then fails the test.
- `engine/tests/test_leftovers.py`
  Kit tests: a leftover daemon thread, another process in the folder, or a file this process still writes fails the cleanup and is named in the error. A clean folder is just removed. A removal that fails with nothing left gives its own error, one that fails with something left names what was left, and a second cleanup does nothing.

## Modified Files

- `tests/isolation.py`
  The tests' own global git config turns git's auto maintenance off (`maintenance.auto = false`). Then no git that a test or the code under test starts leaves a detached process writing in the test's repo.
- `tests/test_isolation.py`
  Test: a commit made under the tests' environment starts no `git maintenance run`.
- `plugins/factory/sfactory/hostos.py`
  Adds `holders(folders, within)`: every process that works in a folder or has a file open under it, read from `/proc` on Linux and from `lsof` on macOS (the `HOLDERS` table). The caller gives the time limit, so the test kit's check reads no setting a test may change. Adds `reaped()`: waits until every process started detached from this process has ended.
- `tests/test_hostos.py`
  Contract test for `holders` on the host OS, the macOS `lsof` output read from a sample on every OS (CI runs only Linux), a test of `reaped`, and `HOLDERS` added to the every-OS table check.
- `engine/tests/test_desk.py`
  `Isolated.isolate` makes its folder with `leftovers.Folder`. `Served.serve` stops what it starts: it joins its serving thread, closes the Desk, and `server_close` joins every request thread. Deploy tests hold each upgrade on a pipe they own, let it go and wait for its process to exit, then `hostos.reaped` (departure from the first design, which only reaped: the deploy ran in a unit or session of its own and outlived the test on a CI runner). A test that the reads behind the pages end when asked.
- `engine/tests/repo_fixture.py`
  `make_repo` makes its folder with `leftovers.Folder` and registers its removal as soon as it makes it.
- `engine/tests/test_activities.py`, `test_ci_desk.py`, `test_desk_design.py`, `test_desk_links.py`, `test_flow_desk.py`, `test_line_desk.py`, `test_live_reads.py`, `test_ops.py`, `test_production.py`, `test_rescue.py`, `test_server.py`
  Each drops its own registration of `make_repo`'s folder removal, which `make_repo` now does itself. One line each.
- `engine/engine/desk/server.py`
  When the Desk closes, it now ends every open live page stream instead of leaving it to a failed write, waits for the reads under way behind its pages, and joins the helper threads its engine loop started.
- `engine/engine/readings.py`
  The reads behind the pages keep track of the threads they start, and can be waited for when the Desk closes.
- `runtime/factory_runtime/live/core/hub.py`
  The live hub can be closed. Closing it ends every open view, including one that watches nothing, and a view asked for after the close ends at once.
- `runtime/factory_runtime/live/bindings/threaded.py`
  A live stream ends once its view has been closed, instead of waiting for its next write to fail.
- `runtime/factory_runtime/live/testing/conformance.py`
  The hub's contract gains three cases: closing ends every view, a view that watches nothing, and a view asked for after the close.
- `runtime/tests/test_live_stream.py`
  A stream waiting for its next frame ends when the hub closes, and one opened after the close ends at once.
- `engine/tests/test_live_desk.py`
  The live-stream tests rely on the Desk's close to end their streams and reads.

Totals: 2 new, 24 modified (13, plus the 11 one-line test changes), 0 deleted; the design and this page aside

## Key Decisions

- Why turn git's maintenance off rather than wait for it? Tests never wait or retry. Maintenance does nothing a test
  needs, and with it off nothing is left to wait for.
- Why count only background ("daemon") threads? Python always waits for the other threads before it exits, so their
  owners already stop them. Background threads are the ones nothing waits for, and every leftover seen so far was one.
  This avoids a hand-kept list of thread names to ignore.
- Why ask the operating system which processes hold the folder, rather than list the test's child processes? Git's
  background run is not a child of the test process. Only the system's own list of open files sees it.
- Why change the live hub and the Desk in this task? With the new check, three live-page tests hung: nothing on the
  server's side could end an open stream, so the Desk could not shut down cleanly. A person decided at the build to fix
  it here (`Hub.close`), with no timeout and no background thread as a way out. At the review the hub also learned to
  end a stream that watches nothing and one that arrives just after the close, so shutdown can never hang on either.
- Why does the Desk wait for its reads, and hostos for its detached processes, instead of the tests finding those
  threads by name? Whoever starts a thread is the one that knows it. A test that rebuilt a thread's name from rules
  kept elsewhere would silently stop working when a name changed.

## Open Questions

- The task asks for `ProductionTest` to run many times in a row in CI, but CI has no way to repeat a test.
  Recommended: do not build one here. The new tests fail on every run without the fix, which proves it better than a
  race that is lost less often.
- The stricter kit may name leftovers in other tests. Recommended: stop each where it starts, in this task, and file a
  separate task for any that needs a larger change to product code.
- Who re-runs a red main on a commit that already passed? Recommended: nobody new. CI control re-runs only stuck runs,
  task 891 removes this case, and until then a person re-runs it.
