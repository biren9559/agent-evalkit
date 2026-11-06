import type { Attempt } from "../api";

/** Pass / fail / not-scored marks. Shape carries the meaning; color reinforces it. */
export function Tick({ size = 14 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden="true">
      <path d="M3 8.6l3.2 3.2L13 4.6" fill="none" stroke="var(--good)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Cross({ size = 14 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden="true">
      <path d="M4.2 4.2l7.6 7.6M11.8 4.2l-7.6 7.6" fill="none" stroke="var(--bad)" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  );
}

export function NotScored({ size = 14 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden="true">
      <circle cx="8" cy="8" r="5.2" fill="none" stroke="var(--idle)" strokeWidth="1.8" />
      <path d="M4.6 11.4l6.8-6.8" stroke="var(--idle)" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

export function Warn({ size = 14 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden="true">
      <path d="M8 2.2l6.4 11.3H1.6z" fill="var(--warn)" />
      <path d="M8 6.4v3.4" stroke="#14181f" strokeWidth="1.6" strokeLinecap="round" />
      <circle cx="8" cy="11.6" r="0.95" fill="#14181f" />
    </svg>
  );
}

export function attemptWord(a: Attempt): string {
  if (a.status === "infra_error") return `not scored (${a.exception_type ?? "infrastructure error"})`;
  if (a.passed) return "passed";
  if (a.status === "agent_fault") return `failed (${a.exception_type})`;
  return a.reward != null ? `failed, reward ${a.reward.toFixed(2)}` : "failed";
}

export function AttemptMark({ a, size = 14 }: { a: Attempt; size?: number }) {
  if (a.status === "infra_error") return <NotScored size={size} />;
  return a.passed ? <Tick size={size} /> : <Cross size={size} />;
}
