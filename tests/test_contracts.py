import pytest
from pydantic import ValidationError

from fridge_to_recipe.contracts import FridgeList

# The example from docs/research/fridge-photo-input.md section 7a.
EXAMPLE = {
    "format": "fridge-list/1",
    "ingredients": [
        {"name": "Red Pepper", "label": "red bell pepper", "source": "photo"},
        {"name": "Eggs", "label": "eggs", "source": "both"},
        {"name": "Natural Yoghurt", "label": "natural yogurt", "source": "photo"},
        {"name": "Spinach", "label": "spinach", "source": "typed"},
    ],
    "not_in_catalogue": ["leftover chilli"],
}


def test_spec_example_parses():
    fl = FridgeList.model_validate(EXAMPLE)
    assert fl.names() == {"Red Pepper", "Eggs", "Natural Yoghurt", "Spinach"}
    assert fl.not_in_catalogue == ["leftover chilli"]


def test_round_trips_through_json():
    fl = FridgeList.model_validate(EXAMPLE)
    assert FridgeList.model_validate_json(fl.model_dump_json()) == fl


def test_not_in_catalogue_defaults_to_empty():
    assert FridgeList(ingredients=EXAMPLE["ingredients"]).not_in_catalogue == []


@pytest.mark.parametrize(
    "change",
    [
        {"format": "fridge-list/2"},
        {"ingredients": []},  # rule 7b.5: never call the agent with nothing
        {"ingredients": [{"name": "Eggs", "label": "eggs", "source": "fridge"}]},
        {"ingredients": [{"name": "", "label": "eggs", "source": "typed"}]},
        {"ingredients": [{"name": "Eggs", "label": "eggs", "source": "typed", "confidence": "high"}]},  # rule 7b.3
        {"extra": True},
    ],
    ids=["wrong-format", "empty", "bad-source", "blank-name", "scan-field-leaks", "extra-field"],
)
def test_rejects_invalid(change):
    with pytest.raises(ValidationError):
        FridgeList.model_validate({**EXAMPLE, **change})


def test_rejects_duplicate_names_case_insensitively():
    items = [
        {"name": "Eggs", "label": "eggs", "source": "photo"},
        {"name": "eggs", "label": "eggs", "source": "typed"},
    ]
    with pytest.raises(ValidationError, match="duplicate"):
        FridgeList(ingredients=items)


def test_unknown_names_uses_exact_catalogue_spelling():
    fl = FridgeList.model_validate(EXAMPLE)
    catalogue = {"Red Pepper", "Eggs", "Natural Yoghurt", "spinach"}
    assert fl.unknown_names(catalogue) == ["Spinach"]


# --- Match, MatchLine and HandOff (issues #13 and #7) ---

from fridge_to_recipe.contracts import HandOff, Match, MatchLine  # noqa: E402

# The example from the #7 draft proposal (agreed 2026-12-06).
HANDOFF = {
    "format": "handoff/1",
    "meal": {
        "id": "52772",
        "name": "Teriyaki Chicken Casserole",
        "thumbnail": "https://www.themealdb.com/images/media/meals/wvpsxx1468256321.jpg",
    },
    "people": 2,
    "lines": [
        {"ingredient": "Chicken Breasts", "key": "chicken breast", "measure": "2", "bucket": "have", "covered_by": "Chicken Breasts"},
        {"ingredient": "soy sauce", "key": "soy sauce", "measure": "3/4 cup", "bucket": "missing", "covered_by": None},
        {"ingredient": "Garlic", "key": "garlic", "measure": "1 clove", "bucket": "assumed_staple", "covered_by": "garlic"},
        {"ingredient": "Spaghetti", "key": "spaghetti", "measure": "200g", "bucket": "have", "covered_by": "Penne Pasta", "note": "any_pasta"},
        {"ingredient": "Parsley", "key": "parsley", "measure": "", "bucket": "missing", "covered_by": None},
    ],
    "not_in_catalogue": ["leftover chilli"],
    "attribution": "Recipe data and imagery: TheMealDB (https://www.themealdb.com/)",
}


def test_handoff_example_round_trips():
    h = HandOff.model_validate(HANDOFF)
    assert h.lines[3].note == "any_pasta"
    assert h.lines[4].measure == ""  # blank measure passes through
    assert HandOff.model_validate_json(h.model_dump_json()) == h


def test_handoff_defaults():
    h = HandOff(meal=HANDOFF["meal"], lines=[])
    assert h.format == "handoff/1"
    assert h.people is None
    assert h.not_in_catalogue == []
    assert "TheMealDB" in h.attribution


@pytest.mark.parametrize(
    "change",
    [{"format": "handoff/2"}, {"people": 0}, {"extra": True}],
    ids=["wrong-format", "zero-people", "extra-field"],
)
def test_handoff_rejects_invalid(change):
    with pytest.raises(ValidationError):
        HandOff.model_validate({**HANDOFF, **change})


@pytest.mark.parametrize(
    "line",
    [
        {"ingredient": "Salt", "key": "salt", "measure": "", "bucket": "pantry", "covered_by": None},
        {"ingredient": "Salt", "key": "salt", "measure": "", "bucket": "missing", "covered_by": None, "note": "alias"},
        {"ingredient": "", "key": "salt", "measure": "", "bucket": "missing", "covered_by": None},
        {"ingredient": "Salt", "measure": "", "bucket": "missing", "covered_by": None},
        {"ingredient": "Salt", "key": "", "measure": "", "bucket": "missing", "covered_by": None},
    ],
    ids=["bad-bucket", "bad-note", "blank-ingredient", "no-key", "blank-key"],
)
def test_matchline_rejects_invalid(line):
    with pytest.raises(ValidationError):
        MatchLine.model_validate(line)


def test_match_counts_cannot_be_negative():
    with pytest.raises(ValidationError):
        Match(lines=[], have=-1, missing=0, assumed=0, maybe=0)
