"""Ambient tracing: traces and nested spans via contextvars.

A ``Tracer`` opens traces; inside an active trace, ``span()`` (or the
``@tracer.traced`` decorator) records nested spans. The active trace/span is
tracked with contextvars, so instrumented clients (see ``instrument.py``)
need no plumbing — they call ``tracer.span(...)`` and land under whatever
trace happens to be open. Outside a trace, spans are no-ops, so instrumented
objects stay usable in untraced code paths.

Span inputs/outputs are stored as JSON with long strings truncated: traces
are for debugging and cost accounting, not archival of full page contents.
"""

import functools
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Iterator

from ..storage import TraceStore

MAX_CAPTURE_CHARS = 4000

_current_trace: ContextVar["TraceHandle | None"] = ContextVar(
    "evalharness_trace", default=None)
_current_span: ContextVar[str | None] = ContextVar(
    "evalharness_span", default=None)


def truncate(value: Any, max_chars: int = MAX_CAPTURE_CHARS) -> Any:
    """Recursively clip long strings so span payloads stay small."""
    if isinstance(value, str):
        if len(value) > max_chars:
            return value[:max_chars] + f"... [truncated {len(value)} chars]"
        return value
    if isinstance(value, dict):
        return {k: truncate(v, max_chars) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [truncate(v, max_chars) for v in value]
    return value


def current_trace() -> "TraceHandle | None":
    return _current_trace.get()


class SpanHandle:
    """Mutable record for an in-flight span; ``set()`` attaches fields."""

    def __init__(self, span_id: str | None) -> None:
        self.span_id = span_id
        self.fields: dict[str, Any] = {}

    @property
    def active(self) -> bool:
        return self.span_id is not None

    def set(self, **fields: Any) -> None:
        self.fields.update(fields)


class TraceHandle:
    def __init__(self, trace_id: str, agent: str) -> None:
        self.trace_id = trace_id
        self.agent = agent


class Tracer:
    def __init__(self, store: TraceStore) -> None:
        self.store = store

    # -- traces ------------------------------------------------------------

    @contextmanager
    def trace(self, agent: str, task_id: str | None = None,
              eval_run_id: str | None = None,
              metadata: dict | None = None) -> Iterator[TraceHandle]:
        handle = TraceHandle(trace_id=uuid.uuid4().hex, agent=agent)
        self.store.start_trace(handle.trace_id, agent=agent, task_id=task_id,
                               eval_run_id=eval_run_id, metadata=metadata)
        token = _current_trace.set(handle)
        try:
            yield handle
        except BaseException as e:
            self.store.end_trace(handle.trace_id, status="error",
                                 error=f"{type(e).__name__}: {e}")
            raise
        else:
            self.store.end_trace(handle.trace_id, status="ok")
        finally:
            _current_trace.reset(token)

    # -- spans -------------------------------------------------------------

    @contextmanager
    def span(self, kind: str, name: str,
             input: Any = None) -> Iterator[SpanHandle]:
        trace = _current_trace.get()
        if trace is None:  # no active trace: record nothing
            yield SpanHandle(span_id=None)
            return

        handle = SpanHandle(span_id=uuid.uuid4().hex)
        parent_id = _current_span.get()
        token = _current_span.set(handle.span_id)
        started = time.time()
        status, error = "ok", None
        try:
            yield handle
        except BaseException as e:
            status, error = "error", f"{type(e).__name__}: {e}"
            raise
        finally:
            _current_span.reset(token)
            ended = time.time()
            self.store.add_span({
                "span_id": handle.span_id,
                "trace_id": trace.trace_id,
                "parent_id": parent_id,
                "kind": kind,
                "name": name,
                "started_at": started,
                "ended_at": ended,
                "latency_ms": (ended - started) * 1000,
                "status": status,
                "error": error,
                "input": truncate(input),
                **{k: (truncate(v) if k in ("input", "output") else v)
                   for k, v in handle.fields.items()},
            })

    def traced(self, kind: str = "step",
               name: str | None = None) -> Callable:
        """Decorator: run the function inside a span, capturing args/result."""
        def decorator(fn: Callable) -> Callable:
            span_name = name or fn.__qualname__

            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                with self.span(kind, span_name,
                               input=describe_args(args, kwargs)) as sp:
                    result = fn(*args, **kwargs)
                    sp.set(output=result if _jsonable(result) else repr(result))
                    return result
            return wrapper
        return decorator


def describe_args(args: tuple, kwargs: dict) -> dict:
    described: dict[str, Any] = {}
    if args:
        described["args"] = [a if _jsonable(a) else repr(a) for a in args]
    if kwargs:
        described["kwargs"] = {k: (v if _jsonable(v) else repr(v))
                               for k, v in kwargs.items()}
    return described


def _jsonable(value: Any) -> bool:
    if value is None or isinstance(value, (str, int, float, bool)):
        return True
    if isinstance(value, dict):
        return all(isinstance(k, str) and _jsonable(v)
                   for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return all(_jsonable(v) for v in value)
    return False
