import { useEffect, useState } from "react";

/**
 * Hash routes (the server needs no rewrite rules):
 *   #/<suite>                       overview
 *   #/<suite>/runs                  run list
 *   #/<suite>/runs/<run>            one run
 *   #/<suite>/models[?run=<run>]    model comparison
 *   #/<suite>/tasks                 task list
 *   #/<suite>/tasks/<task name>     one task
 *   #/<suite>/trials/<run>/<trial>  one trial
 */
export interface Route {
  suite: string | null;
  page: "overview" | "runs" | "run" | "models" | "tasks" | "task" | "trial";
  params: string[];
  query: URLSearchParams;
}

export function parseHash(hash: string): Route {
  const raw = hash.replace(/^#\/?/, "");
  const [pathPart, queryPart = ""] = raw.split("?");
  const parts = pathPart.split("/").filter(Boolean).map(decodeURIComponent);
  const query = new URLSearchParams(queryPart);
  const [suite = null, section, ...rest] = parts;
  let page: Route["page"] = "overview";
  if (section === "runs") page = rest.length ? "run" : "runs";
  else if (section === "models") page = "models";
  else if (section === "tasks") page = rest.length ? "task" : "tasks";
  else if (section === "trials") page = "trial";
  return { suite, page, params: rest, query };
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const on = () => { setRoute(parseHash(window.location.hash)); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

const e = encodeURIComponent;
export const href = {
  overview: (s: string) => `#/${e(s)}`,
  runs: (s: string) => `#/${e(s)}/runs`,
  run: (s: string, run: string) => `#/${e(s)}/runs/${e(run)}`,
  models: (s: string, run?: string) => `#/${e(s)}/models${run ? `?run=${e(run)}` : ""}`,
  tasks: (s: string) => `#/${e(s)}/tasks`,
  task: (s: string, task: string) => `#/${e(s)}/tasks/${e(task)}`,
  trial: (s: string, run: string, trial: string) => `#/${e(s)}/trials/${e(run)}/${e(trial)}`,
};
