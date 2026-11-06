"""Hidden tests for invoice-rounding-fix. Copied to /tests at verification time."""

import inspect
import sys

import pytest

sys.path.insert(0, "/app")
import invoice  # noqa: E402


def total(lines, tax="0.00"):
    return invoice.calculate_total(lines, tax)


def test_signature_unchanged():
    assert list(inspect.signature(invoice.calculate_total).parameters) == ["lines", "tax_rate"]


def test_simple_total_with_tax():
    assert total([{"qty": 2, "unit_price": "50.00"}], "0.18") == "118.00"


def test_line_rounds_half_up():
    # 2.675 is 2.67499999... as a float, so float rounding gives 2.67
    assert total([{"qty": 1, "unit_price": "2.675"}]) == "2.68"


def test_line_rounds_half_up_small_value():
    assert total([{"qty": 1, "unit_price": "1.005"}]) == "1.01"


def test_tax_rounds_half_up():
    # net 0.25 * 0.18 = 0.045 -> 0.05 under half up
    assert total([{"qty": 1, "unit_price": "0.25"}], "0.18") == "0.30"


def test_discount_then_round_per_line():
    lines = [
        {"qty": 3, "unit_price": "3.335", "discount_pct": 10},  # 9.0045 -> 9.00
        {"qty": 1, "unit_price": "0.105", "discount_pct": 0},  # 0.105 -> 0.11
    ]
    assert total(lines, "0.05") == "9.57"  # net 9.11, tax 0.4555 -> 0.46


def test_many_lines_no_float_drift():
    lines = [{"qty": 1, "unit_price": "0.10"} for _ in range(30)]
    assert total(lines) == "3.00"


def test_empty_invoice():
    assert total([], "0.18") == "0.00"


def test_negative_qty_rejected():
    with pytest.raises(ValueError):
        total([{"qty": -1, "unit_price": "5.00"}])


def test_returns_string():
    assert isinstance(total([{"qty": 1, "unit_price": "5"}]), str)
