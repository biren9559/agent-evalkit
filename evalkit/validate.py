"""Task-quality checks.

Static checks (fast, no Docker): required files, metadata, rubric shape, judge copy in sync,
template TODOs left behind.

Oracle check (`--oracle`, needs Docker): runs every selected task with Harbor's
`oracle` agent (applies solution/solve.sh) and `nop` agent (does nothing):
    oracle must PASS  -> the task is solvable and the verifier accepts a correct answer
    nop must FAIL     -> the verifier isn't trivially satisfied by the starting state
"""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass, field

from .config import Project
from .ingest import parse_job
from .runner import run_job
from .suites import AgentSpec, Suite
from .tasks import TaskInfo

KNOWN_CRITERIA = {"regex", "regex_absent", "max_words", "llm"}


@dataclass
class Finding:
    task: str
    level: str   # error | warning
    message: str


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)

    def add(self, task: TaskInfo | str, level: str, msg: str) -> None:
        self.findings.append(Finding(task if isinstance(task, str) else task.rel_path, level, msg))

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "error"]


def _has_todo(text: str) -> bool:
    return "TODO" in text


def static_checks(project: Project, tasks: list[TaskInfo], all_tasks: list[TaskInfo]) -> Report:
    r = Report()
    names: dict[str, str] = {}
    for t in all_tasks:
        if t.name in names and names[t.name] != t.rel_path:
            r.add(t, "error", f"task name {t.name!r} also used by {names[t.name]}")
        names.setdefault(t.name, t.rel_path)

    judge_src = project.judge_source.read_bytes() if project.judge_source.is_file() else None
    for t in tasks:
        p = t.path
        try:
            tomllib.loads((p / "task.toml").read_text())
        except tomllib.TOMLDecodeError as e:
            r.add(t, "error", f"task.toml does not parse: {e}")
            continue
        if _has_todo((p / "task.toml").read_text()):
            r.add(t, "error", "task.toml still contains TODO")
        if t.category == "uncategorized":
            r.add(t, "error", f"put the task under one of: {', '.join(project.categories)}")
        instr = p / "instruction.md"
        if not instr.is_file() or not instr.read_text().strip():
            r.add(t, "error", "instruction.md is missing or empty")
        elif _has_todo(instr.read_text()):
            r.add(t, "error", "instruction.md still contains TODO")
        if not (p / "environment" / "Dockerfile").is_file():
            r.add(t, "error", "environment/Dockerfile is missing")
        test_sh = p / "tests" / "test.sh"
        if not test_sh.is_file():
            r.add(t, "error", "tests/test.sh is missing")
        elif not os.access(test_sh, os.X_OK):
            r.add(t, "warning", "tests/test.sh is not executable (chmod +x)")
        solve = p / "solution" / "solve.sh"
        if not solve.is_file():
            r.add(t, "error", "solution/solve.sh is missing (needed for the oracle check)")
        elif _has_todo(solve.read_text()):
            r.add(t, "error", "solution/solve.sh still contains TODO")
        for f in (p / "tests").glob("*.py"):
            if f.name != "judge.py" and _has_todo(f.read_text()):
                r.add(t, "error", f"tests/{f.name} still contains TODO")
        if not 0.0 <= t.pass_threshold <= 1.0:
            r.add(t, "error", f"metadata.pass_threshold must be between 0 and 1, got {t.pass_threshold}")
        if t.category == "regression" and not str(t.meta.get("origin", "")).strip("{} "):
            r.add(t, "warning", "regression task has no metadata.origin (link the incident or failing trial)")
        if t.verifier_kind == "judge":
            _check_rubric(r, t, judge_src)
    return r


def _check_rubric(r: Report, t: TaskInfo, judge_src: bytes | None) -> None:
    rubric_path = t.path / "tests" / "rubric.json"
    try:
        rubric = json.loads(rubric_path.read_text())
    except ValueError as e:
        r.add(t, "error", f"tests/rubric.json is not valid JSON: {e}")
        return
    if _has_todo(rubric_path.read_text()):
        r.add(t, "error", "tests/rubric.json still contains TODO")
    if not rubric.get("answer_path"):
        r.add(t, "error", "rubric.json needs answer_path")
    crits = rubric.get("criteria") or []
    if not crits:
        r.add(t, "error", "rubric.json has no criteria")
    ids = [c.get("id") for c in crits]
    if len(ids) != len(set(ids)) or None in ids:
        r.add(t, "error", "rubric criteria need unique ids")
    for c in crits:
        if c.get("type") not in KNOWN_CRITERIA:
            r.add(t, "error", f"criterion {c.get('id')}: unknown type {c.get('type')!r}")
        if not c.get("description"):
            r.add(t, "error", f"criterion {c.get('id')}: description is required")
        if float(c.get("weight", 1)) <= 0:
            r.add(t, "error", f"criterion {c.get('id')}: weight must be > 0")
        if c.get("type") in ("regex", "regex_absent") and not c.get("pattern"):
            r.add(t, "error", f"criterion {c.get('id')}: pattern is required")
    if not any(c.get("type") != "llm" for c in crits):
        r.add(t, "warning", "rubric has no deterministic criteria; consider adding a regex or max_words check")
    copy = t.path / "tests" / "judge.py"
    if not copy.is_file():
        r.add(t, "error", "tests/judge.py is missing (run `evalkit sync-judge`)")
    elif judge_src is not None and copy.read_bytes() != judge_src:
        r.add(t, "error", "tests/judge.py differs from shared/judge/judge.py (run `evalkit sync-judge`)")
    test_sh = t.path / "tests" / "test.sh"
    if test_sh.is_file() and "judge.py" not in test_sh.read_text():
        r.add(t, "error", "rubric.json exists but tests/test.sh does not call judge.py")


def oracle_check(project: Project, tasks: list[TaskInfo], environment: str, judge_mode: str | None) -> Report:
    r = Report()
    suite = Suite(
        name="validate",
        agents=[AgentSpec(label="oracle", name="oracle"), AgentSpec(label="nop", name="nop")],
        attempts=1,
        concurrency=4,
        environment=environment,
    )
    env = {"JUDGE_MODE": judge_mode} if judge_mode else None
    job_dir = run_job(project, suite, tasks, job_name=None, extra_env=env)
    _, trials = parse_job(project, job_dir)
    seen = {(tr.task_name, tr.agent_label): tr for tr in trials}
    for t in tasks:
        for label, should_pass in (("oracle", True), ("nop", False)):
            tr = seen.get((t.name, label))
            if tr is None:
                r.add(t, "error", f"{label}: no trial result found in {project.rel(job_dir)}")
                continue
            if tr.status == "infra_error":
                r.add(t, "error", f"{label}: could not be scored ({tr.exception_type}: {(tr.exception_message or '')[:200]})")
                continue
            if bool(tr.passed) != should_pass:
                what = "solution does not pass the verifier" if should_pass else "verifier passes when the agent does nothing"
                r.add(t, "error", f"{label}: {what} (reward {tr.reward}, threshold {tr.pass_threshold})")
    if not r.findings:
        r.add("(all)", "info", f"oracle passed and nop failed on all {len(tasks)} tasks · job {project.rel(job_dir)}")
    return r
