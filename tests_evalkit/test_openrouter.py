"""OpenRouter routing, model matrix and cost estimates."""

import json
import time

import pytest

from evalkit.config import EvalkitError, load_project
from evalkit.ingest import connect, ingest_job, load_trials
from evalkit.models import check_suite_models, estimate_cost, load_catalog, search
from evalkit.routing import KEY_TEMPLATE, route
from evalkit.suites import parse_suite

CATALOG = {"data": [
    {"id": "anthropic/claude-sonnet-5", "name": "Claude Sonnet 5", "context_length": 1000000,
     "pricing": {"prompt": "0.000003", "completion": "0.000015"}},
    {"id": "openai/gpt-5", "name": "GPT-5", "context_length": 400000,
     "pricing": {"prompt": "0.00000125", "completion": "0.00001"}},
]}


def test_route_claude_code_uses_anthropic_endpoint():
    model, env = route("claude-code", None, "anthropic/claude-sonnet-5", "openrouter")
    assert model == "anthropic/claude-sonnet-5"
    assert env == {
        "ANTHROPIC_BASE_URL": "https://openrouter.ai/api",
        "ANTHROPIC_AUTH_TOKEN": KEY_TEMPLATE,
        "ANTHROPIC_API_KEY": "",
    }


def test_route_litellm_agents_get_prefix():
    assert route("terminus-2", None, "openai/gpt-5", "openrouter") == ("openrouter/openai/gpt-5", {})
    # already prefixed stays single-prefixed
    assert route("terminus-2", None, "openrouter/openai/gpt-5", "openrouter")[0] == "openrouter/openai/gpt-5"


def test_route_custom_agent_gets_key_template_not_value():
    model, env = route(None, "pkg:Agent", "openai/gpt-5", "openrouter")
    assert model == "openai/gpt-5"
    assert env["OPENROUTER_API_KEY"] == KEY_TEMPLATE


def test_route_errors():
    with pytest.raises(EvalkitError, match="can't run via OpenRouter"):
        route("codex", None, "openai/gpt-5", "openrouter")
    with pytest.raises(EvalkitError, match="model slug"):
        route("terminus-2", None, "gpt-5", "openrouter")
    assert route("oracle", None, None, "openrouter") == (None, {})
    assert route("claude-code", None, "claude-sonnet-5-5", "direct") == ("claude-sonnet-5-5", {})


def test_model_matrix_expands_and_suite_env_wins():
    s = parse_suite({
        "name": "n",
        "via": "openrouter",
        "agents": [
            {"label": "t", "name": "terminus-2", "models": ["anthropic/claude-sonnet-5", "openai/gpt-5"]},
            {"label": "cc", "name": "claude-code", "model": "anthropic/claude-sonnet-5",
             "env": {"ANTHROPIC_BASE_URL": "https://proxy.internal/api"}},
        ],
    })
    assert [a.label for a in s.agents] == ["t-claude-sonnet-5", "t-gpt-5", "cc"]
    assert s.agents[1].harbor_config()["model_name"] == "openrouter/openai/gpt-5"
    assert s.agents[2].harbor_config()["env"]["ANTHROPIC_BASE_URL"] == "https://proxy.internal/api"


def test_unsupported_combo_fails_at_parse_time():
    with pytest.raises(EvalkitError):
        parse_suite({"via": "openrouter", "agents": [{"name": "codex", "model": "openai/gpt-5"}]})


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "evalkit.yaml").write_text("tasks_dir: tasks\n")
    (tmp_path / "tasks").mkdir()
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "openrouter_models.json").write_text(
        json.dumps({"fetched_at": time.time(), "catalog": CATALOG})
    )
    monkeypatch.chdir(tmp_path)
    return load_project()


def test_catalog_search_check_and_estimate(project):
    cat = load_catalog(project, fetch=False)
    assert [m.id for m in search(cat, "gpt")] == ["openai/gpt-5"]
    s = parse_suite({"via": "openrouter", "agents": [{"name": "terminus-2", "model": "openai/gpt-6"}]})
    assert "openai/gpt-5" in check_suite_models(s, cat)[0]
    # 1000 in * 1.25e-6 + 100 out * 1e-5 = 0.00225
    assert estimate_cost(cat, "openrouter/openai/gpt-5", 1000, 100) == pytest.approx(0.00225)
    assert estimate_cost(cat, "unknown/model", 1000, 100) is None


def test_ingest_estimates_missing_cost_and_reads_judge_cost(project):
    job = project.root / "jobs" / "j"
    t = job / "task__1"
    (t / "verifier").mkdir(parents=True)
    (job / "result.json").write_text(json.dumps({"id": "run-j"}))
    (t / "result.json").write_text(json.dumps({
        "id": "tr1", "trial_name": "task__1", "task_name": "t/task",
        "config": {"task": {"path": "tasks/capability/task"},
                   "agent": {"name": "terminus-2", "model_name": "openrouter/openai/gpt-5"}},
        "verifier_result": {"rewards": {"reward": 1.0}},
        "agent_result": {"n_input_tokens": 1000, "n_output_tokens": 100, "cost_usd": None},
    }))
    (t / "verifier" / "judge_detail.json").write_text(json.dumps({
        "model": "anthropic/claude-sonnet-5", "usage": {"calls": 3, "cost_usd": 0.015}, "criteria": []}))
    conn = connect(project.db_path)
    row = load_trials(conn, ingest_job(project, job, conn))[0]
    assert row["model"] == "openai/gpt-5"          # display slug, not the routed name
    assert row["agent_label"] == "terminus-2:openai/gpt-5"
    assert row["cost_usd"] == pytest.approx(0.00225) and row["cost_estimated"] == 1
    assert row["judge_cost_usd"] == pytest.approx(0.015)
