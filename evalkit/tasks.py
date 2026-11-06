"""Discover Harbor tasks in the task library and read evalkit metadata from task.toml."""

from __future__ import annotations

import fnmatch
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .config import Project


@dataclass
class TaskInfo:
    path: Path                 # absolute path to the task folder
    rel_path: str              # path relative to the project root, e.g. tasks/capability/x
    name: str                  # [task].name from task.toml
    category: str              # capability | regression | adversarial (from the folder)
    tags: list[str] = field(default_factory=list)
    difficulty: str = "unknown"
    owner: str = ""
    pass_threshold: float = 1.0
    verifier_kind: str = "tests"   # "judge" when tests/rubric.json exists
    meta: dict = field(default_factory=dict)


def _category_for(project: Project, task_dir: Path) -> str:
    rel = task_dir.resolve().relative_to(project.tasks_dir).parts
    return rel[0] if len(rel) > 1 and rel[0] in project.categories else "uncategorized"


def load_task(project: Project, task_dir: Path) -> TaskInfo:
    cfg = tomllib.loads((task_dir / "task.toml").read_text())
    meta = cfg.get("metadata", {}) or {}
    tags = meta.get("tags", [])
    return TaskInfo(
        path=task_dir.resolve(),
        rel_path=project.rel(task_dir),
        name=(cfg.get("task") or {}).get("name") or task_dir.name,
        category=_category_for(project, task_dir),
        tags=[str(t) for t in tags] if isinstance(tags, list) else [],
        difficulty=str(meta.get("difficulty", "unknown")),
        owner=str(meta.get("owner", "")),
        pass_threshold=float(meta.get("pass_threshold", 1.0)),
        verifier_kind="judge" if (task_dir / "tests" / "rubric.json").is_file() else "tests",
        meta=meta,
    )


def discover(project: Project) -> list[TaskInfo]:
    found = sorted({p.parent for p in project.tasks_dir.rglob("task.toml")})
    return [load_task(project, d) for d in found]


def select(
    tasks: list[TaskInfo],
    categories: list[str] | None = None,
    tags: list[str] | None = None,
    include: list[str] | None = None,
    exclude: list[str] | None = None,
) -> list[TaskInfo]:
    out = []
    for t in tasks:
        if categories and t.category not in categories:
            continue
        if tags and not set(tags) & set(t.tags):
            continue
        if include and not any(fnmatch.fnmatch(t.rel_path, g) for g in include):
            continue
        if exclude and any(fnmatch.fnmatch(t.rel_path, g) for g in exclude):
            continue
        out.append(t)
    return out


def index(tasks: list[TaskInfo]) -> dict[str, TaskInfo]:
    """Lookup by task name and by relative path."""
    idx: dict[str, TaskInfo] = {}
    for t in tasks:
        idx[t.name] = t
        idx[t.rel_path] = t
    return idx
