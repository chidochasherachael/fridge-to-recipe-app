"""Shopping list: the hand-off becomes what the user should buy (#14). Owner: ruvacynthia.

Input contract: `HandOff` (`handoff/1`) in contracts.py, agreed in issue #7.
"""
from __future__ import annotations

from fridge_to_recipe.contracts import HandOff, MatchLine
from fridge_to_recipe.display import row_text


def shopping_list(h: HandOff) -> list[str]:
    """One row per thing to buy, in recipe order, so the count matches `Match.missing`.

    Lines are grouped on the matcher's `key` (#7, 2026-12-10): "Onion" and "Onions" are one row,
    named as the recipe first wrote it, with each measure as written joined by " + ".
    Measures are never rescaled, whatever the number of people.
    """
    by_key: dict[str, list[MatchLine]] = {}
    for line in h.lines:
        if line.bucket == "missing":
            by_key.setdefault(line.key, []).append(line)
    rows = []
    for lines in by_key.values():
        measure = " + ".join(m for m in (line.measure.strip() for line in lines) if m)
        rows.append(row_text(lines[0].model_copy(update={"measure": measure})))
    return rows
