# Runbook

## The improvement loop

```
run suite ──► read report ──► triage failures ──► fix agent  ──► run again ──► new baseline
                                     │
                                     └──► new failure mode? ──► add a regression task
```

1. **Run.** CI runs `smoke` on every PR and `nightly` every night. Run locally with `evalkit run <suite>`.
2. **Read the report** (`jobs/<job>/report.md`, or the CI step summary). Look at these in order:
   1. **Gate violations.** Anything here blocks the merge.
   2. **Changes vs baseline.** Read 🔴 *newly failing* before 🟠 *worse*.
   3. **Flaky tasks.** A task that passes sometimes is a reliability problem even when pass@k looks fine.
   4. **Failed checks.** These show which test or rubric criterion failed, and how many times.
3. **Triage each failure.** Open the trial with `harbor view jobs` and read the trajectory. Decide which kind of failure it is:
   - **Agent problem** (wrong approach, ignored context, unsafe action): fix the prompt, tools or model, then re-run.
   - **Task problem** (ambiguous instruction, test too strict, judge criterion unclear): fix the task, run `evalkit validate --oracle`, and note it in the PR.
   - **Infra problem** (build failure, judge unreachable): these show up as *Could not be scored*. Fix the environment and re-run.
4. **Capture new failure modes.** When a failure comes from production or a client and no task covers it, add one:
   ```bash
   evalkit new-task regression/<short-name> --origin "<ticket / incident / trial path>"
   ```
   Regression tasks must pass every attempt, so the failure can't quietly return.
5. **Move the baseline deliberately.** After a reviewed improvement, or after adding or changing tasks:
   ```bash
   evalkit baseline set <job-name>
   git add baselines/<suite>.json
   git commit -m "baseline: <suite> at <job-name>"
   ```
   Never move the baseline just to make a red gate green.

## When the gate fails on a PR

| Violation | What it means | Usual action |
|---|---|---|
| `pass rate fell from A to B` | Overall quality fell more than `max_pass_rate_drop` | Look at *Changes vs baseline*; revert or fix |
| `<task> always passed in the baseline, now X%` | A task that was solid now fails sometimes | Read that task's trajectories first |
| `regression task <task> failed` | A known failure came back | Treat as a bug |
| `<task> could not be scored` | Infra or judge error, not an agent verdict | Check credentials and environment, then re-run |
| `no trial could be scored` | Nothing ran properly | Usually a missing API key or Docker problem |

LLM agents are noisy. If a single task flips on a small suite, re-run with more attempts before concluding anything:

```bash
evalkit run smoke --task 'tasks/capability/<task>' --attempts 6
```

## Comparing agents or models

1. Put each variant in the same suite with its own `label`.
2. Run the suite once.
3. Read the *Agents* and *By category* tables side by side.

Labels are the key used for history and baselines. Keep a label stable while the setup it names is unchanged, and change it when the setup changes.

## Scaling up

- **Parallelism:** `--env daytona` or `--env modal`, with the provider key set, runs trials in cloud sandboxes. Raise `concurrency` in the suite.
- **More attempts** on the tasks that matter most give tighter pass-rate estimates. Four or more is good for nightly runs.
- **Long history:** the SQLite file holds full history locally. In CI it is carried between runs through the Actions cache. For a team dashboard, point the dashboard at the same tables (`runs`, `trials`), or export to Langfuse or Opik.
