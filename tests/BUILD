# A file's address names its owning target, in the plugin's folder (`f.py:../code`): its own folder has no BUILD.
# isolation.py puts this checkout's `factory` first on PATH (a flow step a test runs calls it): `python -m sfactory`.
python_sources(name="helpers", sources=["*.py", "!test_*.py"],
               overrides={"isolation.py": {"dependencies": ["plugins/factory/sfactory/__main__.py:../code"]}})

# The unit tests of every area, each run in a sandbox with what its imports bring. A test that reads a file no import
# brings names it here, so it is in the sandbox and a change to it runs that test; one that reads the whole
# repository belongs in repo/.
# The modules a run pinned to the gate from before #899 names (each re-exports its test from repo/): never
# run here. They go when no open run is pinned to a commit before that change.
PINNED_GATE = ["test_values_guard.py", "test_at_once_guard.py", "test_flow_ids_guard.py", "test_name.py",
               "test_nothing_unused.py", "test_stores.py", "test_launcher.py"]
python_tests(name="pinned-gate", sources=PINNED_GATE, skip_tests=True)

# A test that lists a folder of Python names its area whole: the plugin's code (`plugins/factory:code`), or the engine's
# and the runtime's text (`engine:text`, `runtime:text`), which brings none of their imports. Else its sandbox holds the
# folder in part and the scan passes having read nothing: tests/repo/test_scans_declared.py fails on one that does not.
PLUGIN, ENGINE, RUNTIME = "plugins/factory:code", "engine:text", "runtime:text"
python_tests(
    name="tests",
    sources=["test_*.py", *(f"!{f}" for f in PINNED_GATE)],
    overrides={
        "test_skillcheck.py": {"dependencies": ["//:docs", "//:settings", "//:manifest", PLUGIN, ENGINE]},
        "test_engine_install.py": {"dependencies": ["//:home"]},
        "test_agentresult.py": {"dependencies": [":fixtures"]},
        "test_ci.py": {"dependencies": [":fixtures", "//:github"]},
        "test_ci_suites.py": {"dependencies": ["plugins/factory/sfactory/ci/unitrunner.py:../../code"]},  # by path
        "test_ci_triggers.py": {"dependencies": [":fixtures"]},
        "test_clihelp.py": {"dependencies": [PLUGIN, ENGINE, "//:github"]},
        "test_confighome.py": {"dependencies": ["//:docs"]},
        "test_cost.py": {"dependencies": ["//:home"]},
        "test_delivery.py": {"dependencies": ["//:home", PLUGIN]},
        "test_deploy.py": {"dependencies": ["//:docs"]},
        "test_design_system.py": {"dependencies": [PLUGIN, ENGINE]},
        "test_endings.py": {"dependencies": [PLUGIN, RUNTIME]},
        "test_endings_real_failures.py": {"dependencies": [":fixtures"]},
        "test_endings_sources.py": {"dependencies": [PLUGIN, ENGINE]},
        "test_fleet.py": {"dependencies": ["//:home"]},
        "test_flow_causes.py": {"dependencies": [":fixtures"]},
        "test_gate_contract.py": {"dependencies": [ENGINE]},
        "test_gh_one_way.py": {"dependencies": [PLUGIN, ENGINE]},
        "test_goals.py": {"dependencies": ["//:docs"]},
        "test_inputs.py": {"dependencies": ["//:home", "//:docs"]},
        "test_layering.py": {"dependencies": [PLUGIN, RUNTIME]},
        "test_look_browser.py": {"dependencies": [":fixtures"]},
        "test_look_port.py": {"dependencies": [":fixtures"]},
        "test_one_end.py": {"dependencies": [PLUGIN, ENGINE]},
        "test_one_parser.py": {"dependencies": [PLUGIN, ENGINE]},
        "test_one_reader.py": {"dependencies": [PLUGIN, ENGINE, RUNTIME]},
        "test_one_store_open.py": {"dependencies": [PLUGIN, ENGINE, RUNTIME]},
        "test_page_scripts.py": {"dependencies": [ENGINE, "//:settings"]},
        "test_reports.py": {"dependencies": [":fixtures", PLUGIN, ENGINE]},
        "test_retry_rule.py": {"dependencies": [PLUGIN, ENGINE]},
        "test_settings_kinds.py": {"dependencies": [PLUGIN, ENGINE]},
        "test_specs.py": {"dependencies": [":fixtures"]},
        "test_starters.py": {"dependencies": ["//:home"]},
        "test_step_waits.py": {"dependencies": [PLUGIN]},
        "test_starts.py": {"dependencies": [PLUGIN, ENGINE]},
        "test_suite_rule.py": {"dependencies": [PLUGIN]},
        "test_terminals.py": {"dependencies": ["//:home"]},
        "test_test_servers_kit.py": {"dependencies": [ENGINE, RUNTIME]},
    },
)
resources(name="fixtures", sources=["fixtures/**/*"])

# The tests whose subject is the whole repository: the gate runs them on every change ([verify] commands), never here.
python_sources(name="repo-helpers", sources=["repo/*.py", "!repo/test_*.py"])
python_tests(name="repo", sources=["repo/test_*.py"], skip_tests=True)
