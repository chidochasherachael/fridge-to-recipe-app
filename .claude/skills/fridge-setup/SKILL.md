---
name: fridge-setup
description: Set up and start Fridge-to-Recipe on this machine. Use when someone wants to install, set up, or run the app on their own computer, or the app won't start.
---

Take a fresh clone to a running app, in order. Each step ends on its **done** line; reach it before the next step. Run every command from the repo root. Tested on macOS.

**The key is a secret.** The person types their Anthropic API key into `.env` themselves, in an editor. Ask them to do that, and keep the key out of the chat, out of commands you run, and out of what you print: read `.env` only through the setup check below.

## 1. uv

Run `uv --version`.

- Missing: ask before installing it with `curl -LsSf https://astral.sh/uv/install.sh | sh` (or `brew install uv`), then open a new shell.
- A conda env (`base` included) can stay active: uv builds its own `.venv` and ignores conda's Python. Some Macs get uv from Anaconda, so deactivating can take uv off `PATH`.

**Done:** `uv --version` prints a version.

## 2. Python and packages

Run `uv sync`. It fetches Python 3.12 if the machine lacks it.

**Done:** `uv sync` exits 0.

## 3. The key and its credit

If `.env` is missing, `cp .env.example .env`. Then run:

```sh
uv run python -m fridge_to_recipe.setup_check
```

It makes one tiny Claude call (under a cent) and says where the key came from. An `ANTHROPIC_API_KEY` exported in the shell wins over `.env`; if that's not the key they meant, they `unset` it. Each ✗ line has a → fix under it: pass that fix to the person (no key yet, a refused key, no credit, no internet), wait for them, and run the check again.

**Done:** the check prints `Ready` and exits 0.

## 4. The meal cache

The app builds this on its first page load too; building it now keeps that first load fast. Skip if `data/meals.json` exists. Otherwise run `uv run python scripts/build_meal_cache.py` (about 35 s, free: TheMealDB, no key).

**Done:** `data/meals.json` exists.

## 5. Start the app

Run `uv run streamlit run app.py` in the background.

**Done:** `curl -s localhost:8501/_stcore/health` prints `ok`. Then give them:

- the Local URL (`http://localhost:8501`) for this computer;
- the Network URL from Streamlit's output for a phone on the same Wi-Fi. There, add the fridge photo with **Upload**: the in-page camera needs HTTPS.

Each meal costs about 5¢ of their credit.
