"""Turn a suite into a Harbor JobConfig, run it, and record run metadata next to the job."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .config import EvalkitError, Project
from .suites import Suite
from .tasks import TaskInfo

SIDECAR = "evalkit_run.json"


def git_info(root: Path) -> dict:
    def git(*args: str) -> str | None:
        try:
            out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=10)
            return out.stdout.strip() or None if out.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None

    return {
        "git_sha": os.environ.get("GITHUB_SHA") or git("rev-parse", "HEAD"),
        "git_branch": os.environ.get("GITHUB_HEAD_REF") or os.environ.get("GITHUB_REF_NAME") or git("rev-parse", "--abbrev-ref", "HEAD"),
        "git_dirty": bool(git("status", "--porcelain")),
    }


def default_job_name(suite_name: str) -> str:
    return f"{suite_name}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"


def build_job_config(project: Project, suite: Suite, tasks: list[TaskInfo], job_name: str) -> dict:
    if not tasks:
        raise EvalkitError(f"suite {suite.name} selected no tasks")
    if not suite.agents:
        raise EvalkitError(f"suite {suite.name} has no agents")
    return {
        "job_name": job_name,
        "jobs_dir": project.rel(project.jobs_dir),
        "n_attempts": suite.attempts,
        "n_concurrent_trials": suite.concurrency,
        "timeout_multiplier": suite.timeout_multiplier,
        "quiet": True,
        "environment": {"type": suite.environment},
        "agents": [a.harbor_config() for a in suite.agents],
        "tasks": [{"path": t.rel_path} for t in tasks],
    }


def write_sidecar(job_dir: Path, project: Project, suite: Suite, tasks: list[TaskInfo], extra: dict | None = None) -> None:
    job_dir.mkdir(parents=True, exist_ok=True)
    data = {
        "suite": suite.name,
        "suite_file": project.rel(suite.path) if suite.path else None,
        "agents": [
            {
                "label": a.label,
                "name": a.name,
                "import_path": a.import_path,
                "model": a.harbor_model,      # what Harbor ran (e.g. openrouter/openai/gpt-5)
                "model_slug": a.model,        # what the suite says (e.g. openai/gpt-5)
                "via": a.via,
            }
            for a in suite.agents
        ],
        "tasks": [t.rel_path for t in tasks],
        "attempts": suite.attempts,
        "environment": suite.environment,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        **git_info(project.root),
        **(extra or {}),
    }
    (job_dir / SIDECAR).write_text(json.dumps(data, indent=2))


def harbor_bin() -> list[str]:
    exe = shutil.which("harbor")
    if exe:
        return [exe]
    raise EvalkitError("`harbor` CLI not found. Install it with: pip install harbor  (or uv tool install harbor)")


def run_job(
    project: Project,
    suite: Suite,
    tasks: list[TaskInfo],
    job_name: str | None = None,
    extra_env: dict[str, str] | None = None,
    dry_run: bool = False,
) -> Path:
    """Run the suite through `harbor run -c <config>`. Returns the job directory."""
    job_name = job_name or default_job_name(suite.name)
    cfg = build_job_config(project, suite, tasks, job_name)
    cfg_dir = project.jobs_dir / "_configs"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = cfg_dir / f"{job_name}.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False))

    cmd = [*harbor_bin(), "run", "-c", str(cfg_path), "-y"]
    if dry_run:
        cmd.append("--print-config")
    print(f"$ {' '.join(cmd)}", file=sys.stderr)
    env = {**os.environ, **(extra_env or {})}
    proc = subprocess.run(cmd, cwd=project.root, env=env)
    job_dir = project.jobs_dir / job_name
    if dry_run:
        if proc.returncode != 0:
            raise EvalkitError(f"harbor rejected the generated config ({cfg_path})")
        return job_dir
    if proc.returncode != 0 and not (job_dir / "result.json").is_file():
        raise EvalkitError(f"harbor run failed (exit {proc.returncode}); config: {cfg_path}")
    write_sidecar(job_dir, project, suite, tasks)
    return job_dir
