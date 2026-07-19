"""End-to-end tests: the real project #2 pipeline code under the harness,
with scripted LLM/tool transports (no network, no keys)."""

import pytest

from evalharness.evals.dataset import load_dataset
from evalharness.evals.runner import EvalRunner
from evalharness.integrations.deep_research import (build_script, factory,
                                                    offline_factory)
from evalharness.storage import TraceStore
from evalharness.tracing import Tracer

DATASET = "datasets/research_tasks.jsonl"


@pytest.fixture
def store(tmp_path):
    s = TraceStore(tmp_path / "test.db")
    yield s
    s.close()


@pytest.fixture
def tracer(store):
    return Tracer(store)


def test_offline_pipeline_produces_cited_report(store, tracer):
    tasks = load_dataset(DATASET)
    agent = offline_factory(tracer)
    with tracer.trace(agent="dra", task_id=tasks[0].id) as t:
        report = agent(tasks[0])
    assert "## Summary" in report
    # citations are linked to their sources by the project #2 reporter
    assert "[\\[1\\]](https://example.org/source-1)" in report
    assert "[\\[2\\]](https://example.org/source-2)" in report
    assert "## References" in report
    assert tasks[0].prompt in report


def test_offline_pipeline_trace_contents(store, tracer):
    tasks = load_dataset(DATASET)
    agent = offline_factory(tracer)
    with tracer.trace(agent="dra") as t:
        agent(tasks[0])
    spans = store.get_spans(t.trace_id)
    llm = [s for s in spans if s["kind"] == "llm"]
    tools = [s for s in spans if s["kind"] == "tool"]
    # 7 LLM decision steps: plan, 2x(select+notes), coverage, report
    assert len(llm) == 7
    # 2 searches + 2 fetches
    assert sorted(s["name"] for s in tools) == [
        "firecrawl.fetch", "firecrawl.fetch", "tavily.search",
        "tavily.search"]
    assert all(s["status"] == "ok" for s in spans)
    totals = store.trace_totals(t.trace_id)
    assert totals["llm_calls"] == 7
    assert totals["cost_usd"] > 0
    assert totals["input_tokens"] == 7 * 1200


def test_full_dataset_eval_run_offline(store, tracer):
    tasks = load_dataset(DATASET)
    runner = EvalRunner(store, tracer=tracer)
    summary = runner.run(tasks, offline_factory(tracer),
                         agent_name="deep_research_agent",
                         dataset_name="research_tasks.jsonl", run_id="r1")
    assert summary["tasks"] == 6
    assert summary["passed"] == 6  # scripted reports satisfy every check
    assert summary["cost_usd"] > 0
    for result in store.get_task_results("r1"):
        assert all(c["passed"] for c in result["checks"]), result["checks"]
        assert result["input_tokens"] == 7 * 1200


def test_build_script_matches_pipeline_shape():
    script = build_script("any question at all?")
    assert len(script) == 7  # plan, sel, notes, sel, notes, coverage, report


def test_live_factory_requires_keys(monkeypatch, tracer):
    for key in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "FIRECRAWL_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(RuntimeError, match="missing API keys"):
        factory(tracer)


def test_offline_demo_script_runs(tmp_path, monkeypatch, capsys):
    import examples.offline_demo as demo
    monkeypatch.setattr(demo, "DB", tmp_path / "demo.db")
    demo.main()
    out = capsys.readouterr().out
    assert "Baseline run" in out
    assert "**Verdict: REGRESSION**" in out

    store = TraceStore(tmp_path / "demo.db")
    assert {r["run_id"] for r in store.list_eval_runs()} == {"baseline",
                                                             "degraded"}
    baseline = store.run_summary("baseline")
    degraded = store.run_summary("degraded")
    assert baseline["pass_rate"] == 1.0
    assert degraded["pass_rate"] == 0.0  # citations stripped -> checks fail
    store.close()
