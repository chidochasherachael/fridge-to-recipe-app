"""matching.py: the rules decided in issue #13 (and #7 for the hand-off)."""
import time

import pytest

from fridge_to_recipe.config import load_settings
from fridge_to_recipe.contracts import HandOff
from fridge_to_recipe.matching import (
    Matcher,
    catalogue_forms,
    default_staples,
    make_handoff,
    normalize,
    pantry_staples,
)
from fridge_to_recipe.meals import Meal, MealLine

# A small slice of the real catalogue, enough for every rule.
CATALOGUE = [
    "Chicken", "Chicken Breast", "Chicken Breasts", "Chicken Stock", "Chicken Thighs",
    "Egg", "Eggs", "Free Range Egg", "Free Range Eggs", "Tomato", "Tomatoes", "Tomato Puree",
    "Salt", "Salted Butter", "Butter", "Melted Butter", "Peanut Butter", "Olive Oil", "Oil",
    "Water", "Cold Water", "Water Chestnut", "Garlic", "Minced Garlic", "Rice", "Soy Sauce",
    "Spaghetti", "Penne Pasta", "Farfalle", "Lasagne Sheets", "Rice Noodles", "Parsley",
    "Onion", "Onions", "Couscous", "Beef Stock Cubes", "Chicken Stock",
    "Vegetable Oil", "Garlic Clove", "Garlic Powder",
]
FORMS = catalogue_forms(CATALOGUE)
GENERAL = {"Chicken": ["Chicken Breasts", "Chicken Breast", "Chicken Thighs"]}


def meal(*lines, id_="1", name="Test Meal"):
    return Meal(id=id_, name=name, thumbnail="https://example.test/t.jpg",
                lines=[MealLine(ingredient=i, measure=m) for i, m in lines])


def matcher(fridge=(), staples=(), general_names=None):
    return Matcher(set(fridge), set(staples), CATALOGUE, general_names=general_names)


def only(match):
    assert len(match.lines) == 1
    return match.lines[0]


# --- the normalizer (themealdb-api.md §4.2, #13 point 5) ---

@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Tomato Purée", "tomato puree"),
        ("Free-range Eggs, Beaten", "free range egg"),
        ("chicken_breasts", "chicken breast"),
        ("  Olive   Oil ", "olive oil"),
        ("TOMATOES", "tomato"),
        ("Couscous", "couscous"),   # "couscou" isn't in the catalogue: no fold
        ("Spinach Leaves", "spinach leaves"),  # unknown: kept as written
    ],
)
def test_normalize(raw, expected):
    assert normalize(raw, FORMS) == expected


# --- exact matching (#13 point 6) ---

def test_plural_and_case_fold_to_have():
    line = only(matcher(fridge={"Eggs"}).match(meal(("egg", "2"))))
    assert (line.bucket, line.covered_by) == ("have", "Eggs")


@pytest.mark.parametrize("ingredient", ["Salted Butter", "Peanut Butter", "Water Chestnut", "Tomato Puree"])
def test_no_substring_matches(ingredient):
    m = matcher(fridge={"Tomatoes"}, staples={"salt"}).match(meal((ingredient, "1")))
    assert only(m).bucket == "missing"


# --- staples (#13 points 7 and 12) ---

def test_ticked_staple_variant_is_assumed():
    line = only(matcher(staples={"garlic"}).match(meal(("Minced Garlic", "1 tsp"))))
    assert (line.bucket, line.covered_by, line.note) == ("assumed_staple", "garlic", None)


def test_butter_prep_variant_is_assumed():
    line = only(matcher(staples={"butter"}).match(meal(("Melted Butter", "50g"))))
    assert (line.bucket, line.covered_by) == ("assumed_staple", "butter")


def test_stock_cube_staple_covers_a_flavoured_cube():
    line = only(matcher(staples={"stock cube"}).match(meal(("Beef Stock Cubes", "2"))))
    assert (line.bucket, line.covered_by) == ("assumed_staple", "stock cube")


def test_stock_cube_staple_does_not_cover_liquid_stock():
    assert only(matcher(staples={"stock cube"}).match(meal(("Chicken Stock", "500ml")))).bucket == "missing"


def test_unticked_staple_is_missing():
    assert only(matcher(staples={"salt"}).match(meal(("Garlic", "1")))).bucket == "missing"


def test_have_beats_assumed_staple():
    line = only(matcher(fridge={"Olive Oil"}, staples={"oil"}).match(meal(("Olive Oil", "2 tbsp"))))
    assert (line.bucket, line.covered_by) == ("have", "Olive Oil")


def test_unknown_staple_is_an_error():
    with pytest.raises(ValueError, match="unknown"):
        matcher(staples={"coconut milk"})


def test_pantry_staples_and_defaults():
    names = [s.name for s in pantry_staples()]
    assert len(names) == 16 and "onion" in names
    assert len(default_staples()) == 10 and "onion" not in default_staples()


# --- any pasta (#13 point 8) ---

def test_any_pasta_from_the_fridge():
    line = only(matcher(fridge={"Penne Pasta"}).match(meal(("Spaghetti", "200g"))))
    assert (line.bucket, line.covered_by, line.note) == ("have", "Penne Pasta", "any_pasta")


def test_same_shape_needs_no_note():
    line = only(matcher(fridge={"Spaghetti"}).match(meal(("Spaghetti", "200g"))))
    assert (line.bucket, line.note) == ("have", None)


def test_any_pasta_from_the_staple():
    line = only(matcher(staples={"pasta"}).match(meal(("Farfalle", "250g"))))
    assert (line.bucket, line.covered_by, line.note) == ("assumed_staple", "pasta", "any_pasta")


def test_fridge_pasta_beats_the_pasta_staple():
    line = only(matcher(fridge={"Penne Pasta"}, staples={"pasta"}).match(meal(("Farfalle", "250g"))))
    assert line.bucket == "have"


@pytest.mark.parametrize("ingredient", ["Lasagne Sheets", "Rice Noodles"])
def test_sheets_and_noodles_match_exactly(ingredient):
    m = matcher(fridge={"Penne Pasta"}, staples={"pasta"}).match(meal((ingredient, "1")))
    assert only(m).bucket == "missing"


# --- water, duplicates, blank measures (#13 points 9 and 10, #7) ---

def test_water_is_left_out_of_lines_and_counts():
    m = matcher().match(meal(("Water", "1 cup"), ("cold water", "2 tbsp"), ("Rice", "1 cup")))
    assert [line.ingredient for line in m.lines] == ["Rice"]
    assert (m.have, m.missing, m.assumed) == (0, 1, 0)


def test_duplicate_lines_kept_but_counted_once():
    m = matcher(staples={"butter"}).match(meal(("Butter", "50g"), ("Parsley", ""), ("butter", "1 tbsp")))
    assert [(line.ingredient, line.measure) for line in m.lines] == [("Butter", "50g"), ("Parsley", ""), ("butter", "1 tbsp")]
    assert (m.assumed, m.missing) == (1, 1)


def test_lines_keep_recipe_order_and_text():
    m = matcher(fridge={"Chicken Breasts"}, staples={"garlic"}).match(
        meal(("soy sauce", "3/4 cup"), ("chicken breasts", "2"), ("Garlic", "1 clove"), ("Parsley", ""))
    )
    assert [(line.ingredient, line.measure, line.bucket) for line in m.lines] == [
        ("soy sauce", "3/4 cup", "missing"),
        ("chicken breasts", "2", "have"),
        ("Garlic", "1 clove", "assumed_staple"),
        ("Parsley", "", "missing"),
    ]
    assert (m.have, m.missing, m.assumed, m.maybe) == (1, 2, 1, 0)


# --- general names (#13 point 11; the list itself waits on #20) ---

def test_general_name_gives_a_maybe_hint():
    """Required by #13: Chicken in the fridge, Chicken Breasts in the recipe."""
    m = matcher(fridge={"Chicken"}, general_names=GENERAL).match(meal(("Chicken Breasts", "2")))
    line = only(m)
    assert (line.bucket, line.note, line.covered_by) == ("missing", "general_name", "Chicken")
    assert (m.maybe, m.have, m.missing) == (1, 0, 1)


def test_general_name_does_not_cover_stock():
    """Required by #13: Chicken in the fridge, Chicken Stock in the recipe."""
    m = matcher(fridge={"Chicken"}, general_names=GENERAL).match(meal(("Chicken Stock", "1 cup")))
    line = only(m)
    assert (line.bucket, line.note, line.covered_by) == ("missing", None, None)
    assert m.maybe == 0


def test_general_name_still_matches_itself_exactly():
    line = only(matcher(fridge={"Chicken"}, general_names=GENERAL).match(meal(("Chicken", "1 whole"))))
    assert line.bucket == "have"


def test_general_names_are_off_by_default():
    m = matcher(fridge={"Chicken"}).match(meal(("Chicken Breasts", "2")))
    assert (only(m).note, m.maybe) == (None, 0)


# --- the hand-off (#7) ---

def test_make_handoff():
    ml = meal(("Rice", "1 cup"), id_="52772", name="Teriyaki Chicken Casserole")
    h = make_handoff(ml, matcher(staples={"rice"}).match(ml), people=2, not_in_catalogue=["leftover chilli"])
    assert isinstance(h, HandOff)
    assert (h.format, h.meal.id, h.people) == ("handoff/1", "52772", 2)
    assert h.lines[0].bucket == "assumed_staple"
    assert h.not_in_catalogue == ["leftover chilli"]


# --- speed (#13 point 4) ---

def test_all_cached_meals_in_under_a_second():
    path = load_settings().meals_cache
    if not path.exists():
        pytest.skip("no data/meals.json; run scripts/build_meal_cache.py")
    from fridge_to_recipe.meals import load_cache

    cache = load_cache(path)
    start = time.perf_counter()
    m = Matcher({"Chicken Breasts", "Eggs", "Onion", "Tomatoes"}, default_staples(), cache.catalogue)
    results = [m.match(meal_) for meal_ in cache.meals.values()]
    elapsed = time.perf_counter() - start
    assert len(results) == len(cache.meals) > 700
    assert elapsed < 1.0, f"{elapsed:.3f}s"


# --- rule 7, amended 2026-12-10: a staple's plain name in the fridge covers every spelling of it ---

def buckets(m):
    return {line.ingredient: (line.bucket, line.covered_by) for line in m.lines}


@pytest.mark.parametrize("ticked", [{"garlic"}, set()], ids=["garlic-ticked", "garlic-unticked"])
def test_typed_garlic_covers_every_spelling_of_garlic(ticked):
    m = matcher(fridge={"Garlic"}, staples=ticked).match(
        meal(("Garlic", "2"), ("Garlic Clove", "3"), ("Minced Garlic", "1 tsp")))
    assert buckets(m) == {name: ("have", "Garlic") for name in ("Garlic", "Garlic Clove", "Minced Garlic")}
    assert (m.have, m.assumed, m.missing) == (3, 0, 0)


def test_typed_butter_covers_melted_and_salted_butter():
    m = matcher(fridge={"Butter"}, staples={"butter"}).match(meal(("Melted Butter", "50g"), ("Salted Butter", "1 tbsp")))
    assert buckets(m) == {"Melted Butter": ("have", "Butter"), "Salted Butter": ("have", "Butter")}
    assert m.assumed == 0


def test_a_specific_spelling_covers_only_itself():
    lines = (("Olive Oil", "2 tbsp"), ("Vegetable Oil", "1 tbsp"))
    ticked = buckets(matcher(fridge={"Olive Oil"}, staples={"oil"}).match(meal(*lines)))
    assert ticked == {"Olive Oil": ("have", "Olive Oil"), "Vegetable Oil": ("assumed_staple", "oil")}
    unticked = buckets(matcher(fridge={"Olive Oil"}).match(meal(*lines)))
    assert unticked["Vegetable Oil"] == ("missing", None)


def test_a_name_that_is_not_one_of_the_staple_s_spellings_is_not_covered():
    m = matcher(fridge={"Garlic"}).match(meal(("Garlic Powder", "1 tsp")))
    assert buckets(m) == {"Garlic Powder": ("missing", None)}


def test_the_row_says_your_typed_name_covered_it():
    from fridge_to_recipe.display import row_text

    line = only(matcher(fridge={"Garlic"}).match(meal(("Minced Garlic", "1 tsp"))))
    assert row_text(line) == "Minced Garlic: 1 tsp  [using your Garlic]"


def test_on_the_real_cache_typed_garlic_leaves_no_garlic_line_in_the_pantry():
    path = load_settings().meals_cache
    if not path.exists():
        pytest.skip("no data/meals.json; run scripts/build_meal_cache.py")
    from fridge_to_recipe.meals import load_cache

    cache = load_cache(path)
    garlic = {normalize(v, catalogue_forms(cache.catalogue)) for s in pantry_staples() if s.name == "garlic"
              for v in s.variants}
    m = Matcher({"Garlic"}, default_staples(), cache.catalogue)
    forms = catalogue_forms(cache.catalogue)
    stuck = [(meal_.name, line.ingredient) for meal_ in cache.meals.values() for line in m.match(meal_).lines
             if line.bucket == "assumed_staple" and normalize(line.ingredient, forms) in garlic]
    assert stuck == []


# --- the normalized key on each line (#7 proposal, 2026-12-08) ---

def test_each_line_carries_the_key_the_matcher_used():
    m = matcher(fridge={"Eggs"}).match(meal(("Free-range Eggs, Beaten", "2"), ("Tomatoes", "3")))
    assert [line.key for line in m.lines] == [normalize("Free-range Eggs, Beaten", FORMS), "tomato"]


def test_lines_written_two_ways_share_one_key_and_counts_agree():
    # The Breadfruit in Butter Sauce case: "Onion" and "Onions" are one missing item, not two.
    m = matcher().match(meal(("Onion", "1"), ("Onions", "2"), ("Parsley", "")))
    assert [line.ingredient for line in m.lines] == ["Onion", "Onions", "Parsley"]  # both lines kept
    assert m.lines[0].key == m.lines[1].key == "onion"
    assert len({line.key for line in m.lines if line.bucket == "missing"}) == m.missing == 2


def test_handoff_lines_keep_the_key():
    meal_ = meal(("Onions", "2"))
    h = make_handoff(meal_, matcher().match(meal_))
    assert h.format == "handoff/1"
    assert h.lines[0].key == "onion"
