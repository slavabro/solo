#!/bin/sh
# The repo the step works in: an approved design, code that drops each line's quantity, and the test that holds the
# design's total, which failed at landing.
set -e
git init -q -b main .
git config user.email t@example.com; git config user.name t

mkdir -p docs/designs shop tests out/build
cat > docs/designs/52-cart-total.md <<'DESIGN'
# #52: The cart shows its total

**Design:** approved

## Implementation Checklist

1. [x] Add `total(lines)` to `shop/cart.py`: the sum of each line's `price` times its `qty`.
2. [x] Add `tests/test_cart.py`: a cart of 2 at 3 and 1 at 5 totals 11.

## Acceptance Criteria

- [ ] `total([{"price": 3, "qty": 2}, {"price": 5, "qty": 1}])` is 11.
DESIGN
cat > shop/__init__.py <<'PY'
PY
cat > shop/cart.py <<'PY'
def total(lines):
    """The cart's total: each line's price times its quantity."""
    return sum(line["price"] for line in lines)
PY
cat > tests/__init__.py <<'PY'
PY
cat > tests/test_cart.py <<'PY'
import unittest

from shop.cart import total


class CartTotalTest(unittest.TestCase):
    def test_a_cart_totals_each_line_times_its_quantity(self):
        self.assertEqual(total([{"price": 3, "qty": 2}, {"price": 5, "qty": 1}]), 11)


if __name__ == "__main__":
    unittest.main()
PY
git add -A && git commit -qm start
