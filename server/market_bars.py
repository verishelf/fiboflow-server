"""OHLCV bars as pandas DataFrames — Alpaca crypto + stock, multi-timeframe, TTL cache."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd
from alpaca.data.enums import CryptoFeed, DataFeed
from alpaca.data.historical import CryptoHistoricalDataClient, StockHistoricalDataClient
from alpaca.data.requests import CryptoBarsRequest, StockBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from config import Settings, get_settings
from symbols import is_crypto_symbol, normalize_symbol

_CACHE: dict[tuple[Any, ...], tuple[float, pd.DataFrame]] = {}
_FALLBACK_TTL = 30.0

_CRYPTO_HIST_CLIENTS: dict[tuple[str, str], CryptoHistoricalDataClient] = {}
_STOCK_HIST_CLIENTS: dict[tuple[str, str], StockHistoricalDataClient] = {}


def clear_bars_cache() -> None:
    _CACHE.clear()


def stock_feed_for_settings(settings: Settings) -> DataFeed:
    """Map env ALPACA_STOCK_FEED → Alpaca enum (default IEX for free-tier accounts)."""
    raw = (getattr(settings, "alpaca_stock_feed", None) or "iex").strip().lower()
    if raw == "sip":
        return DataFeed.SIP
    if raw in ("delayed_sip", "delayed-sip", "delayed"):
        return DataFeed.DELAYED_SIP
    return DataFeed.IEX


def _credentials(settings: Settings, paper_or_live: str) -> tuple[str, str]:
    if paper_or_live == "live":
        return settings.alpaca_live_key, settings.alpaca_live_secret
    return settings.alpaca_paper_key, settings.alpaca_paper_secret


def _crypto_hist_client(key: str, secret: str) -> CryptoHistoricalDataClient | None:
    if not key or not secret:
        return None
    k = (key, secret)
    if k not in _CRYPTO_HIST_CLIENTS:
        _CRYPTO_HIST_CLIENTS[k] = CryptoHistoricalDataClient(api_key=key, secret_key=secret)
    return _CRYPTO_HIST_CLIENTS[k]


def historical_clients_for_mode(
    settings: Settings,
    paper_or_live: str,
) -> tuple[CryptoHistoricalDataClient | None, StockHistoricalDataClient | None]:
    """Reuse persistent Alpaca historical clients (reduces TLS + handshake latency)."""
    key, secret = _credentials(settings, paper_or_live)
    return _crypto_hist_client(key, secret), _stock_hist_client(key, secret)


def _stock_hist_client(key: str, secret: str) -> StockHistoricalDataClient | None:
    if not key or not secret:
        return None
    k = (key, secret)
    if k not in _STOCK_HIST_CLIENTS:
        _STOCK_HIST_CLIENTS[k] = StockHistoricalDataClient(key, secret)
    return _STOCK_HIST_CLIENTS[k]


def _keys(
    paper_or_live: str,
    symbol: str,
    timeframe_key: str,
    lookback_days: int,
    data_source: str,
) -> tuple[str, str, str, int, str]:
    """data_source distinguishes crypto vs stock feed (IEX/SIP) so cache stays consistent."""
    return (paper_or_live, normalize_symbol(symbol).upper(), timeframe_key, lookback_days, data_source)


def _tf_key(tf: TimeFrame) -> str:
    return str(tf)


def _rows_to_df(rows: list[Any]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    records = []
    for b in rows:
        records.append(
            {
                "timestamp": b.timestamp,
                "open": float(b.open),
                "high": float(b.high),
                "low": float(b.low),
                "close": float(b.close),
                "volume": float(getattr(b, "volume", 0) or 0),
            }
        )
    df = pd.DataFrame.from_records(records)
    df.set_index(pd.to_datetime(df["timestamp"], utc=True), inplace=True)
    df.drop(columns=["timestamp"], inplace=True)
    df.sort_index(inplace=True)
    return df


def _resolve_ttl(settings: Settings | None, cache_ttl_sec: float | None) -> float:
    if cache_ttl_sec is not None:
        return float(cache_ttl_sec)
    s = settings or get_settings()
    return float(getattr(s, "bars_cache_ttl_sec", None) or _FALLBACK_TTL)


def fetch_bars_dataframes_batch(
    symbols: list[str],
    paper_or_live: str,
    timeframe: TimeFrame,
    *,
    settings: Settings | None = None,
    lookback_days: int = 30,
    use_cache: bool = True,
    cache_ttl_sec: float | None = None,
    copy_cached: bool = False,
) -> dict[str, pd.DataFrame]:
    """
    Fetch multiple symbols with at most two Alpaca requests (crypto batch + stock batch).
    Per-symbol cache hits avoid network. When copy_cached=False, do not mutate returned frames.
    """
    s = settings or get_settings()
    ttl = _resolve_ttl(s, cache_ttl_sec)
    tfk = _tf_key(timeframe)
    key, secret = _credentials(s, paper_or_live)

    seen: set[str] = set()
    unique_syms: list[str] = []
    for raw in symbols:
        sym = normalize_symbol(raw.strip()) if raw else ""
        if not sym or sym in seen:
            continue
        seen.add(sym)
        unique_syms.append(sym)

    out: dict[str, pd.DataFrame] = {}
    pending_crypto: list[str] = []
    pending_stock: list[str] = []
    stock_feed = stock_feed_for_settings(s)

    for sym in unique_syms:
        src = "crypto_us" if is_crypto_symbol(sym) else f"stock_{stock_feed.value}"
        ck = _keys(paper_or_live, sym, tfk, lookback_days, src)
        if use_cache and ck in _CACHE:
            ts, df = _CACHE[ck]
            if time.monotonic() - ts <= ttl:
                out[sym] = df.copy() if copy_cached else df
                continue
        if is_crypto_symbol(sym):
            pending_crypto.append(sym)
        else:
            pending_stock.append(sym)

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=lookback_days)

    if pending_crypto:
        client = _crypto_hist_client(key, secret)
        if client is None:
            for sym in pending_crypto:
                out.setdefault(sym, pd.DataFrame())
        else:
            req = CryptoBarsRequest(
                symbol_or_symbols=pending_crypto,
                timeframe=timeframe,
                start=start,
                end=end,
            )
            res = client.get_crypto_bars(req, feed=CryptoFeed.US)
            data = getattr(res, "data", None) or {}
            for sym in pending_crypto:
                rows = data.get(sym) or []
                df = _rows_to_df(rows)
                if use_cache and not df.empty:
                    ck = _keys(paper_or_live, sym, tfk, lookback_days, "crypto_us")
                    _CACHE[ck] = (time.monotonic(), df.copy())
                out[sym] = df.copy() if copy_cached else df

    if pending_stock:
        client = _stock_hist_client(key, secret)
        if client is None:
            for sym in pending_stock:
                out.setdefault(sym, pd.DataFrame())
        else:
            req = StockBarsRequest(
                symbol_or_symbols=pending_stock,
                timeframe=timeframe,
                start=start,
                end=end,
                feed=stock_feed,
            )
            res = client.get_stock_bars(req)
            data = getattr(res, "data", None) or {}
            for sym in pending_stock:
                rows = data.get(sym) or []
                df = _rows_to_df(rows)
                if use_cache and not df.empty:
                    ck = _keys(paper_or_live, sym, tfk, lookback_days, f"stock_{stock_feed.value}")
                    _CACHE[ck] = (time.monotonic(), df.copy())
                out[sym] = df.copy() if copy_cached else df

    for sym in unique_syms:
        out.setdefault(sym, pd.DataFrame())
    return {sym: out[sym] for sym in unique_syms}


def fetch_bars_dataframe(
    symbol: str,
    paper_or_live: str,
    timeframe: TimeFrame,
    *,
    settings: Settings | None = None,
    lookback_days: int = 30,
    use_cache: bool = True,
    cache_ttl_sec: float | None = None,
    copy_cached: bool = True,
) -> pd.DataFrame:
    """
    Returns columns: open, high, low, close, volume (+ timestamp index if set).
    Empty DataFrame if no data or missing keys.
    """
    sym = normalize_symbol(symbol)
    batch = fetch_bars_dataframes_batch(
        [sym],
        paper_or_live,
        timeframe,
        settings=settings,
        lookback_days=lookback_days,
        use_cache=use_cache,
        cache_ttl_sec=cache_ttl_sec,
        copy_cached=copy_cached,
    )
    return batch.get(sym, pd.DataFrame())


def timeframe_from_alias(alias: str) -> TimeFrame:
    u = alias.strip().upper()
    if u in ("1M", "1MIN", "1"):
        return TimeFrame.Minute
    if u in ("5M", "5"):
        return TimeFrame(5, TimeFrameUnit.Minute)
    if u in ("15M", "15"):
        return TimeFrame(15, TimeFrameUnit.Minute)
    if u in ("1H", "60"):
        return TimeFrame.Hour
    if u in ("4H", "240"):
        return TimeFrame(4, TimeFrameUnit.Hour)
    if u in ("1D", "D", "DAY"):
        return TimeFrame.Day
    return TimeFrame(5, TimeFrameUnit.Minute)
