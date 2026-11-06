#!/bin/bash
# Reference solution. Used by the `oracle` agent to prove the task is solvable.
cat > /app/invoice.py <<'EOF'
"""Invoice total calculator."""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def _money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def line_total(qty, unit_price, discount_pct=0):
    if qty < 0:
        raise ValueError("qty must be >= 0")
    subtotal = Decimal(qty) * Decimal(str(unit_price))
    discounted = subtotal * (Decimal(1) - Decimal(str(discount_pct)) / Decimal(100))
    return _money(discounted)


def calculate_total(lines, tax_rate):
    """Return the invoice total as a string with exactly two decimals.

    lines: list of dicts with keys qty (int), unit_price (str), discount_pct (number, optional)
    tax_rate: str, e.g. "0.18"
    """
    net = sum((line_total(**line) for line in lines), Decimal("0"))
    tax = _money(net * Decimal(str(tax_rate)))
    return f"{net + tax:.2f}"
EOF
