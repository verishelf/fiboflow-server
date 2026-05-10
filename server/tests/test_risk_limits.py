"""Strategy-engine daily loss and sizing helpers."""

from __future__ import annotations

import math

from strategy_engine.risk_limits import daily_loss_hit, position_size_shares


def test_daily_loss_hit_fraction_limit() -> None:
    assert daily_loss_hit(100.0, 94.0, 0.05) is True
    assert daily_loss_hit(100.0, 96.0, 0.05) is False


def test_daily_loss_hit_percent_limit() -> None:
    assert daily_loss_hit(100.0, 94.0, 5) is True


def test_daily_loss_hit_disabled() -> None:
    assert daily_loss_hit(None, 90.0, 0.05) is False
    assert daily_loss_hit(100.0, 100.0, 0) is False


def test_position_size_shares_smoke() -> None:
    q = position_size_shares(equity=100_000, risk_pct=0.01, entry=100.0, stop=99.0)
    assert q > 0
    assert math.isfinite(q)
