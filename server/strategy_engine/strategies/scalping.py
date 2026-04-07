"""Scalping: quick RSI bounce, tight TP/SL on 1m–5m data."""

from __future__ import annotations

import pandas as pd

from indicators import rsi as rsi_series_fn
from strategy_engine.types import StrategySignal

from ._common import hold, need_rows


def evaluate(df: pd.DataFrame, ind: dict) -> StrategySignal:
    sid = "scalping"
    if not need_rows(df, 20):
        return hold(sid, "insufficient_bars")
    c = df["close"].astype(float)
    last = float(c.iloc[-1])
    rsi = float(ind.get("rsi_14") or 50)
    rsi_prev = rsi
    if len(c) >= 16:
        rs = rsi_series_fn(c, 14)
        rsi_prev = float(rs.iloc[-2])
    if rsi_prev <= 32 and rsi > rsi_prev and rsi < 45:
        sl = last * (1 - 0.004)
        tp = last * (1 + 0.007)
        return StrategySignal(
            sid,
            "BUY",
            72.0,
            entry=last,
            stop_loss=sl,
            take_profit=tp,
            meta={"rsi": rsi, "style": "bounce_long"},
        )
    if rsi_prev >= 68 and rsi < rsi_prev and rsi > 55:
        sl = last * (1 + 0.004)
        tp = last * (1 - 0.007)
        return StrategySignal(
            sid,
            "SELL",
            70.0,
            entry=last,
            stop_loss=sl,
            take_profit=tp,
            meta={"rsi": rsi, "style": "bounce_short"},
        )
    return StrategySignal(sid, "HOLD", 25.0, last, meta={"rsi": rsi})
