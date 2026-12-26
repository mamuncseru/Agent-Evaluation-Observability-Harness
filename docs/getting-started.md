# Getting Started

This page takes you from a fresh clone to a full offline evaluation run, a
regression comparison report, and a working Streamlit dashboard. Nothing here
requires API keys or external services.

---

## Requirements

- **Python 3.11 or later** (developed on 3.11 with a per-project `.venv`).
- Core dependencies in `requirements.txt`: `anthropic`, `requests`,
  `python-dotenv`, `streamlit`, `pandas`, `pytest`.
- SQLite is part of the Python standard library; no database server is needed.

## Install

```bash
git clone https://github.com/mamuncseru/Agent-Evaluation-Observability-Harness.git
cd Agent-Evaluation-Observability-Harness

python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

There is no separate package installation step; run commands from the
repository root using `.venv/bin/python`.

---

## Step 1: Run the test suite

```bash
.venv/bin/python -m pytest -q
```

You should see **96 passed**. Every test runs completely offline using scripted
clients and temporary SQLite databases, covering:

- `tests/test_store.py` — SQLite schema, CRUD, and trace/run summaries.
- `tests/test_tracer.py` & `tests/test_instrument.py` — ambient `contextvars`
  nesting, payload truncation, `instrument_anthropic`, `instrument_method`.
- `tests/test_pricing.py` — model alias resolution and cache-aware cost math.
- `tests/test_dataset.py`, `tests/test_checks.py`, `tests/test_judge.py` —
  JSONL loading, all 9 programmatic checks, and structured-output judge parsing.
- `tests/test_runner.py`, `tests/test_cli.py`, `tests/test_compare.py` —
  `EvalRunner`, CLI subcommands, and regression classification.
- `tests/test_integration.py` — end-to-end scripted `deep_research_agent` run.
- `tests/test_dashboard.py` — all four Streamlit views via
  `streamlit.testing.v1.AppTest`.

---

## Step 2: Run the offline end-to-end demo

```bash
.venv/bin/python examples/offline_demo.py
```

This runs the project #2 `deep_research_agent` pipeline (using scripted LLM and
search/fetch transports) over the 6 tasks in `datasets/research_tasks.jsonl`
twice—first as `baseline`, then as `degraded` with citations stripped—and
writes everything to `demo.db`:

```text
Baseline run (full scripted research pipeline):
  [PASS] open-weight-llms  score=0.94  $0.1020  4ms
  [PASS] agent-evals  score=0.94  $0.1020  3ms
  [PASS] sqlite-observability  score=0.94  $0.1020  3ms
  [PASS] context-caching  score=0.94  $0.1020  3ms
  [PASS] tool-use-safety  score=0.94  $0.1020  3ms
  [PASS] vector-vs-hybrid  score=0.94  $0.1020  3ms

Candidate run (degraded: citations stripped from reports):
  [FAIL] open-weight-llms  score=0.62  $0.1020  3ms
  ...
```

Followed by the markdown regression report showing `pass rate: 100% (6/6) -> 0% (0/6)`
and `**Verdict: REGRESSION**`.

---

## Step 3: Inspect the database from the CLI

```bash
.venv/bin/python -m evalharness --db demo.db runs
.venv/bin/python -m evalharness --db demo.db show baseline
.venv/bin/python -m evalharness --db demo.db compare baseline degraded
```

`compare` exits with code `1` when regressions are present and `0` otherwise,
so it can be wired directly into a CI job.

---

## Step 4: Launch the Streamlit dashboard

```bash
.venv/bin/streamlit run evalharness/dashboard/app.py -- --db demo.db
```

Notice the `--` separator before `--db demo.db`: Streamlit forwards arguments
after `--` to `app.py`. You can also set `EVALHARNESS_DB=demo.db` instead of
passing `--db`.

---

## Live research runs (optional)

To evaluate the live `deep_research_agent` against real APIs, set
`ANTHROPIC_API_KEY`, `TAVILY_API_KEY`, and `FIRECRAWL_API_KEY` and run:

```bash
.venv/bin/python -m evalharness run \
  --dataset datasets/research_tasks.jsonl \
  --agent evalharness.integrations.deep_research:factory \
  --agent-name deep_research_agent --label "live baseline"
```

The rubric LLM judge (`claude-opus-4-8` by default) activates automatically
whenever an Anthropic client can be constructed. Pass `--no-judge` to score
with programmatic checks alone.

---

## What next

- See the full architecture and CLI pipeline in the
  [End-to-End Guide](end-to-end.md).
- Follow the four hands-on [Tutorials](tutorials/index.md).
- Read [Concepts](concepts.md) for the schema, ambient tracing, and scoring
  model.
