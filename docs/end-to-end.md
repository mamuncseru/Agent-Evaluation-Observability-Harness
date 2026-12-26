# End-to-End Guide

The harness runs as a single local loop backed by one SQLite database. Every
stage reads from or writes to `TraceStore`, so traces, eval scores, CLI
comparisons, and dashboard charts always agree on the same numbers.

```mermaid
flowchart LR
  A["JSONL Dataset<br/>datasets/*.jsonl"] --> B["EvalRunner<br/>one trace per task"]
  C["Agent Factory<br/>wrapped client &amp; tools"] --> B
  B --> D["TraceStore (SQLite)<br/>traces + spans"]
  B --> E["Programmatic Checks<br/>9 deterministic rules"]
  B --> F["LLMJudge<br/>structured rubric"]
  E --> G["TraceStore (SQLite)<br/>eval_runs + task_results"]
  F --> G
  D --> H["Streamlit Dashboard<br/>Traces · Costs · Evals · Compare"]
  G --> H
  G --> I["CLI compare<br/>Markdown report + CI exit code"]
```

| Stage | Module / Entry Point | Storage Table(s) | Requires Network? |
| --- | --- | --- | --- |
| Load tasks | `evalharness/evals/dataset.py` | — | No |
| Instrument agent | `evalharness/tracing/instrument.py` | `traces`, `spans` | Depends on agent |
| Estimate span cost | `evalharness/tracing/pricing.py` | `spans.cost_usd` | No |
| Run checks | `evalharness/evals/checks.py` | `task_results.checks` | No |
| Rubric judge | `evalharness/evals/judge.py` | `task_results.judge` | Yes (or scripted fake) |
| Execute eval run | `evalharness/evals/runner.py` / `cli.py` | `eval_runs`, `task_results` | Depends on agent & judge |
| Regression diff | `evalharness/evals/compare.py` / `cli.py` | Reads `eval_runs`, `task_results` | No |
| Visual inspection | `evalharness/dashboard/app.py` | Reads all 4 tables | No (local Streamlit) |

---

## 1. Prepare a JSONL task dataset

Each line is a JSON object with `id`, `prompt`, optional `checks`, optional
`rubric`, and optional `metadata`. Blank lines and `#` comments are ignored.
See `datasets/research_tasks.jsonl` for the 6-task research benchmark included
in the repository.

```json
{"id": "sqlite-observability",
 "prompt": "Why is SQLite a popular choice for local-first observability and tracing tools?",
 "checks": [{"type": "min_words", "n": 100}, {"type": "min_citations", "n": 2}, {"type": "has_heading"}, {"type": "contains_any", "values": ["sqlite"]}],
 "rubric": ["The report gives concrete technical reasons (not generic praise)", "Trade-offs or limitations are acknowledged", "All claims are cited"],
 "metadata": {"topic": "infra"}}
```

---

## 2. Expose an agent factory

The CLI loads agents via `--agent module:function`. That function receives a
`Tracer` instance and returns a callable `agent_fn(task) -> str`:

```python
def factory(tracer):
    client = instrument_anthropic(anthropic.Anthropic(), tracer)
    tool = instrument_method(MyTool(), "search", tracer, name="mytool.search")

    def agent_fn(task):
        # run your agent using client and tool; return final text
        ...

    return agent_fn
```

Because `EvalRunner` opens `with tracer.trace(...)` around each `agent_fn(task)`
call, every LLM request and tool call executed inside `agent_fn` is recorded as
a span under that task's trace automatically.

---

## 3. Execute baseline and candidate runs

Run the baseline:

```bash
.venv/bin/python -m evalharness --db harness.db run \
  --dataset datasets/research_tasks.jsonl \
  --agent evalharness.integrations.deep_research:offline_factory \
  --agent-name deep_research_agent \
  --run-id baseline \
  --label "v1 prompt" \
  --no-judge
```

Useful flags on `evalharness run`:

| Flag | Purpose |
| --- | --- |
| `--db PATH` | SQLite file path (default: `$EVALHARNESS_DB` or `harness.db`; placed before the subcommand) |
| `--dataset PATH` | Path to the JSONL task dataset (required) |
| `--agent MODULE:FUNC` | Factory returning `agent_fn(task) -> str` (required) |
| `--agent-name NAME` | Display name stored in `traces` and `eval_runs` (defaults to `--agent`) |
| `--run-id ID` | Explicit run ID (defaults to UTC timestamp `YYYYMMDD-HHMMSS`) |
| `--label TEXT` | Optional human-readable label stored in `eval_runs.metadata` |
| `--limit N` | Run only the first `N` tasks (handy for smoke tests) |
| `--no-judge` | Skip the LLM judge even if `ANTHROPIC_API_KEY` is set |
| `--judge-model MODEL` | Override the default `claude-opus-4-8` judge model |

`evalharness run` exits `0` when all tasks pass and `1` if any task fails.

---

## 4. List runs and inspect failures

```bash
.venv/bin/python -m evalharness --db harness.db runs
.venv/bin/python -m evalharness --db harness.db show baseline
```

`runs` prints one line per eval run (most recent first) with pass count,
denormalized agent cost, and label. `show RUN_ID` prints every task's verdict,
blended score, per-check detail, judge verdict/average, and any runtime error.

---

## 5. Compare two runs and gate CI

```bash
.venv/bin/python -m evalharness --db harness.db compare baseline candidate --out report.md
```

`compare` classifies every task across the two runs into `regression`, `fixed`,
`pass`, `fail`, `added`, or `removed`, computes pass-rate, cost, and average
latency deltas, and renders a markdown report. It returns exit code `1` if
`regressions` is non-empty, making it a drop-in CI gate.

---

## 6. Inspect traces and trends in Streamlit

```bash
.venv/bin/streamlit run evalharness/dashboard/app.py -- --db harness.db
```

Switch between the four sidebar views:

- **Traces** — select any trace, see LLM/tool call counts, token totals, cost,
  an indented span tree, and expandable JSON input/output payloads per span.
- **Costs** — total spend, bar charts of cost by model and by agent, and a
  table of the 15 most expensive traces.
- **Evals** — pass-rate trend line across runs, per-run task table, and
  expandable agent outputs, check tables, and judge JSON.
- **Compare** — interactive side-by-side baseline vs. candidate selector with
  rendered markdown diff and per-task score deltas.
