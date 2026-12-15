"""shopping.py: what the user is shown to buy (#14), built from the hand-off's missing lines."""
from fridge_to_recipe.matching import Matcher, make_handoff
from fridge_to_recipe.meals import Meal, MealLine
from fridge_to_recipe.shopping import shopping_list

CATALOGUE = ["Onion", "Onions", "Parsley", "Eggs", "Chicken", "Chicken Breast", "Salt", "Lime", "Spaghetti"]


def handoff(*lines, fridge=(), staples=(), people=None, general_names=None):
    meal = Meal(id="1", name="Test Meal", lines=[MealLine(ingredient=i, measure=m) for i, m in lines])
    matcher = Matcher(set(fridge), set(staples), CATALOGUE, general_names=general_names)
    match = matcher.match(meal)
    return make_handoff(meal, match, people), match


def test_rows_are_in_recipe_order_with_the_measure_as_written():
    h, _ = handoff(("Parsley", "1 bunch"), ("Lime", "2"), ("Eggs", "3"), fridge={"Eggs"})
    assert shopping_list(h) == ["Parsley: 1 bunch", "Lime: 2"]


def test_a_blank_measure_shows_the_name_alone():
    h, _ = handoff(("Parsley", ""), ("Lime", "  "))
    assert shopping_list(h) == ["Parsley", "Lime"]


def test_one_ingredient_written_two_ways_is_one_row_with_both_measures():
    # The Breadfruit in Butter Sauce case: Onion and Onions are one thing to buy.
    h, match = handoff(("Onion", "1"), ("Parsley", ""), ("Onions", "2 chopped"))
    rows = shopping_list(h)
    assert rows == ["Onion: 1 + 2 chopped", "Parsley"]
    assert len(rows) == match.missing  # the badge's count


def test_a_blank_measure_is_left_out_when_joining():
    h, _ = handoff(("Onion", ""), ("Onions", "2"))
    assert shopping_list(h) == ["Onion: 2"]


def test_people_never_rescale_a_measure():
    h, _ = handoff(("Lime", "2"), people=4)
    assert shopping_list(h) == ["Lime: 2"]


def test_a_general_name_line_keeps_its_hint():
    h, _ = handoff(("Chicken Breast", "2"), fridge={"Chicken"}, general_names={"Chicken": ["Chicken Breast"]})
    assert shopping_list(h) == ["Chicken Breast: 2 (you have Chicken: check if it works)"]


def test_staples_and_fridge_items_are_not_on_the_list():
    h, _ = handoff(("Salt", "pinch"), ("Eggs", "2"), fridge={"Eggs"}, staples={"salt"})
    assert shopping_list(h) == []
