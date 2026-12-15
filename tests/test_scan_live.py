"""The photo scan against the real Claude API and the real catalogue.

    uv run pytest -m live

One scan, about 3 cents (the catalogue is written to the prompt cache). The photo is drawn
here, a carton labelled MILK and a box labelled EGGS, because real fridge photos stay out
of the repo. It checks the request is one the API accepts and the reply fits ScanResult;
how well real photos read is in docs/research/fridge-photo-input.md section 8.
"""
import io

import anthropic
import pytest
from PIL import Image, ImageDraw

from fridge_to_recipe.config import load_settings
from fridge_to_recipe.meals import CacheMissing, load_cache
from fridge_to_recipe.pricing import cost_usd
from fridge_to_recipe.scan import review_rows, scan_photo

pytestmark = pytest.mark.live

MAX_COST_USD = 0.10


def drawn_photo() -> bytes:
    img = Image.new("RGB", (900, 1200), "#e9eef0")
    draw = ImageDraw.Draw(img)
    draw.rectangle((90, 250, 400, 850), fill="white", outline="#1F2A24", width=6)
    draw.text((130, 480), "MILK", fill="#1F2A24", font_size=100)
    draw.rectangle((480, 600, 830, 850), fill="#c9b79c", outline="#1F2A24", width=6)
    draw.text((530, 680), "EGGS", fill="#1F2A24", font_size=90)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def test_claude_reads_a_photo_into_review_rows(live_budget):
    try:
        cache = load_cache()
    except CacheMissing as e:
        pytest.skip(str(e))
    settings = load_settings()
    client = anthropic.Anthropic(api_key=settings.require_api_key())

    result = scan_photo(drawn_photo(), cache.catalogue, client, settings)
    cost = live_budget.record(settings.vision_model, result.usage)
    rows = review_rows(result)
    print(f"\n{[(r.name, r.label, r.ticked) for r in rows]}; unidentified {result.unidentified} [${cost:.4f}]")

    assert result.items or result.unidentified, "Claude saw nothing at all in the drawn photo"
    assert all(item.name is None or item.name in cache.catalogue for item in result.items)
    assert {"Milk", "Eggs"} & {row.name for row in rows}, "neither readable label was matched to its catalogue name"
    assert cost_usd(settings.vision_model, result.usage) < MAX_COST_USD
