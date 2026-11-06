import { useState } from "react";
import { useWidth } from "./LineChart";

export interface ScatterPoint {
  key: string;
  label: string;
  x: number;        // e.g. cost per task (USD)
  y: number;        // pass rate 0..1
  detail: string[]; // extra tooltip lines
  onOpen?: () => void;
}

interface Props {
  points: ScatterPoint[];
  xFormat: (v: number) => string;
  xTitle: string;
  ariaLabel: string;
  height?: number;
}

const M = { top: 30, bottom: 46, left: 46, right: 24 };

/** Round axis: a 1/2/5 step that gives 4-6 ticks covering v. */
function niceTicks(v: number): number[] {
  if (v <= 0) return [0, 0.25, 0.5, 0.75, 1];
  const raw = v / 5;
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 5, 10].map((m) => m * p).find((s) => s >= raw) ?? 10 * p;
  const n = Math.ceil(v / step);
  return Array.from({ length: n + 1 }, (_, i) => +(i * step).toPrecision(12));
}

/**
 * One color for every point (identity comes from the direct label, not hue),
 * so any number of models stays readable; 24px hit targets; keyboard focusable.
 */
export function Scatter({ points, xFormat, xTitle, ariaLabel, height = 340 }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<string | null>(null);
  const ticks = niceTicks(Math.max(...points.map((p) => p.x), 0) * 1.08);
  const xMax = ticks[ticks.length - 1];
  const plotW = Math.max(80, width - M.left - M.right);
  const plotH = height - M.top - M.bottom;
  const sx = (v: number) => M.left + (v / xMax) * plotW;
  const sy = (v: number) => M.top + (1 - v) * plotH;
  const h = points.find((p) => p.key === hover);

  // Greedy label placement: right of the point, else left, else nudged up/down with a leader.
  type Box = { x0: number; x1: number; y0: number; y1: number };
  const boxes: Box[] = points.map((p) => ({ x0: sx(p.x) - 7, x1: sx(p.x) + 7, y0: sy(p.y) - 7, y1: sy(p.y) + 7 }));
  const hit = (b: Box) => boxes.some((o) => b.x0 < o.x1 && b.x1 > o.x0 && b.y0 < o.y1 && b.y1 > o.y0);
  const placed = [...points].sort((a, b) => b.y - a.y || a.x - b.x).map((p) => {
    const cx = sx(p.x), cy = sy(p.y);
    const w = p.label.length * 6.9 + 4;
    const tries: [number, number, "start" | "end"][] = [];
    for (const dy of [0, -16, 16, -32, 32]) {
      tries.push([cx + 11, cy + dy, "start"], [cx - 11, cy + dy, "end"]);
    }
    for (const [lx, ly, anchor] of tries) {
      const b = { x0: anchor === "start" ? lx : lx - w, x1: anchor === "start" ? lx + w : lx, y0: ly - 8, y1: ly + 8 };
      const fits = b.x0 >= 0 && b.x1 <= width && b.y0 >= 0 && b.y1 <= height;
      if (fits && !hit(b)) { boxes.push(b); return { p, cx, cy, lx, ly, anchor }; }
    }
    return { p, cx, cy, lx: cx + 11, ly: cy, anchor: "start" as const };
  });

  return (
    <div className="chart" ref={ref}>
      <svg width={width} height={height} role="img" aria-label={ariaLabel}>
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line className={t === 0 ? "baseline" : "grid"} x1={M.left} x2={M.left + plotW} y1={sy(t)} y2={sy(t)} />
            <text x={M.left - 8} y={sy(t)} dy="0.32em" textAnchor="end" className="num">{Math.round(t * 100)}%</text>
          </g>
        ))}
        {ticks.map((t, i) => (
          <text key={i} x={sx(t)} y={M.top + plotH + 18} textAnchor={i === 0 ? "start" : i === ticks.length - 1 ? "end" : "middle"} className="num">{xFormat(t)}</text>
        ))}
        <text x={M.left + plotW} y={height - 6} textAnchor="end">{xTitle}</text>
        <text x={M.left - 38} y={12} textAnchor="start">Pass rate</text>
        {placed.map(({ p, cx, cy, lx, ly, anchor }) => {
          const active = hover === p.key;
          const leader = Math.abs(ly - cy) > 2;
          return (
            <g
              key={p.key}
              tabIndex={0}
              role={p.onOpen ? "link" : undefined}
              aria-label={`${p.label}: ${Math.round(p.y * 100)}% pass rate, ${xFormat(p.x)} ${xTitle.toLowerCase()}`}
              onPointerEnter={() => setHover(p.key)}
              onPointerLeave={() => setHover(null)}
              onFocus={() => setHover(p.key)}
              onBlur={() => setHover(null)}
              onClick={p.onOpen}
              onKeyDown={(e) => { if (e.key === "Enter") p.onOpen?.(); }}
              style={{ cursor: p.onOpen ? "pointer" : "default", outline: "none" }}
            >
              <circle cx={cx} cy={cy} r={13} fill="transparent" />
              {leader && <line x1={cx + (anchor === "start" ? 5 : -5)} y1={cy} x2={lx + (anchor === "start" ? -3 : 3)} y2={ly} stroke="var(--axis)" strokeWidth={1} />}
              <circle cx={cx} cy={cy} r={active ? 6.5 : 5} fill="var(--s1)" stroke="var(--panel)" strokeWidth={2} />
              <text className="end-label" x={lx} y={ly} dy="0.32em" textAnchor={anchor} style={{ fill: active ? "var(--ink)" : undefined }}>
                {p.label}
              </text>
            </g>
          );
        })}
      </svg>
      {h && (
        <div className="tooltip" style={{ top: Math.max(0, sy(h.y) - 20), ...(sx(h.x) > width / 2 ? { right: width - sx(h.x) + 16 } : { left: sx(h.x) + 16 }) }}>
          <div className="tt-title">{h.label}</div>
          <div><b className="num">{Math.round(h.y * 100)}%</b> <span className="muted">pass rate</span></div>
          <div><b className="num">{xFormat(h.x)}</b> <span className="muted">{xTitle.toLowerCase()}</span></div>
          {h.detail.map((d) => <div key={d} className="muted">{d}</div>)}
        </div>
      )}
    </div>
  );
}
