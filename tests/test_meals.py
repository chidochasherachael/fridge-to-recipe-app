import json

import pytest

from fridge_to_recipe.meals import CacheMissing, Meal, MealLine, clean_meal, load_cache


def raw_meal(**overrides):
    """A lookup.php-style record: 20 ingredient and 20 measure slots (themealdb-api.md §2b)."""
    raw = {
        "idMeal": "52772",
        "strMeal": "Teriyaki Chicken Casserole",
        "strCategory": "Chicken",
        "strArea": "Japanese",
        "strInstructions": "Preheat oven to 350° F.\r\nBake.",
        "strMealThumb": "https://www.themealdb.com/images/media/meals/wvpsxx1468256321.jpg",
    }
    for n in range(1, 21):
        raw[f"strIngredient{n}"] = "" if n < 16 else None
        raw[f"strMeasure{n}"] = "" if n < 16 else None
    raw.update(overrides)
    return raw


def test_pairs_slots_in_order_and_trims():
    m = clean_meal(raw_meal(
        strIngredient1=" soy sauce ", strMeasure1="3/4 cup ",
        strIngredient2="chicken breasts", strMeasure2="2",
    ))
    assert m.id == "52772"
    assert m.lines == [MealLine(ingredient="soy sauce", measure="3/4 cup"),
                       MealLine(ingredient="chicken breasts", measure="2")]


def test_empty_null_and_blank_slots_are_skipped():
    m = clean_meal(raw_meal(
        strIngredient1="Garlic", strMeasure1="1 clove",
        strIngredient2="   ", strMeasure2="1 tsp",   # whitespace-only ingredient: empty slot
        strIngredient3=None, strMeasure3="2",
        strIngredient4="Rice", strMeasure4="1 cup",
    ))
    assert [line.ingredient for line in m.lines] == ["Garlic", "Rice"]


@pytest.mark.parametrize("measure", ["", None, "  "])
def test_blank_measure_stays_empty_string(measure):
    m = clean_meal(raw_meal(strIngredient1="Parsley", strMeasure1=measure))
    assert m.lines == [MealLine(ingredient="Parsley", measure="")]


def test_all_20_slots_are_read():
    m = clean_meal(raw_meal(**{f"strIngredient{n}": f"Item {n}" for n in range(1, 21)}))
    assert len(m.lines) == 20
    assert m.lines[-1].ingredient == "Item 20"


def test_name_is_trimmed_and_fields_kept():
    m = clean_meal(raw_meal(idMeal="52885", strMeal=" Bubble & Squeak", strIngredient1="Potatoes"))
    assert m.name == "Bubble & Squeak"
    assert m.category == "Chicken" and m.area == "Japanese"
    assert m.thumbnail.endswith(".jpg")
    assert m.instructions.startswith("Preheat")


def test_a_youtube_link_is_kept_and_a_blank_one_is_none():
    assert clean_meal(raw_meal(strYoutube=" https://www.youtube.com/watch?v=4aZr5hZXP_s ")).youtube == (
        "https://www.youtube.com/watch?v=4aZr5hZXP_s"
    )
    assert clean_meal(raw_meal(strYoutube="")).youtube is None
    assert clean_meal(raw_meal()).youtube is None


def test_a_cache_built_before_youtube_links_still_loads():
    meal = clean_meal(raw_meal(strIngredient1="Rice")).model_dump(exclude={"youtube"})
    assert Meal.model_validate(meal).youtube is None


def test_duplicate_ingredient_lines_are_kept():
    m = clean_meal(raw_meal(strIngredient1="Butter", strMeasure1="50g",
                            strIngredient2="Butter", strMeasure2="1 tbsp"))
    assert [line.measure for line in m.lines] == ["50g", "1 tbsp"]


def test_load_cache_reads_meals_and_catalogue(tmp_path):
    meal = clean_meal(raw_meal(strIngredient1="Rice", strMeasure1="1 cup"))
    path = tmp_path / "meals.json"
    path.write_text(json.dumps({
        "format": "meals-cache/1",
        "built": "2026-12-07T12:00:00Z",
        "catalogue": ["Rice", "Chicken"],
        "meals": [meal.model_dump()],
    }))
    cache = load_cache(path)
    assert cache.catalogue == ["Rice", "Chicken"]
    assert cache.meals["52772"] == meal
    assert isinstance(cache.meals["52772"], Meal)


# --- building the cache when it's missing (the hosted app can't run the script) ---

def fake_api(fail=False, empty=False):
    """Just enough of TheMealDB for the crawl: one meal, one catalogue name."""
    calls = []

    def fetch(path):
        calls.append(path)
        if fail:
            raise OSError("network down")
        if empty:
            return {"meals": None}
        if path == "search.php?f=a":
            return {"meals": [raw_meal(strIngredient1="Rice", strMeasure1="1 cup")]}
        if path == "list.php?i=list":
            return {"meals": [{"strIngredient": "Rice"}]}
        return {"meals": None}

    return fetch, calls


def test_missing_cache_is_built_then_loaded(tmp_path):
    path = tmp_path / "data" / "meals.json"
    fetch, calls = fake_api()
    said = []
    cache = load_cache(path, fetch=fetch, say=said.append)
    assert path.exists()
    assert cache.meals["52772"].lines == [MealLine(ingredient="Rice", measure="1 cup")]
    assert cache.catalogue == ["Rice"]
    assert len(said) == 1 and said[0].startswith("Building meal cache")
    assert calls  # it really crawled


def test_existing_cache_is_not_rebuilt(tmp_path):
    path = tmp_path / "meals.json"
    load_cache(path, fetch=fake_api()[0], say=lambda _: None)
    fetch, calls = fake_api()
    said = []
    load_cache(path, fetch=fetch, say=said.append)
    assert calls == [] and said == []


def test_build_false_keeps_the_old_error(tmp_path):
    fetch, calls = fake_api()
    with pytest.raises(CacheMissing, match="build_meal_cache.py"):
        load_cache(tmp_path / "nope.json", build=False, fetch=fetch)
    assert calls == []


def test_network_failure_is_a_clear_cache_missing(tmp_path):
    path = tmp_path / "meals.json"
    with pytest.raises(CacheMissing, match="Couldn't build"):
        load_cache(path, fetch=fake_api(fail=True)[0], say=lambda _: None)
    assert list(tmp_path.iterdir()) == []  # nothing half-written


def test_empty_crawl_writes_nothing(tmp_path):
    path = tmp_path / "meals.json"
    with pytest.raises(CacheMissing, match="no meals"):
        load_cache(path, fetch=fake_api(empty=True)[0], say=lambda _: None)
    assert list(tmp_path.iterdir()) == []


def test_wrong_cache_format_is_rejected(tmp_path):
    path = tmp_path / "meals.json"
    path.write_text(json.dumps({"format": "meals-cache/0", "catalogue": [], "meals": []}))
    with pytest.raises(ValueError, match="format"):
        load_cache(path)


# --- a cache from a newer or older branch never ends in a traceback ---

def write_cache(path, meals, fmt="meals-cache/1"):
    path.write_text(json.dumps({"format": fmt, "catalogue": ["Rice"], "meals": meals}))


def test_fields_a_newer_branch_added_are_ignored(tmp_path):
    """As when ui-polish added `youtube` before main had it. The name is made up, so this stays true after."""
    meal = clean_meal(raw_meal(strIngredient1="Rice", strMeasure1="1 cup"))
    newer = meal.model_dump() | {"added_later": "https://example.test/video"}
    newer["lines"][0]["note"] = "a future line field"
    path = tmp_path / "meals.json"
    write_cache(path, [newer])
    assert load_cache(path).meals["52772"] == meal


def test_meal_still_rejects_unknown_fields_outside_the_cache():
    with pytest.raises(ValueError, match="added_later"):
        Meal(id="1", name="x", lines=[], added_later="https://example.test")


@pytest.mark.parametrize(
    "contents",
    [
        json.dumps({"format": "meals-cache/1", "catalogue": ["Rice"], "meals": [{"id": "1"}]}),  # no name/lines
        json.dumps({"format": "meals-cache/1", "meals": []}),  # no catalogue
        '{"format": "meals-cache/1", "catal',  # cut off mid-write
    ],
)
def test_an_unreadable_cache_is_a_clear_cache_missing(tmp_path, contents):
    path = tmp_path / "meals.json"
    path.write_text(contents)
    with pytest.raises(CacheMissing, match="rebuild"):
        load_cache(path)


def test_wrong_cache_format_is_also_a_cache_missing(tmp_path):
    path = tmp_path / "meals.json"
    write_cache(path, [], fmt="meals-cache/0")
    with pytest.raises(CacheMissing, match="format"):
        load_cache(path)
