"""scripts/agent_demo.py: the dry run's command-line backup for the app."""
import importlib.util

from fridge_to_recipe.config import REPO_ROOT, Settings
from fridge_to_recipe.meals import Meal, MealCache, MealLine
from fridge_to_recipe.search import SearchRequest, run_search, typed_fridge_list

_spec = importlib.util.spec_from_file_location("agent_demo", REPO_ROOT / "scripts" / "agent_demo.py")
demo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo)

CATALOGUE = ["Eggs", "Onion", "Tomato", "Bread"]
MEALS = [
    Meal(id="1", name="Omelette", category="Breakfast", lines=[MealLine(ingredient="Eggs", measure="3"),
                                                              MealLine(ingredient="Onion", measure="1")]),
    Meal(id="2", name="Egg Toast", category="Breakfast", lines=[MealLine(ingredient="Eggs", measure="1"),
                                                               MealLine(ingredient="Bread", measure="2 slices")]),
]
CACHE = MealCache(catalogue=CATALOGUE, meals={m.id: m for m in MEALS})


class NoReplyClient:
    """A Claude that never answers, so the code's fallback picks."""

    class beta:
        class messages:
            @staticmethod
            def tool_runner(**kwargs):
                return iter(())


def result():
    request = SearchRequest(fridge=typed_fridge_list("eggs, onion", CATALOGUE), people=2)
    return run_search(request, CACHE, NoReplyClient(), Settings(anthropic_api_key="test"))


def test_report_shows_the_handoff_the_replies_and_the_cost():
    text = demo.report(result(), "claude-sonnet-5-5")
    assert "Omelette (TheMealDB #1)" in text and "Have (2)" in text
    assert "Replies from Claude: 0" in text
    assert "Cost: $0.0000" in text


def test_report_is_honest_about_a_fallback():
    text = demo.report(result(), "claude-sonnet-5-5")
    assert "Claude didn't finish" in text
    assert "1. Omelette: You have all 2" in text


def test_report_skips_the_cost_for_a_model_with_no_price():
    assert "Cost: unknown" in demo.report(result(), "claude-unknown")
