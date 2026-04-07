"""Lightweight score from trend, RSI, and Fibonacci proximity — no external ML."""

from __future__ import annotations


def hybrid_probability(
    trend: float,
    rsi: float,
    fib_proximity: float,
    standard_signal: int,
    fib_signal: int,
) -> float:
    """
    trend: -1 bearish .. 1 bullish (from MA gap normalized)
    rsi: 0..100
    fib_proximity: 0..1
    standard_signal / fib_signal: -1 SELL, 0 HOLD, 1 BUY
    Returns 0..1 where 0.5 is neutral; >0.55 leans long, <0.45 short.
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
    return max(0.0, min(1.0, raw))


def signal_from_probability(p: float, low: float = 0.44, high: float = 0.56) -> str:
    if p >= high:
        return "BUY"
    if p <= low:
        return "SELL"
    return "HOLD"
