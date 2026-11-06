"""Unit tests for evalkit itself. Synthetic Harbor job folders, no Docker needed."""

import json
from pathlib import Path

import pytest

from evalkit.analysis import agent_summaries, task_stats
from evalkit.compare import compare, gate, make_baseline
from evalkit.config import load_project
from evalkit.ingest import connect, ingest_job, load_trials
from evalkit.suites import Gate, parse_suite
from evalkit.tasks import discover, select


def _task(root: Path, category: str, slug: str, threshold: float = 1.0, tags=("smoke",)):
    d = root / "tasks" / category / slug
    (d / "tests").mkdir(parents=True)
    (d / "task.toml").write_text(
        f'[task]\nname = "t/{slug}"\n[metadata]\npass_threshold = {threshold}\ntags = {json.dumps(list(tags))}\n'
    )
    return d


def _trial(job: Path, name: str, task: str, path: str, agent: str, reward=None, exc=None, failed_tests=()):
    d = job / name
    (d / "verifier").mkdir(parents=True)
    res = {
        "id": f"id-{name}",
        "trial_name": name,
        "task_name": task,
        "config": {"task": {"path": path}, "agent": {"name": agent, "model_name": "m1"}},
        "verifier_result": {"rewards": {"reward": reward}} if reward is not None else None,
        "exception_info": {"exception_type": exc, "exception_message": "x"} if exc else None,
        "agent_result": {"cost_usd": 0.01},
        "started_at": "2026-10-15T05:00:00Z",
        "finished_at": "2026-10-15T05:01:00Z",
        "agent_execution": {"started_at": "2026-10-15T05:00:10Z", "finished_at": "2026-10-15T05:00:40Z"},
    }
    (d / "result.json").write_text(json.dumps(res))
    (d / "verifier" / "test-stdout.txt").write_text(
        "".join(f"FAILED /tests/test_outputs.py::{t} - AssertionError\n" for t in failed_tests)
    )


def _job(root: Path, name: str, trials: list[tuple]):
    job = root / "jobs" / name
    job.mkdir(parents=True)
    (job / "result.json").write_text(json.dumps({"id": f"run-{name}", "started_at": f"2026-10-15T0{len(name)}:00:00"}))
    for i, t in enumerate(trials):
        _trial(job, f"{t[0]}__{i}", f"t/{t[0]}", t[1], "agentx", *t[2:])
    return job


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "evalkit.yaml").write_text("tasks_dir: tasks\n")
    _task(tmp_path, "capability", "alpha")
    _task(tmp_path, "capability", "judge-task", threshold=0.8, tags=("judge",))
    _task(tmp_path, "regression", "old-bug")
    monkeypatch.chdir(tmp_path)
    return load_project()


def test_discover_and_select(project):
    tasks = discover(project)
    assert {t.category for t in tasks} == {"capability", "regression"}
    assert [t.name for t in select(tasks, tags=["judge"])] == ["t/judge-task"]
    assert len(select(tasks, categories=["regression"])) == 1


def _analyze(project, job):
    conn = connect(project.db_path)
    run_id = ingest_job(project, job, conn, "smoke")
    trials = load_trials(conn, run_id)
    stats = task_stats(trials)
    return trials, stats, agent_summaries(trials, stats)


def test_ingest_statuses_thresholds_and_flaky(project):
    job = _job(project.root, "j1", [
        ("alpha", "tasks/capability/alpha", 1.0),
        ("alpha", "tasks/capability/alpha", 0.0, None, ["test_rounding"]),
        ("judge-task", "tasks/capability/judge-task", 0.85),            # >= 0.8 passes
        ("judge-task", "tasks/capability/judge-task", 0.75),            # < 0.8 fails
        ("old-bug", "tasks/regression/old-bug", None, "AgentTimeoutError"),  # agent fault -> fail
        ("old-bug", "tasks/regression/old-bug", None, "EnvironmentStartTimeoutError"),  # infra -> excluded
    ])
    trials, stats, summaries = _analyze(project, job)
    by = {s.task_name: s for s in stats}
    assert by["t/alpha"].pass_rate == 0.5 and by["t/alpha"].flaky
    assert by["t/alpha"].failed_checks == {"test_rounding": 1}
    assert by["t/judge-task"].passes == 1
    assert by["t/old-bug"].scored == 1 and by["t/old-bug"].infra_errors == 1 and by["t/old-bug"].pass_rate == 0.0
    assert by["t/old-bug"].category == "regression"
    assert summaries[0].pass_rate == pytest.approx((0.5 + 0.5 + 0.0) / 3, abs=1e-3)


def test_reingest_replaces_rows(project):
    job = _job(project.root, "j1", [("alpha", "tasks/capability/alpha", 1.0)])
    conn = connect(project.db_path)
    ingest_job(project, job, conn)
    ingest_job(project, job, conn)
    assert conn.execute("SELECT COUNT(*) FROM trials").fetchone()[0] == 1


def test_gate_against_baseline(project):
    base_job = _job(project.root, "base", [
        ("alpha", "tasks/capability/alpha", 1.0),
        ("judge-task", "tasks/capability/judge-task", 0.9),
        ("old-bug", "tasks/regression/old-bug", 1.0),
    ])
    _, bstats, bsum = _analyze(project, base_job)
    baseline = make_baseline({"run_id": "run-base", "job_name": "base"}, "smoke", bsum, bstats)

    new_job = _job(project.root, "newer", [
        ("alpha", "tasks/capability/alpha", 0.0),
        ("judge-task", "tasks/capability/judge-task", 0.9),
        ("old-bug", "tasks/regression/old-bug", 0.0),
    ])
    _, stats, summ = _analyze(project, new_job)
    cmp = compare(baseline, summ, stats)
    kinds = {c.task_name: c.kind for c in cmp.changes}
    assert kinds == {"t/alpha": "newly_failing", "t/old-bug": "newly_failing"}
    v = gate(Gate(max_pass_rate_drop=0.1), summ, stats, cmp)
    assert any("fell from" in x for x in v)
    assert any("regression task t/old-bug" in x for x in v)

    ok = gate(Gate(max_pass_rate_drop=None, fail_on_newly_failing=False, fail_on_regression_tasks=False), summ, stats, cmp)
    assert ok == []


def test_suite_parsing_and_labels():
    s = parse_suite({
        "name": "smoke",
        "agents": [
            {"label": "a", "name": "claude-code", "model": "anthropic/x"},
            {"import_path": "pkg.mod:Agent", "kwargs": {"command": "run"}},
        ],
    })
    assert s.agents[0].harbor_config() == {"name": "claude-code", "model_name": "anthropic/x"}
    assert s.agents[1].label == "Agent:default"
    assert s.agents[1].harbor_config()["import_path"] == "pkg.mod:Agent"
    with pytest.raises(Exception):
        parse_suite({"agents": [{"label": "x", "name": "a"}, {"label": "x", "name": "b"}]})
