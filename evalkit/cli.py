"""evalkit command line.

    evalkit list [--suite S]                 show tasks (and which a suite selects)
    evalkit validate [GLOB...] [--oracle]    task-quality checks
    evalkit run SUITE [--gate]               run a suite through Harbor, ingest, report
    evalkit models [WORDS]                   search OpenRouter models and prices
    evalkit ingest JOB_DIR [--suite S]       load an existing Harbor job folder
    evalkit report [RUN] [--suite S]         markdown report (RUN = id, job name or 'latest')
    evalkit runs [--suite S]                 pass-rate history per agent
    evalkit dashboard [--port 8765]          web dashboard over the results store
    evalkit baseline set RUN | show SUITE    pin the comparison point for a suite
    evalkit gate [RUN] [--suite S]           exit 1 if the run regresses vs baseline
    evalkit new-task CATEGORY/SLUG [--kind tests|judge]
    evalkit sync-judge [--check]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .analysis import agent_summaries, task_stats
from .compare import compare, gate, load_baseline, make_baseline, save_baseline
from .config import EvalkitError, Project, load_project
from .ingest import connect, ingest_job, load_trials, resolve_run
from .models import check_suite_models, load_catalog, require_catalog, search
from .report import render
from .runner import run_job
from .scaffold import new_task, sync_judge
from .suites import Suite, load_suite
from .tasks import discover, select
from .validate import oracle_check, static_checks


# ----------------------------------------------------------------- helpers

def _suite_tasks(project: Project, suite: Suite, extra_include: list[str] | None = None):
    include = suite.include + (extra_include or [])
    return select(discover(project), suite.categories, suite.tags, include, suite.exclude)


def _analyze(project: Project, run_ref: str, suite_name: str | None, baseline_ref: str | None = "auto"):
    conn = connect(project.db_path)
    run = resolve_run(conn, run_ref, suite_name)
    trials = load_trials(conn, run["run_id"])
    stats = task_stats(trials)
    summaries = agent_summaries(trials, stats)
    baseline = load_baseline(project, run["suite"], baseline_ref)
    if baseline and baseline.get("run_id") == run["run_id"]:
        baseline_for_cmp = None  # comparing a run with itself says nothing
    else:
        baseline_for_cmp = baseline
    cmp = compare(baseline_for_cmp, summaries, stats)
    return run, trials, stats, summaries, baseline_for_cmp, cmp


def _emit_report(project: Project, run, text: str, out: str | None) -> None:
    job_dir = project.root / run["job_dir"]
    if job_dir.is_dir():
        (job_dir / "report.md").write_text(text)
    if out:
        Path(out).write_text(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write(text + "\n")
    print(text)


def _gate_suite(project: Project, run) -> Suite:
    if run["suite"]:
        try:
            return load_suite(project, run["suite"])
        except EvalkitError:
            pass
    return Suite(name=run["suite"] or "adhoc")


# ----------------------------------------------------------------- commands

def cmd_list(project: Project, a) -> int:
    tasks = discover(project)
    chosen = {t.rel_path for t in _suite_tasks(project, load_suite(project, a.suite))} if a.suite else None
    print(f"{'':2}{'task':<38}{'category':<13}{'verifier':<9}{'pass>=':<7}tags")
    for t in tasks:
        mark = "* " if chosen and t.rel_path in chosen else "  "
        print(f"{mark}{t.name:<38}{t.category:<13}{t.verifier_kind:<9}{t.pass_threshold:<7.2f}{','.join(t.tags)}")
    if chosen is not None:
        print(f"\n* = selected by suite {a.suite} ({len(chosen)} of {len(tasks)})")
    return 0


def cmd_validate(project: Project, a) -> int:
    all_tasks = discover(project)
    tasks = select(all_tasks, include=a.globs or None) if a.globs else all_tasks
    if not tasks:
        raise EvalkitError("no tasks matched")
    rep = static_checks(project, tasks, all_tasks)
    if a.oracle and not rep.errors:
        rep.findings += oracle_check(project, tasks, a.env, a.judge_mode).findings
    elif a.oracle:
        print("skipping oracle run until static errors are fixed", file=sys.stderr)
    for f in rep.findings:
        icon = {"error": "✗", "warning": "!", "info": "✓"}.get(f.level, "-")
        print(f"{icon} {f.task}: {f.message}")
    errors = [f for f in rep.findings if f.level == "error"]
    print(f"\n{len(tasks)} tasks checked · {len(errors)} errors · {sum(f.level == 'warning' for f in rep.findings)} warnings")
    return 1 if errors else 0


def cmd_run(project: Project, a) -> int:
    suite = load_suite(project, a.suite)
    if a.agent:
        suite.agents = [x for x in suite.agents if x.label in a.agent]
        if not suite.agents:
            raise EvalkitError(f"no agent labelled {a.agent} in suite {suite.name}")
    if a.attempts:
        suite.attempts = a.attempts
    if a.env:
        suite.environment = a.env
    tasks = _suite_tasks(project, suite)
    if a.task:
        tasks = select(tasks, include=a.task)
    _preflight_models(project, suite, a.skip_model_check)
    print(f"suite {suite.name}: {len(tasks)} tasks × {len(suite.agents)} agents × {suite.attempts} attempts", file=sys.stderr)
    env = {"JUDGE_MODE": a.judge_mode} if a.judge_mode else None
    job_dir = run_job(project, suite, tasks, a.job_name, extra_env=env, dry_run=a.dry_run)
    if a.dry_run or a.no_ingest:
        return 0
    conn = connect(project.db_path)
    run_id = ingest_job(project, job_dir, conn, suite.name)
    run, trials, stats, summaries, baseline, cmp = _analyze(project, run_id, None)
    violations = gate(suite.gate, summaries, stats, cmp) if a.gate else None
    _emit_report(project, run, render(run, trials, stats, summaries, cmp, baseline, violations), a.out)
    return 1 if violations else 0


def _preflight_models(project: Project, suite: Suite, skip: bool) -> None:
    if skip or not any(x.via == "openrouter" for x in suite.agents):
        return
    if not os.environ.get("OPENROUTER_API_KEY"):
        print("warning: OPENROUTER_API_KEY is not set; agents routed via OpenRouter will fail", file=sys.stderr)
    catalog = load_catalog(project)
    if catalog is None:
        print("warning: couldn't load the OpenRouter model list; model IDs not checked", file=sys.stderr)
        return
    problems = check_suite_models(suite, catalog)
    if problems:
        raise EvalkitError("unknown models (use --skip-model-check to run anyway):\n  " + "\n  ".join(problems))


def cmd_models(project: Project, a) -> int:
    catalog = require_catalog(project, refresh=a.refresh)
    hits = search(catalog, " ".join(a.query))
    if a.json:
        print(json.dumps([{**asdict(m), "prompt_per_m": m.prompt_per_m, "completion_per_m": m.completion_per_m} for m in hits], indent=2))
        return 0
    def per_m(x):
        return "–" if x is None else f"${x:,.2f}"
    print(f"{'model id (use as `model:` in a suite)':<48}{'context':>10}{'in $/M':>10}{'out $/M':>10}")
    for m in hits[: a.limit]:
        ctx = f"{m.context_length:,}" if m.context_length else "–"
        print(f"{m.id[:47]:<48}{ctx:>10}{per_m(m.prompt_per_m):>10}{per_m(m.completion_per_m):>10}")
    more = len(hits) - a.limit
    print(f"\n{len(hits)} match{'es' if len(hits) != 1 else ''}" + (f" (showing {a.limit}; add words to narrow)" if more > 0 else ""))
    return 0


def cmd_dashboard(project: Project, a) -> int:
    from .dashboard.server import serve

    if a.host not in ("127.0.0.1", "localhost", "::1"):
        print(f"warning: serving on {a.host} exposes results and trial logs to your network", file=sys.stderr)
    serve(project, a.host, a.port, quiet=not a.verbose)
    return 0


def cmd_ingest(project: Project, a) -> int:
    conn = connect(project.db_path)
    for d in a.job_dirs:
        run_id = ingest_job(project, Path(d), conn, a.suite)
        n = conn.execute("SELECT COUNT(*) FROM trials WHERE run_id = ?", (run_id,)).fetchone()[0]
        print(f"ingested {d} -> run {run_id} ({n} trials)")
    return 0


def cmd_report(project: Project, a) -> int:
    run, trials, stats, summaries, baseline, cmp = _analyze(project, a.run, a.suite, a.baseline)
    if a.json:
        print(json.dumps({"run": dict(run), "agents": [asdict(s) for s in summaries], "tasks": [asdict(s) for s in stats]}, indent=2))
        return 0
    _emit_report(project, run, render(run, trials, stats, summaries, cmp, baseline), a.out)
    return 0


def cmd_gate(project: Project, a) -> int:
    run, trials, stats, summaries, baseline, cmp = _analyze(project, a.run, a.suite, a.baseline)
    violations = gate(_gate_suite(project, run).gate, summaries, stats, cmp)
    if not baseline:
        print("note: no baseline to compare with; only absolute checks applied", file=sys.stderr)
    if violations:
        print(f"GATE FAIL · {run['job_name']}")
        for v in violations:
            print(f"  - {v}")
        return 1
    print(f"GATE PASS · {run['job_name']}")
    return 0


def cmd_runs(project: Project, a) -> int:
    conn = connect(project.db_path)
    q, args = "SELECT * FROM runs", []
    if a.suite:
        q, args = q + " WHERE suite = ?", [a.suite]
    rows = conn.execute(q + " ORDER BY started_at DESC LIMIT ?", [*args, a.limit]).fetchall()
    if not rows:
        print("no runs ingested yet")
        return 0
    print(f"{'started':<21}{'suite':<10}{'job':<28}{'commit':<11}{'agent':<24}{'pass':>6}{'pass^k':>8}")
    for r in rows:
        trials = load_trials(conn, r["run_id"])
        for s in agent_summaries(trials, task_stats(trials)):
            pr = "–" if s.pass_rate is None else f"{s.pass_rate:.0%}"
            pk = "–" if s.pass_all_rate is None else f"{s.pass_all_rate:.0%}"
            print(f"{(r['started_at'] or '')[:19]:<21}{(r['suite'] or '-'):<10}{r['job_name'][:27]:<28}"
                  f"{(r['git_sha'] or '-')[:10]:<11}{s.agent_label[:23]:<24}{pr:>6}{pk:>8}")
    return 0


def cmd_baseline(project: Project, a) -> int:
    if a.action == "show":
        b = load_baseline(project, a.target)
        if not b:
            print(f"no baseline for suite {a.target}")
            return 1
        print(f"suite {b['suite']} · job {b['job_name']} · commit {(b.get('git_sha') or '-')[:10]} · set {b['created_at']}")
        for label, ag in b["agents"].items():
            print(f"  {label}: pass rate {ag['pass_rate']:.0%} over {len(ag['tasks'])} tasks")
        return 0
    conn = connect(project.db_path)
    run = resolve_run(conn, a.target, a.suite)
    suite = a.suite or run["suite"]
    if not suite:
        raise EvalkitError("this run has no suite; pass --suite")
    trials = load_trials(conn, run["run_id"])
    stats = task_stats(trials)
    p = save_baseline(project, make_baseline(dict(run), suite, agent_summaries(trials, stats), stats))
    print(f"baseline for suite {suite} -> {project.rel(p)} (commit this file)")
    return 0


def cmd_new_task(project: Project, a) -> int:
    dest = new_task(project, a.spec, a.kind, a.author, a.origin or "", a.namespace)
    print(f"created {project.rel(dest)}")
    print("next: fill instruction.md, environment/, tests/, solution/solve.sh, then run:")
    print(f"  evalkit validate '{project.rel(dest)}' --oracle")
    return 0


def cmd_sync_judge(project: Project, a) -> int:
    stale = sync_judge(project, check_only=a.check)
    for p in stale:
        print(("out of date: " if a.check else "updated: ") + project.rel(p))
    if not stale:
        print("all judge copies match shared/judge/judge.py")
    return 1 if (a.check and stale) else 0


# ----------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="evalkit", description="Agent evals on top of Harbor.")
    p.add_argument("--version", action="version", version=f"evalkit {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("list", help="show tasks")
    s.add_argument("--suite")
    s.set_defaults(fn=cmd_list)

    s = sub.add_parser("validate", help="task-quality checks")
    s.add_argument("globs", nargs="*", help="task path globs, e.g. 'tasks/regression/*'")
    s.add_argument("--oracle", action="store_true", help="also run oracle (must pass) and nop (must fail) agents")
    s.add_argument("--env", default="docker", help="harbor environment for --oracle")
    s.add_argument("--judge-mode", choices=["llm", "mock"], help="JUDGE_MODE for rubric tasks during --oracle")
    s.set_defaults(fn=cmd_validate)

    s = sub.add_parser("run", help="run a suite")
    s.add_argument("suite")
    s.add_argument("--agent", action="append", help="only these agent labels (repeatable)")
    s.add_argument("--task", action="append", help="only tasks matching these path globs (repeatable)")
    s.add_argument("--attempts", type=int)
    s.add_argument("--env", help="override environment, e.g. daytona")
    s.add_argument("--job-name")
    s.add_argument("--judge-mode", choices=["llm", "mock"])
    s.add_argument("--gate", action="store_true", help="exit 1 if the run fails the suite's gate")
    s.add_argument("--no-ingest", action="store_true")
    s.add_argument("--dry-run", action="store_true", help="validate the generated Harbor config and stop")
    s.add_argument("--out", help="also write the report to this file")
    s.add_argument("--skip-model-check", action="store_true", help="don't verify OpenRouter model IDs first")
    s.set_defaults(fn=cmd_run)

    s = sub.add_parser("models", help="search OpenRouter models and prices")
    s.add_argument("query", nargs="*", help="words to match, e.g. claude sonnet")
    s.add_argument("--refresh", action="store_true", help="re-download the model list")
    s.add_argument("--limit", type=int, default=40)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_models)

    s = sub.add_parser("dashboard", help="browse results in the web dashboard")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--host", default="127.0.0.1", help="interface to bind (default: this machine only)")
    s.add_argument("--verbose", action="store_true", help="log every request")
    s.set_defaults(fn=cmd_dashboard)

    s = sub.add_parser("ingest", help="load Harbor job folders into the results store")
    s.add_argument("job_dirs", nargs="+")
    s.add_argument("--suite")
    s.set_defaults(fn=cmd_ingest)

    s = sub.add_parser("report", help="markdown report for a run")
    s.add_argument("run", nargs="?", default="latest")
    s.add_argument("--suite")
    s.add_argument("--baseline", default="auto", help="auto | none | path to baseline JSON")
    s.add_argument("--out")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_report)

    s = sub.add_parser("gate", help="exit 1 if a run regresses")
    s.add_argument("run", nargs="?", default="latest")
    s.add_argument("--suite")
    s.add_argument("--baseline", default="auto")
    s.set_defaults(fn=cmd_gate)

    s = sub.add_parser("runs", help="pass-rate history")
    s.add_argument("--suite")
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(fn=cmd_runs)

    s = sub.add_parser("baseline", help="set or show a suite baseline")
    s.add_argument("action", choices=["set", "show"])
    s.add_argument("target", help="run (id / job name / latest) for set; suite name for show")
    s.add_argument("--suite")
    s.set_defaults(fn=cmd_baseline)

    s = sub.add_parser("new-task", help="scaffold a task from a template")
    s.add_argument("spec", help="<category>/<slug>")
    s.add_argument("--kind", choices=["tests", "judge"], default="tests")
    s.add_argument("--author", default=os.environ.get("USER", "unknown"))
    s.add_argument("--origin", help="where the failure came from (regression tasks)")
    s.add_argument("--namespace", default="evalkit", help="task name prefix")
    s.set_defaults(fn=cmd_new_task)

    s = sub.add_parser("sync-judge", help="copy shared judge.py into rubric tasks")
    s.add_argument("--check", action="store_true", help="only report; exit 1 if any copy is stale")
    s.set_defaults(fn=cmd_sync_judge)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        project = load_project()
        return args.fn(project, args)
    except EvalkitError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
