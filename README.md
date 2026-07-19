# evaluation_observability_harness

Project #6 in the `my_ten_agentic_ai` series: an evaluation and observability
harness for agentic AI.

- **Full-fidelity tracing** — every LLM call (model, tokens, cache tokens,
  latency, estimated cost) and every tool call, recorded as nested spans in
  SQLite, captured by wrapping clients from the outside (no agent changes).
- **Eval runner** — executes any agent callable over a JSONL task dataset,
  one trace per task, scoring with programmatic checks plus a rubric-based
  LLM judge (structured outputs, `claude-opus-4-8`).
- **Regression comparison** — per-task regression/fix classification between
  two runs with pass-rate/cost/latency deltas; exits non-zero on regressions
  so it can gate CI.
- **Streamlit dashboard** — trace explorer with span trees, cost breakdown
  by model/agent/trace, pass-rate trends, and run comparison.
- **First integrated agent** — the `deep_research_agent` from project #2,
  instrumented without touching its code.

## Setup

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest        # 96 tests, all offline
```

## Try it without API keys

```bash
.venv/bin/python examples/offline_demo.py
```

Runs the project #2 research pipeline (scripted transports) over the research
dataset twice — a healthy baseline and a citation-stripped candidate — then
prints the regression report. Everything lands in `demo.db`:

```bash
.venv/bin/python -m evalharness --db demo.db runs
.venv/bin/python -m evalharness --db demo.db show baseline
.venv/bin/python -m evalharness --db demo.db compare baseline degraded
.venv/bin/streamlit run evalharness/dashboard/app.py -- --db demo.db
```

## Live research evals

With `ANTHROPIC_API_KEY`, `TAVILY_API_KEY`, and `FIRECRAWL_API_KEY` set:

```bash
.venv/bin/python -m evalharness run \
  --dataset datasets/research_tasks.jsonl \
  --agent evalharness.integrations.deep_research:factory \
  --agent-name deep_research_agent --label "live baseline"
```

The judge is enabled automatically when an Anthropic client can be built
(`--no-judge` to skip it). Compare any two runs with
`python -m evalharness compare RUN_A RUN_B [--out report.md]`.

## Instrumenting your own agent

```python
from evalharness.storage import TraceStore
from evalharness.tracing import Tracer, instrument_anthropic, instrument_method

store = TraceStore("harness.db")
tracer = Tracer(store)

client = instrument_anthropic(anthropic.Anthropic(), tracer)   # LLM spans
tool = instrument_method(MySearchTool(), "search", tracer)     # tool spans

with tracer.trace(agent="my_agent", task_id="q1"):
    ...  # anything the agent does through client/tool is captured

@tracer.traced(kind="step")            # or wrap logical steps directly
def plan(question): ...
```

For the eval CLI, expose a factory — `factory(tracer) -> agent_fn(task) -> str`
— and pass it as `--agent your.module:factory`. Tasks are JSONL lines:

```json
{"id": "q1", "prompt": "Explain X",
 "checks": [{"type": "min_words", "n": 100}, {"type": "min_citations", "n": 2}],
 "rubric": ["Claims are grounded in cited sources"]}
```

Check types: `contains_all`, `contains_any`, `not_contains`, `regex`,
`min_words`, `max_words`, `min_citations`, `has_heading`, `json_valid`.
A task passes when every check passes **and** the judge (if consulted) says
pass; scores blend the check pass-fraction with the normalized judge score.

## Layout

```
evalharness/
  storage/db.py            SQLite schema + TraceStore (traces, spans,
                           eval_runs, task_results)
  tracing/tracer.py        Tracer, ambient trace/span context, @traced
  tracing/instrument.py    instrument_anthropic, instrument_method
  tracing/pricing.py       model pricing table -> cost per span
  evals/dataset.py         JSONL task loading
  evals/checks.py          programmatic checks
  evals/judge.py           rubric LLM judge (structured outputs)
  evals/runner.py          EvalRunner (one trace per task)
  evals/compare.py         regression comparison + markdown report
  integrations/deep_research.py  project #2 adapter (live + offline)
  dashboard/app.py         Streamlit app
  cli.py                   run / runs / show / compare
datasets/research_tasks.jsonl
examples/offline_demo.py
```

The DB defaults to `harness.db` (override with `--db` or `EVALHARNESS_DB`).
See [ROADMAP.md](ROADMAP.md) for the phase-by-phase build history.
