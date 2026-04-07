"""Liquidity / watchlist filters — prioritize liquid names."""

from __future__ import annotations

PRIORITY_SYMBOLS: tuple[str, ...] = ("AAPL", "NVDA", "TSLA", "SPY", "MSFT", "AMD", "META", "QQQ")
MIN_AVG_VOLUME = 1_000_000.0  # shares — approximate from last bar vs MA


def passes_liquidity(volume: float, volume_ma20: float) -> bool:
    """Rough liquidity gate: recent volume vs 20-bar average."""
    if volume_ma20 <= 0:
        return volume >= 10_000
    return volume_ma20 >= MIN_AVG_VOLUME * 0.02 or volume >= MIN_AVG_VOLUME * 0.05


def sort_priority(symbols: list[str]) -> list[str]:
    """Stable sort: priority tickers first, then alphabetical."""
    pri = {s.upper(): i for i, s in enumerate(PRIORITY_SYMBOLS)}

    def key(sym: str) -> tuple[int, str]:
        u = sym.upper().replace("/", "")
        return (pri.get(u.split("/")[0], 999), sym)

    return sorted(symbols, key=key)
