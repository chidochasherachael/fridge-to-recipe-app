# Meal types and TheMealDB categories: research for Fridge-to-Recipe

- **Question (issue #4):** How do TheMealDB's 14 meal categories split up, and can they carry the app's **meal type** (breakfast, main meal, dessert, snack or side)?
- **Fetched / tested:** 2026-12-03. Every endpoint below was called with `curl` on that date, with test key `1`.
- **Sources:** primary only. Official TheMealDB pages and live calls to the free V1 API. No blogs or wrappers. Raw responses were kept in a temp folder and are **not** in this repo.
- **Legend:**
  - **[Docs]** = stated on an official TheMealDB page (URL given).
  - **[Observed]** = seen in a live API response on 2026-12-03. It may change, and it is not a documented guarantee.
  - **[Design]** = our own idea for this app. It is not an API fact, and nothing marked [Design] here is decided.

Official sources used:

| Short name | URL |
| --- | --- |
| Agent guide | https://www.themealdb.com/AGENTS.md |
| OpenAPI V1 spec | https://www.themealdb.com/api/spec/openapi-v1.yaml |

Endpoints called (base `https://www.themealdb.com/api/json/v1/1/`):

- `list.php?c=list` and `categories.php` (the 14 categories and their descriptions).
- `filter.php?c=<each category>` (14 calls).
- `search.php?f=<a–z, 0–9>` (36 calls), plus `lookup.php?i=52885` and `lookup.php?i=53120` for the two meals the letter crawl misses. This is the full-download recipe from [themealdb-api.md](themealdb-api.md), section 5.

About 60 requests in total, spaced 0.3 s apart. We were not throttled. [Observed]

---

## 1. Meals per category

The full set is **793 meals**. The 14 category filters return 793 distinct IDs, and the letter crawl plus 2 lookups returns the same 793. [Observed]

| Category | Meals | Share |
| --- | ---: | ---: |
| Dessert | 168 | 21% |
| Vegetarian | 100 | 13% |
| Beef | 95 | 12% |
| Seafood | 84 | 11% |
| Side | 84 | 11% |
| Chicken | 81 | 10% |
| Pork | 61 | 8% |
| Lamb | 33 | 4% |
| Miscellaneous | 33 | 4% |
| Breakfast | 19 | 2% |
| Starter | 14 | 2% |
| Pasta | 12 | 2% |
| Vegan | 7 | 1% |
| Goat | 2 | <1% |
| **Total** | **793** | |

[Observed: `filter.php?c=<each>`]

- No category hit the 250-result cap seen on ingredient filters ([themealdb-api.md](themealdb-api.md), section 2e). The largest, Dessert, returned 168. [Observed]
- `filter.php?c=` returns summaries only (`strMeal`, `strMealThumb`, `idMeal`, `strArea`, `strCountry`). It does not echo the category. [Observed]
- The category name is not case-sensitive: `filter.php?c=vegan` returned the same meals as `c=Vegan`. [Observed]
- There is **no** Lunch, Dinner, Main or Snack category. `filter.php?c=Snack` and `filter.php?c=Lunch` both return `{"meals":null}`. [Observed]
- The categories mix three kinds of grouping. [Observed: `list.php?c=list`]
  - **Main protein:** Beef, Chicken, Goat, Lamb, Pork, Seafood.
  - **Course or time of day:** Breakfast, Starter, Side, Dessert.
  - **Diet or dish type:** Vegan, Vegetarian, Pasta, plus the catch-all Miscellaneous.
- The official descriptions (`categories.php`) are mostly encyclopedia text about the food itself. Miscellaneous is described as "General foods that don't fit into another category". Side is described as "a food item that accompanies the entrée or main course". Starter is described as "a dish served before the main course of a meal". [Observed: `categories.php`]

## 2. One category per meal

**Every meal is in exactly one category.** [Observed]

- No meal ID appears in more than one `filter.php?c=` result. The 14 lists sum to 793, which equals the number of distinct IDs. [Observed]
- `strCategory` is a single plain string on all 793 full records. None contains a comma or other separator, and none is `null`. [Observed]
- For all 793 meals, the `strCategory` from the full record matches the category filter that returned it. [Observed]
- The spec types `strCategory` as `string | null`, not a list. [Docs: OpenAPI V1 spec, `Meal` schema] The agent guide calls it "meal category", singular. [Docs: Agent guide]

So a meal filed as Vegetarian is **not** also filed as Breakfast, Side or Dessert. Each meal had to pick one of protein, course or diet.

## 3. How Vegan and Vegetarian relate to the other categories

### Vegan (7 meals)

All 7 [Observed]:

| id | Name | Course it reads as |
| --- | --- | --- |
| 52794 | Vegan Chocolate Cake | dessert |
| 52775 | Vegan Lasagna | main |
| 52942 | Roast fennel and aubergine paella | main |
| 53250 | Vegan banh mi | main / snack |
| 53092 | Fasoliyyeh Bi Z-Zayt (Syrian Green Beans with Olive Oil) | side or main |
| 53150 | Padron peppers | starter / side |
| 53115 | Red onion pickle | condiment |

- **One vegan dessert is filed under Vegan, not Dessert:** `52794` Vegan Chocolate Cake. A Dessert-only filter misses it. [Observed]
- **No vegan breakfast exists in the Vegan category.** [Observed]
- A keyword scan of the ingredients found no meat, fish, dairy, egg or honey in the 7 Vegan meals (the only hits were "flax eggs" and "soya milk"). [Observed: our rough keyword check, not a guarantee]

### Vegetarian (100 meals)

- Vegetarian holds dishes of every course. By name it includes [Observed]:
  - **Breakfast-type egg dishes:** `52963` Shakshuka (tagged `Breakfast`, `Brunch`), `53222` Vegetarian Shakshuka, `52872` Spanish Tortilla, `52921` Provençal Omelette Cake, `53160` Pisto con huevos.
  - **Sides and salads:** `52908` Ratatouille (tagged `SideDish`), 12 meals with "salad" in the name, `53307` Beetroot & red cabbage sauerkraut, `53312` Tangy cabbage slaw.
  - **Soups and starters:** 8 meals with "soup" in the name, `53254` Ezme, `53107` Avocado dip with new potatoes.
  - **Sauces:** `53480` Creamy Aji green sauce.
  - **Mains:** curries, chillies, pasta, casseroles, stir-fries.
- **No dessert** is in Vegetarian by name. [Observed]
- **"Vegetarian" is a filing label, not a diet check.** A keyword scan found 14 of the 100 Vegetarian meals with a meat, fish or animal-fat ingredient [Observed: our rough keyword check]. Examples:
  - `53241` Vietnamese veg parcels: `chicken breast`, `fish sauce`.
  - `53073` Eggplant Adobo: `ground pork`.
  - `53336` Molasses Baked Beans and `53467` Liegeoise Salad: `bacon`.
  - `53081` Potato Salad (Olivier Salad): `sausages`.
  - Five more use chicken stock or bouillon, two use lard, `53203` Thai rice noodle salad uses fish sauce and minced pork, and `52871` Yaki Udon uses Worcestershire sauce (which usually contains anchovy).
- The agent guide says: "Do not claim a recipe meets dietary, religious, medical, or allergy requirements solely because of its name, category, area, or tags." [Docs: Agent guide, "Responsible use"]

### Plant-only meals in other categories

Meals with no animal ingredient are spread across many categories, not only Vegan. Our keyword scan counted roughly [Observed: rough keyword check; it misses items like gelatine in marshmallows, and counts are approximate]:

| Category | Meals with no obvious animal ingredient |
| --- | ---: |
| Vegetarian | ~39 of 100 |
| Side | ~28 of 84 (breads, salsas, salads) |
| Dessert | ~16 of 168 (e.g. `53508` Cassava Cake, `53425` Laos Tapioca Pudding) |
| Miscellaneous | ~5 of 33 |
| Starter | ~4 of 14 |
| Breakfast | 2 of 19 (`53450` Grits, `53114` Ugali) |
| Vegan | 7 of 7 |

So the Vegan category is a small sample of vegan food in the set, not all of it.

## 4. What Starter, Side and Miscellaneous contain

### Starter (14 meals)

All 14 [Observed]: Ajo blanco, Baked brie with sorrel jam, Black Bean soup, Broccoli & Stilton soup, Clam chowder, Colombian Style Stuffed Potatoes, Cream Cheese Tart, Creamy Tomato Soup, Dominican Bakes, Mantu Afghan Dumpling, Oyster Mushroom Soup, Paracuca (Roasted Peanuts), Quick gazpacho, Simple heart of palm & tomato salad.

- Half are soups (7 of 14, counting the chowder and the cold gazpacho and ajo blanco), plus small plates. `53429` Paracuca (roasted peanuts) reads as a snack.

### Side (84 meals)

Sample [Observed]:

- **Breads and doughs (about 25):** Arepa, Challah, Rye bread, Brazilian cheese bread, Griddled flatbreads, Jamaican Fried Dumplings, Pierogi.
- **Potatoes and veg:** Boulangère Potatoes, Fennel Dauphinoise, Mustard champ, Algerian Carrots, Jamaican Steamed Cabbage.
- **Dips, salsas, salads:** Hummus, Baba Ghanoush, Mango Tropical Salsa, Classic Potato Salad, Bulgarian Green Salad.
- **Soups (6):** French Onion Soup, Split Pea Soup, Prawn & Fennel Bisque, Corba.
- **Snack-like or sweet items:** Burek (tagged `Streetfood`, `Onthego`), Cheese Sticks, Air Fryer Egg Rolls, Colombian Buñuelos, Bajan Sweet Bread, `53422` Num E (sticky rice balls in sugar syrup), Blini Pancakes.
- **Some would pass as mains:** Callaloo and SaltFish, Kumpir (stuffed baked potato), Breadfruit Tacos.

### Miscellaneous (33 meals)

Sample [Observed]:

- **Mains:** Bean & Sausage Hotpot, Duck Confit, Osso Buco alla Milanese, Turkey Meatloaf, Spanish meatballs with clams, chorizo & squid, Pizza Express Margherita, Syrian Rice with Meat, Locro.
- **Egg and breakfast-type dishes:** French Omelette, Shakshouka, Chakchouka, Shakshuka Feta Cheese, Migas.
- **Sides and breads:** Poutine, Yorkshire Puddings, Syrian Bread, Turkish rice, French Lentils With Garlic and Thyme.
- **Not a meal at all:** `53527` Achiote Oil, `53525` Ají de Aguacate (avocado sauce), `53403` Muraba-E-Kadu (pumpkin jam).

### Breakfast-type dishes outside Breakfast

The same kind of dish is filed in different categories. By name [Observed]:

| Dish | Where it is filed |
| --- | --- |
| Shakshuka / Shakshouka / Chakchouka (6 meals) | Breakfast 1, Vegetarian 2, Miscellaneous 3 |
| Pancakes (9 meals with "pancake" in the name) | Dessert 4, Breakfast 3, Side 1, Pork 1 |
| Omelettes (4) | Breakfast 1, Vegetarian 1, Miscellaneous 1, Pork 1 |
| Porridge (2) | Breakfast 2 |
| Waffles (2) | Dessert 2 |

## 5. What `strTags` adds

### Coverage

- **Only 199 of 793 meals (25%) have any tags.** The other 594 have `strTags` null or empty. [Observed]
- **Tagging stopped at meal `53221`.** All 357 meals with a higher ID have no tags. Of the 223 meals with ID below 53000, 169 are tagged; of the 570 from 53000 up, only 30 are. [Observed]
- The agent guide calls `strTags` "optional metadata that may be absent." [Docs: Agent guide]
- Format quirks [Observed]:
  - Mostly comma-separated with no spaces, but 3 values have a space after a comma (`"Soup, Cheesy"`, `"Streetfood, Onthego"`, `"Celebration,Party, Eid"`). Trim each tag.
  - Case varies: both `Heavy` and `heavy` occur.
  - Spelling varies: the dessert tag is **`Desert`** (22 meals). There is **no** `Dessert` tag. Also `Cheasy` next to `Cheesy`, and `Haloween` next to `Halloween`.
- 82 distinct tag strings (81 ignoring case). [Observed]

### Tag counts for meal-type words

Counted across all 793 meals, one count per meal [Observed]:

| Tag | Meals | Their categories | Outside the matching category |
| --- | ---: | --- | --- |
| `Breakfast` | 14 | Breakfast 5, Dessert 4, Seafood 2, Vegetarian 1, Pasta 1, Pork 1 | **9** |
| `Brunch` | 5 | Breakfast 3, Dessert 1, Vegetarian 1 | 2 |
| `Snack` | 13 | Dessert 9, Beef 2, Lamb 1, Breakfast 1 | (no Snack category) |
| `Desert` | 22 | Dessert 22 | 0 |
| `Pudding` | 14 | Dessert 14 | 0 |
| `SideDish` | 7 | Side 4, Vegetarian 1, Beef 1, Pork 1 | **3** |
| `MainMeal` | 6 | Beef 4, Pork 2 | (no Main category) |
| `Treat` | 11 | Dessert 10, Side 1 | |
| `Sweet` | 11 | Dessert 9, Pork 1, Lamb 1 | |
| `Vegan` | 3 | Vegan 3 | 0 |
| `Vegetarian` | 9 | Vegetarian 9 | 0 |
| `Starter`, `Side`, `Dessert`, `Lunch`, `Dinner` | 0 | | |

Other common tags, for context: `Soup` 26, `Baking` 21, `Meat` 19, `Pie` 17, `Cake` 16, `Curry` 10, `Pasta` 10. [Observed]

### What the tags catch that categories miss

- **Breakfast.** The 9 `Breakfast`-tagged meals outside the Breakfast category are [Observed]:
  - Dessert: `52854` Pancakes, `52855` Banana Pancakes, `52858` New York cheesecake, `52958` Peanut Butter Cookies.
  - Seafood: `52773` Honey Teriyaki Salmon, `52802` Fish pie.
  - Vegetarian: `52963` Shakshuka. Pasta: `52982` Spaghetti alla Carbonara. Pork: `52980` Stamppot.
  - Some fit (pancakes, shakshuka). Several look like noise (cheesecake, cookies, fish pie, teriyaki salmon). The tag is not a clean signal.
  - `Brunch` adds `52792` Bread and Butter Pudding (Dessert) and the same Shakshuka.
- **Snack.** The only snack signal in the data is this tag (13 meals). Nine are Dessert bakes and sweets (brownies, fudge, flapjack, Nanaimo bars, Eccles cakes, Timbits). The rest are `52938` Jamaican Beef Patties, `52927` Montreal Smoked Meat, `52769` Kapsalon (Lamb) and `52967` Home-made Mandazi (Breakfast). [Observed]
- **Side.** `SideDish` adds 3 meals outside Side: `52885` Bubble & Squeak (Pork), `52941` Red Peas Soup (Beef), `52908` Ratatouille (Vegetarian). [Observed]
- **Dessert.** `Desert` and `Pudding` add nothing: every tagged meal is already in Dessert. The one known dessert outside Dessert, `52794` Vegan Chocolate Cake, is tagged `Vegan,Chocolate,Cake`, not `Desert`. [Observed]
- Because no meal after `53221` is tagged, tags can never catch anything in the newest 45% of the set. [Observed]

---

## 6. Draft mapping (input for issue #6, not decided)

**[Design] Everything in this section is a starting point for the grilling ticket (#6). None of it is decided.**

| Meal type | Draft rule | Size | Known gaps and noise |
| --- | --- | ---: | --- |
| **breakfast** | Category Breakfast, plus meals tagged `Breakfast` or `Brunch` (maybe only those from Dessert and Vegetarian) | 19 (up to ~29 with tags) | Small pool. Shakshuka, omelettes and pancakes are scattered across Vegetarian, Miscellaneous, Dessert and Pork. Some tagged meals (fish pie, cookies) are odd breakfasts. |
| **main meal** | Categories Beef, Chicken, Goat, Lamb, Pork, Seafood, Pasta, Vegetarian, Vegan (except `52794`), Miscellaneous | 507 | Vegetarian and Miscellaneous include salads, soups, dips, sauces and breakfast dishes. Protein categories include some soups and salads. Red onion pickle, achiote oil and pumpkin jam would show as mains. |
| **dessert** | Category Dessert, plus `52794` Vegan Chocolate Cake by ID | 169 | Dessert includes pancakes and waffles, which some users would call breakfast. |
| **side** | Category Side, plus meals tagged `SideDish` | 87 | Side includes 6 soups and some snack-like or main-sized items. |
| **snack** | No category. Options: (a) meals tagged `Snack` (13), (b) Starter (14), (c) a hand-picked list from Side, Starter and Dessert | 13–30 | Weakest type. The tag covers only old meals and is mostly sweets. |

Points the grilling might weigh [Design]:

- **Smallest pools.** Breakfast (19–29) and snack (13–30) are small. Combined with a hard filter and a fridge list, they may often return no recipe. The app may need a "no breakfast matches your fridge" fallback.
- **Starter has no home.** It could join side, snack or main meal. Its soups read as light mains; Paracuca reads as a snack.
- **Exclusion lists.** A short hand-kept list of non-meals (oils, sauces, pickles, jams) could keep them out of every meal type.
- **Hand-curated overrides.** Because each meal has exactly one category and tags stop at `53221`, a small ID-based override list (like the Vegan Chocolate Cake line) may beat trying to infer meal type from tags or names. It would need upkeep as meals are added.
- **Do not reuse Vegan or Vegetarian as a diet filter** without checking ingredients (section 3, and the agent guide rule).

---

## Open questions

1. **Breakfast scope.** Should breakfast include the scattered shakshuka, omelette and pancake meals from Vegetarian, Miscellaneous and Dessert? If yes, by ID list, by name keywords, or by tag? [For #6]
2. **Snack source.** Which of the three snack options in section 6 do we want, or should snack be dropped or merged with side for the demo? [For #6]
3. **Where does Starter go?** Side, snack, main meal, or its own bucket? [For #6]
4. **Pancakes and waffles.** They are filed as Dessert. Should they also count as breakfast? [For #6]
5. **Will tags come back?** No meal after `53221` is tagged. We do not know whether the maintainers stopped tagging on purpose. [Unresolved; ask thedatadb@gmail.com if it matters]
6. **Is "Vegetarian" meant as a diet label?** 14 meals in it use meat, fish, lard or chicken stock. Is that a data error or a looser meaning? It matters only if the app ever offers a diet filter. [Unresolved]
7. **Small pools under a hard filter.** How often will breakfast or snack, plus a real fridge list, return nothing? This needs a test with sample fridges once matching exists. [For #6 or a later ticket]
