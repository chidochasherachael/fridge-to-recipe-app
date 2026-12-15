"""Photo-scan test: run the scan prompt (prompt v2, docs/research/fridge-photo-input.md
section 3b) on every JPEG in a folder, and save one JSON result per photo.

Setup:   uv sync
         put ANTHROPIC_API_KEY=... in .env at the repo root (.env is git-ignored)
Usage:   uv run python scripts/scan_photos.py <photo_dir> <out_dir>

Photos are read from <photo_dir>, re-encoded in memory (EXIF rotation applied, metadata
stripped) and never written anywhere. Keep photos and results out of the repo.
Results record the file name, token usage, cost and the scan output for each photo.
Cost: about $0.03 for the first photo (catalogue cache write), then $0.004-0.011 each
on claude-sonnet-5-5 at 576x1024 (section 8e).
"""
import base64
import io
import json
import pathlib
import sys
import time
import urllib.request

import anthropic
from PIL import Image, ImageOps

from fridge_to_recipe.config import load_settings

# prompt v2: the app's scan uses the same copy
from fridge_to_recipe.scan import SCHEMA, SYSTEM

MODEL = "claude-sonnet-5-5"
photo_dir, out_dir = pathlib.Path(sys.argv[1]).expanduser(), pathlib.Path(sys.argv[2])
out_dir.mkdir(exist_ok=True)

client = anthropic.Anthropic(api_key=load_settings().require_api_key())

meals = json.load(urllib.request.urlopen("https://www.themealdb.com/api/json/v1/1/list.php?i=list"))["meals"]
names = [m["strIngredient"] for m in meals]
by_lower = {n.strip().lower(): n for n in names}
catalogue = "INGREDIENT CATALOGUE (one name per line):\n" + "\n".join(names)

def jpeg_b64(path):
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)  # no exif= argument, so no metadata is written
    return base64.b64encode(buf.getvalue()).decode(), img.size

PRICE_IN, PRICE_OUT, PRICE_CW, PRICE_CR = 2.0, 10.0, 2.5, 0.10  # $/MTok, Sonnet 5.5

total = 0.0
for i, path in enumerate(sorted(photo_dir.glob("*.[jJ][pP]*[gG]")), 1):
    data, size = jpeg_b64(path)
    t0 = time.time()
    try:
        resp = client.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=[{"type": "text", "text": SYSTEM},
                    {"type": "text", "text": catalogue, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}},
                {"type": "text", "text": "List the food and drink you can see in this photo."}]}],
            output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
        )
    except anthropic.APIStatusError as e:
        print(f"photo {i} ({path.name}): API error {e.status_code}: {e.message}")
        continue
    secs = time.time() - t0
    u = resp.usage
    cw = getattr(u, "cache_creation_input_tokens", 0) or 0
    cr = getattr(u, "cache_read_input_tokens", 0) or 0
    cost = (u.input_tokens * PRICE_IN + cw * PRICE_CW + cr * PRICE_CR + u.output_tokens * PRICE_OUT) / 1e6
    total += cost
    record = {"photo": i, "file": path.name, "size": size, "stop_reason": resp.stop_reason,
              "seconds": round(secs, 1), "usage": {"input": u.input_tokens, "cache_write": cw,
              "cache_read": cr, "output": u.output_tokens}, "cost_usd": round(cost, 4)}
    if resp.stop_reason == "end_turn":
        result = json.loads(next(b.text for b in resp.content if b.type == "text"))
        for it in result["items"]:
            cn = it["catalogue_name"]
            it["catalogue_check"] = "ok" if cn and cn == by_lower.get(cn.strip().lower()) else (
                "case" if cn and cn.strip().lower() in by_lower else ("null" if cn is None else "NOT IN CATALOGUE"))
        record["result"] = result
    (out_dir / f"photo-{i:02d}.json").write_text(json.dumps(record, indent=2))
    n = len(record.get("result", {}).get("items", []))
    print(f"photo {i:2d} {path.name}: {resp.stop_reason}, {n} items, {secs:.0f}s, ${cost:.4f}")
print(f"total ${total:.3f}")
