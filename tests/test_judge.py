import json
from types import SimpleNamespace

import pytest

from evalharness.evals.judge import JudgeError, LLMJudge


def judge_response(verdict="pass", scores=(4, 5), stop_reason="end_turn"):
    payload = {
        "criteria": [{"criterion": f"c{i}", "score": s,
                      "justification": "because"}
                     for i, s in enumerate(scores, 1)],
        "verdict": verdict,
        "reasoning": "overall assessment",
    }
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=json.dumps(payload))],
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=800, output_tokens=200))


class ScriptedClient:
    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


RUBRIC = ["Answer is grounded in cited sources", "Covers all sub-questions"]


def test_judge_pass_verdict():
    client = ScriptedClient([judge_response(verdict="pass", scores=(4, 5))])
    result = LLMJudge(client).judge("Explain X", "X is ... [1]", RUBRIC)
    assert result["passed"] is True
    assert result["verdict"] == "pass"
    assert result["avg_score"] == 4.5
    assert len(result["criteria"]) == 2
    assert result["reasoning"] == "overall assessment"


def test_judge_fail_verdict():
    client = ScriptedClient([judge_response(verdict="fail", scores=(2, 1))])
    result = LLMJudge(client).judge("Explain X", "vague text", RUBRIC)
    assert result["passed"] is False
    assert result["avg_score"] == 1.5


def test_judge_usage_and_cost():
    client = ScriptedClient([judge_response()])
    result = LLMJudge(client).judge("p", "o", RUBRIC)
    assert result["usage"]["input_tokens"] == 800
    assert result["usage"]["output_tokens"] == 200
    assert result["usage"]["cost_usd"] == pytest.approx(
        (800 * 5 + 200 * 25) / 1e6)
    assert result["model"] == "claude-opus-4-8"


def test_judge_request_shape():
    client = ScriptedClient([judge_response()])
    LLMJudge(client).judge("Explain X", "the output", RUBRIC)
    (request,) = client.requests
    assert request["model"] == "claude-opus-4-8"
    assert request["thinking"] == {"type": "adaptive"}
    assert request["output_config"]["format"]["type"] == "json_schema"
    prompt = request["messages"][0]["content"]
    assert "Explain X" in prompt
    assert "the output" in prompt
    for criterion in RUBRIC:
        assert criterion in prompt


def test_empty_rubric_returns_none():
    client = ScriptedClient([])
    assert LLMJudge(client).judge("p", "o", []) is None
    assert client.requests == []


def test_judge_api_error_wrapped():
    client = ScriptedClient([RuntimeError("api down")])
    with pytest.raises(JudgeError, match="judge call failed"):
        LLMJudge(client).judge("p", "o", RUBRIC)


def test_judge_truncated_response_raises():
    client = ScriptedClient([judge_response(stop_reason="max_tokens")])
    with pytest.raises(JudgeError, match="stopped early"):
        LLMJudge(client).judge("p", "o", RUBRIC)


def test_judge_invalid_json_raises():
    bad = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="not json")],
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=1, output_tokens=1))
    client = ScriptedClient([bad])
    with pytest.raises(JudgeError, match="not valid JSON"):
        LLMJudge(client).judge("p", "o", RUBRIC)
