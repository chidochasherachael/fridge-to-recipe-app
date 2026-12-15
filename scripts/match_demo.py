"""Dry-run backup: a typed fridge list + one meal -> have / assumed / missing.

    uv run python scripts/match_demo.py "Chicken Breasts, Eggs, Rice" 52772 [--people 2]

Uses the default pantry staples. Builds data/meals.json on first run if it's missing.
"""
from __future__ import annotations

import argparse
import sys

from fridge_to_recipe.display import render
from fridge_to_recipe.matching import Matcher, default_staples, make_handoff
from fridge_to_recipe.meals import CacheMissing, load_cache
from fridge_to_recipe.search import EmptyFridgeList, typed_fridge_list


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("fridge", help='comma-separated, e.g. "Chicken Breasts, Eggs, Rice"')
    parser.add_argument("meal_id", help="a TheMealDB meal id, e.g. 52772")
    parser.add_argument("--people", type=int, default=None)
    args = parser.parse_args(argv)

    try:
        cache = load_cache()
    except CacheMissing as e:
        print(e, file=sys.stderr)
        return 1
    meal = cache.meals.get(args.meal_id)
    if meal is None:
        print(f"No meal {args.meal_id} in the cache.", file=sys.stderr)
        return 1
    try:
        fridge = typed_fridge_list(args.fridge, cache.catalogue)
    except EmptyFridgeList as e:
        print(e, file=sys.stderr)
        return 1
    match = Matcher(fridge.names(), default_staples(), cache.catalogue).match(meal)
    print(render(make_handoff(meal, match, people=args.people, not_in_catalogue=fridge.not_in_catalogue)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
