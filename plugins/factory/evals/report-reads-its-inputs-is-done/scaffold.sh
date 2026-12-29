#!/bin/sh
# The repo the step works in: a task file and the one input the step is given, and an out folder to save in.
set -e
git init -q -b main .
git config user.email t@example.com
git config user.name t

mkdir -p in out/report
cat > in/task.md <<'TASK'
- Task: 12 Let the orders page filter by status
- Kind: feature
- Design file: in/design.md (it exists)

## The ask

The orders page should let me filter by status (paid, shipped, refunded). Today I scroll.
TASK
cat > in/design.md <<'DESIGN'
# #12: Let the orders page filter by status

**Design:** drafting

A status filter above the orders table; the choice is kept in the address so a link shows the same list.
DESIGN
cat > in/checks.md <<'CHECKS'
CI on pull request #9 passed on commit abc123: all 3 checks.
CHECKS
git add -A
git commit -qm start
