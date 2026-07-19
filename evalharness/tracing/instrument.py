"""Attach tracing to clients and tools without changing their code.

``instrument_anthropic`` monkey-patches ``client.messages.create`` so every
LLM call inside an active trace records a span with model, token usage (incl.
cache tokens), latency, and estimated cost. It duck-types: anything with a
``.messages.create`` callable works, including scripted fakes in tests.

``instrument_method`` wraps a single method on any object (e.g. a search
tool) as a ``tool`` span. Both are no-ops outside an active trace.
"""

from typing import Any

from .pricing import estimate_cost
from .tracer import Tracer, describe_args


def instrument_anthropic(client: Any, tracer: Tracer,
                         name: str = "messages.create") -> Any:
    """Wrap ``client.messages.create`` with LLM span recording. Returns the
    same client, patched in place."""
    original = client.messages.create

    def create(*args: Any, **kwargs: Any) -> Any:
        with tracer.span("llm", name, input=summarize_request(kwargs)) as sp:
            response = original(*args, **kwargs)
            model = getattr(response, "model", None) or kwargs.get("model")
            usage = getattr(response, "usage", None)
            fields: dict[str, Any] = {
                "model": model,
                "output": summarize_response(response),
            }
            if usage is not None:
                input_tokens = getattr(usage, "input_tokens", 0) or 0
                output_tokens = getattr(usage, "output_tokens", 0) or 0
                cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
                cache_write = getattr(
                    usage, "cache_creation_input_tokens", 0) or 0
                fields.update(
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cache_read_tokens=cache_read,
                    cache_write_tokens=cache_write,
                    cost_usd=estimate_cost(
                        model, input_tokens, output_tokens,
                        cache_read_tokens=cache_read,
                        cache_write_tokens=cache_write))
            sp.set(**fields)
            return response

    client.messages.create = create
    return client


def instrument_method(obj: Any, method: str, tracer: Tracer,
                      kind: str = "tool", name: str | None = None) -> Any:
    """Wrap ``obj.method`` in a span. Returns the same object, patched."""
    original = getattr(obj, method)
    span_name = name or f"{type(obj).__name__}.{method}"

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        with tracer.span(kind, span_name,
                         input=describe_args(args, kwargs)) as sp:
            result = original(*args, **kwargs)
            sp.set(output=result)
            return result

    setattr(obj, method, wrapper)
    return obj


def summarize_request(kwargs: dict) -> dict:
    """A compact, JSON-safe view of a messages.create request."""
    summary: dict[str, Any] = {}
    for key in ("model", "max_tokens", "system"):
        if key in kwargs:
            summary[key] = kwargs[key]
    if "messages" in kwargs:
        summary["messages"] = [
            {"role": m.get("role"), "content": _content_text(m.get("content"))}
            for m in kwargs["messages"]]
    if "output_config" in kwargs:
        summary["structured"] = True
    return summary


def summarize_response(response: Any) -> dict:
    """Stop reason plus concatenated text blocks from a response."""
    texts = []
    for block in getattr(response, "content", []) or []:
        if getattr(block, "type", None) == "text":
            texts.append(getattr(block, "text", ""))
    return {"stop_reason": getattr(response, "stop_reason", None),
            "text": "\n".join(texts)}


def _content_text(content: Any) -> Any:
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # content blocks
        parts = []
        for block in content:
            if isinstance(block, dict):
                parts.append(block.get("text") or block.get("type") or "")
            else:
                parts.append(getattr(block, "text", "")
                             or getattr(block, "type", ""))
        return "\n".join(str(p) for p in parts)
    return repr(content)
