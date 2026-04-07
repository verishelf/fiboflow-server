"""Lightweight historical sweep for strategy win-rate / PnL (per-symbol)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from strategy_engine.indicators_extended import last_values
from strategy_engine.strategies import STRATEGY_REGISTRY
from strategy_engine.types import StrategySignal


def run_simple_backtest(
    df: pd.DataFrame,
    strategy_keys: list[str],
    *,
    forward_bars: int = 10,
) -> dict[str, Any]:
    """
    Walk forward: at each bar run strategies on history up to t; measure if forward return
    aligns with signal direction. Simplified — not fill-accurate.
    """
    if df is None or len(df) < 80:
        return {"error": "insufficient_bars", "trades": 0, "win_rate": None}
    wins = 0
    total = 0
    pnl = 0.0
    closes = df["close"].astype(float).values
    for t in range(60, len(df) - forward_bars - 1):
        hist = df.iloc[: t + 1].copy()
        ind = last_values(hist)
        for key in strategy_keys:
            fn = STRATEGY_REGISTRY.get(key)
            if not fn:
                continue
            sig: StrategySignal = fn(hist, ind)
            if sig.signal == "HOLD":
                continue
            fut = float(closes[t + forward_bars]) - float(closes[t])
            ret = fut / max(abs(float(closes[t])), 1e-9)
            if sig.signal == "BUY":
                total += 1
                if ret > 0.001:
                    wins += 1
                    pnl += float(fut)
                else:
                    pnl += float(fut)
            elif sig.signal == "SELL":
                total += 1
                if ret < -0.001:
                    wins += 1
                    pnl -= float(fut)
                else:
                    pnl -= float(fut)
    wr = (wins / total) if total else None
    return {
        "trades": total,
        "wins": wins,
        "win_rate": round(wr, 4) if wr is not None else None,
        "pnl_proxy": round(pnl, 4),
    }
