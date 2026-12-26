# 02 · Datasets, checks, and the LLM judge

In this tutorial you will score an agent output with deterministic programmatic
checks and a rubric-based `LLMJudge`, and see how `EvalRunner` combines both
into a pass/fail verdict and a `0..1` score.

---

## 1. Run programmatic checks and a scripted judge

Checks catch structural failures (missing headings, too few words, dropped
citations, banned strings) in microseconds. The judge evaluates semantic
rubric criteria on a 1–5 integer scale using structured JSON outputs.

Run this snippet from the repository root:

```python
import json
from types import SimpleNamespace
from evalharness.evals import run_checks
from evalharness.evals.judge import LLMJudge

output = "## Why SQLite?\n\nSQLite runs in-process with zero server setup and WAL concurrency [1][2]."
specs = [
    {"type": "has_heading"},
    {"type": "min_words", "n": 10},
    {"type": "min_citations", "n": 2},
    {"type": "contains_all", "values": ["sqlite", "wal"]},
    {"type": "not_contains", "values": ["TODO"]},
]
for r in run_checks(output, specs):
    print(f"{r.name:<15} passed={str(r.passed):<5} ({r.detail})")

class ScriptedJudge:
    def __init__(self):
        self.messages = SimpleNamespace(create=self._create)
    def _create(self, **kwargs):
        payload = {
            "criteria": [
                {"criterion": "Explains technical advantages", "score": 5,
                 "justification": "Mentions in-process execution and WAL concurrency."},
                {"criterion": "Claims are cited", "score": 4,
                 "justification": "Includes two bracketed citations [1][2]."},
            ],
            "verdict": "pass",
            "reasoning": "Concise, technically accurate, and cited.",
        }
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(payload))],
            stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=650, output_tokens=180),
        )

judge = LLMJudge(ScriptedJudge())
verdict = judge.judge(
    prompt="Why is SQLite used for local tracing?",
    output=output,
    rubric=["Explains technical advantages", "Claims are cited"],
)
print(f"verdict={verdict['verdict']} avg_score={verdict['avg_score']} judge_cost=${verdict['usage']['cost_usd']:.5f}")
```

Real output:

```text
has_heading     passed=True  (markdown heading present)
min_words       passed=True  (14 words (need >= 10))
min_citations   passed=True  (2 distinct citations (need >= 2))
contains_all    passed=True  (all present)
not_contains    passed=True  (clean)
verdict=pass avg_score=4.5 judge_cost=$0.00775
```

---

## 2. How tasks live in JSONL

Datasets are newline-delimited JSON files loaded by `load_dataset(path)`. Blank
lines and `#` comments are skipped, duplicate task IDs raise `ValueError`, and
both `checks` and `rubric` are optional:

```json
# Minimal task: checks only
{"id": "t1", "prompt": "Return a JSON object with key 'ok'.",
 "checks": [{"type": "json_valid"}]}

# Full task: checks + rubric + metadata
{"id": "t2", "prompt": "Explain prompt caching for LLM agents.",
 "checks": [{"type": "min_words", "n": 100}, {"type": "min_citations", "n": 2}],
 "rubric": ["Explains prefix reuse accurately", "Cites sources"],
 "metadata": {"topic": "ml"}}
```

---

## 3. Live judging with Anthropic

To run the real rubric judge instead of a scripted client, pass a live
`anthropic.Anthropic()` instance (requires `ANTHROPIC_API_KEY`):

```python
import anthropic
from evalharness.evals.judge import LLMJudge

judge = LLMJudge(anthropic.Anthropic(), model="claude-opus-4-8")
```

`LLMJudge` automatically enables adaptive thinking (`thinking={"type": "adaptive"}`)
and enforces `JUDGE_SCHEMA` via `output_config.format.json_schema`.

## Next

Proceed to [Tutorial 03: Running evals and catching regressions](regression-testing.md).
