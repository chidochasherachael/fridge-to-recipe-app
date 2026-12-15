"""scripts/match_demo.py: the dry-run backup CLI."""
import importlib.util

from fridge_to_recipe.config import REPO_ROOT

_spec = importlib.util.spec_from_file_location("match_demo", REPO_ROOT / "scripts" / "match_demo.py")
demo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo)


def test_render_groups_lines():
    from fridge_to_recipe.contracts import HandOff

    h = HandOff.model_validate({
        "meal": {"id": "1", "name": "Pasta Bake"},
        "lines": [
            {"ingredient": "Spaghetti", "key": "spaghetti", "measure": "200g", "bucket": "have", "covered_by": "Penne Pasta", "note": "any_pasta"},
            {"ingredient": "Garlic", "key": "garlic", "measure": "1 clove", "bucket": "assumed_staple", "covered_by": "garlic"},
            {"ingredient": "Parsley", "key": "parsley", "measure": "", "bucket": "missing", "covered_by": None},
        ],
    })
    text = demo.render(h)
    assert text.index("Have") < text.index("Assumed in your pantry") < text.index("Missing")
    assert "Spaghetti (recipe's choice; any pasta you have works)" in text
    assert "- Parsley\n" in text + "\n"
