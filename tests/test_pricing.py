"""pricing.py: what a run cost, from its token usage."""
import pytest

from fridge_to_recipe.pricing import cost_usd
from fridge_to_recipe.search import Usage


def test_a_run_s_usage_prices_like_one_response():
    usage = Usage(replies=3, input_tokens=1_000_000, cache_read_input_tokens=1_000_000, output_tokens=100_000)
    assert cost_usd("claude-sonnet-5-5", usage) == pytest.approx(2.00 + 0.10 + 1.00)


def test_an_unpriced_model_is_an_error():
    with pytest.raises(KeyError, match="no price"):
        cost_usd("claude-unknown", Usage())
