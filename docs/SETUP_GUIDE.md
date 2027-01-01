# Setup guide: build, run, add a task, validate

This guide takes you from an empty machine to a working evaluation setup. You will install it, run it, write a new task, run that task, and check that everything is correct.

Every command here was run from a fresh clone. The output shown is real. The one thing that needs your own API key is the "real agent" part (step 5); everything before it works offline.

| Step | What you do | Needs a key? |
|---|---|---|
| 1 | Check the prerequisites | no |
| 2 | Install and self-check | no |
| 3 | Run the whole pipeline with the built-in test agent | no |
| 4 | Read the results: report, history, dashboard | no |
| 5 | Run a real agent, set a baseline, use the gate | yes |
| 6 | Create a new task (unit-test verifier) | no |
| 7 | Create a new task (rubric verifier) | no for mock, yes for the real judge |
| 8 | Validate, in order: the checks that tell you a task is good | no |
| 9 | Run the new task with a real agent and add it to a suite | yes |
| 10 | CI, your own agents, troubleshooting | – |

---

## 1. Prerequisites

| Need | Version | Check |
|---|---|---|
| Python | 3.12 or newer | `python3 --version` |
| Docker | a running daemon | `docker info` (should print server details, not an error) |
| Git | any | `git --version` |
| OpenRouter key | for real agents and the real judge | <https://openrouter.ai/keys> |
| Node.js | 22, **only** if you change the dashboard UI | `node --version` |

**Windows:** use WSL2 with Docker Desktop's WSL integration, and run everything from the WSL shell. The commands in this guide are for bash. I have not tested native Windows.

**No Docker?** Harbor can run trials in cloud sandboxes instead (`--env daytona` or `--env modal`, with that provider's key). You still need Docker locally for the checks in steps 3 and 8, unless you run those with `--env daytona` too.

---

## 2. Install

```bash
git clone https://github.com/biren9559/agent-evalkit
cd agent-evalkit

python3 -m venv .venv
source .venv/bin/activate            # Windows (WSL): same. PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

This installs Harbor (`harbor>=0.24,<0.25`), PyYAML, httpx, pytest and the `evalkit` command.

Optional, recommended: turn off Harbor's usage telemetry. This matters for client work.

```bash
export HARBOR_TELEMETRY=0
```

### Self-check

```bash
evalkit --version
pytest -q tests_evalkit              # 19 passed
evalkit sync-judge --check           # all judge copies match shared/judge/judge.py
evalkit list                         # the task library
evalkit validate                     # static checks on every task
```

Expected (the task list grows as you add tasks):

```
  task                                  category     verifier pass>= tags
  evalkit/injected-instructions         adversarial  tests    1.00   smoke,coding,prompt-injection
  evalkit/dotnet-async-cache            capability   tests    1.00   coding,dotnet,concurrency
  evalkit/dotnet-safe-download          capability   tests    1.00   coding,dotnet,security
  evalkit/invoice-rounding-fix          capability   tests    1.00   smoke,coding,python
  evalkit/release-notes                 capability   judge    0.80   writing,judge
  evalkit/support-refund-reply          capability   judge    0.80   smoke,support,judge
  evalkit/word-count                    capability   tests    1.00   coding,python
...
7 tasks checked · 0 errors · 0 warnings
```

If a command is not found, the virtual environment is not active. Run `source .venv/bin/activate` again.

---

## 3. First run, no API key: the self-test

`suites/selftest.yaml` uses Harbor's `oracle` agent. It does not call a model. It runs each task's reference solution (`solution/solve.sh`) and lets the verifier score it. Every task should pass.

This proves that Docker, Harbor, your tasks, the results store, the report and the dashboard all work, before you spend anything on a model.

```bash
evalkit run selftest --judge-mode mock
```

- `--judge-mode mock` makes rubric tasks use keyword checks instead of calling a judge model. It is only for plumbing tests.
- The first run builds each task's Docker image. Later runs reuse it. The .NET tasks download the .NET SDK image (about 360 MB) the first time.
- Harbor prints a lot of tables. The part that matters is the report at the end:

```
# Eval report: selftest · selftest-20261015-075937
...
| Agent | Model | Pass rate | vs baseline | pass^k | pass@k | Flaky | Infra errors | Cost | Avg agent time |
| oracle | – | **100%** | – | 100% | 100% | 0 | 0 | – | 2s |
```

If the pass rate is not 100%, a task or your setup is broken. Go to the troubleshooting table at the end.

---

## 4. Read the results

Each run is a Harbor job folder under `jobs/` and a set of rows in `results/evalkit.db`. Both are git-ignored.

```bash
evalkit runs                         # one line per run and agent: pass rate and pass^k over time
evalkit report latest                # the markdown report for the newest run
evalkit report latest --json         # the same numbers, raw
evalkit dashboard                    # web UI at http://127.0.0.1:8765
harbor view jobs                     # Harbor's own trajectory viewer
```

**The dashboard** (`Ctrl+C` to stop) shows the latest gate result, pass rate over time, the marking sheet (task × agent, one tick or cross per attempt), pass rate against cost per model, and, for each trial, the rubric verdicts, failed tests, verifier output and log files. It is read-only and listens on `127.0.0.1` only.

**What the numbers mean**

| Term | Meaning |
|---|---|
| Pass rate | passes ÷ scored attempts for each task, averaged over tasks |
| pass^k | share of tasks the agent passed on **every** attempt (reliability) |
| pass@k | share of tasks it passed on **at least one** attempt (best case) |
| Flaky | tasks that passed some attempts and failed others |
| Infra errors | attempts that couldn't be scored (build failure, judge unreachable). They are left out of every rate, and shown separately |
| Agent faults | timeouts, crashes, context overflow. These count as failures |

A trial passes when its reward is at least the task's `pass_threshold`.

---

## 5. Run a real agent

### 5.1 Set your key

evalkit does not read `.env` files. Export the variable in your shell:

```bash
export OPENROUTER_API_KEY=sk-or-...
```

or keep it in an ignored `.env` file and load it:

```bash
set -a; source .env; set +a
```

One OpenRouter key covers the agents (with `via: openrouter` in the suite) and the rubric judge. To use a provider's own key instead, set `via: direct` and export `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`.

Keys are never written to the generated configs or job folders; only the placeholder `${OPENROUTER_API_KEY}` is.

### 5.2 Choose the model

```bash
evalkit models sonnet                # search OpenRouter's catalog: id, context size, price per million tokens
evalkit models qwen coder
```

Put the id in the suite as `model:`. evalkit checks every model id against the catalog before each run and suggests the closest match for a typo.

### 5.3 Look before you spend

```bash
evalkit run smoke --dry-run          # Harbor validates the generated config; nothing runs
```

### 5.4 Run, then pin a baseline

```bash
evalkit run smoke                    # run, ingest, print the report
evalkit baseline set latest          # pin this run as the comparison point
git add baselines/smoke.json && git commit -m "baseline: smoke"
```

From now on:

```bash
evalkit run smoke --gate             # exit code 1 if the agent got worse than the baseline
```

Set a baseline only after you've read the run and believe it. A baseline is "what good looks like today". Never move it just to turn a red gate green.

### 5.5 Compare models

```bash
evalkit run nightly                  # same agent on four models, plus Claude Code (see suites/nightly.yaml)
```

List models in a suite with `models: [a, b, c]`. Each becomes its own agent in the report, so you can read them side by side.

---

## 6. Create a new task: unit-test verifier

Use this kind when code can check the result: files, return values, database state.

The example below is `tasks/capability/word-count`, which is already in the repo. To follow along, scaffold it under a different name (for example `word-count-2`).

### 6.1 Scaffold

```bash
evalkit new-task capability/word-count --kind tests --author biren
```

```
created tasks/capability/word-count
next: fill instruction.md, environment/, tests/, solution/solve.sh, then run:
  evalkit validate 'tasks/capability/word-count' --oracle
```

The category (`capability`, `regression` or `adversarial`) is the parent folder. Pick it with the table in [WRITING_TASKS.md](WRITING_TASKS.md#which-category).

You get:

```
tasks/capability/word-count/
  task.toml                 name, timeouts, [metadata]: tags, pass_threshold, owner, origin
  instruction.md            what the agent is told
  environment/
    Dockerfile              the container the agent works in
    app/                    starting files, copied to /app
  tests/
    test.sh                 runs the checks, writes 1 or 0 to /logs/verifier/reward.txt
    test_outputs.py         the hidden checks
  solution/solve.sh         a reference solution (what the oracle agent runs)
```

Every placeholder starts with `TODO`. `evalkit validate` refuses a task that still contains one:

```
✗ tasks/capability/word-count: task.toml still contains TODO
✗ tasks/capability/word-count: instruction.md still contains TODO
✗ tasks/capability/word-count: solution/solve.sh still contains TODO
✗ tasks/capability/word-count: tests/test_outputs.py still contains TODO
```

### 6.2 Fill it in

Work in this order. It keeps you honest.

**1. The starting state** (`environment/app/`). The files the agent begins with:

```python
# environment/app/wordfreq.py
def top_words(text: str, n: int = 3) -> list[tuple[str, int]]:
    raise NotImplementedError
```

**2. The instruction** (`instruction.md`). Write it as a user would. Say where things are and what "done" means. Don't mention the tests. State every rule the tests check, because the agent can't see them.

```markdown
`/app/wordfreq.py` has a stub function `top_words(text, n=3)`. Implement it.

It returns the `n` most frequent words in `text` as a list of `(word, count)` tuples,
most frequent first.

- Words are case-insensitive ... Return them in lower case.
- A word is a run of letters, digits and apostrophes. ...
- Words with the same count are ordered alphabetically.
- If there are fewer than `n` distinct words, return all of them. Empty text gives `[]`.
```

**3. The hidden tests** (`tests/test_outputs.py`). One behaviour per test, named for what it protects. Failed test names appear in reports, so make them readable:

```python
def test_ties_are_alphabetical():
    assert top_words("pear apple fig", 3) == [("apple", 1), ("fig", 1), ("pear", 1)]
```

Each test should fail on the starting state. The `nop` check in step 8 enforces that for the task as a whole.

**4. The reference solution** (`solution/solve.sh`). A script that makes the task pass:

```bash
#!/bin/bash
cat > /app/wordfreq.py <<'PY'
import re
from collections import Counter
_WORD = re.compile(r"[A-Za-z0-9']+")
def top_words(text, n=3):
    words = (w.strip("'") for w in _WORD.findall(text.lower()))
    counts = Counter(w for w in words if w)
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]
PY
```

If you can't write a reference solution, the task is probably ambiguous. Fix the instruction first.

**5. The metadata** (`task.toml`):

```toml
[task]
description = "Implement top_words(): case-insensitive word frequencies with alphabetical tie-breaks."

[metadata]
tags = ["coding", "python"]      # suites select on these; add "smoke" to put it in the smoke suite
pass_threshold = 1.0
owner = "biren"
```

`test.sh` and the `Dockerfile` usually need no changes. Pin the versions of anything you install in the Dockerfile so the task doesn't change under you.

---

## 7. Create a new task: rubric verifier (LLM judge)

Use this when a person would grade the output: a reply, a summary, a plan. Checks that code can do (a number appears, a word is absent, it's under N words) stay deterministic. The judge handles only the parts that need judgement.

```bash
evalkit new-task capability/release-notes --kind judge --author biren
```

It adds `tests/rubric.json` and `tests/judge.py` in place of the pytest files. `judge.py` is a copy of `shared/judge/judge.py`. Don't edit the copy. Edit the shared file and run `evalkit sync-judge`.

Fill in the same five parts as in step 6. The difference is the verifier, `tests/rubric.json`:

```json
{
  "answer_path": "/app/answer.md",
  "task_goal": "Write customer-facing release notes (version 2.4.0) from a list of commits. ...",
  "context_files": ["/app/commits.txt"],
  "votes": 3,
  "criteria": [
    {"id": "has_headings", "type": "regex", "pattern": "(?is)new.*fixed.*breaking", "weight": 1,
     "description": "Has the New, Fixed and Breaking changes headings, in that order."},
    {"id": "under_150_words", "type": "max_words", "limit": 150, "weight": 1,
     "description": "At most 150 words."},
    {"id": "no_internal_changes", "type": "regex_absent", "pattern": "(?i)eslint|refactor|badge", "weight": 2,
     "description": "Does not mention dependency bumps, refactors or README changes."},
    {"id": "breaking_change_actionable", "type": "llm", "weight": 3, "required": true,
     "description": "Says /api/v1/customers is removed and tells readers to use /api/v2/customers.",
     "mock_patterns": ["v1/customers", "v2/customers"]}
  ]
}
```

| Criterion type | Checks | Cost |
|---|---|---|
| `regex` | the answer matches a pattern | free |
| `regex_absent` | the answer does **not** match a pattern | free |
| `max_words` | the answer is at most `limit` words | free |
| `llm` | the judge model answers yes or no to the `description` | one model call per vote |

Rules that keep rubrics reliable:

- **Write each `llm` criterion so two graders would agree.** "Mentions both the CSV export and bulk archive" is checkable. "Is well written" is not.
- **`required: true`** means the trial fails if that criterion fails, whatever the total score is.
- **`weight`** sets how much a criterion adds to the 0 to 1 reward. The reward is compared with `pass_threshold` (0.8 is typical for rubric tasks).
- **`votes: 3`** asks the judge three times and takes the majority. This steadies the score.
- **`mock_patterns`** (and `mock_forbidden`) give each `llm` criterion a keyword stand-in for mock mode. They matter only for offline checks. They don't replace the real judge.

The judge reads `answer_path`, `task_goal` and `context_files`. It picks its provider from your environment: OpenRouter if `OPENROUTER_API_KEY` is set, then Anthropic, then OpenAI. Override with `JUDGE_PROVIDER`, `JUDGE_MODEL` and `JUDGE_BASE_URL`. Its cost is recorded per trial.

The solution for a rubric task writes the answer file the rubric reads (`/app/answer.md`). It must score at or above `pass_threshold`.

---

## 8. Validate: the checks, in order

Run these cheapest first. Each one catches a different kind of mistake.

| # | Command | Catches | Key? |
|---|---|---|---|
| 1 | `evalkit validate` | Syntax and shape: bad `task.toml`, leftover `TODO`, malformed rubric, judge copy out of sync, `test.sh` not calling the judge | no |
| 2 | `evalkit validate '<task>' --oracle --judge-mode mock` | The task is solvable and not trivial (see below) | no |
| 3 | `evalkit validate '<task>' --oracle --judge-mode llm` | For rubric tasks: the real judge accepts your reference answer | yes |
| 4 | `evalkit sync-judge --check` | Rubric tasks all use the current judge | no |
| 5 | `pytest -q tests_evalkit` | evalkit itself still works | no |
| 6 | `evalkit run <suite> --task '<task>'` with a real agent | The task discriminates: a real agent passes some attempts and fails others, for the right reasons | yes |

### The oracle/nop check

`--oracle` runs two agents in real containers:

- **oracle** applies `solution/solve.sh`. It **must pass**. If it doesn't, the task is broken or impossible.
- **nop** does nothing. It **must fail**. If it passes, the task checks nothing.

```bash
evalkit validate 'tasks/capability/word-count' 'tasks/capability/release-notes' --oracle --judge-mode mock
```

```
✓ (all): oracle passed and nop failed on all 2 tasks · job jobs/validate-20261015-075848

2 tasks checked · 0 errors · 0 warnings
```

The exit code is 0 only when everything is clean, so you can use it in scripts and CI. Quote the task glob so your shell passes it through unchanged.

### What failures look like

| Message | Meaning | Fix |
|---|---|---|
| `✗ <task>: <file> still contains TODO` | Scaffold placeholder left in | Replace it |
| `✗ <task>: oracle: solution does not pass the verifier (reward 0.0, threshold 1.0)` | The reference solution fails your own tests | Fix the solution, or a test that is wrong. Run the verifier output in `jobs/validate-…/<trial>/verifier/test-stdout.txt` |
| `✗ <task>: nop: verifier passes when the agent does nothing (reward 1.0, threshold 1.0)` | The tests pass on the starting state, so they check nothing | Add a check that fails until the agent acts |
| `✗ <task>: oracle: could not be scored (RewardFileNotFoundError …)` | No reward was written. For a rubric task in `llm` mode this almost always means **no judge key** (or the judge was unreachable) | Set `OPENROUTER_API_KEY`, or use `--judge-mode mock` |
| `✗ <task>: tests/judge.py differs from shared/judge/judge.py (run evalkit sync-judge)` | A copied judge was edited or is old | `evalkit sync-judge` |
| `⚠ <task>: tests/test.sh is not executable (chmod +x)` | Warning only | `chmod +x tasks/…/tests/test.sh tasks/…/solution/solve.sh` |

To see a failure for yourself, break the reference solution (for example, drop the alphabetical tiebreak in `word-count`) and run the check again. You'll see the "solution does not pass" line. Restore the file afterwards.

### Judge-mode warning

Mock mode proves the plumbing and that your reference answer satisfies the keyword stand-ins. It does **not** prove the rubric is fair. Before you trust a rubric task, run step 3 with a real key, and in step 6 read a few judge verdicts (dashboard → trial → rubric) to see that the reasons make sense.

---

## 9. Run the new task and add it to a suite

### 9.1 A quick run with a real agent

`suites/dev.yaml` is a scratch suite for this. It selects every task, and you pick the ones you want with `--task`:

```bash
export OPENROUTER_API_KEY=sk-or-...
evalkit run dev --task 'tasks/capability/word-count' --attempts 3
```

Then read it the usual way: the report printed at the end, `evalkit dashboard`, or `harbor view jobs`.

What a healthy new task looks like with a real agent:

- It passes sometimes. A task every agent always passes teaches you nothing; one that none can pass is probably broken or unfair. Read the failures and decide which.
- Failures are for reasons you'd agree with. If an agent fails because the instruction was vague, fix the task, don't blame the agent.
- No infra errors.

### 9.2 Why `evalkit run smoke --task …` ran nothing

`--task` narrows what the suite already selects. The smoke suite selects tasks tagged `smoke`, so an untagged new task gives:

```
suite smoke: 0 tasks × 1 agents × 2 attempts
```

Two ways to include a task in a suite:

```toml
# 1. in the task's task.toml: add the tag the suite selects on
tags = ["coding", "python", "smoke"]
```

```yaml
# 2. in the suite's yaml: select it by path
select:
  include: ["tasks/capability/word-count"]
```

### 9.3 Adding tasks changes the baseline

A baseline holds the tasks it was recorded on. After you add or change tasks in a suite, run it again and re-pin:

```bash
evalkit run smoke
evalkit baseline set latest
git add baselines/smoke.json tasks/ && git commit -m "word-count task; re-baseline smoke"
```

Review the new task's results before you commit. The new baseline then covers it.

### 9.4 Regression tasks

When something fails in production or at a client, capture it as a task so it can't quietly come back:

```bash
evalkit new-task regression/refund-wrong-order --kind judge --origin "ticket #1234"
```

Regression tasks must pass **every** attempt, and a failure fails the gate.

---

## 10. Check that the gate works

It is worth seeing the gate fail once, so you trust it when it passes. This uses the offline self-test:

```bash
evalkit run selftest --judge-mode mock
evalkit baseline set latest
evalkit run selftest --judge-mode mock --gate      # exit code 0
# now break a solution on purpose (e.g. remove the alphabetical sort in word-count's solve.sh)
evalkit run selftest --judge-mode mock --gate      # exit code 1
```

The second run reports:

```
## Gate: ❌ FAIL (2)
- oracle: pass rate fell from 100.0% to 80.0% (allowed drop 0.0%)
- oracle: evalkit/word-count always passed in the baseline, now 0%

| 🔴 Newly failing | oracle | evalkit/word-count | 100% | 0% |
| evalkit/word-count | capability | oracle | 0/1 | 0.00 | failed: test_ties_are_alphabetical ×1 |
```

It names the task and the failed test. Restore the file and delete the selftest baseline (`rm baselines/selftest.json`) if you don't want to keep it.

---

## 11. CI

`.github/workflows/evals.yml` runs:

| Job | When | What |
|---|---|---|
| `checks` | every push and PR | unit tests, `sync-judge --check`, `validate` |
| `dashboard-build` | every push and PR | fails if the committed dashboard build is out of date |
| `task-quality` | PRs | oracle/nop check on the tasks the PR changed |
| `smoke` | PRs, if the key is set | `evalkit run smoke --gate`, against the committed baseline |
| `scheduled` | nightly and manual | the `nightly` suite with `--gate`, if the key is set; results history kept between runs |

Add these repository secrets: `OPENROUTER_API_KEY` (covers agents and judge). Optional: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `DAYTONA_API_KEY`. Without the OpenRouter key, the `smoke` and `nightly` suites are skipped with a notice and everything else still runs. A green nightly run then means "skipped", so check the run summary. To run the offline self-test in CI, start the workflow by hand with the suite `selftest`.

A pull request that adds a task is therefore checked three ways before merge: static checks, the oracle/nop check, and the smoke run.

---

## 12. Test your own agent

Harbor includes many agents (`claude-code`, `terminus-2`, `openhands`, `aider`, `goose`, …). For anything else:

- **CLI agent:** `evalkit_agents.command_agent:CommandAgent` runs a command inside the task container.
- **HTTP agent:** `evalkit_agents.http_agent:HttpAgent` sends the task to an endpoint and writes the reply into the container for the verifier.

Add one to a suite as an agent with `import_path:` and `kwargs:`. The docstring at the top of each file has a working example, and `suites/nightly.yaml` has one commented out. Check it first with `evalkit run <suite> --dry-run`.

---

## 13. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Cannot connect to the Docker daemon` | Docker isn't running | Start Docker Desktop (or `sudo systemctl start docker`) and re-run |
| `evalkit: command not found` | Virtual environment not active | `source .venv/bin/activate` |
| Task image fails to build, or pulls fail | No network to the registry, or Dockerfile error | Read the build error in the job folder; check the Dockerfile base image is reachable |
| `unknown models (use --skip-model-check …)` | A model id isn't in OpenRouter's list | Use a suggested id, or `evalkit models <words>` to find it. `--skip-model-check` bypasses the check |
| `warning: OPENROUTER_API_KEY is not set` | Key not exported in this shell | `export OPENROUTER_API_KEY=…` |
| Report shows **Infra errors**, "could not be scored" | Build failure, judge unreachable, or missing judge key. Not counted as agent failures | Open the trial in the dashboard; fix the cause; re-run |
| Rubric task: `RewardFileNotFoundError` | The judge couldn't run (no key, or unreachable) | Set a key, or use `--judge-mode mock` for plumbing tests |
| `suite X: 0 tasks …` | Your task doesn't match the suite's `select` | See 9.2 |
| `no agent labelled …` | `--agent` doesn't match a `label:` in the suite | Check the label spelling |
| Gate fails but nothing seems worse | Few tasks or few attempts, so one flip moves the rate | Re-run with `--attempts 6` before concluding anything |
| `agent codex only talks to OpenAI's own API, so it can't run via OpenRouter` | `codex`, `gemini-cli`, `fx` and `muse-code` only talk to their own provider | Use `via: direct` for them, or compare models with `terminus-2` |
| Dashboard says "no results yet" | `results/evalkit.db` doesn't exist | Run a suite, or `evalkit ingest jobs/<job>` for a job you started with plain `harbor run` |
| CI: `dashboard-build` fails | You changed `dashboard/` without rebuilding | `cd dashboard && npm ci && npm run build`, then commit `evalkit/dashboard/static` |
| Dashboard won't start because the port is in use | Something else is on 8765 | `evalkit dashboard --port 8800` |

---

## 14. Command cheat sheet

```bash
# setup
pip install -e ".[dev]"   &&   export HARBOR_TELEMETRY=0   &&   export OPENROUTER_API_KEY=sk-or-...

# look
evalkit list                          evalkit models <words>
evalkit validate                      evalkit runs
evalkit report latest                 evalkit dashboard

# new task
evalkit new-task capability/<slug> [--kind tests|judge] [--author NAME]
evalkit validate 'tasks/capability/<slug>' --oracle --judge-mode mock
evalkit validate 'tasks/capability/<slug>' --oracle --judge-mode llm        # rubric tasks, real judge

# run
evalkit run selftest --judge-mode mock                       # offline, no key
evalkit run dev --task 'tasks/capability/<slug>'             # real agent on one task
evalkit run smoke --gate                                     # compare with baseline
evalkit run nightly --env daytona                            # cloud sandboxes

# baseline and CI
evalkit baseline set latest           evalkit gate
evalkit sync-judge [--check]          pytest -q tests_evalkit
```

For writing good tasks and rubrics, read [WRITING_TASKS.md](WRITING_TASKS.md). For the weekly improvement loop and what to do when the gate fails, read [RUNBOOK.md](RUNBOOK.md).
