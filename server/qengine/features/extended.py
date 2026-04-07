"""Extra features on top of `indicators.compute_indicators` — VWAP proxy, EMA ribbon, volume quantile."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def compute_extended_features(
    df: pd.DataFrame,
    *,
    ind: Any | None = None,
) -> dict[str, float]:
    """Scalar feature dict for logging / future model versions (non-breaking vs FEATURE_ORDER)."""
    out: dict[str, float] = {}
    if df is None or len(df) < 30:
        return out
    d = df.rename(columns={c: c.lower() for c in df.columns})
    c = d["close"].astype(float)
    h = d["high"].astype(float)
    lo = d["low"].astype(float)
    v = d["volume"].astype(float)
    n = len(c)

    typical = (h + lo + c) / 3.0
    vwap_proxy = float((typical * v).rolling(min(48, n), min_periods=5).sum().iloc[-1] / (v.rolling(min(48, n), min_periods=5).sum().iloc[-1] + 1e-12))
    last = float(c.iloc[-1])
    out["vwap_distance_pct"] = round((last / vwap_proxy - 1.0) * 100.0, 4) if vwap_proxy else 0.0

    for span in (9, 21, 34):
        if n >= span:
            ema = c.ewm(span=span, adjust=False).mean().iloc[-1]
            out[f"ema_{span}_dist_pct"] = round((last / float(ema) - 1.0) * 100.0, 4) if ema else 0.0

    vma = v.rolling(20, min_periods=5).mean()
    vol_last = float(v.iloc[-1])
    vm = float(vma.iloc[-1]) if vma.iloc[-1] == vma.iloc[-1] else vol_last
    recent = v.iloc[-min(48, n) :]
    vq = float((recent < vol_last).mean()) if len(recent) else 0.5
    out["volume_quantile"] = round(vq, 4)
    out["volume_z"] = round((vol_last - vm) / (v.iloc[-20:].std() + 1e-9), 4) if n >= 20 else 0.0

    if ind is not None and hasattr(ind, "ma_50"):
        m50 = float(getattr(ind, "ma_50", last))
        m200 = float(getattr(ind, "ma_200", m50))
        out["trend_strength"] = round(abs(m50 / (m200 or 1e-9) - 1.0) * 100.0, 4)

    er_num = abs(c.diff()).rolling(10, min_periods=3).sum()
    er_den = (c - c.shift(10)).abs().rolling(10, min_periods=3).sum()
    er = er_num.iloc[-1] / (er_den.iloc[-1] + 1e-12) if er_den.iloc[-1] == er_den.iloc[-1] else 1.0
    out["efficiency_ratio_10"] = round(float(np.clip(er, 0.0, 1.0)), 4)

    return out
