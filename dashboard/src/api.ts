import { useEffect, useRef, useState } from "react";

// ---- types mirror evalkit/dashboard/api.py (see docs/DASHBOARD_API.md)

export interface SuiteInfo {
  suite: string;
  runs: number;
  latest_started: string | null;
  latest_run_id: string;
  latest_job_name: string;
  has_baseline: boolean;
}

export interface RunRow {
  run_id: string;
  job_name: string;
  suite: string | null;
  git_sha: string | null;
  git_branch: string | null;
  started_at: string | null;
  finished_at: string | null;
  job_dir: string | null;
  n_trials: number;
}

export interface AgentSummary {
  agent_label: string;
  model: string | null;
  n_tasks: number;
  n_trials: number;
  pass_rate: number | null;
  pass_all_rate: number | null;
  pass_any_rate: number | null;
  by_category: Record<string, number>;
  flaky_tasks: number;
  infra_errors: number;
  cost_usd: number | null;
  mean_agent_sec: number | null;
  passes: number;
  scored: number;
  cost_estimated: boolean;
  judge_cost_usd: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  baseline_pass_rate: number | null;
}

export interface RunsResponse {
  runs: {
    run: RunRow;
    agents: AgentSummary[];
    gate: { passed: boolean; violations: number; has_baseline: boolean };
    is_baseline: boolean;
  }[];
}

export interface Attempt {
  trial_id: string;
  trial_name: string;
  status: "scored" | "agent_fault" | "infra_error";
  passed: number | null;
  reward: number | null;
  exception_type: string | null;
}

export interface Cell {
  task_name: string;
  task_path: string;
  category: string;
  agent_label: string;
  attempts: number;
  scored: number;
  passes: number;
  infra_errors: number;
  agent_faults: number;
  mean_reward: number | null;
  pass_rate: number | null;
  pass_all: boolean | null;
  pass_any: boolean | null;
  flaky: boolean;
  failed_checks: Record<string, number>;
  agent_errors: Record<string, number>;
  attempt_list: Attempt[];
  verifier_kind: string | null;
  failure_meaning: string | null;
}

export interface Change {
  agent_label: string;
  task_name: string;
  before: number | null;
  after: number | null;
  kind: "newly_failing" | "fixed" | "worse" | "better" | "new" | "removed";
}

export interface Baseline {
  job_name: string;
  run_id: string;
  git_sha: string | null;
  created_at: string;
  is_this_run: boolean;
}

export interface RunDetail {
  run: RunRow;
  agents: AgentSummary[];
  cells: Cell[];
  changes: Change[];
  baseline: Baseline | null;
  gate: { passed: boolean; violations: string[] };
}

export interface HistoryPoint {
  run_id: string;
  job_name: string;
  started_at: string | null;
  git_sha: string | null;
  agents: Record<string, { model: string | null; pass_rate: number | null; pass_all_rate: number | null; cost_usd: number | null; n_tasks: number }>;
}

export interface TrialBrief {
  run_id: string;
  job_name: string | null;
  trial_id: string;
  trial_name: string;
  agent_label: string;
  model: string | null;
  status: Attempt["status"];
  passed: number | null;
  reward: number | null;
  failed_checks: string[];
  exception_type: string | null;
  started_at: string | null;
  cost_usd: number | null;
  agent_sec: number | null;
}

export interface TaskDetail {
  task: null | {
    name: string; path: string; category: string; tags: string[]; difficulty: string; owner: string;
    pass_threshold: number; verifier_kind: string; origin: string | null; failure_meaning: string | null;
    instruction: string | null;
  };
  history: { run_id: string; job_name: string; started_at: string | null; agents: Record<string, { pass_rate: number | null; passes: number; scored: number }> }[];
  recent_trials: TrialBrief[];
}

export interface JudgeCriterion {
  id: string; type: string; weight: number; pass: boolean; reason: string; votes_for?: number; votes?: number;
}

export interface TrialDetail {
  run: { run_id: string; job_name: string; suite: string | null; git_sha: string | null };
  trial: Record<string, unknown> & {
    trial_id: string; trial_name: string; task_name: string; task_path: string; category: string;
    agent_label: string; agent_name: string | null; model: string | null; status: Attempt["status"];
    reward: number | null; passed: number | null; pass_threshold: number;
    exception_type: string | null; exception_message: string | null;
    agent_sec: number | null; verifier_sec: number | null; total_sec: number | null;
    input_tokens: number | null; output_tokens: number | null; cost_usd: number | null; cost_estimated: number | null;
    judge_model: string | null; judge_cost_usd: number | null;
    rewards: Record<string, number> | null;
    judge: null | { mode: string; provider: string | null; model: string | null; score: number; failed_required: string[]; criteria: JudgeCriterion[] };
    failed_checks: string[];
  };
  verifier_stdout: string | null;
  files: { path: string; size: number }[];
  logs_available: boolean;
}

export interface FileText { path: string; size: number; truncated: boolean; text: string }

// ---- fetching

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function getJSON<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(path, { signal, headers: { accept: "application/json" } });
  const body = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
  if (!res.ok) throw new ApiError(res.status, body.error || `HTTP ${res.status}`);
  return body as T;
}

/** Fetch on key change; keeps the previous data while the next request is in flight. */
export function useApi<T>(path: string | null): { data: T | null; error: ApiError | null; loading: boolean } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(false);
  const last = useRef<string | null>(null);
  useEffect(() => {
    if (!path) return;
    const ctrl = new AbortController();
    last.current = path;
    setLoading(true);
    getJSON<T>(path, ctrl.signal)
      .then((d) => { if (last.current === path) { setData(d); setError(null); } })
      .catch((e) => { if (e.name !== "AbortError" && last.current === path) setError(e instanceof ApiError ? e : new ApiError(0, String(e))); })
      .finally(() => { if (last.current === path) setLoading(false); });
    return () => ctrl.abort();
  }, [path]);
  return { data, error, loading };
}

export const enc = encodeURIComponent;
