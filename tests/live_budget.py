"""Cost guard for live tests: a test starts only while a full test's ceiling still fits under the cap.

Prices live in src/fridge_to_recipe/pricing.py.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from fridge_to_recipe.pricing import PRICES_PER_MTOK, cost_usd  # noqa: F401  (re-exported for tests)

CAP_USD = 1.00
# What one live test may cost; each live test asserts it stays under this (MAX_COST_USD).
PER_TEST_CEILING_USD = 0.10


@dataclass
class LiveBudget:
    cap_usd: float = CAP_USD
    spent_usd: float = 0.0
    calls: list[tuple[str, str, float]] = field(default_factory=list)  # (test, model, cost)
    current_test: str = ""

    def record(self, model: str, usage) -> float:
        cost = cost_usd(model, usage)
        self.spent_usd += cost
        self.calls.append((self.current_test, model, cost))
        return cost

    @property
    def exhausted(self) -> bool:
        return self.spent_usd >= self.cap_usd

    def can_start(self, reserve_usd: float = PER_TEST_CEILING_USD) -> bool:
        """True while one more test, at its ceiling, would still end under the cap."""
        return self.spent_usd + reserve_usd <= self.cap_usd + 1e-9

    def write_report(self, path: Path | str) -> None:
        Path(path).write_text(json.dumps({
            "cap_usd": self.cap_usd,
            "spent_usd": self.spent_usd,
            "calls": [{"test": t, "model": m, "cost_usd": c} for t, m, c in self.calls],
        }, indent=2), encoding="utf-8")
