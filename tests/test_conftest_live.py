"""conftest.py's live guard: --live-cap, room kept for the next test, and the spend report. Offline."""
import json
import shutil

from fridge_to_recipe.config import REPO_ROOT

pytest_plugins = ["pytester"]

FAKE_LIVE_TESTS = """
import pytest
from types import SimpleNamespace

pytestmark = pytest.mark.live

@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_spends_eight_cents(n, live_budget):
    live_budget.record("claude-sonnet-5-5", SimpleNamespace(output_tokens=8_000))  # $0.08
"""


def run(pytester, monkeypatch, *args):
    for name in ("conftest.py", "live_budget.py"):
        shutil.copy(REPO_ROOT / "tests" / name, pytester.path / name)
    pytester.makepyfile(test_fake_live=FAKE_LIVE_TESTS)
    pytester.makeini("[pytest]\nmarkers =\n    live: calls Claude\n")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-used")
    return pytester.runpytest_inprocess("-m", "live", *args)


def test_with_a_25_cent_cap_only_tests_that_fit_start(pytester, monkeypatch):
    result = run(pytester, monkeypatch, "--live-cap", "0.25", "-rs")
    result.assert_outcomes(passed=2, skipped=2)  # $0.16 spent; a third could reach $0.26
    result.stdout.fnmatch_lines(["*live budget*"])


def test_without_the_option_the_cap_is_still_1_dollar(pytester, monkeypatch):
    run(pytester, monkeypatch).assert_outcomes(passed=4)


def test_the_spend_report_names_each_test(pytester, monkeypatch):
    report = pytester.path / "spend.json"
    run(pytester, monkeypatch, "--live-cap", "0.25", "--live-report", str(report))
    data = json.loads(report.read_text())
    assert data["cap_usd"] == 0.25 and len(data["calls"]) == 2
    assert data["calls"][0]["test"].endswith("test_spends_eight_cents[1]")
