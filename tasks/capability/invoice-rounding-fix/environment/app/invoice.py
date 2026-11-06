"""Invoice total calculator."""


def line_total(qty, unit_price, discount_pct=0):
    if qty < 0:
        raise ValueError("qty must be >= 0")
    subtotal = qty * float(unit_price)
    discounted = subtotal * (1 - float(discount_pct) / 100)
    return round(discounted, 2)


def calculate_total(lines, tax_rate):
    """Return the invoice total as a string with exactly two decimals.

    lines: list of dicts with keys qty (int), unit_price (str), discount_pct (number, optional)
    tax_rate: str, e.g. "0.18"
    """
    net = sum(line_total(**line) for line in lines)
    tax = round(net * float(tax_rate), 2)
    return f"{net + tax:.2f}"
