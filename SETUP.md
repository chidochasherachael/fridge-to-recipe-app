# Set up Fridge-to-Recipe on your own machine

## What you need

- macOS (the only system we've tested)
- An [Anthropic API key](https://console.anthropic.com/) with credit. A meal costs about 5¢; checking your setup costs under a cent.
- [uv](https://docs.astral.sh/uv/). It installs Python 3.12 for the project if you don't have it.

## With Claude Code (easiest)

1. Clone the repo and open Claude Code in its folder.
2. Say **"set up the app"**.

The `fridge-setup` skill (`.claude/skills/fridge-setup/SKILL.md`) does the rest, one step at a time:

1. checks for uv;
2. installs the packages;
3. checks your key and its credit;
4. builds the meal cache;
5. starts the app and gives you a link for this computer and one for a phone on the same Wi-Fi.

When it asks for your key, open `.env` in an editor and paste the key after `ANTHROPIC_API_KEY=`. Keep the key out of the chat: the skill never needs to see it.

## By hand

```sh
uv sync
cp .env.example .env                           # then put your key in .env
uv run python -m fridge_to_recipe.setup_check  # ✓ Python, ✓ key and credit
uv run streamlit run app.py                    # builds the meal cache on first run (~35 s)
```

If the check shows a ✗, the line under it says how to fix it. The README has the pip route and more about running on a phone.
