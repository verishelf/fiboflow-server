"""Fundamentals feature provider — market cap, sector, days-to-earnings.

Why this exists:
  Pure price/volume features miss obvious information: a $50 stock running
  into earnings tomorrow behaves *very* differently from one with no event
  for 60 days, and a $50bn megacap will not move like a $200m microcap on
  the same RSI signal. This module surfaces three lightweight features that
  the ML model can learn from.

Design notes:
  - There is intentionally **no** external API call here. We read overrides
    from a JSON file (``FUNDAMENTALS_OVERRIDES_PATH``) so the operator can
    drop in their own data source (yfinance, IEX, Polygon, scraped 8-K, etc.)
    without bloating the trading server with another optional dependency.
  - Anything missing returns the "neutral" zero-vector — the ML model can
    learn to ignore the feature when it's flat instead of breaking.
  - Output is bounded to the ranges expected by ``ml_model.build_feature_vector``
    so a malformed JSON file cannot pollute training.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from config import Settings

_SECTOR_TECH = {
    "tech",
    "technology",
    "communication",
    "communication services",
    "consumer cyclical",
}
_SECTOR_FIN = {
    "financial",
    "financial services",
    "financials",
    "real estate",
}

_FEATURE_KEYS = (
    "fund_market_cap_log",
    "fund_days_to_earnings",
    "fund_sector_tech",
    "fund_sector_finance",
    "fund_sector_other",
)


@dataclass
class _Cached:
    payload: dict[str, float]
    saved_at: float


_lock = threading.Lock()
_cache: dict[str, _Cached] = {}
_overrides_cache: tuple[float, dict[str, Any]] | None = None


def _load_overrides(settings: Settings) -> dict[str, Any]:
    """Load the JSON overrides file once and cache it for cheap symbol lookups."""
    global _overrides_cache
    path = Path(settings.fundamentals_overrides_path)
    if not path.is_absolute():
        path = Path(__file__).resolve().parent / path
    if not path.exists():
        return {}
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    if _overrides_cache and abs(_overrides_cache[0] - mtime) < 1e-6:
        return _overrides_cache[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        normalized = {str(k).upper(): v for k, v in data.items() if isinstance(v, dict)}
        _overrides_cache = (mtime, normalized)
        return normalized
    except Exception:
        return {}


def _market_cap_log(value: Any) -> float:
    """log10($mkt cap) clamped to [6, 13] so micro-caps and trillion-dollar names sit in [0, 1]."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not (v > 0):
        return 0.0
    import math

    raw = math.log10(v)
    raw = max(6.0, min(13.0, raw))
    return round((raw - 6.0) / 7.0, 4)


def _days_to_earnings(value: Any) -> float:
    """Bounded inverse-decay: 0 days → 1.0, 60+ days → 0. Negative = past, treated as 0."""
    if not value:
        return 0.0
    try:
        if isinstance(value, str):
            try:
                d = date.fromisoformat(value[:10])
            except ValueError:
                return 0.0
        elif isinstance(value, (int, float)):
            try:
                d = datetime.utcfromtimestamp(float(value)).date()
            except (OverflowError, OSError, ValueError):
                return 0.0
        else:
            return 0.0
    except Exception:
        return 0.0
    today = date.today()
    delta = (d - today).days
    if delta < 0 or delta > 60:
        return 0.0
    return round(1.0 - (delta / 60.0), 4)


def _sector_one_hot(value: Any) -> tuple[float, float, float]:
    if not value:
        return (0.0, 0.0, 1.0)
    s = str(value).strip().lower()
    if not s:
        return (0.0, 0.0, 1.0)
    if any(tag in s for tag in _SECTOR_TECH):
        return (1.0, 0.0, 0.0)
    if any(tag in s for tag in _SECTOR_FIN):
        return (0.0, 1.0, 0.0)
    return (0.0, 0.0, 1.0)


def fundamentals_features(symbol: str, settings: Settings) -> dict[str, float]:
    """Return the five fundamentals features as a dict; zeros on miss/failure."""
    if not bool(getattr(settings, "fundamentals_feature_enabled", False)):
        return {k: 0.0 for k in _FEATURE_KEYS}
    sym = (symbol or "").upper().strip()
    if not sym:
        return {k: 0.0 for k in _FEATURE_KEYS}
    ttl = float(getattr(settings, "fundamentals_cache_ttl_sec", 21_600.0) or 21_600.0)
    now = time.time()
    with _lock:
        cached = _cache.get(sym)
        if cached and (now - cached.saved_at) < ttl:
            return dict(cached.payload)

    overrides = _load_overrides(settings)
    raw = overrides.get(sym, {}) if isinstance(overrides, dict) else {}

    sector_t, sector_f, sector_o = _sector_one_hot(raw.get("sector"))
    payload = {
        "fund_market_cap_log": _market_cap_log(raw.get("market_cap_usd")),
        "fund_days_to_earnings": _days_to_earnings(
            raw.get("next_earnings") or raw.get("next_earnings_iso") or raw.get("earnings_date")
        ),
        "fund_sector_tech": sector_t,
        "fund_sector_finance": sector_f,
        "fund_sector_other": sector_o if any((sector_t, sector_f)) is False else sector_o,
    }
    with _lock:
        _cache[sym] = _Cached(payload=dict(payload), saved_at=now)
    return payload


def clear_fundamentals_cache() -> None:
    global _overrides_cache
    with _lock:
        _cache.clear()
    _overrides_cache = None
