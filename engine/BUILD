python_requirements(name="reqs", source="requirements.lock")
python_sources(name="code", sources=["engine/**/*.py"])
# The dev server's pin is in the compose file, which tests/devserver.py reads
python_sources(name="test-helpers", sources=["tests/**/*.py", "!tests/**/test_*.py"],
               overrides={"tests/devserver.py": {"dependencies": [":infra"]}})
# What the engine's code and tests read by its path: the compose file and Temporal's config, the lock as a file (`:reqs`
# brings its packages, not the file), the histories the replay tests read. A module that names one declares it in its
# own entry, so every sandbox that holds the module holds the file
resources(name="infra", sources=["infra/**/*"])
resources(name="lock", sources=["requirements.lock"])
resources(name="histories", sources=["tests/histories/*.json"])
# A test that lists a folder of Python names the area whole (tests/repo/test_scans_declared.py holds every test to it)
python_tests(
    name="tests",
    sources=["tests/**/test_*.py"],
    overrides={
        ("tests/test_flow_next_attempt.py", "tests/test_liveness.py", "tests/test_recorded.py", "tests/test_sleeps.py"):
            {"dependencies": [":code"]},
        "tests/test_flow_wait.py": {"dependencies": [":code", ":histories"]},
        ("tests/test_flow_engine.py", "tests/test_support.py"): {"dependencies": [":histories", "//:home"]},
        "tests/test_endings_faces.py": {"dependencies": [":histories"]},
        ("tests/test_actions.py", "tests/test_backlog_engine.py", "tests/test_config_live.py", "tests/test_flows_desk.py",
         "tests/test_pin.py", "tests/test_scenarios.py"): {"dependencies": ["//:home"]},
        "tests/test_every_face_waits.py": {"dependencies": [":code", "plugins/factory:code"]},
        "tests/test_desk_design.py": {"dependencies": ["//:docs"]},
        "tests/test_pins.py": {"dependencies": [":lock", ":infra"]},
        # its child imports the plain tests' helper by a path it builds (sys.path.insert), which no import names
        "tests/test_isolation.py": {"dependencies": ["tests/test_runlog.py"]},
        # DeskRestartTest runs the desk as its service does (`python -m engine.desk`), a module no import names
        "tests/test_desk.py": {"dependencies": ["engine/engine/desk/__main__.py:../../code"]},
        # test 17 runs a module as a service (`python -m engine.logsetup tests.servicefixture`), a module no import names
        "tests/test_run_reads.py": {"dependencies": ["engine/tests/servicefixture.py:../test-helpers"]},
    },
)
# The engine's Python as text, for a test of another area that scans it: it brings none of its imports (no Temporal)
files(name="text", sources=["**/*.py"])
