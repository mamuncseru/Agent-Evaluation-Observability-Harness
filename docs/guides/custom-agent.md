# Instrumenting your own agent

You can connect any Python agent to the harness without editing the agent's
internal code, as long as you can pass its LLM client and tool objects in from
the outside (dependency injection).

---

## 1. Wrap clients and tools

```python
import anthropic
from evalharness.storage import TraceStore
from evalharness.tracing import Tracer, instrument_anthropic, instrument_method

store = TraceStore("harness.db")
tracer = Tracer(store)

# Wrap the Anthropic SDK client in place
client = instrument_anthropic(anthropic.Anthropic(), tracer)

# Wrap any tool method (recorded as kind="tool")
search_tool = instrument_method(MySearchTool(), "search", tracer, name="search.query")
fetch_tool = instrument_method(MyFetcher(), "fetch", tracer, name="http.fetch")
```

If you also want logical agent phases (like planning or synthesis) to appear as
parent spans in the trace tree, wrap them with `@tracer.traced(kind="step")` or
`with tracer.span("step", "plan", input={"question": q}) as sp:`.

---

## 2. Expose a CLI factory

To run your agent with `python -m evalharness run`, write a module that exports
a factory function taking a `Tracer` and returning `agent_fn(task) -> str`:

```python
# my_eval_adapter.py
import anthropic
from evalharness.evals import Task
from evalharness.tracing import Tracer, instrument_anthropic, instrument_method
from my_agent import MyAgent, MySearchTool


def factory(tracer: Tracer):
    client = instrument_anthropic(anthropic.Anthropic(), tracer)
    search = instrument_method(MySearchTool(), "search", tracer, name="my.search")
    agent = MyAgent(client=client, search=search)

    def run_task(task: Task) -> str:
        return agent.answer(task.prompt)

    return run_task
```

Then run it from the repository root:

```bash
.venv/bin/python -m evalharness run \
  --dataset datasets/my_tasks.jsonl \
  --agent my_eval_adapter:factory \
  --agent-name my_agent \
  --label "prompt-v2"
```

Note that `load_agent_factory` inserts `os.getcwd()` onto `sys.path`, so any
module importable from your current working directory works as `--agent`.

---

## 3. Handling errors and long payloads

- **Exceptions:** If `agent_fn(task)` raises an exception, `EvalRunner` marks
  the trace `status="error"`, records the formatted exception on `task_results`,
  sets `passed=False` and `score=0.0`, and continues to the next task.
- **Large outputs:** Span `input` and `output` strings longer than
  `MAX_CAPTURE_CHARS` (`4000`) are truncated automatically in the `spans`
  table, while the full agent answer is preserved in `task_results.output`.
- **Custom span fields:** Inside a manual `with tracer.span(...) as sp:` block,
  call `sp.set(output=..., model=..., input_tokens=..., output_tokens=..., cost_usd=...)`
  to attach any `spans` column.
