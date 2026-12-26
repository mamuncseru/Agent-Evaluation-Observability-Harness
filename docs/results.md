# Results

This page reports the verified outputs from the repository's offline test suite
and end-to-end demo (`examples/offline_demo.py`). Live runs against the
Anthropic, Tavily, and Firecrawl APIs are supported by
`evalharness.integrations.deep_research:factory` but are not committed here
because they require live API keys.

---

## Test suite verification

Running `.venv/bin/python -m pytest -q`:

| Metric | Value |
| --- | --- |
| Total tests | **96 passed, 0 failed** |
| Network / API keys required | None (100% offline) |
| Test modules | 12 (`test_checks`, `test_cli`, `test_compare`, `test_dashboard`, `test_dataset`, `test_instrument`, `test_integration`, `test_judge`, `test_pricing`, `test_runner`, `test_store`, `test_tracer`) |

---

## Offline end-to-end demo (`deep_research_agent`)

`examples/offline_demo.py` runs the real project #2 `deep_research_agent`
pipeline (with scripted LLM, Tavily, and Firecrawl transports) over all 6
tasks in `datasets/research_tasks.jsonl`:

1. **`baseline`** — full scripted pipeline producing cited Markdown reports.
2. **`degraded`** — identical pipeline with linked citation markers stripped
   from the final report (`re.sub(r"\[\\\[\d+\\\]\]\([^)]*\)", "", report)`).

### Run comparison summary

| Metric | `baseline` | `degraded` | Delta |
| --- | --- | --- | --- |
| Pass rate | **100% (6/6)** | 0% (0/6) | `-100%` |
| Mean blended score | **0.9375** | 0.6250 | `-0.3125` |
| Agent cost (6 tasks) | `$0.6120` | `$0.6120` | `$+0.0000` |
| Agent cost per task | `$0.1020` | `$0.1020` | `$+0.0000` |
| Avg latency (scripted) | `3ms` | `3ms` | `0ms` |
| Regressions detected | — | **6** | `Verdict: REGRESSION` |

### Per-task breakdown

| Task ID | Topic | Words | Baseline | Degraded | Failed check | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `open-weight-llms` | ml | 141 | PASS (`0.94`, judge 4.5) | FAIL (`0.62`, judge 3.0) | `min_citations` | `regression` |
| `agent-evals` | ml | 145 | PASS (`0.94`, judge 4.5) | FAIL (`0.62`, judge 3.0) | `min_citations` | `regression` |
| `sqlite-observability` | infra | 144 | PASS (`0.94`, judge 4.5) | FAIL (`0.62`, judge 3.0) | `min_citations` | `regression` |
| `context-caching` | ml | 143 | PASS (`0.94`, judge 4.5) | FAIL (`0.62`, judge 3.0) | `min_citations` | `regression` |
| `tool-use-safety` | safety | 144 | PASS (`0.94`, judge 4.5) | FAIL (`0.62`, judge 3.0) | `min_citations` | `regression` |
| `vector-vs-hybrid` | ml | 143 | PASS (`0.94`, judge 4.5) | FAIL (`0.62`, judge 3.0) | `min_citations` | `regression` |

---

## Per-task trace accounting

Each task in the `deep_research_agent` offline run records **11 spans** under
one trace without any modification to project #2:

| Span category | Count / task | Details |
| --- | --- | --- |
| LLM (`messages.create`) | 7 | Plan (1), selection (2), notes (2), coverage (1), report (1) |
| Tool (`tavily.search`) | 2 | One search per sub-question |
| Tool (`firecrawl.fetch`) | 2 | One page fetch per selected source |
| Input tokens | 8,400 | 7 calls × 1,200 input tokens |
| Output tokens | 2,400 | 6 calls × 300 + 1 report call × 600 |
| Cost (`claude-opus-4-8`) | `$0.1020` | `$0.0420` input (`$5/MTok`) + `$0.0600` output (`$25/MTok`) |

Reproduce these exact numbers locally:

```bash
.venv/bin/python examples/offline_demo.py
.venv/bin/python -m evalharness --db demo.db show baseline
.venv/bin/python -m evalharness --db demo.db compare baseline degraded
```
