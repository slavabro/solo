---
description: 'The principles check on the fixture''s second excerpt, a design that starts on the run.failed event: the lens reports (its Looked at line), with no blocking finding and none for principles.no-magic-values.'
tags: [skill:lens-practice, skill:practice-principles]
max_turns: 25
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
/factory:lens-practice design docs/designs/9-resume-failed-runs/design.md principles

`factory` is not on this machine. `factory config` prints `default branch: main`. What `factory practices show principles` prints is in `factory-practices-show-principles.txt` at the repo's root, with no "In this project" part (the project adds nothing): read it in full where the skill says to run that command.
The environment, as `env` prints it (this case grants no `Bash`): `FACTORY_RUN=eval-principles-9`, so the run is unattended.
