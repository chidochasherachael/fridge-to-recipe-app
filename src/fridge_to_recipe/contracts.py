"""The contracts between steps, shared by everyone who builds one.

- `FridgeList` (`fridge-list/1`): review screen -> agent search.
  Spec: docs/research/fridge-photo-input.md section 7.
- `MatchLine` and `Match`: what `matching.py` returns for one meal (issue #13).
- `HandOff` (`handoff/1`): agent search -> shopping list (issue #7, agreed
  2026-12-06). Its `lines` reuse `MatchLine`.

Change a contract here and both sides' tests see it.
"""
from __future__ import annotations

from collections.abc import Collection
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FridgeIngredient(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, description="Exactly a TheMealDB strIngredient; the only field used for matching.")
    label: str = Field(min_length=1, description="What the user saw or typed; display only.")
    source: Literal["photo", "typed", "both"]


class FridgeList(BaseModel):
    """The confirmed ingredients the agent receives (`fridge-list/1`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    format: Literal["fridge-list/1"] = "fridge-list/1"
    ingredients: list[FridgeIngredient] = Field(min_length=1)
    not_in_catalogue: list[str] = Field(default_factory=list)

    @field_validator("ingredients")
    @classmethod
    def _no_duplicate_names(cls, ingredients: list[FridgeIngredient]) -> list[FridgeIngredient]:
        seen: set[str] = set()
        for item in ingredients:
            key = item.name.casefold()
            if key in seen:
                raise ValueError(f"duplicate ingredient name: {item.name!r} (rule 7b.1)")
            seen.add(key)
        return ingredients

    def unknown_names(self, catalogue: Collection[str]) -> list[str]:
        """Names not spelled exactly as in TheMealDB's ingredient catalogue."""
        known = set(catalogue)
        return [i.name for i in self.ingredients if i.name not in known]

    def names(self) -> set[str]:
        return {i.name for i in self.ingredients}


Bucket = Literal["have", "assumed_staple", "missing"]
Note = Literal["any_pasta", "general_name"]

ATTRIBUTION = "Recipe data and imagery: TheMealDB (https://www.themealdb.com/)"


class MatchLine(BaseModel):
    """One recipe line, as written, with what covered it (#13 point 3).

    A `missing` line with `covered_by` set (note `general_name`) is a hint, never coverage.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    ingredient: str = Field(min_length=1, description="As the recipe wrote it.")
    key: str = Field(
        min_length=1,
        description="The matcher's normalized name. Group and count on this; show `ingredient` (#7, 2026-12-08).",
    )
    measure: str = Field(description="As the recipe wrote it; never rescaled. May be blank.")
    bucket: Bucket
    covered_by: str | None = None
    note: Note | None = None


class Match(BaseModel):
    """The matcher's result for one meal. Counts are of distinct ingredients; water is left out."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    lines: list[MatchLine]
    have: int = Field(ge=0)
    missing: int = Field(ge=0)
    assumed: int = Field(ge=0)
    maybe: int = Field(ge=0)


class MealRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    thumbnail: str | None = None


class HandOff(BaseModel):
    """The chosen recipe and its breakdown, handed to the shopping list (`handoff/1`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    format: Literal["handoff/1"] = "handoff/1"
    meal: MealRef
    people: int | None = Field(default=None, ge=1, description="Passed through; never changes a measure.")
    lines: list[MatchLine]
    not_in_catalogue: list[str] = Field(default_factory=list)
    attribution: str = ATTRIBUTION
