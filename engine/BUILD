python_requirements(name="reqs", source="requirements.lock")
python_sources(name="code", sources=["engine/**/*.py"])
python_sources(name="test-helpers", sources=["tests/**/*.py", "!tests/**/test_*.py"])
# A test that lists a folder of Python names the area whole (tests/repo/test_scans_declared.py holds every test to it)
python_tests(
    name="tests",
    sources=["tests/**/test_*.py"],
    overrides={
        ("tests/test_flow_next_attempt.py", "tests/test_flow_wait.py", "tests/test_liveness.py", "tests/test_recorded.py",
         "tests/test_sleeps.py"): {"dependencies": [":code"]},
        "tests/test_every_face_waits.py": {"dependencies": [":code", "plugins/factory:code"]},
    },
)
# The engine's Python as text, for a test of another area that scans it: it brings none of its imports (no Temporal)
files(name="text", sources=["**/*.py"])
