python_sources(name="code", sources=["factory_runtime/**/*.py"], dependencies=[":data"])
resources(name="data", sources=["factory_runtime/**/*", "!factory_runtime/**/*.py", "!**/__pycache__/**"])
python_sources(name="test-helpers", sources=["tests/**/*.py", "!tests/**/test_*.py"])
python_tests(name="tests", sources=["tests/**/test_*.py"])
