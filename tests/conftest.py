"""Shared pytest setup.

Offline tests run by default and never call Claude. Live tests are marked
`@pytest.mark.live`, run only with `uv run pytest -m live`, and are skipped without an
API key. A live test starts only while a full test's ceiling ($0.10) still fits under the
cap: $1 a run, or `--live-cap USD` (the fridge-test skill uses $0.25). Each live test must
pass every API response's usage to `live_budget.record(model, usage)`.
`--live-report PATH` writes what each test spent as JSON (read by scripts/fridge_test.py).
"""
import pytest

from fridge_to_recipe.config import load_settings
from live_budget import CAP_USD, PER_TEST_CEILING_USD, LiveBudget

_budget = LiveBudget()


def pytest_addoption(parser):
    parser.addoption("--live-cap", type=float, default=CAP_USD, help="Most a live run may spend, in USD.")
    parser.addoption("--live-report", default=None, help="Write live spend per test to this JSON file.")


def pytest_configure(config):
    _budget.cap_usd = config.getoption("--live-cap")


@pytest.fixture(scope="session")
def live_budget() -> LiveBudget:
    return _budget


@pytest.fixture(autouse=True)
def _guard_live_tests(request):
    if request.node.get_closest_marker("live") is None:
        return
    if not load_settings().anthropic_api_key:
        pytest.skip("live test: no ANTHROPIC_API_KEY")
    if not _budget.can_start(PER_TEST_CEILING_USD):
        pytest.skip(f"live budget: ${_budget.spent_usd:.2f} of ${_budget.cap_usd:.2f} spent")
    _budget.current_test = request.node.nodeid


def pytest_sessionfinish(session):
    path = session.config.getoption("--live-report")
    if path:
        _budget.write_report(path)


def pytest_terminal_summary(terminalreporter):
    if _budget.calls:
        terminalreporter.write_line(
            f"Live API spend: ${_budget.spent_usd:.4f} over {len(_budget.calls)} calls "
            f"(cap ${_budget.cap_usd:.2f})"
        )
