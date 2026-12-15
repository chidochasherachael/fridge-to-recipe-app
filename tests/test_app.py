"""app.py: the one-page Streamlit flow (input, photo review, recipe card), driven headless with Streamlit's AppTest."""
import io
import re

import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

import fridge_to_recipe.config as config
import fridge_to_recipe.meals as meals
import fridge_to_recipe.scan as scan
import fridge_to_recipe.search as search
from fridge_to_recipe.config import REPO_ROOT, Settings
from fridge_to_recipe.matching import make_handoff
from fridge_to_recipe.meals import CacheMissing, Meal, MealCache, MealLine
from fridge_to_recipe.scan import ScanItem, ScanResult
from fridge_to_recipe.search import SearchRequest, SearchResult, SearchRun, Usage

CATALOGUE = ["Eggs", "Onion", "Tomato", "Bread", "Salt"]
MEALS = [
    Meal(id="1", name="Omelette", category="Breakfast", thumbnail="https://example.test/1.jpg",
         instructions="step 1\r\nBeat the eggs.\r\n\r\nstep 2\r\nCook them with the onion.",
         youtube="https://www.youtube.com/watch?v=omelette",
         lines=[MealLine(ingredient="Eggs", measure="3"), MealLine(ingredient="Onion", measure="1"),
                MealLine(ingredient="Salt", measure="pinch")]),
    Meal(id="2", name="Egg Toast", category="Breakfast",
         lines=[MealLine(ingredient="Eggs", measure="1"), MealLine(ingredient="Bread", measure="2 slices"),
                MealLine(ingredient="Tomato", measure="1")]),
]
CACHE = MealCache(catalogue=CATALOGUE, meals={m.id: m for m in MEALS})


def fake_search(pick_id, fallback=False):
    """A run_search that skips Claude: picks `pick_id` and records the request it was given."""
    seen = {}

    def run_search(request: SearchRequest, cache, client, settings) -> SearchResult:
        seen["request"] = request
        run = SearchRun(request, cache)
        shortlist = run.shortlist(5)
        pick = next(c for c in shortlist if c.id == pick_id)
        meal = cache.meals[pick_id]
        handoff = make_handoff(meal, run.matcher.match(meal), request.people, request.fridge.not_in_catalogue)
        return SearchResult(handoff=handoff, pick=pick, why="" if fallback else "It uses your eggs and onion.",
                            fallback=fallback, top3=shortlist[:3] if fallback else [], usage=Usage())

    return run_search, seen


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(config, "load_settings", lambda env=None: Settings(anthropic_api_key="test"))
    monkeypatch.setattr(meals, "load_cache", lambda path=None, **kw: CACHE)
    return AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=30)


def text_of(elements):
    return "\n".join(str(e.value) for e in elements)


def find(at, fridge="eggs, onion, leftover chilli"):
    at.run()
    at.text_area[0].set_value(fridge)
    at.run()
    at.button[0].click()
    return at.run()


def test_the_page_opens_on_the_input_step(app):
    at = app.run()
    assert not at.exception
    assert at.header[0].value == "What's in your fridge tonight?"
    assert at.text_area[0].label == "Or type it"
    assert at.text_area[0].placeholder == "Chicken Breast, Eggs, Rice, Onion"  # plain "Chicken" won't match until #20
    assert [b.label for b in at.button] == ["Find a meal"]


def test_an_empty_list_is_a_clear_error(app):
    at = find(app, fridge="  ")
    assert "empty" in text_of(at.error)


def test_a_list_with_nothing_themealdb_knows_is_a_clear_error(app):
    at = find(app, fridge="mystery jar")
    assert "TheMealDB" in text_of(at.error)


def test_a_missing_api_key_is_a_clear_error(app, monkeypatch):
    monkeypatch.setattr(config, "load_settings", lambda env=None: Settings(anthropic_api_key=None))
    at = find(app)
    assert "ANTHROPIC_API_KEY" in text_of(at.error)


def test_a_missing_cache_is_a_clear_error(app, monkeypatch):
    def missing(path=None, **kw):
        raise CacheMissing("No meal cache at data/meals.json. Build it with: uv run python scripts/build_meal_cache.py")

    monkeypatch.setattr(meals, "load_cache", missing)
    at = app.run()
    assert "build_meal_cache.py" in text_of(at.error)
    assert not at.button


def test_a_first_run_shows_the_build_message_then_clears_it(app, monkeypatch):
    seen = {}

    def first_run(path=None, *, say=None, **kw):
        seen["say"] = say
        say("Building meal cache… (first run only)")  # what load_cache says before its ~35 s crawl
        return CACHE

    monkeypatch.setattr(meals, "load_cache", first_run)
    at = app.run()
    assert callable(seen["say"]), "the app should pass say= so the build message reaches the page"
    assert not at.exception
    assert not at.info, "the message should go once the cache is ready"
    assert [b.label for b in at.button] == ["Find a meal"]


def test_an_api_error_is_a_clear_error(app, monkeypatch):
    import anthropic
    import httpx2 as httpx

    def boom(request, cache, client, settings):
        raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://example.test"))

    monkeypatch.setattr(search, "run_search", boom)
    at = find(app)
    assert "Claude" in text_of(at.error) and not at.exception


def test_a_pick_shows_why_and_the_three_groups(app, monkeypatch):
    run_search, _ = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app)
    assert not at.exception
    page = text_of(at.markdown) + text_of(at.subheader) + text_of(at.caption)
    assert at.header[0].value == "Omelette"
    assert "It uses your eggs and onion." in page
    assert page.index("Have (2)") < page.index("Missing (0)")
    assert pantry_group(at).label.endswith("Assumed in your pantry (1)")
    assert "Eggs: 3" in page
    assert "You also have: leftover chilli" in page
    assert "TheMealDB" in page
    assert not at.warning


def test_the_form_s_choices_reach_the_search(app, monkeypatch):
    run_search, seen = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = app.run()
    at.text_area[0].set_value("eggs, onion")
    at.selectbox[0].set_value("Breakfast")
    at.number_input[0].set_value(3)
    at.text_input[0].set_value("Sunday brunch")
    at.checkbox[0].check()
    at.run()
    at.multiselect[0].set_value(["Onion"])
    at.run()
    at.button[0].click()
    at.run()
    r = seen["request"]
    assert (r.meal_type, r.people, r.occasion, r.lighter, r.use_first) == ("breakfast", 3, "Sunday brunch", True, ["Onion"])
    assert r.fridge.names() == {"Eggs", "Onion"}


def test_any_meal_type_is_sent_as_none(app, monkeypatch):
    run_search, seen = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    find(app)
    assert seen["request"].meal_type is None


def test_a_pick_that_is_not_a_good_match_says_what_to_buy(app, monkeypatch):
    run_search, _ = fake_search("2")
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app, fridge="eggs")
    assert "you'd need to buy 2 things" in text_of(at.warning)


def test_a_fallback_says_claude_did_not_finish_and_lists_the_top_matches(app, monkeypatch):
    run_search, _ = fake_search("1", fallback=True)
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app)
    assert "Claude didn't finish" in text_of(at.warning)
    page = text_of(at.markdown)
    assert "1. **Omelette**" in page and "2. **Egg Toast**" in page


def test_start_again_returns_to_the_input_step(app, monkeypatch):
    run_search, _ = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app)
    assert [b.label for b in at.button] == ["Start again"]
    at.button[0].click()
    at.run()
    assert [b.label for b in at.button] == ["Find a meal"]


# --- the look: header and recipe card ---


def in_order(at):
    """(type, value) of every element on the page, top to bottom."""
    def walk(block):
        for child in block.children.values():
            if hasattr(child, "children"):
                yield from walk(child)
            else:
                yield child.type, getattr(child, "value", None)
    return list(walk(at.main))


def test_the_page_opens_with_the_logo_then_the_headline(app):
    at = app.run()
    page = in_order(at)
    assert page[0] == ("title", "🥕 Fridge-to-Recipe")
    assert page.index(("header", "What's in your fridge tonight?")) > 0


def test_the_landing_strip_shows_real_meal_photos_with_the_themealdb_credit(app):
    at = app.run()
    strip = next(e.proto.body for e in at.get("html") if 'class="plates"' in e.proto.body)
    assert strip.count("<img") == 1  # the only meal in the test cache with a photo
    assert 'alt="Omelette"' in strip and "https://example.test/1.jpg/small" in strip
    assert "TheMealDB" in text_of(at.caption)


def test_the_photo_box_is_the_first_thing_to_tap(app):
    at = app.run()
    assert at.file_uploader[0].label == "📷 Snap or upload your fridge"


def pantry_group(at):
    return next(e for e in at.expander if "Assumed in your pantry" in e.label)


def cook(at):
    return next(e for e in at.expander if e.label == "Let's cook 👩‍🍳")


def test_the_recipe_card_reads_photo_name_why_then_the_three_groups(app, monkeypatch):
    run_search, _ = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app)
    kinds = [kind for kind, _ in in_order(at)]
    page = in_order(at)
    photo, name = kinds.index("image"), page.index(("header", "Omelette"))
    why = page.index(("markdown", "It uses your eggs and onion."))
    groups = [i for i, kind in enumerate(kinds) if kind == "subheader"]
    assert photo < name < why < groups[0]
    assert len(groups) == 2  # Have and Missing; Assumed in your pantry is a collapsed expander


def test_each_group_has_its_own_icon(app, monkeypatch):
    run_search, _ = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app)
    titles = [s.value for s in at.subheader] + [pantry_group(at).label]
    icons = [re.search(r":material/\w+:", t) for t in titles]
    assert all(icons), titles
    assert len({m.group() for m in icons}) == 3


@pytest.mark.parametrize("pick, fridge, says", [("1", "eggs, onion", "You have everything 🎉"), ("2", "eggs", "Buy 2 things")])
def test_the_badge_says_you_have_everything_or_how_much_to_buy(app, monkeypatch, pick, fridge, says):
    run_search, _ = fake_search(pick)
    monkeypatch.setattr(search, "run_search", run_search)
    assert says in text_of(find(app, fridge=fridge).markdown)


def test_ingredients_are_chips_coloured_by_group(app, monkeypatch):
    run_search, _ = fake_search("2")
    monkeypatch.setattr(search, "run_search", run_search)
    page = text_of(find(app, fridge="eggs").markdown)
    assert '<div class="chips chips-have"><span class="chip">Eggs: 1</span></div>' in page
    assert '<span class="chip">Bread: 2 slices</span>' in page and "chips-buy" in page


def test_let_s_cook_shows_the_steps_and_the_video(app, monkeypatch):
    run_search, _ = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app)
    steps = text_of(cook(at).markdown)
    assert '<ol class="steps"><li>Beat the eggs.</li><li>Cook them with the onion.</li></ol>' in steps
    link = at.get("link_button")[0]
    assert link.proto.url == "https://www.youtube.com/watch?v=omelette"


def test_a_meal_with_no_method_or_video_says_so(app, monkeypatch):
    run_search, _ = fake_search("2")
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app, fridge="eggs")
    assert "no method written down" in text_of(cook(at).markdown)
    assert not at.get("link_button")


def test_the_loading_state_is_gone_once_the_pick_is_shown(app, monkeypatch):
    run_search, _ = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app)
    assert not any('class="cooking"' in e.proto.body for e in at.get("html"))


def test_an_empty_group_says_so_in_plain_words(app, monkeypatch):
    run_search, _ = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app)
    assert "Nothing to buy" in text_of(at.markdown)


# --- photo input and the review list ---

def _jpeg():
    buf = io.BytesIO()
    Image.new("RGB", (32, 24), "white").save(buf, "JPEG")
    return buf.getvalue()


JPEG = _jpeg()
SCAN = ScanResult(
    items=[
        ScanItem(seen_as="box of eggs", name="Eggs", quantity="about 6", confidence="high", evidence="egg box on the door"),
        ScanItem(seen_as="something red", name="Tomato", quantity="unknown", confidence="low", evidence="half hidden at the back"),
        ScanItem(seen_as="pesto", name=None, quantity="one jar", confidence="high", evidence="jar, label reads Pesto"),
    ],
    unidentified=["blue tub, lid on, middle shelf"],
)


def fake_scan(result=SCAN):
    """A scan_photo that skips Claude: returns `result` (or raises it) and records what it was given."""
    seen = {}

    def scan_photo(photo, catalogue, client, settings):
        seen.update(photo=photo, catalogue=list(catalogue))
        if isinstance(result, Exception):
            raise result
        return result

    return scan_photo, seen


@pytest.fixture
def photo_app(app, monkeypatch):
    """The app with a fake scan and a fake search; `.seen_scan` and `.seen_search` record their inputs."""
    scan_photo, app.seen_scan = fake_scan()
    run_search, app.seen_search = fake_search("1")
    monkeypatch.setattr(scan, "scan_photo", scan_photo)
    monkeypatch.setattr(search, "run_search", run_search)
    return app


def read_photo(at, typed=""):
    """Upload a photo (and maybe type a list), then press the button: lands on the review list."""
    at.run()
    at.file_uploader[0].set_value(("fridge.jpg", JPEG, "image/jpeg"))
    at.text_area[0].set_value(typed)
    at.run()
    at.button[0].click()
    return at.run()


def labelled(widgets, text):
    return next(w for w in widgets if text in w.label)


def press(at, label):
    labelled(at.button, label).click()
    return at.run()


def fridge_sent(at):
    return at.seen_search["request"].fridge


def test_with_a_photo_the_one_button_reads_it(photo_app):
    at = photo_app.run()
    at.file_uploader[0].set_value(("fridge.jpg", JPEG, "image/jpeg"))
    at.run()
    assert [b.label for b in at.button] == ["Read my photo"]


def test_reading_a_photo_opens_the_review_list(photo_app):
    at = read_photo(photo_app)
    assert not at.exception
    assert at.seen_scan == {"photo": JPEG, "catalogue": CATALOGUE}
    assert labelled(at.checkbox, "Eggs").value is True
    assert [b.label for b in at.button] == ["Find a meal", "Back"]


def test_an_item_claude_was_unsure_of_starts_unticked(photo_app):
    at = read_photo(photo_app)
    assert labelled(at.checkbox, "Tomato").value is False


def test_a_review_row_shows_claude_s_own_words(photo_app):
    at = read_photo(photo_app)
    assert "box of eggs" in labelled(at.checkbox, "Eggs").label


def test_a_photo_from_the_camera_is_read_too(photo_app):
    at = photo_app.run()
    assert not at.camera_input, "the camera should stay off until asked for"
    at.toggle[0].set_value(True)
    at.run()
    at.camera_input[0].set_value(("shot.jpg", JPEG, "image/jpeg"))
    at.run()
    press(at, "Read my photo")
    assert at.seen_scan["photo"] == JPEG


def test_only_ticked_items_reach_the_search(photo_app):
    at = read_photo(photo_app)
    press(at, "Find a meal")
    fridge = fridge_sent(at)
    assert [(i.name, i.label, i.source) for i in fridge.ingredients] == [("Eggs", "box of eggs", "photo")]
    assert at.header[0].value == "Omelette"


def test_ticking_and_unticking_changes_what_is_searched(photo_app):
    at = read_photo(photo_app)
    labelled(at.checkbox, "Eggs").uncheck()
    labelled(at.checkbox, "Tomato").check()
    press(at, "Find a meal")
    assert fridge_sent(at).names() == {"Tomato"}


def test_something_with_no_recipe_name_is_kept_as_you_also_have(photo_app):
    at = read_photo(photo_app)
    press(at, "Find a meal")
    assert fridge_sent(at).not_in_catalogue == ["pesto"]


def test_picking_the_closest_name_makes_it_an_ingredient(photo_app):
    at = read_photo(photo_app)
    labelled(at.selectbox, "pesto").set_value("Onion")
    press(at, "Find a meal")
    fridge = fridge_sent(at)
    assert fridge.names() == {"Eggs", "Onion"} and fridge.not_in_catalogue == []


def test_saying_what_is_in_a_container_adds_it(photo_app):
    at = read_photo(photo_app)
    labelled(at.text_input, "Blue tub").set_value("onion")
    press(at, "Find a meal")
    assert fridge_sent(at).names() == {"Eggs", "Onion"}


def test_anything_missed_can_be_added(photo_app):
    at = read_photo(photo_app)
    labelled(at.multiselect, "missed").set_value(["Bread"])
    press(at, "Find a meal")
    assert fridge_sent(at).names() == {"Eggs", "Bread"}


def test_a_typed_list_joins_the_photo_s_items(photo_app):
    at = read_photo(photo_app, typed="eggs, onion, leftover chilli")
    assert labelled(at.multiselect, "missed").value == ["Eggs", "Onion"]
    press(at, "Find a meal")
    fridge = fridge_sent(at)
    assert {i.name: i.source for i in fridge.ingredients} == {"Eggs": "both", "Onion": "typed"}
    assert fridge.not_in_catalogue == ["pesto", "leftover chilli"]


def test_choices_made_before_the_photo_reach_the_search(photo_app):
    at = photo_app.run()
    at.file_uploader[0].set_value(("fridge.jpg", JPEG, "image/jpeg"))
    at.selectbox[0].set_value("Breakfast")
    at.number_input[0].set_value(3)
    at.text_input[0].set_value("Sunday brunch")
    at.checkbox[0].check()
    at.run()
    press(at, "Read my photo")
    press(at, "Find a meal")
    r = at.seen_search["request"]
    assert (r.meal_type, r.people, r.occasion, r.lighter) == ("breakfast", 3, "Sunday brunch", True)


def test_use_these_first_offers_the_confirmed_items(photo_app):
    at = read_photo(photo_app)
    labelled(at.checkbox, "Tomato").check()
    at.run()
    use_first = labelled(at.multiselect, "Use these first")
    assert list(use_first.options) == ["Eggs", "Tomato"]
    use_first.set_value(["Tomato"])
    press(at, "Find a meal")
    assert at.seen_search["request"].use_first == ["Tomato"]


def test_a_review_list_with_nothing_ticked_is_a_clear_error(photo_app):
    at = read_photo(photo_app)
    labelled(at.checkbox, "Eggs").uncheck()
    press(at, "Find a meal")
    assert "Tick or add at least one" in text_of(at.error)
    assert "request" not in at.seen_search


@pytest.mark.parametrize("failure, says", [
    (scan.UnreadablePhoto("That file isn't a photo the app can read. Try a JPEG or PNG."), "isn't a photo"),
    (scan.ScanFailed("Claude couldn't read that photo."), "couldn't read that photo"),
    (ScanResult(), "didn't spot any food"),
])
def test_a_photo_that_cannot_be_read_is_a_clear_error_on_the_first_step(photo_app, monkeypatch, failure, says):
    scan_photo, _ = fake_scan(failure)
    monkeypatch.setattr(scan, "scan_photo", scan_photo)
    at = read_photo(photo_app)
    assert says in text_of(at.error) and not at.exception
    assert [b.label for b in at.button] == ["Read my photo"]


def test_an_api_error_while_reading_the_photo_is_a_clear_error(photo_app, monkeypatch):
    import anthropic
    import httpx2 as httpx

    scan_photo, _ = fake_scan(anthropic.APIConnectionError(request=httpx.Request("POST", "https://example.test")))
    monkeypatch.setattr(scan, "scan_photo", scan_photo)
    at = read_photo(photo_app)
    assert "Claude" in text_of(at.error) and not at.exception


def test_reading_a_photo_without_an_api_key_is_a_clear_error(photo_app, monkeypatch):
    monkeypatch.setattr(config, "load_settings", lambda env=None: Settings(anthropic_api_key=None))
    at = read_photo(photo_app)
    assert "ANTHROPIC_API_KEY" in text_of(at.error)
    assert photo_app.seen_scan == {}


def test_back_returns_to_the_first_step_with_the_typed_list_kept(photo_app):
    at = read_photo(photo_app, typed="eggs, onion")
    press(at, "Back")
    assert at.text_area[0].value == "eggs, onion"
    assert [b.label for b in at.button] == ["Find a meal"]


def test_start_again_after_a_photo_returns_to_an_empty_first_step(photo_app):
    at = read_photo(photo_app, typed="onion")
    press(at, "Find a meal")
    press(at, "Start again")
    assert [b.label for b in at.button] == ["Find a meal"]
    assert at.text_area[0].value == ""


def test_the_stylesheet_has_no_angle_brackets():
    """st.html sanitises app.css as HTML: one "<" (even in a comment) and the browser gets no styles at all."""
    assert not set("<>") & set((REPO_ROOT / "app.css").read_text(encoding="utf-8"))


# --- My pantry (#15) and the shopping list on the card (#14) ---

PANTRY_LABEL = "My pantry: what you always have"


def pantry_boxes(at):
    box = next(e for e in at.expander if e.label == PANTRY_LABEL)
    return {c.label: c for c in box.checkbox}


def test_my_pantry_lists_every_staple_with_the_10_defaults_ticked(app):
    boxes = pantry_boxes(app.run())
    assert len(boxes) == 16
    assert sorted(label for label, c in boxes.items() if c.value) == sorted(
        ["Salt", "Pepper", "Oil", "Sugar", "Flour", "Butter", "Garlic", "Canned tomatoes", "Rice", "Pasta"]
    )
    assert boxes["Soy sauce"].value is False


def test_the_pantry_ticks_reach_the_search(app, monkeypatch):
    run_search, seen = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = app.run()
    pantry_boxes(at)["Garlic"].uncheck()
    pantry_boxes(at)["Soy sauce"].check()
    at.run()
    at.text_area[0].set_value("eggs, onion")
    at.run()
    at.button[0].click()
    at.run()
    staples = seen["request"].staples
    assert "garlic" not in staples and "soy sauce" in staples and "salt" in staples


def test_unticking_salt_puts_it_on_the_list_to_buy(app, monkeypatch):
    run_search, _ = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = app.run()
    pantry_boxes(at)["Salt"].uncheck()
    at.run()
    at.text_area[0].set_value("eggs, onion")
    at.run()
    at.button[0].click()
    at.run()
    assert '<span class="chip">Salt: pinch</span>' in text_of(at.markdown)
    assert "Buy 1 thing" in text_of(at.markdown)


def test_the_pantry_ticks_survive_start_again(app, monkeypatch):
    run_search, _ = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = app.run()
    pantry_boxes(at)["Garlic"].uncheck()
    at.run()
    at.text_area[0].set_value("eggs, onion")
    at.run()
    at.button[0].click()
    at.run()
    next(b for b in at.button if b.label == "Start again").click()
    at.run()
    assert pantry_boxes(at)["Garlic"].value is False
    assert pantry_boxes(at)["Salt"].value is True


def test_assumed_in_your_pantry_is_collapsed_with_its_count(app, monkeypatch):
    run_search, _ = fake_search("1")
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app)
    box = pantry_group(at)
    assert box.label.endswith("Assumed in your pantry (1)")
    assert not box.proto.expanded
    assert "Salt: pinch" in text_of(box.markdown)


def test_one_ingredient_written_two_ways_is_one_thing_to_buy(app, monkeypatch):
    stew = Meal(id="3", name="Onion Stew", category="Breakfast",
                lines=[MealLine(ingredient="Eggs", measure="2"), MealLine(ingredient="Onion", measure="1"),
                       MealLine(ingredient="Onions", measure="2 sliced")])
    cache = MealCache(catalogue=CATALOGUE + ["Onions"], meals={**CACHE.meals, "3": stew})
    monkeypatch.setattr(meals, "load_cache", lambda path=None, **kw: cache)
    run_search, _ = fake_search("3")
    monkeypatch.setattr(search, "run_search", run_search)
    at = find(app, fridge="eggs")
    page = text_of(at.markdown) + text_of(at.subheader)
    assert '<span class="chip">Onion: 1 + 2 sliced</span>' in page
    assert "Missing (1)" in page and "Buy 1 thing" in page


@pytest.fixture
def locked(app, monkeypatch):
    monkeypatch.setattr(
        config, "load_settings", lambda env=None: Settings(anthropic_api_key="test", access_code="fridge42")
    )
    return app


def test_with_an_access_code_the_page_asks_for_it_first(locked):
    at = locked.run()
    assert not at.exception
    assert [t.label for t in at.text_input] == ["Access code"]
    assert not at.text_area  # the fridge input stays hidden


def test_the_right_code_opens_the_app_and_stays_in_the_link(locked):
    at = locked.run()
    at.text_input[0].set_value("Fridge42 ")
    at.button[0].click()
    at = at.run()
    assert at.text_area[0].label == "Or type it"
    assert at.query_params["code"] == "Fridge42"  # a home-screen link made now opens straight in


def test_a_wrong_code_is_a_clear_error(locked):
    at = locked.run()
    at.text_input[0].set_value("nope")
    at.button[0].click()
    at = at.run()
    assert "code" in text_of(at.error).lower()
    assert not at.text_area


def test_a_link_with_the_code_opens_straight_in(locked):
    locked.query_params["code"] = "fridge42"
    at = locked.run()
    assert at.text_area[0].label == "Or type it"


def test_the_page_offers_a_home_screen_icon_and_name(app):
    at = app.run()
    head = "\n".join(str(h.proto.body) for h in at.get("html"))
    assert 'rel: "apple-touch-icon", href: url("app/static/icon-180.png")' in head
    assert 'name: "apple-mobile-web-app-title", content: "Fridge-to-Recipe"' in head


def test_the_home_screen_tags_also_replace_streamlit_clouds_outer_page(app):
    """Streamlit Cloud shows the app in a frame; phones read the outer page, whose manifest says "Streamlit",
    uses its logo and starts at "/" (dropping ?code=). The script swaps those for ours, same origin."""
    at = app.run()
    script = "\n".join(str(h.proto.body) for h in at.get("html") if "apple-touch-icon" in str(h.proto.body))
    assert "window.parent" in script
    assert 'link[rel="manifest"]' in script  # removed, so the phone keeps the link it's on, code and all
    assert 'name: "apple-mobile-web-app-capable", content: "yes"' in script


def page_scripts(at):
    return "\n".join(str(h.proto.body) for h in at.get("html") if "<script" in str(h.proto.body))


def test_a_saved_code_is_put_back_in_the_link(locked):
    """A home-screen app can start without ?code=: the page puts back the one this phone saved."""
    at = locked.run()
    assert [t.label for t in at.text_input] == ["Access code"]
    script = page_scripts(at)
    assert 'localStorage.getItem("fridge-to-recipe-code")' in script
    # Streamlit Cloud's sandboxed frame may not reload the outer page: it rewrites that link in place
    # (same site) and reloads only itself, with the code.
    assert "top.history.replaceState" in script
    assert "window.location.replace" in script


def test_a_code_that_works_is_saved_on_the_phone(locked):
    at = locked.run()
    at.text_input[0].set_value("fridge42")
    at.button[0].click()
    at = at.run()
    assert 'localStorage.setItem("fridge-to-recipe-code", "fridge42")' in page_scripts(at)


def test_no_code_is_saved_when_the_app_has_no_gate(app):
    assert "localStorage" not in page_scripts(app.run())
