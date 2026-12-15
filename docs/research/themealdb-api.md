# TheMealDB API: research for Fridge-to-Recipe

- **Fetched / tested:** 2026-12-01. Every page and endpoint below was fetched with `curl` on that date.
- **Sources:** primary only. These are the official TheMealDB pages and files, plus live calls to the free V1 API with test key `1`. No blogs or wrappers were used.
- **Legend:**
  - **[Docs]** = stated on an official TheMealDB page (URL given).
  - **[Observed]** = seen in a live API response on 2026-12-01. It may change, and it is not a documented guarantee.
  - **[Design]** = our own decision for this app. It is not an API fact.

Official sources used:

| Short name | URL |
| --- | --- |
| API page | https://www.themealdb.com/api.php |
| API guide | https://www.themealdb.com/documentation |
| Agent guide | https://www.themealdb.com/AGENTS.md |
| OpenAPI V1 spec | https://www.themealdb.com/api/spec/openapi-v1.yaml |
| FAQ | https://www.themealdb.com/faq.php |
| Terms of use (last updated 01/07/2025) | https://www.themealdb.com/terms_of_use.php |

Base URL (free): `https://www.themealdb.com/api/json/v1/1/`. The key goes in the URL path. [Docs: API guide, "Authentication"]

---

## 1. Endpoints we need

| Purpose | Exact URL (test key `1`) | Tier | Source |
| --- | --- | --- | --- |
| Find meals that use **one** ingredient | `https://www.themealdb.com/api/json/v1/1/filter.php?i=chicken_breast` | Free | [Docs: API page, API guide] |
| Full recipe (ingredients, measures, instructions) | `https://www.themealdb.com/api/json/v1/1/lookup.php?i=52772` | Free | [Docs: API page, API guide] |
| All known ingredient names | `https://www.themealdb.com/api/json/v1/1/list.php?i=list` | Free | [Docs: API page, API guide] |
| **Multi-ingredient** filter | `https://www.themealdb.com/api/json/v2/{PREMIUM_KEY}/filter.php?i=chicken_breast,garlic,salt` | **Premium only** | [Docs: API page and API guide both say "Premium API Only" / "Premium only ... £10 lifetime upgrade"] |
| Search by meal name (optional) | `https://www.themealdb.com/api/json/v1/1/search.php?s=Arrabiata` | Free | [Docs: API page] |
| Meals by first letter (optional, for a full crawl) | `https://www.themealdb.com/api/json/v1/1/search.php?f=a` | Free | [Docs: API page] |
| Category / area lists (optional filters) | `.../list.php?c=list`, `.../list.php?a=list`, `.../filter.php?c=Seafood`, `.../filter.php?a=Canadian` | Free | [Docs: API page] |
| Ingredient image | `https://www.themealdb.com/images/ingredients/olive_oil.png` (add `/small`, `/medium` or `/large`) | Free | [Docs: API guide, "Images"] |
| Meal image sizes | `{strMealThumb}/small` (200x200), `/medium` (350x350), `/large` (500x500) | Free | [Docs: Agent guide, "Images"] |

**The intended workflow is filter, then lookup.** The official agent guide says: "Use each candidate's `idMeal` with the lookup endpoint before presenting a recipe. Filter responses contain summaries; lookup responses contain the full ingredients, measures, and instructions." It also says: "Never imply that an ingredient-filter response proves a user has everything needed; perform a full meal lookup first." [Docs: Agent guide]

**Multi-ingredient filtering on the free tier:**
- [Observed] Sending `v1/1/filter.php?i=chicken_breast,garlic` (comma, both raw and `%2C`) returned `{"meals":null}`. The free V1 API does not accept multiple ingredients.
- [Observed] With test key `1`, the V2 URL `v2/1/filter.php?i=chicken_breast,garlic,salt` returned HTTP 200 with exactly **one** meal (`53466`, Belgian Waterzooi Chicken). `v2/1/filter.php?i=garlic`, `v2/1/randomselection.php` and `v2/1/latest.php` also each returned exactly 1 item. V2 with the test key looks like a one-item preview, so we cannot build on it.
- **[Design]** Free-tier approach, first idea: call `filter.php?i=` once for each user ingredient (in parallel), merge the results by `idMeal`, and rank meals by how many of the user's ingredients matched. Then call `lookup.php` on the top N meals to compute what is missing.
  - **Superseded (2026-12-01):** download every meal once and match locally instead. See section 5 for the comparison and the reasons.

---

## 2. Response shapes

All responses were `HTTP 200`, `content-type: application/json`, served through Cloudflare, with `access-control-allow-origin: *`. That last header means a browser front end can call the API directly. [Observed: response headers]

Every endpoint wraps its results in a top-level `"meals"` key. [Docs: OpenAPI V1 spec; Observed]

### 2a. `filter.php?i=<ingredient>`: meal summaries

[Observed] `filter.php?i=chicken_breast` returned 17 meals. Trimmed:

```json
{"meals":[
  {"strMeal":"Belgian Waterzooi Chicken",
   "strMealThumb":"https://www.themealdb.com/images/media/meals/nmxec11782498644.jpg",
   "idMeal":"53466","strArea":null,"strCountry":"Belgium"},
  {"strMeal":"Bengali Chicken Curry with Potatoes",
   "strMealThumb":"https://www.themealdb.com/images/media/meals/9ya6o71780262651.jpg",
   "idMeal":"53453","strArea":null,"strCountry":"Bangladesh"}
]}
```

| Field | Type observed | Notes |
| --- | --- | --- |
| `idMeal` | string of digits (e.g. `"53466"`) | The spec allows integer **or** string [Docs: OpenAPI `MealSummary`]. Every response we saw used a string, so parse it defensively. |
| `strMeal` | string | [Observed] Some names have stray whitespace, e.g. `" Bubble & Squeak"` with a leading space. Trim before display. |
| `strMealThumb` | string (URL) | |
| `strArea` | string **or null** | [Observed] Newer meals have `strArea: null` but do have `strCountry`. |
| `strCountry` | string or null | Listed in the OpenAPI spec. It is not mentioned on the API page. |

The summary has **no ingredient data**. You must call `lookup.php` to get it. [Docs: Agent guide]

### 2b. `lookup.php?i=<idMeal>`: full meal

[Observed] `lookup.php?i=52772`, trimmed:

```json
{"meals":[{
  "idMeal":"52772",
  "strMeal":"Teriyaki Chicken Casserole",
  "strMealAlternate":null,
  "strCategory":"Chicken",
  "strArea":"Japanese",
  "strCountry":"Japan",
  "strInstructions":"Preheat oven to 350° F. ...\r\n...",
  "strMealThumb":"https://www.themealdb.com/images/media/meals/wvpsxx1468256321.jpg",
  "strTags":"Meat,Casserole",
  "strYoutube":"https://www.youtube.com/watch?v=4aZr5hZXP_s",
  "strIngredient1":"soy sauce",        "strMeasure1":"3/4 cup",
  "strIngredient7":"chicken breasts",  "strMeasure7":"2",
  "strIngredient9":"brown rice",       "strMeasure9":"3 cups",
  "strIngredient10":"",                "strMeasure10":"",
  "strIngredient16":null,              "strMeasure16":null,
  "strSource":null,
  "strImageSource":null,
  "strCreativeCommonsConfirmed":null,
  "dateModified":null
}]}
```

Fields [Docs: OpenAPI `Meal` schema; Agent guide "Understanding meal records"]:
- `idMeal`, `strMeal`, `strMealAlternate`, `strCategory`, `strArea`, `strCountry`, `strInstructions`, `strMealThumb`, `strTags`, `strYoutube`, `strSource`, `strImageSource`, `strCreativeCommonsConfirmed`, `dateModified`.
- Apart from the id and name, all of these are `string | null` in the spec.
- `strTags` is comma-separated with no spaces (`"Meat,Casserole"`). [Observed]
- `dateModified` uses the format `YYYY-MM-DD HH:MM:SS` [Docs: OpenAPI]. It was `null` on many older meals. [Observed]
- `strInstructions` uses `\r\n` line breaks. [Observed]

**The `strIngredient1..20` / `strMeasure1..20` layout:**
- There are always 20 numbered ingredient slots and 20 numbered measure slots. `strIngredientN` pairs with `strMeasureN`. [Docs: Agent guide, OpenAPI `patternProperties`]
- The official guidance is to "pair `strIngredientN` with `strMeasureN` for the same value of `N`, keep the original order, trim whitespace, and ignore null or empty ingredient slots. A measure can be blank even when its ingredient exists." [Docs: Agent guide]
- **Empty-string vs null:** both mean "unused slot". In meal 52772, slots 10 to 15 are `""` and slots 16 to 20 are `null`. [Observed] We crawled all 790 meals with `search.php?f=a..z` [Observed]. Across those meals, the unused slots were:
  - 7,498 slots holding `""`
  - only 150 slots holding `null`

  Treat `null`, `""` and whitespace-only values all as empty.
- **Blank measures:** 30 ingredient slots in the crawl had a blank or null measure. [Observed] On the shopping list, show the ingredient without a quantity.
- **Slot count:** at least one meal uses all 20 slots. [Observed] Do not assume fewer.

### 2c. `list.php?i=list`: ingredient catalogue

[Observed] This returned **992** records, about 598 KB. One record:

```json
{"idIngredient":"1","strIngredient":"Chicken",
 "strDescription":"The chicken is a type of domesticated fowl, ...",
 "strThumb":"https://www.themealdb.com/images/ingredients/chicken.png",
 "strType":null}
```

Fields: `idIngredient` (a string in practice; the spec allows int or string), `strIngredient`, `strDescription`, `strThumb`, `strType`. Each is `string | null`. [Docs: OpenAPI `Ingredient`; Observed]
- `strDescription` was `null` for 453 records and `""` for 5. [Observed]
- `strType` was `null` for 485 of the 992 records. See section 4. [Observed]

The other lists [Observed]:
- `list.php?c=list` returns 14 records like `{"strCategory":"Beef"}`.
- `list.php?a=list` returns 195 records like `{"strArea":"Afghan","strCountry":"Afghanistan"}`.

### 2d. When nothing matches

| Request | Response [Observed] |
| --- | --- |
| `filter.php?i=xyzzy` | `{"meals":null}` |
| `filter.php?i=chick` (partial name) | `{"meals":null}` |
| `filter.php?i=garlic%20` (trailing space) | `{"meals":null}` |
| `search.php?s=xyzzy` | `{"meals":null}` |
| `lookup.php?i=1` (id that does not exist) | `{"meals":null}` |
| `lookup.php?i=abc` (not a number) | `{"meals":"Invalid ID"}` ← **a string, not an array** |
| `filter.php?i=` (empty) | 250 arbitrary meals (it does not error) |

The spec confirms that `meals` can be an array, `null`, a string ("Legacy no-data or access-level message") or an object. [Docs: OpenAPI `MealsResponse`] **[Design]** Our client should treat anything that is not an array as "no results". It should also never send an empty or whitespace-only ingredient.

### 2e. Ingredient naming quirks in `filter.php?i=`

| Behaviour | Evidence |
| --- | --- |
| **Not case-sensitive** | `chicken_breast`, `CHICKEN_BREAST` and `Chicken%20Breast` all returned the same 17 meals. [Observed] |
| **Underscore and space are interchangeable** | `chicken_breast` and `chicken%20breast` gave the same result. [Observed] The docs say: "Spaces may also be represented by underscores in documented filter values." [Docs: Agent guide] |
| **Exact whole-name match only, with no partial or stem matching** | `chick` returned null [Observed]. `chicken` (20 meals) and `chicken_breast` (17 meals) are separate sets. [Observed] |
| **Plurals are separate ingredients** | `chicken_breast` = 17 meals and `chicken_breasts` = 11. `egg` = 111 and `eggs` = 101. `tomato` = 43 and `tomatoes` = 18. [Observed] The catalogue lists both forms, e.g. `Chicken Breast` / `Chicken Breasts` and `Egg` / `Eggs`. [Observed: list.php] |
| **Forms are separate ingredients** | Meal 52772 uses `"chicken breasts"` and `"minced garlic"`. It appears under `filter.php?i=chicken_breasts` and `filter.php?i=minced_garlic`. It does **not** appear under `chicken_breast` or `garlic`. [Observed] |
| **Inconsistent casing inside recipes** | Recipe slots mix cases for the same ingredient, e.g. `Olive Oil` / `Olive oil` / `olive oil`, and `Bay Leaf` / `Bay leaf` / `bay leaf`. [Observed: crawl] The catalogue is mostly Title Case, but it has some lowercase entries such as `barramundi` and `vanilla sugar`. [Observed] |
| **Recipe strings outside the catalogue** | A case-insensitive comparison found 5 recipe ingredient strings missing from `list.php?i=list`: `Gruyere`, `Tomato Purée`, `clove`, `carrot`, `Gruyere cheese`. [Observed] |
| **Results capped at 250** | `filter.php?i=salt` returned exactly 250 meals, but the crawl found 302 meals with an ingredient exactly equal to "salt". The empty filter also returned exactly 250. [Observed] No cap is documented. The API page mentions only that premium can "list the full database rather than limited to 100 items." [Docs: API page] |
| **The filter index looks incomplete** | 237 crawled meals have an ingredient exactly equal to `Garlic`, but `filter.php?i=garlic` returned 223. Meal 52947 (Ma Po Tofu) has a clean `"Garlic"` in slot 14 and is still missing from the filter results. [Observed] We do not know why. |
| **Results are sorted** | Results come back alphabetically by `strMeal`. [Observed] |

**Takeaway:** `filter.php` is a **candidate generator, not a complete or fuzzy index.** **[Design]** For a user's "chicken breast", we should query both the singular and plural forms (`chicken_breast`, `chicken_breasts`), then do the final have/missing comparison ourselves on the normalized `lookup.php` ingredient strings.

---

## 3. Rate limits and terms

- **Test key `1`.** The API page says: "You can use the test API key "1" during development of your app or for educational use ... However you must become a supporter if releasing publicly on an appstore." [Docs: API page] The API guide repeats this: the free tier is "ideal for development and educational use". [Docs: API guide]
- **Production use.** The API guide says: "If you are shipping an app publicly, you should become a supporter to get a production API key and access the unlimited V2 endpoints." [Docs: API guide] The terms say: "Free API Usage: You may use our API to lookup data and artwork for your development projects. You cannot publish apps to an appstore unless you are a paid subscriber." [Docs: Terms] The agent guide says: "Publicly released applications and production services should obtain the appropriate production or Premium access." [Docs: Agent guide]
  - Our class project is educational use, so the test key covers it.
  - The **public GitHub repo** (requirement 13) is a grey area. It is not an app-store release, but the agent guide's "publicly released applications" wording could include it. **[Design]** Make the API key a config value that defaults to `1`, so anyone who deploys the app can supply their own supporter key.
- **Premium key.**
  - What it unlocks: the beta V2 API, multi-ingredient filters, larger limits, adding meals and images, and listing the full database rather than 100 items. [Docs: API page, API guide]
  - Price: shown as a "£10 lifetime upgrade" [Docs: API guide]. The terms also describe it as a "single lifetime subscription", "one off payment", refundable within 14 days. [Docs: Terms]
  - **How to sign up is inconsistent across official pages.** The API page says "sign up on Paypal and we will email you the upgraded API key". The FAQ says to "sign up on Patreon and you will be sent a private key via email". [Docs: API page vs FAQ]
- **Rate limits.** **No numeric rate limit is documented** on any official page we read.
  - The FAQ says: "Are there any limits on the API? No limits, the API has unlimited usage." [Docs: FAQ]
  - The terms contradict this: "Paid API Usage: You may use our API to develop apps and services as long as you stay within the rate limit." That rate limit is never given a number. [Docs: Terms]
  - Live responses had no `X-RateLimit-*` or `Retry-After` headers. [Observed]
  - In our tests (about 60 requests in a few minutes, including a 26-request crawl) we were never throttled. [Observed] This does **not** prove there is no limit.
- **Other terms that affect us:**
  - Use the official endpoints only. Do not scrape the website. [Docs: Terms, Agent guide]
  - Do not remove copyright notices, and credit TheMealDB as the source. Suggested attribution: `Recipe data and imagery: TheMealDB (https://www.themealdb.com/)`. [Docs: Terms, Agent guide]
  - Do not resell the API. [Docs: Terms]
  - The agent guide asks apps to "Preserve the recipe's stated measures ... Do not invent missing quantities or silently substitute ingredients". It also says not to claim a recipe meets allergy or dietary needs. [Docs: Agent guide] This matters for our Claude agent's prompt.

---

## 4. Pantry staples

### What the API gives us (facts)

- **There is no staple flag, field or category.** The ingredient record has only `idIngredient`, `strIngredient`, `strDescription`, `strThumb` and `strType`. [Docs: OpenAPI `Ingredient`; Observed]
- **`strType` cannot be used to detect staples.** [Observed, `list.php?i=list`]
  - It is `null` for 485 of 992 ingredients, including every obvious staple: `Salt`, `Sea Salt`, `Pepper`, `Olive Oil`, `Vegetable Oil`, `Oil`, `Sugar`, `Flour`, `Plain Flour`, `Canned Tomatoes`, `Water`, `Butter`, `Garlic`, `Eggs`.
  - Where it is filled in, the labelling is inconsistent. `Seasoning` (74 items) includes `Coarse Salt`, `Ground Black Pepper`, `Clear Honey`, `Rice Flour` and `Chinese Leaf`, while plain `Salt` is null. `vanilla sugar` is typed `Fat`. `Warm Water` and `Boiling Water` are typed `Liquid`.
  - The 39 distinct values are: Seasoning, Root Vegetable, Meat, Fruit, Grain, Sauce, Dairy, Fish, Legume, Dressing, Bread, Vegetable, Drink, Nut, Confectionery, Cheese, Spice, Pasta, Pastry, Rice, Curd, Seafood, Bean, Wine, Spirit, Cereal, Preserve, Side, Stock, Fat, Liquid, Vinegar, Sedge, Liqueur, Juice, Sugar, Mushroom, Seed.
- `strDescription` is free text and is empty or null for 458 items. It is not usable either. [Observed]
- `categories.php` / `list.php?c=list` categorize **meals** (Beef, Dessert, Vegan, ...), not ingredients. [Observed]

### Proposed approach [Design: all of this subsection is our decision]

1. **Curated staples list.** Keep the list in the repo, e.g. `staples.json`. Each staple has a canonical name, its variant spellings, and a `default` flag (ticked or not).

   **Ticked by default: the 10 basics.** These were agreed by the team on 2026-12-01 as things most home kitchens have:
   - `salt`: salt, sea salt, kosher salt, coarse salt, table salt
   - `pepper`: pepper, black pepper, ground black pepper, peppercorns, whole black peppercorns
     - Do **not** include `red pepper`, `green pepper`, `yellow pepper` or `cayenne pepper`. The first three are vegetables and cayenne is a spice the user may not have.
   - `oil`: oil, olive oil, extra virgin olive oil, vegetable oil, sunflower oil, rapeseed oil, canola oil
   - `sugar`: sugar, granulated sugar, caster sugar, brown sugar
   - `flour`: flour, plain flour, all purpose flour, white flour
   - `butter`: butter, unsalted butter, salted butter
   - `garlic`: garlic, garlic clove, minced garlic, garlic bulb
     - Do **not** include `garlic powder`, `garlic granules`, `garlic sauce`, `ginger garlic paste`, `wild garlic leaves` or `pickled garlics`. They are separate products.
   - `canned tomatoes`: canned tomatoes, chopped tomatoes, diced tomatoes, tinned tomatos *(that misspelling is in the catalogue)*
   - `rice`: rice, basmati rice, jasmine rice, long grain rice
     - Do **not** include specialty rices (`paella rice`, `sushi rice`, `glutinous rice`, `arabic rice`, `dessert rice`), rice noodles, rice flour, rice vinegar or rice wine.
   - `pasta`: spaghetti, macaroni, penne pasta, penne rigate, bowtie pasta, linguine pasta
     - The catalogue has no plain "Pasta", only named shapes. We leave out shapes students rarely keep (`pappardelle pasta`, `paccheri pasta`, `vermicelli pasta`).
     - **Any shape counts (team decision, 2026-12-01).** If a recipe names a pasta shape and the user has any pasta (ticked as a staple or entered as fridge/cupboard contents), the recipe's pasta line counts as "have". It is not added to the shopping list.
     - **Keep the original shape visible.** The recipe view still shows the shape the recipe asked for, with a note, e.g. "Spaghetti (recipe's choice; any pasta you have works)". The agent must not rewrite the ingredient itself. This follows the agent guide's rule against silently substituting ingredients (section 3).
     - This rule applies to pasta shapes only. Rice types and other near-matches are still matched exactly.

   **Always on and never shown:** `water` (water, cold water, warm water, boiling water). Nobody needs to buy it.

   **Suggested extras, unticked by default:** `chickpeas` (chickpeas, can of chickpeas; not `chickpea flour`), `onion`, `stock cube` (stock cube, chicken stock cube, vegetable stock cube, beef stock cubes; the catalogue has no plain "stock cube", added 2026-12-07), `vinegar`, `soy sauce`, `eggs`. The chickpeas idea came from a team discussion.

   **What makes something a default** [Design]: it keeps for weeks or months and is bought rarely, so "you probably have it" is usually true. Fresh items that run out between shops are extras, even if they are common.
   - **Onion stays an unticked extra (decided 2026-12-01).** It is common but perishable, and people often run out of it. It is also a main ingredient in many recipes, not a seasoning. Assuming it wrongly would leave the user mid-recipe without the base of the dish. Wrongly listing it costs one extra line on the shopping list. Users who always keep onions can tick it once.
   - Eggs are an extra for the same reason.

   Every variant spelling above was taken from the live `list.php?i=list` output. Rice, pasta, garlic and chickpeas were re-checked on 2026-12-01. [Observed]

   **Recommendation: yes, users should be able to tick and untick staples.** [Design]
   - **Why:** kitchens differ. A student who cooks a lot of curry keeps chickpeas, while someone else has no flour. A fixed list would either pad the shopping list with things they own or hide things they need. A wrong guess here is the main way the shopping list goes wrong.
   - **How it looks:** a "My pantry" checklist. It shows the 10 defaults ticked and the suggested extras unticked, plus a box to add a custom staple (e.g. "coconut milk"). Show it once on first use with the defaults pre-ticked, so most users just tap "Looks right". After that it lives in settings.
   - **Where it is stored:** with the user's settings (browser `localStorage` for a web prototype, the user's profile if there are accounts). `staples.json` holds the defaults and the variant spellings. The user's settings hold only the canonical names they ticked or unticked, plus any custom ones.
   - **Custom staples** use the same normalizer and are matched exactly. They have no variant list, so the UI should suggest close catalogue names as the user types, from `list.php?i=list`.
   - **On the shopping list:** an item matched to a ticked staple goes under a collapsed "Assumed in your pantry" group, not deleted (see rule 3). Each row has a one-tap "I'm out of this" that adds it back to the list for this recipe only. A second tap ("Don't assume this") unticks it in the pantry for good.
   - **Keep it small:** a list that grows to 40 items hides real gaps. The checklist should show only the defaults and extras above plus the user's custom items, not the whole catalogue.
2. **Normalize every ingredient string the same way**, whether it comes from user input, the staples list or a recipe slot:
   1. Unicode NFKD, then strip accents (`Purée` → `puree`).
   2. Lowercase.
   3. Trim, and collapse repeated whitespace.
   4. Replace `_` and `-` with a space.
   5. Drop text after a comma, e.g. `Free-range Eggs, Beaten` → `free range eggs`.
   6. Simple singularization: strip a trailing `es` or `s` when the result is in the catalogue (`eggs` → `egg`, `tomatoes` → `tomato`). Otherwise keep the word as written.
3. **Matching rules:**
   - First try an exact match on the normalized string against staple variants, which are normalized the same way.
   - Do **not** use substring matching. Substrings would wrongly mark `Salted Butter` as salt, `Sugar Snap Peas` as sugar, `Peanut Butter` as butter and `Water Chestnut` as water. All of these are in the catalogue. [Observed]
   - Mark staple matches on the shopping list as "assumed in pantry". Do not delete them, so the user can still see them and override.
4. **"Have" matching for the user's fridge** uses the same normalizer and the same exact-match rule. Optionally add a small alias map (e.g. `chicken breast` ↔ `chicken breasts`, `minced garlic` → `garlic`), because the API treats these as different ingredients (section 2e).

---

## 5. Download once and match locally, vs one filter call per ingredient

Measured on 2026-12-01 from one home connection with test key `1`. Timings are single runs, so treat them as rough. [Observed unless marked]

### How to download everything on the free key

- `search.php?f=<letter>` returns **full** meal records, with ingredients, measures and instructions. It is a documented free endpoint. [Docs: API page; Agent guide, "List meals by first letter"]
- Crawling `a`–`z` returned 790 meals. Adding `0`–`9` found 1 more: `53085` "15-minute chicken & halloumi burgers". [Observed]
- **The letter crawl still misses meals whose name starts with something else.** We compared it with the union of the 14 category filters (`list.php?c=list`, then `filter.php?c=<each>`). That union had 793 meals. Two were missing from the crawl: `52885` (name stored with a leading space, `" Bubble & Squeak"`) and `53120` (`"Æbleskiver"`). [Observed]
- **Complete recipe:** [Design]
  1. Crawl `a`–`z` and `0`–`9` (36 calls).
  2. Collect all meal IDs from the 14 category filters (15 calls).
  3. Call `lookup.php` for any ID the crawl missed (2 calls today).

  That is about 53 calls in total, run once per refresh.
- The "limited to 100 items" free restriction (API page) did not apply here: letter `c` returned 128 meals in one response. [Observed]
- **Size:** 1.9 MB of raw JSON for 790 meals (sent gzip-compressed). Trimmed to id, name, picture and ingredient/measure pairs, it is about 0.3 MB. Instructions can be fetched with `lookup.php` when a recipe is opened, or kept in the download. [Observed]

### Comparison

| | Per-ingredient filter (section 1) | Download once, match locally |
| --- | --- | --- |
| **Speed, first use** | Nothing to download up front | One-time crawl: about 1.3 s for 26 parallel letter calls, about 53 calls for the complete set [Observed] |
| **Speed, each search** | About 0.3 s for 6 parallel filter calls, plus about 0.2 s for 10 lookups. Every search needs the network [Observed] | About 3 ms to score all 790 meals against 6 ingredients, with no network [Observed] |
| **Accuracy: finding meals** | Misses meals. Our sample fridge found these vs an exact local match: garlic 223/237, onion 218/223, rice 30/35, tomatoes 18/20, eggs 101/106, chicken_breast 17/17. Salt is capped at 250 of 302 (section 2) [Observed] | Sees every meal in the download, so nothing is dropped by the API's index |
| **Accuracy: matching rules** | Exact whole-name match only. It cannot apply our normalizer, plurals, aliases, staples or the any-pasta rule. Those only run after lookups, on the meals the filter happened to return | Our rules (section 4) run on every meal, so a meal that only matches after normalizing `eggs` → `egg` is still found |
| **Ranking** | Can only rank on the ingredients the filter matched. True missing counts need a lookup for each meal | Can rank all meals by the fewest missing non-staple ingredients directly |
| **Freshness** | Always current | Stale until the next refresh. New meals are added slowly, so a daily or weekly refresh is plenty [Design] |
| **API load** | 6+ filter calls and 10 lookups per user search | About 53 calls per refresh, then none per search |
| **Free-key terms** | Clearly fine for educational use | Fine on the wording. Grey on the spirit (see below) |

### What the terms say about downloading and keeping data

- **Allowed:** "You can scrape, copy and modify any content returned from the API, as long as you use the official end points. Please do not scrape our website." [Docs: Terms] The letter search and category filters are official API endpoints, so a crawl through them fits this wording.
- **Grey area:** the API page lists "list the full database rather than limited to 100 items" as a **supporter** benefit. [Docs: API page] Our crawl gets the full set through free endpoints, which could be read as going around that benefit. Nothing we read forbids it, and the free endpoints served it without limits. This is our reading, not a ruling. [Design]
- **Educational use is still the condition for key `1`.** Downloading does not change that. A public deployment should use a supporter key either way (section 3).
- **Attribution and redistribution:** credit TheMealDB and keep the notices on records. [Docs: Terms; Agent guide] The agent guide asks apps to "check the relevant fields before redistribution". [Docs: Agent guide]

### Recommendation [Design]

**Download once and match locally.** It is faster per search, finds meals the filter drops, and is the only way to apply our matching rules to every meal. Its one cost, staleness, barely matters for a database of about 800 slowly growing recipes.

1. Fetch the data at app start or on a schedule (daily or weekly). Cache it: on a small server, or in the browser's IndexedDB (about 0.3 MB trimmed).
2. **Do not commit the downloaded dump to our repos, especially the public one.** Fetching it keeps us on the "use the official end points" side and avoids redistributing other people's records and images.
3. Score locally: normalize, apply staples and the pasta rule, count the missing non-staple ingredients, and rank.
4. Call `lookup.php` only to show a recipe's instructions, if we trimmed them out.
5. Keep the per-ingredient filter as a fallback if the download fails.
6. Make the API key a config value (section 3). A supporter key would also remove the grey area above.

---

## Open questions

1. **Missing filter results.** Why does `filter.php?i=garlic` miss 14 meals that contain a clean `"Garlic"` (e.g. 52947 Ma Po Tofu)? Is the filter index rebuilt on a schedule? Either way, we should not treat filter results as complete. [Unresolved; ask thedatadb@gmail.com if it matters]
2. **The 250 cap.** Is the cap on V1 `filter.php` results permanent and intended? It is not documented. The API page mentions only a "limited to 100 items" free restriction, and it is not clear which endpoint that applies to.
3. **Is our public repo "releasing publicly"?** Does publishing it with the test key `1` as the default count under the terms, or is that fine because no app-store release happens? The wording differs between the terms ("appstore") and the agent guide ("publicly released applications and production services").
4. **Paid rate limit.** What is the actual number? The terms mention one; the FAQ says "No limits".
5. **Where to get a premium key.** PayPal (API page) or Patreon (FAQ)? Price is £10 lifetime per the API guide. Not needed for the class project.
6. **V2 with test key `1`.** Is returning exactly one item intended as a preview? We saw it on 4 V2 endpoints, but it is not documented.
7. **Staples list defaults.** *Settled 2026-12-01:* there are 10 defaults, and users can tick and untick them. Onion, chickpeas and other perishable or less universal items are unticked extras. Any pasta shape counts, and the recipe's original shape stays visible (section 4). Still open: once we have users, check whether the 10 defaults are right by seeing which staples people untick most.
8. **Is a full crawl on key `1` welcome?** The terms allow copying API content, but "full database" listing is sold as a supporter benefit. For certainty, email the maintainers before any public deployment (section 5).
9. **Is the 793-meal set complete?** The category union may still miss uncategorized meals. We cannot check this without a premium full listing.
10. **Photos.** Photo input of the fridge is out of scope for this API. TheMealDB has no image-recognition endpoint, and none is listed on the API page.
