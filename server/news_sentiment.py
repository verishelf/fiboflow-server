"""Lightweight news sentiment feature for the ML pipeline.

We pull the last 24h of headlines per symbol from the Alpaca News REST API and
score them with a tiny lexicon-based polarity heuristic. The result is in
[-1, +1] (negative → bearish, positive → bullish) and is cached per symbol so
the scanner loop doesn't hammer the API.

Why a heuristic instead of an LLM:
  * Latency: the scanner expects sub-second scoring per symbol.
  * Cost: free for unlimited symbols, no OpenAI calls needed.
  * Predictability: deterministic and easy to backtest.
  An LLM-based upgrade can drop in by replacing ``_score_text`` later.

Behaviour:
  * Disabled when ``settings.news_feature_enabled`` is False or no Alpaca creds.
  * Network errors → cached value or 0.0; never raises.
  * Cached value is good for ``settings.news_cache_ttl_sec`` seconds.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from typing import Iterable

import httpx

from config import Settings


_NEWS_BASE_URL = "https://data.alpaca.markets/v1beta1/news"

_POSITIVE = {
    "beat", "beats", "surge", "surges", "soar", "soars", "rally", "rallies",
    "upgrade", "upgrades", "outperform", "outperforms", "raises", "raise",
    "record", "growth", "profit", "profits", "strong", "bullish", "buyback",
    "approve", "approval", "approved", "expand", "expansion", "win", "wins",
    "deal", "partnership", "launch", "launches", "innovate", "innovation",
    "all-time", "ath", "breakthrough",
}

_NEGATIVE = {
    "miss", "misses", "plunge", "plunges", "drop", "drops", "fall", "falls",
    "downgrade", "downgrades", "underperform", "lowered", "lower", "cut",
    "cuts", "loss", "losses", "weak", "bearish", "investigation", "probe",
    "lawsuit", "fraud", "fine", "fined", "scandal", "delay", "delays", "halt",
    "halts", "warning", "warn", "recall", "recalls", "bankrupt", "bankruptcy",
    "default", "downgraded", "negative",
}

_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z'\-]+")


@dataclass
class _Cached:
    value: float
    n: int
    saved_at: float


_lock = threading.Lock()
_cache: dict[str, _Cached] = {}


def news_sentiment_24h(symbol: str, settings: Settings) -> float:
    """Return polarity in [-1, +1] using last-24h headlines from Alpaca News."""
    if not bool(getattr(settings, "news_feature_enabled", True)):
        return 0.0
    sym = (symbol or "").strip().upper()
    if not sym:
        return 0.0
    api_key = (settings.alpaca_paper_key or settings.alpaca_live_key or "").strip()
    api_sec = (settings.alpaca_paper_secret or settings.alpaca_live_secret or "").strip()
    if not api_key or not api_sec:
        return 0.0

    ttl = float(getattr(settings, "news_cache_ttl_sec", 600.0) or 600.0)
    with _lock:
        cached = _cache.get(sym)
        if cached and (time.time() - cached.saved_at) < ttl:
            return cached.value

    score = _fetch_and_score(sym, api_key, api_sec, settings)
    with _lock:
        _cache[sym] = _Cached(value=score, n=1, saved_at=time.time())
    return score


def news_sentiment_batch(symbols: Iterable[str], settings: Settings) -> dict[str, float]:
    """Convenience helper for the scanner: scores a list, reusing cache."""
    return {sym: news_sentiment_24h(sym, settings) for sym in symbols}


def _fetch_and_score(symbol: str, api_key: str, api_sec: str, settings: Settings) -> float:
    """Pull headlines and reduce to a single polarity score."""
    try:
        headers = {"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_sec}
        params = {
            "symbols": symbol,
            "limit": int(getattr(settings, "news_max_articles", 25) or 25),
            "sort": "desc",
        }
        with httpx.Client(timeout=5.0) as client:
            r = client.get(_NEWS_BASE_URL, params=params, headers=headers)
            r.raise_for_status()
            payload = r.json()
    except Exception:
        return 0.0

    articles = payload.get("news") or []
    cutoff = time.time() - 24 * 3600
    scored: list[float] = []
    for art in articles:
        ts_raw = art.get("created_at") or art.get("updated_at")
        try:
            from datetime import datetime as _dt

            ts = _dt.fromisoformat(str(ts_raw).replace("Z", "+00:00")).timestamp()
        except Exception:
            ts = time.time()
        if ts < cutoff:
            continue
        title = str(art.get("headline") or "")
        summary = str(art.get("summary") or "")
        scored.append(_score_text(f"{title}. {summary}"))
    if not scored:
        return 0.0
    return float(max(-1.0, min(1.0, sum(scored) / len(scored))))


def _score_text(text: str) -> float:
    """Lexicon-based polarity in [-1, +1]."""
    tokens = [t.lower() for t in _TOKEN_RE.findall(text or "")]
    if not tokens:
        return 0.0
    pos = sum(1 for t in tokens if t in _POSITIVE)
    neg = sum(1 for t in tokens if t in _NEGATIVE)
    if pos == 0 and neg == 0:
        return 0.0
    return float((pos - neg) / max(1, pos + neg))


def clear_news_cache() -> None:
    with _lock:
        _cache.clear()
