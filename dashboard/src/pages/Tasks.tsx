import { useState } from "react";
import type { HistoryPoint, RunDetail, RunsResponse, TaskDetail } from "../api";
import { enc, useApi } from "../api";
import { agentColors, colorOf } from "../components/colors";
import { Loading, Problem, Section } from "../components/common";
import { LineChart } from "../components/LineChart";
import { AttemptMark, attemptWord } from "../components/marks";
import { day, money, pct, secs, taskSlug, when } from "../format";
import { href } from "../router";

export function Tasks({ suite }: { suite: string }) {
  const runs = useApi<RunsResponse>(`/api/runs?suite=${enc(suite)}&limit=1`);
  const latestId = runs.data?.runs[0]?.run.run_id;
  const run = useApi<RunDetail>(latestId ? `/api/runs/${enc(latestId)}` : null);
  if (runs.error || run.error) return <Problem error={(runs.error || run.error)!} />;
  if (!runs.data || (latestId && !run.data)) return <Loading />;
  const d = run.data!;

  const byTask = new Map<string, typeof d.cells>();
  for (const c of d.cells) byTask.set(c.task_name, [...(byTask.get(c.task_name) ?? []), c]);
  const rows = [...byTask.entries()].map(([name, cells]) => {
    const scored = cells.filter((c) => c.pass_rate != null);
    const mean = scored.length ? scored.reduce((s, c) => s + (c.pass_rate as number), 0) / scored.length : null;
    const checks: Record<string, number> = {};
    for (const c of cells) for (const [k, n] of Object.entries(c.failed_checks)) checks[k] = (checks[k] ?? 0) + n;
    const top = Object.entries(checks).sort((a, b) => b[1] - a[1]).slice(0, 2);
    return {
      name, category: cells[0].category, kind: cells[0].verifier_kind, mean,
      flaky: cells.filter((c) => c.flaky).length,
      solid: cells.filter((c) => c.pass_all).length, n: cells.length, top,
    };
  }).sort((a, b) => (a.mean ?? -1) - (b.mean ?? -1));

  return (
    <>
      <div className="page-head">
        <h1 style={{ fontSize: "var(--t-2xl)" }}>Tasks, hardest first</h1>
        <p className="secondary">From the latest run, <a href={href.run(suite, d.run.run_id)}>{d.run.job_name}</a>. Pass rate is averaged over agents.</p>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Task</th><th>Category</th><th>Verifier</th><th className="r">Pass rate</th>
              <th className="r" title="Agents that passed every attempt">Solid for</th><th className="r">Flaky for</th><th>Most failed checks</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name} className="clickable" onClick={() => (window.location.hash = href.task(suite, r.name))}>
                <td><a className="id" href={href.task(suite, r.name)} onClick={(e) => e.stopPropagation()}>{taskSlug(r.name)}</a></td>
                <td className="secondary">{r.category}</td>
                <td className="secondary">{r.kind === "judge" ? "rubric judge" : "unit tests"}</td>
                <td className="r num"><b>{pct(r.mean)}</b></td>
                <td className="r num">{r.solid} of {r.n}</td>
                <td className="r num">{r.flaky || <span className="muted">0</span>}</td>
                <td className="secondary">{r.top.length ? r.top.map(([k, n]) => `${k} ×${n}`).join(", ") : <span className="muted">–</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function TaskPage({ suite, name }: { suite: string; name: string }) {
  const t = useApi<TaskDetail>(`/api/tasks/${enc(name)}?suite=${enc(suite)}`);
  const hist = useApi<{ points: HistoryPoint[] }>(`/api/history?suite=${enc(suite)}&limit=200`);
  const [failuresOnly, setFailuresOnly] = useState(false);
  const [agent, setAgent] = useState("");
  if (t.error || hist.error) return <Problem error={(t.error || hist.error)!} />;
  if (!t.data || !hist.data) return <Loading />;
  const d = t.data;
  const trials = d.recent_trials.filter((tr) => (!failuresOnly || tr.passed !== 1) && (!agent || tr.agent_label === agent));
  const trialAgents = [...new Set(d.recent_trials.map((tr) => tr.agent_label))].sort();
  const colors = agentColors(hist.data.points);
  const labels = [...colors.keys()].filter((l) => d.history.some((h) => l in h.agents));
  const meta = d.task;

  return (
    <>
      <div className="page-head">
        <nav className="crumbs" aria-label="Breadcrumb"><a href={href.tasks(suite)}>Tasks</a><span aria-hidden="true">/</span><span>{taskSlug(name)}</span></nav>
        <h1 style={{ fontSize: "var(--t-2xl)" }} className="id">{taskSlug(name)}</h1>
        {meta ? (
          <dl className="kv">
            <dt>Category</dt><dd>{meta.category}</dd>
            <dt>Verifier</dt><dd>{meta.verifier_kind === "judge" ? "rubric judge" : "unit tests"}, passes at reward ≥ {meta.pass_threshold}</dd>
            {meta.owner && <><dt>Owner</dt><dd>{meta.owner}</dd></>}
            {meta.origin && <><dt>Origin</dt><dd>{meta.origin}</dd></>}
            {meta.failure_meaning && <><dt>A failure means</dt><dd>{meta.failure_meaning}</dd></>}
            <dt>Folder</dt><dd><code>{meta.path}</code></dd>
          </dl>
        ) : (
          <p className="muted">This task is no longer in the task library; showing recorded results only.</p>
        )}
        {meta?.instruction && (
          <details>
            <summary style={{ cursor: "pointer", fontSize: "var(--t-sm)" }}>What the agent is told</summary>
            <pre className="log" style={{ marginTop: 8, fontFamily: "var(--font)", fontSize: "var(--t-sm)" }}>{meta.instruction}</pre>
          </details>
        )}
      </div>

      {d.history.length > 0 && (
        <Section id="hist" title="Pass rate over time" note="Per agent, for this task only.">
          <div className="panel panel-pad">
            <LineChart
              ariaLabel={`Pass rate for ${taskSlug(name)} by agent over ${d.history.length} runs`}
              height={230}
              xLabels={d.history.map((h) => day(h.started_at))}
              xTitles={d.history.map((h) => h.job_name)}
              series={labels.map((l) => ({
                key: l, label: l, color: colorOf(colors, l),
                values: d.history.map((h) => h.agents[l]?.pass_rate ?? null),
              }))}
              onSelect={(i) => { window.location.hash = href.run(suite, d.history[i].run_id); }}
            />
          </div>
        </Section>
      )}

      <Section id="trials" title="Recent attempts" note="Newest first. Open one for the verdict, the failed checks and the logs.">
        <div style={{ display: "flex", gap: 16, flexWrap: "wrap", alignItems: "center", fontSize: "var(--t-sm)" }}>
          <label style={{ display: "inline-flex", gap: 8, alignItems: "center" }}>
            <input type="checkbox" checked={failuresOnly} onChange={(e) => setFailuresOnly(e.target.checked)} />
            Failures and unscored only
          </label>
          <label style={{ display: "inline-flex", gap: 8, alignItems: "center" }}>
            <span className="muted">Agent</span>
            <select value={agent} onChange={(e) => setAgent(e.target.value)}>
              <option value="">All agents</option>
              {trialAgents.map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
          </label>
          <span className="muted">{trials.length} of {d.recent_trials.length} shown</span>
        </div>
        {trials.length === 0 && <p className="secondary">No attempts match these filters.</p>}
        <div className="table-wrap">
          <table>
            <thead><tr><th>Result</th><th>Agent</th><th>Run</th><th className="r">Reward</th><th>Failed checks or error</th><th className="r">Cost</th><th className="r">Time</th></tr></thead>
            <tbody>
              {trials.map((tr) => (
                <tr key={tr.run_id + tr.trial_id} className="clickable" onClick={() => (window.location.hash = href.trial(suite, tr.run_id, tr.trial_id))}>
                  <td>
                    <a href={href.trial(suite, tr.run_id, tr.trial_id)} onClick={(e) => e.stopPropagation()} style={{ display: "inline-flex", gap: 6, alignItems: "center", textDecoration: "none" }}>
                      <AttemptMark a={tr} /> <span className="secondary">{tr.status === "infra_error" ? "not scored" : tr.passed ? "passed" : "failed"}</span>
                    </a>
                    <span className="visually-hidden">{attemptWord(tr)}</span>
                  </td>
                  <td className="agent-cell"><span className="key" style={{ background: colorOf(colors, tr.agent_label) }} />{tr.agent_label}</td>
                  <td className="secondary">{tr.job_name}<div className="muted" style={{ fontSize: "var(--t-xs)" }}>{when(tr.started_at)}</div></td>
                  <td className="r num">{tr.reward == null ? "–" : tr.reward.toFixed(2)}</td>
                  <td className="secondary">{tr.failed_checks.length ? tr.failed_checks.join(", ") : tr.exception_type ?? <span className="muted">–</span>}</td>
                  <td className="r num">{money(tr.cost_usd)}</td>
                  <td className="r num">{secs(tr.agent_sec)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </>
  );
}
