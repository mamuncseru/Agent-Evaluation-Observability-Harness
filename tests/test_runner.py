import json
from types import SimpleNamespace

import pytest

from evalharness.evals.dataset import Task
from evalharness.evals.judge import LLMJudge
from evalharness.evals.runner import EvalRunner
from evalharness.storage import TraceStore
from evalharness.tracing import Tracer, instrument_anthropic


@pytest.fixture
def store(tmp_path):
    s = TraceStore(tmp_path / "test.db")
    yield s
    s.close()


def llm_response(text, input_tokens=1000, output_tokens=100):
    return SimpleNamespace(
        model="claude-opus-4-8",
        content=[SimpleNamespace(type="text", text=text)],
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=input_tokens,
                              output_tokens=output_tokens))


class ScriptedClient:
    def __init__(self, script):
        self.script = list(script)
        self.messages = SimpleNamespace(create=lambda **kw: self._next())

    def _next(self):
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


TASKS = [
    Task(id="q1", prompt="Explain X",
         checks=[{"type": "contains_all", "values": ["x is good"]}]),
    Task(id="q2", prompt="Explain Y",
         checks=[{"type": "min_words", "n": 100}]),
]


def test_run_persists_results_and_summary(store):
    runner = EvalRunner(store)
    summary = runner.run(TASKS, lambda task: "X is good.",
                         agent_name="dummy", dataset_name="d.jsonl",
                         run_id="r1")
    assert summary["tasks"] == 2
    assert summary["passed"] == 1  # q2 fails min_words
    results = {r["task_id"]: r for r in store.get_task_results("r1")}
    assert results["q1"]["passed"] is True
    assert results["q1"]["score"] == 1.0
    assert results["q2"]["passed"] is False
    assert results["q2"]["checks"][0]["name"] == "min_words"


def test_each_task_gets_a_trace(store):
    runner = EvalRunner(store)
    runner.run(TASKS, lambda task: "X is good.", agent_name="dummy",
               dataset_name="d", run_id="r1")
    traces = store.list_traces(eval_run_id="r1")
    assert len(traces) == 2
    assert {t["task_id"] for t in traces} == {"q1", "q2"}
    results = store.get_task_results("r1")
    trace_ids = {t["trace_id"] for t in traces}
    assert all(r["trace_id"] in trace_ids for r in results)


def test_agent_llm_calls_land_in_task_trace_and_cost(store):
    tracer = Tracer(store)
    client = instrument_anthropic(
        ScriptedClient([llm_response("X is good."),
                        llm_response("Y is fine.")]), tracer)

    def agent(task):
        resp = client.messages.create(
            model="claude-opus-4-8",
            messages=[{"role": "user", "content": task.prompt}])
        return resp.content[0].text

    runner = EvalRunner(store, tracer=tracer)
    runner.run(TASKS, agent, agent_name="llm-agent", dataset_name="d",
               run_id="r1")
    results = {r["task_id"]: r for r in store.get_task_results("r1")}
    expected_cost = (1000 * 5 + 100 * 25) / 1e6
    assert results["q1"]["cost_usd"] == pytest.approx(expected_cost)
    assert results["q1"]["input_tokens"] == 1000
    spans = store.get_spans(results["q1"]["trace_id"])
    assert len(spans) == 1
    assert spans[0]["kind"] == "llm"


def test_agent_exception_becomes_failed_task(store):
    def agent(task):
        if task.id == "q2":
            raise RuntimeError("agent exploded")
        return "X is good."

    runner = EvalRunner(store)
    summary = runner.run(TASKS, agent, agent_name="dummy", dataset_name="d",
                         run_id="r1")
    assert summary["passed"] == 1
    results = {r["task_id"]: r for r in store.get_task_results("r1")}
    assert results["q2"]["passed"] is False
    assert "RuntimeError: agent exploded" in results["q2"]["error"]
    assert results["q2"]["score"] == 0.0
    # the trace itself is marked errored
    trace = store.get_trace(results["q2"]["trace_id"])
    assert trace["status"] == "error"


def judge_client(verdict, scores=(4, 4)):
    payload = {"criteria": [{"criterion": f"c{i}", "score": s,
                             "justification": "j"}
                            for i, s in enumerate(scores, 1)],
               "verdict": verdict, "reasoning": "r"}
    return ScriptedClient([SimpleNamespace(
        content=[SimpleNamespace(type="text", text=json.dumps(payload))],
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=10, output_tokens=10))])


def test_judge_gates_pass(store):
    task = Task(id="q1", prompt="Explain X",
                checks=[{"type": "contains_all", "values": ["x"]}],
                rubric=["Is it grounded?"])
    judge = LLMJudge(judge_client("fail", scores=(2, 2)))
    runner = EvalRunner(store, judge=judge)
    runner.run([task], lambda t: "x marks the spot", agent_name="a",
               dataset_name="d", run_id="r1")
    (result,) = store.get_task_results("r1")
    assert result["checks"][0]["passed"] is True
    assert result["judge"]["verdict"] == "fail"
    assert result["passed"] is False  # judge vetoes
    # score: checks 1.0, judge (2-1)/4=0.25 -> 0.625
    assert result["score"] == pytest.approx(0.625)


def test_judge_pass_and_score_blend(store):
    task = Task(id="q1", prompt="p", checks=[{"type": "min_words", "n": 1}],
                rubric=["quality"])
    judge = LLMJudge(judge_client("pass", scores=(5, 5)))
    runner = EvalRunner(store, judge=judge)
    runner.run([task], lambda t: "fine answer", agent_name="a",
               dataset_name="d", run_id="r1")
    (result,) = store.get_task_results("r1")
    assert result["passed"] is True
    assert result["score"] == 1.0


def test_no_judge_rubric_task_scored_on_checks(store):
    task = Task(id="q1", prompt="p", checks=[{"type": "min_words", "n": 1}],
                rubric=["quality"])
    runner = EvalRunner(store, judge=None)
    runner.run([task], lambda t: "answer", agent_name="a", dataset_name="d",
               run_id="r1")
    (result,) = store.get_task_results("r1")
    assert result["passed"] is True
    assert result["judge"] is None


def test_judge_error_fails_task_not_run(store):
    task = Task(id="q1", prompt="p", checks=[], rubric=["quality"])
    judge = LLMJudge(ScriptedClient([RuntimeError("judge down")]))
    runner = EvalRunner(store, judge=judge)
    summary = runner.run([task], lambda t: "answer", agent_name="a",
                         dataset_name="d", run_id="r1")
    assert summary["tasks"] == 1
    (result,) = store.get_task_results("r1")
    assert result["passed"] is False
    assert "judge call failed" in result["judge"]["error"]


def test_task_with_no_checks_or_rubric_passes(store):
    task = Task(id="q1", prompt="p")
    runner = EvalRunner(store)
    runner.run([task], lambda t: "anything", agent_name="a", dataset_name="d",
               run_id="r1")
    (result,) = store.get_task_results("r1")
    assert result["passed"] is True
    assert result["score"] == 1.0


def test_on_result_callback(store):
    seen = []
    runner = EvalRunner(store)
    runner.run(TASKS, lambda t: "X is good.", agent_name="a",
               dataset_name="d", run_id="r1",
               on_result=lambda task, result: seen.append(
                   (task.id, result["passed"])))
    assert seen == [("q1", True), ("q2", False)]
