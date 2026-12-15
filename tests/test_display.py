"""display.py: the have / assumed / missing rows shared by the app and the demo scripts."""
from fridge_to_recipe.contracts import HandOff, MatchLine
import pytest

from fridge_to_recipe.display import GROUPS, recipe_steps, render, row_text, summary_badge

HANDOFF = HandOff.model_validate({
    "meal": {"id": "1", "name": "Pasta Bake"},
    "people": 2,
    "lines": [
        {"ingredient": "Spaghetti", "key": "spaghetti", "measure": "200g", "bucket": "have", "covered_by": "Penne Pasta", "note": "any_pasta"},
        {"ingredient": "Garlic", "key": "garlic", "measure": "1 clove", "bucket": "assumed_staple", "covered_by": "garlic"},
        {"ingredient": "Parsley", "key": "parsley", "measure": "", "bucket": "missing", "covered_by": None},
    ],
    "not_in_catalogue": ["leftover chilli"],
})


def line(**kw):
    return MatchLine(**{"measure": "", "bucket": "have", "key": kw["ingredient"].casefold(), **kw})


def test_groups_are_have_then_assumed_then_missing():
    assert [title for _, title in GROUPS] == ["Have", "Assumed in your pantry", "Missing"]


def test_a_row_is_the_ingredient_and_its_measure_as_written():
    assert row_text(line(ingredient="Eggs", measure="2 large", covered_by="Eggs")) == "Eggs: 2 large"
    assert row_text(line(ingredient="Parsley", bucket="missing")) == "Parsley"


def test_a_row_says_what_covered_it_when_the_name_differs():
    assert row_text(line(ingredient="Egg", measure="1", covered_by="Eggs")) == "Egg: 1  [using your Eggs]"


def test_a_pasta_row_says_any_pasta_works():
    assert row_text(HANDOFF.lines[0]).startswith("Spaghetti (recipe's choice; any pasta you have works): 200g")


def test_a_general_name_row_is_a_hint_to_check():
    row = row_text(line(ingredient="Chicken Breast", bucket="missing", covered_by="Chicken", note="general_name"))
    assert row == "Chicken Breast (you have Chicken: check if it works)"


def test_render_groups_lines_and_ends_with_the_attribution():
    text = render(HANDOFF)
    assert text.startswith("Pasta Bake (TheMealDB #1)\nFor 2 people (measures as the recipe wrote them)")
    assert text.index("Have (1)") < text.index("Assumed in your pantry (1)") < text.index("Missing (1)")
    assert "- Parsley\n" in text
    assert "You also have: leftover chilli" in text
    assert text.endswith(HANDOFF.attribution)


def test_the_buy_note_counts_things_in_plain_english():
    from fridge_to_recipe.display import buy_note

    assert buy_note(1) == "No close match: you'd need to buy 1 thing for this one."
    assert buy_note(4) == "No close match: you'd need to buy 4 things for this one."


@pytest.mark.parametrize("missing, says", [(0, "You have everything 🎉"), (1, "Buy 1 thing"), (2, "Buy 2 things")])
def test_the_summary_badge_says_how_much_to_buy(missing, says):
    assert summary_badge(missing) == says


def test_steps_drop_the_step_headings_themealdb_puts_on_their_own_line():
    text = "step 1\r\nChop the onion.\r\n\r\nstep 2\r\nFry it."
    assert recipe_steps(text) == ["Chop the onion.", "Fry it."]


def test_steps_drop_bare_numbers_and_leading_numbering():
    assert recipe_steps("1\r\nHeat the oil.\r\n2\r\nAdd the eggs.") == ["Heat the oil.", "Add the eggs."]
    assert recipe_steps("1. Heat the oil.\n2) Add the eggs.\nStep 3: Serve.") == [
        "Heat the oil.", "Add the eggs.", "Serve.",
    ]


def test_steps_keep_numbers_that_are_quantities():
    assert recipe_steps("2Tbs. of sugar\n1 large onion, chopped") == ["2Tbs. of sugar", "1 large onion, chopped"]


@pytest.mark.parametrize("text", [None, "", "  \r\n "])
def test_no_instructions_means_no_steps(text):
    assert recipe_steps(text) == []
