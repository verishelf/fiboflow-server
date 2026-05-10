"""Multi-timeframe (Daily + 1H + 5m) bias stack used to gate hybrid BUYs.

The hybrid strategy previously approximated higher timeframes by computing an
SMA50 from the same 5m closes — that's noise, not signal. This module fetches
*real* Daily and 1H bars from Alpaca and produces a directional score per
timeframe in {-1, 0, +1}. A `mtf_score` is the sum across all timeframes; the
hybrid gate rejects BUYs unless ``mtf_score >= settings.mtf_min_score``
(default 2 → at least two timeframes bullish, none bearish, on a max-3 stack).

The 5m timeframe is read from the dataframe the strategy is already using —
no extra fetch required for it. Daily/1H fetches are cached per symbol with a
short TTL so the loop doesn't spam the data feed.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from config import Settings
from market_bars import fetch_bars_dataframe


@dataclass
class _Cached:
    score: dict[str, Any]
    saved_at: float


_lock = threading.Lock()
_cache: dict[tuple[str, str], _Cached] = {}


def _bias_from_closes(closes: np.ndarray, *, fast: int = 50, slow: int = 200) -> tuple[int, dict[str, Any]]:
    n = int(closes.size)
    if n < fast + 5:
        return 0, {"reason": "insufficient_bars", "n": n}
    last = float(closes[-1])
    sma_fast = float(np.mean(closes[-fast:]))
    if n >= slow:
        sma_slow = float(np.mean(closes[-slow:]))
    else:
        sma_slow = float(np.mean(closes[: max(20, n // 2)]))
    fast_prev = float(np.mean(closes[-(fast + 5) : -5]))
    rising = sma_fast >= fast_prev
    above = last >= sma_fast
    if above and rising and sma_fast >= sma_slow:
        return 1, {
            "above_sma_fast": True,
            "rising": True,
            "sma_fast_ge_slow": True,
        }
    if (not above) and (not rising) and sma_fast <= sma_slow:
        return -1, {
            "above_sma_fast": False,
            "rising": False,
            "sma_fast_le_slow": True,
        }
    return 0, {
        "above_sma_fast": above,
        "rising": rising,
        "mixed": True,
    }


def _bias_from_dataframe(df: pd.DataFrame | None) -> tuple[int, dict[str, Any]]:
    if df is None or getattr(df, "empty", True):
        return 0, {"reason": "no_bars"}
    cols = {c.lower(): c for c in df.columns}
    close_col = cols.get("close")
    if close_col is None:
        return 0, {"reason": "no_close_column"}
    closes = df[close_col].astype(float).to_numpy()
    return _bias_from_closes(closes)


def compute_mtf_score(symbol: str, mode: str, settings: Settings) -> dict[str, Any]:
    """Real Daily+1H stack score, plus 5m bias when called with the same dataframe.

    Note the 5m piece can be added in by the caller via :func:`apply_5m_to_score`
    so we don't double-fetch the bars the strategy already loaded.
    """
    sym = (symbol or "").strip().upper()
    if not sym:
        return {"score": 0, "components": {}, "fresh": False}
    ttl = float(getattr(settings, "mtf_cache_ttl_sec", 600.0) or 600.0)
    key = (sym, mode)
    with _lock:
        cached = _cache.get(key)
        if cached and (time.time() - cached.saved_at) < ttl:
            return dict(cached.score)

    try:
        d_df = fetch_bars_dataframe(
            sym, mode, TimeFrame(1, TimeFrameUnit.Day), settings=settings, lookback_days=240
        )
    except Exception:
        d_df = None
    try:
        h_df = fetch_bars_dataframe(
            sym, mode, TimeFrame(1, TimeFrameUnit.Hour), settings=settings, lookback_days=30
        )
    except Exception:
        h_df = None

    daily_score, daily_meta = _bias_from_dataframe(d_df)
    hour_score, hour_meta = _bias_from_dataframe(h_df)

    score_total = int(daily_score) + int(hour_score)
    out = {
        "score": int(score_total),
        "max_score": 2,
        "components": {
            "daily": {"score": int(daily_score), **daily_meta},
            "hour_1": {"score": int(hour_score), **hour_meta},
        },
        "fresh": True,
        "saved_at": time.time(),
    }
    with _lock:
        _cache[key] = _Cached(score=out, saved_at=time.time())
    return out


def apply_5m_to_score(base: dict[str, Any], closes_5m: np.ndarray) -> dict[str, Any]:
    """Fold the 5m bias (already computed by the strategy) into the score."""
    five_score, five_meta = _bias_from_closes(closes_5m)
    out = dict(base)
    components = dict(out.get("components") or {})
    components["minute_5"] = {"score": int(five_score), **five_meta}
    out["components"] = components
    out["score"] = int(out.get("score") or 0) + int(five_score)
    out["max_score"] = int(out.get("max_score") or 2) + 1
    return out


def passes_mtf_gate(score: int, settings: Settings) -> bool:
    """True when ``score`` clears the configured minimum (default 2)."""
    threshold = int(getattr(settings, "mtf_min_score", 2) or 2)
    return int(score) >= threshold


def reset_mtf_cache() -> None:
    with _lock:
        _cache.clear()
