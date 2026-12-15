"""The crawl in fridge_to_recipe.meal_cache, with a fake fetch (never the network)."""
from fridge_to_recipe import meal_cache as build


def meal(id_, name):
    return {"idMeal": id_, "strMeal": name, "strIngredient1": "Rice", "strMeasure1": "1 cup"}


def fake_api(responses):
    calls = []

    def fetch(path):
        calls.append(path)
        return responses.get(path, {"meals": None})

    return fetch, calls


def test_collect_crawls_letters_then_fills_gaps_from_categories():
    responses = {
        "search.php?f=a": {"meals": [meal("1", "Apple Pie")]},
        "search.php?f=b": {"meals": [meal("2", "Bread"), meal("1", "Apple Pie")]},  # duplicate across letters
        "list.php?c=list": {"meals": [{"strCategory": "Dessert"}, {"strCategory": "Misc"}]},
        "filter.php?c=Dessert": {"meals": [{"idMeal": "1"}, {"idMeal": "3"}]},
        "filter.php?c=Misc": {"meals": [{"idMeal": "2"}]},
        "lookup.php?i=3": {"meals": [meal("3", "Æbleskiver")]},
        "list.php?i=list": {"meals": [{"strIngredient": "Rice"}, {"strIngredient": " Eggs "}, {"strIngredient": None}]},
    }
    fetch, calls = fake_api(responses)
    raw_meals, catalogue = build.collect(fetch)

    assert sorted(m["idMeal"] for m in raw_meals) == ["1", "2", "3"]
    assert catalogue == ["Rice", "Eggs"]
    assert [c for c in calls if c.startswith("lookup.php")] == ["lookup.php?i=3"]  # only the gap
    assert sum(c.startswith("search.php?f=") for c in calls) == 36  # a-z and 0-9


def test_non_list_meals_mean_no_results():
    responses = {
        "search.php?f=a": {"meals": "Invalid ID"},
        "list.php?c=list": {"meals": [{"strCategory": "Beef"}]},
        "filter.php?c=Beef": {"meals": [{"idMeal": "9"}]},
        "lookup.php?i=9": {"meals": "Invalid ID"},
        "list.php?i=list": {"meals": None},
    }
    fetch, _ = fake_api(responses)
    raw_meals, catalogue = build.collect(fetch)
    assert raw_meals == []
    assert catalogue == []


def test_cache_document_is_loadable(tmp_path):
    from fridge_to_recipe.meals import load_cache

    path = tmp_path / "meals.json"
    build.write_cache(path, [meal("1", " Apple Pie")], ["Rice"])
    cache = load_cache(path)
    assert cache.meals["1"].name == "Apple Pie"
    assert cache.catalogue == ["Rice"]
