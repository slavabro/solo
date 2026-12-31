python_sources(name="code", sources=["factory_runtime/**/*.py"], dependencies=[":data"])
resources(name="data", sources=["factory_runtime/**/*", "!factory_runtime/**/*.py", "!**/__pycache__/**"])
python_sources(name="test-helpers", sources=["tests/**/*.py", "!tests/**/test_*.py"])
# A test that lists a folder of Python, or has a function list one it gives it (contract.check), names the area whole
# (tests/repo/test_scans_declared.py holds every test to it)
python_tests(
    name="tests",
    sources=["tests/**/test_*.py"],
    overrides={
        ("tests/test_binaries.py", "tests/test_module_contract.py", "tests/test_endings_module.py"):
            {"dependencies": [":code"]},
        "tests/test_module_is_generic.py": {"dependencies": [":text"]},  # the package's decisions and its own tests
    },
)
# The runtime's Python as text, for a test of another area that scans it: it brings none of its imports (no Temporal)
files(name="text", sources=["**/*.py"])
