"""Check this machine can run the app: Python 3.12+, an API key, and credit on it.

Run it with `uv run python -m fridge_to_recipe.setup_check`. It makes one tiny
Claude call (a fraction of a cent) and never prints the key. The setup skill
(.claude/skills/fridge-setup) runs it before building the meal cache.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass

import anthropic
from dotenv import dotenv_values

from fridge_to_recipe import config

CONSOLE = "https://console.anthropic.com"
make_client = anthropic.Anthropic


@dataclass(frozen=True)
class Check:
    ok: bool
    label: str
    fix: str = ""


def check_python(version: tuple[int, ...] = tuple(sys.version_info)) -> Check:
    shown = ".".join(str(n) for n in version[:3])
    if tuple(version[:2]) >= (3, 12):
        return Check(True, f"Python {shown}")
    return Check(False, f"Python {shown} is too old", "Run `uv sync`: uv installs Python 3.12 for the project.")


def key_source(environ: Mapping[str, str], dotenv: Mapping[str, str | None]) -> str | None:
    """Where the app's key comes from. As in config.load_settings, an exported key wins over .env."""
    if "ANTHROPIC_API_KEY" in environ:
        if not environ["ANTHROPIC_API_KEY"].strip():
            return None
        if (dotenv.get("ANTHROPIC_API_KEY") or "").strip():
            return "the environment (an exported ANTHROPIC_API_KEY, used instead of the one in .env)"
        return "the environment (an exported ANTHROPIC_API_KEY)"
    return ".env" if (dotenv.get("ANTHROPIC_API_KEY") or "").strip() else None


def check_key(settings: config.Settings, make_client=make_client, source: str | None = ".env") -> Check:
    """One tiny call to the app's own model: it passes only if the key works and has credit."""
    key = settings.anthropic_api_key
    where = "the key in .env" if source == ".env" else "your exported ANTHROPIC_API_KEY (or `unset` it to use .env)"
    if not key:
        return Check(
            False,
            "No ANTHROPIC_API_KEY",
            f"Copy .env.example to .env, then paste your key after ANTHROPIC_API_KEY= in .env "
            f"(make one at {CONSOLE} → API keys). Edit the file yourself; don't paste the key into a chat.",
        )
    model = settings.agent_model
    try:
        make_client(api_key=key, max_retries=1).messages.create(
            model=model, max_tokens=8, messages=[{"role": "user", "content": "Say OK."}]
        )
    except anthropic.AuthenticationError:
        return Check(False, "The API key was refused", f"Check {where} is whole and not revoked ({CONSOLE} → API keys).")
    except anthropic.APIStatusError as e:
        if e.status_code == 402 or getattr(e, "type", None) == "billing_error" or "credit balance" in str(e).lower():
            return Check(False, "The key works but has no credit", f"Add credit at {CONSOLE} → Billing. A meal costs about 5¢.")
        if isinstance(e, anthropic.NotFoundError):
            return Check(False, f"This key can't use the model {model}", "Set AGENT_MODEL and VISION_MODEL in .env to a model your key can use.")
        return Check(False, f"Claude answered with an error ({e.status_code})", str(e).replace(key, "[your key]"))
    except anthropic.APIConnectionError:
        return Check(False, "Couldn't reach Claude", "Check the internet connection (or a VPN or proxy), then run the check again.")
    return Check(True, f"API key from {source or '.env'} works and has credit ({model})")


def main() -> int:
    source = key_source(os.environ, dotenv_values(config.REPO_ROOT / ".env"))
    checks = [check_python(), check_key(config.load_settings(), make_client=make_client, source=source)]
    for c in checks:
        print(f"{'✓' if c.ok else '✗'} {c.label}")
        if c.fix:
            print(f"    → {c.fix}")
    if all(c.ok for c in checks):
        print("Ready: build the meal cache, then start the app.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
