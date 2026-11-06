"""Dashboard API: shapes, suite scoping, read-only access and path confinement."""

import json
import sqlite3

import pytest

from evalkit.config import load_project
from evalkit.dashboard import api
from evalkit.ingest import connect, ingest_job


def _job(root, name, suite, outcomes):
    job = root / "jobs" / name
    job.mkdir(parents=True)
    (job / "result.json").write_text(json.dumps({"id": f"run-{name}", "started_at": f"2026-10-1{len(outcomes)}T00:00:00"}))
    (job / "evalkit_run.json").write_text(json.dumps({"suite": suite, "agents": [
        {"label": "a1", "name": "terminus-2", "model": "openrouter/openai/gpt-5", "model_slug": "openai/gpt-5"}]}))
    for i, ok in enumerate(outcomes):
        t = job / f"alpha__{i}"
        (t / "verifier").mkdir(parents=True)
        (t / "agent").mkdir()
        (t / "agent" / "log.txt").write_text(f"attempt {i}\n", newline="\n")
        (t / "verifier" / "test-stdout.txt").write_text("" if ok else "FAILED /tests/t.py::test_x - boom\n")
        (t / "result.json").write_text(json.dumps({
            "id": f"{name}-t{i}", "trial_name": f"alpha__{i}", "task_name": "t/alpha",
            "config": {"task": {"path": "tasks/capability/alpha"}, "agent": {"name": "terminus-2", "model_name": "openrouter/openai/gpt-5"}},
            "verifier_result": {"rewards": {"reward": 1.0 if ok else 0.0}},
            "agent_result": {"n_input_tokens": 100, "n_output_tokens": 10},
        }))
    return job


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "evalkit.yaml").write_text("tasks_dir: tasks\n")
    d = tmp_path / "tasks" / "capability" / "alpha"
    d.mkdir(parents=True)
    (d / "task.toml").write_text('[task]\nname = "t/alpha"\n[metadata]\nowner = "biren"\n')
    (d / "instruction.md").write_text("Do the thing.\n")
    (tmp_path / "secret.txt").write_text("do not serve")
    monkeypatch.chdir(tmp_path)
    p = load_project()
    conn = connect(p.db_path)
    ingest_job(p, _job(tmp_path, "nightly-1", "nightly", [True, True]), conn)
    ingest_job(p, _job(tmp_path, "nightly-2", "nightly", [True, False, False]), conn)
    ingest_job(p, _job(tmp_path, "smoke-1", "smoke", [False]), conn)
    conn.close()
    return p


def test_no_db_gives_helpful_404(tmp_path, monkeypatch):
    (tmp_path / "evalkit.yaml").write_text("")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(api.NotFound, match="no results yet"):
        api.suites(load_project(), {})


def test_suites_runs_history(project):
    s = {x["suite"]: x for x in api.suites(project, {})["suites"]}
    assert s["nightly"]["runs"] == 2 and s["smoke"]["runs"] == 1
    runs = api.runs(project, {"suite": "nightly"})["runs"]
    assert [r["run"]["job_name"] for r in runs] == ["nightly-2", "nightly-1"]
    a = runs[0]["agents"][0]
    assert (a["passes"], a["scored"], a["model"]) == (1, 3, "openai/gpt-5")
    pts = api.history(project, {"suite": "nightly"})["points"]
    assert [p["job_name"] for p in pts] == ["nightly-1", "nightly-2"]  # oldest first


def test_run_detail_grid(project):
    d = api.run_detail(project, "nightly-2", {})
    cell = d["cells"][0]
    assert [x["passed"] for x in cell["attempt_list"]] == [1, 0, 0]
    assert cell["failed_checks"] == {"test_x": 2}
    with pytest.raises(api.NotFound):
        api.run_detail(project, "nope", {})


def test_task_detail_is_scoped_to_suite(project):
    d = api.task_detail(project, "t/alpha", {"suite": "nightly"})
    assert {t["job_name"] for t in d["recent_trials"]} == {"nightly-1", "nightly-2"}
    assert d["task"]["owner"] == "biren" and d["task"]["instruction"].startswith("Do the thing")
    assert len(d["history"]) == 2


def test_trial_files_are_confined(project):
    d = api.trial_detail(project, "nightly-2", "alpha__1", {})
    assert "agent/log.txt" in [f["path"] for f in d["files"]]
    assert d["trial"]["failed_checks"] == ["test_x"]
    assert api.trial_file(project, "nightly-2", "alpha__1", {"path": "agent/log.txt"})["text"] == "attempt 1\n"
    for bad in ["../../../secret.txt", "/etc/passwd", "../alpha__0/agent/log.txt", ""]:
        with pytest.raises(api.NotFound):
            api.trial_file(project, "nightly-2", "alpha__1", {"path": bad})


def test_api_opens_database_read_only(project):
    conn = api._ro(project)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM runs")
