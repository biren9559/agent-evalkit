"""Suite definitions (suites/*.yaml): which tasks, which agents, how many attempts, gate rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .config import EvalkitError, Project
from .routing import route


@dataclass
class AgentSpec:
    label: str
    name: str | None = None          # Harbor built-in agent, e.g. claude-code, terminus-2, openhands
    import_path: str | None = None   # custom agent, e.g. evalkit_agents.command_agent:CommandAgent
    model: str | None = None         # as written in the suite, e.g. anthropic/claude-sonnet-5
    via: str = "direct"              # direct | openrouter
    kwargs: dict = field(default_factory=dict)
    env: dict = field(default_factory=dict)   # extra env for the agent process

    def routed(self) -> tuple[str | None, dict]:
        """Model name and env Harbor needs, after applying `via`."""
        return route(self.name, self.import_path, self.model, self.via)

    @property
    def harbor_model(self) -> str | None:
        return self.routed()[0]

    def harbor_config(self) -> dict:
        model, route_env = self.routed()
        cfg: dict = {}
        if self.import_path:
            cfg["import_path"] = self.import_path
        else:
            cfg["name"] = self.name
        if model:
            cfg["model_name"] = model
        if self.kwargs:
            cfg["kwargs"] = dict(self.kwargs)
        env = {**route_env, **self.env}   # explicit env in the suite wins
        if env:
            cfg["env"] = env
        return cfg


@dataclass
class Gate:
    max_pass_rate_drop: float | None = 0.10
    min_pass_rate: float | None = None
    fail_on_newly_failing: bool = True
    fail_on_regression_tasks: bool = True
    fail_on_unscored: bool = True


@dataclass
class Suite:
    name: str
    description: str = ""
    categories: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    agents: list[AgentSpec] = field(default_factory=list)
    attempts: int = 1
    concurrency: int = 4
    environment: str = "docker"
    timeout_multiplier: float = 1.0
    gate: Gate = field(default_factory=Gate)
    path: Path | None = None


def _short(model: str) -> str:
    return model.rstrip("/").split("/")[-1]


def _agents(raw: dict, default_via: str) -> list[AgentSpec]:
    """One suite entry -> one AgentSpec, or one per model when `models:` is a list."""
    if not raw.get("name") and not raw.get("import_path"):
        raise EvalkitError(f"agent needs `name` or `import_path`: {raw}")
    if raw.get("model") and raw.get("models"):
        raise EvalkitError(f"agent entry has both `model` and `models`: {raw}")
    who = raw.get("name") or raw["import_path"].split(":")[-1]
    models = raw.get("models") or [raw.get("model")]
    out = []
    for m in models:
        if raw.get("models"):
            label = f"{raw.get('label') or who}-{_short(m)}"
        else:
            label = raw.get("label") or f"{who}:{m or 'default'}"
        out.append(
            AgentSpec(
                label=label,
                name=raw.get("name"),
                import_path=raw.get("import_path"),
                model=m,
                via=str(raw.get("via") or default_via),
                kwargs=raw.get("kwargs") or {},
                env=raw.get("env") or {},
            )
        )
    return out


def parse_suite(raw: dict, path: Path | None = None) -> Suite:
    sel = raw.get("select") or {}
    gate_raw = raw.get("gate") or {}
    default_via = str(raw.get("via") or "direct")
    agents = [spec for a in raw.get("agents") or [] for spec in _agents(a, default_via)]
    for a in agents:
        a.routed()  # fail early on unsupported agent/model/via combinations
    labels = [a.label for a in agents]
    if len(labels) != len(set(labels)):
        raise EvalkitError(f"duplicate agent labels in suite {raw.get('name')}: {labels}")
    return Suite(
        name=raw.get("name") or (path.stem if path else "adhoc"),
        description=raw.get("description", ""),
        categories=list(sel.get("categories") or []),
        tags=list(sel.get("tags") or []),
        include=list(sel.get("include") or []),
        exclude=list(sel.get("exclude") or []),
        agents=agents,
        attempts=int(raw.get("attempts", 1)),
        concurrency=int(raw.get("concurrency", 4)),
        environment=str(raw.get("environment", "docker")),
        timeout_multiplier=float(raw.get("timeout_multiplier", 1.0)),
        gate=Gate(
            max_pass_rate_drop=gate_raw.get("max_pass_rate_drop", 0.10),
            min_pass_rate=gate_raw.get("min_pass_rate"),
            fail_on_newly_failing=bool(gate_raw.get("fail_on_newly_failing", True)),
            fail_on_regression_tasks=bool(gate_raw.get("fail_on_regression_tasks", True)),
            fail_on_unscored=bool(gate_raw.get("fail_on_unscored", True)),
        ),
        path=path,
    )


def load_suite(project: Project, name_or_path: str) -> Suite:
    p = Path(name_or_path)
    if not p.suffix:
        p = project.suites_dir / f"{name_or_path}.yaml"
    if not p.is_file():
        known = ", ".join(sorted(x.stem for x in project.suites_dir.glob("*.yaml")))
        raise EvalkitError(f"suite not found: {name_or_path} (known: {known})")
    return parse_suite(yaml.safe_load(p.read_text()) or {}, p)
