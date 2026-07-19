import pytest

from evalharness.tracing import estimate_cost, resolve_prices


def test_known_model():
    assert resolve_prices("claude-opus-4-8") == (5.0, 25.0)
    assert resolve_prices("claude-haiku-4-5") == (1.0, 5.0)


def test_date_suffix_prefix_match():
    assert resolve_prices("claude-haiku-4-5-20251001") == (1.0, 5.0)


def test_bedrock_provider_prefix():
    assert resolve_prices("anthropic.claude-opus-4-8") == (5.0, 25.0)


def test_sonnet_5_not_confused_with_sonnet_4x():
    assert resolve_prices("claude-sonnet-5") == (3.0, 15.0)
    assert resolve_prices("claude-sonnet-4-6") == (3.0, 15.0)


def test_unknown_model_returns_none():
    assert resolve_prices("gpt-oss-120b") is None
    assert resolve_prices(None) is None
    assert estimate_cost("mystery-model", 1000, 1000) is None


def test_cost_math():
    # 1M input + 1M output on opus 4.8 = $5 + $25
    assert estimate_cost("claude-opus-4-8", 1_000_000, 1_000_000) == 30.0


def test_cost_with_cache_tokens():
    # cache read at 0.1x input price, cache write at 1.25x
    cost = estimate_cost("claude-opus-4-8", input_tokens=0, output_tokens=0,
                         cache_read_tokens=1_000_000,
                         cache_write_tokens=1_000_000)
    assert cost == pytest.approx(0.5 + 6.25)


def test_small_call_cost():
    cost = estimate_cost("claude-opus-4-8", 1200, 300)
    assert cost == pytest.approx(1200 * 5 / 1e6 + 300 * 25 / 1e6)
