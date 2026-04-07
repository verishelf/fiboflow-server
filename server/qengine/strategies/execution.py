"""Unified execution score (0–1), regime shaping, no-trade gate, epsilon rank exploration."""

from __future__ import annotations

import math
import random
from typing import Any

from config import Settings


def regime_confidence_scale(regime: str, *, signal: str) -> float:
    """Trending favors momentum longs; ranging slightly penalizes breakout chasing."""
    r = (regime or "").upper()
    if signal != "BUY":
        return 1.0
    if r == "TRENDING":
        return 1.04
    if r == "RANGING":
        return 0.94
    if r == "VOLATILE":
        return 0.97
    return 1.0


def execution_confidence_01(row: dict[str, Any], settings: Settings) -> float:
    """
    Maps scanner row → [0,1] execution confidence.
    Uses ML probability (if present), blended rule+ML score, optional move regression bps.
    """
    p_raw = row.get("ml_prob_up")
    blended = float(row.get("confidence_blended") or row.get("confidence_adjusted") or row.get("confidence") or 0.0)
    blended_01 = max(0.0, min(1.0, blended / 100.0))

    if p_raw is None or not getattr(settings, "ml_enabled", False):
        base = blended_01
    else:
        p = float(p_raw)
        extremity = abs(p - 0.5) * 2.0
        base = 0.55 * extremity + 0.45 * blended_01
        base = max(0.0, min(1.0, base))

    if (
        getattr(settings, "qengine_move_model_enabled", True)
        and row.get("ml_expected_move_bps") is not None
    ):
        try:
            m = float(row["ml_expected_move_bps"])
            move_part = 0.5 + 0.5 * math.tanh(m / 40.0)
            base = 0.82 * base + 0.18 * move_part
        except (TypeError, ValueError):
            pass

    sig = str(row.get("signal") or "HOLD")
    reg = str(row.get("regime") or "")
    base *= regime_confidence_scale(reg, signal=sig if sig == "BUY" else "HOLD")
    return max(0.0, min(1.0, base))


def apply_no_trade_gate(row: dict[str, Any], settings: Settings) -> None:
    """Mutates row: DOWNGRADES BUY → HOLD when score below configured threshold."""
    thr = float(getattr(settings, "qengine_min_execution_confidence", 0.70))
    sig = str(row.get("signal") or "HOLD")
    if sig != "BUY":
        row["execution_confidence_01"] = round(execution_confidence_01(row, settings), 4)
        return
    ec = execution_confidence_01(row, settings)
    row["execution_confidence_01"] = round(ec, 4)
    if ec < thr:
        row["signal"] = "HOLD"
        row["qengine_no_trade"] = True
        row["qengine_no_trade_reason"] = "below_execution_confidence"
        row["qengine_no_trade_detail"] = f"{ec:.3f} < {thr:.3f}"


def ai_profit_priority_metric(row: dict[str, Any]) -> float:
    """
    Higher = preferred for long profit (used to order BUY rows).
    Combines qengine execution confidence, ML directional edge, and hybrid rank mass.
    """
    ec = float(row.get("execution_confidence_01") or 0.0)
    p_raw = row.get("ml_prob_up")
    try:
        p = float(p_raw) if p_raw is not None else 0.5
    except (TypeError, ValueError):
        p = 0.5
    p = max(0.0, min(1.0, p))
    edge = abs(p - 0.5) * 2.0
    hybrid = float(row.get("hybrid_rank_score") or 0.0)
    return ec * (0.55 + 0.45 * edge) * (1.0 + max(0.0, hybrid) * 0.002)


def sort_rows_for_ai_profit(rows: list[dict[str, Any]]) -> None:
    """In-place: all BUY rows first, best profit proxy first; then other signals by hybrid score."""
    buys: list[dict[str, Any]] = []
    rest: list[dict[str, Any]] = []
    for row in rows:
        if str(row.get("signal") or "").upper() == "BUY":
            buys.append(row)
        else:
            rest.append(row)

    buys.sort(key=ai_profit_priority_metric, reverse=True)
    for i, r in enumerate(buys):
        r["ai_profit_rank"] = i + 1
        r["ai_profit_score"] = round(ai_profit_priority_metric(r), 4)
    for r in rest:
        r.pop("ai_profit_rank", None)
        r.pop("ai_profit_score", None)

    rest.sort(key=lambda x: float(x.get("hybrid_rank_score") or 0.0), reverse=True)
    rows[:] = buys + rest


def maybe_explore_rank(rows: list[dict[str, Any]], settings: Settings, rng: random.Random) -> bool:
    """With probability epsilon, swap top-two ranked opportunities for exploration/exploitation trade-off."""
    eps = float(getattr(settings, "qengine_epsilon_greedy", 0.2))
    if eps <= 0 or len(rows) < 2:
        return False
    if rng.random() >= eps:
        return False
    if str(rows[0].get("signal")) != "BUY" and str(rows[1].get("signal")) != "BUY":
        return False
    rows[0], rows[1] = rows[1], rows[0]
    rows[0]["qengine_rank_exploration"] = True
    return True
