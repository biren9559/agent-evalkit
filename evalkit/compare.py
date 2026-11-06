"""Baselines (committed JSON) and the CI gate that compares a run against one."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .analysis import AgentSummary, TaskStat
from .config import EvalkitError, Project
from .suites import Gate


def baseline_path(project: Project, suite: str) -> Path:
    return project.baselines_dir / f"{suite}.json"


def make_baseline(run: dict, suite: str, summaries: list[AgentSummary], stats: list[TaskStat]) -> dict:
    return {
        "suite": suite,
        "run_id": run["run_id"],
        "job_name": run["job_name"],
        "git_sha": run.get("git_sha"),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "agents": {
            s.agent_label: {
                "model": s.model,
                "pass_rate": s.pass_rate,
                "pass_all_rate": s.pass_all_rate,
                "tasks": {
                    t.task_name: {"pass_rate": t.pass_rate, "scored": t.scored, "category": t.category}
                    for t in stats
                    if t.agent_label == s.agent_label
                },
            }
            for s in summaries
        },
    }


def save_baseline(project: Project, data: dict) -> Path:
    p = baseline_path(project, data["suite"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2) + "\n")
    return p


def load_baseline(project: Project, suite: str | None, explicit: str | None = None) -> dict | None:
    if explicit == "none":
        return None
    p = Path(explicit) if explicit and explicit != "auto" else (baseline_path(project, suite) if suite else None)
    if p is None or not p.is_file():
        if explicit and explicit != "auto":
            raise EvalkitError(f"baseline file not found: {p}")
        return None
    return json.loads(p.read_text())


@dataclass
class TaskChange:
    agent_label: str
    task_name: str
    before: float | None
    after: float | None
    kind: str   # newly_failing | fixed | worse | better | new | removed


@dataclass
class Comparison:
    agent_deltas: dict[str, tuple[float | None, float | None]] = field(default_factory=dict)
    changes: list[TaskChange] = field(default_factory=list)


def compare(baseline: dict | None, summaries: list[AgentSummary], stats: list[TaskStat]) -> Comparison | None:
    if not baseline:
        return None
    cmp = Comparison()
    base_agents = baseline.get("agents", {})
    for s in summaries:
        b = base_agents.get(s.agent_label)
        cmp.agent_deltas[s.agent_label] = (b.get("pass_rate") if b else None, s.pass_rate)
        b_tasks = (b or {}).get("tasks", {})
        now_tasks = {t.task_name: t for t in stats if t.agent_label == s.agent_label}
        for name, t in now_tasks.items():
            before = (b_tasks.get(name) or {}).get("pass_rate") if name in b_tasks else None
            after = t.pass_rate
            if name not in b_tasks:
                if b:
                    cmp.changes.append(TaskChange(s.agent_label, name, None, after, "new"))
                continue
            if before is None or after is None or before == after:
                continue
            if before == 1.0 and after < 1.0:
                kind = "newly_failing"
            elif after == 1.0 and before < 1.0:
                kind = "fixed"
            else:
                kind = "worse" if after < before else "better"
            cmp.changes.append(TaskChange(s.agent_label, name, before, after, kind))
        for name in set(b_tasks) - set(now_tasks):
            cmp.changes.append(TaskChange(s.agent_label, name, b_tasks[name].get("pass_rate"), None, "removed"))
    return cmp


def gate(g: Gate, summaries: list[AgentSummary], stats: list[TaskStat], cmp: Comparison | None) -> list[str]:
    """Return a list of human-readable violations. Empty list = pass."""
    v: list[str] = []
    for s in summaries:
        if s.pass_rate is None:
            v.append(f"{s.agent_label}: no trial could be scored")
            continue
        if g.min_pass_rate is not None and s.pass_rate < g.min_pass_rate:
            v.append(f"{s.agent_label}: pass rate {s.pass_rate:.1%} is below the floor {g.min_pass_rate:.1%}")
        if cmp and g.max_pass_rate_drop is not None:
            before, after = cmp.agent_deltas.get(s.agent_label, (None, None))
            if before is not None and after is not None and before - after > g.max_pass_rate_drop + 1e-9:
                v.append(
                    f"{s.agent_label}: pass rate fell from {before:.1%} to {after:.1%} "
                    f"(allowed drop {g.max_pass_rate_drop:.1%})"
                )
    if cmp and g.fail_on_newly_failing:
        for c in cmp.changes:
            if c.kind == "newly_failing":
                v.append(f"{c.agent_label}: {c.task_name} always passed in the baseline, now {c.after:.0%}")
    for t in stats:
        if g.fail_on_regression_tasks and t.category == "regression" and t.pass_rate is not None and not t.pass_all:
            v.append(f"{t.agent_label}: regression task {t.task_name} failed ({t.passes}/{t.scored} attempts passed)")
        if g.fail_on_unscored and t.pass_rate is None:
            v.append(f"{t.agent_label}: {t.task_name} could not be scored ({t.infra_errors} infra errors)")
    return v
