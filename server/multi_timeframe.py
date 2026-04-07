"""Higher-timeframe confirmation for lower-timeframe signals."""

from __future__ import annotations

import pandas as pd
from alpaca.data.timeframe import TimeFrame

from config import Settings
from market_bars import fetch_bars_dataframe


def higher_timeframe_trend_bull(df_htf: pd.DataFrame) -> bool | None:
    """None = not enough data."""
    if df_htf is None or len(df_htf) < 25:
        return None
    d = df_htf.rename(columns={c: c.lower() for c in df_htf.columns})
    c = d["close"].astype(float)
    sma = c.rolling(20, min_periods=10).mean().iloc[-1]
    return bool(c.iloc[-1] >= sma)


def confirm_multi_timeframe_from_htf(
    ltf_signal: str,
    df_htf: pd.DataFrame | None,
) -> tuple[bool, str]:
    """
    LTF signal must align with HTF (1H) bias for BUY/SELL.
    BUY allowed if HTF bullish or unknown; SELL if HTF bearish or unknown.
    """
    htf = higher_timeframe_trend_bull(df_htf)
    if htf is None:
        return True, "htf_neutral_insufficient"
    if ltf_signal == "BUY":
        ok = htf is True
        return ok, "htf_bull_required" if ok else "htf_not_bull"
    if ltf_signal == "SELL":
        ok = htf is False
        return ok, "htf_bear_required" if ok else "htf_not_bear"
    return True, "hold"


def confirm_multi_timeframe(
    symbol: str,
    paper_or_live: str,
    ltf_signal: str,
    settings: Settings,
    *,
    df_htf: pd.DataFrame | None = None,
) -> tuple[bool, str]:
    """If df_htf is provided, skips an extra Alpaca request (use with batched HTF fetch)."""
    htf_df = df_htf
    if htf_df is None:
        htf_df = fetch_bars_dataframe(
            symbol,
            paper_or_live,
            TimeFrame.Hour,
            settings=settings,
            lookback_days=45,
            copy_cached=False,
        )
    return confirm_multi_timeframe_from_htf(ltf_signal, htf_df)
