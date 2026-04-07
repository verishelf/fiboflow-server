"""Full tradable US equity + crypto symbol lists from Alpaca (cached)."""

from __future__ import annotations

import threading
import time
from typing import Any

from alpaca.trading.enums import AssetClass, AssetStatus
from alpaca.trading.requests import GetAssetsRequest

from broker import active_client, get_brokers
from config import Settings
from symbols import is_crypto_symbol, normalize_symbol

_CACHE: dict[str, tuple[float, list[str]]] = {}
_LOCK = threading.Lock()


def symbol_for_trading(symbol: str, asset_class: Any) -> str:
    """Map Alpaca Asset.symbol to bar/order symbology (crypto uses BASE/USD)."""
    s = (symbol or "").strip().upper()
    if not s:
        return ""
    if "/" in s:
        return normalize_symbol(s)
    ac = str(asset_class).lower()
    if "crypto" in ac and s.endswith("USD") and len(s) > 3:
        base = s[:-3]
        if base.isalnum():
            return normalize_symbol(f"{base}/USD")
    return normalize_symbol(s)


def fetch_tradable_universe_symbols(settings: Settings, paper_or_live: str) -> list[str]:
    """All Alpaca-tradable US equities and crypto pairs, alphabetically (stocks then crypto)."""
    mode = "paper" if paper_or_live != "live" else "live"
    ttl = float(getattr(settings, "alpaca_universe_cache_sec", 900.0) or 900.0)
    now = time.monotonic()
    with _LOCK:
        cached = _CACHE.get(mode)
        if cached is not None and (now - cached[0]) < ttl:
            return cached[1]

    client = active_client(get_brokers(settings), mode)
    if client is None:
        return []

    collected: list[str] = []
    try:
        for aclass in (AssetClass.US_EQUITY, AssetClass.CRYPTO):
            req = GetAssetsRequest(status=AssetStatus.ACTIVE, asset_class=aclass)
            for a in client.get_all_assets(req):
                if not getattr(a, "tradable", False):
                    continue
                sym = symbol_for_trading(a.symbol, a.asset_class)
                if sym:
                    collected.append(sym)
    except Exception:
        return []

    merged = sorted(set(collected), key=lambda x: (is_crypto_symbol(x), x))
    with _LOCK:
        _CACHE[mode] = (now, merged)
    return merged


def clear_tradable_universe_cache() -> None:
    with _LOCK:
        _CACHE.clear()
