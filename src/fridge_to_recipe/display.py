"""How a hand-off reads: the have / assumed / missing rows, shared by the app and the demo scripts.

One place for the wording, so the Streamlit page and the command line never disagree.
"""
from __future__ import annotations

import re

from fridge_to_recipe.contracts import HandOff, MatchLine

GROUPS = [("have", "Have"), ("assumed_staple", "Assumed in your pantry"), ("missing", "Missing")]


def row_text(line: MatchLine) -> str:
    """One recipe line as the user reads it: the recipe's own words, then what covered it."""
    text = line.ingredient
    if line.note == "any_pasta":
        text += " (recipe's choice; any pasta you have works)"
    if line.measure:
        text += f": {line.measure}"
    if line.note == "general_name":
        text += f" (you have {line.covered_by}: check if it works)"
    elif line.covered_by and line.bucket != "missing" and line.covered_by.lower() != line.ingredient.lower():
        text += f"  [using your {line.covered_by}]"
    return text


def grouped(h: HandOff) -> list[tuple[str, list[str]]]:
    """(title, rows) for Have, Assumed in your pantry and Missing, in that order."""
    return [(title, [row_text(line) for line in h.lines if line.bucket == bucket]) for bucket, title in GROUPS]


def render(h: HandOff) -> str:
    """The whole hand-off as plain text, for the command line."""
    out = [f"{h.meal.name} (TheMealDB #{h.meal.id})"]
    if h.people:
        out.append(f"For {h.people} people (measures as the recipe wrote them)")
    for title, rows in grouped(h):
        out += ["", f"{title} ({len(rows)})"] + ([f"- {row}" for row in rows] or ["- nothing"])
    if h.not_in_catalogue:
        out += ["", "You also have: " + ", ".join(h.not_in_catalogue)]
    out += ["", h.attribution]
    return "\n".join(out)


def buy_note(missing: int) -> str:
    """The honest note for a pick that isn't a good match (#8)."""
    return f"No close match: you'd need to buy {missing} {'thing' if missing == 1 else 'things'} for this one."


FALLBACK_NOTE = "Claude didn't finish, so this is the top match by score. The top matches were:"


def summary_badge(missing: int) -> str:
    """The one-line answer at the top of the recipe card: is there anything to buy?"""
    if missing == 0:
        return "You have everything 🎉"
    return f"Buy {missing} {'thing' if missing == 1 else 'things'}"


_STEP_HEADING = re.compile(r"^(step\s*)?\d+[.:)]?$", re.IGNORECASE)        # "step 1", "1", "2." on their own line
_STEP_NUMBER = re.compile(r"^(step\s*\d+\s*[.:)\-]?|\d+[.)])\s+", re.IGNORECASE)  # "1. ", "2) ", "Step 3: "


def recipe_steps(instructions: str | None) -> list[str]:
    """TheMealDB's method text as a list of steps, without its own step headings or numbers.

    The app numbers the steps itself, so "step 1" lines and "1." prefixes are dropped.
    A number that is a quantity ("2Tbs. of sugar", "1 large onion") is kept.
    """
    steps = []
    for line in (instructions or "").splitlines():
        line = line.strip()
        if not line or _STEP_HEADING.match(line):
            continue
        steps.append(_STEP_NUMBER.sub("", line, count=1).strip())
    return [step for step in steps if step]
