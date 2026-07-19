"""Offline end-to-end demo: the full harness with no API keys.

Runs the project #2 deep_research_agent (scripted pipeline) over the research
dataset twice — a baseline and a deliberately degraded candidate — scoring
with checks plus a scripted judge, then prints the regression comparison.
Everything lands in demo.db, ready for the dashboard:

    .venv/bin/python examples/offline_demo.py
    .venv/bin/streamlit run evalharness/dashboard/app.py -- --db demo.db
"""

import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evalharness.evals.compare import compare_runs, render_markdown
from evalharness.evals.dataset import load_dataset
from evalharness.evals.judge import LLMJudge
from evalharness.evals.runner import EvalRunner
from evalharness.integrations.deep_research import offline_factory
from evalharness.storage import TraceStore
from evalharness.tracing import Tracer

DB = Path(__file__).resolve().parents[1] / "demo.db"


class ScriptedJudgeClient:
    """Stands in for anthropic.Anthropic: passes outputs that carry
    citations, fails ones that don't — enough to make the demo honest."""

    def __init__(self):
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        output = kwargs["messages"][0]["content"]
        # citations appear as linked markers [\[1\]](url) in final reports
        cited = "[1]" in output.replace("\\[", "[").replace("\\]", "]")
        payload = {
            "criteria": [
                {"criterion": "grounding", "score": 5 if cited else 2,
                 "justification": "citations present" if cited
                 else "no bracketed citations found"},
                {"criterion": "structure", "score": 4,
                 "justification": "clear sections"}],
            "verdict": "pass" if cited else "fail",
            "reasoning": "Grounding drives the verdict in this demo."}
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(payload))],
            stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=900, output_tokens=250))


def main():
    if DB.exists():
        DB.unlink()
    store = TraceStore(DB)
    tracer = Tracer(store)
    judge = LLMJudge(ScriptedJudgeClient())
    runner = EvalRunner(store, tracer=tracer, judge=judge)
    tasks = load_dataset(Path(__file__).resolve().parents[1]
                         / "datasets" / "research_tasks.jsonl")

    def report(task, result):
        mark = "PASS" if result["passed"] else "FAIL"
        print(f"  [{mark}] {task.id}  score={result['score']:.2f}  "
              f"${result['cost_usd']:.4f}  {result['latency_ms']:.0f}ms")

    print("Baseline run (full scripted research pipeline):")
    agent = offline_factory(tracer)
    runner.run(tasks, agent, agent_name="deep_research_agent",
               dataset_name="research_tasks.jsonl", run_id="baseline",
               metadata={"label": "scripted baseline"}, on_result=report)

    print("\nCandidate run (degraded: citations stripped from reports):")
    def degraded(task):
        return re.sub(r"\[\\\[\d+\\\]\]\([^)]*\)", "", agent(task))
    runner.run(tasks, degraded, agent_name="deep_research_agent",
               dataset_name="research_tasks.jsonl", run_id="degraded",
               metadata={"label": "citations stripped"}, on_result=report)

    print("\n" + "=" * 70)
    print(render_markdown(compare_runs(store, "baseline", "degraded")))
    print("=" * 70)
    print(f"\nDatabase: {DB}")
    print("Inspect:  .venv/bin/python -m evalharness --db demo.db show baseline")
    print("Dashboard: .venv/bin/streamlit run evalharness/dashboard/app.py "
          "-- --db demo.db")


if __name__ == "__main__":
    main()
