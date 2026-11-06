# Dashboard API

`evalkit dashboard` serves the React UI and a read-only JSON API over `results/evalkit.db`.

This page is the contract between them. Any backend that returns these shapes can replace
the Python one without changing the UI, for example an ASP.NET Core minimal API over the
same SQLite file (via `Microsoft.Data.Sqlite`), or over a copy loaded into SQL Server.

## Conventions

- **Requests:** every endpoint is a `GET`, and responses are JSON.
- **Errors:** `{"error": "message"}` with status 404 for unknown runs, trials and tasks, or when no results exist yet. Status 400 means a bad request, and 500 means a server failure.
- **Run references:** `<run>` accepts a run id (Harbor's job UUID) or a job name.
- **Task names** contain `/` (`evalkit/support-refund-reply`), so URL-encode them as one path segment.
- **Timestamps:** ISO 8601 strings. Harbor writes them without an offset, and they are UTC.
- **Rates:** fractions from 0 to 1. Money is USD. `null` means unknown, never zero.

The source of truth for every number is `evalkit/analysis.py`. A port should reuse its definitions:

| Number | Definition |
|---|---|
| Pass rate | passes ÷ scored attempts per task, averaged over tasks |
| `pass_all_rate` | share of tasks passed on every attempt (pass^k) |
| Infra errors | attempts excluded from all rates |

## Endpoints

### `GET /api/suites`
```json
{ "project": "agent-evalkit",
  "suites": [ { "suite": "nightly", "runs": 8, "latest_started": "2026-10-14T20:17:00",
                "latest_run_id": "c98c…", "latest_job_name": "nightly-20261014-201700", "has_baseline": true } ] }
```
Runs ingested without a suite are grouped under `"(none)"`.

### `GET /api/runs?suite=S&limit=N`
Runs are listed newest first. `limit` defaults to 50, with a maximum of 500.
```json
{ "runs": [ {
    "run":   { "run_id": "…", "job_name": "…", "suite": "nightly", "git_sha": "…", "git_branch": "main",
               "started_at": "…", "finished_at": "…", "job_dir": "jobs/…", "n_trials": 200 },
    "agents": [ AgentSummary ],
    "gate":  { "passed": false, "violations": 13, "has_baseline": true },
    "is_baseline": false } ] }
```

**`AgentSummary`**
```json
{ "agent_label": "terminus-gpt-5", "model": "openai/gpt-5", "n_tasks": 10, "n_trials": 40,
  "pass_rate": 0.75, "pass_all_rate": 0.4, "pass_any_rate": 1.0, "by_category": {"capability": 0.83},
  "flaky_tasks": 6, "infra_errors": 0, "passes": 30, "scored": 40,
  "cost_usd": 4.81, "cost_estimated": true, "judge_cost_usd": 0.23,
  "input_tokens": 2200000, "output_tokens": 204000, "mean_agent_sec": 241.3,
  "baseline_pass_rate": 0.51 }
```

### `GET /api/runs/<run>`
```json
{ "run": { … },
  "agents": [ AgentSummary ],
  "cells": [ {
      "task_name": "evalkit/csv-dedupe", "task_path": "tasks/capability/csv-dedupe", "category": "capability",
      "agent_label": "terminus-gpt-5", "attempts": 4, "scored": 4, "passes": 3, "infra_errors": 0, "agent_faults": 0,
      "mean_reward": 0.75, "pass_rate": 0.75, "pass_all": false, "pass_any": true, "flaky": true,
      "failed_checks": {"test_case_insensitive_email": 1}, "agent_errors": {},
      "verifier_kind": "tests", "failure_meaning": null,
      "attempt_list": [ { "trial_id": "…", "trial_name": "csv-dedupe__a1b2c3d", "status": "scored",
                          "passed": 1, "reward": 1.0, "exception_type": null } ] } ],
  "changes": [ { "agent_label": "…", "task_name": "…", "before": 1.0, "after": 0.75, "kind": "newly_failing" } ],
  "baseline": { "job_name": "…", "run_id": "…", "git_sha": "…", "created_at": "…", "is_this_run": false },
  "gate": { "passed": false, "violations": [ "terminus-deepseek-chat: pass rate fell from 37.5% to 22.5% (allowed drop 5.0%)" ] } }
```

**Field values**

| Field | Values |
|---|---|
| `status` | `scored`, `agent_fault` (counts as a failure) or `infra_error` (not counted) |
| `kind` | `newly_failing`, `worse`, `fixed`, `better`, `new` or `removed` |

### `GET /api/history?suite=S&limit=N`
One point per run, oldest first, so it can be plotted directly.
```json
{ "points": [ { "run_id": "…", "job_name": "…", "started_at": "…", "git_sha": "…",
                "agents": { "terminus-gpt-5": { "model": "openai/gpt-5", "pass_rate": 0.75,
                                                "pass_all_rate": 0.4, "cost_usd": 4.81, "n_tasks": 10 } } } ] }
```

### `GET /api/tasks/<task name>?suite=S`
```json
{ "task": { "name": "…", "path": "tasks/…", "category": "capability", "tags": ["smoke"], "difficulty": "medium",
            "owner": "biren", "pass_threshold": 0.8, "verifier_kind": "judge", "origin": null,
            "failure_meaning": null, "instruction": "…" },
  "history": [ { "run_id": "…", "job_name": "…", "started_at": "…",
                 "agents": { "terminus-gpt-5": { "pass_rate": 0.75, "passes": 3, "scored": 4 } } } ],
  "recent_trials": [ TrialBrief ] }
```
- `task` is `null` when the task folder no longer exists.
- `recent_trials` holds up to 200 entries, newest first, scoped to the suite.

**`TrialBrief`**
```json
{ "run_id": "…", "job_name": "…", "trial_id": "…", "trial_name": "…", "agent_label": "…", "model": "…",
  "status": "scored", "passed": 0, "reward": 0.4, "failed_checks": ["correct_remedy"],
  "exception_type": null, "started_at": "…", "cost_usd": 0.12, "agent_sec": 241.0 }
```

### `GET /api/trials/<run>/<trial>`
`<trial>` is a trial id or a trial name.
```json
{ "run": { "run_id": "…", "job_name": "…", "suite": "…", "git_sha": "…" },
  "trial": { …every column of the trials table…, "rewards": {"reward": 0.4, "correct_remedy": 0},
             "judge": { "mode": "llm", "provider": "openrouter", "model": "anthropic/claude-sonnet-5", "score": 0.4,
                        "failed_required": ["correct_remedy"],
                        "criteria": [ { "id": "correct_remedy", "type": "llm", "weight": 3, "pass": false,
                                        "votes_for": 0, "votes": 3, "reason": "…" } ] },
             "failed_checks": ["correct_remedy"] },
  "verifier_stdout": "last 20 KB of verifier/test-stdout.txt",
  "files": [ { "path": "agent/trajectory.json", "size": 18211 } ],
  "logs_available": true }
```
`logs_available` is false when the job folder isn't on this machine.

### `GET /api/trials/<run>/<trial>/file?path=<relative path>`
```json
{ "path": "agent/trajectory.json", "size": 18211, "truncated": false, "text": "…" }
```
- **Size cap:** text is limited to 256 KB.
- **Path confinement:** the path must resolve inside that trial's folder. Anything else returns 404.
- **Porting:** a port must keep this check.

## Database

The tables are `runs` and `trials`. The schema and its comments are in `evalkit/ingest.py` (`SCHEMA`).

- **Write access:** the dashboard never writes. Open the database read-only (`mode=ro`).
- **Baselines:** stored in `baselines/<suite>.json`, not in the database.
