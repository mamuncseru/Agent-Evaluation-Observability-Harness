from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from evalharness.storage import TraceStore

APP = str(Path(__file__).resolve().parents[1]
          / "evalharness" / "dashboard" / "app.py")


def seed(path):
    store = TraceStore(path)
    store.start_trace("t1", agent="research", task_id="q1", eval_run_id="r1")
    store.add_span({"span_id": "s1", "trace_id": "t1", "kind": "llm",
                    "name": "messages.create", "started_at": 1.0,
                    "ended_at": 2.0, "latency_ms": 1000.0,
                    "model": "claude-opus-4-8", "input_tokens": 1200,
                    "output_tokens": 300, "cost_usd": 0.0135,
                    "input": {"messages": [{"role": "user", "content": "q"}]},
                    "output": {"text": "a"}})
    store.add_span({"span_id": "s2", "trace_id": "t1", "parent_id": "s1",
                    "kind": "tool", "name": "tavily.search",
                    "started_at": 1.2, "ended_at": 1.4, "latency_ms": 200.0,
                    "input": {"args": ["query"]}, "output": []})
    store.end_trace("t1", status="ok")

    for run_id, passed in (("r1", True), ("r2", False)):
        store.create_eval_run(run_id, dataset="research_tasks.jsonl",
                              agent="research",
                              metadata={"label": "baseline"})
        store.add_task_result({
            "run_id": run_id, "task_id": "q1", "trace_id": "t1",
            "passed": passed, "score": 1.0 if passed else 0.3,
            "checks": [{"name": "min_citations", "passed": passed,
                        "detail": "d"}],
            "judge": {"verdict": "pass" if passed else "fail",
                      "avg_score": 4.0},
            "output": "## Report\n\ntext [1]", "latency_ms": 1200.0,
            "cost_usd": 0.0135, "input_tokens": 1200, "output_tokens": 300})
    store.close()
    return path


@pytest.fixture
def app(tmp_path, monkeypatch):
    db = seed(tmp_path / "dash.db")
    monkeypatch.setenv("EVALHARNESS_DB", str(db))
    return AppTest.from_file(APP, default_timeout=10)


@pytest.fixture
def empty_app(tmp_path, monkeypatch):
    TraceStore(tmp_path / "empty.db").close()
    monkeypatch.setenv("EVALHARNESS_DB", str(tmp_path / "empty.db"))
    return AppTest.from_file(APP, default_timeout=10)


def view(at, name):
    at.run()
    at.sidebar.radio[0].set_value(name).run()
    assert not at.exception
    return at


def test_traces_view(app):
    at = view(app, "Traces")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["LLM calls"] == "1"
    assert metrics["Tool calls"] == "1"
    assert metrics["Cost"] == "$0.0135"
    # span tree table + detail selectors are present
    assert len(at.selectbox) == 2
    assert len(at.dataframe) >= 1


def test_costs_view(app):
    at = view(app, "Costs")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Total cost"] == "$0.0135"
    assert metrics["Tokens"] == "1,500"
    headers = [h.value for h in at.subheader]
    assert "Cost by model" in headers
    assert "Most expensive traces" in headers


def test_evals_view(app):
    at = view(app, "Evals")
    headers = [h.value for h in at.subheader]
    assert "Pass-rate trend" in headers
    assert "Run detail" in headers
    assert not at.exception


def test_compare_view(app):
    at = view(app, "Compare")
    body = " ".join(md.value for md in at.markdown)
    assert "Eval comparison" in body


def test_all_views_empty_db(empty_app):
    at = empty_app
    for name in ("Traces", "Costs", "Evals", "Compare"):
        at = view(at, name)
    # every view degrades to an informational message
    assert at.info


def test_traces_span_detail_json(app):
    at = view(app, "Traces")
    assert len(at.json) == 2  # input + output panes
