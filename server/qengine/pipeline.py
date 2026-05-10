"""Post-process ranked scanner rows: execution scores, no-trade, epsilon rank shuffle."""

from __future__ import annotations

import random
from typing import Any

from config import Settings

from qengine.bandit import apply_bandit_priority
from qengine.strategies.execution import (
    apply_no_trade_gate,
    maybe_explore_rank,
    sort_rows_for_ai_profit,
)


def finalize_scan_rows(
    rows: list[dict[str, Any]],
    settings: Settings,
    *,
    rng: random.Random | None = None,
) -> list[dict[str, Any]]:
    if not getattr(settings, "qengine_enabled", True) or not rows:
        return rows
    r = rng or random.Random()
    explored = False
    if not bool(getattr(settings, "bandit_enabled", True)):
        # Legacy epsilon-greedy still available when the bandit is disabled.
        explored = maybe_explore_rank(rows, settings, r)
    for row in rows:
        apply_no_trade_gate(row, settings)
    if not explored:
        # BUYs first, ordered by profit proxy (execution × ML edge × rank); then HOLD/SELL.
        sort_rows_for_ai_profit(rows)
        # Bandit perturbs the BUY priority via per-(regime, strategy) Thompson samples.
        apply_bandit_priority(rows, settings)
        sort_rows_for_ai_profit(rows)
    return rows
