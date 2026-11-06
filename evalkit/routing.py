"""Model routing: run any agent/model combination through one OpenRouter key.

In a suite, `via: openrouter` (on the suite or on one agent) turns OpenRouter
model slugs such as `anthropic/claude-sonnet-5` or `openai/gpt-5` into the
settings each Harbor agent needs:

  claude-code       ANTHROPIC_BASE_URL=https://openrouter.ai/api, the key as
                    ANTHROPIC_AUTH_TOKEN, ANTHROPIC_API_KEY empty (OpenRouter's
                    documented Claude Code setup); the model slug is kept as is.
  litellm-style     model becomes `openrouter/<slug>`; Harbor passes
  agents            OPENROUTER_API_KEY to the agent. terminus-2, openhands,
                    mini-swe-agent, aider, goose, opencode, swe-agent, ...
  custom agents     (import_path) get OPENROUTER_API_KEY and OPENROUTER_BASE_URL
                    in their env; the slug is passed as the model.

The key is always written as the template `${OPENROUTER_API_KEY}`, which Harbor
resolves at runtime, so it never lands in generated configs or job folders.
"""

from __future__ import annotations

from .config import EvalkitError

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_ANTHROPIC_BASE_URL = "https://openrouter.ai/api"
KEY_TEMPLATE = "${OPENROUTER_API_KEY}"

NO_MODEL_AGENTS = {"oracle", "nop"}
# Built-in agents pinned to one provider's own API: OpenRouter can't serve them.
FIXED_PROVIDER_AGENTS = {
    "codex": "OpenAI",
    "gemini-cli": "Google",
    "fx": "Vercel AI Gateway",
    "muse-code": "Meta",
}
SUPPORTED_VIA = {"direct", "openrouter"}


def openrouter_slug(model: str | None) -> str | None:
    """Normalise a model to its OpenRouter slug (vendor/model)."""
    if not model:
        return None
    return model[len("openrouter/"):] if model.startswith("openrouter/") else model


def route(name: str | None, import_path: str | None, model: str | None, via: str) -> tuple[str | None, dict]:
    """Return (harbor model_name, extra agent env) for one agent."""
    if via not in SUPPORTED_VIA:
        raise EvalkitError(f"unknown `via: {via}` (use one of: {', '.join(sorted(SUPPORTED_VIA))})")
    if via == "direct" or name in NO_MODEL_AGENTS:
        return model, {}

    slug = openrouter_slug(model)
    if import_path:
        return slug, {"OPENROUTER_API_KEY": KEY_TEMPLATE, "OPENROUTER_BASE_URL": OPENROUTER_BASE_URL}
    if not slug or "/" not in slug:
        raise EvalkitError(
            f"agent {name}: `via: openrouter` needs an OpenRouter model slug like "
            f"'anthropic/claude-sonnet-5' (got {model!r}). Run `evalkit models` to search."
        )
    if name in FIXED_PROVIDER_AGENTS:
        raise EvalkitError(
            f"agent {name} only talks to {FIXED_PROVIDER_AGENTS[name]}'s own API, so it can't run via OpenRouter. "
            f"Use `via: direct` with that provider's key, or compare models with terminus-2."
        )
    if name == "claude-code":
        return slug, {
            "ANTHROPIC_BASE_URL": OPENROUTER_ANTHROPIC_BASE_URL,
            "ANTHROPIC_AUTH_TOKEN": KEY_TEMPLATE,
            "ANTHROPIC_API_KEY": "",
        }
    return f"openrouter/{slug}", {}
