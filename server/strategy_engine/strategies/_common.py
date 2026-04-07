from __future__ import annotations

import pandas as pd

from strategy_engine.types import StrategySignal


def hold(sid: str, reason: str) -> StrategySignal:
    return StrategySignal(strategy_id=sid, signal="HOLD", confidence=0.0, meta={"reason": reason})


def need_rows(df: pd.DataFrame, n: int) -> bool:
    return df is not None and len(df) >= n
