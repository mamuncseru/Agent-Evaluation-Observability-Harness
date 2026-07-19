"""Rubric-based LLM judge.

Scores an agent's output against a task-specific rubric using structured
outputs, so the result is always validated JSON: one 1-5 score plus
justification per criterion, an overall pass/fail verdict, and reasoning.
The client is injectable (anything with ``messages.create``) so tests run
offline; live use takes a real ``anthropic.Anthropic`` client.

Judge token usage and cost are returned alongside the scores — judging is
itself an LLM workload and belongs in the cost accounting.
"""

import json
from typing import Any

from ..tracing.pricing import estimate_cost

DEFAULT_JUDGE_MODEL = "claude-opus-4-8"

JUDGE_SYSTEM = """\
You are a strict evaluator of AI agent outputs. You are given the task the
agent was asked to do, the agent's final output, and a rubric. Score each
rubric criterion from 1 (clearly fails) to 5 (clearly excellent), justifying
each score with specifics from the output — quote short fragments as
evidence. Then give an overall verdict: "pass" only if the output would
satisfy a demanding reviewer on every criterion that matters; when in doubt,
fail. Do not reward length, confidence, or formatting — reward correctness,
grounding, and completeness relative to the task."""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "criteria": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "criterion": {"type": "string"},
                    "score": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
                    "justification": {"type": "string"},
                },
                "required": ["criterion", "score", "justification"],
                "additionalProperties": False,
            },
        },
        "verdict": {"type": "string", "enum": ["pass", "fail"]},
        "reasoning": {"type": "string"},
    },
    "required": ["criteria", "verdict", "reasoning"],
    "additionalProperties": False,
}


class JudgeError(Exception):
    pass


class LLMJudge:
    def __init__(self, client: Any, model: str = DEFAULT_JUDGE_MODEL,
                 max_tokens: int = 16000) -> None:
        self.client = client
        self.model = model
        self.max_tokens = max_tokens

    def judge(self, prompt: str, output: str,
              rubric: list[str]) -> dict | None:
        """Returns a judgment dict, or None when the rubric is empty."""
        if not rubric:
            return None
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                thinking={"type": "adaptive"},
                system=JUDGE_SYSTEM,
                output_config={"format": {"type": "json_schema",
                                          "schema": JUDGE_SCHEMA}},
                messages=[{"role": "user",
                           "content": self._render(prompt, output, rubric)}],
            )
        except Exception as e:
            raise JudgeError(f"judge call failed: {e}") from e

        if getattr(response, "stop_reason", None) not in ("end_turn", None):
            raise JudgeError(
                f"judge stopped early: {response.stop_reason}")
        text = next((b.text for b in response.content
                     if getattr(b, "type", None) == "text"), None)
        if text is None:
            raise JudgeError("judge returned no text block")
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as e:
            raise JudgeError(f"judge output was not valid JSON: {e}") from e

        scores = [c["score"] for c in parsed["criteria"]]
        usage = getattr(response, "usage", None)
        input_tokens = getattr(usage, "input_tokens", 0) or 0
        output_tokens = getattr(usage, "output_tokens", 0) or 0
        return {
            "verdict": parsed["verdict"],
            "passed": parsed["verdict"] == "pass",
            "avg_score": sum(scores) / len(scores) if scores else None,
            "criteria": parsed["criteria"],
            "reasoning": parsed["reasoning"],
            "model": self.model,
            "usage": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": estimate_cost(self.model, input_tokens,
                                          output_tokens),
            },
        }

    @staticmethod
    def _render(prompt: str, output: str, rubric: list[str]) -> str:
        criteria = "\n".join(f"{i}. {c}" for i, c in enumerate(rubric, 1))
        return (f"<task>\n{prompt}\n</task>\n\n"
                f"<agent_output>\n{output}\n</agent_output>\n\n"
                f"<rubric>\n{criteria}\n</rubric>\n\n"
                "Score every rubric criterion, then give your verdict.")
