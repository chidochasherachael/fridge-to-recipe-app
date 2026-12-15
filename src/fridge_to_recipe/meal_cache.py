"""Build data/meals.json: every TheMealDB meal plus the ingredient catalogue.

In the package (not only in scripts/) so `meals.load_cache()` can build the
cache on first run, which the hosted app needs: it can't run a script.

About 54 calls on the free key (docs/research/themealdb-api.md section 5):
1. search.php?f= for a-z and 0-9 (36 calls), full meal records;
2. filter.php?c= for each category (15 calls), to find meals the letters miss;
3. lookup.php?i= for those (about 2 calls);
4. list.php?i=list for the catalogue (1 call).

The cache is git-ignored: we fetch it, we never commit or redistribute it.
"""
from __future__ import annotations

import json
import os
import string
import tempfile
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fridge_to_recipe.meals import CACHE_FORMAT, clean_meal

Fetch = Callable[[str], dict[str, Any]]


class EmptyCrawl(RuntimeError):
    """The API answered, but with no meals or no catalogue."""


def _meals(response: dict[str, Any]) -> list[dict[str, Any]]:
    """Anything but a list means no results: null, "Invalid ID", ... (section 2d)."""
    meals = response.get("meals")
    return meals if isinstance(meals, list) else []


def collect(fetch: Fetch) -> tuple[list[dict[str, Any]], list[str]]:
    """Return (raw meal records, catalogue names). `fetch` takes a path like 'search.php?f=a'."""
    by_id: dict[str, dict[str, Any]] = {}
    for ch in string.ascii_lowercase + string.digits:
        for m in _meals(fetch(f"search.php?f={ch}")):
            by_id.setdefault(m["idMeal"], m)

    category_ids: list[str] = []
    for c in _meals(fetch("list.php?c=list")):
        name = (c.get("strCategory") or "").strip()
        if name:
            category_ids += [m["idMeal"] for m in _meals(fetch(f"filter.php?c={name}"))]

    for id_ in dict.fromkeys(category_ids):  # keep order, no repeats
        if id_ not in by_id:
            for m in _meals(fetch(f"lookup.php?i={id_}")):
                by_id.setdefault(m["idMeal"], m)

    catalogue = []
    for i in _meals(fetch("list.php?i=list")):
        name = i.get("strIngredient")
        if isinstance(name, str) and name.strip():
            catalogue.append(name.strip())
    return list(by_id.values()), catalogue


def write_cache(path: Path, raw_meals: list[dict[str, Any]], catalogue: list[str]) -> None:
    """Write to a temp file, then rename: a reader never sees half a cache,
    and two app sessions building at once just both write a whole one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "format": CACHE_FORMAT,
        "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "TheMealDB (https://www.themealdb.com/)",
        "catalogue": catalogue,
        "meals": [clean_meal(m).model_dump() for m in raw_meals],
    }
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".meals-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def http_fetch(key: str, pause: float = 0.1) -> Fetch:
    base = f"https://www.themealdb.com/api/json/v1/{key}/"

    def fetch(path: str) -> dict[str, Any]:
        url = base + urllib.parse.quote(path, safe="?=&")
        req = urllib.request.Request(url, headers={"User-Agent": "fridge-to-recipe/0.1"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.load(resp)
        time.sleep(pause)
        return data if isinstance(data, dict) else {}

    return fetch


def build_cache(path: Path, fetch: Fetch | None = None) -> tuple[int, int]:
    """Crawl and write the cache. Returns (meals, catalogue names). Raises EmptyCrawl or OSError."""
    if fetch is None:
        from fridge_to_recipe.config import load_settings

        fetch = http_fetch(load_settings().mealdb_key)
    raw_meals, catalogue = collect(fetch)
    if not raw_meals or not catalogue:
        raise EmptyCrawl("TheMealDB returned no meals or no catalogue")
    write_cache(path, raw_meals, catalogue)
    return len(raw_meals), len(catalogue)
