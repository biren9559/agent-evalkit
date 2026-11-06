import { useLayoutEffect, useMemo, useRef, useState } from "react";

export interface LineSeries {
  key: string;
  label: string;
  color: string;
  values: (number | null)[];
}

interface Props {
  xLabels: string[];          // axis tick text per x position
  xTitles?: string[];         // tooltip title per x position
  series: LineSeries[];
  height?: number;
  yFormat?: (v: number) => string;
  ariaLabel: string;
  onSelect?: (index: number) => void;   // click / Enter on an x position
}

const M = { top: 12, bottom: 28, left: 42 };

function useWidth<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(640);
  useLayoutEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.floor(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

/** Pass-rate style line chart: 0..1 y-scale, crosshair + one tooltip for every series. */
export function LineChart({ xLabels, xTitles, series, height = 260, yFormat = (v) => `${Math.round(v * 100)}%`, ariaLabel, onSelect }: Props) {
  const [wrapRef, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const n = xLabels.length;

  // Direct end-labels for <= 4 series, only when they don't collide.
  const endLabels = useMemo(() => {
    if (series.length > 4) return null;
    const ends = series
      .map((s) => {
        let i = s.values.length - 1;
        while (i >= 0 && s.values[i] == null) i--;
        return i >= 0 ? { s, i, v: s.values[i] as number } : null;
      })
      .filter(Boolean) as { s: LineSeries; i: number; v: number }[];
    return ends;
  }, [series]);

  const right = endLabels && endLabels.length ? 150 : 18;
  const plotW = Math.max(60, width - M.left - right);
  const plotH = height - M.top - M.bottom;
  const x = (i: number) => M.left + (n <= 1 ? plotW / 2 : (i / (n - 1)) * plotW);
  const y = (v: number) => M.top + (1 - v) * plotH;

  const labelYs = useMemo(() => {
    if (!endLabels) return null;
    const ys = endLabels.map((e) => y(e.v)).sort((a, b) => a - b);
    for (let k = 1; k < ys.length; k++) if (ys[k] - ys[k - 1] < 14) return null; // collide -> legend only
    return true;
  }, [endLabels, plotH]); // eslint-disable-line react-hooks/exhaustive-deps

  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(plotW / 70))));

  function pathFor(vals: (number | null)[]) {
    let d = "";
    let pen = false;
    vals.forEach((v, i) => {
      if (v == null) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    return d;
  }

  function onMove(e: React.PointerEvent<SVGRectElement>) {
    const box = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
    const px = e.clientX - box.left;
    const i = n <= 1 ? 0 : Math.round(((px - M.left) / plotW) * (n - 1));
    setHover(Math.min(n - 1, Math.max(0, i)));
  }

  function onKey(e: React.KeyboardEvent) {
    if (!n) return;
    if (e.key === "ArrowRight") { setHover((h) => Math.min(n - 1, (h ?? -1) + 1)); e.preventDefault(); }
    else if (e.key === "ArrowLeft") { setHover((h) => Math.max(0, (h ?? n) - 1)); e.preventDefault(); }
    else if (e.key === "Escape") setHover(null);
    else if (e.key === "Enter" && hover != null && onSelect) onSelect(hover);
  }

  const rows = hover == null ? [] : series
    .map((s) => ({ s, v: s.values[hover] }))
    .filter((r) => r.v != null)
    .sort((a, b) => (b.v as number) - (a.v as number));
  const tipLeft = hover != null && x(hover) > width / 2;

  return (
    <div className="chart" ref={wrapRef}>
      {series.length > 1 && (
        <ul className="legend" aria-label="Series">
          {series.map((s) => (
            <li key={s.key}><span className="key" style={{ background: s.color }} />{s.label}</li>
          ))}
        </ul>
      )}
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={`${ariaLabel}. Use left and right arrow keys to read values.`}
        tabIndex={0}
        onKeyDown={onKey}
        onBlur={() => setHover(null)}
      >
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line className={t === 0 ? "baseline" : "grid"} x1={M.left} x2={M.left + plotW} y1={y(t)} y2={y(t)} />
            <text x={M.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="num">{yFormat(t)}</text>
          </g>
        ))}
        {xLabels.map((l, i) =>
          i % every === 0 || i === n - 1 ? (
            <text key={i} x={x(i)} y={height - 8} textAnchor={i === n - 1 && n > 1 ? "end" : i === 0 && n > 1 ? "start" : "middle"}>{l}</text>
          ) : null,
        )}
        {hover != null && <line className="crosshair" x1={x(hover)} x2={x(hover)} y1={M.top} y2={M.top + plotH} />}
        {series.map((s) => (
          <path key={s.key} d={pathFor(s.values)} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        ))}
        {/* single-point segments still need a visible mark */}
        {series.map((s) =>
          s.values.map((v, i) =>
            v != null && s.values[i - 1] == null && s.values[i + 1] == null ? (
              <circle key={`${s.key}-${i}`} cx={x(i)} cy={y(v)} r={3} fill={s.color} />
            ) : null,
          ),
        )}
        {endLabels && endLabels.map(({ s, i, v }) => (
          <g key={s.key}>
            <circle cx={x(i)} cy={y(v)} r={4} fill={s.color} stroke="var(--panel)" strokeWidth={2} />
            {labelYs && (
              <text className="end-label" x={x(i) + 10} y={y(v)} dy="0.32em">
                {s.label.length > 18 ? s.label.slice(0, 17) + "…" : s.label} {yFormat(v)}
              </text>
            )}
          </g>
        ))}
        {hover != null && rows.map(({ s, v }) => (
          <circle key={s.key} cx={x(hover)} cy={y(v as number)} r={4.5} fill={s.color} stroke="var(--panel)" strokeWidth={2} />
        ))}
        <rect
          x={M.left - 10} y={M.top} width={plotW + 20} height={plotH} fill="transparent"
          style={{ cursor: onSelect ? "pointer" : "crosshair" }}
          onPointerMove={onMove}
          onPointerLeave={() => setHover(null)}
          onClick={() => hover != null && onSelect?.(hover)}
        />
      </svg>
      {hover != null && rows.length > 0 && (
        <div
          className="tooltip"
          style={{ top: (series.length > 1 ? 34 : 0) + M.top, ...(tipLeft ? { right: width - x(hover) + 14 } : { left: x(hover) + 14 }) }}
        >
          <div className="tt-title">{xTitles?.[hover] ?? xLabels[hover]}</div>
          {rows.map(({ s, v }) => (
            <div className="tt-row" key={s.key}>
              <span className="key" style={{ background: s.color, margin: 0 }} />
              <b>{yFormat(v as number)}</b>
              <span>{s.label}</span>
            </div>
          ))}
          {onSelect && <div className="tt-title" style={{ margin: "6px 0 0" }}>Click to open this run</div>}
        </div>
      )}
    </div>
  );
}

export { useWidth };
