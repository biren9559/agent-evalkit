"""Create new tasks from templates and keep the shared judge in sync."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from .config import EvalkitError, Project
from .tasks import discover

TEXT_SUFFIXES = {".toml", ".md", ".py", ".sh", ".json", ".txt", ""}


def new_task(project: Project, spec: str, kind: str, author: str, origin: str, namespace: str) -> Path:
    """spec is <category>/<slug>, e.g. regression/refund-ignores-shipping."""
    try:
        category, slug = spec.strip("/").split("/")
    except ValueError:
        raise EvalkitError("task must be given as <category>/<slug>, e.g. regression/refund-shipping")
    if category not in project.categories:
        raise EvalkitError(f"category must be one of {project.categories}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
        raise EvalkitError("slug must be lowercase letters, digits and hyphens")
    template = project.templates_dir / kind
    if not template.is_dir():
        raise EvalkitError(f"no template {kind!r} in {project.rel(project.templates_dir)}")
    dest = project.tasks_dir / category / slug
    if dest.exists():
        raise EvalkitError(f"{project.rel(dest)} already exists")

    shutil.copytree(template, dest)
    values = {"{{TASK_NAME}}": f"{namespace}/{slug}", "{{AUTHOR}}": author, "{{ORIGIN}}": origin}
    for f in dest.rglob("*"):
        if f.is_file() and f.suffix in TEXT_SUFFIXES and f.name != "judge.py":
            text = f.read_text()
            for k, v in values.items():
                text = text.replace(k, v)
            f.write_text(text)
    if kind == "judge":
        shutil.copy2(project.judge_source, dest / "tests" / "judge.py")
    for sh in dest.rglob("*.sh"):
        sh.chmod(0o755)
    return dest


def sync_judge(project: Project, check_only: bool = False) -> list[Path]:
    """Copy shared/judge/judge.py into every rubric-graded task (and the judge template).
    Returns the files that were (or, with check_only, would be) updated."""
    src = project.judge_source.read_bytes()
    targets = [t.path / "tests" / "judge.py" for t in discover(project) if t.verifier_kind == "judge"]
    targets.append(project.templates_dir / "judge" / "tests" / "judge.py")
    stale = [p for p in targets if not p.is_file() or p.read_bytes() != src]
    if not check_only:
        for p in stale:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(src)
    return stale
