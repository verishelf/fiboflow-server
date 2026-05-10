"""Cap concentration: skip new entry if symbol already exceeds max equity share.

Also exposes higher-level portfolio gates used before any BUY:

    - count_open_positions: how many distinct symbols currently held long.
    - correlation_bucket: simple asset-class label (`crypto` vs `equity`).
    - bucket_market_value: aggregate market value within a bucket.
    - allows_new_entry: combines the per-symbol concentration check with optional
      max-open-positions and per-bucket exposure caps.
"""

from __future__ import annotations

from symbols import is_crypto_symbol, symbols_same_instrument


def _qty(p: dict) -> float:
    try:
        return float(p.get("qty") or 0)
    except (TypeError, ValueError):
        return 0.0


def _mv(p: dict) -> float:
    try:
        return float(p.get("market_value", 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def position_market_value(positions: list[dict], symbol: str) -> float:
    for p in positions:
        if symbols_same_instrument(str(p.get("symbol", "")), symbol):
            return _mv(p)
    return 0.0


def correlation_bucket(symbol: str) -> str:
    """Coarse asset-class bucket. Today: crypto vs equity (everything else).

    We deliberately keep this simple — sector data isn't always available — and
    rely on the much wider `equity` bucket plus per-symbol concentration to
    stop a single sector from blowing up the portfolio. Crypto names tend to
    move as a herd, which is why they get their own bucket.
    """
    return "crypto" if is_crypto_symbol(symbol) else "equity"


def count_open_positions(positions: list[dict]) -> int:
    """Distinct symbols with non-zero long quantity."""
    seen: set[str] = set()
    for p in positions:
        if _qty(p) <= 0:
            continue
        sym = str(p.get("symbol", "")).upper()
        if sym:
            seen.add(sym)
    return len(seen)


def bucket_market_value(positions: list[dict], bucket: str) -> float:
    total = 0.0
    for p in positions:
        if _qty(p) <= 0:
            continue
        sym = str(p.get("symbol", ""))
        if correlation_bucket(sym) == bucket:
            total += _mv(p)
    return total


def allows_new_entry(
    *,
    symbol: str,
    positions: list[dict],
    equity: float,
    planned_notional: float,
    max_asset_pct: float = 0.35,
    max_open_positions: int = 0,
    max_bucket_pct: float = 0.0,
) -> tuple[bool, str]:
    """Gate a candidate BUY against per-symbol, position-count, and per-bucket caps.

    `max_open_positions=0` and `max_bucket_pct=0` disable those checks for
    callers that want only the legacy per-symbol concentration behaviour.
    """
    if equity <= 0:
        return False, "no_equity"
    existing = position_market_value(positions, symbol)
    planned = max(0.0, planned_notional)
    total_after = existing + planned
    if total_after / equity > max_asset_pct + 1e-6:
        return False, f"concentration>{max_asset_pct:.0%}"

    is_new_symbol = existing <= 1e-9 and planned > 0
    if max_open_positions > 0 and is_new_symbol:
        if count_open_positions(positions) >= max_open_positions:
            return False, f"max_open_positions>={max_open_positions}"

    if max_bucket_pct > 0:
        bucket = correlation_bucket(symbol)
        bucket_now = bucket_market_value(positions, bucket)
        # `existing` is already in `bucket_now`; only the *new* notional adds risk.
        bucket_after = bucket_now + max(0.0, planned - existing)
        if bucket_after / equity > max_bucket_pct + 1e-6:
            return False, f"{bucket}_bucket>{max_bucket_pct:.0%}"

    return True, "ok"
