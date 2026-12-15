import json
from types import SimpleNamespace

import pytest

from live_budget import LiveBudget, cost_usd


def usage(**kw):
    return SimpleNamespace(**kw)


def test_sonnet_cost_matches_price_table():
    u = usage(input_tokens=1_000_000, cache_creation_input_tokens=0,
              cache_read_input_tokens=1_000_000, output_tokens=100_000)
    assert cost_usd("claude-sonnet-5-5", u) == pytest.approx(2.00 + 0.10 + 1.00)


def test_missing_usage_fields_count_as_zero():
    assert cost_usd("claude-haiku-5-5", usage(input_tokens=None, output_tokens=2_000_000)) == pytest.approx(1.00)


def test_unknown_model_is_an_error():
    with pytest.raises(KeyError, match="PRICES_PER_MTOK"):
        cost_usd("claude-unknown", usage())


def test_budget_exhausts_at_cap():
    b = LiveBudget(cap_usd=0.05)
    b.record("claude-sonnet-5-5", usage(output_tokens=4_000))  # $0.04
    assert not b.exhausted
    b.record("claude-sonnet-5-5", usage(output_tokens=1_000))  # $0.05 total
    assert b.exhausted
    assert len(b.calls) == 2


# --- a cap you can set, with room kept for the next test (the fridge-test skill) ---

def test_a_test_starts_only_if_a_full_test_s_ceiling_is_left():
    b = LiveBudget(cap_usd=0.25)
    b.record("claude-sonnet-5-5", usage(output_tokens=15_000))  # $0.15
    assert b.can_start(reserve_usd=0.10)
    b.record("claude-sonnet-5-5", usage(output_tokens=1_000))  # $0.16
    assert not b.can_start(reserve_usd=0.10)


def test_each_call_is_recorded_with_its_test():
    b = LiveBudget()
    b.current_test = "tests/test_scan_live.py::test_claude_reads_a_photo_into_review_rows"
    b.record("claude-sonnet-5-5", usage(output_tokens=1_000))
    assert b.calls == [("tests/test_scan_live.py::test_claude_reads_a_photo_into_review_rows",
                        "claude-sonnet-5-5", pytest.approx(0.01))]


def test_the_report_has_the_cap_the_spend_and_every_call(tmp_path):
    b = LiveBudget(cap_usd=0.25)
    b.current_test = "t1"
    b.record("claude-sonnet-5-5", usage(output_tokens=2_000))
    path = tmp_path / "spend.json"
    b.write_report(path)
    data = json.loads(path.read_text())
    assert data["cap_usd"] == 0.25
    assert data["spent_usd"] == pytest.approx(0.02)
    assert data["calls"] == [{"test": "t1", "model": "claude-sonnet-5-5", "cost_usd": pytest.approx(0.02)}]
