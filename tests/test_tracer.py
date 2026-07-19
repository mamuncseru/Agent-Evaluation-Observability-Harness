import pytest

from evalharness.storage import TraceStore
from evalharness.tracing import Tracer, current_trace, truncate


@pytest.fixture
def store(tmp_path):
    s = TraceStore(tmp_path / "test.db")
    yield s
    s.close()


@pytest.fixture
def tracer(store):
    return Tracer(store)


def test_trace_records_ok_status(store, tracer):
    with tracer.trace(agent="a", task_id="q1") as t:
        assert current_trace() is t
    assert current_trace() is None
    trace = store.get_trace(t.trace_id)
    assert trace["status"] == "ok"
    assert trace["task_id"] == "q1"


def test_trace_records_error_and_reraises(store, tracer):
    with pytest.raises(ValueError):
        with tracer.trace(agent="a") as t:
            raise ValueError("boom")
    trace = store.get_trace(t.trace_id)
    assert trace["status"] == "error"
    assert "ValueError: boom" in trace["error"]


def test_span_nesting_parent_ids(store, tracer):
    with tracer.trace(agent="a") as t:
        with tracer.span("step", "outer") as outer:
            with tracer.span("tool", "inner") as inner:
                pass
        with tracer.span("llm", "sibling"):
            pass
    spans = {s["name"]: s for s in store.get_spans(t.trace_id)}
    assert spans["outer"]["parent_id"] is None
    assert spans["inner"]["parent_id"] == outer.span_id
    assert spans["sibling"]["parent_id"] is None
    assert inner.span_id != outer.span_id


def test_span_latency_and_fields(store, tracer):
    with tracer.trace(agent="a") as t:
        with tracer.span("llm", "call", input={"prompt": "hi"}) as sp:
            sp.set(output={"text": "yo"}, model="m", input_tokens=7,
                   output_tokens=3, cost_usd=0.001)
    (span,) = store.get_spans(t.trace_id)
    assert span["latency_ms"] >= 0
    assert span["input"] == {"prompt": "hi"}
    assert span["output"] == {"text": "yo"}
    assert span["model"] == "m"
    assert span["input_tokens"] == 7
    assert span["cost_usd"] == 0.001


def test_span_error_recorded_and_reraised(store, tracer):
    with pytest.raises(RuntimeError):
        with tracer.trace(agent="a") as t:
            with tracer.span("tool", "search"):
                raise RuntimeError("down")
    (span,) = store.get_spans(t.trace_id)
    assert span["status"] == "error"
    assert "RuntimeError: down" in span["error"]
    # the trace itself also errors
    assert store.get_trace(t.trace_id)["status"] == "error"


def test_span_outside_trace_is_noop(store, tracer):
    with tracer.span("tool", "search") as sp:
        sp.set(output="ignored")
    assert not sp.active
    assert store.list_traces() == []


def test_traced_decorator(store, tracer):
    @tracer.traced(kind="tool", name="add")
    def add(a, b, scale=1):
        return (a + b) * scale

    with tracer.trace(agent="a") as t:
        assert add(2, 3, scale=10) == 50
    (span,) = store.get_spans(t.trace_id)
    assert span["kind"] == "tool"
    assert span["name"] == "add"
    assert span["input"] == {"args": [2, 3], "kwargs": {"scale": 10}}
    assert span["output"] == 50


def test_traced_decorator_non_jsonable_repr(store, tracer):
    class Thing:
        def __repr__(self):
            return "<Thing>"

    @tracer.traced()
    def make():
        return Thing()

    with tracer.trace(agent="a") as t:
        make()
    (span,) = store.get_spans(t.trace_id)
    assert span["output"] == "<Thing>"


def test_truncate_clips_long_strings():
    clipped = truncate({"page": "x" * 10_000, "n": 5}, max_chars=100)
    assert clipped["n"] == 5
    assert len(clipped["page"]) < 200
    assert "truncated 10000 chars" in clipped["page"]


def test_span_input_truncated_in_store(store, tracer):
    with tracer.trace(agent="a") as t:
        with tracer.span("tool", "fetch", input={"page": "y" * 10_000}):
            pass
    (span,) = store.get_spans(t.trace_id)
    assert "truncated" in span["input"]["page"]
