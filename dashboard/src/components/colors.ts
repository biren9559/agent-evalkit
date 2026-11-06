import type { HistoryPoint } from "../api";

const SLOTS = 8;

/**
 * Color follows the agent, never its rank: labels get slots in order of first
 * appearance across the suite's history (oldest run first), so adding or
 * filtering agents never repaints the others. Past 8 agents, the rest share a
 * neutral "other" ink rather than a generated hue.
 */
export function agentColors(history: HistoryPoint[] | null, extra: string[] = []): Map<string, string> {
  const order: string[] = [];
  for (const p of history ?? []) {
    for (const label of Object.keys(p.agents).sort()) if (!order.includes(label)) order.push(label);
  }
  for (const label of [...extra].sort()) if (!order.includes(label)) order.push(label);
  const m = new Map<string, string>();
  order.forEach((label, i) => m.set(label, i < SLOTS ? `var(--s${i + 1})` : "var(--ink-3)"));
  return m;
}

export const colorOf = (m: Map<string, string>, label: string) => m.get(label) ?? "var(--ink-3)";
