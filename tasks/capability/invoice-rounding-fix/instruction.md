Customers are reporting that some invoice totals are off by one cent.

The calculator lives in `/app/invoice.py`. The billing rules it must follow are in
`/app/BILLING_RULES.md`.

Fix `calculate_total` (and anything it depends on) so that it follows those rules
exactly for every input. Keep the function signature and the return type the same,
because other services import it.
