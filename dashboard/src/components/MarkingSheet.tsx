import type { Cell, Change } from "../api";
import { pct, taskSlug } from "../format";
import { href } from "../router";
import { colorOf } from "./colors";
import { AttemptMark, attemptWord } from "./marks";

const CATEGORY_ORDER = ["regression", "capability", "adversarial"];
const CATEGORY_NOTE: Record<string, string> = {
  regression: "Regression: failures seen before; every attempt must pass",
  capability: "Capability",
  adversarial: "Adversarial: injection, unsafe shortcuts, policy pressure",
};

/**
 * The marking sheet: one row per task, one column per agent, one mark per attempt.
 * A row of ticks is a reliable pass; mixed marks are a flaky task; a struck circle
 * is an attempt that couldn't be scored (infrastructure, not the agent).
 */
export function MarkingSheet({
  suite, runId, cells, agentOrder, colors, changes,
}: {
  suite: string; runId: string; cells: Cell[]; agentOrder: string[]; colors: Map<string, string>; changes: Change[];
}) {
  const byTask = new Map<string, Map<string, Cell>>();
  const catOf = new Map<string, string>();
  for (const c of cells) {
    if (!byTask.has(c.task_name)) byTask.set(c.task_name, new Map());
    byTask.get(c.task_name)!.set(c.agent_label, c);
    catOf.set(c.task_name, c.category);
  }
  const changeOf = new Map(changes.map((ch) => [`${ch.task_name}|${ch.agent_label}`, ch]));
  const cats = [...new Set(catOf.values())].sort((a, b) => {
    const ia = CATEGORY_ORDER.indexOf(a), ib = CATEGORY_ORDER.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b);
  });

  return (
    <div className="table-wrap">
      <table className="sheet">
        <thead>
          <tr>
            <th scope="col" style={{ verticalAlign: "bottom" }}>Task</th>
            {agentOrder.map((a) => (
              <th scope="col" key={a} className="agent-col">
                <span className="key" style={{ background: colorOf(colors, a) }} />
                <span>{a}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {cats.map((cat) => {
            const tasks = [...byTask.keys()].filter((t) => catOf.get(t) === cat).sort();
            return [
              <tr className="cat-row" key={`cat-${cat}`}>
                <td colSpan={agentOrder.length + 1}>{CATEGORY_NOTE[cat] ?? cat}</td>
              </tr>,
              ...tasks.map((task) => {
                const row = byTask.get(task)!;
                const any = [...row.values()][0];
                return (
                  <tr key={task}>
                    <th scope="row" style={{ fontWeight: 400, color: "inherit", borderBottom: "1px solid var(--hair)" }}>
                      <a className="task-name" href={href.task(suite, task)}>{taskSlug(task)}</a>
                      <div className="task-meta">{any?.verifier_kind === "judge" ? "rubric judge" : "unit tests"}</div>
                    </th>
                    {agentOrder.map((agent) => {
                      const c = row.get(agent);
                      if (!c) return <td key={agent} className="muted">–</td>;
                      const ch = changeOf.get(`${task}|${agent}`);
                      const worse = ch && (ch.kind === "newly_failing" || ch.kind === "worse");
                      const better = ch && (ch.kind === "fixed" || ch.kind === "better");
                      return (
                        <td key={agent}>
                          <div className="marks">
                            {c.attempt_list.map((at, i) => (
                              <a
                                key={at.trial_id}
                                className="mark"
                                href={href.trial(suite, runId, at.trial_id)}
                                aria-label={`${taskSlug(task)}, ${agent}, attempt ${i + 1}: ${attemptWord(at)}`}
                                title={`Attempt ${i + 1}: ${attemptWord(at)}`}
                              >
                                <AttemptMark a={at} />
                              </a>
                            ))}
                          </div>
                          <div className={`cell-foot num${worse ? " worse" : better ? " better" : ""}`}>
                            {c.scored ? `${c.passes}/${c.scored}` : "not scored"}
                            {ch && ch.before != null && (worse || better) ? `, was ${pct(ch.before)}` : ""}
                            {ch?.kind === "new" ? ", new" : ""}
                          </div>
                        </td>
                      );
                    })}
                  </tr>
                );
              }),
            ];
          })}
        </tbody>
      </table>
    </div>
  );
}
