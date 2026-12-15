"""The meal cache: clean up and load data/meals.json (git-ignored).

Built on first load by meal_cache.py (or by hand with scripts/build_meal_cache.py),
using the ~54-call crawl in docs/research/themealdb-api.md section 5. Decided in issue #2.

The 20-slot ingredient layout is cleaned up once here (section 2b), so
`matching.py` only ever sees ingredient lines in recipe order (#13 point 1).
"""
from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

CACHE_FORMAT = "meals-cache/1"
SLOTS = 20


class CacheMissing(FileNotFoundError):
    """Raised when data/meals.json hasn't been built yet, or can't be built or read."""


class CacheUnreadable(CacheMissing, ValueError):
    """The cache file is there but can't be read: cut off, wrong format, or missing fields.

    A CacheMissing, so the app's `except meals.CacheMissing` shows it as a message, not a traceback.
    """


class MealLine(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ingredient: str = Field(min_length=1)
    measure: str  # as written; "" when the recipe gives none


class Meal(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    name: str
    thumbnail: str | None = None
    category: str | None = None
    area: str | None = None
    instructions: str | None = None
    youtube: str | None = None  # absent in caches built before it was kept
    lines: list[MealLine]


class MealCache(BaseModel):
    model_config = ConfigDict(frozen=True)

    built: str | None = None
    catalogue: list[str]
    meals: dict[str, Meal]


def _text(value: Any) -> str:
    """null, "" and whitespace-only all mean empty (section 2b)."""
    return value.strip() if isinstance(value, str) else ""


def clean_meal(raw: dict[str, Any]) -> Meal:
    """Turn a TheMealDB meal record into a Meal with its ingredient lines in recipe order."""
    lines = []
    for n in range(1, SLOTS + 1):
        ingredient = _text(raw.get(f"strIngredient{n}"))
        if ingredient:
            lines.append(MealLine(ingredient=ingredient, measure=_text(raw.get(f"strMeasure{n}"))))
    return Meal(
        id=_text(raw.get("idMeal")),
        name=_text(raw.get("strMeal")),
        thumbnail=_text(raw.get("strMealThumb")) or None,
        category=_text(raw.get("strCategory")) or None,
        area=_text(raw.get("strArea")) or None,
        instructions=_text(raw.get("strInstructions")) or None,
        youtube=_text(raw.get("strYoutube")) or None,
        lines=lines,
    )


def _stderr(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def load_cache(
    path: Path | None = None,
    *,
    build: bool = True,
    fetch: Callable[[str], dict[str, Any]] | None = None,
    say: Callable[[str], None] = _stderr,
) -> MealCache:
    """Load data/meals.json (or `path`), building it first if it's missing.

    The build is about 54 TheMealDB calls (~35 s) and happens once; `say` gets one
    "Building meal cache…" line (the app can pass `st.info`). `build=False` raises
    CacheMissing instead; `fetch` replaces the network in tests.
    """
    if path is None:
        from fridge_to_recipe.config import load_settings

        path = load_settings().meals_cache
    if not path.exists():
        how = "Build it with: uv run python scripts/build_meal_cache.py"
        if not build:
            raise CacheMissing(f"No meal cache at {path}. {how}")
        from fridge_to_recipe.meal_cache import EmptyCrawl, build_cache

        say("Building meal cache… (first run only: about 54 calls to TheMealDB, under a minute)")
        try:
            build_cache(path, fetch)
        except EmptyCrawl as e:
            raise CacheMissing(f"Couldn't build the meal cache: {e}; got no meals. {how}") from e
        except OSError as e:
            raise CacheMissing(f"Couldn't build the meal cache ({e}). {how}") from e
    rebuild = f"Delete {path} and rebuild it: uv run python scripts/build_meal_cache.py"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("format") != CACHE_FORMAT:
            raise CacheUnreadable(
                f"Meal cache format is {data.get('format')!r}, expected {CACHE_FORMAT!r}. {rebuild}"
            )
        meals = [_cached_meal(m) for m in data["meals"]]
        return MealCache(built=data.get("built"), catalogue=data["catalogue"], meals={m.id: m for m in meals})
    except CacheUnreadable:
        raise
    except (ValueError, KeyError, TypeError, AttributeError) as e:  # JSONDecodeError, ValidationError are ValueErrors
        raise CacheUnreadable(f"Couldn't read the meal cache ({type(e).__name__}). {rebuild}") from e


def _known(model: type[BaseModel], data: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in data.items() if k in model.model_fields}


def _cached_meal(data: dict[str, Any]) -> Meal:
    """A Meal from the cache, dropping fields this version doesn't know.

    A cache built on another branch can carry newer fields (ui-polish adds `youtube`).
    Meal itself stays `extra="forbid"`, so code that builds one still gets checked.
    """
    meal = _known(Meal, data)
    meal["lines"] = [_known(MealLine, line) for line in data.get("lines", [])]
    return Meal.model_validate(meal)
