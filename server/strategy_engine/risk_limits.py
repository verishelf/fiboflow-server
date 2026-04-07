"""Position sizing, R:R, daily loss — integrates with account equity."""

from __future__ import annotations

from typing import Any


def position_size_shares(
    *,
    equity: float,
    risk_pct: float,
    entry: float,
    stop: float,
) -> float:
    """
    positionSize = equity * risk_pct / stop_distance (in $ per share).
    """
    if equity <= 0 or entry <= 0 or risk_pct <= 0:
        return 0.0
    dist = abs(entry - stop)
    if dist <= 0:
        dist = entry * 0.005
    risk_dollars = equity * max(0.001, min(0.20, risk_pct))
    qty = risk_dollars / dist
    return max(0.0, float(qty))


def apply_rr_levels(
    entry: float,
    stop: float | None,
    take_profit: float | None,
    rr_default: float = 2.0,
) -> dict[str, Any]:
    """Ensure take-profit ~ rr * risk if missing."""
    if stop is None or entry <= 0:
        return {"entry": entry, "stop_loss": stop, "take_profit": take_profit}
    risk = abs(entry - stop)
    if risk <= 0:
        return {"entry": entry, "stop_loss": stop, "take_profit": take_profit}
    if take_profit is None:
        # long
        if stop < entry:
            take_profit = entry + rr_default * risk
        else:
            take_profit = entry - rr_default * risk
    return {"entry": entry, "stop_loss": stop, "take_profit": take_profit, "rr": rr_default}


def daily_loss_hit(equity_start: float | None, equity_now: float, limit_pct: float) -> bool:
    if equity_start is None or equity_start <= 0 or limit_pct <= 0:
        return False
    dd = (equity_now - equity_start) / equity_start
    # limit_pct may be percent (e.g. 5) or fraction (e.g. 0.05)
    lim = abs(limit_pct) / 100.0 if limit_pct > 1 else abs(limit_pct)
    return dd <= -lim
