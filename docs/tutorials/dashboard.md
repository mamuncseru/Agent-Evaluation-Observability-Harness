# 04 · Exploring traces in the dashboard

In this tutorial you will populate `demo.db` using the offline demo and inspect
traces, costs, eval trends, and run comparisons in the Streamlit dashboard.

---

## 1. Populate `demo.db` and start Streamlit

```bash
.venv/bin/python examples/offline_demo.py
.venv/bin/streamlit run evalharness/dashboard/app.py -- --db demo.db
```

Streamlit starts a local server (usually `http://localhost:8501`). The `--`
separator is required so Streamlit forwards `--db demo.db` to `app.py` rather
than parsing it as a Streamlit flag. Alternatively, set `EVALHARNESS_DB=demo.db`
in your environment.

---

## 2. Walk through the four views

Use the **View** radio buttons in the left sidebar:

### Traces
- Pick any trace from the dropdown (`trace_id[:8]  agent  task=...  [status]`).
- Five summary metrics appear at the top: **LLM calls**, **Tool calls**,
  **Input tokens**, **Output tokens**, and **Cost**.
- **Span tree** renders all spans in chronological order with `· ` indentation
  reflecting `parent_id` nesting, alongside `kind`, `status`, `latency`,
  `model`, token counts, and `cost`.
- **Span detail** lets you select any span and inspect its JSON `input` and
  `output` payloads side by side.

### Costs
- Top-line metrics: **Total cost**, **LLM calls**, **Tool calls**, and total
  **Tokens** across the database.
- Horizontal bar charts for **Cost by model** and **Cost by agent**.
- **Most expensive traces** table listing the top 15 traces sorted by USD spend.

### Evals
- **Pass-rate trend** line chart ordered chronologically by `created_at`, plus
  a summary table of every run (`run_id`, `dataset`, `label`, `passed`,
  `tasks`, `pass_rate`, `cost_usd`).
- **Run detail** selects one run and displays per-task verdict, score, failed
  checks, judge verdict, cost, latency, and error.
- **Task detail** lets you expand the full Markdown **Agent output**, inspect
  the per-check table, and expand the raw **Judge detail** JSON.

### Compare
- Pick a **Baseline** run and a **Candidate** run from the two dropdowns.
- Renders the full Markdown comparison report (`render_markdown`) plus a
  per-task table showing `status` (`regression`, `fixed`, `pass`, `fail`) and
  `score Δ`.

---

## 3. Clean up

`demo.db` is listed in `.gitignore` (`*.db`), so you can delete it at any time
without affecting git status:

```bash
rm -f demo.db demo.db-wal demo.db-shm
```
