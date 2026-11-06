"""OpenRouter model catalog: search models, check suite model IDs, price token usage.

The catalog comes from OpenRouter's public model list (no key needed) and is cached
in results/openrouter_models.json for a day. Prices in the catalog are USD per token.
"""

from __future__ import annotations

import difflib
import json
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from .config import EvalkitError, Project
from .routing import openrouter_slug
from .suites import Suite

CATALOG_URL = "https://openrouter.ai/api/v1/models"
MAX_AGE_SEC = 24 * 3600


@dataclass
class ModelInfo:
    id: str
    name: str
    context_length: int | None
    prompt_price: float | None       # USD per input token
    completion_price: float | None   # USD per output token

    @property
    def prompt_per_m(self) -> float | None:
        return None if self.prompt_price is None else self.prompt_price * 1e6

    @property
    def completion_per_m(self) -> float | None:
        return None if self.completion_price is None else self.completion_price * 1e6


def cache_path(project: Project) -> Path:
    return project.db_path.parent / "openrouter_models.json"


def _price(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _parse(raw: dict) -> dict[str, ModelInfo]:
    out = {}
    for m in raw.get("data", []):
        p = m.get("pricing") or {}
        out[m["id"]] = ModelInfo(
            id=m["id"],
            name=m.get("name", m["id"]),
            context_length=m.get("context_length"),
            prompt_price=_price(p.get("prompt")),
            completion_price=_price(p.get("completion")),
        )
    return out


def load_catalog(
    project: Project, refresh: bool = False, allow_stale: bool = True, fetch: bool = True
) -> dict[str, ModelInfo] | None:
    """Return the catalog, fetching it when missing/old (unless fetch=False). None if unavailable."""
    p = cache_path(project)
    cached = None
    if p.is_file():
        try:
            cached = json.loads(p.read_text())
        except ValueError:
            cached = None
    fresh = cached and time.time() - cached.get("fetched_at", 0) < MAX_AGE_SEC
    if cached and fresh and not refresh:
        return _parse(cached["catalog"])
    if not fetch:
        return _parse(cached["catalog"]) if cached else None
    try:
        resp = httpx.get(CATALOG_URL, timeout=30)
        resp.raise_for_status()
        raw = resp.json()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"fetched_at": time.time(), "catalog": raw}))
        return _parse(raw)
    except (httpx.HTTPError, ValueError):
        if cached and allow_stale:
            return _parse(cached["catalog"])
        return None


def search(catalog: dict[str, ModelInfo], query: str | None) -> list[ModelInfo]:
    terms = [t.lower() for t in (query or "").split()]
    hits = [m for m in catalog.values() if all(t in (m.id + " " + m.name).lower() for t in terms)]
    return sorted(hits, key=lambda m: m.id)


def check_suite_models(suite: Suite, catalog: dict[str, ModelInfo]) -> list[str]:
    """Problems with OpenRouter model slugs used by the suite (empty = all good)."""
    problems = []
    for a in suite.agents:
        if a.via != "openrouter" or not a.model:
            continue
        slug = openrouter_slug(a.model)
        if slug not in catalog:
            close = difflib.get_close_matches(slug, list(catalog), n=3, cutoff=0.6)
            hint = f" Did you mean: {', '.join(close)}?" if close else " Run `evalkit models <words>` to search."
            problems.append(f"{a.label}: OpenRouter has no model '{slug}'.{hint}")
    return problems


def estimate_cost(catalog: dict[str, ModelInfo] | None, model: str | None, input_tokens, output_tokens) -> float | None:
    """Token-based cost estimate (ignores cache discounts). None when it can't be priced."""
    if not catalog or not model or input_tokens is None or output_tokens is None:
        return None
    info = catalog.get(openrouter_slug(model) or "")
    if not info or info.prompt_price is None or info.completion_price is None:
        return None
    return round(input_tokens * info.prompt_price + output_tokens * info.completion_price, 6)


def require_catalog(project: Project, refresh: bool = False) -> dict[str, ModelInfo]:
    cat = load_catalog(project, refresh=refresh)
    if cat is None:
        raise EvalkitError(f"couldn't reach {CATALOG_URL} and there is no cached copy")
    return cat
