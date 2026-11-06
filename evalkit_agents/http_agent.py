"""Evaluate an agent that runs behind an HTTP API (chatbots, workflow agents, support bots).

For each trial, the adapter:
  1. reads the input files the task gives the agent (e.g. /app/ticket.md) from the container,
  2. POSTs {"instruction": ..., "files": {path: content}, "trial": <id>} to your endpoint,
  3. writes the "output" field of the JSON response to `output_path` in the container,
     where the task's verifier (usually the rubric judge) grades it.

Your endpoint must return JSON: {"output": "<text>", "usage": {"input_tokens": n, "output_tokens": n, "cost_usd": x}}
(usage is optional).

Suite example:
    - label: support-bot-staging
      import_path: evalkit_agents.http_agent:HttpAgent
      kwargs:
        url: https://staging.example.com/agent/run
        output_path: /app/reply.md
        input_files: ["/app/ticket.md", "/app/order.json", "/app/policy.md"]
        auth_header_env: SUPPORT_BOT_TOKEN      # sent as "Authorization: Bearer <value>"
"""

from __future__ import annotations

import json
import os

import httpx

from harbor.agents.base import BaseAgent
from harbor.agents.installed.base import NonZeroAgentExitCodeError
from harbor.agents.options import AgentOptions
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext


class HttpAgentOptions(AgentOptions):
    url: str
    output_path: str
    input_files: list[str] = []
    auth_header_env: str | None = None
    timeout_sec: float = 300.0


class HttpAgent(BaseAgent):
    options_model = HttpAgentOptions

    @staticmethod
    def name() -> str:
        return "evalkit-http-agent"

    def version(self) -> str:
        return "1.0.0"

    async def setup(self, environment: BaseEnvironment) -> None:
        return None

    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        opts: HttpAgentOptions = self.options  # type: ignore[assignment]
        files: dict[str, str] = {}
        for path in opts.input_files:
            local = self.logs_dir / ("input_" + path.strip("/").replace("/", "_"))
            await environment.download_file(path, local)
            files[path] = local.read_text(errors="replace")

        headers = {}
        if opts.auth_header_env:
            token = self.extra_env.get(opts.auth_header_env) or os.environ.get(opts.auth_header_env)
            if not token:
                raise RuntimeError(f"{opts.auth_header_env} is not set")
            headers["authorization"] = f"Bearer {token}"

        payload = {"instruction": instruction, "files": files, "trial": self.session_id, "model": self.model_name}
        (self.logs_dir / "request.json").write_text(json.dumps(payload, indent=2))
        async with httpx.AsyncClient(timeout=opts.timeout_sec) as client:
            resp = await client.post(opts.url, json=payload, headers=headers)
        (self.logs_dir / "response.txt").write_text(f"HTTP {resp.status_code}\n{resp.text}")
        if resp.status_code >= 500:
            raise RuntimeError(f"agent endpoint error HTTP {resp.status_code}")  # infra error
        if resp.status_code >= 400:
            raise NonZeroAgentExitCodeError(f"agent endpoint rejected the task: HTTP {resp.status_code}")
        data = resp.json()

        out = self.logs_dir / "output.txt"
        out.write_text(str(data.get("output", "")))
        await environment.upload_file(out, opts.output_path)

        usage = data.get("usage") or {}
        context.n_input_tokens = usage.get("input_tokens")
        context.n_output_tokens = usage.get("output_tokens")
        context.cost_usd = usage.get("cost_usd")
