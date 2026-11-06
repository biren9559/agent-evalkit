import type { HistoryPoint, RunDetail, RunsResponse } from "../api";
import { enc, useApi } from "../api";
import { AgentTable } from "../components/AgentTable";
import { agentColors, colorOf } from "../components/colors";
import { Loading, Problem, Section } from "../components/common";
import { Scatter } from "../components/Scatter";
import { money, pct, secs, when } from "../format";
import { href } from "../router";

export function Models({ suite, runRef }: { suite: string; runRef: string | null }) {
  const runs = useApi<RunsResponse>(`/api/runs?suite=${enc(suite)}&limit=60`);
  const selected = runRef ?? runs.data?.runs[0]?.run.run_id ?? null;
  const run = useApi<RunDetail>(selected ? `/api/runs/${enc(selected)}` : null);
  const hist = useApi<{ points: HistoryPoint[] }>(`/api/history?suite=${enc(suite)}&limit=200`);

  const err = runs.error || run.error || hist.error;
  if (err) return <Problem error={err} />;
  if (!runs.data || !hist.data || !run.data) return <Loading />;
  const d = run.data;
  const colors = agentColors(hist.data.points, d.agents.map((a) => a.agent_label));

  const priced = d.agents.filter((a) => a.cost_usd != null && a.pass_rate != null && a.n_trials > 0);
  const unpriced = d.agents.filter((a) => !priced.includes(a));
  const cats = [...new Set(d.agents.flatMap((a) => Object.keys(a.by_category)))].sort();
  const estimated = priced.some((a) => a.cost_estimated);

  return (
    <>
      <div className="page-head">
        <h1 style={{ fontSize: "var(--t-2xl)" }}>Which model is worth it?</h1>
        <p className="secondary" style={{ maxWidth: "70ch" }}>
          Pass rate against what each attempt costs, for one run. Up and to the left is better: more tasks solved for less money.
        </p>
        <label style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", fontSize: "var(--t-sm)" }}>
          <span className="muted">Run</span>
          <select
            value={d.run.run_id}
            onChange={(e) => { window.location.hash = href.models(suite, e.target.value); }}
          >
            {runs.data.runs.map((r) => (
              <option key={r.run.run_id} value={r.run.run_id}>{r.run.job_name} ({when(r.run.started_at)})</option>
            ))}
          </select>
          <a href={href.run(suite, d.run.run_id)}>Open this run</a>
        </label>
      </div>

      {priced.length > 0 ? (
        <div className="panel panel-pad">
          <Scatter
            ariaLabel={`Pass rate against agent cost per attempt for ${priced.length} agents in ${d.run.job_name}`}
            xTitle={`Agent cost per attempt${estimated ? " (some estimated)" : ""}`}
            xFormat={money}
            points={priced.map((a) => ({
              key: a.agent_label,
              label: a.agent_label,
              x: (a.cost_usd as number) / a.n_trials,
              y: a.pass_rate as number,
              detail: [
                `${pct(a.pass_all_rate)} of tasks passed every attempt`,
                `${a.passes} passing attempts, ${money(a.passes ? (a.cost_usd as number) / a.passes : null)} each`,
                `average agent time ${secs(a.mean_agent_sec)}`,
                ...(a.model ? [a.model] : []),
              ],
            }))}
          />
        </div>
      ) : (
        <p className="secondary">No cost data in this run. Agents that report token usage get a cost estimate once <code>evalkit models</code> has cached OpenRouter prices.</p>
      )}
      {unpriced.length > 0 && priced.length > 0 && (
        <p className="muted" style={{ fontSize: "var(--t-sm)", marginTop: 8 }}>
          Not plotted (no cost data): {unpriced.map((a) => a.agent_label).join(", ")}.
        </p>
      )}

      {cats.length > 1 && (
        <Section id="cats" title="Pass rate by category" note="A model can lead overall and still lose on the category you care about.">
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Agent</th>{cats.map((c) => <th key={c} className="r">{c[0].toUpperCase() + c.slice(1)}</th>)}<th className="r">Overall</th></tr>
              </thead>
              <tbody>
                {[...d.agents].sort((a, b) => (b.pass_rate ?? -1) - (a.pass_rate ?? -1)).map((a) => {
                  const bests = Object.fromEntries(cats.map((c) => [c, Math.max(...d.agents.map((x) => x.by_category[c] ?? -1))]));
                  return (
                    <tr key={a.agent_label}>
                      <td className="agent-cell"><span className="key" style={{ background: colorOf(colors, a.agent_label) }} />{a.agent_label}</td>
                      {cats.map((c) => {
                        const v = a.by_category[c];
                        const top = v != null && v === bests[c];
                        return <td key={c} className="r num" style={{ fontWeight: top ? 700 : 400 }}>{pct(v)}{top ? <span className="visually-hidden"> (best)</span> : null}</td>;
                      })}
                      <td className="r num"><b>{pct(a.pass_rate)}</b></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="muted" style={{ fontSize: "var(--t-xs)" }}>Bold marks the best agent in each category.</p>
        </Section>
      )}

      <Section id="all" title="All numbers for this run">
        <AgentTable agents={d.agents} colors={colors} showBaseline={!!d.baseline && !d.baseline.is_this_run} />
      </Section>
    </>
  );
}
