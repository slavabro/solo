"""The tests whose subject is the whole repository: the gate runs them on every change (`[verify] commands`,
`python3 -m unittest discover -s tests/repo -t tests`), and the project's test tool skips them (tests/BUILD)."""
