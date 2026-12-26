# Concepts

This page explains the four architectural ideas behind the harness:
outside-in ambient tracing, the SQLite schema, two-stage scoring, and
regression classification.

---

## 1. Ambient tracing via `contextvars`

Instrumenting an agent normally forces you to thread a `trace_id` or `logger`
parameter through every helper function. `evalharness.tracing.tracer` avoids
that by storing the active trace and active parent span in two Python
`ContextVar`s:

- `_current_trace` — the `TraceHandle` opened by `with tracer.trace(...):`
- `_current_span` — the `span_id` of the innermost active `with tracer.span(...):`

When `instrument_anthropic(client, tracer)` wraps `client.messages.create` or
`instrument_method(obj, method, tracer)` wraps a tool call:

1. If a trace is active, the wrapper opens a child span whose `parent_id` is
   `_current_span.get()`, records start/end timestamps, latency, inputs,
   outputs, token counts, and estimated USD cost, and writes the finished span
   to `TraceStore` in a `finally` block (so failed calls still record
   `status="error"` and their exception message).
2. If **no** trace is active, `tracer.span(...)` yields an inactive
   `SpanHandle(span_id=None)` and records nothing. Instrumented clients remain
   safe to call in untraced code paths.

To keep SQLite small, `truncate()` clips strings inside span `input` and
`output` payloads to `MAX_CAPTURE_CHARS = 4000` characters recursively across
dicts and lists.

---

## 2. Single-file SQLite schema

`evalharness/storage/db.py` enables WAL mode (`PRAGMA journal_mode=WAL`) and
creates four tables in one database file:

```mermaid
erDiagram
  eval_runs ||--o{ task_results : has
  eval_runs ||--o{ traces : links
  traces ||--o{ spans : contains
  traces ||--o| task_results : summarizes
```

| Table | Primary key | Purpose |
| --- | --- | --- |
| `traces` | `trace_id` | One row per agent invocation (`agent`, `task_id`, `eval_run_id`, `status`, `error`, `metadata`) |
| `spans` | `span_id` | One row per LLM call, tool call, or `@traced` step (`parent_id`, `kind`, `name`, `latency_ms`, `model`, token counts, `cost_usd`, JSON `input`/`output`). Indexed on `(trace_id, started_at)`. |
| `eval_runs` | `run_id` | One row per dataset sweep (`dataset`, `agent`, `created_at`, `metadata`) |
| `task_results` | `(run_id, task_id)` | Per-task verdict, blended `score`, `checks` JSON, `judge` JSON, `output`, `error`, plus denormalized `latency_ms`, `cost_usd`, `input_tokens`, `output_tokens` |

Denormalizing cost, latency, and token totals onto `task_results` means run
summaries, regression diffs, and dashboard trend charts never need to join the
`spans` table.

---

## 3. Two-stage scoring: checks + LLM judge

Every task in a JSONL dataset can declare `checks` (deterministic) and `rubric`
(semantic). They are independent and complementary:

### Programmatic checks (`evals/checks.py`)

Checks run in microseconds with zero API cost and catch structural regressions
before the judge is consulted. Unknown check types fail loudly rather than
silently passing.

| Check type | Required keys | Optional keys | Passes when |
| --- | --- | --- | --- |
| `contains_all` | `values` (list) | `case_sensitive` (bool) | Every string appears in the output |
| `contains_any` | `values` (list) | `case_sensitive` (bool) | At least one string appears |
| `not_contains` | `values` (list) | `case_sensitive` (bool) | None of the banned strings appear |
| `regex` | `pattern` (str) | — | `re.search(..., re.MULTILINE)` matches |
| `min_words` | `n` (int) | — | `len(output.split()) >= n` |
| `max_words` | `n` (int) | — | `len(output.split()) <= n` |
| `min_citations` | `n` (int) | — | At least `n` distinct `[1]`, `[2]`, ... markers (also handles escaped `[\[1\]](url)`) |
| `has_heading` | — | `level` (int, 1–6) | Output contains a Markdown heading (`#` … `######`, or exact level) |
| `json_valid` | — | — | `json.loads(output)` succeeds |

### Rubric-based LLM judge (`evals/judge.py`)

When a task has a non-empty `rubric` and a judge is configured, `LLMJudge`
calls `client.messages.create` with:

- Model: `claude-opus-4-8` by default (`DEFAULT_JUDGE_MODEL`)
- Adaptive thinking: `thinking={"type": "adaptive"}`
- Structured output schema (`output_config.format.json_schema`) enforcing:
  - `criteria`: array of `{criterion, score ∈ {1..5}, justification}`
  - `verdict`: `"pass"` or `"fail"`
  - `reasoning`: overall explanation

Judge token usage and estimated cost are stored inside the `judge` JSON
payload so agent spend (`task_results.cost_usd`) and evaluation spend remain
separate and auditable.

### Pass/fail and blended score semantics

In `EvalRunner`:

- **Pass condition:** every programmatic check passes **and** the judge (if
  consulted) returns `verdict == "pass"`. An unhandled agent exception or a
  `JudgeError` records a failed task without crashing the rest of the run.
- **Blended score (`0.0` to `1.0`):** the arithmetic mean of whichever
  components are present:
  - Check pass fraction: \(\frac{\text{checks passed}}{\text{total checks}}\)
  - Normalized judge score: \(\frac{\text{avg\_score} - 1}{4}\) (mapping 1–5 onto 0–1; `0.0` on judge error)
  - If a task has neither checks nor a judge result, the score is `1.0` on pass
    and `0.0` on fail.

For example, in `examples/offline_demo.py`, a baseline task passes 4/4 checks
(\(1.0\)) and gets judge scores `[5, 4]` (average \(4.5 \rightarrow 0.875\)),
giving a blended score of \(\frac{1.0 + 0.875}{2} = 0.9375\) (displayed as
`0.94`). When citations are stripped, 3/4 checks pass (\(0.75\)) and the judge
gives `[2, 4]` (average \(3.0 \rightarrow 0.50\)), giving a blended score of
\(\frac{0.75 + 0.50}{2} = 0.625\) (displayed as `0.62`).

---

## 4. Regression classification

`compare_runs(store, run_a, run_b)` treats `run_a` as the baseline and `run_b`
as the candidate, classifying each task into one of six states:

| Baseline (`run_a`) | Candidate (`run_b`) | Status |
| --- | --- | --- |
| Pass | Fail | `regression` |
| Fail | Pass | `fixed` |
| Pass | Pass | `pass` |
| Fail | Fail | `fail` |
| Missing | Present | `added` |
| Present | Missing | `removed` |

The CLI `compare` command prints `render_markdown(comparison)` and returns exit
code `1` whenever `len(comparison["regressions"]) > 0`.
