"""US equity regular session (NYSE/Nasdaq, America/New_York) — align with web Trade auto crypto."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from symbols import is_crypto_symbol, normalize_symbol

NY = ZoneInfo("America/New_York")

# Full-day NYSE closures (YYYY-MM-DD, America/New_York calendar date).
NYSE_FULL_CLOSURES = frozenset(
    {
        "2025-01-01",
        "2025-01-20",
        "2025-02-17",
        "2025-04-18",
        "2025-05-26",
        "2025-06-19",
        "2025-07-04",
        "2025-09-01",
        "2025-11-27",
        "2025-12-25",
        "2026-01-01",
        "2026-01-19",
        "2026-02-16",
        "2026-04-03",
        "2026-05-25",
        "2026-06-19",
        "2026-07-03",
        "2026-09-07",
        "2026-11-26",
        "2026-12-25",
    }
)

# Default crypto universe when SCAN_ASSETS / whitelist are equity-only and stocks are closed.
DEFAULT_CRYPTO_SCAN_ASSETS = ("BTC/USD", "ETH/USD", "SOL/USD", "DOGE/USD")
SESSION_CRYPTO_ALLOW = frozenset(DEFAULT_CRYPTO_SCAN_ASSETS)


def is_us_equity_regular_session_open(now: datetime | None = None) -> bool:
    """Mon–Fri 9:30–16:00 ET, excluding listed full-day closures (no early-close modeling)."""
    t = now or datetime.now(NY)
    if t.tzinfo is None:
        t = t.replace(tzinfo=NY)
    else:
        t = t.astimezone(NY)
    if t.weekday() >= 5:
        return False
    key = t.strftime("%Y-%m-%d")
    if key in NYSE_FULL_CLOSURES:
        return False
    mins = t.hour * 60 + t.minute
    return (9 * 60 + 30) <= mins < (16 * 60)


def effective_symbol_for_loop(default_sym: str) -> str:
    """When US RTH is closed, use crypto if configured default is an equity ticker."""
    s = normalize_symbol((default_sym or "").strip())
    if not s:
        s = "AAPL"
    if is_us_equity_regular_session_open():
        return s
    if is_crypto_symbol(s):
        return s
    return "BTC/USD"


def filter_scan_assets_for_equity_session(assets: list[str]) -> list[str]:
    """Scanner universe: crypto-only after hours if list had no crypto."""
    if is_us_equity_regular_session_open():
        return list(assets)
    crypto = [a for a in assets if is_crypto_symbol(a)]
    if crypto:
        return crypto
    return list(DEFAULT_CRYPTO_SCAN_ASSETS)
