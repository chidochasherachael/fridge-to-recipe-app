# Fridge photo input: research for Fridge-to-Recipe

- **Fetched / tested:** 2026-12-02. Every page below was fetched on that date. TheMealDB calls were made with `curl` and test key `1`.
- **Question:** how should we use Claude's vision (Messages API image input) to turn a photo of a fridge or pantry into a normalized ingredient list that matches TheMealDB's ingredient names (`list.php?i=list`)? This answers open question 10 in `themealdb-api.md`: TheMealDB has no image endpoint, so the photo has to become an ingredient list before matching.
- **Sources:** primary only: Anthropic's own docs, policy pages and terms, plus TheMealDB's own pages and live API. No blogs or wrappers.
- **Claude API: token counts only.** On 2026-12-03 we measured token counts with `/v1/messages/count_tokens`, which is free (section 4). Section 8 then tested the scan prompt on 11 of our own photos with billed calls. Our arithmetic, token counts and TheMealDB checks are marked [Tested].
- **Feedback round 1 (team, 2026-12-03), applied below:**
  1. Version one is simple: **one photo plus the typed list**, not up to 3 photos. More photos can come later.
  2. Recommend **one model for the demo** and say why (section 1e).
  3. Define the **exact format of the ingredient list** the agent receives from the photo step (section 7).
- **Legend:**
  - **[Docs: X]** = stated on the official page X (URL in the table below).
  - **[Tested]** = we ran it on 2026-12-02: a live TheMealDB call, or Anthropic's published resize code run locally. Results may change and are not a documented guarantee.
  - **[Design]** = our own decision or estimate for this app. It is not an API fact.
  - **Unverified** = we could not confirm it from a primary source. It is listed under Open questions.

Sources used:

| Short name | URL |
| --- | --- |
| Vision | https://platform.claude.com/docs/en/build-with-claude/vision |
| Coordinates | https://platform.claude.com/docs/en/build-with-claude/vision-coordinates |
| Models | https://platform.claude.com/docs/en/about-claude/models/overview |
| Haiku 5.5 | https://platform.claude.com/docs/en/models/haiku-5-5/overview |
| Pricing | https://platform.claude.com/docs/en/about-claude/pricing |
| Structured outputs | https://platform.claude.com/docs/en/build-with-claude/structured-outputs |
| Files API | https://platform.claude.com/docs/en/build-with-claude/files |
| Data retention | https://platform.claude.com/docs/en/manage-claude/api-and-data-retention |
| Authentication | https://platform.claude.com/docs/en/manage-claude/authentication |
| Privacy article (commercial retention, updated 2026-07-01) | https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data |
| Commercial Terms (effective 2025-06-17) | https://www.anthropic.com/legal/commercial-terms |
| TheMealDB ingredient list | https://www.themealdb.com/api/json/v1/1/list.php?i=list |
| TheMealDB agent guide | https://www.themealdb.com/AGENTS.md |

---

## Summary of recommendations [Design]

1. **Version one: one photo plus the typed list.** One vision call per scan, with one photo as a base64 `image` block. The user can also type items, and both feed the same review list. **Demo model: `claude-sonnet-5-5`**, kept as a config value (section 1e).
2. **Resize and re-encode on the device first.** Convert HEIC to JPEG, apply the EXIF rotation, strip all metadata, and resize to the model's limit (2212x1659 for a 4:3 photo). The token cost is the same as letting the server resize, but the upload is smaller and no location data leaves the phone (sections 1, 6).
3. **Structured output** via `output_config.format` (JSON schema). Each item has `seen_as`, `catalogue_name`, `quantity_guess`, `confidence` and `visible_evidence`, plus a separate `unidentified` list for things like opaque containers (section 3).
4. **Mapping:** put the 992 catalogue names in the system prompt so Claude can pick an exact name (it handles synonyms such as "courgette" → `Courgettes`). Then **validate every name locally** against the catalogue with the normalizer from `themealdb-api.md` §4. Do not use a 992-value enum (section 3c).
5. **Always confirm before searching.** Show a review list where high and medium confidence items are ticked, low ones are unticked, and unidentified things become questions. The user can edit and add items. Only the confirmed list goes to the recipe agent (section 5), in the format in section 7.
6. **Cost** is estimated at about $0.04 per scan on Sonnet 5.5 for a full-size photo, about $0.08 on Opus 5.5 and about $0.002 on Haiku 5.5 (section 4). Measured on our own smaller photos with the catalogue cached: $0.004–0.011 per scan, thinking included (section 8e).
7. **Privacy:** don't use the Files API or URL sources, don't store photos, call Claude from a back end and not the browser, and add a short "what happens to your photo" note to the setup guide (section 6).
8. **Pre-demo test passed** on 11 of our own photos with prompt v2. Hard items were flagged for the user, not guessed. General names like `Beef` are settled on the review screen (section 8).

---

## 1. Image input

### 1a. Ways to send an image

Images go in `image` content blocks with one of three source types [Docs: Vision]:

| Source | Shape | Fit for us |
| --- | --- | --- |
| `base64` | `{"type":"base64","media_type":"image/jpeg","data":"..."}` | **Use this.** The photo goes straight from our back end to Anthropic, with no extra copy stored anywhere. [Design] |
| `url` | `{"type":"url","url":"https://..."}` | **Avoid.** The photo would have to sit at a public URL that Anthropic can fetch, which means hosting users' fridge photos. [Design] |
| `file` (Files API) | `{"type":"file","file_id":"file_..."}` | **Avoid.** Files "persist until you delete them ... or they reach their `expires_at`" [Docs: Files API]. The Files API is "Not eligible" for zero data retention [Docs: Files API; Data retention]. Files are "accessible to your entire workspace", and the docs say "Never accept `file_id` values from end users" [Docs: Files API]. The Files API is meant for images you reuse across turns [Docs: Vision], and our scan is a single call. |

- Only base64 works on Amazon Bedrock and on Google Cloud (Google managed) [Docs: Vision]. Using base64 also keeps the app portable. [Design]
- The Files API needs no beta header any more, and its operations are free [Docs: Files API]. This matters only if we change our minds.

### 1b. Formats and limits [Docs: Vision unless marked]

- **Formats:** JPEG, PNG, GIF and WebP (`image/jpeg`, `image/png`, `image/gif`, `image/webp`). "Animations are unsupported, and only the first frame is used."
  - **HEIC (the iPhone default) is not on the list.** [Docs: Vision] **[Design]** Convert it to JPEG on the device or in the back end before sending.
- **Size per image:** 10 MB base64-encoded on the Claude API (5 MB on Bedrock). Base64 makes a file about one third larger, so a 10 MB encoded limit is about 7.5 MB of raw JPEG. [Design: arithmetic] Resizing first (section 1c) keeps us far below the limit.
- **Request size:** 128 MB on the first-party API.
- **Dimensions:** at most 8000x8000 px per image.
  - If a request has **more than 20 images**, a stricter per-image limit applies, and images over it are rejected. To stay safe, keep each side at 3,000 px or less, or send 20 images or fewer. Version one sends 1, so this does not affect us.
- **Images per request:** 600 on the API for models with a 1M context window, and 100 for models with 200k. All three 5.5 models have a 1M context window [Docs: Models], so the cap is 600, far above what we need.
- **Several images in one request:** "Claude analyzes them jointly." The docs advise introducing each with a short text label (`Image 1:`, `Image 2:` ...). Version one sends one photo, so this matters only if we add more photos later.
- **Order:** "Claude works best when images come before text." Put the photos first and the instructions after them.
- **Metadata:** "Claude does not parse or receive any metadata from images passed to it." Claude ignores EXIF, but the bytes still reach Anthropic's servers. See section 6 for why we strip it anyway.
- **Orientation:** the coordinates page lists "orientation correction" as one of the steps the API always performs [Docs: Coordinates]. It does not say whether this means EXIF orientation. **[Design]** Because we strip EXIF, rotate the pixels ourselves first. Accuracy drops on "rotated" images (section 2).

### 1c. How images are resized and charged [Docs: Vision; Coordinates]

- **Images are measured in 28x28 px patches ("visual tokens"):** `tokens = ⌈width / 28⌉ × ⌈height / 28⌉`. This replaces the older `width × height / 750` rule of thumb. Do not use the old formula.
- **Each model belongs to a resolution tier:**

  | Tier | Models | Max long edge | Max visual tokens |
  | --- | --- | --- | --- |
  | High-resolution | "Claude 4.7 and later models" | 2,576 px | 4,784 |
  | Standard | All other models | 1,568 px | 1,568 |

  - Opus 5.5 is named as high-resolution in the Vision page's own cost example. Sonnet 5.5 and Haiku 5.5 fall under "4.7 and later" by version number, but the docs don't name them. [Docs: Vision; Haiku 5.5]
  - **[Tested 2026-12-03] All three 5.5 models are on the high-resolution tier.** A 2212x1659 JPEG counted 4,743 tokens on Haiku 5.5, Sonnet 5.5 and Opus 5.5 with `count_tokens`: the formula's 4,740 plus a few tokens of wrapping. The standard tier would have given about 1,564.
- **Downscaling rule:** Claude picks "the largest aspect-preserving size that satisfies both" the edge limit and the token limit, then pads to a multiple of 28 px. "For nearly all photos ... the visual token limit is what determines the final size." [Docs: Coordinates]
- **[Tested]** We ran Anthropic's published Python `resized_size()` reference code locally. It reproduced the docs' table: 1920x1080 → 2,691 tokens on high-res, 3840x2160 → 2576x1449 = 4,784. For phone photos:

  | Photo | High-res tier: sent as | Tokens | Standard tier: sent as | Tokens |
  | --- | --- | --- | --- | --- |
  | 4032x3024 (12 MP phone, 4:3) | 2212x1659 | **4,740** | 1270x952 | 1,564 |
  | 3024x4032 (same, portrait) | 1659x2212 | 4,740 | 952x1270 | 1,564 |
  | 2048x1536 (pre-resized) | not resized | 4,070 | 1270x952 | 1,564 |
  | 1600x1200 (pre-resized) | not resized | 2,494 | 1270x952 | 1,564 |

- **Avoid resizing twice.** The docs advise resizing yourself "to minimize latency" and warn that heavy or repeated JPEG compression "can make text difficult to read". **[Design]** Resize once on the device to the tier limit (2212x1659 for 4:3) at a good JPEG quality, and let the server do nothing. This costs the same tokens as a full-size upload, the upload is several times smaller, and the re-encode removes EXIF.
- `transformations: {"oversized_image": "error"}` makes the API reject an image instead of downscaling it [Docs: Coordinates]. We don't need it, because we don't use coordinates.

### 1d. Current models [Docs: Models; Pricing; Haiku 5.5]

| | Opus 5.5 | Sonnet 5.5 | Haiku 5.5 |
| --- | --- | --- | --- |
| API ID | `claude-opus-5-5` | `claude-sonnet-5-5` | `claude-haiku-5-5` |
| Described as | "For long-running agentic coding and knowledge work" | "The best combination of speed and intelligence" | "For high-volume, latency-sensitive tasks such as classification, extraction, and routing" |
| Latency | Moderate | Fast | Fastest |
| Input / output per MTok | $4 / $20 | $2 / $10 | $0.10 / $0.50 (prompts ≤100k tokens) |
| Thinking | Adaptive (always on) | Adaptive (cannot be disabled, per the Models API note) | Adaptive |
| Default effort | `medium` | `high` | `medium` |
| Vision | Yes. "All current models support text and image input" | Yes | Yes ("Text and images → text") |

- The Models page says: "If you're unsure which model to use, start with Claude Opus 5.5 for most workloads." [Docs: Models]
- **No Anthropic page we read compares vision accuracy between these three models.** Unverified.

### 1e. Model for the demo: `claude-sonnet-5-5` [Design]

**Use Claude Sonnet 5.5 for the demo on 12/8.** The reasons:

1. **A wrong list is the worst thing that can happen in a demo.** If the scan misses the eggs or invents a lemon in front of the class, the recipe step after it looks wrong too. A fridge photo is not plain extraction: items hide behind each other, labels are half visible, and things look alike. Anthropic describes Sonnet as "the best combination of speed and intelligence" and Haiku as being for "high-volume, latency-sensitive tasks". A demo is a handful of scans, not high volume. [Docs: Models]
2. **It is fast enough to show live.** The docs rate Sonnet's latency "Fast" and Opus's "Moderate". The scan is the step the audience watches. [Docs: Models]
3. **The cost doesn't matter at demo scale.** About $0.04 a scan (section 4c), so 50 practice and demo scans cost about $2, well inside the $5 minimum credit. Opus would be about $0.08 a scan, and Haiku about $0.002.
4. **It sees the photo at full detail.** We measured Sonnet 5.5 on the high-resolution tier (section 1c), so small label text survives as well as it can.

Why not the other two:

- **Not Haiku 5.5 for the demo.** It is about 20x cheaper and sees at the same resolution, but no Anthropic page compares vision accuracy between the models, and we have no test results yet. Cheapness doesn't help a demo. Haiku is the first thing to try **after** the demo, for the public version, where each user pays per scan.
- **Not Opus 5.5.** Double Sonnet's price and slower, for a gain on this task that nobody has measured. Move up to it only if Sonnet clearly misses items in our own test photos.

Settings and checks for the demo:

- Keep the model a config value (`VISION_MODEL=claude-sonnet-5-5`), as with the TheMealDB key, so switching to Haiku later is a one-line change.
- Sonnet 5.5 thinks by default and its default effort is `high`. Try `output_config.effort: "medium"` and `"low"` on our practice photos. If the list is just as good, use the lower one, because the scan is faster and cheaper. [Design: not measured yet]
- Check `stop_reason` before parsing: a `refusal` or `max_tokens` stop does not follow the schema (section 3a).
- Before the demo, run the exact prompt on 5 to 10 photos of our own fridges and check the lists by hand. That is the minimum test. The full comparison with Haiku (about 20 photos with answer lists, scoring items found, missed and invented) can wait until after the demo.

---

## 2. Accuracy limits and what they mean for a fridge

### 2a. What Anthropic documents [Docs: Vision, "Limitations" and "Image quality guidance"]

- **Accuracy:** "Claude might hallucinate or make mistakes when interpreting low-quality, rotated, or very small images under 200 pixels."
- **Counting:** "Claude can give approximate counts of objects in an image but might not always be precisely accurate, especially with large numbers of small objects."
- **Spatial reasoning:** "coordinate and localization outputs are approximate."
- **Text:** "If the image contains important text, make sure it's legible and not too small." Resizing "might ... make text less legible".
- **People:** "Claude cannot be used to name people in images and refuses to do so."
- **General:** "Always carefully review and verify Claude's image interpretations ... Do not use Claude for tasks requiring perfect precision ... without human oversight."
- The docs say nothing specific about occluded (hidden) objects or opaque containers. The points below are our reading of the general limits.

### 2b. What that means in a fridge [Design]

| Fridge problem | Why it goes wrong | Mitigation |
| --- | --- | --- |
| **Opaque containers and leftovers** (tubs, foil, takeaway boxes) | The contents can't be seen. Anything Claude says about them is a guess. | The prompt forbids guessing contents. These go in `unidentified` ("blue tub, middle shelf"), and the review screen asks the user what is inside. |
| **Items behind other items** | Not visible, so not detected. | Version one takes one photo. The review screen's "Anything I missed?" box is the fix: the user types what the photo couldn't show. |
| **Door shelves and crisper drawers** | Out of frame in a front-on shot. | Same: the user types them. A capture hint: "Open the fridge fully and step back so all the shelves are in frame." Several photos per scan can come in a later version. |
| **Labels** (milk vs buttermilk, cheddar vs mozzarella, "natural yogurt" vs "Greek") | Small text gets lost when the image is downscaled. | Send at the tier limit, not smaller. Each item carries `visible_evidence` ("label reads 'Greek style'"). The user can retake a close-up. |
| **Quantities** ("6 eggs", "half a bottle") | Counting is documented as approximate. | Quantity is a display-only guess. Matching is presence-only, and TheMealDB's agent guide says "Do not invent missing quantities" [Docs: TheMealDB agent guide]. Never feed photo quantities into recipe measures. |
| **Lookalikes** (spring onion vs leek, lime vs unripe lemon, cream vs milk carton) | Visual confusion. | Use `confidence: low`. Low items are unticked by default (section 5). |
| **Non-food** (medicine, film, cosmetics) | Should not become ingredients. | The prompt says to list food and drink only. |
| **Dark, blurred or angled shots** | Documented accuracy loss. | Fix rotation on the device. Show "Photo looks dark or blurry, retake?" if Claude returns very few items. |
| **People or documents in frame** | Privacy issue (section 6). Claude will not identify people anyway. | The capture hint says "Point at the fridge only". |

---

## 3. Structured output

### 3a. Which mechanism [Docs: Structured outputs]

- Structured outputs "constrain Claude's responses to follow a specific schema". There are two forms:
  - **JSON outputs:** `output_config.format` with `type: "json_schema"`.
  - **Strict tool use:** `strict: true` on a tool definition.
- The feature is stable on every model with no beta header. The old `output_format` parameter is deprecated.
- **[Design] Use JSON outputs, not a tool.** The scan step wants one JSON answer and has nothing to call. A tool would add a tool-use loop and its system-prompt overhead (286 tokens on the 5.5 models [Docs: Pricing]) for no gain. The later recipe-search agent can still use tools.
- Schema rules that shape our design:
  - `additionalProperties` "must be set to `false`".
  - `minimum`/`maximum` are not supported, so `confidence` is an enum, not a number from 0 to 1.
  - At most 24 optional parameters and 16 union-typed parameters per request, so every field is required, and only `catalogue_name` is nullable.
  - Enum casing is "not guaranteed", so compare enum values case-insensitively.
  - Responses can still break the schema on `stop_reason: "refusal"` or `"max_tokens"`, so check `stop_reason` before parsing.
- **Watch how `visible_evidence` is worded.** The docs warn: "A property that asks for the model's thinking or step-by-step reasoning might lead to a `reasoning_extraction` refusal. Ask for a short explanation instead." [Docs: Structured outputs] So `visible_evidence` asks for **what is visible**, not for reasoning.

### 3b. Example request [Design, built on the documented shapes]

```json
{
  "model": "claude-sonnet-5-5",
  "max_tokens": 4096,
  "system": [
    {"type": "text", "text": "<SYSTEM PROMPT below>"},
    {"type": "text", "text": "INGREDIENT CATALOGUE (one name per line):\nChicken\nSalmon\nBeef\n... all 992 names ..."}
  ],
  "messages": [{
    "role": "user",
    "content": [
      {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "<...>"}},
      {"type": "text", "text": "List the food and drink you can see in this photo."}
    ]
  }],
  "output_config": {
    "format": {
      "type": "json_schema",
      "schema": {
        "type": "object",
        "properties": {
          "items": {
            "type": "array",
            "items": {
              "type": "object",
              "properties": {
                "seen_as":          {"type": "string", "description": "Plain grocery name of what you see, e.g. 'red bell pepper', 'Greek yogurt'"},
                "catalogue_name":   {"type": ["string", "null"], "description": "Exact name copied from INGREDIENT CATALOGUE that this item is, or null if none fits"},
                "quantity_guess":   {"type": "string", "description": "Rough amount, e.g. 'about 6', 'half a bottle', 'unknown'"},
                "confidence":       {"type": "string", "enum": ["high", "medium", "low"]},
                "visible_evidence": {"type": "string", "description": "Short description of what is visible, e.g. 'white carton, label reads Semi-Skimmed Milk'"}
              },
              "required": ["seen_as", "catalogue_name", "quantity_guess", "confidence", "visible_evidence"],
              "additionalProperties": false
            }
          },
          "unidentified": {
            "type": "array",
            "items": {
              "type": "object",
              "properties": {
                "description": {"type": "string", "description": "What it looks like and where, e.g. 'blue plastic tub, lid on, middle shelf'"}
              },
              "required": ["description"],
              "additionalProperties": false
            }
          }
        },
        "required": ["items", "unidentified"],
        "additionalProperties": false
      }
    }
  }
}
```

The schema has 0 optional parameters and 1 union-typed parameter, well within the documented 24 and 16. [Design: counted against Docs: Structured outputs] There are no `photo` or `location` fields: version one sends one photo, and nothing after the review screen uses where an item sat.

**System prompt** [Design]:

```text
You read a photo of a fridge, freezer or food cupboard and list the food and drink in it,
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
  Never write a name that is not in the catalogue.
```

This is prompt **v2**, after the pre-demo test (section 8). It added the "Each thing appears once" rule and the "most specific name" examples. The examples are deliberately not items from our test photos, so the prompt isn't tuned to the test set.

### 3c. Mapping onto TheMealDB names: options

**[Tested]** We downloaded the catalogue on 2026-12-02. `list.php?i=list` returned 992 records (598,074 bytes). The names alone are 13,060 characters and are all unique ignoring case. We then checked 80 everyday fridge words against it (exact, case-insensitive):

- **Found:** Milk, Eggs, Egg, Cheddar Cheese, Butter, Greek Yogurt, Yogurt, Carrots, Red Pepper, Lettuce, Ham, Chicken Breast, Spinach, Broccoli, Tomatoes, Cherry Tomatoes, Spring Onions, Scallions, Onion(s), Tomato Ketchup, Mayonnaise, Lemon(s), Bacon, Sausages, Minced Beef, Ground Beef, Tofu, Double Cream, Sour Cream, Parmesan, Mozzarella, Feta, Hummus, Zucchini, Mushrooms, Potatoes, Avocado, Coriander, Cilantro, Frozen Peas, Sweetcorn, and others.
- **Not found under the word a person (or Claude) would naturally use:**
  - `carrot` (only `Carrots`), `potato` (only `Potatoes`, `Russet Potato`, ...), `mushroom` (only `Mushrooms`), `apple` (only `Apples`, `Cooking Apples`, ...), `courgette` (only `Courgettes`). The catalogue has **only the plural** of these words.
  - `bell pepper` (the catalogue uses `Red Pepper` / `Green Pepper` / `Yellow Pepper` / `Mixed peppers`), `ketchup` (only `Tomato Ketchup`), `natural yogurt` (catalogue spells it `Natural Yoghurt`), `beef mince`, `corn`, `cooked rice`.
  - `pesto` and `leftovers` are not in the catalogue at all.

So exact matching on Claude's natural wording would miss common items. The normalizer in `themealdb-api.md` §4 helps only partly: it strips a trailing `s`/`es` when the result is in the catalogue, but it never *adds* one (`carrot` → `Carrots`), and it cannot do synonyms (`bell pepper` → `Red Pepper`).

| Option | Pros | Cons |
| --- | --- | --- |
| **A. Free names, match locally afterwards** | Deterministic and testable. Same code path as typed input. Smallest prompt. | Misses synonyms and singular/plural gaps unless we build a big alias map by hand (the tested list above). [Tested] |
| **B. Catalogue as a JSON `enum` on `catalogue_name`** | Output is forced into the vocabulary. | 992 values. The docs give no documented enum-size limit, but warn of "internal limits on the compiled grammar size" and a 180 s compile timeout (**unverified whether 992 enums fit**). Casing still not guaranteed. Forces a pick even when wrong, so we need a null escape hatch. |
| **C. Catalogue as plain text in the prompt, Claude picks, we validate locally** | Claude handles synonyms, spelling (`Yoghurt`), plurals and specificity. Local validation means nothing outside the catalogue gets through. Keeps `seen_as` for display. | 8,000 extra input tokens per call (measured, section 4c): more than the photo itself. The model may still pick a near miss. |

**Recommendation: C, with A as the safety net.** [Design]

1. Send the catalogue in the system prompt as one name per line, and ask for `catalogue_name` (section 3b).
2. In code, accept `catalogue_name` only if it matches a catalogue entry case-insensitively after trimming. Otherwise treat it as null.
3. For null or rejected items, run `seen_as` through the `themealdb-api.md` §4 normalizer, extended with:
   - also trying `+s` / `+es` (`carrot` → `Carrots`);
   - a small alias map for the gaps we found (`bell pepper` → `Red Pepper`, `ketchup` → `Tomato Ketchup`, `courgette` → `Courgettes`, `corn` → `Sweetcorn`).
4. Anything still unmatched shows on the review screen as "No recipes use this name. Pick the closest:", with type-ahead over the catalogue (the same widget as custom staples in `themealdb-api.md` §4).
5. Keep both names. Show the user `seen_as` ("red bell pepper"). Send the recipe matcher `catalogue_name` (`Red Pepper`).
6. Pin the catalogue text so the system prompt stays byte-identical between calls. Then prompt caching can apply when one user scans several times in a session (Haiku 5.5's minimum cacheable prompt is 512 tokens [Docs: Haiku 5.5]). Don't rely on caching for cost: for a single scan it is a 1.25x write with no read [Docs: Pricing].

This mapping only picks *names*. Ranking and missing-ingredient logic stay exactly as designed in `themealdb-api.md` §4–5.

---

## 4. Cost per photo

### 4a. Prices [Docs: Pricing]

| Model | Input | Output | Batch (50% off) |
| --- | --- | --- | --- |
| Opus 5.5 | $4 / MTok | $20 / MTok | $2 / $10 |
| Sonnet 5.5 | $2 / MTok | $10 / MTok | $1 / $5 |
| Haiku 5.5 (prompt ≤100k tokens) | $0.10 / MTok | $0.50 / MTok | $0.05 / $0.25 |

- Images are billed as ordinary input tokens: "multiply the token count by the per-token price of the model". The docs' example: at Opus 5.5's $4/MTok, a 1000x1000 image is "about $5.18 USD per thousand". [Docs: Vision] Checked: 1,296 × $4 / 1,000,000 × 1000 = $5.18. [Tested: arithmetic]
- Batch is no use here, because the user is waiting. It also isn't ZDR-eligible [Docs: Data retention].
- `inference_geo: "us"` adds 1.1x [Docs: Pricing]. We don't need it.

### 4b. Image alone, one 12 MP phone photo (4032x3024)

- **Size sent:** on the high-res tier the photo becomes 2212x1659 = ⌈2212/28⌉ × ⌈1659/28⌉ = 79 × 60 = **4,740 tokens**. [Tested with the docs' reference code]

| Model | Arithmetic | Cost per photo |
| --- | --- | --- |
| Opus 5.5 | 4,740 × $4 / 1,000,000 | **$0.0190** |
| Sonnet 5.5 | 4,740 × $2 / 1,000,000 | **$0.0095** |
| Haiku 5.5 | 4,740 × $0.10 / 1,000,000 | **$0.00047** |

- **Cheaper option: pre-resize to 1600x1200.** That is 58 × 43 = 2,494 tokens: Opus $0.0100, Sonnet $0.0050, Haiku $0.00025. It roughly halves the image cost but makes labels harder to read. Only adopt it if the test set shows no accuracy loss. [Design]

### 4c. A whole scan request [Design: estimate]

Version one sends one photo per scan. Inputs:
- **Photo:** 4,743 tokens for a 12 MP photo resized to 2212x1659. [Tested: `count_tokens`, 2026-12-03, same on all three models]
- **Catalogue:** the 992 names, one per line (13,102 characters on 2026-12-03), are **8,000 tokens** on all three models. [Tested: `count_tokens`, 2026-12-03] Our earlier estimate of about 4,000 was half the real figure.
- **Prompt text** (system prompt + instruction): about 600 tokens. Still our estimate.
- **Output:** about 25 items × about 50 tokens ≈ 1,250, rounded up to 1,500. This does **not** include thinking tokens. Opus 5.5's thinking is "always on" and Sonnet 5.5's can't be disabled [Docs: Models]. Read `usage.output_tokens` from real responses.

**One scan** = 4,743 + 8,000 + 600 = **13,343 input tokens**, plus 1,500 output tokens.

| Model | Input | Output | **Total per scan** |
| --- | --- | --- | --- |
| Opus 5.5 | 13,343 × $4/M = $0.0534 | 1,500 × $20/M = $0.0300 | **≈ $0.083** |
| **Sonnet 5.5 (demo)** | 13,343 × $2/M = $0.0267 | 1,500 × $10/M = $0.0150 | **≈ $0.042** |
| Haiku 5.5 | 13,343 × $0.10/M = $0.0013 | 1,500 × $0.50/M = $0.00075 | **≈ $0.0021** |

**Takeaways:**
- On Sonnet a scan costs about 4 cents before thinking tokens. The Claude API has no free tier, and the minimum credit purchase is $5 [Docs: Pricing]: about 120 Sonnet scans, or about 2,400 on Haiku. The setup guide should say this.
- **The catalogue is the biggest input, bigger than the photo.** If cost matters later, there are two levers. Prompt caching makes repeat scans read those 8,000 tokens at the cache price (section 3c, point 6). Or drop the catalogue and match names locally only (option A in section 3c). Neither is needed for the demo.
- Keep `visible_evidence` short and ask for no prose, because output tokens cost 5x input.
- A typed-only list makes no vision call, so it costs nothing at this step.

---

## 5. Confirmation step (UX) [Design]

Never send the raw vision output straight to recipe search. The vision docs themselves say to "review and verify" [Docs: Vision]. Flow:

1. **Input, version one:** one photo, a typed list, or both. The screen has a "Take a photo" button and a text box ("Or type what you have"). Hint text: "Open the fridge fully, step back, and point at the food only." Typed items go through the same normalizer and picker as photo items and join the same review list.
2. **Review list** ("Here's what I found"). One row per item:
   - a tick box;
   - the `seen_as` name, editable;
   - a small TheMealDB thumbnail for the matched name, so the user can spot wrong matches (`https://www.themealdb.com/images/ingredients/<Name>.png/small`; `Red%20Pepper`, `Natural%20Yoghurt` and `Courgettes` all returned 200 `image/png` [Tested]);
   - the quantity guess in grey;
   - `visible_evidence` in a tooltip or expander ("Why?").
3. **Defaults:**
   - `high` and `medium` items: ticked.
   - `low` items: **unticked**, in a "Not sure about these" group, so a wrong guess costs one tap to add instead of a bad recipe.
   - Items with no catalogue match: shown with a "Pick closest name" picker. They are not searchable until the user picks one.
   - **Items matched to a general name** (`Beef`, `Chicken`, `Pork`, `Lamb`, `Fish`, `Vegetables`, `Bread`): shown with a "Which kind?" picker listing the catalogue's more specific names for it (for `Beef`: Ground Beef, Minced Beef, Beef Brisket, Beef Shoulder, ...), with Claude's own words beside it ("frozen beef burgers"). The user can pick one or keep the general name. The prompt alone did not keep these specific (section 8c).
4. **Unidentified containers:** each becomes a question row ("Blue tub on the middle shelf: what's in it?"), with a text box and a "Skip" option. Answers go through the same normalizer and picker.
5. **Add more:** a free-text "Anything I missed?" box with type-ahead over the catalogue. This is the same component as typed input mode.
6. **Pantry staples stay separate:** the ticked staples (`themealdb-api.md` §4) come from the user's settings, not from this list. A photo showing salt does not change the pantry settings.
7. **Search with the confirmed list only.** Pressing "Find recipes" builds the hand-off list in section 7 and passes it to the recipe agent. No quantities, confidence or evidence go with it (section 2b).
8. **Learn later (optional):** count how often each confidence level gets unticked or edited. Use that to tune the defaults, the same way `themealdb-api.md` open question 7 plans for staples.

---

## 6. Privacy and data handling

### 6a. What Anthropic says

- **Training:**
  - "Anthropic may not train models on Customer Content from Services." [Docs: Commercial Terms, section B]
  - Vision FAQ: "Anthropic does not use uploaded images to train models." [Docs: Vision]
  - "Retained data is never used for model training without your express permission." [Docs: Data retention]
- **Retention, standard API:**
  - "For Anthropic API users, we automatically delete inputs and outputs on our backend within 30 days of receipt or generation." [Docs: Privacy article]
  - The data retention page also says: "Conversation content (your prompts and Claude's outputs) is not retained by default; the exception is Covered Models, which require 30-day retention" (Covered Models = the Fable/Mythos models, which we don't use). [Docs: Data retention] The two statements are worded differently. See Open questions.
- **Exceptions to deletion:**
  - "Files API" (kept until you delete it or it expires);
  - an agreed zero-data-retention arrangement;
  - Usage Policy enforcement, where flagged content may be kept "up to 2 years";
  - "compliance with the law".

  [Docs: Privacy article; Data retention]
- **Deleting an inline image:** "Can I delete images I've uploaded? No." The docs point to the retention policy instead. Only Files API uploads can be deleted. [Docs: Vision]
- **Zero data retention** must be arranged with Anthropic sales, per organization [Docs: Data retention]. That is not realistic for a student project or for each user's own key.
- **Structured outputs** cache "only the JSON schema ... for up to 24 hours", not prompts or outputs [Docs: Structured outputs; Data retention]. Our schema is static and holds no user data.
- **Metadata:** Claude does not read image metadata [Docs: Vision]. But the bytes we send are what gets processed and retained, so EXIF GPS would still travel with the photo unless we strip it. [Design]
- **Browser calls:**
  - "Call the Claude API from your own back end, not from code that runs in your users' browsers. Anyone who uses a webpage can read a credential in that page's code."
  - A direct browser call needs the `anthropic-dangerous-direct-browser-access: true` header.

  [Docs: Authentication]

### 6b. What the app should do [Design]

1. **Strip EXIF and location before upload.** Decode the image, apply the orientation, re-encode as JPEG with no metadata, and resize to the tier limit. All of this happens in the browser or app before the bytes leave the device (canvas re-encode in a web front end, or Pillow `ImageOps.exif_transpose` then save without `exif` on a Python back end). HEIC gets converted in the same step.
2. **Don't store photos.** Keep them in memory only for the request. Don't write them to disk, logs, analytics or error reports, and don't send them to a crash reporter. Store only the confirmed ingredient names, and only if the user saves them.
3. **Use base64 sources only.** No Files API (it persists until deleted and is not ZDR-eligible) and no public URLs (section 1a).
4. **Keep the API key on the server side.** For the public, self-hosted version, run a small local back end that holds `ANTHROPIC_API_KEY`. Don't ship the key to the browser, and don't use `dangerouslyAllowBrowser`. Never log the key, and never commit `.env`.
5. **Tell the user before the first scan:** "Your photo is sent to Anthropic's Claude API to read the ingredients. We don't store it. Anthropic's commercial terms say API inputs aren't used for training, and standard API data is deleted within 30 days (longer only if flagged for policy review or required by law). Point at the food only, and avoid people, letters or screens."
6. **Setup guide note** (public repo). Suggested text for the setup guide:

   > **Photos and privacy.** Fridge photos are sent to the Claude API under *your* API key and account. The app strips location data, resizes the photo before sending, and never saves it. Under Anthropic's Commercial Terms, API inputs are not used to train models, and the privacy center says standard API inputs and outputs are deleted within 30 days, except where flagged for Usage Policy review (up to 2 years) or required by law. See https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data and https://www.anthropic.com/legal/commercial-terms. Each scan costs a few cents on Sonnet (see `docs/research/fridge-photo-input.md`). Typing your ingredients sends no photo at all.

7. **Images in the repo:** never commit test fridge photos of real homes to the public repo. Keep the evaluation photo set private, or use photos we took for the purpose, with EXIF stripped.

---

## 7. The ingredient list the agent receives [Design]

This is the contract between the input step (photo, typed list, or both, after the review screen) and the recipe agent. The agent never sees the photo or Claude's raw scan output, only this list.

### 7a. Format

One JSON object:

```json
{
  "format": "fridge-list/1",
  "ingredients": [
    {"name": "Red Pepper",      "label": "red bell pepper", "source": "photo"},
    {"name": "Eggs",            "label": "eggs",            "source": "both"},
    {"name": "Natural Yoghurt", "label": "natural yogurt",  "source": "photo"},
    {"name": "Spinach",         "label": "spinach",         "source": "typed"}
  ],
  "not_in_catalogue": ["leftover chilli"]
}
```

| Field | Type | Rule |
| --- | --- | --- |
| `format` | string | Always `"fridge-list/1"`. Change it only if the shape changes, so the agent can tell which version it got. |
| `ingredients` | array, at least 1 item | Only items the user confirmed (ticked) on the review screen. Order doesn't matter. |
| `ingredients[].name` | string | **Exactly** a `strIngredient` from `list.php?i=list`, with the catalogue's spelling and capitals (`Red Pepper`, not `red pepper`). The app checks this against the catalogue before sending. This is the only field used for matching. |
| `ingredients[].label` | string | What the user saw or typed on the review screen, after any edit. For display only: the agent uses it when it talks to the user ("you have red bell pepper"). |
| `ingredients[].source` | `"photo"`, `"typed"` or `"both"` | Where the item came from. `both` when the same `name` came from the photo and the typed list. Used for display and later testing, not for matching. |
| `not_in_catalogue` | array of strings, may be empty | Confirmed items with no catalogue name that the user chose to keep (e.g. "leftover chilli", "pesto"). The agent may mention them, but they never count towards a recipe match. |

### 7b. Rules the app enforces before sending

1. **No duplicates:** each `name` appears once (compared case-insensitively). If the photo and the typed list give the same name, keep one entry with `source: "both"`. If two items map to the same name (`cherry tomatoes` typed, `tomatoes` seen), keep the first label.
2. **No staples:** an item whose `name` is one of the user's ticked pantry staples is left out. The agent gets staples separately, from the user's settings (`themealdb-api.md` §4). Unticked staples the user did photograph or type stay in the list.
3. **Nothing from the scan except the name and label:** no quantity, confidence, visible evidence or unidentified containers. The review screen settled those. TheMealDB's agent guide says "Do not invent missing quantities", and matching works on presence only (section 2b).
4. **Unanswered containers are dropped:** an "unidentified" container the user skipped is not sent. One the user answered ("chilli") goes through the normalizer like a typed item.
5. **Empty list:** if `ingredients` would be empty, don't call the agent. Ask the user to add something.

### 7c. Why this shape

- **One list for photo and typed input.** The agent works the same way however the list was made, and typed-only works without a photo at all.
- **`name` is already a catalogue name,** so the agent's matching (download once, match locally, `themealdb-api.md` §5) needs no fuzzy matching.
- **`label` keeps the user's own words,** so the agent doesn't say "Natural Yoghurt" to someone who typed "natural yogurt".
- **Small and checkable:** the app can check it against a JSON schema before the agent runs, and a test can build one by hand without a photo.

---

## 8. Pre-demo test on our own photos (2026-12-03) [Tested]

### 8a. Setup

- **Photos:** 11 photos of our own fridges and freezers, 576x1024 px (one 1024x576). Three are freezers (5, 8, 9), three are door shelves (2, 4, 7), two are drawers (1, 3) and three are main shelves (6, 10, 11). **The photos are not in the repo** (section 6b, point 7).
- **Call:** one photo per request, as in section 3b: `claude-sonnet-5-5` at its default effort, JSON schema output, the catalogue in the system prompt with `cache_control`. Each photo was rotated upright and re-encoded without metadata before sending.
- **Scoring:** a team member checked every list against the real fridge.
- **Runs:**
  - Run 1 used the original prompt (v1).
  - Runs 2 and 3 used the fixed prompt v2 (section 3b). Run 3 was a repeat to see how much the lists change between runs.
  - Run 4 tried a third wording that was rejected (section 8c).

### 8b. Run 1 results (prompt v1)

| Photo | What | Items (high / medium / low) | Asked about | User's corrections |
| --- | --- | --- | --- | --- |
| 1 | drawer | 3 (1 / 1 / 1) | 1 | Zip bag of something red → **red pepper** |
| 2 | door | 6 (3 / 0 / 3) | 0 | Jar flagged low as "tomato sauce" → **tomato sauce, correct**. Yellow bottle → **mustard** |
| 3 | drawer | 1 (1 / 0 / 0) | 0 | none |
| 4 | door | 5 (3 / 1 / 1) | 1 | Green leaves in a bag → **little leaf baby lettuce** (catalogue: `Baby Lettuce Leaves`) |
| 5 | freezer | 6 (3 / 3 / 0) | 5 | The unidentified packages → **chicken** |
| 6 | shelves | 9 (2 / 2 / 5) | 2 | none |
| 7 | door | 7 (2 / 1 / 4) | 3 | none |
| 8 | freezer | 1 (1 / 0 / 0) | 1 | none |
| 9 | freezer | 2 (1 / 1 / 0) | 0 | none |
| 10 | shelves | 3 (1 / 1 / 1) | 0 | none |
| 11 | shelves | 9 (4 / 1 / 4) | 2 | none |
| **Total** | | **52 (22 / 11 / 19)** | **15** | |

**How to read the corrections:** all of them are **"flagged correctly, resolved by the user"**. Each item was at the back of a shelf, half hidden or in a frosted bag. Claude marked it low confidence or put it on the "asked about" list instead of guessing. That is the behaviour we designed for (sections 2b and 5): the review screen is where the user settles these. Apart from these four photos, the user reported no other corrections.

Other observations from run 1:

- **Every name Claude picked was in the catalogue** (52 of 52 non-null picks passed the local check). 14 items had no catalogue match, mostly sauces and drinks: ranch, Thousand Island, juice cartons. The "Pick closest name" picker (section 5) is for these.
- **Labels were read well when visible:** "Duke's Real Mayonnaise", "Florida's Natural, Most Pulp", "93% Lean 7% Fat", and so on. This held at 576x1024, a much smaller photo than the 12 MP photos section 4 assumed.
- **Two problems**, fixed in section 8c:
  1. **General names:** frozen beef burgers and beef chuck riblets both became `Beef`, and frozen mixed vegetables became `Vegetables`.
  2. **The same item listed twice:** in photos 1 and 6, an item was both a low-confidence item and an "asked about" container.

### 8c. Fixes, and whether they worked

| Problem | Fix | Result |
| --- | --- | --- |
| Same item listed twice | Prompt v2: "Each thing appears once in your whole answer: in items ... or in unidentified ... Never in both." | **Fixed.** No item appeared in both lists in either v2 run (runs 2 and 3, 22 photo scans). |
| General names (`Beef` for burgers and riblets) | Prompt v2: "Pick the most specific name ... 'Chicken Thighs' rather than 'Chicken' ... a general name only when no more specific name is true." | **Not fixed.** Burgers and riblets stayed `Beef` in runs 2 and 3. The catalogue has no burger or riblet entry, and Claude does not treat a burger as `Ground Beef`. |
| (same) | Run 4, a third wording: "If the exact product is not in the catalogue, pick the most specific name for what it is made of or the cut it comes from." | **Not fixed, and worse elsewhere.** Still `Beef`, and Claude began forcing wrong matches: ranch dressing → `Vinaigrette Dressing`, a Minute Maid carton of unreadable flavour → `Orange Juice`. **Rejected; we keep v2.** |

**Decision [Design]:** general names are settled on the review screen, not in the prompt. An item matched to `Beef`, `Chicken`, `Vegetables` and so on gets a "Which kind?" picker showing the specific catalogue names, next to Claude's own words (section 5, point 3). This matches how the rest of the photo step works: Claude flags, the user resolves.

### 8d. Run-to-run variation

The same v2 prompt on the same photos (runs 2 and 3) did not give identical lists. Low-confidence items moved between "item" and "asked about", and some matches changed. Examples: photo 2's jar was `null` in run 2 and `Tomato Sauce` in run 3, and photo 4's leaves were "asked about" in run 2 and `Lettuce` in run 3. High-confidence items were stable. **So:** don't judge a prompt change on one run, and the review screen is needed every time, not only for hard photos.

### 8e. Cost and speed (measured)

| | Run 1 | Run 2 | Run 3 | Run 4 |
| --- | --- | --- | --- | --- |
| 11 scans | $0.106 | $0.103 | $0.081 | $0.104 |
| Seconds per scan | 1.9–6.8 | 2.7–7.0 | 2.6–6.4 | 2.8–10.2 |
| Average output tokens (thinking included) | 507 | 474 | 483 | 485 |

All four runs cost **$0.39 in total**.

- **Per scan:** the first scan of a run costs about $0.028, because it writes the catalogue (9,175 tokens with the system prompt) to the cache at 1.25x. Each later scan within 5 minutes reads the cache and costs **$0.004–0.011**. In run 1, photo 1 was 800 uncached + 9,175 cache-write input tokens and 322 output, for $0.0278. Photo 2 was 800 uncached + 9,175 cache-read input and 585 output, for $0.0084.
- **Why this is far below section 4c's $0.042:**
  - the photos are small: a 576x1024 photo is ⌈576/28⌉ × ⌈1024/28⌉ = 21 × 37 = 777 tokens, not 4,743;
  - the catalogue was cached;
  - the output was about 500 tokens, not 1,500.
- A full-size 12 MP phone photo would add about 4,000 input tokens (about $0.008 on Sonnet) per scan.
- **Thinking tokens turned out small:** about 500 output tokens per scan *including* thinking, at the default effort. That partly answers open question 4. Lower effort is still untested (open question 10).
- **Speed:** 2 to 10 seconds per scan, fast enough to show live in the demo.

---

## Open questions

1. **Real accuracy on fridge photos.** *Pre-demo test done 2026-12-03* (section 8): 11 photos. The only corrections were hard-to-see items that Claude had already flagged for the user. Still open, after the demo: a 20-photo test set with answer lists to compare Sonnet 5.5 and Haiku 5.5, scored over several runs because lists vary between runs (section 8d). Also check whether full-size photos read labels better than our 576x1024 test photos.
2. ~~**Haiku 5.5's resolution tier.**~~ *Settled 2026-12-03:* high-resolution. A 2212x1659 image counted 4,743 tokens on Haiku 5.5, Sonnet 5.5 and Opus 5.5 (section 1c).
3. ~~**Catalogue token count.**~~ *Settled 2026-12-03:* 8,000 tokens on all three models, double our estimate (section 4c).
4. **Thinking tokens.** *Partly settled 2026-12-03:* on Sonnet 5.5 at the default effort, a scan used about 500 output tokens **including** thinking (section 8e), so thinking is a small cost here. Still open: does a lower `effort` keep the same list (question 10)?
5. **Large enums.** Would a 992-value `enum` compile within structured outputs' internal grammar limits? No documented number was found. We don't plan to use it (section 3c), so this is low priority.
6. **Retention wording.** The privacy article says API inputs and outputs are deleted "within 30 days". The data retention page says conversation content "is not retained by default" except for Covered Models. Is the 30 days an upper bound, and does it still apply to images sent to Sonnet or Haiku 5.5? Either way, the setup guide should quote the more conservative 30-day statement.
7. **Whose terms apply to a self-hosting user?** Someone running the public repo with their own key is the API customer. We assume the Commercial Terms cover individual Console accounts, but did not confirm this.
8. **Orientation handling.** The docs list "orientation correction" as a server step but don't say whether it reads EXIF. Since we strip EXIF, we rotate on the device anyway. Confirm by testing a rotated photo.
9. **Leftovers.** *Proposed in section 7:* keep them in `not_in_catalogue`, shown and mentioned by the agent but never searched. TheMealDB has no leftovers concept [Tested: no catalogue name contains "leftover"]. Team to confirm in feedback round 2.
10. **Effort level for the scan.** Sonnet 5.5 defaults to `high`. Does `medium` or `low` give the same list faster and cheaper? Try it on the same 11 photos (section 8). Thinking costs are already small (section 8e), so the main gain would be speed.
11. **General names.** Is the "Which kind?" picker for `Beef`, `Chicken`, `Vegetables` and so on (sections 5 and 8c) enough? Or should a small alias map turn common processed products into specific names, such as "beef burgers" → `Ground Beef`? Team to decide in feedback round 2.
