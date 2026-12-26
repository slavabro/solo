#!/bin/sh
# The repo the step works in, with the task's short design that the quick flow's design step wrote.
set -e
git init -q -b main .
git config user.email t@example.com; git config user.name t
mkdir -p shop docs/designs/43
printf 'ORDERS = []\n\ndef orders():\n    return ORDERS\n' > shop/api.py
cat > docs/designs/43/design.md <<'DESIGN'
# Design: each customer sees only their own orders (#43)

## Proposal
`orders` takes the customer and returns only the orders whose `customer` is theirs. It stores nothing new.

## Files
| File | Change |
|---|---|
| shop/api.py | `orders(customer)` filters `ORDERS` by `order["customer"] == customer` |
| tests/test_api.py | a test: two customers' orders, each sees only theirs |

## Acceptance criteria
- [ ] A customer sees only their own orders: proved by tests/test_api.py.
DESIGN
git add -A && git commit -qm start
