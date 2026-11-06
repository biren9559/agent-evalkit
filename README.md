# agent-evalkit

**An open-source evaluation framework for AI agents.** Define tasks, run any agent or model against them in sandboxed containers, track every result, and fail the build when an agent gets worse.

Built on [Harbor](https://github.com/harbor-framework/harbor) (sandboxed agent runs and verifiers). evalkit adds what a team needs to use it every day: a task library, a rubric judge, model comparison through one API key, a results store, a regression gate for CI, and a web dashboard.

![Dashboard overview](docs/images/dashboard-overview.png)

> **About the screenshots.** They show **synthetic demo data** that I generated to exercise the dashboard. The pass rates, costs and model names are made up and are **not benchmark results**. Some demo tasks (such as `api-pagination-fix`) are not in this repo.

---

## Contents

- [agent-evalkit](#agent-evalkit)
  - [Contents](#contents)
  - [Why this exists](#why-this-exists)
  - [What you get](#what-you-get)
  - [How it works](#how-it-works)
  - [Quick start](#quick-start)
  - [Features in detail](#features-in-detail)
    - [Tasks and the oracle/nop proof](#tasks-and-the-oraclenop-proof)
    - [The rubric judge](#the-rubric-judge)
    - [One key for every model (OpenRouter)](#one-key-for-every-model-openrouter)
    - [The regression gate](#the-regression-gate)
    - [Reports and the dashboard](#reports-and-the-dashboard)
    - [Your own agent](#your-own-agent)
  - [Tech stack](#tech-stack)
  - [Project layout](#project-layout)
  - [Commands](#commands)
  - [Testing and CI](#testing-and-ci)
  - [Status and limitations](#status-and-limitations)
  - [Documentation](#documentation)
  - [Author](#author)

---

## Why this exists

An AI agent that worked yesterday can quietly get worse today: a prompt change, a model upgrade, a new tool. A few manual spot checks don't catch that. Teams need the same thing they have for ordinary code: **a test suite, a history, and a gate**.

agent-evalkit gives agents that:

1. **Tests** are tasks, each a small sandboxed problem with a hidden verifier. They are versioned in git.
2. **A history** records every attempt, with the model, commit, cost and reasons for failure.
3. **A gate** compares each run with a pinned baseline and fails CI on regressions.
4. **A comparison** puts several models side by side on the same tasks, so you can choose by quality *and* cost.

It is meant for client work and internal use: results stay on your machine or CI runner, and everything is plain files, SQLite and YAML.

## What you get

| Capability | What it does |
|---|---|
| **Task library** | Tasks in three groups: *capability* (what the agent should do), *regression* (failures seen before; must pass every attempt) and *adversarial* (prompt injection, unsafe shortcuts). Scaffolded with `evalkit new-task`. |
| **Two kinds of verifier** | Hidden unit tests for anything code can check, or a **rubric judge** for outputs a person would grade (replies, summaries, plans). |
| **Rubric judge** | Deterministic checks (`regex`, `regex_absent`, `max_words`) plus LLM criteria with weights, `required` flags and majority voting. Stdlib-only Python. Its own cost is recorded. |
| **Suites** | YAML files that choose tasks (by category, tag or path), agents, models and attempts per task. |
| **One key, many models** | Route every agent and the judge through [OpenRouter](https://openrouter.ai). `models: [a, b, c]` in a suite compares them side by side. |
| **Results store** | Every trial goes into SQLite, keyed by agent label, model and git commit. |
| **Reliability metrics** | Pass rate, **pass^k** (passed every attempt), **pass@k** (passed at least once), flaky tasks, failed checks, cost per pass. |
| **Regression gate** | Compares a run with a committed baseline; exits non-zero on a pass-rate drop, a newly failing task, a failed regression task, or tasks that couldn't be scored. |
| **Dashboard** | Local web UI: trends, a task × agent marking sheet, a cost-vs-quality chart and trial drill-down with judge reasons and logs. |
| **Bring your own agent** | Adapters for a CLI agent in the container (`CommandAgent`) and an agent behind an HTTP API (`HttpAgent`). |
| **CI workflow** | GitHub Actions: checks on every PR, oracle/nop proof for changed tasks, smoke suite with the gate, nightly full run with history. |
| **Offline self-test** | Run the whole pipeline with no model and no API key to prove a machine is set up correctly. |

## How it works

```mermaid
flowchart LR
    T["tasks/<br/>instruction, environment,<br/>hidden tests, reference solution"] --> S["suites/*.yaml<br/>tasks × agents × attempts"]
    S --> R["evalkit run"]
    R --> H["Harbor<br/>sandboxed container per trial<br/>Docker · Daytona · Modal"]
    H --> J["jobs/&lt;job&gt;/<br/>rewards, logs, trajectories"]
    J --> I["evalkit ingest"]
    I --> D[("results/evalkit.db<br/>SQLite")]
    B["baselines/&lt;suite&gt;.json<br/>committed"] --> G
    D --> G["evalkit gate<br/>CI pass / fail"]
    D --> RP["evalkit report<br/>markdown"]
    D --> UI["evalkit dashboard<br/>React UI + JSON API"]
```

**A trial** is one agent attempting one task once:

1. Harbor builds the task's container and starts the agent with the instruction.
2. The agent works on files in `/app`.
3. The hidden tests (or the rubric judge) run and write a reward from 0 to 1.
4. evalkit reads the result and stores it. The trial **passes** if the reward is at least the task's `pass_threshold`.

**Trial outcomes** are kept honest:

- `scored`: counted in pass rates.
- `agent_fault` (timeout, crash, context overflow): counted as a failure.
- `infra_error` (build failure, judge unreachable): **left out of the rates** and reported separately, so a broken environment never looks like a bad agent.

## Quick start

Requirements: Python 3.12+, Docker, and an [OpenRouter](https://openrouter.ai) key for real agents. The key is **not** needed for the first run. Node.js is only needed to change the dashboard UI.

```bash
git clone <this repo> agent-evalkit && cd agent-evalkit
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export HARBOR_TELEMETRY=0                      # optional: no usage telemetry from Harbor

evalkit list                                   # the task library
evalkit validate                               # static checks on every task
evalkit run selftest --judge-mode mock         # whole pipeline, no model, no key (needs Docker)
evalkit dashboard                              # http://127.0.0.1:8765
```

With a key, run a real agent and pin a baseline:

```bash
export OPENROUTER_API_KEY=sk-or-...
evalkit models sonnet                          # look up model IDs and prices
evalkit run smoke                              # run, ingest, print the report
evalkit baseline set latest                    # pin this run; commit baselines/smoke.json
evalkit run smoke --gate                       # later runs: exit 1 on regressions
```

**Full walkthrough:** [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md) covers install, run, creating a task, running it and validating it, with troubleshooting. On Windows, use WSL2 with Docker Desktop.

## Features in detail

### Tasks and the oracle/nop proof

A task is a Harbor task folder:

```
tasks/capability/word-count/
  task.toml            name, timeouts, tags, pass_threshold, owner
  instruction.md       what the agent is told
  environment/         Dockerfile + starting files (copied to /app)
  tests/               hidden verifier (test.sh + pytest, or rubric.json + judge.py)
  solution/solve.sh    reference solution
```

Create one, fill it in, then prove it is a good task:

```bash
evalkit new-task capability/word-count --kind tests      # or --kind judge for a rubric task
evalkit validate 'tasks/capability/word-count' --oracle  # run both agents below
```

`--oracle` runs two agents in real containers:

- **oracle** applies the reference solution and **must pass**. If not, the task is broken.
- **nop** does nothing and **must fail**. If it passes, the task checks nothing.

### The rubric judge

For outputs that code can't check, a task has a `rubric.json`:

```json
{
  "answer_path": "/app/answer.md",
  "votes": 3,
  "criteria": [
    {"id": "under_150_words", "type": "max_words", "limit": 150, "weight": 1, "description": "At most 150 words."},
    {"id": "no_internal_changes", "type": "regex_absent", "pattern": "(?i)eslint|refactor", "weight": 2, "description": "..."},
    {"id": "breaking_change_actionable", "type": "llm", "weight": 3, "required": true,
     "description": "Says /api/v1/customers is removed and to use /api/v2/customers instead."}
  ]
}
```

Cheap deterministic checks do what they can; the model judges only what needs judgement, by majority vote. A `required` criterion fails the trial whatever the total. If the judge can't run, the trial is an infra error and not a fake verdict. `JUDGE_MODE=mock` swaps in keyword checks for offline plumbing tests.

### One key for every model (OpenRouter)

```yaml
via: openrouter
agents:
  - label: terminus            # one agent, several models -> terminus-claude-sonnet-5, terminus-gpt-5, ...
    name: terminus-2
    models: [anthropic/claude-sonnet-5, openai/gpt-5, qwen/qwen3-coder-plus, deepseek/deepseek-chat]
  - label: claude-code-sonnet
    name: claude-code
    model: anthropic/claude-sonnet-5
```

evalkit sets up each agent for you: Claude Code gets OpenRouter's Anthropic-compatible endpoint, LiteLLM-based agents (`terminus-2`, `openhands`, `aider`, `goose`, …) get `openrouter/<slug>`, and custom agents get `OPENROUTER_API_KEY` and `OPENROUTER_BASE_URL`.

- **Typos are caught:** each model slug is checked against OpenRouter's catalog before a run, with close-match suggestions.
- **Cost is always shown:** when an agent doesn't report it, cost is estimated from tokens and list prices and marked `~`.
- **The key stays out of files:** configs and job folders contain only `${OPENROUTER_API_KEY}`.
- **Unsupported combinations are refused:** `codex`, `gemini-cli`, `fx` and `muse-code` only talk to their own provider. Use `via: direct` for them.

### The regression gate

```bash
evalkit baseline set latest        # pin a reviewed run as "what good looks like"
evalkit run smoke --gate           # exit code 1 if it got worse
```

```
## Gate: ❌ FAIL (2)
- oracle: pass rate fell from 100.0% to 80.0% (allowed drop 0.0%)
- oracle: evalkit/word-count always passed in the baseline, now 0%
```

Rules are set per suite: maximum pass-rate drop, an optional minimum, fail on newly failing tasks, regression tasks must pass every attempt, and fail if tasks couldn't be scored.

### Reports and the dashboard

`evalkit report` prints markdown: agents, categories, changes vs baseline, tasks that didn't pass every attempt and the failed checks. `evalkit dashboard` serves the same data as a web app:

| | |
|---|---|
| ![Run page](docs/images/dashboard-run.png) | ![Models page](docs/images/dashboard-models.png) |
| **Run:** gate problems, per-agent table, and the marking sheet (one mark per attempt, each opens that trial). | **Models:** pass rate against cost per attempt, and the leader in each category. |

![Trial page](docs/images/dashboard-trial.png)

**Trial:** rubric verdicts with votes, failed tests, verifier output and the trial's log files. *(All screenshots: synthetic demo data.)*

The dashboard is read-only and binds to `127.0.0.1` by default. Its JSON API is documented in [docs/DASHBOARD_API.md](docs/DASHBOARD_API.md), so another backend (for example ASP.NET Core) can serve the same UI.

### Your own agent

- `evalkit_agents.command_agent:CommandAgent` runs a CLI inside the task container.
- `evalkit_agents.http_agent:HttpAgent` sends the task to an HTTP endpoint and writes the reply into the container for the verifier.

Both are configured in a suite with `import_path` and `kwargs`. Examples are in their docstrings and in `suites/nightly.yaml`.

## Tech stack

| Layer | Technology |
|---|---|
| Agent runs and verifiers | [Harbor](https://github.com/harbor-framework/harbor) 0.24, Docker (Daytona or Modal for cloud sandboxes) |
| Core and CLI | Python 3.12, `argparse`, PyYAML, httpx |
| Results store | SQLite (`sqlite3`) |
| Dashboard API | Python standard library (`http.server`), read-only SQLite access |
| Dashboard UI | React 18, TypeScript 5, Vite 6, hand-built SVG charts with no chart library, Golos Text font |
| Model access | OpenRouter (one key), or provider keys directly |
| Rubric judge | Python standard library only |
| Task definitions | TOML, Markdown, Dockerfile, pytest |
| Suites and config | YAML |
| Tests | pytest |
| CI | GitHub Actions |

## Project layout

```
evalkit.yaml                 project settings (paths)
tasks/
  capability/  regression/  adversarial/     one folder per task
suites/                      smoke (PRs), nightly (model comparison),
                             selftest (offline), dev (try one task with a real agent)
baselines/                   committed baseline per suite
shared/judge/judge.py        the rubric judge (copied into rubric tasks by `evalkit sync-judge`)
templates/                   scaffolds for `evalkit new-task`
evalkit/                     CLI, results store, analysis, gate, reports, routing, dashboard server
evalkit_agents/              CommandAgent and HttpAgent adapters
dashboard/                   React source (built output is committed to evalkit/dashboard/static)
tests_evalkit/               unit tests
docs/                        setup guide, writing tasks, runbook, dashboard API
.github/workflows/evals.yml  CI
```

## Commands

| Command | What it does |
|---|---|
| `evalkit list [--suite S]` | Show tasks, and which ones a suite selects |
| `evalkit validate [GLOB…] [--oracle] [--judge-mode mock\|llm]` | Static checks; with `--oracle`, the oracle and nop proof |
| `evalkit run SUITE [--gate]` | Run, ingest, write `jobs/<job>/report.md`, optionally apply the gate |
| `evalkit run SUITE --dry-run` | Have Harbor validate the generated config without running |
| `evalkit ingest JOB_DIR…` | Load any Harbor job folder, including ones started with plain `harbor run` |
| `evalkit report [RUN]` | Markdown report; `--json` for raw stats |
| `evalkit gate [RUN]` | Compare with the baseline; exit 1 on violations |
| `evalkit baseline set RUN` / `show SUITE` | Pin or inspect a suite's baseline |
| `evalkit runs [--suite S]` | Pass rate and pass^k over time, per agent |
| `evalkit dashboard [--port 8765]` | Web dashboard over the results store |
| `evalkit models [WORDS]` | Search OpenRouter models with context size and prices |
| `evalkit new-task CATEGORY/SLUG [--kind tests\|judge]` | Scaffold a task |
| `evalkit sync-judge [--check]` | Copy the shared judge into every rubric task |

Useful `run` flags: `--agent LABEL`, `--task 'tasks/capability/*'`, `--attempts N`, `--env daytona`, `--judge-mode mock`, `--skip-model-check`.

## Testing and CI

```bash
pytest -q tests_evalkit            # 19 tests: ingest, analysis, gate, routing, dashboard API
evalkit sync-judge --check
evalkit validate
```

The GitHub Actions workflow runs:

| Job | When | What |
|---|---|---|
| `checks` | every push and PR | unit tests, judge sync, static task checks |
| `dashboard-build` | every push and PR | fails if the committed UI build is out of date |
| `task-quality` | PRs | oracle and nop proof for the tasks the PR changed |
| `smoke` | PRs, when the key is set | smoke suite with the gate |
| `scheduled` | nightly and manual | full suite with the gate; history kept between runs |

## Status and limitations

What has been run and checked:

- Real Harbor runs in Docker with the `oracle` and `nop` agents: task proofs, the offline self-test, ingest, reports, the gate (including a deliberate regression) and the dashboard.
- The rubric judge, including its OpenRouter path, against a local stand-in server.
- OpenRouter routing: generated configs contain the placeholder and never the key; the key reaches the agent container.

What has **not** been run by the author yet: full runs of real models through OpenRouter. The integration is in place and tested as above, but the numbers in the dashboard screenshots are synthetic. Run it with your own key to get real ones.

Other limits:

- The example task library is small (5 tasks). It exists to show the mechanics; a real evaluation needs tasks from your own domain. See [docs/WRITING_TASKS.md](docs/WRITING_TASKS.md).
- LLM agents are noisy. Use several attempts per task before you trust a small difference.
- With `via: openrouter`, task content passes through OpenRouter to the model provider. For sensitive client work, use `via: direct`, and point the judge at an approved or self-hosted model with `JUDGE_PROVIDER=openai` and `JUDGE_BASE_URL`.
- Harbor sends usage telemetry unless `HARBOR_TELEMETRY=0`.

## Documentation

- [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md): build, run, create a task, validate it.
- [docs/WRITING_TASKS.md](docs/WRITING_TASKS.md): writing tasks and rubrics that measure the right thing.
- [docs/RUNBOOK.md](docs/RUNBOOK.md): the weekly improvement loop and handling a failing gate.
- [docs/DASHBOARD_API.md](docs/DASHBOARD_API.md): the dashboard's JSON API contract.
- [dashboard/README.md](dashboard/README.md): developing the UI.

## Author

Built by **Biren Mistry**, Email: birenmistry9@gmail.com