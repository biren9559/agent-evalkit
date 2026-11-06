"""Markdown report for a run, with optional baseline comparison and gate result."""

from __future__ import annotations

from typing import Any, Mapping

from .analysis import AgentSummary, TaskStat
from .compare import Comparison


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{x:.0%}"


def _money(x: float | None) -> str:
    if x is None:
        return "–"
    return f"${x:.2f}" if x >= 1 else f"${x:.4f}"


def _delta(before: float | None, after: float | None) -> str:
    if before is None or after is None:
        return "–"
    d = after - before
    if abs(d) < 0.005:
        return "±0"
    return f"{'+' if d > 0 else '−'}{abs(d):.0%}"


def _details(s: TaskStat) -> str:
    parts = []
    if s.failed_checks:
        items = list(s.failed_checks.items())
        more = f" (+{len(items) - 4} more)" if len(items) > 4 else ""
        parts.append("failed: " + ", ".join(f"{k} ×{n}" for k, n in items[:4]) + more)
    if s.agent_errors:
        parts.append("agent errors: " + ", ".join(f"{k} ×{n}" for k, n in s.agent_errors.items()))
    return "; ".join(parts) or "; ".join(s.failure_examples[:2])


def render(
    run: Mapping[str, Any],
    trials: list[Mapping[str, Any]],
    stats: list[TaskStat],
    summaries: list[AgentSummary],
    cmp: Comparison | None,
    baseline: dict | None,
    violations: list[str] | None = None,
) -> str:
    L: list[str] = []
    suite = run["suite"] or "adhoc"
    L.append(f"# Eval report: {suite} · {run['job_name']}")
    sha = (run["git_sha"] or "")[:10] or "–"
    L.append(
        f"Run `{run['run_id']}` · commit `{sha}` ({run['git_branch'] or '–'}) · started {run['started_at'] or '–'} "
        f"· {run['n_trials']} trials"
    )
    if baseline:
        L.append(f"Compared with baseline `{baseline.get('job_name')}` (commit `{(baseline.get('git_sha') or '')[:10] or '–'}`).")
    else:
        L.append("No baseline for this suite yet. Set one with `evalkit baseline set <run>`.")
    L.append("")

    if violations is not None:
        L.append("## Gate: " + ("✅ PASS" if not violations else f"❌ FAIL ({len(violations)})"))
        L.extend(f"- {v}" for v in violations)
        L.append("")

    L.append("## Agents")
    L.append("| Agent | Model | Pass rate | vs baseline | pass^k | pass@k | Flaky | Infra errors | Cost | Avg agent time |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for s in summaries:
        before = cmp.agent_deltas.get(s.agent_label, (None, None))[0] if cmp else None
        L.append(
            f"| {s.agent_label} | {s.model or '–'} | **{_pct(s.pass_rate)}** | {_delta(before, s.pass_rate)} "
            f"| {_pct(s.pass_all_rate)} | {_pct(s.pass_any_rate)} | {s.flaky_tasks} | {s.infra_errors} "
            f"| {('~' if s.cost_estimated and s.cost_usd is not None else '') + _money(s.cost_usd)} "
            f"| {'–' if s.mean_agent_sec is None else f'{s.mean_agent_sec:.0f}s'} |"
        )
    if any(s.cost_estimated for s in summaries):
        L.append("~ cost estimated from token counts and OpenRouter list prices (the agent reported none).")
    judge_total = sum(s.judge_cost_usd or 0 for s in summaries)
    if judge_total:
        L.append(f"Rubric judge cost for this run: {_money(judge_total)}.")
    L.append("")

    cats = sorted({c for s in summaries for c in s.by_category})
    if cats:
        L.append("## By category")
        L.append("| Agent | " + " | ".join(cats) + " |")
        L.append("|---|" + "---|" * len(cats))
        for s in summaries:
            L.append(f"| {s.agent_label} | " + " | ".join(_pct(s.by_category.get(c)) for c in cats) + " |")
        L.append("")

    if cmp and cmp.changes:
        order = ["newly_failing", "worse", "fixed", "better", "new", "removed"]
        names = {
            "newly_failing": "🔴 Newly failing",
            "worse": "🟠 Worse",
            "fixed": "🟢 Fixed",
            "better": "🟢 Better",
            "new": "🆕 New task",
            "removed": "Removed",
        }
        L.append("## Changes vs baseline")
        L.append("| Change | Agent | Task | Before | After |")
        L.append("|---|---|---|---|---|")
        for c in sorted(cmp.changes, key=lambda c: (order.index(c.kind), c.agent_label, c.task_name)):
            L.append(f"| {names[c.kind]} | {c.agent_label} | {c.task_name} | {_pct(c.before)} | {_pct(c.after)} |")
        L.append("")

    failing = [s for s in stats if s.pass_rate is not None and s.pass_rate < 1.0]
    if failing:
        L.append("## Tasks not passing every attempt")
        L.append("| Task | Category | Agent | Passed | Mean reward | Details |")
        L.append("|---|---|---|---|---|---|")
        for s in sorted(failing, key=lambda s: (s.pass_rate, s.task_name)):
            detail = _details(s)
            flag = " (flaky)" if s.flaky else ""
            L.append(
                f"| {s.task_name} | {s.category} | {s.agent_label} | {s.passes}/{s.scored}{flag} "
                f"| {'–' if s.mean_reward is None else f'{s.mean_reward:.2f}'} | {detail} |"
            )
        L.append("")

    unscored = [s for s in stats if s.pass_rate is None]
    if unscored:
        L.append("## Could not be scored (infrastructure errors)")
        for s in unscored:
            L.append(f"- {s.task_name} · {s.agent_label}: " + "; ".join(s.failure_examples[:2]))
        L.append("")

    L.append(f"Trial logs: `{run['job_dir']}` · browse with `harbor view {run['job_dir'].rsplit('/', 1)[0]}`")
    return "\n".join(L) + "\n"
