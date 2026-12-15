"""scan.py: a fridge photo becomes review rows, and the reviewed rows become a FridgeList.

Offline: the Claude client is a fake that records the request and replies with fixed JSON.
"""
import base64
import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image

from fridge_to_recipe.config import Settings
from fridge_to_recipe.scan import (
    ScanFailed, ScanItem, ScanResult, UnreadablePhoto,
    confirmed_list, fit_size, prepare_photo, review_rows, scan_photo,
)
from fridge_to_recipe.search import EmptyFridgeList

CATALOGUE = ["Eggs", "Carrots", "Red Pepper", "Milk", "Beef", "Tomatoes"]
SETTINGS = Settings(anthropic_api_key="test", vision_model="claude-test-vision")


def photo_bytes(size=(64, 48), fmt="JPEG", **save):
    buf = io.BytesIO()
    Image.new("RGB", size, "white").save(buf, fmt, **save)
    return buf.getvalue()


def raw_item(seen_as, catalogue_name, confidence="high", quantity="unknown", evidence="on the shelf"):
    return {"seen_as": seen_as, "catalogue_name": catalogue_name, "quantity_guess": quantity,
            "confidence": confidence, "visible_evidence": evidence}


class FakeClient:
    """Stands in for anthropic.Anthropic: `messages.create` records its kwargs and returns `reply`."""

    def __init__(self, items=(), unidentified=(), stop_reason="end_turn"):
        self.calls = []
        text = json.dumps({"items": list(items), "unidentified": [{"description": d} for d in unidentified]})
        self.reply = SimpleNamespace(
            stop_reason=stop_reason,
            content=[SimpleNamespace(type="thinking", thinking="..."), SimpleNamespace(type="text", text=text)],
            usage=SimpleNamespace(input_tokens=800, cache_creation_input_tokens=9000,
                                  cache_read_input_tokens=0, output_tokens=300),
        )
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self.reply


def item(seen_as, name, confidence="high", quantity="unknown", evidence="on the shelf"):
    return ScanItem(seen_as=seen_as, name=name, quantity=quantity, confidence=confidence, evidence=evidence)


# --- the photo, before it leaves the app ---


def test_a_12mp_phone_photo_is_resized_to_the_model_s_limit():
    w, h = fit_size(4032, 3024)
    assert -(-w // 28) * -(-h // 28) <= 4784, "more visual tokens than the high-resolution tier keeps"
    assert 2150 <= w <= 2576, "resized further than the tier needs"
    assert abs(w / h - 4 / 3) < 0.01


def test_a_small_photo_is_not_resized():
    assert fit_size(576, 1024) == (576, 1024)


def test_a_long_thin_photo_is_capped_on_its_long_edge():
    w, h = fit_size(6000, 1000)
    assert w == 2576 and abs(w / h - 6) < 0.05


def test_the_prepared_photo_is_a_jpeg_with_no_metadata():
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"                 # Make
    exif[0x8825] = {1: "N", 2: (51.0, 30.0, 0.0)}  # GPS
    sent = Image.open(io.BytesIO(base64.b64decode(prepare_photo(photo_bytes(exif=exif)))))
    assert sent.format == "JPEG"
    assert len(sent.getexif()) == 0


def test_the_prepared_photo_is_turned_the_way_the_phone_held_it():
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: rotate 90 degrees to view
    sent = Image.open(io.BytesIO(base64.b64decode(prepare_photo(photo_bytes(size=(64, 48), exif=exif)))))
    assert sent.size == (48, 64)


def test_a_png_is_sent_as_a_jpeg():
    sent = Image.open(io.BytesIO(base64.b64decode(prepare_photo(photo_bytes(fmt="PNG")))))
    assert sent.format == "JPEG"


def test_a_file_that_is_not_a_photo_is_a_clear_error():
    with pytest.raises(UnreadablePhoto):
        prepare_photo(b"not an image")


# --- the scan call ---


def test_the_scan_sends_the_photo_the_research_prompt_and_the_catalogue():
    client = FakeClient()
    scan_photo(photo_bytes(), CATALOGUE, client, SETTINGS)
    call = client.calls[0]
    assert call["model"] == "claude-test-vision"
    rules, catalogue = call["system"]
    assert "List only items you can actually see" in rules["text"]
    assert catalogue["text"].endswith("Eggs\nCarrots\nRed Pepper\nMilk\nBeef\nTomatoes")
    assert catalogue["cache_control"] == {"type": "ephemeral"}
    image = call["messages"][0]["content"][0]
    assert image["type"] == "image" and image["source"]["media_type"] == "image/jpeg"
    assert Image.open(io.BytesIO(base64.b64decode(image["source"]["data"]))).size == (64, 48)
    schema = call["output_config"]["format"]["schema"]
    assert set(schema["properties"]) == {"items", "unidentified"}


def test_the_scan_returns_items_containers_and_usage():
    client = FakeClient(
        items=[raw_item("red bell pepper", "Red Pepper", "medium", "about 2", "two red peppers in the drawer")],
        unidentified=["blue tub, lid on, middle shelf"],
    )
    result = scan_photo(photo_bytes(), CATALOGUE, client, SETTINGS)
    assert result.items == [item("red bell pepper", "Red Pepper", "medium", "about 2", "two red peppers in the drawer")]
    assert result.unidentified == ["blue tub, lid on, middle shelf"]
    assert (result.usage.input_tokens, result.usage.cache_creation_input_tokens, result.usage.output_tokens) == (800, 9000, 300)


@pytest.mark.parametrize("claude_said, seen_as, want", [
    ("red pepper ", "pepper", "Red Pepper"),       # wrong capitals: the catalogue's spelling wins
    ("Bell Pepper", "bell pepper", None),          # not in the catalogue: dropped, never passed on
    (None, "ranch dressing", None),
    (None, "milk", "Milk"),                        # Claude gave no name but its own words are one
    ("Carrot", "carrot", "Carrots"),               # the catalogue only has the plural
    (None, "tomato", "Tomatoes"),
])
def test_every_name_is_checked_against_the_catalogue(claude_said, seen_as, want):
    client = FakeClient(items=[raw_item(seen_as, claude_said)])
    assert scan_photo(photo_bytes(), CATALOGUE, client, SETTINGS).items[0].name == want


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_a_scan_claude_did_not_finish_is_a_clear_error(stop_reason):
    with pytest.raises(ScanFailed):
        scan_photo(photo_bytes(), CATALOGUE, FakeClient(stop_reason=stop_reason), SETTINGS)


def test_an_unreadable_photo_never_reaches_claude():
    client = FakeClient()
    with pytest.raises(UnreadablePhoto):
        scan_photo(b"not an image", CATALOGUE, client, SETTINGS)
    assert client.calls == []


# --- the review list ---


def test_sure_items_start_ticked_and_unsure_ones_do_not():
    rows = review_rows(ScanResult(items=[
        item("eggs", "Eggs", "high"), item("milk carton", "Milk", "medium"), item("some leaves", "Carrots", "low"),
    ]))
    assert [(r.name, r.ticked) for r in rows] == [("Eggs", True), ("Milk", True), ("Carrots", False)]


def test_a_row_shows_claude_s_words_the_amount_and_what_it_saw():
    [row] = review_rows(ScanResult(items=[item("red bell pepper", "Red Pepper", quantity="about 2", evidence="two in the drawer")]))
    assert (row.label, row.detail) == ("red bell pepper", "about 2, two in the drawer")


def test_an_unknown_amount_is_left_out_of_the_row():
    [row] = review_rows(ScanResult(items=[item("eggs", "Eggs", quantity="unknown", evidence="a box of eggs")]))
    assert row.detail == "a box of eggs"


def test_two_things_with_the_same_catalogue_name_make_one_row_with_the_first_label():
    rows = review_rows(ScanResult(items=[
        item("cherry tomatoes", "Tomatoes", "low"), item("tomatoes", "Tomatoes", "high"),
    ]))
    assert [(r.name, r.label, r.ticked) for r in rows] == [("Tomatoes", "cherry tomatoes", True)]


def test_items_with_no_catalogue_name_each_keep_their_own_row():
    rows = review_rows(ScanResult(items=[item("ranch dressing", None), item("pesto", None)]))
    assert [(r.name, r.label) for r in rows] == [(None, "ranch dressing"), (None, "pesto")]


# --- the confirmed list (fridge-list/1) ---


def test_the_confirmed_list_joins_photo_and_typed_items():
    fridge = confirmed_list([("Red Pepper", "red bell pepper")], ["eggs", "leftover chilli"], CATALOGUE)
    assert [(i.name, i.label, i.source) for i in fridge.ingredients] == [
        ("Red Pepper", "red bell pepper", "photo"), ("Eggs", "eggs", "typed"),
    ]
    assert fridge.not_in_catalogue == ["leftover chilli"]


def test_an_item_from_both_the_photo_and_the_typed_list_appears_once():
    fridge = confirmed_list([("Eggs", "box of eggs")], ["Eggs"], CATALOGUE)
    assert [(i.name, i.label, i.source) for i in fridge.ingredients] == [("Eggs", "box of eggs", "both")]


def test_a_photo_item_with_no_catalogue_name_is_kept_as_you_also_have():
    fridge = confirmed_list([("Eggs", "eggs"), (None, "ranch dressing")], [], CATALOGUE)
    assert fridge.names() == {"Eggs"}
    assert fridge.not_in_catalogue == ["ranch dressing"]


def test_typed_answers_can_hold_several_items():
    fridge = confirmed_list([], ["milk, carrots"], CATALOGUE)
    assert fridge.names() == {"Milk", "Carrots"}


def test_a_confirmed_list_with_no_ingredient_is_a_clear_error():
    with pytest.raises(EmptyFridgeList):
        confirmed_list([(None, "ranch dressing")], ["  "], CATALOGUE)
