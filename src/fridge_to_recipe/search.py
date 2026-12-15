"""Agent search: a FridgeList becomes one pick and its hand-off. Owner: chidochasherachael.

Claude gets two tools over the local meal cache (`rank_meals`, `get_meal`), judges the
shortlist, can relax the filters, and answers with one meal id. All the scoring and the
have / missing maths is plain code here, so it is the same every run.

Tools: issue #5. Good match, retries and the fallback: issue #8. Meal types: issue #6.
The loop: docs/research/agent-tool-runner.md.
"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Collection, Iterable
from functools import cache
from importlib.resources import files
from typing import Any, Literal

from anthropic import beta_tool
from anthropic.lib.tools import ToolError
from pydantic import BaseModel, ConfigDict, Field

from fridge_to_recipe.config import Settings
from fridge_to_recipe.contracts import FridgeIngredient, FridgeList, HandOff, Match
from fridge_to_recipe.matching import Matcher, catalogue_forms, default_staples, make_handoff, normalize
from fridge_to_recipe.meals import Meal, MealCache

log = logging.getLogger(__name__)

MealType = Literal["breakfast", "main meal", "dessert"]

SHORTLIST_SIZE = 10
DEFAULT_MAX_MISSING = 2   # where Claude starts, and the good-match cap (#8)
MAX_MAX_MISSING = 5       # as far as a retry may relax (#8)
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class EmptyFridgeList(ValueError):
    """Raised when a typed list has no ingredient TheMealDB knows."""


class NoMealFound(LookupError):
    """Raised when no meal of the chosen type uses anything on the fridge list."""


# --- the typed fridge list ---


def split_typed(text: str, catalogue: Iterable[str]) -> tuple[dict[str, FridgeIngredient], list[str]]:
    """Split on commas and new lines; a name takes its catalogue spelling, whatever its capitals.

    A typed name the catalogue has, ignoring capitals, keeps that spelling. Otherwise it is looked
    up through `matching.normalize`, so "Tomatos" finds Tomato, and then with "es" or "s" added,
    so "potato" finds Potatoes (the catalogue has only the plural). Two names that normalize the
    same ("Egg, Eggs") are one item: the first typed wins, which the Matcher would fold anyway.
    Where two catalogue names normalize the same, the one sorted first is used, as in the Matcher.

    Returns the ingredients found, by catalogue name, and the names the catalogue doesn't have.
    """
    catalogue = list(catalogue)
    forms = catalogue_forms(catalogue)
    by_lower = {c.lower(): c for c in catalogue}
    by_norm: dict[str, str] = {}
    for c in sorted(catalogue):
        by_norm.setdefault(normalize(c, forms), c)

    def lookup(label: str) -> str | None:
        if label.lower() in by_lower:
            return by_lower[label.lower()]
        for candidate in (label, label + "es", label + "s"):
            name = by_norm.get(normalize(candidate, forms))
            if name is not None:
                return name
        return None

    found: dict[str, FridgeIngredient] = {}
    seen: set[str] = set()
    unknown: list[str] = []
    for part in re.split(r"[,\n]", text):
        label = " ".join(part.split())
        if not label:
            continue
        name = lookup(label)
        if name is None:
            if label not in unknown:
                unknown.append(label)
            continue
        key = normalize(name, forms)
        if key not in seen:
            seen.add(key)
            found[name] = FridgeIngredient(name=name, label=label, source="typed")
    return found, unknown


def typed_fridge_list(text: str, catalogue: Iterable[str]) -> FridgeList:
    """The fridge list for a typed list alone (see `split_typed`).

    Names the catalogue doesn't have go to `not_in_catalogue` (shown as "You also have").
    """
    found, unknown = split_typed(text, catalogue)
    if not found:
        raise EmptyFridgeList(
            "None of that is an ingredient TheMealDB knows." if unknown else "The fridge list is empty."
        )
    return FridgeList(ingredients=list(found.values()), not_in_catalogue=unknown)


# --- meal types (#6) ---


@cache
def _meal_types() -> dict[str, Any]:
    return json.loads(files("fridge_to_recipe").joinpath("meal_types.json").read_text(encoding="utf-8"))


def meals_for(meal_type: MealType | None, cache: MealCache) -> list[Meal]:
    """The meals in one meal type, or in any of the three when `meal_type` is None.

    Side is in no meal type and the excluded ids are in none either, so neither is ever picked.
    """
    data = _meal_types()
    excluded = set(data["exclude_ids"])
    wanted = [data["meal_types"][meal_type]] if meal_type else list(data["meal_types"].values())
    categories = {c for w in wanted for c in w["categories"]}
    added = {i for w in wanted for i in w["add_ids"]}
    return [
        m for m in cache.meals.values()
        if m.id not in excluded and (m.category in categories or m.id in added)
    ]


# --- ranking (#5) and the good-match rule (#8) ---


class Candidate(BaseModel):
    """One shortlist entry. Counts are of distinct ingredients; staples and water are on neither side."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    name: str
    category: str | None
    have: int
    missing: int = Field(description="Includes the `maybe` lines.")
    assumed: int
    maybe: int
    unused: int = Field(description="Fridge items this recipe doesn't use.")
    good_match: bool
    label: str
    have_names: list[str] = Field(description="Recipe ingredients the fridge list covers: the meal's Have lines.")
    missing_names: list[str]


def is_good_match(match: Match) -> bool:
    """At most 2 missing, and more covered than missing. `Match.missing` already counts `maybe` lines."""
    return match.missing <= DEFAULT_MAX_MISSING and match.have > match.missing


def _distinct(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _candidate(meal: Meal, match: Match, fridge_names: Collection[str]) -> Candidate:
    used = {line.covered_by for line in match.lines if line.bucket == "have"}
    have_names = _distinct(line.ingredient for line in match.lines if line.bucket == "have")
    missing_names = _distinct(line.ingredient for line in match.lines if line.bucket == "missing")
    staples = _distinct(line.covered_by for line in match.lines if line.bucket == "assumed_staple")
    label = f"Missing {match.missing}: {', '.join(missing_names)}" if match.missing else f"You have all {match.have}"
    if staples:
        label += "\nAssumed in your pantry: " + ", ".join(staples)
    return Candidate(
        id=meal.id, name=meal.name, category=meal.category,
        have=match.have, missing=match.missing, assumed=match.assumed, maybe=match.maybe,
        unused=len(set(fridge_names) - used),
        good_match=is_good_match(match), label=label,
        have_names=have_names, missing_names=missing_names,
    )


def rank(
    matcher: Matcher,
    meals: Iterable[Meal],
    fridge_names: Collection[str],
    max_missing: int | None,
    must_include: Collection[str] = (),
) -> list[Candidate]:
    """Every meal that passes the filters, best first.

    Good matches first, then fewest missing, most have, most maybe (a missing line a general
    fridge name might cover), fewest unused, then name. A meal that uses nothing from the
    fridge is never listed. `must_include` holds fridge names every meal must use.
    """
    required = {name.casefold() for name in must_include}
    out = []
    for meal in meals:
        match = matcher.match(meal)
        if match.have == 0 or (max_missing is not None and match.missing > max_missing):
            continue
        used = {line.covered_by.casefold() for line in match.lines if line.bucket == "have" and line.covered_by}
        if required <= used:
            out.append(_candidate(meal, match, fridge_names))
    out.sort(key=lambda c: (not c.good_match, c.missing, -c.have, -c.maybe, c.unused, c.name, c.id))
    return out


# --- the agent ---


class SearchRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    fridge: FridgeList
    meal_type: MealType | None = Field(default=None, description="None means any. A hard filter when set (#6).")
    people: int | None = Field(default=None, ge=1)
    occasion: str = ""
    lighter: bool = False
    use_first: list[str] = Field(default_factory=list, description="Fridge names to use up first. A hint.")
    staples: list[str] | None = Field(
        default=None, description="Pantry staples ticked in My pantry (#15). None means the 10 defaults."
    )


class AgentAnswer(BaseModel):
    """Claude's final answer."""

    id: str = Field(description="The id of the chosen meal, from a rank_meals shortlist.")
    why: str = Field(description="One short sentence for the user on why this meal.")


class Usage(BaseModel):
    """Tokens over the whole run, for logging cost."""

    replies: int = 0
    input_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    output_tokens: int = 0

    def add(self, usage: Any) -> None:
        self.replies += 1
        for name in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"):
            setattr(self, name, getattr(self, name) + (getattr(usage, name, None) or 0))


class SearchResult(BaseModel):
    handoff: HandOff
    pick: Candidate
    why: str = Field(description="Claude's sentence; empty on fallback.")
    fallback: bool = Field(description="True when Claude didn't finish and the code picked.")
    top3: list[Candidate] = Field(default_factory=list, description="Filled only on fallback.")
    usage: Usage


SYSTEM_PROMPT = """\
You pick one meal for a home cook from a fixed set of TheMealDB recipes, using what is already in their fridge.

The user message is a JSON object: the fridge list, the meal type, the number of people, an occasion, \
whether they want something lighter, and the fridge items to use up first.

How to work:
1. Call rank_meals first, with max_missing 2 and an empty must_include. It scores every recipe against the \
fridge and returns the best shortlist. The fridge list, the pantry staples and the meal type are already \
applied; you cannot change them.
2. Prefer a meal marked good_match (at most 2 ingredients missing, and more covered than missing).
3. If no meal is a good match, relax and call rank_meals again: first drop must_include if you set it, \
then raise max_missing (5 at most). Retry at most twice. If still nothing is a good match, pick the best \
meal available; the app tells the user honestly what they would need to buy.
4. Use get_meal to check a candidate's ingredients and measures against the hints before you choose. \
Check one or two candidates, not all of them.
5. Answer with one id that appeared in a rank_meals shortlist, and one short, plain sentence saying why.

Hints, never filters: the occasion, the season and "lighter" help you choose between close candidates. \
They never rule a meal out. Favour meals that use the "use_first" items; to require one, pass it in must_include. \
The number of people is context only.

Rules:
- Never say or suggest a meal is healthy, low-calorie or right for any diet. There is no nutrition data. \
For "lighter", lean towards soups, salads, fish and vegetable dishes and away from fried or creamy ones, \
and describe the meal, not its health.
- Never rescale, convert or invent quantities. Do not put measures in your sentence.
- Do not mention ids, scores or tools in your sentence.
- In your sentence, name only ingredients the pick actually uses: its have_names or its "Assumed in your pantry" \
staples. Never mention other fridge items the recipe doesn't use.
"""


class SearchRun:
    """One search's state, and the two tools as Claude sees them.

    The fridge list, the ticked staples and the meal type live here, not in the tools'
    parameters, so Claude can't change them (#5).
    """

    def __init__(self, request: SearchRequest, cache: MealCache, staples: Collection[str] | None = None) -> None:
        self.request = request
        self.cache = cache
        self.fridge_names = request.fridge.names()
        if staples is None:
            staples = default_staples() if request.staples is None else request.staples
        self.matcher = Matcher(self.fridge_names, staples, cache.catalogue)
        self.pool = meals_for(request.meal_type, cache)
        self.shown: dict[str, Candidate] = {}
        self.last_shortlist: list[Candidate] = []  # the last one that wasn't empty

    @property
    def seen_ids(self) -> set[str]:
        return set(self.shown)

    def shortlist(self, max_missing: int | None, must_include: Collection[str] = ()) -> list[Candidate]:
        return rank(self.matcher, self.pool, self.fridge_names, max_missing, must_include)[:SHORTLIST_SIZE]

    def rank_meals(self, max_missing: int, must_include: list[str]) -> str:
        max_missing = max(0, min(max_missing, MAX_MAX_MISSING))
        shortlist = self.shortlist(max_missing, must_include)
        if shortlist:
            self.last_shortlist = shortlist
            self.shown.update((c.id, c) for c in shortlist)
        result: dict[str, Any] = {
            "max_missing": max_missing,
            "must_include": must_include,
            "shortlist": [c.model_dump() for c in shortlist],
        }
        if not any(c.good_match for c in shortlist):
            relax = "drop must_include" if must_include else f"raise max_missing (up to {MAX_MAX_MISSING})"
            if not shortlist:
                result["hint"] = f"No meals with at most {max_missing} missing. To relax, {relax}."
            elif max_missing >= MAX_MAX_MISSING and not must_include:
                result["hint"] = "No good match and nothing left to relax. Pick the best of these."
            else:
                result["hint"] = f"No good match here. To relax, {relax}; or pick the best of these."
        return json.dumps(result, ensure_ascii=False)

    def get_meal(self, id: str) -> str:
        meal = self.cache.meals.get(id)
        if meal is None:
            raise ToolError(f"No meal with id {id}. Use an id from the last shortlist.")
        return json.dumps(
            {
                "id": meal.id, "name": meal.name, "category": meal.category, "area": meal.area,
                "ingredients": [{"ingredient": line.ingredient, "measure": line.measure} for line in meal.lines],
            },
            ensure_ascii=False,
        )

    def tools(self) -> list[Any]:
        run = self

        @beta_tool(strict=True)
        def rank_meals(max_missing: int, must_include: list[str]) -> str:
            """Score every recipe against the fridge list and pantry staples; return the best shortlist (up to 10).

            Each candidate has counts of distinct ingredients (have, missing, assumed pantry staples,
            maybe, unused fridge items), a good_match flag, a label, the ingredients the fridge covers
            (have_names) and the missing ingredient names.
            An empty shortlist is not an error: follow the hint and relax.

            Args:
                max_missing: Drop meals with more missing ingredients than this. Start at 2; 5 at most.
                must_include: Fridge-list names every meal must use, spelled as in the fridge list. Empty means none.
            """
            return run.rank_meals(max_missing, must_include)

        @beta_tool(strict=True)
        def get_meal(id: str) -> str:
            """Get one recipe by id: its ingredients with measures, its category and its area.

            Args:
                id: A meal id from a rank_meals shortlist.
            """
            return run.get_meal(id)

        return [rank_meals, get_meal]

    def default_shortlist(self) -> list[Candidate]:
        """What the code ranks by itself when Claude never got a shortlist: default filters, then relaxed."""
        for max_missing in (DEFAULT_MAX_MISSING, MAX_MAX_MISSING, None):
            shortlist = self.shortlist(max_missing)
            if shortlist:
                return shortlist
        raise NoMealFound("No recipe uses anything on that fridge list. Try adding more ingredients.")


def _user_message(request: SearchRequest) -> str:
    return json.dumps(
        {
            "fridge": sorted(request.fridge.names()),
            "meal_type": request.meal_type or "any",
            "people": request.people,
            "occasion": request.occasion.strip(),
            "lighter": request.lighter,
            "use_first": request.use_first,
        },
        ensure_ascii=False,
    )


def _answer(message: Any) -> AgentAnswer | None:
    try:
        answer = getattr(message, "parsed_output", None)
    except ValueError:  # the reply was cut short or isn't the JSON we asked for
        return None
    return answer if isinstance(answer, AgentAnswer) else None


def run_search(request: SearchRequest, cache: MealCache, client: Any, settings: Settings) -> SearchResult:
    """Run the agent loop once and build the hand-off for its pick.

    If the run ends without a valid answer (the reply cap, max_tokens, a refusal, or an id that
    was never in a shortlist), the pick is the top of the last shortlist and `fallback` is True (#8).
    Anthropic API errors are not caught here.
    """
    run = SearchRun(request, cache)
    runner = client.beta.messages.tool_runner(
        model=settings.agent_model,
        max_tokens=16000,
        max_iterations=settings.agent_max_iterations,
        thread=False,
        output_config={"effort": settings.agent_effort},
        output_format=AgentAnswer,
        fallbacks="default",
        betas=[FALLBACK_BETA],
        cache_control={"type": "ephemeral"},
        system=SYSTEM_PROMPT,
        tools=run.tools(),
        messages=[{"role": "user", "content": _user_message(request)}],
    )
    usage = Usage()
    final = None
    for final in runner:
        usage.add(getattr(final, "usage", None))

    answer = _answer(final)
    if answer is not None and answer.id in run.shown:
        pick, why, fallback, top3 = run.shown[answer.id], answer.why, False, []
    else:
        log.warning(
            "agent search fell back: stop_reason=%s, answer id=%s, replies=%d",
            getattr(final, "stop_reason", None), answer.id if answer else None, usage.replies,
        )
        shortlist = run.last_shortlist or run.default_shortlist()
        pick, why, fallback, top3 = shortlist[0], "", True, shortlist[:3]

    meal = cache.meals[pick.id]
    handoff = make_handoff(meal, run.matcher.match(meal), request.people, request.fridge.not_in_catalogue)
    return SearchResult(handoff=handoff, pick=pick, why=why, fallback=fallback, top3=top3, usage=usage)
