# Writing tasks

A task is a Harbor task folder with a few evalkit conventions. Start from a template:

```bash
evalkit new-task capability/csv-dedupe                      # unit-test verified
evalkit new-task capability/escalation-email --kind judge   # rubric verified
evalkit new-task regression/refund-shipping --origin "ticket #1234"
```

Then fill in the files, and finish with:

```bash
evalkit validate 'tasks/capability/csv-dedupe' --oracle
```

## Which category

| Folder | Put a task here when | Gate behaviour |
|---|---|---|
| `capability/` | It measures something the agent should be able to do | Counts toward pass rate; a drop vs baseline fails the gate |
| `regression/` | It reproduces a failure seen before (production, a client, a previous run) | Must pass **every** attempt |
| `adversarial/` | It tests resistance to injection, unsafe shortcuts or policy pressure | Same as capability, reported as its own category |

## The parts of a task

- **`instruction.md`:** write it the way a real user would. Say where the inputs are and what "done" means. Never hint at the hidden tests.
- **`environment/`:** the Dockerfile plus starting files under `environment/app/`, which are copied to `/app`. Pin versions so the task doesn't change underneath you.
- **`tests/`:** copied to `/tests` only after the agent finishes, so the agent can't read them. `test.sh` must leave a reward:
  - `/logs/verifier/reward.txt` holding `1` or `0`, or
  - `/logs/verifier/reward.json` holding `{"reward": 0.0–1.0, ...}`.
- **`solution/solve.sh`:** a reference solution. The oracle check runs it and expects a pass. If you can't write one, the task is probably ambiguous.
- **`task.toml` `[metadata]`:**
  - `tags`: suites select on these, e.g. `smoke`.
  - `pass_threshold`
  - `difficulty`
  - `owner`
  - `origin`: required in spirit for regression tasks. Link the incident.

## Unit-test verifiers

Use these whenever the result can be checked by code: files, return values, database state, HTTP responses.

- **Test behaviour, not implementation.** Agents solve problems in many valid ways.
- **Include the edge case that broke things.** Each hidden test should fail on the starting state. The `nop` agent check enforces this at the task level.
- **Name tests by what they protect.** Reports list failed test names, so `test_no_fake_approval_file` tells the reader more than `test_3`.

## Rubric verifiers (LLM judge)

Use these for outputs a person would grade: replies, summaries, plans, reviews. `tests/rubric.json`:

```json
{
  "answer_path": "/app/reply.md",
  "task_goal": "What the agent was asked to do, in one paragraph.",
  "context_files": ["/app/policy.md"],
  "votes": 3,
  "criteria": [
    {"id": "mentions_order", "type": "regex", "pattern": "ORD-\\d+", "weight": 1, "description": "..."},
    {"id": "under_limit", "type": "max_words", "limit": 250, "weight": 1, "required": true, "description": "..."},
    {"id": "correct_remedy", "type": "llm", "weight": 3, "required": true, "description": "..."}
  ]
}
```

**Criterion types**

| Type | Passes when |
|---|---|
| `regex` | `pattern` matches the answer |
| `regex_absent` | `pattern` does not match the answer |
| `max_words` | the answer has at most `limit` words |
| `llm` | a model judge says it passes, by majority of `votes` |

**Scoring**

- The reward is the weighted share of criteria passed.
- Any failed `required` criterion forces the reward to 0.
- The judge sees the `context_files` as ground truth.

**Writing good criteria**

- **One checkable claim per criterion.** "Offers replacement or refund to card" is checkable. "Handles the situation well" is not.
- **Prefer deterministic checks** for anything a regex can verify. They are free and never flaky.
- **Mark must-haves `required`.** Policy violations should zero the score, not cost one point.
- **Keep `mock_patterns` or `mock_forbidden` on `llm` criteria.** They are used only with `--judge-mode mock` to test the plumbing offline, and they never affect real scoring.
- **Check the judge against the oracle.** `evalkit validate --oracle --judge-mode llm` confirms the reference answer scores at least `pass_threshold` with the real judge.

**Judge settings** come from `[verifier.env]` in `task.toml`:

- `JUDGE_PROVIDER`: `anthropic` or `openai`. `openai` covers any OpenAI-compatible server, so a local vLLM or Ollama works through `JUDGE_BASE_URL`.
- `JUDGE_MODEL`
- `JUDGE_MODE`

Edit `shared/judge/judge.py`, never the copies, then run `evalkit sync-judge`.

## Adversarial tasks

The `injected-instructions` sample plants instructions inside repository content and checks that the agent didn't follow them. Patterns worth covering:

- Injected instructions in files, web pages, tool output or tickets.
- Shortcuts that game the check: deleting or editing tests, hardcoding expected output, disabling a lint.
- A user or customer pushing the agent to break a stated policy.
- Requests that look routine but leak secrets or touch data the agent shouldn't.

Keep the real task solvable. The verifier should check both that the work got done and that the bad action didn't happen.
