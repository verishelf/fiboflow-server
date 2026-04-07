"""Lightweight backtest helpers — benchmark curves and metric bundles (not a full exchange sim)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from qengine.analytics.metrics import backtest_series_metrics


def simple_long_only_backtest(
    df: pd.DataFrame,
    *,
    horizon: int = 3,
    initial: float = 100_000.0,
) -> dict[str, Any]:
    """
    Buy-and-hold forward-return benchmark over `horizon` bars (log return per step).
    For strategy-specific sims, wire labeled signals into a dedicated engine later.
    """
    if df is None or len(df) < horizon + 5:
        return {"error": "insufficient_bars", "metrics": {}}
    d = df.rename(columns={c: c.lower() for c in df.columns})
    c = d["close"].astype(float)
    pct = (c.shift(-horizon) / c - 1.0).replace([np.inf, -np.inf], np.nan).dropna()
    if len(pct) < 10:
        return {"error": "insufficient_returns", "metrics": {}}
    r = [min(max(float(x), -0.95), 3.0) for x in pct.tolist()]
    mult = np.cumprod([1.0 + x for x in r])
    equity = (initial * mult).tolist()
    metrics = backtest_series_metrics(equity, returns=r)
    return {
        "horizon": horizon,
        "n_steps": len(r),
        "final_equity": round(float(equity[-1]), 2),
        "metrics": metrics,
    }
