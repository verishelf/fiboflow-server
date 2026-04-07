"""Adjust strategy weights from rolling performance — soft boosts / cuts."""

from __future__ import annotations

from typing import Any

from performance import metrics_for_strategy
from config import Settings


def strategy_weight_map(
    settings: Settings,
    user_id: str,
    learning: dict[str, Any] | None = None,
    paper_or_live: str = "paper",
) -> dict[str, float]:
    """Higher weight if win rate strong; cut below 40% win rate."""
    weights: dict[str, float] = {}
    for key in ("standard", "fibonacci", "hybrid", "AI_SCANNER", "AI_ML_HYBRID"):
        m = metrics_for_strategy(settings, user_id, strategy=key, paper_or_live=paper_or_live)
        wr = float(m.get("win_rate") or 0)
        if wr < 0.40 and m.get("trades_count", 0) >= 5:
            weights[key] = 0.55
        elif wr >= 0.55:
            weights[key] = 1.15
        elif wr >= 0.45:
            weights[key] = 1.0
        else:
            weights[key] = 0.85
    if learning:
        mults = learning.get("strategy_weight_multipliers") or {}
        if isinstance(mults, dict):
            for k, f in mults.items():
                ks = str(k)
                try:
                    fac = float(f)
                except (TypeError, ValueError):
                    continue
                if ks in weights:
                    weights[ks] = float(max(0.5, min(1.4, weights[ks] * fac)))
    return weights


def booster_for_fib(weights: dict[str, float]) -> float:
    return float(weights.get("fibonacci", 1.0))
