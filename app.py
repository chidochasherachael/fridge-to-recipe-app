"""Streamlit entry point: UI only. All logic lives in src/fridge_to_recipe.

Run with: uv run streamlit run app.py

One phone-sized page that moves through the steps; st.session_state["step"] remembers
where the user is (issue #2, point 8):

    input    a fridge photo (upload or camera), a typed list, or both
    review   only after a photo: the list Claude read, for the user to fix
    results  the pick, as a recipe card

Colours and fonts are in .streamlit/config.toml; layout, the plates and the card are in app.css.
"""
import html
import json
import random
from contextlib import contextmanager

import anthropic
import streamlit as st

from fridge_to_recipe import config, meals, scan, search
from fridge_to_recipe.display import (
    FALLBACK_NOTE,
    buy_note,
    grouped,
    recipe_steps,
    summary_badge,
)
from fridge_to_recipe.matching import pantry_staples
from fridge_to_recipe.shopping import shopping_list

STEPS = ("input", "review", "results")
MEAL_TYPES = {"Any": None, "Breakfast": "breakfast", "Main meal": "main meal", "Dessert": "dessert"}
PHOTO_TYPES = ["jpg", "jpeg", "png", "webp"]
# The input step's widgets, by key: carried through the review step and back.
CHOICES = ("fridge_text", "meal_type", "people", "occasion", "lighter", "use_first")
# Each group's icon, its chip colour (basil, saffron, paprika in app.css), and what to say when it is empty.
GROUP_LOOK = {
    "Have": (":green[:material/check_circle:]", "have", "Nothing from your fridge"),
    "Assumed in your pantry": (":yellow[:material/shelves:]", "pantry", "No pantry basics needed"),
    "Missing": (":red[:material/shopping_basket:]", "buy", "Nothing to buy"),
}
PLATES = 7  # meal photos in the landing strip
# What the loading state says while Claude works, in turn.
READING_WORDS = ("Peeking in your fridge…", "Spotting the eggs and the odd jar…", "Writing it all down…")
SEARCH_WORDS = ("Finding something tasty…", "Flicking through {n} recipes…", "Checking what you'd need…")

st.set_page_config(
    page_title="Fridge-to-Recipe", page_icon=str(config.REPO_ROOT / "static" / "icon-512.png"), layout="centered"
)
st.html(config.REPO_ROOT / "app.css")

with st.container(key="app-header"):
    st.title("🥕 Fridge-to-Recipe", anchor=False)
    # What a phone uses when the link is added to its home screen: the icon, the name under it, and the bar colour.
    # Streamlit has no setting for these, so a small script adds them to the page's <head>. On Streamlit Cloud
    # the app runs in a frame, and phones read the outer page instead, whose manifest says "Streamlit", shows its
    # logo and starts at "/" (dropping ?code=). Same site, so the script fixes that page too: it removes the
    # manifest, and the phone then keeps the link it is on. app.css hides the script's empty box.
    st.html(
        """<script>
        (() => {
          const url = (path) => new URL(path, document.baseURI).href;
          const tags = [
            ["link", {rel: "apple-touch-icon", href: url("app/static/icon-180.png")}],
            ["link", {rel: "icon", type: "image/png", sizes: "512x512", href: url("app/static/icon-512.png")}],
            ["meta", {name: "apple-mobile-web-app-title", content: "Fridge-to-Recipe"}],
            ["meta", {name: "application-name", content: "Fridge-to-Recipe"}],
            ["meta", {name: "apple-mobile-web-app-capable", content: "yes"}],
            ["meta", {name: "mobile-web-app-capable", content: "yes"}],
            ["meta", {name: "theme-color", content: "#FFF3DC"}],
          ];
          const apply = (doc) => {
            doc.querySelectorAll(
              'link[rel="manifest"], link[rel="apple-touch-icon"], link[rel="mask-icon"], link[rel="icon"][sizes="512x512"]'
            ).forEach((e) => e.remove());
            for (const [tag, attrs] of tags) {
              if (tag === "meta") doc.head.querySelector(`meta[name="${attrs.name}"]`)?.remove();
              doc.head.append(Object.assign(doc.createElement(tag), attrs));
            }
          };
          apply(document);
          try {
            if (window.parent !== window) apply(window.parent.document);
          } catch (e) {
            // the app is framed by another site: leave that page alone
          }
        })();
        </script>""",
        unsafe_allow_javascript=True,
    )

settings = config.load_settings()

# A hosted app spends its owner's key, so it can ask for an access code first. The code then stays in the
# link (?code=…), so a link saved to a phone's home screen opens straight in. A home-screen app can still
# start without it, so a code that works is also saved on the phone, and put back in the link when missing.
# No code set: no gate.
CODE_KEY = "fridge-to-recipe-code"  # the browser's localStorage key

# The page that owns the link: Streamlit Cloud's outer page when the app is framed there (same site).
TOP_WINDOW_JS = """let top = window;
          try { if (window.parent !== window) { void window.parent.location.href; top = window.parent; } } catch (e) {}"""


def page_script(js: str) -> None:
    """Run a little JavaScript on the page (app.css hides its empty box)."""
    st.html(f"<script>(() => {{\n          {TOP_WINDOW_JS}\n          {js}\n        }})();</script>",
            unsafe_allow_javascript=True)


if settings.access_code and not st.session_state.get("unlocked"):
    if config.access_ok(st.query_params.get("code"), settings.access_code):
        st.session_state["unlocked"] = True
        st.session_state["save_code"] = st.query_params["code"].strip()
    else:
        page_script(
            f"""const saved = top.localStorage.getItem({json.dumps(CODE_KEY)});
          const withCode = (href) => {{ const u = new URL(href); u.searchParams.set("code", saved); return u.href; }};
          const hasCode = (href) => new URL(href).searchParams.get("code") === saved;
          if (saved && !hasCode(top.location.href) && !hasCode(window.location.href)) {{
            if (top === window) {{
              window.location.replace(withCode(window.location.href));
            }} else {{
              // Streamlit Cloud's sandboxed frame may not reload the outer page, but it may rewrite that
              // page's link (same site), so a home-screen link saved now keeps the code. Then it reloads
              // only itself, with the code.
              try {{ top.history.replaceState(top.history.state, "", withCode(top.location.href)); }} catch (e) {{}}
              window.location.replace(withCode(window.location.href));
            }}
          }}"""
        )
        st.subheader("Enter the access code", anchor=False)
        entered = st.text_input("Access code", type="password")
        if st.button("Open", type="primary", use_container_width=True):
            if config.access_ok(entered, settings.access_code):
                st.session_state["unlocked"] = True
                st.session_state["save_code"] = entered.strip()
                st.query_params["code"] = entered.strip()
                st.rerun()
            st.error("That code didn't work. Check the code with whoever gave you the link.")
        st.stop()
if code := st.session_state.pop("save_code", None):
    page_script(f"top.localStorage.setItem({json.dumps(CODE_KEY)}, {json.dumps(code)});")

if not settings.anthropic_api_key:
    st.warning("No ANTHROPIC_API_KEY found. Copy .env.example to .env and add your key.")

# On a fresh host the first load builds the cache (~35 s): say so on the page, then clear it.
building = st.empty()
try:
    cache = meals.load_cache(say=building.info)
except meals.CacheMissing as e:
    building.empty()
    st.error(str(e))
    st.stop()
building.empty()

st.session_state.setdefault("step", STEPS[0])


def typed_names(text: str) -> list[str]:
    """The catalogue names in the typed list so far, for "Use these first"."""
    return list(search.split_typed(text, cache.catalogue)[0])


def still_offered(key: str, options: list[str], default: list[str] = ()) -> None:
    """Keep a multiselect's picks to what it still offers: an item taken off the list can't stay selected."""
    st.session_state[key] = [n for n in st.session_state.get(key, default) if n in options]


@contextmanager
def cooking(words: tuple[str, ...]):
    """The loading state while Claude works: bouncing food and friendly lines that take turns."""
    spot = st.empty()
    lines = "".join(f'<span style="--n:{n}">{html.escape(w)}</span>' for n, w in enumerate(words))
    spot.html(
        '<div class="cooking" role="status" aria-live="polite">'
        '<div class="cooking-food" aria-hidden="true"><i>🥕</i><i>🥚</i><i>🧅</i></div>'
        f'<p class="cooking-words">{lines}</p></div>'
    )
    try:
        yield
    finally:
        spot.empty()


def plates_html(picks: list[meals.Meal]) -> str:
    """The landing strip: real meal photos as round plates, each named for screen readers."""
    plates = "".join(
        f'<img src="{html.escape(m.thumbnail)}/small" alt="{html.escape(m.name)}">' for m in picks
    )
    return f'<div class="plates" role="group" aria-label="Meals from the recipe collection">{plates}</div>'


def hero_meals() -> list[meals.Meal]:
    """A fresh handful of meals for each visit, remembered so the strip doesn't change on every click."""
    if "hero_ids" not in st.session_state:
        pool = sorted(m.id for m in cache.meals.values() if m.thumbnail)
        st.session_state["hero_ids"] = random.sample(pool, min(PLATES, len(pool)))
    return [cache.meals[i] for i in st.session_state["hero_ids"] if i in cache.meals]


def find_meal(build_fridge, choices: dict, empty_hint: str = "") -> None:
    """Run agent search; on success move to the results step, otherwise show a clear error."""
    try:
        request = search.SearchRequest(
            fridge=build_fridge(),
            meal_type=MEAL_TYPES[choices["meal_type"]],
            people=int(choices["people"]) if choices["people"] else None,
            occasion=choices["occasion"],
            lighter=choices["lighter"],
            use_first=choices["use_first"],
            staples=sorted(st.session_state["pantry"]),
        )
        client = anthropic.Anthropic(api_key=settings.require_api_key())
        with cooking(tuple(w.format(n=len(cache.meals)) for w in SEARCH_WORDS)):
            result = search.run_search(request, cache, client, settings)
    except search.EmptyFridgeList as e:
        st.error(f"{e} {empty_hint}".strip())
    except (config.MissingApiKey, search.NoMealFound) as e:
        st.error(str(e))
    except anthropic.APIError as e:
        st.error(f"The call to Claude failed, so there is no pick yet. Try again in a moment. ({e})")
    else:
        st.session_state["result"] = result
        st.session_state["step"] = "results"
        st.rerun()


def read_photo(photo, choices: dict) -> None:
    """Scan the photo; on success move to the review step, otherwise show a clear error."""
    try:
        client = anthropic.Anthropic(api_key=settings.require_api_key())
        with cooking(READING_WORDS):
            result = scan.scan_photo(photo.getvalue(), cache.catalogue, client, settings)
    except (config.MissingApiKey, scan.UnreadablePhoto, scan.ScanFailed) as e:
        st.error(str(e))
    except anthropic.APIError as e:
        st.error(f"The call to Claude failed, so the photo wasn't read. Try again in a moment, or type what you have. ({e})")
    else:
        if not result.items and not result.unidentified:
            st.error("Claude didn't spot any food in that photo. Try a closer, brighter one, or type what you have.")
            return
        st.session_state.update(scan=result, choices=choices, step="review")
        st.rerun()


def my_pantry() -> None:
    """My pantry (#15): the staples counted as in your pantry. Kept for this visit only.

    st.session_state["pantry"] holds the ticks; the checkboxes are rebuilt from it, because Streamlit
    forgets a widget's state while the results step is showing.
    """
    staples = pantry_staples()
    if "pantry" not in st.session_state:
        st.session_state["pantry"] = {s.name for s in staples if s.default}
    with st.expander("My pantry: what you always have"):
        st.caption("Ticked items count as in your pantry, so they won't be on the shopping list.")
        for n, staple in enumerate(sorted(staples, key=lambda s: not s.default)):
            if n == sum(s.default for s in staples):
                st.markdown("**Also in your pantry?**")
            key = f"pantry_{staple.name}"
            if key not in st.session_state:
                st.session_state[key] = staple.name in st.session_state["pantry"]
            st.checkbox(staple.name.capitalize(), key=key)
        st.session_state["pantry"] = {s.name for s in staples if st.session_state[f"pantry_{s.name}"]}


def show_input() -> None:
    # Coming back from the review step: put the typed list and the choices back.
    for key, value in st.session_state.pop("restore", {}).items():
        st.session_state[key] = value

    picks = hero_meals()
    if picks:
        with st.container(key="hero-plates"):
            st.html(plates_html(picks))
            st.caption("Photos: [TheMealDB](https://www.themealdb.com/)")
    with st.container(key="hero-head"):
        st.header("What's in your fridge tonight?", anchor=False)
        st.markdown("Show us, and we'll find a meal you can cook with it.")

    with st.container(key="photo-box"):
        upload = st.file_uploader(
            "📷 Snap or upload your fridge", type=PHOTO_TYPES, key="photo_upload", max_upload_size=25,
            label_visibility="collapsed",
        )
    photo = upload
    if st.toggle("Use my camera instead", key="use_camera"):
        photo = st.camera_input("Take a photo of your fridge", key="photo_camera") or upload
    st.caption(
        "Tip: open the fridge wide, step back and point at the food. "
        "Your photo goes to Anthropic's Claude API to be read; the app doesn't keep it."
    )

    text = st.text_area(
        "Or type it", key="fridge_text", placeholder="Chicken Breast, Eggs, Rice, Onion",
        help="Separate items with commas or new lines. Pantry basics like salt, oil and garlic are assumed.",
    )

    with st.expander("Meal type, people and more"):
        meal_type = st.selectbox("Meal type (optional)", list(MEAL_TYPES), key="meal_type")
        people = st.number_input("Number of people (optional)", min_value=1, step=1, value=None, key="people")
        occasion = st.text_input("Occasion (optional)", key="occasion", placeholder="A quick weeknight dinner")
        lighter = st.checkbox("Something lighter", key="lighter")
        options = typed_names(text)
        still_offered("use_first", options)
        use_first = st.multiselect("Use these first", options, key="use_first", help="Items that need using up.")
    my_pantry()

    choices = dict(zip(CHOICES, (text, meal_type, people, occasion, lighter, use_first)))
    if photo:
        if st.button("Read my photo", type="primary", width="stretch"):
            read_photo(photo, choices)
    elif st.button("Find a meal", type="primary", width="stretch"):
        find_meal(
            lambda: search.typed_fridge_list(text, cache.catalogue), choices,
            empty_hint="Add a photo, or type what you have, separated by commas, for example: Chicken, Eggs, Rice.",
        )


def show_review() -> None:
    """The list Claude read from the photo. Nothing is searched until the user has had their say."""
    result, choices = st.session_state["scan"], st.session_state["choices"]
    rows = list(enumerate(scan.review_rows(result)))
    confirmed: list[tuple[str | None, str]] = []  # (catalogue name or None, label) for confirmed_list

    st.header("Here's what Claude spotted", anchor=False)
    st.caption("Untick anything that's wrong and add what's missing. Only this list is used to find your meal.")

    def tick_rows(group, key: str) -> None:
        with st.container(key=key):
            for n, row in group:
                words = "" if row.label.lower() == row.name.lower() else f" ({row.label})"
                if st.checkbox(f"**{row.name}**{words}", value=row.ticked, key=f"keep_{n}", help=row.detail or None):
                    confirmed.append((row.name, row.label))

    tick_rows([(n, row) for n, row in rows if row.name and row.ticked], "review-sure")
    unsure = [(n, row) for n, row in rows if row.name and not row.ticked]
    if unsure:
        st.subheader("Not sure about these", anchor=False)
        tick_rows(unsure, "review-unsure")

    nameless = [(n, row) for n, row in rows if row.name is None]
    if nameless:
        st.subheader("No recipe uses these names", anchor=False)
        for n, row in nameless:
            closest = st.selectbox(
                f"Closest ingredient to “{row.label}”", cache.catalogue, index=None, key=f"closest_{n}",
                placeholder="Leave it out of the search", help=row.detail or None,
            )
            if closest:
                confirmed.append((closest, row.label))
            elif row.ticked:
                confirmed.append((None, row.label))  # still shown later, as "You also have"

    answers = []
    if result.unidentified:
        st.subheader("What's in these?", anchor=False)
        for n, container in enumerate(result.unidentified):
            answers.append(st.text_input(
                container[:1].upper() + container[1:], key=f"container_{n}", placeholder="Leave blank to skip",
            ))

    typed_found, typed_unknown = search.split_typed(choices["fridge_text"], cache.catalogue)
    added = st.multiselect(
        "Anything Claude missed?", cache.catalogue, default=list(typed_found), key="added",
        accept_new_options=True, placeholder="Search ingredients",
    )

    def build_fridge():
        return scan.confirmed_list(confirmed, [*added, *answers, *typed_unknown], cache.catalogue)

    try:
        options = [item.name for item in build_fridge().ingredients]
    except search.EmptyFridgeList:
        options = []
    still_offered("use_first_review", options, default=choices["use_first"])
    use_first = st.multiselect("Use these first", options, key="use_first_review", help="Items that need using up.")

    if st.button("Find a meal", type="primary", width="stretch"):
        find_meal(build_fridge, {**choices, "use_first": use_first})
    if st.button("Back", width="stretch"):
        st.session_state["restore"] = choices
        del st.session_state["scan"], st.session_state["choices"]
        st.session_state["step"] = STEPS[0]
        st.rerun()


def chips(rows: list[str], look: str) -> str:
    return f'<div class="chips chips-{look}">' + "".join(
        f'<span class="chip">{html.escape(row)}</span>' for row in rows
    ) + "</div>"


def group_chips(rows: list[str], look: str, nothing: str) -> None:
    if rows:
        st.markdown(chips(rows, look), unsafe_allow_html=True)
    else:
        st.markdown(f"*{nothing}*")


def show_steps(meal: meals.Meal | None) -> None:
    """Let's cook: TheMealDB's method as numbered steps, and its video when it has one."""
    with st.expander("Let's cook 👩‍🍳"):
        steps = recipe_steps(meal.instructions if meal else None)
        if steps:
            st.markdown(
                '<ol class="steps">' + "".join(f"<li>{html.escape(step)}</li>" for step in steps) + "</ol>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown("*TheMealDB has no method written down for this one.*")
        if meal and meal.youtube:
            st.link_button("▶ Watch it on YouTube", meal.youtube, width="stretch")


def show_results() -> None:
    result = st.session_state["result"]
    handoff = result.handoff
    missing = result.pick.missing  # distinct, the same count the buy note uses

    with st.container(key="recipe-card"):
        with st.container(key="recipe-hero"):
            if handoff.meal.thumbnail:
                st.image(handoff.meal.thumbnail, width="stretch", alt=handoff.meal.name)
            st.header(handoff.meal.name, anchor=False)
            with st.container(key="badge-everything" if missing == 0 else "badge-buy"):
                st.markdown(summary_badge(missing))
        with st.container(key="recipe-body"):
            if handoff.people:
                st.caption(f"For {handoff.people} people (measures as the recipe wrote them)")
            if result.fallback:
                st.warning(FALLBACK_NOTE)
                st.markdown("\n".join(
                    f"{n}. **{c.name}**: {c.label.replace(chr(10), '; ')}" for n, c in enumerate(result.top3, 1)
                ))
            else:
                with st.container(key="recipe-why"):
                    st.caption("Why Claude picked it")
                    st.markdown(result.why)
            if not result.pick.good_match:
                st.warning(buy_note(result.pick.missing))

            for title, rows in grouped(handoff):
                if title == "Missing":
                    rows = shopping_list(handoff)  # one row per thing to buy (#14), so it matches the badge
                icon, look, nothing = GROUP_LOOK[title]
                if title == "Assumed in your pantry":
                    # Collapsed, with the count in its title so it still gets noticed (#14).
                    with st.expander(f"{icon} {title} ({len(rows)})"), st.container(key=f"group-{look}"):
                        group_chips(rows, look, nothing)
                    continue
                with st.container(key=f"group-{look}"):
                    st.subheader(f"{icon} {title} ({len(rows)})", anchor=False)
                    group_chips(rows, look, nothing)
            if handoff.not_in_catalogue:
                st.markdown("You also have: " + ", ".join(handoff.not_in_catalogue))
            show_steps(cache.meals.get(handoff.meal.id))
    st.caption(handoff.attribution)

    if st.button("Start again", width="stretch"):
        for key in ("result", "scan", "choices"):
            st.session_state.pop(key, None)
        st.session_state["step"] = STEPS[0]
        st.rerun()


step = st.session_state["step"]
if step == "results" and "result" in st.session_state:
    show_results()
elif step == "review" and "scan" in st.session_state:
    show_review()
else:
    show_input()
