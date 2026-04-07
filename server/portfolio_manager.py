"""Cap concentration: skip new entry if symbol already exceeds max equity share."""

from __future__ import annotations

from symbols import symbols_same_instrument


def position_market_value(positions: list[dict], symbol: str) -> float:
    for p in positions:
        if symbols_same_instrument(str(p.get("symbol", "")), symbol):
            try:
                return float(p.get("market_value", 0) or 0)
            except (TypeError, ValueError):
                return 0.0
    return 0.0


def allows_new_entry(
    *,
    symbol: str,
    positions: list[dict],
    equity: float,
    planned_notional: float,
    max_asset_pct: float = 0.35,
) -> tuple[bool, str]:
    if equity <= 0:
        return False, "no_equity"
    existing = position_market_value(positions, symbol)
    total_after = existing + max(0.0, planned_notional)
    if total_after / equity > max_asset_pct + 1e-6:
        return False, f"concentration>{max_asset_pct:.0%}"
    return True, "ok"
