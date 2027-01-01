# The plugin's code reads its data at run time (flows, blocks, catalogs, skills): a sandbox holds it with the code.
# A module that names another file of the checkout by its path declares it in its own entry, which replaces the
# target's `dependencies` (so each keeps `:data`): every test that runs the module then has it.
python_sources(
    name="code",
    sources=["**/*.py"],
    dependencies=[":data"],
    overrides={
        "sfactory/engine.py": {"dependencies": [":data", "engine:infra", "//:home"]},  # the compose file, home/bin/factory
        "sfactory/org.py": {"dependencies": [":data", "//:home"]},  # home/skills
    },
)
resources(name="data", sources=["**/*", "!**/*.py", "!**/BUILD", "!**/__pycache__/**"])
