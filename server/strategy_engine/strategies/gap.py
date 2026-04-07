"""Gap: gap vs prior session close (proxy: last 390 bars ~ 1 day on 1m)."""

from __future__ import annotations

import pandas as pd

from strategy_engine.types import StrategySignal

from ._common import hold, need_rows


def evaluate(df: pd.DataFrame, ind: dict) -> StrategySignal:
    sid = "gap"
    if not need_rows(df, 400):
        return hold(sid, "insufficient_bars")
    c = df["close"].astype(float)
    o = df["open"].astype(float) if "open" in df.columns else c
    last = float(c.iloc[-1])
    open_now = float(o.iloc[-1])
    # ~prior day close: bar 390 bars back on 1m
    look = min(390, len(c) - 1)
    prev_close = float(c.iloc[-look - 1])
    gap_pct = (open_now - prev_close) / max(abs(prev_close), 1e-9) * 100.0
    vr = float(ind.get("volume_ratio") or 1.0)
    if abs(gap_pct) < 2.0:
        return StrategySignal(sid, "HOLD", 25.0, last, meta={"gap_pct": gap_pct, "note": "small_gap"})
    if gap_pct > 2 and vr >= 1.1:
        return StrategySignal(
            sid,
            "BUY",
            min(80.0, 50.0 + abs(gap_pct)),
            entry=last,
            meta={"gap_pct": gap_pct, "volume_ratio": vr, "bias": "gap_up"},
        )
    if gap_pct < -2 and vr >= 1.1:
        return StrategySignal(
            sid,
            "SELL",
            min(78.0, 50.0 + abs(gap_pct)),
            entry=last,
            meta={"gap_pct": gap_pct, "volume_ratio": vr, "bias": "gap_down"},
        )
    return StrategySignal(sid, "HOLD", 30.0, last, meta={"gap_pct": gap_pct})
