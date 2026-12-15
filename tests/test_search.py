"""search.py: the tools (#5), the good-match rule and the fallback (#8), meal types (#6). Offline."""
import json
from types import SimpleNamespace

import pytest
from anthropic.lib.tools import ToolError

from fridge_to_recipe.config import Settings
from fridge_to_recipe.matching import Matcher, default_staples
from fridge_to_recipe.meals import Meal, MealCache, MealLine
from fridge_to_recipe.search import (
    SYSTEM_PROMPT,
    AgentAnswer,
    EmptyFridgeList,
    NoMealFound,
    SearchRequest,
    SearchRun,
    meals_for,
    rank,
    run_search,
    typed_fridge_list,
)

CATALOGUE = [
    "Chicken", "Chicken Breast", "Eggs", "Onion", "Tomato", "Salt", "Olive Oil", "Parsley", "Lemon",
    "Milk", "Cheese", "Bacon", "Bread", "Sugar", "Flour", "Water", "Cucumber", "Honey",
]


def meal(id_, name, category, *ingredients):
    return Meal(id=id_, name=name, category=category, area="Test", thumbnail=f"https://example.test/{id_}.jpg",
                lines=[MealLine(ingredient=i, measure="1") for i in ingredients])


MEALS = [
    meal("1", "Omelette", "Breakfast", "Eggs", "Onion", "Salt"),
    meal("2", "Chicken Lemon", "Chicken", "Chicken Breast", "Lemon", "Parsley", "Olive Oil"),
    meal("3", "Chicken and Egg Bake", "Chicken", "Chicken Breast", "Eggs", "Onion", "Tomato"),
    meal("4", "Egg Toast", "Breakfast", "Eggs", "Bread"),
    meal("5", "Cake", "Dessert", "Eggs", "Flour", "Sugar", "Milk"),
    meal("6", "Onion Salad", "Side", "Onion", "Tomato"),
    meal("53115", "Red onion pickle", "Vegan", "Onion", "Salt"),
    meal("8", "Big Roast", "Beef", "Bacon", "Cheese", "Bread", "Milk", "Honey", "Cucumber"),
    meal("52963", "Shakshuka", "Vegetarian", "Eggs", "Tomato", "Onion"),
    meal("52794", "Vegan Chocolate Cake", "Vegan", "Flour", "Sugar", "Milk"),
]
CACHE = MealCache(catalogue=CATALOGUE, meals={m.id: m for m in MEALS})
FRIDGE = {"Chicken Breast", "Eggs", "Onion"}


def matcher(fridge=FRIDGE, general_names=None):
    return Matcher(set(fridge), default_staples(), CATALOGUE, general_names=general_names)


def ranked(max_missing=2, must_include=(), meal_type=None, fridge=FRIDGE):
    return rank(matcher(fridge), meals_for(meal_type, CACHE), set(fridge), max_missing, list(must_include))


def by_name(candidates):
    return {c.name: c for c in candidates}


# --- typed_fridge_list ---


def test_typed_names_take_the_catalogue_spelling():
    fridge = typed_fridge_list("chicken breast,  EGGS , leftover chilli,,\nonion", CATALOGUE)
    assert [i.name for i in fridge.ingredients] == ["Chicken Breast", "Eggs", "Onion"]
    assert fridge.ingredients[1].label == "EGGS"
    assert {i.source for i in fridge.ingredients} == {"typed"}
    assert fridge.not_in_catalogue == ["leftover chilli"]


def test_a_name_typed_twice_is_kept_once():
    fridge = typed_fridge_list("Eggs, eggs", CATALOGUE)
    assert [i.name for i in fridge.ingredients] == ["Eggs"]


# The real catalogue has only the plural "Potatoes" and "Carrots", and both forms of Egg and Tomato.
FOLD_CATALOGUE = ["Potatoes", "Potato Starch", "Tomatoes", "Tomato", "Eggs", "Egg", "Carrots", "Onion"]


@pytest.mark.parametrize(
    ("typed", "name"),
    [
        ("potato", "Potatoes"),   # only the plural is in the catalogue
        ("carrot", "Carrots"),
        ("Tomatos", "Tomato"),    # folds into Tomato/Tomatoes; sorted first, as the Matcher keeps
        ("tomatoes", "Tomatoes"),  # an exact spelling wins
        ("Eggs", "Eggs"),
        ("egg", "Egg"),
    ],
)
def test_typed_singulars_and_plurals_find_the_catalogue_name(typed, name):
    fridge = typed_fridge_list(typed, FOLD_CATALOGUE)
    assert [i.name for i in fridge.ingredients] == [name]
    assert fridge.ingredients[0].label == typed
    assert fridge.not_in_catalogue == []


@pytest.mark.parametrize(("text", "name"), [("Egg, Eggs", "Egg"), ("Eggs, egg", "Eggs"), ("Tomato, Tomatos", "Tomato")])
def test_two_forms_of_one_ingredient_are_one_item_and_the_first_typed_wins(text, name):
    fridge = typed_fridge_list(text, FOLD_CATALOGUE)
    assert [i.name for i in fridge.ingredients] == [name]


def test_folding_keeps_different_ingredients_apart():
    fridge = typed_fridge_list("potato, potato starch, onions, leftover chilli", FOLD_CATALOGUE)
    assert [i.name for i in fridge.ingredients] == ["Potatoes", "Potato Starch", "Onion"]
    assert fridge.not_in_catalogue == ["leftover chilli"]


@pytest.mark.parametrize("text", ["", " , \n ", "leftover chilli, mystery jar"])
def test_a_list_with_no_known_ingredient_is_an_error(text):
    with pytest.raises(EmptyFridgeList):
        typed_fridge_list(text, CATALOGUE)


# --- meals_for (#6) ---


def names(meals):
    return {m.name for m in meals}


def test_breakfast_is_the_category_plus_hand_picked_ids():
    assert names(meals_for("breakfast", CACHE)) == {"Omelette", "Egg Toast", "Shakshuka"}


def test_main_meal_is_its_categories():
    assert names(meals_for("main meal", CACHE)) == {
        "Chicken Lemon", "Chicken and Egg Bake", "Big Roast", "Shakshuka", "Vegan Chocolate Cake",
    }


def test_dessert_is_the_category_plus_hand_picked_ids():
    assert names(meals_for("dessert", CACHE)) == {"Cake", "Vegan Chocolate Cake"}


def test_no_meal_type_means_all_three_without_side_or_exclusions():
    assert names(meals_for(None, CACHE)) == names(MEALS) - {"Onion Salad", "Red onion pickle"}


def test_an_excluded_meal_is_in_no_meal_type():
    for meal_type in ("breakfast", "main meal", "dessert"):
        assert "Red onion pickle" not in names(meals_for(meal_type, CACHE))


# --- rank (#5, #8) ---


def test_good_matches_come_first_then_fewest_missing_then_most_have():
    assert [c.name for c in ranked()] == [
        "Omelette",              # good, 0 missing
        "Chicken and Egg Bake",  # good, 1 missing, 3 have
        "Shakshuka",             # good, 1 missing, 2 have
        "Cake",                  # 1 missing, 1 have: not good; name breaks the tie with Egg Toast
        "Egg Toast",
        "Chicken Lemon",         # 2 missing
    ]


def test_a_meal_that_uses_nothing_from_the_fridge_is_never_listed():
    assert "Big Roast" not in by_name(ranked(max_missing=99))


def test_max_missing_drops_meals_with_more_missing():
    assert "Chicken Lemon" not in by_name(ranked(max_missing=1))
    assert [c.name for c in ranked(max_missing=0)] == ["Omelette"]


def test_must_include_keeps_only_meals_that_use_those_fridge_items():
    assert names(ranked(must_include=["chicken breast"])) == {"Chicken and Egg Bake", "Chicken Lemon"}


def test_counts_leave_assumed_staples_on_neither_side():
    cake = by_name(ranked())["Cake"]
    assert (cake.have, cake.missing, cake.assumed) == (1, 1, 2)
    assert cake.missing_names == ["Milk"]


def test_have_names_are_the_fridge_items_the_recipe_uses_and_nothing_else():
    c = by_name(ranked())
    assert c["Omelette"].have_names == ["Eggs", "Onion"]  # not Chicken Breast, and not the salt staple
    assert c["Chicken and Egg Bake"].have_names == ["Chicken Breast", "Eggs", "Onion"]
    assert c["Cake"].have_names == ["Eggs"]


def test_unused_counts_fridge_items_the_recipe_does_not_use():
    c = by_name(ranked())
    assert c["Omelette"].unused == 1          # Chicken Breast
    assert c["Chicken and Egg Bake"].unused == 0


def test_good_match_needs_at_most_2_missing_and_more_have_than_missing():
    c = by_name(ranked(max_missing=5))
    assert c["Chicken and Egg Bake"].good_match          # 3 have, 1 missing
    assert not c["Egg Toast"].good_match                 # 1 have, 1 missing
    assert not c["Chicken Lemon"].good_match             # 1 have, 2 missing
    big = meal("9", "Feast", "Beef", "Chicken Breast", "Eggs", "Onion", "Bacon", "Cheese", "Bread")
    feast = rank(matcher(), [big], FRIDGE, 5, [])[0]
    assert (feast.have, feast.missing) == (3, 3) and not feast.good_match


def test_a_maybe_line_counts_as_missing_and_breaks_ties():
    fridge = {"Chicken", "Eggs"}
    m = matcher(fridge, general_names={"Chicken": ["Chicken Breast"]})
    meals = [
        meal("a", "Alpha Tomato Eggs", "Chicken", "Eggs", "Tomato"),
        meal("z", "Zed Chicken Eggs", "Chicken", "Eggs", "Chicken Breast"),
    ]
    first, second = rank(m, meals, fridge, 2, [])
    assert (first.name, first.missing, first.maybe) == ("Zed Chicken Eggs", 1, 1)
    assert not first.good_match  # 1 have, 1 missing: the maybe line is still missing
    assert second.maybe == 0


def test_labels_say_what_is_missing_with_staples_on_their_own_line():
    c = by_name(ranked())
    assert c["Omelette"].label == "You have all 2\nAssumed in your pantry: salt"
    assert c["Chicken and Egg Bake"].label == "Missing 1: Tomato"
    assert c["Chicken Lemon"].label == "Missing 2: Lemon, Parsley\nAssumed in your pantry: oil"


# --- the tools, as Claude sees them ---


def run(meal_type=None, fridge="Chicken Breast, Eggs, Onion"):
    request = SearchRequest(fridge=typed_fridge_list(fridge, CATALOGUE), meal_type=meal_type)
    return SearchRun(request, CACHE)


def test_rank_meals_returns_a_json_shortlist_and_remembers_the_ids():
    r = run()
    result = json.loads(r.rank_meals(max_missing=2, must_include=[]))
    first = result["shortlist"][0]
    assert first["name"] == "Omelette" and first["good_match"] is True
    assert set(first) >= {"id", "name", "category", "have", "missing", "assumed", "maybe", "unused",
                          "good_match", "label", "have_names", "missing_names"}
    assert r.seen_ids == {c["id"] for c in result["shortlist"]}
    assert [c.name for c in r.last_shortlist] == [c["name"] for c in result["shortlist"]]


def test_rank_meals_returns_at_most_10():
    many = [meal(str(100 + n), f"Egg Dish {n:02}", "Chicken", "Eggs") for n in range(15)]
    cache = MealCache(catalogue=CATALOGUE, meals={m.id: m for m in many})
    r = SearchRun(SearchRequest(fridge=typed_fridge_list("Eggs", CATALOGUE)), cache)
    assert len(json.loads(r.rank_meals(max_missing=2, must_include=[]))["shortlist"]) == 10


def test_meal_type_is_a_hard_filter_claude_cannot_change():
    r = run(meal_type="dessert")
    assert [c["name"] for c in json.loads(r.rank_meals(max_missing=5, must_include=[]))["shortlist"]] == ["Cake"]


def test_an_empty_shortlist_is_a_normal_result_with_a_hint():
    result = json.loads(run(fridge="Cucumber").rank_meals(max_missing=0, must_include=[]))
    assert result["shortlist"] == []
    assert "max_missing" in result["hint"]


def test_a_shortlist_with_no_good_match_carries_a_hint_to_relax():
    result = json.loads(run(meal_type="dessert").rank_meals(max_missing=2, must_include=[]))
    assert result["shortlist"] and "hint" in result


def test_a_shortlist_with_a_good_match_has_no_hint():
    assert "hint" not in json.loads(run().rank_meals(max_missing=2, must_include=[]))


def test_max_missing_is_capped_at_5():
    result = json.loads(run().rank_meals(max_missing=50, must_include=[]))
    assert result["max_missing"] == 5


def test_get_meal_returns_ingredients_with_measures_category_and_area():
    got = json.loads(run().get_meal("1"))
    assert got["name"] == "Omelette" and got["category"] == "Breakfast" and got["area"] == "Test"
    assert got["ingredients"][0] == {"ingredient": "Eggs", "measure": "1"}


def test_get_meal_with_an_unknown_id_raises_tool_error():
    with pytest.raises(ToolError) as e:
        run().get_meal("999")
    assert e.value.content == "No meal with id 999. Use an id from the last shortlist."


def test_the_tools_are_strict_and_take_only_the_two_filters():
    rank_tool, get_tool = run().tools()
    definition = rank_tool.to_dict()
    assert definition["name"] == "rank_meals" and definition["strict"] is True
    assert set(definition["input_schema"]["properties"]) == {"max_missing", "must_include"}
    assert get_tool.to_dict()["name"] == "get_meal" and get_tool.to_dict()["strict"] is True


# --- run_search: the answer and the fallback (#8) ---


def usage(n=10):
    return SimpleNamespace(input_tokens=n, output_tokens=n, cache_creation_input_tokens=0, cache_read_input_tokens=0)


class FakeClient:
    """Stands in for Anthropic(): `script(tools)` plays Claude and returns the replies the runner would yield."""

    def __init__(self, script):
        self.kwargs = None
        self.beta = SimpleNamespace(messages=SimpleNamespace(tool_runner=self._tool_runner))
        self._script = script

    def _tool_runner(self, **kwargs):
        self.kwargs = kwargs
        return iter(self._script(kwargs["tools"]))


def reply(answer, stop_reason="end_turn"):
    return SimpleNamespace(parsed_output=answer, stop_reason=stop_reason, usage=usage())


def picks(name, relaxed_to=2):
    """A Claude that ranks once and answers with the shortlist meal called `name`."""

    def script(tools):
        shortlist = json.loads(tools[0].call({"max_missing": relaxed_to, "must_include": []}))["shortlist"]
        id_ = next(c["id"] for c in shortlist if c["name"] == name)
        return [reply(None, "tool_use"), reply(AgentAnswer(id=id_, why="Uses your eggs and onion."))]

    return script


SETTINGS = Settings(anthropic_api_key="test", agent_model="claude-test", agent_effort="low", agent_max_iterations=3)


def search(script, **request):
    request.setdefault("fridge", typed_fridge_list("Chicken Breast, Eggs, Onion, leftover chilli", CATALOGUE))
    client = FakeClient(script)
    return run_search(SearchRequest(**request), CACHE, client, SETTINGS), client


def test_a_pick_from_the_shortlist_becomes_the_handoff():
    result, _ = search(picks("Chicken and Egg Bake"), people=2)
    assert not result.fallback and result.top3 == []
    assert result.why == "Uses your eggs and onion."
    assert result.pick.name == "Chicken and Egg Bake" and result.pick.good_match
    h = result.handoff
    assert (h.meal.id, h.meal.name, h.people) == ("3", "Chicken and Egg Bake", 2)
    assert [line.bucket for line in h.lines] == ["have", "have", "have", "missing"]
    assert h.not_in_catalogue == ["leftover chilli"]


def test_usage_adds_up_every_reply():
    result, _ = search(picks("Omelette"))
    assert (result.usage.replies, result.usage.input_tokens, result.usage.output_tokens) == (2, 20, 20)


def test_the_runner_gets_the_settings_and_never_the_fridge_as_a_tool_parameter():
    _, client = search(picks("Omelette"), meal_type="breakfast", occasion="Sunday brunch", use_first=["Eggs"])
    k = client.kwargs
    assert (k["model"], k["max_iterations"], k["thread"]) == ("claude-test", 3, False)
    assert k["output_config"] == {"effort": "low"} and k["output_format"] is AgentAnswer
    sent = json.loads(k["messages"][0]["content"])
    assert sent["fridge"] == ["Chicken Breast", "Eggs", "Onion"]
    assert (sent["meal_type"], sent["occasion"], sent["use_first"]) == ("breakfast", "Sunday brunch", ["Eggs"])


def test_no_parsed_answer_falls_back_to_the_top_of_the_last_shortlist():
    def script(tools):
        tools[0].call({"max_missing": 2, "must_include": ["Chicken Breast"]})
        return [reply(None, "tool_use")]  # the cap was hit mid-loop

    result, _ = search(script)
    assert result.fallback and result.why == ""
    assert result.handoff.meal.name == "Chicken and Egg Bake"
    assert [c.name for c in result.top3] == ["Chicken and Egg Bake", "Chicken Lemon"]


def test_an_id_that_was_never_in_a_shortlist_falls_back():
    def script(tools):
        tools[0].call({"max_missing": 2, "must_include": []})
        return [reply(AgentAnswer(id="8", why="Trust me."))]  # Big Roast: real, but never shown

    result, _ = search(script)
    assert result.fallback and result.handoff.meal.name == "Omelette"
    assert [c.name for c in result.top3] == ["Omelette", "Chicken and Egg Bake", "Shakshuka"]


def test_with_no_shortlist_at_all_the_fallback_ranks_with_the_default_filters():
    result, _ = search(lambda tools: [reply(None, "refusal")])
    assert result.fallback and result.handoff.meal.name == "Omelette"


def test_the_fallback_relaxes_when_the_default_filters_find_nothing():
    feast = meal("9", "Feast", "Beef", "Eggs", "Bacon", "Cheese", "Bread", "Milk")
    cache = MealCache(catalogue=CATALOGUE, meals={"9": feast})
    request = SearchRequest(fridge=typed_fridge_list("Eggs", CATALOGUE))
    result = run_search(request, cache, FakeClient(lambda tools: []), SETTINGS)
    assert result.fallback and result.pick.name == "Feast" and result.pick.missing == 4


def test_a_fridge_no_meal_uses_raises_no_meal_found():
    with pytest.raises(NoMealFound):
        search(lambda tools: [], fridge=typed_fridge_list("Water", CATALOGUE), meal_type="dessert")


def test_the_prompt_limits_the_why_to_ingredients_the_pick_uses():
    """The sentence may name only Have or Assumed lines, never fridge items the recipe leaves out."""
    prompt = " ".join(SYSTEM_PROMPT.split())
    assert "name only ingredients the pick actually uses" in prompt
    assert "have_names" in prompt and '"Assumed in your pantry" staples' in prompt
    assert "Never mention other fridge items the recipe doesn't use." in prompt


# --- My pantry's ticks reach the matcher (#15) ---

def omelette_lines(request):
    return {line.ingredient: line.bucket for line in SearchRun(request, CACHE).matcher.match(CACHE.meals["1"]).lines}


def test_no_staples_in_the_request_means_the_10_defaults():
    request = SearchRequest(fridge=typed_fridge_list("Eggs, Onion", CATALOGUE))
    assert request.staples is None
    assert omelette_lines(request)["Salt"] == "assumed_staple"


def test_unticked_staples_become_missing():
    request = SearchRequest(fridge=typed_fridge_list("Eggs, Onion", CATALOGUE), staples=[])
    assert omelette_lines(request)["Salt"] == "missing"


def test_an_extra_ticked_staple_counts_as_in_the_pantry():
    request = SearchRequest(fridge=typed_fridge_list("Eggs", CATALOGUE), staples=["salt", "onion"])
    assert omelette_lines(request)["Onion"] == "assumed_staple"


def test_an_unknown_staple_is_an_error():
    with pytest.raises(ValueError):
        SearchRun(SearchRequest(fridge=typed_fridge_list("Eggs", CATALOGUE), staples=["caviar"]), CACHE)
