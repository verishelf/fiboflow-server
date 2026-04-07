"""RSI, MACD, ADX, volume helpers on OHLCV DataFrames — used by strategy modules."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from indicators import rsi as rsi_series


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def macd(
    close: pd.Series,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Returns (macd_line, signal_line, histogram)."""
    f = ema(close, fast)
    s = ema(close, slow)
    m = f - s
    sig = ema(m, signal)
    hist = m - sig
    return m, sig, hist


def adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Wilder ADX; expects columns high, low, close (lowercase)."""
    if df is None or len(df) < period + 5:
        return pd.Series(dtype=float)
    d = df.copy()
    d.columns = [str(x).lower() for x in d.columns]
    for c in ("high", "low", "close"):
        if c not in d.columns:
            return pd.Series(dtype=float)
    h, lo, c = d["high"].astype(float), d["low"].astype(float), d["close"].astype(float)
    tr = pd.concat([h - lo, (h - c.shift(1)).abs(), (lo - c.shift(1)).abs()], axis=1).max(axis=1)
    up = h.diff()
    down = -lo.diff()
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    atr = tr.ewm(alpha=1.0 / period, adjust=False).mean()
    plus_di = 100 * pd.Series(plus_dm, index=d.index).ewm(alpha=1.0 / period, adjust=False).mean() / atr.replace(0, np.nan)
    minus_di = 100 * pd.Series(minus_dm, index=d.index).ewm(alpha=1.0 / period, adjust=False).mean() / atr.replace(0, np.nan)
    dx = (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan) * 100
    adx_s = dx.ewm(alpha=1.0 / period, adjust=False).mean()
    return adx_s.fillna(0.0)


def last_values(df: pd.DataFrame) -> dict[str, Any]:
    """Snapshot of RSI, MACD, ADX, volume ratio at last bar."""
    if df is None or df.empty or "close" not in df.columns:
        return {}
    c = df["close"].astype(float)
    v = df["volume"].astype(float) if "volume" in df.columns else pd.Series(1.0, index=c.index)
    out: dict[str, Any] = {}
    out["rsi_14"] = float(rsi_series(c, 14).iloc[-1]) if len(c) >= 15 else 50.0
    m, sig, hist = macd(c)
    out["macd"] = float(m.iloc[-1])
    out["macd_signal"] = float(sig.iloc[-1])
    out["macd_hist"] = float(hist.iloc[-1])
    out["macd_cross_up"] = bool(len(m) >= 2 and m.iloc[-2] <= sig.iloc[-2] and m.iloc[-1] > sig.iloc[-1])
    out["macd_cross_down"] = bool(len(m) >= 2 and m.iloc[-2] >= sig.iloc[-2] and m.iloc[-1] < sig.iloc[-1])
    dlow = df.copy()
    dlow.columns = [str(x).lower() for x in dlow.columns]
    adx_s = adx(dlow, 14)
    if not adx_s.empty:
        out["adx"] = float(adx_s.iloc[-1])
    else:
        out["adx"] = 0.0
    vma = v.rolling(20, min_periods=5).mean().iloc[-1]
    out["volume"] = float(v.iloc[-1])
    out["volume_ma20"] = float(vma) if vma and vma > 0 else float(v.iloc[-1])
    out["volume_ratio"] = float(v.iloc[-1] / vma) if vma and vma > 0 else 1.0
    return out
