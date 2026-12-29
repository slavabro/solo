#!/bin/sh
# The repo the step works in: a task file, the inputs the merge report is given (no checks: the full tests run at
# landing), and an out folder to save in.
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
cat > in/looks.md <<'LOOKS'
The orders page at 1280 and 390 wide, light and dark: the status filter sits above the table; nothing scrolls sideways.
LOOKS
cat > in/tiers.md <<'TIERS'
The evals tier: no case selected for this change (it touches no skill, flow or block).
TIERS
cat > in/review-gate.md <<'REVIEW'
Review of commit abc123: no finding at the bar (code, designer). One nit: the filter's label could say "Status".
REVIEW
cat > in/diff.md <<'DIFF'
--- a/shop/orders.py
+++ b/shop/orders.py
@@
-def orders(): return ALL
+def orders(status=None): return [o for o in ALL if status in (None, o.status)]
DIFF
git add -A
git commit -qm start
