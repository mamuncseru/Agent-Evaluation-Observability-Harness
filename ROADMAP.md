# Roadmap — evaluation_observability_harness

An evaluation and observability harness for agentic AI: full-fidelity tracing
(every LLM call, tool call, tokens, latency, cost) into SQLite, an eval runner
that scores agents with programmatic checks plus an LLM judge, regression
comparison between eval runs, and a Streamlit dashboard. Integrated with the
`deep_research_agent` from project #2 as the first instrumented agent.

One commit per phase; each phase is checked off in the commit that completes it.

## Phases

- [x] **Phase 1 — Scaffold + trace store.** Project layout, venv, requirements,
  SQLite schema (`traces`, `spans`, `eval_runs`, `task_results`) with a
  `TraceStore` API for writes and queries. Tests for CRUD and querying.
- [x] **Phase 2 — Tracing core.** `Tracer` with ambient (contextvars) trace and
  span nesting, `@traced` decorator and `span()` context manager,
  `instrument_anthropic()` wrapping `messages.create` (model, tokens, cache
  tokens, latency, cost via a pricing table), `instrument_method()` for tool
  calls. Tests with scripted clients — no network.
- [ ] **Phase 3 — Datasets + programmatic checks.** JSONL task dataset format
  (id, prompt, checks, rubric), check registry (`contains_all`, `contains_any`,
  `not_contains`, `regex`, `min_words`, `max_words`, `min_citations`,
  `has_heading`, `json_valid`). Tests per check.
- [ ] **Phase 4 — LLM judge.** Rubric-based judge on the Anthropic SDK
  (structured outputs, adaptive thinking, default `claude-opus-4-8`), returning
  per-criterion scores, verdict, reasoning, and judge token usage. Injectable
  client for offline tests.
- [ ] **Phase 5 — Eval runner + CLI.** Runs an agent callable over a dataset,
  one trace per task, applies checks + judge, persists `eval_runs` /
  `task_results` with denormalized cost/latency/tokens. `python -m evalharness
  run ...` CLI. End-to-end offline tests.
- [ ] **Phase 6 — Regression comparison.** Compare two eval runs: pass-rate
  delta, per-task regressions/fixes, cost and latency deltas, markdown report.
  `python -m evalharness compare RUN_A RUN_B`. Tests.
- [ ] **Phase 7 — deep_research_agent integration.** Adapter that builds the
  project #2 research agent with an instrumented Anthropic client and traced
  Tavily/Firecrawl tools (no changes to project #2), a research task dataset,
  and an offline scripted demo (`examples/offline_demo.py`) producing a real
  eval run in SQLite without API keys. Live mode uses env API keys when set.
- [ ] **Phase 8 — Streamlit dashboard.** Trace explorer (span tree with
  latency/tokens/cost, expandable inputs/outputs), cost breakdown (by model,
  by span kind, per trace), eval pass-rate trends across runs, run comparison
  view. `streamlit.testing.AppTest` tests. Final README.

## Conventions

- Python 3.11, per-project `.venv` (`python3.11 -m venv .venv`).
- All tests run offline (scripted/fake clients); live runs require
  `ANTHROPIC_API_KEY` (+ `TAVILY_API_KEY`, `FIRECRAWL_API_KEY` for research
  tasks).
- Default model `claude-opus-4-8`; pricing table lives in
  `evalharness/tracing/pricing.py`.
- SQLite DB default path: `harness.db` (override with `EVALHARNESS_DB`).
