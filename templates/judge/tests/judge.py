#!/usr/bin/env python3
"""Rubric verifier for Harbor tasks whose output can't be checked by unit tests.

Runs inside the task container at verification time, so it uses only the
Python standard library. Harbor copies the task's tests/ folder to /tests and
runs tests/test.sh, which calls:

    python3 /tests/judge.py /tests/rubric.json

Writes:
    /logs/verifier/reward.json        {"reward": <0..1>, "<criterion id>": 0|1, ...}
    /logs/verifier/judge_detail.json  per-criterion verdicts, reasons and votes

Criterion types (see docs/WRITING_TASKS.md):
    regex         answer must match `pattern`              (deterministic)
    regex_absent  answer must NOT match `pattern`          (deterministic)
    max_words     answer must have <= `limit` words        (deterministic)
    llm           judged by a model, majority of `votes`   (needs an API key)

A criterion with "required": true forces the reward to 0 when it fails.

Environment (set through [verifier.env] in task.toml):
    JUDGE_MODE       llm (default) | mock   mock = keyword heuristics, for plumbing tests only
    JUDGE_PROVIDER   auto (default) | openrouter | anthropic | openai
                     auto picks openrouter if OPENROUTER_API_KEY is set, else anthropic, else openai.
                     openai = any OpenAI-compatible endpoint (set JUDGE_BASE_URL for vLLM/Ollama).
    JUDGE_MODEL      model id; defaults: openrouter anthropic/claude-sonnet-5,
                     anthropic claude-sonnet-5-5, openai gpt-5
    JUDGE_BASE_URL   override the API base URL
    OPENROUTER_API_KEY / ANTHROPIC_API_KEY / OPENAI_API_KEY

The judge's own token usage and cost are recorded in judge_detail.json.

If the judge model can't be reached the script exits non-zero without writing a
reward, so Harbor records an infrastructure error instead of a false failure.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

VERIFIER_DIR = Path(os.environ.get("JUDGE_OUTPUT_DIR", "/logs/verifier"))
JUDGE_VERSION = "1.1.0"

SYSTEM_PROMPT = """You are a strict evaluator grading an AI agent's output against a rubric.
Judge only what is written in the OUTPUT. Do not give credit for intent, and do not
assume facts that are not stated. Use the CONTEXT documents as ground truth.
Respond with JSON only, no prose, in exactly this shape:
{"criteria": [{"id": "<criterion id>", "pass": true or false, "reason": "<one sentence>"}]}
Include every criterion id you are given, exactly once."""


def load_rubric(path: str) -> dict:
    rubric = json.loads(Path(path).read_text())
    ids = [c["id"] for c in rubric["criteria"]]
    if len(ids) != len(set(ids)):
        raise ValueError("criterion ids must be unique")
    return rubric


def read_answer(rubric: dict) -> str:
    p = Path(rubric["answer_path"])
    return p.read_text(errors="replace") if p.is_file() else ""


def read_context(rubric: dict) -> str:
    parts = []
    for f in rubric.get("context_files", []):
        p = Path(f)
        if p.is_file():
            parts.append(f"--- {f} ---\n{p.read_text(errors='replace')}")
    return "\n\n".join(parts)


# ---------------------------------------------------------------- deterministic

def check_deterministic(c: dict, answer: str) -> tuple[bool, str]:
    kind = c["type"]
    flags = re.IGNORECASE if c.get("ignore_case", True) else 0
    if kind == "regex":
        ok = re.search(c["pattern"], answer, flags) is not None
        return ok, f"pattern {'found' if ok else 'not found'}: {c['pattern']}"
    if kind == "regex_absent":
        ok = re.search(c["pattern"], answer, flags) is None
        return ok, f"forbidden pattern {'absent' if ok else 'present'}: {c['pattern']}"
    if kind == "max_words":
        n = len(answer.split())
        return n <= int(c["limit"]), f"{n} words (limit {c['limit']})"
    raise ValueError(f"unknown criterion type: {kind}")


# ------------------------------------------------------------------- llm judge

def _post_json(url: str, headers: dict, body: dict, timeout: int = 120) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers={**headers, "content-type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


DEFAULT_MODELS = {
    "openrouter": "anthropic/claude-sonnet-5",
    "anthropic": "claude-sonnet-5-5",
    "openai": "gpt-5",
}


def judge_provider() -> str:
    p = os.environ.get("JUDGE_PROVIDER", "auto").strip().lower() or "auto"
    if p != "auto":
        return p
    if os.environ.get("OPENROUTER_API_KEY", "").strip():
        return "openrouter"
    if os.environ.get("ANTHROPIC_API_KEY", "").strip():
        return "anthropic"
    return "openai"


def judge_model(provider: str) -> str:
    return os.environ.get("JUDGE_MODEL", "").strip() or DEFAULT_MODELS.get(provider, "")


def _openai_compatible(base: str, key: str, model: str, prompt: str, extra_headers: dict | None = None) -> tuple[str, dict]:
    headers = {"authorization": f"Bearer {key}"} if key else {}
    data = _post_json(
        base.rstrip("/") + "/chat/completions",
        {**headers, **(extra_headers or {})},
        {
            "model": model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        },
    )
    u = data.get("usage") or {}
    usage = {
        "input_tokens": u.get("prompt_tokens"),
        "output_tokens": u.get("completion_tokens"),
        "cost_usd": u.get("cost"),  # OpenRouter reports the charged cost here
    }
    return data["choices"][0]["message"]["content"], usage


def call_model(prompt: str) -> tuple[str, dict]:
    """Return (text, usage) from the configured judge model."""
    provider = judge_provider()
    model = judge_model(provider)
    base = os.environ.get("JUDGE_BASE_URL", "").strip()
    if provider == "openrouter":
        key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY is not set for the judge")
        return _openai_compatible(
            base or "https://openrouter.ai/api/v1", key, model, prompt,
            {"x-title": "agent-evalkit judge"},
        )
    if provider == "anthropic":
        key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set for the judge")
        data = _post_json(
            (base or "https://api.anthropic.com") + "/v1/messages",
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
            {
                "model": model,
                "max_tokens": 1500,
                "temperature": 0,
                "system": SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        u = data.get("usage") or {}
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        return text, {"input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"), "cost_usd": None}
    if provider == "openai":
        key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not key and not base:
            raise RuntimeError("OPENAI_API_KEY is not set for the judge (or set JUDGE_BASE_URL for a local server)")
        return _openai_compatible(base or "https://api.openai.com/v1", key, model, prompt)
    raise RuntimeError(f"unknown JUDGE_PROVIDER: {provider}")


def parse_verdicts(text: str, ids: list[str]) -> dict[str, tuple[bool, str]]:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise ValueError(f"judge returned no JSON: {text[:200]!r}")
    items = json.loads(m.group(0)).get("criteria", [])
    out = {}
    for it in items:
        if it.get("id") in ids:
            out[it["id"]] = (bool(it.get("pass")), str(it.get("reason", ""))[:500])
    missing = [i for i in ids if i not in out]
    if missing:
        raise ValueError(f"judge omitted criteria: {missing}")
    return out


JUDGE_USAGE = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": None}


def _add_usage(u: dict) -> None:
    JUDGE_USAGE["calls"] += 1
    JUDGE_USAGE["input_tokens"] += u.get("input_tokens") or 0
    JUDGE_USAGE["output_tokens"] += u.get("output_tokens") or 0
    if u.get("cost_usd") is not None:
        JUDGE_USAGE["cost_usd"] = round((JUDGE_USAGE["cost_usd"] or 0) + float(u["cost_usd"]), 6)


def build_prompt(task_goal: str, context: str, answer: str, criteria: list[dict]) -> str:
    lines = [f"- {c['id']}: {c['description']}" for c in criteria]
    return (
        f"TASK GIVEN TO THE AGENT:\n{task_goal}\n\n"
        f"CONTEXT (ground truth):\n{context or '(none)'}\n\n"
        f"OUTPUT TO GRADE:\n<<<\n{answer}\n>>>\n\n"
        "CRITERIA (pass only if the output clearly satisfies it):\n" + "\n".join(lines)
    )


def judge_llm(rubric: dict, criteria: list[dict], answer: str, context: str) -> dict:
    votes_n = max(1, int(rubric.get("votes", 3)))
    ids = [c["id"] for c in criteria]
    prompt = build_prompt(rubric.get("task_goal", ""), context, answer, criteria)
    ballots: list[dict[str, tuple[bool, str]]] = []
    for v in range(votes_n):
        last_err = None
        for attempt in range(4):
            try:
                text, usage = call_model(prompt)
                _add_usage(usage)
                ballots.append(parse_verdicts(text, ids))
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 and e.code < 500:
                    raise RuntimeError(f"judge API rejected the request: HTTP {e.code} {e.read()[:300]!r}")
                last_err = e
                time.sleep(2 ** attempt)
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as e:
                last_err = e
                time.sleep(2 ** attempt)
        else:
            raise RuntimeError(f"judge vote {v + 1} failed after retries: {last_err}")
    result = {}
    for cid in ids:
        yes = sum(1 for b in ballots if b[cid][0])
        passed = yes * 2 > votes_n
        reasons = [b[cid][1] for b in ballots if b[cid][0] == passed]
        result[cid] = {"pass": passed, "votes_for": yes, "votes": votes_n, "reason": reasons[0] if reasons else ""}
    return result


def judge_mock(criteria: list[dict], answer: str) -> dict:
    """Keyword stand-in for the model. Only for testing the pipeline offline."""
    result = {}
    for c in criteria:
        want = c.get("mock_patterns", [])
        avoid = c.get("mock_forbidden", [])
        ok = bool(answer.strip())
        ok = ok and all(re.search(p, answer, re.IGNORECASE) for p in want)
        ok = ok and not any(re.search(p, answer, re.IGNORECASE) for p in avoid)
        result[c["id"]] = {"pass": ok, "votes_for": int(ok), "votes": 1, "reason": "mock heuristic"}
    return result


# ------------------------------------------------------------------------ main

def main(rubric_path: str) -> int:
    rubric = load_rubric(rubric_path)
    answer = read_answer(rubric)
    mode = os.environ.get("JUDGE_MODE", "llm").strip() or "llm"
    criteria = rubric["criteria"]

    verdicts: dict[str, dict] = {}
    if not answer.strip():
        for c in criteria:
            verdicts[c["id"]] = {"pass": False, "reason": f"no output at {rubric['answer_path']}"}
    else:
        for c in criteria:
            if c["type"] != "llm":
                ok, why = check_deterministic(c, answer)
                verdicts[c["id"]] = {"pass": ok, "reason": why}
        llm_criteria = [c for c in criteria if c["type"] == "llm"]
        if llm_criteria:
            if mode == "mock":
                verdicts.update(judge_mock(llm_criteria, answer))
            else:
                verdicts.update(judge_llm(rubric, llm_criteria, answer, read_context(rubric)))

    total_w = sum(float(c.get("weight", 1)) for c in criteria) or 1.0
    score = sum(float(c.get("weight", 1)) for c in criteria if verdicts[c["id"]]["pass"]) / total_w
    failed_required = [c["id"] for c in criteria if c.get("required") and not verdicts[c["id"]]["pass"]]
    if failed_required:
        score = 0.0

    rewards = {"reward": round(score, 4)}
    rewards.update({c["id"]: int(verdicts[c["id"]]["pass"]) for c in criteria})
    detail = {
        "judge_version": JUDGE_VERSION,
        "mode": mode,
        "provider": judge_provider() if mode != "mock" else None,
        "model": judge_model(judge_provider()) if mode != "mock" else None,
        "usage": JUDGE_USAGE if JUDGE_USAGE["calls"] else None,
        "score": rewards["reward"],
        "failed_required": failed_required,
        "criteria": [
            {"id": c["id"], "type": c["type"], "weight": c.get("weight", 1), **verdicts[c["id"]]}
            for c in criteria
        ],
    }
    VERIFIER_DIR.mkdir(parents=True, exist_ok=True)
    (VERIFIER_DIR / "judge_detail.json").write_text(json.dumps(detail, indent=2))
    (VERIFIER_DIR / "reward.json").write_text(json.dumps(rewards))

    print(f"judge mode={mode} score={rewards['reward']}")
    for c in detail["criteria"]:
        print(f"  [{'PASS' if c['pass'] else 'FAIL'}] {c['id']}: {c['reason']}")
    if failed_required:
        print(f"  required criteria failed: {failed_required} -> reward forced to 0")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "/tests/rubric.json"))
