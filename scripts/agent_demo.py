"""Dry-run backup for the app: a typed fridge list -> Claude's pick, with have / assumed / missing.

    uv run python scripts/agent_demo.py "Chicken, Eggs, Rice, Onions" --people 2
    uv run python scripts/agent_demo.py "Eggs, Milk, Bread" --meal-type breakfast --use-first Milk

Uses the default pantry staples. Needs data/meals.json (scripts/build_meal_cache.py) and
ANTHROPIC_API_KEY in .env. One run costs a few cents.
"""
from __future__ import annotations

import argparse
import sys

import anthropic

from fridge_to_recipe.config import MissingApiKey, load_settings
from fridge_to_recipe.display import FALLBACK_NOTE, buy_note, render
from fridge_to_recipe.meals import CacheMissing, load_cache
from fridge_to_recipe.pricing import cost_usd
from fridge_to_recipe.search import (
    EmptyFridgeList,
    NoMealFound,
    SearchRequest,
    SearchResult,
    run_search,
    typed_fridge_list,
)


def report(result: SearchResult, model: str) -> str:
    out = []
    if result.fallback:
        out += [FALLBACK_NOTE]
        out += [f"{n}. {c.name}: {c.label.replace(chr(10), '; ')}" for n, c in enumerate(result.top3, 1)]
        out.append("")
    else:
        out += [f"Why: {result.why}", ""]
    if not result.pick.good_match:
        out += [buy_note(result.pick.missing), ""]
    out += [render(result.handoff), ""]
    u = result.usage
    out.append(f"Replies from Claude: {u.replies}")
    out.append(
        f"Tokens: {u.input_tokens} in, {u.cache_creation_input_tokens} cache write, "
        f"{u.cache_read_input_tokens} cache read, {u.output_tokens} out"
    )
    try:
        out.append(f"Cost: ${cost_usd(model, u):.4f} ({model})")
    except KeyError:
        out.append(f"Cost: unknown (no price for {model})")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("fridge", help='comma-separated, e.g. "Chicken, Eggs, Rice, Onions"')
    parser.add_argument("--meal-type", choices=["breakfast", "main meal", "dessert"], default=None)
    parser.add_argument("--people", type=int, default=None)
    parser.add_argument("--occasion", default="")
    parser.add_argument("--lighter", action="store_true")
    parser.add_argument("--use-first", default="", help="comma-separated fridge items to use up first")
    args = parser.parse_args(argv)

    settings = load_settings()
    try:
        cache = load_cache()
        fridge = typed_fridge_list(args.fridge, cache.catalogue)
        try:
            use_first = sorted(typed_fridge_list(args.use_first, cache.catalogue).names() & fridge.names())
        except EmptyFridgeList:
            use_first = []
        request = SearchRequest(
            fridge=fridge, meal_type=args.meal_type, people=args.people,
            occasion=args.occasion, lighter=args.lighter, use_first=use_first,
        )
        client = anthropic.Anthropic(api_key=settings.require_api_key())
        result = run_search(request, cache, client, settings)
    except (CacheMissing, EmptyFridgeList, MissingApiKey, NoMealFound) as e:
        print(e, file=sys.stderr)
        return 1
    except anthropic.APIError as e:
        print(f"The Claude API call failed: {e}", file=sys.stderr)
        return 1
    print(report(result, settings.agent_model))
    return 0


if __name__ == "__main__":
    sys.exit(main())
