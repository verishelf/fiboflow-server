"""Fibonacci retracement from last swing high / low in bar window."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class FibLevels:
    swing_high: float
    swing_low: float
    levels: dict[str, float]
    direction: str  # "up" swing was up (high after low) else "down"


LEVEL_RATIOS = {
    "0.0": 0.0,
    "0.236": 0.236,
    "0.382": 0.382,
    "0.5": 0.5,
    "0.618": 0.618,
    "0.786": 0.786,
    "1.0": 1.0,
}


def _find_swings(highs: np.ndarray, lows: np.ndarray, lookback: int) -> tuple[float, float, str]:
    """Approximate last swing high/low using rolling extrema."""
    n = len(highs)
    if n < lookback + 2:
        lo = float(np.min(lows))
        hi = float(np.max(highs))
        return hi, lo, "up" if highs[-1] >= highs[0] else "down"

    i_hi = int(np.argmax(highs[-lookback:])) + (n - lookback)
    i_lo = int(np.argmin(lows[-lookback:])) + (n - lookback)
    swing_high = float(highs[i_hi])
    swing_low = float(lows[i_lo])
    direction = "up" if i_hi > i_lo else "down"
    return swing_high, swing_low, direction


def retracement_zones(closes: np.ndarray, highs: np.ndarray, lows: np.ndarray, lookback: int = 40) -> FibLevels:
    hi, lo, direction = _find_swings(highs, lows, min(lookback, len(highs) - 1))
    diff = hi - lo
    if diff <= 0:
        diff = max(float(np.mean(closes) * 0.01), 1e-6)

    if direction == "up":
        # Retracement down from high toward low
        base, other = hi, lo
        levels = {name: base - r * (base - other) for name, r in LEVEL_RATIOS.items()}
    else:
        base, other = lo, hi
        levels = {name: base + r * (other - base) for name, r in LEVEL_RATIOS.items()}

    return FibLevels(swing_high=hi, swing_low=lo, levels=levels, direction=direction)


def price_in_fib_zone(price: float, levels: FibLevels, band_pct: float = 0.0015) -> tuple[str | None, float]:
    """
    Return nearest key zone (38.2 / 50 / 61.8) and normalized proximity 0..1 (1 = on level).
    """
    targets = ("0.382", "0.5", "0.618")
    best_key: str | None = None
    best_prox = 0.0
    for k in targets:
        lv = levels.levels[k]
        dist = abs(price - lv) / max(price, 1e-9)
        prox = max(0.0, 1.0 - dist / band_pct)
        if prox > best_prox:
            best_prox = prox
            best_key = k
    return best_key, best_prox


def fib_proximity_for_signal(price: float, levels: FibLevels) -> tuple[float, str | None, str]:
    """Proximity to 38.2/50/61.8 plus coarse long/short bias from swing structure."""
    near_key, prox = price_in_fib_zone(price, levels)
    z_382 = levels.levels["0.382"]
    z_618 = levels.levels["0.618"]
    z_mid = (z_382 + z_618) / 2.0
    lo = min(z_382, z_618)
    hi = max(z_382, z_618)

    if levels.direction == "up":
        in_pullback = lo * 0.998 <= price <= hi * 1.005
        bias = "long" if in_pullback or price < z_mid else "short"
    else:
        in_pullback = lo * 0.995 <= price <= hi * 1.002
        bias = "short" if in_pullback or price > z_mid else "long"

    return prox, near_key, bias
