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


def _mtf_bias_from_closes(closes: np.ndarray) -> tuple[bool | None, dict]:
    """Cheap MTF approximation when only one timeframe is available.

    Builds two longer-term moving averages from the same series and reports
    whether the slow MA is rising and price sits above it. Returns:
        (bull|None, meta) where bull=None means insufficient bars and the
        caller should treat MTF as neutral (do not block).
    """
    n = int(closes.size)
    if n < 60:
        return None, {"htf_bars": n, "htf_reason": "insufficient_bars"}
    sma50 = float(np.mean(closes[-50:]))
    if n >= 200:
        sma200 = float(np.mean(closes[-200:]))
    else:
        sma200 = float(np.mean(closes[: max(20, n // 2)]))
    sma50_prev = float(np.mean(closes[-55:-5])) if n >= 55 else sma50
    rising = sma50 >= sma50_prev
    above = float(closes[-1]) >= sma50
    bull = bool(above and rising and sma50 >= sma200)
    return bull, {
        "htf_sma50": sma50,
        "htf_sma200": sma200,
        "htf_above_sma50": above,
        "htf_sma50_rising": rising,
    }


def _flat_regime(closes: np.ndarray, highs: np.ndarray, lows: np.ndarray) -> tuple[bool, dict]:
    """Detect a flat/chop regime that should disqualify trend-following BUYs.

    Mirrors `market_regime.detect_regime` but works on numpy arrays so the
    strategy module stays free of pandas. Flat ≡ low MA slope AND non-volatile
    ATR%. Trend-following + Fibonacci on chop is a known PnL leak.
    """
    n = int(closes.size)
    if n < 25:
        return False, {"regime": "unknown", "regime_reason": "insufficient_bars"}
    ma20 = np.convolve(closes, np.ones(20) / 20.0, mode="valid")
    if ma20.size < 6:
        slope = 0.0
    else:
        slope = float((ma20[-1] - ma20[-5]) / max(abs(float(closes[-1])), 1e-9))
    h = highs[-15:].astype(float)
    low = lows[-15:].astype(float)
    c = closes[-15:].astype(float)
    if h.size < 2:
        tr = np.array([0.0])
    else:
        prev_c = np.concatenate(([c[0]], c[:-1]))
        tr = np.maximum.reduce([h - low, np.abs(h - prev_c), np.abs(low - prev_c)])
    atr = float(np.mean(tr[-14:])) if tr.size else 0.0
    atr_pct = atr / float(closes[-1]) if closes[-1] else 0.0

    is_flat = abs(slope) < 0.0015 and atr_pct < 0.012
    return is_flat, {
        "regime": "FLAT" if is_flat else ("VOLATILE" if atr_pct > 0.035 else "TRENDING"),
        "ma_slope": slope,
        "regime_atr_pct": atr_pct,
    }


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

    p = hybrid_probability(trend, rsi, prox, std_vote, fib_vote, closes=closes)
    sig_s = signal_from_probability(p)
    sig: Signal = sig_s  # type: ignore[assignment]

    # --- BUY gates ---------------------------------------------------------
    # Trend-following + Fib on chop bleeds money via false breakouts and
    # whipsaws. Require both an MTF agreement (slow MA rising and above its
    # long average) and a non-flat regime before letting a BUY through; if
    # either gate fails we downgrade to HOLD. SELL/HOLD are unaffected because
    # exits should never be slowed down by trend filters.
    mtf_bull, mtf_meta = _mtf_bias_from_closes(closes)
    mtf_ok = True if mtf_bull is None else bool(mtf_bull)
    is_flat, regime_meta = _flat_regime(closes, highs, lows)

    gated_reason = None
    if sig == "BUY":
        if not mtf_ok:
            gated_reason = "mtf_not_bull"
            sig = "HOLD"
        elif is_flat:
            gated_reason = "regime_flat"
            sig = "HOLD"

    meta = {
        "probability": p,
        "standard": std.signal,
        "fibonacci": fib.signal,
        "trend": trend,
        "rsi": rsi,
        "fib_proximity": prox,
        "mtf_ok": mtf_ok,
        **mtf_meta,
        **regime_meta,
    }
    if gated_reason:
        meta["downgraded_to_hold"] = gated_reason

    return StrategyOutput(sig, "hybrid", meta)
