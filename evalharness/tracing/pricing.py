"""Model pricing table and cost estimation.

Prices are USD per million tokens (input, output), cached from the Anthropic
docs 2026-06. Cache reads bill at ~0.1x the input price and cache writes at
~1.25x (5-minute TTL). ``usage.input_tokens`` on an API response already
excludes cached tokens, so the four components are simply additive.

Unknown models return ``None`` — a span without a cost is preferable to a
silently wrong one.
"""

# alias -> (input $/MTok, output $/MTok)
PRICES: dict[str, tuple[float, float]] = {
    "claude-fable-5": (10.0, 50.0),
    "claude-mythos-5": (10.0, 50.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-opus-4-7": (5.0, 25.0),
    "claude-opus-4-6": (5.0, 25.0),
    "claude-opus-4-5": (5.0, 25.0),
    "claude-opus-4-1": (5.0, 25.0),
    "claude-sonnet-5": (3.0, 15.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-sonnet-4-5": (3.0, 15.0),
    "claude-haiku-4-5": (1.0, 5.0),
}

CACHE_READ_MULTIPLIER = 0.1
CACHE_WRITE_MULTIPLIER = 1.25


def resolve_prices(model: str | None) -> tuple[float, float] | None:
    """Match a model id to its price row.

    Tolerates provider prefixes ("anthropic.claude-opus-4-8") and date
    suffixes ("claude-haiku-4-5-20251001") via longest-alias prefix match.
    """
    if not model:
        return None
    name = model.split(".", 1)[1] if model.startswith("anthropic.") else model
    if name in PRICES:
        return PRICES[name]
    for alias in sorted(PRICES, key=len, reverse=True):
        if name.startswith(alias):
            return PRICES[alias]
    return None


def estimate_cost(model: str | None, input_tokens: int = 0,
                  output_tokens: int = 0, cache_read_tokens: int = 0,
                  cache_write_tokens: int = 0) -> float | None:
    prices = resolve_prices(model)
    if prices is None:
        return None
    input_price, output_price = prices
    return (
        input_tokens * input_price
        + cache_read_tokens * input_price * CACHE_READ_MULTIPLIER
        + cache_write_tokens * input_price * CACHE_WRITE_MULTIPLIER
        + output_tokens * output_price
    ) / 1_000_000
