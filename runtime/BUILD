python_sources(name="code", sources=["factory_runtime/**/*.py"], dependencies=[":data"])
resources(name="data", sources=["factory_runtime/**/*", "!factory_runtime/**/*.py", "!**/__pycache__/**"])
# The golden runs' process files and recordings, which tests/process_golden.py reads by its path: a module that names
# them declares them in its own entry, so every sandbox that holds the module holds them
resources(name="fixtures", sources=["tests/fixtures/**/*"])
python_sources(name="test-helpers", sources=["tests/**/*.py", "!tests/**/test_*.py"],
               overrides={"tests/process_golden.py": {"dependencies": [":fixtures"]}})
# A test that lists a folder of Python, or has a function list one it gives it (contract.check), names the area whole
# (tests/repo/test_scans_declared.py holds every test to it)
python_tests(
    name="tests",
    sources=["tests/**/test_*.py"],
    overrides={
        ("tests/test_binaries.py", "tests/test_module_contract.py", "tests/test_endings_module.py"):
            {"dependencies": [":code"]},
        "tests/test_module_is_generic.py": {"dependencies": [":text"]},  # the package's decisions and its own tests
        # it loads a worker definition by its name (`tests.bad_sandbox_workflows:DEFINITION`), which no import names
        "tests/test_replay_check.py": {"dependencies": ["runtime/tests/bad_sandbox_workflows.py:../test-helpers"]},
        # it runs the bindings' folder printer as a product's bundler does (`python -m factory_runtime.live.bindings.web`),
        # a module no import names
        "tests/test_live_client.py":
            {"dependencies": ["runtime/factory_runtime/live/bindings/web/__main__.py:../../../../code"]},
    },
)
# The runtime's Python as text, for a test of another area that scans it: it brings none of its imports (no Temporal)
files(name="text", sources=["**/*.py"])
