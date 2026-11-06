# Billing rules

1. All money arithmetic uses exact decimal values. Prices arrive as strings such as `"19.99"`.
2. Each line is `qty × unit_price`, minus its percentage discount, then rounded to
   2 decimal places using **round half up** (0.005 becomes 0.01).
3. Net = sum of the rounded line amounts.
4. Tax = net × tax_rate, rounded to 2 decimal places using round half up.
5. Total = net + tax, returned as a string with exactly two decimals, e.g. `"118.00"`.
6. An invoice with no lines totals `"0.00"`.
7. A negative quantity is invalid and raises `ValueError`.
