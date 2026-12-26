# Evaluation and Observability Harness

[![Docs](https://img.shields.io/badge/docs-mamuncseru.github.io-059669)](https://mamuncseru.github.io/Agent-Evaluation-Observability-Harness/)
![Status](https://img.shields.io/badge/status-complete-059669)
![Python](https://img.shields.io/badge/python-3.11%2B-3776ab)

Project #6 in the `my_ten_agentic_ai` series: a local-first evaluation and
observability harness for agentic AI. It captures every LLM call and tool call
into SQLite without modifying agent code, evaluates agents with deterministic
checks plus a structured-output LLM judge (`claude-opus-4-8`), compares runs
for regressions in CI, and ships a four-view Streamlit dashboard.

📖 **Documentation:** <https://mamuncseru.github.io/Agent-Evaluation-Observability-Harness/>

## The question

> When you edit an agent's prompts, models, or tools, how do you verify that
> quality improved without silently introducing regressions or inflating token
> cost—and trace any failure back to the exact LLM or tool call that caused it?

This harness couples **outside-in tracing** (via Python `contextvars` wrappers)
with **dataset evaluation** and **per-task regression gating**, all backed by
one WAL-mode SQLite database (`harness.db` by default). Its first integrated
agent is the `deep_research_agent` from project #2, instrumented with zero
changes to that codebase.

## Headline result (offline demo)

Running `examples/offline_demo.py` executes the real `deep_research_agent`
pipeline (with scripted transports) over `datasets/research_tasks.jsonl`
(6 research tasks) twice—a healthy `baseline` and a citation-stripped
`degraded` candidate—scored by programmatic checks plus a scripted judge:

| Metric | `baseline` | `degraded` | Delta |
| --- | --- | --- | --- |
| Pass rate | **100% (6/6)** | 0% (0/6) | `-100%` |
| Mean task score | **0.94** | 0.62 | `-0.31` |
| Agent cost (6 tasks) | `$0.6120` | `$0.6120` | `$+0.0000` |
| Spans per task | 11 (7 LLM + 4 tool) | 11 (7 LLM + 4 tool) | `0` |
| Regressions detected | — | **6 / 6** (`min_citations` + judge) | `REGRESSION` |

See [Results](https://mamuncseru.github.io/Agent-Evaluation-Observability-Harness/results/)
for the full per-task breakdown and trace totals.

## Quick start

```bash
git clone https://github.com/mamuncseru/Agent-Evaluation-Observability-Harness.git
cd Agent-Evaluation-Observability-Harness

python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest                     # 96 tests, all offline
```

### Try it without API keys

```bash
.venv/bin/python examples/offline_demo.py
```

Everything lands in `demo.db`, ready to inspect via the CLI or dashboard:

```bash
.venv/bin/python -m evalharness --db demo.db runs
.venv/bin/python -m evalharness --db demo.db show baseline
.venv/bin/python -m evalharness --db demo.db compare baseline degraded
.venv/bin/streamlit run evalharness/dashboard/app.py -- --db demo.db
```

### Live research evals

With `ANTHROPIC_API_KEY`, `TAVILY_API_KEY`, and `FIRECRAWL_API_KEY` set:

```bash
.venv/bin/python -m evalharness run \
  --dataset datasets/research_tasks.jsonl \
  --agent evalharness.integrations.deep_research:factory \
  --agent-name deep_research_agent --label "live baseline"
```

The judge is enabled automatically when an Anthropic client can be built
(`--no-judge` to skip it). Compare any two runs with:

```bash
.venv/bin/python -m evalharness compare RUN_A RUN_B [--out report.md]
```

## Instrumenting your own agent

```python
import anthropic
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

For the eval CLI, expose a factory—`factory(tracer) -> agent_fn(task) -> str`—and
pass it as `--agent your.module:factory`. Tasks are JSONL lines:

```json
{"id": "q1", "prompt": "Explain X",
 "checks": [{"type": "min_words", "n": 100}, {"type": "min_citations", "n": 2}],
 "rubric": ["Claims are grounded in cited sources"]}
```

Supported check types: `contains_all`, `contains_any`, `not_contains`, `regex`,
`min_words`, `max_words`, `min_citations`, `has_heading`, `json_valid`. A task
passes when every check passes **and** the judge (if consulted) returns
`verdict == "pass"`. Task scores blend the check pass-fraction with the
normalized judge score (`(avg_score - 1) / 4`).

## Status

All 8 phases are complete (96 tests passing, all offline):

| Phase | Milestone | State |
| --- | --- | --- |
| 1 | Scaffold + SQLite `TraceStore` (`traces`, `spans`, `eval_runs`, `task_results`) | ✅ Done |
| 2 | Ambient `Tracer` (`contextvars`), `instrument_anthropic`, `instrument_method`, pricing | ✅ Done |
| 3 | JSONL task datasets + 9 programmatic checks | ✅ Done |
| 4 | Rubric-based `LLMJudge` (structured outputs, adaptive thinking, `claude-opus-4-8`) | ✅ Done |
| 5 | `EvalRunner` + CLI (`run`, `runs`, `show`) | ✅ Done |
| 6 | Regression comparison (`compare` + markdown report + CI exit code) | ✅ Done |
| 7 | `deep_research_agent` integration (live + offline) & `examples/offline_demo.py` | ✅ Done |
| 8 | Streamlit dashboard (Traces, Costs, Evals, Compare) + `AppTest` suite | ✅ Done |

See [ROADMAP.md](ROADMAP.md) for the full phase-by-phase build history.

## Layout

```
evalharness/
  storage/db.py                 SQLite schema + TraceStore
  tracing/tracer.py             Tracer, ambient trace/span context, @traced
  tracing/instrument.py         instrument_anthropic, instrument_method
  tracing/pricing.py            model pricing table -> cost per span
  evals/dataset.py              JSONL task loading
  evals/checks.py               9 programmatic checks
  evals/judge.py                rubric LLM judge (structured outputs)
  evals/runner.py               EvalRunner (one trace per task)
  evals/compare.py              regression comparison + markdown report
  integrations/deep_research.py project #2 adapter (live + offline)
  dashboard/app.py              4-view Streamlit app
  cli.py                        run / runs / show / compare
datasets/research_tasks.jsonl   6 research evaluation tasks
examples/offline_demo.py        keyless end-to-end demo
tests/                          96 offline unit & integration tests
docs/                           this project's documentation site
```

The DB defaults to `harness.db` (override with `--db` or `EVALHARNESS_DB`).

## Documentation site

```bash
pip install -r requirements-docs.txt
mkdocs serve
```

It deploys to GitHub Pages automatically on every push to `main`.
