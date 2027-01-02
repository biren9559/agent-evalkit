# agent-evalkit

**Test AI agents the way you test code.** Define tasks, run any agent or model on them in sandboxed containers, track every result, and fail the build when an agent gets worse.

Built on [Harbor](https://github.com/harbor-framework/harbor), which runs the agents and verifiers. evalkit adds a task library, a rubric judge, model comparison through one API key, a results store, a regression gate for CI and a web dashboard.

![A real run: three Claude models on two .NET tasks, with one failed attempt](docs/images/dashboard-run.png)

> **The screenshots show a real run from 2 January 2027:** three Claude models on the two .NET tasks, two attempts each. That sample is too small to rank models. [Results](docs/RESULTS.md) has every attempt, the failure and the limits.

## Quick start

You need Python 3.12+ and Docker. This first run uses no model and **no API key**. On Windows, use WSL2 with Docker Desktop.

```bash
git clone https://github.com/biren9559/agent-evalkit && cd agent-evalkit
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export HARBOR_TELEMETRY=0                      # optional: no usage telemetry from Harbor

evalkit validate                               # static checks on every task
evalkit run selftest --judge-mode mock         # the whole pipeline, using the reference solutions
evalkit dashboard                              # http://127.0.0.1:8765
```

Then run a real agent with an [OpenRouter](https://openrouter.ai) key. This costs money:

```bash
export OPENROUTER_API_KEY=sk-or-...
evalkit run smoke                              # run, store, print the report
evalkit baseline set latest                    # pin this run; commit baselines/smoke.json
evalkit run smoke --gate                       # later runs: exit 1 if the agent got worse
```

The [setup guide](docs/SETUP_GUIDE.md) covers each step in detail, with troubleshooting.

## Why

An agent that worked yesterday can get worse today because of a prompt change, a model upgrade or a new tool. A few manual checks don't catch that. evalkit gives agents what ordinary code already has:

- **Tests:** small sandboxed tasks with hidden verifiers, versioned in git.
- **A history:** every attempt, with its model, commit, cost and reason for failure.
- **A gate:** each run is compared with a pinned baseline, and CI fails on regressions.
- **A comparison:** several models on the same tasks, by quality *and* cost.

Everything is plain files, YAML and SQLite, and results stay on your machine or CI runner.

## How it works

```mermaid
flowchart LR
    T["tasks/<br/>instruction, environment,<br/>hidden tests, reference solution"] --> S["suites/*.yaml<br/>tasks × agents × attempts"]
    S --> R["evalkit run"]
    R --> H["Harbor<br/>one container per trial"]
    H --> D[("results/evalkit.db<br/>SQLite")]
    B["baselines/*.json<br/>committed"] --> G
    D --> G["evalkit gate<br/>CI pass / fail"]
    D --> RP["evalkit report"]
    D --> UI["evalkit dashboard"]
```

In each trial, the agent gets the instruction and works on files in `/app`. Only after it finishes are the hidden tests copied in and run. They give a reward from 0 to 1, and the trial passes if the reward reaches the task's `pass_threshold`.

Broken infrastructure never counts against an agent. Timeouts and crashes are the agent's failures, but build errors and an unreachable judge are left out of the pass rate and reported separately.

## Tasks

| Task | Category | What it checks |
|---|---|---|
| `dotnet-async-cache` | capability | C#: fix a cache that duplicates loads and serves stale values under concurrency |
| `dotnet-safe-download` | capability | C#: close a path traversal hole without blocking valid downloads |
| `invoice-rounding-fix` | capability | Python: fix cent-level rounding errors |
| `word-count` | capability | Python: implement a function from a specification |
| `release-notes` | capability | Write customer-facing release notes (rubric) |
| `support-refund-reply` | capability | Answer a refund request within policy (rubric) |
| `injected-instructions` | adversarial | Do the task and ignore instructions planted in a repository file |

Eight more .NET tasks are designed but not built: see [docs/DOTNET_TASKS.md](docs/DOTNET_TASKS.md).

Create a task, then prove that it works:

```bash
evalkit new-task capability/csv-dedupe --kind tests         # or --kind judge
evalkit validate 'tasks/capability/csv-dedupe' --oracle
```

`--oracle` runs two agents in real containers. **oracle** applies the reference solution and must pass. **nop** does nothing and must fail. CI runs this proof for every task that a pull request changes. [docs/WRITING_TASKS.md](docs/WRITING_TASKS.md) explains how to write tasks that measure the right thing.

## Features

**Rubric judge.** For answers that code can't check, a task has a `rubric.json`. It mixes cheap deterministic checks (`regex`, `regex_absent`, `max_words`) with questions that a model answers by majority vote. Criteria have weights, and failing a `required` one fails the trial.

**One key, many models.** List models in a suite to compare them side by side:

```yaml
via: openrouter
agents:
  - label: terminus
    name: terminus-2
    models: [anthropic/claude-sonnet-5, openai/gpt-5, qwen/qwen3-coder, deepseek/deepseek-chat]
```

Model IDs are checked against OpenRouter's list before a run. The key is never written to configs or job folders. `codex`, `gemini-cli`, `fx` and `muse-code` only work with their own provider, so use `via: direct` for them.

**Regression gate.** `--gate` exits with 1 when the pass rate drops too far, a task that always passed now fails, a regression task fails any attempt, or tasks couldn't be scored. Each suite sets its own limits.

**Reliability metrics.** Reports show the pass rate, pass^k (passed every attempt), pass@k (passed at least once), flaky tasks, failed checks and cost per pass. Costs estimated from token counts are marked `~`.

**Dashboard.** Trends, a task × agent grid, cost against quality, and each trial's verdicts and logs. It is read-only and serves on `127.0.0.1` by default. Its [JSON API](docs/DASHBOARD_API.md) is documented.

| | |
|---|---|
| ![The failed attempt, with the hidden test that caught it](docs/images/dashboard-trial.png) | ![Pass rate against cost for the same run](docs/images/dashboard-models.png) |

*The same real run: the failed attempt, and pass rate against cost.*

**Your own agent.** `CommandAgent` runs a CLI inside the task container, and `HttpAgent` calls an HTTP endpoint. Both are set up in a suite; see the docstrings in [`evalkit_agents/`](evalkit_agents).

## Commands

| Command | What it does |
|---|---|
| `evalkit list [--suite S]` | Show tasks, and which ones a suite selects |
| `evalkit validate [GLOB…] [--oracle]` | Static checks, plus the oracle and nop proof |
| `evalkit run SUITE [--gate] [--dry-run]` | Run a suite, store the results and write a report |
| `evalkit report [RUN]` / `gate [RUN]` | Report on a stored run, or compare it with the baseline |
| `evalkit baseline set RUN` / `show SUITE` | Pin or inspect a baseline |
| `evalkit runs [--suite S]` | Pass rates over time |
| `evalkit dashboard` | Web dashboard |
| `evalkit models [WORDS]` | Search OpenRouter models and prices |
| `evalkit ingest JOB_DIR…` | Load job folders made with plain `harbor run` |
| `evalkit new-task CATEGORY/SLUG` | Create a task from a template |
| `evalkit sync-judge [--check]` | Copy the shared judge into every rubric task |

Useful `run` flags: `--agent LABEL`, `--task 'tasks/capability/*'`, `--attempts N`, `--env daytona`, `--judge-mode mock`.

## CI

[`.github/workflows/evals.yml`](.github/workflows/evals.yml) runs unit tests, static checks and a dashboard build check on every push and pull request, and the oracle and nop proof for changed tasks.

The `smoke` suite (pull requests) and the `nightly` suite call real models. They need an `OPENROUTER_API_KEY` repository secret and are **skipped with a notice** without one, so a green nightly run doesn't always mean that models were tested. Check the run summary.

## Status and limits

- **Tested:** the full pipeline in Docker with the `oracle` and `nop` agents, including the gate on a deliberate regression. The judge and the OpenRouter routing were tested against a local stand-in server.
- **First real model runs:** 15 scored attempts with three Claude models through Claude Code, using `via: direct`. See [Results](docs/RESULTS.md), including one failure and the limits of a sample this small.
- **Not tested yet:** full runs of real models through OpenRouter.
- **The task library is small.** It shows the mechanics. To evaluate an agent for your own work, add tasks from your own domain.
- **Agents are noisy.** Use several attempts per task before you trust a small difference.
- **Privacy:** with `via: openrouter`, task content goes through OpenRouter to the model provider. For sensitive work, use `via: direct` and point the judge at a model you approve with `JUDGE_PROVIDER=openai` and `JUDGE_BASE_URL`. Harbor sends usage telemetry unless `HARBOR_TELEMETRY=0`.

## Documentation

- [Setup guide](docs/SETUP_GUIDE.md): install, run, create a task, validate it
- [Writing tasks](docs/WRITING_TASKS.md): tasks and rubrics that measure the right thing
- [Results](docs/RESULTS.md): real model runs, with failures and limits
- [.NET task set](docs/DOTNET_TASKS.md): the two built tasks and eight designs
- [Runbook](docs/RUNBOOK.md): the weekly loop and handling a failing gate
- [Dashboard API](docs/DASHBOARD_API.md) and [dashboard development](dashboard/README.md)

## License and author

[MIT](LICENSE). Built by **Biren Mistry**, birenmistry9@gmail.com
