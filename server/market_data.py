"""Historical bars: US equities via stock API, crypto via crypto API (24/7). Cached + reused clients."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import numpy as np
from alpaca.data.enums import CryptoFeed
from alpaca.data.requests import CryptoBarsRequest, StockBarsRequest
from alpaca.data.timeframe import TimeFrame

from config import Settings, get_settings
from market_bars import historical_clients_for_mode, stock_feed_for_settings
from symbols import is_crypto_symbol, normalize_symbol

_MINUTE_CACHE: dict[tuple[str, str, int], tuple[float, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]] = {}


def clear_minute_bars_cache() -> None:
    _MINUTE_CACHE.clear()


def bars_for_symbol(
    symbol: str,
    paper_or_live: str,
    settings: Settings | None = None,
    limit_days: int = 7,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    s = settings or get_settings()
    sym = normalize_symbol(symbol)
    ttl = float(getattr(s, "minute_bars_cache_ttl_sec", 20.0))
    ck = (sym, paper_or_live, int(limit_days))
    if ck in _MINUTE_CACHE:
        ts, payload = _MINUTE_CACHE[ck]
        if time.monotonic() - ts <= ttl:
            return payload

    crypto_c, stock_c = historical_clients_for_mode(s, paper_or_live)
    if crypto_c is None and stock_c is None:
        empty = (np.array([]), np.array([]), np.array([]), np.array([]))
        return empty

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=limit_days)

    if is_crypto_symbol(sym):
        if crypto_c is None:
            return (np.array([]), np.array([]), np.array([]), np.array([]))
        req = CryptoBarsRequest(
            symbol_or_symbols=sym,
            timeframe=TimeFrame.Minute,
            start=start,
            end=end,
        )
        res = crypto_c.get_crypto_bars(req, feed=CryptoFeed.US)
        if sym not in res.data or len(res.data[sym]) == 0:
            return (np.array([]), np.array([]), np.array([]), np.array([]))
        rows = res.data[sym]
    else:
        if stock_c is None:
            return (np.array([]), np.array([]), np.array([]), np.array([]))
        req = StockBarsRequest(
            symbol_or_symbols=sym,
            timeframe=TimeFrame.Minute,
            start=start,
            end=end,
            feed=stock_feed_for_settings(s),
        )
        res = stock_c.get_stock_bars(req)
        if sym not in res.data or len(res.data[sym]) == 0:
            return (np.array([]), np.array([]), np.array([]), np.array([]))
        rows = res.data[sym]

    n = len(rows)
    closes = np.empty(n)
    highs = np.empty(n)
    lows = np.empty(n)
    opens = np.empty(n)
    for i, b in enumerate(rows):
        closes[i] = float(b.close)
        highs[i] = float(b.high)
        lows[i] = float(b.low)
        opens[i] = float(b.open)

    payload = (opens, highs, lows, closes)
    _MINUTE_CACHE[ck] = (time.monotonic(), payload)
    return payload
