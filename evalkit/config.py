"""Project settings, read from the nearest evalkit.yaml."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

CONFIG_NAME = "evalkit.yaml"


class EvalkitError(Exception):
    """User-facing error: printed without a traceback."""


@dataclass
class Project:
    root: Path
    tasks_dir: Path
    suites_dir: Path
    jobs_dir: Path
    db_path: Path
    baselines_dir: Path
    judge_source: Path
    templates_dir: Path
    categories: list[str] = field(default_factory=lambda: ["capability", "regression", "adversarial"])

    def rel(self, p: Path | str) -> str:
        p = Path(p).resolve()
        try:
            return p.relative_to(self.root).as_posix()
        except ValueError:
            return p.as_posix()


def find_root(start: Path | None = None) -> Path:
    here = (start or Path.cwd()).resolve()
    for d in [here, *here.parents]:
        if (d / CONFIG_NAME).is_file():
            return d
    raise EvalkitError(f"no {CONFIG_NAME} found in {here} or any parent directory")


def load_project(start: Path | None = None) -> Project:
    root = find_root(start)
    raw = yaml.safe_load((root / CONFIG_NAME).read_text()) or {}

    def p(key: str, default: str) -> Path:
        return (root / raw.get(key, default)).resolve()

    return Project(
        root=root,
        tasks_dir=p("tasks_dir", "tasks"),
        suites_dir=p("suites_dir", "suites"),
        jobs_dir=p("jobs_dir", "jobs"),
        db_path=p("db_path", "results/evalkit.db"),
        baselines_dir=p("baselines_dir", "baselines"),
        judge_source=p("judge_source", "shared/judge/judge.py"),
        templates_dir=p("templates_dir", "templates"),
        categories=list(raw.get("categories", ["capability", "regression", "adversarial"])),
    )
