"""staples.json: the pantry staples, water and pasta shapes (#13 point 12, themealdb-api.md §4)."""
import dataclasses

import pytest

from fridge_to_recipe.config import load_settings
from fridge_to_recipe.matching import catalogue_forms, load_staples, normalize

DEFAULTS = {"salt", "pepper", "oil", "sugar", "flour", "butter", "garlic", "canned tomatoes", "rice", "pasta"}
EXTRAS = {"chickpeas", "onion", "stock cube", "vinegar", "soy sauce", "eggs"}

# Catalogue names that look like a staple but must never count as one (§4 and ingredient-matching.md §8b).
TRAPS = [
    "red pepper", "green pepper", "yellow pepper", "cayenne pepper",
    "garlic powder", "garlic granules", "ginger garlic paste",
    "rice vinegar", "rice flour", "brown rice", "sushi rice",
    "chickpea flour", "self-raising flour", "corn flour",
    "peanut butter", "vegan butter", "icing sugar", "sugar snap peas",
    "sesame seed oil", "peanut oil", "celery salt",
    "tomato puree", "plum tomatoes", "water chestnut",
]


@pytest.fixture(scope="module")
def staples():
    return load_staples()


def test_ten_defaults_and_six_extras(staples):
    assert {s.name for s in staples.staples if s.default} == DEFAULTS
    assert {s.name for s in staples.staples if not s.default} == EXTRAS


def test_onion_is_an_unticked_extra(staples):
    # Decided 2026-12-01 (themealdb-api.md §4), re-confirmed 2026-12-07.
    onion = next(s for s in staples.staples if s.name == "onion")
    assert onion.default is False


def test_butter_has_the_prep_variants(staples):
    # ingredient-matching.md §8 item 5.
    butter = next(s for s in staples.staples if s.name == "butter")
    assert {"melted butter", "chilled butter"} <= set(butter.variants)


def test_stock_cube_has_the_catalogue_spellings(staples):
    stock = next(s for s in staples.staples if s.name == "stock cube")
    assert {"chicken stock cube", "vegetable stock cube", "beef stock cubes"} <= set(stock.variants)


def test_water_and_pasta_shapes(staples):
    assert set(staples.always_on) == {"water", "cold water", "warm water", "boiling water"}
    assert len(staples.pasta_shapes) == 13
    assert "lasagne sheets" not in staples.pasta_shapes


def test_staples_cannot_be_changed_by_a_caller(staples):
    # load_staples() is cached and shared: nobody may change it for everyone else (review of #22).
    assert isinstance(staples.staples, tuple)
    assert isinstance(staples.always_on, tuple)
    assert isinstance(staples.pasta_shapes, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        staples.always_on = ()
    assert load_staples() is staples


@pytest.mark.parametrize("trap", TRAPS)
def test_no_trap_is_a_variant(staples, trap):
    all_variants = {v for s in staples.staples for v in s.variants} | set(staples.always_on)
    assert trap not in all_variants


def test_every_name_is_in_the_real_catalogue(staples):
    cache = load_settings().meals_cache
    if not cache.exists():
        pytest.skip("no data/meals.json; run scripts/build_meal_cache.py")
    from fridge_to_recipe.meals import load_cache

    catalogue = load_cache(cache).catalogue
    forms = catalogue_forms(catalogue)
    norm = {normalize(c, forms) for c in catalogue}
    # Names §4 lists that the catalogue doesn't have (ingredient-matching.md §8b). Harmless.
    # "stock cube": kept as a spelling; the catalogue only has the three flavoured ones.
    known_absent = {"table salt", "long grain rice", "stock cube"}
    names = [*(v for s in staples.staples for v in s.variants), *staples.always_on, *staples.pasta_shapes]
    missing = [n for n in names if n not in known_absent and normalize(n, forms) not in norm]
    assert missing == []
