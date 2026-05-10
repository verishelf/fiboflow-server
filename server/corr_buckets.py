"""30-day rolling correlation gate.

Replaces the coarse ``crypto vs equity`` bucket in ``portfolio_manager`` with a
data-driven check: if the candidate symbol's 30d daily-return correlation with
any already-open holding is above ``corr_high_threshold`` (default 0.70), we
treat them as the same correlation bucket and apply the existing bucket cap.

This is meaningful because two equities in the same sector (e.g. NVDA + AMD)
move together far more tightly than the crypto-vs-equity split implies, while
two cryptos can occasionally diverge enough that they should *not* be lumped.

Behaviour:
  * Symbol returns are cached for ``corr_cache_ttl_sec`` seconds.
  * Daily bars failures fall back to "no opinion" (returns 0.0 correlation),
    so the gate never blocks BUYs because of a transient data outage.
  * The gate is opt-in via ``settings.corr_buckets_enabled`` (default True).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Iterable

import numpy as np
import pandas as pd
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from config import Settings
from market_bars import fetch_bars_dataframe


@dataclass
class _Cached:
    returns: np.ndarray
    saved_at: float


_lock = threading.Lock()
_cache: dict[tuple[str, str], _Cached] = {}


def _daily_returns(symbol: str, mode: str, settings: Settings) -> np.ndarray:
    sym = (symbol or "").strip().upper()
    if not sym:
        return np.array([], dtype=float)
    ttl = float(getattr(settings, "corr_cache_ttl_sec", 1800.0) or 1800.0)
    key = (sym, mode)
    with _lock:
        cached = _cache.get(key)
        if cached and (time.time() - cached.saved_at) < ttl:
            return cached.returns
    try:
        df = fetch_bars_dataframe(
            sym,
            mode,
            TimeFrame(1, TimeFrameUnit.Day),
            settings=settings,
            lookback_days=int(getattr(settings, "corr_lookback_days", 30) or 30) + 5,
        )
    except Exception:
        df = None
    if df is None or getattr(df, "empty", True):
        arr = np.array([], dtype=float)
    else:
        cols = {c.lower(): c for c in df.columns}
        cc = cols.get("close")
        if cc is None:
            arr = np.array([], dtype=float)
        else:
            closes = df[cc].astype(float).to_numpy()
            if closes.size < 5:
                arr = np.array([], dtype=float)
            else:
                arr = np.diff(np.log(np.maximum(closes, 1e-9)))
    with _lock:
        _cache[key] = _Cached(returns=arr, saved_at=time.time())
    return arr


def _pairwise_corr(a: np.ndarray, b: np.ndarray) -> float:
    n = int(min(a.size, b.size))
    if n < 5:
        return 0.0
    a = a[-n:]
    b = b[-n:]
    a_std = float(np.std(a))
    b_std = float(np.std(b))
    if a_std <= 0 or b_std <= 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def correlated_bucket_value(
    candidate: str,
    positions: list[dict],
    *,
    mode: str,
    settings: Settings,
) -> tuple[float, list[dict]]:
    """Sum market value of currently held symbols correlated > threshold with the candidate.

    Returns (bucket_value, components). The components list documents each match
    so callers can surface the reason in trade attribution / UI tooltips.
    """
    threshold = float(getattr(settings, "corr_high_threshold", 0.70) or 0.70)
    cand_ret = _daily_returns(candidate, mode, settings)
    if cand_ret.size < 5:
        return 0.0, []
    matches: list[dict] = []
    total = 0.0
    for p in positions:
        sym = str(p.get("symbol", "")).strip().upper()
        if not sym or sym == (candidate or "").strip().upper():
            continue
        try:
            qty = float(p.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0.0
        if qty <= 0:
            continue
        try:
            mv = float(p.get("market_value", 0) or 0)
        except (TypeError, ValueError):
            mv = 0.0
        ret = _daily_returns(sym, mode, settings)
        corr = _pairwise_corr(cand_ret, ret)
        if abs(corr) >= threshold:
            matches.append({"symbol": sym, "corr": round(corr, 3), "market_value": mv})
            total += mv
    return total, matches


def passes_corr_gate(
    *,
    candidate: str,
    planned_notional: float,
    positions: list[dict],
    equity: float,
    mode: str,
    settings: Settings,
) -> tuple[bool, str, dict]:
    """Returns (ok, reason, debug). ok=False means the bucket is too crowded."""
    if equity <= 0:
        return True, "no_equity", {}
    if not bool(getattr(settings, "corr_buckets_enabled", True)):
        return True, "disabled", {}
    cap_pct = float(getattr(settings, "max_correlation_bucket_pct", 0.0) or 0.0)
    if cap_pct <= 0:
        return True, "no_bucket_cap", {}
    bucket_now, matches = correlated_bucket_value(
        candidate, positions, mode=mode, settings=settings
    )
    bucket_after = bucket_now + max(0.0, planned_notional)
    debug = {
        "matches": matches,
        "bucket_before": round(bucket_now, 2),
        "bucket_after": round(bucket_after, 2),
        "cap_pct": cap_pct,
    }
    if bucket_after / equity > cap_pct + 1e-6:
        return (
            False,
            f"corr_bucket>{cap_pct:.0%} via {len(matches)} correlated holding(s)",
            debug,
        )
    return True, "ok", debug


def reset_corr_cache() -> None:
    with _lock:
        _cache.clear()


def warm_corr_cache(symbols: Iterable[str], mode: str, settings: Settings) -> None:
    for s in symbols:
        try:
            _daily_returns(s, mode, settings)
        except Exception:
            continue
