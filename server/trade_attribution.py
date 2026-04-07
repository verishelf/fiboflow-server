"""Compact JSON blobs stored on trades.decision_json for post-hoc attribution."""

from __future__ import annotations

from typing import Any


def ai_scanner_buy_decision(
    *,
    min_confidence: float,
    max_trades_per_day: int,
    gates: dict[str, Any],
    signal: dict[str, Any],
    sizing: dict[str, Any],
    trail_atr_abs: float | None = None,
) -> dict[str, Any]:
    return {
        "source": "ai_scanner",
        "gates": {**gates, "min_confidence": min_confidence, "max_trades_per_day": max_trades_per_day},
        "signal": signal,
        "sizing": sizing,
        **({"trail_atr_abs": trail_atr_abs} if trail_atr_abs is not None else {}),
    }


def strategy_engine_buy_decision(
    *,
    consensus: str,
    components: list[dict[str, str]],
    risk_use: float,
    daily_loss_limit_pct: float,
    gates: dict[str, Any],
    sizing: dict[str, Any],
) -> dict[str, Any]:
    return {
        "source": "strategy_engine",
        "consensus": consensus,
        "components": components,
        "gates": {**gates, "daily_loss_limit_pct": daily_loss_limit_pct},
        "sizing": {**sizing, "risk_pct_effective": risk_use},
    }
