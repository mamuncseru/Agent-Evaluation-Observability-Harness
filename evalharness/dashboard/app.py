"""Streamlit dashboard: traces, cost breakdown, eval trends, comparisons.

    streamlit run evalharness/dashboard/app.py -- --db harness.db

The DB path comes from ``--db`` after the ``--`` separator, else the
EVALHARNESS_DB env var, else ./harness.db.

Every chart here plots a single measure, so each uses one hue (slot-1 blue
from the validated reference palette) — identity never rides on color alone,
and the tables next to each chart are the accessible view of the same data.
"""

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evalharness.evals.compare import compare_runs, render_markdown
from evalharness.storage import TraceStore, default_db_path

SERIES_1 = "#2a78d6"  # validated categorical slot 1 (light mode)


def db_path_from_args() -> str:
    argv = sys.argv[1:]
    if "--db" in argv:
        return argv[argv.index("--db") + 1]
    return str(default_db_path())


@st.cache_resource
def get_store(path: str) -> TraceStore:
    return TraceStore(path)


def fmt_usd(value) -> str:
    return f"${value:.4f}" if value is not None else "—"


def fmt_ms(value) -> str:
    if value is None:
        return "—"
    return f"{value / 1000:.1f}s" if value >= 1000 else f"{value:.0f}ms"


def span_rows(spans: list[dict]) -> pd.DataFrame:
    """Spans as a table with tree indentation (parents precede children)."""
    depth: dict[str, int] = {}
    rows = []
    for span in spans:
        depth[span["span_id"]] = (depth.get(span["parent_id"], -1) + 1
                                  if span["parent_id"] else 0)
        rows.append({
            "span": "· " * depth[span["span_id"]] + span["name"],
            "kind": span["kind"],
            "status": span["status"],
            "latency": fmt_ms(span["latency_ms"]),
            "model": span["model"] or "",
            "in tok": span["input_tokens"],
            "out tok": span["output_tokens"],
            "cost": fmt_usd(span["cost_usd"]) if span["cost_usd"] is not None
                    else "",
        })
    return pd.DataFrame(rows)


# -- views -----------------------------------------------------------------

def view_traces(store: TraceStore) -> None:
    st.header("Traces")
    traces = store.list_traces()
    if not traces:
        st.info("No traces yet — run an eval or an instrumented agent.")
        return
    labels = {
        f"{t['trace_id'][:8]}  {t['agent']}"
        f"{'  task=' + t['task_id'] if t['task_id'] else ''}"
        f"  [{t['status']}]": t["trace_id"]
        for t in traces}
    choice = st.selectbox("Trace", list(labels))
    trace = store.get_trace(labels[choice])
    totals = store.trace_totals(trace["trace_id"])

    cols = st.columns(5)
    cols[0].metric("LLM calls", totals["llm_calls"] or 0)
    cols[1].metric("Tool calls", totals["tool_calls"] or 0)
    cols[2].metric("Input tokens", f"{totals['input_tokens']:,}")
    cols[3].metric("Output tokens", f"{totals['output_tokens']:,}")
    cols[4].metric("Cost", fmt_usd(totals["cost_usd"]))
    if trace["error"]:
        st.error(trace["error"])

    spans = store.get_spans(trace["trace_id"])
    if not spans:
        st.info("This trace has no spans.")
        return
    st.subheader("Span tree")
    st.dataframe(span_rows(spans), width="stretch", hide_index=True)

    st.subheader("Span detail")
    names = {f"{i}: {s['name']} ({s['kind']}, {fmt_ms(s['latency_ms'])})": s
             for i, s in enumerate(spans, 1)}
    span = names[st.selectbox("Span", list(names))]
    left, right = st.columns(2)
    with left:
        st.caption("input")
        st.json(span["input"] if span["input"] is not None else {})
    with right:
        st.caption("output")
        st.json(span["output"] if span["output"] is not None else {})
    if span["error"]:
        st.error(span["error"])


def view_costs(store: TraceStore) -> None:
    st.header("Cost breakdown")
    rows = store.conn.execute(
        "SELECT s.model, s.kind, s.trace_id, t.agent, s.cost_usd, "
        "s.input_tokens, s.output_tokens, s.latency_ms "
        "FROM spans s JOIN traces t ON t.trace_id = s.trace_id").fetchall()
    if not rows:
        st.info("No spans recorded yet.")
        return
    df = pd.DataFrame([dict(r) for r in rows])
    priced = df[df["cost_usd"].notna()]

    cols = st.columns(4)
    cols[0].metric("Total cost", fmt_usd(priced["cost_usd"].sum()
                                         if not priced.empty else None))
    cols[1].metric("LLM calls", int((df["kind"] == "llm").sum()))
    cols[2].metric("Tool calls", int((df["kind"] == "tool").sum()))
    total_tokens = int(df["input_tokens"].fillna(0).sum()
                       + df["output_tokens"].fillna(0).sum())
    cols[3].metric("Tokens", f"{total_tokens:,}")

    if priced.empty:
        st.info("No priced LLM spans yet.")
        return

    st.subheader("Cost by model")
    by_model = (priced.groupby("model")["cost_usd"].sum()
                .sort_values(ascending=False).reset_index())
    st.bar_chart(by_model, x="model", y="cost_usd", color=SERIES_1,
                 horizontal=True)

    st.subheader("Cost by agent")
    by_agent = (priced.groupby("agent")["cost_usd"].sum()
                .sort_values(ascending=False).reset_index())
    st.bar_chart(by_agent, x="agent", y="cost_usd", color=SERIES_1,
                 horizontal=True)

    st.subheader("Most expensive traces")
    by_trace = (priced.groupby("trace_id")
                .agg(cost_usd=("cost_usd", "sum"),
                     agent=("agent", "first"))
                .sort_values("cost_usd", ascending=False).head(15)
                .reset_index())
    st.dataframe(by_trace, width="stretch", hide_index=True)


def view_evals(store: TraceStore) -> None:
    st.header("Eval runs")
    runs = store.list_eval_runs()
    if not runs:
        st.info("No eval runs yet — try `python -m evalharness run ...` or "
                "`examples/offline_demo.py`.")
        return
    summaries = []
    for run in runs:
        summary = store.run_summary(run["run_id"])
        summaries.append({
            "run_id": run["run_id"], "dataset": run["dataset"],
            "label": run["metadata"].get("label", ""),
            "created_at": run["created_at"],
            "pass_rate": summary["pass_rate"], "passed": summary["passed"],
            "tasks": summary["tasks"], "cost_usd": summary["cost_usd"],
            "avg_latency_ms": summary["avg_latency_ms"]})
    df = pd.DataFrame(summaries).sort_values("created_at")

    st.subheader("Pass-rate trend")
    st.line_chart(df, x="run_id", y="pass_rate", color=SERIES_1)
    st.dataframe(
        df[["run_id", "dataset", "label", "passed", "tasks", "pass_rate",
            "cost_usd"]],
        width="stretch", hide_index=True)

    st.subheader("Run detail")
    run_id = st.selectbox("Run", [r["run_id"] for r in runs])
    results = store.get_task_results(run_id)
    table = []
    for result in results:
        failed = [c["name"] for c in result["checks"] if not c["passed"]]
        judge = result["judge"] or {}
        table.append({
            "task": result["task_id"],
            "passed": "PASS" if result["passed"] else "FAIL",
            "score": result["score"],
            "failed checks": ", ".join(failed),
            "judge": judge.get("verdict", "") or ("error" if "error" in judge
                                                  else ""),
            "cost": fmt_usd(result["cost_usd"]),
            "latency": fmt_ms(result["latency_ms"]),
            "error": result["error"] or ""})
    st.dataframe(pd.DataFrame(table), width="stretch", hide_index=True)

    tasks = {r["task_id"]: r for r in results}
    if tasks:
        task = tasks[st.selectbox("Task detail", list(tasks))]
        if task["output"]:
            with st.expander("Agent output", expanded=False):
                st.markdown(task["output"])
        if task["checks"]:
            st.dataframe(pd.DataFrame(task["checks"]), width="stretch",
                         hide_index=True)
        if task["judge"]:
            with st.expander("Judge detail", expanded=False):
                st.json(task["judge"])


def view_compare(store: TraceStore) -> None:
    st.header("Compare runs")
    runs = [r["run_id"] for r in store.list_eval_runs()]
    if len(runs) < 2:
        st.info("Need at least two eval runs to compare.")
        return
    left, right = st.columns(2)
    run_a = left.selectbox("Baseline", runs, index=len(runs) - 1)
    run_b = right.selectbox("Candidate", runs, index=0)
    comparison = compare_runs(store, run_a, run_b)
    st.markdown(render_markdown(comparison))
    st.subheader("Per-task")
    st.dataframe(pd.DataFrame([
        {"task": t["task_id"], "status": t["status"],
         "score Δ": t["score_delta"]}
        for t in comparison["tasks"]]), width="stretch", hide_index=True)


def main() -> None:
    st.set_page_config(page_title="evalharness", layout="wide")
    db_path = db_path_from_args()
    store = get_store(db_path)
    st.sidebar.title("evalharness")
    st.sidebar.caption(f"db: {db_path}")
    view = st.sidebar.radio("View", ["Traces", "Costs", "Evals", "Compare"])
    {"Traces": view_traces, "Costs": view_costs,
     "Evals": view_evals, "Compare": view_compare}[view](store)


main()
