"""Read-only JSON API over the results store. Used by `evalkit dashboard`.

Every endpoint is a GET and returns JSON. Contract (also in docs/DASHBOARD_API.md):

    /api/suites                          suites with run counts and their latest run
    /api/runs?suite=S&limit=N            runs, newest first, with per-agent summary and gate result
    /api/runs/<run>                      one run: agents, task x agent grid with attempts, changes, gate
    /api/history?suite=S&limit=N         per-run, per-agent pass rate / pass^k / cost (oldest first)
    /api/tasks/<task name>?suite=S       task metadata, per-run history, recent trials
    /api/trials/<run>/<trial>            one trial: rewards, judge verdicts, failed checks, logs index
    /api/trials/<run>/<trial>/file?path= one log file from the trial folder (text, size-capped)

<run> is a run id or a job name. Nothing here writes to the database or the job folders.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..analysis import agent_summaries, task_stats
from ..compare import compare, gate, load_baseline
from ..config import EvalkitError, Project
from ..suites import Gate, load_suite
from ..tasks import discover, index

MAX_FILE_BYTES = 256 * 1024


class NotFound(EvalkitError):
    pass


def _ro(project: Project) -> sqlite3.Connection:
    if not project.db_path.is_file():
        raise NotFound(f"no results yet: {project.rel(project.db_path)} does not exist. Run `evalkit run` or `evalkit ingest` first.")
    conn = sqlite3.connect(f"file:{project.db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _run(conn: sqlite3.Connection, ref: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM runs WHERE run_id = ? OR job_name = ?", (ref, ref)).fetchone()
    if not row:
        raise NotFound(f"no run {ref!r}")
    return row


def _trials(conn: sqlite3.Connection, run_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM trials WHERE run_id = ? ORDER BY task_name, agent_label, started_at, trial_name", (run_id,)
    ).fetchall()


def _gate_for(project: Project, suite_name: str | None) -> Gate:
    if suite_name:
        try:
            return load_suite(project, suite_name).gate
        except EvalkitError:
            pass
    return Gate()


def _analyze(project: Project, run: sqlite3.Row, trials: list[sqlite3.Row]) -> dict:
    stats = task_stats(trials)
    summaries = agent_summaries(trials, stats)
    baseline = load_baseline(project, run["suite"]) if run["suite"] else None
    if baseline and baseline.get("run_id") == run["run_id"]:
        cmp, base_meta, is_baseline = None, baseline, True
    else:
        cmp, base_meta, is_baseline = compare(baseline, summaries, stats), baseline, False
    violations = gate(_gate_for(project, run["suite"]), summaries, stats, cmp)
    return {
        "stats": stats,
        "summaries": summaries,
        "comparison": cmp,
        "baseline": None if not base_meta else {
            "job_name": base_meta.get("job_name"),
            "run_id": base_meta.get("run_id"),
            "git_sha": base_meta.get("git_sha"),
            "created_at": base_meta.get("created_at"),
            "is_this_run": is_baseline,
        },
        "violations": violations,
    }


def _agent_dict(s, cmp) -> dict:
    d = asdict(s)
    d["baseline_pass_rate"] = cmp.agent_deltas.get(s.agent_label, (None, None))[0] if cmp else None
    return d


# ------------------------------------------------------------------ endpoints

def suites(project: Project, q: dict) -> Any:
    conn = _ro(project)
    rows = conn.execute(
        """SELECT COALESCE(suite, '(none)') AS suite, COUNT(*) AS runs, MAX(started_at) AS latest_started
           FROM runs GROUP BY COALESCE(suite, '(none)') ORDER BY latest_started DESC"""
    ).fetchall()
    out = []
    for r in rows:
        latest = conn.execute(
            "SELECT run_id, job_name FROM runs WHERE COALESCE(suite, '(none)') = ? ORDER BY started_at DESC LIMIT 1",
            (r["suite"],),
        ).fetchone()
        has_baseline = r["suite"] != "(none)" and load_baseline(project, r["suite"]) is not None
        out.append({**dict(r), "latest_run_id": latest["run_id"], "latest_job_name": latest["job_name"], "has_baseline": has_baseline})
    return {"suites": out, "project": project.root.name}


def _suite_filter(q: dict) -> tuple[str, list]:
    suite = q.get("suite")
    if not suite:
        return "", []
    if suite == "(none)":
        return " WHERE suite IS NULL", []
    return " WHERE suite = ?", [suite]


def runs(project: Project, q: dict) -> Any:
    conn = _ro(project)
    where, args = _suite_filter(q)
    limit = min(int(q.get("limit", 50)), 500)
    rows = conn.execute(f"SELECT * FROM runs{where} ORDER BY started_at DESC LIMIT ?", [*args, limit]).fetchall()
    out = []
    for r in rows:
        a = _analyze(project, r, _trials(conn, r["run_id"]))
        out.append({
            "run": dict(r),
            "agents": [_agent_dict(s, a["comparison"]) for s in a["summaries"]],
            "gate": {"passed": not a["violations"], "violations": len(a["violations"]), "has_baseline": a["baseline"] is not None},
            "is_baseline": bool(a["baseline"] and a["baseline"]["is_this_run"]),
        })
    return {"runs": out}


def run_detail(project: Project, ref: str, q: dict) -> Any:
    conn = _ro(project)
    run = _run(conn, ref)
    trials = _trials(conn, run["run_id"])
    a = _analyze(project, run, trials)
    attempts: dict[tuple[str, str], list] = {}
    for t in trials:
        attempts.setdefault((t["task_name"], t["agent_label"]), []).append({
            "trial_id": t["trial_id"],
            "trial_name": t["trial_name"],
            "status": t["status"],
            "passed": t["passed"],
            "reward": t["reward"],
            "exception_type": t["exception_type"],
        })
    tasks_meta = index(discover(project))
    grid = []
    for s in a["stats"]:
        info = tasks_meta.get(s.task_name)
        d = asdict(s)
        d["attempt_list"] = attempts.get((s.task_name, s.agent_label), [])
        d["verifier_kind"] = info.verifier_kind if info else None
        d["failure_meaning"] = (info.meta.get("failure_meaning") if info else None)
        grid.append(d)
    cmp = a["comparison"]
    return {
        "run": dict(run),
        "agents": [_agent_dict(s, cmp) for s in a["summaries"]],
        "cells": grid,
        "changes": [asdict(c) for c in cmp.changes] if cmp else [],
        "baseline": a["baseline"],
        "gate": {"passed": not a["violations"], "violations": a["violations"]},
    }


def history(project: Project, q: dict) -> Any:
    conn = _ro(project)
    where, args = _suite_filter(q)
    limit = min(int(q.get("limit", 60)), 500)
    rows = conn.execute(f"SELECT * FROM runs{where} ORDER BY started_at DESC LIMIT ?", [*args, limit]).fetchall()
    points = []
    for r in reversed(rows):
        trials = _trials(conn, r["run_id"])
        sums = agent_summaries(trials, task_stats(trials))
        points.append({
            "run_id": r["run_id"],
            "job_name": r["job_name"],
            "started_at": r["started_at"],
            "git_sha": r["git_sha"],
            "agents": {
                s.agent_label: {
                    "model": s.model,
                    "pass_rate": s.pass_rate,
                    "pass_all_rate": s.pass_all_rate,
                    "cost_usd": s.cost_usd,
                    "n_tasks": s.n_tasks,
                }
                for s in sums
            },
        })
    return {"points": points}


def task_detail(project: Project, name: str, q: dict) -> Any:
    conn = _ro(project)
    info = index(discover(project)).get(name)
    where, args = _suite_filter(q)
    run_rows = conn.execute(f"SELECT * FROM runs{where} ORDER BY started_at", args).fetchall()
    hist = []
    for r in run_rows:
        trials = [t for t in _trials(conn, r["run_id"]) if t["task_name"] == name]
        if not trials:
            continue
        hist.append({
            "run_id": r["run_id"],
            "job_name": r["job_name"],
            "started_at": r["started_at"],
            "agents": {s.agent_label: {"pass_rate": s.pass_rate, "passes": s.passes, "scored": s.scored}
                       for s in task_stats(trials)},
        })
    if not hist and not info:
        raise NotFound(f"no task {name!r}")
    suite = q.get("suite")
    suite_sql = "" if not suite else (" AND r.suite IS NULL" if suite == "(none)" else " AND r.suite = ?")
    recent = conn.execute(
        f"""SELECT t.*, r.job_name FROM trials t JOIN runs r ON r.run_id = t.run_id
            WHERE t.task_name = ?{suite_sql} ORDER BY r.started_at DESC, t.agent_label, t.trial_name LIMIT 200""",
        (name, *([suite] if suite and suite != "(none)" else [])),
    ).fetchall()
    return {
        "task": None if not info else {
            "name": info.name,
            "path": info.rel_path,
            "category": info.category,
            "tags": info.tags,
            "difficulty": info.difficulty,
            "owner": info.owner,
            "pass_threshold": info.pass_threshold,
            "verifier_kind": info.verifier_kind,
            "origin": info.meta.get("origin"),
            "failure_meaning": info.meta.get("failure_meaning"),
            "instruction": (info.path / "instruction.md").read_text() if (info.path / "instruction.md").is_file() else None,
        },
        "history": hist,
        "recent_trials": [_trial_brief(t) for t in recent],
    }


def _trial_brief(t: sqlite3.Row) -> dict:
    keys = t.keys()
    return {
        "run_id": t["run_id"],
        "job_name": t["job_name"] if "job_name" in keys else None,
        "trial_id": t["trial_id"],
        "trial_name": t["trial_name"],
        "agent_label": t["agent_label"],
        "model": t["model"],
        "status": t["status"],
        "passed": t["passed"],
        "reward": t["reward"],
        "failed_checks": json.loads(t["failed_checks"]) if t["failed_checks"] else [],
        "exception_type": t["exception_type"],
        "started_at": t["started_at"],
        "cost_usd": t["cost_usd"],
        "agent_sec": t["agent_sec"],
    }


def _trial_dir(project: Project, run: sqlite3.Row, trial_name: str) -> Path | None:
    """The trial's folder, only if it sits inside the run's recorded job folder."""
    if not run["job_dir"]:
        return None
    job_dir = (project.root / run["job_dir"]).resolve()
    d = (job_dir / trial_name).resolve()
    if not d.is_dir() or job_dir not in d.parents:
        return None
    return d


def trial_detail(project: Project, run_ref: str, trial_ref: str, q: dict) -> Any:
    conn = _ro(project)
    run = _run(conn, run_ref)
    t = conn.execute(
        "SELECT * FROM trials WHERE run_id = ? AND (trial_id = ? OR trial_name = ?)", (run["run_id"], trial_ref, trial_ref)
    ).fetchone()
    if not t:
        raise NotFound(f"no trial {trial_ref!r} in run {run_ref!r}")
    d = _trial_dir(project, run, t["trial_name"])
    files = []
    stdout = None
    if d:
        for f in sorted(d.rglob("*")):
            if f.is_file():
                files.append({"path": f.relative_to(d).as_posix(), "size": f.stat().st_size})
        so = d / "verifier" / "test-stdout.txt"
        if so.is_file():
            stdout = so.read_text(errors="replace")[-20000:]
    return {
        "run": {"run_id": run["run_id"], "job_name": run["job_name"], "suite": run["suite"], "git_sha": run["git_sha"]},
        "trial": {
            **{k: t[k] for k in t.keys() if k not in ("rewards_json", "judge_json", "failed_checks")},
            "rewards": json.loads(t["rewards_json"]) if t["rewards_json"] else None,
            "judge": json.loads(t["judge_json"]) if t["judge_json"] else None,
            "failed_checks": json.loads(t["failed_checks"]) if t["failed_checks"] else [],
        },
        "verifier_stdout": stdout,
        "files": files,
        "logs_available": d is not None,
    }


def trial_file(project: Project, run_ref: str, trial_ref: str, q: dict) -> Any:
    conn = _ro(project)
    run = _run(conn, run_ref)
    t = conn.execute(
        "SELECT trial_name FROM trials WHERE run_id = ? AND (trial_id = ? OR trial_name = ?)", (run["run_id"], trial_ref, trial_ref)
    ).fetchone()
    d = _trial_dir(project, run, t["trial_name"]) if t else None
    rel = q.get("path", "")
    if not d or not rel:
        raise NotFound("file not available")
    f = (d / rel).resolve()
    if d not in f.parents or not f.is_file():
        raise NotFound("file not available")
    data = f.read_bytes()
    truncated = len(data) > MAX_FILE_BYTES
    return {
        "path": rel,
        "size": len(data),
        "truncated": truncated,
        "text": data[:MAX_FILE_BYTES].decode("utf-8", errors="replace"),
    }
