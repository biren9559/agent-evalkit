"""Read Harbor job folders into a SQLite results store.

A Harbor job folder looks like:
    jobs/<job_name>/result.json                job-level stats (has the job id)
    jobs/<job_name>/<trial_name>/result.json   one per trial: rewards, timings, tokens, exception
    jobs/<job_name>/<trial_name>/verifier/     reward.txt|reward.json, test-stdout.txt, judge_detail.json
    jobs/<job_name>/evalkit_run.json           written by `evalkit run` (suite, labels, git sha)

Ingesting the same job twice replaces its rows, so it is safe to re-run.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .config import EvalkitError, Project
from .models import estimate_cost, load_catalog
from .runner import SIDECAR
from .tasks import TaskInfo, discover, index

# Exceptions that are the agent's fault: the trial counts as a failure.
# Every other exception without a reward is an infrastructure error and is left
# out of pass rates (reported separately).
AGENT_FAULT_EXCEPTIONS = {
    "AgentTimeoutError",
    "NonZeroAgentExitCodeError",
    "ContextLengthExceededError",
    "ContextWindowExceededError",
    "OutputLengthExceededError",
    "OutputTokenExceededError",
    "AgentSafetyRefusalError",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id       TEXT PRIMARY KEY,
    job_name     TEXT NOT NULL,
    suite        TEXT,
    git_sha      TEXT,
    git_branch   TEXT,
    started_at   TEXT,
    finished_at  TEXT,
    job_dir      TEXT,
    n_trials     INTEGER,
    ingested_at  TEXT
);
CREATE TABLE IF NOT EXISTS trials (
    trial_id         TEXT NOT NULL,
    run_id           TEXT NOT NULL REFERENCES runs(run_id),
    trial_name       TEXT,
    task_name        TEXT,
    task_path        TEXT,
    category         TEXT,
    agent_label      TEXT,
    agent_name       TEXT,
    model            TEXT,
    status           TEXT,        -- scored | agent_fault | infra_error
    reward           REAL,
    passed           INTEGER,     -- 1/0, NULL for infra_error
    pass_threshold   REAL,
    rewards_json     TEXT,
    judge_json       TEXT,
    failed_checks    TEXT,        -- JSON list: failed pytest tests or rubric criteria
    exception_type   TEXT,
    exception_message TEXT,
    started_at       TEXT,
    agent_sec        REAL,
    verifier_sec     REAL,
    total_sec        REAL,
    input_tokens     INTEGER,
    output_tokens    INTEGER,
    cost_usd         REAL,        -- agent cost: reported by the agent, else estimated from tokens
    cost_estimated   INTEGER,     -- 1 when cost_usd is a token-price estimate
    judge_model      TEXT,
    judge_cost_usd   REAL,        -- what the rubric judge cost for this trial
    PRIMARY KEY (run_id, trial_id)
);
CREATE INDEX IF NOT EXISTS idx_trials_run ON trials(run_id);
CREATE INDEX IF NOT EXISTS idx_runs_suite ON runs(suite, started_at);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _secs(block: dict | None) -> float | None:
    if not block or not block.get("started_at") or not block.get("finished_at"):
        return None
    a = datetime.fromisoformat(block["started_at"].replace("Z", "+00:00"))
    b = datetime.fromisoformat(block["finished_at"].replace("Z", "+00:00"))
    return round((b - a).total_seconds(), 3)


def _read_json(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


@dataclass
class Trial:
    trial_id: str
    trial_name: str
    task_name: str
    task_path: str
    category: str
    agent_label: str
    agent_name: str | None
    model: str | None
    status: str
    reward: float | None
    passed: int | None
    pass_threshold: float
    rewards: dict | None
    judge: dict | None
    failed_checks: list[str] | None
    exception_type: str | None
    exception_message: str | None
    started_at: str | None
    agent_sec: float | None
    verifier_sec: float | None
    total_sec: float | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    cost_estimated: int
    judge_model: str | None
    judge_cost_usd: float | None


_PYTEST_FAILED = re.compile(r"^FAILED \S*?::([\w\[\]-]+)", re.MULTILINE)


def _failed_checks(trial_dir: Path, judge: dict | None) -> list[str]:
    """Names of the checks that failed: rubric criteria, or pytest test names from test-stdout.txt."""
    if judge:
        return [c["id"] for c in judge.get("criteria", []) if not c.get("pass")]
    try:
        out = (trial_dir / "verifier" / "test-stdout.txt").read_text(errors="replace")
    except OSError:
        return []
    return list(dict.fromkeys(_PYTEST_FAILED.findall(out)))  # keep the order tests ran in


def _label_for(sidecar: dict | None, agent_name: str | None, import_path: str | None, model: str | None) -> tuple[str, str | None]:
    """(agent label, display model) for a trial, using the run's sidecar when there is one."""
    for a in (sidecar or {}).get("agents", []):
        same_agent = (a.get("import_path") and a["import_path"] == import_path) or (
            not a.get("import_path") and a.get("name") == agent_name
        )
        if same_agent and (a.get("model") or None) == (model or None):
            return a["label"], a.get("model_slug") or model
    display = model[len("openrouter/"):] if model and model.startswith("openrouter/") else model
    who = agent_name or (import_path or "agent").split(":")[-1]
    return f"{who}:{display or 'default'}", display


def _category_from_path(task_path: str) -> str:
    parts = Path(task_path).parts
    for c in ("capability", "regression", "adversarial"):
        if c in parts:
            return c
    return "uncategorized"


def parse_trial(
    trial_dir: Path,
    sidecar: dict | None,
    task_idx: dict[str, TaskInfo],
    project: Project,
    catalog: dict | None = None,
) -> Trial | None:
    res = _read_json(trial_dir / "result.json")
    if not res or "trial_name" not in res:
        return None
    cfg = res.get("config") or {}
    agent_cfg = cfg.get("agent") or {}
    task_cfg = cfg.get("task") or {}
    raw_path = task_cfg.get("path") or ""
    task_path = project.rel(project.root / raw_path) if raw_path else ""
    task_name = res.get("task_name") or Path(raw_path).name
    info = task_idx.get(task_name) or task_idx.get(task_path)
    threshold = info.pass_threshold if info else 1.0
    category = info.category if info else _category_from_path(task_path)

    rewards = (res.get("verifier_result") or {}).get("rewards")
    exc = res.get("exception_info") or {}
    exc_type = exc.get("exception_type")
    reward = None
    if isinstance(rewards, dict) and rewards:
        if "reward" in rewards:
            reward = float(rewards["reward"])
        else:
            vals = [float(v) for v in rewards.values()]
            reward = sum(vals) / len(vals)

    if reward is not None:
        status, passed = "scored", int(reward >= threshold)
    elif exc_type in AGENT_FAULT_EXCEPTIONS:
        status, passed, reward = "agent_fault", 0, 0.0
    else:
        status, passed = "infra_error", None

    ar = res.get("agent_result") or {}
    label, model = _label_for(sidecar, agent_cfg.get("name"), agent_cfg.get("import_path"), agent_cfg.get("model_name"))
    judge = _read_json(trial_dir / "verifier" / "judge_detail.json")
    cost = ar.get("cost_usd")
    estimated = False
    if cost is None:
        cost = estimate_cost(catalog, model, ar.get("n_input_tokens"), ar.get("n_output_tokens"))
        estimated = cost is not None
    return Trial(
        trial_id=res.get("id") or trial_dir.name,
        trial_name=res["trial_name"],
        task_name=task_name,
        task_path=task_path,
        category=category,
        agent_label=label,
        agent_name=agent_cfg.get("name") or agent_cfg.get("import_path"),
        model=model,
        status=status,
        reward=reward,
        passed=passed,
        pass_threshold=threshold,
        rewards=rewards if isinstance(rewards, dict) else None,
        judge=judge,
        failed_checks=_failed_checks(trial_dir, judge) if passed == 0 else None,
        exception_type=exc_type,
        exception_message=(exc.get("exception_message") or "")[:2000] or None,
        started_at=res.get("started_at"),
        agent_sec=_secs(res.get("agent_execution")),
        verifier_sec=_secs(res.get("verifier")),
        total_sec=_secs({"started_at": res.get("started_at"), "finished_at": res.get("finished_at")}),
        input_tokens=ar.get("n_input_tokens"),
        output_tokens=ar.get("n_output_tokens"),
        cost_usd=cost,
        cost_estimated=int(estimated),
        judge_model=(judge or {}).get("model"),
        judge_cost_usd=((judge or {}).get("usage") or {}).get("cost_usd"),
    )


def parse_job(project: Project, job_dir: Path) -> tuple[dict, list[Trial]]:
    job_dir = job_dir.resolve()
    job_res = _read_json(job_dir / "result.json")
    if not job_res:
        raise EvalkitError(f"not a finished Harbor job folder (no result.json): {job_dir}")
    sidecar = _read_json(job_dir / SIDECAR)
    task_idx = index(discover(project))
    catalog = load_catalog(project, fetch=False)  # cached by `evalkit models` / run preflight
    trials = []
    for d in sorted(p for p in job_dir.iterdir() if p.is_dir()):
        t = parse_trial(d, sidecar, task_idx, project, catalog)
        if t:
            trials.append(t)
    run = {
        "run_id": job_res.get("id") or job_dir.name,
        "job_name": job_dir.name,
        "suite": (sidecar or {}).get("suite"),
        "git_sha": (sidecar or {}).get("git_sha"),
        "git_branch": (sidecar or {}).get("git_branch"),
        "started_at": job_res.get("started_at"),
        "finished_at": job_res.get("finished_at"),
        "job_dir": project.rel(job_dir),
        "n_trials": len(trials),
    }
    return run, trials


def ingest_job(project: Project, job_dir: Path, conn: sqlite3.Connection, suite: str | None = None) -> str:
    run, trials = parse_job(project, job_dir)
    if suite:
        run["suite"] = suite
    run["ingested_at"] = datetime.now(timezone.utc).isoformat()
    with conn:
        conn.execute("DELETE FROM trials WHERE run_id = ?", (run["run_id"],))
        conn.execute("DELETE FROM runs WHERE run_id = ?", (run["run_id"],))
        conn.execute(
            f"INSERT INTO runs ({', '.join(run)}) VALUES ({', '.join('?' for _ in run)})",
            tuple(run.values()),
        )
        for t in trials:
            row = {
                **{k: v for k, v in t.__dict__.items() if k not in ("rewards", "judge")},
                "run_id": run["run_id"],
                "rewards_json": json.dumps(t.rewards) if t.rewards is not None else None,
                "judge_json": json.dumps(t.judge) if t.judge is not None else None,
                "failed_checks": json.dumps(t.failed_checks) if t.failed_checks is not None else None,
            }
            conn.execute(
                f"INSERT INTO trials ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})",
                tuple(row.values()),
            )
    return run["run_id"]


def resolve_run(conn: sqlite3.Connection, ref: str, suite: str | None = None) -> sqlite3.Row:
    """Find a run by id, job name, or 'latest' (optionally within a suite)."""
    if ref == "latest":
        q, args = "SELECT * FROM runs", []
        if suite:
            q, args = q + " WHERE suite = ?", [suite]
        row = conn.execute(q + " ORDER BY started_at DESC LIMIT 1", args).fetchone()
    else:
        row = conn.execute("SELECT * FROM runs WHERE run_id = ? OR job_name = ?", (ref, ref)).fetchone()
    if not row:
        raise EvalkitError(f"no run found for {ref!r}" + (f" in suite {suite}" if suite else "") + "; run `evalkit ingest` first?")
    return row


def load_trials(conn: sqlite3.Connection, run_id: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM trials WHERE run_id = ? ORDER BY task_name, agent_label, trial_name", (run_id,)).fetchall()
