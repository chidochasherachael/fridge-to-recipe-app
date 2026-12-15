# Fridge-to-Recipe

Type or photograph what's in your fridge. A Claude agent searches the free [TheMealDB](https://www.themealdb.com/) recipes, picks the meal that uses the most of what you have, and lists what you're missing as a short shopping list.

## Setup

You need Python 3.12+ and an [Anthropic API key](https://console.anthropic.com/) with credit (a meal costs about 5¢). Tested on macOS.

### With Claude Code

Open Claude Code in the repo folder and say "set up the app". The `fridge-setup` skill installs what's missing, checks your key and its credit, builds the meal cache and starts the app. You put the key in `.env` yourself when it asks; it never needs to see it.

To check your setup at any time: `uv run python -m fridge_to_recipe.setup_check` (one tiny Claude call, under a cent).

### With uv (recommended)

```sh
uv sync                          # creates .venv and installs everything, incl. Python 3.12 if needed
cp .env.example .env             # then put your ANTHROPIC_API_KEY in .env
uv run streamlit run app.py
```

**Using Anaconda?** You can leave a conda env (`base` included) active and use uv as above: uv makes its own project `.venv`, so conda's Python and packages aren't touched or used. If uv came with Anaconda, deactivating takes it off your `PATH`.

### Without uv (pip fallback)

```sh
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env             # then add your key
streamlit run app.py
```

## On a phone

The page is one phone-width column: add a fridge photo, type a list, or both. A photo is read by Claude first, and you fix the list it found (untick, add, say what's in a tub) before any recipe search runs.

- **Upload** opens the phone's own camera or photo library and works everywhere.
- **Use my camera instead** takes the photo in the page. Browsers only allow that over HTTPS or on `localhost`, so it works on a hosted link but not on Streamlit's `http://` Network URL; use Upload there.

## Tests

```sh
uv run pytest            # offline tests: free, no API key needed
uv run pytest -m live    # live tests: call Claude, cost money, stop at $1 a run
```

Or in plain words, with what it cost (this is what the `fridge-test` skill runs; in Claude Code, say "run the tests"):

```sh
uv run python scripts/fridge_test.py                       # offline
uv run python scripts/fridge_test.py --live                # live, stops before $0.25
uv run python scripts/fridge_test.py --live --only scan    # one live part: search or scan
```

When you change dependencies, run `uv export --no-hashes -o requirements.txt` too; a test fails if it is out of date.

## Layout

| Path | What |
| --- | --- |
| `app.py` | Streamlit UI only |
| `.streamlit/config.toml`, `app.css` | the look: the pitch deck's colours and fonts (theme), and the phone layout and recipe card (CSS) |
| `src/fridge_to_recipe/config.py` | settings from `.env` (see `.env.example`) |
| `src/fridge_to_recipe/contracts.py` | `fridge-list/1` and the hand-off, shared by every step |
| `src/fridge_to_recipe/{meals,scan,search,shopping}.py` | one module per step |
| `src/fridge_to_recipe/meal_types.json` | which TheMealDB categories and meals count as breakfast, main meal and dessert |
| `scripts/agent_demo.py` | agent search from the command line: `uv run python scripts/agent_demo.py "Chicken, Eggs, Rice, Onions" --people 2` |
| `tests/` | offline and `live` tests |
| `data/` | git-ignored meal cache, built automatically on first run (~35 s); rebuild with `uv run python scripts/build_meal_cache.py` |
| `docs/research/` | the research behind the design: TheMealDB, reading fridge photos, ingredient matching, the agent loop, meal types |

## Recipe data

Recipes come from [TheMealDB](https://www.themealdb.com/). The app uses its free test key `1`, which TheMealDB allows for development and educational use. If you publish your own copy as an app, become a TheMealDB supporter and put your key in `.env` as `MEALDB_KEY`.

## Hosting your own copy

Set `ACCESS_CODE` in `.env` (or your host's secrets) and the app asks for that code before anyone can run a search on your API key.

## Privacy

Fridge photos are sent to the Claude API under *your* API key and account. The app strips location data, resizes the photo before sending, and never saves it. See `docs/research/fridge-photo-input.md` §6.

## Credits

Built by [@chidochasherachael](https://github.com/chidochasherachael) and [@ruvacynthia](https://github.com/ruvacynthia) as a final project for an agentic coding course, December 2026. Released under the [MIT licence](LICENSE).
