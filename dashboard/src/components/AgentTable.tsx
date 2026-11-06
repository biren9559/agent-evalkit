import type { AgentSummary } from "../api";
import { compact, money, pct, secs } from "../format";
import { Delta } from "./common";
import { colorOf } from "./colors";

/** Per-agent results for one run. Doubles as the table view for the charts above it. */
export function AgentTable({ agents, colors, showBaseline }: { agents: AgentSummary[]; colors: Map<string, string>; showBaseline: boolean }) {
  const sorted = [...agents].sort((a, b) => (b.pass_rate ?? -1) - (a.pass_rate ?? -1));
  const anyEstimate = agents.some((a) => a.cost_estimated);
  const anyJudge = agents.some((a) => a.judge_cost_usd != null);
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Agent and model</th>
            <th className="r">Pass rate</th>
            {showBaseline && <th>vs baseline</th>}
            <th className="r" title="Share of tasks passed on every attempt">Every attempt</th>
            <th className="r">Flaky tasks</th>
            <th className="r">Agent cost</th>
            <th className="r" title="Agent cost divided by passing attempts">Cost per pass</th>
            {anyJudge && <th className="r">Judge cost</th>}
            <th className="r">Tokens in/out</th>
            <th className="r">Avg time</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((a) => {
            const passes = a.passes;
            return (
              <tr key={a.agent_label}>
                <td className="agent-cell">
                  <span className="key" style={{ background: colorOf(colors, a.agent_label) }} />{a.agent_label}
                  {a.model && <span className="model">{a.model}</span>}
                </td>
                <td className="r num">
                  <b>{pct(a.pass_rate)}</b>
                  {a.infra_errors > 0 && <div className="muted" style={{ fontSize: "var(--t-xs)", whiteSpace: "nowrap" }} title="Attempts that hit an infrastructure error; left out of the pass rate">{a.infra_errors} not scored</div>}
                </td>
                {showBaseline && <td><Delta before={a.baseline_pass_rate} after={a.pass_rate} /></td>}
                <td className="r num">{pct(a.pass_all_rate)}</td>
                <td className="r num">{a.flaky_tasks}</td>
                <td className="r num">{a.cost_estimated && a.cost_usd != null ? "~" : ""}{money(a.cost_usd)}</td>
                <td className="r num">{a.cost_usd != null && passes ? money(a.cost_usd / passes) : "–"}</td>
                {anyJudge && <td className="r num">{money(a.judge_cost_usd)}</td>}
                <td className="r num secondary">{compact(a.input_tokens)} / {compact(a.output_tokens)}</td>
                <td className="r num">{secs(a.mean_agent_sec)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {anyEstimate && (
        <p className="muted" style={{ fontSize: "var(--t-xs)", marginTop: 8 }}>
          ~ estimated from token counts and OpenRouter list prices, because the agent didn't report its cost.
        </p>
      )}
    </div>
  );
}
