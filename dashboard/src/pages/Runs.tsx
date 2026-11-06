import type { HistoryPoint, RunDetail, RunsResponse } from "../api";
import { enc, useApi } from "../api";
import { AgentTable } from "../components/AgentTable";
import { agentColors } from "../components/colors";
import { Loading, Problem, Section } from "../components/common";
import { MarkingSheet } from "../components/MarkingSheet";
import { Cross, Tick } from "../components/marks";
import { day, pct, plural, sha, taskSlug, when } from "../format";
import { href } from "../router";

export function RunsTable({ suite, rows }: { suite: string; rows: RunsResponse["runs"] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Run</th><th>Started</th><th>Commit</th><th>Gate</th>
            <th>Top agent</th><th className="r">Pass rate</th><th className="r">Trials</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ run, agents, gate, is_baseline }) => {
            const best = [...agents].sort((a, b) => (b.pass_rate ?? -1) - (a.pass_rate ?? -1))[0];
            return (
              <tr key={run.run_id} className="clickable" onClick={() => (window.location.hash = href.run(suite, run.run_id))}>
                <td><a className="id" href={href.run(suite, run.run_id)} onClick={(e) => e.stopPropagation()}>{run.job_name}</a></td>
                <td className="secondary">{when(run.started_at)}</td>
                <td><code className="secondary">{sha(run.git_sha)}</code></td>
                <td>
                  {is_baseline ? <span className="badge">Baseline</span>
                    : !gate.has_baseline ? <span className="muted">no baseline</span>
                    : gate.passed ? <span className="badge pass"><Tick size={12} />Passed</span>
                    : <span className="badge fail"><Cross size={12} />{plural(gate.violations, "problem")}</span>}
                </td>
                <td>{best?.agent_label ?? "–"}</td>
                <td className="r num">{pct(best?.pass_rate)}</td>
                <td className="r num">{run.n_trials}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Runs({ suite }: { suite: string }) {
  const runs = useApi<RunsResponse>(`/api/runs?suite=${enc(suite)}&limit=200`);
  if (runs.error) return <Problem error={runs.error} />;
  if (!runs.data) return <Loading />;
  return (
    <>
      <div className="page-head">
        <h1 style={{ fontSize: "var(--t-2xl)" }}>Runs</h1>
        <p className="secondary">Every {suite} run, newest first. The gate column compares each run with the suite's current baseline.</p>
      </div>
      <RunsTable suite={suite} rows={runs.data.runs} />
    </>
  );
}

const CHANGE_NAMES: Record<string, string> = {
  newly_failing: "Newly failing", worse: "Worse", fixed: "Fixed", better: "Better", new: "New task", removed: "Removed",
};
const CHANGE_ORDER = ["newly_failing", "worse", "fixed", "better", "new", "removed"];

export function RunPage({ suite, runRef }: { suite: string; runRef: string }) {
  const run = useApi<RunDetail>(`/api/runs/${enc(runRef)}`);
  const hist = useApi<{ points: HistoryPoint[] }>(`/api/history?suite=${enc(suite)}&limit=200`);
  if (run.error) return <Problem error={run.error} />;
  if (!run.data || !hist.data) return <Loading />;
  const d = run.data;
  const colors = agentColors(hist.data.points, d.agents.map((a) => a.agent_label));
  const agentOrder = [...colors.keys()].filter((l) => d.agents.some((a) => a.agent_label === l));
  const cmpOn = !!d.baseline && !d.baseline.is_this_run;
  const changes = [...d.changes].sort((a, b) => CHANGE_ORDER.indexOf(a.kind) - CHANGE_ORDER.indexOf(b.kind) || a.task_name.localeCompare(b.task_name));

  return (
    <>
      <div className="page-head">
        <nav className="crumbs" aria-label="Breadcrumb"><a href={href.runs(suite)}>Runs</a><span aria-hidden="true">/</span><span>{d.run.job_name}</span></nav>
        <h1 style={{ fontSize: "var(--t-2xl)", lineHeight: 1.2 }}>
          {!cmpOn ? (d.baseline?.is_this_run ? "This run is the baseline" : "No baseline to compare with")
            : d.gate.passed ? <><span className="verdict-mark"><Tick size={24} /></span>Passed the gate</>
            : <><span className="verdict-mark"><Cross size={24} /></span>Failed the gate on {plural(d.gate.violations.length, "check")}</>}
        </h1>
        <dl className="kv">
          <dt>Run</dt><dd><code>{d.run.job_name}</code></dd>
          <dt>Started</dt><dd>{when(d.run.started_at)}</dd>
          <dt>Commit</dt><dd><code>{sha(d.run.git_sha)}</code>{d.run.git_branch ? ` on ${d.run.git_branch}` : ""}</dd>
          <dt>Baseline</dt><dd>{d.baseline ? <>{d.baseline.job_name}, set {day(d.baseline.created_at)}</> : "none for this suite"}</dd>
          <dt>Trials</dt><dd>{d.run.n_trials}</dd>
        </dl>
        {cmpOn && d.gate.violations.length > 0 && (
          <ul className="problems" style={{ marginTop: 6 }}>
            {d.gate.violations.map((v) => <li key={v}><Cross size={13} /><span>{v}</span></li>)}
          </ul>
        )}
      </div>

      <Section id="agents" title="Agents" note={<><a href={href.models(suite, d.run.run_id)}>Compare cost and pass rate</a> for this run.</>}>
        <AgentTable agents={d.agents} colors={colors} showBaseline={cmpOn} />
      </Section>

      <Section
        id="sheet"
        title="Every task, every attempt"
        note="One mark per attempt. Open a mark to see that trial's verdict and logs."
      >
        <MarkingSheet suite={suite} runId={d.run.run_id} cells={d.cells} agentOrder={agentOrder} colors={colors} changes={d.changes} />
        <p className="muted" style={{ fontSize: "var(--t-xs)", display: "flex", gap: 16, flexWrap: "wrap", alignItems: "center" }}>
          <span><Tick size={12} /> passed</span><span><Cross size={12} /> failed</span>
          <span style={{ display: "inline-flex", gap: 4, alignItems: "center" }}>
            <svg width="12" height="12" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5.2" fill="none" stroke="var(--idle)" strokeWidth="1.8" /><path d="M4.6 11.4l6.8-6.8" stroke="var(--idle)" strokeWidth="1.8" /></svg>
            not scored (infrastructure)
          </span>
        </p>
      </Section>

      {cmpOn && changes.length > 0 && (() => {
        const bad = changes.filter((c) => c.kind === "newly_failing" || c.kind === "worse");
        const rest = changes.filter((c) => !bad.includes(c));
        return (
          <Section
            id="changes"
            title="Changes since the baseline"
            note={bad.length ? `${plural(bad.length, "result")} got worse, ${rest.length} improved or changed.` : "Nothing got worse."}
          >
            {bad.length > 0 && <ChangeTable suite={suite} rows={bad} />}
            {rest.length > 0 && (
              <details className="more" open={bad.length === 0}>
                <summary>Show {plural(rest.length, "improvement or other change", "improvements and other changes")}</summary>
                <ChangeTable suite={suite} rows={rest} />
              </details>
            )}
          </Section>
        );
      })()}
    </>
  );
}

function ChangeTable({ suite, rows }: { suite: string; rows: RunDetail["changes"] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead><tr><th>Change</th><th>Task</th><th>Agent</th><th className="r">Before</th><th className="r">Now</th></tr></thead>
        <tbody>
          {rows.map((c) => {
            const bad = c.kind === "newly_failing" || c.kind === "worse";
            const good = c.kind === "fixed" || c.kind === "better";
            return (
              <tr key={`${c.task_name}|${c.agent_label}`}>
                <td>
                  <span className={`badge ${bad ? "fail" : good ? "pass" : ""}`}>
                    {bad ? <Cross size={11} /> : good ? <Tick size={11} /> : null}{CHANGE_NAMES[c.kind]}
                  </span>
                </td>
                <td><a className="id" href={`#/${enc(suite)}/tasks/${enc(c.task_name)}`}>{taskSlug(c.task_name)}</a></td>
                <td>{c.agent_label}</td>
                <td className="r num">{pct(c.before)}</td>
                <td className="r num"><b>{pct(c.after)}</b></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
