export const pct = (x: number | null | undefined, digits = 0) =>
  x == null ? "–" : `${(x * 100).toFixed(digits)}%`;

export function money(x: number | null | undefined): string {
  if (x == null) return "–";
  if (x === 0) return "$0";
  if (x < 0.01) return `$${x.toFixed(4)}`;
  if (x < 100) return `$${x.toFixed(2)}`;
  return `$${Math.round(x).toLocaleString()}`;
}

export function compact(n: number | null | undefined): string {
  if (n == null) return "–";
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)}B`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(n >= 1e4 ? 0 : 1)}K`;
  return String(n);
}

export function secs(x: number | null | undefined): string {
  if (x == null) return "–";
  if (x < 90) return `${Math.round(x)}s`;
  return `${Math.round(x / 60)} min`;
}

/** Signed percentage-point change, e.g. "+6 pts". */
export function pts(before: number | null | undefined, after: number | null | undefined): { text: string; dir: "up" | "down" | "flat" } | null {
  if (before == null || after == null) return null;
  const d = Math.round((after - before) * 100);
  if (d === 0) return { text: "no change", dir: "flat" };
  return { text: `${d > 0 ? "+" : "−"}${Math.abs(d)} pts`, dir: d > 0 ? "up" : "down" };
}

const dateFmt = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" });
const dateTimeFmt = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

function parse(iso: string): Date {
  // Harbor writes naive UTC timestamps; treat a missing offset as UTC.
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "Z");
}
export const day = (iso: string | null) => (iso ? dateFmt.format(parse(iso)) : "–");
export const when = (iso: string | null) => (iso ? dateTimeFmt.format(parse(iso)) : "–");

export function ago(iso: string | null): string {
  if (!iso) return "–";
  const s = (Date.now() - parse(iso).getTime()) / 1000;
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400 * 1.5) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}

export const sha = (s: string | null) => (s ? s.slice(0, 7) : "–");

/** Task names are namespaced (evalkit/foo); the slug reads better in tight spots. */
export const taskSlug = (name: string) => name.split("/").pop() || name;

export const plural = (n: number, one: string, many = one + "s") => `${n} ${n === 1 ? one : many}`;
