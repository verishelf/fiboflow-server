"""Smoke tests for position sizing and risk bounds (order execution path)."""

from __future__ import annotations

import math

from risk_manager import (
    ATR_STOP_CEIL,
    ATR_STOP_FLOOR,
    adjusted_risk_pct,
    clamp_buy_qty_for_equity,
    equity_for_position_sizing,
    shares_for_risk,
)


def test_adjusted_risk_pct_bounds() -> None:
    assert adjusted_risk_pct(0.01, None, None) == 0.01
    assert adjusted_risk_pct(0.5, 0.62, 0.0) == 0.2  # clamp high
    assert adjusted_risk_pct(0.002, 0.45, 0.09) < 0.01  # drawdown + low win = reduced


def test_equity_for_position_sizing_uses_min_with_buying_power() -> None:
    assert equity_for_position_sizing(10_000.0, 5_000.0) == 5_000.0
    assert equity_for_position_sizing(10_000.0, None) == 10_000.0


def test_shares_for_risk_zero_when_bad_inputs() -> None:
    assert shares_for_risk(1000, 0.01, 0) == 0.0
    assert shares_for_risk(0, 0.01, 50.0) == 0.0


def test_shares_for_risk_atr_widens_stop() -> None:
    base = shares_for_risk(10_000, 0.01, 100.0, stop_pct=0.012, atr_pct=None)
    with_atr = shares_for_risk(10_000, 0.01, 100.0, stop_pct=0.012, atr_pct=0.10)
    assert with_atr < base


def test_shares_for_risk_atr_clamped_to_floor_ceil() -> None:
    tiny = shares_for_risk(10_000, 0.01, 100.0, stop_pct=0.005, atr_pct=0.0001)
    huge = shares_for_risk(10_000, 0.01, 100.0, stop_pct=0.005, atr_pct=0.50)
    mid = shares_for_risk(10_000, 0.01, 100.0, stop_pct=0.005, atr_pct=0.02)
    assert mid <= tiny
    assert mid >= huge


def test_clamp_buy_qty_respects_exposure() -> None:
    q = clamp_buy_qty_for_equity(
        qty=1_000,
        price=10.0,
        equity=1_000.0,
        existing_notional_for_symbol=0.0,
        max_asset_pct=0.10,
    )
    assert math.isclose(q * 10.0, 100.0, rel_tol=0, abs_tol=1e-3)


def test_atr_stop_constants() -> None:
    assert ATR_STOP_FLOOR < ATR_STOP_CEIL
