"""Range: ADX < 20, buy support / sell resistance."""

from __future__ import annotations

import pandas as pd

from strategy_engine.types import StrategySignal

from ._common import hold, need_rows


def evaluate(df: pd.DataFrame, ind: dict) -> StrategySignal:
    sid = "range"
    if not need_rows(df, 25):
        return hold(sid, "insufficient_bars")
    d = df.copy()
    d.columns = [str(x).lower() for x in d.columns]
    c = d["close"].astype(float)
    h = d["high"].astype(float)
    lo = d["low"].astype(float)
    last = float(c.iloc[-1])
    win = min(20, len(c) - 1)
    hi = float(h.iloc[-win:].max())
    lo_s = float(lo.iloc[-win:].min())
    adx = float(ind.get("adx") or 99)
    mid = (hi + lo_s) / 2
    if adx >= 20:
        return StrategySignal(sid, "HOLD", 35.0, last, meta={"adx": adx, "note": "not_ranging"})
    if last <= lo_s + (hi - lo_s) * 0.15:
        return StrategySignal(
            sid,
            "BUY",
            68.0,
            entry=last,
            stop_loss=lo_s * 0.998,
            take_profit=hi * 0.998,
            meta={"support": lo_s, "resistance": hi, "adx": adx},
        )
    if last >= hi - (hi - lo_s) * 0.15:
        return StrategySignal(
            sid,
            "SELL",
            66.0,
            entry=last,
            stop_loss=hi * 1.002,
            take_profit=lo_s * 1.002,
            meta={"support": lo_s, "resistance": hi, "adx": adx},
        )
    return StrategySignal(sid, "HOLD", 28.0, last, meta={"mid": mid, "adx": adx})
