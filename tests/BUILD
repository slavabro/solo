python_sources(name="helpers", sources=["*.py", "!test_*.py"])

# The unit tests of every area, each run in a sandbox with what its imports bring. A test that reads a file no import
# brings names it here, so it is in the sandbox and a change to it runs that test; one that reads the whole
# repository belongs in repo/.
# The modules a run pinned to the gate from before #899 names (each re-exports its test from repo/, or is empty): never
# run here. They go when no open run is pinned to a commit before that change.
PINNED_GATE = ["test_values_guard.py", "test_at_once_guard.py", "test_flow_ids_guard.py", "test_name.py",
               "test_nothing_unused.py", "test_stores.py", "test_launcher.py", "test_suite_rule.py"]
python_tests(name="pinned-gate", sources=PINNED_GATE, skip_tests=True)

python_tests(
    name="tests",
    sources=["test_*.py", *(f"!{f}" for f in PINNED_GATE)],
    overrides={
        "test_skillcheck.py": {"dependencies": ["//:docs", "//:settings", "//:manifest"]},
        "test_engine_install.py": {"dependencies": ["//:home"]},
    },
)
resources(name="fixtures", sources=["fixtures/**/*"])

# The tests whose subject is the whole repository: the gate runs them on every change ([verify] commands), never here.
python_sources(name="repo-helpers", sources=["repo/*.py", "!repo/test_*.py"])
python_tests(name="repo", sources=["repo/test_*.py"], skip_tests=True)
