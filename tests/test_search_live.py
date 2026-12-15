"""Agent search against the real Claude API and the real meal cache.

    uv run pytest -m live

Each case is one agent run (a few cents). Also the first check that `output_format`
and `effort` work together in one runner call (agent-tool-runner.md, open question 2).
"""
import anthropic
import pytest

from fridge_to_recipe.config import load_settings
from fridge_to_recipe.meals import CacheMissing, load_cache
from fridge_to_recipe.pricing import cost_usd
from fridge_to_recipe.search import SearchRequest, meals_for, run_search, typed_fridge_list

pytestmark = pytest.mark.live

MAX_COST_USD = 0.10

CASES = [
    pytest.param("Eggs, Milk, Flour, Banana, Butter", {"meal_type": "breakfast"}, id="breakfast"),
    pytest.param(
        "Chicken Breast, Onion, Tomatoes, Rice, Lemon",
        {"people": 4, "use_first": ["Lemon"], "occasion": "a quick weeknight dinner"},
        id="any-meal-type-with-use-first",
    ),
    pytest.param("Salmon, Potatoes, Carrots, Onion", {"meal_type": "main meal", "lighter": True}, id="lighter-main-meal"),
]


@pytest.fixture(scope="module")
def cache():
    try:
        return load_cache()
    except CacheMissing as e:
        pytest.skip(str(e))


@pytest.mark.parametrize("typed, extra", CASES)
def test_claude_picks_a_meal_from_a_shortlist(typed, extra, cache, live_budget):
    settings = load_settings()
    request = SearchRequest(fridge=typed_fridge_list(typed, cache.catalogue), **extra)
    client = anthropic.Anthropic(api_key=settings.require_api_key())

    result = run_search(request, cache, client, settings)
    cost = live_budget.record(settings.agent_model, result.usage)
    print(f"\n{typed!r} -> {result.pick.name} ({result.pick.label!r}); {result.why} "
          f"[{result.usage.replies} replies, ${cost:.4f}]")

    assert not result.fallback, "Claude didn't finish with an id from a shortlist"
    assert result.why.strip()
    assert result.handoff.meal.id == result.pick.id
    assert result.pick.id in {m.id for m in meals_for(request.meal_type, cache)}
    assert 2 <= result.usage.replies <= settings.agent_max_iterations
    assert cost_usd(settings.agent_model, result.usage) < MAX_COST_USD
