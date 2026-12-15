"""Matching: one meal's ingredient lines become have / assumed staple / missing. Owner: ruvacynthia.

The single matcher for the app (issue #7): agent search and `rank_meals` call it,
and the shopping list builds from its result, so the two never disagree.
Rules: issue #13 (rule 7 amended 2026-12-10: a staple's plain name typed into the fridge
covers every spelling of it). Build it once per search, then call `.match(meal)` per meal:

    m = Matcher(fridge_list.names(), ticked_staples, cache.catalogue)
    match = m.match(meal)
"""
from __future__ import annotations

import json
import unicodedata
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

from fridge_to_recipe.contracts import HandOff, Match, MatchLine, MealRef
from fridge_to_recipe.meals import Meal

# --- the normalizer (themealdb-api.md §4.2, #13 point 5) ---


def _base(name: str) -> str:
    """Steps 1-5: strip accents, lowercase, `_`/`-` to spaces, cut after a comma, collapse spaces."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = text.replace("_", " ").replace("-", " ").split(",", 1)[0]
    return " ".join(text.split())


def catalogue_forms(catalogue: Iterable[str]) -> frozenset[str]:
    """The catalogue after steps 1-5: what step 6 checks a singular form against."""
    return frozenset(_base(name) for name in catalogue)


def normalize(name: str, forms: Collection[str]) -> str:
    """Steps 1-6. Step 6 strips a trailing `es` or `s` only when the result is in `forms`."""
    text = _base(name)
    if text.endswith("es") and text[:-2] in forms:
        return text[:-2]
    if text.endswith("s") and text[:-1] in forms:
        return text[:-1]
    return text


# --- staples.json (#13 point 12) ---


@dataclass(frozen=True)
class Staple:
    name: str
    default: bool
    variants: tuple[str, ...]


@dataclass(frozen=True)
class Staples:
    staples: tuple[Staple, ...]
    always_on: tuple[str, ...]
    pasta_shapes: tuple[str, ...]


@cache
def load_staples() -> Staples:
    """Cached and shared by every caller, so all of it is frozen: tuples, frozen dataclasses."""
    data = json.loads(files("fridge_to_recipe").joinpath("staples.json").read_text(encoding="utf-8"))
    return Staples(
        staples=tuple(Staple(s["name"], s["default"], tuple(s["variants"])) for s in data["staples"]),
        always_on=tuple(data["always_on"]),
        pasta_shapes=tuple(data["pasta_shapes"]),
    )


def pantry_staples() -> list[Staple]:
    """Every staple My pantry can show, with its default tick."""
    return list(load_staples().staples)


def default_staples() -> set[str]:
    """The canonical names ticked by default (the 10 basics)."""
    return {s.name for s in load_staples().staples if s.default}


# --- the matcher (#13 points 2-11) ---


class Matcher:
    """Normalizes the fridge and pantry once; `.match(meal)` is then cheap."""

    def __init__(
        self,
        fridge_names: Collection[str],
        ticked_staples: Collection[str],
        catalogue: Iterable[str],
        general_names: Mapping[str, Iterable[str]] | None = None,
    ) -> None:
        self._forms = catalogue_forms(catalogue)
        self._norm_cache: dict[str, str] = {}
        staples = load_staples()

        known = {s.name for s in staples.staples}
        unknown = set(ticked_staples) - known
        if unknown:
            raise ValueError(f"unknown pantry staple(s): {sorted(unknown)}")

        # Sorted, so when two fridge names fold together ("Egg", "Eggs") the first one wins every run.
        self._fridge: dict[str, str] = {}
        for name in sorted(fridge_names):
            self._fridge.setdefault(self._n(name), name)
        # Rule 7, amended 2026-12-10: a staple's plain name in the fridge ("Garlic") covers every
        # spelling of it ("Garlic Clove", "Minced Garlic"), ticked or not. A specific spelling
        # ("Olive Oil") still covers only itself.
        self._fridge_staple: dict[str, str] = {}
        for staple in staples.staples:
            kept = self._fridge.get(self._n(staple.name))
            if kept is not None:
                for variant in staple.variants:
                    self._fridge_staple.setdefault(self._n(variant), kept)
        self._water = {self._n(w) for w in staples.always_on}
        self._pasta = {self._n(p) for p in staples.pasta_shapes}
        self._fridge_pasta = next(
            (name for name in sorted(fridge_names) if self._n(name) in self._pasta), None
        )
        self._staple_of: dict[str, str] = {}
        for staple in staples.staples:
            if staple.name in ticked_staples:
                for variant in staple.variants:
                    self._staple_of.setdefault(self._n(variant), staple.name)
        self._pasta_ticked = "pasta" in ticked_staples

        # Rule 11. The list itself is still to be decided (#20); off until then.
        # TODO(#20): default to the shared general_names.json once it exists.
        self._general_of: dict[str, str] = {}
        for general, specifics in (general_names or {}).items():
            kept = self._fridge.get(self._n(general))
            if kept is not None:
                for specific in specifics:
                    self._general_of.setdefault(self._n(specific), kept)

    def _n(self, name: str) -> str:
        norm = self._norm_cache.get(name)
        if norm is None:
            norm = self._norm_cache[name] = normalize(name, self._forms)
        return norm

    def _line(self, ingredient: str, measure: str, key: str) -> MatchLine:
        def line(bucket, covered_by=None, note=None):
            return MatchLine(
                ingredient=ingredient, key=key, measure=measure, bucket=bucket, covered_by=covered_by, note=note
            )

        if key in self._fridge:
            return line("have", self._fridge[key])
        if key in self._fridge_staple:
            return line("have", self._fridge_staple[key])
        is_pasta = key in self._pasta
        if is_pasta and self._fridge_pasta is not None:
            return line("have", self._fridge_pasta, "any_pasta")
        if key in self._staple_of:
            staple = self._staple_of[key]
            return line("assumed_staple", staple, "any_pasta" if staple == "pasta" else None)
        if is_pasta and self._pasta_ticked:
            return line("assumed_staple", "pasta", "any_pasta")
        if key in self._general_of:
            return line("missing", self._general_of[key], "general_name")
        return line("missing")

    def match(self, meal: Meal) -> Match:
        lines: list[MatchLine] = []
        distinct: dict[str, set[str]] = {"have": set(), "assumed_staple": set(), "missing": set(), "maybe": set()}
        for recipe_line in meal.lines:
            key = self._n(recipe_line.ingredient)
            if key in self._water:
                continue
            ml = self._line(recipe_line.ingredient, recipe_line.measure, key)
            lines.append(ml)
            distinct[ml.bucket].add(key)
            if ml.note == "general_name":
                distinct["maybe"].add(key)
        return Match(
            lines=lines,
            have=len(distinct["have"]),
            missing=len(distinct["missing"]),
            assumed=len(distinct["assumed_staple"]),
            maybe=len(distinct["maybe"]),
        )


def make_handoff(
    meal: Meal, match: Match, people: int | None = None, not_in_catalogue: Iterable[str] = ()
) -> HandOff:
    """The `handoff/1` for the recipe the user is looking at (#7). Re-run on a runner-up switch."""
    return HandOff(
        meal=MealRef(id=meal.id, name=meal.name, thumbnail=meal.thumbnail),
        people=people,
        lines=match.lines,
        not_in_catalogue=list(not_in_catalogue),
    )
