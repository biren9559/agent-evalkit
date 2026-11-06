import { useEffect, useState } from "react";
import type { SuiteInfo } from "./api";
import { useApi } from "./api";
import { Loading, Problem } from "./components/common";
import { href, useRoute } from "./router";
import { Models } from "./pages/Models";
import { Overview } from "./pages/Overview";
import { RunPage, Runs } from "./pages/Runs";
import { TaskPage, Tasks } from "./pages/Tasks";
import { TrialPage } from "./pages/Trial";

type Theme = "system" | "light" | "dark";

function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(() => {
    try { return (localStorage.getItem("evalkit-theme") as Theme) || "system"; } catch { return "system"; }
  });
  useEffect(() => {
    const el = document.documentElement;
    if (theme === "system") el.removeAttribute("data-theme"); else el.setAttribute("data-theme", theme);
    try { localStorage.setItem("evalkit-theme", theme); } catch { /* private mode */ }
  }, [theme]);
  const next = () => setTheme((t) => (t === "system" ? "dark" : t === "dark" ? "light" : "system"));
  return [theme, next];
}

export function App() {
  const route = useRoute();
  const suites = useApi<{ suites: SuiteInfo[]; project: string }>("/api/suites");
  const [theme, cycleTheme] = useTheme();

  const list = suites.data?.suites ?? [];
  const suite = route.suite ?? list[0]?.suite ?? null;

  useEffect(() => {
    if (!route.suite && list.length) window.location.replace(href.overview(list[0].suite));
  }, [route.suite, list]);

  useEffect(() => {
    document.title = suite ? `${suite} · agent evals` : "Agent evals";
  }, [suite]);

  const nav = suite ? [
    { key: "overview", label: "Overview", to: href.overview(suite), on: route.page === "overview" },
    { key: "runs", label: "Runs", to: href.runs(suite), on: route.page === "runs" || route.page === "run" },
    { key: "models", label: "Models", to: href.models(suite), on: route.page === "models" },
    { key: "tasks", label: "Tasks", to: href.tasks(suite), on: route.page === "tasks" || route.page === "task" || route.page === "trial" },
  ] : [];

  let body: React.ReactNode;
  if (suites.error) body = <Problem error={suites.error} />;
  else if (!suites.data) body = <Loading />;
  else if (!suite) body = <Problem error={{ status: 404, message: "no results yet", name: "" } as never} />;
  else {
    const p = route.params;
    switch (route.page) {
      case "runs": body = <Runs suite={suite} />; break;
      case "run": body = <RunPage key={p[0]} suite={suite} runRef={p[0]} />; break;
      case "models": body = <Models suite={suite} runRef={route.query.get("run")} />; break;
      case "tasks": body = <Tasks suite={suite} />; break;
      case "task": body = <TaskPage key={p.join("/")} suite={suite} name={p.join("/")} />; break;
      case "trial": body = <TrialPage key={p.join("/")} suite={suite} runRef={p[0]} trialRef={p[1]} />; break;
      default: body = <Overview key={suite} suite={suite} />;
    }
  }

  return (
    <>
      <a className="visually-hidden skip-link" href="#main">Skip to content</a>
      <header className="topbar">
        <a className="brand" href={suite ? href.overview(suite) : "#/"}>
          <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
            <rect x="1" y="1" width="18" height="18" rx="4" fill="none" stroke="var(--ink)" strokeWidth="1.6" />
            <path d="M5.5 10.4l2.8 2.8 6-6.4" fill="none" stroke="var(--good)" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          {suites.data?.project ?? "Agent evals"}
        </a>
        <nav className="nav" aria-label="Sections">
          {nav.map((n) => <a key={n.key} href={n.to} aria-current={n.on ? "page" : undefined}>{n.label}</a>)}
        </nav>
        <div className="topbar-end">
          {list.length > 0 && (
            <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: "var(--t-sm)" }}>
              <span className="muted">Suite</span>
              <select value={suite ?? ""} onChange={(e) => { window.location.hash = href.overview(e.target.value); }}>
                {list.map((s) => <option key={s.suite} value={s.suite}>{s.suite} ({s.runs} {s.runs === 1 ? "run" : "runs"})</option>)}
              </select>
            </label>
          )}
          <button className="icon-btn" onClick={cycleTheme} aria-label={`Theme: ${theme}. Change theme`} title={`Theme: ${theme}`}>
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
              {theme === "dark"
                ? <path d="M13.5 9.8A5.8 5.8 0 0 1 6.2 2.5a5.8 5.8 0 1 0 7.3 7.3z" fill="var(--ink)" />
                : theme === "light"
                  ? <g stroke="var(--ink)" strokeWidth="1.5" strokeLinecap="round"><circle cx="8" cy="8" r="3" fill="none" /><path d="M8 1.2v1.6M8 13.2v1.6M1.2 8h1.6M13.2 8h1.6M3.2 3.2l1.1 1.1M11.7 11.7l1.1 1.1M3.2 12.8l1.1-1.1M11.7 4.3l1.1-1.1" /></g>
                  : <g><circle cx="8" cy="8" r="6" fill="none" stroke="var(--ink)" strokeWidth="1.5" /><path d="M8 2a6 6 0 0 1 0 12z" fill="var(--ink)" /></g>}
            </svg>
          </button>
        </div>
      </header>
      <main id="main">{body}</main>
    </>
  );
}
