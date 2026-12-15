"""The setup check the setup skill runs: Python, the key, and the key's credit."""
from __future__ import annotations

import anthropic
import httpx2 as httpx
import pytest

from fridge_to_recipe import setup_check
from fridge_to_recipe.config import Settings

KEY = "sk-ant-test-0123456789"
REQUEST = httpx.Request("POST", "https://api.anthropic.test/v1/messages")


def status_error(cls, code: int, kind: str, message: str):
    body = {"type": "error", "error": {"type": kind, "message": message}}
    return cls(message, response=httpx.Response(code, request=REQUEST), body=body)


class FakeClient:
    """Stands in for anthropic.Anthropic: records the call, then answers or raises."""

    def __init__(self, error: Exception | None = None):
        self.error = error
        self.calls: list[dict] = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return object()


def check(error=None, key=KEY):
    client = FakeClient(error)
    made_with = {}

    def make_client(**kwargs):
        made_with.update(kwargs)
        return client

    result = setup_check.check_key(Settings(anthropic_api_key=key), make_client=make_client)
    return result, client, made_with


@pytest.mark.parametrize("version, ok", [((3, 12, 0), True), ((3, 13, 1), True), ((3, 11, 9), False)])
def test_python_must_be_3_12_or_newer(version, ok):
    assert setup_check.check_python(version).ok is ok


def test_a_working_key_passes_after_one_tiny_call_to_the_apps_model():
    result, client, made_with = check()
    assert result.ok
    assert made_with["api_key"] == KEY
    [call] = client.calls
    assert call["model"] == Settings(anthropic_api_key=KEY).agent_model
    assert call["max_tokens"] <= 16, "the check should cost a fraction of a cent"


def test_no_key_fails_without_calling_claude():
    result, client, _ = check(key=None)
    assert not result.ok and not client.calls
    assert ".env" in result.fix


@pytest.mark.parametrize(
    "error, says",
    [
        (status_error(anthropic.AuthenticationError, 401, "authentication_error", "invalid x-api-key"), "refused"),
        (status_error(anthropic.PaymentRequiredError, 402, "billing_error", "Your credit balance is too low"), "credit"),
        (status_error(anthropic.BadRequestError, 400, "invalid_request_error", "Your credit balance is too low to access the Anthropic API."), "credit"),
        (status_error(anthropic.NotFoundError, 404, "not_found_error", "model: claude-sonnet-5-5"), "model"),
        (anthropic.APIConnectionError(request=REQUEST), "internet"),
    ],
)
def test_each_failure_says_what_went_wrong_and_how_to_fix_it(error, says):
    result, _, _ = check(error)
    assert not result.ok
    assert says in (result.label + result.fix).lower()
    assert result.fix


def test_the_key_never_appears_in_what_the_check_prints(capsys, monkeypatch):
    error = status_error(anthropic.AuthenticationError, 401, "authentication_error", f"bad key {KEY}")
    monkeypatch.setattr(setup_check.config, "load_settings", lambda: Settings(anthropic_api_key=KEY))
    monkeypatch.setattr(setup_check, "make_client", lambda **_: FakeClient(error))
    code = setup_check.main()
    out = capsys.readouterr()
    assert code == 1
    assert KEY not in out.out + out.err


def test_main_passes_when_everything_does(capsys, monkeypatch):
    monkeypatch.setattr(setup_check.config, "load_settings", lambda: Settings(anthropic_api_key=KEY))
    monkeypatch.setattr(setup_check, "make_client", lambda **_: FakeClient())
    assert setup_check.main() == 0
    assert "Ready" in capsys.readouterr().out


# --- which key is checked: an exported ANTHROPIC_API_KEY wins over .env (#29 review, point 2) ---

@pytest.mark.parametrize(
    "environ, dotenv, source",
    [
        ({}, {"ANTHROPIC_API_KEY": KEY}, ".env"),
        ({"ANTHROPIC_API_KEY": KEY}, {}, "environment"),
        ({"ANTHROPIC_API_KEY": KEY}, {"ANTHROPIC_API_KEY": "sk-ant-other"}, "environment"),
        ({}, {}, None),
    ],
    ids=["dotenv", "exported", "both", "neither"],
)
def test_the_check_knows_where_the_key_came_from(environ, dotenv, source):
    found = setup_check.key_source(environ, dotenv)
    assert (found is None) if source is None else (source in found)


def test_an_exported_key_that_hides_the_env_file_is_named(capsys, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setattr(setup_check, "dotenv_values", lambda _: {"ANTHROPIC_API_KEY": "sk-ant-other"})
    monkeypatch.setattr(setup_check.config, "load_settings", lambda: Settings(anthropic_api_key=KEY))
    monkeypatch.setattr(setup_check, "make_client", lambda **_: FakeClient())
    assert setup_check.main() == 0
    out = capsys.readouterr().out
    assert "exported" in out and ".env" in out  # says the exported key is used, not the one in .env
    assert KEY not in out and "sk-ant-other" not in out
