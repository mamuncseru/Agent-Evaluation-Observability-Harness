# 03 · Running evals and catching regressions

In this tutorial you will run a baseline and a candidate agent through
`EvalRunner`, diff the two runs with `compare_runs`, and see how the CLI
supports CI regression gating.

---

## 1. Run two versions and compare in Python

Run this snippet from the repository root:

```python
from evalharness.evals import Task
from evalharness.evals.compare import compare_runs, render_markdown
from evalharness.evals.runner import EvalRunner
from evalharness.storage import TraceStore
from evalharness.tracing import Tracer

store = TraceStore(":memory:")
tracer = Tracer(store)
runner = EvalRunner(store, tracer=tracer)
tasks = [
    Task(id="t1", prompt="Define RAG", checks=[{"type": "min_citations", "n": 1}]),
    Task(id="t2", prompt="Define WAL", checks=[{"type": "contains_all", "values": ["write-ahead"]}]),
]

runner.run(tasks, lambda task: "Write-ahead logging improves concurrency [1].",
           agent_name="toy", dataset_name="mini.jsonl", run_id="v1")
runner.run(tasks, lambda task: "Write-ahead logging improves concurrency.",
           agent_name="toy", dataset_name="mini.jsonl", run_id="v2")

cmp = compare_runs(store, "v1", "v2")
print(render_markdown(cmp))
store.close()
```

Real output:

```markdown
# Eval comparison: `v1` → `v2`

| | baseline | candidate | delta |
|---|---|---|---|
| pass rate | 100% (2/2) | 50% (1/2) | -50% |
| agent cost | - | - | - |
| avg latency | 0ms | 0ms | -0ms |

## Regressions (1)

- `t1` — failed checks: min_citations

## Fixes (0)

_none_

## Still failing (0)

_none_

**Verdict: REGRESSION**
```

---

## 2. Gate CI from the CLI

In a CI pipeline, write the baseline and candidate runs into a shared SQLite
file and invoke `compare`:

```bash
# 1. Run the offline demo to create baseline and degraded runs in demo.db
.venv/bin/python examples/offline_demo.py

# 2. List recorded runs
.venv/bin/python -m evalharness --db demo.db runs

# 3. Compare baseline vs. degraded and save the markdown report
.venv/bin/python -m evalharness --db demo.db compare baseline degraded --out report.md
echo "exit code: $?"
```

`evalharness compare` prints `wrote report.md` and exits with status **`1`**
whenever one or more tasks regress (and **`0`** when `regressions` is empty).
You can post `report.md` directly as a pull-request comment and fail the CI
check on non-zero exit.

## Next

Proceed to [Tutorial 04: Exploring traces in the dashboard](dashboard.md).
