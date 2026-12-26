# 01 · Tracing LLM and tool calls

In this tutorial you will wrap a client and a search tool from the outside,
nest them inside a logical `@tracer.traced` step, and inspect the resulting
span tree and cost totals in SQLite—without any network calls or API keys.

---

## 1. Wrap a client, a tool, and a step

`instrument_anthropic()` monkey-patches `client.messages.create` in place and
duck-types any object with that method. `instrument_method()` wraps a single
method on any tool object. Both automatically attach to whichever trace is
active in `contextvars`.

Run this script from the repository root with `.venv/bin/python`:

```python
from types import SimpleNamespace
from evalharness.storage import TraceStore
from evalharness.tracing import Tracer, instrument_anthropic, instrument_method

store = TraceStore(":memory:")
tracer = Tracer(store)

class FakeAnthropic:
    def __init__(self):
        self.messages = SimpleNamespace(create=self._create)
    def _create(self, **kwargs):
        return SimpleNamespace(
            model=kwargs.get("model", "claude-opus-4-8"),
            content=[SimpleNamespace(type="text", text="SQLite stores traces locally [1].")],
            stop_reason="end_turn",
            usage=SimpleNamespace(
                input_tokens=1000, output_tokens=200,
                cache_read_input_tokens=400, cache_creation_input_tokens=0,
            ),
        )

class FakeSearch:
    def search(self, query: str) -> list[dict]:
        return [{"title": "SQLite Docs", "url": "https://sqlite.org"}]

client = instrument_anthropic(FakeAnthropic(), tracer)
search = instrument_method(FakeSearch(), "search", tracer, name="web.search")

@tracer.traced(kind="step", name="answer_question")
def answer(question: str) -> str:
    hits = search.search(question)
    resp = client.messages.create(
        model="claude-opus-4-8",
        max_tokens=256,
        messages=[{"role": "user", "content": f"{question} ({hits[0]['url']})"}],
    )
    return resp.content[0].text

with tracer.trace(agent="demo_agent", task_id="q1") as t:
    out = answer("Why SQLite?")

for sp in store.get_spans(t.trace_id):
    parent = sp["parent_id"][:6] if sp["parent_id"] else "root  "
    cost = f"${sp['cost_usd']:.5f}" if sp["cost_usd"] is not None else "-"
    print(f"{sp['span_id'][:6]}  parent={parent}  kind={sp['kind']:<4}  name={sp['name']:<16}  cost={cost}")
print("totals:", store.trace_totals(t.trace_id))
store.close()
```

Real output:

```text
5d3468  parent=root    kind=step  name=answer_question   cost=-
76df97  parent=5d3468  kind=tool  name=web.search        cost=-
c5183e  parent=5d3468  kind=llm   name=messages.create   cost=$0.01020
totals: {'input_tokens': 1000, 'output_tokens': 200, 'cost_usd': 0.0102, 'llm_calls': 1, 'tool_calls': 1}
```

---

## 2. Why the cost is `$0.01020`

For `claude-opus-4-8` (`$5/MTok` input, `$25/MTok` output, cache reads at
`0.1x` input price):

- Input tokens: \(1{,}000 \times \$5 / 10^6 = \$0.00500\)
- Cache read tokens: \(400 \times \$5 \times 0.1 / 10^6 = \$0.00020\)
- Output tokens: \(200 \times \$25 / 10^6 = \$0.00500\)
- Total: **\$0.01020**

---

## 3. Calling instrumented objects outside a trace

If you call `answer("Why SQLite?")` **outside** `with tracer.trace(...):`,
`tracer.span(...)` sees `_current_trace.get() is None` and yields an inactive
`SpanHandle`. The call executes normally and writes zero rows to SQLite, so
instrumented clients never break untraced code paths.

## Next

Proceed to [Tutorial 02: Datasets, checks, and the LLM judge](eval-scoring.md).
