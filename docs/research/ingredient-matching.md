# Ingredient matching in "cook with what you have" apps: research for Fridge-to-Recipe

- **Question:** How do existing apps match a user's ingredients to recipes? For each one, we looked at three things:
  1. **Pantry staples:** are salt, oil, water and so on assumed, left out, or set by the user?
  2. **General vs specific names:** does "chicken" match "chicken breasts", "chicken thighs" or "chicken stock"? Is there a hierarchy, synonym list or plural handling?
  3. **Partial matches:** are recipes with missing ingredients shown? How are they ranked, labelled and cut off?

  Then we compare their answers with our matcher rules (issue #13 in the team's tracker).
- **Fetched / tested:** 2026-12-04. Every page below was fetched on that date. The TheMealDB catalogue checks used `list.php?i=list` with test key `1`.
- **Sources:** primary wherever we could get one: the company's own docs, help pages, app-store text, press releases and shipped web-app code. Where only a third-party source exists, it is marked **[Secondary]** and its claims are not relied on for recommendations.
- **Legend:**
  - **[Docs: X]** = written by the company itself (help page, API docs, store listing, press release). X is a short name from the table below.
  - **[Observed]** = we saw it ourselves on 2026-12-04: a live page, an HTTP status, UI text inside the company's shipped JavaScript, or a TheMealDB call. It may change, and it is not a documented promise.
  - **[Secondary]** = a third party says so (review, Wikipedia, tutorial). Not confirmed by the owner.
  - **[Unverified]** = we could not find any source either way.
  - **[Design]** = our own idea for this app. It is not a fact about any other app.

Sources used:

| Short name | Owner | URL |
| --- | --- | --- |
| Spoonacular docs | Spoonacular | https://spoonacular.com/food-api/docs |
| SuperCook iOS | AMR Systems LLC (SuperCook) | https://apps.apple.com/us/app/supercook-recipe-by-ingredient/id1477747816 |
| SuperCook web app | SuperCook | https://www.supercook.com/ (UI strings in `https://www.supercook.com/js/app.ba398890.js`) |
| SuperCook robots | SuperCook | https://www.supercook.com/robots.txt |
| Mealime closing | Mealime / Albertsons | https://www.mealime.com/closing |
| Mealime getting started | Mealime | https://support.mealime.com/article/151-getting-started-guide (404 on 2026-12-04) |
| Mealime forum: pantry | Mealime community | https://community.mealime.com/t/pantry-and-google-home-integration/1678 |
| Mealime forum: on-hand | Mealime community | https://community.mealime.com/t/on-hand-ingredient-filtering/1059 |
| Dinner Spinner PR | Allrecipes (PR Newswire) | https://prnewswire.com/news-releases/allrecipes-relaunches-dinner-spinner-americas-1-recipe-app-235778261.html |
| Allrecipes status | Meredith support (cited by Wikipedia) | https://websupport.meredith.com/hc/en-us/articles/12897134093719-3-6-23-Status-Update-Allrecipes-App |
| Wikipedia: Allrecipes | Wikipedia | https://en.wikipedia.org/wiki/Allrecipes.com |
| Samsung Food IFA 2024 | Samsung Newsroom UK | https://news.samsung.com/uk/upgraded-samsung-food-raises-the-bar-for-food-experiences-at-ifa-2024 |
| MyFridgeFood iOS | MyFridgeFood Inc | https://apps.apple.com/app/myfridgefood/id1562524977 |
| TheMealDB API page | TheMealDB | https://www.themealdb.com/api.php |
| TheMealDB agent guide | TheMealDB | https://www.themealdb.com/AGENTS.md |

---

## Summary

- **Every app that ranks partial matches shows the user how far off a recipe is.** Spoonacular returns `usedIngredients`, `missedIngredients` and `unusedIngredients` with counts. SuperCook labels each result "You have all {x} ingredients" or "You're missing {x} ingredients". [Docs: Spoonacular docs; Observed: SuperCook web app]
- **Ranking is one of two documented modes:** "maximize used ingredients" or "minimize missing ingredients". Spoonacular offers both and calls them pre-shopping and post-shopping. SuperCook's own text says "as many of your ingredients as possible". [Docs: Spoonacular docs; SuperCook iOS]
- **Cut-offs are filters the user picks, not hidden thresholds.** SuperCook has a "missing one ingredient" filter and a "max ingredients" filter. Spoonacular has no missing cap, only a result count. [Observed: SuperCook web app; Docs: Spoonacular docs]
- **Staples are handled three ways.** Spoonacular has a single switch to "ignore typical pantry items, such as water, salt, flour". SuperCook assumes nothing and asks you to add everything, oils and spices included. Mealime kept staples in a separate grocery-list group that the user had to deselect, recipe by recipe. Nobody documents a per-user tickable staples list like ours. [Docs: Spoonacular docs; SuperCook iOS; Secondary/forum: Mealime]
- **General vs specific:** only Spoonacular documents anything. It parses each recipe line down to a base ingredient, so "6 large baking apples" counts as `apples` and "cold unsalted butter" counts as `butter`, with the extra words kept in `meta`. It also has a category path (`["tropical fruit", "fruit"]`). No app documents whether "chicken" covers "chicken breasts". [Docs: Spoonacular docs; Unverified for the rest]
- **Two of the three named apps are gone.** The Allrecipes smartphone app, which included Dinner Spinner, was discontinued in March 2023. Mealime was discontinued on 2026-10-21 and moved to Albertsons' Meals Hub. [Secondary: Wikipedia citing Meredith; Docs: Mealime closing]
- **Our rules already match common practice** on staples, water, exact matching and have/missing labels. The gaps are in ranking (#5 and #8, still open): which key comes first, whether to count unused fridge items, and a visible missing-count cap. There is also one cheap alias fix for prep words such as "melted butter".

---

## 1. Spoonacular (`findByIngredients` and `complexSearch`)

Spoonacular is a commercial food API. Its docs page describes `GET /recipes/findByIngredients` as a "what's in your fridge" endpoint. [Docs: Spoonacular docs]

### 1a. Pantry staples

- `ignorePantry` (boolean): "Whether to ignore typical pantry items, such as water, salt, flour, etc." It appears on both `findByIngredients` and `complexSearch`. [Docs: Spoonacular docs]
- The list of "typical pantry items" is **not published**. We could not find which items it covers beyond water, salt and flour. [Unverified]
- It is one switch per request, and the user cannot pick items. [Docs: Spoonacular docs]
- The shopping-list endpoints flag each item with `pantryItem: true/false` and group pantry items under an aisle called "Pantry Items". The docs example puts olive oil there. [Docs: Spoonacular docs, "Compute Shopping List" example]
- In the docs' own example (`ingredients=apples,flour,sugar`), the "Apple Or Peach Strudel" result has `usedIngredientCount: 1` (apples) and `unusedIngredients: []`. Flour and sugar appear in neither list, which suggests pantry items were silently dropped from the comparison. This is our reading of one example. The default value of `ignorePantry` is not stated. [Observed in docs example; inference]

### 1b. General vs specific names

- **Recipe lines are parsed to a base ingredient.** In the docs example, the line `"6 large baking apples"` has `originalName: "baking apples"` but `name: "apples"`, and it counts as a used ingredient for the query `apples`. The line `"1 1/2 sticks cold unsalted butter"` has `name: "butter"`, `extendedName: "unsalted butter"` and `meta: ["unsalted", "cold"]`. [Docs: Spoonacular docs, findByIngredients example response]
  - So for Spoonacular, prep and state words (cold, unsalted, large) and some variety words (baking apples) fold into the base ingredient.
- **There is an ingredient hierarchy.** "Get Ingredient Information" returns `categoryPath`, e.g. `["tropical fruit", "fruit"]`. [Docs: Spoonacular docs] `excludeIngredients` accepts "ingredients or ingredient types". [Docs: Spoonacular docs]
- **Not documented:** whether the query `chicken` matches `chicken breasts`, `chicken thighs` or `chicken stock`. Also undocumented: whether plurals are folded beyond the `apples` example, and whether `categoryPath` is used when matching. [Unverified]

### 1c. Partial matches and ranking

- The endpoint "lets you find recipes that either maximize the usage of ingredients you have at hand (pre shopping) or minimize the ingredients that you don't currently have (post shopping)." [Docs: Spoonacular docs]
- `ranking`: "Whether to maximize used ingredients (1) or minimize missing ingredients (2) first." [Docs: Spoonacular docs]
- Each result carries `usedIngredients`, `missedIngredients`, `unusedIngredients`, `usedIngredientCount` and `missedIngredientCount`. Each ingredient keeps the recipe's `original` line and amount. [Docs: Spoonacular docs]
  - `unusedIngredients` = the user's ingredients that this recipe does **not** use.
- Partial matches are always returned. The docs example's top result is missing 3 ingredients. There is **no** max-missing parameter, only `number` (1–100 results). [Docs: Spoonacular docs]
- `complexSearch` offers the same idea as sort options `max-used-ingredients` and `min-missing-ingredients`, plus `fillIngredients` ("whether they are used or missing in relation to the query"). The docs recommend it for "what's in your fridge?" apps that need more filters. [Docs: Spoonacular docs]

## 2. SuperCook

SuperCook (seller: AMR Systems LLC) says it holds "over 11 million recipes from 18,000 recipe websites, in 20 languages". There is no public help or FAQ page; supercook.com is a JavaScript app with no readable text in its HTML. [Docs: SuperCook iOS; Observed: SuperCook web app] Below, store-listing text is marked [Docs]. UI strings read from the site's shipped JavaScript bundle are marked [Observed]. We did **not** call SuperCook's search endpoints: `robots.txt` disallows `/dyn/recipe/` and `/dyn/autoc`, and marks content `ai-train=no, use=reference`. [Docs: SuperCook robots]

### 2a. Pantry staples

- **No staples are assumed.** The listing tells users to add "ALL the ingredients you have at home to your SuperCook pantry", including oils, spices and "even that old bottle of Worcestershire sauce." [Docs: SuperCook iOS]
- The pantry is **saved** and sent with every search as `kitchen=...`. It is not re-entered each time. [Observed: SuperCook web app, request code]
- Ingredients are picked from "2000+ ingredients" in fixed categories: Dairy, Vegetables, Fruits, Baking & Grains, Added Sweeteners, Spices, Meats, Fish, Seafood, Condiments, **Oils**, **Seasonings**, Sauces, Legumes, Alcohol, Soup, Nuts, Dairy Alternatives, Desserts & Snacks, Beverages. [Docs: SuperCook iOS; Observed: SuperCook web app]
- No UI string mentions salt, pepper or water. Whether the server treats water as free is **not documented**. [Observed: absence in the bundle; otherwise Unverified]

### 2b. General vs specific names

- Input is a **controlled vocabulary** (the 2000+ list, plus voice input mapped to that list), not free text. [Docs: SuperCook iOS; Observed: SuperCook web app]
- Whether "chicken" in the pantry covers recipes calling for "chicken breasts", and whether a hierarchy or synonym table exists, is **not documented**. The listing only says the data "was fed into an AI system that learnt the intricacies of all ingredients and how they can be mixed together." That is marketing copy, not a matching rule. [Docs: SuperCook iOS; matching behaviour Unverified]

### 2c. Partial matches and ranking

- **The marketing and the UI disagree.** The listing says "SuperCook only shows you recipes that require the ingredients you already have" and that it "finds recipes that use as many of your ingredients as possible". [Docs: SuperCook iOS] The app's own UI strings, however, include [Observed: SuperCook web app]:
  - `"You have all {x} ingredients"` and `"You're missing {x} ingredients"` (per-result labels);
  - `"Add All Missing Ingredients"` (to the shopping list);
  - filters: `"missing one ingredient"`, `"key ingredient"`, `"exclude"`, `"max ingredients"` (3 / 5 / 10 or fewer, 10+), meal type, diet, cuisines, rating, recipe time.
- So partial matches **are** shown and labelled. The "missing one ingredient" filter was added in v2.0.6 (2022-06-15), described as highlighting recipes you are "just one ingredient away from making." [Docs: SuperCook iOS, version history]
- The exact ranking order is not documented beyond "use as many of your ingredients as possible". [Docs: SuperCook iOS; exact sort Unverified]
- A "key ingredient" (sent as `focus=`) narrows results to recipes using a chosen pantry item. [Observed: SuperCook web app, request code]

## 3. Allrecipes (ingredient search and the Dinner Spinner app)

### 3a. Status: the app is discontinued

- Wikipedia says "As of March 2023, the app for smartphones was no longer available or supported." It cites a Meredith support page, "3/6/23 Status Update: Allrecipes App". [Secondary: Wikipedia: Allrecipes] We could not open that support page: it returned HTTP 403 to us, and the Wayback Machine was down (502/503) on 2026-12-04. [Observed]
- The old Allrecipes App Store listing (`id299515267`, the "Allrecipes Dinner Spinner" app id) returns **404**. [Observed]
- **Conclusion: Dinner Spinner is discontinued.** We could not read the owner's notice ourselves, so this rests on Wikipedia's citation of it plus the removed listing.

### 3b. What the owner documented while it existed

- In the Dinner Spinner relaunch press release (2013-12-13), users "can search for recipes based on ingredients and dietary needs". Advanced search finds recipes "based on ingredients (both those they have and those they might want to avoid)". [Docs: Dinner Spinner PR]
- Nothing from Allrecipes describes staples, general vs specific matching, partial matches or ranking. [Unverified]

### 3c. The current website

- allrecipes.com returned HTTP 403 to our fetches, so we could not inspect the live search. [Observed]
- Web-search summaries of third-party guides describe "Include Ingredients" / "Exclude Ingredients" fields with no ranking by how many of your ingredients a recipe uses. We could not trace this to a citable page, let alone to Allrecipes. [Unverified]
- **Takeaway:** Allrecipes is an include/exclude **filter**, not a pantry matcher. It does not inform our rules beyond that.

## 4. Mealime

### 4a. Status: discontinued 2026-10-21

- "Mealime will be discontinued as of October 21, 2026", with users moved to Meals Hub inside Albertsons Companies grocery apps. Albertsons acquired Mealime in 2021. [Docs: Mealime closing]

### 4b. Matching model

- Mealime was a **meal planner**: you choose recipes, and it builds a merged grocery list. It was not mainly a "what can I cook" matcher. [Docs: Mealime closing ("discover, plan and shop for recipes")]
- Ingredient search: replying for Mealime on its forum, user `mitch` wrote in 2018: "When you search recipes, you can enter any ingredients to see recipes that include that ingredient." [Docs (forum): Mealime forum: on-hand] There was no ranking by overlap.
- A Pro feature, "What's in my fridge", let users "select food items that you already have in your fridge or pantry" and choose items "to use up". [Secondary: this text is from the Mealime getting-started page as indexed by a search engine; the page itself returned 404 on 2026-12-04] How it ranked recipes is not documented. [Unverified]

### 4c. Pantry staples

- The same (now removed) getting-started page said pantry staples were not added to a grocery cart automatically: "pantry staples, which you'll need to select yourself (scroll to the bottom to find this category)". [Secondary: indexed text of a removed Mealime page]
- A user on Mealime's forum (2020-10-13): "In your grocery list you can deselect items you have in your pantry ... but it seems you have to do it every time", and "I don't want to have to deselect salt for every recipe." The only reply thanked them for the suggestion. [Docs (forum): Mealime forum: pantry]
- **Takeaway:** a per-recipe deselect was a known pain point. Our persistent "My pantry" ticks avoid it.

### 4d. General vs specific names

- Not documented. [Unverified]

## 5. Others, briefly

### TheMealDB (our data source)

- `filter.php?i=` is an exact whole-name match: plurals and forms are separate ingredients (`chicken_breast` ≠ `chicken_breasts`; `garlic` ≠ `minced garlic`). [Observed: see [themealdb-api.md](themealdb-api.md) §2e]
- Multi-ingredient filtering (`v2/.../filter.php?i=chicken_breast,garlic,salt`) is "Premium API Only". [Docs: TheMealDB API page]
- The agent guide says: "When a user lists ingredients on hand, explain whether suggestions are exact matches or whether extra ingredients are required. Never imply that an ingredient-filter response proves a user has everything needed; perform a full meal lookup first." [Docs: TheMealDB agent guide]
- No staples, hierarchy or ranking. [Docs: [themealdb-api.md](themealdb-api.md) §4]

### Samsung Food (formerly Whisk)

- "Search with Your Food List" (Food+ subscription): "recipes using the ingredients listed in their Food Lists will show on top of the search results." (2024-09-05) [Docs: Samsung Food IFA 2024]
- This is a ranking boost, not a filter. Staples and name matching are not described. [Unverified]

### MyFridgeFood

- The store listing says only "Check off what you have and see where you can go!" plus filters by ingredient, category and nutrition. Staples, matching and ranking are not described. [Docs: MyFridgeFood iOS; rest Unverified]

---

## 6. Side by side

| | Staples | General vs specific | Partial matches | Ranking / cut-off |
| --- | --- | --- | --- | --- |
| **Spoonacular** | One switch, `ignorePantry` ("water, salt, flour, etc."); list not published | Parses lines to a base name (`baking apples` → `apples`, `cold unsalted butter` → `butter`); `categoryPath` hierarchy exists; chicken → breast **unverified** | Yes; used / missed / unused lists and counts | User picks: max used **or** min missing first; no missing cap |
| **SuperCook** | None assumed; user adds everything, incl. oils and spices; saved pantry | Fixed 2000+ vocabulary; hierarchy **unverified** | Yes; "You have all {x}" / "You're missing {x}" | "As many of your ingredients as possible"; user filters: missing one ingredient, max ingredients, key ingredient, exclude |
| **Allrecipes** | Not documented | Not documented | Include/exclude filter only [Unverified] | None documented. **App discontinued 2023** |
| **Mealime** | Staples in a separate grocery group; deselected per recipe | Not documented | Search shows recipes that include an ingredient | None documented. **Discontinued 2026-10-21** |
| **Samsung Food** | Not documented | Not documented | Yes (boost) | Food-list recipes "on top" |
| **TheMealDB** | None | Exact whole name; plurals separate | No (filter only) | Alphabetical [Observed] |
| **Us (#13)** | 10 ticked defaults + 6 extras, user-editable; water always on and hidden | Exact after normalizing; plural fold if in catalogue; any-pasta rule; general names give a `maybe` hint, never `have` | Yes; `have` / `assumed_staple` / `missing` per line | Not decided yet (#5, #8) |

---

## 7. Our design compared with the apps

Our rules are from issue #13 (closed 2026-12-03), [themealdb-api.md](themealdb-api.md) §4 and the [GLOSSARY](../../GLOSSARY.md).

**Code status (2026-12-04):** there is **no `matching.py` yet**. On `main`, `src/` and `tests/` hold only `__pycache__` folders. The `scaffold` branch has `contracts.py`, `meals.py`, `search.py`, `shopping.py`, `scan.py` and `config.py`, but no matcher, no `staples.json` and no `Match` / `MatchLine` model. So everything below compares against the **written rules**, not code. [Observed: `git ls-tree`]

### 7a. Where we already match industry practice

1. **Staples treated as "assumed", not as matches.** This is the same idea as Spoonacular's `ignorePantry` and `pantryItem` flag. [Docs: Spoonacular docs] Ours is better for users because it is per-user and editable. That answers the Mealime complaint about deselecting salt every time. [Docs (forum): Mealime forum: pantry]
2. **Water always on.** Spoonacular names water first among "typical pantry items". [Docs: Spoonacular docs]
3. **Per-line have / missing breakdown with the recipe's own wording kept.** This matches Spoonacular (`original` line kept on each used or missed ingredient) and SuperCook ("Add All Missing Ingredients"). It also matches TheMealDB's rule not to silently substitute. [Docs: Spoonacular docs; Observed: SuperCook web app; Docs: TheMealDB agent guide]
4. **Assumed staples stay visible, with "I'm out of this".** No app documents this. It is our own addition, and it addresses the one documented staples pain point (Mealime). [Design]
5. **Exact matching after normalizing, no substrings.** TheMealDB is exact. SuperCook avoids the problem with a fixed vocabulary. Our fridge list is also restricted to catalogue names (GLOSSARY "Fridge list"). Nobody documents substring matching. [Docs/Observed as cited]
6. **General names never count as `have`.** No app documents "chicken" covering "chicken breasts". Being conservative is the safe default when nobody can say how others do it. A wrong `have` hides an item from the shopping list, which is worse than an extra `maybe`. [Design; others Unverified]
7. **Showing partial matches with counts.** Every ranking app does this (Spoonacular, SuperCook, Samsung). [Docs/Observed as cited]

### 7b. Where we differ or have gaps

1. **Ranking order is not decided** (#5, #8). Spoonacular shows the two standard options and the trade-off: min-missing suits "cook now", max-used suits "use up the fridge". Our pitch says both: "picks the meal that uses the most of what you have, and lists what you're missing" (FINAL-PROJECT.md).
2. **We do not count unused fridge items.** Spoonacular returns `unusedIngredients` for each recipe. `Match` has `have`, `missing`, `assumed` and `maybe`, but nothing for fridge items the recipe leaves unused. That number is what "uses the most of what you have" actually measures.
3. **Staples and ranking.** If `assumed` counted towards the score, recipes heavy in salt, oil and flour would rise. Spoonacular's `ignorePantry` exists to drop pantry items from the used/missed comparison. #13 does not yet say how `assumed` is weighed.
4. **Prep-word variants are separate names in TheMealDB.** The catalogue has `Melted Butter`, `Chilled Butter`, `Chopped Onion`, `Chopped Parsley`, `Fresh Basil`, `Fresh Thyme` and `Small Potatoes`. In each case the plain name also exists. [Observed: `list.php?i=list`, 992 names] Spoonacular folds these into the base ingredient (`meta: ["unsalted","cold"]`). [Docs: Spoonacular docs] Under #13 rule 6 (exact only, no alias map), a user with `Butter` gets `Melted Butter` marked missing.
   - **Blind stripping would be wrong.** `Minced Beef` (a product, not just "beef"), `Chopped Tomatoes` (tinned) and `Unsalted Peanuts` must not fold. So this needs a short **hand-checked** list, not a rule. [Observed; Design]
5. **No user-chosen cut-off or "key ingredient".** SuperCook offers "missing one ingredient", "max ingredients" and "key ingredient". The #5 ticket already lists "max missing" and "must-use ingredients" as candidate `rank_meals` filters. This research supports keeping both.

---

## 8. Recommended changes

Ordered by value for the 12/8 demo. "Confidence" means how sure we are that the change is right, given the sources.

| # | Change | Why | Source | Confidence |
| --- | --- | --- | --- | --- |
| 1 | **In `rank_meals` (#5), sort by fewest `missing` first, then most `have`.** Count `assumed` as neither. Count `maybe` as missing for the sort, and use it only as a tie-break (more `maybe` = slightly better). | We pick one recipe and hand off a shopping list, which is Spoonacular's "post shopping" case. Leaving staples out of the score is what `ignorePantry` does. Without it, staple-heavy recipes win. | Spoonacular docs (`ranking`, `ignorePantry`) | **High** that missing-first is defensible. **Medium** on the exact tie-breaks (our design). |
| 2 | **Add an `unused` count: fridge names this recipe doesn't use.** Compute it in `Matcher.match` (it already holds the fridge set) or in `rank_meals`. Use it as the next tie-break and show it to Claude in the shortlist. | It measures "uses the most of what you have" (our pitch), and Spoonacular returns exactly this. It is cheap: one set difference. | Spoonacular docs (`unusedIngredients`) | **Medium-high** |
| 3 | **Label every shortlist candidate and the final pick in the UI: "You have all N ingredients" / "Missing N: x, y".** List assumed staples on a separate line. | Every ranking app shows this. TheMealDB's guide asks apps to say whether extra ingredients are required. It also makes the demo easy to follow. | SuperCook web app UI strings; TheMealDB agent guide | **High** |
| 4 | **Suggestion for #8 (not a decision): a "good match" is missing ≤ 2 non-staple ingredients *and* has more of them than it is missing.** If nothing qualifies, return the best available with an honest "you'd need to buy N things" note. A flat "≤ 2" on its own fails on small recipes, and a pure 25% cap is too strict. See [8a](#8a-suggestion-for-8-absolute-vs-relative-missing-cap). | SuperCook's "missing one ingredient" filter shows the industry exposes small missing counts as the goal. Spoonacular never hides partial matches. The thresholds are our choice, checked against the TheMealDB catalogue in 8a. | SuperCook iOS v2.0.6; Spoonacular docs; Observed (8a) | **Medium** (thresholds are design) |
| 5 | **Add the catalogue variants of our staples to `staples.json` now:**<br>• `butter`: `melted butter`, `chilled butter`<br>• `sugar`: `golden caster sugar`, `light brown soft sugar`, `dark brown soft sugar`, `dark soft brown sugar`, `dark brown sugar`<br>• `oil`: `high heat cooking oil`<br>• `flour`: `wheat flour` (medium confidence)<br>Do **not** add the names flagged in [8b](#8b-staple-variants-in-the-themealdb-catalogue). | It fits the existing variant mechanism, so #13 rule 6 is unchanged. Spoonacular folds such words into `meta`. Every name was checked against the catalogue and against how recipes use it (8b). | Spoonacular docs (`meta`); Observed catalogue (8b) | **High**, except `wheat flour` (**Medium**) |
| 6 | **After the demo, consider a small hand-checked alias list for the fridge side**, e.g. `chopped onion` → `onion`, `chopped parsley` → `parsley`, `fresh basil` → `basil`, `fresh thyme` → `thyme`, `small potatoes` → `potatoes`, `free range eggs` → `eggs`. Never fold `minced beef`, `chopped tomatoes` or `unsalted peanuts`. For the demo, add one only if the joint test fridges show a miss. | It removes false "missing" items that a user would find silly. Spoonacular does this kind of folding. It does reverse #13 rule 6 ("no alias map in v1"), so it needs the team's agreement. | Spoonacular docs; Observed catalogue | **Medium** |
| 7 | **Keep "must-use ingredient" (SuperCook's "key ingredient") as a `rank_meals` filter** for retries, e.g. "use the chicken". | It is a proven, simple control that helps the agent's retry step, and it is already floated in #5. | SuperCook web app (`key ingredient`, `focus=`) | **Medium** (could be post-demo) |
| 8 | **No change to staples, water, any-pasta or general-name rules.** | They match or improve on what the apps document (section 7a). | As cited in 7a | **High** |

### 8a. Suggestion for #8: absolute vs relative missing cap

> **Status: a suggestion for #8, not a decision.** All thresholds here are [Design]; the counts are [Observed] on 2026-12-04.

**The concern:** "missing ≤ 2" is great for a 15-ingredient recipe but means half the recipe for a 4-ingredient one. Would "at most 25% of non-staple ingredients missing" be better?

**Method [Observed + Design]:**
- **Data:** every meal from `search.php?f=a` … `f=z` (test key `1`): 790 meals.
- **Ingredients counted:** each meal's distinct ingredients, minus water and the 10 default staples with their variants (`themealdb-api.md` §4, all treated as ticked). Call that count *n*.
- **Matching:** lowercase, then exact match with a simple plural fold. This is rougher than the #13 normalizer, so it slightly over-counts missing. General names (`chicken` vs a fridge `chicken breast`) count as missing, the same as `maybe` under recommendation 1.
- **Fridges (made up for the test):**
  - **A:** onion, tomatoes, eggs, chicken breast. This is the sample fridge from `themealdb-api.md`.
  - **B, a student fridge:** A minus tomatoes, plus milk, cheddar cheese, carrots, potatoes, lemon.
  - **C, a bigger fridge:** B plus tomatoes, ginger, soy sauce, parsley, bacon, mushrooms, red pepper, cumin, paprika, honey.

**How big recipes are, once staples are removed:**
- The median is 7 non-staple ingredients. 10% of meals have 3 or fewer and 10% have 11 or more.
- 165 meals (21%) have 4 or fewer, and that is where the two rules disagree most.

**Rules compared:**

| Rule | Allowed missing at n = 2 / 4 / 7 / 10 / 15 |
| --- | --- |
| **A.** missing ≤ 2 | 2 / 2 / 2 / 2 / 2 |
| **B.** missing ≤ floor(25% × n) | 0 / 1 / 1 / 2 / 3 |
| **C.** missing ≤ max(1, min(3, round(25% × n))), and have ≥ 1 | 1 / 1 / 2 / 2 / 3 |
| **D.** missing ≤ 2, and have > missing | 0 / 1 / 2 / 2 / 2 |

**Results.** "Have 0" counts meals that pass with none of their non-staple ingredients in the fridge. "≥ half missing" counts meals that pass while missing half or more.

| Fridge | A: pass / have 0 / ≥ half missing | B: pass | C: pass / ≥ half missing | D: pass / ≥ half missing |
| --- | --- | --- | --- | --- |
| A (4 items) | 60 / **34** / **57** | 1 | 8 / 7 | 3 / 0 |
| B (8 items) | 87 / **30** / **70** | 5 | 20 / 10 | 17 / 0 |
| C (18 items) | 116 / **28** / **80** | 10 | 33 / 11 | 36 / 0 |

**Worked examples [Observed]:**
- **Padron peppers (53150), n = 1.** No fridge has padron peppers, yet rule A calls it a good match: one missing, nothing from the fridge used. Rules B, C and D fail it.
- **Bread omelette (53076).** Its non-staple ingredients are bread and egg (n = 2). With fridge B, bread is missing, so half the recipe. Rules A and C pass it. Rules B and D fail it.
- **Shakshouka (53215).** Its non-staple ingredients are tomato and egg (n = 2).
  - With fridge B, tomato is missing, so half the recipe.
  - Rules A and C pass it. Rules B and D fail it.
- **Spanish Tortilla (52872), n = 6.** With fridge C, it is missing only baguette and vine tomatoes.
  - Rules A, C and D pass it. B fails it, because B allows only 1 missing at n = 6.
- **Kedgeree (52887), n = 8.** It is missing 4–6 with every fridge, so all four rules fail it.
- **Chicken Handi (52795, n = 13) and Coq au vin (52832, n = 14).** Each is missing 11–13 with every fridge.
  - Coq au vin lists `chicken breasts`, `chicken thighs` and `chicken legs` as separate lines.
  - The extra allowance a 25% rule gives big recipes (3 instead of 2) never came into play.
  - Across all three fridges, only one meal with 8 or more ingredients passed any rule.

**What this shows:**
1. **The worry about "≤ 2" is real, and it is worse than it looks.** Most meals that rule A passes are tiny recipes missing half or more. 28–34 of them use nothing from the fridge, so they are not "cook with what you have" at all.
2. **A pure 25% cap goes too far.** It passes only 1–10 of 790 meals, and it rounds to "0 missing allowed" below 4 ingredients. With Breakfast at about 35 meals (#6), it would nearly always end in the "nothing close" fallback.
3. **The fix is a floor on what you *have*, not a percentage on what you miss.** Rule D adds "have more than you're missing" to the flat cap:
   - It removes every pass that is half or more missing and every pass with nothing from the fridge.
   - It still passes more meals than C with the biggest fridge.
   - It is easy to say to the user and to the agent.
4. **Big recipes rarely get close enough for the cap to matter.** So the 15-ingredient case is mostly theoretical with this catalogue. If #8 wants it anyway, a small change to D is "≤ 3 missing when n ≥ 12", which also keeps "have > missing".

**Suggested rule for #8 [Design]:** a good match has at most 2 missing non-staple ingredients **and** more non-staple ingredients covered than missing. Staples and water count on neither side. `maybe` counts as missing, as in recommendation 1. If no meal qualifies, the honest fallback in recommendation 4 applies.

**Limits:**
- The fridges are made up.
- The matcher here is an approximation of #13: no catalogue-based singularization, and no any-pasta rule beyond the staple list.
- All 10 default staples were treated as ticked.
- Re-run the comparison once `matching.py` exists, using the joint test fridges.

### 8b. Staple variants in the TheMealDB catalogue

**Method [Observed, 2026-12-04]:**
- We pulled the catalogue with `list.php?i=list` (992 names) and every recipe from `search.php?f=a…z` (790 meals).
- We listed every name that contains one of our 10 staple words as a whole word.
- For each name we counted the recipes that use it ("Meals" below). For unclear cases we read the measure column, e.g. `2 x 400g` vs `1 chopped`.

**Your three examples:**
- **`minced garlic`** and **`extra virgin olive oil`** are already in the staples list (`themealdb-api.md` §4).
- **`softened butter`** is not in the catalogue or in any recipe, so it needs no entry.

**Already covered:** these catalogue names are in the staples list today, so nothing changes.
- **Salt:** salt, sea salt, kosher salt, coarse salt
- **Pepper:** pepper, black pepper, ground black pepper, peppercorns, whole black peppercorns
- **Oil:** oil, olive oil, extra virgin olive oil, vegetable oil, sunflower oil, rapeseed oil, canola oil
- **Sugar:** sugar, granulated sugar, caster sugar, brown sugar
- **Flour:** flour, plain flour, all purpose flour, white flour
- **Butter:** butter, unsalted butter, salted butter
- **Garlic:** garlic, garlic clove, minced garlic, garlic bulb
- **Canned tomatoes:** canned tomatoes, chopped tomatoes, diced tomatoes, tinned tomatos
- **Rice:** rice, basmati rice, jasmine rice
- **Pasta:** spaghetti, macaroni, penne pasta, penne rigate, bowtie pasta, linguine pasta

Some list entries never appear in the catalogue: `table salt`, `long grain rice` and `garlic cloves` (plural). They do no harm.

**Safe to add [Design, based on Observed use]:**

| Staple | Add | Meals | Why it is safe |
| --- | --- | --- | --- |
| butter | `melted butter` | 15 | The same butter, prepared. |
| butter | `chilled butter` | 1 | The same butter, prepared. |
| sugar | `golden caster sugar` | 7 | Caster sugar, unrefined. Swaps 1:1. |
| sugar | `light brown soft sugar`, `dark brown soft sugar`, `dark soft brown sugar`, `dark brown sugar` | 3, 4, 1, 1 | UK names for brown sugar, which is already a variant. |
| oil | `high heat cooking oil` | 1 | A generic frying oil ("2 tablespoons", Beef and Broccoli Stir-Fry). |
| flour | `wheat flour` | 2 | Used as plain flour (Cambodian Waffles, Dominica's coconut rough cake). **Medium confidence:** elsewhere the name can mean wholemeal. |

**Flagged: these should *not* count as the staple.**

| Name (meals) | Looks like | Why not |
| --- | --- | --- |
| `celery salt` (4), `onion salt` (3) | salt | Seasoned salts. A user with salt doesn't have these. |
| `salt cod` (4) | salt | A fish. |
| `salted butter` | salt | Butter. It is already a butter variant, and it must never count as salt. |
| `cayenne pepper` (20), `red pepper flakes` (7), `sichuan pepper` (3), `szechuan peppercorns` (1) | pepper | Different spices. |
| `kampot pepper` (1) | pepper | Technically a black peppercorn, but a speciality one, used here as the key flavour (1 tbsp, Beef Lok Lak). Leave it as missing. |
| `red/green/yellow pepper`, `romano pepper`, `banana pepper`, `habanero pepper`, `padron peppers`, `mixed peppers`, `roasted pepper`, `sweet red peppers`, `sweet peppadew peppers`, `red pepper paste/sauce` | pepper | Vegetables or sauces. |
| `peanut oil` (5), `ground nut oil` (5) | oil | They do the same job as a frying oil (1–2 tbsp in stir-fries), but they are **peanut allergens**. Assuming them silently would hide that from the user. Leaving them as missing costs only one line on the shopping list. **Team call:** we suggest leaving them out. |
| `sesame seed oil` (24), `coconut oil` (2), `truffle oil` (1) | oil | Flavouring oils with a distinct taste. Sesame is also an allergen. |
| `icing sugar` (25), `powdered sugar` (5) | sugar | You can't use granulated sugar in icing or frosting. |
| `muscovado sugar` (12), `demerara sugar` (3) | sugar | Used in large amounts in baking (100–200 g) for their flavour and texture. A user with white sugar doesn't have them. |
| `ground sugar` (2) | sugar | Unclear: a "sprinkling" in one recipe and "1/2 cup" in another. Could be powdered sugar. Leave it as missing. |
| `palm sugar`, `coco sugar`, `vanilla sugar`, `sugar syrup`, `caramelized sugar sauce`, `sugar snap peas` | sugar | Different products, or a vegetable. |
| `self-raising flour` (20) | flour | Has raising agent in it. Plain flour alone fails the recipe. |
| `bread flour`, `strong white flour`, `strong white bread flour`, `strong wholemeal flour` (8 meals together) | flour | High-protein flour for bread. Plain flour gives a different result. |
| `corn flour` (15), `rice flour`, `chickpea flour`, `almond flour`, `cassava flour`, `rye flour`, `buckwheat flour`, `semolina flour`, `tempura flour`, `sticky rice flour` | flour | Different grains or starches. |
| `flour tortilla`, `floury potatoes` | flour | Not flour. |
| `vegan butter` (1) | butter | A different product, and it matters to the person who chose it. |
| `peanut butter`, `butter beans`, `buttermilk`, `butternut squash`, `palm butter` | butter | Different foods. |
| `garlic powder` (10), `garlic granules`, `garlic sauce`, `ginger garlic paste`, `wild garlic leaves`, `pickled garlics` | garlic | Already excluded in `themealdb-api.md` §4, and that still holds. |
| `plum tomatoes` (12) | canned tomatoes | **Mostly fresh:** 10 of 12 uses are "chopped", "diced" or a count. Only 2 are tins ("2 x 400g", "400g"). |
| `tomato puree` (53), `tomato sauce` (9), `tomato ketchup` (9), `sun-dried tomatoes` | canned tomatoes | Different products. |
| `brown rice` (2) | rice | Cooks differently (longer, more water). Leave it as missing. |
| `paella`, `sushi`, `glutinous`, `dessert` and `arabic rice`; rice noodles, rice vinegar, rice wine, rice paper | rice | Already excluded in `themealdb-api.md` §4. |
| `paccheri`, `pappardelle`, `vermicelli pasta` | pasta | Left out of the staple list by the 2026-12-01 decision. The any-pasta rule already covers these on the recipe side. |

**Limits:**
- The meal counts come from the free `search.php?f=` crawl (790 meals).
- Measures are free text and were read by eye.
- The safe/flagged split is our call [Design], not something any source states.

---

## Open questions

1. **What is in Spoonacular's "typical pantry items" list, and does `ignorePantry` default to true?** Not published. Only matters if we want to copy their list. [Unverified]
2. **Does any app match "chicken" to "chicken breasts"?** None documents it. Testing Spoonacular would cost API calls, and SuperCook's results endpoint is off-limits under its robots file and terms signal. [Unverified]
3. **SuperCook's exact sort order.** Only "as many of your ingredients as possible" is stated. [Unverified]
4. **The Meredith status page text** (Allrecipes app shutdown). We could not open it on 2026-12-04. It could be re-checked through the Wayback Machine when that is back up. [Secondary]
5. **Should `maybe` ever beat a plain `missing` in the sort?** No source covers it. Decide in #5 with a couple of test fridges. [Design]

---

## Sources

- Spoonacular API docs (findByIngredients, complexSearch, Get Ingredient Information, Compute Shopping List): https://spoonacular.com/food-api/docs
- SuperCook iOS App Store listing (description and version history): https://apps.apple.com/us/app/supercook-recipe-by-ingredient/id1477747816
- SuperCook web app and its UI-string bundle: https://www.supercook.com/ and https://www.supercook.com/js/app.ba398890.js
- SuperCook robots.txt: https://www.supercook.com/robots.txt
- Mealime closing notice and FAQ: https://www.mealime.com/closing
- Mealime getting-started guide (404 on 2026-12-04; text seen only in search-engine index): https://support.mealime.com/article/151-getting-started-guide
- Mealime community forum, "Pantry and Google Home integration" (2020): https://community.mealime.com/t/pantry-and-google-home-integration/1678
- Mealime community forum, "On-hand ingredient filtering" (2018–2019): https://community.mealime.com/t/on-hand-ingredient-filtering/1059
- Allrecipes, "Allrecipes Relaunches Dinner Spinner" press release (2013-12-13): https://prnewswire.com/news-releases/allrecipes-relaunches-dinner-spinner-americas-1-recipe-app-235778261.html
- Meredith support, "3/6/23 Status Update: Allrecipes App" (could not fetch; cited by Wikipedia): https://websupport.meredith.com/hc/en-us/articles/12897134093719-3-6-23-Status-Update-Allrecipes-App
- Wikipedia, Allrecipes.com: https://en.wikipedia.org/wiki/Allrecipes.com
- Old Allrecipes App Store listing (404 on 2026-12-04): https://apps.apple.com/us/app/id299515267
- Samsung Newsroom UK, "Upgraded Samsung Food Raises the Bar for Food Experiences at IFA 2024" (2024-09-05): https://news.samsung.com/uk/upgraded-samsung-food-raises-the-bar-for-food-experiences-at-ifa-2024
- MyFridgeFood iOS App Store listing: https://apps.apple.com/app/myfridgefood/id1562524977
- TheMealDB API page: https://www.themealdb.com/api.php
- TheMealDB agent guide: https://www.themealdb.com/AGENTS.md
- TheMealDB ingredient catalogue: https://www.themealdb.com/api/json/v1/1/list.php?i=list
- Our own: issue #13, issue #5, issue #8, [themealdb-api.md](themealdb-api.md), [fridge-photo-input.md](fridge-photo-input.md), [GLOSSARY.md](../../GLOSSARY.md)
