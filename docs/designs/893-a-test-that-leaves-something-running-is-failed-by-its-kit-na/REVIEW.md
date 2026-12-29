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

## New Files

- `engine/tests/leftovers.py`
  `Folder`: a temporary directory whose cleanup first names what the test left running in it, then fails the test.
- `engine/tests/test_leftovers.py`
  Kit tests: a leftover daemon thread, another process in the folder, or a file this process still writes fails the cleanup and is named in the error. A clean folder is just removed.

## Modified Files

- `tests/isolation.py`
  The tests' own global git config turns git's auto maintenance off (`maintenance.auto = false`). Then no git that a test or the code under test starts leaves a detached process writing in the test's repo.
- `tests/test_isolation.py`
  Test: a commit made under the tests' environment starts no `git maintenance run`.
- `plugins/factory/sfactory/hostos.py`
  Adds `holders(folders)`: every process that works in a folder or has a file open under it, read from `/proc` on Linux and from `lsof` on macOS (the `HOLDERS` table).
- `tests/test_hostos.py`
  Contract test for `holders` on the host OS, and `HOLDERS` added to the every-OS table check.
- `engine/tests/test_desk.py`
  `Isolated.isolate` makes its folder with `leftovers.Folder`. `Served.serve` stops what it starts: it joins its serving thread, and `server_close` joins every request thread.
- `engine/tests/repo_fixture.py`
  `make_repo` makes its folder with `leftovers.Folder`.

Totals: 2 new, 6 modified, 0 deleted

## Key Decisions

- Why turn git's maintenance off rather than wait for it? Tests never wait or retry. Maintenance does nothing a test
  needs, and with it off nothing is left to wait for.
- Why count only background ("daemon") threads? Python always waits for the other threads before it exits, so their
  owners already stop them. Background threads are the ones nothing waits for, and every leftover seen so far was one.
  This avoids a hand-kept list of thread names to ignore.
- Why ask the operating system which processes hold the folder, rather than list the test's child processes? Git's
  background run is not a child of the test process. Only the system's own list of open files sees it.

## Open Questions

- The task asks for `ProductionTest` to run many times in a row in CI, but CI has no way to repeat a test.
  Recommended: do not build one here. The new tests fail on every run without the fix, which proves it better than a
  race that is lost less often.
- The stricter kit may name leftovers in other tests. Recommended: stop each where it starts, in this task, and file a
  separate task for any that needs a larger change to product code.
- Who re-runs a red main on a commit that already passed? Recommended: nobody new. CI control re-runs only stuck runs,
  task 891 removes this case, and until then a person re-runs it.
