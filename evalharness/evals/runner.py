"""Eval runner: execute an agent over a dataset, score, and persist.

The agent under test is any callable ``agent_fn(task) -> str`` (the final
answer). The runner opens one trace per task, so anything the agent does
through instrumented clients/tools lands in that trace automatically; it
then applies the task's programmatic checks, consults the LLM judge when the
task has a rubric, and persists a ``task_result`` row with cost/latency/token
totals denormalized from the trace.

Pass/fail semantics: a task passes when every programmatic check passes AND
the judge (if consulted) says pass. An agent exception or a judge failure is
a failed task, never a crashed run. ``cost_usd`` on the result covers the
agent's own spend; the judge's spend is inside the ``judge`` JSON.
"""

import time
import traceback
from datetime import datetime, timezone
from typing import Any, Callable

from ..storage import TraceStore
from ..tracing import Tracer
from .checks import run_checks
from .dataset import Task
from .judge import JudgeError, LLMJudge


def new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


class EvalRunner:
    def __init__(self, store: TraceStore, tracer: Tracer | None = None,
                 judge: LLMJudge | None = None) -> None:
        self.store = store
        self.tracer = tracer or Tracer(store)
        self.judge = judge

    def run(self, tasks: list[Task], agent_fn: Callable[[Task], str],
            agent_name: str, dataset_name: str, run_id: str | None = None,
            metadata: dict | None = None,
            on_result: Callable[[Task, dict], None] | None = None) -> dict:
        """Run every task; returns the run summary. Never raises on a
        failing task — failures become failed task results."""
        run_id = run_id or new_run_id()
        self.store.create_eval_run(run_id, dataset=dataset_name,
                                   agent=agent_name, metadata=metadata)
        for task in tasks:
            result = self.run_task(run_id, task, agent_fn, agent_name)
            self.store.add_task_result(result)
            if on_result:
                on_result(task, result)
        return self.store.run_summary(run_id)

    def run_task(self, run_id: str, task: Task,
                 agent_fn: Callable[[Task], str], agent_name: str) -> dict:
        output: str | None = None
        error: str | None = None
        trace = None
        started = time.time()
        try:
            with self.tracer.trace(agent=agent_name, task_id=task.id,
                                   eval_run_id=run_id,
                                   metadata=task.metadata) as trace:
                output = agent_fn(task)
        except Exception as e:
            error = "".join(traceback.format_exception_only(e)).strip()
        latency_ms = (time.time() - started) * 1000
        totals = (self.store.trace_totals(trace.trace_id) if trace
                  else {"cost_usd": None, "input_tokens": None,
                        "output_tokens": None})

        result: dict[str, Any] = {
            "run_id": run_id,
            "task_id": task.id,
            "trace_id": trace.trace_id if trace else None,
            "output": output,
            "error": error,
            "latency_ms": latency_ms,
            "cost_usd": totals["cost_usd"],
            "input_tokens": totals["input_tokens"],
            "output_tokens": totals["output_tokens"],
        }
        if error is not None:
            result.update(passed=False, score=0.0, checks=[], judge=None)
            return result

        checks = run_checks(output or "", task.checks)
        judge_result = self._judge(task, output or "")
        result["checks"] = [c.to_dict() for c in checks]
        result["judge"] = judge_result
        result["passed"] = (all(c.passed for c in checks)
                            and self._judge_passed(judge_result))
        result["score"] = self._score(checks, judge_result, result["passed"])
        return result

    def _judge(self, task: Task, output: str) -> dict | None:
        if self.judge is None or not task.rubric:
            return None
        try:
            return self.judge.judge(task.prompt, output, task.rubric)
        except JudgeError as e:
            return {"error": str(e), "passed": False}

    @staticmethod
    def _judge_passed(judge_result: dict | None) -> bool:
        if judge_result is None:  # no judge consulted -> checks decide
            return True
        return bool(judge_result.get("passed"))

    @staticmethod
    def _score(checks: list, judge_result: dict | None,
               passed: bool) -> float:
        """0..1: mean of the check pass fraction and the normalized judge
        score, over whichever components exist."""
        components: list[float] = []
        if checks:
            components.append(sum(c.passed for c in checks) / len(checks))
        if judge_result is not None:
            avg = judge_result.get("avg_score")
            components.append(((avg - 1) / 4) if avg is not None else 0.0)
        if not components:
            return 1.0 if passed else 0.0
        return sum(components) / len(components)
