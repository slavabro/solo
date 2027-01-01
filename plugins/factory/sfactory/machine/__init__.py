"""`factory machine …`: set up and leave a machine (docs/designs/machines.md). Run on the machine itself; the same
configuration gives the same steps, in the factory's order of stages.

Setup installs the tools each part needs (tools.toml, a project's or this machine's [machine.tools]) and fetches
missing secrets from the secret store ([machine.secret_store]); teardown makes sure the store has them first.

A part is `factory`, `<owner>/<repo>:production` or `<owner>/<repo>:dev`. Setup runs the factory first, then
production, then dev; teardown the reverse. A project's part is its `.factory.toml [machine.<role>]`.
"""
