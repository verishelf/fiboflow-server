"""Fibonacci retracement helpers for scanner — swing levels, proximity boolean."""

from __future__ import annotations

import numpy as np
import pandas as pd

from fibonacci import price_in_fib_zone, retracement_zones


def df_to_arrays(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    d = df.rename(columns={c: c.lower() for c in df.columns})
    highs = d["high"].astype(float).values
    lows = d["low"].astype(float).values
    closes = d["close"].astype(float).values
    return highs, lows, closes


def near_fib_zone_from_df(df: pd.DataFrame, *, prox_threshold: float = 0.22) -> tuple[bool, float, dict[str, float]]:
    """
    near_fib_zone True if proximity score to 38.2/50/61.8 exceeds threshold.
    Returns (near_fib_zone, proximity 0..1, levels dict subset).
    """
    if df is None or len(df) < 20:
        return False, 0.0, {}
    highs, lows, closes = df_to_arrays(df)
    levels = retracement_zones(closes, highs, lows, lookback=min(40, len(closes) - 2))
    price = float(closes[-1])
    _, prox = price_in_fib_zone(price, levels, band_pct=0.002)
    near = prox >= prox_threshold
    pocket = {
        "swing_high": levels.swing_high,
        "swing_low": levels.swing_low,
        "fib_382": levels.levels["0.382"],
        "fib_500": levels.levels["0.5"],
        "fib_618": levels.levels["0.618"],
    }
    return near, float(prox), pocket
