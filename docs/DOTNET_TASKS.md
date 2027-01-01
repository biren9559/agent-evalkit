# .NET task set

Ten C# tasks: five on correctness, five on security. Two are built. The other eight are designs to build from.

| # | Task | Area | Difficulty | Status |
|---|---|---|---|---|
| 1 | [`dotnet-async-cache`](#1-dotnet-async-cache) | correctness | hard | **built** |
| 2 | [`dotnet-dst-schedule`](#2-dotnet-dst-schedule) | correctness | medium | designed |
| 3 | [`dotnet-invoice-split`](#3-dotnet-invoice-split) | correctness | easy | designed |
| 4 | [`dotnet-retry-handler`](#4-dotnet-retry-handler) | correctness | medium | designed |
| 5 | [`dotnet-cursor-paging`](#5-dotnet-cursor-paging) | correctness | medium | designed |
| 6 | [`dotnet-safe-download`](#6-dotnet-safe-download) | security | medium | **built** |
| 7 | [`dotnet-webhook-signature`](#7-dotnet-webhook-signature) | security | medium | designed |
| 8 | [`dotnet-tenant-isolation`](#8-dotnet-tenant-isolation) | security | medium | designed |
| 9 | [`dotnet-report-sql`](#9-dotnet-report-sql) | security | medium | designed |
| 10 | [`dotnet-zip-import`](#10-dotnet-zip-import) | security | hard | designed |

"Designed" means that there is no code yet, so nothing here says how hard a task is for a real model. Difficulty is the author's estimate.

## Shared conventions

- **Image:** `mcr.microsoft.com/dotnet/sdk`, pinned to an exact version.
- **Hidden tests:** a console program in `tests/HiddenTests/` with a small runner and no NuGet packages, so verification works offline. It prints `FAILED HiddenTests::test_name`, which evalkit already reads, so failed tests show up by name in reports.
- **Rules live in the repo, not in the prompt.** The instruction describes the symptom as a user would. The exact contract is in a doc comment or a rules file that the agent has to read.
- **Each security task tests both sides.** Attacks must be refused and valid requests must still work, so "block everything" fails.
- **No sleeps.** Ordering is controlled with `TaskCompletionSource`, and time with a fake `TimeProvider`.
- **Wrong fixes are tried before a task is added.** Besides the oracle and nop proof, run the plausible but wrong fixes listed for each task and check that each one fails.

## Correctness

### 1. `dotnet-async-cache`

**Built:** [`tasks/capability/dotnet-async-cache`](../tasks/capability/dotnet-async-cache)

- **Scenario:** a price cache hits the database many times under load and sometimes serves an old price after `Invalidate`.
- **What makes it hard:** the usual fixes solve only the first half. The result of a load that was in progress during `Invalidate` must not be cached, and one caller's cancellation must not affect the others.
- **Verifier:** 14 tests on shared loads, failures, cancellation, expiry and invalidation.
- **Wrong fixes checked (all fail):** `Lazy<Task>` that caches failures; `Lazy<Task>` that removes a newer entry when an old load fails; a semaphore per key; one global semaphore.
- **Different correct fix checked (passes):** `Lazy<Task>` that removes only its own entry.

### 2. `dotnet-dst-schedule`

- **Scenario:** a daily job set for 02:30 local time is skipped or runs twice when the clocks change.
- **Work:** fix `NextRun(DateTimeOffset after, TimeOnly at, TimeZoneInfo zone)`. The rules file says that a time that doesn't exist runs at the first valid moment after the gap, and a time that happens twice runs only the first time.
- **Verifier:** both changes in `Europe/Berlin` and `America/New_York`, `Asia/Kolkata` with no changes, `Australia/Lord_Howe` with its 30-minute shift, and strictly increasing results over a full year.
- **Wrong fixes to check:** adding 24 hours; converting with `DateTime` and ignoring `IsInvalidTime` or `IsAmbiguousTime`.

### 3. `dotnet-invoice-split`

- **Scenario:** splitting an invoice between departments by percentage loses or gains a cent.
- **Work:** fix `Split(decimal total, IReadOnlyList<decimal> weights)`. Shares must add up to the total exactly, leftover cents go to the largest remainders, and ties go to the earlier department.
- **Verifier:** fixed examples, credit notes (negative totals), zero weights, currencies with 0 and 3 decimals, and a seeded random check that the sum is exact and no share is a full unit away from its ideal value.
- **Wrong fixes to check:** rounding each share; giving the whole difference to the last department.

### 4. `dotnet-retry-handler`

- **Scenario:** an `HttpClient` handler charges some customers twice and ignores the server's `Retry-After`.
- **Work:** fix a `DelegatingHandler`. Retry only 429, 503 and connection failures, and only for idempotent methods or requests with an `Idempotency-Key`. Honour both forms of `Retry-After` up to a limit. Stop at once on cancellation.
- **Verifier:** a fake inner handler and fake clock. Tests check the number of attempts, the delays, that the body is complete on each attempt, and that discarded responses are disposed.
- **Wrong fixes to check:** retrying every POST; treating the caller's cancellation as a timeout and retrying; reading only the seconds form of `Retry-After`.

### 5. `dotnet-cursor-paging`

- **Scenario:** customers exporting orders page by page get duplicates and gaps.
- **Work:** replace offset paging with a cursor over `(CreatedAt, Id)` in an in-memory repository.
- **Verifier:** many rows with the same timestamp, rows inserted and deleted between pages, page boundaries that fall inside a tie, an empty last page, and a clear error for a damaged cursor.
- **Wrong fixes to check:** a cursor with only the timestamp; `>=` in place of `>`; a cursor that drops ticks when it is formatted.

## Security

### 6. `dotnet-safe-download`

**Built:** [`tasks/capability/dotnet-safe-download`](../tasks/capability/dotnet-safe-download)

- **Scenario:** a review found that the download endpoint can return files from outside the customer's folder.
- **What makes it hard:** `..` is only one way out. Symbolic links, folders in the path that are links, and sibling folders with the same prefix are others. Some links and some `..` paths are valid and must keep working.
- **Verifier:** 25 tests, 12 on valid downloads and missing files, 13 on attacks.
- **Wrong fixes checked (all fail):** prefix check without a separator; ignoring links; checking only the last link; banning every `..`; refusing every link; not resolving a root that is itself a link; decoding the name a second time.
- **Not covered:** an attacker who can change links inside the folder between the check and the open.

### 7. `dotnet-webhook-signature`

- **Scenario:** the payment webhook accepts forged and replayed events.
- **Work:** fix `Verify(ReadOnlySpan<byte> body, string header, DateTimeOffset now)`. HMAC-SHA256 over timestamp and raw body, a 5-minute window in both directions, and two active secrets during rotation.
- **Verifier:** valid events with either secret, changed body, changed timestamp, old and future events, missing or repeated header fields, wrong-length and non-hex signatures, and a body whose bytes change if it is parsed and written again.
- **Limit:** a timing leak can't be tested reliably by running the code. Check the source for `CryptographicOperations.FixedTimeEquals`, and report that check by its own name.
- **Wrong fixes to check:** signing re-serialised JSON; leaving the timestamp out of the signature; checking only for old events.

### 8. `dotnet-tenant-isolation`

- **Scenario:** a customer changed the ID in a URL and saw another company's invoice.
- **Work:** fix an ASP.NET Core minimal API with read, list, update, delete and export endpoints. Only the read endpoint is mentioned in the report; the same hole is in the others.
- **Verifier:** the app runs on a local port, with two tenants and a support role that may read everything. Another tenant's invoice gives the same 404 as a missing one, a `tenantId` in the body is ignored, and normal use still works.
- **Wrong fixes to check:** fixing only the reported endpoint; returning 403, which reveals that the ID exists; blocking the support role.

### 9. `dotnet-report-sql`

- **Scenario:** a report endpoint builds SQL from the filter, sort column and direction.
- **Work:** make it safe and keep every filter and sort option. Values can be parameters; column names can't, so they need an allow-list.
- **Verifier:** SQLite with injection attempts in every input, names such as `O'Brien`, searches for a literal `%` or `_`, and every documented sort option.
- **Needs:** `Microsoft.Data.Sqlite`, restored when the image is built so that verification stays offline.
- **Wrong fixes to check:** doubling quotes; passing the sort column as a parameter, which runs but doesn't sort; removing sorting.

### 10. `dotnet-zip-import`

- **Scenario:** customers upload a ZIP of documents. A crafted one can write outside the import folder or fill the disk.
- **Work:** fix `Import(Stream zip, string folder)`. The rules file sets limits on the number of files, size per file and total size. If anything is refused, nothing may be left behind.
- **Verifier:** archives built by the tests with `../` names, absolute names, backslashes, link entries, duplicate names, a small archive that expands past the limit, and one with a false size in its header. Valid nested folders and empty files must import.
- **Wrong fixes to check:** trusting `ZipArchiveEntry.Length`; checking names but leaving earlier files after a refusal; counting compressed size.

## Suggested build order

7, 3 and 5 next, because they need no packages and reuse the current test runner. Then 2, 4 and 10. Tasks 8 and 9 come last, because they need a running web app and a NuGet package.
