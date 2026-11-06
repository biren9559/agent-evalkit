# Dashboard UI

React + TypeScript + Vite. The charts are hand-built SVG with no chart library.

The built files are committed to `evalkit/dashboard/static/`, so `pip install` users don't need Node.

## Develop

```bash
evalkit dashboard            # API on :8765 (in a project with results)
cd dashboard
npm ci
npm run dev                  # UI on :5173, proxies /api to :8765
```

## Build

```bash
npm run build                # type-checks, then writes ../evalkit/dashboard/static
```

Commit the rebuilt `static/` folder along with your source changes. CI rebuilds it and fails if the committed copy is stale.

## Layout

| Path | Contents |
|---|---|
| `src/api.ts` | Response types (mirror `docs/DASHBOARD_API.md`) and the fetch hook |
| `src/router.ts` | Hash routes |
| `src/pages/` | Overview, Runs and RunPage, Models, Tasks and TaskPage, TrialPage |
| `src/components/` | MarkingSheet (task × agent grid of attempts), LineChart, Scatter, AgentTable |
| `src/theme.css` | Tokens and styles; light and dark both defined explicitly |

**Agent colours** come from the validated 8-slot categorical palette. Each agent gets a slot by its first appearance in the suite's history, so a colour never changes when agents are added or filtered.
