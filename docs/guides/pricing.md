# Model pricing and cost accounting

`evalharness/tracing/pricing.py` maps model IDs and token usage onto USD costs
for every LLM span and every `LLMJudge` call.

---

## Pricing table

Prices are USD per million tokens (`$/MTok`) for standard input and output:

| Model alias | Input (`$/MTok`) | Output (`$/MTok`) |
| --- | --- | --- |
| `claude-fable-5` | `$10.00` | `$50.00` |
| `claude-mythos-5` | `$10.00` | `$50.00` |
| `claude-opus-4-8` | `$5.00` | `$25.00` |
| `claude-opus-4-7` | `$5.00` | `$25.00` |
| `claude-opus-4-6` | `$5.00` | `$25.00` |
| `claude-opus-4-5` | `$5.00` | `$25.00` |
| `claude-opus-4-1` | `$5.00` | `$25.00` |
| `claude-sonnet-5` | `$3.00` | `$15.00` |
| `claude-sonnet-4-6` | `$3.00` | `$15.00` |
| `claude-sonnet-4-5` | `$3.00` | `$15.00` |
| `claude-haiku-4-5` | `$1.00` | `$5.00` |

---

## Cache multipliers and formula

Prompt caching tokens are billed relative to the model's base input price:

- `CACHE_READ_MULTIPLIER = 0.1` (`cache_read_input_tokens`)
- `CACHE_WRITE_MULTIPLIER = 1.25` (`cache_creation_input_tokens`, 5-minute TTL)

Because Anthropic's `usage.input_tokens` already excludes cached tokens, the
four components are additive:

$$
\text{cost\_usd} = \frac{
  T_{\text{in}} \cdot P_{\text{in}}
  + T_{\text{cache\_read}} \cdot 0.1 P_{\text{in}}
  + T_{\text{cache\_write}} \cdot 1.25 P_{\text{in}}
  + T_{\text{out}} \cdot P_{\text{out}}
}{1{,}000{,}000}
$$

---

## Alias resolution and unknown models

`resolve_prices(model)` tolerates:

- Provider prefixes such as `"anthropic.claude-opus-4-8"` (strips leading
  `"anthropic."`)
- Date suffixes such as `"claude-haiku-4-5-20251001"` (longest-alias prefix
  match)

If a model is not in `PRICES`, `estimate_cost()` returns `None` rather than
guessing `0.0`. A span with `cost_usd = NULL` is preferable to a silently
wrong cost figure; the dashboard and CLI display `—` / `-` when no priced spans
exist.
