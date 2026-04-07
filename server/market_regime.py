"""Market regime: TRENDING | RANGING | VOLATILE from ATR% and MA slope."""

from __future__ import annotations

from typing import Literal

import pandas as pd

from indicators import true_range

Regime = Literal["TRENDING", "RANGING", "VOLATILE"]


def detect_regime(df: pd.DataFrame) -> dict[str, float | str]:
    if df is None or len(df) < 25:
        return {"regime": "RANGING", "atr_pct": 0.0, "ma_slope": 0.0}
    d = df.rename(columns={c: c.lower() for c in df.columns})
    c = d["close"].astype(float)
    h = d["high"].astype(float)
    low = d["low"].astype(float)
    tr = true_range(h, low, c)
    atr = tr.rolling(14, min_periods=5).mean().iloc[-1]
    atr_pct = float(atr / c.iloc[-1]) if c.iloc[-1] else 0.0
    ma20 = c.rolling(20, min_periods=10).mean()
    slope = 0.0
    if len(ma20) >= 6:
        slope = float((ma20.iloc[-1] - ma20.iloc[-5]) / max(abs(c.iloc[-1]), 1e-9))

    if atr_pct > 0.035:
        regime: Regime = "VOLATILE"
    elif abs(slope) > 0.0015:
        regime = "TRENDING"
    else:
        regime = "RANGING"
    return {"regime": regime, "atr_pct": atr_pct, "ma_slope": slope}
