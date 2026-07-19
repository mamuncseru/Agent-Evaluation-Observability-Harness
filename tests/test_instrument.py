import json
from types import SimpleNamespace

import pytest

from evalharness.storage import TraceStore
from evalharness.tracing import Tracer, instrument_anthropic, instrument_method


@pytest.fixture
def store(tmp_path):
    s = TraceStore(tmp_path / "test.db")
    yield s
    s.close()


@pytest.fixture
def tracer(store):
    return Tracer(store)


def response(text, model="claude-opus-4-8", input_tokens=1200,
             output_tokens=300, cache_read=0, cache_write=0):
    return SimpleNamespace(
        model=model,
        content=[SimpleNamespace(type="text", text=text)],
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=input_tokens,
                              output_tokens=output_tokens,
                              cache_read_input_tokens=cache_read,
                              cache_creation_input_tokens=cache_write))


class ScriptedAnthropic:
    """Duck-typed stand-in for anthropic.Anthropic (same shape as the
    project #2 offline demo uses)."""

    def __init__(self, script):
        self.script = list(script)
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_llm_span_records_usage_and_cost(store, tracer):
    client = instrument_anthropic(ScriptedAnthropic([response("hello")]),
                                  tracer)
    with tracer.trace(agent="a") as t:
        resp = client.messages.create(
            model="claude-opus-4-8", max_tokens=100,
            system="be brief",
            messages=[{"role": "user", "content": "hi"}])
    assert resp.content[0].text == "hello"
    (span,) = store.get_spans(t.trace_id)
    assert span["kind"] == "llm"
    assert span["model"] == "claude-opus-4-8"
    assert span["input_tokens"] == 1200
    assert span["output_tokens"] == 300
    assert span["cost_usd"] == pytest.approx(1200 * 5 / 1e6 + 300 * 25 / 1e6)
    assert span["input"]["system"] == "be brief"
    assert span["input"]["messages"] == [{"role": "user", "content": "hi"}]
    assert span["output"]["text"] == "hello"
    assert span["output"]["stop_reason"] == "end_turn"


def test_llm_span_cache_tokens(store, tracer):
    client = instrument_anthropic(
        ScriptedAnthropic([response("x", cache_read=1000, cache_write=500)]),
        tracer)
    with tracer.trace(agent="a") as t:
        client.messages.create(model="claude-opus-4-8",
                               messages=[{"role": "user", "content": "hi"}])
    (span,) = store.get_spans(t.trace_id)
    assert span["cache_read_tokens"] == 1000
    assert span["cache_write_tokens"] == 500
    expected = (1200 * 5 + 1000 * 5 * 0.1 + 500 * 5 * 1.25 + 300 * 25) / 1e6
    assert span["cost_usd"] == pytest.approx(expected)


def test_llm_error_span_recorded(store, tracer):
    client = instrument_anthropic(
        ScriptedAnthropic([RuntimeError("api down")]), tracer)
    with pytest.raises(RuntimeError):
        with tracer.trace(agent="a") as t:
            client.messages.create(model="m",
                                   messages=[{"role": "user", "content": "q"}])
    (span,) = store.get_spans(t.trace_id)
    assert span["status"] == "error"
    assert "api down" in span["error"]
    assert span["latency_ms"] is not None


def test_instrumented_client_outside_trace_passthrough(store, tracer):
    client = instrument_anthropic(ScriptedAnthropic([response("ok")]), tracer)
    resp = client.messages.create(model="m",
                                  messages=[{"role": "user", "content": "q"}])
    assert resp.content[0].text == "ok"
    assert store.list_traces() == []


def test_structured_request_flagged(store, tracer):
    client = instrument_anthropic(ScriptedAnthropic([response("{}")]), tracer)
    with tracer.trace(agent="a") as t:
        client.messages.create(
            model="m", messages=[{"role": "user", "content": "q"}],
            output_config={"format": {"type": "json_schema", "schema": {}}})
    (span,) = store.get_spans(t.trace_id)
    assert span["input"]["structured"] is True


def test_instrument_method_tool_span(store, tracer):
    class Search:
        def search(self, query, max_results=5):
            return [{"url": "https://e.org", "title": "T"}]

    tool = instrument_method(Search(), "search", tracer)
    with tracer.trace(agent="a") as t:
        results = tool.search("open weight llms", max_results=3)
    assert results[0]["url"] == "https://e.org"
    (span,) = store.get_spans(t.trace_id)
    assert span["kind"] == "tool"
    assert span["name"] == "Search.search"
    assert span["input"] == {"args": ["open weight llms"],
                             "kwargs": {"max_results": 3}}
    assert span["output"] == [{"url": "https://e.org", "title": "T"}]


def test_instrument_method_error(store, tracer):
    class Fetch:
        def fetch(self, url):
            raise ValueError("bad page")

    tool = instrument_method(Fetch(), "fetch", tracer, name="firecrawl.fetch")
    with pytest.raises(ValueError):
        with tracer.trace(agent="a") as t:
            tool.fetch("https://x.org")
    (span,) = store.get_spans(t.trace_id)
    assert span["name"] == "firecrawl.fetch"
    assert span["status"] == "error"


def test_full_trace_totals_via_instrumentation(store, tracer):
    client = instrument_anthropic(
        ScriptedAnthropic([response("a"), response("b")]), tracer)

    class Search:
        def search(self, query):
            return []

    tool = instrument_method(Search(), "search", tracer)
    with tracer.trace(agent="research") as t:
        client.messages.create(model="claude-opus-4-8",
                               messages=[{"role": "user", "content": "1"}])
        tool.search("q")
        client.messages.create(model="claude-opus-4-8",
                               messages=[{"role": "user", "content": "2"}])
    totals = store.trace_totals(t.trace_id)
    assert totals["llm_calls"] == 2
    assert totals["tool_calls"] == 1
    assert totals["input_tokens"] == 2400
    assert totals["cost_usd"] == pytest.approx(
        2 * (1200 * 5 / 1e6 + 300 * 25 / 1e6))
