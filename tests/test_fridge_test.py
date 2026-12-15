"""scripts/fridge_test.py: the testing skill's runner and its plain-language report. Offline."""
import importlib.util
import json

import pytest

from fridge_to_recipe.config import REPO_ROOT

_spec = importlib.util.spec_from_file_location("fridge_test", REPO_ROOT / "scripts" / "fridge_test.py")
ft = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ft)


def junit(tmp_path, *cases):
    body = "".join(cases)
    path = tmp_path / "junit.xml"
    path.write_text(f'<?xml version="1.0"?><testsuites><testsuite name="pytest">{body}</testsuite></testsuites>')
    return path


def case(module, name, inner=""):
    return f'<testcase classname="tests.{module}" name="{name}" time="0.01">{inner}</testcase>'


def spend(tmp_path, cap, calls):
    path = tmp_path / "spend.json"
    path.write_text(json.dumps({
        "cap_usd": cap, "spent_usd": sum(c[2] for c in calls),
        "calls": [{"test": t, "model": "claude-sonnet-5-5", "cost_usd": c} for t, _, c in calls],
    }))
    return path


# --- readable names ---

@pytest.mark.parametrize("module, name, readable", [
    ("tests.test_app", "test_the_pantry_ticks_reach_the_search", "app › the pantry ticks reach the search"),
    ("tests.test_search_live", "test_claude_picks_a_meal_from_a_shortlist[any-meal-type-with-use-first]",
     "search live › claude picks a meal from a shortlist (any meal type with use first)"),
])
def test_test_names_read_as_plain_words(module, name, readable):
    assert ft.readable(module, name) == readable


# --- the report ---

def test_an_all_pass_offline_run_costs_nothing(tmp_path):
    text = ft.report(junit(tmp_path, case("test_app", "test_a"), case("test_app", "test_b")), None)
    assert text.splitlines()[0] == "Offline tests: 2 passed, 0 failed, 0 skipped."
    assert "Cost: $0.00 (offline tests never call Claude)." in text
    assert "Failed" not in text


def test_a_failure_names_the_test_and_the_first_line_of_why(tmp_path):
    failure = '<failure message="AssertionError: assert \'garlic\' not in [\'garlic\']&#10;more detail">tb</failure>'
    text = ft.report(junit(tmp_path, case("test_app", "test_the_pantry_ticks_reach_the_search", failure)), None)
    assert "0 passed, 1 failed" in text
    assert "Failed (1):\n- app › the pantry ticks reach the search\n    AssertionError: assert 'garlic' not in ['garlic']" in text
    assert "more detail" not in text


def test_an_error_counts_as_a_failure(tmp_path):
    text = ft.report(junit(tmp_path, case("test_app", "test_x", '<error message="fixture blew up">tb</error>')), None)
    assert "0 passed, 1 failed" in text and "fixture blew up" in text


def test_skips_are_grouped_by_reason(tmp_path):
    skip = '<skipped type="pytest.skip" message="no data/meals.json; run scripts/build_meal_cache.py" />'
    text = ft.report(junit(tmp_path, case("test_matching", "test_a", skip), case("test_staples", "test_b", skip),
                           case("test_app", "test_c")), None)
    assert "Offline tests: 1 passed, 0 failed, 2 skipped." in text
    assert "Skipped (2): no data/meals.json; run scripts/build_meal_cache.py" in text


def test_a_live_report_shows_each_test_s_cost_against_the_cap(tmp_path):
    over = '<skipped type="pytest.skip" message="live budget: $0.16 of $0.25 spent" />'
    xml = junit(tmp_path,
                case("test_search_live", "test_claude_picks_a_meal_from_a_shortlist[breakfast]"),
                case("test_search_live", "test_claude_picks_a_meal_from_a_shortlist[lighter-main-meal]"),
                case("test_scan_live", "test_claude_reads_a_photo_into_review_rows", over))
    costs = spend(tmp_path, 0.25, [
        ("tests/test_search_live.py::test_claude_picks_a_meal_from_a_shortlist[breakfast]", "", 0.0521),
        ("tests/test_search_live.py::test_claude_picks_a_meal_from_a_shortlist[lighter-main-meal]", "", 0.0507),
    ])
    text = ft.report(xml, costs, live=True)
    assert text.splitlines()[0] == "Live tests (cap $0.25): 2 passed, 0 failed, 1 skipped."
    assert "Cost: $0.1028 of the $0.25 cap, over 2 Claude calls." in text
    assert "- search live › claude picks a meal from a shortlist (breakfast): $0.0521" in text
    assert "Skipped (1): live budget: $0.16 of $0.25 spent" in text


def test_a_live_run_with_no_key_says_so_and_cost_nothing(tmp_path):
    no_key = '<skipped type="pytest.skip" message="live test: no ANTHROPIC_API_KEY" />'
    xml = junit(tmp_path, case("test_scan_live", "test_claude_reads_a_photo_into_review_rows", no_key))
    text = ft.report(xml, spend(tmp_path, 0.25, []), live=True)
    assert "Live tests skipped: no ANTHROPIC_API_KEY in .env (the fridge-setup skill sets it up)." in text
    assert "Cost: $0.00" in text


def test_a_live_run_without_a_spend_file_says_the_cost_is_unknown(tmp_path):
    xml = junit(tmp_path, case("test_scan_live", "test_claude_reads_a_photo_into_review_rows"))
    assert "Cost: unknown (no spend report was written)." in ft.report(xml, tmp_path / "missing.json", live=True)


def test_a_report_for_one_part_names_it(tmp_path):
    xml = junit(tmp_path, case("test_scan_live", "test_claude_reads_a_photo_into_review_rows"))
    text = ft.report(xml, spend(tmp_path, 0.25, []), live=True, only="scan")
    assert text.startswith("Live tests, scan only (cap $0.25): 1 passed")


# --- the command line ---

def pytest_args(argv):
    """The arguments given to pytest itself (after `python -m pytest`)."""
    cmd = ft.pytest_command(ft.parse_args(argv), junit_path="j.xml", spend_path="s.json")
    return cmd[cmd.index("pytest") + 1:]


def test_offline_is_the_default_and_never_runs_live_tests():
    cmd = pytest_args([])
    assert "-m" not in cmd and "--live-cap" not in cmd
    assert "--junitxml=j.xml" in cmd


def test_live_runs_only_live_tests_with_a_25_cent_cap():
    cmd = pytest_args(["--live"])
    assert cmd[cmd.index("-m") + 1] == "live"
    assert cmd[cmd.index("--live-cap") + 1] == "0.25"
    assert cmd[cmd.index("--live-report") + 1] == "s.json"


def test_a_lower_cap_is_allowed():
    cmd = ft.pytest_command(ft.parse_args(["--live", "--cap", "0.10"]), junit_path="j", spend_path="s")
    assert cmd[cmd.index("--live-cap") + 1] == "0.1"


@pytest.mark.parametrize("args", [["--live", "--cap", "0.5"], ["--only", "search"], ["--live", "--only", "cake"]],
                         ids=["cap-above-25-cents", "only-without-live", "unknown-part"])
def test_bad_arguments_are_refused(args):
    with pytest.raises(SystemExit) as e:
        ft.parse_args(args)
    assert e.value.code == 2


@pytest.mark.parametrize("part, path", [("search", "tests/test_search_live.py"), ("scan", "tests/test_scan_live.py")])
def test_only_runs_one_live_file(part, path):
    cmd = ft.pytest_command(ft.parse_args(["--live", "--only", part]), junit_path="j", spend_path="s")
    assert path in cmd
    assert not any(arg.endswith(".py") and arg != path for arg in cmd)


@pytest.mark.parametrize("failed, code", [(0, 0), (1, 1)])
def test_the_exit_code_says_whether_anything_failed(tmp_path, failed, code):
    inner = '<failure message="boom">tb</failure>' if failed else ""
    assert ft.exit_code(junit(tmp_path, case("test_app", "test_a", inner))) == code
