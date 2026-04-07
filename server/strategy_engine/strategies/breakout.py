"""Breakout: resistance/support from 20-bar window, ADX trend filter, 2:1 R:R."""

from __future__ import annotations

import pandas as pd

from strategy_engine.types import StrategySignal

from ._common import hold, need_rows


def evaluate(df: pd.DataFrame, ind: dict) -> StrategySignal:
    sid = "breakout"
    if not need_rows(df, 25):
        return hold(sid, "insufficient_bars")
    d = df.copy()
    d.columns = [str(c).lower() for c in d.columns]
    c = d["close"].astype(float)
    h = d["high"].astype(float)
    lo = d["low"].astype(float)
    v = d["volume"].astype(float) if "volume" in d.columns else pd.Series(1.0, index=c.index)
    last = float(c.iloc[-1])
    win = min(20, len(c) - 1)
    resistance = float(h.iloc[-win:].max())
    support = float(lo.iloc[-win:].min())
    adx = float(ind.get("adx") or 0)
    vol_ratio = float(ind.get("volume_ratio") or 1.0)
    rng = max(resistance - support, last * 1e-6)
    if adx < 25:
        return StrategySignal(
            sid,
            "HOLD",
            40.0,
            last,
            meta={"adx": adx, "note": "adx_below_25"},
        )
    # Break above resistance with volume
    if last > resistance and vol_ratio >= 1.2:
        sl = support
        risk = max(last - sl, last * 0.002)
        tp = last + 2.0 * risk
        return StrategySignal(
            sid,
            "BUY",
            min(88.0, 60.0 + adx * 0.4),
            entry=last,
            stop_loss=sl,
            take_profit=tp,
            meta={"resistance": resistance, "support": support, "volume_ratio": vol_ratio},
        )
    # Break below support
    if last < support and vol_ratio >= 1.1:
        sl = resistance
        risk = max(sl - last, last * 0.002)
        tp = last - 2.0 * risk
        return StrategySignal(
            sid,
            "SELL",
            min(85.0, 55.0 + adx * 0.35),
            entry=last,
            stop_loss=sl,
            take_profit=tp,
            meta={"resistance": resistance, "support": support},
        )
    return StrategySignal(sid, "HOLD", 35.0, last, meta={"resistance": resistance, "support": support})
