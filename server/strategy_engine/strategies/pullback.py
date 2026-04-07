"""Pullback: trend vs MA + RSI retrace toward 50."""

from __future__ import annotations

import pandas as pd

from strategy_engine.types import StrategySignal

from ._common import hold, need_rows


def evaluate(df: pd.DataFrame, ind: dict) -> StrategySignal:
    sid = "pullback"
    if not need_rows(df, 55):
        return hold(sid, "insufficient_bars")
    c = df["close"].astype(float)
    last = float(c.iloc[-1])
    ma20 = float(c.rolling(20, min_periods=10).mean().iloc[-1])
    ma50 = float(c.rolling(50, min_periods=30).mean().iloc[-1])
    rsi = float(ind.get("rsi_14") or 50)
    cross_up = bool(ind.get("macd_cross_up"))
    uptrend = last > ma50 and ma20 > ma50
    dntrend = last < ma50 and ma20 < ma50
    if uptrend and 45 <= rsi <= 55 and cross_up:
        return StrategySignal(
            sid,
            "BUY",
            74.0,
            entry=last,
            stop_loss=ma50 * 0.99,
            meta={"ma20": ma20, "ma50": ma50, "rsi": rsi},
        )
    if dntrend and 45 <= rsi <= 55 and bool(ind.get("macd_cross_down")):
        return StrategySignal(
            sid,
            "SELL",
            72.0,
            entry=last,
            stop_loss=ma50 * 1.01,
            meta={"ma20": ma20, "ma50": ma50, "rsi": rsi},
        )
    return StrategySignal(sid, "HOLD", 32.0, last, meta={"rsi": rsi, "ma20": ma20, "ma50": ma50})
