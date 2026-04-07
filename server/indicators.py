"""Technical indicators on OHLCV pandas DataFrames — RSI, MAs, trend, volume spike."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class IndicatorSnapshot:
    rsi_14: float
    ma_50: float
    ma_200: float
    trend_up: bool
    trend_down: bool
    golden_cross: bool
    death_cross: bool
    volume_spike: bool
    volume_ratio: float
    atr_14_pct: float


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta).where(delta < 0, 0.0)
    avg_g = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_l = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_g / avg_l.replace(0, np.nan)
    out = 100.0 - (100.0 / (1.0 + rs))
    return out.fillna(50.0)


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev).abs(),
            (low - prev).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr


def compute_indicators(df: pd.DataFrame, *, rsi_period: int = 14, vol_lookback: int = 20) -> IndicatorSnapshot | None:
    if df is None or len(df) < max(30, vol_lookback + 2):
        return None
    need = {"open", "high", "low", "close", "volume"}
    if not need.issubset(df.columns.str.lower()):
        df = df.rename(columns={c: c.lower() for c in df.columns})
    c = df["close"].astype(float)
    h = df["high"].astype(float)
    lo = df["low"].astype(float)
    v = df["volume"].astype(float)

    r = float(rsi(c, rsi_period).iloc[-1])
    ma50_s = c.rolling(50, min_periods=30).mean()
    ma200_s = c.rolling(200, min_periods=50).mean()
    ma50 = float(ma50_s.iloc[-1])
    ma200 = float(ma200_s.iloc[-1]) if not np.isnan(ma200_s.iloc[-1]) else ma50

    ma50_prev = float(ma50_s.iloc[-2]) if len(ma50_s) > 1 else ma50
    ma200_prev = float(ma200_s.iloc[-2]) if len(ma200_s) > 1 and not np.isnan(ma200_s.iloc[-2]) else ma200

    trend_up = ma50 > ma200 and ma50 >= ma50_prev and ma50_prev >= ma200_prev * 0.999
    trend_down = ma50 < ma200 and ma50 <= ma50_prev and ma50_prev <= ma200_prev * 1.001
    golden = ma50_prev <= ma200_prev and ma50 > ma200
    death = ma50_prev >= ma200_prev and ma50 < ma200

    vma = v.rolling(vol_lookback, min_periods=5).mean().iloc[-1]
    vol_ratio = float(v.iloc[-1] / vma) if vma and vma > 0 else 1.0
    vol_spike = vol_ratio >= 1.5

    tr = true_range(h, lo, c)
    atr = tr.rolling(14, min_periods=5).mean().iloc[-1]
    atr_pct = float(atr / c.iloc[-1]) if c.iloc[-1] else 0.0

    return IndicatorSnapshot(
        rsi_14=r,
        ma_50=ma50,
        ma_200=ma200,
        trend_up=bool(trend_up),
        trend_down=bool(trend_down),
        golden_cross=bool(golden),
        death_cross=bool(death),
        volume_spike=bool(vol_spike),
        volume_ratio=vol_ratio,
        atr_14_pct=atr_pct,
    )


def indicator_bundle_dict(snap: IndicatorSnapshot) -> dict[str, Any]:
    return {
        "rsi_14": snap.rsi_14,
        "ma_50": snap.ma_50,
        "ma_200": snap.ma_200,
        "trend_up": snap.trend_up,
        "trend_down": snap.trend_down,
        "golden_cross": snap.golden_cross,
        "death_cross": snap.death_cross,
        "volume_spike": snap.volume_spike,
        "volume_ratio": snap.volume_ratio,
        "atr_14_pct": snap.atr_14_pct,
    }
