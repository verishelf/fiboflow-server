"""Standard (MA + RSI), Fibonacci zone, and hybrid strategies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

from ai_model import hybrid_probability, signal_from_probability
from fibonacci import fib_proximity_for_signal, price_in_fib_zone, retracement_zones

Signal = Literal["BUY", "SELL", "HOLD"]


@dataclass
class StrategyOutput:
    signal: Signal
    strategy: str
    meta: dict


def _ma(series: np.ndarray, window: int) -> np.ndarray:
    if len(series) < window:
        return np.array([])
    c = np.cumsum(np.insert(series, 0, 0))
    out = (c[window:] - c[:-window]) / window
    return out


def _rsi(closes: np.ndarray, period: int = 14) -> float:
    if len(closes) < period + 1:
        return 50.0
    delta = np.diff(closes)
    gains = np.where(delta > 0, delta, 0.0)
    losses = np.where(delta < 0, -delta, 0.0)
    ag = float(np.mean(gains[-period:]))
    al = float(np.mean(losses[-period:]))
    if al == 0:
        return 100.0 if ag > 0 else 50.0
    rs = ag / al
    return float(100.0 - (100.0 / (1.0 + rs)))


def standard_strategy(closes: np.ndarray, highs: np.ndarray, lows: np.ndarray) -> StrategyOutput:
    fast = _ma(closes, 9)
    slow = _ma(closes, 21)
    if fast.size == 0 or slow.size == 0:
        return StrategyOutput("HOLD", "standard", {"reason": "insufficient_bars"})

    f, s_last = float(fast[-1]), float(slow[-1])
    prev_f, prev_s = float(fast[-2]), float(slow[-2])
    rsi = _rsi(closes, 14)

    buy_cross = prev_f <= prev_s and f > s_last and rsi < 65
    sell_cross = prev_f >= prev_s and f < s_last and rsi > 35

    sig: Signal = "HOLD"
    if buy_cross:
        sig = "BUY"
    elif sell_cross:
        sig = "SELL"

    trend = np.clip((f - s_last) / max(abs(s_last), 1e-9), -1.0, 1.0)
    return StrategyOutput(
        sig,
        "standard",
        {"fast_ma": f, "slow_ma": s_last, "rsi": rsi, "trend": float(trend)},
    )


def fibonacci_strategy(closes: np.ndarray, highs: np.ndarray, lows: np.ndarray) -> StrategyOutput:
    price = float(closes[-1])
    levels = retracement_zones(closes, highs, lows)
    prox, near_level, bias = fib_proximity_for_signal(price, levels)

    rsi = _rsi(closes, 14)
    sig: Signal = "HOLD"
    if bias == "long" and prox > 0.35 and rsi < 62:
        sig = "BUY"
    elif bias == "short" and prox > 0.35 and rsi > 38:
        sig = "SELL"

    return StrategyOutput(
        sig,
        "fibonacci",
        {
            "fib_proximity": prox,
            "near_level": near_level,
            "swing_high": levels.swing_high,
            "swing_low": levels.swing_low,
            "rsi": rsi,
        },
    )


def hybrid_strategy(closes: np.ndarray, highs: np.ndarray, lows: np.ndarray) -> StrategyOutput:
    std = standard_strategy(closes, highs, lows)
    fib = fibonacci_strategy(closes, highs, lows)
    levels = retracement_zones(closes, highs, lows)
    price = float(closes[-1])
    _, prox = price_in_fib_zone(price, levels)

    trend = float(std.meta.get("trend", 0.0))
    rsi = float(std.meta.get("rsi", 50.0))
    std_vote = 1 if std.signal == "BUY" else (-1 if std.signal == "SELL" else 0)
    fib_vote = 1 if fib.signal == "BUY" else (-1 if fib.signal == "SELL" else 0)

    p = hybrid_probability(trend, rsi, prox, std_vote, fib_vote)
    sig_s = signal_from_probability(p)
    sig: Signal = sig_s  # type: ignore[assignment]

    return StrategyOutput(
        sig,
        "hybrid",
        {
            "probability": p,
            "standard": std.signal,
            "fibonacci": fib.signal,
            "trend": trend,
            "rsi": rsi,
            "fib_proximity": prox,
        },
    )
