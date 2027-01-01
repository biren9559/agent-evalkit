#!/bin/bash
# Reference answer used by the oracle agent. The rubric must score it at or above pass_threshold.
cat > /app/answer.md <<'MD'
# Release notes: 2.4.0

## New
- Export your invoices to CSV from the invoices page.
- Archive many customers at once from the customer list.

## Fixed
- Invoice totals are now exact when a line has three decimal places (they could be one cent off).
- You are no longer stuck in a login loop after your session expires.

## Breaking changes
- The `/api/v1/customers` endpoint has been removed. Use `/api/v2/customers` instead.
MD
