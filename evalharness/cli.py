"""Command-line interface.

    python -m evalharness run --dataset datasets/x.jsonl \
        --agent some.module:factory [--db harness.db] [--label baseline]
    python -m evalharness runs [--dataset x.jsonl]
    python -m evalharness show RUN_ID

The ``--agent`` target is ``module:function``; the function is called as
``factory(tracer)`` and must return ``agent_fn(task) -> str``. Everything the
agent does through clients instrumented with that tracer is captured
automatically.

The judge is enabled when ANTHROPIC_API_KEY (or an active `ant` profile)
lets an Anthropic client be built; ``--no-judge`` skips it, in which case
rubric-bearing tasks are scored on programmatic checks alone.
"""

import argparse
import importlib
import json
import os
import sys
from pathlib import Path

from .evals.compare import compare_runs, render_markdown
from .evals.dataset import load_dataset
from .evals.judge import LLMJudge
from .evals.runner import EvalRunner
from .storage import TraceStore, default_db_path
from .tracing import Tracer


def load_agent_factory(target: str):
    if ":" not in target:
        raise SystemExit(f"--agent must be 'module:function', got {target!r}")
    module_name, func_name = target.split(":", 1)
    sys.path.insert(0, os.getcwd())
    module = importlib.import_module(module_name)
    try:
        return getattr(module, func_name)
    except AttributeError:
        raise SystemExit(f"{module_name} has no attribute {func_name!r}")


def build_judge(model: str) -> LLMJudge | None:
    try:
        import anthropic
        client = anthropic.Anthropic()
        return LLMJudge(client, model=model)
    except Exception as e:
        print(f"note: judge disabled ({e})", file=sys.stderr)
        return None


def cmd_run(args: argparse.Namespace) -> int:
    store = TraceStore(args.db)
    tracer = Tracer(store)
    tasks = load_dataset(args.dataset)
    if args.limit:
        tasks = tasks[:args.limit]
    factory = load_agent_factory(args.agent)
    agent_fn = factory(tracer)
    judge = None if args.no_judge else build_judge(args.judge_model)
    metadata = {"label": args.label} if args.label else {}

    def report(task, result):
        mark = "PASS" if result["passed"] else "FAIL"
        cost = result.get("cost_usd")
        cost_s = f"${cost:.4f}" if cost is not None else "$-"
        extra = f"  error: {result['error']}" if result.get("error") else ""
        print(f"[{mark}] {task.id}  score={result.get('score', 0):.2f}  "
              f"{cost_s}  {result.get('latency_ms', 0):.0f}ms{extra}")

    runner = EvalRunner(store, tracer=tracer, judge=judge)
    summary = runner.run(tasks, agent_fn,
                         agent_name=args.agent_name or args.agent,
                         dataset_name=Path(args.dataset).name,
                         run_id=args.run_id, metadata=metadata,
                         on_result=report)
    print(f"\nrun {summary['run_id']}: {summary['passed']}/{summary['tasks']} "
          f"passed ({summary['pass_rate']:.0%})", end="")
    if summary["cost_usd"] is not None:
        print(f", agent cost ${summary['cost_usd']:.4f}", end="")
    print(f", db={store.path}")
    return 0 if summary["passed"] == summary["tasks"] else 1


def cmd_runs(args: argparse.Namespace) -> int:
    store = TraceStore(args.db)
    runs = store.list_eval_runs(dataset=args.dataset)
    if not runs:
        print("no eval runs")
        return 0
    for run in runs:
        summary = store.run_summary(run["run_id"])
        label = run["metadata"].get("label", "")
        cost = (f"${summary['cost_usd']:.4f}"
                if summary["cost_usd"] is not None else "$-")
        print(f"{run['run_id']}  {run['dataset']}  "
              f"{summary['passed']}/{summary['tasks']} passed  {cost}"
              f"{'  [' + label + ']' if label else ''}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    store = TraceStore(args.db)
    run = store.get_eval_run(args.run_id)
    if run is None:
        print(f"no such run: {args.run_id}", file=sys.stderr)
        return 1
    summary = store.run_summary(args.run_id)
    print(f"run {args.run_id}  dataset={run['dataset']}  "
          f"agent={run['agent']}")
    print(f"passed {summary['passed']}/{summary['tasks']} "
          f"({summary['pass_rate']:.0%})\n")
    for result in store.get_task_results(args.run_id):
        mark = "PASS" if result["passed"] else "FAIL"
        print(f"[{mark}] {result['task_id']}  score="
              f"{result['score'] if result['score'] is not None else '-'}")
        for check in result["checks"]:
            check_mark = "ok" if check["passed"] else "FAILED"
            print(f"    check {check['name']}: {check_mark} — "
                  f"{check['detail']}")
        judge = result["judge"]
        if judge:
            if "error" in judge:
                print(f"    judge: ERROR — {judge['error']}")
            else:
                print(f"    judge: {judge['verdict']} "
                      f"(avg {judge['avg_score']})")
        if result["error"]:
            print(f"    error: {result['error']}")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    store = TraceStore(args.db)
    try:
        comparison = compare_runs(store, args.run_a, args.run_b)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 1
    markdown = render_markdown(comparison)
    if args.out:
        Path(args.out).write_text(markdown)
        print(f"wrote {args.out}")
    else:
        print(markdown)
    return 1 if comparison["regressions"] else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evalharness")
    parser.add_argument("--db", default=str(default_db_path()),
                        help="SQLite database path")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="run an agent over a dataset")
    p_run.add_argument("--dataset", required=True)
    p_run.add_argument("--agent", required=True,
                       help="module:factory — factory(tracer) -> agent_fn")
    p_run.add_argument("--agent-name", default=None)
    p_run.add_argument("--run-id", default=None)
    p_run.add_argument("--label", default=None)
    p_run.add_argument("--limit", type=int, default=None)
    p_run.add_argument("--no-judge", action="store_true")
    p_run.add_argument("--judge-model", default="claude-opus-4-8")
    p_run.set_defaults(func=cmd_run)

    p_runs = sub.add_parser("runs", help="list eval runs")
    p_runs.add_argument("--dataset", default=None)
    p_runs.set_defaults(func=cmd_runs)

    p_show = sub.add_parser("show", help="show one run's results")
    p_show.add_argument("run_id")
    p_show.set_defaults(func=cmd_show)

    p_cmp = sub.add_parser("compare",
                           help="compare two runs (baseline, candidate)")
    p_cmp.add_argument("run_a")
    p_cmp.add_argument("run_b")
    p_cmp.add_argument("--out", default=None,
                       help="write the markdown report to a file")
    p_cmp.set_defaults(func=cmd_compare)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
