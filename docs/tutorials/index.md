# Tutorials

Four hands-on walkthroughs covering the full harness loop—from wrapping an
agent's LLM and tool calls to catching regressions in CI and inspecting traces
in Streamlit. Every snippet runs offline with no API keys required.

| # | Tutorial | You will learn | Time |
| --- | --- | --- | --- |
| 01 | [Tracing LLM and tool calls](tracing.md) | `TraceStore`, ambient `Tracer`, `instrument_anthropic`, `instrument_method`, and `@tracer.traced` | 10 min |
| 02 | [Datasets, checks, and the LLM judge](eval-scoring.md) | JSONL task files, the 9 programmatic checks, structured `LLMJudge`, and blended scoring | 15 min |
| 03 | [Running evals and catching regressions](regression-testing.md) | `EvalRunner`, the `evalharness` CLI, markdown comparison reports, and CI exit codes | 15 min |
| 04 | [Exploring traces in the dashboard](dashboard.md) | Launching Streamlit against `demo.db` and reading all four observability views | 10 min |

All Python snippets assume you run from the repository root with the project
virtual environment (`.venv/bin/python`).
