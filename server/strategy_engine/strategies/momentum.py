"""Momentum: RSI bands + MACD crossover + volume."""

from __future__ import annotations

import pandas as pd

from strategy_engine.types import StrategySignal

from ._common import hold, need_rows


def evaluate(df: pd.DataFrame, ind: dict) -> StrategySignal:
    sid = "momentum"
    if not need_rows(df, 30):
        return hold(sid, "insufficient_bars")
    rsi = float(ind.get("rsi_14") or 50)
    vr = float(ind.get("volume_ratio") or 1.0)
    cross_up = bool(ind.get("macd_cross_up"))
    cross_down = bool(ind.get("macd_cross_down"))
    last = float(df["close"].astype(float).iloc[-1])
    if rsi > 60 and vr >= 1.05 and cross_up:
        return StrategySignal(
            sid,
            "BUY",
            min(90.0, 55.0 + (rsi - 50) * 0.8),
            entry=last,
            meta={"rsi": rsi, "volume_ratio": vr, "macd": "cross_up"},
        )
    if rsi < 40 and vr >= 1.05 and cross_down:
        return StrategySignal(
            sid,
            "SELL",
            min(88.0, 55.0 + (50 - rsi) * 0.8),
            entry=last,
            meta={"rsi": rsi, "volume_ratio": vr, "macd": "cross_down"},
        )
    if rsi > 70 and cross_down:
        return StrategySignal(sid, "SELL", 62.0, last, meta={"rsi": rsi, "exit": "rsi_reversal"})
    if rsi < 30 and cross_up:
        return StrategySignal(sid, "BUY", 60.0, last, meta={"rsi": rsi, "exit": "rsi_reversal"})
    return StrategySignal(sid, "HOLD", 30.0, last, meta={"rsi": rsi})
