---
name: fridge-test
description: Run Fridge-to-Recipe's tests and report what passed, what failed and what it cost. Offline by default; live Claude tests only when the person explicitly asks, capped at $0.25. Use when someone wants to test the app, check it still works, or run the live tests.
---

Run the tests with `scripts/fridge_test.py` and pass on its report. Run every command from the repo root.

**The key is a secret.** Never read `.env`, never ask for the key, never print it. If live tests say there is no key, point the person to the `fridge-setup` skill, which has them put it in `.env` themselves.

## 1. Offline tests (the default)

Run:

```sh
uv run python scripts/fridge_test.py
```

They never call Claude and cost nothing. Show the report as it is.

**Done:** the report is shown.

## 2. Live tests (only when asked)

Live tests call Claude and cost real money. Run them **only** when the person's own message asks for live tests in so many words ("run the live tests", "test it against Claude"). "Run the tests", "test everything" or "check it works" mean offline tests: say live tests exist and cost money, and stop there.

When asked:

1. Say in one line: "This calls Claude and stops before it spends $0.25."
2. Pick what to run:
   - everything live (3 recipe searches and 1 photo read):
     `uv run python scripts/fridge_test.py --live`
   - just the recipe search: `uv run python scripts/fridge_test.py --live --only search`
   - just the photo read: `uv run python scripts/fridge_test.py --live --only scan`
3. Show the report as it is, including the cost.

Never raise the cap; the script refuses anything above $0.25. Never run live tests again without being asked again, even after a failure.

Live tests need a key in `.env` and the meal cache (`data/meals.json`). If either is missing, the report says so: point to the `fridge-setup` skill.

**Done:** the report, with its cost line, is shown.

## 3. After the report

- **All passed:** say so in one line.
- **Something failed:** name the failed tests in plain words (the report already does) and offer to look into them. Don't change any code unless the person says to.
- **Exit code 2:** the tests couldn't run, or the arguments were refused. Show what the script printed.

**Done:** the person knows what passed, what failed and what it cost.
