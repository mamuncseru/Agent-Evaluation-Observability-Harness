# Roadmap

All 8 phases planned for the Evaluation and Observability Harness are complete,
with one commit per phase and 96 offline tests passing. The original build log
is kept in `ROADMAP.md` at the repository root.

| Phase | Milestone | Key files | Status |
| --- | --- | --- | --- |
| 1 | Scaffold + SQLite `TraceStore` (`traces`, `spans`, `eval_runs`, `task_results`) | `evalharness/storage/db.py`, `tests/test_store.py` | ✅ Done |
| 2 | Ambient `Tracer` (`contextvars`), `@traced`, `instrument_anthropic`, `instrument_method`, pricing table | `evalharness/tracing/{tracer,instrument,pricing}.py` | ✅ Done |
| 3 | JSONL task datasets + 9 programmatic checks | `evalharness/evals/{dataset,checks}.py` | ✅ Done |
| 4 | Rubric-based `LLMJudge` (structured outputs, adaptive thinking, `claude-opus-4-8`) | `evalharness/evals/judge.py`, `tests/test_judge.py` | ✅ Done |
| 5 | `EvalRunner` + CLI (`run`, `runs`, `show`) | `evalharness/evals/runner.py`, `evalharness/cli.py` | ✅ Done |
| 6 | Regression comparison (`compare_runs`, markdown report, CI exit code) | `evalharness/evals/compare.py`, `tests/test_compare.py` | ✅ Done |
| 7 | `deep_research_agent` adapter (live + offline), `research_tasks.jsonl`, `examples/offline_demo.py` | `evalharness/integrations/deep_research.py`, `examples/offline_demo.py` | ✅ Done |
| 8 | Streamlit dashboard (Traces, Costs, Evals, Compare) + `AppTest` suite | `evalharness/dashboard/app.py`, `tests/test_dashboard.py` | ✅ Done |

## Project conventions

- **Python 3.11** with a per-project `.venv` (`python3.11 -m venv .venv`).
- **Offline-first testing:** all 96 tests run without network access or API
  keys by injecting scripted clients.
- **Default model:** `claude-opus-4-8`, priced in
  `evalharness/tracing/pricing.py`.
- **Database path:** `harness.db` by default; override via `--db` or the
  `EVALHARNESS_DB` environment variable.
