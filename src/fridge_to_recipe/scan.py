"""Photo scan: a fridge photo becomes review-screen items. Owner: chidochasherachael.

Three steps, all from docs/research/fridge-photo-input.md:

    scan = scan_photo(photo_bytes, cache.catalogue, client, settings)   # one Claude vision call
    rows = review_rows(scan)                                            # what the review screen shows
    fridge = confirmed_list(ticked, typed, cache.catalogue)             # fridge-list/1, for agent search

The prompt and schema are prompt v2 (section 3b), the one tested on our own photos
(section 8). scripts/scan_photos.py imports them from here, so there is one copy.
Claude only flags; the user settles everything on the review screen (section 5).
"""
from __future__ import annotations

import base64
import io
import json
import math
from collections.abc import Iterable, Sequence
from typing import Any, Literal

from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field

from fridge_to_recipe.config import Settings
from fridge_to_recipe.contracts import FridgeIngredient, FridgeList
from fridge_to_recipe.search import EmptyFridgeList, Usage, split_typed

# The high-resolution tier's limits (section 1c). Resizing here, once, costs the same
# tokens as letting the server do it, and the upload is several times smaller.
MAX_EDGE = 2576
MAX_VISUAL_TOKENS = 4784
PATCH = 28

SYSTEM = """You read a photo of a fridge, freezer or food cupboard and list the food and drink in it,
for a recipe app. The user will check your list before it is used.

Rules:
- List only items you can actually see. Do not add things that are "usually" in a fridge.
- Do not guess what is inside opaque or closed containers (tubs, foil, takeaway boxes,
  jars with no readable label). Put each such container in "unidentified" instead.
- Use a label only when you can read it. If you cannot read it, describe the item
  ("white carton") and lower your confidence.
- Ignore anything that is not food or drink (medicine, cosmetics, batteries) and ignore people.
- Each thing appears once in your whole answer: in "items" if you can tell what food it is
  (even with low confidence), or in "unidentified" if you cannot. Never in both.
  Several of the same item: list it once.
- confidence: high = clearly visible and unambiguous; medium = probably right;
  low = partly hidden, unreadable or could be something else.
- quantity_guess is rough. Say "unknown" rather than inventing a number.
- visible_evidence: one short phrase about what you can see, not your reasoning.
- catalogue_name: copy the single best-matching name exactly as written in INGREDIENT
  CATALOGUE (for example "Courgettes", "Natural Yoghurt", "Red Pepper"). Pick the most
  specific name that is true of what you see: "Chicken Thighs" rather than "Chicken",
  "Beef Brisket" rather than "Beef". Use a general name such as "Beef", "Chicken", "Pork"
  or "Vegetables" only when no more specific name in the catalogue is true.
  Use null if nothing in the catalogue fits.
  Never write a name that is not in the catalogue."""

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "seen_as": {"type": "string", "description": "Plain grocery name of what you see, e.g. 'red bell pepper', 'Greek yogurt'"},
                "catalogue_name": {"type": ["string", "null"], "description": "Exact name copied from INGREDIENT CATALOGUE that this item is, or null if none fits"},
                "quantity_guess": {"type": "string", "description": "Rough amount, e.g. 'about 6', 'half a bottle', 'unknown'"},
                "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                "visible_evidence": {"type": "string", "description": "Short description of what is visible, e.g. 'white carton, label reads Semi-Skimmed Milk'"},
            },
            "required": ["seen_as", "catalogue_name", "quantity_guess", "confidence", "visible_evidence"],
            "additionalProperties": False,
        }},
        "unidentified": {"type": "array", "items": {
            "type": "object",
            "properties": {"description": {"type": "string", "description": "What it looks like and where, e.g. 'blue plastic tub, lid on, middle shelf'"}},
            "required": ["description"],
            "additionalProperties": False,
        }},
    },
    "required": ["items", "unidentified"],
    "additionalProperties": False,
}

USER_TEXT = "List the food and drink you can see in this photo."


class UnreadablePhoto(ValueError):
    """Raised when the file isn't an image the app can open."""


class ScanFailed(RuntimeError):
    """Raised when Claude's reply isn't a finished scan (a refusal, or cut short)."""


class ScanItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    seen_as: str = Field(description="Claude's own words for it; what the user sees.")
    name: str | None = Field(description="A catalogue name, checked here; None when nothing fits.")
    quantity: str
    confidence: Literal["high", "medium", "low"]
    evidence: str


class ScanResult(BaseModel):
    items: list[ScanItem] = Field(default_factory=list)
    unidentified: list[str] = Field(default_factory=list, description="Containers Claude wouldn't guess at.")
    usage: Usage = Field(default_factory=Usage)


# --- the photo, before it leaves the app (sections 1c and 6b) ---


def catalogue_text(catalogue: Iterable[str]) -> str:
    """The catalogue as the prompt carries it. Byte-identical between calls, so it can be cached."""
    return "INGREDIENT CATALOGUE (one name per line):\n" + "\n".join(catalogue)


def fit_size(width: int, height: int) -> tuple[int, int]:
    """The largest size of the same shape within the model's long-edge and visual-token limits."""
    scale = min(1.0, MAX_EDGE / max(width, height))
    while True:
        w, h = max(1, round(width * scale)), max(1, round(height * scale))
        if math.ceil(w / PATCH) * math.ceil(h / PATCH) <= MAX_VISUAL_TOKENS:
            return w, h
        scale *= 0.995


def prepare_photo(photo: bytes) -> str:
    """Base64 JPEG to send: turned upright, resized once, and with no EXIF or location data.

    The photo stays in memory; nothing is written to disk.
    """
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(photo))).convert("RGB")
    except (UnidentifiedImageError, OSError) as e:
        raise UnreadablePhoto("That file isn't a photo the app can read. Try a JPEG or PNG.") from e
    size = fit_size(*img.size)
    if size != img.size:
        img = img.resize(size, Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)  # no exif= argument, so no metadata is written
    return base64.b64encode(buf.getvalue()).decode()


# --- the scan call (section 3) ---


def _catalogue_name(by_lower: dict[str, str], *candidates: str | None) -> str | None:
    """The first candidate that is a catalogue name, in the catalogue's spelling (section 3c).

    Capitals don't matter, and a singular finds its plural ("carrot" -> "Carrots").
    """
    for candidate in candidates:
        key = " ".join((candidate or "").lower().split())
        for form in (key, key + "s", key + "es"):
            if key and form in by_lower:
                return by_lower[form]
    return None


def scan_photo(photo: bytes, catalogue: Sequence[str], client: Any, settings: Settings) -> ScanResult:
    """One Claude vision call: what's in the photo, with every name checked against the catalogue.

    Raises UnreadablePhoto before any call is made, and ScanFailed when Claude's reply
    isn't a finished scan. Anthropic API errors are not caught here.
    """
    data = prepare_photo(photo)
    response = client.messages.create(
        model=settings.vision_model,
        max_tokens=16000,
        system=[
            {"type": "text", "text": SYSTEM},
            {"type": "text", "text": catalogue_text(catalogue), "cache_control": {"type": "ephemeral"}},
        ],
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}},
            {"type": "text", "text": USER_TEXT},
        ]}],
        output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if response.stop_reason != "end_turn":
        raise ScanFailed(
            f"Claude couldn't read that photo (it stopped with: {response.stop_reason}). "
            "Try another photo, or type what you have."
        )
    raw = json.loads(next(block.text for block in response.content if block.type == "text"))
    by_lower = {name.lower(): name for name in catalogue}
    usage = Usage()
    usage.add(response.usage)
    return ScanResult(
        items=[
            ScanItem(
                seen_as=it["seen_as"],
                name=_catalogue_name(by_lower, it["catalogue_name"], it["seen_as"]),
                quantity=it["quantity_guess"],
                confidence=it["confidence"],
                evidence=it["visible_evidence"],
            )
            for it in raw["items"]
        ],
        unidentified=[u["description"] for u in raw["unidentified"]],
        usage=usage,
    )


# --- the review list (section 5) ---


class ReviewRow(BaseModel):
    """One line of "Here's what I found"."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str | None = Field(description="The catalogue name; None means the user picks the closest one.")
    label: str = Field(description="Claude's own words.")
    ticked: bool = Field(description="Whether it starts ticked: yes unless Claude was unsure.")
    detail: str = Field(description="The rough amount and what Claude saw, for the user to judge by.")


def review_rows(scan: ScanResult) -> list[ReviewRow]:
    """One row per catalogue name (the first label wins), and one per item with no name.

    A row starts ticked when any sighting of it was high or medium confidence.
    """
    rows: dict[str, ReviewRow] = {}
    nameless = 0
    for item in scan.items:
        sure = item.confidence != "low"
        detail = ", ".join(part for part in (item.quantity, item.evidence) if part and part.lower() != "unknown")
        if item.name is None:
            nameless += 1
            rows[f"\0{nameless}"] = ReviewRow(name=None, label=item.seen_as, ticked=sure, detail=detail)
        elif item.name not in rows:
            rows[item.name] = ReviewRow(name=item.name, label=item.seen_as, ticked=sure, detail=detail)
        elif sure and not rows[item.name].ticked:
            rows[item.name] = rows[item.name].model_copy(update={"ticked": True})
    return list(rows.values())


# --- the confirmed list (section 7) ---


def confirmed_list(
    photo: Iterable[tuple[str | None, str]], typed: Iterable[str], catalogue: Iterable[str]
) -> FridgeList:
    """The fridge-list/1 for agent search, from what the user confirmed on the review screen.

    `photo` holds (catalogue name or None, label) for each ticked photo row. `typed` holds
    everything typed: the list, added items and container answers, each split on commas
    and new lines. A name from both is one entry with source "both" (rule 7b.1). Anything
    with no catalogue name goes to `not_in_catalogue`.
    """
    catalogue = list(catalogue)
    found: dict[str, FridgeIngredient] = {}
    unknown: list[str] = []
    for name, label in photo:
        if name is None:
            unknown.append(label)
        else:
            found.setdefault(name, FridgeIngredient(name=name, label=label, source="photo"))
    typed_found, typed_unknown = split_typed("\n".join(typed), catalogue)
    for name, item in typed_found.items():
        found[name] = found[name].model_copy(update={"source": "both"}) if name in found else item
    unknown += typed_unknown
    if not found:
        raise EmptyFridgeList("Nothing on the list is an ingredient TheMealDB knows. Tick or add at least one.")
    return FridgeList(ingredients=list(found.values()), not_in_catalogue=list(dict.fromkeys(unknown)))
