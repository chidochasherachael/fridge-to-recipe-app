"""Build (or rebuild) data/meals.json by hand: every TheMealDB meal plus the ingredient catalogue.

    uv run python scripts/build_meal_cache.py

The app also builds it on first run (meals.load_cache). The crawl itself lives in
fridge_to_recipe.meal_cache; this script just runs it and reports.
"""
from __future__ import annotations

import sys

from fridge_to_recipe.config import load_settings
from fridge_to_recipe.meal_cache import EmptyCrawl, build_cache


def main() -> int:
    path = load_settings().meals_cache
    print("Downloading TheMealDB meals (about 54 calls)...")
    try:
        meals, names = build_cache(path)
    except (EmptyCrawl, OSError) as e:
        print(f"{e}; the cache was not written.", file=sys.stderr)
        return 1
    print(f"Wrote {meals} meals and {names} ingredient names to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
