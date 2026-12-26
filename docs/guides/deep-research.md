# Deep Research Agent integration

`evalharness/integrations/deep_research.py` connects the harness to the
`deep_research_agent` from project #2 in the `my_ten_agentic_ai` series without
modifying a single line of that repository.

---

## How it locates project #2

By default, `_import_dra()` looks for a sibling directory:

```text
../deep_research_agent
```

Override that location with the `DRA_PATH` environment variable if you cloned
the two repositories into different folders:

```bash
export DRA_PATH=/path/to/deep_research_agent
```

The adapter appends `DRA_PATH` to `sys.path` (rather than inserting at index 0)
so project #2's own `examples/` and `conftest.py` never shadow `evalharness`.

---

## Two CLI-ready factories

| Factory | Target string | Requirements | Use case |
| --- | --- | --- | --- |
| Live | `evalharness.integrations.deep_research:factory` | `ANTHROPIC_API_KEY`, `TAVILY_API_KEY`, `FIRECRAWL_API_KEY` | Real web-research evaluation runs |
| Offline | `evalharness.integrations.deep_research:offline_factory` | None (scripted transports) | Keyless testing, demos, CI smoke tests |

Both factories wrap:

- `anthropic.Anthropic` (or `ScriptedAnthropic`) via `instrument_anthropic`
- `TavilySearch.search` (or `ScriptedSearch.search`) via `instrument_method(..., name="tavily.search")`
- `FirecrawlFetch.fetch` (or `ScriptedFetch.fetch`) via `instrument_method(..., name="firecrawl.fetch")`

---

## Running live vs. offline

Offline (no keys):

```bash
.venv/bin/python -m evalharness --db test.db run \
  --dataset datasets/research_tasks.jsonl \
  --agent evalharness.integrations.deep_research:offline_factory \
  --agent-name deep_research_agent \
  --run-id offline-check \
  --no-judge
```

Live (requires `ANTHROPIC_API_KEY`, `TAVILY_API_KEY`, `FIRECRAWL_API_KEY`):

```bash
.venv/bin/python -m evalharness run \
  --dataset datasets/research_tasks.jsonl \
  --agent evalharness.integrations.deep_research:factory \
  --agent-name deep_research_agent \
  --label "live baseline"
```

Use `--limit 1` when testing a live run for the first time to avoid running all
6 research tasks before verifying keys and output formatting.
