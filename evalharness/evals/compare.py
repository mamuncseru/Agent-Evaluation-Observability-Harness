"""Regression comparison between two eval runs.

Classifies every task shared by the runs as a regression (passed before,
fails now), a fix, or unchanged, and reports pass-rate/cost/latency deltas.
Run A is the baseline, run B the candidate.
"""

from typing import Any

from ..storage import TraceStore


def compare_runs(store: TraceStore, run_a: str, run_b: str) -> dict:
    for run_id in (run_a, run_b):
        if store.get_eval_run(run_id) is None:
            raise ValueError(f"no such eval run: {run_id}")
    results_a = {r["task_id"]: r for r in store.get_task_results(run_a)}
    results_b = {r["task_id"]: r for r in store.get_task_results(run_b)}

    tasks: list[dict[str, Any]] = []
    for task_id in sorted(set(results_a) | set(results_b)):
        a, b = results_a.get(task_id), results_b.get(task_id)
        if a is None:
            status = "added"
        elif b is None:
            status = "removed"
        elif a["passed"] and not b["passed"]:
            status = "regression"
        elif not a["passed"] and b["passed"]:
            status = "fixed"
        elif b["passed"]:
            status = "pass"
        else:
            status = "fail"
        tasks.append({
            "task_id": task_id,
            "status": status,
            "a": _slim(a),
            "b": _slim(b),
            "score_delta": (b["score"] - a["score"]
                            if a and b and a["score"] is not None
                            and b["score"] is not None else None),
        })

    summary_a = store.run_summary(run_a)
    summary_b = store.run_summary(run_b)
    return {
        "run_a": summary_a,
        "run_b": summary_b,
        "pass_rate_delta": summary_b["pass_rate"] - summary_a["pass_rate"],
        "cost_delta": _delta(summary_a["cost_usd"], summary_b["cost_usd"]),
        "latency_delta_ms": _delta(summary_a["avg_latency_ms"],
                                   summary_b["avg_latency_ms"]),
        "regressions": [t["task_id"] for t in tasks
                        if t["status"] == "regression"],
        "fixes": [t["task_id"] for t in tasks if t["status"] == "fixed"],
        "still_failing": [t["task_id"] for t in tasks
                          if t["status"] == "fail"],
        "tasks": tasks,
    }


def _slim(result: dict | None) -> dict | None:
    if result is None:
        return None
    return {"passed": result["passed"], "score": result["score"],
            "cost_usd": result["cost_usd"],
            "latency_ms": result["latency_ms"], "error": result["error"],
            "failed_checks": [c["name"] for c in result["checks"]
                              if not c["passed"]],
            "judge_verdict": (result["judge"] or {}).get("verdict")}


def _delta(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return b - a


def render_markdown(comparison: dict) -> str:
    a, b = comparison["run_a"], comparison["run_b"]
    lines = [
        f"# Eval comparison: `{a['run_id']}` → `{b['run_id']}`",
        "",
        "| | baseline | candidate | delta |",
        "|---|---|---|---|",
        f"| pass rate | {a['pass_rate']:.0%} ({a['passed']}/{a['tasks']}) "
        f"| {b['pass_rate']:.0%} ({b['passed']}/{b['tasks']}) "
        f"| {comparison['pass_rate_delta']:+.0%} |",
        f"| agent cost | {_usd(a['cost_usd'])} | {_usd(b['cost_usd'])} "
        f"| {_usd(comparison['cost_delta'], signed=True)} |",
        f"| avg latency | {_ms(a['avg_latency_ms'])} "
        f"| {_ms(b['avg_latency_ms'])} "
        f"| {_ms(comparison['latency_delta_ms'], signed=True)} |",
        "",
    ]
    for title, ids in (("Regressions", comparison["regressions"]),
                       ("Fixes", comparison["fixes"]),
                       ("Still failing", comparison["still_failing"])):
        lines.append(f"## {title} ({len(ids)})")
        lines.append("")
        if not ids:
            lines.append("_none_")
        by_id = {t["task_id"]: t for t in comparison["tasks"]}
        for task_id in ids:
            side = by_id[task_id]["b"] or {}
            reasons = []
            if side.get("error"):
                reasons.append(f"error: {side['error']}")
            if side.get("failed_checks"):
                reasons.append("failed checks: "
                               + ", ".join(side["failed_checks"]))
            if side.get("judge_verdict") == "fail":
                reasons.append("judge: fail")
            detail = f" — {'; '.join(reasons)}" if reasons else ""
            lines.append(f"- `{task_id}`{detail}")
        lines.append("")
    verdict = ("REGRESSION" if comparison["regressions"]
               else "OK — no regressions")
    lines.append(f"**Verdict: {verdict}**")
    return "\n".join(lines)


def _usd(value: float | None, signed: bool = False) -> str:
    if value is None:
        return "-"
    return f"${value:+.4f}" if signed else f"${value:.4f}"


def _ms(value: float | None, signed: bool = False) -> str:
    if value is None:
        return "-"
    return f"{value:+.0f}ms" if signed else f"{value:.0f}ms"
