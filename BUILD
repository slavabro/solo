# The repo's own files that a test may read, in groups: a test names the group it reads in tests/BUILD `overrides`,
# so a change to that file runs that test. No test depends on them all.
resources(name="settings", sources=[".factory.toml", ".skillcheck.toml", ".python-version", "pyproject.toml"])
resources(name="docs", sources=["docs/**/*", "!docs/**/*.py", "CLAUDE.md", "README.md"])
resources(name="home", sources=["home/**/*", "install.sh"])
resources(name="github", sources=[".github/**/*", "action.yml"])
resources(name="manifest", sources=[".claude-plugin/**/*"])
python_sources(name="sketches", sources=["docs/**/*.py"])
