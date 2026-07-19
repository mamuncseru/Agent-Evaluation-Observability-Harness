import pytest

from evalharness.storage import TraceStore


@pytest.fixture
def store(tmp_path):
    s = TraceStore(tmp_path / "test.db")
    yield s
    s.close()


def make_span(span_id, trace_id, **over):
    span = {"span_id": span_id, "trace_id": trace_id, "kind": "llm",
            "name": "messages.create", "started_at": 1.0, "ended_at": 2.0,
            "latency_ms": 1000.0}
    span.update(over)
    return span


def test_trace_lifecycle(store):
    store.start_trace("t1", agent="research", task_id="q1",
                      metadata={"model": "claude-opus-4-8"})
    trace = store.get_trace("t1")
    assert trace["status"] == "running"
    assert trace["metadata"] == {"model": "claude-opus-4-8"}

    store.end_trace("t1", status="ok")
    trace = store.get_trace("t1")
    assert trace["status"] == "ok"
    assert trace["ended_at"] is not None


def test_end_trace_with_error(store):
    store.start_trace("t1", agent="research")
    store.end_trace("t1", status="error", error="boom")
    trace = store.get_trace("t1")
    assert trace["status"] == "error"
    assert trace["error"] == "boom"


def test_get_missing_trace_returns_none(store):
    assert store.get_trace("nope") is None
    assert store.get_eval_run("nope") is None


def test_list_traces_filters(store):
    store.start_trace("t1", agent="a")
    store.start_trace("t2", agent="b", eval_run_id="run1")
    store.start_trace("t3", agent="b")
    assert {t["trace_id"] for t in store.list_traces()} == {"t1", "t2", "t3"}
    assert [t["trace_id"] for t in store.list_traces(agent="a")] == ["t1"]
    assert [t["trace_id"]
            for t in store.list_traces(eval_run_id="run1")] == ["t2"]


def test_spans_roundtrip_and_ordering(store):
    store.start_trace("t1", agent="a")
    store.add_span(make_span("s2", "t1", started_at=5.0, kind="tool",
                             name="search", input={"query": "x"},
                             output=[{"url": "https://e.org"}]))
    store.add_span(make_span("s1", "t1", started_at=1.0, model="m",
                             input_tokens=10, output_tokens=5, cost_usd=0.01))
    spans = store.get_spans("t1")
    assert [s["span_id"] for s in spans] == ["s1", "s2"]
    assert spans[1]["input"] == {"query": "x"}
    assert spans[1]["output"] == [{"url": "https://e.org"}]
    assert spans[0]["cost_usd"] == 0.01


def test_trace_totals(store):
    store.start_trace("t1", agent="a")
    store.add_span(make_span("s1", "t1", input_tokens=100, output_tokens=20,
                             cost_usd=0.002))
    store.add_span(make_span("s2", "t1", input_tokens=50, output_tokens=10,
                             cost_usd=0.001))
    store.add_span(make_span("s3", "t1", kind="tool", name="search"))
    totals = store.trace_totals("t1")
    assert totals["input_tokens"] == 150
    assert totals["output_tokens"] == 30
    assert totals["cost_usd"] == pytest.approx(0.003)
    assert totals["llm_calls"] == 2
    assert totals["tool_calls"] == 1


def test_eval_run_and_results(store):
    store.create_eval_run("run1", dataset="research.jsonl", agent="research",
                          metadata={"label": "baseline"})
    run = store.get_eval_run("run1")
    assert run["metadata"]["label"] == "baseline"

    store.add_task_result({
        "run_id": "run1", "task_id": "q1", "trace_id": "t1", "passed": True,
        "score": 1.0, "checks": [{"name": "min_words", "passed": True}],
        "judge": {"verdict": "pass", "score": 4.5}, "output": "answer",
        "latency_ms": 1200.0, "cost_usd": 0.05,
        "input_tokens": 900, "output_tokens": 300})
    store.add_task_result({
        "run_id": "run1", "task_id": "q2", "passed": False, "score": 0.0,
        "error": "agent crashed"})

    results = store.get_task_results("run1")
    assert len(results) == 2
    assert results[0]["passed"] is True
    assert results[0]["judge"]["verdict"] == "pass"
    assert results[0]["checks"][0]["name"] == "min_words"
    assert results[1]["passed"] is False
    assert results[1]["error"] == "agent crashed"


def test_task_result_upsert(store):
    store.create_eval_run("run1", dataset="d", agent="a")
    store.add_task_result({"run_id": "run1", "task_id": "q1", "passed": False})
    store.add_task_result({"run_id": "run1", "task_id": "q1", "passed": True})
    results = store.get_task_results("run1")
    assert len(results) == 1
    assert results[0]["passed"] is True


def test_run_summary(store):
    store.create_eval_run("run1", dataset="d", agent="a")
    store.add_task_result({"run_id": "run1", "task_id": "q1", "passed": True,
                           "cost_usd": 0.02, "latency_ms": 1000,
                           "input_tokens": 10, "output_tokens": 4})
    store.add_task_result({"run_id": "run1", "task_id": "q2", "passed": False,
                           "cost_usd": 0.04, "latency_ms": 3000,
                           "input_tokens": 30, "output_tokens": 6})
    summary = store.run_summary("run1")
    assert summary["tasks"] == 2
    assert summary["passed"] == 1
    assert summary["pass_rate"] == 0.5
    assert summary["cost_usd"] == pytest.approx(0.06)
    assert summary["avg_latency_ms"] == pytest.approx(2000)
    assert summary["input_tokens"] == 40


def test_list_eval_runs_by_dataset(store):
    store.create_eval_run("r1", dataset="a.jsonl", agent="x", created_at=1.0)
    store.create_eval_run("r2", dataset="b.jsonl", agent="x", created_at=2.0)
    store.create_eval_run("r3", dataset="a.jsonl", agent="x", created_at=3.0)
    runs = store.list_eval_runs(dataset="a.jsonl")
    assert [r["run_id"] for r in runs] == ["r3", "r1"]
