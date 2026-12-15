import pytest

from fridge_to_recipe.config import REPO_ROOT, MissingApiKey, access_ok, load_settings


def test_defaults_when_env_is_empty():
    s = load_settings({})
    assert s.anthropic_api_key is None
    assert s.vision_model == s.agent_model == "claude-sonnet-5-5"
    assert s.agent_effort == "medium"
    assert s.agent_max_iterations == 8
    assert s.mealdb_key == "1"
    assert s.meals_cache == REPO_ROOT / "data" / "meals.json"


def test_env_overrides_defaults():
    s = load_settings(
        {
            "ANTHROPIC_API_KEY": " sk-test ",
            "AGENT_MODEL": "claude-haiku-5-5",
            "AGENT_MAX_ITERATIONS": "4",
            "DATA_DIR": "tmp-data",
        }
    )
    assert s.require_api_key() == "sk-test"
    assert s.agent_model == "claude-haiku-5-5"
    assert s.vision_model == "claude-sonnet-5-5"
    assert s.agent_max_iterations == 4
    assert s.meals_cache == REPO_ROOT / "tmp-data" / "meals.json"


@pytest.mark.parametrize("env", [{}, {"ANTHROPIC_API_KEY": ""}, {"ANTHROPIC_API_KEY": "  "}])
def test_missing_key_raises_only_when_needed(env):
    s = load_settings(env)
    with pytest.raises(MissingApiKey, match=".env.example"):
        s.require_api_key()


def test_no_access_code_by_default():
    assert load_settings({}).access_code is None


def test_access_code_is_read_from_the_environment():
    assert load_settings({"ACCESS_CODE": " fridge42 "}).access_code == "fridge42"


@pytest.mark.parametrize(
    ("entered", "ok"),
    [("fridge42", True), (" FRIDGE42 ", True), ("fridge4", False), ("", False), (None, False)],
)
def test_access_ok_ignores_case_and_spaces(entered, ok):
    assert access_ok(entered, "fridge42") is ok


def test_without_a_code_everyone_gets_in():
    assert access_ok(None, None) is True
