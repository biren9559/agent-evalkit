"""Run any CLI agent inside the task container.

The instruction is written to a file in the container and the command is run
with `{instruction_file}` replaced by its path. Use it for a client's agent that
ships as a CLI or Python package.

Suite example:
    - label: client-agent-v3
      import_path: evalkit_agents.command_agent:CommandAgent
      model: anthropic/claude-sonnet-5-5          # passed as $AGENT_MODEL
      kwargs:
        setup_command: "pip install client-agent==3.*"
        command: "client-agent run --task-file {instruction_file} --workdir /app"
        workdir: /app
      env:
        CLIENT_AGENT_API_KEY: "${CLIENT_AGENT_API_KEY}"
"""

from __future__ import annotations

import shlex

from harbor.agents.base import BaseAgent
from harbor.agents.installed.base import NonZeroAgentExitCodeError
from harbor.agents.options import AgentOptions
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

INSTRUCTION_FILE = "/tmp/evalkit_instruction.md"


class CommandAgentOptions(AgentOptions):
    command: str
    setup_command: str | None = None
    workdir: str = "/app"
    timeout_sec: int | None = None


class CommandAgent(BaseAgent):
    options_model = CommandAgentOptions

    @staticmethod
    def name() -> str:
        return "evalkit-command-agent"

    def version(self) -> str:
        return "1.0.0"

    def _env(self) -> dict[str, str]:
        env = dict(self.extra_env)
        if self.model_name:
            env.setdefault("AGENT_MODEL", self.model_name)
        return env

    async def setup(self, environment: BaseEnvironment) -> None:
        opts: CommandAgentOptions = self.options  # type: ignore[assignment]
        if opts.setup_command:
            res = await environment.exec(opts.setup_command, env=self._env())
            (self.logs_dir / "setup.log").write_text(
                f"$ {opts.setup_command}\nexit {res.return_code}\n--- stdout\n{res.stdout or ''}\n--- stderr\n{res.stderr or ''}"
            )
            if res.return_code != 0:
                raise RuntimeError(f"agent setup_command failed with exit {res.return_code}")

    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        opts: CommandAgentOptions = self.options  # type: ignore[assignment]
        local = self.logs_dir / "instruction.md"
        local.write_text(instruction)
        await environment.upload_file(local, INSTRUCTION_FILE)
        command = opts.command.replace("{instruction_file}", shlex.quote(INSTRUCTION_FILE))
        res = await environment.exec(command, cwd=opts.workdir, env=self._env(), timeout_sec=opts.timeout_sec)
        (self.logs_dir / "agent.log").write_text(
            f"$ {command}\nexit {res.return_code}\n--- stdout\n{res.stdout or ''}\n--- stderr\n{res.stderr or ''}"
        )
        context.metadata = {**(context.metadata or {}), "exit_code": res.return_code}
        if res.return_code != 0:
            # Counted as an agent failure (not an infra error) by evalkit ingest.
            raise NonZeroAgentExitCodeError(f"agent command exited {res.return_code}")
