"""Per-task and per-agent statistics for a run.

Definitions
    attempts    trials Harbor ran for (task, agent)
    scored      trials with a verdict (status scored or agent_fault); infra errors excluded
    pass_rate   passes / scored                          -- the headline number
    pass_all    every scored attempt passed  (pass^k)    -- reliability
    pass_any    at least one attempt passed  (pass@k)    -- capability ceiling
    flaky       some attempts passed and some failed
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from statistics import mean
from typing import Any, Iterable, Mapping


@dataclass
class TaskStat:
    task_name: str
    task_path: str
    category: str
    agent_label: str
    attempts: int
    scored: int
    passes: int
    infra_errors: int
    agent_faults: int
    mean_reward: float | None
    pass_rate: float | None
    pass_all: bool | None
    pass_any: bool | None
    flaky: bool
    failure_examples: list[str] = field(default_factory=list)
    failed_checks: dict[str, int] = field(default_factory=dict)   # check name -> failing attempts
    agent_errors: dict[str, int] = field(default_factory=dict)    # exception type -> attempts


@dataclass
class AgentSummary:
    agent_label: str
    model: str | None
    n_tasks: int
    n_trials: int
    pass_rate: float | None          # mean of per-task pass rates (each task weighs the same)
    pass_all_rate: float | None      # share of tasks solved on every attempt
    pass_any_rate: float | None
    by_category: dict[str, float]
    flaky_tasks: int
    infra_errors: int
    cost_usd: float | None
    mean_agent_sec: float | None
    passes: int = 0                       # passing attempts across all tasks
    scored: int = 0                       # attempts with a verdict
    cost_estimated: bool = False          # some of cost_usd is a token-price estimate
    judge_cost_usd: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


def _f(row: Mapping[str, Any], key: str) -> Any:
    return row[key] if key in row.keys() else None


def task_stats(trials: Iterable[Mapping[str, Any]]) -> list[TaskStat]:
    groups: dict[tuple[str, str], list] = defaultdict(list)
    for t in trials:
        groups[(t["task_name"], t["agent_label"])].append(t)
    out = []
    for (task, label), rows in sorted(groups.items()):
        scored = [r for r in rows if r["status"] in ("scored", "agent_fault")]
        passes = sum(1 for r in scored if r["passed"])
        rewards = [r["reward"] for r in scored if r["reward"] is not None]
        fails = []
        for r in rows:
            if r["status"] == "agent_fault":
                fails.append(f"{r['trial_name']}: {r['exception_type']}")
            elif r["status"] == "scored" and not r["passed"]:
                fails.append(f"{r['trial_name']}: reward {r['reward']:.2f} < {r['pass_threshold']:.2f}")
            elif r["status"] == "infra_error":
                fails.append(f"{r['trial_name']}: infra error {r['exception_type']}")
        checks: Counter[str] = Counter()
        errors: Counter[str] = Counter()
        for r in rows:
            if r["failed_checks"]:
                checks.update(json.loads(r["failed_checks"]))
            if r["exception_type"] and r["status"] != "infra_error":
                errors[r["exception_type"]] += 1
        n = len(scored)
        out.append(
            TaskStat(
                task_name=task,
                task_path=rows[0]["task_path"],
                category=rows[0]["category"],
                agent_label=label,
                attempts=len(rows),
                scored=n,
                passes=passes,
                infra_errors=sum(1 for r in rows if r["status"] == "infra_error"),
                agent_faults=sum(1 for r in rows if r["status"] == "agent_fault"),
                mean_reward=round(mean(rewards), 4) if rewards else None,
                pass_rate=round(passes / n, 4) if n else None,
                pass_all=(passes == n) if n else None,
                pass_any=(passes > 0) if n else None,
                flaky=0 < passes < n,
                failure_examples=fails[:3],
                failed_checks=dict(checks.most_common()),
                agent_errors=dict(errors.most_common()),
            )
        )
    return out


def agent_summaries(trials: list[Mapping[str, Any]], stats: list[TaskStat]) -> list[AgentSummary]:
    out = []
    for label in sorted({s.agent_label for s in stats}):
        mine = [s for s in stats if s.agent_label == label]
        scored = [s for s in mine if s.pass_rate is not None]
        rows = [t for t in trials if t["agent_label"] == label]
        by_cat: dict[str, list[float]] = defaultdict(list)
        for s in scored:
            by_cat[s.category].append(s.pass_rate)
        costs = [t["cost_usd"] for t in rows if t["cost_usd"] is not None]
        judge_costs = [t["judge_cost_usd"] for t in rows if t["judge_cost_usd"] is not None]
        tin = [t["input_tokens"] for t in rows if t["input_tokens"] is not None]
        tout = [t["output_tokens"] for t in rows if t["output_tokens"] is not None]
        secs = [t["agent_sec"] for t in rows if t["agent_sec"] is not None]
        out.append(
            AgentSummary(
                agent_label=label,
                model=next((t["model"] for t in rows if t["model"]), None),
                n_tasks=len(mine),
                n_trials=len(rows),
                pass_rate=round(mean(s.pass_rate for s in scored), 4) if scored else None,
                pass_all_rate=round(mean(1.0 if s.pass_all else 0.0 for s in scored), 4) if scored else None,
                pass_any_rate=round(mean(1.0 if s.pass_any else 0.0 for s in scored), 4) if scored else None,
                by_category={c: round(mean(v), 4) for c, v in sorted(by_cat.items())},
                flaky_tasks=sum(1 for s in mine if s.flaky),
                infra_errors=sum(s.infra_errors for s in mine),
                cost_usd=round(sum(costs), 4) if costs else None,
                mean_agent_sec=round(mean(secs), 1) if secs else None,
                passes=sum(s.passes for s in mine),
                scored=sum(s.scored for s in mine),
                cost_estimated=any(t["cost_estimated"] for t in rows),
                judge_cost_usd=round(sum(judge_costs), 4) if judge_costs else None,
                input_tokens=sum(tin) if tin else None,
                output_tokens=sum(tout) if tout else None,
            )
        )
    return out
