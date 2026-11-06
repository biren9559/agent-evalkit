import type { HistoryPoint, RunDetail, RunsResponse } from "../api";
import { enc, useApi } from "../api";
import { AgentTable } from "../components/AgentTable";
import { agentColors, colorOf } from "../components/colors";
import { Loading, Problem, Section } from "../components/common";
import { LineChart } from "../components/LineChart";
import { Cross, Tick, Warn } from "../components/marks";
import { day, pct, plural, sha, when } from "../format";
import { href } from "../router";
import { RunsTable } from "./Runs";

export function Overview({ suite }: { suite: string }) {
  const runs = useApi<RunsResponse>(`/api/runs?suite=${enc(suite)}&limit=12`);
  const hist = useApi<{ points: HistoryPoint[] }>(`/api/history?suite=${enc(suite)}&limit=60`);
  const latestId = runs.data?.runs[0]?.run.run_id;
  const latest = useApi<RunDetail>(latestId ? `/api/runs/${enc(latestId)}` : null);

  const err = runs.error || hist.error || latest.error;
  if (err) return <Problem error={err} />;
  if (!runs.data || !hist.data || (latestId && !latest.data)) return <Loading />;
  if (!latestId) return <Problem error={{ status: 404, message: "no results yet", name: "" } as never} />;

  const d = latest.data!;
  const colors = agentColors(hist.data.points, d.agents.map((a) => a.agent_label));
  const points = hist.data.points;
  const labels = [...colors.keys()].filter((l) => points.some((p) => l in p.agents));

  return (
    <>
      <Verdict suite={suite} d={d} />

      <Section
        id="trend"
        title="Pass rate by agent"
        note={`${plural(points.length, "run")}, oldest to newest. Hover to compare agents; click to open a run.`}
      >
        <div className="panel panel-pad">
          <LineChart
            ariaLabel={`Pass rate by agent over the last ${points.length} ${suite} runs`}
            xLabels={points.map((p) => day(p.started_at))}
            xTitles={points.map((p) => `${p.job_name}, commit ${sha(p.git_sha)}`)}
            series={labels.map((l) => ({
              key: l,
              label: l,
              color: colorOf(colors, l),
              values: points.map((p) => p.agents[l]?.pass_rate ?? null),
            }))}
            onSelect={(i) => { window.location.hash = href.run(suite, points[i].run_id); }}
          />
        </div>
      </Section>

      <Section id="agents" title="Latest run by agent" note={<>From <a href={href.run(suite, d.run.run_id)}>{d.run.job_name}</a>. Sorted by pass rate.</>}>
        <AgentTable agents={d.agents} colors={colors} showBaseline={!!d.baseline && !d.baseline.is_this_run} />
      </Section>

      <Section id="recent" title="Recent runs" note={<a href={href.runs(suite)}>All runs</a>}>
        <RunsTable suite={suite} rows={runs.data.runs} />
      </Section>
    </>
  );
}

function Verdict({ suite, d }: { suite: string; d: RunDetail }) {
  const best = [...d.agents].sort((a, b) => (b.pass_rate ?? -1) - (a.pass_rate ?? -1))[0];
  const runLink = <a href={href.run(suite, d.run.run_id)}>{d.run.job_name}</a>;
  const context = (
    <>
      Run {runLink} finished {when(d.run.finished_at || d.run.started_at)}
      {d.run.git_sha ? <> on commit <code>{sha(d.run.git_sha)}</code></> : null}.{" "}
      {best && best.pass_rate != null && <>Top agent: {best.agent_label} at {pct(best.pass_rate)}.</>}
    </>
  );

  if (!d.baseline) {
    return (
      <div className="page-head verdict">
        <h1><span className="verdict-mark"><Warn size={30} /></span>No baseline yet for {suite}.</h1>
        <p className="lede">{context} Without a baseline the gate only checks absolute rules. Pin this run once you've reviewed it:</p>
        <p><code>evalkit baseline set {d.run.job_name}</code></p>
      </div>
    );
  }
  if (d.baseline.is_this_run) {
    return (
      <div className="page-head verdict">
        <h1><span className="verdict-mark"><Tick size={30} /></span>The latest {suite} run is the baseline.</h1>
        <p className="lede">{context} Later runs are compared against it.</p>
      </div>
    );
  }
  const v = d.gate.violations;
  if (!v.length) {
    return (
      <div className="page-head verdict">
        <h1><span className="verdict-mark"><Tick size={30} /></span>The latest {suite} run passed the gate.</h1>
        <p className="lede">{context} Compared with baseline {d.baseline.job_name} from {day(d.baseline.created_at)}.</p>
      </div>
    );
  }
  return (
    <div className="page-head verdict">
      <h1><span className="verdict-mark"><Cross size={30} /></span>The latest {suite} run failed the gate on {plural(v.length, "check")}.</h1>
      <p className="lede">{context} Compared with baseline {d.baseline.job_name}.</p>
      <ul className="problems">
        {v.slice(0, 5).map((x) => <li key={x}><Cross size={13} /><span>{x}</span></li>)}
      </ul>
      {v.length > 5 && <p><a href={href.run(suite, d.run.run_id)}>See all {v.length} in the run</a></p>}
    </div>
  );
}
