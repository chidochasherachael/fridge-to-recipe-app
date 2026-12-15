"""What a Claude call cost, from its `usage` block.

Prices are per million tokens, from docs/research/agent-tool-runner.md section 6c.
Add a model here before using it in a live test.
"""
from __future__ import annotations

PRICES_PER_MTOK = {
    # model: (input, 5-min cache write, cache read, output)
    "claude-sonnet-5-5": (2.00, 2.50, 0.10, 10.00),
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),
}


def cost_usd(model: str, usage) -> float:
    """Dollar cost of one API response (or a whole run's summed usage)."""
    try:
        p_in, p_write, p_read, p_out = PRICES_PER_MTOK[model]
    except KeyError:
        raise KeyError(f"no price for {model!r}; add it to PRICES_PER_MTOK") from None
    tokens = lambda name: getattr(usage, name, None) or 0  # noqa: E731
    return (
        tokens("input_tokens") * p_in
        + tokens("cache_creation_input_tokens") * p_write
        + tokens("cache_read_input_tokens") * p_read
        + tokens("output_tokens") * p_out
    ) / 1_000_000
