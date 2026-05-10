"""Lightweight score from trend, RSI, and Fibonacci proximity — no external ML."""

from __future__ import annotations

import numpy as np


def _efficiency_ratio_close(closes: np.ndarray, period: int = 10) -> float | None:
    """Kaufman-style efficiency ratio on closing prices (0=directionless, 1=smooth trend)."""
    if closes is None or len(closes) < period + 2:
        return None
    c = np.asarray(closes, dtype=float)
    sl = c[-(period + 1) :]
    net = abs(float(sl[-1] - sl[0]))
    path = float(np.sum(np.abs(np.diff(sl))))
    if path <= 1e-12:
        return None
    return float(np.clip(net / path, 0.0, 1.0))


def _extended_signal_nudge(
    er: float | None,
    trend: float,
    std_vote: int,
    fib_vote: int,
) -> float:
    """Small adjustment aligned with trend when price path is efficient; damp when choppy."""
    if er is None:
        return 0.0
    vote = (std_vote + fib_vote) / 2.0
    align = 1.0 if (trend > 0.08 and vote >= 0) or (trend < -0.08 and vote <= 0) else 0.65
    # er high → trending; nudge toward directional probability
    mag = (er - 0.45) * 0.06 * align
    if abs(trend) < 0.05:
        mag *= 0.5
    return max(-0.04, min(0.04, mag))


def hybrid_probability(
    trend: float,
    rsi: float,
    fib_proximity: float,
    standard_signal: int,
    fib_signal: int,
    *,
    closes: np.ndarray | None = None,
    extended_features: dict[str, float] | None = None,
) -> float:
    """
    trend: -1 bearish .. 1 bullish (from MA gap normalized)
    rsi: 0..100
    fib_proximity: 0..1
    standard_signal / fib_signal: -1 SELL, 0 HOLD, 1 BUY
    Returns 0..1 where 0.5 is neutral; >0.55 leans long, <0.45 short.

    When ``closes`` is long enough, an efficiency-ratio term nudges probability in trending
    alignment. Optional ``extended_features`` (e.g. from qengine extended feature dict) can
    supply ``efficiency_ratio_10`` to skip recomputation.
    """
    rsi_bull = 1.0 - abs(rsi - 50.0) / 50.0  # favors RSI near 50 (room to run) — tweak: oversold lift
    if rsi < 32:
        rsi_bull = min(1.0, rsi_bull + 0.15)
    if rsi > 68:
        rsi_bull = max(0.0, rsi_bull - 0.15)

    vote = (standard_signal + fib_signal) / 2.0  # -1..1
    trend_part = (trend + 1.0) / 2.0  # 0..1
    fib_part = fib_proximity

    raw = 0.35 * trend_part + 0.25 * rsi_bull + 0.20 * fib_part + 0.20 * ((vote + 1.0) / 2.0)

    er: float | None = None
    if extended_features and "efficiency_ratio_10" in extended_features:
        try:
            er = float(extended_features["efficiency_ratio_10"])
            er = max(0.0, min(1.0, er))
        except (TypeError, ValueError):
            er = None
    if er is None and closes is not None:
        er = _efficiency_ratio_close(closes)
    raw = max(0.0, min(1.0, raw + _extended_signal_nudge(er, trend, standard_signal, fib_signal)))
    return raw


def signal_from_probability(p: float, low: float = 0.44, high: float = 0.56) -> str:
    if p >= high:
        return "BUY"
    if p <= low:
        return "SELL"
    return "HOLD"
