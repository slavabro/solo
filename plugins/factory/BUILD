# The plugin's code reads its data at run time (flows, blocks, catalogs, skills): a sandbox holds it with the code.
python_sources(name="code", sources=["**/*.py"], dependencies=[":data"])
resources(name="data", sources=["**/*", "!**/*.py", "!**/BUILD", "!**/__pycache__/**"])
