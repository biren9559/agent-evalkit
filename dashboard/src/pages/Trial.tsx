import { useState } from "react";
import type { FileText, TrialDetail } from "../api";
import { enc, useApi } from "../api";
import { Loading, Problem, Section } from "../components/common";
import { Cross, NotScored, Tick } from "../components/marks";
import { compact, money, secs, taskSlug } from "../format";
import { href } from "../router";

export function TrialPage({ suite, runRef, trialRef }: { suite: string; runRef: string; trialRef: string }) {
  const base = `/api/trials/${enc(runRef)}/${enc(trialRef)}`;
  const t = useApi<TrialDetail>(base);
  const [file, setFile] = useState<string | null>(null);
  const f = useApi<FileText>(file ? `${base}/file?path=${enc(file)}` : null);
  if (t.error) return <Problem error={t.error} />;
  if (!t.data) return <Loading />;
  const { trial: tr, run } = t.data;

  const verdict = tr.status === "infra_error"
    ? { icon: <NotScored size={26} />, text: "Not scored", note: "The trial hit an infrastructure problem, so it doesn't count toward pass rates." }
    : tr.passed
      ? { icon: <Tick size={26} />, text: "Passed", note: null }
      : { icon: <Cross size={26} />, text: "Failed", note: tr.status === "agent_fault" ? `The agent stopped with ${tr.exception_type}.` : null };

  const judge = tr.judge;
  return (
    <>
      <div className="page-head">
        <nav className="crumbs" aria-label="Breadcrumb">
          <a href={href.run(suite, run.run_id)}>{run.job_name}</a><span aria-hidden="true">/</span>
          <a href={href.task(suite, tr.task_name)}>{taskSlug(tr.task_name)}</a><span aria-hidden="true">/</span>
          <span>{tr.agent_label}</span>
        </nav>
        <h1 style={{ fontSize: "var(--t-2xl)", display: "flex", alignItems: "center", gap: 10 }}>
          {verdict.icon}{verdict.text}
          {tr.reward != null && <span className="secondary" style={{ fontWeight: 400, fontSize: "var(--t-lg)" }}>reward {tr.reward.toFixed(2)}, needs {tr.pass_threshold}</span>}
        </h1>
        {verdict.note && <p className="secondary">{verdict.note}</p>}
        <dl className="kv">
          <dt>Task</dt><dd><a className="id" href={href.task(suite, tr.task_name)}>{tr.task_name}</a></dd>
          <dt>Agent</dt><dd>{tr.agent_label}{tr.model ? <> using <code>{tr.model}</code></> : null}</dd>
          <dt>Trial</dt><dd><code>{tr.trial_name}</code></dd>
          <dt>Agent time</dt><dd>{secs(tr.agent_sec)}</dd>
          <dt>Tokens</dt><dd>{compact(tr.input_tokens)} in, {compact(tr.output_tokens)} out</dd>
          <dt>Agent cost</dt><dd>{tr.cost_estimated && tr.cost_usd != null ? "about " : ""}{money(tr.cost_usd)}</dd>
          {tr.judge_cost_usd != null && <><dt>Judge cost</dt><dd>{money(tr.judge_cost_usd)} ({tr.judge_model})</dd></>}
        </dl>
      </div>

      {tr.exception_type && (
        <Section id="exc" title="Error">
          <pre className="log">{tr.exception_type}{tr.exception_message ? `: ${tr.exception_message}` : ""}</pre>
        </Section>
      )}

      {judge && (
        <Section
          id="judge"
          title="Rubric verdicts"
          note={judge.mode === "mock" ? "Mock judge (keyword heuristics), not a real grade." : `Judged by ${judge.model ?? "a model"} via ${judge.provider}; majority of votes per criterion.`}
        >
          <div className="table-wrap">
            <table>
              <thead><tr><th>Criterion</th><th>Verdict</th><th className="r">Votes</th><th className="r">Weight</th><th>Reason</th></tr></thead>
              <tbody>
                {judge.criteria.map((c) => (
                  <tr key={c.id}>
                    <td><code>{c.id}</code>{judge.failed_required?.includes(c.id) && <div className="error" style={{ fontSize: "var(--t-xs)" }}>required, so reward is 0</div>}</td>
                    <td style={{ whiteSpace: "nowrap" }}>{c.pass ? <><Tick size={12} /> pass</> : <><Cross size={12} /> fail</>}</td>
                    <td className="r num">{c.votes ? `${c.votes_for}/${c.votes}` : <span className="muted">rule</span>}</td>
                    <td className="r num">{c.weight}</td>
                    <td className="secondary">{c.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {!judge && tr.failed_checks.length > 0 && (
        <Section id="checks" title="Failed checks">
          <ul className="problems">{tr.failed_checks.map((c) => <li key={c}><Cross size={13} /><code>{c}</code></li>)}</ul>
        </Section>
      )}

      {t.data.verifier_stdout && (
        <Section id="stdout" title="Verifier output">
          <pre className="log">{t.data.verifier_stdout}</pre>
        </Section>
      )}

      <Section id="files" title="Trial files" note={t.data.logs_available ? "Agent logs, trajectory and verifier files from the job folder." : "The job folder isn't on this machine, so logs aren't available."}>
        {t.data.files.length > 0 && (
          <div className="files" role="group" aria-label="Files">
            {t.data.files.map((x) => (
              <button key={x.path} aria-pressed={file === x.path} onClick={() => setFile(file === x.path ? null : x.path)}>
                {x.path} <span className="muted">{compact(x.size)}B</span>
              </button>
            ))}
          </div>
        )}
        {file && (f.error ? <p className="error">{f.error.message}</p>
          : !f.data ? <Loading />
          : <pre className={`log${f.loading ? " loading-hold" : ""}`}>{f.data.text}{f.data.truncated ? "\n… (truncated at 256 KB)" : ""}</pre>)}
      </Section>
    </>
  );
}
