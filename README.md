# evaluation_observability_harness

Project #6 in the `my_ten_agentic_ai` series: an evaluation and observability
harness for agentic AI. Captures full traces (every LLM call, tool call,
tokens, latency, cost) to SQLite, runs agents against task datasets with an
LLM judge plus programmatic checks, compares runs for regressions, and shows
it all in a Streamlit dashboard.

Integrated with the `deep_research_agent` from project #2 as the first
instrumented agent.

Work in progress — see [ROADMAP.md](ROADMAP.md) for the build plan and status.

## Setup

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest   # all tests run offline
```
